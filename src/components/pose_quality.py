"""
The production POSE QUALITY GATE: what a downstream module is allowed to believe.

WHY A GATE AND NOT A CONFIDENCE NUMBER
    The measured accuracy of this pose model is not uniform across the skeleton, across
    the court, or across the left/right labels, and a single scalar hides all three:

        wrists       PCK@0.10 0.736 / 0.783, p90 error 64-71 px   (weakest, and the most
                     badminton-critical joints there are)
        left/right   ~13.5% of persons are WHOLE-PERSON mirrored, and pose confidence
                     does not flag it (0.884 mirrored vs 0.895 not)
        far court    PCK@0.10 0.765 vs 0.835 near
        occlusion    NOT MEASURABLE - every ground-truth visibility flag in the corpus
                     is v=2, so there is no label to be right or wrong about

    A consumer handed `confidence: 0.89` would reasonably conclude the whole skeleton is
    89% trustworthy. It is not. So the gate publishes a STATUS, the evidence behind it,
    and two explicit lists - what may be consumed and what may not.

WHAT THIS MODULE IS NOT ALLOWED TO DO
    It does not repair a pose, it does not un-mirror sides, it does not infer near/far
    from image position, and it never invents a value. Every field it emits is either
    measured from the keypoints it was handed or an explicit null.

    In particular there is NO `left_right_confidence`. Building one out of pose
    confidence would be fabricating the exact signal the measurement showed does not
    exist: mirrored persons are not less confident, they are differently labelled.

THRESHOLDS COME FROM A FILE, NOT FROM THIS SOURCE
    Every number that decides HIGH / MEDIUM / LOW is loaded from
    `pose_quality_thresholds.json`, which is produced by
    `scripts/calibrate_pose_quality.py` from the VALIDATION split only and carries its own
    decision lock. Hard-coding them here would make "the thresholds were not tuned on the
    frozen test" an assertion instead of a checkable property.
"""
from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

_HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
THRESHOLDS_PATH = os.path.join(_HERE, "pose_quality_thresholds.json")

# ------------------------------------------------------------------ status vocabulary
# Five states, deliberately not collapsible. NOT_ATTEMPTED and MISSING are different
# facts: one says the system chose not to look, the other says it looked and failed.
NOT_ATTEMPTED = "NOT_ATTEMPTED"
MISSING = "MISSING"
LOW = "LOW"
MEDIUM = "MEDIUM"
HIGH = "HIGH"
STATUSES = (HIGH, MEDIUM, LOW, MISSING, NOT_ATTEMPTED)
# Ordered worst-to-best, for capping.
_RANK = {LOW: 0, MEDIUM: 1, HIGH: 2}
_UNRANK = {v: k for k, v in _RANK.items()}

# --------------------------------------------------------------------- reason codes
# Every code below is emitted by a code path that CAN fire, and each one is observed at
# least once in the measured validation run recorded in POSE_QUALITY_GATE_VALIDATION_REPORT.
# A code that never fires would be documentation pretending to be a signal.
NOT_REAL_DETECTION = "NOT_REAL_DETECTION"
POSE_NOT_ENABLED = "POSE_NOT_ENABLED"
DEGENERATE_BOX = "DEGENERATE_BOX"
POSE_INFERENCE_FAILED = "POSE_INFERENCE_FAILED"
LOW_MEAN_CONFIDENCE = "LOW_MEAN_CONFIDENCE"
LOW_MINIMUM_CONFIDENCE = "LOW_MINIMUM_CONFIDENCE"
LOW_CRITICAL_LOWER_BODY_CONFIDENCE = "LOW_CRITICAL_LOWER_BODY_CONFIDENCE"
INVALID_SKELETON_GEOMETRY = "INVALID_SKELETON_GEOMETRY"
KEYPOINT_OUT_OF_BOUNDS = "KEYPOINT_OUT_OF_BOUNDS"
FAR_COURT = "FAR_COURT"
COURT_DISTANCE_UNKNOWN = "COURT_DISTANCE_UNKNOWN"
LEFT_RIGHT_UNRELIABLE = "LEFT_RIGHT_UNRELIABLE"
WRIST_CONFIDENCE_LOW = "WRIST_CONFIDENCE_LOW"
RECOVERED_PROVENANCE_CAP = "RECOVERED_PROVENANCE_CAP"

