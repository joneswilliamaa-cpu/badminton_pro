"""
Local data inventory for the two external four-player sources (`four_player_data_inventory/1`):
what is ACTUALLY on disk, file by file, and what each source can therefore support.

    discover(roots)      every file under the given roots that matches a source's known layout,
                         with relative path, kind, role, size, sha256, readability and
                         completeness. A root is given as {label: directory}; only the label and
                         the path RELATIVE to it are recorded, never an absolute path.
    counts(...)          verified counts from the annotation files that exist (zero when none do)
    eligibility(...)     one status per source and task, each with evidence and a reason
    inventory(roots)     the whole document, deterministic: the same files give the same
                         `content_sha256`

READS ONLY names, sizes and bytes. It never obtains anything from outside the machine, never
extracts an archive, never loads a checkpoint (weights are hashed, not opened as models), never
runs a notebook and never decodes a video frame (container metadata only).

A MATCH IS BY LAYOUT. A file is attributed to a source because its path has that source's own
folder structure (`BD<n>/Rally-<n>/`, `datacsv/`, `player_hit/`, ...), never because a folder
has a common name such as `videos/`. Neither author publishes checksums, so a matching file's
provenance is NOT proven by this inventory; the sha256 only identifies what is on disk.

WHAT A FIELD DOES NOT MEAN (never derived, whatever is on disk)
    hit_near / hit_far   the hitting SIDE, not a person
    p1..p4               annotation column slots, not stable player identities
    a hit label          contact timing, not a stroke class
    a control-area map   a spatial target, not a stroke class
Neither source has a stroke-class field or an individual-hitter field at its pinned commit, so
`stroke_training` is INELIGIBLE for both by schema, with or without local files.

STATUSES
    MISSING_DATA                  a required kind of file is absent (the missing kinds are listed)
    INELIGIBLE                    the files exist but the task is not supported, or the project's
                                  use gate (external_sources.require_use) refuses it
    ELIGIBLE_FOR_PERCEPTION / _HIT_TIMING / _STROKE_TRAINING
                                  the files exist, the task is supported AND the use gate allows it
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import zipfile
from typing import Any, Dict, Iterable, List, Optional, Sequence

from src.stroke_doubles import external_sources as ES

VERSION = "four_player_data_inventory/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TASKS = ("perception", "hit_timing", "stroke_training")
ELIGIBLE = {"perception": "ELIGIBLE_FOR_PERCEPTION", "hit_timing": "ELIGIBLE_FOR_HIT_TIMING",
            "stroke_training": "ELIGIBLE_FOR_STROKE_TRAINING"}
MISSING_DATA, INELIGIBLE = "MISSING_DATA", "INELIGIBLE"
ORIGINAL, GENERATED, MODEL, CODE, DOCS, ARCHIVE, OTHER = (
    "ORIGINAL_DATA", "GENERATED_OUTPUT", "MODEL_ARTIFACT", "CODE", "DOCUMENTATION",
    "ARCHIVE_NOT_EXTRACTED", "REPOSITORY_FILE")
_VID = r"\.(mp4|mov|avi|mkv)$"

# (kind, role, pattern on the lower-cased posix path relative to the root, what the file holds)
RULES: Dict[str, List[tuple]] = {
    "drone_bd": [
        ("frame_csv", ORIGINAL, r"(^|/)datacsv/.+\.csv$",
         "per-frame rows: p1..p4 box corners (column SLOTS) and a shuttle point"),
        # the session / rally folders are required: a bare `videos/` folder is every dataset's
        ("video", ORIGINAL, r"(^|/)bd\d+/rally-\d+/[^/]+" + _VID, "drone rally video"),
        ("processed_map", GENERATED, r"(^|/)data_all/(map[^/]*|maptarget)/.+\.csv$",
         "56 x 112 grid map (a spatial target, never a stroke class)"),
        ("sample_list", ORIGINAL,
         r"drone_bd[^/]*/(all|train_samples|test_samples_control|test_samples_nocontrol)\.csv$",
         "sample NAMES only; no annotation content"),
        ("weights", MODEL, r"drone_bd[^/]*/.+\.(pth|pt|ckpt|tar|bin)$", "model weights"),
        ("code", CODE, r"drone_bd[^/]*/.+\.pyc?$", "repository code"),
        ("documentation", DOCS, r"drone_bd[^/]*/.+\.(md|gif|png|pdf)$", "documentation"),
        ("other", OTHER, r"drone_bd[^/]*/.+", "another file of the repository"),
    ],
    "hit_detection": [
        ("hit_labels", ORIGINAL, r"(^|/)player_hit/[^/]+_player_hit\.csv$",
         "per-frame player_hit: 0 none, 1 near SIDE, 2 far SIDE"),
        ("video", ORIGINAL, r"(^|/)rally_video/[^/]+" + _VID,
         "rally video (this layout is shared with the TrackNetV2 dataset: a match by layout only)"),
        ("shuttle_labels", ORIGINAL, r"(^|/)ball_trajectory/[^/]+_ball\.csv$",
         "per-frame shuttle point (layout shared with the TrackNetV2 dataset)"),
        ("pose_boxes", ORIGINAL, r"_gtpose\.csv$", "per-frame boxes with ids and COCO-17 pose"),
        ("box_ids", ORIGINAL, r"(^|/)bbox_id_(am_singles|am_doubles|pro)/.+",
         "bounding-box id annotations"),
        ("court_corners", ORIGINAL, r"(^|/)court_corners_(pro|am)\.csv$", "court corners"),
        ("input_features", GENERATED, r"(^|/)(input_features|domain_(pro|am_singles|am_doubles))/"
                                      r".+_(x|y)\.csv$", "model input features / window labels"),
        ("probabilities", GENERATED, r"(^|/)domain_probs/.+_probs\.npy$",
         "per-window class probabilities (model output)"),
        ("archive", ARCHIVE, r"(^|/)(pro|am_singles|am_doubles)\.zip$",
         "dataset archive (listed, never extracted)"),
        ("weights", MODEL, r"(^|/)mm_weights/.+", "TensorFlow checkpoint file"),
        ("weights", MODEL, r"(^|/)resnet_data/.+\.(pt|pth)$", "torch pickle"),
        ("code", CODE, r"hit-detection[^/]*/.+\.(py|ipynb)$", "repository code / notebook"),
        ("documentation", DOCS, r"hit-detection[^/]*/.+\.(md|png|pdf|jpg)$", "documentation"),
        ("other", OTHER, r"hit-detection[^/]*/.+", "another file of the repository"),
    ],
}
# what each task needs from each source; `None` = the source has no such field at all
REQUIRES: Dict[str, Dict[str, Optional[Sequence[str]]]] = {
    "drone_bd": {"perception": ("video", "frame_csv"), "hit_timing": ("video", "frame_csv"),
                 "stroke_training": None},
    "hit_detection": {"perception": ("video", "pose_boxes"),
                      "hit_timing": ("video", "hit_labels"), "stroke_training": None},
}
SCHEMA_GAPS = {
    "drone_bd": ["NO_STROKE_CLASS_FIELD", "NO_INDIVIDUAL_HITTER_FIELD",
                 "P1_P4_ARE_COLUMN_SLOTS_NOT_IDENTITIES",
                 "CONTROL_AREA_MAPS_ARE_SPATIAL_TARGETS"],
    "hit_detection": ["NO_STROKE_CLASS_FIELD", "NO_INDIVIDUAL_HITTER_FIELD",
                      "NEAR_FAR_IS_A_SIDE_NOT_A_PLAYER",
                      "HIT_LABELS_ARE_CONTACT_TIMING_ONLY"],
}
# kinds that hold video or annotation CONTENT (a list of sample names, code, documents, weights
# and unextracted archives are not data a task can run on)
DATA_KINDS = ("video", "frame_csv", "processed_map", "hit_labels", "shuttle_labels", "pose_boxes",
              "box_ids", "court_corners", "input_features", "probabilities")
EXPECTED_LAYOUT = {
    "drone_bd": {"video": "<session>/<Rally-n>/<k>.mp4 under Study_Videos/ or All_videos/",
                 "frame_csv": "datacsv/<session>/<Rally-n>/<k>.csv",
                 "processed_map": "data_all/map*/<sample>.csv, data_all/maptarget/<sample>.csv",
                 "weights": "the pretrained weights file linked from the README"},
    "hit_detection": {"video": "<set>/<match>/rally_video/<rally>.mp4",
                      "hit_labels": "<set>/<match>/player_hit/<rally>.mp4_player_hit.csv",
                      "pose_boxes": "<set>_gtpose/<match>/<rally>_gtpose.csv",
                      "shuttle_labels": "<set>/<match>/ball_trajectory/<rally>_ball.csv"},
}


def approved_roots() -> Dict[str, str]:
    """The project's dataset folders and the external-dataset folder (outside the repository)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local",
                                                          "share")
    return {"project:dataset": os.path.join(ROOT, "dataset"),
            "project:badminton_dataset": os.path.join(ROOT, "badminton_dataset"),
            "external_datasets": os.path.join(base, "badminton_pro", "external_datasets")}


