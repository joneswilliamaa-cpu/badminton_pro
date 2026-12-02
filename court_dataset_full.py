"""
Full-court dataset: canonical definitions and a non-destructive loader.

Source: dataset/shuttle.v1i.coco  (Roboflow project "shuttle" — the name is wrong, the
project contains court annotations and zero shuttle annotations).

This is the FULL-COURT companion to court_dataset.py. The two modules describe different
court extents and MUST NOT be mixed without an explicit conversion; see CONVENTION
CONFLICT below. Everything downstream reads its constants from here so a single
definition cannot drift between scripts. Source COCO files are opened read-only and
never written to.

Three corrections live in this module, all applied at LOAD time.

1. KEYPOINT IDENTITY
   The category stores 25 placeholder names, new-point-1 .. new-point-28 with 15, 18
   and 19 absent — the labeller deleted points and Roboflow kept the gaps. The names
   carry no semantics, so identity was derived from geometry, not from the names:
   the per-keypoint median pixel position over the 422-frame US Open clip (a static
   camera) was fitted to the regulation court, and every point landed on a regulation
   line intersection. TEMPLATE_M records the result and verify_semantics() re-derives
   it on demand.

2. COURT EXTENT — FULL COURT, NOT THE NEAR HALF
   The 24 usable points span BOTH halves: far baseline, far long-service, far
   short-service, net, near short-service, near long-service, near baseline. Fitting a
   6.10 x 13.40 m full-court template puts every point within a few centimetres of its
   regulation line; a 6.10 x 6.70 m near-half template does not fit at all.

       template            y-residual to nearest regulation line (US Open clip)
       6.10 x 13.40 m      median 2.4 cm, max 35 cm
       6.10 x  6.70 m      median 35 cm,  max 1.61 m

   The two templates are NOT related by a scale factor — they place their interior
   lines at different fractions of the court, which is what makes this test decisive
   rather than circular. (Comparing a 13.40 m fit against a uniformly Y-halved copy of
   itself proves nothing: a homography absorbs a uniform axis scale exactly.)

   >>> CONVENTION CONFLICT <<<
   court_dataset.py defines COURT_LENGTH_M = 6.70 and calls the NET pair "far_left" /
   "far_right". In this module "far" means the FAR BASELINE and the net is mid-court at
   y = 6.70. Feeding these keypoints to anything built on court_dataset.py's template
   without conversion reproduces exactly the failure recorded in
   benchmark/court_readiness.md — "the corners mean the full 13.40 m court, every
   distance would come out ~2x wrong". Use near_half_quad() to cross the boundary.

3. DEAD AND SPARSE POINTS
   new-point-26 is labelled in 2.7% of frames and is dropped entirely: it is not a
   regulation intersection and never appears in the US Open clip. The remaining 24 are
   kept, but presence is strongly clip-dependent rather than random — the two Indian
   broadcasts frame tighter and their scoreboard overlays cover the near baseline, so
   the near-court points are legitimately absent there:

       clip                                p4     p5     p7     p8     p9
       YONEX US Open                    99.3%  98.3%  98.3%  97.6%  98.3%
       Lin Dan vs Lee Chong Wei         88.7%  87.8%  86.9%  86.9%  87.8%
       EDWIN JOY Kerala                  0.0%   0.0%  98.7%   0.0%   0.0%
       s Ashith & Amrutha               21.4%   0.1%   0.0%   0.0%   3.1%

   Absent means visibility 0. Any loss MUST be masked on visibility, not fed
   zero-filled targets. Note also that the source uses only visibility flags 0 and 2 —
   flag 1 never occurs — so "occluded" and "out of frame" are indistinguishable.

4. EDGE-CLAMPED CORNERS ARE FALSE LABELS
   Where a court corner falls outside the frame, the labeller dragged it onto the image
   border and left it marked visible rather than marking it absent. The two near
   baseline x doubles sideline points are the usual victims, because the tightly framed
   broadcasts cut them off:

       clip                        near_base_left  near_base_right  far_base_right
       YONEX US Open                        2.0%             0.0%            0.0%
       Lin Dan vs Lee Chong Wei             6.2%            84.5%            0.2%
       s Ashith & Amrutha                  76.2%           100.0%            0.0%
       EDWIN JOY Kerala                   100.0%           100.0%          100.0%

   (share of VISIBLE instances sitting within 3 px of an image border)

   These points miss their true position by 1.5-2.3 m, and they are the ONLY points
   that do — with them removed the same clips fit the regulation court to a few
   centimetres. Training on them teaches the model to pin court corners to the image
   edge, which is verbatim the failure recorded against the previous model in
   benchmark/court_readiness.md: "top edge pinned to the frame edge, right edge cuts
   through mid-court".

   load_split(drop_edge_clamped=True) — the default — sets these to visibility 0. It
   costs a small number of genuinely-near-the-edge points in the well-framed US Open
   clip, which is the cheap side of the trade.

LABEL QUALITY AFTER CORRECTION
   Median per-frame reprojection residual against the regulation court, fitted from the
   frame's own visible points. Measures label self-consistency, not accuracy against an
   independent truth, and the last column is the honest cost of the cleaning.

       clip                      raw    +edge rule   +outliers   pts/frame
       YONEX US Open           4.2 cm      4.2 cm      3.7 cm      24 -> 23
       Lin Dan vs Lee Chong Wei 5.7 cm      5.5 cm      4.5 cm      24 -> 22
       s Ashith & Amrutha      31.0 cm     12.8 cm      5.4 cm      19 -> 13
       EDWIN JOY Kerala        16.8 cm     10.5 cm      5.8 cm      20 -> 14

   The two well-framed clips barely move, which is the check that the cleaning is
   removing real errors and not just shrinking the point set until anything fits.

SHIPPED SPLITS ARE UNUSABLE
   Roboflow split by random frame, so all five clips appear in all three shipped
   splits and val/test frames are temporal neighbours of train frames. loso_folds()
   regroups by source clip instead; see court_split.py for the same argument made
   against the near-half dataset.
"""
from __future__ import annotations

