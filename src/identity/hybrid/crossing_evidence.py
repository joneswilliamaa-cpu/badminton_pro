"""
Two-sided evidence at a crossing, and its label-free calibration (policy v4).

A crossing of two tracks A and B (both continuing) has two hypotheses:
    CONTINUE  A-before -> A-after, B-before -> B-after   (what the tracker says)
    SWAP      A-before -> B-after, B-before -> A-after
For every evidence channel c with a pair similarity s_c (higher = more alike) the crossing
statistic is

    S_c = s_c(A_b, A_a) + s_c(B_b, B_a) - s_c(A_b, B_a) - s_c(B_b, A_a)

S_c > 0 favours CONTINUE, S_c < 0 favours SWAP, and the statistic is antisymmetric: exchanging
the after-windows (the other hypothesis) negates it exactly. So the distribution of S under a
real SWAP is the mirror image of its distribution under a real CONTINUE, and ONE label-free
sample is enough to calibrate both error rates:

    P(decide SAME | real swap) = P(z >= t | swap) = P(z <= -t | continue)

LABEL-FREE CONTINUE SAMPLES ("anchors"). Two tracks visible at the same time are two different
people (occupancy). At a time t when teammates A and B are both visible on the same half of the
court, inside one tracker segment each, with no recorded encounter, jump, cut or segment
boundary anywhere near the windows, the tracker's own continuity is the truth: A_b -> A_a and
B_b -> B_a are the same people. Their mirror is a guaranteed swap pair. No label is read.

The decision value combines channels with weights fitted on anchors (a logistic model with no
intercept on the mirrored data, so it stays antisymmetric); a crossing is
    SAME_IDENTITY        z >= t*
    DIFFERENT_IDENTITIES z <= -t*
    UNRESOLVED           otherwise (or not evaluable)
with t* chosen on calibration footage so the estimated false-SAME rate meets a pre-registered
limit, and validated on footage from OTHER source videos (scripts/hybrid_crossing_calibration.py).

Channels (all measured, never invented; a channel without enough samples is MISSING and
contributes nothing - missing evidence is not negative evidence):
    appearance        shirt embedding (o.app), cosine
    shorts/shins/shoes lower-body crop embeddings (o.low), cosine
    pose              scale-free body proportions (o.pose_vec), -mean |difference|
    size              box height / the shot's perspective-expected height at that foot row,
                      -|log ratio|  (fitted per shot from every player box: label-free)
    torso             torso length / expected height, -|log ratio|
    motion            constant-velocity extrapolation across the crossing, -distance error
    reid_benchmark    the benchmark-only identity embedding (o.v6_reid); NEVER used outside a
                      benchmark run (config/player_identity_reid.yaml: not approved)
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

EVIDENCE_VERSION = "crossing_evidence/1"
EMBED_CHANNELS = ("appearance", "shorts", "shins", "shoes")
CHANNELS = EMBED_CHANNELS + ("pose", "size", "torso", "motion", "reid_benchmark")
PRODUCTION_CHANNELS = tuple(c for c in CHANNELS if c != "reid_benchmark")

# Fixed before any measurement (outputs/hybrid_identity/resolution/PREREGISTRATION.json)
PARAMS: Dict[str, Any] = {
    "window_frames": 45,          # evidence window on each side (V4's own context window)
    "gap_frames": 6,              # frames skipped next to the crossing (overlapping boxes)
    "min_samples": {"appearance": 2, "shorts": 2, "shins": 2, "shoes": 2, "pose": 3,
                    "size": 5, "torso": 5, "motion": 3, "reid_benchmark": 2},
    "motion_fit_obs": 8,          # last / first observations used for the velocity fit
    "motion_max_dt_seconds": 1.5,  # no extrapolation across longer gaps
    "anchor_clearance_frames": 45,  # anchors keep this far from any encounter / boundary
    "anchor_spacing_frames": 132,  # 2 * (window + gap) + 30: anchor windows never overlap
    "size_fit_min_obs": 40,       # boxes needed to fit a shot's perspective model
}


# ----------------------------------------------------------------------------- size model
class SizeModel:
    """Expected box height at a foot row, per shot: h ~ a + b * foot_y, least squares on every
    real box of the shot, refitted once without the worst 10 % residuals. Label-free; a
    player's own size is then h / expected (taller and nearer-the-camera cancel out)."""

    def __init__(self, tracks: Dict[int, Sequence[Any]], min_obs: int = PARAMS["size_fit_min_obs"]):
        by_shot: Dict[Any, List[Tuple[float, float]]] = {}
        for obs in tracks.values():
            for o in obs:
                if o.real and o.foot_img is not None and o.h > 1.0 and o.is_player is not False:
                    by_shot.setdefault(o.shot, []).append((float(o.foot_img[1]), float(o.h)))
        self.fit: Dict[Any, Tuple[float, float]] = {}
        for shot, pts in by_shot.items():
            if len(pts) < min_obs:
                continue
            a = np.array(pts)
            coef = self._lsq(a)
            if coef is None:
                continue
            res = np.abs(a[:, 1] - (coef[0] + coef[1] * a[:, 0]))
            keep = a[res <= np.quantile(res, 0.9)]
            coef2 = self._lsq(keep) if len(keep) >= min_obs // 2 else coef
            if coef2 is not None:
                self.fit[shot] = coef2

    @staticmethod
    def _lsq(a: np.ndarray) -> Optional[Tuple[float, float]]:
        if len(a) < 3 or float(np.ptp(a[:, 0])) < 1e-6:
            return None
        X = np.stack([np.ones(len(a)), a[:, 0]], axis=1)
        coef, *_ = np.linalg.lstsq(X, a[:, 1], rcond=None)
        return float(coef[0]), float(coef[1])

    def expected(self, o) -> Optional[float]:
        c = self.fit.get(o.shot)
        if c is None or o.foot_img is None:
            return None
        e = c[0] + c[1] * float(o.foot_img[1])
        return e if e > 5.0 else None


