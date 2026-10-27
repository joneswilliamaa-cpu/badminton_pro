"""
The held-out freeze (`stroke_heldout_freeze/1`): acceptance criteria and data minimums are
frozen BEFORE any held-out label is recorded.

This is a PROCEDURAL requirement and is treated as one. Label counts cannot show it, so it rests
on an explicit approval record:

    config/stroke_heldout_freeze.approvals.jsonl   append-only, hash-chained approvals by a
                                                   STROKE_REQUIREMENTS_APPROVE holder (granted
                                                   only by PROJECT_OWNER)

The approval binds the exact bytes of BOTH frozen documents:

    config/stroke_training_requirements.proposed.json    the data minimums (and its own approval)
    config/stroke_acceptance_criteria.proposed.json      the acceptance criteria

and is judged like every other approval (APPROVED / NOT_APPROVED / STALE / INVALID). On top of
the record, what CAN be checked mechanically is checked:

    freeze()                       refuses while the minimums are unapproved, while the criteria
                                   fail strict validation (`acceptance_criteria.validate`: an
                                   owner value unset, malformed or out of range, a section
                                   missing, a contradiction with the minimums), or without a
                                   reference
    labels_before_freeze(...)      every HELDOUT label record whose store timestamp precedes the
                                   freeze approval. Any such record makes the held-out set
                                   unusable (the manifest builder and the training gate FAIL it)
    a later edit of either document makes the freeze STALE - the frozen values moved

WHAT IT CANNOT SHOW
    The store's `recorded_at` comes from the labelling machine's clock, and the approval's from
    the approver's. A wrong clock, or labels kept outside the store and typed in later, are not
    detectable here; that is why the approval itself - a person stating the criteria were frozen
    first - is the primary evidence, not the timestamps.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from src.stroke_temporal import governance as GV

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION = "stroke_heldout_freeze/1"
SUBJECT_VERSION = "heldout_labelling_freeze/1"
PATHS = {
    "requirements": os.path.join(ROOT, "config", "stroke_training_requirements.proposed.json"),
    "requirements_approvals": os.path.join(ROOT, "config",
                                           "stroke_training_requirements.approvals.jsonl"),
    "acceptance_criteria": os.path.join(ROOT, "config",
                                        "stroke_acceptance_criteria.proposed.json"),
    "heldout_freeze": os.path.join(ROOT, "config", "stroke_heldout_freeze.approvals.jsonl"),
    "reviewers": GV.REGISTRY_PATH,
    "ledger": GV.LEDGER_PATH,
}


def _bytes(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def subject(paths: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """The two frozen documents' hashes, and the single hash an approval binds."""
    p = {**PATHS, **(paths or {})}
    req, crit = _bytes(p["requirements"]), _bytes(p["acceptance_criteria"])
    out = {"requirements_sha256": hashlib.sha256(req).hexdigest() if req is not None else None,
           "acceptance_criteria_sha256": hashlib.sha256(crit).hexdigest()
           if crit is not None else None}
    out["subject_sha256"] = hashlib.sha256(json.dumps(
        {k: out[k] for k in ("requirements_sha256", "acceptance_criteria_sha256")},
        sort_keys=True).encode()).hexdigest() if None not in out.values() else None
    return out


def criteria_unset(paths: Optional[Dict[str, str]] = None) -> List[str]:
    """The owner's acceptance decisions still unset, by exact name."""
    from src.stroke_temporal import acceptance_criteria as ACR
    p = {**PATHS, **(paths or {})}
    return ACR.missing_decisions(ACR.load(p["acceptance_criteria"]))


def _log(p: Dict[str, str], gov: GV.Governance) -> GV.ApprovalLog:
    return GV.ApprovalLog(p["heldout_freeze"], GV.REQUIREMENTS_APPROVE, gov)