# ------------------------------------------------------------------ files
def classify(rel_posix: str) -> Optional[Dict[str, str]]:
    low = rel_posix.lower()
    for source, rules in RULES.items():
        for kind, role, pattern, holds in rules:
            if re.search(pattern, low):
                return {"source": source, "kind": kind, "role": role, "holds": holds}
    return None


def _sha256(path: str) -> Dict[str, Any]:
    h, n = hashlib.sha256(), 0
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
                n += len(chunk)
    except OSError as exc:
        return {"readable": False, "sha256": None, "read_error": type(exc).__name__}
    return {"readable": True, "sha256": h.hexdigest(), "bytes_read": n}


def _csv_shape(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        return {"complete": False, "why": "CSV_UNREADABLE:%s" % type(exc).__name__}
    if not rows:
        return {"complete": False, "why": "CSV_EMPTY"}
    widths = {len(r) for r in rows if r}
    return {"complete": len(widths) == 1, "rows": len(rows), "columns": sorted(widths),
            "why": None if len(widths) == 1 else "CSV_RAGGED_ROWS"}


def completeness(path: str, kind: str, role: str) -> Dict[str, Any]:
    """Is the file whole? Checked only in ways that open nothing executable."""
    low = path.lower()
    if role == MODEL:
        return {"complete": None, "why": "NOT_CHECKED: a checkpoint is hashed, never loaded"}
    if low.endswith(".csv"):
        return _csv_shape(path)
    if low.endswith(".zip"):
        ok = zipfile.is_zipfile(path)
        return {"complete": ok, "why": None if ok else "NOT_A_ZIP_CONTAINER",
                "extracted": False}
    if kind == "video":
        from src.stroke_doubles.doubles_datasets import video_meta
        m = video_meta(path)
        ok = bool(m.get("frames")) and bool(m.get("fps"))
        return {"complete": ok, "why": None if ok else "NO_FRAMES_IN_CONTAINER_METADATA",
                "container": {k: m.get(k) for k in ("frames", "fps", "width", "height")}}
    return {"complete": None, "why": "NOT_CHECKED: no structural check for this file type"}


def discover(roots: Dict[str, str], max_hash_bytes: Optional[int] = None
             ) -> Dict[str, Any]:
    """Walk each root (links are not followed) and record every file that matches a source's
    layout. A root that does not exist is reported, not skipped silently."""
    assets, searched = [], []
    for label in sorted(roots):
        base = roots[label]
        if not os.path.isdir(base):
            searched.append({"root": label, "exists": False, "files_seen": 0})
            continue
        seen = 0
        for dp, dn, fn in os.walk(base, followlinks=False):
            dn[:] = sorted(d for d in dn if d != ".git")
            for f in sorted(fn):
                seen += 1
                full = os.path.join(dp, f)
                rel = os.path.relpath(full, base).replace(os.sep, "/")
                # the root's own folder name is part of the layout (a clone is named after it)
                c = classify(os.path.basename(os.path.normpath(base)) + "/" + rel)
                if c is None:
                    continue
                size = os.path.getsize(full)
                rec = {"root": label, "path": rel, **c, "bytes": size,
                       "is_link": os.path.islink(full)}
                if max_hash_bytes is not None and size > max_hash_bytes:
                    rec.update({"readable": None, "sha256": None,
                                "hash_status": "SKIPPED_OVER_DECLARED_CAP"})
                else:
                    h = _sha256(full)
                    rec.update({"readable": h["readable"], "sha256": h["sha256"],
                                "hash_status": "HASHED" if h["readable"] else
                                "UNREADABLE:%s" % h.get("read_error")})
                rec.update(completeness(full, c["kind"], c["role"]))
                assets.append(rec)
        searched.append({"root": label, "exists": True, "files_seen": seen})
    assets.sort(key=lambda a: (a["source"], a["root"], a["path"]))
    return {"assets": assets, "searched": searched}


# ------------------------------------------------------------------ verified counts
def _zero_counts() -> Dict[str, Any]:
    return {"videos": 0, "matches_or_sessions": 0, "rallies": 0, "frames_annotated": 0,
            "player_annotations": 0, "shuttle_annotations": 0, "hit_events": 0,
            "hit_labelled_frames": 0, "individual_hitter_identities": 0,
            "stroke_class_labels": 0,
            "annotation_files_unreadable": 0, "rows_invalid": 0, "frames_duplicate": 0,
            "ambiguous": 0}


def _dict_rows(path: str) -> Optional[List[Dict[str, str]]]:
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))
    except (OSError, UnicodeDecodeError, csv.Error):
        return None


