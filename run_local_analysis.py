"""
Launch the coach dashboard in LOCAL ANALYSIS mode (streamlit_app/dashboard/local_app.py).

    python run_local_analysis.py

Binds to 127.0.0.1 only, on port 8540 (LOCAL_ANALYSIS_PORT), beside the production coach dashboard
(run_coach_dashboard.py, 8502). Both read the same stored analyses. Local mode authorises uploads per
file by the owner's statement; it changes no production flag and clears nothing for product use.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "streamlit_app", "dashboard", "local_app.py")


def main() -> int:
    # Streamlit through scripts/streamlit_entry.py: the same CLI, plus the fix for the harmless
    # WinError 10054 "_call_connection_lost" traceback a closed browser tab logs on Windows
    py = os.path.join(HERE, ".venv313", "Scripts", "python.exe")
    cmd = [py if os.path.exists(py) else sys.executable,
           os.path.join(HERE, "scripts", "streamlit_entry.py")] + [
        "run", APP,
        "--server.address", "127.0.0.1",
        "--server.port", os.environ.get("LOCAL_ANALYSIS_PORT", "8540"),
        "--browser.gatherUsageStats", "false",
        "--server.maxUploadSize", "2048",
    ]
    env = dict(os.environ, TORCH_FORCE_WEIGHTS_ONLY_LOAD="1")
    env.pop("HYBRID_IDENTITY_CONFIG", None)
    return subprocess.call(cmd, cwd=HERE, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
