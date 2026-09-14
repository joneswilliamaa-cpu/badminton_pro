"""
The final dataset freeze gate: the last check before a stroke classifier may be trained.

WHAT THIS IS
    Ten mandatory gates evaluated INDEPENDENTLY, spanning both halves of the chain — the
    human-governance half that `project_annotation_service` owns, and the dataset half
    that `stroke_training_set_service` and `stroke_model_training_service` own. Neither of
    those alone answers "may we freeze and train", because each can only see its own side.

    Nothing here re-decides anything. Every gate reads the service that owns it, and this
    module's only judgement is the conjunction.

WHY EACH GATE CARRIES ITS BLOCKING RECORDS
    A gate that says NO and nothing else sends a reader to search. Each result names the
    count it examined and the records that blocked it, so the next action is visible
    rather than inferred.

THE VOCABULARY IS NOT COLLAPSED
    PASS / BLOCKED / NOT_CHECKED / NOT_APPLICABLE, the project's existing gate values.
    BLOCKED is an approval that does not exist; NOT_CHECKED is a gate never reached. A
    zero in place of either would lose which one applies, and they have different
    remedies.

FREEZING IS NOT ATTEMPTED WHEN BLOCKED
    A blocked run writes a blocked report and leaves the previous freeze digest exactly as
    it was. Re-freezing on a failed attempt would move a digest that nothing has earned.
"""
from __future__ import annotations

import datetime
import glob
import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit_app.services import domain_review_service as DRV          # noqa: E402
from streamlit_app.services import project_annotation_service as PA      # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402

SERVICE_VERSION = "final_dataset_freeze/1"

# The project's existing gate vocabulary. Reused rather than redeclared.
PASS = "PASS"
BLOCKED = PA.BLOCKED
NOT_CHECKED = PA.NOT_CHECKED
NOT_APPLICABLE = PA.NOT_APPLICABLE
GATE_STATUSES = (PASS, BLOCKED, NOT_CHECKED, NOT_APPLICABLE)

TRAINED = "TRAINED"
FINAL_DATASET_BLOCKED = "BLOCKED"

# ==================================================================== the ten gates
G_HUMAN = "HUMAN_ANNOTATED"
G_DEFINITIONS = "DEFINITIONS_APPROVED"
G_QUESTIONS = "DOMAIN_QUESTIONS_RESOLVED"
G_POLICY = "INTER_RATER_POLICY_APPROVED"
G_GROUND_TRUTH = "GROUND_TRUTH_APPROVED"
G_SCHEMA = "FEATURE_SCHEMA_COMPATIBLE"
G_IMMUTABLE = "FEATURE_VECTOR_IMMUTABLE"
G_PROVENANCE = "PROVENANCE_COMPLETE"
G_SPLIT = "SPLIT_ISOLATION_VERIFIED"
G_EVALUATION = "EVALUATION_POLICY_APPROVED"

MANDATORY_GATES = (G_HUMAN, G_DEFINITIONS, G_QUESTIONS, G_POLICY, G_GROUND_TRUTH,
                   G_SCHEMA, G_IMMUTABLE, G_PROVENANCE, G_SPLIT, G_EVALUATION)


def _analyses() -> Dict[str, Sequence[dict]]:
    from streamlit_app.services import pipeline_service as PS
    out: Dict[str, Sequence[dict]] = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        session = os.path.basename(path)[:-5]
        try:
            out[session] = PS.frame_records(session)
        except Exception:                                    # noqa: BLE001
            continue
    return out


def _read(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):                            # pragma: no cover
        return {}


