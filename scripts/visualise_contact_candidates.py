"""
STEP 8: optional debug visualisation for MULTI_FRAME_CONTACT_CANDIDATE_DETECTION.

OFF BY DEFAULT AND OPT-IN ONLY. `contact_detection.debug_visualisation` ships false and this
script is never invoked by the pipeline; it is a separate program that reads a JSONL and a
video after the fact. The production pipeline must run without it.

WHAT IT DRAWS
    the shuttle trajectory across the event window        (polyline, oldest faint)
    the temporal window                                   (per-frame markers with offsets)
    the candidate event frame                             (highlighted)
    every racket detection, and the candidate racket      (distinguished)
    the pre / post direction vectors when available
    the event status, score, evidence and reasons         ANNOTATED MODE ONLY

TWO MODES, AND THE DIFFERENCE MATTERS
    --mode annotated   full diagnostics. For debugging.
    --mode blind       geometry and motion ONLY. No status, no score, no evidence, no
                       reasons, no colour that encodes a decision. This is what a review
                       packet uses.

    The brief's requirement is "do not colour the visualisation by hidden ground-truth
    labels during blind review". This goes further and hides the MODEL's own verdict too,
    because a reviewer shown a box labelled HIGH_EVIDENCE is no longer an independent
    reviewer - and there are no ground-truth labels to leak, so the model's output is the
    only thing that could bias the review.

    python scripts/visualise_contact_candidates.py --jsonl RUN.jsonl --video V.mp4 \
        --out outputs/contact_detection/debug --mode annotated
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Dict, List, Optional

import cv2

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# Deliberately NOT keyed by status. In annotated mode the status is printed as TEXT; giving
# each status its own colour is what makes a contact sheet readable at a glance and therefore
# what makes a blind review impossible, so the two are kept separate.
TRAJ_C = (255, 0, 200)
TRAJ_FAINT = (150, 60, 130)
EVENT_C = (255, 255, 255)
RACKET_C = (0, 220, 255)
CANDIDATE_RACKET_C = (60, 255, 60)
VECTOR_PRE = (255, 200, 0)
VECTOR_POST = (0, 160, 255)
NEUTRAL = (200, 200, 200)
FONT = cv2.FONT_HERSHEY_SIMPLEX


def load_jsonl(path: str) -> List[dict]:
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def _centre(b):
    return (int(round((b[0] + b[2]) / 2.0)), int(round((b[1] + b[3]) / 2.0)))


def draw_contact(frame_bgr, event: dict, records_by_frame: Dict[int, dict],
                 mode: str = "annotated"):
    """
    One rendered frame for one contact-candidate event.

    Draws ONLY what is in the published record, never from internal state - the same rule the
    existing debug renderer follows. If the picture looks wrong, the record is wrong, and a
    visualiser that recomputed the features could hide exactly the bug it exists to reveal.
    """
    d = frame_bgr.copy()
    H, W = d.shape[:2]
    blind = mode == "blind"

    win = (event.get("shuttle_track_window") or {}).get("frames") or []
    event_frame = event.get("frame_index")

    # ---- every racket detection on the event frame, from that frame's own record
    ev_rec = records_by_frame.get(event_frame)
    if ev_rec:
        for r in ev_rec.get("rackets") or []:
            x1, y1, x2, y2 = [int(round(v)) for v in r["bbox"]]
            cv2.rectangle(d, (x1, y1), (x2, y2), RACKET_C, 1)

    # ---- the candidate racket, drawn from the record's own bbox so the picture cannot
    # disagree with the decision. `detection_index` is scoped to `index_scope_frame` and is
    # deliberately not resolved against this frame's array.
    cr = event.get("candidate_racket") or {}
    if cr.get("bbox"):
        x1, y1, x2, y2 = [int(round(v)) for v in cr["bbox"]]
        cv2.rectangle(d, (x1, y1), (x2, y2), CANDIDATE_RACKET_C, 2)
        if not blind:
            scope = cr.get("index_scope_frame")
            cv2.putText(d, f"racket[{cr.get('detection_index')}]@f{scope}",
                        (x1, max(12, y1 - 6)), FONT, 0.45, CANDIDATE_RACKET_C, 1,
                        cv2.LINE_AA)

    # ---- the shuttle trajectory across the window. Older frames are drawn fainter, which
    # encodes TIME and not a verdict, so it is safe in blind mode.
    pts = []
    for fr in win:
        if fr.get("bbox") is None:
            continue
        pts.append((fr["offset"], _centre(fr["bbox"]), fr))
    pts.sort(key=lambda t: t[0])
    for (o0, p0, _f0), (o1, p1, _f1) in zip(pts, pts[1:]):
        cv2.line(d, p0, p1, TRAJ_FAINT if o1 <= 0 else TRAJ_C, 2, cv2.LINE_AA)
    for offset, p, fr in pts:
        is_event = offset == 0
        cv2.circle(d, p, 7 if is_event else 4, EVENT_C if is_event else TRAJ_C,
                   2 if is_event else -1)
        cv2.putText(d, f"{offset:+d}", (p[0] + 8, p[1] - 8), FONT, 0.4, NEUTRAL, 1,
                    cv2.LINE_AA)

    # ---- window frames with NO detection: marked so a reviewer can see the gaps rather
    # than reading a straight line between two distant observations as smooth flight.
    if not blind:
        missing = [f"{fr['offset']:+d}:{fr['state']}" for fr in win
                   if fr.get("bbox") is None]
        if missing:
            cv2.putText(d, "no shuttle at " + " ".join(missing), (10, H - 56), FONT,
                        0.45, (80, 160, 255), 1, cv2.LINE_AA)

    # ---- direction vectors, reconstructed from the published window only. Drawn in both
    # modes: they are the MOTION a reviewer is being asked to judge, not a verdict about it.
    if len(pts) >= 3:
        ev = next((p for o, p, _f in pts if o == 0), None)
        pre = [p for o, p, _f in pts if o < 0]
        post = [p for o, p, _f in pts if o > 0]
        if ev is not None and pre:
            cv2.arrowedLine(d, pre[0], ev, VECTOR_PRE, 2, cv2.LINE_AA, tipLength=0.25)
        if ev is not None and post:
            cv2.arrowedLine(d, ev, post[-1], VECTOR_POST, 2, cv2.LINE_AA, tipLength=0.25)

    # ---- header
    cv2.rectangle(d, (0, 0), (W, 26), (0, 0, 0), -1)
    if blind:
        # No status, no score, no reasons, no event id. Just where and when.
        head = (f"event frame f{event_frame}  t={event.get('timestamp_s')}s  "
                f"window {len(win)} frames")
    else:
        head = (f"f{event_frame}  t={event.get('timestamp_s')}s  "
                f"{event.get('status')}  score={event.get('score')}  "
                f"{event.get('event_id')}  latency={event.get('latency_frames')}f")
    cv2.putText(d, head, (10, 18), FONT, 0.55, (255, 255, 255), 1, cv2.LINE_AA)

    if blind:
        cv2.putText(d, "BLIND REVIEW - model output withheld", (10, H - 12), FONT,
                    0.5, NEUTRAL, 1, cv2.LINE_AA)
        return d

    # ---- evidence and reasons, annotated mode only
    y = 46
    evd = event.get("evidence") or {}
    prov = event.get("evidence_provenance") or {}
    for k in ("proximity", "direction_change", "speed_change", "temporal_support",
              "pose_support", "association_support"):
        v = evd.get(k)
        txt = f"{k:<20} {'null' if v is None else f'{v:.3f}'}  [{prov.get(k)}]"
        cv2.putText(d, txt, (10, y), FONT, 0.42, (220, 220, 220), 1, cv2.LINE_AA)
        y += 15
    raw = event.get("evidence_raw") or {}
    for k in ("direction_change_deg", "gap_over_racket_diagonal", "containment",
              "relative_motion_over_window_norm"):
        if k in raw:
            cv2.putText(d, f"{k:<34} {raw[k]}", (10, y), FONT, 0.42, (190, 190, 190), 1,
                        cv2.LINE_AA)
            y += 15
    mf = event.get("member_frames") or []
    if mf:
        cv2.putText(d, f"grouped frames {mf}  {event.get('member_status_counts')}",
                    (10, y), FONT, 0.42, (190, 190, 190), 1, cv2.LINE_AA)
        y += 15
    for r in (event.get("reasons") or [])[:6]:
        cv2.putText(d, "- " + r, (10, y), FONT, 0.4, (150, 220, 255), 1, cv2.LINE_AA)
        y += 14
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", required=True, help="a run whose records carry "
                                                   "system.contact_candidate")
    ap.add_argument("--video", required=True)
    ap.add_argument("--out", default=os.path.join("outputs", "contact_detection", "debug"))
    ap.add_argument("--mode", choices=("annotated", "blind"), default="annotated")
    ap.add_argument("--start-frame-offset", type=int, default=0,
                    help="frame_index of the first decoded frame, when the run was not "
                         "started at second 0")
    ap.add_argument("--limit", type=int, default=0, help="0 = every event")
    a = ap.parse_args()

    records = load_jsonl(a.jsonl)
    by_frame = {int(r["frame_index"]): r for r in records}
    events = [(r["system"]["contact_candidate"]) for r in records
              if isinstance((r.get("system") or {}).get("contact_candidate"), dict)
              and r["system"]["contact_candidate"].get("status") != "NONE"]
    if not events:
        print("no contact-candidate events in this run - nothing to draw")
        print("(the layer ships DISABLED, so a production run publishes no key at all)")
        return 0
    if a.limit:
        events = events[:a.limit]

    os.makedirs(a.out, exist_ok=True)
    cap = cv2.VideoCapture(a.video)
    if not cap.isOpened():
        print(f"cannot open {a.video}")
        return 1

    made = 0
    for ev in events:
        fi = int(ev["frame_index"])
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, fi - a.start_frame_offset))
        ok, frame = cap.read()
        if not ok:
            print(f"  could not decode frame {fi}")
            continue
        img = draw_contact(frame, ev, by_frame, a.mode)
        name = (f"{ev['event_id']}_f{fi}.jpg" if a.mode == "annotated"
                # blind file names must not leak the verdict or the ranking either
                else f"blind_{made + 1:04d}.jpg")
        cv2.imwrite(os.path.join(a.out, name), img,
                    [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        made += 1
    cap.release()
    print(f"{made} frame(s) -> {a.out}  (mode={a.mode})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
