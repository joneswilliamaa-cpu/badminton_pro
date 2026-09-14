"""
A single track's measured metrics, as a report.

THE NAME MATTERS
    This produces MEASURED_PLAYER_METRICS, not PLAYER_ABILITY and not "performance". A
    field called `performance` invites every downstream reader - human or model - to
    treat a distance and a clock as a verdict on how someone played, and the name is the
    part that survives being copied into another module.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.report_service import comparison_report as CR  # noqa: E402
from streamlit_app.services.report_service import formatters as F          # noqa: E402
from streamlit_app.services.report_service import missing_data as MD       # noqa: E402

REPORT_KIND = "MEASURED_PLAYER_METRICS"

# The metrics a coach reads first, in order.
HEADLINE = ("tracking_duration", "movement_distance", "average_speed",
            "court_coverage", "visibility")

CLOSING = ("These measurements describe what was detected and measured in this video. "
           "They do not determine player skill or overall playing ability.")


def player_metrics(bundle: Dict[str, Any],
                   card_keys: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """One track's measured metrics, with every absence named rather than dropped."""
    cells = bundle.get("cells") or {}
    keys = list(card_keys or HEADLINE)
    measured, absent = [], []
    for key in keys:
        m = F.measurement(cells.get(key), key)
        (measured if m["available"] else absent).append(m)

    name = F.player_name(bundle)
    lines = [f"Here is the measured information available for {name}:"]
    for m in measured:
        lines.append(f"• {m['display_name']}: {m['display_value']}")
    if absent:
        lines.append("Some metrics are not available for this track: "
                     + ", ".join(m["display_name"] for m in absent) + ".")
    lines.append(CLOSING)

    return {
        "report_type": REPORT_KIND,
        "source": "DETERMINISTIC_REPORT",
        "model_used": False,
        "player": name,
        "track_id": (bundle.get("name") or {}).get("track_id"),
        "measured": measured,
        "absent": absent,
        "lines": lines,
        "text": "\n".join(lines),
        "limitation": CR.LIMITATION,
    }
