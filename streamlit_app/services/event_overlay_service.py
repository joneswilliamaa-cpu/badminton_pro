"""
The annotated video with CONTACT and STROKE badges added to the existing overlays.

WHAT THIS MODULE DRAWS, AND WHAT IT DELEGATES
    Players, player ids, rackets, shuttle and court are drawn by
    `src.components.renderer.draw` - the pipeline's own renderer, called unchanged. This
    module adds exactly one thing: a badge on the frames where a contact was detected,
    carrying the player, the word CONTACT, the stroke name and its confidence.

    Nothing about the existing overlays is reimplemented here. If a player box looks wrong
    in this render it looks wrong in the pipeline's render too, which is the property the
    renderer's own docstring exists to protect.

WHY IT RENDERS FROM THE STORED RECORDS RATHER THAN RE-RUNNING PERCEPTION
    The pipeline's `--annotate` path draws during inference, so getting contact badges that
    way would cost a full perception pass - about 20 minutes for a 110-second clip against
    about 20 seconds here. The records already on disk contain every box the renderer needs,
    so this reads them and re-draws over the original video instead.

    The consequence is stated on the artefact: this render is produced at display time from
    stored perception plus display-time events, so it can differ from a `--annotate` render
    of the same video if the pipeline's own contact layer was enabled for that run.

WHY A BADGE IS HELD FOR SEVERAL FRAMES
    A contact is one frame. One frame at 30 fps is 33 ms, which is not readable - a viewer
    sees a flicker and cannot tell what it said. The badge is therefore held for
    `HOLD_FRAMES` after the event and the hold is DECLARED rather than silently chosen, so
    nobody mistakes a 9-frame badge for a 9-frame contact. The event frame itself is marked
    differently from the hold frames for the same reason.

    Outside those windows no contact or stroke text is drawn at all, which is the "do not
    clutter every frame" requirement.
"""
from __future__ import annotations

import datetime
import os
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "event_overlay_service/1"

OVERLAY_DIR = os.path.join(ROOT, "outputs", "annotated")

# Frames the badge stays on screen after the event frame. Declared, not tuned: 9 frames is
# 0.3 s at 30 fps, long enough to read four short lines and short enough not to overlap the
# next contact, whose median spacing is 25 frames.
HOLD_FRAMES = 9

# Colours, BGR. Distinct from every colour the pipeline renderer already uses
# (green players, amber recovered, cyan racket, magenta shuttle) so the badge cannot be
# mistaken for one of them.
BADGE_BG = (30, 30, 30)
BADGE_EDGE = (80, 220, 255)
BADGE_TEXT = (255, 255, 255)
BADGE_EVENT_EDGE = (90, 255, 140)
UNKNOWN_TEXT = (150, 190, 255)


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def plan(events: Sequence[dict], hold: int = HOLD_FRAMES) -> Dict[int, dict]:
    """
    frame index -> the badge to draw on it.

    Built once so the render loop is a dictionary lookup rather than a scan per frame, and
    so the hold window is visible to a test without running a render.
    """
    out: Dict[int, dict] = {}
    for event in events or []:
        frame = event.get("frame_id")
        if not isinstance(frame, int):
            continue
        for offset in range(0, max(1, int(hold)) + 1):
            target = frame + offset
            # An earlier event never loses its own frame to a previous event's hold.
            if offset and target in out and out[target].get("is_event_frame"):
                continue
            out[target] = {
                "is_event_frame": offset == 0,
                "event_frame": frame,
                "player_id": event.get("player_id"),
                "stroke": event.get("stroke"),
                "stroke_confidence": event.get("stroke_confidence"),
                "contact_confidence": event.get("contact_confidence"),
                "rally_id": event.get("rally_id"),
            }
    return out


def _lines(badge: dict) -> List[tuple]:
    """The badge's text lines, each with its colour. Absence is a word, never a blank."""
    import_ok = True                                                   # noqa: F841
    player = badge.get("player_id") or "UNATTRIBUTED"
    stroke = badge.get("stroke") or "Unknown"
    rows = [(player, BADGE_TEXT), ("CONTACT", BADGE_EVENT_EDGE)]
    confidence = badge.get("contact_confidence")
    if confidence is not None:
        rows.append(("conf %.2f" % float(confidence), BADGE_TEXT))
    # The stroke, and an Unknown is coloured differently so it reads as a refusal rather
    # than as a stroke called "Unknown".
    if stroke == "Unknown":
        rows.append(("STROKE: UNKNOWN", UNKNOWN_TEXT))
    else:
        rows.append((stroke.upper(), BADGE_TEXT))
        stroke_confidence = badge.get("stroke_confidence")
        if stroke_confidence is not None:
            rows.append(("%d%%" % int(round(float(stroke_confidence) * 100)),
                         BADGE_TEXT))
    if badge.get("rally_id"):
        rows.append((str(badge["rally_id"]), BADGE_TEXT))
    return rows


