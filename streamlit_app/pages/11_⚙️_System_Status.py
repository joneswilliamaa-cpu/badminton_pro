"""
⚙ System Status — component, runtime, evidence, model, configuration, provenance.

Runtime and evidence are shown as two independent columns and are never combined. A
component that is ENABLED and NOT_VALIDATED is running and unchecked, and both halves of
that sentence matter to whoever is reading a number it produced.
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
from streamlit_app.services import llm_service as LS                     # noqa: E402
from streamlit_app.services import pipeline_service as PS                # noqa: E402
from streamlit_app.services import session_service as SS                 # noqa: E402
from streamlit_app.ui import components as C                             # noqa: E402
from streamlit_app.ui import dashboard_shell as SHELL                    # noqa: E402
from streamlit_app.ui import status_badges as SB                         # noqa: E402
from streamlit_app.ui import tables as TB                                # noqa: E402

# The page reports on the installation, not on a video, so it renders with or without a
# loaded analysis.
SHELL.setup("System Status", "⚙", analysis_required=False)
C.inject_css()

st.title("⚙ System Status")


def _load(name):
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


prod = _load("PRODUCTION_FULL_STACK_DECISION.json")
val = _load("FULL_STACK_PRODUCTION_DECISION.json")
tests = _load("PRODUCTION_FULL_STACK_TEST_SUMMARY.json")
bench = _load("PRODUCTION_FULL_STACK_BENCHMARK.json")
det = _load("PRODUCTION_FULL_STACK_DETERMINISM.json")
ctl = _load("PRODUCTION_FULL_STACK_NEGATIVE_CONTROL.json")
model = LS.verify_model()

components = {**(prod.get("perception") or {}), **(prod.get("components") or {})}
enabled = sum(1 for c in components.values() if c.get("runtime") == "ENABLED")
validated = sum(1 for c in components.values() if c.get("evidence") == "VALIDATED")

m = st.columns(4)
m[0].metric("Components enabled", f"{enabled}/{len(components)}")
m[1].metric("Components validated", validated)
m[2].markdown("**Runtime**<br>" + SB.dot("ONLINE"), unsafe_allow_html=True)
m[3].markdown("**Qwen2.5-1.5B**<br>"
              + SB.badge("READY" if LS.generation_available(model) else "MODEL_ABSENT"),
              unsafe_allow_html=True)

C.banner(f"<b>{prod.get('headline', 'Enabled for production runtime does not mean '
                                    'validated for analytical correctness.')}</b>")

st.subheader("Components")
rows = []
for name, row in components.items():
    rows.append([f"<b>{name}</b>",
                 SB.badge(row.get("runtime", "NOT_MEASURED")),
                 SB.badge(row.get("evidence", "NOT_VALIDATED")),
                 SB.badge(row.get("accuracy", "NOT_MEASURED")),
                 f'<span class="muted">{(row.get("effective_runtime") or "")}</span>'])
TB.html_table(["Component", "Runtime", "Evidence", "Accuracy", "Note"], rows)
st.caption("Two independent states per component. There is deliberately no combined "
           "column: a merged verdict always drifts towards the flattering half.")

st.subheader("Model")
TB.html_table(["Property", "Value"],
              [["Declared model", model["declared_model"]],
               ["State", SB.badge(model.get("state"))],
               ["Verified", SB.badge("VALIDATED" if model.get("verified")
                                     else "REFUSED")],
               ["Parameters", EV.render_value(model.get("parameter_count"),
                                              "MEASURED" if model.get("parameter_count")
                                              else "NOT_MEASURED")],
               ["Architecture", str(model.get("architecture"))],
               ["Substitute used", SB.badge("REFUSED")],
               ["Network used", SB.badge("REFUSED")]])
st.caption("Model file paths are deliberately not shown. Exposing them tells a reader "
           "nothing useful and tells anyone else about the filesystem.")

st.subheader("Configuration and provenance")
TB.html_table(["Property", "Value"],
              [["Pipeline version", SS.pipeline_version()],
               ["Config digest", f'<span class="muted">{SS.config_digest()}</span>'],
               ["Model digest", f'<span class="muted">{SS.model_digest()}</span>'],
               ["Cache key components",
                "video digest · pipeline version · config digest · model digest"]])
st.caption("A cache key naming only the video would return yesterday's analytics for "
           "today's configuration, and nothing on screen would look wrong.")

st.subheader("Verification")
v = st.columns(5)
v[0].metric("Tests passed", EV.render_value(tests.get("passed"),
                                            "MEASURED" if tests else "NOT_MEASURED"))
v[1].metric("Tests failed", EV.render_value(tests.get("failed"),
                                            "MEASURED" if tests else "NOT_MEASURED"))
v[2].markdown("**Determinism**<br>" + SB.badge(det.get("verdict", "NOT_MEASURED")),
              unsafe_allow_html=True)
v[3].markdown("**Negative control**<br>" + SB.badge(ctl.get("verdict", "NOT_MEASURED")),
              unsafe_allow_html=True)
v[4].markdown("**Real-time claim**<br>" + SB.badge("REFUSED"), unsafe_allow_html=True)
b = bench.get("downstream_stack_per_frame") or {}
st.caption(f"Downstream components p50 "
           f"{EV.render_value(b.get('p50_ms'), 'MEASURED', 'ms/frame')}, p95 "
           f"{EV.render_value(b.get('p95_ms'), 'MEASURED', 'ms/frame')}. "
           f"{bench.get('real_time_reason', '')}")

st.subheader("Production safety")
TB.html_table(["The dashboard may…", "State"],
              [["change detector checkpoints", SB.badge("REFUSED")],
               ["change model weights", SB.badge("REFUSED")],
               ["change pipeline configuration", SB.badge("REFUSED")],
               ["modify the evaluation policy", SB.badge("REFUSED")],
               ["modify ground truth", SB.badge("REFUSED")],
               ["open the frozen evaluation", SB.badge("REFUSED")],
               ["promote a component", SB.badge("REFUSED")]])
st.caption("The dashboard is a consumer of the pipeline. Promotion remains an explicit "
           "backend operation with its own evidence requirements, and no control here "
           "can perform one.")

st.subheader("Status vocabulary")
TB.html_table(["Status", "Meaning"],
              [[b_, f'<span class="muted">{mn}</span>'] for b_, mn in SB.legend_rows()])

with st.expander("Session state audit"):
    audit = SS.audit(st.session_state)
    st.markdown(f"Clean: {SB.badge('MEASURED' if audit['clean'] else 'REJECTED')}",
                unsafe_allow_html=True)
    st.caption(audit["rule"])
    if audit["offenders"]:
        st.json(audit["offenders"])

with st.expander("Stored analyses"):
    stored = PS.stored_analyses()
    if stored:
        TB.html_table(["Session", "Frames", "Players", "Declared sport"],
                      [[f'<span class="muted">{d.get("session_id", "")}</span>',
                        EV.render_value(d.get("frames"), "MEASURED"),
                        EV.render_value(len(d.get("players") or []), "MEASURED"),
                        str(d.get("declared_sport"))] for d in stored[:25]])
    else:
        st.caption("No analyses have been run yet.")
