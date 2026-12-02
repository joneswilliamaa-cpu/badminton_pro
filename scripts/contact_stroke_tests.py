"""
Run the contact / rally / shot-feature / stroke test modules before and after the
contact-and-stroke work, and compare them test by test.

    python scripts/contact_stroke_tests.py baseline     # once, BEFORE any change; never overwritten
    python scripts/contact_stroke_tests.py run          # new modules + every baseline module

Writes outputs/contact_stroke/regression_baseline.json (baseline) and
outputs/contact_stroke/test_results.json (run). A failure already in the baseline is
pre-existing; any other failure is a regression. A module that printed no summary is run once
more under pytest, because several root `tests/` modules are pytest-style.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "outputs", "contact_stroke")
BASELINE = os.path.join(OUT_DIR, "regression_baseline.json")
OUT = os.path.join(OUT_DIR, "test_results.json")

EXISTING = [
    "src/tests/test_contact_association.py", "src/tests/test_contact_corpus_provenance.py",
    "src/tests/test_contact_detection.py", "src/tests/test_contact_detection_learned.py",
    "src/tests/test_contact_detector_temporal.py",
    "src/tests/test_contact_event_segmentation.py", "src/tests/test_contact_ground_truth.py",
    "src/tests/test_contact_promotion.py", "src/tests/test_contact_promotion_policy.py",
    "src/tests/test_contact_recall.py", "src/tests/test_contact_stroke_dashboard.py",
    "src/tests/test_duplicate_contact_collisions.py", "src/tests/test_bfmd_contact_recall.py",
    "src/tests/test_rally_boundaries.py", "src/tests/test_rally_failure_isolation.py",
    "src/tests/test_rally_segmentation.py", "src/tests/test_rally_state_machine.py",
    "src/tests/test_rally_story_stroke.py", "src/tests/test_shot_features.py",
    "src/tests/test_stroke_activation_policy.py", "src/tests/test_stroke_analyst_dashboard.py",
    "src/tests/test_stroke_annotation_spec.py",
    "src/tests/test_stroke_checkpoint_integration.py",
    "src/tests/test_stroke_classification_dashboard.py", "src/tests/test_stroke_dataset.py",
    "src/tests/test_stroke_governance.py", "src/tests/test_stroke_inference.py",
    "src/tests/test_stroke_labels.py", "src/tests/test_stroke_model_training.py",
    "src/tests/test_stroke_rally_dashboard.py", "src/tests/test_stroke_temporal_windows.py",
    "tests/test_phase5b_serve_seed.py", "tests/test_phase5c_serve_scale.py",
    "tests/test_phase5g.py", "tests/test_temporal_stroke_classifier.py",
    "tests/test_stroke_multimodal.py", "tests/test_stroke_alternatives.py",
    "tests/test_production_stroke_model.py", "tests/test_hierarchical_stroke.py",
    "tests/test_serve_annotation_gate.py", "tests/test_manual_annotation.py",
    "tests/test_serve_collection.py", "tests/test_stroke_decision_features.py",
    "tests/test_stroke_decision_fusion.py", "tests/test_stroke_decision_integration.py",
    "tests/test_stroke_decision_laya.py", "tests/test_stroke_decision_rules.py",
]
NEW = ["tests/test_contact_stroke_increment.py", "tests/test_contact_evidence_diagnostics.py",
       "tests/test_contact_inference_hardening.py",
       "tests/test_doubles_contact_intelligence.py",
       "tests/test_dashboard_flagged_integration.py",
       "tests/test_court_identity_alignment.py", "tests/test_production_readiness.py",
       "tests/test_contact_production_pipeline.py",
       "tests/test_stroke_classification_hardening.py",
       "tests/test_stroke_readiness_gates.py",
       "tests/test_stroke_annotation_governance.py",
       "tests/test_stroke_production_readiness.py",
       "tests/test_bst_stroke_classifier.py",
       "tests/test_doubles_stroke_classification.py",
       "tests/test_s2_doubles_dataset.py",
       "tests/test_doubles_dataset_inspection.py",
       "tests/test_four_player_event_adapter.py",
       "tests/test_four_player_training_readiness.py",
       "tests/test_four_player_stroke_adapter.py",
       "tests/test_four_player_stroke_research.py",
       "tests/test_upstream_evidence_audit.py",
       "tests/test_court_side_attribution.py",
       "tests/test_court_side_validation.py",
       "tests/test_evaluation_registration.py",
       "tests/test_restricted_video_guard.py",
       "tests/test_ablation_analysis.py",
       "tests/test_stroke_report_diagnostics.py",
       "tests/test_hitter_attribution.py",
       "tests/test_landing_estimate.py",
       "tests/test_trajectory_layers.py",
       "tests/test_video_eligibility.py",
       "tests/test_trajectory_evidence_panel.py",
       "tests/test_trajectory_scoring.py",
       # 2026-11-02: eligibility on every route, the doubles stroke gate, court and overlay checks
       "tests/test_video_eligibility_routes.py",
       "tests/test_doubles_stroke_model.py",
       "tests/test_four_player_court_and_evidence.py",
       # 2026-11-02: the explainable rule-based doubles stroke classifier (off by its own switch)
       "tests/test_doubles_stroke_rules.py",
       # 2026-11-02: its real-footage evaluation path (gated; blocked until the records exist)
       "tests/test_doubles_footage_evaluation.py",
       # 2026-11-03: the contact evaluation scope (evaluation-only activation; production stays off)
       "tests/test_contact_evaluation_scope.py",
       "tests/test_scoreboard_ocr.py",
       # 2026-11-04: four canonical doubles player slots (the five-card fix)
       "tests/test_doubles_slots.py",
       # 2026-11-05: the Streamlit entry point every launcher uses (log fix, module watching)
       "tests/test_streamlit_entry.py",
       # 2026-11-10: ownership, licence and attribution records, About page, PDF footer
       "tests/test_licensing.py",
       # 2026-11-10: provenance registry, quarantine, model-data dependencies, packaging gate
       "tests/test_asset_governance.py",
       # 2026-11-11: runtime model registry, packaging policy + guard, closure-based image context
       "tests/test_release_readiness.py",
       # 2026-11-12: full functional validation - benchmark framework metrics (known answers),
       # regression tests of the three defects fixed (court homography, scoreboard edge glyph,
       # chat HTML escaping) and the end-to-end pipeline checks on generated video
       "tests/test_evaluation_framework.py",
       "tests/test_court_published_homography.py",
       "tests/test_scoreboard_edge_glyph.py",
       "tests/test_chat_html_escaping.py",
       "tests/test_full_validation_pipeline.py",
       # 2026-11-12: production hardening - output encoding (O10), upload isolation (O9),
       # authentication boundary / authorisation / tenant isolation, deployment configuration,
       # canonical rally set (O18), hitter attribution (O1), doubles slot certainty (O2),
       # movement estimation (O4), player references (O15), coach routing, data readiness
       "tests/test_output_safety.py",
       "tests/test_upload_isolation.py",
       "tests/test_access_control.py",
       "tests/test_secure_deployment.py",
       "tests/test_canonical_rallies.py",
       "tests/test_side_evidence.py",
       "tests/test_doubles_slot_certainty.py",
       "tests/test_movement_smoothing.py",
       "tests/test_player_naming.py",
       "tests/test_coach_capabilities.py",
       "tests/test_data_readiness.py",
       # BADMINTON-PRODUCTION-READINESS-003 (2026-11-15): security completion, analytics
       # integration, coach contract, annotation workflow
       "tests/test_final_xss.py",
       "tests/test_upload_single_user.py",
       "tests/test_auth_provider.py",
       "tests/test_authorization_final.py",
       "tests/test_canonical_rally_contract.py",
       "tests/test_hitter_pipeline_integration.py",
       "tests/test_doubles_identity_integration.py",
       "tests/test_coach_contract.py",
       "tests/test_annotation_workflow.py",
       # BADMINTON-PRODUCTION-READINESS-004 (2026-11-17): service-boundary enforcement,
       # hitter and identity integration, coach contract, release gate, uploads
       "tests/test_service_boundary.py",
       "tests/test_contact_attribution.py",
       "tests/test_identity_warnings.py",
       "tests/test_coach_o20.py",
       "tests/test_coach_contract_004.py",
       "tests/test_production_release_gate.py",
       "tests/test_upload_round004.py",
       # BADMINTON-PRODUCTION-READINESS-005
       "tests/test_security_round005.py",
       # BADMINTON-PRODUCTION-READINESS-006
       "tests/test_authorization_round006.py",
       "tests/test_storage_round006.py"]


def _env():
    # every checkpoint a test loads is deserialised with weights_only=True (forced by PyTorch even
    # where code passes weights_only=False)
    return dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
                TORCH_FORCE_WEIGHTS_ONLY_LOAD="1")


# Opt-in: with CONTACT_REGRESSION_LOG_DIR set, each module's full output is kept (the record
# itself keeps only a tail of failing modules). Logging only - nothing judged here changes.
LOG_DIR_ENV = "CONTACT_REGRESSION_LOG_DIR"


def _save_log(module: str, attempt: str, out: str) -> None:
    d = os.environ.get(LOG_DIR_ENV)
    if not d:
        return
    os.makedirs(d, exist_ok=True)
    name = module.replace("/", "__").replace("\\", "__") + f".{attempt}.log"
    with open(os.path.join(d, name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)


def run(module: str) -> dict:
    t0 = time.time()
    p = subprocess.run([sys.executable, "-X", "utf8", module], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=10800,
                       env=_env())
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    _save_log(module, "script", out)
    script_exit = p.returncode
    tests = {}
    for m in re.finditer(r"^\s*(PASS|FAIL)\s+(test_\w+)", out, re.M):
        tests[m.group(2)] = m.group(1)
    passed = failed = None
    for line in reversed(out.splitlines()):
        mm = re.search(r"(\d+) passed, (\d+) failed", line)
        if mm:
            passed, failed = int(mm.group(1)), int(mm.group(2))
            break
    runner = "script"
    if passed is None:
        runner = "pytest"
        p = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "-q", "-rA",
                            "-p", "no:cacheprovider", module], cwd=ROOT, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=10800,
                           env=_env())
        out = (p.stdout or "") + "\n" + (p.stderr or "")
        _save_log(module, "pytest", out)
        for m in re.finditer(r"^(PASSED|FAILED|ERROR)\s+\S+::(\w+)", out, re.M):
            tests[m.group(2)] = "PASS" if m.group(1) == "PASSED" else "FAIL"
        mp = re.search(r"(\d+) passed", out)
        mf = re.search(r"(\d+) (failed|error)", out)
        if mp or mf:
            passed = int(mp.group(1)) if mp else 0
            failed = int(mf.group(1)) if mf else 0
    return {"exit": p.returncode, "script_exit": script_exit, "runner": runner,
            "passed": passed, "failed": failed,
            "tests": tests, "seconds": round(time.time() - t0, 1),
            "tail": "\n".join(out.strip().splitlines()[-8:]) if p.returncode else ""}


def cmd_baseline() -> int:
    if os.path.exists(BASELINE):
        print(f"refused: {BASELINE} exists. The baseline is recorded once, before any change.")
        return 2
    os.makedirs(OUT_DIR, exist_ok=True)
    res = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "python": sys.version.split()[0],
           "modules": {}}
    for m in EXISTING:
        r = run(m)
        res["modules"][m] = {"passed": r["passed"], "failed": r["failed"], "exit": r["exit"],
                             "runner": r["runner"], "seconds": r["seconds"],
                             "failing": sorted(t for t, s in r["tests"].items()
                                               if s == "FAIL"), "tail": r["tail"]}
        print(f"{m}: exit {r['exit']} ({r['runner']}), {r['passed']} passed, "
              f"{r['failed']} failed, {r['seconds']} s", flush=True)
        with open(BASELINE + ".part", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
    os.replace(BASELINE + ".part", BASELINE)
    print("written", BASELINE)
    return 0


def _guard_on() -> str:
    """Every module runs under the restricted-video guard in DENY mode (scripts/regression_guard):
    a video outside the temp folder is refused before any byte is read. Since 2026-10-25, when a
    guarded run found tests reading real videos the static audits had missed. Under
    scripts/guarded_regression.py the guard is already on and its log is used."""
    if os.environ.get("RESTRICTED_VIDEO_GUARD") != "deny":
        import tempfile
        import guarded_regression as GR
        log = os.path.join(tempfile.mkdtemp(prefix="regression_guard_"), "guard.jsonl")
        os.environ.update(GR.guard_env(log))          # _env() copies os.environ for each module
    return os.environ["RESTRICTED_VIDEO_GUARD_LOG"]


def cmd_run(new_only: bool) -> int:
    with open(BASELINE, encoding="utf-8") as fh:
        base = json.load(fh)
    guard_log = _guard_on()
    modules = list(NEW) + ([] if new_only else list(base["modules"]))
    res = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "python": sys.version.split()[0],
           "modules": {}}
    for m in modules:
        res["modules"][m] = run(m)
        r = res["modules"][m]
        print(f"{m}: exit {r['exit']} ({r['runner']}), {r['passed']} passed, "
              f"{r['failed']} failed", flush=True)
    comp, new_failures = {}, 0
    for m, b in base["modules"].items():
        if m not in res["modules"]:
            continue
        now = res["modules"][m]
        was = set(b.get("failing") or [])
        failing = {t for t, s in now["tests"].items() if s == "FAIL"}
        new = sorted(failing - was)
        # A module whose failure count rose without naming the test is still a regression.
        unnamed = max(0, (now["failed"] or 0) - (b.get("failed") or 0) - len(new))
        broken = now["passed"] is None and b.get("passed") is not None
        comp[m] = {"baseline_failing": sorted(was), "now_failing": sorted(failing),
                   "new_failures": new, "unnamed_new_failures": unnamed,
                   "baseline_passed": b.get("passed"), "now_passed": now["passed"],
                   "no_summary": broken}
        new_failures += len(new) + unnamed + int(broken)
    res["regression"] = {"baseline_measured_at": base.get("measured_at"),
                         "modules_compared": len(comp), "new_failures": new_failures,
                         "comparison": comp}
    import guarded_regression as GR
    guard = GR.summarise(guard_log)
    res["restricted_video_guard"] = {"mode": "deny", **guard}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    print(f"\nregression: {len(comp)} existing module(s) compared, {new_failures} new "
          f"failure(s)\nwritten {OUT}")
    print(f"restricted-video guard: {guard['guarded_processes']} process(es) guarded, "
          f"{guard['restricted_access_attempts']} access attempt(s) refused")
    bad = any(r["exit"] != 0 for m, r in res["modules"].items() if m in NEW)
    return 1 if bad or new_failures or guard["restricted_access_attempts"] else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("baseline")
    r = sub.add_parser("run")
    r.add_argument("--new-only", action="store_true")
    a = ap.parse_args(argv)
    return cmd_baseline() if a.cmd == "baseline" else cmd_run(a.new_only)


if __name__ == "__main__":
    raise SystemExit(main())