import collections
import json
import os
import re

import numpy as np

# ------------------------------------------------------------------- court geometry
COURT_WIDTH_M = 6.10        # doubles width, sideline to sideline
COURT_LENGTH_M = 13.40      # full court, far baseline to near baseline
SINGLES_INSET_M = (COURT_WIDTH_M - 5.18) / 2      # 0.46
SHORT_SERVICE_FROM_NET_M = 1.98
LONG_SERVICE_FROM_BASELINE_M = 0.76
NET_Y_M = COURT_LENGTH_M / 2                       # 6.70

_X_L_DOUBLES = 0.0
_X_L_SINGLES = SINGLES_INSET_M                     # 0.46
_X_CENTRE = COURT_WIDTH_M / 2                      # 3.05
_X_R_SINGLES = COURT_WIDTH_M - SINGLES_INSET_M     # 5.64
_X_R_DOUBLES = COURT_WIDTH_M                       # 6.10

_Y_FAR_BASE = 0.0
_Y_FAR_LONG = LONG_SERVICE_FROM_BASELINE_M                     # 0.76
_Y_FAR_SHORT = NET_Y_M - SHORT_SERVICE_FROM_NET_M              # 4.72
_Y_NET = NET_Y_M                                               # 6.70
_Y_NEAR_SHORT = NET_Y_M + SHORT_SERVICE_FROM_NET_M             # 8.68
_Y_NEAR_LONG = COURT_LENGTH_M - LONG_SERVICE_FROM_BASELINE_M   # 12.64
_Y_NEAR_BASE = COURT_LENGTH_M                                  # 13.40

# ---------------------------------------------------------------- keypoint identity
# Canonical order: far baseline to near baseline, left to right within each line.
# Origin at the far baseline x left doubles sideline; +X across the court,
# +Y from the far baseline towards the camera.
COURT_KEYPOINT_ORDER = [
    "far_base_left_doubles",   "far_base_left_singles",   "far_base_centre",
    "far_base_right_singles",  "far_base_right_doubles",
    "far_long_left",           "far_long_centre",         "far_long_right",
    "far_short_left",          "far_short_centre",        "far_short_right",
    "net_left",                "net_right",
    "near_short_left",         "near_short_centre",       "near_short_right",
    "near_long_left",          "near_long_centre",        "near_long_right",
    "near_base_left_doubles",  "near_base_left_singles",  "near_base_centre",
    "near_base_right_singles", "near_base_right_doubles",
]
NKP = len(COURT_KEYPOINT_ORDER)

