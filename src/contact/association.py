"""
Bind a detected contact to a court SIDE, and through the side to a player.

    Phase 11 — player association and its validation

WHY THIS IS A SEPARATE LAYER FROM DETECTION
    Detecting *that* a contact happened and deciding *who* made it are different problems with
    different evidence. Detection reads a 31-frame window of both players plus the shuttle and
    is trained; association reads one instant and is decided by geometry plus a sequence
    constraint. Keeping them apart means a regression in one is visible on its own, and the
    reports can state two honest numbers instead of one blended one.

THE MEASUREMENTS THAT PRODUCED THIS DESIGN, IN THE ORDER THEY RULED THINGS OUT
    Every number below is on TRAIN videos, at annotated contact frames, against the annotated
    side. Nothing here was selected on val, test or the unseen video.

      nearest player box centre                     forbidden by Phase 11, and 0.60 anyway
      nearest FEET                                  0.51-0.60, i.e. chance
      shuttle court side                            0.51   airborne shuttle, see below
      shuttle image y vs the feet midpoint          0.51   confounded by shot height
      shuttle departure direction alone             0.63
      shuttle approach direction alone              0.56
      nearest WRIST, court coordinates              0.6297
      nearest WRIST, image pixels, contact frame    0.7450
      nearest WRIST, image pixels, +-2 frames       0.7490
      + wrist and elbow                             0.7474  (no gain, dropped)
      + normalised by player box height             0.7825
      calibrated logistic over all of the above     0.8305  leave-one-video-out
      the same, decoded with ALTERNATION            0.8939  leave-one-video-out

    COURT COORDINATES ARE WRONG FOR THE SHUTTLE AND THAT IS NOT A BUG TO FIX BACK
        The homography maps the GROUND PLANE. A player's feet are on the ground so their court
        coordinates mean something. The shuttle at the instant of contact is in the AIR, and
        projecting an airborne point through a ground-plane homography throws it far outside
        the court: measured over 1,255 annotated contacts on the unseen video, shuttle court_y
        has median -0.201, p10 -1.284, minimum -7.591, and 98.88% of contacts project into the
        `top` half no matter who actually hit. The first implementation scored 0.6297 for
        exactly this reason. Shuttle-to-wrist distance is therefore measured in IMAGE PIXELS.

    ALTERNATION IS THE STRONGEST EVIDENCE AVAILABLE, AND IT IS MEASURED
        Consecutive contacts inside one rally are on opposite sides 2,751 times out of 2,756
        (0.9982) in the annotations, and 6,205 of 6,237 times (0.9949) among the contacts this
        detector actually predicts. The shuttle has to cross the net between strikes, so this
        is a property of singles play rather than a fitted parameter. It reduces a rally to TWO
        hypotheses - starts top, or starts bottom - so a full Viterbi buys nothing, and the
        per-contact cue only has to pick between the two.

    WHY THE RESULT IS 0.89 AND NOT 0.99, STATED RATHER THAN HIDDEN
        If the per-contact errors were independent, pooling ~8 of them at 0.83 would put the
        phase decision above 0.96. Measured phase accuracy is 0.898, and it stops improving
        past a chain length of about four - chains of 6 score 0.957 and chains of 12+ score
        0.902. The errors are therefore CORRELATED INSIDE A RALLY: the same two players in the
        same part of the court with the same pose quality for the whole exchange. Two of the
        eight train videos carry per-contact evidence of only 0.719 and 0.759 and account for
        most of the loss. This was checked for a geometry bug and is not one - accuracy is flat
        across games and across the video, and the court quads are sane - so it is reported as
        a property of the evidence, not repaired by tuning.

    CHAIN BOUNDARIES ARE NOT THE LIMIT, AND THE GAP IS NOT GUESSED
        Measured over 7,313 consecutive contact pairs: gaps INSIDE a rally run to a maximum of
        4.867 s, gaps ACROSS a rally boundary start at a minimum of 10.367 s. The two
        distributions do not overlap, so any threshold in [4.9, 10.3] recovers the annotated
        rallies exactly; `RALLY_GAP_SECONDS` is the middle of that band. Substituting the
        annotated `rally_id` for the gap rule changes side accuracy by +0.004, which is how it
        is known that boundaries are not what is costing the remaining error.
"""
from __future__ import annotations

import collections
import io
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke.court_frame import KEYPOINT_NAMES, KP, CourtFrame     # noqa: E402

ASSOCIATION_VERSION = "contact_association/2"

SIDE_TOP = "top"
SIDE_BOTTOM = "bottom"

