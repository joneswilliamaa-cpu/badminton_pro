"""
Court keypoint model: ResNet + FPN heatmap regression.

Why this architecture for this problem
    Four fixed landmarks on a rigid planar object. There is exactly one court, always
    four corners, always the same semantic identity. That removes every reason to pay
    for a detector: no variable instance count, no class assignment, no set matching,
    no no-object class. A per-landmark heatmap gives each corner its own output
    channel, so identity is fixed by construction rather than learned through a
    matching cost.

    FPN matters because the four corners live at different effective scales: the net
    pair sits far away and small, the baseline pair sits near and large. A single-scale
    backbone must compromise between them; the FPN carries stride-4 detail up to the
    head while keeping stride-32 context, which is what lets a corner be localised from
    lines that extend well beyond its neighbourhood.

Output
    4 heatmaps at stride 4, in COURT_KEYPOINT_ORDER:
        0 far_left   1 far_right   2 near_right   3 near_left

Sub-pixel decoding
    argmax alone quantises to the heatmap grid, which is 4 px in input space and would
    dominate the error budget. The peak is refined by a local soft-argmax over a small
    window, which recovers sub-cell precision without a second regression head.
"""
from __future__ import annotations

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision.models.detection.backbone_utils import resnet_fpn_backbone

from court_dataset import NKP

STRIDE = 4          # heatmap resolution relative to input
FPN_CHANNELS = 128
TARGET_SIGMA = 2.0  # Gaussian width in heatmap cells, used to build training targets

# Half-width of the soft-argmax window, in heatmap cells.
#
# Against IDEAL targets a wider window is strictly better, because a small window
# truncates the Gaussian asymmetrically: model-free residual is 0.89 px at window 2,
# 0.22 at 4, 0.02 at 6. On REAL predicted heatmaps the ordering reverses — validation
# median went 2.40 / 2.69 / 2.82 / 3.10 / 3.42 px for windows 2..6 on one fold and rose
# monotonically on the other. A predicted blob is not a clean Gaussian, so the extra
# cells contribute background rather than signal.
#
# Window 2 is therefore selected on VALIDATION data from both folds. The synthetic
# figure is an upper bound that does not materialise; where the two disagree, the
# measurement on real data wins.
DECODE_WINDOW = 2

# Sub-cell refinement. "centroid" takes the weighted mean over DECODE_WINDOW; "logquad"
# fits a parabola to log(heatmap) through the peak, which is exact for a Gaussian and,
# critically, can place the peak OUTSIDE the sampled cells.
#
# That matters because ~50% of this dataset's frames put a court corner within 8 px of
# the image edge, where the target Gaussian is truncated by the frame and a centroid is
# biased inward by 5-7 px. Selected on the validation split that actually contains
# edge-corner frames (fold 1: median 1.362 px logquad vs 2.400 px centroid). On the
# validation split with no edge corners the two differ by 0.17 px, so the fix costs
# almost nothing where it is not needed.
DECODE_METHOD = "logquad"


