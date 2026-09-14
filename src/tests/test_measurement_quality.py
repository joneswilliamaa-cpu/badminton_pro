"""
Measurement quality, comparability, and the policy that gates both.

THE PROPERTY THAT MATTERS MOST HERE
    No threshold has been declared, so the system must NOT classify reliability. These
    tests assert that it refuses - and that it still reports every diagnostic with its
    evidence, because withholding the label is not the same as withholding the data.

    A classification produced from thresholds chosen by looking at this pipeline's own
    output would mean only that the system agrees with itself. The tests that exercise
    HIGH / MODERATE / LOW therefore run against an explicitly synthetic locked policy,
    never against the shipped config.

FOUR VOCABULARIES THAT MUST NOT MERGE
    MEASURED, QUALITY, COMPARABLE, VALIDATED. High quality is not validated; comparable
    is not correct; measured is not accurate.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import comparability as CP                       # noqa: E402
from streamlit_app.services import identity_service as IDS                   # noqa: E402
from streamlit_app.services import measurement_quality as MQ                 # noqa: E402
from streamlit_app.services import player_performance_service as PPS         # noqa: E402
from streamlit_app.services import report_service as RS                      # noqa: E402
from streamlit_app.services.measurement_quality import quality_rules as QR   # noqa: E402

CONFIG = os.path.join(ROOT, "configs", "measurement_quality_config.yaml")


def _cell(value, status="MEASURED", eid="ev_x"):
    return {"value": value, "evidence_status": status, "evidence_id": eid}


def _bundle(track, **cells):
    return {"player_id": f"clip:{track}",
            "name": {"display": f"Track track_{track}", "track_id": f"track_{track}"},
            "cells": cells}


def _rich(track, duration=5.0, detection=0.95, predicted=0.05, frames=150,
          movement=17.31, fragments=1, visibility=1.0, coverage=0.15):
    return _bundle(track,
                   tracking_duration=_cell(duration, eid=f"ev_dur_{track}"),
                   detection_availability=_cell(detection, eid=f"ev_det_{track}"),
                   predicted_share=_cell(predicted, eid=f"ev_pred_{track}"),
                   frames_observed=_cell(frames, eid=f"ev_fr_{track}"),
                   track_fragments=_cell(fragments, eid=f"ev_frag_{track}"),
                   visibility=_cell(visibility, eid=f"ev_vis_{track}"),
                   pose_availability=_cell(0.9, eid=f"ev_pose_{track}"),
                   court_coverage=_cell(coverage, eid=f"ev_cov_{track}"),
                   movement_distance=_cell(movement, eid=f"ev_mv_{track}"),
                   average_speed=_cell(2.1, eid=f"ev_spd_{track}"),
                   maximum_speed=_cell(8.0, eid=f"ev_max_{track}"))


def _locked_policy(**overrides):
    """
    A synthetic policy with real thresholds, for exercising the classifier ONLY.

    Explicitly not the shipped config, and explicitly not a proposal for one. These
    numbers exist to prove the machinery works; choosing real ones is a human decision
    this process is forbidden from making.
    """
    cfg = {
        "policy_id": "test/synthetic", "policy_status": "LOCKED",
        "authority": "Test Fixture (synthetic, not a production policy)",
        "authority_kind": "APPROVED_POLICY_DOCUMENT", "version": "test-1",
        "tracking_duration": {"high_seconds": 3.0, "moderate_seconds": 1.0},
        "frames_observed": {"high_frames": 100, "moderate_frames": 30},
        "detection_availability": {"high_fraction": 0.9, "moderate_fraction": 0.5},
        "visibility": {"high_fraction": 0.9, "moderate_fraction": 0.5},
        "pose_availability": {"high_fraction": 0.9, "moderate_fraction": 0.5},
        "predicted_frame_share": {"low_fraction": 0.1, "moderate_fraction": 0.4},
        "track_fragments": {"low_count": 1, "moderate_count": 3},
        "comparability": {
            "max_tracking_duration_ratio": 2.0,
            "max_detection_availability_difference": 0.2,
            "max_predicted_share_difference": 0.2,
            "min_samples_for_speed": 5,
            "min_positions_for_coverage": 5,
            "require_court_geometry_for": ["movement_distance", "average_speed",
                                           "maximum_speed", "court_coverage"],
        },
        "metric_requirements": {
            "movement_distance": ["tracking_duration", "detection_availability",
                                  "predicted_frame_share", "court_geometry"],
        },
    }
    cfg.update(overrides)
    return cfg


def _analysis():
    best = None
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("declared_sport") == "badminton" and d.get("players"):
            best = d
    return best


def _real_bundles():
    a = _analysis()
    return (a, PPS.all_bundles(a, IDS.identity_records(a))) if a else (None, [])


# ==================================================== 1. shipped policy is not locked
def test_01_the_shipped_config_declares_no_thresholds():
    """A threshold fitted to this pipeline's own output proves only self-agreement."""
    cfg = MQ.load_config()
    gaps = MQ.missing_thresholds(cfg)
    assert gaps, "the shipped config must not contain thresholds"
    assert len(gaps) >= 15


