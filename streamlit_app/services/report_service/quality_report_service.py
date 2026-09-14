"""
Deterministic reports that carry measurement quality and comparability.

THREE LAYERS, ONE SENTENCE
    The measurement report says what was measured. The quality layer says how well it was
    observed. The comparability engine says whether two such values may be set side by
    side. This module joins them without letting any one speak for the others.

    It never calls the model. Every report it produces is `DETERMINISTIC_REPORT` with
    `model_used: false`, exactly like the measurement reports it extends.

WHAT IT REFUSES TO SAY
    While the policy is unlocked it will not call a measurement reliable or a pair
    comparable. It reports the diagnostics and says plainly that the classification is
    unavailable. An unlocked policy is not a reason to guess.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.comparability import comparability_models as CM   # noqa: E402
from streamlit_app.services.comparability import comparability_service as CS  # noqa: E402
from streamlit_app.services.measurement_quality import quality_models as QM   # noqa: E402
from streamlit_app.services.measurement_quality import quality_report as QRep # noqa: E402
from streamlit_app.services.measurement_quality import quality_service as QS  # noqa: E402
from streamlit_app.services.report_service import comparison_report as CR     # noqa: E402
from streamlit_app.services.report_service import formatters as F             # noqa: E402
from streamlit_app.services.report_service import movement_report as MR       # noqa: E402

SERVICE_VERSION = "quality_report_service/1"

# The four properties the UI must keep apart, with what each actually means.
DISTINCTION = (
    ("MEASURED", "The pipeline computed a value."),
    ("MEASUREMENT QUALITY", "How well the pipeline was able to observe it."),
    ("COMPARABLE", "Whether two values satisfy the comparison rules."),
    ("VALIDATED", "Whether the value was checked against independent ground truth."),
)
DISTINCTION_RULE = ("High measurement quality is not validation. Comparable is not "
                    "correct. Measured is not accurate.")


def metric_comparison(bundle_a: Dict[str, Any], bundle_b: Dict[str, Any],
                      card_key: str,
                      config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    One metric compared across two tracks, with quality and comparability attached.

    The measurement sentence is produced first and independently. Quality and
    comparability are added beside it, never folded into it: a reader must be able to see
    the number and the caveat as two separate statements.
    """
    cfg = config if config is not None else QS.load_config()
    name_a, name_b = F.player_name(bundle_a), F.player_name(bundle_b)
    cells_a = bundle_a.get("cells") or {}
    cells_b = bundle_b.get("cells") or {}

    row = CR.compare_metric(cells_a.get(card_key), cells_b.get(card_key),
                            card_key, name_a, name_b)
    comparability = CS.compare(bundle_a, bundle_b, card_key, cfg)
    quality_a = QS.metric_quality(bundle_a, card_key, cfg)
    quality_b = QS.metric_quality(bundle_b, card_key, cfg)

    lines = [row["sentence"]]
    status_line = _status_line(comparability)
    if status_line:
        lines.append(status_line)

    return {
        "report_type": "QUALITY_AWARE_METRIC_COMPARISON",
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "card_key": card_key,
        "metric": F.display_name(card_key),
        "measurement": row,
        "comparability": comparability,
        "quality": {"a": quality_a, "b": quality_b},
        "lines": lines,
        "limitation": CR.LIMITATION,
    }


def _status_line(comparability: Dict[str, Any]) -> Optional[str]:
    """The comparison-status sentence, in the reader's words."""
    status = comparability["status"]
    display = CM.display(status)
    reasons = comparability.get("reason") or []
    if status == CM.NOT_COMPARABLE:
        return (f"Comparison status: {display['label']}. "
                + " ".join(reasons))
    if status == CM.LIMITED_COMPARABILITY:
        return (f"These measurements can be compared, but the comparison has "
                f"limitations. {' '.join(reasons)} "
                f"Comparison status: {display['label']}.")
    if status == CM.COMPARABLE:
        return f"Comparison status: {display['label']}."
    return ("Comparison status: not classified. Both values are measured, but no "
            "approved policy exists to decide whether the observation conditions were "
            "similar enough to compare them.")


