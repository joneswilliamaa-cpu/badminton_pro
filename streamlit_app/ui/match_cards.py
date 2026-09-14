"""Match overview cards. Same display rule; nothing formats a number itself."""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.ui import tables as TB                                 # noqa: E402

# The overview split into the three groups section 7 requires, kept apart on screen
# because a measured frame count and an unvalidated rally count are not the same kind of
# fact and a single grid would present them as though they were.
MEASURED_KEYS = ("video_duration", "frames_processed", "players_detected",
                 "player_tracks")
EMITTED_KEYS = ("rally_candidates", "contact_candidates", "contact_events",
                "shot_candidates")
NOT_OBSERVED_KEYS = ("score", "winner", "points", "rallies_won", "unforced_errors",
                     "tactics")


def _cards(cells: Dict[str, Any], keys: Sequence[str], per_row: int = 4,
           emitted: bool = False) -> None:
    items = [(k, cells[k]) for k in keys if k in cells]
    for i in range(0, len(items), per_row):
        chunk = items[i:i + per_row]
        cols = st.columns(len(chunk))
        for col, (key, c) in zip(cols, chunk):
            label = key.replace("_", " ").title()
            if emitted and c.get("emitted_count") is not None:
                # The emission count IS measured; what it counts is not validated. Two
                # facts, shown as two facts rather than one number with a hedge.
                col.metric(label, f"{c['emitted_count']:,} emitted")
            else:
                col.metric(label, EV.render_value(c.get("value"),
                                                  c.get("evidence_status"),
                                                  c.get("unit")))
            col.markdown(SB.badge(c.get("evidence_status")), unsafe_allow_html=True)


def overview(ov: Dict[str, Any]) -> None:
    cells = ov.get("cells") or {}
    st.markdown("**Measured** <span class='muted'>facts about what the pipeline "
                "did</span>", unsafe_allow_html=True)
    _cards(cells, MEASURED_KEYS)

    st.markdown("**Emitted, not validated** <span class='muted'>counts of component "
                "output, not counts of what happened</span>", unsafe_allow_html=True)
    _cards(cells, EMITTED_KEYS, emitted=True)

    st.markdown("**Not observed** <span class='muted'>UNAVAILABLE, never zero</span>",
                unsafe_allow_html=True)
    _cards(cells, NOT_OBSERVED_KEYS, per_row=6)
    st.caption((cells.get("score") or {}).get("reason", ""))
    st.caption(ov.get("aggregation_rule", ""))


def evidence_summary(summary: Dict[str, Any]) -> None:
    TB.html_table(["Status", "Cells", "Meaning"],
                  [[SB.badge(k), f'<span class="cell">{v}</span>',
                    f'<span class="muted">{SB.meaning(k)}</span>']
                   for k, v in sorted(summary.get("counts", {}).items(),
                                      key=lambda kv: -kv[1])])
    st.caption(summary.get("note", ""))
