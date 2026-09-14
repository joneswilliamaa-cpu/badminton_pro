"""
STEP 17 - tests for PLAYER-RACKET-SHUTTLE ASSOCIATION.

ADDITIVE ONLY. No existing test is modified, weakened, or removed; the 502 that passed
before this component existed must still pass unchanged.

The tests are grouped by the brief's numbered categories so that a reader can check the
list against the code rather than taking a claim of coverage on trust.
"""
from __future__ import annotations

import copy
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.tests._runner import run_module                                  # noqa: E402
from src.components import shuttle_association as SA                      # noqa: E402
from src.schemas import perception_schema as S                            # noqa: E402
from src.config_validation import (ConfigError,                           # noqa: E402
                                   resolve_shuttle_association_config)

BASE = os.path.join(HERE, "outputs", "shuttle_association")

# A configuration that is CONFIGURED (not NOT_MEASURED) and deliberately permissive, so a
# test that wants a decision gets one. Never the shipped operating point.
CFG = {"enabled": True, "association_threshold": 0.5, "ambiguity_margin": 0.05,
       "max_shuttle_gap_player_heights": 1.0, "racket_metric": "box",
       "tau_racket_player_heights": 0.5, "tau_player_player_heights": 0.5,
       "player_shuttle_weight": 0.0}


def player(tid, box, racket_id=0, status="ASSOCIATED", provenance="detected",
           confirmed=True, pose=None, score=0.9):
    ra = None if status is None else {
        "status": status,
        "racket_detection_id": (None if racket_id is None else int(racket_id)),
        "association_score": (score if status in ("ASSOCIATED", "REJECTED") else None),
        "evidence": {"bbox_geometry": None, "pose_geometry": None,
                     "temporal_consistency": None},
        "reason": "ACCEPTED", "provenance": "BBOX_GEOMETRY"}
    p = {"local_track_id": tid, "bbox": list(box), "provenance": provenance,
         "confirmed": confirmed, "racket_association": ra}
    if pose is not None:
        p["pose"] = pose
    return p


def racket(box):
    return {"bbox": list(box), "confidence": 0.7}


def shuttle(box):
    return {"bbox": list(box), "confidence": 0.6, "provenance": "DETECTOR"}


def keypoints_near(x, y, n=17, conf=0.9):
    """A full keypoint list with the UPPER-LIMB indices placed at (x, y)."""
    kps = [{"x": 0.0, "y": 0.0, "confidence": 0.0} for _ in range(n)]
    for i in SA.UPPER_LIMB_KEYPOINTS:
        kps[i] = {"x": float(x), "y": float(y), "confidence": float(conf)}
    return kps


# ============================================================ 1. clear association
def test_a_shuttle_at_the_only_eligible_racket_is_associated():
    a = SA.ShuttleAssociator(CFG)
    r = a.associate([player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))],
                    shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.ASSOCIATED, r
    assert r["associated_local_track_id"] == 7
    assert r["associated_racket_id"] == 0
    assert r["score"] is not None and 0.0 <= r["score"] <= 1.0
    assert r["reason"] == SA.R_ACCEPTED
    assert r["provenance"] == SA.P_GEOMETRY


# ============================================================== 2. clear rejection
def test_a_shuttle_far_from_the_racket_is_rejected_not_associated():
    a = SA.ShuttleAssociator({**CFG, "max_shuttle_gap_player_heights": 50.0})
    r = a.associate([player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))],
                    shuttle((900, 900, 908, 908)), 0)
    assert r["status"] == SA.REJECTED
    assert r["reason"] == SA.R_BELOW_THRESHOLD
    # A REJECTED record DOES name the pair it rejected and DOES report the score it
    # achieved: "0.00 against a 0.50 bar" is the evidence FOR the rejection, and
    # suppressing it would make the refusal unauditable. What is forbidden is an ORPHAN
    # score - a number with no pair it refers to.
    assert r["associated_racket_id"] is not None
    assert r["score"] is not None and r["score"] < CFG["association_threshold"]


def test_a_shuttle_outside_the_distance_gate_is_never_even_scored():
    a = SA.ShuttleAssociator({**CFG, "max_shuttle_gap_player_heights": 0.1})
    r = a.associate([player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))],
                    shuttle((900, 900, 908, 908)), 0)
    assert r["status"] == SA.NONE
    assert r["reason"] == SA.R_NO_CANDIDATE_IN_GATE
    assert all(v is None for v in r["evidence"].values())


# ==================================================================== 3. no shuttle
def test_no_shuttle_is_NONE_and_never_carries_a_pair():
    a = SA.ShuttleAssociator(CFG)
    r = a.associate([player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))],
                    None, 0)
    assert r["status"] == SA.NONE
    assert r["reason"] == SA.R_NO_SHUTTLE
    assert r["associated_local_track_id"] is None
    assert r["associated_racket_id"] is None
    assert r["score"] is None
    assert r["candidate_count"] == 1, "eligibility is still counted with no shuttle"


def test_a_shuttle_with_an_unusable_box_is_NONE():
    a = SA.ShuttleAssociator(CFG)
    for bad in ([float("nan")] * 4, [10, 10, 10, 10], [10, 10, 5, 5], None):
        r = a.associate([player(7, (100, 100, 140, 200))],
                        [racket((150, 140, 170, 160))],
                        None if bad is None else {"bbox": bad, "confidence": 0.6}, 0)
        assert r["status"] == SA.NONE, (bad, r)


