"""
Phase 9.5: is the governance system genuinely ready to accept authorised human decisions?

THE ANSWER
    Yes, and the production state is still fully blocked. Both halves matter: a system
    that is ready but open would be a system that decided something on its own, and a
    system that is blocked but not ready would fail on the day a reviewer arrives.

WHAT WAS PROVED BY RUNNING IT
    With ephemeral fixtures — three reviewers, twelve question decisions, seven
    definition approvals, none of it persisted — the governance gate reaches
    `definition_approved: True` with **0 blockers**, and an annotated event reaches
    **12 of 13** ground-truth approval conditions and **11 of 12** training gates.

    The one that does not pass is `INTER_RATER_SATISFIED`, BLOCKED because no agreement
    policy is approved. That is the correct result: §5 requires the missing policy to
    block ground truth, and no threshold is invented to get past it.

THE DEFECT THIS PHASE FOUND
    `stroke_training_set_service.approved_target_labels` looked for a condition key named
    `<LABEL>_definition_approved`, and `get_definition_approval_status` publishes nine
    GENERIC conditions and no per-label ones. It therefore returned an empty tuple
    **unconditionally**, and would have gone on returning it after all seven definitions
    were genuinely approved — the blocker would have read "no approved target class" with
    seven approved definitions sitting on disk. It now reads `definition_states`, the
    per-label accessor. `test_defect` pins both halves.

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
ANNOTATION_SERVICE = os.path.join(APP_DIR, "services",
                                  "project_annotation_service.py")
DATASET_SERVICE = os.path.join(APP_DIR, "services", "stroke_training_set_service.py")
APPROVAL = os.path.join(ROOT, "STROKE_DEFINITION_APPROVAL.json")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")
PROTOCOL = os.path.join(ROOT, "SHOT_ANNOTATION_PROTOCOL.md")
CORPUS = os.path.join(ROOT, "SHOT_GROUND_TRUTH_CORPUS.json")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments stripped."""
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


def _labels():
    return [row["label"] for row in _json(APPROVAL)["labels"]]


def _governance():
    """
    A COMPLETE ephemeral governance fixture: every question resolved, every definition
    approved, three reviewers registered. Held entirely in caller-supplied lists, so the
    real registry, decision history and approval file are never touched.
    """
    roster, decisions, approvals = [], [], []
    first = DRV.register_reviewer("reviewer_fixture_1", "Fixture One",
                                  "BADMINTON_DOMAIN_REVIEWER", "BWF level 2 coach",
                                  store=roster)
    DRV.register_reviewer("reviewer_fixture_2", "Fixture Two",
                          "BADMINTON_DOMAIN_REVIEWER", "national squad player",
                          store=roster)
    approver = DRV.register_reviewer("approver_fixture", "Fixture Approver",
                                     "APPROVING_AUTHORITY", "head of performance",
                                     store=roster)
    DRV.register_reviewer("developer_fixture", "Fixture Developer",
                          "SOFTWARE_DEVELOPER", "implemented the pipeline",
                          store=roster)
    for question in DRV.DEFENCE_QUESTION_IDS:
        DRV.record_decision(question, "APPROVED", DRV.DEFENCE_RULINGS[0],
                            "trajectory is observable from this footage; posture is not",
                            first, history=decisions)
    for record in DRV.questions(decisions):
        if record["status"] not in DRV.RESOLVED_STATUSES:
            DRV.record_decision(record["question_id"], "APPROVED",
                                "resolved by the fixture authority",
                                "fixture rationale for readiness verification",
                                approver, history=decisions)
    for label in _labels():
        DRV.approve_definition(label, "ADOPT_REPOSITORY_WORDING", approver,
                               "the protocol wording is adopted as written",
                               approvals=approvals)
    status = DRV.get_definition_approval_status(history=decisions, approvals=approvals,
                                                registry=roster)
    return roster, decisions, approvals, status


def _annotated(roster, approvals, analyses=None, labels=("SMASH", "SMASH")):
    """One event annotated by two independent fixture reviewers."""
    analyses = analyses or _analyses()
    candidate = PA.eligible_candidates(analyses)[0]
    history = []
    for reviewer, label in zip(("reviewer_fixture_1", "reviewer_fixture_2"), labels):
        PA.record_annotation(candidate, label, reviewer, f"{reviewer} read the window",
                             history=history, roster=roster, analyses=analyses)
    return candidate, history, analyses