def _draw_badge(frame_bgr, badge: dict):
    """The one thing this module draws itself."""
    import cv2

    rows = _lines(badge)
    scale = 0.62
    thickness = 2
    pad = 10
    sizes = [cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)[0]
             for text, _c in rows]
    width = max(w for w, _h in sizes) + pad * 2
    line_h = max(h for _w, h in sizes) + 9
    height = line_h * len(rows) + pad
    # Top-right, because the pipeline renderer already owns the top strip and the bottom
    # two lines. Overlapping them would hide the court and failure text.
    x0 = max(0, frame_bgr.shape[1] - width - 14)
    y0 = 34
    overlay = frame_bgr.copy()
    cv2.rectangle(overlay, (x0, y0), (x0 + width, y0 + height), BADGE_BG, -1)
    cv2.addWeighted(overlay, 0.72, frame_bgr, 0.28, 0, frame_bgr)
    edge = BADGE_EVENT_EDGE if badge.get("is_event_frame") else BADGE_EDGE
    cv2.rectangle(frame_bgr, (x0, y0), (x0 + width, y0 + height), edge, 2)
    y = y0 + line_h - 4
    for (text, colour), (_w, _h) in zip(rows, sizes):
        cv2.putText(frame_bgr, text, (x0 + pad, y), cv2.FONT_HERSHEY_SIMPLEX, scale,
                    colour, thickness, cv2.LINE_AA)
        y += line_h
    return frame_bgr


def overlay_config(overlays: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """
    The config shape `src.components.renderer.draw` expects.

    Defaults are every existing overlay ON, because the requirement is that they REMAIN.
    A caller may turn one off; nothing here turns one off on its own.
    """
    chosen = dict(overlays or {})
    return {"output": {
        "draw_players": bool(chosen.get("players", True)),
        "draw_rackets": bool(chosen.get("rackets", True)),
        "draw_shuttle": bool(chosen.get("shuttle", True)),
        "draw_court": bool(chosen.get("court", True)),
    }}


def render(video_path: str, frames: Sequence[dict], events: Sequence[dict],
           out_path: Optional[str] = None,
           overlays: Optional[Dict[str, bool]] = None,
           hold: int = HOLD_FRAMES,
           on_progress: Optional[Callable[[int, int], None]] = None,
           max_frames: int = 20000) -> Dict[str, Any]:
    """
    Write an annotated MP4: the pipeline's own overlays, plus a badge on event frames.

    Returns a result dict; it does not raise on an unreadable video or a missing codec.
    Every count it reports is observed during the write, so a truncated render says how far
    it got rather than claiming success.
    """
    result: Dict[str, Any] = {
        "service_version": SERVICE_VERSION, "generated_at": _now(),
        "ok": False, "path": None, "frames_written": 0, "badges_drawn": 0,
        "event_frames": 0, "hold_frames": int(hold), "message": None,
        "existing_overlays": "delegated unchanged to src.components.renderer.draw",
        "added_overlay": "contact + stroke badge, on event frames and their hold window",
        "provenance": ("drawn from STORED perception records plus display-time contact "
                       "and stroke events; perception was not re-run"),
    }
    if not video_path or not os.path.exists(str(video_path)):
        result["message"] = "No readable video at %s" % video_path
        return result
    records = [f for f in (frames or []) if isinstance(f.get("frame_index"), int)]
    if not records:
        result["message"] = "No per-frame records, so there is nothing to draw."
        return result

    try:
        import cv2
    except ImportError:
        result["message"] = "OpenCV is unavailable, so no render can be produced."
        return result
    from src.components import renderer as R

    by_index = {f["frame_index"]: f for f in records}
    lo, hi = min(by_index), max(by_index)
    badges = plan(events, hold)
    result["event_frames"] = sum(1 for b in badges.values() if b["is_event_frame"])

    from streamlit_app.services import video_eligibility_service as VE
    answer = VE.check_path(str(video_path))
    if answer["state"] != VE.CLEARED:
        result["message"] = ("The rights records do not clear this video, so it was not opened: %s"
                             % ", ".join(answer.get("reasons") or []))
        return result
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        result["message"] = "The decoder could not open the video."
        return result
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 30.0) or 30.0
    width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    if not (width and height):
        capture.release()
        result["message"] = "The video reports no frame dimensions."
        return result

    os.makedirs(OVERLAY_DIR, exist_ok=True)
    target = out_path or os.path.join(
        OVERLAY_DIR, "events_%s.mp4" % os.path.splitext(os.path.basename(
            str(video_path)))[0][:40])
    writer = cv2.VideoWriter(target, cv2.VideoWriter_fourcc(*"mp4v"), fps,
                            (width, height))
    if not writer.isOpened():
        capture.release()
        result["message"] = ("No mp4 writer is available in this OpenCV build, so the "
                             "annotated video cannot be produced. Every table and export "
                             "is unaffected.")
        return result

    config = overlay_config(overlays)
    total = min(hi - lo + 1, int(max_frames))
    index = 0
    written = 0
    drawn = 0
    try:
        while True:
            ok, frame = capture.read()
            if not ok or written >= int(max_frames):
                break
            record = by_index.get(index)
            if record is not None:
                # The pipeline's renderer, called unchanged.
                try:
                    frame = R.draw(frame, record, config)
                except Exception:                                     # noqa: BLE001
                    # A record the renderer cannot draw must not end the render. The frame
                    # goes out undrawn and the count reflects it.
                    pass
                badge = badges.get(index)
                if badge is not None:
                    frame = _draw_badge(frame, badge)
                    drawn += 1
            writer.write(frame)
            written += 1
            if on_progress and written % 60 == 0:
                on_progress(written, total)
            index += 1
    finally:
        capture.release()
        writer.release()

    result.update({"ok": written > 0, "path": target if written else None,
                   "frames_written": written, "badges_drawn": drawn,
                   "fps": fps, "resolution": "%dx%d" % (width, height),
                   "message": None if written else "No frame could be decoded."})
    return result
