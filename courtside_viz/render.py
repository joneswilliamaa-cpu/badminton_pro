"""
Drawing: the project's own renderer for boxes, plus four COURTSIDE-style layers.

    delegated, unchanged   src.components.renderer.draw   boxes, rackets, shuttle box, court
                                                          validity text, header
    ported (COURTSIDE      pose skeleton                  render_overlay.SKELETON, KP_MIN_CONF
    render_overlay.py /    shuttle trail                  fading comet over the last frames
    viz.py, MIT,           contact marker                 ring at the contact + its outcome
    (c) 2026 J. Lim)       mini-court inset               live positions, project frame, gated

Everything drawn comes from the view model (courtside_viz.adapter). Nothing here reads a model,
a tracker or a database, and nothing is drawn from an unsound court. Rendering a VIDEO needs a
video the caller has already cleared; a court-space replay needs no video at all.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional, Sequence

from courtside_viz import court as CT

# COCO-17 bones (COURTSIDE render_overlay.SKELETON) and its joint-confidence floor.
SKELETON = [(5, 7), (7, 9), (6, 8), (8, 10),
            (5, 6), (5, 11), (6, 12), (11, 12),
            (11, 13), (13, 15), (12, 14), (14, 16),
            (0, 5), (0, 6)]
KP_MIN_CONF = 0.3
TRAIL_FRAMES = 12          # COURTSIDE TRAIL
FLASH_FRAMES = 6           # ring visible for this many frames after the contact
CALL_FRAMES = 24           # the outcome text lingers longer so it can be read
NEAR_C = (255, 140, 0)     # COURTSIDE viz.NEAR_C (BGR)
FAR_C = (0, 90, 255)       # COURTSIDE viz.FAR_C
GREY = (150, 150, 150)
RING_C = (110, 255, 105)
CALL_C = (60, 245, 212)
ABSTAIN_C = (150, 190, 255)
LAYERS = ("base", "skeleton", "trail", "contact", "minimap")

OUTCOME_TEXT = {
    "ABSTAINED": "STROKE WITHHELD",
    "ATTRIBUTION_UNRESOLVED": "NO HITTER - NOT CLASSIFIED",
    "INVALID_FEATURES": "NO FEATURES - NOT CLASSIFIED",
    "MODEL_UNAVAILABLE": "STROKE MODEL NOT LOADED",
    "NOT_INVOKED": "NOT CLASSIFIED",
}


def _colour(player: Dict[str, Any]) -> tuple:
    xy = player.get("court_xy")
    if not xy:
        return GREY
    return FAR_C if CT.half_of(xy[1]) == "FAR" else NEAR_C


def draw_skeleton(img, keypoints, colour) -> None:
    import cv2
    if not keypoints:
        return
    for a, b in SKELETON:
        if keypoints[a][2] >= KP_MIN_CONF and keypoints[b][2] >= KP_MIN_CONF:
            cv2.line(img, (int(keypoints[a][0]), int(keypoints[a][1])),
                     (int(keypoints[b][0]), int(keypoints[b][1])), colour, 2)
    for x, y, c in keypoints:
        if c >= KP_MIN_CONF:
            cv2.circle(img, (int(x), int(y)), 3, (255, 255, 255), -1)


def draw_trail(img, view: Dict[str, Any], frame: int) -> int:
    """Fading shuttle comet over the previous TRAIL_FRAMES. Returns points drawn."""
    import cv2
    drawn = 0
    for g in range(frame - TRAIL_FRAMES, frame + 1):
        fv = view["frames"].get(g)
        s = (fv or {}).get("shuttle")
        if not s:
            continue
        fade = max(0.15, 1.0 - (frame - g) / float(TRAIL_FRAMES))
        cv2.circle(img, (int(s["xy"][0]), int(s["xy"][1])), max(2, int(6 * fade)),
                   (int(90 * fade), int(255 * fade), int(255 * fade)), -1)
        drawn += 1
    return drawn


def call_text(event: Dict[str, Any]) -> str:
    """What the contact marker says. A label only for a PREDICTED contact, with its score
    named as a score (uncalibrated), never as a percentage chance."""
    if event.get("outcome") == "PREDICTED" and event.get("label"):
        score = event.get("score")
        return "%s  score %.2f" % (str(event["label"]).upper(), score) \
            if isinstance(score, (int, float)) else str(event["label"]).upper()
    return OUTCOME_TEXT.get(event.get("outcome"), "NOT CLASSIFIED")


def draw_contacts(img, view: Dict[str, Any], frame: int) -> int:
    """Ring at the shuttle where it was at each recent contact, plus its call. Returns rings."""
    import cv2
    rings = 0
    for ef, event in view["events"].items():
        age = frame - ef
        if not 0 <= age <= CALL_FRAMES:
            continue
        s = (view["frames"].get(ef) or {}).get("shuttle")
        anchor = (int(s["xy"][0]), int(s["xy"][1])) if s else (40, 70)
        if age <= FLASH_FRAMES and s:
            cv2.circle(img, anchor, 12 + age * 4, RING_C, 2)
            rings += 1
        who = event.get("player") or "UNATTRIBUTED"
        colour = CALL_C if event.get("outcome") == "PREDICTED" else ABSTAIN_C
        text = "%s: %s" % (who, call_text(event))
        if not s:
            text = "CONTACT f%d (no shuttle position)  %s" % (ef, text)
        cv2.putText(img, text, (anchor[0] + 18, anchor[1] - 12), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, colour, 2, cv2.LINE_AA)
    return rings


LAND_FRAMES = 45           # a landing marker (or a refusal notice, after the rally's final
                           # contact) stays this many frames
LAND_C = (40, 220, 255)


def landings_on(view: Dict[str, Any], frame: int) -> List[Dict[str, Any]]:
    """The ESTIMATED landings shown at `frame`: only on a frame whose own court is sound (the
    mini-court plots nothing otherwise), from the landing frame for LAND_FRAMES frames. An
    ABSTAINED landing is never drawn."""
    fv = view["frames"].get(frame) or {}
    if (fv.get("court") or {}).get("state") != CT.COURT_SOUND:
        return []
    return [d for d in view.get("landings") or []
            if d.get("status") == "ESTIMATED" and isinstance(d.get("landing_frame"), int)
            and 0 <= frame - d["landing_frame"] <= LAND_FRAMES]


UNVERIFIED_LEGEND = "landing = estimate, unverified"


def landing_text(d: Dict[str, Any]) -> str:
    """What a landing record says on screen: an estimate is labelled as one, with its
    uncertainty; a refusal says it was refused and why. Never a bare position."""
    if d.get("status") == "ESTIMATED":
        unc = d.get("uncertainty_m")
        return "landing (est.) %s +/-%s m, unverified" % (
            d.get("call") or "UNCERTAIN",
            "%.2f" % unc if isinstance(unc, (int, float)) else "?")
    return "landing refused: %s" % ((d.get("reasons") or ["NO_REASON_GIVEN"])[0])


def side_first_text(sf: Dict[str, Any]) -> str:
    if sf.get("attribution") == "TRACK":
        return "side-first (unverified): %s %s" % (sf.get("track_label"), sf.get("side"))
    return "side-first: UNKNOWN %s" % ",".join((sf.get("reasons") or ["NO_REASON_GIVEN"])[:1])


def landing_notes(view: Dict[str, Any], frame: int) -> List[str]:
    """The landing labels at `frame`: each shown estimate, and each refusal for LAND_FRAMES
    frames after its rally's final contact (a refusal places nothing, so it needs no court)."""
    notes = [landing_text(d) for d in landings_on(view, frame)]
    for d in view.get("landings") or []:
        cf = d.get("contact_frame")
        if d.get("status") == "ABSTAINED" and isinstance(cf, int) and \
                0 <= frame - cf <= LAND_FRAMES:
            notes.append(landing_text(d))
    return notes


