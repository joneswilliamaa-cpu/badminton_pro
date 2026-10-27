"""
The deterministic report orchestrator and its routing contract.

WHAT ROUTES HERE, AND WHY
    Comparisons and rankings are answered without the model. Not because the model is
    unavailable, but because these are the questions it is worst at answering safely: the
    natural phrasing of a comparison is a ranking, and a ranking of people is the one
    claim this evidence cannot support. Asking for it and refusing the answer produced a
    refusal almost every time, while the honest answer was computable from the cells.

    So: `LLM EXPLAINS EVIDENCE. DETERMINISTIC LOGIC COMPARES EVIDENCE.`

WHAT THIS SERVICE MAY READ
    Evidence cells that are already resolved and permitted, plus their metadata. It does
    not open pipeline internals, does not recompute an analytic, and does not write
    anything back. Every number it prints came from a cell, and every sentence is a
    template around one.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.report_service import availability_report as AR  # noqa: E402
from streamlit_app.services.report_service import comparison_report as CR    # noqa: E402
from streamlit_app.services.report_service import formatters as F            # noqa: E402
from streamlit_app.services.report_service import missing_data as MD         # noqa: E402
from streamlit_app.services.report_service import movement_report as MR      # noqa: E402
from streamlit_app.services.report_service import player_report as PR        # noqa: E402

SERVICE_VERSION = "report_service/2"

# Intents answered deterministically. The model is not consulted for any of them.
DETERMINISTIC_INTENTS = frozenset({
    "PLAYER_COMPARISON",
    "MOVEMENT_COMPARISON",
    "METRIC_COMPARISON",
    "MOVEMENT_RANKING",
    "METRIC_RANKING",
})

# Phrases in a question that name a specific metric to compare or rank.
METRIC_HINTS: Sequence[Any] = (
    (("movement", "distance", "covered", "moved"), "movement_distance"),
    (("average speed", "avg speed", "mean speed"), "average_speed"),
    (("maximum speed", "max speed", "peak speed", "fastest speed", "highest speed",
      "top speed"), "maximum_speed"),
    (("coverage", "court coverage"), "court_coverage"),
    (("visibility", "visible"), "visibility"),
    (("duration", "tracked for", "tracking time"), "tracking_duration"),
    (("frames",), "frames_observed"),
    (("fragment",), "track_fragments"),
)


def is_deterministic(intent: Optional[str]) -> bool:
    return str(intent or "").upper() in DETERMINISTIC_INTENTS


SPEED_MAX_WORDS = ("maximum", "max", "peak", "fastest", "highest", "top", "greatest")
SPEED_MEAN_WORDS = ("average", "avg", "mean")
# Comparatives that mean speed without ever using the word. "Who moved faster?" has no
# "speed" token, so it fell past the speed branch, hit the `moved` hint and came back as
# a DISTANCE comparison - the exact failure this function's docstring describes, in the
# one phrasing most likely to be typed.
SPEED_COMPARATIVE_WORDS = ("faster", "fastest", "quicker", "quickest",
                           "slower", "slowest")


def metric_from_question(question: str,
                         default: str = "movement_distance") -> str:
    """
    Which metric a question is about. Falls back to movement distance.

    Speed is resolved by TOKEN, not by adjacent phrase. "highest measured speed" was
    falling through to movement distance because the hint required "highest speed" with
    nothing between - and answering a speed question with a distance is the kind of
    wrong that reads perfectly well.
    """
    q = str(question or "").lower()
    if "speed" in q or any(w in q for w in SPEED_COMPARATIVE_WORDS):
        # An explicit metric name beats a superlative qualifier. "Who has the HIGHEST
        # AVERAGE speed" names average speed and uses "highest" only to ask for the top
        # of it; reading that as maximum speed answers a different question with a real
        # number, which is the hardest kind of wrong to notice.
        if any(w in q for w in SPEED_MEAN_WORDS):
            return "average_speed"
        if any(w in q for w in SPEED_MAX_WORDS):
            return "maximum_speed"
        return "average_speed"

    best, best_len = default, 0
    for phrases, key in METRIC_HINTS:
        for phrase in phrases:
            if phrase in q and len(phrase) > best_len:
                best, best_len = key, len(phrase)
    return best


def generate(intent: str, question: str, bundles: Sequence[Dict[str, Any]],
             player_ids: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    One deterministic report for a supported intent.

    Always returns `source: DETERMINISTIC_REPORT` and `model_used: False`. There is no
    branch that calls a generator, and no fallback model to fall back to.
    """
    card_key = metric_from_question(question)
    scope = [b for b in bundles if b.get("player_id") in set(player_ids or [])] \
        or list(bundles)

    if str(intent).upper() in ("MOVEMENT_RANKING", "METRIC_RANKING"):
        report = MR.rank(scope, card_key)
        return _wrap(report, report["sentence"] + "\n\n" + report["limitation"])

    if len(scope) == 2:
        report = CR.compare(scope[0], scope[1])
        return _wrap(report, "\n\n".join(report["summary"]))

    # A comparison with a different number of sides is a ranking question in disguise.
    report = MR.rank(scope, card_key)
    return _wrap(report, report["sentence"] + "\n\n" + report["limitation"])


def _wrap(report: Dict[str, Any], text: str) -> Dict[str, Any]:
    return {
        "service_version": SERVICE_VERSION,
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "report": report,
        "text": text,
    }


# Convenience re-exports so callers need only this module.
compare = CR.compare
compare_metric = CR.compare_metric
rank = MR.rank
player_metrics = PR.player_metrics
availability = AR.availability