# ----------------------------------------------------------------------------- windows
def _unit_mean(vs: List[np.ndarray]) -> Optional[np.ndarray]:
    if not vs:
        return None
    m = np.mean(np.stack([np.asarray(v, dtype=np.float64) for v in vs]), axis=0)
    n = float(np.linalg.norm(m))
    return m / n if n > 1e-9 else None


def _pos(o, size: SizeModel) -> Optional[Tuple[float, float]]:
    """A position in metres: the court position where the court validated, else the image
    foot point scaled by the expected body height there (about 1.75 m)."""
    if o.court is not None:
        return float(o.court[0]), float(o.court[1])
    e = size.expected(o)
    if e is None or o.foot_img is None:
        return None
    k = 1.75 / e
    return float(o.foot_img[0]) * k, float(o.foot_img[1]) * k


def window_features(obs: Sequence[Any], size: SizeModel, side: str,
                    params: Dict[str, Any] = PARAMS) -> Dict[str, Any]:
    """Channel summaries of one evidence window. `side` is "before" (motion: the last
    positions and velocity) or "after" (motion: the first positions)."""
    ms = params["min_samples"]
    real = [o for o in obs if o.real]
    f: Dict[str, Any] = {"n": len(real)}
    apps = [o.app for o in real if o.app is not None]
    f["appearance"] = _unit_mean(apps) if len(apps) >= ms["appearance"] else None
    f["appearance_n"] = len(apps)
    for ch in ("shorts", "shins", "shoes"):
        vs = [o.low[ch] for o in real if o.low and o.low.get(ch) is not None]
        f[ch] = _unit_mean(vs) if len(vs) >= ms[ch] else None
        f[ch + "_n"] = len(vs)
    vs = [o.v6_reid for o in real if getattr(o, "v6_reid", None) is not None]
    f["reid_benchmark"] = _unit_mean(vs) if len(vs) >= ms["reid_benchmark"] else None
    f["reid_benchmark_n"] = len(vs)
    pv = [o.pose_vec for o in real if o.pose_vec is not None]
    f["pose"] = np.median(np.stack(pv), axis=0) if len(pv) >= ms["pose"] else None
    f["pose_n"] = len(pv)
    rs, ts = [], []
    for o in real:
        e = size.expected(o)
        if e is None:
            continue
        rs.append(o.h / e)
        if o.torso is not None and len(o.torso) == 4:
            th = abs(float(o.torso[3]) - float(o.torso[1]))
            if th > 2.0:
                ts.append(th / e)
    f["size"] = float(np.median(rs)) if len(rs) >= ms["size"] else None
    f["size_n"] = len(rs)
    f["torso"] = float(np.median(ts)) if len(ts) >= ms["torso"] else None
    f["torso_n"] = len(ts)
    pts = [(o.t, _pos(o, size)) for o in real]
    pts = [(t, p) for t, p in pts if p is not None]
    k = int(params["motion_fit_obs"])
    f["motion"] = None
    if len(pts) >= ms["motion"]:
        use = pts[-k:] if side == "before" else pts[:k]
        t = np.array([u[0] for u in use])
        p = np.array([u[1] for u in use])
        if side == "before":
            if float(np.ptp(t)) > 1e-6:
                v = np.polyfit(t - t[-1], p, 1)[0]          # slope per axis
            else:
                v = np.zeros(2)
            f["motion"] = {"t": float(t[-1]), "p": p[-1].tolist(), "v": np.asarray(v).tolist()}
        else:
            f["motion"] = {"t": float(t[0]), "p": np.median(p[: min(3, len(p))], axis=0).tolist()}
    return f


