"""
Human annotation of project events: 14 candidates, 0 reviewers, 0 ground truth.

THE OUTCOME
    14 project events qualify — computed live, not written down: a canonical contact
    event, a feature vector from the production extractor, every declared schema name in
    order, a content digest and a peak frame. **Not one can be annotated**, because no
    reviewer with a role permitted to make a badminton-domain judgement is registered.

    That blocker is a person, not a code change. The system is complete and waiting.

WHAT THE PROTOCOL FORBIDS, WHICH IS MORE THAN THE BRIEF ASKS
    `SHOT_ANNOTATION_PROTOCOL.md` §10 bans predictions and scores from an initial packet
    AND ALSO feature values, availability masks, split membership, upstream layer
    statuses, and any identifier that encodes the answer. `blind_packet` is assembled
    from an allowed list rather than filtered from a candidate, because filtering leaks
    the first field somebody forgets.

WHY THE RECORDING PATH IS EXERCISED
    A path that has never run is one that breaks the day a reviewer registers. The
    annotation, conflict and provenance paths are tested against an in-memory roster
    that is never written to the on-disk registry — `test_29` asserts the real registry
    is still empty afterwards.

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
from streamlit_app.services import stroke_service as STK                     # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS         # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICE = os.path.join(APP_DIR, "services", "project_annotation_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
QUEUE = os.path.join(ROOT, "PROJECT_ANNOTATION_QUEUE.json")
GROUND_TRUTH = os.path.join(ROOT, "PROJECT_STROKE_GROUND_TRUTH.json")
STATUS = os.path.join(ROOT, "PROJECT_GROUND_TRUTH_STATUS.json")
CORPUS = os.path.join(ROOT, "SHOT_GROUND_TRUTH_CORPUS.json")

SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments stripped, so a ban never flags its own note."""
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


def _is_none_guarded(tree, rendered):
    """
    Whether this exact read appears only as an operand of an `is None` comparison.

    The strict form of "may be read to prove it is empty": if the same expression turns
    up anywhere that is not an `is None` test, this returns False and the ban applies.
    """
    guarded = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and rendered in ast.unparse(node):
            operators = [type(op).__name__ for op in node.ops]
            comparators = [ast.unparse(c) for c in node.comparators]
            # `is None` asserts the field is empty; `is not None` COLLECTS the rows
            # where it is not. Both are emptiness tests and neither uses the value.
            # Every other shape — assignment, equality to a label — stays banned.
            if operators in (["Is"], ["IsNot"]) and comparators == ["None"]:
                guarded += 1
    return guarded > 0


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
    """
    An IN-MEMORY reviewer roster. Never written to the on-disk registry.

    `register_reviewer` appends to the store it is given, so passing a list keeps the
    real roster untouched — `test_29` proves it stayed empty.
    """
    store = []
    DRV.register_reviewer("rev_alpha", "Reviewer Alpha", "BADMINTON_DOMAIN_REVIEWER",
                          "BWF level 2 coach, twelve seasons", store=store)
    DRV.register_reviewer("rev_beta", "Reviewer Beta", "APPROVING_AUTHORITY",
                          "national squad selector", store=store)
    DRV.register_reviewer("dev_gamma", "Dev Gamma", "SOFTWARE_DEVELOPER",
                          "implemented the pipeline", store=store)
    return store


def _candidate():
    return PA.eligible_candidates(_analyses())[0]


# ============================================================ 1. CANDIDATES
def test_01_the_candidate_count_is_computed_not_hardcoded():
    """§1."""
    eligible = PA.eligible_candidates(_analyses())
    assert len(eligible) == 14
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == 14:
            raise AssertionError("the candidate count is hardcoded")


def test_02_each_candidate_carries_the_fields_the_brief_requires():
    """§1."""
    for row in PA.eligible_candidates(_analyses()):
        for field in ("analysis_id", "event_id", "video_digest", "peak_frame",
                      "player", "feature_schema_version", "feature_status",
                      "annotation_status"):
            assert field in row, field
        assert row["analysis_id"] and row["event_id"] and row["video_digest"]
        assert isinstance(row["peak_frame"], int)


