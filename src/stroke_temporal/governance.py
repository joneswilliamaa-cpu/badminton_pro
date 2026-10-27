"""
Annotation governance for nine-class stroke work (`stroke_governance/1`): who may annotate,
adjudicate, review footage rights and approve - with provenance, effective dates, revocation
and an append-only, hash-chained history. It EXTENDS the existing reviewer registry:

    config/reviewer_registry.json            IDENTITY (reviewer_id, display_name, role, status,
                                             registered_at) - unchanged, written by a person
    config/stroke_permission_ledger.jsonl    PERMISSIONS - every grant and revocation, chained

WHY A LEDGER, NOT MORE `scope` ENTRIES
    The registry's inline `scope` list can be edited without trace. A permission that changes
    with no history is exactly what this milestone must prevent, so stroke permissions are
    honoured ONLY from the ledger; a stroke scope typed into the registry by hand grants nothing.

PERMISSIONS
    STROKE_ANNOTATE_PASS_1 / STROKE_ANNOTATE_PASS_2   the two independent labelling passes
    STROKE_ADJUDICATE                                 resolves disagreements (a third person)
    STROKE_CONTRACT_APPROVE                           approves the annotation contract
    STROKE_REQUIREMENTS_APPROVE                       approves data requirements and the
                                                      training dataset manifest
    DATASET_RIGHTS_REVIEW                             records footage rights decisions

RULES (each refusal is a ValueError; nothing is coerced)
    - the reviewer must exist in the registry with identity fields (display_name,
      registered_at) and be ACTIVE; the APPROVE permissions also require role
      APPROVING_AUTHORITY (the role the project's annotation policy names)
    - no self-grant; every entry carries `authorised_by` and an `authorisation_reference`
      (where the authorisation is written down)
    - APPROVE permissions and DATASET_RIGHTS_REVIEW are granted only by PROJECT_OWNER;
      labelling permissions by PROJECT_OWNER or an effective contract approver
    - separation of duties: an approver holds no labelling permission and vice versa (the
      existing policy does not permit an annotator to approve their own contract)
    - a broken chain makes NOTHING effective (fail closed)
    - `PROJECT_OWNER` is a reserved SYSTEM identity: it is never a reviewer. A registry entry
      that spells it (in any case, spacing or width) is refused, and while one exists no
      permission may change and no approval may be recorded
    - a GRANT counts only if it was itself authorised: owner-only permissions by PROJECT_OWNER,
      labelling permissions by PROJECT_OWNER or by a then-effective contract approver, never
      self-granted, always with a reference. A grant appended around `grant()` that breaks
      these rules is ignored and reported (`status()["unauthorised_ledger_grants"]`)
    - every append is anchored outside the working copy (`audit_anchor.py`)

THE CODE NEVER REGISTERS ANYONE. `grant` / `revoke` exist for the person running the project;
the repository ships no ledger, so every permission is absent and every gate that needs one
reports BLOCKED.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from src.stroke_temporal import audit_anchor as AA

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION = "stroke_governance/1"
REGISTRY_PATH = os.path.join(ROOT, "config", "reviewer_registry.json")
LEDGER_PATH = os.path.join(ROOT, "config", "stroke_permission_ledger.jsonl")
OWNER = "PROJECT_OWNER"
APPROVER_ROLE = "APPROVING_AUTHORITY"

PASS_1 = "STROKE_ANNOTATE_PASS_1"
PASS_2 = "STROKE_ANNOTATE_PASS_2"
ADJUDICATE = "STROKE_ADJUDICATE"
CONTRACT_APPROVE = "STROKE_CONTRACT_APPROVE"
REQUIREMENTS_APPROVE = "STROKE_REQUIREMENTS_APPROVE"
RIGHTS_REVIEW = "DATASET_RIGHTS_REVIEW"
LABELLING = (PASS_1, PASS_2, ADJUDICATE)
APPROVALS = (CONTRACT_APPROVE, REQUIREMENTS_APPROVE)
PERMISSIONS = LABELLING + APPROVALS + (RIGHTS_REVIEW,)
OWNER_ONLY = APPROVALS + (RIGHTS_REVIEW,)
RESERVED_IDENTITIES = (OWNER,)


def _norm_identity(value) -> str:
    """Case-, width- and separator-insensitive form: `Project Owner`, `project-owner` and a
    full-width `ＰＲＯＪＥＣＴ＿ＯＷＮＥＲ` all normalise to the same token."""
    s = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(ch for ch in s if ch.isalnum())


def is_reserved_identity(value) -> bool:
    n = _norm_identity(value)
    return bool(n) and n in {_norm_identity(r) for r in RESERVED_IDENTITIES}


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _iso(v) -> Optional[datetime.datetime]:
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        t = datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)


def entry_sha(entry: Dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k != "entry_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


class ChainedLog:
    """An append-only JSONL file where every entry carries the previous entry's sha256."""

    def __init__(self, path: str, anchor_dir: Optional[str] = None):
        self.path = path
        self.anchor_dir = anchor_dir
        self.last_anchor: Optional[Dict[str, Any]] = None

    def entries(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as fh:
            return [json.loads(l) for l in fh if l.strip()]

    def verify(self) -> List[str]:
        problems, prev = [], None
        try:
            rows = self.entries()
        except ValueError:
            return ["unreadable entry"]
        for i, e in enumerate(rows):
            if e.get("prev_entry_sha256") != prev:
                problems.append("entry %d: broken link" % i)
            if entry_sha(e) != e.get("entry_sha256"):
                problems.append("entry %d: content changed" % i)
            prev = e.get("entry_sha256")
        return problems

    def append(self, body: Dict[str, Any]) -> Dict[str, Any]:
        if self.verify():
            raise ValueError("the history is broken; nothing may be appended until it is "
                             "investigated: %s" % self.verify()[:3])
        rows = self.entries()
        entry = dict(body)
        entry["recorded_at"] = entry.get("recorded_at") or now()
        entry["prev_entry_sha256"] = rows[-1]["entry_sha256"] if rows else None
        entry["entry_sha256"] = entry_sha(entry)
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, sort_keys=True, default=str) + "\n")
        self.last_anchor = AA.anchor(self.path, len(rows) + 1, entry["entry_sha256"],
                                     self.anchor_dir)
        return entry