def pair_similarity(before: Dict[str, Any], after: Dict[str, Any],
                    params: Dict[str, Any] = PARAMS) -> Dict[str, Optional[float]]:
    """s_c(X_before, Y_after) per channel (higher = more alike), None where unmeasured."""
    out: Dict[str, Optional[float]] = {}
    for ch in EMBED_CHANNELS + ("reid_benchmark",):
        a, b = before.get(ch), after.get(ch)
        out[ch] = float(np.dot(a, b)) if a is not None and b is not None else None
    a, b = before.get("pose"), after.get("pose")
    out["pose"] = -float(np.mean(np.abs(a - b))) if a is not None and b is not None else None
    for ch in ("size", "torso"):
        a, b = before.get(ch), after.get(ch)
        out[ch] = (-abs(math.log(a / b)) if a and b and a > 0 and b > 0 else None)
    mb, ma = before.get("motion"), after.get("motion")
    out["motion"] = None
    if mb and ma and "v" in mb:
        dt = ma["t"] - mb["t"]
        if 0 < dt <= float(params["motion_max_dt_seconds"]):
            pred = np.array(mb["p"]) + np.array(mb["v"]) * dt
            out["motion"] = -float(np.linalg.norm(pred - np.array(ma["p"])))
    return out


def crossing_statistic(Ab, Aa, Bb, Ba, params: Dict[str, Any] = PARAMS
                       ) -> Dict[str, Optional[float]]:
    """S_c for every channel: > 0 favours CONTINUE, < 0 SWAP; None unless all four pair
    similarities are measured."""
    sAA, sBB = pair_similarity(Ab, Aa, params), pair_similarity(Bb, Ba, params)
    sAB, sBA = pair_similarity(Ab, Ba, params), pair_similarity(Bb, Aa, params)
    out: Dict[str, Optional[float]] = {}
    for ch in CHANNELS:
        v = (sAA[ch], sBB[ch], sAB[ch], sBA[ch])
        out[ch] = None if any(x is None for x in v) else float(v[0] + v[1] - v[2] - v[3])
    return out