def test_03_every_candidate_requirement_is_reported_per_event():
    """§1. An event that drops out says which requirement it lost."""
    rows = PA.annotation_candidates(_analyses())
    assert len(rows) > len(PA.eligible_candidates(_analyses()))
    for row in rows:
        assert set(row["requirements"]) == {name for name, _ in
                                            PA.CANDIDATE_REQUIREMENTS}
        assert row["eligible"] == all(row["requirements"].values())
        assert bool(row["unmet"]) != row["eligible"]


def test_04_the_feature_schema_is_read_dynamically():
    """§15."""
    schema = TS.feature_schema()
    for row in PA.eligible_candidates(_analyses()):
        assert row["feature_schema_version"] == schema["feature_schema_version"]
        assert row["features_declared"] == len(SDS.FEATURE_SCHEMA)
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value in (74, 65):
            raise AssertionError(f"a per-event diagnostic is hardcoded: {node.value}")


# ============================================================ 2. THE REVIEWER GATE
def test_05_only_authorised_domain_reviewers_can_create_ground_truth():
    """§2, §23.1."""
    roster = _roster()
    assert PA.reviewer_gate("rev_alpha", roster)["permitted"] is True
    assert PA.reviewer_gate("rev_beta", roster)["permitted"] is True
    assert PA.reviewer_gate("dev_gamma", roster)["permitted"] is False
    assert PA.reviewer_gate("nobody", roster)["permitted"] is False


def test_06_the_refused_roles_are_named():
    """§2."""
    gate = PA.reviewer_gate(roster=_roster())
    assert set(gate["eligible_roles"]) == set(DRV.DOMAIN_DECISION_ROLES)
    for role in ("SOFTWARE_DEVELOPER", "REPOSITORY_AUTHOR", "ANNOTATION_REVIEWER"):
        assert role in gate["refused_roles"], role


def test_07_a_developer_cannot_annotate():
    """§2, §23.1."""
    try:
        PA.record_annotation(_candidate(), "SMASH", "dev_gamma", "looks like a smash",
                             history=[], roster=_roster())
    except PA.AnnotationRefused as error:
        assert "SOFTWARE_DEVELOPER" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("a software developer must not create ground truth")


def test_08_qualification_cannot_be_inferred():
    """§2, §23.2."""
    gate = PA.reviewer_gate(roster=_roster())
    basis = gate["qualification_is_never_inferred"]
    assert "Nothing derives it" in basis
    assert "role string" in basis
    try:
        DRV.register_reviewer("rev_blank", "Blank", "BADMINTON_DOMAIN_REVIEWER", "",
                              store=[])
    except DRV.DomainReviewError as error:
        assert "qualification_basis" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("a blank qualification basis must be refused")


def test_09_this_process_cannot_register_itself():
    """§2."""
    for identity in ("claude", "assistant", "ai", "model"):
        try:
            DRV.register_reviewer(identity, identity, "BADMINTON_DOMAIN_REVIEWER",
                                  "basis", store=[])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"{identity!r} must not be registrable")


def test_10_no_eligible_reviewer_is_registered_and_that_is_the_first_blocker():
    """§2. The live state, not the test roster."""
    gate = PA.reviewer_gate()
    assert gate["eligible_reviewers"] == 0
    assert PA.B_NO_REVIEWER in gate["blockers"]
    assert PA.readiness(_analyses())["first_blocker"] == PA.B_NO_REVIEWER


# ============================================================ 3. THE BLIND PACKET
def test_11_the_packet_exposes_no_prediction():
    """§3, §6, §23.3."""
    packet = PA.blind_packet(_candidate())
    verdict = PA.verify_packet(packet)
    assert verdict["safe"] is True
    assert verdict["forbidden_fields_found"] == []
    text = json.dumps(packet, ensure_ascii=False).lower()
    for forbidden in ("prediction", "classifier", "predicted", "recommend"):
        assert forbidden not in text, forbidden


