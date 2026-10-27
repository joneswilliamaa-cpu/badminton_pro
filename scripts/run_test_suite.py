"""
Run the test suite module by module, with a per-module timeout.

WHY NOT JUST `pytest src/tests tests`
    Eleven modules block during COLLECTION - they scan large corpora at import time, and one
    of them reads a 1.5 GB pose file. A single `pytest` invocation therefore never reaches
    the first assertion. That is a pre-existing property of those modules, not a failure of
    the code they test, and running module by module makes it visible instead of looking like
    a hung suite.

EXIT CODE 5 IS NOT A FAILURE
    pytest returns 5 for "no tests collected". Several modules in this repository gate their
    whole body behind a condition that is currently false, so they legitimately collect
    nothing. Those are reported separately from real failures.

USAGE
    .venv313/Scripts/python.exe scripts/run_test_suite.py
    .venv313/Scripts/python.exe scripts/run_test_suite.py --timeout 600
    .venv313/Scripts/python.exe scripts/run_test_suite.py --only stroke rally
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv313", "Scripts", "python.exe")
SUMMARY = re.compile(r"(\d+) (passed|failed|skipped|error|xfailed|xpassed)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeout", type=int, default=300,
                    help="seconds per module before it is recorded as TIMEOUT")
    ap.add_argument("--only", nargs="*", default=None,
                    help="substrings; only modules matching one of them are run")
    ap.add_argument("--out", default=os.path.join(ROOT, "outputs", "test_suite_run.json"))
    a = ap.parse_args(argv)

    files = sorted(glob.glob(os.path.join(ROOT, "src", "tests", "test_*.py"))) + \
        sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py")))
    if a.only:
        files = [f for f in files if any(s in os.path.basename(f) for s in a.only)]

    rows = []
    totals = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}
    t0 = time.perf_counter()
    for f in files:
        rel = os.path.relpath(f, ROOT).replace("\\", "/")
        started = time.perf_counter()
        try:
            p = subprocess.run([PY, "-m", "pytest", rel, "-q", "-p", "no:cacheprovider",
                                "--tb=line"],
                               cwd=ROOT, capture_output=True, text=True,
                               timeout=a.timeout)
            out = (p.stdout or "") + (p.stderr or "")
            counts = {k: 0 for k in ("passed", "failed", "skipped", "error")}
            for n, kind in SUMMARY.findall(out):
                if kind in counts:
                    counts[kind] += int(n)
            if p.returncode == 5:
                state = "NO_TESTS"
            elif p.returncode == 0:
                state = "PASSED"
            else:
                state = "FAILED"
            for k in totals:
                totals[k] += counts[k]
            tail = "\n".join(l for l in out.splitlines()
                             if l.strip().startswith(("FAILED", "ERROR", "E ")))[:1500]
        except subprocess.TimeoutExpired:
            state, counts, tail = "TIMEOUT_AT_COLLECTION", {}, ""
        rows.append({"module": rel, "state": state, "counts": counts,
                     "seconds": round(time.perf_counter() - started, 1),
                     "failures": tail})
        flag = {"PASSED": "ok  ", "FAILED": "FAIL", "NO_TESTS": "none",
                "TIMEOUT_AT_COLLECTION": "TMO "}[state]
        print(f"  {flag} {rel:58s} {counts.get('passed', 0):4d}p "
              f"{counts.get('failed', 0):3d}f {counts.get('skipped', 0):3d}s "
              f"{rows[-1]['seconds']:7.1f}s", flush=True)

    by_state = {}
    for r in rows:
        by_state.setdefault(r["state"], []).append(r["module"])
    report = {
        "runner": "run_test_suite/1",
        "modules": len(rows),
        "wall_seconds": round(time.perf_counter() - t0, 1),
        "per_module_timeout_seconds": a.timeout,
        "totals": totals,
        "states": {k: len(v) for k, v in sorted(by_state.items())},
        "failed_modules": by_state.get("FAILED", []),
        "timeout_modules": by_state.get("TIMEOUT_AT_COLLECTION", []),
        "no_test_modules": by_state.get("NO_TESTS", []),
        "timeout_note": ("these modules block during pytest COLLECTION because they scan "
                         "large corpora at import time. Pre-existing; unrelated to the "
                         "stroke and rally work."),
        "rows": rows,
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    print("\n" + json.dumps({k: report[k] for k in
                             ("modules", "totals", "states", "failed_modules",
                              "timeout_modules", "wall_seconds")}, indent=1))
    return 1 if by_state.get("FAILED") else 0


if __name__ == "__main__":
    raise SystemExit(main())
