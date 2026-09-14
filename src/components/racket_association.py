"""
PLAYER-RACKET ASSOCIATION.

THE ONE QUESTION THIS ANSWERS
    "Which currently visible, currently tracked player is this racket most plausibly
    associated with?"

    Not who owns it globally, not which hand holds it, not who hit the shuttle, not the
    stroke. The association is scoped to ONE FRAME and to LOCAL TRACK IDS, and it expires
    with them. `track_id` is valid only inside its tracking continuity scope, so an
    association carries exactly that much meaning and no more.

WHY IT IS RACKET-CENTRIC INSIDE AND PLAYER-CENTRIC OUTSIDE
    The decision is naturally per racket: a racket belongs to at most one person, and the
    candidates are the players it could belong to. The PUBLISHED record is per player,
    because that is where a consumer looks. The two are reconciled by a single one-to-one
    assignment, so a racket cannot be handed to two players and a player cannot silently
    accumulate two rackets.

FAILURE DIRECTION, CHOSEN ON PURPOSE
    An unassociated racket costs a downstream feature. A WRONGLY associated racket
    attributes one player's equipment - and later, whatever is computed from it - to
    another. Every ambiguous case therefore resolves to AMBIGUOUS or NONE, never to the
    best available guess.

WHAT THE POSE GATE ACTUALLY PERMITS, WHICH IS LESS THAN IT SOUNDS
    `pose_quality.capabilities()` permits, at HIGH: player_position, player_movement,
    court_coverage, lower_body_geometry, footwork_envelope, fine_footwork, torso_posture.
    There is NO permitted upper-limb feature at any level - `wrist_trajectory` is in
    ALWAYS_RESTRICTED, measured at PCK@0.10 0.736 with a 64-71 px p90 error, and
    racket-hand identity depends on it.

    A racket is held at the end of an arm, so the single most informative pose signal is
    exactly the one the gate says this model cannot support. The pose term implemented
    here is therefore:
      - SIDE-AGNOSTIC: it reads the SET of upper-limb keypoints and never a named side,
        so a mirrored skeleton (~13.5% of players) produces the same value;
      - a single-frame DISTANCE, never a trajectory and never a hand attribution;
      - OFF unless explicitly enabled, and it must earn promotion by measurement.
    It is not licensed by the gate's feature list. It is a candidate whose value is an
    empirical question, and STEP 10 answers it.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- statuses
# Every one is reachable from a real input; none is aspirational, and a test enumerates
# them against constructed cases.
ASSOCIATED = "ASSOCIATED"          # one racket accepted for this player
NONE = "NONE"                      # evaluated, and no racket is associated
AMBIGUOUS = "AMBIGUOUS"            # evidence did not separate the candidates
REJECTED = "REJECTED"              # a racket was considered and failed the gates
NOT_EVALUATED = "NOT_EVALUATED"    # the layer did not run for this player
ASSOCIATION_STATUSES = (ASSOCIATED, NONE, AMBIGUOUS, REJECTED, NOT_EVALUATED)

# ---------------------------------------------------------------------- reason codes
R_DISABLED = "ASSOCIATION_DISABLED"
R_NOT_MEASURED = "ASSOCIATION_POLICY_NOT_MEASURED"
R_COMPONENT_FAILED = "ASSOCIATION_COMPONENT_FAILED"
R_NO_RACKET_IN_FRAME = "NO_RACKET_IN_FRAME"
R_NO_CANDIDATE_IN_GATE = "NO_RACKET_WITHIN_DISTANCE_GATE"
R_BELOW_THRESHOLD = "SCORE_BELOW_ACCEPTANCE_THRESHOLD"
R_AMBIGUOUS_MARGIN = "RUNNER_UP_WITHIN_AMBIGUITY_MARGIN"
R_TAKEN_BY_BETTER = "RACKET_ASSIGNED_TO_A_BETTER_CANDIDATE"
R_PLAYER_PREDICTED = "PLAYER_RECORD_IS_A_PREDICTION"
R_PLAYER_NOT_CONFIRMED = "PLAYER_TRACK_NOT_CONFIRMED"
R_INVALID_PLAYER_BOX = "PLAYER_BOX_INVALID"
R_INVALID_RACKET_BOX = "RACKET_BOX_INVALID"
R_ACCEPTED = "ACCEPTED"
ASSOCIATION_REASONS = (
    R_DISABLED, R_NOT_MEASURED, R_COMPONENT_FAILED, R_NO_RACKET_IN_FRAME,
    R_NO_CANDIDATE_IN_GATE, R_BELOW_THRESHOLD, R_AMBIGUOUS_MARGIN, R_TAKEN_BY_BETTER,
    R_PLAYER_PREDICTED, R_PLAYER_NOT_CONFIRMED, R_INVALID_PLAYER_BOX,
    R_INVALID_RACKET_BOX, R_ACCEPTED)

# ------------------------------------------------------------------------ provenance
# WHICH EVIDENCE ACTUALLY DECIDED, not which was configured. A consumer that wants to
# treat geometry-only associations differently from pose-assisted ones can do so by
# reading one field, and the ablation in the report is expressed in these terms.
P_GEOMETRY = "BBOX_GEOMETRY"
P_GEOMETRY_POSE = "BBOX_GEOMETRY_AND_POSE"
P_GEOMETRY_TEMPORAL = "BBOX_GEOMETRY_AND_TEMPORAL"
P_GEOMETRY_POSE_TEMPORAL = "BBOX_GEOMETRY_POSE_AND_TEMPORAL"
P_NONE = "NO_EVIDENCE"
ASSOCIATION_PROVENANCE = (P_GEOMETRY, P_GEOMETRY_POSE, P_GEOMETRY_TEMPORAL,
                          P_GEOMETRY_POSE_TEMPORAL, P_NONE)

# Upper-limb keypoints, as a SET. The names are listed only to say which indices are
# read; nothing here ever attributes a position to a named side, and swapping the two
# members of any pair leaves every computed value identical.
UPPER_LIMB_KEYPOINTS = (5, 6, 7, 8, 9, 10)      # shoulders, elbows, wrists
TORSO_KEYPOINTS = (5, 6, 11, 12)                # shoulders, hips

# Pose statuses the association layer will read at all. Mirrors the production gate:
# LOW / MISSING / NOT_ATTEMPTED carry no permitted analytics, so they carry none here.
POSE_STATUSES_PERMITTED = ("HIGH", "MEDIUM")

# THE PUBLISHED provenance vocabulary, which is LOWERCASE. The brief names these
# REAL_DETECTION / RECOVERED_DETECTION / PREDICTED; `perception_schema` has always
# published `detected` / `recovered` / `predicted`, and the record is what this layer
# actually reads. Matching on the conceptual spelling would silently make every
# prediction eligible - a real bug that a schema round-trip caught here.
PROV_DETECTED = "detected"
PROV_RECOVERED = "recovered"
PROV_PREDICTED = "predicted"


def _finite(*vals) -> bool:
    for v in vals:
        try:
            if not math.isfinite(float(v)):
                return False
        except (TypeError, ValueError):
            return False
    return True


def valid_box(b) -> bool:
    """A box is usable only if it is finite AND has positive extent. Both are checked,
    because a NaN box and a zero-area box fail in different ways downstream."""
    if b is None or len(b) < 4 or not _finite(*b[:4]):
        return False
    return float(b[2]) > float(b[0]) and float(b[3]) > float(b[1])


def _centre(b):
    return ((float(b[0]) + float(b[2])) / 2.0, (float(b[1]) + float(b[3])) / 2.0)


def gap_to_box(point, box) -> float:
    """Euclidean distance from a point to the nearest point of a box; 0 inside it."""
    px, py = point
    dx = max(float(box[0]) - px, 0.0, px - float(box[2]))
    dy = max(float(box[1]) - py, 0.0, py - float(box[3]))
    return math.hypot(dx, dy)


def containment(inner, outer) -> float:
    """Fraction of `inner`'s area that lies inside `outer`, in [0, 1]."""
    x1, y1 = max(inner[0], outer[0]), max(inner[1], outer[1])
    x2, y2 = min(inner[2], outer[2]), min(inner[3], outer[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    area = (float(inner[2]) - float(inner[0])) * (float(inner[3]) - float(inner[1]))
    return 0.0 if area <= 0 else min(1.0, (w * h) / area)


# ===================================================================== score components
@dataclasses.dataclass
class GeometryEvidence:
    """
    The bbox relationship between one racket and one player, in interpretable units.

    `gap_player_heights` is the load-bearing quantity and the normalisation is the whole
    point: a racket is held at roughly a fixed fraction of a player's height away from
    the body, so the same physical arm length is far fewer pixels for a far-court player
    than a near-court one. Normalising by the player's box height makes near and far
    comparable WITHOUT needing court geometry - which matters, because 429 of 630 frames
    in the production A/B were court-invalid.
    """
    gap_px: float = 0.0
    gap_player_heights: float = 0.0
    containment_in_player: float = 0.0
    player_height_px: float = 0.0
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"gap_px": round(self.gap_px, 2),
                "gap_player_heights": round(self.gap_player_heights, 4),
                "containment_in_player": round(self.containment_in_player, 4),
                "player_height_px": round(self.player_height_px, 2),
                "score": round(self.score, 4)}


def geometry_score(racket_box, player_box, tau_heights: float,
                   containment_weight: float) -> Optional[GeometryEvidence]:
    """
    Bounded, finite, interpretable. Returns None when either box is unusable.

    Two terms, combined rather than multiplied so that one can carry the pair when the
    other is uninformative:

      proximity   exp(-gap / tau), gap measured in PLAYER HEIGHTS from the racket centre
                  to the nearest point of the player box. Exactly 1.0 when the racket
                  centre is inside the box.
      containment fraction of the racket box inside the player box. A racket held across
                  the body is fully contained; one at full arm extension is not contained
                  at all, which is why this cannot be the only term.
    """
    if not (valid_box(racket_box) and valid_box(player_box)):
        return None
    h = float(player_box[3]) - float(player_box[1])
    if h <= 0 or not math.isfinite(h):
        return None
    gap = gap_to_box(_centre(racket_box), player_box)
    gap_h = gap / h
    if not math.isfinite(gap_h):
        return None
    prox = math.exp(-gap_h / max(float(tau_heights), 1e-6))
    cont = containment(racket_box, player_box)
    w = min(max(float(containment_weight), 0.0), 1.0)
    score = (1.0 - w) * prox + w * cont
    return GeometryEvidence(gap_px=gap, gap_player_heights=gap_h,
                            containment_in_player=cont, player_height_px=h,
                            score=min(max(score, 0.0), 1.0))


@dataclasses.dataclass
class PoseEvidence:
    """
    Side-agnostic distance from the racket to the player's upper-limb keypoint SET.

    NEVER a named side, never a hand attribution, never a trajectory. `n_keypoints_used`
    is published so a consumer can see how much of the limb set was actually visible;
    a value computed from one keypoint is not the same evidence as one from six.
    """
    min_gap_px: float = 0.0
    min_gap_player_heights: float = 0.0
    n_keypoints_used: int = 0
    pose_status: Optional[str] = None
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"min_gap_px": round(self.min_gap_px, 2),
                "min_gap_player_heights": round(self.min_gap_player_heights, 4),
                "n_keypoints_used": int(self.n_keypoints_used),
                "pose_status": self.pose_status,
                "score": round(self.score, 4)}


