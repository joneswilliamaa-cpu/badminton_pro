"""
EVIDENCE VALIDATION FRAMEWORK.

Every analytical result in this system carries a status describing what is known about it.
This module is the single place where those statuses are defined, constructed and checked,
so that no component can invent a state or promote its own output.

THE RULE THAT MATTERS
    `VALIDATED` cannot be constructed from a measurement. It requires a comparison against
    INDEPENDENT GROUND TRUTH: a human label produced under a protocol, by a registered
    reviewer, adjudicated where reviewers disagreed, and evaluated against a locked policy.
    `validate()` therefore refuses to mint a VALIDATED record unless it is handed a
    ground-truth reference and a policy lock, and the reference is not derived from any
    model output.

WHY THIS IS A SEPARATE MODULE
    Enabling a component is a runtime act. Validating its output is an evidential one. When
    the two live in the same place they get confused, and the confusion always runs one way:
    towards calling things validated because they are running.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

FRAMEWORK_VERSION = "evidence_validation/1"

# ============================================================ the states
MEASURED = "MEASURED"
VALIDATED = "VALIDATED"
NOT_VALIDATED = "NOT_VALIDATED"
NOT_MEASURED = "NOT_MEASURED"
AMBIGUOUS = "AMBIGUOUS"
UNAVAILABLE = "UNAVAILABLE"
REJECTED = "REJECTED"

STATES: Tuple[str, ...] = (MEASURED, VALIDATED, NOT_VALIDATED, NOT_MEASURED,
                           AMBIGUOUS, UNAVAILABLE, REJECTED)

# Only these may carry a number. The others describe the ABSENCE of a usable measurement,
# and a number beside them is read as the measurement itself - most dangerously when the
# number is 0, which is a plausible count and therefore invisible.
VALUE_BEARING: Tuple[str, ...] = (MEASURED, VALIDATED)

# A status may be weakened as it flows downstream, never strengthened. Aggregation cannot
# create evidence its inputs lacked.
_ORDER = {VALIDATED: 4, MEASURED: 3, NOT_VALIDATED: 2, AMBIGUOUS: 1,
          UNAVAILABLE: 1, REJECTED: 1, NOT_MEASURED: 0}

REQUIRED_FIELDS: Tuple[str, ...] = (
    "evidence_status", "evidence_id", "source_component", "source_clip",
    "source_event", "provenance", "computation_version")


class EvidenceError(ValueError):
    """Refusal to construct or promote a record that the evidence does not support."""


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


# ============================================================ construction
def evidence_id(component: str, clip: str, event: Optional[str], metric: str,
                computation_version: str) -> str:
    """
    Deterministic identity for one metric of one event of one clip.

    Deterministic because an evaluation that cannot be re-run to the same ids cannot be
    audited, and because the LLM cites these ids: a citation that changes between runs
    points at nothing.
    """
    return "ev_" + digest({"c": component, "clip": clip, "event": event,
                           "m": metric, "v": computation_version}, 16)


def record(metric_name: str, value: Any, unit: Optional[str], status: str,
           source_component: str, source_clip: str,
           source_event: Optional[str] = None,
           computation_version: str = FRAMEWORK_VERSION,
           provenance: Optional[Dict[str, Any]] = None,
           validation: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Build one evidence record, refusing every combination the vocabulary forbids.

    `VALIDATED` cannot be passed in here. It is not a thing a producer may claim about its
    own output; it is conferred by `validate()` after an independent comparison.
    """
    if status not in STATES:
        raise EvidenceError(f"unknown evidence_status {status!r}; permitted: {STATES}")
    if status == VALIDATED and not validation:
        raise EvidenceError(
            "VALIDATED cannot be constructed directly. It is conferred by validate() "
            "against independent ground truth and a locked policy, because a component "
            "asserting its own correctness is not evidence of anything.")
    if status not in VALUE_BEARING and value is not None:
        raise EvidenceError(
            f"{status} carries no value, got {value!r} for {metric_name!r}. Zero is not "
            f"unavailable and null is not zero: a 0 beside UNAVAILABLE reads as a count "
            f"of nothing observed rather than an absence of observation.")
    if status in (MEASURED, VALIDATED) and value is None:
        raise EvidenceError(
            f"{status} must carry a value; {metric_name!r} got null. A measurement that "
            f"produced nothing is NOT_MEASURED or UNAVAILABLE, not a null measurement.")
    if not source_component or not source_clip:
        raise EvidenceError("source_component and source_clip are required on every record")
    rec = {
        "metric_name": metric_name,
        "value": value,
        "unit": unit,
        "evidence_status": status,
        "evidence_id": evidence_id(source_component, source_clip, source_event,
                                   metric_name, computation_version),
        "source_component": source_component,
        "source_clip": source_clip,
        "source_event": source_event,
        "computation_version": computation_version,
        "provenance": dict(provenance or {}),
    }
    rec["provenance"].setdefault("framework", FRAMEWORK_VERSION)
    rec["provenance"].setdefault("validated", status == VALIDATED)
    if validation:
        rec["validation"] = dict(validation)
    return rec