# ---------------------------------------------------------------- measured constants
# Consecutive contacts inside a rally alternate sides. Two independent measurements, both on
# train: 2,751/2,756 on the annotations, 6,205/6,237 on this detector's own predictions.
ALTERNATION_RATE_ANNOTATED = 0.9982
ALTERNATION_RATE_PREDICTED = 0.9949
ALTERNATION_MEASURED_ON = ("annotations: 2,756 consecutive within-rally pairs, 2,751 "
                           "alternate. predictions: 6,237 pairs, 6,205 alternate.")

# Seconds of silence that end a chain. The middle of the measured empty band between the
# largest within-rally gap (4.867 s) and the smallest across-rally gap (10.367 s).
RALLY_GAP_SECONDS = 6.0
RALLY_GAP_MEASURED_ON = ("7,313 consecutive contact pairs on train: within-rally gaps reach "
                         "4.867 s at most, across-rally gaps 10.367 s at least, so the two "
                         "never overlap")

# ---------------------------------------------------------------- the transition
# WHY A TABLE AND NOT THE SINGLE ALTERNATION RATE
#     Alternation holds at 0.9949 between consecutive MATCHED predictions, but the sequence the
#     decoder actually receives also contains this detector's false positives - 315 of 7,507
#     predictions on train, 4.20%. Strict alternation cannot absorb an insertion: one spurious
#     event inverts the assigned side of every contact after it in the rally. That is precisely
#     the gap between the 0.894 measured at annotated frames and the 0.820 first measured at
#     predicted frames.
#
#     So the quantity the decoder needs is P(same side | frame gap) between consecutive
#     PREDICTIONS, false positives included. Measured on train by taking each prediction's
#     reference side to be the side of the temporally nearest annotated contact - the exchange
#     it belongs to - which is defined whether or not the prediction matched.
#
#     The result is U-shaped, and both arms have a physical reading:
#       a SHORT gap means the pair cannot be a real exchange, so one of them is spurious and
#       they belong to the same strike;
#       a LONG gap means a contact in between was missed, so the observed pair can legitimately
#       sit on the same side.
#     The minimum, 0.025 at 25-30 frames, is the genuine alternation regime.
#
#     The two sparsest buckets are POOLED rather than reported at face value: gap [5,8) had
#     n=7 at p=1.0 and [8,10) had n=25 at p=0.28, pooled to n=32 at 0.4375; [55,75) had n=87
#     at 0.1494 and [75,inf) n=2 at 0.5, pooled to n=89 at 0.1573. Nothing here is fitted to
#     val, test or the unseen video.
TRANSITION_LOWER_EDGES: Tuple[int, ...] = (0, 10, 12, 15, 20, 25, 30, 40, 55)
TRANSITION_P_SAME: Tuple[float, ...] = (0.4375, 0.1852, 0.0879, 0.0673, 0.0357, 0.0247,
                                        0.0361, 0.0480, 0.1573)
TRANSITION_SUPPORT: Tuple[int, ...] = (32, 162, 580, 966, 1400, 1538, 1442, 646, 89)
TRANSITION_MEASURED_ON = ("6,855 consecutive prediction pairs inside a chain on the 8 train "
                          "videos, at threshold 0.80; overall P(same)=0.0503, false positive "
                          "rate 0.0420")
# A measured zero would make a transition impossible rather than unlikely, so the table is
# clamped away from both ends. Declared, not tuned.
TRANSITION_CLAMP = (0.005, 0.60)

WRIST_NAMES = ("left_wrist", "right_wrist")

# Feature order is part of the serialised emission and is checked on load. Every feature is
# SIGNED so that POSITIVE favours the TOP player; that convention is what lets the decoder
# simply negate a score for a bottom hypothesis.
FEATURE_NAMES: Tuple[str, ...] = (
    "wrist_margin_norm",    # (bottom - top) nearest-wrist distance, each / that player's box height
    "wrist_margin_px",      # (bottom - top) nearest-wrist distance in pixels / 100
    "post_dy",              # shuttle image dy over f+2..f+9, px/frame / 10; down-screen favours top
    "pre_dy",               # negated shuttle image dy over f-9..f-2
    "shuttle_net_gap",      # -(shuttle court y - net y); weak, kept because it is free
    "wrist_min_norm",       # how close the NEARER wrist is, in body heights
    "osc_img_y",            # chain-centred, chain-scaled shuttle image y  (self-calibrating)
    "osc_court_y",          # chain-centred, chain-scaled shuttle court y
)
N_FEATURES = len(FEATURE_NAMES)
# The two oscillation features need the whole chain, so they are filled in at decode time.
CHAIN_FEATURES = ("osc_img_y", "osc_court_y")

