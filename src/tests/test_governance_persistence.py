"""
Phase 10: the write path for real human governance — built, tested, and never used.

WHAT PHASE 10 ASKED FOR, AND WHAT THE ENVIRONMENT CONTAINS
    It asked for real reviewer identities, real qualification bases, real definition
    approvals, real domain rulings and real annotations. **The environment contains none
    of them.** Every registry in the repository is empty, no environment variable or
    configuration file carries reviewer input, and no human decision reached this
    process. §1 of the brief says to stop that portion and report the blocker, and the
    critical integrity rule forbids substituting an AI, a developer or an author.

    So nothing was persisted, and every production store is asserted empty below.

WHAT WAS BUILT INSTEAD, BECAUSE IT WAS THE THING ACTUALLY MISSING
    Until now NOTHING in this repository could persist a governance decision.
    `register_reviewer`, `record_decision`, `approve_definition` and `record_annotation`
    all appended to a list the caller supplied, and no code wrote that list anywhere. A
    qualified reviewer sitting at the keyboard could not have recorded a single decision.

    `governance_store` closes that, and `scripts/record_domain_governance.py` is the
    intake a human runs. Every test here exercises the write path against TEMPORARY
    copies; `test_the_production_stores_are_untouched` proves the real files never moved.

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import glob
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import domain_review_service as DRV              # noqa: E402
from streamlit_app.services import governance_store as GS                    # noqa: E402
from streamlit_app.services import project_annotation_service as PA          # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS             # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT       # noqa: E402

STORE = os.path.join(ROOT, "streamlit_app", "services", "governance_store.py")
INTAKE = os.path.join(ROOT, "scripts", "record_domain_governance.py")
REVIEW = os.path.join(ROOT, "TAXONOMY_DOMAIN_REVIEW.json")
CORPUS = os.path.join(ROOT, "SHOT_GROUND_TRUTH_CORPUS.json")
APPROVAL = os.path.join(ROOT, "STROKE_DEFINITION_APPROVAL.json")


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


class _Sandbox:
    """Temporary copies of the two governance files. The real ones are never opened."""

    def __enter__(self):
        self.work = tempfile.mkdtemp(prefix="governance_test_")
        self.review = os.path.join(self.work, "TAXONOMY_DOMAIN_REVIEW.json")
        self.corpus = os.path.join(self.work, "SHOT_GROUND_TRUTH_CORPUS.json")
        shutil.copy2(REVIEW, self.review)
        shutil.copy2(CORPUS, self.corpus)
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.work, ignore_errors=True)
        return False

    def reviewer(self, reviewer_id="probe_1", role="BADMINTON_DOMAIN_REVIEWER",
                 basis="probe basis"):
        return GS.persist_reviewer(reviewer_id, f"Probe {reviewer_id}", role, basis,
                                   path=self.review)


# ============================================================ THE BLOCKER
def test_the_environment_contains_no_human_reviewer_input():
    """
    §1. The reason Phase 10 persisted nothing, asserted rather than asserted about.
    """
    assert DRV.reviewers() == []
    assert DRV.domain_reviewers() == []
    assert _json(REVIEW)["reviewers"] == []
    assert _json(REVIEW).get("decision_history") in (None, [])
    assert _json(REVIEW).get("definition_approvals") in (None, [])
    assert _json(CORPUS)["events"] == []
    assert _json(APPROVAL)["definition_approved"] is False
    for row in _json(APPROVAL)["labels"]:
        assert row.get("approval_status") != "APPROVED", row["label"]
    status = DRV.get_definition_approval_status()
    assert len(status["questions"]["unresolved"]) == 12
    assert len(status["questions"]["resolved"]) == 0


def test_the_production_stores_are_untouched():
    """The critical integrity rule, checked after every sandbox test has run."""
    with _Sandbox() as box:
        box.reviewer()
        GS.persist_decision("Q1", "APPROVED", DRV.DEFENCE_RULINGS[0], "why",
                            "probe_1", path=box.review)
    assert DRV.reviewers() == []
    assert GS.store_status()["empty"] is True
    assert _json(CORPUS)["state"] == "EMPTY"
    assert SDS.ground_truth_corpus()["state"] == "EMPTY"
    assert PA.quality_control(_analyses())["annotated"] == 0


def test_the_store_reports_what_is_missing():
    """§1. A person, not a code change."""
    status = GS.store_status()
    assert status["write_path_exists"] is True
    assert status["empty"] is True
    assert "a real badminton domain reviewer" in status["what_is_missing"]
    assert "never been given" in status["what_is_missing"]


# ============================================================ THE WRITE PATH
def test_a_reviewer_registration_survives_the_process():
    """The gap this phase closed: nothing used to persist."""
    with _Sandbox() as box:
        result = box.reviewer()
        assert result["registered_reviewers"] == 1
        reloaded = _json(box.review)["reviewers"]
        assert [r["reviewer_id"] for r in reloaded] == ["probe_1"]
        assert reloaded[0]["qualification_basis"] == "probe basis"
        assert reloaded[0]["may_decide_domain_questions"] is True
        assert _json(box.review)["reviewers_digest"]


def test_decisions_and_approvals_persist():
    """§3, §4."""
    with _Sandbox() as box:
        box.reviewer()
        GS.persist_decision("Q1", "APPROVED", DRV.DEFENCE_RULINGS[0], "why",
                            "probe_1", path=box.review)
        GS.persist_approval("SMASH", "ADOPT_REPOSITORY_WORDING", "probe_1", "why",
                            path=box.review)
        document = _json(box.review)
        assert len(document["decision_history"]) == 1
        assert len(document["definition_approvals"]) == 1
        assert document["decision_history"][0]["question_id"] == "Q1"
        assert document["definition_approvals"][0]["label"] == "SMASH"
        assert document["definition_approvals"][0]["approved_definition"]
        status = GS.store_status(box.review, box.corpus)
        assert status["decisions"] == 1 and status["approvals"] == 1


def test_annotations_persist_to_the_one_corpus():
    """§10, and §17 of Phase 8: one corpus, not two."""
    analyses = _analyses()
    candidate = PA.eligible_candidates(analyses)[0]
    with _Sandbox() as box:
        box.reviewer()
        result = GS.persist_annotation(candidate, "SMASH", "probe_1", "why",
                                       analyses=analyses, corpus_path=box.corpus,
                                       review_path=box.review)
        assert result["recorded_annotations"] == 1
        stored = _json(box.corpus)
        assert stored["state"] == "ANNOTATED"
        assert stored["annotated_events"] == 1
        assert stored["reviewers"] == ["probe_1"]
        record = stored["events"][0]
        for field in ("event_id", "analysis_id", "packet_id", "reviewer_id",
                      "reviewer_role", "protocol_version", "taxonomy_version",
                      "annotation_status", "ground_truth_label", "rationale",
                      "feature_fingerprint", "created_at"):
            assert record.get(field) or record.get("source_evidence_reference",
                                                   {}).get(field), field
        assert GS.CORPUS_PATH.endswith("SHOT_GROUND_TRUTH_CORPUS.json")


# ============================================================ GATES ON WRITE
def test_a_forbidden_authority_cannot_be_written():
    """§1, §22."""
    from src.eval import threshold_authority as TA
    with _Sandbox() as box:
        for identity in TA.FORBIDDEN_AUTHORITIES:
            try:
                GS.persist_reviewer(identity, identity, "BADMINTON_DOMAIN_REVIEWER",
                                    "self-declared", path=box.review)
            except DRV.DomainReviewError:
                continue
            raise AssertionError(f"{identity!r} must not be persistable")
        assert _json(box.review)["reviewers"] == []


def test_a_blank_qualification_basis_cannot_be_written():
    """§2, §22."""
    with _Sandbox() as box:
        for basis in ("", "   "):
            try:
                GS.persist_reviewer("probe_blank", "Blank",
                                    "BADMINTON_DOMAIN_REVIEWER", basis,
                                    path=box.review)
            except DRV.DomainReviewError as error:
                assert "qualification_basis" in str(error)
            else:                                            # pragma: no cover
                raise AssertionError("a blank basis must be refused")
        assert _json(box.review)["reviewers"] == []


def test_an_unregistered_reviewer_cannot_decide_or_approve():
    """§22."""
    with _Sandbox() as box:
        for call in (lambda: GS.persist_decision("Q1", "APPROVED", "d", "r",
                                                 "stranger", path=box.review),
                     lambda: GS.persist_approval("SMASH", "ADOPT_REPOSITORY_WORDING",
                                                 "stranger", "r", path=box.review)):
            try:
                call()
            except GS.GovernanceWriteRefused as error:
                assert "not in the registry" in str(error)
            else:                                            # pragma: no cover
                raise AssertionError("an unregistered reviewer must be refused")


def test_a_developer_can_register_but_cannot_decide():
    """§2, §22. The role exists; the authority does not."""
    with _Sandbox() as box:
        box.reviewer("probe_dev", "SOFTWARE_DEVELOPER", "wrote the pipeline")
        stored = _json(box.review)["reviewers"]
        assert stored[0]["may_decide_domain_questions"] is False
        for call in (lambda: GS.persist_decision("Q1", "APPROVED", "d", "r",
                                                 "probe_dev", path=box.review),
                     lambda: GS.persist_approval("SMASH", "ADOPT_REPOSITORY_WORDING",
                                                 "probe_dev", "r", path=box.review)):
            try:
                call()
            except DRV.DomainReviewError as error:
                assert "SOFTWARE_DEVELOPER" in str(error)
            else:                                            # pragma: no cover
                raise AssertionError("a developer must not decide")


def test_an_unauthorised_reviewer_cannot_annotate():
    """§22."""
    analyses = _analyses()
    candidate = PA.eligible_candidates(analyses)[0]
    with _Sandbox() as box:
        box.reviewer("probe_dev", "SOFTWARE_DEVELOPER", "wrote the pipeline")
        try:
            GS.persist_annotation(candidate, "SMASH", "probe_dev", "why",
                                  analyses=analyses, corpus_path=box.corpus,
                                  review_path=box.review)
        except PA.AnnotationRefused as error:
            assert "SOFTWARE_DEVELOPER" in str(error)
        else:                                                # pragma: no cover
            raise AssertionError("a developer must not annotate")
        assert _json(box.corpus)["events"] == []


def test_a_duplicate_reviewer_id_is_refused():
    """§2."""
    with _Sandbox() as box:
        box.reviewer()
        try:
            box.reviewer()
        except DRV.DomainReviewError as error:
            assert "already registered" in str(error)
        else:                                                # pragma: no cover
            raise AssertionError("a duplicate id must be refused")
        assert len(_json(box.review)["reviewers"]) == 1


# ============================================================ APPEND-ONLY
def test_append_only_is_enforced_not_promised():
    """§10, §22."""
    existing = [{"a": 1}, {"b": 2}]
    assert GS.verify_append_only(existing, existing + [{"c": 3}])["append_only"] is True
    for bad in ([], [existing[0]], [dict(existing[0], a=9), existing[1]],
                [existing[1], existing[0]]):
        check = GS.verify_append_only(existing, bad)
        assert check["append_only"] is False, bad
        assert check["problems"]


def test_a_second_annotation_does_not_disturb_the_first():
    """§10."""
    analyses = _analyses()
    candidate = PA.eligible_candidates(analyses)[0]
    with _Sandbox() as box:
        box.reviewer()
        box.reviewer("probe_2")
        GS.persist_annotation(candidate, "SMASH", "probe_1", "first read",
                              analyses=analyses, corpus_path=box.corpus,
                              review_path=box.review)
        first = _json(box.corpus)["events"][0]
        GS.persist_annotation(candidate, "CLEAR", "probe_2", "second read",
                              analyses=analyses, corpus_path=box.corpus,
                              review_path=box.review)
        events = _json(box.corpus)["events"]
        assert len(events) == 2
        assert events[0] == first
        assert events[0]["ground_truth_label"] == "SMASH"
        assert events[1]["ground_truth_label"] == "CLEAR"
        conflicts = PA.conflict_records(analyses, {"events": events})
        assert len(conflicts) == 1
        assert conflicts[0]["resolution"] is None


def test_a_revision_is_a_new_record():
    """§10."""
    with _Sandbox() as box:
        box.reviewer()
        GS.persist_decision("Q1", "APPROVED", DRV.DEFENCE_RULINGS[0], "first",
                            "probe_1", path=box.review)
        GS.persist_decision("Q1", "APPROVED", DRV.DEFENCE_RULINGS[1], "revised",
                            "probe_1", path=box.review)
        history = _json(box.review)["decision_history"]
        assert len(history) == 2
        assert history[0]["decision"] == DRV.DEFENCE_RULINGS[0]
        assert DRV.current_decisions(history)["Q1"]["decision"] == \
            DRV.DEFENCE_RULINGS[1]


def test_a_backup_is_kept_beside_each_write():
    """A last resort if a write turns out to have been wrong."""
    with _Sandbox() as box:
        result = box.reviewer()
        assert os.path.exists(result["written"]["backup"])
        assert _json(result["written"]["backup"])["reviewers"] == []


def test_the_digests_change_when_the_history_grows():
    """§10. A chained digest makes a reordering visible, not only an edit."""
    entries = [{"a": 1}, {"b": 2}]
    assert GS.history_digest([]) == ""
    assert GS.history_digest(entries) != GS.history_digest(list(reversed(entries)))
    assert GS.history_digest(entries) != GS.history_digest(entries + [{"c": 3}])
    assert GS.entry_digest(entries[0]) != GS.entry_digest(entries[1])


# ============================================================ THE STORE ITSELF
def test_the_store_invents_nothing():
    """§1. Plumbing, not judgement."""
    code = _src(STORE)
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for default in node.args.defaults:
                if isinstance(default, ast.Constant) and isinstance(default.value, str):
                    assert default.value == "", ast.unparse(default)
    for forbidden in ("qualification_basis = \"", "rationale = \"", "decision = \"",
                      "DEFAULT_REVIEWER", "sample_reviewer"):
        assert forbidden not in code, forbidden


def test_the_store_delegates_every_decision():
    """§1. One source of truth for who may decide."""
    code = _src(STORE)
    for delegation in ("DRV.register_reviewer", "DRV.record_decision",
                       "DRV.approve_definition", "PA.record_annotation"):
        assert delegation in code, delegation
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = [ast.unparse(t) for t in node.targets]
            for banned in ("REVIEWER_ROLES", "DOMAIN_DECISION_ROLES",
                           "FORBIDDEN_AUTHORITIES"):
                assert banned not in targets, targets


def test_the_store_never_trains():
    """§19."""
    before = MT.fit_calls()
    with _Sandbox() as box:
        box.reviewer()
    assert MT.fit_calls() == before == 0
    code = _src(STORE)
    for forbidden in (".fit(", "sklearn", "LogisticRegression", "RandomForest"):
        assert forbidden not in code, forbidden


# ============================================================ THE INTAKE
def test_the_intake_exposes_every_step_a_reviewer_needs():
    """§2, §3, §4, §7."""
    tree = ast.parse(_src(INTAKE))
    commands = {node.name for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name.startswith("cmd_")}
    # A SUBSET check, not an equality: adding a command is legitimate growth, and
    # freezing the set made Phase 11's approve-policy and audit look like a regression.
    required = {"cmd_register", "cmd_decide", "cmd_approve", "cmd_annotate",
                "cmd_packets", "cmd_status"}
    assert required <= commands, sorted(required - commands)


def test_the_intake_requires_every_human_field():
    """§1. A missing value is a refusal, never a default."""
    code = _src(INTAKE)
    for required in ('"--qualification", required=True', '"--rationale", required=True',
                     '"--reviewer-id", required=True', '"--decision", required=True'):
        assert required in code, required
    tree = ast.parse(_src(INTAKE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and "add_argument" in ast.unparse(node.func):
            rendered = ast.unparse(node)
            for field in ("--qualification", "--rationale", "--decision"):
                if field in rendered:
                    assert "default=" not in rendered, rendered


def test_the_intake_shows_a_reviewer_no_model_output():
    """§7. The packets command prints the blind packet and nothing else."""
    code = _src(INTAKE)
    block = code.split("def cmd_packets")[1].split("\ndef ")[0]
    for forbidden in ("classification", "prediction", "confidence", "probability",
                      "feature_vector", "features", "split", "training_eligible"):
        assert forbidden not in block, forbidden
    assert "verify_packet" in block


def test_the_intake_uses_the_state_vocabulary():
    """§8. LABELED / AMBIGUOUS / UNOBSERVABLE / UNKNOWN / REQUIRES_REVIEW, not UNCLEAR."""
    code = _src(INTAKE)
    assert "PA.ANNOTATION_STATES" in code
    assert "label_for_state" in code
    tree = ast.parse(_src(INTAKE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == "UNCLEAR":
            raise AssertionError("UNCLEAR must not be offered as a state")


def test_the_intake_reports_the_defence_ruling_state():
    """§4. A free-text ruling does not settle the boundary, and the intake says so."""
    code = _src(INTAKE)
    block = code.split("def cmd_decide")[1].split("\ndef ")[0]
    assert "defence_ruling" in block
    assert "acceptable_rulings" in block
    assert "DEFENCE_QUESTION_IDS" in block


# ============================================================ NOTHING ADVANCED
def test_no_gate_moved_and_nothing_was_activated():
    """§18, §19."""
    from src.components import shot_classification as SC
    states = MT.activation_readiness()["states"]
    for gate in ("DEFINITION_APPROVED", "ANNOTATION_AVAILABLE", "DATASET_READY",
                 "MODEL_TRAINED", "MODEL_EVALUATED", "ACTIVATION_APPROVED",
                 "PRODUCTION_VALIDATED"):
        assert states[gate] is False, gate
    assert MT.fit_calls() == 0
    assert tuple(SC.ACTIVE_LABELS) == ("SHOT_CANDIDATE",)
    freeze = _json(os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json"))
    assert freeze["training_permitted"] is False
    assert freeze["training_eligible_rows"] == 0
    assert MT.manifest_consistency()["consistent"] is True


def test_training_candidates_are_still_zero():
    """§16."""
    analyses = _analyses()
    eligibility = PA.training_eligibility(analyses)
    assert eligibility["training_eligible"] == 0
    assert eligibility["first_failing_gate"] == "HUMAN_ANNOTATED"
    assert PA.counts(analyses)["approved_ground_truth"] == 0


def test_the_split_unit_is_unchanged():
    """§17."""
    assert PA.training_eligibility(_analyses())["split_unit"] == "MATCH"
    freeze = _json(os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json"))
    assert freeze["split_unit"] == "MATCH"


def test_public_dataset_labels_cannot_enter_project_ground_truth():
    """§22."""
    code = _src(STORE)
    for forbidden in ("ShuttleSet", "shuttleset", "BadmintonDB", "PUBLIC_ANNOTATION"):
        assert forbidden not in code, forbidden
    for row in PA.eligible_candidates(_analyses()):
        assert row["candidate_source"] == PA.PROJECT_SOURCE


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "governance_persistence")
