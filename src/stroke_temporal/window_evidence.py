"""
Evidence accounting for one stroke window: which of the 31 x 104 values were MEASURED, and
whether the window itself is sound - WITHOUT changing the frozen feature contract.

    validity_mask(features, ...)      -> (31, 104) bool, `stroke_feature_validity/1`
    assess(...)                       -> window integrity + validity summary,
                                         `stroke_window_evidence/1`

WHY A SIDECAR AND NOT A NEW FEATURE BUILDER
    `src/stroke/feature_builder.py` (`stroke_temporal_features/1`) is byte-pinned by the stroke
    pipeline fingerprint and is what every existing checkpoint was fitted on. Its tensor is left
    exactly as it is. What it cannot say, this module says beside it:

    1. MISSING vs ZERO. The builder writes 0.0 for an absent joint position, an absent velocity
       and - most dangerously - for `interaction.shuttle_to_nearest_wrist` when no wrist is
       visible, which reads as "shuttle exactly at the wrist". Only player / shuttle / opponent
       carry a `*_present` flag. The mask below derives, for EVERY column, whether the value was
       measured, from the presence flags and per-keypoint visibilities the tensor already holds
       and the builder's own differencing rule. Derivable rules only; where v1 cannot tell
       (a visible keypoint whose court projection failed), the residual is documented, not
       guessed.
    2. THE WINDOW ITSELF. The builder works on frame indices with a constant dt and one court.
       It never sees a camera cut, a frame missing from the analysis, a presentation-timestamp
       gap, or a window running off either end of the analysis. `assess` checks each and
       returns reasons. A blocking reason means the window must not be classified.

NO THRESHOLD IS TUNED HERE
    The blocking rules are structural (a cut, a gap, frames outside the analysis, no reliable
    time at the contact). Coverage fractions are REPORTED, never compared with a number, because
    choosing such a number is calibration and needs approved development data.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np

from src.stroke import feature_builder as FB
from src.stroke.court_frame import KEYPOINT_NAMES

VALIDITY_VERSION = "stroke_feature_validity/1"
WINDOW_EVIDENCE_VERSION = "stroke_window_evidence/1"
FEATURE_CONTRACT = FB.SCHEMA_VERSION

# blocking reasons: the window is not classified
W_BEFORE_ANALYSIS = "WINDOW_STARTS_BEFORE_ANALYSIS"
W_AFTER_ANALYSIS = "WINDOW_ENDS_AFTER_ANALYSIS"
W_FRAME_GAP = "FRAME_GAP_IN_WINDOW"
W_CAMERA_CUT = "CAMERA_CUT_IN_WINDOW"
W_TIMESTAMP_GAP = "TIMESTAMP_GAP_IN_WINDOW"
W_TIME_UNRELIABLE = "NO_RELIABLE_TIME_AT_CONTACT"
W_NO_POSE_AT_CONTACT = "NO_HITTER_POSE_AT_CONTACT"
W_SHAPE = "FEATURE_TENSOR_SHAPE"
W_NONFINITE = "FEATURE_TENSOR_NONFINITE"
W_COURT_INVALID = "COURT_GEOMETRY_INVALID"
BLOCKING = (W_BEFORE_ANALYSIS, W_AFTER_ANALYSIS, W_FRAME_GAP, W_CAMERA_CUT, W_TIMESTAMP_GAP,
            W_TIME_UNRELIABLE, W_NO_POSE_AT_CONTACT, W_SHAPE, W_NONFINITE, W_COURT_INVALID)
# flags: reported, never blocking
F_TIME_UNVERIFIED = "TIME_UNVERIFIED"
F_LEFT_RIGHT_SWAP = "LEFT_RIGHT_SWAP_SUSPECTED"
F_COURT_VALIDITY_UNKNOWN = "COURT_VALIDITY_NOT_SUPPLIED"
F_NONFINITE_REPLACED = "BUILDER_REPLACED_NONFINITE_VALUES"
F_INTERACTION_UNMEASURED = "SHUTTLE_TO_WRIST_UNMEASURED_AT_CONTACT"

_I = FB.FEATURE_INDEX

# Every column the builder derives through the court homography. With an unusable court none of
# them is a measurement, whatever number the builder wrote.
COURT_SPACE_COLUMNS = tuple(n for n in FB.FEATURE_NAMES if n.startswith((
    "player.court_", "player.v", "player.a", "player.speed", "joint.", "shuttle.court_",
    "shuttle.v", "shuttle.a", "shuttle.speed", "shuttle.dir_", "interaction.",
    "opponent.court_", "opponent.distance")))


def _col(name: str) -> int:
    return _I[name]


def _vis(x: np.ndarray, kp: str) -> np.ndarray:
    return x[:, _col(f"pose.{kp}.visibility")] > 0


def _present(x: np.ndarray, name: str) -> np.ndarray:
    return x[:, _col(name)] > 0.5


def _velocity_valid(series: np.ndarray, causal: bool) -> np.ndarray:
    """The builder's own differencing rule (`_diff` / `_causal_diff`), restated as validity."""
    n = len(series)
    out = np.zeros(n, dtype=bool)
    for i in range(n):
        prev = series[i - 1] if i - 1 >= 0 else False
        nxt = series[i + 1] if i + 1 < n else False
        cur = series[i]
        out[i] = bool(cur and prev) if causal else bool((prev and nxt) or (cur and prev)
                                                         or (cur and nxt))
    return out