def pose_score(racket_box, keypoints, player_box, pose_status: Optional[str],
               tau_heights: float, min_keypoint_confidence: float,
               keypoint_indices: Sequence[int] = UPPER_LIMB_KEYPOINTS
               ) -> Optional[PoseEvidence]:
    """
    Returns None - not zero - whenever pose cannot contribute.

    None means "no pose evidence exists", which is a different fact from "the racket is
    far from this player's arms", and collapsing the two would let a missing pose count
    against a player. Every caller treats None as ABSENT and excludes it from the
    combination rather than substituting a value.
    """
    if pose_status not in POSE_STATUSES_PERMITTED:
        return None
    if not keypoints or not valid_box(racket_box) or not valid_box(player_box):
        return None
    h = float(player_box[3]) - float(player_box[1])
    if h <= 0:
        return None
    cx, cy = _centre(racket_box)
    best, used = None, 0
    for i in keypoint_indices:
        if i >= len(keypoints):
            continue
        kp = keypoints[i]
        x, y, c = (kp.get("x"), kp.get("y"), kp.get("confidence")) \
            if isinstance(kp, dict) else (kp[0], kp[1], kp[2] if len(kp) > 2 else None)
        if x is None or y is None or not _finite(x, y):
            continue
        if c is not None and _finite(c) and float(c) < float(min_keypoint_confidence):
            continue
        used += 1
        d = math.hypot(cx - float(x), cy - float(y))
        best = d if best is None else min(best, d)
    if best is None or used == 0:
        return None
    gap_h = best / h
    if not math.isfinite(gap_h):
        return None
    return PoseEvidence(min_gap_px=best, min_gap_player_heights=gap_h,
                        n_keypoints_used=used, pose_status=pose_status,
                        score=min(max(math.exp(-gap_h / max(float(tau_heights), 1e-6)),
                                      0.0), 1.0))


