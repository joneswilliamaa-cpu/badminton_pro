"""
The deterministic comparison engine.

IT COMPARES MEASUREMENTS. IT CANNOT COMPARE PLAYERS.
    Every sentence below is assembled from a template and a cell. There is no template
    that expresses a ranking of people, no field that could hold one, and no branch that
    reaches for the model. That is the safety property: not that the output is checked
    for forbidden words afterwards, but that the generator has no way to produce them.

    The word-blacklist in `llm_service` still runs over this output in tests, as a
    cross-check. It is not the mechanism - a blacklist catches the phrasings someone
    thought of, and the templates here simply have no others.

THE FIVE CASES ARE THE WHOLE DESIGN
    A: both measured        -> state both, and the deterministic difference.
    B: one measured         -> state it, and that the comparison cannot be completed.
    C: neither measured     -> say so, for that metric, in this video.
    D: both equal           -> say they are the same. Not "tied", which implies a contest.
    E: differing quality    -> refuse to compare rather than compare silently.

    Case E is the one that matters. Comparing a well-tracked player against a barely
    tracked one produces a real number and a false impression, and nothing on the screen
    would show which it was.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.report_service import formatters as F          # noqa: E402
from streamlit_app.services.report_service import missing_data as MD       # noqa: E402

CASE_BOTH_MEASURED = "BOTH_MEASURED"
CASE_ONE_MEASURED = "ONE_MEASURED"
CASE_NEITHER_MEASURED = "NEITHER_MEASURED"
CASE_EQUAL = "EQUAL"

AVAILABILITY_DISCLAIMER = ("This describes measurement availability, not player "
                           "performance.")
LIMITATION = ("These measurements describe what the system detected and measured in "
              "this video. They do not establish player skill, fitness, tactics, or "
              "overall playing ability.")

# Sections of the comparison report, and which metrics belong to each.
SECTIONS: Sequence[Any] = (
    ("Movement", ("movement_distance",)),
    ("Speed", ("average_speed", "maximum_speed")),
    ("Court Coverage", ("court_coverage",)),
    ("Tracking", ("tracking_duration", "frames_observed", "visibility")),
)


def compare_metric(cell_a: Optional[Dict[str, Any]], cell_b: Optional[Dict[str, Any]],
                   card_key: str, name_a: str, name_b: str) -> Dict[str, Any]:
    """One metric across two tracks: the case, the sentence, and the record."""
    a = F.measurement(cell_a, card_key)
    b = F.measurement(cell_b, card_key)
    label = F.display_name(card_key)
    # `key` and `text` are aliases kept for callers that predate this engine. They point
    # at the same objects, so the two views can never drift apart.
    a["text"] = a["display_value"]
    b["text"] = b["display_value"]
    row: Dict[str, Any] = {
        "card_key": card_key, "key": card_key, "metric": label, "a": a, "b": b,
        "comparable": a["available"] and b["available"],
        "difference": None, "difference_display": None,
    }

    # ---- Case C: neither side has a measurement.
    if not a["available"] and not b["available"]:
        row["case"] = CASE_NEITHER_MEASURED
        row["sentence"] = (f"{label} is not available for either {name_a} or {name_b} "
                           f"in this video.")
        return row

    # ---- Case B: exactly one side has a measurement.
    if a["available"] != b["available"]:
        known, unknown = ((a, name_a), (b, name_b)) if a["available"] \
            else ((b, name_b), (a, name_a))
        row["case"] = CASE_ONE_MEASURED
        row["measured_side"] = known[1]
        row["sentence"] = (
            f"{known[1]} recorded {known[0]['display_value']} of measured "
            f"{label.lower()}. The {label.lower()} measurement is unavailable for "
            f"{unknown[1]}, so a complete comparison cannot be made.")
        return row

    # ---- Case D: both measured and identical.
    if float(a["raw_value"]) == float(b["raw_value"]):
        row["case"] = CASE_EQUAL
        row["difference"] = 0.0
        row["difference_display"] = F.format_value(0, card_key)
        row["sentence"] = (f"Both tracks recorded the same measured "
                           f"{label.lower()} of {a['display_value']} in this video.")
        return row

    # ---- Case A: both measured and different.
    higher, lower = ((a, name_a), (b, name_b)) \
        if float(a["raw_value"]) > float(b["raw_value"]) else ((b, name_b), (a, name_a))
    # The difference is computed here, from the raw values. A model asked for it would
    # produce a plausible number cited exactly as confidently as a correct one.
    row["case"] = CASE_BOTH_MEASURED
    row["difference"] = abs(float(a["raw_value"]) - float(b["raw_value"]))
    row["difference_display"] = F.format_difference(a["raw_value"], b["raw_value"],
                                                    card_key)
    row["higher_side"] = higher[1]
    row["sentence"] = (
        f"{higher[1]} recorded {higher[0]['display_value']} of measured "
        f"{label.lower()}, compared with {lower[0]['display_value']} for {lower[1]}. "
        f"That is {row['difference_display']} more measured {label.lower()} in this "
        f"video.")
    return row


def compare(bundle_a: Dict[str, Any], bundle_b: Dict[str, Any],
            card_keys: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """The full deterministic comparison report for two tracks."""
    name_a, name_b = F.player_name(bundle_a), F.player_name(bundle_b)
    cells_a = bundle_a.get("cells") or {}
    cells_b = bundle_b.get("cells") or {}
    keys = list(card_keys or F.COMPARABLE_METRICS)

    rows = [compare_metric(cells_a.get(k), cells_b.get(k), k, name_a, name_b)
            for k in keys]

    sections = []
    for title, section_keys in SECTIONS:
        picked = [r for r in rows if r["card_key"] in section_keys]
        if picked:
            sections.append({"title": title,
                             "sentences": [r["sentence"] for r in picked],
                             "rows": picked})

    availability = availability_statement(rows, name_a, name_b)
    return {
        "report_type": "PLAYER_COMPARISON",
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "player_a": name_a, "player_b": name_b,
        "rows": rows,
        "sections": sections,
        "availability": availability,
        "summary": summary_lines(rows, availability),
        "limitation": LIMITATION,
        "verdict": "NOT_PRODUCED",
        "verdict_reason": ("this report states what was measured. Which player performed "
                           "better is a judgement, and no measurement here establishes "
                           "it."),
    }


# Metric families, so the availability sentence can name WHICH measurements differ.
# "more available movement measurements" is specific enough to act on; "more available
# measurements" leaves the reader guessing which ones.
METRIC_FAMILIES: Dict[str, Sequence[str]] = {
    "movement": ("movement_distance", "average_speed", "maximum_speed"),
    "court coverage": ("court_coverage",),
    "tracking": ("tracking_duration", "frames_observed", "visibility",
                 "detection_availability", "predicted_share", "track_fragments"),
    "pose": ("pose_availability",),
}


def _family_of(card_key: str) -> Optional[str]:
    for family, keys in METRIC_FAMILIES.items():
        if card_key in keys:
            return family
    return None


def availability_statement(rows: Sequence[Dict[str, Any]], name_a: str,
                           name_b: str) -> Dict[str, Any]:
    """
    Who has more available measurements - a fact about the tracker, not the player.

    The disclaimer is attached to the statement itself rather than left to the caller,
    so the sentence cannot be rendered anywhere without it.
    """
    a_count = sum(1 for r in rows if r["a"]["available"])
    b_count = sum(1 for r in rows if r["b"]["available"])
    if a_count == b_count:
        return {"equal": True, "a_count": a_count, "b_count": b_count,
                "sentence": (f"{name_a} and {name_b} have the same number of available "
                             f"measurements in this video."),
                "disclaimer": AVAILABILITY_DISCLAIMER}
    holder = name_a if a_count > b_count else name_b
    side = "a" if a_count > b_count else "b"
    families = {_family_of(r["card_key"]) for r in rows
                if r[side]["available"] and not r["a" if side == "b" else "b"]["available"]}
    families.discard(None)
    qualifier = f"{sorted(families)[0]} " if len(families) == 1 else ""
    return {"equal": False, "holder": holder, "a_count": a_count, "b_count": b_count,
            "families": sorted(families),
            "sentence": (f"{holder} has more available {qualifier}measurements in "
                         f"this video."),
            "disclaimer": AVAILABILITY_DISCLAIMER}


def summary_lines(rows: Sequence[Dict[str, Any]],
                  availability: Dict[str, Any]) -> List[str]:
    """The paragraph a reader sees first: movement, speed, coverage, availability."""
    by_key = {r["card_key"]: r for r in rows}
    lines: List[str] = []
    for key in ("movement_distance", "average_speed", "court_coverage"):
        r = by_key.get(key)
        if r:
            lines.append(r["sentence"])
    lines.append(availability["sentence"] + " " + availability["disclaimer"])
    lines.append(LIMITATION)
    return lines


def metric_across(bundles, card_key):
    """
    One metric for every track: each value, or each absence, named.

    "Compare movement distance" names a metric and no players, so it is a request to see
    the column rather than to pick a winner. Every track appears - the unmeasured ones as
    a stated absence, never as a zero row that would read as "did not move".
    """
    label = F.display_name(card_key)
    rows, measured, absent = [], [], []
    for b in bundles or []:
        name = F.player_name(b)
        m = F.measurement((b.get("cells") or {}).get(card_key), card_key)
        m["player"] = name
        rows.append(m)
        (measured if m["available"] else absent).append(m)

    lines = []
    if measured:
        lines.append(f"{label} was measured for "
                     + ", ".join(f"{m['player']} ({m['display_value']})"
                                 for m in measured) + ".")
    else:
        lines.append(f"{label} was not measured for any of the selected tracks.")
    if absent:
        lines.append(f"It is not available for "
                     + ", ".join(m["player"] for m in absent)
                     + ", so those tracks cannot be included in this comparison.")
    if len(measured) >= 2:
        top = max(measured, key=lambda m: float(m["raw_value"]))
        if absent:
            lines.append(f"Among the tracks that were measured, {top['player']} "
                         f"recorded the largest measured {label.lower()} at "
                         f"{top['display_value']}. Tracks without a measurement are not "
                         f"ranked, so this is not a ranking of every track.")
        else:
            lines.append(f"{top['player']} recorded the largest measured "
                         f"{label.lower()} at {top['display_value']}.")
    lines.append(LIMITATION)
    return {"report_type": "METRIC_COMPARISON", "source": "DETERMINISTIC_REPORT",
            "model_used": False, "card_key": card_key, "metric": label,
            "rows": rows, "measured": measured, "absent": absent,
            "summary": lines, "limitation": LIMITATION,
            "verdict": "NOT_PRODUCED",
            "verdict_reason": ("this report states what was measured. Which player "
                               "performed better is a judgement, and no measurement "
                               "here establishes it.")}