# ============================================================ 1. SINGLE SOURCE OF TRUTH
def test_01_each_governance_concept_has_exactly_one_source():
    """§1."""
    sources = {
        "taxonomy": (STK.TAXONOMY_PATH, TAXONOMY),
        "definition approval": (DRV.APPROVAL_PATH
                                if hasattr(DRV, "APPROVAL_PATH") else APPROVAL,
                                APPROVAL),
        "annotation protocol": (PROTOCOL, PROTOCOL),
        "ground-truth corpus": (PA.CORPUS_PATH, CORPUS),
    }
    for name, (declared, expected) in sources.items():
        assert os.path.basename(str(declared)) == os.path.basename(expected), name
        assert os.path.exists(expected), name


def test_02_the_annotation_service_owns_no_second_copy():
    """§1. Every governance answer is delegated, never re-derived."""
    code = _src(ANNOTATION_SERVICE)
    for delegation in ("DRV.reviewers", "DRV.domain_reviewers",
                       "DRV.DOMAIN_DECISION_ROLES",
                       "DRV.get_definition_approval_status", "STK.taxonomy_version",
                       "ANN.annotation_labels"):
        assert delegation in code, delegation
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = [ast.unparse(t) for t in node.targets]
            for banned in ("REVIEWER_ROLES", "DOMAIN_DECISION_ROLES",
                           "DEFENCE_RULINGS", "QUESTION_STATUSES"):
                assert banned not in targets, targets


def test_03_the_taxonomy_is_read_from_one_file():
    """§1."""
    assert STK.taxonomy_version() == _json(TAXONOMY)["taxonomy_version"]
    for service in (ANNOTATION_SERVICE, DATASET_SERVICE):
        assert "SHOT_LABEL_TAXONOMY" not in _src(service), service


# ============================================================ 2. THE BLOCKED STATE
def test_04_every_expected_blocker_is_still_active():
    """§2. Read live, without touching anything."""
    readiness = PA.readiness(_analyses())
    for blocker in (PA.B_NO_REVIEWER, PA.B_NOT_ANNOTATED, PA.B_DEFINITION,
                    PA.B_INTER_RATER, PA.B_SMALL):
        assert blocker in readiness["blockers"], blocker
    assert DRV.reviewers() == []
    assert DRV.get_definition_approval_status()["definition_approved"] is False
    assert len(DRV.get_definition_approval_status()["questions"]["unresolved"]) == 12
    assert PA.inter_rater_policy()["state"] == PA.INTER_RATER_POLICY_NOT_APPROVED


def test_05_the_gate_vocabulary_is_used_correctly():
    """§2. BLOCKED, NOT_CHECKED, NO and NOT_APPLICABLE are not each other."""
    eligibility = PA.training_eligibility(_analyses())
    row = eligibility["rows"][0]
    assert row["gates"]["INTER_RATER_REQUIREMENTS_SATISFIED"] == PA.BLOCKED
    assert row["gates"]["HUMAN_ANNOTATED"] == PA.NO
    assert row["gates"]["APPROVED_LABEL"] == PA.NOT_CHECKED
    assert row["gates"]["CONFLICT_RESOLVED"] == PA.NOT_APPLICABLE
    assert PA.BLOCKED != PA.NO != PA.NOT_CHECKED != PA.NOT_APPLICABLE


# ============================================================ 3. THE POSITIVE PATH
def test_A_domain_reviewer_registration_succeeds_with_a_qualification_basis():
    """§3.A."""
    roster, _, _, _ = _governance()
    eligible = DRV.domain_reviewers(roster)
    assert len(eligible) == 3
    for record in eligible:
        assert record["qualification_basis"]
        assert record["may_decide_domain_questions"] is True
        assert record["registered_at"]


def test_B_a_software_developer_cannot_decide():
    """§3.B."""
    roster, decisions, approvals, _ = _governance()
    developer = next(r for r in roster
                     if r["reviewer_role"] == "SOFTWARE_DEVELOPER")
    assert developer["may_decide_domain_questions"] is False
    for attempt in (lambda: DRV.record_decision("Q3", "APPROVED", "d", "r", developer,
                                                history=[]),
                    lambda: DRV.approve_definition("SMASH", "ADOPT_REPOSITORY_WORDING",
                                                   developer, "r", approvals=[])):
        try:
            attempt()
        except DRV.DomainReviewError as error:
            assert "SOFTWARE_DEVELOPER" in str(error)
        else:                                                # pragma: no cover
            raise AssertionError("a developer must not decide")


