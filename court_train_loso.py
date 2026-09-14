"""
Train and evaluate one LOSO fold.

Discipline enforced here:
    - the fold's manifest is the only source of file lists; splits are never rebuilt
    - the checkpoint is selected on VALIDATION median pixel error only
    - the held-out source is evaluated exactly ONCE, after training finishes
    - the source dataset is opened read-only

Augmentation is chosen to add the diversity the dataset lacks (two cameras, two
lighting setups) without breaking the geometry:
    horizontal flip   valid only with the label swap far_left<->far_right and
                      near_left<->near_right; the court is symmetric, so this
                      simulates a camera on the opposite side
    perspective warp  mild random homography — a planar court stays a planar court,
                      and this is the closest thing to a new camera angle that can be
                      synthesised from existing frames
    affine            small scale/translate/rotate
    photometric       brightness/contrast/saturation/noise, since only two lighting
                      conditions exist in the data
Every geometric augmentation is rejected and resampled if it pushes the quad out of
frame or changes its corner ordering.

Usage
    python court_train_loso.py --fold fold_test_on_DOUBLE [--arch resnet18]
                               [--epochs 60] [--batch 8] [--size 640]
"""
from __future__ import annotations

import argparse
import json
import os
import time

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

import court_dataset as CD
from court_model import (CourtHeatmapNet, DECODE_WINDOW, STRIDE, decode,
                         heatmap_loss, make_targets)

HERE = os.path.dirname(os.path.abspath(__file__))
HFLIP_PERM = [1, 0, 3, 2]     # far_left<->far_right, near_right<->near_left
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


