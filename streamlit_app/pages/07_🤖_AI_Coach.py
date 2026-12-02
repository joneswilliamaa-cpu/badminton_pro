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
from streamlit_app.services import comparability as CP                      # noqa: E402
from streamlit_app.services import conversation_service as CV               # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE                # noqa: E402
from streamlit_app.services import display_service as DS                    # noqa: E402
from streamlit_app.services import evidence_service as EV                   # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import llm_service as LS                        # noqa: E402
from streamlit_app.services import match_analytics_service as MAS           # noqa: E402
from streamlit_app.services import measurement_quality as MQ                # noqa: E402
from streamlit_app.services import narration_service as NS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_display_service as PDS            # noqa: E402
from streamlit_app.services import player_reference as PR                   # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR         # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                       # noqa: E402
from streamlit_app.ui import player_selector as SELECT                      # noqa: E402
from streamlit_app.services import visual_descriptor as VD                  # noqa: E402
from streamlit_app.ui import components as C                                # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402
from streamlit_app.ui import status_badges as SB                            # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

analysis = SHELL.setup("AI Coach", "🤖")
if analysis is None:
    st.stop()

st.title("🤖 AI Badminton Coach")

@st.cache_resource(show_spinner=False)
def _narration_model():
    """Verified once per process: re-verifying a 1.5B model on every rerun is a stall."""
    return LS.verify_instruct_model()


coach_model = AC.model_state()
model = _narration_model()
head = st.columns([3, 2, 4])
head[0].markdown(f"**Model**<br>{SAFE.text(AC.DECLARED_MODEL)}", unsafe_allow_html=True)
head[1].markdown("**Status**<br>" + SB.badge(
    "READY" if coach_model["ready"] else coach_model["status"]),
    unsafe_allow_html=True)
head[2].caption("There is no fallback model. If Qwen2.5-1.5B-Instruct is unavailable "
                "the rewrite is absent, never written by something else. The "
                "measurements are the answer; the model only rephrases them, and never "
                "changes a number.")

if not model.get("available"):
    st.warning("⚠️ Qwen2.5-1.5B-Instruct is unavailable. The measurements, charts and "
               "coaching answers below continue to work: they are computed from "
               "evidence, not generated.")

key = DSTATE.cache_key(analysis)   # video-scoped: see dashboard_state.cache_key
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

# Display names, from the ONE label service. This page used to build its own labels from
# the appearance ladder, so a name typed on the Players screen never reached the Coach:
# the same track was "Aarav" there and "Yellow Shirt" here, in the same session.
player_labels = PDS.resolve_all(analysis, list(by_track), records)
labels = {track: entry["label"] for track, entry in player_labels.items()}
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
    # ---- who the QUESTION names, before who the dropdown happens to show.
    #
    # Somebody who types "How did Aarav perform?" is asking about Aarav. Answering about
    # whoever the selector was left on would produce a correct paragraph about the wrong
    # player, headed by the right name — the one error a reader cannot catch. When the
    # question names two players who are both in this video, they are the pair compared.
    resolution = PRR.resolve(question, analysis, player_labels=player_labels,
                             appearance_records=records, frames=frames,
                             bundles=bundles)
    if resolution["needs_selection"]:
        # No model call, and no report. The candidates are shown and the person picks;
        # picking for them would attach real measurements to a guess.
        #
        # The AMBIGUOUS REFERENCE is handed to the selector, not the whole question:
        # "How did Aarav perform?" is not a description of anybody, so passing the
        # sentence would resolve to nothing and the reader would be told their question
        # made no sense instead of being asked which Aarav they meant.
        SELECT.resolve_description(analysis,
                                   resolution["selection_required"][0]["reference"],
                                   bundles, frames, records, key="coach_amb")
        st.stop()

    named = [entry["track_id"] for entry in resolution["references"]]
    if named:
        first = labels[named[0]]
        bundle_a = by_track[named[0]]
        if len(named) > 1:
            second = labels[named[1]]
            bundle_b = by_track[named[1]]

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

# ==================================================================== advanced
st.divider()
with st.expander("🔬 Advanced Details", expanded=False):
    st.markdown("**Model identity**")
    st.json(coach_model)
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