def test_C_a_forbidden_authority_cannot_register():
    """§3.C."""
    from src.eval import threshold_authority as TA
    for identity in TA.FORBIDDEN_AUTHORITIES:
        try:
            DRV.register_reviewer(identity, identity, "BADMINTON_DOMAIN_REVIEWER",
                                  "self-declared", store=[])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"{identity!r} must not be registrable")


def test_D_definition_approval_succeeds_only_through_an_authorised_authority():
    """§3.D."""
    roster, decisions, approvals, status = _governance()
    states = {row["label"]: row for row in DRV.definition_states(approvals)}
    assert len(states) == len(_labels())
    for label, row in states.items():
        assert row["approval_status"] == DRV.APPROVED, label
        assert row["approved_definition"], label
        assert row["approval_timestamp"], label
        assert row["approval_rationale"], label
        # The approval names the reviewer by ID and role; the qualification basis lives
        # in the registry and joins by that id. Provenance is complete ACROSS the two
        # records rather than duplicated onto both, which is what keeps them from
        # diverging.
        registered = {r["reviewer_id"]: r for r in roster}
        approval = next(a for a in approvals if a["label"] == label)
        assert approval["approving_reviewer_role"] in DRV.DOMAIN_DECISION_ROLES, label
        assert row["approving_reviewer"] in registered, label
        assert registered[row["approving_reviewer"]]["qualification_basis"], label
        assert registered[row["approving_reviewer"]]["reviewer_role"] ==             approval["approving_reviewer_role"], label
    assert status["conditions"]["all_definitions_approved"] is True


def test_E_questions_resolve_only_through_authorised_roles():
    """§3.E."""
    roster, decisions, approvals, status = _governance()
    records = DRV.questions(decisions)
    assert len(records) == 12
    for record in records:
        assert record["status"] in DRV.RESOLVED_STATUSES, record["question_id"]
        assert record["reviewer_role"] in DRV.DOMAIN_DECISION_ROLES
        assert record["rationale"]
    assert status["conditions"]["all_questions_resolved"] is True


def test_F_the_defence_ruling_takes_one_of_the_named_forms():
    """
    §3.F. A free-text ruling is RECORDED — the history is append-only and auditable —
    but it does not resolve the boundary. The gate requires one of the two named
    rulings, which is the difference between "somebody wrote something" and "the
    boundary is settled".
    """
    roster, _, _, _ = _governance()
    reviewer = DRV.domain_reviewers(roster)[0]
    loose = []
    DRV.record_decision("Q1", "APPROVED", "DEFENCE is whatever looks defensive",
                        "free text", reviewer, history=loose)
    verdict = DRV.defence_ruling(loose)
    assert verdict["resolved"] is False
    assert verdict["ruling"] is None
    assert len(loose) == 1

    named = []
    for question in DRV.DEFENCE_QUESTION_IDS:
        DRV.record_decision(question, "APPROVED", DRV.DEFENCE_RULINGS[0],
                            "trajectory is observable", reviewer, history=named)
    settled = DRV.defence_ruling(named)
    assert settled["resolved"] is True
    assert settled["ruling"] in DRV.DEFENCE_RULINGS
    assert settled["unresolved_questions"] == []
    assert DRV.DEFENCE_QUESTION_IDS == ("Q1", "Q2", "Q10")


def test_GH_first_and_second_independent_annotations_succeed():
    """§3.G, §3.H."""
    roster, _, approvals, _ = _governance()
    candidate, history, analyses = _annotated(roster, approvals)
    assert len(history) == 2
    assert {record["reviewer_id"] for record in history} == {"reviewer_fixture_1",
                                                             "reviewer_fixture_2"}
    for record in history:
        assert record["reviewer_kind"] == ANN.INDEPENDENT_HUMAN
        assert record["annotation_status"] == PA.LABELED
        assert record["feature_fingerprint"]
    assignments = PA.review_assignments(analyses, {"events": history})
    assert assignments["double_annotated_count"] == 1
    assert assignments["second_review_completed"] == 1


