"""
Research temporal features for four-player stroke inference
(`four_player_stroke_research_features/1`). RESEARCH ONLY: used by research_inference, which is
off by its own switch (config/four_player_stroke_research.json). Nothing in production imports
either module.

ONE HIT -> ONE FEATURE RECORD, built only from what the perception records already hold
    pose      the attributed hitter's own COCO-17 keypoints (ViTPose) with per-keypoint
              confidence. Visible = confidence >= 0.3, the project convention. A `predicted`
              (Kalman) box carries no measured pose: that frame is missing, never filled.
    player    the tracker id chosen by doubles_attribution (a LOCAL TRACKER NUMBER, never a
              person), its box, and its feet on the court ONLY when the camera shot has a
              validated court (court_policy shot plan). Without one: UNAVAILABLE.
    racket    the frame's `rackets` boxes (no NMS, no track id, raw uncalibrated confidence)
              linked to the hitter's visible wrist by a conservative per-frame rule (`_link`).
              The production racket-association layer is disabled, so its key is absent.
              Racket orientation is UNAVAILABLE: an axis-aligned box has none.
    shuttle   shuttle_trajectory OBSERVED points only. INTERPOLATED and PREDICTED points are
              never evidence. The airborne shuttle is never projected onto the court plane.
    contact   the existing contact event (never re-detected), the shuttle's turn around it,
              and the racket-shuttle distance where both are observed in the same frame.

EVERY SIGNAL CARRIES A STATE
    MEASURED     computed from observed inputs
    MISSING      looked for and absent (no detection, an invisible keypoint, no hitter)
    AMBIGUOUS    present but not singular (two rackets in reach, an implausible speed)
    UNAVAILABLE  this pipeline cannot measure it (racket orientation; court position without
                 a validated court)
A signal that is not MEASURED has value None. An absent racket or shuttle is never a zero, a
default or an interpolation.

IMAGE GEOMETRY
    Pixels are source-video pixels. Lengths are divided by the hitter's median box height in
    the window (`bh`), so near and far players are comparable; that does NOT remove
    perspective. The shuttle's image speed and direction mix height and depth and carry
    `perspective_confounded: true`. Left/right keypoint labels are not trusted (about 13% of
    poses are mirrored), so the features are side-agnostic: the striking wrist is the visible
    wrist nearest the observed shuttle, never "the right hand".

THRESHOLDS
    DEFAULT_CONFIG values are declared, not fitted. Most reuse an existing project value (named
    beside it); the rest are stated as untuned. None has been validated on labelled data.

MODEL-READY INTERFACE
    `temporal_tensor` lays the window out as a fixed (T, C) grid: None where a value is missing
    and a parallel 0/1 mask. `ResearchTemporalModel` is the TCN-or-equivalent slot. It holds no
    weights, contains no fitting code, and refuses every prediction.
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

VERSION = "four_player_stroke_research_features/1"
FEATURE_SCHEMA = "four_player_stroke_research_features/1"
TENSOR_SCHEMA = "four_player_stroke_research_tensor/1"

MEASURED, MISSING, AMBIGUOUS, UNAVAILABLE = "MEASURED", "MISSING", "AMBIGUOUS", "UNAVAILABLE"
STATES = (MEASURED, MISSING, AMBIGUOUS, UNAVAILABLE)
LINKED = "LINKED"

KEYPOINT_NAMES = ("nose", "left_eye", "right_eye", "left_ear", "right_ear", "left_shoulder",
                  "right_shoulder", "left_elbow", "right_elbow", "left_wrist", "right_wrist",
                  "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle",
                  "right_ankle")
N_KEYPOINTS = len(KEYPOINT_NAMES)
WRISTS = ("left_wrist", "right_wrist")
# A player row is a MEASURED observation when the detector saw it this frame: `detected`, or
# `recovered` (the tracker's low-confidence second-stage match of a real detection; the schema
# maps tracker `recovered_low_confidence` to it, and the identity layer and the pose allowlist
# treat it as real). `predicted` is the Kalman filter's guess and is never measured.
MEASURED_PROVENANCE = ("detected", "recovered")
SHOULDER_OF = {"left_wrist": "left_shoulder", "right_wrist": "right_shoulder"}
ELBOW_OF = {"left_wrist": "left_elbow", "right_wrist": "right_elbow"}

DEFAULT_CONFIG: Dict[str, Any] = {
    # the evidence window, each side of the contact, clipped to the contact's camera-shot run
    "half_window_s": 0.5,
    # player_evidence.MIN_KEYPOINT_VISIBILITY: the project's wrist-visibility convention
    "keypoint_min_confidence": 0.3,
    # doubles_attribution.shuttle_reach_frames: how far from the contact a pose, racket or
    # shuttle observation may stand in for the contact frame
    "contact_reach_frames": 2,
    # doubles_attribution.max_reach_ratio / min_margin_ratio, applied to racket boxes
    "racket_reach_box_heights": 0.6,
    "racket_margin_box_heights": 0.15,
    # declared: overlapping racket boxes are one racket seen twice (the detector has no NMS)
    "racket_duplicate_iou": 0.5,
    # None = no confidence filter. Racket confidence is raw and uncalibrated.
    "racket_min_confidence": None,
    # shuttle_trajectory.max_interp_missing_frames: the longest gap a velocity may span
    "max_link_gap_frames": 2,
    # declared: observed shuttle points used each side of the contact, and the minimum
    "shuttle_points_each_side": 4,
    "min_shuttle_points_each_side": 2,
    # declared, untuned: an image speed above this many hitter box heights per second is
    # treated as implausible and never used (about 170 m/s for a 1.7 m box)
    "implausible_shuttle_speed_bh_per_s": 100.0,
    # four_player_stroke_adapter.MAX_STEP_BOX_HEIGHTS: a box centre that moves more than half
    # its height between two frames is not one person - a possible track switch
    "max_step_box_heights": 0.5,
}


# ------------------------------------------------------------------ small helpers
def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _box_ok(bb) -> bool:
    return isinstance(bb, (list, tuple)) and len(bb) == 4 and all(_num(v) for v in bb) \
        and bb[2] > bb[0] and bb[3] > bb[1]


def _centre(bb) -> Tuple[float, float]:
    return (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _angle(v1, v2) -> Optional[float]:
    n1, n2 = math.hypot(*v1), math.hypot(*v2)
    if n1 <= 0 or n2 <= 0:
        return None
    c = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(c))


def _r(v, n=4):
    return None if v is None else round(float(v), n)


def signal(state: str, value: Any = None, unit: Optional[str] = None,
           source: Optional[str] = None, reason: Optional[str] = None,
           **extra) -> Dict[str, Any]:
    """One typed signal. A value exists ONLY when the state is MEASURED."""
    assert state in STATES, state
    out: Dict[str, Any] = {"state": state, "value": value if state == MEASURED else None}
    if unit:
        out["unit"] = unit
    if source:
        out["source"] = source
    if reason:
        out["reason"] = reason
    out.update(extra)
    return out


def config_problems(cfg: Dict[str, Any]) -> List[str]:
    """Every reason a feature-settings object is unusable; empty when it is usable."""
    out = []
    for k, v in cfg.items():
        if k not in DEFAULT_CONFIG:
            out.append("UNKNOWN_FEATURE_SETTING:%s" % k)
        elif v is None and k == "racket_min_confidence":
            continue
        elif not _num(v):
            out.append("FEATURE_SETTING_NOT_A_NUMBER:%s" % k)
        elif v < 0:
            out.append("FEATURE_SETTING_NEGATIVE:%s" % k)
    if out:
        return out
    m = {**DEFAULT_CONFIG, **cfg}
    if m["half_window_s"] <= 0:
        out.append("FEATURE_SETTING_NOT_POSITIVE:half_window_s")
    for k in ("shuttle_points_each_side", "min_shuttle_points_each_side",
              "contact_reach_frames", "max_link_gap_frames"):
        if m[k] != int(m[k]) or m[k] < 1:
            out.append("FEATURE_SETTING_NOT_A_POSITIVE_INTEGER:%s" % k)
    if m["min_shuttle_points_each_side"] < 2:
        out.append("FEATURE_SETTING_TOO_SMALL:min_shuttle_points_each_side")
    if m["min_shuttle_points_each_side"] > m["shuttle_points_each_side"]:
        out.append("FEATURE_SETTING_INCONSISTENT:min_shuttle_points_each_side")
    return out


def fingerprint(cfg: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]


def visible_keypoints(row: dict, thr: float) -> Dict[str, Tuple[float, float, float]]:
    """{name: (x, y, confidence)} of VISIBLE keypoints. A predicted box or a malformed pose
    has none; an invisible keypoint is absent, never guessed."""
    if not isinstance(row, dict) or row.get("provenance") not in MEASURED_PROVENANCE:
        return {}
    pose = row.get("pose") if isinstance(row.get("pose"), dict) else {}
    kps = pose.get("keypoints") if isinstance(pose.get("keypoints"), list) else []
    if len(kps) != N_KEYPOINTS:
        return {}
    out = {}
    for name, k in zip(KEYPOINT_NAMES, kps):
        if isinstance(k, dict) and _num(k.get("x")) and _num(k.get("y")) \
                and _num(k.get("confidence")) and k["confidence"] >= thr:
            out[name] = (float(k["x"]), float(k["y"]), float(k["confidence"]))
    return out


def _feet(row: dict) -> Optional[Tuple[float, float]]:
    fx = row.get("foot_image_xy")
    if isinstance(fx, (list, tuple)) and len(fx) == 2 and all(_num(v) for v in fx):
        return float(fx[0]), float(fx[1])
    bb = row.get("bbox")
    if _box_ok(bb):
        return (bb[0] + bb[2]) / 2.0, float(bb[3])
    return None


# ------------------------------------------------------------------ time
class _Clock:
    """Seconds between frames from the analysis timeline; frames / fps where it has none,
    and the record says which."""

    def __init__(self, ctx):
        self.times = getattr(ctx, "times", None) or {}
        self.fps = float(ctx.fps) if _num(getattr(ctx, "fps", None)) and ctx.fps > 0 else None
        self.used_fallback = False

    def t(self, f: int) -> Optional[float]:
        v = self.times.get(f)
        return float(v) if _num(v) else None

    def dt(self, fa: int, fb: int) -> Optional[float]:
        ta, tb = self.t(fa), self.t(fb)
        if ta is not None and tb is not None and tb > ta:
            return tb - ta
        if self.fps and fb > fa:
            self.used_fallback = True
            return (fb - fa) / self.fps
        return None


# ------------------------------------------------------------------ window and hitter track
def window_bounds(ctx, frame: int, cfg: Dict[str, Any]) -> Dict[str, Any]:
    """[lo, hi] around the contact, clipped to the contact's contiguous camera-shot run."""
    fps = float(ctx.fps) if _num(getattr(ctx, "fps", None)) and ctx.fps > 0 else None
    half = max(1, int(round(cfg["half_window_s"] * fps))) if fps else None
    run = ctx.run_for(frame)
    if half is None or run is None:
        return {"available": False, "reason": "NO_FPS" if half is None
                else "CONTACT_OUTSIDE_A_CONTIGUOUS_RUN", "half_window_frames": half,
                "requested": None, "frames": None, "clipped": None, "run": None}
    lo, hi = frame - half, frame + half
    clipped = {"start": None, "end": None}
    if run["first_frame"] > lo:
        lo, clipped["start"] = run["first_frame"], run.get("starts_because") or "RUN_STARTS"
    if run["last_frame"] < hi:
        hi, clipped["end"] = run["last_frame"], "RUN_ENDS"
    return {"available": True, "half_window_frames": half,
            "half_window_s": cfg["half_window_s"], "requested": [frame - half, frame + half],
            "frames": [lo, hi], "clipped": clipped,
            "run": {"shot_id": run.get("shot_id"), "first_frame": run["first_frame"],
                    "last_frame": run["last_frame"],
                    "starts_because": run.get("starts_because")}}