def load_registry(path: str = REGISTRY_PATH) -> Dict[str, Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as fh:
            revs = json.load(fh).get("reviewers") or []
    except (OSError, ValueError):
        return {}
    return {r["reviewer_id"]: r for r in revs if isinstance(r, dict) and r.get("reviewer_id")}


class Governance:
    """Effective permissions = registry identity + the ledger's grants and revocations."""

    def __init__(self, registry_path: str = REGISTRY_PATH, ledger_path: str = LEDGER_PATH,
                 anchor_dir: Optional[str] = None):
        self.registry_path = registry_path
        self.ledger = ChainedLog(ledger_path, anchor_dir)

    # ------------------------------------------------------------------ read
    def registry(self) -> Dict[str, Dict[str, Any]]:
        return load_registry(self.registry_path)

    def registry_problems(self) -> List[str]:
        """Defects that make the registry unsafe to act on (writes refuse while any exists)."""
        try:
            with open(self.registry_path, encoding="utf-8") as fh:
                revs = json.load(fh).get("reviewers") or []
        except (OSError, ValueError):
            return []
        ids = [r.get("reviewer_id") for r in revs if isinstance(r, dict)]
        out = ["RESERVED_SYSTEM_IDENTITY_IN_REGISTRY:%s" % i for i in ids
               if is_reserved_identity(i)]
        seen = set()
        for i in ids:
            if _norm_identity(i) in seen:
                out.append("DUPLICATE_REVIEWER_ID:%s" % i)
            seen.add(_norm_identity(i))
        return out

    def assert_registry_sound(self) -> None:
        problems = self.registry_problems()
        if problems:
            raise ValueError("the reviewer registry must be corrected before any permission, "
                             "approval or decision is recorded: %s" % problems)

    def _identity_problem(self, rid: str, permission: str) -> Optional[str]:
        if is_reserved_identity(rid):
            return "RESERVED_SYSTEM_IDENTITY"
        r = self.registry().get(rid)
        if not r:
            return "NOT_IN_REVIEWER_REGISTRY"
        if not r.get("display_name") or not _iso(r.get("registered_at")):
            return "REGISTRY_IDENTITY_INCOMPLETE"
        if r.get("status") != "ACTIVE":
            return "REVIEWER_NOT_ACTIVE"
        if permission in APPROVALS and r.get("role") != APPROVER_ROLE:
            return "ROLE_IS_NOT_APPROVING_AUTHORITY"
        return None

    def effective(self, rid: str, permission: str, at: Optional[str] = None
                  ) -> Tuple[bool, str]:
        """(granted?, reason). Fail closed on a broken chain or an identity problem."""
        if permission not in PERMISSIONS:
            return False, "UNKNOWN_PERMISSION"
        if self.ledger.verify():
            return False, "PERMISSION_LEDGER_CHAIN_BROKEN"
        prob = self._identity_problem(rid, permission)
        if prob:
            return False, prob
        when = _iso(at) if at else datetime.datetime.now(datetime.timezone.utc)
        if when is None:
            return False, "INVALID_TIME"
        state, reason = False, "NO_GRANT_IN_LEDGER"
        for e in self.ledger.entries():
            if e.get("reviewer_id") != rid or e.get("permission") != permission:
                continue
            if e.get("action") == "GRANT" and self._grant_problem(e):
                continue                       # an unauthorised grant grants nothing
            start = _iso(e.get("effective_from"))
            if start is None or start > when:
                continue
            if e.get("action") == "GRANT":
                until = _iso(e.get("effective_until"))
                state, reason = (True, "GRANTED") if (until is None or until > when) \
                    else (False, "GRANT_EXPIRED")
            elif e.get("action") == "REVOKE":
                state, reason = False, "REVOKED"
        if state and permission in APPROVALS and any(
                self._holds(rid, p, when) for p in LABELLING):
            return False, "SEPARATION_OF_DUTIES_HOLDS_LABELLING_PERMISSION"
        return state, reason

    def _grant_problem(self, e: Dict[str, Any]) -> Optional[str]:
        """Why a GRANT entry does not count (None when it does). Checked when the permission is
        USED, so an entry appended around `grant()` cannot escalate anyone."""
        rid, perm, by = e.get("reviewer_id"), e.get("permission"), e.get("authorised_by")
        if not (e.get("authorisation_reference") or "").strip():
            return "NO_AUTHORISATION_REFERENCE"
        if not by or _norm_identity(by) == _norm_identity(rid):
            return "SELF_GRANTED"
        if by != OWNER and is_reserved_identity(by):
            return "IMITATES_THE_RESERVED_OWNER_IDENTITY"
        if perm in OWNER_ONLY and by != OWNER:
            return "OWNER_ONLY_PERMISSION_GRANTED_BY_%s" % by
        if by != OWNER and not self._grantor_is_approver(by, e.get("effective_from")):
            return "GRANTOR_WAS_NOT_AN_EFFECTIVE_CONTRACT_APPROVER"
        return None

    def _grantor_is_approver(self, rid: str, at: Optional[str]) -> bool:
        """Did `rid` hold an owner-granted STROKE_CONTRACT_APPROVE at `at`? Deliberately
        NON-recursive: it reads only owner-authorised grants and revocations, so validating a
        grant can never loop through another grant."""
        if self._identity_problem(rid, CONTRACT_APPROVE):
            return False
        when = _iso(at)
        if when is None:
            return False
        state = False
        for e in self.ledger.entries():
            if e.get("reviewer_id") != rid or e.get("permission") != CONTRACT_APPROVE:
                continue
            start = _iso(e.get("effective_from"))
            if start is None or start > when:
                continue
            if e.get("action") == "GRANT":
                if e.get("authorised_by") != OWNER or not (
                        e.get("authorisation_reference") or "").strip():
                    continue
                until = _iso(e.get("effective_until"))
                state = until is None or until > when
            elif e.get("action") == "REVOKE":
                state = False
        return state

    def unauthorised_grants(self) -> List[Dict[str, Any]]:
        return [{"entry_sha256": (e.get("entry_sha256") or "")[:16],
                 "permission": e.get("permission"), "why": self._grant_problem(e)}
                for e in self.ledger.entries()
                if e.get("action") == "GRANT" and self._grant_problem(e)]

    def _holds(self, rid: str, permission: str, when) -> bool:
        state = False
        for e in self.ledger.entries():
            if e.get("reviewer_id") != rid or e.get("permission") != permission:
                continue
            if e.get("action") == "GRANT" and self._grant_problem(e):
                continue
            start = _iso(e.get("effective_from"))
            if start is not None and start <= when:
                until = _iso(e.get("effective_until"))
                state = e.get("action") == "GRANT" and (until is None or until > when)
        return state

    def holders(self, permission: str, at: Optional[str] = None) -> List[str]:
        return sorted(rid for rid in self.registry() if self.effective(rid, permission, at)[0])

    # ------------------------------------------------------------------ write (people only)
    def _check_change(self, rid: str, permission: str, authorised_by: str, reference: str):
        self.assert_registry_sound()
        if permission not in PERMISSIONS:
            raise ValueError("unknown permission %r" % permission)
        if is_reserved_identity(rid):
            raise ValueError("%r is the reserved system identity; it holds no reviewer "
                             "permission and cannot be granted one" % rid)
        if not (reference or "").strip():
            raise ValueError("an authorisation_reference is required: where the authorisation "
                             "is written down")
        if not authorised_by or _norm_identity(authorised_by) == _norm_identity(rid):
            raise ValueError("no self-authorisation: authorised_by must be someone else")
        if authorised_by != OWNER and is_reserved_identity(authorised_by):
            raise ValueError("authorised_by %r imitates the reserved identity %s; the owner is "
                             "named exactly %s" % (authorised_by, OWNER, OWNER))
        if permission in OWNER_ONLY and authorised_by != OWNER:
            raise ValueError("%s is granted only by %s" % (permission, OWNER))
        if authorised_by != OWNER and not self.effective(authorised_by, CONTRACT_APPROVE)[0]:
            raise ValueError("authorised_by must be %s or an effective contract approver"
                             % OWNER)

    def grant(self, rid: str, permission: str, *, authorised_by: str, reference: str,
              reason: str = "", effective_from: Optional[str] = None,
              effective_until: Optional[str] = None) -> Dict[str, Any]:
        self._check_change(rid, permission, authorised_by, reference)
        prob = self._identity_problem(rid, permission)
        if prob:
            raise ValueError("cannot grant %s: %s" % (permission, prob))
        start = effective_from or now()
        if permission in APPROVALS and any(self._holds(rid, p, _iso(start)) for p in LABELLING):
            raise ValueError("separation of duties: %s holds a labelling permission" % rid)
        if permission in LABELLING and any(self._holds(rid, p, _iso(start)) for p in APPROVALS):
            raise ValueError("separation of duties: %s holds an approval permission" % rid)
        return self.ledger.append({"ledger_version": VERSION, "action": "GRANT",
                                   "reviewer_id": rid, "permission": permission,
                                   "authorised_by": authorised_by,
                                   "authorisation_reference": reference, "reason": reason,
                                   "effective_from": start, "effective_until": effective_until})

    def revoke(self, rid: str, permission: str, *, authorised_by: str, reference: str,
               reason: str = "", effective_from: Optional[str] = None) -> Dict[str, Any]:
        self.assert_registry_sound()
        if not (reference or "").strip() or not authorised_by:
            raise ValueError("a revocation needs authorised_by and a reference")
        if is_reserved_identity(rid):
            raise ValueError("%r is the reserved system identity; it holds nothing to revoke"
                             % rid)
        if authorised_by != OWNER and is_reserved_identity(authorised_by):
            raise ValueError("authorised_by %r imitates the reserved identity %s"
                             % (authorised_by, OWNER))
        if permission in OWNER_ONLY and authorised_by != OWNER:
            raise ValueError("%s is revoked only by %s" % (permission, OWNER))
        if authorised_by != OWNER and not self.effective(authorised_by, CONTRACT_APPROVE)[0]:
            raise ValueError("authorised_by must be %s or an effective contract approver"
                             % OWNER)
        return self.ledger.append({"ledger_version": VERSION, "action": "REVOKE",
                                   "reviewer_id": rid, "permission": permission,
                                   "authorised_by": authorised_by,
                                   "authorisation_reference": reference, "reason": reason,
                                   "effective_from": effective_from or now()})

    # ------------------------------------------------------------------ summary
    def status(self) -> Dict[str, Any]:
        ann1, ann2 = self.holders(PASS_1), self.holders(PASS_2)
        adj, app = self.holders(ADJUDICATE), self.holders(CONTRACT_APPROVE)
        req, rights = self.holders(REQUIREMENTS_APPROVE), self.holders(RIGHTS_REVIEW)
        annotators = sorted(set(ann1) | set(ann2))
        workflow_ok = (len(set(ann1) | set(ann2)) >= 2 and bool(ann1) and bool(ann2)
                       and any(a not in (set(ann1) | set(ann2)) for a in adj))
        blockers = []
        if not app:
            blockers.append("NO_APPROVING_AUTHORITY_WITH_CONTRACT_APPROVAL")
        if not req:
            blockers.append("NO_REQUIREMENTS_APPROVER")
        if not workflow_ok:
            blockers.append("NEEDS_TWO_ANNOTATORS_AND_A_SEPARATE_ADJUDICATOR")
        if not rights:
            blockers.append("NO_DATASET_RIGHTS_REVIEWER")
        problems = self.registry_problems()
        if problems:
            blockers.append("REVIEWER_REGISTRY_UNSOUND")
        bad_grants = self.unauthorised_grants()
        if bad_grants:
            blockers.append("LEDGER_HOLDS_UNAUTHORISED_GRANTS")
        reg = self.registry()
        return {"version": VERSION, "ledger_entries": len(self.ledger.entries()),
                "ledger_chain": "OK" if not self.ledger.verify() else "BROKEN",
                "registry": {"reviewers": len(reg),
                             "active": sum(1 for r in reg.values() if r.get("status") == "ACTIVE"),
                             "approving_authorities": sum(1 for r in reg.values()
                                                          if r.get("role") == APPROVER_ROLE)},
                "holders": {PASS_1: len(ann1), PASS_2: len(ann2), ADJUDICATE: len(adj),
                            CONTRACT_APPROVE: len(app), REQUIREMENTS_APPROVE: len(req),
                            RIGHTS_REVIEW: len(rights)},
                "annotation_workflow_staffed": workflow_ok,
                "registry_problems": problems,
                "unauthorised_ledger_grants": bad_grants,
                "status": "READY" if not blockers else "BLOCKED", "blockers": blockers}


class ApprovalLog(ChainedLog):
    """Approvals of one kind of subject (the contract, the data requirements, a dataset
    manifest), each bound to the subject's exact bytes and to the approver's effective
    permission. Nothing here approves anything by itself."""

    def __init__(self, path: str, permission: str, governance: Governance,
                 anchor_dir: Optional[str] = None):
        super().__init__(path, anchor_dir)
        self.permission = permission
        self.gov = governance

    def approve(self, *, subject_version: str, subject_sha256: str, approver: str,
                reference: str, statement: str = "") -> Dict[str, Any]:
        self.gov.assert_registry_sound()
        ok, why = self.gov.effective(approver, self.permission)
        if not ok:
            raise ValueError("approver lacks %s: %s" % (self.permission, why))
        if not (reference or "").strip():
            raise ValueError("an approval needs a reference to where it is written down")
        return self.append({"ledger_version": VERSION, "action": "APPROVE",
                            "permission": self.permission, "subject_version": subject_version,
                            "subject_sha256": subject_sha256, "approved_by": approver,
                            "approved_at": now(), "authorisation_reference": reference,
                            "statement": statement})

    def status(self, subject_version: str, subject_sha256: str) -> Dict[str, Any]:
        """APPROVED / NOT_APPROVED / STALE / INVALID, with reasons. Re-checks the approver's
        permission at approval time AND now (a revoked approver's approval no longer counts)."""
        if self.verify():
            return {"status": "INVALID", "reasons": ["APPROVAL_LOG_CHAIN_BROKEN"]}
        rows = [e for e in self.entries() if e.get("action") == "APPROVE"]
        if not rows:
            return {"status": "NOT_APPROVED", "reasons": ["NO_APPROVAL_RECORD"]}
        match = [e for e in rows if e.get("subject_sha256") == subject_sha256
                 and e.get("subject_version") == subject_version]
        if not match:
            return {"status": "STALE", "reasons": ["APPROVAL_IS_FOR_A_DIFFERENT_VERSION_OR_BYTES"],
                    "approved_sha256": rows[-1].get("subject_sha256")}
        e = match[-1]
        then_ok, then_why = self.gov.effective(e.get("approved_by"), self.permission,
                                               e.get("approved_at"))
        now_ok, now_why = self.gov.effective(e.get("approved_by"), self.permission)
        if not then_ok:
            return {"status": "INVALID", "reasons": ["APPROVER_NOT_AUTHORISED_AT_APPROVAL:"
                                                     + then_why]}
        if not now_ok:
            return {"status": "STALE", "reasons": ["APPROVER_NO_LONGER_AUTHORISED:" + now_why]}
        return {"status": "APPROVED", "reasons": [], "approved_by": e.get("approved_by"),
                "approved_at": e.get("approved_at"), "entry_sha256": e.get("entry_sha256")}
