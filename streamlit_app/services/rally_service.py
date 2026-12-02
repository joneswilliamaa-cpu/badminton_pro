"""
Rally events for the dashboard, read from the segmentation layer that produced them.

WHAT THIS MODULE IS
    A reader. `src/components/rally_segmentation.py` decides where a rally starts and
    ends; `analytics_service.rallies` turns its per-frame lifecycle into segments. This
    module counts them, orders them, and shapes them for a screen. It segments nothing.

WHY "LONGEST MEASURED RALLY" AND NOT "LONGEST RALLY"
    A rally whose end was never observed has no duration. Calling the longest of the
    measurable ones "the longest rally" quietly promotes a claim about a subset into a
    claim about the match — and the rally that ran off the end of the clip is exactly the
    one most likely to have been the longest.

    So the heading names the subset, and the count of what was excluded travels with it.

WHY THERE IS NO WINNER
    Nothing in this pipeline observes a point outcome. A winner could be guessed from who
    moved last, who hit last, or who stopped moving, and every one of those guesses would
    be a confident sentence about the single field a coach would most want to trust,
    derived from signals that do not carry it. The card reports NOT MEASURED and says so.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP               # noqa: E402
from streamlit_app.services import analytics_service as AS                  # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402

SERVICE_VERSION = "rally_service/1"

# Winner states. Only the last one is reachable in this build.
WINNER_MEASURED = "WINNER_MEASURED"
WINNER_INFERRED = "WINNER_INFERRED"
WINNER_AMBIGUOUS = "WINNER_AMBIGUOUS"
WINNER_UNAVAILABLE = "WINNER_UNAVAILABLE"

WINNER_STATES = (WINNER_MEASURED, WINNER_INFERRED, WINNER_AMBIGUOUS,
                 WINNER_UNAVAILABLE)

MEASURED = "MEASURED"
MISSING_DURATION = "MISSING_DURATION"

NEVER_INFERRED_FROM = (
    "A rally winner is never derived from the last player to move, the last player to "
    "hit, a player who stopped moving, or court position. None of those observes a point.")

SUBSET_RULE = (
    "A rally whose end was not observed has no duration. Naming the longest of the "
    "measurable rallies 'the longest rally' would promote a claim about a subset into a "
    "claim about the match.")

# Why no mean is shown, stated where the absence is.
#
# The dashboard layer may read, filter, sort and format. An average is a NEW number
# derived from existing ones, and no analytics layer in this repository publishes a mean
# rally duration - `match_analytics_service.rally_durations` publishes the durations
# themselves and nothing else. Computing a mean here would put a measurement on screen
# that no measurement layer stands behind, over two rallies.
AVERAGE_NOT_PUBLISHED = (
    "No analytics layer publishes an average rally duration, so none is shown. The "
    "measured durations are listed individually instead.")


def _duration(segment: Dict[str, Any]) -> Optional[float]:
    value = segment.get("duration_seconds")
    return float(value) if isinstance(value, (int, float)) else None


def segments(records: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """
    Every detected rally, each carrying whether its duration is measured.

    An unmeasurable rally is kept in the list. Dropping it would make the timeline look
    complete while hiding the rallies the segmentation could not close.
    """
    out = []
    for index, segment in enumerate(AS.rallies(list(records or [])), 1):
        duration = _duration(segment)
        out.append({
            "number": index,
            "rally_id": segment.get("rally_id"),
            "status": segment.get("status"),
            "start_frame": segment.get("start_frame"),
            "start_seconds": segment.get("start_seconds"),
            "end_frame": segment.get("end_frame"),
            "end_seconds": segment.get("end_seconds"),
            "observation_frames": segment.get("observation_frames"),
            "duration_seconds": duration,
            "duration_status": MEASURED if duration is not None else MISSING_DURATION,
            "duration_display": (DS.format_number(duration, "seconds")
                                 if duration is not None else "Duration not measured"),
        })
    return out


def summary(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Counts and the measured-duration statistics, or None where there is nothing to count.

    The average is computed only over rallies that HAVE a duration, and the number left
    out is reported beside it. An average over a subset presented as an average over the
    match is the same error as the longest-rally one, spread across every rally.
    """
    capability = CAP.rally_capability(records)
    found = segments(records)
    if not capability["countable"] or not found:
        return {
            "service_version": SERVICE_VERSION,
            "available": False,
            "capability": capability,
            "total": None, "measured_durations": None,
            "longest": None, "average": None, "excluded": None,
            "rallies": [],
            "message": ("Rally detection did not produce any rally for the current "
                        "analysis."),
        }

    measured = [s for s in found if s["duration_seconds"] is not None]
    excluded = len(found) - len(measured)
    # `max` SELECTS an existing measurement; it produces no new number. An average would
    # produce one, and no analytics layer publishes a mean rally duration — so this layer
    # does not compute one. See AVERAGE_NOT_PUBLISHED.
    longest = max(measured, key=lambda s: s["duration_seconds"]) if measured else None

    return {
        "service_version": SERVICE_VERSION,
        "available": True,
        "capability": capability,
        "total": len(found),
        "measured_durations": len(measured),
        "excluded": excluded,
        "longest": longest,
        "longest_display": (longest["duration_display"] if longest else None),
        "average_seconds": None,
        "average_display": None,
        "average_note": AVERAGE_NOT_PUBLISHED,
        "rallies": found,
        "subset_rule": SUBSET_RULE,
        "exclusion_note": (
            f"{excluded} rall{'y was' if excluded == 1 else 'ies were'} excluded because "
            f"the duration could not be measured." if excluded else ""),
        "message": "",
    }