# Canonical court coordinates, metres, in COURT_KEYPOINT_ORDER.
TEMPLATE_M = np.array([
    [_X_L_DOUBLES, _Y_FAR_BASE], [_X_L_SINGLES, _Y_FAR_BASE], [_X_CENTRE, _Y_FAR_BASE],
    [_X_R_SINGLES, _Y_FAR_BASE], [_X_R_DOUBLES, _Y_FAR_BASE],
    [_X_L_SINGLES, _Y_FAR_LONG], [_X_CENTRE, _Y_FAR_LONG], [_X_R_SINGLES, _Y_FAR_LONG],
    [_X_L_SINGLES, _Y_FAR_SHORT], [_X_CENTRE, _Y_FAR_SHORT], [_X_R_SINGLES, _Y_FAR_SHORT],
    [_X_L_SINGLES, _Y_NET], [_X_R_SINGLES, _Y_NET],
    [_X_L_SINGLES, _Y_NEAR_SHORT], [_X_CENTRE, _Y_NEAR_SHORT], [_X_R_SINGLES, _Y_NEAR_SHORT],
    [_X_L_SINGLES, _Y_NEAR_LONG], [_X_CENTRE, _Y_NEAR_LONG], [_X_R_SINGLES, _Y_NEAR_LONG],
    [_X_L_DOUBLES, _Y_NEAR_BASE], [_X_L_SINGLES, _Y_NEAR_BASE], [_X_CENTRE, _Y_NEAR_BASE],
    [_X_R_SINGLES, _Y_NEAR_BASE], [_X_R_DOUBLES, _Y_NEAR_BASE],
], dtype=np.float64)

# Placeholder name in the source category -> canonical name. Derived from geometry,
# not from the names themselves; verify_semantics() re-proves it from the data.
# "new-point-26" is absent: 2.7% presence, not a regulation intersection, dropped.
DATASET_NAME_TO_CANONICAL = {
    "new-point-24": "far_base_left_doubles",   "new-point-1": "far_base_left_singles",
    "new-point-14": "far_base_centre",         "new-point-12": "far_base_right_singles",
    "new-point-27": "far_base_right_doubles",
    "new-point-2": "far_long_left",            "new-point-13": "far_long_centre",
    "new-point-11": "far_long_right",
    "new-point-22": "far_short_left",          "new-point-21": "far_short_centre",
    "new-point-23": "far_short_right",
    "new-point-16": "net_left",                "new-point-17": "net_right",
    "new-point-3": "near_short_left",          "new-point-20": "near_short_centre",
    "new-point-10": "near_short_right",
    "new-point-4": "near_long_left",           "new-point-6": "near_long_centre",
    "new-point-9": "near_long_right",
    "new-point-25": "near_base_left_doubles",  "new-point-5": "near_base_left_singles",
    "new-point-7": "near_base_centre",         "new-point-8": "near_base_right_singles",
    "new-point-28": "near_base_right_doubles",
}
DROPPED_DATASET_NAMES = ("new-point-26",)

_CANONICAL_INDEX = {n: i for i, n in enumerate(COURT_KEYPOINT_ORDER)}

# The four points the net-relative near-half template of court_dataset.py calls
# far_left / far_right / near_right / near_left. Only the near pair exists as a
# labelled point — the net row carries singles-sideline points only — so the net pair
# must be derived. See near_half_quad().
NEAR_HALF_LABELLED = ("near_base_right_doubles", "near_base_left_doubles")

# Horizontal-flip label permutation, derived from TEMPLATE_M rather than written out:
# mirroring the image about x = COURT_WIDTH_M / 2 maps each point onto the one at
# (COURT_WIDTH_M - x, y). Every row of this schema is left-right symmetric, so the map
# is a clean involution over all 24 points and the flip is a legal augmentation.
def _hflip_perm():
    perm = []
    for x, y in TEMPLATE_M:
        mirror = np.array([COURT_WIDTH_M - x, y])
        d = np.linalg.norm(TEMPLATE_M - mirror, axis=1)
        j = int(np.argmin(d))
        if d[j] > 1e-6:
            raise ValueError(f"template is not left-right symmetric at ({x}, {y})")
        perm.append(j)
    return perm


HFLIP_PERM = _hflip_perm()

FILE_RE = re.compile(r"^(?P<clip>.+)_mp4-(?P<frame>\d+)_jpg\.rf\.[0-9a-f]+\.\w+$", re.I)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "dataset", "shuttle.v1i.coco")