def counts(roots: Dict[str, str], assets: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Counts measured from the annotation files that exist. `individual_hitter_identities` and
    `stroke_class_labels` are 0 by construction: neither source has such a field, and nothing is
    derived from a side, a slot or a map."""
    out = {s: _zero_counts() for s in RULES}
    groups: Dict[str, set] = {s: set() for s in RULES}
    rallies: Dict[str, set] = {s: set() for s in RULES}
    for a in assets:
        c, src = out[a["source"]], a["source"]
        full = os.path.join(roots[a["root"]], a["path"].replace("/", os.sep))
        parts = a["path"].lower().split("/")
        if a["kind"] == "video":
            c["videos"] += 1
        if a["kind"] in ("video", "frame_csv", "hit_labels") and len(parts) >= 3:
            if src == "drone_bd":                      # .../<session>/<Rally-n>/<k>.ext
                groups[src].add(parts[-3])
                rallies[src].add("/".join(parts[-3:-1]))
            else:                                      # .../<set>/<match>/<layer>/<rally>.ext
                match = "/".join(parts[-4:-2])
                groups[src].add(match)
                rallies[src].add(match + "/" + parts[-1].split(".")[0])
        if a["kind"] == "frame_csv":
            rows = _dict_rows(full)
            if rows is None:
                c["annotation_files_unreadable"] += 1
                continue
            # frame bounds are unknown without the paired video: boxes are checked for finite,
            # positive size only (bounds 10^9), and that is recorded
            p = ES.parse_drone_bd_rows(rows, 10 ** 9, 10 ** 9)
            c["frames_annotated"] += len(p["frames"])
            c["player_annotations"] += sum(len(f["players"]) for f in p["frames"])
            c["shuttle_annotations"] += sum(1 for f in p["frames"] if f["shuttle_labelled"])
            c["rows_invalid"] += p["problems"].get("FRAME_INVALID", 0)
            c["frames_duplicate"] += p["problems"].get("DUPLICATE_FRAME", 0)
        elif a["kind"] == "hit_labels":
            rows = _dict_rows(full)
            if rows is None:
                c["annotation_files_unreadable"] += 1
                continue
            labels: Dict[int, str] = {}
            for r in rows:
                f, v = str(r.get("frame") or "").strip(), str(r.get("player_hit") or "").strip()
                if not f.isdigit() or v not in ("0", "1", "2"):
                    c["rows_invalid"] += 1
                    continue
                if int(f) in labels:
                    c["frames_duplicate"] += 1
                    continue
                labels[int(f)] = v
            c["frames_annotated"] += len(labels)
            c["hit_labelled_frames"] += sum(1 for v in labels.values() if v != "0")
            # one EVENT = a run of consecutive frames with the same non-zero side label (whether
            # the source marks one frame or several per hit is not documented)
            prev_f, prev_v = None, "0"
            for f in sorted(labels):
                v = labels[f]
                if v != "0" and not (prev_v == v and prev_f == f - 1):
                    c["hit_events"] += 1
                prev_f, prev_v = f, v
        elif a["kind"] == "shuttle_labels":
            rows = _dict_rows(full)
            if rows is None:
                c["annotation_files_unreadable"] += 1
            else:
                c["shuttle_annotations"] += len(rows)
        elif a["kind"] == "pose_boxes":
            rows = _dict_rows(full)
            if rows is None:
                c["annotation_files_unreadable"] += 1
            else:
                c["player_annotations"] += len(rows)
    for s in RULES:
        out[s]["matches_or_sessions"] = len(groups[s])
        out[s]["rallies"] = len(rallies[s])
        out[s]["frame_bounds_checked"] = False
    return out


# ------------------------------------------------------------------ eligibility
def use_gate(source: str, use: str = "evaluate") -> Dict[str, Any]:
    try:
        ES.require_use(source, use)
        return {"allowed": True, "reasons": []}
    except ES.UsageBlocked as exc:
        return {"allowed": False, "reasons": str(exc).split(": ", 1)[-1].split(", ")}


def eligibility(assets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for source in RULES:
        mine = [a for a in assets if a["source"] == source]
        present: Dict[str, int] = {}
        unusable: Dict[str, int] = {}             # on disk, but unreadable or not whole
        for a in mine:
            if a["kind"] not in DATA_KINDS:
                continue
            bad = a["readable"] is False or a.get("complete") is False
            bucket = unusable if bad else present
            bucket[a["kind"]] = bucket.get(a["kind"], 0) + 1
        tasks = {}
        for task in TASKS:
            need = REQUIRES[source][task]
            gate = use_gate(source, "train" if task == "stroke_training" else "evaluate")
            if need is None:
                tasks[task] = {"status": INELIGIBLE, "reason": "SOURCE_SCHEMA_HAS_NO_SUCH_LABELS",
                               "evidence": SCHEMA_GAPS[source], "data_present": bool(present),
                               "use_gate": gate}
                continue
            missing = [k for k in need if not present.get(k)]
            if missing:
                tasks[task] = {"status": MISSING_DATA, "reason": "REQUIRED_FILES_ABSENT",
                               "missing": [{"kind": k, "expected": EXPECTED_LAYOUT[source].get(k),
                                            "on_disk_but_unusable": unusable.get(k, 0)}
                                           for k in missing],
                               "evidence": {k: present.get(k, 0) for k in need},
                               "use_gate": gate}
            elif not gate["allowed"]:
                tasks[task] = {"status": INELIGIBLE, "reason": "USE_GATE_REFUSES",
                               "evidence": {k: present[k] for k in need}, "use_gate": gate}
            else:
                tasks[task] = {"status": ELIGIBLE[task], "reason": "FILES_PRESENT_AND_USE_ALLOWED",
                               "evidence": {k: present[k] for k in need}, "use_gate": gate}
        out[source] = {"files_by_kind": dict(sorted(
            ((k, sum(1 for a in mine if a["kind"] == k)) for k in {a["kind"] for a in mine}))),
            "data_files": sum(present.values()),
            "data_files_unusable": sum(unusable.values()),
            "archives_not_extracted": sum(1 for a in mine if a["role"] == ARCHIVE),
            "tasks": tasks}
    return out


# ------------------------------------------------------------------ the document
def content_sha256(doc: Dict[str, Any]) -> str:
    """A hash of the inventory's CONTENT (assets, counts, eligibility) - nothing volatile."""
    core = {k: doc[k] for k in ("version", "sources", "searched", "assets", "counts",
                                "eligibility")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("ascii")).hexdigest()


def inventory(roots: Optional[Dict[str, str]] = None,
              max_hash_bytes: Optional[int] = None) -> Dict[str, Any]:
    roots = dict(roots) if roots is not None else approved_roots()
    found = discover(roots, max_hash_bytes)
    doc = {"version": VERSION,
           "sources": {"drone_bd": {k: ES.DRONE_BD[k] for k in ("repository", "commit",
                                                                "licence")},
                       "hit_detection": {k: ES.HIT_DETECTION[k] for k in ("repository", "commit",
                                                                          "licence")}},
           "searched": found["searched"], "assets": found["assets"],
           "counts": counts(roots, found["assets"]),
           "eligibility": eligibility(found["assets"])}
    doc["content_sha256"] = content_sha256(doc)
    return doc
