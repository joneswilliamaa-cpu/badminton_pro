"""
Contact windows: positives, hard negatives, and video-level splits (Phases 4 and 7).

HARD NEGATIVE MINING IS THE POINT OF THIS MODULE
    A contact detector trained against randomly sampled frames learns "is there a rally
    happening", which is useless: the whole difficulty is telling a contact apart from the
    twelve frames either side of it. So negatives are mined in three bands, and the ratio
    between them is declared rather than incidental:

      HARD      +-2, +-4, +-6, +-8 frames from a real contact. The racket is near the
                shuttle, the player is mid-swing, the shuttle may already have turned - and
                it is not the contact frame. These are the samples that teach localisation.
      MEDIUM    other in-rally frames at a stride, excluding a guard band around every
                contact. Racket approaching, shuttle passing, swings without contact.
      EASY      none. In-rally frames already contain the easy cases, and sampling dead time
                between rallies would inflate precision without teaching anything.

    A negative offset that lands on ANOTHER annotated contact is dropped, not labelled
    negative. Mislabelling a real contact as a negative is the one error that would directly
    suppress the recall this work exists to raise.

THE GUARD BAND
    Frames within `guard` of a contact are neither positive nor medium-negative: they are
    ambiguous by construction, because annotation timing has a documented median |offset| of
    a few frames. They are used ONLY at the declared hard-negative offsets, where the
    distance from the contact is explicit and known.

SPLIT BY VIDEO, READ NOT INVENTED
    `badminton_dataset/unified/splits/*.txt` already partitions at video level and the stroke
    and rally work used the same file. Constructing a different split would make the
    unseen-video comparison meaningless.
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

from src.contact import features as CF                                  # noqa: E402
from src.contact import labels as CL                                    # noqa: E402
from src.stroke.court_frame import (CourtGeometryError,                 # noqa: E402
                                    load_court_frame, load_perframe_validity)

DATASET_VERSION = "contact_dataset/1"
CACHE_DIR = os.path.join(ROOT, "outputs", "contact_windows")
SPLIT_DIR = os.path.join(ROOT, "badminton_dataset", "unified", "splits")
PARTITIONS = ("train", "val", "test", "unseen_video_test")

# DECLARED sampling policy. Every number here is a decision about what the model is asked to
# discriminate, so each is named and none is buried in a loop.
HARD_OFFSETS = (-8, -6, -4, -2, 2, 4, 6, 8)
GUARD_FRAMES = 10          # no medium negative within this of any contact
MEDIUM_STRIDE = 7          # in-rally sampling stride for medium negatives
MAX_MEDIUM_PER_POSITIVE = 4.0   # cap so the corpus cannot be swamped by easy frames

# Rejection reasons, named so a count can be acted on.
R_NO_COURT = "NO_COURT_ANNOTATION_FOR_VIDEO"
R_NOT_IN_SPLIT = "VIDEO_NOT_IN_ANY_DECLARED_SPLIT"
R_WINDOW_RANGE = "WINDOW_EXTENDS_BEFORE_FRAME_ZERO"
R_NO_EVIDENCE = "NO_SHUTTLE_AND_NO_POSE_IN_WINDOW"
R_OFFSET_IS_CONTACT = "NEGATIVE_OFFSET_LANDS_ON_ANOTHER_CONTACT"


class DatasetError(ValueError):
    """The dataset could not be built as specified."""


def load_splits(directory: str = SPLIT_DIR) -> Dict[str, List[Tuple[str, str]]]:
    out: Dict[str, List[Tuple[str, str]]] = {}
    for name in PARTITIONS:
        path = os.path.join(directory, f"{name}.txt")
        rows: List[Tuple[str, str]] = []
        if os.path.exists(path):
            with io.open(path, encoding="utf-8") as fh:
                for line in fh:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) >= 2 and parts[1].strip():
                        rows.append((parts[0].strip(), parts[1].strip()))
        out[name] = rows
    return out


def partition_of(splits: Dict[str, List[Tuple[str, str]]]
                 ) -> Dict[Tuple[str, str], str]:
    owner: Dict[Tuple[str, str], str] = {}
    for part, rows in splits.items():
        for key in rows:
            if key in owner and owner[key] != part:
                raise DatasetError(
                    f"{key} is declared in both {owner[key]!r} and {part!r}. A video in two "
                    f"partitions is leakage in the split manifest.")
            owner[key] = part
    return owner


def videos_for(partition: str, dataset: str = CL.BFMD,
               directory: str = SPLIT_DIR) -> List[str]:
    return [v for (d, v) in load_splits(directory).get(partition, []) if d == dataset]


def plan_candidates(contacts: Sequence[dict], shuttle_frames: Set[int],
                    half: int, hard_offsets: Sequence[int] = HARD_OFFSETS,
                    guard: int = GUARD_FRAMES, stride: int = MEDIUM_STRIDE,
                    max_medium_per_positive: float = MAX_MEDIUM_PER_POSITIVE,
                    seed: int = 20260918) -> Tuple[List[dict], Dict[str, int]]:
    """
    Decide which frames become samples, and why each one.

    Returns `(candidates, counts)` where each candidate carries `frame`, `label`, `band` and,
    for positives, the annotated `stroke_label` and `player_id` so per-stroke recall is
    measurable later.
    """
    import random

    rng = random.Random(seed)
    contact_at = {c["contact_frame"]: c for c in contacts}
    contact_frames = set(contact_at)
    counts = collections.Counter()
    out: List[dict] = []

    # ---- positives
    for f, c in sorted(contact_at.items()):
        out.append({"frame": f, "label": 1, "band": "positive",
                    "stroke_label": c.get("stroke_label"),
                    "player_id": c.get("player_id"), "side": c.get("side")})
        counts["positive"] += 1

    # ---- hard negatives at declared offsets
    for f in sorted(contact_frames):
        for d in hard_offsets:
            g = f + d
            if g < half:
                counts[R_WINDOW_RANGE] += 1
                continue
            if g in contact_frames:
                # This offset IS a contact. Labelling it negative would teach the model to
                # suppress a real contact, which is the one error that directly costs recall.
                counts[R_OFFSET_IS_CONTACT] += 1
                continue
            out.append({"frame": g, "label": 0, "band": f"hard_{abs(d)}",
                        "offset_from_contact": d})
            counts[f"hard_{abs(d)}"] += 1

    # ---- medium negatives: in-rally frames away from every contact
    near: Set[int] = set()
    for f in contact_frames:
        near.update(range(f - guard, f + guard + 1))
    pool = [f for f in sorted(shuttle_frames)
            if f >= half and f not in near and f % stride == 0]
    budget = int(max_medium_per_positive * max(1, len(contact_frames)))
    if len(pool) > budget:
        pool = sorted(rng.sample(pool, budget))
    for f in pool:
        out.append({"frame": f, "label": 0, "band": "medium"})
        counts["medium"] += 1

    # Deduplicate by frame, positives winning. A frame that is both a hard-negative offset of
    # one contact and a positive of another must be the positive.
    best: Dict[int, dict] = {}
    for c in out:
        f = c["frame"]
        if f not in best or c["label"] > best[f]["label"]:
            best[f] = c
    deduped = [best[f] for f in sorted(best)]
    counts["deduplicated_away"] = len(out) - len(deduped)
    return deduped, dict(counts)


def build_video(video_id: str, mode: str, half: int,
                contacts: Sequence[dict],
                hard_offsets: Sequence[int] = HARD_OFFSETS,
                guard: int = GUARD_FRAMES, stride: int = MEDIUM_STRIDE,
                max_medium_per_positive: float = MAX_MEDIUM_PER_POSITIVE,
                verbose: bool = True) -> Dict[str, Any]:
    """Build every window for one video."""
    court = load_court_frame(video_id)
    # Frames the features will read: every candidate's window plus two for acceleration.
    reach = (2 * half + 3) if mode == CF.MODE_ONLINE else (half + 3)
    frames_needed: Set[int] = set()
    for c in contacts:
        f = c["contact_frame"]
        for d in list(hard_offsets) + [0]:
            frames_needed.update(range(f + d - reach, f + d + reach + 1))
    shuttle_all = CL.index_shuttle(video_id, None)
    shuttle_frames = set(shuttle_all)
    cands, counts = plan_candidates(contacts, shuttle_frames, half, hard_offsets,
                                    guard, stride, max_medium_per_positive)
    for c in cands:
        frames_needed.update(range(c["frame"] - reach, c["frame"] + reach + 1))
    shuttle = {f: v for f, v in shuttle_all.items() if f in frames_needed}
    pose = CL.index_pose(video_id, frames_needed)
    validity = load_perframe_validity(video_id)
    val_keys = sorted(validity)

    def court_valid(f: int) -> bool:
        if not val_keys:
            return True
        i = int(np.searchsorted(val_keys, f, side="right")) - 1
        return False if i < 0 else bool(validity[val_keys[i]]["valid"])

    cvmap = {f: court_valid(f) for f in frames_needed}
    builder = CF.ContactWindowBuilder(court, 30.0, mode, half)

    X: List[np.ndarray] = []
    y: List[int] = []
    meta: List[dict] = []
    rej = collections.Counter()
    for c in cands:
        f = c["frame"]
        if builder.frames_for(f)[0] < 0:
            rej[R_WINDOW_RANGE] += 1
            continue
        built = builder.build(f, pose, shuttle, cvmap)
        if built["features"] is None:
            rej[built["reject_reason"] or R_NO_EVIDENCE] += 1
            continue
        X.append(built["features"])
        y.append(int(c["label"]))
        meta.append({"video_id": video_id, "frame": f, "label": int(c["label"]),
                     "band": c["band"], "stroke_label": c.get("stroke_label"),
                     "player_id": c.get("player_id"), "side": c.get("side"),
                     "offset_from_contact": c.get("offset_from_contact"),
                     "shuttle_frames": built["shuttle_frames"],
                     "pose_frames": built["pose_frames"]})
    if verbose:
        print(f"    {video_id[:50]:50s} cand={len(cands):6d} built={len(X):6d} "
              f"pos={sum(y):5d} rej={sum(rej.values()):5d}",
              file=sys.stderr, flush=True)
    return {"X": X, "y": y, "meta": meta, "plan_counts": counts,
            "rejected": dict(rej), "candidates": len(cands),
            "shuttle_frames_total": len(shuttle_frames)}


def build_dataset(mode: str = CF.MODE_OFFLINE, half: int = CF.DEFAULT_HALF,
                  dataset: str = CL.BFMD, cache_dir: str = CACHE_DIR,
                  videos: Optional[Sequence[str]] = None,
                  verbose: bool = True) -> Dict[str, Any]:
    """Build and cache contact windows for every video in the declared splits."""
    splits = load_splits()
    owner = partition_of(splits)
    by_video = CL.contacts_by_video(dataset)
    if videos:
        keep = set(videos)
        by_video = {k: v for k, v in by_video.items() if k in keep}

    arrays: Dict[str, List[np.ndarray]] = collections.defaultdict(list)
    labels: Dict[str, List[int]] = collections.defaultdict(list)
    metas: Dict[str, List[dict]] = collections.defaultdict(list)
    rej = collections.Counter()
    plan = collections.Counter()
    per_video: Dict[str, dict] = {}

    for video_id in sorted(by_video):
        part = owner.get((dataset, video_id))
        if part is None:
            rej[R_NOT_IN_SPLIT] += len(by_video[video_id])
            continue
        try:
            out = build_video(video_id, mode, half, by_video[video_id],
                              verbose=verbose)
        except CourtGeometryError:
            rej[R_NO_COURT] += len(by_video[video_id])
            continue
        arrays[part].extend(out["X"])
        labels[part].extend(out["y"])
        metas[part].extend(out["meta"])
        for k, v in out["rejected"].items():
            rej[k] += v
        for k, v in out["plan_counts"].items():
            plan[k] += v
        per_video[video_id] = {
            "partition": part, "contacts": len(by_video[video_id]),
            "candidates": out["candidates"], "windows": len(out["X"]),
            "positives": sum(out["y"]),
            "shuttle_frames_total": out["shuttle_frames_total"]}

    T = 2 * half + 1
    npz: Dict[str, np.ndarray] = {}
    counts: Dict[str, Any] = {}
    for part in PARTITIONS:
        if arrays.get(part):
            Xa = np.stack(arrays[part]).astype(np.float32)
            ya = np.asarray(labels[part], dtype=np.int64)
        else:
            Xa = np.zeros((0, T, CF.FEATURE_COUNT), dtype=np.float32)
            ya = np.zeros((0,), dtype=np.int64)
        npz[f"X_{part}"] = Xa
        npz[f"y_{part}"] = ya
        bands = collections.Counter(m["band"] for m in metas.get(part, []))
        counts[part] = {
            "samples": int(Xa.shape[0]),
            "positives": int(ya.sum()),
            "negatives": int((ya == 0).sum()),
            "positive_rate": round(float(ya.mean()), 6) if len(ya) else 0.0,
            "videos": sorted({m["video_id"] for m in metas.get(part, [])}),
            "bands": dict(sorted(bands.items())),
            "stroke_distribution": dict(sorted(collections.Counter(
                m["stroke_label"] for m in metas.get(part, [])
                if m["label"] == 1 and m["stroke_label"]).items())),
        }

    os.makedirs(cache_dir, exist_ok=True)
    npz_path = os.path.join(cache_dir, f"{dataset}_contact_{mode}_h{half}.npz")
    np.savez_compressed(npz_path, **npz)
    meta_path = os.path.join(cache_dir, f"{dataset}_contact_{mode}_h{half}_meta.json")
    with io.open(meta_path, "w", encoding="utf-8") as fh:
        json.dump({p: metas.get(p, []) for p in PARTITIONS}, fh)

    manifest = {
        "dataset_version": DATASET_VERSION,
        "source_dataset": dataset,
        "window": CF.schema_dict(mode, half),
        "sampling_policy": {
            "hard_negative_offsets": list(HARD_OFFSETS),
            "guard_frames": guard_note(),
            "medium_stride": MEDIUM_STRIDE,
            "max_medium_per_positive": MAX_MEDIUM_PER_POSITIVE,
            "easy_negatives": "none; in-rally frames already contain the easy cases and "
                              "dead time between rallies would inflate precision without "
                              "teaching localisation",
            "offset_landing_on_another_contact": "dropped, never labelled negative",
        },
        "plan_counts": dict(plan),
        "partitions": counts,
        "total_windows": int(sum(counts[p]["samples"] for p in PARTITIONS)),
        "total_positives": int(sum(counts[p]["positives"] for p in PARTITIONS)),
        "rejected": dict(rej.most_common()),
        "rejected_total": int(sum(rej.values())),
        "per_video": per_video,
        "split_source": os.path.relpath(SPLIT_DIR, ROOT).replace("\\", "/"),
        "split_unit": "video",
        "cache_file": os.path.relpath(npz_path, ROOT).replace("\\", "/"),
        "meta_file": os.path.relpath(meta_path, ROOT).replace("\\", "/"),
        "racket": dict(CF.RACKET_STATUS),
        "fabrication": "none; no window, sample or label was synthesised",
    }
    mpath = os.path.join(cache_dir, f"{dataset}_contact_{mode}_h{half}_manifest.json")
    with io.open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1, ensure_ascii=False)
    manifest["manifest_file"] = os.path.relpath(mpath, ROOT).replace("\\", "/")
    return manifest


def guard_note() -> int:
    return GUARD_FRAMES


def load_cached(mode: str = CF.MODE_OFFLINE, half: int = CF.DEFAULT_HALF,
                dataset: str = CL.BFMD, cache_dir: str = CACHE_DIR,
                with_meta: bool = False) -> Dict[str, Any]:
    npz = os.path.join(cache_dir, f"{dataset}_contact_{mode}_h{half}.npz")
    mpath = os.path.join(cache_dir, f"{dataset}_contact_{mode}_h{half}_manifest.json")
    if not os.path.exists(npz):
        raise DatasetError(
            f"no cached contact windows at {npz}. Build them first:\n"
            f"  python -m src.contact.dataset --mode {mode} --half {half}")
    with np.load(npz) as z:
        arrays = {k: z[k] for k in z.files}
    with io.open(mpath, encoding="utf-8") as fh:
        manifest = json.load(fh)
    out = {"arrays": arrays, "manifest": manifest}
    if with_meta:
        with io.open(os.path.join(cache_dir,
                                 f"{dataset}_contact_{mode}_h{half}_meta.json"),
                     encoding="utf-8") as fh:
            out["meta"] = json.load(fh)
    return out


def verify_no_video_leakage(manifest: Dict[str, Any]) -> Dict[str, Any]:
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
    ap.add_argument("--mode", default=CF.MODE_OFFLINE, choices=list(CF.WINDOW_MODES))
    ap.add_argument("--half", type=int, default=CF.DEFAULT_HALF,
                    help="window half-width; 10/15/20 give 21/31/41 frames")
    ap.add_argument("--dataset", default=CL.BFMD)
    ap.add_argument("--cache-dir", default=CACHE_DIR)
    ap.add_argument("--video", action="append", default=None)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    m = build_dataset(a.mode, a.half, a.dataset, a.cache_dir, a.video)
    leak = verify_no_video_leakage(m)
    print(json.dumps({
        "window": {k: m["window"][k] for k in
                   ("window_mode", "window_length_frames", "uses_future_frames",
                    "feature_count_per_frame", "total_dimensions")},
        "total_windows": m["total_windows"],
        "total_positives": m["total_positives"],
        "partitions": {p: {"samples": m["partitions"][p]["samples"],
                           "positives": m["partitions"][p]["positives"],
                           "positive_rate": m["partitions"][p]["positive_rate"],
                           "videos": len(m["partitions"][p]["videos"]),
                           "bands": m["partitions"][p]["bands"]}
                       for p in PARTITIONS},
        "plan_counts": m["plan_counts"],
        "rejected": m["rejected"],
        "video_leakage": leak,
        "cache_file": m["cache_file"],
    }, indent=1, ensure_ascii=False))
    return 0 if leak["clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
