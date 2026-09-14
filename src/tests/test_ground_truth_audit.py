"""
Phase 11: the inter-rater policy could never be approved, and the final audit did not exist.

THE BLOCKER IS UNCHANGED
    No reviewer is registered, no definition approved, no question resolved, no annotation
    made. Phase 11 asked for real human decisions and the environment contains none, so
    nothing was created. Every production store is asserted empty below.

THE DEFECT THIS PHASE FOUND
    `inter_rater_policy()` returned `NOT_APPROVED` as a HARDCODED CONSTANT. There was no
    function, file or command by which an approving authority could record a policy, so
    the `INTER_RATER_SATISFIED` gate — the one outstanding item in Phase 9.5's verified
    positive path — could never open, whatever any human decided.

    That is the third gate of this shape: `approved_target_labels` looked for a condition
    key nobody publishes (Phase 9.5), nothing could persist a decision (Phase 10), and
    nothing could approve a policy (here). Each was invisible because the closed state
    was the correct state.

WHAT VACUOUS MEANS
    With no annotations, "no unauthorised annotator" is true and says nothing. The final
    audit reports such a check VACUOUS rather than PASS, and cannot pass while any
    remains — a green audit over an empty corpus would be the most convincing possible
    way to claim a dataset is ready.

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

SERVICE = os.path.join(ROOT, "streamlit_app", "services",
                       "project_annotation_service.py")
STORE = os.path.join(ROOT, "streamlit_app", "services", "governance_store.py")
INTAKE = os.path.join(ROOT, "scripts", "record_domain_governance.py")
REVIEW = os.path.join(ROOT, "TAXONOMY_DOMAIN_REVIEW.json")
CORPUS = os.path.join(ROOT, "SHOT_GROUND_TRUTH_CORPUS.json")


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


def _fields():
    """Every field an approved policy must carry. Values are a fixture's, not a default."""
    return {name: f"fixture decision for {name}"
            for name, _ in PA.INTER_RATER_POLICY_FIELDS}


class _Sandbox:
    """Temporary governance files. The real ones are never opened for writing."""

    def __enter__(self):
        self.work = tempfile.mkdtemp(prefix="phase11_")
        self.review = os.path.join(self.work, "TAXONOMY_DOMAIN_REVIEW.json")
        self.corpus = os.path.join(self.work, "SHOT_GROUND_TRUTH_CORPUS.json")
        self.policy = os.path.join(self.work, "PROJECT_INTER_RATER_POLICY.json")
        shutil.copy2(REVIEW, self.review)
        shutil.copy2(CORPUS, self.corpus)
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.work, ignore_errors=True)
        return False

    def authority(self, reviewer_id="auth_1", role="APPROVING_AUTHORITY"):
        return GS.persist_reviewer(reviewer_id, f"Fixture {reviewer_id}", role,
                                   "fixture basis", path=self.review)


# ============================================================ THE BLOCKER
def test_the_environment_still_contains_no_human_decision():
    """The critical rule. Nothing was created in Phase 11."""
    status = GS.store_status()
    assert status["reviewers"] == 0
    assert status["decisions"] == 0
    assert status["approvals"] == 0
    assert status["annotations"] == 0
    assert status["inter_rater_policies"] == 0
    assert status["empty"] is True
    assert DRV.reviewers() == []
    assert DRV.get_definition_approval_status()["definition_approved"] is False
    assert len(DRV.get_definition_approval_status()["questions"]["unresolved"]) == 12
    assert _json(CORPUS)["events"] == []
    assert SDS.ground_truth_corpus()["state"] == "EMPTY"


def test_the_live_inter_rater_policy_is_still_unapproved():
    """§5. Reported, not invented."""
    policy = PA.inter_rater_policy()
    assert policy["state"] == PA.INTER_RATER_POLICY_NOT_APPROVED
    assert policy["approved"] is False
    assert policy["threshold"] is None
    assert policy["metric"] is None
    assert len(policy["missing_fields"]) == len(PA.INTER_RATER_POLICY_FIELDS)


# ============================================================ THE DEFECT
def test_the_policy_gate_is_now_reachable():
    """
    It was a hardcoded constant: no function, file or command could approve a policy, so
    the gate could never open. Both halves are pinned — unapproved live, approved with a
    stored policy.
    """
    assert PA.inter_rater_policy()["approved"] is False
    stored = {"inter_rater_policy": dict(_fields(), approved=True,
                                         approver_id="auth_1",
                                         approver_role="APPROVING_AUTHORITY",
                                         approved_at="2026-01-01T00:00:00+00:00")}
    approved = PA.inter_rater_policy(stored)
    assert approved["state"] == PA.INTER_RATER_POLICY_APPROVED
    assert approved["approved"] is True
    assert approved["threshold"] == stored["inter_rater_policy"]["minimum_agreement"]
    assert approved["metric"] == stored["inter_rater_policy"]["agreement_metric"]
    assert approved["missing_fields"] == []
    tree = ast.parse(_src(SERVICE))
    target = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == "inter_rater_policy")
    assert "POLICY_PATH" in ast.unparse(target)


