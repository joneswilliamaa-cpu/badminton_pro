"""
🏆 Points — the score as the scoreboard OCR read it: games, the score worm, rally winners, runs,
clutch points and rally length. Data from match_visuals_service.points; nothing is computed here.

Every point comes from a READ board state confirmed by consecutive samples. A point's time is when
the board changed (it trails the rally); the rally it belongs to is the latest detected rally that
ended before that change. Winners/errors by shot and serve/receive splits need labels this project
does not have, and the page says so rather than estimating them.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.scoreboard import store as SB                                     # noqa: E402
from streamlit_app.services import match_visuals_service as MV              # noqa: E402
from streamlit_app.services import video_analysis_service as VA            # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC           # noqa: E402

COLOURS = ("#2b8cbe", "#e6550d")


def row_names(doc) -> dict:
    labels = ((doc or {}).get("calibration") or {}).get("row_labels") or {}
    return {r: labels.get(r) or r for r in (doc or {}).get("rows") or []}


def data_for(ctx):
    analysis = ctx.get("analysis") or {}
    doc = SB.load(analysis.get("session_id") or "")
    from streamlit_app.dashboard.views import contact_stroke as _CS
    _CS.canonical_rallies(ctx)      # one rally record set for every page (O18)
    rallies = MV.rally_inputs(VA.rally_rows(ctx.get("frames") or []))
    return doc, MV.points(doc, rallies)


def _worm(game_no, rows, names, series) -> None:
    import plotly.graph_objects as go
    xs = [p["n"] for p in series]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0] + xs, y=[0] + [p["lead"] for p in series], mode="lines",
                             line={"shape": "hv", "color": "#888"}, name="lead",
                             hoverinfo="skip"))
    for i, r in enumerate(rows):
        pts = [p for p in series if p["winner"] == r]
        fig.add_trace(go.Scatter(
            x=[p["n"] for p in pts], y=[p["lead"] for p in pts], mode="markers",
            marker={"color": COLOURS[i % 2], "size": 8}, name="%s won" % names[r],
            text=["%d-%d · %.1f s · %s" % (p[rows[0]], p[rows[1]], p["timestamp"],
                                           p.get("rally_ref") or "no rally matched")
                  for p in pts], hovertemplate="%{text}<extra></extra>"))
    fig.add_hline(y=0, line_dash="dash", line_color="#bbb")
    fig.update_layout(height=260, margin={"l": 10, "r": 10, "t": 30, "b": 10},
                      title="Game %s: lead of %s (points above 0)" % (game_no, names[rows[0]]),
                      xaxis_title="point", yaxis_title="lead")
    st.plotly_chart(fig, width="stretch", key="pt_worm_%s" % game_no)


def render(ctx) -> None:
    if not ctx.get("analysis"):
        ES.no_analysis()
        return
    doc, data = data_for(ctx)
    if not data["available"]:
        st.info(data["reason"])
        return
    rows, names = data["rows"], row_names(doc)
    g = data["games"]
    head = st.columns(len(g["completed"]) + 2)
    head[0].markdown(MC.html("Match winner", names.get(g["match_winner"]) if g["match_winner"]
                             else "Not decided on the board", "🏆",
                             available=bool(g["match_winner"])), unsafe_allow_html=True)
    for i, game in enumerate(g["completed"], 1):
        flag = "" if game["valid_by_rules"] else " (not a finished game by the rules)"
        head[i].markdown(MC.html("Game %d" % game["game_no"], "%d-%d" % tuple(game["score"]),
                                 "🎯", available=True,
                                 caption=(names.get(game["winner"]) or "") + flag),
                         unsafe_allow_html=True)
    if g["current"] and not g["current"]["finished"]:
        head[-1].markdown(MC.html("Game %d (in play)" % g["current"]["game_no"],
                                  "%d-%d" % tuple(g["current"]["score"]), "⏱", available=True),
                          unsafe_allow_html=True)
    st.caption("Score read from the on-screen scoreboard: %d readings, %d accepted board states. "
               "%s" % (doc["readings"]["total"], len(doc["history"]), doc["note"]))

    tiles = st.columns(3)
    for col, (title, key) in zip(tiles, (("Points won", "points_won"), ("Best run", "best_run"),
                                          ("Clutch points (18+)", "clutch_points_won"))):
        col.markdown(MC.html(title, " · ".join("%s %s" % (names[r], data[key][r]) for r in rows),
                             "📊", available=True), unsafe_allow_html=True)
    st.caption(data["clutch_rule"])

    for game_no, series in sorted(data["progression"].items()):
        _worm(game_no, rows, names, series)

    st.markdown("<div class='bd-section'>Rally length win rates</div>", unsafe_allow_html=True)
    length = data["rally_length"]
    if isinstance(length, dict) and length.get("state") == MV.UNSUPPORTED:
        st.info(length["reason"])
    else:
        table = []
        for bucket, _, _ in MV.LENGTH_BUCKETS:
            row = {"length": bucket}
            for r in rows:
                b = length[r][bucket]
                row[names[r]] = ("%d of %d" % (b["won"], b["played"])) if b["played"] else "-"
            table.append(row)
        st.dataframe(table, width="stretch", hide_index=True)
        st.caption("%s. %d of %d settled points matched a detected rally."
                   % (data["rally_length_rule"], data["aligned_rallies"],
                      len(data["rally_winners"])))

    st.markdown("<div class='bd-section'>Every settled point</div>", unsafe_allow_html=True)
    st.dataframe([{"game": w["game_no"], "score after": "%d-%d" % tuple(w["score_after"]),
                   "winner": names[w["winner"]], "board changed at (s)": w["timestamp"],
                   "rally": w.get("rally_ref") or "-",
                   "board lag (s)": w.get("board_lag_s")} for w in data["rally_winners"]],
                 width="stretch", hide_index=True)

    ends = data.get("ends") or {}
    if ends.get("changes"):
        st.markdown("<div class='bd-section'>Ends</div>", unsafe_allow_html=True)
        st.dataframe([{"at (s)": c["timestamp"], "why": c["reason"],
                       **{names[r]: v for r, v in c["ends_after"].items()}}
                      for c in ends["changes"]], width="stretch", hide_index=True)
        if ends.get("note"):
            st.caption(ends["note"])
    for key, title in (("winners_and_errors_by_shot", "Winners and errors by shot"),
                       ("serve_and_receive", "Serve and receive")):
        st.caption("**%s:** not available. %s" % (title, data[key]["reason"]))
    if data["flagged_events"]:
        with st.expander("%d board changes were flagged and not counted"
                         % len(data["flagged_events"])):
            st.dataframe([{"at (s)": e["timestamp"], "kind": e["kind"],
                           "why": e.get("reason") or e.get("flag"),
                           "before": e.get("before"), "after": e.get("after")}
                          for e in data["flagged_events"]], width="stretch", hide_index=True)
