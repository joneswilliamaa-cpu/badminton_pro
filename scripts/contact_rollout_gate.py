"""
Pre-deployment gate for the contact features. Reads; never writes a flag.

    python scripts/contact_rollout_gate.py            # live state + the gate for "everything on"
Exit 0 when the live configuration violates nothing (today: everything off), 1 otherwise.
Writes outputs/contact_stroke/production_readiness/rollout_gate.json.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main():
    from src.contact_events import rollout as RO
    st = RO.state()
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "live": st,
           "gate_if_everything_on": RO.gate()}
    out = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "rollout_gate.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(json.dumps({"live_state": st["state"], "violations": st["violations"],
                      "allowed_if_everything_on": doc["gate_if_everything_on"]["allowed"],
                      "blocked": {k: v["reasons"] for k, v in
                                  doc["gate_if_everything_on"]["features"].items()}}, indent=1))
    return 0 if not st["violations"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
