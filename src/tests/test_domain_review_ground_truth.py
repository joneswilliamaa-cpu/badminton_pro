"""
Phase 9: domain review, second-reviewer independence, agreement, adjudication, approval.

THE OUTCOME
    Every gate from Phase 8 is still shut, and the ones this phase adds are shut too.
    No reviewer is registered, so no annotation exists, so agreement is NOT_MEASURABLE
    and no event is approved ground truth. `FIT_CALLS` is 0.

WHAT THIS PHASE ADDED, AND VERIFIED BY RUNNING IT
    A second independent review assignment, raw inter-rater agreement over human
    annotations only, third-party adjudication, a feature fingerprint taken at annotation
    time, thirteen ground-truth approval conditions and twelve training gates carrying
    YES / NO / NOT_APPLICABLE / NOT_CHECKED / BLOCKED.

    The whole lifecycle is exercised against an IN-MEMORY roster: two reviewers agree on
    one event and disagree on another, one of the disputants is refused as adjudicator, a
    third settles it as AMBIGUOUS, and both originals survive. `test_Z` asserts the real
    registry is still empty afterwards.

THE STATE VOCABULARY IS NOT THE LABEL VOCABULARY
    A reviewer submits LABELED / AMBIGUOUS / UNOBSERVABLE / UNKNOWN / REQUIRES_REVIEW.
    `UNCLEAR` is a member of the underlying LABEL vocabulary that
    `stroke_annotation_service` owns; no state is named UNCLEAR, and `label_for_state` is
    the single place the two meet.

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
from streamlit_app.services import project_annotation_service as PA          # noqa: E402
from streamlit_app.services import stroke_annotation_service as ANN          # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS             # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT       # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS         # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICE = os.path.join(APP_DIR, "services", "project_annotation_service.py")
STATUS = os.path.join(ROOT, "PROJECT_GROUND_TRUTH_STATUS.json")
APPROVAL = os.path.join(ROOT, "STROKE_DEFINITION_APPROVAL.json")
QUESTIONS = os.path.join(ROOT, "DOMAIN_REVIEW_QUESTIONS.json")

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


def _roster():
    """Three reviewers, in memory. Never written to the on-disk registry."""
    store = []
    DRV.register_reviewer("rev_one", "Reviewer One", "BADMINTON_DOMAIN_REVIEWER",
                          "BWF level 2 coach", store=store)
    DRV.register_reviewer("rev_two", "Reviewer Two", "BADMINTON_DOMAIN_REVIEWER",
                          "national squad player", store=store)
    DRV.register_reviewer("rev_three", "Reviewer Three", "APPROVING_AUTHORITY",
                          "head of performance", store=store)
    DRV.register_reviewer("dev_four", "Dev Four", "SOFTWARE_DEVELOPER",
                          "implemented the pipeline", store=store)
    return store


def _lifecycle():
    """
    Two reviewers, one agreement and one disagreement, settled by a third.

    Returned as (analyses, roster, history) so each test can assert one property of a
    run that actually happened rather than of a fixture that describes one.
    """
    analyses, roster = _analyses(), _roster()
    candidates = PA.eligible_candidates(analyses)
    first, second = candidates[0], candidates[1]
    history = []
    for candidate, label, reviewer, why in (
            (first, "SMASH", "rev_one", "steep downward from above"),
            (first, "SMASH", "rev_two", "same read"),
            (second, "CLEAR", "rev_one", "flat to rear court"),
            (second, "DROP", "rev_two", "lands short of the service line")):
        PA.record_annotation(candidate, label, reviewer, why, history=history,
                             roster=roster, analyses=analyses)
    return analyses, roster, history, first, second


# ============================================================ A. UNREGISTERED REVIEWER
def test_A_an_unregistered_reviewer_cannot_annotate():
    """§23.A."""
    try:
        PA.record_annotation(PA.eligible_candidates(_analyses())[0], "SMASH",
                             "stranger", "why not", history=[], roster=_roster())
    except PA.AnnotationRefused as error:
        assert "not registered" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("an unregistered reviewer must be refused")


def test_B_a_software_developer_cannot_annotate():
    """§23.B."""
    try:
        PA.record_annotation(PA.eligible_candidates(_analyses())[0], "SMASH",
                             "dev_four", "looks like one", history=[],
                             roster=_roster())
    except PA.AnnotationRefused as error:
        assert "SOFTWARE_DEVELOPER" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("a developer must not annotate as a domain reviewer")


def test_C_a_missing_qualification_basis_is_rejected():
    """§23.C, §2."""
    for basis in ("", "   ", None):
        try:
            DRV.register_reviewer("rev_x", "X", "BADMINTON_DOMAIN_REVIEWER", basis,
                                  store=[])
        except DRV.DomainReviewError as error:
            assert "qualification_basis" in str(error)
        else:                                                # pragma: no cover
            raise AssertionError(f"basis {basis!r} must be refused")


def test_D_a_forbidden_authority_is_rejected():
    """§23.D, §2."""
    from src.eval import threshold_authority as TA
    for identity in TA.FORBIDDEN_AUTHORITIES:
        try:
            DRV.register_reviewer(identity, identity, "BADMINTON_DOMAIN_REVIEWER",
                                  "self-declared", store=[])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"{identity!r} must not be registrable")
    for banned in ("claude", "assistant", "ai", "model", "gpt", "llm", "qwen"):
        assert banned in TA.FORBIDDEN_AUTHORITIES, banned


def test_E_invented_labels_are_rejected():
    """§23.E, §11."""
    for label in ("SUPER_SMASH", "backhand clear", "", "smash"):
        try:
            PA.record_annotation(PA.eligible_candidates(_analyses())[0], label,
                                 "rev_one", "why", history=[], roster=_roster())
        except (ANN.AnnotationError, PA.AnnotationRefused):
            continue
        raise AssertionError(f"{label!r} must be refused")


def test_F_undeclared_serve_subtypes_are_rejected():
    """§23.F, §3."""
    for subtype in SERVE_SUBTYPES:
        assert subtype not in ANN.annotation_labels(), subtype
        assert subtype not in STK.declared_labels(), subtype
        try:
            PA.record_annotation(PA.eligible_candidates(_analyses())[0], subtype,
                                 "rev_one", "why", history=[], roster=_roster())
        except ANN.AnnotationError:
            continue
        raise AssertionError(f"{subtype} must be refused")


# ============================================================ G-H. NO MODEL LEAKAGE
def test_G_classifier_output_cannot_become_ground_truth():
    """§23.G."""
    _, _, history, _, _ = _lifecycle()
    for record in history:
        assert record["classification_label"] is None
        assert record["prediction_probability"] is None
        assert record["ground_truth_source"] == PA.GROUND_TRUTH_SOURCE
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value in (
                        "ground_truth_label", "final_label"):
                    rendered = ast.unparse(value)
                    for forbidden in ("classification", "predict", "confidence"):
                        assert forbidden not in rendered, rendered


def test_H_classifier_confidence_cannot_become_reviewer_confidence():
    """§23.H."""
    _, _, history, _, _ = _lifecycle()
    for record in history:
        for field in ("confidence", "model_confidence", "probability", "score"):
            assert field not in record, field
    code = _code_only(SERVICE)
    for forbidden in ("reviewer_confidence", "confidence ="):
        assert forbidden not in code, forbidden


# ============================================================ I. SECOND REVIEWER
def test_I_the_first_reviewers_answer_cannot_leak_to_the_second():
    """§12, §23.I. The strongest independence rule in the phase."""
    analyses, roster, history, first, _ = _lifecycle()
    corpus = {"events": history}
    packet = PA.second_review_packet(first, "rev_one", corpus)
    assert packet == PA.blind_packet(first)
    text = json.dumps(packet, ensure_ascii=False)
    for leak in ("rev_one", "rev_two", "steep downward from above", "LABELED",
                 "ANNOTATED", "agreement"):
        assert leak not in text, leak
    # The menu is not a leak: every packet carries the whole vocabulary.
    assert "SMASH" in packet["menu"]
    permission = PA.may_review(first, "rev_two", corpus, roster)
    for field in ("ground_truth_label", "rationale", "annotation_status"):
        assert field not in permission, field


def test_I2_a_reviewer_cannot_review_the_same_event_twice():
    """§12. A repeat by one person is not an independent second review."""
    analyses, roster, history, first, _ = _lifecycle()
    corpus = {"events": history}
    again = PA.may_review(first, "rev_one", corpus, roster)
    assert again["permitted"] is False
    assert again["already_reviewed"] is True
    assert any("independent second review" in blocker for blocker in again["blockers"])
    assert PA.may_review(first, "rev_three", corpus, roster)["permitted"] is True


# ============================================================ J-M. THE BLIND PACKET
def test_J_feature_values_cannot_leak_into_the_blind_packet():
    """§6, §23.J."""
    packet = PA.blind_packet(PA.eligible_candidates(_analyses())[0])
    text = json.dumps(packet, ensure_ascii=False)
    for name in SDS.FEATURE_SCHEMA:
        assert name not in text, name
    for field in ("feature_vector", "features", "features_measured",
                  "feature_completeness_ratio"):
        assert field in PA.PACKET_FORBIDDEN_FIELDS, field
        assert field not in packet, field


def test_K_split_membership_cannot_leak_into_the_blind_packet():
    """§6, §23.K."""
    packet = PA.blind_packet(PA.eligible_candidates(_analyses())[0])
    for field in ("split", "partition", "training_eligible"):
        assert field in PA.PACKET_FORBIDDEN_FIELDS, field
        assert field not in packet, field
    text = json.dumps(packet, ensure_ascii=False).lower()
    for token in ("train", "validation", "test set", "partition"):
        assert token not in text, token


def test_L_upstream_status_cannot_leak_into_the_blind_packet():
    """§6, §23.L."""
    packet = PA.blind_packet(PA.eligible_candidates(_analyses())[0])
    for field in ("attribution_status", "classification_status", "feature_status",
                  "availability_mask"):
        assert field in PA.PACKET_FORBIDDEN_FIELDS, field
        assert field not in packet, field
    assert PA.verify_packet(packet)["safe"] is True


def test_M_the_packet_id_cannot_reveal_the_class():
    """§7, §23.M."""
    for candidate in PA.eligible_candidates(_analyses()):
        identifier = PA.packet_id(candidate["analysis_id"], candidate["event_id"])
        assert identifier.startswith("pkt_")
        lowered = identifier.lower()
        for label in list(ANN.annotation_labels()) + list(STK.declared_labels()):
            assert label.lower() not in lowered, label
        for token in ("forehand", "backhand", "clear", "smash", "drop", "confidence"):
            assert token not in lowered, token
        assert candidate["event_id"] not in identifier
        assert candidate["analysis_id"] not in identifier


# ============================================================ N. FEATURE IMMUTABILITY
def test_N_a_reviewer_cannot_modify_the_feature_vector():
    """§17, §23.N."""
    analyses, roster, history, first, _ = _lifecycle()
    record = history[0]
    assert record["feature_fingerprint"]
    check = PA.verify_feature_immutability(first, record["feature_fingerprint"],
                                           analyses)
    assert check["state"] == "MATCHES"
    assert check["matches"] is True
    mutated = PA.verify_feature_immutability(first, "0" * 32, analyses)
    assert mutated["state"] == PA.FEATURE_VECTOR_MUTATED
    assert mutated["matches"] is False
    for record in history:
        assert "feature_vector" not in record
        assert "features" not in record


def test_N2_a_mutated_vector_blocks_approval():
    """§17."""
    analyses, roster, history, first, _ = _lifecycle()
    history[-1] = dict(history[-1], feature_fingerprint="0" * 32,
                       event_id=first["event_id"], analysis_id=first["analysis_id"])
    approval = PA.ground_truth_approval(first, analyses, {"events": history})
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    assert values["STABLE_FEATURE_IDENTITY"] == PA.NO
    assert approval["approved"] is False


# ============================================================ O-R. HISTORY AND CONFLICT
def test_O_annotation_history_is_append_only():
    """§5, §23.O."""
    analyses, roster, history, first, _ = _lifecycle()
    before = list(history)
    PA.record_annotation(first, "DROP", "rev_three", "a third opinion",
                         history=history, roster=roster, analyses=analyses)
    assert len(history) == len(before) + 1
    assert history[:len(before)] == before
    for index, record in enumerate(before):
        assert history[index] is record


def test_O2_governance_revisions_preserve_the_previous_decision():
    """§5. A later correction is a new revision, not an overwrite."""
    roster = _roster()
    history = []
    first = PA.governance_revision(None, "DEFENCE is a reply from a defensive position",
                                   roster[0], "initial ruling", history=history)
    second = PA.governance_revision(first, "DEFENCE additionally excludes a net lift",
                                    roster[0], "clarified after review", history=history)
    assert len(history) == 2
    assert history[0] is first
    assert second["previous_decision"] == first
    assert second["supersedes"] == first["revision_id"]
    assert second["revision_number"] == 2
    assert first["new_decision"] in json.dumps(second, ensure_ascii=False)


def test_O3_only_a_domain_reviewer_may_revise_governance():
    """§5, §2."""
    roster = _roster()
    developer = next(r for r in roster if r["reviewer_role"] == "SOFTWARE_DEVELOPER")
    try:
        PA.governance_revision(None, "a ruling", developer, "because", history=[])
    except PA.AnnotationRefused as error:
        assert "domain reviewer" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("a developer must not revise governance")


def test_P_a_disagreement_preserves_both_annotations():
    """§14, §23.P."""
    analyses, roster, history, _, second = _lifecycle()
    records = PA.conflict_records(analyses, {"events": history})
    assert len(records) == 1
    conflict = records[0]
    assert conflict["event_id"] == second["event_id"]
    assert conflict["labels"] == ["CLEAR", "DROP"]
    assert conflict["reviewer_1_annotation"]["ground_truth_label"] == "CLEAR"
    assert conflict["reviewer_2_annotation"]["ground_truth_label"] == "DROP"
    assert conflict["resolution"] is None
    assert conflict["conflict_status"] == PA.ADJUDICATION_UNRESOLVED
    assert conflict["conflict_id"].startswith("cft_")


def test_Q_an_unresolved_disagreement_cannot_become_training_data():
    """§14, §23.Q."""
    analyses, roster, history, _, second = _lifecycle()
    eligibility = PA.training_eligibility(analyses, {"events": history})
    row = next(r for r in eligibility["rows"] if r["event_id"] == second["event_id"])
    assert row["gates"]["CONFLICT_RESOLVED"] == PA.NO
    assert row["training_eligible"] is False
    assert eligibility["training_eligible"] == 0


def test_R_no_automatic_majority_voting():
    """§14, §23.R."""
    code = _code_only(SERVICE)
    for forbidden in ("majority", "most_common", "Counter(", "mode(", "argmax"):
        assert forbidden not in code, forbidden
    analyses, roster, history, _, second = _lifecycle()
    # A third annotation creating a 2:1 split must NOT resolve anything.
    PA.record_annotation(second, "CLEAR", "rev_three", "agrees with the first",
                         history=history, roster=roster, analyses=analyses)
    records = PA.conflict_records(analyses, {"events": history})
    assert records[0]["conflict_status"] == PA.ADJUDICATION_UNRESOLVED
    assert records[0]["resolution"] is None
    assert records[0]["automatic_resolution"] == "REFUSED"


# ============================================================ ADJUDICATION
def test_adjudication_requires_a_third_person():
    """§15. One of the disputants cannot settle their own disagreement."""
    analyses, roster, history, _, _ = _lifecycle()
    conflict = PA.conflict_records(analyses, {"events": history})[0]
    for disputant in ("rev_one", "rev_two"):
        try:
            PA.adjudicate(conflict, "LABELED", disputant, "mine was right",
                          final_label="CLEAR", history=[], roster=roster)
        except PA.AnnotationRefused as error:
            assert "THIRD person" in str(error)
        else:                                                # pragma: no cover
            raise AssertionError(f"{disputant} must not adjudicate their own conflict")


def test_adjudication_records_full_provenance_and_preserves_originals():
    """§15."""
    analyses, roster, history, _, _ = _lifecycle()
    conflict = PA.conflict_records(analyses, {"events": history})[0]
    before = len(history)
    record = PA.adjudicate(conflict, "AMBIGUOUS", "rev_three",
                           "trajectory supports both readings", history=history,
                           roster=roster)
    assert len(history) == before + 1
    for field in ("conflict_id", "event_id", "final_state", "adjudicator_id",
                  "adjudicator_role", "qualification_basis", "rationale", "timestamp",
                  "resolution_status"):
        assert record[field] not in (None, ""), field
    assert record["adjudicator_role"] == "APPROVING_AUTHORITY"
    assert record["originals_preserved"] is True
    assert record["classification_label"] is None
    resolved = PA.conflict_records(analyses, {"events": history})
    assert resolved[0]["conflict_status"] == PA.ADJUDICATION_RESOLVED
    assert history[0]["ground_truth_label"] == "SMASH"


def test_an_adjudicator_may_return_ambiguous():
    """§15. A valid outcome under the protocol, not a failure to decide."""
    analyses, roster, history, _, _ = _lifecycle()
    conflict = PA.conflict_records(analyses, {"events": history})[0]
    record = PA.adjudicate(conflict, "AMBIGUOUS", "rev_three", "genuinely between two",
                           history=history, roster=roster)
    assert record["final_state"] == PA.AMBIGUOUS
    assert record["final_label"] is None
    assert record["ground_truth_label"] == ANN.UNCLEAR
    assert record["unclear_reason"] == ANN.AMBIGUOUS


def test_no_adjudicator_means_the_conflict_stands():
    """§15. The live state: no reviewer is registered."""
    analyses, roster, history, _, _ = _lifecycle()
    records = PA.conflict_records(analyses, {"events": history})
    assert records[0]["adjudicator_available"] is False
    assert PA.reviewer_gate()["eligible_reviewers"] == 0


# ============================================================ S-U. POLICY BLOCKERS
def test_S_a_missing_inter_rater_policy_remains_a_blocker():
    """§13, §23.S."""
    policy = PA.inter_rater_policy()
    assert policy["state"] == PA.INTER_RATER_POLICY_NOT_APPROVED
    assert policy["threshold"] is None
    analyses, roster, history, first, _ = _lifecycle()
    eligibility = PA.training_eligibility(analyses, {"events": history})
    for row in eligibility["rows"]:
        assert row["gates"]["INTER_RATER_REQUIREMENTS_SATISFIED"] == PA.BLOCKED
    approval = PA.ground_truth_approval(first, analyses, {"events": history})
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    assert values["INTER_RATER_SATISFIED"] == PA.BLOCKED


def test_T_a_missing_definition_approval_remains_a_blocker():
    """§3, §23.T."""
    assert DRV.get_definition_approval_status()["definition_approved"] is False
    assert _json(APPROVAL)["definition_approved"] is False
    analyses, roster, history, first, _ = _lifecycle()
    approval = PA.ground_truth_approval(first, analyses, {"events": history})
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    assert values["DEFINITION_APPROVED"] == PA.NO
    assert approval["approved"] is False


def test_U_unresolved_domain_questions_remain_a_blocker():
    """§4, §23.U."""
    status = DRV.get_definition_approval_status()
    unresolved = (status["questions"] or {}).get("unresolved") or []
    assert len(unresolved) == 12
    assert (status["questions"] or {}).get("defence_questions") == ["Q1", "Q2", "Q10"]
    analyses, roster, history, first, _ = _lifecycle()
    approval = PA.ground_truth_approval(first, analyses, {"events": history})
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    assert values["DOMAIN_QUESTIONS_RESOLVED"] == PA.NO


def test_the_defence_questions_keep_their_relationship():
    """§4. Q1/Q2/Q10 are the DEFENCE boundary and stay linked."""
    document = _json(QUESTIONS)
    assert document["defence_boundary_questions"] == ["Q1", "Q2", "Q10"]
    identifiers = {q["question_id"] for q in document["questions"]}
    for question in ("Q1", "Q2", "Q10"):
        assert question in identifiers, question
    assert document["open_count"] == document["question_count"] == 12


# ============================================================ V-Z
def test_V_no_public_data_is_merged():
    """§20, §23.V."""
    analyses = _analyses()
    for row in PA.eligible_candidates(analyses):
        assert row["candidate_source"] == PA.PROJECT_SOURCE
    code = _code_only(SERVICE)
    for forbidden in ("ShuttleSet", "shuttleset", "BadmintonDB", "PUBLIC_ANNOTATION"):
        assert forbidden not in code, forbidden


def test_W_no_model_driven_sampling_occurs():
    """§8, §23.W."""
    queue = PA.annotation_queue("rev_one", _analyses())
    assert queue["ordering_inputs"] == ["packet_version", "reviewer_id"]
    for excluded in ("model confidence", "predicted class", "difficulty",
                     "class balance"):
        assert excluded in queue["ordering_excludes"], excluded
    assert "never a model score" in queue["seed_source"]
    assert isinstance(queue["randomization_seed"], int)


def test_X_no_synthetic_labels_enter_ground_truth():
    """§23.X."""
    code = _code_only(SERVICE)
    for forbidden in ("synthes", "SMOTE", "augment", "generate_label"):
        assert forbidden not in code, forbidden
    _, _, history, _, _ = _lifecycle()
    for record in history:
        assert record["reviewer_kind"] in ANN.REVIEWER_KINDS
        assert record["reviewer_id"]
        assert record["rationale"]


def test_Y_match_level_split_isolation_is_preserved():
    """§19, §23.Y."""
    eligibility = PA.training_eligibility(_analyses())
    assert eligibility["split_unit"] == "MATCH"
    note = eligibility["split_note"].lower()
    for excluded in ("annotation order", "reviewer identity", "classifier output"):
        assert excluded in note, excluded
    for row in eligibility["rows"]:
        assert row["gates"]["SPLIT_ASSIGNED"] in PA.GATE_VALUES
        assert row["gates"]["SPLIT_ASSIGNED"] != PA.YES
    code = _code_only(SERVICE)
    for forbidden in ("train_test_split", "KFold", "GroupShuffleSplit"):
        assert forbidden not in code, forbidden


def test_Z_no_training_function_is_called():
    """§24, §23.Z."""
    assert MT.fit_calls() == 0
    _lifecycle()
    PA.training_eligibility(_analyses())
    assert MT.fit_calls() == 0
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            # `PA.training_candidates` and `PA.training_eligibility` contain "train"
            # in their NAMES and train nothing. The ban is on the entry points.
            for forbidden in (".fit", "_fit_estimator", "LogisticRegression",
                              "RandomForest", "XGBClassifier", "train_all",
                              ".partial_fit"):
                assert forbidden not in called, called
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                assert "sklearn" not in name, name
    assert DRV.reviewers() == []


# ============================================================ STATES AND VOCABULARY
def test_the_state_vocabulary_contains_no_unclear():
    """§10. UNCLEAR is a LABEL, never a state."""
    for state in ("LABELED", "AMBIGUOUS", "UNOBSERVABLE", "UNKNOWN", "REQUIRES_REVIEW"):
        assert state in PA.ANNOTATION_STATES, state
    assert "UNCLEAR" not in PA.ANNOTATION_STATES
    assert ANN.UNCLEAR in ANN.annotation_labels()
    try:
        PA.label_for_state("UNCLEAR")
    except PA.AnnotationRefused as error:
        assert "not a state" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("UNCLEAR must not be submittable as a state")


def test_each_state_maps_to_exactly_one_label_entry():
    """§10, §11."""
    assert PA.label_for_state("LABELED", "SMASH") == ("SMASH", None)
    assert PA.label_for_state(PA.AMBIGUOUS) == (ANN.UNCLEAR, ANN.AMBIGUOUS)
    assert PA.label_for_state(PA.UNOBSERVABLE) == (ANN.UNCLEAR, ANN.UNOBSERVABLE)
    assert PA.label_for_state(PA.UNKNOWN)[0] == ANN.OTHER
    for state in PA.STATES_WITHOUT_A_LABEL:
        try:
            PA.label_for_state(state, "SMASH")
        except PA.AnnotationRefused as error:
            assert "does not take a class label" in str(error)
        else:                                                # pragma: no cover
            raise AssertionError(f"{state} must not take a class")
    try:
        PA.label_for_state("LABELED")
    except PA.AnnotationRefused as error:
        assert "requires a class" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("LABELED must require a class")


# ============================================================ AGREEMENT
def test_agreement_counts_only_independent_human_annotations():
    """§13."""
    analyses, roster, history, _, _ = _lifecycle()
    agreement = PA.inter_rater_agreement(analyses, {"events": history})
    assert agreement["total_double_annotated"] == 2
    assert agreement["agreement_count"] == 1
    assert agreement["disagreement_count"] == 1
    assert agreement["raters"] == "INDEPENDENT_HUMAN annotations only"
    for excluded in ("classifier predictions", "model confidence", "synthetic labels",
                     "public dataset labels"):
        assert excluded in agreement["excluded_raters"], excluded


def test_agreement_is_not_measurable_without_two_reviewers():
    """§13. Never 1.0, never fabricated."""
    live = PA.inter_rater_agreement(_analyses())
    assert live["total_double_annotated"] == 0
    assert live["agreement_count"] == 0
    assert live["measurable"] is False
    assert live["agreement_rate"] is None
    assert "NOT_MEASURABLE" in live["not_measurable_reason"]
    assert live["kappa"] is None


def test_no_agreement_verdict_is_given_without_a_policy():
    """§13."""
    analyses, roster, history, _, _ = _lifecycle()
    agreement = PA.inter_rater_agreement(analyses, {"events": history})
    assert agreement["policy_status"] == PA.INTER_RATER_POLICY_NOT_APPROVED
    assert agreement["policy_threshold"] is None
    assert "is a policy question" in agreement["agreement_rate_is_not_a_verdict"]
    text = json.dumps(agreement, ensure_ascii=False).lower()
    for verdict in ("good agreement", "acceptable", "sufficient", "passes"):
        assert verdict not in text, verdict


# ============================================================ DYNAMIC COUNTS
def test_counts_change_when_the_corpus_changes():
    """
    §27. The counts are a function of the live corpus, not constants.

    The corpus is intentionally varied — empty, a single analysis, and the whole set —
    and the counts are asserted to follow it.
    """
    analyses = _analyses()
    full = len(PA.eligible_candidates(analyses))
    assert full > 1

    assert PA.eligible_candidates({}) == []
    assert PA.quality_control({})["project_events_with_features"] == 0
    assert PA.annotation_queue("rev_one", {})["packet_count"] == 0
    assert PA.training_eligibility({})["training_eligible"] == 0

    one = {key: analyses[key] for key in list(analyses)[:1]}
    partial = len(PA.eligible_candidates(one))
    assert partial < full
    assert PA.quality_control(one)["project_events_with_features"] == partial
    assert PA.annotation_queue("rev_one", one)["packet_count"] == partial

    subset = {key: analyses[key] for key in list(analyses)[:3]}
    assert len(PA.eligible_candidates(subset)) >= partial


def test_no_event_count_is_hardcoded_in_the_service():
    """§27."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in (14, 48, 18, 39):
            raise AssertionError(f"a corpus count is hardcoded: {node.value}")


