"""
🤖 AI Coach — a chat over the measurements in this video.

THE READER NEVER SEES A VERIFICATION ERROR
    `ai_coach.coach()` produces the deterministic answer first and offers it to
    Qwen2.5-1.5B-Instruct for a rewrite. If the rewrite adds a number, drops one, changes
    a unit, names a player who is not in the evidence, or makes an ability claim, the
    service returns the deterministic sentences instead.

    This view renders `response["sentences"]` on every path, so it cannot tell those
    cases apart — which is the point. There is no branch here that could print "the AI
    response could not be verified", because there is no branch here that inspects the
    validator at all.

THE MODEL IS ONE MODEL
    Qwen2.5-1.5B-Instruct, verified by digest. When it is absent the answer is the
    deterministic report and the chat keeps working; nothing else is ever substituted.
"""
from __future__ import annotations

import html
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                         # noqa: E402
from streamlit_app.services import comparability as CP                    # noqa: E402
from streamlit_app.services import measurement_quality as MQ              # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR       # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.dashboard import state as ST                           # noqa: E402
from streamlit_app.dashboard.charts import comparison_chart as CC         # noqa: E402
from streamlit_app.dashboard.charts import court_heatmap as CT            # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402
from streamlit_app.dashboard.components import insight_card as IN         # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

MAX_TURNS = 12


def _history():
    return st.session_state.get(ST.CHAT) or []


def _remember(turn, ctx) -> None:
    ST.set_value(ST.CHAT, (_history() + [turn])[-MAX_TURNS:], ctx["analysis"])


def _resolve(ctx, question):
    """
    Which player the question is about, from the ONE reference resolver.

    This view used to call `player_reference.resolve` directly, which made it a second
    place that decided who a description meant — and two resolvers eventually disagree.
    It now defers to `player_reference_resolver`, which knows names and default labels
    as well as appearance, and which returns AMBIGUOUS rather than choosing.
    """
    outcome = PRR.resolve(question, ctx["analysis"], player_labels=ctx["player_labels"],
                          appearance_records=ctx["records"], frames=ctx["frames"],
                          bundles=ctx["bundles"])
    if outcome["needs_selection"]:
        return None, outcome["selection_required"][0]["message"]
    if outcome["players"]:
        return outcome["players"][0]["track_id"], None
    return None, None


def _answer(ctx, question, track_a, track_b):
    """One turn through the existing coach service. No prompt is built here."""
    bundles = ctx["bundles"]
    bundle_a = ST.bundle_for(ctx, track_a)
    label_a = ST.label_for(ctx, track_a)
    players = [{"label": label_a, "track_id": track_a}]
    chosen = [bundle_a]
    comparison = comparability = None

    bundle_b = ST.bundle_for(ctx, track_b) if track_b else None
    if bundle_b is not None and bundle_b is not bundle_a:
        label_b = ST.label_for(ctx, track_b)
        players.append({"label": label_b, "track_id": track_b})
        chosen.append(bundle_b)
        metric = RS.metric_from_question(question)
        comparability = CP.compare(bundle_a, bundle_b, metric)
        comparison = AC.comparison_block(RS.comparison(bundle_a, bundle_b), metric,
                                         comparability, label_a, label_b)
        if comparison is not None:
            comparison["card_key"] = metric

    # One position per player in the answer. Before round 004 only the first player's was
    # looked up, so a two-player court question said "not available" for the second player
    # beside that player's measured coverage (finding O20).
    positions = {}
    for player in players:
        position = ST.position_for(ctx, player["track_id"])
        if position:
            positions[player["label"]] = position

    # The SAME cached contact/stroke/rally result the other production pages render,
    # via the shared accessor rather than a second `CSS.analyse` call. A question about
    # how many smashes were played must get the number Contact & Stroke is showing.
    from streamlit_app.dashboard.views import contact_stroke as CS
    return AC.coach(question, players, chosen, comparison, comparability,
                    MQ.policy_state(), positions, bundles, ctx["analysis"],
                    events_result=CS.result_for(ctx))