DEFAULT_EMISSION_PATH = os.path.join(ROOT, "outputs", "contact", "side_emission.json")


class AssociationError(RuntimeError):
    """A precondition for associating contacts is violated."""


# ---------------------------------------------------------------- small readers
def _kp_points(pose: dict, names: Sequence[str]) -> List[Tuple[float, float]]:
    """Named keypoints in IMAGE PIXELS, skipping anything non-finite or invisible."""
    kps = pose.get("keypoints_pixels")
    if not (isinstance(kps, list) and len(kps) == len(KEYPOINT_NAMES)):
        return []
    vis = pose.get("visibility") or [1.0] * len(KEYPOINT_NAMES)
    out: List[Tuple[float, float]] = []
    for nm in names:
        i = KP[nm]
        p = kps[i]
        if not (isinstance(p, (list, tuple)) and len(p) >= 2
                and isinstance(p[0], (int, float)) and isinstance(p[1], (int, float))
                and math.isfinite(p[0]) and math.isfinite(p[1])):
            continue
        if float(vis[i] if i < len(vis) else 1.0) <= 0.0:
            continue
        out.append((float(p[0]), float(p[1])))
    return out


def shuttle_at(shuttle_by_frame: Dict[int, dict], frame: int
               ) -> Optional[Tuple[float, float]]:
    """The shuttle centre in IMAGE PIXELS on exactly this frame, or None."""
    c = shuttle_by_frame.get(frame)
    if isinstance(c, dict) and math.isfinite(c.get("x", float("nan"))) \
            and math.isfinite(c.get("y", float("nan"))):
        return (float(c["x"]), float(c["y"]))
    return None


def shuttle_near(shuttle_by_frame: Dict[int, dict], frame: int, search: int = 2
                 ) -> Tuple[Optional[Tuple[float, float]], Optional[int]]:
    """The nearest available shuttle centre within `search` frames, and the frame used."""
    for d in [0] + [s for k in range(1, int(search) + 1) for s in (-k, k)]:
        p = shuttle_at(shuttle_by_frame, frame + d)
        if p is not None:
            return p, frame + d
    return None, None


def sides_by_rank(court: CourtFrame, poses_by_frame: Dict[int, Sequence[dict]],
                  frame: int) -> Dict[str, dict]:
    """
    Split one frame's pose rows into `top` and `bottom` by RANKING their court y.

    Ranking rather than thresholding on the net line: in singles the two players are always on
    opposite halves, so the smaller court y is the top player whatever the exact net position,
    and a homography that is slightly off no longer flips a label. With a single row there is
    nothing to rank, so the net threshold is used and that is all the evidence there is.

    Measured against `player_index_in_frame`, which turns out to be a stable positional
    identity (index 0 is the top player at 0.938-0.995 purity across the eight train videos),
    this agrees on the overwhelming majority of frames and additionally covers the 1,600-odd
    frames per video that carry only one pose row.
    """
    from src.contact.features import _feet

    cand: List[Tuple[float, dict]] = []
    for p in poses_by_frame.get(frame) or []:
        if not isinstance(p, dict):
            continue
        ft = _feet(p)
        if ft is None:
            continue
        _cx, cy = court.to_court(*ft)
        if math.isfinite(cy):
            cand.append((cy, p))
    if not cand:
        return {}
    cand.sort(key=lambda t: t[0])
    if len(cand) >= 2:
        return {SIDE_TOP: cand[0][1], SIDE_BOTTOM: cand[-1][1]}
    s = court.side_of(cand[0][0])
    return {s: cand[0][1]} if s else {}


def _slope_image_y(shuttle_by_frame: Dict[int, dict], frame: int, lo: int, hi: int
                   ) -> Optional[float]:
    """Least-squares px/frame of the shuttle's IMAGE y over frame+lo .. frame+hi."""
    pts = []
    for d in range(lo, hi + 1):
        p = shuttle_at(shuttle_by_frame, frame + d)
        if p is not None:
            pts.append((float(d), p[1]))
    if len(pts) < 3:
        return None
    xs = np.array([p[0] for p in pts], dtype=np.float64)
    ys = np.array([p[1] for p in pts], dtype=np.float64)
    A = np.stack([xs, np.ones_like(xs)], axis=1)
    return float(np.linalg.lstsq(A, ys, rcond=None)[0][0])