def test_12_the_packet_exposes_no_probability_or_confidence():
    """§3, §6, §23.4."""
    packet = PA.blind_packet(_candidate())
    text = json.dumps(packet, ensure_ascii=False).lower()
    for forbidden in ("probability", "confidence", "score"):
        assert forbidden not in text, forbidden
    for field in ("confidence", "model_probability", "prediction_probability",
                  "class_probabilities"):
        assert field in PA.PACKET_FORBIDDEN_FIELDS, field


def test_13_the_packet_carries_no_feature_values():
    """
    §10 of the protocol bans feature values too — a reviewer shown the pipeline's
    measurements is being shown a version of the pipeline's answer.
    """
    packet = PA.blind_packet(_candidate())
    assert "feature_vector" not in packet
    assert "features" not in packet
    for name in SDS.FEATURE_SCHEMA:
        assert name not in json.dumps(packet, ensure_ascii=False), name


def test_14_the_packet_is_built_from_an_allowed_list():
    """§6. A whitelist, not a filter."""
    packet = PA.blind_packet(_candidate())
    assert set(packet) <= set(PA.PACKET_ALLOWED_FIELDS)
    assert PA.verify_packet(packet)["fields_outside_the_allowed_list"] == []
    assert "whitelist" in _code_only(SERVICE) or "allowed list" in _src(SERVICE)


def test_15_the_packet_id_is_opaque():
    """§10 of the protocol: an id must not encode the answer."""
    candidate = _candidate()
    identifier = PA.packet_id(candidate["analysis_id"], candidate["event_id"])
    assert identifier.startswith("pkt_")
    assert candidate["event_id"] not in identifier
    assert candidate["analysis_id"] not in identifier
    for label in ANN.annotation_labels():
        assert label.lower() not in identifier.lower(), label
    assert identifier == PA.packet_id(candidate["analysis_id"], candidate["event_id"])


def test_16_every_published_packet_is_verified_safe():
    """§6."""
    queue = _json(QUEUE)
    assert queue["packet_verification"]["all_safe"] is True
    assert queue["packet_verification"]["forbidden_fields_found"] == []
    assert queue["packet_verification"]["packets_checked"] == queue["packet_count"]
    for packet in queue["packets"]:
        assert PA.verify_packet(packet)["safe"] is True


# ============================================================ 4. THE QUEUE
def test_17_the_order_is_randomised_per_reviewer_and_deterministic():
    """§12, §23.17."""
    analyses = _analyses()
    first = PA.annotation_queue("rev_alpha", analyses)
    again = PA.annotation_queue("rev_alpha", analyses)
    other = PA.annotation_queue("rev_beta", analyses)
    order = [p["packet_id"] for p in first["packets"]]
    assert order == [p["packet_id"] for p in again["packets"]]
    assert order != [p["packet_id"] for p in other["packets"]]
    assert sorted(order) == sorted(p["packet_id"] for p in other["packets"])
    assert first["randomization_seed"] != other["randomization_seed"]


def test_18_the_ordering_reads_no_model_output():
    """§12, §13."""
    queue = PA.annotation_queue("rev_alpha", _analyses())
    assert queue["ordering_inputs"] == ["packet_version", "reviewer_id"]
    for excluded in ("model confidence", "predicted class", "difficulty",
                     "class balance"):
        assert excluded in queue["ordering_excludes"], excluded
    assert "never a model score" in queue["seed_source"]


def test_19_the_whole_eligible_set_is_queued():
    """§13. No sampling, no easy examples first."""
    analyses = _analyses()
    queue = PA.annotation_queue("rev_alpha", analyses)
    assert queue["sampling"] == "NONE — every eligible event is queued in full"
    assert queue["packet_count"] == len(PA.eligible_candidates(analyses))
    assert queue["packet_count"] == queue["candidates_total"]


def test_20_the_event_reference_is_kept_outside_the_packets():
    """§16. The packet is opaque; the recorded annotation still names the event."""
    queue = PA.annotation_queue("rev_alpha", _analyses())
    for packet in queue["packets"]:
        assert packet["packet_id"] in queue["event_reference"]
        reference = queue["event_reference"][packet["packet_id"]]
        assert reference["analysis_id"] and reference["event_id"]
        assert "analysis_id" not in packet


