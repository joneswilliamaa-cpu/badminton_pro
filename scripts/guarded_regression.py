"""
Run the regression runner (scripts/contact_stroke_tests.py) with the restricted-video guard
(scripts/regression_guard/sitecustomize.py) active in DENY mode in every Python process it starts.

    python scripts/guarded_regression.py --log GUARD.jsonl [runner arguments, e.g. run]

Every video file under the repository and the external-dataset folder is restricted: opening it,
handing it to OpenCV or PyAV, or naming it to a subprocess is refused BEFORE access and logged
(area, extension and a path hash - never a name). Synthetic clips written to the temp folder are
unaffected. After the run it prints how many processes were guarded and every refusal; it exits
with the runner's code, or 3 when any restricted access was attempted.
"""
from __future__ import annotations

import collections
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD_DIR = os.path.join(ROOT, "scripts", "regression_guard")


def guard_env(log_path: str, mode: str = "deny") -> dict:
    roots = [ROOT, os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
                                "badminton_pro", "external_datasets")]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([GUARD_DIR] + [p for p in env.get(
        "PYTHONPATH", "").split(os.pathsep) if p])
    env.update(RESTRICTED_VIDEO_GUARD=mode, RESTRICTED_VIDEO_GUARD_ROOTS=os.pathsep.join(roots),
               RESTRICTED_VIDEO_GUARD_LOG=os.path.abspath(log_path))
    return env


def summarise(log_path: str) -> dict:
    rows = []
    if os.path.isfile(log_path):
        with open(log_path, encoding="utf-8") as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
    events = [r for r in rows if r.get("event") == "RESTRICTED_VIDEO_ACCESS"]
    return {"guarded_processes": sum(1 for r in rows if r.get("event") == "GUARD_ACTIVE"),
            "restricted_access_attempts": len(events),
            "by_area_and_kind": dict(collections.Counter(
                "%s %s %s" % (r["area"], r["kind"], r["script"]) for r in events))}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--log" not in argv:
        print(__doc__)
        return 2
    i = argv.index("--log")
    log_path, rest = argv[i + 1], argv[:i] + argv[i + 2:]
    if os.path.exists(log_path):
        print("the guard log must not exist yet: %s" % log_path)
        return 2
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(ROOT, "scripts",
                                                                    "contact_stroke_tests.py")]
                       + rest, cwd=ROOT, env=guard_env(log_path))
    s = summarise(log_path)
    print(json.dumps({"runner_exit": p.returncode, **s}, indent=1))
    return 3 if s["restricted_access_attempts"] else p.returncode


if __name__ == "__main__":
    raise SystemExit(main())