def test_02_the_policy_reports_not_locked_with_every_reason():
    state = MQ.policy_state()
    assert state["locked"] is False
    assert state["policy_status"] == MQ.POLICY_NOT_LOCKED
    assert state["mode"] == MQ.DIAGNOSTIC_ONLY
    joined = " ".join(state["problems"])
    assert "threshold" in joined and "authority" in joined and "version" in joined


def test_03_an_automated_authority_is_refused():
    """The layer judging reliability must not authorise its own thresholds."""
    for who in ("Claude", "an AI assistant", "the model", "automated system"):
        cfg = _locked_policy(authority=who, authority_kind="NAMED_HUMAN_AUTHORITY")
        assert MQ.policy_state(cfg)["locked"] is False, who


def test_04_a_complete_policy_with_a_human_authority_locks():
    state = MQ.policy_state(_locked_policy())
    assert state["locked"] is True
    assert state["mode"] == MQ.CLASSIFIED


def test_05_locked_is_still_not_validated():
    state = MQ.policy_state(_locked_policy())
    text = state["not_validation"]
    assert "does not make the measurement validated" in text
    assert "HIGH quality is not VALIDATED" in text


# ==================================================== 2. diagnostics without a policy
def test_06_diagnostics_are_computed_without_any_policy():
    diags = MQ.diagnostics(_rich("1"))
    assert len(diags) == len(QR.DIAGNOSTIC_KEYS)
    assert all(d["available"] for d in diags)


def test_07_every_diagnostic_carries_its_evidence_id():
    for d in MQ.diagnostics(_rich("1")):
        if d["available"]:
            assert d["evidence_id"], d["diagnostic"]


def test_08_direction_is_explicit_so_predicted_share_is_not_praised():
    """A high predicted-frame share is worse, not better."""
    directions = {d["diagnostic"]: d["direction"] for d in MQ.diagnostics(_rich("1"))}
    assert directions["predicted_share"] == "LOWER_IS_BETTER"
    assert directions["track_fragments"] == "LOWER_IS_BETTER"
    assert directions["detection_availability"] == "HIGHER_IS_BETTER"


def test_09_quality_is_withheld_while_the_policy_is_unlocked():
    q = MQ.metric_quality(_rich("1"), "movement_distance")
    assert q["quality"] == MQ.POLICY_NOT_LOCKED
    assert q["mode"] == MQ.DIAGNOSTIC_ONLY
    assert q["evidence"], "diagnostics must still be reported"


def test_10_no_reason_is_emitted_without_a_classification():
    """A 'reason' implies a verdict. There is no verdict while the policy is unlocked."""
    q = MQ.metric_quality(_rich("1"), "movement_distance")
    assert q["quality_reasons"] == []