REASON_CODES = (
    NOT_REAL_DETECTION, POSE_NOT_ENABLED, DEGENERATE_BOX, POSE_INFERENCE_FAILED,
    LOW_MEAN_CONFIDENCE, LOW_MINIMUM_CONFIDENCE, LOW_CRITICAL_LOWER_BODY_CONFIDENCE,
    INVALID_SKELETON_GEOMETRY, KEYPOINT_OUT_OF_BOUNDS, FAR_COURT,
    COURT_DISTANCE_UNKNOWN, LEFT_RIGHT_UNRELIABLE, WRIST_CONFIDENCE_LOW,
    RECOVERED_PROVENANCE_CAP,
)

# The geometry sub-codes live inside `quality.geometry_failures` rather than becoming
# top-level reasons, so `INVALID_SKELETON_GEOMETRY` stays one thing a consumer can branch
# on while the diagnosis stays available.
GEOM_COLLAPSED = "SKELETON_COLLAPSED"
GEOM_TORSO_DEGENERATE = "TORSO_DEGENERATE"
GEOM_OUT_OF_BOUNDS = "KEYPOINT_OUT_OF_BOUNDS"
GEOMETRY_CODES = (GEOM_COLLAPSED, GEOM_TORSO_DEGENERATE, GEOM_OUT_OF_BOUNDS)

# A LIMB-RATIO CHECK WAS MEASURED AND DROPPED, not forgotten. Across 3,346 annotated
# train poses the thigh-to-torso ratio spans 0.00 to 29.58, because the corpus itself
# contains degenerate torso annotations (torso_length_norm reaches 0.0158). Any bound
# placed outside a real annotated pose would therefore sit outside [0, 59] and could
# never fire. Shipping it would have been a reason code that cannot occur, which is
# exactly what the brief forbids. `thigh_over_torso` is still MEASURED and published in
# the calibration record so the decision stays checkable.

# --------------------------------------------------------------------- court distance
NEAR = "NEAR"
FAR = "FAR"
UNKNOWN = "UNKNOWN"
COURT_DISTANCES = (NEAR, FAR, UNKNOWN)

# ------------------------------------------------------------------ feature vocabulary
# What a downstream module might want to do with a skeleton. The gate's whole job is to
# say which of these the MEASUREMENT supports for a given pose.
F_POSITION = "player_position"
F_MOVEMENT = "player_movement"
F_COURT_COVERAGE = "court_coverage"
F_LOWER_BODY = "lower_body_geometry"
F_FOOTWORK_ENVELOPE = "footwork_envelope"
F_FINE_FOOTWORK = "fine_footwork"
F_POSTURE = "torso_posture"
F_WRIST = "wrist_trajectory"
F_LEFT_RIGHT = "left_right_identity"
F_RACKET_HAND = "racket_hand_identity"
F_FOREHAND_BACKHAND = "forehand_backhand_classification"
F_SHUTTLE_CONTACT = "shuttle_contact_determination"
F_OCCLUSION = "occlusion_reasoning"

ALL_FEATURES = (F_POSITION, F_MOVEMENT, F_COURT_COVERAGE, F_LOWER_BODY,
                F_FOOTWORK_ENVELOPE, F_FINE_FOOTWORK, F_POSTURE, F_WRIST,
                F_LEFT_RIGHT, F_RACKET_HAND, F_FOREHAND_BACKHAND,
                F_SHUTTLE_CONTACT, F_OCCLUSION)

# PERMANENTLY RESTRICTED, at every quality level, until an independent measurement says
# otherwise. These are not "low confidence" features - they are features the evaluation
# actively showed this model cannot support:
#
#   wrist_trajectory        PCK@0.10 0.736/0.783, p90 error 64-71 px
#   left_right_identity     ~13.5% whole-person mirroring, unflagged by confidence
#   racket_hand_identity    depends on BOTH of the above
#   forehand_backhand       depends on left/right and on wrist position
#   shuttle_contact         depends on wrist position at a specific instant
#   occlusion_reasoning     NOT MEASURED - every GT visibility flag is v=2
#
# A HIGH quality label does NOT unlock any of them. That is the point of the gate.
ALWAYS_RESTRICTED = (F_WRIST, F_LEFT_RIGHT, F_RACKET_HAND, F_FOREHAND_BACKHAND,
                     F_SHUTTLE_CONTACT, F_OCCLUSION)