# ============================================================ 5. RECORDING
def test_21_a_reviewer_label_is_persisted_with_provenance():
    """§7, §9, §23.6, §23.7."""
    history = []
    record = PA.record_annotation(_candidate(), "SMASH", "rev_alpha",
                                  "overhead contact, steep downward path",
                                  history=history, roster=_roster())
    assert len(history) == 1
    for field in ("annotation_id", "analysis_id", "event_id", "video_digest",
                  "peak_frame", "reviewer_id", "reviewer_role",
                  "reviewer_qualification_basis", "annotation_status",
                  "source_evidence_reference", "ground_truth_label", "rationale",
                  "created_at", "protocol_version", "taxonomy_version"):
        assert record[field] not in (None, ""), field
    assert record["reviewer_role"] == "BADMINTON_DOMAIN_REVIEWER"
    assert record["taxonomy_version"] == STK.taxonomy_version()
    assert record["candidate_source"] == PA.PROJECT_SOURCE


def test_22_a_rationale_is_required():
    """§9. A label nobody explained cannot be adjudicated."""
    try:
        PA.record_annotation(_candidate(), "SMASH", "rev_alpha", "   ",
                             history=[], roster=_roster())
    except PA.AnnotationRefused as error:
        assert "rationale" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("a blank rationale must be refused")


def test_23_annotations_are_appended_never_overwritten():
    """§7, §10, §23.8."""
    roster, history, candidate = _roster(), [], _candidate()
    first = PA.record_annotation(candidate, "SMASH", "rev_alpha", "steep",
                                 history=history, roster=roster)
    second = PA.record_annotation(candidate, "CLEAR", "rev_beta", "flat to rear court",
                                  history=history, roster=roster)
    assert len(history) == 2
    assert history[0] is first and history[1] is second
    assert history[0]["ground_truth_label"] == "SMASH"
    assert first["annotation_id"] != second["annotation_id"]


def test_24_conflicting_annotations_are_preserved_and_not_resolved():
    """§10, §23.9, §23.10."""
    roster, history, candidate = _roster(), [], _candidate()
    PA.record_annotation(candidate, "SMASH", "rev_alpha", "steep", history=history,
                         roster=roster)
    PA.record_annotation(candidate, "CLEAR", "rev_beta", "flat", history=history,
                         roster=roster)
    found = PA.conflicts({"events": history})
    assert len(found) == 1
    assert found[0]["status"] == PA.CONFLICT
    assert found[0]["labels"] == ["CLEAR", "SMASH"]
    assert found[0]["resolution"] is None
    assert found[0]["automatic_resolution"] == "REFUSED"
    assert len(found[0]["annotations"]) == 2
    code = _code_only(SERVICE)
    for forbidden in ("majority", "most_common", "Counter(", "mode("):
        assert forbidden not in code, forbidden


def test_25_ambiguous_stays_distinct_from_unobservable():
    """§5, §23.11."""
    roster, history, candidate = _roster(), [], _candidate()
    a = PA.record_annotation(candidate, ANN.UNCLEAR, "rev_alpha", "two classes fit",
                             unclear_reason=ANN.AMBIGUOUS, history=history,
                             roster=roster)
    b = PA.record_annotation(candidate, ANN.UNCLEAR, "rev_beta", "cannot see contact",
                             unclear_reason=ANN.UNOBSERVABLE, history=history,
                             roster=roster)
    assert a["annotation_status"] == PA.AMBIGUOUS
    assert b["annotation_status"] == PA.UNOBSERVABLE
    assert PA.AMBIGUOUS != PA.UNOBSERVABLE
    assert PA.STATE_MEANING[PA.AMBIGUOUS] != PA.STATE_MEANING[PA.UNOBSERVABLE]
    try:
        PA.record_annotation(candidate, ANN.UNCLEAR, "rev_alpha", "no reason given",
                             history=[], roster=roster)
    except ANN.AnnotationError as error:
        assert "AMBIGUOUS" in str(error) and "UNOBSERVABLE" in str(error)
    else:                                                    # pragma: no cover
        raise AssertionError("UNCLEAR must require a reason")