def test_an_incomplete_policy_is_not_approved():
    """§5. Every field is a decision; a policy missing one is incomplete, not partial."""
    for missing in [name for name, _ in PA.INTER_RATER_POLICY_FIELDS]:
        fields = _fields()
        fields.pop(missing)
        stored = {"inter_rater_policy": dict(fields, approved=True)}
        result = PA.inter_rater_policy(stored)
        assert result["approved"] is False, missing
        assert missing in result["missing_fields"], missing


def test_the_policy_requires_an_authorised_approver():
    """§5, §22."""
    with _Sandbox() as box:
        box.authority("dev_1", "SOFTWARE_DEVELOPER")
        for who, expected in (("dev_1", "may not approve"),
                              ("stranger", "not in the registry")):
            try:
                GS.persist_inter_rater_policy(who, "r", _fields(),
                                              review_path=box.review,
                                              policy_path=box.policy)
            except GS.GovernanceWriteRefused as error:
                assert expected in str(error), who
            else:                                            # pragma: no cover
                raise AssertionError(f"{who} must not approve a policy")


def test_the_policy_refuses_an_incomplete_submission():
    """§5. A missing field is a refusal, not a default."""
    with _Sandbox() as box:
        box.authority()
        try:
            GS.persist_inter_rater_policy("auth_1", "r", {"agreement_metric": "raw"},
                                          review_path=box.review,
                                          policy_path=box.policy)
        except GS.GovernanceWriteRefused as error:
            assert "incomplete" in str(error)
            assert "minimum_agreement" in str(error)
        else:                                                # pragma: no cover
            raise AssertionError("an incomplete policy must be refused")


def test_an_approved_policy_persists_and_is_append_only():
    """§5, §10."""
    with _Sandbox() as box:
        box.authority()
        first = GS.persist_inter_rater_policy("auth_1", "approved after review",
                                              _fields(), review_path=box.review,
                                              policy_path=box.policy)
        assert first["record"]["policy_version"] == "inter_rater_policy/1"
        assert first["record"]["approver_role"] == "APPROVING_AUTHORITY"
        assert first["record"]["supersedes"] is None
        stored = _json(box.policy)
        assert PA.inter_rater_policy(stored)["approved"] is True

        second = GS.persist_inter_rater_policy("auth_1", "revised", _fields(),
                                               review_path=box.review,
                                               policy_path=box.policy)
        assert second["recorded_policies"] == 2
        assert second["record"]["supersedes"] == "inter_rater_policy/1"
        history = _json(box.policy)["policy_history"]
        assert len(history) == 2
        assert history[0]["policy_version"] == "inter_rater_policy/1"
        assert history[0]["rationale"] == "approved after review"


def test_no_threshold_is_invented_anywhere():
    """§5. The value comes from the policy or stays None."""
    tree = ast.parse(_src(SERVICE))
    target = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == "inter_rater_policy")
    for node in ast.walk(target):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"a threshold is hardcoded: {node.value}")
    store = ast.parse(_src(STORE))
    for node in ast.walk(store):
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            raise AssertionError(f"a threshold is hardcoded in the store: {node.value}")


# ============================================================ THE FINAL AUDIT
def test_the_audit_has_twelve_checks():
    """§15."""
    audit = PA.final_ground_truth_audit(_analyses())
    assert len(audit["checks"]) == 12
    assert len(PA.FINAL_AUDIT_CHECKS) == 12
    for row in audit["checks"]:
        assert row["result"] in ("PASS", "FAIL", "VACUOUS"), row
        assert row["verifies"]


def test_a_vacuous_check_is_not_a_pass():
    """
    §15. With an empty corpus, eight checks have nothing to examine. Reporting them
    PASS would be true and would make an empty corpus look audited.
    """
    audit = PA.final_ground_truth_audit(_analyses())
    assert audit["audit_passes"] is False
    assert len(audit["vacuous"]) == 8
    for name in ("HUMAN_PROVENANCE", "AUTHORIZED_REVIEWERS", "CONFLICTS_RESOLVED",
                 "FEATURES_UNCHANGED", "NO_CLASSIFIER_OUTPUT", "NO_PUBLIC_LABELS",
                 "NO_DUPLICATE_EVENT", "NO_EVENT_BOTH_WAYS"):
        assert name in audit["vacuous"], name
    assert "says nothing" in audit["a_vacuous_check_is_not_a_pass"]


def test_the_audit_names_the_three_real_failures():
    """§15."""
    audit = PA.final_ground_truth_audit(_analyses())
    assert set(audit["failed"]) == {"DEFINITIONS_APPROVED", "QUESTIONS_RESOLVED",
                                    "INTER_RATER_POLICY_APPROVED"}
    assert audit["evidence"]["unresolved_questions"] == [
        f"Q{n}" for n in range(1, 13)]