# ==================================================================== ask & verify
# The coach above answers from the deterministic insight engine. This section answers
# the same kind of question through the narration service and shows the audit trail:
# what the validators did, on this turn, to whatever the model wrote.
st.divider()
st.markdown("## 💬 Ask & verify")
st.caption("Ask about the players or the match. A follow-up such as “why?” or "
           "“compare them” keeps the previous subject.")

developer_mode = st.toggle(
    "Developer Mode", value=False, key="ai_dev_mode",
    help="Show intent, entity resolution, evidence ids, validation results, model "
         "diagnostics and the rejected response. Off by default: this is audit "
         "information, not an answer.")
# The sidebar's global Developer mode switch turns the same detail on everywhere.
developer_mode = developer_mode or bool(st.session_state.get("developer_mode"))

history = st.session_state.get("ai_history") or CV.new_history()
identity = IDS.identity_records(analysis) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _match_cells(cache_key: str, session_id: str):
    return MAS.evidence_summary(
        MAS.match_bundle(analysis, PS.frame_records(session_id), identity,
                         st.session_state.get("video_metadata")))["all_cells"]


match_cells = _match_cells(key["key"], analysis.get("session_id"))

if st.button("Clear conversation", key="ai_clear"):
    st.session_state["ai_history"] = CV.new_history()
    st.rerun()

for turn in history:
    with st.chat_message("user"):
        st.markdown(turn["question"])
    with st.chat_message("assistant"):
        if turn.get("answer"):
            st.markdown(turn["answer"])
        else:
            st.caption(turn.get("message") or "Not answered.")

asked_here = st.chat_input("Ask about players or the match…")

