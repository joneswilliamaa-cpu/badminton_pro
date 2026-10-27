"""
Stroke windows assembled from the annotation corpus, split by VIDEO.

THE SPLIT IS BY VIDEO, AND IT IS NOT INVENTED HERE
    `badminton_dataset/unified/splits/{train,val,test,unseen_video_test}.txt` already
    partition the corpus at video level. This module READS them. Constructing a new split
    would be a second opinion about which videos are held out, and the unseen-video test
    would stop meaning anything.

    Frames from one video therefore cannot appear in two partitions: the partition is a
    property of the video, and every window is anchored inside exactly one video.

WHY EVIDENCE IS INDEXED BEFORE IT IS USED
    `pose_annotations.jsonl` is 1.5 GB. Loading it is not an option and neither is
    re-scanning it per stroke. Each video's needed frame set is computed first - the union
    of every window's frames - and only those frames are retained. Peak memory is a few
    tens of MB per video rather than the whole corpus.

WHAT IS COUNTED RATHER THAN DROPPED
    Every rejected stroke is counted under a named reason and reported. A corpus that
    shrinks quietly reports better numbers every run.

NO SAMPLE IS EVER FABRICATED
    There is no interpolation, no oversampling in the cached arrays, no synthetic window
    and no label smoothing. Imbalance is handled at the LOSS, in `train.py`, and only on
    the training partition. Validation and test distributions are left exactly as measured.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke import labels as L                                     # noqa: E402
from src.stroke import feature_builder as FB                           # noqa: E402
from src.stroke.court_frame import (CourtGeometryError, load_court_frame,  # noqa: E402
                                    load_perframe_validity, side_from_notes)

UNIFIED = os.path.join(ROOT, "badminton_dataset", "unified")
ANN = os.path.join(UNIFIED, "annotations")
SPLIT_DIR = os.path.join(UNIFIED, "splits")
CONTACTS = os.path.join(ANN, "contacts", "contact_annotations.jsonl")
STROKES = os.path.join(ANN, "strokes", "stroke_annotations.jsonl")
POSE = os.path.join(ANN, "pose", "pose_annotations.jsonl")
SHUTTLE = os.path.join(ANN, "shuttle", "shuttle_trajectories.jsonl")

CACHE_DIR = os.path.join(ROOT, "outputs", "stroke_windows")
DATASET_VERSION = "stroke_temporal_dataset/1"

PARTITIONS = ("train", "val", "test", "unseen_video_test")

# Rejection reasons. Named so a count can be acted on.
R_NO_COURT = "NO_COURT_ANNOTATION_FOR_VIDEO"
R_NO_SIDE = "NO_SIDE_ON_CONTACT_ANNOTATION"
R_NO_LABEL = "NO_SOURCE_STROKE_LABEL"
R_NO_CONTACT_FRAME = "NO_CONTACT_FRAME"
R_WINDOW_OUT_OF_RANGE = "WINDOW_EXTENDS_BEFORE_FRAME_ZERO"
R_NO_POSE_IN_WINDOW = "NO_POSE_ROW_IN_WINDOW"


class DatasetBuildError(ValueError):
    """The dataset could not be built as specified."""


def _jsonl(path: str) -> Iterable[dict]:
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def load_splits(directory: str = SPLIT_DIR) -> Dict[str, List[Tuple[str, str]]]:
    """The declared video-level partitions as (dataset, video_id) pairs."""
    out: Dict[str, List[Tuple[str, str]]] = {}
    for name in PARTITIONS:
        path = os.path.join(directory, f"{name}.txt")
        rows: List[Tuple[str, str]] = []
        if os.path.exists(path):
            with io.open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.rstrip("\n")
                    if not line.strip():
                        continue
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        rows.append((parts[0].strip(), parts[1].strip()))
        out[name] = rows
    return out


def partition_of(splits: Dict[str, List[Tuple[str, str]]]) -> Dict[Tuple[str, str], str]:
    """
    Reverse index: (dataset, video) -> partition.

    Raises if a video is declared in two partitions. That would be leakage in the source
    manifest, and it must be loud rather than resolved by precedence.
    """
    owner: Dict[Tuple[str, str], str] = {}
    for part, rows in splits.items():
        for key in rows:
            if key in owner and owner[key] != part:
                raise DatasetBuildError(
                    f"{key} is declared in both {owner[key]!r} and {part!r}. A video in "
                    f"two partitions is leakage in the split manifest.")
            owner[key] = part
    return owner


def load_contacts(dataset: str) -> Dict[str, List[dict]]:
    """
    Labelled contacts for one dataset, grouped by video.

    The CONTACT corpus is the source, not the stroke corpus: contacts carry the
    `side=top` / `side=bottom` note that binds a stroke to a pose row, and the stroke
    corpus writes governance prose in that field instead.
    """
    out: Dict[str, List[dict]] = collections.defaultdict(list)
    for r in _jsonl(CONTACTS):
        if r.get("dataset") != dataset:
            continue
        out[r.get("video_id")].append(r)
    for v in out.values():
        v.sort(key=lambda r: (r.get("contact_frame") is None,
                              r.get("contact_frame") or 0))
    return dict(out)


def _needed_frames(contacts: Sequence[dict], builders: Sequence[FB.WindowBuilder]
                   ) -> Set[int]:
    need: Set[int] = set()
    for c in contacts:
        cf = c.get("contact_frame")
        if cf is None:
            continue
        for b in builders:
            need.update(b.frames_for(int(cf)))
            # one extra frame either side, because acceleration differences a velocity
            # that was itself differenced from a neighbour
            need.add(int(cf) - b.pre - 2)
            need.add(int(cf) + b.post + 2)
    return need


def _scan_for_video(path: str, video_id: str) -> Iterable[dict]:
    """
    Stream one video's rows out of a large JSONL.

    The substring pre-filter matters: `pose_annotations.jsonl` is 1.5 GB and a full
    `json.loads` per line costs far more than an `in` test that rejects over 90% of them.
    The parse still decides - the pre-filter only skips lines that cannot possibly match.
    """
    needle = f'"video_id": "{video_id}"'
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            if needle not in line:
                continue
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("video_id") == video_id:
                yield r


# Only these pose fields are read by the feature builder. Keeping just them shrinks the
# retained index by roughly an order of magnitude versus holding whole records.
_POSE_FIELDS = ("bbox", "keypoints_pixels", "visibility", "player_index_in_frame",
                "frame_id")


def index_pose(video_id: str, need: Set[int]) -> Dict[int, List[dict]]:
    """Pose rows for one video, only for the frames a window will read."""
    out: Dict[int, List[dict]] = collections.defaultdict(list)
    for r in _scan_for_video(POSE, video_id):
        f = r.get("frame_id")
        if isinstance(f, int) and f in need:
            out[f].append({k: r.get(k) for k in _POSE_FIELDS})
    for f in out:
        out[f].sort(key=lambda r: r.get("player_index_in_frame") or 0)
    return dict(out)


def index_shuttle(video_id: str, need: Set[int]) -> Dict[int, dict]:
    """
    Shuttle rows for one video, only the needed frames.

    The corpus stores visible detections only and declares `gaps_are_implicit: true`, so
    an absent frame is an absent detection. It is left absent; the window's
    `shuttle.present` flag carries that fact.
    """
    out: Dict[int, dict] = {}
    for r in _scan_for_video(SHUTTLE, video_id):
        f = r.get("frame_id")
        if isinstance(f, int) and f in need and r.get("visible") is not False:
            out[f] = {"x": r.get("x"), "y": r.get("y"), "frame_id": f}
    return out


def build_dataset(dataset: str = L.BFMD, mode: str = FB.MODE_OFFLINE,
                  pre: int = FB.DEFAULT_PRE, post: int = FB.DEFAULT_POST,
                  online_pre: int = FB.DEFAULT_ONLINE_PRE,
                  cache_dir: str = CACHE_DIR,
                  videos: Optional[Sequence[str]] = None,
                  verbose: bool = True) -> Dict[str, Any]:
    """
    Build and cache every window for one source dataset.

    Writes `<cache_dir>/<dataset>_<mode>.npz` plus a manifest JSON beside it.
    """
    L.assert_no_unification()
    trainability = L.TEMPORAL_TRAINABILITY.get(dataset, {})
    if trainability.get("state") != L.TRAINABLE:
        raise DatasetBuildError(
            f"{dataset} is {trainability.get('state')}: "
            f"{trainability.get('note')} No window is fabricated for it.")

    taxonomy = L.build_taxonomy(dataset)
    splits = load_splits()
    owner = partition_of(splits)
    contacts_by_video = load_contacts(dataset)
    if videos:
        keep = set(videos)
        contacts_by_video = {k: v for k, v in contacts_by_video.items() if k in keep}

    T = len(FB.window_frames(10_000, mode, pre, post, online_pre))

    X_parts: Dict[str, List[np.ndarray]] = collections.defaultdict(list)
    y_parts: Dict[str, List[int]] = collections.defaultdict(list)
    meta_parts: Dict[str, List[dict]] = collections.defaultdict(list)
    rejected = collections.Counter()
    assoc_counts = collections.Counter()
    per_video_stats: Dict[str, dict] = {}

    for video_id in sorted(contacts_by_video):
        part = owner.get((dataset, video_id))
        if part is None:
            rejected["VIDEO_NOT_IN_ANY_DECLARED_SPLIT"] += len(
                contacts_by_video[video_id])
            continue
        try:
            court = load_court_frame(video_id)
        except CourtGeometryError:
            rejected[R_NO_COURT] += len(contacts_by_video[video_id])
            continue

        contacts = contacts_by_video[video_id]
        builder = FB.WindowBuilder(court, fps=30.0, mode=mode, pre=pre, post=post,
                                   online_pre=online_pre)
        need = _needed_frames(contacts, [builder])
        if verbose:
            print(f"  [{part:17s}] {video_id[:52]:52s} "
                  f"{len(contacts):5d} contacts, {len(need):6d} frames",
                  file=sys.stderr, flush=True)
        poses = index_pose(video_id, need)
        shuttle = index_shuttle(video_id, need)
        validity = load_perframe_validity(video_id)
        # 1 Hz samples: a frame's validity is the nearest sample at or before it. Declared
        # as nearest-preceding rather than interpolated, because nothing observed between.
        val_keys = sorted(validity)

        def court_valid(f: int) -> bool:
            if not val_keys:
                return True
            i = np.searchsorted(val_keys, f, side="right") - 1
            if i < 0:
                return False
            return bool(validity[val_keys[i]]["valid"])

        court_valid_map = {f: court_valid(f) for f in need}

        ok = 0
        for c in contacts:
            cf = c.get("contact_frame")
            lab = c.get("stroke_label")
            if cf is None:
                rejected[R_NO_CONTACT_FRAME] += 1
                continue
            if not lab:
                rejected[R_NO_LABEL] += 1
                continue
            side = side_from_notes(c.get("notes"))
            if side is None:
                rejected[R_NO_SIDE] += 1
                continue
            frames = builder.frames_for(int(cf))
            if frames[0] < 0:
                rejected[R_WINDOW_OUT_OF_RANGE] += 1
                continue
            built = builder.build(int(cf), side, poses, shuttle, court_valid_map)
            assoc_counts[built["association"]] += 1
            if built["features"] is None:
                rejected[built["reject_reason"]] += 1
                continue
            if built["pose_frames"] == 0:
                rejected[R_NO_POSE_IN_WINDOW] += 1
                continue
            X_parts[part].append(built["features"])
            y_parts[part].append(taxonomy.index(lab))
            meta_parts[part].append({
                "video_id": video_id,
                "contact_frame": int(cf),
                "timestamp_ms": c.get("timestamp_ms"),
                "player_id": c.get("player_id"),
                "side": side,
                "source_label": lab,
                "rally_id_source": c.get("rally_id"),
                "pose_frames": built["pose_frames"],
                "shuttle_frames": built["shuttle_frames"],
                "association": built["association"],
            })
            ok += 1
        per_video_stats[video_id] = {
            "partition": part, "contacts": len(contacts), "windows": ok,
            "pose_indexed_frames": len(poses), "shuttle_indexed_frames": len(shuttle)}

    arrays: Dict[str, Any] = {}
    counts: Dict[str, Any] = {}
    for part in PARTITIONS:
        if X_parts.get(part):
            X = np.stack(X_parts[part]).astype(np.float32)
            y = np.asarray(y_parts[part], dtype=np.int64)
        else:
            X = np.zeros((0, T, FB.FEATURE_COUNT), dtype=np.float32)
            y = np.zeros((0,), dtype=np.int64)
        arrays[f"X_{part}"] = X
        arrays[f"y_{part}"] = y
        dist = collections.Counter(int(v) for v in y)
        counts[part] = {
            "samples": int(X.shape[0]),
            "videos": sorted({m["video_id"] for m in meta_parts.get(part, [])}),
            "class_distribution": {taxonomy.label(k): dist[k]
                                   for k in sorted(dist)},
        }

    os.makedirs(cache_dir, exist_ok=True)
    npz = os.path.join(cache_dir, f"{dataset}_{mode}.npz")
    np.savez_compressed(npz, **arrays)

    manifest = {
        "dataset_version": DATASET_VERSION,
        "source_dataset": dataset,
        "classification_mode": "source_specific",
        "mode": L.assert_no_unification(),
        "window": FB.schema_dict(mode, pre, post, online_pre),
        "taxonomy": taxonomy.to_dict(),
        "split_source": os.path.relpath(SPLIT_DIR, ROOT).replace("\\", "/"),
        "split_unit": "video",
        "partitions": counts,
        "total_windows": int(sum(counts[p]["samples"] for p in PARTITIONS)),
        "rejected": dict(rejected.most_common()),
        "rejected_total": int(sum(rejected.values())),
        "association_outcomes": dict(assoc_counts.most_common()),
        "per_video": per_video_stats,
        "cache_file": os.path.relpath(npz, ROOT).replace("\\", "/"),
        "fabrication": "none; no window, sample or label was synthesised",
    }
    mpath = os.path.join(cache_dir, f"{dataset}_{mode}_manifest.json")
    with io.open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, ensure_ascii=False)
    manifest["manifest_file"] = os.path.relpath(mpath, ROOT).replace("\\", "/")
    return manifest


def load_cached(dataset: str = L.BFMD, mode: str = FB.MODE_OFFLINE,
                cache_dir: str = CACHE_DIR) -> Dict[str, Any]:
    """Load a cached build plus its manifest."""
    npz = os.path.join(cache_dir, f"{dataset}_{mode}.npz")
    mpath = os.path.join(cache_dir, f"{dataset}_{mode}_manifest.json")
    if not os.path.exists(npz):
        raise DatasetBuildError(
            f"no cached windows at {npz}. Build them first:\n"
            f"  python -m src.stroke.temporal_dataset --dataset {dataset} --mode {mode}")
    with np.load(npz) as z:
        arrays = {k: z[k] for k in z.files}
    with io.open(mpath, encoding="utf-8") as fh:
        manifest = json.load(fh)
    return {"arrays": arrays, "manifest": manifest}


def verify_no_video_leakage(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """
    Confirm no video contributed windows to two partitions.

    Checked on the BUILT artefact, not on the split file, because the guarantee that
    matters is about the samples that exist rather than about the manifest's intent.
    """
    seen: Dict[str, str] = {}
    overlaps: List[dict] = []
    for part, info in (manifest.get("partitions") or {}).items():
        for v in info.get("videos") or []:
            if v in seen and seen[v] != part:
                overlaps.append({"video_id": v, "partitions": [seen[v], part]})
            seen[v] = part
    return {"videos": len(seen), "overlaps": overlaps, "clean": not overlaps,
            "split_unit": manifest.get("split_unit")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default=L.BFMD, choices=list(L.SOURCE_DATASETS))
    ap.add_argument("--mode", default=FB.MODE_OFFLINE, choices=list(FB.WINDOW_MODES))
    ap.add_argument("--pre", type=int, default=FB.DEFAULT_PRE)
    ap.add_argument("--post", type=int, default=FB.DEFAULT_POST)
    ap.add_argument("--online-pre", type=int, default=FB.DEFAULT_ONLINE_PRE)
    ap.add_argument("--cache-dir", default=CACHE_DIR)
    ap.add_argument("--video", action="append", default=None,
                    help="restrict to one or more video ids (repeatable)")
    a = ap.parse_args(argv)

    m = build_dataset(a.dataset, a.mode, a.pre, a.post, a.online_pre, a.cache_dir,
                      a.video)
    leak = verify_no_video_leakage(m)
    summary = {
        "source_dataset": m["source_dataset"],
        "window": {k: m["window"][k] for k in
                   ("window_mode", "window_length_frames", "uses_future_frames",
                    "feature_count_per_frame", "total_dimensions")},
        "total_windows": m["total_windows"],
        "partitions": {p: {"samples": m["partitions"][p]["samples"],
                           "videos": len(m["partitions"][p]["videos"])}
                       for p in PARTITIONS},
        "rejected_total": m["rejected_total"],
        "rejected": m["rejected"],
        "association_outcomes": m["association_outcomes"],
        "video_leakage": leak,
        "cache_file": m["cache_file"],
    }
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0 if leak["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
