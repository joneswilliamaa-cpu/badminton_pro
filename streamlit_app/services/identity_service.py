"""
Identity and appearance artefact loading, scoped to the analysis that produced it.

WHY THIS IS ITS OWN MODULE
    Reading identity artefacts is not pipeline execution, so it does not belong in
    `pipeline_service` on layering grounds alone. It was also moved for a practical
    reason worth recording: Streamlit re-runs the page script on every interaction but
    does NOT re-import service modules already in `sys.modules`. Adding a function to an
    imported module is therefore invisible to a running server until it restarts, and
    restarting throws away the uploaded video and the analysis in session state.

    New modules are imported fresh. Putting the loader here means a running dashboard
    picks it up without losing the operator's session.

THE SCOPE CHECK IS THE POINT
    Identity records carry `<clip>:<track_id>` ids and the outputs directory holds runs
    from several different videos. Matching on the bare track suffix would attach one
    match's jersey number and shirt colour to a different match's player - the most
    convincing way to be wrong about identity, because the number is real, it was
    measured, and it belongs to someone else.
"""
from __future__ import annotations

import glob
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "identity_service/1"

# Audit outputs, not observations of players.
NON_RECORD_FILES = ("verification.json", "negative_control.json")


def identity_records(analysis: Optional[Dict[str, Any]] = None) -> List[dict]:
    """
    Identity and appearance records BELONGING TO THIS ANALYSIS, or [].

    Computes nothing: the records are whatever the identity subsystem wrote, statuses
    included. Passing None deliberately skips the scope check and returns whatever is on
    disk - useful for inspection, never for attribution.
    """
    out: List[dict] = []
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "player_identity",
                                              "*.json"))):
        if os.path.basename(path) in NON_RECORD_FILES:
            continue
        # Narrow on purpose. A blanket `except Exception` here once swallowed a NameError
        # from a missing import and returned [] - a silent empty result that looked
        # exactly like "this run had no identity records".
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        records = doc.get("records") or []
        if not records:
            continue
        if scope_matches(doc, records, analysis):
            out = records
    return out


def scope_matches(doc: Dict[str, Any], records: Sequence[dict],
                  analysis: Optional[Dict[str, Any]]) -> bool:
    """Whether these records were produced from the same footage as this analysis."""
    if analysis is None:
        return True
    session = str((analysis or {}).get("session_id") or "")
    if doc.get("session_id") and doc.get("session_id") == session:
        return True
    haystack = " ".join(str(x) for x in (
        session,
        (analysis or {}).get("video") or "",
        (analysis or {}).get("jsonl") or "")).lower()
    scopes = {str(r.get("scoped_track_id", "")).rsplit(":", 1)[0].strip().lower()
              for r in records}
    scopes.discard("")
    # A scope matches when its clip name appears in this analysis's own identifiers.
    # Nothing is ever matched on the track number alone.
    return any(sc and sc in haystack for sc in scopes)


def record_for_track(records: Sequence[dict], track_id: Optional[str]
                     ) -> Optional[dict]:
    """
    The record for one track, matched on the suffix of an ALREADY-SCOPED list.

    Safe only because `identity_records` has established that every record in the list
    came from this analysis's footage. Calling this against an unscoped list is how the
    cross-video mix-up happens.
    """
    if not track_id:
        return None
    want = str(track_id).rsplit("_", 1)[-1]
    for rec in records or []:
        suffix = str(rec.get("scoped_track_id", "")).rsplit(":", 1)[-1]
        if suffix == str(track_id) or suffix == want:
            return rec
    return None