@dataclasses.dataclass
class TemporalEvidence:
    """
    Whether this player held a racket recently. Bounded, expiring, and never evidence in
    its own right - it can only reinforce a geometric candidate that already exists.

    `frames_since` is published so a consumer can see how stale the support is.
    """
    frames_since: int = 0
    supported: bool = False
    score: float = 0.0

    def to_dict(self) -> dict:
        return {"frames_since_last_association": int(self.frames_since),
                "supported": bool(self.supported), "score": round(self.score, 4)}


# ======================================================================== the policy
class AssociationPolicy:
    """
    The acceptance rule. Three states, and no fallback threshold anywhere.

        DISABLED      `enabled: false`. Nothing is evaluated; the schema key is absent.
        NOT_MEASURED  enabled, but a required threshold is null. Every pair is rejected
                      with ASSOCIATION_POLICY_NOT_MEASURED, loudly and per decision,
                      rather than a default silently deciding who owns a racket.
        CONFIGURED    enabled and fully specified.

    The same discipline the cross-shot identity policy uses, for the same reason: a
    guessed number that attributes equipment to the wrong player is exactly the failure
    this layer exists to prevent.
    """

    REQUIRED = ("acceptance_threshold", "ambiguity_margin", "max_gap_player_heights")

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.acceptance_threshold = c.get("acceptance_threshold")
        self.ambiguity_margin = c.get("ambiguity_margin")
        self.max_gap_player_heights = c.get("max_gap_player_heights")
        self.tau_player_heights = float(c.get("tau_player_heights", 0.5))
        self.containment_weight = float(c.get("containment_weight", 0.3))
        # Pose and temporal are OFF until measured. Enabling either without evidence is
        # the thing STEP 10 and STEP 5 exist to prevent.
        self.use_pose = bool(c.get("use_pose", False))
        self.pose_weight = float(c.get("pose_weight", 0.0))
        self.pose_tau_player_heights = float(c.get("pose_tau_player_heights", 0.25))
        self.pose_min_keypoint_confidence = float(
            c.get("pose_min_keypoint_confidence", 0.3))
        self.use_temporal = bool(c.get("use_temporal", False))
        self.temporal_weight = float(c.get("temporal_weight", 0.0))
        self.temporal_expiry_frames = int(c.get("temporal_expiry_frames", 5))
        # STEP 6: measured before being enforced - see the report.
        self.one_racket_per_player = bool(c.get("one_racket_per_player", True))
        self.one_player_per_racket = bool(c.get("one_player_per_racket", True))
        self.require_confirmed_track = bool(c.get("require_confirmed_track", True))
        self.allow_predicted_players = bool(c.get("allow_predicted_players", False))
        self.missing = [k for k in self.REQUIRED if c.get(k) is None]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    def combine(self, geo: Optional[GeometryEvidence], pose: Optional[PoseEvidence],
                temporal: Optional[TemporalEvidence]) -> Tuple[Optional[float], str]:
        """
        Weighted mean over the components that EXIST, and the provenance of what decided.

        The denominator is the sum of the weights of AVAILABLE components, never a fixed
        vector with holes filled in - so a missing pose widens uncertainty instead of
        counting against the player. Geometry is mandatory: with no geometry there is no
        candidate at all.
        """
        if geo is None:
            return None, P_NONE
        num, den = geo.score, 1.0
        used_pose = used_temporal = False
        if self.use_pose and pose is not None and self.pose_weight > 0:
            num += self.pose_weight * pose.score
            den += self.pose_weight
            used_pose = True
        if self.use_temporal and temporal is not None and self.temporal_weight > 0:
            num += self.temporal_weight * temporal.score
            den += self.temporal_weight
            used_temporal = True
        score = num / den if den > 0 else None
        if score is not None:
            score = min(max(float(score), 0.0), 1.0)
        prov = (P_GEOMETRY_POSE_TEMPORAL if (used_pose and used_temporal)
                else P_GEOMETRY_POSE if used_pose
                else P_GEOMETRY_TEMPORAL if used_temporal
                else P_GEOMETRY)
        return score, prov

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "state": self.state,
                "acceptance_threshold": self.acceptance_threshold,
                "ambiguity_margin": self.ambiguity_margin,
                "max_gap_player_heights": self.max_gap_player_heights,
                "tau_player_heights": self.tau_player_heights,
                "containment_weight": self.containment_weight,
                "use_pose": self.use_pose, "pose_weight": self.pose_weight,
                "use_temporal": self.use_temporal,
                "temporal_weight": self.temporal_weight,
                "temporal_expiry_frames": self.temporal_expiry_frames,
                "one_racket_per_player": self.one_racket_per_player,
                "one_player_per_racket": self.one_player_per_racket,
                "require_confirmed_track": self.require_confirmed_track,
                "allow_predicted_players": self.allow_predicted_players,
                "unmeasured_parameters": list(self.missing)}


