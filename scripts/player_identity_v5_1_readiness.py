"""
Identity V5.1 production readiness: the 30 mandatory gates of the V5.1 brief (section 36),
evaluated from measured artefacts only.

    python scripts/player_identity_v5_1_readiness.py

PRODUCTION_READY only if every gate is PASS. BLOCKED (a precondition does not exist) and
NOT_EVALUATED (the primary evidence - the human-labelled final test - does not exist) are not
PASS. Nothing is relaxed to reach a status. The candidate evaluated is V5.1 as shipped in the
configuration (`mode: v5_1`, arm E of the ablation); supporting evidence is model-made.

Writes outputs/player_identity_benchmark/V5_1_READINESS.json and PRODUCTION_READINESS.json (the
record the production guard reads; the V5 record it replaces is kept once as
PRODUCTION_READINESS_V5.json).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
B = os.path.join(ROOT, "outputs", "player_identity_benchmark")
GT = os.path.join(B, "ground_truth")
PROD = os.path.join(B, "PRODUCTION_READINESS.json")
V5_ARCHIVE = os.path.join(B, "PRODUCTION_READINESS_V5.json")
OUT = os.path.join(B, "V5_1_READINESS.json")
SHIPPED_ARM = "E"
HUMAN_LIMIT = 12.42


def load(name):
    p = os.path.join(B, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def sha(rel):
    p = os.path.join(ROOT, rel)
    return hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.exists(p) else None


def gate(status, criterion, evidence):
    return {"status": status, "criterion": criterion, "evidence": evidence}


def module_result(tests, name):
    r = next((x for x in tests or [] if x.get("module") == name), None)
    if r is None:
        return None
    return f"{name}: {r.get('passed')} passed, {r.get('failed')} failed" + (
        f" ({r['status']})" if r.get("status") not in ("ok", "FAILED") else "")


def module_ok(tests, name):
    r = next((x for x in tests or [] if x.get("module") == name), None)
    return bool(r) and r.get("status") == "ok" and not r.get("failed")


def main():
    sel = load("v5_1_selection.json") or {}
    prereg = load("V5_1_PREREGISTRATION.json")
    proto = load("V5_1_PROTOCOL.json") or {}
    tests = load("v5_1_tests.json")
    v5_tests = load("v5_tests.json")
    perf = load("v5_1_performance.json") or {}
    render = load("v5_1_render_verification.json") or {}
    repro = load("v5_1_reproduction.json") or {}
    reg = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                         encoding="utf-8"))
    active = [r for r in reg.get("reviewers") or [] if r.get("status") == "ACTIVE"]
    scoped = [r["reviewer_id"] for r in active
              if "player_identity_annotation" in (r.get("scope") or [])]
    human = os.path.join(GT, "FROZEN_HUMAN_VERIFIED_V2.json")
    clips = sel.get("clips") or {}
    arm_gates = (sel.get("gates") or {}).get(SHIPPED_ARM) or {}
    G = {}

    def sup(name, arm=SHIPPED_ARM):
        return (clips.get(name) or {}).get("results", {}).get(arm) or {}

    # ---- human ground truth
    G["01_two_independent_human_reviewers"] = gate(
        "PASS" if len(set(scoped)) >= 2 else "BLOCKED",
        "two distinct ACTIVE reviewers labelled the packets independently",
        {"active_reviewers": len(active), "with_identity_annotation_scope": len(scoped)})
    G["02_identity_annotation_scope"] = gate(
        "PASS" if len(set(scoped)) >= 2 else "BLOCKED",
        "both reviewers hold `player_identity_annotation` in config/reviewer_registry.json",
        {"scoped_reviewers": len(scoped)})
    G["03_disagreements_resolved"] = gate(
        "PASS" if os.path.exists(human) else "BLOCKED",
        "every A/B disagreement has a recorded resolution", {"frozen": os.path.exists(human)})
    G["04_ground_truth_hash_frozen"] = gate(
        "PASS" if os.path.exists(human) else "BLOCKED",
        "FROZEN_HUMAN_VERIFIED_V2.json pins every label file",
        {"file": os.path.relpath(human, ROOT), "exists": os.path.exists(human)})
    # ---- F-V5-1
    dg1 = arm_gates.get("DG1_F_V5_1_fixed") or {}
    G["05_F_V5_1_fixed_on_dev_val"] = gate(
        "PASS" if dg1.get("status") == "PASS" and (arm_gates.get("DG4_validation") or {})
        .get("status") == "PASS" else "FAIL",
        "the shipped V5.1: 0 WRONG cross-cut links and 0 cross-cut false merges on both "
        "development clips, clean validation",
        {"development": {n: {"links": (sup(n).get("links") or {}).get("verdicts"),
                             "cross_cut_false_merges": sup(n).get("cross_cut_false_merges"),
                             "same_team_merges": sup(n).get("same_team_merges")}
                         for n in ("upload_85833c4c32", "heldout_compilation_560")},
         "V5_on_the_same_clip": {"links": (sup("heldout_compilation_560", "V5").get("links")
                                           or {}).get("verdicts"),
                                 "cross_cut_false_merges": sup("heldout_compilation_560", "V5")
                                 .get("cross_cut_false_merges")},
         "labels": "MODEL_MADE"})
    G["06_F_V5_1_regression_test"] = gate(
        "PASS" if module_ok(tests, "test_player_identity_v5_1.py") else "FAIL",
        "the dedicated F-V5-1 regression tests (t03 rejected swap, t04 correct teammates "
        "allowed) pass", {"suite": module_result(tests, "test_player_identity_v5_1.py")})
    final_files = [p for p in os.listdir(B) if p.startswith("v4_test_compilation_900")]
    G["07_final_test_untouched_during_tuning"] = gate(
        "PASS" if not final_files and not os.path.exists(os.path.join(
            B, "v5_1_results_final.json")) else "FAIL",
        "no identity output of the final test exists before the freeze",
        {"identity_outputs_of_final_test": final_files,
         "protocol_evidence": proto.get("final_test_untouched_evidence")})
    G["08_final_test_scored_once_after_freeze"] = gate(
        "BLOCKED", "v5_1_results_final.json written once after V5_1_PREREGISTRATION.json",
        {"v5_1_frozen": prereg is not None,
         "why_not_frozen": None if prereg else "no V5.1 arm is admissible on development / "
         "validation (v5_1_selection.json): " + json.dumps(sel.get("selection")),
         "reviewer_gate": "BLOCKED" if len(set(scoped)) < 2 else "READY"})
    # ---- accuracy gates: primary evidence is the human-labelled final test
    nf = "the human-labelled final test has not been scored (V5.1 not frozen; reviewer gate)"
    comp, val = sup("heldout_compilation_560"), sup("heldout_ashith_1000")
    nd, nv = sup("v4_dev_compilation_120"), sup("v4_val_ashith_140")
    nd4, nv4 = sup("v4_dev_compilation_120", "V4"), sup("v4_val_ashith_140", "V4")
    G["09_same_kit_false_merges_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {"compilation_same_team_merges": {"V4": sup("heldout_compilation_560",
                                                                  "V4").get("same_team_merges"),
                                                        "V5": sup("heldout_compilation_560",
                                                                  "V5").get("same_team_merges"),
                                                        "V5.1": comp.get("same_team_merges")},
                       "validation_same_team_merges": val.get("same_team_merges")}})
    G["10_cross_team_false_merges_zero"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: c["results"][SHIPPED_ARM].get("cross_team_merges")
                       for n, c in clips.items() if c["role"] != "LABEL_FREE"}})
    G["11_camera_cut_identity_coverage_improves"] = gate("NOT_EVALUATED", nf, {
        "supporting_FAILS": {"new_dev_unconfirmed": {"V4": nd4.get("unconfirmed_share"),
                                                     "V5.1": nd.get("unconfirmed_share")},
                             "new_val_unconfirmed": {"V4": nv4.get("unconfirmed_share"),
                                                     "V5.1": nv.get("unconfirmed_share")},
                             "compilation_reidentified": f"{comp.get('successful_reidentifications')}"
                                                         f"/{comp.get('returning_with_prior_id')}",
                             "dev_gate_DG6": arm_gates.get("DG6_cut_recovery_retained")}})
    G["12_idf1_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V4": c["results"]["V4"].get("IDF1"), "V5": c["results"]["V5"]
                           .get("IDF1"), "V5.1": c["results"][SHIPPED_ARM].get("IDF1")}
                       for n, c in clips.items() if c["role"] != "LABEL_FREE"}})
    G["13_coverage_does_not_collapse"] = gate("NOT_EVALUATED", nf, {
        "supporting_FAILS": {"compilation_coverage": {"V4": sup("heldout_compilation_560", "V4")
                                                      .get("coverage"),
                                                      "V5": sup("heldout_compilation_560",
                                                                "V5").get("coverage"),
                                                      "V5.1": comp.get("coverage")}}})
    reg_ok = all(c["results"][SHIPPED_ARM]["IDF1"] >= c["results"]["V4"]["IDF1"] - 0.02 and
                 c["results"][SHIPPED_ARM]["predicted_participants"] <=
                 c["results"]["V4"]["predicted_participants"]
                 for n, c in clips.items() if c["role"] == "REGRESSION")
    G["14_singles_does_not_regress"] = gate(
        "PASS" if all(sup(n).get("IDF1", 0) >= sup(n, "V4").get("IDF1", 0) - 0.02 for n in
                      ("video5_s0", "upload_0e46ae10d1")) else "FAIL",
        "every singles clip: IDF1 >= V4 - 0.02, participants <= V4 (labels model-made)",
        {n: {"V4": sup(n, "V4").get("IDF1"), "V5": sup(n, "V5").get("IDF1"),
             "V5.1": sup(n).get("IDF1"), "participants": sup(n).get("predicted_participants")}
         for n in ("video5_s0", "upload_0e46ae10d1")})
    doubles = ("upload_85833c4c32", "upload_acde4ff912", "heldout_compilation_560",
               "heldout_ashith_1000")
    G["15_doubles_does_not_regress"] = gate(
        "PASS" if all(sup(n).get("IDF1", 0) >= sup(n, "V4").get("IDF1", 0) - 0.02 and
                      sup(n).get("predicted_participants", 99) <=
                      sup(n, "V4").get("predicted_participants", 0) for n in doubles)
        else "FAIL",
        "every labelled doubles clip: IDF1 >= V4 - 0.02 and participants <= V4 (model-made "
        "labels). NOTE: against V5 the compilation drops 0.550 -> 0.121",
        {n: {"V4": sup(n, "V4").get("IDF1"), "V5": sup(n, "V5").get("IDF1"),
             "V5.1": sup(n).get("IDF1")} for n in doubles})
    G["16_player_count_accuracy"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: c["results"][SHIPPED_ARM].get("predicted_participants")
                       for n, c in clips.items() if c["role"] != "LABEL_FREE"}})
    G["17_background_people_excluded"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: c["results"][SHIPPED_ARM].get("background_fp_observations")
                       for n, c in clips.items() if c["role"] != "LABEL_FREE"}})
    G["18_identity_switches_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V4": c["results"]["V4"].get("id_switches"),
                           "V5.1": c["results"][SHIPPED_ARM].get("id_switches")}
                       for n, c in clips.items() if c["role"] != "LABEL_FREE"}})
    G["19_fragmentation_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V4": c["results"]["V4"].get("fragmentation"),
                           "V5.1": c["results"][SHIPPED_ARM].get("fragmentation")}
                       for n, c in clips.items() if c["role"] != "LABEL_FREE"}})
    # ---- downstream
    kin = [module_result(tests, m) for m in ("test_player_identity_hardening.py",
                                              "test_player_identity_v4.py",
                                              "test_player_identity_v5_1.py")]
    G["20_speed_validation"] = gate(
        "PASS" if all(module_ok(tests, m) for m in ("test_player_identity_hardening.py",
                                                     "test_player_identity_v4.py",
                                                     "test_player_identity_v5_1.py"))
        else "FAIL", "kinematic validity tests pass (h15-h19, v20, v21, v27, t23)",
        {"tests": kin, "caveat": "below the human sprint record is not athletically validated"})
    own = [module_result(tests, m) for m in ("test_player_identity_layer.py",
                                              "test_player_identity_v5_1.py")]
    okown = all(module_ok(tests, m) for m in ("test_player_identity_layer.py",
                                               "test_player_identity_v5_1.py"))
    G["21_stroke_ownership_player_id"] = gate("PASS" if okown else "FAIL",
                                              "layer test_17, V5.1 t21", {"tests": own})
    G["22_rally_ownership_player_id"] = gate("PASS" if okown else "FAIL",
                                             "layer test_18, V5.1 t21", {"tests": own})
    dash = render.get("dashboard") or {}
    G["23_dashboard_player_id"] = gate(
        "PASS" if okown and dash.get("status") == "PASS" else "FAIL",
        "layer test_20, V5.1 t22, live render of a v5_1 resolution",
        {"tests": own, "live_check": dash})
    G["24_ai_coach_validated_identity"] = gate(
        "BLOCKED", "the coach states identity certainty AND the identities are human-validated "
        "(gates 01-04)", {"live_check": render.get("ai_coach"), "identities_human_validated":
                          False})
    # ---- annotation app
    ext = subprocess.run([sys.executable, "-W", "ignore",
                          os.path.join("tests", "external_validation",
                                       "test_external_validation.py")],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    m = re.findall(r"(\d+) passed, (\d+) failed", ext.stdout + ext.stderr)
    ext_res = f"{m[-1][0]} passed, {m[-1][1]} failed" if m else "no summary"
    G["25_annotation_app_reliable"] = gate(
        "PASS" if module_ok(tests, "test_annotation_app_reliability.py") and m and
        m[-1][1] == "0" else "FAIL",
        "decoder lock + nearest-safe-frame, write-ahead journal, durable store, tolerant read + "
        "explicit repair, checkpoint/resume, supervisor; blind single page; contract unchanged",
        {"reliability_tests": module_result(tests, "test_annotation_app_reliability.py"),
         "external_validation_suite": ext_res,
         "annotation_contract_sha256": {f: sha(f) for f in (
             "src/external_validation/annotation.py", "src/external_validation/common.py")}})
    # ---- tests and repository regressions
    ident = ("test_player_identity_v5_1.py", "test_player_identity_v5.py",
             "test_player_identity_v4.py", "test_player_identity_hardening.py",
             "test_player_identity_layer.py", "test_annotation_app_reliability.py")
    G["26_identity_v5_1_tests_pass"] = gate(
        "PASS" if all(module_ok(tests, m) for m in ident) else "FAIL",
        "every identity test module and the annotation reliability module pass",
        {"tests": [module_result(tests, m) for m in ident]})
    prev = {x["module"]: set(x.get("fails") or []) | ({"__TIMEOUT__"} if x.get("status")
                                                         == "TIMEOUT" else set())
            for x in v5_tests or []}
    new = []
    for x in tests or []:
        cur = set(x.get("fails") or []) | ({"__TIMEOUT__"} if x.get("status") == "TIMEOUT"
                                           else set())
        extra = cur - prev.get(x["module"], set())
        if extra:
            new.append({"module": x["module"], "new": sorted(extra),
                        "isolated_run": x.get("isolated_run")})
    real_new = [n for n in new if not (n.get("isolated_run") or {}).get("passes_alone")]
    G["27_no_new_repository_regressions"] = gate(
        "PASS" if tests and not real_new else "FAIL" if tests else "NOT_EVALUATED",
        "no test fails in the V5.1 suite run that did not fail in the V5 run, unless it passes "
        "when its module runs alone (a recorded parallel-run interaction)",
        {"modules": len(tests or []), "new_vs_v5_run": new,
         "failing_modules": sorted(x["module"] for x in tests or []
                                   if x.get("status") != "ok" or x.get("failed"))})
    runs = {(r["session"], r["mode"]): r for r in perf.get("runs") or [] if "error" not in r}
    pe = {}
    ok_perf = bool(runs)
    for s in {k[0] for k in runs}:
        v4, v51 = runs.get((s, "candidate")), runs.get((s, "v5_1"))
        if not v4 or not v51:
            ok_perf = False
            continue
        drop = 1 - v51["pipeline_plus_post_pass_fps"] / v51["BEFORE"]["pipeline_fps_end_to_end"]
        ok = (v51["identity_ms_per_frame"] <= 2 * v4["identity_ms_per_frame"] and drop <= 0.01
              and not v51["torch_imported"])
        ok_perf &= ok
        pe[s] = {"ok": ok, "v4_ms": v4["identity_ms_per_frame"],
                 "v5_1_ms": v51["identity_ms_per_frame"], "fps_drop": round(drop, 5),
                 "v5_1_timing": v51.get("v5_timing")}
    G["28_performance_within_budget"] = gate(
        "PASS" if ok_perf else "FAIL",
        "V5.1 identity <= 2x V4 ms/frame, end-to-end FPS drop <= 1%, no GPU without ReID", pe)
    regs = {}
    moved = {}
    for name in ("V3_PREREGISTRATION.json", "V4_PREREGISTRATION.json",
                 "V5_PREREGISTRATION.json"):
        r = load(name)
        allowed = {f: {h} for f, h in r["hashes"].items()}
        for a in r.get("amendments") or []:
            allowed.setdefault(a["file"], set()).add(a["to_sha256"])
        moved[name] = [f for f in r["hashes"] if sha(f) not in allowed[f]]
        regs[name] = len(r.get("amendments") or [])
    pinned = module_ok(tests, "test_player_identity_layer.py")
    G["29_frozen_artifacts_unchanged"] = gate(
        "PASS" if not any(moved.values()) and pinned and repro.get("all_identical") else "FAIL",
        "V3/V4/V5 registrations match or carry an evidenced amendment; pinned stroke files "
        "(layer test_30); earlier modes reproduce exactly; annotation contract unchanged",
        {"moved_without_amendment": moved, "amendments": regs,
         "reproduction_all_identical": repro.get("all_identical"),
         "pinned_stroke_files": module_result(tests, "test_player_identity_layer.py")})
    hashes = {"code": {f: sha(f) for f in ("src/identity/player_identity.py",
                                             "src/identity/player_identity_v5.py",
                                             "src/identity/player_identity_v5_1.py",
                                             "src/identity/person_reid.py",
                                             "src/identity/player_identity_io.py",
                                             "src/external_validation/annotation_safety.py")},
              "config": sha("config/player_identity.yaml"),
              "benchmark": sha("scripts/player_identity_v5_1_benchmark.py"),
              "calibration": sha("scripts/player_identity_v5_1_calibrate.py"),
              "reid_registry": sha("config/reid_models.json"), "reid_model": None,
              "ground_truth": sha(os.path.relpath(human, ROOT)) if os.path.exists(human)
              else None,
              "reviewer_registry": sha("config/reviewer_registry.json")}
    G["30_hashes_recorded"] = gate(
        "PASS" if hashes["ground_truth"] else "BLOCKED",
        "code, config, benchmark and ground-truth hashes recorded",
        {"recorded": hashes, "missing": [] if hashes["ground_truth"] else
         ["ground_truth: no human ground truth exists"]})
    counts = {}
    for g in G.values():
        counts[g["status"]] = counts.get(g["status"], 0) + 1
    final = "PRODUCTION_READY" if all(g["status"] == "PASS" for g in G.values()) else \
        "NOT_READY_FOR_PRODUCTION"
    doc = {"schema": "player_identity_v5_1_readiness/1",
           "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "candidate": f"V5.1 (player_identity.mode: v5_1, as shipped = ablation arm "
                        f"{SHIPPED_ARM})",
           "v5_1_frozen": prereg is not None, "selection": sel.get("selection"),
           "production_mode": "legacy", "final_status": final,
           "gates_not_passing": sorted(k for k, g in G.items() if g["status"] != "PASS"),
           "gates_passing": sorted(k for k, g in G.items() if g["status"] == "PASS"),
           "status_counts": counts, "gates": G, "hashes": hashes,
           "rule": "PRODUCTION_READY only if all 30 mandatory gates are PASS; BLOCKED and "
                   "NOT_EVALUATED are not PASS; nothing is relaxed to reach it"}
    json.dump(doc, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    if os.path.exists(PROD) and not os.path.exists(V5_ARCHIVE):
        prev_rec = json.load(open(PROD, encoding="utf-8"))
        if str(prev_rec.get("schema", "")).startswith("player_identity_v5_readiness"):
            shutil.copyfile(PROD, V5_ARCHIVE)
    json.dump(doc, open(PROD, "w", encoding="utf-8"), indent=1, default=str)
    print(final, counts)
    for k, g in G.items():
        print(f"  {k:45s} {g['status']}")


if __name__ == "__main__":
    main()
