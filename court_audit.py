"""
Court dataset audit — inspection only. Reads the source dataset, writes nothing to it.

Answers, by measurement:
    structure   image/annotation/keypoint counts, classes, resolutions, format
    integrity   corrupt files, missing annotations, out-of-bounds and degenerate points
    visibility  how many of the 4 corners are actually labelled visible per image
    duplicates  exact (file hash), perceptual (dHash), and scene clusters
    ordering    which semantic corner each keypoint index actually holds, derived from
                geometry rather than trusted from the category's name list
    geometry    convexity, self-intersection, area, aspect, side ratios
    diversity   resolution, brightness, contrast, colour, sharpness, court coverage

Writes:
    <out>/court_dataset_audit.json    machine-readable, one record per image
    <out>/court_dataset_audit.md      human-readable summary

Usage:
    python court_audit.py [--data DIR] [--out DIR] [--hash-threshold 24]
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))

# The ordering this project requires. Derived semantically from image geometry:
# "far" = upper in the image (further from camera), "near" = lower.
REQUIRED_ORDER = ["far_left_corner", "far_right_corner",
                  "near_right_corner", "near_left_corner"]
NKP = 4


def dhash(im, size=16):
    g = np.asarray(im.convert("L").resize((size + 1, size)), dtype=np.int16)
    return (g[:, 1:] > g[:, :-1]).flatten()


def semantic_order(pts):
    """
    Which index holds which corner, worked out from the quad itself.

    A court is viewed from behind one baseline, so the two corners with the smaller
    y are the far pair and the two with the larger y are the near pair; within each
    pair the smaller x is the left one. This is independent of whatever the COCO
    category happens to name its keypoints, which is the point — the names are
    metadata and can be wrong, the pixels cannot.

    Returns the list of semantic labels in index order, or None if the split is
    ambiguous (e.g. a degenerate quad where the y-pairs are not separable).
    """
    p = np.asarray(pts, dtype=np.float64)
    order_y = np.argsort(p[:, 1])
    far, near = order_y[:2], order_y[2:]
    # ambiguous when the pairs overlap in y by more than they are separated
    if p[near, 1].min() - p[far, 1].max() <= 0:
        spread = np.ptp(p[:, 1])
        if spread <= 1e-6:
            return None
    fl, fr = (far[0], far[1]) if p[far[0], 0] <= p[far[1], 0] else (far[1], far[0])
    nl, nr = (near[0], near[1]) if p[near[0], 0] <= p[near[1], 0] else (near[1], near[0])
    lab = [None] * NKP
    lab[int(fl)] = "far_left_corner"
    lab[int(fr)] = "far_right_corner"
    lab[int(nr)] = "near_right_corner"
    lab[int(nl)] = "near_left_corner"
    return lab


def quad_metrics(pts, W, H):
    p = np.asarray(pts, dtype=np.float64)
    x, y = p[:, 0], p[:, 1]
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    sides = np.linalg.norm(p - np.roll(p, -1, axis=0), axis=1)
    # cross products of consecutive edges: all same sign <=> convex simple polygon.
    # 2-D np.cross is removed in NumPy 2, so take the z component explicitly.
    e = np.roll(p, -1, axis=0) - p
    e2 = np.roll(e, -1, axis=0)
    cross = e[:, 0] * e2[:, 1] - e[:, 1] * e2[:, 0]
    convex = bool(np.all(cross > 0) or np.all(cross < 0))
    dmin = min(np.linalg.norm(p[i] - p[j])
               for i in range(NKP) for j in range(i + 1, NKP))
    return {
        "area_pct": 100.0 * area / (W * H),
        "width_pct": 100.0 * float(np.ptp(x)) / W,
        "height_pct": 100.0 * float(np.ptp(y)) / H,
        "convex": convex,
        "self_intersecting": not convex,
        "side_ratio": float(sides.max() / max(sides.min(), 1e-6)),
        "min_corner_distance_px": float(dmin),
        "out_of_bounds": int(((x < 0) | (x > W) | (y < 0) | (y > H)).sum()),
    }


def scene_clusters(bits, thr):
    """Union-find over perceptual hashes: one group per visually distinct scene."""
    n = len(bits)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i0 in range(0, n, 256):
        chunk = bits[i0:i0 + 256]
        dist = (chunk[:, None, :] != bits[None, :, :]).sum(2)
        for r in range(chunk.shape[0]):
            for j in np.where(dist[r] <= thr)[0]:
                a, b = find(i0 + r), find(int(j))
                if a != b:
                    parent[b] = a
    roots = [find(i) for i in range(n)]
    canon = {r: k for k, r in enumerate(sorted(set(roots)))}
    return [canon[r] for r in roots], roots


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "court_benchmark"))
    ap.add_argument("--hash-threshold", type=int, default=24,
                    help="bits of 256; <= this counts as the same scene")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    splits = [d for d in ("train", "valid", "test")
              if os.path.isdir(os.path.join(a.data, d))]
    print(f"dataset : {a.data}")
    print(f"splits  : {splits}\n")

    records, cats, problems = [], {}, collections.Counter()
    shipped_counts = collections.Counter()

    for sp in splits:
        jp = os.path.join(a.data, sp, "_annotations.coco.json")
        with open(jp, encoding="utf-8") as f:
            j = json.load(f)
        for c in j["categories"]:
            cats[c["id"]] = c
        by = collections.defaultdict(list)
        for an in j["annotations"]:
            by[an["image_id"]].append(an)
        shipped_counts[sp] = len(j["images"])

        for im in j["images"]:
            path = os.path.join(a.data, sp, im["file_name"])
            rec = {"file_name": im["file_name"], "shipped_split": sp, "path": path,
                   "width": im["width"], "height": im["height"],
                   "n_annotations": len(by.get(im["id"], [])), "issues": []}

            if not os.path.exists(path):
                rec["issues"].append("file_missing"); problems["file_missing"] += 1
                records.append(rec); continue
            try:
                with Image.open(path) as pim:
                    pim.verify()
                with Image.open(path) as pim:
                    arr = np.asarray(pim.convert("RGB"))
                    rec["bits"] = dhash(pim)
                rec["sha1"] = hashlib.sha1(open(path, "rb").read()).hexdigest()
            except Exception as e:  # corrupt / unreadable
                rec["issues"].append(f"corrupt:{type(e).__name__}")
                problems["corrupt"] += 1
                records.append(rec); continue

            if (arr.shape[1], arr.shape[0]) != (im["width"], im["height"]):
                rec["issues"].append("declared_size_mismatch")
                problems["declared_size_mismatch"] += 1

            g = arr.mean(axis=2)
            rec["brightness"] = float(g.mean())
            rec["contrast"] = float(g.std())
            rec["saturation"] = float(np.ptp(arr.astype(np.int16), axis=2).mean())
            lap = (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
                   - 4 * g[1:-1, 1:-1])
            rec["sharpness"] = float(lap.var())
            rec["mean_rgb"] = [float(v) for v in arr.reshape(-1, 3).mean(0)]

            anns = [an for an in by.get(im["id"], []) if an.get("keypoints")]
            if not anns:
                rec["issues"].append("no_court_annotation")
                problems["no_court_annotation"] += 1
                records.append(rec); continue
            if len(anns) > 1:
                rec["issues"].append(f"multiple_courts:{len(anns)}")
                problems["multiple_courts"] += 1
            an = max(anns, key=lambda z: z["bbox"][2] * z["bbox"][3])
            k = np.asarray(an["keypoints"], dtype=np.float64).reshape(-1, 3)
            rec["n_keypoints_raw"] = int(k.shape[0])
            if k.shape[0] != NKP:
                rec["issues"].append(f"keypoint_count:{k.shape[0]}")
                problems["keypoint_count"] += 1
                records.append(rec); continue

            vis = k[:, 2].astype(int)
            rec["visibility_flags"] = vis.tolist()
            rec["n_visible"] = int((vis == 2).sum())
            rec["n_labelled"] = int((vis > 0).sum())
            rec["category_id"] = an["category_id"]
            rec["keypoints"] = k[:, :2].tolist()
            rec["bbox"] = [float(v) for v in an["bbox"]]

            m = quad_metrics(k[:, :2], im["width"], im["height"])
            rec.update(m)
            if m["out_of_bounds"]:
                rec["issues"].append(f"out_of_bounds:{m['out_of_bounds']}")
                problems["out_of_bounds"] += 1
            if m["self_intersecting"]:
                rec["issues"].append("self_intersecting")
                problems["self_intersecting"] += 1
            if m["min_corner_distance_px"] < 5:
                rec["issues"].append("corners_too_close")
                problems["corners_too_close"] += 1
            if m["area_pct"] < 1.0:
                rec["issues"].append("degenerate_area")
                problems["degenerate_area"] += 1

            lab = semantic_order(k[:, :2])
            rec["derived_order"] = lab
            rec["order_matches_required"] = (lab == REQUIRED_ORDER)
            if lab is None:
                rec["issues"].append("order_ambiguous")
                problems["order_ambiguous"] += 1
            records.append(rec)

    # ---- duplicates and scenes ------------------------------------------------
    hashed = [r for r in records if "bits" in r]
    sha = collections.Counter(r["sha1"] for r in hashed)
    exact_dupe_groups = {h: c for h, c in sha.items() if c > 1}
    for r in hashed:
        r["exact_duplicate"] = sha[r["sha1"]] > 1

    bits = np.array([r["bits"] for r in hashed], dtype=np.int8)
    clusters, _ = scene_clusters(bits, a.hash_threshold)
    for r, c in zip(hashed, clusters):
        r["scene"] = int(c)
        # keep the hash so downstream steps can verify split leakage without
        # recomputing it — a leakage check that re-derives its own hashes could
        # silently disagree with the audit that declared the dataset clean
        r["dhash_hex"] = np.packbits(r["bits"].astype(np.uint8)).tobytes().hex()
        r.pop("bits", None)

    # nearest-neighbour perceptual distance, excluding self
    nn = []
    for i0 in range(0, len(bits), 256):
        chunk = bits[i0:i0 + 256]
        d = (chunk[:, None, :] != bits[None, :, :]).sum(2)
        for r in range(chunk.shape[0]):
            d[r, i0 + r] = 999
        nn.extend(d.min(axis=1).tolist())
    for r, v in zip(hashed, nn):
        r["nn_hash_distance"] = int(v)

    # cross-split leakage as shipped
    leak = 0
    idx_by_split = collections.defaultdict(list)
    for i, r in enumerate(hashed):
        idx_by_split[r["shipped_split"]].append(i)
    train_idx = set(idx_by_split.get("train", []))
    for i, r in enumerate(hashed):
        if r["shipped_split"] == "train":
            continue
        d = (bits[i][None, :] != bits[list(train_idx)]).sum(1) if train_idx else np.array([999])
        r["min_distance_to_train"] = int(d.min())
        if r["min_distance_to_train"] <= a.hash_threshold:
            leak += 1
            r["issues"].append("leaks_from_train")

    write_reports(a, records, hashed, cats, problems, shipped_counts,
                  exact_dupe_groups, leak, splits)


def write_reports(a, records, hashed, cats, problems, shipped, exact_dupes, leak, splits):
    out_json = os.path.join(a.out, "court_dataset_audit.json")
    out_md = os.path.join(a.out, "court_dataset_audit.md")

    usable = [r for r in hashed
              if r.get("n_keypoints_raw") == NKP
              and not any(i.startswith(("corrupt", "keypoint_count", "no_court"))
                          for i in r["issues"])]
    total = len(records)

    vis_hist = collections.Counter(r.get("n_visible", -1) for r in usable)
    lab_hist = collections.Counter(
        tuple(r["derived_order"]) if r.get("derived_order") else ("ambiguous",)
        for r in usable)
    scenes = collections.Counter(r["scene"] for r in hashed)

    def pct(n, d=None):
        d = d or total
        return f"{100.0*n/max(d,1):.1f}%"

    def stat(key, src=None):
        v = np.array([r[key] for r in (src or usable) if key in r], dtype=float)
        if not len(v):
            return None
        return {"min": float(v.min()), "p5": float(np.percentile(v, 5)),
                "median": float(np.median(v)), "p95": float(np.percentile(v, 95)),
                "max": float(v.max()), "mean": float(v.mean())}

    res_hist = collections.Counter(f"{r['width']}x{r['height']}" for r in hashed)

    summary = {
        "dataset": a.data,
        "shipped_splits": dict(shipped),
        "total_images": total,
        "readable_images": len(hashed),
        "usable_images": len(usable),
        "invalid_images": total - len(usable),
        "problems": dict(problems),
        "visibility": {f"{k}_visible_corners": v for k, v in sorted(vis_hist.items())},
        "resolutions": dict(res_hist),
        "exact_duplicate_groups": len(exact_dupes),
        "exact_duplicate_images": sum(exact_dupes.values()),
        "perceptual_scenes": len(scenes),
        "scene_sizes": sorted(scenes.values(), reverse=True),
        "shipped_split_leakage_images": leak,
        "corner_ordering": {" / ".join(k): v for k, v in lab_hist.items()},
        "order_matches_required": sum(1 for r in usable
                                      if r.get("order_matches_required")),
        "geometry": {k: stat(k) for k in
                     ("area_pct", "width_pct", "height_pct", "side_ratio",
                      "min_corner_distance_px")},
        "appearance": {k: stat(k) for k in
                       ("brightness", "contrast", "saturation", "sharpness")},
        "required_order": REQUIRED_ORDER,
    }

    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"summary": summary,
                   "images": [{k: v for k, v in r.items() if k != "path"}
                              for r in records]}, f, indent=1)

    L = ["# Court Dataset Audit\n",
         f"`{a.data}`\n",
         "Inspection only — the source dataset was not modified.\n",
         "## 1. Structure\n",
         "| quantity | value |", "|---|---:|",
         f"| total images | {total} |",
         f"| readable images | {len(hashed)} |",
         f"| **usable images** | **{len(usable)}** ({pct(len(usable))}) |",
         f"| invalid / unusable | {total - len(usable)} |",
         f"| annotation format | COCO keypoints |",
         f"| classes | {', '.join(c['name'] for c in cats.values())} |",
         f"| keypoints per court | {NKP} |", ""]

    L += ["Shipped splits:\n", "| split | images |", "|---|---:|"]
    for sp in splits:
        L.append(f"| {sp} | {shipped[sp]} |")
    L += ["", "Category keypoint names as shipped:\n", "```"]
    for c in cats.values():
        L.append(f"{c['id']}: {c['name']}  keypoints={c.get('keypoints')}")
    L += ["```", ""]

    L += ["Resolutions:\n", "| resolution | images |", "|---|---:|"]
    for k, v in res_hist.most_common():
        L.append(f"| {k} | {v} |")
    L.append("")

    L += ["## 2. Corner visibility\n",
          "| visible corners | images | share |", "|---|---:|---:|"]
    for k in sorted(vis_hist, reverse=True):
        L.append(f"| {k} | {vis_hist[k]} | {pct(vis_hist[k], len(usable))} |")
    L.append("")

    L += ["## 3. Integrity problems\n"]
    if problems:
        L += ["| problem | images |", "|---|---:|"]
        for k, v in sorted(problems.items(), key=lambda z: -z[1]):
            L.append(f"| {k} | {v} |")
    else:
        L.append("None found.")
    L.append("")

    L += ["## 4. Duplicates and scenes\n",
          "| measure | value |", "|---|---:|",
          f"| byte-identical duplicate groups | {len(exact_dupes)} |",
          f"| images in a duplicate group | {sum(exact_dupes.values())} |",
          f"| distinct perceptual scenes | **{len(scenes)}** |",
          f"| scene sizes | {sorted(scenes.values(), reverse=True)} |",
          f"| val+test images matching a train image | **{leak}** |", ""]
    nnd = stat("nn_hash_distance", hashed)
    if nnd:
        L += ["Nearest-neighbour perceptual distance (bits of 256; 0 = visually identical):\n",
              "```",
              f"min {nnd['min']:.0f}   p5 {nnd['p5']:.0f}   median {nnd['median']:.0f}   "
              f"p95 {nnd['p95']:.0f}   max {nnd['max']:.0f}",
              "```", ""]

    L += ["## 5. Corner ordering\n",
          f"Required: `{' / '.join(REQUIRED_ORDER)}`\n",
          "Derived from image geometry per annotation, not trusted from the category "
          "metadata:\n",
          "| ordering found (index 0..3) | images |", "|---|---:|"]
    for k, v in lab_hist.most_common():
        L.append(f"| {' / '.join(k)} | {v} |")
    L += ["", f"Matching the required ordering: "
              f"**{summary['order_matches_required']}/{len(usable)}** "
              f"({pct(summary['order_matches_required'], len(usable))})", ""]

    L += ["## 6. Court geometry\n", "| metric | min | p5 | median | p95 | max |",
          "|---|---:|---:|---:|---:|---:|"]
    for k in ("area_pct", "width_pct", "height_pct", "side_ratio",
              "min_corner_distance_px"):
        s = summary["geometry"][k]
        if s:
            L.append(f"| {k} | {s['min']:.2f} | {s['p5']:.2f} | {s['median']:.2f} | "
                     f"{s['p95']:.2f} | {s['max']:.2f} |")
    L.append("")

    L += ["## 7. Appearance diversity\n", "| metric | min | p5 | median | p95 | max |",
          "|---|---:|---:|---:|---:|---:|"]
    for k in ("brightness", "contrast", "saturation", "sharpness"):
        s = summary["appearance"][k]
        if s:
            L.append(f"| {k} | {s['min']:.1f} | {s['p5']:.1f} | {s['median']:.1f} | "
                     f"{s['p95']:.1f} | {s['max']:.1f} |")
    L += ["", "Per scene — this is the diversity that matters, because a scene is one "
              "camera in one venue:\n",
          "| scene | images | resolution | brightness | sharpness | median area% |",
          "|---:|---:|---|---:|---:|---:|"]
    for sc, cnt in scenes.most_common():
        rs = [r for r in hashed if r["scene"] == sc]
        res = collections.Counter(f"{r['width']}x{r['height']}" for r in rs)
        br = float(np.mean([r["brightness"] for r in rs if "brightness" in r]))
        sh = float(np.mean([r["sharpness"] for r in rs if "sharpness" in r]))
        ar = [r["area_pct"] for r in rs if "area_pct" in r]
        area = f"{np.median(ar):.1f}" if ar else "—"
        L.append(f"| {sc} | {cnt} | {res.most_common(1)[0][0]} | {br:.0f} | "
                 f"{sh:.0f} | {area} |")
    L.append("")

    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(L))

    print(f"total {total}  readable {len(hashed)}  usable {len(usable)}")
    print(f"scenes {len(scenes)} sizes {sorted(scenes.values(), reverse=True)}")
    print(f"exact duplicate images {sum(exact_dupes.values())}  "
          f"shipped-split leakage {leak}")
    print(f"ordering matches required: {summary['order_matches_required']}/{len(usable)}")
    print(f"\n-> {out_json}\n-> {out_md}")


if __name__ == "__main__":
    main()
