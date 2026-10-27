"""
The real dashboard upload-to-output path, verified in a SANDBOX: nothing reaches the operator's
outputs/uploads or outputs/analysis, and no running dashboard is touched.

    python scripts/upload_path_verification.py [seconds]      (default 3 s of video)
        -> outputs/contact_stroke/production_readiness/upload_path_verification.json

STEPS - each one the dashboard's own code
    1. pipeline_service.store_upload(bytes, name)       the upload, digest-named
    2. pipeline_service.AnalysisRun(...).run()          the exact command the dashboard runs
                                                        (scripts/analyse_video.py: RF-DETR,
                                                        ViTPose, court, tracker), progress and
                                                        result parsed by the dashboard's code
    3. pipeline_service.load_analysis / frame_records   the stored analysis
    4. the coach dashboard script, rendered with Streamlit AppTest at Contact & Stroke
    5. views/contact_stroke._result on the legacy route, the flagged route with every flag off,
       and the flagged route with every layer on
THE ONLY CHANGE TO THE REAL PATH: the storage roots. pipeline_service's UPLOAD_DIR / ANALYSIS_DIR
/ ANNOTATED_DIR and analyse_video's OUT_DIR point at a temporary folder (the subprocess is the
dashboard's own command, wrapped to set OUT_DIR). The input video is the operator's own earlier
upload (the footage behind upload_af9cbeec82). Recorded without its name or path.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
OUT = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness")
SOURCE_ANALYSIS = "upload_af9cbeec82"


def _digest(res):
    import contact_stroke_baseline as B
    core = {k: B._strip(res.get(k)) for k in ("contact", "stroke", "rally", "events")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


def _tree_state(*rel):
    """Names, sizes and mtimes of the operator's storage folders - to prove nothing changed."""
    out = {}
    for r in rel:
        d = os.path.join(ROOT, *r.split("/"))
        if os.path.isdir(d):
            for n in sorted(os.listdir(d)):
                st = os.stat(os.path.join(d, n))
                out[f"{r}/{n}"] = (st.st_size, st.st_mtime_ns)
    return hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest(), len(out)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    seconds = float(argv[0]) if argv else 3.0
    for k in ("HYBRID_IDENTITY_CONFIG", "CONTACT_DASHBOARD_INTEGRATION",
              "CONTACT_PRODUCTION_FLAGS", "COURT_IDENTITY_ALIGNMENT"):
        if os.environ.get(k):
            raise SystemExit(f"refused: {k} is set in this environment")
    import test_dashboard_flagged_integration as T
    from src.contact_events import production_flags as PF
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import player_identity_service as PIDS
    operator_before = _tree_state("outputs/uploads", "outputs/analysis", "outputs/annotated")
    src = json.load(open(os.path.join(ROOT, "outputs", "analysis", SOURCE_ANALYSIS + ".json"),
                         encoding="utf-8"))["video"]
    data = open(src, "rb").read()
    sandbox = tempfile.mkdtemp(prefix="upload_path_sandbox_")
    saved = (PS.UPLOAD_DIR, PS.ANALYSIS_DIR, PS.ANNOTATED_DIR, PIDS.ANALYSIS_DIR)
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds_analysed": seconds,
           "input": {"sha256_prefix": hashlib.sha256(data).hexdigest()[:12],
                     "bytes": len(data)}, "steps": {}, "checks": []}
    try:
        PS.UPLOAD_DIR = os.path.join(sandbox, "uploads")
        PS.ANALYSIS_DIR = os.path.join(sandbox, "analysis")
        PS.ANNOTATED_DIR = os.path.join(sandbox, "annotated")
        PIDS.ANALYSIS_DIR = PS.ANALYSIS_DIR
        os.makedirs(PS.ANALYSIS_DIR, exist_ok=True)
        up = PS.store_upload(data, "sandbox_upload.mp4")
        doc["steps"]["store_upload"] = {"video_id_prefix": up["video_id"][:12],
                                        "bytes": up["bytes"],
                                        "inside_sandbox": up["path"].startswith(sandbox)}
        analysis_dir = PS.ANALYSIS_DIR

        class SandboxRun(PS.AnalysisRun):
            def command(self):
                cmd = super().command()
                i = next(k for k, c in enumerate(cmd) if c.endswith("analyse_video.py"))
                code = ("import sys; sys.path[:0]=[%r, %r]; import analyse_video as AV; "
                        "AV.OUT_DIR=%r; sys.argv=['analyse_video.py']+sys.argv[1:]; "
                        "raise SystemExit(AV.main())") % (ROOT, os.path.join(ROOT, "scripts"),
                                                          analysis_dir)
                return cmd[:i] + ["-c", code] + cmd[i + 1:]
        t0 = time.perf_counter()
        run = SandboxRun(up["video_id"], up["path"], seconds, 0.0, "badminton", True)
        fin = run.run(timeout_seconds=1800)
        doc["steps"]["analysis_run"] = {
            "ok": fin["ok"], "error": (fin.get("error") or {}).get("code")
            if isinstance(fin.get("error"), dict) else fin.get("error"),
            "seconds": round(time.perf_counter() - t0, 1),
            "command_shape": "python -u scripts/analyse_video.py --video <upload> --seconds "
                             f"{seconds} --start 0.0 --declared 1 --sport badminton "
                             "(OUT_DIR redirected to the sandbox)"}
        sid = (fin.get("result") or {}).get("session_id")
        analysis = PS.load_analysis(sid) if sid else None
        frames = PS.frame_records(sid) if sid else []
        doc["steps"]["stored_analysis"] = {"loaded": analysis is not None, "frames": len(frames),
                                           "in_sandbox": os.path.exists(os.path.join(
                                               analysis_dir, f"{sid}.json"))}
        # the coach dashboard script, rendered at the Contact & Stroke section
        from streamlit.testing.v1 import AppTest
        from streamlit_app.dashboard.components import navigation as NAV
        at = AppTest.from_file(os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"),
                               default_timeout=900)
        at.session_state[NAV.STATE_KEY] = "events"
        at.session_state["analysis"] = analysis
        at.run()
        doc["steps"]["dashboard_render"] = {"exceptions": [str(e.value)[:160]
                                                           for e in at.exception],
                                            "tables": len(at.dataframe)}
        V = T._view()
        from streamlit_app.services import dashboard_state as DSTATE
        ctx = {"analysis": analysis, "key": DSTATE.cache_key(analysis), "labels": {}}
        T._clear()
        legacy = V._result(ctx)
        ref = CID.apply(CSS.analyse(V._models(), frames, analysis, {}), frames, analysis)
        T._clear()
        routed = T._with(CAR.FLAGGED, None, lambda: V._result(ctx))
        allon = T._with(CAR.FLAGGED, {"court_policy": "shot_consensus",
                                      "shuttle_trajectory": True, "temporal_contact": True,
                                      "doubles_attribution": True, "contact_diagnostics": True},
                        lambda: V._result(ctx))
        doc["steps"]["contact_view"] = {
            "legacy_contacts": len(legacy["contact"]["events"]),
            "legacy_equals_service": _digest(legacy) == _digest(ref),
            "flagged_defaults_equals_legacy": _digest(routed) == _digest(legacy),
            "flagged_layers": {k: (allon.get(k) or {}).get("state") for k in (
                "shuttle_trajectory", "contact_candidates", "contact_event_detection",
                "doubles_attribution", "contact_diagnostics", "stroke_gate")},
            "flagged_timeline": (allon.get("contact_timeline") or {}).get("source"),
            "flagged_frame_geometry": ((allon.get("contact_flags") or {}).get(
                "frame_geometry") or {}).get("frame_wh"),
            "monitoring_keys": sorted((allon.get("contact_monitoring") or {}).keys())}
        # the experimental nine-class stroke path (config/stroke_classification.json, off)
        from src.stroke_temporal import runtime_config as SRC
        T._clear()
        SRC.override_for_tests({"enabled": True})
        try:
            T._clear()
            legacy_on = V._result(ctx)                                 # shipped route: legacy
            T._clear()
            sv_res = T._with(CAR.FLAGGED, None, lambda: V._result(ctx))
            sv_all = T._with(CAR.FLAGGED, {"court_policy": "shot_consensus",
                                           "shuttle_trajectory": True, "temporal_contact": True,
                                           "doubles_attribution": True,
                                           "contact_diagnostics": True},
                             lambda: V._result(ctx))
        finally:
            SRC.override_for_tests(None)
            T._clear()
        blocks = [r.get("stroke_classification_v2") or {} for r in (sv_res, sv_all)]
        strokes = [s for b in blocks for s in (b.get("strokes") or [])]
        doc["steps"]["stroke_v2"] = {
            "disabled_equals_legacy": ("stroke_classification_v2" not in routed
                                       and _digest(routed) == _digest(legacy)),
            "legacy_route_never_carries_it": "stroke_classification_v2" not in legacy_on,
            "states": [b.get("state") for b in blocks],
            "contact_sources": [b.get("contact_source") for b in blocks],
            "model_state": (blocks[0].get("model") or {}).get("state"),
            "strokes": len(strokes),
            "classified": sum(1 for s in strokes if s.get("status") == "CLASSIFIED"),
            "all_provisional": bool(strokes) and all(s.get("provisional") for s in strokes),
            "never_ground_truth": all(s.get("is_ground_truth") is False for s in strokes),
            "contact_and_stroke_rows_unchanged": (_digest(sv_res) == _digest(legacy)),
            "abstention_reasons": sorted({(s.get("abstention") or {}).get("reasons", [""])[0]
                                          for s in strokes}),
            "no_path_in_block": not any(x in json.dumps(blocks, default=str) for x in (
                ".mp4", sandbox, ROOT, json.dumps(sandbox)[1:-1], json.dumps(ROOT)[1:-1]))}
        PF.override_for_tests(None)
        CAR.override_for_tests(None)
    finally:
        PS.UPLOAD_DIR, PS.ANALYSIS_DIR, PS.ANNOTATED_DIR, PIDS.ANALYSIS_DIR = saved
        shutil.rmtree(sandbox, ignore_errors=True)
    operator_after = _tree_state("outputs/uploads", "outputs/analysis", "outputs/annotated")
    doc["operator_storage"] = {"files": operator_before[1],
                               "unchanged": operator_before == operator_after}
    s = doc["steps"]
    doc["checks"] = [
        {"check": "upload stored in the sandbox", "pass": s["store_upload"]["inside_sandbox"]},
        {"check": "the dashboard's analysis run completed",
         "pass": bool(s["analysis_run"]["ok"])},
        {"check": "analysis stored in the sandbox",
         "pass": s["stored_analysis"]["in_sandbox"] and s["stored_analysis"]["loaded"]},
        {"check": "operator's uploads / analysis / annotated folders unchanged",
         "pass": doc["operator_storage"]["unchanged"]},
        {"check": "coach dashboard renders Contact & Stroke without exception",
         "pass": s["dashboard_render"]["exceptions"] == []},
        {"check": "legacy route equals the service output",
         "pass": s["contact_view"]["legacy_equals_service"]},
        {"check": "flagged route with every flag off equals legacy",
         "pass": s["contact_view"]["flagged_defaults_equals_legacy"]},
        {"check": "every flagged layer runs (OK) on the fresh upload",
         "pass": all(v == "OK" for v in s["contact_view"]["flagged_layers"].values())},
        {"check": "sandbox removed", "pass": not os.path.exists(sandbox)},
        {"check": "stroke v2 off: no block, identical to legacy",
         "pass": s["stroke_v2"]["disabled_equals_legacy"]},
        {"check": "stroke v2 on: never on the legacy route",
         "pass": s["stroke_v2"]["legacy_route_never_carries_it"]},
        {"check": "stroke v2 on: runs on the fresh upload, every stroke provisional, none "
                  "classified without a nine-class model, contact/stroke rows unchanged",
         "pass": (s["stroke_v2"]["states"] == ["OK", "OK"] and s["stroke_v2"]["strokes"] > 0
                  and s["stroke_v2"]["classified"] == 0 and s["stroke_v2"]["all_provisional"]
                  and s["stroke_v2"]["never_ground_truth"]
                  and s["stroke_v2"]["contact_and_stroke_rows_unchanged"]
                  and s["stroke_v2"]["no_path_in_block"])},
    ]
    doc["all_pass"] = all(c["pass"] for c in doc["checks"])
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "upload_path_verification.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps({"checks": doc["checks"], "steps": doc["steps"]}, indent=1, default=str))
    return 0 if doc["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
