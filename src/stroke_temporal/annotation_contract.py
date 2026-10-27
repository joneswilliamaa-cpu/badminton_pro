"""
The nine-class annotation contract: structure validation, approval status and label-record
validation (`stroke_annotation_contract/1`).

    config/stroke_annotation_contract.proposed.json      the contract (PROPOSED_NOT_APPROVED)
    config/stroke_annotation_contract.approvals.jsonl    approvals: append-only, hash-chained,
                                                         written only through `approve()` by a
                                                         person holding the permission

APPROVED requires an approval entry for THIS contract version and THESE exact bytes, made by a
reviewer who held STROKE_CONTRACT_APPROVE in the permission ledger (`governance.py`: an ACTIVE
APPROVING_AUTHORITY with no labelling permission) at the time of approval AND still holds it.
Otherwise NOT_APPROVED (no record), STALE (an approval for other bytes or version, or an approver
since revoked) or INVALID (an approver who was not authorised, or a broken history). Nothing in
the repository approves the contract: `approve()` refuses unless a person with the permission
calls it, and no such person is registered.

OWNER POLICY DECISIONS (2026-10-12; policy, not an approval of the contract)
    - the three review states stay canonical. UNKNOWN, AMBIGUOUS, UNLABELABLE (and the guide's
      REVIEW_REQUIRED) are INPUT terms mapped onto them by `map_review_term`, which records
      `mapped_from`; a stored record never carries an alias as its state
    - two BLIND independent passes: every record attests `blinding.model_output_shown: false`
      (no AI-generated suggestion, for any pass or adjudication) and, for passes 1 and 2,
      `blinding.other_pass_shown: false`. A record without the attestation is refused
    - one canonical class-to-ID mapping: ids 0-8 from config/stroke_taxonomy.production.json
      (`canonical_class_ids`), used by this contract and the annotator guide alike
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, List, Optional

from src.stroke_temporal import governance as GV
from src.stroke_temporal import labels as LB

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONTRACT_PATH = os.path.join(ROOT, "config", "stroke_annotation_contract.proposed.json")
APPROVALS_PATH = os.path.join(ROOT, "config", "stroke_annotation_contract.approvals.jsonl")
REVIEWERS_PATH = GV.REGISTRY_PATH
PRODUCTION_PATH = os.path.join(ROOT, "config", "stroke_taxonomy.production.json")
SCHEMA = "stroke_annotation_contract/1"
RECORD_SCHEMA = "stroke_label_record/1"
APPROVER_ROLE = GV.APPROVER_ROLE
REVIEW_STATES = ("UNCERTAIN", "NOT_A_STROKE", "INSUFFICIENT_EVIDENCE")
OUTSIDE_NINE = ("block", "push", "net_kill", "press", "other")
CLASS_SECTIONS = ("operational_meaning", "required_evidence", "distinguishing",
                  "positive_examples", "boundary_cases", "negative_examples", "confusion_pairs")
REQUIRED_FORBIDDEN = ("lift -> clear", "net_shot -> net_kill", "push -> drive",
                      "serve -> high_serve | flick_serve | low_serve")
PASSES = (1, 2, "ADJUDICATION")
# input terms -> (canonical state, rule for `between`). Owner decision 2026-10-12: map, never
# add. ANY: optional; NONE: must be empty; TWO_PLUS: must name 2+ of the nine.
BRIEF_TERM_MAPPING = {"UNKNOWN": ("UNCERTAIN", "NONE"),
                      "AMBIGUOUS": ("UNCERTAIN", "TWO_PLUS"),
                      "UNLABELABLE": ("INSUFFICIENT_EVIDENCE", "NONE"),
                      "REVIEW_REQUIRED": ("UNCERTAIN", "ANY")}
BLINDING_FIELDS = ("model_output_shown", "other_pass_shown")


def _read(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def load(path: str = CONTRACT_PATH) -> Dict[str, Any]:
    raw = _read(path)
    if raw is None:
        raise FileNotFoundError("no annotation contract")
    doc = json.loads(raw.decode("utf-8"))
    doc["_sha256"] = hashlib.sha256(raw).hexdigest()
    return doc


def canonical_class_ids() -> Dict[int, str]:
    """THE class-to-ID mapping: config/stroke_taxonomy.production.json (protected), 0-8."""
    prod = json.loads((_read(PRODUCTION_PATH) or b"{}").decode("utf-8"))
    return {int(c["id"]): c["name"] for c in prod.get("classes") or []}


def map_review_term(label: Dict[str, Any]) -> Dict[str, Any]:
    """An input label whose review_state is one of the brief's terms, mapped onto the canonical
    state with `mapped_from` recorded. Anything else is returned unchanged. A term whose
    `between` contradicts its mapping is refused - never guessed."""
    term = (label or {}).get("review_state")
    if term not in BRIEF_TERM_MAPPING:
        return label
    state, rule = BRIEF_TERM_MAPPING[term]
    between = list(label.get("between") or [])
    if rule == "NONE" and between:
        raise ValueError("%s takes no `between`; a stroke between named classes is AMBIGUOUS"
                         % term)
    if rule == "TWO_PLUS" and len(set(between)) < 2:
        raise ValueError("AMBIGUOUS must name the 2+ classes the stroke lies between")
    out = dict(label, review_state=state, mapped_from=term)
    return out


def validate(contract: Dict[str, Any]) -> List[str]:
    """Structural errors; [] means well-formed (NOT approved)."""
    e: List[str] = []
    if contract.get("schema") != SCHEMA:
        e.append("SCHEMA")
    if contract.get("taxonomy_version") != LB.TAXONOMY_VERSION:
        e.append("TAXONOMY_VERSION")
    if not contract.get("contract_version"):
        e.append("NO_CONTRACT_VERSION")
    classes = contract.get("classes") or []
    ids = [c.get("id") for c in classes]
    names = [c.get("name") for c in classes]
    if ids != list(range(9)):
        e.append("CLASS_IDS_MUST_BE_0_TO_8_IN_ORDER")
    if names != LB.classes():
        e.append("CLASS_NAMES_MUST_EQUAL_THE_FROZEN_ORDER")
    try:
        if {c.get("id"): c.get("name") for c in classes} != canonical_class_ids():
            e.append("CLASS_IDS_DIFFER_FROM_THE_CANONICAL_MAPPING")
    except (ValueError, KeyError, TypeError):
        e.append("PRODUCTION_TAXONOMY_UNREADABLE")
    try:
        prod = json.loads((_read(PRODUCTION_PATH) or b"{}").decode("utf-8"))
        disp = {c["name"]: c["display"] for c in prod.get("classes") or []}
        if any(disp.get(c.get("name")) != c.get("display") for c in classes):
            e.append("DISPLAY_NAMES_DIFFER_FROM_PRODUCTION_TAXONOMY")
    except ValueError:
        e.append("PRODUCTION_TAXONOMY_UNREADABLE")
    for c in classes:
        miss = [s for s in CLASS_SECTIONS if not c.get(s)]
        if miss:
            e.append("CLASS_%s_MISSING:%s" % (c.get("name"), ",".join(miss)))
        if c.get("family") == "SERVE" and c.get("name") not in ("high_serve", "flick_serve",
                                                                  "low_serve"):
            e.append("FAMILY_%s" % c.get("name"))
    if not (contract.get("serve_rules") or {}).get("rally_opening_required"):
        e.append("SERVES_MUST_REQUIRE_RALLY_OPENING")
    states = [s.get("state") for s in contract.get("review_states") or []]
    if tuple(states) != REVIEW_STATES:
        e.append("REVIEW_STATES")
    forb = contract.get("forbidden_mappings") or []
    for f in REQUIRED_FORBIDDEN:
        if f not in forb:
            e.append("FORBIDDEN_MAPPING_NOT_DECLARED:%s" % f)
    if contract.get("requires_contact_event") is not True:
        e.append("LABELS_MUST_ATTACH_TO_A_CONTACT_EVENT")
    return e


def approval_status(contract: Optional[Dict[str, Any]] = None,
                    approvals_path: str = APPROVALS_PATH,
                    registry_path: str = REVIEWERS_PATH,
                    ledger_path: str = GV.LEDGER_PATH) -> Dict[str, Any]:
    contract = contract or load()
    out = {"contract_version": contract.get("contract_version"),
           "contract_sha256": contract.get("_sha256")}
    if validate(contract):
        return {**out, "status": "NOT_APPROVED", "reasons": ["CONTRACT_NOT_WELL_FORMED"]}
    gov = GV.Governance(registry_path, ledger_path)
    st = GV.ApprovalLog(approvals_path, GV.CONTRACT_APPROVE, gov).status(
        contract["contract_version"], contract["_sha256"])
    return {**out, **st}


def approve(contract: Dict[str, Any], *, approver: str, reference: str, statement: str = "",
            approvals_path: str = APPROVALS_PATH, registry_path: str = REVIEWERS_PATH,
            ledger_path: str = GV.LEDGER_PATH) -> Dict[str, Any]:
    """Record an approval by a person holding STROKE_CONTRACT_APPROVE. Refuses otherwise."""
    if validate(contract):
        raise ValueError("the contract is not well formed: %s" % validate(contract))
    gov = GV.Governance(registry_path, ledger_path)
    return GV.ApprovalLog(approvals_path, GV.CONTRACT_APPROVE, gov).approve(
        subject_version=contract["contract_version"], subject_sha256=contract["_sha256"],
        approver=approver, reference=reference, statement=statement)


def validate_label(rec: Dict[str, Any], contract: Dict[str, Any]) -> List[str]:
    """One label record against the contract. Every class id maps to exactly one class."""
    e: List[str] = []
    if rec.get("schema") != RECORD_SCHEMA:
        e.append("RECORD_SCHEMA")
    if rec.get("contract_version") != contract.get("contract_version"):
        e.append("CONTRACT_VERSION")
    if rec.get("pass") not in PASSES:
        e.append("PASS")
    if not rec.get("reviewer_id"):
        e.append("NO_REVIEWER")
    ev = rec.get("event") or {}
    sha = str(ev.get("video_sha256") or "")
    if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
        e.append("EVENT_VIDEO_SHA256")
    if not isinstance(ev.get("contact_frame"), int) or isinstance(ev.get("contact_frame"), bool):
        e.append("EVENT_CONTACT_FRAME")
    lab = rec.get("label") or {}
    cid, name, state = lab.get("class_id"), lab.get("class_name"), lab.get("review_state")
    by_id = {c["id"]: c["name"] for c in contract.get("classes") or []}
    if (cid is None) == (state is None):
        e.append("EXACTLY_ONE_OF_CLASS_OR_REVIEW_STATE")
    if cid is not None:
        if isinstance(cid, bool) or cid not in by_id:
            e.append("CLASS_ID_NOT_IN_0_TO_8")
        elif name != by_id[cid]:
            e.append("CLASS_NAME_DOES_NOT_MATCH_ID")
    elif name is not None:
        e.append("CLASS_NAME_WITHOUT_ID")
    if state is not None:
        if state not in REVIEW_STATES:
            e.append("REVIEW_STATE")
        between = lab.get("between") or []
        if between and (state != "UNCERTAIN" or len(set(between)) < 2
                        or not set(between) <= set(by_id.values())):
            e.append("BETWEEN_MUST_NAME_2_PLUS_CLASSES_UNDER_UNCERTAIN")
        if lab.get("observed_as") is not None and (lab.get("reason") != "OUTSIDE_NINE_CLASSES"
                                                   or lab["observed_as"] not in OUTSIDE_NINE):
            e.append("OBSERVED_AS_ONLY_FOR_OUTSIDE_NINE_CLASSES")
    mapped = lab.get("mapped_from")
    if mapped is not None:
        want = BRIEF_TERM_MAPPING.get(mapped)
        n_between = len(set(lab.get("between") or []))
        if want is None or state != want[0] or (want[1] == "NONE" and n_between) or (
                want[1] == "TWO_PLUS" and n_between < 2):
            e.append("MAPPED_FROM_INCONSISTENT_WITH_THE_MAPPING")
    # blind independent passes (owner decision 2026-10-12): the labelling tool attests what it
    # showed. No AI-generated suggestion ever; passes 1 and 2 never see the other pass.
    blind = rec.get("blinding")
    if not isinstance(blind, dict) or any(f not in blind for f in BLINDING_FIELDS):
        e.append("BLINDING_NOT_ATTESTED")
    else:
        if blind.get("model_output_shown") is not False:
            e.append("MODEL_OUTPUT_WAS_SHOWN_DURING_LABELLING")
        if rec.get("pass") in (1, 2) and blind.get("other_pass_shown") is not False:
            e.append("OTHER_PASS_WAS_SHOWN_TO_AN_INDEPENDENT_PASS")
    evd = rec.get("evidence") or {}
    if name in ("high_serve", "flick_serve", "low_serve") and evd.get("rally_opening") is not True:
        e.append("SERVE_REQUIRES_RALLY_OPENING_TRUE")
    if name == "lift" and evd.get("rally_opening") is True:
        e.append("RALLY_OPENING_STROKE_CANNOT_BE_A_LIFT")
    # observation rule `incomplete_video`: a window the frozen 31-frame feature contract cannot
    # build is never a sample, so it is recorded only as INSUFFICIENT_EVIDENCE
    if evd.get("window_complete") is False and state != "INSUFFICIENT_EVIDENCE":
        e.append("INCOMPLETE_WINDOW_REQUIRES_INSUFFICIENT_EVIDENCE")
    return e
