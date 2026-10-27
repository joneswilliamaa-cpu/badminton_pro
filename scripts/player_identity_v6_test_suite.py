"""
The V6 repository test-suite run, module by module, in the schema the readiness gates read.

    python scripts/player_identity_v6_test_suite.py
    python scripts/player_identity_v6_test_suite.py --only identity annotation
    python scripts/player_identity_v6_test_suite.py --timeout 2400 --workers 3

WHY THIS SCRIPT EXISTS
    Gates 22, 28 and 29 of the V6 brief read
    `outputs/player_identity_benchmark/v6_tests.json`. That artefact was produced by a
    scratch runner which was not kept, so the evidence behind three gates could be
    refreshed only by hand - and hand-editing a gate's evidence is the one thing a gate
    must never permit. This is the named, repeatable producer.

WHY IT INVOKES EACH MODULE AS A SCRIPT AND NOT THROUGH pytest
    This repository's tests are plain asserts collected by `src/tests/_runner.py`, which
    runs them at import and prints `N passed, M failed`. `scripts/run_tests.py` - the
    repository's own runner, and the shape of the V5.1 baseline in `v5_1_tests.json` -
    therefore executes `python src/tests/test_x.py`.

    A pytest invocation of the same module is NOT the same measurement. pytest collects
    the module, `_runner.py` runs every test during that collection, and then
    `sys.exit()` inside `main()` aborts collection: pytest reports 0 passed / 0 failed
    with rc 5 for a module the script runner reports as 49 passed / 1 failed with rc 0
    (`test_bfmd_audit.py`, measured both ways). Scoring a pytest run against a
    script-run baseline would have invented a repository-wide regression that does not
    exist. The first attempt at this runner used pytest; its output was discarded rather
    than reported.

WHY IT RE-RUNS A NEW FAILURE IN ISOLATION
    Gate 29 excuses a failure that "passes when its module runs alone (a recorded
    parallel-run interaction)". The V5.1 baseline carries two such records - a shared
    display-name store read by `test_coach_dashboard_unified` test_48 and
    `test_player_display_names` test_42. This runner re-runs any module whose failure set
    grew against that baseline, alone, in a fresh interpreter, and records the outcome.
    The exemption is then a measurement rather than an assertion.

    A module that fails alone is a real regression. A module that passes alone failed
    because of something another module left behind, which is a property of the run and
    is recorded as such rather than silently forgiven.

WHY A FEW MODULES ARE RE-RUN UNDER pytest ANYWAY
    Two modules in `src/tests` are written pytest-style and print no summary when run as
    a script. The V5.1 baseline handled them by re-running them under pytest and saying
    so in a `rerun_note` ("pytest-style module: the per-module runner reads no summary;
    run under pytest: 36 passed"). This runner does the same, automatically, for any
    module whose script invocation yields no summary - and records which invocation
    produced the numbers, so no row is silently the product of a different measurement
    than the rest.

WHAT IT DOES NOT DO
    It does not skip a module, shorten a timeout to make a module pass, modify a test, or
    drop a failing test. A module that exceeds its budget is recorded as TIMEOUT with that
    budget: `test_bfmd_freeze_audit.py` scans the frozen corpus at import and already
    timed out at 2400 s in the V5.1 baseline, which is a pre-existing property of the
    suite and not a V6 effect. A module that prints no summary under either invocation is
    recorded NO_SUMMARY, which the gates read as not-ok, because a module that produced no
    evidence must not be able to satisfy a gate by exiting zero.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import io
import json
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Set

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = os.path.join(ROOT, "src", "tests")
BENCH = os.path.join(ROOT, "outputs", "player_identity_benchmark")
OUT = os.path.join(BENCH, "v6_tests.json")
LOG = os.path.join(BENCH, "v6_tests.log")
BASELINE = os.path.join(BENCH, "v5_1_tests.json")

PY = sys.executable

# PYTHONIOENCODING is not decoration. `scripts/run_tests.py` fixed the PARENT side of this
# problem - it decodes the child's output as UTF-8 so a non-ASCII failure message cannot
# crash the runner. The CHILD side is still open: when stdout is a pipe on Windows, Python
# encodes it as cp1252, so a module whose failure message embeds a non-ASCII character
# raises UnicodeEncodeError inside its own `print` and dies BEFORE printing its summary.
#
# Two modules do exactly that. `test_bfmd_bridge.py` and `test_bfmd_dataset.py` report a
# BFMD annotation filename containing a fullwidth exclamation mark (U+FF01, in "BEST MS
# MATCH！Lin Dan vs Lee Chong Wei"). Without this variable both read as "no summary"
# instead of the 45/2 and 34/4 they have reported in every run since V4 - a runner artefact
# that would have been recorded as a V6 test outcome. Measured both ways before fixing it.
CHILD_ENV = dict(os.environ, PYTHONIOENCODING="utf-8")

# `_runner.py` prints "<name>: N passed, M failed"; `run_tests.py` reads the same pair.
SUMMARY = re.compile(r"(\d+) passed, (\d+) failed")
# `_runner.py` prints "  FAIL  test_42_...: AssertionError: ..." for each failure.
FAIL_LINE = re.compile(r"^FAIL\s+(\S+?):?$|^FAIL\s+([^\s:]+):")
# pytest's own summary, used only for the pytest-style modules described above.
PYTEST_COUNT = re.compile(r"(\d+) (passed|failed|error|errors)")
PYTEST_FAIL = re.compile(r"^(?:FAILED|ERROR) [^:]+::([\w\[\]\-.]+)")


def parse(text: str) -> Dict[str, Any]:
    """Counts from the LAST summary line, failure names from the FAIL lines.

    The last summary wins because a module may run more than one `run_module` block; this
    is the same choice `scripts/run_tests.py` makes, so the counts are comparable.
    """
    hits = SUMMARY.findall(text)
    passed, failed = (int(hits[-1][0]), int(hits[-1][1])) if hits else (None, None)
    fails: List[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("FAIL"):
            continue
        hit = FAIL_LINE.match(line)
        if not hit:
            continue
        name = hit.group(1) or hit.group(2)
        if name and name not in fails:
            fails.append(name)
    return {"passed": passed, "failed": failed, "fails": fails, "no_summary": not hits}


def run_module(name: str, timeout: int) -> Dict[str, Any]:
    """One module, one fresh interpreter, invoked as a script. Never raises."""
    started = time.perf_counter()
    cmd = [PY, os.path.join(TESTS, name)]
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout,
                              env=CHILD_ENV)
    except subprocess.TimeoutExpired:
        return {"module": name, "status": "TIMEOUT", "passed": None, "failed": None,
                "errors": None, "rc": None, "fails": [], "tail": [],
                "seconds": int(round(time.perf_counter() - started)),
                "timeout_budget_seconds": timeout,
                "timeout_note": ("exceeded its budget; this module scans the frozen "
                                 "corpus at import and also timed out in the V5.1 "
                                 "baseline")}
    text = (proc.stdout or "") + (proc.stderr or "")
    p = parse(text)
    rc = proc.returncode
    note = None
    if p["no_summary"]:
        # The V5.1 baseline's own treatment of a pytest-style module. Recorded, not hidden.
        q = run_pytest(name, timeout)
        if q is not None and not q["no_summary"]:
            p, rc = q, q["rc"]
            note = ("pytest-style module: the script invocation reads no summary; "
                    f"run under pytest: {q['passed']} passed, {q['failed']} failed")
            text = q["text"]
        else:
            note = ("no '<n> passed, <m> failed' summary under either the script or the "
                    "pytest invocation; recorded as NO_SUMMARY so it cannot read as a "
                    "clean pass")
    status = "NO_SUMMARY" if p["no_summary"] else ("ok" if rc == 0 else "FAILED")
    bad = status != "ok" or bool(p["failed"]) or bool(p["fails"])
    tail = [ln for ln in text.strip().splitlines() if ln.strip()][-14:] if bad else []
    row: Dict[str, Any] = {
        "module": name, "status": status,
        "passed": p["passed"], "failed": p["failed"], "errors": p.get("errors") or 0,
        "rc": rc, "fails": p["fails"], "tail": tail,
        "seconds": int(round(time.perf_counter() - started)),
    }
    if note:
        row["rerun_note"] = note
        row["invocation"] = "pytest" if not p["no_summary"] else "script+pytest"
    return row


def run_pytest(name: str, timeout: int):
    """The fallback invocation, for a module that prints no summary as a script.

    Returns None if pytest is not installed, so the absence of pytest degrades to
    NO_SUMMARY rather than to a crash.
    """
    cmd = [PY, "-m", "pytest", os.path.join("src", "tests", name), "-q", "--no-header",
           "-p", "no:cacheprovider"]
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout,
                              env=CHILD_ENV)
    except (subprocess.TimeoutExpired, OSError):
        return None
    text = (proc.stdout or "") + (proc.stderr or "")
    if "No module named pytest" in text:
        return None
    counts = {"passed": 0, "failed": 0, "errors": 0}
    for n, kind in PYTEST_COUNT.findall(text):
        key = "errors" if kind.startswith("error") else kind
        counts[key] = max(counts[key], int(n))
    fails: List[str] = []
    for raw in text.splitlines():
        hit = PYTEST_FAIL.match(raw.strip())
        if hit and hit.group(1) not in fails:
            fails.append(hit.group(1))
    collected = any(counts.values()) or fails
    return {"passed": counts["passed"], "failed": counts["failed"] or len(fails),
            "errors": counts["errors"], "fails": fails, "no_summary": not collected,
            "rc": proc.returncode, "text": text}


def marks(row: Dict[str, Any]) -> Set[str]:
    """The comparable failure set of a row: named failures, plus a timeout sentinel.

    Identical to the set `player_identity_v6_readiness.py` builds for gate 29, so what
    this runner calls new is what the gate will call new.
    """
    out = set(row.get("fails") or [])
    if row.get("status") == "TIMEOUT":
        out.add("__TIMEOUT__")
    return out


def baseline_marks() -> Dict[str, Set[str]]:
    if not os.path.exists(BASELINE):
        return {}
    try:
        with io.open(BASELINE, encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {r.get("module"): marks(r) for r in rows or []}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeout", type=int, default=2400,
                    help="seconds per module before it is recorded as TIMEOUT "
                         "(2400 = the V5.1 baseline budget)")
    ap.add_argument("--workers", type=int, default=3,
                    help="modules in flight; 1 removes cross-module interaction entirely")
    ap.add_argument("--only", nargs="*", default=None,
                    help="substrings; only modules matching one of them are run")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    modules = sorted(n for n in os.listdir(TESTS)
                     if n.startswith("test_") and n.endswith(".py"))
    if a.only:
        modules = [n for n in modules if any(s in n for s in a.only)]
    before = baseline_marks()
    print(f"{len(modules)} module(s); script invocation; per-module timeout "
          f"{a.timeout}s; workers {a.workers}; baseline "
          f"{len(before) or 'ABSENT'}", flush=True)

    rows: List[Dict[str, Any]] = []
    t0 = time.perf_counter()
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        futures = {pool.submit(run_module, n, a.timeout): n for n in modules}
        for fut in concurrent.futures.as_completed(futures):
            row = fut.result()
            done += 1
            name = row["module"]
            if name not in before:
                row["baseline"] = "absent_at_v5_1"
            rows.append(row)
            print(f"  [{done:>3}/{len(modules)}] {name} {row['status']} "
                  f"{row['passed']} {row['failed']} {row['seconds']}s", flush=True)

    # ---- gate 29's exemption, measured rather than assumed
    #
    # `marks()` stays byte-identical to the set gate 29 builds, so what this runner calls
    # new is what the gate calls new. The isolation trigger is deliberately WIDER than
    # that set: a module left without a summary is also re-run alone, because "no
    # evidence" is the one outcome that must never be left unexplained.
    grew = [r for r in rows
            if (marks(r) - before.get(r["module"], set())) or r["status"] == "NO_SUMMARY"]
    if before and grew:
        print(f"\n{len(grew)} module(s) grew a failure against the V5.1 baseline; "
              f"re-running each alone", flush=True)
        for row in grew:
            alone = run_module(row["module"], a.timeout)
            row["isolated_run"] = {
                "passed": alone.get("passed"), "failed": alone.get("failed"),
                "passes_alone": alone["status"] == "ok" and not alone.get("failed"),
                "status": alone["status"], "fails": alone.get("fails"),
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "note": ("re-run alone in a fresh interpreter because its failure set "
                         "grew against the V5.1 baseline"),
            }
            print(f"  alone: {row['module']} {alone['status']} "
                  f"{alone.get('passed')} {alone.get('failed')} -> "
                  f"{'passes' if row['isolated_run']['passes_alone'] else 'FAILS'}",
                  flush=True)

    rows.sort(key=lambda r: r["module"])
    os.makedirs(BENCH, exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)

    states: Dict[str, int] = {}
    for row in rows:
        states[row["status"]] = states.get(row["status"], 0) + 1
    new = [{"module": r["module"],
            "new": sorted(marks(r) - before.get(r["module"], set())),
            "passes_alone": (r.get("isolated_run") or {}).get("passes_alone"),
            "baseline": r.get("baseline", "present_at_v5_1")}
           for r in rows if marks(r) - before.get(r["module"], set())]
    real_new = [n for n in new if not n["passes_alone"]]
    summary = {
        "invocation": "python src/tests/<module>  (script, as scripts/run_tests.py does)",
        "modules": len(rows), "states": states,
        "passed": sum(r["passed"] or 0 for r in rows),
        "failed": sum(r["failed"] or 0 for r in rows),
        "not_clean": sorted(r["module"] for r in rows
                            if r["status"] != "ok" or r.get("failed")),
        "new_vs_v5_1_baseline": new,
        "new_vs_v5_1_baseline_not_excused": real_new,
        "wall_seconds": round(time.perf_counter() - t0, 1),
        "written": os.path.relpath(a.out, ROOT).replace("\\", "/"),
    }
    with io.open(LOG, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(f"{row['module']} {row['status']} {row['passed']} {row['failed']} "
                     f"{row['seconds']}s\n")
        fh.write("\n" + json.dumps(summary, indent=1) + "\n")
    print("\n" + json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
