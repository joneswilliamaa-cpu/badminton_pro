"""
The persistence layer for real human governance decisions.

WHY THIS EXISTS
    Every governance function in this repository appends to a list the caller supplies,
    and until now nothing wrote that list anywhere. `register_reviewer` returned a record
    that vanished when the process exited; so did `record_decision`, `approve_definition`
    and every annotation. **A real badminton reviewer sitting at the keyboard could not
    have persisted a single decision.** That is the gap this module closes.

WHAT IT DOES NOT DO
    It creates no content. Every field a decision needs is supplied by its caller, and a
    caller with nothing to say gets a refusal rather than a default. This module is
    plumbing: it decides where a record goes and that earlier records survive, never what
    the record says.

APPEND-ONLY, AND CHECKED RATHER THAN PROMISED
    A write may only extend a history. `verify_append_only` compares the incoming store
    against the one on disk and refuses any write that shortens it, reorders it, or
    changes an existing entry — so a correction has to arrive as a new record, which is
    what makes a reversal auditable.

THE GATES APPLY ON WRITE, NOT ONLY IN MEMORY
    Registration still refuses a forbidden authority and a blank qualification basis;
    a decision still requires an eligible role. Persisting is not a way around any of
    them, and the write path calls the same functions the in-memory path does.
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import shutil
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit_app.services import domain_review_service as DRV        # noqa: E402

SERVICE_VERSION = "governance_store/1"

REVIEW_PATH = DRV.REVIEW_PATH
APPROVAL_PATH = DRV.APPROVAL_PATH
CORPUS_PATH = os.path.join(ROOT, "SHOT_GROUND_TRUTH_CORPUS.json")

# The keys inside TAXONOMY_DOMAIN_REVIEW.json that this module appends to.
REVIEWERS_KEY = "reviewers"
DECISIONS_KEY = "decision_history"
APPROVALS_KEY = "definition_approvals"
ANNOTATIONS_KEY = "events"

APPEND_ONLY_KEYS = (REVIEWERS_KEY, DECISIONS_KEY, APPROVALS_KEY)


class GovernanceWriteRefused(RuntimeError):
    """Raised when a write would lose or alter an existing record."""


def _read(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):                            # pragma: no cover
        return {}


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def entry_digest(entry: Dict[str, Any]) -> str:
    """A digest over one record, so an edit to it is visible."""
    return hashlib.sha256(json.dumps(entry, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")
                          ).hexdigest()[:16]


def history_digest(entries: Sequence[dict]) -> str:
    """A digest over a whole history, chained so order is part of the identity."""
    running = ""
    for entry in entries:
        running = hashlib.sha256(
            (running + entry_digest(entry)).encode("utf-8")).hexdigest()
    return running[:16] if entries else ""


def verify_append_only(existing: Sequence[dict],
                       incoming: Sequence[dict]) -> Dict[str, Any]:
    """
    Whether `incoming` only extends `existing`.

    Checked per entry rather than by length: a write that replaced one record and added
    another would keep the count growing while losing the original.
    """
    problems: List[str] = []
    if len(incoming) < len(existing):
        problems.append(
            f"the write would shorten the history from {len(existing)} to "
            f"{len(incoming)} records")
    for index, entry in enumerate(existing):
        if index >= len(incoming):
            break
        if entry_digest(entry) != entry_digest(incoming[index]):
            problems.append(
                f"record {index} changed; a correction must be a NEW record so the "
                f"original stays auditable")
    return {
        "service_version": SERVICE_VERSION,
        "append_only": not problems,
        "existing_records": len(existing),
        "incoming_records": len(incoming),
        "added": max(0, len(incoming) - len(existing)),
        "problems": problems,
    }


def _write(path: str, payload: Dict[str, Any], backup: bool = True) -> Dict[str, Any]:
    """
    Write a governance document, keeping the previous file beside it.

    The backup is not a version-control substitute; it is the last resort if a write
    turns out to have been wrong, and it costs one file.
    """
    if backup and os.path.exists(path):
        shutil.copy2(path, path + ".previous")
    with io.open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=1))
    return {"path": path, "bytes": os.path.getsize(path),
            "backup": path + ".previous" if backup else None}


# ==================================================================== reviewers
def persist_reviewer(reviewer_id: str,
                     name_or_handle: str,
                     role: str,
                     qualification_basis: str,
                     path: Optional[str] = None) -> Dict[str, Any]:
    """
    Register a reviewer AND write them to the registry.

    Delegates the decision to `domain_review_service.register_reviewer`, which owns the
    role rules, the duplicate check and the refusal of this process's own identity. This
    function adds only the part that was missing: the record survives the process.

    Nothing here supplies a default. A caller without a real name and a real
    qualification basis gets a refusal, because a reviewer this module invented would be
    exactly the thing every phase so far has refused to create.
    """
    path = path or REVIEW_PATH
    document = _read(path)
    existing = list(document.get(REVIEWERS_KEY) or [])
    working = list(existing)

    record = DRV.register_reviewer(reviewer_id, name_or_handle, role,
                                   qualification_basis, store=working)
    check = verify_append_only(existing, working)
    if not check["append_only"]:                             # pragma: no cover
        raise GovernanceWriteRefused("; ".join(check["problems"]))

    document[REVIEWERS_KEY] = working
    document["reviewers_updated_at"] = _now()
    document["reviewers_digest"] = history_digest(working)
    written = _write(path, document)
    return {"service_version": SERVICE_VERSION, "record": record,
            "append_only": check, "written": written,
            "registered_reviewers": len(working)}


# ==================================================================== decisions
def persist_decision(question_id: str,
                     status: str,
                     decision: str,
                     rationale: str,
                     reviewer_id: str,
                     path: Optional[str] = None) -> Dict[str, Any]:
    """
    Resolve one domain question AND write the decision to the history.

    The reviewer is looked up in the registry rather than passed in whole: a decision
    that carried its own idea of who made it could name somebody the registry does not.
    """
    path = path or REVIEW_PATH
    document = _read(path)
    roster = list(document.get(REVIEWERS_KEY) or [])
    reviewer = next((r for r in roster if r.get("reviewer_id") == reviewer_id), None)
    if not reviewer:
        raise GovernanceWriteRefused(
            f"{reviewer_id!r} is not in the registry; register before deciding")

    existing = list(document.get(DECISIONS_KEY) or [])
    working = list(existing)
    record = DRV.record_decision(question_id, status, decision, rationale, reviewer,
                                 history=working)
    check = verify_append_only(existing, working)
    if not check["append_only"]:                             # pragma: no cover
        raise GovernanceWriteRefused("; ".join(check["problems"]))

    document[DECISIONS_KEY] = working
    document["decisions_updated_at"] = _now()
    document["decisions_digest"] = history_digest(working)
    written = _write(path, document)
    return {"service_version": SERVICE_VERSION, "record": record,
            "append_only": check, "written": written,
            "recorded_decisions": len(working)}


# ==================================================================== approvals
def persist_approval(label: str,
                     mode: str,
                     reviewer_id: str,
                     rationale: str,
                     wording: Optional[str] = None,
                     path: Optional[str] = None) -> Dict[str, Any]:
    """
    Approve one stroke definition AND write the approval.

    `ADOPT_REPOSITORY_WORDING` copies the protocol's string as the recorded outcome of
    THIS call, with a reviewer and a timestamp on it. That is the whole distinction
    between provenance and approval, and it is why nothing copies the wording without
    one.
    """
    path = path or REVIEW_PATH
    document = _read(path)
    roster = list(document.get(REVIEWERS_KEY) or [])
    reviewer = next((r for r in roster if r.get("reviewer_id") == reviewer_id), None)
    if not reviewer:
        raise GovernanceWriteRefused(
            f"{reviewer_id!r} is not in the registry; register before approving")

    existing = list(document.get(APPROVALS_KEY) or [])
    working = list(existing)
    record = DRV.approve_definition(label, mode, reviewer, rationale, wording=wording,
                                    approvals=working)
    check = verify_append_only(existing, working)
    if not check["append_only"]:                             # pragma: no cover
        raise GovernanceWriteRefused("; ".join(check["problems"]))

    document[APPROVALS_KEY] = working
    document["approvals_updated_at"] = _now()
    document["approvals_digest"] = history_digest(working)
    written = _write(path, document)
    return {"service_version": SERVICE_VERSION, "record": record,
            "append_only": check, "written": written,
            "recorded_approvals": len(working)}


# ==================================================================== annotations
def persist_annotation(candidate: Dict[str, Any],
                       label: str,
                       reviewer_id: str,
                       rationale: str,
                       unclear_reason: Optional[str] = None,
                       analyses: Optional[Dict[str, Sequence[dict]]] = None,
                       corpus_path: Optional[str] = None,
                       review_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Record one human annotation AND write it to THE ground-truth corpus.

    `SHOT_GROUND_TRUTH_CORPUS.json` is the one corpus; this appends to its `events`
    list. The reviewer gate is the annotation service's, so a role that may not make a
    domain judgement is refused here exactly as it is in memory.
    """
    from streamlit_app.services import project_annotation_service as PA

    corpus_path = corpus_path or CORPUS_PATH
    roster = list(_read(review_path or REVIEW_PATH).get(REVIEWERS_KEY) or [])
    corpus = _read(corpus_path)
    existing = list(corpus.get(ANNOTATIONS_KEY) or [])
    working = list(existing)

    record = PA.record_annotation(candidate, label, reviewer_id, rationale,
                                  unclear_reason=unclear_reason, history=working,
                                  roster=roster, analyses=analyses)
    check = verify_append_only(existing, working)
    if not check["append_only"]:                             # pragma: no cover
        raise GovernanceWriteRefused("; ".join(check["problems"]))

    corpus[ANNOTATIONS_KEY] = working
    corpus["annotated_events"] = len({r.get("event_id") for r in working})
    corpus["reviewers"] = sorted({r.get("reviewer_id") for r in working
                                  if r.get("reviewer_id")})
    corpus["state"] = "EMPTY" if not working else "ANNOTATED"
    corpus["annotations_updated_at"] = _now()
    corpus["annotations_digest"] = history_digest(working)
    if working:
        corpus.pop("why_empty", None)
    written = _write(corpus_path, corpus)
    return {"service_version": SERVICE_VERSION, "record": record,
            "append_only": check, "written": written,
            "recorded_annotations": len(working)}


