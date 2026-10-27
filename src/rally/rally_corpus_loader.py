"""
Real rally boundaries, with provenance preserved, and the join that binds contacts to them.

WHAT THIS FIXES
    Two things the audit measured.

    1. `src/eval/rally_corpus.scan_for_rally_labels` could not see `.jsonl`, so the
       6,209-interval rally corpus was invisible to every audit that asked whether ground
       truth exists. That is fixed in the scanner itself; this module is what actually
       READS the corpus.

    2. The stroke and rally `rally_id` namespaces do not join. Measured: BFMD strokes use
       `g1_r0` and rallies use `game1_r0`, intersection 0 of 1,058 across 12 of 12 videos;
       S2 strokes use `set1.csv::1` and rallies use `1_01_00`, intersection 0 of 207.

       The join used here is FRAME CONTAINMENT: a contact belongs to the rally whose
       [start_frame, end_frame] contains it. It depends on no id string convention and it
       was measured at 11,301 of 11,301 = 100.00% on BFMD, with zero contacts falling
       outside every interval. The id-normalisation rules are kept as a cross-check
       (`normalise_rally_id` maps g<N>_r<M> -> game<N>_r<M>, verified 1,053 / 1,053).

PROVENANCE IS NOT FLATTENED
    BFMD (1,058) and S2 (207) boundaries come from the source annotation and are
    `ground_truth`. ShuttleSet22's 4,944 are the first and last stroke frame of each rally,
    which the converter itself documents as "a narrower span than the rally" - they are
    `derived` and are never pooled with the other two for boundary evaluation.

WINNERS ARE NOT INFERRED
    `load_rally_outcomes` reads explicit winner labels and keeps `winner_ground_truth`
    separate from anything a rule might compute. Nothing here derives a winner from the
    last player to touch the shuttle.
"""
from __future__ import annotations

import collections
import io
import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.rally import (BOUNDARY_DERIVED, BOUNDARY_GROUND_TRUTH, BOUNDARY_PREDICTED)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ANN = os.path.join(ROOT, "badminton_dataset", "unified", "annotations")
RALLIES = os.path.join(ANN, "rallies", "rally_annotations.jsonl")
OUTCOMES = os.path.join(ANN, "outcomes", "rally_outcomes.jsonl")
CONTACTS = os.path.join(ANN, "contacts", "contact_annotations.jsonl")
STROKES = os.path.join(ANN, "strokes", "stroke_annotations.jsonl")
SPLIT_DIR = os.path.join(ROOT, "badminton_dataset", "unified", "splits")

LOADER_VERSION = "rally_corpus_loader/1"

# Which datasets publish a boundary the SOURCE stated, rather than one computed here.
# Measured from the `source` field of every rally row.
SOURCE_BOUNDARY_PROVENANCE = {
    "BFMD": BOUNDARY_GROUND_TRUTH,       # metadata.games.*.rallies frame intervals + ms
    "S2": BOUNDARY_GROUND_TRUTH,         # RallySeg.csv Start/End frames
    "ShuttleSet22": BOUNDARY_DERIVED,    # min/max stroke frame_num; narrower than a rally
}


class RallyCorpusError(ValueError):
    """A rally corpus precondition is violated."""


def _jsonl(path: str, video_id: Optional[str] = None) -> Iterable[dict]:
    """Stream a JSONL, optionally pre-filtered to one video by substring."""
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


# ---------------------------------------------------------------- id reconciliation
_BFMD_STROKE_ID = re.compile(r"^g(\d+)_r(\d+)$")
_S2_STROKE_ID = re.compile(r"^set(\d+)\.csv::(\d+)$")


def normalise_rally_id(dataset: str, rally_id: Optional[str]) -> Optional[str]:
    """
    Map a STROKE-side rally id into the RALLY-side namespace where a rule exists.

    BFMD: `g<N>_r<M>` -> `game<N>_r<M>`, verified 1,053 of 1,053.
    S2:   no string rule exists - the rally side uses a score triple (`1_01_00`) that the
          stroke side does not carry, so this returns None and the caller must fall back to
          frame containment. Returning a guess here would silently mis-bind strokes.
    """
    if not rally_id:
        return None
    if dataset == "BFMD":
        m = _BFMD_STROKE_ID.match(str(rally_id))
        if m:
            return f"game{m.group(1)}_r{m.group(2)}"
        return str(rally_id)
    if dataset == "ShuttleSet22":
        return str(rally_id)          # already joins, measured 4,944 / 4,944
    return None