# EVERY FEATURE THE GATE EVER PERMITS IS SIDE-AGNOSTIC, and that is not a coincidence.
#
# A whole-person mirrored skeleton has the RIGHT SET of joint positions with the LABELS
# exchanged. Footwork extent, court coverage, movement and torso posture all read the set
# and are unaffected; anything that attributes a position to a NAMED side is wrong for
# ~13.5% of players. `fine_footwork` is permitted at HIGH as a side-agnostic series -
# step timing and stride extent - and per-side attribution of it is `left_right_identity`,
# which is restricted at every level. `capabilities()` is asserted against this set.
SIDE_DEPENDENT = (F_LEFT_RIGHT, F_RACKET_HAND, F_FOREHAND_BACKHAND, F_WRIST,
                  F_SHUTTLE_CONTACT)

# ------------------------------------------------------------------- keypoint indices
N_KP = 17
NOSE = 0
L_SHOULDER, R_SHOULDER = 5, 6
L_ELBOW, R_ELBOW = 7, 8
L_WRIST, R_WRIST = 9, 10
L_HIP, R_HIP = 11, 12
L_KNEE, R_KNEE = 13, 14
L_ANKLE, R_ANKLE = 15, 16
LOWER_BODY = (L_HIP, R_HIP, L_KNEE, R_KNEE, L_ANKLE, R_ANKLE)
WRISTS = (L_WRIST, R_WRIST)
CRITICAL_LOWER_BODY = LOWER_BODY


def _f(v) -> Optional[float]:
    """float -> rounded float; anything non-finite -> None. Nothing non-finite ships."""
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(x) else round(x, 4)


def _all_finite(keypoints, box_xyxy) -> bool:
    """Every coordinate, every confidence and every box side, finite and present."""
    try:
        if keypoints is None or len(keypoints) != N_KP or len(box_xyxy) != 4:
            return False
        for k in keypoints:
            if len(k) != 3 or not all(math.isfinite(float(v)) for v in k):
                return False
        x1, y1, x2, y2 = (float(v) for v in box_xyxy)
    except (TypeError, ValueError):
        return False
    return (all(math.isfinite(v) for v in (x1, y1, x2, y2))
            and x2 > x1 and y2 > y1)