# Clips with too few frames to be a fold. The Singapore Open clip ships 7 frames total
# across all three splits and none of them carry a usable keypoint set.
MIN_FRAMES_PER_CLIP = 50


def source_of(file_name):
    """Source clip key: everything before the _mp4-<frame> marker."""
    m = FILE_RE.match(file_name)
    return m.group("clip") if m else "UNKNOWN"


def frame_of(file_name):
    m = FILE_RE.match(file_name)
    return int(m.group("frame")) if m else -1


def _permutation(category):
    """source keypoint index -> canonical index, or None for dropped points."""
    names = category["keypoints"]
    unknown = [n for n in names
               if n not in DATASET_NAME_TO_CANONICAL and n not in DROPPED_DATASET_NAMES]
    if unknown:
        raise ValueError(f"unrecognised keypoint names in source category: {unknown}")
    return [_CANONICAL_INDEX.get(DATASET_NAME_TO_CANONICAL.get(n)) if
            n in DATASET_NAME_TO_CANONICAL else None for n in names]


EDGE_TOL_PX = 3.0


def load_split(data_dir=DATA_DIR, splits=("train", "valid", "test"),
               drop_edge_clamped=True, edge_tol=EDGE_TOL_PX):
    """
    Read every annotation read-only and return records in CANONICAL keypoint order.

    The shipped split is recorded but carries no meaning — see the module docstring.
    Group with source, split with loso_folds().

    drop_edge_clamped demotes keypoints sitting within `edge_tol` px of an image border
    to visibility 0; correction 4 in the module docstring is the evidence for why that
    is the right default. Pass False to see the source labels untouched.

    Each record:
        file_name, path, shipped_split, width, height,
        keypoints  (24,2) float, canonical order, (0,0) where not visible
        visibility (24,)  int,   canonical order, 0 or 2 only
        n_edge_clamped   int, keypoints demoted by the edge rule
        bbox       (4,)   float, COCO xywh court box
        source, frame
    """
    records = []
    for sp in splits:
        jp = os.path.join(data_dir, sp, "_annotations.coco.json")
        if not os.path.exists(jp):
            continue
        with open(jp, encoding="utf-8") as f:
            j = json.load(f)
        cats = {c["id"]: c for c in j["categories"] if c.get("keypoints")}
        if not cats:
            continue
        perms = {cid: _permutation(c) for cid, c in cats.items()}
        by = collections.defaultdict(list)
        for an in j["annotations"]:
            if an.get("keypoints") and an["category_id"] in perms:
                by[an["image_id"]].append(an)
        for im in j["images"]:
            anns = by.get(im["id"], [])
            if not anns:
                continue
            # largest box is the full court rather than a partial duplicate
            an = max(anns, key=lambda z: z["bbox"][2] * z["bbox"][3])
            src = np.asarray(an["keypoints"], dtype=np.float64).reshape(-1, 3)
            perm = perms[an["category_id"]]
            if src.shape[0] != len(perm) or not np.all(np.isfinite(src)):
                continue
            kp = np.zeros((NKP, 2), dtype=np.float64)
            vis = np.zeros(NKP, dtype=int)
            for si, ci in enumerate(perm):
                if ci is None:
                    continue
                kp[ci] = src[si, :2]
                vis[ci] = int(src[si, 2])
            n_clamped = 0
            if drop_edge_clamped:
                W, H = float(im["width"]), float(im["height"])
                on_edge = ((kp[:, 0] <= edge_tol) | (kp[:, 0] >= W - edge_tol) |
                           (kp[:, 1] <= edge_tol) | (kp[:, 1] >= H - edge_tol))
                clamped = on_edge & (vis > 0)
                n_clamped = int(clamped.sum())
                vis[clamped] = 0
            kp[vis == 0] = 0.0
            records.append({
                "n_edge_clamped": n_clamped,
                "file_name": im["file_name"],
                "path": os.path.join(data_dir, sp, im["file_name"]),
                "shipped_split": sp,
                "width": int(im["width"]), "height": int(im["height"]),
                "keypoints": kp,
                "visibility": vis,
                "bbox": np.asarray(an["bbox"], dtype=np.float64),
                "n_annotations": len(anns),
                "source": source_of(im["file_name"]),
                "frame": frame_of(im["file_name"]),
            })
    return records


