"""
`streamlit` with two fixes; every dashboard launcher starts Streamlit through it.

  1  the Windows asyncio "WinError 10054 _call_connection_lost" log noise (below)
  2  stale project modules in a running server (watch_project_modules)

    python scripts/streamlit_entry.py run <app.py> [streamlit options]
    streamlit_head(root) -> the command prefix the launchers use

WHY. On Windows, Python's default (Proactor) event loop logs

    Exception in callback _ProactorBasePipeTransport._call_connection_lost()
    ConnectionResetError: [WinError 10054] An existing connection was forcibly closed ...

whenever a browser tab, a reload or a dropped websocket closes its connection abruptly. Nothing
failed: the peer had already gone, and the transport's final `socket.shutdown` hit a reset socket
(a known CPython issue). Streamlit keeps serving, but the traceback looks like a crash.

The fix keeps the default loop and installs an exception handler on it that drops exactly that
case - a ConnectionResetError raised from `_call_connection_lost` - and passes every other error
to asyncio's default handler unchanged. Nothing about Streamlit, its options or the apps changes.
"""
from __future__ import annotations

import asyncio
import os
import sys
from typing import List


def _benign_reset(context: dict) -> bool:
    exc = context.get("exception")
    if not isinstance(exc, ConnectionResetError):
        return False
    where = f"{context.get('handle', '')} {context.get('message', '')}"
    return "_call_connection_lost" in where


def _handler(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    if _benign_reset(context):
        return
    loop.default_exception_handler(context)


def install() -> None:
    """Every new event loop gets the handler (Streamlit creates its own with asyncio.run)."""
    if sys.platform != "win32":
        return
    base = asyncio.WindowsProactorEventLoopPolicy

    class _Policy(base):
        def new_event_loop(self):
            loop = super().new_event_loop()
            loop.set_exception_handler(_handler)
            return loop

    asyncio.set_event_loop_policy(_Policy())


def streamlit_head(root: str) -> List[str]:
    """The project's Python (.venv313 when present) running this entry point."""
    py = os.path.join(root, ".venv313", "Scripts", "python.exe")
    return [py if os.path.exists(py) else sys.executable,
            os.path.join(root, "scripts", "streamlit_entry.py")]


def watch_project_modules(root: str) -> None:
    """
    Make a running dashboard pick up edits to ANY project module, not only its own folder.

    Streamlit reloads an imported module on change only when its file is under the main
    script's folder or on PYTHONPATH (streamlit.file_util.file_in_pythonpath). Every app
    here lives in streamlit_app/dashboard/ but imports streamlit_app/services and src, so an
    edited service stayed stale in a running server while the edited page reloaded - and the
    new page called a function the old service did not have (AttributeError: module
    'doubles_slot_service' has no attribute 'player_counts', 2026-11-05). With the project
    root on PYTHONPATH those modules are watched too. Streamlit's default watch blacklist
    already excludes `**/.*` and `**/site-packages`, so .venv313 is never watched. Imports
    are unchanged: every app puts the root first on sys.path already.
    """
    paths = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    if not any(os.path.abspath(p) == os.path.abspath(root) for p in paths):
        os.environ["PYTHONPATH"] = os.pathsep.join([root] + paths)


def main() -> int:
    install()
    watch_project_modules(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from streamlit.web import cli
    return cli.main(prog_name="streamlit")


if __name__ == "__main__":
    raise SystemExit(main())
