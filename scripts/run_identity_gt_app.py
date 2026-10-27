"""
Launch the identity ground-truth review screen.

    python scripts/run_identity_gt_app.py [--port 8534]

Binds to 127.0.0.1 only, from the repository root (so .streamlit/config.toml applies), with the
app directory identity_gt_app/ - which has no pages/ - as the script directory. Reviewers sign in
with the token the administrator gave them; nothing else identifies them.

For a reviewer on another machine, publish this port only (for example through an SSH tunnel);
the project's dashboards on 8501/8502 show identity output and must not be reachable by a primary
reviewer.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8534)
    args = ap.parse_args()
    cmd = [sys.executable, "-m", "streamlit", "run",
           os.path.join(ROOT, "identity_gt_app", "app.py"),
           "--server.address", "127.0.0.1", "--server.port", str(args.port),
           "--server.headless", "true", "--browser.gatherUsageStats", "false"]
    return subprocess.call(cmd, cwd=ROOT, env=dict(os.environ, PYTHONIOENCODING="utf-8"))


if __name__ == "__main__":
    raise SystemExit(main())
