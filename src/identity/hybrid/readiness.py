"""
READY_FOR_PRODUCTION or NOT_READY_FOR_PRODUCTION (brief section 38).

Every gate reads its own evidence; a gate whose evidence is missing FAILS (a missing input is
not a pass). Tests passing never make the layer ready: three gates need things no test can
supply - a real user answering, frozen blind human ground truth, and a final benchmark scored
on it.

Writes outputs/hybrid_identity/HYBRID_READINESS.json (the production rollout guard reads its
`status`) and reports/HYBRID_IDENTITY_READINESS.md.
"""
from __future__ import annotations

import io
import json
import os
from typing import Any, Dict, List, Optional

from src.identity.hybrid import config as HC

ROOT = HC.ROOT
OUT_DIR = os.path.join(ROOT, "outputs", "hybrid_identity")
BENCH = os.path.join(OUT_DIR, "hybrid_benchmark.json")
PERF = os.path.join(OUT_DIR, "hybrid_performance.json")
TESTS = os.path.join(OUT_DIR, "test_results.json")
GT_READINESS = os.path.join(ROOT, "artifacts", "identity_ground_truth", "readiness.json")
REAL_USER_TRIALS = os.path.join(OUT_DIR, "real_user_trials.json")
RES_DIR = os.path.join(OUT_DIR, "resolution")
CALIB = os.path.join(RES_DIR, "crossing_calibration.json")
ABLATION = os.path.join(RES_DIR, "ablation.json")
SEGREG = os.path.join(OUT_DIR, "segment_regression.json")
BLOCKED = "BLOCKED"
# gates that cannot pass with what exists today: what they are blocked on
BLOCKED_ON = {
    "R07": "a real-user trial (people answering in their own videos, with a sign-off)",
    "R11": "two registered blind annotators and an adjudicator (config/reviewer_registry.json)",
    "R12": "the frozen human ground truth that R11 produces",
    "R13": "the final benchmark on that frozen human ground truth",
    "R19": "calibration footage: more distinct same-team teammate pairs and their crossings",
}
META = {
    "R01": ("outputs/hybrid_identity/hybrid_benchmark.json (H1, H3)",
            "MODEL-MADE labels; H1 counts a cross-cut split as imprecision", "none"),
    "R02": ("hybrid_benchmark.json (H2) + test_results.json", "model-made labels", "none"),
    "R03": ("hybrid_benchmark.json (H3) + test_results.json", "", "none"),
    "R04": ("hybrid_benchmark.json (H4, H5)", "model-made labels; development clips",
            "none"),
    "R05": ("hybrid_benchmark.json (H6)", "model-made labels", "none"),
    "R06": ("test_results.json", "synthetic", "none"),
    "R07": ("outputs/hybrid_identity/real_user_trials.json", "", "a sign-off on the trial"),
    "R08": ("test_results.json", "", "none"),
    "R09": ("test_results.json + hybrid_benchmark.json (correction)", "simulated user",
            "none"),
    "R10": ("test_results.json + hybrid_benchmark.json (H10)", "simulated user", "none"),
    "R11": ("artifacts/identity_ground_truth/readiness.json", "", "the project owner registers "
            "reviewers"),
    "R12": ("artifacts/identity_ground_truth/readiness.json", "", "adjudicator"),
    "R13": ("not produced", "", "the project owner"),
    "R14": ("outputs/hybrid_identity/hybrid_performance.json", "one host", "the owner approves "
            "the PROPOSED performance policy"),
    "R15": ("outputs/hybrid_identity/hybrid_performance.json", "one host, one long video",
            "the owner approves the PROPOSED performance policy"),
    "R16": ("test_results.json", "", "none"),
    "R17": ("hybrid_benchmark.json (H12) + test_results.json", "", "none"),
    "R18": ("test_results.json", "relevant modules, compared with the recorded baseline",
            "none"),
    "R19": ("outputs/hybrid_identity/resolution/crossing_calibration.json",
            "label-free anchors; pre-registered rule", "the owner, to enable the model"),
    "R20": ("outputs/hybrid_identity/resolution/ablation.json", "model-made labels",
            "none"),
    "R21": ("outputs/hybrid_identity/resolution/ablation.json",
            "SIMULATED user: the mechanism, never human performance", "a real-user trial "
            "(R07) before any claim"),
    "R22": ("outputs/hybrid_identity/segment_regression.json "
            "(before_equals_policy_v2)", "", "none"),
    "R23": ("outputs/hybrid_identity/segment_regression.json (cases)", "model-made labels",
            "none"),
}
# What each gate's evidence IS (reported with every gate; never part of a gate's verdict):
# split, label source (HUMAN / MODEL_MADE / SYNTHETIC / NONE), users (REAL / SIMULATED / NONE),
# the action that would move it, and who must approve. Added 2026-10-09 for the real-user-trial
# brief; R01-R23 logic is unchanged.
_DEV = "development + consumed validation clips (no independent final test exists)"
DIMENSIONS = {
    "R01": (_DEV, "MODEL_MADE", "NONE", "re-score on frozen human GT (R12)", "project owner"),
    "R02": (_DEV + "; synthetic tests", "MODEL_MADE + SYNTHETIC", "NONE", "re-score on human GT",
            "project owner"),
    "R03": (_DEV + "; synthetic tests", "MODEL_MADE + SYNTHETIC", "NONE", "re-score on human GT",
            "project owner"),
    "R04": (_DEV, "MODEL_MADE", "NONE", "re-score on human GT (same-team false merges)",
            "project owner"),
    "R05": (_DEV, "MODEL_MADE", "NONE", "re-score on human GT", "project owner"),
    "R06": ("synthetic tests", "SYNTHETIC", "NONE", "none", "none"),
    "R07": ("trial items: development footage (usability only)", "NONE yet",
            "REAL required; 0 real participants so far", "owner approves consent text and "
            "footage use, recruits participants, signs off the trial", "project owner"),
    "R08": ("synthetic tests", "SYNTHETIC", "NONE", "none", "none"),
    "R09": ("synthetic tests + " + _DEV, "MODEL_MADE + SYNTHETIC", "SIMULATED",
            "real corrections in the trial (R07)", "project owner"),
    "R10": ("synthetic tests + " + _DEV, "MODEL_MADE + SYNTHETIC", "SIMULATED", "none",
            "none"),
    "R11": ("none", "HUMAN required; 0 frozen sessions", "NONE", "register 2 annotators "
            "(player_identity_annotation) + 1 adjudicator (player_identity_adjudication)",
            "project owner"),
    "R12": ("none", "HUMAN required", "NONE", "complete, adjudicate and freeze R11's sessions",
            "adjudicator"),
    "R13": ("an independent final test (none exists)", "HUMAN required", "NONE",
            "new source-independent doubles footage + R11/R12 on it", "project owner"),
    "R14": ("one host, short videos", "NONE (timing)", "NONE", "approve the performance policy",
            "project owner"),
    "R15": ("one host, one long video", "NONE (timing)", "NONE",
            "approve the performance policy", "project owner"),
    "R16": ("synthetic tests + observed process-level rollback on 8502",
            "SYNTHETIC", "NONE", "none", "none"),
    "R17": (_DEV + "; synthetic tests", "MODEL_MADE + SYNTHETIC", "NONE", "none", "none"),
    "R18": ("existing test modules vs the recorded baseline", "SYNTHETIC", "NONE", "none",
            "none"),
    "R19": ("label-free anchors on development groups (pre-registered folds)", "NONE "
            "(label-free)", "NONE", "calibration footage with more same-team teammate pairs",
            "project owner, to enable the model"),
    "R20": (_DEV, "MODEL_MADE", "NONE", "calibrated evidence resolution (R19) or a policy change "
            "evaluated on independent footage", "project owner"),
    "R21": (_DEV, "MODEL_MADE", "SIMULATED", "a real-user trial (R07); fix acde's end-of-clip "
            "crossing", "project owner"),
    "R22": (_DEV, "NONE (equality check)", "NONE", "none", "none"),
    "R23": (_DEV, "MODEL_MADE", "NONE", "re-check on human GT", "project owner"),
}
REPORT = os.path.join(ROOT, "reports", "HYBRID_IDENTITY_READINESS.md")
READY, NOT_READY = "READY_FOR_PRODUCTION", "NOT_READY_FOR_PRODUCTION"
HYBRID_TESTS = "test_hybrid_identity.py"


