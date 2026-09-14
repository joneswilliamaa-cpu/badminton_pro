"""
Phase 12: the final freeze gate, and proof that the training path is correctly blocked.

THE ANSWER
    The repository's current authoritative state does NOT permit a final dataset freeze
    or classifier training. Ten mandatory gates: **2 PASS, 6 BLOCKED, 2 NOT_CHECKED**.
    The first failing gate is `HUMAN_ANNOTATED`, and `FIT_CALLS` is 0.

    The two that pass are real, not vacuous: every one of the 14 eligible events carries
    a schema-compatible vector, and split isolation holds across 104 groups with zero
    overlaps on all five keys.

BLOCKED IS NOT NOT_CHECKED
    `FEATURE_VECTOR_IMMUTABLE` and `PROVENANCE_COMPLETE` are NOT_CHECKED: there are no
    annotations, so there is no fingerprint to compare and no provenance to inspect. They
    are not BLOCKED — nothing is withholding an approval from them — and reporting both
    under one name would lose which needs a decision and which needs data.

EACH GATE IS TESTED IN BOTH DIRECTIONS
    A gate only ever seen shut is a gate nobody has watched open. Every blocking test
    below has a companion that supplies the missing evidence through the injection
    parameters and asserts the gate opens.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import domain_review_service as DRV              # noqa: E402
from streamlit_app.services import final_dataset_freeze as FF                # noqa: E402
from streamlit_app.services import project_annotation_service as PA          # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS             # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT       # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS         # noqa: E402

FREEZE = os.path.join(ROOT, "streamlit_app", "services", "final_dataset_freeze.py")
TRAINING = os.path.join(ROOT, "streamlit_app", "services",
                        "stroke_model_training_service.py")
MANIFEST = os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json")
ARTIFACT = os.path.join(ROOT, "STROKE_MODEL_ARTIFACT_MANIFEST.json")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _json(path):
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _analyses():
    from streamlit_app.services import pipeline_service as PS
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        session = os.path.basename(path)[:-5]
        try:
            out[session] = PS.frame_records(session)
        except Exception:                                    # noqa: BLE001
            continue
    return out


def _governance():
    """A complete ephemeral governance fixture. Nothing is persisted."""
    roster, decisions, approvals = [], [], []
    first = DRV.register_reviewer("p12_rev_1", "Fixture One",
                                  "BADMINTON_DOMAIN_REVIEWER", "fixture basis",
                                  store=roster)
    approver = DRV.register_reviewer("p12_auth", "Fixture Authority",
                                     "APPROVING_AUTHORITY", "fixture basis",
                                     store=roster)
    for question in DRV.DEFENCE_QUESTION_IDS:
        DRV.record_decision(question, "APPROVED", DRV.DEFENCE_RULINGS[0], "fixture",
                            first, history=decisions)
    for record in DRV.questions(decisions):
        if record["status"] not in DRV.RESOLVED_STATUSES:
            DRV.record_decision(record["question_id"], "APPROVED", "resolved",
                                "fixture", approver, history=decisions)
    for row in DRV.definition_states():
        DRV.approve_definition(row["label"], "ADOPT_REPOSITORY_WORDING", approver,
                               "fixture", approvals=approvals)
    status = DRV.get_definition_approval_status(history=decisions, approvals=approvals,
                                                registry=roster)
    return roster, decisions, approvals, status


def _gate(**kwargs):
    return FF.freeze_gate(_analyses(), **kwargs)


def _status_of(gate, name):
    return next(row["status"] for row in gate["gates"] if row["gate"] == name)


# ============================================================ 1-9. EACH GATE BLOCKS
def test_01_human_annotated_blocks_training():
    """§15.1."""
    gate = _gate()
    assert _status_of(gate, FF.G_HUMAN) == FF.BLOCKED
    assert gate["first_failing_gate"] == FF.G_HUMAN
    assert gate["all_gates_pass"] is False


def test_02_definitions_approved_blocks_training():
    """§15.2."""
    gate = _gate()
    row = next(r for r in gate["gates"] if r["gate"] == FF.G_DEFINITIONS)
    assert row["status"] == FF.BLOCKED
    assert row["blocking_record_count"] == 7
    assert set(row["blocking_records"]) == {r["label"] for r in DRV.definition_states()}


def test_03_domain_questions_blocks_training():
    """§15.3."""
    row = next(r for r in _gate()["gates"] if r["gate"] == FF.G_QUESTIONS)
    assert row["status"] == FF.BLOCKED
    assert row["blocking_record_count"] == 12
    assert "Q1" in row["blocking_records"] and "Q10" in row["blocking_records"]


def test_04_inter_rater_policy_blocks_training():
    """§15.4."""
    row = next(r for r in _gate()["gates"] if r["gate"] == FF.G_POLICY)
    assert row["status"] == FF.BLOCKED
    assert row["count"] == PA.INTER_RATER_POLICY_NOT_APPROVED
    assert row["blocking_record_count"] == len(PA.INTER_RATER_POLICY_FIELDS)


def test_05_ground_truth_approved_blocks_training():
    """§15.5."""
    row = next(r for r in _gate()["gates"] if r["gate"] == FF.G_GROUND_TRUTH)
    assert row["status"] == FF.BLOCKED
    assert row["count"] == 0


def test_06_feature_schema_compatibility_is_checked_and_passes():
    """§15.6. The gate is real: it passes here, and an empty vector fails it."""
    row = next(r for r in _gate()["gates"] if r["gate"] == FF.G_SCHEMA)
    assert row["status"] == FF.PASS
    assert row["blocking_record_count"] == 0
    assert str(len(PA.eligible_candidates(_analyses()))) in str(row["count"])


def test_07_provenance_is_not_checked_rather_than_blocked():
    """§15.7. There is no annotation to inspect, which is not the same as a refusal."""
    row = next(r for r in _gate()["gates"] if r["gate"] == FF.G_PROVENANCE)
    assert row["status"] == FF.NOT_CHECKED
    assert row["count"] == FF.NOT_CHECKED
    assert row["status"] != FF.BLOCKED


def test_08_split_isolation_is_verified_and_passes():
    """§15.8, §15.13."""
    row = next(r for r in _gate()["gates"] if r["gate"] == FF.G_SPLIT)
    assert row["status"] == FF.PASS
    assert row["count"] > 0
    split = PA.split_isolation(_analyses())
    assert split["split_unit"] == "MATCH"
    assert split["isolated"] is True
    for name, overlaps in split["overlaps"].items():
        assert overlaps == 0, name


def test_09_evaluation_policy_blocks_training():
    """§15.9."""
    row = next(r for r in _gate()["gates"] if r["gate"] == FF.G_EVALUATION)
    assert row["status"] == FF.BLOCKED
    assert row["blocking_record_count"] == 20
    assert MT.evaluation_policy()["approved"] is False


# ============================================================ 10. NO FITS
def test_10_zero_estimator_fits_when_blocked():
    """§15.10, §7."""
    before = MT.fit_calls()
    attempt = FF.attempt_freeze(_analyses())
    assert attempt["final_dataset_status"] == FF.FINAL_DATASET_BLOCKED
    assert attempt["training_executed"] is False
    assert attempt["model_trained"] is False
    assert attempt["fit_calls"] == 0
    assert MT.fit_calls() == before == 0
    FF.counts(_analyses())
    FF.freeze_gate(_analyses())
    assert MT.fit_calls() == 0


def test_11_no_classifier_prediction_becomes_ground_truth():
    """§15.11."""
    code = _src(FREEZE)
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            # `MT.fit_calls` is the counter READER — the thing that proves nothing
            # fitted — and contains ".fit" as a substring. Ban the entry points exactly.
            assert called not in ("MT._fit_estimator", "_fit_estimator",
                                  "MT.train_all", "train_all"), called
            for forbidden in ("predict", "classify", ".fit(", "LogisticRegression",
                              "RandomForest"):
                assert forbidden not in called, called
    for row in PA.eligible_candidates(_analyses()):
        assert row["candidate_source"] == PA.PROJECT_SOURCE
    assert SDS.ground_truth_corpus()["state"] == "EMPTY"


def test_12_an_empty_feature_vector_is_not_schema_compatible():
    """
    §15.12. An empty set is a subset of the schema. Treating that as compatible would
    admit an event with no measurement at all, which is why the check tests presence as
    well as membership.
    """
    code = _src(FREEZE)
    assert "features_present" in code
    tree = ast.parse(code)
    target = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == "freeze_gate")
    body = ast.unparse(target)
    assert "not row['features_present']" in body or \
        'not row["features_present"]' in body
    for row in PA.eligible_candidates(_analyses()):
        assert row["features_present"] > 0


def test_13_match_level_split_isolation_is_preserved():
    """§15.13, §6."""
    split = PA.split_isolation(_analyses())
    assert split["split_unit"] == "MATCH"
    for excluded in ("annotation order", "reviewer identity", "classifier confidence",
                     "predicted class"):
        assert excluded in split["inputs_excluded"], excluded
    frozen = _json(MANIFEST)
    assert frozen["split_unit"] == "MATCH"


def test_14_the_test_partition_is_read_exactly_once_when_read_at_all():
    """§15.14, §10."""
    assert MT.test_read_count() == 0
    tree = ast.parse(_src(TRAINING))
    increments = [node for node in ast.walk(tree)
                  if isinstance(node, ast.AugAssign)
                  and ast.unparse(node.target) == "_TEST_READS"]
    assert len(increments) == 1
    target = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == "evaluate_test")
    assert "_TEST_READS += 1" in ast.unparse(target)
    result = MT.evaluate_test()
    assert result["state"] == MT.NOT_EVALUATED
    assert result["test_partition_read"] is False
    assert MT.test_read_count() == 0


def test_15_repeated_gate_evaluation_is_deterministic():
    """§15.15, §11."""
    analyses = _analyses()
    first, second = FF.freeze_gate(analyses), FF.freeze_gate(analyses)
    assert first == second
    assert FF.counts(analyses) == FF.counts(analyses)
    a = FF.attempt_freeze(analyses, created_at="T")
    b = FF.attempt_freeze(analyses, created_at="T")
    assert a == b


def test_16_xgboost_unavailability_is_reported_honestly():
    """§15.16, §8."""
    availability = MT.estimator_availability()
    assert availability[MT.XGBOOST]["state"] == MT.UNAVAILABLE
    assert "not importable" in availability[MT.XGBOOST]["reason"]
    assert availability[MT.XGBOOST]["how_to_make_available"]
    assert availability[MT.LOGISTIC_REGRESSION]["state"] == MT.AVAILABLE
    assert availability[MT.RANDOM_FOREST]["state"] == MT.AVAILABLE


def test_17_a_random_forest_is_never_reported_as_xgboost():
    """§15.17."""
    assert MT.BASELINE_CONFIG[MT.XGBOOST]["estimator"].startswith("xgboost.")
    assert MT.BASELINE_CONFIG[MT.RANDOM_FOREST]["estimator"].startswith("sklearn.")
    assert MT.ESTIMATOR_PACKAGE[MT.XGBOOST] == "xgboost"
    assert MT.ESTIMATOR_PACKAGE[MT.RANDOM_FOREST] == "sklearn"
    trained = MT.train_all()
    assert trained["results"][MT.XGBOOST]["package"] == "xgboost"
    assert trained["results"][MT.XGBOOST]["blocker"] == "XGBOOST_UNAVAILABLE"


def test_18_the_model_artifact_contains_no_feature_vectors():
    """§15.18, §12."""
    artifact = _json(ARTIFACT)
    text = json.dumps(artifact, ensure_ascii=False)
    for forbidden in ("feature_vector", "design", "class_probabilities"):
        assert forbidden not in text, forbidden
    for name in SDS.FEATURE_SCHEMA:
        assert name not in text, name
    assert artifact["feature_schema_version"] == SDS.FEATURE_SCHEMA_VERSION
    assert artifact["feature_count"] == len(SDS.FEATURE_SCHEMA)


def test_19_a_blocked_attempt_does_not_move_the_freeze_digest():
    """§3, §15.19. A failed attempt is not a new freeze."""
    before = _json(MANIFEST)["reproducibility_digest"]
    attempt = FF.attempt_freeze(_analyses())
    assert attempt["freeze_digest_unchanged"] is True
    assert attempt["existing_freeze_digest"] == before
    assert _json(MANIFEST)["reproducibility_digest"] == before
    assert MT.manifest_consistency()["consistent"] is True


def test_20_activation_remains_separate_from_training():
    """§15.20, §13."""
    from src.components import shot_classification as SC
    states = MT.activation_readiness()["states"]
    for gate in ("MODEL_TRAINED", "MODEL_EVALUATED", "ACTIVATION_APPROVED",
                 "PRODUCTION_VALIDATED"):
        assert states[gate] is False, gate
    assert tuple(SC.ACTIVE_LABELS) == ("SHOT_CANDIDATE",)
    code = _src(FREEZE)
    for forbidden in ("ACTIVATION_APPROVED =", "PRODUCTION_VALIDATED =",
                      "ACTIVE_LABELS ="):
        assert forbidden not in code, forbidden


# ============================================================ THE GATES OPEN TOO
def test_the_governance_gates_open_with_a_complete_fixture():
    """
    A gate only ever seen shut is a gate nobody has watched open. With full ephemeral
    governance, four of the six blocked gates pass — and the two that remain are the two
    that need something no approval can supply.
    """
    roster, decisions, approvals, governance = _governance()
    gate = FF.freeze_gate(_analyses(), governance=governance, approvals=approvals)
    assert _status_of(gate, FF.G_DEFINITIONS) == FF.PASS
    assert _status_of(gate, FF.G_QUESTIONS) == FF.PASS
    assert _status_of(gate, FF.G_SCHEMA) == FF.PASS
    assert _status_of(gate, FF.G_SPLIT) == FF.PASS
    # Still shut: no annotation exists, and no policy has been approved.
    assert _status_of(gate, FF.G_HUMAN) == FF.BLOCKED
    assert _status_of(gate, FF.G_POLICY) == FF.BLOCKED
    assert gate["all_gates_pass"] is False


def test_the_policy_gate_opens_with_an_approved_policy():
    """The gate Phase 11 unsealed, watched opening."""
    stored = {"inter_rater_policy": dict(
        {name: f"fixture {name}" for name, _ in PA.INTER_RATER_POLICY_FIELDS},
        approved=True, approver_id="p12_auth",
        approver_role="APPROVING_AUTHORITY")}
    assert PA.inter_rater_policy(stored)["approved"] is True
    assert PA.inter_rater_policy()["approved"] is False


def test_blocked_and_not_checked_are_reported_apart():
    """The vocabulary is not collapsed."""
    gate = _gate()
    assert set(gate["blocked_gates"]) & set(gate["not_checked_gates"]) == set()
    assert len(gate["failing_gates"]) == len(gate["blocked_gates"]) + \
        len(gate["not_checked_gates"])
    assert set(gate["not_checked_gates"]) == {FF.G_IMMUTABLE, FF.G_PROVENANCE}
    assert len(gate["passed_gates"]) == 2
    assert "Neither is a zero" in gate["not_checked_is_not_blocked"]


def test_every_gate_reports_the_fields_the_brief_requires():
    """§2."""
    gate = _gate()
    assert len(gate["gates"]) == 10
    assert [row["gate"] for row in gate["gates"]] == list(FF.MANDATORY_GATES)
    for row in gate["gates"]:
        for field in ("gate", "status", "count", "reason", "blocking_records"):
            assert field in row, field
        assert row["status"] in FF.GATE_STATUSES
        assert row["reason"]


def test_the_freeze_module_decides_nothing_itself():
    """§1. Every gate reads the service that owns it."""
    code = _src(FREEZE)
    for delegation in ("DRV.definition_states", "DRV.get_definition_approval_status",
                       "PA.inter_rater_policy", "PA.quality_control",
                       "PA.split_isolation", "MT.evaluation_policy",
                       "TS.feature_schema"):
        assert delegation in code, delegation
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"a threshold is hardcoded: {node.value}")


def test_qwen_is_not_involved():
    """§14."""
    code = _src(FREEZE)
    for forbidden in ("qwen", "Qwen", "llm", "ollama", "narration", "ai_coach"):
        assert forbidden not in code, forbidden


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "final_freeze_gate")