# ----------------------------------------------------------------------------- the model
class CrossingModel:
    """z = sum_c w_c * S_c / scale_c over measured channels; antisymmetric by construction."""

    def __init__(self, weights: Dict[str, float], scales: Dict[str, float], threshold: float,
                 meta: Optional[Dict[str, Any]] = None):
        self.weights = {k: float(v) for k, v in weights.items()}
        self.scales = {k: float(v) for k, v in scales.items()}
        self.threshold = float(threshold)
        self.meta = meta or {}

    def channels(self) -> Tuple[str, ...]:
        return tuple(c for c, w in self.weights.items() if w != 0.0)

    def z(self, S: Dict[str, Optional[float]]) -> Tuple[float, Dict[str, float]]:
        parts = {}
        for c, w in self.weights.items():
            v = S.get(c)
            if v is None or w == 0.0 or not self.scales.get(c):
                continue
            parts[c] = w * v / self.scales[c]
        return float(sum(parts.values())), parts

    def decide(self, S: Dict[str, Optional[float]]) -> Dict[str, Any]:
        z, parts = self.z(S)
        if not parts:
            outcome = "UNRESOLVED"
        elif z >= self.threshold:
            outcome = "SAME_IDENTITY"
        elif z <= -self.threshold:
            outcome = "DIFFERENT_IDENTITIES"
        else:
            outcome = "UNRESOLVED"
        return {"z": round(z, 4), "threshold": self.threshold, "contributions":
                {k: round(v, 4) for k, v in parts.items()}, "outcome": outcome}

    def to_dict(self) -> Dict[str, Any]:
        return {"weights": self.weights, "scales": self.scales, "threshold": self.threshold,
                "meta": self.meta}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CrossingModel":
        return cls(d["weights"], d["scales"], d["threshold"], d.get("meta"))


def fit_weights(S_rows: Sequence[Dict[str, Optional[float]]], channels: Iterable[str],
                l2: float = 1.0, iters: int = 50) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Antisymmetric logistic fit on CONTINUE anchors and their mirrors: features S/scale
    (missing -> 0), labels 1 for the anchor and 0 for its mirror, no intercept, L2 penalty.
    Newton iterations (numpy only)."""
    chans = list(channels)
    scales = {}
    for c in chans:
        v = np.array([r[c] for r in S_rows if r.get(c) is not None], dtype=np.float64)
        scales[c] = float(np.std(np.concatenate([v, -v]))) if len(v) >= 10 else 0.0
    chans = [c for c in chans if scales[c] > 1e-9]
    if not chans:
        return {}, scales
    X = np.array([[(r[c] / scales[c]) if r.get(c) is not None else 0.0 for c in chans]
                  for r in S_rows], dtype=np.float64)
    X = np.concatenate([X, -X])
    y = np.concatenate([np.ones(len(S_rows)), np.zeros(len(S_rows))])
    w = np.zeros(len(chans))
    for _ in range(iters):
        p = 1.0 / (1.0 + np.exp(-np.clip(X @ w, -30, 30)))
        g = X.T @ (p - y) + l2 * w
        H = (X * (p * (1 - p))[:, None]).T @ X + l2 * np.eye(len(chans))
        step = np.linalg.solve(H, g)
        w -= step
        if float(np.max(np.abs(step))) < 1e-8:
            break
    return {c: float(v) for c, v in zip(chans, w)}, scales


def clopper_pearson_upper(k: int, n: int, conf: float = 0.95) -> float:
    """One-sided upper confidence bound of a binomial proportion (exact, by bisection)."""
    if n <= 0:
        return 1.0
    if k >= n:
        return 1.0
    alpha = 1.0 - conf

    def cdf(p):          # P(X <= k | n, p)
        s, term = 0.0, (1 - p) ** n
        for i in range(k + 1):
            if i > 0:
                term *= (n - i + 1) / i * p / (1 - p)
            s += term
        return s
    lo, hi = k / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if cdf(mid) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def choose_threshold(z_continue: Sequence[float], alpha: float, alpha_upper: float
                     ) -> Dict[str, Any]:
    """The smallest t with estimated false-SAME rate k/n <= alpha and its one-sided 95 %
    Clopper-Pearson bound <= alpha_upper, where k = #(z_continue <= -t) (the mirror)."""
    z = [float(v) for v in z_continue]
    n = len(z)
    if n == 0:
        return {"threshold": None, "n": 0, "why": "no anchors"}
    # a threshold just above |z| of each anchor that leans SWAP (and just above 0): the count
    # of mirrored anchors decided SAME drops by one at each candidate
    cands = sorted({0.0} | {-v for v in z if v < 0})
    for c in cands:
        t = c + 1e-6
        k = sum(1 for v in z if v <= -t)
        ub = clopper_pearson_upper(k, n)
        if k / n <= alpha and ub <= alpha_upper:
            return {"threshold": round(t, 6), "n": n, "false_same": k, "rate": round(k / n, 6),
                    "upper_95": round(ub, 6)}
    return {"threshold": None, "n": n, "why": f"no threshold meets alpha {alpha} / upper "
                                              f"{alpha_upper} with {n} anchors "
                                              f"(upper bound with 0 errors: "
                                              f"{clopper_pearson_upper(0, n):.4f})"}


