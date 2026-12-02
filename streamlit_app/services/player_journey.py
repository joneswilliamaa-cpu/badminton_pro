"""
One player through the video: what was observed, when, and what was not observed at all.

WHY THIS RENDERS WITH PARTIAL DATA
    A journey page that disappears when stroke classification is unavailable takes the
    movement and court data down with it, and those exist. So each track is independent:
    a missing stroke row says stroke events are unavailable, and the court map beside it
    keeps working.

    That is the difference between a page that reports an absence and a page that becomes
    one.

NOTHING HERE IS AN EVENT THAT WAS NOT DETECTED
    Every row on the timeline comes from a record some layer actually wrote. There is no
    interpolation between events, no "the player must have moved here", and no filling of
    a gap with a plausible action. A gap is rendered as a gap.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP               # noqa: E402
from streamlit_app.services import coach_intelligence as CINT               # noqa: E402
from streamlit_app.services import canonical_rally_service as RLY           # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402

SERVICE_VERSION = "player_journey/1"

RALLY_START = "RALLY_START"
RALLY_END = "RALLY_END"
STROKE_EVENT = "STROKE_EVENT"
CONTACT_EVENT = "CONTACT_EVENT"
PLAYER_MOVEMENT = "PLAYER_MOVEMENT"
COURT_POSITION = "COURT_POSITION"

EVENT_TYPES = (PLAYER_MOVEMENT, COURT_POSITION, CONTACT_EVENT, RALLY_START, RALLY_END,
               STROKE_EVENT)

EVENT_ICON = {RALLY_START: "▶", RALLY_END: "■", STROKE_EVENT: "🏸",
              CONTACT_EVENT: "◉", PLAYER_MOVEMENT: "🏃", COURT_POSITION: "📍"}

NO_INVENTED_EVENTS = (
    "Every row comes from a record a pipeline layer wrote. Nothing is interpolated "
    "between events, and a gap is shown as a gap rather than filled with a plausible "
    "action.")


def timeline(records: Optional[Sequence[dict]] = None,
             track_id: Optional[str] = None,
             label: str = "",
             bundle: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """
    Every recorded event in time order, from the layers that produced them.

    Rally boundaries are match-wide rather than per player: this pipeline segments a
    rally from court and activity evidence, not from one player's actions, so they are
    shown as context the player was present for rather than as their own events.
    """
    rows: List[Dict[str, Any]] = []

    for rally in RLY.segments(records):
        if rally.get("start_seconds") is not None:
            rows.append({"at": rally["start_seconds"], "kind": RALLY_START,
                         "icon": EVENT_ICON[RALLY_START],
                         "text": f"Rally {rally['number']} started",
                         "status": rally["status"], "player_specific": False})
        if rally.get("end_seconds") is not None:
            rows.append({"at": rally["end_seconds"], "kind": RALLY_END,
                         "icon": EVENT_ICON[RALLY_END],
                         "text": f"Rally {rally['number']} ended "
                                 f"({rally['duration_display']})",
                         "status": rally["status"], "player_specific": False})

    for event in STK.events(records):
        if track_id and event["track_id"] and event["track_id"] != track_id:
            continue
        rows.append({"at": event["timestamp_seconds"], "kind": STROKE_EVENT,
                     "icon": EVENT_ICON[STROKE_EVENT],
                     "text": f"{event['stroke']}",
                     "status": event["status"], "glyph": event["glyph"],
                     "player_specific": bool(event["track_id"])})

    for event in STK.contact_frames(records)["events"]:
        rows.append({"at": event["timestamp_seconds"], "kind": CONTACT_EVENT,
                     "icon": EVENT_ICON[CONTACT_EVENT],
                     "text": "Contact event",
                     "status": event["status"], "glyph": event["glyph"],
                     "player_specific": False})

    rows.extend(_position_events(records, track_id, bundle))

    return sorted(rows, key=lambda r: (r["at"] is None, r["at"] or 0))


def _position_events(records: Optional[Sequence[dict]] = None,
                     track_id: Optional[str] = None,
                     bundle: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """
    This player's own measured positions, and the court region they support.

    TWO EVENTS FROM ONE SAMPLE SET, DELIBERATELY SEPARATE
        A movement observation says the player was tracked at a moment. A court-position
        observation says which region a rally's worth of samples supported. They come
        from the same points and are different claims, so they are different rows: the
        first is per-sample and certain, the second is per-window and conditional.

    NOTHING IS INVENTED
        A movement row exists only where a sample exists — no interpolation between them,
        no row for a moment the player was untracked. A court row exists only where
        `visual_descriptor` NAMES a region; when the samples support none, there is no
        row, because "moved around without settling" is not a position.
    """
    from streamlit_app.services import canonical_rally_service as RLY
    from streamlit_app.services import visual_descriptor as VD

    if not track_id:
        return []
    points = (VD.points_by_track(list(records or []),
                                 [bundle] if bundle else []) or {}).get(track_id) or []
    if not points:
        return []

    out: List[Dict[str, Any]] = []
    for point in points:
        if point.get("timestamp") is None:
            continue
        out.append({"at": point["timestamp"], "kind": PLAYER_MOVEMENT,
                    "icon": EVENT_ICON[PLAYER_MOVEMENT],
                    "text": "Movement observed",
                    "status": "MEASURED", "glyph": "🟢", "player_specific": True})

    # The region is named per rally window, by the descriptor service. A per-sample
    # region would need a boundary this layer must not own.
    for rally in RLY.segments(records):
        start, end = rally.get("start_seconds"), rally.get("end_seconds")
        if start is None or end is None:
            continue
        inside = [p for p in points
                  if p.get("timestamp") is not None and start <= p["timestamp"] <= end]
        if not inside:
            continue
        region = CINT.court_region(VD.describe_position(inside))
        if not region["named"]:
            continue
        # `named` can be true while BOTH depth and side are None - the region was
        # named by some other component of the descriptor. `area` was then None and
        # `.replace` raised AttributeError on a page the reader could not leave. An
        # unnamed area is skipped rather than printed as "None position observed".
        area = region["depth"] or region["side"]
        if not area:
            continue
        out.append({"at": start, "kind": COURT_POSITION,
                    "icon": EVENT_ICON[COURT_POSITION],
                    "text": f"{area.replace('-', ' ').title()} position observed",
                    "status": "MEASURED", "glyph": "🟢", "player_specific": True})
    return out


def build(records: Optional[Sequence[dict]] = None,
          track_id: Optional[str] = None,
          label: str = "",
          bundle: Optional[Dict[str, Any]] = None,
          position: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Every track of the journey, each reporting its own availability.

    The four tracks are independent by design. On the current footage movement and court
    position are present while stroke naming is not, and a page that gated all four on
    the weakest would show nothing.
    """
    strokes = STK.for_player(records, track_id, label)
    rallies = RLY.participation(records, track_id)
    insights = CINT.player_insights(bundle, label, position)

    return {
        "service_version": SERVICE_VERSION,
        "player": label,
        "track_id": track_id,
        "tracks": [
            {"key": "movement", "icon": "🏃", "title": "Movement",
             "available": any(c["value_bearing"] for c in insights["movement"]),
             "lines": [insights["summary"][0]],
             "cards": insights["movement"],
             "unavailable_message": "Movement measurements are not available for this "
                                    "player."},
            {"key": "rally", "icon": "🔄", "title": "Rally participation",
             "available": bool(rallies["count"]),
             "lines": [_rally_line(rallies, label)],
             "cards": [],
             "unavailable_message": "Rally participation is not available for this "
                                    "player."},
            {"key": "stroke", "icon": "🏸", "title": "Stroke events",
             "available": strokes["available"],
             "lines": [strokes["message"] or
                       f"{strokes['count']} stroke event(s) attributed to {label}."],
             "cards": [],
             "unavailable_message": "Not available for this analysis."},
            {"key": "court", "icon": "📍", "title": "Court position",
             "available": bool((position or {}).get("samples")),
             "lines": [insights["court"]["explanation"]],
             "cards": [],
             "unavailable_message": "Measured court positions are not available for "
                                    "this player."},
        ],
        "timeline": timeline(records, track_id, label, bundle),
        "strokes": strokes,
        "rallies": rallies,
        "capability": CAP.panel(records),
        "no_invented_events": NO_INVENTED_EVENTS,
    }


def _rally_line(rallies: Dict[str, Any], label: str) -> str:
    if not rallies.get("total"):
        return "Rally detection did not produce a rally for this analysis."
    count = rallies.get("count") or 0
    return (f"{label} was tracked during {count} of {rallies['total']} detected "
            f"rall{'y' if rallies['total'] == 1 else 'ies'}. {rallies['means']}")
