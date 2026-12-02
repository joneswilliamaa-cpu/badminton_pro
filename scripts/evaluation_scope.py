"""
The contact evaluation scope from the command line (streamlit_app/services/contact_evaluation_scope.py;
reports/CONTACT_EVALUATION_SCOPE.md).

    python -X utf8 scripts/evaluation_scope.py [status] [--features F,F]
        What a scope would enable, the production decision for each feature, and how many videos
        the records clear for evaluation. Records only: no video and no stored analysis is read.
    python -X utf8 scripts/evaluation_scope.py dashboard --label NAME [--features F,F]
            [--port 8538] [--dry-run]
        Writes the scope record and starts the evaluation dashboard (127.0.0.1 only). --dry-run
        prints the command and writes nothing.
    python -X utf8 scripts/evaluation_scope.py run --label NAME --session ID [--session ID]
            [--features F,F]
        For each stored analysis: the rights check for evaluation use first, from its metadata; a
        refused one is recorded with its reasons and nothing else of it is read. A cleared one is
        analysed on the dashboard's flagged route in this scope, and its layers, panel content and
        overlay check are written to outputs/contact_stroke/evaluation_scope/NAME/results/ID.json
        (never overwritten).

Features (default: all five): hitter_attribution, landing_estimate, court_consensus,
dashboard_outputs, dashboard_overlay. court_consensus is always reported BLOCKED by this scope.

Exit codes: 0 done; 2 refused (bad arguments, or a scope that cannot activate); 3 `run` refused at
least one analysis (nothing of it was processed).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import contact_evaluation_scope as ESS         # noqa: E402

EVAL_APP = os.path.join(ROOT, "streamlit_app", "dashboard", "evaluation_app.py")
DEFAULT_PORT = 8538
SESSION = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
LAYER_KEYS = ("trajectory_layers", "side_first_attribution", "landing_estimate", "hitter_stroke")
REFUSED, PROCESSED, NOT_FOUND = "REFUSED_NOT_CLEARED", "PROCESSED", "NOT_FOUND"
ROUTE_NOT_FLAGGED, BAD_SESSION = "ROUTE_NOT_FLAGGED", "SESSION_ID_INVALID"
ALREADY_RECORDED = "RESULT_ALREADY_RECORDED"


def features_from(text: Optional[str]) -> Dict[str, bool]:
    if not text:
        return {f: True for f in ESS.FEATURES}
    names = [t.strip() for t in text.split(",") if t.strip()]
    return {n: True for n in names}


def streamlit_command(port: int) -> List[str]:
    # Streamlit through scripts/streamlit_entry.py: the same CLI, plus the fix for the harmless
    # WinError 10054 "_call_connection_lost" traceback a closed browser tab logs on Windows
    py = os.path.join(ROOT, ".venv313", "Scripts", "python.exe")
    head = [py if os.path.exists(py) else sys.executable,
            os.path.join(ROOT, "scripts", "streamlit_entry.py")]
    return head + ["run", EVAL_APP, "--server.address", "127.0.0.1", "--server.port", str(port),
                   "--browser.gatherUsageStats", "false", "--server.maxUploadSize", "2048",
                   "--server.maxMessageSize", "2048"]


def dashboard(label: str, features: Dict[str, bool], port: int = DEFAULT_PORT,
              dry_run: bool = False, records_dir: Optional[str] = None,
              launcher: Callable[..., int] = subprocess.call) -> Dict[str, Any]:
    scope = ESS.build(label, features)
    errors = list(scope.errors)
    if not scope.enabled(ESS.OUTPUTS):
        errors.append(ESS.R_REQUIRED + ESS.OUTPUTS)       # the dashboard shows nothing without it
    if errors:
        return {"exit": 2, "errors": errors}
    cmd = streamlit_command(port)
    path = ESS.record_path(label, records_dir)
    if dry_run:
        return {"exit": 0, "dry_run": True, "command": cmd, "scope_record": path,
                "features": scope.decisions}
    try:
        path = ESS.write_record(scope, records_dir)
    except ESS.ScopeRefused as exc:
        return {"exit": 2, "errors": exc.errors}
    env = dict(os.environ, **{ESS.ENV: path, "TORCH_FORCE_WEIGHTS_ONLY_LOAD": "1"})
    return {"exit": launcher(cmd, cwd=ROOT, env=env), "scope_record": path}


def _shown(path: str) -> str:
    """The record's path relative to the repository (another drive: as it is)."""
    try:
        return os.path.relpath(path, ROOT).replace("\\", "/")
    except ValueError:
        return path


