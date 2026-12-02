"""
The Performance workspace's numbers: match summary, players, strokes, rallies, timeline.

WHAT THIS IS
    A cross-component SUMMARY. Contact & Stroke owns event-level inspection, Rallies owns
    rally detail, Players owns the per-player deep dive. This service produces the
    comparison and the totals that sit above all three, and nothing that duplicates them.

NO MODEL RUNS HERE
    It reshapes the analysis the contact/stroke service already produced. No checkpoint
    is loaded and no threshold is re-decided.

THE THREE RULES IT ENFORCES

    ABSENCE IS NOT ZERO. A section whose data does not exist reports `available: False`
    with a reason. "Stroke data unavailable" and "0 strokes" are different statements and
    the page must never substitute one for the other.

    IDENTITY IS NOT CLAIMED. The pipeline resolves a court side or a local track id.
    Neither identifies a person, so whatever label the caller supplies is passed through
    unchanged and `identity_basis` records what it actually is.

    A DERIVED READING IS LABELLED. Counting smashes is a measurement. Calling somebody
    aggressive is an interpretation. Anything in `insights` that is not a direct count
    carries `kind: "DERIVED_OBSERVATION"`.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional, Sequence

SERVICE_VERSION = "performance_summary_service/1"

UNKNOWN_DISPLAY = "Unknown"

# Provenance vocabulary. Every figure the page shows carries one of these.
DETECTED = "DETECTED"
PREDICTED = "PREDICTED"
DERIVED = "DERIVED"
GROUND_TRUTH = "GROUND_TRUTH"
PROVENANCE = (DETECTED, PREDICTED, DERIVED, GROUND_TRUTH)


def _num(value) -> Optional[float]:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return None if result != result else result


def _events(result: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return list((result or {}).get("events") or [])


def _rallies(result: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # The canonical result nests them: `result["rally"]["rallies"]`. Reading a
    # top-level "rallies" key found nothing and the page reported "No rally was
    # segmented" while Contact & Stroke showed four - a page silently disagreeing with
    # the analysis behind it, which is the exact failure this service exists to avoid.
    # The flat forms are still accepted so a caller passing a plain list still works.
    result = result or {}
    block = result.get("rally")
    if isinstance(block, dict):
        return list(block.get("rallies") or [])
    rallies = result.get("rallies") or []
    if isinstance(rallies, dict):
        rallies = rallies.get("rallies") or []
    return list(rallies)


def _named(event: Dict[str, Any]) -> Optional[str]:
    name = event.get("stroke")
    if not name or name == UNKNOWN_DISPLAY:
        return None
    return name


def _unavailable(reason: str) -> Dict[str, Any]:
    """A section that has no data, saying so rather than reporting zeros."""
    return {"available": False, "reason": reason, "service_version": SERVICE_VERSION}


# ------------------------------------------------------------------ 1. summary
def match_summary(result: Optional[Dict[str, Any]],
                  analysis: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Totals for this video. Never the model's validation figures."""
    events = _events(result)
    rallies = _rallies(result)
    if not events and not rallies:
        return _unavailable("No contact, stroke or rally event was produced for this "
                            "analysis.")
    analysis = analysis or {}
    video = (result or {}).get("video") or {}
    seconds = [_num(e.get("timestamp_seconds")) for e in events]
    seconds = [s for s in seconds if s is not None]
    named = [e for e in events if _named(e)]
    # the canonical player count (four doubles / two singles slots) when the analysis has
    # them; distinct attributed hitters - court halves in doubles - stay under their own name
    from streamlit_app.services import doubles_slot_service as DSS
    hitters = len({e.get("player_id") for e in events if e.get("player_id")}) or None
    counts = DSS.player_counts(analysis) if analysis else {}
    canonical = counts.get("players") if counts.get("source") == "CANONICAL_SLOTS" else None
    return {
        "available": True,
        "video_duration_seconds": _num(video.get("duration_seconds")),
        "analysed_seconds": _num(video.get("analysed_seconds"))
        or _num(analysis.get("wall_seconds")),
        "frames_analysed": video.get("frames") or analysis.get("frames"),
        "players_detected": canonical if canonical is not None else hitters,
        "players_with_attributed_contacts": hitters,
        "contacts": len(events),
        "strokes_named": len(named),
        "strokes_unknown": len(events) - len(named),
        "rallies": len(rallies),
        "event_span_seconds": (round(max(seconds) - min(seconds), 2)
                               if len(seconds) > 1 else None),
        "first_event_seconds": min(seconds) if seconds else None,
        "last_event_seconds": max(seconds) if seconds else None,
        "provenance": DETECTED,
        "these_are_this_videos_counts": True,
        "service_version": SERVICE_VERSION,
    }


