"""
Run the blind annotation app and restart it if the process dies (brief section 27).

    .venv313/Scripts/python.exe scripts/run_annotation_app_supervised.py [--port 8533]
    ... --port 8534 --sandbox <dir>   reliability verification: scripts/annotation_app_sandbox.py,
                                      every write (store copy, journal, checkpoints, exits,
                                      log) under <dir>, a test reviewer only

A C-level abort inside the video decoder (the 2026-10-06 `fctx->async_lock` assertion) kills
the whole Python process; nothing inside it can catch that. The labels are already on disk
(every save is fsynced and journalled), so the cure is to bring the app straight back:
    - every exit is logged to validation_external/annotations/_safety/app_exits.jsonl with the
      exit code and the last lines of the app's log
    - the app is restarted after a short back-off, at most --max-restarts times per hour; past
      that the supervisor stops and says so (a crash loop needs a person, not more restarts)
    - after a restart the reviewer's position and unsaved form come back from the checkpoint
Remember after any restart: open http://127.0.0.1:<port>/ once, so the single blind page is the
one being served (the streamlit_app/pages/ trap).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.external_validation import annotation_safety as S       # noqa: E402

APP = os.path.join(ROOT, "streamlit_app", "external_validation_annotation_app.py")
EXITS = os.path.join(S.SAFETY_DIR, "app_exits.jsonl")
LOG = os.path.join(ROOT, "outputs", "external_validation", "annotation_app.log")


def _tail(path, n=12):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()[-n:]
    except OSError:
        return []


def supervise(cmd, max_restarts=10, window_s=3600.0, backoff_s=2.0, log_path=LOG,
              exits_path=EXITS, sleep=time.sleep, run=None, env=None) -> dict:
    """Run `cmd` until it exits 0 or crashes more than max_restarts times within window_s.
    Returns the summary. `run` (tests) replaces subprocess execution."""
    starts = []
    while True:
        starts.append(time.time())
        if run is not None:
            rc = run(cmd)
        else:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, "ab") as log:
                rc = subprocess.call(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT,
                                     env=env)
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "exit_code": rc,
               "log_tail": _tail(log_path)}
        S._append_durable(exits_path, rec)
        if rc == 0:
            return {"status": "STOPPED_CLEANLY", "runs": len(starts)}
        recent = [t for t in starts if t >= time.time() - window_s]
        if len(recent) > max_restarts:
            return {"status": "GAVE_UP_CRASH_LOOP", "runs": len(starts),
                    "message": f"{len(recent)} crashes within {window_s:.0f} s - not restarting "
                               f"again; see {exits_path}"}
        sleep(backoff_s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8533)
    ap.add_argument("--max-restarts", type=int, default=10)
    ap.add_argument("--sandbox", default=None,
                    help="reliability verification: serve a sandboxed copy (never the real store)")
    a = ap.parse_args()
    app, env, kw = APP, None, {}
    if a.sandbox:
        sb = os.path.abspath(a.sandbox)
        os.makedirs(sb, exist_ok=True)
        app = os.path.join(ROOT, "scripts", "annotation_app_sandbox.py")
        env = dict(os.environ, ANNOTATION_SANDBOX_DIR=sb)
        kw = {"log_path": os.path.join(sb, "app.log"),
              "exits_path": os.path.join(sb, "app_exits.jsonl")}
    cmd = [sys.executable, "-m", "streamlit", "run", app, "--server.port", str(a.port),
           "--server.headless", "true"]
    print(supervise(cmd, max_restarts=a.max_restarts, env=env, **kw))


if __name__ == "__main__":
    main()
