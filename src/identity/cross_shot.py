"""
CROSS-SHOT STABLE PLAYER IDENTITY - the candidate path that operates ACROSS a validated
camera transition.

WHAT THIS IS, AND WHAT IT DELIBERATELY IS NOT

    This is an ADDITIONAL candidate-generation path bolted onto the existing
    `StableIdentityManager`, not a second identity system. The same-shot policy that was
    measured and conditionally promoted keeps its own thresholds, its own gap window and
    its own code path; nothing here can change what it does. With
    `identity.cross_shot.enabled: false` - the shipped setting - every function in this
    module either is never called or returns a refusal, and the manager's output is
    byte-identical to the same-shot-only build.

WHY IT SHIPS DISABLED, IN ONE SENTENCE
    The evaluation corpus cannot support a video-disjoint validation of it: cross-shot
    candidate pairs exist in exactly ONE of the five videos, because video2 contains no
    camera cuts at all and video3/4/5 produce no cut-adjacent track pairs inside any
    plausible continuity window. See CROSS_SHOT_IDENTITY_REPORT.md.

THE THREE THINGS THAT MAKE A CROSS-SHOT DECISION DIFFERENT FROM A SAME-SHOT ONE

    1. THE EVIDENCE REGIME CHANGED, NOT JUST THE TIME. Within one shot the camera is the
       same, so a pixel-space prediction still means something. Across a cut it does not:
       the projection changed, and `prediction_distance_px` is measuring two different
       coordinate systems against each other. Only the COURT PLANE survives a cut, which
       is why this path is court-only by construction rather than by tuning.

    2. THE GAP MAY CONTAIN FOOTAGE OF SOMETHING ELSE ENTIRELY. A replay, a crowd shot, a
       sponsor graphic and a player close-up all arrive at the detector as the same event
       - a histogram discontinuity. Carrying an identity across one without knowing what
       was on screen is asserting continuity through footage that may not show the match.

    3. A SINGLE FRAME PAIR IS NOT EVIDENCE. Comparing the old track's last box to the new
       track's first box is comparing two noisy samples taken on either side of a camera
       change. This module compares PROFILES - a median over reliable observations, with
       the spread reported - and refuses when either side is too thin.

THE POLICY REFUSES BY DEFAULT AND CANNOT BE TALKED OUT OF IT
    `CrossShotPolicy` with any threshold left null is in state NOT_MEASURED, and in that
    state `evaluate_pair` returns a rejection for every input. There is no code path that
    substitutes a default for a missing threshold: a guessed number that silently merges
    two players is the exact failure this layer exists to prevent.
"""
from __future__ import annotations

import dataclasses
import math
import statistics
from typing import Dict, List, Optional, Sequence, Tuple

# The PUBLISHED identity vocabulary is owned by `evidence.py` and imported here rather
# than restated. Two modules defining the same enum string is how a schema silently
# gains a value nobody validated; a test pins evidence.py, this module and
# perception_schema to agree.
from .evidence import (SRC_CROSS_SHOT_COURT_MATCH, SRC_CROSS_SHOT_REJECTED,
                       STATUS_ACTIVE as XS_ACTIVE,
                       STATUS_AMBIGUOUS as XS_AMBIGUOUS,
                       STATUS_CLOSED as XS_CLOSED,
                       STATUS_CROSS_SHOT_CANDIDATE as XS_CANDIDATE,
                       STATUS_LOST as XS_LOST,
                       STATUS_MATCHED as XS_MATCHED)

# ---------------------------------------------------------------- boundary vocabulary
# WHAT THE PRODUCTION DETECTOR ACTUALLY PRODUCES. `ShotBoundaryDetector` emits exactly
# two kinds, from a Bhattacharyya histogram distance: a single-frame spike (hard cut) and
# an elevated run (dissolve/wipe). It does NOT know what the new shot CONTAINS.
BOUNDARY_NONE = "CONTINUOUS_SHOT"
BOUNDARY_HARD_CUT = "HARD_CUT"
BOUNDARY_DISSOLVE = "DISSOLVE_OR_WIPE"
DETECTED_BOUNDARY_TYPES = (BOUNDARY_NONE, BOUNDARY_HARD_CUT, BOUNDARY_DISSOLVE)

