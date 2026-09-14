"""
Run STEP 1 (miss attribution) and STEP 2 (confidence analysis) on a video.

    python analyze_detection_misses.py VIDEO --start 180 --seconds 60 --expected 4

Writes outputs/detection_recovery/analysis/{miss_analysis,confidence_analysis}.json

The run uses the tracker WITHOUT the recovery gate, so what it measures is the state of
the world that recovery will be asked to improve, not the state after improvement.
"""
from __future__ import annotations

import argparse
import collections
import json
import os

import cv2
import numpy as np

from player_tracking.association import iou_matrix
from player_tracking.config import load_config
from player_tracking.court_mapper import CourtMapper
from player_tracking.miss_analysis import (blur_score, classify_miss,
                                           confidence_analysis)
from player_tracking.person_detector import PersonDetector
from player_tracking.player_filter import PlayerFilter, is_player
from player_tracking.schemas import TrackState, to_jsonable
from player_tracking.shot_boundary import ShotBoundaryDetector
from player_tracking.tracker import ByteTrackCourt

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=180.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--expected", type=int, default=4)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "detection_recovery",
                                         "analysis"))
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)

    cfg = load_config()
    det = PersonDetector(cfg, fp16=True, batch=a.chunk)
    court = CourtMapper(os.path.join(HERE, cfg["court"]["checkpoint"]), cfg)
    # no recovery gate: measure the world recovery will be asked to fix
    tracker = ByteTrackCourt(cfg, court_mapper=court, recovery=None)
    pf = PlayerFilter(cfg)
    shots = ShotBoundaryDetector(cfg)
    hi_thr = cfg["tracker"]["high_confidence_threshold"]

    cap = cv2.VideoCapture(a.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(a.start * fps))
    want = int(a.seconds * fps)

    misses, bands = [], []
    blur_ref = []
    frames_since_cut = 10 ** 9
    buf, meta = [], []
    read = 0

    def flush():
        nonlocal frames_since_cut
        if not buf:
            return
        dets = det.detect_batch([det.preprocess(f) for f in buf], (W, H))
        cfr = court.infer_batch([court.preprocess(f) for f in buf], (W, H))
        for frame, idx, d, cf in zip(buf, meta, dets, cfr):
            is_cut, _ = shots.feed(frame, idx)
            frames_since_cut = 0 if is_cut else frames_since_cut + 1

            # --- STEP 2 bookkeeping: which sub-threshold boxes look like players ---
            confirmed_players = [t for t in tracker.tracks
                                 if t.state in (TrackState.CONFIRMED, TrackState.LOST)
                                 and is_player(t)]
            if d and confirmed_players:
                ious = iou_matrix([t.bbox for t in confirmed_players],
                                  [x.bbox_xyxy for x in d])
            else:
                ious = np.zeros((len(confirmed_players), len(d)))
            for j, x in enumerate(d):
                best = float(ious[:, j].max()) if ious.size else 0.0
                bands.append({
                    "confidence": float(x.confidence),
                    "iou_with_player_track": round(best, 4),
                    "matches_player_track": bool(
                        best >= cfg["detection_recovery"]["min_iou_with_prediction"]),
                })
                if x.confidence >= hi_thr:
                    b = blur_score(frame, x.bbox_xyxy)
                    if b is not None:
                        blur_ref.append(b)

            # --- STEP 1: attribute every missing confirmed player -----------------
            ref = float(np.median(blur_ref)) if blur_ref else None
            hi_d = [x for x in d if x.confidence >= hi_thr]
            for t in confirmed_players:
                covered = False
                if hi_d:
                    iv = iou_matrix([t.bbox], [x.bbox_xyxy for x in hi_d])[0]
                    covered = bool(iv.max() >= cfg["detection_recovery"]
                                   ["min_iou_with_prediction"])
                if covered:
                    continue
                cat, ev = classify_miss(t, frame, d, cf, is_cut, frames_since_cut,
                                        cfg, ref)
                misses.append({
                    "frame_index": int(idx),
                    "timestamp_sec": round(idx / fps, 4),
                    "expected_player_track_id": int(t.track_id),
                    "detector_confidence": ev.get("best_candidate_confidence"),
                    "nearest_low_confidence_detection": ev.get("best_candidate_bbox"),
                    "bbox": ev.get("best_candidate_bbox"),
                    "predicted_track_position": [round(float(v), 1) for v in t.bbox],
                    "court_valid": bool(cf.valid),
                    "camera_cut": bool(is_cut),
                    "frames_since_real_detection": int(t.frames_since_real_detection),
                    "miss_category": cat,
                    "evidence": ev,
                })

            tracker.update(d, idx, cf, is_shot_boundary=is_cut)
            pf.update(tracker.tracks, cf.valid)
        buf.clear()
        meta.clear()

    while read < want:
        ok, frame = cap.read()
        if not ok:
            break
        buf.append(frame)
        meta.append(int(a.start * fps) + read)
        read += 1
        if len(buf) >= a.chunk:
            flush()
    flush()
    cap.release()

    cats = collections.Counter(m["miss_category"] for m in misses)
    miss_doc = {
        "video": os.path.abspath(a.video),
        "start_sec": a.start, "seconds": a.seconds,
        "frames": read, "expected_players": a.expected,
        "method": "a confirmed player track with no high-confidence detection at "
                  f"IoU >= {cfg['detection_recovery']['min_iou_with_prediction']} is a "
                  "miss; categories assigned by measurable rules, first match wins",
        "total_misses": len(misses),
        "category_counts": {k: int(v) for k, v in cats.most_common()},
        "category_share": {k: round(v / max(len(misses), 1), 4)
                           for k, v in cats.most_common()},
        "shot_boundaries": shots.cuts,
        "misses": misses,
    }
    with open(os.path.join(a.out_dir, "miss_analysis.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(miss_doc), f, indent=1)

    conf_doc = confidence_analysis(bands, cfg)
    conf_doc["video"] = os.path.abspath(a.video)
    conf_doc["total_detections_seen"] = len(bands)
    with open(os.path.join(a.out_dir, "confidence_analysis.json"), "w",
              encoding="utf-8") as f:
        json.dump(to_jsonable(conf_doc), f, indent=1)

    print(f"total misses {len(misses)}")
    for k, v in cats.most_common():
        print(f"   {k:22s} {v:5d}  {100 * v / max(len(misses), 1):5.1f}%")
    print(f"\nsub-threshold candidates matching a player track: "
          f"{conf_doc['recoverable_total']}")
    print(f"{'thr':>6} {'cands':>7} {'player':>7} {'nonplayer':>10} "
          f"{'prec':>7} {'recall':>7} {'f1':>7}")
    for r in conf_doc["precision_recall_curve"]:
        print(f"{r['threshold']:6.2f} {r['candidates']:7d} {r['player_matched']:7d} "
              f"{r['non_player']:10d} {r['precision']:7.3f} "
              f"{r['recall_of_recoverable']:7.3f} {r['f1']:7.3f}")


if __name__ == "__main__":
    main()