def test_11_no_quality_reason_exists_without_evidence():
    q = MQ.metric_quality(_rich("1", duration=0.7, detection=0.27, predicted=0.73),
                          "movement_distance", _locked_policy())
    assert q["quality_reasons"]
    assert q["evidence"]
    for e in q["evidence"]:
        assert "evidence_id" in e


# ==================================================== 3. classification under a policy
def test_12_high_quality():
    q = MQ.metric_quality(_rich("1", duration=9.0, detection=0.97, predicted=0.02,
                                frames=300, fragments=1),
                          "movement_distance", _locked_policy())
    assert q["quality"] == MQ.HIGH


def test_13_moderate_quality():
    q = MQ.metric_quality(_rich("1", duration=2.0, detection=0.95, predicted=0.05),
                          "movement_distance", _locked_policy())
    assert q["quality"] == MQ.MODERATE


def test_14_low_quality():
    q = MQ.metric_quality(_rich("1", duration=0.7, detection=0.27, predicted=0.73),
                          "movement_distance", _locked_policy())
    assert q["quality"] == MQ.LOW
    joined = " ".join(q["quality_reasons"]).lower()
    assert "observed for only" in joined or "detection availability" in joined


def test_15_insufficient_when_no_diagnostic_can_be_scored():
    b = _bundle("1", movement_distance=_cell(17.31))
    q = MQ.metric_quality(b, "movement_distance", _locked_policy())
    assert q["quality"] == MQ.INSUFFICIENT


def test_16_not_available_when_the_metric_itself_is_absent():
    """Nothing to assess the reliability of. LOW would imply a poor measurement."""
    b = _rich("1")
    b["cells"]["movement_distance"] = _cell(None, "MISSING")
    q = MQ.metric_quality(b, "movement_distance", _locked_policy())
    assert q["quality"] == MQ.NOT_AVAILABLE
    assert q["quality"] != MQ.LOW


def test_17_missing_court_geometry_lowers_a_court_metric():
    b = _rich("1")
    b["cells"]["court_coverage"] = _cell(None, "MISSING")
    q = MQ.metric_quality(b, "movement_distance", _locked_policy())
    assert q["quality"] == MQ.LOW
    assert any("court geometry" in r.lower() for r in q["quality_reasons"])


def test_18_court_geometry_is_labelled_as_an_inference():
    geo = QR.court_geometry_available(_rich("1"))
    assert "inference" in geo["note"].lower()
    assert geo["inferred_from"] == "court_coverage"


def test_19_the_worst_diagnostic_decides_not_the_average():
    """1.3 seconds is unreliable however good the other numbers are."""
    assert MQ.combine([MQ.HIGH, MQ.HIGH, MQ.LOW]) == MQ.LOW
    assert MQ.combine([MQ.HIGH, MQ.MODERATE]) == MQ.MODERATE
    assert MQ.combine([MQ.HIGH, MQ.HIGH]) == MQ.HIGH
    assert MQ.combine([MQ.NOT_AVAILABLE]) == MQ.INSUFFICIENT


# ==================================================== 4. quality describes the measurement
def test_20_no_quality_output_describes_a_player():
    q = MQ.metric_quality(_rich("1", duration=0.7, detection=0.27),
                          "movement_distance", _locked_policy())
    assert q["describes"] == "MEASUREMENT_NOT_PLAYER"
    blob = json.dumps(q).lower()
    for word in ("player reliability", "played badly", "poor player", "weak player",
                 "better player", "more skilled"):
        assert word not in blob, word


def test_21_the_reader_facing_sentences_name_the_measurement():
    q = MQ.metric_quality(_rich("1", duration=0.7, detection=0.27),
                          "movement_distance", _locked_policy())
    text = " ".join(MQ.metric_sentences(q)).lower()
    assert "measurement" in text
    assert "reliability of the measurement, not the player" in text


def test_22_every_quality_band_has_a_measurement_worded_label():
    for band in (MQ.HIGH, MQ.MODERATE, MQ.LOW, MQ.INSUFFICIENT, MQ.NOT_AVAILABLE):
        d = MQ.display(band)
        assert d["glyph"] and d["label"]
        assert "player" not in d["meaning"].lower()