def test_the_service_works_with_a_single_eligible_event():
    """§27. 0, 1 and many must all behave."""
    analyses = _analyses()
    for key in list(analyses):
        one = {key: analyses[key]}
        if len(PA.eligible_candidates(one)) == 1:
            assert PA.quality_control(one)["total_candidates"] == 1
            assert PA.annotation_queue("rev_one", one)["packet_count"] == 1
            assert len(PA.training_eligibility(one)["rows"]) == 1
            return
    assert PA.eligible_candidates({}) == []


# ============================================================ APPROVAL AND ELIGIBILITY
def test_ground_truth_approval_has_thirteen_conditions():
    """§16."""
    approval = PA.ground_truth_approval(PA.eligible_candidates(_analyses())[0],
                                        _analyses())
    assert len(approval["conditions"]) == 13
    assert len(PA.APPROVAL_CONDITIONS) == 13
    assert approval["approved"] is False
    for row in approval["conditions"]:
        assert row["value"] in PA.GATE_VALUES, row


def test_a_submitted_label_is_not_approved_ground_truth():
    """§16. The whole point of the gate."""
    analyses, roster, history, first, _ = _lifecycle()
    approval = PA.ground_truth_approval(first, analyses, {"events": history})
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    assert values["HUMAN_ANNOTATION_EXISTS"] == PA.YES
    assert values["AUTHORIZED_REVIEWER"] == PA.YES
    assert approval["approved"] is False
    assert "DEFINITION_APPROVED" in approval["unmet"]


