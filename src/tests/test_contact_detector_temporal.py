"""
Phase 27 - the contact-detector temporal audit, and what must stay true about it.

WHAT THE AUDIT FOUND
    The detector does NOT merge consecutive strokes. It emits a short event (mean 3.18
    frames) for one stroke and nothing for the other; the orphaned annotation is then
    captured by the +-15 frame matching window, which is ~5x the event duration. The
    collision is a MATCHING-WINDOW artefact layered on detector recall.

THE ONE THING THESE TESTS EXIST TO PREVENT
    The window threshold quietly becoming a tie-break. It is an ABSOLUTE test on each
    annotation's own recorded distance; it must never become "prefer the nearer of two".
    The proof that it has not is that collisions with BOTH annotations inside the window
    SURVIVE - test_08 asserts exactly that, and it would fail the moment the rule started
    picking winners.

    They also guard the second temptation: keying anything on the stroke label. The audit
    measured that smashes are missed 76% of the time and net_kills 7%. That is a
    diagnostic observation. A detector or matching rule that read it would be
    label-dependent, and test_07 checks no prototype carries a label rule.

ON SKIPPED TESTS
    The project runner reports passed and failed only. It has NO skip state, so a skipped
    count cannot be measured here. Any "0 skipped" elsewhere is by construction, not by
    measurement - stated rather than implied.

READ-ONLY. Nothing re-matches, re-runs the detector, trains, or writes.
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

AUDIT = os.path.join(HERE, "CONTACT_DETECTOR_HYPOTHESIS_RESULTS.json")
DIAG = os.path.join(HERE, "CONTACT_DETECTOR_DIAGNOSTIC_SET.json")
CMP = os.path.join(HERE, "TEMPORAL_EVENT_RESOLUTION_OFFLINE_COMPARISON.json")
GROUPS = os.path.join(HERE, "DUPLICATE_CONTACT_COLLISION_GROUPS.json")
CANDS = os.path.join(HERE, "BFMD_STROKE_CLASSIFICATION_CANDIDATES.jsonl")

PRODUCTION_WINDOW = 15
HYPOTHESIS_COUNT = 8

# Production sources and configuration this phase must not have touched. Hashes live HERE,
# in code, and not in a manifest this phase also writes.
PRODUCTION_SHA256 = {
    "src/components/contact_detection.py":
        "386d0a76d21abe1180a8b9935014b6e421cf9ee5eb283d67f7396850d9fcbc5c",
    "src/components/contact_event_segmentation.py":
        "77c2e465c2b1bf1b698df1927206fa0ed1844747f8034f16487b6ce2b322beed",
    "streamlit_app/services/shot_event_service.py":
        "77ab3298ffa5b375f3c1bf2300dfaf41e9940a3b610e1914a79acfc6700a1137",
    "src/experimental_full_stack.py":
        "7c94357a58274809c22017f2e0a51e86b57cd080b71bd8c7aafb56f7de38de8b",
    "config/unified_pipeline.yaml":
        "26c3bd09a88c1bf1b43b13a2ac6148b93859cf4cbc72f22de6006bce58ce4c9c",
}
# Phase 23/24 artefacts this phase must not have overwritten.
UPSTREAM_SHA256 = {
    "BFMD_STROKE_CLASSIFICATION_CANDIDATES.jsonl":
        "114520a7fb2061d7d839ee1d8ae8435167b69e10ff65cb0e0a4523570022a175",
    "PHASE_23_MANIFEST.json":
        "2da3c4d1a113e415eea2763f157ed437a244a3e9b8dc0cd06e34c84a0df14c99",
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


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def _cands():
    out = []
    with io.open(CANDS, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if not r.get("_header"):
                out.append(r)
    return out


def _protos():
    return _json(CMP)["prototypes"]


# ==================================================================== 1. audit
@check("test_01_the_audited_runtime_configuration_matches_the_live_builder")
def _t01():
    """
    Detector audit reproducibility: the configuration recorded in the audit must be the
    one build_production_config actually produces, not the base YAML.
    """
    import yaml
    from src import experimental_full_stack as EFS
    with io.open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                 encoding="utf-8") as fh:
        base = yaml.safe_load(fh)
    live = EFS.build_production_config(base, domain_sport="badminton",
                                       domain_declared=True, enable_llm=False)
    rec = _json(AUDIT)["effective_runtime_configuration"]

    seg = live["contact_event_segmentation"]
    assert seg["grouping"]["max_gap_frames"] == \
        rec["contact_event_segmentation"]["grouping"]["max_gap_frames"] == 3
    assert seg["grouping"]["max_event_duration_frames"] == 20
    assert seg["state"]["max_active_events"] == 1
    assert seg["grouping"]["separate_on_racket_change"] is True

    det = live["contact_detection"]
    assert det["proximity"]["threshold"] == \
        rec["contact_detection"]["proximity"]["threshold"] == 0.08
    assert det["dedup"]["window_frames"] == 5
    assert det["confounder_guard"]["max_relative_motion_norm"] == 0.35
    assert rec["matching_window_frames"] == DS.CONTACT_WINDOW_FRAMES == PRODUCTION_WINDOW


@check("test_02_every_hypothesis_carries_a_verdict_and_its_evidence")
def _t02():
    doc = _json(AUDIT)
    hyp = doc["hypotheses"]
    assert len(hyp) == HYPOTHESIS_COUNT, len(hyp)
    allowed = {"CONFIRMED", "CONFIRMED_PARTIAL", "REJECTED", "UNRESOLVED", "UNAVAILABLE"}
    for h in hyp:
        assert h["verdict"] in allowed, h["verdict"]
        assert h["confidence"] in ("HIGH", "MEDIUM", "LOW"), h["confidence"]
        assert h["evidence_inspected"], h["hypothesis"]
        assert h["supporting_observations"], h["hypothesis"]
        assert h["contradicting_observations"], h["hypothesis"]
        assert isinstance(h["production_change_required"], bool)
    assert sum(doc["verdict_counts"].values()) == HYPOTHESIS_COUNT


@check("test_03_unavailable_evidence_is_preserved_not_defaulted")
def _t03():
    """H6 and H7 must stay UNRESOLVED/UNAVAILABLE rather than be answered by assumption."""
    hyp = {h["hypothesis"]: h for h in _json(AUDIT)["hypotheses"]}
    assert hyp["H7"]["verdict"] == "UNAVAILABLE", hyp["H7"]["verdict"]
    assert hyp["H7"]["evidence_unavailable"], "H7 claims no missing evidence"
    assert hyp["H6"]["verdict"] == "UNRESOLVED", hyp["H6"]["verdict"]
    assert hyp["H6"]["evidence_unavailable"], "H6 claims no missing evidence"


# ==================================================================== 2. diagnostic set
@check("test_04_the_diagnostic_set_reconciles_with_the_collision_groups")
def _t04():
    doc = _json(DIAG)
    diag = doc["diagnostics"]
    assert doc["rows"] == len(diag), "declared row count disagrees with the rows"
    events = {d["project_event_id"] for d in diag}
    assert doc["distinct_events"] == len(events), "declared event count disagrees"
    groups = {g["production_event_id"]: g for g in _json(GROUPS)["groups"]}
    for d in diag:
        g = groups.get(d["project_event_id"])
        assert g is not None, f"{d['project_event_id']} is not a known collision group"
        assert g["annotation_count"] == d["annotation_count_on_this_event"]
        assert d["collision_classification"] == g["collision_category"]
    # rows per event must equal that event's annotation count
    per = collections.Counter(d["project_event_id"] for d in diag)
    for e, n in per.items():
        assert groups[e]["annotation_count"] == n, f"{e}: {n} rows vs {groups[e]['annotation_count']}"


@check("test_05_diagnostic_labels_are_marked_as_source_annotations")
def _t05():
    doc = _json(DIAG)
    for d in doc["diagnostics"]:
        assert d["labels_are_source_annotations_not_project_taxonomy"] is True
        assert d["owning_annotation"] is None, d["diagnostic_id"]
        assert "bfmd_source_label_UNAPPROVED" in d
    assert doc["no_visual_packets_generated"]
    assert doc["matching_not_recomputed"]


@check("test_06_the_diagnostic_set_covers_the_required_categories")
def _t06():
    doc = _json(DIAG)
    diag = doc["diagnostics"]
    combos = {d["label_combination_UNAPPROVED"] for d in diag}
    assert any("block + smash" == c for c in combos), "no smash+block example"
    cats = {d["collision_classification"] for d in diag}
    assert "DUPLICATE_SAME_LABEL" in cats, "no same-label example"
    assert "DUPLICATE_CONTRADICTORY_LABEL" in cats, "no contradictory example"
    counts = {d["annotation_count_on_this_event"] for d in diag}
    assert 2 in counts and 3 in counts, f"need 2- and 3-annotation groups, got {counts}"
    types = {d["match_type"] for d in diag}
    assert "EXACT_MATCH" in types, "no exact match example"
    comp = {d["feature_completeness"] for d in diag}
    assert len(comp) >= 2, f"feature completeness not varied: {comp}"
    tracks = {d["player_track_evidence"] for d in diag}
    assert tracks == {"AVAILABLE", "UNAVAILABLE"}, tracks


# ==================================================================== 3. the rule
@check("test_07_no_prototype_uses_a_label_dependent_rule")
def _t07():
    doc = _json(CMP)
    assert doc["detector_changed"] is False
    for p in doc["prototypes"]:
        assert "window_frames" in p, p["prototype"]
        # a window rule keys on frame distance only; a label rule would need a label
        assert "label" not in json.dumps(
            {k: v for k, v in p.items() if k not in ("class_distribution", "notes")}
        ).lower().replace("same_label", "").replace("one_label", ""), p["prototype"]


@check("test_08_the_window_rule_is_not_a_tie_break")
def _t08():
    """
    THE decisive check. An absolute threshold leaves collisions standing when BOTH
    annotations are inside the window. A tie-break would resolve them by preferring the
    nearer. At least one prototype must therefore still report surviving collisions.
    """
    protos = [p for p in _protos() if p["prototype"] != "BASELINE_UNCHANGED"]
    assert protos, "no prototypes recorded"
    survivors = [p for p in protos if p["collision_groups_remaining"] > 0]
    assert survivors, (
        "every prototype resolved every collision, which is what a tie-break would do")
    assert _json(CMP)["TIE_BREAKS_APPLIED"] == 0
    assert _json(CMP)["not_a_tie_break"]


@check("test_09_experimental_output_is_deterministic")
def _t09():
    doc = _json(CMP)
    assert doc["deterministic"] is True, "prototype output was not reproducible"
    for p in doc["prototypes"]:
        assert p["determinism_check_pass"] is True, p["prototype"]


@check("test_10_one_event_one_label_is_measured_per_prototype")
def _t10():
    for p in _protos():
        assert isinstance(p["one_event_one_label_pass"], bool)
        if p["one_event_one_label_pass"]:
            assert p["collision_groups_remaining"] == 0, p["prototype"]
        else:
            assert p["collision_groups_remaining"] > 0, p["prototype"]


@check("test_11_same_label_and_contradictory_collisions_are_counted_separately")
def _t11():
    for p in _protos():
        left = p["collision_groups_remaining"]
        assert (p["contradictory_groups_remaining"]
                + p["same_label_groups_remaining"]) <= left, p["prototype"]
        assert p["same_label_groups_remaining"] >= 0
        assert p["contradictory_groups_remaining"] >= 0


@check("test_12_duplicate_feature_vectors_and_leakage_are_zero_in_every_prototype")
def _t12():
    for p in _protos():
        assert p["duplicate_feature_vectors"] == 0, p["prototype"]
        assert p["cross_split_leakage"] == 0, p["prototype"]
        assert p["cross_video_leakage"] == 0, p["prototype"]
        assert p["provenance_incomplete"] == 0, p["prototype"]
        assert p["duplicate_vector_check_pass"] is True
        assert p["cross_split_leakage_check_pass"] is True


@check("test_13_no_prototype_changed_the_detector_or_created_events")
def _t13():
    for p in _protos():
        assert p["detector_changed"] is False, p["prototype"]
        assert p["additional_events_created"] == 0, p["prototype"]
        assert p["events_split"] == 0, p["prototype"]
        assert p["events_merged"] == 0, p["prototype"]
        assert p["missed_contacts_introduced"] == 0, p["prototype"]
        assert p["false_splits_introduced"] == 0, p["prototype"]


@check("test_14_the_baseline_prototype_reproduces_the_unchanged_state")
def _t14():
    base = next(p for p in _protos() if p["prototype"] == "BASELINE_UNCHANGED")
    assert base["window_frames"] == PRODUCTION_WINDOW
    assert base["contested_events_resolved"] == 0
    assert base["additional_eligible_rows_vs_strategy_A"] == 0
    assert base["eligible_rows"] == 759, base["eligible_rows"]
    assert base["INVARIANT_SATISFIED_BY"] == "EXCLUSION"


# ==================================================================== 4. preserved
@check("test_15_production_detector_code_and_configuration_are_unchanged")
def _t15():
    for name, expected in PRODUCTION_SHA256.items():
        path = os.path.join(HERE, name)
        assert os.path.exists(path), f"{name} is missing"
        actual = _sha256(path)
        assert actual == expected, (
            f"{name} changed: expected {expected[:16]}… got {actual[:16]}…")


@check("test_16_no_upstream_production_artefact_was_overwritten")
def _t16():
    for name, expected in UPSTREAM_SHA256.items():
        path = os.path.join(HERE, name)
        assert os.path.exists(path), f"{name} is missing"
        assert _sha256(path) == expected, f"{name} was overwritten"


@check("test_17_the_matching_window_was_not_changed_in_production")
def _t17():
    assert DS.CONTACT_WINDOW_FRAMES == PRODUCTION_WINDOW, DS.CONTACT_WINDOW_FRAMES
    assert _json(CMP)["PRODUCTION_MATCHING_CHANGED"] is False
    assert _json(CMP)["baseline_window_frames"] == PRODUCTION_WINDOW


@check("test_18_fit_calls_and_training_eligibility_are_zero")
def _t18():
    assert MT.fit_calls() == 0, MT.fit_calls()
    assert MT.test_read_count() == 0, MT.test_read_count()
    assert DS.candidates()["training_eligible"] == 0
    assert MT.training_gate().get("training_permitted") is False


@check("test_19_a_promising_prototype_did_not_promote_anything")
def _t19():
    """The prototypes gain rows. That must not have moved any live state."""
    gains = [p for p in _protos()
             if p["additional_eligible_rows_vs_strategy_A"] > 0]
    assert gains, "expected at least one prototype to gain rows"
    assert _json(CMP)["EXPERIMENTAL_ONLY"] is True
    live = _json(os.path.join(HERE, "TRAINING_APPROVAL_GATES.json"))
    assert live["all_gates_satisfied"] is False
    assert live["TRAINING_ELIGIBLE"] == 0
    assert live["STROKE_CLASSIFIER_TRAINING_APPROVED"] is False


@check("test_20_the_root_cause_record_states_the_corrected_premise")
def _t20():
    rc = _json(AUDIT)["root_cause"]
    assert rc["premise_corrected"], "no premise correction recorded"
    assert rc["conclusion"], "no conclusion recorded"
    w = rc["which_stroke_is_missed"]
    assert "NOT" in w["mechanism_status"].upper(), (
        "a mechanism is being claimed for the miss; the evidence does not support one")
    assert "not" in w["note"].lower() and "rule" in w["note"].lower(), (
        "the per-label observation is not marked as unusable for a rule")


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
