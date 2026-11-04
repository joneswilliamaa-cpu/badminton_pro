"""
The coach dashboard in LOCAL ANALYSIS mode (owner decision, 2026-11-03).

    python run_local_analysis.py          # 127.0.0.1:8540

Sets this process's rights use to `local` (video_eligibility_service), says so at the top of every
page, and runs the coach dashboard (app.py) unchanged. In this mode a video may be uploaded or
selected and analysed through the existing pipeline once the owner states, for that file, that they
are authorised to analyse it; the analysis script checks the same use. Nothing else changes: no
production flag, route or layer switch is read differently, the rights records are untouched, and no
video becomes cleared for product or coach use. The production coach dashboard (run_coach_dashboard.py,
8502) never sets a use and still asks about product.
"""
from __future__ import annotations

import os
import runpy
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import video_eligibility_service as VE         # noqa: E402

LOCAL_USE = "local"
BANNER = ("LOCAL ANALYSIS: videos are analysed on this machine with the existing pipeline. Nothing "
          "here clears a video for product or coach deployment, and production features stay "
          "off.")

# No page configuration here: only the coach dashboard's entry script (app.py) configures it.
VE.set_process_use(LOCAL_USE)
st.warning(BANNER)
runpy.run_path(os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"), run_name="__main__")