def rally_details(records: Optional[Sequence[dict]] = None,
                  number: Optional[int] = None) -> Dict[str, Any]:
    """
    One rally, with the contact events that fall inside ITS OWN window.

    The window is the rally's measured start and end frames. An event outside it is not
    counted for this rally, and a rally with no measured end has no window to count
    within — reported as such rather than silently taking everything after the start,
    which would attribute the rest of the video to whichever rally was open last.

    Stroke classification status travels with each rally so a reader can see that the
    contacts were detected and the strokes were not named, on the same card.
    """
    from streamlit_app.services import analysis_capability as CAP
    from streamlit_app.services import stroke_service as STK

    found = segments(records)
    chosen = next((r for r in found if r["number"] == number), None) if number else None
    if chosen is None:
        return {"service_version": SERVICE_VERSION, "available": False, "rally": None,
                "contacts": [], "contact_count": None,
                "message": "That rally is not present in this analysis."}

    start, end = chosen.get("start_frame"), chosen.get("end_frame")
    bounded = start is not None and end is not None

    contacts = []
    if bounded:
        for event in STK.contact_frames(records)["events"]:
            frame = event.get("frame_index")
            if frame is not None and start <= frame <= end:
                contacts.append(event)

    stroke = CAP.stroke_capability(records)
    return {
        "service_version": SERVICE_VERSION,
        "available": True,
        "rally": chosen,
        "bounded": bounded,
        "contacts": contacts,
        # None, not 0, when the rally has no window: an uncounted rally is not an empty
        # one, and the two must not render alike.
        "contact_count": len(contacts) if bounded else None,
        "window_note": ("" if bounded else
                        "This rally has no measured end, so contact events cannot be "
                        "attributed to it."),
        "stroke_status": ("Not currently available"
                          if not stroke["named_strokes_available"] else "Available"),
        "stroke_reason": stroke["why_no_named_strokes"],
        "never_named": ("A contact candidate is never called a smash, drop, clear or "
                        "drive. No stroke name is active in this build."),
        "message": "",
    }


def winner(records: Optional[Sequence[dict]] = None,
           rally_id: Optional[str] = None) -> Dict[str, Any]:
    """
    The rally winner, which this pipeline does not observe.

    Returned as a first-class card rather than omitted, because a missing winner section
    reads as an oversight while a stated one reads as a boundary.
    """
    capability = CAP.winner_capability(records)
    return {
        "service_version": SERVICE_VERSION,
        "rally_id": rally_id,
        "state": WINNER_UNAVAILABLE,
        "glyph": "⚪",
        "winner": None,
        "capability": capability,
        "message": ("The current analysis does not measure point outcomes or rally "
                    "winners."),
        "never_inferred_from": NEVER_INFERRED_FROM,
    }


def participation(records: Optional[Sequence[dict]] = None,
                  track_id: Optional[str] = None,
                  found: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    Which rallies a player was tracked during.

    Presence during a rally is a tracking fact and is reported as one. It is not
    participation in a point, and it says nothing about who was rallying with whom.
    """
    # `found` lets the canonical rally service supply ITS rally windows, so presence is
    # counted against the same rallies every page shows. Without it: the pipeline layer.
    found = segments(records) if found is None else found
    frames = list(records or [])
    seen: List[int] = []
    from streamlit_app.services import player_identity_service as PIDS
    persistent = None
    if track_id is not None:
        persistent = (str(track_id) if PIDS.is_player_key(str(track_id))
                      else PIDS.player_key_of(str(track_id)))
    for rally in found:
        start = rally.get("start_frame")
        end = rally.get("end_frame")
        if start is None:
            continue

        def inside(frame, first=start, last=end):
            """Frames within this rally. An unbounded rally runs to the last frame."""
            index = frame.get("frame_index")
            if index is None or index < first:
                return False
            return last is None or index <= last

        window = [f for f in frames if inside(f)]
        if persistent is not None:
            # a persistent player ("P5") is matched ONLY on the resolved player_id the frame
            # loader attached - never on a raw tracker id, which is a different number space
            hit = any((p or {}).get("player_id") == persistent
                      for f in window for p in (f.get("players") or []))
        else:
            hit = any(str((p or {}).get("local_track_id") or
                          (p or {}).get("track_id")) == str(track_id).replace("track_", "")
                      or str((p or {}).get("track_id")) == str(track_id)
                      for f in window for p in (f.get("players") or []))
        if hit:
            seen.append(rally["number"])
    return {
        "service_version": SERVICE_VERSION,
        "track_id": track_id,
        "rallies_present": seen,
        "count": len(seen) if found else None,
        "total": len(found) if found else None,
        "means": ("The player was tracked during these rallies. That is a tracking "
                  "observation, not a record of who won or who was rallying whom."),
    }
