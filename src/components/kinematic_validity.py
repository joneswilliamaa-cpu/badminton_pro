"""
KINEMATIC VALIDITY - every court step a player takes is VALID, INVALID or UNCERTAIN before it
may become a speed, a distance, a sprint or a heatmap point.

WHY (scripts/player_speed_diagnosis.py, outputs/player_identity_benchmark/speed_diagnosis.json)
    The "3,541 m/s" on the dashboard was T8 at f906 of upload_85833c4c32: a 117.9 m court
    displacement while the box moved 0.011 box heights in the image. 88% of the dev clip's 813
    impossible samples (86% of the validation clip's 1,271) have the same cause: the court
    homography is re-fitted on every frame and on single frames it flips or degenerates while
    still marked valid (f1073: T8 projects to (-11.8, -0.2) between (3.9, 13.3) and (4.4, 12.7)).
    The rest: foot-point jitter at a one-frame time base, projection scale near the horizon,
    edit cuts the shot detector missed, and tracker jumps. Timestamps and FPS were clean.

NEVER CLAMP, NEVER INVENT
    A step keeps its raw distance and raw speed. An INVALID or UNCERTAIN step publishes
    `speed_mps = None`, `distance_m = None` and says why; it never becomes a "plausible" value.
    The speed limit is an EXTERNAL published constant (the human sprint record), not a number
    fitted to this footage; the image-jump limit is the one the identity layer measured on its
    development clip (purity.kinematic_jump_box_heights).

THE PEAK IS NOT A SINGLE STEP (V4 investigation of the remaining ~12.4 m/s peaks)
    On the original clip 43% of the VALID steps (37% on the final test clip) are dominated by
    the court fit, not the player: projecting the current foot point through the previous and
    the current homography differs by more than the player's own displacement under one fit.
    Those steps are kept for distance and mean speed (dropping them would bias the mean
    upwards - a standing player's steps are almost all fit-dominated), but they may not set a
    PEAK. The published peak is the two-step sustained maximum over player-dominated steps
    (max of min(v_i, v_i+1)): a single-frame spike cannot set it. Per-player peaks went from
    11.4-12.4 m/s (single step) to 4.8-10.8 m/s; the single-step peak is still reported.

REFERENCE DISCIPLINE
    An invalid position never becomes the reference for the next step: after a one-frame
    homography flip the following good frame is measured against the last GOOD frame, so one
    bad fit costs one sample, not two. If `reanchor_after` consecutive steps are invalid the
    reference moves anyway (a genuine new regime - e.g. a camera change the shot detector missed)
    and that boundary step stays INVALID.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Sequence, Tuple

VALID = "VALID"
INVALID = "INVALID"
UNCERTAIN = "UNCERTAIN"
VALIDITY_STATES = (VALID, INVALID, UNCERTAIN)

K_TIMESTAMP = "TIMESTAMP_INCONSISTENT"
K_CAMERA_CUT = "CAMERA_CUT"
K_IDENTITY_TRANSITION = "IDENTITY_TRANSITION"
K_TRACK_JUMP = "TRACK_JUMP"
K_HOMOGRAPHY_JUMP = "HOMOGRAPHY_JUMP"
K_OFF_COURT = "OFF_COURT_POSITION"
K_ABOVE_HUMAN = "SPEED_ABOVE_HUMAN_LIMIT"
K_REANCHORED = "REFERENCE_REANCHORED_AFTER_INVALID_RUN"
REASONS = (K_TIMESTAMP, K_CAMERA_CUT, K_IDENTITY_TRANSITION, K_TRACK_JUMP, K_HOMOGRAPHY_JUMP,
           K_OFF_COURT, K_ABOVE_HUMAN, K_REANCHORED)

COURT_W, COURT_L = 6.10, 13.40
# Usain Bolt's peak instantaneous speed over 100 m (published). The ONLY speed limit used.
HUMAN_SPEED_LIMIT_MPS = 12.42

DEFAULTS: Dict[str, Any] = {
    "max_speed_mps": HUMAN_SPEED_LIMIT_MPS,
    "track_jump_box_heights": 0.9,          # identity purity.kinematic_jump_box_heights (dev)
    "track_jump_max_gap_frames": 2,
    "homography_jump_m": 0.5,               # fit moved this far under a fixed image point...
    "homography_jump_fraction": 0.5,        # ...and explains this share of the displacement
    "off_court_margin_m": 2.0,
    "reanchor_after": 3,
}


def project(H, pt) -> Optional[Tuple[float, float]]:
    if H is None or pt is None:
        return None
    try:
        a, b, c = H[0], H[1], H[2]
        w = c[0] * pt[0] + c[1] * pt[1] + c[2]
        if not math.isfinite(w) or abs(w) < 1e-9:
            return None
        x = (a[0] * pt[0] + a[1] * pt[1] + a[2]) / w
        y = (b[0] * pt[0] + b[1] * pt[1] + b[2]) / w
    except (TypeError, IndexError):
        return None
    return (x, y) if math.isfinite(x) and math.isfinite(y) else None


def on_court(xy, margin: float) -> bool:
    return -margin <= xy[0] <= COURT_W + margin and -margin <= xy[1] <= COURT_L + margin


def classify_step(prev: dict, cur: dict, fps: Optional[float] = None,
                  cfg: Optional[dict] = None) -> dict:
    """
    One step between two observations of one player. Each observation:
      frame (int), t (seconds), court (x, y), and optionally foot_img (x, y), box_h (px),
      H (image->court 3x3), shot (id), track_id.
    Returns raw_distance_m / raw_speed_mps (always, when computable), distance_m / speed_mps
    (only when VALID), validity_state and invalid_reason.
    """
    c = dict(DEFAULTS, **(cfg or {}))
    d = math.dist(prev["court"], cur["court"])
    dt = (cur["t"] - prev["t"]) if (cur.get("t") is not None and prev.get("t") is not None) \
        else None
    v = d / dt if dt is not None and dt > 0 else None
    out = {"raw_distance_m": round(d, 4), "raw_speed_mps": None if v is None else round(v, 4),
           "dt_s": dt, "distance_m": None, "speed_mps": None,
           "validity_state": VALID, "invalid_reason": None, "fit_dominated": None}

    def verdict(state, reason):
        out["validity_state"], out["invalid_reason"] = state, reason
        return out
    gap = cur["frame"] - prev["frame"]
    if dt is None or dt <= 0 or (fps and abs(dt - gap / fps) > 0.5 / fps):
        return verdict(INVALID, K_TIMESTAMP)
    if prev.get("shot") is not None and cur.get("shot") is not None \
            and prev["shot"] != cur["shot"]:
        return verdict(INVALID, K_CAMERA_CUT)
    if prev.get("track_id") is not None and cur.get("track_id") is not None \
            and prev["track_id"] != cur["track_id"]:
        # two tracklets of one persistent player: the hand-over itself is not a movement
        return verdict(UNCERTAIN, K_IDENTITY_TRANSITION)
    if prev.get("foot_img") is not None and cur.get("foot_img") is not None \
            and gap <= c["track_jump_max_gap_frames"]:
        h = ((prev.get("box_h") or 0.0) + (cur.get("box_h") or 0.0)) / 2.0
        if h > 0 and math.dist(prev["foot_img"], cur["foot_img"]) / h > \
                c["track_jump_box_heights"]:
            return verdict(INVALID, K_TRACK_JUMP)
    if prev.get("H") is not None and cur.get("H") is not None and cur.get("foot_img") is not None:
        a = project(prev["H"], cur["foot_img"])
        b = project(cur["H"], cur["foot_img"])
        if a is not None and b is not None:
            hj = math.dist(a, b)
            if hj > c["homography_jump_m"] and hj > c["homography_jump_fraction"] * d:
                return verdict(INVALID, K_HOMOGRAPHY_JUMP)
    if not on_court(prev["court"], c["off_court_margin_m"]) or \
            not on_court(cur["court"], c["off_court_margin_m"]):
        return verdict(INVALID, K_OFF_COURT)
    if v is not None and v > c["max_speed_mps"]:
        return verdict(INVALID, K_ABOVE_HUMAN)
    out["distance_m"], out["speed_mps"] = out["raw_distance_m"], out["raw_speed_mps"]
    if prev.get("H") is not None and cur.get("H") is not None and \
            prev.get("foot_img") is not None and cur.get("foot_img") is not None:
        a = project(cur["H"], prev["foot_img"])       # the player's own move under ONE fit
        b = project(cur["H"], cur["foot_img"])
        f = project(prev["H"], cur["foot_img"])       # the fit's own move under the foot
        if a is not None and b is not None and f is not None:
            out["fit_dominated"] = math.dist(f, b) > math.dist(a, b)
    return out


class KinematicValidator:
    """Streaming: feed one player's observations in time order; get one verdict per step."""

    def __init__(self, fps: Optional[float] = None, cfg: Optional[dict] = None):
        self.fps = fps
        self.cfg = dict(DEFAULTS, **(cfg or {}))
        self.ref: Optional[dict] = None
        self.bad_run = 0
        self.counts = {s: 0 for s in VALIDITY_STATES}
        self.reasons: Dict[str, int] = {}
        self.raw_peak: Optional[float] = None
        self.single_step_peak: Optional[float] = None    # max over VALID steps
        self.sustained_peak: Optional[float] = None      # see THE PEAK IS NOT A SINGLE STEP
        self.fit_dominated_steps = 0
        self._prev_player_v: Optional[float] = None
        self.raw_distance = 0.0
        self.valid_distance = 0.0
        self.positions = {"VALID": 0, "INVALID": 0}

    def reset(self) -> None:
        """A camera cut / long gap: the next observation starts a new reference."""
        self.ref, self.bad_run = None, 0
        self._prev_player_v = None

    def position_valid(self, obs: dict) -> bool:
        return on_court(obs["court"], self.cfg["off_court_margin_m"])

    def step(self, obs: dict) -> Optional[dict]:
        if self.ref is None:
            ok = self.position_valid(obs)
            self.positions["VALID" if ok else "INVALID"] += 1
            if ok:
                self.ref = obs
            return None
        r = classify_step(self.ref, obs, self.fps, self.cfg)
        self.counts[r["validity_state"]] += 1
        if r["invalid_reason"]:
            self.reasons[r["invalid_reason"]] = self.reasons.get(r["invalid_reason"], 0) + 1
        if r["raw_speed_mps"] is not None:
            self.raw_peak = r["raw_speed_mps"] if self.raw_peak is None \
                else max(self.raw_peak, r["raw_speed_mps"])
        self.raw_distance += r["raw_distance_m"]
        if r["validity_state"] == VALID:
            self.valid_distance += r["distance_m"]
            self.positions["VALID"] += 1
            self.ref, self.bad_run = obs, 0
            v = r["speed_mps"]
            if v is not None:
                self.single_step_peak = v if self.single_step_peak is None \
                    else max(self.single_step_peak, v)
                if r.get("fit_dominated"):
                    self.fit_dominated_steps += 1
                    self._prev_player_v = None
                else:
                    if self._prev_player_v is not None:
                        s2 = min(self._prev_player_v, v)
                        self.sustained_peak = s2 if self.sustained_peak is None \
                            else max(self.sustained_peak, s2)
                    self._prev_player_v = v
        else:
            self._prev_player_v = None
            self.positions["INVALID"] += 1
            self.bad_run += 1
            if r["validity_state"] == UNCERTAIN and r["invalid_reason"] == K_IDENTITY_TRANSITION:
                self.ref, self.bad_run = obs, 0           # a new tracklet: measure from it
            elif self.bad_run >= int(self.cfg["reanchor_after"]) and \
                    self.position_valid(obs):
                self.reasons[K_REANCHORED] = self.reasons.get(K_REANCHORED, 0) + 1
                self.ref, self.bad_run = obs, 0
        return r

    def summary(self) -> dict:
        n = sum(self.counts.values())
        return {"steps": dict(self.counts), "invalid_reasons": dict(sorted(self.reasons.items())),
                "valid_fraction": round(self.counts[VALID] / n, 4) if n else None,
                "raw_peak_speed_mps": None if self.raw_peak is None else round(self.raw_peak, 4),
                "single_step_valid_peak_mps": (None if self.single_step_peak is None
                                               else round(self.single_step_peak, 4)),
                "sustained_peak_mps": (None if self.sustained_peak is None
                                       else round(self.sustained_peak, 4)),
                "peak_basis": "two-step sustained maximum over player-dominated VALID steps",
                "fit_dominated_steps": self.fit_dominated_steps,
                "raw_distance_m": round(self.raw_distance, 4),
                "valid_distance_m": round(self.valid_distance, 4),
                "positions": dict(self.positions),
                "speed_limit_mps": self.cfg["max_speed_mps"],
                "speed_limit_source": "human sprint record (published); never fitted"}


def validate_series(points: Sequence[dict], fps: Optional[float] = None,
                    cfg: Optional[dict] = None, max_gap_frames: Optional[int] = None) -> list:
    """Batch form for consumers that hold a whole series (dashboard timelines): one verdict per
    point, the first point of each run having no step (state None)."""
    kv = KinematicValidator(fps, cfg)
    out = []
    last_frame = None
    for p in points:
        if last_frame is not None and max_gap_frames is not None and \
                p["frame"] - last_frame > max_gap_frames:
            kv.reset()
        last_frame = p["frame"]
        r = kv.step(p)
        if r is None:
            r = {"raw_distance_m": None, "raw_speed_mps": None, "dt_s": None, "distance_m": None,
                 "speed_mps": None,
                 "validity_state": None if kv.position_valid(p) else INVALID,
                 "invalid_reason": None if kv.position_valid(p) else K_OFF_COURT}
        out.append(r)
    return out
