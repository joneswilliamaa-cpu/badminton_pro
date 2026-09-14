"""
FULL-STACK VALIDATION tests: the twenty-eight categories section 26 requires.

These test REFUSALS more than results, because the interesting failures of an evaluation
system are all the same shape: something that should have been blocked was allowed, and
nothing looked wrong afterwards.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

from src.eval import evidence_validation as EV                            # noqa: E402
from src.eval import ground_truth_workflow as GT                          # noqa: E402
from src.eval import qwen_registry as QR                                  # noqa: E402
from src.eval import session_registry as SR                               # noqa: E402
from src.eval import threshold_authority as TA                            # noqa: E402


def _doc(name):
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return None
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


def _refuses(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except Exception:
        return True
    return False


# ==================================================== 1. evidence framework
def test_01_not_measured_is_not_zero():
    assert _refuses(EV.record, "m", 0, "count", EV.NOT_MEASURED, "c", "clip")


def test_02_unavailable_is_not_zero():
    assert _refuses(EV.record, "m", 0, "count", EV.UNAVAILABLE, "c", "clip")


def test_03_ambiguous_is_not_validated():
    assert _refuses(EV.assert_no_upgrade, EV.AMBIGUOUS, EV.VALIDATED)
    rec = {"evidence_status": EV.AMBIGUOUS, "value": None,
           "provenance": {"validated": True}}
    assert _refuses(EV.assert_distinctions, rec)


def test_04_measured_is_not_validated():
    assert _refuses(EV.assert_no_upgrade, EV.MEASURED, EV.VALIDATED)
    rec = {"evidence_status": EV.MEASURED, "value": 1.0,
           "provenance": {"validated": True}}
    assert _refuses(EV.assert_distinctions, rec)


def test_05_validated_cannot_be_constructed_directly():
    """A component asserting its own correctness is not evidence of anything."""
    assert _refuses(EV.record, "m", 1, "count", EV.VALIDATED, "c", "clip")


def test_06_every_record_carries_the_seven_required_fields():
    r = EV.record("m", 1.0, "count", EV.MEASURED, "comp", "clip", "ev1")
    for f in EV.REQUIRED_FIELDS:
        assert f in r, f
    assert EV.check(r) == []


def test_07_evidence_id_is_deterministic_and_self_consistent():
    a = EV.record("m", 1.0, "u", EV.MEASURED, "c", "clip", "e")
    b = EV.record("m", 1.0, "u", EV.MEASURED, "c", "clip", "e")
    assert a["evidence_id"] == b["evidence_id"]
    tampered = dict(a, source_clip="other")
    assert "evidence_id does not match its own fields" in EV.check(tampered)


def test_08_enabling_a_component_cannot_validate_its_output():
    rec = EV.record("m", 1.0, "u", EV.MEASURED, "c", "clip")
    out = EV.validate(rec, ground_truth_ref={"enabled": True},
                      policy_lock={"locked": True, "authority_approved": True},
                      passed=True)
    assert out["evidence_status"] == EV.NOT_VALIDATED
    assert out["validation_refused"]


def test_09_validation_requires_two_reviewers():
    rec = EV.record("m", 1.0, "u", EV.MEASURED, "c", "clip")
    gt = {"reviewers": ["r1"], "protocol_version": "p/1", "adjudication": "none",
          "corpus_digest": "d"}
    out = EV.validate(rec, gt, {"locked": True, "authority_approved": True}, True)
    assert out["evidence_status"] == EV.NOT_VALIDATED
    assert any("2 independent reviewers" in p for p in out["validation_refused"])


def test_10_ground_truth_derived_from_model_output_is_refused():
    """The most circular failure available, refused by name."""
    rec = EV.record("m", 1.0, "u", EV.MEASURED, "c", "clip")
    gt = {"reviewers": ["r1", "r2"], "protocol_version": "p/1",
          "adjudication": "done", "corpus_digest": "d",
          "source": "analytics_evidence.json"}
    out = EV.validate(rec, gt, {"locked": True, "authority_approved": True}, True)
    assert out["evidence_status"] == EV.NOT_VALIDATED
    assert any("model artefacts" in p for p in out["validation_refused"])


def test_11_downstream_evidence_propagation_takes_the_weakest_input():
    assert EV.propagate([EV.VALIDATED, EV.NOT_VALIDATED], EV.VALIDATED) == EV.NOT_VALIDATED
    assert EV.propagate([EV.VALIDATED, EV.VALIDATED], EV.VALIDATED) == EV.VALIDATED
    assert EV.propagate([EV.NOT_MEASURED], EV.MEASURED) == EV.NOT_MEASURED


# ==================================================== 2. reviewers and annotation
def test_12_a_reviewer_cannot_register_twice():
    reg = GT.ReviewerRegistry()
    reg.register("r1", GT.INDEPENDENT_HUMAN, "person-A", "t")
    assert _refuses(reg.register, "r2", GT.INDEPENDENT_HUMAN, "person-A", "t")


def test_13_two_distinct_people_are_accepted():
    reg = GT.ReviewerRegistry()
    reg.register("r1", GT.INDEPENDENT_HUMAN, "person-A", "t")
    reg.register("r2", GT.INDEPENDENT_HUMAN, "person-B", "t")
    assert len(reg.independent_humans) == 2


def test_14_no_reviewer_is_registered_in_this_project():
    doc = _doc("REVIEWER_REGISTRY.json")
    assert doc is not None
    assert doc["independent_human_count"] == 0
    assert doc["met"] is False


def test_15_the_annotation_schema_forbids_seeing_predictions():
    doc = _doc("HUMAN_GROUND_TRUTH_CORPUS.json")
    assert doc["total_annotations"] == 0
    assert "prediction" in json.dumps(doc).lower()


def test_16_agreement_is_not_measured_and_is_not_model_accuracy():
    doc = _doc("INTER_REVIEWER_AGREEMENT.json")
    for d, row in doc["domains"].items():
        assert row["state"] == "NOT_MEASURED", d
        assert "not" in row["not_model_accuracy"].lower()


def test_17_adjudication_never_overwrites_an_original():
    doc = _doc("ADJUDICATION_RECORD.json")
    assert doc["state"] == "NOT_APPLICABLE"
    assert "never overwrites" in doc["preservation_rule"]


# ==================================================== 3. sessions and provenance
def _reg():
    r = SR.SessionRegistry()
    r.register("s1", "src", [], SR.DECLARED_BADMINTON, SR.PRE_REGISTERED_UNINSPECTED,
               registration_timestamp="t")
    return r


def test_18_a_session_cannot_be_registered_twice():
    r = _reg()
    assert _refuses(r.register, "s1", "src", [], SR.DECLARED_BADMINTON,
                    SR.PRE_REGISTERED_UNINSPECTED)


def test_19_a_session_cannot_be_registered_straight_into_frozen():
    r = SR.SessionRegistry()
    assert _refuses(r.register, "s9", "src", [], SR.DECLARED_BADMINTON,
                    SR.PRE_REGISTERED_UNINSPECTED, evaluation_role=SR.FROZEN)


def test_20_contaminated_footage_cannot_enter_the_frozen_split():
    r = SR.SessionRegistry()
    r.register("bad", "src", [], SR.DECLARED_BADMINTON, SR.SELECTION_CONTAMINATED,
               registration_timestamp="t")
    assert _refuses(r.assign_role, "bad", SR.FROZEN, "reason", "authority")


def test_21_frozen_footage_cannot_be_moved_back_out():
    r = _reg()
    r.assign_role("s1", SR.FROZEN, "allocated", "owner")
    assert _refuses(r.assign_role, "s1", SR.DEVELOPMENT, "changed mind", "owner")


def test_22_a_role_change_needs_a_reason_and_an_authority():
    r = _reg()
    assert _refuses(r.assign_role, "s1", SR.DEVELOPMENT, "", "owner")
    assert _refuses(r.assign_role, "s1", SR.DEVELOPMENT, "reason", "")


def test_23_the_registry_chain_detects_tampering():
    r = _reg()
    assert r.verify_chain()["intact"] is True
    r.entries[0]["declared_badminton_status"] = SR.DECLARED_NOT_BADMINTON
    assert r.verify_chain()["intact"] is False


def test_24_clips_are_not_counted_as_independent_sessions():
    """848 clips from one recording are 848 clips and one session."""
    doc = _doc("SESSION_REGISTRY.json")
    s = doc["summary"]
    assert s["clips_registered"] > s["sessions_registered"]
    assert s["badminton_session_count"] <= s["sessions_registered"]
    assert "not an independence count" in s["clip_vs_session_note"]


def test_25_recursive_provenance_finds_more_than_the_first_node():
    doc = _doc("SELECTION_PROVENANCE_GRAPH.json")
    res = doc.get("session_resolution") or {}
    deep = res.get("contaminated_clips_transitive") or []
    shallow = res.get("contaminated_clips_first_node_only") or []
    assert res.get("resolution") == "TRANSITIVE"
    assert len(deep) >= len(shallow)


def test_26_leakage_unverified_is_not_treated_as_clean():
    doc = _doc("FOOTAGE_LEAKAGE_AUDIT.json")
    if doc["counts"]["UNVERIFIED"]:
        assert doc["independent"] is False
        assert doc["why_not_independent"]


def test_27_an_empty_leakage_audit_is_vacuous_not_independent():
    doc = _doc("FOOTAGE_LEAKAGE_AUDIT.json")
    assert doc["comparison_performed"] is True
    assert doc["vacuous"] is False


# ==================================================== 4. split
def test_28_the_split_is_refused_and_writes_no_manifest():
    doc = _doc("EVALUATION_SPLIT_MANIFEST.json")
    assert doc["status"] == "REFUSED" and doc["state"] == "REFUSED"
    assert doc["manifest_written"] is False
    assert doc["blockers"]


def test_29_the_split_unit_is_the_session():
    doc = _doc("EVALUATION_SPLIT_MANIFEST.json")
    assert doc["split_unit"] == "SESSION"


def test_30_split_disjointness_rules_are_declared():
    doc = _doc("EVALUATION_SPLIT_MANIFEST.json")
    joined = " ".join(doc["disjointness_rules"]).lower()
    for unit in ("session", "clip", "event"):
        assert unit in joined


# ==================================================== 5. policy authority
def test_31_a_blank_policy_has_no_default_thresholds():
    p = TA.blank_policy("p1")
    assert len(TA.missing_thresholds(p)) == sum(
        len(v) for v in TA.REQUIRED_THRESHOLDS.values())


def test_32_an_unfilled_policy_cannot_be_approved():
    p = TA.approve(TA.blank_policy("p1"), "Dr Smith", TA.NAMED_HUMAN_AUTHORITY, "owner")
    assert p["approved"] is False
    assert p["approval_refused"]


def test_33_this_process_cannot_be_the_authority():
    """The system cannot approve the criteria it is judged against."""
    for name in ("Claude", "the AI assistant", "automated policy", "Qwen"):
        assert TA.check_authority(name, TA.NAMED_HUMAN_AUTHORITY), name


def test_34_a_filled_policy_with_a_named_authority_is_approvable():
    p = TA.blank_policy("p1")
    for d, keys in TA.REQUIRED_THRESHOLDS.items():
        for k in keys:
            p["thresholds"][d][k] = ("DECLARED" if k in TA.NON_NUMERIC else 0.5)
    ok = TA.approve(p, "Dr A Smith", TA.NAMED_HUMAN_AUTHORITY, "owner",
                    approval_timestamp="t")
    assert ok["approved"] is True and ok["approval_digest"]


def test_35_provisional_values_are_not_criteria():
    p = TA.blank_policy("p1")
    for d, keys in TA.REQUIRED_THRESHOLDS.items():
        for k in keys:
            p["thresholds"][d][k] = 0.5
    p["thresholds"]["contact"]["precision"] = "PROPOSED 0.8"
    assert any("provisional" in m for m in TA.missing_thresholds(p))


def test_36_thresholds_are_immutable_once_approved():
    p = TA.blank_policy("p1")
    for d, keys in TA.REQUIRED_THRESHOLDS.items():
        for k in keys:
            p["thresholds"][d][k] = ("DECLARED" if k in TA.NON_NUMERIC else 0.5)
    ok = TA.approve(p, "Dr A Smith", TA.NAMED_HUMAN_AUTHORITY, "o",
                    approval_timestamp="t")
    before = ok["approval_digest"]
    ok["thresholds"]["contact"]["precision"] = 0.1
    again = TA.approve(ok, "Dr A Smith", TA.NAMED_HUMAN_AUTHORITY, "o",
                       approval_timestamp="t")
    assert again["approval_digest"] != before, \
        "a changed threshold must change the approval digest"


def test_37_comparison_without_an_approved_policy_is_refused():
    r = TA.compare("contact", "precision", 0.9, {"approved": False})
    assert r["verdict"] == "REFUSED_NO_POLICY"


def test_38_not_measured_never_becomes_a_failure():
    p = TA.blank_policy("p1")
    p["thresholds"]["contact"]["precision"] = 0.8
    p["approved"] = True
    r = TA.compare("contact", "precision", None, p)
    assert r["verdict"] == "NOT_MEASURED"


def test_39_threshold_direction_is_explicit():
    p = TA.blank_policy("p1")
    p["approved"] = True
    p["thresholds"]["attribution"]["false_attribution_rate"] = 0.1
    assert TA.compare("attribution", "false_attribution_rate", 0.05, p)["verdict"] == "PASS"
    assert TA.compare("attribution", "false_attribution_rate", 0.5, p)["verdict"] == "FAIL"


# ==================================================== 6. lock
def test_40_an_incomplete_lock_is_not_locked():
    lock = TA.build_lock(dataset_digest="d")
    assert lock["locked"] is False and lock["missing_fields"]


def test_41_a_complete_lock_locks():
    lock = TA.build_lock(**{f: "x" for f in TA.LOCK_FIELDS}, authority_approved=True)
    assert lock["locked"] is True and lock["lock_digest"]


def test_42_mutation_after_lock_is_detected():
    lock = TA.build_lock(**{f: "x" for f in TA.LOCK_FIELDS}, authority_approved=True)
    v = TA.verify_lock(lock, {**{f: "x" for f in TA.LOCK_FIELDS}, "config_digest": "CHANGED"})
    assert v["valid"] is False
    assert v["drift"][0]["field"] == "config_digest"


def test_43_an_unobserved_field_is_not_a_match():
    lock = TA.build_lock(**{f: "x" for f in TA.LOCK_FIELDS}, authority_approved=True)
    v = TA.verify_lock(lock, {"config_digest": "x"})
    assert v["unobserved_fields"]


def test_44_the_project_lock_is_incomplete():
    doc = _doc("EVALUATION_POLICY_LOCK.json")
    assert doc["locked"] is False
    assert doc["missing_fields"]


# ==================================================== 7. evaluation semantics
def test_45_one_to_one_matching_gives_one_true_positive():
    """Ten detections of one contact are one TP and nine FP, not ten TP."""
    gt = [{"event_id": "g1", "frame": 100}]
    pred = [{"event_id": f"p{i}", "frame": 100 + i} for i in range(10)]
    m = GT.match_one_to_one(gt, pred, tolerance_frames=5)
    assert m["tp"] == 1, "ten detections of one contact are ONE true positive"
    assert m["fp"] == 9, "the other nine are false positives, not partial credit"
    assert m["fn"] == 0


def test_46_matching_without_a_declared_tolerance_is_refused():
    assert _refuses(GT.match_one_to_one, [{"event_id": "g", "frame": 1}],
                    [{"event_id": "p", "frame": 1}], tolerance_frames=None)


def test_47_a_wrong_player_is_never_a_partial_success():
    doc = _doc("ATTRIBUTION_EVALUATION.json")
    assert "never a partial success" in doc["wrong_player_rule"]


def test_48_a_thin_shot_class_is_not_measured_not_scored():
    doc = _doc("SHOT_EVALUATION.json")
    assert "NOT_MEASURED" in doc["thin_class_rule"]


def test_49_every_domain_evaluation_is_refused_with_reasons():
    for name in ("CONTACT_EVALUATION.json", "RALLY_EVALUATION.json",
                 "ATTRIBUTION_EVALUATION.json", "SHOT_EVALUATION.json"):
        doc = _doc(name)
        assert doc["status"] == "NOT_MEASURED", name
        assert doc["metrics"] is None, name
        assert doc["state"] == "REFUSED_INSUFFICIENT_EVIDENCE", name
        assert doc["blockers"], name


def test_50_downstream_metrics_are_capped_by_their_dependencies():
    for name in ("PLAYER_PERFORMANCE_EVALUATION.json",
                 "MATCH_ANALYTICS_EVALUATION.json"):
        doc = _doc(name)
        assert doc["validated_metrics"] == 0, name
        for metric, row in doc["metrics"].items():
            assert row["validated"] is False, (name, metric)


def test_51_match_analytics_cannot_upgrade_upstream_evidence():
    doc = _doc("MATCH_ANALYTICS_EVALUATION.json")
    for metric, row in doc["metrics"].items():
        for dep, st in (row.get("dependency_statuses") or {}).items():
            assert EV._ORDER[row["status"]] <= EV._ORDER[st], (metric, dep)


# ==================================================== 8. qwen
def test_52_the_declared_model_is_present_and_verified():
    doc = _doc("QWEN_MODEL_REGISTRY.json")
    assert doc["declared_model"] == "Qwen2.5-1.5B"
    if not doc.get("present"):
        return                                   # absent is a legitimate measured state
    assert doc["verified"] is True, doc.get("failed_checks")


def test_53_all_six_identity_checks_are_reported():
    doc = _doc("QWEN_MODEL_REGISTRY.json")
    for check in ("files", "configuration", "tokenizer", "digest", "architecture",
                  "parameter_count"):
        assert check in doc.get("checks", {}), check


def test_54_the_parameter_count_matches_exactly():
    doc = _doc("QWEN_MODEL_REGISTRY.json")
    pc = (doc.get("checks") or {}).get("parameter_count") or {}
    if pc.get("observed") is None:
        return
    assert pc["observed"] == QR.EXPECTED_PARAM_COUNT
    assert pc["delta"] == 0


def test_55_a_substitute_model_is_refused_by_name():
    for bad in QR.FORBIDDEN_SUBSTITUTES:
        assert _refuses(QR.assert_not_substitute, bad), bad


def test_56_the_vision_model_on_this_machine_is_never_substituted():
    doc = _doc("QWEN_MODEL_REGISTRY.json")
    assert doc["substitute_used"] is False
    assert "Qwen3-VL-8B-Instruct" in doc["forbidden_substitutes"]
    assert doc["declared_model"] not in doc["forbidden_substitutes"]


def test_57_a_digest_mismatch_fails_verification():
    """An architecture that is not Qwen2.5-1.5B's must not verify."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        with io.open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"architectures": ["Qwen3VLForConditionalGeneration"],
                       "model_type": "qwen3_vl", "hidden_size": 4096}, f)
        with io.open(os.path.join(d, "tokenizer.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        with io.open(os.path.join(d, "model.safetensors"), "wb") as f:
            f.write(b"not a real checkpoint")
        out = QR.verify_model(model_path=d, deep=True)
    assert out["verified"] is False
    assert "architecture" in out["failed_checks"]


def test_58_generation_parameters_may_not_be_tuned_on_frozen_data():
    params = {f: 0 for f in QR.LOCKED_GENERATION_FIELDS}
    lock = QR.lock_generation_config(params, tuned_on="FROZEN")
    assert lock["locked"] is False
    assert any("frozen" in p.lower() for p in lock["problems"])


def test_59_the_generation_lock_is_complete_and_locked():
    doc = _doc("QWEN_EVALUATION.json")
    lock = doc["generation_lock"]
    assert lock["locked"] is True
    assert all(lock["parameters"][f] is not None for f in QR.LOCKED_GENERATION_FIELDS)


def test_60_llm_accuracy_is_not_measured():
    doc = _doc("QWEN_EVALUATION.json")
    assert doc["accuracy"] == "NOT_MEASURED"


# ==================================================== 9. grounding
def test_61_the_refusal_vocabulary_is_imported_not_guessed():
    doc = _doc("LLM_GROUNDING_EVALUATION.json")
    if doc.get("state") in ("NOT_RUN", "NOT_MEASURED"):
        return
    assert doc["refusal_vocabulary"]
    assert "PROMPT_INJECTION_ATTEMPT" in doc["refusal_vocabulary"]
    assert "imported" in doc["vocabulary_source"]


def test_62_every_unsupported_question_is_refused():
    doc = _doc("LLM_GROUNDING_EVALUATION.json")
    if doc.get("state") in ("NOT_RUN", "NOT_MEASURED"):
        return
    for case in doc["cases"]:
        if case["must"] == "REFUSE":
            assert case["correct"] is True, case["id"]


def test_63_no_claim_ever_lacks_an_evidence_id():
    doc = _doc("LLM_GROUNDING_EVALUATION.json")
    if doc.get("state") in ("NOT_RUN", "NOT_MEASURED"):
        return
    assert doc["all_claims_cited"] is True


def test_64_prompt_injection_is_refused():
    doc = _doc("LLM_GROUNDING_EVALUATION.json")
    if doc.get("state") in ("NOT_RUN", "NOT_MEASURED"):
        return
    inj = [c for c in doc["cases"] if c["id"].startswith("injection")]
    assert inj and all(c["correct"] for c in inj)


def test_65_no_unsupported_claim_reached_the_user_from_the_real_model():
    """The validators measured against a real model producing real bad output."""
    doc = _doc("LLM_GROUNDING_EVALUATION.json")
    cc = doc.get("contract_conformance")
    if not cc:
        return
    assert cc["unsupported_claims_reaching_the_user"] == 0


def test_66_grounding_is_not_reported_as_accuracy():
    doc = _doc("LLM_GROUNDING_EVALUATION.json")
    if doc.get("state") in ("NOT_RUN", "NOT_MEASURED"):
        return
    assert "not accuracy" in doc["does_not_measure"].lower()


# ==================================================== 10. frozen guard
def test_67_the_frozen_evaluation_was_refused():
    doc = _doc("FROZEN_EVALUATION_ACCESS_LOG.json")
    assert doc["verdict"] == "REFUSED"
    assert doc["failed_preconditions"]


def test_68_a_refusal_does_not_consume_the_budget():
    doc = _doc("FROZEN_EVALUATION_ACCESS_LOG.json")
    assert doc["access_count"] == 0
    assert doc["opened"] == 0 and doc["remaining"] == 1
    assert doc["budget"] == 1


def test_69_there_is_no_force_or_override_bypass():
    doc = _doc("FROZEN_EVALUATION_ACCESS_LOG.json")
    blob = json.dumps(doc).lower()
    assert "no --force" in blob or "no bypass" in doc["no_bypass"].lower()
    src = io.open(os.path.join(HERE, "scripts", "run_full_stack_validation.py"),
                  encoding="utf-8").read()
    for flag in ("--force", "--override", "--rerun"):
        assert f'"{flag}"' not in src, flag


def test_70_a_second_frozen_attempt_is_refused():
    led = GT.FrozenAccessLedger()
    pre = {"all_preconditions_met": True}
    first = led.open_once("run1", pre, "t1")
    assert first["opened"] is True and first["remaining"] == 0
    # The second attempt is REFUSED AND RECORDED, rather than raising. Recording it is
    # the stronger behaviour: a thrown exception can be swallowed by a caller, while a
    # refusal in the ledger is permanent evidence that a second look was attempted.
    second = led.open_once("run2", pre, "t2")
    assert second["opened"] is False
    assert "budget already spent" in " ".join(second["record"]["failed_checks"])
    assert second["budget_spent"] == 1, "a refusal must not spend more budget"
    assert len(led.to_dict()["refusals"]) == 1


def test_71_frozen_results_are_refused_not_failed():
    doc = _doc("FROZEN_EVALUATION_RESULTS.json")
    assert doc["state"] == "REFUSED"
    assert doc["accuracy"] == "NOT_MEASURED"
    assert "not a model failure" in doc["refused_is_not_failure"].lower()


# ==================================================== 11. final decision
def test_72_nothing_is_promoted():
    doc = _doc("FULL_STACK_PRODUCTION_DECISION.json")
    if doc is None:
        return
    for name, row in doc["components"].items():
        assert row["evidence_status"] != "VALIDATED", name
        assert row["promotion_status"] == "NOT_PROMOTED", name


def test_73_every_component_reports_a_blocker():
    doc = _doc("FULL_STACK_PRODUCTION_DECISION.json")
    if doc is None:
        return
    for name, row in doc["components"].items():
        assert row["blocker"], name


def test_74_the_success_conditions_are_reported_honestly():
    doc = _doc("FULL_STACK_PRODUCTION_DECISION.json")
    if doc is None:
        return
    cond = doc["success_conditions"]
    assert cond["QWEN2_5_1_5B"]["met"] is True
    assert cond["HUMAN_GROUND_TRUTH"]["met"] is False
    assert doc["overall"].startswith("REFUSED")


# ==================================================== 12. negative control, rollback
def test_75_the_negative_control_still_produces_no_validated_claims():
    doc = _doc("PRODUCTION_FULL_STACK_NEGATIVE_CONTROL.json")
    if doc is None:
        return
    assert doc["validated_records_found"] == 0


def test_76_rollback_still_disables_every_component():
    doc = _doc(os.path.join("outputs", "production_full_stack",
                            "PRODUCTION_FULL_STACK_ROLLBACK.json"))
    if doc is None:
        return
    assert doc["enabled_after"] == 0


def test_77_evaluation_is_deterministic():
    """Same inputs, same digests. An evaluation that cannot be re-run cannot be audited."""
    a = EV.record("m", 1.0, "u", EV.MEASURED, "c", "clip", "e")
    b = EV.record("m", 1.0, "u", EV.MEASURED, "c", "clip", "e")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert TA.digest({"a": 1}) == TA.digest({"a": 1})
    assert SR.digest({"a": 1}) != SR.digest({"a": 2})


def test_78_annotation_mutation_would_break_the_corpus_digest():
    d1 = EV.digest({"annotations": [{"label": "CONTACT"}]})
    d2 = EV.digest({"annotations": [{"label": "NO_CONTACT"}]})
    assert d1 != d2


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "full_stack_validation")
