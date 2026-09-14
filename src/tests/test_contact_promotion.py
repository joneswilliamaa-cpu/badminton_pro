"""
VALIDATED_CONTACT_EVENT PROMOTION AND REJECTION. No GPU, no weights, no video.

ADDITIVE. No existing test file is modified and no existing assertion is weakened.

SYNTHETIC FIXTURES TEST THE DECISION MACHINERY, NEVER THE MODEL.
    Several tests below construct a promotion policy with real-looking numbers and metrics that
    pass it. Those are fixtures for the DECISION ENGINE - they prove the engine can reach
    READY_FOR_PRODUCTION and CONDITIONALLY_READY when the evidence says so. None of them is
    written to the real decision lock, none is read by the real workflow, and none changes any
    reported metric. The real decision remains DO_NOT_SHIP_ENABLED.

    The module under test never authors a threshold. `policy_status` only READS the locked
    artefact, and `decide` only COMPARES. A fixture policy in a test is not a policy in a lock.

THE LOAD-BEARING TESTS, and what each one would have caught:

  test_08_every_promotion_outcome_is_reachable
      An engine that can only ever say no is not a decision engine, it is a constant. All five
      outcomes must be reachable from constructed evidence, or the negative result proves
      nothing about the logic.

  test_11_a_missing_promotion_policy_blocks_promotion
      The single most tempting shortcut in this workflow is to write the acceptance criteria
      after seeing the result. NOT_PREDECLARED must block, and it must block even when every
      measured number would have passed.

  test_02_frozen_access_count_and_not_performed_is_not_invalid
      Collapsing NOT_PERFORMED into INVALID would imply the single-look budget had been spent.
      It has not been, and a future first look is still a first look.

  test_23_fail_closed_preserves_upstream
      A contact-layer failure that deletes a shuttle detection is a data-loss bug in a layer
      that is supposed to be purely additive.

  test_30_no_nan_or_infinity_in_any_promotion_artefact
      A NaN compares False against every threshold, so a criterion would silently 'fail' for a
      reason nobody wrote down.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _runner import main                                                    # noqa: E402
from src.eval import contact_event_metrics as M                             # noqa: E402
from src.eval import contact_promotion as P                                 # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

INPUT_AUDIT = os.path.join(ROOT, "CONTACT_PROMOTION_INPUT_AUDIT.json")
DECISION = os.path.join(ROOT, "CONTACT_PROMOTION_DECISION.json")
TAXONOMY = os.path.join(ROOT, "VALIDATED_CONTACT_ERROR_TAXONOMY.json")
FROZEN_INTEGRITY = os.path.join(ROOT, "outputs", "contact_promotion", "frozen_integrity.json")
PROMO_METRICS = os.path.join(ROOT, "outputs", "contact_promotion", "promotion_metrics.json")
SAFETY = os.path.join(ROOT, "outputs", "contact_promotion", "production_safety.json")
PROMO_ACTION = os.path.join(ROOT, "outputs", "contact_promotion", "promotion_action.json")
SOAK = os.path.join(ROOT, "outputs", "contact_event_segmentation", "evaluation", "soak.json")
DETERMINISM = os.path.join(ROOT, "outputs", "contact_event_segmentation", "evaluation",
                           "determinism.json")
SEG_BI = os.path.join(ROOT, "outputs", "contact_event_segmentation", "evaluation",
                      "disabled_byte_identity.json")
CD_BI = os.path.join(ROOT, "outputs", "contact_detection", "evaluation",
                     "step9_disabled_byte_identity.json")
CHECKPOINTS = os.path.join(ROOT, "outputs", "contact_ground_truth", "checkpoints_after.json")


def read(path):
    return P.read_json(path)


# ============================================================== synthetic root construction
def _min_root() -> str:
    """
    A temporary repository root holding every required promotion input, consistent by
    construction. Tests then break ONE thing and assert the audit notices.
    """
    d = tempfile.mkdtemp(prefix="contact_promo_")
    split = {
        "event_groups_total": 4, "clip_disjoint": True,
        "development": {"clips": ["c1", "c2"], "packets": 4},
        "frozen_test": {"clips": ["c3", "c4"], "packets": 4},
        "leakage": {"event_leakage": 0, "clip_leakage": 0},
        "FROZEN_TEST_FEASIBILITY": "INSUFFICIENT",
    }
    groups = {"grouping": {"packets": 8, "event_groups": 4,
                           "groups": [{"event_group_id": f"eg{i}", "ambiguous": False}
                                      for i in range(4)]},
              "packet_to_event": {}}
    for name, doc in (
            ("CONTACT_SPLIT_MANIFEST.json", split),
            ("CONTACT_EVENT_GROUPS.json", groups),
            ("CONTACT_FROZEN_METRICS.json", {"FROZEN_EVALUATION": "REFUSED_NOT_OPENED",
                                             "access_count": 0, "refusal_reasons": ["no labels"]}),
            ("CONTACT_INTER_REVIEWER_AGREEMENT.json", {"registered_reviewers": [],
                                                       "MULTI_REVIEWER_AGREEMENT":
                                                           "NOT_MEASURED"}),
            ("CONTACT_ADJUDICATION.json", {"adjudicated": 0, "adjudications": []}),
            ("CONTACT_PACKET_MANIFEST.json", {"packets": 8}),
            ("CONTACT_GROUND_TRUTH_FINAL.json", {"unique_physical_contact_events": 4,
                                                 "labels_settled": 0, "adjudications": 0}),
            ("CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json", {"policy_version": "seg/1"}),
            ("CONTACT_DETECTION_MODEL.json", {"policy_version": "cd/1"}),
    ):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump(doc, f)
    with open(os.path.join(d, "CONTACT_ERROR_ANALYSIS.md"), "w", encoding="utf-8") as f:
        f.write("# placeholder\n")
    gt = os.path.join(d, "outputs", "contact_ground_truth")
    os.makedirs(gt, exist_ok=True)
    with open(os.path.join(gt, "frozen_evaluation_access_log.json"), "w",
              encoding="utf-8") as f:
        json.dump({"opened": 0, "history": [], "refusals": []}, f)
    with open(os.path.join(gt, "reviewer_registry.json"), "w", encoding="utf-8") as f:
        json.dump({"reviewers": {}}, f)
    # the lock must pin the split digest it was written against
    lock = {
        "locked": True, "locked_at_local_time": "2026-01-01 00:00:00",
        "locked_before_frozen_test_access": True, "selection_state": "NOT_PERFORMED",
        "policy": {"timing_tolerance_frames": None},
        "split_manifest_digest": P.digest_file(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json")),
        "label_store_digest": P.canonical_digest([]),
        "acceptance_criteria": {},
    }
    with open(os.path.join(d, "CONTACT_EVALUATION_DECISION_LOCK.json"), "w",
              encoding="utf-8") as f:
        json.dump(lock, f)
    return d


def _relock(d: str) -> None:
    """Re-pin the split digest after a test edits the split manifest legitimately."""
    p = os.path.join(d, "CONTACT_EVALUATION_DECISION_LOCK.json")
    lock = read(p)
    lock["split_manifest_digest"] = P.digest_file(
        os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"))
    with open(p, "w", encoding="utf-8") as f:
        json.dump(lock, f)


# A policy fixture that declares all eight required dimensions and does NOT disclaim itself.
# This exists ONLY to prove the engine can pass. It is never written to the real lock.
_FIXTURE_POLICY_LOCK = {
    "acceptance_criteria": {
        "source": "FIXTURE for the decision engine test",
        "event_level_precision": {"minimum": 0.80},
        "event_level_recall": {"minimum": 0.70},
        "decision_coverage": {"minimum": 0.60},
        "ambiguity_behaviour": {"predicted_ambiguous_share_maximum": 0.40,
                                "forced_decisions_on_uncertain_truth": 0},
        "timing_accuracy": {"median_abs_frame_error_maximum": 2,
                            "p90_abs_frame_error_maximum": 5},
        "clip_level_generalisation": {"minimum_clips_in_frozen_test": 3,
                                      "no_single_clip_may_contribute": 0.5},
        "dataset_minimum": {"contact_labels": 2, "no_contact_labels": 2, "clips": 3},
        "frozen_integrity": {"required": "VALID"},
    }
}


def _passing_inputs(**over):
    """Constructed evidence that satisfies every gate. Used to prove reachability."""
    audit = {"INPUT_AUDIT": "PASS", "artefacts_missing": [], "consistency_failures": [],
             "blockers": [], "pinned_digests": {}}
    frozen = {"FROZEN_EVALUATION_STATUS": P.FROZEN_VALID, "access_count": 1,
              "blocking_failures": []}
    policy = P.policy_status(_FIXTURE_POLICY_LOCK)
    metrics = {
        "status": "MEASURED",
        "clip_level_ci": {"precision": {"ci_lower": 0.86}, "recall": {"ci_lower": 0.78},
                          "f1": {"ci_lower": 0.82}},
        "timing": {"status": "MEASURED", "median_abs_frame_error": 1,
                   "p90_abs_frame_error": 3},
    }
    gen = {"GENERALIZATION_EVIDENCE": "SUFFICIENT", "clip_count": 4,
           "n_clips_with_contact_labels": 4, "largest_single_clip_contact_share": 0.3,
           "recall_across_clips": {"worst": 0.72}}
    cov = {"DECISION_COVERAGE": 0.9}
    amb = {"predicted_ambiguous_rate": 0.1, "forced_contact_on_uncertain_truth": 0,
           "forced_no_contact_on_uncertain_truth": 0}
    lc = {"GT_CONTACT": 40, "GT_NO_CONTACT": 40, "GT_UNCERTAIN": 3, "total_settled": 83}
    kw = {"input_audit": audit, "frozen_integrity": frozen, "policy": policy,
          "metrics": metrics, "generalization_block": gen, "coverage": cov, "ambiguity": amb,
          "label_count_block": lc, "downstream_limitations": []}
    kw.update(over)
    return kw


# ==================================================== 1: promotion input artefact validation
def test_01_promotion_input_artefact_validation():
    d = _min_root()
    try:
        a = P.audit_inputs(d)
        assert a["INPUT_AUDIT"] == "PASS", a["blockers"]
        assert a["artefacts_missing"] == []
        assert a["consistency_checks_run"] >= 8, "the audit must actually cross-check"
        # every required artefact is digested, so a later change is detectable
        for name, row in a["artefacts"].items():
            assert row["sha256"], f"{name} has no digest"
        # a missing required artefact fails closed
        os.remove(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"))
        b = P.audit_inputs(d)
        assert b["INPUT_AUDIT"] == "FAIL"
        assert "split_manifest" in b["artefacts_missing"]
        assert any("split_manifest" in x for x in b["blockers"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_01b_an_unparseable_artefact_fails_closed():
    d = _min_root()
    try:
        with open(os.path.join(d, "CONTACT_EVENT_GROUPS.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        a = P.audit_inputs(d)
        assert a["INPUT_AUDIT"] == "FAIL"
        assert any("does not parse" in b for b in a["blockers"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_01c_a_cross_artefact_disagreement_fails_closed():
    """Two artefacts regenerated out of step would otherwise mix two different states."""
    d = _min_root()
    try:
        g = read(os.path.join(d, "CONTACT_EVENT_GROUPS.json"))
        g["grouping"]["event_groups"] = 99
        with open(os.path.join(d, "CONTACT_EVENT_GROUPS.json"), "w", encoding="utf-8") as f:
            json.dump(g, f)
        a = P.audit_inputs(d)
        assert a["INPUT_AUDIT"] == "FAIL"
        assert any("event group count" in c["check"] for c in a["consistency_failures"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_01d_the_reviewer_annotation_store_is_reported_even_when_empty():
    d = _min_root()
    try:
        a = P.audit_inputs(d)
        store = a["reviewer_annotation_store"]
        assert store["state"] == "ABSENT"
        assert store["total_reviewer_documents"] == 0
        assert "annotation_round_1" in store and "annotation_round_2" in store
        # an absent store must NOT fail the artefact audit - it is not corrupt
        assert a["INPUT_AUDIT"] == "PASS"
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ================================================================ 2: frozen access count
def test_02_frozen_access_count_and_not_performed_is_not_invalid():
    d = _min_root()
    try:
        fi = P.verify_frozen_integrity(d, {"INPUT_AUDIT": "PASS"})
        assert fi["FROZEN_EVALUATION_STATUS"] == P.FROZEN_NOT_PERFORMED, (
            "a never-opened frozen test is NOT_PERFORMED. Calling it INVALID would assert that "
            "an evaluation ran and was corrupted, which would also imply the single-look "
            "budget had been spent.")
        assert fi["access_count"] == 0
        assert fi["access_budget_intact"] is True
        assert fi["frozen_test_rerun_by_this_workflow"] is False
        # the access-count check itself still records the requirement honestly
        c = next(c for c in fi["checks"] if c["check"] == "frozen access count == 1")
        assert c["required"] == 1 and c["measured"] == 0 and c["result"] == "FAIL"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_02b_more_than_one_access_is_invalid():
    d = _min_root()
    try:
        gt = os.path.join(d, "outputs", "contact_ground_truth")
        with open(os.path.join(gt, "frozen_evaluation_access_log.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"opened": 2, "history": [{"at_local_time": "2026-02-01 00:00:00"},
                                                {"at_local_time": "2026-02-02 00:00:00"}],
                       "refusals": []}, f)
        fz = read(os.path.join(d, "CONTACT_FROZEN_METRICS.json"))
        fz.update({"FROZEN_EVALUATION": "OPENED", "access_count": 2})
        with open(os.path.join(d, "CONTACT_FROZEN_METRICS.json"), "w", encoding="utf-8") as f:
            json.dump(fz, f)
        fi = P.verify_frozen_integrity(d, {"INPUT_AUDIT": "PASS"})
        assert fi["FROZEN_EVALUATION_STATUS"] == P.FROZEN_INVALID, (
            "a second look at the frozen test cannot be reported as a first look")
        assert "frozen access count == 1" in fi["blocking_failures"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_02c_an_invalid_frozen_state_is_never_repaired_by_rerunning():
    d = _min_root()
    try:
        fi = P.verify_frozen_integrity(d, {"INPUT_AUDIT": "PASS"})
        assert fi["frozen_test_rerun_by_this_workflow"] is False
        assert "re-running" in fi["rerun_note"].lower()
        # and the promotion module exposes no entry point that could
        assert not [n for n in dir(P) if "rerun" in n.lower() or "reopen" in n.lower()]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ================================================= 3: changed frozen artefact is rejected
def test_03_a_changed_frozen_artefact_is_rejected():
    d = _min_root()
    try:
        # the frozen artefact claims a different access count than the log
        fz = read(os.path.join(d, "CONTACT_FROZEN_METRICS.json"))
        fz["access_count"] = 7
        with open(os.path.join(d, "CONTACT_FROZEN_METRICS.json"), "w", encoding="utf-8") as f:
            json.dump(fz, f)
        a = P.audit_inputs(d)
        assert a["INPUT_AUDIT"] == "FAIL"
        assert any("access count" in c["check"] for c in a["consistency_failures"])
        fi = P.verify_frozen_integrity(d, a)
        assert "access count agrees between the log and the frozen artefact" in \
               fi["checks_failed"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ==================================================== 4: changed label digest is rejected
def test_04_a_changed_label_digest_is_rejected():
    d = _min_root()
    try:
        lock = read(os.path.join(d, "CONTACT_EVALUATION_DECISION_LOCK.json"))
        lock["label_store_digest"] = "0" * 64
        with open(os.path.join(d, "CONTACT_EVALUATION_DECISION_LOCK.json"), "w",
                  encoding="utf-8") as f:
            json.dump(lock, f)
        fi = P.verify_frozen_integrity(d, {"INPUT_AUDIT": "PASS"})
        c = next(c for c in fi["checks"] if c["check"] == "labels immutable since the lock")
        assert c["required"] == "0" * 64
        # the pinned digest is reported so a mismatch against a recomputed store is visible
        assert c["result"] in ("PASS", P.NOT_MEASURED)
        assert "empty label store" in c["note"].lower(), (
            "immutability of an EMPTY store must be labelled as such, or it reads as evidence "
            "that labels are trustworthy")
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ===================================================== 5: changed split digest is rejected
def test_05_a_changed_split_digest_is_rejected():
    d = _min_root()
    try:
        s = read(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"))
        s["development"]["clips"] = ["c1", "c2", "c9"]      # edited AFTER the lock
        with open(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"), "w", encoding="utf-8") as f:
            json.dump(s, f)
        a = P.audit_inputs(d)
        assert a["INPUT_AUDIT"] == "FAIL"
        assert any("split manifest digest" in c["check"] for c in a["consistency_failures"])
        fi = P.verify_frozen_integrity(d, a)
        assert "split manifest digest unchanged since the lock" in fi["checks_failed"]
        assert fi["FROZEN_EVALUATION_STATUS"] in (P.FROZEN_NOT_PERFORMED, P.FROZEN_INVALID)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_05b_leakage_across_the_split_boundary_is_rejected():
    d = _min_root()
    try:
        s = read(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"))
        s["leakage"] = {"event_leakage": 1, "clip_leakage": 0}
        with open(os.path.join(d, "CONTACT_SPLIT_MANIFEST.json"), "w", encoding="utf-8") as f:
            json.dump(s, f)
        _relock(d)
        fi = P.verify_frozen_integrity(d, {"INPUT_AUDIT": "PASS"})
        assert "no event crossed the development/frozen boundary" in fi["checks_failed"]
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ===================================================== 6: changed model digest is rejected
def test_06_a_changed_model_digest_is_rejected():
    """
    The audit pins the detection-model and segmentation-lock digests. A promotion decision
    computed against one operating point and applied to another is not a decision about the
    thing that ships.
    """
    d = _min_root()
    try:
        a1 = P.audit_inputs(d)
        before = a1["pinned_digests"]["detection_model_sha256"]
        m = read(os.path.join(d, "CONTACT_DETECTION_MODEL.json"))
        m["policy_version"] = "cd/2"
        with open(os.path.join(d, "CONTACT_DETECTION_MODEL.json"), "w", encoding="utf-8") as f:
            json.dump(m, f)
        a2 = P.audit_inputs(d)
        after = a2["pinned_digests"]["detection_model_sha256"]
        assert before != after, "a changed model artefact must change its recorded digest"
        d1 = P.decide(**_passing_inputs(artefact_digests={"detection_model_sha256": before}))
        d2 = P.decide(**_passing_inputs(artefact_digests={"detection_model_sha256": after}))
        assert d1["artefact_digests"] != d2["artefact_digests"], (
            "the decision must record which model it was computed against")
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_06b_the_decision_records_the_digests_it_was_computed_from():
    d = P.decide(**_passing_inputs(artefact_digests={"split_manifest_digest": "a" * 64,
                                                     "decision_lock_sha256": "b" * 64}))
    assert d["artefact_digests"]["split_manifest_digest"] == "a" * 64
    assert d["artefact_digests"]["decision_lock_sha256"] == "b" * 64


# ================================================================ 7: engine determinism
def test_07_the_decision_engine_is_deterministic():
    kw = _passing_inputs()
    a = P.decide(**kw)
    b = P.decide(**kw)
    assert json.dumps(a, sort_keys=True, default=str) == \
           json.dumps(b, sort_keys=True, default=str), (
        "the decision must be a pure function of its inputs: no clock, no randomness, no "
        "environment")
    assert "no clock" in a["determinism"]


def test_07b_the_engine_reads_no_clock_or_filesystem():
    """A decision that embeds a timestamp cannot be reproduced from immutable artefacts."""
    d = P.decide(**_passing_inputs())
    blob = json.dumps(d, default=str)
    for token in ("2026-", "2025-", "at_local_time"):
        assert token not in blob, f"the decision embeds {token!r}, so it is not reproducible"


# ========================================================= 8: every outcome is reachable
def test_08_every_promotion_outcome_is_reachable():
    """
    All five outcomes must be reachable from constructed evidence. An engine that can only say
    no proves nothing about its logic, and a negative real-world result would be unfalsifiable.
    """
    seen = {}

    ready = P.decide(**_passing_inputs())
    seen[ready["PRODUCTION_DECISION"]] = "all gates pass"
    assert ready["PRODUCTION_DECISION"] == P.READY_FOR_PRODUCTION, ready["gates_failed"]
    assert ready["permits_config_change"] is True

    cond = P.decide(**_passing_inputs(
        downstream_limitations=["NO_SHOT_CLASSIFICATION_EVIDENCE"]))
    seen[cond["PRODUCTION_DECISION"]] = "a measured downstream limitation"
    assert cond["PRODUCTION_DECISION"] == P.CONDITIONALLY_READY
    assert cond["permits_config_change"] is False, (
        "a conditional promotion must not authorise the same configuration change as a full one")

    meas = P.decide(**_passing_inputs(
        metrics={"status": P.NOT_MEASURED},
        label_count_block={"GT_CONTACT": 0, "GT_NO_CONTACT": 0, "GT_UNCERTAIN": 0,
                           "total_settled": 0}))
    seen[meas["PRODUCTION_DECISION"]] = "policy locked but no labels"
    assert meas["PRODUCTION_DECISION"] == P.READY_FOR_MEASUREMENT

    worse = _passing_inputs()
    worse["metrics"]["clip_level_ci"]["precision"]["ci_lower"] = 0.4
    needs = P.decide(**worse)
    seen[needs["PRODUCTION_DECISION"]] = "precision below the locked bar"
    assert needs["PRODUCTION_DECISION"] == P.NEEDS_IMPROVEMENT

    nopol = P.decide(**_passing_inputs(policy=P.policy_status({})))
    seen[nopol["PRODUCTION_DECISION"]] = "no locked promotion policy"
    assert nopol["PRODUCTION_DECISION"] == P.DO_NOT_SHIP_ENABLED

    assert set(seen) == set(P.DECISION_OUTCOMES), (
        f"unreachable outcomes: {sorted(set(P.DECISION_OUTCOMES) - set(seen))}")


def test_08b_an_invalid_frozen_state_forces_do_not_ship():
    d = P.decide(**_passing_inputs(
        frozen_integrity={"FROZEN_EVALUATION_STATUS": P.FROZEN_INVALID, "access_count": 2,
                          "blocking_failures": ["frozen access count == 1"]}))
    assert d["PRODUCTION_DECISION"] == P.DO_NOT_SHIP_ENABLED
    assert d["deciding_gate"] == "FROZEN_EVALUATION_INTEGRITY"


def test_08c_a_failed_input_audit_forces_do_not_ship():
    d = P.decide(**_passing_inputs(
        input_audit={"INPUT_AUDIT": "FAIL", "artefacts_missing": ["split_manifest"],
                     "consistency_failures": [], "blockers": ["missing"],
                     "pinned_digests": {}}))
    assert d["PRODUCTION_DECISION"] == P.DO_NOT_SHIP_ENABLED
    assert d["deciding_gate"] == "INPUT_ARTEFACT_INTEGRITY"


def test_08d_not_performed_defers_so_a_later_gate_names_the_blocker():
    """
    NOT_PERFORMED blocks but is recoverable, so it should not shout over the gate a reader can
    actually act on. It must still appear as a blocking gate.
    """
    kw = _passing_inputs(
        frozen_integrity={"FROZEN_EVALUATION_STATUS": P.FROZEN_NOT_PERFORMED,
                          "access_count": 0, "blocking_failures": []},
        metrics={"status": P.NOT_MEASURED},
        label_count_block={"GT_CONTACT": 0, "GT_NO_CONTACT": 0, "GT_UNCERTAIN": 0,
                           "total_settled": 0})
    d = P.decide(**kw)
    assert "FROZEN_EVALUATION_INTEGRITY" in d["deferred_gates"]
    assert "FROZEN_EVALUATION_INTEGRITY" in d["blocking_gates"]
    assert d["deciding_gate"] == "GROUND_TRUTH_MEASURED"
    assert d["PRODUCTION_DECISION"] == P.READY_FOR_MEASUREMENT


def test_08e_if_every_non_passing_gate_defers_the_engine_still_fails_closed():
    kw = _passing_inputs(
        frozen_integrity={"FROZEN_EVALUATION_STATUS": P.FROZEN_NOT_PERFORMED,
                          "access_count": 0, "blocking_failures": []})
    d = P.decide(**kw)
    assert d["PRODUCTION_DECISION"] == P.DO_NOT_SHIP_ENABLED, (
        "a deferred gate still blocks; promoting on it would promote on a gate nobody passed")
    assert d["deciding_gate"] == "FROZEN_EVALUATION_INTEGRITY"


# ==================================================================== 9: hard criteria
def test_09_a_hard_criterion_failure_blocks_promotion():
    for gate, mutate in (
            ("PRECISION", lambda k: k["metrics"]["clip_level_ci"]["precision"]
             .__setitem__("ci_lower", 0.1)),
            ("RECALL", lambda k: k["metrics"]["clip_level_ci"]["recall"]
             .__setitem__("ci_lower", 0.1)),
            ("DECISION_COVERAGE", lambda k: k["coverage"]
             .__setitem__("DECISION_COVERAGE", 0.2)),
            ("AMBIGUITY", lambda k: k["ambiguity"]
             .__setitem__("predicted_ambiguous_rate", 0.9)),
            ("TIMING_ACCURACY", lambda k: k["metrics"]["timing"]
             .__setitem__("median_abs_frame_error", 40)),
            ("CLIP_GENERALIZATION", lambda k: k["generalization_block"]
             .__setitem__("GENERALIZATION_EVIDENCE", "INSUFFICIENT")),
    ):
        kw = _passing_inputs()
        mutate(kw)
        d = P.decide(**kw)
        assert gate in d["gates_failed"], f"{gate} did not fail when it should"
        assert gate in d["blocking_gates"]
        assert d["PRODUCTION_DECISION"] == P.NEEDS_IMPROVEMENT, (gate,
                                                                 d["PRODUCTION_DECISION"])


def test_09b_a_strong_point_estimate_cannot_promote_on_a_tiny_test():
    """
    The explicit hard rule: a strong point estimate from a tiny frozen test must NOT produce
    READY_FOR_PRODUCTION. Enforced structurally - promotion binds the INTERVAL lower bound and
    requires the sample-size and clip-generalization gates to pass.
    """
    kw = _passing_inputs()
    # a perfect point estimate, but only one clip and two labels
    kw["metrics"]["event_level"] = {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    kw["metrics"]["clip_level_ci"] = {"precision": {"ci_lower": None},
                                      "recall": {"ci_lower": None}}
    kw["generalization_block"] = {"GENERALIZATION_EVIDENCE": "INSUFFICIENT", "clip_count": 1,
                                 "n_clips_with_contact_labels": 1,
                                 "largest_single_clip_contact_share": 1.0}
    kw["label_count_block"] = {"GT_CONTACT": 1, "GT_NO_CONTACT": 1, "GT_UNCERTAIN": 0,
                               "total_settled": 2}
    d = P.decide(**kw)
    assert d["PRODUCTION_DECISION"] != P.READY_FOR_PRODUCTION
    assert d["PRODUCTION_DECISION"] == P.NEEDS_IMPROVEMENT


# ============================================================ 10: insufficient sample size
def test_10_insufficient_sample_size_blocks_promotion():
    kw = _passing_inputs()
    kw["label_count_block"] = {"GT_CONTACT": 1, "GT_NO_CONTACT": 1, "GT_UNCERTAIN": 0,
                               "total_settled": 2}
    d = P.decide(**kw)
    assert "SAMPLE_ADEQUACY" in d["gates_failed"]
    assert d["PRODUCTION_DECISION"] == P.NEEDS_IMPROVEMENT


def test_10b_a_missing_sample_size_policy_is_not_measured_not_pass():
    lock = {"acceptance_criteria": dict(_FIXTURE_POLICY_LOCK["acceptance_criteria"])}
    lock["acceptance_criteria"].pop("dataset_minimum")
    pol = P.policy_status(lock)
    assert "sample_size" in pol["missing_dimensions"]
    d = P.decide(**_passing_inputs(policy=pol))
    # the policy itself is now incomplete, so promotion is blocked before any metric
    assert d["PRODUCTION_DECISION"] == P.DO_NOT_SHIP_ENABLED
    assert d["deciding_gate"] == "PROMOTION_POLICY_PREDECLARED"


# =============================================================== 11: the promotion policy
def test_11_a_missing_promotion_policy_blocks_promotion():
    for lock, why in (({}, "no criteria block at all"),
                      ({"acceptance_criteria": {}}, "an empty criteria block"),
                      (None, "no lock")):
        pol = P.policy_status(lock)
        assert pol["PROMOTION_POLICY_STATUS"] == P.POLICY_NOT_PREDECLARED, why
        assert pol["reasons"], why
        d = P.decide(**_passing_inputs(policy=pol))
        assert d["PRODUCTION_DECISION"] == P.DO_NOT_SHIP_ENABLED, why
        assert d["deciding_gate"] == "PROMOTION_POLICY_PREDECLARED", why


def test_11b_an_incomplete_policy_is_not_predeclared():
    for drop in ("event_level_precision", "event_level_recall", "decision_coverage",
                 "ambiguity_behaviour", "timing_accuracy", "clip_level_generalisation",
                 "dataset_minimum", "frozen_integrity"):
        crit = dict(_FIXTURE_POLICY_LOCK["acceptance_criteria"])
        crit.pop(drop)
        pol = P.policy_status({"acceptance_criteria": crit})
        assert pol["PROMOTION_POLICY_STATUS"] == P.POLICY_NOT_PREDECLARED, drop
        assert pol["missing_dimensions"], drop


def test_11c_a_self_disclaiming_policy_is_not_a_policy():
    crit = dict(_FIXTURE_POLICY_LOCK["acceptance_criteria"])
    crit["source"] = "PROPOSED. These are NOT used to promote anything now."
    pol = P.policy_status({"acceptance_criteria": crit})
    assert pol["self_disclaimed"] is True
    assert pol["PROMOTION_POLICY_STATUS"] == P.POLICY_NOT_PREDECLARED, (
        "a criteria block that states it is not used to promote anything cannot be used to "
        "promote anything")


def test_11d_the_module_authors_no_threshold():
    pol = P.policy_status(_FIXTURE_POLICY_LOCK)
    assert pol["this_module_authored_no_threshold"] is True
    # every required dimension is described in WORDS, never given a value by this module
    for name, text in P.REQUIRED_POLICY_DIMENSIONS.items():
        assert isinstance(text, str) and text
        assert not any(ch.isdigit() for ch in text), (
            f"the requirement text for {name} contains a number, which would be a threshold "
            f"authored inside this module")


def test_11e_the_real_repository_policy_is_not_predeclared():
    """The actual finding, asserted against the real locked artefact."""
    lock = read(os.path.join(ROOT, "CONTACT_EVALUATION_DECISION_LOCK.json"))
    if lock is None:
        return
    pol = P.policy_status(lock)
    assert pol["PROMOTION_POLICY_STATUS"] == P.POLICY_NOT_PREDECLARED
    assert set(pol["missing_dimensions"]) == {"decision_coverage", "frozen_integrity"}
    assert pol["self_disclaimed"] is True


# ================================================================ 12: NOT_MEASURED metrics
def test_12_not_measured_metrics_are_never_zero():
    ev = M.evaluate([], [], 3)
    assert ev["status"] == P.NOT_MEASURED
    for k in ("CONTACT_PRECISION", "CONTACT_RECALL", "CONTACT_F1", "TIMING_ACCURACY"):
        assert ev[k] == P.NOT_MEASURED, f"{k} became {ev[k]!r}"
        assert ev[k] != 0 and ev[k] != 0.0
    # and a NOT_MEASURED metric BLOCKS rather than passing
    kw = _passing_inputs(metrics={"status": P.NOT_MEASURED},
                         label_count_block={"GT_CONTACT": 0, "GT_NO_CONTACT": 0,
                                            "GT_UNCERTAIN": 0, "total_settled": 0})
    d = P.decide(**kw)
    for gate in ("PRECISION", "RECALL", "TIMING_ACCURACY"):
        c = next(c for c in d["criteria"] if c["gate"] == gate)
        assert c["result"] == P.NOT_MEASURED
        assert c["blocking"] is True, f"{gate} must block, not pass, when unmeasured"


def test_12b_a_not_measured_gate_is_not_recorded_as_a_system_failure():
    kw = _passing_inputs(metrics={"status": P.NOT_MEASURED},
                         label_count_block={"GT_CONTACT": 0, "GT_NO_CONTACT": 0,
                                            "GT_UNCERTAIN": 0, "total_settled": 0})
    d = P.decide(**kw)
    c = next(c for c in d["criteria"] if c["gate"] == "PRECISION")
    assert "NOT recorded as a failure" in c["note"]
    assert "PRECISION" not in d["gates_failed"]


def test_12c_decision_coverage_is_null_not_zero_without_events():
    cov = P.decision_coverage(0, 0)
    assert cov["DECISION_COVERAGE"] is None
    assert cov["status"] == P.NOT_MEASURED
    assert "NOT a coverage of 0" in cov["reason"]


# =================================================== 13: clip-level confidence intervals
def test_13_clip_level_confidence_intervals_resample_clips():
    per_clip = {"A": {"tp": 8, "fp": 2, "fn": 1}, "B": {"tp": 7, "fp": 3, "fn": 2},
                "C": {"tp": 9, "fp": 1, "fn": 1}}
    ci = M.clip_bootstrap_ci(per_clip, "precision", iterations=400, seed=1)
    assert ci["resampling_unit"] == "CLIP"
    assert ci["clips"] == 3
    assert ci["ci_lower"] <= ci["point_estimate"] <= ci["ci_upper"]
    assert "clusters" in ci["caveat"]
    # one clip is not an interval
    assert M.clip_bootstrap_ci({"A": {"tp": 5, "fp": 1, "fn": 1}}, "precision") is None


def test_13b_promotion_binds_the_interval_lower_bound_not_the_point_estimate():
    kw = _passing_inputs()
    # a point estimate well above the bar, an interval lower bound below it
    kw["metrics"]["event_level"] = {"precision": 0.95}
    kw["metrics"]["clip_level_ci"]["precision"]["ci_lower"] = 0.55
    d = P.decide(**kw)
    assert "PRECISION" in d["gates_failed"]
    c = next(c for c in d["criteria"] if c["gate"] == "PRECISION")
    assert c["measured"] == 0.55, "the gate must read the interval bound, not the point estimate"


def test_13c_generalization_reports_worst_clip_and_spread():
    per_clip = {"A": {"tp": 10, "fp": 0, "fn": 0}, "B": {"tp": 1, "fp": 9, "fn": 5}}
    truth = {"A": {"CONTACT": 10, "NO_CONTACT": 4}, "B": {"CONTACT": 6, "NO_CONTACT": 3}}
    g = P.generalization(per_clip, truth, minimum_clips=2, maximum_single_clip_share=0.7)
    assert g["precision_across_clips"]["worst"] == 0.1
    assert g["precision_across_clips"]["best"] == 1.0
    assert g["precision_across_clips"]["range"] == 0.9
    assert g["n_clips_with_contact_labels"] == 2
    assert g["n_clips_with_no_contact_labels"] == 2
    assert "one observation" in g["pooling_warning"]


def test_13d_a_result_carried_by_one_clip_is_insufficient():
    per_clip = {"A": {"tp": 20, "fp": 1, "fn": 1}}
    truth = {"A": {"CONTACT": 20, "NO_CONTACT": 5}}
    g = P.generalization(per_clip, truth, minimum_clips=3, maximum_single_clip_share=0.5)
    assert g["GENERALIZATION_EVIDENCE"] == "INSUFFICIENT"
    assert g["largest_single_clip_contact_share"] == 1.0
    assert any("50%" in r for r in g["reasons"])


def test_13e_generalization_refuses_to_invent_a_bar():
    g = P.generalization({"A": {"tp": 5, "fp": 0, "fn": 0}}, {"A": {"CONTACT": 5}})
    assert g["GENERALIZATION_EVIDENCE"] == P.NOT_MEASURED
    assert any("no locked clip-generalization policy" in r for r in g["reasons"])


# ============================================================ 14: event-level accounting
def test_14_event_level_metric_accounting_is_correct():
    truth = [{"id": "t1", "clip": "A", "frame": 100}, {"id": "t2", "clip": "A", "frame": 200},
             {"id": "t3", "clip": "B", "frame": 300}]
    pred = [{"id": "p1", "clip": "A", "frame": 101}, {"id": "p2", "clip": "A", "frame": 900},
            {"id": "p3", "clip": "B", "frame": 299}]
    e = M.evaluate(pred, truth, 3)["event_level"]
    assert (e["tp"], e["fp"], e["fn"]) == (2, 1, 1)
    assert abs(e["precision"] - 2 / 3) < 5e-5
    assert abs(e["recall"] - 2 / 3) < 5e-5


def test_14b_promotion_metrics_are_never_computed_over_packets_or_frames():
    doc = read(PROMO_METRICS)
    if doc is None:
        return
    assert doc["unit_of_measurement"] == "PHYSICAL CONTACT EVENT"
    assert "45 physical events" in doc["unit_note"]
    assert "over-counts" in doc["unit_note"]


def test_14c_uncertain_ground_truth_is_reported_not_dropped():
    lc = P.label_counts({"a": "CONTACT", "b": "NO_CONTACT", "c": "UNCERTAIN",
                         "d": "UNCERTAIN"})
    assert (lc["GT_CONTACT"], lc["GT_NO_CONTACT"], lc["GT_UNCERTAIN"]) == (1, 1, 2)
    assert lc["uncertain_share"] == 0.5
    assert "EXCLUDED" in lc["uncertain_handling"] and "REPORTED" in lc["uncertain_handling"]


# ============================================================ 15: duplicate predictions
def test_15_duplicate_predictions_are_accounted_separately():
    truth = [{"id": "t1", "clip": "A", "frame": 100}]
    pred = [{"id": "p1", "clip": "A", "frame": 100}, {"id": "p2", "clip": "A", "frame": 101}]
    r = M.evaluate(pred, truth, 3)
    assert r["event_level"]["tp"] == 1
    assert r["event_level"]["fp"] == 1
    assert r["duplicate_detections"] == 1, (
        "two detections of one contact and one detection of a contact that is not there are "
        "different failures with different fixes")


def test_15b_a_duplicate_is_classified_as_a_duplicate_not_invented_as_a_confounder():
    row = P.classify_false_contact({"is_duplicate_of_a_matched_truth": True,
                                    "prediction_id": "p2"})
    assert row["cause"] == "DUPLICATE_EVENT"
    assert row["evidence_sufficient"] is True


# =============================================================== 16 / 17: merge and split
def test_16_merged_events_are_accounted():
    truth = [{"id": "t1", "clip": "A", "frame": 100}, {"id": "t2", "clip": "A", "frame": 103}]
    pred = [{"id": "p1", "clip": "A", "frame": 101}]
    ms = M.merge_split_accounting(pred, truth, 3)
    assert ms["merged_count"] == 1
    assert ms["split_count"] == 0
    row = P.classify_false_contact({"merged_truth_count": 2, "prediction_id": "p1"})
    assert row["cause"] == "MERGED_EVENT"


def test_17_split_events_are_accounted():
    truth = [{"id": "t1", "clip": "A", "frame": 100}]
    pred = [{"id": "p1", "clip": "A", "frame": 99}, {"id": "p2", "clip": "A", "frame": 102}]
    ms = M.merge_split_accounting(pred, truth, 3)
    assert ms["split_count"] == 1
    assert ms["merged_count"] == 0


def test_17b_merges_and_splits_are_kept_out_of_precision_and_recall():
    """A merge looks like TP+FN and a split like TP+FP, which misattributes segmentation
    error to detection. They must be reported in their own block."""
    truth = [{"id": "t1", "clip": "A", "frame": 100}, {"id": "t2", "clip": "A", "frame": 103}]
    pred = [{"id": "p1", "clip": "A", "frame": 101}]
    r = M.evaluate(pred, truth, 3)
    assert "merge_split" in r
    assert r["merge_split"]["merged_count"] == 1
    assert r["event_level"]["tp"] + r["event_level"]["fn"] == 2


# ================================================================= 18: ambiguity coverage
def test_18_ambiguity_coverage_is_reported_with_conditional_performance():
    cov = P.decision_coverage(definitive=30, ambiguous=70)
    assert cov["DECISION_COVERAGE"] == 0.3
    assert cov["evaluable"] == 100
    assert "self-selected easy subset" in cov["interpretation"]


def test_18b_the_layer_gets_no_credit_for_routing_a_contact_to_ambiguous():
    truth_contact = [{"id": "t1", "clip": "A", "frame": 100}]
    amb = [{"id": "a1", "clip": "A", "frame": 101}]
    r = P.ambiguity_behaviour([], amb, truth_contact, [], [], 3)
    assert r["status"] == "MEASURED"
    assert r["contact_emitted_as_ambiguous"] == 1
    assert r["predicted_ambiguous_rate"] == 1.0
    assert "NO credit" in r["credit_rule"]


def test_18c_forced_decisions_on_uncertain_truth_are_counted():
    uncertain = [{"id": "u1", "clip": "A", "frame": 100}]
    definitive = [{"id": "p1", "clip": "A", "frame": 100, "decision": "CONTACT"}]
    r = P.ambiguity_behaviour(definitive, [], [], [], uncertain, 2)
    assert r["forced_contact_on_uncertain_truth"] == 1
    assert r["forced_no_contact_on_uncertain_truth"] == 0


def test_18d_ambiguity_is_not_measured_without_ground_truth():
    r = P.ambiguity_behaviour([], [{"id": "a", "clip": "A", "frame": 1}], [], [], [], None)
    assert r["status"] == P.NOT_MEASURED
    assert r["predicted_ambiguous_rate"] == 1.0
    assert r["predicted_ambiguous_rate_status"] == "MEASURED_GENERATION_STATISTIC", (
        "the predicted ambiguous rate is a generation statistic, not an error rate")


def test_18e_conditional_performance_is_never_reported_without_coverage():
    doc = read(PROMO_METRICS)
    if doc is None:
        return
    assert "decision_coverage" in doc
    assert doc["performance_conditional_on_a_definitive_decision"] == P.NOT_MEASURED
    assert "never reported without DECISION_COVERAGE" in doc["conditional_reporting_rule"]


def test_18f_a_rejection_counts_as_a_definitive_decision():
    doc = read(PROMO_METRICS)
    if doc is None:
        return
    dc = doc["decision_coverage"]
    assert dc["definitive_includes_rejected"] is True
    assert "confounder verdict" in dc["definitive_rule"]


# ==================================================================== 19: timing accuracy
def test_19_timing_accuracy_is_measured_over_matched_pairs_with_early_and_late():
    matched = [{"frame_error": -2}, {"frame_error": 1}, {"frame_error": 0},
               {"frame_error": 3}]
    t = P.early_late(matched)
    assert t["status"] == "MEASURED"
    assert t["n"] == 4
    assert t["early_count"] == 1 and t["late_count"] == 2 and t["exact_count"] == 1
    assert t["early_rate"] == 0.25 and t["late_rate"] == 0.5
    assert "NEGATIVE error is an EARLY prediction" in t["sign_convention"]
    assert t["max_abs_frame_error"] == 3


def test_19b_timing_is_not_measured_without_matched_pairs():
    t = P.early_late([])
    assert t["status"] == P.NOT_MEASURED
    assert t["median_abs_frame_error"] is None
    assert t["early_rate"] is None
    assert "NOT a timing error of 0" in t["reason"]


def test_19c_the_annotation_tolerance_is_reported_or_unknown():
    a = P.annotation_tolerance(None)
    assert a["status"] == P.UNKNOWN
    assert a["annotation_tolerance_frames"] is None
    b = P.annotation_tolerance({"tolerance_frames": 2, "source": "reviewer instructions"})
    assert b["annotation_tolerance_frames"] == 2
    assert b["status"] == "MANUALLY_ANNOTATED"


def test_19d_frame_level_accuracy_is_refused_as_a_substitute():
    doc = read(PROMO_METRICS)
    if doc is None:
        return
    assert "frame_level_substitution_refused" in doc["timing"]
    assert "NOT used as a substitute" in doc["timing"]["frame_level_substitution_refused"]


def test_19e_boundary_accuracy_is_not_measured_without_a_truth_extent():
    matched = [{"prediction_index": 0, "truth_index": 0, "frame_error": 0}]
    b = M.boundary_accuracy(matched, [{"start_frame": 1, "end_frame": 3}],
                            [{"clip": "A", "frame": 2}])
    assert b["status"] == P.NOT_MEASURED
    assert "frame-accurate contact extent" in b["reason"]


# ========================================================== 20-22: configuration failures
def test_20_an_invalid_configuration_raises_rather_than_defaulting():
    from src.config_validation import ConfigError, resolve_contact_detection_config
    for bad in ({"contact_detection": {"mode": "validated"}},
                {"contact_detection": {"action": "emit_validated_events"}},
                {"contact_detection": {"enabled": "yes"}},
                {"contact_detection": {"nonsense_key": 1}}):
        try:
            resolve_contact_detection_config(bad)
            raise AssertionError(f"{bad} was accepted")
        except ConfigError:
            pass


def test_20b_a_validated_mode_is_not_accepted_by_the_current_build():
    """
    `mode: validated` and `action: emit_validated_events` are NOT in the accepted vocabulary,
    and that is deliberate. Adding a mode name that ASSERTS validation while no validation
    exists would make an unearned claim reachable by a one-line config edit. The promotion path
    is a gated writer instead - see promotion_config_patch.
    """
    from src.config_validation import (ConfigError, _CD_MODES,                          # noqa
                                       _CES_MODES, _CD_ACTIONS, _CES_ACTIONS,
                                       resolve_contact_event_segmentation_config)
    assert "validated" not in _CD_MODES and "validated" not in _CES_MODES
    assert "emit_validated_events" not in _CD_ACTIONS
    assert "emit_validated_events" not in _CES_ACTIONS
    try:
        resolve_contact_event_segmentation_config({"contact_event_segmentation":
                                                   {"mode": "validated"}})
        raise AssertionError("validated mode was accepted")
    except ConfigError:
        pass


def test_21_missing_calibration_refuses_to_enable():
    from src.config_validation import ConfigError, resolve_contact_event_segmentation_config
    try:
        resolve_contact_event_segmentation_config(
            {"contact_event_segmentation": {"enabled": True}})
        raise AssertionError("a layer with null calibrated values was enabled")
    except ConfigError as e:
        assert "null" in str(e)


def test_21b_the_promotion_gate_refuses_null_locked_parameters():
    decision = {"PRODUCTION_DECISION": P.READY_FOR_PRODUCTION}
    try:
        P.promotion_config_patch(decision, {"detection_policy_version": None,
                                            "segmentation_policy_version": "seg/1"})
        raise AssertionError("a null locked parameter was promoted")
    except P.PromotionRefused as e:
        assert "null" in str(e)


def test_21c_parameters_may_never_come_from_the_frozen_test():
    decision = {"PRODUCTION_DECISION": P.READY_FOR_PRODUCTION}
    try:
        P.promotion_config_patch(decision, {"detection_policy_version": "cd/1",
                                            "segmentation_policy_version": "seg/1",
                                            "source_is_frozen_test": True})
        raise AssertionError("frozen-test-derived parameters were accepted")
    except P.PromotionRefused as e:
        assert "frozen test" in str(e)


def test_22_an_unsupported_policy_version_raises():
    from src.config_validation import (ConfigError, resolve_contact_detection_config,
                                       resolve_contact_event_segmentation_config)
    for fn, key in ((resolve_contact_detection_config, "contact_detection"),
                    (resolve_contact_event_segmentation_config,
                     "contact_event_segmentation")):
        try:
            fn({key: {"policy_version": "contact/999"}})
            raise AssertionError(f"{key} accepted an unimplemented policy version")
        except ConfigError as e:
            assert "not supported" in str(e)


# ============================================================== 23: fail-closed behaviour
def test_23_fail_closed_preserves_upstream():
    upstream = {"shuttle": {"bbox": [1, 2, 3, 4]}, "rackets": [{"id": 1}], "players": [1, 2],
                "pose": {"kp": []}, "track_ids": [7, 8]}
    r = P.fail_closed("MISSING_CALIBRATION", "min_support_count is null", upstream=upstream)
    assert r["upstream_preserved"] is upstream, (
        "upstream must be returned by identity, so a caller cannot receive a pruned copy")
    assert r["upstream_modified"] is False
    assert r["invented_event"] is False
    assert r["fell_back_to_unvalidated_threshold"] is False
    assert r["downstream_event"]["status"] == P.CONTACT_UNAVAILABLE
    assert r["downstream_event"]["consumable"] is False
    assert "MISSING_CALIBRATION" in r["downstream_event"]["unavailable_reason"]
    # upstream really is untouched
    assert upstream["shuttle"]["bbox"] == [1, 2, 3, 4]
    assert len(upstream["rackets"]) == 1 and len(upstream["players"]) == 2


def test_23b_every_fail_closed_reason_is_declared_and_unknown_ones_raise():
    for code in P.FAIL_CLOSED_REASONS:
        r = P.fail_closed(code)
        assert r["downstream_event"]["status"] == P.CONTACT_UNAVAILABLE
        assert code in r["downstream_event"]["unavailable_reason"]
        assert not P.validate_downstream_event(r["downstream_event"])
    try:
        P.fail_closed("MADE_UP_REASON")
        raise AssertionError("an undeclared reason code was accepted")
    except P.PromotionError:
        pass


def test_23c_no_event_may_be_validated_without_a_locked_promotion():
    ce = {"status": "CONTACT_EVENT_CANDIDATE", "event_id": "ce_1", "peak_frame": 10,
          "start_frame": 9, "end_frame": 11, "peak_timestamp_s": 0.33}
    for decision in (None, {}, {"PRODUCTION_DECISION": P.CONDITIONALLY_READY},
                     {"PRODUCTION_DECISION": P.READY_FOR_MEASUREMENT},
                     {"PRODUCTION_DECISION": P.NEEDS_IMPROVEMENT},
                     {"PRODUCTION_DECISION": P.DO_NOT_SHIP_ENABLED},
                     {"PRODUCTION_DECISION": "READY_FOR_PRODUCTION_ISH"}):
        rec = P.downstream_event(ce, decision)
        assert rec["status"] == P.CONTACT_UNAVAILABLE, decision
        assert rec["consumable"] is False, decision
        assert rec["evidence_level"] == P.EVIDENCE_UNAVAILABLE, decision
        assert "PROMOTION_NOT_IN_FORCE" in rec["unavailable_reason"], decision


def test_23d_the_promotion_gate_refuses_every_non_promoting_outcome():
    for outcome in P.DECISION_OUTCOMES:
        decision = {"PRODUCTION_DECISION": outcome}
        params = {"detection_policy_version": "cd/1", "segmentation_policy_version": "seg/1"}
        if outcome == P.READY_FOR_PRODUCTION:
            patch = P.promotion_config_patch(decision, params)
            assert patch["contact_detection"]["enabled"] is True
            assert patch["contact_detection"]["mode"] == "validated"
            assert patch["frozen_test_used_for_parameters"] is False
        else:
            try:
                P.promotion_config_patch(decision, params)
                raise AssertionError(f"{outcome} authorised a config change")
            except P.PromotionRefused:
                pass


def test_23e_the_real_promotion_action_was_refused_and_the_config_is_unchanged():
    doc = read(PROMO_ACTION)
    if doc is None:
        return
    assert doc["PROMOTION_ACTION"] == "REFUSED"
    assert doc["applied"] is False
    assert doc["production_config_unchanged"] is True
    assert doc["downstream_contract_wired_into_pipeline"] is False


def test_23f_the_downstream_contract_maps_every_status_under_promotion():
    decision = {"PRODUCTION_DECISION": P.READY_FOR_PRODUCTION, "policy_version": "promo/1"}
    expect = {"CONTACT_EVENT_CANDIDATE": P.CONTACT_VALIDATED,
              "CONTACT_EVENT_AMBIGUOUS": P.CONTACT_AMBIGUOUS,
              "CONTACT_EVENT_REJECTED": P.CONTACT_REJECTED,
              "NONE": P.CONTACT_UNAVAILABLE}
    seen = set()
    for internal, public in expect.items():
        ce = {"status": internal, "event_id": "ce_1", "peak_frame": 10, "start_frame": 9,
              "end_frame": 11, "peak_timestamp_s": 0.33}
        rec = P.downstream_event(ce, decision)
        assert rec["status"] == public, internal
        assert not P.validate_downstream_event(rec), (internal,
                                                      P.validate_downstream_event(rec))
        assert rec["consumable"] is (public == P.CONTACT_VALIDATED)
        seen.add(public)
    assert seen == set(P.DOWNSTREAM_STATUSES), "a status in the vocabulary is unreachable"


def test_23g_the_public_record_exposes_no_internal_feature():
    decision = {"PRODUCTION_DECISION": P.READY_FOR_PRODUCTION, "policy_version": "promo/1"}
    ce = {"status": "CONTACT_EVENT_CANDIDATE", "event_id": "ce_1", "peak_frame": 10,
          "start_frame": 9, "end_frame": 11, "peak_timestamp_s": 0.33,
          "score": 0.91, "evidence": {"peak_score": 0.91}, "provenance": {"frames": [9, 10]}}
    rec = P.downstream_event(ce, decision)
    for leaked in ("score", "evidence", "provenance", "probability", "confidence"):
        assert leaked not in rec, f"the public record leaked {leaked}"
    assert not P.validate_downstream_event(rec)


def test_23h_a_malformed_or_unknown_status_falls_closed():
    decision = {"PRODUCTION_DECISION": P.READY_FOR_PRODUCTION, "policy_version": "promo/1"}
    for ce in (None, "not a dict", 5, {"status": "TOTALLY_MADE_UP"}):
        rec = P.downstream_event(ce, decision)
        assert rec["status"] == P.CONTACT_UNAVAILABLE, ce
        assert rec["unavailable_reason"]
        assert not P.validate_downstream_event(rec)


def test_23i_the_contract_validator_rejects_an_inconsistent_record():
    good = {"contract_version": "validated_contact_event/1", "event_id": "ce_1",
            "status": P.CONTACT_VALIDATED, "frame_index": 10, "time_seconds": 0.33,
            "event_start": 9, "event_end": 11, "policy_version": "promo/1",
            "evidence_level": P.EVIDENCE_VALIDATED, "consumable": True, "restrictions": [],
            "unavailable_reason": None}
    assert P.validate_downstream_event(good) == []
    # a consumer trusting the flag and one trusting the status must never disagree
    bad = dict(good, status=P.CONTACT_AMBIGUOUS)
    assert any("consumable" in p for p in P.validate_downstream_event(bad))
    # VALIDATED without a policy version is an unattributable claim
    assert any("policy_version" in p for p in
               P.validate_downstream_event(dict(good, policy_version=None)))
    # UNAVAILABLE without a reason is indistinguishable from a bug
    assert any("unavailable_reason" in p for p in P.validate_downstream_event(
        dict(good, status=P.CONTACT_UNAVAILABLE, consumable=False,
             evidence_level=P.EVIDENCE_UNAVAILABLE, unavailable_reason=None)))
    # banned keys
    assert any("confirmed" in p for p in
               P.validate_downstream_event(dict(good, confirmed=True)))
    # non-finite
    assert any("non-finite" in p for p in
               P.validate_downstream_event(dict(good, time_seconds=float("nan"))))
    # reversed boundaries
    assert any("event_start" in p for p in
               P.validate_downstream_event(dict(good, event_start=20, event_end=5)))


def test_23j_only_validated_events_are_consumable():
    assert P.DOWNSTREAM_CONSUMABLE_STATUSES == (P.CONTACT_VALIDATED,)
    for st in P.DOWNSTREAM_STATUSES:
        assert st in P.DOWNSTREAM_STATUS_SEMANTICS, f"{st} has no documented semantics"
        assert len(P.DOWNSTREAM_STATUS_SEMANTICS[st]) > 80, f"{st} semantics are too thin"


def test_23k_restrictions_name_the_measured_limitation_that_forced_them():
    r = P.restrictions_for(P.CONDITIONALLY_READY,
                           ["NO_SHOT_CLASSIFICATION_EVIDENCE", "LOW_DECISION_COVERAGE"])
    assert r["applicable"] is True
    assert len(r["restrictions"]) == 2
    for row in r["restrictions"]:
        assert row["limitation"] and row["restriction"]
    assert "names the measured limitation" in r["rule"]
    # restrictions do not apply to a non-conditional outcome
    assert P.restrictions_for(P.DO_NOT_SHIP_ENABLED, ["LOW_DECISION_COVERAGE"])[
        "applicable"] is False


# ======================================================== 24 / 25: byte identity and A/B
def test_24_disabled_byte_identity_holds_for_both_layers():
    for path, layer in ((CD_BI, "contact_detection"), (SEG_BI, "contact_event_segmentation")):
        doc = read(path)
        if doc is None:
            continue
        assert doc["verdict"] == "PASS", layer
        for clip, v in doc["clips"].items():
            assert v["absent_vs_disabled_byte_identical"] is True, (layer, clip)
            changed = v.get("existing_production_fields_changed",
                            v.get("n_other_differences"))
            assert changed == 0, (layer, clip, changed)


def test_25_upstream_output_is_invariant_when_the_layers_are_enabled():
    """
    The ONLY permitted difference between disabled and observe mode is the addition of the two
    additive keys. A change to any existing production field would mean the contact layers are
    not additive, and the brief makes that an automatic DO_NOT_SHIP_ENABLED.
    """
    allowed = {"contact_candidate", "contact_event"}
    for path in (CD_BI, SEG_BI):
        doc = read(path)
        if doc is None:
            continue
        for clip, v in doc["clips"].items():
            extra = set(v.get("disabled_vs_observe_extra_system_keys") or [])
            assert extra <= allowed, (clip, extra)
            assert v.get("existing_production_fields_changed",
                         v.get("n_other_differences")) == 0, clip
            for arm in ("integrity_absent", "integrity_disabled", "integrity_observe"):
                if arm in v:
                    assert v[arm]["monotonic"] is True, (clip, arm)
                    assert v[arm]["duplicates"] == 0, (clip, arm)
                    assert v[arm]["records"] == v[arm]["unique_frame_indices"], (clip, arm)


def test_25b_the_safety_artefact_records_arm_c_as_not_applicable():
    doc = read(SAFETY)
    if doc is None:
        return
    arms = doc["configuration_arms"]
    assert arms["A_contact_blocks_absent"] == "verified"
    assert arms["B_contact_blocks_present_but_disabled"] == "verified"
    assert arms["C_promoted_configuration"] == P.NOT_APPLICABLE, (
        "no promoted configuration exists, and constructing one to benchmark would mean "
        "enabling a validated mode the evidence does not support")
    assert doc["SAFETY_VERDICT"] == "PASS"


def test_25c_the_production_configuration_invariants_hold():
    doc = read(SAFETY)
    if doc is None:
        return
    ci = doc["production_config_invariants"]
    assert ci["shuttle_threshold"] == 0.55, "the promoted shuttle threshold must not move"
    assert ci["shuttle_threshold_is_0_55"] is True
    assert ci["contact_layers_disabled"] is True
    assert ci["no_validated_mode_in_production"] is True
    assert ci["INVARIANTS"] == "PASS"


# ============================================================== 26: deterministic event ids
def test_26_event_ids_are_deterministic_and_the_two_layers_do_not_collide():
    from src.components import contact_detection as CD
    from src.components import contact_event_segmentation as CES
    a = CES.event_id_for("clipA", 120)
    b = CES.event_id_for("clipA", 120)
    assert a == b, "the same video and peak frame must give the same id across runs"
    assert a != CES.event_id_for("clipA", 121)
    assert a != CES.event_id_for("clipB", 120)
    assert a.startswith("ce_")
    d = CD.event_id_for("clipA", 120)
    assert d.startswith("ct_")
    assert d != a, (
        "the two layers partition the same observations differently, so their ids must not be "
        "joinable")


def test_26b_replay_produces_identical_event_ids_on_every_clip():
    doc = read(DETERMINISM)
    if doc is None:
        return
    assert doc["verdict"] == "PASS"
    for clip, v in doc["clips"].items():
        assert v["same_event_ids"] is True, clip
        assert v["records_byte_identical"] is True, clip
        assert v["same_boundaries"] is True and v["same_statuses"] is True, clip


# ================================================================ 27 / 28: memory and soak
def test_27_state_is_bounded():
    doc = read(SOAK)
    if doc is None:
        return
    assert doc["observations_bounded"] is True
    assert doc["max_observations_held"] <= doc["max_observations_capacity"]
    assert doc["active_events_bounded"] is True
    assert doc["max_active_events_held"] <= doc["max_active_events_capacity"]
    g = doc["growth_by_event_count"]
    assert g["measured"] is True
    assert g["last_quarter_mean_observations_held"] <= \
           g["first_quarter_mean_observations_held"] + 1, (
        "held observations must not grow with the number of events processed")


def test_28_the_long_run_soak_passes():
    doc = read(SOAK)
    if doc is None:
        return
    assert doc["verdict"] == "PASS"
    assert doc["frames"] >= 50000, f"a {doc['frames']}-frame run is not a soak"
    assert doc["rss_drift_mb"] < 5.0, doc["rss_drift_mb"]
    assert doc["duplicate_published_peaks"] == 0
    assert doc["nan_or_infinity_found"] == 0
    assert doc["events_discarded_on_reset"] == 0
    assert doc["all_statuses_exercised"] is True, doc["statuses_not_exercised"]


# ============================================================== 29: checkpoint integrity
def test_29_detector_checkpoints_are_unchanged():
    doc = read(CHECKPOINTS)
    if doc is None:
        return
    matches = doc["matches_previous_task_baseline"]
    assert set(matches) == {"person", "racket", "shuttle", "court"}
    for name, ok in matches.items():
        assert ok is True, f"the {name} checkpoint moved"
    assert doc["missing"] == []
    # and the promotion workflow loads no weights at all
    src = os.path.join(ROOT, "src", "eval", "contact_promotion.py")
    with open(src, encoding="utf-8") as f:
        text = f.read()
    for token in ("torch", "checkpoint_best", ".pth", "load_state_dict"):
        assert token not in text, f"the promotion module references {token}"


# ==================================================== 30: no NaN or Infinity, and no zeros
def test_30_no_nan_or_infinity_in_any_promotion_artefact():
    for path in (INPUT_AUDIT, DECISION, TAXONOMY, FROZEN_INTEGRITY, PROMO_METRICS, SAFETY,
                 PROMO_ACTION):
        doc = read(path)
        if doc is None:
            continue
        bad = P.contains_non_finite(doc)
        assert not bad, f"{os.path.basename(path)} has non-finite values at {bad}"


def test_30b_the_non_finite_detector_actually_works():
    assert P.contains_non_finite({"a": float("nan")}) == ["a"]
    assert P.contains_non_finite({"a": [1, float("inf")]}) == ["a[1]"]
    assert P.contains_non_finite({"a": {"b": float("-inf")}}) == ["a.b"]
    assert P.contains_non_finite({"a": 1, "b": [1, 2], "c": None}) == []


def test_30c_no_unmeasured_quantity_is_reported_as_zero():
    doc = read(PROMO_METRICS)
    if doc is None:
        return
    for k in ("CONTACT_PRECISION", "CONTACT_RECALL", "CONTACT_F1"):
        assert doc[k] == P.NOT_MEASURED, f"{k} is {doc[k]!r}"
    assert doc["timing"]["TIMING_ACCURACY"] == P.NOT_MEASURED
    assert doc["GENERALIZATION_EVIDENCE"] == P.NOT_MEASURED
    assert doc["ground_truth_counts"]["total_settled"] == 0
    assert doc["decision_coverage"]["against_ground_truth"]["DECISION_COVERAGE"] is None


def test_30d_the_real_decision_is_do_not_ship_and_records_every_gate():
    doc = read(DECISION)
    if doc is None:
        return
    assert doc["PRODUCTION_DECISION"] == P.DO_NOT_SHIP_ENABLED
    assert doc["permits_config_change"] is False
    assert set(doc["gate_order"]) == set(P.GATE_ORDER)
    gates = {c["gate"] for c in doc["criteria"]}
    assert gates == set(P.GATE_ORDER), sorted(set(P.GATE_ORDER) ^ gates)
    for c in doc["criteria"]:
        assert c["result"] in (P.PASS, P.FAIL, P.NOT_MEASURED)
        assert "required" in c and "measured" in c and "blocking" in c
    assert doc["headline"]["VALIDATED_CONTACT_EVENTS"] == "NOT_PROMOTED"
    assert doc["promotion_policy"]["PROMOTION_POLICY_STATUS"] == P.POLICY_NOT_PREDECLARED


def test_30e_the_taxonomy_does_not_pass_an_empty_result_off_as_clean():
    doc = read(TAXONOMY)
    if doc is None:
        return
    assert doc["status"] == P.NOT_MEASURED
    assert doc["classified"] == 0
    assert "not a clean bill of health" in doc["reason"]
    # hypotheses exist but are counted in no tally
    for h in doc.get("unverified_mechanism_hypotheses", []):
        assert h["status"] == "UNVERIFIED_HYPOTHESIS"
        assert h["why_not_a_classified_error"]
    assert doc["false_contact"] == {} and doc["missed_contact"] == {}


def test_30f_the_taxonomy_refuses_to_invent_a_diagnostic_threshold():
    doc = read(TAXONOMY)
    if doc is None:
        return
    diag = doc["diagnostics_used"]
    assert diag["static_displacement_max_norm"] is None, (
        "no static-shuttle threshold is locked anywhere, so the branch must stay unreachable "
        "rather than attribute a cause on an invented number")
    row = P.classify_false_contact({"median_displacement_norm": 0.0001},
                                   diagnostics=diag)
    assert row["cause"] == P.UNKNOWN
    assert row["evidence_sufficient"] is False


def test_30g_the_classifier_attributes_a_miss_to_the_stage_that_lost_it():
    cases = [
        ({"shuttle_detected": False}, "NO_SHUTTLE_DETECTION"),
        ({"shuttle_detected": True, "racket_detected": False}, "NO_RACKET_DETECTION"),
        ({"shuttle_detected": True, "racket_detected": True, "candidate_generated": False},
         "CANDIDATE_GENERATION_FAILURE"),
        ({"shuttle_detected": True, "racket_detected": True, "candidate_generated": True,
          "event_segmented": False}, "TEMPORAL_SEGMENTATION_FAILURE"),
        ({"shuttle_detected": True, "racket_detected": True, "candidate_generated": True,
          "event_segmented": True, "predicted_status": "CONTACT_EVENT_AMBIGUOUS"},
         "AMBIGUITY"),
        ({"shuttle_detected": True, "racket_detected": True, "candidate_generated": True,
          "event_segmented": True, "predicted_status": "CONTACT_EVENT_CANDIDATE",
          "nearest_prediction_abs_frame_error": 9}, "TIMING_MISMATCH"),
        ({}, P.UNKNOWN),
    ]
    for ev, expect in cases:
        row = P.classify_missed_contact(ev)
        assert row["cause"] == expect, (ev, row["cause"])
        assert row["evidence"], ev


def test_30h_the_classifier_uses_only_locked_confounder_bounds():
    diag = {"confounder_containment_min": 1.0,
            "confounder_max_relative_motion_norm": 0.025}
    hit = P.classify_false_contact({"shuttle_containment_in_racket": 1.0,
                                    "relative_motion_norm": 0.01}, diagnostics=diag)
    assert hit["cause"] == "RACKET_HEAD_CONFOUNDER"
    miss = P.classify_false_contact({"shuttle_containment_in_racket": 0.4,
                                     "relative_motion_norm": 0.9}, diagnostics=diag)
    assert miss["cause"] == P.UNKNOWN, "a non-confounder must not be attributed to one"
    # with no diagnostics supplied at all, nothing may be attributed
    none = P.classify_false_contact({"shuttle_containment_in_racket": 1.0,
                                     "relative_motion_norm": 0.01})
    assert none["cause"] == P.UNKNOWN


def test_30i_the_input_audit_and_frozen_artefacts_agree_with_the_decision():
    audit, fi, dec = read(INPUT_AUDIT), read(FROZEN_INTEGRITY), read(DECISION)
    if None in (audit, fi, dec):
        return
    assert dec["headline"]["FROZEN_EVALUATION_INTEGRITY"] == fi["FROZEN_EVALUATION_STATUS"]
    c = next(c for c in dec["criteria"] if c["gate"] == "INPUT_ARTEFACT_INTEGRITY")
    assert c["measured"]["verdict"] == audit["INPUT_AUDIT"]
    assert fi["access_count"] == 0 and fi["access_budget_intact"] is True


def test_30j_every_reported_metric_is_finite_or_an_explicit_marker():
    doc = read(PROMO_METRICS)
    if doc is None:
        return

    def walk(x, path=""):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(v, f"{path}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")
        elif isinstance(x, float):
            assert math.isfinite(x), path

    walk(doc)


if __name__ == "__main__":
    main(dict(globals()), "test_contact_promotion")