# ------------------------------------------------------------------------- features
def pose_features(keypoints: Sequence[Tuple[float, float, float]],
                  box_xyxy: Sequence[float]) -> Dict[str, Optional[float]]:
    """
    Every scalar the gate reasons about, measured from ONE skeleton.

    Pure and deterministic. Used unchanged by the calibration script and by production,
    which is what makes a threshold selected offline mean the same thing online.

    Lengths are normalised by `max(box_width, box_height)` - the same quantity the PCK in
    the accuracy report uses - so a threshold reads the same on a near-court player 400 px
    tall and a far-court player 150 px tall.
    """
    kp = np.asarray([[k[0], k[1]] for k in keypoints], dtype=np.float64)
    cf = np.asarray([k[2] for k in keypoints], dtype=np.float64)
    x1, y1, x2, y2 = [float(v) for v in box_xyxy]
    bw, bh = x2 - x1, y2 - y1
    norm = max(bw, bh)
    if not math.isfinite(norm) or norm <= 0:
        norm = float("nan")

    def _seg(a, b):
        return float(np.linalg.norm(kp[a] - kp[b]))

    sh_mid = (kp[L_SHOULDER] + kp[R_SHOULDER]) / 2.0
    hip_mid = (kp[L_HIP] + kp[R_HIP]) / 2.0
    torso = float(np.linalg.norm(sh_mid - hip_mid))
    span = float(max(kp[:, 0].max() - kp[:, 0].min(), kp[:, 1].max() - kp[:, 1].min()))

    # How far OUTSIDE the player box the worst keypoint lands, as a fraction of norm.
    # Zero when every point is inside. A real skeleton does leave the box - a lunging
    # racket arm, a trailing foot - so this is a catastrophe detector, not a containment
    # rule, and its threshold is set from the measured ground-truth distribution.
    dx = np.maximum(np.maximum(x1 - kp[:, 0], kp[:, 0] - x2), 0.0)
    dy = np.maximum(np.maximum(y1 - kp[:, 1], kp[:, 1] - y2), 0.0)
    outside = float(np.max(np.sqrt(dx * dx + dy * dy)))

    # Thigh against torso. Both are rigid segments of the same body, so their ratio is
    # bounded by anatomy in a way that a single length is not - it survives the
    # foreshortening that makes any absolute limb length useless in a 2D projection.
    thigh = max(_seg(L_HIP, L_KNEE), _seg(R_HIP, R_KNEE))

    return {
        "mean_keypoint_confidence": _f(cf.mean()),
        "median_keypoint_confidence": _f(np.median(cf)),
        "minimum_keypoint_confidence": _f(cf.min()),
        "critical_lower_body_confidence": _f(cf[list(CRITICAL_LOWER_BODY)].mean()),
        "wrist_confidence": _f(cf[list(WRISTS)].mean()),
        "min_wrist_confidence": _f(cf[list(WRISTS)].min()),
        "box_norm_px": _f(norm),
        "torso_length_norm": _f(torso / norm),
        "shoulder_separation_norm": _f(_seg(L_SHOULDER, R_SHOULDER) / norm),
        "hip_separation_norm": _f(_seg(L_HIP, R_HIP) / norm),
        "keypoint_span_norm": _f(span / norm),
        "max_outside_box_norm": _f(outside / norm),
        "thigh_over_torso": _f(thigh / torso) if torso > 1e-6 else None,
    }


# ------------------------------------------------------------------------ thresholds
class Thresholds:
    """
    The operational half of `pose_quality_thresholds.json`.

    Loading is strict on purpose. A missing file, an unlocked file, or a file whose
    selection split is not "valid" is an error rather than a fallback to built-in
    numbers: a gate running on undocumented thresholds is worse than no gate, because it
    still stamps HIGH on things.
    """

    __slots__ = ("raw", "confidence", "geometry", "court", "path", "lock")

    def __init__(self, doc: dict, path: str = ""):
        self.raw = doc
        self.path = path
        self.lock = doc.get("decision_lock") or {}
        if not self.lock.get("locked"):
            raise ValueError(f"{path or 'thresholds'}: decision_lock.locked is not true - "
                             f"an unlocked threshold set must not run in production")
        if self.lock.get("selection_split") != "valid":
            raise ValueError(f"{path or 'thresholds'}: thresholds were selected on split "
                             f"{self.lock.get('selection_split')!r}; only 'valid' is "
                             f"permitted - the frozen test must not shape the policy")
        if self.lock.get("frozen_test_used_for_selection") is not False:
            raise ValueError(f"{path or 'thresholds'}: the lock does not assert that the "
                             f"frozen test was excluded from selection")
        self.confidence = doc["confidence"]
        self.geometry = doc["geometry"]
        self.court = doc["court"]

    @classmethod
    def load(cls, path: str = THRESHOLDS_PATH) -> "Thresholds":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f), path)

    def digest(self) -> dict:
        return {"path": os.path.basename(self.path) if self.path else None,
                "locked_at": self.lock.get("locked_at"),
                "selection_split": self.lock.get("selection_split"),
                "confidence": dict(self.confidence),
                "geometry": dict(self.geometry),
                "court": dict(self.court)}


