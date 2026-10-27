"""
Render the Phase 16 annotated video.

WHAT IS DRAWN, ALL OF WHICH PHASE 16 ASKS FOR
    player id, player box, racket, shuttle, court, contact event, stroke label,
    stroke confidence, rally id, rally timer.

HONESTY IN THE OVERLAY ITSELF
    A viewer of a rendered video will believe what it says, so the overlay says only what
    the records say:
      - a stroke the classifier declined is drawn as `UNKNOWN`, not as its best guess
      - the confidence is printed with `uncal` beside it, because it is an uncalibrated
        softmax maximum and not a probability of being right
      - the rally banner reads `RALLY CANDIDATE`, since no rally boundary in this system is
        validated
      - a frame outside any rally says `NO RALLY`, which is the machine's state and not a
        claim that play stopped

NOTHING IS RECOMPUTED HERE
    Every value drawn comes from the records already produced. The renderer does no
    detection, no classification and no segmentation, so what is seen is what was measured.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

RENDERER_VERSION = "stroke_rally_overlay/1"

# BGR
C_PLAYER = (80, 220, 90)
C_PLAYER_ALT = (240, 180, 60)
C_RACKET = (60, 200, 255)
C_SHUTTLE = (70, 70, 255)
C_COURT = (200, 200, 200)
C_TEXT = (255, 255, 255)
C_PANEL = (28, 28, 28)
C_CONTACT = (0, 215, 255)
C_RALLY = (255, 210, 120)
C_UNKNOWN = (150, 150, 150)

# How long a contact flash and its stroke label stay on screen, in frames. Long enough to
# read at 30 fps, short enough not to overlap the next stroke.
LABEL_HOLD_FRAMES = 20


def _put(img, text, org, scale=0.5, colour=C_TEXT, thick=1, shadow=True):
    import cv2
    if shadow:
        cv2.putText(img, text, (org[0] + 1, org[1] + 1), cv2.FONT_HERSHEY_SIMPLEX,
                    scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, colour, thick,
                cv2.LINE_AA)


def _panel(img, x, y, w, h, alpha=0.55):
    import cv2
    import numpy as np
    sub = img[y:y + h, x:x + w]
    if sub.size == 0:
        return
    overlay = np.full(sub.shape, C_PANEL, dtype=sub.dtype)
    img[y:y + h, x:x + w] = cv2.addWeighted(overlay, alpha, sub, 1 - alpha, 0)


def render(video_path: str, records: Sequence[dict], arm: Dict[str, Any],
           court, out_path: str, start_sec: float, seconds: float,
           stride: int = 1, verbose: bool = True) -> Dict[str, Any]:
    """
    Draw the overlay for one arm's results.

    `arm` is one entry of the integration report's `arms`: it supplies the stroke records
    and the per-frame rally state, both already computed.
    """
    import cv2

    by_frame = {r["frame_index"]: r for r in records if isinstance(
        r.get("frame_index"), int)}
    if not by_frame:
        raise ValueError("no records to render")
    strokes_by_frame: Dict[int, dict] = {}
    for s in arm.get("stroke_records") or []:
        f = s.get("contact_frame")
        if isinstance(f, int):
            strokes_by_frame[f] = s
    rally_by_frame: Dict[int, dict] = {}
    for r in arm.get("per_frame_rally") or []:
        f = r.get("frame_index")
        if isinstance(f, int):
            rally_by_frame[f] = r
    # rally_id -> a short human number, so the banner is readable
    order: Dict[str, int] = {}
    for r in arm.get("rallies") or []:
        if r.get("rally_id") and r["rally_id"] not in order:
            order[r["rally_id"]] = len(order) + 1

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"cannot open {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    first = min(by_frame)
    last = max(by_frame)
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    writer = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*"mp4v"),
                             fps / max(1, stride), (W, H))
    if not writer.isOpened():
        raise ValueError(f"cannot open writer for {out_path}")

    # court quad, drawn once per frame from the annotated geometry
    quad = [(int(round(x)), int(round(y))) for x, y in court.quad]

    written = 0
    held_label: Optional[Tuple[int, dict]] = None
    t0 = time.perf_counter()
    fidx = first
    while fidx <= last:
        ok, frame = cap.read()
        if not ok:
            break
        rec = by_frame.get(fidx)
        if rec is not None:
            # ---- court
            for i in range(4):
                cv2.line(frame, quad[i], quad[(i + 1) % 4], C_COURT, 1, cv2.LINE_AA)

            # ---- players + pose-free boxes with ids
            for k, p in enumerate(rec.get("players") or []):
                bb = p.get("bbox")
                if not (isinstance(bb, (list, tuple)) and len(bb) == 4):
                    continue
                x1, y1, x2, y2 = (int(round(float(v))) for v in bb)
                col = C_PLAYER if k % 2 == 0 else C_PLAYER_ALT
                cv2.rectangle(frame, (x1, y1), (x2, y2), col, 2)
                tid = p.get("local_track_id")
                _put(frame, f"P{tid}", (x1, max(14, y1 - 6)), 0.55, col, 2)

            # ---- rackets
            for o in rec.get("rackets") or []:
                bb = o.get("bbox")
                if not (isinstance(bb, (list, tuple)) and len(bb) == 4):
                    continue
                x1, y1, x2, y2 = (int(round(float(v))) for v in bb)
                cv2.rectangle(frame, (x1, y1), (x2, y2), C_RACKET, 1)
                _put(frame, "racket", (x1, max(12, y1 - 4)), 0.4, C_RACKET, 1)

            # ---- shuttle
            sh = rec.get("shuttle")
            if isinstance(sh, dict) and isinstance(sh.get("bbox"), (list, tuple)):
                x1, y1, x2, y2 = (float(v) for v in sh["bbox"])
                cx, cy = int(round((x1 + x2) / 2)), int(round((y1 + y2) / 2))
                cv2.circle(frame, (cx, cy), 9, C_SHUTTLE, 2)
                cv2.circle(frame, (cx, cy), 2, C_SHUTTLE, -1)
                _put(frame, "shuttle", (cx + 12, cy - 8), 0.4, C_SHUTTLE, 1)

            # ---- contact + stroke label, held for a readable window
            s = strokes_by_frame.get(fidx)
            if s is not None:
                held_label = (fidx, s)
            if held_label is not None and fidx - held_label[0] <= LABEL_HOLD_FRAMES:
                sf, sd = held_label
                lab = sd.get("stroke_label")
                conf = sd.get("confidence")
                status = sd.get("status")
                if lab:
                    txt = f"{lab.upper()}  {conf:.2f} uncal" if conf is not None \
                        else lab.upper()
                    col = C_CONTACT
                else:
                    # The model declined, or the hitter could not be associated. Say so.
                    txt = f"UNKNOWN ({status})"
                    col = C_UNKNOWN
                _panel(frame, 8, H - 74, min(W - 16, 560), 30)
                _put(frame, f"CONTACT f{sf}  {txt}", (16, H - 52), 0.62, col, 2)
                if sd.get("player_id"):
                    _put(frame, f"hitter: {sd['player_id']}", (16, H - 16), 0.5,
                         C_TEXT, 1)

            # ---- rally banner
            rr = rally_by_frame.get(fidx)
            _panel(frame, 8, 8, min(W - 16, 470), 62)
            if rr and rr.get("in_rally"):
                num = order.get(rr.get("rally_id"), 0)
                el = rr.get("rally_elapsed_ms") or 0
                _put(frame, f"RALLY CANDIDATE #{num}   {el / 1000.0:6.2f}s",
                     (16, 32), 0.66, C_RALLY, 2)
                _put(frame, f"{rr.get('rally_id')}  strokes={rr.get('stroke_count_so_far')}"
                            f"  state={rr.get('state')}", (16, 56), 0.44, C_TEXT, 1)
            else:
                _put(frame, "NO RALLY", (16, 32), 0.66, C_UNKNOWN, 2)
                _put(frame, f"state={(rr or {}).get('state', 'IDLE')}", (16, 56),
                     0.44, C_TEXT, 1)

            # ---- frame / provenance strip
            _panel(frame, W - 322, H - 30, 314, 22)
            _put(frame, f"f{fidx}  t={fidx / fps:7.2f}s  NOT_VALIDATED",
                 (W - 314, H - 14), 0.44, C_TEXT, 1)

        writer.write(frame)
        written += 1
        if verbose and written % 300 == 0:
            print(f"    render {written} frames ({time.perf_counter() - t0:.0f}s)",
                  file=sys.stderr, flush=True)
        fidx += 1
        if stride > 1:
            for _ in range(stride - 1):
                if not cap.grab():
                    break
                fidx += 1

    cap.release()
    writer.release()
    return {
        "renderer_version": RENDERER_VERSION,
        "path": os.path.relpath(out_path, HERE).replace("\\", "/"),
        "frames_written": written,
        "resolution": [W, H],
        "fps": round(fps / max(1, stride), 3),
        "bytes": os.path.getsize(out_path) if os.path.exists(out_path) else 0,
        "overlay_contents": ["court", "player box", "player id", "racket", "shuttle",
                             "contact event", "stroke label", "stroke confidence",
                             "rally id", "rally timer", "rally state"],
        "honesty_notes": [
            "a declined stroke is drawn as UNKNOWN with its status, never as a best guess",
            "confidence is marked `uncal`: it is a softmax maximum, not a probability",
            "the banner says RALLY CANDIDATE because no rally boundary here is validated",
            "every value drawn comes from the records; the renderer computes nothing",
        ],
    }