def _write(folder: str, session: str, doc: Dict[str, Any]) -> str:
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, session + ".json")
    # through JSON once, so every key is a string before the keys are sorted (a layer may key by None)
    clean = json.loads(json.dumps(doc, default=str))
    with open(path, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(clean, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return path


def run(label: str, sessions: List[str], features: Dict[str, bool],
        records_dir: Optional[str] = None, load_analysis: Optional[Callable] = None,
        frame_records: Optional[Callable] = None, bundle: Any = None) -> Dict[str, Any]:
    scope = ESS.build(label, features)
    try:
        scope = ESS.activate(scope)
    except ESS.ScopeRefused as exc:
        return {"exit": 2, "errors": exc.errors}
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.services import trajectory_evidence_service as TES
    from streamlit_app.services import video_eligibility_service as VE
    if load_analysis is None or frame_records is None:
        from streamlit_app.services import pipeline_service as PS
        load_analysis = load_analysis or PS.load_analysis
        frame_records = frame_records or PS.frame_records
    folder = os.path.join(records_dir or ESS.RECORDS_DIR, label, "results")
    rows, refused = [], 0
    for session in sessions:
        doc: Dict[str, Any] = {"session_id": session, "scope": scope.record(),
                               "written_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if not SESSION.match(str(session)):
            rows.append({"session_id": session, "state": BAD_SESSION})
            refused += 1
            continue
        analysis = load_analysis(session)
        if analysis is None:
            doc["state"] = NOT_FOUND
            refused += 1
        else:
            answer = VE.check(analysis)
            doc["rights"] = answer
            if answer["state"] != VE.CLEARED:
                # refused before its frames, a model or the route: only its metadata was read
                doc["state"] = REFUSED
                refused += 1
            else:
                decision = CAR.decide()
                if decision["route"] != CAR.FLAGGED:
                    doc.update({"state": ROUTE_NOT_FLAGGED, "route_reason": decision["reason"]})
                    refused += 1
                else:
                    frames = frame_records(session)
                    if bundle is None:
                        from streamlit_app.services import contact_stroke_service as CSS
                        bundle = CSS.load_models()
                    result = CAR.run(bundle, frames, analysis, {}, decision)
                    doc["state"] = PROCESSED
                    doc["layers"] = {k: result.get(k) for k in LAYER_KEYS if k in result}
                    panel = TES.evidence(result)
                    if scope.enabled(ESS.OUTPUTS):
                        doc["dashboard_outputs"] = panel
                    if scope.enabled(ESS.OVERLAY):
                        from streamlit_app.services import courtside_overlay_service as COS
                        view = COS.view_for(result, frames, analysis)
                        doc["overlay"] = {"consistency": COS.consistency(panel, view),
                                          "frame_wh": view.get("frame_wh")}
        try:
            path = _write(folder, session, doc)
        except FileExistsError:
            # an earlier result of this label is evidence: it is never overwritten
            rows.append({"session_id": session, "state": ALREADY_RECORDED})
            refused += 1
            continue
        rows.append({"session_id": session, "state": doc["state"], "record": _shown(path)})
    return {"exit": 3 if refused else 0, "scope": scope.record(), "sessions": rows}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("command", nargs="?", default="status", choices=("status", "dashboard", "run"))
    ap.add_argument("--features", metavar="F,F")
    ap.add_argument("--label")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--session", action="append", default=[])
    a = ap.parse_args(argv)
    features = features_from(a.features)
    if a.command == "status":
        out = ESS.status(features)
        code = 0 if out["would_activate"] else 2
    elif a.command == "dashboard":
        out = dashboard(a.label, features, a.port, a.dry_run)
        code = out["exit"]
    else:
        if not a.session:
            out, code = {"errors": ["NO_SESSION_NAMED"]}, 2
        else:
            out = run(a.label, a.session, features)
            code = out["exit"]
    print(json.dumps(out, indent=1, sort_keys=True, default=str))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
