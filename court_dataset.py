"""
Court dataset: canonical definitions and a non-destructive loader.

Everything downstream — training, evaluation, homography, visualisation — reads its
constants from here so a single definition cannot drift between scripts.

Two corrections live in this module, both applied at LOAD time. The source COCO files
are opened read-only and never written to.

1. KEYPOINT ORDER
   The dataset stores  [far_left, near_left, near_right, far_right].
   The canonical order is [far_left, far_right, near_right, near_left].
   So indices 1 and 3 swap:  dataset 0->0, 1->3, 2->2, 3->1.
   Verified by deriving each annotation's semantics from image geometry rather than
   trusting the category's keypoint names, which are the placeholders new-point-0..3.

2. COURT EXTENT
   The four points are the NEAR HALF-COURT: the far pair sits on the NET, not on a far
   baseline. Fitting a 6.10 x 6.70 m template projects the regulation sidelines,
   singles sidelines, short service line, centre line and long service line onto the
   painted lines on both source clips; a 13.40 m template does not. Using 13.40 would
   double every real-world distance.
"""
from __future__ import annotations

import collections
import json
import os
import re

import numpy as np

# ---------------------------------------------------------------- keypoint identity
COURT_KEYPOINT_ORDER = [
    "far_left",
    "far_right",
    "near_right",
    "near_left",
]
NKP = len(COURT_KEYPOINT_ORDER)

# dataset index -> canonical index
DATASET_TO_CANONICAL = {0: 0, 1: 3, 2: 2, 3: 1}
# canonical index -> dataset index, i.e. take dataset[PERMUTATION[c]] for canonical c
PERMUTATION = [0, 3, 2, 1]

DATASET_ORDER = ["far_left", "near_left", "near_right", "far_right"]

# ------------------------------------------------------------------- court geometry
COURT_WIDTH_M = 6.10      # doubles width, sideline to sideline
COURT_LENGTH_M = 6.70     # net to near baseline = half of the 13.40 m full court
SINGLES_INSET_M = (COURT_WIDTH_M - 5.18) / 2   # 0.46
SHORT_SERVICE_FROM_NET_M = 1.98
LONG_SERVICE_FROM_BASELINE_M = 0.76

# Canonical court coordinates of the four keypoints, in COURT_KEYPOINT_ORDER.
# Origin at net x left sideline; +X across the court, +Y from net towards the camera.
TEMPLATE_M = np.array([
    [0.0,           0.0],             # far_left   = net   x left sideline
    [COURT_WIDTH_M, 0.0],             # far_right  = net   x right sideline
    [COURT_WIDTH_M, COURT_LENGTH_M],  # near_right = baseline x right sideline
    [0.0,           COURT_LENGTH_M],  # near_left  = baseline x left sideline
], dtype=np.float64)

FRAME_RE = re.compile(r"^frame(\d+)-([A-Za-z]+)")


def source_of(file_name):
    """Source clip key. frameNNN-<TAG>_... -> TAG. Verified in the audit: no perceptual
    scene straddles two tags, so the tag is a sound grouping unit."""
    m = FRAME_RE.match(file_name)
    return m.group(2).upper() if m else "UNKNOWN"


def frame_of(file_name):
    m = FRAME_RE.match(file_name)
    return int(m.group(1)) if m else -1


def remap(keypoints_xy):
    """dataset order -> canonical order. Accepts (4,2) or (4,3); returns the same shape."""
    k = np.asarray(keypoints_xy)
    if k.shape[0] != NKP:
        raise ValueError(f"expected {NKP} keypoints, got {k.shape[0]}")
    return k[PERMUTATION]


def canonical_lines_m():
    """Regulation lines that lie inside the near half-court, in court metres."""
    W, L = COURT_WIDTH_M, COURT_LENGTH_M
    s = SINGLES_INSET_M
    return [
        ([0, 0], [W, 0]),                                    # net
        ([0, L], [W, L]),                                    # near baseline
        ([0, 0], [0, L]), ([W, 0], [W, L]),                  # doubles sidelines
        ([s, 0], [s, L]), ([W - s, 0], [W - s, L]),          # singles sidelines
        ([0, SHORT_SERVICE_FROM_NET_M], [W, SHORT_SERVICE_FROM_NET_M]),
        ([0, L - LONG_SERVICE_FROM_BASELINE_M],
         [W, L - LONG_SERVICE_FROM_BASELINE_M]),             # doubles long service
        ([W / 2, SHORT_SERVICE_FROM_NET_M], [W / 2, L]),     # centre line
    ]


def derive_semantics(pts_xy):
    """
    Which semantic corner each row of pts_xy holds, worked out from the quad itself.

    The court is viewed from behind the near baseline, so the two rows with smaller y
    are the far (net) pair and the two with larger y are the near pair; within each
    pair the smaller x is the left one. Independent of any stored metadata.

    Returns a list of labels in row order, or None when the y-pairs are inseparable.
    """
    p = np.asarray(pts_xy, dtype=np.float64)
    if p.shape != (NKP, 2) or not np.all(np.isfinite(p)):
        return None
    oy = np.argsort(p[:, 1])
    far, near = oy[:2], oy[2:]
    if np.ptp(p[:, 1]) <= 1e-6:
        return None
    fl, fr = (far[0], far[1]) if p[far[0], 0] <= p[far[1], 0] else (far[1], far[0])
    nl, nr = (near[0], near[1]) if p[near[0], 0] <= p[near[1], 0] else (near[1], near[0])
    lab = [None] * NKP
    lab[int(fl)], lab[int(fr)] = "far_left", "far_right"
    lab[int(nr)], lab[int(nl)] = "near_right", "near_left"
    return lab


def load_split(data_dir, splits=("train", "valid", "test")):
    """
    Read every annotation from the source COCO files, read-only, and return records
    already in CANONICAL keypoint order.

    Each record:
        file_name, path, shipped_split, width, height,
        keypoints_canonical  (4,2) float
        keypoints_dataset    (4,2) float, as stored, for audit trails
        visibility           (4,) int, canonical order
        source, frame
    """
    records = []
    for sp in splits:
        jp = os.path.join(data_dir, sp, "_annotations.coco.json")
        if not os.path.exists(jp):
            continue
        with open(jp, encoding="utf-8") as f:
            j = json.load(f)
        by = collections.defaultdict(list)
        for an in j["annotations"]:
            if an.get("keypoints"):
                by[an["image_id"]].append(an)
        for im in j["images"]:
            anns = by.get(im["id"], [])
            if not anns:
                continue
            # two images carry several court annotations; take the largest box, which
            # is the full court rather than a partial duplicate
            an = max(anns, key=lambda z: z["bbox"][2] * z["bbox"][3])
            k = np.asarray(an["keypoints"], dtype=np.float64).reshape(-1, 3)
            if k.shape[0] != NKP or not np.all(np.isfinite(k)):
                continue
            kd = k[:, :2]
            records.append({
                "file_name": im["file_name"],
                "path": os.path.join(data_dir, sp, im["file_name"]),
                "shipped_split": sp,
                "width": int(im["width"]), "height": int(im["height"]),
                "keypoints_dataset": kd,
                "keypoints_canonical": remap(kd),
                "visibility": remap(k[:, 2:3]).ravel().astype(int),
                "n_annotations": len(anns),
                "source": source_of(im["file_name"]),
                "frame": frame_of(im["file_name"]),
            })
    return records


def order_is_canonical(pts_canonical):
    """After remapping, does the quad's geometry agree with COURT_KEYPOINT_ORDER?"""
    lab = derive_semantics(pts_canonical)
    return lab == COURT_KEYPOINT_ORDER, lab
