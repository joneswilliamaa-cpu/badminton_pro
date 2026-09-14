"""
Run the player detection + tracking pipeline on a video.

    python track_players.py VIDEO [--start S] [--seconds N] [--stride K]
                            [--out-dir outputs/player_tracking] [--expected 4]

Produces, under --out-dir:
    annotated_video.mp4        boxes + PLAYER n + court overlay + court coordinates
    perception.json            per-frame perception records
    tracking_events.json       track lifecycle + possible ID switches
    evaluation/tracking_report.json
    benchmark/performance.json
    visualizations/{id_switches,occlusions,recoveries}/
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np

from player_tracking.config import load_config
from player_tracking.perception_pipeline import PerceptionPipeline, write_outputs
from player_tracking.schemas import to_jsonable
from player_tracking.tracking_metrics import make_gt_template, summarise

HERE = os.path.dirname(os.path.abspath(__file__))

# distinct, colour-blind-safe track colours; cycled by track id
PALETTE = [(255, 196, 0), (0, 200, 255), (120, 255, 120), (255, 120, 200),
           (180, 180, 255), (0, 255, 255), (255, 160, 90), (200, 120, 255)]
GOOD, BAD, DIM = (90, 255, 120), (60, 90, 255), (140, 140, 140)


def colour_for(tid):
    return PALETTE[int(tid) % len(PALETTE)]


def draw_frame(frame, rec, court_frame, cfg):
    if cfg["output"]["draw_court"] and court_frame.valid and \
            court_frame.H_court_to_img is not None:
        import court_dataset_full as CF
        for a, b in CF.canonical_lines_m():
            p = np.array([a, b], np.float64).reshape(-1, 1, 2)
            q = cv2.perspectiveTransform(p, court_frame.H_court_to_img).reshape(-1, 2)
            if np.all(np.isfinite(q)):
                cv2.line(frame, tuple(np.round(q[0]).astype(int)),
                         tuple(np.round(q[1]).astype(int)), (70, 170, 90), 1,
                         cv2.LINE_AA)

    for p in rec["players"]:
        x1, y1, x2, y2 = [int(round(v)) for v in p["bbox_xyxy"]]
        if not p["is_player"]:
            if not cfg["output"]["draw_non_players"]:
                continue
            cv2.rectangle(frame, (x1, y1), (x2, y2), DIM, 1)
            cv2.putText(frame, "non-player", (x1, max(12, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, DIM, 1, cv2.LINE_AA)
            continue
        col = colour_for(p["track_id"])
        thick = 2 if p["status"] == "confirmed" else 1
        cv2.rectangle(frame, (x1, y1), (x2, y2), col, thick)
        label = f"PLAYER {p['track_id']}"
        if p["status"] != "confirmed":
            label += f" ({p['status']})"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(frame, (x1, max(0, y1 - th - 8)), (x1 + tw + 6, y1), col, -1)
        cv2.putText(frame, label, (x1 + 3, max(12, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 2, cv2.LINE_AA)
        fx, fy = [int(round(v)) for v in p["foot_image_xy"]]
        cv2.circle(frame, (fx, fy), 4, col, -1, cv2.LINE_AA)
        if cfg["output"]["draw_court_position"] and p["court_position_m"]:
            cx, cy = p["court_position_m"]
            cv2.putText(frame, f"({cx:.1f}, {cy:.1f}) m", (x1, y2 + 16),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1, cv2.LINE_AA)

    n_players = sum(1 for p in rec["players"] if p["is_player"])
    cstat = "COURT OK" if court_frame.valid else "COURT REJECTED"
    ccol = GOOD if court_frame.valid else BAD
    res = court_frame.fit_residual_m
    lines = [f"frame {rec['frame_index']}   players {n_players}",
             f"{cstat}" + (f"  fit {res * 100:.0f} cm" if res is not None else "")]
    cv2.rectangle(frame, (8, 8), (8 + 340, 8 + 22 * len(lines) + 12), (0, 0, 0), -1)
    for i, t in enumerate(lines):
        cv2.putText(frame, t, (16, 30 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (235, 235, 235) if i == 0 else ccol, 1 if i == 0 else 2,
                    cv2.LINE_AA)
    return frame


def save_snapshots(video, events, out_root, fps, start_frame, limit=6):
    """Save frames around notable events, for the visualizations/ folders."""
    buckets = {"id_switches": [e for e in events
                               if e["event"] == "possible_id_switch"],
               "recoveries": [e for e in events if e["event"] == "track_recovered"],
               "occlusions": [e for e in events if e["event"] == "track_lost"]}
    cap = cv2.VideoCapture(video)
    saved = {}
    for name, evs in buckets.items():
        d = os.path.join(out_root, "visualizations", name)
        os.makedirs(d, exist_ok=True)
        n = 0
        for e in evs[:limit]:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(e["frame_index"]))
            ok, frame = cap.read()
            if not ok:
                continue
            tag = f"f{e['frame_index']:06d}_track{e.get('track_id')}"
            cv2.imwrite(os.path.join(d, f"{tag}.jpg"), frame)
            n += 1
        saved[name] = n
    cap.release()
    return saved


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--config", default=None)
    ap.add_argument("--out-dir", default=os.path.join(HERE, "outputs",
                                                      "player_tracking"))
    ap.add_argument("--expected", type=int, default=None,
                    help="expected player count: 2 singles, 4 doubles")
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--fp32", action="store_true")
    a = ap.parse_args()

    cfg = load_config(a.config)
    os.makedirs(a.out_dir, exist_ok=True)
    os.makedirs(os.path.join(a.out_dir, "evaluation"), exist_ok=True)
    os.makedirs(os.path.join(a.out_dir, "benchmark"), exist_ok=True)

    pipe = PerceptionPipeline(cfg, chunk=a.chunk, fp16=not a.fp32)

    writer = {"vw": None}
    out_video = os.path.join(a.out_dir, "annotated_video.mp4")

    def on_frame(frame, idx, rec, court_frame, tracks):
        if a.no_video:
            return
        if writer["vw"] is None:
            h, w = frame.shape[:2]
            cap = cv2.VideoCapture(a.video)
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            cap.release()
            writer["vw"] = cv2.VideoWriter(
                out_video, cv2.VideoWriter_fourcc(*"mp4v"),
                fps / max(a.stride, 1), (w, h))
        writer["vw"].write(draw_frame(frame, rec, court_frame, cfg))

    meta, records, events, _raw = pipe.run(a.video, start=a.start,
                                          seconds=a.seconds, stride=a.stride,
                                          on_frame=on_frame)
    if writer["vw"] is not None:
        writer["vw"].release()

    write_outputs(a.out_dir, meta, records, events)

    report = summarise(meta, records, events, expected_players=a.expected)
    report["meta"] = to_jsonable(meta)
    with open(os.path.join(a.out_dir, "evaluation", "tracking_report.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable(report), f, indent=1)

    perf = {"device": meta["device"], "gpu": None,
            "frames_processed": meta["frames_processed"],
            "wall_seconds": meta["wall_seconds"],
            "fps_end_to_end": meta["fps_end_to_end"],
            "peak_vram_mb": meta["peak_vram_mb"],
            "stage_timing": meta["stage_timing"]}
    try:
        import torch
        if torch.cuda.is_available():
            perf["gpu"] = torch.cuda.get_device_name(0)
    except Exception:
        pass
    with open(os.path.join(a.out_dir, "benchmark", "performance.json"),
              "w", encoding="utf-8") as f:
        json.dump(to_jsonable(perf), f, indent=1)

    n_gt = make_gt_template(records, os.path.join(a.out_dir, "evaluation",
                                                  "ground_truth_template.json"))
    snaps = save_snapshots(a.video, events, a.out_dir, meta["fps"],
                           int(a.start * meta["fps"]))

    print(f"\nframes processed   {meta['frames_processed']}")
    print(f"court valid        {report['court']['valid_rate'] * 100:.1f}%")
    print(f"player tracks      {report['tracks']['player_tracks']}"
          f"   non-player {report['tracks']['non_player_tracks']}")
    print(f"possible switches  {report['stability']['possible_id_switches']}")
    print(f"lost / recovered   {report['stability']['track_lost_events']}"
          f" / {report['stability']['track_recovered_events']}")
    print(f"mean players/frame {report['player_count']['mean']}")
    print(f"FPS end-to-end     {meta['fps_end_to_end']}")
    print(f"peak VRAM          {meta['peak_vram_mb']} MB")
    print(f"gt template rows   {n_gt}    snapshots {snaps}")


if __name__ == "__main__":
    main()
