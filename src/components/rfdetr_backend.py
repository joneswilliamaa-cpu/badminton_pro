"""
One RF-DETR loader and one set of decode helpers, shared by person, racket and shuttle.

WHY THIS EXISTS
    `pipeline.py` and `player_tracking/person_detector.py` each construct RFDETRMedium
    and each unpack a supervision Detections object. That is two copies of the same eight
    lines, and the integration brief forbids a third. Every detector adapter in this
    package builds on this module instead.

WHAT IS REUSED VERBATIM
    `unpack`, `as_list`, `nms` and `tile_origins` are imported from `pipeline` rather
    than reimplemented - they are pure functions with no I/O, they are what the shuttle
    checkpoint was validated against, and re-typing them would risk a subtle divergence
    in exactly the code that restores tile coordinates.

PREPROCESSING
    All three detectors are fed the SAME 640x640 INTER_AREA RGB frame. This is not a
    convenience: the three checkpoints were trained on stretched 640 frames, and the
    `resolution` field (768/1152/1024) is the model's INTERNAL inference size, a
    different thing from the frame handed to predict(). Sharing the tensor removes the
    duplicate preprocessing the brief calls out, and is safe precisely because
    `PersonDetector.preprocess` and `pipeline.decode` already produce byte-identical
    input.
"""
from __future__ import annotations

import os
import sys
from typing import List, Sequence, Tuple

import cv2
import numpy as np
import torch

_HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# validated pure helpers - imported, never re-implemented
from pipeline import as_list, nms, tile_origins, unpack  # noqa: E402

NET = 640           # frame size handed to predict(); matches pipeline.py and PersonDetector


def preprocess_detect(frame_bgr) -> np.ndarray:
    """The single shared detector input. Identical to PersonDetector.preprocess."""
    return cv2.cvtColor(cv2.resize(frame_bgr, (NET, NET), interpolation=cv2.INTER_AREA),
                        cv2.COLOR_BGR2RGB)


def load_rfdetr(weights: str, resolution: int, num_queries: int, fp16: bool,
                batch_size: int):
    """Load once. Never called from inside a frame loop."""
    if not os.path.exists(weights):
        raise SystemExit(f"weights missing: {weights}")
    from rfdetr import RFDETRMedium
    model = RFDETRMedium(pretrain_weights=weights, resolution=int(resolution),
                         num_queries=int(num_queries), num_classes=1,
                         trust_checkpoint=True)
    if fp16:
        model.optimize_for_inference(compile=False, dtype=torch.float16,
                                     batch_size=int(batch_size))
    return model


def scale_to_source(boxes, frame_wh) -> List[List[float]]:
    """640-space -> SOURCE video pixels. Applied at the component boundary, always."""
    W, H = frame_wh
    sx, sy = W / NET, H / NET
    return [[float(x1 * sx), float(y1 * sy), float(x2 * sx), float(y2 * sy)]
            for x1, y1, x2, y2 in boxes]


@torch.inference_mode()
def predict_plain(model, small_rgb: Sequence[np.ndarray], threshold: float
                  ) -> List[Tuple[List[list], List[float]]]:
    """
    Batched full-frame inference. Returns per-frame (boxes_640, scores).

    Padded to len(small_rgb): predict() may return fewer entries for an empty tail, and
    a short return would silently shift every subsequent frame's detections by one.
    """
    out: List[Tuple[List[list], List[float]]] = []
    for det in as_list(model.predict(list(small_rgb), threshold=float(threshold))):
        b, s = unpack(det)
        out.append((b, s))
    while len(out) < len(small_rgb):
        out.append(([], []))
    return out[:len(small_rgb)]


@torch.inference_mode()
def predict_tiled(model, small_rgb: Sequence[np.ndarray], threshold: float,
                  origins: Sequence[Tuple[int, int]], tile: int,
                  nms_iou: float = 0.45,
                  frames_per_batch: int = 1) -> List[Tuple[List[list], List[float]]]:
    """
    Tiled inference. This is `pipeline.run_tiled` restructured to consume a chunk rather
    than the whole video, with the coordinate restoration kept identical:

        tile-local box + (origin_x, origin_y) -> 640-space, then NMS ACROSS TILES,
        PER FRAME.

    Two things here are load-bearing and both are tested.

    1. The `+origin` restoration. An error there produces plausible boxes in the wrong
       place rather than an exception, so it survives every smoke test.
       See test_unified_pipeline.test_tile_coordinate_restoration.

    2. The frame boundary in the flattened tile list, `dets[fi * per + k]`. With
       frames_per_batch > 1 the tiles of several frames are handed to predict() in ONE
       call, and an off-by-one here silently attributes one frame's shuttle to another -
       which is precisely the desynchronisation this whole integration exists to
       prevent. See test_unified_pipeline.test_multi_frame_tile_batching_keeps_frames_separate.

    frames_per_batch mirrors pipeline.py's `--tile-frames`: batching tiles across frames
    keeps the GPU saturated instead of round-tripping Python per frame. The model's
    `optimize_for_inference(batch_size=...)` must equal len(origins) * frames_per_batch.
    """
    per = len(origins)
    out: List[Tuple[List[list], List[float]]] = []
    fpb = max(1, int(frames_per_batch))
    for i in range(0, len(small_rgb), fpb):
        group = small_rgb[i:i + fpb]
        crops = [f[oy:oy + tile, ox:ox + tile] for f in group for ox, oy in origins]
        dets = as_list(model.predict(crops, threshold=float(threshold)))
        for fi in range(len(group)):
            bb, ss = [], []
            for k, (ox, oy) in enumerate(origins):
                j = fi * per + k
                if j >= len(dets):
                    break
                b, s = unpack(dets[j])
                for (x1, y1, x2, y2), sc in zip(b, s):
                    bb.append([x1 + ox, y1 + oy, x2 + ox, y2 + oy])
                    ss.append(float(sc))
            keep = nms(bb, ss, nms_iou)
            out.append(([bb[k] for k in keep], [ss[k] for k in keep]))
    return out