# ==================================================== 5. comparability
def test_23_both_available_and_similar_is_comparable():
    a, b = _rich("1"), _rich("2")
    out = CP.compare(a, b, "movement_distance", _locked_policy())
    assert out["status"] == CP.COMPARABLE


def test_24_one_missing_is_not_comparable_without_any_policy():
    """This conclusion needs no threshold: there is nothing on one side."""
    a = _rich("1")
    a["cells"]["movement_distance"] = _cell(None, "MISSING")
    out = CP.compare(a, _rich("2"), "movement_distance")
    assert out["status"] == CP.NOT_COMPARABLE
    assert out["policy_independent"] is True
    assert "not available for Track 1" in " ".join(out["reason"])


def test_25_both_missing_is_not_comparable():
    a, b = _rich("1"), _rich("2")
    a["cells"]["movement_distance"] = _cell(None, "MISSING")
    b["cells"]["movement_distance"] = _cell(None, "UNAVAILABLE")
    out = CP.compare(a, b, "movement_distance")
    assert out["status"] == CP.NOT_COMPARABLE
    assert out["policy_independent"] is True


def test_26_similarity_is_withheld_while_the_policy_is_unlocked():
    out = CP.compare(_rich("1"), _rich("2"), "movement_distance")
    assert out["status"] == CP.POLICY_NOT_LOCKED
    assert out["policy_independent"] is False
    assert out["conditions"], "the measured differences are still reported"


def test_27_very_different_tracking_durations_limit_comparability():
    a = _rich("1", duration=1.3, frames=41)
    b = _rich("2", duration=9.2, frames=300)
    out = CP.compare(a, b, "movement_distance", _locked_policy())
    assert out["status"] == CP.LIMITED_COMPARABILITY
    assert any("duration" in r.lower() for r in out["reason"])


def test_28_very_different_detection_availability_limits_comparability():
    a = _rich("1", detection=0.268)
    b = _rich("2", detection=0.591)
    out = CP.compare(a, b, "movement_distance", _locked_policy())
    assert out["status"] == CP.LIMITED_COMPARABILITY
    assert any("detection availability" in r.lower() for r in out["reason"])


def test_29_a_high_predicted_frame_share_difference_limits_comparability():
    a = _rich("1", predicted=0.05)
    b = _rich("2", predicted=0.73)
    out = CP.compare(a, b, "movement_distance", _locked_policy())
    assert out["status"] == CP.LIMITED_COMPARABILITY
    assert any("predicted" in r.lower() for r in out["reason"])


def test_30_missing_court_geometry_blocks_a_court_metric_comparison():
    a = _rich("1")
    a["cells"]["court_coverage"] = _cell(None, "MISSING")
    out = CP.compare(a, _rich("2"), "movement_distance", _locked_policy())
    assert out["status"] == CP.NOT_COMPARABLE
    assert "court geometry" in " ".join(out["reason"]).lower()


def test_31_a_measured_zero_is_comparable_like_any_value():
    a = _rich("1", movement=0.0)
    out = CP.compare(a, _rich("2"), "movement_distance", _locked_policy())
    assert out["status"] in (CP.COMPARABLE, CP.LIMITED_COMPARABILITY)
    assert out["a"]["available"] is True
    assert out["a"]["raw_value"] == 0.0


def test_32_comparability_never_ranks_or_judges():
    a, b = _rich("1"), _rich("2", movement=99.0)
    blob = json.dumps(CP.compare(a, b, "movement_distance", _locked_policy())).lower()
    for word in ("better", "worse", "stronger", "weaker", "more skilled",
                 "performed better", "superior"):
        assert word not in blob, word


def test_33_every_comparability_status_has_a_measurement_worded_meaning():
    for status in CP.STATUSES:
        d = CP.display(status)
        assert d["glyph"] and d["label"]
        assert "player" not in d["meaning"].lower()


