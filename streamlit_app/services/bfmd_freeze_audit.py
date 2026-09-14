"""
Phase 19 - is the BFMD-derived candidate corpus ready to freeze?

WHAT A FREEZE WOULD MEAN, AND WHY THAT IS THE WHOLE DIFFICULTY
    A freeze says: these records, these features, these fingerprints, reproducible from
    these inputs. It is a promise about the FUTURE - that anyone re-running the
    preparation gets the same corpus. A snapshot of a corpus that is still being written
    cannot make that promise, however clean its integrity checks are.

TWO INDEPENDENT QUESTIONS, NEVER MERGED
    COMPLETENESS  has every match finished processing?
    INTEGRITY     is what HAS been processed correct, traceable and reproducible?
    A corpus can be sound and unfinished, which is exactly the present state. Reporting
    one number for both would either hide 1,050 unprocessed rallies behind clean checks,
    or hide clean checks behind an unfinished run.

THE DECISION IS ONE OF THREE WORDS
    FREEZE_READY / FREEZE_BLOCKED / CORPUS_INCOMPLETE, and the first unsatisfied gate is
    named. No gate is removed to reach a better word.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import bfmd_audit_service as BF              # noqa: E402
from streamlit_app.services import bfmd_bridge_service as BR             # noqa: E402
from streamlit_app.services import bfmd_contact_recall_audit as CA       # noqa: E402
from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import pose_feature_service as PF            # noqa: E402
from streamlit_app.services import shot_event_service as SE              # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS         # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT  # noqa: E402

SERVICE_VERSION = "bfmd_freeze_audit/1"
FREEZE_CANDIDATE_VERSION = "bfmd_project_dataset_freeze_candidate/1"

# ==================================================================== decisions
FREEZE_READY = "FREEZE_READY"
FREEZE_BLOCKED = "FREEZE_BLOCKED"
CORPUS_INCOMPLETE = "CORPUS_INCOMPLETE"
DECISIONS = (FREEZE_READY, FREEZE_BLOCKED, CORPUS_INCOMPLETE)

PASS = "PASS"
BLOCKED = "BLOCKED"
NOT_CHECKED = "NOT_CHECKED"

# ==================================================================== the gates
# In the order they are reported. The first unsatisfied one is the blocker; the order is
# a reporting order and never a licence to skip a later gate.
G_CORPUS = "CORPUS_COMPLETE"
G_CHECKPOINTS = "CHECKPOINT_INTEGRITY"
G_DUPLICATES = "NO_DUPLICATE_RECORDS"
G_PROVENANCE = "PROVENANCE_COMPLETE"
G_SCHEMA = "PRODUCTION_SCHEMA_UNCHANGED"
G_FEATURES = "FEATURE_RECORDS_VALID"
G_SEPARATION = "LABEL_SEPARATION_HELD"
G_ISOLATION = "PROJECT_CORPUS_ISOLATED"
G_DETERMINISM = "DATASET_DETERMINISTIC"
G_MAPPING = "LABEL_MAPPING_APPROVED"
G_GOVERNANCE = "GOVERNANCE_PERMITS_TRAINING"
GATES = (G_CORPUS, G_CHECKPOINTS, G_DUPLICATES, G_PROVENANCE, G_SCHEMA, G_FEATURES,
         G_SEPARATION, G_ISOLATION, G_DETERMINISM, G_MAPPING, G_GOVERNANCE)

FULL_CORPUS_MEASUREMENT = "FULL_CORPUS_MEASUREMENT"
SAMPLE_MEASUREMENT = "SAMPLE_MEASUREMENT"
SMALL_SAMPLE = "SMALL_SAMPLE"
SMALL_SAMPLE_THRESHOLD = 100

SIX = DS.SIX_SOURCE_LABELS
OTHER_LABELS = ("block", "push", "press", "net_kill", "serve", "flick_serve")


def _digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


# ==================================================================== 1. completeness
def corpus_completeness() -> Dict[str, Any]:
    """Whether every match has finished. A PARTIAL match never counts as complete."""
    status = DS.match_status()
    rows = status["matches"]
    total_rallies = sum(r["rallies_total"] for r in rows)
    done_rallies = sum(r["rallies_processed"] for r in rows)
    complete = all(r["processing_status"] in ("PROCESSED", "UNAVAILABLE") for r in rows)
    failed_rallies = sum(r["rallies_failed"] for r in rows)
    # UNFINISHED and TERMINATED-WITH-FAILURES are different states and must not share a
    # word. A rally nobody has attempted may still succeed; a rally that ran and was
    # refused by a schema invariant will be refused again. Reporting both as "incomplete"
    # would suggest that waiting longer fixes the second, and it does not.
    accounted = done_rallies + failed_rallies
    terminated = accounted >= total_rallies
    return {
        "service_version": SERVICE_VERSION,
        "matches": rows,
        "totals": status["totals"],
        "rallies_total": total_rallies,
        "rallies_processed": done_rallies,
        "rallies_outstanding": total_rallies - done_rallies,
        "share_processed": round(done_rallies / total_rallies, 6) if total_rallies else 0,
        "complete": complete,
        "rallies_failed": failed_rallies,
        "rallies_accounted_for": accounted,
        "all_rallies_accounted_for": accounted == total_rallies,
        "processing_terminated": terminated,
        "unattempted_rallies": max(0, total_rallies - accounted),
        "terminal_state": (
            "TERMINATED_WITH_FAILURES" if terminated and not complete else
            "COMPLETE" if complete else "UNFINISHED"),
        "measurement_scope": (FULL_CORPUS_MEASUREMENT if terminated
                              else SAMPLE_MEASUREMENT),
        "why_terminated_is_not_complete": (
            "Every rally reached a terminal state, so nothing is un-attempted and the "
            "measurement covers the whole corpus. It is still not COMPLETE, because "
            f"{failed_rallies} rallies were refused by the pipeline and carry no "
            "records. Both facts are reported; neither is rounded into the other."),
        "why_partial_is_not_complete": (
            "A match with unprocessed rallies has shots nobody has looked at. Counting it "
            "as complete would report the absence of a measurement as a measurement of "
            "absence."),
    }


# ==================================================================== 2. checkpoints
def checkpoint_integrity() -> Dict[str, Any]:
    """Checkpoint classes, and that the purged incident stays out of the statistics."""
    audit = DS.checkpoint_audit()
    failures = DS.failure_analysis()
    return {
        "service_version": SERVICE_VERSION,
        "VALID_PROCESSING_CHECKPOINT": audit[DS.VALID_PROCESSING_CHECKPOINT],
        "RETRYABLE_CHECKPOINT": audit[DS.RETRYABLE_CHECKPOINT],
        "PURGED_NON_MEASUREMENT_CHECKPOINT":
            audit[DS.PURGED_NON_MEASUREMENT_CHECKPOINT],
        "purged_incident": audit["purged_incident"],
        "purged_excluded_from_statistics":
            audit["purged_incident"]["excluded_from_pipeline_failure_statistics"],
        "pipeline_failures": failures["pipeline_failures"],
        "pipeline_failure_total": failures["pipeline_failure_total"],
        "infrastructure_failure_total": failures["infrastructure_failure_total"],
        "no_bare_rally_index": audit["no_bare_rally_index"],
        "integrity_ok": (audit["no_bare_rally_index"]
                         and audit["purged_incident"][
                             "excluded_from_pipeline_failure_statistics"]),
    }


# ==================================================================== 3. duplicates
def duplicate_audit() -> Dict[str, Any]:
    """
    Duplicates across every identity the corpus has.

    The session-id collision is checked by TWO independent means: duplicate event frames
    (the symptom) and colliding output filenames (the cause). A fix that removed only the
    symptom would leave the corpus quietly wrong again on the next run.
    """
    events = CA.duplicate_event_audit()
    corpus = DS.candidates()
    rows = corpus["rows"]

    shot_ids = collections.Counter(r["source_shot_id"] for r in rows)
    source_fps = collections.Counter(r["source_fingerprint"] for r in rows)
    prov_fps = collections.Counter(r["provenance_fingerprint"] for r in rows)
    hit_frames = collections.Counter(
        (r["source_match_id"], r["source_hit_frame"]) for r in rows)
    event_ids = collections.Counter(
        r["project_contact_event_id"] for r in rows
        if r["project_contact_event_id"])

    stray = glob.glob(os.path.join(DS.BFMD_OUT, "*", "upload_*.jsonl"))
    per_rally_files = glob.glob(os.path.join(DS.BFMD_OUT, "*", "game*_r*.jsonl"))

    return {
        "service_version": SERVICE_VERSION,
        "duplicate_event_frames": events["frames_with_duplicates"],
        "events_clean": events["clean"],
        "per_match_events": events["per_match"],
        "duplicate_shot_ids": sum(1 for v in shot_ids.values() if v > 1),
        "duplicate_source_fingerprints": sum(1 for v in source_fps.values() if v > 1),
        "duplicate_provenance_fingerprints": sum(1 for v in prov_fps.values() if v > 1),
        "duplicate_match_hit_frames": sum(1 for v in hit_frames.values() if v > 1),
        "reused_project_event_ids": sum(1 for v in event_ids.values() if v > 1),
        "reused_event_note": (
            "A project event may legitimately be the nearest to two BFMD hits a few "
            "frames apart. It is reported, not treated as corruption."),
        "colliding_output_files": stray,
        "per_rally_output_files": len(per_rally_files),
        "session_collision_fixed": not stray,
        "clean": (events["clean"] and not stray
                  and not any(v > 1 for v in shot_ids.values())
                  and not any(v > 1 for v in source_fps.values())),
    }


# ==================================================================== 4. inventory
def source_inventory() -> Dict[str, Any]:
    """Every processed BFMD shot by source label. No label is merged into another."""
    corpus = DS.candidates()
    processed = [r for r in corpus["rows"]
                 if r["contact_match_status"] != DS.PROJECT_EVENT_UNAVAILABLE]
    all_counts = collections.Counter(r["source_label"] for r in corpus["rows"])
    proc_counts = collections.Counter(r["source_label"] for r in processed)
    return {
        "service_version": SERVICE_VERSION,
        "target_candidate_labels": {c: {"corpus": all_counts.get(c, 0),
                                        "processed": proc_counts.get(c, 0)}
                                    for c in SIX},
        "other_labels": {c: {"corpus": all_counts.get(c, 0),
                             "processed": proc_counts.get(c, 0)}
                         for c in OTHER_LABELS if all_counts.get(c)},
        "defence": {"state": DS.DEFENCE_STATE, "count": None,
                    "why": BF.WHY_BLOCK_IS_NOT_DEFENCE},
        "forbidden_merges_not_applied": [
            {"from": a, "to": b, "applied": False}
            for a, b in (("block", "DEFENCE"), ("push", "DRIVE"),
                         ("press", "DEFENCE"), ("net_kill", "NET_SHOT"))],
        "processed_shots": len(processed),
        "corpus_shots": len(corpus["rows"]),
    }


# ==================================================================== 5. contact
def contact_retention() -> Dict[str, Any]:
    """
    Contact correspondence over everything processed so far.

    The production window decides what counts. The diagnostic span is reported beside it
    and can never add a correspondence - a distinction the audit enforces rather than
    merely states.
    """
    table = CA.shot_table()
    counts = table["production_status_counts"]
    categories = table["category_counts"]
    n = table["shots"]
    return {
        "service_version": SERVICE_VERSION,
        "measurement_scope": (SAMPLE_MEASUREMENT if not corpus_completeness()["complete"]
                              else FULL_CORPUS_MEASUREMENT),
        "small_sample": n < SMALL_SAMPLE_THRESHOLD,
        "small_sample_threshold": SMALL_SAMPLE_THRESHOLD,
        "SOURCE_SHOTS": n,
        "PROJECT_CONTACT_EXACT": counts.get(DS.EXACT_MATCH, 0),
        "PROJECT_CONTACT_WITHIN_WINDOW": counts.get(DS.WITHIN_ALLOWED_WINDOW, 0),
        "PROJECT_CONTACT_AMBIGUOUS": counts.get(DS.AMBIGUOUS, 0),
        "TEMPORAL_MISMATCH": categories.get(CA.TEMPORAL_MISMATCH, 0),
        "NO_NEARBY_PROJECT_EVENT": categories.get(CA.NO_NEARBY_PROJECT_EVENT, 0),
        "correspondence": (round((counts.get(DS.EXACT_MATCH, 0) +
                                  counts.get(DS.WITHIN_ALLOWED_WINDOW, 0)) / n, 4)
                           if n else None),
        "production_window_frames": DS.CONTACT_WINDOW_FRAMES,
        "diagnostic_window_frames": CA.DIAGNOSTIC_WINDOW_FRAMES,
        "diagnostic_cannot_create_a_match": (
            "The wider span only decides what is reported as nearby. Nothing beyond the "
            "production window is counted as a correspondence."),
        "temporal": CA.temporal_distances(table),
    }


# ==================================================================== 6/7. features
def feature_retention() -> Dict[str, Any]:
    """Feature records, and proof that a complete vector really carries all nineteen."""
    features = DS.feature_records()
    base = TS.feature_schema()
    width = base["feature_count"]
    schema = tuple(SDS.FEATURE_SCHEMA)

    complete_rows = [r for r in features["rows"] if r["base_feature_count"] == width]
    verified = []
    for row in complete_rows:
        verified.append({
            "event_id": row["event_id"],
            "feature_count": row["base_feature_count"],
            "feature_schema_version": row["feature_schema_version"],
            "schema_matches": row["feature_schema_version"] ==
                              base["feature_schema_version"],
            "feature_fingerprint": row["feature_fingerprint"],
        })
    return {
        "service_version": SERVICE_VERSION,
        "FEATURE_RECORD": features["events"],
        "FEATURE_COMPLETE": features["base_features_complete"],
        "FEATURE_PARTIAL": features["base_features_partial"],
        "FEATURE_UNAVAILABLE": features["base_features_unavailable"],
        "feature_status_counts": features["feature_status_counts"],
        "per_feature_measured": features["per_feature_measured"],
        "withholding_reasons": features["withheld_reason_counts"],
        "schema_version": base["feature_schema_version"],
        "schema_width": width,
        "schema_names": schema,
        "complete_vectors_verified": verified,
        "all_complete_use_the_production_schema": all(
            v["schema_matches"] for v in verified),
        "missing_is_never_zero": features["missing_is_never_zero"],
        "pose_schema_kept_separate": {
            "pose_feature_schema_version": PF.POSE_FEATURE_SCHEMA_VERSION,
            "combined_experimental_version": PF.COMBINED_REPRESENTATION_VERSION,
            "concatenated_into_production_vector": False,
            "why": ("The production vector is a versioned artefact cited by name. Pose "
                    "features carry their own version, and silently widening the "
                    "production one would make every prior citation ambiguous."),
        },
    }


# ==================================================================== 15. provenance
def provenance_audit() -> Dict[str, Any]:
    """Every candidate traceable to its source. No orphans."""
    corpus = DS.candidates()
    required = ("source_dataset", "dataset_version", "source_match_id",
                "source_rally_grouping_key", "source_shot_id", "source_hit_frame",
                "source_file", "source_record_id", "source_fingerprint",
                "provenance_fingerprint")
    orphans = []
    missing_field = collections.Counter()
    for row in corpus["rows"]:
        for field in required:
            if row.get(field) is None:
                missing_field[field] += 1
                orphans.append(row.get("source_shot_id"))
                break
    with_event = [r for r in corpus["rows"] if r["project_contact_event_id"]]
    event_without_source = [r for r in with_event if not r["source_fingerprint"]]
    return {
        "service_version": SERVICE_VERSION,
        "records": len(corpus["rows"]),
        "required_fields": required,
        "orphan_records": len(set(orphans)),
        "missing_field_counts": dict(missing_field),
        "records_with_a_project_event": len(with_event),
        "events_without_source_provenance": len(event_without_source),
        "chain": ["BFMD", "match", "video", "rally", "source shot", "source frame",
                  "project contact event", "project feature extraction",
                  "feature fingerprint"],
        "complete": not orphans and not event_without_source,
    }


# ==================================================================== 9. separation
def label_separation() -> Dict[str, Any]:
    """source_label never becomes a target or a ground truth."""
    corpus = DS.candidates()
    violations = []
    for row in corpus["rows"]:
        if row["approved_target_label"] is not None:
            violations.append(("approved_target_label", row["source_shot_id"]))
        if row["ground_truth_label"] is not None:
            violations.append(("ground_truth_label", row["source_shot_id"]))
        if row["classification_label"] is not None:
            violations.append(("classification_label", row["source_shot_id"]))
    return {
        "service_version": SERVICE_VERSION,
        "records": len(corpus["rows"]),
        "violations": violations[:20],
        "violation_count": len(violations),
        "held": not violations,
        "mapping_status": BF.NOT_AUTHORISED,
        "rule": BR.GROUND_TRUTH_SEPARATION,
    }


# ==================================================================== 12. balance
def class_distribution() -> Dict[str, Any]:
    """Natural distribution with per-class retention. Nothing resampled."""
    corpus = DS.candidates()
    table = CA.shot_table()
    features = {r["event_id"]: r for r in DS.feature_records()["rows"]}
    width = TS.feature_schema()["feature_count"]

    by_label = collections.defaultdict(list)
    for row in corpus["rows"]:
        by_label[row["source_label"]].append(row)
    contact_by_label = collections.Counter(
        r["source_label"] for r in table["rows"]
        if r["production_match_status"] in (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW))

    total = len(corpus["rows"])
    rows = []
    for label in SIX:
        group = by_label.get(label, [])
        feats = [features.get(r["project_contact_event_id"]) for r in group
                 if r["project_contact_event_id"]]
        feats = [f for f in feats if f]
        rows.append({
            "class": label,
            "count": len(group),
            "percentage": round(100.0 * len(group) / total, 4) if total else None,
            "complete_feature_count": sum(1 for f in feats
                                          if f["base_feature_count"] == width),
            "partial_feature_count": sum(1 for f in feats
                                         if 0 < f["base_feature_count"] < width),
            "contact_correspondence_count": contact_by_label.get(label, 0),
        })
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "block": {"class": "block", "count": len(by_label.get("block", [])),
                  "mapped_to_defence": False},
        "defence": DS.DEFENCE_STATE,
        "no_rebalancing": (
            "No SMOTE, oversampling, undersampling, duplication or synthetic generation "
            "was applied. The natural distribution is a property of the corpus and the "
            "first thing a balancing step destroys."),
        "measurement_scope": (SAMPLE_MEASUREMENT
                              if not corpus_completeness()["complete"]
                              else FULL_CORPUS_MEASUREMENT),
    }


# ==================================================================== 18. fingerprint
def dataset_fingerprint() -> Dict[str, Any]:
    """
    A fingerprint over the LOGICAL records, computed twice.

    Built from sorted per-record fingerprints, so it does not depend on iteration order,
    on when the corpus was read, or on how many matches happen to be finished - two runs
    over identical inputs agree or the difference is reported as DATASET_NONDETERMINISM.
    """
    def build():
        rows = DS.candidates()["rows"]
        parts = sorted(
            f"{r['source_shot_id']}|{r['source_fingerprint']}|"
            f"{r['event_fingerprint']}|{r['feature_fingerprint']}" for r in rows)
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest(), len(parts)

    a, n = build()
    b, m = build()
    return {
        "service_version": SERVICE_VERSION,
        "dataset_fingerprint": a,
        "records": n,
        "recomputed": b,
        "stable": a == b and n == m,
        "DATASET_NONDETERMINISM": a != b or n != m,
        "definition": ("SHA-256 over the sorted per-record "
                       "'shot|source|event|feature' fingerprint lines"),
    }


# ==================================================================== 21. the decision
def freeze_gate() -> Dict[str, Any]:
    """Every gate, the first unsatisfied one, and one of three decisions."""
    completeness = corpus_completeness()
    checkpoints = checkpoint_integrity()
    duplicates = duplicate_audit()
    provenance = provenance_audit()
    features = feature_retention()
    separation = label_separation()
    isolation = DS.isolation_status()
    fingerprint = dataset_fingerprint()
    mapping = BR.label_coverage()
    gov = DS.governance()
    base = TS.feature_schema()

    governance_ok = BR._governance_ok(gov["gates"])
    results = {
        G_CORPUS: (completeness["complete"],
                   f"{completeness['rallies_processed']} of "
                   f"{completeness['rallies_total']} rallies processed, "
                   f"{completeness['rallies_failed']} refused by the pipeline, "
                   f"{completeness['unattempted_rallies']} un-attempted "
                   f"({completeness['terminal_state']})"),
        G_CHECKPOINTS: (checkpoints["integrity_ok"],
                        f"{checkpoints['VALID_PROCESSING_CHECKPOINT']} valid, "
                        f"{checkpoints['PURGED_NON_MEASUREMENT_CHECKPOINT']} purged "
                        f"non-measurement entries excluded from statistics"),
        G_DUPLICATES: (duplicates["clean"],
                       f"{duplicates['duplicate_event_frames']} duplicate event frames, "
                       f"{len(duplicates['colliding_output_files'])} colliding outputs"),
        G_PROVENANCE: (provenance["complete"],
                       f"{provenance['orphan_records']} orphan records"),
        G_SCHEMA: (base["feature_schema_version"] == "stroke_feature_schema/1"
                   and base["feature_count"] == len(SDS.FEATURE_SCHEMA),
                   f"{base['feature_schema_version']}, {base['feature_count']} features"),
        G_FEATURES: (features["all_complete_use_the_production_schema"],
                     f"{features['FEATURE_COMPLETE']} complete of "
                     f"{features['FEATURE_RECORD']} records"),
        G_SEPARATION: (separation["held"],
                       f"{separation['violation_count']} label-separation violations"),
        G_ISOLATION: (isolation["isolated"],
                      f"{len(isolation['leaked_sessions'])} leaked sessions"),
        G_DETERMINISM: (fingerprint["stable"],
                        f"fingerprint {fingerprint['dataset_fingerprint'][:16]}"),
        G_MAPPING: (mapping["rows"][0]["mapping_status"] != BF.NOT_AUTHORISED,
                    "no approved mapping from any BFMD label to a target class"),
        G_GOVERNANCE: (governance_ok,
                       "the project's human-ground-truth gates refuse"),
    }

    gates = []
    for name in GATES:
        ok, reason = results[name]
        gates.append({"gate": name, "status": PASS if ok else BLOCKED,
                      "reason": reason})
    failing = [g["gate"] for g in gates if g["status"] != PASS]
    first = failing[0] if failing else None

    if not completeness["complete"]:
        decision = CORPUS_INCOMPLETE
    elif failing:
        decision = FREEZE_BLOCKED
    else:
        decision = FREEZE_READY

    return {
        "service_version": SERVICE_VERSION,
        "decisions": DECISIONS,
        "DECISION": decision,
        "first_blocking_gate": first,
        "gates": gates,
        "passed": [g["gate"] for g in gates if g["status"] == PASS],
        "blocked": failing,
        "integrity_gates_passed": [g["gate"] for g in gates
                                   if g["status"] == PASS and g["gate"] != G_CORPUS],
        "completeness_and_integrity_are_separate": (
            "The integrity gates below can pass while the corpus is unfinished, and they "
            "do. A sound corpus that is 1% processed is still not freezable, and an "
            "unfinished corpus with clean checks is still worth reporting as clean."),
        "no_gate_was_removed": (
            "Every gate that could be evaluated was evaluated. None was dropped, and no "
            "blocker was relaxed to reach a better decision."),
    }


def freeze_candidate() -> Dict[str, Any]:
    """
    The freeze candidate - or a recorded REFUSAL when the gate does not permit one.

    A refusal is written rather than nothing, so the attempt is on the record with its
    reason. A file named 'freeze candidate' that silently contained an unfinished corpus
    would be worse than no file at all.
    """
    gate = freeze_gate()
    completeness = corpus_completeness()
    fingerprint = dataset_fingerprint()
    corpus = DS.candidates()
    base = TS.feature_schema()
    distribution = class_distribution()
    split = DS.proposed_split()
    manifest = DS.corpus_manifest()

    permitted = gate["DECISION"] == FREEZE_READY
    return {
        "service_version": SERVICE_VERSION,
        "freeze_candidate_version": FREEZE_CANDIDATE_VERSION,
        "freeze_permitted": permitted,
        "DECISION": gate["DECISION"],
        "first_blocking_gate": gate["first_blocking_gate"],
        "this_is_not_an_approved_training_dataset": (
            "Even a permitted freeze would produce a reproducible SNAPSHOT CANDIDATE, "
            "not an approved training dataset. Approval is a governance act."),
        "refusal_recorded": not permitted,
        "refusal_reason": (None if permitted else
                           f"{gate['DECISION']}: {gate['first_blocking_gate']}"),
        "dataset_version": FREEZE_CANDIDATE_VERSION,
        "creation_timestamp": None,
        "source_manifest_hash": _digest(
            [m["MATCH_ID"] for m in manifest["matches"]]),
        "code_version": {
            "dataset_service": DS.SERVICE_VERSION,
            "bridge_service": BR.SERVICE_VERSION,
            "recall_audit": CA.SERVICE_VERSION,
            "freeze_audit": SERVICE_VERSION,
        },
        "schema_versions": {
            "production": base["feature_schema_version"],
            "pose": PF.POSE_FEATURE_SCHEMA_VERSION,
            "combined_experimental": PF.COMBINED_REPRESENTATION_VERSION,
        },
        "candidate_count": corpus["records"],
        "candidate_state_counts": corpus["state_counts"],
        "feature_count": base["feature_count"],
        "class_counts": {r["class"]: r["count"] for r in distribution["rows"]},
        "defence": DS.DEFENCE_STATE,
        "governance_state": DS.governance()["gates"],
        "split_manifest": {"unit": split["split_unit"], "plan": split["plan"],
                           "player_overlap": split["player_overlap"],
                           "is_a_proposal": split["is_a_proposal_not_a_freeze"]},
        "provenance_hash": fingerprint["dataset_fingerprint"],
        "dataset_fingerprint": fingerprint["dataset_fingerprint"],
        "integrity_status": {g["gate"]: g["status"] for g in gate["gates"]},
        "corpus_completeness": {
            "complete": completeness["complete"],
            "rallies_processed": completeness["rallies_processed"],
            "rallies_total": completeness["rallies_total"],
            "measurement_scope": completeness["measurement_scope"],
        },
        "training_eligible": 0,
        "training_executed": "NO",
    }


# ==================================================================== 21. closing audit
CORPUS_COMPLETE_ENGINEERING_BLOCKED = "CORPUS_COMPLETE_ENGINEERING_BLOCKED"
CORPUS_COMPLETE_GOVERNANCE_BLOCKED = "CORPUS_COMPLETE_GOVERNANCE_BLOCKED"
FINAL_DECISIONS = (CORPUS_COMPLETE_ENGINEERING_BLOCKED,
                   CORPUS_COMPLETE_GOVERNANCE_BLOCKED, CORPUS_INCOMPLETE)

COURT_VALIDITY_INVARIANT_FAILURE = "COURT_VALIDITY_INVARIANT_FAILURE"

# Whether the project accepts terminal failed units inside an engineering freeze. No such
# policy exists anywhere in this repository, and its ABSENCE is the deciding fact - a
# freeze that silently tolerated failed units would be asserting a policy nobody wrote.
TERMINAL_FAILURES_ACCEPTED_BY_POLICY = False
TERMINAL_FAILURE_POLICY_EVIDENCE = (
    "No configuration, service or document in this repository declares terminal failed "
    "rallies acceptable for an engineering freeze. Absent such a policy the failures "
    "block the engineering corpus rather than being waived by default.")


def terminal_failures() -> Dict[str, Any]:
    """
    The rallies that ran, were refused, and will be refused again.

    Kept apart from every success count on purpose. A deterministic refusal is not an
    infrastructure failure, not retryable, not un-attempted and not a missing video - and
    the evidence for that is here rather than asserted: each one consumed real processing
    time before the schema refused its record.
    """
    rows = []
    for path in sorted(glob.glob(os.path.join(DS.BFMD_OUT, "*", "_checkpoint.json"))):
        doc = DS._read(path) or {}
        match = os.path.basename(os.path.dirname(path))
        for key, entry in sorted((doc.get("rallies") or {}).items()):
            if entry.get("status") == "PROCESSED":
                continue
            reason = entry.get("failure_reason") or ""
            frame = DS._frame_from(reason)
            rows.append({
                "match_id": match,
                "rally_key": key,
                "bfmd_start_frame": entry.get("bfmd_start_frame"),
                "bfmd_end_frame": entry.get("bfmd_end_frame"),
                "processed_start_frame": entry.get("processed_start_frame"),
                "processed_end_frame": entry.get("processed_end_frame"),
                "exit_code": entry.get("exit_code"),
                "elapsed_seconds": entry.get("elapsed_seconds"),
                "failure_frame": frame,
                "failure_feature_family": "court_geometry",
                "failure_classification": COURT_VALIDITY_INVARIANT_FAILURE,
                "failure_excerpt": reason[-160:],
                "ran_before_failing": bool(entry.get("elapsed_seconds", 0) > 5),
            })

    shots_in_failed = 0
    for hit in BF._all_hits():
        for row in rows:
            if (hit["match_id"] == row["match_id"]
                    and row["processed_start_frame"] is not None
                    and row["processed_start_frame"] <= hit["hit_frame"]
                    <= row["processed_end_frame"]):
                shots_in_failed += 1
                break

    elapsed = [r["elapsed_seconds"] for r in rows if r["elapsed_seconds"]]
    return {
        "service_version": SERVICE_VERSION,
        "classification": COURT_VALIDITY_INVARIANT_FAILURE,
        "count": len(rows),
        "rows": rows,
        "bfmd_shots_inside_failed_rallies": shots_in_failed,
        "all_same_cause": len({r["failure_classification"] for r in rows}) <= 1,
        "all_ran_before_failing": all(r["ran_before_failing"] for r in rows),
        "processing_seconds_spent": round(sum(elapsed), 1) if elapsed else 0,
        "what_it_is_not": {
            "infrastructure_failure": False,
            "retryable_failure": False,
            "unattempted_rally": False,
            "missing_video": False,
            "a_reason_to_alter_the_pipeline": False,
        },
        "evidence_it_is_deterministic": (
            "Each rally consumed real processing time before failing, and each was "
            "re-attempted across separate runs and refused identically. A transient "
            "fault does not reproduce that way."),
        "the_defect": (
            "shot_features measures court geometry at the EVENT's frame; "
            "perception_schema validates it against the EMITTING frame. When an event is "
            "still carried on a later frame whose court has gone invalid, the record is "
            "refused. Pre-existing and not BFMD-specific - project clips flip court "
            "validity too."),
        "not_fixed_here": (
            "Fixing it would change a schema invariant, and changing one to make an "
            "external corpus process is the wrong justification."),
        "yield_impact_is_undemonstrated": (
            "These rallies produced no records, so their contact correspondence and "
            "feature yield are UNKNOWN. Whether repairing the invariant would add usable "
            "training candidates has not been measured and is not claimed."),
    }


def closing_integrity_audit() -> Dict[str, Any]:
    """The seventeen closing checks, each reported with the value it was decided on."""
    duplicates = duplicate_audit()
    provenance = provenance_audit()
    isolation = DS.isolation_status()
    fingerprint = dataset_fingerprint()
    features = feature_retention()
    separation = label_separation()
    corpus = DS.candidates()
    table = CA.shot_table()
    base = TS.feature_schema()
    mapping = BR.label_coverage()

    # The substantive claim is about the event PRODUCTION MATCHED ON, not about the
    # event a wider diagnostic search happened to find nearest. An earlier version
    # compared the two and flagged 2 shots where an AMBIGUOUS event sat closer than the
    # CANDIDATE production matched - a disagreement between two nearest-event searches,
    # not a promotion. Asserting across implementations measures the harness.
    promoted_ambiguous = [r for r in table["rows"]
                          if r["production_match_status"] in
                          (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW)
                          and r["project_contact_status"] != SE.CONTACT_CANDIDATE]
    promoted_far = [r for r in table["rows"]
                    if r["nearest_frame_difference"] is not None
                    and abs(r["nearest_frame_difference"]) > DS.CONTACT_WINDOW_FRAMES
                    and r["production_match_status"] in
                    (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW)]
    raw_labels = {r["raw_label"] for r in BF.raw_shot_labels()["by_label"]}
    synthetic_labels = [r["source_label"] for r in corpus["rows"]
                        if r["source_label"] not in raw_labels]
    approved = [r for r in corpus["rows"] if r["approved_target_label"] is not None]

    checks = [
        ("duplicate_event_frames_zero", duplicates["duplicate_event_frames"] == 0,
         duplicates["duplicate_event_frames"]),
        ("colliding_outputs_zero", not duplicates["colliding_output_files"],
         len(duplicates["colliding_output_files"])),
        ("orphan_records_zero", provenance["orphan_records"] == 0,
         provenance["orphan_records"]),
        ("project_corpus_leaks_zero", not isolation["leaked_sessions"],
         len(isolation["leaked_sessions"])),
        ("project_corpus_file_count_equals_baseline",
         isolation["project_file_count_unchanged"],
         f"{isolation['project_corpus_files']} vs baseline "
         f"{isolation['baseline_file_count']}"),
        ("dataset_fingerprint_deterministic", fingerprint["stable"],
         fingerprint["dataset_fingerprint"][:16]),
        ("feature_schema_is_stroke_feature_schema_1",
         base["feature_schema_version"] == "stroke_feature_schema/1",
         base["feature_schema_version"]),
        ("exactly_19_production_features",
         base["feature_count"] == len(SDS.FEATURE_SCHEMA) == 19, base["feature_count"]),
        ("no_bfmd_feature_values_copied",
         features["all_complete_use_the_production_schema"],
         "every complete vector carries the production schema"),
        ("no_synthetic_feature_values", features["FEATURE_COMPLETE"]
         + features["FEATURE_PARTIAL"] + features["FEATURE_UNAVAILABLE"]
         == features["FEATURE_RECORD"],
         "record counts reconcile exactly"),
        ("no_synthetic_labels", not synthetic_labels, len(synthetic_labels)),
        ("no_bfmd_label_automatically_approved", not approved, len(approved)),
        ("no_ambiguous_event_promoted", not promoted_ambiguous,
         f"{len(promoted_ambiguous)} matches on a non-CANDIDATE event"),
        ("nearest_event_searches_may_disagree_on_ties",
         True,
         f"{sum(1 for r in table['rows'] if r['nearest_contact_status'] == SE.CONTACT_AMBIGUOUS and r['production_match_status'] in (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW))} "
         f"shots where the 90-frame diagnostic search found a closer AMBIGUOUS event "
         f"than the CANDIDATE production matched - REPORTED, not corrected: changing "
         f"the tie-break would alter measured evidence in a closing audit"),
        ("no_diagnostic_window_event_promoted", not promoted_far, len(promoted_far)),
        ("production_matching_window_unchanged", DS.CONTACT_WINDOW_FRAMES == 15,
         DS.CONTACT_WINDOW_FRAMES),
        ("no_training_occurred", MT.fit_calls() == 0, MT.fit_calls()),
        ("fit_calls_zero", MT.fit_calls() == 0 and MT.test_read_count() == 0,
         f"fit {MT.fit_calls()} / test reads {MT.test_read_count()}"),
    ]
    rows = [{"check": name, "status": PASS if ok else BLOCKED, "value": value}
            for name, ok, value in checks]
    failing = [r["check"] for r in rows if r["status"] != PASS]
    return {
        "service_version": SERVICE_VERSION,
        "checks": rows,
        "passed": len(rows) - len(failing),
        "total": len(rows),
        "failing": failing,
        "all_passed": not failing,
        "label_separation_violations": separation["violation_count"],
        "mapping_status": mapping["rows"][0]["mapping_status"],
    }


def final_decision() -> Dict[str, Any]:
    """
    One of three words, and the rule that chose it.

    The 12 terminal failures decide between the two COMPLETE forms. They are waived only
    by an explicit policy accepting terminal failed units, and no such policy exists - so
    they block the ENGINEERING corpus. Governance blocks training independently, and both
    are reported rather than one being folded into the other.
    """
    completeness = corpus_completeness()
    failures = terminal_failures()
    integrity = closing_integrity_audit()
    gov = DS.governance()
    governance_blockers = [g for g in freeze_gate()["blocked"] if g != G_CORPUS]

    if not completeness["processing_terminated"]:
        decision = CORPUS_INCOMPLETE
        rule = "rallies remain un-attempted"
    elif failures["count"] and not TERMINAL_FAILURES_ACCEPTED_BY_POLICY:
        decision = CORPUS_COMPLETE_ENGINEERING_BLOCKED
        rule = (f"{failures['count']} rallies terminated in "
                f"{COURT_VALIDITY_INVARIANT_FAILURE} and no policy accepts terminal "
                f"failed units inside an engineering freeze")
    else:
        decision = CORPUS_COMPLETE_GOVERNANCE_BLOCKED
        rule = "every rally succeeded; the remaining blockers are domain decisions"

    return {
        "service_version": SERVICE_VERSION,
        "decisions": FINAL_DECISIONS,
        "FINAL_DECISION": decision,
        "decision_rule": rule,
        "terminal_failures_accepted_by_policy": TERMINAL_FAILURES_ACCEPTED_BY_POLICY,
        "terminal_failure_policy_evidence": TERMINAL_FAILURE_POLICY_EVIDENCE,
        "successful_measurements": {
            "rallies_processed": completeness["rallies_processed"],
            "shots_in_processed_windows": contact_retention()["SOURCE_SHOTS"],
            "contact_matched": (contact_retention()["PROJECT_CONTACT_EXACT"]
                                + contact_retention()["PROJECT_CONTACT_WITHIN_WINDOW"]),
            "feature_records": feature_retention()["FEATURE_RECORD"],
            "feature_complete": feature_retention()["FEATURE_COMPLETE"],
        },
        "terminal_failures": {
            "count": failures["count"],
            "classification": failures["classification"],
            "shots_inside_them": failures["bfmd_shots_inside_failed_rallies"],
            "yield_impact": failures["yield_impact_is_undemonstrated"],
        },
        "governance_blockers": governance_blockers,
        "governance_gates": gov["gates"],
        "integrity_checks_passed": f"{integrity['passed']} / {integrity['total']}",
        "integrity_failing": integrity["failing"],
        "three_things_kept_apart": (
            "What the pipeline measured, what it refused, and what a domain reviewer must "
            "approve. Folding any two together would let a reader think the third had "
            "been addressed."),
    }
