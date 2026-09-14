"""
Top-down COCO-17 player pose estimation over EXISTING tracker boxes.

WHAT THIS IS NOT
    It is not a person detector. It never proposes a box, never filters a track, and
    never changes an identity. It consumes boxes the tracker already produced and
    returns one result slot per input box, in the same order. `torchvision`'s
    KeypointRCNN was rejected for exactly this reason - it carries its own RPN, so
    wiring it in would have created a second, unvalidated person detector alongside
    the one every tracking result in this project was measured against.

THE PROVENANCE RULE, AND WHY IT IS THE WHOLE POINT
    Between 7% and 75% of reportable player records (measured, four production clips)
    are Kalman PREDICTIONS - the detector did not see that player on that frame. Posing
    a predicted box would emit seventeen coordinates with plausible confidences for a
    person nobody observed, and no downstream consumer could tell the difference. So
    pose is attempted only for tracks whose provenance is in `provenance_allowlist`
    (default: "detected" only) and is otherwise an explicit null.

    `recovered` is NOT in the default allowlist. It is a real low-confidence detector
    observation, so an argument exists for including it - it is a config key rather
    than a constant for that reason - but the default follows the stated production
    rule literally, and the benchmark measures what including it would cost.

    Nothing is ever carried forward. This class holds no per-frame pose state, so a
    frame where inference fails yields null, never the previous frame's skeleton.

FP16 INFERENCE, FP32 POST-PROCESSING
    The transformer runs in FP16. `post_process_pose_estimation` is numpy-based and
    raises `TypeError: array type dtype('float16') not supported`, so the heatmaps -
    and only the heatmaps - are cast to FP32 at the boundary. FP16 is not disabled to
    work around this; see `test_fp16_inference_with_fp32_post_processing`.

COORDINATES
    Input boxes and output keypoints are both SOURCE VIDEO PIXELS. The HF processor
    encodes each box as (center, scale) and inverts that affine transform during
    post-processing, so no coordinate maths is duplicated here. That inversion is
    verified by a translation-equivariance test rather than assumed.
"""
from __future__ import annotations

import math
import os
import time
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

# Canonical COCO-17 order. This is the contract: per-keypoint records carry only
# x/y/confidence, and this tuple is what indexes them. It is published in the run
# manifest so a consumer never has to guess the order.
COCO17_KEYPOINT_NAMES = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
)
N_KEYPOINTS = 17

# Pose provenance vocabulary. "measured" is the ONLY value this module can emit.
# Anything reused, interpolated or carried forward would need its own value and is
# deliberately not implemented.
POSE_MEASURED = "measured"
POSE_SOURCES = (POSE_MEASURED,)

# Why a pose slot is null. Recorded per frame in aggregate so the benchmark can
# attribute every missing pose rather than reporting an unexplained coverage gap.
SKIP_PROVENANCE = "skipped_provenance"
SKIP_DEGENERATE_BOX = "skipped_degenerate_box"
FAIL_INFERENCE = "failed_inference"
FAIL_INVALID_OUTPUT = "failed_invalid_output"
POSE_OK = "ok"

# A box smaller than this in either dimension cannot support a 256x192 crop with any
# real signal, and a zero-size box makes `box_to_center_and_scale` produce scale 0,
# which turns the inverse affine transform into NaN. This is a validity floor, not a
# tuned quality threshold: it exists to keep degenerate geometry out of the model.
MIN_BOX_SIDE_PX = 2.0


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def box_is_usable(box, frame_wh) -> bool:
    """
    True when a box can be cropped and inverted safely.

    Rejects non-finite values, inverted or zero-area boxes, and boxes lying entirely
    outside the frame. A box that merely extends past an edge is fine - the processor
    pads - so only a complete miss is rejected.
    """
    if box is None or len(box) != 4:
        return False
    if not all(_finite(v) for v in box):
        return False
    x1, y1, x2, y2 = [float(v) for v in box]
    if (x2 - x1) < MIN_BOX_SIDE_PX or (y2 - y1) < MIN_BOX_SIDE_PX:
        return False
    w, h = frame_wh
    if x2 <= 0 or y2 <= 0 or x1 >= float(w) or y1 >= float(h):
        return False
    return True


def xyxy_to_xywh(box) -> List[float]:
    x1, y1, x2, y2 = [float(v) for v in box]
    return [x1, y1, x2 - x1, y2 - y1]


class PoseResult:
    """One player's pose, or an explicit reason there is none."""

    __slots__ = ("keypoints", "status", "model")

    def __init__(self, keypoints=None, status=POSE_OK, model=""):
        self.keypoints = keypoints          # list[(x, y, conf)] or None
        self.status = status
        self.model = model

    @property
    def ok(self) -> bool:
        return self.keypoints is not None

    def to_record(self) -> Optional[dict]:
        """
        The additive `players[].pose` value. None when there is no measurement.

        `source` is hard-coded to "measured" and cannot be set by a caller: the only
        way to obtain a non-null pose record is to have actually run the model on a
        real crop this frame.
        """
        if self.keypoints is None:
            return None
        return {
            "keypoints": [{"x": round(float(x), 2), "y": round(float(y), 2),
                           "confidence": round(float(c), 4)}
                          for x, y, c in self.keypoints],
            "model": self.model,
            "source": POSE_MEASURED,
        }


