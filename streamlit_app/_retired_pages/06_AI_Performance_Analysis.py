"""
🤖 AI Performance Analysis — the conversational reading view.

ORDER ON SCREEN: answer, charts, player details, limitations, evidence, validation.

The page renders `narration_service.answer()` and decides nothing about safety. An
unverified model response is never placed in `answer.text`, so there is no branch here
that could show one by mistake.

WHAT MOVED, AND WHAT DID NOT
    Intent, entity resolution, evidence ids, numeric grounding and the rejected response
    are all still produced, on every turn, by the same validators as before. They moved
    behind Developer Mode, which is OFF by default. Hiding the machinery is a
    presentation decision; the machinery still runs, and a response that fails any gate
    is still discarded whole rather than edited.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import cache_service as CS                    # noqa: E402
from streamlit_app.services import conversation_service as CV             # noqa: E402
from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.services import identity_service as IDS                # noqa: E402
from streamlit_app.services import llm_service as LS                      # noqa: E402
from streamlit_app.services import match_analytics_service as MAS         # noqa: E402
from streamlit_app.services import narration_service as NS                # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.services import session_service as SS                  # noqa: E402
from streamlit_app.ui import components as C                              # noqa: E402
from streamlit_app.ui import interactive_charts as IC                     # noqa: E402
from streamlit_app.ui import player_view as PV                            # noqa: E402
from streamlit_app.ui import report_view as RV                            # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402

st.set_page_config(page_title="AI Performance Analysis", page_icon="🤖",
                   layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

# ==================================================================== sidebar
with st.sidebar:
    st.markdown("### AI analysis")
    developer_mode = st.toggle(
        "Developer Mode", value=False, key="ai_dev_mode",
        help="Show intent, entity resolution, evidence ids, validation results, model "
             "diagnostics and the rejected response. Off by default: this is audit "
             "information, not an answer.")
    if st.button("Clear conversation", key="ai_clear", width="stretch"):
        st.session_state["ai_history"] = CV.new_history()
        st.rerun()

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)
identity = IDS.identity_records(analysis) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _data(cache_key: str, session_id: str):
    records = PS.frame_records(session_id)
    bundles = PPS.all_bundles(analysis, identity)
    match = MAS.match_bundle(analysis, records, identity,
                             st.session_state.get("video_metadata"))
    return bundles, MAS.evidence_summary(match)["all_cells"]


bundles, match_cells = _data(key["key"], analysis.get("session_id"))
model = LS.verify_instruct_model()
history = st.session_state.get("ai_history") or CV.new_history()

# ==================================================================== header
st.title("🤖 AI Performance Analysis")
h = st.columns([2, 2, 4])
h[0].markdown("**Model**<br>Qwen2.5-1.5B-Instruct", unsafe_allow_html=True)
h[1].markdown("**Status**<br>"
              + SB.badge("READY" if model.get("available")
                         else model.get("state", "MODEL_ABSENT")),
              unsafe_allow_html=True)
h[2].caption("There is no fallback model. If Qwen2.5-1.5B-Instruct is unavailable the "
             "answer is absent, never written by something else. Refused in its place: "
             + ", ".join(model.get("refused_models") or []) + ".")

if not model.get("available"):
    st.warning("⚠️ Qwen2.5-1.5B-Instruct is unavailable. The charts and analytics below "
               "continue to work: they are computed from evidence, not generated.")

# ==================================================================== ask
st.caption("Ask about the players or the match. A follow-up such as “why?” or "
           "“compare them” keeps the previous subject.")
SUGGESTIONS = ("What is the performance of the players?",
               "Compare Track 1 and Track 2.",
               "What is Track 2's average speed?",
               "Give me a match analysis.")
cols = st.columns(len(SUGGESTIONS))
picked = None
for i, (col, s) in enumerate(zip(cols, SUGGESTIONS)):
    if col.button(s, key=f"ai_sug_{i}", width="stretch"):
        picked = s

for turn in history:
    with st.chat_message("user"):
        st.markdown(turn["question"])
    with st.chat_message("assistant"):
        if turn.get("answer"):
            st.markdown(turn["answer"])
        else:
            st.caption(turn.get("message") or "Not answered.")

question = st.chat_input("Ask about players or the match…") or picked

if question:
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("🤖 Qwen2.5-1.5B-Instruct is analyzing…"):
            res = NS.answer(question, bundles, match_cells, identity, history)

        r = res["answer"]
        v = res["validation"]

        # ------------------------------------------------------ 1. the answer
        # `safe_to_display` is computed by the validator, not here. The page shows
        # `r["text"]`, which the service leaves as None unless every gate passed.
        if r.get("shown") and r.get("safe_to_display", True):
            st.markdown(r["text"])
        elif r["state"] in ("UNSUPPORTED_CLAIM", "UNGROUNDED_NUMERIC_CLAIM",
                            "UNCITED_CLAIM", "REJECTED"):
            st.warning("⚠️ The AI response could not be verified against the available "
                       "evidence.")
            st.caption(r.get("why", ""))
            if not developer_mode:
                st.caption("Turn on Developer Mode in the sidebar to see the rejected "
                           "response and which check refused it.")
        elif r["state"] == "MODEL_ABSENT":
            st.warning("⚠️ " + r["message"])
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
            grid = st.columns(2)
            for i, series in enumerate(renderable):
                with grid[i % 2]:
                    IC.bar(series, height=260, key_suffix=f"ai{i}")

        # ------------------------------------------------------ 3. player details
        ids = set((v.get("entity") or {}).get("player_ids") or [])
        focus = [b for b in bundles if b["player_id"] in ids] or bundles
        if focus:
            with st.expander("👤 Player details", expanded=False):
                for b in focus:
                    st.markdown(f"##### {(b.get('name') or {}).get('display')}")
                    for k, _g, _m, _l in PPS.CARD_METRICS:
                        cell = (b.get("cells") or {}).get(k)
                        if not cell:
                            continue
                        d1, d2, d3 = st.columns([3, 2, 3])
                        d1.markdown(f"**{cell.get('label') or cell.get('metric_name')}**")
                        d2.markdown(DS.display_value(cell))
                        d3.markdown(SB.badge(cell.get("evidence_status")),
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
                st.caption("The measurements this answer was checked against, unrounded, "
                           "with their provenance.")
                for cell in res["evidence"][:60]:
                    e1, e2, e3 = st.columns([3, 2, 3])
                    e1.markdown(f"**{cell.get('label') or cell.get('metric_name')}**")
                    e2.markdown(f"<span class='cell'>{DS.exact_value(cell)}</span>",
                                unsafe_allow_html=True)
                    e3.markdown(SB.badge(cell.get("evidence_status")),
                                unsafe_allow_html=True)
                    e1.caption(f"`{cell.get('evidence_id')}`")
                    prov = cell.get("provenance") or {}
                    e2.caption(str(prov.get("component") or cell.get("source") or "—"))
                    e3.caption(str(cell.get("source_frames")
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

                m = st.columns(3)
                m[0].metric("Prompt cells",
                            EV.render_value(v.get("prompt_cells"), "MEASURED"))
                m[1].metric("Permitted cells",
                            EV.render_value(v.get("permitted_cells"), "MEASURED"))
                m[2].metric("Prompt version", str(res.get("prompt_version")))
                st.caption("Evidence bundle digest: "
                           f"`{v.get('evidence_bundle_digest')}`")

                st.markdown("**Model narration — identity**")
                nar = v.get("narration") or {}
                identity_ok = nar.get("is_the_declared_model")
                if identity_ok:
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
                    st.caption("safe_to_display: "
                               f"{nar.get('safe_to_display')}")
                    if nar.get("rejected_text"):
                        st.markdown("**Rejected response** — never shown to users")
                        st.code(nar["rejected_text"])

    st.session_state["ai_history"] = CV.record(history, {
        "question": question,
        "answer": r.get("text"),
        "message": r.get("message") or r.get("why"),
        "state": r.get("state"),
        "resolved_subject": res.get("subject"),
    })

C.not_validated_notice()