def freeze_gate(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                corpus: Optional[dict] = None,
                governance: Optional[Dict[str, Any]] = None,
                approvals: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Every mandatory gate, evaluated on its own, with the records that block it.

    The parameters default to the live state and exist so the OPEN path can be verified
    against fixtures. A gate chain that has only ever been seen shut is a chain nobody
    has watched open.
    """
    analyses = _analyses() if analyses is None else analyses
    approval = governance or DRV.get_definition_approval_status(approvals=approvals)
    definitions = DRV.definition_states(approvals)
    unresolved = list((approval.get("questions") or {}).get("unresolved") or [])
    policy = PA.inter_rater_policy()
    evaluation = MT.evaluation_policy()
    control = PA.quality_control(analyses, corpus)
    candidates = PA.eligible_candidates(analyses)
    eligibility = PA.training_eligibility(analyses, corpus, governance, approvals)
    split = PA.split_isolation(analyses)
    schema = TS.feature_schema()
    records = [r for group in PA.annotations_by_event(corpus).values() for r in group]

    mutated = []
    for record in records:
        candidate = next((c for c in candidates
                          if c["event_id"] == record.get("event_id")), None)
        if candidate and not PA.verify_feature_immutability(
                candidate, record.get("feature_fingerprint"), analyses)["matches"]:
            mutated.append(record.get("event_id"))

    incomplete_provenance = [
        r.get("event_id") for r in records
        if not all(r.get(field) for field in
                   ("reviewer_id", "reviewer_role", "reviewer_qualification_basis",
                    "rationale", "created_at", "protocol_version", "taxonomy_version"))]

    # A vector that is EMPTY is not schema-compatible. An empty set is a subset of the
    # schema, and treating that as compatible would admit an event with no measurement.
    schema_incompatible = [
        row["event_id"] for row in candidates
        if not row["requirements"][PA.C_SCHEMA] or not row["features_present"]]

    unapproved_definitions = [row["label"] for row in definitions
                              if row["approval_status"] != DRV.APPROVED]

    def gate(name: str, ok: bool, count: Any, reason: str,
             blocking: Sequence[Any] = (), status: Optional[str] = None
             ) -> Dict[str, Any]:
        return {"gate": name,
                "status": status or (PASS if ok else BLOCKED),
                "count": count,
                "reason": reason,
                "blocking_records": list(blocking)[:50],
                "blocking_record_count": len(list(blocking))}

    results = [
        gate(G_HUMAN, control["annotated"] > 0, control["annotated"],
             f"{control['annotated']} of {control['total_candidates']} eligible events "
             f"carry a human annotation",
             [] if control["annotated"] else ["no annotation exists"]),
        gate(G_DEFINITIONS, not unapproved_definitions,
             f"{len(definitions) - len(unapproved_definitions)} / {len(definitions)}",
             "every target definition needs an approved domain decision",
             unapproved_definitions),
        gate(G_QUESTIONS, not unresolved,
             f"{12 - len(unresolved)} / 12",
             "every domain question needs a resolution from an eligible role",
             unresolved),
        gate(G_POLICY, policy["approved"], policy["state"],
             policy["reason"], policy["missing_fields"]),
        gate(G_GROUND_TRUTH, control["approved_ground_truth"] > 0,
             control["approved_ground_truth"],
             "an annotation becomes ground truth only after every approval condition",
             [] if control["approved_ground_truth"] else
             ["no annotation has cleared the approval conditions"]),
        gate(G_SCHEMA, not schema_incompatible and bool(candidates),
             f"{len(candidates) - len(schema_incompatible)} / {len(candidates)}",
             f"every vector must carry the {schema['feature_count']} declared names in "
             f"order, and an EMPTY vector is not compatible",
             schema_incompatible),
        gate(G_IMMUTABLE, not mutated,
             len(records) if records else NOT_CHECKED,
             "every feature vector must match the fingerprint taken at annotation time",
             mutated,
             status=None if records else NOT_CHECKED),
        gate(G_PROVENANCE, not incomplete_provenance,
             len(records) if records else NOT_CHECKED,
             "every annotation must name its reviewer, role, basis, rationale and "
             "versions",
             incomplete_provenance,
             status=None if records else NOT_CHECKED),
        gate(G_SPLIT, split["isolated"], split["groups"],
             f"no group may appear in two partitions; split unit is "
             f"{split['split_unit']}",
             [name for name, count in split["overlaps"].items() if count]),
        gate(G_EVALUATION, evaluation["approved"], evaluation["load_state"],
             evaluation["reason"], evaluation["missing_thresholds"]),
    ]

    # BLOCKED and NOT_CHECKED are both failures to pass, and they are NOT the same
    # failure. Listing them together under one name would lose which gate needs an
    # approval and which simply has nothing to look at yet.
    failing = [row for row in results if row["status"] != PASS]
    return {
        "service_version": SERVICE_VERSION,
        "all_gates_pass": not failing,
        "gates": results,
        "mandatory_gates": list(MANDATORY_GATES),
        "gate_statuses": list(GATE_STATUSES),
        "first_failing_gate": failing[0]["gate"] if failing else None,
        "failing_gates": [row["gate"] for row in failing],
        "blocked_gates": [row["gate"] for row in results if row["status"] == BLOCKED],
        "not_checked_gates": [row["gate"] for row in results
                              if row["status"] == NOT_CHECKED],
        "passed_gates": [row["gate"] for row in results if row["status"] == PASS],
        "training_candidates": eligibility["training_eligible"],
        "dataset_ready": not failing and eligibility["training_eligible"] > 0,
        "not_checked_is_not_blocked":
            "NOT_CHECKED means the gate was never reached — there are no annotations to "
            "check a fingerprint against. BLOCKED means an approval it needs does not "
            "exist. Neither is a zero.",
    }


def attempt_freeze(analyses: Optional[Dict[str, Sequence[dict]]] = None,
                   corpus: Optional[dict] = None,
                   governance: Optional[Dict[str, Any]] = None,
                   approvals: Optional[Sequence[dict]] = None,
                   created_at: Optional[str] = None) -> Dict[str, Any]:
    """
    Attempt the final freeze, and refuse when any mandatory gate is shut.

    A blocked attempt reports the refusal and **leaves the stored freeze digest exactly
    as it was**. Re-freezing on a failed attempt would move a digest nothing had earned,
    and a later reader could not tell an attempted freeze from a successful one.
    """
    gate = freeze_gate(analyses, corpus, governance, approvals)
    stored = (TS.published().get("freeze") or {})
    now = created_at or datetime.datetime.now(datetime.timezone.utc).isoformat()

    if not gate["all_gates_pass"]:
        return {
            "service_version": SERVICE_VERSION,
            "final_dataset_status": FINAL_DATASET_BLOCKED,
            "attempted_at": now,
            "gate": gate,
            "first_failing_gate": gate["first_failing_gate"],
            "blockers": gate["blocked_gates"],
            "not_checked": gate["not_checked_gates"],
            "failing_gates": gate["failing_gates"],
            "rows": [],
            "row_count": 0,
            "training_executed": False,
            "fit_calls": MT.fit_calls(),
            "model_trained": False,
            "existing_freeze_digest": stored.get("reproducibility_digest"),
            "freeze_digest_unchanged": True,
            "why_the_digest_is_untouched":
                "the previous freeze describes what was last legitimately frozen. A "
                "failed attempt is not a new freeze, and rewriting the digest would "
                "erase the distinction.",
        }
    raise NotImplementedError(                               # pragma: no cover
        "reachable only once every mandatory gate passes; the dataset rows are then "
        "built by stroke_training_set_service.training_matrix")


def counts(analyses: Optional[Dict[str, Sequence[dict]]] = None) -> Dict[str, Any]:
    """Every figure the Phase 12 report quotes, each read from its owning service."""
    from streamlit_app.services import governance_store as GS

    analyses = _analyses() if analyses is None else analyses
    store = GS.store_status()
    approval = DRV.get_definition_approval_status()
    control = PA.quality_control(analyses)
    evaluation = MT.evaluation_policy()
    freeze = (TS.published().get("freeze") or {})
    gate = freeze_gate(analyses)
    return {
        "service_version": SERVICE_VERSION,
        "reviewers_registered": store["reviewers"],
        "authorized_reviewers": store["eligible_reviewers"],
        "definitions_approved": len([row for row in DRV.definition_states()
                                     if row["approval_status"] == DRV.APPROVED]),
        "definitions_total": len(DRV.definition_states()),
        "domain_questions_resolved": len(approval["questions"]["resolved"]),
        "domain_questions_total": approval["questions"]["questions"],
        "inter_rater_policy": PA.inter_rater_policy()["state"],
        "annotations": control["annotated"],
        "approved_ground_truth": control["approved_ground_truth"],
        "training_candidates": gate["training_candidates"],
        "dataset_ready": gate["dataset_ready"],
        "evaluation_policy": evaluation["load_state"],
        "freeze_digest": freeze.get("reproducibility_digest"),
        "first_failing_gate": gate["first_failing_gate"],
        "blocked_gates": gate["blocked_gates"],
        "passed_gates": gate["passed_gates"],
        "fit_calls": MT.fit_calls(),
    }
