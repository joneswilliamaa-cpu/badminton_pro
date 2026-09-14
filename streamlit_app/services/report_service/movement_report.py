"""
Deterministic ranking across several tracks.

RANKING IS ONLY HONEST WHEN EVERY CANDIDATE WAS MEASURED
    "Who moved the most?" over a set where one track has no movement measurement has no
    answer. Ranking the ones that happen to be measured would silently answer a different
    question - "who moved the most among the tracks we could measure" - and present it as
    the one that was asked.

    So a partial set produces a refusal that names the gap, not a leaderboard with a
    footnote.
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
from streamlit_app.services.report_service import comparison_report as CR  # noqa: E402


def rank(bundles: Sequence[Dict[str, Any]], card_key: str = "movement_distance",
         require_all: bool = True) -> Dict[str, Any]:
    """
    Order tracks by a measured metric, or refuse and say why.

    `require_all` defaults to True on purpose. Ranking a subset answers a question the
    user did not ask.
    """
    label = F.display_name(card_key)
    entries, missing = [], []
    for b in bundles or []:
        name = F.player_name(b)
        m = F.measurement((b.get("cells") or {}).get(card_key), card_key)
        if m["available"]:
            entries.append({"player": name, "raw_value": m["raw_value"],
                            "display_value": m["display_value"],
                            "status": m["status"],
                            "evidence_id": m["evidence_id"]})
        else:
            missing.append({"player": name, "status": m["status"],
                            "explanation": m["explanation"]})

    if not entries:
        return {"report_type": "METRIC_RANKING", "source": "DETERMINISTIC_REPORT",
                "model_used": False, "card_key": card_key, "metric": label,
                "ranked": [], "excluded": missing, "complete": False,
                "sentence": (f"{label} is not available for any of the selected tracks, "
                             f"so the system cannot determine which track recorded the "
                             f"most."),
                "limitation": CR.LIMITATION}

    if require_all and missing:
        names = ", ".join(m["player"] for m in missing)
        return {"report_type": "METRIC_RANKING", "source": "DETERMINISTIC_REPORT",
                "model_used": False, "card_key": card_key, "metric": label,
                "ranked": [], "excluded": missing, "complete": False,
                "sentence": (f"{label} is not available for every selected track "
                             f"({names}), so the system cannot determine which track "
                             f"recorded the most."),
                "limitation": CR.LIMITATION}

    ranked = sorted(entries, key=lambda e: -float(e["raw_value"]))
    top = ranked[0]
    return {"report_type": "METRIC_RANKING", "source": "DETERMINISTIC_REPORT",
            "model_used": False, "card_key": card_key, "metric": label,
            "ranked": ranked, "excluded": missing, "complete": True,
            "sentence": (f"Among the compared tracks, {top['player']} recorded the "
                         f"largest measured {label.lower()} at {top['display_value']}."),
            "limitation": CR.LIMITATION}
