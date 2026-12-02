"""
Rules that turn measurements into facts, before any model is involved.

A FACT IS A SENTENCE PLUS THE NUMBERS IT CONTAINS
    Each rule emits both, so the validator can later check a rewritten sentence against
    exactly the values the fact was built from. Without the paired numbers, "did the
    model change anything?" would be a judgement rather than a check.

RULES FIRE ONLY WHEN THEIR EVIDENCE EXISTS
    No rule produces a sentence about a metric that was not measured, except the rules
    whose whole purpose is to say so. There is no default, no placeholder, and no branch
    that fills a gap with a plausible value.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import insight_templates as T           # noqa: E402
from streamlit_app.services.ai_coach import metric_interpreter as MI         # noqa: E402
from streamlit_app.services import measurement_plausibility as PLAUS         # noqa: E402

# Metrics a coach describes for a single player, in reading order.
SINGLE_PLAYER_METRICS = ("movement_distance", "average_speed", "maximum_speed",
                         "court_coverage", "tracking_duration", "visibility")

# A track shorter than this is called out as limiting. Stated, not hidden: it is a
# presentation convention about when to add a caveat, not a quality threshold.
SHORT_TRACK_SECONDS = 2.0


def _fact(text: str, values: Sequence[str], kind: str,
          card_key: Optional[str] = None, **extra) -> Dict[str, Any]:
    return {"text": text, "values": list(values), "kind": kind,
            "card_key": card_key, **extra}


def player_facts(label: str, bundle: Dict[str, Any],
                 card_keys: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
    """
    Every fact about one player, each carrying the values it contains.

    Unavailable metrics produce facts too - saying so is a fact, and dropping them would
    leave a reader to assume the metric was simply not interesting.
    """
    from streamlit_app.services.report_service import formatters as F
    cells = bundle.get("cells") or {}
    keys = list(card_keys or SINGLE_PLAYER_METRICS)
    facts: List[Dict[str, Any]] = []
    named_first = True

    for key in keys:
        cell = cells.get(key)
        if cell is None:
            continue
        measurement = F.measurement(cell, key)
        if measurement["available"]:
            template = (T.SINGLE_METRIC_NAMED.get(key) if named_first
                        else T.SINGLE_METRIC.get(key)) or T.SINGLE_METRIC.get(key)
            if template is None:
                continue
            facts.append(_fact(
                template.format(player=label, value=measurement["display_value"]),
                [measurement["display_value"]], "METRIC", key,
                status=measurement["status"]))
            named_first = False
            # A physically impossible value is stated, then immediately qualified. It is
            # never clamped and never dropped: 414.53 m/s IS what the movement layer
            # measured, and the reader needs both the number and the reason not to
            # believe it. Saying only the number was the defect.
            verdict = PLAUS.assess(key, {"value": measurement["raw_value"],
                                         "unit": measurement.get("unit"),
                                         "status": measurement["status"]})
            caption = PLAUS.caption_for(verdict)
            if caption:
                facts.append(_fact(caption, [], "QUALITY", key,
                                   status=verdict["quality"]))
        else:
            template = T.UNAVAILABLE.get(str(measurement["status"]).upper())
            if template is None:
                continue
            facts.append(_fact(
                template.format(metric=measurement["display_name"], player=label),
                [], "UNAVAILABLE", key, status=measurement["status"]))

    duration = F.measurement(cells.get("tracking_duration"), "tracking_duration")
    if duration["available"] and isinstance(duration["raw_value"], (int, float)) \
            and float(duration["raw_value"]) < SHORT_TRACK_SECONDS:
        facts.append(_fact(
            T.SHORT_TRACK.format(player=label, duration=duration["display_value"]),
            [duration["display_value"]], "LIMITATION", "tracking_duration"))
    return facts


def comparison_facts(comparison: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Facts for one comparison, taken from the deterministic engine.

    The difference is copied, never recomputed. Note that it is computed from the RAW
    values and then rounded: subtracting the already-rounded display values would lose
    precision and can differ in the last digit.
    """
    metric = str(comparison.get("metric", "")).lower()
    a, b = comparison.get("player_a"), comparison.get("player_b")
    va, vb = comparison.get("player_a_value"), comparison.get("player_b_value")
    case = comparison.get("case")
    facts: List[Dict[str, Any]] = []

    if case == "EQUAL":
        facts.append(_fact(
            T.COMPARISON_EQUAL.format(metric=metric, value=va), [va], "COMPARISON",
            comparison.get("card_key")))
        return facts

    if case == "NEITHER_MEASURED":
        facts.append(_fact(
            T.COMPARISON_NEITHER.format(metric=comparison.get("metric"),
                                        player_a=a, player_b=b),
            [], "COMPARISON_UNAVAILABLE", comparison.get("card_key")))
        return facts

    if case == "ONE_MEASURED":
        known, value, unknown = ((a, va, b) if va and va != "Not available"
                                 else (b, vb, a))
        facts.append(_fact(
            T.COMPARISON_ONE_SIDED.format(known=known, value=value, metric=metric,
                                          unknown=unknown),
            [value], "COMPARISON_PARTIAL", comparison.get("card_key")))
        return facts

    facts.append(_fact(
        T.COMPARISON_BOTH.format(player_a=a, value_a=va, player_b=b, value_b=vb,
                                 metric=metric),
        [va, vb], "COMPARISON", comparison.get("card_key")))
    if comparison.get("difference"):
        facts.append(_fact(
            T.COMPARISON_DIFFERENCE.format(difference=comparison["difference"]),
            [comparison["difference"]], "DIFFERENCE", comparison.get("card_key")))
    return facts


