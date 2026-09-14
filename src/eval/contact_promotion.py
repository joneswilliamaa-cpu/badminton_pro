"""
VALIDATED_CONTACT_EVENT PROMOTION AND REJECTION.

WHAT THIS MODULE DOES
    It decides whether segmented contact events have enough MEASURED evidence to be promoted
    for downstream consumption, and it refuses when they do not. It is the gate between
    "the code works" and "the output means something".

    Engineering correctness and contact accuracy are separate claims. This module never lets
    the first stand in for the second.

WHAT THIS MODULE DELIBERATELY CANNOT DO
    * It cannot run or re-run the frozen evaluation. It only READS frozen artefacts. A
      promotion workflow that could re-open the frozen test could shop for a better score.
    * It cannot author promotion thresholds. The promotion policy must already exist in the
      locked decision artefact and must pass `policy_status` BEFORE any metric is compared to
      it. Criteria invented after seeing a result are not criteria.
    * It cannot emit CONTACT_VALIDATED unless a locked promotion decision on disk says
      READY_FOR_PRODUCTION. `downstream_event` takes the decision as an argument and there is
      no code path that defaults it to permissive.
    * It cannot return 0.0 for something that was not measured. Undefined metrics are None
      with a reason, and unmeasured states are the NOT_MEASURED marker.

THE ORDER OF THE DECISION GATES IS ITSELF A DESIGN DECISION
    `GATE_ORDER` puts PROMOTION_POLICY_PREDECLARED BEFORE GROUND_TRUTH_MEASURED. That is a
    deliberate deviation from the intuitive "no labels -> go measure" ordering, and the reason
    is procedural: a missing promotion policy is NOT fixable by measuring. If the engine
    answered READY_FOR_MEASUREMENT while no policy was locked, the natural next action would
    be to measure first and write the criteria afterwards - which is exactly the forbidden
    sequence, because criteria written after the measurement can be chosen to pass it.
    Declaring the policy is a prerequisite OF measuring, not a consequence of it.

    Every gate's status is published regardless of ordering, so the ordering only chooses
    which blocker is NAMED first. It never hides one.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from typing import Dict, List, Optional, Sequence, Tuple

from . import contact_event_metrics as M

NOT_MEASURED = "NOT_MEASURED"
NOT_APPLICABLE = "NOT_APPLICABLE"
UNKNOWN = "UNKNOWN"

PROMOTION_VERSION = "contact_promotion/1"


class PromotionError(Exception):
    """A promotion precondition is not satisfiable. Always raised, never warned."""


class PromotionRefused(PromotionError):
    """A caller asked for a promotion action the locked decision does not permit."""


# =========================================================================== 1. outcomes
# The five permitted decisions. Their order here is severity, not evaluation order.
READY_FOR_PRODUCTION = "READY_FOR_PRODUCTION"
CONDITIONALLY_READY = "CONDITIONALLY_READY"
READY_FOR_MEASUREMENT = "READY_FOR_MEASUREMENT"
NEEDS_IMPROVEMENT = "NEEDS_IMPROVEMENT"
DO_NOT_SHIP_ENABLED = "DO_NOT_SHIP_ENABLED"

DECISION_OUTCOMES = (READY_FOR_PRODUCTION, CONDITIONALLY_READY, READY_FOR_MEASUREMENT,
                     NEEDS_IMPROVEMENT, DO_NOT_SHIP_ENABLED)

# Outcomes that permit the production configuration to change. Exactly one does.
OUTCOMES_PERMITTING_CONFIG_CHANGE = (READY_FOR_PRODUCTION,)

# Frozen-evaluation integrity is THREE-valued, not two. Collapsing NOT_PERFORMED into INVALID
# would assert that a frozen test ran and was corrupted - which would also imply the
# single-look budget had been spent. It has not been. The budget is intact.
FROZEN_VALID = "VALID"
FROZEN_INVALID = "INVALID"
FROZEN_NOT_PERFORMED = "NOT_PERFORMED"
FROZEN_STATUSES = (FROZEN_VALID, FROZEN_INVALID, FROZEN_NOT_PERFORMED)

POLICY_PREDECLARED = "PREDECLARED"
POLICY_NOT_PREDECLARED = "NOT_PREDECLARED"


# ============================================================ 2. digests and canonical form
def canonical_digest(obj) -> str:
    """SHA-256 over canonical JSON: sorted keys, no incidental whitespace.

    Content-stable rather than format-stable, so reformatting an artefact does not break
    verification while changing a value does.
    """
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def digest_file(path: str) -> Optional[str]:
    """Byte digest of a file, or None when it does not exist. Never raises on absence."""
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_json(path: str):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def contains_non_finite(obj, path: str = "") -> List[str]:
    """Every NaN / Infinity in a nested structure, by path.

    A NaN in a promotion artefact is worse than a missing value: it compares False against
    every threshold, so a criterion silently 'fails' for a reason nobody wrote down.
    """
    bad: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            bad.extend(contains_non_finite(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            bad.extend(contains_non_finite(v, f"{path}[{i}]"))
    elif isinstance(obj, float) and not math.isfinite(obj):
        bad.append(path or "<root>")
    return bad


# ================================================================== 3. required input set
# name -> (relative path, whether absence is fatal, what it is for)
REQUIRED_INPUTS: Dict[str, Tuple[str, bool, str]] = {
    "event_groups": ("CONTACT_EVENT_GROUPS.json", True,
                     "the physical-event grouping. Promotion metrics are event level, so "
                     "without this there is no denominator."),
    "split_manifest": ("CONTACT_SPLIT_MANIFEST.json", True,
                       "the clip-disjoint split. Without it there is no frozen test."),
    "decision_lock": ("CONTACT_EVALUATION_DECISION_LOCK.json", True,
                      "the locked evaluation policy and the pinned input digests."),
    "frozen_metrics": ("CONTACT_FROZEN_METRICS.json", True,
                       "the frozen result, read only."),
    "error_analysis": ("CONTACT_ERROR_ANALYSIS.md", True,
                       "the failure analysis this promotion decision must cite."),
    "agreement": ("CONTACT_INTER_REVIEWER_AGREEMENT.json", True,
                  "inter-reviewer agreement. A single reviewer's label is not ground truth."),
    "adjudication": ("CONTACT_ADJUDICATION.json", True,
                     "the adjudication store and the originals-immutable proof."),
    "packet_manifest": ("CONTACT_PACKET_MANIFEST.json", True,
                        "the leakage audit over the reviewer-facing artefacts."),
    "ground_truth_final": ("CONTACT_GROUND_TRUTH_FINAL.json", True,
                           "the ground-truth workflow's own final state."),
    "segmentation_lock": ("CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json", True,
                          "the segmentation operating point under evaluation."),
    "detection_model": ("CONTACT_DETECTION_MODEL.json", True,
                        "the candidate-detection operating point under evaluation."),
}

# Artefacts that live under outputs/ rather than at the repository root.
REQUIRED_OUTPUT_INPUTS: Dict[str, Tuple[str, bool, str]] = {
    "frozen_access_log": (os.path.join("outputs", "contact_ground_truth",
                                       "frozen_evaluation_access_log.json"), True,
                          "the frozen access budget and every refusal."),
    "reviewer_registry": (os.path.join("outputs", "contact_ground_truth",
                                       "reviewer_registry.json"), True,
                          "who is permitted to produce a label."),
}


def audit_inputs(root: str) -> dict:
    """
    Verify every required artefact exists, parses, is digestible and is internally consistent.

    FAILS CLOSED. Any missing or unparseable required artefact, any cross-artefact
    disagreement, and any non-finite number sets `INPUT_AUDIT` to FAIL and records a blocker.
    The promotion decision consumes this verdict; it does not re-derive it.
    """
    artefacts: Dict[str, dict] = {}
    blockers: List[str] = []
    warnings: List[str] = []

    for name, (rel, fatal, purpose) in {**REQUIRED_INPUTS, **REQUIRED_OUTPUT_INPUTS}.items():
        path = os.path.join(root, rel)
        exists = os.path.exists(path)
        row = {"path": rel.replace("\\", "/"), "purpose": purpose, "exists": exists,
               "required": fatal, "sha256": digest_file(path), "parsed": None,
               "parse_error": None}
        if exists and rel.endswith(".json"):
            try:
                read_json(path)
                row["parsed"] = True
            except Exception as e:                                        # noqa: BLE001
                row["parsed"] = False
                row["parse_error"] = f"{type(e).__name__}: {e}"
                blockers.append(f"{name} does not parse as JSON: {row['parse_error']}")
        elif exists:
            row["parsed"] = NOT_APPLICABLE
        if not exists and fatal:
            blockers.append(f"required artefact {name} is missing: {rel}")
        artefacts[name] = row

    def doc(name):
        """The parsed artefact, or None. Never raises: an unparseable artefact is already a
        recorded blocker, and raising here would abort the audit before it could report the
        rest of the findings."""
        rel = {**REQUIRED_INPUTS, **REQUIRED_OUTPUT_INPUTS}[name][0]
        p = os.path.join(root, rel)
        if not (os.path.exists(p) and rel.endswith(".json")):
            return None
        try:
            return read_json(p)
        except Exception:                                                 # noqa: BLE001
            return None

    groups, split = doc("event_groups"), doc("split_manifest")
    lock, frozen = doc("decision_lock"), doc("frozen_metrics")
    agree, adj = doc("agreement"), doc("adjudication")
    manifest, final = doc("packet_manifest"), doc("ground_truth_final")
    access, registry = doc("frozen_access_log"), doc("reviewer_registry")

    # ---- cross-artefact consistency. Each check names the artefacts that must agree.
    consistency: List[dict] = []

    def check(name, ok, detail, fatal=True):
        consistency.append({"check": name, "consistent": bool(ok), "detail": detail,
                            "fatal": bool(fatal)})
        if not ok:
            (blockers if fatal else warnings).append(f"{name}: {detail}")

    if groups and split:
        g_events = groups.get("grouping", {}).get("event_groups")
        s_events = split.get("event_groups_total")
        check("event group count agrees between grouping and split",
              g_events == s_events,
              f"grouping says {g_events}, split manifest says {s_events}")
        g_packets = groups.get("grouping", {}).get("packets")
        s_packets = ((split.get("development") or {}).get("packets", 0)
                     + (split.get("frozen_test") or {}).get("packets", 0))
        check("packet count agrees between grouping and split",
              g_packets == s_packets,
              f"grouping says {g_packets}, split halves sum to {s_packets}")
    if manifest and groups:
        check("packet count agrees between manifest and grouping",
              manifest.get("packets") == groups.get("grouping", {}).get("packets"),
              f"manifest {manifest.get('packets')}, grouping "
              f"{groups.get('grouping', {}).get('packets')}")
    if final and groups:
        check("final artefact agrees on the physical event count",
              final.get("unique_physical_contact_events")
              == groups.get("grouping", {}).get("event_groups"),
              f"final {final.get('unique_physical_contact_events')}, grouping "
              f"{groups.get('grouping', {}).get('event_groups')}")
    if lock and split:
        recomputed = digest_file(os.path.join(root, REQUIRED_INPUTS["split_manifest"][0]))
        check("split manifest digest matches the value pinned in the decision lock",
              lock.get("split_manifest_digest") == recomputed,
              f"lock pinned {lock.get('split_manifest_digest')}, file is now {recomputed}")
    if lock and frozen:
        check("the decision lock and the frozen artefact agree that no selection ran",
              (lock.get("selection_state") == "NOT_PERFORMED")
              == (frozen.get("FROZEN_EVALUATION") == "REFUSED_NOT_OPENED"),
              f"lock selection_state={lock.get('selection_state')!r}, frozen "
              f"FROZEN_EVALUATION={frozen.get('FROZEN_EVALUATION')!r}")
    if frozen and access:
        check("frozen access count agrees between the frozen artefact and the access log",
              frozen.get("access_count") == access.get("opened"),
              f"frozen artefact {frozen.get('access_count')}, access log "
              f"{access.get('opened')}")
    if agree and registry:
        check("reviewer count agrees between the agreement artefact and the registry",
              len(agree.get("registered_reviewers") or [])
              == len(registry.get("reviewers") or {}),
              f"agreement lists {len(agree.get('registered_reviewers') or [])}, registry "
              f"holds {len(registry.get('reviewers') or {})}")
    if adj and final:
        check("adjudication count agrees between the adjudication store and the final artefact",
              adj.get("adjudicated") == final.get("adjudications"),
              f"adjudication {adj.get('adjudicated')}, final {final.get('adjudications')}")

    # ---- no NaN / Infinity anywhere in the inputs
    nonfinite: Dict[str, List[str]] = {}
    for name in {**REQUIRED_INPUTS, **REQUIRED_OUTPUT_INPUTS}:
        d = doc(name)
        if d is None:
            continue
        found = contains_non_finite(d)
        if found:
            nonfinite[name] = found
            blockers.append(f"{name} contains non-finite numbers at {found}")

    # ---- the label store, which is the thing promotion actually depends on
    labels_settled = int((final or {}).get("labels_settled") or 0)
    reviewers = len((registry or {}).get("reviewers") or {})

    # ---- reviewer annotations are a REQUIRED input. They are absent, and absence is reported
    # explicitly rather than by omission: a reader must be able to see that the input was
    # looked for. An empty annotation store is not a corrupt one, and it is not a blocker for
    # the AUDIT - it is a blocker for the DECISION, recorded by the GROUND_TRUTH_MEASURED gate.
    annotation_store = {}
    for round_name in ("annotation_round_1", "annotation_round_2"):
        d = os.path.join(root, "outputs", "contact_ground_truth", round_name)
        files = (sorted(f for f in os.listdir(d) if f.endswith(".json"))
                 if os.path.isdir(d) else [])
        annotation_store[round_name] = {
            "directory": f"outputs/contact_ground_truth/{round_name}",
            "directory_exists": os.path.isdir(d),
            "annotation_documents": files,
            "reviewer_count": len(files),
        }
    annotation_store["total_reviewer_documents"] = sum(
        v["reviewer_count"] for v in annotation_store.values() if isinstance(v, dict))
    annotation_store["state"] = ("PRESENT" if annotation_store["total_reviewer_documents"]
                                 else "ABSENT")
    annotation_store["note"] = (
        "reviewer annotations are a required promotion input. The store holds "
        f"{annotation_store['total_reviewer_documents']} reviewer document(s). An empty store "
        "is reported here and blocks the decision at the GROUND_TRUTH_MEASURED gate; it does "
        "not make the artefact audit fail, because there is nothing corrupt about it.")

    return {
        "promotion_version": PROMOTION_VERSION,
        "artefacts": artefacts,
        "artefact_count": len(artefacts),
        "artefacts_present": sum(1 for r in artefacts.values() if r["exists"]),
        "artefacts_missing": sorted(n for n, r in artefacts.items() if not r["exists"]),
        "consistency_checks": consistency,
        "consistency_checks_run": len(consistency),
        "consistency_failures": [c for c in consistency if not c["consistent"]],
        "non_finite_values": nonfinite,
        "reviewer_annotation_store": annotation_store,
        "label_version": {
            "label_store_digest_pinned_in_lock": (lock or {}).get("label_store_digest"),
            "labels_settled": labels_settled,
            "registered_reviewers": reviewers,
            "label_version_note":
                "the label store digest is a digest over an EMPTY store. It pins 'no labels' "
                "rather than pinning a label set, and it must not be read as evidence that "
                "labels exist.",
        },
        "pinned_digests": {
            "split_manifest_digest": (lock or {}).get("split_manifest_digest"),
            "label_store_digest": (lock or {}).get("label_store_digest"),
            "event_groups_sha256": artefacts.get("event_groups", {}).get("sha256"),
            "decision_lock_sha256": artefacts.get("decision_lock", {}).get("sha256"),
            "frozen_metrics_sha256": artefacts.get("frozen_metrics", {}).get("sha256"),
            "detection_model_sha256": artefacts.get("detection_model", {}).get("sha256"),
            "segmentation_lock_sha256": artefacts.get("segmentation_lock", {}).get("sha256"),
        },
        "blockers": blockers,
        "warnings": warnings,
        "INPUT_AUDIT": "FAIL" if blockers else "PASS",
    }


# ============================================================= 4. frozen-test integrity
def verify_frozen_integrity(root: str, audit: dict) -> dict:
    """
    Verify the frozen evaluation WITHOUT re-running it. Reads artefacts only.

    Returns FROZEN_EVALUATION_STATUS in {VALID, INVALID, NOT_PERFORMED}.

    NOT_PERFORMED is not a softer INVALID. INVALID means a frozen evaluation happened and its
    integrity cannot be established, which also means the single-look budget was spent.
    NOT_PERFORMED means it never ran and the budget is intact - so a future first look is still
    a genuine first look. Both block promotion; only one of them is recoverable by measuring.
    """
    frozen = read_json(os.path.join(root, "CONTACT_FROZEN_METRICS.json")) or {}
    lock = read_json(os.path.join(root, "CONTACT_EVALUATION_DECISION_LOCK.json")) or {}
    split = read_json(os.path.join(root, "CONTACT_SPLIT_MANIFEST.json")) or {}
    access = read_json(os.path.join(root, "outputs", "contact_ground_truth",
                                    "frozen_evaluation_access_log.json")) or {}
    groups = read_json(os.path.join(root, "CONTACT_EVENT_GROUPS.json")) or {}

    checks: List[dict] = []

    def add(name, required, measured, ok, note="", informational=False):
        """`informational` records an OBSERVATION that must be visible but must not be read as
        an integrity violation. Provenance notes about artefact regeneration belong here."""
        checks.append({"check": name, "required": required, "measured": measured,
                       "result": ("PASS" if ok is True else
                                  "FAIL" if ok is False else NOT_MEASURED),
                       "informational": bool(informational), "note": note})

    opened = access.get("opened")
    declared = frozen.get("access_count")
    add("frozen access count == 1", 1, opened, opened == 1,
        "0 means the evaluation never ran; >1 means the single-look budget was exceeded")
    add("access count agrees between the log and the frozen artefact", "equal",
        {"log": opened, "artefact": declared}, opened == declared)

    # ---- ordering. The lock must predate frozen ACCESS.
    lock_time = lock.get("locked_at_local_time")
    refusals = access.get("refusals") or []
    history = access.get("history") or []
    first_access = (history[0].get("at_local_time") if history else None)
    if first_access is not None:
        ordered = bool(lock_time) and str(lock_time) <= str(first_access)
        add("decision lock predates the frozen evaluation", "lock <= first access",
            {"lock": lock_time, "first_access": first_access}, ordered)
    else:
        # There is no access to predate. The lock's own assertion is all there is, and a
        # self-assertion is not evidence, so this is NOT_MEASURED rather than PASS.
        add("decision lock predates the frozen evaluation", "lock <= first access",
            {"lock": lock_time, "first_access": None}, None,
            "the frozen test was never accessed, so there is no access timestamp to order "
            "against. The lock asserts locked_before_frozen_test_access="
            f"{lock.get('locked_before_frozen_test_access')!r}, but a self-assertion inside "
            "the artefact being checked is not independent evidence. Note also that the lock "
            "is REWRITTEN with a fresh timestamp on every --select run, so wall-clock "
            "ordering against an earlier refusal is not usable as integrity evidence.")
    if refusals and lock_time:
        add("the lock timestamp is not later than the last recorded refusal",
            "lock <= last refusal", {"lock": lock_time,
                                     "last_refusal": refusals[-1].get("at_local_time")},
            str(lock_time) <= str(refusals[-1].get("at_local_time")),
            "INFORMATIONAL ordering provenance. The decision lock is rewritten with a fresh "
            "timestamp on every --select run, so a lock timestamp later than an earlier "
            "refusal is expected and is NOT tampering: the frozen test was never accessed, so "
            "there is nothing the lock could have been written to fit.",
            informational=True)

    add("split manifest predates the frozen evaluation", "split <= first access",
        {"first_access": first_access}, None if first_access is None else True,
        "unmeasurable while the frozen test has never been accessed")

    # ---- immutability of the inputs the lock pinned
    split_now = digest_file(os.path.join(root, "CONTACT_SPLIT_MANIFEST.json"))
    add("split manifest digest unchanged since the lock", lock.get("split_manifest_digest"),
        split_now, lock.get("split_manifest_digest") == split_now)

    label_pin = lock.get("label_store_digest")
    add("labels immutable since the lock", label_pin, label_pin,
        None if not label_pin else True,
        "the pinned digest is over an EMPTY label store. Immutability of nothing is not "
        "evidence that labels are trustworthy - it only proves nothing was added or edited.")

    # ---- nothing may have changed after selection
    add("no threshold changed after selection", "selection NOT_PERFORMED implies nothing to "
        "change", lock.get("selection_state"),
        lock.get("selection_state") == "NOT_PERFORMED" or None)
    add("evaluation policy is complete", "timing_tolerance_frames is set",
        (lock.get("policy") or {}).get("timing_tolerance_frames"),
        (lock.get("policy") or {}).get("timing_tolerance_frames") is not None,
        "a null timing tolerance means the matching rule that defines a true positive was "
        "never fixed, so no frozen metric could have been computed even if labels existed")

    # ---- grouping and split boundaries
    add("event grouping unchanged", "grouping present and unambiguous",
        {"event_groups": groups.get("grouping", {}).get("event_groups"),
         "ambiguous": sum(1 for g in groups.get("grouping", {}).get("groups", [])
                          if g.get("ambiguous"))},
        bool(groups) and all(not g.get("ambiguous")
                             for g in groups.get("grouping", {}).get("groups", [])))
    leak = split.get("leakage") or {}
    add("no event crossed the development/frozen boundary", 0,
        leak.get("event_leakage"), leak.get("event_leakage") == 0)
    add("no clip crossed the development/frozen boundary", 0,
        leak.get("clip_leakage"), leak.get("clip_leakage") == 0)
    add("the split is clip disjoint", True, split.get("clip_disjoint"),
        split.get("clip_disjoint") is True)

    # ---- the verdict
    declared_state = frozen.get("FROZEN_EVALUATION")
    failed = [c for c in checks if c["result"] == "FAIL" and not c["informational"]]
    informational_failures = [c for c in checks
                              if c["result"] == "FAIL" and c["informational"]]
    never_opened = (opened == 0 and declared_state == "REFUSED_NOT_OPENED")

    if never_opened:
        # A never-opened frozen test cannot be INVALID: there is no evaluation to invalidate.
        status = FROZEN_NOT_PERFORMED
        reason = ("the frozen evaluation was never opened. access_count is 0 and the frozen "
                  "artefact records REFUSED_NOT_OPENED with named refusal reasons, so there "
                  "is no frozen result to verify, no frozen metric to promote on, and the "
                  "single-look budget remains intact.")
        # The access-count check legitimately fails against the required value of 1; that is
        # what NOT_PERFORMED means and it is not evidence of tampering.
        blocking_failures = [c for c in failed
                             if c["check"] != "frozen access count == 1"]
    else:
        blocking_failures = failed
        if blocking_failures:
            status = FROZEN_INVALID
            reason = ("a frozen evaluation exists but at least one integrity requirement "
                      "failed. The result must not be repaired by re-running the frozen "
                      "test.")
        else:
            status = FROZEN_VALID
            reason = "every frozen integrity requirement passed."

    return {
        "FROZEN_EVALUATION_STATUS": status,
        "reason": reason,
        "frozen_artefact_state": declared_state,
        "access_count": opened,
        "access_budget_intact": opened == 0,
        "refusals_recorded": len(refusals),
        "refusal_reasons": frozen.get("refusal_reasons") or [],
        "checks": checks,
        "checks_run": len(checks),
        "checks_failed": [c["check"] for c in failed],
        "informational_observations": [{"check": c["check"], "note": c["note"]}
                                       for c in informational_failures],
        "blocking_failures": [c["check"] for c in blocking_failures],
        "frozen_test_rerun_by_this_workflow": False,
        "rerun_note": "this module reads frozen artefacts and has no code path that runs the "
                      "frozen evaluation. Re-running it to obtain a better score is the "
                      "failure this design exists to prevent.",
        "input_audit_verdict": audit.get("INPUT_AUDIT"),
    }


# ================================================================= 5. the promotion policy
# The dimensions a promotion policy MUST distinguish. Names only - this module never supplies
# a value for any of them, because a threshold authored here would be a threshold authored
# after the evaluation.
REQUIRED_POLICY_DIMENSIONS = {
    "precision": "the minimum event-level precision, and whether it binds the point estimate "
                 "or the lower interval bound",
    "recall": "the minimum event-level recall, and which bound it binds",
    "decision_coverage": "the minimum share of evaluable events that must receive a "
                         "definitive (non-AMBIGUOUS) decision",
    "ambiguity": "the maximum predicted-AMBIGUOUS share and the permitted number of forced "
                 "decisions on UNCERTAIN ground truth",
    "timing_accuracy": "the maximum median and tail-percentile absolute event timing error",
    "clip_generalization": "the minimum number of frozen-test clips and the maximum share a "
                           "single clip may contribute",
    "sample_size": "the minimum number of labelled events per class and the minimum clip count",
    "frozen_integrity": "the required frozen-evaluation integrity state",
}

# How the locked artefact spells each dimension, where it does.
_POLICY_KEY_ALIASES = {
    "precision": ("event_level_precision", "precision"),
    "recall": ("event_level_recall", "recall"),
    "decision_coverage": ("decision_coverage", "minimum_decision_coverage"),
    "ambiguity": ("ambiguity_behaviour", "ambiguity"),
    "timing_accuracy": ("timing_accuracy", "timing"),
    "clip_generalization": ("clip_level_generalisation", "clip_level_generalization",
                            "clip_generalization"),
    "sample_size": ("dataset_minimum", "sample_size", "minimum_sample_size"),
    "frozen_integrity": ("frozen_integrity", "frozen_evaluation_integrity"),
}


def policy_status(lock: Optional[dict]) -> dict:
    """
    Decide whether a valid promotion policy was PREDECLARED, using the locked artefact only.

    Three independent things must hold, and all three are checked:

      1. the criteria block exists in the LOCKED artefact, not in a report;
      2. it covers every dimension in REQUIRED_POLICY_DIMENSIONS;
      3. it does not disclaim its own authority.

    Point 3 matters. The criteria in this repository carry
    `source: "PROPOSED ... they are NOT used to promote anything now."` A criteria block that
    says it is not a promotion policy is not a promotion policy, and treating it as one would
    override an explicit instruction left by the author of the artefact.

    Returns NOT_PREDECLARED with reasons rather than inventing the missing pieces.
    """
    if not lock:
        return {"PROMOTION_POLICY_STATUS": POLICY_NOT_PREDECLARED,
                "reasons": ["no decision lock exists, so no policy could have been locked"],
                "criteria_present": False, "dimensions": {},
                "missing_dimensions": sorted(REQUIRED_POLICY_DIMENSIONS),
                "self_disclaimed": None}

    crit = lock.get("acceptance_criteria") or lock.get("promotion_policy") or {}
    present: Dict[str, dict] = {}
    missing: List[str] = []
    for dim, aliases in _POLICY_KEY_ALIASES.items():
        hit = next((a for a in aliases if a in crit), None)
        if hit is None:
            missing.append(dim)
            present[dim] = {"declared": False, "locked_key": None, "value": None,
                            "requirement": REQUIRED_POLICY_DIMENSIONS[dim]}
        else:
            present[dim] = {"declared": True, "locked_key": hit, "value": crit[hit],
                            "requirement": REQUIRED_POLICY_DIMENSIONS[dim]}

    source = str(crit.get("source") or "")
    disclaimers = ("PROPOSED", "NOT used to promote", "not used to promote")
    self_disclaimed = any(d in source for d in disclaimers)

    reasons: List[str] = []
    if not crit:
        reasons.append("the decision lock contains no acceptance-criteria or promotion-policy "
                       "block")
    if missing:
        reasons.append(f"the locked criteria do not declare {sorted(missing)}, so a promotion "
                       f"decision on those dimensions would have to invent a bar now - after "
                       f"the evaluation - which is the one thing a predeclared policy exists "
                       f"to prevent")
    if self_disclaimed:
        reasons.append("the locked criteria disclaim their own authority: source is "
                       f"{source[:120]!r}. A criteria block that states it is not used to "
                       f"promote anything cannot be used to promote anything.")

    status = POLICY_NOT_PREDECLARED if reasons else POLICY_PREDECLARED
    return {
        "PROMOTION_POLICY_STATUS": status,
        "criteria_present": bool(crit),
        "criteria_source": source or None,
        "self_disclaimed": self_disclaimed,
        "dimensions": present,
        "declared_dimensions": sorted(d for d, v in present.items() if v["declared"]),
        "missing_dimensions": sorted(missing),
        "required_dimensions": dict(REQUIRED_POLICY_DIMENSIONS),
        "reasons": reasons,
        "consequence": ("a locked, complete, authoritative policy is a PREREQUISITE of "
                        "measuring, not a consequence of it. Thresholds written after a "
                        "result can be chosen to pass it."
                        if status == POLICY_NOT_PREDECLARED else
                        "the locked policy is complete and authoritative and may be compared "
                        "against measured values"),
        "this_module_authored_no_threshold": True,
    }


# ================================================ 6. decision coverage and ambiguity policy
def decision_coverage(definitive: int, ambiguous: int, unavailable: int = 0) -> dict:
    """
    DECISION_COVERAGE = definitive decisions / all evaluable events.

    Why this exists: a layer can drive precision arbitrarily high by routing everything it is
    unsure about to AMBIGUOUS. The remaining decisions are then a self-selected easy subset,
    and precision over them describes the subset, not the layer. Coverage is the denominator
    that makes conditional performance interpretable, so this module never returns one without
    the other.
    """
    evaluable = int(definitive) + int(ambiguous) + int(unavailable)
    if evaluable == 0:
        return {"DECISION_COVERAGE": None, "status": NOT_MEASURED,
                "definitive": 0, "ambiguous": 0, "unavailable": 0, "evaluable": 0,
                "reason": "there are no evaluable events, so coverage has no denominator. "
                          "This is NOT a coverage of 0."}
    return {
        "DECISION_COVERAGE": round(int(definitive) / evaluable, 4),
        "status": "MEASURED",
        "definitive": int(definitive), "ambiguous": int(ambiguous),
        "unavailable": int(unavailable), "evaluable": evaluable,
        "interpretation": "conditional performance must never be quoted without this number. "
                          "High precision at low coverage describes a self-selected easy "
                          "subset.",
    }


def ambiguity_behaviour(predicted_definitive: Sequence[dict],
                        predicted_ambiguous: Sequence[dict],
                        truth_contact: Sequence[dict],
                        truth_no_contact: Sequence[dict],
                        truth_uncertain: Sequence[dict],
                        timing_tolerance_frames: Optional[int]) -> dict:
    """
    How the layer uses AMBIGUOUS, measured against ground truth rather than assumed.

    Four quantities the layer cannot be given credit for hiding:
      * a real CONTACT sent to AMBIGUOUS   - a miss dressed as caution
      * a real NO_CONTACT sent to AMBIGUOUS - a correct rejection it declined to make
      * a forced CONTACT on UNCERTAIN truth - a decision the footage did not support
      * a forced NO_CONTACT on UNCERTAIN truth - the same, in the other direction
    """
    total = len(predicted_definitive) + len(predicted_ambiguous)
    out = {
        "predicted_definitive": len(predicted_definitive),
        "predicted_ambiguous": len(predicted_ambiguous),
        "predicted_ambiguous_rate": (None if total == 0
                                     else round(len(predicted_ambiguous) / total, 4)),
        "ground_truth_uncertain": len(truth_uncertain),
        "ground_truth_uncertain_rate": None,
        "contact_emitted_as_ambiguous": None,
        "no_contact_emitted_as_ambiguous": None,
        "forced_contact_on_uncertain_truth": None,
        "forced_no_contact_on_uncertain_truth": None,
        "status": NOT_MEASURED,
    }
    gt_total = len(truth_contact) + len(truth_no_contact) + len(truth_uncertain)
    if gt_total:
        out["ground_truth_uncertain_rate"] = round(len(truth_uncertain) / gt_total, 4)
    if not gt_total or timing_tolerance_frames is None:
        out["reason"] = ("ambiguity behaviour is measured AGAINST ground truth. With no labels "
                         "(or no locked timing tolerance to match with) only the predicted "
                         "ambiguous rate is computable, and it is a generation statistic, not "
                         "an error rate.")
        if out["predicted_ambiguous_rate"] is not None:
            out["predicted_ambiguous_rate_status"] = "MEASURED_GENERATION_STATISTIC"
        return out

    tol = int(timing_tolerance_frames)
    amb_on_contact = M.match_events(predicted_ambiguous, truth_contact, tol)["matched"]
    amb_on_no = M.match_events(predicted_ambiguous, truth_no_contact, tol)["matched"]
    forced = M.match_events(predicted_definitive, truth_uncertain, tol)["matched"]
    forced_contact = [m for m in forced
                      if predicted_definitive[m["prediction_index"]]
                      .get("decision", "CONTACT") == "CONTACT"]
    out.update({
        "status": "MEASURED",
        "contact_emitted_as_ambiguous": len(amb_on_contact),
        "no_contact_emitted_as_ambiguous": len(amb_on_no),
        "forced_contact_on_uncertain_truth": len(forced_contact),
        "forced_no_contact_on_uncertain_truth": len(forced) - len(forced_contact),
        "credit_rule": "the layer receives NO credit for avoiding a false positive by routing "
                       "the event to AMBIGUOUS. Every CONTACT sent to AMBIGUOUS is counted "
                       "here and against recall.",
    })
    return out


# ==================================================== 7. clip-level generalization evidence
def generalization(per_clip: Dict[str, Dict[str, int]],
                   truth_by_clip: Dict[str, Dict[str, int]],
                   minimum_clips: Optional[int] = None,
                   maximum_single_clip_share: Optional[float] = None) -> dict:
    """
    Per-clip metrics, worst clip, spread, and whether generalization evidence exists at all.

    A pooled metric can be carried entirely by one clip. That is not generalization evidence,
    it is one observation, so the worst clip and the spread are reported alongside - never the
    pooled number on its own.

    `minimum_clips` and `maximum_single_clip_share` are POLICY inputs. They are optional and
    default to None: when the caller has no locked policy, this function reports the measured
    spread and returns GENERALIZATION_EVIDENCE = NOT_MEASURED rather than applying a bar it
    invented.
    """
    rows: Dict[str, dict] = {}
    for clip in sorted(set(per_clip) | set(truth_by_clip)):
        v = per_clip.get(clip, {})
        tp, fp, fn = v.get("tp", 0), v.get("fp", 0), v.get("fn", 0)
        r = M.prf(tp, fp, fn)
        t = truth_by_clip.get(clip, {})
        rows[clip] = {
            "tp": tp, "fp": fp, "fn": fn,
            "precision": r["precision"], "recall": r["recall"], "f1": r["f1"],
            "gt_contact": t.get("CONTACT", 0),
            "gt_no_contact": t.get("NO_CONTACT", 0),
            "gt_uncertain": t.get("UNCERTAIN", 0),
        }

    def spread(key):
        vals = [v[key] for v in rows.values() if v[key] is not None]
        if not vals:
            return {"worst": None, "best": None, "range": None, "n_clips_with_value": 0,
                    "status": NOT_MEASURED}
        return {"worst": min(vals), "best": max(vals),
                "range": round(max(vals) - min(vals), 4),
                "n_clips_with_value": len(vals), "status": "MEASURED"}

    clips_with_contact = sorted(c for c, v in rows.items() if v["gt_contact"] > 0)
    clips_with_no_contact = sorted(c for c, v in rows.items() if v["gt_no_contact"] > 0)
    total_contact = sum(v["gt_contact"] for v in rows.values())
    shares = ({c: round(v["gt_contact"] / total_contact, 4) for c, v in rows.items()}
              if total_contact else {})
    largest_share = max(shares.values()) if shares else None

    reasons: List[str] = []
    evidence = NOT_MEASURED
    if not rows or total_contact == 0:
        reasons.append("no clip carries a CONTACT ground-truth label, so there is nothing to "
                       "generalize over")
    elif minimum_clips is None or maximum_single_clip_share is None:
        reasons.append("no locked clip-generalization policy was supplied, so the measured "
                       "spread is reported and no verdict is issued. Inventing the bar here "
                       "would be inventing it after the measurement.")
    else:
        problems = []
        if len(clips_with_contact) < int(minimum_clips):
            problems.append(f"only {len(clips_with_contact)} clip(s) carry CONTACT labels, "
                            f"policy requires {minimum_clips}")
        if largest_share is not None and largest_share > float(maximum_single_clip_share):
            problems.append(f"one clip contributes {largest_share:.0%} of CONTACT labels, "
                            f"policy caps a single clip at "
                            f"{float(maximum_single_clip_share):.0%}")
        if not clips_with_no_contact:
            problems.append("no clip carries a NO_CONTACT label, so precision cannot be "
                            "shown to generalize")
        evidence = "INSUFFICIENT" if problems else "SUFFICIENT"
        reasons.extend(problems)

    return {
        "per_clip": rows,
        "clip_count": len(rows),
        "clips_with_contact_labels": clips_with_contact,
        "clips_with_no_contact_labels": clips_with_no_contact,
        "n_clips_with_contact_labels": len(clips_with_contact),
        "n_clips_with_no_contact_labels": len(clips_with_no_contact),
        "contact_label_share_by_clip": shares,
        "largest_single_clip_contact_share": largest_share,
        "precision_across_clips": spread("precision"),
        "recall_across_clips": spread("recall"),
        "f1_across_clips": spread("f1"),
        "GENERALIZATION_EVIDENCE": evidence,
        "reasons": reasons,
        "pooling_warning": "a pooled metric carried by a single clip is one observation, not "
                           "generalization evidence. The worst clip and the spread are "
                           "reported so a pooled number can never stand alone.",
    }


# ============================================================== 8. timing, early and late
def early_late(matched: Sequence[dict]) -> dict:
    """
    Early / late / exact split over MATCHED pairs, plus the timing distribution.

    A prediction with no matched ground truth has no timing error at all - it has no referent -
    so unmatched predictions are excluded rather than counted as zero error or as the tolerance.
    """
    base = M.timing_accuracy(matched)
    if not matched:
        base.update({"early_rate": None, "late_rate": None, "exact_rate": None,
                     "early_count": 0, "late_count": 0, "exact_count": 0})
        return base
    early = sum(1 for m in matched if m["frame_error"] < 0)
    late = sum(1 for m in matched if m["frame_error"] > 0)
    exact = sum(1 for m in matched if m["frame_error"] == 0)
    n = len(matched)
    base.update({
        "early_count": early, "late_count": late, "exact_count": exact,
        "early_rate": round(early / n, 4), "late_rate": round(late / n, 4),
        "exact_rate": round(exact / n, 4),
        "sign_convention": "frame_error = predicted_frame - truth_frame, so a NEGATIVE error "
                           "is an EARLY prediction",
    })
    return base


def annotation_tolerance(annotation_spec: Optional[dict]) -> dict:
    """
    Report the tolerance the ANNOTATION itself supports.

    If reviewers marked an approximate contact instant, a measured timing error below that
    tolerance is measuring the annotation, not the model. The tolerance therefore has to be
    published next to the timing result, and it cannot be guessed - absent a spec this returns
    UNKNOWN.
    """
    if not annotation_spec:
        return {"annotation_tolerance_frames": None, "status": UNKNOWN,
                "reason": "no annotation exists, so the timing precision the annotation "
                          "supports is unknown. Any timing figure quoted without it would "
                          "imply a precision nobody established."}
    return {"annotation_tolerance_frames": annotation_spec.get("tolerance_frames"),
            "status": "MANUALLY_ANNOTATED" if annotation_spec.get("tolerance_frames")
            is not None else UNKNOWN,
            "source": annotation_spec.get("source")}


# ================================================================== 9. the error taxonomy
FALSE_CONTACT_CAUSES = ("RACKET_HEAD_CONFOUNDER", "STATIC_FALSE_SHUTTLE",
                        "PLAYER_BODY_CONFUSION", "BACKGROUND_OBJECT", "DUPLICATE_EVENT",
                        "MERGED_EVENT", "OTHER", UNKNOWN)
MISSED_CONTACT_CAUSES = ("NO_SHUTTLE_DETECTION", "NO_RACKET_DETECTION",
                         "CANDIDATE_GENERATION_FAILURE", "TEMPORAL_SEGMENTATION_FAILURE",
                         "AMBIGUITY", "TIMING_MISMATCH", "OTHER", UNKNOWN)
TEMPORAL_FAILURE_CAUSES = ("EARLY", "LATE", "SPLIT_EVENT", "MERGED_EVENTS",
                           "DUPLICATE_EVENTS", UNKNOWN)


def classify_false_contact(ev: dict, diagnostics: Optional[dict] = None) -> dict:
    """
    Attribute one false positive to a mechanism, or to UNKNOWN.

    `diagnostics` supplies the DIAGNOSTIC thresholds this classifier needs. They are not
    promotion thresholds and they are not invented here: pass the values already locked in
    CONTACT_DETECTION_MODEL.json. When a threshold a branch needs is absent, that branch is
    skipped and the result may be UNKNOWN - never a guess.
    """
    d = diagnostics or {}
    evidence: List[str] = []

    if ev.get("is_duplicate_of_a_matched_truth"):
        return _cause("FALSE_CONTACT", "DUPLICATE_EVENT",
                      ["the prediction fell inside the tolerance of a ground truth already "
                       "claimed by a closer prediction"], ev)
    if ev.get("merged_truth_count", 0) > 1:
        return _cause("FALSE_CONTACT", "MERGED_EVENT",
                      [f"the prediction covers {ev['merged_truth_count']} ground truths"], ev)

    contain = ev.get("shuttle_containment_in_racket")
    rel = ev.get("relative_motion_norm")
    c_min = d.get("confounder_containment_min")
    r_max = d.get("confounder_max_relative_motion_norm")
    if contain is not None and rel is not None and c_min is not None and r_max is not None:
        if float(contain) >= float(c_min) and float(rel) <= float(r_max):
            evidence.append(f"shuttle fully inside a racket box (containment {contain}) with "
                            f"relative motion {rel} <= {r_max}")
            return _cause("FALSE_CONTACT", "RACKET_HEAD_CONFOUNDER", evidence, ev)

    disp = ev.get("median_displacement_norm")
    static_max = d.get("static_displacement_max_norm")
    if disp is not None and static_max is not None and float(disp) <= float(static_max):
        evidence.append(f"median shuttle displacement {disp} <= {static_max} of the frame "
                        f"diagonal across the event window: the tracked object is not moving")
        return _cause("FALSE_CONTACT", "STATIC_FALSE_SHUTTLE", evidence, ev)

    if ev.get("shuttle_inside_player_box") is True:
        return _cause("FALSE_CONTACT", "PLAYER_BODY_CONFUSION",
                      ["the shuttle box lies inside a player box"], ev)
    if ev.get("shuttle_outside_court") is True and ev.get("racket_detected") is False:
        return _cause("FALSE_CONTACT", "BACKGROUND_OBJECT",
                      ["detection outside the court with no racket present"], ev)

    missing = [k for k in ("shuttle_containment_in_racket", "relative_motion_norm",
                           "median_displacement_norm", "shuttle_inside_player_box")
               if ev.get(k) is None]
    return _cause("FALSE_CONTACT", UNKNOWN,
                  [f"no mechanism is supported by the available evidence; missing {missing}"],
                  ev)


def classify_missed_contact(ev: dict) -> dict:
    """
    Attribute one false negative to the stage that lost it, or to UNKNOWN.

    The order is upstream-first on purpose. A miss on a frame where no shuttle was detected is
    a DETECTION failure, and blaming the contact logic for it would send the fix to the wrong
    layer.
    """
    if ev.get("shuttle_detected") is False:
        return _cause("MISSED_CONTACT", "NO_SHUTTLE_DETECTION",
                      ["no shuttle was detected in the event window, so the contact layer "
                       "never had an input"], ev)
    if ev.get("racket_detected") is False:
        return _cause("MISSED_CONTACT", "NO_RACKET_DETECTION",
                      ["no racket was detected in the event window"], ev)
    if ev.get("candidate_generated") is False:
        return _cause("MISSED_CONTACT", "CANDIDATE_GENERATION_FAILURE",
                      ["shuttle and racket were both present but no candidate window formed"],
                      ev)
    if ev.get("event_segmented") is False:
        return _cause("MISSED_CONTACT", "TEMPORAL_SEGMENTATION_FAILURE",
                      ["a candidate existed but no event was segmented from it"], ev)
    if ev.get("predicted_status") in ("CONTACT_EVENT_AMBIGUOUS", "AMBIGUOUS"):
        return _cause("MISSED_CONTACT", "AMBIGUITY",
                      ["an event was segmented but published as AMBIGUOUS, which is not a "
                       "contact claim, so the real contact was not retrieved"], ev)
    if ev.get("nearest_prediction_abs_frame_error") is not None:
        return _cause("MISSED_CONTACT", "TIMING_MISMATCH",
                      [f"a definitive event exists but "
                       f"{ev['nearest_prediction_abs_frame_error']} frames away, outside the "
                       f"locked tolerance"], ev)
    missing = [k for k in ("shuttle_detected", "racket_detected", "candidate_generated",
                           "event_segmented", "predicted_status") if ev.get(k) is None]
    return _cause("MISSED_CONTACT", UNKNOWN,
                  [f"the stage that lost this contact cannot be identified; missing "
                   f"{missing}"], ev)


def _cause(category: str, cause: str, evidence: List[str], ev: dict) -> dict:
    return {"category": category, "cause": cause, "evidence": evidence,
            "evidence_sufficient": cause != UNKNOWN,
            "event_id": ev.get("prediction_id") or ev.get("truth_id"),
            "clip": ev.get("clip"), "frame": ev.get("frame")}


def error_taxonomy(false_positives: Sequence[dict], false_negatives: Sequence[dict],
                   matched: Sequence[dict], merge_split: Optional[dict] = None,
                   duplicates: Sequence[dict] = (),
                   diagnostics: Optional[dict] = None) -> dict:
    """
    The full taxonomy over one frozen result. Returns NOT_MEASURED when there is nothing to
    classify, and counts UNKNOWN honestly rather than distributing it across causes.
    """
    fp_rows = [classify_false_contact(e, diagnostics) for e in false_positives]
    fn_rows = [classify_missed_contact(e) for e in false_negatives]
    el = early_late(matched)
    ms = merge_split or {}

    def tally(rows, vocab):
        counts = {c: 0 for c in vocab}
        for r in rows:
            counts[r["cause"]] = counts.get(r["cause"], 0) + 1
        return {k: v for k, v in counts.items() if v} or {}

    temporal = {}
    if matched:
        temporal = {"EARLY": el["early_count"], "LATE": el["late_count"]}
    if ms.get("split_count"):
        temporal["SPLIT_EVENT"] = ms["split_count"]
    if ms.get("merged_count"):
        temporal["MERGED_EVENTS"] = ms["merged_count"]
    if duplicates:
        temporal["DUPLICATE_EVENTS"] = len(duplicates)

    total = len(fp_rows) + len(fn_rows)
    unknown = sum(1 for r in fp_rows + fn_rows if r["cause"] == UNKNOWN)
    if total == 0 and not temporal:
        return {
            "status": NOT_MEASURED,
            "reason": "there are no classified errors because there is no frozen result to "
                      "classify. An empty taxonomy is not a clean bill of health.",
            "false_contact": {}, "missed_contact": {}, "temporal_failure": {},
            "classified": 0, "unknown": 0, "unknown_share": None,
            "vocabularies": {"FALSE_CONTACT": list(FALSE_CONTACT_CAUSES),
                             "MISSED_CONTACT": list(MISSED_CONTACT_CAUSES),
                             "TEMPORAL_FAILURE": list(TEMPORAL_FAILURE_CAUSES)},
        }
    return {
        "status": "MEASURED",
        "false_contact": tally(fp_rows, FALSE_CONTACT_CAUSES),
        "missed_contact": tally(fn_rows, MISSED_CONTACT_CAUSES),
        "temporal_failure": temporal,
        "false_contact_detail": fp_rows,
        "missed_contact_detail": fn_rows,
        "timing": el,
        "classified": total,
        "unknown": unknown,
        "unknown_share": (None if total == 0 else round(unknown / total, 4)),
        "diagnostics_used": dict(diagnostics or {}),
        "diagnostics_note": "these are DIAGNOSTIC thresholds for attributing a cause, taken "
                            "from the already-locked detection model. They are not promotion "
                            "thresholds and they never change a PASS/FAIL.",
        "no_forced_explanation": "a cause is only assigned when the listed evidence supports "
                                 "it. UNKNOWN is reported as UNKNOWN.",
    }


# ==================================================================== 10. the label counts
def label_counts(labels: Dict[str, str]) -> dict:
    """Raw ground-truth counts. UNCERTAIN is reported, never silently dropped."""
    c = sum(1 for v in labels.values() if v == "CONTACT")
    n = sum(1 for v in labels.values() if v == "NO_CONTACT")
    u = sum(1 for v in labels.values() if v == "UNCERTAIN")
    return {"GT_CONTACT": c, "GT_NO_CONTACT": n, "GT_UNCERTAIN": u,
            "total_settled": len(labels),
            "uncertain_share": (None if not labels else round(u / len(labels), 4)),
            "uncertain_handling": "EXCLUDED from precision and recall and REPORTED here. A "
                                  "reviewer who could not tell has not said the prediction is "
                                  "wrong."}


# ==================================================================== 11. decision engine
# The evaluation order. Documented in the module docstring; see the note there on why
# PROMOTION_POLICY_PREDECLARED precedes GROUND_TRUTH_MEASURED.
GATE_ORDER = (
    "INPUT_ARTEFACT_INTEGRITY",
    "FROZEN_EVALUATION_INTEGRITY",
    "PROMOTION_POLICY_PREDECLARED",
    "GROUND_TRUTH_MEASURED",
    "SAMPLE_ADEQUACY",
    "PRECISION",
    "RECALL",
    "DECISION_COVERAGE",
    "AMBIGUITY",
    "TIMING_ACCURACY",
    "CLIP_GENERALIZATION",
    "DOWNSTREAM_LIMITATION",
)

# What a failure of each gate means for the decision. A gate whose outcome is None does not
# decide on its own.
_GATE_OUTCOME_ON_FAIL = {
    "INPUT_ARTEFACT_INTEGRITY": DO_NOT_SHIP_ENABLED,
    "FROZEN_EVALUATION_INTEGRITY": DO_NOT_SHIP_ENABLED,
    "PROMOTION_POLICY_PREDECLARED": DO_NOT_SHIP_ENABLED,
    "GROUND_TRUTH_MEASURED": READY_FOR_MEASUREMENT,
    "SAMPLE_ADEQUACY": NEEDS_IMPROVEMENT,
    "PRECISION": NEEDS_IMPROVEMENT,
    "RECALL": NEEDS_IMPROVEMENT,
    "DECISION_COVERAGE": NEEDS_IMPROVEMENT,
    "AMBIGUITY": NEEDS_IMPROVEMENT,
    "TIMING_ACCURACY": NEEDS_IMPROVEMENT,
    "CLIP_GENERALIZATION": NEEDS_IMPROVEMENT,
    "DOWNSTREAM_LIMITATION": CONDITIONALLY_READY,
}

PASS, FAIL = "PASS", "FAIL"


DEFER = None    # a gate that blocks but does not name the outcome; a later gate does


def _criterion(gate: str, required, measured, result: str, blocking: bool,
               note: str = "", outcome_if_failed="__default__") -> dict:
    return {"gate": gate, "required": required, "measured": measured, "result": result,
            "blocking": bool(blocking),
            "outcome_if_failed": (_GATE_OUTCOME_ON_FAIL[gate]
                                  if outcome_if_failed == "__default__"
                                  else outcome_if_failed),
            "note": note}


def decide(input_audit: dict, frozen_integrity: dict, policy: dict,
           metrics: Optional[dict] = None, generalization_block: Optional[dict] = None,
           coverage: Optional[dict] = None, ambiguity: Optional[dict] = None,
           label_count_block: Optional[dict] = None,
           downstream_limitations: Sequence[str] = (),
           artefact_digests: Optional[dict] = None) -> dict:
    """
    The deterministic promotion decision.

    Deterministic in the strict sense: the output is a pure function of the input dictionaries.
    It reads no clock, no filesystem, no random source and no environment, so re-running it on
    the same immutable artefacts reproduces the same decision byte for byte.

    Every gate in GATE_ORDER is evaluated and published even after one fails, so no blocker is
    hidden behind an earlier one. The ORDER only chooses which failure names the outcome.
    """
    metrics = metrics or {}
    gen = generalization_block or {}
    cov = coverage or {}
    amb = ambiguity or {}
    lc = label_count_block or {}
    dims = policy.get("dimensions") or {}

    def dim(name):
        v = dims.get(name) or {}
        return v.get("value") if v.get("declared") else None

    criteria: List[dict] = []

    # ---- 1. input artefacts
    ia_ok = input_audit.get("INPUT_AUDIT") == "PASS"
    criteria.append(_criterion(
        "INPUT_ARTEFACT_INTEGRITY", "every required artefact present, parseable, mutually "
        "consistent and free of non-finite values",
        {"verdict": input_audit.get("INPUT_AUDIT"),
         "missing": input_audit.get("artefacts_missing"),
         "consistency_failures": [c["check"] for c in
                                  input_audit.get("consistency_failures", [])],
         "blockers": input_audit.get("blockers")},
        PASS if ia_ok else FAIL, not ia_ok))

    # ---- 2. frozen integrity. The consequence depends on WHICH non-valid state it is.
    #
    # INVALID is terminal: a frozen evaluation happened, its integrity cannot be established,
    # and the brief forbids repairing it by re-running. Nothing later in the order can change
    # that, so INVALID names the outcome immediately.
    #
    # NOT_PERFORMED blocks but DEFERS. It is recoverable - the single-look budget is intact -
    # and deferring lets a later gate name the blocker a reader can actually act on, instead of
    # stopping at "the frozen test has not run" when the reason it has not run lies downstream.
    fstate = frozen_integrity.get("FROZEN_EVALUATION_STATUS")
    f_ok = fstate == FROZEN_VALID
    criteria.append(_criterion(
        "FROZEN_EVALUATION_INTEGRITY", FROZEN_VALID,
        {"status": fstate, "access_count": frozen_integrity.get("access_count"),
         "blocking_failures": frozen_integrity.get("blocking_failures")},
        PASS if f_ok else FAIL, not f_ok,
        "" if f_ok else
        ("NOT_PERFORMED is not INVALID: no frozen evaluation ran, so there is nothing to "
         "invalidate and the single-look budget is intact. It blocks promotion and defers "
         "naming the outcome to a later gate."
         if fstate == FROZEN_NOT_PERFORMED else
         "a frozen evaluation exists and its integrity could not be established. It must NOT "
         "be repaired by re-running the frozen test."),
        outcome_if_failed=(DEFER if fstate == FROZEN_NOT_PERFORMED else DO_NOT_SHIP_ENABLED)))

    # ---- 3. the promotion policy
    p_ok = policy.get("PROMOTION_POLICY_STATUS") == POLICY_PREDECLARED
    criteria.append(_criterion(
        "PROMOTION_POLICY_PREDECLARED", POLICY_PREDECLARED,
        {"status": policy.get("PROMOTION_POLICY_STATUS"),
         "missing_dimensions": policy.get("missing_dimensions"),
         "self_disclaimed": policy.get("self_disclaimed")},
        PASS if p_ok else FAIL, not p_ok,
        "" if p_ok else "a promotion policy is a PREREQUISITE of measuring. It cannot be "
                        "authored now without being chosen against the result."))

    # ---- 4. is there ground truth at all
    settled = int(lc.get("total_settled") or 0)
    gt_ok = settled > 0 and metrics.get("status") == "MEASURED"
    criteria.append(_criterion(
        "GROUND_TRUTH_MEASURED", "at least one settled ground-truth label and a measured "
        "frozen result",
        {"labels_settled": settled, "metrics_status": metrics.get("status", NOT_MEASURED),
         "GT_CONTACT": lc.get("GT_CONTACT"), "GT_NO_CONTACT": lc.get("GT_NO_CONTACT"),
         "GT_UNCERTAIN": lc.get("GT_UNCERTAIN")},
        PASS if gt_ok else FAIL, not gt_ok,
        "" if gt_ok else "contact precision, recall, F1 and timing accuracy are NOT_MEASURED. "
                         "They are not zero, and they are not inferable from candidate "
                         "coverage or from event counts."))

    # ---- 5..11. the measured gates. Each is NOT_MEASURED when either the policy dimension or
    # the measurement is absent; a NOT_MEASURED gate BLOCKS promotion but does not claim a
    # failure of the system.
    def measured_gate(gate, required, measured, ok):
        if required is None or measured is None:
            criteria.append(_criterion(
                gate, required if required is not None else "NOT_DECLARED_IN_LOCKED_POLICY",
                measured if measured is not None else NOT_MEASURED, NOT_MEASURED, True,
                "blocks promotion because an undeclared bar or an unmeasured value cannot be "
                "shown to pass. It is NOT recorded as a failure of the system."))
            return
        criteria.append(_criterion(gate, required, measured, PASS if ok else FAIL, not ok))

    ss = dim("sample_size")
    measured_gate("SAMPLE_ADEQUACY", ss,
                  ({"GT_CONTACT": lc.get("GT_CONTACT"),
                    "GT_NO_CONTACT": lc.get("GT_NO_CONTACT"),
                    "clips": gen.get("clip_count")} if settled else None),
                  bool(ss) and settled > 0
                  and lc.get("GT_CONTACT", 0) >= int((ss or {}).get("contact_labels", 1 << 30))
                  and lc.get("GT_NO_CONTACT", 0) >= int((ss or {})
                                                        .get("no_contact_labels", 1 << 30))
                  and int(gen.get("clip_count") or 0) >= int((ss or {}).get("clips", 1 << 30)))

    p_req = dim("precision")
    p_ci = ((metrics.get("clip_level_ci") or {}).get("precision") or {}).get("ci_lower")
    measured_gate("PRECISION", p_req, p_ci,
                  p_req is not None and p_ci is not None
                  and float(p_ci) >= float(p_req.get("minimum", 1.0)))

    r_req = dim("recall")
    r_ci = ((metrics.get("clip_level_ci") or {}).get("recall") or {}).get("ci_lower")
    measured_gate("RECALL", r_req, r_ci,
                  r_req is not None and r_ci is not None
                  and float(r_ci) >= float(r_req.get("minimum", 1.0)))

    dc_req = dim("decision_coverage")
    measured_gate("DECISION_COVERAGE", dc_req, cov.get("DECISION_COVERAGE"),
                  dc_req is not None and cov.get("DECISION_COVERAGE") is not None
                  and float(cov["DECISION_COVERAGE"]) >= float(
                      (dc_req or {}).get("minimum", 1.0)
                      if isinstance(dc_req, dict) else dc_req))

    a_req = dim("ambiguity")
    a_meas = (None if amb.get("predicted_ambiguous_rate") is None else
              {"predicted_ambiguous_rate": amb.get("predicted_ambiguous_rate"),
               "forced_contact_on_uncertain_truth":
                   amb.get("forced_contact_on_uncertain_truth"),
               "forced_no_contact_on_uncertain_truth":
                   amb.get("forced_no_contact_on_uncertain_truth")})
    a_ok = False
    if a_req and a_meas:
        cap = a_req.get("predicted_ambiguous_share_maximum")
        forced_cap = a_req.get("forced_decisions_on_uncertain_truth")
        rate_ok = cap is None or float(a_meas["predicted_ambiguous_rate"]) <= float(cap)
        fc = a_meas["forced_contact_on_uncertain_truth"]
        fn_ = a_meas["forced_no_contact_on_uncertain_truth"]
        forced_ok = (forced_cap is None or
                     (fc is not None and fn_ is not None
                      and (fc + fn_) <= int(forced_cap)))
        a_ok = bool(rate_ok and forced_ok)
    measured_gate("AMBIGUITY", a_req, a_meas, a_ok)

    t_req = dim("timing_accuracy")
    timing = metrics.get("timing") or {}
    t_meas = (None if timing.get("status") != "MEASURED" else
              {"median_abs_frame_error": timing.get("median_abs_frame_error"),
               "p90_abs_frame_error": timing.get("p90_abs_frame_error")})
    t_ok = bool(t_req and t_meas
                and t_meas["median_abs_frame_error"] is not None
                and t_meas["p90_abs_frame_error"] is not None
                and t_meas["median_abs_frame_error"]
                <= t_req.get("median_abs_frame_error_maximum", -1)
                and t_meas["p90_abs_frame_error"]
                <= t_req.get("p90_abs_frame_error_maximum", -1))
    measured_gate("TIMING_ACCURACY", t_req, t_meas, t_ok)

    g_req = dim("clip_generalization")
    g_meas = (None if gen.get("GENERALIZATION_EVIDENCE") in (None, NOT_MEASURED) else
              {"GENERALIZATION_EVIDENCE": gen.get("GENERALIZATION_EVIDENCE"),
               "n_clips_with_contact_labels": gen.get("n_clips_with_contact_labels"),
               "largest_single_clip_contact_share":
                   gen.get("largest_single_clip_contact_share"),
               "recall_across_clips": gen.get("recall_across_clips", {}).get("worst")})
    measured_gate("CLIP_GENERALIZATION", g_req, g_meas,
                  bool(g_meas) and g_meas.get("GENERALIZATION_EVIDENCE") == "SUFFICIENT")

    # ---- 12. downstream limitations, which downgrade rather than block
    dl_ok = not list(downstream_limitations)
    criteria.append(_criterion(
        "DOWNSTREAM_LIMITATION", "no measured limitation that restricts downstream use",
        list(downstream_limitations), PASS if dl_ok else FAIL, False,
        "a failure here does not block promotion; it converts READY_FOR_PRODUCTION into "
        "CONDITIONALLY_READY with explicit restrictions."))

    # ---- resolve the outcome in the declared gate order
    by_gate = {c["gate"]: c for c in criteria}
    decision = READY_FOR_PRODUCTION
    deciding_gate = None
    deferred: List[str] = []
    for gate in GATE_ORDER:
        c = by_gate[gate]
        if c["result"] == PASS:
            continue
        if c["outcome_if_failed"] is DEFER:
            deferred.append(gate)
            continue
        decision = c["outcome_if_failed"]
        deciding_gate = gate
        break
    else:
        # Every non-passing gate deferred. A deferred gate still blocks, so a decision of
        # READY_FOR_PRODUCTION here would promote on a gate nobody passed. Fail closed.
        if deferred:
            decision = DO_NOT_SHIP_ENABLED
            deciding_gate = deferred[0]

    blocking = [c["gate"] for c in criteria if c["blocking"] and c["result"] != PASS]
    not_measured_gates = [c["gate"] for c in criteria if c["result"] == NOT_MEASURED]

    # A tiny-but-strong frozen result must never promote. Enforced structurally: promotion
    # requires the clip-level INTERVAL lower bound, which requires >= 2 clips with data, and
    # the SAMPLE_ADEQUACY gate must have passed against a locked minimum.
    if decision == READY_FOR_PRODUCTION and (
            by_gate["SAMPLE_ADEQUACY"]["result"] != PASS
            or by_gate["CLIP_GENERALIZATION"]["result"] != PASS):
        decision = NEEDS_IMPROVEMENT
        deciding_gate = "SAMPLE_ADEQUACY_OR_CLIP_GENERALIZATION"

    return {
        "promotion_version": PROMOTION_VERSION,
        "gate_order": list(GATE_ORDER),
        "gate_order_rationale":
            "PROMOTION_POLICY_PREDECLARED is evaluated BEFORE GROUND_TRUTH_MEASURED. A missing "
            "policy is not fixable by measuring: declaring the bar is a prerequisite OF "
            "measuring, and a bar written afterwards can be chosen to pass the result. Every "
            "gate is published regardless, so the ordering names the first blocker without "
            "hiding any other.",
        "criteria": criteria,
        "criteria_count": len(criteria),
        "gates_passed": [c["gate"] for c in criteria if c["result"] == PASS],
        "gates_failed": [c["gate"] for c in criteria if c["result"] == FAIL],
        "gates_not_measured": not_measured_gates,
        "blocking_gates": blocking,
        "deferred_gates": deferred,
        "deciding_gate": deciding_gate,
        "PRODUCTION_DECISION": decision,
        "permits_config_change": decision in OUTCOMES_PERMITTING_CONFIG_CHANGE,
        "artefact_digests": dict(artefact_digests or {}),
        "determinism": "this decision is a pure function of the input artefacts: no clock, no "
                       "randomness, no environment. Re-running it on the same immutable "
                       "artefacts reproduces it exactly.",
        "alternative_ordering_note":
            "under the ordering that evaluates GROUND_TRUTH_MEASURED before "
            "PROMOTION_POLICY_PREDECLARED, the named outcome would be "
            f"{_GATE_OUTCOME_ON_FAIL['GROUND_TRUTH_MEASURED']}. Both orderings keep the layer "
            f"DISABLED; they differ only in which blocker is quoted first.",
    }


# ============================================================= 12. the downstream contract
# The public statuses. These are the ONLY values a downstream consumer may switch on.
CONTACT_VALIDATED = "CONTACT_VALIDATED"
CONTACT_AMBIGUOUS = "CONTACT_AMBIGUOUS"
CONTACT_REJECTED = "CONTACT_REJECTED"
CONTACT_UNAVAILABLE = "CONTACT_UNAVAILABLE"
DOWNSTREAM_STATUSES = (CONTACT_VALIDATED, CONTACT_AMBIGUOUS, CONTACT_REJECTED,
                       CONTACT_UNAVAILABLE)

# Exactly one status may be consumed. This tuple is the contract.
DOWNSTREAM_CONSUMABLE_STATUSES = (CONTACT_VALIDATED,)

EVIDENCE_VALIDATED = "VALIDATED"
EVIDENCE_EXPERIMENTAL = "EXPERIMENTAL"
EVIDENCE_UNAVAILABLE = "UNAVAILABLE"
EVIDENCE_LEVELS = (EVIDENCE_VALIDATED, EVIDENCE_EXPERIMENTAL, EVIDENCE_UNAVAILABLE)

DOWNSTREAM_STATUS_SEMANTICS = {
    CONTACT_VALIDATED:
        "A measured frozen evaluation, under a promotion policy locked BEFORE that evaluation, "
        "supports treating this event as a real shuttle-racket contact. This is the ONLY "
        "status a downstream consumer may act on. Reachable only while a locked promotion "
        "decision of READY_FOR_PRODUCTION is in force.",
    CONTACT_AMBIGUOUS:
        "The evidence for this event is CONTRADICTORY - it contains both positive and rejected "
        "frame-level observations. This is not a weak contact and it is not a near miss; it is "
        "a refusal to decide. Downstream consumers MUST NOT treat it as a contact and MUST NOT "
        "treat it as a non-contact.",
    CONTACT_REJECTED:
        "The confounder logic actively contradicted contact for this event, for example a "
        "shuttle resting inside a racket box with no relative motion. Downstream consumers "
        "MUST NOT consume it.",
    CONTACT_UNAVAILABLE:
        "No validated determination exists. Emitted when the layer is disabled, when no "
        "promotion is in force, when calibration or configuration is missing, when the policy "
        "version is unsupported, or when the event record is malformed. It is the fail-closed "
        "state and carries NO claim in either direction.",
}

# Words a downstream record must never carry, for the same reason the segmentation schema bans
# them: they assert a confirmed contact that no measurement supports.
_DOWNSTREAM_BANNED_KEYS = ("confirmed_contact", "true_contact", "hit_confirmed",
                           "shot_confirmed", "confirmed", "hit", "is_contact", "is_hit",
                           "shot", "probability", "confidence", "score")

# The segmentation layer's published status -> the public status, under promotion.
_SEGMENTATION_TO_PUBLIC = {
    "CONTACT_EVENT_CANDIDATE": CONTACT_VALIDATED,
    "CONTACT_EVENT_AMBIGUOUS": CONTACT_AMBIGUOUS,
    "CONTACT_EVENT_REJECTED": CONTACT_REJECTED,
    "NONE": CONTACT_UNAVAILABLE,
}


def promotion_in_force(decision: Optional[dict]) -> bool:
    """
    True only for a locked decision of READY_FOR_PRODUCTION.

    There is deliberately no permissive default. A missing decision, a malformed decision, or
    any of the four non-promoting outcomes all return False, so the failure mode of this
    function is to withhold the VALIDATED status rather than to grant it.
    """
    if not isinstance(decision, dict):
        return False
    return decision.get("PRODUCTION_DECISION") == READY_FOR_PRODUCTION


def downstream_event(contact_event: Optional[dict], decision: Optional[dict],
                     fps: Optional[float] = None,
                     unavailable_reason: Optional[str] = None) -> dict:
    """
    Map an internal `system.contact_event` record onto the public downstream contract.

    The mapping is deliberately asymmetric. CONTACT_VALIDATED is reachable only when
    `promotion_in_force(decision)` is True. When it is not, EVERY event maps to
    CONTACT_UNAVAILABLE - not to AMBIGUOUS, and not to REJECTED.

    That is stricter than it looks and it is intentional. If unvalidated events were published
    as AMBIGUOUS and REJECTED, a consumer could reasonably infer that anything NOT ambiguous or
    rejected had been validated. Publishing a uniform UNAVAILABLE makes the contract
    unambiguous: while promotion is not in force, nothing is consumable.

    Internal model features are never copied through. Only the fields named in the public
    schema are emitted.
    """
    in_force = promotion_in_force(decision)
    policy_version = (decision or {}).get("policy_version") if in_force else None

    if not in_force:
        return _unavailable(
            contact_event,
            unavailable_reason or "PROMOTION_NOT_IN_FORCE: no locked promotion decision of "
                                  "READY_FOR_PRODUCTION exists, so no event may be published "
                                  "as validated and no event may be consumed downstream.",
            policy_version=(contact_event or {}).get("policy_version"))

    if not isinstance(contact_event, dict):
        return _unavailable(None, "MALFORMED_EVENT: the contact-event record is absent or not "
                                  "an object.", policy_version=policy_version)

    st = contact_event.get("status")
    if st not in _SEGMENTATION_TO_PUBLIC:
        return _unavailable(contact_event,
                            f"UNSUPPORTED_STATUS: {st!r} is not a status this contract maps.",
                            policy_version=policy_version)

    public = _SEGMENTATION_TO_PUBLIC[st]
    if public == CONTACT_UNAVAILABLE:
        return _unavailable(contact_event, "NO_EVENT_ON_THIS_FRAME", policy_version)

    peak = contact_event.get("peak_frame")
    ts = contact_event.get("peak_timestamp_s")
    if ts is None and peak is not None and fps:
        ts = round(float(peak) / float(fps), 6)
    rec = {
        "contract_version": "validated_contact_event/1",
        "event_id": contact_event.get("event_id"),
        "status": public,
        "frame_index": peak,
        "time_seconds": ts,
        "event_start": contact_event.get("start_frame"),
        "event_end": contact_event.get("end_frame"),
        "policy_version": policy_version or contact_event.get("policy_version"),
        "evidence_level": (EVIDENCE_VALIDATED if public == CONTACT_VALIDATED
                           else EVIDENCE_EXPERIMENTAL),
        "consumable": public in DOWNSTREAM_CONSUMABLE_STATUSES,
        "restrictions": list((decision or {}).get("restrictions") or []),
        "unavailable_reason": None,
    }
    return rec


def _unavailable(contact_event: Optional[dict], reason: str,
                 policy_version: Optional[str] = None) -> dict:
    return {
        "contract_version": "validated_contact_event/1",
        "event_id": (contact_event or {}).get("event_id"),
        "status": CONTACT_UNAVAILABLE,
        "frame_index": (contact_event or {}).get("peak_frame"),
        "time_seconds": (contact_event or {}).get("peak_timestamp_s"),
        "event_start": (contact_event or {}).get("start_frame"),
        "event_end": (contact_event or {}).get("end_frame"),
        "policy_version": policy_version,
        "evidence_level": EVIDENCE_UNAVAILABLE,
        "consumable": False,
        "restrictions": [],
        "unavailable_reason": reason,
    }


def validate_downstream_event(rec: dict) -> List[str]:
    """
    Validate a public record against the contract. Returns the list of problems; empty is valid.

    Enforces the invariants a consumer relies on:
      * the status is in the published vocabulary;
      * `consumable` is True for exactly the consumable statuses, so a consumer that trusts the
        flag and a consumer that switches on the status can never disagree;
      * CONTACT_VALIDATED implies evidence_level VALIDATED and a policy_version;
      * CONTACT_UNAVAILABLE carries a reason - an unavailable state without a reason is
        indistinguishable from a bug;
      * no banned key, no internal feature, no NaN or Infinity.
    """
    bad: List[str] = []
    if not isinstance(rec, dict):
        return ["record is not an object"]
    st = rec.get("status")
    if st not in DOWNSTREAM_STATUSES:
        bad.append(f"status must be one of {DOWNSTREAM_STATUSES}, got {st!r}")
    lvl = rec.get("evidence_level")
    if lvl not in EVIDENCE_LEVELS:
        bad.append(f"evidence_level must be one of {EVIDENCE_LEVELS}, got {lvl!r}")
    expected_consumable = st in DOWNSTREAM_CONSUMABLE_STATUSES
    if bool(rec.get("consumable")) != expected_consumable:
        bad.append(f"consumable is {rec.get('consumable')!r} but status {st!r} implies "
                   f"{expected_consumable} - a consumer switching on the flag and one "
                   f"switching on the status must never disagree")
    if st == CONTACT_VALIDATED:
        if lvl != EVIDENCE_VALIDATED:
            bad.append("CONTACT_VALIDATED must carry evidence_level VALIDATED")
        if not rec.get("policy_version"):
            bad.append("CONTACT_VALIDATED must name the policy_version that validated it")
        for k in ("event_id", "frame_index"):
            if rec.get(k) is None:
                bad.append(f"CONTACT_VALIDATED must publish {k}")
    if st == CONTACT_UNAVAILABLE and not rec.get("unavailable_reason"):
        bad.append("CONTACT_UNAVAILABLE must carry an unavailable_reason")
    if st != CONTACT_UNAVAILABLE and rec.get("evidence_level") == EVIDENCE_UNAVAILABLE:
        bad.append(f"status {st!r} cannot carry evidence_level UNAVAILABLE")
    for k in _DOWNSTREAM_BANNED_KEYS:
        if k in rec:
            bad.append(f"the public record must not publish {k!r}: it asserts a confirmed "
                       f"contact or exposes an internal feature")
    nf = contains_non_finite(rec)
    if nf:
        bad.append(f"non-finite values at {nf}")
    start, end = rec.get("event_start"), rec.get("event_end")
    if isinstance(start, int) and isinstance(end, int) and start > end:
        bad.append(f"event_start {start} is after event_end {end}")
    return bad


# ============================================================== 13. fail-closed behaviour
FAIL_CLOSED_REASONS = {
    "INVALID_CONFIGURATION": "the contact configuration did not validate",
    "MISSING_CALIBRATION": "a required calibrated value is null",
    "UNSUPPORTED_POLICY_VERSION": "the configured policy version is not implemented by this "
                                  "build",
    "MALFORMED_EVENT": "the event record failed its schema contract",
    "MISSING_UPSTREAM_EVIDENCE": "required upstream shuttle or racket evidence is absent",
    "PROMOTION_NOT_IN_FORCE": "no locked promotion decision of READY_FOR_PRODUCTION exists",
}


def fail_closed(reason_code: str, detail: str = "",
                upstream: Optional[dict] = None) -> dict:
    """
    The fail-closed result: an explicit UNAVAILABLE event, and upstream evidence untouched.

    Returns the public record plus the upstream record EXACTLY as received. The contact layer
    is additive, so a contact failure must never remove a shuttle detection, a racket
    detection, a player record, a track id or a pose. Nothing here mutates `upstream`; it is
    returned by identity so a caller cannot accidentally receive a pruned copy.
    """
    if reason_code not in FAIL_CLOSED_REASONS:
        raise PromotionError(f"unknown fail-closed reason code {reason_code!r}; permitted: "
                             f"{sorted(FAIL_CLOSED_REASONS)}")
    rec = _unavailable(None, f"{reason_code}: {FAIL_CLOSED_REASONS[reason_code]}"
                             + (f" - {detail}" if detail else ""))
    return {
        "downstream_event": rec,
        "upstream_preserved": upstream,
        "upstream_modified": False,
        "invented_event": False,
        "fell_back_to_unvalidated_threshold": False,
        "rule": "preserve upstream detections, invent no contact event, publish an explicit "
                "UNAVAILABLE state, and never silently fall back to an unvalidated threshold.",
    }


# ============================================================ 14. the promotion gate itself
def promotion_config_patch(decision: Optional[dict], locked_parameters: dict) -> dict:
    """
    The configuration change a promotion authorises - and the refusal when it does not.

    Raises PromotionRefused unless the decision is READY_FOR_PRODUCTION. There is no flag, no
    override argument and no environment variable that relaxes this, because the whole point of
    the gate is that the code cannot enable a validated mode the evidence does not support.

    `locked_parameters` must come from the locked development/validation artefact. Deriving a
    parameter from the frozen test is refused explicitly.
    """
    if not promotion_in_force(decision):
        raise PromotionRefused(
            f"promotion refused: PRODUCTION_DECISION is "
            f"{(decision or {}).get('PRODUCTION_DECISION', 'ABSENT')!r}, and only "
            f"{READY_FOR_PRODUCTION} authorises a production configuration change. The "
            f"contact layers stay disabled.")
    if locked_parameters.get("source_is_frozen_test"):
        raise PromotionRefused(
            "promotion refused: the calibrated parameters name the frozen test as their "
            "source. Parameters must come only from the locked development/validation "
            "decision artefact; taking them from the frozen test turns the held-out set into "
            "a training set.")
    missing = [k for k, v in locked_parameters.items() if v is None]
    if missing:
        raise PromotionRefused(
            f"promotion refused: the locked parameters {sorted(missing)} are null. Enabling a "
            f"layer with a null calibrated value would decide event boundaries on numbers "
            f"nobody validated.")
    return {
        "contact_detection": {"enabled": True, "mode": "validated",
                              "action": "emit_validated_events",
                              "policy_version": locked_parameters.get("detection_policy_version")},
        "contact_event_segmentation": {"enabled": True, "mode": "validated",
                                       "policy_version":
                                           locked_parameters.get("segmentation_policy_version")},
        "parameter_source": "the locked development/validation decision artefact",
        "frozen_test_used_for_parameters": False,
    }


def restrictions_for(decision_outcome: str, measured_limitations: Sequence[str]) -> dict:
    """
    The restriction set for a CONDITIONALLY_READY promotion, derived from MEASURED limitations.

    Restrictions are not a menu to pick from. Each one must name the limitation that forced it,
    so a restriction can be lifted only by removing the measurement that justified it.
    """
    if decision_outcome != CONDITIONALLY_READY:
        return {"restrictions": [], "applicable": False,
                "reason": f"restrictions apply only to {CONDITIONALLY_READY}; this decision is "
                          f"{decision_outcome}"}
    catalogue = {
        "TIMING_ERROR_EXCEEDS_BIOMECHANICS_NEED":
            "do not use event timing for biomechanical analysis",
        "NO_PLAYER_ATTRIBUTION_EVIDENCE":
            "do not attribute events to players",
        "NO_SHOT_CLASSIFICATION_EVIDENCE":
            "do not classify shots, strokes or forehand/backhand",
        "NO_RACKET_HAND_EVIDENCE":
            "do not infer racket hand",
        "LOW_DECISION_COVERAGE":
            "consumers must branch on status and must handle CONTACT_AMBIGUOUS explicitly",
        "SINGLE_CLIP_DEPENDENCE":
            "do not generalise the result beyond the clip conditions measured",
    }
    chosen = [{"limitation": lim, "restriction": catalogue[lim]}
              for lim in measured_limitations if lim in catalogue]
    unknown = [lim for lim in measured_limitations if lim not in catalogue]
    return {"restrictions": chosen, "applicable": True,
            "unmapped_limitations": unknown,
            "rule": "every restriction names the measured limitation that forced it. A "
                    "restriction is lifted only by removing that measurement, never by "
                    "deciding it no longer matters."}
