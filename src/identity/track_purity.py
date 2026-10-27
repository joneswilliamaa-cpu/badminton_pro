"""
TRACK PURITY - is this tracking unit one person?

WHY THIS IS A COMPONENT AND NOT A THRESHOLD
    One ByteTrack track can hold two people. On the two development clips the labels record
    44 identity changes INSIDE raw tracks (30 on `heldout_compilation_560`, 14 on
    `upload_85833c4c32`), 39 of them between same-kit teammates; the validation and
    regression clips have none. Every stage above the tracker - V4's stitching, V5/V5.1's
    cross-cut chains, V6's jersey naming - treats a tracking unit as one person and has no
    way to ask whether it is. F-V6-1 is what that costs: a jersey read that was CORRECT for
    the frames it read was applied to a chain containing two men, and a same-kit exclusion
    then handed the teammate's identity away by elimination.

WHY IT SCORES INSTEAD OF SPLITTING
    `scripts/player_identity_purity_probe.py` measured what a change-point detector can do
    here. Local appearance separates these changes well (lower-body AUC 0.910 / 0.959, shirt
    0.860 / 0.935) - far better than it separates the same teammates ACROSS a camera cut
    (0.56), because a local comparison keeps lighting, scale and camera fixed.

    But the base rate defeats splitting: 30 positives against 8,845 scorable negatives. The
    best precision at usable recall is 0.07 - finding 21 of 30 real changes costs 318
    spurious splits on a clip with 25 tracks, which is the fragmentation section 8 of the
    brief forbids. And recall can never be complete: of the two swaps on the chain that
    caused F-V6-1, one has NO appearance evidence at all in either window.

    So this analyzer's product is a STATE and a SCORE, and its effect is to withhold
    privileges from a unit it cannot vouch for. `split` exists and defaults to False.

    The kinematic signals V4 already splits on - foot-point jump, court jump, frame gap - are
    recorded here but carry NO vote. They are at or below chance for this failure (`jump_h`
    AUC 0.449): a tracker swaps people when they are close together and slow, which is
    exactly when the foot point does not jump. They remain decisive for the TELEPORT failure,
    which `build_tracklets` already owns.

TRACK_UNCERTAIN IS NOT TRACK_PURE
    A unit whose purity could not be measured is `TRACK_UNCERTAIN` and loses the same
    privileges as an impure one. Treating unmeasurable purity as purity is precisely what
    produced F-V6-1.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from src.identity import player_identity as PI

# V5's evidence vocabulary, restated here so this module does not import V5
PI_MEASURED = "MEASURED"
PI_MISSING = "MISSING"
PI_UNAVAILABLE = "UNAVAILABLE"

# ---------------------------------------------------------------- states
TRACK_PURE = "TRACK_PURE"
TRACK_SUSPECT = "TRACK_SUSPECT"
TRACK_IMPURE = "TRACK_IMPURE"
TRACK_SEGMENTED = "TRACK_SEGMENTED"
TRACK_UNCERTAIN = "TRACK_UNCERTAIN"
PURITY_STATES = (TRACK_PURE, TRACK_SUSPECT, TRACK_IMPURE, TRACK_SEGMENTED, TRACK_UNCERTAIN)

# TWO SETS, BECAUSE THE PRIVILEGES ARE NOT SYMMETRIC.
#
# ADVERSE        purity was measured and came back bad.
# NOT_ESTABLISHED  purity is not positively known - bad, or not measurable at all.
#
# To GRANT a high-stakes privilege that propagates and cannot be undone - giving a player a
# NAME, or handing an identity over by ELIMINATION - purity must be positively established.
# Absence of evidence is not enough. That asymmetry is the F-V6-1 lesson: the chain that
# caused it was never shown to be pure, it was merely never shown to be impure.
#
# To REMOVE an already-guarded, incremental privilege - a gallery write, which passes five
# independent V5/V5.1 checks first - adverse evidence is required. Withholding it on absence
# of evidence would penalise a player for an unobservable: on `video5_s0` every one of 505
# boundaries is unmeasurable (too few appearance samples per window), and that clip's
# identity currently scores IDF1 0.862. Starving its gallery would be a regression caused by
# missing evidence, which is the same mistake as scoring absent OCR as a mismatch.
#
# This matrix was corrected AFTER the first purity benchmark measured the base rates
# (`purity_benchmark.json`): the original version gave TRACK_UNCERTAIN the same consequences
# as TRACK_IMPURE for all three privileges. See PLAYER_IDENTITY_TRACK_PURITY.md.
ADVERSE = (TRACK_SUSPECT, TRACK_IMPURE)
NOT_ESTABLISHED = (TRACK_SUSPECT, TRACK_IMPURE, TRACK_UNCERTAIN)
# Kept as the name earlier drafts used; "trusted" means purity is positively established.
NOT_TRUSTED = NOT_ESTABLISHED

# Channels that VOTE. All four are cosine similarities of the same kind on the same scale, so
# one threshold means the same thing for each. Pose distance and box-height ratio are
# recorded as corroborating evidence but do not vote: they live on different scales (a pose
# distance of 0.105 is a *positive*), and mixing scales under one threshold would make the
# vote count meaningless.
VOTE_CHANNELS = ("appearance", "shorts", "shins", "shoes")

DEFAULTS: Dict[str, Any] = {
    "enabled": True,
    # A window is a TIME SPAN, not an observation count. Appearance is embedded every
    # `appearance_encoder.stride_seconds` (0.2 s), so an 8-observation window holds 1-2 shirt
    # crops and its channel mean is essentially one crop.
    "window_frames": 45,
    "min_samples_per_side": 2,
    "stride": 3,                      # candidate boundaries; a change fires a run, not one
    # Measured operating points of the clustered sweep at a 45-frame window
    # (purity_probe_w45.json). 0.80 / 2 votes is the best-RECALL point whose marking cost is
    # acceptable; 0.70 / 2 votes is the best-PRECISION point on BOTH development clips
    # (0.385 and 0.294). The two tiers differ in ACTION, not only in severity: only an
    # IMPURE run may ever cut a track, and only when `split` is turned on.
    "suspect_similarity": 0.80,
    "impure_similarity": 0.70,
    "min_votes": 2,
    "min_measured_channels": 2,
    "persistence": 2,
    "split": False,
    "min_segment_observations": 6,
}


def merge(cfg: Optional[dict]) -> dict:
    out = dict(DEFAULTS)
    for k, v in (cfg or {}).items():
        if k in out:
            out[k] = v
    return out


def validate(cfg: dict) -> dict:
    """A misconfiguration is a hard error, never a silent fallback."""
    c = merge(cfg)
    if not 0.0 <= c["impure_similarity"] <= c["suspect_similarity"] <= 1.0:
        raise PI.PlayerIdentityError(
            "purity: 0 <= impure_similarity <= suspect_similarity <= 1")
    if c["window_frames"] < 2 or c["min_samples_per_side"] < 1 or c["stride"] < 1:
        raise PI.PlayerIdentityError(
            "purity: window_frames >= 2, min_samples_per_side >= 1, stride >= 1")
    if c["min_votes"] < 1 or c["min_measured_channels"] < 1 or c["persistence"] < 1:
        raise PI.PlayerIdentityError(
            "purity: min_votes, min_measured_channels and persistence >= 1")
    if c["min_votes"] > len(VOTE_CHANNELS):
        raise PI.PlayerIdentityError(
            f"purity: min_votes <= {len(VOTE_CHANNELS)} (the voting channels)")
    return c


# ---------------------------------------------------------------- window evidence
def _channel(obs: Sequence[Any], name: str) -> Optional[np.ndarray]:
    if name == "appearance":
        es = [o.app for o in obs if o.app is not None]
    else:
        es = [o.low[name] for o in obs if o.low and o.low.get(name) is not None]
    return PI._mean_unit(es) if es else None


def _count(obs: Sequence[Any], name: str) -> int:
    if name == "appearance":
        return sum(1 for o in obs if o.app is not None)
    return sum(1 for o in obs if o.low and o.low.get(name) is not None)


def _profile(obs: Sequence[Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"n": len(obs)}
    for ch in VOTE_CHANNELS:
        out[ch] = _channel(obs, ch)
        out[f"n_{ch}"] = _count(obs, ch)
    vs = [o.pose_vec for o in obs if o.pose_vec is not None]
    out["pose"] = np.median(np.stack(vs), axis=0) if vs else None
    hs = [o.h for o in obs]
    out["h"] = float(np.median(hs)) if hs else None
    fac = {}
    for o in obs:
        if o.facing:
            fac[o.facing] = fac.get(o.facing, 0) + 1
    out["facing"] = max(fac, key=fac.get) if fac else None
    return out


class ChangePoint:
    """One candidate boundary, with the evidence that produced its verdict."""

    __slots__ = ("frame", "index", "similarity", "votes", "measured", "channels",
                 "corroboration", "fires_suspect", "fires_impure")

    def __init__(self, frame: int, index: int, similarity: Optional[float], votes: int,
                 measured: int, channels: dict, corroboration: dict,
                 fires_suspect: bool, fires_impure: bool):
        self.frame = int(frame)
        self.index = int(index)
        self.similarity = similarity
        self.votes = int(votes)
        self.measured = int(measured)
        self.channels = channels
        self.corroboration = corroboration
        self.fires_suspect = bool(fires_suspect)
        self.fires_impure = bool(fires_impure)

    def record(self) -> dict:
        return {"frame": self.frame, "agreement": self.similarity, "votes": self.votes,
                "measured_channels": self.measured, "channels": self.channels,
                "corroboration": self.corroboration,
                "fires": (TRACK_IMPURE if self.fires_impure else
                          TRACK_SUSPECT if self.fires_suspect else None)}


class TrackPurityAnalyzer:
    """
    analyze / detect_change_points / segment / confidence / evidence.

    Stateless with respect to the data: every call takes the observations it works on, so a
    test can drive one boundary at a time and the production pass can reuse one instance.
    """

    def __init__(self, cfg: Optional[dict] = None, fps: float = 30.0):
        self.cfg = validate(cfg)
        self.fps = float(fps) if fps and fps > 0 else 30.0
        self.stats: Dict[str, int] = {s: 0 for s in PURITY_STATES}
        self.stats["change_points"] = 0
        self.stats["splits"] = 0
        self.stats["boundaries_examined"] = 0
        self.stats["boundaries_unmeasurable"] = 0

    # ------------------------------------------------------------------ change points
    def detect_change_points(self, obs: Sequence[Any]) -> List[ChangePoint]:
        """Candidate boundaries of one observation sequence, in frame order.

        A channel with no sample does not vote: missing evidence is never evidence of a
        change. A boundary with fewer than `min_measured_channels` measured channels cannot
        fire at all - an unreadable pair of windows must not become a verdict.
        """
        c = self.cfg
        real = [o for o in obs if o.real]
        out: List[ChangePoint] = []
        if len(real) < 2:
            return out
        w = int(c["window_frames"])
        need = int(c["min_samples_per_side"])
        for i in range(1, len(real), max(1, int(c["stride"]))):
            fl, fr = real[i - 1].frame, real[i].frame
            left = [o for o in real[:i] if fl - o.frame < w]
            right = [o for o in real[i:] if o.frame - fr < w]
            if not left or not right:
                continue
            self.stats["boundaries_examined"] += 1
            L, R = _profile(left), _profile(right)
            channels: Dict[str, Any] = {}
            sims: List[float] = []
            votes_s = votes_i = 0
            for ch in VOTE_CHANNELS:
                if L[ch] is None or R[ch] is None or \
                        min(L[f"n_{ch}"], R[f"n_{ch}"]) < need:
                    channels[ch] = {"state": PI_MISSING, "value": None,
                                    "samples": [L[f"n_{ch}"], R[f"n_{ch}"]]}
                    continue
                v = PI._cos01(L[ch], R[ch])
                if v is None:
                    channels[ch] = {"state": PI_MISSING, "value": None,
                                    "samples": [L[f"n_{ch}"], R[f"n_{ch}"]]}
                    continue
                channels[ch] = {"state": PI_MEASURED, "value": round(float(v), 4),
                                "samples": [L[f"n_{ch}"], R[f"n_{ch}"]]}
                sims.append(float(v))
                votes_s += v <= c["suspect_similarity"]
                votes_i += v <= c["impure_similarity"]
            measured = len(sims)
            # corroborating evidence: recorded for the operator, never a vote (see header)
            corro = {
                "pose_distance": (round(float(np.mean(np.abs(L["pose"] - R["pose"]))), 4)
                                  if L["pose"] is not None and R["pose"] is not None
                                  else None),
                "height_log_ratio": (round(abs(math.log(max(1e-6, R["h"] / L["h"]))), 4)
                                     if L["h"] and R["h"] else None),
                "facing_change": (None if L["facing"] is None or R["facing"] is None
                                  else L["facing"] != R["facing"]),
                "foot_jump_box_heights": round(
                    math.hypot(real[i].foot_img[0] - real[i - 1].foot_img[0],
                               real[i].foot_img[1] - real[i - 1].foot_img[1])
                    / ((real[i - 1].h + real[i].h) / 2.0), 4),
                "frame_gap": fr - fl,
                "note": "recorded, not voted: at or below chance for this failure",
            }
            if measured < int(c["min_measured_channels"]):
                self.stats["boundaries_unmeasurable"] += 1
                out.append(ChangePoint(fr, i, None, 0, measured, channels, corro,
                                       False, False))
                continue
            agree = float(np.mean(sims))
            cp = ChangePoint(fr, i, round(agree, 4), votes_s, measured, channels, corro,
                             votes_s >= int(c["min_votes"]),
                             votes_i >= int(c["min_votes"]))
            out.append(cp)
        return out

    # ------------------------------------------------------------------ persistence
    def _runs(self, points: List[ChangePoint], impure: bool) -> List[List[ChangePoint]]:
        """Maximal runs of ADJACENT firing candidates, kept only if long enough.

        Adjacent candidates share most of their windows, so one real discontinuity fires a
        run while noise fires a single point. `persistence` is therefore a temporal-support
        rule, which is what section 7 of the brief asks for: never act on one boundary.
        """
        runs, cur = [], []
        for p in points:
            if (p.fires_impure if impure else p.fires_suspect):
                cur.append(p)
            elif cur:
                runs.append(cur)
                cur = []
        if cur:
            runs.append(cur)
        return [r for r in runs if len(r) >= int(self.cfg["persistence"])]

    # ------------------------------------------------------------------ public API
    def confidence(self, obs: Sequence[Any]) -> Optional[float]:
        """Purity score: the lowest channel agreement any measurable boundary shows.

        None when no boundary of this unit could be measured at all - which is a different
        answer from 1.0 and must stay different.
        """
        pts = [p for p in self.detect_change_points(obs) if p.similarity is not None]
        return min((p.similarity for p in pts), default=None) if pts else None

    def evidence(self, obs: Sequence[Any]) -> dict:
        return self.analyze(None, obs)["evidence"]

    def analyze(self, unit_id: Optional[str], obs: Sequence[Any],
                track_id: Optional[int] = None, segmented: bool = False) -> dict:
        """The purity report for one unit (a raw track, a tracklet, or a chain's own obs)."""
        pts = self.detect_change_points(obs)
        measurable = [p for p in pts if p.similarity is not None]
        imp = self._runs(pts, True)
        sus = self._runs(pts, False)
        real = [o for o in obs if o.real]
        if not measurable:
            state = TRACK_UNCERTAIN
            why = ("no boundary of this unit had enough measured channels; purity is "
                   "UNVERIFIED, which is not the same as pure")
        elif imp:
            state, why = TRACK_IMPURE, (
                f"{len(imp)} corroborated, persistent discontinuity below "
                f"{self.cfg['impure_similarity']}")
        elif sus:
            state, why = TRACK_SUSPECT, (
                f"{len(sus)} corroborated, persistent discontinuity below "
                f"{self.cfg['suspect_similarity']}")
        elif segmented:
            state, why = TRACK_SEGMENTED, "a piece of a track this analyzer cut"
        else:
            state, why = TRACK_PURE, "no corroborated persistent discontinuity"
        if segmented and state == TRACK_PURE:
            state = TRACK_SEGMENTED
        score = min((p.similarity for p in measurable), default=None)
        self.stats[state] = self.stats.get(state, 0) + 1
        self.stats["change_points"] += len(imp) + len(sus)
        firing = [p for r in (imp + sus) for p in r]
        return {
            "track_id": track_id,
            "track_segment_id": unit_id,
            "start_frame": real[0].frame if real else None,
            "end_frame": real[-1].frame if real else None,
            "purity_score": score,
            "purity_state": state,
            "trusted": state not in NOT_TRUSTED,
            "why": why,
            "evidence": {
                "boundaries_examined": len(pts),
                "boundaries_measurable": len(measurable),
                "observations": len(real),
                "impure_runs": [[p.frame for p in r] for r in imp],
                "suspect_runs": [[p.frame for p in r] for r in sus],
                # the worst few boundaries, so a reader can check the verdict by eye
                "worst_boundaries": [p.record() for p in sorted(
                    measurable, key=lambda p: p.similarity)[:3]],
                "firing_boundaries": [p.record() for p in firing[:8]],
                "thresholds": {k: self.cfg[k] for k in (
                    "window_frames", "min_samples_per_side", "suspect_similarity",
                    "impure_similarity", "min_votes", "min_measured_channels",
                    "persistence", "split")},
            },
        }

    def segment(self, obs: Sequence[Any]) -> List[tuple]:
        """Pieces of one unit. `[(obs, reason)]`, exactly one piece when splitting is off.

        A cut is made only at the centre of a persistent IMPURE run - the high-precision
        operating point - and only when both sides keep at least `min_segment_observations`
        real observations. A split that leaves a stub is not a split, it is fragmentation.
        """
        real = [o for o in obs if o.real]
        if not self.cfg["split"] or len(real) < 2:
            return [(list(obs), None)]
        runs = self._runs(self.detect_change_points(obs), True)
        if not runs:
            return [(list(obs), None)]
        frames = sorted(r[len(r) // 2].frame for r in runs)
        pieces, rest, why = [], list(obs), None
        for f in frames:
            head = [o for o in rest if o.frame < f]
            tail = [o for o in rest if o.frame >= f]
            if sum(o.real for o in head) < int(self.cfg["min_segment_observations"]) or \
                    sum(o.real for o in tail) < int(self.cfg["min_segment_observations"]):
                continue
            pieces.append((head, why))
            rest, why = tail, "PURITY_CHANGE_POINT"
            self.stats["splits"] += 1
        pieces.append((rest, why))
        return [(p, w) for p, w in pieces if p]

    def summary(self) -> dict:
        return {"states": {s: int(self.stats.get(s, 0)) for s in PURITY_STATES},
                "change_points": int(self.stats["change_points"]),
                "splits": int(self.stats["splits"]),
                "boundaries_examined": int(self.stats["boundaries_examined"]),
                "boundaries_unmeasurable": int(self.stats["boundaries_unmeasurable"]),
                "split_enabled": bool(self.cfg["split"]),
                "voting_channels": list(VOTE_CHANNELS),
                "not_trusted_states": list(NOT_TRUSTED),
                "thresholds": dict(self.cfg)}


# ---------------------------------------------------------------- privileges
def may_write_gallery(state: Optional[str]) -> bool:
    """Sections 23 / 24. Removed only on ADVERSE evidence: the write already passes V5's
    confidence, class and contamination checks and V5.1's exclusion, post-cut and
    closer-to-teammate refusals. Unmeasurable purity does not veto it, because that would
    penalise a player for an unobservable."""
    return state not in ADVERSE


def may_name_player(state: Optional[str]) -> bool:
    """F-V6-1's CAUSE. A name decides every later comparison for that player, so it is
    granted only where purity is positively established."""
    return state not in NOT_ESTABLISHED


def may_anchor_exclusion(state: Optional[str]) -> bool:
    """F-V6-1's CASCADE. An exclusion hands an identity over by elimination, which is sound
    only if the anchor really is one person - so it too needs purity established, not merely
    un-disproven."""
    return state not in NOT_ESTABLISHED


PRIVILEGES = {
    "write_gallery": {"removed_by": list(ADVERSE),
                      "why": "already guarded; incremental; absence of evidence must not "
                             "penalise"},
    "name_player": {"requires_established_purity": True,
                    "removed_by": list(NOT_ESTABLISHED),
                    "why": "a name propagates to every later decision (F-V6-1 cause)"},
    "anchor_exclusion": {"requires_established_purity": True,
                         "removed_by": list(NOT_ESTABLISHED),
                         "why": "elimination is only sound on a pure anchor (F-V6-1 "
                                "cascade)"},
}


def unavailable(reason: str) -> dict:
    """The report a disabled or failed analyzer produces: UNCERTAIN, never PURE."""
    return {"track_id": None, "track_segment_id": None, "start_frame": None,
            "end_frame": None, "purity_score": None, "purity_state": TRACK_UNCERTAIN,
            "trusted": False, "why": reason, "evidence": {"reason": reason}}