def _accel_valid(v: np.ndarray) -> np.ndarray:
    """Acceleration differences v[i] against v[i-1]; at i = 0, or with v[i-1] unmeasured, the
    builder differences against (0, 0) - not a measurement."""
    out = np.zeros(len(v), dtype=bool)
    out[1:] = v[1:] & v[:-1]
    return out


def court_frame_usable(court) -> bool:
    """A court whose own corners and centre map to finite, non-degenerate court coordinates.
    A degenerate homography (collinear quad, NaN) maps everything to NaN or to a line."""
    try:
        q = [list(map(float, p)) for p in court.quad]
        pts = q + [[sum(p[0] for p in q) / 4.0, sum(p[1] for p in q) / 4.0]]
        mapped = [court.to_court(x, y) for x, y in pts]
    except Exception:                                                  # noqa: BLE001
        return False
    if not all(math.isfinite(a) and math.isfinite(b) for a, b in mapped):
        return False
    xs, ys = [a for a, _ in mapped[:4]], [b for _, b in mapped[:4]]
    area = 0.5 * abs(sum(xs[i] * ys[(i + 1) % 4] - xs[(i + 1) % 4] * ys[i] for i in range(4)))
    return area > 1e-6


def validity_mask(features, *, mode: str = FB.MODE_OFFLINE,
                  court_valid_supplied: bool = True,
                  court_space_valid: bool = True) -> np.ndarray:
    """(T, 104) bool: True where the v1 value is a measurement, False where it is a stand-in.
    `court_space_valid=False` (an unusable court) marks every court-derived column unmeasured."""
    x = np.asarray(features, dtype=np.float64)
    if x.ndim != 2 or x.shape[1] != FB.FEATURE_COUNT:
        raise ValueError(f"expected (T, {FB.FEATURE_COUNT}), got {tuple(x.shape)}")
    T = x.shape[0]
    causal = mode == FB.MODE_ONLINE
    m = np.zeros(x.shape, dtype=bool)

    P = _present(x, "player.present")
    S = _present(x, "shuttle.present")
    O = _present(x, "opponent.present")
    vis = {k: _vis(x, k) for k in KEYPOINT_NAMES}
    bbox = x[:, _col("player.bbox_w_norm")] > 0
    pose_row = pose_rows(x)

    for k in KEYPOINT_NAMES:
        m[:, _col(f"pose.{k}.x_rel")] = vis[k]
        m[:, _col(f"pose.{k}.y_rel")] = vis[k]
        m[:, _col(f"pose.{k}.visibility")] = pose_row
    for name in ("player.present", "shuttle.present", "opponent.present",
                 "context.is_contact_frame", "context.relative_position"):
        m[:, _col(name)] = True
    m[:, _col("player.court_x")] = P
    m[:, _col("player.court_y")] = P
    m[:, _col("player.bbox_w_norm")] = bbox
    m[:, _col("player.bbox_h_norm")] = bbox
    m[:, _col("player.bbox_aspect")] = bbox & (x[:, _col("player.bbox_h_norm")] > 0)
    pv = _velocity_valid(P, causal)
    pa = _accel_valid(pv)
    for n in ("player.vx", "player.vy", "player.speed"):
        m[:, _col(n)] = pv
    for n in ("player.ax", "player.ay", "player.accel"):
        m[:, _col(n)] = pa
    for j in FB.COURT_JOINTS:
        m[:, _col(f"joint.{j}.court_x")] = vis[j]
        m[:, _col(f"joint.{j}.court_y")] = vis[j]
    for w in FB.WRISTS:
        wv = _velocity_valid(vis[w], causal)
        m[:, _col(f"joint.{w}.speed")] = wv
        m[:, _col(f"joint.{w}.accel")] = _accel_valid(wv)
    m[:, _col("shuttle.court_x")] = S
    m[:, _col("shuttle.court_y")] = S
    sv = _velocity_valid(S, causal)
    sa = _accel_valid(sv)
    for n in ("shuttle.vx", "shuttle.vy", "shuttle.speed"):
        m[:, _col(n)] = sv
    for n in ("shuttle.ax", "shuttle.ay", "shuttle.accel"):
        m[:, _col(n)] = sa
    moving = sv & (x[:, _col("shuttle.speed")] > 1e-9)
    m[:, _col("shuttle.dir_sin")] = moving
    m[:, _col("shuttle.dir_cos")] = moving
    wrist = vis["left_wrist"] | vis["right_wrist"]
    hips = vis["left_hip"] | vis["right_hip"]
    m[:, _col("interaction.shuttle_to_nearest_wrist")] = S & wrist
    m[:, _col("interaction.shuttle_to_player_feet")] = S & P
    m[:, _col("interaction.shuttle_to_player_torso")] = S & hips
    m[:, _col("interaction.shuttle_signed_net_distance")] = S
    m[:, _col("interaction.player_signed_net_distance")] = P
    m[:, _col("interaction.shuttle_minus_player_y")] = S & P
    m[:, _col("interaction.shuttle_above_player_head")] = S & vis["nose"]
    m[:, _col("opponent.court_x")] = O
    m[:, _col("opponent.court_y")] = O
    m[:, _col("opponent.distance_to_player")] = O & P
    m[:, _col("context.court_valid")] = bool(court_valid_supplied)
    if not court_space_valid:
        for n in COURT_SPACE_COLUMNS:
            m[:, _col(n)] = False
    assert m.shape == (T, FB.FEATURE_COUNT)
    return m