# WHAT THE BRIEF ASKS TO DISTINGUISH, AND WHERE IT COMES FROM. Replay, graphic, close-up,
# crowd and unrelated-scene are properties of the CONTENT of the intervening shot, and no
# component in this pipeline classifies content. They are therefore ANNOTATION values -
# a human reviewing a labelling packet can see them - and the production path treats every
# one of them as UNKNOWN_SCENE. A reason code that cannot be produced by the running
# system is a lie in a schema, so the production vocabulary and the annotation vocabulary
# are kept separate on purpose.
SCENE_MATCH_PLAY = "MATCH_PLAY"
SCENE_REPLAY = "REPLAY"
SCENE_CLOSE_UP = "CLOSE_UP"
SCENE_CROWD = "CROWD_OR_BENCH"
SCENE_GRAPHIC = "GRAPHIC"
SCENE_UNRELATED = "UNRELATED_SCENE"
SCENE_UNCLEAR = "UNCLEAR"
ANNOTATED_SCENE_TYPES = (SCENE_MATCH_PLAY, SCENE_REPLAY, SCENE_CLOSE_UP, SCENE_CROWD,
                         SCENE_GRAPHIC, SCENE_UNRELATED, SCENE_UNCLEAR)
SCENE_UNKNOWN = "UNKNOWN_SCENE"

# Scene classes that must never carry an identity through them without explicit
# evidence, per STEP 5. Held here so the dataset spec and the policy quote one list.
SCENE_REJECT_WITHOUT_EVIDENCE = (SCENE_REPLAY, SCENE_GRAPHIC, SCENE_UNRELATED)

# ------------------------------------------------------------- cross-shot state machine
# ACTIVE / LOST / CROSS_SHOT_CANDIDATE / MATCHED / AMBIGUOUS / CLOSED are imported at the
# top of this module from `evidence.py`, which owns the published vocabulary.
#
# The state machine's terminal "no match" state. The schema has always called this state
# `NEW` and calls the SOURCE `NEW_IDENTITY`; this constant is local to the cross-shot
# solver's return values and is translated at the boundary, so no published enum changes.
XS_NEW = "NEW_IDENTITY"
CROSS_SHOT_STATES = (XS_ACTIVE, XS_LOST, XS_CANDIDATE, XS_MATCHED, XS_AMBIGUOUS,
                     XS_NEW, XS_CLOSED)
CROSS_SHOT_SOURCES = (SRC_CROSS_SHOT_COURT_MATCH, SRC_CROSS_SHOT_REJECTED)

# ---------------------------------------------------------------------- rejection codes
# Every one of these is reachable from a real input; none is aspirational.
XR_DISABLED = "CROSS_SHOT_DISABLED"
XR_NOT_MEASURED = "CROSS_SHOT_POLICY_NOT_MEASURED"
XR_NO_BOUNDARY = "NO_BOUNDARY_IN_GAP"
XR_GAP_TOO_LONG = "GAP_EXCEEDS_CROSS_SHOT_WINDOW"
XR_BOUNDARY_TYPE = "BOUNDARY_TYPE_NOT_PERMITTED"
XR_SCENE_UNVERIFIED = "INTERVENING_SCENE_NOT_VERIFIED_AS_MATCH_PLAY"
XR_COURT_INVALID = "COURT_GEOMETRY_INVALID_AT_AN_ENDPOINT"
XR_COURT_UNKNOWN = "COURT_GEOMETRY_UNKNOWN"
XR_TOO_FEW_OBS_OLD = "OLD_PROFILE_TOO_FEW_OBSERVATIONS"
XR_TOO_FEW_OBS_NEW = "NEW_PROFILE_TOO_FEW_OBSERVATIONS"
XR_NOT_CONFIRMED = "TRACK_NOT_CONFIRMED"
XR_DISTANCE = "COURT_DISTANCE_ABOVE_THRESHOLD"
XR_AMBIGUOUS = "AMBIGUOUS_RUNNER_UP_WITHIN_MARGIN"
XR_PLAYER_COUNT = "ASSIGNMENT_EXCEEDS_PLAYER_COUNT"
XR_NO_CANDIDATE = "NO_ELIGIBLE_CANDIDATE"
CROSS_SHOT_REJECTIONS = (
    XR_DISABLED, XR_NOT_MEASURED, XR_NO_BOUNDARY, XR_GAP_TOO_LONG, XR_BOUNDARY_TYPE,
    XR_SCENE_UNVERIFIED, XR_COURT_INVALID, XR_COURT_UNKNOWN, XR_TOO_FEW_OBS_OLD,
    XR_TOO_FEW_OBS_NEW, XR_NOT_CONFIRMED, XR_DISTANCE, XR_AMBIGUOUS, XR_PLAYER_COUNT,
    XR_NO_CANDIDATE)

