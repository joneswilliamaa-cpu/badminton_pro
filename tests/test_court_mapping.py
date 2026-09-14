"""
Court mapping, validity gating and the player filter.

The gating tests matter more than the arithmetic ones. "Do not generate fake
coordinates" is a correctness property, not a preference: a null court position tells a
downstream consumer to skip the frame, whereas a plausible-looking wrong coordinate
silently corrupts every metre-based statistic built on top of it.
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import court_dataset_full as CF
from player_tracking.config import load_config
from player_tracking.court_mapper import (CourtFrame, court_half, court_polygon_m,
                                          inside_court)
from player_tracking.player_filter import PlayerFilter, is_player
from player_tracking.schemas import TrackState


def synthetic_court_frame(valid=True, residual=0.05):
    """A homography built from the real template projected by a plausible camera."""
    img_pts = np.array([[300, 250], [980, 250], [1180, 660], [100, 660]], np.float64)
    court_pts = np.array([[0, 0], [CF.COURT_WIDTH_M, 0],
                          [CF.COURT_WIDTH_M, CF.COURT_LENGTH_M],
                          [0, CF.COURT_LENGTH_M]], np.float64)
    Hc = cv2.getPerspectiveTransform(court_pts.astype(np.float32),
                                     img_pts.astype(np.float32))
    Hi = np.linalg.inv(Hc)
    return CourtFrame(valid, residual, 24, 0.9, Hi, Hc)


def test_corners_map_to_template_corners():
    cf = synthetic_court_frame()
    got = cf.image_to_court((300, 250))
    assert got is not None
    assert abs(got[0]) < 1e-3 and abs(got[1]) < 1e-3, got
    got = cf.image_to_court((1180, 660))
    assert abs(got[0] - CF.COURT_WIDTH_M) < 1e-3
    assert abs(got[1] - CF.COURT_LENGTH_M) < 1e-3


def test_invalid_court_returns_none_not_a_guess():
    cf = synthetic_court_frame(valid=False)
    assert cf.image_to_court((640, 400)) is None, \
        "an invalid court must yield null, never a fabricated coordinate"


def test_court_frame_serialises_without_numpy():
    import json
    d = synthetic_court_frame().to_dict()
    json.dumps(d)
    assert set(d) >= {"valid", "confidence", "fit_residual_m", "n_points"}


def test_inside_court_margin_behaviour():
    m = 1.5
    assert inside_court((3.0, 6.0), m)                       # mid court
    assert inside_court((-1.0, 6.0), m)                      # lunge past the sideline
    assert not inside_court((-5.0, 6.0), m)                  # umpire chair
    assert not inside_court((3.0, 20.0), m)                  # behind the stands
    assert inside_court((CF.COURT_WIDTH_M + 1.0, 6.0), m)


def test_court_half_uses_the_net_not_the_image():
    assert court_half((3.0, 1.0)) == "far"
    assert court_half((3.0, 12.0)) == "near"
    assert court_half(None) is None


def test_court_polygon_has_four_corners():
    p = court_polygon_m(1.0)
    assert p.shape == (4, 2)
    assert p[:, 0].min() == -1.0


# ---------------------------------------------------------------- player filter
class FakeTrack:
    def __init__(self, court_xy, history_len=5):
        self.court_xy = court_xy
        self.court_history = [court_xy] * history_len if court_xy else []
        self.player_score = 0.0
        self.state = TrackState.CONFIRMED
        self.court_half = None
        self._is_player = False


def test_umpire_outside_court_never_becomes_a_player():
    pf = PlayerFilter(load_config())
    t = FakeTrack((-6.0, 6.0))
    for _ in range(200):
        pf.update([t], court_valid=True)
    assert not is_player(t), f"score {t.player_score:.2f} - umpire must stay filtered"


def test_on_court_person_promotes_to_player():
    pf = PlayerFilter(load_config())
    t = FakeTrack((3.0, 6.0))
    for _ in range(50):
        pf.update([t], court_valid=True)
    assert is_player(t)


def test_brief_excursion_does_not_demote_a_player():
    """A jump or a truncated box throws the foot point off court for a few frames."""
    pf = PlayerFilter(load_config())
    t = FakeTrack((3.0, 6.0))
    for _ in range(80):
        pf.update([t], court_valid=True)
    assert is_player(t)
    for _ in range(5):                       # airborne / bad box
        t.court_xy = (3.0, 25.0)
        t.court_history.append(t.court_xy)
        pf.update([t], court_valid=True)
    assert is_player(t), (f"5 bad frames must not demote a confirmed player "
                          f"(score {t.player_score:.2f})")


def test_sustained_departure_does_demote():
    pf = PlayerFilter(load_config())
    t = FakeTrack((3.0, 6.0))
    for _ in range(80):
        pf.update([t], court_valid=True)
    for _ in range(120):
        t.court_xy = (-8.0, 6.0)
        t.court_history.append(t.court_xy)
        pf.update([t], court_valid=True)
    assert not is_player(t), "a person who genuinely leaves the court should demote"


def test_invalid_court_holds_score_rather_than_decaying_it():
    pf = PlayerFilter(load_config())
    t = FakeTrack((3.0, 6.0))
    for _ in range(80):
        pf.update([t], court_valid=True)
    before = t.player_score
    for _ in range(60):
        pf.update([t], court_valid=False)
    assert t.player_score == before, \
        "no court evidence must not be treated as negative evidence"
    assert is_player(t)


if __name__ == "__main__":
    import _runner
    _runner.main(dict(globals()), "test_court_mapping")
