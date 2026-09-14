"""
THRESHOLD AUTHORITY and EVALUATION POLICY LOCK.

A threshold decides whether a component passes. Choosing one after seeing the scores
describes the result instead of testing it, so this module makes that impossible in the
only way that works: a policy has no default values, must be approved by a NAMED authority
that is not this process, and is locked with digests of everything it depends on before any
evaluation may run.

WHY THERE ARE NO DEFAULT THRESHOLDS
    A default is a threshold somebody typed. If it is generous the component passes for no
    reason; if it is strict the component fails for no reason. Either way the number came
    from nowhere and cannot be defended. `PROPOSED` values may be recorded for discussion,
    but `approve()` refuses to promote them without a named human authority, and the
    evaluators refuse to score against anything unapproved.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

POLICY_VERSION = "evaluation_policy/1"

# ============================================================ required structure
POLICY_FIELDS: Tuple[str, ...] = (
    "policy_id", "owner", "authority", "approval_timestamp", "policy_version",
    "approval_digest")

# Every threshold the evaluators may consult, by domain. A domain missing a single one of
# these cannot be scored: a partial policy invites scoring only the criteria that pass.
REQUIRED_THRESHOLDS: Dict[str, Tuple[str, ...]] = {
    "contact": ("precision", "recall", "f1", "timing_tolerance_frames",
                "ambiguity_limit"),
    "rally": ("precision", "recall", "f1", "boundary_tolerance_frames"),
    "attribution": ("accuracy", "false_attribution_rate", "ambiguity_limit"),
    "shot": ("macro_f1", "per_class_recall", "ambiguity_handling"),
    "global": ("minimum_sample_size", "minimum_sessions", "clip_dominance_limit",
               "frozen_integrity", "generalization_requirement"),
}

# Thresholds where a HIGHER measured value is better. The rest are ceilings, and getting
# this backwards would silently invert a pass into a fail.
HIGHER_IS_BETTER = {
    "precision", "recall", "f1", "accuracy", "macro_f1", "per_class_recall",
    "minimum_sample_size", "minimum_sessions",
}
LOWER_IS_BETTER = {
    "false_attribution_rate", "ambiguity_limit", "timing_tolerance_frames",
    "boundary_tolerance_frames", "clip_dominance_limit",
}
NON_NUMERIC = {"ambiguity_handling", "frozen_integrity", "generalization_requirement"}

# An authority is a person or an approved document. It is never this process.
NAMED_HUMAN_AUTHORITY = "NAMED_HUMAN_AUTHORITY"
APPROVED_POLICY_DOCUMENT = "APPROVED_POLICY_DOCUMENT"
AUTHORITY_KINDS = (NAMED_HUMAN_AUTHORITY, APPROVED_POLICY_DOCUMENT)

# Words that mark a value as not yet a criterion. Present so that a discussion number can
# be written down without becoming a pass mark by being left in place.
PROVISIONAL_MARKERS = ("PROPOSED", "CANDIDATE", "OBSERVED", "SUGGESTED", "DRAFT",
                       "TENTATIVE", "PLACEHOLDER", "TBD")

# Identities this process must never claim.
FORBIDDEN_AUTHORITIES = ("claude", "assistant", "ai", "model", "gpt", "llm", "system",
                         "automated", "self", "pipeline", "qwen")


class PolicyError(ValueError):
    """Refusal to treat something as an approved criterion when it is not one."""


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


# ============================================================ construction
def blank_policy(policy_id: str, owner: Optional[str] = None) -> Dict[str, Any]:
    """
    A policy with every required threshold present and NULL.

    Null rather than absent, and null rather than a plausible default: an absent key looks
    like an oversight, a default looks like a decision, and null is unmistakably an
    unanswered question. This is the artefact an authority fills in.
    """
    return {
        "policy_id": policy_id,
        "policy_version": POLICY_VERSION,
        "owner": owner,
        "authority": None,
        "authority_kind": None,
        "approval_timestamp": None,
        "approval_digest": None,
        "approved": False,
        "thresholds": {d: {k: None for k in ks}
                       for d, ks in REQUIRED_THRESHOLDS.items()},
        "derivation_rule":
            "no value here may be derived from a model result. A threshold chosen after "
            "seeing the scores is a description of the outcome, not a test of it.",
        "unfilled":
            "every threshold is null and must be supplied by the approving authority. "
            "There are deliberately no defaults, because a default is a pass mark nobody "
            "chose.",
    }


def missing_thresholds(policy: Dict[str, Any]) -> List[str]:
    """Every threshold still unanswered or still marked provisional."""
    out: List[str] = []
    th = policy.get("thresholds") or {}
    for domain, keys in REQUIRED_THRESHOLDS.items():
        block = th.get(domain) or {}
        for k in keys:
            v = block.get(k)
            if v is None:
                out.append(f"{domain}.{k}")
            elif isinstance(v, str) and any(m in v.upper() for m in PROVISIONAL_MARKERS):
                out.append(f"{domain}.{k} (provisional: {v})")
    return out


def check_authority(authority: Optional[str], kind: Optional[str]) -> List[str]:
    """An authority must exist, be of a known kind, and not be this process."""
    problems: List[str] = []
    if not authority or not str(authority).strip():
        problems.append("no authority named")
        return problems
    if kind not in AUTHORITY_KINDS:
        problems.append(f"authority_kind must be one of {AUTHORITY_KINDS}, got {kind!r}")
    low = str(authority).strip().lower()
    for bad in FORBIDDEN_AUTHORITIES:
        if bad in low:
            problems.append(
                f"authority {authority!r} names this process ({bad!r}). The system cannot "
                f"approve the criteria it is judged against; that is not an approval, it "
                f"is a restatement of the result.")
            break
    return problems


def approve(policy: Dict[str, Any], authority: str, authority_kind: str,
            owner: str, approval_timestamp: Optional[str] = None) -> Dict[str, Any]:
    """
    Promote a filled policy to APPROVED, or refuse with every reason at once.

    Refusal returns a policy with `approved: False` and the reasons attached rather than
    raising, because an unapproved policy is the normal state of a project that has not
    yet had the conversation, and the caller needs to report the blocker.
    """
    problems = check_authority(authority, authority_kind)
    missing = missing_thresholds(policy)
    if missing:
        problems.append(f"{len(missing)} threshold(s) unfilled or provisional: "
                        f"{missing[:6]}{'...' if len(missing) > 6 else ''}")
    if not owner or not str(owner).strip():
        problems.append("no owner named")

    out = dict(policy)
    if problems:
        out.update({"approved": False, "authority": None, "authority_kind": None,
                    "approval_timestamp": None, "approval_digest": None,
                    "approval_refused": problems})
        return out
    ts = approval_timestamp or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    body = {"policy_id": policy["policy_id"], "thresholds": policy["thresholds"],
            "authority": authority, "owner": owner, "approval_timestamp": ts}
    out.update({"approved": True, "authority": authority,
                "authority_kind": authority_kind, "owner": owner,
                "approval_timestamp": ts, "approval_digest": digest(body, 32)})
    out.pop("approval_refused", None)
    out.pop("unfilled", None)
    return out


def load_policy(path: Optional[str]) -> Dict[str, Any]:
    """Read a policy from disk. A missing file is an unapproved policy, never a default."""
    if not path:
        return {"approved": False, "state": "ABSENT",
                "reason": "no policy path was supplied"}
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        return {"approved": False, "state": "UNREADABLE", "reason": str(exc)[:200]}
    problems = [f"missing {f}" for f in POLICY_FIELDS if not doc.get(f)]
    problems += check_authority(doc.get("authority"), doc.get("authority_kind"))
    problems += [f"unfilled {m}" for m in missing_thresholds(doc)]
    if doc.get("approved") and problems:
        problems.append("document claims approved:true while failing the checks above")
    doc = dict(doc)
    doc["approved"] = bool(doc.get("approved")) and not problems
    doc["state"] = "APPROVED" if doc["approved"] else "NOT_APPROVED"
    doc["problems"] = problems
    return doc


# ============================================================ evaluating against it
def compare(domain: str, name: str, measured: Optional[float],
            policy: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compare one measurement against one approved threshold.

    NOT_MEASURED stays NOT_MEASURED. It is never a failure: a criterion nobody could
    evaluate has not been failed, and turning it into one would let a missing measurement
    masquerade as a tested-and-rejected component.
    """
    if not policy.get("approved"):
        return {"domain": domain, "criterion": name, "verdict": "REFUSED_NO_POLICY",
                "reason": "no approved policy; nothing to compare against"}
    threshold = ((policy.get("thresholds") or {}).get(domain) or {}).get(name)
    if threshold is None:
        return {"domain": domain, "criterion": name, "verdict": "REFUSED_NO_THRESHOLD"}
    if measured is None:
        return {"domain": domain, "criterion": name, "threshold": threshold,
                "measured": None, "verdict": "NOT_MEASURED",
                "note": "not a failure: no measurement was possible"}
    if name in NON_NUMERIC:
        return {"domain": domain, "criterion": name, "threshold": threshold,
                "measured": measured,
                "verdict": "PASS" if measured == threshold else "FAIL"}
    if name in HIGHER_IS_BETTER:
        ok = float(measured) >= float(threshold)
    elif name in LOWER_IS_BETTER:
        ok = float(measured) <= float(threshold)
    else:
        return {"domain": domain, "criterion": name, "verdict": "REFUSED_UNKNOWN_DIRECTION",
                "reason": f"{name} is in neither HIGHER_IS_BETTER nor LOWER_IS_BETTER, so "
                          f"there is no defined sense in which it passes"}
    return {"domain": domain, "criterion": name, "threshold": threshold,
            "measured": measured, "direction": ("higher_is_better" if name in
                                                HIGHER_IS_BETTER else "lower_is_better"),
            "verdict": "PASS" if ok else "FAIL"}