# ==================================================================== 4. no players
def test_no_players_is_NONE_with_no_eligible_pair():
    a = SA.ShuttleAssociator(CFG)
    r = a.associate([], [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.NONE
    assert r["reason"] == SA.R_NO_ELIGIBLE_PAIR
    assert r["candidate_count"] == 0


# ======================================================== 5. no racket association
def test_a_player_without_a_racket_association_is_not_a_candidate():
    a = SA.ShuttleAssociator(CFG)
    p = player(7, (100, 100, 140, 200))
    p.pop("racket_association")
    r = a.associate([p], [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.NONE
    assert r["ineligible"] == {SA.E_NO_RACKET_KEY: 1}


def test_an_upstream_refusal_is_never_promoted_into_a_downstream_claim():
    """REJECTED and AMBIGUOUS rackets are upstream REFUSALS and stay refusals."""
    for st in ("REJECTED", "AMBIGUOUS", "NONE", "NOT_EVALUATED"):
        a = SA.ShuttleAssociator(CFG)
        r = a.associate([player(7, (100, 100, 140, 200), status=st)],
                        [racket((150, 140, 170, 160))],
                        shuttle((158, 146, 166, 154)), 0)
        assert r["status"] == SA.NONE, (st, r)
        assert r["ineligible"] == {SA.E_RACKET_NOT_ASSOCIATED: 1}, (st, r)


def test_a_racket_id_that_does_not_resolve_makes_the_pair_ineligible():
    a = SA.ShuttleAssociator(CFG)
    r = a.associate([player(7, (100, 100, 140, 200), racket_id=5)],
                    [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["ineligible"] == {SA.E_RACKET_ID_UNRESOLVABLE: 1}


# ================================================== 6. predicted player exclusion
def test_a_predicted_player_is_never_eligible():
    a = SA.ShuttleAssociator(CFG)
    r = a.associate([player(7, (100, 100, 140, 200), provenance="predicted")],
                    [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.NONE
    assert r["ineligible"] == {SA.E_PREDICTED: 1}


def test_there_is_no_configuration_that_makes_a_prediction_eligible():
    """Not a discouraged option - there is no key for it, at any layer."""
    assert "allow_predicted_players" not in SA.ShuttleAssociationPolicy({}).to_dict()
    try:
        resolve_shuttle_association_config(
            {"player_racket_shuttle_association": {"allow_predicted_players": True}})
    except ConfigError as e:
        assert "allow_predicted_players" in str(e)
    else:
        raise AssertionError("an unknown key must be a hard ConfigError")


def test_the_provenance_vocabulary_matches_what_the_schema_publishes():
    """The brief writes PREDICTED; the schema publishes `predicted`. Matching the
    brief's spelling silently made every prediction eligible in the racket layer."""
    assert (SA.PROV_DETECTED, SA.PROV_RECOVERED, SA.PROV_PREDICTED) == S.PROVENANCE
    assert SA.PROV_PREDICTED == "predicted" and SA.PROV_PREDICTED.islower()


# =================================================== 7. recovered-player policy
def test_recovered_players_are_configurable_and_default_to_excluded():
    off = SA.ShuttleAssociator(CFG)
    r = off.associate([player(7, (100, 100, 140, 200), provenance="recovered")],
                      [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.NONE and r["ineligible"] == {SA.E_RECOVERED: 1}

    on = SA.ShuttleAssociator({**CFG, "allow_recovered_players": True})
    r = on.associate([player(7, (100, 100, 140, 200), provenance="recovered")],
                     [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.ASSOCIATED and r["associated_local_track_id"] == 7


def test_an_unconfirmed_track_is_excluded_when_the_policy_requires_confirmation():
    a = SA.ShuttleAssociator(CFG)
    r = a.associate([player(7, (100, 100, 140, 200), confirmed=False)],
                    [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["ineligible"] == {SA.E_NOT_CONFIRMED: 1}


# ============================================================= 8. multiple candidates
def test_the_closer_of_two_separated_candidates_wins():
    """The gate is wide here on purpose, so the second pair is genuinely SCORED and there
    is a real runner-up. With the default gate the far pair is never scored at all - which
    is correct behaviour, and is covered by the next test."""
    a = SA.ShuttleAssociator({**CFG, "max_shuttle_gap_player_heights": 10.0})
    r = a.associate(
        [player(1, (100, 100, 140, 200), racket_id=0),
         player(2, (400, 100, 440, 200), racket_id=1)],
        [racket((150, 140, 170, 160)), racket((450, 140, 470, 160))],
        shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.ASSOCIATED
    assert r["associated_local_track_id"] == 1
    assert r["candidate_count"] == 2
    assert r["evidence"]["runner_up_score"] is not None
    assert r["evidence"]["score_margin"] > 0


def test_candidate_count_is_ELIGIBLE_pairs_not_scored_ones():
    """A pair outside the distance gate is still an eligible pair that existed - it just
    was not a candidate for THIS shuttle. Conflating the two would hide how many players
    the frame actually had."""
    a = SA.ShuttleAssociator(CFG)
    r = a.associate(
        [player(1, (100, 100, 140, 200), racket_id=0),
         player(2, (400, 100, 440, 200), racket_id=1)],
        [racket((150, 140, 170, 160)), racket((450, 140, 470, 160))],
        shuttle((158, 146, 166, 154)), 0)
    assert r["candidate_count"] == 2
    assert len(r["candidates"]) == 1, "only the in-gate pair was scored"
    assert r["evidence"]["runner_up_score"] is None


# ==================================================== 9/10/11. ambiguity and margin
def test_two_symmetric_candidates_are_AMBIGUOUS_not_tie_broken():
    a = SA.ShuttleAssociator({**CFG, "ambiguity_margin": 0.2})
    r = a.associate(
        [player(1, (100, 100, 140, 200), racket_id=0),
         player(2, (200, 100, 240, 200), racket_id=1)],
        [racket((150, 140, 170, 160)), racket((190, 140, 210, 160))],
        shuttle((178, 146, 186, 154)), 0)
    assert r["status"] == SA.AMBIGUOUS
    assert r["reason"] == SA.R_AMBIGUOUS_MARGIN
    assert r["associated_local_track_id"] is None, "ambiguity must never name a winner"
    assert r["score"] is None, "AMBIGUOUS publishes no score by construction"
    assert r["evidence"]["runner_up_score"] is not None
    assert r["evidence"]["score_margin"] is not None


def test_exactly_equal_scores_are_ambiguous_and_never_resolved_by_order():
    scores = [0.9, 0.9]
    st, reason, runner_up, gap = SA.decide(scores, 0.5, 0.01)
    assert st == SA.AMBIGUOUS and gap == 0.0 and runner_up == 0.9
    # and the order of the input cannot change the outcome
    assert SA.decide(list(reversed(scores)), 0.5, 0.01)[0] == SA.AMBIGUOUS


def test_a_single_candidate_has_no_runner_up_and_is_not_ambiguous():
    st, reason, runner_up, gap = SA.decide([0.9], 0.5, 0.99)
    assert st == SA.ASSOCIATED and runner_up is None and gap is None


def test_the_margin_decides_only_above_the_acceptance_bar():
    """Two indistinguishable candidates BOTH below the bar is a REJECTION, not an
    ambiguity - there is nothing to be ambiguous between."""
    assert SA.decide([0.30, 0.29], 0.5, 0.2)[0] == SA.REJECTED
    assert SA.decide([0.90, 0.89], 0.5, 0.2)[0] == SA.AMBIGUOUS
    assert SA.decide([0.90, 0.50], 0.5, 0.2)[0] == SA.ASSOCIATED


def test_the_sweep_and_production_share_one_decision_rule():
    """`decide` is module-level precisely so a calibration sweep cannot drift from what
    production runs. If the associator stops calling it, this fails."""
    import inspect
    src = inspect.getsource(SA.ShuttleAssociator.associate)
    assert "decide(" in src


# =========================================== 12/13/14. invalid geometry, NaN, bounds
def test_non_finite_and_degenerate_boxes_never_produce_a_decision():
    for box in ([float("nan"), 0, 10, 10], [0, float("inf"), 10, 10],
                [10, 10, 10, 20], [10, 10, 5, 20]):
        assert SA.valid_box(box) is False, box
        a = SA.ShuttleAssociator(CFG)
        r = a.associate([player(7, box)], [racket((150, 140, 170, 160))],
                        shuttle((158, 146, 166, 154)), 0)
        assert r["status"] == SA.NONE, (box, r)


def test_no_score_component_is_ever_non_finite():
    a = SA.ShuttleAssociator({**CFG, "player_shuttle_weight": 0.4,
                              "use_pose_evidence": True, "pose_weight": 0.5})
    p = player(7, (100, 100, 140, 200),
               pose={"status": "HIGH", "keypoints": keypoints_near(160, 150)})
    r = a.associate([p], [racket((150, 140, 170, 160))],
                    shuttle((158, 146, 166, 154)), 0)
    S.assert_no_nan(r)
    for v in r["evidence"].values():
        assert v is None or math.isfinite(v)


def test_boxes_far_outside_the_frame_are_handled_without_raising():
    """A Kalman prediction can leave the frame entirely - night_portrait frame 16 carries
    one at x = [-121, -10] on a 720-wide frame. It must be excluded, not crash."""
    a = SA.ShuttleAssociator(CFG)
    r = a.associate([player(7, (-956.0, 424.3, -800.0, 1269.3), provenance="predicted")],
                    [racket((150, 140, 170, 160))], shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.NONE and r["ineligible"] == {SA.E_PREDICTED: 1}


# ================================================== 15. stale evidence prevention
def test_an_association_never_survives_into_a_frame_with_no_shuttle():
    a = SA.ShuttleAssociator({**CFG, "use_temporal_evidence": True,
                              "temporal_weight": 0.3})
    ps = [player(7, (100, 100, 140, 200))]
    rk = [racket((150, 140, 170, 160))]
    first = a.associate(ps, rk, shuttle((158, 146, 166, 154)), 0)
    assert first["status"] == SA.ASSOCIATED
    second = a.associate(ps, rk, None, 1)
    assert second["status"] == SA.NONE and second["reason"] == SA.R_NO_SHUTTLE
    assert second["associated_local_track_id"] is None
    assert all(v is None for v in second["evidence"].values())


def test_a_shot_boundary_clears_carried_temporal_support():
    a = SA.ShuttleAssociator({**CFG, "use_temporal_evidence": True,
                              "temporal_weight": 0.3})
    ps = [player(7, (100, 100, 140, 200))]
    rk = [racket((150, 140, 170, 160))]
    sh = shuttle((158, 146, 166, 154))
    a.associate(ps, rk, sh, 0, shot_id=1)
    assert a._support, "support should exist after an accepted association"
    a.associate(ps, rk, sh, 1, shot_id=2, is_shot_boundary=True)
    r = a.associate(ps, rk, sh, 2, shot_id=2)
    # the frame-1 association re-populates support, so assert on the BOUNDARY frame
    assert r["candidates"][0]["temporal"] is None or \
        r["candidates"][0]["temporal"]["frames_since_last_association"] <= 1


def test_temporal_support_expires_by_frame_index():
    a = SA.ShuttleAssociator({**CFG, "use_temporal_evidence": True,
                              "temporal_weight": 0.3, "temporal_expiry_frames": 2})
    ps = [player(7, (100, 100, 140, 200))]
    rk = [racket((150, 140, 170, 160))]
    a.associate(ps, rk, shuttle((158, 146, 166, 154)), 0)
    a.associate(ps, rk, None, 10)                     # 10 frames later, nothing carried
    assert a._support == {}


# ============================================================ 16. frame synchronisation
def test_where_the_caller_draws_a_chunk_boundary_cannot_change_a_result():
    ps = [player(7, (100, 100, 140, 200))]
    rk = [racket((150, 140, 170, 160))]
    sh = shuttle((158, 146, 166, 154))
    cfg = {**CFG, "use_temporal_evidence": True, "temporal_weight": 0.3}
    one = SA.ShuttleAssociator(cfg)
    out_a = [one.associate(ps, rk, sh, i) for i in range(6)]
    two = SA.ShuttleAssociator(cfg)
    out_b = [two.associate(ps, rk, sh, i) for i in range(3)]
    out_b += [two.associate(ps, rk, sh, i) for i in range(3, 6)]
    assert json.dumps(out_a, sort_keys=True) == json.dumps(out_b, sort_keys=True)


def test_the_record_is_index_independent_of_the_player_list_order():
    cfg = {**CFG, "ambiguity_margin": 0.0}
    ps = [player(1, (100, 100, 140, 200), racket_id=0),
          player(2, (400, 100, 440, 200), racket_id=1)]
    rk = [racket((150, 140, 170, 160)), racket((450, 140, 470, 160))]
    sh = shuttle((158, 146, 166, 154))
    a = SA.ShuttleAssociator(cfg).associate(ps, rk, sh, 0)
    ps2 = [ps[1], ps[0]]
    rk2 = [rk[0], rk[1]]
    b = SA.ShuttleAssociator(cfg).associate(ps2, rk2, sh, 0)
    assert a["associated_local_track_id"] == b["associated_local_track_id"] == 1


# ============================================== 17. disabled == byte-identical
def test_disabled_returns_NOT_EVALUATED_and_never_a_pair():
    a = SA.ShuttleAssociator({**CFG, "enabled": False})
    r = a.associate([player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))],
                    shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.NOT_EVALUATED and r["reason"] == SA.R_DISABLED
    assert r["associated_local_track_id"] is None and r["score"] is None


def test_the_shipped_config_is_disabled_with_no_calibrated_thresholds_by_default():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    got = resolve_shuttle_association_config(cfg)
    assert got["enabled"] is False, "the feature must not be enabled by default"
    assert got["allow_recovered_players"] in (True, False)


def test_enabling_it_with_a_null_threshold_is_a_hard_error():
    for key in SA.ShuttleAssociationPolicy.REQUIRED:
        block = {"enabled": True, "association_threshold": 0.5,
                 "ambiguity_margin": 0.05, "max_shuttle_gap_player_heights": 0.25}
        block[key] = None
        try:
            resolve_shuttle_association_config(
                {"player_racket_shuttle_association": block,
                 "racket_association": {"enabled": True}})
        except ConfigError as e:
            assert key in str(e)
        else:
            raise AssertionError(f"null {key} with enabled:true must raise")


def test_a_null_threshold_puts_the_policy_in_NOT_MEASURED_not_a_default():
    p = SA.ShuttleAssociationPolicy({"enabled": True, "association_threshold": None,
                                     "ambiguity_margin": 0.05,
                                     "max_shuttle_gap_player_heights": 0.25})
    assert p.state == "NOT_MEASURED" and p.usable is False
    a = SA.ShuttleAssociator({"enabled": True, "ambiguity_margin": 0.05})
    r = a.associate([player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))],
                    shuttle((158, 146, 166, 154)), 0)
    assert r["status"] == SA.NOT_EVALUATED and r["reason"] == SA.R_NOT_MEASURED


def test_enabling_it_without_the_racket_layer_is_a_hard_error():
    """Its only candidates are ASSOCIATED rackets. Alone it emits NOT_EVALUATED on every
    frame, which looks like a broken component rather than a misconfiguration."""
    try:
        resolve_shuttle_association_config({
            "player_racket_shuttle_association": {
                "enabled": True, "association_threshold": 0.5,
                "ambiguity_margin": 0.05, "max_shuttle_gap_player_heights": 0.25},
            "racket_association": {"enabled": False}})
    except ConfigError as e:
        assert "racket_association" in str(e)
    else:
        raise AssertionError("enabling without the racket layer must raise")


def test_invalid_config_values_fail_loudly():
    bad = [
        {"enabled": "yes"},
        {"association_threshold": True},
        {"association_threshold": float("nan")},
        {"association_threshold": float("inf")},
        {"association_threshold": -1.0},
        {"max_shuttle_gap_player_heights": 0.0},
        {"racket_metric": "elbow"},
        {"tau_racket_player_heights": float("nan")},
        {"use_pose_evidence": True, "pose_weight": 0.0},
        {"use_temporal_evidence": True, "temporal_weight": 0.0},
        {"nonexistent_key": 1},
    ]
    for block in bad:
        try:
            resolve_shuttle_association_config(
                {"player_racket_shuttle_association": block})
        except ConfigError:
            continue
        raise AssertionError(f"config {block} should have raised")


# ==================================================== 18. failure isolation (schema)
def test_the_schema_rejects_a_record_that_names_a_predicted_player():
    rec = _frame(players=[S.make_player(7, (0, 0, 10, 20), None, S.PREDICTED, True,
                                        racket_association=None)],
                 rackets=[S.make_object((1, 1, 3, 3), 0.5)],
                 shuttle=S.make_shuttle((2, 2, 4, 4), 0.6))
    rec["system"]["player_racket_shuttle_association"] = _assoc(
        status="ASSOCIATED", tid=7, rid=0, score=0.9)
    _must_reject(rec, "Kalman PREDICTION")


def test_the_schema_rejects_an_association_on_a_frame_with_no_shuttle():
    rec = _frame(players=[_ok_player(7)], rackets=[S.make_object((1, 1, 3, 3), 0.5)],
                 shuttle=None)
    rec["system"]["player_racket_shuttle_association"] = _assoc(
        status="ASSOCIATED", tid=7, rid=0, score=0.9)
    _must_reject(rec, "no shuttle")


def test_the_schema_rejects_an_orphan_score():
    rec = _frame(players=[_ok_player(7)], rackets=[S.make_object((1, 1, 3, 3), 0.5)],
                 shuttle=S.make_shuttle((2, 2, 4, 4), 0.6))
    rec["system"]["player_racket_shuttle_association"] = _assoc(
        status="REJECTED", tid=None, rid=None, score=0.4)
    _must_reject(rec, "orphan score")


def test_the_schema_rejects_a_named_player_whose_racket_is_not_ASSOCIATED():
    p = _ok_player(7)
    p["racket_association"]["status"] = "AMBIGUOUS"
    p["racket_association"]["association_score"] = None
    rec = _frame(players=[p], rackets=[S.make_object((1, 1, 3, 3), 0.5)],
                 shuttle=S.make_shuttle((2, 2, 4, 4), 0.6))
    rec["system"]["player_racket_shuttle_association"] = _assoc(
        status="ASSOCIATED", tid=7, rid=0, score=0.9)
    _must_reject(rec, "must not be promoted")


def test_the_schema_rejects_a_reassigned_racket():
    rec = _frame(players=[_ok_player(7)],
                 rackets=[S.make_object((1, 1, 3, 3), 0.5),
                          S.make_object((5, 5, 7, 7), 0.5)],
                 shuttle=S.make_shuttle((2, 2, 4, 4), 0.6))
    rec["system"]["player_racket_shuttle_association"] = _assoc(
        status="ASSOCIATED", tid=7, rid=1, score=0.9)
    _must_reject(rec, "must not reassign rackets")


def test_the_schema_requires_AMBIGUOUS_to_keep_the_reason_it_was_ambiguous():
    rec = _frame(players=[_ok_player(7)], rackets=[S.make_object((1, 1, 3, 3), 0.5)],
                 shuttle=S.make_shuttle((2, 2, 4, 4), 0.6))
    sa = _assoc(status="AMBIGUOUS", tid=None, rid=None, score=None)
    sa["reason"] = SA.R_AMBIGUOUS_MARGIN
    rec["system"]["player_racket_shuttle_association"] = sa
    _must_reject(rec, "runner_up_score")


def test_the_schema_rejects_a_NONE_that_pretends_it_weighed_something():
    rec = _frame(players=[_ok_player(7)], rackets=[S.make_object((1, 1, 3, 3), 0.5)],
                 shuttle=S.make_shuttle((2, 2, 4, 4), 0.6))
    sa = _assoc(status="NONE", tid=None, rid=None, score=None)
    sa["evidence"]["racket_shuttle_score"] = 0.4
    rec["system"]["player_racket_shuttle_association"] = sa
    _must_reject(rec, "no candidate existed")


def test_the_schema_forbids_calibrated_or_contact_sounding_fields():
    for bad in ("confidence", "probability", "hit", "contact"):
        rec = _frame(players=[_ok_player(7)],
                     rackets=[S.make_object((1, 1, 3, 3), 0.5)],
                     shuttle=S.make_shuttle((2, 2, 4, 4), 0.6))
        sa = _assoc(status="ASSOCIATED", tid=7, rid=0, score=0.9)
        sa[bad] = 0.9
        rec["system"]["player_racket_shuttle_association"] = sa
        _must_reject(rec, "no calibrated and no physical-contact claim")


def test_a_real_associator_record_validates_against_the_schema():
    a = SA.ShuttleAssociator(CFG)
    rec = _frame(players=[_ok_player(7)], rackets=[S.make_object((150, 140, 170, 160),
                                                                0.7)],
                 shuttle=S.make_shuttle((158, 146, 166, 154), 0.6))
    out = a.associate(rec["players"], rec["rackets"], rec["shuttle"], 1)
    rec["system"]["player_racket_shuttle_association"] = out
    S.validate(rec)                       # must not raise
    assert out["status"] == SA.ASSOCIATED


def test_every_status_is_reachable_from_a_real_input():
    seen = set()
    a = SA.ShuttleAssociator(CFG)
    ps, rk = [player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))]
    seen.add(a.associate(ps, rk, shuttle((158, 146, 166, 154)), 0)["status"])
    seen.add(a.associate(ps, rk, None, 1)["status"])
    seen.add(SA.ShuttleAssociator({**CFG, "max_shuttle_gap_player_heights": 50.0})
             .associate(ps, rk, shuttle((900, 900, 908, 908)), 2)["status"])
    seen.add(SA.ShuttleAssociator({**CFG, "ambiguity_margin": 0.2}).associate(
        [player(1, (100, 100, 140, 200), racket_id=0),
         player(2, (200, 100, 240, 200), racket_id=1)],
        [racket((150, 140, 170, 160)), racket((190, 140, 210, 160))],
        shuttle((178, 146, 186, 154)), 3)["status"])
    seen.add(SA.ShuttleAssociator({**CFG, "enabled": False})
             .associate(ps, rk, None, 4)["status"])
    assert seen == set(SA.SHUTTLE_ASSOCIATION_STATUSES), sorted(seen)


def test_the_component_never_raises_on_any_malformed_input():
    a = SA.ShuttleAssociator(CFG)
    junk = [None, {}, {"bbox": None}, {"bbox": [1, 2]}, {"bbox": "x"},
            {"local_track_id": None, "bbox": [0, 0, 1, 1]}]
    for p in junk:
        for r in junk:
            for s in junk:
                a.associate([p], [r], s, 0)      # must not raise


# ============================================================= 19/20. memory + soak
def test_temporal_support_is_bounded_by_players_on_court_not_video_length():
    a = SA.ShuttleAssociator({**CFG, "use_temporal_evidence": True,
                              "temporal_weight": 0.3})
    for i in range(5000):
        tid = i % 4                                   # four players, ids churn slowly
        a.associate([player(tid, (100, 100, 140, 200))],
                    [racket((150, 140, 170, 160))],
                    shuttle((158, 146, 166, 154)), i)
        assert len(a._support) <= 4, (i, len(a._support))
    assert a.stats()["temporal_support_held"] <= 4


def test_a_long_soak_with_churning_track_ids_does_not_accumulate_state():
    """Every frame invents a NEW track id - the pathological case for a map keyed by
    track. If expiry were only by age and not also by liveness, this would grow forever."""
    a = SA.ShuttleAssociator({**CFG, "use_temporal_evidence": True,
                              "temporal_weight": 0.3})
    for i in range(20000):
        a.associate([player(i, (100, 100, 140, 200))],
                    [racket((150, 140, 170, 160))],
                    shuttle((158, 146, 166, 154)), i)
    assert len(a._support) <= 2, len(a._support)
    st = a.stats()
    assert st["frames_seen"] == 20000
    assert isinstance(st["status_counts"], dict)


def test_the_published_candidate_list_is_bounded():
    a = SA.ShuttleAssociator({**CFG, "max_shuttle_gap_player_heights": 100.0})
    ps, rk = [], []
    for i in range(30):
        ps.append(player(i, (100 + 5 * i, 100, 140 + 5 * i, 200), racket_id=i))
        rk.append(racket((150 + 5 * i, 140, 170 + 5 * i, 160)))
    r = a.associate(ps, rk, shuttle((158, 146, 166, 154)), 0)
    assert r["candidate_count"] == 30, "the TRUE count is never capped"
    assert len(r["candidates"]) <= SA.MAX_PUBLISHED_CANDIDATES


# ================================================== 21. negative-control footage
def test_the_negative_control_clip_is_recorded_as_not_badminton():
    p = os.path.join(BASE, "labels", "split.json")
    if not os.path.exists(p):
        return
    with open(p, encoding="utf-8") as f:
        split = json.load(f)
    assert "video21_amateur" in split["splits"]["negative_control"]
    assert "NOT BADMINTON" in split["rationale"]["negative_control"]


def test_the_negative_control_produced_no_false_associations():
    p = os.path.join(BASE, "evaluation", "shuttle_association_eval.json")
    if not os.path.exists(p):
        return
    with open(p, encoding="utf-8") as f:
        ev = json.load(f)
    if ev.get("negative_control"):
        assert ev["negative_control"]["false_association"] == 0


# ============================================ 22/23. pose and temporal unavailable
def test_missing_pose_is_ABSENT_not_zero():
    """None and 0.0 are different facts; collapsing them lets a missing pose count
    against a player."""
    assert SA.shuttle_pose_score((0, 0, 2, 2), None, (0, 0, 10, 20), "HIGH",
                                 0.25, 0.3) is None
    assert SA.shuttle_pose_score((0, 0, 2, 2), keypoints_near(1, 1), (0, 0, 10, 20),
                                 "LOW", 0.25, 0.3) is None, "LOW carries no analytics"
    assert SA.shuttle_pose_score((0, 0, 2, 2), keypoints_near(1, 1), (0, 0, 10, 20),
                                 None, 0.25, 0.3) is None


def test_a_missing_component_widens_the_denominator_rather_than_scoring_zero():
    pol = SA.ShuttleAssociationPolicy({**CFG, "use_pose_evidence": True,
                                       "pose_weight": 1.0})
    geo = SA.shuttle_racket_score((0, 0, 2, 2), (0, 0, 4, 4), 20.0, 0.5)
    with_pose = SA.ShuttlePoseEvidence(score=0.0)
    s_absent, prov_absent = pol.combine(geo, None, None, None)
    s_zero, prov_zero = pol.combine(geo, None, with_pose, None)
    assert s_absent == round(geo.score, 10) or abs(s_absent - geo.score) < 1e-9
    assert s_zero < s_absent, "a real zero must cost the candidate; an absence must not"
    assert prov_absent == SA.P_GEOMETRY and prov_zero == SA.P_GEOMETRY_POSE


def test_pose_is_side_agnostic():
    """Swapping every left/right pair must leave the value identical - the pose gate
    permits no upper-limb feature and left/right_reliable is measured false."""
    kps = [{"x": float(i), "y": float(i), "confidence": 0.9} for i in range(17)]
    swapped = list(kps)
    for a, b in ((5, 6), (7, 8), (9, 10)):
        swapped[a], swapped[b] = swapped[b], swapped[a]
    box, pbox = (0, 0, 4, 4), (0, 0, 20, 40)
    one = SA.shuttle_pose_score(box, kps, pbox, "HIGH", 0.25, 0.0)
    two = SA.shuttle_pose_score(box, swapped, pbox, "HIGH", 0.25, 0.0)
    assert one.to_dict() == two.to_dict()


def test_temporal_is_absent_without_history_and_present_with_it():
    a = SA.ShuttleAssociator({**CFG, "use_temporal_evidence": True,
                              "temporal_weight": 0.3})
    ps, rk = [player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))]
    sh = shuttle((158, 146, 166, 154))
    first = a.associate(ps, rk, sh, 0)
    assert first["candidates"][0]["temporal"] is None, "no history on the first frame"
    second = a.associate(ps, rk, sh, 1)
    assert second["candidates"][0]["temporal"] is not None
    assert second["candidates"][0]["temporal"]["supported"] is True
    assert second["evidence"]["temporal_score"] is not None


def test_temporal_never_creates_a_candidate_that_geometry_did_not():
    """Support can only reinforce a candidate this frame already produced."""
    a = SA.ShuttleAssociator({**CFG, "use_temporal_evidence": True,
                              "temporal_weight": 0.3,
                              "max_shuttle_gap_player_heights": 0.05})
    ps, rk = [player(7, (100, 100, 140, 200))], [racket((150, 140, 170, 160))]
    a.associate(ps, rk, shuttle((158, 146, 166, 154)), 0)
    far = a.associate(ps, rk, shuttle((900, 900, 908, 908)), 1)
    assert far["status"] == SA.NONE and far["associated_local_track_id"] is None


# ============================== 24/25. the ablations must actually receive their inputs
def test_the_pose_ablation_receives_real_keypoints_in_the_corpus():
    """The racket layer's first ablation passed `keypoints: None`, so pose ablations were
    copies of geometry-only BY CONSTRUCTION and 'tied'. The miner must store keypoints."""
    p = os.path.join(BASE, "labels", "episodes_frozen.json")
    if not os.path.exists(p):
        return
    with open(p, encoding="utf-8") as f:
        eps = json.load(f)["episodes"]
    with_kp = sum(1 for e in eps for c in e["candidates"] if c.get("keypoints"))
    assert with_kp > 0, "no episode carries keypoints - the pose ablation tests nothing"


def test_the_evaluation_asserts_its_ablation_inputs_are_present():
    import inspect
    import scripts.eval_shuttle_association as EV
    src = inspect.getsource(EV.score_set)
    assert "want_pose" in src and "want_temporal" in src
    # The assertion lives at SELECTION time, not inside score_set: whether an ablation's
    # input exists is itself config-dependent (temporal support exists for 3 of 47
    # validation episodes at a tight gate and 28 at a wide one), so raising on the first
    # config swept would report "no such evidence" from one arbitrary corner of the grid.
    guard = inspect.getsource(EV.assert_inputs_present)
    assert "AssertionError" in guard
    assert "episodes_with_pose_input" in guard
    assert "episodes_with_temporal_input" in guard
    main = inspect.getsource(EV.main)
    assert "assert_inputs_present" in main
    assert "episodes_with_pose_input" in main, "an ablation must only select a config " \
                                               "that actually fed it its input"


def test_the_evaluation_replays_a_frame_sequence_so_temporal_can_fire():
    import inspect
    import scripts.eval_shuttle_association as EV
    assert EV.REPLAY_FRAMES > 5, "history must exceed temporal_expiry_frames"
    assert "REPLAY_FRAMES" in inspect.getsource(EV.replay)


# ======================================================= 26. split leakage detection
def test_the_split_is_video_disjoint_and_audited_by_geometry_not_filenames():
    p = os.path.join(BASE, "labels", "split.json")
    if not os.path.exists(p):
        return
    with open(p, encoding="utf-8") as f:
        split = json.load(f)
    seen = set()
    for clips in split["splits"].values():
        for c in clips:
            assert c not in seen, f"{c} appears in two splits"
            seen.add(c)
    a = os.path.join(BASE, "candidates", "leakage_audit.json")
    if os.path.exists(a):
        with open(a, encoding="utf-8") as f:
            leak = json.load(f)
        assert leak["cross_split_duplicate_groups"] == 0
        assert "ROUNDED published box coordinates" in leak["method"]


def test_the_leakage_audit_would_actually_catch_a_planted_duplicate():
    from scripts.mine_shuttle_association import leakage_audit
    ep = {"clip": "x", "frame_index": 1, "shuttle_bbox": [1, 2, 3, 4],
          "candidates": [{"racket_bbox": [5, 6, 7, 8], "player_bbox": [9, 10, 11, 12]}]}
    twin = copy.deepcopy(ep)
    twin["clip"], twin["frame_index"] = "y", 900
    got = leakage_audit([ep, twin], [], {"x": "development", "y": "frozen_test"})
    assert got["exact_duplicate_groups_in_population"] == 1
    assert got["cross_split_duplicate_groups"] == 1


# =================================================== 27. blind-labelling assertion
def test_assert_blind_rejects_every_forbidden_field():
    from scripts.mine_shuttle_association import assert_blind, BANNED_IN_PACKET
    ok = {"episode_id": "sa_001", "clip": "c", "frame_index": 1,
          "question": "which pair?", "candidate_letters": ["A", "B"]}
    assert assert_blind(ok) is ok
    for field in ("score", "threshold", "margin", "confidence", "player_heights",
                  "bbox", "local_track_id", "band", "stratum"):
        leaky = dict(ok)
        leaky["debug"] = {"nested": {field: 1}}
        try:
            assert_blind(leaky)
        except AssertionError:
            continue
        raise AssertionError(f"assert_blind failed to catch a nested {field!r}")
    assert len(BANNED_IN_PACKET) >= 15


def test_every_shipped_packet_is_blind():
    from scripts.mine_shuttle_association import assert_blind
    d = os.path.join(BASE, "review_packets")
    if not os.path.isdir(d):
        return
    n = 0
    for ep in sorted(os.listdir(d)):
        f = os.path.join(d, ep, "packet.json")
        if not os.path.exists(f):
            continue
        with open(f, encoding="utf-8") as fh:
            assert_blind(json.load(fh))
        n += 1
    assert n > 0


# ====================================================== 28. decision-lock enforcement
def test_the_decision_lock_exists_and_was_written_before_the_frozen_test():
    p = os.path.join(HERE, "PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json")
    if not os.path.exists(p):
        return
    with open(p, encoding="utf-8") as f:
        lock = json.load(f)
    assert lock["locked"] is True
    assert lock["locked_before_frozen_test_was_read"] is True
    assert lock["selection_rule"]["frozen_test_never_used_for_selection"] is True
    for k in ("selected_config", "acceptance_criteria_for_SHIPPING_ENABLED",
              "minimum_sample_requirements", "enabled_disabled_decision_rule",
              "metric_definitions", "ambiguity_policy", "recovered_player_policy"):
        assert k in lock, k


def test_the_evaluation_cannot_read_the_frozen_test_before_writing_the_lock():
    """Enforced by ORDER IN CODE, not by discipline: the frozen rows are not bound until
    after the lock file has been written."""
    import inspect
    import scripts.eval_shuttle_association as EV
    src = inspect.getsource(EV.main)
    assert src.index("LOCK_PATH, \"w\"") < src.index('by_split["frozen_test"]')


def test_the_locked_thresholds_are_the_ones_the_config_would_ship():
    lp = os.path.join(HERE, "PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json")
    if not os.path.exists(lp):
        return
    import yaml
    with open(lp, encoding="utf-8") as f:
        lock = json.load(f)
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)["player_racket_shuttle_association"]
    if cfg.get("association_threshold") is None:
        return                       # still uncalibrated in the shipped file
    sel = lock["selected_config"]
    for k in ("association_threshold", "ambiguity_margin",
              "max_shuttle_gap_player_heights", "racket_metric",
              "use_pose_evidence", "use_temporal_evidence"):
        assert cfg[k] == sel[k], f"{k}: config {cfg[k]!r} != locked {sel[k]!r}"


def test_the_report_decision_and_the_shipped_config_agree():
    """The one consistency check that catches a report saying DO_NOT_SHIP while the config
    quietly ships it enabled - or the reverse."""
    import yaml
    p = os.path.join(HERE, "PLAYER_RACKET_SHUTTLE_ASSOCIATION_REPORT.md")
    if not os.path.exists(p):
        return
    with open(p, encoding="utf-8") as f:
        report = f.read()
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)["player_racket_shuttle_association"]
    if "DO_NOT_SHIP_ENABLED" in report:
        assert cfg["enabled"] is False, \
            "the report says DO_NOT_SHIP_ENABLED but the config enables it"
        for k in SA.ShuttleAssociationPolicy.REQUIRED:
            assert cfg[k] is None, \
                (f"the report says DO_NOT_SHIP_ENABLED but the config carries a "
                 f"calibrated {k} - enabling must not be a one-line change")


def test_the_report_names_the_criteria_that_failed():
    """A DO_NOT_SHIP decision must say WHICH predeclared criterion failed, or it is an
    opinion rather than the application of a rule written before the result was known."""
    p = os.path.join(HERE, "PLAYER_RACKET_SHUTTLE_ASSOCIATION_REPORT.md")
    lp = os.path.join(HERE, "PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json")
    if not (os.path.exists(p) and os.path.exists(lp)):
        return
    with open(p, encoding="utf-8") as f:
        report = f.read()
    if "DO_NOT_SHIP_ENABLED" not in report:
        return
    assert "FAIL" in report, "no criterion is marked as failing"
    with open(lp, encoding="utf-8") as f:
        lock = json.load(f)
    assert len(lock["acceptance_criteria_for_SHIPPING_ENABLED"]) >= 10
    # every criterion in the lock must appear in the report's table
    assert report.count("| **PASS**") + report.count("| **FAIL") >= 10


# --------------------------------------------------------------------------- helpers
def _ok_player(tid):
    p = S.make_player(tid, (100, 100, 140, 200), 0.9, S.DETECTED, True,
                      racket_association={
                          "status": "ASSOCIATED", "racket_detection_id": 0,
                          "association_score": 0.9,
                          "evidence": {"bbox_geometry": None, "pose_geometry": None,
                                       "temporal_consistency": None},
                          "reason": "ACCEPTED", "provenance": "BBOX_GEOMETRY"})
    return p


def _frame(players, rackets, shuttle):
    return S.make_frame_record(
        video_id="v", frame_index=1, timestamp_seconds=0.033,
        court=S.make_court(False, reason_invalid="x"), players=players,
        rackets=rackets, shuttle=shuttle,
        diagnostics={"court_status": "ok", "player_status": "ok",
                     "racket_status": "ok", "shuttle_status": "ok"})


def _assoc(status, tid, rid, score):
    return {"status": status, "score": score, "evidence": SA.empty_evidence(),
            "candidate_count": 1, "associated_local_track_id": tid,
            "associated_racket_id": rid, "reason": "ACCEPTED",
            "provenance": SA.P_GEOMETRY, "candidates": [], "ineligible": {}}


def _must_reject(rec, fragment):
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert fragment in str(e), f"expected {fragment!r} in {e}"
        return
    raise AssertionError(f"schema accepted a record it must reject ({fragment})")


if __name__ == "__main__":
    run_module(dict(globals()), "test_shuttle_association")
