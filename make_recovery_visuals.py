"""
STEP 15 — the seven required visual validation cases, selected from MEASURED events.

Cases are chosen by querying the perception and event JSON, not by eye, so the examples
are representative of what the system actually did rather than the most flattering
frames available.

    1 high-confidence normal detection
    2 low-confidence player successfully recovered
    3 short detector miss maintained by prediction
    4 fully occluded player correctly NOT hallucinated
    5 non-player correctly rejected
    6 hard cut where recovery is disabled
    7 failed recovery (candidate present, gates refused it)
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


def annotate(frame, players, title, note, extra=None):
    for p in players:
        x1, y1, x2, y2 = [int(round(v)) for v in p["bbox_xyxy"]]
        col = (SRC_COLOUR.get(p["detection_source"], (255, 255, 255))
               if p["is_player"] else (140, 140, 140))
        cv2.rectangle(frame, (x1, y1), (x2, y2), col, 2)
        if p["is_player"]:
            dc = p["detector_confidence"]
            lab = (f"T{p['track_id']} {p['detection_source']}"
                   + (f" {dc:.2f}" if dc is not None else ""))
            if p["recovery_confidence"] is not None:
                lab += f" rc={p['recovery_confidence']:.2f}"
        else:
            lab = "non-player (rejected)"
        cv2.putText(frame, lab, (x1, max(14, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.52, col, 2, cv2.LINE_AA)
    if extra:
        for (bx, label, col) in extra:
            x1, y1, x2, y2 = [int(round(v)) for v in bx]
            cv2.rectangle(frame, (x1, y1), (x2, y2), col, 2)
            cv2.putText(frame, label, (x1, min(frame.shape[0] - 8, y2 + 18)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.52, col, 2, cv2.LINE_AA)
    h = 26 * (2 + len(note.split("\n")))
    cv2.rectangle(frame, (8, 8), (8 + 900, 8 + h), (0, 0, 0), -1)
    cv2.putText(frame, title, (16, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.75,
                (255, 255, 255), 2, cv2.LINE_AA)
    for i, line in enumerate(note.split("\n")):
        cv2.putText(frame, line, (16, 62 + 24 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    (200, 220, 255), 1, cv2.LINE_AA)
    return frame


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out-dir",
                    default=os.path.join(HERE, "outputs", "detection_recovery"))
    a = ap.parse_args()

    per = json.load(open(os.path.join(a.out_dir, "metrics",
                                      "recovered_perception.json"), encoding="utf-8"))
    ev = json.load(open(os.path.join(a.out_dir, "analysis", "recovery_events.json"),
                        encoding="utf-8"))
    frames = {f["frame_index"]: f for f in per["frames"]}
    cuts = set(per["meta"].get("shot_boundaries", []))

    accepted = ev["accepted"]
    rejected = ev["rejected"]
    by_gate = {}
    for r in rejected:
        by_gate.setdefault(r["failed_gate"], []).append(r)

    picks = []

    # 1 high-confidence normal
    for f in per["frames"]:
        ps = [p for p in f["players"] if p["is_player"]]
        if len(ps) == 4 and all(p["detection_source"] == "high_confidence" for p in ps):
            picks.append(("01_high_confidence", f["frame_index"],
                          "CASE 1  high-confidence normal detection",
                          "all 4 players backed by detector boxes above the high "
                          "threshold\nno recovery, no prediction", None))
            break

    # 2 recovered low confidence (pick the lowest-confidence accepted recovery)
    if accepted:
        best = min(accepted, key=lambda r: r["detector_confidence"])
        picks.append(("02_recovered_low_confidence", best["frame_index"],
                      "CASE 2  low-confidence player RECOVERED",
                      f"detector confidence {best['detector_confidence']:.3f} - far "
                      f"below the 0.60 high gate\nrecovery confidence "
                      f"{best['recovery_confidence']:.3f} from IoU + geometry + court\n"
                      f"track {best['track_id']}, gap {best['gap_frames']} frames",
                      [(best["bbox_xyxy"], "recovered candidate", (0, 190, 255))]))

    # 3 short miss held by prediction
    for f in per["frames"]:
        ps = [p for p in f["players"] if p["is_player"]]
        pr = [p for p in ps if p["detection_source"] == "predicted"
              and 1 <= p["frames_since_real_detection"] <= 3]
        if pr and len(ps) >= 3:
            picks.append(("03_predicted_short_miss", f["frame_index"],
                          "CASE 3  short detector miss held by PREDICTION",
                          f"track {pr[0]['track_id']} has no detector evidence this "
                          f"frame\nreported as 'predicted', detector_confidence null - "
                          "never counted as a detection", None))
            break

    # 4 fully occluded / absent: fewer than 4 reported and NOT padded to 4
    for f in per["frames"]:
        if not f["court"]["valid"]:
            continue
        ps = [p for p in f["players"] if p["is_player"]]
        real = [p for p in ps if p["detection_source"] != "predicted"]
        if len(ps) <= 3 and len(real) == len(ps):
            picks.append(("04_absent_not_hallucinated", f["frame_index"],
                          "CASE 4  missing player correctly NOT hallucinated",
                          f"only {len(ps)} players reported, all with real detector "
                          "evidence\nno synthetic fourth box was invented to reach the "
                          "expected count", None))
            break

    # 5 non-player rejected
    for f in per["frames"]:
        npl = [p for p in f["players"] if not p["is_player"]]
        pl = [p for p in f["players"] if p["is_player"]]
        if npl and len(pl) >= 3:
            picks.append(("05_non_player_rejected", f["frame_index"],
                          "CASE 5  non-player correctly rejected",
                          f"{len(npl)} person track(s) held below the player-filter "
                          "threshold\nnever promoted, and never eligible for recovery",
                          None))
            break

    # 6 hard cut, recovery disabled
    sb = by_gate.get("shot_boundary", [])
    if sb:
        r = sb[0]
        picks.append(("06_cut_recovery_disabled", r["frame_index"],
                      "CASE 6  hard cut - recovery DISABLED",
                      f"track {r['track_id']} had a candidate at "
                      f"{r['detector_confidence']:.3f}\nrefused: candidate is in a "
                      "different shot, so 'the player was here before the cut'\n"
                      "is not evidence about after it", None))

    # 7 failed recovery on a quality gate
    for gate in ("geometry", "iou", "court_distance", "staleness"):
        if by_gate.get(gate):
            r = by_gate[gate][0]
            picks.append(("07_failed_recovery", r["frame_index"],
                          f"CASE 7  failed recovery - {gate} gate",
                          f"candidate at {r['detector_confidence']:.3f} near track "
                          f"{r['track_id']}\nrefused: "
                          f"{r['detail'].get('reason', gate)}\ntrack stays 'predicted' "
                          "rather than claiming weak evidence", None))
            break

    cap = cv2.VideoCapture(a.video)
    out_root = os.path.join(a.out_dir, "visualizations")
    made = []
    for name, fidx, title, note, extra in picks:
        rec = frames.get(fidx)
        if rec is None:
            near = min(frames, key=lambda k: abs(k - fidx))
            rec = frames[near]
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(fidx))
        ok, frame = cap.read()
        if not ok:
            continue
        sub = ("recovered" if "recovered" in name else
               "false_recovery" if "failed" in name or "cut" in name else "unrecovered")
        d = os.path.join(out_root, sub)
        os.makedirs(d, exist_ok=True)
        img = annotate(frame, rec["players"], title, note, extra)
        path = os.path.join(d, f"{name}_f{fidx:06d}.jpg")
        cv2.imwrite(path, img)
        made.append(path)
        print(f"  {name:32s} frame {fidx}")
    cap.release()

    # contact sheet for the report
    tiles = []
    for p in made:
        im = cv2.imread(p)
        if im is not None:
            tiles.append(cv2.resize(im, (760, 428)))
    if tiles:
        rows = (len(tiles) + 1) // 2
        sheet = np.zeros((428 * rows, 760 * 2, 3), np.uint8)
        for j, t in enumerate(tiles):
            sheet[428 * (j // 2):428 * (j // 2 + 1),
                  760 * (j % 2):760 * (j % 2 + 1)] = t
        cv2.imwrite(os.path.join(out_root, "validation_cases.jpg"), sheet)
    print(f"\n{len(made)} of 7 cases produced")


if __name__ == "__main__":
    main()