def test_IJ_neither_reviewer_can_see_the_other():
    """§3.I, §3.J."""
    roster, _, approvals, _ = _governance()
    candidate, history, analyses = _annotated(roster, approvals)
    corpus = {"events": history}
    packet = PA.second_review_packet(candidate, "reviewer_fixture_1", corpus)
    assert packet == PA.blind_packet(candidate)
    text = json.dumps(packet, ensure_ascii=False)
    for leak in ("reviewer_fixture_1", "reviewer_fixture_2", "read the window",
                 PA.LABELED, "agreement"):
        assert leak not in text, leak
    for reviewer in ("reviewer_fixture_1", "reviewer_fixture_2"):
        permission = PA.may_review(candidate, reviewer, corpus, roster)
        assert permission["permitted"] is False
        for field in ("ground_truth_label", "rationale", "annotation_status"):
            assert field not in permission, field


def test_K_a_disagreement_creates_a_preserved_conflict():
    """§3.K."""
    roster, _, approvals, _ = _governance()
    candidate, history, analyses = _annotated(roster, approvals,
                                              labels=("SMASH", "CLEAR"))
    records = PA.conflict_records(analyses, {"events": history})
    assert len(records) == 1
    assert records[0]["labels"] == ["CLEAR", "SMASH"]
    assert records[0]["conflict_status"] == PA.ADJUDICATION_UNRESOLVED
    assert records[0]["resolution"] is None
    assert len(records[0]["annotations"]) == 2


def test_L_an_unauthorised_adjudicator_cannot_resolve():
    """§3.L."""
    roster, _, approvals, _ = _governance()
    candidate, history, analyses = _annotated(roster, approvals,
                                              labels=("SMASH", "CLEAR"))
    conflict = PA.conflict_records(analyses, {"events": history})[0]
    for adjudicator in ("developer_fixture", "reviewer_fixture_1", "stranger"):
        try:
            PA.adjudicate(conflict, "LABELED", adjudicator, "because",
                          final_label="SMASH", history=[], roster=roster)
        except PA.AnnotationRefused:
            continue
        raise AssertionError(f"{adjudicator} must not adjudicate")


def test_M_an_approving_authority_can_resolve():
    """§3.M."""
    roster, _, approvals, _ = _governance()
    candidate, history, analyses = _annotated(roster, approvals,
                                              labels=("SMASH", "CLEAR"))
    conflict = PA.conflict_records(analyses, {"events": history})[0]
    record = PA.adjudicate(conflict, "LABELED", "approver_fixture",
                           "the trajectory is decisive", final_label="SMASH",
                           history=history, roster=roster)
    assert record["adjudicator_role"] == "APPROVING_AUTHORITY"
    assert record["resolution_status"] == PA.ADJUDICATION_RESOLVED
    assert record["originals_preserved"] is True
    resolved = PA.conflict_records(analyses, {"events": history})
    assert resolved[0]["conflict_status"] == PA.ADJUDICATION_RESOLVED
    assert history[0]["ground_truth_label"] == "SMASH"
    assert history[1]["ground_truth_label"] == "CLEAR"


def test_N_ground_truth_passes_only_after_every_required_gate():
    """
    §3.N. The decisive readiness result: with a complete governance fixture, 12 of 13
    conditions pass and the 13th is BLOCKED by the missing inter-rater policy.
    """
    roster, decisions, approvals, governance = _governance()
    assert governance["definition_approved"] is True
    assert governance["blockers"] == []

    candidate, history, analyses = _annotated(roster, approvals)
    approval = PA.ground_truth_approval(candidate, analyses, {"events": history},
                                        governance)
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    for condition in ("AUTHORIZED_REVIEWER", "VALID_PROTOCOL", "VALID_TAXONOMY",
                      "DEFINITION_APPROVED", "DOMAIN_QUESTIONS_RESOLVED",
                      "HUMAN_ANNOTATION_EXISTS", "SUPPORTED_LABEL_OR_STATE",
                      "NO_UNRESOLVED_CONFLICT", "COMPLETE_PROVENANCE",
                      "NO_CLASSIFIER_LEAKAGE", "STABLE_FEATURE_IDENTITY"):
        assert values[condition] == PA.YES, condition
    assert values["ADJUDICATION_WHERE_REQUIRED"] == PA.NOT_APPLICABLE
    assert values["INTER_RATER_SATISFIED"] == PA.BLOCKED
    assert approval["unmet"] == ["INTER_RATER_SATISFIED"]
    assert approval["approved"] is False


