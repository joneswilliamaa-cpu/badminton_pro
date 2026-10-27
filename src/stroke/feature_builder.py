"""
Temporal feature construction for stroke classification (Phases 4 and 5).

WHAT ONE SAMPLE IS
    A (T, F) array: T frames of evidence around one annotated contact frame, F features
    per frame. The contact frame is the anchor, and the label is the SOURCE stroke label
    of that contact - never a label borrowed from a neighbouring stroke.

TWO WINDOW MODES, KEPT SEPARATE ON PURPOSE
    OFFLINE   [t - pre, t + post]. Uses frames after the contact. This is legitimate for
              post-match analysis and it is where the discriminative evidence lives: a
              smash and a drop look alike at contact and differ entirely afterwards.
    ONLINE    [t - pre_online, t]. Causal. Nothing after the contact is read, so the same
              model shape can run in a live pipeline. It is a strictly harder task and is
              reported as its own number rather than compared to the offline one as if
              they measured the same thing.

    A model trained offline must never be served online. The window mode is stored in the
    checkpoint and `stroke_inference` refuses a mismatch.

COORDINATES
    Everything spatial is in normalised court coordinates via `court_frame.CourtFrame`,
    except pose keypoints, which are bbox-relative. Pose in court coordinates would make
    a tall player near the camera look like a different stroke; bbox-relative pose is
    scale and position invariant, which is what a stroke shape needs. Both are kept: the
    body's COURT position is carried separately by the hitter/wrist groups.

MISSING EVIDENCE IS MASKED, NOT IMPUTED
    Every optional group has a `*_present` flag. When evidence is absent the flag is 0 and
    that group's values are 0. A zero with a 0 flag beside it is recoverable; a zero
    without one is indistinguishable from a measurement of zero. Nothing is interpolated,
    forward-filled or smoothed across a gap.

RACKET FEATURES ARE ABSENT, AND THAT IS RECORDED
    BFMD publishes no racket annotation family - the directory is empty. Training on
    racket boxes produced by the racket detector would be training on unvalidated
    pseudo-labels, and including a racket group that is always zero at training time and
    populated at inference time would be exactly the train/inference mismatch this
    project already has one of. So v1 carries no racket features and uses the WRIST as the
    documented proxy. `RACKET_STATUS` says so, and the report repeats it.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.stroke.court_frame import KP, KEYPOINT_NAMES, CourtFrame

SCHEMA_VERSION = "stroke_temporal_features/1"

RACKET_STATUS = {
    "racket_features_present": False,
    "reason": ("BFMD publishes no racket annotation family; the unified racket directory "
               "is empty. Detector output would be an unvalidated pseudo-label at "
               "training time and a real measurement at inference time, which is a "
               "train/inference distribution mismatch."),
    "proxy_used": "left_wrist / right_wrist position and speed",
}

# ---------------------------------------------------------------- window modes
MODE_OFFLINE = "offline"
MODE_ONLINE = "online"
WINDOW_MODES = (MODE_OFFLINE, MODE_ONLINE)

# Frame counts at 30 fps. DECLARED here and overridable from the CLI so the window can be
# determined experimentally, as Phase 4 asks, without a magic number hiding in the code.
DEFAULT_PRE = 15
DEFAULT_POST = 15
DEFAULT_ONLINE_PRE = 30

# Joints whose court position is carried explicitly. The arm chain is what distinguishes
# an overhead strike from a lift, and the wrist stands in for the racket head.
COURT_JOINTS = ("left_wrist", "right_wrist", "left_elbow", "right_elbow",
                "left_shoulder", "right_shoulder")
WRISTS = ("left_wrist", "right_wrist")


def _feature_names(pre: int, post: int) -> List[str]:
    """The feature order. Built once, asserted against every vector produced."""
    names: List[str] = []
    # ---- pose shape, bbox-relative
    for n in KEYPOINT_NAMES:
        names += [f"pose.{n}.x_rel", f"pose.{n}.y_rel"]
    for n in KEYPOINT_NAMES:
        names.append(f"pose.{n}.visibility")
    # ---- hitter body in court space
    names += ["player.present", "player.court_x", "player.court_y",
              "player.bbox_w_norm", "player.bbox_h_norm", "player.bbox_aspect"]
    # ---- hitter kinematics
    names += ["player.vx", "player.vy", "player.speed",
              "player.ax", "player.ay", "player.accel"]
    # ---- arm chain in court space + wrist kinematics (the racket proxy)
    for j in COURT_JOINTS:
        names += [f"joint.{j}.court_x", f"joint.{j}.court_y"]
    for j in WRISTS:
        names += [f"joint.{j}.speed", f"joint.{j}.accel"]
    # ---- shuttle
    names += ["shuttle.present", "shuttle.court_x", "shuttle.court_y",
              "shuttle.vx", "shuttle.vy", "shuttle.speed",
              "shuttle.ax", "shuttle.ay", "shuttle.accel",
              "shuttle.dir_sin", "shuttle.dir_cos"]
    # ---- interaction
    names += ["interaction.shuttle_to_nearest_wrist",
              "interaction.shuttle_to_player_feet",
              "interaction.shuttle_to_player_torso",
              "interaction.shuttle_signed_net_distance",
              "interaction.player_signed_net_distance",
              "interaction.shuttle_minus_player_y",
              "interaction.shuttle_above_player_head"]
    # ---- opponent
    names += ["opponent.present", "opponent.court_x", "opponent.court_y",
              "opponent.distance_to_player"]
    # ---- frame context
    names += ["context.court_valid", "context.is_contact_frame",
              "context.relative_position"]
    return names


FEATURE_NAMES = _feature_names(DEFAULT_PRE, DEFAULT_POST)
FEATURE_COUNT = len(FEATURE_NAMES)
FEATURE_INDEX = {n: i for i, n in enumerate(FEATURE_NAMES)}

FEATURE_GROUPS = {
    "pose_shape": [n for n in FEATURE_NAMES if n.startswith("pose.") and
                   not n.endswith(".visibility")],
    "pose_visibility": [n for n in FEATURE_NAMES if n.endswith(".visibility")],
    "player": [n for n in FEATURE_NAMES if n.startswith("player.")],
    "joints": [n for n in FEATURE_NAMES if n.startswith("joint.")],
    "shuttle": [n for n in FEATURE_NAMES if n.startswith("shuttle.")],
    "interaction": [n for n in FEATURE_NAMES if n.startswith("interaction.")],
    "opponent": [n for n in FEATURE_NAMES if n.startswith("opponent.")],
    "context": [n for n in FEATURE_NAMES if n.startswith("context.")],
}


class FeatureBuildError(ValueError):
    """A window could not be built and the caller must not receive a partial one."""


def window_frames(contact_frame: int, mode: str = MODE_OFFLINE,
                  pre: int = DEFAULT_PRE, post: int = DEFAULT_POST,
                  online_pre: int = DEFAULT_ONLINE_PRE) -> List[int]:
    """
    The frame indices of one window, in temporal order.

    ONLINE mode ends ON the contact frame. It does not end one frame before: the contact
    frame itself is observable the moment it happens, and excluding it would throw away
    the anchor.
    """
    if mode == MODE_OFFLINE:
        return list(range(contact_frame - int(pre), contact_frame + int(post) + 1))
    if mode == MODE_ONLINE:
        return list(range(contact_frame - int(online_pre), contact_frame + 1))
    raise FeatureBuildError(f"unknown window mode {mode!r}; expected {WINDOW_MODES}")


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _safe(v: float) -> float:
    return float(v) if _finite(v) else 0.0


def _pose_court_points(pose: dict, court: CourtFrame) -> Dict[str, Tuple[float, float]]:
    """Named keypoints in normalised court coordinates. Absent names are simply missing."""
    out: Dict[str, Tuple[float, float]] = {}
    kps = pose.get("keypoints_pixels")
    if not (isinstance(kps, list) and len(kps) == len(KEYPOINT_NAMES)):
        return out
    vis = pose.get("visibility") or [1.0] * len(KEYPOINT_NAMES)
    wanted = set(COURT_JOINTS) | {"left_hip", "right_hip", "nose",
                                  "left_ankle", "right_ankle"}
    for name in wanted:
        i = KP[name]
        p = kps[i]
        if not (isinstance(p, (list, tuple)) and len(p) >= 2
                and _finite(p[0]) and _finite(p[1])):
            continue
        if float(vis[i] if i < len(vis) else 1.0) <= 0.0:
            continue
        cx, cy = court.to_court(float(p[0]), float(p[1]))
        if math.isfinite(cx) and math.isfinite(cy):
            out[name] = (cx, cy)
    return out


def _pose_rel(pose: dict) -> Tuple[np.ndarray, np.ndarray]:
    """
    Keypoints relative to the player's own bbox, plus visibility.

    Returns (34,) interleaved x,y and (17,) visibility. A keypoint outside its own bbox is
    kept as-is: the source model put it there, and clamping it would hide a bad pose.
    """
    rel = np.zeros(len(KEYPOINT_NAMES) * 2, dtype=np.float32)
    vis = np.zeros(len(KEYPOINT_NAMES), dtype=np.float32)
    kps = pose.get("keypoints_pixels")
    bb = pose.get("bbox")
    if not (isinstance(kps, list) and len(kps) == len(KEYPOINT_NAMES)
            and isinstance(bb, list) and len(bb) == 4):
        return rel, vis
    x0, y0, x1, y1 = (float(v) for v in bb)
    w = max(1e-6, abs(x1 - x0))
    h = max(1e-6, abs(y1 - y0))
    ox, oy = min(x0, x1), min(y0, y1)
    v_src = pose.get("visibility") or [1.0] * len(KEYPOINT_NAMES)
    for i, p in enumerate(kps):
        if not (isinstance(p, (list, tuple)) and len(p) >= 2
                and _finite(p[0]) and _finite(p[1])):
            continue
        rel[2 * i] = (float(p[0]) - ox) / w
        rel[2 * i + 1] = (float(p[1]) - oy) / h
        vis[i] = _safe(v_src[i] if i < len(v_src) else 1.0)
    return rel, vis


def _diff(series: List[Optional[Tuple[float, float]]], i: int, dt: float
          ) -> Tuple[float, float]:
    """
    Central difference where both neighbours exist, one-sided where only one does, zero
    where neither does. Never across a gap: a missing neighbour yields no velocity rather
    than a velocity computed over an unknown interval.
    """
    n = len(series)
    prev = series[i - 1] if i - 1 >= 0 else None
    nxt = series[i + 1] if i + 1 < n else None
    cur = series[i]
    if prev is not None and nxt is not None:
        return ((nxt[0] - prev[0]) / (2 * dt), (nxt[1] - prev[1]) / (2 * dt))
    if cur is not None and prev is not None:
        return ((cur[0] - prev[0]) / dt, (cur[1] - prev[1]) / dt)
    if cur is not None and nxt is not None:
        return ((nxt[0] - cur[0]) / dt, (nxt[1] - cur[1]) / dt)
    return (0.0, 0.0)


def _causal_diff(series: List[Optional[Tuple[float, float]]], i: int, dt: float
                 ) -> Tuple[float, float]:
    """Backward difference only. Used in ONLINE mode so no future frame is read."""
    cur = series[i]
    prev = series[i - 1] if i - 1 >= 0 else None
    if cur is not None and prev is not None:
        return ((cur[0] - prev[0]) / dt, (cur[1] - prev[1]) / dt)
    return (0.0, 0.0)


class WindowBuilder:
    """
    Builds one (T, F) window from per-frame evidence.

    Evidence is supplied as plain dicts keyed by frame index, so the SAME builder serves
    the annotation corpus at training time and the live perception record at inference
    time. That shared path is what keeps train and inference preprocessing identical - the
    failure mode that broke the previous stroke arm.
    """

    def __init__(self, court: CourtFrame, fps: float = 30.0,
                 mode: str = MODE_OFFLINE, pre: int = DEFAULT_PRE,
                 post: int = DEFAULT_POST, online_pre: int = DEFAULT_ONLINE_PRE):
        if mode not in WINDOW_MODES:
            raise FeatureBuildError(f"unknown window mode {mode!r}")
        self.court = court
        self.fps = float(fps) if fps and fps > 0 else 30.0
        self.dt = 1.0 / self.fps
        self.mode = mode
        self.pre = int(pre)
        self.post = int(post)
        self.online_pre = int(online_pre)
        self.causal = mode == MODE_ONLINE

    @property
    def window_length(self) -> int:
        return (self.pre + self.post + 1) if self.mode == MODE_OFFLINE \
            else (self.online_pre + 1)

    def frames_for(self, contact_frame: int) -> List[int]:
        return window_frames(contact_frame, self.mode, self.pre, self.post,
                             self.online_pre)

    # ------------------------------------------------------------------ main entry
    def build(self, contact_frame: int, side: Optional[str],
              poses_by_frame: Dict[int, Sequence[dict]],
              shuttle_by_frame: Dict[int, dict],
              court_valid_by_frame: Optional[Dict[int, bool]] = None,
              ) -> Dict[str, Any]:
        """
        One sample.

        Returns a dict with `features` (T, F) float32, plus the availability accounting
        that makes the sample auditable: how many frames carried a pose, how many carried
        a shuttle, and how the hitter was associated.
        """
        from src.stroke.court_frame import associate_hitter, pose_feet_image

        frames = self.frames_for(int(contact_frame))
        T = len(frames)
        assert T == self.window_length

        anchor = int(contact_frame)
        anchor_poses = list(poses_by_frame.get(anchor) or [])
        assoc = associate_hitter(anchor_poses, side, self.court)
        if assoc["hitter"] is None:
            return {
                "features": None,
                "status": "REJECTED",
                "reject_reason": f"HITTER_NOT_ASSOCIATED_{assoc['status']}",
                "association": assoc["status"],
                "association_margin": assoc["margin"],
                "pose_frames": 0, "shuttle_frames": 0,
                "window_frames": T, "window_mode": self.mode,
            }

        # ---- track the hitter across the window by nearest feet in court space.
        # Greedy and deterministic. Pose rows carry no identity, so a link has to be made
        # somehow; nearest-neighbour from the anchor outwards is the cheapest rule that
        # cannot silently swap players in the middle of a window, because it always walks
        # away from a frame whose identity is already established.
        hitter_seq: Dict[int, Optional[dict]] = {anchor: assoc["hitter"]}
        opp_seq: Dict[int, Optional[dict]] = {anchor: assoc["opponent"]}
        anchor_pos = assoc["hitter_court_xy"]
        ai = frames.index(anchor)

        def link(order: Sequence[int], seed_xy) -> None:
            last = seed_xy
            for idx in order:
                f = frames[idx]
                if f == anchor:
                    continue
                cands = [p for p in (poses_by_frame.get(f) or [])
                         if isinstance(p, dict)]
                best = None
                best_d = None
                best_xy = None
                others = []
                for p in cands:
                    feet = pose_feet_image(p)
                    if feet is None:
                        continue
                    cx, cy = self.court.to_court(*feet)
                    if not (math.isfinite(cx) and math.isfinite(cy)):
                        continue
                    d = math.hypot(cx - last[0], cy - last[1]) if last else None
                    others.append((p, cx, cy, d))
                    if d is not None and (best_d is None or d < best_d):
                        best, best_d, best_xy = p, d, (cx, cy)
                hitter_seq[f] = best
                if best is not None and best_xy is not None:
                    last = best_xy
                rest = [o for o in others if o[0] is not best]
                opp_seq[f] = rest[0][0] if len(rest) == 1 else None

        link(range(ai - 1, -1, -1), anchor_pos)
        link(range(ai + 1, T), anchor_pos)

        # ---- assemble raw per-frame series first, so kinematics can be differenced
        feet_series: List[Optional[Tuple[float, float]]] = []
        torso_series: List[Optional[Tuple[float, float]]] = []
        head_series: List[Optional[Tuple[float, float]]] = []
        joint_series: Dict[str, List[Optional[Tuple[float, float]]]] = {
            j: [] for j in COURT_JOINTS}
        shuttle_series: List[Optional[Tuple[float, float]]] = []
        opp_series: List[Optional[Tuple[float, float]]] = []
        pose_rel_series: List[Tuple[np.ndarray, np.ndarray]] = []
        bbox_series: List[Optional[Tuple[float, float]]] = []

        pose_frames = 0
        shuttle_frames = 0
        for f in frames:
            p = hitter_seq.get(f)
            if isinstance(p, dict):
                pose_frames += 1
                feet = pose_feet_image(p)
                feet_c = self.court.to_court(*feet) if feet else None
                if feet_c is not None and not all(math.isfinite(v) for v in feet_c):
                    feet_c = None
                feet_series.append(feet_c)
                pts = _pose_court_points(p, self.court)
                hips = [pts[k] for k in ("left_hip", "right_hip") if k in pts]
                torso_series.append(
                    (sum(h[0] for h in hips) / len(hips),
                     sum(h[1] for h in hips) / len(hips)) if hips else None)
                head_series.append(pts.get("nose"))
                for j in COURT_JOINTS:
                    joint_series[j].append(pts.get(j))
                pose_rel_series.append(_pose_rel(p))
                bb = p.get("bbox")
                if isinstance(bb, list) and len(bb) == 4 and all(
                        _finite(v) for v in bb):
                    w = abs(float(bb[2]) - float(bb[0]))
                    h = abs(float(bb[3]) - float(bb[1]))
                    bbox_series.append((w, h))
                else:
                    bbox_series.append(None)
            else:
                feet_series.append(None)
                torso_series.append(None)
                head_series.append(None)
                for j in COURT_JOINTS:
                    joint_series[j].append(None)
                pose_rel_series.append(
                    (np.zeros(len(KEYPOINT_NAMES) * 2, dtype=np.float32),
                     np.zeros(len(KEYPOINT_NAMES), dtype=np.float32)))
                bbox_series.append(None)

            s = shuttle_by_frame.get(f)
            if isinstance(s, dict) and _finite(s.get("x")) and _finite(s.get("y")):
                cx, cy = self.court.to_court(float(s["x"]), float(s["y"]))
                if math.isfinite(cx) and math.isfinite(cy):
                    shuttle_series.append((cx, cy))
                    shuttle_frames += 1
                else:
                    shuttle_series.append(None)
            else:
                shuttle_series.append(None)

            o = opp_seq.get(f)
            if isinstance(o, dict):
                of = pose_feet_image(o)
                oc = self.court.to_court(*of) if of else None
                opp_series.append(oc if oc and all(math.isfinite(v) for v in oc)
                                  else None)
            else:
                opp_series.append(None)

        d = _causal_diff if self.causal else _diff
        X = np.zeros((T, FEATURE_COUNT), dtype=np.float32)
        fw = float(self.court.width or 1280.0)
        fh = float(self.court.height or 720.0)
        half = max(1, (self.pre if self.mode == MODE_OFFLINE else self.online_pre))

        for i, f in enumerate(frames):
            row = X[i]
            c = 0
            rel, vis = pose_rel_series[i]
            row[c:c + rel.size] = rel
            c += rel.size
            row[c:c + vis.size] = vis
            c += vis.size

            feet = feet_series[i]
            row[c] = 1.0 if feet is not None else 0.0
            row[c + 1] = _safe(feet[0]) if feet else 0.0
            row[c + 2] = _safe(feet[1]) if feet else 0.0
            bb = bbox_series[i]
            row[c + 3] = _safe(bb[0] / fw) if bb else 0.0
            row[c + 4] = _safe(bb[1] / fh) if bb else 0.0
            row[c + 5] = _safe(bb[0] / bb[1]) if bb and bb[1] > 1e-6 else 0.0
            c += 6

            vx, vy = d(feet_series, i, self.dt)
            row[c], row[c + 1] = _safe(vx), _safe(vy)
            row[c + 2] = _safe(math.hypot(vx, vy))
            vprev = d(feet_series, i - 1, self.dt) if i - 1 >= 0 else (0.0, 0.0)
            ax, ay = (vx - vprev[0]) / self.dt, (vy - vprev[1]) / self.dt
            row[c + 3], row[c + 4] = _safe(ax), _safe(ay)
            row[c + 5] = _safe(math.hypot(ax, ay))
            c += 6

            for j in COURT_JOINTS:
                pt = joint_series[j][i]
                row[c] = _safe(pt[0]) if pt else 0.0
                row[c + 1] = _safe(pt[1]) if pt else 0.0
                c += 2
            for j in WRISTS:
                jvx, jvy = d(joint_series[j], i, self.dt)
                row[c] = _safe(math.hypot(jvx, jvy))
                pv = d(joint_series[j], i - 1, self.dt) if i - 1 >= 0 else (0.0, 0.0)
                row[c + 1] = _safe(math.hypot((jvx - pv[0]) / self.dt,
                                              (jvy - pv[1]) / self.dt))
                c += 2

            sh = shuttle_series[i]
            row[c] = 1.0 if sh is not None else 0.0
            row[c + 1] = _safe(sh[0]) if sh else 0.0
            row[c + 2] = _safe(sh[1]) if sh else 0.0
            svx, svy = d(shuttle_series, i, self.dt)
            row[c + 3], row[c + 4] = _safe(svx), _safe(svy)
            speed = math.hypot(svx, svy)
            row[c + 5] = _safe(speed)
            spv = d(shuttle_series, i - 1, self.dt) if i - 1 >= 0 else (0.0, 0.0)
            sax, say = (svx - spv[0]) / self.dt, (svy - spv[1]) / self.dt
            row[c + 6], row[c + 7] = _safe(sax), _safe(say)
            row[c + 8] = _safe(math.hypot(sax, say))
            if speed > 1e-9:
                row[c + 9] = _safe(svy / speed)
                row[c + 10] = _safe(svx / speed)
            c += 11

            near_wrist = None
            if sh is not None:
                ds = []
                for j in WRISTS:
                    pt = joint_series[j][i]
                    if pt is not None:
                        ds.append(math.hypot(sh[0] - pt[0], sh[1] - pt[1]))
                near_wrist = min(ds) if ds else None
            row[c] = _safe(near_wrist) if near_wrist is not None else 0.0
            row[c + 1] = _safe(math.hypot(sh[0] - feet[0], sh[1] - feet[1])) \
                if (sh and feet) else 0.0
            torso = torso_series[i]
            row[c + 2] = _safe(math.hypot(sh[0] - torso[0], sh[1] - torso[1])) \
                if (sh and torso) else 0.0
            row[c + 3] = _safe(self.court.signed_net_distance(sh[1])) if sh else 0.0
            row[c + 4] = _safe(self.court.signed_net_distance(feet[1])) if feet else 0.0
            row[c + 5] = _safe(sh[1] - feet[1]) if (sh and feet) else 0.0
            head = head_series[i]
            row[c + 6] = 1.0 if (sh and head and sh[1] < head[1]) else 0.0
            c += 7

            op = opp_series[i]
            row[c] = 1.0 if op is not None else 0.0
            row[c + 1] = _safe(op[0]) if op else 0.0
            row[c + 2] = _safe(op[1]) if op else 0.0
            row[c + 3] = _safe(math.hypot(op[0] - feet[0], op[1] - feet[1])) \
                if (op and feet) else 0.0
            c += 4

            cv = True
            if court_valid_by_frame is not None:
                cv = bool(court_valid_by_frame.get(f, False))
            row[c] = 1.0 if cv else 0.0
            row[c + 1] = 1.0 if f == anchor else 0.0
            row[c + 2] = float(f - anchor) / float(half)
            c += 3

            if c != FEATURE_COUNT:
                raise FeatureBuildError(
                    f"wrote {c} features but the schema declares {FEATURE_COUNT}. The "
                    f"schema and the writer must never disagree.")

        if not np.all(np.isfinite(X)):
            bad = int(np.sum(~np.isfinite(X)))
            X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
            nonfinite = bad
        else:
            nonfinite = 0

        return {
            "features": X,
            "status": "OK",
            "reject_reason": None,
            "association": assoc["status"],
            "association_margin": assoc["margin"],
            "pose_frames": pose_frames,
            "shuttle_frames": shuttle_frames,
            "window_frames": T,
            "window_mode": self.mode,
            "nonfinite_replaced": nonfinite,
            "anchor_frame": anchor,
            "frames": frames,
        }


def schema_dict(mode: str = MODE_OFFLINE, pre: int = DEFAULT_PRE,
                post: int = DEFAULT_POST,
                online_pre: int = DEFAULT_ONLINE_PRE) -> Dict[str, Any]:
    """The full feature contract, for the checkpoint and the report."""
    T = (pre + post + 1) if mode == MODE_OFFLINE else (online_pre + 1)
    return {
        "schema_version": SCHEMA_VERSION,
        "window_mode": mode,
        "window_length_frames": T,
        "pre_frames": pre if mode == MODE_OFFLINE else online_pre,
        "post_frames": post if mode == MODE_OFFLINE else 0,
        "uses_future_frames": mode == MODE_OFFLINE,
        "feature_count_per_frame": FEATURE_COUNT,
        "total_dimensions": T * FEATURE_COUNT,
        "feature_names": list(FEATURE_NAMES),
        "feature_groups": {k: len(v) for k, v in FEATURE_GROUPS.items()},
        "coordinate_space": "normalised court unit rectangle; pose is bbox-relative",
        "missing_evidence": "masked with a *_present flag; never imputed or interpolated",
        "racket": dict(RACKET_STATUS),
    }