def draw_landings(img, view: Dict[str, Any], frame: int, scale: float) -> int:
    """A cross at each shown landing, inside a circle of its uncertainty, labelled as an
    estimate with its line call, and the legend saying estimates are unverified."""
    import cv2
    n = 0
    for d in landings_on(view, frame):
        x, y = d["court_xy"]
        c = CT.to_px(x, y, scale)
        unc = d.get("uncertainty_m")
        r = max(3, int(round(float(unc) * scale))) if isinstance(unc, (int, float)) else 3
        cv2.circle(img, c, r, LAND_C, 1, cv2.LINE_AA)
        cv2.line(img, (c[0] - 4, c[1] - 4), (c[0] + 4, c[1] + 4), LAND_C, 2, cv2.LINE_AA)
        cv2.line(img, (c[0] - 4, c[1] + 4), (c[0] + 4, c[1] - 4), LAND_C, 2, cv2.LINE_AA)
        cv2.putText(img, "est. %s" % (d.get("call") or "UNCERTAIN"), (c[0] + 7, c[1] + 4),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.34, LAND_C, 1, cv2.LINE_AA)
        n += 1
    if n:
        cv2.putText(img, UNVERIFIED_LEGEND, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.34, LAND_C, 1,
                    cv2.LINE_AA)
    return n