def usable_sources(records, min_frames=MIN_FRAMES_PER_CLIP):
    """Source clips with enough frames to act as a fold, largest first."""
    c = collections.Counter(r["source"] for r in records)
    return [s for s, n in c.most_common() if n >= min_frames and s != "UNKNOWN"]


def loso_folds(records, min_frames=MIN_FRAMES_PER_CLIP, val_frac=0.2, gap=15):
    """
    Leave-One-Source-Out folds. One fold per usable clip: that clip is the test set and
    is never seen in training.

    Validation is carved from the training clips as a temporal tail with a dropped
    buffer of `gap` frames, so checkpoint selection never reads a frame adjacent to a
    training frame. The held-out clip is the only generalisation number.

    Returns a list of dicts: {test_source, train, valid, test} of file_name lists.
    """
    sources = usable_sources(records, min_frames)
    by_source = collections.defaultdict(list)
    for r in records:
        by_source[r["source"]].append(r)
    for rs in by_source.values():
        rs.sort(key=lambda r: r["frame"])

    folds = []
    for held in sources:
        train, valid = [], []
        for s in sources:
            if s == held:
                continue
            rs = by_source[s]
            cut = int(round(len(rs) * (1.0 - val_frac)))
            train.extend(rs[:max(0, cut - gap)])
            valid.extend(rs[cut:])
        folds.append({
            "test_source": held,
            "train": [r["file_name"] for r in train],
            "valid": [r["file_name"] for r in valid],
            "test": [r["file_name"] for r in by_source[held]],
        })
    return folds


def all_clips_split(records, min_frames=MIN_FRAMES_PER_CLIP, val_frac=0.2, gap=15):
    """
    Every usable clip in ONE training set — the production model, not a measurement.

    Validation is a temporal tail of each clip with a dropped buffer of `gap` frames, so
    checkpoint selection never reads a frame adjacent to a training frame. That is the
    only thing this split protects against.

    It CANNOT produce a generalisation number. Every clip is in training, so validation
    measures memorisation of cameras the model has already seen. Use loso_folds() for
    the honest estimate and this for the model you actually ship: train on everything
    once the LOSO folds have told you what the architecture is worth.

    Returns {test_source: None, train, valid, test: []} with the same shape as a fold.
    """
    sources = usable_sources(records, min_frames)
    by_source = collections.defaultdict(list)
    for r in records:
        if r["source"] in sources:
            by_source[r["source"]].append(r)
    for rs in by_source.values():
        rs.sort(key=lambda r: r["frame"])

    train, valid = [], []
    for rs in by_source.values():
        cut = int(round(len(rs) * (1.0 - val_frac)))
        train.extend(rs[:max(0, cut - gap)])
        valid.extend(rs[cut:])
    return {
        "test_source": None,
        "sources": sources,
        "train": [r["file_name"] for r in train],
        "valid": [r["file_name"] for r in valid],
        "test": [],
    }


def check_leakage(fold, records):
    """No source clip may appear on both sides of a fold boundary. Returns offenders."""
    src = {r["file_name"]: r["source"] for r in records}
    tr = {src[f] for f in fold["train"]} | {src[f] for f in fold["valid"]}
    te = {src[f] for f in fold["test"]}
    return sorted(tr & te)


def flag_geometric_outliers(records, max_residual_m=0.30, min_points=10):
    """
    Demote keypoints that cannot lie on a regulation court, IN PLACE.

    The edge rule in load_split() catches corners dragged onto the image border, but
    not corners dragged onto some other obstruction — about 100 Ashith frames park
    near_base_left_doubles on the edge of the scoreboard overlay instead, still 2.2 m
    from its true position. This catches those: fit a RANSAC homography per frame and
    demote any point further than max_residual_m from where the fit puts it.

    The prior is the regulation court, which is model-free and independent of anything
    learned, so this is label cleaning rather than fitting. It is nonetheless OPT-IN and
    not applied by load_split(), because it rewrites visibility using a fit over the
    very points it is judging: run it deliberately, and keep max_residual_m well above
    the 4-6 cm noise floor of the well-framed clips so it only removes gross errors.

    Returns the number of keypoints demoted.
    """
    import cv2

    demoted = 0
    for r in records:
        vis = r["visibility"] > 0
        if vis.sum() < min_points:
            continue
        src = r["keypoints"][vis].astype(np.float64)
        dst = TEMPLATE_M[vis].astype(np.float64)
        H, _ = cv2.findHomography(src, dst, cv2.RANSAC, max_residual_m / 2.0)
        if H is None:
            continue
        proj = cv2.perspectiveTransform(src.reshape(-1, 1, 2), H).reshape(-1, 2)
        bad = np.linalg.norm(proj - dst, axis=1) > max_residual_m
        if not bad.any():
            continue
        idx = np.flatnonzero(vis)[bad]
        r["visibility"][idx] = 0
        r["keypoints"][idx] = 0.0
        demoted += len(idx)
    return demoted


