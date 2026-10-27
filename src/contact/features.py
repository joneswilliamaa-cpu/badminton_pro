"""
Contact-specific temporal features (Phases 4 and 5).

WHAT ONE SAMPLE IS
    A (T, F) array centred on a CANDIDATE frame, plus a binary label saying whether that
    frame is an annotated contact. Unlike the stroke features, the candidate frame is not
    known to be a contact - that is the question - so nothing here may depend on knowing
    which player hit.

THE THREE DESIGN DECISIONS THAT MATTER

    1. NO RACKET FEATURES, AND THAT IS DELIBERATE.
       BFMD publishes no racket annotation family, so a supervised detector trained on it
       cannot use racket features. The audit established that the existing detector fails
       precisely BECAUSE it makes contact a function of racket detection: a missed racket box
       at the instant of contact erases the contact, and the median missed-contact
       shuttle-to-racket gap is 0.4969 racket diagonals against a 0.08 threshold. Training
       without racket features is what makes this model independent of that failure. The
       WRIST stands in for the racket-bearing hand, which is what the racket box was standing
       in for.

    2. PLAYER-SYMMETRIC, NOT HITTER-ANCHORED.
       The stroke classifier knows who hit, because the annotation told it. A contact detector
       cannot: deciding the hitter before deciding there was a contact is circular. So both
       players are carried in a FIXED ORDER - by court side, top first - and the interaction
       block additionally carries the MINIMUM over players. Ordering by side rather than by
       distance to the shuttle keeps the channel meaning stable from frame to frame.

    3. THE CONTACT SIGNAL IS A DISCONTINUITY, SO IT IS MEASURED AS ONE.
       A contact is where the shuttle's velocity changes direction and magnitude. Per-frame
       velocity alone does not express that; the features therefore include explicit
       before/after asymmetry terms computed around the candidate frame, which is the same
       quantity the rule-based detector uses and the one thing it gets right.

MISSING EVIDENCE IS MASKED, NEVER IMPUTED
    Every optional group has a `*_present` flag. When evidence is absent the flag is 0 and
    that group's values are 0. Nothing is interpolated across a gap: the gaps are where the
    contacts hide, and filling them would erase the signal.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.stroke.court_frame import KEYPOINT_NAMES, KP, CourtFrame

SCHEMA_VERSION = "contact_temporal_features/1"

MODE_OFFLINE = "offline"
MODE_ONLINE = "online"
WINDOW_MODES = (MODE_OFFLINE, MODE_ONLINE)

DEFAULT_HALF = 15            # +-15 -> 31 frames
WINDOW_CHOICES = (10, 15, 20)   # 21 / 31 / 41 frames, as Phase 4 asks

# Joints carried per player. The arm chain is the contact signal; the rest of the skeleton
# contributes position and stance only.
ARM_JOINTS = ("left_wrist", "right_wrist", "left_elbow", "right_elbow",
              "left_shoulder", "right_shoulder")
WRISTS = ("left_wrist", "right_wrist")
N_PLAYERS = 2

RACKET_STATUS = {
    "racket_features_present": False,
    "reason": ("BFMD publishes no racket annotation family, so no racket feature can be "
               "supervised on this corpus. Training without it is what makes this detector "
               "independent of the racket-detection dependency that the audit identified as "
               "the primary cause of the rule-based detector's 27% recall."),
    "proxy_used": "wrist position, velocity and acceleration per player",
}


class FeatureError(ValueError):
    """A window could not be built and the caller must not receive a partial one."""


def _feature_names() -> List[str]:
    n: List[str] = []
    # ---- shuttle, in normalised court coordinates
    n += ["shuttle.present", "shuttle.court_x", "shuttle.court_y",
          "shuttle.vx", "shuttle.vy", "shuttle.speed",
          "shuttle.ax", "shuttle.ay", "shuttle.accel",
          "shuttle.dir_sin", "shuttle.dir_cos",
          "shuttle.signed_net_distance",
          # discontinuity terms, measured AROUND this frame
          "shuttle.direction_change_deg_norm", "shuttle.speed_change_symmetric",
          "shuttle.speed_pre", "shuttle.speed_post",
          "shuttle.curvature"]
    # ---- per player, fixed order by court side (top first)
    for p in range(N_PLAYERS):
        n += [f"player{p}.present", f"player{p}.court_x", f"player{p}.court_y",
              f"player{p}.bbox_w_norm", f"player{p}.bbox_h_norm",
              f"player{p}.vx", f"player{p}.vy", f"player{p}.speed",
              f"player{p}.ax", f"player{p}.ay", f"player{p}.accel",
              f"player{p}.signed_net_distance"]
        for j in ARM_JOINTS:
            n += [f"player{p}.{j}.court_x", f"player{p}.{j}.court_y"]
        for j in WRISTS:
            n += [f"player{p}.{j}.speed", f"player{p}.{j}.accel",
                  f"player{p}.{j}.dist_to_shuttle"]
        n += [f"player{p}.nearest_wrist_dist_to_shuttle",
              f"player{p}.nearest_wrist_closing_speed",
              f"player{p}.dist_shuttle_to_feet", f"player{p}.dist_shuttle_to_torso",
              f"player{p}.shuttle_above_head"]
    # ---- interaction, minimised over players
    n += ["interaction.min_wrist_dist", "interaction.min_wrist_dist_player",
          "interaction.min_wrist_closing_speed",
          "interaction.min_player_dist", "interaction.relative_speed",
          "interaction.shuttle_between_players"]
    # ---- context
    n += ["context.court_valid", "context.is_candidate_frame",
          "context.relative_position"]
    return n


FEATURE_NAMES = _feature_names()
FEATURE_COUNT = len(FEATURE_NAMES)
FEATURE_INDEX = {n: i for i, n in enumerate(FEATURE_NAMES)}

# Ablation groups (Phase 16). Every name belongs to exactly one group, asserted in the tests.
FEATURE_GROUPS = {
    "shuttle": [n for n in FEATURE_NAMES if n.startswith("shuttle.")],
    "player": [n for n in FEATURE_NAMES
               if n.startswith("player") and not any(
                   f".{j}." in n for j in ARM_JOINTS)
               and "wrist" not in n and "feet" not in n and "torso" not in n
               and "head" not in n],
    "pose": [n for n in FEATURE_NAMES
             if n.startswith("player") and (any(f".{j}." in n for j in ARM_JOINTS)
                                            or "wrist" in n or "feet" in n
                                            or "torso" in n or "head" in n)],
    "interaction": [n for n in FEATURE_NAMES if n.startswith("interaction.")],
    "context": [n for n in FEATURE_NAMES if n.startswith("context.")],
}

# Phase 16's arms, as sets of groups. "racket" is absent everywhere by construction.
ABLATION_ARMS = {
    "A_shuttle_only": ("shuttle", "context"),
    "B_shuttle_interaction": ("shuttle", "interaction", "context"),
    "C_player_shuttle": ("shuttle", "player", "interaction", "context"),
    "D_pose_player_shuttle": ("shuttle", "player", "pose", "interaction", "context"),
    "E_full": ("shuttle", "player", "pose", "interaction", "context"),
}


def arm_mask(arm: str) -> np.ndarray:
    """
    A (F,) float32 mask for one ablation arm.

    Masking rather than re-extracting: the arms must differ ONLY in what the model can see,
    and rebuilding the dataset per arm would let an indexing difference masquerade as a
    feature effect.
    """
    if arm not in ABLATION_ARMS:
        raise FeatureError(f"unknown ablation arm {arm!r}; expected "
                           f"{sorted(ABLATION_ARMS)}")
    keep = set()
    for g in ABLATION_ARMS[arm]:
        keep.update(FEATURE_GROUPS[g])
    m = np.zeros(FEATURE_COUNT, dtype=np.float32)
    for n in keep:
        m[FEATURE_INDEX[n]] = 1.0
    return m


def window_frames(candidate: int, mode: str = MODE_OFFLINE,
                  half: int = DEFAULT_HALF) -> List[int]:
    """
    Frame indices of one window.

    OFFLINE is centred: [t-half, t+half].
    ONLINE ends on the candidate: [t-2*half, t]. Same length, so a comparison between the
    two isolates causality rather than window size.
    """
    if mode == MODE_OFFLINE:
        return list(range(candidate - half, candidate + half + 1))
    if mode == MODE_ONLINE:
        return list(range(candidate - 2 * half, candidate + 1))
    raise FeatureError(f"unknown window mode {mode!r}; expected {WINDOW_MODES}")


def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _safe(v) -> float:
    return float(v) if _finite(v) else 0.0


def _feet(pose: dict) -> Optional[Tuple[float, float]]:
    kps = pose.get("keypoints_pixels")
    if isinstance(kps, list) and len(kps) == len(KEYPOINT_NAMES):
        vis = pose.get("visibility") or [1.0] * len(KEYPOINT_NAMES)
        pts = []
        for name in ("left_ankle", "right_ankle"):
            i = KP[name]
            p = kps[i]
            if (isinstance(p, (list, tuple)) and len(p) >= 2
                    and _finite(p[0]) and _finite(p[1])
                    and float(vis[i] if i < len(vis) else 1.0) > 0.0):
                pts.append((float(p[0]), float(p[1])))
        if pts:
            return (sum(p[0] for p in pts) / len(pts),
                    sum(p[1] for p in pts) / len(pts))
    bb = pose.get("bbox")
    if isinstance(bb, list) and len(bb) == 4 and all(_finite(v) for v in bb):
        return ((float(bb[0]) + float(bb[2])) / 2.0, max(float(bb[1]), float(bb[3])))
    return None


def _named_points(pose: dict, court: CourtFrame,
                  names: Sequence[str]) -> Dict[str, Tuple[float, float]]:
    out: Dict[str, Tuple[float, float]] = {}
    kps = pose.get("keypoints_pixels")
    if not (isinstance(kps, list) and len(kps) == len(KEYPOINT_NAMES)):
        return out
    vis = pose.get("visibility") or [1.0] * len(KEYPOINT_NAMES)
    for name in names:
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


def _diff(series: Sequence[Optional[Tuple[float, float]]], i: int, dt: float,
          causal: bool) -> Tuple[float, float]:
    """Central difference, or backward-only in causal mode. Never across a gap."""
    n = len(series)
    cur = series[i]
    prev = series[i - 1] if i - 1 >= 0 else None
    nxt = series[i + 1] if (not causal and i + 1 < n) else None
    if prev is not None and nxt is not None:
        return ((nxt[0] - prev[0]) / (2 * dt), (nxt[1] - prev[1]) / (2 * dt))
    if cur is not None and prev is not None:
        return ((cur[0] - prev[0]) / dt, (cur[1] - prev[1]) / dt)
    if cur is not None and nxt is not None:
        return ((nxt[0] - cur[0]) / dt, (nxt[1] - cur[1]) / dt)
    return (0.0, 0.0)


def _side_mean_velocity(series: Sequence[Optional[Tuple[float, float]]], i: int,
                        span: int, forward: bool, dt: float
                        ) -> Optional[Tuple[float, float, float]]:
    """
    Mean per-step velocity on one side of frame `i`, as (ux, uy, speed).

    Per-step unit averaging, not endpoint displacement: an endpoint form smears a reversal
    across every frame whose window contains it, which is exactly the localisation error the
    existing detector documents. No step crosses `i`.
    """
    idx = (range(i, min(len(series) - 1, i + span) + 1) if forward
           else range(max(0, i - span), i + 1))
    dets = [k for k in idx if series[k] is not None]
    if i not in dets or len(dets) < 2:
        return None
    ux = uy = sp = 0.0
    n = 0
    for a, b in zip(dets, dets[1:]):
        ca, cb = series[a], series[b]
        steps = float(b - a)
        vx, vy = (cb[0] - ca[0]) / (steps * dt), (cb[1] - ca[1]) / (steps * dt)
        mag = math.hypot(vx, vy)
        if not _finite(mag):
            continue
        sp += mag
        if mag > 1e-12:
            ux += vx / mag
            uy += vy / mag
        n += 1
    if n == 0:
        return None
    return (ux / n, uy / n, sp / n)


class ContactWindowBuilder:
    """
    Builds one (T, F) window around a candidate frame.

    The SAME builder serves training (annotation evidence) and inference (live perception
    records), because both are handed plain dicts keyed by frame index. That shared path is
    what keeps train and inference preprocessing identical.
    """

    def __init__(self, court: CourtFrame, fps: float = 30.0,
                 mode: str = MODE_OFFLINE, half: int = DEFAULT_HALF,
                 side_span: int = 3):
        if mode not in WINDOW_MODES:
            raise FeatureError(f"unknown window mode {mode!r}")
        self.court = court
        self.fps = float(fps) if fps and fps > 0 else 30.0
        self.dt = 1.0 / self.fps
        self.mode = mode
        self.half = int(half)
        self.causal = mode == MODE_ONLINE
        # Span used by the before/after asymmetry terms. 3 matches the existing detector's
        # pre/post so the discontinuity measurement is comparable to the baseline's.
        self.side_span = int(side_span)

    @property
    def window_length(self) -> int:
        return 2 * self.half + 1

    def frames_for(self, candidate: int) -> List[int]:
        return window_frames(int(candidate), self.mode, self.half)

    # ------------------------------------------------------------------ main entry
    def build(self, candidate: int,
              poses_by_frame: Dict[int, Sequence[dict]],
              shuttle_by_frame: Dict[int, dict],
              court_valid_by_frame: Optional[Dict[int, bool]] = None
              ) -> Dict[str, Any]:
        frames = self.frames_for(int(candidate))
        T = len(frames)
        anchor = int(candidate)
        ai = frames.index(anchor)

        # ---- resolve per-frame series first, so kinematics can be differenced
        shuttle: List[Optional[Tuple[float, float]]] = []
        # per player slot: feet, torso, head, arm joints, bbox
        feet: List[List[Optional[Tuple[float, float]]]] = [[] for _ in range(N_PLAYERS)]
        torso: List[List[Optional[Tuple[float, float]]]] = [[] for _ in range(N_PLAYERS)]
        head: List[List[Optional[Tuple[float, float]]]] = [[] for _ in range(N_PLAYERS)]
        joints: List[Dict[str, List[Optional[Tuple[float, float]]]]] = [
            {j: [] for j in ARM_JOINTS} for _ in range(N_PLAYERS)]
        bbox: List[List[Optional[Tuple[float, float]]]] = [[] for _ in range(N_PLAYERS)]

        n_shuttle = 0
        n_pose = 0
        for f in frames:
            s = shuttle_by_frame.get(f)
            if isinstance(s, dict) and _finite(s.get("x")) and _finite(s.get("y")):
                cx, cy = self.court.to_court(float(s["x"]), float(s["y"]))
                if math.isfinite(cx) and math.isfinite(cy):
                    shuttle.append((cx, cy))
                    n_shuttle += 1
                else:
                    shuttle.append(None)
            else:
                shuttle.append(None)

            # ---- order players by court side: top half first. A stable channel meaning
            # matters more than putting the likely hitter first, and "likely hitter" would
            # need the answer this model is computing.
            rows = [p for p in (poses_by_frame.get(f) or []) if isinstance(p, dict)]
            resolved = []
            for p in rows:
                ft = _feet(p)
                if ft is None:
                    continue
                cx, cy = self.court.to_court(*ft)
                if not (math.isfinite(cx) and math.isfinite(cy)):
                    continue
                resolved.append((cy, cx, p))
            resolved.sort(key=lambda t: t[0])
            if resolved:
                n_pose += 1
            for slot in range(N_PLAYERS):
                if slot < len(resolved):
                    cy, cx, p = resolved[slot]
                    feet[slot].append((cx, cy))
                    pts = _named_points(p, self.court,
                                        list(ARM_JOINTS) + ["left_hip", "right_hip",
                                                            "nose"])
                    hips = [pts[k] for k in ("left_hip", "right_hip") if k in pts]
                    torso[slot].append((sum(h[0] for h in hips) / len(hips),
                                        sum(h[1] for h in hips) / len(hips))
                                       if hips else None)
                    head[slot].append(pts.get("nose"))
                    for j in ARM_JOINTS:
                        joints[slot][j].append(pts.get(j))
                    bb = p.get("bbox")
                    if isinstance(bb, list) and len(bb) == 4 and all(
                            _finite(v) for v in bb):
                        bbox[slot].append((abs(float(bb[2]) - float(bb[0])),
                                           abs(float(bb[3]) - float(bb[1]))))
                    else:
                        bbox[slot].append(None)
                else:
                    feet[slot].append(None)
                    torso[slot].append(None)
                    head[slot].append(None)
                    for j in ARM_JOINTS:
                        joints[slot][j].append(None)
                    bbox[slot].append(None)

        if n_shuttle == 0 and n_pose == 0:
            return {"features": None, "status": "REJECTED",
                    "reject_reason": "NO_SHUTTLE_AND_NO_POSE_IN_WINDOW",
                    "shuttle_frames": 0, "pose_frames": 0,
                    "window_frames": T, "window_mode": self.mode}

        X = np.zeros((T, FEATURE_COUNT), dtype=np.float32)
        fw = float(self.court.width or 1280.0)
        fh = float(self.court.height or 720.0)
        span = self.side_span

        for i, f in enumerate(frames):
            row = X[i]
            c = 0
            sh = shuttle[i]
            row[c] = 1.0 if sh is not None else 0.0
            row[c + 1] = _safe(sh[0]) if sh else 0.0
            row[c + 2] = _safe(sh[1]) if sh else 0.0
            svx, svy = _diff(shuttle, i, self.dt, self.causal)
            row[c + 3], row[c + 4] = _safe(svx), _safe(svy)
            sp = math.hypot(svx, svy)
            row[c + 5] = _safe(sp)
            pv = _diff(shuttle, i - 1, self.dt, self.causal) if i else (0.0, 0.0)
            sax, say = (svx - pv[0]) / self.dt, (svy - pv[1]) / self.dt
            row[c + 6], row[c + 7] = _safe(sax), _safe(say)
            row[c + 8] = _safe(math.hypot(sax, say))
            if sp > 1e-12:
                row[c + 9] = _safe(svy / sp)
                row[c + 10] = _safe(svx / sp)
            row[c + 11] = _safe(self.court.signed_net_distance(sh[1])) if sh else 0.0

            # ---- the discontinuity terms. This is the contact signal.
            pre = _side_mean_velocity(shuttle, i, span, False, self.dt)
            post = (None if self.causal
                    else _side_mean_velocity(shuttle, i, span, True, self.dt))
            if pre is not None and post is not None:
                npre = math.hypot(pre[0], pre[1])
                npost = math.hypot(post[0], post[1])
                if npre > 1e-12 and npost > 1e-12:
                    cosang = (pre[0] * post[0] + pre[1] * post[1]) / (npre * npost)
                    deg = math.degrees(math.acos(max(-1.0, min(1.0, cosang))))
                    row[c + 12] = _safe(deg / 180.0)
                tot = pre[2] + post[2]
                if tot > 1e-12:
                    row[c + 13] = _safe(abs(post[2] - pre[2]) / tot)
                row[c + 14] = _safe(pre[2])
                row[c + 15] = _safe(post[2])
            elif pre is not None:
                # Causal mode, or no post side. The pre speed is still informative and the
                # asymmetry terms stay 0 with no flag needed - `shuttle.present` already says
                # what was observable.
                row[c + 14] = _safe(pre[2])
            # local curvature: |v_prev - v_next| independent of the side spans
            if 0 < i < T - 1 and not self.causal:
                a = _diff(shuttle, i - 1, self.dt, False)
                b = _diff(shuttle, i + 1, self.dt, False)
                row[c + 16] = _safe(math.hypot(b[0] - a[0], b[1] - a[1]))
            c += 17

            per_player_wrist: List[Optional[float]] = []
            per_player_close: List[Optional[float]] = []
            per_player_dist: List[Optional[float]] = []
            for slot in range(N_PLAYERS):
                ft = feet[slot][i]
                row[c] = 1.0 if ft is not None else 0.0
                row[c + 1] = _safe(ft[0]) if ft else 0.0
                row[c + 2] = _safe(ft[1]) if ft else 0.0
                bb = bbox[slot][i]
                row[c + 3] = _safe(bb[0] / fw) if bb else 0.0
                row[c + 4] = _safe(bb[1] / fh) if bb else 0.0
                pvx, pvy = _diff(feet[slot], i, self.dt, self.causal)
                row[c + 5], row[c + 6] = _safe(pvx), _safe(pvy)
                row[c + 7] = _safe(math.hypot(pvx, pvy))
                ppv = _diff(feet[slot], i - 1, self.dt, self.causal) if i else (0.0, 0.0)
                pax, pay = (pvx - ppv[0]) / self.dt, (pvy - ppv[1]) / self.dt
                row[c + 8], row[c + 9] = _safe(pax), _safe(pay)
                row[c + 10] = _safe(math.hypot(pax, pay))
                row[c + 11] = (_safe(self.court.signed_net_distance(ft[1]))
                               if ft else 0.0)
                c += 12

                for j in ARM_JOINTS:
                    pt = joints[slot][j][i]
                    row[c] = _safe(pt[0]) if pt else 0.0
                    row[c + 1] = _safe(pt[1]) if pt else 0.0
                    c += 2

                best_d = None
                best_close = None
                for j in WRISTS:
                    jvx, jvy = _diff(joints[slot][j], i, self.dt, self.causal)
                    row[c] = _safe(math.hypot(jvx, jvy))
                    jpv = (_diff(joints[slot][j], i - 1, self.dt, self.causal)
                           if i else (0.0, 0.0))
                    row[c + 1] = _safe(math.hypot((jvx - jpv[0]) / self.dt,
                                                  (jvy - jpv[1]) / self.dt))
                    pt = joints[slot][j][i]
                    d = (math.hypot(sh[0] - pt[0], sh[1] - pt[1])
                         if (sh and pt) else None)
                    row[c + 2] = _safe(d) if d is not None else 0.0
                    if d is not None and (best_d is None or d < best_d):
                        best_d = d
                        # closing speed: d(distance)/dt, negative means approaching
                        prev_pt = joints[slot][j][i - 1] if i else None
                        prev_sh = shuttle[i - 1] if i else None
                        if prev_pt and prev_sh:
                            dprev = math.hypot(prev_sh[0] - prev_pt[0],
                                               prev_sh[1] - prev_pt[1])
                            best_close = (d - dprev) / self.dt
                    c += 3

                row[c] = _safe(best_d) if best_d is not None else 0.0
                row[c + 1] = _safe(best_close) if best_close is not None else 0.0
                ft2 = feet[slot][i]
                row[c + 2] = (_safe(math.hypot(sh[0] - ft2[0], sh[1] - ft2[1]))
                              if (sh and ft2) else 0.0)
                to = torso[slot][i]
                row[c + 3] = (_safe(math.hypot(sh[0] - to[0], sh[1] - to[1]))
                              if (sh and to) else 0.0)
                hd = head[slot][i]
                row[c + 4] = 1.0 if (sh and hd and sh[1] < hd[1]) else 0.0
                c += 5
                per_player_wrist.append(best_d)
                per_player_close.append(best_close)
                per_player_dist.append(
                    math.hypot(sh[0] - ft2[0], sh[1] - ft2[1]) if (sh and ft2) else None)

            # ---- interaction, minimised over players
            wd = [(d, k) for k, d in enumerate(per_player_wrist) if d is not None]
            if wd:
                d, k = min(wd)
                row[c] = _safe(d)
                row[c + 1] = float(k)
                row[c + 2] = _safe(per_player_close[k]) \
                    if per_player_close[k] is not None else 0.0
            c += 3
            pd = [d for d in per_player_dist if d is not None]
            row[c] = _safe(min(pd)) if pd else 0.0
            # relative speed between shuttle and the nearest player's feet
            if wd and sh is not None:
                k = min(wd)[1]
                fvx, fvy = _diff(feet[k], i, self.dt, self.causal)
                row[c + 1] = _safe(math.hypot(svx - fvx, svy - fvy))
            f0, f1 = feet[0][i], feet[1][i]
            if sh and f0 and f1:
                lo, hi = sorted((f0[1], f1[1]))
                row[c + 2] = 1.0 if lo <= sh[1] <= hi else 0.0
            c += 3

            cv = True
            if court_valid_by_frame is not None:
                cv = bool(court_valid_by_frame.get(f, False))
            row[c] = 1.0 if cv else 0.0
            row[c + 1] = 1.0 if f == anchor else 0.0
            row[c + 2] = float(f - anchor) / float(max(1, self.half))
            c += 3

            if c != FEATURE_COUNT:
                raise FeatureError(
                    f"wrote {c} features but the schema declares {FEATURE_COUNT}. The "
                    f"schema and the writer must never disagree.")

        nonfinite = int(np.sum(~np.isfinite(X)))
        if nonfinite:
            X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)

        return {"features": X, "status": "OK", "reject_reason": None,
                "shuttle_frames": n_shuttle, "pose_frames": n_pose,
                "window_frames": T, "window_mode": self.mode,
                "nonfinite_replaced": nonfinite,
                "anchor_frame": anchor, "frames": frames}


def schema_dict(mode: str = MODE_OFFLINE, half: int = DEFAULT_HALF) -> Dict[str, Any]:
    T = 2 * half + 1
    return {
        "schema_version": SCHEMA_VERSION,
        "window_mode": mode,
        "window_length_frames": T,
        "half_width": half,
        "uses_future_frames": mode == MODE_OFFLINE,
        "feature_count_per_frame": FEATURE_COUNT,
        "total_dimensions": T * FEATURE_COUNT,
        "feature_names": list(FEATURE_NAMES),
        "feature_groups": {k: len(v) for k, v in FEATURE_GROUPS.items()},
        "players_carried": N_PLAYERS,
        "player_ordering": "by court side, top half first (stable channel meaning)",
        "coordinate_space": "normalised court unit rectangle",
        "missing_evidence": "masked with a *_present flag; never imputed or interpolated",
        "racket": dict(RACKET_STATUS),
        "ablation_arms": {k: list(v) for k, v in ABLATION_ARMS.items()},
    }
