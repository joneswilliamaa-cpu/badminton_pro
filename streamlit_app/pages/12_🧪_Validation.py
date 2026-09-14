"""
🔬 Validation — why nothing in this system is validated.

Required by the brief's validation section. Blockers are shown in full: a blocker a user
cannot see is a blocker they will assume does not exist, and this page exists so that no
one has to go looking for the reason a number is unvalidated.
"""
from __future__ import annotations

import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import evidence_service as EV                # noqa: E402
from streamlit_app.ui import components as C                             # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                    # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.ui import tables as TB                                # noqa: E402

# The blockers are properties of the system, not of a video, so this page renders with
# or without a loaded analysis.
SHELL.setup("Validation", "🧪", analysis_required=False)
C.inject_css()

st.title("🧪 Validation")


def _load(name):
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


decision = _load("FULL_STACK_PRODUCTION_DECISION.json")
sessions = _load("SESSION_REGISTRY.json")
reviewers = _load("REVIEWER_REGISTRY.json")
corpus = _load("HUMAN_GROUND_TRUTH_CORPUS.json")
agreement = _load("INTER_REVIEWER_AGREEMENT.json")
adjud = _load("ADJUDICATION_RECORD.json")
leakage = _load("FOOTAGE_LEAKAGE_AUDIT.json")
split = _load("EVALUATION_SPLIT_MANIFEST.json")
policy = _load("EVALUATION_POLICY.json")
lock = _load("EVALUATION_POLICY_LOCK.json")
frozen = _load("FROZEN_EVALUATION_ACCESS_LOG.json")

cond = decision.get("success_conditions") or {}
met = sum(1 for c in cond.values() if c.get("met"))

C.banner(f"<b>{decision.get('overall', 'REFUSED_INSUFFICIENT_EVIDENCE')}</b> — "
         f"{len(cond) - met} of {len(cond)} conditions unmet."
         f"<br><span class='muted'>{decision.get('refused_is_not_failed', '')}</span>",
         "-bad" if met < len(cond) else "-ok")

st.subheader("Success conditions")
TB.html_table(["Condition", "Required", "Actual", "Met"],
              [[k, f'<span class="muted">{v.get("required")}</span>',
                str(v.get("actual")),
                SB.badge("VALIDATED" if v.get("met") else "BLOCKED")]
               for k, v in cond.items()])

a, b = st.columns(2)

with a:
    st.subheader("Ground truth")
    g = st.columns(2)
    g[0].metric("Human reviewers",
                EV.render_value(reviewers.get("independent_human_reviewers"),
                                "MEASURED" if reviewers else "NOT_MEASURED"))
    g[1].metric("Annotations",
                EV.render_value(corpus.get("total_annotations"),
                                "MEASURED" if corpus else "NOT_MEASURED"))
    st.markdown("**Ground truth** " + SB.badge(corpus.get("state", "MISSING")),
                unsafe_allow_html=True)
    st.caption(corpus.get("why_this_cannot_be_synthesised", ""))

    st.subheader("Agreement and adjudication")
    dom = agreement.get("domains") or {}
    TB.html_table(["Domain", "Agreement"],
                  [[k, SB.badge(v.get("state", "NOT_MEASURED"))]
                   for k, v in dom.items()] or [["—", SB.badge("NOT_MEASURED")]])
    st.markdown("**Adjudication** " + SB.badge(adjud.get("state", "NOT_MEASURED")),
                unsafe_allow_html=True)
    st.caption("Inter-reviewer agreement measures how well two people agree about what is "
               "in the footage. It is not, and never becomes, a measure of how often the "
               "model is right.")

with b:
    st.subheader("Dataset and provenance")
    summ = sessions.get("summary") or {}
    ind = sessions.get("independence") or {}
    d = st.columns(2)
    d[0].metric("Sessions registered",
                EV.render_value(summ.get("sessions_registered"),
                                "MEASURED" if summ else "NOT_MEASURED"))
    d[1].metric("Clips registered",
                EV.render_value(summ.get("clips_registered"),
                                "MEASURED" if summ else "NOT_MEASURED"))
    st.metric("Frozen-eligible independent sessions",
              f"{ind.get('frozen_eligible_sessions', 0)} / "
              f"{ind.get('minimum_required', 3)}")
    st.caption(summ.get("clip_vs_session_note",
                        "clips cut from one recording are not independent samples."))
    if ind.get("blocker"):
        st.warning(ind["blocker"])

    st.subheader("Leakage")
    counts = leakage.get("counts") or {}
    l = st.columns(3)
    l[0].metric("Blocking", EV.render_value(counts.get("BLOCKING"),
                                            "MEASURED" if counts else "NOT_MEASURED"))
    l[1].metric("Unverified", EV.render_value(counts.get("UNVERIFIED"),
                                              "MEASURED" if counts else "NOT_MEASURED"))
    l[2].markdown("**Independent**<br>"
                  + SB.badge("VALIDATED" if leakage.get("independent") else "BLOCKED"),
                  unsafe_allow_html=True)
    if leakage.get("why_not_independent"):
        st.caption(leakage["why_not_independent"])

st.divider()
st.subheader("Split, policy and frozen evaluation")
p = st.columns(4)
p[0].markdown("**Split**<br>" + SB.badge(split.get("status", "NOT_MEASURED")),
              unsafe_allow_html=True)
p[1].markdown("**Policy approved**<br>"
              + SB.badge("VALIDATED" if policy.get("approved") else "BLOCKED"),
              unsafe_allow_html=True)
p[2].markdown("**Policy locked**<br>"
              + SB.badge("VALIDATED" if lock.get("locked") else "BLOCKED"),
              unsafe_allow_html=True)
p[3].metric("Frozen budget",
            f"{frozen.get('access_count', 0)}/{frozen.get('budget', 1)} spent")

if split.get("blockers"):
    with st.expander(f"Split blockers — {len(split['blockers'])}"):
        for x in split["blockers"]:
            st.markdown(f"- {x}")
if frozen.get("failed_preconditions"):
    with st.expander(f"Frozen preconditions failed — "
                     f"{len(frozen['failed_preconditions'])}"):
        for x in frozen["failed_preconditions"]:
            st.markdown(f"- `{x}`")
        st.caption(frozen.get("refusal_costs_nothing", ""))

st.subheader("Promotion")
comps = decision.get("components") or {}
promoted = [k for k, v in comps.items() if v.get("promotion_status") == "PROMOTED"]
st.markdown("**Promotion status** " + SB.badge("BLOCKED" if not promoted else "VALIDATED"),
            unsafe_allow_html=True)
TB.html_table(["Component", "Evidence", "Promotion", "Blocker"],
              [[k, SB.badge(v.get("evidence_status")),
                SB.badge(v.get("promotion_status")),
                f'<span class="muted">{(v.get("blocker") or "")[:70]}</span>']
               for k, v in comps.items()])

st.subheader("What is blocked, and why it cannot be engineered away")
for x in decision.get("blockers_remaining") or []:
    st.markdown(f"- {x}")
st.caption("The dashboard cannot resolve any of these. It cannot register a reviewer, "
           "approve a threshold, or open the frozen set — those are backend operations "
           "with their own evidence requirements.")
