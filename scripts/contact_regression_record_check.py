"""
Is a recorded regression run a real measurement, and did it pass? Read-only.

    python scripts/contact_regression_record_check.py [record.json] [--control invalid.json]
        -> prints the verdict; with CONTACT_REGRESSION_CHECK_OUT set, also writes it there

A record is VALID only when every expected module - the contact suites (contact_stroke_tests.NEW)
plus every baseline module - is present, printed a summary (passed is not None), and did not die
at startup (a Windows NTSTATUS exit code >= 0xC0000000, e.g. 0xC0000142 STATUS_DLL_INIT_FAILED).
A VALID record PASSES only with 0 new failures against the baseline and 0 failures in the contact
suites (which have no baseline). Crashed, skipped or unstarted modules are INCOMPLETE, never
passing.

The release gate (`src/contact_events/release_gates.py`) is then evaluated against the record
and, with --control, against a known-invalid record, which must FAIL - so both of its detection
paths (failures in project-owned suites, modules that never ran) are shown on real evidence.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
NTSTATUS_MIN = 0xC0000000


def _crashed(code) -> bool:
    return isinstance(code, int) and (code < 0 or code >= NTSTATUS_MIN)


def check(record_path: str) -> dict:
    import contact_stroke_tests as R
    rec = json.load(open(record_path, encoding="utf-8"))
    base = json.load(open(R.BASELINE, encoding="utf-8"))
    expected = list(R.NEW) + list(base["modules"])
    mods = rec.get("modules") or {}
    rows = {}
    for m in expected:
        r = mods.get(m)
        if r is None:
            rows[m] = {"state": "NOT_IN_RECORD"}
            continue
        codes = [c for c in (r.get("exit"), r.get("script_exit")) if c is not None]
        state = ("STARTUP_CRASH" if any(_crashed(c) for c in codes) and r.get("passed") is None
                 else "NO_SUMMARY" if r.get("passed") is None else "EXECUTED")
        rows[m] = {"state": state, "passed": r.get("passed"), "failed": r.get("failed"),
                   "exit": r.get("exit"), "script_exit": r.get("script_exit"),
                   "runner": r.get("runner"), "seconds": r.get("seconds")}
    executed = [m for m, v in rows.items() if v["state"] == "EXECUTED"]
    incomplete = {m: v["state"] for m, v in rows.items() if v["state"] != "EXECUTED"}
    comp = ((rec.get("regression") or {}).get("comparison")) or {}
    new_failures = (rec.get("regression") or {}).get("new_failures")
    contact_failing = {m: rows[m]["failed"] for m in R.NEW
                       if rows[m]["state"] == "EXECUTED" and (rows[m]["failed"] or 0) > 0}
    pre_existing = {m: v.get("now_failing") for m, v in comp.items() if v.get("now_failing")
                    and not v.get("new_failures")}
    valid = not incomplete
    passed = valid and new_failures == 0 and not contact_failing
    return {
        "record": os.path.relpath(record_path, ROOT).replace("\\", "/"),
        "measured_at": rec.get("measured_at"), "python": rec.get("python"),
        "expected_modules": len(expected), "executed_modules": len(executed),
        "incomplete_modules": incomplete,
        "tests_passed": sum(rows[m]["passed"] or 0 for m in executed),
        "tests_failed": sum(rows[m]["failed"] or 0 for m in executed),
        "new_failures_vs_baseline": new_failures,
        "contact_suite_failures": contact_failing,
        "pre_existing_baseline_failures": pre_existing,
        "verdict": ("VALID_PASS" if passed else "VALID_FAIL" if valid else "INVALID_INCOMPLETE"),
        "modules": rows}


def gate_on(record_path: str) -> dict:
    from src.contact_events import release_gates as RG
    orig = RG.FILES["regression"]
    RG.FILES["regression"] = record_path
    try:
        ev = RG.evaluate()
    finally:
        RG.FILES["regression"] = orig
    g = ev["gates"]["regression_tests"]
    e = g["evidence"]
    return {"regression_tests": g["status"], "release_state": ev["release_state"],
            "new_failures": len(e.get("new_failures") or []),
            "new_modules_failing": e.get("new_modules_failing"),
            "modules_without_summary": len(e.get("modules_without_summary") or [])}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    control = None
    if "--control" in argv:
        i = argv.index("--control")
        control = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    record = argv[0] if argv else os.path.join(ROOT, "outputs", "contact_stroke",
                                               "test_results.json")
    out = check(record)
    out["release_gate_on_this_record"] = gate_on(record)
    if control:
        out["control"] = {"record": os.path.relpath(control, ROOT).replace("\\", "/"),
                          "check": {k: v for k, v in check(control).items() if k != "modules"},
                          "release_gate": gate_on(control)}
    dest = os.environ.get("CONTACT_REGRESSION_CHECK_OUT")
    if dest:
        with open(dest, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, indent=1, default=str)
    print(json.dumps({k: v for k, v in out.items() if k != "modules"}, indent=1, default=str))
    return 0 if out["verdict"] == "VALID_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
