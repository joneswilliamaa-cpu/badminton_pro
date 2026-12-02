"""
Tables that cannot render a number the evidence does not support.

Every cell goes through `evidence_service.render_value()`. There is no code path in this
module that formats a value itself, which is what stops a NOT_VALIDATED metric from
appearing as a bare figure in a tidy row.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

CSS = """
<style>
 table.ev{border-collapse:collapse;width:100%;margin:4px 0 10px}
 table.ev th,table.ev td{border-bottom:1px solid rgba(128,128,128,.22);padding:5px 9px;
      text-align:left;font-size:.85rem;vertical-align:top}
 table.ev th{font-weight:600;color:#57606a;white-space:nowrap}
 table.ev tr:hover td{background:rgba(128,128,128,.06)}
</style>
"""


def html_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
    # Cells are a mix of this module's own badges and stored values, so each one goes
    # through the allow-list filter: a badge survives, anything else becomes text.
    h = "".join(f"<th>{SAFE.fragment(x)}</th>" for x in headers)
    b = "".join("<tr>" + "".join(f"<td>{SAFE.fragment(c)}</td>" for c in r) + "</tr>"
                for r in rows)
    st.markdown(f'<table class="ev"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>',
                unsafe_allow_html=True)


def evidence_table(cells: Sequence[Dict[str, Any]], show_ids: bool = True,
                   limit: int = 300) -> None:
    """
    Metric, value, status, source and evidence id.

    The evidence id is shown because a metric a reader cannot trace is a metric they have
    to take on faith, and this system's whole claim is that they never have to.
    """
    if not cells:
        st.caption("No metrics in this section.")
        return
    headers = ["Metric", "Value", "Status", "Source"] + (["Evidence ID"] if show_ids
                                                         else [])
    rows = []
    for c in cells[:limit]:
        row = [c.get("metric_name", ""),
               f'<span class="cell">'
               f'{EV.render_value(c.get("value"), c.get("evidence_status"), c.get("unit"))}'
               f'</span>',
               SB.badge(c.get("evidence_status")),
               f'<span class="muted">{c.get("source_component", "")}</span>']
        if show_ids:
            row.append(f'<span class="muted">{c.get("evidence_id", "")}</span>')
        rows.append(row)
    html_table(headers, rows)
    if len(cells) > limit:
        st.caption(f"{len(cells) - limit} further metrics not shown.")


def metric_cards(cells: Sequence[Dict[str, Any]], per_row: int = 4) -> None:
    """
    Headline metrics as cards. A card whose status forbids a value shows the status word.

    `st.metric` is used with a pre-rendered string rather than a number, so there is no
    path by which a null becomes a dash that reads as zero.
    """
    if not cells:
        st.caption("No headline metrics available.")
        return
    for i in range(0, len(cells), per_row):
        chunk = cells[i:i + per_row]
        cols = st.columns(len(chunk))
        for col, c in zip(cols, chunk):
            col.metric(c.get("label") or c.get("metric_name"),
                       EV.render_value(c.get("value"), c.get("evidence_status"),
                                       c.get("unit")))
            col.markdown(SB.badge(c.get("evidence_status")), unsafe_allow_html=True)


def status_counts(counts: Dict[str, int]) -> None:
    if not counts:
        st.caption("Nothing to summarise.")
        return
    html_table(["Status", "Metrics", "Meaning"],
               [[SB.badge(k), f'<span class="cell">{v}</span>',
                 f'<span class="muted">{SB.meaning(k)}</span>']
                for k, v in sorted(counts.items(), key=lambda x: -x[1])])


def event_table(events: Sequence[Dict[str, Any]], kind: str = "event") -> None:
    """Contact candidates or events, with timestamps and statuses."""
    if not events:
        st.caption(f"No {kind}s were emitted for this footage. That is an outcome, not "
                   f"a failure.")
        return
    rows = []
    for e in events[:400]:
        ts = e.get("timestamp_seconds")
        clock = _clock(ts)
        rows.append([clock,
                     f'<span class="cell">{e.get("frame_index", e.get("start_frame", ""))}</span>',
                     SB.badge(e.get("status")),
                     f'<span class="muted">{e.get("event_id", "") or ""}</span>'])
    html_table(["Time", "Frame", "Status", "Event ID"], rows)


def _clock(seconds: Optional[float]) -> str:
    if seconds is None:
        return "NOT_MEASURED"
    m, s = divmod(float(seconds), 60.0)
    return f"{int(m):02d}:{s:05.2f}"


def rally_table(rallies: Sequence[Dict[str, Any]]) -> None:
    if not rallies:
        st.caption("No rally candidates were emitted for this footage.")
        return
    rows = []
    for r in rallies:
        rows.append([
            f'<span class="muted">{r.get("rally_id", "")[:18]}</span>',
            _clock(r.get("start_seconds")), _clock(r.get("end_seconds")),
            f'<span class="cell">'
            f'{EV.render_value(r.get("duration_seconds"), "MEASURED", "s")}</span>',
            f'<span class="cell">{r.get("observation_frames", 0)}</span>',
            SB.badge(r.get("status"))])
    html_table(["Rally ID", "Start", "End", "Duration", "Frames", "Status"], rows)
    st.caption("These are rally CANDIDATES. No rally in this system has been compared to "
               "a human-annotated interval, and no rally outcome is available, so rallies "
               "won cannot be reported.")


def comparison_table(comparison: Dict[str, Any]) -> None:
    """
    Two players, metric by metric, with refusals shown as refusals.

    No ranking column exists. A difference between two measured numbers is arithmetic;
    concluding that one player is better is a judgement this system cannot support.
    """
    rows = []
    for r in comparison.get("rows", []):
        a, b = r.get("a") or {}, r.get("b") or {}
        rows.append([
            r["metric"],
            f'<span class="cell">'
            f'{EV.render_value(a.get("value"), a.get("evidence_status"), a.get("unit"))}'
            f'</span>',
            f'<span class="cell">'
            f'{EV.render_value(b.get("value"), b.get("evidence_status"), b.get("unit"))}'
            f'</span>',
            (f'<span class="cell">{r["difference"]}</span>'
             if r["comparison"] == "COMPARABLE" else SB.badge(r["comparison"])),
            f'<span class="muted">{r.get("reason", "")}</span>'])
    html_table(["Metric", "Player A", "Player B", "Difference / Status", "Why"], rows)
