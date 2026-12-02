"""
Image <-> court-metre mapping, gated on the court model's own validity signal.

The homography comes from the 24-point full-court model (court_dataset_full,
court_train_full). Using that model rather than the older 4-corner one is not an
arbitrary preference: the 4-corner model cannot tell a correct court from a plausible
wrong one, because any four points form a quadrilateral. The 24-point model is
over-determined against an 8-DOF homography, so its fit residual is a genuine
self-validation signal — measured at 4-6 cm on correct courts and metres on wrong ones.

That residual is exactly what the tracker needs to answer "is the court trustworthy
this frame?", which is why court association can be switched off per frame instead of
per clip. On a highlights reel that cuts to a side-on replay camera, the court is
rejected for those frames and the tracker falls back to IoU + motion automatically.

Camera motion
    The homography is recomputed EVERY frame, so court coordinates are inherently
    pan/zoom compensated: a player standing still on a panning camera moves in image
    pixels but not in court metres. This is why court-coordinate association is the
    project's answer to the camera-motion requirement, rather than a separate global
    motion estimator.
"""
from __future__ import annotations

import dataclasses
from typing import Optional, Tuple

import cv2
import numpy as np
import torch

import court_dataset_full as CF
from court_model import CourtHeatmapNet, decode

MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


@dataclasses.dataclass
class CourtFrame:
    valid: bool
    fit_residual_m: Optional[float]
    n_points: int
    confidence: float
    H_img_to_court: Optional[np.ndarray]
    H_court_to_img: Optional[np.ndarray]
    reason: str = ""

    def image_to_court(self, xy) -> Optional[Tuple[float, float]]:
        if not self.valid or self.H_img_to_court is None:
            return None
        p = np.array([[[float(xy[0]), float(xy[1])]]], np.float64)
        q = cv2.perspectiveTransform(p, self.H_img_to_court).reshape(2)
        if not np.all(np.isfinite(q)):
            return None
        return (float(q[0]), float(q[1]))

    def to_dict(self):
        return {"valid": bool(self.valid),
                "confidence": round(float(self.confidence), 4),
                "fit_residual_m": (None if self.fit_residual_m is None
                                   else round(float(self.fit_residual_m), 4)),
                "n_points": int(self.n_points),
                "reason": self.reason}


class CourtMapper:
    def __init__(self, ckpt_path, cfg, device=None):
        self.cfg = cfg
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        ck = torch.load(ckpt_path, map_location=self.device, weights_only=True)
        if ck.get("nkp") != CF.NKP:
            raise SystemExit(f"court checkpoint has {ck.get('nkp')} keypoints, "
                             f"expected {CF.NKP}")
        self.size = int(ck.get("size", 640))
        self.model = CourtHeatmapNet(arch=ck.get("arch", "resnet18"),
                                     nkp=CF.NKP, pretrained=False).to(self.device)
        self.model.load_state_dict(ck["model"])
        self.model.eval()
        self.trained_on = ck.get("trained_on", [])

    def preprocess(self, frame_bgr):
        img = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        img = cv2.resize(img, (self.size, self.size), interpolation=cv2.INTER_LINEAR)
        return ((img.astype(np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1).copy()

    @torch.no_grad()
    def infer_batch(self, batch_chw, frame_wh):
        """batch_chw: (B,3,S,S) float32. Returns list[CourtFrame]."""
        W, H = frame_wh
        x = torch.from_numpy(np.stack(batch_chw)).to(self.device)
        coords, conf = decode(torch.sigmoid(self.model(x)))
        out = []
        for j in range(len(coords)):
            pts = coords[j] * [W / self.size, H / self.size]
            used = conf[j] > self.cfg["court"]["keypoint_confidence_floor"]
            # PUBLISH THE HOMOGRAPHY THAT WAS VALIDATED. Validity used to come from this
            # image->court fit while the published homography was a second, independent
            # court->image RANSAC fit (3 px) that nothing checked: with ~45% of keypoints wrong
            # a frame could pass at 0.16 m and publish a court misplaced by 0.5-0.6 m
            # (tests/test_court_published_homography.py; 3 of 840 generated trials). Publishing
            # the validated fit makes `fit_residual_m` the published homography's own residual;
            # on clean keypoints its error is the same (0.0130 vs 0.0134 m mean).
            res, n, Hv = CF.court_fit(pts, used)
            med_conf = float(np.median(conf[j]))
            if res is None:
                out.append(CourtFrame(False, None, int(n), med_conf, None, None,
                                      "too few confident keypoints"))
                continue
            bound = self.cfg["court"]["max_fit_residual_m"]
            ok = res <= bound
            Hi, Hc = Hv, None
            try:
                Hc = np.linalg.inv(Hi)
            except np.linalg.LinAlgError:
                Hi = Hc = None
            if Hi is None:
                ok = False
            reason = ("" if ok else
                      "homography not invertible" if Hi is None else
                      f"fit residual {res * 100:.0f} cm exceeds {bound * 100:.0f} cm")
            out.append(CourtFrame(bool(ok), float(res), int(n), med_conf, Hi, Hc, reason))
        return out


def court_polygon_m(margin_m: float):
    """Playable court rectangle expanded by a margin, in court metres."""
    W, L = CF.COURT_WIDTH_M, CF.COURT_LENGTH_M
    m = float(margin_m)
    return np.array([[-m, -m], [W + m, -m], [W + m, L + m], [-m, L + m]], np.float64)


def inside_court(court_xy, margin_m: float) -> bool:
    if court_xy is None:
        return False
    x, y = court_xy
    return (-margin_m <= x <= CF.COURT_WIDTH_M + margin_m
            and -margin_m <= y <= CF.COURT_LENGTH_M + margin_m)


def court_half(court_xy) -> Optional[str]:
    """'far' or 'near' relative to the net. None when the court position is unknown."""
    if court_xy is None:
        return None
    return "far" if court_xy[1] < CF.COURT_LENGTH_M / 2.0 else "near"