def hitter_track(by_frame: Dict[int, dict], track_id: int, lo: int, hi: int, frame: int,
                 cfg: Dict[str, Any]) -> Dict[str, Any]:
    """The hitter's OWN rows in [lo, hi] and the continuous part around the contact. A frame
    with two rows of the id, or a box jump larger than `max_step_box_heights`, is a possible
    track switch: evidence across it is not joined, and one close to the contact makes the
    hitter's identity at the contact AMBIGUOUS. Another id is never taken in."""
    rows, duplicates, absent_records = {}, [], []
    for f in range(lo, hi + 1):
        rec = by_frame.get(f)
        if rec is None:
            absent_records.append(f)
            continue
        rs = [p for p in (rec.get("players") or []) if isinstance(p, dict)
              and _int(p.get("local_track_id")) and p["local_track_id"] == track_id]
        if len(rs) > 1:
            duplicates.append(f)
        elif rs:
            rows[f] = rs[0]
    jumps = []
    present = sorted(rows)
    for a, b in zip(present, present[1:]):
        ba, bb = rows[a].get("bbox"), rows[b].get("bbox")
        if _box_ok(ba) and _box_ok(bb):
            h = max(ba[3] - ba[1], bb[3] - bb[1])
            (xa, ya), (xb, yb) = _centre(ba), _centre(bb)
            if math.hypot(xb - xa, yb - ya) / (b - a) > cfg["max_step_box_heights"] * h:
                jumps.append(b)
    breaks = sorted(set(jumps) | set(duplicates))
    seg_lo = max([j for j in breaks if j <= frame] + [lo])
    seg_hi = min([j - 1 for j in breaks if j > frame] + [hi])
    if frame in duplicates:
        seg_lo, seg_hi = frame + 1, frame          # empty: the contact frame itself is split
    reach = int(cfg["contact_reach_frames"])
    near = [j for j in breaks if abs(j - frame) <= reach]
    measured = {f: r for f, r in rows.items() if seg_lo <= f <= seg_hi
                and r.get("provenance") in MEASURED_PROVENANCE and _box_ok(r.get("bbox"))}
    heights = [r["bbox"][3] - r["bbox"][1] for r in measured.values()]
    flags = []
    if duplicates:
        flags.append("DUPLICATE_TRACK_ID_IN_FRAME")
    if jumps:
        flags.append("TRACK_JUMP_POSSIBLE_ID_SWITCH")
    if breaks:
        flags.append("EVIDENCE_LIMITED_TO_THE_CONTINUOUS_PART")
    if present and present[0] > lo:
        flags.append("TRACK_STARTS_INSIDE_WINDOW")
    if present and present[-1] < hi:
        flags.append("TRACK_ENDS_INSIDE_WINDOW")
    return {"track_id": track_id, "rows": rows, "measured": measured,
            "segment": [seg_lo, seg_hi], "duplicates": duplicates, "jumps": jumps,
            "absent_records": absent_records,
            "predicted_frames": sorted(f for f, r in rows.items()
                                       if r.get("provenance") == "predicted"),
            "identity_at_contact": AMBIGUOUS if near else MEASURED,
            "identity_reason": ("TRACK_DISCONTINUITY_WITHIN_%d_FRAMES_OF_CONTACT" % reach)
            if near else None,
            "box_height_px": statistics.median(heights) if heights else None,
            "flags": flags}


