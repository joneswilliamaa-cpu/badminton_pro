"""
Train the doubles stroke classifier, if the gate allows it.

    python -X utf8 scripts/doubles_stroke_train.py --export <annotation export folder> [--train]

Today the gate refuses, and this prints every reason and exits 3 without reading any data. With
--train it trains when every check in src/doubles_stroke/training.py passes; without it, a passing
gate only says so. A trained model is still not served until the owner names it in
config/doubles_stroke_model.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.doubles_stroke import training as TR                              # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", default=None, help="an annotation export folder")
    ap.add_argument("--train", action="store_true", help="train if the gate passes")
    ap.add_argument("--device", default="cpu")
    a = ap.parse_args(argv)
    gate = TR.training_gate(a.export)
    print(json.dumps({"verdict": gate["verdict"], "failing": gate["failing"],
                      "checks": [{k: c.get(k) for k in ("check", "status", "reason")}
                                 for c in gate["checks"]],
                      "training_started": False}, indent=1))
    if gate["verdict"] != TR.READY:
        return 3
    if not a.train:
        print("The gate passes. Nothing was trained; --train starts it.", file=sys.stderr)
        return 0
    out = TR.run(a.export, device=a.device)
    print(json.dumps({k: out.get(k) for k in ("trained", "refused", "failing", "folder", "sha256",
                                              "note")}, indent=1))
    return 0 if out["trained"] else 3


if __name__ == "__main__":
    sys.exit(main())
