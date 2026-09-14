"""
Detector adapters: person, racket, shuttle, court.

Each exposes `detect_chunk(...)` over a chunk of frames and returns SOURCE-pixel boxes.
None of them owns a frame loop, opens a video, or holds state across chunks.

The person detector deliberately reuses `player_tracking.person_detector.PersonDetector`
rather than reimplementing person inference on top of `rfdetr_backend`: that class is the
one the tracking and recovery results were measured against, it already emits the
`Detection` dataclass the tracker expects, and forking it would put the validated
operating point at risk for no gain.
"""
from __future__ import annotations

import os
import sys
from typing import List, Optional, Sequence, Tuple

import numpy as np

_HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from player_tracking.court_mapper import CourtMapper           # noqa: E402
from player_tracking.person_detector import PersonDetector     # noqa: E402
from player_tracking.schemas import Detection                  # noqa: E402

from .rfdetr_backend import (NET, load_rfdetr, predict_plain,  # noqa: E402
                             predict_tiled, scale_to_source, tile_origins)


# --------------------------------------------------------------------------- person
class PersonComponent:
    """Adapter over the validated PersonDetector. Returns Detection objects."""

    name = "person"

    def __init__(self, cfg: dict, fp16: bool, batch: int):
        self.impl = PersonDetector(cfg, fp16=fp16, batch=batch)
        d = cfg["detector"]
        self.meta = {"checkpoint": d["weights"], "resolution": int(d["resolution"]),
                     "num_queries": int(d["num_queries"]),
                     "min_confidence": float(d["min_confidence"]),
                     "input_size": NET, "tiled": False,
                     "adapter": "player_tracking.person_detector.PersonDetector"}

    def detect_chunk(self, small_rgb, frame_wh) -> List[List[Detection]]:
        return self.impl.detect_batch(list(small_rgb), frame_wh)


# --------------------------------------------------------------------------- racket
class RacketComponent:
    name = "racket"

    def __init__(self, mcfg: dict, fp16: bool, batch: int):
        self.threshold = float(mcfg["threshold"])
        self.max_det = int(mcfg.get("max_detections", 20))
        self.weights = os.path.join(_HERE, mcfg["weights"])
        self.model = load_rfdetr(self.weights, mcfg["resolution"],
                                 mcfg["num_queries"], fp16, batch)
        self.meta = {"checkpoint": mcfg["weights"],
                     "resolution": int(mcfg["resolution"]),
                     "num_queries": int(mcfg["num_queries"]),
                     "threshold": self.threshold, "input_size": NET, "tiled": False}

    def detect_chunk(self, small_rgb, frame_wh) -> List[List[Tuple[List[float], float]]]:
        raw = predict_plain(self.model, small_rgb, self.threshold)
        out = []
        for boxes, scores in raw:
            if boxes:
                order = np.argsort(scores)[::-1][:self.max_det]
                boxes = [boxes[i] for i in order]
                scores = [float(scores[i]) for i in order]
            out.append(list(zip(scale_to_source(boxes, frame_wh), scores)))
        return out


# -------------------------------------------------------------------------- shuttle
class ShuttleComponent:
    """
    Tiled shuttle detection.

    The 3x3 / 256px / 64px-overlap tiling is NOT a tunable here - it is how the
    checkpoint was trained and validated, and full-frame inference on this model has
    never been measured. `tile_origins(640, 256, 64)` yields [0, 192, 384] per axis,
    i.e. 9 tiles, matching pipeline.py exactly.
    """

    name = "shuttle"

    def __init__(self, mcfg: dict, fp16: bool, chunk: int = 8):
        self.threshold = float(mcfg["threshold"])
        self.tile = int(mcfg["tile"])
        self.overlap = int(mcfg["overlap"])
        self.nms_iou = float(mcfg.get("nms_iou", 0.45))
        axis = tile_origins(NET, self.tile, self.overlap)
        self.origins = [(ox, oy) for oy in axis for ox in axis]
        # tiles from this many frames go to predict() in ONE call (pipeline.py's
        # --tile-frames). Capped at the chunk size, since a call can never span chunks.
        self.frames_per_batch = max(1, min(int(mcfg.get("frames_per_batch", 1)),
                                           int(chunk)))
        self.weights = os.path.join(_HERE, mcfg["weights"])
        # batch_size must equal the number of tiles handed to predict() in one call
        self.model = load_rfdetr(self.weights, mcfg["resolution"], mcfg["num_queries"],
                                 fp16, len(self.origins) * self.frames_per_batch)
        self.meta = {"checkpoint": mcfg["weights"],
                     "resolution": int(mcfg["resolution"]),
                     "num_queries": int(mcfg["num_queries"]),
                     "threshold": self.threshold, "input_size": NET, "tiled": True,
                     "tile": self.tile, "overlap": self.overlap,
                     "tiles_per_frame": len(self.origins),
                     "frames_per_batch": self.frames_per_batch,
                     "tiles_per_predict_call": len(self.origins) * self.frames_per_batch,
                     "tile_origins": [list(o) for o in self.origins],
                     "nms_iou": self.nms_iou}

    def detect_chunk(self, small_rgb, frame_wh) -> List[List[Tuple[List[float], float]]]:
        raw = predict_tiled(self.model, small_rgb, self.threshold, self.origins,
                            self.tile, self.nms_iou, self.frames_per_batch)
        return [list(zip(scale_to_source(b, frame_wh), [float(x) for x in s]))
                for b, s in raw]


# ---------------------------------------------------------------------------- court
class CourtComponent:
    """
    Adapter over the learned 24-point court model. Manual calibration is NOT used.

    Publishes only the IMAGE -> COURT homography. The mapper also computes the inverse,
    but publishing both invites a consumer to pick the wrong one, and every downstream
    need in this pipeline is image -> metres.
    """

    name = "court"

    def __init__(self, cfg: dict, device: Optional[str] = None):
        ckpt = os.path.join(_HERE, cfg["court"]["checkpoint"])
        self.impl = CourtMapper(ckpt, cfg, device=device)
        self.meta = {"checkpoint": cfg["court"]["checkpoint"],
                     "input_size": int(self.impl.size),
                     "keypoints": 24,
                     "max_fit_residual_m": float(cfg["court"]["max_fit_residual_m"]),
                     "keypoint_confidence_floor":
                         float(cfg["court"]["keypoint_confidence_floor"]),
                     "trained_on": list(self.impl.trained_on),
                     "arch": "resnet18+fpn heatmap"}

    def preprocess(self, frame_bgr):
        return self.impl.preprocess(frame_bgr)

    def detect_chunk(self, batch_chw, frame_wh):
        return self.impl.infer_batch(batch_chw, frame_wh)