def test_N2_the_training_gates_reach_eleven_of_twelve():
    """§3.N, §5. The only outstanding gate is the unapproved agreement policy."""
    roster, decisions, approvals, governance = _governance()
    candidate, history, analyses = _annotated(roster, approvals)
    eligibility = PA.training_eligibility(analyses, {"events": history}, governance,
                                          approvals)
    row = next(r for r in eligibility["rows"]
               if r["event_id"] == candidate["event_id"])
    for gate in ("EVENT_VALID", "FEATURE_SCHEMA_COMPATIBLE", "HUMAN_ANNOTATED",
                 "APPROVED_LABEL", "DEFINITION_APPROVED", "DOMAIN_QUESTIONS_RESOLVED",
                 "REVIEWER_AUTHORIZED"):
        assert row["gates"][gate] == PA.YES, gate
    assert row["gates"]["CONFLICT_RESOLVED"] == PA.NOT_APPLICABLE
    assert row["gates"]["INTER_RATER_REQUIREMENTS_SATISFIED"] == PA.BLOCKED
    assert row["first_failing_gate"] == "INTER_RATER_REQUIREMENTS_SATISFIED"
    assert row["training_eligible"] is False


# ============================================================ THE DEFECT THIS FOUND
def test_defect_approved_target_labels_is_reachable():
    """
    `approved_target_labels` looked for a condition key that is never published, so it
    returned an empty tuple UNCONDITIONALLY — including after every definition was
    genuinely approved. Both halves are pinned: empty when nothing is approved, and the
    full set when everything is.
    """
    assert TS.approved_target_labels()["approved_target_labels"] == []
    _, _, approvals, _ = _governance()
    approved = TS.approved_target_labels(approvals)["approved_target_labels"]
    assert set(approved) == set(_labels())
    assert "definition_states" in TS.approved_target_labels()["approval_source"]
    status = DRV.get_definition_approval_status()
    assert not [key for key in status["conditions"] if "_definition_approved" in key]


# ============================================================ 4. THE 2:1 RULE
def test_the_two_to_one_split_resolves_nothing():
    """§4."""
    roster, _, approvals, _ = _governance()
    candidate, history, analyses = _annotated(roster, approvals,
                                              labels=("SMASH", "CLEAR"))
    PA.record_annotation(candidate, "SMASH", "approver_fixture", "agrees with the first",
                         history=history, roster=roster, analyses=analyses)
    records = PA.conflict_records(analyses, {"events": history})
    assert records[0]["conflict_status"] == PA.ADJUDICATION_UNRESOLVED
    assert records[0]["resolution"] is None
    assert records[0]["automatic_resolution"] == "REFUSED"
    # `conflicts()` names majority vote in its docstring precisely to refuse it, so the
    # scan runs on code with prose stripped.
    code = _code_only(ANNOTATION_SERVICE)
    for forbidden in ("majority", "most_common", "Counter(", "argmax"):
        assert forbidden not in code, forbidden


# ============================================================ 5. INTER-RATER POLICY
def test_the_missing_policy_blocks_ground_truth_and_training():
    """§5."""
    policy = PA.inter_rater_policy()
    assert policy["state"] == PA.INTER_RATER_POLICY_NOT_APPROVED
    assert policy["threshold"] is None
    assert policy["metric"] is None
    roster, decisions, approvals, governance = _governance()
    candidate, history, analyses = _annotated(roster, approvals)
    approval = PA.ground_truth_approval(candidate, analyses, {"events": history},
                                        governance)
    assert approval["approved"] is False
    assert "INTER_RATER_SATISFIED" in approval["unmet"]
    eligibility = PA.training_eligibility(analyses, {"events": history}, governance,
                                          approvals)
    assert eligibility["training_eligible"] == 0


