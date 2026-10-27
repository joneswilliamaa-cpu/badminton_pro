"""
Production-readiness checks for the nine-class stroke path (2026-10-12): the stale dataset freeze
and its diagnostics, strict acceptance criteria and the owner's two decisions, the role-action
authorisation matrix, approval records versus plain JSON, one versioned contract across every
layer, and the dataset-configuration diagnostic.

    python tests/test_stroke_production_readiness.py      (or pytest)

Synthetic fixtures only (tests/stroke_governance_fixtures.py), in temporary folders. The real
records are only read; nothing here approves, freezes, grants or decides anything real.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stroke_governance_fixtures as FX                                  # noqa: E402
from src.stroke_temporal import acceptance_criteria as ACR             # noqa: E402
from src.stroke_temporal import annotation_contract as AC              # noqa: E402
from src.stroke_temporal import annotation_store as AS                 # noqa: E402
from src.stroke_temporal import governance as GV                       # noqa: E402
from src.stroke_temporal import heldout_freeze as HF                   # noqa: E402
from src.stroke_temporal import labels as LB                           # noqa: E402
from src.stroke_temporal import rights_review as RR                    # noqa: E402
from src.stroke_temporal import training_gate as TG                    # noqa: E402

_PASSED, _FAILED = [], []
CONTRACT = AC.load()
FROZEN_DATASET_DIGEST = "8ce0503459095a9e"       # STROKE_DATASET_FREEZE_MANIFEST.json, 2026-09-10


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _policy():
    with open(TG.PATHS["requirements"], encoding="utf-8") as fh:
        return json.load(fh)


def _criteria(**over):
    """The real proposed criteria with SYNTHETIC owner values (tests only), then overrides
    given as dotted paths."""
    doc = FX.complete_criteria()
    for dotted, value in over.items():
        node = doc
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node[part]
        if value is _DELETE:
            node.pop(parts[-1], None)
        else:
            node[parts[-1]] = value
    return doc


_DELETE = object()


# ==================================================================== A: the stale dataset freeze
def test_01_the_split_diagnostic_names_additions_removals_and_moves():
    from streamlit_app.services import stroke_model_training_service as MT
    frozen = {"train_groups": ["a", "b", "c"], "validation_groups": ["d"], "test_groups": ["e"]}
    live = {"train_groups": ["a", "e", "f"], "validation_groups": ["c"], "test_groups": ["b"]}
    ch = MT.split_changes(frozen, live)
    assert ch["added"] == ["f"] and ch["removed"] == ["d"]
    assert ch["moved"] == {"b": {"frozen": "TRAIN", "live": "TEST"},
                           "c": {"frozen": "TRAIN", "live": "VALIDATION"},
                           "e": {"frozen": "TEST", "live": "TRAIN"}}
    assert ch["moved_into_test_from_train"] == ["b"], "a train session now in test is the hazard"
    assert MT.split_changes(frozen, frozen)["moved"] == {}
    stored = {"train_groups": 63, "checksums": {"split_plan": "x", "class_counts": "y"},
              "created_at": "t1", "reproducibility_digest": "d1"}
    live_body = {"train_groups": 65, "checksums": {"split_plan": "z", "class_counts": "y"},
                 "created_at": "t2", "reproducibility_digest": "d2"}
    assert MT.freeze_field_differences(stored, live_body) == ["checksums.split_plan",
                                                              "train_groups"]


def test_02_a_stale_freeze_always_blocks_training_and_is_never_re_frozen():
    """Environment-independent: whether or not the live data has moved since the freeze, a
    mismatch blocks training, and nothing re-freezes. (The four pre-existing tests that assert
    the REAL freeze is consistent fail because the live split moved; see the reports.)"""
    from streamlit_app.services import stroke_model_training_service as MT
    freeze_path = os.path.join(ROOT, "STROKE_DATASET_FREEZE_MANIFEST.json")
    before = _sha(freeze_path)
    c = MT.manifest_consistency()
    gate = MT.training_gate()
    assert gate["training_permitted"] is False
    if not c["consistent"]:
        assert gate["first_blocker"] == "FREEZE_MANIFEST_STALE"
        assert c["problems"] and c["differing_fields"], "a stale freeze must say what moved"
    with open(freeze_path, encoding="utf-8") as fh:
        assert json.load(fh)["reproducibility_digest"] == FROZEN_DATASET_DIGEST
    assert _sha(freeze_path) == before, "checking consistency must not touch the freeze"


# ==================================================================== B: acceptance criteria
def test_03_the_real_criteria_are_proposed_and_name_the_two_missing_owner_decisions():
    doc = ACR.load()
    assert doc["status"] == "PROPOSED_NOT_APPROVED"
    assert ACR.missing_decisions(doc) == ["per_class_recall.floor", "abstention_rate.ceiling"]
    assert ACR.validate(doc, _policy()) == ["OWNER_DECISION_MISSING:per_class_recall.floor",
                                           "OWNER_DECISION_MISSING:abstention_rate.ceiling"], \
        "apart from the owner's two decisions the proposal is complete"
    st = ACR.state(requirements=_policy(), freeze=HF.status())
    assert st["state"] == "PROPOSED"
    crit = doc["criteria"]
    for section in ("evaluation_set", "uncertain_and_unlabelable", "per_class_recall",
                    "abstention_rate", "failure_conditions", "hard_gates"):
        assert crit[section], section
    assert crit["per_class_recall"]["hard_gate"] is True and \
        crit["abstention_rate"]["hard_gate"] is True
    assert "abstention" in crit["per_class_recall"]["definition"]
    assert "excluded" in crit["uncertain_and_unlabelable"]["rule"]


def test_04_missing_malformed_out_of_range_and_contradictory_criteria_are_rejected():
    pol = _policy()
    assert ACR.validate(_criteria(), pol) == [], "the synthetic complete criteria validate"
    cases = {
        "OWNER_DECISION_MISSING:per_class_recall.floor": {"criteria.per_class_recall.floor": None},
        "OWNER_DECISION_MISSING:abstention_rate.ceiling": {"criteria.abstention_rate.ceiling":
                                                           None},
        "MALFORMED:per_class_recall.floor": {"criteria.per_class_recall.floor": "0.8"},
        "MALFORMED:abstention_rate.ceiling": {"criteria.abstention_rate.ceiling": True},
        "OUT_OF_RANGE:per_class_recall.floor": {"criteria.per_class_recall.floor": 1.0},
        "OUT_OF_RANGE:abstention_rate.ceiling": {"criteria.abstention_rate.ceiling": 1.2},
        "SECTION_MISSING:uncertain_and_unlabelable": {"criteria.uncertain_and_unlabelable":
                                                      _DELETE},
        "DEFINITION_MISSING:abstention_rate": {"criteria.abstention_rate.definition": ""},
        "CONTRADICTORY:per_class_recall_MUST_BE_A_HARD_GATE": {
            "criteria.per_class_recall.hard_gate": False},
        "HARD_GATE_UNDEFINED:speed": {"criteria.hard_gates": ["evaluation_set",
                                                              "per_class_recall",
                                                              "abstention_rate", "speed"]},
        "CONTRADICTS_REQUIREMENTS_POLICY:heldout_examples_per_class_minimum": {
            "criteria.evaluation_set.heldout_examples_per_class_minimum": 100},
        "CONTRADICTS_REQUIREMENTS_POLICY:heldout_independent_sessions_minimum": {
            "criteria.evaluation_set.heldout_independent_sessions_minimum": 5},
        "SCHEMA_NOT_stroke_acceptance_criteria/2": {"schema": "stroke_acceptance_criteria/1"},
        "NO_CRITERIA_VERSION": {"criteria_version": ""},
    }
    for want, over in cases.items():
        got = ACR.validate(_criteria(**over), pol)
        assert want in got, (want, got)
    assert "MALFORMED:per_class_recall.floor" in ACR.validate(
        _criteria(**{"criteria.per_class_recall.floor": math.nan}), pol)
    assert ACR.validate(None) == ["NO_ACCEPTANCE_CRITERIA_DOCUMENT"]


def test_05_a_document_claiming_approval_is_not_an_approval():
    """`status: APPROVED`, `approved_by`, a name: none of it is an approval record."""
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = GV.Governance(w["reviewers"], w["ledger"])
        doc = _criteria(**{"status": "APPROVED", "approved_by": "own1",
                           "approved_at": FX.ISO})
        FX.write(d, "criteria.json", doc)
        st = ACR.state(w["acceptance_criteria"], FX.requirements_policy(), HF.status(w, gov))
        assert st["state"] == "VALID", "valid is not frozen: only the freeze record approves"
        assert HF.status(w, gov)["status"] == "NOT_APPROVED"
        pol = FX.requirements_policy()
        pol.update(status="APPROVED", approved_by="own1", approved_at=FX.ISO)
        FX.write(d, "requirements.json", pol)
        assert TG.approved_requirements(w, gov)[1]["status"] == "NOT_APPROVED"
        # plain JSON written where each approval log lives approves nothing
        for key in ("contract_approvals", "requirements_approvals", "heldout_freeze",
                    "dataset_approvals"):
            FX.write(os.path.dirname(w[key]), os.path.basename(w[key]),
                     {"approved_by": "own1", "approved_at": FX.ISO})
        assert AC.approval_status(CONTRACT, w["contract_approvals"], w["reviewers"],
                                  w["ledger"])["status"] != "APPROVED"
        assert TG.approved_requirements(w, gov)[1]["status"] != "APPROVED"
        assert HF.status(w, gov)["status"] != "APPROVED"
        assert GV.ApprovalLog(w["dataset_approvals"], GV.REQUIREMENTS_APPROVE, gov).status(
            "x", "0" * 64)["status"] != "APPROVED"
        FX.write(os.path.dirname(w["rights_reviews"]), os.path.basename(w["rights_reviews"]),
                 {"content_sha256": FX.sha(0), "decision": "RIGHTS_CLEARED",
                  "approved_by": "own1"})
        rr = RR.RightsReviews(w["rights_reviews"], w["reviewers"], w["ledger"])
        assert rr.current(FX.sha(0), None)["state"] in ("BROKEN", "INVALID")


def test_06_owner_values_are_recorded_only_by_the_owner_validated_and_never_over_a_freeze():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d)
        gov = GV.Governance(w["reviewers"], w["ledger"])
        path = FX.write(d, "criteria_open.json", ACR.load())          # the real, open proposal
        pol = FX.requirements_policy()
        args = dict(recall_floor=0.6, abstention_ceiling=0.15,
                    criteria_version="nine_class_acceptance_criteria/2-owner",
                    reference="owner decision note", path=path, requirements=pol)
        before = _sha(path)
        for by, why in (("own1", "exactly PROJECT_OWNER"),
                        ("project owner", "exactly PROJECT_OWNER")):
            _raises(lambda: ACR.record_owner_values(authorised_by=by, **args), ValueError, why)
        _raises(lambda: ACR.record_owner_values(authorised_by=GV.OWNER,
                                                **{**args, "reference": " "}),
                ValueError, "reference")
        for floor, ceiling in ((1.0, 0.1), (0.5, 1.0), ("high", 0.1)):
            _raises(lambda: ACR.record_owner_values(authorised_by=GV.OWNER, **{
                **args, "recall_floor": floor, "abstention_ceiling": ceiling}),
                ValueError, "do not validate")
        assert _sha(path) == before, "every refusal left the document untouched"
        out = ACR.record_owner_values(authorised_by=GV.OWNER, **args)
        doc = ACR.load(path)
        assert doc["criteria"]["per_class_recall"]["floor"] == 0.6
        assert doc["criteria"]["abstention_rate"]["ceiling"] == 0.15
        assert doc["values_recorded"]["previous_sha256"] == before == out["previous_sha256"]
        assert ACR.state(path, pol, HF.status(w, gov))["state"] == "VALID", \
            "recorded is not approved"
        _raises(lambda: ACR.record_owner_values(authorised_by=GV.OWNER, freeze_status={
            "status": "APPROVED"}, **args), ValueError, "frozen")


# ==================================================================== C: who may do what
def test_07_the_role_action_matrix_allows_exactly_the_permitted_actors():
    with tempfile.TemporaryDirectory() as d:
        w = FX.world(d, approve_contract=False)
        gov = GV.Governance(w["reviewers"], w["ledger"])
        store = AS.Store(os.path.join(d, "labels.jsonl"), sandbox=True,
                         approvals_path=w["contract_approvals"], registry_path=w["reviewers"],
                         ledger_path=w["ledger"])
        approve = lambda who: AC.approve(CONTRACT, approver=who, reference=FX.REF,  # noqa: E731
                                         approvals_path=os.path.join(d, "ap_%s.jsonl" % who),
                                         registry_path=w["reviewers"], ledger_path=w["ledger"])
        decide = lambda who: RR.RightsReviews(os.path.join(d, "rr_%s.jsonl" % who),  # noqa
                                              w["reviewers"], w["ledger"]).record(
            content_sha256=FX.sha(1), decision="REJECTED", reviewer=who, evidence_reference="e")
        frame = iter(range(1000, 2000, 10))

        def label(who, p):
            f = next(frame)
            if p == "ADJUDICATION":
                store.append(FX.record("smash", p=1, who="ann1", frame=f, contract=CONTRACT))
                store.append(FX.record("drop", p=2, who="ann2", frame=f, contract=CONTRACT))
                rec = FX.record("smash", p=p, who=who, frame=f, contract=CONTRACT)
                rec["adjudication_reason"] = "r"
                return store.append(rec)
            return store.append(FX.record("smash", p=p, who=who, frame=f, contract=CONTRACT))
        actions = {
            "approve_contract": (approve, {"own1"}),
            "rights_decision": (decide, {"rev1"}),
            "label_pass_1": (lambda who: label(who, 1), {"ann1", "ann3"}),
            "label_pass_2": (lambda who: label(who, 2), {"ann2", "ann3"}),
            "adjudicate": (lambda who: label(who, "ADJUDICATION"), {"adj1"}),
        }
        actors = ["ann1", "ann2", "ann3", "adj1", "rev1", "own1", "own2", "old1", "anon",
                  "ghost", GV.OWNER]
        seen = {}
        for name, (act, allowed) in actions.items():
            for who in actors:
                try:
                    act(who)
                    ok = True
                except ValueError:
                    ok = False
                seen[(name, who)] = ok
                assert ok == (who in allowed), (name, who, ok)
        assert sum(seen.values()) == sum(len(a) for _, a in actions.values())
        assert not gov.unauthorised_grants()


# ==================================================================== D: one versioned contract
def test_08_every_layer_uses_the_same_nine_classes_ids_and_order():
    import yaml
    nine = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
            "low_serve"]
    with open(os.path.join(ROOT, "config", "stroke_taxonomy.production.json"),
              encoding="utf-8") as fh:
        prod = json.load(fh)
    with open(os.path.join(ROOT, "config", "stroke_taxonomy.dataset.json"),
              encoding="utf-8") as fh:
        dataset = json.load(fh)
    with open(os.path.join(ROOT, "config", "stroke_training.production.yaml"),
              encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    assert [c["name"] for c in prod["classes"]] == nine
    assert [c["id"] for c in prod["classes"]] == list(range(9))
    assert list(dataset["classes"]) == nine
    assert LB.classes() == nine and LB.label_to_index() == {c: i for i, c in enumerate(nine)}
    assert [(c["id"], c["name"]) for c in CONTRACT["classes"]] == list(enumerate(nine))
    assert AC.canonical_class_ids() == dict(enumerate(nine))
    # versions: the label vocabulary and the id-bearing file carry different version NAMES for
    # the same ordered list; each layer names the one it reads, and the lists are pinned equal
    assert CONTRACT["taxonomy_version"] == LB.TAXONOMY_VERSION == dataset["taxonomy_version"]
    assert cfg["taxonomy"]["version"] == prod["taxonomy_version"]
    assert cfg["taxonomy"]["config"] == "config/stroke_taxonomy.production.json"
    assert cfg["taxonomy"]["class_count"] == 9 and cfg["model"]["features_per_frame"] == 104
    with open(os.path.join(ROOT, "outputs", "stroke_classification", "evaluation_protocol.json"),
              encoding="utf-8") as fh:
        proto = json.load(fh)
    assert proto["class_mapping_sha256"] == hashlib.sha256(json.dumps(nine).encode()).hexdigest()
    # inference refuses a checkpoint whose classes or taxonomy differ
    from src.stroke_temporal import classifier as CL
    from src.stroke_temporal import inference as INF
    src = open(INF.__file__, encoding="utf-8").read()
    assert "payload.get(\"taxonomy_version\") != LB.TAXONOMY_VERSION" in src
    assert "list(payload.get(\"classes\") or []) != LB.classes()" in src
    assert CL.__file__ and "self.classes = LB.classes()" in open(CL.__file__,
                                                               encoding="utf-8").read()
    # keyboard keys are keys: 1-9 in the app, ids 0-8 in every record
    app = open(os.path.join(ROOT, "streamlit_app", "manual_stroke_annotation_app.py"),
               encoding="utf-8").read()
    assert '("1", "Smash")' in app and '("9", "Low Serve")' in app


def test_09_contradictory_labels_and_class_assignments_are_rejected_not_guessed():
    rec = FX.record("smash", contract=CONTRACT)
    rec["label"]["class_id"] = 1                                  # id 1 is drop, name says smash
    assert "CLASS_NAME_DOES_NOT_MATCH_ID" in AC.validate_label(rec, CONTRACT)
    for bad_id in (9, -1, True, "0"):
        r = FX.record("smash", contract=CONTRACT)
        r["label"]["class_id"] = bad_id
        assert AC.validate_label(r, CONTRACT), bad_id
    both = FX.record("smash", contract=CONTRACT)
    both["label"]["review_state"] = "UNCERTAIN"
    assert "EXACTLY_ONE_OF_CLASS_OR_REVIEW_STATE" in AC.validate_label(both, CONTRACT)
    _raises(lambda: AC.map_review_term({"review_state": "UNKNOWN", "between": ["smash", "drop"]}),
            ValueError, "AMBIGUOUS")
    merged = json.loads(json.dumps(CONTRACT))
    merged["classes"][1]["name"] = "smash"                        # two classes merged into one
    assert AC.validate(merged), "a merged class list must be refused"


# ==================================================================== E: dataset configuration
def test_10_neither_the_live_nor_the_proposed_training_config_can_unlock_training():
    import stroke_readiness_diagnostic as SRD
    legacy = SRD.legacy_split()
    assert legacy["exists"] and legacy["usable_for_nine_class_production_training"] is False
    assert set(legacy["classes_with_zero_examples"]) >= {"high_serve", "low_serve"}
    prop = SRD.proposed_config()
    assert prop["target_exists"] is False and prop["applied_to_the_live_config"] is False
    assert prop["gate_if_applied"]["verdict"] == "BLOCKED"
    assert prop["gate_if_applied"]["training_config"] == "PASS", \
        "the proposal fixes only the pointer; every data requirement still blocks"
    assert "dataset_manifest" in prop["gate_if_applied"]["still_failing"]
    blob = json.dumps(legacy)
    assert "-vs.-" not in blob and "matches\": [" not in blob,         "match names (which carry player names) are counted, never reported"


def test_11_training_and_evaluation_stop_before_any_data_or_weights():
    import stroke_readiness_diagnostic as SRD
    weights = sorted(n for base, _, names in os.walk(os.path.join(ROOT, "outputs",
                                                                   "stroke_models"))
                     for n in names)
    tr = SRD.guarded_training()
    assert tr["refused"] and tr["train_fn_called"] is False
    ev = SRD.evaluation()
    assert ev["exit"] == 2 and "NO_APPROVED_ACCEPTANCE_CRITERIA" in ev["reasons"]
    assert any(r.startswith("ACCEPTANCE_CRITERIA_INVALID:OWNER_DECISION_MISSING")
               for r in ev["reasons"])
    assert sorted(n for base, _, names in os.walk(os.path.join(ROOT, "outputs",
                                                                "stroke_models"))
                  for n in names) == weights, "no model file appeared"


def test_12_the_cli_reports_the_four_policy_states_and_refuses_owner_acts_without_confirm():
    cli = [sys.executable, "-X", "utf8",
           os.path.join(ROOT, "scripts", "stroke_annotation_governance.py")]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    before = _sha(ACR.PATH)
    r = subprocess.run(cli + ["status"], capture_output=True, text=True, cwd=ROOT, env=env)
    states = json.loads(r.stdout)["policy_states"]
    assert states["requirements_policy"]["approval_record"] == "NOT_APPROVED"
    assert states["acceptance_criteria"]["state"] == "PROPOSED"
    assert states["heldout_freeze_record"] == "NOT_APPROVED"
    r = subprocess.run(cli + ["criteria-check"], capture_output=True, text=True, cwd=ROOT,
                       env=env)
    assert r.returncode == 1 and json.loads(r.stdout)["owner_decisions_missing"]
    r = subprocess.run(cli + ["set-acceptance-values", "--recall-floor", "0.5",
                              "--abstention-ceiling", "0.2", "--criteria-version", "x",
                              "--authorised-by", GV.OWNER, "--reference", "r"],
                       capture_output=True, text=True, cwd=ROOT, env=env)
    assert r.returncode == 2 and "refused" in r.stdout
    assert _sha(ACR.PATH) == before, "the real criteria were not touched"


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
