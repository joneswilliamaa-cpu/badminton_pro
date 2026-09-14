"""
Court keypoints with torchvision Keypoint R-CNN (ResNet-50 + FPN).

Why this architecture instead of RF-DETR
    RF-DETR *regresses* keypoint coordinates from query embeddings and runs a single
    feature scale at stride 16. Three runs plateaued at 42px median error with the
    accurate keypoints clustered in 17% x 13% of the frame — too little spread for a
    well-conditioned homography.

    Keypoint R-CNN predicts a spatial HEATMAP per keypoint and takes its argmax, over
    FPN features at strides 4/8/16/32. Heatmap argmax localises better than regressed
    coordinates; that is why pose benchmarks are heatmap-based.

    ROI-Align output is raised from the default 14 to 28, doubling the predicted
    heatmap from 56x56 to 112x112. The court box covers ~84% of the frame, so at 56x56
    one heatmap cell spans ~19px of a 1280px frame; at 112x112 it is ~10px. That
    quantisation is the main risk to this approach, so it is worth the memory.

SELECTION METRIC
    Checkpoints are chosen by validation PIXEL ERROR, not by any mAP. Every earlier
    court run was ruined by RF-DETR selecting on box mAP, which saturates instantly
    because the court box is most of the frame. Pixel error is what decides whether a
    homography is possible, so it is what gets optimised for.

Usage
    python train_court_corner.py [--epochs 20] [--batch 2] [--roi 28]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time

import numpy as np
import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "dataset_clean", "court_corner")
OUT = os.path.join(HERE, "runs", "court_corner_krcnn")
NKP = 4


class CourtKP(Dataset):
    """COCO court keypoints -> torchvision detection targets."""

    def __init__(self, split, max_side=1333):
        self.root = os.path.join(DATA, split)
        with open(os.path.join(self.root, "_annotations.coco.json"), encoding="utf-8") as f:
            j = json.load(f)
        imgs = {i["id"]: i for i in j["images"]}
        self.items = []
        for a in j["annotations"]:
            if "keypoints" not in a:
                continue
            x, y, w, h = a["bbox"]
            if w <= 1 or h <= 1:
                continue
            self.items.append((imgs[a["image_id"]]["file_name"], [x, y, x + w, y + h],
                               a["keypoints"]))
        self.max_side = max_side

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        fn, box, kp = self.items[i]
        im = Image.open(os.path.join(self.root, fn)).convert("RGB")
        W, H = im.size
        # cap the long side so 1920x1080 and 1280x720 cost the same; the model's own
        # GeneralizedRCNNTransform would rescale anyway, doing it here keeps memory flat
        s = min(1.0, self.max_side / max(W, H))
        if s < 1.0:
            im = im.resize((int(W * s), int(H * s)), Image.BILINEAR)
        t = torch.from_numpy(np.asarray(im, dtype=np.float32).transpose(2, 0, 1) / 255.0)
        k = np.asarray(kp, dtype=np.float32).reshape(NKP, 3).copy()
        k[:, :2] *= s
        b = np.asarray(box, dtype=np.float32) * s
        # torchvision requires strictly positive box extent
        b[2] = max(b[2], b[0] + 2.0); b[3] = max(b[3], b[1] + 2.0)
        target = {
            "boxes": torch.from_numpy(b).unsqueeze(0),
            "labels": torch.ones(1, dtype=torch.int64),
            "keypoints": torch.from_numpy(k).unsqueeze(0),
        }
        return t, target


def collate(batch):
    return tuple(zip(*batch))


def build(roi_out, trainable_layers=3):
    from torchvision.models.detection import keypointrcnn_resnet50_fpn
    from torchvision.models.detection.keypoint_rcnn import KeypointRCNNPredictor
    from torchvision.ops import MultiScaleRoIAlign

    m = keypointrcnn_resnet50_fpn(
        weights="DEFAULT",             # COCO person-keypoint pretraining
        num_classes=2,                 # background + court
        trainable_backbone_layers=trainable_layers,
    )
    # COCO head predicts 17 joints; swap in a 32-keypoint predictor
    in_ch = m.roi_heads.keypoint_predictor.kps_score_lowres.in_channels
    m.roi_heads.keypoint_predictor = KeypointRCNNPredictor(in_ch, NKP)
    if roi_out != 14:
        m.roi_heads.keypoint_roi_pool = MultiScaleRoIAlign(
            featmap_names=["0", "1", "2", "3"], output_size=roi_out, sampling_ratio=2)
    return m


@torch.no_grad()
def pixel_error(model, ds, device, limit=200):
    """Median L2 keypoint error in pixels — the metric that decides usability."""
    model.eval()
    per, kerr = [], [[] for _ in range(NKP)]
    for i in range(min(limit, len(ds))):
        img, tgt = ds[i]
        out = model([img.to(device)])[0]
        if out["keypoints"].numel() == 0:
            continue
        pred = out["keypoints"][0, :, :2].cpu().numpy()
        gt = tgt["keypoints"][0].numpy()
        v = gt[:, 2] > 0
        if not v.any():
            continue
        d = np.linalg.norm(pred[v] - gt[v, :2], axis=1)
        per.append(float(d.mean()))
        for k in range(NKP):
            if gt[k, 2] > 0:
                kerr[k].append(float(np.linalg.norm(pred[k] - gt[k, :2])))
    if not per:
        return math.inf, 0, 0
    ke = np.array([np.mean(x) if x else 1e9 for x in kerr])
    return float(np.median(per)), int((ke < 20).sum()), int((ke < 10).sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--batch", type=int, default=2)
    ap.add_argument("--roi", type=int, default=28, help="keypoint ROI-Align output size")
    ap.add_argument("--lr", type=float, default=5e-3)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type != "cuda":
        raise SystemExit("No CUDA device.")
    os.makedirs(OUT, exist_ok=True)

    tr = CourtKP("train"); va = CourtKP("valid")
    print(f"train {len(tr)}  valid {len(va)}  |  roi_out={a.roi} "
          f"-> heatmap {a.roi*4}x{a.roi*4}")
    dl = DataLoader(tr, batch_size=a.batch, shuffle=True, num_workers=a.workers,
                    collate_fn=collate, pin_memory=True, persistent_workers=a.workers > 0)

    model = build(a.roi).to(device)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.SGD(params, lr=a.lr, momentum=0.9, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=a.epochs)
    scaler = torch.amp.GradScaler("cuda")

    best = math.inf
    log = []
    for ep in range(a.epochs):
        model.train(); t0 = time.time(); run = 0.0; n = 0
        for imgs, tgts in dl:
            imgs = [i.to(device, non_blocking=True) for i in imgs]
            tgts = [{k: v.to(device) for k, v in t.items()} for t in tgts]
            with torch.amp.autocast("cuda"):
                losses = model(imgs, tgts)
                loss = sum(losses.values())
            if not torch.isfinite(loss):
                continue
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 10.0)
            scaler.step(opt); scaler.update()
            run += float(loss); n += 1
        sched.step()
        med, u20, u10 = pixel_error(model, va, device)
        el = (time.time() - t0) / 60
        star = ""
        if med < best:
            best = med
            torch.save({"model": model.state_dict(), "roi": a.roi, "epoch": ep,
                        "median_px": med}, os.path.join(OUT, "best.pt"))
            star = "  <- best"
        log.append({"epoch": ep, "loss": run / max(n, 1), "median_px": med,
                    "kp_under_20px": u20, "kp_under_10px": u10})
        with open(os.path.join(OUT, "log.json"), "w", encoding="utf-8") as f:
            json.dump(log, f, indent=1)
        print(f"ep {ep:>3}  loss {run/max(n,1):7.4f}  median {med:7.1f}px  "
              f"<20px {u20:>2}/{NKP}  <10px {u10:>2}/{NKP}  {el:.1f}min{star}", flush=True)

    print(f"\nbest median pixel error: {best:.1f}px   (RF-DETR best was 41.9px)")
    print("->", os.path.join(OUT, "best.pt"))


if __name__ == "__main__":
    main()