def check(rec: Dict[str, Any]) -> List[str]:
    """Every way one record can be malformed. Returns problems; empty means well-formed."""
    bad: List[str] = []
    for f in REQUIRED_FIELDS:
        if f not in rec:
            bad.append(f"missing field {f}")
    st = rec.get("evidence_status")
    if st not in STATES:
        bad.append(f"unknown status {st!r}")
        return bad
    if st not in VALUE_BEARING and rec.get("value") is not None:
        bad.append(f"{st} carries a value {rec.get('value')!r}")
    if st in (MEASURED, VALIDATED) and rec.get("value") is None:
        bad.append(f"{st} carries no value")
    if st == VALIDATED and not rec.get("validation"):
        bad.append("VALIDATED without a validation reference")
    if st != VALIDATED and (rec.get("provenance") or {}).get("validated"):
        bad.append(f"provenance.validated is true on a {st} record")
    expect = evidence_id(rec.get("source_component", ""), rec.get("source_clip", ""),
                         rec.get("source_event"), rec.get("metric_name", ""),
                         rec.get("computation_version", ""))
    if rec.get("evidence_id") != expect:
        bad.append("evidence_id does not match its own fields")
    return bad


# ============================================================ the four inequalities
def assert_distinctions(rec: Dict[str, Any]) -> None:
    """
    The four collapses this framework exists to prevent, checked explicitly.

        NOT_MEASURED != 0      UNAVAILABLE != 0
        AMBIGUOUS != VALIDATED  MEASURED != VALIDATED

    They are separate assertions rather than one because each fails differently: the first
    two put a number where there is no observation, the third resolves a genuine
    uncertainty by fiat, and the fourth is the one everybody makes - treating "we computed
    it" as "we checked it".
    """
    st, val = rec.get("evidence_status"), rec.get("value")
    if st == NOT_MEASURED and val is not None:
        raise EvidenceError(f"NOT_MEASURED with value {val!r}: no measurement was taken, "
                            f"so there is no number to report - least of all 0")
    if st == UNAVAILABLE and val is not None:
        raise EvidenceError(f"UNAVAILABLE with value {val!r}: the evidence needed is "
                            f"absent; 0 would assert an observation of none")
    if st == AMBIGUOUS and (rec.get("provenance") or {}).get("validated"):
        raise EvidenceError("AMBIGUOUS marked validated: ambiguity is an unresolved "
                            "question, not a confirmed answer")
    if st == MEASURED and (rec.get("provenance") or {}).get("validated"):
        raise EvidenceError("MEASURED marked validated: measuring a quantity is not "
                            "checking it against an independent label")


def propagate(upstream: Sequence[str], downstream_status: str) -> str:
    """
    The status a downstream metric may carry given its inputs.

    It is the WEAKEST of its inputs, never stronger than what the component itself claims.
    A validated conclusion requires every dependency validated: one NOT_VALIDATED input is
    enough to make the conclusion not validated, because the conclusion is only as checked
    as its least-checked part.
    """
    if downstream_status not in STATES:
        raise EvidenceError(f"unknown status {downstream_status!r}")
    for s in upstream:
        if s not in STATES:
            raise EvidenceError(f"unknown upstream status {s!r}")
    floor = min([_ORDER[s] for s in upstream], default=_ORDER[downstream_status])
    if _ORDER[downstream_status] <= floor:
        return downstream_status
    weakest = min(upstream, key=lambda s: _ORDER[s])
    return weakest