def comparison(bundle_a: Dict[str, Any], bundle_b: Dict[str, Any],
               card_keys: Optional[Sequence[str]] = None,
               config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The full quality-aware comparison across metrics."""
    cfg = config if config is not None else QS.load_config()
    keys = list(card_keys or F.COMPARABLE_METRICS)
    metrics = [metric_comparison(bundle_a, bundle_b, k, cfg) for k in keys]

    summary: List[str] = []
    for m in metrics:
        summary.extend(m["lines"])
    summary.append(CR.LIMITATION)

    return {
        "report_type": "QUALITY_AWARE_COMPARISON",
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "player_a": F.player_name(bundle_a),
        "player_b": F.player_name(bundle_b),
        "metrics": metrics,
        "summary": summary,
        "policy": QS.policy_state(cfg),
        "distinction": DISTINCTION,
        "distinction_rule": DISTINCTION_RULE,
        "limitation": CR.LIMITATION,
        "verdict": "NOT_PRODUCED",
    }


def ranking(bundles: Sequence[Dict[str, Any]], card_key: str,
            among_available_only: bool = False,
            config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    A ranking, gated by comparability rather than availability alone.

    `among_available_only` exists because the user may legitimately ask the narrower
    question. It is off by default, and when on the answer says so in the sentence -
    a ranking of the measurable subset presented as a ranking of everyone is the failure
    this gate is for.
    """
    cfg = config if config is not None else QS.load_config()
    label = F.display_name(card_key)
    gate = CS.rankable(bundles, card_key, cfg)

    if gate["rankable"]:
        base = MR.rank(list(bundles), card_key, require_all=True)
        lines = [base["sentence"]]
        if gate["status"] == CM.LIMITED_COMPARABILITY:
            lines.append("This ranking has limitations: " + " ".join(gate["reason"]))
        lines.append(CR.LIMITATION)
        return {"report_type": "QUALITY_AWARE_RANKING",
                "source": "DETERMINISTIC_REPORT", "model_used": False,
                "card_key": card_key, "metric": label, "ranked": base["ranked"],
                "comparability": gate, "complete": True, "lines": lines,
                "limitation": CR.LIMITATION}

    if among_available_only and len(gate["measured"]) >= 2:
        subset = [b for b in bundles
                  if F.measurement((b.get("cells") or {}).get(card_key),
                                   card_key)["available"]]
        base = MR.rank(subset, card_key, require_all=True)
        lines = [base["sentence"],
                 ("This ranking includes only tracks with available measurements and "
                  "does not represent overall player performance."),
                 ("Excluded: " + ", ".join(a["track"] for a in gate["absent"]) + ".")
                 if gate["absent"] else "",
                 CR.LIMITATION]
        return {"report_type": "QUALITY_AWARE_RANKING",
                "source": "DETERMINISTIC_REPORT", "model_used": False,
                "card_key": card_key, "metric": label, "ranked": base["ranked"],
                "comparability": gate, "complete": False, "subset_only": True,
                "lines": [ln for ln in lines if ln], "limitation": CR.LIMITATION}

    reason = " ".join(gate["reason"])
    lines = [f"The system cannot determine which track recorded the most "
             f"{label.lower()} because the measurements are not comparable across all "
             f"selected tracks. {reason}",
             CR.LIMITATION]
    return {"report_type": "QUALITY_AWARE_RANKING",
            "source": "DETERMINISTIC_REPORT", "model_used": False,
            "card_key": card_key, "metric": label, "ranked": [],
            "comparability": gate, "complete": False, "refused": True,
            "lines": lines, "limitation": CR.LIMITATION}


def quality_table(bundles: Sequence[Dict[str, Any]],
                  config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Metric / value / measurement status / measurement quality, per track."""
    cfg = config if config is not None else QS.load_config()
    return {
        "report_type": "MEASUREMENT_QUALITY_TABLE",
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "tracks": [QRep.track_report(b, cfg) for b in bundles],
        "policy": QS.policy_state(cfg),
        "distinction": DISTINCTION,
        "distinction_rule": DISTINCTION_RULE,
    }
