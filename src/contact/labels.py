"""
Contact label loading and validation (Phases 2 and 3).

WHY BFMD ONLY
    BFMD is the only corpus with a contact instant. Measured: 11,301 of 11,301 BFMD strokes
    carry a `contact_frame`; ShuttleSet22 carries 0 of 52,356 and S2 0 of 1,907. Neither of
    those marks a contact moment - ShuttleSet22's `frame_num` is the stroke's frame and S2's
    `start_frame`/`end_frame` bound a window - so using either as contact ground truth would
    be inventing the label. `load_contacts` refuses them by name.

WHAT IS VALIDATED, AND WHAT IS NOT DISCARDED
    Every contact is checked for video, frame, timestamp, player identity, side, shuttle
    presence, pose availability and racket availability. Nothing is dropped for being
    difficult: every category is counted and reported, and the dataset builder decides
    separately what it can use. A corpus that silently shrinks reports better numbers every
    run.

THE TIMESTAMP CHECK IS REAL
    BFMD is 30 fps and the corpus carries both `contact_frame` and `timestamp_ms`. If they
    disagreed, every temporal threshold downstream would be measured against the wrong
    clock. They are cross-checked here rather than assumed consistent.
"""
from __future__ import annotations

import collections
import io
import json
import math
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ANN = os.path.join(ROOT, "badminton_dataset", "unified", "annotations")
CONTACTS = os.path.join(ANN, "contacts", "contact_annotations.jsonl")
POSE = os.path.join(ANN, "pose", "pose_annotations.jsonl")
SHUTTLE = os.path.join(ANN, "shuttle", "shuttle_trajectories.jsonl")
RACKET_DIR = os.path.join(ANN, "racket")

LABELS_VERSION = "contact_labels/1"
BFMD = "BFMD"
FPS = 30.0

# Corpora that do NOT carry a contact instant, with the measured reason. Named so the
# refusal is specific rather than a blanket policy.
REFUSED_CORPORA = {
    "ShuttleSet22": ("0 of 52,356 strokes carry a contact_frame; `frame_num` is the "
                     "stroke's frame and the source does not label it a contact instant"),
    "S2": ("0 of 1,907 strokes carry a contact_frame; start_frame/end_frame bound a "
           "window and the source marks no contact moment"),
}


class ContactLabelError(ValueError):
    """A label precondition is violated."""


def _jsonl(path: str, video_id: Optional[str] = None) -> Iterable[dict]:
    """
    Stream a JSONL, optionally pre-filtered to one video.

    The substring pre-filter matters: the pose file is 1.5 GB and a full `json.loads` per
    line costs far more than an `in` test that rejects most of them. The parse still decides.
    """
    needle = f'"video_id": "{video_id}"' if video_id else None
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            if needle and needle not in line:
                continue
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if video_id and r.get("video_id") != video_id:
                continue
            yield r


def side_from_notes(notes: Optional[str]) -> Optional[str]:
    """`side=top` / `side=bottom` from a contact annotation's notes field."""
    if not isinstance(notes, str):
        return None
    s = notes.strip()
    if not s.startswith("side="):
        return None
    v = s[5:].strip().lower()
    return v if v in ("top", "bottom") else None


def load_contacts(dataset: str = BFMD, video_id: Optional[str] = None,
                  path: str = CONTACTS) -> List[dict]:
    """Contact annotations for one dataset, sorted by frame. Refuses corpora without one."""
    if dataset in REFUSED_CORPORA:
        raise ContactLabelError(
            f"{dataset} carries no contact instant: {REFUSED_CORPORA[dataset]}. Using it "
            f"as contact ground truth would be inventing the label.")
    out: List[dict] = []
    for r in _jsonl(path, video_id):
        if r.get("dataset") != dataset:
            continue
        cf = r.get("contact_frame")
        if cf is None:
            continue
        out.append({
            "video_id": r.get("video_id"),
            "contact_frame": int(cf),
            "timestamp_ms": r.get("timestamp_ms"),
            "player_id": r.get("player_id"),
            "side": side_from_notes(r.get("notes")),
            "stroke_label": r.get("stroke_label"),
            "rally_id": r.get("rally_id"),
        })
    out.sort(key=lambda d: (d["video_id"] or "", d["contact_frame"]))
    return out


def contacts_by_video(dataset: str = BFMD, path: str = CONTACTS
                      ) -> Dict[str, List[dict]]:
    out: Dict[str, List[dict]] = collections.defaultdict(list)
    for c in load_contacts(dataset, None, path):
        out[c["video_id"]].append(c)
    return dict(out)