def status(paths: Optional[Dict[str, str]] = None,
           gov: Optional[GV.Governance] = None) -> Dict[str, Any]:
    """APPROVED / NOT_APPROVED / STALE / INVALID. A freeze is a HISTORICAL fact - "these values
    were fixed at that moment" - so, like a rights decision, it stands after its approver is
    revoked (reported as `approver_authorised_now: false`); revoking cannot reopen labels that
    were correctly recorded after it. The EARLIEST approval of the current subject is the
    freeze time."""
    p = {**PATHS, **(paths or {})}
    gov = gov or GV.Governance(p["reviewers"], p["ledger"])
    subj = subject(p)
    log = _log(p, gov)
    if log.verify():
        return {"status": "INVALID", "reasons": ["FREEZE_LOG_CHAIN_BROKEN"], "subject": subj}
    rows = [e for e in log.entries() if e.get("action") == "APPROVE"]
    if not rows:
        return {"status": "NOT_APPROVED", "reasons": ["NO_HELDOUT_FREEZE_APPROVAL"],
                "subject": subj}
    match = [e for e in rows if e.get("subject_version") == SUBJECT_VERSION
             and subj["subject_sha256"] and e.get("subject_sha256") == subj["subject_sha256"]]
    if not match:
        return {"status": "STALE", "reasons": ["FROZEN_DOCUMENTS_CHANGED_SINCE_THE_FREEZE"],
                "subject": subj}
    e = match[0]
    ok, why = gov.effective(e.get("approved_by"), GV.REQUIREMENTS_APPROVE, e.get("approved_at"))
    if not ok:
        return {"status": "INVALID", "reasons": ["APPROVER_NOT_AUTHORISED_AT_FREEZE:" + why],
                "subject": subj}
    now_ok, now_why = gov.effective(e.get("approved_by"), GV.REQUIREMENTS_APPROVE)
    return {"status": "APPROVED", "reasons": [], "approved_at": e.get("approved_at"),
            "approved_by": e.get("approved_by"), "entry_sha256": e.get("entry_sha256"),
            "approver_authorised_now": now_ok, "approver_status_now": now_why,
            "subject": subj}


def freeze(*, approver: str, reference: str, statement: str = "",
           paths: Optional[Dict[str, str]] = None,
           gov: Optional[GV.Governance] = None) -> Dict[str, Any]:
    """Record the freeze. The approver states, by recording it, that no held-out label exists
    yet; the store timestamps are then checked against this record."""
    from src.stroke_temporal import training_gate as TG
    p = {**PATHS, **(paths or {})}
    gov = gov or GV.Governance(p["reviewers"], p["ledger"])
    policy, pst, _ = TG.approved_requirements(p, gov)
    if not policy:
        raise ValueError("the data minimums must be APPROVED before they can be frozen: %s"
                         % pst.get("reasons"))
    from src.stroke_temporal import acceptance_criteria as ACR
    unset = criteria_unset(p)
    if unset:
        raise ValueError("the acceptance criteria still have values only the owner can set: %s"
                         % unset)
    problems = ACR.validate(ACR.load(p["acceptance_criteria"]), policy)
    if problems:
        raise ValueError("the acceptance criteria do not validate: %s" % problems)
    subj = subject(p)
    return _log(p, gov).approve(subject_version=SUBJECT_VERSION,
                                subject_sha256=subj["subject_sha256"], approver=approver,
                                reference=reference,
                                statement=statement or "acceptance criteria and data minimums "
                                "frozen; no held-out label has been recorded")


def labels_before_freeze(store, candidates: Sequence[Dict[str, Any]],
                         approved_at: Optional[str]) -> List[str]:
    """HELDOUT event keys with any record (any pass) recorded before `approved_at`; with no
    freeze, every HELDOUT event that has a record."""
    from src.stroke_temporal import annotation_store as AS
    when = GV._iso(approved_at) if approved_at else None
    keys = [AS.event_key({"video_sha256": str(c.get("content_sha256") or "").lower(),
                          "contact_frame": f})
            for c in candidates if c.get("partition") == "HELDOUT"
            for f in c.get("contact_frames") or []]
    early = []
    for k in keys:
        for e in store.history(k):
            t = GV._iso(e.get("recorded_at"))
            if when is None or t is None or t < when:
                early.append(k)
                break
    return early
