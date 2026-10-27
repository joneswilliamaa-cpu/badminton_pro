"""
Acceptance criteria for a nine-class stroke model (`stroke_acceptance_criteria/2`): strict
validation, the owner's decisions, and their recording. It approves nothing.

    config/stroke_acceptance_criteria.proposed.json

STATES, KEPT APART
    PROPOSED      the document exists; `validate()` may still report problems
    VALID         `validate()` reports none: every section defined, both owner values set,
                  nothing contradicts the data-minimums policy
    FROZEN        the held-out freeze approval binds these exact bytes (`heldout_freeze.py`)
A field saying "APPROVED", an `approved_by`, a filename or a person's name changes none of these:
approval exists only as the freeze record.

THE OWNER'S TWO DECISIONS (never chosen here)
    per_class_recall.floor     a number in (0, 1): the minimum acceptable lower bound of each
                               class's held-out recall
    abstention_rate.ceiling    a number in [0, 1): the maximum acceptable held-out abstention rate
`record_owner_values()` writes them - only for PROJECT_OWNER, with a reference, never over a
freeze - and the freeze then binds them.

WHAT validate() REJECTS
    missing sections or definitions; an owner value that is unset, non-numeric, NaN, a boolean
    or out of range; a recall or abstention gate that is not a hard gate (the owner decided both
    are); `hard_gates` naming an undefined section; held-out coverage that contradicts the
    approved-or-proposed data-minimums policy (per-class minimum, independent sessions).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMA = "stroke_acceptance_criteria/2"
PATH = os.path.join(ROOT, "config", "stroke_acceptance_criteria.proposed.json")
OWNER_VALUES = ("per_class_recall.floor", "abstention_rate.ceiling")
REQUIRED_SECTIONS = ("evaluation_set", "uncertain_and_unlabelable", "per_class_recall",
                     "abstention_rate", "primary", "failure_conditions", "hard_gates")
MUST_BE_HARD_GATES = ("per_class_recall", "abstention_rate")


def load(path: str = PATH) -> Optional[Dict[str, Any]]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _get(doc: Dict[str, Any], dotted: str):
    node: Any = (doc or {}).get("criteria") or {}
    for part in dotted.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def missing_decisions(doc: Optional[Dict[str, Any]]) -> List[str]:
    """The owner's decisions still unset (null or absent), by their exact name."""
    if not isinstance(doc, dict):
        return ["NO_ACCEPTANCE_CRITERIA_DOCUMENT"]
    return [k for k in OWNER_VALUES if _get(doc, k) is None]


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate(doc: Optional[Dict[str, Any]],
             requirements: Optional[Dict[str, Any]] = None) -> List[str]:
    """Every reason these criteria cannot be frozen or used. [] means VALID (not approved)."""
    if not isinstance(doc, dict):
        return ["NO_ACCEPTANCE_CRITERIA_DOCUMENT"]
    e: List[str] = []
    if doc.get("schema") != SCHEMA:
        e.append("SCHEMA_NOT_%s" % SCHEMA)
    if not isinstance(doc.get("criteria_version"), str) or not doc.get("criteria_version"):
        e.append("NO_CRITERIA_VERSION")
    crit = doc.get("criteria")
    if not isinstance(crit, dict):
        return e + ["NO_CRITERIA"]
    e += ["SECTION_MISSING:%s" % s for s in REQUIRED_SECTIONS if not crit.get(s)]
    for sec in ("per_class_recall", "abstention_rate"):
        if isinstance(crit.get(sec), dict) and not crit[sec].get("definition"):
            e.append("DEFINITION_MISSING:%s" % sec)
    if isinstance(crit.get("uncertain_and_unlabelable"), dict) and \
            not crit["uncertain_and_unlabelable"].get("rule"):
        e.append("DEFINITION_MISSING:uncertain_and_unlabelable")
    floor, ceiling = _get(doc, "per_class_recall.floor"), _get(doc, "abstention_rate.ceiling")
    for name, v, ok in (("per_class_recall.floor", floor, lambda x: 0.0 < x < 1.0),
                        ("abstention_rate.ceiling", ceiling, lambda x: 0.0 <= x < 1.0)):
        if v is None:
            e.append("OWNER_DECISION_MISSING:%s" % name)
        elif not _number(v):
            e.append("MALFORMED:%s" % name)
        elif not ok(float(v)):
            e.append("OUT_OF_RANGE:%s" % name)
    gates = crit.get("hard_gates")
    if not isinstance(gates, list):
        e.append("MALFORMED:hard_gates")
        gates = []
    for g in gates:
        if g not in crit or g == "hard_gates":
            e.append("HARD_GATE_UNDEFINED:%s" % g)
    for sec in MUST_BE_HARD_GATES:
        flag = (crit.get(sec) or {}).get("hard_gate") if isinstance(crit.get(sec), dict) \
            else None
        if flag is not True or sec not in gates:
            e.append("CONTRADICTORY:%s_MUST_BE_A_HARD_GATE" % sec)
    if not isinstance(crit.get("failure_conditions"), list):
        e.append("MALFORMED:failure_conditions")
    es = crit.get("evaluation_set") if isinstance(crit.get("evaluation_set"), dict) else {}
    per_class = es.get("heldout_examples_per_class_minimum")
    sessions = es.get("heldout_independent_sessions_minimum")
    # whole, non-negative numbers; whether they are high enough is the data-minimums policy's
    # question, and a contradiction with it is caught below
    if not (_number(per_class) and per_class >= 0 and float(per_class).is_integer()):
        e.append("MALFORMED:evaluation_set.heldout_examples_per_class_minimum")
    if not (_number(sessions) and sessions >= 0 and float(sessions).is_integer()):
        e.append("MALFORMED:evaluation_set.heldout_independent_sessions_minimum")
    if requirements:
        held = ((requirements.get("class_minimums") or {}).get("HELDOUT") or {})
        want_sessions = (requirements.get("minimum_independent_sessions") or {}).get("HELDOUT")
        if held and _number(per_class) and any(int(v) != int(per_class) for v in held.values()):
            e.append("CONTRADICTS_REQUIREMENTS_POLICY:heldout_examples_per_class_minimum")
        if want_sessions is not None and _number(sessions) and int(sessions) != int(want_sessions):
            e.append("CONTRADICTS_REQUIREMENTS_POLICY:heldout_independent_sessions_minimum")
    return e


