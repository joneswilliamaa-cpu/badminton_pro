"""
⚖️ Player Comparison — computed, never generated, never ranked.

THE COMPARISON IS DETERMINISTIC
    Every sentence and every difference comes from the comparison engine. No model is
    asked to phrase a comparison, because the natural way to phrase one is to rank, and
    ranking is the claim the evidence cannot support.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import comparability as CP                      # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import player_selector as SELECT                      # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402

analysis = SHELL.setup("Player Comparison", "⚖️")
if analysis is None:
    st.stop()

st.title("⚖️ Player Comparison")

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _bundles(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis)


bundles = _bundles(key["key"], analysis.get("session_id"))
if len(bundles) < 2:
    st.info("At least two detected players are needed for a comparison.")
    st.stop()

columns = st.columns(2)
with columns[0]:
    first = SELECT.select(analysis, bundles, key="cmp_a", label="Select Player A",
                          records=records)
with columns[1]:
    second = SELECT.select(analysis, bundles, key="cmp_b", label="Select Player B",
                           records=records)

if first["bundle"] is None or second["bundle"] is None:
    st.stop()
if first["selected"] == second["selected"]:
    st.info("Select two different players to compare.")
    st.stop()

DSTATE.set_value(st.session_state, "comparison_a", first["selected"], analysis)
DSTATE.set_value(st.session_state, "comparison_b", second["selected"], analysis)

report = RS.comparison(first["bundle"], second["bundle"])
label_a, label_b = first["label"], second["label"]


def _relabel(text):
    return (str(text).replace(report["player_a"], label_a)
            .replace(report["player_b"], label_b))


# ==================================================================== summary
st.divider()
st.markdown("## Summary")
for line in report["summary"]:
    st.markdown(_relabel(line))

# ==================================================================== table
st.markdown("## Comparison Table")
header = st.columns([3, 2, 2, 2, 3])
for column, title in zip(header, ("Metric", label_a, label_b, "Difference",
                                  "Comparability")):
    column.markdown(f"**{title}**")

for row in report["rows"]:
    line = st.columns([3, 2, 2, 2, 3])
    line[0].markdown(row["metric"])
    for column, side in ((line[1], row["a"]), (line[2], row["b"])):
        if side["available"]:
            column.markdown(side["display_value"])
        else:
            column.markdown(f"<span style='color:#8b949e'>Not available</span>",
                            unsafe_allow_html=True)
    line[3].markdown(row.get("difference_display") or "—")
    comparability = CP.compare(first["bundle"], second["bundle"], row["card_key"])
    display = CP.display(comparability["status"])
    line[4].markdown(f"{display['glyph']} {display['label']}")

st.caption(report["verdict_reason"])

# ==================================================================== charts
st.divider()
st.markdown("## Charts")
pair = [first["bundle"], second["bundle"]]
index = first["mapping"]["index"]
grid = st.columns(2)
comparable_metrics = []
for i, (card_key, _label, _unit) in enumerate(PPS.CHART_METRICS):
    row = next((r for r in report["rows"] if r["card_key"] == card_key), None)
    if row is None or not row["comparable"]:
        continue
    comparable_metrics.append(card_key)
    with grid[len(comparable_metrics) % 2]:
        series = PR.relabel_series(PPS.chart_series(pair, card_key), index, pair)
        IC.bar(series, height=260, key_suffix=f"cmp{i}")
        RV.exclusion_note(series)

if not comparable_metrics:
    st.info("No metric is measured for both players, so no comparison chart can be "
            "drawn. Metrics that are missing, unavailable or not comparable are "
            "excluded rather than plotted as zero.")

SHELL.measurement_information()
SHELL.limitations_note()
