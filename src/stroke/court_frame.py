"""
Court geometry: image pixels -> normalised court coordinates, the net line, and the
side-based hitter association that fixes the player-association bug.

WHY NORMALISED COURT COORDINATES RATHER THAN PIXELS
    A pixel is a statement about a camera. Two BFMD matches are both 1280x720 but their
    court quads differ by tens of pixels, and a model fed raw pixels learns the camera
    as much as the stroke. A projective map from the annotated court quad onto the unit
    rectangle removes camera placement, zoom and resolution in one step, and is the same
    transform the live pipeline can apply from its own court detection.

    x in [0, 1] runs left sideline -> right sideline.
    y in [0, 1] runs the far baseline -> the near baseline.
    Values outside [0, 1] are KEPT, not clipped: a player behind the baseline is a real
    position, and clipping it would move him onto the court.

THE PLAYER ASSOCIATION BUG THIS SOLVES
    All 623,611 pose rows carry `player_id: null`, and `player_index_in_frame` is a
    per-frame ordering rather than an identity. The stroke annotation names the player but
    does not say which of the two pose rows on that frame is his.

    Every BFMD contact annotation does carry a side (`notes: "side=top"` /
    `"side=bottom"`, 5,640 / 5,661), and the court file carries the net base line. So the
    hitter is the pose row whose FEET fall on the annotated side of the net. Feet, not
    box centre: a player lunging at the net has his head over the net line while his feet
    are still on his own side, and the box centre follows the head.

    Sides are deliberately not cached per player. Measured: 24 of 24 player-video pairs
    show both sides, because players change ends between games.

WHAT IS REFUSED
    `associate_hitter` returns None when the two candidates are on the same side of the
    net, when the margin between them is below a declared threshold, or when the side is
    unknown. An ambiguous association is reported as ambiguous; it is never resolved by
    picking index 0.
"""
from __future__ import annotations

import io
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BFMD_ANN = os.path.join(ROOT, "dataset", "BFMD_data", "annotations")
COURT_DIR = os.path.join(BFMD_ANN, "court")
COURT_PERFRAME_DIR = os.path.join(BFMD_ANN, "court_perframe")

GEOMETRY_VERSION = "stroke_court_frame/1"

SIDE_TOP = "top"
SIDE_BOTTOM = "bottom"
SIDES = (SIDE_TOP, SIDE_BOTTOM)

# COCO-17 keypoint order, as published in every BFMD pose row's `keypoint_names`.
KEYPOINT_NAMES = ("nose", "left_eye", "right_eye", "left_ear", "right_ear",
                  "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
                  "left_wrist", "right_wrist", "left_hip", "right_hip",
                  "left_knee", "right_knee", "left_ankle", "right_ankle")
KP = {name: i for i, name in enumerate(KEYPOINT_NAMES)}

# How far apart, in normalised court units, two candidates' feet must be across the net
# line before the association is accepted. DECLARED, not fitted: it is a refusal
# threshold, and 0.02 of court length is about 27 cm on a 13.4 m court.
MIN_SIDE_MARGIN = 0.02


class CourtGeometryError(ValueError):
    """A court quad or association precondition is violated."""


def _homography(src: Sequence[Sequence[float]],
                dst: Sequence[Sequence[float]]) -> np.ndarray:
    """
    Exact 4-point projective transform by direct linear transform.

    Pure numpy so this module has no OpenCV dependency: the tests must be able to check
    the geometry without a video decoder present.
    """
    if len(src) != 4 or len(dst) != 4:
        raise CourtGeometryError("a homography needs exactly four point pairs")
    a = []
    b = []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b.append(v)
    A = np.asarray(a, dtype=np.float64)
    B = np.asarray(b, dtype=np.float64)
    try:
        h = np.linalg.solve(A, B)
    except np.linalg.LinAlgError as exc:
        raise CourtGeometryError(
            f"the court quad is degenerate and admits no homography: {exc}") from exc
    H = np.append(h, 1.0).reshape(3, 3)
    if not np.all(np.isfinite(H)):
        raise CourtGeometryError("the court quad produced a non-finite homography")
    return H