def state(path: str = PATH, requirements: Optional[Dict[str, Any]] = None,
          freeze: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PROPOSED / VALID / FROZEN, kept apart (see the module docstring)."""
    doc = load(path)
    if doc is None:
        return {"state": "ABSENT", "problems": ["NO_ACCEPTANCE_CRITERIA_DOCUMENT"]}
    problems = validate(doc, requirements)
    frozen = bool(freeze) and freeze.get("status") == "APPROVED"
    return {"state": "FROZEN" if frozen and not problems else
            ("VALID" if not problems else "PROPOSED"),
            "criteria_version": doc.get("criteria_version"),
            "sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
            "owner_decisions_missing": missing_decisions(doc), "problems": problems,
            "document_status_field": doc.get("status"),
            "note": "the document's own `status` field is informational; only the freeze "
                    "record approves"}


def record_owner_values(*, recall_floor, abstention_ceiling, criteria_version: str,
                        authorised_by: str, reference: str, path: str = PATH,
                        requirements: Optional[Dict[str, Any]] = None,
                        freeze_status: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Write the owner's two values and a new criteria version. Refuses unless authorised_by is
    exactly PROJECT_OWNER with a reference, unless the result validates, and while a freeze binds
    the current bytes (changing frozen criteria would make the freeze stale)."""
    from src.stroke_temporal import governance as GV
    if authorised_by != GV.OWNER:
        raise ValueError("acceptance values are the owner's decision: authorised_by must be "
                         "exactly %s" % GV.OWNER)
    if not (reference or "").strip():
        raise ValueError("a reference to where the owner's decision is written down is required")
    if freeze_status and freeze_status.get("status") == "APPROVED":
        raise ValueError("these criteria are frozen; changing them would make the held-out "
                         "freeze stale (and may already be too late if held-out labels exist)")
    doc = load(path)
    if doc is None:
        raise ValueError("no acceptance criteria document")
    old_sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    new = json.loads(json.dumps(doc))
    new["criteria"]["per_class_recall"]["floor"] = recall_floor
    new["criteria"]["abstention_rate"]["ceiling"] = abstention_ceiling
    new["criteria_version"] = criteria_version
    new["values_recorded"] = {
        "authorised_by": GV.OWNER, "reference": reference,
        "recorded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "previous_sha256": old_sha,
        "note": "recorded, not approved: approval is the held-out freeze of these bytes"}
    problems = validate(new, requirements)
    if problems:
        raise ValueError("refused: the values do not validate: %s" % problems)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(new, fh, indent=1)
    return {"sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(),
            "previous_sha256": old_sha, "criteria_version": criteria_version}