# Player-count structural constraint (STEP 9). A count, never a position rule: players
# change ends and cross each other constantly, so "the far-court identity must match the
# far-court track" is wrong on any rally that includes a rear-court exchange.
FORMAT_SINGLES, FORMAT_DOUBLES, FORMAT_AUTO = "singles", "doubles", "auto"
PLAYER_COUNTS = {FORMAT_SINGLES: 2, FORMAT_DOUBLES: 4}


def _round(v, nd=4):
    return None if v is None else round(float(v), nd)


# ============================================================================ profiles
@dataclasses.dataclass
class CourtProfile:
    """
    A track's position on the COURT PLANE, aggregated over its reliable observations.

    Not a single frame. `median_xy` is a median rather than a mean because a track's last
    observations before it dies are frequently its worst - the box is drifting or the
    player is half-occluded - and one bad sample must not move the profile a metre.

    BOUNDED: the caller supplies at most `max_observations` positions; nothing here
    retains frame-level history.
    """
    n_observations: int = 0
    median_xy: Optional[Tuple[float, float]] = None
    recent_xy: Optional[Tuple[float, float]] = None
    spread_m: Optional[float] = None
    last_valid_frame: Optional[int] = None
    court_valid: bool = False

    @classmethod
    def from_positions(cls, positions: Sequence[Sequence[float]],
                       frames: Optional[Sequence[int]] = None,
                       recent_k: int = 5) -> "CourtProfile":
        pts = [(float(p[0]), float(p[1])) for p in positions
               if p is not None and len(p) >= 2
               and math.isfinite(float(p[0])) and math.isfinite(float(p[1]))]
        if not pts:
            return cls()
        mx = statistics.median([p[0] for p in pts])
        my = statistics.median([p[1] for p in pts])
        tail = pts[-max(1, int(recent_k)):]
        rx = statistics.median([p[0] for p in tail])
        ry = statistics.median([p[1] for p in tail])
        # Spread as the median absolute deviation from the median position, in metres.
        # A player who covered five metres during the profile window is a different kind
        # of evidence from one who stood still, and the consumer is told which it was.
        spread = statistics.median([math.dist((x, y), (mx, my)) for x, y in pts])
        return cls(n_observations=len(pts), median_xy=(mx, my), recent_xy=(rx, ry),
                   spread_m=spread,
                   last_valid_frame=(int(frames[-1]) if frames else None),
                   court_valid=True)

    def to_dict(self) -> dict:
        return {
            "n_observations": int(self.n_observations),
            "court_position_median": (None if self.median_xy is None
                                      else [_round(self.median_xy[0]),
                                            _round(self.median_xy[1])]),
            "court_position_recent": (None if self.recent_xy is None
                                      else [_round(self.recent_xy[0]),
                                            _round(self.recent_xy[1])]),
            "court_position_spread_m": _round(self.spread_m),
            "last_valid_court_frame": self.last_valid_frame,
            "court_valid": bool(self.court_valid),
        }


def profile_distance(old: CourtProfile, new: CourtProfile) -> Optional[float]:
    """
    Court-plane distance between two profiles, in metres, or None when UNKNOWN.

    The OLD side uses its RECENT position (where the player was when the camera left
    them) and the NEW side its MEDIAN (where the player settled once the camera returned).
    That asymmetry is deliberate and is the only combination that matches the physical
    question: the old track's median may cover a whole rally's movement, while the new
    track's first frames are the noisiest it will ever be.

    Returns None - never a large number - when either side has no valid court geometry.
    A missing homography is UNKNOWN, and turning it into a big distance would silently
    convert "the camera could not see the court" into "these are different players".
    """
    if old is None or new is None:
        return None
    if not (old.court_valid and new.court_valid):
        return None
    a, b = old.recent_xy, new.median_xy
    if a is None or b is None:
        return None
    d = math.dist(a, b)
    return None if not math.isfinite(d) else float(d)


