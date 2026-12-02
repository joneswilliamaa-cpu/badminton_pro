"""
The match, told in deterministic sentences, including the ones about what is missing.

WHY A STORY IS THE MOST DANGEROUS SURFACE HERE
    Narrative invites causation. "Aarav dominated" is the natural way to write a summary
    and it is unsupported by anything this pipeline measures; the sentence would read as
    the most useful line on the page and be the only false one.

    So there is no free text. Every sentence is a template filled with a measured count,
    and the templates contain no verb that attributes an outcome to a player.

WHAT WAS NOT MEASURED IS PART OF THE STORY
    A summary that lists what was found and stops implies the rest was absent from the
    match rather than from the analysis. The closing section names what this pipeline does
    not observe at all, so the reader can tell a quiet match from a quiet detector.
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
from streamlit_app.services import rally_service as RLY                     # noqa: E402
from streamlit_app.services import canonical_rally_service as CRS  # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402

SERVICE_VERSION = "match_story/1"

# Never written, in any template. Kept as data so a test can assert their absence from
# rendered output rather than trusting that no template acquired one.
FORBIDDEN_NARRATIVE = ("dominated", "controlled", "outplayed", "better", "stronger",
                       "weaker", "excellent", "poor", "impressive", "struggled",
                       "took charge", "was in control", "superior")

NOT_MEASURED = (
    "Score, points, serves, faults, rally winners and match outcome are not observed by "
    "this pipeline.",
    "Stroke names such as smash, drop and clear are declared in the taxonomy but are "
    "inactive in this build, so no stroke is named.",
    "Nothing in this analysis has been validated against independent ground truth.",
)


def _sentence(count: Optional[int], one: str, many: str, none: str) -> str:
    """A count phrased correctly, with absence phrased as absence rather than as zero."""
    if count is None:
        return none
    return one.format(n=count) if count == 1 else many.format(n=count)


def rally_story(records: Optional[Sequence[dict]] = None) -> List[str]:
    summary = CRS.summary(records)
    if not summary["available"]:
        return ["Rally detection did not produce a rally for this analysis."]
    lines = [_sentence(summary["total"],
                       "The analysis detected {n} rally event.",
                       "The analysis detected {n} rally events.",
                       "Rally events were not detected.")]
    lines.append(_sentence(summary["measured_durations"],
                           "{n} rally had a measurable duration.",
                           "{n} rallies had measurable durations.",
                           "No rally duration could be measured."))
    if summary["longest_display"]:
        lines.append(f"The longest measured rally lasted "
                     f"{summary['longest_display']}.")
    lines.append(summary["average_note"])
    if summary["exclusion_note"]:
        lines.append(summary["exclusion_note"])
    return lines


def stroke_story(records: Optional[Sequence[dict]] = None) -> List[str]:
    summary = STK.summary(records)
    if not summary["available"]:
        return [summary["message"], STK.NOT_VALIDATED]
    lines = [_sentence(summary["total"],
                       "The analysis produced {n} stroke event.",
                       "The analysis produced {n} stroke events.",
                       "Stroke events were not produced.")]
    if summary["inferred"]:
        lines.append(f"{summary['inferred']} of them are inferred rather than measured.")
    if summary["ambiguous"]:
        lines.append(f"{summary['ambiguous']} could not be resolved and are recorded as "
                     f"ambiguous.")
    if summary["not_classifiable"]:
        lines.append(f"{summary['not_classifiable']} could not be classified because the "
                     f"required measurements were unavailable.")
    lines.append("No stroke was given a badminton stroke name: every stroke name is "
                 "inactive in this build.")
    lines.append(STK.NOT_VALIDATED)
    return lines


def movement_story(bundles: Optional[Sequence[Dict[str, Any]]] = None,
                   names: Optional[Dict[str, str]] = None) -> List[str]:
    """
    Movement, in the ranking engine's own sanctioned wording.

    Delegated rather than composed: that phrasing is the one allowed to say who recorded
    the most of something without saying who is better, and it carries its own exclusions
    and caveat.
    """
    if not bundles:
        return ["Movement measurements are not available for this analysis."]
    return CINT.highest(list(bundles), "movement_distance", names)["sentences"]


def court_story(positions: Optional[Dict[str, Any]] = None,
                names: Optional[Dict[str, str]] = None) -> List[str]:
    lines = []
    for track, position in (positions or {}).items():
        label = (names or {}).get(track) or track
        lines.append(CINT.court_position_sentence(position, label))
    return lines or ["Measured court positions are not available for this analysis."]


def not_measured() -> List[str]:
    return list(NOT_MEASURED)


# ==================================================== the chronological story
#
# Event types. Each names a record some layer wrote; there is no type for something the
# story would like to say but nothing measured.
TRACKING_STARTED = "TRACKING_STARTED"
TRACKING_ENDED = "TRACKING_ENDED"
RALLY_STARTED = "RALLY_STARTED"
RALLY_ENDED = "RALLY_ENDED"
LONGEST_RALLY = "LONGEST_RALLY"
CONTACT_CANDIDATE = "CONTACT_CANDIDATE"
PLAYER_MOVEMENT = "PLAYER_MOVEMENT"

EVENT_TYPES = (TRACKING_STARTED, TRACKING_ENDED, RALLY_STARTED, RALLY_ENDED,
               LONGEST_RALLY, CONTACT_CANDIDATE, PLAYER_MOVEMENT)

EVERY_SENTENCE_HAS_A_SOURCE = (
    "Every sentence below is generated from one record a pipeline layer wrote, and "
    "carries that layer's name and status. There is no sentence describing something "
    "nothing measured.")


def _event(timestamp, event_type, sentence, component, status, evidence_ids=None):
    """One story event, keeping the provenance of the record it came from."""
    return {
        "timestamp": timestamp,
        "event_type": event_type,
        "sentence": sentence,
        "evidence_ids": list(evidence_ids or []),
        "status": status,
        "component": component,
    }


def _clock(seconds: Optional[float]) -> str:
    if seconds is None:
        return "--:--"
    return f"{int(seconds) // 60:02d}:{seconds % 60:04.1f}"


def _movement_events(frames: Sequence[dict],
                     names: Optional[Dict[str, str]] = None,
                     bundles: Optional[Sequence[Dict[str, Any]]] = None
                     ) -> List[Dict[str, Any]]:
    """
    Where each player's tracked positions were, WITHIN each detected rally's window.

    The window comes from the rally, not from a number chosen here — a sliding window
    would need a length, and the length would be an invented parameter shaping which
    movements appear.

    The region comes from `visual_descriptor.describe`, which owns the centre band, the
    dominance fraction and the minimum sample count. Classifying a position here would be
    a second boundary, and a boundary is exactly the thing a coach would act on.

    A window whose samples do not support a named region produces NO event. Silence is
    the honest output when the player moved across the court without settling.
    """
    # The rally OWNER is the canonical rally service: the windows are the ones every page
    # shows. It returns the shape the pipeline-layer reader returned.
    from streamlit_app.services import canonical_rally_service as RLY
    from streamlit_app.services import visual_descriptor as VD

    by_track = VD.points_by_track(frames, list(bundles or []))
    out: List[Dict[str, Any]] = []

    for rally in RLY.segments(frames):
        # Court points are timestamped, not frame-indexed, so the window is in seconds.
        # Mixing the two units is how a rally silently collects the wrong samples.
        start, end = rally.get("start_seconds"), rally.get("end_seconds")
        if start is None or end is None:
            continue
        for track, points in (by_track or {}).items():
            inside = [p for p in points
                      if p.get("timestamp") is not None
                      and start <= p["timestamp"] <= end]
            if not inside:
                continue
            described = VD.describe_position(inside)
            region = CINT.court_region(described)
            if not region["named"]:
                continue
            area = region["depth"] or region["side"]
            label = (names or {}).get(track) or track
            out.append(_event(
                rally.get("start_seconds"), PLAYER_MOVEMENT,
                f"{label}'s tracked positions during rally {rally['number']} were "
                f"mostly in the {area} area.",
                "player_performance", described.get("samples") and "MEASURED"
                or "MISSING",
                [rally.get("rally_id")]))
    return out


def events(records: Optional[Sequence[dict]] = None,
           names: Optional[Dict[str, str]] = None,
           bundles: Optional[Sequence[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """
    The match as a chronological event list.

    Built on `match_analytics_service.event_timeline`, which already orders every
    pipeline event and carries its provenance. Re-deriving that ordering here would be a
    second opinion about when things happened.

    Tracking start and end come from the frame timestamps rather than from a clock: the
    first and last frame ARE the observation window, and inventing a match start before
    the first observation would put a sentence before its evidence.
    """
    from streamlit_app.services import match_analytics_service as MAS

    frames = list(records or [])
    if not frames:
        return []

    stamps = [f.get("timestamp_seconds") for f in frames
              if f.get("timestamp_seconds") is not None]
    out: List[Dict[str, Any]] = []
    if stamps:
        out.append(_event(min(stamps), TRACKING_STARTED,
                          "Player tracking started.", "pipeline_service", "MEASURED"))

    timeline = MAS.event_timeline(frames)
    for entry in timeline.get("events") or []:
        kind = entry.get("kind")
        stamp = entry.get("timestamp")
        component = (entry.get("provenance") or {}).get("component") or ""
        ids = [entry["event_id"]] if entry.get("event_id") else []
        if kind == "RALLY_START":
            out.append(_event(stamp, RALLY_STARTED, "A rally was detected.",
                              component, entry.get("evidence_status"), ids))
        elif kind == "RALLY_END":
            out.append(_event(stamp, RALLY_ENDED, "The rally ended.",
                              component, entry.get("evidence_status"), ids))
        elif kind == "CONTACT_CANDIDATE":
            # Only the CANDIDATE layer produces a story line. 
            # groups the same physical moments into events, so emitting both would show
            # six lines for three detections and read as six contacts.
            out.append(_event(stamp, CONTACT_CANDIDATE,
                              "A contact candidate was detected.",
                              component, entry.get("evidence_status"), ids))

    out.extend(_movement_events(frames, names, bundles))

    if stamps:
        out.append(_event(max(stamps), TRACKING_ENDED,
                          "Tracking ended.", "pipeline_service", "MEASURED"))

    numbered = 0
    for entry in out:
        if entry["event_type"] == RALLY_STARTED:
            numbered += 1
            entry["sentence"] = f"Rally {numbered} was detected."

    # The longest measured rally is placed at the moment it ENDED, which is when the
    # measurement became available. Placing it at the start would put a duration on the
    # timeline before the evidence for it existed.
    from streamlit_app.services import rally_service as RLY
    from streamlit_app.services import canonical_rally_service as CRS  # noqa: E402

    summary = CRS.summary(frames)
    if summary["available"] and summary["longest"]:
        longest = summary["longest"]
        if longest.get("end_seconds") is not None:
            out.append(_event(
                longest["end_seconds"], LONGEST_RALLY,
                f"The longest measured rally reached {longest['duration_display']}.",
                "rally_segmentation", longest["status"],
                [longest.get("rally_id")]))

    return sorted(out, key=lambda e: (e["timestamp"] is None, e["timestamp"] or 0))


def chronology(records: Optional[Sequence[dict]] = None,
               names: Optional[Dict[str, str]] = None,
               bundles: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The chronological story, with the clock string each line is shown against."""
    found = events(records, names, bundles)
    return {
        "service_version": SERVICE_VERSION,
        "events": [dict(entry, clock=_clock(entry["timestamp"])) for entry in found],
        "count": len(found),
        "available": bool(found),
        "event_types": EVENT_TYPES,
        "message": ("No pipeline layer produced a timestamped event for this analysis."
                    if not found else ""),
        "every_sentence_has_a_source": EVERY_SENTENCE_HAS_A_SOURCE,
    }


