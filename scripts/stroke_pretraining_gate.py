"""
The pre-training gate for a nine-class stroke model. It can only REFUSE: it never trains, never
imports a model library and never writes weights.

    python scripts/stroke_pretraining_gate.py           # print the verdict; exit 0 READY, 1 BLOCKED
    python scripts/stroke_pretraining_gate.py --write   # also save
                                  outputs/stroke_classification/pretraining_gate.json
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "pretraining_gate.json")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    from src.stroke_temporal import training_gate as TG
    rep = TG.evaluate()
    print(json.dumps(rep, indent=1, default=str))
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rep, fh, indent=1, default=str)
    return 0 if rep["verdict"] == "READY_FOR_TRAINING" else 1


if __name__ == "__main__":
    raise SystemExit(main())