def _load(p: str) -> Optional[Dict[str, Any]]:
    if not os.path.exists(p):
        return None
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _gate(gid, text, ok, evidence) -> Dict[str, Any]:
    return {"id": gid, "gate": text, "status": "PASS" if ok else "FAIL", "evidence": evidence}


def _tests(tr, names: List[str]) -> tuple:
    if tr is None:
        return False, "no recorded test run (scripts/hybrid_identity_tests.py)"
    mod = next((r for m, r in tr["modules"].items() if m.endswith(HYBRID_TESTS)), None)
    if mod is None:
        return False, f"{HYBRID_TESTS} was not run"
    got = {n: mod["tests"].get(n) for n in names}
    return all(v == "PASS" for v in got.values()), got


def _bench(b, *gates_) -> tuple:
    if b is None:
        return False, "no benchmark record (scripts/hybrid_identity_benchmark.py)"
    got = {g: b["gates"][g]["status"] for g in gates_}
    why = {g: b["gates"][g]["why"][:3] for g in gates_ if b["gates"][g]["why"]}
    return all(v == "PASS" for v in got.values()), dict(got, **({"why": why} if why else {}))


def evaluate() -> Dict[str, Any]:
    b, perf, tr = _load(BENCH), _load(PERF), _load(TESTS)
    gt = _load(GT_READINESS)
    trials = _load(REAL_USER_TRIALS)
    g: List[Dict[str, Any]] = []

    ok, ev = _bench(b, "H1", "H3")
    g.append(_gate("R01", "automatic high-confidence identity works", ok, ev))
    ok1, ev1 = _bench(b, "H2")
    ok2, ev2 = _tests(tr, ["test_02_weak_evidence_asks_instead_of_guessing",
                           "test_08_same_team_ambiguity_asks"])
    g.append(_gate("R02", "uncertain cases correctly become NEEDS_CONFIRMATION", ok1 and ok2,
                   {"benchmark": ev1, "tests": ev2}))
    ok1, ev1 = _bench(b, "H3")
    ok2, ev2 = _tests(tr, ["test_04_no_evidence_is_unknown",
                           "test_03_conflicting_evidence_never_gets_an_identity"])
    g.append(_gate("R03", "no forced low-confidence assignments", ok1 and ok2,
                   {"benchmark": ev1, "tests": ev2}))
    ok, ev = _bench(b, "H4", "H5")
    g.append(_gate("R04", "same-team false merge gate passes", ok, ev))
    ok, ev = _bench(b, "H6")
    g.append(_gate("R05", "camera-cut gate passes", ok, ev))
    ok, ev = _tests(tr, ["test_10_identity_transition_inside_one_tracker_segment"])
    g.append(_gate("R06", "identity-segment transition support works", ok, ev))
    real = bool(trials and trials.get("real_users") and trials.get("signed_off_by"))
    g.append(_gate("R07", "real-user confirmation tested", real,
                   trials or "no real user has answered any question (arm F NOT_MEASURED); "
                             "a trial record with real users and a sign-off is required"))
    ok, ev = _tests(tr, ["test_19_confirmation_history_is_immutable"])
    g.append(_gate("R08", "user confirmation store is immutable", ok, ev))
    ok1, ev1 = _tests(tr, ["test_11_user_correction_is_an_event_not_a_deletion",
                           "test_12_correction_recomputes_only_what_depended_on_it"])
    corr = (b or {}).get("correction") or {}
    ok2 = corr.get("final_equals_clean_run") is True
    g.append(_gate("R09", "user corrections work", ok1 and ok2,
                   {"tests": ev1, "benchmark_correction_final_equals_clean_run":
                    corr.get("final_equals_clean_run")}))
    ok1, ev1 = _tests(tr, ["test_13_gallery_poisoning_protection"])
    ok2, ev2 = _bench(b, "H10")
    g.append(_gate("R10", "gallery poisoning protection passes", ok1 and ok2,
                   {"tests": ev1, "benchmark": ev2}))
    gts = (gt or {}).get("status")
    g.append(_gate("R11", "blind human GT exists", gts == "GROUND_TRUTH_READY",
                   f"identity ground truth readiness: {gts or 'missing'}"))
    frozen = gts == "GROUND_TRUTH_READY" and all(
        x["status"] == "PASS" for x in (gt or {}).get("gates", [])
        if x["id"] in ("G13", "G14", "G15"))
    g.append(_gate("R12", "final GT is frozen and hashed", frozen,
                   "no frozen, hashed human ground truth" if not frozen else "G13-G15 PASS"))
    g.append(_gate("R13", "final benchmark passes", False,
                   "not run: the final benchmark is scored on frozen human ground truth, "
                   "which does not exist; every number so far is against MODEL-MADE labels"))
    for gid, text, want_long in (("R14", "short-video performance policy passes", False),
                                 ("R15", "long-video performance passes", True)):
        if perf is None:
            g.append(_gate(gid, text, False, "no performance record"))
            continue
        pol = perf["policy"]
        rows = [r for r in perf["sessions"] if "error" not in r and
                (r["video_seconds"] >= float(pol["long_video_seconds"])) == want_long]
        ok = bool(rows) and all(r["within_policy"] for r in rows)
        g.append(_gate(gid, text, ok, {
            "policy": perf.get("policy_status"),
            "sessions": {r["session"]: {"video_s": r["video_seconds"],
                                        "hybrid_adds_s": r["hybrid_shadow_seconds"],
                                        "fps_drop": r["fps_drop"],
                                        "within": r["within_policy"]} for r in rows}}))
    ok, ev = _tests(tr, ["test_21_rollback_is_one_line_and_deletes_nothing",
                         "test_22_legacy_mode_is_byte_identical"])
    g.append(_gate("R16", "rollback tested", ok, ev))
    ok1, ev1 = _bench(b, "H12")
    ok2, ev2 = _tests(tr, ["test_23_shadow_mode_never_alters_production_output"])
    g.append(_gate("R17", "shadow mode reproducible", ok1 and ok2,
                   {"benchmark": ev1, "tests": ev2}))
    reg = (tr or {}).get("regression") or {}
    mod = next((r for m, r in ((tr or {}).get("modules") or {}).items()
                if m.endswith(HYBRID_TESTS)), None)
    ok = bool(tr) and reg.get("new_failures") == 0 and reg.get("modules_compared", 0) > 0 and \
        bool(mod) and mod.get("failed") == 0
    g.append(_gate("R18", "full regression passes", ok, {
        "existing modules compared with the pre-change baseline": reg.get("modules_compared"),
        "new failures": reg.get("new_failures"),
        "hybrid tests": mod and f"{mod.get('passed')} passed, {mod.get('failed')} failed"}))
    # ---- policy v4 gates (added; R01-R18 above are unchanged)
    calib, abl, seg = _load(CALIB), _load(ABLATION), _load(SEGREG)
    ok = bool(calib) and calib.get("evidence_resolution_enabled") is True
    g.append(_gate("R19", "crossing evidence is calibrated on held-out footage "
                          "(pre-registered rule)", ok,
                   (calib or {}).get("enable_conditions") or "no calibration record"))
    clean, auto_ok, ev20, ass_ok, ev21 = [], True, {}, True, {}
    for c, rec in ((abl or {}).get("clips") or {}).items():
        arms = rec["arms"]
        v2 = arms.get("H_v2") or {}
        if v2.get("false_merges") == 0 and v2.get("coverage"):
            clean.append(c)
            a = (arms.get("H_v4_evidence") or {}).get("coverage") or 0.0
            b = (arms.get("H_v4_assisted_3") or {}).get("coverage") or 0.0
            ev20[c] = {"v2": v2["coverage"], "v4_automatic": a,
                       "ratio": round(a / v2["coverage"], 4)}
            ev21[c] = {"v2": v2["coverage"], "v4_assisted_3": b,
                       "ratio": round(b / v2["coverage"], 4)}
            auto_ok &= a >= 0.9 * v2["coverage"]
            ass_ok &= b >= 0.9 * v2["coverage"]
        for arm in ("H_v4_assisted_3", "H_v4_assisted_unbounded"):
            r = arms.get(arm) or {}
            h = r.get("hybrid") or {}
            if r.get("false_merges") or h.get("wrong_identity_after_confirmation") or \
                    h.get("previously_correct_now_wrong") or h.get("gallery_poisoned"):
                ass_ok = False
                ev21.setdefault("errors", []).append(f"{c} {arm}")
    g.append(_gate("R20", "clean-clip automatic coverage >= 0.90 x policy v2 (RL4)",
                   bool(abl) and bool(clean) and auto_ok, ev20 or "no ablation record"))
    g.append(_gate("R21", "simulated confirmation recovers clean-clip coverage (>= 0.90 x "
                          "policy v2 within the shipped budget) with no merge, wrong identity "
                          "or poisoning", bool(abl) and bool(clean) and ass_ok,
                   ev21 or "no ablation record"))
    eq = {c: (r.get("before_equals_policy_v2") or {}).get("identical")
          for c, r in ((seg or {}).get("clips") or {}).items()}
    g.append(_gate("R22", "with the v3/v4 rules off, decisions equal policy v2 on every "
                          "benchmark clip", bool(eq) and all(v is True for v in eq.values()),
                   eq or "no regression record"))
    cases = {x["case"]: x["after"]["verdict"] for x in (seg or {}).get("cases") or []}
    g.append(_gate("R23", "both known same-team merges stay handled (no identity covers both "
                          "people)", bool(cases) and all(v != "STILL_MERGED"
                                                         for v in cases.values()),
                   cases or "no regression record"))
    for x in g:
        art, lim, appr = META.get(x["id"], ("", "", ""))
        x.update(artifact=art, limitations=lim, approval=appr)
        d = DIMENSIONS.get(x["id"])
        if d:
            x["dimensions"] = dict(zip(("split", "labels", "users", "action", "approver"), d))
        if x["status"] != "PASS" and x["id"] in BLOCKED_ON:
            x["status"] = BLOCKED
            x["blocked_on"] = BLOCKED_ON[x["id"]]
    status = READY if all(x["status"] == "PASS" for x in g) else NOT_READY
    return {"status": status, "gates": g,
            "production_rollout_allowed": status == READY,
            "human_validated": False,
            "note": "simulated confirmation (arm E) is never user validation; model-made labels "
                    "are never human ground truth"}


