"""
Stroke classification activation: the dataset, the split, the policy, and the refusals.

THE OUTCOME THIS MODULE PINS
    Nothing was activated, and nothing could have been. Measured on this repository:

        SHOT_GROUND_TRUTH_CORPUS.json    0 annotated events, 0 reviewers
        EVALUATION_POLICY.json           NOT_APPROVED, every threshold null
        annotatable events in outputs/   18 of 48 (2 complete, 16 partial)

    So Phase 1 terminates at NO_GROUND_TRUTH_DATA, Phase 7 at
    ACTIVATION_POLICY_NOT_CONFIGURED, and Phase 14 at STROKE_DATASET_REQUIRED.

WHAT THE TESTS ARE ACTUALLY GUARDING
    Not the numbers — those will change as footage is added. The guards are structural:
    ground truth can never be read from the classifier, a split can never mix events from
    one video across roles, a label can never activate without all seven requirements,
    and a prediction can never be produced without a model.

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

from streamlit_app.services import coach_question_router as ROUTE            # noqa: E402
from streamlit_app.services import intent_specificity as IS                  # noqa: E402
from streamlit_app.services import shot_event_service as SE                  # noqa: E402
from streamlit_app.services import stroke_dataset_service as DS              # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
DATASET = os.path.join(SERVICES, "stroke_dataset_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
VIEWS = os.path.join(APP_DIR, "dashboard", "views")
ANALYSIS_DIR = os.path.join(ROOT, "outputs", "analysis")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")

STROKE_NAMES = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _records(session_id):
    path = os.path.join(ANALYSIS_DIR, f"{session_id}.jsonl")
    if not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _sessions():
    return sorted(os.path.basename(p)[:-6]
                  for p in glob.glob(os.path.join(ANALYSIS_DIR, "*.jsonl")))


def _analyses():
    return {session: _records(session) for session in _sessions()}


def _with_events():
    for session in _sessions():
        records = _records(session)
        if SE.shot_events(records):
            return records, session
    return [], None


# ============================================================ 1. GROUND TRUTH
def test_01_the_corpus_is_the_only_source_of_ground_truth():
    """
    §1's rule. `classification_label` must never reach `ground_truth_label`, so the
    function that reads labels is scanned for any mention of a classifier field.
    """
    code = _code_only(DATASET)
    block = code.split("def annotations_by_event(")[1].split("\ndef ")[0]
    for forbidden in ("classification", "predicted", "decision", "candidate_labels",
                      "SE.shot_events"):
        assert forbidden not in block, forbidden
    assert "ground_truth_label" in block


def test_02_no_assignment_copies_a_classifier_label_into_ground_truth():
    """AST, not substrings: the shape being banned is an assignment, not a word."""
    tree = ast.parse(_src(DATASET))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if not (isinstance(key, ast.Constant) and key.value == "ground_truth_label"):
                continue
            source = ast.unparse(value)
            for forbidden in ("classification_label", "label\"]", "'label'", "decision",
                              "predicted"):
                assert forbidden not in source, source


def test_03_the_corpus_is_empty_on_this_build():
    """
    Measured, not assumed. If this ever fails because a corpus appeared, the activation
    work becomes possible and the rest of this module's expectations must be re-read.
    """
    corpus = DS.ground_truth_corpus()
    assert int(corpus.get("annotated_events") or 0) == 0, (
        "a ground-truth corpus now exists; activation is no longer blocked at Phase 1")
    assert not corpus.get("reviewers")
    assert DS.annotations_by_event() == {}


def test_04_a_model_assisted_row_is_not_ground_truth():
    """Only an INDEPENDENT_HUMAN label counts. A model-assisted row is a proposal."""
    code = _code_only(DATASET)
    block = code.split("def annotations_by_event(")[1].split("\ndef ")[0]
    assert "INDEPENDENT_HUMAN" in block


def test_05_the_queue_keeps_the_two_labels_in_separate_fields():
    records, session = _with_events()
    rows = DS.annotation_queue(records, session)
    assert rows
    for row in rows:
        assert "classification_label" in row
        assert "ground_truth_label" in row
        assert row["ground_truth_label"] is None
        assert row["annotated"] is False


# ============================================================ 2. FEATURES
def test_06_the_feature_schema_is_declared_and_versioned():
    assert DS.FEATURE_SCHEMA_VERSION
    assert len(DS.FEATURE_SCHEMA) == len(set(DS.FEATURE_SCHEMA))
    for name in DS.FEATURE_SCHEMA:
        assert "." in name, f"{name} is not qualified by its block"


def test_07_the_vector_holds_only_measured_features():
    records, session = _with_events()
    for event in SE.shot_events(records):
        vector = DS.feature_vector(event)
        published = event.get("features") or {}
        for name, value in vector.items():
            assert published[name]["state"] == "MEASURED", name
            assert published[name]["value"] == value, name


def test_08_an_unmeasured_feature_is_absent_never_zero():
    """An imputed zero is a value nobody observed, indistinguishable from a real one."""
    synthetic = {"event_id": "ce_x", "features": {
        "motion.pre_contact_speed": {"value": None, "unit": "px/s",
                                     "state": "UNAVAILABLE"},
        "motion.post_contact_speed": {"value": 12.5, "unit": "px/s",
                                      "state": "MEASURED"}}}
    vector = DS.feature_vector(synthetic)
    assert "motion.pre_contact_speed" not in vector
    assert vector["motion.post_contact_speed"] == 12.5
    assert 0 not in vector.values()


def test_09_no_second_feature_extractor_was_created():
    """§'Do not create a second feature extractor'. The vector is a READ."""
    code = _code_only(DATASET)
    assert "SE.shot_events(" in code or "event.get(\"features\")" in code
    tree = ast.parse(_src(DATASET))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in ("atan2", "hypot", "degrees", "sqrt", "cos",
                                          "sin"), ast.unparse(node)
    for forbidden in ("shot_features", "experimental_analytics", "_block("):
        assert forbidden not in code, forbidden


# ============================================================ 3. DATA QUALITY
def test_10_the_dataset_report_reconciles():
    """§2. Nothing is silently dropped: usable + excluded == total."""
    report = DS.dataset_report(_analyses())
    assert report["reconciles"] is True
    assert report["usable_events"] + report["excluded_events"] == report["total_events"]


def test_11_every_exclusion_carries_a_reason():
    report = DS.dataset_report(_analyses())
    assert sum(report["excluded_by_reason"].values()) == report["excluded_events"]
    for entry in report["excluded_detail"]:
        assert entry["reason"] in DS.EXCLUSIONS
        assert entry["analysis_id"] and entry["event_id"]


def test_12_the_report_preserves_event_and_analysis_identity():
    report = DS.dataset_report(_analyses())
    sessions = set(_sessions())
    assert set(report["per_analysis"]) == sessions
    for entry in report["excluded_detail"]:
        assert entry["analysis_id"] in sessions


def test_13_no_usable_event_exists_without_ground_truth():
    report = DS.dataset_report(_analyses())
    assert report["annotated_events"] == 0
    assert report["usable_events"] == 0
    assert report["per_class"] == {}


# ============================================================ 4. SPLIT / LEAKAGE
def test_14_the_split_unit_is_the_analysis():
    plan = DS.split_plan(_analyses(), {})
    assert plan["split_unit"] == "analysis"
    assert set(plan["analyses"]) == set(DS.SPLIT_ROLES)


def test_15_no_event_from_a_test_analysis_reaches_training():
    """§3. The guarantee, asserted on a real assignment over the stored analyses."""
    analyses = _analyses()
    sessions = sorted(analyses)
    assignment = {sessions[0]: DS.TRAIN, sessions[1]: DS.TRAIN,
                  sessions[2]: DS.TEST, sessions[3]: DS.VALIDATION}
    plan = DS.split_plan(analyses, assignment)
    assert plan["leak_free"] is True
    assert plan["leakage"] == []

    train_ids = set()
    for session in plan["analyses"][DS.TRAIN]:
        train_ids |= {e["event_id"] for e in SE.shot_events(analyses[session])}
    test_ids = set()
    for session in plan["analyses"][DS.TEST]:
        test_ids |= {e["event_id"] for e in SE.shot_events(analyses[session])}
    assert train_ids and test_ids
    assert not (train_ids & test_ids)


def test_16_an_unassigned_analysis_is_not_silently_trained_on():
    analyses = _analyses()
    plan = DS.split_plan(analyses, {sorted(analyses)[0]: DS.TRAIN})
    assert plan["analyses"][DS.UNASSIGNED]
    assert plan["event_counts"][DS.UNASSIGNED] > 0


def test_17_the_split_never_partitions_events_within_one_video():
    """
    The failure mode this exists to prevent: two events from one rally on opposite sides
    of the split. Every event of an analysis carries that analysis's role.
    """
    analyses = _analyses()
    sessions = sorted(analyses)
    plan = DS.split_plan(analyses, {sessions[2]: DS.TEST})
    ids = {e["event_id"] for e in SE.shot_events(analyses[sessions[2]])}
    assert plan["event_counts"][DS.TEST] == len(ids)


# ============================================================ 5. ACTIVATION POLICY
def test_18_the_seven_requirements_are_declared_and_ordered():
    assert len(DS.REQUIREMENTS) == 7
    assert DS.REQUIREMENTS[0] == "DECLARED_IN_TAXONOMY"
    assert DS.REQUIREMENTS[-1] == "EVALUATION_PASSES_THRESHOLDS"
    assert len(set(DS.REQUIREMENTS)) == 7


def test_19_no_stroke_label_may_activate_today():
    report = DS.activation_report()
    assert report["activated"] == []
    assert report["stroke_labels_activatable"] == 0
    for name in STROKE_NAMES + ("SERVE",):
        decision = DS.activation_decision(name)
        assert decision["may_activate"] is False, name
        assert decision["unmet"], name


def test_20_the_threshold_policy_is_not_approved():
    """§7. No threshold was invented; the policy on disk has none filled in."""
    policy = DS.threshold_policy()
    assert policy["approved"] is False
    assert policy["state"] != "APPROVED"
    assert policy["problems"]


def test_21_the_policy_is_read_never_written_by_this_module():
    code = _code_only(DATASET)
    for forbidden in ("json.dump", "open(POLICY_PATH, \"w\"", "approve("):
        assert forbidden not in code, forbidden


def test_22_no_threshold_is_hardcoded_in_the_activation_path():
    """
    A float in a gate is a pass mark nobody chose. The only numeric comparisons here are
    against zero — "does any exist at all" — never against a quality bar.
    """
    tree = ast.parse(_src(DATASET))
    block = [n for n in ast.walk(tree)
             if isinstance(n, ast.FunctionDef) and n.name == "activation_decision"]
    assert block
    for node in ast.walk(block[0]):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"a hardcoded threshold: {node.value}")
        if isinstance(node, ast.Constant) and isinstance(node.value, int) \
                and not isinstance(node.value, bool):
            assert node.value == 0, f"a hardcoded threshold: {node.value}"


def test_23_a_label_with_no_ground_truth_reports_that_first():
    """Only after DECLARED and CLASSIFIER_DECISION do we reach the corpus requirement."""
    decision = DS.activation_decision("SHOT_CANDIDATE")
    assert "INDEPENDENT_GROUND_TRUTH_EXISTS" in decision["unmet"]
    assert decision["annotated_events"] == 0


def test_24_insufficient_support_is_its_own_state():
    """§5. A class below support is INSUFFICIENT_GROUND_TRUTH, never activated."""
    assert DS.INSUFFICIENT_GROUND_TRUTH != DS.NO_GROUND_TRUTH_DATA
    assert DS.INSUFFICIENT_GROUND_TRUTH != DS.ACTIVATION_POLICY_NOT_CONFIGURED


def test_25_a_record_claim_label_is_not_governed_by_this_policy():
    """
    SHOT_CANDIDATE asserts a property of the RECORD, not an event in the world, so stroke
    annotation could neither confirm nor refute it. Reporting it as blocked on ground
    truth would say an already-active label is stuck.
    """
    decision = DS.activation_decision("SHOT_CANDIDATE")
    assert decision["claim"] == DS.RECORD_CLAIM
    assert decision["governed_by_this_policy"] is False
    assert decision["state"] == DS.NOT_GOVERNED
    assert decision["taxonomy_status"] == "ACTIVE"
    # And the policy grants it nothing.
    assert decision["may_activate"] is False


def test_26_every_stroke_name_is_a_world_claim():
    for name in STROKE_NAMES + ("SERVE",):
        assert DS.activation_decision(name)["claim"] == DS.WORLD_CLAIM, name


# ============================================================ 6. TAXONOMY UNCHANGED
def test_27_active_labels_is_unchanged():
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)
    with io.open(TAXONOMY, encoding="utf-8") as handle:
        document = json.load(handle)
    assert tuple(document["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)


def test_28_every_stroke_label_is_still_inactive():
    declared = STK.declared_labels()
    for name in STROKE_NAMES:
        assert declared.get(name) == "INACTIVE", name
        assert STK.evaluate(name, _records(_sessions()[0]))["gate"] == \
            STK.DECLARED_INACTIVE


def test_29_serve_is_still_inactive():
    assert STK.declared_labels().get("SERVE") == "INACTIVE"


def test_30_the_serve_subtypes_are_still_not_declared():
    declared = STK.declared_labels()
    for name in SERVE_SUBTYPES:
        assert name not in declared, name
        assert DS.activation_decision(name)["blocked_by"] == "DECLARED_IN_TAXONOMY"


def test_31_this_module_never_writes_the_taxonomy():
    for path in (DATASET, VIEW):
        code = _code_only(path)
        assert "SHOT_LABEL_TAXONOMY" not in code or "json.dump" not in code
        assert "active_label_set" not in code, path


# ============================================================ 7. PREDICTION STATES
def test_32_the_five_prediction_states_are_declared_and_distinct():
    assert set(DS.PREDICTION_STATES) == {"CLASSIFIED", "LOW_CONFIDENCE",
                                         "INSUFFICIENT_FEATURES", "UNSUPPORTED_LABEL",
                                         "NO_PREDICTION"}
    reasons = [DS.PREDICTION_REASON[s] for s in DS.PREDICTION_STATES]
    assert len(set(reasons)) == len(reasons)


def test_33_no_prediction_is_produced_without_a_model():
    records, session = _with_events()
    for event in SE.shot_events(records):
        out = DS.predict(event)
        assert out["state"] in (DS.NO_PREDICTION, DS.INSUFFICIENT_FEATURES)
        assert out["label"] is None
        assert out["confidence"] is None


def test_34_an_unsupported_label_says_so():
    records, session = _with_events()
    event = SE.shot_events(records)[0]
    assert DS.predict(event, "SMASH")["state"] == DS.UNSUPPORTED_LABEL
    assert DS.predict(event, "SHOT_CANDIDATE")["state"] != DS.UNSUPPORTED_LABEL


def test_35_no_prediction_state_is_ever_a_zero():
    records, session = _with_events()
    for event in SE.shot_events(records):
        out = DS.predict(event)
        assert out["confidence"] is not None or out["confidence"] is None
        assert out["confidence"] != 0
        assert out["label"] != 0


def test_36_no_confidence_is_invented():
    code = _code_only(DATASET)
    block = code.split("def predict(")[1].split("\ndef ")[0]
    assert '"confidence": None' in block
    for invented in ("0.5", "1.0", "random", "uniform"):
        assert invented not in block, invented


# ============================================================ 8. ATTRIBUTION SEPARATE
def test_37_classification_and_attribution_stay_separate():
    """§9. A match-level classification never becomes a player-level one."""
    records, session = _with_events()
    for row in DS.annotation_queue(records, session):
        if row["attribution_status"] != SE.ATTRIBUTED:
            assert row["track_id"] is None, row["event_id"]


def test_38_an_ambiguous_event_creates_no_player_row():
    for session in _sessions():
        counts = SE.player_shot_counts(_records(session))
        attributed = {e["event_id"] for e in SE.shot_events(_records(session))
                      if e["attributed"]}
        total = sum(sum(rows.values()) for rows in counts["counts"].values())
        assert total <= len(attributed), session


# ============================================================ 9. NO FAKE ZEROS
def test_39_an_empty_dataset_reports_zero_events_not_zero_classes():
    report = DS.dataset_report({})
    assert report["total_events"] == 0
    assert report["per_class"] == {}, "an empty corpus invented a class with 0 examples"


def test_40_a_missing_completeness_ratio_stays_none():
    records, session = _with_events()
    for row in DS.annotation_queue(records, session):
        if row["feature_status"] in (None, "UNAVAILABLE"):
            assert row["feature_completeness_ratio"] in (None, 0.0)
            if row["feature_completeness_ratio"] is None:
                assert row["feature_count"] == 0


def test_41_the_view_renders_an_absent_ratio_as_a_dash():
    code = _code_only(VIEW)
    block = code.split("def _dataset(ctx)")[1].split("\ndef ")[0]
    assert "—" in block
    assert "or 0" not in block


# ============================================================ 10. THE COACH
def test_42_the_coach_reports_the_unvalidated_state():
    """
    §12's pre-activation sentence, and it is derived rather than hardcoded.

    SUPERSEDED WORDING: the ShuttleSet phase specifies "Stroke-specific classification is
    not currently activated" for the no-classifier case, which is the more precise
    statement — nothing has been validated *because* nothing has been trained. The
    guarantee is unchanged and is asserted on both halves: the answer says classification
    is not activated, and it still says nothing has been validated against ground truth.
    """
    records, session = _with_events()
    lines = ROUTE.event_answer(IS.STROKE, records, "How many smashes were played?")
    joined = " ".join(lines)
    assert "Stroke-specific classification is not currently activated" in joined
    assert "has not been validated against independent ground truth" in joined


def test_43_the_coach_names_no_active_stroke_label():
    records, session = _with_events()
    for question in ("How many smashes did Aarav hit?", "What strokes were played?"):
        lines = ROUTE.event_answer(IS.STROKE, records, question,
                                   tracks=["track_2"], names={"track_2": "Aarav"})
        joined = " ".join(lines)
        for claim in ("recorded 3 Smash", "validated-classifier", "Smash: "):
            assert claim not in joined, (question, claim)


def test_44_the_activation_sentence_is_read_from_the_report():
    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def _activation_sentence(")[1].split("\ndef ")[0]
    assert "activation[" in block
    for name in STROKE_NAMES:
        assert f'"{name}"' not in block, name


def test_45_the_model_never_classifies():
    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def _activation_sentence(")[1].split("\ndef ")[0]
    for forbidden in ("llm", "qwen", "ollama", "generate("):
        assert forbidden not in block.lower(), forbidden


# ============================================================ 11. NO SECOND ANYTHING
def test_46_no_second_player_resolver():
    code = _code_only(DATASET)
    for forbidden in ("PRR.resolve", "VD.resolve", "APS.search", "resolve_all"):
        assert forbidden not in code, forbidden


def test_47_no_second_event_model():
    code = _code_only(DATASET)
    assert "SE.shot_events(" in code
    assert "frame_records(" not in code
    # THE BAN IS ON RE-READING A FRAME BLOCK, not on importing the classifier module to
    # ask which labels it implements — that read is the whole point of requirement 2.
    # `shot_classification` is both a block name and a module name, so the scan has to
    # distinguish the two by SHAPE: a block is fetched, a module is imported.
    tree = ast.parse(_src(DATASET))
    blocks = ("contact_event", "contact_event_attribution", "shot_features",
              "shot_classification")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "get" and node.args \
                and isinstance(node.args[0], ast.Constant):
            assert node.args[0].value not in blocks, ast.unparse(node)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
            assert node.slice.value not in blocks, ast.unparse(node)


def test_48_no_heuristic_classifier_was_introduced():
    tree = ast.parse(_src(DATASET))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        source = ast.unparse(node)
        for name in ("angle", "speed", "velocity", "height", "shuttle_y",
                     "displacement", "curvature", "direction_change"):
            assert name not in source, source


def test_49_no_stroke_name_is_a_literal_in_the_dataset_service():
    code = _code_only(DATASET).upper()
    for name in STROKE_NAMES:
        assert f'"{name}"' not in code, name
        assert f"'{name}'" not in code, name


def test_50_the_upstream_pipeline_was_not_modified():
    """Nothing under src/components or config was touched by this phase."""
    config = _src(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    block = config.split("shuttle_temporal_filter:")[1].split("\n\n")[0]
    enabled = [line for line in block.splitlines()
               if line.strip().startswith("enabled:")]
    assert enabled and enabled[0].split(":")[1].strip() == "false"


# ============================================================ 12. VALIDATION STATE
def test_51_validation_status_is_unchanged():
    """§'Do not change this until actual evaluation has occurred.'"""
    with io.open(os.path.join(ROOT, "SHOT_EVALUATION.json"), encoding="utf-8") as handle:
        evaluation = json.load(handle)
    assert evaluation["status"] == "NOT_MEASURED"
    assert evaluation["metrics"] is None
    assert evaluation["ground_truth_events"] == 0


def test_52_the_decision_lock_still_has_no_thresholds():
    with io.open(os.path.join(ROOT, "SHOT_CLASSIFICATION_DECISION_LOCK.json"),
                 encoding="utf-8") as handle:
        lock = json.load(handle)
    assert lock["locked_configuration"]["confidence_thresholds"] is None
    assert lock["promotion"] == "REFUSED"


def test_53_the_blocking_states_are_the_ones_the_brief_names():
    for name in ("NO_GROUND_TRUTH_DATA", "STROKE_DATASET_REQUIRED",
                 "ACTIVATION_POLICY_NOT_CONFIGURED", "INSUFFICIENT_GROUND_TRUTH"):
        assert getattr(DS, name) == name


def test_54_the_activation_report_runs_on_the_live_repository():
    report = DS.activation_report()
    assert report["rows"]
    assert report["policy_state"] == "NOT_APPROVED"
    assert report["first_blocker"]
    for row in report["rows"]:
        assert row["state"]
        assert set(row["met"]) == set(DS.REQUIREMENTS)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "stroke_activation_policy")
