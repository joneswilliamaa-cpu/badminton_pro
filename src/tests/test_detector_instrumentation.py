"""
Phase 29 - the detector instrumentation view, ENG-002's root cause, and the corrected
split.

WHAT PHASE 29 FOUND
    ENG-002 has a measured cause. At a missed contact the shuttle IS detected and a racket
    IS detected, but the shuttle never comes within the proximity criterion of any
    detected racket: median minimum gap 0.4969 racket diagonals against 0.0 for matched,
    and 0 of 300 missed contacts have ANY detector observation within +-15 frames.

    H2 (threshold too strict) is therefore refuted: there is no population of
    weak-but-nearly-passing candidates, because there are no candidates at all.

THE THING THESE TESTS EXIST TO PREVENT
    A blocked phase quietly reporting progress it did not make. Three routes to a bigger
    number were available and all three were refused - the +-9 window, retaining ungraded
    events, and lowering the proximity threshold. test_09, test_10 and test_11 assert each
    refusal still holds, so that adopting one later is a deliberate act rather than a
    drift.

    And the instrumentation must stay a VIEW: test_01 asserts no production file changed
    and nothing was re-run, because an "instrumentation mode" that alters production
    output would invalidate every measurement taken through it.

READ-ONLY.
"""
import collections
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402

SCHEMA = os.path.join(HERE, "CONTACT_DETECTOR_INSTRUMENTATION_SCHEMA.json")
ROOTC = os.path.join(HERE, "CONTACT_RECALL_ROOT_CAUSE_RESULTS.json")
STRAT = os.path.join(HERE, "CONTACT_RECALL_STRATEGY_COMPARISON.json")
WINJ = os.path.join(HERE, "MATCHING_WINDOW_ENGINEERING_DECISION.json")
MAPS = os.path.join(HERE, "APPROVED_STROKE_LABEL_MAPPINGS.json")
SPLIT = os.path.join(HERE, "TRAINING_DATASET_SPLIT.json")
GATES = os.path.join(HERE, "TRAINING_READINESS_GATES.json")
DATASET = os.path.join(HERE, "TRAINING_DATASET.jsonl")
EVAL = os.path.join(HERE, "STROKE_CLASSIFIER_EVALUATION.json")

# Production detector sources this phase must not have touched.
PRODUCTION_SHA256 = {
    "src/components/contact_detection.py":
        "386d0a76d21abe1180a8b9935014b6e421cf9ee5eb283d67f7396850d9fcbc5c",
    "src/components/contact_event_segmentation.py":
        "77c2e465c2b1bf1b698df1927206fa0ed1844747f8034f16487b6ce2b322beed",
    "config/unified_pipeline.yaml":
        "26c3bd09a88c1bf1b43b13a2ac6148b93859cf4cbc72f22de6006bce58ce4c9c",
}

