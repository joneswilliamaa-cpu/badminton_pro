"""
Adapter over the validated player-tracking stack.

WRAPS, DOES NOT FORK. `ByteTrackCourt`, `RecoveryGate`, `PlayerFilter`, `is_player`,
`ShotBoundaryDetector` and `IdentityContinuityAnalyzer` are imported from
`player_tracking` unchanged. The measured results this project rests on - exact
player-count 70.0% -> 90.1%, detection-recovery 85.4% -> 87.2% evidenced availability,
0 false promotions of officials over 1800 frames, 0 confirmed in-play ID switches - are
properties of THAT code. Re-implementing any of it here would invalidate all of them.

The tracker is stateful and strictly sequential: frame N's association depends on frame
N-1. So while the detectors are batched across a chunk, this component is stepped one
frame at a time, in decode order.

IDENTITY CONTINUITY is instantiated for LIFECYCLE CAPTURE ONLY. Its classifier scores
SAME_PLAYER F1 = 0.0 against the frozen 56-episode ground truth, so this pipeline never
calls `analyse()` and never publishes a global player id. What it does preserve is the
lifecycle record the future continuity module will need.
"""
from __future__ import annotations

import os
import sys
from typing import List, Optional

_HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from player_tracking.detection_recovery import RecoveryGate            # noqa: E402
from player_tracking.identity_continuity import IdentityContinuityAnalyzer  # noqa: E402
from player_tracking.player_filter import PlayerFilter, is_player      # noqa: E402
from player_tracking.schemas import TrackState                        # noqa: E402
from player_tracking.shot_boundary import ShotBoundaryDetector        # noqa: E402
from player_tracking.tracker import ByteTrackCourt                    # noqa: E402


class PlayerTrackerComponent:
    name = "player_tracker"

    def __init__(self, cfg: dict, fps: float, frame_wh, enable_recovery: bool = True,
                 enable_continuity: bool = True):
        self.cfg = cfg
        gate = RecoveryGate(cfg) if enable_recovery else None
        self.tracker = ByteTrackCourt(cfg, recovery=gate)
        # the gap-scaled ID-switch court criterion needs the rate of the YIELDED stream
        self.tracker.fps = float(fps)
        self.shots = ShotBoundaryDetector(cfg)
        self.pfilter = PlayerFilter(cfg)
        self.continuity = (IdentityContinuityAnalyzer(cfg, frame_wh, fps)
                           if enable_continuity else None)
        self.recovery_enabled = enable_recovery

    # ---------------------------------------------------------------- per frame
    def feed_shot_boundary(self, frame_bgr, frame_index: int):
        """Runs before the tracker: a cut must be known when update() is called."""
        is_cut, dist = self.shots.feed(frame_bgr, frame_index)
        return bool(is_cut), float(dist)

    def update(self, detections, frame_index: int, court, is_shot_boundary: bool):
        """One tracker step. `court` is a CourtFrame or None."""
        return self.tracker.update(detections, frame_index, court,
                                   is_shot_boundary=is_shot_boundary)

    def filter_players(self, tracks, court_valid: bool):
        return self.pfilter.update(tracks, bool(court_valid))

    def observe_continuity(self, frame_index, tracks, court_valid, is_cut, is_dissolve):
        if self.continuity is None:
            return
        self.continuity.observe(frame_index, tracks, court_valid, self.tracker.shot_id,
                                is_shot_boundary=is_cut, is_dissolve=is_dissolve,
                                is_player_fn=is_player)

    # ------------------------------------------------------------------ readout
    @staticmethod
    def classification(t) -> Optional[bool]:
        """
        True = player, False = not a player, None = UNKNOWN.

        The distinction matters and is not cosmetic. `PlayerFilter` can only separate a
        player from an umpire using court geometry; with no court fix it holds the score
        and `is_player()` reports False. False and "no evidence yet" are therefore
        indistinguishable through `is_player()` alone, and treating them the same is how
        an invalid court silently empties the players list.
        """
        if not t.court_history:
            return None
        return bool(is_player(t))

    @classmethod
    def reportable(cls, tracks, include_non_players: bool):
        """
        Tracks eligible for the perception record: CONFIRMED or LOST only.

        A track is dropped ONLY when the court actively said it is not a player. An
        unclassified track is reported with is_player=null, because court failure must
        degrade the classification, not the tracking - the pipeline is required to keep
        producing players when geometry is unavailable.
        """
        out = []
        for t in tracks:
            if t.state not in (TrackState.CONFIRMED, TrackState.LOST):
                continue
            c = cls.classification(t)
            if c is False and not include_non_players:
                continue
            out.append(t)
        return out

    @property
    def shot_id(self) -> int:
        return int(self.tracker.shot_id)

    @property
    def dissolves(self):
        return set(self.shots.dissolves)

    def stats(self) -> dict:
        return {
            "recovery_enabled": self.recovery_enabled,
            "n_recovery_events": len(self.tracker.recovery_events),
            "n_recovery_rejections": len(self.tracker.recovery_rejections),
            "shot_boundaries": list(self.shots.cuts),
            "dissolves": list(self.shots.dissolves),
            "n_tracker_events": len(self.tracker.events),
            "n_lifecycle_records": (0 if self.continuity is None
                                    else len(self.continuity.records)),
        }