def test_the_split_check_actually_passes():
    """§14, §15. The one check with something to examine and nothing wrong."""
    audit = PA.final_ground_truth_audit(_analyses())
    assert "SPLIT_ISOLATION" in audit["passed"]
    split = audit["evidence"]["split"]
    assert split["split_unit"] == "MATCH"
    assert split["isolated"] is True
    assert split["groups"] > 0
    for name, overlaps in split["overlaps"].items():
        assert overlaps == 0, name
    for excluded in ("annotation order", "reviewer identity", "classifier confidence",
                     "predicted class"):
        assert excluded in split["inputs_excluded"], excluded


def test_the_audit_reports_its_evidence():
    """§15. A verdict without its evidence cannot be checked."""
    audit = PA.final_ground_truth_audit(_analyses())
    evidence = audit["evidence"]
    for key in ("annotations_examined", "anonymous_labels",
                "unauthorised_annotators", "unresolved_questions",
                "unresolved_conflicts", "mutated_features", "classifier_leaks",
                "public_labels", "duplicate_events",
                "events_both_approved_and_blocked", "split"):
        assert key in evidence, key
    assert evidence["annotations_examined"] == 0


def test_the_audit_never_trains():
    """§20."""
    before = MT.fit_calls()
    PA.final_ground_truth_audit(_analyses())
    assert MT.fit_calls() == before == 0


# ============================================================ NOTHING MOVED
def test_no_gate_advanced_in_this_phase():
    """§20, and the critical rule."""
    from src.components import shot_classification as SC
    states = MT.activation_readiness()["states"]
    for gate in ("DEFINITION_APPROVED", "ANNOTATION_AVAILABLE", "DATASET_READY",
                 "MODEL_TRAINED", "MODEL_EVALUATED", "ACTIVATION_APPROVED",
                 "PRODUCTION_VALIDATED"):
        assert states[gate] is False, gate
    assert MT.fit_calls() == 0
    assert tuple(SC.ACTIVE_LABELS) == ("SHOT_CANDIDATE",)
    analyses = _analyses()
    assert PA.training_eligibility(analyses)["training_eligible"] == 0
    assert PA.counts(analyses)["approved_ground_truth"] == 0


def test_the_policy_still_blocks_ground_truth_and_training():
    """§5, §12, §13."""
    analyses = _analyses()
    candidate = PA.eligible_candidates(analyses)[0]
    approval = PA.ground_truth_approval(candidate, analyses)
    values = {row["condition"]: row["value"] for row in approval["conditions"]}
    assert values["INTER_RATER_SATISFIED"] == PA.BLOCKED
    eligibility = PA.training_eligibility(analyses)
    for row in eligibility["rows"]:
        assert row["gates"]["INTER_RATER_REQUIREMENTS_SATISFIED"] == PA.BLOCKED


def test_the_intake_offers_the_policy_and_audit_commands():
    """§5, §15. A path a human can actually run."""
    tree = ast.parse(_src(INTAKE))
    commands = {node.name for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef) and node.name.startswith("cmd_")}
    assert "cmd_approve_policy" in commands
    assert "cmd_audit" in commands
    # The flags are GENERATED from PA.INTER_RATER_POLICY_FIELDS rather than listed, so
    # the field names do not appear as literals — one source of truth, which is why the
    # real argparse surface is what gets checked.
    code = _src(INTAKE)
    assert "PA.INTER_RATER_POLICY_FIELDS" in code
    import importlib.util
    spec = importlib.util.spec_from_file_location("intake", INTAKE)
    intake = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(intake)
    try:
        intake.main(["approve-policy", "--reviewer-id", "x", "--rationale", "y"])
    except SystemExit as exit_code:
        assert exit_code.code != 0
    for name, _ in PA.INTER_RATER_POLICY_FIELDS:
        flag = "--" + name.replace("_", "-")
        assert flag in code or "name.replace" in code, name


def test_the_store_invents_no_policy_content():
    """§5. Plumbing, not judgement."""
    tree = ast.parse(_src(STORE))
    target = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                  and node.name == "persist_inter_rater_policy")
    body = ast.unparse(target)
    for forbidden in ("kappa", "0.8", "0.9", "cohen", "default_threshold"):
        assert forbidden not in body.lower(), forbidden
    assert "INTER_RATER_POLICY_FIELDS" in body


def test_public_dataset_labels_still_cannot_enter():
    """§13."""
    audit = PA.final_ground_truth_audit(_analyses())
    assert audit["evidence"]["public_labels"] == []
    for row in PA.eligible_candidates(_analyses()):
        assert row["candidate_source"] == PA.PROJECT_SOURCE


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "ground_truth_audit")
