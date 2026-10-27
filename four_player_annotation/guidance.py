"""
Draft labelling guidance (`four_player_labeling_guidance/1`): provisional descriptions of the
draft candidate labels, general rules, the push/rush rule and the overlaps the owner should
review. It is shown to annotators and its version is stored on every event.

It is NOT a taxonomy and approves nothing. It may only ever be a draft, and it applies only to
the taxonomy it names: for any other taxonomy (for example an owner-approved one) the app shows
no guidance rather than mismatched descriptions. This module never writes a file.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, Optional

SCHEMA = "four_player_labeling_guidance/1"
DRAFT = "DRAFT_NOT_APPROVED"
DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config",
                            "labeling_guidance.draft.json")


def load(taxonomy: Dict[str, Any], path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The guidance for `taxonomy`, or None when the file names another taxonomy. A malformed
    or approved-looking file is refused (ValueError), never half-used."""
    path = path or DEFAULT_PATH
    raw = open(path, "rb").read()
    doc = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError("not a %s file: %s" % (SCHEMA, path))
    if doc.get("status") != DRAFT:
        raise ValueError("labelling guidance may only ever be a draft (%s)" % DRAFT)
    target = doc.get("for_taxonomy") or {}
    if (target.get("id"), target.get("version")) != (taxonomy["id"], taxonomy["version"]):
        return None
    labels = doc.get("labels")
    if not isinstance(labels, dict) or sorted(labels) != sorted(taxonomy["labels"]) or \
            not all(isinstance(v, str) and v.strip() for v in labels.values()):
        raise ValueError("the guidance must describe exactly the taxonomy's labels")
    if not isinstance(doc.get("push_rush"), dict) or not doc["push_rush"].get("rule"):
        raise ValueError("the guidance must state the push/rush rule")
    return {"id": doc["id"], "version": doc["version"], "ref": "%s@%s" % (doc["id"],
                                                                          doc["version"]),
            "status": DRAFT, "sha256": hashlib.sha256(raw).hexdigest(),
            "labels": dict(labels), "general_rules": list(doc.get("general_rules") or []),
            "push_rush": dict(doc["push_rush"]),
            "overlaps_for_review": list(doc.get("overlaps_for_review") or []),
            "note": doc.get("note", "")}