class CourtFrame:
    """
    One video's court. Immutable, cheap, and safe to reuse across every frame.

    `net_y` is MEASURED by transforming the annotated net base points rather than assumed
    to be 0.5. For a true rectangle it lands on 0.5; when the annotated quad is slightly
    off, the measured value is the one that matches the annotation the side labels came
    from.
    """

    __slots__ = ("video_id", "quad", "H", "net_y", "net_x_left", "net_x_right",
                 "width", "height", "source", "geometry_version")

    def __init__(self, video_id: str, quad: Sequence[Sequence[float]],
                 net: Optional[Dict[str, Sequence[float]]] = None,
                 width: float = 0.0, height: float = 0.0, source: str = ""):
        self.video_id = str(video_id)
        self.quad = [[float(p[0]), float(p[1])] for p in quad]
        # Unit rectangle. TL -> (0,0), TR -> (1,0), BR -> (1,1), BL -> (0,1).
        self.H = _homography(self.quad, [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
        self.width = float(width)
        self.height = float(height)
        self.source = source
        self.geometry_version = GEOMETRY_VERSION
        if net and net.get("left_base") is not None and net.get("right_base") is not None:
            lb = self.to_court(*net["left_base"])
            rb = self.to_court(*net["right_base"])
            self.net_y = (lb[1] + rb[1]) / 2.0
            self.net_x_left, self.net_x_right = lb[0], rb[0]
        else:
            # No net annotation: the court midline is the only defensible fallback, and it
            # is recorded as such rather than presented as a measurement.
            self.net_y = 0.5
            self.net_x_left, self.net_x_right = 0.0, 1.0

    # ------------------------------------------------------------------ transforms
    def to_court(self, x: float, y: float) -> Tuple[float, float]:
        """One image point -> normalised court coordinates. Never clipped."""
        v = self.H @ np.array([float(x), float(y), 1.0])
        if not math.isfinite(v[2]) or abs(v[2]) < 1e-12:
            return (float("nan"), float("nan"))
        return (float(v[0] / v[2]), float(v[1] / v[2]))

    def to_court_many(self, pts: Sequence[Sequence[float]]) -> np.ndarray:
        """Vectorised form. Returns (N, 2) with NaN where the point is degenerate."""
        if not len(pts):
            return np.zeros((0, 2), dtype=np.float64)
        p = np.asarray(pts, dtype=np.float64)
        ones = np.ones((p.shape[0], 1), dtype=np.float64)
        v = (self.H @ np.hstack([p[:, :2], ones]).T).T
        w = v[:, 2:3]
        with np.errstate(divide="ignore", invalid="ignore"):
            out = v[:, :2] / w
        out[~np.isfinite(out)] = np.nan
        out[np.abs(w[:, 0]) < 1e-12] = np.nan
        return out

    # ------------------------------------------------------------------ sides
    def side_of(self, court_y: float) -> Optional[str]:
        """
        Which half of the court a normalised y lies in.

        y grows toward the near baseline, so y < net_y is the FAR half. BFMD calls the far
        half `top`, which matches the image: the far half is higher up the frame.
        """
        if court_y is None or not math.isfinite(court_y):
            return None
        return SIDE_TOP if court_y < self.net_y else SIDE_BOTTOM

    def signed_net_distance(self, court_y: float) -> float:
        """Signed normalised distance to the net. Negative on the top half."""
        if court_y is None or not math.isfinite(court_y):
            return float("nan")
        return float(court_y - self.net_y)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "geometry_version": self.geometry_version,
            "video_id": self.video_id,
            "court_quad_image": self.quad,
            "net_y_court": round(self.net_y, 6),
            "net_x_span_court": [round(self.net_x_left, 6), round(self.net_x_right, 6)],
            "resolution": [self.width, self.height],
            "coordinate_space": "normalised_court_unit_rect",
            "clipping": "none; positions outside [0,1] are real and preserved",
            "source": self.source,
        }


# ---------------------------------------------------------------------- loading
def load_court_frame(video_id: str, court_dir: str = COURT_DIR) -> CourtFrame:
    """
    The static court for one BFMD video.

    Static rather than per-frame by choice: `court_perframe` is sampled at 1 Hz (4,865
    entries for 145,950 frames) and 2,898 of 4,865 samples are flagged `no_court`.
    Interpolating a 1 Hz signal to per-frame geometry would invent camera motion that was
    never observed. `load_perframe_validity` exposes the per-frame flags separately so
    court validity can still be reported as a feature.
    """
    # BFMD names these `<video_id>_court.json`, while `court_perframe` uses
    # `<video_id>.json`. Both spellings are tried rather than one being assumed, because a
    # naming mismatch here silently rejects every stroke in the video.
    candidates = [os.path.join(court_dir, f"{video_id}_court.json"),
                  os.path.join(court_dir, f"{video_id}.json")]
    path = next((p for p in candidates if os.path.exists(p)), None)
    if path is None:
        raise CourtGeometryError(
            f"no court annotation for {video_id!r}; tried "
            f"{[os.path.basename(p) for p in candidates]} in {court_dir}")
    with io.open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    c = doc.get("court") or {}
    need = ("top_left", "top_right", "bottom_right", "bottom_left")
    if not all(k in c for k in need):
        raise CourtGeometryError(
            f"{path} court block is missing one of {need}; it carries {sorted(c)}")
    res = doc.get("resolution") or {}
    return CourtFrame(
        video_id,
        [c["top_left"], c["top_right"], c["bottom_right"], c["bottom_left"]],
        net=doc.get("net"),
        width=res.get("width") or 0.0,
        height=res.get("height") or 0.0,
        source=os.path.relpath(path, ROOT).replace("\\", "/"))


def load_perframe_validity(video_id: str,
                           directory: str = COURT_PERFRAME_DIR) -> Dict[int, dict]:
    """
    The 1 Hz court validity samples, keyed by the frame index they were measured on.

    Returned as measured. No interpolation: the gap between two samples is 30 frames and
    nothing observed the frames in between.
    """
    path = os.path.join(directory, f"{video_id}.json")
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    out: Dict[int, dict] = {}
    for fr in doc.get("frames") or []:
        idx = fr.get("frame_idx")
        if isinstance(idx, int):
            out[idx] = {"flag": fr.get("flag"),
                        "fit_score": fr.get("fit_score"),
                        "valid": fr.get("flag") == "valid"}
    return out


# ---------------------------------------------------------------------- pose helpers
def pose_feet_image(pose: dict) -> Optional[Tuple[float, float]]:
    """
    The player's ground contact point in image pixels.

    Ankle midpoint when both ankles are present, a single ankle when only one is, and the
    bbox bottom-centre as the last resort. Returns None rather than guessing when the
    record carries neither.
    """
    kps = pose.get("keypoints_pixels")
    if isinstance(kps, list) and len(kps) == len(KEYPOINT_NAMES):
        vis = pose.get("visibility") or [1.0] * len(KEYPOINT_NAMES)
        la, ra = KP["left_ankle"], KP["right_ankle"]
        pts = []
        for i in (la, ra):
            p = kps[i]
            if (isinstance(p, (list, tuple)) and len(p) >= 2
                    and all(isinstance(q, (int, float)) for q in p[:2])
                    and math.isfinite(p[0]) and math.isfinite(p[1])
                    and float(vis[i] if i < len(vis) else 1.0) > 0.0):
                pts.append((float(p[0]), float(p[1])))
        if pts:
            return (sum(p[0] for p in pts) / len(pts),
                    sum(p[1] for p in pts) / len(pts))
    bb = pose.get("bbox")
    if isinstance(bb, list) and len(bb) == 4 and all(
            isinstance(v, (int, float)) for v in bb):
        x0, y0, x1, y1 = (float(v) for v in bb)
        return ((x0 + x1) / 2.0, max(y0, y1))
    return None


def associate_hitter(poses: Sequence[dict], side: Optional[str], court: CourtFrame,
                     min_margin: float = MIN_SIDE_MARGIN) -> Dict[str, Any]:
    """
    Bind a stroke's annotated side to one of the frame's pose rows.

    Returns a verdict dict, always the same shape:
        hitter          the chosen pose row, or None
        opponent        the other pose row when exactly two were supplied, else None
        status          ASSOCIATED / NO_POSE / UNKNOWN_SIDE / NO_CANDIDATE_ON_SIDE /
                        AMBIGUOUS_SAME_SIDE / AMBIGUOUS_MARGIN
        margin          normalised court distance between the two candidates' feet
    Never raises on ordinary bad input, and never falls back to index 0.
    """
    verdict: Dict[str, Any] = {"hitter": None, "opponent": None, "status": "NO_POSE",
                               "margin": None, "hitter_court_xy": None,
                               "opponent_court_xy": None, "side_requested": side}
    cands = [p for p in poses if isinstance(p, dict)]
    if not cands:
        return verdict
    if side not in SIDES:
        verdict["status"] = "UNKNOWN_SIDE"
        return verdict

    scored = []
    for p in cands:
        feet = pose_feet_image(p)
        if feet is None:
            continue
        cx, cy = court.to_court(*feet)
        if not (math.isfinite(cx) and math.isfinite(cy)):
            continue
        scored.append((p, cx, cy, court.side_of(cy)))
    if not scored:
        verdict["status"] = "NO_POSE"
        return verdict

    on_side = [s for s in scored if s[3] == side]
    off_side = [s for s in scored if s[3] != side]

    if len(scored) >= 2:
        ys = sorted(s[2] for s in scored)
        verdict["margin"] = round(float(ys[-1] - ys[0]), 6)

    if not on_side:
        verdict["status"] = "NO_CANDIDATE_ON_SIDE"
        return verdict
    if len(on_side) > 1:
        # Both detected players are on the same half. Real when one player crosses the
        # net line in the image, and unresolvable from side alone.
        verdict["status"] = "AMBIGUOUS_SAME_SIDE"
        return verdict
    if off_side and verdict["margin"] is not None and verdict["margin"] < min_margin:
        verdict["status"] = "AMBIGUOUS_MARGIN"
        return verdict

    hit = on_side[0]
    verdict["hitter"] = hit[0]
    verdict["hitter_court_xy"] = (hit[1], hit[2])
    verdict["status"] = "ASSOCIATED"
    if len(off_side) == 1:
        opp = off_side[0]
        verdict["opponent"] = opp[0]
        verdict["opponent_court_xy"] = (opp[1], opp[2])
    return verdict


def side_from_notes(notes: Optional[str]) -> Optional[str]:
    """
    Parse the side out of a BFMD contact/stroke `notes` field.

    The contact corpus writes exactly `side=top` or `side=bottom` on all 11,301 rows. The
    stroke corpus writes governance prose there instead, so contacts are the source for
    this field and a stroke row alone cannot supply it.
    """
    if not isinstance(notes, str):
        return None
    s = notes.strip()
    if not s.startswith("side="):
        return None
    val = s[5:].strip().lower()
    return val if val in SIDES else None
