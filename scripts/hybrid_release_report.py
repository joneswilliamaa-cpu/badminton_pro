"""
The release-gate report: every one of the 23 gates of the existing framework
(src/identity/hybrid/readiness.py), machine-readable and human-readable.

    python scripts/hybrid_release_report.py

Reads (never re-decides) outputs/hybrid_identity/HYBRID_READINESS.json - gate statuses stay
exactly what the framework computed (PASS / FAIL / BLOCKED). For each gate it adds the exact
definition, the data it was measured on with a fingerprint, the command that reproduces it,
the metric and sample size, failure examples (outputs/hybrid_identity/gate_failures/), the
evidence files with sha256, the blocking dependencies (dependency_register.json) and the action
and approval required. Writes outputs/hybrid_identity/release/RELEASE_GATE_RESULTS.json and
reports/HYBRID_IDENTITY_RELEASE_GATE_RESULTS.md.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import time
from typing import List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "release", "RELEASE_GATE_RESULTS.json")
MD = os.path.join(ROOT, "reports", "HYBRID_IDENTITY_RELEASE_GATE_RESULTS.md")

BENCH_CMD = "python scripts/hybrid_identity_benchmark.py"
TEST_CMD = "python scripts/hybrid_identity_tests.py"
DEFS = {  # exact definitions: the gate text + the threshold the evidence applies
    "R01": ("automatic high-confidence identity works", "H1: AUTO precision >= 0.95 on every "
            "labelled clip with automatic observations; H3: no AUTO decision below the policy",
            BENCH_CMD),
    "R02": ("uncertain cases correctly become NEEDS_CONFIRMATION", "H2: the hybrid automatic "
            "arm withholds >= 80 % of the observations the persistent automatic arm got wrong; "
            "tests 02, 08", f"{BENCH_CMD}; {TEST_CMD}"),
    "R03": ("no forced low-confidence assignments", "H3 (structural) + tests 03, 04",
            f"{BENCH_CMD}; {TEST_CMD}"),
    "R04": ("same-team false merge gate passes", "H4: same-team false merges 0 on every "
            "labelled clip; H5: cross-team false merges 0", BENCH_CMD),
    "R05": ("camera-cut gate passes", "H6: 0 cut false merges and 0 wrong teammate links",
            BENCH_CMD),
    "R06": ("identity-segment transition support works", "test 10", TEST_CMD),
    "R07": ("real-user confirmation tested", "a real-user trial record with real users and a "
            "sign-off (outputs/hybrid_identity/real_user_trials.json)",
            "python scripts/hybrid_trial_analyze.py"),
    "R08": ("user confirmation store is immutable", "test 19", TEST_CMD),
    "R09": ("user corrections work", "tests 11, 12 + the benchmark correction run equals the "
            "clean run", f"{BENCH_CMD}; {TEST_CMD}"),
    "R10": ("gallery poisoning protection passes", "test 13 + H10: 0 poisoned gallery entries",
            f"{BENCH_CMD}; {TEST_CMD}"),
    "R11": ("blind human GT exists", "identity GT readiness GROUND_TRUTH_READY",
            "python scripts/identity_gt.py readiness"),
    "R12": ("final GT is frozen and hashed", "GT gates G13-G15 PASS",
            "python scripts/identity_gt.py readiness"),
    "R13": ("final benchmark passes", "scored once on frozen human ground truth of an "
            "independent final test", "python scripts/hybrid_human_eval.py evaluate --split "
            "FINAL_TEST"),
    "R14": ("short-video performance policy passes", "added wall time <= "
            "short_video_max_added_seconds on every short session",
            "python scripts/hybrid_identity_performance.py"),
    "R15": ("long-video performance passes", "FPS drop <= long_video_max_fps_drop on every long "
            "session", "python scripts/hybrid_identity_performance.py"),
    "R16": ("rollback tested", "tests 21, 22", TEST_CMD),
    "R17": ("shadow mode reproducible", "H12 + test 23", f"{BENCH_CMD}; {TEST_CMD}"),
    "R18": ("full regression passes", "0 new failures in the existing modules vs the recorded "
            "baseline and 0 failed hybrid tests", TEST_CMD),
    "R19": ("crossing evidence is calibrated on held-out footage (pre-registered rule)",
            "every held-out fold: mirrored false-SAME <= 0.01, 95 % CP bound <= 0.03, 0 swaps "
            "decided SAME, anchor truth check", "python scripts/hybrid_crossing_calibration.py"),
    "R20": ("clean-clip automatic coverage >= 0.90 x policy v2 (RL4)", "ratio >= 0.90 on "
            "every clean clip", "python scripts/hybrid_resolution_ablation.py"),
    "R21": ("simulated confirmation recovers clean-clip coverage (>= 0.90 x policy v2 within "
            "the shipped budget) with no merge, wrong identity or poisoning",
            "ratio >= 0.90 with 3 simulated answers on every clean clip, 0 merges / wrong / "
            "poisoning", "python scripts/hybrid_resolution_ablation.py"),
    "R22": ("with the v3/v4 rules off, decisions equal policy v2 on every benchmark clip",
            "byte-identical decisions", "python scripts/hybrid_identity_segment_regression.py"),
    "R23": ("both known same-team merges stay handled", "no identity covers both people in "
            "either case", "python scripts/hybrid_identity_segment_regression.py"),
}
DATA = {"model_made_dev": "MODEL-MADE labels, DEVELOPMENT clips",
        "synthetic": "synthetic test data", "none": "no data (nothing to measure yet)",
        "timing": "timing on one host", "label_free": "label-free anchors, development groups"}
BASIS = {"R01": "model_made_dev", "R02": "model_made_dev", "R03": "model_made_dev",
         "R04": "model_made_dev", "R05": "model_made_dev", "R06": "synthetic", "R07": "none",
         "R08": "synthetic", "R09": "model_made_dev", "R10": "model_made_dev", "R11": "none",
         "R12": "none", "R13": "none", "R14": "timing", "R15": "timing", "R16": "synthetic",
         "R17": "model_made_dev", "R18": "synthetic", "R19": "label_free",
         "R20": "model_made_dev", "R21": "model_made_dev", "R22": "model_made_dev",
         "R23": "model_made_dev"}
FILES = {"model_made_dev": ["outputs/hybrid_identity/hybrid_benchmark.json",
                            "outputs/hybrid_identity/resolution/ablation.json",
                            "outputs/hybrid_identity/segment_regression.json"],
         "synthetic": ["outputs/hybrid_identity/test_results.json"],
         "timing": ["outputs/hybrid_identity/hybrid_performance.json"],
         "label_free": ["outputs/hybrid_identity/resolution/crossing_calibration.json"],
         "none": ["artifacts/identity_ground_truth/readiness.json"]}


def sha(p):
    p = os.path.join(ROOT, p)
    if not os.path.exists(p):
        return None
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def labels_fingerprint():
    files = sorted(glob.glob(os.path.join(ROOT, "outputs", "player_identity_benchmark",
                                          "ground_truth", "**", "*.json"), recursive=True))
    h = hashlib.sha256()
    for f in files:
        h.update(os.path.relpath(f, ROOT).replace("\\", "/").encode())
        h.update(open(f, "rb").read())
    return {"files": len(files), "sha256": h.hexdigest()}


def main() -> int:
    rd = json.load(open(os.path.join(ROOT, "outputs", "hybrid_identity",
                                     "HYBRID_READINESS.json"), encoding="utf-8"))
    deps = json.load(open(os.path.join(ROOT, "outputs", "hybrid_identity", "release",
                                       "dependency_register.json"), encoding="utf-8"))
    fails_p = os.path.join(ROOT, "outputs", "hybrid_identity", "gate_failures",
                           "gate_failures.json")
    fails = json.load(open(fails_p, encoding="utf-8")) if os.path.exists(fails_p) else {}
    tests = json.load(open(os.path.join(ROOT, "outputs", "hybrid_identity",
                                        "test_results.json"), encoding="utf-8"))
    lab_fp = labels_fingerprint()
    blockers = {}
    for d in deps["dependencies"]:
        for g in d["blocks_gates"]:
            for gid in [x for x in DEFS if g.startswith(x)]:
                blockers.setdefault(gid, []).append(f"{d['id']} {d['status']}: "
                                                    f"{d['dependency']}")
    rows = []
    for g in rd["gates"]:
        gid = g["id"]
        name, definition, cmd = DEFS[gid]
        basis = BASIS[gid]
        row = {"id": gid, "gate": name, "definition": definition, "status": g["status"],
               "data": DATA[basis],
               "dataset_fingerprint": (lab_fp if basis == "model_made_dev" else
                                       {"test_results_sha256": sha(
                                           "outputs/hybrid_identity/test_results.json")}
                                       if basis == "synthetic" else None),
               "split": "DEVELOPMENT" if basis in ("model_made_dev", "label_free") else None,
               "human_ground_truth": False, "real_users": False,
               "command": cmd, "evidence": g["evidence"],
               "evidence_files": {f: sha(f) for f in FILES[basis]},
               "blocked_on": g.get("blocked_on"), "blocking_dependencies": blockers.get(gid, []),
               "approval_required": g.get("approval"), "dimensions": g.get("dimensions")}
        if gid in fails:
            f = fails[gid]
            row["failure_examples"] = {k: f[k] for k in f if k in (
                "metric", "mechanism", "split_person_label", "camera_cuts_between", "clip",
                "video_sha256", "ratio", "frames_after_crossing", "model_made_label_persons",
                "permitted_evidence")}
            if gid == "R20":
                row["failure_examples"] = {n: {k: v.get(k) for k in (
                    "ratio", "crossings", "crossings_by_text_sides",
                    "crossings_by_label_category", "video_sha256")}
                    for n, v in f["clips"].items() if not v.get("passes_0_90")}
        rows.append(row)
    pre = [{"module": m, "failing": c["now_failing"]}
           for m, c in tests["regression"]["comparison"].items() if c["now_failing"]]
    new = [{"module": m, "new": c["new_failures"]}
           for m, c in tests["regression"]["comparison"].items() if c["new_failures"]]
    res = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "status": rd["status"],
           "counts": {s: sum(1 for r in rows if r["status"] == s)
                      for s in ("PASS", "FAIL", "BLOCKED")},
           "production_rollout_allowed": rd.get("production_rollout_allowed"),
           "human_validated": False, "readiness_sha256": sha(
               "outputs/hybrid_identity/HYBRID_READINESS.json"),
           "tests": {"measured_at": tests["measured_at"],
                     "hybrid": {m: (v["passed"], v["failed"]) for m, v in
                                tests["modules"].items() if "hybrid" in m},
                     "existing_modules_compared": tests["regression"]["modules_compared"],
                     "new_failures": new, "pre_existing_failures": pre},
           "gates": rows}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    write_md(res)
    print(json.dumps(res["counts"]), res["status"])
    print("written", OUT, "and", MD)
    return 0


def _brief(ev) -> str:
    """One table cell: per-clip dicts shrink to their deciding numbers; never cut mid-value."""
    if isinstance(ev, str):
        return ev
    if isinstance(ev, dict) and isinstance(ev.get("sessions"), dict):
        ev = {"policy": ev.get("policy"), **ev["sessions"]}
    parts = []
    for k, v in (ev.items() if isinstance(ev, dict) else [("", ev)]):
        if isinstance(v, dict) and "ratio" in v:
            v = f"ratio {v['ratio']}"
        elif isinstance(v, dict) and "within" in v:
            v = f"adds {v.get('hybrid_adds_s')} s, FPS drop {v.get('fps_drop')}, " \
                f"within {v['within']}"
        elif not isinstance(v, str):
            v = json.dumps(v, default=str)
        parts.append(f"{k}: {v}" if k else v)
    out = "; ".join(parts)
    return out if len(out) <= 420 else out[:400].rsplit(";", 1)[0] + \
        "; ... (full evidence in the JSON)"


def _shared_sources(res) -> List[str]:
    """Clips of the failed gates that come from the same video file are not independent."""
    by = {}
    for r in res["gates"]:
        fe = r.get("failure_examples") or {}
        items = [fe] if "video_sha256" in fe else [dict(v, clip=k) for k, v in fe.items()
                                                    if isinstance(v, dict)]
        for it in items:
            if it.get("video_sha256") and it.get("clip"):
                by.setdefault(it["video_sha256"], set()).add(it["clip"])
    return [f"{', '.join(sorted(c))} (video sha256 `{s[:12]}…`)"
            for s, c in sorted(by.items()) if len(c) > 1]


def write_md(res):
    L = ["# Hybrid identity: release-gate results", "",
         "**For:** the project owner and release reviewers. Generated by "
         "`python scripts/hybrid_release_report.py` from "
         "`outputs/hybrid_identity/HYBRID_READINESS.json`; do not edit by hand.", "",
         f"**{res['status']}: {res['counts']['PASS']} PASS, {res['counts']['BLOCKED']} BLOCKED, "
         f"{res['counts']['FAIL']} FAIL.** Production rollout allowed: "
         f"**{res['production_rollout_allowed']}**. Human-validated: **no**. Real users: "
         f"**none**.", "",
         "The gate framework is unchanged (23 gates, statuses as the framework computes them). "
         "\"NOT EVALUATED\" is not a framework status: a gate whose evidence cannot exist yet "
         "is BLOCKED, one whose evidence fails its rule is FAIL. Every PASS rests on "
         "development footage, model-made labels, synthetic tests or one host's timing - "
         "none on independent human ground truth.", "",
         f"Tests ({res['tests']['measured_at']}): hybrid "
         + ", ".join(f"`{os.path.basename(m)}` {p}/{p + f}"
                     for m, (p, f) in res["tests"]["hybrid"].items())
         + f"; {res['tests']['existing_modules_compared']} existing modules compared with "
           f"their baseline: **{len(res['tests']['new_failures'])} new failures**. "
           "Pre-existing failures (identical in the baseline): "
         + "; ".join(f"`{os.path.basename(p['module'])}` {', '.join(p['failing'])}"
                     for p in res["tests"]["pre_existing_failures"]) + ".", "",
         "| gate | definition | status | data | metric / evidence | blocked by | action / approval |",
         "|---|---|---|---|---|---|---|"]
    for r in res["gates"]:
        ev = _brief(r["evidence"])
        L.append(f"| {r['id']} {r['gate']} | {r['definition']} | **{r['status']}** | "
                 f"{r['data']} | {ev.replace('|', '/')} | "
                 f"{'; '.join(r['blocking_dependencies']) or '-'} | "
                 f"{(r.get('dimensions') or {}).get('action') or '-'}; approver "
                 f"{(r.get('dimensions') or {}).get('approver') or '-'} |")
    L += ["", "## Failed gates: reproduced", ""]
    shared = _shared_sources(res)
    if shared:
        L += ["**Not independent:** these failing clips are different frame ranges of one "
              "video file, so they are not independent evidence: " + "; ".join(shared) + ".",
              ""]
    for r in res["gates"]:
        if r["status"] == "FAIL":
            L.append(f"**{r['id']}** — `{r['command']}`; details in "
                     "`outputs/hybrid_identity/gate_failures/gate_failures.json` "
                     "(`python scripts/hybrid_gate_failure_audit.py`).")
            L.append("")
            L.append("```")
            L.append(json.dumps(r.get("failure_examples"), indent=1, default=str)[:1800])
            L.append("```")
            L.append("")
    L += ["## Evidence files", "",
          "Data fingerprint of the model-made development labels: "
          f"`{res['gates'][0]['dataset_fingerprint']['sha256'][:16]}…` "
          f"({res['gates'][0]['dataset_fingerprint']['files']} files). Evidence sha256 per "
          "gate: `outputs/hybrid_identity/release/RELEASE_GATE_RESULTS.json`.", ""]
    with open(MD, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