def homography_from(record, min_points=6):
    """
    Image -> court metres homography for one record, from its visible keypoints.

    Returns (H, n_points, residual_m) or (None, n, None) when under-determined.
    residual_m is the median reprojection error in metres, which is the honest
    per-frame quality signal: it is computed over the same points that fitted H, so it
    measures label self-consistency, not accuracy against an independent truth.
    """
    import cv2

    vis = record["visibility"] > 0
    n = int(vis.sum())
    if n < min_points:
        return None, n, None
    src = record["keypoints"][vis].astype(np.float64)
    dst = TEMPLATE_M[vis].astype(np.float64)
    H, _ = cv2.findHomography(src, dst, 0)
    if H is None:
        return None, n, None
    proj = cv2.perspectiveTransform(src.reshape(-1, 1, 2), H).reshape(-1, 2)
    return H, n, float(np.median(np.linalg.norm(proj - dst, axis=1)))


def near_half_quad(record):
    """
    The near-half quad in court_dataset.py's convention and order —
    [far_left, far_right, near_right, near_left] where "far" means the NET.

    The near pair is labelled directly (near baseline x doubles sidelines). The net
    pair is NOT labelled — the net row of this dataset carries singles-sideline points
    only — so it is derived by projecting the net x doubles-sideline intersection
    through the frame's own homography.

    Returns (4,2) image pixels, or None when the homography is under-determined.
    Derived, not annotated: treat it as a convenience bridge, not ground truth.
    """
    import cv2

    H, _, _ = homography_from(record)
    if H is None:
        return None
    Hinv = np.linalg.inv(H)
    court = np.array([
        [_X_L_DOUBLES, _Y_NET], [_X_R_DOUBLES, _Y_NET],
        [_X_R_DOUBLES, _Y_NEAR_BASE], [_X_L_DOUBLES, _Y_NEAR_BASE],
    ], dtype=np.float64)
    return cv2.perspectiveTransform(court.reshape(-1, 1, 2), Hinv).reshape(-1, 2)


def canonical_lines_m():
    """Every regulation line of the full court, in court metres.

    The near-half module can only draw the half it was labelled on; this covers both
    halves, which is what makes a full-court overlay checkable by eye — a wrong court
    shows up as lines that miss the paint on the far side too, not just the near side.
    """
    W, L = COURT_WIDTH_M, COURT_LENGTH_M
    s = SINGLES_INSET_M
    return [
        ([0, _Y_FAR_BASE], [W, _Y_FAR_BASE]),           # far baseline
        ([0, _Y_NEAR_BASE], [W, _Y_NEAR_BASE]),         # near baseline
        ([0, _Y_NET], [W, _Y_NET]),                     # net
        ([0, 0], [0, L]), ([W, 0], [W, L]),             # doubles sidelines
        ([s, 0], [s, L]), ([W - s, 0], [W - s, L]),     # singles sidelines
        ([0, _Y_FAR_LONG], [W, _Y_FAR_LONG]),           # far doubles long service
        ([0, _Y_NEAR_LONG], [W, _Y_NEAR_LONG]),         # near doubles long service
        ([0, _Y_FAR_SHORT], [W, _Y_FAR_SHORT]),         # far short service
        ([0, _Y_NEAR_SHORT], [W, _Y_NEAR_SHORT]),       # near short service
        ([W / 2, _Y_FAR_BASE], [W / 2, _Y_FAR_SHORT]),  # far centre line
        ([W / 2, _Y_NEAR_SHORT], [W / 2, _Y_NEAR_BASE]),  # near centre line
    ]


