"""
Train and evaluate one full-court LOSO fold.

The full-court, 24-keypoint counterpart of court_train_loso.py. That script trains four
net-relative corners on a 6.10 x 6.70 m near-half template; this one trains 24 line
intersections on the 6.10 x 13.40 m full court defined in court_dataset_full.py. The
two are not interchangeable — see the CONVENTION CONFLICT note in that module.

Why 24 points rather than 4
    Not for accuracy. For falsifiability. Four points always form a plausible
    quadrilateral, so a four-corner prediction carries no internal evidence that it
    landed on a court at all; benchmark/court_readiness.md records the consequence,
    a court drawn across a football pitch that passed every geometry check applied to
    it. Twenty-four points against an 8-DOF homography are massively over-determined
    and can only agree to a few centimetres if they really are on a regulation court.
    court_dataset_full.court_fit_residual() turns that into the gate: real labels score
    0.09 m, random points 10.19 m.

Discipline enforced here, unchanged from court_train_loso.py:
    - the fold's source clip is the only grouping unit; frames are never split
    - the checkpoint is selected on VALIDATION median pixel error only
    - the held-out clip is evaluated exactly ONCE, after training finishes
    - the source dataset is opened read-only

Visibility is not optional here
    Keypoint presence is clip-dependent, not random: the tightly framed broadcasts cut
    off the near court entirely (correction 3 in court_dataset_full). Every loss and
    every metric in this file is masked on visibility. Feeding zero-filled targets for
    absent points would train the model to place them at the origin.

Augmentation differs from the four-corner script in one way. That script rejects any
warp that pushes a corner out of frame, which is affordable with four points on a half
court. With 24 points spanning the full court, many frames already have points on or
past the edge, so instead a warped point that leaves the frame is DEMOTED to invisible
and the warp is rejected only if too few points survive. Nothing is ever invented.

Usage
    python court_train_full.py --fold 1                    # fold index, or
    python court_train_full.py --fold s-Ashith             # clip-name prefix
    python court_train_full.py --list                      # show the folds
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

import court_dataset_full as CF
from court_model import (CourtHeatmapNet, DECODE_WINDOW, STRIDE, decode,
                         heatmap_loss, make_targets)

HERE = os.path.dirname(os.path.abspath(__file__))
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)

# Fewest visible keypoints a frame may carry and still be useful. A homography needs 4;
# this leaves margin so a frame still constrains the fit after augmentation losses.
MIN_VISIBLE = 8

# Fit residual above which a predicted court is rejected as "not a court". The label
# noise floor on real clips is 4-6 cm and random points score ~10 m, so anywhere in
# between separates cleanly; 0.5 m is ~10x the noise floor and ~20x below chance.
GATE_RESIDUAL_M = 0.50


# --------------------------------------------------------------------- data
class CourtSetFull(Dataset):
    def __init__(self, records, size, train):
        self.recs, self.size, self.train = records, size, train

    def __len__(self):
        return len(self.recs)

    def _geometric(self, img, pts, vis, rng):
        """Random homography. Returns (img, pts, vis) with out-of-frame points demoted."""
        H, W = img.shape[:2]
        for _ in range(8):
            M = np.eye(3, dtype=np.float64)
            flipped = rng.random() < 0.5
            if flipped:
                M = np.array([[-1, 0, W - 1], [0, 1, 0], [0, 0, 1]], np.float64) @ M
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
            v = vis.copy()
            if flipped:
                q = q[CF.HFLIP_PERM]
                v = v[CF.HFLIP_PERM]
            # a point warped out of frame is unlabelled, not misplaced
            inside = ((q[:, 0] > -W * 0.02) & (q[:, 0] < W * 1.02) &
                      (q[:, 1] > -H * 0.02) & (q[:, 1] < H * 1.02))
            v = v & inside
            if v.sum() < MIN_VISIBLE:
                continue
            if not self._orientation_ok(q, v):
                continue
            out = cv2.warpPerspective(img, M, (W, H), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_REPLICATE)
            q[~v] = 0.0
            return out, q, v
        return img, pts, vis

    @staticmethod
    def _orientation_ok(q, v):
        """The camera is always behind the near baseline, so the far court must stay
        above the near court. Catches a warp that mirrored the court vertically."""
        far = [CF.COURT_KEYPOINT_ORDER.index(n)
               for n in ("far_base_centre", "far_base_left_singles",
                         "far_base_right_singles")]
        near = [CF.COURT_KEYPOINT_ORDER.index(n)
                for n in ("near_base_centre", "near_base_left_singles",
                          "near_base_right_singles")]
        f = [q[i, 1] for i in far if v[i]]
        n = [q[i, 1] for i in near if v[i]]
        if not f or not n:
            return True          # cannot tell; the fit residual will catch real breakage
        return float(np.mean(f)) < float(np.mean(n))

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
        pts = np.asarray(r["keypoints"], np.float64).copy()
        vis = np.asarray(r["visibility"], np.int64) > 0

        if self.train:
            rng = np.random.default_rng()
            img, pts, vis = self._geometric(img, pts, vis, rng)
            img = self._photometric(img, rng)

        H, W = img.shape[:2]
        if (W, H) != (self.size, self.size):
            sx, sy = self.size / W, self.size / H
            img = cv2.resize(img, (self.size, self.size), interpolation=cv2.INTER_LINEAR)
            pts = pts * [sx, sy]
        pts[~vis] = 0.0

        x = (img.astype(np.float32) / 255.0 - MEAN) / STD
        return (torch.from_numpy(x.transpose(2, 0, 1).copy()),
                torch.from_numpy(pts.astype(np.float32)),
                torch.from_numpy(vis.astype(np.float32)), i)


def collate(batch):
    xs, ps, vs, idx = zip(*batch)
    return torch.stack(xs), torch.stack(ps), torch.stack(vs), list(idx)


# ------------------------------------------------------------------ metrics
def court_error(pred, gt, pred_vis, gt_vis):
    """
    Court-coordinate agreement between the predicted and ground-truth homographies.

    Unlike the four-point case, both homographies here are OVER-determined, so their
    own reprojection residuals are meaningful and are reported alongside. The headline
    number is still the same quantity the four-corner script reports: a grid of court
    positions projected to pixels through the ground-truth homography and read back
    through the predicted one, which is the error a downstream player position carries.
    """
    both = pred_vis & gt_vis
    if both.sum() < 6:
        return None
    Hg, _ = cv2.findHomography(CF.TEMPLATE_M[both], gt[both], cv2.RANSAC, 3.0)
    Hp, _ = cv2.findHomography(CF.TEMPLATE_M[both], pred[both], cv2.RANSAC, 3.0)
    if Hg is None or Hp is None:
        return None
    try:
        Hp_inv = np.linalg.inv(Hp)
    except np.linalg.LinAlgError:
        return None
    grid = np.array([[x, y]
                     for x in np.linspace(0.3, CF.COURT_WIDTH_M - 0.3, 5)
                     for y in np.linspace(0.3, CF.COURT_LENGTH_M - 0.3, 13)],
                    np.float64)

    def proj(H, p):
        q = (H @ np.hstack([p, np.ones((len(p), 1))]).T).T
        return q[:, :2] / q[:, 2:3]

    px_true = proj(Hg, grid)
    m_read = proj(Hp_inv, px_true)
    px_pred = proj(Hp, grid)
    return {"court_error_m": float(np.median(np.linalg.norm(m_read - grid, axis=1))),
            "court_px_error": float(np.median(np.linalg.norm(px_pred - px_true, axis=1)))}


@torch.no_grad()
def evaluate(model, records, size, device, batch=8, conf_thr=0.15):
    """Median pixel error over VISIBLE keypoints, plus the court-fit gate verdict."""
    model.eval()
    ds = CourtSetFull(records, size, train=False)
    dl = DataLoader(ds, batch_size=batch, shuffle=False, num_workers=0,
                    collate_fn=collate)
    per_kp = [[] for _ in range(CF.NKP)]
    frame_med, fit_res, gate_pass, court_m, n_used = [], [], [], [], []
    for x, pts, vis, _ in dl:
        logits = model(x.to(device))
        prob = torch.sigmoid(logits)
        coords, conf = decode(prob)
        gt = pts.numpy()
        gv = vis.numpy() > 0
        for b in range(len(coords)):
            m = gv[b]
            if m.sum() == 0:
                continue
            d = np.linalg.norm(coords[b][m] - gt[b][m], axis=1)
            frame_med.append(float(np.median(d)))
            for j, i in enumerate(np.flatnonzero(m)):
                per_kp[i].append(float(d[j]))
            pv = conf[b] > conf_thr
            res, n = CF.court_fit_residual(coords[b], pv)
            n_used.append(n)
            if res is not None:
                fit_res.append(res)
                gate_pass.append(res <= GATE_RESIDUAL_M)
            else:
                gate_pass.append(False)
            ce = court_error(coords[b], gt[b], pv, m)
            if ce:
                court_m.append(ce["court_error_m"])
    out = {
        "n_frames": len(frame_med),
        "median_px": float(np.median(frame_med)) if frame_med else float("nan"),
        "p90_px": float(np.percentile(frame_med, 90)) if frame_med else float("nan"),
        "gate_pass_rate": float(np.mean(gate_pass)) if gate_pass else 0.0,
        "median_fit_residual_m": float(np.median(fit_res)) if fit_res else float("nan"),
        "median_court_error_m": float(np.median(court_m)) if court_m else float("nan"),
        "median_points_used": float(np.median(n_used)) if n_used else 0.0,
        "per_keypoint_median_px": {
            CF.COURT_KEYPOINT_ORDER[i]: (float(np.median(v)) if v else None)
            for i, v in enumerate(per_kp)},
    }
    return out


# -------------------------------------------------------------------- train
def resolve_fold(folds, spec):
    if spec is None:
        raise SystemExit("--fold is required; use --list to see the options")
    if spec.isdigit():
        i = int(spec)
        if not 0 <= i < len(folds):
            raise SystemExit(f"fold index {i} out of range 0..{len(folds) - 1}")
        return folds[i]
    hits = [f for f in folds if f["test_source"].lower().startswith(spec.lower())]
    if len(hits) != 1:
        raise SystemExit(f"--fold {spec!r} matched {len(hits)} folds; use --list")
    return hits[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fold", default=None,
                    help="fold index, a prefix of the held-out clip name, or 'all' to "
                         "train the production model on every clip at once")
    ap.add_argument("--list", action="store_true", help="list folds and exit")
    ap.add_argument("--data", default=CF.DATA_DIR)
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "court_full"))
    ap.add_argument("--arch", default="resnet18", choices=["resnet18", "resnet34"])
    ap.add_argument("--size", type=int, default=640)
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--wd", type=float, default=1e-4)
    ap.add_argument("--patience", type=int, default=15)
    ap.add_argument("--seed", type=int, default=20260820)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--reject-outliers", action="store_true",
                    help="also run flag_geometric_outliers() on the labels")
    args = ap.parse_args()

    records = CF.load_split(args.data)
    if args.reject_outliers:
        n = CF.flag_geometric_outliers(records)
        print(f"geometric outlier rejection demoted {n} keypoints")
    records = [r for r in records if (r["visibility"] > 0).sum() >= MIN_VISIBLE]
    folds = CF.loso_folds(records)

    if args.list:
        for i, f in enumerate(folds):
            print(f"{i}  test on {f['test_source']}  "
                  f"train {len(f['train'])} valid {len(f['valid'])} "
                  f"test {len(f['test'])}")
        return

    production = str(args.fold).lower() == "all"
    if production:
        fold = CF.all_clips_split(records)
    else:
        fold = resolve_fold(folds, args.fold)
        leak = CF.check_leakage(fold, records)
        if leak:
            raise SystemExit(f"fold leaks source clips across the boundary: {leak}")

    by_name = {r["file_name"]: r for r in records}
    tr = [by_name[f] for f in fold["train"]]
    va = [by_name[f] for f in fold["valid"]]
    te = [by_name[f] for f in fold["test"]]

    if production:
        out_dir = os.path.join(args.out, "production_all_clips")
        os.makedirs(os.path.join(out_dir, "model"), exist_ok=True)
        print(f"PRODUCTION model — training on all {len(fold['sources'])} usable clips")
        for s in fold["sources"]:
            print(f"    {s[:66]}")
        print(f"train {len(tr)}  valid {len(va)}   no held-out clip")
        print("validation measures memorisation of cameras already seen, NOT "
              "generalisation;\nthe LOSO folds are the honest estimate.")
    else:
        tag = fold["test_source"][:40]
        out_dir = os.path.join(args.out, f"fold_test_on_{tag}")
        os.makedirs(os.path.join(out_dir, "model"), exist_ok=True)
        print(f"fold: test on {fold['test_source']}")
        print(f"train {len(tr)}  valid {len(va)}  test {len(te)}   leakage none")

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = CourtHeatmapNet(arch=args.arch, nkp=CF.NKP).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.wd)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs)
    scaler = torch.amp.GradScaler("cuda", enabled=(device == "cuda"))

    dl = DataLoader(CourtSetFull(tr, args.size, train=True), batch_size=args.batch,
                    shuffle=True, num_workers=args.workers, collate_fn=collate,
                    drop_last=True, persistent_workers=args.workers > 0)

    best, best_epoch, history = float("inf"), -1, []
    for epoch in range(args.epochs):
        model.train()
        t0, tot, nb = time.time(), 0.0, 0
        for x, pts, vis, _ in dl:
            x = x.to(device, non_blocking=True)
            hm_hw = (args.size // STRIDE, args.size // STRIDE)
            tgt, msk = make_targets(pts.numpy(), hm_hw)
            # inside-the-heatmap mask AND labelled-visible mask
            msk = msk * vis.numpy()
            tgt = torch.from_numpy(tgt).to(device)
            msk = torch.from_numpy(msk).to(device)
            opt.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=(device == "cuda")):
                loss = heatmap_loss(model(x), tgt, msk)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            tot += float(loss.detach())
            nb += 1
        sched.step()

        val = evaluate(model, va, args.size, device, args.batch)
        history.append({"epoch": epoch, "loss": tot / max(nb, 1), **val})
        print(f"epoch {epoch:3d}  loss {tot / max(nb, 1):.5f}  "
              f"val median {val['median_px']:.2f} px  "
              f"fit {val['median_fit_residual_m']:.3f} m  "
              f"gate {val['gate_pass_rate'] * 100:.1f}%  "
              f"{time.time() - t0:.0f}s")

        if val["median_px"] < best:
            best, best_epoch = val["median_px"], epoch
            torch.save({"model": model.state_dict(), "arch": args.arch,
                        "nkp": CF.NKP, "size": args.size, "epoch": epoch,
                        "val_median_px": best,
                        "test_source": fold["test_source"],
                        "trained_on": fold.get("sources", []),
                        "keypoint_order": CF.COURT_KEYPOINT_ORDER,
                        "template_m": CF.TEMPLATE_M.tolist()},
                       os.path.join(out_dir, "model", "best.pt"))
        if epoch - best_epoch >= args.patience:
            print(f"early stop: no improvement for {args.patience} epochs")
            break

    # the held-out clip is read exactly once, now that training is over
    # the checkpoint holds only tensors, strings, numbers and lists, so it loads under
    # the restricted unpickler; never widen this to weights_only=False
    ck = torch.load(os.path.join(out_dir, "model", "best.pt"), map_location=device,
                    weights_only=True)
    model.load_state_dict(ck["model"])

    test = None
    if te:
        test = evaluate(model, te, args.size, device, args.batch)
        print(f"\nTEST on {fold['test_source']}  (checkpoint epoch {ck['epoch']})")
        print(f"  median {test['median_px']:.2f} px   p90 {test['p90_px']:.2f} px")
        print(f"  court error {test['median_court_error_m']:.3f} m")
        print(f"  fit residual {test['median_fit_residual_m']:.3f} m   "
              f"gate pass {test['gate_pass_rate'] * 100:.1f}%")
    else:
        v = history[best_epoch] if best_epoch < len(history) else history[-1]
        print(f"\nPRODUCTION model saved  (checkpoint epoch {ck['epoch']})")
        print(f"  val median {v['median_px']:.2f} px   p90 {v['p90_px']:.2f} px")
        print(f"  val court error {v['median_court_error_m']:.3f} m")
        print(f"  val fit residual {v['median_fit_residual_m']:.3f} m   "
              f"gate pass {v['gate_pass_rate'] * 100:.1f}%")
        print("  NOT a generalisation number — every clip above is in training.")

    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump({"fold": fold["test_source"],
                   "trained_on": fold.get("sources", []),
                   "production": production, "args": vars(args),
                   "best_epoch": ck["epoch"], "val_median_px": best,
                   "test": test, "history": history}, f, indent=2)


if __name__ == "__main__":
    main()