def index_shuttle(video_id: str, frames: Optional[Set[int]] = None,
                  path: str = SHUTTLE) -> Dict[int, dict]:
    """
    Per-frame shuttle detections for one video.

    The corpus stores visible detections only and declares `gaps_are_implicit: true`, so an
    absent frame is an absent detection and is left absent. Nothing is interpolated.
    """
    out: Dict[int, dict] = {}
    for r in _jsonl(path, video_id):
        f = r.get("frame_id")
        if not isinstance(f, int):
            continue
        if frames is not None and f not in frames:
            continue
        if r.get("visible") is False:
            continue
        x, y = r.get("x"), r.get("y")
        if not (isinstance(x, (int, float)) and isinstance(y, (int, float))):
            continue
        out[f] = {"x": float(x), "y": float(y), "frame_id": f}
    return out


_POSE_FIELDS = ("bbox", "keypoints_pixels", "visibility", "player_index_in_frame",
                "frame_id")


def index_pose(video_id: str, frames: Optional[Set[int]] = None,
               path: str = POSE) -> Dict[int, List[dict]]:
    """Per-frame pose rows for one video, keeping only the fields the features read."""
    out: Dict[int, List[dict]] = collections.defaultdict(list)
    for r in _jsonl(path, video_id):
        f = r.get("frame_id")
        if not isinstance(f, int):
            continue
        if frames is not None and f not in frames:
            continue
        out[f].append({k: r.get(k) for k in _POSE_FIELDS})
    for f in out:
        out[f].sort(key=lambda r: r.get("player_index_in_frame") or 0)
    return dict(out)


def racket_annotation_state(directory: str = RACKET_DIR) -> Dict[str, Any]:
    """
    Is there any racket annotation to train on? Measured, not assumed.

    This is the fact that decides the feature set: with no racket annotation a supervised
    contact detector cannot use racket features, which is precisely why it cannot inherit
    the racket dependency that breaks the rule-based detector.
    """
    present = os.path.isdir(directory)
    files = sorted(os.listdir(directory)) if present else []
    return {
        "directory": os.path.relpath(directory, ROOT).replace("\\", "/"),
        "directory_exists": present,
        "files": len(files),
        "racket_annotation_available": bool(files),
        "consequence": ("no racket feature can be supervised on this corpus, so the learned "
                        "detector is structurally independent of racket detection"),
    }


