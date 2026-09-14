"""
RF-DETR person detector behind a narrow adapter.

The adapter exists so the tracker never imports rfdetr and never sees a Detections
object. Everything downstream of detect() speaks the Detection dataclass, which means
the tracker can be unit-tested with synthetic boxes and no GPU, and the detector can be
swapped without touching association logic.

Preprocessing matches pipeline.py exactly — 640x640 INTER_AREA, RGB — because the three
production checkpoints were trained on stretched 640 frames and any other resize would
silently shift the operating point. The 768 resolution in the config is the model's
internal inference resolution, which is a separate thing from the frame size handed to
predict().
"""
from __future__ import annotations

import os
from typing import List

import cv2
import numpy as np
import torch

from .schemas import Detection

NET = 640          # frame size fed to predict(); matches pipeline.py


class PersonDetector:
    def __init__(self, cfg, fp16: bool = True, batch: int = 8):
        d = cfg["detector"]
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.weights = os.path.join(here, d["weights"])
        if not os.path.exists(self.weights):
            raise SystemExit(f"person weights missing: {self.weights}")
        self.min_conf = float(d["min_confidence"])
        self.max_det = int(d["max_detections"])
        self.batch = int(batch)

        from rfdetr import RFDETRMedium
        self.model = RFDETRMedium(pretrain_weights=self.weights,
                                  resolution=int(d["resolution"]),
                                  num_queries=int(d["num_queries"]),
                                  num_classes=1, trust_checkpoint=True)
        if fp16:
            self.model.optimize_for_inference(compile=False, dtype=torch.float16,
                                              batch_size=self.batch)
        self.resolution = int(d["resolution"])

    @staticmethod
    def preprocess(frame_bgr):
        return cv2.cvtColor(cv2.resize(frame_bgr, (NET, NET),
                                       interpolation=cv2.INTER_AREA),
                            cv2.COLOR_BGR2RGB)

    def detect_batch(self, small_rgb, frame_wh) -> List[List[Detection]]:
        """
        small_rgb : list of NETxNET RGB frames
        frame_wh  : (W, H) of the SOURCE video; boxes are returned in source pixels
        """
        W, H = frame_wh
        sx, sy = W / NET, H / NET
        res = self.model.predict(small_rgb, threshold=self.min_conf)
        res = res if isinstance(res, list) else [res]
        out = []
        for det in res:
            frame_dets = []
            if det is not None and len(det) > 0:
                boxes = np.asarray(det.xyxy, float)
                scores = np.asarray(det.confidence, float)
                order = scores.argsort()[::-1][:self.max_det]
                for i in order:
                    x1, y1, x2, y2 = boxes[i]
                    frame_dets.append(Detection(
                        bbox_xyxy=(float(x1 * sx), float(y1 * sy),
                                   float(x2 * sx), float(y2 * sy)),
                        confidence=float(scores[i]),
                        class_id=0, class_name="person"))
            out.append(frame_dets)
        # predict() is handed a fixed-size batch but may return fewer entries for an
        # empty tail; pad so the caller's frame indexing cannot drift
        while len(out) < len(small_rgb):
            out.append([])
        return out