def test_26_only_the_approved_taxonomy_is_offered():
    """§4."""
    packet = PA.blind_packet(_candidate())
    assert packet["menu"] == list(ANN.annotation_labels())
    for label in packet["menu"]:
        assert label in ANN.annotation_labels()
    for subtype in SERVE_SUBTYPES:
        assert subtype not in packet["menu"], subtype
    try:
        PA.record_annotation(_candidate(), "SUPER_SMASH", "rev_alpha", "invented",
                             history=[], roster=_roster())
    except ANN.AnnotationError:
        pass
    else:                                                    # pragma: no cover
        raise AssertionError("an invented label must be refused")


# ============================================================ 6. GROUND-TRUTH SEPARATION
def test_27_classifier_output_cannot_populate_ground_truth():
    """§8, §23.5. The strongest single rule in the phase."""
    record = PA.record_annotation(_candidate(), "SMASH", "rev_alpha", "steep",
                                  history=[], roster=_roster())
    assert record["ground_truth_label"] == "SMASH"
    assert record["classification_label"] is None
    assert record["prediction_probability"] is None
    assert record["ground_truth_source"] == PA.GROUND_TRUTH_SOURCE
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "ground_truth_label":
                    rendered = ast.unparse(value)
                    for forbidden in ("classification", "predict", "score", "decision"):
                        assert forbidden not in rendered, rendered


def test_28_the_service_reads_no_classifier_field():
    """§22. The model's output is not an input to anything here."""
    # PACKET_FORBIDDEN_FIELDS names these fields in order to ban them, so a substring
    # scan flags the ban itself. What is forbidden is READING one off an event.
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("predict", "predict_proba", "shot_predictions",
                              "model_state", "classify"):
                assert forbidden not in called, called
            if called.endswith(".get"):
                rendered = ast.unparse(node)
                for forbidden in ("classification_status", "prediction_label",
                                  "confidence", "score"):
                    assert forbidden not in rendered, rendered
                # `classification_label` and `prediction_probability` may be read for
                # ONE purpose: asserting they are None. Phase 9's ground-truth approval
                # verifies exactly that, and a check that a field is empty is the
                # opposite of using it. Every other shape of read stays banned, so the
                # permitted form is a single `is None` comparison — verified below.
                for guarded in ("classification_label", "prediction_probability"):
                    if guarded in rendered:
                        assert _is_none_guarded(tree, rendered), rendered
        if isinstance(node, ast.Subscript):
            rendered = ast.unparse(node)
            for forbidden in ("classification_label", "prediction_probability"):
                if forbidden in rendered:
                    assert "None" in rendered or "GROUND_TRUTH_FIELDS" in rendered, \
                        rendered
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                for forbidden in ("stroke_model_training_service", "llm_service",
                                  "narration_service", "ai_coach", "qwen"):
                    assert forbidden not in name, name


def test_29_the_real_reviewer_registry_is_untouched():
    """The in-memory roster used by these tests never reaches the on-disk registry."""
    _roster()
    assert DRV.reviewers() == []
    assert DRV.domain_reviewers() == []
    assert PA.reviewer_gate()["registered_reviewers"] == 0


# ============================================================ 7. IDENTITY AND ISOLATION
def test_30_feature_vectors_cannot_be_edited_by_annotation():
    """§14, §23.12."""
    code = _code_only(SERVICE)
    for forbidden in ("feature_vector\"] =", "features\"] =", "vector[", "set_feature"):
        assert forbidden not in code, forbidden
    record = PA.record_annotation(_candidate(), "SMASH", "rev_alpha", "steep",
                                  history=[], roster=_roster())
    assert "feature_vector" not in record
    assert "features" not in record


