"""datasets/MANIFEST.json: what each dataset is, where it came from, and proof it is intact.

    python scripts/build_dataset_manifest.py            # (re)write the manifest
    python scripts/build_dataset_manifest.py --verify   # compare the datasets on disk with it

For the four Roboflow CC BY 4.0 exports, their project-modified copies, the training-ready
exports and the BFMD annotations: identity and attribution (from config/dataset_attributions.json,
never edited here), SHA-256 of the original README/metadata files, and per split the annotation
file's SHA-256, image and annotation counts, the aggregate SHA-256 of the images, and the
image <-> annotation relationship (every annotated image exists; every image is annotated).
Nothing is modified. Layers are kept separate: original_source, project_modified,
training_ready_export, derived. Exit 0 = written / verified, 1 = a difference.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import common as C          # noqa: E402

OUT = os.path.join(ROOT, "datasets", "MANIFEST.json")
ATTR = os.path.join(ROOT, "config", "dataset_attributions.json")
CC_BY = "https://creativecommons.org/licenses/by/4.0/"

COCO_SETS = [
    ("dataset/badminton.v1i.coco", "original_source", "roboflow:badminton-crsqf"),
    ("dataset/Shuttle.v2i.coco", "original_source", "roboflow:shuttle-4sodm"),
    ("dataset/shuttle.v1i.coco", "original_source", "roboflow:shuttle-a3n01"),
    ("dataset/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco", "original_source",
     "roboflow:badminton-pose-estimation-keypoints"),
    ("dataset_clean/badminton.v1i.coco", "project_modified", "roboflow:badminton-crsqf"),
    ("dataset_clean/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco", "project_modified",
     "roboflow:badminton-pose-estimation-keypoints"),
    ("dataset_clean/court_corner", "project_modified", None),
    ("rfdetr_data/person_only", "training_ready_export", "roboflow:badminton-crsqf"),
    ("rfdetr_data/person_racket", "training_ready_export", "roboflow:badminton-crsqf"),
    ("rfdetr_data/racket_clean", "training_ready_export", "roboflow:badminton-crsqf"),
    ("rfdetr_data/shuttle_merged", "training_ready_export", "roboflow:shuttle-4sodm+roboflow:badminton-crsqf"),
    ("rfdetr_data/shuttle_tiled", "training_ready_export", "roboflow:shuttle-4sodm+roboflow:badminton-crsqf"),
    ("rfdetr_data/shuttle_targeted", "training_ready_export", "roboflow:shuttle-4sodm+roboflow:badminton-crsqf"),
]
OTHER_ANNOTATIONS = [
    ("dataset/BFMD_data/annotations", "original_source", "dataset:bfmd",
     "BFMD annotations (no licence declared; research only). Kept; only the videos are quarantined."),
]
IMAGE_EXT = C.IMAGE_EXT


def _readme_licence(path: str):
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return None
    for line in text.splitlines():
        if "licen" in line.lower() or "CC BY" in line:
            return line.strip()[:300]
    return None


def coco_split(folder: str) -> dict:
    ann = os.path.join(folder, "_annotations.coco.json")
    images_on_disk = sorted(f for f in os.listdir(folder)
                            if os.path.splitext(f)[1].lower() in IMAGE_EXT)
    pairs = []
    for f in images_on_disk:
        pairs.append((f, C.sha256_file(os.path.join(folder, f))))
    out = {"images_on_disk": len(images_on_disk), "images_aggregate_sha256": C.aggregate_hash(pairs)}
    if os.path.isfile(ann):
        coco = C.load_json(ann) or {}
        names = [im.get("file_name") for im in coco.get("images", [])]
        on_disk = set(images_on_disk)
        out.update({
            "annotation_file": "_annotations.coco.json",
            "annotation_sha256": C.sha256_file(ann),
            "coco_images": len(names), "coco_annotations": len(coco.get("annotations", [])),
            "categories": [c.get("name") for c in coco.get("categories", [])],
            "annotated_images_missing_on_disk": sum(1 for n in names if n not in on_disk),
            "images_without_annotation_entry": len(on_disk - set(names))})
    else:
        out["annotation_file"] = None
    return out


def describe_coco(rel_folder: str, layer: str, dataset_ref) -> dict:
    folder = os.path.join(ROOT, rel_folder)
    attrs = {d["id"]: d for d in (C.load_json(ATTR) or {}).get("datasets", [])}
    entry = {"path": rel_folder, "layer": layer, "source_dataset": dataset_ref, "present": os.path.isdir(folder)}
    if dataset_ref and dataset_ref in attrs:
        d = attrs[dataset_ref]
        entry["identity"] = {k: d.get(k) for k in ("id", "exact_name", "version", "export_date",
                                                   "creator_or_publisher", "creator_verified",
                                                   "source_url", "images")}
        entry["licence"] = {"name": d.get("licence"), "url": CC_BY if "CC BY 4.0" in str(d.get("licence")) else None,
                            "licence_status": d.get("licence_status"),
                            "third_party_content_status": d.get("third_party_content_status"),
                            "third_party_content_note": d.get("third_party_content_note")}
        entry["attribution_text"] = d.get("attribution_text")
        entry["modifications"] = d.get("modifications") if layer != "original_source" else \
            "none: original export as downloaded"
        entry["clearance"] = ("NOT CLEARED: the CC BY 4.0 label is the uploader's; whether it covers "
                              "the underlying frames is %s" % d.get("third_party_content_status"))
    elif dataset_ref:
        entry["identity"] = {"id": dataset_ref, "note": "derived from these sources; attribution "
                                                        "follows each source's attribution_text"}
        entry["clearance"] = "NOT CLEARED: inherits its sources' status"
    else:
        entry["identity"] = {"id": None, "note": "no source record is kept with this export"}
        entry["clearance"] = "UNKNOWN_PROVENANCE"
    if not entry["present"]:
        return entry
    meta = {}
    for f in sorted(os.listdir(folder)):
        p = os.path.join(folder, f)
        if os.path.isfile(p) and os.path.splitext(f)[1].lower() in (".txt", ".json", ".yaml", ".md"):
            meta[f] = {"sha256": C.sha256_file(p)}
            if f.startswith("README"):
                meta[f]["licence_line"] = _readme_licence(p)
    entry["original_metadata"] = meta
    splits = {}
    for sp in ("train", "valid", "test"):
        d = os.path.join(folder, sp)
        if os.path.isdir(d):
            splits[sp] = coco_split(d)
    entry["splits"] = splits
    entry["relationships_intact"] = all(
        s.get("annotated_images_missing_on_disk", 0) == 0 for s in splits.values())
    return entry


def describe_annotations(rel_folder: str, layer: str, ref: str, note: str) -> dict:
    folder = os.path.join(ROOT, rel_folder)
    pairs, n, size = [], 0, 0
    for dp, _dn, fn in os.walk(folder):
        for f in fn:
            p = os.path.join(dp, f)
            pairs.append((C.rel(p, folder), C.sha256_file(p)))
            n += 1
            size += os.path.getsize(p)
    return {"path": rel_folder, "layer": layer, "source_dataset": ref, "present": os.path.isdir(folder),
            "note": note, "files": n, "bytes": size, "aggregate_sha256": C.aggregate_hash(pairs),
            "clearance": "RESEARCH_ONLY"}


def build() -> dict:
    sets = [describe_coco(p, l, r) for p, l, r in COCO_SETS]
    sets += [describe_annotations(*x) for x in OTHER_ANNOTATIONS]
    return {"schema": "dataset_manifest/1",
            "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "generated_by": "scripts/build_dataset_manifest.py",
            "location_note": "The data lives in dataset/, dataset_clean/ and rfdetr_data/; this "
                             "manifest is kept in datasets/ as the dataset-level index.",
            "rule": "A CC BY 4.0 label on an export is the uploader's statement. It does not clear "
                    "the underlying images; each entry's third_party_content_status says how far "
                    "that is known. No source annotation is modified by any governance step.",
            "layers": ["original_source", "project_modified", "training_ready_export", "derived"],
            "derived_note": "Derived media (extracted frames, feature caches) are tracked per file "
                            "in config/dataset_provenance.json, not here.",
            "datasets": sets}


def verify(current: dict, recorded: dict) -> list:
    diffs = []
    rec = {d["path"]: d for d in recorded.get("datasets", [])}
    for d in current["datasets"]:
        r = rec.get(d["path"])
        if r is None:
            diffs.append("%s: not in the recorded manifest" % d["path"])
            continue
        if d.get("present") != r.get("present"):
            diffs.append("%s: presence changed" % d["path"])
        for key in ("aggregate_sha256",):
            if r.get(key) != d.get(key):
                diffs.append("%s: %s changed" % (d["path"], key))
        for sp, s in (r.get("splits") or {}).items():
            c = (d.get("splits") or {}).get(sp)
            if c is None:
                diffs.append("%s/%s: split missing" % (d["path"], sp))
                continue
            for key in ("annotation_sha256", "images_aggregate_sha256", "coco_images",
                        "coco_annotations", "images_on_disk"):
                if s.get(key) != c.get(key):
                    diffs.append("%s/%s: %s changed" % (d["path"], sp, key))
        for f, m in (r.get("original_metadata") or {}).items():
            if (d.get("original_metadata") or {}).get(f, {}).get("sha256") != m.get("sha256"):
                diffs.append("%s: metadata %s changed" % (d["path"], f))
    return diffs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cur = build()
    if a.verify:
        rec = C.load_json(OUT)
        if not rec:
            print("no recorded manifest at datasets/MANIFEST.json")
            return 1
        diffs = verify(cur, rec)
        print("datasets:", "INTACT (%d entries)" % len(cur["datasets"]) if not diffs else "%d differences" % len(diffs))
        for x in diffs[:50]:
            print("  DIFF", x)
        return 0 if not diffs else 1
    C.write_json(OUT, cur)
    for d in cur["datasets"]:
        sp = d.get("splits") or {}
        print("%-70s %-22s %s" % (d["path"], d["layer"],
                                 ", ".join("%s %s img/%s ann" % (k, v.get("coco_images", v["images_on_disk"]),
                                                                v.get("coco_annotations", "-"))
                                           for k, v in sp.items()) or "%s files" % d.get("files")))
    print("written datasets/MANIFEST.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