def pose_rows(features) -> np.ndarray:
    """(T,) bool: the frame carries the hitter's pose row (a box, feet, or any visible
    keypoint). The builder writes an all-zero pose block when it does not."""
    x = np.asarray(features, dtype=np.float64)
    vis = np.stack([_vis(x, k) for k in KEYPOINT_NAMES])
    return (x[:, _col("player.bbox_w_norm")] > 0) | _present(x, "player.present") | \
        np.any(vis, axis=0)


def summarise(mask: np.ndarray, anchor_index: int) -> Dict[str, Any]:
    """Shares of measured values: overall, at the contact frame, and per builder group."""
    groups = {}
    for g, names in FB.FEATURE_GROUPS.items():
        idx = [_col(n) for n in names]
        groups[g] = round(float(mask[:, idx].mean()), 4) if idx else None
    return {"validity_version": VALIDITY_VERSION,
            "measured_share": round(float(mask.mean()), 4),
            "measured_share_at_contact": round(float(mask[anchor_index].mean()), 4),
            "measured_share_by_group": groups,
            "unmeasured_values": int((~mask).sum()),
            "unmeasured_at_contact": [n for n in FB.FEATURE_NAMES
                                      if not mask[anchor_index, _col(n)]]}


def _left_right_flips(x: np.ndarray) -> int:
    """Frames where the hitter's left and right shoulders swap horizontal order relative to the
    previous frame with both visible. A real turn can do this too - it is a flag, not a fix."""
    lx, rx = _col("pose.left_shoulder.x_rel"), _col("pose.right_shoulder.x_rel")
    both = _vis(x, "left_shoulder") & _vis(x, "right_shoulder")
    last = None
    flips = 0
    for i in range(x.shape[0]):
        if not both[i]:
            continue
        sign = np.sign(x[i, lx] - x[i, rx])
        if sign == 0:
            continue
        if last is not None and sign != last:
            flips += 1
        last = sign
    return flips