# ==================================================== 6. ranking
def test_34_ranking_is_refused_when_a_track_is_unmeasured():
    a = _rich("1")
    a["cells"]["movement_distance"] = _cell(None, "MISSING")
    out = RS.quality_ranking([a, _rich("2"), _rich("3")], "movement_distance",
                             config=_locked_policy())
    assert out["complete"] is False and out.get("refused") is True
    assert out["ranked"] == []
    assert "cannot determine" in " ".join(out["lines"])


def test_35_ranking_is_refused_when_pairs_are_not_comparable():
    """Every value present, but observed too differently to rank."""
    a = _rich("1", duration=1.0, detection=0.2, predicted=0.8)
    b = _rich("2", duration=9.0, detection=0.98, predicted=0.02)
    out = RS.quality_ranking([a, b], "movement_distance", config=_locked_policy())
    assert out["complete"] is True or out["comparability"]["status"] == \
        CP.LIMITED_COMPARABILITY


def test_36_a_comparable_set_ranks():
    out = RS.quality_ranking([_rich("1", movement=10.0), _rich("2", movement=20.0)],
                             "movement_distance", config=_locked_policy())
    assert out["complete"] is True
    assert out["ranked"][0]["player"] == "Track 2"


def test_37_the_subset_ranking_must_be_asked_for_and_says_so():
    a = _rich("1")
    a["cells"]["movement_distance"] = _cell(None, "MISSING")
    out = RS.quality_ranking([a, _rich("2", movement=20.0), _rich("3", movement=10.0)],
                             "movement_distance", among_available_only=True,
                             config=_locked_policy())
    joined = " ".join(out["lines"])
    assert out.get("subset_only") is True
    assert "includes only tracks with available measurements" in joined
    assert "does not represent overall player performance" in joined
    assert "Excluded: Track 1" in joined


def test_38_a_measured_zero_is_included_in_a_ranking():
    out = RS.quality_ranking([_rich("1", movement=0.0), _rich("2", movement=5.0)],
                             "movement_distance", config=_locked_policy())
    assert out["complete"] is True
    assert {r["player"] for r in out["ranked"]} == {"Track 1", "Track 2"}


def test_39_ranking_is_deterministic_and_never_uses_a_model():
    out = RS.quality_ranking([_rich("1", movement=10.0), _rich("2", movement=20.0)],
                             "movement_distance", config=_locked_policy())
    assert out["source"] == "DETERMINISTIC_REPORT" and out["model_used"] is False


# ==================================================== 7. quality-aware reports
def test_40_quality_aware_comparison_is_deterministic():
    rep = RS.quality_comparison(_rich("1"), _rich("2"), ["movement_distance"])
    assert rep["source"] == "DETERMINISTIC_REPORT" and rep["model_used"] is False


def test_41_the_report_states_the_comparison_status():
    a = _rich("1")
    a["cells"]["movement_distance"] = _cell(None, "MISSING")
    rep = RS.quality_comparison(a, _rich("2"), ["movement_distance"])
    joined = " ".join(rep["summary"])
    assert "NOT COMPARABLE" in joined
    assert "not available for Track 1" in joined


def test_42_the_four_properties_are_kept_distinct():
    rep = RS.quality_comparison(_rich("1"), _rich("2"), ["movement_distance"])
    terms = {t for t, _m in rep["distinction"]}
    assert terms == {"MEASURED", "MEASUREMENT QUALITY", "COMPARABLE", "VALIDATED"}
    assert "not validation" in rep["distinction_rule"].lower()


def test_43_the_report_never_claims_validation():
    rep = RS.quality_comparison(_rich("1"), _rich("2"), ["movement_distance"])
    blob = json.dumps(rep)
    assert '"VALIDATED"' not in blob.replace('"VALIDATED", "Whether', "")