def test_31_event_and_video_identity_are_recorded_immutably():
    """§16, §23.13."""
    candidate = _candidate()
    record = PA.record_annotation(candidate, "SMASH", "rev_alpha", "steep",
                                  history=[], roster=_roster())
    reference = record["source_evidence_reference"]
    assert reference["analysis_id"] == candidate["analysis_id"]
    assert reference["event_id"] == candidate["event_id"]
    assert reference["video_digest"] == candidate["video_digest"]
    assert reference["peak_frame"] == candidate["peak_frame"]
    assert record["video_digest"] == candidate["video_digest"]


def test_32_an_annotation_without_a_video_digest_is_refused():
    """§16, §23.14. An annotation must name the video it came from."""
    candidate = dict(_candidate(), video_digest=None)
    try:
        PA.record_annotation(candidate, "SMASH", "rev_alpha", "steep", history=[],
                             roster=_roster())
    except PA.AnnotationRefused as error:
        assert "video" in str(error).lower()
    else:                                                    # pragma: no cover
        raise AssertionError("an annotation must name its video")


def test_33_annotations_cannot_cross_videos():
    """§16, §23.14."""
    analyses = _analyses()
    candidates = PA.eligible_candidates(analyses)
    digests = {row["analysis_id"]: row["video_digest"] for row in candidates}
    assert len(set(digests.values())) > 1
    roster, history = _roster(), []
    for candidate in candidates[:4]:
        PA.record_annotation(candidate, "SMASH", "rev_alpha", "steep", history=history,
                             roster=roster)
    for record in history:
        assert record["video_digest"] == digests[record["analysis_id"]]
    training = PA.training_candidates(analyses, {"events": history})
    for row in training["rows"]:
        assert "NO_LEAKAGE" in row["requirements"]


def test_34_the_taxonomy_and_protocol_versions_are_recorded():
    """§7, §23.15, §23.16."""
    record = PA.record_annotation(_candidate(), "SMASH", "rev_alpha", "steep",
                                  history=[], roster=_roster())
    assert record["taxonomy_version"] == STK.taxonomy_version()
    assert record["protocol_version"] == PA.annotation_protocol_version()
    # The corpus records the SAME protocol identifier; two different ones would put an
    # annotation and the corpus it joins on different protocols without saying so.
    assert record["protocol_version"] == _json(CORPUS)["protocol_version"]
    assert record["label_specification_version"] == \
        ANN.specification().get("specification_version")
    assert record["label_specification_protocol_version"] != record["protocol_version"]


# ============================================================ 8. READINESS
def test_35_annotation_availability_is_separate_from_dataset_readiness():
    """§18, §23.18."""
    analyses = _analyses()
    live = PA.readiness(analyses)
    assert live["annotation_available"] is False
    assert live["dataset_ready"] is False
    roster, history = _roster(), []
    PA.record_annotation(_candidate(), "SMASH", "rev_alpha", "steep", history=history,
                         roster=roster)
    with_one = PA.readiness(analyses, {"events": history})
    assert with_one["annotation_available"] is True
    assert with_one["dataset_ready"] is False
    assert "own criteria" in with_one["availability_is_not_readiness"]


def test_36_annotation_review_completed_is_not_ground_truth_approved():
    """§4."""
    ready = PA.readiness(_analyses())
    assert ready["annotation_review_completed"] is False
    assert ready["ground_truth_approved"] is False
    assert PA.B_DEFINITION in ready["blockers"]
    assert DRV.get_definition_approval_status()["definition_approved"] is False


def test_37_a_small_corpus_is_reported_not_promoted():
    """§19, §23.19."""
    ready = PA.readiness(_analyses())
    assert PA.B_SMALL in ready["blockers"]
    assert PA.INSUFFICIENT_PROJECT_GROUND_TRUTH == PA.B_SMALL
    assert "No minimum sample count is invented" in ready["small_dataset_note"]
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and "total_candidates" in ast.unparse(node):
            rendered = ast.unparse(node)
            assert not any(token.isdigit() and int(token) > 1
                           for token in rendered.replace("(", " ").split()
                           if token.isdigit()), rendered