# ---------------------------------------------------------------- per-contact features
def contact_side_features(court: CourtFrame, poses_by_frame: Dict[int, Sequence[dict]],
                          shuttle_by_frame: Dict[int, dict], frame: int,
                          search: int = 2) -> Dict[str, Any]:
    """
    The per-contact side evidence. POSITIVE always favours the TOP player.

    NaN means "this feature has no evidence on this contact" and is preserved as NaN rather
    than filled with a zero here, because zero is a real and confident value on a signed
    feature. `_design` replaces NaN with the TRAINING MEAN after standardisation, which is the
    neutral value, and reports the rate.

    The wrist distance is minimised over a +-`search` frame window: the shuttle detector drops
    frames and the annotated instant can be a frame out, and neither should cost the
    association. Measured gain from the window alone: 0.7450 -> 0.7490 accuracy with coverage
    rising 0.892 -> 0.944.
    """
    best: Dict[str, float] = {}
    hgt: Dict[str, float] = {}
    used_frames: Dict[str, int] = {}
    for d in [0] + [s for k in range(1, int(search) + 1) for s in (-k, k)]:
        s_pt = shuttle_at(shuttle_by_frame, frame + d)
        if s_pt is None:
            continue
        for side, p in sides_by_rank(court, poses_by_frame, frame + d).items():
            pts = _kp_points(p, WRIST_NAMES)
            if not pts:
                continue
            dist = min(math.hypot(s_pt[0] - q[0], s_pt[1] - q[1]) for q in pts)
            if side not in best or dist < best[side]:
                best[side] = dist
                used_frames[side] = frame + d
                bb = p.get("bbox")
                h = (abs(float(bb[3]) - float(bb[1]))
                     if isinstance(bb, (list, tuple)) and len(bb) == 4 else 0.0)
                hgt[side] = h if h > 1.0 else float("nan")

    v: Dict[str, float] = {k: float("nan") for k in FEATURE_NAMES}
    if len(best) == 2:
        v["wrist_margin_px"] = (best[SIDE_BOTTOM] - best[SIDE_TOP]) / 100.0
        ht = hgt.get(SIDE_TOP, float("nan"))
        hb = hgt.get(SIDE_BOTTOM, float("nan"))
        if math.isfinite(ht) and math.isfinite(hb):
            # A far (top) player is smaller in pixels, so a RAW pixel margin is biased toward
            # them. Dividing each distance by that player's own box height removes the bias
            # and was worth 0.7490 -> 0.7825 on its own.
            nt, nb = best[SIDE_TOP] / ht, best[SIDE_BOTTOM] / hb
            v["wrist_margin_norm"] = nb - nt
            v["wrist_min_norm"] = min(nt, nb)
    # After a TOP player hits, the shuttle travels toward the camera and DOWN the image, so a
    # positive slope favours top. Before a top hit it was travelling up, hence the negation.
    po = _slope_image_y(shuttle_by_frame, frame, 2, 9)
    pr = _slope_image_y(shuttle_by_frame, frame, -9, -2)
    if po is not None:
        v["post_dy"] = po / 10.0
    if pr is not None:
        v["pre_dy"] = -pr / 10.0
    p0, _uf = shuttle_near(shuttle_by_frame, frame, search)
    img_y = float("nan")
    court_y = float("nan")
    if p0 is not None:
        img_y = p0[1]
        _cx, cy = court.to_court(*p0)
        if math.isfinite(cy):
            court_y = cy
            v["shuttle_net_gap"] = -(cy - court.net_y)
    return {
        "values": v,
        "wrist_distance_px": {k: round(val, 3) for k, val in best.items()},
        "wrist_frame_used": dict(used_frames),
        "player_by_side": {k: True for k in best},
        # kept raw for the chain pass, which centres them on the chain's own median
        "shuttle_image_y": img_y,
        "shuttle_court_y": court_y,
        "distance_space": "image_pixels",
    }


