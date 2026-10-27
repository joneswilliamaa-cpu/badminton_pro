"""
Run every test module in src/tests and report a single aggregate.

ADDITIVE tooling. It does not change any test; it only discovers `src/tests/test_*.py`,
runs each in a subprocess (so one module's import failure cannot hide another's results),
and prints the per-file summary line that `_runner.py` already emits.

Why a subprocess per file: several modules construct pipeline objects and mutate
module-level config dicts. Sharing one interpreter would let module A's mutation decide
module B's result, which is exactly the class of error this project keeps finding.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(HERE, "src", "tests")
SUMMARY = re.compile(r"(\d+) passed, (\d+) failed")


def main() -> int:
    only = sys.argv[1:] or None
    files = sorted(f for f in os.listdir(TESTS)
                   if f.startswith("test_") and f.endswith(".py"))
    if only:
        files = [f for f in files if any(o in f for o in only)]
    total_pass = total_fail = 0
    bad = []
    for f in files:
        # encoding/errors are explicit: `text=True` alone decodes with the platform
        # default, which is cp1252 on Windows. A test whose failure message contains a
        # non-ASCII label - a Chinese stroke name, say - then crashes the RUNNER, and
        # the module reports "no summary" instead of the failure it was trying to show.
        p = subprocess.run([sys.executable, os.path.join(TESTS, f)],
                           capture_output=True, text=True, cwd=HERE,
                           encoding="utf-8", errors="replace")
        out = (p.stdout or "") + (p.stderr or "")
        m = None
        for m in SUMMARY.finditer(out):
            pass
        if m is None:
            bad.append(f)
            print(f"  ERROR   {f:<44} no summary (exit {p.returncode})")
            tail = [ln for ln in out.strip().splitlines() if ln.strip()][-6:]
            for ln in tail:
                print(f"            {ln}")
            continue
        npass, nfail = int(m.group(1)), int(m.group(2))
        total_pass += npass
        total_fail += nfail
        flag = "ok     " if p.returncode == 0 and nfail == 0 else "FAILED "
        if p.returncode != 0 or nfail:
            bad.append(f)
            print(f"  {flag} {f:<44} {npass} passed, {nfail} failed")
            for ln in out.splitlines():
                if ln.strip().startswith("FAIL "):
                    print(f"            {ln.strip()}")
        else:
            print(f"  {flag} {f:<44} {npass} passed")
    print(f"\n{len(files)} modules   {total_pass} passed   {total_fail} failed   "
          f"{len(bad)} module(s) not clean")
    if bad:
        print("not clean: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