class RallyInterval:
    """One annotated rally. Immutable."""

    __slots__ = ("dataset", "video_id", "rally_id", "start_frame", "end_frame",
                 "start_ms", "end_ms", "boundary_source", "source", "shot_count")

    def __init__(self, row: dict):
        self.dataset = row.get("dataset")
        self.video_id = row.get("video_id")
        self.rally_id = row.get("rally_id")
        self.start_frame = row.get("start_frame")
        self.end_frame = row.get("end_frame")
        self.start_ms = row.get("start_timestamp_ms")
        self.end_ms = row.get("end_timestamp_ms")
        self.shot_count = row.get("shot_count")
        src = str(row.get("source") or "")
        # The row's own `source` decides, not a per-dataset assumption: a `derived:` prefix
        # is the converter saying it computed the value.
        self.boundary_source = (BOUNDARY_DERIVED if src.startswith("derived:")
                                else SOURCE_BOUNDARY_PROVENANCE.get(self.dataset,
                                                                    BOUNDARY_DERIVED))
        self.source = src

    @property
    def frames(self) -> Optional[Tuple[int, int]]:
        if isinstance(self.start_frame, int) and isinstance(self.end_frame, int):
            return (self.start_frame, self.end_frame)
        return None

    def contains(self, frame: int) -> bool:
        f = self.frames
        return bool(f and f[0] <= int(frame) <= f[1])

    def duration_ms(self, fps: float = 30.0) -> Optional[float]:
        if self.start_ms is not None and self.end_ms is not None:
            return float(self.end_ms) - float(self.start_ms)
        f = self.frames
        if f and fps > 0:
            return (f[1] - f[0]) * 1000.0 / fps
        return None

    def seconds(self, fps: float = 30.0) -> Optional[Tuple[float, float]]:
        """Interval in SECONDS, which is what boundary metrics compare."""
        if self.start_ms is not None and self.end_ms is not None:
            return (float(self.start_ms) / 1000.0, float(self.end_ms) / 1000.0)
        f = self.frames
        if f and fps > 0:
            return (f[0] / fps, f[1] / fps)
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {"dataset": self.dataset, "video_id": self.video_id,
                "rally_id": self.rally_id, "start_frame": self.start_frame,
                "end_frame": self.end_frame, "start_timestamp_ms": self.start_ms,
                "end_timestamp_ms": self.end_ms,
                "boundary_source": self.boundary_source, "source": self.source}


def load_rally_intervals(dataset: Optional[str] = None,
                         video_id: Optional[str] = None,
                         path: str = RALLIES) -> List[RallyInterval]:
    """Annotated rally intervals, sorted by start frame."""
    if not os.path.exists(path):
        raise RallyCorpusError(f"no rally annotations at {path}")
    out = []
    for r in _jsonl(path, video_id):
        if dataset and r.get("dataset") != dataset:
            continue
        out.append(RallyInterval(r))
    out.sort(key=lambda i: (i.video_id or "", i.start_frame
                            if isinstance(i.start_frame, int) else 0))
    return out


def load_rally_outcomes(dataset: Optional[str] = None,
                        video_id: Optional[str] = None,
                        path: str = OUTCOMES) -> Dict[Tuple[str, str], dict]:
    """
    Explicit rally outcomes keyed by (video_id, rally_id).

    `winner_ground_truth` is populated ONLY when the source states the winner explicitly.
    Where the corpus computed it from a score delta the row carries
    `winner_is_derived: true`, and it lands in `winner_derived` instead. The two are never
    merged - Phase 15 requires the distinction survive.
    """
    out: Dict[Tuple[str, str], dict] = {}
    if not os.path.exists(path):
        return out
    for r in _jsonl(path, video_id):
        if dataset and r.get("dataset") != dataset:
            continue
        derived = bool(r.get("winner_is_derived"))
        w = r.get("winner") or r.get("winning_player_id")
        out[(r.get("video_id"), r.get("rally_id"))] = {
            "winner_ground_truth": None if derived else w,
            "winner_derived": w if derived else None,
            "winner_predicted": None,
            "winner_source": r.get("winner_source"),
            "winner_is_derived": derived,
            "ending_shot": r.get("ending_shot"),
            "fault_type": r.get("fault_type"),
            "shot_count": r.get("shot_count"),
        }
    return out


def load_contacts(dataset: str = "BFMD", video_id: Optional[str] = None,
                  path: str = CONTACTS) -> List[dict]:
    """Labelled contacts for one video, sorted by contact frame."""
    from src.stroke.court_frame import side_from_notes
    out = []
    for r in _jsonl(path, video_id):
        if r.get("dataset") != dataset or r.get("contact_frame") is None:
            continue
        out.append({
            "video_id": r.get("video_id"),
            "contact_frame": int(r["contact_frame"]),
            "timestamp_ms": r.get("timestamp_ms"),
            "player_id": r.get("player_id"),
            "side": side_from_notes(r.get("notes")),
            "source_stroke_label": r.get("stroke_label"),
            "source_rally_id": r.get("rally_id"),
        })
    out.sort(key=lambda d: d["contact_frame"])
    return out


