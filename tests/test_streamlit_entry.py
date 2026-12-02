"""
scripts/streamlit_entry.py - the one way every dashboard launcher starts Streamlit.

    python tests/test_streamlit_entry.py      (or pytest)

Checks the two fixes it carries (the Windows WinError 10054 log noise; stale project modules in a
running server) and that every launcher goes through it. Starts no server.
"""
from __future__ import annotations

import asyncio
import io
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import streamlit_entry as E                                               # noqa: E402

_PASSED, _FAILED = [], []
LAUNCHERS = ("run_coach_dashboard.py", "run_dashboard.py", "run_local_analysis.py",
             os.path.join("scripts", "evaluation_scope.py"))


class _ProactorBasePipeTransport:            # the real callback's qualname
    def _call_connection_lost(self, exc):
        raise ConnectionResetError(10054, "An existing connection was forcibly closed")


class _Other:
    def reset_elsewhere(self):
        raise ConnectionResetError(10054, "a reset that matters")

    def broken(self):
        raise ValueError("a real bug")


def _logged(fixed: bool) -> str:
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    log = logging.getLogger("asyncio")
    log.addHandler(h)
    old = asyncio.get_event_loop_policy()
    try:
        if fixed:
            E.install()
        elif sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

        async def main():
            loop = asyncio.get_running_loop()
            loop.call_soon(_ProactorBasePipeTransport()._call_connection_lost, None)
            loop.call_soon(_Other().reset_elsewhere)
            loop.call_soon(_Other().broken)
            await asyncio.sleep(0.05)
        asyncio.run(main())
    finally:
        log.removeHandler(h)
        asyncio.set_event_loop_policy(old)
    return buf.getvalue()


def test_01_the_benign_reset_is_silenced_and_nothing_else_is():
    out = _logged(fixed=True)
    if sys.platform == "win32":
        assert "_call_connection_lost" not in out
    assert "reset_elsewhere" in out and "ValueError" in out


def test_02_without_the_fix_the_reset_is_logged():
    out = _logged(fixed=False)
    assert "_call_connection_lost" in out


def test_03_project_modules_are_watched_and_the_venv_is_not():
    from streamlit import config, file_util
    from streamlit.watcher.folder_black_list import FolderBlackList
    old = os.environ.get("PYTHONPATH")
    try:
        os.environ.pop("PYTHONPATH", None)
        E.watch_project_modules(ROOT)
        E.watch_project_modules(ROOT)                                  # idempotent
        assert os.environ["PYTHONPATH"].split(os.pathsep).count(ROOT) == 1
        bl = FolderBlackList(config.get_option("server.folderWatchBlacklist"))

        def watched(p):
            return file_util.file_in_pythonpath(p) and not bl.is_blacklisted(p)
        assert watched(os.path.join(ROOT, "streamlit_app", "services", "doubles_slot_service.py"))
        assert watched(os.path.join(ROOT, "src", "doubles_slots", "run.py"))
        assert not watched(os.path.join(ROOT, ".venv313", "Lib", "site-packages", "numpy",
                                        "__init__.py"))
    finally:
        if old is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = old


def test_04_every_launcher_starts_streamlit_through_the_entry_point():
    for rel in LAUNCHERS:
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert "streamlit_entry.py" in src, rel
        assert "streamlit.exe" not in src, rel


# =========================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print("  PASS %s" % name)
        except Exception as exc:                                         # noqa: BLE001
            _FAILED.append(name)
            print("  FAIL %s: %s: %s" % (name, type(exc).__name__, str(exc)[:400]))
    print("\n%d passed, %d failed" % (len(_PASSED), len(_FAILED)))
    raise SystemExit(1 if _FAILED else 0)
