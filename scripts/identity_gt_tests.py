"""
Run the identity ground-truth test modules and the existing annotation / ground-truth / identity
modules, and compare the existing ones with the baseline recorded BEFORE any identity-GT code
existed (artifacts/identity_ground_truth/regression_baseline.json).

    python scripts/identity_gt_tests.py [--new-only]

Writes artifacts/identity_ground_truth/test_results.json (read by the readiness gates). A
module's failures are compared test by test: a failure that was already in the baseline is
pre-existing, anything else is a regression.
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
GT_ROOT = os.path.join(ROOT, "artifacts", "identity_ground_truth")
BASELINE = os.path.join(GT_ROOT, "regression_baseline.json")
OUT = os.path.join(GT_ROOT, "test_results.json")
NEW = ["src/tests/test_identity_gt.py", "src/tests/test_identity_gt_security.py",
       "src/tests/test_identity_gt_ui.py", "src/tests/test_identity_gt_regression.py"]


def run(module: str) -> dict:
    t0 = time.time()
    p = subprocess.run([sys.executable, "-X", "utf8", module], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=7200,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    tests = {}
    for m in re.finditer(r"^\s*(PASS|FAIL)\s+(test_\w+)", p.stdout or "", re.M):
        tests[m.group(2)] = m.group(1)
    passed = failed = None
    for line in reversed((p.stdout or "").splitlines()):
        mm = re.search(r"(\d+) passed, (\d+) failed", line)
        if mm:
            passed, failed = int(mm.group(1)), int(mm.group(2))
            break
    return {"exit": p.returncode, "passed": passed, "failed": failed, "tests": tests,
            "seconds": round(time.time() - t0, 1),
            "stderr_tail": (p.stderr or "")[-800:] if p.returncode else ""}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--new-only", action="store_true")
    args = ap.parse_args()
    with open(BASELINE, encoding="utf-8") as fh:
        base = json.load(fh)
    modules = list(NEW) + ([] if args.new_only else list(base["modules"]))
    res = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "python": sys.version.split()[0],
           "modules": {}}
    for m in modules:
        res["modules"][m] = run(m)
        r = res["modules"][m]
        print(f"{m}: exit {r['exit']}, {r['passed']} passed, {r['failed']} failed", flush=True)
    comp, new_failures = {}, 0
    for m, b in base["modules"].items():
        if m not in res["modules"]:
            continue
        now = res["modules"][m]
        was = {t.rstrip(":") for t in b.get("failing") or []}
        failing = {t for t, s in now["tests"].items() if s == "FAIL"}
        new = sorted(failing - was)
        broken = now["passed"] is None and b.get("passed") is not None
        comp[m] = {"baseline_failing": sorted(was), "now_failing": sorted(failing),
                   "new_failures": new, "baseline_passed": b.get("passed"),
                   "now_passed": now["passed"], "no_summary": broken}
        new_failures += len(new) + int(broken)
    res["regression"] = {"baseline_measured_at": base.get("measured_at"),
                         "modules_compared": len(comp), "new_failures": new_failures,
                         "comparison": comp}
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    print(f"\nregression: {len(comp)} existing module(s) compared, {new_failures} new "
          f"failure(s)\nwritten {OUT}")
    bad = any(r["exit"] != 0 for m, r in res["modules"].items() if m in NEW)
    return 1 if bad or new_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