# ------------------------------------------------------------------ capability matrix
def capabilities(status: str) -> Tuple[List[str], List[str]]:
    """
    (reliable, restricted) for one status - the two lists always partition ALL_FEATURES.

    THIS FUNCTION DELIBERATELY DOES NOT TAKE WRIST CONFIDENCE. A confident wrist is still
    a wrist with PCK@0.10 0.736/0.783 and a 64-71 px p90 error, so no per-frame signal can
    unlock wrist_trajectory. Wrist confidence decides only whether the pose additionally
    carries the WRIST_CONFIDENCE_LOW reason, which `evaluate` handles.
    """
    if status == HIGH:
        reliable = [F_POSITION, F_MOVEMENT, F_COURT_COVERAGE, F_LOWER_BODY,
                    F_FOOTWORK_ENVELOPE, F_FINE_FOOTWORK, F_POSTURE]
    elif status == MEDIUM:
        # Coarse whole-body quantities survive; anything depending on individual joint
        # placement does not. `fine_footwork` is exactly the line: an ankle 15 px out
        # does not move a court-coverage heat map, and does destroy a step-length series.
        reliable = [F_POSITION, F_MOVEMENT, F_COURT_COVERAGE, F_LOWER_BODY]
    else:
        # LOW / MISSING / NOT_ATTEMPTED: no pose-derived analytics at all.
        reliable = []
    restricted = [f for f in ALL_FEATURES if f not in reliable]
    return reliable, restricted


