"""
🤖 AI Coach — measurements explained in plain language.

FACTS FIRST, LANGUAGE SECOND
    The deterministic insight engine produces the answer. The model is offered those
    finished sentences and asked only to join them readably. If the rewrite fails
    validation, the facts it was given are shown - which were already a complete answer.

    That is why this page has no error state for a failed generation. The reader is never
    told the AI could not be verified; they are shown their measurements.

DATA MODE AND COACH MODE READ THE SAME EVIDENCE
    Coach mode may rephrase. It cannot change a number, and the validator enforces that.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                           # noqa: E402
from streamlit_app.services import cache_service as CS                      # noqa: E402
from streamlit_app.services import comparability as CP                      # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import measurement_quality as MQ                # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.services import session_service as SS                    # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.ui import components as C                                # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import player_view as PV                              # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402

st.set_page_config(page_title="AI Coach", page_icon="🤖", layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

st.title("🤖 AI Badminton Coach")

model = AC.model_state()
head = st.columns([3, 2, 4])
head[0].markdown(f"**Model**<br>{AC.DECLARED_MODEL}", unsafe_allow_html=True)
head[1].markdown("**Status**<br>" + SB.badge(
    "READY" if model["ready"] else model["status"]), unsafe_allow_html=True)
head[2].caption("There is no fallback model. The measurements are the answer; the model "
                "only rephrases them, and never changes a number.")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)
records = IDS.identity_records(None) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis), PS.frame_records(session_id)


bundles, frames = _data(key["key"], analysis.get("session_id"))
if not bundles:
    st.info("No players were detected in this video.")
    st.stop()

index = PR.label_index(analysis, records)
by_track = {(b.get("name") or {}).get("track_id"): b for b in bundles}
labels = {t: PR.chart_label(t, index) for t in by_track}
track_of = {v: k for k, v in labels.items()}
quality = MQ.policy_state()

# ==================================================================== select
st.divider()
sel = st.columns([3, 3, 2])
first = sel[0].selectbox("Select player", list(labels.values()), key="coach_a")
second = sel[1].selectbox("Compare with (optional)", ["—"] + list(labels.values()),
                          key="coach_b")
ui_mode = sel[2].radio("Mode", ["🤖 AI Coach", "📊 Data"], key="coach_mode",
                       help="Both read the same evidence. Coach mode may rephrase it; "
                            "it cannot change a number.")

bundle_a = by_track[track_of[first]]
bundle_b = by_track[track_of[second]] if second != "—" else None

# ==================================================================== suggestions
st.markdown("### Suggested questions")
suggestions = AC.suggest_questions(
    first, bundle_a,
    comparable_with=(second if second != "—" else None),
    appearance_label=(first if "Shirt" in first else None))
picked = None
grouped = AC.questions_by_category(suggestions)
for category, items in grouped.items():
    row = st.columns(len(items))
    for col, item in zip(row, items):
        if col.button(f"{item['icon']} {item['question']}",
                      key=f"sug_{abs(hash(item['question']))}", width="stretch"):
            picked = item["question"]

typed = st.text_input("Ask the Coach", key="coach_q",
                      placeholder="How did this player move during the match?")
asked = st.button("Ask", key="coach_ask", type="primary")
question = picked or (typed if asked else None)

if question:
    players = [{"label": first, "track_id": track_of[first]}]
    chosen = [bundle_a]
    comparison = comparability = None

    if bundle_b is not None and bundle_b is not bundle_a:
        players.append({"label": second, "track_id": track_of[second]})
        chosen.append(bundle_b)
        metric = RS.metric_from_question(question)
        comparability = CP.compare(bundle_a, bundle_b, metric)
        comparison = AC.comparison_block(RS.comparison(bundle_a, bundle_b), metric,
                                         comparability, first, second)
        comparison["card_key"] = metric

    positions = {}
    points = VD.points_by_track(frames, [bundle_a]).get(track_of[first]) or []
    if points:
        positions[first] = VD.describe_position(points)

    with st.spinner("Preparing the measured answer…"):
        result = AC.coach(question, players, chosen, comparison, comparability,
                          quality, positions, bundles, analysis,
                          ui_mode=(AC.DATA_MODE if ui_mode.startswith("📊")
                                   else AC.COACH_MODE))
    st.session_state["coach_result"] = result

result = st.session_state.get("coach_result")

if result:
    response = result["response"]

    # ---------------------------------------------------------------- answer card
    st.divider()
    st.markdown("## 🤖 AI Coach")
    st.markdown("---")
    for sentence in response["sentences"]:
        st.markdown(sentence)
    st.markdown("---")

    left, right = st.columns([2, 3])
    with left:
        st.markdown("**📊 Data Used**")
        for card_key in response.get("metrics_used") or []:
            st.markdown(f"✓ {RS.display_name(card_key)}")
        if not response.get("metrics_used"):
            st.caption("No metric-level measurements were used for this answer.")
    with right:
        st.markdown("**⚠ Data Limitations**")
        unavailable = response.get("unavailable") or []
        if unavailable:
            st.markdown("- " + ", ".join(RS.display_name(k) for k in unavailable)
                        + " could not be measured for this track.")
        st.markdown(f"- {AC.NOT_VALIDATED}")
        st.markdown(f"- {AC.NOT_ZERO}")
        st.markdown(f"- {AC.NOT_ABILITY}")

    st.caption(f"Source: {response['source_label']}"
               + (f" — {response['reason_text']}" if response.get("reason_text")
                  else ""))

    # ---------------------------------------------------------------- chart link
    action = result.get("chart_action")
    if action:
        if st.button(AC.chart_button_label(action), key="coach_chart"):
            st.session_state["coach_show_chart"] = True
        st.caption(action["values_unchanged"])

    if st.session_state.get("coach_show_chart") and action:
        metric = action.get("metric") or "movement_distance"
        scope = [bundle_a] + ([bundle_b] if bundle_b is not None else [])
        if action["action"] == AC.charts.HIGHLIGHT_COURT:
            IC.court_heatmap(RS.court_points(frames, scope), key_suffix="coachlink")
        else:
            series = PR.relabel_series(PPS.chart_series(bundles, metric), index,
                                       bundles)
            IC.bar(series, key_suffix="coachlink", highlight=first)
            RV.exclusion_note(series)

# ==================================================================== insight cards
st.divider()
st.markdown(f"## 📊 Insight Cards — {first}")
cards = AC.insight_cards(bundle_a)
for i in range(0, len(cards), 3):
    row = st.columns(min(3, len(cards) - i))
    for col, card in zip(row, cards[i:i + 3]):
        with col:
            st.markdown(f"**{card['icon']} {card['label'].upper()}**")
            st.markdown(f"### {card['value']}")
            st.markdown(SB.badge(card["status"]), unsafe_allow_html=True)
            st.caption(card["shows"])
            st.caption(f"Does not show: {card['does_not_show']}")

# ==================================================================== match insights
st.divider()
st.markdown("## 📈 Match Insights")
for sentence in [f["text"] for f in AC.match_summary(bundles)["facts"]]:
    st.markdown(f"- {sentence}")

# ==================================================================== advanced
st.divider()
with st.expander("🔬 Advanced Details", expanded=False):
    st.markdown("**Model identity**")
    st.json(model)
    st.caption(f"Declared digest: `{AC.DECLARED_DIGEST}` · "
               f"quantization {AC.DECLARED_QUANTIZATION} · fallback REFUSED")
    if result:
        st.markdown("**Coach routing**")
        st.json({"mode": result["mode"], "ui_mode": result.get("ui_mode"),
                 "status": result["status"],
                 "answer_source": result["response"]["source"],
                 "model_used": result["response"]["model_used"],
                 "engine_version": AC.ENGINE_VERSION,
                 "prompt_version": AC.PROMPT_VERSION})
        if result.get("insights"):
            st.markdown("**Deterministic facts** — the answer before any rewrite")
            st.json([f["text"] for f in result["insights"]["facts"]])
        if result.get("validation"):
            st.markdown("**Rewrite validation**")
            st.json({k: v for k, v in result["validation"].items()
                     if k in ("ok", "failures", "added_numbers", "dropped_numbers",
                              "units", "entities", "claims")})
        if result.get("rejected_text"):
            st.markdown("**Rejected rewrite** — never shown to users")
            st.code(result["rejected_text"])

C.not_validated_notice()
