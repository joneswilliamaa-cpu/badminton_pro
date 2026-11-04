"""
Real-footage evaluation of the rule-based doubles stroke classifier (and the TCN, when it has an
approved model), through src/doubles_stroke/footage_evaluation.py.

    python -X utf8 scripts/doubles_footage_evaluation.py                   readiness; exit 3 if blocked
    python -X utf8 scripts/doubles_footage_evaluation.py --export F        readiness, with the labels
        gate checking annotation export folder F (before a freeze names one; refused with --run)
    python -X utf8 scripts/doubles_footage_evaluation.py --write-status L  also save it under
        outputs/stroke_classification/four_player/footage_evaluation/L/ (a new folder only)
    python -X utf8 scripts/doubles_footage_evaluation.py --freeze-preview  print what a freeze
        would pin today; writes nothing
    python -X utf8 scripts/doubles_footage_evaluation.py --run --label L   readiness, freeze, the
        per-video gate, then scoring; saves under .../L/. Exit 0 EVALUATED, 3 BLOCKED, 4 INVALID

No video is opened, decoded or hashed. The freeze record
(config/doubles_stroke_footage_evaluation_freeze.json) is written by the owner and an operator,
never here: --freeze-preview only prints the values it would pin, so the owner can check them
before approving the protocol.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.doubles_stroke import footage_evaluation as FE                     # noqa: E402

EXIT = {FE.EVALUATED: 0, FE.READY: 0, FE.BLOCKED: 3, FE.INVALID: 4}
OWNER_FIELDS = {
    "schema": FE.FREEZE_SCHEMA,
    "owner_approval_reference": "<the owner's approval of this protocol and split>",
    "frozen_at": "<ISO time, before any result is seen>",
    "protocol": {"pairing_tolerance_frames": "<integer 0-%d, chosen before scoring>"
                 % FE.MAX_TOLERANCE_FRAMES, "first_evaluation": True},
    "dataset": {"manifest_sha256": "<from below>",
                "export_dir": "<the annotation export folder, relative to the repository>",
                "export_records_sha256": "<records.jsonl sha256 in its export manifest>",
                "results": {"<session_id>": {"path": "<the gated route's stored result>",
                                             "sha256": "<its bytes' sha256>"}}}}


def _shown(folder: str) -> str:
    """The folder relative to the repository; never a full path (it can carry a user name)."""
    try:
        return os.path.relpath(folder, ROOT)
    except ValueError:                                  # another drive
        return os.path.join("<outside the repository>", os.path.basename(folder))


def main(argv=None, paths=None, **inject) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write-status", metavar="LABEL")
    ap.add_argument("--freeze-preview", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--label")
    ap.add_argument("--export", metavar="FOLDER")
    a = ap.parse_args(argv)
    if a.export:
        paths = {**(paths or {}), "export": os.path.abspath(a.export)}
    if a.freeze_preview:
        values = FE.freeze_values(paths)
        print(json.dumps({"freeze_values_now": values, "the_owner_and_operator_add": OWNER_FIELDS,
                          "note": "printed only; no freeze record is written"}, indent=1))
        return 0
    try:
        if a.run:
            if not a.label:
                raise FE.Refused("RUN_NEEDS_A_LABEL")
            FE.status_folder(a.label, paths)          # refused before anything is read
            doc = FE.run(paths, **inject)
            folder = FE.write_status(doc, a.label, paths)
            print(json.dumps({"status": doc["status"], "saved": _shown(folder),
                              "blockers": doc.get("blockers"), "reasons": doc.get("reasons")},
                             indent=1))
            return EXIT[doc["status"]]
        if a.write_status:
            FE.status_folder(a.write_status, paths)
        ready = FE.readiness(paths, **{k: v for k, v in inject.items()
                                       if k in ("video_status", "holders", "model_status")})
        doc = {**ready, "status": ready["verdict"]}
        if a.write_status:
            doc["saved"] = _shown(FE.write_status(doc, a.write_status, paths))
    except FE.Refused as exc:
        print(json.dumps({"verdict": "REFUSED", "reason": str(exc)}))
        return 2
    print(json.dumps(doc, indent=1))
    return EXIT[ready["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
