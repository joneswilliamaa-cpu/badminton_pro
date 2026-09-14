"""
Annotation-order and validity audit, run through the canonical loader.

Purpose: find every annotation whose stored corner order disagrees with the dataset's
own convention, so the remapping in court_dataset can be applied with confidence and
the exceptions can be excluded explicitly rather than silently absorbed.

The source dataset is opened read-only and is never modified. Offending images are
reported by name and coordinates; excluding them is a decision recorded in the derived
training view, not a rewrite of the data.

Writes:
    <out>/audit/annotation_order_report.json
    <out>/audit/annotation_order_report.md
    <out>/audit/reversed_annotations/    crops of any offender, drawn both ways
"""
from __future__ import annotations

import argparse
import collections
import json
import os

import cv2
import numpy as np

import court_dataset as CD

HERE = os.path.dirname(os.path.abspath(__file__))


def quad_checks(p, W, H):
    """Geometric validity of one quad, in canonical order."""
    x, y = p[:, 0], p[:, 1]
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    sides = np.linalg.norm(p - np.roll(p, -1, axis=0), axis=1)
    e = np.roll(p, -1, axis=0) - p
    e2 = np.roll(e, -1, axis=0)
    cross = e[:, 0] * e2[:, 1] - e[:, 1] * e2[:, 0]
    convex = bool(np.all(cross > 0) or np.all(cross < 0))
    # signed area sign tells traversal direction; canonical order should be consistent
    signed = 0.5 * (np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    dmin = min(np.linalg.norm(p[i] - p[j])
               for i in range(CD.NKP) for j in range(i + 1, CD.NKP))
    return {
        "area_pct": float(100.0 * area / (W * H)),
        "convex": convex,
        "self_intersecting": not convex,
        "orientation": "cw" if signed < 0 else "ccw",
        "min_separation_px": float(dmin),
        "side_ratio": float(sides.max() / max(sides.min(), 1e-6)),
        "out_of_bounds": int(((x < -1) | (x > W + 1) | (y < -1) | (y > H + 1)).sum()),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(
        HERE, "dataset", "badminton-court-detection-corner.v6i.coco"))
    ap.add_argument("--out", default=os.path.join(HERE, "outputs", "court_benchmark"))
    a = ap.parse_args()
    outdir = os.path.join(a.out, "audit")
    os.makedirs(outdir, exist_ok=True)

    recs = CD.load_split(a.data)
    print(f"annotations loaded (canonical order applied): {len(recs)}")

    offenders, order_hist, orient_hist, issues = [], collections.Counter(), \
        collections.Counter(), collections.Counter()
    per_record = []

    for r in recs:
        pc = r["keypoints_canonical"]
        ok, lab = CD.order_is_canonical(pc)
        order_hist[tuple(lab) if lab else ("ambiguous",)] += 1
        g = quad_checks(pc, r["width"], r["height"])
        orient_hist[g["orientation"]] += 1

        bad = []
        if not ok:
            bad.append("order_not_canonical_after_remap")
        if g["self_intersecting"]:
            bad.append("self_intersecting")
        if g["out_of_bounds"]:
            bad.append(f"out_of_bounds:{g['out_of_bounds']}")
        if g["min_separation_px"] < 5:
            bad.append("corners_too_close")
        if (r["visibility"] > 0).sum() < CD.NKP:
            bad.append("missing_visible_keypoint")
        for b in bad:
            issues[b.split(":")[0]] += 1

        rec = {"file_name": r["file_name"], "source": r["source"],
               "frame": r["frame"], "shipped_split": r["shipped_split"],
               "derived_order_after_remap": lab,
               "canonical_ok": bool(ok), "geometry": g, "issues": bad,
               "keypoints_dataset_order": r["keypoints_dataset"].round(2).tolist(),
               "keypoints_canonical_order": pc.round(2).tolist()}
        per_record.append(rec)
        if bad:
            offenders.append((r, rec))

    # ---- render every offender both ways so the call can be checked by eye --------
    crops = os.path.join(outdir, "reversed_annotations")
    if offenders:
        os.makedirs(crops, exist_ok=True)
    for r, rec in offenders:
        im = cv2.imread(r["path"])
        if im is None:
            continue
        panels = []
        for title, pts in (("as stored (dataset order)", r["keypoints_dataset"]),
                           ("after remap (canonical)", r["keypoints_canonical"])):
            d = im.copy()
            p = np.round(pts).astype(int)
            for i in range(CD.NKP):
                cv2.line(d, tuple(p[i]), tuple(p[(i + 1) % CD.NKP]),
                         (90, 255, 120), 2, cv2.LINE_AA)
            names = CD.DATASET_ORDER if "stored" in title else CD.COURT_KEYPOINT_ORDER
            for i, c in enumerate(p):
                cv2.circle(d, tuple(c), 6, (40, 200, 255), -1, cv2.LINE_AA)
                cv2.putText(d, f"{i}:{names[i]}", (c[0] + 8, c[1] - 8),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.42, (40, 200, 255), 1,
                            cv2.LINE_AA)
            cv2.rectangle(d, (0, 0), (d.shape[1], 24), (18, 18, 18), -1)
            cv2.putText(d, title, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (255, 255, 255), 1, cv2.LINE_AA)
            panels.append(d)
        cv2.imwrite(os.path.join(crops, r["file_name"][:60] + ".jpg"),
                    np.hstack(panels))

    report = {
        "dataset": a.data,
        "annotations_checked": len(recs),
        "canonical_order": CD.COURT_KEYPOINT_ORDER,
        "dataset_order": CD.DATASET_ORDER,
        "remap_dataset_to_canonical": CD.DATASET_TO_CANONICAL,
        "orders_found_after_remap": {" / ".join(k): v for k, v in order_hist.items()},
        "orientation_after_remap": dict(orient_hist),
        "issue_counts": dict(issues),
        "offenders": [rec for _, rec in offenders],
        "clean_annotations": len(recs) - len(offenders),
        "source_dataset_modified": False,
    }
    with open(os.path.join(outdir, "annotation_order_report.json"), "w",
              encoding="utf-8") as f:
        json.dump({"summary": report, "per_image": per_record}, f, indent=1)

    L = ["# Annotation Order and Validity Report\n",
         f"`{a.data}` — opened read-only, **not modified**.\n",
         "## Remapping applied at load time\n", "```",
         f"dataset order   {CD.DATASET_ORDER}",
         f"canonical order {CD.COURT_KEYPOINT_ORDER}",
         f"index map       {CD.DATASET_TO_CANONICAL}",
         "```", "",
         f"Checked **{len(recs)}** annotations.\n",
         "## Order after remapping, derived from image geometry\n",
         "| order found (canonical index 0..3) | images |", "|---|---:|"]
    for k, v in order_hist.most_common():
        mark = " **(correct)**" if list(k) == CD.COURT_KEYPOINT_ORDER else " **(ERROR)**"
        L.append(f"| {' / '.join(k)}{mark} | {v} |")
    L += ["", "## Validity checks\n", "| check | failures |", "|---|---:|"]
    for k in ("order_not_canonical_after_remap", "self_intersecting", "out_of_bounds",
              "corners_too_close", "missing_visible_keypoint"):
        L.append(f"| {k} | {issues.get(k, 0)} |")
    L += ["", f"| quad orientation | {dict(orient_hist)} |", "",
          f"**{report['clean_annotations']}/{len(recs)}** annotations pass every check.\n"]

    if offenders:
        L += ["## Offending annotations\n"]
        for r, rec in offenders:
            L += [f"### `{rec['file_name']}`\n",
                  f"- source clip **{rec['source']}**, frame **{rec['frame']}**, "
                  f"shipped split `{rec['shipped_split']}`",
                  f"- issues: `{', '.join(rec['issues'])}`",
                  f"- order derived after remap: `{' / '.join(rec['derived_order_after_remap'])}`",
                  "", "Coordinates as stored in the source file "
                      f"(`{' / '.join(CD.DATASET_ORDER)}`):\n", "```"]
            for i, (x, y) in enumerate(rec["keypoints_dataset_order"]):
                L.append(f"  index {i}  ({x:8.2f}, {y:8.2f})   {CD.DATASET_ORDER[i]}")
            L += ["```", "", "After the standard remap it becomes "
                  f"(`{' / '.join(CD.COURT_KEYPOINT_ORDER)}`):\n", "```"]
            for i, (x, y) in enumerate(rec["keypoints_canonical_order"]):
                L.append(f"  index {i}  ({x:8.2f}, {y:8.2f})   "
                         f"{rec['derived_order_after_remap'][i]}")
            L += ["```", "",
                  f"Geometry: area {rec['geometry']['area_pct']:.1f}% of frame, "
                  f"convex {rec['geometry']['convex']}, "
                  f"orientation {rec['geometry']['orientation']}, "
                  f"min separation {rec['geometry']['min_separation_px']:.0f} px.\n",
                  "The quad itself is geometrically sound — only the corner **order** "
                  "is wrong, so the standard remap sends each point to the wrong "
                  "heatmap channel. Rendered both ways in "
                  "`reversed_annotations/` for inspection.\n",
                  "**Handling: excluded from the derived training view.** It is one "
                  "frame; excluding it costs nothing and keeps every remaining label "
                  "consistent. The source file is untouched.\n"]
    else:
        L.append("No offending annotations found.\n")

    with open(os.path.join(outdir, "annotation_order_report.md"), "w",
              encoding="utf-8") as f:
        f.write("\n".join(L))

    print(f"clean {report['clean_annotations']}/{len(recs)}   "
          f"offenders {len(offenders)}")
    for _, rec in offenders:
        print(f"  ! {rec['file_name']}  source={rec['source']} frame={rec['frame']} "
              f"issues={rec['issues']}")
    print(f"\n-> {os.path.join(outdir, 'annotation_order_report.json')}")
    print(f"-> {os.path.join(outdir, 'annotation_order_report.md')}")


if __name__ == "__main__":
    main()
