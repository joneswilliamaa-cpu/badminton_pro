"""
The mandatory release gates for contact detection and the release state they imply.

    python scripts/contact_release_gates.py
        -> outputs/contact_stroke/production_readiness/release_gates.json
Reads recorded evidence only; changes nothing. Exit 0 only for PRODUCTION_READY_PENDING_APPROVAL
or PRODUCTION_ENABLED.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main():
    from src.contact_events import release_gates as RG
    doc = RG.evaluate()
    doc["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    out = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "release_gates.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1, default=str)
    print(json.dumps({"release_state": doc["release_state"],
                      "gates": {k: v["status"] for k, v in doc["gates"].items()}}, indent=1))
    return 0 if doc["release_state"] in ("PRODUCTION_READY_PENDING_APPROVAL",
                                         "PRODUCTION_ENABLED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