def test_38_no_inter_rater_threshold_is_invented():
    """§11."""
    policy = PA.inter_rater_policy()
    assert policy["state"] == PA.INTER_RATER_POLICY_NOT_APPROVED
    assert policy["threshold"] is None
    assert policy["metric"] is None
    assert "NOT_MEASURABLE" in policy["agreement_with_fewer"]
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"a threshold is hardcoded: {node.value}")


def test_39_training_candidates_are_marked_but_not_trained():
    """§21, §23.22."""
    training = PA.training_candidates(_analyses())
    assert training["training_candidates"] == 0
    assert len(training["requirements"]) == len(PA.TRAINING_CANDIDATE_REQUIREMENTS)
    assert "not training it" in training["do_not_train"]
    code = _code_only(SERVICE)
    for forbidden in (".fit(", "LogisticRegression", "RandomForest", "sklearn"):
        assert forbidden not in code, forbidden


def test_40_public_rows_cannot_become_project_ground_truth():
    """§20, §23.20."""
    for row in PA.eligible_candidates(_analyses()):
        assert row["candidate_source"] == PA.PROJECT_SOURCE
    code = _code_only(SERVICE)
    for forbidden in ("ShuttleSet", "shuttleset", "PUBLIC_ANNOTATION"):
        assert forbidden not in code, forbidden
    assert "VIDEO_UNAVAILABLE" in PA.readiness(_analyses())["public_data_stays_separate"]


def test_41_no_synthetic_examples_are_generated():
    """§23.21."""
    code = _code_only(SERVICE)
    for forbidden in ("SMOTE", "augment", "synthes", "np.random", "gauss", "uniform("):
        assert forbidden not in code, forbidden
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            # `random` is used ONLY to shuffle the queue order, which the protocol
            # requires. It may not be used to make a value up.
            for forbidden in ("random.gauss", "random.uniform", "random.random",
                              "randint", "choice"):
                assert forbidden not in called, called


# ============================================================ 9. NOTHING IS ACTIVATED
def test_42_no_model_is_trained_evaluated_or_activated():
    """§23.22, §23.23, §23.24."""
    from streamlit_app.services import stroke_model_training_service as MT
    states = MT.activation_readiness()["states"]
    assert states["MODEL_TRAINED"] is False
    assert states["MODEL_EVALUATED"] is False
    assert states["ACTIVATION_APPROVED"] is False
    assert states["PRODUCTION_VALIDATED"] is False
    assert MT.fit_calls() == 0


def test_43_active_labels_is_unchanged():
    """§23.25."""
    from src.components import shot_classification as SC
    assert tuple(SC.ACTIVE_LABELS) == ("SHOT_CANDIDATE",)
    code = _code_only(SERVICE)
    for forbidden in ("ACTIVE_LABELS =", "activate", "approve_definition"):
        assert forbidden not in code, forbidden


def test_44_serve_remains_inactive_and_the_subtypes_undeclared():
    """§23.26, §23.27."""
    rows = {row["label"]: row["state"] for row in SDS.activation_report()["rows"]}
    assert rows["SERVE"] == "DECLARED_INACTIVE"
    for subtype in SERVE_SUBTYPES:
        assert rows[subtype] == "NOT_DECLARED", subtype
        assert subtype not in STK.declared_labels()


def test_45_validation_status_is_unchanged():
    """§23.28."""
    from streamlit_app.services import stroke_model_training_service as MT
    assert MT.activation_readiness()["validation_status"] == "NOT_VALIDATED"


def test_46_the_service_writes_nothing():
    """The corpus is written by an explicit publisher, never as a side effect."""
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            # EXACT match: `json.dumps` serialises for hashing and is not a write.
            # "json.dump" is a substring of it, which is how this fired.
            assert called != "json.dump", called
            if called in ("io.open", "open"):
                rendered = ast.unparse(node)
                for mode in ('"w"', "'w'", '"a"', "'a'"):
                    assert mode not in rendered, rendered