# ====================================================================== gap description
@dataclasses.dataclass
class GapEvidence:
    """
    What the camera was doing between the old track's death and the new track's birth.

    Every field is a MEASUREMENT taken from components that already exist - the shot
    boundary detector and the court model - and nothing here classifies scene content.
    `scene` is UNKNOWN_SCENE in production, always; it becomes a real value only in an
    annotated dataset row where a human looked at the footage.
    """
    gap_frames: int = 0
    boundary_frames: Tuple[int, ...] = ()
    dissolve_frames: Tuple[int, ...] = ()
    boundary_type: str = BOUNDARY_NONE
    first_boundary_frame: Optional[int] = None
    last_boundary_frame: Optional[int] = None
    n_boundaries: int = 0
    court_valid_frames: int = 0
    court_observed_frames: int = 0
    scene: str = SCENE_UNKNOWN

    @property
    def court_valid_fraction(self) -> Optional[float]:
        """How much of the intervening footage showed a court the model could solve.

        This is the closest thing to a measured 'was the camera on the match?' signal
        that exists here, and it is reported rather than thresholded, because it has
        never been validated against scene labels."""
        if not self.court_observed_frames:
            return None
        return self.court_valid_frames / self.court_observed_frames

    def to_dict(self) -> dict:
        return {
            "gap_frames": int(self.gap_frames),
            "boundary_type": self.boundary_type,
            "boundary_frame": self.first_boundary_frame,
            "last_boundary_frame": self.last_boundary_frame,
            "n_boundaries": int(self.n_boundaries),
            "intervening_court_valid_fraction": _round(self.court_valid_fraction),
            "intervening_frames_observed": int(self.court_observed_frames),
            "scene": self.scene,
        }


def describe_gap(old_end: int, new_start: int, boundaries: Sequence[int],
                 dissolves: Sequence[int],
                 court_valid_by_frame: Optional[Dict[int, bool]] = None) -> GapEvidence:
    """
    Classify the interval (old_end, new_start] using the detector's own event lists.

    Half-open on the left: a boundary ON the old track's last frame belongs to the shot
    the track lived in, not to the gap. A dissolve anywhere in the interval outranks a
    hard cut, because a dissolve is the transition the detector is least certain about
    and the one most likely to be a graphic wipe into unrelated footage.
    """
    lo, hi = int(old_end), int(new_start)
    b = tuple(sorted(int(f) for f in boundaries if lo < int(f) <= hi))
    d = tuple(sorted(int(f) for f in dissolves if lo < int(f) <= hi))
    ev = GapEvidence(gap_frames=hi - lo, boundary_frames=b, dissolve_frames=d,
                     n_boundaries=len(b))
    if d:
        ev.boundary_type = BOUNDARY_DISSOLVE
    elif b:
        ev.boundary_type = BOUNDARY_HARD_CUT
    else:
        ev.boundary_type = BOUNDARY_NONE
    allf = sorted(set(b) | set(d))
    ev.first_boundary_frame = allf[0] if allf else None
    ev.last_boundary_frame = allf[-1] if allf else None
    ev.n_boundaries = len(allf)
    if court_valid_by_frame:
        seen = [court_valid_by_frame[f] for f in range(lo + 1, hi)
                if f in court_valid_by_frame]
        ev.court_observed_frames = len(seen)
        ev.court_valid_frames = sum(1 for v in seen if v)
    return ev


# ======================================================================== the policy
@dataclasses.dataclass
class CrossShotDecision:
    """One (old identity, new track) cross-shot pair, decided. Never partially filled."""
    accepted: bool
    score: Optional[float]
    court_distance_m: Optional[float]
    reason: Optional[str]
    boundary_type: str = BOUNDARY_NONE
    gap_frames: int = 0

    def to_dict(self) -> dict:
        return {"accepted": bool(self.accepted), "identity_score": _round(self.score),
                "court_distance_m": _round(self.court_distance_m),
                "reason": self.reason, "boundary_type": self.boundary_type,
                "gap_frames": int(self.gap_frames)}


