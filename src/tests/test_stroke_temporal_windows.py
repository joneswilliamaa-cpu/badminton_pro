"""
Temporal window construction and the feature contract (Phases 4 and 5).

THE TEST THAT MATTERS MOST
    `test_online_window_never_reads_a_frame_after_the_contact`. If that ever fails, a model
    advertised as real-time is reading the future, and every causal number in the reports
    becomes false.
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke import feature_builder as FB
from src.stroke.court_frame import (KEYPOINT_NAMES, KP, CourtFrame,
                                    CourtGeometryError, associate_hitter,
                                    pose_feet_image, side_from_notes)

# A synthetic court: a clean trapezoid so the homography is well conditioned, with a net
# line across the middle. Synthetic on purpose - these tests must not depend on a corpus
# file being present.
QUAD = [[400.0, 300.0], [880.0, 300.0], [980.0, 660.0], [300.0, 660.0]]
NET = {"left_base": [350.0, 480.0], "right_base": [930.0, 480.0]}


def court():
    return CourtFrame("synthetic", QUAD, net=NET, width=1280, height=720)


def pose_at(x: float, y: float, h: float = 120.0, vis: float = 0.9) -> dict:
    """A full 17-keypoint pose whose ankles sit at (x, y)."""
    kps = []
    for name in KEYPOINT_NAMES:
        if "ankle" in name:
            kps.append([x + (3 if name.startswith("left") else -3), y])
        elif "knee" in name:
            kps.append([x, y - h * 0.25])
        elif "hip" in name:
            kps.append([x, y - h * 0.5])
        elif "wrist" in name:
            kps.append([x + 20, y - h * 0.8])
        elif "elbow" in name:
            kps.append([x + 12, y - h * 0.7])
        elif "shoulder" in name:
            kps.append([x, y - h * 0.8])
        else:
            kps.append([x, y - h])
    return {"bbox": [x - 25, y - h, x + 25, y],
            "keypoints_pixels": kps,
            "visibility": [vis] * len(KEYPOINT_NAMES),
            "player_index_in_frame": 0}


# ============================================================ geometry
def test_court_corners_map_to_the_unit_rectangle():
    c = court()
    for pt, want in zip(QUAD, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        got = c.to_court(*pt)
        assert abs(got[0] - want[0]) < 1e-6
        assert abs(got[1] - want[1]) < 1e-6


def test_positions_outside_the_court_are_not_clipped():
    """A player behind the baseline is a real position; clipping would move him on court."""
    c = court()
    x, y = c.to_court(300.0, 700.0)
    assert y > 1.0 or x < 0.0


def test_a_degenerate_quad_is_refused():
    with pytest.raises(CourtGeometryError):
        CourtFrame("bad", [[0, 0], [0, 0], [0, 0], [0, 0]])


def test_net_line_is_measured_from_the_annotation_not_assumed():
    c = court()
    assert 0.0 < c.net_y < 1.0
    # top half is above the net line, bottom half below
    assert c.side_of(c.net_y - 0.2) == "top"
    assert c.side_of(c.net_y + 0.2) == "bottom"
    assert c.side_of(float("nan")) is None


def test_signed_net_distance_is_negative_on_the_top_half():
    c = court()
    assert c.signed_net_distance(c.net_y - 0.1) < 0
    assert c.signed_net_distance(c.net_y + 0.1) > 0


# ============================================================ association
def test_side_is_parsed_only_from_a_side_note():
    assert side_from_notes("side=top") == "top"
    assert side_from_notes("side=bottom") == "bottom"
    assert side_from_notes("BLOCK, PUSH, PRESS and NET_KILL are explicitly NOT ...") is None
    assert side_from_notes(None) is None
    assert side_from_notes("side=middle") is None


def test_feet_come_from_ankles_before_the_bbox():
    p = pose_at(640.0, 600.0)
    feet = pose_feet_image(p)
    assert feet is not None
    assert abs(feet[1] - 600.0) < 1e-6


def test_hitter_is_the_pose_on_the_annotated_side():
    c = court()
    top = pose_at(640.0, 380.0)
    bottom = pose_at(640.0, 640.0)
    v = associate_hitter([top, bottom], "top", c)
    assert v["status"] == "ASSOCIATED"
    assert v["hitter"] is top
    assert v["opponent"] is bottom
    v2 = associate_hitter([top, bottom], "bottom", c)
    assert v2["hitter"] is bottom


def test_association_refuses_rather_than_picking_index_zero():
    c = court()
    a = pose_at(600.0, 620.0)
    b = pose_at(700.0, 640.0)
    v = associate_hitter([a, b], "top", c)
    assert v["hitter"] is None
    assert v["status"] == "NO_CANDIDATE_ON_SIDE"

    v2 = associate_hitter([a, b], None, c)
    assert v2["status"] == "UNKNOWN_SIDE"
    assert v2["hitter"] is None

    v3 = associate_hitter([], "top", c)
    assert v3["status"] == "NO_POSE"


def test_both_players_on_one_side_is_ambiguous_not_resolved():
    c = court()
    v = associate_hitter([pose_at(600.0, 380.0), pose_at(700.0, 390.0)], "top", c)
    assert v["status"] == "AMBIGUOUS_SAME_SIDE"
    assert v["hitter"] is None


# ============================================================ windows
def test_offline_window_is_centred_on_the_contact():
    f = FB.window_frames(1000, FB.MODE_OFFLINE, 15, 15)
    assert len(f) == 31
    assert f[0] == 985 and f[-1] == 1015
    assert f[len(f) // 2] == 1000


def test_online_window_ends_on_the_contact():
    f = FB.window_frames(1000, FB.MODE_ONLINE, online_pre=30)
    assert len(f) == 31
    assert f[-1] == 1000
    assert max(f) == 1000


def test_online_window_never_reads_a_frame_after_the_contact():
    """The load-bearing causality guarantee for the real-time model."""
    for anchor in (0, 5, 100, 99999):
        for f in FB.window_frames(anchor, FB.MODE_ONLINE, online_pre=30):
            assert f <= anchor


def test_offline_window_does_read_the_future_and_says_so():
    s_off = FB.schema_dict(FB.MODE_OFFLINE)
    s_on = FB.schema_dict(FB.MODE_ONLINE)
    assert s_off["uses_future_frames"] is True
    assert s_on["uses_future_frames"] is False
    assert s_on["post_frames"] == 0


def test_unknown_window_mode_is_refused():
    with pytest.raises(FB.FeatureBuildError):
        FB.window_frames(100, "sometime_maybe")


# ============================================================ feature schema
def test_schema_names_are_unique_and_match_the_count():
    assert len(FB.FEATURE_NAMES) == FB.FEATURE_COUNT
    assert len(set(FB.FEATURE_NAMES)) == FB.FEATURE_COUNT
    assert FB.FEATURE_COUNT > 0


def test_every_pose_keypoint_appears_with_x_y_and_visibility():
    for n in KEYPOINT_NAMES:
        assert f"pose.{n}.x_rel" in FB.FEATURE_INDEX
        assert f"pose.{n}.y_rel" in FB.FEATURE_INDEX
        assert f"pose.{n}.visibility" in FB.FEATURE_INDEX


def test_every_phase5_feature_group_is_present():
    """Phase 5 names player, pose, shuttle, interaction and court features."""
    groups = FB.FEATURE_GROUPS
    for g in ("pose_shape", "pose_visibility", "player", "joints", "shuttle",
              "interaction", "opponent", "context"):
        assert groups[g], f"{g} is empty"
    # the specific quantities Phase 5 asks for
    for name in ("player.court_x", "player.court_y", "player.bbox_w_norm",
                 "player.bbox_h_norm", "player.velocity" .replace("velocity", "speed"),
                 "player.accel", "shuttle.court_x", "shuttle.court_y", "shuttle.speed",
                 "shuttle.accel", "shuttle.dir_sin", "shuttle.dir_cos",
                 "joint.left_wrist.court_x", "joint.right_elbow.court_y",
                 "joint.left_shoulder.court_x", "joint.left_wrist.speed",
                 "interaction.shuttle_to_nearest_wrist",
                 "interaction.shuttle_to_player_feet"):
        assert name in FB.FEATURE_INDEX, name


def test_racket_features_are_absent_and_the_reason_is_recorded():
    assert not [n for n in FB.FEATURE_NAMES if "racket" in n]
    assert FB.RACKET_STATUS["racket_features_present"] is False
    assert "no racket annotation family" in FB.RACKET_STATUS["reason"]
    assert "wrist" in FB.RACKET_STATUS["proxy_used"]


# ============================================================ building a window
def _evidence(anchor: int, frames: int = 40, shuttle: bool = True):
    poses, shut = {}, {}
    for i in range(anchor - frames, anchor + frames + 1):
        t = i - anchor
        poses[i] = [pose_at(640.0 + t * 1.5, 380.0), pose_at(640.0 - t * 1.5, 640.0)]
        if shuttle:
            shut[i] = {"x": 640.0 + t * 4.0, "y": 500.0 - abs(t) * 2.0}
    return poses, shut


def test_a_window_has_the_declared_shape_and_is_finite():
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_OFFLINE, 15, 15)
    poses, shut = _evidence(1000)
    out = b.build(1000, "top", poses, shut)
    assert out["status"] == "OK"
    X = out["features"]
    assert X.shape == (31, FB.FEATURE_COUNT)
    assert X.dtype == np.float32
    assert np.all(np.isfinite(X))


def test_the_contact_frame_flag_marks_the_anchor_exactly_once():
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_OFFLINE, 15, 15)
    poses, shut = _evidence(1000)
    X = b.build(1000, "top", poses, shut)["features"]
    col = X[:, FB.FEATURE_INDEX["context.is_contact_frame"]]
    assert col.sum() == 1.0
    assert int(np.argmax(col)) == 15


def test_missing_shuttle_is_masked_and_never_imputed():
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_OFFLINE, 15, 15)
    poses, _ = _evidence(1000, shuttle=False)
    out = b.build(1000, "top", poses, {})
    X = out["features"]
    assert out["shuttle_frames"] == 0
    assert np.all(X[:, FB.FEATURE_INDEX["shuttle.present"]] == 0.0)
    for k in ("shuttle.court_x", "shuttle.court_y", "shuttle.speed"):
        assert np.all(X[:, FB.FEATURE_INDEX[k]] == 0.0)


def test_present_flags_are_one_when_evidence_exists():
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_OFFLINE, 15, 15)
    poses, shut = _evidence(1000)
    X = b.build(1000, "top", poses, shut)["features"]
    assert X[:, FB.FEATURE_INDEX["shuttle.present"]].mean() > 0.9
    assert X[:, FB.FEATURE_INDEX["player.present"]].mean() > 0.9
    assert X[:, FB.FEATURE_INDEX["opponent.present"]].mean() > 0.9


def test_an_unassociated_hitter_yields_no_window_rather_than_a_guess():
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_OFFLINE, 15, 15)
    poses, shut = _evidence(1000)
    out = b.build(1000, None, poses, shut)
    assert out["features"] is None
    assert out["status"] == "REJECTED"
    assert "HITTER_NOT_ASSOCIATED" in out["reject_reason"]


def test_online_builder_uses_only_backward_differences():
    """
    A causal builder must produce the same window whether or not future frames exist in the
    evidence dict, because it may not read them.
    """
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_ONLINE, online_pre=30)
    poses, shut = _evidence(1000, frames=60)
    full = b.build(1000, "top", poses, shut)["features"]
    trimmed_p = {k: v for k, v in poses.items() if k <= 1000}
    trimmed_s = {k: v for k, v in shut.items() if k <= 1000}
    causal = b.build(1000, "top", trimmed_p, trimmed_s)["features"]
    assert np.allclose(full, causal)


def test_offline_builder_does_depend_on_future_frames():
    """The contrapositive: if this passed too, `offline` would be mislabelled."""
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_OFFLINE, 15, 15)
    poses, shut = _evidence(1000, frames=60)
    full = b.build(1000, "top", poses, shut)["features"]
    trimmed_p = {k: v for k, v in poses.items() if k <= 1000}
    trimmed_s = {k: v for k, v in shut.items() if k <= 1000}
    truncated = b.build(1000, "top", trimmed_p, trimmed_s)["features"]
    assert not np.allclose(full, truncated)


def test_pose_features_are_bbox_relative_so_scale_does_not_change_them():
    """A player twice the size on screen must produce the same pose SHAPE."""
    c = court()
    b = FB.WindowBuilder(c, 30.0, FB.MODE_OFFLINE, 2, 2)
    small = {1000 + i: [pose_at(640.0, 380.0, 80.0), pose_at(640.0, 640.0)]
             for i in range(-4, 5)}
    big = {1000 + i: [pose_at(640.0, 380.0, 160.0), pose_at(640.0, 640.0)]
           for i in range(-4, 5)}
    xs = b.build(1000, "top", small, {})["features"]
    xb = b.build(1000, "top", big, {})["features"]
    idx = [FB.FEATURE_INDEX[f"pose.{n}.{a}"]
           for n in KEYPOINT_NAMES for a in ("x_rel", "y_rel")]
    assert np.allclose(xs[:, idx], xb[:, idx], atol=1e-5)


def test_schema_dict_reports_the_total_dimension_consistently():
    for mode in FB.WINDOW_MODES:
        s = FB.schema_dict(mode)
        assert s["total_dimensions"] == s["window_length_frames"] * FB.FEATURE_COUNT
        assert len(s["feature_names"]) == FB.FEATURE_COUNT


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "stroke_temporal_windows")