# ==================================================================== validation
def validate_video(video_id: str, contacts: Sequence[dict],
                   window: int = 15) -> Dict[str, Any]:
    """
    Validate one video's contacts against the evidence actually on disk.

    `window` is the half-width used to ask whether a temporal window could be built, which
    is the question that decides trainability. Both "any evidence in the window" and "full
    coverage of the window" are reported, because they are different facts.
    """
    frames_needed: Set[int] = set()
    for c in contacts:
        frames_needed.update(range(c["contact_frame"] - window - 2,
                                   c["contact_frame"] + window + 3))
    shuttle = index_shuttle(video_id, frames_needed)
    pose = index_pose(video_id, frames_needed)

    counts = collections.Counter()
    per_stroke = collections.defaultdict(collections.Counter)
    ts_errors: List[float] = []
    invalid: List[dict] = []
    dup = collections.Counter()

    for c in contacts:
        f = c["contact_frame"]
        dup[f] += 1
        lab = c["stroke_label"] or "<none>"
        counts["total"] += 1
        per_stroke[lab]["total"] += 1

        problems: List[str] = []
        if not c["video_id"]:
            problems.append("MISSING_VIDEO_ID")
        if f < 0:
            problems.append("NEGATIVE_FRAME")
        if f - window < 0:
            problems.append("WINDOW_BEFORE_FRAME_ZERO")
        if not c["player_id"]:
            problems.append("MISSING_PLAYER_ID")
        else:
            counts["with_player_id"] += 1
        if c["side"] is None:
            problems.append("MISSING_SIDE")
        else:
            counts["with_side"] += 1
        if not c["stroke_label"]:
            problems.append("MISSING_STROKE_LABEL")

        # ---- timestamp consistency. BFMD is 30 fps; a disagreement here would mean every
        # temporal threshold downstream is measured against the wrong clock.
        ms = c["timestamp_ms"]
        if ms is None:
            problems.append("MISSING_TIMESTAMP")
        else:
            expected = f * 1000.0 / FPS
            err = abs(float(ms) - expected)
            ts_errors.append(err)
            if err > 1000.0 / FPS:          # more than one frame of disagreement
                problems.append("TIMESTAMP_FRAME_MISMATCH")
            else:
                counts["timestamp_consistent"] += 1

        # ---- shuttle
        if f in shuttle:
            counts["shuttle_on_contact_frame"] += 1
            per_stroke[lab]["shuttle_on_contact_frame"] += 1
        else:
            problems.append("NO_SHUTTLE_ON_CONTACT_FRAME")
        win = range(f - window, f + window + 1)
        n_sh = sum(1 for i in win if i in shuttle)
        if n_sh:
            counts["shuttle_any_in_window"] += 1
        if n_sh == 2 * window + 1:
            counts["shuttle_full_window"] += 1

        # ---- pose
        n_po = sum(1 for i in win if i in pose)
        two = sum(1 for i in win if len(pose.get(i, [])) >= 2)
        if f in pose:
            counts["pose_on_contact_frame"] += 1
            per_stroke[lab]["pose_on_contact_frame"] += 1
        else:
            problems.append("NO_POSE_ON_CONTACT_FRAME")
        if n_po:
            counts["pose_any_in_window"] += 1
        if n_po == 2 * window + 1:
            counts["pose_full_window"] += 1
        if two == 2 * window + 1:
            counts["two_players_full_window"] += 1

        # ---- trainability: what the dataset builder will actually require
        trainable = (f - window >= 0 and n_po > 0 and n_sh > 0 and c["side"] is not None)
        if trainable:
            counts["trainable"] += 1
            per_stroke[lab]["trainable"] += 1
        else:
            counts["not_trainable"] += 1

        if problems:
            counts["with_problems"] += 1
            for p in problems:
                counts[f"problem:{p}"] += 1
            if len(invalid) < 40:
                invalid.append({"contact_frame": f, "stroke_label": c["stroke_label"],
                                "problems": problems})
        else:
            counts["fully_valid"] += 1

    dups = {f: n for f, n in dup.items() if n > 1}
    ts_errors.sort()
    return {
        "video_id": video_id,
        "contacts": len(contacts),
        "counts": dict(counts),
        "duplicate_contact_frames": len(dups),
        "duplicate_examples": dict(list(dups.items())[:5]),
        "timestamp_error_ms": {
            "max": round(ts_errors[-1], 3) if ts_errors else None,
            "median": round(ts_errors[len(ts_errors) // 2], 3) if ts_errors else None,
        },
        "per_stroke": {k: dict(v) for k, v in sorted(per_stroke.items())},
        "invalid_examples": invalid,
        "shuttle_frames_indexed": len(shuttle),
        "pose_frames_indexed": len(pose),
    }


def validate_all(dataset: str = BFMD, window: int = 15,
                 videos: Optional[Sequence[str]] = None,
                 verbose: bool = True) -> Dict[str, Any]:
    """Validate every video. Aggregates without hiding the per-video detail."""
    import sys

    by_video = contacts_by_video(dataset)
    if videos:
        keep = set(videos)
        by_video = {k: v for k, v in by_video.items() if k in keep}
    per_video = []
    agg = collections.Counter()
    per_stroke = collections.defaultdict(collections.Counter)
    for vid in sorted(by_video):
        if verbose:
            print(f"  validating {vid[:56]:56s} {len(by_video[vid]):5d} contacts",
                  file=sys.stderr, flush=True)
        r = validate_video(vid, by_video[vid], window)
        per_video.append(r)
        for k, v in r["counts"].items():
            agg[k] += v
        for lab, c in r["per_stroke"].items():
            for k, v in c.items():
                per_stroke[lab][k] += v

    total = agg["total"] or 1
    return {
        "labels_version": LABELS_VERSION,
        "dataset": dataset,
        "window_half_width": window,
        "videos": len(per_video),
        "total_contacts": agg["total"],
        "aggregate": dict(agg),
        "rates": {
            "fully_valid": round(agg["fully_valid"] / total, 6),
            "trainable": round(agg["trainable"] / total, 6),
            "shuttle_on_contact_frame": round(agg["shuttle_on_contact_frame"] / total, 6),
            "pose_on_contact_frame": round(agg["pose_on_contact_frame"] / total, 6),
            "with_player_id": round(agg["with_player_id"] / total, 6),
            "with_side": round(agg["with_side"] / total, 6),
            "timestamp_consistent": round(agg["timestamp_consistent"] / total, 6),
        },
        "per_stroke": {k: dict(v) for k, v in sorted(per_stroke.items())},
        "racket": racket_annotation_state(),
        "refused_corpora": REFUSED_CORPORA,
        "per_video": per_video,
        "nothing_discarded": ("every contact is counted in some category; the dataset "
                             "builder decides separately what it can use and reports its "
                             "own rejections"),
    }
