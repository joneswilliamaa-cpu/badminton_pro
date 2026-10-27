"""
Is there an evaluation dataset that may be used for the independent contact evaluation?

    python scripts/contact_evaluation_dataset_check.py [manifest.json]
        default manifest: config/contact_evaluation_manifest.json (none exists today)

Validates the manifest (src/contact_events/evaluation_manifest.validate) against the reviewer
registry and the data-usage registry, folds in the existing readiness record
(outputs/contact_stroke/next_eval/readiness.json), and writes
outputs/contact_stroke/production_readiness/evaluation_dataset_check.json.
Exit 0 only for READY_FOR_INDEPENDENT_EVALUATION; otherwise 1 (BLOCKED). Reads only.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DEFAULT = os.path.join(ROOT, "config", "contact_evaluation_manifest.json")
REGISTRY = os.path.join(ROOT, "config", "reviewer_registry.json")
READINESS = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval", "readiness.json")
HASH_INDEX = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness",
                          "registered_video_hashes.json")


def main(argv=None):
    from src.contact_events import data_usage as DU
    from src.contact_events import evaluation_manifest as EM
    argv = sys.argv[1:] if argv is None else argv
    path = argv[0] if argv else DEFAULT
    blockers = []
    errors = []
    if not os.path.exists(path):
        blockers.append("NO_FROZEN_EVALUATION_MANIFEST")
    else:
        manifest = json.load(open(path, encoding="utf-8"))
        registry = json.load(open(REGISTRY, encoding="utf-8"))
        used = DU.used()
        index = {}
        if os.path.exists(HASH_INDEX):
            index = json.load(open(HASH_INDEX, encoding="utf-8")).get("videos") or {}
        else:
            blockers.append("REGISTERED_VIDEO_HASH_INDEX_MISSING:"
                            "run scripts/build_registered_video_hashes.py")

        def usage_of(sha):
            """Every prior use of this CONTENT: the hash index (BFMD units are keyed by match
            name, so only their file hash can catch a renamed copy) and any unit keyed by it."""
            out = set((index.get(sha) or {}).get("usages") or [])
            for key, uses in used.items():
                if key.split("|", 2)[1] == sha:
                    out |= set(uses)
            return out
        errors = EM.validate(manifest, registry, usage_of)
        if errors:
            blockers.append("MANIFEST_INVALID")
    readiness = None
    if os.path.exists(READINESS):
        readiness = json.load(open(READINESS, encoding="utf-8"))
        unmet = [p.get("name") or p.get("prerequisite") for p in readiness.get("prerequisites") or []
                 if not p.get("met")]
        blockers += [f"READINESS_UNMET:{u}" for u in unmet]
    status = "READY_FOR_INDEPENDENT_EVALUATION" if not blockers else "BLOCKED"
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "status": status,
           "manifest": os.path.basename(path), "manifest_errors": errors,
           "blockers": blockers, "readiness_status": (readiness or {}).get("status")}
    out = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "evaluation_dataset_check.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(json.dumps(doc, indent=1))
    return 0 if status == "READY_FOR_INDEPENDENT_EVALUATION" else 1


if __name__ == "__main__":
    raise SystemExit(main())
