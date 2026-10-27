"""
PRODUCTION READINESS of identity V5 (mode: v5): the 26 mandatory gates of the V5 brief
(section 31), evaluated from MEASURED artefacts only.

    python scripts/player_identity_v5_readiness.py

Writes outputs/player_identity_benchmark/V5_READINESS.json and PRODUCTION_READINESS.json (the
record src/config_validation.py::player_identity_production_allowed reads; the V4 record it
replaces is kept as PRODUCTION_READINESS_V4.json).

    PASS            the gate's primary evidence exists and satisfies the declared criterion
    FAIL            it does not
    BLOCKED         a precondition outside engineering is missing (human reviewers)
    NOT_EVALUATED   the primary evidence (the human-labelled final test) does not exist yet
Only PASS is a pass. Supporting evidence (development / regression / consumed / label-free
new footage) is reported beside each accuracy gate and never substituted for it.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
B = os.path.join(ROOT, "outputs", "player_identity_benchmark")
OUT = os.path.join(B, "V5_READINESS.json")
PROD = os.path.join(B, "PRODUCTION_READINESS.json")
V4_ARCHIVE = os.path.join(B, "PRODUCTION_READINESS_V4.json")
HUMAN_LIMIT = 12.42


def load(name):
    p = os.path.join(B, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def gate(status, criterion, evidence, supporting=None):
    g = {"status": status, "criterion": criterion, "evidence": evidence}
    if supporting is not None:
        g["supporting_evidence"] = supporting
    return g


def results():
    """{clip: {"role", "labels", "format", arm: metrics}} for every scored labelled clip."""
    out = {}
    for name, status in (("v5_selection.json", "MODEL_MADE"),
                         ("v5_results_consumed.json", "MODEL_MADE, CONSUMED"),
                         ("v5_results_final.json", "HUMAN_VERIFIED_V2")):
        d = load(name) or {}
        for clip, c in (d.get("clips") or {}).items():
            out[clip] = {"role": c["meta"]["role"], "format": c["meta"]["format"],
                         "labels": status, **c["results"]}
    return out


def main():
    VB5 = _load("player_identity_v5_benchmark")
    G5 = VB5.GATES
    R = results()
    final = [c for c, r in R.items() if r["role"] == "NEW_FINAL_TEST"]
    new = load("v5_results_newfootage.json") or {}
    G = {}

    # 1-4 human ground truth
    ok, rev = VB5.reviewers_ready()
    fz, why = VB5.human_gt_frozen()
    req = load(os.path.join("ground_truth", "HUMAN_VERIFICATION_REQUEST.json")) or {}
    human_ev = {"reviewer_gate": rev, "frozen_ground_truth": None if fz is None else
                fz.get("version"), "refusal": why,
                "request_status": (req.get("v4_new_footage") or {}).get("status"),
                "label_packets": {k: v.get("raw_tracks_to_label") for k, v in
                                  ((req.get("v4_new_footage") or {}).get("clips") or {}).items()}}
    blocked = "BLOCKED" if not ok else "FAIL"
    G["G01_two_independent_human_annotators"] = gate("PASS" if fz else blocked,
                                                     G5["G01_two_independent_human_annotators"],
                                                     human_ev)
    G["G02_identity_annotation_scope"] = gate("PASS" if ok else "BLOCKED",
                                              G5["G02_identity_annotation_scope"], rev)
    G["G03_disagreements_resolved"] = gate(
        "PASS" if fz and fz.get("resolutions") is not None else blocked,
        G5["G03_disagreements_resolved"], {"frozen": fz is not None})
    G["G04_ground_truth_hash_frozen"] = gate("PASS" if fz else blocked,
                                             G5["G04_ground_truth_hash_frozen"],
                                             {"file": "ground_truth/FROZEN_HUMAN_VERIFIED_V2.json",
                                              "exists": fz is not None})
    # 5-7 held-out discipline
    perc = os.path.join(B, "perception", "v4_test_compilation_900.jsonl")
    touched = [f for f in os.listdir(B) if f.startswith("v4_test_compilation_900_")
               and f.endswith("_resolution.json")]
    G["G05_new_held_out_test_exists"] = gate(
        "PASS" if os.path.exists(perc) and not touched else "FAIL",
        G5["G05_new_held_out_test_exists"],
        {"perception": os.path.exists(perc), "identity_resolutions_of_it": touched})
    G["G06_v5_evaluated_once_on_held_out"] = gate(
        "PASS" if final else "NOT_EVALUATED", G5["G06_v5_evaluated_once_on_held_out"],
        {"v5_results_final.json": bool(final)})
    reg5 = load("V5_PREREGISTRATION.json") or {}
    G["G07_no_tuning_after_final"] = gate(
        "NOT_EVALUATED" if not final else
        ("PASS" if not reg5.get("amendments") else "FAIL"),
        G5["G07_no_tuning_after_final"],
        {"final_scored": bool(final), "v5_amendments": len(reg5.get("amendments") or [])})

    # 8-18 accuracy: primary evidence = the human-labelled final test
    def support(test):
        s = {}
        for c, r in R.items():
            if c in final or "V5" not in r:
                continue
            okk, w = test(c, r)
            s[c] = {"role": r["role"], "labels": r["labels"], "status": "PASS" if okk
                    else "FAIL", "why": w}
        return s

    def acc_gate(key, test):
        sup = support(test)
        if not final:
            return gate("NOT_EVALUATED", G5[key], "the human-labelled final test has not been "
                        "scored (blocked on the reviewer gate)", sup)
        res = {c: test(c, R[c]) for c in final}
        return gate("PASS" if all(o for o, _ in res.values()) else "FAIL", G5[key],
                    {c: {"ok": o, "why": w} for c, (o, w) in res.items()}, sup)

    def cut_test(c, r):
        v5, v4 = r["V5"], r["V4"]
        ev = v5.get("returning_events") or 0
        gain = (v5.get("successful_reidentifications") or 0) - (
            v4.get("successful_reidentifications") or 0)
        okk = ev > 0 and gain >= 0.2 * ev and (v5.get("cross_cut_false_merges") or 0) <= (
            v4.get("cross_cut_false_merges") or 0)
        return okk, (f"re-identified {v5.get('successful_reidentifications')}/{ev} vs V4 "
                     f"{v4.get('successful_reidentifications')}; cross-cut false merges "
                     f"{v5.get('cross_cut_false_merges')} vs {v4.get('cross_cut_false_merges')}")
    G["G08_camera_cut_recovery_improves"] = acc_gate("G08_camera_cut_recovery_improves",
                                                     cut_test)

    def same_kit(c, r):
        bad = []
        for team, v in (r["V5"].get("per_team") or {}).items():
            l4 = (r["V4"].get("per_team") or {}).get(team, {})
            if (v.get("IDF1") or 0) < 0.70:
                bad.append(f"{team} IDF1 {v.get('IDF1')} < 0.70")
            if (v.get("IDF1") or 0) < (l4.get("IDF1") or 0):
                bad.append(f"{team} IDF1 {v.get('IDF1')} < V4 {l4.get('IDF1')}")
        if r["V5"]["same_team_merges"] > r["V4"]["same_team_merges"]:
            bad.append("more same-team merges than V4")
        return not bad, bad
    G["G09_same_kit_acceptable"] = acc_gate("G09_same_kit_acceptable", same_kit)
    G["G10_cross_team_false_merges_zero"] = acc_gate(
        "G10_cross_team_false_merges_zero",
        lambda c, r: (r["V5"]["cross_team_merges"] == 0,
                      f"{r['V5']['cross_team_merges']} cross-team merges"))

    def no_regress(c, r):
        okk = (r["V5"]["IDF1"] or 0) >= (r["V4"]["IDF1"] or 0) - 0.02 and \
            r["V5"]["predicted_participants"] <= r["V4"]["predicted_participants"]
        return okk, (f"IDF1 {r['V5']['IDF1']} vs V4 {r['V4']['IDF1']}; participants "
                     f"{r['V5']['predicted_participants']} vs {r['V4']['predicted_participants']}")
    for key, fmt in (("G11_no_singles_regression", "singles"),
                     ("G12_no_doubles_regression", "doubles")):
        rows = {c: r for c, r in R.items() if r["format"] == fmt and "V5" in r}
        res = {c: no_regress(c, r) for c, r in rows.items()}
        G[key] = gate("PASS" if res and all(o for o, _ in res.values()) else "FAIL", G5[key],
                      {c: {"ok": o, "why": w, "labels": rows[c]["labels"]}
                       for c, (o, w) in res.items()})
    exp = {"singles": 2, "doubles": 4}
    G["G13_player_count_accuracy"] = acc_gate(
        "G13_player_count_accuracy",
        lambda c, r: (r["V5"]["predicted_participants"] == exp[r["format"]],
                      f"{r['V5']['predicted_participants']} participants, expected "
                      f"{exp[r['format']]} (V4 {r['V4']['predicted_participants']})"))
    G["G14_background_not_promoted"] = acc_gate(
        "G14_background_not_promoted",
        lambda c, r: (r["V5"].get("background_fp_observations", 0) == 0 and
                      r["V5"].get("false_player_identities", 0) == 0,
                      f"background ids {r['V5'].get('background_fp_observations')}, false "
                      f"player identities {r['V5'].get('false_player_identities')}"))
    G["G15_idf1_acceptable"] = acc_gate(
        "G15_idf1_acceptable",
        lambda c, r: ((r["V5"]["IDF1"] or 0) >= max(0.80, r["V4"]["IDF1"] or 0),
                      f"IDF1 {r['V5']['IDF1']} vs V4 {r['V4']['IDF1']}"))
    G["G16_coverage_materially_improves"] = acc_gate(
        "G16_coverage_materially_improves",
        lambda c, r: ((r["V5"].get("confirmed_identity_coverage") or 0) >=
                      max(0.60, (r["V4"].get("confirmed_identity_coverage") or 0) + 0.10),
                      f"confirmed coverage {r['V5'].get('confirmed_identity_coverage')} vs V4 "
                      f"{r['V4'].get('confirmed_identity_coverage')}"))
    G["G16_coverage_materially_improves"]["label_free_new_footage"] = {
        c: {a: {k: v["results"][a].get(k) for k in ("confirmed_identity_coverage",
                                                    "unconfirmed_share")}
            for a in v.get("results", {})}
        for c, v in (new.get("clips") or {}).items()}
    G["G17_switches_acceptable"] = acc_gate(
        "G17_switches_acceptable",
        lambda c, r: (r["V5"]["id_switches"] <= r["V4"]["id_switches"],
                      f"{r['V5']['id_switches']} vs V4 {r['V4']['id_switches']}"))
    G["G18_fragmentation_acceptable"] = acc_gate(
        "G18_fragmentation_acceptable",
        lambda c, r: (r["V5"]["fragmentation"] <= r["V4"]["fragmentation"],
                      f"{r['V5']['fragmentation']} vs V4 {r['V4']['fragmentation']}"))

    # 19-23 analytics and downstream
    tests = load("v5_tests.json") or []
    by_mod = {t["module"]: t for t in tests}

    def cases(module, names):
        t = by_mod.get(module)
        if t is None:
            return False, f"{module} not run"
        failed = [n for n in names if any(n in f for f in t.get("fails") or [])]
        return (not failed and (t.get("errors") or 0) == 0,
                f"{module}: {t['passed']} passed, {t['failed']} failed"
                + (f"; failing {failed}" if failed else ""))
    peaks = {}
    for s in ("upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1"):
        p = os.path.join(ROOT, "outputs", "analysis", f"{s}.json")
        if os.path.exists(p):
            a = json.load(open(p, encoding="utf-8"))
            peaks[s] = [(r["movement"]["peak_court_speed_mps"] or {}).get("value")
                        for r in a.get("players") or []]
    kin = [cases("test_player_identity_hardening.py", ["test_h15", "test_h16", "test_h17",
                                                       "test_h18", "test_h19"]),
           cases("test_player_identity_v4.py", ["test_v20", "test_v21", "test_v27"])]
    peak_ok = bool(peaks) and all(v is None or v <= HUMAN_LIMIT for vs in peaks.values()
                                  for v in vs)
    G["G19_speed_validation"] = gate("PASS" if peak_ok and all(o for o, _ in kin) else "FAIL",
                                     G5["G19_speed_validation"],
                                     {"published_peaks_mps": peaks, "tests": [w for _, w in kin],
                                      "caveat": "below the human sprint record is not an "
                                                "athletically validated speed"})
    live = load("v4_live_verification.json") or {}
    render = load("v5_render_verification.json") or {}
    for key, checks, need_live in (
            ("G20_stroke_ownership_player_id",
             [("test_player_identity_layer.py", ["test_17"]),
              ("test_player_identity_v5.py", ["test_w23"])], False),
            ("G21_rally_ownership_player_id",
             [("test_player_identity_layer.py", ["test_18"]),
              ("test_player_identity_hardening.py", ["test_h21"]),
              ("test_player_identity_v5.py", ["test_w23"])], False),
            ("G22_dashboard_player_id",
             [("test_player_identity_layer.py", ["test_20"]),
              ("test_player_identity_v5.py", ["test_w24"])], True),
            ("G23_ai_coach_validated_identity",
             [("test_player_identity_hardening.py", ["test_h22"]),
              ("test_player_identity_v5.py", ["test_w24"])], True)):
        res = [cases(m, n) for m, n in checks]
        # V5 analyses: the headless render of a V5 resolution (v5_render_verification.json);
        # the live servers show the production (legacy) analyses (v4_live_verification.json)
        lv = render.get(key) or live.get({"G22_dashboard_player_id": "G17_dashboard_player_id",
                                          "G23_ai_coach_validated_identity":
                                              "G18_ai_coach_validated_identities"}.get(key, ""))
        okk = all(o for o, _ in res) and (not need_live or (lv or {}).get("status") == "PASS")
        ev = {"tests": [w for _, w in res], "live_check": lv}
        if key == "G23_ai_coach_validated_identity":
            okk = okk and fz is not None
            ev["identities_human_validated"] = fz is not None
        G[key] = gate("PASS" if okk else ("BLOCKED" if key.startswith("G23") and not ok
                                          else "FAIL"), G5[key], ev)

    # 24 performance
    perf = load("v5_performance.json") or {}
    by = {}
    for r in perf.get("runs") or []:
        if "error" not in r:
            by.setdefault(r["session"], {})[r["mode"]] = r
    pev, pok = {}, bool(by)
    for s, mm in by.items():
        v4, v5 = mm.get("candidate"), mm.get("v5")
        if not v4 or not v5:
            pok = False
            continue
        drop = round(1 - v5["pipeline_plus_post_pass_fps"] / v5["BEFORE"][
            "pipeline_fps_end_to_end"], 5) if v5.get("pipeline_plus_post_pass_fps") and \
            v5["BEFORE"].get("pipeline_fps_end_to_end") else None
        o = (v5["identity_ms_per_frame"] <= 2 * v4["identity_ms_per_frame"]
             and (drop is None or drop <= 0.01) and not v5["torch_imported"])
        pok = pok and o
        pev[s] = {"ok": o, "v4_ms_per_frame": v4["identity_ms_per_frame"],
                  "v5_ms_per_frame": v5["identity_ms_per_frame"],
                  "v5_post_pass_ms_per_frame": v5["post_pass_ms_per_frame"],
                  "end_to_end_fps_drop": drop, "v5_peak_rss_mb": v5["peak_rss_mb"],
                  "torch_imported": v5["torch_imported"], "v5_timing": v5.get("v5_timing")}
    G["G24_performance_budget"] = gate("PASS" if pok else "FAIL", G5["G24_performance_budget"],
                                       pev)
    # 25 tests
    base = {t["module"]: t for t in load("baseline_tests.json") or []}
    failing = [t for t in tests if t["status"] != "ok" or (t.get("failed") or 0) > 0
               or (t.get("errors") or 0) > 0]
    G["G25_all_relevant_tests_pass"] = gate(
        "PASS" if tests and not failing else "FAIL", G5["G25_all_relevant_tests_pass"],
        {"modules": len(tests),
         "failing_modules": [{"module": t["module"], "fails": t.get("fails"),
                              "fails_in_pre_identity_baseline":
                                  (base.get(t["module"]) or {}).get("fails")}
                             for t in failing]})
    # 26 frozen artefacts
    frozen = {}
    for prereg in ("V5_PREREGISTRATION.json", "V4_PREREGISTRATION.json",
                   "V3_PREREGISTRATION.json"):
        rg = load(prereg)
        if not rg:
            frozen[prereg] = "MISSING"
            continue
        allowed = {f: {h} for f, h in rg["hashes"].items()}
        for am in rg.get("amendments") or []:
            allowed.setdefault(am["file"], set()).add(am["to_sha256"])
        frozen[prereg] = [f for f in rg["hashes"] if os.path.exists(os.path.join(ROOT, f))
                          and sha(os.path.join(ROOT, f)) not in allowed[f]]
    for fz_name in ("FROZEN.json", "FROZEN_V3_HELDOUT.json"):
        d = json.load(open(os.path.join(B, "ground_truth", fz_name), encoding="utf-8"))
        frozen[fz_name] = [f for f, h in d["files"].items()
                           if sha(os.path.join(B, "ground_truth", f)) != h]
    pins = cases("test_player_identity_layer.py", ["test_29", "test_30"])
    G["G26_no_frozen_artifact_silently_changed"] = gate(
        "PASS" if all(v == [] for v in frozen.values()) and pins[0] else "FAIL",
        G5["G26_no_frozen_artifact_silently_changed"],
        {"moved_without_amendment": frozen, "pinned_stroke_files": pins[1],
         "amendments": {k: len((load(k) or {}).get("amendments") or [])
                        for k in ("V3_PREREGISTRATION.json", "V4_PREREGISTRATION.json",
                                  "V5_PREREGISTRATION.json")}})

    not_pass = sorted(k for k, g in G.items() if g["status"] != "PASS")
    reg_path = os.path.join(ROOT, "config", "reviewer_registry.json")
    doc = {"schema": "player_identity_v5_readiness/1",
           "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "candidate": "V5 (player_identity.mode: v5)", "production_mode": "legacy",
           "final_status": "PRODUCTION_READY" if not not_pass else "NOT_READY_FOR_PRODUCTION",
           "gates_not_passing": not_pass,
           "gates_passing": sorted(k for k, g in G.items() if g["status"] == "PASS"),
           "status_counts": {s: sum(1 for g in G.values() if g["status"] == s)
                             for s in ("PASS", "FAIL", "BLOCKED", "NOT_EVALUATED")},
           "gates": G,
           "hashes": {"code": {f: sha(os.path.join(ROOT, f)) for f in (
               "src/identity/player_identity.py", "src/identity/player_identity_v5.py",
               "src/identity/person_reid.py", "src/identity/player_identity_io.py")},
                      "config": sha(os.path.join(ROOT, "config", "player_identity.yaml")),
                      "reid_registry": sha(os.path.join(ROOT, "config", "reid_models.json")),
                      "reid_model": None,
                      "benchmark": sha(os.path.join(ROOT, "scripts",
                                                    "player_identity_v5_benchmark.py")),
                      "ground_truth": None if fz is None else fz.get("files"),
                      "reviewer_registry": sha(reg_path)},
           "rule": "PRODUCTION_READY only if all 26 mandatory gates are PASS; BLOCKED and "
                   "NOT_EVALUATED are not PASS; nothing is relaxed to reach it"}
    json.dump(doc, open(OUT, "w"), indent=1, default=str)
    if os.path.exists(PROD) and not os.path.exists(V4_ARCHIVE):
        shutil.copyfile(PROD, V4_ARCHIVE)
    json.dump(doc, open(PROD, "w"), indent=1, default=str)
    print(doc["final_status"], doc["status_counts"])
    for k, g in G.items():
        print(f"  {k:45s} {g['status']}")


if __name__ == "__main__":
    main()