def write() -> Dict[str, Any]:
    res = evaluate()
    os.makedirs(OUT_DIR, exist_ok=True)
    with io.open(os.path.join(OUT_DIR, "HYBRID_READINESS.json"), "w", encoding="utf-8",
                 newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    lines = ["# Hybrid persistent identity: readiness", "", f"**{res['status']}**", "",
             "Generated by `python scripts/hybrid_identity.py readiness`; do not edit by hand. "
             "Production identity stays `player_identity.mode: legacy`, and the hybrid "
             "layer's `production` rollout is refused while this says NOT_READY.", "",
             "| # | gate | status | evidence | artifact | limitations / approval | split | "
             "labels | users | action | approver |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in res["gates"]:
        ev = x["evidence"] if isinstance(x["evidence"], str) else json.dumps(
            x["evidence"], ensure_ascii=False, default=str)
        lim = "; ".join(v for v in (x.get("limitations"), x.get("approval") and
                                    f"approval: {x['approval']}",
                                    x.get("blocked_on") and f"blocked on: {x['blocked_on']}")
                        if v)
        d = x.get("dimensions") or {}
        lines.append(f"| {x['id']} | {x['gate']} | **{x['status']}** | "
                     f"{ev.replace('|', '/')[:420]} | {x.get('artifact', '')} | "
                     f"{lim.replace('|', '/')} | " + " | ".join(
                         str(d.get(k, "")).replace("|", "/") for k in
                         ("split", "labels", "users", "action", "approver")) + " |")
    n = sum(1 for x in res["gates"] if x["status"] == "PASS")
    nb = sum(1 for x in res["gates"] if x["status"] == BLOCKED)
    lines += ["", f"{n} of {len(res['gates'])} gates pass, {nb} BLOCKED (cannot pass without "
                  f"the people or footage named), the rest FAIL. Human validated: **NO**.", ""]
    with io.open(REPORT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return res
