"""
Human footage-rights review decisions (`footage_rights_review/2`): an append-only, hash-chained
log of decisions made by a person holding DATASET_RIGHTS_REVIEW. It RECORDS decisions; it never
makes one and never approves footage by itself.

    config/footage_rights_review_ledger.jsonl

ONE DECISION (action DECIDE)
    content_sha256        the exact bytes reviewed (a re-encode is different footage)
    decision              RIGHTS_CLEARED | NEEDS_MORE_EVIDENCE | REJECTED | LICENSE_BLOCKED
    permitted_uses        for RIGHTS_CLEARED: the uses the evidence supports
    declaration_sha256    the rights declaration the decision was based on. If that declaration
                          is later edited, the decision is STALE and no longer counts - the edit
                          is visible, and the earlier decision stays in the log
    evidence_reference    where the evidence is held
    reviewer              must hold DATASET_RIGHTS_REVIEW at the time
A later decision for the same bytes supersedes the earlier one; nothing is overwritten.

REVOCATION OF THE REVIEWER (owner decision, 2026-10-12)
    Blocks the reviewer's FUTURE decisions; does NOT silently invalidate the decisions they made
    while authorised. `current()` keeps such a decision DECIDED and reports
    `reviewer_authorised_now: false` so the change is visible in every audit.

RECONSIDERATION: `invalidate()` (action INVALIDATE)
    When new evidence requires reconsideration, a DATASET_RIGHTS_REVIEW holder - or
    PROJECT_OWNER - appends an invalidation naming the decision's entry_sha256, a reason and the
    new evidence. The decision stays in the log; the bytes are BLOCKED (`INVALIDATED`) until a
    NEW decision is recorded after the invalidation. Nothing falls back to an older decision.

LICENCE BLOCKS NEVER LAPSE THROUGH ROUTINE REVIEW
    - a documentary LICENSE_BLOCKED finding (the rights registry) is never lifted here at all;
      the data gate FAILs it whatever this log says;
    - a LICENSE_BLOCKED decision in this log stands against every later decision until
      PROJECT_OWNER - not a routine reviewer - invalidates it, citing documentary evidence (a
      new licence). `record()` refuses RIGHTS_CLEARED while one stands.

WHAT A DECISION CANNOT DO
    turn a filename, an upload record or technical access into a right.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, List, Optional, Sequence

from src.stroke_temporal import governance as GV

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION = "footage_rights_review/2"
LEDGER_PATH = os.path.join(ROOT, "config", "footage_rights_review_ledger.jsonl")
DECISIONS = ("RIGHTS_CLEARED", "NEEDS_MORE_EVIDENCE", "REJECTED", "LICENSE_BLOCKED")
USES = ("storage", "annotation", "training", "evaluation", "product")
DECIDE, INVALIDATE = "DECIDE", "INVALIDATE"


def declaration_sha(declaration: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(declaration, dict):
        return None
    return hashlib.sha256(json.dumps(declaration, sort_keys=True, default=str).encode()
                          ).hexdigest()


def _is_decision(e: Dict[str, Any]) -> bool:
    # entries written before version 2 carry no `action`; they are decisions
    return e.get("action", DECIDE) == DECIDE


class RightsReviews:
    def __init__(self, path: str = LEDGER_PATH, registry_path: str = GV.REGISTRY_PATH,
                 ledger_path: str = GV.LEDGER_PATH, anchor_dir: Optional[str] = None):
        self.log = GV.ChainedLog(path, anchor_dir)
        self.gov = GV.Governance(registry_path, ledger_path)

    # ------------------------------------------------------------------ read
    def history(self, content_sha256: str) -> List[Dict[str, Any]]:
        sha = str(content_sha256 or "").lower()
        return [e for e in self.log.entries() if e.get("content_sha256") == sha]

    def standing_licence_blocks(self, content_sha256: str) -> List[Dict[str, Any]]:
        """LICENSE_BLOCKED decisions for these bytes that no invalidation has lifted. Counted
        whatever the reviewer's authorisation (fail closed)."""
        hist = self.history(content_sha256)
        lifted = {e.get("invalidates") for e in hist if e.get("action") == INVALIDATE}
        return [e for e in hist if _is_decision(e) and e.get("decision") == "LICENSE_BLOCKED"
                and e.get("entry_sha256") not in lifted]

    def current(self, content_sha256: str, current_declaration_sha: Optional[str]
                ) -> Dict[str, Any]:
        """The decision that counts now, re-checked."""
        if self.log.verify():
            return {"state": "BROKEN", "reason": "RIGHTS_REVIEW_LOG_CHAIN_BROKEN"}
        hist = self.history(content_sha256)
        if not hist:
            return {"state": "NONE", "reason": "NO_RIGHTS_REVIEW_DECISION"}
        last = hist[-1]
        if last.get("action") == INVALIDATE:
            return {"state": "INVALIDATED",
                    "reason": "DECISION_INVALIDATED_PENDING_RECONSIDERATION",
                    "invalidated": (last.get("invalidates") or "")[:16]}
        blocks = self.standing_licence_blocks(content_sha256)
        e = blocks[-1] if blocks and last.get("decision") != "LICENSE_BLOCKED" else last
        ok, why = self.gov.effective(e.get("reviewer"), GV.RIGHTS_REVIEW, e.get("decided_at"))
        if not ok:
            return {"state": "INVALID", "reason": "REVIEWER_NOT_AUTHORISED_AT_DECISION:" + why,
                    "decision": e.get("decision")}
        if e.get("decision") == "RIGHTS_CLEARED" and \
                e.get("declaration_sha256") != current_declaration_sha:
            return {"state": "STALE", "reason": "DECLARATION_CHANGED_SINCE_THE_DECISION",
                    "decision": e.get("decision")}
        now_ok, now_why = self.gov.effective(e.get("reviewer"), GV.RIGHTS_REVIEW)
        out = {"state": "DECIDED", "decision": e.get("decision"),
               "permitted_uses": e.get("permitted_uses") or [],
               "entry_sha256": e.get("entry_sha256"),
               "decisions_on_record": sum(1 for x in hist if _is_decision(x)),
               "reviewer_authorised_now": now_ok,
               "reviewer_status_now": now_why}
        if e is not last:
            out["reason"] = "LICENCE_BLOCK_STANDS_AGAINST_A_LATER_DECISION"
        return out

    # ------------------------------------------------------------------ write
    def record(self, *, content_sha256: str, decision: str, reviewer: str,
               evidence_reference: str, permitted_uses: Sequence[str] = (),
               declaration_sha256: Optional[str] = None, notes: str = "") -> Dict[str, Any]:
        self.gov.assert_registry_sound()
        sha = str(content_sha256 or "").lower()
        if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise ValueError("content_sha256 must be the 64-hex digest of the reviewed bytes")
        if decision not in DECISIONS:
            raise ValueError("decision must be one of %s" % (DECISIONS,))
        if not (evidence_reference or "").strip():
            raise ValueError("a decision needs an evidence_reference")
        bad = [u for u in permitted_uses if u not in USES]
        if bad:
            raise ValueError("unknown use(s) %s" % bad)
        if decision == "RIGHTS_CLEARED" and (not permitted_uses or not declaration_sha256):
            raise ValueError("RIGHTS_CLEARED needs the permitted uses and the declaration it "
                             "rests on")
        ok, why = self.gov.effective(reviewer, GV.RIGHTS_REVIEW)
        if not ok:
            raise ValueError("reviewer lacks %s: %s" % (GV.RIGHTS_REVIEW, why))
        if decision == "RIGHTS_CLEARED" and self.standing_licence_blocks(sha):
            raise ValueError("these bytes are LICENSE_BLOCKED by decision %s; a routine review "
                             "cannot clear them. Only %s may invalidate that decision, citing "
                             "documentary evidence" % (
                                 self.standing_licence_blocks(sha)[-1]["entry_sha256"][:16],
                                 GV.OWNER))
        return self.log.append({"review_version": VERSION, "action": DECIDE,
                                "content_sha256": sha, "decision": decision,
                                "permitted_uses": sorted(permitted_uses),
                                "declaration_sha256": declaration_sha256,
                                "evidence_reference": evidence_reference, "reviewer": reviewer,
                                "decided_at": GV.now(), "notes": notes})

    def invalidate(self, *, decision_entry_sha256: str, actor: str, reason: str,
                   evidence_reference: str) -> Dict[str, Any]:
        """Reconsideration on new evidence. Appends; never edits or deletes."""
        self.gov.assert_registry_sound()
        target = next((e for e in self.log.entries()
                       if e.get("entry_sha256") == decision_entry_sha256), None)
        if target is None or not _is_decision(target):
            raise ValueError("no rights decision has entry_sha256 %r" % decision_entry_sha256)
        if any(e.get("invalidates") == decision_entry_sha256 for e in self.log.entries()):
            raise ValueError("that decision is already invalidated")
        if not (reason or "").strip() or not (evidence_reference or "").strip():
            raise ValueError("an invalidation needs a reason and the new evidence's reference")
        if actor != GV.OWNER and GV.is_reserved_identity(actor):
            raise ValueError("actor %r imitates the reserved identity %s" % (actor, GV.OWNER))
        if target.get("decision") == "LICENSE_BLOCKED" and actor != GV.OWNER:
            raise ValueError("a LICENSE_BLOCKED decision is invalidated only by %s, citing "
                             "documentary evidence; a routine reviewer cannot lift it" % GV.OWNER)
        if actor != GV.OWNER:
            ok, why = self.gov.effective(actor, GV.RIGHTS_REVIEW)
            if not ok:
                raise ValueError("actor lacks %s: %s" % (GV.RIGHTS_REVIEW, why))
        return self.log.append({"review_version": VERSION, "action": INVALIDATE,
                                "content_sha256": target["content_sha256"],
                                "invalidates": decision_entry_sha256,
                                "invalidated_decision": target.get("decision"),
                                "actor": actor, "reason": reason,
                                "evidence_reference": evidence_reference,
                                "invalidated_at": GV.now()})
