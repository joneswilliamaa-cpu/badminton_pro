"""
CONTACT_EVENT_PROMOTION_POLICY_COMPLETION + PROMOTION_DECISION_LOCK + ONE_TIME_FROZEN_EVALUATION.

THE ONE-WAY PIPELINE THIS MODULE ENFORCES

    development / validation evidence
        -> policy derivation
        -> complete policy
        -> policy lock
        -> input digest lock
        -> frozen integrity check
        -> open frozen test ONCE
        -> measure
        -> automatic decision

    The reverse arrow - frozen results -> thresholds -> re-run - is not implementable with this
    module. There is no function that writes a threshold, no function that re-opens the frozen
    test, and no argument anywhere named force, override, ignore_failure or promote_anyway. A
    blocked gate raises.

WHAT "NO OVERRIDE" MEANS CONCRETELY
    * `lock_policy` raises PolicyIncomplete unless `validate_contact_promotion_policy` returns
      no problems. It cannot be told to skip validation.
    * `open_frozen_evaluation_once` raises FrozenAccessViolation unless the integrity audit
      passes AND the effective access count is 0. It takes no bypass parameter.
    * `automatic_decision` is a pure function of the locked policy and the frozen artefact. It
      accepts no decision hint and returns no field a caller may edit and still reproduce.
    * `production_config_patch` raises ConfigError unless the decision is PROMOTED.

THE ACCESS BUDGET IS SINGLE AND SHARED
    There is ONE frozen test. Two access logs exist on disk for historical reasons, so the
    effective count is the MAXIMUM of both and a disagreement between them is an integrity
    failure. Two logs for one resource would otherwise be two budgets.

NULL IS A REAL ANSWER
    A required threshold that cannot be validly derived is left null, which makes the policy
    incomplete, which makes the lock impossible, which leaves the frozen budget unspent. That
    chain is the intended behaviour, not a limitation.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from typing import Dict, List, Optional, Sequence, Tuple

from . import contact_event_metrics as M

NOT_MEASURED = "NOT_MEASURED"
NOT_APPLICABLE = "NOT_APPLICABLE"
UNKNOWN = "UNKNOWN"

POLICY_VERSION = "contact_promotion_policy/1"
EVALUATOR_VERSION = "contact_frozen_evaluator/1"

# ------------------------------------------------------------------------------- states
POLICY_DRAFT = "DRAFT"
POLICY_LOCKED = "LOCKED"
POLICY_STATES = (POLICY_DRAFT, POLICY_LOCKED)

LABEL_EVIDENCE_SUFFICIENT = "SUFFICIENT"
LABEL_EVIDENCE_INSUFFICIENT = "INSUFFICIENT"

REFUSED_INSUFFICIENT_EVIDENCE = "REFUSED_INSUFFICIENT_EVIDENCE"

FROZEN_INTEGRITY_PASS = "PASS"
FROZEN_INTEGRITY_FAILED = "FAILED"

FROZEN_REFUSED = "REFUSED_NOT_OPENED"
FROZEN_OPENED = "OPENED"

PROMOTED = "PROMOTED"
NOT_PROMOTED = "NOT_PROMOTED"
REFUSED = "REFUSED"
DECISION_STATES = (PROMOTED, NOT_PROMOTED, REFUSED)

GENERALIZATION_LIMITED = "LIMITED"
GENERALIZATION_ADEQUATE = "ADEQUATE"


class PolicyError(Exception):
    """A promotion-policy precondition is violated. Always raised, never warned."""


class PolicyIncomplete(PolicyError):
    """The policy cannot be locked because it is not complete."""


class LockViolation(PolicyError):
    """A locked input changed, so the lock no longer describes what would be evaluated."""


class FrozenAccessViolation(PolicyError):
    """Something tried to open the frozen test when it must not be opened."""


class PromotionGateError(PolicyError):
    """Something tried to act on a promotion the automatic decision did not grant."""


# ============================================================================== digests
def canonical_digest(obj) -> str:
    """SHA-256 over canonical JSON. Content-stable, so a reformat does not break a lock but a
    changed value does."""
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def digest_file(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_json(path: str):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                                    # noqa: BLE001
        return None


def non_finite(obj, path: str = "") -> List[str]:
    bad: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            bad.extend(non_finite(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            bad.extend(non_finite(v, f"{path}[{i}]"))
    elif isinstance(obj, float) and not math.isfinite(obj):
        bad.append(path or "<root>")
    return bad


# ============================================================ STEP 1: the corpus audit
# The minimum evidence required before a promotion policy may even be DERIVED. These are
# structural prerequisites, not accuracy thresholds - they say what must EXIST, not how good it
# must be, so declaring them here is not authoring an acceptance bar.
CORPUS_PREREQUISITES = {
    "settled_labels_present": "at least one settled ground-truth label, because a policy whose "
                              "thresholds are compared against nothing cannot be validated",
    "independent_reviewers": "at least two independent human reviewers, because a single "
                             "opinion is not ground truth and agreement is otherwise "
                             "unmeasurable",
    "annotation_protocol_declares_its_own_precision":
        "the annotation protocol must state the temporal precision it supports, because the "
        "event matching tolerance must dominate the annotation's own precision. A tolerance "
        "tighter than the annotation measures the annotation, not the model",
    "frozen_split_free_of_selection_history":
        "no clip in the frozen test may have been used to select any calibrated parameter of "
        "the layers under evaluation, or the frozen test measures the operating point on its "
        "own fitting data",
}


def audit_label_corpus(root: str) -> dict:
    """
    STEP 1. Audit every annotation artefact at PHYSICAL EVENT level and decide whether a
    promotion policy may be derived at all.

    Deliberately audits at event level. 66 review packets correspond to 45 physical incidents,
    so a packet-level count over-states the evidence by 46.7% and a packet-level interval is
    several times too narrow.

    Also cross-checks the frozen split against the SELECTION HISTORY of the layers being
    evaluated. That check exists because a frozen split can be perfectly clip-disjoint and
    still be worthless: if its clips are the ones the thresholds were fitted on, the "held-out"
    measurement is a measurement on training data.
    """
    groups = read_json(os.path.join(root, "CONTACT_EVENT_GROUPS.json")) or {}
    split = read_json(os.path.join(root, "CONTACT_SPLIT_MANIFEST.json")) or {}
    agree = read_json(os.path.join(root, "CONTACT_INTER_REVIEWER_AGREEMENT.json")) or {}
    adj = read_json(os.path.join(root, "CONTACT_ADJUDICATION.json")) or {}
    final = read_json(os.path.join(root, "CONTACT_GROUND_TRUTH_FINAL.json")) or {}
    detection = read_json(os.path.join(root, "CONTACT_DETECTION_MODEL.json")) or {}
    seg = read_json(os.path.join(root,
                                "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")) or {}
    key = read_json(os.path.join(root, "outputs", "contact_detection", "keys",
                                 "packet_key.json")) or {}
    registry = read_json(os.path.join(root, "outputs", "contact_ground_truth",
                                      "reviewer_registry.json")) or {}

    grouping = groups.get("grouping") or {}
    group_rows = grouping.get("groups") or []
    p2e = groups.get("packet_to_event") or {}
    strata = {r["packet_id"]: r.get("sampling_stratum") for r in key.get("packets", [])}
    clip_of = {r["packet_id"]: r.get("clip") for r in key.get("packets", [])}

    # ---- settled labels, read the same way the ground-truth workflow reads them
    labels = _settled_labels(root)
    event_labels: Dict[str, List[str]] = {}
    for pid, lab in labels.items():
        event_labels.setdefault(p2e.get(pid, f"UNGROUPED::{pid}"), []).append(lab)

    def event_label(labs: List[str]) -> str:
        s = set(labs)
        if len(s) == 1:
            return labs[0]
        return "UNRESOLVED_CONFLICTING_LABELS"

    resolved = {eid: event_label(labs) for eid, labs in event_labels.items()}
    counts = {
        "CONTACT": sum(1 for v in resolved.values() if v == "CONTACT"),
        "NO_CONTACT": sum(1 for v in resolved.values() if v == "NO_CONTACT"),
        "UNCERTAIN": sum(1 for v in resolved.values() if v == "UNCERTAIN"),
        "UNRESOLVED_CONFLICTING_LABELS": sum(
            1 for v in resolved.values() if v == "UNRESOLVED_CONFLICTING_LABELS"),
    }

    # ---- per-clip distribution of labelled positives and negatives
    clip_of_event = {g["event_group_id"]: g.get("clip") for g in group_rows}
    per_clip: Dict[str, Dict[str, int]] = {}
    for g in group_rows:
        per_clip.setdefault(g.get("clip"), {"events": 0, "CONTACT": 0, "NO_CONTACT": 0,
                                            "UNCERTAIN": 0, "UNLABELLED": 0})
        per_clip[g.get("clip")]["events"] += 1
    for eid, lab in resolved.items():
        c = clip_of_event.get(eid)
        if c in per_clip and lab in per_clip[c]:
            per_clip[c][lab] += 1
    for c, row in per_clip.items():
        row["UNLABELLED"] = row["events"] - (row["CONTACT"] + row["NO_CONTACT"]
                                             + row["UNCERTAIN"])

    total_pos = counts["CONTACT"]
    pos_share = ({c: round(per_clip[c]["CONTACT"] / total_pos, 4) for c in per_clip}
                 if total_pos else {})
    max_pos_share = max(pos_share.values()) if pos_share else None

    # ---- reviewers, agreement, adjudication, provenance
    reviewers = sorted((registry.get("reviewers") or {}).keys())
    rounds = {}
    for r in ("annotation_round_1", "annotation_round_2"):
        d = os.path.join(root, "outputs", "contact_ground_truth", r)
        files = sorted(f for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) \
            else []
        rounds[r] = {"directory_exists": os.path.isdir(d), "reviewer_documents": files,
                     "reviewer_count": len(files)}
    independent_reviewers = len({f for r in rounds.values() for f in r["reviewer_documents"]})

    # ---- event-level structure: duplicates, mixed strata, temporal overlap, leakage
    sizes: Dict[int, int] = {}
    for g in group_rows:
        n = int(g.get("packet_count") or 0)
        sizes[n] = sizes.get(n, 0) + 1
    duplicate_groups = [g["event_group_id"] for g in group_rows
                        if int(g.get("packet_count") or 0) > 1]
    mixed = groups.get("mixed_stratum_groups") or []
    overlap = _temporal_overlap(group_rows, int(grouping.get("max_event_span_frames") or 0))

    leak = split.get("leakage") or {}

    # ---- THE SPLIT PROVENANCE CROSS-CHECK
    provenance = _split_provenance(split, detection, seg, key, clip_of, strata)

    # ---- the prerequisite verdict
    prereq: List[dict] = []

    def need(name, satisfied, measured, note=""):
        prereq.append({"prerequisite": name, "requirement": CORPUS_PREREQUISITES[name],
                       "satisfied": bool(satisfied), "measured": measured, "note": note})

    need("settled_labels_present", len(labels) > 0, len(labels))
    need("independent_reviewers", independent_reviewers >= 2, independent_reviewers,
         "registry holds "
         f"{len(reviewers)} registered reviewer(s); an empty registry structurally blocks an "
         "automated process from writing labels, which is why it is empty")
    protocol = read_json(os.path.join(root, "outputs", "contact_ground_truth",
                                      "annotation_protocol.json"))
    declared_precision = (protocol or {}).get("temporal_precision_frames")
    need("annotation_protocol_declares_its_own_precision",
         declared_precision is not None,
         {"artefact": "outputs/contact_ground_truth/annotation_protocol.json",
          "exists": protocol is not None,
          "temporal_precision_frames": declared_precision},
         "no annotation protocol declares the temporal precision it supports, so the event "
         "matching tolerance cannot be set to a value guaranteed to dominate it. A tolerance "
         "tighter than the annotation measures the annotation, not the model."
         if declared_precision is None else
         f"the protocol declares a temporal precision of {declared_precision} frame(s), so a "
         f"matching tolerance at or above it is derivable")
    need("frozen_split_free_of_selection_history",
         provenance["frozen_split_free_of_selection_history"],
         {"frozen_test_clips": provenance["frozen_test_clips"],
          "clips_used_to_select_parameters": provenance["selection_clips"],
          "contaminated_frozen_clips": provenance["contaminated_frozen_clips"]},
         provenance["verdict_note"])

    unsatisfied = [p["prerequisite"] for p in prereq if not p["satisfied"]]
    evidence = (LABEL_EVIDENCE_SUFFICIENT if not unsatisfied
                else LABEL_EVIDENCE_INSUFFICIENT)

    doc = {
        "audit_version": POLICY_VERSION,
        "evaluation_unit": "PHYSICAL_EVENT_GROUP",
        "evaluation_unit_note":
            "66 review packets correspond to 45 physical incidents. A packet-level count "
            "over-states the evidence by 46.7% and a packet-level interval is several times "
            "too narrow, so every quantity here is per event group.",

        "physical_event_groups": int(grouping.get("event_groups") or 0),
        "packets": int(grouping.get("packets") or 0),
        "packets_per_event_group_distribution": {str(k): v for k, v in sorted(sizes.items())},
        "event_groups_with_more_than_one_packet": len(duplicate_groups),
        "duplicate_event_groups": duplicate_groups,
        "mixed_stratum_event_groups": len(mixed),
        "mixed_stratum_note":
            "a mixed-stratum group holds the SAME physical incident as both a model hit and a "
            "model miss. Scored per packet it would count as both, which is why scoring is per "
            "event group.",
        "temporal_overlap_between_event_groups": overlap,

        "label_counts_by_event": counts,
        "settled_labels_by_packet": len(labels),
        "labelled_event_groups": len(resolved),
        "unlabelled_event_groups": int(grouping.get("event_groups") or 0) - len(resolved),

        "clips": sorted(per_clip),
        "clip_count": len(per_clip),
        "per_clip": per_clip,
        "positive_event_share_by_clip": pos_share,
        "max_fraction_of_positives_from_one_clip": max_pos_share,
        "negative_events_present_in_clips": sorted(c for c, r in per_clip.items()
                                                   if r["NO_CONTACT"] > 0),

        "reviewers": {
            "registered": reviewers,
            "registered_count": len(reviewers),
            "independent_reviewers_with_annotations": independent_reviewers,
            "rounds": rounds,
            "at_least_two_independent_reviewers": independent_reviewers >= 2,
        },
        "agreement": {
            "MULTI_REVIEWER_AGREEMENT": agree.get("MULTI_REVIEWER_AGREEMENT", NOT_MEASURED),
            "statistic": agree.get("agreement_statistic"),
            "available": agree.get("MULTI_REVIEWER_AGREEMENT") not in (None, NOT_MEASURED),
        },
        "adjudication": {
            "ADJUDICATION": adj.get("ADJUDICATION", NOT_APPLICABLE),
            "adjudicated": adj.get("adjudicated", 0),
            "originals_immutable": (adj.get("original_annotations_immutable") or {})
            .get("immutable"),
            "available": bool(adj.get("adjudicated")),
        },
        "label_provenance": {
            "rule": "a settled label is an adjudicated label, else a label BOTH independent "
                    "reviewers gave. Never a single reviewer's opinion and never a default.",
            "sources_present": {
                "annotation_round_1": rounds["annotation_round_1"]["reviewer_count"],
                "annotation_round_2": rounds["annotation_round_2"]["reviewer_count"],
                "adjudications": adj.get("adjudicated", 0),
            },
            "labels_invented_by_this_workflow": 0,
            "agreement_fabricated_by_this_workflow": False,
        },

        "cross_split_leakage": {
            "event_leakage": leak.get("event_leakage"),
            "clip_leakage": leak.get("clip_leakage"),
            "leakage_free": leak.get("leakage_free"),
            "clip_disjoint": split.get("clip_disjoint"),
        },
        "split_provenance": provenance,

        "annotation_protocol": {
            "artefact": "outputs/contact_ground_truth/annotation_protocol.json",
            "exists": protocol is not None,
            "temporal_precision_frames": declared_precision,
            "why_it_gates_the_timing_dimension":
                "the matching tolerance that separates a true positive from a false positive "
                "must dominate the annotation's own temporal precision. Without a declared "
                "precision, any tolerance chosen could be tighter than the annotation, and the "
                "resulting timing figure would describe the annotation rather than the model.",
        },
        "prerequisites": prereq,
        "unsatisfied_prerequisites": unsatisfied,
        "LABEL_EVIDENCE": evidence,
        "POLICY_STATE": (REFUSED_INSUFFICIENT_EVIDENCE
                         if evidence == LABEL_EVIDENCE_INSUFFICIENT else "DERIVABLE"),
        "policy_derivation_permitted": evidence == LABEL_EVIDENCE_SUFFICIENT,
        "refusal_rule": "when the available evidence cannot support a valid policy the correct "
                        "result is REFUSED_INSUFFICIENT_EVIDENCE. Inventing thresholds to "
                        "continue would produce a policy whose only property is that it can be "
                        "written down.",
    }
    return doc


def _settled_labels(root: str) -> Dict[str, str]:
    """An adjudicated label, else a label both independent reviewers gave. Never a guess."""
    from . import contact_ground_truth as G
    gt = os.path.join(root, "outputs", "contact_ground_truth")
    r1, r2 = G.load_round(gt, G.ROUND_1), G.load_round(gt, G.ROUND_2)
    out: Dict[str, str] = {}
    if r1 and r2:
        a = {x["packet_id"]: x for x in r1[sorted(r1)[0]]["annotations"] if x["valid"]}
        b = {x["packet_id"]: x for x in r2[sorted(r2)[0]]["annotations"] if x["valid"]}
        for pid in set(a) & set(b):
            if a[pid]["label"] == b[pid]["label"]:
                out[pid] = a[pid]["label"]
    adj = read_json(os.path.join(root, "CONTACT_ADJUDICATION.json")) or {}
    for r in adj.get("adjudications", []):
        out[r["packet_id"]] = r["final_label"]
    return out


def _temporal_overlap(group_rows: Sequence[dict], span: int) -> dict:
    """
    Do two distinct event groups sit close enough in time to be the same incident?

    If they do, the grouping under-merged and the two groups are not independent samples. The
    threshold is the grouping's OWN span, taken from the artefact, so this check cannot disagree
    with the grouping it audits.
    """
    by_clip: Dict[str, List[Tuple[int, str]]] = {}
    for g in group_rows:
        frames = g.get("centre_frames") or []
        if frames:
            by_clip.setdefault(g.get("clip"), []).append((min(frames), g["event_group_id"]))
            by_clip[g.get("clip")].append((max(frames), g["event_group_id"]))
    close: List[dict] = []
    for clip, rows in by_clip.items():
        rows = sorted(rows)
        for i in range(len(rows) - 1):
            (f1, a), (f2, b) = rows[i], rows[i + 1]
            if a != b and (f2 - f1) <= span:
                close.append({"clip": clip, "group_a": a, "group_b": b,
                              "frame_distance": f2 - f1})
    return {
        "span_frames_used": span,
        "span_source": "the grouping artefact's own max_event_span_frames, so this check cannot "
                       "disagree with the grouping it audits",
        "adjacent_group_pairs_within_span": len(close),
        "pairs": close[:40],
        "interpretation": "a pair within the span means two DISTINCT groups sit close enough to "
                          "be one incident, so the grouping may have under-merged and the two "
                          "groups are not independent samples.",
    }


def _split_provenance(split: dict, detection: dict, seg: dict, key: dict,
                      clip_of: Dict[str, str], strata: Dict[str, str]) -> dict:
    """
    Cross-check the frozen split against the SELECTION HISTORY of the layers under evaluation.

    A frozen split can be flawlessly clip-disjoint and still be useless. What matters for a
    held-out measurement is not only that the frozen clips are absent from the OTHER half of
    this split, but that they were never used to CHOOSE any parameter of the thing being
    measured. That history lives in the layers' own decision artefacts, so it is read from
    there rather than assumed.
    """
    frozen_clips = sorted((split.get("frozen_test") or {}).get("clips") or [])
    dev_clips = sorted((split.get("development") or {}).get("clips") or [])

    det_split = detection.get("split") or {}
    selection_clips = sorted(det_split.get("development") or [])
    validation_clips = sorted(det_split.get("validation") or [])
    det_frozen = sorted(det_split.get("frozen_test") or [])

    contaminated = sorted(set(frozen_clips) & set(selection_clips))
    validation_in_frozen = sorted(set(frozen_clips) & set(validation_clips))

    # which upstream parameters were selected on those clips
    rules = detection.get("selection_rules") or {}
    fitted_on_development = sorted(k for k, v in rules.items()
                                  if str((v or {}).get("split", "")).startswith("development"))

    # the second layer inherits the contamination through its structural derivation
    seg_derivation = seg.get("parameter_derivation") or {}
    seg_inherited = sorted(k for k, v in seg_derivation.items()
                           if "upstream" in str((v or {}).get("derivation", "")).lower()
                           or "pre " in str((v or {}).get("derivation", "")).lower())

    # a second, independent split definition also exists on disk
    key_split = {r["packet_id"]: r.get("split") for r in key.get("packets", [])}
    key_clip_to_split: Dict[str, set] = {}
    for pid, sp in key_split.items():
        key_clip_to_split.setdefault(clip_of.get(pid), set()).add(sp)
    key_map = {c: sorted(v) for c, v in key_clip_to_split.items() if c}

    manifest_map = {}
    for pid_list, name in (((split.get("packet_ids") or {}).get("development") or [],
                            "development"),
                           ((split.get("packet_ids") or {}).get("frozen_test") or [],
                            "frozen_test")):
        for pid in pid_list:
            manifest_map[pid] = name
    disagreements = [pid for pid in manifest_map
                     if key_split.get(pid) and key_split[pid] != manifest_map[pid]]

    free = not contaminated
    if contaminated:
        note = (f"THE FROZEN TEST IS CONTAMINATED BY SELECTION HISTORY. The frozen clips "
                f"{contaminated} are exactly the clips on which the contact-detection "
                f"operating point was SELECTED ({selection_clips}). Every calibrated threshold "
                f"in that layer - {fitted_on_development} - was fitted on them, and the "
                f"segmentation layer's spans {seg_inherited} are derived from those same "
                f"numbers. Opening this frozen test would measure the operating point on its "
                f"own fitting data, so the result would be optimistically biased and would not "
                f"be a held-out measurement.")
    else:
        note = ("no frozen clip appears in the selection history of either layer, so the frozen "
                "test is genuinely held out.")

    eligible = sorted(set(frozen_clips + dev_clips) - set(selection_clips)
                      - set(validation_clips))
    return {
        "frozen_test_clips": frozen_clips,
        "development_clips": dev_clips,
        "selection_clips": selection_clips,
        "validation_clips": validation_clips,
        "upstream_declared_frozen_clips": det_frozen,
        "contaminated_frozen_clips": contaminated,
        "validation_clips_inside_the_frozen_test": validation_in_frozen,
        "upstream_parameters_fitted_on_selection_clips": fitted_on_development,
        "segmentation_parameters_inheriting_those_numbers": seg_inherited,
        "frozen_split_free_of_selection_history": free,
        "verdict_note": note,
        "second_split_definition_on_disk": {
            "artefact": "outputs/contact_detection/keys/packet_key.json",
            "clip_to_split": key_map,
            "packets_where_the_two_definitions_disagree": len(disagreements),
            "why_it_matters": "two split definitions for one corpus are two different held-out "
                              "sets. Exactly one may be pinned by the lock, and the pinned one "
                              "must be the one free of selection history.",
        },
        "clips_eligible_for_a_frozen_test": eligible,
        "eligible_clip_count": len(eligible),
        "eligibility_rule": "a clip may serve in the frozen test only if it was used neither to "
                            "select nor to validate any calibrated parameter of the layers "
                            "under evaluation.",
    }


# ================================================ STEPS 2-3: dimensions and their derivation
# The nine dimensions a promotion policy must declare. Absence of any one is a completeness
# failure, not a warning.
REQUIRED_DIMENSIONS = ("precision", "recall", "f1", "decision_coverage", "ambiguity_rate",
                       "timing_accuracy", "clip_generalization", "sample_adequacy",
                       "frozen_integrity")

# Every field each dimension must carry. A dimension missing any of these is under-specified,
# and an under-specified metric is one that can be computed two ways and reported whichever way
# looks better.
DIMENSION_REQUIRED_FIELDS = (
    "dimension", "required", "definition", "evaluation_unit", "numerator", "denominator",
    "positive_class", "ambiguous_ground_truth_handling", "ambiguous_prediction_handling",
    "unavailable_prediction_handling", "threshold", "comparison", "threshold_origin",
    "threshold_source_artefact", "threshold_source_split", "derivation_method",
    "derived_before_frozen_access", "evaluation_method", "frozen_access_required",
)

# Permitted provenance for a threshold. Anything else, and in particular anything naming the
# frozen split, is rejected by the validator.
THRESHOLD_ORIGINS = (
    "DERIVED_FROM_DEVELOPMENT",
    "DERIVED_FROM_VALIDATION",
    "PRE_EXISTING_APPROVED_REQUIREMENT",
    "PRODUCT_REQUIREMENT",
    # The honest state for a bar nobody with authority has set yet. A dimension in this state
    # has threshold null, so it cannot pass and cannot be locked.
    "REQUIRES_PRODUCT_OWNER_APPROVAL",
)

# Origins that can never support a lock, because they name no authority and no data.
NON_LOCKABLE_ORIGINS = ("REQUIRES_PRODUCT_OWNER_APPROVAL",)

# Tokens that disqualify a THRESHOLD_SOURCE_SPLIT: the split field records which data produced
# the number, so any of these there means the bar was chosen after seeing the answer.
FROZEN_SPLIT_TOKENS = ("frozen", "held_out", "held-out", "test_set", "test split")

# Frozen RESULT artefacts by name. Checked against threshold_source_artefact. Deliberately NOT a
# bare "frozen" match: the frozen_integrity dimension's own source legitimately names frozen
# integrity, and flagging it would flag the prohibition rather than a violation.
FROZEN_RESULT_ARTEFACTS_NAMED = ("contact_frozen_evaluation", "contact_frozen_metrics",
                                 "frozen_predictions", "frozen_metric", "frozen_error_analysis",
                                 "frozen_predicted_events")

# Kept for callers and tests that enumerate the union of both rules.
FROZEN_SOURCE_TOKENS = FROZEN_SPLIT_TOKENS + FROZEN_RESULT_ARTEFACTS_NAMED

# Phrases that void a policy's authority wherever they appear in it.
DISCLAIMER_PHRASES = ("proposed", "not used to promote", "not used for promotion",
                      "placeholder", "example only", "tbd", "to be decided", "todo",
                      "for illustration")

COMPARISONS = (">=", "<=", "==", ">", "<")


def dimension(**fields) -> dict:
    """
    Build one fully specified dimension, refusing to build an under-specified one.

    Raises rather than defaulting: a dimension that silently acquired a default numerator would
    define a metric nobody chose.
    """
    missing = [f for f in DIMENSION_REQUIRED_FIELDS if f not in fields]
    if missing:
        raise PolicyError(f"dimension {fields.get('dimension')!r} is missing required fields "
                          f"{missing}")
    unknown = [k for k in fields if k not in DIMENSION_REQUIRED_FIELDS
               and k not in ("candidate_threshold", "candidate_threshold_provenance",
                             "rationale", "advisory_note", "sub_criteria")]
    if unknown:
        raise PolicyError(f"dimension {fields.get('dimension')!r} carries unknown fields "
                          f"{unknown}")
    if fields["comparison"] not in COMPARISONS:
        raise PolicyError(f"dimension {fields['dimension']!r} has comparison "
                          f"{fields['comparison']!r}, not one of {COMPARISONS}")
    if fields["threshold_origin"] not in THRESHOLD_ORIGINS:
        raise PolicyError(f"dimension {fields['dimension']!r} has threshold_origin "
                          f"{fields['threshold_origin']!r}, not one of {THRESHOLD_ORIGINS}")
    return dict(fields)


_EVENT = "PHYSICAL_EVENT_GROUP"
_NO_OWNER = "REQUIRES_PRODUCT_OWNER_APPROVAL"
_NO_SOURCE = ("NONE. This repository contains no approved contact-accuracy requirement and no "
              "documented product constraint on contact accuracy. An audit of every prior "
              "decision lock found contact accuracy recorded as NOT_MEASURED throughout.")


def build_policy(audit: dict, root: str) -> dict:
    """
    STEP 2 + STEP 3. Construct the policy from ALLOWED pre-frozen evidence only.

    Every dimension is fully specified: definition, unit, numerator, denominator, positive
    class, and the treatment of ambiguous ground truth, ambiguous predictions and unavailable
    predictions. Those are measurement DEFINITIONS and they are derivable now - they say how to
    compute a number, not how large it must be.

    The THRESHOLDS are a different matter. A threshold is an authority statement, and the only
    permitted sources are development data, validation data, a pre-existing APPROVED requirement,
    or a documented product constraint. This repository has none of those for contact accuracy:
    the one existing criteria block disclaims itself with "PROPOSED ... NOT used to promote
    anything now", which makes it explicitly NOT an approved requirement.

    So the accuracy thresholds are left NULL with origin REQUIRES_PRODUCT_OWNER_APPROVAL, and the
    disclaimed numbers are carried as `candidate_threshold` WITH their provenance - visible, so a
    product owner can approve them in one step, and clearly not adopted, because this workflow
    has no authority to approve them on their behalf.

    Two dimensions are genuinely declarable now, because the brief itself states them as
    structural requirements rather than tunable bars: frozen_integrity must be PASS, and the
    structural half of sample_adequacy (two independent reviewers, adjudication complete).
    """
    lock_path = os.path.join(root, "CONTACT_EVALUATION_DECISION_LOCK.json")
    prior = read_json(lock_path) or {}
    prior_criteria = prior.get("acceptance_criteria") or {}
    prior_prov = {
        "artefact": "CONTACT_EVALUATION_DECISION_LOCK.json",
        "artefact_sha256": digest_file(lock_path),
        "block": "acceptance_criteria",
        "recorded_source_field": prior_criteria.get("source"),
        "status": "NOT AN APPROVED REQUIREMENT. The block disclaims its own authority, so its "
                  "values are carried here as candidates for approval and are NOT adopted as "
                  "thresholds.",
        "written_before_frozen_access": True,
        "written_before_frozen_access_evidence":
            "the frozen access count is 0 and has never been anything else, so no value in that "
            "block can have been chosen against a frozen result",
    }

    def candidate(*path):
        node = prior_criteria
        for p in path:
            node = (node or {}).get(p) if isinstance(node, dict) else None
        return node

    dims = [
        dimension(
            dimension="precision",
            required=True,
            definition="event-level precision: of the contact events the system emits as a "
                       "definitive contact claim, the fraction that match a ground-truth "
                       "CONTACT event under the locked matching tolerance",
            evaluation_unit=_EVENT,
            numerator="matched definitive predicted events (TP)",
            denominator="TP + FP, where FP is a definitive predicted event matching no "
                        "ground-truth CONTACT event",
            positive_class="ground-truth CONTACT",
            ambiguous_ground_truth_handling="EXCLUDE_FROM_PRECISION_AND_REPORT_SEPARATELY - a "
                                            "reviewer who could not tell has not said the "
                                            "prediction is wrong",
            ambiguous_prediction_handling="NOT_A_PREDICTION - a predicted AMBIGUOUS event makes "
                                          "no contact claim, so it is excluded from precision "
                                          "and counted in ambiguity_rate and decision_coverage "
                                          "instead",
            unavailable_prediction_handling="NOT_A_PREDICTION - CONTACT_UNAVAILABLE asserts "
                                            "nothing and is counted only in decision_coverage",
            threshold=None,
            comparison=">=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact=_NO_SOURCE,
            threshold_source_split="development_validation_only (when a source exists)",
            derivation_method="NONE YET. A precision bar is a product statement about the cost "
                              "of a false contact to the downstream consumer. It cannot be "
                              "derived from development data, because development data says "
                              "what the system DOES, not what it MUST achieve.",
            derived_before_frozen_access=True,
            evaluation_method="greedy-by-distance one-to-one matching within clip at the locked "
                              "tolerance, then TP / (TP + FP); bound on the CLIP-level interval "
                              "lower bound, never the point estimate",
            frozen_access_required=False,
            candidate_threshold=candidate("event_level_precision", "minimum"),
            candidate_threshold_provenance=prior_prov,
            rationale="binds the lower bound of the clip-level interval, because a point "
                      "estimate from a small corpus can clear any bar by chance",
        ),
        dimension(
            dimension="recall",
            required=True,
            definition="event-level recall: of the ground-truth CONTACT events, the fraction "
                       "matched by a definitive predicted event under the locked tolerance",
            evaluation_unit=_EVENT,
            numerator="matched ground-truth CONTACT events (TP)",
            denominator="TP + FN over ground-truth CONTACT events only",
            positive_class="ground-truth CONTACT",
            ambiguous_ground_truth_handling="EXCLUDED from the denominator and reported "
                                            "separately",
            ambiguous_prediction_handling="NOT A RETRIEVAL. A real contact routed to AMBIGUOUS "
                                          "counts against recall, so the layer receives no "
                                          "credit for avoiding a false positive by declining to "
                                          "decide",
            unavailable_prediction_handling="NOT A RETRIEVAL - counts against recall",
            threshold=None,
            comparison=">=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact=_NO_SOURCE,
            threshold_source_split="development_validation_only (when a source exists)",
            derivation_method="NONE YET. A recall bar is a product statement about how many "
                              "real contacts may be missed before the downstream feature is "
                              "not worth shipping.",
            derived_before_frozen_access=True,
            evaluation_method="TP / (TP + FN) at the locked tolerance; bound on the clip-level "
                              "interval lower bound",
            frozen_access_required=False,
            candidate_threshold=candidate("event_level_recall", "minimum"),
            candidate_threshold_provenance=prior_prov,
            rationale="a high-precision layer that finds a third of the contacts is not a "
                      "contact detector, so recall is a required dimension and not advisory",
        ),
        dimension(
            dimension="f1",
            required=True,
            definition="harmonic mean of event-level precision and recall, computed from the "
                       "UNROUNDED precision and recall so rounding never compounds",
            evaluation_unit=_EVENT,
            numerator="2 * precision * recall",
            denominator="precision + recall",
            positive_class="ground-truth CONTACT",
            ambiguous_ground_truth_handling="inherited from precision and recall",
            ambiguous_prediction_handling="inherited from precision and recall",
            unavailable_prediction_handling="inherited from precision and recall",
            threshold=None,
            comparison=">=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact=_NO_SOURCE,
            threshold_source_split="development_validation_only (when a source exists)",
            derivation_method="NONE YET. F1 is reported as a summary and is NOT a substitute "
                              "for the two dimensions it summarises: a policy that binds only "
                              "F1 can be satisfied by trading recall away.",
            derived_before_frozen_access=True,
            evaluation_method="null when either precision or recall is undefined - never zero",
            frozen_access_required=False,
            candidate_threshold=None,
            candidate_threshold_provenance=prior_prov,
            rationale="required, but it never replaces the separate precision and recall bars",
        ),
        dimension(
            dimension="decision_coverage",
            required=True,
            definition="the fraction of ELIGIBLE ground-truth events that receive a usable "
                       "decision under the locked downstream contract - that is, a public "
                       "status the contract marks consumable, or an explicit definitive "
                       "rejection",
            evaluation_unit=_EVENT,
            numerator="eligible ground-truth events on which the system produced a DEFINITIVE "
                      "decision (a consumable contact claim, or an explicit rejection)",
            denominator="eligible ground-truth events = CONTACT + NO_CONTACT events; UNCERTAIN "
                        "ground truth is not eligible because there is no correct decision to "
                        "cover",
            positive_class="not applicable - coverage counts decisions, not correctness",
            ambiguous_ground_truth_handling="EXCLUDED from the denominator, because an event no "
                                            "reviewer could resolve cannot demand a decision",
            ambiguous_prediction_handling="NOT COVERED. This is the whole point of the "
                                          "dimension: a layer can drive precision arbitrarily "
                                          "high by routing everything it is unsure about to "
                                          "AMBIGUOUS, and coverage is what makes that visible",
            unavailable_prediction_handling="NOT COVERED",
            threshold=None,
            comparison=">=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact=_NO_SOURCE + " This dimension was entirely ABSENT from "
                                                   "the prior criteria block, which is one of "
                                                   "the two reasons the previous promotion "
                                                   "workflow refused.",
            threshold_source_split="development_validation_only (when a source exists)",
            derivation_method="NONE YET. Coverage is a product statement about how often the "
                              "downstream consumer may receive no answer at all.",
            derived_before_frozen_access=True,
            evaluation_method="definitive / eligible, reported ALWAYS alongside conditional "
                              "performance; conditional performance may never be quoted without "
                              "it",
            frozen_access_required=False,
            candidate_threshold=None,
            candidate_threshold_provenance=prior_prov,
            rationale="without a coverage bar, precision alone can be satisfied by answering "
                      "almost nothing",
        ),
        dimension(
            dimension="ambiguity_rate",
            required=True,
            definition="the share of emitted events published as AMBIGUOUS, plus the counts of "
                       "real CONTACT and real NO_CONTACT events sent to AMBIGUOUS, plus forced "
                       "decisions on UNCERTAIN ground truth",
            evaluation_unit=_EVENT,
            numerator="events published AMBIGUOUS",
            denominator="all emitted events (AMBIGUOUS + definitive)",
            positive_class="not applicable",
            ambiguous_ground_truth_handling="a definitive prediction on UNCERTAIN truth is "
                                            "counted as a FORCED DECISION and reported; it is "
                                            "never scored as correct or incorrect",
            ambiguous_prediction_handling="THE SUBJECT of this dimension",
            unavailable_prediction_handling="counted separately from AMBIGUOUS - the two mean "
                                            "different things",
            threshold=None,
            comparison="<=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact=_NO_SOURCE,
            threshold_source_split="development_validation_only (when a source exists)",
            derivation_method="NONE YET. The MEASURED corpus-wide ambiguous share is 0.6154 "
                              "(40 of 65 emitted events), which is a GENERATION statistic and "
                              "is recorded as evidence - not as a threshold. Setting the bar "
                              "from the system's own current behaviour would guarantee it "
                              "passes.",
            derived_before_frozen_access=True,
            evaluation_method="rate over emitted events, plus the four against-ground-truth "
                              "counts once labels exist",
            frozen_access_required=False,
            candidate_threshold=candidate("ambiguity_behaviour",
                                          "predicted_ambiguous_share_maximum"),
            candidate_threshold_provenance=prior_prov,
            rationale="ambiguity is a legitimate answer and a poor product. It is bounded, not "
                      "forbidden.",
        ),
        dimension(
            dimension="timing_accuracy",
            required=True,
            definition="absolute event timing error between a predicted event's reference frame "
                       "and its matched ground-truth contact instant, over MATCHED pairs only",
            evaluation_unit=_EVENT,
            numerator="not a ratio - a distribution of |predicted_frame - truth_frame| over "
                      "matched pairs",
            denominator="matched pairs; unmatched predictions have no referent and are excluded "
                        "rather than counted as zero error or as the tolerance",
            positive_class="ground-truth CONTACT",
            ambiguous_ground_truth_handling="excluded - an unresolved instant has no reference "
                                            "time",
            ambiguous_prediction_handling="excluded, because an AMBIGUOUS event claims no "
                                          "instant",
            unavailable_prediction_handling="excluded",
            threshold=None,
            comparison="<=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact=_NO_SOURCE,
            threshold_source_split="development_validation_only (when a source exists)",
            derivation_method="BLOCKED BY A MISSING ANNOTATION PROTOCOL. This dimension needs "
                              "TWO numbers and neither is available. (1) The matching tolerance "
                              "that decides TP from FP: it must dominate the annotation's own "
                              "temporal precision, and no annotation protocol exists to state "
                              "that precision, so any tolerance chosen now could be tighter "
                              "than the annotation and would measure the annotation rather than "
                              "the model. (2) The acceptance bar on the error itself, which is a "
                              "product statement. Frame-level agreement is explicitly NOT an "
                              "acceptable substitute.",
            derived_before_frozen_access=True,
            evaluation_method="median and tail-percentile absolute frame error over matched "
                              "pairs, with the annotation tolerance published beside it; early "
                              "and late rates reported separately because a systematic offset "
                              "is correctable and jitter is not",
            frozen_access_required=False,
            candidate_threshold=candidate("timing_accuracy"),
            candidate_threshold_provenance=prior_prov,
            rationale="an event at the wrong time is not a usable event, however correct its "
                      "existence",
            sub_criteria={"matching_tolerance_frames": None,
                          "matching_tolerance_state": "UNDERIVABLE_WITHOUT_AN_ANNOTATION_"
                                                      "PROTOCOL"},
        ),
        dimension(
            dimension="clip_generalization",
            required=True,
            definition="whether performance holds ACROSS clips rather than being carried by "
                       "one: the number of frozen clips carrying each class, the worst-clip "
                       "precision and recall, the spread across clips, and the largest share of "
                       "positives any single clip contributes",
            evaluation_unit="CLIP, with per-clip event-level metrics inside each clip",
            numerator="per-clip event-level TP",
            denominator="per-clip event-level TP + FP for precision, TP + FN for recall",
            positive_class="ground-truth CONTACT",
            ambiguous_ground_truth_handling="excluded per clip, exactly as in precision and "
                                            "recall",
            ambiguous_prediction_handling="excluded per clip",
            unavailable_prediction_handling="excluded per clip",
            threshold=None,
            comparison=">=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact=_NO_SOURCE,
            threshold_source_split="development_validation_only (when a source exists)",
            derivation_method="NONE YET. The minimum clip count is a product statement about "
                              "the range of conditions the feature must survive. Note the "
                              "structural fact recorded in the audit: only 2 clips are eligible "
                              "for a frozen test once selection history is respected.",
            derived_before_frozen_access=True,
            evaluation_method="per-clip metrics ALWAYS reported; a pooled score is never "
                              "accepted as generalization evidence. Uncertainty by resampling "
                              "CLIPS, never packets or frames; with too few clips report "
                              "GENERALIZATION_STATUS = LIMITED rather than an interval that "
                              "pretends to prove breadth",
            frozen_access_required=False,
            candidate_threshold=candidate("clip_level_generalisation"),
            candidate_threshold_provenance=prior_prov,
            rationale="a pooled metric carried by one clip is one observation",
        ),
        dimension(
            dimension="sample_adequacy",
            required=True,
            definition="whether the frozen corpus is large and balanced enough for the measured "
                       "numbers to mean anything: labelled events per class, clip count, "
                       "independent reviewer count, and adjudication completeness",
            evaluation_unit=_EVENT,
            numerator="settled labelled event groups per class",
            denominator="not a ratio - absolute minimums per class, plus structural "
                        "requirements",
            positive_class="ground-truth CONTACT",
            ambiguous_ground_truth_handling="UNCERTAIN events count toward neither class "
                                            "minimum and are reported separately",
            ambiguous_prediction_handling="not applicable - this dimension describes the "
                                          "dataset, not the predictions",
            unavailable_prediction_handling="not applicable",
            threshold=None,
            comparison=">=",
            threshold_origin=_NO_OWNER,
            threshold_source_artefact="PARTIAL. The STRUCTURAL half is a pre-existing approved "
                                      "requirement stated by the promotion brief itself: at "
                                      "least two independent reviewers and completed "
                                      "adjudication. The NUMERIC half - minimum labelled events "
                                      "per class and minimum clips - has no approved source.",
            threshold_source_split="not applicable - a dataset property, not a split-derived "
                                   "statistic",
            derivation_method="the structural sub-criteria are taken from the brief and are "
                              "recorded as satisfied or not; the numeric minimums require a "
                              "product owner. A power calculation cannot substitute, because it "
                              "needs an assumed effect size that is itself a product statement.",
            derived_before_frozen_access=True,
            evaluation_method="every sub-criterion evaluated independently and reported; ALL "
                              "must hold",
            frozen_access_required=False,
            candidate_threshold=candidate("dataset_minimum"),
            candidate_threshold_provenance=prior_prov,
            rationale="this dimension is what stops a strong point estimate from a tiny frozen "
                      "test producing a promotion",
            sub_criteria={
                "at_least_two_independent_reviewers": {
                    "threshold": 2, "comparison": ">=",
                    "threshold_origin": "PRE_EXISTING_APPROVED_REQUIREMENT",
                    "source": "the promotion brief: agreement is NOT_MEASURED unless real "
                              "independent reviewer labels exist",
                    "measured": audit["reviewers"]["independent_reviewers_with_annotations"],
                    "satisfied": audit["reviewers"]["at_least_two_independent_reviewers"]},
                "adjudication_complete": {
                    "threshold": True, "comparison": "==",
                    "threshold_origin": "PRE_EXISTING_APPROVED_REQUIREMENT",
                    "source": "the promotion brief",
                    "measured": audit["adjudication"]["available"],
                    "satisfied": bool(audit["adjudication"]["available"])},
                "minimum_labelled_events_per_class": {
                    "threshold": None, "comparison": ">=",
                    "threshold_origin": _NO_OWNER,
                    "candidate_threshold": candidate("dataset_minimum", "contact_labels"),
                    "measured": audit["label_counts_by_event"], "satisfied": False},
            },
        ),
        dimension(
            dimension="frozen_integrity",
            required=True,
            definition="whether the frozen evaluation was conducted under conditions that make "
                       "its result a held-out measurement: budget unspent before the run, "
                       "policy locked first, every pinned digest unchanged, no pre-existing "
                       "frozen artefact, no frozen-derived threshold, and no frozen clip "
                       "present in the selection history of the layers being measured",
            evaluation_unit="THE EVALUATION ITSELF",
            numerator="not a ratio - a conjunction of structural conditions",
            denominator="not applicable",
            positive_class="not applicable",
            ambiguous_ground_truth_handling="not applicable",
            ambiguous_prediction_handling="not applicable",
            unavailable_prediction_handling="not applicable",
            threshold=FROZEN_INTEGRITY_PASS,
            comparison="==",
            threshold_origin="PRE_EXISTING_APPROVED_REQUIREMENT",
            threshold_source_artefact="the promotion brief: FROZEN_INTEGRITY must be PASS for "
                                      "promotion. This is a structural requirement, not a "
                                      "tunable bar, so declaring it here invents nothing.",
            threshold_source_split="not applicable",
            derivation_method="stated requirement, adopted verbatim. There is no version of "
                              "this dimension with a weaker threshold.",
            derived_before_frozen_access=True,
            evaluation_method="frozen_integrity_audit(); every condition must hold, and a "
                              "failure leaves the access budget UNSPENT",
            frozen_access_required=False,
            candidate_threshold=None,
            candidate_threshold_provenance=None,
            rationale="the only dimension whose threshold needs no owner, because a "
                      "contaminated measurement has no value at any accuracy level",
        ),
    ]

    declared = {d["dimension"] for d in dims}
    missing_required = sorted(set(REQUIRED_DIMENSIONS) - declared)
    null_required = sorted(d["dimension"] for d in dims
                           if d["required"] and d["threshold"] is None)

    return {
        "policy_version": POLICY_VERSION,
        "policy_state": POLICY_DRAFT,
        "built_from_audit": {
            "LABEL_EVIDENCE": audit["LABEL_EVIDENCE"],
            "POLICY_STATE": audit["POLICY_STATE"],
            "unsatisfied_prerequisites": audit["unsatisfied_prerequisites"],
        },
        "evaluation_unit": _EVENT,
        "required_dimensions": list(REQUIRED_DIMENSIONS),
        "declared_dimensions": sorted(declared),
        "missing_required_dimensions": missing_required,
        "required_dimensions_with_null_threshold": null_required,
        "dimensions": dims,
        "threshold_sources_permitted": ["development data", "validation data",
                                        "pre-existing APPROVED requirement",
                                        "explicitly documented product constraint"],
        "threshold_sources_forbidden": ["frozen labels", "frozen predictions",
                                        "frozen error analysis",
                                        "frozen metric distributions"],
        "no_threshold_derived_from_frozen_data": True,
        "frozen_access_used_to_build_this_policy": False,
        "authority_note":
            "this workflow specifies METRICS and refuses to author accuracy THRESHOLDS. A "
            "threshold is an authority statement about what is good enough, and the only "
            "candidate values in this repository sit inside a block that disclaims itself "
            "('PROPOSED ... NOT used to promote anything now'), which makes them explicitly not "
            "a pre-existing APPROVED requirement. They are carried as candidate_threshold with "
            "full provenance so an owner can approve them in one step. Self-approving them "
            "would be the same act the previous workflow correctly refused.",
        "built_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


# ================================================== STEP 4: policy completeness validation
def validate_contact_promotion_policy(policy: Optional[dict]) -> dict:
    """
    STEP 4. Decide whether the policy is complete enough to lock.

    Returns {"complete": bool, "problems": [...], "policy_state": DRAFT|LOCKED}. It never
    repairs the policy and it has no permissive mode.
    """
    problems: List[str] = []
    if not isinstance(policy, dict):
        # Same key set as the normal return, so a caller can never crash on a missing field
        # while handling the very case it most needs to handle.
        return {"complete": False, "problems": ["no policy document"], "problem_count": 1,
                "policy_state": POLICY_DRAFT, "declared_dimensions": [],
                "missing_required_dimensions": sorted(REQUIRED_DIMENSIONS),
                "required_dimensions_with_null_threshold": sorted(REQUIRED_DIMENSIONS),
                "checks_run": 1, "lockable": False}

    dims = policy.get("dimensions")
    if not isinstance(dims, list) or not dims:
        problems.append("the policy declares no dimensions")
        dims = []
    by_name = {d.get("dimension"): d for d in dims if isinstance(d, dict)}

    # ---- every required dimension present. decision_coverage and frozen_integrity are named
    # explicitly because their absence is what voided the previous policy.
    for name in REQUIRED_DIMENSIONS:
        if name not in by_name:
            problems.append(f"required dimension {name!r} is missing")
    if "decision_coverage" not in by_name:
        problems.append("decision_coverage is absent - precision alone can be satisfied by "
                        "answering almost nothing")
    if "frozen_integrity" not in by_name:
        problems.append("frozen_integrity is absent - without it a contaminated measurement "
                        "could promote")
    for name in ("sample_adequacy", "clip_generalization"):
        d = by_name.get(name)
        if d is None or not d.get("definition") or not d.get("evaluation_method"):
            problems.append(f"{name} is undefined - no definition or no evaluation method")

    # ---- each dimension fully specified
    for name, d in sorted(by_name.items()):
        for field in DIMENSION_REQUIRED_FIELDS:
            if field not in d:
                problems.append(f"dimension {name!r} is missing field {field!r}")
        if d.get("comparison") not in COMPARISONS:
            problems.append(f"dimension {name!r} has no valid comparison operator")
        if not d.get("definition"):
            problems.append(f"dimension {name!r} has no definition")
        if not d.get("evaluation_method"):
            problems.append(f"dimension {name!r} declares no evaluation method")
        if not d.get("evaluation_unit"):
            problems.append(f"dimension {name!r} declares no evaluation unit")
        for field in ("numerator", "denominator", "ambiguous_ground_truth_handling",
                      "ambiguous_prediction_handling", "unavailable_prediction_handling"):
            if not d.get(field):
                problems.append(f"dimension {name!r} leaves {field} unspecified, so the metric "
                                f"could be computed two ways")
        if d.get("required") and d.get("threshold") is None:
            problems.append(f"required dimension {name!r} has a NULL threshold, so promotion "
                            f"on it is impossible")
        if d.get("threshold_origin") in NON_LOCKABLE_ORIGINS:
            problems.append(f"dimension {name!r} has threshold_origin "
                            f"{d.get('threshold_origin')!r}, which names no data and no "
                            f"authority")
        if d.get("derived_before_frozen_access") is not True:
            problems.append(f"dimension {name!r} does not assert its threshold was derived "
                            f"before frozen access")
        if d.get("frozen_access_required") is True:
            problems.append(f"dimension {name!r} requires frozen access to establish its own "
                            f"threshold, which inverts the pipeline")
        # A threshold that names the frozen split or a frozen RESULT as its source inverts the
        # pipeline. The two provenance fields are checked separately and precisely:
        #   * the SPLIT field is where "which data produced this number" lives, so any frozen
        #     token there is disqualifying;
        #   * the ARTEFACT field is checked against frozen RESULT artefact names only, because
        #     the word "frozen" legitimately appears in the frozen_integrity dimension's own
        #     source - that dimension is ABOUT frozen integrity, and flagging it would be
        #     flagging the prohibition rather than a violation.
        if d.get("threshold") is not None:
            split_src = str(d.get("threshold_source_split") or "")
            hit = next((t for t in FROZEN_SPLIT_TOKENS if t in split_src.lower()), None)
            if hit:
                problems.append(f"dimension {name!r} names the frozen split as its threshold "
                                f"source (token {hit!r} in threshold_source_split)")
            art = str(d.get("threshold_source_artefact") or "").lower()
            hit = next((t for t in FROZEN_RESULT_ARTEFACTS_NAMED if t in art), None)
            if hit:
                problems.append(f"dimension {name!r} sources its threshold from a frozen RESULT "
                                f"artefact (token {hit!r} in threshold_source_artefact)")

    # ---- the policy must not disclaim itself. A disclaimer inside a
    # candidate_threshold_provenance block is a DESCRIPTION of the old disclaimed artefact and
    # must stay visible; it is the policy's own authority fields that have to be clean.
    for phrase in DISCLAIMER_PHRASES:
        # a phrase inside a candidate_threshold_provenance block is a description OF the old
        # disclaimed artefact, which is exactly what should be visible; it is the policy's own
        # authority fields that must be clean
        for d in dims:
            for field in ("threshold_origin", "threshold_source_artefact", "derivation_method",
                          "rationale"):
                if phrase in str(d.get(field) or "").lower() and d.get("threshold") is not None:
                    problems.append(f"dimension {d.get('dimension')!r} carries the disclaimer "
                                    f"{phrase!r} on a non-null threshold")
    if phrase_in(policy.get("policy_declaration"), DISCLAIMER_PHRASES):
        problems.append("the policy declaration disclaims the policy")
    if policy.get("no_threshold_derived_from_frozen_data") is not True:
        problems.append("the policy does not assert that no threshold came from frozen data")
    if policy.get("frozen_access_used_to_build_this_policy") is not False:
        problems.append("the policy does not assert that frozen access was not used to build it")
    if policy.get("evaluation_unit") != _EVENT:
        problems.append(f"the policy's evaluation unit is {policy.get('evaluation_unit')!r}, "
                        f"not {_EVENT} - packets are not independent examples")
    bad = non_finite(policy)
    if bad:
        problems.append(f"the policy contains non-finite values at {bad}")

    problems = sorted(set(problems))
    return {
        "complete": not problems,
        "problems": problems,
        "problem_count": len(problems),
        "policy_state": POLICY_LOCKED if not problems and
        policy.get("policy_state") == POLICY_LOCKED else POLICY_DRAFT,
        "declared_dimensions": sorted(by_name),
        "missing_required_dimensions": sorted(set(REQUIRED_DIMENSIONS) - set(by_name)),
        "required_dimensions_with_null_threshold": sorted(
            n for n, d in by_name.items() if d.get("required") and d.get("threshold") is None),
        "checks_run": len(REQUIRED_DIMENSIONS) * len(DIMENSION_REQUIRED_FIELDS) + 12,
        "lockable": not problems,
    }


def phrase_in(value, phrases: Sequence[str]) -> bool:
    text = str(value or "").lower()
    return any(p in text for p in phrases)


# ================================================== STEP 5: the cryptographic policy lock
# Every input whose change would alter what a frozen evaluation means. Each is digested into the
# lock, and `verify_lock` recomputes all of them.
LOCKED_INPUTS = {
    "promotion_policy": "CONTACT_PROMOTION_POLICY.json",
    "development_labels": os.path.join("outputs", "contact_ground_truth",
                                       "annotation_round_1"),
    "validation_labels": os.path.join("outputs", "contact_ground_truth",
                                      "annotation_round_2"),
    "adjudicated_labels": "CONTACT_ADJUDICATION.json",
    "split_definition": "CONTACT_SPLIT_MANIFEST.json",
    "event_grouping_definition": "CONTACT_EVENT_GROUPS.json",
    "evaluation_code": os.path.join("src", "eval", "contact_event_metrics.py"),
    "policy_code": os.path.join("src", "eval", "contact_promotion_policy.py"),
    "metric_definitions": "CONTACT_PROMOTION_POLICY.json",
    "contact_candidate_model_artefact": "CONTACT_DETECTION_MODEL.json",
    "temporal_segmentation_artefact": "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json",
}

# Both access logs for the one frozen test. Two logs for one resource would be two budgets, so
# the effective count is the maximum and a disagreement is an integrity failure.
ACCESS_LOGS = ("CONTACT_FROZEN_ACCESS_LOG.json",
               os.path.join("outputs", "contact_ground_truth",
                            "frozen_evaluation_access_log.json"))

# Artefacts whose prior existence would mean a frozen evaluation already happened.
FROZEN_RESULT_ARTEFACTS = ("CONTACT_FROZEN_EVALUATION.json",
                           os.path.join("outputs", "contact_promotion",
                                        "frozen_predictions.json"))


def _digest_path(root: str, rel: str) -> Optional[str]:
    """Digest a file, or a directory as the digest of its sorted per-file digests.

    A label store is a directory, and digesting it as a set means adding a reviewer document
    changes the digest - which is exactly the change a lock must catch.
    """
    p = os.path.join(root, rel)
    if os.path.isdir(p):
        rows = []
        for name in sorted(os.listdir(p)):
            if name.endswith(".json"):
                rows.append({"file": name, "sha256": digest_file(os.path.join(p, name))})
        return canonical_digest({"directory": rel.replace("\\", "/"), "files": rows})
    return digest_file(p)


def input_digests(root: str) -> dict:
    return {name: _digest_path(root, rel) for name, rel in sorted(LOCKED_INPUTS.items())}


def effective_access_count(root: str) -> dict:
    """
    The single shared frozen access budget.

    Returns the maximum across both logs plus whether they agree. Taking the maximum is the
    fail-safe direction: if one log has recorded an access, the budget is spent regardless of
    what the other says.
    """
    counts = {}
    for rel in ACCESS_LOGS:
        log = read_json(os.path.join(root, rel))
        counts[rel.replace("\\", "/")] = (None if log is None
                                          else int(log.get("opened") or 0))
    present = [v for v in counts.values() if v is not None]
    return {
        "per_log": counts,
        "effective_count": max(present) if present else 0,
        "logs_agree": len(set(present)) <= 1,
        "rule": "one frozen test, one budget. The effective count is the MAXIMUM across logs, "
                "because if any log records an access the budget is spent. A disagreement "
                "between logs is an integrity failure, not something to average.",
    }


def lock_policy(root: str, policy: dict, audit: dict) -> dict:
    """
    STEP 5. Produce the decision lock - or refuse.

    Raises PolicyIncomplete unless `validate_contact_promotion_policy` returns no problems AND
    the corpus audit permits derivation. There is no argument that skips either check.

    A refusal still returns nothing: it raises. The CALLER records the refusal, so a refusal can
    never be mistaken for a lock by reading a field.
    """
    validation = validate_contact_promotion_policy(policy)
    blockers: List[str] = list(validation["problems"])
    if audit.get("LABEL_EVIDENCE") != LABEL_EVIDENCE_SUFFICIENT:
        blockers.append(
            f"the corpus audit reports LABEL_EVIDENCE = {audit.get('LABEL_EVIDENCE')!r} with "
            f"unsatisfied prerequisites {audit.get('unsatisfied_prerequisites')}. A policy "
            f"cannot be locked against a corpus that cannot support it.")
    if blockers:
        raise PolicyIncomplete("; ".join(blockers))

    access = effective_access_count(root)
    if access["effective_count"] != 0:
        raise FrozenAccessViolation(
            f"the frozen budget is already spent (effective access count "
            f"{access['effective_count']}). A new lock must not be written against a frozen "
            f"test that has been opened, because its result would not be a first look.")

    locked = dict(policy)
    locked["policy_state"] = POLICY_LOCKED
    lock = {
        "lock_version": "contact_promotion_decision_lock/1",
        "locked": True,
        "locked_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "policy_state": POLICY_LOCKED,
        "policy_digest": canonical_digest(locked),
        "input_digests": input_digests(root),
        "frozen_access_count_before": access["effective_count"],
        "frozen_evaluation_permitted": True,
        "policy_completeness": validation,
        "corpus_audit_digest": canonical_digest(audit),
        "invalidation_rules": [
            "changing any threshold changes the policy digest and invalidates this lock",
            "changing any metric definition changes the policy digest and invalidates this lock",
            "changing the split changes split_definition and invalidates this lock",
            "changing the event grouping changes event_grouping_definition and invalidates this "
            "lock",
            "a changed policy requires a NEW lock and must NOT reuse any frozen result obtained "
            "under the old one",
        ],
        "locked_policy": locked,
    }
    return lock


def verify_lock(root: str, lock: Optional[dict]) -> dict:
    """
    Recompute every digest the lock pinned and report what moved.

    A moved digest is reported per input rather than as one boolean, because "the split changed"
    and "the evaluation code changed" need different responses.
    """
    if not isinstance(lock, dict) or not lock.get("locked"):
        return {"valid": False, "reason": "no lock, or the lock does not assert locked=true",
                "moved": [], "checks_run": 0}
    now = input_digests(root)
    pinned = lock.get("input_digests") or {}
    moved = sorted(k for k in set(pinned) | set(now) if pinned.get(k) != now.get(k))
    policy_now = canonical_digest(lock.get("locked_policy") or {})
    policy_moved = policy_now != lock.get("policy_digest")
    return {
        "valid": not moved and not policy_moved,
        "moved_inputs": moved,
        "policy_digest_pinned": lock.get("policy_digest"),
        "policy_digest_recomputed": policy_now,
        "policy_digest_moved": policy_moved,
        "per_input": {k: {"pinned": pinned.get(k), "now": now.get(k),
                          "moved": pinned.get(k) != now.get(k)}
                      for k in sorted(set(pinned) | set(now))},
        "checks_run": len(set(pinned) | set(now)) + 1,
        "reason": ("every pinned digest matches" if not moved and not policy_moved else
                   f"these locked inputs changed after the lock was written: "
                   f"{moved + (['promotion_policy_body'] if policy_moved else [])}"),
    }


# ==================================================== STEP 6: the frozen integrity audit
def frozen_integrity_audit(root: str, lock: Optional[dict], audit: dict) -> dict:
    """
    STEP 6. Every condition that must hold BEFORE the frozen data is touched.

    A failure here leaves the access budget UNSPENT. That is the whole purpose: the audit runs
    before the door is opened, so a refusal costs nothing.
    """
    checks: List[dict] = []

    def add(name, required, measured, ok, note=""):
        checks.append({"check": name, "required": required, "measured": measured,
                       "result": (FROZEN_INTEGRITY_PASS if ok is True else
                                  FROZEN_INTEGRITY_FAILED if ok is False else NOT_MEASURED),
                       "note": note})

    access = effective_access_count(root)
    add("frozen access count == 0 before opening", 0, access["effective_count"],
        access["effective_count"] == 0)
    add("all access logs agree", True, access["per_log"], access["logs_agree"],
        "one frozen test has one budget; disagreeing logs would be two budgets")

    lock_ok = isinstance(lock, dict) and lock.get("locked") is True
    add("a decision lock exists", True, bool(lock_ok), lock_ok)
    add("the policy state is LOCKED", POLICY_LOCKED,
        (lock or {}).get("policy_state"), (lock or {}).get("policy_state") == POLICY_LOCKED)

    policy = (lock or {}).get("locked_policy")
    completeness = validate_contact_promotion_policy(policy)
    add("policy completeness passes", 0, completeness["problem_count"],
        completeness["complete"],
        "; ".join(completeness["problems"][:6]) if completeness["problems"] else "")
    add("no required dimension has a null threshold", [],
        completeness["required_dimensions_with_null_threshold"],
        not completeness["required_dimensions_with_null_threshold"])
    # Checked against the LOCKED policy. With no lock there is no locked policy to check, which
    # is NOT_MEASURED rather than FAILED - reporting a frozen-derived threshold when no policy
    # was locked would assert a violation that did not occur. The draft policy's own assertion is
    # reported for information.
    draft = read_json(os.path.join(root, "CONTACT_PROMOTION_POLICY.json")) or {}
    if policy is None:
        add("no frozen-derived threshold appears in the policy", True,
            {"locked_policy": None,
             "draft_policy_asserts": draft.get("no_threshold_derived_from_frozen_data")},
            None, "no policy is locked, so there is no locked policy to check. The DRAFT policy "
                  f"asserts {draft.get('no_threshold_derived_from_frozen_data')!r}.")
    else:
        add("no frozen-derived threshold appears in the policy", True,
            policy.get("no_threshold_derived_from_frozen_data"),
            policy.get("no_threshold_derived_from_frozen_data") is True)

    # Digest comparisons. When no lock exists there is no REGISTERED digest to compare against,
    # which is NOT_MEASURED rather than FAILED - reporting "the split digest does not match"
    # when nothing was ever registered would describe a mismatch that did not happen. The
    # missing lock is already a FAILED check of its own.
    lv = verify_lock(root, lock)
    now = input_digests(root)
    pinned = (lock or {}).get("input_digests") or {}

    def digest_check(label, keys):
        registered = {k: pinned.get(k) for k in keys}
        current = {k: now.get(k) for k in keys}
        if not lock_ok or not pinned:
            add(label, registered, current, None,
                "no digest was registered, because no lock exists. This is not a mismatch.")
        else:
            add(label, registered, current, all(pinned.get(k) == now.get(k) for k in keys))

    digest_check("frozen split digest matches the registered digest", ["split_definition"])
    digest_check("frozen labels digest matches the registered digest",
                 ["development_labels", "validation_labels", "adjudicated_labels"])
    digest_check("frozen event grouping digest matches the registered digest",
                 ["event_grouping_definition"])
    if not lock_ok or not pinned:
        add("every other locked input is unmoved", [], None, None,
            "no locked inputs were registered, because no lock exists")
    else:
        add("every other locked input is unmoved", [], lv.get("moved_inputs"),
            lv.get("valid"), lv.get("reason", ""))

    # A pre-existing frozen RESULT means the evaluation already ran. An artefact that records a
    # REFUSAL is not a result: it is the audit trail of this pipeline working, and treating it as
    # evidence of a prior run would make the workflow un-runnable a second time after a refusal.
    existing = []
    for p in FROZEN_RESULT_ARTEFACTS:
        doc = read_json(os.path.join(root, p))
        if doc is None:
            continue
        recorded = doc if isinstance(doc, dict) else {}
        if (recorded.get("FROZEN_EVALUATION") == FROZEN_OPENED
                or recorded.get("output_digest")
                or (isinstance(doc, list) and doc)):
            existing.append(p.replace("\\", "/"))
    add("no frozen prediction or metric artefact already exists", [], existing, not existing,
        "an existing frozen RESULT means the evaluation already ran, and a second run would be a "
        "second look reported as a first. An artefact recording a REFUSAL is not a result.")

    add("the frozen split is free of selection history", True,
        audit.get("split_provenance", {}).get("frozen_split_free_of_selection_history"),
        audit.get("split_provenance", {}).get("frozen_split_free_of_selection_history") is True,
        audit.get("split_provenance", {}).get("verdict_note", ""))
    add("settled ground-truth labels exist to evaluate against", True,
        audit.get("settled_labels_by_packet"),
        bool(audit.get("settled_labels_by_packet")))

    failed = [c["check"] for c in checks if c["result"] == FROZEN_INTEGRITY_FAILED]
    status = FROZEN_INTEGRITY_PASS if not failed else FROZEN_INTEGRITY_FAILED
    return {
        "FROZEN_INTEGRITY": status,
        "checks": checks,
        "checks_run": len(checks),
        "checks_failed": failed,
        "frozen_evaluation_permitted": status == FROZEN_INTEGRITY_PASS,
        "access_budget": access,
        "access_budget_unspent": access["effective_count"] == 0,
        "lock_verification": lv,
        "consequence": ("the frozen evaluation may be opened exactly once"
                        if status == FROZEN_INTEGRITY_PASS else
                        f"FROZEN_EVALUATION = {FROZEN_REFUSED}. The access budget remains "
                        f"unspent, so a future first look is still a first look."),
        "audited_at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


# =============================================== STEPS 7-8: the one-time frozen evaluation
def _append_access_log(root: str, rel: str, entry: dict, opened_increment: int) -> dict:
    """Append-only. Existing history and refusals are never rewritten, only extended."""
    path = os.path.join(root, rel)
    log = read_json(path) or {"log_version": "contact_frozen_access_log/1", "opened": 0,
                              "history": [], "refusals": []}
    log.setdefault("history", [])
    log.setdefault("refusals", [])
    log["opened"] = int(log.get("opened") or 0) + int(opened_increment)
    if opened_increment:
        log["history"].append(entry)
    else:
        log["refusals"].append(entry)
    log["append_only"] = True
    log["append_only_note"] = ("entries are only ever appended. A refusal is recorded as "
                              "permanently as an access, because an unrecorded refusal is "
                              "indistinguishable from a step nobody ran.")
    os.makedirs(os.path.dirname(path) or root, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=1)
    return log


def open_frozen_evaluation_once(root: str, lock: Optional[dict], audit: dict) -> dict:
    """
    STEP 7 + STEP 8. Open the frozen evaluation exactly once, or refuse and record the refusal.

    THERE IS NO BYPASS PARAMETER. This function's signature is the whole enforcement: a caller
    cannot ask it to proceed anyway, and a caller that catches FrozenAccessViolation and carries
    on still has no frozen result to carry on with.

    Refusal is recorded in BOTH access logs and returns a document whose FROZEN_EVALUATION is
    REFUSED_NOT_OPENED with every metric NOT_MEASURED. It does not raise, because a recorded
    refusal is the expected outcome of the pipeline working correctly; it raises only if a caller
    tries to open an already-spent budget, which is a programming error rather than a policy
    outcome.
    """
    integrity = frozen_integrity_audit(root, lock, audit)
    access = integrity["access_budget"]

    if access["effective_count"] >= 1:
        raise FrozenAccessViolation(
            f"the frozen evaluation has already been opened {access['effective_count']} time(s). "
            f"It may be opened once. There is deliberately no flag that permits a second look, "
            f"because a second look reported as a first is the failure this design exists to "
            f"prevent.")

    evaluation_id = canonical_digest({
        "policy_digest": (lock or {}).get("policy_digest"),
        "input_digests": (lock or {}).get("input_digests"),
        "evaluator_version": EVALUATOR_VERSION})[:16]

    if integrity["FROZEN_INTEGRITY"] != FROZEN_INTEGRITY_PASS:
        entry = {
            "at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "evaluation_id": evaluation_id,
            "action": FROZEN_REFUSED,
            "failed_checks": integrity["checks_failed"],
            "access_count_before": access["effective_count"],
            "access_count_after": access["effective_count"],
            "evaluator_version": EVALUATOR_VERSION,
        }
        for rel in ACCESS_LOGS:
            _append_access_log(root, rel, entry, opened_increment=0)
        doc = _unmeasured_frozen_document(root, lock, audit, integrity, evaluation_id)
        return doc

    # ---- the real path. Reached only when every integrity condition holds.
    labels = _settled_labels(root)
    split = read_json(os.path.join(root, "CONTACT_SPLIT_MANIFEST.json")) or {}
    groups = read_json(os.path.join(root, "CONTACT_EVENT_GROUPS.json")) or {}
    policy = (lock or {}).get("locked_policy") or {}
    tol = _locked_tolerance(policy)

    predicted, truth, uncertain = _frozen_event_sets(root, split, groups, labels)
    result = M.evaluate(predicted, truth, tol, uncertain_truths=uncertain)

    entry = {
        "at_local_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "evaluation_id": evaluation_id,
        "action": FROZEN_OPENED,
        "policy_lock_sha256": (lock or {}).get("policy_digest"),
        "frozen_split_sha256": (lock or {}).get("input_digests", {}).get("split_definition"),
        "evaluation_code_sha256": (lock or {}).get("input_digests", {}).get("evaluation_code"),
        "input_digests": (lock or {}).get("input_digests"),
        "access_count_before": 0,
        "access_count_after": 1,
        "evaluator_version": EVALUATOR_VERSION,
        "output_digest": canonical_digest(result),
    }
    for rel in ACCESS_LOGS:
        _append_access_log(root, rel, entry, opened_increment=1)

    doc = {
        "FROZEN_EVALUATION": FROZEN_OPENED,
        "evaluation_id": evaluation_id,
        "evaluator_version": EVALUATOR_VERSION,
        "evaluation_unit": _EVENT,
        "access_count_before": 0,
        "access_count_after": 1,
        "frozen_integrity": integrity["FROZEN_INTEGRITY"],
        "locked_matching_tolerance_frames": tol,
        "event_level": result,
        "output_digest": canonical_digest(result),
        "policy_lock_sha256": (lock or {}).get("policy_digest"),
        "input_digests": (lock or {}).get("input_digests"),
    }
    doc.update(_frozen_metric_block(doc, audit, policy, result))
    return doc


def _locked_tolerance(policy: dict) -> Optional[int]:
    for d in policy.get("dimensions") or []:
        if d.get("dimension") == "timing_accuracy":
            return (d.get("sub_criteria") or {}).get("matching_tolerance_frames")
    return None


def _frozen_event_sets(root: str, split: dict, groups: dict,
                       labels: Dict[str, str]) -> Tuple[List[dict], List[dict], List[dict]]:
    """
    Build the PHYSICAL-EVENT-LEVEL predicted and ground-truth sets for the frozen clips.

    One entry per event GROUP, never one per packet. A group carrying several packets is one
    physical incident and contributes exactly one truth entry.
    """
    frozen_clips = set((split.get("frozen_test") or {}).get("clips") or [])
    p2e = groups.get("packet_to_event") or {}
    rows = {g["event_group_id"]: g for g in (groups.get("grouping") or {}).get("groups", [])}

    by_event: Dict[str, List[str]] = {}
    for pid, lab in labels.items():
        by_event.setdefault(p2e.get(pid, f"UNGROUPED::{pid}"), []).append(lab)

    truth, uncertain = [], []
    for eid, labs in sorted(by_event.items()):
        g = rows.get(eid)
        if not g or g.get("clip") not in frozen_clips:
            continue
        frames = g.get("centre_frames") or []
        entry = {"id": eid, "clip": g.get("clip"),
                 "frame": int(round(sum(frames) / len(frames))) if frames else None}
        s = set(labs)
        if s == {"CONTACT"}:
            truth.append(entry)
        elif s == {"UNCERTAIN"} or len(s) > 1:
            uncertain.append(entry)
        # NO_CONTACT events are not truth entries: they are the population precision is
        # measured against, and a prediction landing on one is a false positive by construction.

    predicted = read_json(os.path.join(root, "outputs", "contact_promotion",
                                       "frozen_predicted_events.json")) or []
    predicted = [p for p in predicted if p.get("clip") in frozen_clips]
    return predicted, truth, uncertain


def _frozen_metric_block(doc: dict, audit: dict, policy: dict, result: dict) -> dict:
    """The required STEP 8 metric surface, computed from the event-level evaluation."""
    from . import contact_promotion as P
    per_clip = result.get("per_clip") or {}
    truth_by_clip: Dict[str, Dict[str, int]] = {}
    for clip, row in (audit.get("per_clip") or {}).items():
        truth_by_clip[clip] = {"CONTACT": row.get("CONTACT", 0),
                               "NO_CONTACT": row.get("NO_CONTACT", 0),
                               "UNCERTAIN": row.get("UNCERTAIN", 0)}
    gen = P.generalization(per_clip, truth_by_clip)
    clips_with_data = [c for c, v in per_clip.items()
                       if (v.get("tp", 0) + v.get("fp", 0) + v.get("fn", 0)) > 0]
    return {
        "PRECISION": result.get("CONTACT_PRECISION", NOT_MEASURED),
        "RECALL": result.get("CONTACT_RECALL", NOT_MEASURED),
        "F1": result.get("CONTACT_F1", NOT_MEASURED),
        "DECISION_COVERAGE": NOT_MEASURED,
        "AMBIGUITY_RATE": NOT_MEASURED,
        "TIMING_ACCURACY": result.get("TIMING_ACCURACY", NOT_MEASURED),
        "CLIP_GENERALIZATION": gen,
        "GENERALIZATION_STATUS": (GENERALIZATION_LIMITED if len(clips_with_data) < 3
                                  else GENERALIZATION_ADEQUATE),
        "GENERALIZATION_STATUS_REASON":
            f"{len(clips_with_data)} clip(s) carry frozen data. With fewer than three clusters a "
            f"clip-level interval is itself uncertain, so the status is LIMITED and no interval "
            f"is presented as proof of broad generalization.",
        "SAMPLE_ADEQUACY": NOT_MEASURED,
        "FROZEN_INTEGRITY": doc.get("frozen_integrity"),
        "uncertainty_method": "percentile bootstrap resampling CLIPS, never packets or frames. "
                              "Events within a clip share court, lighting, players, camera and "
                              "detector failure modes, and several packets can represent one "
                              "event.",
    }


def _unmeasured_frozen_document(root: str, lock, audit, integrity, evaluation_id) -> dict:
    """The frozen artefact for a REFUSED evaluation: every metric NOT_MEASURED, never zero."""
    return {
        "FROZEN_EVALUATION": FROZEN_REFUSED,
        "evaluation_id": evaluation_id,
        "evaluator_version": EVALUATOR_VERSION,
        "evaluation_unit": _EVENT,
        "access_count_before": integrity["access_budget"]["effective_count"],
        "access_count_after": integrity["access_budget"]["effective_count"],
        "access_budget_unspent": True,
        "frozen_integrity": integrity["FROZEN_INTEGRITY"],
        "failed_integrity_checks": integrity["checks_failed"],
        "locked_matching_tolerance_frames": _locked_tolerance(
            (lock or {}).get("locked_policy") or {}),
        "PRECISION": NOT_MEASURED,
        "RECALL": NOT_MEASURED,
        "F1": NOT_MEASURED,
        "DECISION_COVERAGE": NOT_MEASURED,
        "AMBIGUITY_RATE": NOT_MEASURED,
        "TIMING_ACCURACY": NOT_MEASURED,
        "CLIP_GENERALIZATION": NOT_MEASURED,
        "GENERALIZATION_STATUS": NOT_MEASURED,
        "SAMPLE_ADEQUACY": NOT_MEASURED,
        "FROZEN_INTEGRITY_DIMENSION": integrity["FROZEN_INTEGRITY"],
        "TP": NOT_MEASURED, "FP": NOT_MEASURED, "FN": NOT_MEASURED,
        "event_level": {"status": NOT_MEASURED},
        "output_digest": None,
        "note": "the frozen test was NOT opened. Every metric is NOT_MEASURED, which is not "
                "zero, and the access budget is intact so a future first look is still a first "
                "look.",
        "policy_lock_sha256": (lock or {}).get("policy_digest"),
        "input_digests": (lock or {}).get("input_digests"),
    }


# =================================================== STEP 9: the automatic decision function
def automatic_decision(policy: Optional[dict], frozen: Optional[dict],
                       integrity: Optional[dict], audit: Optional[dict],
                       lock: Optional[dict]) -> dict:
    """
    STEP 9. THE decision function. Exactly one exists.

    Pure: no clock, no filesystem, no randomness, no environment. The same artefacts reproduce
    the same decision byte for byte, and `decision_digest` lets anyone verify that the artefact
    on disk is the one this function would produce - so a hand-edited decision is detectable.

    Order, and why it is this order:
        frozen integrity FAILED            -> REFUSED   (nothing measured can be trusted)
        any required metric NOT_MEASURED   -> NOT_PROMOTED
        any required criterion FAILED      -> NOT_PROMOTED
        all required criteria PASS         -> PROMOTED
    """
    frozen = frozen or {}
    integrity = integrity or {}
    dims = {d["dimension"]: d for d in (policy or {}).get("dimensions") or []}

    reason_codes: List[str] = []
    passed: List[str] = []
    failed: List[str] = []
    not_measured: List[str] = []
    evaluated: List[dict] = []

    frozen_ok = integrity.get("FROZEN_INTEGRITY") == FROZEN_INTEGRITY_PASS

    def compare(value, op, threshold) -> Optional[bool]:
        if value is None or threshold is None:
            return None
        if isinstance(value, str) or isinstance(threshold, str):
            return (value == threshold) if op == "==" else None
        return {">=": value >= threshold, "<=": value <= threshold, "==": value == threshold,
                ">": value > threshold, "<": value < threshold}.get(op)

    measured_for = {
        "precision": frozen.get("PRECISION"),
        "recall": frozen.get("RECALL"),
        "f1": frozen.get("F1"),
        "decision_coverage": frozen.get("DECISION_COVERAGE"),
        "ambiguity_rate": frozen.get("AMBIGUITY_RATE"),
        "timing_accuracy": frozen.get("TIMING_ACCURACY"),
        "clip_generalization": frozen.get("GENERALIZATION_STATUS"),
        "sample_adequacy": frozen.get("SAMPLE_ADEQUACY"),
        "frozen_integrity": integrity.get("FROZEN_INTEGRITY"),
    }

    for name in REQUIRED_DIMENSIONS:
        d = dims.get(name)
        measured = measured_for.get(name)
        row = {"dimension": name, "required": bool((d or {}).get("required", True)),
               "threshold": (d or {}).get("threshold"),
               "comparison": (d or {}).get("comparison"), "measured": measured}
        if d is None:
            row["result"] = FROZEN_INTEGRITY_FAILED
            row["why"] = "the dimension is absent from the policy"
            failed.append(name)
            reason_codes.append(f"DIMENSION_MISSING::{name}")
        elif measured in (None, NOT_MEASURED):
            row["result"] = NOT_MEASURED
            row["why"] = "no measurement exists. NOT_MEASURED is never converted to PASS."
            not_measured.append(name)
            reason_codes.append(f"METRIC_NOT_MEASURED::{name}")
        elif d.get("threshold") is None:
            row["result"] = NOT_MEASURED
            row["why"] = ("the policy declares no threshold, so nothing can be shown to pass. A "
                          "threshold authored now would be authored after the measurement.")
            not_measured.append(name)
            reason_codes.append(f"THRESHOLD_NOT_DECLARED::{name}")
        else:
            verdict = compare(measured, d["comparison"], d["threshold"])
            if verdict is None:
                row["result"] = NOT_MEASURED
                row["why"] = "the measured value and the threshold are not comparable"
                not_measured.append(name)
                reason_codes.append(f"INCOMPARABLE::{name}")
            elif verdict:
                row["result"] = "PASS"
                passed.append(name)
            else:
                row["result"] = "FAIL"
                failed.append(name)
                reason_codes.append(f"CRITERION_FAILED::{name}")
        evaluated.append(row)

    if not frozen_ok:
        decision = REFUSED
        reason_codes.insert(0, "FROZEN_INTEGRITY_NOT_PASS")
        headline = (f"frozen integrity is {integrity.get('FROZEN_INTEGRITY', 'ABSENT')!r}, so "
                    f"no measurement from the frozen test can be trusted and none was taken")
    elif not_measured:
        decision = NOT_PROMOTED
        headline = f"required dimensions are NOT_MEASURED: {sorted(not_measured)}"
    elif failed:
        decision = NOT_PROMOTED
        headline = f"required criteria failed: {sorted(failed)}"
    else:
        decision = PROMOTED
        headline = "every required criterion passed against a locked policy and an intact " \
                   "frozen integrity"

    body = {
        "decision_version": POLICY_VERSION,
        "decision": decision,
        "headline_reason": headline,
        "reason_codes": reason_codes,
        "passed_dimensions": sorted(passed),
        "failed_dimensions": sorted(failed),
        "not_measured_dimensions": sorted(not_measured),
        "evaluated_criteria": evaluated,
        "policy_state": (policy or {}).get("policy_state"),
        "policy_lock_digest": (lock or {}).get("policy_digest"),
        "frozen_evaluation_digest": frozen.get("output_digest"),
        "frozen_evaluation_state": frozen.get("FROZEN_EVALUATION"),
        "frozen_access_count": frozen.get("access_count_after"),
        "corpus_audit": {
            "LABEL_EVIDENCE": (audit or {}).get("LABEL_EVIDENCE"),
            "physical_event_groups": (audit or {}).get("physical_event_groups"),
            "clip_count": (audit or {}).get("clip_count"),
            "label_counts_by_event": (audit or {}).get("label_counts_by_event"),
        },
        "permits_production_enablement": decision == PROMOTED,
        "override_available": False,
        "override_note": "there is no override. No function in this module accepts force, "
                         "override, ignore_failure or promote_anyway, and every gate raises "
                         "rather than warning.",
        "determinism": "a pure function of the locked policy, the frozen artefact, the integrity "
                       "audit and the corpus audit. No clock, no randomness, no filesystem.",
    }
    body["decision_digest"] = canonical_digest(body)
    return body


# Keys the driver appends to the decision artefact AFTER the deterministic body is digested:
# wall-clock stamps, archive pointers, derived views, and the fields carried forward for the
# earlier promotion gate's readers. None of them can change the decision, and excluding them is
# what keeps the digest reproducible from immutable inputs.
NON_BODY_KEYS = ("decision_digest", "decided_at_local_time", "previous_task_decision",
                 "downstream", "contact_promotion_gate", "PRODUCTION_DECISION", "headline",
                 "criteria", "criteria_count", "gate_order", "gate_order_rationale",
                 "gates_passed", "gates_failed", "gates_not_measured", "blocking_gates",
                 "deferred_gates", "deciding_gate", "permits_config_change",
                 "promotion_policy", "artefact_digests", "measured_limitations",
                 "restrictions_if_conditionally_ready", "alternative_ordering_note",
                 "engineering_readiness_note", "promotion_version",
                 "schema_note")


def decision_body(decision: Optional[dict]) -> dict:
    """The deterministic part of a decision artefact - everything the digest covers."""
    return {k: v for k, v in (decision or {}).items() if k not in NON_BODY_KEYS}


def verify_decision_untampered(decision: Optional[dict]) -> dict:
    """
    Recompute the decision digest to prove the artefact on disk was not hand-edited.

    Flipping `decision` from NOT_PROMOTED to PROMOTED in a text editor changes the body, so the
    recomputed digest stops matching. That is what makes the decision un-overridable in practice
    rather than only by convention.

    Accepts either the bare body or the full artefact: non-deterministic keys the driver appends
    afterwards are stripped, so a caller cannot fail this check merely by passing the whole file.
    """
    if not isinstance(decision, dict):
        return {"untampered": False, "reason": "no decision artefact"}
    body = decision_body(decision)
    recomputed = canonical_digest(body)
    return {
        "untampered": recomputed == decision.get("decision_digest"),
        "digest_recorded": decision.get("decision_digest"),
        "digest_recomputed": recomputed,
        "reason": ("the recorded digest matches the recomputed one"
                   if recomputed == decision.get("decision_digest") else
                   "the decision artefact was modified after it was produced - the recomputed "
                   "digest does not match the recorded one"),
    }


# ================================== STEPS 10-11: the production gate and downstream contract
def production_config_patch(decision: Optional[dict], locked_policy: Optional[dict],
                            locked_parameters: Optional[dict] = None) -> dict:
    """
    STEP 10. Generate the enabled production patch - or raise ConfigError.

    Raises `ConfigError` (the project's own configuration error type, so this failure is
    indistinguishable from any other invalid configuration) unless the automatic decision is
    PROMOTED and the decision artefact verifies as untampered.

    Never modifies the existing production configuration. Returns a SEPARATE patch document for a
    human to apply deliberately.
    """
    from src.config_validation import ConfigError

    state = (decision or {}).get("decision")
    if state != PROMOTED:
        raise ConfigError(
            f"refusing to generate an enabled contact configuration: the automatic promotion "
            f"decision is {state!r}, and only {PROMOTED} permits enablement. The contact layers "
            f"stay disabled, experimental and observe-only. There is no override.")
    tamper = verify_decision_untampered(decision)
    if not tamper["untampered"]:
        raise ConfigError(
            f"refusing to generate an enabled contact configuration: {tamper['reason']}. A "
            f"decision that does not reproduce its own digest cannot authorise anything.")
    if (locked_policy or {}).get("policy_state") != POLICY_LOCKED:
        raise ConfigError(
            "refusing to generate an enabled contact configuration: the promotion policy is not "
            "LOCKED, so the criteria the decision claims to have passed are not pinned.")

    params = dict(locked_parameters or {})
    nulls = sorted(k for k, v in params.items() if v is None)
    if nulls:
        raise ConfigError(
            f"refusing to generate an enabled contact configuration: locked parameters {nulls} "
            f"are null. Enabling a layer on a null calibrated value would decide event "
            f"boundaries on numbers nobody validated.")
    if params.get("source_is_frozen_test"):
        raise ConfigError(
            "refusing to generate an enabled contact configuration: the parameters name the "
            "frozen test as their source. Parameters come only from the locked "
            "development/validation artefacts.")

    return {
        "patch_version": "contact_promotion_patch/1",
        "apply_manually": True,
        "existing_production_config_modified": False,
        "patch": {
            "contact_detection": {"enabled": True, "mode": "validated",
                                  "action": "emit_validated_events",
                                  "policy_version": params.get("detection_policy_version")},
            "contact_event_segmentation": {"enabled": True, "mode": "validated",
                                           "action": "emit_validated_events",
                                           "policy_version":
                                               params.get("segmentation_policy_version")},
        },
        "preserved_unchanged": {
            "detector_checkpoints": "person, racket, shuttle, court - untouched",
            "shuttle_threshold": 0.55,
            "court_person_racket_behaviour": "unchanged",
            "disabled_association_layers": ["racket_association",
                                            "player_racket_shuttle_association",
                                            "shuttle_validity", "shuttle_temporal_filter"],
        },
        "enables_only": "the validated contact-event path",
        "downstream_fields_exposed": "only those named in the validated contact-event contract",
        "player_attribution_enabled": False,
        "shot_classification_enabled": False,
        "decision_digest": decision.get("decision_digest"),
        "policy_digest": canonical_digest(locked_policy),
    }


def downstream_state_for(decision: Optional[dict]) -> dict:
    """
    STEP 11. What downstream consumers receive, given the decision.

    On anything other than PROMOTED they receive CONTACT_UNAVAILABLE, and they may infer neither
    CONTACT nor NO_CONTACT nor AMBIGUOUS as validated truth.
    """
    from . import contact_promotion as P
    state = (decision or {}).get("decision")
    promoted = state == PROMOTED
    return {
        "decision": state,
        "published_status": (P.CONTACT_VALIDATED if promoted else P.CONTACT_UNAVAILABLE),
        "consumable": promoted,
        "evidence_level": (P.EVIDENCE_VALIDATED if promoted else P.EVIDENCE_UNAVAILABLE),
        "may_infer_contact": False if not promoted else True,
        "may_infer_no_contact": False,
        "may_infer_ambiguous_as_truth": False,
        "inference_rule": ("downstream consumers receive CONTACT_UNAVAILABLE and must infer "
                          "NOTHING - not CONTACT, not NO_CONTACT, not AMBIGUOUS - as validated "
                          "truth" if not promoted else
                          "only the validated contact-event contract is published"),
        "player_attribution": "NOT_IMPLEMENTED_IN_THIS_TASK",
        "shot_classification": "NOT_IMPLEMENTED_IN_THIS_TASK",
        "player_racket_shuttle_association": "REMAINS_DISABLED",
    }
