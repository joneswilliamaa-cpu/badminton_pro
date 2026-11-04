"""
Is the DETECTOR the bottleneck, or the tracker?

The brief says not to retrain the person detector unless evaluation proves detection
quality is the limit. That cannot be answered from tracking output alone, because a
missing player in the final JSON could equally be a detector miss, a tracker failure to
associate, or the player filter declining to promote. This script separates them.

Method
    For every frame where the court homography VALIDATES (so ground truth about who is
    on court is available), count how many RAW high-confidence person detections have a
    foot point inside the court. In a doubles rally that number should be 4. Comparing
    that count against the tracker's final player count attributes every shortfall to
    one side or the other:

        raw in-court detections  < 4   -> detector missed a player
        raw = 4 but tracked      < 4   -> tracker or filter lost a player

No ground-truth boxes are needed for this, because the court geometry plus the known
match format supplies the expected count.
"""
from __future__ import annotations

import argparse
import collections
import json
import os

import cv2
import numpy as np

from .config import load_config
from .court_mapper import CourtMapper, inside_court
from .person_detector import PersonDetector


def run(video, cfg, start, seconds, expected, chunk=8):
    device_dets = PersonDetector(cfg, fp16=True, batch=chunk)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    court = CourtMapper(os.path.join(here, cfg["court"]["checkpoint"]), cfg)

    from streamlit_app.services import video_eligibility_service as VE
    VE.require(video)
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if start > 0:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps))
    want = int(seconds * fps)

    hi_thr = cfg["tracker"]["high_confidence_threshold"]
    margin = cfg["player_filter"]["court_margin_m"]

    counts = collections.Counter()
    per_frame = []
    buf = []
    read = 0
    while read < want:
        ok, frame = cap.read()
        if not ok:
            break
        read += 1
        buf.append(frame)
        if len(buf) < chunk:
            continue
        dets = device_dets.detect_batch([device_dets.preprocess(f) for f in buf], (W, H))
        cfr = court.infer_batch([court.preprocess(f) for f in buf], (W, H))
        for d, c in zip(dets, cfr):
            if not c.valid:
                continue
            n_in = 0
            n_hi = 0
            for det in d:
                if det.confidence < hi_thr:
                    continue
                n_hi += 1
                if inside_court(c.image_to_court(det.foot_xy), margin):
                    n_in += 1
            counts[n_in] += 1
            per_frame.append({"in_court_high_conf": n_in, "high_conf_total": n_hi})
        buf.clear()
    cap.release()

    n = max(len(per_frame), 1)
    at_expected = counts.get(expected, 0)
    short = sum(v for k, v in counts.items() if k < expected)
    over = sum(v for k, v in counts.items() if k > expected)
    return {
        "method": "raw high-confidence detections with foot point inside court, "
                  "counted ONLY on court-valid frames",
        "expected_players": expected,
        "court_valid_frames_evaluated": len(per_frame),
        "distribution": {str(k): int(v) for k, v in sorted(counts.items())},
        "frames_at_expected": int(at_expected),
        "rate_at_expected": round(at_expected / n, 4),
        "frames_under_detected": int(short),
        "rate_under_detected": round(short / n, 4),
        "frames_over_detected": int(over),
        "mean_in_court_detections": round(
            float(np.mean([p["in_court_high_conf"] for p in per_frame])) if per_frame
            else 0.0, 3),
        "mean_high_conf_total": round(
            float(np.mean([p["high_conf_total"] for p in per_frame])) if per_frame
            else 0.0, 3),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--expected", type=int, default=4)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    res = run(a.video, load_config(), a.start, a.seconds, a.expected)
    print(json.dumps(res, indent=1))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