def assess(features, *, contact_frame: int, window_frames: Sequence[int],
           record_frames: Iterable[int], shot_by_frame: Optional[Dict[int, Any]] = None,
           cut_frames: Iterable[int] = (), timeline=None, mode: str = FB.MODE_OFFLINE,
           court_valid_supplied: bool = True, nonfinite_replaced: int = 0,
           court_space_valid: bool = True) -> Dict[str, Any]:
    """
    Window integrity + validity for one built window. `record_frames` are the frame indices
    the analysis actually holds; `shot_by_frame` maps them to camera-shot ids; `cut_frames`
    are frames flagged as a shot boundary; `timeline` is a `frame_timeline/1` Timeline.
    """
    reasons: List[str] = []
    flags: List[str] = []
    detail: Dict[str, Any] = {}
    x = np.asarray(features, dtype=np.float64) if features is not None else None
    frames = [int(f) for f in window_frames]
    T = len(frames)
    if x is None or x.shape != (T, FB.FEATURE_COUNT):
        reasons.append(W_SHAPE)
        return {"window_evidence_version": WINDOW_EVIDENCE_VERSION, "eligible": False,
                "reasons": reasons, "flags": flags, "detail": {"shape": None if x is None
                                                                else list(x.shape)}}
    if not np.all(np.isfinite(x)):
        reasons.append(W_NONFINITE)
    rec = set(int(f) for f in record_frames)
    lo, hi = (min(rec), max(rec)) if rec else (None, None)
    before = [f for f in frames if lo is None or f < lo]
    after = [f for f in frames if hi is not None and f > hi]
    inside = [f for f in frames if lo is not None and lo <= f <= hi]
    gaps = [f for f in inside if f not in rec]
    if before:
        reasons.append(W_BEFORE_ANALYSIS)
        detail["frames_before_analysis"] = len(before)
    if after:
        reasons.append(W_AFTER_ANALYSIS)
        detail["frames_after_analysis"] = len(after)
    if gaps:
        reasons.append(W_FRAME_GAP)
        detail["missing_frames"] = len(gaps)
    shots = shot_by_frame or {}
    anchor_shot = shots.get(int(contact_frame))
    other = sorted({shots[f] for f in frames if f in shots and shots[f] != anchor_shot},
                   key=str)
    cuts = sorted(int(c) for c in cut_frames if frames and frames[0] < int(c) <= frames[-1])
    if other or cuts:
        reasons.append(W_CAMERA_CUT)
        detail["cut_frames"] = cuts
        detail["other_shots_in_window"] = len(other)
    if timeline is not None:
        t = timeline.time_of(int(contact_frame))
        detail["time_at_contact"] = {"t": t.get("t"), "source": t.get("source"),
                                     "reliability": t.get("reliability")}
        if t.get("t") is None or t.get("reliability") == "UNRELIABLE":
            reasons.append(W_TIME_UNRELIABLE)
        elif t.get("reliability") != "VERIFIED":
            flags.append(F_TIME_UNVERIFIED)
        span = [f for f in frames if f in rec]
        if span and timeline.crosses_gap(span[0], span[-1]):
            reasons.append(W_TIMESTAMP_GAP)
    else:
        flags.append(F_TIME_UNVERIFIED)
    if not court_valid_supplied:
        flags.append(F_COURT_VALIDITY_UNKNOWN)
    if nonfinite_replaced:
        flags.append(F_NONFINITE_REPLACED)
        detail["nonfinite_replaced"] = int(nonfinite_replaced)
    if not court_space_valid:
        reasons.append(W_COURT_INVALID)
    anchor_index = frames.index(int(contact_frame)) if int(contact_frame) in frames else T // 2
    clean = np.nan_to_num(x)
    mask = validity_mask(clean, mode=mode, court_valid_supplied=court_valid_supplied,
                         court_space_valid=court_space_valid)
    if not mask[anchor_index, _col("interaction.shuttle_to_nearest_wrist")]:
        flags.append(F_INTERACTION_UNMEASURED)
    rows = pose_rows(clean)
    if not bool(rows[anchor_index]):
        reasons.append(W_NO_POSE_AT_CONTACT)
    flips = _left_right_flips(clean)
    if flips:
        flags.append(F_LEFT_RIGHT_SWAP)
        detail["left_right_order_changes"] = flips
    coverage = {
        "hitter_pose_frames": int(rows.sum()),
        "shuttle_frames": int(_present(clean, "shuttle.present").sum()),
        "court_valid_frames": int((clean[:, _col("context.court_valid")] > 0.5).sum()),
        "window_frames": T}
    return {"window_evidence_version": WINDOW_EVIDENCE_VERSION,
            "feature_contract": FEATURE_CONTRACT,
            "eligible": not any(r in BLOCKING for r in reasons),
            "reasons": reasons, "flags": flags, "detail": detail, "coverage": coverage,
            "validity": summarise(mask, anchor_index), "mask": mask}