def _render_turn(ctx, turn) -> None:
    # The question is typed by the user and the sentences may carry model text: both are
    # ESCAPED, because st.markdown(unsafe_allow_html=True) is not sanitised by Streamlit
    # (tests/test_chat_html_escaping.py).
    st.markdown(
        f"<div class='bd-msg user'><div class='who'>👤</div>"
        f"<div class='body'>{html.escape(str(turn['question']))}</div></div>",
        unsafe_allow_html=True)
    body = "".join(f"<p style='margin:0 0 8px'>{html.escape(str(s))}</p>"
                   for s in turn.get("sentences") or [])
    st.markdown(
        f"<div class='bd-msg'><div class='who'>🤖</div>"
        f"<div class='body'>{body}</div></div>",
        unsafe_allow_html=True)
    if turn.get("chart"):
        if st.button(turn["chart"]["label"], key=f"chart_{turn['id']}"):
            ST.set_value("bd_chat_chart", turn["id"], ctx["analysis"])
        if st.session_state.get("bd_chat_chart") == turn["id"]:
            action = turn["chart"]["action"]
            if action.get("action") == AC.charts.HIGHLIGHT_COURT:
                CT.render(ctx["frames"], ctx["bundles"], "Heatmap",
                          key=f"chat{turn['id']}")
            else:
                CC.panel(ctx["bundles"], action.get("metric") or "movement_distance",
                         ctx["index"], key=f"chat{turn['id']}")
            st.caption(action.get("values_unchanged", ""))


def render(ctx) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return
    bundles = ctx["bundles"]
    if not bundles:
        ES.no_players()
        return

    model = AC.model_state()
    st.markdown(
        f"<span class='bd-pill{'' if model['ready'] else ' mute'}'>"
        f"{'🟢' if model['ready'] else '⚪'} {SAFE.text(AC.DECLARED_MODEL)}</span> "
        f"<span class='bd-note'>Answers are computed from the measurements in this "
        f"video. The model only rephrases them.</span>", unsafe_allow_html=True)
    IN.limitations(IN.standard_limitations())

    # ------------------------------------------------------------ who
    picker = st.columns(2)
    labels = list(ctx["tracks"])
    subject = picker[0].selectbox("About", labels, key="coach_a")
    against = picker[1].selectbox("Compare with (optional)", ["—"] + labels,
                                  key="coach_b")
    track_a = ctx["tracks"][subject]
    track_b = ctx["tracks"][against] if against != "—" else None

    # ------------------------------------------------------------ suggestions
    st.markdown("<div class='bd-section'>Suggested questions</div>",
                unsafe_allow_html=True)
    suggestions = AC.suggest_questions(
        subject, ST.bundle_for(ctx, track_a),
        comparable_with=(against if against != "—" else None),
        appearance_label=(subject if "Shirt" in subject else None))
    asked = None
    for start in range(0, min(len(suggestions), 6), 3):
        row = st.columns(3)
        for column, item in zip(row, suggestions[start:start + 3]):
            if column.button(f"{item['icon']} {item['question']}",
                             key=f"sug_{abs(hash(item['question']))}",
                             width="stretch"):
                asked = item["question"]

    # ------------------------------------------------------------ history
    st.markdown("<div class='bd-section'>Conversation</div>", unsafe_allow_html=True)
    history = _history()
    if not history:
        st.markdown("<span class='bd-note'>Ask a question, or press one of the "
                    "suggestions above.</span>", unsafe_allow_html=True)
    for turn in history:
        _render_turn(ctx, turn)

    typed = st.chat_input("Ask about the players or the match…")
    question = asked or typed
    if not question:
        return

    resolved, ambiguity = _resolve(ctx, question)
    if ambiguity:
        # Stated as an answer, not as an error: the reader is told what the footage
        # cannot settle and which players it could mean.
        _remember({"id": len(history), "question": question,
                   "sentences": [ambiguity,
                                 "Choose the player above and ask again."]}, ctx)
        st.rerun()

    with st.spinner("Reading the measurements…"):
        result = _answer(ctx, question, resolved or track_a, track_b)

    response = result["response"]
    action = result.get("chart_action")
    _remember({
        "id": len(history),
        "question": question,
        "sentences": response.get("sentences") or [],
        "chart": ({"label": AC.chart_button_label(action), "action": action}
                  if action else None),
    }, ctx)
    st.rerun()