def build(analysis: Optional[Dict[str, Any]] = None,
          records: Optional[Sequence[dict]] = None,
          bundles: Optional[Sequence[Dict[str, Any]]] = None,
          names: Optional[Dict[str, str]] = None,
          positions: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The whole story, section by section, every line from a template."""
    overview = CINT.match_overview(analysis, bundles or [], records)
    return {
        "service_version": SERVICE_VERSION,
        "chronology": chronology(records, names, bundles),
        "sections": [
            {"key": "overview", "icon": "🏸", "title": "Match overview",
             "lines": [overview["sentence"], overview["not_measured"]]},
            {"key": "rally", "icon": "🔄", "title": "Rally story",
             "lines": rally_story(records)},
            {"key": "stroke", "icon": "🏸", "title": "Stroke story",
             "lines": stroke_story(records)},
            {"key": "movement", "icon": "🏃", "title": "Movement story",
             "lines": movement_story(bundles, names)},
            {"key": "court", "icon": "📍", "title": "Court position story",
             "lines": court_story(positions, names)},
            {"key": "absent", "icon": "⚠️", "title": "What was not measured",
             "lines": not_measured()},
        ],
        "capability": CAP.panel(records),
        "describes_not_judges": CINT.DESCRIBES_NOT_JUDGES,
    }


def headline(records: Optional[Sequence[dict]] = None) -> str:
    """One line for the Overview card. Counts only."""
    rally = CRS.summary(records)
    stroke = STK.summary(records)
    rallies = rally["total"] if rally["available"] else None
    strokes = stroke["total"] if stroke["available"] else None
    if rallies is None and strokes is None:
        return ("Rally and stroke detection did not produce events for this analysis.")
    parts = []
    if rallies is not None:
        parts.append(f"{rallies} rally event{'' if rallies == 1 else 's'}")
    if strokes is not None:
        parts.append(f"{strokes} stroke event{'' if strokes == 1 else 's'}")
    return "The analysis detected " + " and ".join(parts) + "."