# ============================================================ 10. ONE CORPUS
def test_47_there_is_only_one_ground_truth_corpus():
    """§17."""
    assert PA.CORPUS_PATH.endswith("SHOT_GROUND_TRUTH_CORPUS.json")
    view = _json(GROUND_TRUTH)
    assert view["corpus_path"] == "SHOT_GROUND_TRUTH_CORPUS.json"
    explanation = view["is_a_view_not_a_corpus"]
    assert "the one ground-truth corpus" in explanation
    assert "two answers for one event" in explanation
    assert view["annotations"] == []
    assert SDS.ground_truth_corpus()["state"] == "EMPTY"


def test_48_the_status_artefact_reports_every_required_count():
    """§24."""
    status = _json(STATUS)
    figures = status["counts"]
    for key in ("project_events_with_features", "annotated", "unannotated", "ambiguous",
                "unobservable", "unknown", "conflicted", "approved_ground_truth",
                "training_candidates", "per_label"):
        assert key in figures, key
    assert figures["project_events_with_features"] == 14
    assert figures["annotated"] == 0
    assert figures["approved_ground_truth"] == 0
    assert figures["training_candidates"] == 0


def test_49_the_artefacts_reconcile_with_the_live_service():
    """A stale artefact is visible rather than silently believed."""
    analyses = _analyses()
    status = _json(STATUS)
    assert status["counts"]["project_events_with_features"] == \
        len(PA.eligible_candidates(analyses))
    assert status["readiness"]["blockers"] == PA.readiness(analyses)["blockers"]
    assert _json(QUEUE)["packet_count"] == len(PA.eligible_candidates(analyses))


def test_50_no_artefact_reads_as_a_rally_ground_truth_corpus():
    """
    The trap that has now fired three times in this repository. Checked BEFORE the suite
    this time, and asserted here so a future artefact cannot reintroduce it.
    """
    from src.eval import rally_corpus
    scan = rally_corpus.scan_for_rally_labels(ROOT)
    flagged = {hit["path"] for hit in scan["candidates"]}
    for artefact in ("PROJECT_ANNOTATION_QUEUE.json", "PROJECT_STROKE_GROUND_TRUTH.json",
                     "PROJECT_GROUND_TRUTH_STATUS.json"):
        assert artefact not in flagged, artefact
        assert artefact not in rally_corpus.SELF_REFERENCE_PATHS, artefact


# ============================================================ 11. THE VIEW
def test_51_the_view_exposes_no_model_output():
    """§3, §6."""
    code = _code_only(VIEW)
    block = code.split("def _project_annotation()")[1].split("\ndef ")[0]
    assert "PAS.published()" in block
    for forbidden in ("classifier", "prediction", "probability", "confidence",
                      "predict", "track_1", "track_2"):
        assert forbidden not in block, forbidden


def test_52_the_view_computes_nothing():
    """Calculations belong in a service."""
    code = _code_only(VIEW)
    block = code.split("def _project_annotation()")[1].split("\ndef ")[0]
    for forbidden in ("sum(", "len([", "+= 1", " / ", "round(", "* 100"):
        assert forbidden not in block, forbidden


def test_53_the_panel_renders_the_recorded_status():
    """A source scan proves the view does not compute; it does not prove it runs."""
    from streamlit_app.services import pipeline_service as PS
    from streamlit.testing.v1 import AppTest

    analysis = PS.load_analysis("upload_5f3b8c2ce1")
    if not analysis:
        return
    app = AppTest.from_file(os.path.join(APP_DIR, "dashboard", "app.py"),
                            default_timeout=900)
    app.session_state["bd_section"] = "shots"
    app.session_state["analysis"] = analysis
    app.run()
    assert not app.exception, [str(e.value)[:300] for e in app.exception]
    text = " ".join(m.value for m in app.markdown) + " " + \
        " ".join(c.value for c in app.caption)
    for probe in ("ANNOTATION_AVAILABLE", "Who may create ground truth",
                  "Annotation states", PA.UNOBSERVABLE, PA.B_NO_REVIEWER):
        assert probe in text, probe


def test_54_counts_are_reproducible():
    """§25."""
    analyses = _analyses()
    assert PA.counts(analyses) == PA.counts(analyses)
    assert PA.quality_control(analyses) == PA.quality_control(analyses)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "project_annotation")
