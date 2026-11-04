"""
The trajectory and stroke overlay inside the coach dashboard: courtside_viz's drawing over this
result, so the picture and the evidence panel cannot disagree.

    view_for(result, frames, analysis)     the viewer's view model, built from this result
    consistency(evidence, view)            every place the view disagrees with the panel (none is
                                           the only acceptable answer; the page prints any others)
    annotated_frame(analysis, frames, view, frame)
                                           one decoded, annotated frame. The video is opened only
                                           when the rights records clear it
    replay(view, frame)                    the court-space picture, from records alone

THE FRAME AND THE COURT IT IS DRAWN ON
    Each frame's own court passes the project's quad check with the VIDEO's frame size (the size the
    layers decoded, from this result), so a court too small for the frame is never drawn as sound.
    Without that size the overlay is not drawn (FRAME_SIZE_UNKNOWN). A decoded frame is drawn only
    when it is the frame asked for: a record exists for it, the decoder stands on the next frame
    after reading it, and its size is the recorded size. Anything else is refused with the reason.

Owner decision 2026-11-02: embed the overlay in the dashboard. This module is the one place in
production that names that package (courtside_viz test 13 holds it to that). Only its adapter and
drawing code are used: its orchestrator, which runs models, stays out. Drawing is adapted from
COURTSIDE (jayclim/BadmintonAI @5c356f05, MIT, (c) 2026 J. Lim; courtside_viz/LICENSE_COURTSIDE.txt).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from courtside_viz import adapter as AD
from courtside_viz import render as RN
from streamlit_app.services import stroke_report_diagnostics as SRD
from streamlit_app.services import trajectory_evidence_service as TES
from streamlit_app.services import video_eligibility_service as VE

SCHEMA = "courtside_overlay_embedded/1"
LICENCE_NOTE = ("Overlay drawing adapted from COURTSIDE (jayclim/BadmintonAI, MIT, (c) 2026 J. Lim). "
                "It shows this analysis's unverified estimates.")


R_NO_SIZE = "FRAME_SIZE_UNKNOWN"
R_NO_RECORD = "NO_RECORD_FOR_THIS_FRAME"
R_POSITION = "DECODED_FRAME_IS_NOT_THE_FRAME_ASKED_FOR"
R_SIZE = "DECODED_SIZE_DIFFERS_FROM_THE_RECORDED_SIZE"


def frame_wh(result: Optional[Dict[str, Any]]) -> Optional[List[int]]:
    """The video's frame size the layers decoded for this result, or None."""
    geo = ((result or {}).get("trajectory_layers") or {}).get("frame_geometry") or {}
    wh = geo.get("frame_wh")
    if geo.get("status") != "VALID" or not isinstance(wh, (list, tuple)) or len(wh) != 2:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 for v in wh):
        return None
    return [int(wh[0]), int(wh[1])]


def view_for(result: Dict[str, Any], frames: Sequence[dict], analysis: Optional[dict]
             ) -> Dict[str, Any]:
    """The view model. Each contact's stroke is the panel's, so a served label that belongs to the
    rear partner on a doubles frame is never drawn beside somebody else's contact."""
    diagnostics = SRD.diagnose(result, list(frames), analysis)
    wh = frame_wh(result)
    view = AD.build(frames, result, diagnostics, frame_wh=tuple(wh) if wh else None)
    view["frame_wh"] = wh
    rows = {r["frame"]: r for r in TES.evidence(result).get("contacts") or []}
    for frame, event in view["events"].items():
        row = rows.get(frame)
        if row is None:
            continue
        named = row["stroke"] != TES.UNKNOWN
        event.update({"label": row["stroke"] if named else None,
                      "score": row["stroke_confidence"] if named else None,
                      "outcome": "PREDICTED" if named else "UNKNOWN",
                      "reason": row.get("stroke_reason")})
    return view


def consistency(evidence: Dict[str, Any], view: Dict[str, Any]) -> List[str]:
    """Every disagreement between the panel's rows and what the overlay would draw."""
    bad = []
    if not view.get("frame_wh"):
        bad.append(R_NO_SIZE)
    sides = view.get("side_first_attribution") or {}
    for row in evidence.get("contacts") or []:
        frame = row["frame"]
        drawn = sides.get(frame)
        if drawn is None:
            bad.append("NO_ATTRIBUTION_DRAWN:%s" % frame)
            continue
        same = (row["hitter"] == TES.UNKNOWN) == (drawn.get("attribution") != "TRACK")
        if not same:
            bad.append("HITTER_DIFFERS:%s" % frame)
        event = (view.get("events") or {}).get(frame)
        if event is not None and (event.get("label") or TES.UNKNOWN) != row["stroke"]:
            bad.append("STROKE_DIFFERS:%s" % frame)
    drawn_land = {d["contact_frame"]: d for d in view.get("landings") or []}
    for row in evidence.get("landings") or []:
        d = drawn_land.get(row["frame"])
        if d is None:
            bad.append("NO_LANDING_DRAWN:%s" % row["frame"])
        elif row["status"] == "ESTIMATED" and (d.get("court_xy") != row["court_xy_m"]
                                               or d.get("call") != row["line_call"]):
            bad.append("LANDING_DIFFERS:%s" % row["frame"])
    return bad


def annotated_frame(analysis: Optional[dict], frames: Sequence[dict], view: Dict[str, Any],
                    frame: int) -> Dict[str, Any]:
    """{"image": RGB array} for one frame, or {"image": None, "reason": ...}. Refused before the
    file is touched when the records do not clear the video."""
    answer = VE.check(analysis)
    if answer["state"] != VE.CLEARED:
        return {"image": None, "reason": "VIDEO_NOT_ELIGIBLE: %s"
                % ", ".join(answer.get("reasons") or [])}
    record = next((r for r in frames if r.get("frame_index") == frame), None)
    if record is None:
        return {"image": None, "reason": R_NO_RECORD}
    import cv2
    cap = cv2.VideoCapture(str((analysis or {}).get("video")))
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame))
        ok, image = cap.read()
        position = cap.get(cv2.CAP_PROP_POS_FRAMES)
    finally:
        cap.release()
    if not ok or image is None:
        return {"image": None, "reason": "FRAME_NOT_DECODABLE"}
    if int(round(position)) != int(frame) + 1:
        return {"image": None, "reason": R_POSITION}
    wh = view.get("frame_wh")
    if not wh or [int(image.shape[1]), int(image.shape[0])] != list(wh):
        return {"image": None, "reason": R_SIZE if wh else R_NO_SIZE}
    drawn = RN.annotate(image, record, view, frame)
    return {"image": cv2.cvtColor(drawn["image"], cv2.COLOR_BGR2RGB), "drawn": drawn["drawn"]}


def replay(view: Dict[str, Any], frame: int) -> Dict[str, Any]:
    """The court-space picture for one frame. It needs no video."""
    return RN.replay_frame(view, frame)