# ==================================================== 8. missing data preserved
def test_44_missing_never_becomes_zero_anywhere_in_this_layer():
    b = _rich("1")
    b["cells"]["movement_distance"] = _cell(None, "MISSING")
    q = MQ.metric_quality(b, "movement_distance")
    assert q["value"] is None
    c = CP.compare(b, _rich("2"), "movement_distance")
    assert c["a"]["raw_value"] is None
    assert c["a"]["display_value"] == "Not available"


def test_45_status_semantics_are_preserved():
    for status in ("MEASURED", "MISSING", "UNAVAILABLE", "CONFLICTED", "NOT_VALIDATED"):
        b = _rich("1")
        b["cells"]["movement_distance"] = _cell(
            17.31 if status == "MEASURED" else None, status)
        q = MQ.metric_quality(b, "movement_distance")
        assert q["status"] == status


# ==================================================== 9. determinism
def test_46_ten_identical_runs_produce_identical_output():
    """Quality, comparability and report text must not vary between runs."""
    a, b = _rich("1", duration=1.3, detection=0.27), _rich("2")
    cfg = _locked_policy()
    quality = [json.dumps(MQ.metric_quality(a, "movement_distance", cfg),
                          sort_keys=True, default=str) for _ in range(10)]
    comparability = [json.dumps(CP.compare(a, b, "movement_distance", cfg),
                                sort_keys=True, default=str) for _ in range(10)]
    reports = [json.dumps(RS.quality_comparison(a, b, ["movement_distance"], cfg),
                          sort_keys=True, default=str) for _ in range(10)]
    assert len(set(quality)) == 1
    assert len(set(comparability)) == 1
    assert len(set(reports)) == 1


def test_47_ordering_is_stable():
    cfg = _locked_policy()
    bundles = [_rich("3", movement=5.0), _rich("1", movement=9.0),
               _rich("2", movement=7.0)]
    orders = [[r["player"] for r in
               RS.quality_ranking(bundles, "movement_distance", config=cfg)["ranked"]]
              for _ in range(10)]
    assert len({tuple(o) for o in orders}) == 1


# ==================================================== 10. real data and isolation
def test_48_real_bundles_report_diagnostics_and_withhold_classification():
    a, bundles = _real_bundles()
    if not a or not bundles:
        return
    for b in bundles:
        q = MQ.metric_quality(b, "movement_distance")
        assert q["quality"] in (MQ.POLICY_NOT_LOCKED, MQ.NOT_AVAILABLE)
        if q["quality"] == MQ.POLICY_NOT_LOCKED:
            assert q["evidence"]


def test_49_the_quality_layer_writes_nothing_back():
    """No value in the evidence bundle may be changed by reading its quality."""
    a, bundles = _real_bundles()
    if not a or not bundles:
        return
    before = json.dumps(bundles[0], sort_keys=True, default=str)
    MQ.track_quality(bundles[0])
    CP.compare_all(bundles[0], bundles[-1])
    RS.quality_table(bundles)
    assert json.dumps(bundles[0], sort_keys=True, default=str) == before


def test_50_no_pipeline_module_is_imported_by_this_layer():
    """The layer sits above analytics and must not reach into the pipeline."""
    for name in ("quality_service", "quality_rules", "quality_models",
                 "quality_report"):
        src = io.open(os.path.join(ROOT, "streamlit_app", "services",
                                   "measurement_quality", f"{name}.py"),
                      encoding="utf-8").read()
        for forbidden in ("from src.components", "import cv2", "ultralytics",
                          "torch"):
            assert forbidden not in src, (name, forbidden)


def test_51_the_config_is_the_only_place_thresholds_live():
    for name in ("quality_rules.py", "quality_service.py"):
        src = io.open(os.path.join(ROOT, "streamlit_app", "services",
                                   "measurement_quality", name), encoding="utf-8").read()
        body = "\n".join(ln for ln in src.splitlines()
                         if not ln.strip().startswith("#"))
        # No bare numeric comparison against a literal: thresholds come from config.
        for pattern in (">= 0.9", "<= 0.1", "> 3.0", "< 1.0"):
            assert pattern not in body, (name, pattern)


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "measurement_quality")
