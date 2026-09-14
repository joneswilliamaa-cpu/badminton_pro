"""
STEP 14 + STEP 15 — the three annotated videos and the seven visual validation cases.

    python render_recovery.py VIDEO --start 180 --seconds 60 --expected 4

Colour encodes PROVENANCE, which is the whole point of the component:
    green   high_confidence          a real detector box above the high threshold
    amber   recovered_low_confidence a real detector box admitted through the gates
    red     predicted                a Kalman prediction, NO detector evidence
    grey    non-player               filtered, drawn so the filtering stays auditable

Anyone can therefore look at a frame and see whether a reported player is evidence or
inference, which is exactly what the previous version of this pipeline could not show.
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np

from player_tracking.config import load_config
from player_tracking.perception_pipeline import PerceptionPipeline
from player_tracking.schemas import to_jsonable

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_COLOUR = {"high_confidence": (120, 255, 120),
              "recovered_low_confidence": (0, 190, 255),
              "predicted": (70, 90, 255)}
DIM = (140, 140, 140)


def draw(frame, rec, court_frame, hi_dets, mode, cfg):
    """mode: 'detector' draws raw high-conf boxes only; 'tracking' draws tracks."""
    if mode == "detector":
        for d in hi_dets:
            x1, y1, x2, y2 = [int(round(v)) for v in d.bbox_xyxy]
            cv2.rectangle(frame, (x1, y1), (x2, y2), (200, 200, 200), 2)
            cv2.putText(frame, f"{d.confidence:.2f}", (x1, max(12, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1, cv2.LINE_AA)
        n = len(hi_dets)
        banner(frame, [f"frame {rec['frame_index']}   RAW DETECTOR (high-conf only)",
                       f"detections {n}"], (200, 200, 200))
        return frame

    if court_frame.valid and court_frame.H_court_to_img is not None:
        import court_dataset_full as CF
        for a, b in CF.canonical_lines_m():
            p = np.array([a, b], np.float64).reshape(-1, 1, 2)
            q = cv2.perspectiveTransform(p, court_frame.H_court_to_img).reshape(-1, 2)
            if np.all(np.isfinite(q)):
                cv2.line(frame, tuple(np.round(q[0]).astype(int)),
                         tuple(np.round(q[1]).astype(int)), (70, 170, 90), 1,
                         cv2.LINE_AA)

    counts = {"high_confidence": 0, "recovered_low_confidence": 0, "predicted": 0}
    for p in rec["players"]:
        x1, y1, x2, y2 = [int(round(v)) for v in p["bbox_xyxy"]]
        if not p["is_player"]:
            cv2.rectangle(frame, (x1, y1), (x2, y2), DIM, 1)
            cv2.putText(frame, "non-player", (x1, max(12, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, DIM, 1, cv2.LINE_AA)
            continue
        src = p["detection_source"]
        counts[src] = counts.get(src, 0) + 1
        col = SRC_COLOUR.get(src, (255, 255, 255))
        cv2.rectangle(frame, (x1, y1), (x2, y2), col, 2)
        label = f"PLAYER {p['track_id']}"
        if src == "recovered_low_confidence":
            label += f"  RECOVERED {p['detector_confidence']:.2f}"
        elif src == "predicted":
            label += f"  PREDICTED (+{p['frames_since_real_detection']})"
        else:
            label += f"  {p['detector_confidence']:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        cv2.rectangle(frame, (x1, max(0, y1 - th - 8)), (x1 + tw + 6, y1), col, -1)
        cv2.putText(frame, label, (x1 + 3, max(12, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 2, cv2.LINE_AA)

    real = counts["high_confidence"] + counts["recovered_low_confidence"]
    banner(frame, [
        f"frame {rec['frame_index']}   players {sum(counts.values())} "
        f"(evidence {real}, predicted {counts['predicted']})",
        f"hi {counts['high_confidence']}  recovered "
        f"{counts['recovered_low_confidence']}  predicted {counts['predicted']}",
        ("COURT OK" if court_frame.valid else "COURT REJECTED")],
        (120, 255, 120) if court_frame.valid else (70, 90, 255))
    return frame


def banner(frame, lines, colour):
    h = 22 * len(lines) + 12
    cv2.rectangle(frame, (8, 8), (8 + 470, 8 + h), (0, 0, 0), -1)
    for i, t in enumerate(lines):
        cv2.putText(frame, t, (16, 30 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.58,
                    (235, 235, 235) if i == 0 else colour, 1, cv2.LINE_AA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=180.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--expected", type=int, default=4)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--detector-floor", type=float, default=0.03)
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "detection_recovery"))
    a = ap.parse_args()

    cfg = load_config()
    ann = os.path.join(a.out_dir, "annotated")
    os.makedirs(ann, exist_ok=True)

    cap = cv2.VideoCapture(a.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")

    hi_thr = cfg["tracker"]["high_confidence_threshold"]

    for mode, enable, floor, names in (
            ("baseline", False, None, ["baseline_detector.mp4",
                                       "baseline_tracking.mp4"]),
            ("recovery", True, a.detector_floor, ["recovered_tracking.mp4"])):
        run_cfg = cfg
        if floor is not None:
            run_cfg = json.loads(json.dumps(cfg))
            run_cfg["detector"]["min_confidence"] = floor
            run_cfg["detection_recovery"]["min_candidate_confidence"] = floor
        pipe = PerceptionPipeline(run_cfg, chunk=a.chunk, enable_recovery=enable)
        writers = {n: cv2.VideoWriter(os.path.join(ann, n), fourcc, fps, (W, H))
                   for n in names}
        print(f"=== rendering {names} (recovery={enable}) ===", flush=True)

        def on_frame(frame, idx, rec, court_frame, tracks, _w=writers, _m=mode):
            # raw high-confidence detections for the detector-only render
            hi_dets = [d for d in getattr(on_frame, "_last_dets", [])
                       if d.confidence >= hi_thr]
            if "baseline_detector.mp4" in _w:
                _w["baseline_detector.mp4"].write(
                    draw(frame.copy(), rec, court_frame, hi_dets, "detector", cfg))
            key = ("baseline_tracking.mp4" if _m == "baseline"
                   else "recovered_tracking.mp4")
            if key in _w:
                _w[key].write(draw(frame, rec, court_frame, hi_dets, "tracking", cfg))

        # expose the frame's detections to the callback without changing the pipeline
        orig = pipe.detector.detect_batch

        def wrapped(small, wh, _o=orig):
            out = _o(small, wh)
            wrapped._batch = out
            return out
        pipe.detector.detect_batch = wrapped

        _orig_update = pipe.tracker.update

        def upd(dets, idx, cf, is_shot_boundary=False, _o=_orig_update):
            on_frame._last_dets = dets
            return _o(dets, idx, cf, is_shot_boundary=is_shot_boundary)
        pipe.tracker.update = upd

        meta, records, events, raw = pipe.run(a.video, start=a.start,
                                              seconds=a.seconds, on_frame=on_frame)
        for w in writers.values():
            w.release()
        if enable:
            with open(os.path.join(a.out_dir, "metrics",
                                   "recovered_perception.json"), "w",
                      encoding="utf-8") as f:
                json.dump(to_jsonable({"meta": meta, "frames": records}), f, indent=1)
    print("done")


if __name__ == "__main__":
    main()