class CourtHeatmapNet(nn.Module):
    def __init__(self, arch="resnet18", pretrained=True, nkp=NKP,
                 fpn_channels=FPN_CHANNELS):
        super().__init__()
        weights = "IMAGENET1K_V1" if pretrained else None
        # trainable_layers=5 unfreezes the stem too: the source domain (broadcast
        # badminton courts) is far from ImageNet and the dataset is small enough that
        # full fine-tuning costs little.
        self.backbone = resnet_fpn_backbone(
            backbone_name=arch, weights=weights, trainable_layers=5,
            returned_layers=[1, 2, 3, 4], )
        self.arch = arch
        c = self.backbone.out_channels          # 256 from torchvision's FPN

        self.lateral = nn.ModuleList([
            nn.Sequential(nn.Conv2d(c, fpn_channels, 1, bias=False),
                          nn.BatchNorm2d(fpn_channels), nn.ReLU(inplace=True))
            for _ in range(4)])
        self.head = nn.Sequential(
            nn.Conv2d(fpn_channels, fpn_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(fpn_channels), nn.ReLU(inplace=True),
            nn.Conv2d(fpn_channels, fpn_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(fpn_channels), nn.ReLU(inplace=True),
            nn.Conv2d(fpn_channels, nkp, 1),
        )
        # start with near-zero heatmaps so early training is not dominated by a
        # large arbitrary bias against an almost-everywhere-zero target
        nn.init.normal_(self.head[-1].weight, std=0.001)
        nn.init.constant_(self.head[-1].bias, -2.19)   # sigmoid(-2.19) ~ 0.1

    def forward(self, x):
        feats = self.backbone(x)                       # dict: '0','1','2','3','pool'
        keys = ["0", "1", "2", "3"]
        target = feats["0"].shape[-2:]                 # stride 4
        fused = None
        for i, k in enumerate(keys):
            f = self.lateral[i](feats[k])
            if f.shape[-2:] != target:
                f = F.interpolate(f, size=target, mode="bilinear",
                                  align_corners=False)
            fused = f if fused is None else fused + f
        return self.head(fused)                        # logits, (B, NKP, H/4, W/4)


def make_targets(keypoints_px, out_hw, stride=STRIDE, sigma=2.0):
    """
    Gaussian target heatmaps.

    Args:
        keypoints_px: (B, NKP, 2) in input-image pixels.
        out_hw: (H, W) of the heatmap.

    Returns:
        (B, NKP, H, W) float32 with peak 1.0 at each keypoint, and a (B, NKP) mask
        that is 0 where the keypoint falls outside the heatmap.
    """
    B, K, _ = keypoints_px.shape
    H, W = out_hw
    ys = np.arange(H, dtype=np.float32)[None, :, None]
    xs = np.arange(W, dtype=np.float32)[None, None, :]
    out = np.zeros((B, K, H, W), np.float32)
    mask = np.ones((B, K), np.float32)
    for b in range(B):
        cx = keypoints_px[b, :, 0] / stride
        cy = keypoints_px[b, :, 1] / stride
        inside = (cx >= 0) & (cx < W) & (cy >= 0) & (cy < H)
        mask[b] = inside.astype(np.float32)
        d2 = ((xs - cx[:, None, None]) ** 2 + (ys - cy[:, None, None]) ** 2)
        out[b] = np.exp(-d2 / (2.0 * sigma ** 2)) * inside[:, None, None]
    return out, mask


def _log_quadratic_peak(v, i, n):
    """
    Sub-cell peak of a Gaussian sampled at integer cells, from three log values.

    log of a Gaussian is a parabola, so three samples locate its vertex exactly. The
    vertex may fall OUTSIDE the sampled cells, which is the whole point: when a
    keypoint sits on the image edge its heatmap blob is truncated by the frame and the
    true peak lies beyond the last cell. A centroid can never report a position it has
    no samples for and is biased inward; a parabola extrapolates to it.

    Args:
        v: 1-D array of heatmap values along one axis.
        i: index of the maximum.
        n: length of the axis.

    Returns:
        Sub-cell coordinate along that axis.
    """
    # take three consecutive samples; when the peak is against a border, slide the
    # triplet inward and let the vertex extrapolate back out past the edge
    a = min(max(i, 1), n - 2)
    lo, mid, hi = (max(v[a - 1], 1e-9), max(v[a], 1e-9), max(v[a + 1], 1e-9))
    lo, mid, hi = np.log(lo), np.log(mid), np.log(hi)
    denom = lo - 2.0 * mid + hi
    if abs(denom) < 1e-12:
        return float(i)
    delta = 0.5 * (lo - hi) / denom
    # a well-formed parabola puts the vertex within a couple of cells; anything wilder
    # means the blob is not Gaussian and the raw argmax is the safer answer
    if not np.isfinite(delta) or abs(delta) > 4.0:
        return float(i)
    return float(a + delta)


def decode(heatmaps, stride=STRIDE, window=DECODE_WINDOW, method=DECODE_METHOD):
    """
    Peaks -> keypoints in input-image pixels, with confidence.

    Args:
        heatmaps: (B, NKP, H, W) tensor of probabilities (post-sigmoid).

    Returns:
        coords (B, NKP, 2) float numpy in input pixels, conf (B, NKP) float numpy.
    """
    hm = heatmaps.detach().float().cpu().numpy()
    B, K, H, W = hm.shape
    coords = np.zeros((B, K, 2), np.float64)
    conf = np.zeros((B, K), np.float64)
    for b in range(B):
        for k in range(K):
            m = hm[b, k]
            iy, ix = np.unravel_index(int(np.argmax(m)), m.shape)
            conf[b, k] = float(m[iy, ix])
            if method == "logquad":
                cx = _log_quadratic_peak(m[iy, :], ix, W)
                cy = _log_quadratic_peak(m[:, ix], iy, H)
                coords[b, k] = [cx * stride, cy * stride]
                continue
            y0, y1 = max(0, iy - window), min(H, iy + window + 1)
            x0, x1 = max(0, ix - window), min(W, ix + window + 1)
            patch = m[y0:y1, x0:x1].astype(np.float64)
            s = patch.sum()
            if s <= 1e-9:
                coords[b, k] = [ix * stride, iy * stride]
                continue
            yy = np.arange(y0, y1)[:, None]
            xx = np.arange(x0, x1)[None, :]
            cy = float((patch * yy).sum() / s)
            cx = float((patch * xx).sum() / s)
            # make_targets encodes with cx = x / stride, so the exact inverse is
            # x = cx * stride. An earlier version added half a cell here, which is the
            # centre-aligned convention and does not match the encoder — it put a
            # constant +stride/2 = +2.0 px on every prediction in both axes. Proven
            # model-free by court_coord_test.py; keep the two functions in step.
            coords[b, k] = [cx * stride, cy * stride]
    return coords, conf


def heatmap_loss(logits, target, mask):
    """
    Balanced MSE on probabilities.

    A 4-px Gaussian occupies well under 1% of a 160x160 heatmap, so a plain mean over
    all pixels is ~99% background and the network converges to predicting zero
    everywhere. Foreground and background are therefore averaged separately and summed,
    which keeps the peak in the gradient without hand-tuned positive weighting.
    """
    prob = torch.sigmoid(logits)
    fg = (target > 0.01).float()
    bg = 1.0 - fg
    m = mask[:, :, None, None]
    se = (prob - target) ** 2 * m
    n_fg = (fg * m).sum().clamp(min=1.0)
    n_bg = (bg * m).sum().clamp(min=1.0)
    return (se * fg).sum() / n_fg + (se * bg).sum() / n_bg