class PoseEstimator:
    """
    ViTPose over externally supplied boxes.

    Stateless across frames by construction: `estimate_frame` takes everything it needs
    as arguments and keeps nothing but aggregate counters.
    """

    name = "pose"

    def __init__(self, mcfg: dict, device: str = "cuda", fp16: bool = True):
        import torch
        from transformers import AutoProcessor, VitPoseForPoseEstimation

        self.repo = str(mcfg.get("model", "usyd-community/vitpose-base-simple"))
        self.batch_size = int(mcfg.get("batch_size", 4))
        if self.batch_size < 1:
            raise ValueError(f"pose.batch_size must be >= 1, got {self.batch_size}")
        self.device = device
        self.fp16 = bool(fp16) and device == "cuda"
        self.allowlist = tuple(mcfg.get("provenance_allowlist", ("detected",)))
        # ViTPose+ MoE variants route through per-dataset experts and REQUIRE an index.
        # base-simple has one expert and must not be given one.
        self.num_experts = int(mcfg.get("num_experts", 1))
        self.dataset_index = int(mcfg.get("dataset_index", 0))

        # Pinning the revision is not cosmetic: `main` on a model hub can move, and a
        # silently different set of weights would invalidate every measurement made
        # against this component without changing a line of code here.
        self.revision = mcfg.get("revision") or None
        kw = {"revision": self.revision} if self.revision else {}
        self.processor = AutoProcessor.from_pretrained(self.repo, **kw)
        dtype = torch.float16 if self.fp16 else torch.float32
        self.model = (VitPoseForPoseEstimation
                      .from_pretrained(self.repo, dtype=dtype, **kw).eval().to(device))
        self._torch = torch

        size = getattr(self.processor, "size", None) or {}
        self.input_hw = (int(size.get("height", 256)), int(size.get("width", 192)))
        self.meta = {
            "model": self.repo,
            "revision": self.revision,
            "task": "top_down_pose_estimation",
            "keypoint_format": "COCO17",
            "keypoint_names": list(COCO17_KEYPOINT_NAMES),
            "input_size_hw": list(self.input_hw),
            "dtype": "float16" if self.fp16 else "float32",
            "post_processing_dtype": "float32",
            "batch_size": self.batch_size,
            "provenance_allowlist": list(self.allowlist),
            "params_m": round(sum(p.numel() for p in self.model.parameters()) / 1e6, 1),
            "uses_own_person_detector": False,
        }
        self.counts: Dict[str, int] = {k: 0 for k in
                                       (POSE_OK, SKIP_PROVENANCE, SKIP_DEGENERATE_BOX,
                                        FAIL_INFERENCE, FAIL_INVALID_OUTPUT)}
        self.last_timing: Dict[str, float] = {}

    # ------------------------------------------------------------------ selection
    def eligible(self, provenance: str) -> bool:
        return provenance in self.allowlist

    # -------------------------------------------------------------------- inference
    def _forward(self, rgb: np.ndarray, boxes_xywh: List[List[float]]):
        """
        Run the model over N crops of one frame, chunked at `batch_size`.

        Returns FP32 heatmaps of shape (N, 17, h, w). The FP32 cast happens here,
        immediately after the FP16 forward, because the numpy post-processor cannot
        consume float16.
        """
        torch = self._torch
        inputs = self.processor(rgb, boxes=[boxes_xywh], return_tensors="pt")
        px = inputs["pixel_values"].to(self.device)
        if self.fp16:
            px = px.half()

        chunks = []
        with torch.inference_mode():
            for i in range(0, px.shape[0], self.batch_size):
                sub = px[i:i + self.batch_size]
                kw = {}
                if self.num_experts > 1:
                    kw["dataset_index"] = torch.full((sub.shape[0],),
                                                     self.dataset_index,
                                                     dtype=torch.int64,
                                                     device=self.device)
                out = self.model(pixel_values=sub, **kw)
                # THE FP16 BOUNDARY. Keep the model in FP16; hand FP32 to numpy.
                chunks.append(out.heatmaps.float())
        return torch.cat(chunks, dim=0) if len(chunks) > 1 else chunks[0]

    def _post_process(self, heatmaps, boxes_xywh: List[List[float]]):
        """Invert the crop transform back into SOURCE pixels."""
        from transformers.models.vitpose.modeling_vitpose import VitPoseEstimatorOutput
        out = VitPoseEstimatorOutput(loss=None, heatmaps=heatmaps)
        return self.processor.post_process_pose_estimation(out, boxes=[boxes_xywh])[0]

    @staticmethod
    def _validate(entry, frame_wh) -> Optional[List[Tuple[float, float, float]]]:
        """
        Accept a model result only if it is a complete, finite, mappable skeleton.

        Returns the keypoints, or None. Nothing is ever substituted or repaired: a
        partial or non-finite result becomes a null pose, not a patched one.
        """
        kp = entry.get("keypoints")
        sc = entry.get("scores")
        if kp is None or sc is None:
            return None
        kp = np.asarray(kp, dtype=np.float64)
        sc = np.asarray(sc, dtype=np.float64)
        if kp.ndim != 2 or kp.shape != (N_KEYPOINTS, 2) or sc.shape != (N_KEYPOINTS,):
            return None
        if not (np.isfinite(kp).all() and np.isfinite(sc).all()):
            return None
        # A catastrophic affine inversion lands points decades away from the frame.
        # The bound is deliberately loose: a real skeleton may extrapolate a limb just
        # past an edge, and clipping that would be fabricating a coordinate.
        w, h = float(frame_wh[0]), float(frame_wh[1])
        if (kp[:, 0] < -w).any() or (kp[:, 0] > 2.0 * w).any():
            return None
        if (kp[:, 1] < -h).any() or (kp[:, 1] > 2.0 * h).any():
            return None
        return [(float(kp[i, 0]), float(kp[i, 1]), float(sc[i]))
                for i in range(N_KEYPOINTS)]

    # ----------------------------------------------------------------- entry point
    def estimate_frame(self, frame_bgr: np.ndarray, boxes_xyxy: Sequence,
                       provenances: Sequence[str]) -> List[PoseResult]:
        """
        One result per input box, in input order.

        The index alignment is the safety property: `out[i]` belongs to the track that
        supplied `boxes_xyxy[i]`, always. Ineligible and degenerate boxes never enter
        the batch, and the surviving indices are carried explicitly rather than
        reconstructed by matching.
        """
        import cv2
        if len(boxes_xyxy) != len(provenances):
            raise ValueError(f"{len(boxes_xyxy)} boxes vs {len(provenances)} provenances")
        n = len(boxes_xyxy)
        out = [PoseResult(None, FAIL_INFERENCE, self.repo) for _ in range(n)]
        self.last_timing = {"preprocess_s": 0.0, "infer_s": 0.0, "post_s": 0.0}
        if n == 0:
            return out

        h, w = frame_bgr.shape[:2]
        frame_wh = (w, h)
        keep: List[int] = []
        for i, (box, prov) in enumerate(zip(boxes_xyxy, provenances)):
            if not self.eligible(prov):
                out[i] = PoseResult(None, SKIP_PROVENANCE, self.repo)
            elif not box_is_usable(box, frame_wh):
                out[i] = PoseResult(None, SKIP_DEGENERATE_BOX, self.repo)
            else:
                keep.append(i)

        if keep:
            boxes = [xyxy_to_xywh(boxes_xyxy[i]) for i in keep]
            try:
                t0 = time.perf_counter()
                rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                self.last_timing["preprocess_s"] = time.perf_counter() - t0

                t0 = time.perf_counter()
                heat = self._forward(rgb, boxes)
                if self.device == "cuda":
                    self._torch.cuda.synchronize()
                self.last_timing["infer_s"] = time.perf_counter() - t0

                t0 = time.perf_counter()
                results = self._post_process(heat, boxes)
                self.last_timing["post_s"] = time.perf_counter() - t0
            except Exception:                                    # noqa: BLE001
                # Batch-level failure degrades only this frame's poses. Re-raising
                # would take down a whole video for one bad crop.
                for i in keep:
                    out[i] = PoseResult(None, FAIL_INFERENCE, self.repo)
                results = None

            if results is not None:
                if len(results) != len(keep):
                    # Length mismatch means the index alignment cannot be trusted.
                    # Discarding the whole frame's poses is the only safe response -
                    # assigning them positionally could hand one player another's body.
                    for i in keep:
                        out[i] = PoseResult(None, FAIL_INVALID_OUTPUT, self.repo)
                else:
                    for slot, i in enumerate(keep):
                        kps = self._validate(results[slot], frame_wh)
                        out[i] = (PoseResult(kps, POSE_OK, self.repo) if kps is not None
                                  else PoseResult(None, FAIL_INVALID_OUTPUT, self.repo))

        for r in out:
            self.counts[r.status] = self.counts.get(r.status, 0) + 1
        return out

    def stats(self) -> dict:
        c = dict(self.counts)
        attempted = c[POSE_OK] + c[FAIL_INFERENCE] + c[FAIL_INVALID_OUTPUT]
        total = sum(c.values())
        return {
            "counts": c,
            "records_seen": total,
            "pose_attempted": attempted,
            "pose_ok": c[POSE_OK],
            "coverage_over_all_records": (round(c[POSE_OK] / total, 4) if total else None),
            "coverage_over_attempted": (round(c[POSE_OK] / attempted, 4)
                                        if attempted else None),
        }