AVAILABLE, PARTIAL, UNAVAILABLE = "AVAILABLE", "PARTIAL", "UNAVAILABLE"


def court_availability(position: Optional[Dict[str, Any]],
                       bundle: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Court coverage and court-position breakdown are two measurements with separate sources:
    coverage is a cell of the player's metric bundle; the breakdown comes from the position
    heat map. Both are derived from tracked positions on a fitted court, so both are
    EXPERIMENTAL (not validated against ground truth).
        AVAILABLE    both exist
        PARTIAL      exactly one exists (stated, never hidden)
        UNAVAILABLE  neither exists
    """
    from streamlit_app.services.report_service import formatters as F
    coverage = F.measurement(((bundle or {}).get("cells") or {}).get("court_coverage"),
                             "court_coverage")["available"] if bundle else False
    breakdown = bool(position)
    state = (AVAILABLE if coverage and breakdown else
             PARTIAL if coverage or breakdown else UNAVAILABLE)
    return {"state": state, "coverage_available": bool(coverage),
            "breakdown_available": breakdown, "reliability": "EXPERIMENTAL",
            "coverage_source": "bundle cells.court_coverage",
            "breakdown_source": "dashboard state position_for (position heat map)"}


def court_facts(label: str, position: Optional[Dict[str, Any]],
                bundle: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """
    Where the recorded movement was, described and never explained.

    "Most of the recorded movement occurred in the back court" is a fact about samples.
    "The player preferred the back court" is a claim about intent.
    """
    from streamlit_app.services import visual_descriptor as VD
    if not position:
        if bundle is not None and court_availability(position, bundle)["coverage_available"]:
            return [_fact(T.COURT_BREAKDOWN_UNAVAILABLE.format(player=label), [],
                          "COURT_PARTIAL")]
        return [_fact(T.COURT_UNAVAILABLE.format(player=label), [], "COURT_UNAVAILABLE")]

    regions = []
    for axis in ("side", "depth"):
        value = (position.get(axis) or {}).get("position")
        if value in VD.POSITION_LABEL and value != VD.CENTER:
            regions.append(VD.POSITION_LABEL[value].lower())
    if not regions:
        return [_fact(T.COURT_SPREAD, [], "COURT")]
    return [_fact(T.COURT_POSITION.format(region=" and ".join(regions)), [], "COURT")]


def quality_facts(quality_status: Optional[str] = None,
                  comparability_status: Optional[str] = None) -> List[Dict[str, Any]]:
    """Facts about how far the measurements can be taken."""
    facts: List[Dict[str, Any]] = []
    for status in (comparability_status, quality_status):
        note = T.QUALITY_NOTES.get(str(status or "").upper())
        if note and all(note != f["text"] for f in facts):
            facts.append(_fact(note, [], "QUALITY"))
    return facts


def match_facts(bundles: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Match-level counts, and an explicit statement of what they cannot settle.

    Counts of tracks, not of players: a track that broke and re-acquired is two tracks
    and one person, and this layer cannot tell which happened.
    """
    from streamlit_app.services.report_service import formatters as F
    total = len(bundles or [])
    measured = [b for b in bundles or []
                if F.measurement((b.get("cells") or {}).get("movement_distance"),
                                 "movement_distance")["available"]]
    facts = [_fact(f"{total} track(s) were detected in this video.",
                   [str(total)], "MATCH_COUNT")]
    facts.append(_fact(
        f"{len(measured)} track(s) contain measurable movement distance.",
        [str(len(measured))], "MATCH_COUNT"))
    if len(measured) < total:
        facts.append(_fact(
            f"{total - len(measured)} track(s) have movement measurements unavailable.",
            [str(total - len(measured))], "MATCH_COUNT"))
    if len(measured) > 1:
        facts.append(_fact(
            "The measured movement distances vary across the available tracks.",
            [], "MATCH_OBSERVATION"))
    facts.append(_fact(
        "The system cannot determine which player is better overall from these "
        "measurements.", [], "MATCH_LIMIT"))
    return facts