def test_no_agreement_threshold_is_hardcoded():
    """§5."""
    tree = ast.parse(_src(ANNOTATION_SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"a threshold is hardcoded: {node.value}")
    agreement = PA.inter_rater_agreement(_analyses())
    assert agreement["kappa"] is None
    assert agreement["policy_threshold"] is None


# ============================================================ 6. THE BLIND PACKET
def test_the_blind_packet_is_still_blind():
    """§6."""
    for candidate in PA.eligible_candidates(_analyses()):
        packet = PA.blind_packet(candidate)
        verdict = PA.verify_packet(packet)
        assert verdict["safe"] is True, candidate["event_id"]
        text = json.dumps(packet, ensure_ascii=False)
        for name in SDS.FEATURE_SCHEMA:
            assert name not in text, name
        for token in ("prediction", "probability", "confidence", "classifier",
                      "availability", "partition"):
            assert token not in text.lower(), token


def test_packet_identifiers_and_paths_encode_no_class():
    """§6, §7 of Phase 9."""
    for candidate in PA.eligible_candidates(_analyses()):
        identifier = PA.packet_id(candidate["analysis_id"], candidate["event_id"])
        lowered = identifier.lower()
        for label in list(ANN.annotation_labels()) + list(STK.declared_labels()):
            assert label.lower() not in lowered, label
        for token in ("forehand", "backhand", "clear", "smash", "drop", "lift", "net"):
            assert token not in lowered, token
    queue = _json(os.path.join(ROOT, "PROJECT_ANNOTATION_QUEUE.json"))
    for packet in queue["packets"]:
        text = json.dumps(packet, ensure_ascii=False)
        for token in ("Backhand", "Forehand", ".mp4", "outputs\\\\", "outputs/"):
            assert token not in text, token


# ============================================================ 7. FEATURE IMMUTABILITY
def test_the_fingerprint_round_trip_and_the_mutation_negative():
    """§7."""
    roster, decisions, approvals, governance = _governance()
    candidate, history, analyses = _annotated(roster, approvals)
    for record in history:
        assert record["feature_fingerprint"]
        check = PA.verify_feature_immutability(candidate,
                                               record["feature_fingerprint"], analyses)
        assert check["state"] == "MATCHES"

    mutated = list(history)
    mutated[-1] = dict(mutated[-1], feature_fingerprint="0" * 32)
    approval = PA.ground_truth_approval(candidate, analyses, {"events": mutated},
                                        governance)
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    assert values["STABLE_FEATURE_IDENTITY"] == PA.NO
    assert approval["approved"] is False
    eligibility = PA.training_eligibility(analyses, {"events": mutated}, governance,
                                          approvals)
    row = next(r for r in eligibility["rows"]
               if r["event_id"] == candidate["event_id"])
    assert row["gates"]["GROUND_TRUTH_APPROVED"] == PA.NO
    assert row["training_eligible"] is False
    assert PA.FEATURE_VECTOR_MUTATED == "FEATURE_VECTOR_MUTATED"


# ============================================================ 8. GROUND-TRUTH SEPARATION
def test_ground_truth_and_classifier_fields_stay_apart():
    """§8."""
    roster, _, approvals, _ = _governance()
    _, history, _ = _annotated(roster, approvals)
    for record in history:
        assert record["ground_truth_label"] == "SMASH"
        assert record["classification_label"] is None
        assert record["prediction_probability"] is None
        assert "confidence" not in record
        assert record["ground_truth_source"] == PA.GROUND_TRUTH_SOURCE
        assert "SMASH" not in str(record["rationale"])
    assert PA.GROUND_TRUTH_FIELDS == ("ground_truth_label", "classification_label",
                                      "prediction_probability")


# ============================================================ 9. PROTOCOL IDENTIFIERS
def test_both_protocol_identifiers_agree_with_their_sources():
    """§9. Permanent regression."""
    roster, _, approvals, _ = _governance()
    _, history, _ = _annotated(roster, approvals)
    corpus_version = _json(CORPUS)["protocol_version"]
    specification_version = ANN.specification().get("protocol_version")
    assert corpus_version != specification_version
    for record in history:
        assert record["protocol_version"] == corpus_version
        assert record["label_specification_protocol_version"] == specification_version
        assert record["label_specification_version"] == \
            ANN.specification().get("specification_version")
        assert record["taxonomy_version"] == _json(TAXONOMY)["taxonomy_version"]
    assert PA.annotation_protocol_version() == corpus_version


# ============================================================ 10. APPEND-ONLY
def test_every_record_type_is_append_only():
    """§10. Registration, approval, decision, annotation and adjudication."""
    roster, decisions, approvals, _ = _governance()
    for store in (roster, decisions, approvals):
        assert len(store) > 1
    # A second decision on the same question is a new record, not an overwrite.
    before = len(decisions)
    reviewer = DRV.domain_reviewers(roster)[0]
    DRV.record_decision("Q1", "APPROVED", DRV.DEFENCE_RULINGS[1],
                        "revised after further review", reviewer, history=decisions)
    assert len(decisions) == before + 1
    assert decisions[0]["question_id"] == "Q1"
    assert decisions[0]["decision"] == DRV.DEFENCE_RULINGS[0]
    assert DRV.current_decisions(decisions)["Q1"]["decision"] == DRV.DEFENCE_RULINGS[1]

    # A second approval of the same label likewise.
    before = len(approvals)
    DRV.approve_definition("SMASH", "SUPPLY_NEW_WORDING", DRV.domain_reviewers(roster)[0],
                           "reworded after review", wording="A steeply struck overhead.",
                           approvals=approvals)
    assert len(approvals) == before + 1
    assert approvals[0]["label"] == "SMASH"

    candidate, history, analyses = _annotated(roster, approvals)
    original = list(history)
    conflict_history = list(history)
    PA.record_annotation(candidate, "CLEAR", "approver_fixture", "a third opinion",
                         history=conflict_history, roster=roster, analyses=analyses)
    assert conflict_history[:len(original)] == original


def test_a_governance_revision_preserves_its_predecessor():
    """§10."""
    roster, _, _, _ = _governance()
    reviewer = DRV.domain_reviewers(roster)[0]
    history = []
    first = PA.governance_revision(None, "an initial ruling", reviewer, "first pass",
                                   history=history)
    second = PA.governance_revision(first, "a revised ruling", reviewer, "second pass",
                                    history=history)
    assert len(history) == 2
    assert history[0] is first
    assert second["previous_decision"] == first
    assert second["supersedes"] == first["revision_id"]


# ============================================================ 11. DYNAMIC COUNTS
def test_counts_follow_the_corpus():
    """§11."""
    analyses = _analyses()
    full = len(PA.eligible_candidates(analyses))
    assert full > 1
    assert PA.eligible_candidates({}) == []
    assert PA.quality_control({})["project_events_with_features"] == 0
    assert PA.training_eligibility({})["rows"] == []
    subset = {key: analyses[key] for key in list(analyses)[:1]}
    assert len(PA.eligible_candidates(subset)) < full


def test_no_corpus_count_is_hardcoded():
    """§11."""
    for service in (ANNOTATION_SERVICE, DATASET_SERVICE):
        tree = ast.parse(_src(service))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value in (14, 48, 18, 39):
                raise AssertionError(f"{service}: hardcoded {node.value}")


# ============================================================ 12. TRAINING IMPOSSIBLE
def test_nothing_in_this_phase_can_train():
    """§12."""
    before = MT.fit_calls()
    roster, decisions, approvals, governance = _governance()
    candidate, history, analyses = _annotated(roster, approvals)
    PA.ground_truth_approval(candidate, analyses, {"events": history}, governance)
    PA.training_eligibility(analyses, {"events": history}, governance, approvals)
    PA.inter_rater_agreement(analyses, {"events": history})
    assert MT.fit_calls() == before == 0
    assert MT.training_gate()["training_permitted"] is False
    states = MT.activation_readiness()["states"]
    for gate in ("MODEL_TRAINED", "MODEL_EVALUATED", "ACTIVATION_APPROVED",
                 "PRODUCTION_VALIDATED"):
        assert states[gate] is False, gate


def test_the_dataset_freeze_is_not_advanced():
    """§12."""
    freeze = _json(os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json"))
    assert freeze["training_permitted"] is False
    assert freeze["training_eligible_rows"] == 0
    assert freeze["dataset_ready"] is False
    assert MT.manifest_consistency()["consistent"] is True


# ============================================================ THE REAL STATE
def test_no_fixture_reached_the_real_stores():
    """
    The critical rule. Every fixture above lives in a caller-supplied list, and this
    asserts the production registry, approval file and question registry are untouched.
    """
    _governance()
    _annotated(*_governance()[:1], _governance()[2])
    assert DRV.reviewers() == []
    assert DRV.domain_reviewers() == []
    status = DRV.get_definition_approval_status()
    assert status["definition_approved"] is False
    assert len(status["questions"]["unresolved"]) == 12
    assert len(status["questions"]["resolved"]) == 0
    assert _json(APPROVAL)["definition_approved"] is False
    for row in _json(APPROVAL)["labels"]:
        assert row.get("approval_status") != "APPROVED", row["label"]
        assert not row.get("approved_definition"), row["label"]
    assert SDS.ground_truth_corpus()["state"] == "EMPTY"
    assert PA.quality_control(_analyses())["annotated"] == 0
    assert PA.readiness(_analyses())["annotation_available"] is False


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "governance_readiness")
