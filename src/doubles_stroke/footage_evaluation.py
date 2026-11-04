"""
Real-footage evaluation of the doubles stroke classifiers (`doubles_stroke_footage_evaluation/1`).

The rule-based classifier (src/doubles_stroke/rules.py) is the first candidate. The TCN path
(src/doubles_stroke/inference.py) is scored by the same functions, on the same events, when the
freeze names it and it has an approved model; today it has none, so it is NOT_EVALUABLE.

WHAT THIS NEVER DOES
    It never opens, decodes, hashes or fingerprints a video, never runs a model or the perception
    pipeline, and never writes a rights, consent, permission, taxonomy, approval or freeze record.
    It reads records only, and each one only after every check before it has passed:

    1. readiness()   the project's records alone. Any blocking gate unmet -> EVALUATION_BLOCKED,
                     and nothing below is read.
    2. the freeze    the owner-approved freeze record, recomputed against the files as they are
                     now. Any difference -> EVALUATION_INVALID, and nothing below is read.
    3. the videos    the records must clear EVERY held-out video for `evaluation`, asked again per
                     video. One refusal -> EVALUATION_BLOCKED before any export or result is read.
    4. the labels    the annotation export the freeze pins, read as files the way dataset.py reads
                     it, so nothing here imports or names the annotation app (that app's isolation
                     test forbids it): schema, file hashes and the adjudicated partition are
                     re-checked here; the app's own record validation is run in the app, before
                     the freeze.
    5. predictions   the stored result of the gated analysis route for each video, pinned by the
                     freeze's sha256, whose rights stamp, classifier version, settings and taxonomy
                     must match. A mismatch -> EVALUATION_INVALID.
    6. scoring       eligible events, pairing, outcomes, metrics.

ELIGIBLE EVENT (decided from the labels alone; predictions play no part)
    An adjudicated export record (VERIFIED, review APPROVED, reviewer not the annotator) of a
    held-out video, not synthetic, not labelled with AI suggestions visible, not derived from a
    reference dataset, not a near duplicate, not inside a manifest exclusion, labelled under the
    approved taxonomy version, whose hitter is a slot A-D with the tracker id seen at the contact,
    and whose stroke is either LABELLED, or UNKNOWN because a person judged it a stroke outside
    the taxonomy (NOT_A_CANDIDATE_LABEL, POSSIBLE_PUSH_RUSH). Every other record is EXCLUDED with
    its reasons, counted and listed, never silently dropped; the classifier's output on excluded
    events is reported for context and never scored.

PAIRING
    The truth's contacts and the classifier's records of the same video are paired one-to-one,
    nearest frame first, within the freeze's `pairing_tolerance_frames` (excluded events take part,
    so a detection near one is never handed to a neighbour). An unpaired eligible event is a missed
    contact: hitter CONTACT_NOT_DETECTED, stroke ABSTAINED, reason CONTACT_NOT_DETECTED. An unpaired
    record is an extra detection, reported apart and in no denominator.

OUTCOMES (each eligible event has one hitter outcome and one stroke outcome)
    hitter   RIGHT | WRONG | NOT_ATTRIBUTED | CONTACT_NOT_DETECTED   (track id vs the truth's)
    stroke   RIGHT                    a class named on the RIGHT hitter, equal to the label
             WRONG                    a class named on the RIGHT hitter, not equal to the label
             ON_WRONG_HITTER          a class named for a player who did not hit: never credited
             NAMED_WITHOUT_A_HITTER   a class named with no attributed hitter: never credited
             ABSTAINED                no class named (UNKNOWN), whatever the reason
    An event outside the taxonomy is ABSTAINED or NAMED_OUTSIDE_TAXONOMY and is not in N.

METRICS (N = eligible events whose label is in the taxonomy; every one of them stays in N)
    accuracy                            RIGHT / N
    coverage                            named / N, named = N - ABSTAINED
    coverage_adjusted_accuracy          RIGHT / named, so accuracy = coverage x this
    stroke_accuracy_given_right_hitter  RIGHT / (RIGHT + WRONG): the classifier with the hitter
                                        attribution's errors taken out
    wrong_hitter_rate                   hitter WRONG / hitter attributed, over every eligible event
    per class (strict)                  TP = RIGHT with that label; FP = that class named anywhere
                                        else (another label, a wrong or missing hitter, or a
                                        stroke outside the taxonomy); FN = support - TP
    intervals                           95 % percentile bootstrap resampling whole MATCHES (events
                                        in a match share players, court, camera and failure modes,
                                        so resampling events would be several times too narrow);
                                        none with fewer than two matches
    A figure with no denominator is null. A rule score is evidence strength, never a probability.
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
import random
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

VERSION = "doubles_stroke_footage_evaluation/1"
FREEZE_SCHEMA = "doubles_stroke_footage_evaluation_freeze/1"
MANIFEST_SCHEMA = "doubles_stroke_evaluation_manifest/1"
USE = "evaluation"
BLOCKED, READY, EVALUATED, INVALID = ("EVALUATION_BLOCKED", "EVALUATION_READY", "EVALUATED",
                                      "EVALUATION_INVALID")
MET, MISSING = "MET", "MISSING"
UNKNOWN = "UNKNOWN"
CLASSIFIED = "CLASSIFIED"
NOT_DETECTED = "CONTACT_NOT_DETECTED"
HELDOUT = "HELDOUT"
PARTITIONS = ("TRAIN", "DEV", "HELDOUT")
CANDIDATES = {"RULE_BASED": "hitter_stroke_rules", "TCN": "hitter_stroke"}
OUTSIDE = "OUTSIDE_TAXONOMY"
# a person judged the stroke real but outside the taxonomy: eligible, scored apart
OUT_OF_TAXONOMY_REASONS = ("NOT_A_CANDIDATE_LABEL", "POSSIBLE_PUSH_RUSH")
REFERENCE_SOURCES = ("BFMD", "BROADCAST", "SHUTTLESET", "S2_")
MAX_TOLERANCE_FRAMES = 30
EXAMPLES_PER_KIND = 3
BOOTSTRAP_ITERATIONS, BOOTSTRAP_SEED = 2000, 20261102
# the annotation export, as files (the same schema dataset.py reads; a test checks they agree)
EXPORT_SCHEMA = "four_player_stroke_annotation_export/2"
EXPORT_MANIFEST, EXPORT_PURPOSE = "export_manifest.json", "HUMAN_ANNOTATION_RECORDS"
ADJUDICATED_PARTITION, ADJUDICATED_FILE = "ADJUDICATED", "adjudicated.jsonl"
EXPORT_FILES = ("records.jsonl", "records.csv", ADJUDICATED_FILE)

# The export is not a fixed path: the freeze record names it (dataset.export_dir), and before a
# freeze the operator may name one for the readiness check (`export` here, --export on the command
# line). The annotation app's own folders are never named in this module.
PATHS = {
    "taxonomy": "config/doubles_stroke_taxonomy.json",
    "manifest": "config/doubles_stroke_evaluation_manifest.json",
    "freeze": "config/doubles_stroke_footage_evaluation_freeze.json",
    "acceptance": "config/doubles_stroke_acceptance_criteria.json",
    "contract": "config/stroke_annotation_contract.proposed.json",
    "contract_approvals": "config/stroke_annotation_contract.approvals.jsonl",
    "rights_declarations": "config/footage_rights_declaration.json",
    "consent": "config/first_party_recording_consent.json",
    "rights_ledger": "config/footage_rights_review_ledger.jsonl",
    "owner_candidates": "config/coach_video_candidates.json",
    "registry": "config/reviewer_registry.json",
    "permissions": "config/stroke_permission_ledger.jsonl",
    "status_root": "outputs/stroke_classification/four_player/footage_evaluation",
}

# what the freeze pins: the classifier's code and everything that scores it
CODE_FILES = (
    "src/doubles_stroke/rules.py", "src/doubles_stroke/rule_features.py",
    "src/doubles_stroke/features.py", "src/doubles_stroke/inference.py",
    "src/contact_events/hitter_attribution.py", "src/contact_events/landing_estimate.py",
    "src/contact_events/trajectory_layers.py", "src/contact_events/production_layers.py",
    "src/doubles_stroke/footage_evaluation.py", "scripts/doubles_footage_evaluation.py",
    "scripts/doubles_evaluation.py", "src/eval/trajectory_scoring.py")

DEFINITIONS = {
    "N": "eligible events whose label is in the taxonomy; abstentions and missed contacts stay in N",
    "accuracy": "RIGHT / N: right stroke on the right hitter",
    "coverage": "named / N, named = a class named (on any hitter)",
    "coverage_adjusted_accuracy": "RIGHT / named, so accuracy = coverage x coverage_adjusted",
    "stroke_accuracy_given_right_hitter": "RIGHT / (RIGHT + WRONG on the right hitter)",
    "wrong_hitter_rate": "hitter WRONG / hitter attributed, over every eligible event",
    "abstention": "no class named: never right, never wrong, never dropped from N",
    "confidence": "rule evidence strength, not a calibrated probability",
}

# an abstention reason -> the stage that failed to supply what the rules need
REASON_CAUSE = {
    NOT_DETECTED: "CONTACT_DETECTION",
    "HITTER_UNKNOWN": "HITTER_NOT_ATTRIBUTED",
    "COURT_UNAVAILABLE_FOR_SHOT": "COURT_GEOMETRY",
    "COURT_PLACEMENT_IMPLAUSIBLE": "COURT_GEOMETRY",
    "COURT_ORIENTATION_NOT_OK": "COURT_GEOMETRY",
    "HITTER_FEET_ON_THE_OTHER_HALF": "COURT_GEOMETRY",
    "HITTER_FEET_OFF_THE_COURT": "COURT_GEOMETRY",
    "HITTER_IDENTITY_AMBIGUOUS": "PLAYER_IDENTITY",
    "HITTER_TRACK_DISCONTINUOUS_IN_WINDOW": "TRACKING",
    "HITTER_TRACK_NOT_MEASURED_AT_CONTACT": "POSE",
    "INSUFFICIENT_HITTER_POSE": "POSE",
    "INSUFFICIENT_OBSERVED_SHUTTLE": "SHUTTLE",
    "RULE_CONFLICT": "RULE_CONFLICT",
    "NO_RULE_MATCHED": "NO_RULE_MATCHED",
    "EVIDENCE_STRENGTH_BELOW_MINIMUM": "EVIDENCE_BELOW_MINIMUM",
    "INSUFFICIENT_EVIDENCE": "MISSING_EVIDENCE",
    "TAXONOMY_UNAVAILABLE": "IMPLEMENTATION_OR_CONFIGURATION",
    "RULES_FAILED": "IMPLEMENTATION_OR_CONFIGURATION",
}
# the section-5 question: what kind of failure is it
FAILURE_KIND = {
    "CONTACT_DETECTION": "MISSING_UPSTREAM_EVIDENCE",
    "HITTER_NOT_ATTRIBUTED": "MISSING_UPSTREAM_EVIDENCE",
    "HITTER_ATTRIBUTION_WRONG": "UPSTREAM_ERROR",
    "COURT_GEOMETRY": "MISSING_UPSTREAM_EVIDENCE",
    "PLAYER_IDENTITY": "MISSING_UPSTREAM_EVIDENCE",
    "TRACKING": "MISSING_UPSTREAM_EVIDENCE",
    "POSE": "MISSING_UPSTREAM_EVIDENCE",
    "SHUTTLE": "MISSING_UPSTREAM_EVIDENCE",
    "MISSING_EVIDENCE": "MISSING_UPSTREAM_EVIDENCE",
    "RULE_CONFLICT": "RULE_LIMITATION_OR_TAXONOMY_AMBIGUITY",
    "NO_RULE_MATCHED": "RULE_LIMITATION_OR_TAXONOMY_AMBIGUITY",
    "EVIDENCE_BELOW_MINIMUM": "RULE_LIMITATION",
    "WRONG_STROKE_ON_THE_RIGHT_HITTER": "NEEDS_EVENT_REVIEW",
    "CLASS_NAMED_FOR_A_STROKE_OUTSIDE_THE_TAXONOMY": "TAXONOMY_SCOPE",
    "IMPLEMENTATION_OR_CONFIGURATION": "IMPLEMENTATION_OR_CONFIGURATION",
}
# a missing signal -> the evidence it stands for
SIGNAL_FACTOR = {"contact": "SHUTTLE_OR_POSE_AT_CONTACT", "hitter": "POSE", "pair": "POSE",
                 "flight": "FLIGHT_OR_NEXT_CONTACT", "rally": "RALLY_CONTEXT", "racket": "RACKET"}

_SHA = re.compile(r"^[0-9a-f]{64}$")


class Refused(ValueError):
    """Inputs that cannot be scored as they are: never half-scored."""


# ------------------------------------------------------------------ small helpers
def _paths(paths: Optional[Dict[str, str]]) -> Dict[str, str]:
    out = {k: os.path.join(ROOT, v) for k, v in PATHS.items()}
    out.update(paths or {})
    return out


def _load(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return "UNREADABLE"


def _lines(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as fh:
            return sum(1 for x in fh if x.strip())
    except FileNotFoundError:
        return 0


def _sha_file(path: str) -> Optional[str]:
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


def _ratio(a: int, b: int) -> Optional[float]:
    return round(a / float(b), 4) if b else None


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _gate(name: str, met: bool, evidence: List[str], needed: str, who: str, record: str,
          blocks: bool = True) -> Dict[str, Any]:
    return {"gate": name, "state": MET if met else MISSING, "blocks_measurement": blocks,
            "evidence": evidence, "needed": needed, "who": who, "record": record}


# ------------------------------------------------------------------ 1. readiness
def _video_status() -> Dict[str, Any]:
    from streamlit_app.services import video_eligibility_service as VE
    return VE.processing_status(USE)


def _holders(p: Dict[str, str]) -> Dict[str, List[str]]:
    from src.stroke_temporal import governance as G
    gov = G.Governance(p["registry"], p["permissions"])
    return {perm: gov.holders(perm) for perm in (G.PASS_1, G.PASS_2, G.ADJUDICATE,
                                                 G.RIGHTS_REVIEW)}


def _model_status() -> Dict[str, Any]:
    from src.doubles_stroke import inference as DI
    return DI.model_status()


def _three_people(h: Dict[str, List[str]]) -> bool:
    """Two different annotators and an adjudicator who is neither."""
    for a in h.get("STROKE_ANNOTATE_PASS_1") or []:
        for b in h.get("STROKE_ANNOTATE_PASS_2") or []:
            if a != b and any(c not in (a, b) for c in h.get("STROKE_ADJUDICATE") or []):
                return True
    return False


def manifest_problems(doc: Any) -> List[str]:
    """What stops the evaluation manifest being used. Structure only: the manifest's own validator
    in the research package must also pass it (an operator step, run with that package's tools)."""
    if doc is None:
        return ["NO_EVALUATION_MANIFEST"]
    if not isinstance(doc, dict):
        return ["MANIFEST_UNREADABLE"]
    out = []
    if doc.get("template"):
        out.append("TEMPLATE_IS_NOT_A_DATASET")
    if doc.get("schema") != MANIFEST_SCHEMA:
        out.append("MANIFEST_SCHEMA")
    sessions = doc.get("sessions") if isinstance(doc.get("sessions"), list) else []
    if not any(isinstance(s, dict) and s.get("partition") == HELDOUT for s in sessions):
        out.append("NO_HELDOUT_SESSION")
    ids = []
    for s in sessions:
        if not isinstance(s, dict):
            out.append("SESSION_MALFORMED")
            continue
        ids.append(s.get("session_id"))
        if not _SHA.match(str(s.get("video_sha256") or "")):
            out.append("SESSION_VIDEO_SHA256:%s" % s.get("session_id"))
        if s.get("partition") not in PARTITIONS:
            out.append("SESSION_PARTITION:%s" % s.get("session_id"))
        if not s.get("group"):
            out.append("SESSION_GROUP:%s" % s.get("session_id"))
        lf = s.get("label_files") if isinstance(s.get("label_files"), dict) else {}
        if not _SHA.match(str(lf.get("adjudicated_sha256") or "")):
            out.append("SESSION_ADJUDICATED_SHA256:%s" % s.get("session_id"))
        people = s.get("annotators") if isinstance(s.get("annotators"), dict) else {}
        trio = [people.get(k) for k in ("pass_1", "pass_2", "adjudicator")]
        if not all(trio) or len(set(trio)) != 3:
            out.append("SESSION_NEEDS_THREE_DIFFERENT_PEOPLE:%s" % s.get("session_id"))
    if len(ids) != len(set(ids)):
        out.append("SESSION_ID_REPEATED")
    return sorted(set(out))


def freeze_record_problems(doc: Any) -> List[str]:
    """What stops a freeze record being used (its values are checked against the files later)."""
    if doc is None:
        return ["NO_FREEZE_RECORD"]
    if not isinstance(doc, dict):
        return ["FREEZE_UNREADABLE"]
    out = []
    if doc.get("schema") != FREEZE_SCHEMA:
        out.append("FREEZE_SCHEMA")
    if not str(doc.get("owner_approval_reference") or "").strip():
        out.append("NO_OWNER_APPROVAL_OF_THE_PROTOCOL")
    tol = (doc.get("protocol") or {}).get("pairing_tolerance_frames")
    if not _int(tol) or not 0 <= tol <= MAX_TOLERANCE_FRAMES:
        out.append("PAIRING_TOLERANCE_NOT_DECLARED")
    for key in ("classifier", "taxonomy", "evaluation_code", "dataset"):
        if not isinstance(doc.get(key), dict):
            out.append("FREEZE_MISSING:%s" % key)
    ds = doc.get("dataset") if isinstance(doc.get("dataset"), dict) else {}
    if not ds.get("export_dir") or not _SHA.match(str(ds.get("export_records_sha256") or "")):
        out.append("FREEZE_MISSING:dataset.export")
    results = ds.get("results") if isinstance(ds.get("results"), dict) else {}
    if not results or not all(isinstance(r, dict) and r.get("path") and
                              _SHA.match(str(r.get("sha256") or "")) for r in results.values()):
        out.append("FREEZE_MISSING:dataset.results")
    return sorted(set(out))


def _export_dir(p: Dict[str, str], freeze: Any) -> Optional[str]:
    """The annotation export in use: the folder the operator names (`export`; readiness only), else
    the one the freeze record pins (dataset.export_dir, relative to the repository or absolute).
    None when neither names one."""
    if p.get("export"):
        return p["export"]
    ds = freeze.get("dataset") if isinstance(freeze, dict) else None
    named = ds.get("export_dir") if isinstance(ds, dict) else None
    return os.path.join(ROOT, str(named)) if named else None


def export_summary(folder: Optional[str]) -> Dict[str, Any]:
    """What an annotation export's own manifest says: whether it holds human annotation, and how
    many records it adjudicated. Reads that one manifest file; no record is read."""
    out = {"name": os.path.basename(os.path.normpath(folder)) if folder else None,
           "human_annotation": False, "adjudicated": 0}
    doc = _load(os.path.join(folder, EXPORT_MANIFEST)) if folder else None
    if not isinstance(doc, dict) or doc.get("schema") != EXPORT_SCHEMA or \
            doc.get("synthetic") is not False or \
            doc.get("purpose") != EXPORT_PURPOSE:
        return out
    counts = doc.get("counts") if isinstance(doc.get("counts"), dict) else {}
    parts = counts.get("by_partition") if isinstance(counts.get("by_partition"), dict) else {}
    n = parts.get(ADJUDICATED_PARTITION)
    return {**out, "human_annotation": True, "adjudicated": n if _int(n) else 0}


def readiness(paths: Optional[Dict[str, str]] = None, *,
              video_status: Optional[Callable[[], Dict[str, Any]]] = None,
              holders: Optional[Callable[[], Dict[str, List[str]]]] = None,
              model_status: Optional[Callable[[], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Every gate, from the records alone. No video, export row or stored result is read."""
    from src.doubles_stroke import rules as RS
    from src.doubles_stroke import training as TR
    p = _paths(paths)
    gates = []

    vs = (video_status or _video_status)()
    decl, cons = _load(p["rights_declarations"]), _load(p["consent"])
    try:
        h = (holders or (lambda: _holders(p)))()
    except Exception as exc:                                              # noqa: BLE001
        h = {"ERROR": [type(exc).__name__]}
    n_decl = len(decl.get("declarations") or []) if isinstance(decl, dict) else 0
    n_cons = len(cons.get("declarations") or []) if isinstance(cons, dict) else 0
    gates.append(_gate(
        "FOOTAGE_RIGHTS_AND_CONSENT_FOR_EVALUATION", vs.get("state") == "OPEN" and
        int(vs.get("cleared") or 0) > 0,
        ["videos cleared for evaluation: %s" % int(vs.get("cleared") or 0),
         "gate reasons: %s" % ", ".join(vs.get("reasons") or []) if vs.get("reasons") else
         "gate reasons: none",
         "rights declarations: %d" % n_decl, "participant consent declarations: %d" % n_cons,
         "rights review ledger: %s" % ("present" if os.path.exists(p["rights_ledger"]) else
                                       "absent"),
         "people holding DATASET_RIGHTS_REVIEW: %d" % len(h.get("DATASET_RIGHTS_REVIEW") or []),
         "owner's per-video list: %s" % ("present" if os.path.exists(p["owner_candidates"])
                                         else "absent")],
        "for each video: a rights declaration for its exact bytes, all four players' consent, and a "
        "RIGHTS_CLEARED decision naming `evaluation`, recorded by a person holding "
        "DATASET_RIGHTS_REVIEW; the owner's per-video facts (consent session, group, "
        "near-duplicate check)", "project owner; a registered rights reviewer",
        "config/footage_rights_declaration.json, config/first_party_recording_consent.json, "
        "config/footage_rights_review_ledger.jsonl, config/coach_video_candidates.json"))

    gates.append(_gate(
        "ANNOTATORS_AND_ADJUDICATOR_REGISTERED", _three_people(h),
        ["%s: %d" % (k, len(h.get(k) or [])) for k in ("STROKE_ANNOTATE_PASS_1",
                                                       "STROKE_ANNOTATE_PASS_2",
                                                       "STROKE_ADJUDICATE")]
        + (["permission check failed: %s" % h["ERROR"][0]] if "ERROR" in h else []),
        "two annotators (STROKE_ANNOTATE_PASS_1, STROKE_ANNOTATE_PASS_2) and a different "
        "adjudicator (STROKE_ADJUDICATE), granted in the permission ledger by an approving "
        "authority", "project owner (approving authority)",
        "config/reviewer_registry.json, config/stroke_permission_ledger.jsonl"))

    contract = _load(p["contract"])
    c_status = contract.get("status") if isinstance(contract, dict) else None
    approvals = _lines(p["contract_approvals"])
    gates.append(_gate(
        "ANNOTATION_CONTRACT_AND_LABELLING_POLICY_APPROVED",
        approvals > 0 and c_status not in (None, "PROPOSED_NOT_APPROVED"),
        ["annotation contract: %s" % (c_status or "absent"),
         "contract approvals recorded: %d" % approvals],
        "an approved annotation contract for doubles, and the doubles labelling policy (one pass "
        "plus review, or two blind passes plus adjudication) that says what an independent label "
        "is", "project owner; a holder of STROKE_CONTRACT_APPROVE",
        "config/stroke_annotation_contract.approvals.jsonl"))

    tax = TR.approved_taxonomy(p["taxonomy"])
    gates.append(_gate(
        "STROKE_TAXONOMY_APPROVED", tax["status"] == TR.PASS,
        ["approved taxonomy: %s" % ("yes" if tax["status"] == TR.PASS else
                                    "no (%s)" % tax.get("reason")),
         "rules currently name the %s classes" % RS.taxonomy(p["taxonomy"])["status"]],
        "config/doubles_stroke_taxonomy.json with status APPROVED, its labels in order and an "
        "owner approval reference", "project owner", "config/doubles_stroke_taxonomy.json"))

    ex = export_summary(_export_dir(p, _load(p["freeze"])))
    gates.append(_gate(
        "INDEPENDENT_HITTER_AND_STROKE_LABELS", ex["human_annotation"] and ex["adjudicated"] > 0,
        ["annotation export: %s" % (ex["name"] or "none named (the freeze record's "
                                    "dataset.export_dir, or --export before a freeze)"),
         "human-annotation export: %s" % ("yes" if ex["human_annotation"] else "no"),
         "adjudicated records in it: %d" % ex["adjudicated"]],
        "hitter and stroke labels on the cleared videos, made in the four-player annotation app "
        "without AI suggestions, reviewed by a second person, and exported; the export is then "
        "named in the freeze record", "registered annotators and adjudicator",
        "the annotation export's export_manifest.json (folder named by the freeze record)"))

    m_problems = manifest_problems(_load(p["manifest"]))
    gates.append(_gate(
        "EVALUATION_MANIFEST_AND_SPLIT", not m_problems, m_problems or ["manifest usable"],
        "config/doubles_stroke_evaluation_manifest.json naming each held-out session's video "
        "sha256, match group, partition, rights references, three different people and the "
        "adjudicated label file's sha256", "project owner",
        "config/doubles_stroke_evaluation_manifest.json"))

    f_problems = freeze_record_problems(_load(p["freeze"]))
    gates.append(_gate(
        "PROTOCOL_FROZEN_AND_APPROVED", not f_problems, f_problems or ["freeze record usable"],
        "a freeze record written BEFORE scoring: the classifier version, rule settings, taxonomy, "
        "evaluation code and dataset hashes (scripts/doubles_footage_evaluation.py "
        "--freeze-preview prints them), the pairing tolerance, the export and each video's "
        "pinned result, and the owner's approval of the protocol and split",
        "project owner (approval); an operator (hashes)",
        "config/doubles_stroke_footage_evaluation_freeze.json"))

    acc = _load(p["acceptance"])
    acc_ok = isinstance(acc, dict) and acc.get("status") == "APPROVED" and bool(
        acc.get("owner_approval_reference"))
    gates.append(_gate(
        "ACCEPTANCE_CRITERIA_APPROVED", acc_ok,
        ["acceptance criteria: %s" % (acc.get("status") if isinstance(acc, dict) else "absent")],
        "owner-set threshold values, before any result is seen. Not needed to MEASURE; needed "
        "before any result may be called a pass or a fail", "project owner",
        "config/doubles_stroke_acceptance_criteria.json", blocks=False))

    ms = (model_status or _model_status)()
    tcn_ready = ms.get("status") == "READY"
    blockers = [g["gate"] for g in gates if g["blocks_measurement"] and g["state"] != MET]
    settings = RS.load_settings()
    return {
        "version": VERSION, "verdict": READY if not blockers else BLOCKED, "blockers": blockers,
        "gates": gates,
        "candidates": {
            "RULE_BASED": {"state": "AVAILABLE_NOT_VALIDATED", "is_trained_model": False,
                           "classifier_version": RS.classifier_version(
                               {**RS.DEFAULTS, **(settings["settings"] or {})}),
                           "settings_status": settings["status"],
                           "taxonomy_status": RS.taxonomy(p["taxonomy"])["status"]},
            "TCN": {"state": "AVAILABLE_NOT_VALIDATED" if tcn_ready else "NOT_EVALUABLE",
                    "model_status": ms.get("status"),
                    "reasons": [] if tcn_ready else
                    ["MODEL_%s" % ms.get("status"), "NO_TRAINED_AUTHORISED_CHECKPOINT"]}},
        "footage_accessed": False, "metrics": None,
        "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}


# ------------------------------------------------------------------ 2. the freeze
def freeze_values(paths: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """What a freeze pins, as the files are now. Reads code, settings and records; writes nothing."""
    from src.doubles_stroke import rules as RS
    from src.doubles_stroke import training as TR
    p = _paths(paths)
    loaded = RS.load_settings()
    cfg = {**RS.DEFAULTS, **(loaded["settings"] or {})}
    tax = TR.approved_taxonomy(p["taxonomy"])
    return {
        "classifier": {"candidate": "RULE_BASED", "classifier_version": RS.classifier_version(cfg),
                       "settings_fingerprint": RS.settings_fingerprint(cfg),
                       "settings_status": loaded["status"],
                       "settings_problems": list(loaded["problems"] or [])},
        "taxonomy": {"sha256": _sha_file(p["taxonomy"]),
                     "labels": list(tax.get("labels") or []) if tax["status"] == TR.PASS else None},
        "evaluation_code": {f: _sha_file(os.path.join(ROOT, f)) for f in CODE_FILES},
        "manifest_sha256": _sha_file(p["manifest"])}


def freeze_problems(frozen: Dict[str, Any], current: Dict[str, Any]) -> List[str]:
    """Every pinned value that no longer holds. Empty = the freeze still describes the files."""
    out = []
    for key in ("classifier_version", "settings_fingerprint", "settings_status"):
        if (frozen.get("classifier") or {}).get(key) != current["classifier"][key]:
            out.append("CHANGED_SINCE_FREEZE:classifier.%s" % key)
    if current["classifier"]["settings_problems"]:
        out.append("RULE_SETTINGS_INVALID")
    for key in ("sha256", "labels"):
        if (frozen.get("taxonomy") or {}).get(key) != current["taxonomy"][key]:
            out.append("CHANGED_SINCE_FREEZE:taxonomy.%s" % key)
    if current["taxonomy"]["labels"] is None:
        out.append("TAXONOMY_NOT_APPROVED")
    if (frozen.get("protocol") or {}).get("first_evaluation", True) and \
            current["classifier"]["settings_status"] != "DEFAULTS":
        out.append("THRESHOLDS_ARE_NOT_THE_DECLARED_DEFAULTS")
    code = frozen.get("evaluation_code") or {}
    for f, sha in current["evaluation_code"].items():
        if code.get(f) != sha:
            out.append("CHANGED_SINCE_FREEZE:%s" % f)
    if (frozen.get("dataset") or {}).get("manifest_sha256") != current["manifest_sha256"]:
        out.append("CHANGED_SINCE_FREEZE:manifest")
    return out


def split_problems(manifest: Dict[str, Any]) -> List[str]:
    """Leaks between partitions: a match group, video or declared player in two of them."""
    seen: Dict[str, Dict[str, set]] = {"GROUP": collections.defaultdict(set),
                                       "VIDEO": collections.defaultdict(set),
                                       "PLAYER": collections.defaultdict(set)}
    for s in manifest.get("sessions") or []:
        part = s.get("partition")
        seen["GROUP"][str(s.get("group"))].add(part)
        seen["VIDEO"][str(s.get("video_sha256"))].add(part)
        for pid in s.get("player_ids") or []:
            seen["PLAYER"][str(pid)].add(part)
    return sorted({"%s_IN_TWO_PARTITIONS" % k for k, v in seen.items()
                   for parts in v.values() if len(parts) > 1})


def result_problems(result: Any, video_sha256: str, frozen: Dict[str, Any],
                    candidate: str = "RULE_BASED") -> List[str]:
    """Is this stored result the gated route's, for this video, from the frozen classifier?"""
    if not isinstance(result, dict):
        return ["RESULT_UNREADABLE"]
    out = []
    rights = (result.get("trajectory_layers") or {}).get("rights") or {}
    if rights.get("state") != "CLEARED":
        out.append("RESULT_NOT_FROM_A_CLEARED_VIDEO")
    if rights.get("use") != USE:
        out.append("RESULT_NOT_CLEARED_FOR_EVALUATION_USE")
    if rights.get("sha256_prefix") != str(video_sha256)[:12]:
        out.append("RESULT_IS_FOR_ANOTHER_VIDEO")
    block = result.get(CANDIDATES[candidate])
    if not isinstance(block, dict) or block.get("available") is False or \
            not isinstance(block.get("records"), list):
        return out + ["CANDIDATE_LAYER_DID_NOT_RUN:%s" % candidate]
    want = ((frozen.get("candidates") or {}).get(candidate) if candidate != "RULE_BASED" else
            (frozen.get("classifier") or {}).get("classifier_version"))
    got = block.get("classifier_version") or block.get("model_version")
    if not want or got != want:
        out.append("CLASSIFIER_VERSION_DIFFERS_FROM_FREEZE:%s" % candidate)
    labels = (frozen.get("taxonomy") or {}).get("labels")
    tax = block.get("taxonomy") if isinstance(block.get("taxonomy"), dict) else None
    if candidate == "RULE_BASED" and (tax is None or tax.get("status") != "APPROVED" or
                                      tax.get("labels") != labels):
        out.append("RESULT_NOT_ON_THE_APPROVED_TAXONOMY")
    return out


# ------------------------------------------------------------------ 4. eligible events
def _reference_derived(rec: Dict[str, Any]) -> bool:
    text = json.dumps([rec.get("origin"), rec.get("source_refs")], default=str).upper()
    return rec.get("origin") == "REFERENCE_SUGGESTED" or any(s in text for s in REFERENCE_SOURCES)


def screen_record(rec: Dict[str, Any], labels: Sequence[str], taxonomy_id: Any,
                  taxonomy_version: Any, exclusions: Sequence[Sequence[int]] = ()
                  ) -> Tuple[List[str], bool]:
    """(reasons this record is not an eligible event, whether its stroke is in the taxonomy).
    Decided from the label record alone."""
    out = []
    if rec.get("status") != "VERIFIED":
        out.append("NOT_ADJUDICATED:%s" % rec.get("status"))
    if rec.get("review_status") != "APPROVED":
        out.append("NOT_REVIEW_APPROVED:%s" % rec.get("review_status"))
    annotator, reviewer = rec.get("annotator_id"), rec.get("reviewer_id")
    if not annotator or not reviewer or annotator == reviewer:
        out.append("NOT_INDEPENDENTLY_REVIEWED")
    if rec.get("ai_suggestions_shown") is not False:
        out.append("LABELLED_WITH_AI_SUGGESTIONS_VISIBLE")
    if _reference_derived(rec):
        out.append("REFERENCE_DATASET_LABEL_IS_NOT_GROUND_TRUTH")
    if rec.get("near_duplicate_of"):
        out.append("NEAR_DUPLICATE_EVENT")
    frame = rec.get("contact_frame")
    if not _int(frame):
        out.append("NO_CONTACT_FRAME")
    elif any(_int(a) and _int(b) and a <= frame <= b for a, b in
             (tuple(x)[:2] for x in exclusions if isinstance(x, (list, tuple)) and len(x) >= 2)):
        out.append("MANIFEST_EXCLUSION")
    hitter = rec.get("hitter")
    if hitter in ("UNKNOWN", "UNRESOLVED"):
        why = (rec.get("hitter_uncertainty") or {}).get("reason") if isinstance(
            rec.get("hitter_uncertainty"), dict) else None
        out.append("TRUTH_HITTER_%s%s" % (hitter, ":%s" % why if why else ""))
    elif hitter not in ("A", "B", "C", "D"):
        out.append("TRUTH_HITTER_MALFORMED")
    elif not _int(rec.get("hitter_track_id_at_contact")):
        out.append("NO_HITTER_TRACK_AT_CONTACT")
    status = rec.get("stroke_status")
    su = rec.get("stroke_uncertainty") if isinstance(rec.get("stroke_uncertainty"), dict) else {}
    in_taxonomy = False
    if status == "LABELLED":
        if su.get("reason"):
            out.append("TRUTH_STROKE_UNDER_TAXONOMY_REVIEW:%s" % su["reason"])
        elif rec.get("stroke_label") in labels:
            in_taxonomy = True
        else:
            out.append("TRUTH_LABEL_NOT_IN_THE_TAXONOMY")
    elif status == "UNKNOWN" and su.get("reason") in OUT_OF_TAXONOMY_REASONS:
        pass                                    # a real stroke outside the taxonomy: eligible
    elif status == "UNKNOWN":
        out.append("TRUTH_STROKE_UNKNOWN%s" % (":%s" % su["reason"] if su.get("reason") else ""))
    else:
        out.append("TRUTH_STROKE_%s" % status)
    if rec.get("taxonomy_id") != taxonomy_id or rec.get("taxonomy_version") != taxonomy_version:
        out.append("LABELLED_UNDER_A_DIFFERENT_TAXONOMY_VERSION")
    return out, in_taxonomy


def truth_events(records: Sequence[Dict[str, Any]], session: Dict[str, Any],
                 labels: Sequence[str], taxonomy_id: Any, taxonomy_version: Any
                 ) -> List[Dict[str, Any]]:
    """Every export record of this session's video as an event row, eligible or excluded."""
    sha = str(session["video_sha256"])
    rows, seen = [], set()
    for rec in records:
        if str(rec.get("video_sha256")) != sha:
            continue
        if rec.get("synthetic") is not False:
            raise Refused("SYNTHETIC_RECORD_IN_THE_LABELS:%s" % rec.get("event_id"))
        if rec.get("event_id") in seen:
            raise Refused("EVENT_ID_REPEATED:%s" % rec.get("event_id"))
        seen.add(rec.get("event_id"))
        exclusions = [x.get("frames") for x in session.get("exclusions") or []
                      if isinstance(x, dict)]
        reasons, in_tax = screen_record(rec, labels, taxonomy_id, taxonomy_version, exclusions)
        su = rec.get("stroke_uncertainty") if isinstance(rec.get("stroke_uncertainty"), dict) else {}
        slot = rec.get("hitter")
        rows.append({
            # only an adjudicated contact is a true contact: it alone takes part in pairing
            "adjudicated_contact": rec.get("status") == "VERIFIED" and
            rec.get("review_status") == "APPROVED",
            "session_id": session["session_id"], "event_id": rec.get("event_id"),
            "match_id": str(session.get("group") or rec.get("match_id") or "NOT_RECORDED"),
            "camera_view": str(session.get("camera") or "NOT_RECORDED"),
            "condition": "visibility:%s|quality:%s" % (rec.get("contact_visibility"),
                                                       rec.get("contact_quality")),
            "origin": rec.get("origin"), "frame": rec.get("contact_frame"),
            "hitter_slot": slot, "hitter_track_id": rec.get("hitter_track_id_at_contact"),
            "player_key": "%s:%s" % (session.get("group") or rec.get("match_id"), slot),
            "stroke": rec.get("stroke_label") if in_tax else (
                OUTSIDE if rec.get("stroke_status") == "UNKNOWN" and
                su.get("reason") in OUT_OF_TAXONOMY_REASONS else None),
            "stroke_candidates": list(su.get("candidates") or []),
            "eligible": not reasons, "in_taxonomy": in_tax, "exclusion_reasons": reasons})
    return rows


# ------------------------------------------------------------------ pairing and outcomes
def _missing_signals(rec: Dict[str, Any]) -> Dict[str, str]:
    sig = ((rec.get("evidence") or {}).get("signals") or {}) if isinstance(
        rec.get("evidence"), dict) else {}
    return {k: str(v.get("reason") or v.get("state")) for k, v in sorted(sig.items())
            if isinstance(v, dict) and v.get("state") != "MEASURED"}


def prediction(rec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A classifier record as the fields the evaluation reads; None = no detected contact."""
    if rec is None:
        return {"detected": False, "pred_frame": None, "pred_hitter": None, "pred_stroke": UNKNOWN,
                "named": False, "rule_id": None, "confidence": None, "confidence_meaning": None,
                "abstention_reason": NOT_DETECTED, "reasons": [NOT_DETECTED],
                "evidence_summary": None, "missing_signals": {}, "classifier_mode": None,
                "classifier_version": None, "hitter_attribution_status": None}
    named = rec.get("status") == CLASSIFIED and rec.get("stroke") not in (None, UNKNOWN)
    track = rec.get("hitter_track_id")
    return {"detected": True, "pred_frame": rec.get("frame"),
            "pred_hitter": track if _int(track) else None,
            "pred_stroke": rec.get("stroke") if named else UNKNOWN, "named": named,
            "rule_id": rec.get("rule_id") if named else None,
            "confidence": rec.get("confidence") if named else None,
            "confidence_meaning": rec.get("confidence_meaning"),
            "abstention_reason": None if named else str(rec.get("abstention_reason") or
                                                        "NO_REASON_RECORDED"),
            "reasons": [str(r) for r in rec.get("reasons") or []],
            "evidence_summary": rec.get("evidence_summary"),
            "missing_signals": _missing_signals(rec),
            "classifier_mode": rec.get("classifier_mode"),
            "classifier_version": rec.get("classifier_version") or rec.get("model_version"),
            "hitter_attribution_status": rec.get("hitter_attribution_status")}


def pair(events: Sequence[Dict[str, Any]], records: Sequence[Dict[str, Any]],
         tolerance_frames: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(event rows with their prediction, extra detections). One-to-one, nearest frame first."""
    from src.eval import trajectory_scoring as TS
    if not _int(tolerance_frames) or tolerance_frames < 0:
        raise Refused("PAIRING_TOLERANCE_NOT_DECLARED")
    ev = [e for e in events if _int(e.get("frame")) and e.get("adjudicated_contact")]
    recs = [r for r in records if _int(r.get("frame"))]
    pairs = dict(TS.pair_contacts(ev, recs, tolerance_frames))
    rows = []
    for i, e in enumerate(ev):
        j = pairs.get(i)
        row = {**e, **prediction(recs[j] if j is not None else None)}
        row["frame_error"] = (recs[j]["frame"] - e["frame"]) if j is not None else None
        rows.append(outcome(row))
    rows += [outcome({**e, **prediction(None), "frame_error": None})
             for e in events if not (_int(e.get("frame")) and e.get("adjudicated_contact"))]
    used = set(pairs.values())
    extra = [{"frame": r["frame"], "named": prediction(r)["named"],
              "abstention_reason": prediction(r)["abstention_reason"]}
             for j, r in enumerate(recs) if j not in used]
    return rows, extra


def outcome(row: Dict[str, Any]) -> Dict[str, Any]:
    """The row with its hitter and stroke outcome, and the cause when it is not credited."""
    if not row["detected"]:
        h = NOT_DETECTED
    elif row["pred_hitter"] is None:
        h = "NOT_ATTRIBUTED"
    elif row["pred_hitter"] == row.get("hitter_track_id"):
        h = "RIGHT"
    else:
        h = "WRONG"
    if not row["named"]:
        s = "ABSTAINED"
    elif not row.get("in_taxonomy"):
        s = "NAMED_OUTSIDE_TAXONOMY"
    elif h == "WRONG":
        s = "ON_WRONG_HITTER"
    elif h != "RIGHT":
        s = "NAMED_WITHOUT_A_HITTER"
    elif row["pred_stroke"] == row["stroke"]:
        s = "RIGHT"
    else:
        s = "WRONG"
    row = {**row, "hitter_outcome": h, "stroke_outcome": s}
    row["cause"] = cause(row)
    row["failure_kind"] = FAILURE_KIND.get(row["cause"]) if row["cause"] else None
    row["factors"] = factors(row)
    return row


def cause(row: Dict[str, Any]) -> Optional[str]:
    """The first stage that failed, for an event not credited; None when the answer is right
    (for a stroke outside the taxonomy, abstaining is the right answer, whatever the reason)."""
    if row["stroke_outcome"] == "RIGHT":
        return None
    if not row.get("in_taxonomy"):
        return "CLASS_NAMED_FOR_A_STROKE_OUTSIDE_THE_TAXONOMY" if row["named"] else None
    if row["hitter_outcome"] == NOT_DETECTED:
        return "CONTACT_DETECTION"
    if row["hitter_outcome"] == "WRONG":
        return "HITTER_ATTRIBUTION_WRONG"
    if row["hitter_outcome"] == "NOT_ATTRIBUTED":
        return "HITTER_NOT_ATTRIBUTED"
    if row["stroke_outcome"] == "WRONG":
        return "WRONG_STROKE_ON_THE_RIGHT_HITTER"
    reason = str(row.get("abstention_reason") or "")
    return REASON_CAUSE.get(reason, "OTHER:%s" % reason if reason else "OTHER")


def factors(row: Dict[str, Any]) -> List[str]:
    """Everything recorded against this event: missing signals and the stages that refused it."""
    out = set()
    if row.get("stroke_outcome") == "RIGHT":
        return []
    for r in row.get("reasons") or []:
        r = str(r)
        if r.startswith("MISSING:"):
            out.add(SIGNAL_FACTOR.get(r.split(":", 1)[1].split(".")[0], "OTHER_SIGNAL"))
        elif r in REASON_CAUSE:
            out.add(REASON_CAUSE[r])
    if row.get("hitter_outcome") == NOT_DETECTED:
        out.add("CONTACT_DETECTION")
    if row.get("hitter_outcome") == "WRONG":
        out.add("HITTER_ATTRIBUTION_WRONG")
    out.discard("MISSING_EVIDENCE")
    return sorted(out)


# ------------------------------------------------------------------ 6. metrics
def headline(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The defined figures over eligible rows (see the module's METRICS)."""
    elig = [r for r in rows if r["eligible"]]
    inside = [r for r in elig if r["in_taxonomy"]]
    s = collections.Counter(r["stroke_outcome"] for r in inside)
    h = collections.Counter(r["hitter_outcome"] for r in elig)
    n = len(inside)
    named = n - s["ABSTAINED"]
    attributed = h["RIGHT"] + h["WRONG"]
    outside = [r for r in elig if not r["in_taxonomy"]]
    return {
        "eligible_events": len(elig), "N_eligible_in_taxonomy": n,
        "eligible_outside_taxonomy": len(outside),
        "named": named, "abstained": s["ABSTAINED"],
        "named_rate": _ratio(named, n), "abstention_rate": _ratio(s["ABSTAINED"], n),
        "right": s["RIGHT"], "wrong_on_right_hitter": s["WRONG"],
        "named_on_wrong_hitter": s["ON_WRONG_HITTER"],
        "named_without_a_hitter": s["NAMED_WITHOUT_A_HITTER"],
        "accuracy": _ratio(s["RIGHT"], n), "coverage": _ratio(named, n),
        "coverage_adjusted_accuracy": _ratio(s["RIGHT"], named),
        "stroke_accuracy_given_right_hitter": _ratio(s["RIGHT"], s["RIGHT"] + s["WRONG"]),
        "hitter": {"events": len(elig), "right": h["RIGHT"], "wrong": h["WRONG"],
                   "not_attributed": h["NOT_ATTRIBUTED"], "contact_not_detected": h[NOT_DETECTED],
                   "attributed": attributed, "attribution_rate": _ratio(attributed, len(elig)),
                   "wrong_hitter_rate": _ratio(h["WRONG"], attributed)},
        "outside_taxonomy": {"events": len(outside),
                             "named_a_class": sum(1 for r in outside if r["named"])}}


def per_class(rows: Sequence[Dict[str, Any]], labels: Sequence[str]) -> Dict[str, Any]:
    """Strict per-class precision, recall and F1, the strict confusion matrix, and the
    given-right-hitter confusion (the classifier alone)."""
    from src.eval import trajectory_scoring as TS
    elig = [r for r in rows if r["eligible"]]
    out = {}
    for c in labels:
        support = sum(1 for r in elig if r["in_taxonomy"] and r["stroke"] == c)
        tp = sum(1 for r in elig if r["in_taxonomy"] and r["stroke"] == c and
                 r["stroke_outcome"] == "RIGHT")
        fp = sum(1 for r in elig if r["named"] and r["pred_stroke"] == c and
                 not (r["stroke_outcome"] == "RIGHT" and r["stroke"] == c))
        fn = support - tp
        out[c] = {"support": support, "tp": tp, "fp": fp, "fn": fn,
                  "precision": _ratio(tp, tp + fp), "recall": _ratio(tp, support),
                  "f1": _ratio(2 * tp, 2 * tp + fp + fn) if support or fp else None}
    columns = list(labels) + ["ABSTAINED", "NOT_ON_THE_RIGHT_HITTER"]
    conf = {t: {c: 0 for c in columns} for t in list(labels) + [OUTSIDE]}
    for r in elig:
        t = r["stroke"] if r["in_taxonomy"] else OUTSIDE
        if not r["named"]:
            col = "ABSTAINED"
        elif r["hitter_outcome"] != "RIGHT":
            col = "NOT_ON_THE_RIGHT_HITTER"
        else:
            col = r["pred_stroke"] if r["pred_stroke"] in labels else "NOT_ON_THE_RIGHT_HITTER"
        conf[t][col] += 1
    given = [{"truth": r["stroke"], "pred": r["pred_stroke"] if r["named"] else UNKNOWN}
             for r in elig if r["in_taxonomy"] and r["hitter_outcome"] == "RIGHT"]
    return {"per_class": out, "confusion": conf, "confusion_columns": columns,
            "given_right_hitter": TS.stroke_metrics(given, labels)}


def rule_coverage(rows: Sequence[Dict[str, Any]], labels: Sequence[str]) -> Dict[str, Any]:
    """Per true class: what fired and why the rest abstained; per rule: where it fired."""
    elig = [r for r in rows if r["eligible"]]
    by_class = {}
    for c in list(labels) + [OUTSIDE]:
        rs = [r for r in elig if (r["stroke"] if r["in_taxonomy"] else OUTSIDE) == c]
        by_class[c] = {
            "events": len(rs), "named": sum(1 for r in rs if r["named"]),
            "credited": sum(1 for r in rs if r["stroke_outcome"] == "RIGHT"),
            "rules_fired": dict(sorted(collections.Counter(
                r["rule_id"] for r in rs if r["named"] and r["rule_id"]).items())),
            "abstention_reasons": dict(sorted(collections.Counter(
                r["abstention_reason"] for r in rs if not r["named"]).items()))}
    by_rule: Dict[str, Dict[str, Any]] = {}
    for r in elig:
        if not r["named"] or not r["rule_id"]:
            continue
        x = by_rule.setdefault(r["rule_id"], {"fired": 0, "credited": 0, "on_wrong_hitter": 0,
                                              "true_labels": {}})
        x["fired"] += 1
        x["credited"] += r["stroke_outcome"] == "RIGHT"
        x["on_wrong_hitter"] += r["hitter_outcome"] == "WRONG"
        t = r["stroke"] if r["in_taxonomy"] else OUTSIDE
        x["true_labels"][t] = x["true_labels"].get(t, 0) + 1
    for x in by_rule.values():
        x["precision"] = _ratio(x["credited"], x["fired"])
    return {"by_class": by_class, "by_rule": dict(sorted(by_rule.items()))}


def error_analysis(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Abstention reasons, causes, failure kinds, contributing factors and missing signals."""
    elig = [r for r in rows if r["eligible"]]
    missed = [r for r in elig if r["cause"]]
    missing: Dict[str, Dict[str, int]] = {}
    for r in missed:
        if r["named"]:
            continue
        for sig, why in r["missing_signals"].items():
            missing.setdefault(sig, {})
            missing[sig][why] = missing[sig].get(why, 0) + 1
    count = lambda xs: dict(sorted(collections.Counter(xs).items()))       # noqa: E731
    return {
        "abstention_reasons": count(r["abstention_reason"] for r in elig if not r["named"]),
        "causes": count(r["cause"] for r in missed),
        "failure_kinds": count(r["failure_kind"] or "UNCLASSIFIED" for r in missed),
        "contributing_factors": count(f for r in missed for f in r["factors"]),
        "missing_signals": {k: dict(sorted(v.items())) for k, v in sorted(missing.items())},
        "note": ("cause = the first stage that failed; factors = everything recorded against the "
                 "event. WRONG_STROKE_ON_THE_RIGHT_HITTER needs a person to review the evidence: "
                 "a rule limit, a wrong measurement and a wrong label all look alike here")}


def examples(rows: Sequence[Dict[str, Any]], k: int = EXAMPLES_PER_KIND) -> Dict[str, Any]:
    """A few events of each outcome with the rule, the evidence and the reason. Slots, no names."""
    kinds = collections.OrderedDict((
        ("CORRECT", lambda r: r["stroke_outcome"] == "RIGHT"),
        ("WRONG_STROKE_ON_THE_RIGHT_HITTER", lambda r: r["stroke_outcome"] == "WRONG"),
        ("NAMED_ON_THE_WRONG_HITTER", lambda r: r["stroke_outcome"] == "ON_WRONG_HITTER"),
        ("ABSTAINED", lambda r: r["stroke_outcome"] == "ABSTAINED" and r["in_taxonomy"]),
        ("OUTSIDE_TAXONOMY", lambda r: not r["in_taxonomy"])))
    ordered = sorted((r for r in rows if r["eligible"]),
                     key=lambda r: (str(r["session_id"]), int(r["frame"]) if _int(r["frame"]) else -1))
    out = {}
    for name, test in kinds.items():
        out[name] = [{
            "session_id": r["session_id"], "event_id": r["event_id"], "frame": r["frame"],
            "truth": {"hitter_slot": r["hitter_slot"], "hitter_track_id": r["hitter_track_id"],
                      "stroke": r["stroke"]},
            "prediction": {"hitter_track_id": r["pred_hitter"], "stroke": r["pred_stroke"],
                           "rule_id": r["rule_id"], "confidence": r["confidence"],
                           "confidence_meaning": r["confidence_meaning"],
                           "evidence_summary": r["evidence_summary"],
                           "abstention_reason": r["abstention_reason"],
                           "reasons": r["reasons"][:6]},
            "hitter_outcome": r["hitter_outcome"], "stroke_outcome": r["stroke_outcome"],
            "cause": r["cause"]} for r in ordered if test(r)][:k]
    return out


def grouped(rows: Sequence[Dict[str, Any]], key: str) -> Dict[str, Dict[str, Any]]:
    parts: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
    for r in rows:
        parts[str(r.get(key) or "NOT_RECORDED")].append(r)
    keep = ("N_eligible_in_taxonomy", "named", "accuracy", "coverage",
            "coverage_adjusted_accuracy", "stroke_accuracy_given_right_hitter", "abstention_rate")
    out = {}
    for value, part in sorted(parts.items()):
        h = headline(part)
        out[value] = {**{k: h[k] for k in keep}, "wrong_hitter_rate": h["hitter"]["wrong_hitter_rate"],
                      "eligible_events": h["eligible_events"]}
    return out


def match_intervals(rows: Sequence[Dict[str, Any]], iterations: int = BOOTSTRAP_ITERATIONS,
                    seed: int = BOOTSTRAP_SEED, alpha: float = 0.05) -> Dict[str, Any]:
    """Percentile bootstrap over whole matches (the project's convention: the unit of
    resampling is the cluster, never the event). None with fewer than two matches."""
    per: Dict[str, Dict[str, int]] = {}
    for r in rows:
        if r["eligible"] and r["in_taxonomy"]:
            m = per.setdefault(str(r["match_id"]), {"n": 0, "named": 0, "right": 0})
            m["n"] += 1
            m["named"] += bool(r["named"])
            m["right"] += r["stroke_outcome"] == "RIGHT"
    out = {"resampling_unit": "MATCH", "matches": len(per), "iterations": iterations,
           "seed": seed, "level": 1 - alpha}
    if len(per) < 2:
        return {**out, "state": "NOT_ENOUGH_MATCHES", "intervals": None}
    rng, keys = random.Random(seed), sorted(per)
    samples: Dict[str, List[float]] = {"accuracy": [], "coverage": [],
                                       "coverage_adjusted_accuracy": []}
    for _ in range(int(iterations)):
        drawn = [per[rng.choice(keys)] for _ in keys]
        n, named, right = (sum(d[k] for d in drawn) for k in ("n", "named", "right"))
        samples["accuracy"].append(right / float(n))
        samples["coverage"].append(named / float(n))
        if named:
            samples["coverage_adjusted_accuracy"].append(right / float(named))

    def bounds(values: List[float]) -> Optional[List[float]]:
        if not values:
            return None
        s = sorted(values)
        return [round(s[int(alpha / 2 * len(s))], 4),
                round(s[min(len(s) - 1, int((1 - alpha / 2) * len(s)))], 4)]
    return {**out, "state": "ESTIMATED", "intervals": {k: bounds(v) for k, v in samples.items()}}


def score(rows: Sequence[Dict[str, Any]], labels: Sequence[str], candidate: str = "RULE_BASED"
          ) -> Dict[str, Any]:
    """Every figure the brief names, from paired rows. Excluded rows are counted, never scored."""
    keys = [(r["session_id"], r["event_id"]) for r in rows]
    if len(keys) != len(set(keys)):
        raise Refused("EVENT_ROW_REPEATED")
    excluded = [r for r in rows if not r["eligible"]]
    first = collections.Counter(r["exclusion_reasons"][0].split(":")[0] for r in excluded)
    every = collections.Counter(x.split(":")[0] for r in excluded for x in r["exclusion_reasons"])
    return {
        "version": VERSION, "candidate": candidate,
        "evidence_class": "REAL_ELIGIBLE_ANNOTATED_FOOTAGE",
        "confidence_meaning": "RULE_EVIDENCE_STRENGTH_NOT_A_PROBABILITY"
        if candidate == "RULE_BASED" else "MODEL_SCORE_NOT_CALIBRATED",
        "definitions": DEFINITIONS, "headline": headline(rows),
        "intervals": match_intervals(rows),
        "classes": per_class(rows, labels), "rule_coverage": rule_coverage(rows, labels),
        "error_analysis": error_analysis(rows), "examples": examples(rows),
        "by_match": grouped([r for r in rows if r["eligible"]], "match_id"),
        "by_player": grouped([r for r in rows if r["eligible"]], "player_key"),
        "by_camera_view": grouped([r for r in rows if r["eligible"]], "camera_view"),
        "by_condition": grouped([r for r in rows if r["eligible"]], "condition"),
        # an AI-proposed contact frame came from the detector: contact recall on those is biased
        "by_label_origin": grouped([r for r in rows if r["eligible"]], "origin"),
        "excluded": {"events": len(excluded), "by_first_reason": dict(sorted(first.items())),
                     "by_any_reason": dict(sorted(every.items())),
                     "classifier_named_a_class_on": sum(1 for r in excluded if r["named"]),
                     "note": "outside every denominator; the classifier's output on them is "
                             "context only"}}


def compare(rows_by_candidate: Dict[str, Sequence[Dict[str, Any]]], labels: Sequence[str]
            ) -> Dict[str, Any]:
    """Candidates side by side, only on the same eligible events and the same truth."""
    def key(rows):
        return sorted((r["session_id"], r["event_id"], r["stroke"], r["hitter_track_id"])
                      for r in rows if r["eligible"])
    names = sorted(rows_by_candidate)
    if len({json.dumps(key(rows_by_candidate[n]), default=str) for n in names}) != 1:
        raise Refused("CANDIDATES_SCORED_ON_DIFFERENT_EVENTS_OR_TRUTH")
    heads = {n: headline(rows_by_candidate[n]) for n in names}
    idx = {n: {(r["session_id"], r["event_id"]): r for r in rows_by_candidate[n] if r["eligible"]}
           for n in names}
    both = [k for k in idx[names[0]] if all(idx[n][k]["named"] for n in names)]
    agree = sum(1 for k in both if len({idx[n][k]["pred_stroke"] for n in names}) == 1)
    return {"candidates": names, "same_events": True,
            "headline": {n: {x: heads[n][x] for x in ("N_eligible_in_taxonomy", "named",
                                                       "coverage", "abstention_rate", "accuracy",
                                                       "coverage_adjusted_accuracy")}
                         for n in names},
            "named_by_all": len(both), "same_class_where_all_named": agree}


# ------------------------------------------------------------------ the whole run
def load_export_files(folder: str) -> Dict[str, Any]:
    """{manifest, records, problems} of one annotation export, read as files. Checked here: the
    schema; the sha256 of records.jsonl, records.csv and adjudicated.jsonl against the export's
    manifest; and that adjudicated.jsonl holds exactly the VERIFIED records of records.jsonl. The
    app's per-record validation and its CSV-equals-JSONL check are the app's (run there)."""
    manifest = _load(os.path.join(folder, EXPORT_MANIFEST))
    if not isinstance(manifest, dict):
        return {"manifest": {}, "records": [], "problems": ["EXPORT_MANIFEST_UNREADABLE"]}
    problems = [] if manifest.get("schema") == EXPORT_SCHEMA else ["EXPORT_SCHEMA"]
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    raw: Dict[str, bytes] = {}
    for name in EXPORT_FILES:
        try:
            with open(os.path.join(folder, name), "rb") as fh:
                raw[name] = fh.read()
        except OSError:
            problems.append("EXPORT_FILE_MISSING:%s" % name)
            continue
        listed = files.get(name) if isinstance(files.get(name), dict) else {}
        if hashlib.sha256(raw[name]).hexdigest() != listed.get("sha256"):
            problems.append("HASH_MISMATCH:%s" % name)

    def rows(name: str) -> List[Any]:
        try:
            return [json.loads(x) for x in raw.get(name, b"").decode("utf-8").splitlines()
                    if x.strip()]
        except ValueError:
            problems.append("EXPORT_FILE_UNREADABLE:%s" % name)
            return []
    records, adjudicated = rows("records.jsonl"), rows(ADJUDICATED_FILE)
    if not all(isinstance(r, dict) for r in records):
        problems.append("EXPORT_RECORD_NOT_AN_OBJECT")
        records = [r for r in records if isinstance(r, dict)]
    if ADJUDICATED_FILE in raw and adjudicated != [r for r in records
                                                   if r.get("status") == "VERIFIED"]:
        problems.append("PARTITION_CONTENT_WRONG:%s" % ADJUDICATED_FILE)
    return {"manifest": manifest, "records": records, "problems": problems}


def _result_loader(session: Dict[str, Any], freeze: Dict[str, Any]) -> bytes:
    """The stored result of the gated route for this session, as bytes (its sha256 is pinned)."""
    ref = freeze["dataset"]["results"][session["session_id"]]
    with open(os.path.join(ROOT, ref["path"]), "rb") as fh:
        return fh.read()


def _records_clear(sha256: str) -> bool:
    """The records' answer alone (video_eligibility_service.records_clear never opens a video)."""
    from streamlit_app.services import video_eligibility_service as VE
    return VE.records_clear(sha256, USE)


def run(paths: Optional[Dict[str, str]] = None, *,
        video_status: Optional[Callable[[], Dict[str, Any]]] = None,
        holders: Optional[Callable[[], Dict[str, List[str]]]] = None,
        model_status: Optional[Callable[[], Dict[str, Any]]] = None,
        records_clear: Optional[Callable[[str], bool]] = None,
        load_export: Optional[Callable[..., Dict[str, Any]]] = None,
        load_result: Optional[Callable[..., bytes]] = None,
        current: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The evaluation, in the order the module describes. Returns the status document."""
    if (paths or {}).get("export"):
        # an operator-named export is for the readiness check only: scoring reads the pinned one
        raise Refused("THE_RUN_READS_ONLY_THE_EXPORT_THE_FREEZE_RECORD_NAMES")
    p = _paths(paths)
    ready = readiness(paths, video_status=video_status, holders=holders, model_status=model_status)
    base = {"version": VERSION, "readiness": ready, "metrics": None, "footage_accessed": False,
            "labels_read": False, "results_read": 0}
    if ready["verdict"] != READY:
        return {**base, "status": BLOCKED, "blockers": ready["blockers"]}
    freeze, manifest = _load(p["freeze"]), _load(p["manifest"])
    problems = freeze_problems(freeze, current or freeze_values(paths))
    problems += ["SPLIT_LEAK:%s" % x for x in split_problems(manifest)]
    if problems:
        return {**base, "status": INVALID, "reasons": problems}
    sessions = [s for s in manifest["sessions"] if s.get("partition") == HELDOUT]
    clear = records_clear or _records_clear
    refused = ["VIDEO_NOT_CLEARED_FOR_EVALUATION:%s" % s["video_sha256"][:12] for s in sessions
               if not clear(s["video_sha256"])]
    if refused:
        return {**base, "status": BLOCKED, "blockers": refused}
    tax_doc = _load(p["taxonomy"])
    tax_doc = tax_doc if isinstance(tax_doc, dict) else {}
    labels = list(freeze["taxonomy"]["labels"])
    exp = (load_export or (lambda: load_export_files(_export_dir(p, freeze))))()
    base["labels_read"] = True
    bad = list(exp.get("problems") or [])
    if exp.get("manifest", {}).get("synthetic") is not False:
        bad.append("EXPORT_IS_NOT_HUMAN_ANNOTATION")
    adjudicated = ((exp.get("manifest") or {}).get("files") or {}).get(
        "adjudicated.jsonl", {}).get("sha256")
    records_sha = ((exp.get("manifest") or {}).get("files") or {}).get(
        "records.jsonl", {}).get("sha256")
    if records_sha != freeze["dataset"]["export_records_sha256"]:
        bad.append("EXPORT_IS_NOT_THE_FROZEN_ONE")
    bad += ["ADJUDICATED_LABELS_DIFFER_FROM_MANIFEST:%s" % s["session_id"] for s in sessions
            if (s.get("label_files") or {}).get("adjudicated_sha256") != adjudicated]
    if bad:
        return {**base, "status": INVALID, "reasons": sorted(set(bad))}
    tol = freeze["protocol"]["pairing_tolerance_frames"]
    rows, extra, per_session = [], {}, {}
    for s in sessions:
        raw = (load_result or _result_loader)(s, freeze)
        base["results_read"] += 1
        if hashlib.sha256(raw).hexdigest() != freeze["dataset"]["results"][s["session_id"]]["sha256"]:
            return {**base, "status": INVALID, "reasons": ["RESULT_IS_NOT_THE_FROZEN_ONE:%s"
                                                           % s["session_id"]]}
        result = json.loads(raw.decode("utf-8"))
        why = result_problems(result, s["video_sha256"], freeze)
        if why:
            return {**base, "status": INVALID, "reasons": ["%s:%s" % (w, s["session_id"])
                                                           for w in why]}
        try:
            events = truth_events(exp["records"], s, labels, tax_doc.get("id"),
                                  tax_doc.get("version"))
            got, more = pair(events, result[CANDIDATES["RULE_BASED"]]["records"], tol)
        except Refused as exc:
            return {**base, "status": INVALID, "reasons": [str(exc)]}
        rows += got
        extra[s["session_id"]] = {"extra_detections": len(more),
                                  "named": sum(1 for x in more if x["named"])}
        per_session[s["session_id"]] = {"events": len(got),
                                        "eligible": sum(1 for r in got if r["eligible"])}
    held = {str(s["video_sha256"]) for s in sessions}
    metrics = score(rows, labels)
    return {**base, "status": EVALUATED, "metrics": metrics, "rows": rows,
            "extra_detections": extra, "sessions": per_session,
            "export_records_for_other_videos": sum(
                1 for r in exp["records"] if str(r.get("video_sha256")) not in held),
            "protocol": {"pairing_tolerance_frames": tol, "thresholds": "FROZEN",
                         "split": "HELDOUT sessions only; no tuning on them",
                         "post_contact_evidence": "the rules read up to 15 frames after the "
                         "contact and the next contact (at most 3 s later): an offline "
                         "classifier, never fed a label"}}


def status_folder(label: str, paths: Optional[Dict[str, str]] = None) -> str:
    """status_root/LABEL, refused when the label is not a simple name or the folder exists, so an
    earlier run's record is never overwritten. Ask before running, and again before writing."""
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$", label or ""):
        raise Refused("LABEL_NOT_A_SIMPLE_NAME")
    folder = os.path.join(_paths(paths)["status_root"], label)
    if os.path.exists(folder):
        raise Refused("STATUS_FOLDER_EXISTS:%s" % label)
    return folder


def write_status(doc: Dict[str, Any], label: str, paths: Optional[Dict[str, str]] = None) -> str:
    """Save the run under status_root/LABEL/ (a new folder; an existing one is refused)."""
    folder = status_folder(label, paths)
    os.makedirs(folder)
    status = {k: v for k, v in doc.items() if k != "rows"}
    with open(os.path.join(folder, "evaluation_status.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(status, fh, indent=1, default=str)
        fh.write("\n")
    if doc.get("rows"):
        with open(os.path.join(folder, "events.jsonl"), "w", encoding="utf-8", newline="\n") as fh:
            for r in doc["rows"]:
                fh.write(json.dumps(r, default=str) + "\n")
    return folder