# ============================================================ the lock
LOCK_FIELDS: Tuple[str, ...] = (
    "dataset_digest", "session_digest", "split_digest", "annotation_digest",
    "adjudication_digest", "protocol_digest", "model_digest", "checkpoint_digests",
    "config_digest", "threshold_digest", "code_version", "environment_version")


def build_lock(**fields: Any) -> Dict[str, Any]:
    """
    Freeze everything the evaluation depends on. A missing field leaves the lock INCOMPLETE.

    Incomplete rather than raising, because the lock is assembled from many stages and the
    useful output is the list of what is still missing.
    """
    present = {k: fields.get(k) for k in LOCK_FIELDS}
    missing = [k for k, v in present.items() if v in (None, "", [], {})]
    lock = {
        "lock_version": "evaluation_policy_lock/1",
        "fields": present,
        "missing_fields": missing,
        "complete": not missing,
        "locked": not missing,
        "authority_approved": bool(fields.get("authority_approved")),
        "locked_at": None,
    }
    if lock["locked"]:
        lock["locked_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    lock["lock_digest"] = digest({"f": present, "a": lock["authority_approved"]}, 32)
    lock["invalidation_rule"] = (
        "any change to any field above invalidates this lock. Re-locking after a change "
        "is legitimate; evaluating against a stale lock is not, because the thing "
        "evaluated would no longer be the thing that was locked.")
    return lock


def verify_lock(lock: Dict[str, Any], observed: Dict[str, Any]) -> Dict[str, Any]:
    """Re-observe every locked field and report each difference by name."""
    if not lock.get("locked"):
        return {"valid": False, "reason": "lock was never complete",
                "missing_fields": lock.get("missing_fields", [])}
    drift = []
    for k, v in (lock.get("fields") or {}).items():
        now = observed.get(k)
        if now is not None and json.dumps(now, sort_keys=True, default=str) != \
                json.dumps(v, sort_keys=True, default=str):
            drift.append({"field": k, "locked": v, "observed": now})
    unobserved = [k for k in (lock.get("fields") or {}) if k not in observed]
    return {"valid": not drift, "drift": drift, "unobserved_fields": unobserved,
            "lock_digest": lock.get("lock_digest"),
            "note": "an unobserved field is not a match; it is an unchecked one"}
