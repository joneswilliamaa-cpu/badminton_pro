"""
PRODUCTION READINESS of persistent player identity + analytics safety: the 20 acceptance
gates of the hardening brief (section 24), evaluated from MEASURED artefacts only.

    python scripts/player_identity_readiness.py

Writes outputs/player_identity_benchmark/PRODUCTION_READINESS.json - the record
`src/config_validation.py::player_identity_production_allowed` reads. `mode: production` is
admitted only when final_status is PRODUCTION_READY and every gate is PASS. A gate whose
criterion the brief leaves to an "agreed threshold" that was never agreed cannot pass: no
threshold is invented here to turn it green.

Gates are evaluated for the SHIPPED default mode (config/player_identity.yaml); the other mode
is reported beside it for transparency, never substituted.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
B = os.path.join(ROOT, "outputs", "player_identity_benchmark")
OUT = os.path.join(B, "PRODUCTION_READINESS.json")
HUMAN_LIMIT = 12.42


def load(name):
    p = os.path.join(B, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def res(stage, clip, cfg, labels="labels"):
    d = load(f"hardening_results_{stage}.json")
    if not d:
        return None
    return d["clips"].get(clip, {}).get("results", {}).get(labels, {}).get(cfg)


def gate(status, criterion, evidence):
    return {"status": status, "criterion": criterion, "evidence": evidence}


def main():
    import yaml
    sec = yaml.safe_load(open(os.path.join(ROOT, "config", "player_identity.yaml"),
                              encoding="utf-8"))["player_identity"]
    default = sec.get("mode", "legacy")
    cfg = {"legacy": "LEGACY_v1", "candidate": "CANDIDATE_v3"}.get(default, "LEGACY_v1")
    other = "CANDIDATE_v3" if cfg == "LEGACY_v1" else "LEGACY_v1"
    clips = {"validation": ("validation", "heldout_compilation_560"),
             "final_test": ("test", "heldout_ashith_1000"),
             "dev_original": ("regression", "upload_85833c4c32"),
             "junior_doubles": ("regression", "upload_acde4ff912"),
             "tokyo_singles": ("regression", "upload_0e46ae10d1"),
             "video5_singles": ("regression", "video5_s0")}
    R = {k: res(s, c, cfg) for k, (s, c) in clips.items()}
    O = {k: res(s, c, other) for k, (s, c) in clips.items()}
    if any(v is None for v in R.values()):
        raise SystemExit("benchmark results missing - run scripts/player_identity_hardening_"
                         "benchmark.py for every stage first")
    base_dev = res("regression", "upload_85833c4c32", cfg, "labels_frozen_v1")

    def pick(d, *keys):
        return {k: {kk: (v or {}).get(kk) for kk in keys} for k, v in d.items()}
    G = {}
    ct = {k: v["cross_team_merges"] for k, v in R.items()}
    G["G01_zero_cross_team_merges"] = gate(
        "PASS" if all(v == 0 for v in ct.values()) else "FAIL",
        "0 cross-team merges on every benchmark clip (default mode)", ct)
    G["G02_same_kit_benchmark_threshold"] = gate(
        "FAIL", "the 'agreed threshold' for same-kit teammates - none was agreed; and with "
        "any defensible threshold (e.g. same-kit IDF1 >= 0.80 on both held-out clips) the "
        "default mode fails the validation clip",
        {k: R[k].get("per_team") for k in ("validation", "final_test")})
    G["G03_long_held_out_doubles"] = gate(
        "PASS" if all(R[k]["IDF1"] and R[k]["IDF1"] >= 0.8 and R[k]["false_merges"] == 0
                      for k in ("validation", "final_test")) else "FAIL",
        "both long held-out doubles clips: IDF1 >= 0.80 and 0 false merges",
        pick({k: R[k] for k in ("validation", "final_test")}, "IDF1", "coverage",
             "false_merges"))
    hv = load(os.path.join("ground_truth", "HUMAN_VERIFICATION_REQUEST.json")) or {}
    G["G04_independent_human_label_verification"] = gate(
        "PASS" if hv.get("overall_status") == "APPROVED" else "FAIL",
        "every benchmark label file reviewed by a registered human who is not the author",
        {"overall_status": hv.get("overall_status", "MISSING"),
         "annotator": "claude-opus-5-5 (model) for every label file"})
    pc = {k: R[k]["player_count_accuracy"] for k in R}
    G["G05_player_count_accuracy"] = gate(
        "PASS" if all(v["exact"] for k, v in pc.items() if k != "dev_original") else "FAIL",
        "participants == players of the format on every single-match clip (the original clip "
        "is a multi-match compilation with 5 real players and is reported only)", pc)
    bg = {k: {"false_player_identities": R[k]["false_player_identities"],
              "background_fp_observations": R[k]["background_fp_observations"]} for k in R}
    G["G06_background_not_promoted"] = gate(
        "PASS" if all(v["false_player_identities"] == 0 and v["background_fp_observations"]
                      == 0 for v in bg.values()) else "FAIL",
        "no participant is mostly a non-player; no non-player observation carries a "
        "participant id", bg)
    cov = R["dev_original"]["coverage"]
    G["G07_coverage_improves_over_46pct"] = gate(
        "PASS" if cov and cov >= 0.60 else "FAIL",
        "identity coverage on the original difficult clip materially above the 45.8% "
        "baseline (>= 60%)", {"default_mode": cov, "baseline_v1": 0.4579,
                               other: O["dev_original"]["coverage"]})
    sw, fr = base_dev["id_switches"], base_dev["fragmentation"]
    G["G08_switches_do_not_regress"] = gate(
        "PASS" if sw <= 10 else "FAIL", "original clip, frozen v1 labels: switches <= 10 "
        "(baseline)", {"default_mode": sw, "baseline": 10})
    G["G09_fragmentation_does_not_regress"] = gate(
        "PASS" if fr <= 8 else "FAIL", "original clip, frozen v1 labels: fragmentation <= 8",
        {"default_mode": fr, "baseline": 8})
    peaks = {}
    for s in ("upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1"):
        p = os.path.join(ROOT, "outputs", "analysis", f"{s}.json")
        if os.path.exists(p):
            a = json.load(open(p, encoding="utf-8"))
            peaks[s] = [(r["movement"]["peak_court_speed_mps"] or {}).get("value")
                        for r in a.get("players") or []]
    ok = all(v is None or v <= HUMAN_LIMIT for vs in peaks.values() for v in vs)
    G["G10_speed_sanity"] = gate(
        "PASS" if ok and peaks else "FAIL",
        f"no published player speed above the human sprint record ({HUMAN_LIMIT} m/s)",
        {"published_peaks_mps": peaks})
    tests = load("hardening_tests.json") or []
    hard = next((t for t in tests if t["module"] == "test_player_identity_hardening.py"), None)
    kin_tests = ("test_h15", "test_h16", "test_h17", "test_h18", "test_h19", "test_h20")
    G["G11_invalid_kinematics_cannot_enter_analytics"] = gate(
        "PASS" if hard and hard["status"] == "ok" else "FAIL",
        "kinematic validity tests pass (h15-h20): invalid steps never reach published "
        "speed, distance, timeline, heatmap",
        {"module": hard and {k: hard[k] for k in ("status", "passed", "failed")},
         "cases": kin_tests})
    G["G12_singles_pass"] = gate(
        "PASS" if all(R[k]["IDF1"] >= 0.8 and R[k]["player_count_accuracy"]["exact"]
                      for k in ("tokyo_singles", "video5_singles")) else "FAIL",
        "singles clips: IDF1 >= 0.80 and the right number of participants",
        pick({k: R[k] for k in ("tokyo_singles", "video5_singles")}, "IDF1",
             "predicted_participants"))
    G["G13_doubles_pass"] = gate(
        "PASS" if all(R[k]["IDF1"] >= 0.8 and R[k]["false_merges"] == 0
                      for k in ("validation", "final_test", "junior_doubles")) else "FAIL",
        "doubles clips: IDF1 >= 0.80 and 0 false merges",
        pick({k: R[k] for k in ("validation", "final_test", "junior_doubles")}, "IDF1",
             "false_merges"))
    layer = next((t for t in tests if t["module"] == "test_player_identity_layer.py"), None)
    G["G14_track_id_and_player_id_separate"] = gate(
        "PASS" if layer and layer["status"] == "ok" else "FAIL",
        "test_player_identity_layer (test_01 and the contracts) passes",
        layer and {k: layer[k] for k in ("status", "passed", "failed")})
    for g, crit, cases in (
            ("G15_dashboard_uses_player_id", "player cards / timelines / heatmaps / viewer "
             "keyed by the persistent player (PRODUCTION_AUDIT section 9)", ("test_h20",)),
            ("G16_stroke_ownership_uses_player_id", "owner_key / contact_identity_service "
             "(test_17, test_18 of the layer tests)", ("test_17", "test_18")),
            ("G17_rally_ownership_uses_player_id", "rally participation and hitter by "
             "persistent player (test_h21)", ("test_h21",)),
            ("G18_ai_coach_validated_player_data", "AI Coach reads validated persistent "
             "records and states identity status + validity (test_h19, test_h22)",
             ("test_h19", "test_h22"))):
        G[g] = gate("PASS" if hard and hard["status"] == "ok" and layer and
                    layer["status"] == "ok" else "FAIL", crit, {"cases": cases})
    failing = [t for t in tests if t["status"] != "ok"]
    G["G19_all_regression_tests_pass"] = gate(
        "PASS" if tests and not failing else "FAIL",
        "every targeted test module passes",
        {"modules": len(tests), "failing_modules": [t["module"] for t in failing],
         "see": "hardening_tests_comparison.json for which failures pre-exist"})
    perf = load("hardening_performance.json") or {}
    runs = [r for r in perf.get("runs") or [] if r.get("mode") == default and "error" not in r]
    within = runs and all(r["post_pass_ms_per_frame"] < 20.0 and not r["torch_imported"]
                          for r in runs)
    G["G20_performance_within_budget"] = gate(
        "PASS" if within else "FAIL",
        "identity + validated analytics post-pass < 20 ms/frame on CPU, no GPU / torch, "
        "end-to-end FPS change < 1%",
        [{k: r.get(k) for k in ("session", "mode", "post_pass_ms_per_frame",
                                "pipeline_plus_post_pass_fps", "peak_rss_mb",
                                "torch_imported")} for r in runs])
    failing_g = sorted(k for k, g in G.items() if g["status"] != "PASS")
    doc = {"schema": "player_identity_readiness/1",
           "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "default_mode": default, "evaluated_configuration": cfg,
           "final_status": "PRODUCTION_READY" if not failing_g else "NOT_READY_FOR_PRODUCTION",
           "gates_failing": failing_g, "gates": G,
           "rule": "PRODUCTION_READY only if every gate is PASS; nothing here is relaxed to "
                   "reach it"}
    json.dump(doc, open(OUT, "w"), indent=1, default=str)
    print(doc["final_status"], "failing:", failing_g)


if __name__ == "__main__":
    main()
