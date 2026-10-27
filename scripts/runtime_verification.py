"""
Runtime verification of the coach dashboard's contact path - in CONTROLLED processes only.

    python scripts/runtime_verification.py
        -> outputs/contact_stroke/production_readiness/runtime_verification.json

Each configuration scenario runs in a FRESH Python process (the configs are read once per
process, exactly as in a dashboard process), with its configuration chosen by environment
variables pointing at temporary files. No running dashboard is contacted, stopped or restarted.
The full coach dashboard script (streamlit_app/dashboard/app.py) is rendered with Streamlit's
AppTest at the Contact & Stroke section, i.e. the real script path, not a unit.

Scenarios: see SCENARIOS below. Each records the command, its environment overrides, and the
observed outcome; `expectations` are checked and listed as pass / fail.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
OUT = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness")
FIXTURE = "upload_af9cbeec82"


def _sha(rel):
    p = os.path.join(ROOT, rel)
    if not os.path.exists(p):
        return "MISSING"
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _core_digest(res):
    import contact_stroke_baseline as B
    core = {k: B._strip(res.get(k)) for k in ("contact", "stroke", "rally", "events")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


# ==================================================================== child scenarios
def child(name: str) -> dict:
    """Runs INSIDE a fresh process; prints one JSON line."""
    import test_dashboard_flagged_integration as T
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.dashboard.views import contact_stroke as V
    out = {"scenario": name}
    d = CAR.decide()
    out["decision"] = {"route": d["route"], "reason": d["reason"]}
    if name in ("default", "missing_integration", "malformed_integration",
                "flagged_defaults", "malformed_flags"):
        # the real dashboard script, rendered at the Contact & Stroke section
        from streamlit.testing.v1 import AppTest
        from streamlit_app.dashboard.components import navigation as NAV
        from streamlit_app.services import pipeline_service as PS
        at = AppTest.from_file(os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"),
                               default_timeout=900)
        at.session_state[NAV.STATE_KEY] = "events"
        at.session_state["analysis"] = PS.load_analysis(FIXTURE)
        at.run()
        out["app_exception"] = [str(e.value)[:200] for e in at.exception]
        out["app_dataframes"] = len(at.dataframe)
        res = V._result(T._ctx(FIXTURE))
        out["result_digest"] = _core_digest(res)
        out["result_keys_experimental"] = sorted(
            k for k in res if k in ("contact_flags", "court_plan", "contact_monitoring",
                                    "court_identity_consistency"))
        out["legacy_reference_digest"] = _core_digest(T._legacy_reference(FIXTURE))
    return out


# ==================================================================== in-process probes
def probes() -> dict:
    """Failure modes on the flagged path, run in this process with in-memory overrides."""
    import copy
    import test_dashboard_flagged_integration as T
    from src.contact_events import court_policy as CP
    from src.contact_events import production_flags as PF
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.services import pipeline_service as PS
    V = T._view()
    bundle = V._models()
    analysis = PS.load_analysis(FIXTURE)
    frames = PS.frame_records(FIXTURE)
    res = {}
    flags = {"court_policy": "shot_consensus", "shuttle_trajectory": True}
    with tempfile.TemporaryDirectory() as d:
        # invalid video: the stored path does not exist
        bad = dict(analysis, video=os.path.join(d, "absent.mp4"))
        r = T._with(CAR.FLAGGED, flags, lambda: CAR.run(bundle, frames, bad, {}))
        res["invalid_video"] = {
            "frame_geometry": r["contact_flags"]["frame_geometry"]["status"],
            "reasons": r["contact_flags"]["frame_geometry"].get("reasons"),
            "contact_state": r["contact"]["state"], "contacts": len(r["contact"]["events"]),
            "uncacheable": CAR.failure_reason(r)}
        # decoder error: a file that is not a video
        junk = os.path.join(d, "corrupt.mp4")
        with open(junk, "wb") as fh:
            fh.write(os.urandom(4096))
        bad2 = dict(analysis, video=junk)
        r = T._with(CAR.FLAGGED, flags, lambda: CAR.run(bundle, frames, bad2, {}))
        res["decoder_error"] = {
            "frame_geometry": r["contact_flags"]["frame_geometry"]["status"],
            "reasons": r["contact_flags"]["frame_geometry"].get("reasons"),
            "contact_state": r["contact"]["state"], "uncacheable": CAR.failure_reason(r)}
    # invalid court geometry: every homography replaced by a FLIPPED court
    flipped = [[210.0, 680.0], [1070.0, 680.0], [900.0, 320.0], [380.0, 320.0]]
    hom = T._hom_for(flipped)
    recs = copy.deepcopy(frames)
    for rec in recs:
        if (rec.get("court") or {}).get("homography_image_to_court") is not None:
            rec["court"]["homography_image_to_court"] = hom
            rec["court"]["valid"] = True
    r = T._with(CAR.FLAGGED, flags, lambda: CAR.run(bundle, recs, analysis, {}))
    res["invalid_court_geometry_flagged"] = {
        "shots": [(s["status"], s["reasons"]) for s in r["court_plan"]["shots"]],
        "contact_state": r["contact"]["state"], "contacts": len(r["contact"]["events"])}
    from streamlit_app.services import contact_stroke_service as CSS
    legacy = CSS.analyse(bundle, recs, analysis)
    res["invalid_court_geometry_legacy_finding"] = {
        "contact_state": legacy["contact"]["state"],
        "contacts": len(legacy["contact"]["events"]),
        "note": ("the LEGACY court_frame_for uses the first valid-flagged homography unvalidated, "
                 "so on flipped courts it still emits contacts - pre-existing behaviour, "
                 "unchanged and reported, not fixed")}
    # cache cross-contamination, through the view
    T._clear()
    a = V._result(T._ctx(FIXTURE))
    b = T._with(CAR.FLAGGED, {"shuttle_trajectory": True}, lambda: V._result(T._ctx(FIXTURE)))
    c = V._result(T._ctx(FIXTURE))
    res["cache_separation"] = {
        "legacy_has_experimental_key": "contact_flags" in a or "contact_flags" in c,
        "flagged_has_contact_flags": "contact_flags" in b,
        "legacy_identical_before_and_after": _core_digest(a) == _core_digest(c),
        "legacy_and_flagged_cache_functions": ["_analysis", "_flagged_analysis"]}
    PF.override_for_tests(None)
    CAR.override_for_tests(None)
    return res


def processes() -> dict:
    """The running dashboards, observed read-only (never contacted)."""
    ps = ("$o=@(); foreach ($p in 8501,8502,8531,8533) { $c = Get-NetTCPConnection -LocalPort $p "
          "-State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if ($c) { "
          "$w = Get-CimInstance Win32_Process -Filter \"ProcessId=$($c.OwningProcess)\"; "
          "$e = @(Get-NetTCPConnection -LocalPort $p -State Established -ErrorAction "
          "SilentlyContinue).Count; $o += [pscustomobject]@{port=$p; pid=$c.OwningProcess; "
          "started=$w.CreationDate.ToString('s'); established=$e; "
          "ws_mb=[int]((Get-Process -Id $c.OwningProcess).WorkingSet64/1MB)} } }; "
          "$o | ConvertTo-Json -Compress")
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                           text=True, timeout=120)
        rows = json.loads(p.stdout.strip() or "[]")
        rows = rows if isinstance(rows, list) else [rows]
    except Exception as exc:                                              # noqa: BLE001
        rows = [{"error": f"{type(exc).__name__}"}]
    mt = {rel: time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(
        os.path.join(ROOT, rel)))) for rel in (
        "streamlit_app/dashboard/views/contact_stroke.py",
        "streamlit_app/services/contact_analysis_router.py",
        "config/contact_dashboard_integration.json")}
    return {"listening": rows, "file_mtimes": mt}


SCENARIOS = {
    "default": ({}, {"route": "legacy", "reason": "ROUTE_LEGACY"}),
    "missing_integration": ({"CONTACT_DASHBOARD_INTEGRATION": "{tmp}/missing.json"},
                            {"route": "legacy", "reason": "INTEGRATION_CONFIG_INVALID"}),
    "malformed_integration": ({"CONTACT_DASHBOARD_INTEGRATION": "{tmp}/bad_route.json"},
                              {"route": "legacy", "reason": "INTEGRATION_CONFIG_INVALID"}),
    "flagged_defaults": ({"CONTACT_DASHBOARD_INTEGRATION": "{tmp}/flagged.json"},
                         {"route": "flagged_analysis",
                          "reason": "ROUTED_BY_INTEGRATION_CONFIG"}),
    "malformed_flags": ({"CONTACT_DASHBOARD_INTEGRATION": "{tmp}/flagged.json",
                         "CONTACT_PRODUCTION_FLAGS": "{tmp}/bad_flags.json"},
                        {"route": "legacy", "reason": "EXPERIMENTAL_CONFIG_INVALID"}),
}


def main():
    if sys.argv[1:2] == ["--child"]:
        print(json.dumps(child(sys.argv[2]), default=str))
        return 0
    import contact_stroke_baseline as B
    base = json.load(open(B.BASE, encoding="utf-8"))["analyse_digests"][FIXTURE]["sha256"]
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "python": sys.version.split()[0],
           "hashes": {rel: _sha(rel) for rel in (
               "streamlit_app/services/contact_stroke_service.py",
               "streamlit_app/dashboard/views/contact_stroke.py",
               "streamlit_app/services/contact_analysis_router.py",
               "config/contact_dashboard_integration.json",
               "config/contact_production_flags.json",
               "config/court_identity_alignment.json",
               "models/frozen_external_validation/model_manifest.json")},
           "processes": processes(), "scenarios": {}, "checks": []}
    with tempfile.TemporaryDirectory() as tmp:
        for name, doc_ in (("bad_route.json", {"schema": "contact_dashboard_integration/1",
                                               "route": "experimental"}),
                           ("flagged.json", {"schema": "contact_dashboard_integration/1",
                                             "route": "flagged_analysis"}),
                           ("bad_flags.json", {"schema": "contact_production_flags/1",
                                               "flags": {"doubles_attribution": "yes"}})):
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                json.dump(doc_, fh)
        for name, (env_over, expect) in SCENARIOS.items():
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            for k in ("CONTACT_DASHBOARD_INTEGRATION", "CONTACT_PRODUCTION_FLAGS",
                      "COURT_IDENTITY_ALIGNMENT", "HYBRID_IDENTITY_CONFIG"):
                env.pop(k, None)
            shown = {}
            for k, v in env_over.items():
                env[k] = v.replace("{tmp}", tmp)
                shown[k] = v
            cmd = [sys.executable, "-X", "utf8", "scripts/runtime_verification.py", "--child",
                   name]
            t0 = time.perf_counter()
            p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=1800)
            try:
                got = json.loads([l for l in p.stdout.splitlines() if l.startswith("{")][-1])
            except (IndexError, ValueError):
                got = {"error": (p.stderr or "")[-800:]}
            got["command"] = "python -X utf8 scripts/runtime_verification.py --child " + name
            got["env_overrides"] = shown
            got["seconds"] = round(time.perf_counter() - t0, 1)
            doc["scenarios"][name] = got
            ok = (got.get("decision") == expect and not got.get("app_exception")
                  and got.get("result_digest") == got.get("legacy_reference_digest")
                  and not got.get("result_keys_experimental"))
            doc["checks"].append({"check": f"{name}: route {expect['route']} "
                                           f"({expect['reason']}), app renders, legacy output",
                                  "pass": bool(ok)})
            print(name, ok, flush=True)
    doc["probes"] = probes()
    pr = doc["probes"]
    doc["checks"] += [
        {"check": "invalid video -> frame size UNAVAILABLE, no contact claimed, not cached",
         "pass": pr["invalid_video"]["frame_geometry"] == "UNAVAILABLE"
         and pr["invalid_video"]["contacts"] == 0
         and pr["invalid_video"]["uncacheable"] == "FRAME_SIZE_UNREADABLE"},
        {"check": "decoder error -> UNAVAILABLE (VIDEO_NOT_DECODABLE), not cached",
         "pass": pr["decoder_error"]["frame_geometry"] == "UNAVAILABLE"
         and "VIDEO_NOT_DECODABLE" in str(pr["decoder_error"]["reasons"])
         and pr["decoder_error"]["uncacheable"] == "FRAME_SIZE_UNREADABLE"},
        {"check": "invalid (flipped) courts -> every shot COURT_UNAVAILABLE, no contact, no crash",
         "pass": all(s[0] == "COURT_UNAVAILABLE"
                     for s in pr["invalid_court_geometry_flagged"]["shots"])
         and pr["invalid_court_geometry_flagged"]["contacts"] == 0},
        {"check": "legacy and flagged caches never cross-contaminate",
         "pass": not pr["cache_separation"]["legacy_has_experimental_key"]
         and pr["cache_separation"]["flagged_has_contact_flags"]
         and pr["cache_separation"]["legacy_identical_before_and_after"]},
    ]
    from streamlit_app.services import contact_stroke_service as CSS
    frames, analysis = B._load(FIXTURE)
    import test_dashboard_flagged_integration as T
    doc["checks"].append({"check": "CSS.analyse on the fixture reproduces the recorded baseline",
                          "pass": _core_digest(CSS.analyse(T._view()._models(), frames,
                                                           analysis)) == base})
    doc["all_pass"] = all(c["pass"] for c in doc["checks"])
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "runtime_verification.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps(doc["checks"], indent=1))
    return 0 if doc["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
