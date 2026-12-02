"""
Where does a hostile stored display name appear raw on each dashboard page, and in what kind of
element? Renders the real entry script for every page on the synthetic singles analysis, with the
name store redirected to a temporary file.

An element with allow_html = True is an HTML sink: a raw payload there is an injection. Plain
Markdown, captions and info boxes show a tag as text.

    python evaluation/security/stored_name_probe.py [page keys...]
Writes evaluation/results/stored_name_probe.json.
"""
import os, sys, tempfile
sys.path.insert(0, os.getcwd())
from streamlit.testing.v1 import AppTest
from evaluation.benchmarks import ai_coach as ACB, dashboard_views as DV
from streamlit_app.dashboard.components import navigation as NAV
from streamlit_app.services import dashboard_state as DSTATE, player_display_service as PDS

folder = tempfile.mkdtemp(prefix="probe_xss_")
analysis, _t, ctx = ACB._setup(folder)
real = PDS.STORE
PDS.STORE = os.path.join(folder, "names.json")
payload = "<img src=x onerror=alert(1)>"
rows = {}
try:
    PDS.assign_name(analysis, "S1", payload)
    for key in sys.argv[1:] or list(NAV.KEYS):
        at = AppTest.from_file(DV.APP, default_timeout=600)
        at.session_state[NAV.STATE_KEY] = key
        at.session_state["analysis"] = analysis
        if key == "players":
            DSTATE.set_value(at.session_state, "bd_player", "S1", analysis)
        at.run()
        hits = []
        for kind in ("markdown", "caption", "title", "header", "subheader", "info", "warning", "error",
                     "success", "text", "code"):
            for e in getattr(at, kind):
                v = str(e.value)
                if payload in v:
                    allow = getattr(getattr(e, "proto", None), "allow_html", None)
                    i = v.find(payload)
                    hits.append((kind, allow, v[max(0, i - 90):i + 40].replace("\n", " ")))
        rows[key] = {"exceptions": len(at.exception),
                     "raw_in_html_sink": sum(1 for h in hits if h[1] is True),
                     "raw_in_text_elements": sum(1 for h in hits if h[1] is not True),
                     "text_elements": sorted({h[0] for h in hits if h[1] is not True})}
        print(key, rows[key], flush=True)
finally:
    PDS.STORE = real
import json, time
out = os.path.join(os.getcwd(), "evaluation", "results", "stored_name_probe.json")
if not sys.argv[1:]:
    json.dump({"benchmark": "stored_name_probe", "data_kind": "SYNTHETIC", "payload": payload,
               "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "pages": len(rows),
               "pages_with_raw_payload_in_html_sink": sum(1 for r in rows.values()
                                                          if r["raw_in_html_sink"]),
               "rows": rows}, open(out, "w", encoding="utf-8"), indent=1)
    print("written", out)