def test_training_eligibility_uses_the_five_value_vocabulary():
    """§18."""
    eligibility = PA.training_eligibility(_analyses())
    assert len(eligibility["gates"]) == 12
    assert set(eligibility["gate_values"]) == set(PA.GATE_VALUES)
    seen = {value for row in eligibility["rows"] for value in row["gates"].values()}
    assert seen <= set(PA.GATE_VALUES)
    assert PA.NOT_CHECKED in seen
    assert PA.BLOCKED in seen
    assert eligibility["training_eligible"] == 0
    explanation = eligibility["a_missing_gate_is_not_a_zero"]
    assert "NOT_CHECKED means the gate was never reached" in explanation
    assert "BLOCKED means an approval" in explanation


def test_the_status_artefact_reports_every_required_figure():
    """§21."""
    status = _json(STATUS)
    lifecycle = status["review_lifecycle"]
    for key in ("PROJECT_EVENTS_DISCOVERED", "PROJECT_EVENTS_WITH_FEATURES",
                "ANNOTATION_AVAILABLE", "ANNOTATION_REQUIRED", "ANNOTATION_COMPLETED",
                "FIRST_REVIEW_COMPLETED", "SECOND_REVIEW_COMPLETED", "DOUBLE_ANNOTATED",
                "LABELED", "AMBIGUOUS", "UNOBSERVABLE", "UNKNOWN", "REQUIRES_REVIEW",
                "CONFLICTED", "CONFLICTS_RESOLVED", "DEFINITION_APPROVED",
                "DOMAIN_QUESTIONS_RESOLVED", "INTER_RATER_POLICY_STATUS",
                "INTER_RATER_AGREEMENT", "APPROVED_GROUND_TRUTH", "TRAINING_CANDIDATES",
                "DATASET_READY", "BLOCKED", "FIRST_FAILING_GATE"):
        assert key in lifecycle, key
    assert lifecycle["PROJECT_EVENTS_WITH_FEATURES"] == \
        len(PA.eligible_candidates(_analyses()))
    assert lifecycle["APPROVED_GROUND_TRUTH"] == 0
    assert lifecycle["TRAINING_CANDIDATES"] == 0


def test_nothing_is_activated():
    """§24, and the standing constraints."""
    from src.components import shot_classification as SC
    states = MT.activation_readiness()["states"]
    for gate in ("MODEL_TRAINED", "MODEL_EVALUATED", "ACTIVATION_APPROVED",
                 "PRODUCTION_VALIDATED", "DEFINITION_APPROVED"):
        assert states[gate] is False, gate
    assert tuple(SC.ACTIVE_LABELS) == ("SHOT_CANDIDATE",)
    rows = {row["label"]: row["state"] for row in SDS.activation_report()["rows"]}
    assert rows["SERVE"] == "DECLARED_INACTIVE"
    for subtype in SERVE_SUBTYPES:
        assert rows[subtype] == "NOT_DECLARED", subtype
    assert MT.activation_readiness()["validation_status"] == "NOT_VALIDATED"


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "domain_review_ground_truth")