def empty_record(status: str = NOT_EVALUATED, reason: str = R_DISABLED) -> dict:
    """The association value for a player that was not evaluated or has no racket.

    Always the SAME shape. A consumer must never have to distinguish "the key is absent"
    from "the key is present and empty" to find out what happened; the status and the
    reason say it."""
    return {"status": status, "racket_detection_id": None, "association_score": None,
            "evidence": {"bbox_geometry": None, "pose_geometry": None,
                         "temporal_consistency": None},
            "reason": reason, "provenance": P_NONE}


# ==================================================================== the associator
class RacketAssociator:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only.

    STREAMING AND CHUNK INVARIANCE. Everything this class needs to decide frame N is
    supplied for frame N; the only carried state is the temporal support map, which is
    keyed by track id and expires by frame index. It never looks ahead, so where the
    caller draws a chunk boundary cannot change a result - pinned by a test.

    BOUNDED. The temporal map holds at most one small record per LIVE track and is
    pruned every frame against the live set and the expiry window, so its size is a
    function of players on court rather than of video length.
    """

    def __init__(self, cfg: Optional[dict] = None):
        self.policy = AssociationPolicy(cfg)
        self._support: Dict[int, dict] = {}
        self._shot_id: Optional[int] = None
        self.frame_index = -1
        self.counts = collections.Counter()
        self.rejection_reasons = collections.Counter()
        self.frames_evaluated = 0
        self.pairs_scored = 0

    # ------------------------------------------------------------------ eligibility
    def _eligible(self, player: dict) -> Tuple[bool, Optional[str]]:
        """
        Which player records may receive an association at all.

        A PREDICTED record is excluded by default and the reason is the same one that
        keeps pose off them: the detector did not see that player on that frame, so the
        box is a motion model's opinion about where they should be. Associating a real
        racket detection to an imagined box would manufacture evidence.
        """
        prov = str(player.get("provenance", ""))
        if prov == PROV_PREDICTED and not self.policy.allow_predicted_players:
            return False, R_PLAYER_PREDICTED
        if self.policy.require_confirmed_track and player.get("confirmed") is False:
            return False, R_PLAYER_NOT_CONFIRMED
        if not valid_box(player.get("bbox")):
            return False, R_INVALID_PLAYER_BOX
        return True, None

    @staticmethod
    def _pose_of(player: dict):
        """(keypoints, status) from either published pose shape, or (None, None).

        The gated shape is an object carrying `status` and possibly-null `keypoints`;
        the legacy shape is a bare keypoint list. Both are read, neither is required."""
        pose = player.get("pose")
        if not isinstance(pose, dict):
            return None, None
        return pose.get("keypoints"), pose.get("status")

    # ---------------------------------------------------------------------- one frame
    def associate(self, players: Sequence[dict], rackets: Sequence[dict],
                  frame_index: int, shot_id: Optional[int] = None,
                  is_shot_boundary: bool = False) -> List[dict]:
        """
        One frame. Returns one association record per player, in the SAME ORDER.

        Never raises on data: an invalid box, a missing pose, a NaN coordinate and an
        empty frame all resolve to an explicit status. The caller's guard exists for
        programming errors, not for the inputs this method is specified to handle.
        """
        self.frame_index = int(frame_index)
        # STEP 5: a shot boundary invalidates every carried association. Across a cut the
        # camera changed, so "this player held a racket a moment ago" is a statement about
        # different footage. The tracker's own shot id changing has the same meaning.
        if is_shot_boundary or (self._shot_id is not None and shot_id != self._shot_id):
            self._support.clear()
        self._shot_id = shot_id

        if not self.policy.enabled:
            return [empty_record(NOT_EVALUATED, R_DISABLED) for _ in players]
        if not self.policy.usable:
            return [empty_record(NOT_EVALUATED, R_NOT_MEASURED) for _ in players]

        self.frames_evaluated += 1
        out = [None] * len(players)
        eligible: List[int] = []
        for i, p in enumerate(players):
            ok, why = self._eligible(p)
            if ok:
                eligible.append(i)
            else:
                out[i] = empty_record(NOT_EVALUATED, why)
                self.counts[NOT_EVALUATED] += 1

        usable_rackets = [(j, d) for j, d in enumerate(rackets)
                          if valid_box((d or {}).get("bbox"))]
        n_invalid = len(rackets) - len(usable_rackets)
        if not usable_rackets:
            reason = R_INVALID_RACKET_BOX if n_invalid else R_NO_RACKET_IN_FRAME
            for i in eligible:
                out[i] = empty_record(NONE, reason)
                self.counts[NONE] += 1
            self._expire(players)
            return out

        # ---- score every (racket, eligible player) pair inside the distance gate
        scored: Dict[Tuple[int, int], dict] = {}
        for j, det in usable_rackets:
            for i in eligible:
                p = players[i]
                geo = geometry_score(det["bbox"], p["bbox"],
                                     self.policy.tau_player_heights,
                                     self.policy.containment_weight)
                if geo is None:
                    continue
                if geo.gap_player_heights > float(self.policy.max_gap_player_heights):
                    continue                       # impossible candidate, rejected early
                kps, status = self._pose_of(p)
                pose = (pose_score(det["bbox"], kps, p["bbox"], status,
                                   self.policy.pose_tau_player_heights,
                                   self.policy.pose_min_keypoint_confidence)
                        if self.policy.use_pose else None)
                temporal = self._temporal_for(p)
                s, prov = self.policy.combine(geo, pose, temporal)
                if s is None:
                    continue
                self.pairs_scored += 1
                scored[(j, i)] = {"score": s, "geo": geo, "pose": pose,
                                  "temporal": temporal, "provenance": prov}

        decisions = self._assign(scored, usable_rackets, eligible)
        for i in eligible:
            out[i] = decisions[i]
            self.counts[decisions[i]["status"]] += 1
            if decisions[i]["reason"] not in (R_ACCEPTED,):
                self.rejection_reasons[decisions[i]["reason"]] += 1
        self._remember(players, decisions, eligible)
        self._expire(players)
        return out

    # ---------------------------------------------------- STEP 6 one-to-one assignment
    def _assign(self, scored, usable_rackets, eligible) -> Dict[int, dict]:
        """
        Resolve the whole board at once, with AMBIGUOUS and REJECTED as real outcomes.

        WHY NOT PER-RACKET ARGMAX. Independent per-racket matching lets two rackets both
        claim the same player, and lets a merely-good pair consume the player a much
        better pair needed. The Hungarian solution over the pairs that clear the
        acceptance threshold is the smallest change that makes the result depend on the
        whole frame rather than on iteration order.

        AMBIGUITY IS CHECKED PER RACKET AND BEFORE THE SOLVER'S OPINION IS USED. If a
        racket's two best players are within `ambiguity_margin`, that racket is ambiguous
        no matter what the global optimum preferred - the evidence for that particular
        racket genuinely does not separate two people, and a globally tidy assignment
        does not make it separate.
        """
        thr = float(self.policy.acceptance_threshold)
        margin = float(self.policy.ambiguity_margin)
        out: Dict[int, dict] = {}

        by_racket: Dict[int, List[Tuple[float, int]]] = collections.defaultdict(list)
        for (j, i), v in scored.items():
            by_racket[j].append((v["score"], i))

        ambiguous_players: Dict[int, Tuple[int, dict]] = {}
        accepted_pairs: Dict[Tuple[int, int], dict] = {}
        for j, rows in by_racket.items():
            rows.sort(key=lambda t: -t[0])
            best_s, best_i = rows[0]
            if best_s < thr:
                continue                                   # no candidate clears the bar
            if len(rows) > 1 and (best_s - rows[1][0]) < margin:
                # BOTH tied candidates learn that they were tied. Telling only the winner
                # would leave the runner-up reporting a bare NONE, which reads as "no
                # racket was near me" when the truth is "a racket was equally near us".
                for _s, i in rows[:2]:
                    ambiguous_players[i] = (j, scored[(j, i)])
                continue
            accepted_pairs[(j, best_i)] = scored[(j, best_i)]

        matched: Dict[int, int] = {}
        if accepted_pairs:
            rows = sorted({i for _j, i in accepted_pairs})
            cols = sorted({j for j, _i in accepted_pairs})
            big = 1e6
            cost = [[big] * len(cols) for _ in rows]
            for (j, i), v in accepted_pairs.items():
                cost[rows.index(i)][cols.index(j)] = 1.0 - float(v["score"])
            try:
                import numpy as np
                from scipy.optimize import linear_sum_assignment
                ri, ci = linear_sum_assignment(np.asarray(cost, float))
                sol = list(zip(ri.tolist(), ci.tolist()))
            except ImportError:                                  # pragma: no cover
                sol = _greedy(cost)
            for r, c in sol:
                if cost[r][c] < big / 2:
                    matched[rows[r]] = cols[c]

        for i in eligible:
            if i in ambiguous_players:
                j, v = ambiguous_players[i]
                out[i] = self._record(AMBIGUOUS, j, None, v, R_AMBIGUOUS_MARGIN)
                continue
            if i in matched:
                j = matched[i]
                v = accepted_pairs[(j, i)]
                out[i] = self._record(ASSOCIATED, j, v["score"], v, R_ACCEPTED)
                continue
            # Not matched. Say WHICH kind of not-matched it was, from what was scored.
            mine = [(v["score"], j) for (j, ii), v in scored.items() if ii == i]
            if not mine:
                out[i] = empty_record(NONE, R_NO_CANDIDATE_IN_GATE)
                continue
            mine.sort(key=lambda t: -t[0])
            s, j = mine[0]
            v = scored[(j, i)]
            if s < thr:
                out[i] = self._record(REJECTED, j, s, v, R_BELOW_THRESHOLD)
            else:
                # cleared the bar for some racket, but that racket went to a better player
                out[i] = self._record(REJECTED, j, s, v, R_TAKEN_BY_BETTER)
        return out

    @staticmethod
    def _record(status, racket_id, score, v, reason) -> dict:
        return {
            "status": status,
            "racket_detection_id": None if racket_id is None else int(racket_id),
            "association_score": None if score is None else round(float(score), 4),
            "evidence": {
                "bbox_geometry": v["geo"].to_dict() if v.get("geo") else None,
                "pose_geometry": v["pose"].to_dict() if v.get("pose") else None,
                "temporal_consistency": (v["temporal"].to_dict()
                                         if v.get("temporal") else None),
            },
            "reason": reason,
            "provenance": v.get("provenance", P_NONE),
        }

    # ---------------------------------------------------------------- STEP 5 temporal
    def _temporal_for(self, player: dict) -> Optional[TemporalEvidence]:
        """
        Support from THIS track's own recent accepted associations, or None.

        Returns None - never a zero - when there is no history, because "this player has
        not been seen holding a racket" and "this player was recently seen holding one"
        are different facts and only the second is evidence. Temporal support can only
        reinforce a geometric candidate that already exists; it never creates one, which
        is the rule that stops a stale association outliving its evidence.
        """
        if not self.policy.use_temporal:
            return None
        tid = player.get("local_track_id")
        rec = self._support.get(tid)
        if rec is None:
            return None
        age = self.frame_index - int(rec["frame"])
        if age < 0 or age > int(self.policy.temporal_expiry_frames):
            return None
        decay = 1.0 - (age / max(float(self.policy.temporal_expiry_frames), 1e-6))
        return TemporalEvidence(frames_since=age, supported=True,
                                score=min(max(decay, 0.0), 1.0))

    def _remember(self, players, decisions, eligible):
        for i in eligible:
            d = decisions[i]
            if d["status"] != ASSOCIATED:
                continue
            tid = players[i].get("local_track_id")
            if tid is not None:
                self._support[tid] = {"frame": self.frame_index,
                                      "racket_detection_id": d["racket_detection_id"]}

    def _expire(self, players):
        """Bounded by construction: a support record survives only while its track is
        live AND inside the expiry window. Both are checked every frame, so the map
        cannot outgrow the number of players on court."""
        live = {p.get("local_track_id") for p in players}
        limit = int(self.policy.temporal_expiry_frames)
        for tid in list(self._support):
            if tid not in live or (self.frame_index
                                   - self._support[tid]["frame"]) > limit:
                self._support.pop(tid, None)

    # ------------------------------------------------------------------------ stats
    def stats(self) -> dict:
        return {
            **self.policy.to_dict(),
            "frames_evaluated": int(self.frames_evaluated),
            "pairs_scored": int(self.pairs_scored),
            "status_counts": {k: int(v) for k, v in sorted(self.counts.items())},
            "reason_counts": {k: int(v) for k, v
                              in sorted(self.rejection_reasons.items())},
            "temporal_support_held": len(self._support),
            "bounded": True,
        }


def _greedy(cost):                                                   # pragma: no cover
    """Fallback when scipy is absent. Still one-to-one, never independent per-racket."""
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