# --------------------------------------------------------------------- data
class CourtSet(Dataset):
    def __init__(self, records, size, train):
        self.recs, self.size, self.train = records, size, train

    def __len__(self):
        return len(self.recs)

    def _geometric(self, img, pts, rng):
        H, W = img.shape[:2]
        for _ in range(8):
            M = np.eye(3, dtype=np.float64)
            if rng.random() < 0.5:                     # horizontal flip
                M = np.array([[-1, 0, W - 1], [0, 1, 0], [0, 0, 1]], np.float64) @ M
                flipped = True
            else:
                flipped = False
            ang = rng.uniform(-5, 5)
            sc = rng.uniform(0.90, 1.12)
            tx, ty = rng.uniform(-0.05, 0.05, 2) * [W, H]
            A = cv2.getRotationMatrix2D((W / 2, H / 2), ang, sc)
            A[:, 2] += [tx, ty]
            M = np.vstack([A, [0, 0, 1]]) @ M
            if rng.random() < 0.7:                     # mild perspective
                j = rng.uniform(-0.045, 0.045, (4, 2)) * [W, H]
                src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
                M = cv2.getPerspectiveTransform(src, (src + j).astype(np.float32)) @ M

            q = cv2.perspectiveTransform(pts.reshape(-1, 1, 2).astype(np.float32),
                                         M.astype(np.float32)).reshape(-1, 2)
            if flipped:
                q = q[HFLIP_PERM]
            # reject if the court leaves the frame or the ordering changed
            if not np.all((q[:, 0] > -W * 0.02) & (q[:, 0] < W * 1.02) &
                          (q[:, 1] > -H * 0.02) & (q[:, 1] < H * 1.02)):
                continue
            ok, _ = CD.order_is_canonical(q)
            if not ok:
                continue
            out = cv2.warpPerspective(img, M, (W, H), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_REPLICATE)
            return out, q
        return img, pts

    def _photometric(self, img, rng):
        img = img.astype(np.float32)
        img *= rng.uniform(0.65, 1.40)                       # brightness
        img = (img - img.mean()) * rng.uniform(0.75, 1.30) + img.mean()   # contrast
        if rng.random() < 0.5:                               # saturation
            g = img.mean(axis=2, keepdims=True)
            img = g + (img - g) * rng.uniform(0.5, 1.5)
        if rng.random() < 0.3:
            img += rng.normal(0, rng.uniform(2, 9), img.shape)
        if rng.random() < 0.15:                              # mild motion blur
            k = int(rng.choice([3, 5]))
            ker = np.zeros((k, k), np.float32)
            ker[k // 2, :] = 1.0 / k
            img = cv2.filter2D(img, -1, ker)
        return np.clip(img, 0, 255)

    def __getitem__(self, i):
        r = self.recs[i]
        img = cv2.imread(r["path"])
        if img is None:
            raise RuntimeError(f"unreadable {r['path']}")
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        pts = np.asarray(r["keypoints_canonical"], np.float64).copy()

        if self.train:
            rng = np.random.default_rng()
            img, pts = self._geometric(img, pts, rng)
            img = self._photometric(img, rng)

        H, W = img.shape[:2]
        if (W, H) != (self.size, self.size):
            sx, sy = self.size / W, self.size / H
            img = cv2.resize(img, (self.size, self.size), interpolation=cv2.INTER_LINEAR)
            pts = pts * [sx, sy]

        x = (img.astype(np.float32) / 255.0 - MEAN) / STD
        return (torch.from_numpy(x.transpose(2, 0, 1).copy()),
                torch.from_numpy(pts.astype(np.float32)), i)


def collate(batch):
    xs, ps, idx = zip(*batch)
    return torch.stack(xs), torch.stack(ps), list(idx)


# ------------------------------------------------------------------ metrics
def quad_valid(p):
    """Canonical ordering, simple (non-self-intersecting) polygon, sane separation."""
    ok, _ = CD.order_is_canonical(p)
    e = np.roll(p, -1, axis=0) - p
    e2 = np.roll(e, -1, axis=0)
    cross = e[:, 0] * e2[:, 1] - e[:, 1] * e2[:, 0]
    convex = bool(np.all(cross > 0) or np.all(cross < 0))
    dmin = min(np.linalg.norm(p[i] - p[j]) for i in range(4) for j in range(i + 1, 4))
    return bool(ok and convex and dmin >= 5.0), {"order_ok": bool(ok),
                                                 "convex": convex,
                                                 "min_sep": float(dmin)}


def homography_pair(pred, gt):
    """
    Court-coordinate agreement between the predicted and ground-truth homographies.

    With exactly four correspondences the DLT is exact, so reprojection error ON THOSE
    FOUR POINTS is identically zero and says nothing. The meaningful quantity is how
    far apart the two homographies place the REST of the court: a grid of court
    positions is projected through the ground-truth homography to true pixels, then
    read back through the predicted one. That is the error a downstream player
    position would carry.
    """
    Hg, _ = cv2.findHomography(CD.TEMPLATE_M.astype(np.float32),
                               gt.astype(np.float32), method=0)
    Hp, _ = cv2.findHomography(CD.TEMPLATE_M.astype(np.float32),
                               pred.astype(np.float32), method=0)
    if Hg is None or Hp is None:
        return None
    try:
        Hp_inv = np.linalg.inv(Hp)
    except np.linalg.LinAlgError:
        return None
    grid = np.array([[x, y]
                     for x in np.linspace(0.3, CD.COURT_WIDTH_M - 0.3, 5)
                     for y in np.linspace(0.3, CD.COURT_LENGTH_M - 0.3, 7)],
                    np.float64)

    def proj(H, p):
        q = (H @ np.hstack([p, np.ones((len(p), 1))]).T).T
        return q[:, :2] / q[:, 2:3]

    px_true = proj(Hg, grid)
    m_read = proj(Hp_inv, px_true)
    px_pred = proj(Hp, grid)
    return {"court_error_m": float(np.median(np.linalg.norm(m_read - grid, axis=1))),
            "court_px_error": float(np.median(np.linalg.norm(px_pred - px_true,
                                                             axis=1)))}


@torch.no_grad()
def evaluate(model, records, size, device, batch=8, want_preds=False,
             window=DECODE_WINDOW):
    model.eval()
    ds = CourtSet(records, size, train=False)
    dl = DataLoader(ds, batch_size=batch, shuffle=False, num_workers=0,
                    collate_fn=collate)
    errs, confs, preds = [], [], []
    for x, gt, idx in dl:
        x = x.to(device, non_blocking=True)
        with torch.autocast("cuda", dtype=torch.float16,
                            enabled=device.type == "cuda"):
            logits = model(x)
        coords, conf = decode(torch.sigmoid(logits.float()), window=window)
        g = gt.numpy()
        for b in range(len(idx)):
            r = records[idx[b]]
            sx = r["width"] / size
            sy = r["height"] / size
            p_src = coords[b] * [sx, sy]
            g_src = g[b] * [sx, sy]
            d = np.linalg.norm(p_src - g_src, axis=1)
            errs.append(d); confs.append(conf[b])
            if want_preds:
                ok, det = quad_valid(p_src)
                h = homography_pair(p_src, g_src) if ok else None
                preds.append({"file_name": r["file_name"], "source": r["source"],
                              "frame": r["frame"],
                              "pred_px": p_src.round(2).tolist(),
                              "gt_px": g_src.round(2).tolist(),
                              "per_keypoint_error_px": d.round(3).tolist(),
                              "confidence": conf[b].round(4).tolist(),
                              "quad_valid": ok, "quad_detail": det,
                              "homography": h})
    return np.array(errs), np.array(confs), preds


def summarise(errs, confs, preds, low_conf_thr=None):
    per_kp = {}
    for i, name in enumerate(CD.COURT_KEYPOINT_ORDER):
        e = errs[:, i]
        per_kp[name] = {"mean_px": float(e.mean()), "median_px": float(np.median(e)),
                        "p90_px": float(np.percentile(e, 90)),
                        "p95_px": float(np.percentile(e, 95)),
                        "max_px": float(e.max()),
                        "mean_confidence": float(confs[:, i].mean()),
                        "median_confidence": float(np.median(confs[:, i]))}
    flat = errs.ravel()
    worst = errs.max(axis=1)
    out = {
        "n_images": int(errs.shape[0]),
        "per_keypoint": per_kp,
        "overall": {"mean_px": float(flat.mean()),
                    "median_px": float(np.median(flat)),
                    "p90_px": float(np.percentile(flat, 90)),
                    "p95_px": float(np.percentile(flat, 95)),
                    "max_px": float(flat.max())},
        "all4_within": {f"{t}px": float((worst <= t).mean()) for t in (5, 10, 20, 30)},
        "confidence": {"mean": float(confs.mean()),
                       "median": float(np.median(confs)),
                       "p05": float(np.percentile(confs, 5)),
                       "min": float(confs.min())},
    }
    if preds:
        valid = [p for p in preds if p["quad_valid"]]
        out["geometry"] = {
            "valid_quadrilaterals": len(valid),
            "invalid_quadrilaterals": len(preds) - len(valid),
            "valid_fraction": len(valid) / max(len(preds), 1),
            "order_errors": sum(1 for p in preds if not p["quad_detail"]["order_ok"]),
            "self_intersecting": sum(1 for p in preds if not p["quad_detail"]["convex"]),
        }
        hs = [p["homography"] for p in valid if p["homography"]]
        if hs:
            cm = np.array([h["court_error_m"] for h in hs]) * 100
            out["homography"] = {
                "estimable_fraction": len(hs) / max(len(preds), 1),
                "court_error_cm_median": float(np.median(cm)),
                "court_error_cm_p90": float(np.percentile(cm, 90)),
                "court_error_cm_p95": float(np.percentile(cm, 95)),
                "note": "with 4 correspondences the DLT is exact, so this is the "
                        "disagreement between the predicted and ground-truth "
                        "homographies over a grid of court positions, not a "
                        "4-point reprojection residual",
            }
    if low_conf_thr is not None:
        out["low_confidence_keypoints"] = int((confs < low_conf_thr).sum())
        out["low_confidence_threshold"] = float(low_conf_thr)
        out["low_confidence_threshold_origin"] = \
            "1st percentile of validation-set keypoint confidence"
    return out


# -------------------------------------------------------------------- train
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fold", required=True)
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--arch", default="resnet18", choices=["resnet18", "resnet34"])
    ap.add_argument("--size", type=int, default=640)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--wd", type=float, default=1e-4)
    ap.add_argument("--patience", type=int, default=15)
    ap.add_argument("--seed", type=int, default=20260813)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()

    torch.manual_seed(a.seed); np.random.seed(a.seed)
    torch.backends.cudnn.benchmark = True
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    folddir = os.path.join(a.out, a.fold)
    man = json.load(open(os.path.join(folddir, "manifest.json"), encoding="utf-8"))
    recs = {r["file_name"]: r for r in CD.load_split(a.data)}
    pick = lambda names: [recs[n] for n in names if n in recs]
    tr, va, te = pick(man["train"]), pick(man["valid"]), pick(man["test"])

    modeldir = os.path.join(folddir, "model"); os.makedirs(modeldir, exist_ok=True)
    print(f"fold {a.fold}: train {len(tr)} ({','.join(man['train_sources'])})  "
          f"valid {len(va)}  test {len(te)} ({man['test_source']})")
    print(f"arch {a.arch}  size {a.size}  batch {a.batch}  epochs {a.epochs}  "
          f"device {device}\n", flush=True)

    model = CourtHeatmapNet(a.arch).to(device)
    n_par = sum(p.numel() for p in model.parameters())
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=a.wd)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=a.epochs)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")

    dl = DataLoader(CourtSet(tr, a.size, True), batch_size=a.batch, shuffle=True,
                    num_workers=a.workers, collate_fn=collate, drop_last=len(tr) > a.batch,
                    persistent_workers=a.workers > 0, pin_memory=True)

    best = {"median_px": float("inf"), "epoch": -1}
    hist, t_start = [], time.time()
    torch.cuda.reset_peak_memory_stats() if device.type == "cuda" else None

    for ep in range(1, a.epochs + 1):
        model.train(); tot = 0.0; nb = 0; t0 = time.time()
        for x, pts, _ in dl:
            x = x.to(device, non_blocking=True)
            hm_hw = (a.size // STRIDE, a.size // STRIDE)
            tgt, msk = make_targets(pts.numpy(), hm_hw)
            tgt = torch.from_numpy(tgt).to(device); msk = torch.from_numpy(msk).to(device)
            opt.zero_grad(set_to_none=True)
            with torch.autocast("cuda", dtype=torch.float16,
                                enabled=device.type == "cuda"):
                logits = model(x)
            loss = heatmap_loss(logits.float(), tgt, msk)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            scaler.step(opt); scaler.update()
            tot += loss.detach().item(); nb += 1
        sched.step()

        v_err, v_conf, _ = evaluate(model, va, a.size, device, a.batch)
        med = float(np.median(v_err))
        hist.append({"epoch": ep, "train_loss": tot / max(nb, 1),
                     "val_median_px": med, "val_mean_px": float(v_err.mean()),
                     "lr": sched.get_last_lr()[0], "sec": time.time() - t0})
        star = ""
        if med < best["median_px"]:
            best = {"median_px": med, "epoch": ep,
                    "val_mean_px": float(v_err.mean()),
                    "val_conf_p1": float(np.percentile(v_conf, 1))}
            torch.save({"model": model.state_dict(), "arch": a.arch, "size": a.size,
                        "epoch": ep, "val_median_px": med,
                        "keypoint_order": CD.COURT_KEYPOINT_ORDER},
                       os.path.join(modeldir, "best.pt"))
            star = "  *"
        print(f"ep {ep:>3}  loss {tot/max(nb,1):.5f}  val median {med:7.2f}px  "
              f"mean {v_err.mean():7.2f}px  {time.time()-t0:.0f}s{star}", flush=True)
        if ep - best["epoch"] >= a.patience:
            print(f"early stop: no validation improvement in {a.patience} epochs")
            break

    train_s = time.time() - t_start
    peak_vram = (torch.cuda.max_memory_allocated() / 1024 ** 3
                 if device.type == "cuda" else 0.0)
    print(f"\nbest epoch {best['epoch']}  val median {best['median_px']:.2f}px  "
          f"train {train_s/60:.1f} min  peak VRAM {peak_vram:.2f} GB")

    # ---- single evaluation on the held-out source ----------------------------
    # the checkpoint holds only tensors, ints and strings, so it loads safely without
    # unpickling arbitrary objects
    ck = torch.load(os.path.join(modeldir, "best.pt"), map_location=device,
                    weights_only=True)
    model.load_state_dict(ck["model"]); model.eval()
    print(f"\nevaluating held-out source {man['test_source']} "
          f"({len(te)} images) once ...", flush=True)
    t_err, t_conf, t_pred = evaluate(model, te, a.size, device, a.batch,
                                     want_preds=True)
    metrics = summarise(t_err, t_conf, t_pred, best.get("val_conf_p1"))
    metrics.update({
        "fold": a.fold, "test_source": man["test_source"],
        "train_sources": man["train_sources"],
        "counts": man["counts"],
        "checkpoint": {"epoch": int(ck["epoch"]),
                       "selected_on": "validation median pixel error",
                       "val_median_px": float(ck["val_median_px"])},
        "config": {"arch": a.arch, "params": int(n_par), "input_size": a.size,
                   "heatmap_stride": STRIDE, "batch": a.batch, "epochs_run": len(hist),
                   "lr": a.lr, "weight_decay": a.wd, "optimizer": "AdamW",
                   "scheduler": "CosineAnnealingLR", "amp": "fp16 autocast",
                   "patience": a.patience, "seed": a.seed,
                   "loss": "balanced MSE on sigmoid heatmaps",
                   "augmentation": ["hflip with far/near left-right label swap",
                                    "perspective warp +-4.5%", "rotate +-5deg",
                                    "scale 0.90-1.12", "translate +-5%",
                                    "brightness/contrast/saturation", "gaussian noise",
                                    "mild motion blur"]},
        "court_template_m": {"width": CD.COURT_WIDTH_M, "length": CD.COURT_LENGTH_M,
                             "origin": "net x left sideline"},
        "training": {"minutes": train_s / 60, "peak_vram_gb": peak_vram,
                     "history": hist},
        "validation_note": "validation is a temporal tail of the training clip and "
                           "reads optimistically; it selected the checkpoint and is "
                           "not a generalisation result",
    })
    with open(os.path.join(folddir, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=1)
    with open(os.path.join(folddir, "predictions.json"), "w", encoding="utf-8") as f:
        json.dump({"fold": a.fold, "test_source": man["test_source"],
                   "keypoint_order": CD.COURT_KEYPOINT_ORDER,
                   "predictions": t_pred}, f, indent=1)

    o = metrics["overall"]
    print(f"\nHELD-OUT {man['test_source']}: median {o['median_px']:.2f}px  "
          f"mean {o['mean_px']:.2f}px  p95 {o['p95_px']:.2f}px")
    print("all-4 within: " + "  ".join(f"{k} {100*v:.1f}%"
                                       for k, v in metrics["all4_within"].items()))
    if "geometry" in metrics:
        g = metrics["geometry"]
        print(f"valid quads {g['valid_quadrilaterals']}/{metrics['n_images']} "
              f"({100*g['valid_fraction']:.1f}%)")
    if "homography" in metrics:
        h = metrics["homography"]
        print(f"court error median {h['court_error_cm_median']:.1f} cm")
    print(f"\n-> {os.path.join(folddir, 'metrics.json')}")


if __name__ == "__main__":
    main()