def _nearest(frames: Sequence[int], frame: int, reach: int) -> Optional[int]:
    best = None
    for f in frames:
        d = abs(f - frame)
        if d <= reach and (best is None or d < abs(best - frame) or
                           (d == abs(best - frame) and f < best)):
            best = f
    return best


# ------------------------------------------------------------------ rackets
def rackets_of(rec: dict, cfg: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Valid racket boxes of one frame; overlapping boxes (no NMS upstream) are one racket,
    kept as its highest-confidence box."""
    raw = rec.get("rackets") if isinstance(rec.get("rackets"), list) else []
    boxes, n_bad, n_low = [], 0, 0
    thr = cfg["racket_min_confidence"]
    for i, r in enumerate(raw):
        bb = r.get("bbox") if isinstance(r, dict) else None
        conf = r.get("confidence") if isinstance(r, dict) else None
        if not _box_ok(bb) or not _num(conf):
            n_bad += 1
            continue
        if thr is not None and conf < thr:
            n_low += 1
            continue
        boxes.append({"index": i, "bbox": [float(v) for v in bb], "confidence": float(conf)})
    boxes.sort(key=lambda b: (-b["confidence"], b["index"]))
    kept, merged = [], 0
    for b in boxes:
        if any(_iou(b["bbox"], k["bbox"]) >= cfg["racket_duplicate_iou"] for k in kept):
            merged += 1
            continue
        kept.append(b)
    return kept, {"invalid": n_bad, "below_confidence": n_low, "duplicates_merged": merged}


def _link(rec: dict, row: dict, track_id: int, h: float, cfg: Dict[str, Any]
          ) -> Dict[str, Any]:
    """Which racket box, if any, is the hitter's in this frame. LINKED needs: a visible hitter
    wrist; a racket centre within `racket_reach_box_heights` of it; no other player's visible
    wrist nearer to that racket; and a margin over any second racket in reach. Otherwise
    MISSING or AMBIGUOUS with the reason. Unvalidated (racket association precision is about
    0.73 in the project's own measurement)."""
    thr = cfg["keypoint_min_confidence"]
    kp = visible_keypoints(row, thr)
    wrists = [(n, kp[n][0], kp[n][1]) for n in WRISTS if n in kp]
    if not wrists:
        return {"state": MISSING, "reason": "NO_VISIBLE_HITTER_WRIST"}
    rackets, acct = rackets_of(rec, cfg)
    if not rackets:
        return {"state": MISSING, "reason": "NO_RACKET_DETECTION", "accounting": acct}
    others = []
    for p in rec.get("players") or []:
        if isinstance(p, dict) and p.get("local_track_id") != track_id:
            okp = visible_keypoints(p, thr)
            others += [(okp[n][0], okp[n][1]) for n in WRISTS if n in okp]
    cands, nearer_other = [], 0
    for r in rackets:
        cx, cy = _centre(r["bbox"])
        d, wn, wx, wy = min((math.hypot(cx - x, cy - y), n, x, y) for n, x, y in wrists)
        if any(math.hypot(cx - x, cy - y) < d for x, y in others):
            nearer_other += 1
            continue
        if d / h <= cfg["racket_reach_box_heights"]:
            cands.append((d / h, r, wn, wx, wy, cx, cy))
    if not cands:
        return {"state": MISSING, "reason": "RACKETS_NEARER_TO_ANOTHER_PLAYER"
                if nearer_other == len(rackets) else "NO_RACKET_WITHIN_REACH",
                "accounting": acct}
    cands.sort(key=lambda c: (c[0], c[1]["index"]))
    if len(cands) > 1 and cands[1][0] - cands[0][0] < cfg["racket_margin_box_heights"]:
        return {"state": AMBIGUOUS, "reason": "MULTIPLE_RACKETS_WITHIN_MARGIN",
                "accounting": acct}
    d, r, wn, wx, wy, cx, cy = cands[0]
    return {"state": LINKED, "distance_bh": d, "centre": (cx, cy), "wrist": wn,
            "offset_bh": ((cx - wx) / h, (cy - wy) / h), "confidence": r["confidence"],
            "racket_index": r["index"], "accounting": acct}


# ------------------------------------------------------------------ feature groups
def _pose_signals(track: Dict[str, Any], frame: int, striking_ref, clock: _Clock,
                  cfg: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    src = "pose (ViTPose COCO-17), the attributed track's own rows"
    thr = cfg["keypoint_min_confidence"]
    reach = int(cfg["contact_reach_frames"])
    h = track["box_height_px"]
    names = ("pose.frame_offset", "pose.visible_keypoints", "pose.striking_wrist_height_bh",
             "pose.highest_wrist_height_bh", "pose.striking_elbow_angle_deg",
             "pose.striking_arm_elevation_deg", "pose.trunk_lean_deg",
             "pose.wrist_peak_speed_bh_per_s", "pose.wrist_peak_offset_s",
             "pose.striking_wrist_vertical_velocity_bh_per_s")
    with_pose = [f for f, r in track["measured"].items() if visible_keypoints(r, thr)]
    pf = _nearest(with_pose, frame, reach)
    meta = {"pose_frame": pf, "striking_wrist": None}
    if h is None or pf is None:
        why = "NO_MEASURED_HITTER_BOX" if h is None else \
            "NO_MEASURED_POSE_WITHIN_%d_FRAMES_OF_CONTACT" % reach
        return {n: signal(MISSING, source=src, reason=why) for n in names}, meta
    kp = visible_keypoints(track["measured"][pf], thr)
    out = {"pose.frame_offset": signal(MEASURED, pf - frame, "frames", src),
           "pose.visible_keypoints": signal(MEASURED, len(kp), "count", src)}
    wr = [n for n in WRISTS if n in kp]
    sh = [kp[n] for n in ("left_shoulder", "right_shoulder") if n in kp]
    hips = [kp[n] for n in ("left_hip", "right_hip") if n in kp]
    striking = None
    if wr and striking_ref is not None:     # without an observed shuttle: not identified
        striking = min(wr, key=lambda n: (math.hypot(kp[n][0] - striking_ref[0],
                                                     kp[n][1] - striking_ref[1]), n))
    meta["striking_wrist"] = striking
    if sh and wr:
        sy = sum(p[1] for p in sh) / len(sh)
        out["pose.highest_wrist_height_bh"] = signal(
            MEASURED, _r(max((sy - kp[n][1]) / h for n in wr)), "box_heights_above_shoulders",
            src)
        out["pose.striking_wrist_height_bh"] = signal(
            MEASURED, _r((sy - kp[striking][1]) / h), "box_heights_above_shoulders", src,
            striking_wrist_rule="VISIBLE_WRIST_NEAREST_THE_OBSERVED_SHUTTLE") if striking \
            else signal(MISSING, source=src, reason="STRIKING_WRIST_NOT_IDENTIFIED")
    else:
        why = "NO_VISIBLE_SHOULDER" if not sh else "NO_VISIBLE_WRIST"
        out["pose.highest_wrist_height_bh"] = signal(MISSING, source=src, reason=why)
        out["pose.striking_wrist_height_bh"] = signal(MISSING, source=src, reason=why)
    chain = striking and SHOULDER_OF[striking] in kp and ELBOW_OF[striking] in kp
    if chain:
        s, e, w = kp[SHOULDER_OF[striking]], kp[ELBOW_OF[striking]], kp[striking]
        ang = _angle((s[0] - e[0], s[1] - e[1]), (w[0] - e[0], w[1] - e[1]))
        out["pose.striking_elbow_angle_deg"] = signal(MEASURED, _r(ang, 2), "deg", src) \
            if ang is not None else signal(MISSING, source=src, reason="DEGENERATE_ARM")
        el = _angle((w[0] - s[0], w[1] - s[1]), (0.0, -1.0))
        out["pose.striking_arm_elevation_deg"] = signal(
            MEASURED, _r(el, 2), "deg_from_image_up", src) if el is not None else \
            signal(MISSING, source=src, reason="DEGENERATE_ARM")
    else:
        why = "STRIKING_WRIST_NOT_IDENTIFIED" if not striking else "ARM_CHAIN_NOT_VISIBLE"
        out["pose.striking_elbow_angle_deg"] = signal(MISSING, source=src, reason=why)
        out["pose.striking_arm_elevation_deg"] = signal(MISSING, source=src, reason=why)
    if sh and hips:
        smid = (sum(p[0] for p in sh) / len(sh), sum(p[1] for p in sh) / len(sh))
        hmid = (sum(p[0] for p in hips) / len(hips), sum(p[1] for p in hips) / len(hips))
        lean = _angle((smid[0] - hmid[0], smid[1] - hmid[1]), (0.0, -1.0))
        out["pose.trunk_lean_deg"] = signal(MEASURED, _r(lean, 2), "deg_from_image_up", src) \
            if lean is not None else signal(MISSING, source=src, reason="DEGENERATE_TRUNK")
    else:
        out["pose.trunk_lean_deg"] = signal(MISSING, source=src,
                                            reason="SHOULDERS_OR_HIPS_NOT_VISIBLE")
    # wrist motion, per keypoint label (labels are never mixed within one velocity)
    gap, step = int(cfg["max_link_gap_frames"]), cfg["max_step_box_heights"]
    t_c = clock.t(frame)
    best, vert = None, []
    for name in WRISTS:
        pts = sorted((f, visible_keypoints(r, thr).get(name)) for f, r in
                     track["measured"].items())
        pts = [(f, p) for f, p in pts if p is not None]
        for (fa, a), (fb, b) in zip(pts, pts[1:]):
            dt = clock.dt(fa, fb)
            d = math.hypot(b[0] - a[0], b[1] - a[1]) / h
            if fb - fa > gap or dt is None or d / (fb - fa) > step:
                continue                      # a gap, or a jump that is not one wrist
            v = d / dt
            if best is None or v > best[0]:
                best = (v, fb)
            if name == striking and abs(fa - frame) <= reach and abs(fb - frame) <= reach:
                vert.append(-(b[1] - a[1]) / h / dt)
    if best is not None:
        out["pose.wrist_peak_speed_bh_per_s"] = signal(MEASURED, _r(best[0], 3), "bh_per_s",
                                                       src)
        tb = clock.t(best[1])
        off = (tb - t_c) if (tb is not None and t_c is not None) else \
            ((best[1] - frame) / clock.fps if clock.fps else None)
        out["pose.wrist_peak_offset_s"] = signal(MEASURED, _r(off, 3), "s", src) \
            if off is not None else signal(MISSING, source=src, reason="NO_TIMEBASE")
    else:
        for n in ("pose.wrist_peak_speed_bh_per_s", "pose.wrist_peak_offset_s"):
            out[n] = signal(MISSING, source=src, reason="NO_CONSECUTIVE_VISIBLE_WRIST")
    out["pose.striking_wrist_vertical_velocity_bh_per_s"] = signal(
        MEASURED, _r(statistics.mean(vert), 3), "bh_per_s_up_positive", src) if vert else \
        signal(MISSING, source=src, reason="STRIKING_WRIST_NOT_TRACKED_AT_CONTACT")
    return out, meta


def _court_signals(track: Dict[str, Any], frame: int, court, clock: _Clock,
                   cfg: Dict[str, Any]) -> Dict[str, Any]:
    src = "feet (foot_image_xy) through the shot's validated court (court_policy)"
    names = ("court.half", "court.depth_from_net", "court.lateral_x")
    reach = int(cfg["contact_reach_frames"])
    h = track["box_height_px"]
    out: Dict[str, Any] = {}
    f0 = _nearest([f for f, r in track["measured"].items() if _feet(r)], frame, reach)
    if court is None:
        for n in names:
            out[n] = signal(UNAVAILABLE, source=src, reason="NO_VALID_COURT_FOR_SHOT")
    elif f0 is None:
        for n in names:
            out[n] = signal(MISSING, source=src, reason="NO_FEET_WITHIN_%d_FRAMES" % reach)
    else:
        cx, cy = court.to_court(*_feet(track["measured"][f0]))
        net = float(court.net_y)
        if not (math.isfinite(cx) and math.isfinite(cy)) or not 0 < net < 1:
            for n in names:
                out[n] = signal(MISSING, source=src, reason="PROJECTION_NON_FINITE")
        else:
            span = net if cy < net else 1.0 - net
            extra = {"net_y_source": "UNIT_COURT_MIDLINE" if net == 0.5 else "MEASURED",
                     "frame_offset": f0 - frame}
            out["court.half"] = signal(MEASURED, "FAR" if cy < net else "NEAR", None, src,
                                       **extra)
            out["court.depth_from_net"] = signal(MEASURED, _r(abs(cy - net) / span),
                                                 "0_net_1_baseline", src, **extra)
            out["court.lateral_x"] = signal(MEASURED, _r(cx), "unit_court_x", src, **extra)
    # image-space feet movement before the contact (needs no court)
    fsrc = "feet in image pixels, the attributed track's own rows"
    pre = sorted(f for f, r in track["measured"].items() if f <= frame and _feet(r))
    speeds = []
    for fa, fb in zip(pre, pre[1:]):
        dt = clock.dt(fa, fb)
        if fb - fa > cfg["max_link_gap_frames"] or dt is None:
            continue
        (xa, ya), (xb, yb) = _feet(track["measured"][fa]), _feet(track["measured"][fb])
        speeds.append(math.hypot(xb - xa, yb - ya) / h / dt)
    out["player.feet_speed_pre_contact_bh_per_s"] = signal(
        MEASURED, _r(statistics.mean(speeds), 3), "bh_per_s", fsrc) if speeds and h else \
        signal(MISSING, source=fsrc, reason="NO_CONSECUTIVE_MEASURED_FEET_BEFORE_CONTACT")
    return out


def _racket_signals(ctx, track: Dict[str, Any], frame: int, clock: _Clock,
                    cfg: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[int, Dict[str, Any]]]:
    src = "rackets (detector boxes, no NMS, no track id) linked per frame to the hitter's wrist"
    reach = int(cfg["contact_reach_frames"])
    h = track["box_height_px"]
    links: Dict[int, Dict[str, Any]] = {}
    for f, row in sorted(track["measured"].items()):
        links[f] = _link(ctx.by_frame.get(f) or {}, row, track["track_id"], h, cfg)
    out: Dict[str, Any] = {"racket.orientation": signal(
        UNAVAILABLE, source=src, reason="AXIS_ALIGNED_BOX_HAS_NO_ORIENTATION")}
    counts = {s: sum(1 for L in links.values() if L["state"] == s)
              for s in (LINKED, AMBIGUOUS, MISSING)}
    out["racket.linked_frames"] = signal(MEASURED, counts[LINKED], "frames", src)
    out["racket.ambiguous_frames"] = signal(MEASURED, counts[AMBIGUOUS], "frames", src)
    out["racket.missing_frames"] = signal(MEASURED, counts[MISSING], "frames", src)
    fc = _nearest(list(links), frame, reach)
    at = links.get(fc) if fc is not None else None
    if at is None:
        why = "NO_MEASURED_HITTER_WITHIN_%d_FRAMES" % reach
        for n in ("racket.link_at_contact", "racket.head_offset_at_contact_bh",
                  "racket.detection_confidence_at_contact"):
            out[n] = signal(MISSING, source=src, reason=why)
    elif at["state"] == LINKED:
        out["racket.link_at_contact"] = signal(MEASURED, LINKED, None, src,
                                               frame_offset=fc - frame)
        out["racket.head_offset_at_contact_bh"] = signal(
            MEASURED, [_r(at["offset_bh"][0]), _r(at["offset_bh"][1])],
            "bh_from_wrist_[dx,dy]_image_down_positive", src, frame_offset=fc - frame)
        out["racket.detection_confidence_at_contact"] = signal(
            MEASURED, _r(at["confidence"]), "raw_detector_score", src, calibrated=False)
    else:
        for n in ("racket.link_at_contact", "racket.head_offset_at_contact_bh",
                  "racket.detection_confidence_at_contact"):
            out[n] = signal(at["state"], source=src, reason=at["reason"])
    linked = [(f, L) for f, L in sorted(links.items()) if L["state"] == LINKED]
    vel = []
    for (fa, a), (fb, b) in zip(linked, linked[1:]):
        dt = clock.dt(fa, fb)
        if fb - fa > cfg["max_link_gap_frames"] or dt is None:
            continue
        vx = (b["centre"][0] - a["centre"][0]) / h / dt
        vy = (b["centre"][1] - a["centre"][1]) / h / dt
        vel.append((fa, fb, vx, vy))
    if vel:
        out["racket.peak_speed_bh_per_s"] = signal(
            MEASURED, _r(max(math.hypot(v[2], v[3]) for v in vel), 3), "bh_per_s", src)
        near = [v for v in vel if v[0] - reach <= frame <= v[1] + reach]
        out["racket.speed_at_contact_bh_per_s"] = signal(
            MEASURED, _r(math.hypot(near[0][2], near[0][3]), 3), "bh_per_s", src) if near \
            else signal(MISSING, source=src, reason="NO_LINKED_PAIR_AT_CONTACT")
    else:
        for n in ("racket.peak_speed_bh_per_s", "racket.speed_at_contact_bh_per_s"):
            out[n] = signal(MISSING, source=src, reason="NO_CONSECUTIVE_LINKED_RACKET")
    acc = []
    for a, b in zip(vel, vel[1:]):
        if a[1] != b[0]:
            continue
        ta = clock.dt(a[0], a[1])
        tb = clock.dt(b[0], b[1])
        span = (ta + tb) / 2.0 if ta and tb else None
        if span:
            acc.append(math.hypot(b[2] - a[2], b[3] - a[3]) / span)
    out["racket.peak_acceleration_bh_per_s2"] = signal(
        MEASURED, _r(max(acc), 3), "bh_per_s2", src) if acc else \
        signal(MISSING, source=src, reason="NO_THREE_CONSECUTIVE_LINKED_RACKETS")
    return out, links


def _shuttle_signals(ctx, frame: int, lo: Optional[int], hi: Optional[int],
                     h: Optional[float], clock: _Clock, cfg: Dict[str, Any]
                     ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    src = "shuttle_trajectory OBSERVED points (RF-DETR), same trajectory segment only"
    idx = getattr(ctx, "idx", None) or {}
    centre = idx.get(frame)
    status = centre["status"] if centre is not None else "OUT_OF_RANGE"
    out = {"shuttle.status_at_contact": signal(MEASURED, status, None, src,
                                               evidence=status == "OBSERVED")}
    meta: Dict[str, Any] = {"pre": [], "post": [], "observed": []}
    names = ("shuttle.observed_pre_frames", "shuttle.observed_post_frames",
             "shuttle.pre_speed_px_per_s", "shuttle.post_speed_px_per_s",
             "shuttle.pre_speed_bh_per_s", "shuttle.post_speed_bh_per_s",
             "shuttle.direction_change_deg", "shuttle.post_image_direction_deg",
             "shuttle.max_turn_near_contact_deg", "shuttle.rejected_jump_frames",
             "shuttle.fragment_break_in_window")
    if centre is None or lo is None:
        why = "CONTACT_FRAME_NOT_IN_TRAJECTORY" if centre is None else "NO_WINDOW"
        for n in names:
            out[n] = signal(MISSING, source=src, reason=why)
        return out, meta
    seg = centre["segment"]
    pts = [idx[f] for f in range(lo, hi + 1) if f in idx and idx[f]["segment"] == seg]
    obs = [p for p in pts if p["status"] == "OBSERVED"]
    meta["observed"] = obs
    n = int(cfg["shuttle_points_each_side"])
    # each side keeps to the trajectory fragment nearest the contact: a fragment break (a
    # confident jump the trajectory could not link) is never bridged by a velocity
    before = [p for p in obs if p["frame"] <= frame]
    after = [p for p in obs if p["frame"] >= frame]
    pre = [p for p in before if p["fragment"] == before[-1]["fragment"]][-n:] if before else []
    post = [p for p in after if p["fragment"] == after[0]["fragment"]][:n] if after else []
    meta["pre"], meta["post"] = pre, post
    out["shuttle.observed_pre_frames"] = signal(
        MEASURED, sum(1 for p in obs if p["frame"] < frame), "frames", src)
    out["shuttle.observed_post_frames"] = signal(
        MEASURED, sum(1 for p in obs if p["frame"] > frame), "frames", src)
    rejected = sum(1 for p in pts if p["status"] == "REJECTED_IMPLAUSIBLE_JUMP")
    out["shuttle.rejected_jump_frames"] = signal(MEASURED, rejected, "frames", src)
    out["shuttle.fragment_break_in_window"] = signal(
        MEASURED, len({p["fragment"] for p in obs}) > 1, None, src)
    need = int(cfg["min_shuttle_points_each_side"])
    implausible = cfg["implausible_shuttle_speed_bh_per_s"]

    def speed(side):
        vals = []
        for a, b in zip(side, side[1:]):
            dt = None
            if _num(a.get("t")) and _num(b.get("t")) and b["t"] > a["t"]:
                dt = b["t"] - a["t"]
            elif clock.fps and b["frame"] > a["frame"]:
                dt = (b["frame"] - a["frame"]) / clock.fps
            if a["fragment"] != b["fragment"] or dt is None or \
                    b["frame"] - a["frame"] > cfg["max_link_gap_frames"] + 1:
                continue
            vals.append(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) / dt)
        return statistics.median(vals) if vals else None

    vec = {}
    for label, side in (("pre", pre), ("post", post)):
        sp = speed(side) if len(side) >= need else None
        if sp is None:
            why = "FEWER_THAN_%d_OBSERVED_POINTS_%s_CONTACT" % (
                need, "BEFORE" if label == "pre" else "AFTER") if len(side) < need else \
                "NO_LINKABLE_OBSERVED_PAIR"
            out["shuttle.%s_speed_px_per_s" % label] = signal(MISSING, source=src, reason=why)
            out["shuttle.%s_speed_bh_per_s" % label] = signal(MISSING, source=src, reason=why)
            continue
        vec[label] = (side[-1]["x"] - side[0]["x"], side[-1]["y"] - side[0]["y"])
        out["shuttle.%s_speed_px_per_s" % label] = signal(
            MEASURED, _r(sp, 2), "px_per_s", src, perspective_confounded=True)
        if h is None:
            out["shuttle.%s_speed_bh_per_s" % label] = signal(
                MISSING, source=src, reason="NO_HITTER_BOX_FOR_SCALE")
        elif sp / h > implausible:
            out["shuttle.%s_speed_bh_per_s" % label] = signal(
                AMBIGUOUS, source=src, reason="IMPLAUSIBLE_SPEED_ABOVE_%g_BH_PER_S"
                % implausible, perspective_confounded=True)
        else:
            out["shuttle.%s_speed_bh_per_s" % label] = signal(
                MEASURED, _r(sp / h, 3), "bh_per_s", src, perspective_confounded=True)
    if "pre" in vec and "post" in vec:
        ang = _angle(vec["pre"], vec["post"])
        out["shuttle.direction_change_deg"] = signal(
            MEASURED, _r(ang, 2), "deg", src, perspective_confounded=True) if ang is not None \
            else signal(MISSING, source=src, reason="ZERO_DISPLACEMENT")
    else:
        out["shuttle.direction_change_deg"] = signal(
            MISSING, source=src, reason="NEEDS_OBSERVED_POINTS_BOTH_SIDES_OF_CONTACT")
    if "post" in vec:
        out["shuttle.post_image_direction_deg"] = signal(
            MEASURED, _r(math.degrees(math.atan2(-vec["post"][1], vec["post"][0])), 2) + 0.0,
            "deg_ccw_from_image_right", src, perspective_confounded=True,
            rule_use="NOT_USED_PERSPECTIVE_CONFOUNDED")
    else:
        out["shuttle.post_image_direction_deg"] = signal(
            MISSING, source=src, reason="NO_POST_CONTACT_VECTOR")
    reach = int(cfg["contact_reach_frames"])
    turns = [(p["direction_change_deg"], p["frame"]) for p in obs
             if abs(p["frame"] - frame) <= reach and _num(p.get("direction_change_deg"))]
    if turns:
        deg, f = max(turns)
        out["shuttle.max_turn_near_contact_deg"] = signal(
            MEASURED, deg, "deg", "shuttle_trajectory direction_change_deg (observed "
            "neighbours)", frame_offset=f - frame, perspective_confounded=True)
    else:
        out["shuttle.max_turn_near_contact_deg"] = signal(
            MISSING, source=src, reason="NO_OBSERVED_TURN_WITHIN_%d_FRAMES" % reach)
    return out, meta


def _contact_signals(ctx, hit: Dict[str, Any], attribution: Dict[str, Any],
                     links: Dict[int, Dict[str, Any]], h: Optional[float], clock: _Clock,
                     cfg: Dict[str, Any]) -> Dict[str, Any]:
    frame = hit["frame_index"]
    reach = int(cfg["contact_reach_frames"])
    idx = getattr(ctx, "idx", None) or {}
    out = {"contact.source_status": signal(
        MEASURED, hit.get("contact_status"), None, "existing contact events (never "
        "re-detected)", validated=False)}
    t_line, t_hit = clock.t(frame), hit.get("contact_time_s")
    out["contact.time_s"] = signal(MEASURED, _r(t_line, 6), "s", "analysis timeline") \
        if t_line is not None else (signal(MEASURED, _r(t_hit, 6), "s", "contact event")
                                    if _num(t_hit) else
                                    signal(MISSING, source="timeline",
                                           reason="NO_TIMESTAMP_FOR_FRAME"))
    if t_line is not None and _num(t_hit):
        out["contact.time_disagreement_s"] = signal(
            MEASURED, _r(t_hit - t_line, 6), "s", "contact event minus timeline")
    else:
        out["contact.time_disagreement_s"] = signal(
            MISSING, source="contact event vs timeline", reason="ONE_SIDE_HAS_NO_TIME")
    best = None
    for f, L in links.items():
        p = idx.get(f)
        if abs(f - frame) > reach or L["state"] != LINKED or p is None or \
                p["status"] != "OBSERVED":
            continue
        d = math.hypot(p["x"] - L["centre"][0], p["y"] - L["centre"][1]) / h
        if best is None or (abs(f - frame), d) < (abs(best[1] - frame), best[0]):
            best = (d, f)
    src = "linked racket box centre vs OBSERVED shuttle, same frame"
    if best is not None:
        out["contact.racket_shuttle_distance_bh"] = signal(
            MEASURED, _r(best[0]), "bh", src, frame_offset=best[1] - frame)
    else:
        has_racket = any(L["state"] == LINKED for f, L in links.items()
                         if abs(f - frame) <= reach)
        has_shuttle = any((idx.get(f) or {}).get("status") == "OBSERVED"
                          for f in range(frame - reach, frame + reach + 1))
        why = ("NO_LINKED_RACKET_WITHIN_%d_FRAMES" % reach) if not has_racket else \
            ("NO_OBSERVED_SHUTTLE_WITHIN_%d_FRAMES" % reach) if not has_shuttle else \
            "RACKET_AND_SHUTTLE_NEVER_IN_THE_SAME_FRAME"
        if h is None:
            why = "HITTER_UNKNOWN_OR_UNMEASURED"
        out["contact.racket_shuttle_distance_bh"] = signal(MISSING, source=src, reason=why)
    row = None
    if attribution.get("attribution") == "TRACK":
        row = next((r for r in ((attribution.get("evidence_refs") or {}).get(
            "players_considered") or []) if r.get("track_id") == attribution.get("track_id")),
            None)
    out["contact.wrist_shuttle_reach_ratio"] = signal(
        MEASURED, row["reach_ratio"], "wrist_to_shuttle_over_box_height",
        "doubles_attribution (unchanged)") if row and _num(row.get("reach_ratio")) else \
        signal(MISSING, source="doubles_attribution (unchanged)", reason="HITTER_UNKNOWN")
    return out


# ------------------------------------------------------------------ the model-ready tensor
CHANNELS: Tuple[str, ...] = (
    ("t_rel_s", "hitter.present", "hitter.box_height_over_frame_height")
    + tuple("kp.%s.%s" % (n, a) for n in KEYPOINT_NAMES for a in ("x", "y"))
    + tuple("kp.%s.confidence" % n for n in KEYPOINT_NAMES)
    + ("racket.dx", "racket.dy", "shuttle.dx", "shuttle.dy", "court.x", "court.y"))

TEMPORAL_INPUT_SPEC = {
    "schema": TENSOR_SCHEMA,
    "layout": "T x C, T = 2 * half_window_frames + 1 centred on the contact frame",
    "channels": list(CHANNELS),
    "normalisation": "positions relative to the hitter box centre in hitter box heights; "
                     "image y grows downward; t_rel_s from the analysis timeline",
    "mask": "1 = measured; 0 = missing, invisible, outside the window or across a possible "
            "track switch. Masked values are None (NaN in as_arrays), never zero-filled",
    "racket": "LINKED frames only; racket orientation is not a channel (unavailable)",
    "shuttle": "OBSERVED points only, never interpolated or predicted",
    "court": "feet through a validated shot court only",
    "left_right": "COCO order kept; left/right labels are not trusted (about 13% mirrored)",
}


def temporal_tensor(ctx, frame: int, win: Dict[str, Any], track: Optional[Dict[str, Any]],
                    links: Dict[int, Dict[str, Any]], court, clock: _Clock,
                    cfg: Dict[str, Any], frame_height: Optional[float]) -> Dict[str, Any]:
    half = win.get("half_window_frames") or 0
    frames = list(range(frame - half, frame + half + 1))
    lo, hi = (win["frames"] if win.get("available") else (None, None))
    idx = getattr(ctx, "idx", None) or {}
    centre = idx.get(frame)
    seg_lo, seg_hi = track["segment"] if track else (None, None)
    thr = cfg["keypoint_min_confidence"]
    values: List[List[Any]] = []
    mask: List[List[int]] = []
    t_c = clock.t(frame)
    for f in frames:
        v: Dict[str, Any] = {}
        inside = lo is not None and lo <= f <= hi and f in ctx.by_frame
        if inside:
            tf = clock.t(f)
            v["t_rel_s"] = (tf - t_c) if (tf is not None and t_c is not None) else \
                ((f - frame) / clock.fps if clock.fps else None)
        row = track["measured"].get(f) if (track and inside and
                                           seg_lo <= f <= seg_hi) else None
        if row is not None:
            bb = row["bbox"]
            bh = bb[3] - bb[1]
            cx, cy = _centre(bb)
            v["hitter.present"] = 1.0
            if frame_height:
                v["hitter.box_height_over_frame_height"] = bh / frame_height
            kp = visible_keypoints(row, thr)
            for n, (x, y, c) in kp.items():
                v["kp.%s.x" % n], v["kp.%s.y" % n] = (x - cx) / bh, (y - cy) / bh
                v["kp.%s.confidence" % n] = c
            L = links.get(f)
            if L and L["state"] == LINKED:
                v["racket.dx"] = (L["centre"][0] - cx) / bh
                v["racket.dy"] = (L["centre"][1] - cy) / bh
            p = idx.get(f)
            if p is not None and centre is not None and p["segment"] == centre["segment"] \
                    and p["status"] == "OBSERVED":
                v["shuttle.dx"], v["shuttle.dy"] = (p["x"] - cx) / bh, (p["y"] - cy) / bh
            if court is not None and _feet(row):
                x, y = court.to_court(*_feet(row))
                if math.isfinite(x) and math.isfinite(y):
                    v["court.x"], v["court.y"] = x, y
        values.append([_r(v.get(c), 5) if v.get(c) is not None else None for c in CHANNELS])
        mask.append([0 if v.get(c) is None else 1 for c in CHANNELS])
    return {"schema": TENSOR_SCHEMA, "frames": frames, "channels": list(CHANNELS),
            "values": values, "mask": mask, "shape": [len(frames), len(CHANNELS)]}


def as_arrays(tensor: Dict[str, Any]):
    """(values float32 with NaN where masked, mask uint8), each T x C, for a model."""
    import numpy as np
    vals = np.array([[np.nan if v is None else v for v in row] for row in tensor["values"]],
                    dtype=np.float32).reshape(tensor["shape"])
    return vals, np.array(tensor["mask"], dtype=np.uint8).reshape(tensor["shape"])


class ResearchTemporalModel:
    """The TCN-or-equivalent slot over TEMPORAL_INPUT_SPEC. It holds no weights and contains
    no fitting code. It refuses every prediction, and `training_status` says why: no label
    exists that a model may learn from."""

    architecture = "temporal convolution (TCN) or equivalent over TEMPORAL_INPUT_SPEC"
    input_spec = TEMPORAL_INPUT_SPEC
    ELIGIBLE_LABEL_REQUIREMENTS = (
        "footage passes the project's rights gate for training on its exact bytes",
        "participant consent recorded for the session",
        "labels from the blind two-pass workflow, adjudicated (CONFIRMED_AGREEMENT/RESOLVED)",
        "no AI or reference suggestion visible while labelling (ai_suggestions_shown false)",
        "an owner-approved four-player taxonomy",
        "labels independent of this rule baseline (never its own outputs)")

    def __init__(self):
        self.weights = None

    def training_status(self) -> Dict[str, Any]:
        return {"state": "TRAINING_BLOCKED", "weights": None,
                "reasons": ["NO_ELIGIBLE_LABELS", "TAXONOMY_NOT_APPROVED",
                            "NO_RIGHTS_CLEARED_FOUR_PLAYER_FOOTAGE"],
                "eligible_label_requirements": list(self.ELIGIBLE_LABEL_REQUIREMENTS)}

    def predict(self, tensor: Dict[str, Any]) -> Dict[str, Any]:
        shape_ok = isinstance(tensor, dict) and tensor.get("schema") == TENSOR_SCHEMA and \
            tensor.get("channels") == list(CHANNELS)
        return {"status": "MODEL_NOT_AVAILABLE", "label": None, "scores": None,
                "reasons": ["NO_WEIGHTS", "TRAINING_BLOCKED"] +
                ([] if shape_ok else ["INPUT_DOES_NOT_MATCH_TEMPORAL_INPUT_SPEC"])}


# ------------------------------------------------------------------ one hit
def extract(ctx, hit: Dict[str, Any], attribution: Dict[str, Any],
            cfg: Optional[Dict[str, Any]] = None, bad_frames: Sequence[int] = (),
            frame_height: Optional[float] = None, with_tensor: bool = True) -> Dict[str, Any]:
    """The feature record of one hit. `bad_frames`: frame indices the caller found duplicated
    or malformed in the input records; one inside the window is flagged, never repaired."""
    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    frame = hit["frame_index"]
    clock = _Clock(ctx)
    win = window_bounds(ctx, frame, cfg)
    run = ctx.run_for(frame)
    court = ctx.court_for(run) if run is not None else None
    flags: List[str] = []
    lo, hi = win["frames"] if win["available"] else (None, None)
    if not win["available"]:
        flags.append(win["reason"])
    bad_in = sorted(f for f in set(bad_frames) if lo is not None and lo <= f <= hi)
    if bad_in:
        flags.append("FRAME_INDEX_ERROR_IN_WINDOW")
    if frame not in ctx.by_frame:
        flags.append("CONTACT_FRAME_NOT_IN_RECORDS")
    known = attribution.get("attribution") == "TRACK" and _int(attribution.get("track_id"))
    track = None
    if known and win["available"]:
        track = hitter_track(ctx.by_frame, attribution["track_id"], lo, hi, frame, cfg)
        flags += track["flags"]
        if track["identity_at_contact"] != MEASURED:
            flags.append("HITTER_IDENTITY_AMBIGUOUS_AT_CONTACT")
    h = track["box_height_px"] if track else None
    idx = getattr(ctx, "idx", None) or {}
    striking_ref = None
    if known:
        row = next((r for r in ((attribution.get("evidence_refs") or {}).get(
            "players_considered") or []) if r.get("track_id") == attribution["track_id"]), {})
        p = idx.get(row.get("evidence_frame")) if _int(row.get("evidence_frame")) else None
        if p is not None and p.get("status") == "OBSERVED":
            striking_ref = (p["x"], p["y"])
    signals: Dict[str, Any] = {}
    links: Dict[int, Dict[str, Any]] = {}
    meta = {"pose_frame": None, "striking_wrist": None}
    if track is not None and h is not None:
        pose, meta = _pose_signals(track, frame, striking_ref, clock, cfg)
        signals.update(pose)
        signals.update(_court_signals(track, frame, court, clock, cfg))
        rk, links = _racket_signals(ctx, track, frame, clock, cfg)
        signals.update(rk)
    else:
        why = "HITTER_UNKNOWN" if not known else (
            "NO_WINDOW" if not win["available"] else "NO_MEASURED_HITTER_BOX")
        for n in ("pose.frame_offset", "pose.visible_keypoints",
                  "pose.striking_wrist_height_bh", "pose.highest_wrist_height_bh",
                  "pose.striking_elbow_angle_deg", "pose.striking_arm_elevation_deg",
                  "pose.trunk_lean_deg", "pose.wrist_peak_speed_bh_per_s",
                  "pose.wrist_peak_offset_s", "pose.striking_wrist_vertical_velocity_bh_per_s",
                  "court.half", "court.depth_from_net", "court.lateral_x",
                  "player.feet_speed_pre_contact_bh_per_s", "racket.link_at_contact",
                  "racket.head_offset_at_contact_bh", "racket.detection_confidence_at_contact",
                  "racket.linked_frames", "racket.ambiguous_frames", "racket.missing_frames",
                  "racket.peak_speed_bh_per_s", "racket.speed_at_contact_bh_per_s",
                  "racket.peak_acceleration_bh_per_s2"):
            signals[n] = signal(MISSING, reason=why)
        signals["racket.orientation"] = signal(UNAVAILABLE,
                                               reason="AXIS_ALIGNED_BOX_HAS_NO_ORIENTATION")
    sh, _ = _shuttle_signals(ctx, frame, lo, hi, h, clock, cfg)
    signals.update(sh)
    signals.update(_contact_signals(ctx, hit, attribution, links, h, clock, cfg))
    if clock.used_fallback:
        flags.append("SOME_INTERVALS_FROM_FRAMES_OVER_FPS")
    rec = {
        "schema": FEATURE_SCHEMA, "version": VERSION, "config_fingerprint": fingerprint(cfg),
        "event_id": hit.get("event_id"), "frame_index": frame, "window": win,
        "bad_frames_in_window": bad_in,
        "hitter": {"attribution": attribution.get("attribution"),
                   "track_id": attribution.get("track_id") if known else None,
                   "track_id_space": "LOCAL_TRACKER_ID_NOT_A_PERSON",
                   "identity_at_contact": (track or {}).get("identity_at_contact"),
                   "identity_reason": (track or {}).get("identity_reason"),
                   "continuous_segment": (track or {}).get("segment"),
                   "duplicate_frames": (track or {}).get("duplicates", []),
                   "jump_frames": (track or {}).get("jumps", []),
                   "predicted_frames": (track or {}).get("predicted_frames", []),
                   "pose_frame": meta["pose_frame"], "striking_wrist": meta["striking_wrist"],
                   "box_height_px": _r(h, 2)},
        "signals": signals,
        "flags": sorted(set(flags)),
        "provenance": {"pixels": "SOURCE_VIDEO_PIXELS",
                       "frame_index": "RECORD_FRAME_INDEX_0_BASED_PRESENTATION_ORDER",
                       "timebase": getattr(getattr(ctx, "timeline", None), "source", None),
                       "track_ids": "LOCAL_TRACKER_IDS_NOT_PERSONS",
                       "court": "court_policy shot plan; None without a validated court",
                       "shuttle": "shuttle_trajectory OBSERVED points only",
                       "racket": "per-frame wrist link, unvalidated"},
    }
    if with_tensor:
        rec["tensor"] = temporal_tensor(ctx, frame, win, track, links, court, clock, cfg,
                                        frame_height)
    return rec
