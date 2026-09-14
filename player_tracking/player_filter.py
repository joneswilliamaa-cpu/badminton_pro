"""
Deciding which tracks are PLAYERS, using temporal evidence rather than a per-frame test.

The problem
    A broadcast frame contains far more people than players: umpire, service judge, line
    judges, coaches, ball kids, photographers, the front rows of the crowd. On this
    footage the detector finds them all, correctly — they ARE people. Only court
    geometry separates them, because only players stand on the court.

Why a per-frame "is the foot inside the court?" test is wrong
    It fails on exactly the moments that matter. A player who jumps for a smash has feet
    metres above the floor, and the homography maps their bottom-of-box far past the
    baseline. A player partially occluded at the net gets a truncated box whose bottom
    edge is at their waist. A player lunging wide has one foot outside the sideline. All
    three would be demoted mid-rally by an instantaneous test, and a demoted track that
    re-promotes is an ID switch waiting to happen.

The rule used instead
    Each track carries a `player_score` in [0,1] updated as an exponential moving
    average of the per-frame in-court test. Promotion and demotion use SEPARATE
    thresholds (hysteresis), so a track must accumulate sustained evidence to become a
    player and sustained counter-evidence to stop being one. A jump or a bad box moves
    the score by one EMA step and changes nothing.

    An umpire sits still outside the court for the whole clip, so their score converges
    near 0 and stays there. A player converges near 1 and survives brief excursions.
"""
from __future__ import annotations

from .court_mapper import court_half, inside_court
from .schemas import TrackState


class PlayerFilter:
    def __init__(self, cfg):
        self.cfg = cfg["player_filter"]

    def update(self, tracks, court_valid: bool):
        """
        Update player_score for every track. Returns the list judged to be players.

        When the court is invalid the scores are HELD, not reset and not decayed: an
        untrustworthy homography is an absence of evidence, and decaying on it would
        slowly demote real players through a stretch of rejected frames.
        """
        alpha = self.cfg["ema_alpha"]
        margin = self.cfg["court_margin_m"]
        promote = self.cfg["promote_threshold"]
        demote = self.cfg["demote_threshold"]

        players = []
        for t in tracks:
            if court_valid:
                observed = 1.0 if inside_court(t.court_xy, margin) else 0.0
                # a track that has never had a court fix starts from the observation
                # rather than from 0, so a player entering mid-clip promotes promptly
                if not t.court_history[:-1]:
                    t.player_score = observed
                else:
                    t.player_score = (1 - alpha) * t.player_score + alpha * observed
                t.court_half = court_half(t.court_xy)

            was = getattr(t, "_is_player", False)
            if was:
                is_player = t.player_score >= demote
            else:
                is_player = t.player_score >= promote
            if not court_valid and not t.court_history:
                # never had any court evidence at all; fall back to "unknown = keep"
                # so the tracker still reports it, flagged is_player False
                is_player = was
            t._is_player = is_player
            if is_player and t.state in (TrackState.CONFIRMED, TrackState.LOST):
                players.append(t)
        return players


def is_player(track) -> bool:
    return bool(getattr(track, "_is_player", False))
