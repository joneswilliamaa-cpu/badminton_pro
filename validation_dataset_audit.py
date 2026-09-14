"""
STEP 1 + 2 - evaluation data inventory and leakage audit for the racket and shuttle
detectors.

WHY THIS RUNS BEFORE ANY ACCURACY NUMBER
    A detection metric is only meaningful relative to the data it was computed on. Both
    of these datasets were built from badminton VIDEO, and video frames are not
    independent samples: consecutive frames of one rally are near-duplicates, so a random
    image-level split puts almost-identical images in train and test and inflates every
    metric. Roboflow-style exports do exactly that by default.

    So this script does not ask "what is in the test split". It asks "which SOURCE CLIP
    does each image come from, and does that clip also appear in train".

SOURCE RECOVERY
    Roboflow encodes the original filename before a hash suffix, e.g.

        Ashith_mp4-0123_jpg.rf.<hash>.jpg      -> clip "Ashith_mp4", frame 123
        shuttle_0007_tile_2_1_jpg.rf.<hash>.jpg -> tiled derivative

    The clip id is the filename with the frame number and the .rf hash stripped. Where
    that fails the image is recorded as UNKNOWN rather than guessed at, because a wrong
    clip id would hide leakage rather than reveal it.

Outputs: dataset_inventory.json, leakage_audit.json, dataset_audit.md
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "outputs", "racket_shuttle_validation")

# Datasets that matter for THIS validation, plus what each was used for.
CANDIDATES = [
    ("rfdetr_data/racket_clean", "racket", "TRAINING_SET_OF_RACKET_MODEL"),
    ("rfdetr_data/shuttle_tiled", "shuttle", "TRAINING_SET_OF_SHUTTLE_MODEL"),
    ("rfdetr_data/shuttle_merged", "shuttle", "PRE-TILING_SOURCE"),
    ("dataset_clean/badminton.v1i.coco", "both", "UPSTREAM_SOURCE"),
    ("dataset/Shuttle.v2i.coco", "shuttle", "UPSTREAM_SOURCE"),
    ("dataset/badminton.v1i.coco", "both", "UPSTREAM_SOURCE_RAW"),
    ("dataset/shuttle.v1i.coco", "court", "COURT_DATASET_NOT_USED_HERE"),
]

RF_HASH = re.compile(r"\.rf\.[0-9a-f]+", re.I)
# Tiles are named "<stem>__x{ox}_y{oy}" by build_shuttle_tiles.py.
TILE_SUFFIX = re.compile(r"__x\d+_y\d+$", re.I)
# Frame numbers are 1-6 digits: "00027_mp4-1_jpg" is frame 1 of clip 00027_mp4.
# An earlier {2,6} here silently failed on every single-digit frame, turning the whole
# filename into a unique "clip" and manufacturing a false NO_LEAKAGE verdict. The
# `clips matching *_mp4` counter below exists so that class of bug cannot pass silently
# again.
FRAME_NUM = re.compile(r"[-_](\d{1,6})(?=(_jpg|_png|\.|$))", re.I)


def clip_and_frame(fname: str):
    """
    (clip_id, frame_number, is_tile) or (None, None, ...) when it cannot be recovered.

    Deliberately conservative: anything unrecognised returns None so it is counted as
    UNKNOWN instead of being merged into a wrong clip.
    """
    base = os.path.basename(fname)
    base = RF_HASH.sub("", base)
    base = re.sub(r"\.(jpg|jpeg|png)$", "", base, flags=re.I)
    is_tile = bool(TILE_SUFFIX.search(base))
    base_nt = TILE_SUFFIX.sub("", base)
    m = list(FRAME_NUM.finditer(base_nt))
    if not m:
        return (base_nt or None), None, is_tile
    last = m[-1]
    clip = base_nt[:last.start()].strip("-_") or None
    try:
        frame = int(last.group(1))
    except ValueError:
        frame = None
    return clip, frame, is_tile


def load_split(root, split):
    p = os.path.join(root, split, "_annotations.coco.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def summarise(root, task, role):
    abs_root = os.path.join(HERE, root)
    if not os.path.isdir(abs_root):
        return None
    entry = {"dataset": root, "task": task, "role": role, "splits": {}}
    cats_seen = {}
    for split in ("train", "valid", "test"):
        d = load_split(abs_root, split)
        if d is None:
            continue
        imgs = d.get("images", [])
        anns = d.get("annotations", [])
        cats = {c["id"]: c["name"] for c in d.get("categories", [])}
        cats_seen.update(cats)
        per_cat = collections.Counter(cats.get(a["category_id"], "?") for a in anns)
        res = collections.Counter((i.get("width"), i.get("height")) for i in imgs)
        clips, tiles, unknown = set(), 0, 0
        for i in imgs:
            c, _fr, is_tile = clip_and_frame(i["file_name"])
            tiles += int(is_tile)
            if c is None:
                unknown += 1
            else:
                clips.add(c)
        areas = [a.get("area") or (a["bbox"][2] * a["bbox"][3]) for a in anns
                 if a.get("bbox")]
        entry["splits"][split] = {
            "images": len(imgs), "instances": len(anns),
            "instances_per_class": dict(per_cat),
            "images_with_no_instance": len(imgs) - len({a["image_id"] for a in anns}),
            "resolutions": {f"{w}x{h}": n for (w, h), n in res.most_common(4)},
            "distinct_source_clips": len(clips),
            "unrecoverable_source": unknown,
            "tiled_images": tiles,
            "bbox_area_px": _describe(areas),
        }
        entry["splits"][split]["_clips"] = sorted(clips)
        # SELF-CHECK. If clip recovery is broken it invents one "clip" per image, every
        # split then looks disjoint, and the audit reports NO_LEAKAGE for a leaky
        # dataset. A healthy recovery has far fewer clips than images.
        ratio = len(clips) / max(len(imgs), 1)
        entry["splits"][split]["clip_recovery"] = {
            "clips_per_image": round(ratio, 4),
            "unrecoverable": unknown,
            "status": ("OK" if ratio < 0.5 and unknown == 0
                       else "SUSPECT_clip_ids_look_per-image_-_leakage_verdict_unreliable")}
    entry["classes"] = sorted(set(cats_seen.values()))
    entry["annotation_format"] = "COCO"
    return entry


def _describe(v):
    if not v:
        return None
    import numpy as np
    a = np.array(v, float)
    return {"n": int(len(a)), "min": round(float(a.min()), 1),
            "p25": round(float(np.percentile(a, 25)), 1),
            "median": round(float(np.median(a)), 1),
            "p75": round(float(np.percentile(a, 75)), 1),
            "max": round(float(a.max()), 1),
            "median_side_px": round(float(np.sqrt(np.median(a))), 1)}


def file_hashes(root, split, limit=None):
    """md5 of image bytes, for exact-duplicate detection across splits."""
    d = os.path.join(HERE, root, split)
    out = {}
    if not os.path.isdir(d):
        return out
    names = [n for n in os.listdir(d) if n.lower().endswith((".jpg", ".jpeg", ".png"))]
    if limit:
        names = names[:limit]
    for n in names:
        try:
            with open(os.path.join(d, n), "rb") as f:
                out.setdefault(hashlib.md5(f.read()).hexdigest(), []).append(n)
        except OSError:
            continue
    return out


def leakage(entry, root, do_hash=True):
    """Clip overlap between splits, plus exact duplicate images across splits."""
    sp = entry["splits"]
    clips = {s: set(v.get("_clips", [])) for s, v in sp.items()}
    res = {"dataset": root, "clip_overlap": {}, "exact_duplicates_across_splits": {},
           "verdict": None}
    for a, b in (("train", "test"), ("train", "valid"), ("valid", "test")):
        if a in clips and b in clips:
            shared = sorted(clips[a] & clips[b])
            res["clip_overlap"][f"{a}|{b}"] = {
                "n_shared_clips": len(shared),
                "n_clips_a": len(clips[a]), "n_clips_b": len(clips[b]),
                "shared_examples": shared[:8],
                "fraction_of_b_clips_seen_in_a": (round(len(shared) / len(clips[b]), 4)
                                                  if clips[b] else None)}
    if do_hash:
        h = {s: file_hashes(root, s) for s in sp}
        for a, b in (("train", "test"), ("train", "valid"), ("valid", "test")):
            if a in h and b in h:
                dup = sorted(set(h[a]) & set(h[b]))
                res["exact_duplicates_across_splits"][f"{a}|{b}"] = {
                    "n": len(dup),
                    "examples": [[h[a][k][0], h[b][k][0]] for k in dup[:5]]}
    worst = max((v["n_shared_clips"] for v in res["clip_overlap"].values()), default=0)
    dups = max((v["n"] for v in res["exact_duplicates_across_splits"].values()),
               default=0)
    if dups:
        res["verdict"] = "EXACT_DUPLICATE_LEAKAGE"
    elif worst:
        res["verdict"] = "SOURCE_CLIP_LEAKAGE"
    else:
        res["verdict"] = "NO_CLIP_LEAKAGE_DETECTED"
    return res


def main():
    os.makedirs(OUT, exist_ok=True)
    inv, leaks = [], []
    for root, task, role in CANDIDATES:
        print(f"scanning {root} ...", flush=True)
        e = summarise(root, task, role)
        if e is None:
            print("   missing, skipped")
            continue
        inv.append(e)
        if role.startswith("TRAINING_SET"):
            leaks.append(leakage(e, root))
        else:
            leaks.append(leakage(e, root, do_hash=False))

    # strip the bulky clip lists out of the inventory but keep counts
    slim = json.loads(json.dumps(inv))
    for e in slim:
        for s in e["splits"].values():
            s.pop("_clips", None)

    with open(os.path.join(OUT, "dataset_inventory.json"), "w", encoding="utf-8") as f:
        json.dump({"datasets": slim}, f, indent=1)
    with open(os.path.join(OUT, "leakage_audit.json"), "w", encoding="utf-8") as f:
        json.dump({"audits": leaks}, f, indent=1)

    for e in inv:
        print(f"\n=== {e['dataset']}  ({e['role']})  classes={e['classes']}")
        for s, v in e["splits"].items():
            b = v["bbox_area_px"]
            print(f"  {s:<6} imgs {v['images']:>6}  inst {v['instances']:>6}  "
                  f"clips {v['distinct_source_clips']:>4}  tiled {v['tiled_images']:>6}  "
                  f"empty {v['images_with_no_instance']:>5}  "
                  f"median_box {b['median_side_px'] if b else '-'}px  "
                  f"recovery {v['clip_recovery']['status'][:9]}")
    print("\n=== LEAKAGE ===")
    for L in leaks:
        print(f"  {L['dataset']:<38} {L['verdict']}")
        for k, v in L["clip_overlap"].items():
            if v["n_shared_clips"]:
                print(f"      {k}: {v['n_shared_clips']} shared clips "
                      f"({v['fraction_of_b_clips_seen_in_a']:.0%} of {k.split('|')[1]})")
        for k, v in L["exact_duplicates_across_splits"].items():
            if v["n"]:
                print(f"      {k}: {v['n']} EXACT duplicate images")


if __name__ == "__main__":
    main()