if asked_here:
    with st.chat_message("user"):
        st.markdown(asked_here)

    with st.chat_message("assistant"):
        with st.spinner("Checking the measurements…"):
            res = NS.answer(asked_here, bundles, match_cells, identity, history)

        r = res["answer"]
        v = res["validation"]

        # ------------------------------------------------------ 1. the answer
        # `safe_to_display` is computed by the validator, not here. The page shows
        # `r["text"]`, which the service leaves as None unless every gate passed. When it
        # did not, the measurements are stated instead: the reader is never handed an
        # error in place of an answer that already existed.
        if r.get("shown") and r.get("safe_to_display", True):
            st.markdown(r["text"])
        elif r["state"] in ("UNSUPPORTED_CLAIM", "UNGROUNDED_NUMERIC_CLAIM",
                            "UNCITED_CLAIM", "REJECTED", "MODEL_ABSENT"):
            grounded = AC.build_insights(AC.MOVEMENT_COACH,
                                         [{"label": first,
                                           "track_id": track_of[first]}],
                                         [bundle_a])
            for sentence in grounded["text"].split("\n"):
                if sentence.strip():
                    st.markdown(sentence)
            st.caption("Stated directly from the measurements. " + (r.get("why") or ""))
        else:
            st.info(r.get("message")
                    or "This question cannot be answered from the available evidence.")
            if r.get("candidates"):
                st.caption("Candidates: " + ", ".join(str(c) for c in r["candidates"]))

        # A comparison is computed from the evidence rather than generated, so the table
        # behind the sentences is shown with it.
        if res.get("comparison"):
            with st.expander("Comparison table", expanded=True):
                RV.comparison_report(res["comparison"])

        # ------------------------------------------------------ 2. charts
        renderable = [s for s in res["charts"] if s.get("points")]
        if renderable:
            st.markdown("#### 📊 Supporting charts")
            chart_grid = st.columns(2)
            for i, series in enumerate(renderable):
                with chart_grid[i % 2]:
                    IC.bar(series, height=260, key_suffix=f"ai{i}")

        # ------------------------------------------------------ 3. player details
        ids = set((v.get("entity") or {}).get("player_ids") or [])
        focus = [b for b in bundles if b["player_id"] in ids] or bundles
        if focus:
            with st.expander("👤 Player details", expanded=False):
                for b in focus:
                    st.markdown(f"##### {(b.get('name') or {}).get('display')}")
                    for card_key, _g, _m, _l in PPS.CARD_METRICS:
                        cell = (b.get("cells") or {}).get(card_key)
                        if not cell:
                            continue
                        detail = st.columns([3, 2, 3])
                        detail[0].markdown(
                            f"**{cell.get('label') or cell.get('metric_name')}**")
                        detail[1].markdown(DS.display_value(cell))
                        detail[2].markdown(SB.badge(cell.get("evidence_status")),
                                           unsafe_allow_html=True)
                    st.divider()

        # ------------------------------------------------------ 4. limitations
        if res["limitations"]:
            with st.expander("⚠️ Limitations", expanded=False):
                for line in res["limitations"]:
                    st.markdown(f"- {line}")

        # ------------------------------------------------------ 5. evidence
        if res["evidence"]:
            with st.expander("🔎 Evidence", expanded=False):
                st.caption("The measurements this answer was checked against, "
                           "unrounded, with their provenance.")
                for cell in res["evidence"][:60]:
                    audit = st.columns([3, 2, 3])
                    audit[0].markdown(
                        f"**{cell.get('label') or cell.get('metric_name')}**")
                    audit[1].markdown(
                        f"<span class='cell'>{SAFE.text(DS.exact_value(cell))}</span>",
                        unsafe_allow_html=True)
                    audit[2].markdown(SB.badge(cell.get("evidence_status")),
                                      unsafe_allow_html=True)
                    audit[0].caption(f"`{cell.get('evidence_id')}`")
                    provenance = cell.get("provenance") or {}
                    audit[1].caption(str(provenance.get("component")
                                         or cell.get("source") or "—"))
                    audit[2].caption(str(cell.get("source_frames")
                                         or cell.get("source_frame_range") or "—"))

        # ------------------------------------------------------ 6. validation
        if developer_mode:
            with st.expander("🔬 Validation details", expanded=False):
                st.caption("Grounded analysis of this turn: what the validators did, "
                           "computed from evidence, not generated.")
                st.markdown("**Intent**")
                st.json(v.get("intent") or {})
                st.markdown("**Entity resolution**")
                st.json(v.get("entity") or {})
                st.markdown("**Conversation context**")
                st.json(res.get("context") or {})

                counted = st.columns(3)
                counted[0].metric("Prompt cells",
                                  EV.render_value(v.get("prompt_cells"), "MEASURED"))
                counted[1].metric("Permitted cells",
                                  EV.render_value(v.get("permitted_cells"), "MEASURED"))
                counted[2].metric("Prompt version", str(res.get("prompt_version")))
                st.caption("Evidence bundle digest: "
                           f"`{v.get('evidence_bundle_digest')}`")

                st.markdown("**Model narration — identity**")
                nar = v.get("narration") or {}
                if nar.get("is_the_declared_model"):
                    st.caption("Is the declared model: yes — "
                               f"{nar.get('model_identity')}.")
                elif nar:
                    st.warning("This is NOT the declared model. Answer produced by "
                               f"{nar.get('model_identity')!r}.")
                st.json(v.get("model") or {})

                if nar:
                    st.markdown("**Unsupported claim checks**")
                    st.json(nar.get("forbidden_claims") or [])
                    st.markdown("**Numeric and metric-attribution checks**")
                    num = nar.get("numeric") or {}
                    st.json({"ok": num.get("ok"),
                             "numerals_found": num.get("numerals_found"),
                             "ungrounded": num.get("ungrounded"),
                             "misattributed": num.get("misattributed")})
                    st.markdown("**Citations traced by the validator**")
                    st.json(nar.get("evidence_ids_traced_by_validator") or [])
                    st.caption(f"safe_to_display: {nar.get('safe_to_display')}")
                    if nar.get("rejected_text"):
                        st.markdown("**Rejected response** — never shown to users")
                        st.code(nar["rejected_text"])

    st.session_state["ai_history"] = CV.record(history, {
        "question": asked_here,
        "answer": r.get("text"),
        "message": r.get("message") or r.get("why"),
        "state": r.get("state"),
        "resolved_subject": res.get("subject"),
    })

C.not_validated_notice()
