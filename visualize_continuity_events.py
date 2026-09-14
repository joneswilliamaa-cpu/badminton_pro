"""
STEP 11 — visual review of every candidate continuation event.

Layout per event: 20 frames before the old track's death, the gap, and 20 frames after
the new track's birth. Drawn on each panel:

    old identity        solid amber box + id
    new identity        solid cyan box + id
    predicted position  dashed white box - where the tracker says the old track SHOULD be
    other players       thin grey

The predicted box is the whole point of the picture: if it lands on the new track, the
continuation claim is visible; if it lands somewhere empty, the claim is not.
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OLD_C, NEW_C, PRED_C, OTHER_C = (0, 190, 255), (255, 200, 60), (255, 255, 255), (120, 120, 120)

FOLDER = {
    "TRACK_FRAGMENTATION": "fragmentation",
    "CONTINUOUS_IDENTITY": "continuous",
    "PLAYER_LEFT_FRAME": "exits",
    "PLAYER_REENTERED_FRAME": "reentries",
    "AMBIGUOUS": "ambiguous",
    "CAMERA_CUT_RESET": "cuts",
    "GRAPHIC_WIPE_TRANSITION": "cuts",
}


def dashed(img, bbox, colour, dash=12):
    x1, y1, x2, y2 = [int(round(v)) for v in bbox]
    for x in range(x1, x2, dash * 2):
        cv2.line(img, (x, y1), (min(x + dash, x2), y1), colour, 2)
        cv2.line(img, (x, y2), (min(x + dash, x2), y2), colour, 2)
    for y in range(y1, y2, dash * 2):
        cv2.line(img, (x1, y), (x1, min(y + dash, y2)), colour, 2)
        cv2.line(img, (x2, y), (x2, min(y + dash, y2)), colour, 2)


def panel(frame, players, old_id, new_id, pred_bbox, title):
    img = frame.copy()
    for p in players:
        tid = p["track_id"]
        col = OLD_C if tid == old_id else NEW_C if tid == new_id else OTHER_C
        th = 3 if tid in (old_id, new_id) else 1
        x1, y1, x2, y2 = [int(round(v)) for v in p["bbox_xyxy"]]
        cv2.rectangle(img, (x1, y1), (x2, y2), col, th)
        if tid in (old_id, new_id):
            dc = p.get("detector_confidence")
            lab = f"T{tid} {p['detection_source'][:4]}"
            if dc is not None:
                lab += f" {dc:.2f}"
            if p.get("court_position_m"):
                lab += f"  ({p['court_position_m'][0]:.1f},{p['court_position_m'][1]:.1f})m"
            cv2.putText(img, lab, (x1, max(14, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                        0.55, col, 2, cv2.LINE_AA)
    if pred_bbox:
        dashed(img, pred_bbox, PRED_C)
        cv2.putText(img, "predicted position of old track", (int(pred_bbox[0]),
                    min(img.shape[0] - 8, int(pred_bbox[3]) + 20)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, PRED_C, 2, cv2.LINE_AA)
    cv2.rectangle(img, (0, 0), (img.shape[1], 30), (0, 0, 0), -1)
    cv2.putText(img, title, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (255, 255, 255), 2, cv2.LINE_AA)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--tag", default="video2")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "identity_continuity"))
    a = ap.parse_args()

    base = os.path.join(a.out_dir, "events")
    ev = json.load(open(os.path.join(base, f"{a.tag}_classified_events.json"),
                        encoding="utf-8"))["events"]
    per = json.load(open(os.path.join(base,
                                      f"{a.tag}_perception_with_continuity.json"),
                         encoding="utf-8"))
    frames = {f["frame_index"]: f for f in per["frames"]}
    life = {r["track_id"]: r for r in json.load(
        open(os.path.join(base, f"{a.tag}_lifecycle_records.json"), encoding="utf-8"))}

    ev = [e for e in ev if e["old_track_id"] is not None]
    ev.sort(key=lambda e: -e["fragmentation_score"])
    cap = cv2.VideoCapture(a.video)
    made = 0
    for e in ev[:a.limit]:
        old, new = e["old_track_id"], e["new_track_id"]
        o, n = life.get(old), life.get(new)
        if not o or not n:
            continue
        sub = FOLDER.get(e["classification"], "ambiguous")
        d = os.path.join(a.out_dir, "visualizations", sub)
        os.makedirs(d, exist_ok=True)
        pred = e["evidence"].get("predicted_bbox")
        picks = [o["end_frame"] - 20, o["end_frame"], n["start_frame"],
                 n["start_frame"] + 20]
        tiles = []
        for fi in picks:
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, frame = cap.read()
            if not ok:
                continue
            rec = frames.get(fi, {"players": []})
            rel = ("old end -20" if fi == picks[0] else "OLD TRACK ENDS"
                   if fi == picks[1] else "NEW TRACK STARTS" if fi == picks[2]
                   else "new start +20")
            tiles.append(cv2.resize(panel(
                frame, rec["players"], old, new,
                pred if fi >= picks[1] else None,
                f"f{fi}  {rel}"), (760, 428)))
        if len(tiles) < 2:
            continue
        rows = (len(tiles) + 1) // 2
        sheet = np.zeros((428 * rows, 760 * 2, 3), np.uint8)
        for j, t in enumerate(tiles):
            sheet[428 * (j // 2):428 * (j // 2 + 1),
                  760 * (j % 2):760 * (j % 2 + 1)] = t
        note = [
            f"{e['event_id']}   track {old} -> track {new}   "
            f"{e['classification']}  (confidence {e['confidence']})",
            f"fragmentation score {e['fragmentation_score']}   "
            f"margin {e['score_margin']}   candidates {e['n_candidates']}",
            "  ".join(f"{k}={v}" for k, v in e["components"].items()),
            f"gap {e['evidence'].get('temporal_gap_frames')} frames   "
            f"prediction error {e['evidence'].get('prediction_distance_px')} px   "
            f"court {e['evidence'].get('court_distance_m')} m   "
            f"same_shot={e['evidence'].get('same_shot')}",
            f"old track terminated: {e['old_termination_reason']}",
        ]
        band = np.zeros((26 * len(note) + 14, sheet.shape[1], 3), np.uint8)
        for i, t in enumerate(note):
            cv2.putText(band, t, (12, 24 + 26 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.56,
                        (210, 230, 255), 1, cv2.LINE_AA)
        cv2.imwrite(os.path.join(d, f"{e['event_id']}_t{old}_to_t{new}.jpg"),
                    np.vstack([band, sheet]))
        made += 1
        print(f"  {e['event_id']}  {old}->{new}  {e['classification']}  "
              f"score {e['fragmentation_score']}  -> {sub}/")
    cap.release()
    print(f"\n{made} event sheets written")


if __name__ == "__main__":
    main()
