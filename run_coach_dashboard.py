"""
Launch the redesigned Badminton AI Coach dashboard.

    python run_coach_dashboard.py

Binds to 127.0.0.1 only, on port 8502, so it can run beside the technical dashboard
(`run_dashboard.py`, port 8501) rather than instead of it. Both read the same analyses
from disk; neither runs inference on import.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "streamlit_app", "dashboard", "app.py")


def main() -> int:
    exe = os.path.join(HERE, ".venv313", "Scripts", "streamlit.exe")
    if not os.path.exists(exe):
        exe = None
    cmd = ([exe] if exe else [sys.executable, "-m", "streamlit"]) + [
        "run", APP,
        "--server.address", "127.0.0.1",
        "--server.port", os.environ.get("COACH_DASHBOARD_PORT", "8502"),
        "--browser.gatherUsageStats", "false",
        # Stated here as well as in .streamlit/config.toml so the limit holds when the
        # app is launched from another working directory and the config is not found.
        "--server.maxUploadSize", "2048",
        "--server.maxMessageSize", "2048",
    ]
    return subprocess.call(cmd, cwd=HERE)


if __name__ == "__main__":
    raise SystemExit(main())