def court_fit_residual(points_px, mask=None, min_points=6):
    """
    How well a predicted point set agrees with a regulation badminton court.

    This is the capability the four-corner model structurally cannot have. Any four
    points form a plausible quadrilateral, so a four-corner prediction carries no
    internal evidence about whether it landed on a court — which is how the previous
    model came to draw a court across a football pitch and pass its geometry gate
    (benchmark/court_readiness.md). Twenty-four points are massively over-determined
    against an 8-DOF homography: they can only agree to a few centimetres if they really
    are lying on the intersections of a regulation court.

    Returns (residual_m, n_points). residual_m is the median reprojection error in
    metres, or None when under-determined. Compare against the label noise floor
    measured on real clips, 4-6 cm, and reject well above it.
    """
    res, n, _H = court_fit(points_px, mask, min_points)
    return res, n


def court_fit(points_px, mask=None, min_points=6):
    """
    The fit behind `court_fit_residual`, with the homography it measured.

    Returns (residual_m, n_points, H_img_to_court). residual_m and H are None when the point set
    is under-determined or the fit fails. A caller that PUBLISHES a homography must publish this
    one: the residual describes exactly this fit and no other (see
    player_tracking/court_mapper.py:CourtMapper.infer_batch).
    """
    import cv2

    p = np.asarray(points_px, dtype=np.float64)
    m = np.ones(len(p), bool) if mask is None else np.asarray(mask, bool)
    n = int(m.sum())
    if n < min_points:
        return None, n, None
    src = p[m]
    dst = TEMPLATE_M[m]
    H, _ = cv2.findHomography(src, dst, cv2.RANSAC, 0.25)
    if H is None:
        return None, n, None
    proj = cv2.perspectiveTransform(src.reshape(-1, 1, 2), H).reshape(-1, 2)
    return float(np.median(np.linalg.norm(proj - dst, axis=1))), n, H


def verify_semantics(records, source=None, min_frames=50):
    """
    Re-derive the keypoint identities from the data and check TEMPLATE_M.

    Takes the per-keypoint median pixel position over a static-camera clip, fits it to
    TEMPLATE_M, and reports the residual per keypoint in centimetres. This is the
    evidence behind correction 1 in the module docstring; it re-runs on demand so the
    mapping cannot silently rot.

    Returns {source: {keypoint_name: residual_cm}}.
    """
    import cv2

    by_source = collections.defaultdict(list)
    for r in records:
        by_source[r["source"]].append(r)
    out = {}
    for s, rs in by_source.items():
        if source is not None and s != source:
            continue
        if len(rs) < min_frames:
            continue
        acc = collections.defaultdict(list)
        for r in rs:
            for i in np.flatnonzero(r["visibility"] > 0):
                acc[int(i)].append(r["keypoints"][i])
        idx = sorted(i for i, v in acc.items() if len(v) >= max(5, 0.3 * len(rs)))
        if len(idx) < 6:
            continue
        med = np.array([np.median(np.asarray(acc[i]), axis=0) for i in idx])
        dst = TEMPLATE_M[idx]
        H, _ = cv2.findHomography(med, dst, 0)
        if H is None:
            continue
        proj = cv2.perspectiveTransform(med.reshape(-1, 1, 2), H).reshape(-1, 2)
        err = np.linalg.norm(proj - dst, axis=1) * 100.0
        out[s] = {COURT_KEYPOINT_ORDER[i]: float(e) for i, e in zip(idx, err)}
    return out


if __name__ == "__main__":
    recs = load_split()
    print(f"records: {len(recs)}")
    counts = collections.Counter(r["source"] for r in recs)
    print(f"source clips: {len(counts)}  usable (>= {MIN_FRAMES_PER_CLIP} frames): "
          f"{len(usable_sources(recs))}")
    for s, n in counts.most_common():
        mark = "  " if n >= MIN_FRAMES_PER_CLIP else " (dropped)"
        print(f"  {n:5d}  {s[:60]}{mark}")

    vis = np.array([r["visibility"] > 0 for r in recs])
    print(f"\nvisible keypoints per frame: median {int(np.median(vis.sum(1)))} of {NKP}")

    print("\nsemantic check — median reprojection residual per clip (cm):")
    for s, d in verify_semantics(recs).items():
        e = np.array(list(d.values()))
        print(f"  {np.median(e):6.1f}  (max {e.max():6.1f}, {len(d)} pts)  {s[:52]}")

    print("\nLOSO folds:")
    for f in loso_folds(recs):
        bad = check_leakage(f, recs)
        print(f"  test on {f['test_source'][:44]:<44} "
              f"train {len(f['train']):5d}  valid {len(f['valid']):4d}  "
              f"test {len(f['test']):4d}  leakage {bad if bad else 'none'}")