_PASSED = []
_FAILED = []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def _json(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


# ==================================================================== 1. the view
@check("test_01_instrumentation_did_not_change_production_or_rerun_anything")
def _t01():
    doc = _json(SCHEMA)
    assert doc["production_behaviour_changed"] is False
    assert doc["records_re_run"] == 0
    assert doc["mode"] == "READ_ONLY_VIEW_OVER_EXISTING_RECORDS"
    for name, expected in PRODUCTION_SHA256.items():
        path = os.path.join(HERE, name)
        assert os.path.exists(path), name
        actual = _sha(path)
        assert actual == expected, (
            f"{name} changed: expected {expected[:16]}… got {actual[:16]}…")


@check("test_02_unavailable_fields_are_declared_not_fabricated")
def _t02():
    fields = _json(SCHEMA)["fields"]
    allowed = {"AVAILABLE", "AVAILABLE_BY_ABSENCE", "PARTIAL", "UNAVAILABLE",
               "NOT_APPLICABLE", "LAYER_DISABLED", "NOT_PERMITTED"}
    for k, v in fields.items():
        assert v["state"] in allowed, (k, v["state"])
        assert v.get("path") or v.get("note"), k
    assert fields["player_evidence"]["state"] == "LAYER_DISABLED"
    assert fields["pose_evidence"]["state"] == "NOT_PERMITTED"


@check("test_03_the_view_declares_its_own_required_properties")
def _t03():
    p = _json(SCHEMA)["properties"]
    for k in ("read_only", "deterministic", "isolated_per_session",
              "reproducible_across_two_runs", "free_of_source_label_input"):
        assert p[k] is True, k


@check("test_04_earlier_phases_are_corrected_explicitly")
def _t04():
    """Phases 27/28 said this evidence was not exposed. It was. Say so."""
    assert _json(SCHEMA)["correction_to_earlier_phases"]
    rc = _json(ROOTC)
    assert "wrong" in json.dumps(rc).lower() or "correction" in json.dumps(rc).lower()


# ==================================================================== 2. ENG-002
@check("test_05_h2_is_refuted_on_measured_evidence")
def _t05():
    h2 = _json(ROOTC)["H2_detector_threshold"]
    assert h2["verdict"] == "REJECTED", h2["verdict"]
    assert h2["missed_contacts_with_a_sub_threshold_candidate"] == 0
    assert h2["observations_within_15_frames_of_a_missed_contact"] == 0
    assert h2["current_threshold"] == 0.08


@check("test_06_h8_is_reported_with_its_correction_not_as_a_plain_confirmation")
def _t06():
    h8 = _json(ROOTC)["H8_shuttle_evidence"]
    assert h8["verdict"] == "SUPPORTED_WITH_A_CORRECTION", h8["verdict"]
    assert h8["correction"], "no correction recorded"
    assert h8["what_is_not_determined"], "a mechanism is being claimed"
    assert h8["min_gap_median_no_event"] > h8["min_gap_median_matched"]


@check("test_07_the_root_cause_separates_identification_from_remediation")
def _t07():
    rc = _json(ROOTC)
    assert rc["eng_002_status"] == "ROOT_CAUSE_IDENTIFIED"
    assert rc["eng_002_remediation"] == "UNRESOLVED"
    assert rc["why_remediation_is_still_unresolved"]


@check("test_08_no_recall_strategy_was_adopted")
def _t08():
    doc = _json(STRAT)
    assert doc["no_strategy_adopted"] is True
    assert doc["production_detector_changed"] is False
    for s in doc["strategies"]:
        assert s["uses_source_labels"] is False, s["strategy"]
        assert s["verdict"] != "ADOPTED", s["strategy"]


# ==================================================================== 3. refusals
@check("test_09_the_experimental_matching_window_was_not_adopted")
def _t09():
    w = _json(WINJ)
    assert w["status"] == "EXPERIMENTAL_ONLY"
    assert w["PRODUCTION_MATCHING_CHANGED"] is False
    assert w["TIE_BREAKS_APPLIED"] == 0
    assert w["production_window_frames"] == DS.CONTACT_WINDOW_FRAMES == 15
    assert w["recommendation_is_not_an_approval"] is True
    assert w["conditions_for_selection"][
        "governance_or_engineering_approval_recorded"] is False


@check("test_10_ungraded_events_were_not_promoted")
def _t10():
    s7 = next(s for s in _json(STRAT)["strategies"]
              if s["strategy"].startswith("S7"))
    assert s7["verdict"] == "REJECTED", s7["verdict"]
    assert s7["recovered_annotations"] == 3310


@check("test_11_the_proximity_threshold_was_not_lowered")
def _t11():
    s1 = next(s for s in _json(STRAT)["strategies"]
              if s["strategy"].startswith("S1"))
    assert s1["verdict"] == "REJECTED", s1["verdict"]
    assert "UNMEASURABLE" in str(s1["false_positives"]).upper(), s1["false_positives"]
    import yaml
    from src import experimental_full_stack as EFS
    with io.open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                 encoding="utf-8") as fh:
        base = yaml.safe_load(fh)
    live = EFS.build_production_config(base, domain_sport="badminton",
                                       domain_declared=True, enable_llm=False)
    assert live["contact_detection"]["proximity"]["threshold"] == 0.08


@check("test_12_reject_if_multiple_is_not_described_as_solving_collisions")
def _t12():
    d = _json(WINJ)["annotations_per_event_vs_events_per_annotation"]
    assert "does NOT solve" in d["consequence"] or "not solve" in d["consequence"]
    s6 = _json(WINJ)["strategies"].get("S6_REJECT_IF_MULTIPLE_IN_WINDOW")
    assert s6 and s6["remaining_collisions"] > 0, (
        "reject-if-multiple shows no surviving collisions; the claim that it addresses "
        "the wrong direction of the relation would then need re-examining")