# ==================================================================== inter-rater policy
POLICY_PATH = os.path.join(ROOT, "PROJECT_INTER_RATER_POLICY.json")
POLICY_KEY = "policy_history"


def persist_inter_rater_policy(reviewer_id: str,
                               rationale: str,
                               fields: Dict[str, Any],
                               review_path: Optional[str] = None,
                               policy_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Approve an inter-rater policy AND write it.

    Before this existed there was no way for any authority to approve one: the reader
    returned NOT_APPROVED as a constant, so the gate it guards could never open. The
    policy's CONTENT is entirely the approver's — every required field must be supplied,
    and a missing one is a refusal rather than a default.

    `minimum_agreement` is required like the rest, and it may legitimately say that no
    minimum is set. What it may not be is absent, because an unstated threshold and a
    deliberate absence of one read the same downstream.
    """
    from streamlit_app.services import project_annotation_service as PA

    policy_path = policy_path or POLICY_PATH
    roster = list(_read(review_path or REVIEW_PATH).get(REVIEWERS_KEY) or [])
    reviewer = next((r for r in roster if r.get("reviewer_id") == reviewer_id), None)
    if not reviewer:
        raise GovernanceWriteRefused(
            f"{reviewer_id!r} is not in the registry; register before approving a policy")
    if reviewer.get("reviewer_role") not in DRV.DOMAIN_DECISION_ROLES:
        raise GovernanceWriteRefused(
            f"role {reviewer.get('reviewer_role')!r} may not approve an inter-rater "
            f"policy")
    if not rationale or not str(rationale).strip():
        raise GovernanceWriteRefused("a policy approval requires its rationale")
    missing = [name for name, needs in PA.INTER_RATER_POLICY_FIELDS
               if not str(fields.get(name) or "").strip()]
    if missing:
        raise GovernanceWriteRefused(
            "the policy is incomplete; every field is a decision the authority makes: "
            + ", ".join(missing))

    document = _read(policy_path)
    existing = list(document.get(POLICY_KEY) or [])
    record = dict(fields)
    record.update({
        "policy_version": f"inter_rater_policy/{len(existing) + 1}",
        "approved": True,
        "approver_id": reviewer_id,
        "approver_role": reviewer.get("reviewer_role"),
        "approved_at": _now(),
        "rationale": rationale,
        "supersedes": (existing[-1].get("policy_version") if existing else None),
    })
    working = existing + [record]
    check = verify_append_only(existing, working)
    if not check["append_only"]:                             # pragma: no cover
        raise GovernanceWriteRefused("; ".join(check["problems"]))

    document[POLICY_KEY] = working
    document["inter_rater_policy"] = record
    document["policy_digest"] = history_digest(working)
    document["updated_at"] = _now()
    written = _write(policy_path, document)
    return {"service_version": SERVICE_VERSION, "record": record,
            "append_only": check, "written": written,
            "recorded_policies": len(working)}


# ==================================================================== status
def store_status(review_path: Optional[str] = None,
                 corpus_path: Optional[str] = None) -> Dict[str, Any]:
    """What the persistent stores currently hold, and whether anything is in them."""
    review = _read(review_path or REVIEW_PATH)
    corpus = _read(corpus_path or CORPUS_PATH)
    reviewers = list(review.get(REVIEWERS_KEY) or [])
    decisions = list(review.get(DECISIONS_KEY) or [])
    approvals = list(review.get(APPROVALS_KEY) or [])
    annotations = list(corpus.get(ANNOTATIONS_KEY) or [])
    policies = list(_read(POLICY_PATH).get(POLICY_KEY) or [])
    return {
        "inter_rater_policies": len(policies),
        "service_version": SERVICE_VERSION,
        "write_path_exists": True,
        "reviewers": len(reviewers),
        "eligible_reviewers": len(DRV.domain_reviewers(reviewers)),
        "decisions": len(decisions),
        "approvals": len(approvals),
        "annotations": len(annotations),
        "reviewers_digest": history_digest(reviewers),
        "decisions_digest": history_digest(decisions),
        "approvals_digest": history_digest(approvals),
        "annotations_digest": history_digest(annotations),
        "empty": not (reviewers or decisions or approvals or annotations or policies),
        "what_is_missing":
            "a real badminton domain reviewer. The write path exists and is tested; "
            "what it has never been given is a human decision to record.",
    }
