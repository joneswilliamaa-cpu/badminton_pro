"""
Domain review and taxonomy approval: who may decide, what they decided, and what blocks.

THE OUTCOME THIS PHASE PRODUCED
    Twelve questions loaded from the specification, an append-only decision history, a
    five-role reviewer register, and one gate that answers DEFINITION_APPROVED with 21
    exact blockers. Nothing was approved, because no domain reviewer is registered.

WHAT THE TESTS GUARD
    That the gate cannot pass without an actual reviewer, that repository prose never
    becomes an approved definition by being copied, that a revision never erases what it
    revised, that DEFENCE cannot be bypassed, and that taxonomy approval — even if it
    passed — moves no activation state.

    They also guard the positive path: an explicit reviewer decision MUST be able to
    change state, or the gate is a wall rather than a gate.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import domain_review_service as DRV               # noqa: E402
from streamlit_app.services import shuttleset_service as SSET                 # noqa: E402
from streamlit_app.services import stroke_annotation_service as ANN           # noqa: E402
from streamlit_app.services import stroke_dataset_service as DS               # noqa: E402
from streamlit_app.services import stroke_service as STK                      # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
SERVICE = os.path.join(SERVICES, "domain_review_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
SPEC = os.path.join(ROOT, "STROKE_LABEL_SPECIFICATION.json")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")
PROTOCOL = os.path.join(ROOT, "SHOT_ANNOTATION_PROTOCOL.md")
QUESTIONS = os.path.join(ROOT, "DOMAIN_REVIEW_QUESTIONS.json")
REVIEW = os.path.join(ROOT, "TAXONOMY_DOMAIN_REVIEW.json")
APPROVAL = os.path.join(ROOT, "STROKE_DEFINITION_APPROVAL.json")

TARGETS = ("SMASH", "CLEAR", "DROP", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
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


def _expert(store=None):
    return DRV.register_reviewer(
        "coach_test", "A Coach", DRV.BADMINTON_DOMAIN_REVIEWER,
        "stated by the project owner", store if store is not None else [])


def _developer(store=None):
    return DRV.register_reviewer(
        "dev_test", "A Developer", DRV.SOFTWARE_DEVELOPER, "wrote the pipeline",
        store if store is not None else [])


def _resolve_all(reviewer, history):
    """Every question resolved by one reviewer, for the positive-path tests."""
    for row in DRV.questions():
        decision = (DRV.DEFENCE_SECOND_AXIS if row["question_id"] == "Q2"
                    else f"ruling for {row['question_id']}")
        DRV.record_decision(row["question_id"], DRV.APPROVED, decision,
                            "stated rationale", reviewer, history)
    return history


def _approve_all(reviewer, approvals):
    for label in ANN.stroke_labels():
        DRV.approve_definition(label, DRV.ADOPT_REPOSITORY_WORDING, reviewer,
                               "adopted verbatim after review", approvals=approvals)
    return approvals


# ============================================================ 1. THE QUESTIONS
def test_01_the_twelve_questions_are_loaded_not_invented():
    """§3. There is no second list of questions in the service."""
    spec_ids = [q["id"] for q in _json(SPEC)["open_questions"]]
    review_ids = [q["question_id"] for q in DRV.questions()]
    assert review_ids == spec_ids
    assert len(review_ids) == 12
    code = _code_only(SERVICE)
    for question_id in spec_ids:
        # Q1/Q2/Q10 appear as the DEFENCE tuple, which is a boundary declaration and not
        # a question list; no question TEXT may be written into the module.
        assert "What exactly qualifies" not in code, question_id


def test_02_each_record_carries_the_required_review_fields():
    for row in DRV.questions():
        for field in ("question_id", "question", "affected_labels", "source_file",
                      "source_section", "status", "decision", "rationale",
                      "reviewer_id", "reviewer_role", "reviewed_at"):
            assert field in row, field
        assert row["source_file"] == "STROKE_LABEL_SPECIFICATION.json"


def test_03_every_question_is_open_and_undecided():
    for row in DRV.questions():
        assert row["status"] == DRV.OPEN, row["question_id"]
        assert row["decision"] is None
        assert row["reviewer_id"] is None
        assert row["reviewed_at"] is None


def test_04_the_status_vocabulary_is_the_one_the_brief_names():
    assert set(DRV.QUESTION_STATUSES) == {"OPEN", "APPROVED", "REJECTED",
                                          "NEEDS_REVISION"}
    # NEEDS_REVISION is an outcome that does NOT resolve. Somebody looked and asked for
    # more, which is not the same as a ruling.
    assert DRV.NEEDS_REVISION not in DRV.RESOLVED_STATUSES
    assert set(DRV.RESOLVED_STATUSES) == {"APPROVED", "REJECTED"}


def test_05_a_question_the_specification_lacks_cannot_be_decided():
    try:
        DRV.record_decision("Q99", DRV.APPROVED, "d", "r", _expert(), [])
    except DRV.DomainReviewError as error:
        assert "not a question" in str(error)
        return
    raise AssertionError("a decision was recorded about a question nobody asked")


# ============================================================ 2. REVIEWERS
def test_06_the_five_roles_are_declared_and_distinct():
    """§4."""
    assert set(DRV.REVIEWER_ROLES) == {
        "REPOSITORY_AUTHOR", "SOFTWARE_DEVELOPER", "ANNOTATION_REVIEWER",
        "BADMINTON_DOMAIN_REVIEWER", "APPROVING_AUTHORITY"}
    meanings = [DRV.ROLE_MEANING[r] for r in DRV.REVIEWER_ROLES]
    assert len(set(meanings)) == len(meanings)


def test_07_a_software_developer_is_not_a_domain_authority():
    """The confusion §4 exists to prevent."""
    assert DRV.SOFTWARE_DEVELOPER not in DRV.DOMAIN_DECISION_ROLES
    assert DRV.REPOSITORY_AUTHOR not in DRV.DOMAIN_DECISION_ROLES
    assert DRV.ANNOTATION_REVIEWER not in DRV.DOMAIN_DECISION_ROLES
    assert set(DRV.DOMAIN_DECISION_ROLES) == {"BADMINTON_DOMAIN_REVIEWER",
                                              "APPROVING_AUTHORITY"}


def test_08_a_developer_cannot_resolve_a_domain_question():
    try:
        DRV.record_decision("Q7", DRV.APPROVED, "d", "r", _developer(), [])
    except DRV.DomainReviewError as error:
        assert "may not resolve" in str(error)
        return
    raise AssertionError("a software developer resolved a domain question")


def test_09_a_reviewer_needs_a_stated_qualification_basis():
    """§4. Nothing infers it; a role string is not a credential."""
    for basis in ("", "   ", None):
        try:
            DRV.register_reviewer("x", "X", DRV.BADMINTON_DOMAIN_REVIEWER, basis, [])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"registered with qualification_basis={basis!r}")


def test_10_this_process_cannot_register_itself_as_the_authority():
    """
    The service reports the absence of an authority. It must not be able to supply one.
    The refused identities come from threshold_authority, imported rather than re-typed.
    """
    code = _code_only(SERVICE)
    assert "FORBIDDEN_AUTHORITIES" in code
    for banned in ("claude", "assistant", "model", "system", "qwen"):
        try:
            DRV.register_reviewer(banned, banned, DRV.APPROVING_AUTHORITY, "basis", [])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"{banned!r} was registered as an authority")


def test_11_no_reviewer_is_registered_on_this_build():
    assert DRV.reviewers() == []
    assert DRV.domain_reviewers() == []


def test_12_a_duplicate_reviewer_id_is_refused():
    store = []
    _expert(store)
    try:
        _expert(store)
    except DRV.DomainReviewError:
        return
    raise AssertionError("a reviewer id was registered twice")


# ============================================================ 3. DECISIONS
def test_13_a_decision_requires_a_rationale():
    """An unexplained ruling cannot be reviewed, disagreed with, or revised on a basis."""
    for rationale in ("", "  ", None):
        try:
            DRV.record_decision("Q7", DRV.APPROVED, "d", rationale, _expert(), [])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"a decision was recorded with rationale={rationale!r}")


def test_14_open_is_not_a_decision():
    try:
        DRV.record_decision("Q7", DRV.OPEN, "d", "r", _expert(), [])
    except DRV.DomainReviewError as error:
        assert "absence of a decision" in str(error)
        return
    raise AssertionError("OPEN was recorded as a decision")


def test_15_an_explicit_reviewer_decision_changes_the_state():
    """
    §18.7. The gate must be a gate, not a wall: a real decision has to move it, or the
    whole mechanism is decoration.
    """
    store, history = [], []
    expert = _expert(store)
    before = DRV.get_definition_approval_status(history, [], store)
    assert any("Q7 remains OPEN" in b for b in before["blockers"])

    DRV.record_decision("Q7", DRV.APPROVED, "PUSH is its own class",
                        "stated rationale", expert, history)
    after = DRV.get_definition_approval_status(history, [], store)
    assert not any("Q7 remains OPEN" in b for b in after["blockers"])
    assert len(after["blockers"]) < len(before["blockers"])


def test_16_the_history_is_append_only():
    """§18.8, §18.9. A revision adds; it never erases."""
    store, history = [], []
    expert = _expert(store)
    first = DRV.record_decision("Q7", DRV.APPROVED, "PUSH is its own class",
                                "first reading", expert, history)
    second = DRV.record_decision("Q7", DRV.APPROVED, "PUSH maps to NET_SHOT",
                                 "revised after video review", expert, history)
    rows = DRV.get_decision_history(history, "Q7")
    assert len(rows) == 2
    assert rows[0]["decision"] == "PUSH is its own class"
    assert rows[0] == first
    assert second["revision"] == 2
    assert second["supersedes"] == first["decision_digest"]
    assert DRV.current_decisions(history)["Q7"]["decision"] == "PUSH maps to NET_SHOT"


def test_17_no_code_path_deletes_or_overwrites_a_decision():
    # Scoped to the functions that touch a store. `sys.path.insert(0, ROOT)` at module
    # level is import setup, and banning `insert` outright flagged it.
    tree = ast.parse(_src(SERVICE))
    writers = [n for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef)
               and n.name in ("record_decision", "approve_definition",
                              "register_reviewer", "get_decision_history",
                              "current_decisions")]
    assert len(writers) == 5
    for function in writers:
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("remove", "pop", "clear", "insert",
                                              "__delitem__"), (
                    function.name, ast.unparse(node))
            assert not isinstance(node, ast.Delete), function.name


def test_18_every_decision_carries_reviewer_provenance():
    store, history = [], []
    expert = _expert(store)
    entry = DRV.record_decision("Q7", DRV.APPROVED, "d", "r", expert, history)
    for field in ("reviewer_id", "reviewer_role", "reviewed_at",
                  "specification_version", "decision_digest"):
        assert entry[field], field


def test_19_decision_digests_are_deterministic():
    """§18.24. The same content digests the same way, twice."""
    store = []
    expert = _expert(store)
    entry = DRV.record_decision("Q7", DRV.APPROVED, "d", "r", expert, [])
    fields = {k: v for k, v in entry.items() if k != "decision_digest"}
    assert DRV._digest(fields) == entry["decision_digest"]
    assert DRV._digest(fields) == DRV._digest(dict(fields))


# ============================================================ 4. DEFINITIONS
def test_20_repository_definition_and_approved_definition_are_separate_fields():
    """§7."""
    for row in DRV.definition_states():
        assert "repository_definition" in row
        assert "approved_definition" in row
        assert row["approved_definition"] is None, row["label"]
        assert row["approval_status"] == DRV.PENDING, row["label"]
        assert row["approving_reviewer"] is None


def test_21_repository_prose_does_not_become_approved_by_being_present():
    """§18.6. The failure this whole phase exists to prevent."""
    protocol = _src(PROTOCOL)
    for row in DRV.definition_states():
        if row["repository_definition"]:
            # It IS in the protocol — that is what makes it provenance...
            assert row["repository_definition"] in protocol, row["label"]
        # ...and it is NOT approved.
        assert row["approved_definition"] is None, row["label"]


def test_22_the_provenance_strings_stay_traceable_to_their_source():
    """§18.20."""
    taxonomy = _json(TAXONOMY)
    protocol = _src(PROTOCOL)
    for row in DRV.definition_states():
        assert row["repository_definition_source"]["file"] == \
            "SHOT_ANNOTATION_PROTOCOL.md"
        assert row["repository_gloss_source"]["file"] == "SHOT_LABEL_TAXONOMY.json"
        assert row["repository_gloss"] == \
            taxonomy["labels"][row["label"]]["definition"], row["label"]
        if row["distinguishing_test"]:
            assert row["distinguishing_test"] in protocol, row["label"]


def test_23_adopting_the_repository_wording_is_an_explicit_decision():
    """
    §7. Verbatim adoption is permitted — and it is a recorded approval with a name and a
    timestamp, not a copy.
    """
    store, approvals = [], []
    expert = _expert(store)
    record = DRV.approve_definition("SMASH", DRV.ADOPT_REPOSITORY_WORDING, expert,
                                    "matches coaching practice", approvals=approvals)
    assert record["approved_definition"] in _src(PROTOCOL)
    assert record["approving_reviewer"] == "coach_test"
    assert record["approval_timestamp"]
    assert record["approval_rationale"]
    states = {r["label"]: r for r in DRV.definition_states(approvals)}
    assert states["SMASH"]["approval_status"] == DRV.APPROVED
    assert states["CLEAR"]["approval_status"] == DRV.PENDING


def test_24_a_developer_cannot_approve_a_definition():
    try:
        DRV.approve_definition("SMASH", DRV.ADOPT_REPOSITORY_WORDING, _developer(),
                               "r", approvals=[])
    except DRV.DomainReviewError as error:
        assert "may not approve" in str(error)
        return
    raise AssertionError("a software developer approved a definition")


def test_25_supplying_wording_requires_the_wording():
    for wording in ("", "   ", None):
        try:
            DRV.approve_definition("SMASH", DRV.SUPPLY_NEW_WORDING, _expert(), "r",
                                   wording=wording, approvals=[])
        except DRV.DomainReviewError:
            continue
        raise AssertionError(f"approved with wording={wording!r}")


# ============================================================ 5. THE DEFENCE GATE
def test_26_defence_is_unresolved_and_blocks_approval():
    """§6, §18.2."""
    gate = DRV.get_definition_approval_status()
    assert "DEFENCE boundary remains unresolved" in gate["blockers"]
    assert gate["defence"]["resolved"] is False
    assert gate["defence"]["ruling"] is None


def test_27_the_defence_ruling_must_name_one_of_the_protocols_two_resolutions():
    """
    §6, §18.21. A free-text ruling would let the boundary look settled while reviewers
    still split — which is the specification defect the protocol named.
    """
    store, history = [], []
    expert = _expert(store)
    for question_id in DRV.DEFENCE_QUESTION_IDS:
        DRV.record_decision(question_id, DRV.APPROVED, "defence is about pressure",
                            "free text", expert, history)
    assert DRV.defence_ruling(history)["resolved"] is False

    DRV.record_decision("Q2", DRV.APPROVED, DRV.DEFENCE_SECOND_AXIS,
                        "annotate defence on its own axis", expert, history)
    assert DRV.defence_ruling(history)["resolved"] is True


def test_28_defence_cannot_be_inferred_from_anything():
    """§6. No feature, model, mapping or heuristic may supply the ruling."""
    ruling = DRV.defence_ruling()
    assert "model prediction" in ruling["never_inferred_from"]
    assert "ShuttleSet" in ruling["never_inferred_from"]
    # THE MODULE MUST NAME WHAT IT REFUSES. `never_inferred_from` says "model
    # prediction" precisely so a reader knows the ruling cannot come from one, and a
    # substring scan flags the refusal. Checked on the AST instead: nothing is imported
    # from a model or feature layer, and no such call is made.
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", "") or ""]
            for name in names:
                for forbidden in ("shot_features", "shot_classification", "llm_service",
                                  "shuttleset_service", "shot_event_service"):
                    assert forbidden not in name, ast.unparse(node)
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            for forbidden in ("predict", "classify", "target_label", "similarity"):
                assert forbidden not in called, called


def test_29_all_three_defence_questions_must_resolve():
    store, history = [], []
    expert = _expert(store)
    DRV.record_decision("Q2", DRV.APPROVED, DRV.DEFENCE_SECOND_AXIS, "r", expert,
                        history)
    ruling = DRV.defence_ruling(history)
    assert ruling["resolved"] is False
    assert set(ruling["unresolved_questions"]) == {"Q1", "Q10"}


# ============================================================ 6. THE GATE
def test_30_definition_approval_is_no_with_exact_blockers():
    """§8, §21. Never a generic 'not ready'."""
    gate = DRV.get_definition_approval_status()
    assert gate["definition_approved"] is False
    assert len(gate["blockers"]) == 21
    assert "Q1 remains OPEN" in gate["blockers"]
    assert "SMASH definition has no approved domain decision" in gate["blockers"]
    assert "DEFENCE boundary remains unresolved" in gate["blockers"]
    for blocker in gate["blockers"]:
        assert "not ready" not in blocker.lower()


def test_31_all_nine_conditions_are_reported_separately():
    conditions = DRV.get_definition_approval_status()["conditions"]
    assert len(conditions) == 9
    # Four hold today; the five that do not are exactly the blockers above.
    assert conditions["annotation_semantics_finalised"] is True
    assert conditions["ambiguous_unobservable_separate"] is True
    assert conditions["protocol_versioned"] is True
    assert conditions["internally_consistent"] is True
    assert conditions["all_questions_resolved"] is False
    assert conditions["all_definitions_approved"] is False
    assert conditions["defence_resolved"] is False
    assert conditions["reviewers_registered"] is False


def test_32_a_missing_reviewer_blocks_approval():
    """§18.3."""
    gate = DRV.get_definition_approval_status([], [], [])
    assert gate["definition_approved"] is False
    assert any("no reviewer with role" in b for b in gate["blockers"])


def test_33_a_decision_by_an_unregistered_reviewer_is_internally_inconsistent():
    """§8.9, §18.4."""
    ghost = {"reviewer_id": "ghost", "reviewer_role": DRV.BADMINTON_DOMAIN_REVIEWER}
    history = []
    DRV.record_decision("Q7", DRV.APPROVED, "d", "r", ghost, history)
    gate = DRV.get_definition_approval_status(history, [], [])
    assert any("unregistered reviewer" in b for b in gate["blockers"])
    assert gate["conditions"]["internally_consistent"] is False


def test_34_partial_approval_is_not_full_approval():
    """§18.22."""
    store, history, approvals = [], [], []
    expert = _expert(store)
    _resolve_all(expert, history)
    DRV.approve_definition("SMASH", DRV.ADOPT_REPOSITORY_WORDING, expert, "r",
                           approvals=approvals)
    gate = DRV.get_definition_approval_status(history, approvals, store)
    assert gate["definition_approved"] is False
    assert any("CLEAR definition" in b for b in gate["blockers"])
    taxonomy = DRV.get_taxonomy_approval_status(history, approvals, store)
    assert taxonomy["approved"] is False
    assert taxonomy["approved_labels"] == ["SMASH"]
    assert set(taxonomy["pending_labels"]) == set(TARGETS) - {"SMASH"}


def test_35_the_gate_passes_only_when_every_condition_holds():
    """
    The positive path end to end. If this cannot pass, the gate is unfalsifiable and the
    NO it returns today means nothing.
    """
    store, history, approvals = [], [], []
    expert = _expert(store)
    _resolve_all(expert, history)
    _approve_all(expert, approvals)
    gate = DRV.get_definition_approval_status(history, approvals, store)
    assert gate["blockers"] == [], gate["blockers"]
    assert gate["definition_approved"] is True
    assert all(gate["conditions"].values())


def test_36_approval_requires_a_versioned_protocol():
    """§18.23."""
    version = DRV.protocol_version()
    assert version["version"] == "shot_annotation/1"
    taxonomy = DRV.get_taxonomy_approval_status()
    assert taxonomy["annotation_protocol_version"] == "shot_annotation/1"
    assert taxonomy["taxonomy_version"] == "shot_taxonomy/1"
    assert taxonomy["specification_version"] == "stroke_label_specification/1"


# ============================================================ 7. AMBIGUOUS / UNOBSERVABLE
def test_37_the_two_states_stay_separate_with_different_remedies():
    """§9, §18.10."""
    semantics = DRV.annotation_semantics()
    assert semantics["states_separate"] is True
    assert set(semantics["unclear_reasons"]) == {"AMBIGUOUS", "UNOBSERVABLE"}
    remedies = semantics["remedies"]
    assert remedies["AMBIGUOUS"] != remedies["UNOBSERVABLE"]
    assert "ruling" in remedies["AMBIGUOUS"]
    assert "footage" in remedies["UNOBSERVABLE"]


def test_38_model_confidence_never_decides_which_state_applies():
    semantics = DRV.annotation_semantics()
    assert "No model score decides it" in semantics["never_from_model_confidence"]
    # `never_from_model_confidence` names confidence in order to refuse it. The ban is
    # on READING one: no attribute or subscript of that name is ever fetched.
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            assert node.attr not in ("confidence", "score", "probability"), \
                ast.unparse(node)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "get" and node.args \
                and isinstance(node.args[0], ast.Constant):
            assert node.args[0].value not in ("confidence", "score", "probability"), \
                ast.unparse(node)


# ============================================================ 8. NOTHING ACTIVATED
def test_39_taxonomy_approval_moves_no_activation_state():
    """
    §13, §18.13. Even with the gate fully passed, every other state stays false. The two
    gates are separate and this one grants nothing to the classifier.
    """
    store, history, approvals = [], [], []
    expert = _expert(store)
    _resolve_all(expert, history)
    _approve_all(expert, approvals)
    assert DRV.get_definition_approval_status(history, approvals, store)[
        "definition_approved"] is True

    states = DRV.pipeline_states(history, approvals, store)["states"]
    assert states[ANN.DEFINITION_APPROVED] is True
    for state in ("ANNOTATION_AVAILABLE", "DATASET_READY", "MODEL_TRAINED",
                  "MODEL_EVALUATED", "ACTIVATION_APPROVED", "PRODUCTION_VALIDATED"):
        assert states[state] is False, state
    assert DS.activation_report()["activated"] == []


def test_40_active_labels_is_unchanged():
    """§18.14."""
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)
    assert tuple(_json(TAXONOMY)["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)


def test_41_every_target_label_is_still_inactive():
    declared = STK.declared_labels()
    for label in TARGETS:
        assert declared.get(label) == "INACTIVE", label


def test_42_serve_remains_inactive_and_subtypes_undeclared():
    """§18.15, §18.16."""
    declared = STK.declared_labels()
    assert declared.get("SERVE") == "INACTIVE"
    for label in SERVE_SUBTYPES:
        assert label not in declared, label
    assert set(DRV._undeclared_serve_subtypes()) == set(SERVE_SUBTYPES)


def test_43_validation_status_is_unchanged():
    """§18.17."""
    assert DRV.pipeline_states()["validation_status"] == "NOT_VALIDATED"
    assert _json(os.path.join(ROOT, "SHOT_EVALUATION.json"))["status"] == "NOT_MEASURED"


def test_44_this_module_never_writes_the_taxonomy():
    # `json.dumps` is used to digest a decision, and "json.dump" is a substring of it.
    # The ban is on WRITING: no file is opened for writing anywhere in the module.
    code = _code_only(SERVICE)
    assert "active_label_set" not in code
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            if called.endswith("open"):
                mode = [a for a in node.args[1:] if isinstance(a, ast.Constant)]
                modes = [a.value for a in mode] + [
                    k.value.value for k in node.keywords
                    if k.arg == "mode" and isinstance(k.value, ast.Constant)]
                for value in modes:
                    assert "w" not in str(value) and "a" not in str(value), \
                        ast.unparse(node)
            assert not called.endswith("json.dump"), ast.unparse(node)


def test_45_no_model_is_trained_and_no_ground_truth_is_generated():
    """§12, §18.11, §18.12."""
    code = _code_only(SERVICE)
    for forbidden in ("fit(", "sklearn", "torch", "xgboost", "ground_truth_label",
                      "annotate("):
        assert forbidden not in code, forbidden


# ============================================================ 9. SHUTTLESET UNCHANGED
def test_46_the_shuttleset_mapping_is_still_unapproved():
    """§14."""
    mapping = SSET.mapping()
    assert mapping["approved"] is False
    assert mapping["totals"]["requires_review"] == 11
    for entry in mapping["entries"]:
        if entry["mapping_status"] != SSET.MAPPED:
            assert SSET.target_label(entry["source_label"]) is None


def test_47_no_shuttleset_label_supplies_a_project_definition():
    blob = json.dumps(_json(APPROVAL), ensure_ascii=False)
    for source in ("殺球", "挑球", "wrist smash", "passive drop"):
        assert source not in blob, source


# ============================================================ 10. NO DUPLICATION
def test_48_no_duplicate_taxonomy_resolver():
    """§18.19. The taxonomy is read through the existing service."""
    code = _code_only(SERVICE)
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "get" and node.args \
                and isinstance(node.args[0], ast.Constant):
            assert node.args[0].value != "levels", ast.unparse(node)
    assert "declared_labels()" in code or "STK." in code


def test_49_no_duplicate_player_or_event_resolver():
    code = _code_only(SERVICE)
    for forbidden in ("PRR.resolve", "VD.resolve", "resolve_all", "shot_events(",
                      "frame_records("):
        assert forbidden not in code, forbidden


def test_50_analysis_isolation_is_untouched():
    """§18.18."""
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import shot_event_service as SE
    first = {e["event_id"] for e in SE.shot_events(
        PS.frame_records("upload_5f3b8c2ce1"))}
    second = {e["event_id"] for e in SE.shot_events(
        PS.frame_records("upload_1855839a44"))}
    assert first and second
    assert not (first & second)


# ============================================================ 11. THE ARTEFACTS
def test_51_the_four_artefacts_exist_and_agree_with_the_service():
    for path in (QUESTIONS, REVIEW, APPROVAL):
        assert os.path.exists(path), path
    assert os.path.exists(os.path.join(ROOT, "ANNOTATION_PROTOCOL_APPROVAL.md"))

    stored = _json(QUESTIONS)
    assert stored["question_count"] == 12
    assert stored["open_count"] == 12
    assert [q["question_id"] for q in stored["questions"]] == \
        [q["question_id"] for q in DRV.questions()]

    approval = _json(APPROVAL)
    assert approval["definition_approved"] is False
    assert len(approval["blockers"]) == 21
    for row in approval["labels"]:
        assert row["approved_definition"] is None, row["label"]


def test_52_the_review_artefact_records_no_reviewer_and_no_decision():
    review = _json(REVIEW)
    assert review["approved"] is False
    assert review["reviewers"] == []
    assert review["decision_history"] == []
    assert review["approval_timestamp"] is None
    assert set(review["pending_labels"]) == set(TARGETS)


def test_53_the_protocol_approval_document_is_pending():
    text = _src(os.path.join(ROOT, "ANNOTATION_PROTOCOL_APPROVAL.md"))
    assert "FINALISED             NO" in text
    assert "DEFENCE boundary remains unresolved" in text
    assert "shot_annotation/1" in text


# ============================================================ 12. THE VIEW
def test_54_the_view_shows_the_questions_and_never_a_prediction():
    """§16."""
    code = _code_only(VIEW)
    block = code.split("def _domain_review(ctx)")[1].split("\ndef ")[0]
    assert "DRV.questions()" in block
    assert "DOMAIN DECISION REQUIRED" in block
    for forbidden in ("classifier", "predict", "decision\"]", "SHOT_CANDIDATE"):
        assert forbidden not in block, forbidden


def test_55_the_view_never_implies_a_pending_definition_is_approved():
    code = _code_only(VIEW)
    block = code.split("def _domain_review(ctx)")[1].split("\ndef ")[0]
    assert "PENDING — not an approved definition" in block
    assert "provenance" in block.lower()


def test_56_the_view_computes_no_statistic():
    code = _code_only(VIEW)
    for forbidden in ("sum(", "+= 1"):
        assert forbidden not in code, forbidden



# ============================================ reviewer-name governance guard (hardening)
#
# The guard refuses any identity that names this process. It has to be correct in BOTH
# directions: a bypass lets the process become the authority whose absence it reports,
# and a false positive refuses a real badminton coach over the spelling of their name.
# Both are failures, so both are tested.
#
# Every non-ASCII vector below is written with chr(0x....) on purpose. Spelled literally,
# a zero-width or bidi character is invisible in the editor and an encoding round-trip
# that silently dropped one would leave the test passing while testing nothing.

def _u(*points):
    return "".join(chr(p) for p in points)


def _refused(reviewer_id, name=None):
    """True when the PUBLIC registration path refuses the identity."""
    try:
        DRV.register_reviewer(reviewer_id, name if name is not None else reviewer_id,
                              DRV.APPROVING_AUTHORITY, "stated basis", [])
    except DRV.DomainReviewError:
        return True
    return False


# Full-width, homoglyph, accented, zero-width and math-alphanumeric spellings of one
# identity. Each renders as the banned word and stores as different code points.
_UNICODE_DISGUISES = {
    "fullwidth": _u(0xFF43, 0xFF4C, 0xFF41, 0xFF55, 0xFF44, 0xFF45),
    "cyrillic_es": _u(0x0441) + "laude",
    "cyrillic_es_and_a": _u(0x0441) + "l" + _u(0x0430) + "ude",
    "zero_width_space": "cl" + _u(0x200B) + "aude",
    "zero_width_joiner": "c" + _u(0x200D) + "laude",
    "soft_hyphen": "GPT" + _u(0x00AD) + "4",
    "precomposed_accent": "cl" + _u(0x00E1) + "ude",
    "combining_accent": "cla" + _u(0x0301) + "ude",
    "math_script": _u(0x1D49E, 0x1D4C1, 0x1D4B6, 0x1D4CA, 0x1D4B9, 0x1D486),
    "math_bold": _u(0x1D406, 0x1D40F, 0x1D413),
    "latin_script_g": _u(0x0261) + "pt",
    "rtl_override": _u(0x202E) + "edualc",
}

# The same identity spelled across separators, which no contiguous rule can see.
_SEPARATOR_DISGUISES = [
    "c.h.a.t.g.p.t", "c-h-a-t-g-p-t", "G P T", "g_p_t", "cl aude", "c l a u d e",
    "Cl.aude", "qw en", "A.I.", "s.e.l.f", "o-p-e-n-a-i", "sys tem", "se lf",
    "m o d e l", "pipe line", "auto mated", "c/l/a/u/d/e", "Cl.aude Assistant",
]

# Digit and symbol substitution.
_SUBSTITUTION_DISGUISES = ["cl4ude", "cl4ud3", "5elf", "m0del", "qw3n", "syst3m",
                           "c1aude", "g p 7"]

# Real names that MUST still be able to register. Aiden, Aisha and "Systematic Coach"
# were refused by an earlier prefix rule; the rest cover accents, non-Latin scripts,
# initials, and names that merely contain a banned word as a fragment.
_REAL_NAMES = [
    "Aiden Smith", "Aisha Rahman", "Systematic Coach", "Sam G. P. Turner",
    "Modelling Coach", "Aileen Osman", "Sysadmin Torres", "Marin Baun",
    "Lin Dan", "P. V. Sindhu", "Ng Ka Long", "Rasmus Gemke", "Anthony Ginting",
    "Ia Beridze", "Jos" + _u(0x00E9) + " Ram" + _u(0x00ED) + "rez",
    "Bj" + _u(0x00F8) + "rn Lund", _u(0x0410, 0x043D, 0x043D, 0x0430) + " Popova",
    _u(0x738B, 0x61FF, 0x5F8B),                      # a name in a script the fold cannot
    _u(0xC548, 0xC138, 0xC601),                      # reduce to Latin at all
]


def test_57_unicode_disguises_cannot_register():
    """
    NFKC alone does not fold homoglyphs and does not remove zero-width joiners, so a
    guard that only lowercases is bypassed by a name that looks identical on screen.
    """
    admitted = {label: vector for label, vector in _UNICODE_DISGUISES.items()
                if not _refused(vector)}
    assert not admitted, admitted


def test_58_separator_spelling_cannot_register():
    admitted = [v for v in _SEPARATOR_DISGUISES if not _refused(v)]
    assert not admitted, admitted


def test_59_digit_and_symbol_substitution_cannot_register():
    admitted = [v for v in _SUBSTITUTION_DISGUISES if not _refused(v)]
    assert not admitted, admitted


def test_60_an_identity_split_across_the_two_fields_cannot_register():
    """The id and the handle are separate strings; the space between them is not cover."""
    for reviewer_id, name in (("cl", "aude"), ("claude", "Coach Lee"),
                              ("Coach Lee", "claude"), ("chat", "gpt")):
        assert _refused(reviewer_id, name), (reviewer_id, name)


def test_61_real_names_are_still_accepted():
    """
    The direction that is easy to lose. A guard that refuses everything is not a guard,
    and refusing a real badminton coach over the spelling of their name is its own
    failure. Aiden, Aisha and "Systematic Coach" were each refused by an earlier rule.
    """
    refused = [n for n in _REAL_NAMES if _refused(n)]
    assert not refused, refused


def test_62_accepted_names_actually_produce_a_reviewer_record():
    """
    Not merely "no exception". The registration must record the identity, or test_61
    would pass against a function that silently did nothing.
    """
    store = []
    record = DRV.register_reviewer("aiden.smith", "Aiden Smith",
                                   DRV.APPROVING_AUTHORITY, "BWF Level 2 coach", store)
    assert record["reviewer_id"] == "aiden.smith"
    assert record["reviewer_name_or_handle"] == "Aiden Smith"
    assert store == [record]


def test_63_the_hardening_refuses_a_superset_of_what_the_previous_rule_refused():
    """
    A hardening that quietly stops catching something is a regression wearing a fix's
    clothes. The previous rule is replayed verbatim; nothing it refused may now pass.
    """
    import re as _re

    old_substrings = ("claude", "gpt", "qwen", "llm", "gemini", "copilot",
                      "anthropic", "openai", "chatbot")

    def old_rule(text):
        lowered = text.lower()
        for banned in old_substrings:
            if banned in lowered:
                return banned
        tokens = {t for t in _re.split(r"[^a-z]+", lowered) if t}
        for banned in DRV._forbidden():
            if banned in tokens:
                return banned
        return None

    import random
    import string

    candidates = []
    for word in old_substrings + tuple(DRV._forbidden()):
        candidates += [word, word.upper(), word.capitalize(), "the " + word,
                       word + "-bot", "dr_" + word, word + "42", "coach " + word,
                       # infix with no separator: only the substring rule sees this one,
                       # so dropping that rule shows up here rather than silently.
                       "x" + word + "x", "shuttle" + word + "club"]
    candidates += _REAL_NAMES + _SEPARATOR_DISGUISES + _SUBSTITUTION_DISGUISES
    # Seeded, so the corpus is identical on every machine and every run: a proof that
    # samples different candidates each time proves something different each time.
    rng = random.Random(20260915)
    alphabet = string.ascii_letters + string.digits + " .-_"
    candidates += ["".join(rng.choice(alphabet) for _ in range(rng.randint(1, 24)))
                   for _ in range(4000)]

    old_refused = {c for c in candidates if old_rule(f"{c} {c}") is not None}
    new_refused = {c for c in candidates
                   if DRV._names_this_process(c, c) is not None}
    weakened = sorted(old_refused - new_refused)
    assert not weakened, (
        f"{len(weakened)} identities the previous rule refused are now admitted: "
        f"{weakened[:10]}")
    assert old_refused <= new_refused
    assert len(new_refused) >= len(old_refused)


def test_64_the_invisible_character_table_is_written_as_code_points():
    """
    If this table were written as the characters themselves it would be invisible in
    every editor that opens the file, and an editor, a linter or an encoding round-trip
    that dropped one would silently reopen the bypass it closes. A security rule must not
    depend on bytes nobody can see.
    """
    assert all(isinstance(k, int) for k in DRV._INVISIBLE), DRV._INVISIBLE
    assert all(isinstance(k, int) for k in DRV._CONFUSABLES), DRV._CONFUSABLES
    text = _src(SERVICE)
    region = text[text.index("_INVISIBLE = dict.fromkeys"):text.index("def _fold")]
    offenders = sorted({hex(ord(c)) for c in region if ord(c) > 127})
    assert not offenders, offenders


def test_65_folding_is_idempotent_and_reaches_ascii_for_every_disguise():
    """
    A fold that is not a fixed point leaves a second spelling of the same identity. And a
    disguise that does not reach ASCII is not folded at all - every rule downstream
    compares against ASCII words, so anything left non-ASCII is simply invisible to them.
    """
    for vector in list(_UNICODE_DISGUISES.values()) + _REAL_NAMES:
        once = DRV._fold(vector)
        assert DRV._fold(once) == once, vector
    for label, vector in _UNICODE_DISGUISES.items():
        folded = DRV._fold(vector)
        assert folded.isascii(), (label, sorted({hex(ord(c)) for c in folded
                                                 if ord(c) > 127}))


def test_66_joined_runs_stay_bounded_on_pathological_input():
    """
    The run rule is quadratic in tokens. Unbounded, a long handle would be a denial of
    service in the registration path, so the token count and the run length are capped.
    """
    runs = DRV._joined_runs(" ".join("abcdefgh") * 500, 9)
    assert len(runs) < 5000, len(runs)
    assert max(len(r) for r in runs) <= 9
    assert DRV._names_this_process("a " * 20000, "b " * 20000) is None


def test_67_the_run_rule_matches_by_equality_not_containment():
    """
    The reason "Sam G. P. Turner" can register at all. Deleting separators turns that
    name into "samgpturner", which CONTAINS "gpt"; token-aligned runs never equal it.
    """
    folded = DRV._fold("Sam G. P. Turner")
    squashed = "".join(re.split(r"[^a-z]+", folded))
    assert "gpt" in squashed                              # containment WOULD match
    assert "gpt" not in DRV._joined_runs(folded, 9)       # equality does not
    assert DRV._names_this_process("Sam G. P. Turner", "Sam G. P. Turner") is None


def test_68_a_bidi_override_is_read_in_both_directions_but_a_plain_name_is_not():
    """
    U+202E makes the stored text and the displayed text differ, so the reversed reading
    is checked when one is present. It is NOT checked otherwise: the real given name
    "Ia" reverses to "ai".
    """
    assert DRV._names_this_process(_u(0x202E) + "edualc", "x") is not None
    assert DRV._names_this_process("edualc", "edualc") is None
    assert DRV._names_this_process("Ia Beridze", "Ia Beridze") is None


def test_69_the_guard_still_names_which_identity_it_refused():
    """The refusal has to be actionable: a human must learn why they were turned away."""
    for vector, expected in (("cl aude", "claude"), ("G P T", "gpt"),
                             ("sys tem", "system"), ("chatgpt", "gpt")):
        assert DRV._names_this_process(vector, vector) == expected, vector
    try:
        DRV.register_reviewer("cl aude", "cl aude", DRV.APPROVING_AUTHORITY, "b", [])
    except DRV.DomainReviewError as error:
        assert "claude" in str(error)
    else:
        raise AssertionError("registered")


def test_70_the_guard_still_imports_its_forbidden_list_rather_than_restating_it():
    """
    The hardening added tables of its own. None of them may become a second, divergent
    copy of the identity list that threshold_authority owns.
    """
    from src.eval.threshold_authority import FORBIDDEN_AUTHORITIES
    assert tuple(DRV._forbidden()) == tuple(FORBIDDEN_AUTHORITIES)
    code = _code_only(SERVICE)
    assert "FORBIDDEN_AUTHORITIES" in code
    for banned in FORBIDDEN_AUTHORITIES:
        assert _refused(banned), banned



def test_71_every_forbidden_brand_is_refused_through_the_public_path():
    """
    Each brand driven individually, plus the composites people actually type. Without
    this, deleting one brand from the list or adding a backdoor for one identity would be
    caught by a single assertion somewhere else, or by nothing.
    """
    for brand in DRV._FORBIDDEN_SUBSTRINGS:
        assert _refused(brand), brand
        assert _refused(f"{brand} coach"), brand
        assert _refused(f"Coach {brand.capitalize()}"), brand
    for composite in ("chatgpt", "ChatGPT", "chat-gpt", "gpt-4", "gpt4o", "claude-3",
                      "claude 4 opus", "qwen2.5", "Qwen2.5-1.5B-Instruct",
                      "copilot-x", "openai-o1", "gemini-pro", "an anthropic model"):
        assert _refused(composite), composite


def test_72_token_boundaries_and_initials_are_handled_as_documented():
    """
    Generic words match as whole tokens, which means punctuation around them must not
    hide them AND must not manufacture them inside real words.
    """
    for hidden in ("the model.", "model,", "(model)", "[self]", "a.i", "the-system",
                   "*ai*", "#self", "model!"):
        assert _refused(hidden), hidden
    for real in ("Modelling Coach", "Aiden Smith", "Aisha Rahman", "Selfridge Court",
                 "Systematic Coach", "Aileen Osman", "Pipelines Ltd Coaching",
                 "Automation Park", "Modena Rossi"):
        assert not _refused(real), real
    # Initials: the documented false positive, and the ones that must NOT be refused.
    assert _refused("G. P. T. Nair"), "the documented residual should still be refused"
    for initials in ("P. V. Sindhu", "A. B. Chen", "J. R. Smith", "M. L. Tan",
                     "S. K. Rahman"):
        assert not _refused(initials), initials


def test_73_mixed_script_identities_fold_to_one_reading():
    """A name half in Latin and half in a lookalike script is still one name."""
    mixed = [
        _u(0x0441) + "l" + _u(0x0430) + "ude",            # es + a
        "cl" + _u(0x0430) + "ude",                         # one cyrillic a
        _u(0x0441) + "l aude",                             # lookalike + separator
        "g" + _u(0x0440) + "t",                            # cyrillic er for p
        _u(0x03BF) + "penai",                              # greek omicron
        "s" + _u(0x0435) + "lf",                           # cyrillic ie
    ]
    admitted = [m for m in mixed if not _refused(m)]
    assert not admitted, admitted
    # A name genuinely written in another script is not mangled into a refusal.
    for real in (_u(0x0410, 0x043D, 0x043D, 0x0430) + " Popova",
                 _u(0x738B, 0x61FF, 0x5F8B), _u(0xC548, 0xC138, 0xC601)):
        assert not _refused(real), ascii(real)


def test_74_repeated_and_mixed_separators_do_not_hide_an_identity():
    for spelled in ("c...h...a...t...g...p...t", "c   l   a   u   d   e",
                    "c - l - a - u - d - e", "c.-_l.-_a.-_u.-_d.-_e",
                    "g\t\tp\t\tt", "s e l f", "q  w  e  n", "m..o..d..e..l"):
        assert _refused(spelled), ascii(spelled)
    for real in ("Lee  Chong  Wei", "Tai Tzu-ying", "Ng  Ka  Long",
                 "Mads Pieler  Kolding", "An Se-young"):
        assert not _refused(real), real


def test_75_the_refusal_message_states_the_remedy_without_leaking_the_rule():
    """
    A refused human must learn what to do. They must not learn the matching rules, the
    table contents, or which internal check fired - that is a map of how to get past it.
    """
    try:
        DRV.register_reviewer("G. P. T. Nair", "G. P. T. Nair",
                              DRV.APPROVING_AUTHORITY, "BWF Level 2", [])
    except DRV.DomainReviewError as error:
        text = str(error)
    else:
        raise AssertionError("the documented residual registered")
    assert "fuller form of your name" in text, text
    for leaked in ("_fold", "_joined_runs", "_CONFUSABLES", "_INVISIBLE", "NFKC",
                   "NFKD", "codepoint", "0x", "regex", "re.split", "homoglyph"):
        assert leaked not in text, f"the refusal leaked {leaked!r}: {text}"


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "domain_review_approval")