def _chain_oscillation(rows: Sequence[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """
    Fill the two self-calibrating features for one chain.

    Between two consecutive contacts the shuttle crosses the net, so the sequence of contact
    positions inside a rally oscillates about the net. Centring on the chain's own MEDIAN and
    scaling by its own spread calibrates the net level per rally, which needs no pose at all
    and therefore fails differently from the wrist cue. Worth 0.8900 -> 0.8939 side accuracy
    leave-one-video-out; it is kept because it is nearly free and because on its own it already
    reaches 0.8779, which makes it a genuine second opinion rather than a variant of the first.
    """
    out: List[Tuple[float, float]] = []
    iy = np.array([r["shuttle_image_y"] for r in rows], dtype=np.float64)
    cy = np.array([r["shuttle_court_y"] for r in rows], dtype=np.float64)
    stats = []
    for arr in (iy, cy):
        ok = np.isfinite(arr)
        if ok.sum() < 2:
            stats.append((float("nan"), 1.0))
            continue
        med = float(np.median(arr[ok]))
        sd = float(np.std(arr[ok]))
        stats.append((med, sd if sd > 1e-9 else 1.0))
    (miy, siy), (mcy, scy) = stats
    for a, b in zip(iy, cy):
        # NEGATED: larger image y and larger court y are both nearer the camera, i.e. the
        # BOTTOM half, and every feature here is signed so positive favours top.
        out.append((-(a - miy) / siy if math.isfinite(miy) else float("nan"),
                    -(b - mcy) / scy if math.isfinite(mcy) else float("nan")))
    return out


# ---------------------------------------------------------------- the fitted emission
class SideEmission:
    """
    A logistic map from the per-contact features to log-odds that the TOP player hit.

    Eight weights and a bias, fitted on TRAIN videos only. Deliberately this small: the job is
    to weight six weak cues sensibly and to be honest about the two that are near chance, not
    to learn anything the detector has not already learned. Its leave-one-video-out numbers are
    carried in the artefact so a reader never has to take the fit on trust.
    """

    def __init__(self, weights: Sequence[float], mean: Sequence[float],
                 std: Sequence[float], feature_names: Sequence[str] = FEATURE_NAMES,
                 provenance: Optional[Dict[str, Any]] = None):
        if list(feature_names) != list(FEATURE_NAMES):
            raise AssociationError(
                "the emission's feature order does not match this build's FEATURE_NAMES. "
                "Serving it would feed each weight a different feature than it was fitted on.")
        if len(weights) != N_FEATURES + 1:
            raise AssociationError(
                f"expected {N_FEATURES + 1} weights (one per feature plus a bias), "
                f"got {len(weights)}")
        self.w = np.asarray(weights, dtype=np.float64)
        self.mean = np.asarray(mean, dtype=np.float64)
        self.std = np.asarray(std, dtype=np.float64)
        self.feature_names = tuple(feature_names)
        self.provenance = dict(provenance or {})

    # ---- design matrix
    def design(self, rows: Sequence[Dict[str, Any]],
               osc: Sequence[Tuple[float, float]]) -> Tuple[np.ndarray, np.ndarray]:
        """(standardised features, finite-mask). Missing values land on the training mean."""
        X = np.empty((len(rows), N_FEATURES), dtype=np.float64)
        for i, (r, o) in enumerate(zip(rows, osc)):
            v = dict(r["values"])
            v["osc_img_y"], v["osc_court_y"] = o
            X[i] = [v[k] for k in FEATURE_NAMES]
        mask = np.isfinite(X)
        Xi = np.where(mask, X, self.mean)
        Xs = (Xi - self.mean) / self.std
        # After standardisation 0 IS the training mean, so zeroing a missing feature makes it
        # abstain rather than vote. The rate is reported by the caller.
        return np.where(mask, Xs, 0.0), mask

    def log_odds(self, rows: Sequence[Dict[str, Any]],
                 osc: Sequence[Tuple[float, float]]) -> Tuple[np.ndarray, np.ndarray]:
        Xs, mask = self.design(rows, osc)
        z = np.hstack([Xs, np.ones((len(Xs), 1))]) @ self.w
        return z, mask

    # ---- io
    def to_dict(self) -> Dict[str, Any]:
        return {
            "association_version": ASSOCIATION_VERSION,
            "feature_names": list(self.feature_names),
            "weights": [round(float(v), 8) for v in self.w],
            "mean": [round(float(v), 8) for v in self.mean],
            "std": [round(float(v), 8) for v in self.std],
            "positive_class": "top",
            "calibrated_probability": False,
            "alternation_rate_annotated": ALTERNATION_RATE_ANNOTATED,
            "alternation_rate_predicted": ALTERNATION_RATE_PREDICTED,
            "alternation_measured_on": ALTERNATION_MEASURED_ON,
            "rally_gap_seconds": RALLY_GAP_SECONDS,
            "rally_gap_measured_on": RALLY_GAP_MEASURED_ON,
            **self.provenance,
        }

    def save(self, path: str = DEFAULT_EMISSION_PATH) -> str:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=1, ensure_ascii=False)
        return path

    @classmethod
    def load(cls, path: str = DEFAULT_EMISSION_PATH) -> "SideEmission":
        if not os.path.exists(path):
            raise AssociationError(
                f"no fitted side emission at {path}. Run "
                f"`python -m src.contact.fit_association` first; it fits on TRAIN videos only.")
        with io.open(path, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        prov = {k: v for k, v in d.items()
                if k not in ("feature_names", "weights", "mean", "std")}
        return cls(d["weights"], d["mean"], d["std"], d["feature_names"], prov)

    @classmethod
    def unfitted(cls) -> "SideEmission":
        """
        The fallback when no emission has been fitted: the raw normalised wrist margin.

        Explicitly NOT a trained model, and it says so in its provenance so a report cannot
        present it as one. Scores ~0.78 per contact against the fitted 0.83.
        """
        w = np.zeros(N_FEATURES + 1)
        w[FEATURE_NAMES.index("wrist_margin_norm")] = 1.0
        return cls(w, np.zeros(N_FEATURES), np.ones(N_FEATURES), FEATURE_NAMES,
                   {"fitted": False,
                    "note": "unfitted fallback: normalised wrist margin only"})


# ---------------------------------------------------------------- chains
def build_chains(frames: Sequence[int], fps: float = 30.0,
                 gap_seconds: float = RALLY_GAP_SECONDS) -> List[List[int]]:
    """
    Group contact indices into rally-length chains by a silence of `gap_seconds`.

    Returns indices into `frames`, in frame order. The gap is not a tuned knob: the within-
    rally and across-rally gap distributions measured on train do not overlap at all, and this
    default sits in the middle of the empty band between them.
    """
    if not len(frames):
        return []
    order = sorted(range(len(frames)), key=lambda i: frames[i])
    chains: List[List[int]] = []
    cur: List[int] = []
    prev: Optional[int] = None
    for i in order:
        f = frames[i]
        if prev is not None and (f - prev) / float(fps) > float(gap_seconds):
            chains.append(cur)
            cur = []
        cur.append(i)
        prev = f
    if cur:
        chains.append(cur)
    return chains


def p_same_for_gap(gap: int) -> float:
    """P(consecutive predictions share a side) for a frame gap, from the measured table."""
    g = int(gap)
    i = 0
    for k, lo in enumerate(TRANSITION_LOWER_EDGES):
        if g >= lo:
            i = k
    return float(min(TRANSITION_CLAMP[1], max(TRANSITION_CLAMP[0], TRANSITION_P_SAME[i])))


def decode_chain_alternating(log_odds: Sequence[float]) -> Dict[str, Any]:
    """
    STRICT alternation: pick the better of the two phases. Kept as the reported baseline.

    Under strict alternation the whole chain follows from its first side, so the decision is a
    single dot product. This is what the layer did before the transition was measured, and it
    is retained so the ablation can state what the Viterbi bought rather than assert it.
    """
    z = np.asarray(log_odds, dtype=np.float64)
    if not len(z):
        return {"sides": [], "start_side": None, "margin": 0.0, "agreement": None,
                "contacts": 0, "decoder": "strict_alternation"}
    signs = np.where(np.arange(len(z)) % 2 == 0, 1.0, -1.0)   # +1 = top under "starts top"
    score_top = float(np.dot(z, signs))
    start = SIDE_TOP if score_top >= 0.0 else SIDE_BOTTOM
    sides = [(start if k % 2 == 0 else (SIDE_BOTTOM if start == SIDE_TOP else SIDE_TOP))
             for k in range(len(z))]
    want_top = np.array([s == SIDE_TOP for s in sides])
    nz = np.abs(z) > 1e-9
    return {
        "sides": sides, "start_side": start, "margin": round(abs(score_top), 6),
        "agreement": (round(float(np.sum(((z > 0) == want_top)[nz])) / int(nz.sum()), 6)
                      if nz.any() else None),
        "contacts": len(z), "decoder": "strict_alternation",
        "posteriors": [None] * len(z),
    }


def decode_chain_viterbi(log_odds: Sequence[float], gaps: Sequence[int]) -> Dict[str, Any]:
    """
    Two-state Viterbi over {top, bottom} with a GAP-DEPENDENT transition.

    WHY THIS AND NOT THE TWO-HYPOTHESIS DECODER
        Strict alternation is the right model of the underlying rally but the wrong model of
        this detector's OUTPUT, because the output contains insertions. A 4.2% false positive
        rate means roughly a third of eight-contact rallies carry one, and under strict
        alternation a single insertion inverts everything downstream of it. Allowing a
        low-probability same-side transition lets the decoder absorb the insertion and keep the
        rest of the rally, and making that probability depend on the gap is what tells it where
        an insertion is plausible.

    `gaps[k]` is the frame distance from event k-1 to event k; `gaps[0]` is ignored.
    Emission is symmetric - +z/2 for top and -z/2 for bottom - so the log-odds keeps its
    meaning and no constant leaks into the comparison.

    Also returns the forward-backward POSTERIOR of the chosen side per contact. That is a
    posterior under this transition and this emission, not a frequency validated against
    ground truth, and every record it reaches says `confidence_calibrated: false`.
    """
    z = np.asarray(log_odds, dtype=np.float64)
    n = len(z)
    if n == 0:
        return {"sides": [], "start_side": None, "margin": 0.0, "agreement": None,
                "contacts": 0, "decoder": "viterbi_gap_transition", "posteriors": []}
    # state 0 = top, 1 = bottom
    em = np.stack([z / 2.0, -z / 2.0], axis=1)
    trans = np.empty((n, 2, 2), dtype=np.float64)
    for k in range(1, n):
        ps = p_same_for_gap(gaps[k])
        ls, la = math.log(ps), math.log(1.0 - ps)
        trans[k] = np.array([[ls, la], [la, ls]])
    trans[0] = 0.0

    # ---- Viterbi
    delta = np.full((n, 2), -np.inf)
    psi = np.zeros((n, 2), dtype=np.int64)
    delta[0] = math.log(0.5) + em[0]        # uniform prior; nothing says who serves first
    for k in range(1, n):
        for s in (0, 1):
            cand = delta[k - 1] + trans[k][:, s]
            psi[k, s] = int(np.argmax(cand))
            delta[k, s] = float(np.max(cand)) + em[k, s]
    path = np.zeros(n, dtype=np.int64)
    path[-1] = int(np.argmax(delta[-1]))
    for k in range(n - 1, 0, -1):
        path[k - 1] = psi[k, path[k]]
    margin = float(abs(delta[-1, 0] - delta[-1, 1]))

    # ---- forward-backward, for the per-contact posterior
    def lse(a, b):
        m = np.maximum(a, b)
        return m + np.log(np.exp(a - m) + np.exp(b - m))

    alpha = np.full((n, 2), -np.inf)
    alpha[0] = math.log(0.5) + em[0]
    for k in range(1, n):
        for s in (0, 1):
            alpha[k, s] = lse(alpha[k - 1, 0] + trans[k][0, s],
                              alpha[k - 1, 1] + trans[k][1, s]) + em[k, s]
    beta = np.zeros((n, 2), dtype=np.float64)
    for k in range(n - 2, -1, -1):
        for s in (0, 1):
            beta[k, s] = lse(trans[k + 1][s, 0] + em[k + 1, 0] + beta[k + 1, 0],
                             trans[k + 1][s, 1] + em[k + 1, 1] + beta[k + 1, 1])
    g = alpha + beta
    g = g - lse(g[:, 0], g[:, 1])[:, None]
    post = np.exp(g)

    sides = [SIDE_TOP if s == 0 else SIDE_BOTTOM for s in path]
    nz = np.abs(z) > 1e-9
    want_top = path == 0
    return {
        "sides": sides,
        "start_side": sides[0],
        "margin": round(margin, 6),
        "agreement": (round(float(np.sum(((z > 0) == want_top)[nz])) / int(nz.sum()), 6)
                      if nz.any() else None),
        "contacts": n,
        "decoder": "viterbi_gap_transition",
        "posteriors": [round(float(post[k, path[k]]), 6) for k in range(n)],
        # how many times the decoded path took a SAME-side step, i.e. absorbed an insertion or
        # a miss. Reported because it is the whole reason this decoder exists.
        "same_side_steps": int(np.sum(path[1:] == path[:-1])),
    }


def decode_chain(log_odds: Sequence[float], gaps: Optional[Sequence[int]] = None,
                 decoder: str = "viterbi") -> Dict[str, Any]:
    """Dispatch to the chosen decoder. `viterbi` needs gaps; `alternating` does not."""
    if decoder == "alternating" or gaps is None:
        return decode_chain_alternating(log_odds)
    if decoder != "viterbi":
        raise AssociationError(f"unknown decoder {decoder!r}; use 'viterbi' or 'alternating'")
    return decode_chain_viterbi(log_odds, gaps)


# ---------------------------------------------------------------- the full pass
def associate_sides(events: List[Dict[str, Any]], court: CourtFrame,
                    poses_by_frame: Dict[int, Sequence[dict]],
                    shuttle_by_frame: Dict[int, dict],
                    emission: SideEmission, fps: float = 30.0,
                    gap_seconds: float = RALLY_GAP_SECONDS,
                    decoder: str = "viterbi") -> Dict[str, Any]:
    """
    Assign a side, and a pose row, to every event. MUTATES `events` in place.

    Writes `side`, `player_index`, `player_confidence`, `association_method` and
    `side_features`, and leaves any `side_geometric` the caller already wrote untouched so the
    two passes stay separately measurable.
    """
    if not events:
        return {"chains": [], "assigned": 0, "association_version": ASSOCIATION_VERSION}

    rows = [contact_side_features(court, poses_by_frame, shuttle_by_frame, e["frame"])
            for e in events]
    frames = [int(e["frame"]) for e in events]
    chains = build_chains(frames, fps, gap_seconds)

    out_chains: List[Dict[str, Any]] = []
    assigned = 0
    missing = collections.Counter()
    for ch in chains:
        sub = [rows[i] for i in ch]
        osc = _chain_oscillation(sub)
        z, mask = emission.log_odds(sub, osc)
        for j, name in enumerate(FEATURE_NAMES):
            missing[name] += int((~mask[:, j]).sum())
        cf = [frames[i] for i in ch]
        gaps = [0] + [cf[k] - cf[k - 1] for k in range(1, len(cf))]
        dec = decode_chain(z, gaps, decoder)
        for k, i in enumerate(ch):
            e = events[i]
            side = dec["sides"][k]
            e["side"] = side
            e["association_method"] = f"chain_{dec['decoder']}"
            # The Viterbi posterior when there is one, the chain's cue agreement otherwise.
            # Neither is a calibrated probability and the record says so.
            e["player_confidence"] = (dec["posteriors"][k]
                                      if dec.get("posteriors") and dec["posteriors"][k]
                                      is not None else dec["agreement"])
            e["side_posterior"] = dec["posteriors"][k] if dec.get("posteriors") else None
            e["side_log_odds"] = round(float(z[k]), 6)
            e["side_features"] = {
                "wrist_distance_px": rows[i]["wrist_distance_px"],
                "distance_space": rows[i]["distance_space"],
                "features_missing": [n for j, n in enumerate(FEATURE_NAMES)
                                     if not mask[k, j]],
            }
            # the pose row on the assigned side, at the contact frame
            byside = sides_by_rank(court, poses_by_frame, e["frame"])
            p = byside.get(side)
            idx = None
            if p is not None:
                for q, cand in enumerate(poses_by_frame.get(e["frame"]) or []):
                    if cand is p:
                        idx = q
                        break
            e["player_index"] = idx
            e["pose_on_assigned_side"] = p is not None
            assigned += 1
        out_chains.append({
            "length": len(ch), "start_side": dec["start_side"],
            "decode_margin": dec["margin"], "cue_agreement": dec["agreement"],
            "same_side_steps": dec.get("same_side_steps"),
            "first_frame": frames[ch[0]], "last_frame": frames[ch[-1]],
            "duration_s": round((frames[ch[-1]] - frames[ch[0]]) / float(fps), 3),
        })
    n = max(1, len(events))
    steps = sum(c.get("same_side_steps") or 0 for c in out_chains)
    return {
        "association_version": ASSOCIATION_VERSION,
        "method": ("chain_viterbi_gap_transition" if decoder == "viterbi"
                   else "chain_strict_alternation"),
        "decoder": decoder,
        "chains": out_chains,
        "chain_count": len(out_chains),
        "assigned": assigned,
        "gap_seconds": float(gap_seconds),
        "gap_measured_on": RALLY_GAP_MEASURED_ON,
        "alternation_rate_annotated": ALTERNATION_RATE_ANNOTATED,
        "alternation_rate_predicted": ALTERNATION_RATE_PREDICTED,
        "transition_measured_on": TRANSITION_MEASURED_ON,
        # How often the decoded path stayed on one side, i.e. absorbed an insertion or a
        # missed contact instead of inverting the rest of the rally. Under strict alternation
        # this is zero by construction, so it is the direct measure of what the Viterbi did.
        "same_side_steps": steps,
        "same_side_step_rate": round(steps / n, 6),
        "feature_missing_rate": {k: round(v / n, 6) for k, v in sorted(missing.items())},
        "emission_fitted": bool(emission.provenance.get("fitted", True)),
        "confidence_calibrated": False,
    }