# ----------------------------------------------------------------------------- anchors
def label_free_anchors(f, doc: Dict[str, Any], size: SizeModel, net_y: float,
                       side_min: float, params: Dict[str, Any] = PARAMS,
                       ) -> List[Dict[str, Any]]:
    """CONTINUE samples with no label: teammates (same half) both visible, each inside ONE base
    tracker segment, far from every encounter, jump, cut and segment boundary."""
    W, g = int(params["window_frames"]), int(params["gap_frames"])
    clear, spacing = int(params["anchor_clearance_frames"]), int(params["anchor_spacing_frames"])
    span = W + g
    seg_of: Dict[int, List[Tuple[int, int]]] = {}
    for e in doc["track_map"]:
        if e.get("canonical_state") in ("OFF_COURT_PERSON",):
            continue
        seg_of.setdefault(e["track_id"], []).append((int(e["start_frame"]), int(e["end_frame"])))
    busy: Dict[int, List[Tuple[int, int]]] = {}
    for grp in list(doc.get("v4_crossings") or []) + list(doc.get("encounters") or []):
        for tid in grp.get("tracks") or []:
            busy.setdefault(tid, []).append((int(grp["f0"]) - clear, int(grp["f1"]) + clear))
    for j in doc.get("kinematic_jumps") or []:
        busy.setdefault(j["track_id"], []).append((j["frame"] - clear, j["frame"] + clear))
    tracks = {tid: [o for o in obs if o.real] for tid, obs in f.tracks.items()}
    by_frame = {tid: {o.frame: o for o in obs} for tid, obs in tracks.items()}

    def seg_at(tid, fr):
        return next(((a, b) for a, b in seg_of.get(tid, ()) if a <= fr <= b), None)

    def side(tid, lo, hi):
        ys = [o.court[1] for o in tracks[tid] if lo <= o.frame <= hi and o.court is not None]
        if len(ys) < 3:
            return None
        y = float(np.median(ys))
        return None if abs(y - net_y) < side_min else ("near" if y >= net_y else "far")

    out: List[Dict[str, Any]] = []
    tids = sorted(tracks)
    for i, A in enumerate(tids):
        for B in tids[i + 1:]:
            common = sorted(set(by_frame[A]) & set(by_frame[B]))
            if len(common) < 2 * span:
                continue
            last = -10 ** 9
            for t in common:
                if t - last < spacing:
                    continue
                lo, hi = t - span, t + span
                ok = True
                for X in (A, B):
                    s = seg_at(X, t)
                    if s is None or s[0] > lo - clear or s[1] < hi + clear:
                        ok = False
                        break
                    if any(a <= hi and lo <= b for a, b in busy.get(X, ())):
                        ok = False
                        break
                if not ok:
                    continue
                if f._shot_of(lo) != f._shot_of(hi):
                    continue
                sa, sb = side(A, lo, hi), side(B, lo, hi)
                if sa is None or sb is None or sa != sb:
                    continue                         # teammates only (same half, measured)
                win = {}
                for X in (A, B):
                    obs = tracks[X]
                    win[(X, "b")] = window_features([o for o in obs if t - g - W <= o.frame < t - g],
                                                    size, "before", params)
                    win[(X, "a")] = window_features([o for o in obs if t + g < o.frame <= t + g + W],
                                                    size, "after", params)
                S = crossing_statistic(win[(A, "b")], win[(A, "a")], win[(B, "b")],
                                       win[(B, "a")], params)
                out.append({"t": int(t), "tracks": [A, B], "half": sa, "S": S,
                            "samples": {c: min(win[(X, s)].get(c + "_n", 0) for X in (A, B)
                                               for s in ("b", "a"))
                                        for c in ("appearance", "shorts", "shins", "shoes",
                                                  "pose", "size", "torso",
                                                  "reid_benchmark")}})
                last = t
    return out
