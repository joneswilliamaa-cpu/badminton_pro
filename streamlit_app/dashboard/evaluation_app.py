"""
The coach dashboard in an EVALUATION SCOPE (streamlit_app/services/contact_evaluation_scope.py).

    python -X utf8 scripts/evaluation_scope.py dashboard --label <name>

That command writes the scope record and starts this file with CONTACT_EVALUATION_SCOPE naming it.
This file activates the scope in its own process, says so at the top of every page, and then runs
the coach dashboard (app.py) unchanged. Without a valid scope record it shows why and stops: it never
runs the dashboard unscoped. The coach dashboard's own entry point (run_coach_dashboard.py, app.py)
never activates a scope.
"""
from __future__ import annotations

import os
import runpy
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import contact_evaluation_scope as ESS         # noqa: E402

APP = os.path.join(ROOT, "streamlit_app", "dashboard", "app.py")

try:
    _scope = ESS.activate_from_env(require=(ESS.OUTPUTS,))
except ESS.ScopeRefused as exc:
    # No page configuration here: only the coach dashboard's entry script (app.py) configures it.
    st.error("The evaluation scope was not activated: %s. Nothing was routed or switched on, and "
             "the dashboard is not shown unscoped." % ", ".join(exc.errors))
    st.stop()

st.warning(ESS.banner(_scope))
runpy.run_path(APP, run_name="__main__")
