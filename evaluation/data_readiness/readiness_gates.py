"""
Whether a first-party dataset may be used, and how to split it without leakage.

A dataset is not eligible because annotations exist. `evaluate` checks every gate and returns
the list of gates that failed; one failure is NOT_READY. It reads the records it is given and
decides nothing about rights itself: a rights status is whatever the reviewer recorded.

`split` assigns whole sessions to partitions, deterministically, and `leakage` proves a split
has none. Both work on record dictionaries, so they can be tested without any footage.
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence

READY, NOT_READY = "READY", "NOT_READY"

USE_ANNOTATION, USE_EVALUATION, USE_TRAINING, USE_COMMERCIAL = (
    "annotation", "evaluation", "training", "commercial")
STATUS_FOR_USE = {USE_ANNOTATION: "ANNOTATION_AUTHORIZED",
                  USE_EVALUATION: "EVALUATION_AUTHORIZED",
                  USE_TRAINING: "TRAINING_AUTHORIZED",
                  USE_COMMERCIAL: "COMMERCIAL_USE_AUTHORIZED"}
BLOCKING_STATUSES = ("WITHDRAWN", "RESTRICTED", "PENDING_REVIEW")

# Fewer independent sessions than this and a benchmark's result says little about another
# session. A declared floor for "limited", not a tuned value.
MIN_INDEPENDENT_GROUPS = 5
MIN_AGREEMENT = {"label_agreement": 0.80, "event_timing": 0.80, "box_iou": 0.80,
                 "identity_agreement": 0.90, "rally_boundary": 0.80}

PARTITIONS = ("train", "validation", "test")


def _video_gates(video: Dict[str, Any], use: str) -> List[str]:
    failed = []
    statuses = set(video.get("statuses") or [])
    if not video.get("sha256") or len(str(video.get("sha256"))) != 64:
        failed.append("HASH_MISSING")
    if not video.get("session_id"):
        failed.append("SESSION_ID_MISSING")
    if not video.get("recording_owner"):
        failed.append("RECORDING_OWNER_MISSING")
    if not video.get("provenance_record"):
        failed.append("PROVENANCE_RECORD_MISSING")
    participants = video.get("participants") or []
    if not participants:
        failed.append("NO_PARTICIPANTS_LISTED")
    for participant in participants:
        if not participant.get("consent_document_reference"):
            failed.append("CONSENT_REFERENCE_MISSING")
            break
    for blocking in BLOCKING_STATUSES:
        if blocking in statuses:
            failed.append("STATUS_" + blocking)
    if "RECORDING_AUTHORIZED" not in statuses:
        failed.append("RECORDING_NOT_AUTHORIZED")
    needed = STATUS_FOR_USE.get(use)
    if needed is None:
        failed.append("UNKNOWN_USE")
    elif needed not in statuses:
        # no status implies another: training authorisation does not grant evaluation
        failed.append(needed.replace("_AUTHORIZED", "") + "_NOT_AUTHORIZED")
    if use not in (video.get("allowed_uses") or []):
        failed.append("USE_NOT_IN_ALLOWED_USES")
    if not video.get("reviewer_decision"):
        failed.append("NO_REVIEWER_DECISION")
    return failed


def evaluate(dataset: Dict[str, Any], use: str) -> Dict[str, Any]:
    """
    Every readiness gate for using `dataset` for `use`. The dataset record:

        {"dataset_version": str, "videos": [video...], "annotation": {...}, "split": {...}}
    """
    failed: List[Dict[str, Any]] = []
    videos = dataset.get("videos") or []
    if not dataset.get("dataset_version"):
        failed.append({"gate": "DATASET_VERSION_MISSING"})
    if not videos:
        failed.append({"gate": "NO_VIDEOS"})
    hashes = [v.get("sha256") for v in videos if v.get("sha256")]
    if len(hashes) != len(set(hashes)):
        failed.append({"gate": "DUPLICATE_VIDEO_HASH"})
    for video in videos:
        for gate in _video_gates(video, use):
            failed.append({"gate": gate, "video": video.get("recording_id")})

    annotation = dataset.get("annotation") or {}
    if use in (USE_EVALUATION, USE_TRAINING, USE_COMMERCIAL):
        if len(set(annotation.get("annotators") or [])) < 2:
            failed.append({"gate": "FEWER_THAN_TWO_INDEPENDENT_ANNOTATORS"})
        if not annotation.get("independent"):
            failed.append({"gate": "ANNOTATORS_NOT_INDEPENDENT"})
        if not annotation.get("adjudicator"):
            failed.append({"gate": "NO_ADJUDICATOR"})
        elif annotation.get("adjudicator") in (annotation.get("annotators") or []):
            failed.append({"gate": "ADJUDICATOR_IS_AN_ANNOTATOR"})
        if annotation.get("open_disagreements", 1):
            failed.append({"gate": "UNRESOLVED_DISAGREEMENTS",
                           "count": annotation.get("open_disagreements")})
        if not annotation.get("ground_truth_version"):
            failed.append({"gate": "GROUND_TRUTH_VERSION_MISSING"})
        agreement = annotation.get("agreement") or {}
        for metric, floor in MIN_AGREEMENT.items():
            if metric in (annotation.get("required_agreement") or MIN_AGREEMENT):
                value = agreement.get(metric)
                if value is None:
                    failed.append({"gate": "AGREEMENT_NOT_MEASURED", "metric": metric})
                elif value < floor:
                    failed.append({"gate": "AGREEMENT_BELOW_FLOOR", "metric": metric,
                                   "value": value, "floor": floor})

    groups = sorted({v.get("session_id") for v in videos if v.get("session_id")})
    limited = len(groups) < MIN_INDEPENDENT_GROUPS
    split = dataset.get("split")
    if split is not None:
        found = leakage(videos, split)
        for problem in found["problems"]:
            failed.append({"gate": "SPLIT_" + problem["kind"], **{k: v for k, v in
                                                                  problem.items() if k != "kind"}})
    elif use in (USE_TRAINING, USE_COMMERCIAL):
        failed.append({"gate": "NO_SPLIT_DEFINED"})
    return {"use": use, "state": NOT_READY if failed else READY, "failed_gates": failed,
            "independent_groups": len(groups),
            "benchmark_scope": "LIMITED" if limited else "ADEQUATE",
            "scope_note": ("fewer than %d independent sessions: a result on this set must be "
                           "reported as limited" % MIN_INDEPENDENT_GROUPS) if limited else None}


# ------------------------------------------------------------------ splitting
def split(videos: Sequence[Dict[str, Any]], seed: str = "split-v1",
          fractions: Optional[Dict[str, float]] = None) -> Dict[str, str]:
    """
    Assign every SESSION, never a frame or a clip, to one partition. Deterministic: the same
    sessions and seed always give the same split. Sessions that share a participant are tied
    together first, so a person never appears on both sides.
    """
    fractions = fractions or {"train": 0.6, "validation": 0.2, "test": 0.2}
    parent: Dict[str, str] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_participant: Dict[str, str] = {}
    by_match: Dict[str, str] = {}
    for video in videos:
        session = video.get("session_id")
        if not session:
            continue
        find(session)
        # two sessions that hold the same real match (two cameras, a split file) stay together
        match = video.get("match_uid")
        if match:
            if match in by_match:
                parent[find(session)] = find(by_match[match])
            else:
                by_match[match] = session
        for participant in video.get("participants") or []:
            pid = participant.get("participant_id")
            if not pid:
                continue
            if pid in by_participant:
                parent[find(session)] = find(by_participant[pid])
            else:
                by_participant[pid] = session
    groups: Dict[str, List[str]] = {}
    for session in list(parent):
        groups.setdefault(find(session), []).append(session)
    ordered = sorted(groups, key=lambda g: hashlib.sha256(
        (seed + "|" + "|".join(sorted(groups[g]))).encode("utf-8")).hexdigest())
    out: Dict[str, str] = {}
    total = len(ordered)
    bounds, running = [], 0.0
    for name in PARTITIONS:
        running += fractions.get(name, 0.0)
        bounds.append((name, running))
    for index, group in enumerate(ordered):
        position = (index + 0.5) / total if total else 0.0
        partition = next((name for name, upper in bounds if position <= upper + 1e-9),
                         PARTITIONS[0])
        for session in groups[group]:
            out[session] = partition
    return out


def leakage(videos: Sequence[Dict[str, Any]], assignment: Dict[str, str]) -> Dict[str, Any]:
    """Every way a split can leak. An empty `problems` list means none was found."""
    problems: List[Dict[str, Any]] = []
    by_partition: Dict[str, Dict[str, set]] = {}
    for video in videos:
        session = video.get("session_id")
        partition = assignment.get(session)
        if partition is None:
            problems.append({"kind": "SESSION_UNASSIGNED", "session": session})
            continue
        if partition not in PARTITIONS:
            problems.append({"kind": "UNKNOWN_PARTITION", "session": session,
                             "partition": partition})
            continue
        slot = by_partition.setdefault(partition, {"matches": set(), "participants": set(),
                                                   "hashes": set(), "sources": set(),
                                                   "near": set(), "match_ids": set(),
                                                   "label_sets": set()})
        slot["matches"].add((session, video.get("match_id")))
        # `match_uid` identifies one real match across sessions and files. (`match_id` is
        # the match's number inside its own session and repeats between sessions.)
        if video.get("match_uid"):
            slot["match_ids"].add(video["match_uid"])
        if video.get("label_set_id"):
            slot["label_sets"].add(video["label_set_id"])
        slot["hashes"].add(video.get("sha256"))
        slot["sources"].add(video.get("derived_from") or video.get("sha256"))
        for participant in video.get("participants") or []:
            if participant.get("participant_id"):
                slot["participants"].add(participant["participant_id"])
        for group in video.get("near_duplicate_groups") or []:
            slot["near"].add(group)
        if partition != "train" and USE_TRAINING in (video.get("used_for") or []):
            problems.append({"kind": "EVALUATION_VIDEO_USED_FOR_TRAINING",
                             "video": video.get("recording_id")})
        if partition == "test" and video.get("used_for_tuning"):
            problems.append({"kind": "TEST_SET_USED_FOR_TUNING",
                             "video": video.get("recording_id")})
    names = [p for p in PARTITIONS if p in by_partition]
    for i, first in enumerate(names):
        for second in names[i + 1:]:
            a, b = by_partition[first], by_partition[second]
            for kind, key in (("SAME_VIDEO_IN_TWO_PARTITIONS", "hashes"),
                              ("SAME_PARTICIPANT_IN_TWO_PARTITIONS", "participants"),
                              ("AUGMENTED_COPY_CROSSES_PARTITIONS", "sources"),
                              ("NEAR_DUPLICATE_CROSSES_PARTITIONS", "near"),
                              # one match recorded as two sessions (two cameras, two files)
                              ("SAME_MATCH_IN_TWO_PARTITIONS", "match_ids"),
                              # one set of labels may not be both trained on and scored against
                              ("EVALUATION_LABELS_REUSED_IN_TRAINING" if first == "train"
                               else "LABEL_SET_IN_TWO_PARTITIONS", "label_sets")):
                shared = {x for x in a[key] & b[key] if x is not None}
                if shared:
                    problems.append({"kind": kind, "partitions": [first, second],
                                     "shared": sorted(map(str, shared))})
    counts = {name: len({m[0] for m in by_partition[name]["matches"]}) for name in names}
    return {"problems": problems, "sessions_per_partition": counts,
            "clean": not problems}