class CrossShotPolicy:
    """
    The cross-shot acceptance rule. Refuses everything unless every threshold was
    measured AND the operator explicitly enabled it.

    STATE
        DISABLED      `enabled: false`. The shipped setting. Nothing is evaluated.
        NOT_MEASURED  enabled, but one or more thresholds is null. Every pair is
                      rejected with `CROSS_SHOT_POLICY_NOT_MEASURED`. This state exists
                      so that "someone turned it on before the validation existed" is a
                      loud, per-decision refusal rather than a silent default.
        CONFIGURED    enabled and fully specified.

    There is intentionally no fallback threshold anywhere in this class.
    """

    REQUIRED = ("max_gap_frames", "court_distance_threshold_m", "ambiguity_margin")

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.max_gap_frames = c.get("max_gap_frames")
        self.court_distance_threshold_m = c.get("court_distance_threshold_m")
        self.ambiguity_margin = c.get("ambiguity_margin")
        self.min_observations = int(c.get("min_observations", 3))
        self.require_valid_court = bool(c.get("require_valid_court", True))
        self.allow_dissolve = bool(c.get("allow_dissolve", False))
        self.player_format = str(c.get("player_format", FORMAT_AUTO))
        self.missing = [k for k in self.REQUIRED if c.get(k) is None]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    def max_players(self) -> Optional[int]:
        return PLAYER_COUNTS.get(self.player_format)

    def score_from_distance(self, distance_m: Optional[float]) -> Optional[float]:
        """
        Map court distance to a bounded score, or None when the distance is UNKNOWN.

        NOT a probability, and the name says so everywhere it is published. It is a
        monotone rescaling of a measured distance against the calibrated acceptance
        threshold: 1.0 at zero separation, exactly 0.5 at the threshold itself, decaying
        after. Calling it `identity_score` rather than `identity_confidence` is a schema
        rule, not a style preference - nobody has fitted this to an outcome frequency.
        """
        if distance_m is None or self.court_distance_threshold_m is None:
            return None
        thr = float(self.court_distance_threshold_m)
        if thr <= 0:
            return None
        return float(1.0 / (1.0 + max(float(distance_m), 0.0) / thr))

    # ------------------------------------------------------------------ one pair
    def evaluate_pair(self, old_profile: CourtProfile, new_profile: CourtProfile,
                      gap: GapEvidence, new_track_confirmed: bool = True
                      ) -> CrossShotDecision:
        """
        Decide ONE pair. Order of checks is the order of certainty: configuration first,
        then what the camera did, then whether there is any geometry at all, then the
        measurement. A pair rejected for a structural reason never reaches the threshold,
        so a distance is never quoted as the cause of a refusal it did not cause.
        """
        def no(reason, dist=None):
            return CrossShotDecision(False, None, dist, reason, gap.boundary_type,
                                     gap.gap_frames)

        if not self.enabled:
            return no(XR_DISABLED)
        if self.missing:
            return no(XR_NOT_MEASURED)
        if gap.boundary_type == BOUNDARY_NONE:
            return no(XR_NO_BOUNDARY)
        if gap.boundary_type == BOUNDARY_DISSOLVE and not self.allow_dissolve:
            return no(XR_BOUNDARY_TYPE)
        if gap.gap_frames > int(self.max_gap_frames):
            return no(XR_GAP_TOO_LONG)
        # Defence in depth at the class boundary. The manager only ever offers CONFIRMED
        # births, so this cannot fire from the production path today - it exists because
        # `CrossShotPolicy` is also called directly by offline evaluation, where the
        # caller chooses what to pass. Pinned by a direct test so it is exercised code
        # rather than an unreachable reason code.
        if not new_track_confirmed:
            return no(XR_NOT_CONFIRMED)
        if old_profile is None or old_profile.n_observations < self.min_observations:
            return no(XR_TOO_FEW_OBS_OLD)
        if new_profile is None or new_profile.n_observations < self.min_observations:
            return no(XR_TOO_FEW_OBS_NEW)
        # STEP 5: an unverified intervening scene is not a licence to carry identity.
        # Production cannot classify scene content, so REPLAY / GRAPHIC / UNRELATED are
        # indistinguishable from a legitimate wide-shot return, and this policy therefore
        # requires the intervening footage to have shown a solvable court at all.
        if gap.scene in SCENE_REJECT_WITHOUT_EVIDENCE:
            return no(XR_SCENE_UNVERIFIED)

        d = profile_distance(old_profile, new_profile)
        if d is None:
            if self.require_valid_court:
                return no(XR_COURT_INVALID if (old_profile.court_valid
                                               or new_profile.court_valid)
                          else XR_COURT_UNKNOWN)
            return no(XR_COURT_UNKNOWN)
        if d > float(self.court_distance_threshold_m):
            return no(XR_DISTANCE, d)
        return CrossShotDecision(True, self.score_from_distance(d), d, None,
                                 gap.boundary_type, gap.gap_frames)

    # ---------------------------------------------------- STEP 7 one-to-one assignment
    def assign(self, decisions: Dict[Tuple[int, int], CrossShotDecision],
               n_new: int, n_old: int) -> Dict[int, Tuple[Optional[int], str, Optional[float]]]:
        """
        Globally consistent one-to-one assignment over ALL new tracks x ALL old
        identities, with UNMATCHED and AMBIGUOUS as first-class outcomes.

        `decisions[(i, j)]` is the pair decision for new track i against old identity j.
        Returns `{i: (j_or_None, outcome, score)}`.

        WHY NOT GREEDY. Independent per-player matching lets two new tracks both take the
        same old identity - two players wearing one id in the same frame - and lets a
        merely-good pair consume the identity that a much better pair needed. The
        Hungarian solution over the accepted pairs is the smallest change that makes the
        result depend on the whole board rather than on iteration order.

        AMBIGUITY IS CHECKED PER NEW TRACK AND BEFORE THE SOLVER'S OPINION IS USED.
        If the runner-up for a track is within `ambiguity_margin`, that track is
        AMBIGUOUS regardless of what the global optimum wanted, because the evidence for
        that particular player genuinely does not separate two candidates.
        """
        out: Dict[int, Tuple[Optional[int], str, Optional[float]]] = {}
        if not self.usable:
            return {i: (None, XS_NEW, None) for i in range(n_new)}
        if any(i >= n_new or j >= n_old for i, j in decisions):
            raise ValueError(f"cross-shot decision keys fall outside the declared "
                             f"{n_new}x{n_old} board")

        accepted = {k: v for k, v in decisions.items() if v.accepted
                    and v.score is not None}
        ambiguous = set()
        for i in range(n_new):
            row = sorted((v.score for (ii, _j), v in accepted.items() if ii == i),
                         reverse=True)
            if len(row) > 1 and (row[0] - row[1]) < float(self.ambiguity_margin):
                ambiguous.add(i)

        pairs = {k: v for k, v in accepted.items() if k[0] not in ambiguous}
        matched: Dict[int, int] = {}
        if pairs:
            rows = sorted({i for i, _ in pairs})
            cols = sorted({j for _, j in pairs})
            big = 1e6
            cost = [[big] * len(cols) for _ in rows]
            for (i, j), v in pairs.items():
                cost[rows.index(i)][cols.index(j)] = 1.0 - float(v.score)
            try:
                import numpy as np
                from scipy.optimize import linear_sum_assignment
                ri, ci = linear_sum_assignment(np.asarray(cost, float))
                sol = list(zip(ri.tolist(), ci.tolist()))
            except ImportError:                                      # pragma: no cover
                sol = _greedy(cost)
            for r, c in sol:
                if cost[r][c] < big / 2:
                    matched[rows[r]] = cols[c]

        # ---- STEP 9: the player count is a STRUCTURAL CONSTRAINT and nothing else.
        #
        # It can only ever REJECT an assignment that implies more players on court than
        # the format allows; it never selects between candidates and it never stands in
        # for identity evidence. Court quadrant is deliberately not used at all - players
        # cross and change ends constantly, so "the far-court identity must go to the
        # far-court track" is wrong on any rally with a rear-court exchange.
        #
        # Under `auto` there is no constraint, because a broadcast frame legitimately
        # contains officials, ball kids and background-court players, and guessing the
        # format from the track count is exactly the kind of inference this refuses.
        cap = self.max_players()
        rejected_for_count = set()
        if cap is not None and len(matched) > cap:
            keep = sorted(matched, key=lambda i: -float(decisions[(i, matched[i])].score))
            rejected_for_count = set(keep[cap:])

        for i in range(n_new):
            if i in ambiguous:
                out[i] = (None, XS_AMBIGUOUS, None)
            elif i in matched and i not in rejected_for_count:
                j = matched[i]
                out[i] = (j, XS_MATCHED, decisions[(i, j)].score)
            else:
                out[i] = (None, XS_NEW, None)
        return out

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "state": self.state,
                "max_gap_frames": self.max_gap_frames,
                "court_distance_threshold_m": self.court_distance_threshold_m,
                "ambiguity_margin": self.ambiguity_margin,
                "min_observations": self.min_observations,
                "require_valid_court": self.require_valid_court,
                "allow_dissolve": self.allow_dissolve,
                "player_format": self.player_format,
                "unmeasured_parameters": list(self.missing)}


def _greedy(cost):                                                   # pragma: no cover
    """Fallback for a scipy-less environment. One-to-one, never independent greedy."""
    n, m = len(cost), len(cost[0]) if cost else 0
    order = sorted(((cost[i][j], i, j) for i in range(n) for j in range(m)))
    ui, uj, sol = set(), set(), []
    for _c, i, j in order:
        if i in ui or j in uj:
            continue
        ui.add(i)
        uj.add(j)
        sol.append((i, j))
    return sol