# ------------------------------------------------------------------ 2. players
def player_performance(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Per-player contacts, strokes, rallies and stroke mix.

    Only categories that actually occur are listed: printing every class the model can
    emit with a zero beside it would read as "this player never smashed" when the truth
    may be that nothing in this clip was classified at all.
    """
    events = _events(result)
    if not events:
        return _unavailable("No contact event was produced, so there is nothing to "
                            "attribute to a player.")
    rallies = _rallies(result)

    by_player: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
    for event in events:
        by_player[event.get("player_id") or "Unattributed"].append(event)

    rally_players: Dict[str, set] = collections.defaultdict(set)
    for rally in rallies:
        for step in (rally.get("sequence") or []):
            who = step.get("player_id") or "Unattributed"
            rally_players[who].add(rally.get("rally_ref"))

    rows = []
    for who in sorted(by_player):
        mine = by_player[who]
        counted = collections.Counter(_named(e) for e in mine if _named(e))
        confidences = [_num(e.get("stroke_confidence")) for e in mine if _named(e)]
        confidences = [c for c in confidences if c is not None]
        rows.append({
            "player": who,
            "contacts": len(mine),
            "strokes_named": sum(counted.values()),
            "strokes_unknown": len(mine) - sum(counted.values()),
            "rallies": len(rally_players.get(who, ())),
            "stroke_distribution": dict(counted.most_common()),
            "mean_stroke_confidence": (round(sum(confidences) / len(confidences), 3)
                                       if confidences else None),
            "identity_basis": ("court side or local track id, as the pipeline resolved "
                               "it; not a person"),
            "provenance": DETECTED,
        })
    return {"available": True, "players": rows, "service_version": SERVICE_VERSION}


# ------------------------------------------------------------------ 3. strokes
def stroke_summary(result: Optional[Dict[str, Any]],
                   players: Optional[Sequence[str]] = None,
                   rallies: Optional[Sequence[str]] = None,
                   strokes: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    Stroke distribution with per-player comparison, under display filters.

    The filters hide rows; they change no model threshold and no stored result.
    """
    events = _events(result)
    if not events:
        return _unavailable("No contact event was produced, so no stroke could be "
                            "classified.")
    shown = list(events)
    if players:
        wanted = set(players)
        shown = [e for e in shown if (e.get("player_id") or "Unattributed") in wanted]
    if rallies:
        wanted = set(rallies)
        shown = [e for e in shown if e.get("rally_id") in wanted]
    if strokes:
        wanted = set(strokes)
        shown = [e for e in shown if (_named(e) or UNKNOWN_DISPLAY) in wanted]

    named = [e for e in shown if _named(e)]
    if not named:
        return {
            "available": False,
            "reason": ("No stroke in the current selection was classified. The contacts "
                       "are still counted above."),
            "contacts_in_selection": len(shown),
            "service_version": SERVICE_VERSION,
        }

    counted = collections.Counter(_named(e) for e in named)
    total = len(shown)
    by_player: Dict[str, collections.Counter] = collections.defaultdict(
        collections.Counter)
    for event in named:
        by_player[event.get("player_id") or "Unattributed"][_named(event)] += 1

    rows = []
    for name, count in counted.most_common():
        confidences = [_num(e.get("stroke_confidence")) for e in named
                       if _named(e) == name]
        confidences = [c for c in confidences if c is not None]
        rows.append({
            "stroke": name,
            "count": count,
            "percentage": round(100.0 * count / total, 1) if total else None,
            "mean_confidence": (round(sum(confidences) / len(confidences), 3)
                                if confidences else None),
            "by_player": {who: counts.get(name, 0)
                          for who, counts in sorted(by_player.items())},
        })
    unknown = len(shown) - len(named)
    return {
        "available": True,
        "rows": rows,
        "named": len(named),
        "unknown": unknown,
        "total_in_selection": total,
        "players_present": sorted(by_player),
        "filters_are_display_only": True,
        "provenance": PREDICTED,
        "service_version": SERVICE_VERSION,
    }


# ------------------------------------------------------------------ 4. rallies
def rally_performance(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Rally durations, strokes per rally and compact sequences."""
    rallies = _rallies(result)
    if not rallies:
        return _unavailable("No rally was segmented for this analysis.")
    durations = [_num(r.get("duration_seconds")) for r in rallies]
    measured = [d for d in durations if d is not None]
    counts = [r.get("stroke_count") for r in rallies
              if r.get("stroke_count") is not None]
    rows = []
    for rally in rallies:
        sequence = []
        for step in (rally.get("sequence") or []):
            sequence.append("%s → %s" % (
                step.get("player_id") or "Unattributed",
                step.get("stroke_display") or UNKNOWN_DISPLAY))
        rows.append({
            "rally": rally.get("rally_ref"),
            "start": rally.get("start_clock"),
            "end": rally.get("end_clock"),
            "duration_seconds": _num(rally.get("duration_seconds")),
            "strokes": rally.get("stroke_count"),
            "players": sorted({step.get("player_id") for step in
                               (rally.get("sequence") or [])
                               if step.get("player_id")}),
            "sequence": sequence,
        })
    return {
        "available": True,
        "total": len(rallies),
        # A rally whose end ran past the window has no duration. Naming the measured
        # subset stops the mean describing a set it did not cover.
        "measured_durations": len(measured),
        "mean_duration_seconds": (round(sum(measured) / len(measured), 2)
                                  if measured else None),
        "longest_seconds": (round(max(measured), 2) if measured else None),
        "mean_strokes_per_rally": (round(sum(counts) / len(counts), 2)
                                   if counts else None),
        "rallies": rows,
        "provenance": PREDICTED,
        "service_version": SERVICE_VERSION,
    }


# ------------------------------------------------------------------ 5. timeline
def match_timeline(result: Optional[Dict[str, Any]],
                   limit: int = 60) -> Dict[str, Any]:
    """
    One chronological list built from real events: rally starts and ends, and strokes.

    Nothing narrative is generated. Every line names the event it came from, and a line
    with no measured event is not written at all.
    """
    events = _events(result)
    rallies = _rallies(result)
    if not events and not rallies:
        return _unavailable("No measured event available.")

    entries: List[Dict[str, Any]] = []
    for rally in rallies:
        start = _num(rally.get("start_seconds"))
        end = _num(rally.get("end_seconds"))
        ref = rally.get("rally_ref")
        if start is not None:
            entries.append({"seconds": start, "clock": rally.get("start_clock"),
                            "text": "%s begins" % ref, "kind": "RALLY_START",
                            "provenance": PREDICTED})
        if end is not None:
            entries.append({"seconds": end, "clock": rally.get("end_clock"),
                            "text": "%s ends" % ref, "kind": "RALLY_END",
                            "provenance": PREDICTED})
    for event in events:
        seconds = _num(event.get("timestamp_seconds"))
        if seconds is None:
            continue
        stroke = _named(event)
        who = event.get("player_id") or "Unattributed"
        entries.append({
            "seconds": seconds,
            "clock": event.get("clock"),
            "text": "%s — %s" % (who, stroke or UNKNOWN_DISPLAY),
            "kind": "STROKE" if stroke else "CONTACT",
            # A named stroke is a model output; the contact under it was detected.
            "provenance": PREDICTED if stroke else DETECTED,
        })
    entries.sort(key=lambda row: row["seconds"])
    shown = entries[:limit]
    return {
        "available": bool(entries),
        "entries": shown,
        "total": len(entries),
        "hidden": max(0, len(entries) - len(shown)),
        "every_line_has_a_source": (
            "Each line is one detected contact, one classified stroke or one segmented "
            "rally boundary. No sentence is generated."),
        "service_version": SERVICE_VERSION,
    }


# ------------------------------------------------------------------ 6. insights
def insights(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Measured observations, plus clearly-labelled derived ones.

    A count is a measurement. A characterisation is not. Anything that is not a direct
    count is marked DERIVED_OBSERVATION so a reader can tell which is which, and nothing
    here turns a model output into a coaching conclusion.
    """
    events = _events(result)
    rallies = _rallies(result)
    if not events and not rallies:
        return _unavailable("No measured event available, so nothing can be observed.")

    rows: List[Dict[str, Any]] = []
    named = [e for e in events if _named(e)]
    counted = collections.Counter(_named(e) for e in named)

    if events:
        rows.append({"kind": "MEASUREMENT", "provenance": DETECTED,
                     "text": "%d contact events were detected." % len(events)})
    if named:
        top, count = counted.most_common(1)[0]
        rows.append({"kind": "MEASUREMENT", "provenance": PREDICTED,
                     "text": "%d of %d contacts were classified; the most frequent "
                             "class was %s (%d)." % (len(named), len(events), top,
                                                     count)})
    unknown = len(events) - len(named)
    if unknown:
        rows.append({
            "kind": "MEASUREMENT", "provenance": PREDICTED,
            "text": "%d contact%s could not be classified and %s shown as Unknown."
                    % (unknown, "" if unknown == 1 else "s",
                       "is" if unknown == 1 else "are")})
    if rallies:
        durations = [_num(r.get("duration_seconds")) for r in rallies]
        durations = [d for d in durations if d is not None]
        if durations:
            rows.append({
                "kind": "MEASUREMENT", "provenance": PREDICTED,
                "text": "%d rall%s segmented; the longest measured %.1f s."
                        % (len(rallies), "y was" if len(rallies) == 1 else "ies were",
                           max(durations))})

    per_player = collections.defaultdict(collections.Counter)
    for event in named:
        per_player[event.get("player_id") or "Unattributed"][_named(event)] += 1
    for who, counts in sorted(per_player.items()):
        if not counts:
            continue
        top, count = counts.most_common(1)[0]
        total = sum(counts.values())
        rows.append({
            "kind": "DERIVED_OBSERVATION", "provenance": DERIVED,
            "text": "%s's most frequent classified stroke was %s (%d of %d)."
                    % (who, top, count, total),
            "derivation": "the mode of this player's classified strokes in this clip",
        })

    return {
        "available": True,
        "rows": rows,
        "measurements": sum(1 for r in rows if r["kind"] == "MEASUREMENT"),
        "derived": sum(1 for r in rows if r["kind"] == "DERIVED_OBSERVATION"),
        "describes_not_judges": (
            "These describe what was measured. None of them characterises a player's "
            "style or ability, which this pipeline does not observe."),
        "service_version": SERVICE_VERSION,
    }


def filter_options(result: Optional[Dict[str, Any]]) -> Dict[str, List[str]]:
    """The values the display filters may offer, taken from the events themselves."""
    events = _events(result)
    return {
        "players": sorted({e.get("player_id") or "Unattributed" for e in events}),
        "rallies": sorted({e.get("rally_id") for e in events if e.get("rally_id")}),
        "strokes": sorted({_named(e) or UNKNOWN_DISPLAY for e in events}),
    }
