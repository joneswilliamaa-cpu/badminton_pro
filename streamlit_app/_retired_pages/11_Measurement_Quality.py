"""
📊 Measurement Quality — how well each metric was observed, and whether two may be compared.

FOUR DIFFERENT PROPERTIES, SHOWN AS FOUR DIFFERENT THINGS
    Measured, measurement quality, comparable and validated are not grades of the same
    thing, and the page says so at the top. A reader who takes "high quality" for
    "validated" has been misled by the layout, not by the data.

Nothing here writes back into analytics. It reads evidence bundles and reports.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import cache_service as CS                      # noqa: E402
from streamlit_app.services import comparability as CP                      # noqa: E402
from streamlit_app.services import identity_service as IDS                  # noqa: E402
from streamlit_app.services import measurement_quality as MQ                # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import report_service as RS                     # noqa: E402
from streamlit_app.services import session_service as SS                    # noqa: E402
from streamlit_app.ui import components as C                                # noqa: E402
from streamlit_app.ui import interactive_charts as IC                       # noqa: E402
from streamlit_app.ui import player_view as PV                              # noqa: E402
from streamlit_app.ui import report_view as RV                              # noqa: E402

st.set_page_config(page_title="Measurement Quality", page_icon="📊", layout="wide")
SS.init(st.session_state)
PV.css()
RV.css()

st.title("📊 Measurement Quality")

analysis = st.session_state.get("analysis")
if not analysis:
    C.no_analysis_notice()
    st.stop()

key = CS.cache_key(analysis)
identity = IDS.identity_records(analysis) or []


@st.cache_data(ttl=1800, show_spinner=False)
def _bundles(cache_key: str, session_id: str):
    return PPS.all_bundles(analysis, identity)


bundles = _bundles(key["key"], analysis.get("session_id"))
if not bundles:
    st.info("No players were detected in this video.")
    st.stop()

policy = MQ.policy_state()
names = [RS.pretty_name((b.get("name") or {}).get("display")) for b in bundles]
by_name = dict(zip(names, bundles))

# ==================================================================== distinction
st.markdown("#### These are four different things")
cols = st.columns(4)
for col, (term, meaning) in zip(cols, RS.DISTINCTION):
    col.markdown(f"**{term}**")
    col.caption(meaning)
st.info(RS.DISTINCTION_RULE)

# ==================================================================== policy
if not policy["locked"]:
    st.warning(f"**Policy status: {policy['policy_status']} — "
               f"{policy['mode'].replace('_', ' ').lower()}.** "
               "Measurement diagnostics are computed and shown below, but no approved "
               "policy exists to classify them as high, moderate or low.")
    with st.expander("What is missing", expanded=False):
        for problem in policy["problems"]:
            st.markdown(f"- {problem}")
        st.caption(policy["rule"])
        st.caption(policy["not_validation"])
else:
    st.success(f"Policy LOCKED — authority: {policy['authority']} "
               f"(version {policy['version']}).")
    st.caption(policy["not_validation"])

# ==================================================================== per track
st.divider()
st.markdown("## Player Metrics")
who = st.selectbox("Track", names, key="mq_track")
report = RS.quality_table([by_name[who]])["tracks"][0]

head = st.columns([3, 2, 2, 3])
for col, title in zip(head, ("Metric", "Value", "Measurement Status",
                             "Measurement Quality")):
    col.markdown(f"**{title}**")
for row in report["rows"]:
    c = st.columns([3, 2, 2, 3])
    c[0].markdown(row["metric"])
    c[1].markdown(row["value"])
    c[2].markdown(f"`{row['status']}`")
    c[3].markdown(f"{row['display']['glyph']} {row['display']['label']}")
    if row["reasons"]:
        c[3].caption(" • ".join(row["reasons"]))
st.caption(report["disclaimer"])
st.caption(report["not_validation"])

with st.expander("🔎 Measurement diagnostics and evidence", expanded=False):
    st.caption("The measurable properties every quality decision rests on. No quality "
               "reason exists without one of these.")
    for diag in MQ.diagnostics(by_name[who]):
        d = st.columns([3, 2, 2, 3])
        d[0].markdown(diag["display_name"])
        d[1].markdown(diag["display_value"])
        d[2].markdown(f"`{diag['status']}`")
        d[3].caption(f"{diag['direction'].replace('_', ' ').lower()} · "
                     f"`{diag['evidence_id']}`")

# ==================================================================== comparability
st.divider()
st.markdown("## 📊 Comparability")
c1, c2, c3 = st.columns(3)
left = c1.selectbox("First track", names, index=0, key="mq_a")
right = c2.selectbox("Second track", names, index=min(1, len(names) - 1), key="mq_b")
metric_label = c3.selectbox("Metric", [RS.display_name(k) for k in MQ.ASSESSED_METRICS],
                            key="mq_metric")
metric_key = next(k for k in MQ.ASSESSED_METRICS
                  if RS.display_name(k) == metric_label)

if left == right:
    st.info("Select two different tracks to check comparability.")
else:
    result = RS.quality_metric_comparison(by_name[left], by_name[right], metric_key)
    comp = result["comparability"]
    disp = CP.display(comp["status"])

    m = st.columns(2)
    m[0].markdown(f"**{left}**")
    m[0].markdown(comp["a"]["display_value"])
    m[1].markdown(f"**{right}**")
    m[1].markdown(comp["b"]["display_value"])

    st.markdown(f"### {disp['glyph']} {disp['label']}")
    st.caption(disp["meaning"])
    st.markdown("**Why?**")
    for reason in comp["reason"]:
        st.markdown(f"- {reason}")

    if comp.get("conditions"):
        with st.expander("Observation conditions compared", expanded=False):
            for cond in comp["conditions"]:
                cc = st.columns([3, 2, 2, 2])
                cc[0].markdown(cond["condition"].replace("_", " ").title())
                cc[1].markdown(str(cond.get("a")))
                cc[2].markdown(str(cond.get("b")))
                cc[3].caption(f"{cond['kind']}: "
                              + ("—" if cond["value"] is None
                                 else f"{cond['value']:.4g}"))
            st.caption("These differences are measured. Whether any of them is large "
                       "enough to prevent a comparison is a policy question.")

    st.divider()
    quality_map = {}
    for name in (left, right):
        quality_map[name] = MQ.metric_quality(by_name[name], metric_key)
        quality_map[name]["diagnostics"] = MQ.diagnostics(by_name[name])
    IC.quality_bar(PPS.chart_series([by_name[left], by_name[right]], metric_key),
                   quality_map, comparability=comp, key_suffix="mq")

# ==================================================================== all tracks
st.divider()
st.markdown("## Quality-aware charts")
quality_all = {}
for name, bundle in by_name.items():
    q = MQ.metric_quality(bundle, metric_key)
    q["diagnostics"] = MQ.diagnostics(bundle)
    quality_all[name] = q
IC.quality_bar(PPS.chart_series(bundles, metric_key), quality_all,
               key_suffix="mq_all")

st.divider()
with st.expander("🔎 Policy and authority", expanded=False):
    st.json({k: policy[k] for k in ("policy_id", "policy_status", "authority",
                                    "authority_kind", "version", "mode")})
    st.caption(f"Config: `configs/measurement_quality_config.yaml`. "
               f"{len(policy['missing_thresholds'])} threshold(s) unset.")
    st.caption(policy["rule"])

C.not_validated_notice()