def minimap(view: Dict[str, Any], frame: int, scale: float = CT.SCALE):
    """The top-down court for one frame. A frame with no sound court says so, plots none."""
    import cv2
    img = CT.render_minimap(scale)
    fv = view["frames"].get(frame) or {}
    state = (fv.get("court") or {}).get("state", CT.COURT_NONE)
    if state != CT.COURT_SOUND:
        why = ",".join((fv.get("court") or {}).get("reasons") or [])[:24]
        cv2.putText(img, "court: %s" % ("failed check" if state == CT.COURT_FAILED
                                        else "none"), (6, 16), cv2.FONT_HERSHEY_SIMPLEX,
                    0.42, (60, 60, 255), 1, cv2.LINE_AA)
        if why:
            cv2.putText(img, why, (6, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (60, 60, 255),
                        1, cv2.LINE_AA)
        return img
    for p in fv.get("players") or []:
        if p.get("court_xy"):
            CT.draw_point(img, p["court_xy"][0], p["court_xy"][1], _colour(p), 5,
                          p.get("track_label"), scale)
    if "landings" in view:
        draw_landings(img, view, frame, scale)
    return img


def annotate(frame_bgr, record: Optional[Dict[str, Any]], view: Dict[str, Any], frame: int,
             layers: Sequence[str] = LAYERS) -> Dict[str, Any]:
    """One annotated frame and what was drawn on it (counts are measured, not assumed)."""
    out = frame_bgr.copy()
    drawn = {"base": False, "skeletons": 0, "trail_points": 0, "rings": 0,
             "minimap": False}
    if "base" in layers and record is not None:
        try:
            from src.components import renderer as R
            out = R.draw(out, record, {"output": {"draw_players": True,
                                                   "draw_rackets": True,
                                                   "draw_shuttle": True,
                                                   "draw_court": True}})
            drawn["base"] = True
        except Exception:                                             # noqa: BLE001
            drawn["base"] = False     # a record the pipeline renderer cannot draw
    fv = view["frames"].get(frame) or {}
    if "skeleton" in layers:
        for p in fv.get("players") or []:
            if p.get("keypoints"):
                draw_skeleton(out, p["keypoints"], _colour(p))
                drawn["skeletons"] += 1
    if "trail" in layers:
        drawn["trail_points"] = draw_trail(out, view, frame)
    if "contact" in layers:
        drawn["rings"] = draw_contacts(out, view, frame)
    if "minimap" in layers:
        h, w = out.shape[:2]
        scale = max(6.0, min(float(CT.SCALE), (0.45 * h - 2 * CT.PAD) / CT.COURT_LENGTH_M))
        mm = minimap(view, frame, scale)
        mh, mw = mm.shape[:2]
        if mh + 40 < h and mw + 12 < w:
            y0, x0 = h - mh - 40, w - mw - 12
            out[y0:y0 + mh, x0:x0 + mw] = mm
            drawn["minimap"] = True
    if "landings" in view:
        drawn["landings"] = len(landings_on(view, frame)) if drawn["minimap"] else 0
    return {"image": out, "drawn": drawn}


def contact_court_position(view: Dict[str, Any], event: Dict[str, Any]):
    """Where a contact happened on the court, or None.

    Only for a contact whose hitter the identity layer resolved, at that tracklet's position
    on the contact frame, and only when that frame's court passes the check. Never the
    nearest player, and never a guess for an unattributed contact."""
    if event.get("player") in (None, "UNATTRIBUTED") or event.get("track_id") is None:
        return None
    fv = view["frames"].get(event.get("frame")) or {}
    for p in fv.get("players") or []:
        if p.get("track_id") == event["track_id"] and p.get("court_xy"):
            return p["court_xy"]
    return None


def replay_frame(view: Dict[str, Any], frame: int, scale: float = 28.0) -> Dict[str, Any]:
    """The court-space replay of one frame (COURTSIDE's 2D replay idea): drawn from records
    alone, so it never needs the video.

    The shuttle is NOT placed on the court: the homography maps the ground plane, and an
    airborne shuttle's image point projected through it would be a fabricated position."""
    import cv2
    img = minimap(view, frame, scale)
    fv = view["frames"].get(frame) or {}
    note = "shuttle: image-space only" if fv.get("shuttle") else "shuttle: not detected"
    cv2.putText(img, note, (6, img.shape[0] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.38,
                (230, 230, 230), 1, cv2.LINE_AA)
    marker = False
    labels: List[str] = []
    # the MOST RECENT contact still on screen: an earlier contact's call must not be shown on
    # a later contact's frame
    for ef, event in sorted(view["events"].items(), reverse=True):
        if not 0 <= frame - ef <= CALL_FRAMES:
            continue
        t = event.get("timestamp_seconds")
        stamp = ("t=%.2fs " % t) if isinstance(t, (int, float)) else ("f%d " % ef)
        where = contact_court_position(view, event)
        if where is not None:
            cv2.circle(img, CT.to_px(where[0], where[1], scale), 11, RING_C, 2, cv2.LINE_AA)
            marker = True
        else:
            stamp += "(position unavailable) "
        cv2.putText(img, (stamp + call_text(event))[:44], (6, img.shape[0] - 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, CALL_C, 1, cv2.LINE_AA)
        sf = (view.get("side_first_attribution") or {}).get(ef)
        if sf is not None:
            line = side_first_text(sf)
            labels.append(line)
            cv2.putText(img, line[:44], (6, img.shape[0] - 40), cv2.FONT_HERSHEY_SIMPLEX, 0.34,
                        ABSTAIN_C if sf["attribution"] != "TRACK" else CALL_C, 1, cv2.LINE_AA)
        break
    out = {"image": img, "court_state": (fv.get("court") or {}).get("state"),
           "contact_marker": marker}
    if "landings" in view:
        out["landing_marker"] = bool(landings_on(view, frame))
        notes = landing_notes(view, frame)
        for i, text in enumerate(notes[:2]):
            refused = text.startswith("landing refused")
            cv2.putText(img, text[:44], (6, img.shape[0] - 56 - 16 * i),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.32, ABSTAIN_C if refused else LAND_C, 1,
                        cv2.LINE_AA)
        labels += notes
    if "landings" in view or "side_first_attribution" in view:
        out["layer_labels"] = labels
    return out


def render_video(video_path: str, records: Sequence[Dict[str, Any]], view: Dict[str, Any],
                 out_path: str, start_sec: float = 0.0, seconds: float = 0.0,
                 stride: int = 1, layers: Sequence[str] = LAYERS,
                 on_progress: Optional[Callable[[int], None]] = None) -> Dict[str, Any]:
    """
    Annotate a video the CALLER has cleared. Decodes it with the pipeline's own reader and the
    same start/length/stride, so frame numbers line up with the records.
    """
    import cv2
    from src.components.video_reader import VideoReader
    by_index = {r["frame_index"]: r for r in records if isinstance(r.get("frame_index"), int)}
    reader = VideoReader(video_path, start_sec, seconds, stride)
    totals = {"frames_written": 0, "frames_with_record": 0, "skeletons": 0,
              "trail_points": 0, "rings": 0, "minimap_frames": 0}
    writer = None
    try:
        for f in reader:
            rec = by_index.get(f.index)
            drawn = annotate(f.image, rec, view, f.index, layers)
            if writer is None:
                h, w = drawn["image"].shape[:2]
                os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
                writer = cv2.VideoWriter(out_path, cv2.VideoWriter_fourcc(*"mp4v"),
                                         reader.effective_fps, (w, h))
                if not writer.isOpened():
                    return {**totals, "ok": False, "path": None,
                            "message": "no mp4 writer in this OpenCV build"}
            writer.write(drawn["image"])
            totals["frames_written"] += 1
            totals["frames_with_record"] += rec is not None
            d = drawn["drawn"]
            totals["skeletons"] += d["skeletons"]
            totals["trail_points"] += d["trail_points"]
            totals["rings"] += d["rings"]
            totals["minimap_frames"] += int(d["minimap"])
            if "landings" in d:
                totals["landing_marker_frames"] = totals.get("landing_marker_frames", 0) + \
                    int(d["landings"] > 0)
            if on_progress:
                on_progress(totals["frames_written"])
    finally:
        reader.release()
        if writer is not None:
            writer.release()
    return {**totals, "ok": totals["frames_written"] > 0, "path": out_path,
            "message": None}
