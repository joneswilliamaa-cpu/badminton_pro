"""
Tests for CONTACT PLAYER ASSOCIATION: the side emission, the chain, and the Viterbi decoder.

ADDITIVE ONLY. No existing assertion is modified or weakened.

WHAT THESE TESTS ARE FOR
    The association layer reaches 0.85 side accuracy by combining a weak per-contact cue with a
    strong sequence prior. Most of what can go wrong is silent:

      * a cue measured in COURT coordinates instead of image pixels - which scored 0.63 and
        looked plausible - so the sign convention and the measurement space are pinned here;
      * a decoder that inverts an entire rally because one spurious detection was inserted,
        which is exactly what strict alternation did and what the gap-dependent transition
        exists to prevent;
      * a missing feature voting as though it were a measured zero;
      * a fitted emission served under a different feature order than it was fitted on;
      * a confidence presented as a probability.

    Each of those has a test below, and each was a real failure during development rather than a
    hypothetical one.

NOTHING HERE LOADS A CORPUS OR A CHECKPOINT AT IMPORT TIME.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import numpy as np                                                       # noqa: E402
import pytest                                                            # noqa: E402

from src.contact import association as CA                                 # noqa: E402
from src.stroke.court_frame import KEYPOINT_NAMES, KP, CourtFrame         # noqa: E402

FPS = 30.0


# ============================================================== helpers
def a_court() -> CourtFrame:
    """A synthetic, axis-aligned court so image y maps monotonically to court y."""
    return CourtFrame("t", [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]],
                      net=None, width=100.0, height=100.0, source="test")


def a_pose(feet_xy, wrist_xy, bbox_h=40.0):
    """One pose row with usable feet and both wrists placed at `wrist_xy`."""
    kps = [[0.0, 0.0] for _ in KEYPOINT_NAMES]
    vis = [1.0] * len(KEYPOINT_NAMES)
    for name in ("left_ankle", "right_ankle"):
        if name in KP:
            kps[KP[name]] = [float(feet_xy[0]), float(feet_xy[1])]
    for name in ("left_wrist", "right_wrist"):
        kps[KP[name]] = [float(wrist_xy[0]), float(wrist_xy[1])]
    return {"keypoints_pixels": kps, "visibility": vis,
            "bbox": [feet_xy[0] - 10.0, feet_xy[1] - bbox_h, feet_xy[0] + 10.0,
                     feet_xy[1]],
            "player_index_in_frame": 0, "local_track_id": 0}


def two_players(top_wrist, bottom_wrist):
    """Top player near court y=20, bottom near y=80, with the given wrist positions."""
    a = a_pose((50.0, 20.0), top_wrist)
    b = a_pose((50.0, 80.0), bottom_wrist)
    b["player_index_in_frame"] = 1
    b["local_track_id"] = 1
    return [a, b]


def an_emission():
    """The declared unfitted fallback: normalised wrist margin only."""
    return CA.SideEmission.unfitted()


# ============================================================== 01 the measured constants
def test_01_alternation_rates_are_recorded_with_their_measurement():
    assert 0.99 < CA.ALTERNATION_RATE_ANNOTATED < 1.0
    assert 0.99 < CA.ALTERNATION_RATE_PREDICTED < 1.0
    # the predicted rate must not be silently reported as the annotated one
    assert CA.ALTERNATION_RATE_PREDICTED != CA.ALTERNATION_RATE_ANNOTATED
    for s in (CA.ALTERNATION_MEASURED_ON, CA.RALLY_GAP_MEASURED_ON,
              CA.TRANSITION_MEASURED_ON):
        assert isinstance(s, str) and len(s) > 40, "a constant without its measurement"


def test_02_rally_gap_sits_inside_the_measured_empty_band():
    """Within-rally gaps reach 4.867 s; across-rally gaps start at 10.367 s."""
    assert 4.867 < CA.RALLY_GAP_SECONDS < 10.367


def test_03_transition_table_is_well_formed():
    assert len(CA.TRANSITION_LOWER_EDGES) == len(CA.TRANSITION_P_SAME)
    assert len(CA.TRANSITION_SUPPORT) == len(CA.TRANSITION_P_SAME)
    assert list(CA.TRANSITION_LOWER_EDGES) == sorted(CA.TRANSITION_LOWER_EDGES)
    assert CA.TRANSITION_LOWER_EDGES[0] == 0, "gap 0 must be covered"
    for p in CA.TRANSITION_P_SAME:
        assert 0.0 < p < 1.0


def test_04_transition_is_u_shaped_with_its_minimum_in_the_alternating_regime():
    """
    Short gap -> one detection is spurious, so the pair shares a side.
    Long gap  -> a contact in between was missed, so the pair may share a side.
    The minimum is the genuine exchange regime.
    """
    ps = list(CA.TRANSITION_P_SAME)
    lo = ps.index(min(ps))
    assert 0 < lo < len(ps) - 1, "the minimum is at an end, so the table is not U-shaped"
    assert ps[0] > ps[lo], "a very short gap must be MORE likely to share a side"
    assert ps[-1] > ps[lo], "a very long gap must be MORE likely to share a side"
    assert 20 <= CA.TRANSITION_LOWER_EDGES[lo] <= 30


def test_05_p_same_covers_every_gap_and_is_clamped():
    for g in (0, 1, 5, 9, 11, 13, 17, 22, 27, 35, 45, 60, 500, 100000):
        p = CA.p_same_for_gap(g)
        assert CA.TRANSITION_CLAMP[0] <= p <= CA.TRANSITION_CLAMP[1]
    assert CA.p_same_for_gap(0) == CA.p_same_for_gap(9), "same bucket, different answer"
    assert CA.p_same_for_gap(22) < CA.p_same_for_gap(0)


# ============================================================== 06 side by rank
def test_06_sides_are_assigned_by_rank_not_by_a_net_threshold():
    """
    Ranking is immune to a homography that is slightly off. Both players are deliberately
    placed on the SAME side of the midline here; ranking must still separate them.
    """
    court = a_court()
    rows = [a_pose((50.0, 30.0), (50.0, 10.0)), a_pose((50.0, 40.0), (50.0, 20.0))]
    got = CA.sides_by_rank(court, {5: rows}, 5)
    assert set(got) == {"top", "bottom"}
    assert got["top"] is rows[0], "the smaller court y must be top"
    assert got["bottom"] is rows[1]


def test_07_a_single_pose_row_falls_back_to_the_net_threshold():
    court = a_court()
    got = CA.sides_by_rank(court, {1: [a_pose((50.0, 10.0), (50.0, 5.0))]}, 1)
    assert list(got) == ["top"]
    got = CA.sides_by_rank(court, {1: [a_pose((50.0, 90.0), (50.0, 85.0))]}, 1)
    assert list(got) == ["bottom"]


def test_08_no_usable_pose_yields_no_candidates_rather_than_a_guess():
    court = a_court()
    assert CA.sides_by_rank(court, {}, 1) == {}
    assert CA.sides_by_rank(court, {1: [{"keypoints_pixels": None}]}, 1) == {}


# ============================================================== 09 the per-contact cue
def test_09_positive_margin_favours_the_top_player():
    """The sign convention the whole decoder rests on."""
    court = a_court()
    shuttle = {10: {"x": 50.0, "y": 18.0}}
    rows = two_players(top_wrist=(50.0, 19.0), bottom_wrist=(50.0, 79.0))
    v = CA.contact_side_features(court, {10: rows}, shuttle, 10)["values"]
    assert v["wrist_margin_px"] > 0, "shuttle at the TOP wrist must score positive"

    shuttle = {10: {"x": 50.0, "y": 79.0}}
    v = CA.contact_side_features(court, {10: rows}, shuttle, 10)["values"]
    assert v["wrist_margin_px"] < 0, "shuttle at the BOTTOM wrist must score negative"


def test_10_the_cue_is_measured_in_image_pixels_and_says_so():
    court = a_court()
    out = CA.contact_side_features(
        court, {10: two_players((50.0, 19.0), (50.0, 79.0))},
        {10: {"x": 50.0, "y": 18.0}}, 10)
    assert out["distance_space"] == "image_pixels"
    assert set(out["wrist_distance_px"]) == {"top", "bottom"}


def test_11_the_shuttle_may_come_from_a_neighbouring_frame_and_that_is_bounded():
    """A one-frame detector dropout must not cost the association, but a distant frame must."""
    court = a_court()
    rows = two_players((50.0, 19.0), (50.0, 79.0))
    poses = {f: rows for f in range(0, 40)}
    near = CA.contact_side_features(court, poses, {12: {"x": 50.0, "y": 18.0}}, 10,
                                    search=2)
    assert math.isfinite(near["values"]["wrist_margin_px"])
    far = CA.contact_side_features(court, poses, {30: {"x": 50.0, "y": 18.0}}, 10,
                                   search=2)
    assert not math.isfinite(far["values"]["wrist_margin_px"])


def test_12_missing_evidence_is_nan_not_zero():
    """Zero is a real, confident value on a signed feature. Absence must be distinguishable."""
    court = a_court()
    v = CA.contact_side_features(court, {}, {}, 10)["values"]
    assert all(math.isnan(x) for x in v.values()), \
        "an absent cue was reported as a measured value"


def test_13_only_one_player_visible_yields_no_margin():
    court = a_court()
    v = CA.contact_side_features(court, {10: [a_pose((50.0, 20.0), (50.0, 19.0))]},
                                 {10: {"x": 50.0, "y": 18.0}}, 10)["values"]
    assert math.isnan(v["wrist_margin_px"]), "a margin needs two players to be a margin"


# ============================================================== 14 the emission
def test_14_emission_refuses_a_wrong_feature_order():
    with pytest.raises(CA.AssociationError, match="feature order"):
        CA.SideEmission(np.zeros(CA.N_FEATURES + 1), np.zeros(CA.N_FEATURES),
                        np.ones(CA.N_FEATURES), list(CA.FEATURE_NAMES)[::-1])


def test_15_emission_refuses_a_wrong_weight_count():
    with pytest.raises(CA.AssociationError, match="weights"):
        CA.SideEmission(np.zeros(CA.N_FEATURES), np.zeros(CA.N_FEATURES),
                        np.ones(CA.N_FEATURES))


def test_16_a_missing_feature_abstains_rather_than_voting():
    """After standardisation, 0 IS the training mean, so a missing channel must land there."""
    em = CA.SideEmission(np.ones(CA.N_FEATURES + 1), np.full(CA.N_FEATURES, 5.0),
                         np.full(CA.N_FEATURES, 2.0))
    rows = [{"values": {k: float("nan") for k in CA.FEATURE_NAMES},
             "shuttle_image_y": float("nan"), "shuttle_court_y": float("nan")}]
    Xs, mask = em.design(rows, [(float("nan"), float("nan"))])
    assert not mask.any()
    assert np.allclose(Xs, 0.0), "a missing feature did not abstain"


def test_17_the_unfitted_fallback_declares_itself_unfitted():
    em = CA.SideEmission.unfitted()
    assert em.provenance.get("fitted") is False
    assert "unfitted" in em.provenance.get("note", "").lower()


def test_18_emission_round_trips_through_disk_with_its_provenance():
    em = CA.SideEmission(np.arange(CA.N_FEATURES + 1, dtype=float),
                         np.zeros(CA.N_FEATURES), np.ones(CA.N_FEATURES),
                         CA.FEATURE_NAMES, {"fitted": True, "leave_one_video_out": {"x": 1}})
    with tempfile.TemporaryDirectory() as d:
        p = em.save(os.path.join(d, "e.json"))
        back = CA.SideEmission.load(p)
        assert np.allclose(back.w, em.w)
        assert back.feature_names == em.feature_names
        assert back.provenance["fitted"] is True
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
        assert doc["positive_class"] == "top"
        assert doc["calibrated_probability"] is False


def test_19_loading_a_missing_emission_names_the_command_that_creates_it():
    with pytest.raises(CA.AssociationError, match="fit_association"):
        CA.SideEmission.load(os.path.join(tempfile.gettempdir(), "definitely_absent.json"))


# ============================================================== 20 chains
def test_20_chains_split_on_the_declared_gap_and_not_before():
    within = int(CA.RALLY_GAP_SECONDS * FPS) - 1
    beyond = int(CA.RALLY_GAP_SECONDS * FPS) + 2
    assert len(CA.build_chains([0, within], FPS)) == 1
    assert len(CA.build_chains([0, beyond], FPS)) == 2


def test_21_chains_are_frame_ordered_even_when_the_input_is_not():
    ch = CA.build_chains([300, 0, 100, 5000], FPS)
    frames = [[300, 0, 100, 5000][i] for c in ch for i in c]
    assert frames == sorted(frames)


def test_22_empty_input_yields_no_chains():
    assert CA.build_chains([], FPS) == []


# ============================================================== 23 the decoders
def test_23_strict_alternation_decodes_a_clean_rally():
    z = [3.0, -3.0, 3.0, -3.0]
    d = CA.decode_chain_alternating(z)
    assert d["sides"] == ["top", "bottom", "top", "bottom"]
    assert d["decoder"] == "strict_alternation"
    assert d["agreement"] == 1.0


def test_24_viterbi_decodes_the_same_clean_rally_with_no_same_side_steps():
    z = [3.0, -3.0, 3.0, -3.0]
    gaps = [0, 25, 25, 25]
    d = CA.decode_chain_viterbi(z, gaps)
    assert d["sides"] == ["top", "bottom", "top", "bottom"]
    assert d["same_side_steps"] == 0
    assert all(0.5 <= p <= 1.0 for p in d["posteriors"])


def test_25_viterbi_absorbs_an_INSERTION_where_strict_alternation_inverts_the_rally():
    """
    THE REASON THIS DECODER EXISTS. A spurious event 4 frames after a real one must not flip
    the side of every contact after it. Measured cause of the 0.82 -> 0.85 gain.
    """
    # four genuine contacts, then a spurious detection 4 frames after the fourth, then two
    # more genuine ones. The insertion sits after the longer half, so strict alternation locks
    # its phase to the head and is forced to invert the tail.
    #       t     b      t     b     SPURIOUS  t     b
    z = [3.0, -3.0, 3.0, -3.0, 0.0, 3.0, -3.0]
    gaps = [0, 25, 25, 25, 4, 21, 25]
    truth = ["top", "bottom", "top", "bottom", None, "top", "bottom"]

    vit = CA.decode_chain_viterbi(z, gaps)
    alt = CA.decode_chain_alternating(z)

    assert vit["same_side_steps"] == 1, "the Viterbi did not absorb the insertion"
    vit_ok = sum(1 for g, t in zip(vit["sides"], truth) if t and g == t)
    alt_ok = sum(1 for g, t in zip(alt["sides"], truth) if t and g == t)
    assert vit_ok == 6, f"Viterbi got {vit_ok} of 6 genuine contacts right"
    assert alt_ok == 4, f"fixture no longer distinguishes the decoders (alt got {alt_ok})"
    # specifically, the tail: strict alternation inverts everything after the insertion
    assert vit["sides"][5] == "top" and vit["sides"][6] == "bottom"
    assert alt["sides"][5] == "bottom" and alt["sides"][6] == "top"


def test_26_a_long_gap_permits_a_same_side_step_because_a_contact_was_missed():
    z = [3.0, 3.0]
    far = CA.decode_chain_viterbi(z, [0, 60])
    near = CA.decode_chain_viterbi(z, [0, 25])
    assert far["same_side_steps"] == 1, "a 2 s gap must allow a missed contact between"
    assert near["same_side_steps"] == 0, "a normal exchange gap must force alternation"


def test_27_the_sequence_prior_overrides_a_single_wrong_cue():
    """One bad per-contact cue in an otherwise consistent rally must be corrected."""
    z = [4.0, -4.0, -0.5, -4.0, 4.0, -4.0]     # element 2 should be top, cue says bottom
    gaps = [0, 25, 25, 25, 25, 25]
    d = CA.decode_chain_viterbi(z, gaps)
    assert d["sides"][2] == "top", "the prior failed to override a weak wrong cue"


def test_28_decoder_dispatch_and_an_unknown_decoder_is_refused():
    z, gaps = [1.0, -1.0], [0, 25]
    assert CA.decode_chain(z, gaps, "viterbi")["decoder"] == "viterbi_gap_transition"
    assert CA.decode_chain(z, gaps, "alternating")["decoder"] == "strict_alternation"
    # no gaps means the Viterbi has no transition to use, so it must fall back, not guess
    assert CA.decode_chain(z, None, "viterbi")["decoder"] == "strict_alternation"
    with pytest.raises(CA.AssociationError, match="unknown decoder"):
        CA.decode_chain(z, gaps, "montecarlo")


def test_29_empty_and_single_contact_chains_are_handled():
    assert CA.decode_chain_viterbi([], [])["sides"] == []
    one = CA.decode_chain_viterbi([2.0], [0])
    assert one["sides"] == ["top"] and one["contacts"] == 1
    neg = CA.decode_chain_viterbi([-2.0], [0])
    assert neg["sides"] == ["bottom"]


def test_30_zero_evidence_still_produces_a_decision_and_admits_it_is_arbitrary():
    d = CA.decode_chain_viterbi([0.0, 0.0, 0.0], [0, 25, 25])
    assert d["sides"] in (["top", "bottom", "top"], ["bottom", "top", "bottom"])
    assert d["agreement"] is None, "agreement over no usable cues must be None, not 1.0"


# ============================================================== 31 the oscillation cue
def test_31_oscillation_is_centred_on_the_chain_and_negated_toward_top():
    """Larger image y is nearer the camera, i.e. the bottom half, so it must score negative."""
    rows = [{"shuttle_image_y": 10.0, "shuttle_court_y": 0.1},
            {"shuttle_image_y": 90.0, "shuttle_court_y": 0.9},
            {"shuttle_image_y": 12.0, "shuttle_court_y": 0.12},
            {"shuttle_image_y": 88.0, "shuttle_court_y": 0.88}]
    osc = CA._chain_oscillation(rows)
    assert osc[0][0] > 0 and osc[2][0] > 0, "high in frame must favour top"
    assert osc[1][0] < 0 and osc[3][0] < 0, "low in frame must favour bottom"
    assert abs(sum(o[0] for o in osc)) < 2.0, "not centred on the chain"


def test_32_oscillation_needs_two_usable_points():
    osc = CA._chain_oscillation([{"shuttle_image_y": float("nan"),
                                  "shuttle_court_y": float("nan")}])
    assert all(math.isnan(v) for v in osc[0])


# ============================================================== 33 the full pass
def test_33_associate_sides_assigns_every_event_and_publishes_its_accounting():
    court = a_court()
    frames = [100, 125, 150, 175]
    rows = two_players((50.0, 19.0), (50.0, 79.0))
    poses = {f: rows for f in range(80, 200)}
    # shuttle alternates between the two wrists, so the truth is top, bottom, top, bottom
    shuttle = {}
    for i, f in enumerate(frames):
        shuttle[f] = {"x": 50.0, "y": 18.0 if i % 2 == 0 else 80.0}
    events = [{"frame": f} for f in frames]

    out = CA.associate_sides(events, court, poses, shuttle, an_emission(), FPS)
    assert out["assigned"] == 4
    assert out["chain_count"] == 1
    assert out["decoder"] == "viterbi"
    assert out["confidence_calibrated"] is False
    assert set(out["feature_missing_rate"]) == set(CA.FEATURE_NAMES)
    sides = [e["side"] for e in events]
    assert sides == ["top", "bottom", "top", "bottom"], sides
    for e in events:
        assert e["association_method"].startswith("chain_")
        assert "side_log_odds" in e and "side_features" in e


def test_34_associate_sides_on_no_events_is_a_no_op_that_still_reports():
    out = CA.associate_sides([], a_court(), {}, {}, an_emission(), FPS)
    assert out["assigned"] == 0 and out["chains"] == []


def test_35_two_rallies_are_decoded_independently():
    court = a_court()
    gap = int(CA.RALLY_GAP_SECONDS * FPS) + 60
    frames = [100, 125, 100 + gap, 125 + gap]
    rows = two_players((50.0, 19.0), (50.0, 79.0))
    poses = {f: rows for f in range(80, 100 + gap + 200)}
    shuttle = {frames[0]: {"x": 50.0, "y": 18.0}, frames[1]: {"x": 50.0, "y": 80.0},
               frames[2]: {"x": 50.0, "y": 80.0}, frames[3]: {"x": 50.0, "y": 18.0}}
    events = [{"frame": f} for f in frames]
    out = CA.associate_sides(events, court, poses, shuttle, an_emission(), FPS)
    assert out["chain_count"] == 2
    # the second rally starts on the other side; an independent decode must find that
    assert events[0]["side"] == "top" and events[2]["side"] == "bottom"


def test_36_association_never_invents_a_player_id():
    court = a_court()
    rows = two_players((50.0, 19.0), (50.0, 79.0))
    events = [{"frame": 100}]
    CA.associate_sides(events, court, {100: rows}, {100: {"x": 50.0, "y": 18.0}},
                       an_emission(), FPS)
    assert events[0].get("player_id") is None, "a pose row was renamed a person"
    assert events[0]["player_index"] in (0, 1)
    assert events[0]["pose_on_assigned_side"] is True