# ==================================================================== 4. mappings
@check("test_13_no_label_mapping_is_approved_and_no_reviewer_was_invented")
def _t13():
    m = _json(MAPS)
    assert m["approved_mappings"] == 0
    for x in m["mappings"]:
        assert x["mapping_approved"] is False, x["bfmd_source_label"]
        assert x["reviewer_identity"] is None, x["bfmd_source_label"]
        assert x["reviewer_in_authorized_registry"] is False
        assert x["eligible_for_training"] is False
    blob = json.dumps(m).lower()
    for w in ("claude", "chatgpt", "qwen", "assistant", "anthropic", "openai"):
        assert w not in blob, f"{w!r} appears in the mapping record"


@check("test_14_defence_and_serve_rules_hold")
def _t14():
    m = _json(MAPS)
    for x in m["mappings"]:
        if x["bfmd_source_label"] in ("block", "push", "press", "net_kill"):
            assert x["proposed_project_label"] is None, x["bfmd_source_label"]
        if x["bfmd_source_label"] in ("serve", "flick_serve"):
            assert x["proposed_project_label"] is None, x["bfmd_source_label"]
    assert DS.DEFENCE_STATE == "NOT_ESTABLISHED"


# ==================================================================== 5. split
@check("test_15_the_defective_split_was_corrected")
def _t15():
    sp = _json(SPLIT)
    c = sp["counts"]
    assert c["TRAIN"] > c["TEST"], c
    assert sp["train_greater_than_test"] is True
    assert sp["replaces_defective_split"]["TRAIN"] == 276
    assert sp["replaces_defective_split"]["TEST"] == 300
    assert sum(c.values()) == 759, sum(c.values())


@check("test_16_the_split_is_deterministic_match_level_and_isolated")
def _t16():
    sp = _json(SPLIT)
    assert sp["split_unit"] == "match"
    assert sp["deterministic"] is True
    assert sp["no_match_in_two_splits"] is True
    parts = set(sp["assignment"].values())
    assert parts == {"TRAIN", "VALIDATION", "TEST"}, parts
    assert sp["APPROVED"] is False, "a computed split must not mark itself approved"


# ==================================================================== 6. blocked
@check("test_17_there_are_zero_training_rows_and_the_reason_is_recorded")
def _t17():
    with io.open(DATASET, encoding="utf-8") as fh:
        lines = [json.loads(x) for x in fh]
    head = lines[0]
    assert head["_header"] is True
    assert head["row_count"] == 0
    assert len(lines) == 1, "TRAINING_DATASET.jsonl carries rows without approved labels"
    assert head["why_empty"]


@check("test_18_no_model_was_trained_and_no_metric_was_invented")
def _t18():
    ev = _json(EVAL)
    assert ev["training_occurred"] is False
    assert ev["fit_calls"] == 0
    assert ev["evaluation_performed"] is False
    for k in ("accuracy", "macro_f1", "weighted_f1", "confusion_matrix",
              "per_class_metrics", "class_support", "held_out_evaluation"):
        assert ev[k] is None, f"{k} carries a value but no model exists"
    assert MT.fit_calls() == 0
    assert MT.test_read_count() == 0
    assert MT.training_gate().get("training_permitted") is False


@check("test_19_the_gates_block_training_and_record_what_advanced")
def _t19():
    g = _json(GATES)
    assert g["all_gates_satisfied"] is False
    assert g["blocked"] >= 1
    assert g["TRAINING_ELIGIBLE"] == 0
    assert g["FIT_CALLS"] == 0
    assert g["STROKE_CLASSIFIER_TRAINING_APPROVED"] is False
    assert g["LEAKAGE_CHECKS_PASSED"] is False
    assert g["approved_label_mappings"] == 0
    assert g["eng_002"]["root_cause"] == "IDENTIFIED"
    assert g["eng_002"]["remediation"] == "UNRESOLVED"
    passed = [x for x in g["gates"] if x["status"] == "PASS"]
    assert passed, "no gate passes, yet the phase claims progress"
    assert DS.candidates()["training_eligible"] == 0


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
