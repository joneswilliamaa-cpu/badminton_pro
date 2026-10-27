"""
Which stroke taxonomy the app labels with, and whether it is approved.

APPROVED only when an owner doubles taxonomy exists at the configured owner location AND passes
the project's own check (`src/stroke_doubles/training_readiness.taxonomy_problems`). Otherwise
the app runs on the DRAFT (the shared project file `config/doubles_stroke_taxonomy.draft.json`,
moved out of the app on 2026-10-25 with its bytes unchanged), status DRAFT_NOT_APPROVED, and every
export is training-ineligible. This module never writes a taxonomy.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, Optional

APPROVED, DRAFT = "APPROVED", "DRAFT_NOT_APPROVED"
DRAFT_SCHEMA = "four_player_annotation_taxonomy/1"


def _read(path: Optional[str]):
    if not path or not os.path.isfile(path):
        return None, None
    raw = open(path, "rb").read()
    try:
        # utf-8-sig accepts a BOM (Windows editors); the hash is still of the exact bytes
        return json.loads(raw.decode("utf-8-sig")), hashlib.sha256(raw).hexdigest()
    except ValueError:
        return "UNREADABLE", hashlib.sha256(raw).hexdigest()


def _draft(path: str, reasons) -> Dict[str, Any]:
    doc, sha = _read(path)
    if not isinstance(doc, dict) or doc.get("schema") != DRAFT_SCHEMA:
        raise ValueError("the draft taxonomy file is missing or malformed: %s" % path)
    labels = doc.get("labels")
    if not (isinstance(labels, list) and labels and all(isinstance(x, str) and x for x in labels)
            and len(set(labels)) == len(labels)):
        raise ValueError("the draft taxonomy's labels must be distinct non-empty strings")
    if "unknown" in [x.lower() for x in labels]:
        raise ValueError("'unknown' is a stroke status, never a class")
    if doc.get("status") != DRAFT:
        raise ValueError("the app's own taxonomy file may only ever be a draft")
    return {"id": doc["id"], "version": doc["version"], "labels": list(labels),
            "status": DRAFT, "source": "APP_DRAFT", "sha256": sha,
            "not_approved_because": list(reasons)}


def load(draft_path: str, owner_path: Optional[str]) -> Dict[str, Any]:
    owner, owner_sha = _read(owner_path)
    if owner is None:
        return _draft(draft_path, ["NO_OWNER_DOUBLES_TAXONOMY_AT_THE_CONFIGURED_LOCATION"])
    if owner == "UNREADABLE":
        return _draft(draft_path, ["OWNER_TAXONOMY_FILE_UNREADABLE"])
    from src.stroke_doubles.training_readiness import taxonomy_problems
    problems = taxonomy_problems(owner)
    if problems:
        return _draft(draft_path, ["OWNER_TAXONOMY:" + p for p in problems])
    return {"id": owner["id"], "version": str(owner.get("version") or owner_sha[:12]),
            "labels": list(owner["labels"]), "status": APPROVED, "source": "OWNER",
            "sha256": owner_sha, "not_approved_because": []}
