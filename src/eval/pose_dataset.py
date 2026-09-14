"""
The badminton pose ground truth: loading, and an independent audit of it.

NOTHING HERE TRUSTS THE DATASET'S OWN METADATA. Counts are recomputed, the keypoint
order is re-derived from the category declarations rather than assumed, and split
separation is verified from the filenames rather than from `groups.json` alone - a
grouping file is a claim about the data, not evidence.

WHY THE AUDIT IS THIS PARANOID
    Two earlier audits in this project were wrong in ways that looked right. An 8x8
    average hash reported 29 phantom cross-split leaks on static-camera footage because
    every frame of a rally collapses to one hash value. And a clip-id grouping looked
    disjoint while 36 frozen-test frames were pixel duplicates of training frames,
    because two source corpora numbered their clips independently over the same footage.
    So: near-duplicate detection uses a 16x16 dHash to PROPOSE candidates and a pixel
    comparison to DECIDE, and the decision threshold is read off a measured
    distance-vs-MAE table instead of asserted.

THE VISIBILITY LIMITATION, STATED ONCE AND ENFORCED IN CODE
    Every visibility flag in this corpus is v=2. The annotators placed all 17 points
    whether or not the joint was actually visible, so v=1 (occluded) and v=0 (unlabelled)
    never occur. `audit()` verifies that and records it. Consequently nothing downstream
    may report occlusion or visibility accuracy: there is no label to be right or wrong
    about. Localisation accuracy is measurable; visibility is not.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
import sys
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

_HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

ROOT = os.path.join(_HERE, "dataset_clean",
                    "Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco")
SPLITS = ("train", "valid", "test")

# The canonical COCO-17 order, as the REMEDIATED corpus declares it (hyphenated). The
# production component uses underscores; `to_component_names` is the one place the two
# vocabularies meet, and a test pins the mapping so a rename on either side fails loudly
# instead of silently permuting joints.
COCO17_HYPHEN = (
    "nose", "left-eye", "right-eye", "left-ear", "right-ear",
    "left-shoulder", "right-shoulder", "left-elbow", "right-elbow",
    "left-wrist", "right-wrist", "left-hip", "right-hip",
    "left-knee", "right-knee", "left-ankle", "right-ankle",
)
N_KP = 17

# Left/right pairs, by index, for the swap analysis.
LR_PAIRS = ((1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 12), (13, 14), (15, 16))

# Badminton-critical joints: the ones any stroke, footwork or swing analysis depends on.
CRITICAL = (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16)

# COCO OKS per-keypoint constants (Lin et al.). Used unmodified - inventing new sigmas
# would make the AP incomparable to every other pose result in the literature.
OKS_SIGMAS = np.array([
    .026, .025, .025, .035, .035, .079, .079, .072, .072,
    .062, .062, .107, .107, .087, .087, .089, .089], dtype=np.float64)


def to_component_names(hyphen: Tuple[str, ...] = COCO17_HYPHEN) -> Tuple[str, ...]:
    return tuple(n.replace("-", "_") for n in hyphen)


def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(chunk), b""):
            h.update(blk)
    return h.hexdigest()


def dhash(path: str, size: int = 16) -> Optional[np.ndarray]:
    """16x16 difference hash -> 256 bits packed into 32 bytes."""
    img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    small = cv2.resize(img, (size + 1, size), interpolation=cv2.INTER_AREA)
    return np.packbits((small[:, 1:] > small[:, :-1]).flatten())


_POP = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def hamming_min(a: np.ndarray, b: np.ndarray, chunk: int = 256):
    """Min Hamming distance from every row of `a` to any row of `b`, plus the argmin."""
    best = np.full(len(a), 1 << 20, dtype=np.int32)
    arg = np.full(len(a), -1, dtype=np.int64)
    for i in range(0, len(a), chunk):
        blk = a[i:i + chunk]
        d = _POP[np.bitwise_xor(blk[:, None, :], b[None, :, :])].sum(axis=2)
        j = d.argmin(axis=1)
        best[i:i + chunk] = d[np.arange(len(blk)), j]
        arg[i:i + chunk] = j
    return best, arg


def pixel_diff(a_path: str, b_path: str) -> Optional[dict]:
    """
    Decide identity on PIXELS, not on a hash.

    Images in this corpus come at several resolutions, so the smaller is compared against
    the larger resized to match. That is exactly the case a hash-only rule would miss:
    the same frame exported twice at different sizes.
    """
    a = cv2.imread(a_path, cv2.IMREAD_GRAYSCALE)
    b = cv2.imread(b_path, cv2.IMREAD_GRAYSCALE)
    if a is None or b is None:
        return None
    if a.shape != b.shape:
        h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
        a = cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA)
        b = cv2.resize(b, (w, h), interpolation=cv2.INTER_AREA)
    d = np.abs(a.astype(np.int16) - b.astype(np.int16))
    return {"pixel_mae": round(float(d.mean()), 4),
            "share_over_8": round(float((d > 8).mean()), 5),
            "max_abs": int(d.max())}


# ------------------------------------------------------------------------ loading
class PoseSample:
    """One annotated person: its image, its box, and its 17 ground-truth keypoints."""

    __slots__ = ("split", "file_name", "image_id", "ann_id", "clip", "category",
                 "bbox_xywh", "kp", "vis", "img_wh")

    def __init__(self, split, file_name, image_id, ann_id, clip, category,
                 bbox_xywh, kp, vis, img_wh):
        self.split, self.file_name, self.image_id = split, file_name, image_id
        self.ann_id, self.clip, self.category = ann_id, clip, category
        self.bbox_xywh = bbox_xywh
        self.kp = kp                 # (17, 2) float64, SOURCE image pixels
        self.vis = vis               # (17,) int
        self.img_wh = img_wh

    @property
    def bbox_xyxy(self):
        x, y, w, h = self.bbox_xywh
        return [x, y, x + w, y + h]

    @property
    def box_height(self) -> float:
        return float(self.bbox_xywh[3])

    @property
    def area(self) -> float:
        return float(self.bbox_xywh[2] * self.bbox_xywh[3])

    def path(self, root: str = ROOT) -> str:
        return os.path.join(root, self.split, self.file_name)


_RF_SUFFIX = __import__("re").compile(
    r"\.rf\.[0-9a-f]+\.(?:jpg|jpeg|png|webp)$", __import__("re").I)
_FMT_TOKEN = __import__("re").compile(r"(?:_(?:jpg|jpeg|png|webp))+$", __import__("re").I)


def clip_of(file_name: str, groups: Optional[dict] = None) -> str:
    """
    Source clip for one frame.

    Prefers `groups.json`, falling back to parsing the Roboflow filename.

    THE FALLBACK USED TO STRIP ONLY "_jpg.rf.", which left every image exported through
    another format - "_png_png.rf.", "_webp_webp.rf." - with its whole filename as its
    "clip". Those are exactly the files involved in the cross-split duplicates, so the
    bug made the parser blind to the one case it most needed to see. Both the Roboflow
    hash suffix and any trailing format tokens are now removed generically.

    Fixing this does NOT repair the corpus. `groups.json` takes precedence and is itself
    derived from the same filenames, and those filenames differ between duplicate copies
    (typos, re-encodings), so the corpus's own grouping cannot detect this class of leak
    either. Only the pixel comparison can - which is why it exists.
    """
    if groups and file_name in groups:
        return groups[file_name]
    stem = _FMT_TOKEN.sub("", _RF_SUFFIX.sub("", file_name))
    # Roboflow appends a frame index: "..._mp4-0551" -> clip "..._mp4". This also
    # strips a trailing digit run that is NOT a frame index - a date in a screenshot
    # name, say - which OVER-merges. That bias is deliberate: for a leak check,
    # merging two clips that are really distinct can only make the check stricter,
    # while splitting one real clip in two would hide a leak.
    if "-" in stem:
        head, tail = stem.rsplit("-", 1)
        if tail.isdigit():
            return head
    return stem


def load_groups(root: str = ROOT) -> dict:
    p = os.path.join(root, "groups.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f).get("group_of_image", {})


def load_split(split: str, root: str = ROOT) -> Tuple[List[PoseSample], dict]:
    with open(os.path.join(root, split, "_annotations.coco.json"), encoding="utf-8") as f:
        coco = json.load(f)
    groups = load_groups(root)
    imgs = {i["id"]: i for i in coco["images"]}
    cats = {c["id"]: c["name"] for c in coco["categories"]}
    out = []
    for a in coco["annotations"]:
        im = imgs.get(a["image_id"])
        if im is None:
            continue
        flat = a.get("keypoints") or []
        if len(flat) != N_KP * 3:
            continue
        arr = np.asarray(flat, dtype=np.float64).reshape(N_KP, 3)
        out.append(PoseSample(
            split=split, file_name=im["file_name"], image_id=a["image_id"],
            ann_id=a["id"], clip=clip_of(im["file_name"], groups),
            category=cats.get(a["category_id"], "?"),
            bbox_xywh=[float(v) for v in a["bbox"]],
            kp=arr[:, :2].copy(), vis=arr[:, 2].astype(int),
            img_wh=(int(im["width"]), int(im["height"]))))
    return out, coco


# -------------------------------------------------------------------------- audit
def audit(root: str = ROOT, check_images: bool = True,
          near_dup: bool = True) -> dict:
    """
    Every check STEP 1 asks for, recomputed from the files.

    Returns a report; `report["blocking"]` lists anything that must stop the evaluation.
    """
    groups = load_groups(root)
    per_split, samples_by_split = {}, {}
    orders, all_vis = set(), collections.Counter()
    problems = collections.Counter()
    bad_rows: List[dict] = []

    for sp in SPLITS:
        with open(os.path.join(root, sp, "_annotations.coco.json"),
                  encoding="utf-8") as f:
            coco = json.load(f)
        imgs = {i["id"]: i for i in coco["images"]}
        for c in coco["categories"]:
            if c.get("keypoints"):
                orders.add(tuple(c["keypoints"]))

        n_kp_total = n_wrong_len = n_oob = n_nonfinite = 0
        missing_ref = 0
        ann_ids = collections.Counter()
        for a in coco["annotations"]:
            ann_ids[a["id"]] += 1
            im = imgs.get(a["image_id"])
            if im is None:
                missing_ref += 1
                continue
            W, H = im["width"], im["height"]
            flat = a.get("keypoints") or []
            if len(flat) != N_KP * 3:
                n_wrong_len += 1
                bad_rows.append({"split": sp, "ann": a["id"],
                                 "problem": "keypoint_count",
                                 "detail": len(flat) // 3})
                continue
            arr = np.asarray(flat, dtype=np.float64).reshape(N_KP, 3)
            n_kp_total += N_KP
            for v in arr[:, 2]:
                all_vis[int(v)] += 1
            if not np.isfinite(arr).all():
                n_nonfinite += 1
                bad_rows.append({"split": sp, "ann": a["id"],
                                 "problem": "non_finite_keypoint"})
            xy = arr[:, :2]
            if (xy[:, 0] < -1).any() or (xy[:, 0] > W + 1).any() \
               or (xy[:, 1] < -1).any() or (xy[:, 1] > H + 1).any():
                n_oob += 1
                bad_rows.append({"split": sp, "ann": a["id"],
                                 "problem": "keypoint_out_of_image",
                                 "detail": f"{W}x{H}"})
            bx, by, bw, bh = a["bbox"]
            if bw <= 0 or bh <= 0:
                bad_rows.append({"split": sp, "ann": a["id"],
                                 "problem": "degenerate_bbox",
                                 "detail": [bx, by, bw, bh]})
                problems["degenerate_bbox"] += 1

        samples, _ = load_split(sp, root)
        samples_by_split[sp] = samples
        clips = {clip_of(i["file_name"], groups) for i in coco["images"]}
        unmapped = sum(1 for i in coco["images"] if i["file_name"] not in groups)

        corrupt = []
        if check_images:
            for i in coco["images"]:
                p = os.path.join(root, sp, i["file_name"])
                if not os.path.exists(p):
                    corrupt.append(i["file_name"])
                    continue
                img = cv2.imread(p)
                if img is None:
                    corrupt.append(i["file_name"])
                elif (img.shape[1], img.shape[0]) != (i["width"], i["height"]):
                    bad_rows.append({"split": sp, "ann": None,
                                     "problem": "declared_size_mismatch",
                                     "detail": f"json {i['width']}x{i['height']} "
                                               f"actual {img.shape[1]}x{img.shape[0]}"})
                    problems["declared_size_mismatch"] += 1

        per_split[sp] = {
            "images": len(coco["images"]),
            "annotations": len(coco["annotations"]),
            "persons_with_17_keypoints": len(samples),
            "keypoints": n_kp_total,
            "categories": [c["name"] for c in coco["categories"]],
            "source_clips": len(clips),
            "images_unmapped_by_groups_json": unmapped,
            "duplicate_annotation_ids": sum(1 for v in ann_ids.values() if v > 1),
            "annotations_referencing_a_missing_image": missing_ref,
            "annotations_with_wrong_keypoint_count": n_wrong_len,
            "annotations_with_non_finite_keypoints": n_nonfinite,
            "annotations_with_out_of_image_keypoints": n_oob,
            "corrupt_or_unreadable_images": len(corrupt),
        }

    # ---- split separation, computed from the filenames, not taken on trust
    clip_sets = {sp: {s.clip for s in samples_by_split[sp]} for sp in SPLITS}
    overlaps = {f"{a}_vs_{b}": sorted(clip_sets[a] & clip_sets[b])
                for a, b in (("train", "valid"), ("train", "test"), ("valid", "test"))}

    # ---- exact duplicates by file content
    digest = collections.defaultdict(list)
    for sp in SPLITS:
        seen = set()
        for s in samples_by_split[sp]:
            if s.file_name in seen:
                continue
            seen.add(s.file_name)
            digest[sha256_file(s.path(root))].append((sp, s.file_name))
    exact_cross = [v for v in digest.values() if len({sp for sp, _ in v}) > 1]
    exact_within = sum(1 for v in digest.values()
                       if len(v) > 1 and len({sp for sp, _ in v}) == 1)

    # ---- near duplicates: hash proposes, pixels decide
    near = {"method": "16x16 dHash proposes, pixel comparison decides",
            "checked": False}
    if near_dup:
        hashes, names = {}, {}
        for sp in SPLITS:
            hs, ns = [], []
            for fn in sorted({s.file_name for s in samples_by_split[sp]}):
                h = dhash(os.path.join(root, sp, fn))
                if h is not None:
                    hs.append(h)
                    ns.append(fn)
            hashes[sp] = np.array(hs)
            names[sp] = ns
        rows, band = [], collections.defaultdict(list)
        for sp in ("valid", "test"):
            if not len(hashes[sp]) or not len(hashes["train"]):
                continue
            best, arg = hamming_min(hashes[sp], hashes["train"])
            order = np.argsort(best)
            # every close pair, plus a spread of far ones as a control so the
            # distance-to-MAE relationship is visible rather than assumed
            probe = list(order[:120]) + list(order[::max(1, len(order) // 40)])
            for i in sorted(set(int(x) for x in probe)):
                pd = pixel_diff(os.path.join(root, sp, names[sp][i]),
                                os.path.join(root, "train", names["train"][arg[i]]))
                if pd is None:
                    continue
                rec = {"split": sp, "file": names[sp][i],
                       "nearest_train": names["train"][arg[i]],
                       "hamming": int(best[i]), **pd}
                rows.append(rec)
                band[min(int(best[i]) // 4 * 4, 40)].append(pd["pixel_mae"])
        dup = [r for r in rows if r["pixel_mae"] <= 6.0 and r["share_over_8"] <= 0.02]
        near = {
            "method": "16x16 dHash proposes, pixel comparison decides",
            "checked": True,
            "pairs_probed": len(rows),
            "duplicate_rule": "pixel MAE <= 6.0 AND share of pixels differing by "
                              ">8 levels <= 0.02",
            "mae_by_hamming_band": {f"{k}-{k+3}": {
                "n": len(v), "median_mae": round(float(np.median(v)), 3)}
                for k, v in sorted(band.items())},
            "cross_split_duplicates": len(dup),
            "examples": sorted(dup, key=lambda r: r["pixel_mae"])[:10],
        }

    blocking = []
    if len(orders) != 1:
        blocking.append(f"{len(orders)} distinct keypoint orders across categories")
    elif tuple(next(iter(orders))) != COCO17_HYPHEN:
        blocking.append("keypoint order is not canonical COCO-17")
    for k, v in overlaps.items():
        if v:
            blocking.append(f"clip overlap {k}: {v[:5]}")
    if exact_cross:
        blocking.append(f"{len(exact_cross)} exact duplicate images span splits")
    if near.get("cross_split_duplicates"):
        blocking.append(f"{near['cross_split_duplicates']} pixel-level near-duplicates "
                        f"span splits")
    for sp, v in per_split.items():
        for k in ("annotations_referencing_a_missing_image",
                  "annotations_with_wrong_keypoint_count",
                  "annotations_with_non_finite_keypoints",
                  "corrupt_or_unreadable_images", "duplicate_annotation_ids"):
            if v[k]:
                blocking.append(f"{sp}.{k} = {v[k]}")

    total_ann = sum(v["annotations"] for v in per_split.values())
    return {
        "root": os.path.relpath(root, _HERE).replace("\\", "/"),
        "per_split": per_split,
        "totals": {
            "images": sum(v["images"] for v in per_split.values()),
            "annotations": total_ann,
            "persons": sum(v["persons_with_17_keypoints"] for v in per_split.values()),
            "keypoints": sum(v["keypoints"] for v in per_split.values()),
        },
        "keypoint_order": {
            "distinct_orders_across_categories": len(orders),
            "order": list(next(iter(orders))) if orders else None,
            "matches_canonical_coco17": (len(orders) == 1
                                         and tuple(next(iter(orders))) == COCO17_HYPHEN),
        },
        "visibility_flags": {
            "counts": {str(k): int(v) for k, v in sorted(all_vis.items())},
            "all_v2": set(all_vis) == {2},
            "consequence": "v=1 (occluded) and v=0 (unlabelled) never occur, so "
                           "occlusion and visibility correctness CANNOT be measured "
                           "from this corpus. Localisation accuracy can.",
        },
        "split_separation": {
            "clips_per_split": {sp: len(clip_sets[sp]) for sp in SPLITS},
            "clip_overlaps": overlaps,
            "clip_disjoint": all(not v for v in overlaps.values()),
            "grouping_source": "groups.json, with a filename-derived fallback",
        },
        "exact_duplicates": {
            "method": "SHA-256 of the image file",
            "groups_within_one_split": exact_within,
            "groups_spanning_splits": len(exact_cross),
            "examples": exact_cross[:5],
        },
        "near_duplicates": near,
        "annotation_problems": {"counts": dict(problems),
                                "rows": bad_rows[:100],
                                "total_rows": len(bad_rows)},
        "blocking": blocking,
        "usable_for_evaluation": not blocking,
    }
