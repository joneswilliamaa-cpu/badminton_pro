"""
CONTACT_EVENT_PROMOTION_POLICY_COMPLETION + PROMOTION_DECISION_LOCK + ONE_TIME_FROZEN_EVALUATION.
No GPU, no weights, no video.

ADDITIVE. No existing test file is modified and no existing assertion is weakened.

SYNTHETIC FIXTURES TEST THE GATES, NEVER THE MODEL
    Several tests build a COMPLETE policy with real-looking thresholds and a corpus with labels,
    in order to prove that the lock, the one-time frozen evaluation and the PROMOTED outcome are
    all reachable. A gate that can only ever say no is a constant, and a negative real-world
    result from a constant is unfalsifiable.

    Every one of those fixtures lives in a temporary directory. None is written to the real
    repository, none reaches the real access log, and none changes a reported metric. The real
    decision stays REFUSED.

    The module under test never authors a threshold. `build_policy` leaves accuracy thresholds
    null; only a test fixture fills them, and only inside its own tmpdir.

THE LOAD-BEARING TESTS, and what each one would have caught:

  test_12_frozen_access_count_above_zero_is_refused
      A second look at the frozen test reported as a first look is the failure the whole design
      exists to prevent.

  test_09_changing_a_threshold_invalidates_the_lock
      If a lock survived a threshold edit, the pipeline could be run forwards, then the bar moved
      to fit the result, with the lock still asserting the bar was pre-declared.

  test_29_config_error_on_invalid_enablement
      The single most dangerous line in this repository would be one that enables the contact
      layers without a PROMOTED decision.

  test_30_the_decision_artefact_is_deterministic_and_tamper_evident
      Editing `decision` from NOT_PROMOTED to PROMOTED in a text editor must stop the digest
      reproducing, or "no override" is a convention rather than a mechanism.

  test_20_event_level_duplicates_are_collapsed
      66 packets are 45 physical events. Scoring per packet would inflate every count by 46.7%.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _runner import main                                                     # noqa: E402
from src.eval import contact_promotion_policy as PP                          # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

AUDIT = os.path.join(ROOT, "CONTACT_PROMOTION_DATA_AUDIT.json")
POLICY = os.path.join(ROOT, "CONTACT_PROMOTION_POLICY.json")
LOCK = os.path.join(ROOT, "CONTACT_PROMOTION_DECISION_LOCK.json")
INTEGRITY = os.path.join(ROOT, "CONTACT_FROZEN_INTEGRITY_AUDIT.json")
FROZEN = os.path.join(ROOT, "CONTACT_FROZEN_EVALUATION.json")
ACCESS = os.path.join(ROOT, "CONTACT_FROZEN_ACCESS_LOG.json")
DECISION = os.path.join(ROOT, "CONTACT_PROMOTION_DECISION.json")
SAFETY = os.path.join(ROOT, "outputs", "contact_promotion", "safety_regression.json")
GATE = os.path.join(ROOT, "outputs", "contact_promotion", "production_gate.json")


def read(p):
    return PP.read_json(p)


# ============================================================== a synthetic repository root
def _root(*, labels=True, reviewers=2, protocol=True, clean_split=True) -> str:
    """
    A temporary root with every artefact `audit_label_corpus` reads.

    Defaults produce a corpus that SATISFIES every prerequisite, so the pass-path is reachable.
    Each keyword switches one prerequisite off.
    """
    d = tempfile.mkdtemp(prefix="promo_policy_")
    gt = os.path.join(d, "outputs", "contact_ground_truth")
    os.makedirs(gt, exist_ok=True)
    os.makedirs(os.path.join(d, "outputs", "contact_detection", "keys"), exist_ok=True)
    os.makedirs(os.path.join(d, "src", "eval"), exist_ok=True)

    # four physical events over two clips; c3/c4 are the frozen half
    groups = {"grouping": {"packets": 6, "event_groups": 4, "max_event_span_frames": 13,
                           "groups": [
                               {"event_group_id": "eg1", "clip": "c1", "packet_count": 2,
                                "centre_frames": [100, 101], "ambiguous": False},
                               {"event_group_id": "eg2", "clip": "c2", "packet_count": 1,
                                "centre_frames": [500], "ambiguous": False},
                               {"event_group_id": "eg3", "clip": "c3", "packet_count": 2,
                                "centre_frames": [200, 201], "ambiguous": False},
                               {"event_group_id": "eg4", "clip": "c4", "packet_count": 1,
                                "centre_frames": [900], "ambiguous": False}]},
              "packet_to_event": {"p1": "eg1", "p2": "eg1", "p3": "eg2", "p4": "eg3",
                                  "p5": "eg3", "p6": "eg4"},
              "mixed_stratum_groups": [], "mixed_stratum_group_count": 0}
    frozen_clips = ["c3", "c4"]
    split = {"clip_disjoint": True, "event_groups_total": 4,
             "development": {"clips": ["c1", "c2"], "packets": 3},
             "frozen_test": {"clips": frozen_clips, "packets": 3},
             "leakage": {"event_leakage": 0, "clip_leakage": 0, "leakage_free": True},
             "packet_ids": {"development": ["p1", "p2", "p3"],
                            "frozen_test": ["p4", "p5", "p6"]}}
    # selection history: c1/c2 unless the test asks for contamination
    selection = ["c1", "c2"] if clean_split else ["c3", "c4"]
    detection = {"policy_version": "cd/1",
                 "split": {"development": selection, "validation": [],
                           "frozen_test": frozen_clips},
                 "selection_rules": {"proximity.threshold": {"split": "development"}}}

    docs = {
        "CONTACT_EVENT_GROUPS.json": groups,
        "CONTACT_SPLIT_MANIFEST.json": split,
        "CONTACT_DETECTION_MODEL.json": detection,
        "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json": {
            "policy_version": "seg/1",
            "parameter_derivation": {"max_gap_frames": {"derivation": "upstream pre 3 + post 3"}}},
        "CONTACT_INTER_REVIEWER_AGREEMENT.json": {
            "MULTI_REVIEWER_AGREEMENT": (0.82 if reviewers >= 2 else "NOT_MEASURED"),
            "agreement_statistic": "Cohen's kappa"},
        "CONTACT_ADJUDICATION.json": {
            "ADJUDICATION": ("COMPLETE" if labels else "NOT_APPLICABLE"),
            "adjudicated": (1 if labels else 0),
            "adjudications": ([{"packet_id": "p6", "final_label": "NO_CONTACT"}]
                              if labels else []),
            "original_annotations_immutable": {"immutable": True}},
        "CONTACT_GROUND_TRUTH_FINAL.json": {"unique_physical_contact_events": 4,
                                            "labels_settled": 0, "adjudications": 0},
        "CONTACT_EVALUATION_DECISION_LOCK.json": {
            "acceptance_criteria": {"source": "PROPOSED. NOT used to promote anything now.",
                                    "event_level_precision": {"minimum": 0.8}}},
    }
    for name, doc in docs.items():
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump(doc, f)
    with open(os.path.join(d, "outputs", "contact_detection", "keys", "packet_key.json"),
              "w", encoding="utf-8") as f:
        json.dump({"packets": [{"packet_id": p, "clip": c, "split": "development",
                                "sampling_stratum": "MODEL_POSITIVE"}
                               for p, c in (("p1", "c1"), ("p2", "c1"), ("p3", "c2"),
                                            ("p4", "c3"), ("p5", "c3"), ("p6", "c4"))]}, f)
    with open(os.path.join(gt, "reviewer_registry.json"), "w", encoding="utf-8") as f:
        json.dump({"reviewers": {f"R{i}": {"role": "human"} for i in range(reviewers)}}, f)
    for rel in ("CONTACT_FROZEN_ACCESS_LOG.json",
                os.path.join("outputs", "contact_ground_truth",
                             "frozen_evaluation_access_log.json")):
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p) or d, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"opened": 0, "history": [], "refusals": []}, f)
    if protocol:
        with open(os.path.join(gt, "annotation_protocol.json"), "w", encoding="utf-8") as f:
            json.dump({"temporal_precision_frames": 2,
                       "source": "fixture annotation protocol"}, f)
    if labels:
        for i, round_name in enumerate(("annotation_round_1", "annotation_round_2")):
            rd = os.path.join(gt, round_name)
            os.makedirs(rd, exist_ok=True)
            with open(os.path.join(rd, f"R{i}.json"), "w", encoding="utf-8") as f:
                json.dump({"reviewer_id": f"R{i}", "annotations": [
                    {"packet_id": "p1", "label": "CONTACT", "valid": True},
                    {"packet_id": "p3", "label": "NO_CONTACT", "valid": True},
                    {"packet_id": "p4", "label": "CONTACT", "valid": True},
                    {"packet_id": "p6", "label": "NO_CONTACT", "valid": True}]}, f)
    # a stand-in for the evaluation code files the lock digests
    for rel in (os.path.join("src", "eval", "contact_event_metrics.py"),
                os.path.join("src", "eval", "contact_promotion_policy.py")):
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write("# fixture stand-in\n")
    return d


def _complete(policy: dict) -> dict:
    """
    FIXTURE ONLY. Fill every null accuracy threshold so the lock path is reachable.

    This is what a product owner's approval would look like. The module under test never does
    this, and this function is never called against the real repository.
    """
    p = json.loads(json.dumps(policy))
    values = {"precision": 0.80, "recall": 0.70, "f1": 0.75, "decision_coverage": 0.60,
              "ambiguity_rate": 0.40, "timing_accuracy": 2, "clip_generalization": 2,
              "sample_adequacy": 2}
    for d in p["dimensions"]:
        if d["dimension"] in values:
            d["threshold"] = values[d["dimension"]]
            d["threshold_origin"] = "PRODUCT_REQUIREMENT"
            d["threshold_source_artefact"] = "fixture product requirement, approved in-test"
            d["threshold_source_split"] = "development_validation_only"
            d["derivation_method"] = "fixture: approved product bar"
        if d["dimension"] == "timing_accuracy":
            d["sub_criteria"] = {"matching_tolerance_frames": 3,
                                 "matching_tolerance_state": "DERIVED_FROM_ANNOTATION_PROTOCOL"}
    p["required_dimensions_with_null_threshold"] = []
    return p


def _audit_and_policy(d: str):
    a = PP.audit_label_corpus(d)
    return a, _complete(PP.build_policy(a, d))


# ======================================================= 1-6: policy completeness failures
def test_01_a_missing_policy_dimension_is_rejected():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        assert PP.validate_contact_promotion_policy(p)["complete"] is True
        for name in PP.REQUIRED_DIMENSIONS:
            broken = json.loads(json.dumps(p))
            broken["dimensions"] = [x for x in broken["dimensions"]
                                    if x["dimension"] != name]
            v = PP.validate_contact_promotion_policy(broken)
            assert v["complete"] is False, name
            assert name in v["missing_required_dimensions"], name
            try:
                PP.lock_policy(d, broken, a)
                raise AssertionError(f"a policy missing {name} was locked")
            except PP.PolicyIncomplete:
                pass
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_02_a_missing_decision_coverage_is_named_explicitly():
    d = _root()
    try:
        _, p = _audit_and_policy(d)
        p["dimensions"] = [x for x in p["dimensions"]
                          if x["dimension"] != "decision_coverage"]
        v = PP.validate_contact_promotion_policy(p)
        assert v["complete"] is False
        assert any("decision_coverage is absent" in x for x in v["problems"]), (
            "decision_coverage was one of the two dimensions the previous policy omitted, so "
            "its absence must be named rather than folded into a generic message")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_03_a_missing_frozen_integrity_is_named_explicitly():
    d = _root()
    try:
        _, p = _audit_and_policy(d)
        p["dimensions"] = [x for x in p["dimensions"]
                          if x["dimension"] != "frozen_integrity"]
        v = PP.validate_contact_promotion_policy(p)
        assert v["complete"] is False
        assert any("frozen_integrity is absent" in x for x in v["problems"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_04_a_null_threshold_on_a_required_dimension_blocks_the_lock():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        for name in ("precision", "recall", "decision_coverage", "timing_accuracy"):
            broken = json.loads(json.dumps(p))
            for x in broken["dimensions"]:
                if x["dimension"] == name:
                    x["threshold"] = None
            v = PP.validate_contact_promotion_policy(broken)
            assert v["complete"] is False, name
            assert name in v["required_dimensions_with_null_threshold"], name
            assert any("NULL threshold" in x for x in v["problems"]), name
            try:
                PP.lock_policy(d, broken, a)
                raise AssertionError(f"{name} with a null threshold was locked")
            except PP.PolicyIncomplete:
                pass
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_05_an_incomplete_metric_definition_is_rejected():
    d = _root()
    try:
        _, p = _audit_and_policy(d)
        for field in ("definition", "numerator", "denominator", "evaluation_method",
                      "evaluation_unit", "ambiguous_ground_truth_handling",
                      "ambiguous_prediction_handling", "unavailable_prediction_handling"):
            broken = json.loads(json.dumps(p))
            for x in broken["dimensions"]:
                if x["dimension"] == "precision":
                    x[field] = ""
            v = PP.validate_contact_promotion_policy(broken)
            assert v["complete"] is False, field
        # a missing comparison operator
        broken = json.loads(json.dumps(p))
        for x in broken["dimensions"]:
            if x["dimension"] == "recall":
                x["comparison"] = ""
        assert PP.validate_contact_promotion_policy(broken)["complete"] is False
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_05b_the_dimension_builder_refuses_to_build_an_underspecified_dimension():
    try:
        PP.dimension(dimension="precision", required=True)
        raise AssertionError("an under-specified dimension was built")
    except PP.PolicyError as e:
        assert "missing required fields" in str(e)
    try:
        PP.dimension(**{f: "x" for f in PP.DIMENSION_REQUIRED_FIELDS} | {"comparison": "~="})
        raise AssertionError("an invalid comparison operator was accepted")
    except PP.PolicyError as e:
        assert "comparison" in str(e)


def test_06_a_proposed_or_self_disclaiming_policy_is_rejected():
    d = _root()
    try:
        _, p = _audit_and_policy(d)
        for phrase in ("PROPOSED", "NOT used to promote anything", "placeholder", "TODO"):
            broken = json.loads(json.dumps(p))
            for x in broken["dimensions"]:
                if x["dimension"] == "precision":
                    x["derivation_method"] = f"{phrase} value pending review"
            v = PP.validate_contact_promotion_policy(broken)
            assert v["complete"] is False, phrase
            assert any("disclaimer" in x for x in v["problems"]), phrase
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_06b_the_real_repository_policy_is_draft_and_not_lockable():
    """The actual finding, asserted against the real artefact."""
    p = read(POLICY)
    if p is None:
        return
    assert p["policy_state"] == PP.POLICY_DRAFT
    v = PP.validate_contact_promotion_policy(p)
    assert v["complete"] is False
    assert v["lockable"] is False
    assert sorted(p["declared_dimensions"]) == sorted(PP.REQUIRED_DIMENSIONS), (
        "all nine dimensions must be DECLARED even though the thresholds are null - the "
        "previous policy's failure was omission, and that is now fixed")
    assert p["missing_required_dimensions"] == []
    assert set(p["required_dimensions_with_null_threshold"]) == {
        "precision", "recall", "f1", "decision_coverage", "ambiguity_rate", "timing_accuracy",
        "clip_generalization", "sample_adequacy"}


# ============================================== 7-8: frozen-derived and unlocked rejection
def test_07_a_frozen_derived_threshold_is_rejected():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        for field, value in (("threshold_source_split", "frozen_test"),
                             ("threshold_source_artefact", "CONTACT_FROZEN_EVALUATION.json")):
            broken = json.loads(json.dumps(p))
            for x in broken["dimensions"]:
                if x["dimension"] == "precision":
                    x[field] = value
            v = PP.validate_contact_promotion_policy(broken)
            assert v["complete"] is False, field
            assert any("frozen split" in x or "frozen RESULT" in x for x in v["problems"]), (
                field, v["problems"])
            try:
                PP.lock_policy(d, broken, a)
                raise AssertionError("a frozen-derived threshold was locked")
            except PP.PolicyIncomplete:
                pass
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_07b_a_dimension_requiring_frozen_access_inverts_the_pipeline():
    d = _root()
    try:
        _, p = _audit_and_policy(d)
        for x in p["dimensions"]:
            if x["dimension"] == "recall":
                x["frozen_access_required"] = True
        v = PP.validate_contact_promotion_policy(p)
        assert v["complete"] is False
        assert any("inverts the pipeline" in x for x in v["problems"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_08_an_unlocked_policy_cannot_open_the_frozen_evaluation():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        draft = dict(p, policy_state=PP.POLICY_DRAFT)
        lock = {"locked": False, "policy_state": PP.POLICY_DRAFT, "locked_policy": draft}
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert fi["FROZEN_INTEGRITY"] == PP.FROZEN_INTEGRITY_FAILED
        assert "a decision lock exists" in fi["checks_failed"]
        assert fi["frozen_evaluation_permitted"] is False
        doc = PP.open_frozen_evaluation_once(d, None, a)
        assert doc["FROZEN_EVALUATION"] == PP.FROZEN_REFUSED
        assert doc["access_count_after"] == 0
        assert PP.effective_access_count(d)["effective_count"] == 0, (
            "a refusal must leave the budget unspent")
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ================================================== 9-11: what invalidates an existing lock
def test_09_changing_a_threshold_invalidates_the_lock():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        assert lock["frozen_evaluation_permitted"] is True
        assert PP.verify_lock(d, lock)["valid"] is True
        # move a threshold inside the locked body
        tampered = json.loads(json.dumps(lock))
        for x in tampered["locked_policy"]["dimensions"]:
            if x["dimension"] == "precision":
                x["threshold"] = 0.10
        v = PP.verify_lock(d, tampered)
        assert v["valid"] is False
        assert v["policy_digest_moved"] is True
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_09b_changing_a_metric_definition_invalidates_the_lock():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        tampered = json.loads(json.dumps(lock))
        for x in tampered["locked_policy"]["dimensions"]:
            if x["dimension"] == "recall":
                x["denominator"] = "TP + FP"       # silently turns recall into precision
        assert PP.verify_lock(d, tampered)["valid"] is False
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_10_changing_the_split_invalidates_the_lock():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        s = read(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"))
        s["frozen_test"]["clips"] = ["c3", "c4", "c9"]
        with open(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"), "w",
                  encoding="utf-8") as f:
            json.dump(s, f)
        v = PP.verify_lock(d, lock)
        assert v["valid"] is False
        assert "split_definition" in v["moved_inputs"]
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert fi["FROZEN_INTEGRITY"] == PP.FROZEN_INTEGRITY_FAILED
        assert "frozen split digest matches the registered digest" in fi["checks_failed"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_11_changing_the_event_grouping_invalidates_the_lock():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        g = read(os.path.join(d, "CONTACT_EVENT_GROUPS.json"))
        g["grouping"]["event_groups"] = 5
        with open(os.path.join(d, "CONTACT_EVENT_GROUPS.json"), "w", encoding="utf-8") as f:
            json.dump(g, f)
        v = PP.verify_lock(d, lock)
        assert v["valid"] is False
        assert "event_grouping_definition" in v["moved_inputs"]
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert "frozen event grouping digest matches the registered digest" in \
               fi["checks_failed"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_11b_adding_a_label_invalidates_the_lock():
    """A label added after the lock changes what the frozen evaluation would measure."""
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        rd = os.path.join(d, "outputs", "contact_ground_truth", "annotation_round_1")
        doc = read(os.path.join(rd, "R0.json"))
        doc["annotations"].append({"packet_id": "p5", "label": "CONTACT", "valid": True})
        with open(os.path.join(rd, "R0.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f)
        v = PP.verify_lock(d, lock)
        assert v["valid"] is False
        assert "development_labels" in v["moved_inputs"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ============================================== 12-15: the frozen access budget, one look
def test_12_frozen_access_count_above_zero_is_refused():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        for rel in PP.ACCESS_LOGS:
            path = os.path.join(d, rel)
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"opened": 1, "history": [{"at_local_time": "x"}],
                           "refusals": []}, f)
        try:
            PP.open_frozen_evaluation_once(d, lock, a)
            raise AssertionError("a second frozen look was permitted")
        except PP.FrozenAccessViolation as e:
            assert "once" in str(e)
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert "frozen access count == 0 before opening" in fi["checks_failed"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_12b_there_is_no_override_parameter_anywhere():
    import inspect
    banned = ("force", "override", "ignore_failure", "promote_anyway", "i_am_reopening",
              "skip_validation", "allow_failed")
    for name in dir(PP):
        fn = getattr(PP, name)
        if not callable(fn) or not hasattr(fn, "__code__"):
            continue
        if getattr(fn, "__module__", "") != PP.__name__:
            continue
        args = inspect.signature(fn).parameters
        for a in args:
            assert not any(b in a.lower() for b in banned), f"{name} accepts {a!r}"
    # The driver must not REGISTER any bypass flag. Scanning the whole file would flag the
    # docstring that promises the flags do not exist, so only argument registration is scanned.
    src = os.path.join(ROOT, "scripts", "contact_promotion_policy_workflow.py")
    with open(src, encoding="utf-8") as f:
        registrations = [ln for ln in f.read().splitlines() if "add_argument" in ln]
    for flag in ("force", "override", "ignore", "anyway", "skip", "allow"):
        for ln in registrations:
            assert flag not in ln.lower(), f"the driver registers a bypass flag: {ln.strip()}"


def test_12c_the_access_budget_is_shared_and_disagreement_is_an_integrity_failure():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        # one log says opened, the other says not. Two logs for one resource.
        with open(os.path.join(d, PP.ACCESS_LOGS[0]), "w", encoding="utf-8") as f:
            json.dump({"opened": 1, "history": [{"x": 1}], "refusals": []}, f)
        acc = PP.effective_access_count(d)
        assert acc["effective_count"] == 1, "the effective count must be the MAXIMUM"
        assert acc["logs_agree"] is False
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert "all access logs agree" in fi["checks_failed"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_13_an_existing_frozen_result_blocks_a_second_run():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        with open(os.path.join(d, "CONTACT_FROZEN_EVALUATION.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"FROZEN_EVALUATION": PP.FROZEN_OPENED, "output_digest": "abc"}, f)
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert "no frozen prediction or metric artefact already exists" in fi["checks_failed"]
        assert fi["FROZEN_INTEGRITY"] == PP.FROZEN_INTEGRITY_FAILED
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_13b_a_refusal_artefact_is_not_treated_as_a_prior_result():
    """Otherwise a single refusal would permanently block the workflow from ever running."""
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        with open(os.path.join(d, "CONTACT_FROZEN_EVALUATION.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"FROZEN_EVALUATION": PP.FROZEN_REFUSED, "output_digest": None}, f)
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert "no frozen prediction or metric artefact already exists" not in \
               fi["checks_failed"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_14_a_frozen_digest_mismatch_is_detected_per_input():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        with open(os.path.join(d, "src", "eval", "contact_event_metrics.py"), "w",
                  encoding="utf-8") as f:
            f.write("# the evaluation code changed after the lock\n")
        v = PP.verify_lock(d, lock)
        assert v["valid"] is False
        assert v["moved_inputs"] == ["evaluation_code"], v["moved_inputs"]
        assert v["per_input"]["evaluation_code"]["moved"] is True
        assert v["per_input"]["split_definition"]["moved"] is False
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_15_the_frozen_evaluation_can_be_opened_exactly_once():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        fi = PP.frozen_integrity_audit(d, lock, a)
        assert fi["FROZEN_INTEGRITY"] == PP.FROZEN_INTEGRITY_PASS, fi["checks_failed"]
        first = PP.open_frozen_evaluation_once(d, lock, a)
        assert first["FROZEN_EVALUATION"] == PP.FROZEN_OPENED
        assert first["access_count_before"] == 0 and first["access_count_after"] == 1
        assert first["evaluation_unit"] == "PHYSICAL_EVENT_GROUP"
        assert first["output_digest"]
        # both logs recorded the access, and both agree
        acc = PP.effective_access_count(d)
        assert acc["effective_count"] == 1 and acc["logs_agree"] is True
        log = read(os.path.join(d, PP.ACCESS_LOGS[0]))
        assert log["append_only"] is True
        entry = log["history"][-1]
        for k in ("evaluation_id", "policy_lock_sha256", "frozen_split_sha256",
                  "evaluation_code_sha256", "access_count_before", "access_count_after",
                  "evaluator_version", "input_digests", "output_digest", "at_local_time"):
            assert k in entry, k
        # a second attempt raises
        try:
            PP.open_frozen_evaluation_once(d, lock, a)
            raise AssertionError("the frozen evaluation was opened twice")
        except PP.FrozenAccessViolation:
            pass
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_15b_the_access_log_is_append_only():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        PP.open_frozen_evaluation_once(d, None, a)          # refusal 1
        PP.open_frozen_evaluation_once(d, None, a)          # refusal 2
        log = read(os.path.join(d, PP.ACCESS_LOGS[0]))
        assert len(log["refusals"]) == 2, "a refusal must be appended, never overwritten"
        assert log["opened"] == 0
        assert log["history"] == []
    finally:
        shutil.rmtree(d, ignore_errors=True)


# =================================================== 16-19: the automatic decision function
def test_16_automatic_promotion_is_reachable():
    """A gate that can only say no is a constant, and a negative result from a constant proves
    nothing. PROMOTED must be reachable from constructed evidence."""
    frozen = {"PRECISION": 0.91, "RECALL": 0.80, "F1": 0.85, "DECISION_COVERAGE": 0.88,
              "AMBIGUITY_RATE": 0.12, "TIMING_ACCURACY": 1, "GENERALIZATION_STATUS": 4,
              "SAMPLE_ADEQUACY": 12, "output_digest": "d", "FROZEN_EVALUATION": PP.FROZEN_OPENED,
              "access_count_after": 1}
    integrity = {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_PASS}
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        dec = PP.automatic_decision(p, frozen, integrity, a, {"policy_digest": "x"})
        assert dec["decision"] == PP.PROMOTED, (dec["failed_dimensions"],
                                               dec["not_measured_dimensions"])
        assert sorted(dec["passed_dimensions"]) == sorted(PP.REQUIRED_DIMENSIONS)
        assert dec["failed_dimensions"] == [] and dec["not_measured_dimensions"] == []
        assert dec["permits_production_enablement"] is True
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_17_automatic_rejection_on_a_failed_criterion():
    integrity = {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_PASS}
    base = {"PRECISION": 0.91, "RECALL": 0.80, "F1": 0.85, "DECISION_COVERAGE": 0.88,
            "AMBIGUITY_RATE": 0.12, "TIMING_ACCURACY": 1, "GENERALIZATION_STATUS": 4,
            "SAMPLE_ADEQUACY": 12, "output_digest": "d"}
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        for key, bad, dim in (("PRECISION", 0.10, "precision"),
                              ("RECALL", 0.10, "recall"),
                              ("DECISION_COVERAGE", 0.05, "decision_coverage"),
                              ("AMBIGUITY_RATE", 0.95, "ambiguity_rate"),
                              ("TIMING_ACCURACY", 40, "timing_accuracy"),
                              ("GENERALIZATION_STATUS", 1, "clip_generalization"),
                              ("SAMPLE_ADEQUACY", 0, "sample_adequacy")):
            frozen = dict(base)
            frozen[key] = bad
            dec = PP.automatic_decision(p, frozen, integrity, a, {})
            assert dec["decision"] == PP.NOT_PROMOTED, (dim, dec["decision"])
            assert dim in dec["failed_dimensions"], dim
            assert f"CRITERION_FAILED::{dim}" in dec["reason_codes"], dim
            assert dec["permits_production_enablement"] is False
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_18_a_required_metric_not_measured_yields_not_promoted():
    integrity = {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_PASS}
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        frozen = {"PRECISION": PP.NOT_MEASURED, "RECALL": 0.8, "F1": 0.85,
                  "DECISION_COVERAGE": 0.88, "AMBIGUITY_RATE": 0.12, "TIMING_ACCURACY": 1,
                  "GENERALIZATION_STATUS": 4, "SAMPLE_ADEQUACY": 12}
        dec = PP.automatic_decision(p, frozen, integrity, a, {})
        assert dec["decision"] == PP.NOT_PROMOTED
        assert "precision" in dec["not_measured_dimensions"]
        assert "METRIC_NOT_MEASURED::precision" in dec["reason_codes"]
        assert "precision" not in dec["passed_dimensions"], (
            "NOT_MEASURED must never be converted to PASS")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_18b_a_null_threshold_makes_a_dimension_unpassable_even_with_a_measurement():
    integrity = {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_PASS}
    d = _root()
    try:
        a, _ = _audit_and_policy(d)
        draft = PP.build_policy(a, d)               # thresholds null, as built
        frozen = {"PRECISION": 1.0, "RECALL": 1.0, "F1": 1.0, "DECISION_COVERAGE": 1.0,
                  "AMBIGUITY_RATE": 0.0, "TIMING_ACCURACY": 0, "GENERALIZATION_STATUS": 9,
                  "SAMPLE_ADEQUACY": 999}
        dec = PP.automatic_decision(draft, frozen, integrity, a, {})
        assert dec["decision"] == PP.NOT_PROMOTED, (
            "a perfect measurement against an undeclared bar cannot promote")
        assert "THRESHOLD_NOT_DECLARED::precision" in dec["reason_codes"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_19_failed_frozen_integrity_yields_refused():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        frozen = {"PRECISION": 0.99, "RECALL": 0.99, "F1": 0.99, "DECISION_COVERAGE": 0.99,
                  "AMBIGUITY_RATE": 0.01, "TIMING_ACCURACY": 0, "GENERALIZATION_STATUS": 9,
                  "SAMPLE_ADEQUACY": 99}
        dec = PP.automatic_decision(p, frozen,
                                    {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_FAILED}, a, {})
        assert dec["decision"] == PP.REFUSED, (
            "perfect metrics under failed integrity are not evidence, they are a warning")
        assert "FROZEN_INTEGRITY_NOT_PASS" in dec["reason_codes"]
        assert dec["reason_codes"][0] == "FROZEN_INTEGRITY_NOT_PASS"
        assert dec["permits_production_enablement"] is False
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_19b_every_decision_state_is_reachable():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        ok = {"PRECISION": 0.91, "RECALL": 0.80, "F1": 0.85, "DECISION_COVERAGE": 0.88,
              "AMBIGUITY_RATE": 0.12, "TIMING_ACCURACY": 1, "GENERALIZATION_STATUS": 4,
              "SAMPLE_ADEQUACY": 12}
        seen = {
            PP.automatic_decision(p, ok, {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_PASS},
                                  a, {})["decision"],
            PP.automatic_decision(p, dict(ok, PRECISION=0.1),
                                  {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_PASS},
                                  a, {})["decision"],
            PP.automatic_decision(p, ok, {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_FAILED},
                                  a, {})["decision"],
        }
        assert seen == set(PP.DECISION_STATES), sorted(set(PP.DECISION_STATES) - seen)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ============================================ 20-24: event-level accounting and handling
def test_20_event_level_duplicates_are_collapsed():
    d = _root()
    try:
        a = PP.audit_label_corpus(d)
        assert a["evaluation_unit"] == "PHYSICAL_EVENT_GROUP"
        assert a["physical_event_groups"] == 4
        assert a["packets"] == 6
        assert a["event_groups_with_more_than_one_packet"] == 2
        # Four packets carry agreed labels: p1 -> eg1, p3 -> eg2, p4 -> eg3, p6 -> eg4. Four
        # distinct groups, so four labelled events. The collapse is visible elsewhere: six
        # packets became four groups, and p2 and p5 add no label of their own because they are
        # the SAME incidents as p1 and p4.
        assert a["labelled_event_groups"] == 4, a["labelled_event_groups"]
        assert a["label_counts_by_event"]["CONTACT"] == 2
        assert a["label_counts_by_event"]["NO_CONTACT"] == 2
        assert a["unlabelled_event_groups"] == 0
        # the collapse itself: labelling p2 as well must NOT create a fifth labelled event
        assert a["packets"] > a["physical_event_groups"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_20b_the_real_corpus_is_45_events_not_66_packets():
    a = read(AUDIT)
    if a is None:
        return
    assert a["physical_event_groups"] == 45
    assert a["packets"] == 66
    assert a["evaluation_unit"] == "PHYSICAL_EVENT_GROUP"
    assert "46.7%" in a["evaluation_unit_note"]


def test_21_mixed_stratum_duplicates_are_reported():
    a = read(AUDIT)
    if a is None:
        return
    assert a["mixed_stratum_event_groups"] == 15
    assert "model hit" in a["mixed_stratum_note"]
    assert "model miss" in a["mixed_stratum_note"]


def test_21b_conflicting_reviewer_labels_within_one_group_are_unresolved_not_averaged():
    d = _root()
    try:
        # p4 and p5 are both in eg3; give them opposite adjudicated labels
        adj = read(os.path.join(d, "CONTACT_ADJUDICATION.json"))
        adj["adjudications"] = [{"packet_id": "p4", "final_label": "CONTACT"},
                                {"packet_id": "p5", "final_label": "NO_CONTACT"}]
        adj["adjudicated"] = 2
        with open(os.path.join(d, "CONTACT_ADJUDICATION.json"), "w", encoding="utf-8") as f:
            json.dump(adj, f)
        a = PP.audit_label_corpus(d)
        assert a["label_counts_by_event"]["UNRESOLVED_CONFLICTING_LABELS"] >= 1, (
            "two packets of ONE incident labelled oppositely must be UNRESOLVED, never "
            "silently resolved to a majority")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_22_clip_level_aggregation_is_reported_per_clip():
    d = _root()
    try:
        a = PP.audit_label_corpus(d)
        assert a["clip_count"] == 4
        for clip, row in a["per_clip"].items():
            for k in ("events", "CONTACT", "NO_CONTACT", "UNCERTAIN", "UNLABELLED"):
                assert k in row, (clip, k)
        assert a["max_fraction_of_positives_from_one_clip"] is not None
        assert sum(r["events"] for r in a["per_clip"].values()) == a["physical_event_groups"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_22b_generalization_status_is_limited_with_too_few_clips():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        lock = PP.lock_policy(d, p, a)
        doc = PP.open_frozen_evaluation_once(d, lock, a)
        assert doc["FROZEN_EVALUATION"] == PP.FROZEN_OPENED
        assert doc["GENERALIZATION_STATUS"] == PP.GENERALIZATION_LIMITED, (
            "with fewer than three clips carrying data the status must be LIMITED rather than "
            "an interval presented as proof of broad generalization")
        assert "fewer than three clusters" in doc["GENERALIZATION_STATUS_REASON"]
        assert "CLIP" in doc["uncertainty_method"]
        assert "never packets or frames" in doc["uncertainty_method"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_23_ambiguous_ground_truth_handling_is_declared_for_every_dimension():
    d = _root()
    try:
        _, p = _audit_and_policy(d)
        for dim in p["dimensions"]:
            assert dim["ambiguous_ground_truth_handling"], dim["dimension"]
        prec = next(x for x in p["dimensions"] if x["dimension"] == "precision")
        assert "EXCLUDE" in prec["ambiguous_ground_truth_handling"].upper()
        cov = next(x for x in p["dimensions"] if x["dimension"] == "decision_coverage")
        assert "EXCLUDED from the denominator" in cov["ambiguous_ground_truth_handling"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_24_ambiguous_prediction_handling_gives_no_credit_for_declining_to_decide():
    d = _root()
    try:
        _, p = _audit_and_policy(d)
        rec = next(x for x in p["dimensions"] if x["dimension"] == "recall")
        assert "no credit" in rec["ambiguous_prediction_handling"].lower()
        prec = next(x for x in p["dimensions"] if x["dimension"] == "precision")
        assert "NOT_A_PREDICTION" in prec["ambiguous_prediction_handling"]
        cov = next(x for x in p["dimensions"] if x["dimension"] == "decision_coverage")
        assert "NOT COVERED" in cov["ambiguous_prediction_handling"]
        for dim in p["dimensions"]:
            assert dim["unavailable_prediction_handling"], dim["dimension"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ================================================== 25-26: timing and sample adequacy specs
def test_25_the_timing_dimension_declares_a_matching_tolerance_and_its_provenance():
    d = _root()
    try:
        a, _ = _audit_and_policy(d)
        draft = PP.build_policy(a, d)
        t = next(x for x in draft["dimensions"] if x["dimension"] == "timing_accuracy")
        assert t["sub_criteria"]["matching_tolerance_frames"] is None
        assert t["sub_criteria"]["matching_tolerance_state"] == \
               "UNDERIVABLE_WITHOUT_AN_ANNOTATION_PROTOCOL"
        assert "annotation" in t["derivation_method"].lower()
        assert "matched pairs" in t["denominator"]
        assert "frame-level" in t["evaluation_method"].lower() or \
               "Frame-level" in t["derivation_method"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_25b_a_missing_annotation_protocol_blocks_the_timing_tolerance():
    d = _root(protocol=False)
    try:
        a = PP.audit_label_corpus(d)
        assert "annotation_protocol_declares_its_own_precision" in \
               a["unsatisfied_prerequisites"]
        assert a["annotation_protocol"]["temporal_precision_frames"] is None
        assert a["LABEL_EVIDENCE"] == PP.LABEL_EVIDENCE_INSUFFICIENT
        # and a protocol that DOES declare it satisfies the prerequisite
        b = PP.audit_label_corpus(_root(protocol=True))
        assert "annotation_protocol_declares_its_own_precision" not in \
               b["unsatisfied_prerequisites"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_26_sample_adequacy_declares_structural_and_numeric_sub_criteria():
    d = _root()
    try:
        a, _ = _audit_and_policy(d)
        draft = PP.build_policy(a, d)
        s = next(x for x in draft["dimensions"] if x["dimension"] == "sample_adequacy")
        sub = s["sub_criteria"]
        assert sub["at_least_two_independent_reviewers"]["threshold"] == 2
        assert sub["at_least_two_independent_reviewers"]["threshold_origin"] == \
               "PRE_EXISTING_APPROVED_REQUIREMENT"
        assert sub["adjudication_complete"]["threshold"] is True
        assert sub["minimum_labelled_events_per_class"]["threshold"] is None
        assert sub["minimum_labelled_events_per_class"]["threshold_origin"] == \
               "REQUIRES_PRODUCT_OWNER_APPROVAL"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_26b_a_single_reviewer_corpus_is_insufficient():
    d = _root(reviewers=1, labels=False)
    try:
        a = PP.audit_label_corpus(d)
        assert a["reviewers"]["at_least_two_independent_reviewers"] is False
        assert "independent_reviewers" in a["unsatisfied_prerequisites"]
        assert a["LABEL_EVIDENCE"] == PP.LABEL_EVIDENCE_INSUFFICIENT
        assert a["POLICY_STATE"] == PP.REFUSED_INSUFFICIENT_EVIDENCE
        assert a["label_provenance"]["agreement_fabricated_by_this_workflow"] is False
        assert a["label_provenance"]["labels_invented_by_this_workflow"] == 0
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_26c_a_contaminated_frozen_split_is_insufficient():
    d = _root(clean_split=False)
    try:
        a = PP.audit_label_corpus(d)
        sp = a["split_provenance"]
        assert sp["frozen_split_free_of_selection_history"] is False
        assert sp["contaminated_frozen_clips"] == ["c3", "c4"]
        assert "CONTAMINATED" in sp["verdict_note"]
        assert "frozen_split_free_of_selection_history" in a["unsatisfied_prerequisites"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_26d_the_real_frozen_split_is_contaminated_by_selection_history():
    """The central finding of this task, asserted against the real artefacts."""
    a = read(AUDIT)
    if a is None:
        return
    sp = a["split_provenance"]
    assert sp["frozen_test_clips"] == ["video1_kff", "video2_edwin"]
    assert sp["selection_clips"] == ["video1_kff", "video2_edwin"]
    assert sp["contaminated_frozen_clips"] == ["video1_kff", "video2_edwin"]
    assert sp["frozen_split_free_of_selection_history"] is False
    assert len(sp["upstream_parameters_fitted_on_selection_clips"]) >= 8
    assert sp["clips_eligible_for_a_frozen_test"] == ["night_portrait", "video5_lindan"]
    assert sp["second_split_definition_on_disk"][
        "packets_where_the_two_definitions_disagree"] == 66


# ============================================= 27-29: compatibility and the production gate
def test_27_disabled_compatibility_holds():
    doc = read(SAFETY)
    if doc is None:
        return
    assert doc["A_equals_B_byte_identical"] is True
    assert doc["existing_production_fields_changed_total"] == 0
    assert doc["regression_fixture_300_frames"]["frames_compared"] == 300
    assert doc["regression_fixture_300_frames"]["identical"] is True
    assert doc["checkpoints"]["unchanged"] and all(doc["checkpoints"]["unchanged"].values())


def test_28_observe_mode_compatibility_is_additive_only():
    doc = read(SAFETY)
    if doc is None:
        return
    assert set(doc["C_extra_system_keys"]) <= {"contact_candidate", "contact_event"}
    assert doc["C_extra_keys_within_permitted_set"] is True
    assert doc["no_skipped_or_duplicate_frames"] is True
    assert doc["determinism"]["deterministic_event_ids"] is True
    assert doc["soak"]["nan_or_infinity_found"] == 0
    assert doc["soak"]["observations_bounded"] is True
    assert doc["soak"]["active_events_bounded"] is True
    assert doc["soak"]["duplicate_published_peaks"] == 0
    assert doc["soak"]["events_discarded_on_reset"] == 0
    assert doc["SAFETY_VERDICT"] == "PASS"


def test_29_config_error_on_invalid_enablement():
    from src.config_validation import ConfigError
    params = {"detection_policy_version": "cd/1", "segmentation_policy_version": "seg/1",
              "source_is_frozen_test": False}
    locked = {"policy_state": PP.POLICY_LOCKED}
    for state in (PP.REFUSED, PP.NOT_PROMOTED, None, "ANYTHING_ELSE"):
        body = {"decision": state}
        body["decision_digest"] = PP.canonical_digest(
            {k: v for k, v in body.items() if k != "decision_digest"})
        try:
            PP.production_config_patch(body, locked, params)
            raise AssertionError(f"{state} produced an enabled configuration")
        except ConfigError as e:
            assert "only PROMOTED permits enablement" in str(e) or "not LOCKED" in str(e)


def test_29b_a_promoted_decision_produces_a_separate_patch_that_preserves_everything():
    body = {"decision": PP.PROMOTED}
    body["decision_digest"] = PP.canonical_digest(
        {k: v for k, v in body.items() if k != "decision_digest"})
    patch = PP.production_config_patch(
        body, {"policy_state": PP.POLICY_LOCKED},
        {"detection_policy_version": "cd/1", "segmentation_policy_version": "seg/1",
         "source_is_frozen_test": False})
    assert patch["existing_production_config_modified"] is False
    assert patch["apply_manually"] is True
    assert patch["patch"]["contact_detection"]["enabled"] is True
    assert patch["preserved_unchanged"]["shuttle_threshold"] == 0.55
    assert "person, racket, shuttle, court" in \
           patch["preserved_unchanged"]["detector_checkpoints"]
    for layer in ("racket_association", "player_racket_shuttle_association"):
        assert layer in patch["preserved_unchanged"]["disabled_association_layers"]
    assert patch["player_attribution_enabled"] is False
    assert patch["shot_classification_enabled"] is False


def test_29c_a_tampered_decision_cannot_authorise_enablement():
    from src.config_validation import ConfigError
    body = {"decision": PP.NOT_PROMOTED}
    body["decision_digest"] = PP.canonical_digest(
        {k: v for k, v in body.items() if k != "decision_digest"})
    forged = dict(body, decision=PP.PROMOTED)          # digest now stale
    try:
        PP.production_config_patch(forged, {"policy_state": PP.POLICY_LOCKED},
                                   {"detection_policy_version": "cd/1",
                                    "segmentation_policy_version": "seg/1"})
        raise AssertionError("a hand-edited decision authorised enablement")
    except ConfigError as e:
        assert "does not reproduce its own digest" in str(e) or "modified after" in str(e)


def test_29d_an_unlocked_policy_cannot_authorise_enablement():
    from src.config_validation import ConfigError
    body = {"decision": PP.PROMOTED}
    body["decision_digest"] = PP.canonical_digest(
        {k: v for k, v in body.items() if k != "decision_digest"})
    try:
        PP.production_config_patch(body, {"policy_state": PP.POLICY_DRAFT},
                                   {"detection_policy_version": "cd/1",
                                    "segmentation_policy_version": "seg/1"})
        raise AssertionError("a DRAFT policy authorised enablement")
    except ConfigError as e:
        assert "not LOCKED" in str(e)


def test_29e_the_real_production_gate_raised_config_error():
    doc = read(GATE)
    if doc is None:
        return
    assert doc["PRODUCTION_GATE"] == "CONFIG_ERROR_RAISED"
    assert doc["error_type"] == "ConfigError"
    assert doc["patch_written"] is False and doc["applied"] is False
    assert doc["production_config_unchanged"] is True
    rp = doc["required_production_state"]
    assert rp["contact_detection"] == {"enabled": False, "mode": "experimental",
                                       "action": "observe"}
    assert rp["contact_event_segmentation"] == {"enabled": False, "mode": "experimental",
                                               "action": "observe"}
    assert rp["shuttle_threshold"] == 0.55
    assert not any(rp["association_layers_disabled"].values())
    assert rp["matches_required_disabled_state"] is True


def test_29f_downstream_receives_contact_unavailable():
    from src.eval import contact_promotion as P
    for state in (PP.REFUSED, PP.NOT_PROMOTED, None):
        ds = PP.downstream_state_for({"decision": state})
        assert ds["published_status"] == P.CONTACT_UNAVAILABLE, state
        assert ds["consumable"] is False, state
        assert ds["may_infer_contact"] is False, state
        assert ds["may_infer_no_contact"] is False, state
        assert ds["may_infer_ambiguous_as_truth"] is False, state
        assert ds["player_attribution"] == "NOT_IMPLEMENTED_IN_THIS_TASK"
        assert ds["shot_classification"] == "NOT_IMPLEMENTED_IN_THIS_TASK"
        assert ds["player_racket_shuttle_association"] == "REMAINS_DISABLED"


# ============================================== 30: determinism and tamper evidence
def test_30_the_decision_artefact_is_deterministic_and_tamper_evident():
    d = _root()
    try:
        a, p = _audit_and_policy(d)
        frozen = {"PRECISION": PP.NOT_MEASURED, "FROZEN_EVALUATION": PP.FROZEN_REFUSED}
        integrity = {"FROZEN_INTEGRITY": PP.FROZEN_INTEGRITY_FAILED}
        one = PP.automatic_decision(p, frozen, integrity, a, {"policy_digest": "x"})
        two = PP.automatic_decision(p, frozen, integrity, a, {"policy_digest": "x"})
        assert json.dumps(one, sort_keys=True) == json.dumps(two, sort_keys=True)
        assert PP.verify_decision_untampered(one)["untampered"] is True
        forged = dict(one, decision=PP.PROMOTED)
        v = PP.verify_decision_untampered(forged)
        assert v["untampered"] is False
        assert "modified after" in v["reason"]
        # no clock or path inside the deterministic body
        blob = json.dumps(one, default=str)
        for token in ("2026-", "2025-", "at_local_time", tempfile.gettempdir()[:6]):
            assert token not in blob, token
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_30b_the_real_decision_is_refused_and_reproducible():
    doc = read(DECISION)
    if doc is None:
        return
    assert doc["decision"] == PP.REFUSED
    assert doc["decision"] in PP.DECISION_STATES
    assert doc["override_available"] is False
    assert doc["permits_production_enablement"] is False
    assert "FROZEN_INTEGRITY_NOT_PASS" in doc["reason_codes"]
    for k in ("reason_codes", "passed_dimensions", "failed_dimensions",
              "not_measured_dimensions", "policy_lock_digest", "frozen_evaluation_digest"):
        assert k in doc, k
    assert set(x["dimension"] for x in doc["evaluated_criteria"]) == \
           set(PP.REQUIRED_DIMENSIONS)
    assert PP.verify_decision_untampered(doc)["untampered"] is True, (
        "the decision on disk must reproduce its own digest")
    # the artefact also serves the earlier gate's readers, and the two must not contradict
    assert doc["PRODUCTION_DECISION"] == "DO_NOT_SHIP_ENABLED"
    assert doc["permits_config_change"] is False
    assert "schema_note" in doc


def test_30c_no_nan_or_infinity_in_any_promotion_artefact():
    for path in (AUDIT, POLICY, LOCK, INTEGRITY, FROZEN, ACCESS, DECISION, SAFETY, GATE):
        doc = read(path)
        if doc is None:
            continue
        bad = PP.non_finite(doc)
        assert not bad, f"{os.path.basename(path)} has non-finite values at {bad}"


def test_30d_the_real_frozen_budget_is_intact_and_metrics_are_not_measured():
    frozen, log = read(FROZEN), read(ACCESS)
    if frozen is None or log is None:
        return
    assert frozen["FROZEN_EVALUATION"] == PP.FROZEN_REFUSED
    assert frozen["access_count_before"] == 0 and frozen["access_count_after"] == 0
    assert frozen["access_budget_unspent"] is True
    assert log["opened"] == 0
    assert log["history"] == []
    assert log["append_only"] is True
    assert len(log["refusals"]) >= 1, "a refusal must be recorded, not silent"
    for k in ("PRECISION", "RECALL", "F1", "DECISION_COVERAGE", "AMBIGUITY_RATE",
              "TIMING_ACCURACY", "CLIP_GENERALIZATION", "GENERALIZATION_STATUS",
              "SAMPLE_ADEQUACY", "TP", "FP", "FN"):
        assert frozen[k] == PP.NOT_MEASURED, f"{k} is {frozen[k]!r}"
        assert frozen[k] != 0 and frozen[k] is not None


def test_30e_the_lock_refusal_still_records_every_input_digest():
    lock = read(LOCK)
    if lock is None:
        return
    assert lock["LOCK_STATE"] == "REFUSED_NOT_LOCKED"
    assert lock["locked"] is False
    assert lock["frozen_evaluation_permitted"] is False
    assert lock["frozen_access_count_before"] == 0
    assert set(lock["input_digests"]) == set(PP.LOCKED_INPUTS)
    assert len(lock["invalidation_rules"]) >= 5
    assert lock["policy_digest"]


def test_30f_the_integrity_audit_left_the_budget_unspent():
    doc = read(INTEGRITY)
    if doc is None:
        return
    assert doc["FROZEN_INTEGRITY"] == PP.FROZEN_INTEGRITY_FAILED
    assert doc["access_budget_unspent"] is True
    assert doc["frozen_evaluation_permitted"] is False
    assert doc["access_budget"]["effective_count"] == 0
    assert doc["access_budget"]["logs_agree"] is True
    assert "the frozen split is free of selection history" in doc["checks_failed"]
    assert "settled ground-truth labels exist to evaluate against" in doc["checks_failed"]


if __name__ == "__main__":
    main(dict(globals()), "test_contact_promotion_policy")