# ------------------------------------------------------------------------- the gate
class PoseQualityGate:
    """
    Turns one `PoseResult` plus its context into the published `pose` object.

    Stateless per call; the only state is aggregate counters for the run manifest. The
    same instance is safe to reuse across frames because nothing about frame N is retained
    into frame N+1 - a stale pose cannot be produced by a component that stores none.
    """

    def __init__(self, thresholds: Thresholds, enabled: bool = True,
                 emit_low_quality_keypoints: bool = False,
                 include_quality_metadata: bool = True,
                 recovered_max_status: Optional[str] = None):
        self.t = thresholds
        self.enabled = bool(enabled)
        self.emit_low_quality_keypoints = bool(emit_low_quality_keypoints)
        self.include_quality_metadata = bool(include_quality_metadata)
        if recovered_max_status is not None and recovered_max_status not in _RANK:
            raise ValueError(f"recovered_max_status must be one of {sorted(_RANK)} or "
                             f"null, got {recovered_max_status!r}")
        self.recovered_max_status = recovered_max_status
        self.counts: Dict[str, int] = {s: 0 for s in STATUSES}
        self.reason_counts: Dict[str, int] = {}

    # ------------------------------------------------------------------ geometry
    def _geometry(self, feat: dict) -> Tuple[Optional[bool], List[str]]:
        g = self.t.geometry
        fails: List[str] = []
        span = feat.get("keypoint_span_norm")
        torso = feat.get("torso_length_norm")
        out = feat.get("max_outside_box_norm")
        if span is None or torso is None or out is None:
            return None, fails
        if span < g["min_keypoint_span_norm"]:
            fails.append(GEOM_COLLAPSED)
        if torso < g["min_torso_length_norm"]:
            fails.append(GEOM_TORSO_DEGENERATE)
        if out > g["max_outside_box_norm"]:
            fails.append(GEOM_OUT_OF_BOUNDS)
        return (not fails), fails

    # -------------------------------------------------------------------- grading
    def _grade(self, feat: dict, geometry_valid: Optional[bool],
               geom_fails: List[str], court_distance: str,
               provenance: str) -> Tuple[str, List[str]]:
        """
        HIGH / MEDIUM / LOW, and every reason that shaped it.

        Order matters and is deliberate: geometry is a validity question and is decided
        first, then confidence grades what survived, then court distance and provenance
        may CAP the result. A cap never promotes.
        """
        c, reasons = self.t.confidence, []
        if geometry_valid is False:
            reasons.append(INVALID_SKELETON_GEOMETRY)
            if GEOM_OUT_OF_BOUNDS in geom_fails:
                reasons.append(KEYPOINT_OUT_OF_BOUNDS)
            return LOW, reasons

        mean_c = feat.get("mean_keypoint_confidence")
        min_c = feat.get("minimum_keypoint_confidence")
        low_c = feat.get("critical_lower_body_confidence")
        if mean_c is None or min_c is None or low_c is None:
            return LOW, [LOW_MEAN_CONFIDENCE]

        if mean_c < c["medium_mean"] or low_c < c["medium_critical_lower_body"]:
            if mean_c < c["medium_mean"]:
                reasons.append(LOW_MEAN_CONFIDENCE)
            if low_c < c["medium_critical_lower_body"]:
                reasons.append(LOW_CRITICAL_LOWER_BODY_CONFIDENCE)
            status = LOW
        elif (mean_c >= c["high_mean"] and low_c >= c["high_critical_lower_body"]
              and min_c >= c["high_minimum"]):
            status = HIGH
        else:
            status = MEDIUM
            if mean_c < c["high_mean"]:
                reasons.append(LOW_MEAN_CONFIDENCE)
            if low_c < c["high_critical_lower_body"]:
                reasons.append(LOW_CRITICAL_LOWER_BODY_CONFIDENCE)
            if min_c < c["high_minimum"]:
                reasons.append(LOW_MINIMUM_CONFIDENCE)

        # ---- caps. Selected from validation measurement, applied here and nowhere else.
        if court_distance == FAR:
            reasons.append(FAR_COURT)
            cap = self.t.court.get("far_max_status")
            if cap in _RANK:
                status = _UNRANK[min(_RANK[status], _RANK[cap])]
        elif court_distance == UNKNOWN:
            # A warning, never a downgrade. Most production frames have no valid court
            # (roughly two thirds, measured), and capping on UNKNOWN would delete the
            # quality signal from the majority of the footage for a reason that says
            # nothing about the pose.
            reasons.append(COURT_DISTANCE_UNKNOWN)

        if provenance == "recovered" and self.recovered_max_status in _RANK:
            reasons.append(RECOVERED_PROVENANCE_CAP)
            status = _UNRANK[min(_RANK[status], _RANK[self.recovered_max_status])]
        return status, reasons

    # ------------------------------------------------------------------- entry point
    def evaluate(self, pose_result, provenance: str, box_xyxy,
                 court_distance: str = UNKNOWN,
                 attempted: Optional[bool] = None) -> dict:
        """
        The published `pose` value for one player. Never None when the gate is on.

        `pose_result` is a `PoseResult` from the estimator, or None when the estimator
        itself threw (in which case the whole frame's poses are MISSING). `court_distance`
        must already be NEAR / FAR / UNKNOWN, derived from the VALIDATED homography by the
        caller - this module has no access to court geometry and will not guess.
        """
        if court_distance not in COURT_DISTANCES:
            raise ValueError(f"court_distance must be one of {COURT_DISTANCES}, got "
                             f"{court_distance!r}")

        # ---- the three non-graded outcomes, kept distinguishable
        if pose_result is None:
            # The component raised. It DID attempt this player.
            return self._emit(MISSING, True, None, {}, None, [], court_distance,
                              [POSE_INFERENCE_FAILED])
        st = getattr(pose_result, "status", None)
        if st == "skipped_provenance":
            return self._emit(NOT_ATTEMPTED, False, None, {}, None, [], court_distance,
                              [NOT_REAL_DETECTION])
        if st == "skipped_degenerate_box":
            return self._emit(NOT_ATTEMPTED, False, None, {}, None, [], court_distance,
                              [DEGENERATE_BOX])
        if not getattr(pose_result, "ok", False):
            return self._emit(MISSING, True, None, {}, None, [], court_distance,
                              [POSE_INFERENCE_FAILED])
        if not _all_finite(pose_result.keypoints, box_xyxy):
            # The estimator already rejects non-finite output, so nothing production
            # produces should land here. It is still checked, because the gate is the
            # last thing between a skeleton and the JSON: a NaN that got this far would
            # otherwise be published as a coordinate, and `NaN` is not valid JSON.
            return self._emit(MISSING, True, None, {}, None, [], court_distance,
                              [POSE_INFERENCE_FAILED])

        feat = pose_features(pose_result.keypoints, box_xyxy)
        geometry_valid, geom_fails = self._geometry(feat)
        status, reasons = self._grade(feat, geometry_valid, geom_fails, court_distance,
                                      provenance)

        wrist_c = feat.get("min_wrist_confidence")
        wrist_ok = (wrist_c is not None
                    and wrist_c >= self.t.confidence["wrist_usable_minimum"])
        if not wrist_ok:
            reasons.append(WRIST_CONFIDENCE_LOW)
        # ALWAYS, at every level, including HIGH. See ALWAYS_RESTRICTED.
        reasons.append(LEFT_RIGHT_UNRELIABLE)

        return self._emit(status, True, pose_result, feat, geometry_valid, geom_fails,
                          court_distance, reasons)

    def not_attempted(self, reason: str = POSE_NOT_ENABLED,
                      court_distance: str = UNKNOWN) -> dict:
        """The value for a player the module never looked at."""
        return self._emit(NOT_ATTEMPTED, False, None, {}, None, [], court_distance,
                          [reason])

    # ------------------------------------------------------------------- emission
    def _emit(self, status, attempted, pose_result, feat, geometry_valid, geom_fails,
              court_distance, reasons) -> dict:
        self.counts[status] = self.counts.get(status, 0) + 1
        seen, ordered = set(), []
        for r in reasons:
            if r not in seen:
                seen.add(r)
                ordered.append(r)
                self.reason_counts[r] = self.reason_counts.get(r, 0) + 1

        reliable, restricted = capabilities(status)
        keypoints = model = source = None
        if pose_result is not None and getattr(pose_result, "ok", False):
            publish = status != LOW or self.emit_low_quality_keypoints
            if publish:
                rec = pose_result.to_record()
                keypoints = rec["keypoints"]
                model = rec["model"]
                source = rec["source"]

        out = {
            "status": status,
            "attempted": bool(attempted),
            "keypoints": keypoints,
            "model": model,
            "source": source,
        }
        if self.include_quality_metadata:
            out["quality"] = {
                # A single scalar IS published - but only alongside the parts, and only
                # as the mean keypoint confidence it actually is. It is not a probability
                # that the pose is correct, and it says nothing about left/right.
                "overall_score": feat.get("mean_keypoint_confidence"),
                "mean_keypoint_confidence": feat.get("mean_keypoint_confidence"),
                "median_keypoint_confidence": feat.get("median_keypoint_confidence"),
                "minimum_keypoint_confidence": feat.get("minimum_keypoint_confidence"),
                "critical_lower_body_confidence": feat.get(
                    "critical_lower_body_confidence"),
                "wrist_confidence": feat.get("wrist_confidence"),
                "geometry_valid": geometry_valid,
                "geometry_failures": list(geom_fails),
                "court_distance": court_distance,
                # NEVER true. There is no validated method for establishing physical
                # sides from this model, and pose confidence does not separate the
                # mirrored persons from the rest.
                "left_right_reliable": False,
                "occlusion_measured": False,
                "reliable_features": reliable,
                "restricted_features": restricted,
                "reasons": ordered,
            }
        return out

    # ---------------------------------------------------------------------- stats
    def stats(self) -> dict:
        total = sum(self.counts.values())
        graded = self.counts[HIGH] + self.counts[MEDIUM] + self.counts[LOW]
        attempted = graded + self.counts[MISSING]
        return {
            "enabled": self.enabled,
            "counts": dict(self.counts),
            "records_seen": total,
            "attempted": attempted,
            "graded": graded,
            "high_share_of_attempted": (round(self.counts[HIGH] / attempted, 4)
                                        if attempted else None),
            "high_share_of_all_records": (round(self.counts[HIGH] / total, 4)
                                          if total else None),
            "reason_counts": dict(sorted(self.reason_counts.items())),
            "thresholds": self.t.digest(),
            "recovered_max_status": self.recovered_max_status,
            "emit_low_quality_keypoints": self.emit_low_quality_keypoints,
        }


# --------------------------------------------------------------------- court helper
def court_distance_from_position(court_y_m: Optional[float],
                                 net_y_m: float = 6.70) -> str:
    """
    NEAR / FAR from a VALIDATED court coordinate, or UNKNOWN.

    The only permitted source is the court model's own homography output. Image
    y-position is deliberately not accepted: with a moving broadcast camera it tracks the
    tilt as much as the player, and it is precisely the guess the brief forbids.
    """
    if court_y_m is None:
        return UNKNOWN
    try:
        y = float(court_y_m)
    except (TypeError, ValueError):
        return UNKNOWN
    if not math.isfinite(y):
        return UNKNOWN
    return NEAR if y < net_y_m else FAR
