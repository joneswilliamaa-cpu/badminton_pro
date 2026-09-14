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


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "domain_review_approval")