def assert_no_upgrade(before: str, after: str, where: str = "") -> None:
    if before not in STATES or after not in STATES:
        raise EvidenceError(f"unknown status in {before!r} -> {after!r}")
    if _ORDER[after] > _ORDER[before]:
        raise EvidenceError(
            f"status upgrade {before} -> {after}{' at ' + where if where else ''}. A "
            f"consumer may weaken a status, never strengthen it.")


# ============================================================ validation itself
MODEL_DERIVED_MARKERS = (
    "prediction", "predicted", "analytics_evidence", "model_output", "inference",
    "detector", "llm", "qwen", "pipeline_output", "candidate_export")


def _looks_model_derived(ref: Dict[str, Any]) -> List[str]:
    """
    Refuse a ground-truth reference that names a model artefact.

    This is a coarse check and deliberately so: the expensive failure is silent, and a
    reference whose source is literally called `analytics_evidence.json` is the exact
    circularity that makes an evaluation meaningless.
    """
    blob = json.dumps(ref, default=str).lower()
    return sorted({m for m in MODEL_DERIVED_MARKERS if m in blob})


def validate(rec: Dict[str, Any], ground_truth_ref: Dict[str, Any],
             policy_lock: Dict[str, Any], passed: bool,
             measured: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Confer VALIDATED, or refuse and say why. The ONLY route to VALIDATED in this system.

    Requires, all of them:
      - a ground-truth reference naming human reviewers, a protocol and an adjudication
      - that reference not being derived from any model output
      - a policy lock that is actually locked
      - the measured result meeting the locked criteria (`passed`)

    A failure returns NOT_VALIDATED with the reason attached. It never returns the input
    unchanged, because a silent no-op here would leave a caller believing validation ran.
    """
    problems: List[str] = []
    if rec.get("evidence_status") not in (MEASURED, NOT_VALIDATED):
        problems.append(f"cannot validate a {rec.get('evidence_status')} record")
    for f in ("reviewers", "protocol_version", "adjudication", "corpus_digest"):
        if not ground_truth_ref.get(f):
            problems.append(f"ground truth reference missing {f}")
    revs = ground_truth_ref.get("reviewers") or []
    if len(set(revs)) < 2:
        problems.append(f"ground truth needs >=2 independent reviewers, got {len(set(revs))}")
    derived = _looks_model_derived(ground_truth_ref)
    if derived:
        problems.append(f"ground truth reference names model artefacts {derived}: a label "
                        f"derived from a prediction cannot test that prediction")
    if not policy_lock.get("locked"):
        problems.append("evaluation policy is not locked")
    if not policy_lock.get("authority_approved"):
        problems.append("evaluation policy has no approving authority")
    if not passed:
        problems.append("measured result did not meet the locked criteria")

    out = dict(rec)
    if problems:
        out["evidence_status"] = NOT_VALIDATED
        out["provenance"] = {**(rec.get("provenance") or {}), "validated": False}
        out["validation_refused"] = problems
        if out.get("value") is not None and out["evidence_status"] not in VALUE_BEARING:
            out["value"] = None
        return out
    out["evidence_status"] = VALIDATED
    out["provenance"] = {**(rec.get("provenance") or {}), "validated": True}
    out["validation"] = {
        "ground_truth_digest": digest(ground_truth_ref),
        "policy_lock_digest": policy_lock.get("lock_digest"),
        "reviewers": sorted(set(revs)),
        "protocol_version": ground_truth_ref.get("protocol_version"),
        "adjudication": ground_truth_ref.get("adjudication"),
        "measured": measured,
        "conferred_by": "independent_ground_truth_comparison",
    }
    return out


def contract(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Group records by state. The sections are never merged into one dictionary."""
    buckets: Dict[str, List[Dict[str, Any]]] = {s: [] for s in STATES}
    malformed: List[Dict[str, Any]] = []
    for r in records:
        bad = check(r)
        if bad:
            malformed.append({"metric_name": r.get("metric_name"), "problems": bad})
            continue
        buckets[r["evidence_status"]].append(r)
    return {
        "framework_version": FRAMEWORK_VERSION,
        "by_status": buckets,
        "counts": {s: len(v) for s, v in buckets.items()},
        "malformed": malformed,
        "validated_count": len(buckets[VALIDATED]),
        "sections_never_flattened":
            "a MEASURED value and a NOT_VALIDATED one are not interchangeable and must not "
            "be presented in a single list of statistics",
    }
