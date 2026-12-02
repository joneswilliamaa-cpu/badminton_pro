"""
The expandable evidence panel: where an answer came from.

A number a reader cannot trace is one they have to take on faith, and this whole system's
claim is that they never have to. So every panel lists the evidence id, the metric, the
track and the status behind each figure, and groups them by status rather than merging
them into one authoritative-looking table.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.ui import tables as TB                                 # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402


def panel(cells: Sequence[Dict[str, Any]], title: str = "Evidence used",
          expanded: bool = False, limit: int = 200) -> None:
    """Every cell behind an answer, grouped by status and never merged."""
    if not cells:
        st.caption("No evidence cells for this view.")
        return
    bundle = EV.bundle(cells)
    with st.expander(f"{title} — {len(cells)} cells", expanded=expanded):
        TB.html_table(["Status", "Cells", "Meaning"],
                      [[SB.badge(k), f'<span class="cell">{v}</span>',
                        f'<span class="muted">{SB.meaning(k)}</span>']
                       for k, v in sorted(bundle["counts"].items(),
                                          key=lambda kv: -kv[1])])
        for status, group in sorted(bundle["by_status"].items(),
                                    key=lambda kv: -len(kv[1])):
            st.markdown(f"{SB.badge(status)} &nbsp;"
                        f"<span class='muted'>{SAFE.text(SB.meaning(status))}</span>",
                        unsafe_allow_html=True)
            TB.html_table(
                ["Evidence ID", "Metric", "Value", "Track", "Status"],
                [[f'<span class="muted">{c.get("evidence_id")}</span>',
                  c.get("label") or c.get("metric_name"),
                  f'<span class="cell">'
                  f'{EV.render_value(c.get("value"), c.get("evidence_status"), c.get("unit"))}'
                  f'</span>',
                  f'<span class="muted">'
                  f'{str(c.get("source_event") or c.get("source_clip") or "").rsplit(":", 1)[-1]}'
                  f'</span>',
                  SB.badge(c.get("evidence_status"))] for c in group[:limit]])
        st.caption(bundle["sections_never_flattened"])


def cited(evidence_ids: Sequence[str], cells: Sequence[Dict[str, Any]],
          title: str = "Evidence cited by this answer") -> None:
    """Only the cells an answer actually referenced, in the order it referenced them."""
    index = {c.get("evidence_id"): c for c in cells}
    rows = []
    for eid in evidence_ids:
        c = index.get(eid)
        if not c:
            rows.append([f'<span class="muted">{eid}</span>', "unknown",
                         SB.badge("REJECTED"),
                         '<span class="muted">not in the permitted bundle</span>'])
            continue
        rows.append([f'<span class="muted">{eid}</span>',
                     c.get("label") or c.get("metric_name"),
                     SB.badge(c.get("evidence_status")),
                     f'<span class="cell">'
                     f'{EV.render_value(c.get("value"), c.get("evidence_status"), c.get("unit"))}'
                     f'</span>'])
    if not rows:
        st.caption("This answer cited no evidence.")
        return
    with st.expander(f"{title} — {len(rows)}"):
        TB.html_table(["Evidence ID", "Metric", "Status", "Value"], rows)


def numeric_grounding(result: Dict[str, Any]) -> None:
    """
    What the numeric validator did with a generated answer.

    Shown whether it passed or failed: a reader who only sees the passes cannot tell
    whether the check is doing anything.
    """
    numeric = result.get("numeric") or {}
    if not numeric:
        return
    ok = numeric.get("ok")
    st.markdown(f"**Numeric grounding** {SB.badge('MEASURED' if ok else 'REJECTED')} "
                f"<span class='muted'>{len(numeric.get('numerals_found') or [])} numeral(s) "
                f"checked</span>", unsafe_allow_html=True)
    if numeric.get("ungrounded"):
        TB.html_table(["Numeral", "Why rejected"],
                      [[f'<b>{u["numeral"]}</b>',
                        f'<span class="muted">{u["why"]}</span>']
                       for u in numeric["ungrounded"]])
    elif numeric.get("grounded"):
        TB.html_table(["Numeral", "Evidence ID"],
                      [[g["numeral"],
                        f'<span class="muted">{g.get("evidence_id") or g.get("why")}</span>']
                       for g in numeric["grounded"][:20]])
    st.caption(numeric.get("rule", ""))


def rejection(result: Dict[str, Any]) -> None:
    """Why an answer was withheld, including the text that was withheld."""
    if result.get("shown"):
        return
    st.markdown(f"**Answer withheld** {SB.badge(result.get('status'))}",
                unsafe_allow_html=True)
    if result.get("forbidden_claims"):
        st.caption("Unsupported claim patterns: "
                   + ", ".join(f"`{p}`" for p in result["forbidden_claims"]))
    if (result.get("numeric") or {}).get("ungrounded"):
        st.caption("Numbers with no evidence: "
                   + ", ".join(f"`{u['numeral']}`"
                               for u in result["numeric"]["ungrounded"]))
    if result.get("rejected_text"):
        with st.expander("The text that was withheld"):
            st.code(result["rejected_text"])
            st.caption(result.get("rejection_rule", ""))
