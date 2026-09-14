"""
STEP 0 for MULTI_FRAME_CONTACT_CANDIDATE_DETECTION: record the SHA-256 of every trained
checkpoint the pipeline loads, before and after the work.

ADDITIVE tooling. It reads configuration and weights; it writes one JSON file and touches
nothing else. The point is not ceremony: this task adds a layer that consumes detector
output, and "no checkpoint was modified" has to be a checkable fact rather than an
assurance. The previous task's recorded hashes are compared against automatically when
they exist, so a silent change between tasks is also caught.

    python scripts/contact_checkpoint_baseline.py --out outputs/contact_detection/checkpoints_before.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PREVIOUS = os.path.join(HERE, "outputs", "shuttle_validity", "checkpoints_before.json")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def checkpoint_paths() -> dict:
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    return {
        "person": base["detector"]["weights"],
        "racket": cfg["racket"]["weights"],
        "shuttle": cfg["shuttle"]["weights"],
        "court": base["court"]["checkpoint"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="STEP 0 of the contact-detection task")
    a = ap.parse_args()

    paths = checkpoint_paths()
    out = {"recorded_at": a.label, "paths": paths, "checkpoints": {}, "missing": []}
    for name, rel in paths.items():
        p = rel if os.path.isabs(rel) else os.path.join(HERE, rel)
        if not os.path.exists(p):
            out["missing"].append(name)
            out["checkpoints"][name] = None
            continue
        out["checkpoints"][name] = sha256(p)

    if os.path.exists(PREVIOUS):
        with open(PREVIOUS, encoding="utf-8") as f:
            prev = json.load(f)["checkpoints"]
        out["previous_task_baseline"] = prev
        out["matches_previous_task_baseline"] = {
            k: (out["checkpoints"].get(k) == prev.get(k)) for k in prev}

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    for k, v in out["checkpoints"].items():
        print(f"  {k:<9} {v}")
    if "matches_previous_task_baseline" in out:
        print(f"  matches previous task: {out['matches_previous_task_baseline']}")
    print(f"-> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
