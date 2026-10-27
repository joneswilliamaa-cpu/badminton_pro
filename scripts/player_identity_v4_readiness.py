"""
PRODUCTION READINESS of identity V4 (mode: candidate): the 22 gates of the V4 brief (section
35), evaluated from MEASURED artefacts only.

    python scripts/player_identity_v4_readiness.py

Writes outputs/player_identity_benchmark/V4_READINESS.json and PRODUCTION_READINESS.json (the
record src/config_validation.py::player_identity_production_allowed reads; the V3 record it
replaces is kept as PRODUCTION_READINESS_V3_REJECTED.json).

HOW A GATE PASSES
    Gates 3-12 are about identity accuracy. Their PRIMARY evidence is the new final held-out
    test scored on the frozen, independently double-annotated ground truth
    (v4_results_final.json). Without it they are NOT_EVALUATED, which is not PASS. The
    development, regression and consumed held-out results are reported beside each gate as
    SUPPORTING evidence - labelled with their status (model-made labels, consumed clips) - and
    never substituted for the primary evidence.
    Gate 20 is the brief's wording: ALL regression tests pass. Pre-existing failures are
    listed (they also fail in the pre-identity baseline) but they are failures.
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
OUT = os.path.join(B, "V4_READINESS.json")
PROD = os.path.join(B, "PRODUCTION_READINESS.json")
V3_ARCHIVE = os.path.join(B, "PRODUCTION_READINESS_V3_REJECTED.json")
HUMAN_LIMIT = 12.42
V4, LEG = "V4", "A_legacy"
NOT_EVALUATED = "NOT_EVALUATED"


def load(name):
    p = os.path.join(B, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def gate(status, criterion, evidence, supporting=None):
    g = {"status": status, "criterion": criterion, "evidence": evidence}
    if supporting is not None:
        g["supporting_evidence"] = supporting
    return g


def _vb():
    spec = importlib.util.spec_from_file_location(
        "vb", os.path.join(ROOT, "scripts", "player_identity_v4_benchmark.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def clip_results():
    """{clip: {"role", "label_status", "format", arm: metrics}} for every scored clip."""
    out = {}
    sel = load("v4_selection.json") or {}
    for name, c in (sel.get("clips") or {}).items():
        out[name] = {"role": c["meta"]["role"], "format": c["meta"]["format"],
                     "label_status": "MODEL_MADE (v1.1 self-review)"
                     if c["meta"]["role"] == "DEVELOPMENT" else "MODEL_MADE",
                     **c["results"]}
    con = load("v4_results_consumed.json") or {}
    for name, c in (con.get("clips") or {}).items():
        out[name] = {"role": c["meta"]["role"], "format": c["meta"]["format"],
                     "label_status": "MODEL_MADE, CONSUMED (V3 was validated / tested on it)",
                     **c["results"]}
    fin = load("v4_results_final.json") or {}
    for name, c in (fin.get("clips") or {}).items():
        out[name] = {"role": c["meta"]["role"], "format": c["meta"]["format"],
                     "label_status": "HUMAN_DOUBLE_ANNOTATED", **c["results"]}
    return out


KEYS = ("IDF1", "IDP", "IDR", "coverage", "false_merges", "same_team_merges",
        "cross_team_merges", "false_splits", "id_switches", "fragmentation",
        "predicted_participants", "background_fp_observations", "false_player_identities")


def pick(R, arms=(LEG, V4), keys=KEYS):
    return {c: {"role": r["role"], "labels": r["label_status"],
                **{a: {k: r[a].get(k) for k in keys} for a in arms if a in r}}
            for c, r in R.items()}


def accuracy_gate(R, final, criterion, test_one, keys):
    """PRIMARY: the final clip(s); SUPPORTING: everything else."""
    support = {}
    for c, r in R.items():
        if c in final or V4 not in r:
            continue
        ok, why = test_one(c, r)
        support[c] = {"role": r["role"], "labels": r["label_status"],
                      "status": "PASS" if ok else "FAIL", "why": why,
                      **{a: {k: r[a].get(k) for k in keys} for a in (LEG, V4)}}
    if not final:
        return gate(NOT_EVALUATED, criterion,
                    "the new final held-out test has not been scored: it needs the frozen, "
                    "independently double-annotated ground truth (FROZEN_V4_HUMAN.json)",
                    support)
    res = {c: test_one(c, R[c]) for c in final}
    return gate("PASS" if all(ok for ok, _ in res.values()) else "FAIL", criterion,
                {c: {"ok": ok, "why": why} for c, (ok, why) in res.items()}, support)


def main():
    VB = _vb()
    R = clip_results()
    final = [c for c, r in R.items() if r["role"] == "NEW_FINAL_TEST"]
    exp = {"singles": 2, "doubles": 4}
    G = {}

    # 1 / 22 - independent human ground truth
    fz, why = VB.human_gt_frozen()
    reg = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                         encoding="utf-8"))
    active = [r["reviewer_id"] for r in reg.get("reviewers") or []
              if r.get("status") == "ACTIVE"]
    req = json.load(open(os.path.join(B, "ground_truth", "HUMAN_VERIFICATION_REQUEST.json"),
                         encoding="utf-8"))
    human_ev = {"frozen_v4_human_ground_truth": None if fz is None else fz.get("version"),
                "refusal": why, "active_registered_reviewers": len(active),
                "request_status": (req.get("v4_new_footage") or {}).get("status"),
                "request_blockers": (req.get("v4_new_footage") or {}).get("blockers"),
                "legacy_benchmark_labels": "all model-made; verification PENDING "
                                           f"({req.get('overall_status')})"}
    G["G01_independent_human_ground_truth"] = gate(
        "PASS" if fz else "FAIL", VB.GATES["G01_independent_human_ground_truth"], human_ev)
    G["G02_new_held_out_footage_evaluated"] = gate(
        "PASS" if final else "FAIL", VB.GATES["G02_new_held_out_footage_evaluated"],
        {"final_results": "v4_results_final.json" if final else None,
         "new_test_clip": "v4_test_compilation_900 (perception only; no identity layer run)"})

    def same_kit(c, r):
        bad = []
        for team, v in (r[V4].get("per_team") or {}).items():
            lv = (r[LEG].get("per_team") or {}).get(team, {})
            if (v.get("IDF1") or 0) < 0.70:
                bad.append(f"{team} IDF1 {v.get('IDF1')} < 0.70")
            if (v.get("IDF1") or 0) < (lv.get("IDF1") or 0):
                bad.append(f"{team} IDF1 {v.get('IDF1')} < legacy {lv.get('IDF1')}")
        if r[V4]["same_team_merges"] > r[LEG]["same_team_merges"]:
            bad.append("more same-team merges than legacy")
        return not bad, bad
    G["G03_same_kit_teammates"] = accuracy_gate(
        R, final, VB.GATES["G03_same_kit_teammates"], same_kit,
        ("same_team_merges", "per_team"))
    G["G04_no_cross_team_merges"] = accuracy_gate(
        R, final, VB.GATES["G04_no_cross_team_merges"],
        lambda c, r: (r[V4]["cross_team_merges"] == 0,
                      f"{r[V4]['cross_team_merges']} cross-team merges"),
        ("cross_team_merges",))

    def idf1(c, r):
        return ((r[V4]["IDF1"] or 0) >= (r[LEG]["IDF1"] or 0) - 0.02,
                f"V4 {r[V4]['IDF1']} vs legacy {r[LEG]['IDF1']}")
    G["G05_idf1_not_regressed"] = accuracy_gate(
        R, final, VB.GATES["G05_idf1_not_regressed"], idf1, ("IDF1", "IDP", "IDR"))
    G["G06_coverage_not_collapsed"] = accuracy_gate(
        R, final, VB.GATES["G06_coverage_not_collapsed"],
        lambda c, r: ((r[V4]["coverage"] or 0) >= (r[LEG]["coverage"] or 0) - 0.05,
                      f"V4 {r[V4]['coverage']} vs legacy {r[LEG]['coverage']}"),
        ("coverage",))

    def fmt_gate(fmt, n):
        def t(c, r):
            ok_i, w = idf1(c, r)
            ok_n = r[V4]["predicted_participants"] == n
            return ok_i and ok_n, f"{w}; participants {r[V4]['predicted_participants']} " \
                                  f"(expected {n})"
        return t
    for g, fmt in (("G07_singles", "singles"), ("G08_doubles", "doubles")):
        sub = {c: r for c, r in R.items() if r["format"] == fmt}
        fin = [c for c in final if R[c]["format"] == fmt]
        if fmt == "singles" and not fin:
            # no singles clip exists in the new footage: the regression singles clips are
            # the only evidence, and their labels are model-made
            res = {c: fmt_gate(fmt, exp[fmt])(c, r) for c, r in sub.items() if V4 in r}
            # model-made labels can show a FAIL but never establish a PASS
            G[g] = gate("FAIL" if any(not ok for ok, _ in res.values()) else NOT_EVALUATED,
                        VB.GATES[g] + " (no human-labelled singles clip exists: the "
                        "regression singles clips are the only evidence)",
                        {c: {"ok": ok, "why": w, "labels": R[c]["label_status"]}
                         for c, (ok, w) in res.items()})
        else:
            G[g] = accuracy_gate(sub, fin, VB.GATES[g], fmt_gate(fmt, exp[fmt]),
                                 ("IDF1", "predicted_participants"))
    G["G09_player_count"] = accuracy_gate(
        R, final, VB.GATES["G09_player_count"],
        lambda c, r: (r[V4]["predicted_participants"] == exp[r["format"]],
                      f"{r[V4]['predicted_participants']} participants, expected "
                      f"{exp[r['format']]} (legacy {r[LEG]['predicted_participants']})"),
        ("predicted_participants",))
    G["G10_background_not_promoted"] = accuracy_gate(
        R, final, VB.GATES["G10_background_not_promoted"],
        lambda c, r: (r[V4].get("background_fp_observations", 0) == 0
                      and r[V4].get("false_player_identities", 0) == 0,
                      f"background observations with an id "
                      f"{r[V4].get('background_fp_observations')}, false player identities "
                      f"{r[V4].get('false_player_identities')}"),
        ("background_fp_observations", "false_player_identities"))
    G["G11_switches_not_regressed"] = accuracy_gate(
        R, final, VB.GATES["G11_switches_not_regressed"],
        lambda c, r: (r[V4]["id_switches"] <= r[LEG]["id_switches"],
                      f"V4 {r[V4]['id_switches']} vs legacy {r[LEG]['id_switches']}"),
        ("id_switches",))
    G["G12_fragmentation_not_regressed"] = accuracy_gate(
        R, final, VB.GATES["G12_fragmentation_not_regressed"],
        lambda c, r: (r[V4]["fragmentation"] <= r[LEG]["fragmentation"] * 1.10 + 1,
                      f"V4 {r[V4]['fragmentation']} vs legacy {r[LEG]['fragmentation']}"),
        ("fragmentation",))

    # 13-18 - analytics and downstream: tests + published records + the live check
    tests = load("v4_tests.json") or []
    by_mod = {t["module"]: t for t in tests}

    def cases_pass(module, names):
        t = by_mod.get(module)
        if t is None:
            return False, f"{module} not run"
        failed = [n for n in names if any(n in f for f in t.get("fails") or [])]
        return (not failed and t.get("errors", 0) == 0 and t["status"] in ("ok", "FAILED"),
                f"{module}: {t['passed']} passed, {t['failed']} failed"
                + (f"; failing: {failed}" if failed else ""))
    peaks = {}
    for s in ("upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1"):
        p = os.path.join(ROOT, "outputs", "analysis", f"{s}.json")
        if os.path.exists(p):
            a = json.load(open(p, encoding="utf-8"))
            peaks[s] = [(r["movement"]["peak_court_speed_mps"] or {}).get("value")
                        for r in a.get("players") or []]
    peak_ok = bool(peaks) and all(v is None or v <= HUMAN_LIMIT
                                  for vs in peaks.values() for v in vs)
    kin = [cases_pass("test_player_identity_hardening.py",
                      ["test_h15", "test_h16", "test_h17", "test_h18", "test_h19"]),
           cases_pass("test_player_identity_v4.py", ["test_v20", "test_v21", "test_v27"]),
           cases_pass("test_player_performance_analytics.py", [""])]
    G["G13_speed_validation"] = gate(
        "PASS" if peak_ok and all(ok for ok, _ in kin) else "FAIL",
        VB.GATES["G13_speed_validation"],
        {"published_peaks_mps": peaks, "tests": [w for _, w in kin],
         "caveat": "a peak below the human sprint record is not thereby a validated athletic "
                   "speed: the sustained peaks (3.4-10.8 m/s) are measured, not checked "
                   "against any ground-truth speed"})
    G["G14_invalid_kinematics_excluded"] = gate(
        "PASS" if all(ok for ok, _ in kin) else "FAIL",
        VB.GATES["G14_invalid_kinematics_excluded"], [w for _, w in kin])
    live = load("v4_live_verification.json") or {}
    for g, checks in (
            ("G15_stroke_ownership_player_id",
             [("test_player_identity_layer.py", ["test_17"])]),
            ("G16_rally_ownership_player_id",
             [("test_player_identity_layer.py", ["test_18"]),
              ("test_player_identity_hardening.py", ["test_h21"])]),
            ("G17_dashboard_player_id",
             [("test_player_identity_layer.py", ["test_20"]),
              ("test_player_identity_v4.py", ["test_v23"]),
              ("test_player_identity_hardening.py", ["test_h20"])]),
            ("G18_ai_coach_validated_identities",
             [("test_player_identity_hardening.py", ["test_h22"]),
              ("test_player_identity_v4.py", ["test_v22"])])):
        res = [cases_pass(m, n) for m, n in checks]
        lv = live.get(g)
        need_live = g in ("G17_dashboard_player_id", "G18_ai_coach_validated_identities")
        ok = all(o for o, _ in res) and (not need_live or (lv or {}).get("status") == "PASS")
        ev = {"tests": [w for _, w in res], "live_check": lv}
        if g == "G18_ai_coach_validated_identities":
            # the gate says VALIDATED identities: the coach can only be as validated as the
            # identities it reads, and those are not validated until G01 passes
            ok = ok and fz is not None
            ev["identities_validated"] = fz is not None
        G[g] = gate("PASS" if ok else "FAIL", VB.GATES[g], ev)

    # 19 - performance
    perf = load("v4_performance.json") or {}
    runs = [r for r in perf.get("runs") or [] if "error" not in r]
    pr = {}
    for r in runs:
        pr.setdefault(r["session"], {})[r["mode"]] = r
    perf_ev, perf_ok = {}, bool(pr)
    for s, m in pr.items():
        leg, v4 = m.get("legacy"), m.get("candidate")
        if not leg or not v4:
            perf_ok = False
            continue
        fps_drop = None
        if leg.get("pipeline_plus_post_pass_fps") and v4.get("pipeline_plus_post_pass_fps") \
                and leg["BEFORE"].get("pipeline_fps_end_to_end"):
            base = leg["BEFORE"]["pipeline_fps_end_to_end"]
            fps_drop = round(1 - v4["pipeline_plus_post_pass_fps"] / base, 5)
        ok = (v4["identity_ms_per_frame"] <= 2 * leg["identity_ms_per_frame"]
              and (fps_drop is None or fps_drop <= 0.01) and not v4["torch_imported"])
        perf_ok = perf_ok and ok
        perf_ev[s] = {"ok": ok, "legacy_ms_per_frame": leg["identity_ms_per_frame"],
                      "v4_ms_per_frame": v4["identity_ms_per_frame"],
                      "v4_post_pass_ms_per_frame": v4["post_pass_ms_per_frame"],
                      "end_to_end_fps_drop_vs_perception_only": fps_drop,
                      "v4_peak_rss_mb": v4["peak_rss_mb"], "torch_imported": v4["torch_imported"]}
    G["G19_performance_budget"] = gate("PASS" if perf_ok else "FAIL",
                                       VB.GATES["G19_performance_budget"], perf_ev)

    # 20 - all regression tests
    base = {t["module"]: t for t in load("baseline_tests.json") or []}
    # a module can exit 0 and still report failed cases: judge by the counts too
    failing = [t for t in tests if t["status"] != "ok" or (t.get("failed") or 0) > 0
               or (t.get("errors") or 0) > 0]
    G["G20_regression_tests"] = gate(
        "PASS" if tests and not failing else "FAIL",
        "ALL regression tests pass (the brief's wording; the V4 pre-registration text named "
        "only the identity / analytics / downstream suites - the stricter wording is used)",
        {"modules": len(tests),
         "failing_modules": [{"module": t["module"], "fails": t.get("fails"),
                              "status": t["status"],
                              "fails_in_pre_identity_baseline":
                                  (base.get(t["module"]) or {}).get("fails")}
                             for t in failing],
         "not_run": "test_bfmd_contact_recall.py (>40 min, no identity dependency)"})

    # 21 - frozen artefacts
    frozen = {}
    for prereg in ("V4_PREREGISTRATION.json", "V3_PREREGISTRATION.json"):
        reg_ = load(prereg)
        if not reg_:
            frozen[prereg] = "MISSING"
            continue
        allowed = {f: {h} for f, h in reg_["hashes"].items()}
        for am in reg_.get("amendments") or []:
            allowed.setdefault(am["file"], set()).add(am["to_sha256"])
        frozen[prereg] = [f for f in reg_["hashes"]
                          if os.path.exists(os.path.join(ROOT, f))
                          and sha(os.path.join(ROOT, f)) not in allowed[f]]
    for fz_name in ("FROZEN.json", "FROZEN_V3_HELDOUT.json"):
        d = json.load(open(os.path.join(B, "ground_truth", fz_name), encoding="utf-8"))
        frozen[fz_name] = [f for f, h in d["files"].items()
                           if sha(os.path.join(B, "ground_truth", f)) != h]
    layer_pins = cases_pass("test_player_identity_layer.py", ["test_29", "test_30"])
    frozen_ok = all(v == [] for v in frozen.values()) and layer_pins[0]
    G["G21_frozen_artifacts"] = gate(
        "PASS" if frozen_ok else "FAIL", VB.GATES["G21_frozen_artifacts"],
        {"moved_without_amendment": frozen, "pinned_stroke_files": layer_pins[1],
         "documented_amendments": {"V3_PREREGISTRATION.json": len(
             (load("V3_PREREGISTRATION.json") or {}).get("amendments") or []),
             "V4_PREREGISTRATION.json": len(
                 (load("V4_PREREGISTRATION.json") or {}).get("amendments") or [])}})
    G["G22_labels_independently_reviewed"] = gate(
        "PASS" if fz else "FAIL", VB.GATES["G22_labels_independently_reviewed"],
        {"every benchmark label in use": "model-made (claude-opus-5-5), verification PENDING",
         **human_ev})

    # the brief's section 27: V4 must not repeat the V3 collapse
    collapse = {}
    for c, key, bad in (("upload_0e46ae10d1", "IDF1", 0.214), ("heldout_ashith_1000", "IDF1",
                                                                0.264),
                        ("heldout_ashith_1000", "coverage", 0.193)):
        if c in R and V4 in R[c]:
            collapse[f"{c}.{key}"] = {"V3": bad, "V4": R[c][V4][key],
                                      "legacy": R[c][LEG][key],
                                      "repeats_v3_collapse": R[c][V4][key] <= bad + 0.05}
    failing_g = sorted(k for k, g in G.items() if g["status"] != "PASS")
    doc = {"schema": "player_identity_v4_readiness/1",
           "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "candidate": "V4 (player_identity.mode: candidate)",
           "production_mode": "legacy",
           "v4_registration": (load("V4_PREREGISTRATION.json") or {}).get("hashes"),
           "final_status": "PRODUCTION_READY" if not failing_g else "NOT_READY_FOR_PRODUCTION",
           "gates_failing": failing_g,
           "gates_passing": sorted(k for k, g in G.items() if g["status"] == "PASS"),
           "gates": G, "v3_collapse_check": collapse,
           "results_summary": pick(R, arms=(LEG, "V3_rejected", V4)),
           "rule": "PRODUCTION_READY only if every one of the 22 gates is PASS; NOT_EVALUATED "
                   "is not PASS; nothing here is relaxed to reach it"}
    json.dump(doc, open(OUT, "w"), indent=1, default=str)
    if os.path.exists(PROD) and not os.path.exists(V3_ARCHIVE):
        shutil.copyfile(PROD, V3_ARCHIVE)
    json.dump(doc, open(PROD, "w"), indent=1, default=str)
    print(doc["final_status"])
    for k, g in G.items():
        print(f"  {k:40s} {g['status']}")


if __name__ == "__main__":
    main()
