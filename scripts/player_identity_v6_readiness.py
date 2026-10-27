"""
Identity V6 production readiness: the 34 mandatory gates of the V6 brief (section 47),
evaluated from measured artefacts only.

    python scripts/player_identity_v6_readiness.py

PRODUCTION_READY only if every gate is PASS. BLOCKED (a precondition does not exist) and
NOT_EVALUATED (the primary evidence - the human-labelled final test - does not exist) are not
PASS. Nothing is relaxed to reach a status.

THE CANDIDATE: the ablation's selected arm (v6_selection.json). With none selected, the
reference candidate is arm D (V5.1 + embedding + jersey: V6 with every new source), because a
V6 without a source is V5.1 exactly and has nothing of its own to certify; the shipped
configuration (both sources off) is reported beside it. Supporting evidence is model-made.

Writes outputs/player_identity_benchmark/V6_READINESS.json and PRODUCTION_READINESS.json (the
record the production guard reads; the V5.1 record it replaces is kept once as
PRODUCTION_READINESS_V5_1.json).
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
V51_ARCHIVE = os.path.join(B, "PRODUCTION_READINESS_V5_1.json")
OUT = os.path.join(B, "V6_READINESS.json")
REFERENCE_ARM = "D"
BASE = "A_V5_1"
SINGLES = ("video5_s0", "upload_0e46ae10d1")
DOUBLES = ("upload_85833c4c32", "upload_acde4ff912", "heldout_compilation_560",
           "heldout_ashith_1000")
ARM_SOURCES = {"B": ("reid",), "C": ("jersey",), "D": ("reid", "jersey"),
               "E": ("reid", "jersey")}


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
    sel = load("v6_selection.json") or {}
    prereg = load("V6_PREREGISTRATION.json")
    tests = load("v6_tests.json")
    prev_tests = load("v5_1_tests.json")
    perf = load("v6_performance.json") or {}
    render = load("v6_render_verification.json") or {}
    repro = load("v6_reproduction.json") or {}
    live = load("v6_annotation_live_check.json") or {}
    calib = load("v6_dev_selection.json") or {}
    reid_b = load("v6_reid_benchmark.json") or {}
    jersey_b = load("v6_jersey_benchmark.json") or {}
    reg = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                         encoding="utf-8"))
    active = [r for r in reg.get("reviewers") or [] if r.get("status") == "ACTIVE"]
    scoped = [r["reviewer_id"] for r in active
              if "player_identity_annotation" in (r.get("scope") or [])]
    human = os.path.join(GT, "FROZEN_HUMAN_VERIFIED_V2.json")
    clips = sel.get("clips") or {}
    selected = (sel.get("selection") or {}).get("selected")
    cand = selected or REFERENCE_ARM
    arm_gates = (sel.get("gates") or {}).get(cand) or {}
    providers = sel.get("providers") or {}
    G = {}

    def sup(name, arm=cand):
        return (clips.get(name) or {}).get("results", {}).get(arm) or {}

    labelled = [n for n, c in clips.items() if c.get("role") != "LABEL_FREE"]
    nf = ("the human-labelled final test has not been scored (V6 not frozen; reviewer gate "
          "BLOCKED)")
    # ---- 1-5 human ground truth
    G["01_two_independent_human_reviewers"] = gate(
        "PASS" if len(set(scoped)) >= 2 else "BLOCKED",
        "two distinct ACTIVE reviewers labelled the packets independently",
        {"active_reviewers": len(active), "with_identity_annotation_scope": len(scoped)})
    G["02_identity_annotation_scope"] = gate(
        "PASS" if len(set(scoped)) >= 2 else "BLOCKED",
        "both reviewers hold `player_identity_annotation` in config/reviewer_registry.json",
        {"scoped_reviewers": len(scoped)})
    G["03_human_disagreement_resolved"] = gate(
        "PASS" if os.path.exists(human) else "BLOCKED",
        "every A/B disagreement has a recorded resolution", {"frozen": os.path.exists(human)})
    G["04_human_ground_truth_frozen"] = gate(
        "PASS" if os.path.exists(human) else "BLOCKED",
        "FROZEN_HUMAN_VERIFIED_V2.json pins every label file",
        {"file": os.path.relpath(human, ROOT), "exists": os.path.exists(human)})
    G["05_ground_truth_hash_recorded"] = gate(
        "PASS" if os.path.exists(human) else "BLOCKED",
        "the frozen human ground truth's sha256 is recorded",
        {"sha256": sha(os.path.relpath(human, ROOT)) if os.path.exists(human) else None})
    # ---- 6-7 model governance
    for num, kind in (("06", "reid"), ("07", "jersey")):
        used = kind in ARM_SOURCES.get(cand, ())
        p = providers.get(kind) or {}
        ok = (not used) or p.get("approved_for_identity")
        G[f"{num}_{'reid' if kind == 'reid' else 'ocr'}_model_approved_if_used"] = gate(
            "PASS" if ok else "BLOCKED",
            f"the candidate's {kind} provider is APPROVED (approved_by, approved_at) in its "
            "registry",
            {"candidate_arm": cand, "uses_it": used, "provider": p.get("name"),
             "approval": p.get("approval"),
             "shipped_configuration": f"{kind}.enabled false (not used)"})
    # ---- 8 F-V5-1
    dg1 = arm_gates.get("DG1_F_V5_1_not_reintroduced") or {}
    v6_ok = module_ok(tests, "test_player_identity_v6.py")
    G["08_F_V5_1_regression"] = gate(
        "PASS" if dg1.get("status") == "PASS" and v6_ok else "FAIL",
        "the permanent F-V5-1 tests (v03 no unsafe merge without readable jersey, v04 / v05 "
        "correct names recover teammates / correct a genuine switch) pass AND the candidate "
        "has 0 WRONG same-team cut links and 0 cut false merges on both development clips",
        {"tests": module_result(tests, "test_player_identity_v6.py"), "DG1": dg1,
         "labels": "MODEL_MADE"})
    # ---- 9-15, 18-21: primary evidence = human final test
    sk = {n: {a: (sup(n, a).get("same_kit") or {}) for a in ("V5", BASE, "B", "C", "D", "E")}
          for n in labelled}
    G["09_same_kit_false_merges_within_threshold"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {a: {"teammate_swaps": v.get("teammate_swaps"),
                               "same_team_merges": v.get("same_team_merges"),
                               "same_kit_IDF1": v.get("IDF1")} for a, v in x.items()}
                       for n, x in sk.items()}})
    G["10_cross_team_false_merges_zero"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: sup(n).get("cross_team_merges") for n in labelled}})
    G["11_camera_cut_recovery_improves_materially"] = gate("NOT_EVALUATED", nf, {
        "supporting_dev_gate_DG6": arm_gates.get("DG6_material_cut_recovery"),
        "reidentified": {n: {a: f"{sup(n, a).get('successful_reidentifications')}/"
                                f"{sup(n, a).get('returning_with_prior_id')}"
                             for a in (BASE, cand)} for n in labelled}})
    G["12_coverage_improves_materially_over_V5_1"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V5.1": sup(n, BASE).get("coverage"), cand: sup(n).get("coverage")}
                       for n in labelled}})
    G["13_idf1_no_material_regression"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V5.1": sup(n, BASE).get("IDF1"), cand: sup(n).get("IDF1")}
                       for n in labelled}})
    G["14_precision_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V5.1": sup(n, BASE).get("IDP"), cand: sup(n).get("IDP")}
                       for n in labelled}})
    G["15_recall_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V5.1": sup(n, BASE).get("IDR"), cand: sup(n).get("IDR")}
                       for n in labelled}})

    def no_regress(names):
        return all((sup(n).get("IDF1") or 0) >= (sup(n, BASE).get("IDF1") or 0) - 0.02 and
                   sup(n).get("predicted_participants", 99) <=
                   sup(n, BASE).get("predicted_participants", 0) for n in names)
    for num, nm, names in (("16", "singles", SINGLES), ("17", "doubles", DOUBLES)):
        have = all(sup(n) for n in names)
        G[f"{num}_{nm}_does_not_regress"] = gate(
            ("PASS" if no_regress(names) else "FAIL") if have else "NOT_EVALUATED",
            f"every labelled {nm} clip: IDF1 >= V5.1 - 0.02 and participants <= V5.1 "
            "(model-made labels)",
            {n: {"V5.1": sup(n, BASE).get("IDF1"), cand: sup(n).get("IDF1"),
                 "participants": sup(n).get("predicted_participants")} for n in names})
    G["18_player_count_accuracy"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: sup(n).get("predicted_participants") for n in labelled}})
    G["19_background_false_players_zero"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: sup(n).get("background_fp_observations") for n in labelled}})
    G["20_identity_switches_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V5.1": sup(n, BASE).get("id_switches"),
                           cand: sup(n).get("id_switches")} for n in labelled}})
    G["21_fragmentation_acceptable"] = gate("NOT_EVALUATED", nf, {
        "supporting": {n: {"V5.1": sup(n, BASE).get("fragmentation"),
                           cand: sup(n).get("fragmentation")} for n in labelled}})
    # ---- 22-26 downstream
    kin = ("test_player_identity_hardening.py", "test_player_identity_v4.py",
           "test_player_identity_v5_1.py", "test_player_identity_v6.py")
    G["22_speed_validation"] = gate(
        "PASS" if all(module_ok(tests, m) for m in kin) else "FAIL",
        "kinematic validity tests pass (hardening h15-h19, V4 v20/v21/v27, V5.1 t23, V6 v15 / "
        "v20)", {"tests": [module_result(tests, m) for m in kin],
                 "caveat": "below the human sprint record is not athletically validated"})
    own = ("test_player_identity_layer.py", "test_player_identity_v6.py")
    okown = all(module_ok(tests, m) for m in own)
    G["23_stroke_ownership_persistent_player_id"] = gate(
        "PASS" if okown else "FAIL", "layer test_17, V6 v15",
        {"tests": [module_result(tests, m) for m in own]})
    G["24_rally_ownership_persistent_player_id"] = gate(
        "PASS" if okown else "FAIL", "layer test_18, V6 v15",
        {"tests": [module_result(tests, m) for m in own]})
    dash = render.get("dashboard") or {}
    G["25_dashboard_persistent_player_id"] = gate(
        "PASS" if okown and dash.get("status") == "PASS" else "FAIL",
        "layer test_20, V6 v15 / v20, live render of a v6 resolution",
        {"tests": [module_result(tests, m) for m in own], "live_check": dash})
    coach = render.get("ai_coach") or {}
    G["26_ai_coach_reports_identity_uncertainty"] = gate(
        "PASS" if v6_ok and coach.get("status") == "PASS" else "FAIL",
        "the coach states identity certainty / uncertainty and that identity is NOT "
        "human-validated (V6 v20, live coach context of a v6 resolution)",
        {"live_check": coach, "note": "reporting uncertainty correctly does not make the "
                                      "identities validated (gates 01-05)"})
    # ---- 27 annotation
    ext = subprocess.run([sys.executable, "-W", "ignore",
                          os.path.join("tests", "external_validation",
                                       "test_external_validation.py")],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    m = re.findall(r"(\d+) passed, (\d+) failed", ext.stdout + ext.stderr)
    ext_res = f"{m[-1][0]} passed, {m[-1][1]} failed" if m else "no summary"
    live_ok = all(str(v).startswith("PASS") for k, v in (live.get("results") or {}).items()
                  if k != "live_8533_not_opened")
    G["27_annotation_system_reliable"] = gate(
        "PASS" if module_ok(tests, "test_annotation_app_reliability.py") and m and
        m[-1][1] == "0" and live and live_ok else "FAIL",
        "reliability tests; external-validation suite; LIVE sandboxed crash / restart: "
        "position, draft, labels, blind single page; real store untouched",
        {"reliability_tests": module_result(tests, "test_annotation_app_reliability.py"),
         "external_validation_suite": ext_res, "live_check": live.get("results"),
         "limitation_not_fixed": live.get("finding_not_fixed"),
         "annotation_contract_sha256": {f: sha(f) for f in (
             "src/external_validation/annotation.py", "src/external_validation/common.py")}})
    # ---- 28-29 tests
    ident = ("test_player_identity_v6.py", "test_player_identity_v5_1.py",
             "test_player_identity_v5.py", "test_player_identity_v4.py",
             "test_player_identity_hardening.py", "test_player_identity_layer.py",
             "test_annotation_app_reliability.py")
    G["28_v6_tests_pass"] = gate(
        "PASS" if all(module_ok(tests, mm) for mm in ident) else "FAIL",
        "the V6 module and every identity / annotation-reliability module pass",
        {"tests": [module_result(tests, mm) for mm in ident]})
    prev = {x["module"]: set(x.get("fails") or []) | ({"__TIMEOUT__"} if x.get("status")
                                                         == "TIMEOUT" else set())
            for x in prev_tests or []}
    new = []
    for x in tests or []:
        cur = set(x.get("fails") or []) | ({"__TIMEOUT__"} if x.get("status") == "TIMEOUT"
                                           else set())
        extra = cur - prev.get(x["module"], set())
        if extra:
            new.append({"module": x["module"], "new": sorted(extra),
                        "isolated_run": x.get("isolated_run")})
    real_new = [n for n in new if not (n.get("isolated_run") or {}).get("passes_alone")]
    G["29_no_new_repository_regressions"] = gate(
        "PASS" if tests and not real_new else "FAIL" if tests else "NOT_EVALUATED",
        "no test fails in the V6 suite run that did not fail in the V5.1 run, unless it passes "
        "when its module runs alone (a recorded parallel-run interaction)",
        {"modules": len(tests or []), "new_vs_v5_1_run": new,
         "failing_modules": sorted(x["module"] for x in tests or []
                                   if x.get("status") != "ok" or x.get("failed"))})
    # ---- 30 performance
    runs = {(r["session"], r["mode"]): r for r in perf.get("runs") or [] if "error" not in r}
    cand_mode = "v6_eval_full" if ARM_SOURCES.get(cand) else "v6"
    pe, ok_perf = {}, bool(runs)
    for s in sorted({k[0] for k in runs}):
        v4, v6, full = runs.get((s, "candidate")), runs.get((s, "v6")), \
            runs.get((s, "v6_eval_full"))
        c = runs.get((s, cand_mode))
        if not v4 or not c:
            ok_perf = False
            continue
        drop = 1 - c["pipeline_plus_post_pass_fps"] / c["BEFORE"]["pipeline_fps_end_to_end"]
        ok = c["identity_ms_per_frame"] <= 2 * v4["identity_ms_per_frame"] and drop <= 0.01
        ok_perf &= ok
        pe[s] = {"ok": ok, "candidate_mode": cand_mode, "v4_ms": v4["identity_ms_per_frame"],
                 "v6_shipped_ms": (v6 or {}).get("identity_ms_per_frame"),
                 "v6_full_ms": (full or {}).get("identity_ms_per_frame"),
                 "candidate_fps_drop": round(drop, 5), "v6_full": (full or {}).get("v6"),
                 "peak_rss_mb": c.get("peak_rss_mb")}
    G["30_performance_within_budget"] = gate(
        "PASS" if ok_perf else "FAIL",
        "the candidate's identity ms/frame <= 2x V4 and end-to-end FPS drop <= 1% (the V5.1 "
        "budget, unchanged)", pe)
    # ---- 31 frozen artifacts
    regs, moved = {}, {}
    for name in ("V3_PREREGISTRATION.json", "V4_PREREGISTRATION.json",
                 "V5_PREREGISTRATION.json"):
        r = load(name)
        allowed = {f: {h} for f, h in r["hashes"].items()}
        for a in r.get("amendments") or []:
            allowed.setdefault(a["file"], set()).add(a["to_sha256"])
        moved[name] = [f for f in r["hashes"] if sha(f) not in allowed[f]]
        regs[name] = len(r.get("amendments") or [])
    pinned = module_ok(tests, "test_player_identity_layer.py")
    G["31_frozen_artifacts_unchanged"] = gate(
        "PASS" if not any(moved.values()) and pinned and repro.get("all_identical") else "FAIL",
        "V3/V4/V5 registrations match or carry an evidenced amendment; pinned stroke files "
        "(layer test_30); every earlier mode and V5.1 arm reproduces exactly; annotation "
        "contract unchanged",
        {"moved_without_amendment": moved, "amendments": regs,
         "reproduction_all_identical": repro.get("all_identical"),
         "pinned_stroke_files": module_result(tests, "test_player_identity_layer.py")})
    # ---- 32 hashes
    hashes = {"code": {f: sha(f) for f in (
        "src/identity/player_identity.py", "src/identity/player_identity_v5.py",
        "src/identity/player_identity_v5_1.py", "src/identity/player_identity_v6.py",
        "src/identity/player_identity_v6_evidence.py", "src/identity/player_identity_v6_crops.py",
        "src/identity/player_identity_io.py", "src/config_validation.py")},
        "config": sha("config/player_identity.yaml"),
        "config_digest_v6_shipped": None,
        "reid_registry": sha("config/player_identity_reid.yaml"),
        "reid_checkpoint": (reid_b.get("candidate_sha256") or
                            "3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4"),
        "ocr_registry": sha("config/player_identity_jersey.yaml"),
        "ocr_model_blob": "ed12a4674d727a74ac4816c906094ea9d3119fbea46ca93288c3ce4ffbe38c55",
        "benchmark": sha("scripts/player_identity_v6_benchmark.py"),
        "benchmark_results": sha("outputs/player_identity_benchmark/v6_selection.json"),
        "calibration": sha("scripts/player_identity_v6_calibrate.py"),
        "ground_truth": sha(os.path.relpath(human, ROOT)) if os.path.exists(human) else None,
        "reviewer_registry": sha("config/reviewer_registry.json")}
    try:
        from src.identity import player_identity as PI
        import yaml
        sec = yaml.safe_load(open(os.path.join(ROOT, "config", "player_identity.yaml"),
                                  encoding="utf-8"))["player_identity"]
        hashes["config_digest_v6_shipped"] = PI.config_digest(
            PI.merge_config(dict(sec, mode="v6")))
    except Exception as exc:                                             # noqa: BLE001
        hashes["config_digest_v6_shipped"] = f"unavailable: {exc}"
    G["32_code_config_model_hashes_recorded"] = gate(
        "PASS" if hashes["ground_truth"] else "BLOCKED",
        "code, configuration, model, benchmark and ground-truth hashes recorded",
        {"recorded": hashes, "missing": [] if hashes["ground_truth"] else
         ["ground_truth: no human ground truth exists"]})
    # ---- 33-34 final test
    final_files = [p for p in os.listdir(B) if p.startswith("v4_test_compilation_900")]
    G["33_final_test_scored_exactly_once"] = gate(
        "BLOCKED", "v6_results_final.json written once after V6_PREREGISTRATION.json",
        {"v6_frozen": prereg is not None, "final_test_identity_outputs": final_files,
         "why_not_frozen": "selection: " + json.dumps(sel.get("selection")),
         "reviewer_gate": "BLOCKED" if len(set(scoped)) < 2 else "READY"})
    G["34_no_tuning_after_final_test"] = gate(
        "NOT_EVALUATED", "can only be shown once the final test has been scored (gate 33)",
        {"final_test_untouched": not final_files and not os.path.exists(
            os.path.join(B, "v6_results_final.json"))})
    counts = {}
    for g in G.values():
        counts[g["status"]] = counts.get(g["status"], 0) + 1
    final = "PRODUCTION_READY" if all(g["status"] == "PASS" for g in G.values()) else \
        "NOT_READY_FOR_PRODUCTION"
    doc = {"schema": "player_identity_v6_readiness/1",
           "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "candidate": (f"ablation arm {cand} (" + ("selected" if selected else
                         "reference: no arm was selected") + ")"),
           "shipped_configuration": "mode v6 with jersey and embedding OFF = V5.1 exactly",
           "v6_frozen": prereg is not None, "selection": sel.get("selection"),
           "calibration": {k: calib.get(k) for k in ("status", "config_values",
                                                     "threshold_independent_false_recognitions")},
           "production_mode": "legacy", "final_status": final,
           "gates_not_passing": sorted(k for k, g in G.items() if g["status"] != "PASS"),
           "gates_passing": sorted(k for k, g in G.items() if g["status"] == "PASS"),
           "status_counts": counts, "gates": G, "hashes": hashes,
           "rule": "PRODUCTION_READY only if all 34 mandatory gates are PASS; BLOCKED and "
                   "NOT_EVALUATED are not PASS; nothing is relaxed to reach it"}
    json.dump(doc, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    if os.path.exists(PROD) and not os.path.exists(V51_ARCHIVE):
        prev_rec = json.load(open(PROD, encoding="utf-8"))
        if str(prev_rec.get("schema", "")).startswith("player_identity_v5_1_readiness"):
            shutil.copyfile(PROD, V51_ARCHIVE)
    json.dump(doc, open(PROD, "w", encoding="utf-8"), indent=1, default=str)
    print(final, counts)
    for k, g in G.items():
        print(f"  {k:48s} {g['status']}")


if __name__ == "__main__":
    main()
