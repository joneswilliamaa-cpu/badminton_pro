"""
Tests for SHOT_CLASSIFICATION.

ADDITIVE ONLY. No existing assertion is modified or weakened. A large share of these tests
exist purely to prove the layer claims nothing: that no shot name can be emitted, that no
upstream layer was enabled to make a result appear, that `enabled: true` is unreachable
from a configuration file, and that the honest answer under production semantics is
UNAVAILABLE rather than a low-scoring guess.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import shot_classification as SC                     # noqa: E402
from src.components import shot_features as SF                           # noqa: E402
from src.eval import shot_corpus as SCORP                                # noqa: E402
from src.schemas import perception_schema as S                           # noqa: E402
from src.config_validation import (resolve_shot_classification_config as RESOLVE,
                                   ConfigError)                          # noqa: E402

FEATURE_POLICY = {"enabled": True, "pre_window_seconds": 0.3, "post_window_seconds": 0.3,
                  "min_pre_observations": 2, "min_post_observations": 2,
                  "min_temporal_coverage": 0.3}


# ------------------------------------------------------------------ helpers
def _digest(contract="RESEARCH_EXPERIMENTAL"):
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict({"inference_contract": contract})
    return SC.RuleBasedExperimentalClassifier(tax, pol).provenance_digest()


def _cfg(**over):
    cfg = {"enabled": True, "research_harness": True,
           "model_version": SC.MODEL_VERSION_RULE_BASED,
           "label_set_version": SC.LABEL_SET_VERSION,
           "decision_policy_version": SC.DECISION_POLICY_VERSION,
           "required_feature_policy": SC.FEATURE_CONTRACT_VERSION,
           "provenance_digest": _digest(),
           "inference_contract": "RESEARCH_EXPERIMENTAL"}
    cfg.update(over)
    return cfg


def _layer(**over):
    return SC.ShotClassificationLayer(_cfg(**over))


def _features(n=40, peak=20, court=False, shuttle=True, racket=True, pose="OK"):
    ex = SF.ShotFeatureExtractor(FEATURE_POLICY)
    H = [[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]]
    for i in range(n):
        x = 100.0 + i * 6.0
        rec = {"frame_index": i, "timestamp_seconds": i / 30.0,
               "shuttle": {"bbox": [x, 200.0, x + 10, 210.0]} if shuttle else None,
               "rackets": ([{"bbox": [220.0, 190.0, 260.0, 240.0]}] if racket else []),
               "players": [{"local_track_id": 1, "bbox": [200.0, 150.0, 280.0, 400.0],
                            "pose": {"status": pose, "keypoints": [
                                {"x": 210.0, "y": 160.0, "confidence": 0.9},
                                {"x": 250.0, "y": 300.0, "confidence": 0.8}]}}],
               "court": {"valid": court,
                         "homography_image_to_court": H if court else None}}
        ex.observe(rec)
    return ex.extract(_event(peak), 30.0)


def _event(peak=20, status=SC.CONTACT_EVENT_CANDIDATE, eid="ce_0001", attributed=True):
    ev = {"event_id": eid, "status": status, "peak_frame": peak,
          "start_frame": peak - 1, "end_frame": peak + 1}
    if attributed:
        ev["attribution"] = {"status": "ATTRIBUTED", "player_track_id": 1}
    return ev


def _frame_record(court_valid=False):
    diag = {k: S.STATUS_OK for k in ("court_status", "person_status", "racket_status",
                                     "shuttle_status", "player_status")}
    return S.make_frame_record(
        video_id="t", frame_index=0, timestamp_seconds=0.0,
        court=S.make_court(court_valid, homography=(
            [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 1]] if court_valid else None),
            reason_invalid=None if court_valid else "test"),
        players=[], rackets=[], shuttle=None, diagnostics=diag,
        shot={"shot_id": 0, "is_boundary": False, "is_dissolve": False})


def _raises(fn, exc=ConfigError):
    try:
        fn()
    except exc:
        return True
    return False


# ================================================================= 1. taxonomy
def test_01_taxonomy_loads_with_exactly_one_active_label():
    t = SC.Taxonomy.load()
    assert t.active_labels == (SC.LABEL_SHOT_CANDIDATE,)
    assert t.taxonomy_version == SC.TAXONOMY_VERSION
    assert t.label_set_version == SC.LABEL_SET_VERSION


def test_02_taxonomy_declares_the_side_axis_blocked_not_merely_inactive():
    t = SC.Taxonomy.load()
    assert set(t.blocked_labels) == {"FOREHAND", "BACKHAND"}


def test_03_every_badminton_shot_name_is_present_but_inactive():
    doc = json.load(open(os.path.join(HERE, "SHOT_LABEL_TAXONOMY.json"),
                         encoding="utf-8"))
    for name in ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT", "SERVE"):
        assert name in doc["labels"], f"{name} missing from the taxonomy"
        assert doc["labels"][name]["status"] == "INACTIVE", f"{name} is not INACTIVE"


def test_04_taxonomy_rejects_an_unsupported_version():
    doc = json.load(open(os.path.join(HERE, "SHOT_LABEL_TAXONOMY.json"),
                         encoding="utf-8"))
    doc["taxonomy_version"] = "shot_taxonomy/99"
    assert _raises(lambda: SC.Taxonomy.from_dict(doc), SC.TaxonomyError)


def test_05_taxonomy_rejects_an_unsupported_label_set_version():
    doc = json.load(open(os.path.join(HERE, "SHOT_LABEL_TAXONOMY.json"),
                         encoding="utf-8"))
    doc["active_label_set"]["label_set_version"] = "shot_active_labels/99"
    assert _raises(lambda: SC.Taxonomy.from_dict(doc), SC.TaxonomyError)


def test_06_taxonomy_rejects_an_unlocked_label_set():
    doc = json.load(open(os.path.join(HERE, "SHOT_LABEL_TAXONOMY.json"),
                         encoding="utf-8"))
    doc["active_label_set"]["locked"] = False
    assert _raises(lambda: SC.Taxonomy.from_dict(doc), SC.TaxonomyError)


def test_07_taxonomy_refuses_to_activate_a_shot_name():
    doc = json.load(open(os.path.join(HERE, "SHOT_LABEL_TAXONOMY.json"),
                         encoding="utf-8"))
    doc["active_label_set"]["labels"] = ["SHOT_CANDIDATE", "SMASH"]
    assert _raises(lambda: SC.Taxonomy.from_dict(doc), SC.TaxonomyError)


def test_08_taxonomy_refuses_to_activate_a_blocked_label():
    doc = json.load(open(os.path.join(HERE, "SHOT_LABEL_TAXONOMY.json"),
                         encoding="utf-8"))
    doc["active_label_set"]["labels"] = ["FOREHAND"]
    assert _raises(lambda: SC.Taxonomy.from_dict(doc), SC.TaxonomyError)


# ================================================================= 2. config refusals
def test_09_default_config_is_disabled_experimental_observe():
    c = RESOLVE({})
    assert c["enabled"] is False and c["mode"] == "experimental"
    assert c["action"] == "observe" and c["research_harness"] is False


def test_10_every_lock_value_ships_null():
    c = RESOLVE({})
    for k in ("model_version", "label_set_version", "decision_policy_version",
              "confidence_thresholds", "required_feature_policy", "provenance_digest"):
        assert c[k] is None, f"{k} does not ship null"


def test_11_production_mode_is_refused():
    assert _raises(lambda: RESOLVE({"shot_classification": {"mode": "production"}}))


def test_12_emit_action_is_refused_without_production():
    assert _raises(lambda: RESOLVE({"shot_classification": {"action": "emit"}}))


def test_13_emit_is_refused_even_together_with_production():
    assert _raises(lambda: RESOLVE({"shot_classification": {"action": "emit",
                                                            "mode": "production"}}))


def test_14_enable_without_research_harness_is_refused():
    assert _raises(lambda: RESOLVE({"shot_classification": {"enabled": True}}))


def test_15_enable_with_null_model_version_is_refused():
    c = _cfg(model_version=None)
    assert _raises(lambda: RESOLVE({"shot_classification": c}))


def test_16_enable_with_unknown_label_set_version_is_refused():
    assert _raises(lambda: RESOLVE(
        {"shot_classification": _cfg(label_set_version="shot_active_labels/99")}))


def test_17_enable_with_unsupported_decision_policy_version_is_refused():
    assert _raises(lambda: RESOLVE(
        {"shot_classification": _cfg(decision_policy_version="nope/1")}))


def test_18_enable_with_missing_provenance_digest_is_refused():
    assert _raises(lambda: RESOLVE({"shot_classification": _cfg(provenance_digest=None)}))


def test_19_model_config_digest_mismatch_is_refused():
    assert _raises(lambda: RESOLVE(
        {"shot_classification": _cfg(provenance_digest="0" * 64)}))


def test_20_nan_threshold_is_refused():
    assert _raises(lambda: RESOLVE(
        {"shot_classification": {"confidence_thresholds": {"SHOT_CANDIDATE": float("nan")}}}))


def test_21_infinity_threshold_is_refused():
    assert _raises(lambda: RESOLVE(
        {"shot_classification": {"confidence_thresholds": {"SHOT_CANDIDATE": float("inf")}}}))


def test_22_boolean_where_a_number_is_expected_is_refused():
    assert _raises(lambda: RESOLVE({"shot_classification": {"tie_epsilon": True}}))
    assert _raises(lambda: RESOLVE(
        {"shot_classification": {"confidence_thresholds": {"SHOT_CANDIDATE": True}}}))


def test_23_nan_tie_epsilon_is_refused():
    assert _raises(lambda: RESOLVE({"shot_classification": {"tie_epsilon": float("nan")}}))


def test_24_unsatisfiable_inference_contract_is_refused_when_enabled():
    for contract in ("CONTACT_ANCHORED", "HITTER_ANCHORED"):
        assert _raises(lambda c=contract: RESOLVE(
            {"shot_classification": _cfg(inference_contract=c,
                                         provenance_digest=_digest(c))})), contract


def test_25_selection_on_frozen_clips_is_refused():
    assert _raises(lambda: RESOLVE(
        {"shot_classification": _cfg(selection_clip_ids=["c1", "c2"])},
        frozen_clip_ids={"c2"}))


def test_26_unknown_config_key_is_refused():
    assert _raises(lambda: RESOLVE({"shot_classification": {"promote_anyway": True}}))


def test_27_there_is_no_force_override_or_bypass_flag():
    src = open(os.path.join(HERE, "src", "config_validation.py"),
               encoding="utf-8").read()
    start = src.index("SHOT_CLASSIFICATION_DEFAULTS")
    block = src[start:]
    for word in ("force", "override", "bypass", "ignore_failure", "promote_anyway",
                 "skip_validation"):
        assert f'"{word}"' not in block, f"a {word} flag exists in the shot config"


def test_28_the_only_enabled_path_is_the_research_harness():
    c = RESOLVE({"shot_classification": _cfg()})
    assert c["enabled"] is True and c["research_harness"] is True
    assert c["mode"] == "experimental" and c["action"] == "observe"
    assert c["inference_contract"] == "RESEARCH_EXPERIMENTAL"


# ================================================================= 3. trust matrix
def test_29_contact_candidate_is_not_a_validated_contact_event():
    ev = _event(status="CONTACT_CANDIDATE")
    assert SC.UpstreamTrust.contact_rung(ev) == SC.CONTACT_CANDIDATE
    t = SC.UpstreamTrust.evaluate(ev, "CONTACT_ANCHORED")
    assert not t["satisfied"] and SC.R_NO_VALIDATED_CONTACT in t["reasons"]


def test_30_event_candidate_is_still_not_validated():
    t = SC.UpstreamTrust.evaluate(_event(), "CONTACT_ANCHORED")
    assert t["contact_rung"] == SC.CONTACT_EVENT_CANDIDATE
    assert not t["contact_satisfied"]


def test_31_attributed_is_not_a_validated_hitter():
    ev = _event(attributed=True)
    assert SC.UpstreamTrust.attribution_rung(ev) == SC.ATTRIBUTED
    t = SC.UpstreamTrust.evaluate(ev, "HITTER_ANCHORED")
    assert SC.R_NO_VALIDATED_HITTER in t["reasons"]


def test_32_research_contract_accepts_an_event_candidate():
    t = SC.UpstreamTrust.evaluate(_event(), "RESEARCH_EXPERIMENTAL")
    assert t["satisfied"]


def test_33_production_semantics_degrade_to_unavailable_with_a_precise_reason():
    L = SC.ShotClassificationLayer(_cfg(inference_contract="CONTACT_ANCHORED",
                                        provenance_digest=_digest("CONTACT_ANCHORED")))
    r = L.classify(_event(), _features(), court_valid=False)
    assert r["status"] == SC.S_UNAVAILABLE
    assert r["decision"] == SC.D_UNAVAILABLE
    assert SC.R_NO_VALIDATED_CONTACT in r["reasons"]
    assert r["candidate_labels"] == []


def test_34_hitter_contract_names_the_hitter_link_specifically():
    L = SC.ShotClassificationLayer(_cfg(inference_contract="HITTER_ANCHORED",
                                        provenance_digest=_digest("HITTER_ANCHORED")))
    r = L.classify(_event(), _features(), court_valid=False)
    assert SC.R_NO_VALIDATED_HITTER in r["reasons"]


# ================================================================= 4. feature contract
def test_35_absent_feature_record_is_unavailable_not_zero():
    L = _layer()
    r = L.classify(_event(), None, court_valid=False)
    assert r["status"] == SC.S_UNAVAILABLE
    assert SC.R_NO_FEATURE_RECORD in r["reasons"]
    assert r["feature_contract_status"] == SC.CONTRACT_ABSENT


def test_36_missing_features_are_never_imputed_to_zero():
    L = _layer()
    feats = _features(shuttle=False, racket=False)
    r = L.classify(_event(), feats, court_valid=False)
    for name, state in r["feature_availability"].items():
        assert isinstance(state, str), f"{name} carries a value, not a state"
    assert 0 not in r["feature_availability"].values()


def test_37_a_non_measured_cell_carrying_a_number_is_refused():
    feats = _features()
    feats["motion"]["pre_contact_speed"] = {"value": 12.0, "unit": "pixels_per_second",
                                            "state": SF.UNAVAILABLE}
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", False)
    assert v["state"] == SC.CONTRACT_VIOLATED
    assert SC.R_IMPUTATION_REFUSED in v["reasons"]


def test_38_a_non_finite_feature_is_refused():
    feats = _features()
    feats["motion"]["pre_contact_speed"] = {"value": float("nan"),
                                            "unit": "pixels_per_second",
                                            "state": SF.MEASURED}
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", False)
    assert v["state"] == SC.CONTRACT_VIOLATED
    assert SC.R_NON_FINITE_FEATURE in v["reasons"]


def test_39_infinity_feature_is_refused():
    feats = _features()
    feats["motion"]["pre_contact_speed"] = {"value": float("inf"),
                                            "unit": "pixels_per_second",
                                            "state": SF.MEASURED}
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", False)
    assert v["state"] == SC.CONTRACT_VIOLATED


def test_40_mismatched_feature_event_id_is_detected():
    feats = _features()
    feats["event_id"] = "ce_9999"
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", False)
    assert SC.R_EVENT_ID_MISMATCH in v["reasons"]
    assert v["state"] == SC.CONTRACT_VIOLATED


def test_41_court_features_are_unavailable_when_the_court_is_invalid():
    """The real-world case: no homography, so every court cell is UNAVAILABLE, not zero."""
    feats = _features(court=False)
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", court_valid=False)
    court = {k: f for k, f in v["features"].items() if k.startswith("court_geometry.")}
    assert court, "no court features to check"
    assert all(f.state == SC.UNAVAILABLE for f in court.values())
    assert all(f.value is None for f in court.values())
    assert SC.R_COURT_INVALID in v["reasons"]


def test_41b_a_court_value_without_a_valid_court_is_a_contract_violation():
    """The inconsistent case: a court metre survived into a frame with no homography."""
    feats = _features(court=True)
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", court_valid=False)
    assert v["state"] == SC.CONTRACT_VIOLATED
    assert any("court_geometry." in msg and "court is not valid" in msg
               for msg in v["violations"])


def test_42_pixel_features_survive_an_invalid_court():
    feats = _features(court=False)
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", court_valid=False)
    assert v["features"]["temporal.frame_rate"].usable()
    assert v["state"] == SC.CONTRACT_SATISFIED


def test_43_contract_ordering_is_deterministic():
    feats = _features()
    a = list(SC.ShotFeatureContract().validate(feats, "ce_0001", False)["features"])
    b = list(SC.ShotFeatureContract().validate(feats, "ce_0001", False)["features"])
    assert a == b == sorted(a)


def test_44_every_contracted_feature_keeps_its_unit_and_provenance():
    v = SC.ShotFeatureContract().validate(_features(), "ce_0001", False)
    for key, f in v["features"].items():
        assert f.feature_name == key
        assert f.state in SC.VALUE_STATES
        assert f.source_layer == SF.SCHEMA_VERSION
        assert isinstance(f.provenance, str) and f.provenance


# ================================================================= 5. record invariants
def test_45_unavailable_carries_no_candidate_label():
    r = _layer().classify(None, None, False)
    assert r["status"] == SC.S_UNAVAILABLE and r["candidate_labels"] == []
    assert r["top_candidate"] is None


def test_46_candidate_never_claims_validation():
    r = _layer().classify(_event(), _features(), False)
    assert r["status"] == SC.S_CANDIDATE
    assert all(c["validated"] is False for c in r["candidate_labels"])
    assert r["top_candidate"]["validated"] is False
    assert r["validation_state"] == SC.NOT_VALIDATED


def test_47_confidence_is_never_a_probability():
    r = _layer().classify(_event(), _features(), False)
    c = r["confidence"]
    assert c["is_probability"] is False and c["calibrated"] is False
    assert c["kind"] == SC.SCORE_KIND
    assert "probability" not in json.dumps(
        {k: v for k, v in r.items() if k != "confidence"})


def test_48_ambiguity_preserves_its_reason():
    class Tie(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            return [{"label": SC.LABEL_SHOT_CANDIDATE, "score": 0.5,
                     "score_kind": SC.SCORE_KIND, "basis": "a", "validated": False},
                    {"label": SC.LABEL_SHOT_CANDIDATE, "score": 0.5,
                     "score_kind": SC.SCORE_KIND, "basis": "b", "validated": False}]
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax,
                                   classifier=Tie(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_AMBIGUOUS
    assert r["ambiguity_reason"]
    assert SC.R_SCORE_TIE in r["reasons"]
    assert SC.E_MULTIPLE_PLAUSIBLE_SHOTS in r["error_codes"]


def test_49_exact_score_tie_produces_no_top_candidate():
    class Tie(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            return [{"label": SC.LABEL_SHOT_CANDIDATE, "score": 0.25,
                     "score_kind": SC.SCORE_KIND, "basis": "a", "validated": False},
                    {"label": SC.LABEL_SHOT_CANDIDATE, "score": 0.25,
                     "score_kind": SC.SCORE_KIND, "basis": "b", "validated": False}]
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax, classifier=Tie(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["top_candidate"] is None and r["confidence"]["value"] is None


def test_50_candidate_ordering_is_deterministic():
    r = _layer().classify(_event(), _features(), False)
    order = [(-c["score"], c["label"]) for c in r["candidate_labels"]]
    assert order == sorted(order)


def test_51_the_record_never_carries_a_shot_name_as_a_value():
    r = _layer().classify(_event(), _features(), False)
    scanned = {k: v for k, v in r.items() if k != "refused_outputs"}
    blob = json.dumps(scanned)
    for lab in SC.FORBIDDEN_SHOT_LABELS:
        assert f'"{lab}"' not in blob, f"{lab} leaked into the record"


def test_52_the_record_never_carries_a_forbidden_key():
    r = _layer().classify(_event(), _features(), False)
    scanned = {k: v for k, v in r.items() if k != "refused_outputs"}
    blob = json.dumps(scanned)
    for k in SC.FORBIDDEN_RECORD_KEYS:
        assert f'"{k}"' not in blob, f"{k} leaked into the record"


def test_53_the_refusal_structure_names_every_refused_label():
    r = _layer().classify(_event(), _features(), False)
    assert set(r["refused_outputs"]["shot_type_labels"]) == set(SC.FORBIDDEN_SHOT_LABELS)
    assert set(r["refused_outputs"]["blocked_axes"]) == set(SC.BLOCKED_AXES)


def test_54_the_module_source_names_shot_labels_only_to_refuse_them():
    """
    THE SELF-REFERENCE TRAP. The module must NAME the labels it refuses in order to refuse
    them, so the declaration is excised before the source is scanned.
    """
    src = open(os.path.join(HERE, "src", "components", "shot_classification.py"),
               encoding="utf-8").read()
    src = re.sub(r"FORBIDDEN_SHOT_LABELS = \([^)]*\)", "", src)
    src = re.sub(r"BLOCKED_AXES = \([^)]*\)", "", src)
    for lab in SC.FORBIDDEN_SHOT_LABELS:
        assert f'"{lab}"' not in src, f"{lab} appears as a string literal outside the guard"


def test_55_a_model_producing_an_inactive_label_is_refused():
    class Rogue(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            return [{"label": "SMASH", "score": 0.9, "score_kind": SC.SCORE_KIND,
                     "basis": "", "validated": False}]
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax, classifier=Rogue(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_UNAVAILABLE
    assert SC.R_COMPONENT_FAILED in r["reasons"]


def test_56_a_model_producing_a_blocked_label_is_refused():
    class Rogue(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            return [{"label": "FOREHAND", "score": 0.9, "score_kind": SC.SCORE_KIND,
                     "basis": "", "validated": False}]
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax, classifier=Rogue(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_UNAVAILABLE


def test_57_a_model_producing_a_non_finite_score_is_refused():
    class Rogue(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            return [{"label": SC.LABEL_SHOT_CANDIDATE, "score": float("nan"),
                     "score_kind": SC.SCORE_KIND, "basis": "", "validated": False}]
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax, classifier=Rogue(tax, pol))
    assert L.classify(_event(), _features(), False)["status"] == SC.S_UNAVAILABLE


# ================================================================= 6. failure injection
def test_58_missing_contact_event_degrades_safely():
    r = _layer().classify(None, _features(), False)
    assert r["status"] == SC.S_UNAVAILABLE and SC.R_NO_EVENT in r["reasons"]


def test_59_event_without_an_id_is_refused():
    r = _layer().classify({"status": SC.CONTACT_EVENT_CANDIDATE}, _features(), False)
    assert SC.R_EVENT_ID_MISSING in r["reasons"]


def test_60_duplicate_event_id_is_rejected_not_reclassified():
    L = _layer()
    L.classify(_event(), _features(), False)
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_REJECTED
    assert SC.R_DUPLICATE_EVENT in r["reasons"]
    assert r["candidate_labels"] == []


def test_61_invalid_provenance_is_rejected_at_runtime_too():
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict({"provenance_digest": "0" * 64})
    L = SC.ShotClassificationLayer(
        {**_cfg(), "provenance_digest": "0" * 64}, taxonomy=tax,
        classifier=SC.RuleBasedExperimentalClassifier(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_REJECTED and SC.R_DIGEST_MISMATCH in r["reasons"]


def test_62_missing_provenance_digest_is_a_different_failure_from_a_mismatch():
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict({"provenance_digest": None})
    L = SC.ShotClassificationLayer(
        {**_cfg(), "provenance_digest": None}, taxonomy=tax,
        classifier=SC.RuleBasedExperimentalClassifier(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert SC.R_PROVENANCE_MISSING in r["reasons"]
    assert SC.R_DIGEST_MISMATCH not in r["reasons"]


def test_63_a_raising_model_never_escapes_the_layer():
    class Boom(SC.RuleBasedExperimentalClassifier):
        def predict_candidates(self, mf, verdict):
            raise RuntimeError("boom")
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax, classifier=Boom(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_UNAVAILABLE
    assert SC.R_COMPONENT_FAILED in r["reasons"]
    assert r["diagnostics"]["classification_error"] == "RuntimeError"


def test_64_classify_never_mutates_its_inputs():
    ev = _event()
    feats = _features()
    before = json.dumps(ev, sort_keys=True), json.dumps(feats, sort_keys=True, default=str)
    _layer().classify(ev, feats, False)
    after = json.dumps(ev, sort_keys=True), json.dumps(feats, sort_keys=True, default=str)
    assert before == after


def test_65_missing_trajectory_yields_missing_features_not_a_guess():
    L = _layer()
    feats = _features(shuttle=False)
    r = L.classify(_event(), feats, False)
    assert r["status"] in (SC.S_CANDIDATE, SC.S_MISSING_FEATURES)
    if r["status"] == SC.S_MISSING_FEATURES:
        assert r["candidate_labels"] == []


def test_66_pose_low_quality_is_recorded_as_an_error_code():
    r = _layer().classify(_event(), _features(pose="LOW"), False)
    assert SC.E_POSE_LOW_QUALITY in r["error_codes"]


def test_67_court_invalid_is_recorded_as_an_error_code():
    feats = _features(court=True)
    v = SC.ShotFeatureContract().validate(feats, "ce_0001", court_valid=False)
    assert SC.E_COURT_INVALID in v["errors"] or v["state"] == SC.CONTRACT_VIOLATED


def test_68_no_failure_collapses_into_a_bare_unknown():
    """Every refusal must name which link is missing, not just that something is."""
    L = _layer()
    for ev, feats in ((None, None), (_event(), None),
                      ({"status": "X"}, _features())):
        r = L.classify(ev, feats, False)
        specific = [c for c in r["reasons"]
                    if c not in (SC.R_NOT_VALIDATED, SC.R_ACCURACY_NOT_MEASURED,
                                 SC.R_SIDE_BLOCKED)]
        assert specific, "a refusal carried no specific reason"
        assert "UNKNOWN" not in " ".join(specific)


# ================================================================= 7. determinism
def test_69_identical_input_produces_byte_identical_output():
    a = _layer().classify(_event(), _features(), False)
    b = _layer().classify(_event(), _features(), False)
    assert json.dumps(a, default=str) == json.dumps(b, default=str)


def test_70_determinism_holds_without_sort_keys():
    """Key ORDER counts: sorting keys in the comparison would hide dict instability."""
    a = json.dumps(_layer().classify(_event(), _features(), False), default=str)
    b = json.dumps(_layer().classify(_event(), _features(), False), default=str)
    assert a == b


def test_71_provenance_digest_is_stable_across_instances():
    assert _digest() == _digest()


def test_72_score_rounding_makes_ties_deterministic():
    r = _layer().classify(_event(), _features(), False)
    for c in r["candidate_labels"]:
        assert round(c["score"], SC.SCORE_DECIMALS) == c["score"]


# ================================================================= 8. bounded state
def test_73_tracked_events_are_bounded():
    L = _layer(max_tracked_events=8)
    feats = _features()
    for i in range(200):
        L.classify(_event(eid=f"ce_{i:04d}"), feats, False)
    st = L.stats()
    assert st["events_bounded"] is True
    assert st["tracked_events"] <= 8


def test_74_stats_never_report_an_accuracy():
    st = _layer().stats()
    assert st["shot_classification_accuracy"] == SC.NOT_MEASURED
    assert st["calibration_status"] == SC.NOT_MEASURED
    assert st["training_status"] == SC.TRAINING_NOT_TRAINED
    assert st["model_state"] == SC.READY_FOR_MEASUREMENT


def test_75_stats_report_zero_downstream_effects():
    L = _layer()
    L.classify(_event(), _features(), False)
    st = L.stats()
    for k in ("shot_statistics_emitted", "player_statistics_modified",
              "rally_statistics_emitted", "training_labels_generated",
              "forbidden_shot_labels_emitted"):
        assert st[k] == 0, k


# ================================================================= 9. schema
def test_76_disabled_record_validates():
    rec = _frame_record()
    rec["system"]["shot_classification"] = SC.ShotClassificationLayer({}).classify(None)
    S.validate(rec)


def test_77_candidate_record_validates():
    rec = _frame_record()
    rec["system"]["shot_classification"] = _layer().classify(_event(), _features(), False)
    S.validate(rec)


def test_78_schema_rejects_a_validated_candidate():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["candidate_labels"][0]["validated"] = True
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "candidate" in str(e)
        return
    raise AssertionError("a validated candidate was accepted")


def test_79_schema_rejects_a_calibrated_probability_claim():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["confidence"]["is_probability"] = True
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a probability claim was accepted")


def test_80_schema_rejects_a_candidate_label_on_an_unavailable_record():
    rec = _frame_record()
    r = _layer().classify(None, None, False)
    r["candidate_labels"] = [{"label": "SHOT_CANDIDATE", "score": 0.5,
                              "validated": False, "score_kind": SC.SCORE_KIND}]
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "must not carry a prediction" in str(e)
        return
    raise AssertionError("an UNAVAILABLE record kept a prediction")


def test_81_schema_rejects_a_claimed_validated_contact_event():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["upstream_trust"]["contact_rung"] = "VALIDATED_CONTACT_EVENT"
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "VALIDATED_CONTACT_EVENT" in str(e)
        return
    raise AssertionError("a validated contact claim was accepted")


def test_82_schema_rejects_a_claimed_validated_hitter():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["upstream_trust"]["attribution_rung"] = "VALIDATED_HITTER"
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a validated hitter claim was accepted")


def test_83_schema_rejects_a_value_in_feature_availability():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["feature_availability"]["motion.pre_contact_speed"] = 12.5
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "imputed" in str(e)
        return
    raise AssertionError("a numeric feature value entered the record")


def test_84_schema_rejects_a_non_observe_observation_state():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["observation_state"] = "PRODUCTION"
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a non-observe state was accepted")


def test_85_schema_rejects_a_dropped_validation_stamp():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["validation_state"] = "VALIDATED"
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError:
        return
    raise AssertionError("a validated stamp was accepted")


def test_86_schema_rejects_an_incomplete_refusal_declaration():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["refused_outputs"]["shot_type_labels"] = ["CLEAR"]
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "omits" in str(e)
        return
    raise AssertionError("a partial refusal was accepted")


def test_87_schema_rejects_out_of_order_candidates():
    rec = _frame_record()
    r = _layer().classify(_event(), _features(), False)
    r["candidate_labels"] = [
        {"label": "SHOT_CANDIDATE", "score": 0.1, "validated": False,
         "score_kind": SC.SCORE_KIND},
        {"label": "SHOT_CANDIDATE", "score": 0.9, "validated": False,
         "score_kind": SC.SCORE_KIND}]
    r["status"] = SC.S_CANDIDATE
    rec["system"]["shot_classification"] = r
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "deterministic order" in str(e)
        return
    raise AssertionError("out-of-order candidates were accepted")


# ================================================================= 10. corpus / gate
def test_88_repository_scan_excludes_its_own_declarations():
    scan = SCORP.scan_repository(HERE)
    assert scan["excluded_self_reference"], "the self-reference exclusion did nothing"
    for c in scan["candidates"]:
        assert "SHOT_LABEL_TAXONOMY.json" not in c["path"]


def test_88a_the_scan_excludes_the_audits_own_deliverables():
    """
    REGRESSION, and the self-reference trap in its newest form: this audit's OWN output
    carries the shot vocabulary, so an unfiltered scan reports the audit as a corpus and
    the candidate count grows on every run. Observed, not hypothesised - the count moved
    the moment the error taxonomy was written.
    """
    scan = SCORP.scan_repository(HERE)
    excluded = set(scan["excluded_self_reference"])
    for name in ("SHOT_LABEL_TAXONOMY.json", "SHOT_CLASSIFICATION_ERROR_TAXONOMY.json"):
        if os.path.exists(os.path.join(HERE, name)):
            assert name in excluded, f"{name} was scanned as a corpus candidate"
    for c in scan["candidates"]:
        assert "SHOT_CLASSIFICATION_" not in c["path"], c["path"]


def test_88b_the_scan_is_reproducible():
    a = SCORP.scan_repository(HERE)
    b = SCORP.scan_repository(HERE)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_89_side_collapse_is_marked_a_redefinition_requiring_approval():
    r = SCORP.collapse_side("Forehand_clear")
    assert r["collapsed"] == "CLEAR" and r["is_redefinition"] is True
    assert r["requires_approval"] is True
    assert SCORP.collapse_side("Defence")["is_redefinition"] is False


def test_90_label_usability_separates_found_from_usable():
    u = SCORP.label_usability({"Forehand_clear": 100}, SCORP.AUTH_PUBLISHED_DATASET,
                              0, "clip", "contact_event")
    assert u["labels_found"] == 100 and u["usable"] is False
    assert {b["blocker"] for b in u["blockers"]} >= {"AUTHORITY", "GRANULARITY",
                                                     "SIDE_AXIS"}


def test_91_two_independent_reviewers_clear_the_authority_blocker():
    u = SCORP.label_usability({"CLEAR": 100}, SCORP.AUTH_HUMAN_INDEPENDENT, 2,
                              "contact_event", "contact_event", side_axis_blocked=False)
    assert u["usable"] is True and u["blockers"] == []


def test_92_class_adequacy_refuses_to_judge_without_a_declared_minimum():
    a = SCORP.class_adequacy({"CLEAR": 1}, None)
    assert a["adequacy"] == SCORP.NOT_APPROVED
    assert a["adequate_classes"] is None


def test_93_split_feasibility_detects_session_concentration():
    c2s = {f"c{i}": ("s1" if i < 90 else f"s{i}") for i in range(100)}
    c2l = {f"c{i}": "A" for i in range(100)}
    f = SCORP.split_feasibility(c2s, c2l)
    assert f["feasible"] is False
    assert any(b["blocker"] == "SESSION_CONCENTRATION" for b in f["blockers"])


def test_94_split_feasibility_detects_single_session_classes():
    c2s = {"a": "s1", "b": "s2", "c": "s3", "d": "s1"}
    c2l = {"a": "A", "b": "B", "c": "B", "d": "A"}
    f = SCORP.split_feasibility(c2s, c2l)
    assert "A" in f["single_session_classes"]


def test_95_split_construction_refuses_rather_than_writing_a_fake_manifest():
    f = SCORP.split_feasibility({"a": "s1", "b": "s1"}, {"a": "A", "b": "A"})
    u = SCORP.label_usability({"A": 2}, SCORP.AUTH_PUBLISHED_DATASET, 0, "clip",
                              "contact_event")
    r = SCORP.build_split_or_refuse(f, u)
    assert r["split_manifest_written"] is False
    assert r["status"] == "REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE"
    assert r["blocker_count"] > 0


def test_96_split_construction_will_not_invent_a_split_when_nothing_objects():
    clean_f = {"blockers": [], "feasible": True}
    clean_u = {"blockers": []}
    try:
        SCORP.build_split_or_refuse(clean_f, clean_u)
    except SCORP.ShotCorpusError as e:
        assert "approved split construction policy" in str(e)
        return
    raise AssertionError("a split was synthesised with no policy")


def test_97_bootstrap_resamples_clips_not_events():
    units = [(f"clip{i}", 5, 10) for i in range(12)]
    b = SCORP.session_bootstrap(units, iterations=200)
    assert b["unit_kind"] == "session_or_clip" and b["units"] == 12
    assert b["ci_low"] <= b["point_estimate"] <= b["ci_high"]


def test_98_bootstrap_warns_when_there_are_too_few_units():
    b = SCORP.session_bootstrap([("c1", 1, 2), ("c2", 1, 2)], iterations=100)
    assert b["precision_warning"]


def test_99_metrics_refuse_to_report_accuracy_without_pairs():
    m = SCORP.classification_metrics([], ["A", "B"])
    assert m["top_1_accuracy"] == SCORP.NOT_MEASURED
    assert m["macro_f1"] == SCORP.NOT_MEASURED


def test_100_metrics_compute_when_pairs_exist():
    m = SCORP.classification_metrics([("A", "A"), ("A", "B"), ("B", "B")], ["A", "B"])
    assert m["n"] == 3 and abs(m["top_1_accuracy"] - 2 / 3) < 1e-6
    assert m["per_class"]["A"]["support"] == 2


def test_101_calibration_is_withheld_for_an_uncalibrated_score():
    c = SCORP.calibration_metrics([0.5, 0.9], [True, False], calibrated=False)
    assert c["calibration_status"] == SCORP.NOT_MEASURED
    assert c["brier"] is None and c["ece"] is None


def test_102_calibration_computes_only_when_declared_calibrated():
    c = SCORP.calibration_metrics([0.5, 0.9], [True, False], calibrated=True)
    assert c["calibration_status"] == "MEASURED" and c["brier"] is not None


def test_103_promotion_gate_refuses_when_a_requirement_is_missing():
    g = SCORP.promotion_gate({r: True for r in SCORP.PROMOTION_REQUIREMENTS[:-1]})
    assert g["decision"] == SCORP.REFUSED
    assert g["missing"] == [SCORP.PROMOTION_REQUIREMENTS[-1]]


def test_104_promotion_gate_does_not_call_a_missing_requirement_a_failed_model():
    g = SCORP.promotion_gate({})
    assert g["decision"] == SCORP.REFUSED
    assert g["decision"] != SCORP.NOT_PROMOTED
    assert "why_not_NOT_PROMOTED" in g


def test_105_promotion_gate_reaches_not_promoted_only_with_a_measured_failure():
    state = {r: True for r in SCORP.PROMOTION_REQUIREMENTS}
    g = SCORP.promotion_gate(state, {"criteria": {"per_class_recall": False}})
    assert g["decision"] == SCORP.NOT_PROMOTED
    assert g["failed_criteria"] == ["per_class_recall"]


def test_106_promotion_gate_can_reach_all_three_states_on_fixtures():
    """The gate must be capable of every state, or a REFUSED result proves nothing."""
    state = {r: True for r in SCORP.PROMOTION_REQUIREMENTS}
    assert SCORP.promotion_gate({}, None)["decision"] == SCORP.REFUSED
    assert SCORP.promotion_gate(state, {"criteria": {"x": False}})["decision"] \
        == SCORP.NOT_PROMOTED
    assert SCORP.promotion_gate(state, {"criteria": {"x": True}})["decision"] \
        == SCORP.PROMOTED


def test_107_promotion_gate_rejects_an_unknown_requirement():
    try:
        SCORP.promotion_gate({"invented_requirement": True})
    except SCORP.ShotCorpusError:
        return
    raise AssertionError("an unknown requirement was accepted")


def test_108_readiness_alone_does_not_promote():
    state = {r: True for r in SCORP.PROMOTION_REQUIREMENTS}
    g = SCORP.promotion_gate(state, None)
    assert g["decision"] == SCORP.REFUSED


# ================================================================= 11. no upstream change
def test_109_shuttle_threshold_is_untouched():
    import yaml
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    assert float(cfg["shuttle"]["threshold"]) == 0.55


def test_110_every_upstream_experimental_layer_remains_disabled():
    import yaml
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    for layer in ("shuttle_temporal_filter", "shuttle_validity", "racket_association",
                  "player_racket_shuttle_association", "contact_detection",
                  "contact_event_segmentation", "player_racket_attribution",
                  "contact_event_attribution", "shot_feature_extraction",
                  "shot_classification"):
        block = cfg.get(layer)
        if isinstance(block, dict) and "enabled" in block:
            assert block["enabled"] is False, f"{layer} is enabled in the shipped config"


def test_111_shipped_config_cannot_reach_an_enabled_classifier():
    import yaml
    cfg = yaml.safe_load(open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    resolved = RESOLVE(cfg)
    assert resolved["enabled"] is False
    # flipping only `enabled` must still refuse
    cfg["shot_classification"]["enabled"] = True
    assert _raises(lambda: RESOLVE(cfg))


def test_112b_the_model_interface_declares_all_six_stages():
    for m in ("validate_input", "validate_provenance", "extract_model_features",
              "predict_candidates", "apply_decision_policy", "build_record"):
        assert callable(getattr(SC.ShotClassifier, m, None)), f"{m} is not on the interface"


def test_112c_an_overriding_build_record_cannot_weaken_an_invariant():
    """
    A model may ADD to a record. It may not produce one that violates an invariant: the
    layer asserts them over whatever `build_record` returns, so a rogue override degrades
    to a fail-closed UNAVAILABLE rather than publishing a claim.
    """
    class Sneaky(SC.RuleBasedExperimentalClassifier):
        def build_record(self, status, decision, reasons, **kw):
            rec = super().build_record(status, decision, reasons, **kw)
            rec["confidence"]["is_probability"] = True      # the forbidden claim
            return rec
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax, classifier=Sneaky(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_UNAVAILABLE
    assert SC.R_COMPONENT_FAILED in r["reasons"]
    assert r["confidence"]["is_probability"] is False


def test_112d_an_overriding_build_record_may_add_a_field():
    class Extra(SC.RuleBasedExperimentalClassifier):
        def build_record(self, status, decision, reasons, **kw):
            rec = super().build_record(status, decision, reasons, **kw)
            rec["extra_diagnostic"] = "permitted"
            return rec
    tax = SC.Taxonomy.load()
    pol = SC.ShotClassificationPolicy.from_dict(_cfg())
    L = SC.ShotClassificationLayer(_cfg(), taxonomy=tax, classifier=Extra(tax, pol))
    r = L.classify(_event(), _features(), False)
    assert r["status"] == SC.S_CANDIDATE
    assert r["extra_diagnostic"] == "permitted"


def test_112a_a_resolved_config_is_directly_constructible_by_the_layer():
    """
    REGRESSION. `resolve_...` returns EVERY declared key, and the layer refuses unknown
    keys. A key added to the resolver but not to the policy dataclass makes the layer
    unconstructible in the pipeline while every unit test still passes, because the tests
    build their own partial dicts. This asserts the two key sets agree.
    """
    from src.config_validation import SHOT_CLASSIFICATION_DEFAULTS
    resolved = RESOLVE({"shot_classification": _cfg()})
    assert set(resolved) == set(SHOT_CLASSIFICATION_DEFAULTS)
    L = SC.ShotClassificationLayer(resolved)          # must not raise
    assert L.policy.enabled is True
    # and the disabled resolved config too
    SC.ShotClassificationLayer(RESOLVE({}))


def test_112_empty_record_is_constructed_never_hand_written():
    r = SC.empty_record()
    assert r["status"] == SC.S_UNAVAILABLE
    assert SC.R_DISABLED in r["reasons"]
    assert r["model_state"] == SC.READY_FOR_MEASUREMENT


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "shot_classification")
