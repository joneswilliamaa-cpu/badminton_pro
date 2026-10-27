"""
Live-render check of the V6 identity in the coach dashboard and the AI Coach (V6 readiness gates
25 and 26). Nothing on disk is changed: the development clip is re-resolved with
--identity-mode v6 IN MEMORY from its pre-identity copy (outputs/analysis untouched,
production stays legacy) and rendered headless with streamlit.testing AppTest.

    python scripts/player_identity_v6_render_check.py

Writes outputs/player_identity_benchmark/v6_render_verification.json
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "v6_render_verification.json")
SESSION = "upload_85833c4c32"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def texts(at):
    out = []
    for kind in ("markdown", "title", "header", "subheader", "caption", "warning", "error",
                 "info", "success", "text", "metric"):
        for el in getattr(at, kind, []):
            for attr in ("value", "label", "body"):
                v = getattr(el, attr, None)
                if isinstance(v, str):
                    out.append((kind, v))
    return out


def main():
    from streamlit.testing.v1 import AppTest
    from src.components import player_identity as CPI
    RPI = _load("resolve_player_identity")
    base = json.load(open(os.path.join(ROOT, "outputs", "analysis_pre_identity",
                                       f"{SESSION}.json"), encoding="utf-8"))
    before = os.path.getmtime(os.path.join(ROOT, "outputs", "analysis", f"{SESSION}.json"))
    cfg = CPI.with_identity_mode(RPI.production_config(), "v6")
    analysis = CPI.resolve_analysis(base, cfg)
    doc = analysis["player_identity"]
    at = AppTest.from_file(os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"),
                           default_timeout=300)
    at.session_state["analysis"] = analysis
    at.session_state["bd_section"] = "players"
    at.run()
    tx = texts(at)
    joined = "\n".join(v for _, v in tx)
    cards = sorted(set(re.findall(r"\bPlayer \d+\b", joined)), key=lambda s: int(s.split()[1]))
    banner = next((v for k, v in tx if "PLAYER_IDENTITY_ANOMALY" in v), None)
    raw = re.findall(r"\b(?:track[_ ]id|Track \d+|T\d+\.\d+)\b", joined)
    from streamlit_app.services import player_performance_service as PPS
    from streamlit_app.services.ai_coach import coach_context as CC
    bundles = PPS.all_bundles(analysis)
    ctx = CC.build("how did each player move?", "summary",
                   players=[{"label": f"Player {i + 1}"} for i in range(len(bundles))],
                   bundles=bundles)
    statuses = [p.get("identity_status") for p in ctx.get("players") or []]
    ok_dash = (not at.exception and doc.get("identity_version") == "v6" and bool(cards)
               and not raw)
    ok_coach = bool(statuses) and all(s and "NOT validated" in s for s in statuses)
    rec = {"schema": "player_identity_v6_render_verification/1",
           "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "how": f"{SESSION} re-resolved with --identity-mode v6 IN MEMORY (outputs/analysis "
                  "untouched, production stays legacy) and rendered headless with "
                  "streamlit.testing AppTest (coach dashboard app.py, Players section); AI Coach "
                  "context built from the same bundles",
           "not_a_live_server_check": True,
           "outputs_analysis_untouched": before == os.path.getmtime(
               os.path.join(ROOT, "outputs", "analysis", f"{SESSION}.json")),
           "dashboard": {"status": "PASS" if ok_dash else "FAIL", "observed": {
               "identity_version": doc.get("identity_version"),
               "participants": doc["player_count"].get("participants"),
               "count_status": doc["player_count"].get("status"),
               "player_cards": cards, "exceptions": [str(e) for e in at.exception],
               "raw_track_ids_shown": bool(raw), "anomaly_banner": banner,
               "v6_block": {k: ((doc.get("v5") or {}).get("v6") or {}).get(k)
                            for k in ("evaluation_only", "player_names")},
               "jersey_available": (((doc.get("v5") or {}).get("v6") or {}).get("jersey")
                                    or {}).get("available")}},
           "ai_coach": {"status": "PASS" if ok_coach else "FAIL",
                        "scope_of_this_check": "the coach states identity certainty and that "
                        "identity is not human-validated; it does not make it validated",
                        "observed": statuses[:4]}}
    json.dump(rec, open(OUT, "w", encoding="utf-8"), indent=1)
    print(json.dumps(rec, indent=1)[:2500])


if __name__ == "__main__":
    main()
