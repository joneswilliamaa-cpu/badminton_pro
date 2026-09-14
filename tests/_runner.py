"""
Minimal test runner so tests/ works without adding pytest to the venvs.

The venvs in this project are version-pinned on purpose (rfdetr 1.8.3 in .venv-bench
backs the three detector checkpoints), so a test framework is not worth an install into
them. These tests are plain asserts; discovering and calling them takes ten lines.

pytest is still supported: every test file is a valid pytest module and will be
collected normally if pytest is ever present.
"""
from __future__ import annotations

import sys
import traceback


def run_module(namespace, name="tests"):
    tests = sorted((k, v) for k, v in namespace.items()
                   if k.startswith("test_") and callable(v))
    passed, failed = [], []
    for tname, fn in tests:
        try:
            fn()
            passed.append(tname)
            print(f"  PASS  {tname}")
        except Exception as exc:                      # noqa: BLE001
            failed.append((tname, exc))
            print(f"  FAIL  {tname}: {type(exc).__name__}: {exc}")
            traceback.print_exc(limit=3)
    print(f"\n{name}: {len(passed)} passed, {len(failed)} failed")
    return 1 if failed else 0


def main(namespace, name="tests"):
    sys.exit(run_module(namespace, name))
