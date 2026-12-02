"""
Launch the badminton analytics dashboard.

    python run_dashboard.py

Binds to 127.0.0.1 only. Streamlit's default binds every network interface, and this
dashboard exposes pipeline run controls and a local language model, so it should not be
reachable from off the machine without a deliberate decision.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HERE, "streamlit_app", "app.py")


def main() -> int:
    # Streamlit through scripts/streamlit_entry.py: the same CLI, plus the fix for the harmless
    # WinError 10054 "_call_connection_lost" traceback a closed browser tab logs on Windows
    py = os.path.join(HERE, ".venv313", "Scripts", "python.exe")
    cmd = [py if os.path.exists(py) else sys.executable,
           os.path.join(HERE, "scripts", "streamlit_entry.py")] + [
        "run", APP,
        "--server.address", "127.0.0.1",
        "--server.port", os.environ.get("DASHBOARD_PORT", "8501"),
        "--browser.gatherUsageStats", "false",
        # Passed explicitly as well as in .streamlit/config.toml, so the limit holds even
        # when the app is launched from another working directory and the config file is
        # not discovered.
        "--server.maxUploadSize", "2048",
        "--server.maxMessageSize", "2048",
    ]
    print("http://127.0.0.1:" + os.environ.get("DASHBOARD_PORT", "8501"))
    # every torch.load in the dashboard is forced to weights_only=True (PyTorch honours this even
    # where code passes weights_only=False), so no checkpoint can execute code on load
    return subprocess.call(cmd, cwd=HERE,
                           env=dict(os.environ, TORCH_FORCE_WEIGHTS_ONLY_LOAD="1"))


if __name__ == "__main__":
    raise SystemExit(main())
