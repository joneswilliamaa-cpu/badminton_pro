"""
STEP 2 — side-by-side BASELINE | RECOVERY renders around every flagged event.

Each event gets a sheet: rows are time (event-10, event, event+10), columns are the two
pipelines. Every track is drawn with id, provenance, detector confidence, recovery
confidence and state, so a classification can be argued from the picture plus the
numbers rather than asserted.

The replaced track's last known box is drawn in white on the RECOVERY column, which is
what makes a false heuristic flag visible at a glance: if the white box is nowhere near
the new coloured box, the "replacement" claim is not credible.
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_COLOUR = {"high_confidence": (120, 255, 120),
              "recovered_low_confidence": (0, 190, 255),
              "predicted": (70, 90, 255)}
PALETTE = [(255, 196, 0), (0, 200, 255), (120, 255, 120), (255, 120, 200),
           (180, 180, 255), (0, 255, 255), (255, 160, 90), (200, 120, 255)]


def draw_panel(frame, snap, title, highlight_ids=(), ghost=None):
    img = frame.copy()
    if snap:
        for t in snap["tracks"]:
            if not t["is_player"] and t["state"] not in ("confirmed", "lost"):
                continue
            x1, y1, x2, y2 = [int(round(v)) for v in t["bbox"]]
            base = PALETTE[t["track_id"] % len(PALETTE)]
            col = base if t["is_player"] else (130, 130, 130)
            thick = 3 if t["track_id"] in highlight_ids else 1
            cv2.rectangle(img, (x1, y1), (x2, y2), col, thick)
            dc = t["detector_confidence"]
            lab = f"T{t['track_id']} {t['detection_source'][:4]}"
            if dc is not None:
                lab += f" {dc:.2f}"
            if t["detection_source"] == "predicted":
                lab += f" +{t['frames_since_real_detection']}"
            cv2.putText(img, lab, (x1, max(12, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        SRC_COLOUR.get(t["detection_source"], col), 2, cv2.LINE_AA)
    if ghost:
        x1, y1, x2, y2 = [int(round(v)) for v in ghost]
        cv2.rectangle(img, (x1, y1), (x2, y2), (255, 255, 255), 2)
        cv2.putText(img, "replaced track (last seen)", (x1, min(img.shape[0] - 6, y2 + 20)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.rectangle(img, (0, 0), (img.shape[1], 34), (0, 0, 0), -1)
    cv2.putText(img, title, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                (255, 255, 255), 2, cv2.LINE_AA)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out-dir", default=os.path.join(HERE, "outputs", "id_switch_fix"))
    ap.add_argument("--offsets", default="-10,0,10")
    a = ap.parse_args()

    ev = json.load(open(os.path.join(a.out_dir, "events", "video2_all_events.json"),
                        encoding="utf-8"))
    win = json.load(open(os.path.join(a.out_dir, "events", "event_windows.json"),
                         encoding="utf-8"))
    offsets = [int(x) for x in a.offsets.split(",")]

    cap = cv2.VideoCapture(a.video)
    events = [e for e in ev["events"] if e["pipeline"] == "recovery"]
    made = []
    for n, e in enumerate(events, 1):
        d = os.path.join(a.out_dir, "visualizations", f"event_{n:03d}")
        os.makedirs(d, exist_ok=True)
        rows = []
        for off in offsets:
            fi = e["frame_index"] + off
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, frame = cap.read()
            if not ok:
                continue
            hl = {e["track_id_before"], e["track_id_after"]}
            panels = []
            for pipe in ("baseline", "recovery"):
                snap = win.get(pipe, {}).get(str(fi))
                ghost = (e["player_bbox_before"]
                         if (pipe == "recovery" and off >= 0) else None)
                title = (f"{pipe.upper()}  f{fi}  ({off:+d})  "
                         f"{e['track_id_before']}->{e['track_id_after']}")
                panels.append(cv2.resize(
                    draw_panel(frame, snap, title, hl, ghost), (860, 484)))
            rows.append(np.hstack(panels))
        if not rows:
            continue
        sheet = np.vstack(rows)
        note = [
            f"event {e['event_id']}  frame {e['frame_index']}  t={e['timestamp']}s",
            f"claim: track {e['track_id_before']} replaced by {e['track_id_after']}",
            f"heuristic IoU {e['heuristic_iou']}  court_dist "
            f"{e['court_distance_if_available']} m  gap {e['gap_frames']} frames",
            f"replaced track last seen {e['frames_since_before_track_seen']} frames "
            f"earlier; image motion {e['motion_distance']} px",
            f"new track provenance: {e['detection_source_after']}  "
            f"hits={e['after_hits']}   camera_cut={e['camera_cut']}  "
            f"wipe={e['graphic_wipe']}",
        ]
        band = np.zeros((28 * len(note) + 16, sheet.shape[1], 3), np.uint8)
        for i, t in enumerate(note):
            cv2.putText(band, t, (14, 26 + 28 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.62,
                        (210, 230, 255), 1, cv2.LINE_AA)
        sheet = np.vstack([band, sheet])
        path = os.path.join(d, f"event_{n:03d}_f{e['frame_index']}.jpg")
        cv2.imwrite(path, sheet)
        made.append(path)
        print(f"  event_{n:03d}  f{e['frame_index']}  "
              f"{e['track_id_before']}->{e['track_id_after']}")
    cap.release()

    bd = os.path.join(a.out_dir, "visualizations", "baseline_vs_recovery")
    os.makedirs(bd, exist_ok=True)
    for p in made:
        cv2.imwrite(os.path.join(bd, os.path.basename(p)), cv2.imread(p))
    print(f"\n{len(made)} event sheets written")


if __name__ == "__main__":
    main()
