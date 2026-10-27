"""
Validate the BFMD contact labels (Phase 3) and write the report.

    .venv313/Scripts/python.exe scripts/validate_contact_labels.py
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact import labels as CL


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--window", type=int, default=15)
    ap.add_argument("--out-json", default=os.path.join(ROOT, "outputs", "contact",
                                                       "contact_label_validation.json"))
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    rep = CL.validate_all(window=a.window)
    os.makedirs(os.path.dirname(a.out_json), exist_ok=True)
    with io.open(a.out_json, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, ensure_ascii=False)

    print(json.dumps({
        "total_contacts": rep["total_contacts"],
        "videos": rep["videos"],
        "rates": rep["rates"],
        "aggregate": {k: v for k, v in sorted(rep["aggregate"].items())},
        "racket": rep["racket"],
        "per_stroke_trainable": {
            k: {"total": v.get("total", 0), "trainable": v.get("trainable", 0),
                "rate": round(v.get("trainable", 0) / max(1, v.get("total", 1)), 4)}
            for k, v in rep["per_stroke"].items()},
        "written": os.path.relpath(a.out_json, ROOT).replace("\\", "/"),
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