# ---------------------------------------------------------------- the join
def bind_contacts_to_rallies(contacts: Sequence[dict],
                             intervals: Sequence[RallyInterval]) -> Dict[str, Any]:
    """
    Bind each contact to the rally interval that CONTAINS its frame.

    Frame containment rather than id matching, because the ids do not join and containment
    was measured at 100.00% on BFMD. A contact inside two overlapping intervals is reported
    as ambiguous rather than assigned to the first - overlapping rallies would be an
    annotation defect and hiding it would make the defect permanent.
    """
    by_video: Dict[str, List[RallyInterval]] = collections.defaultdict(list)
    for iv in intervals:
        if iv.frames:
            by_video[iv.video_id].append(iv)
    for v in by_video.values():
        v.sort(key=lambda i: i.start_frame)

    bound: Dict[str, List[dict]] = collections.defaultdict(list)
    unbound: List[dict] = []
    ambiguous: List[dict] = []
    id_agreements = 0
    id_disagreements = 0
    id_unavailable = 0
    for c in contacts:
        hits = [iv for iv in by_video.get(c["video_id"], [])
                if iv.contains(c["contact_frame"])]
        if not hits:
            unbound.append(c)
            continue
        if len(hits) > 1:
            ambiguous.append({"contact_frame": c["contact_frame"],
                              "video_id": c["video_id"],
                              "rally_ids": [h.rally_id for h in hits]})
            continue
        iv = hits[0]
        bound[iv.rally_id].append(c)
        # Cross-check the id rule against the containment result, and count both ways.
        norm = normalise_rally_id(iv.dataset, c.get("source_rally_id"))
        if norm is None:
            id_unavailable += 1
        elif norm == iv.rally_id:
            id_agreements += 1
        else:
            id_disagreements += 1

    return {
        "loader_version": LOADER_VERSION,
        "join_method": "frame_containment",
        "bound": dict(bound),
        "bound_contacts": sum(len(v) for v in bound.values()),
        "rallies_with_contacts": len(bound),
        "unbound_contacts": unbound,
        "unbound_count": len(unbound),
        "ambiguous_contacts": ambiguous,
        "ambiguous_count": len(ambiguous),
        "containment_rate": round(sum(len(v) for v in bound.values())
                                  / max(1, len(contacts)), 6),
        "id_rule_cross_check": {
            "agreements": id_agreements,
            "disagreements": id_disagreements,
            "no_id_rule_available": id_unavailable,
            "note": ("the id rule is a cross-check only; frame containment decides. "
                     "S2 has no string rule, so its contacts land in "
                     "no_id_rule_available."),
        },
    }


# ---------------------------------------------------------------- splits
def load_splits(directory: str = SPLIT_DIR) -> Dict[str, List[Tuple[str, str]]]:
    out: Dict[str, List[Tuple[str, str]]] = {}
    for name in ("train", "val", "test", "unseen_video_test"):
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


def videos_for(partition: str, dataset: str = "BFMD",
               directory: str = SPLIT_DIR) -> List[str]:
    return [v for (d, v) in load_splits(directory).get(partition, []) if d == dataset]


def corpus_summary(path: str = RALLIES) -> Dict[str, Any]:
    """Per-dataset rally inventory with provenance. Counts, not claims."""
    per: Dict[str, dict] = {}
    for iv in load_rally_intervals(path=path):
        e = per.setdefault(iv.dataset, {
            "rallies": 0, "videos": set(), "with_frames": 0, "with_ms": 0,
            "ground_truth": 0, "derived": 0, "durations_ms": []})
        e["rallies"] += 1
        e["videos"].add(iv.video_id)
        if iv.frames:
            e["with_frames"] += 1
        if iv.start_ms is not None and iv.end_ms is not None:
            e["with_ms"] += 1
        e[("ground_truth" if iv.boundary_source == BOUNDARY_GROUND_TRUTH
           else "derived")] += 1
        d = iv.duration_ms()
        if d is not None:
            e["durations_ms"].append(d)
    out = {}
    for ds, e in per.items():
        dur = sorted(e["durations_ms"])
        out[ds] = {
            "rallies": e["rallies"], "videos": len(e["videos"]),
            "with_frame_boundaries": e["with_frames"],
            "with_ms_boundaries": e["with_ms"],
            "boundary_ground_truth": e["ground_truth"],
            "boundary_derived": e["derived"],
            "usable_for_boundary_evaluation": e["ground_truth"] > 0,
            "duration_ms": {
                "min": dur[0] if dur else None,
                "median": dur[len(dur) // 2] if dur else None,
                "max": dur[-1] if dur else None} if dur else None,
        }
    return {"loader_version": LOADER_VERSION, "datasets": out,
            "total_rallies": sum(v["rallies"] for v in out.values()),
            "total_ground_truth": sum(v["boundary_ground_truth"] for v in out.values()),
            "total_derived": sum(v["boundary_derived"] for v in out.values()),
            "note": ("derived boundaries are the first and last stroke frame, which the "
                     "converter documents as a narrower span than the rally. They are "
                     "never pooled with source-stated boundaries for evaluation.")}
