"""
From annotation export to examples, and the split that keeps matches apart (`doubles_stroke_dataset/1`).

It reads the annotation app's export as files (records.jsonl and export_manifest.json), so nothing
here depends on that app. It writes nothing and opens no video.

WHAT IS AN EXAMPLE
    One event the export itself marks `training_eligible`, with a hitter's track at the contact, a
    label in the approved taxonomy, a contact frame, a match and the video's sha256, annotated and
    reviewed by two different people. Everything else is quarantined with its reasons, counted, and
    never quietly dropped. A dataset's generic hit event is a timing label and never a stroke label.

THE SPLIT
    Matches that share a video's bytes or a declared player are one group, and whole groups go to
    TRAIN, DEV or HELDOUT. Fewer than three groups is refused: a test set made from the training
    matches would say nothing about a new match. `verify_split` checks the result independently.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import random
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = "doubles_stroke_dataset/1"
EXPORT_SCHEMA = "four_player_stroke_annotation_export/2"
PARTITIONS = ("TRAIN", "DEV", "HELDOUT")
SHARES = {"TRAIN": 0.7, "DEV": 0.15, "HELDOUT": 0.15}
_REFERENCE_SOURCES = ("BFMD", "BROADCAST", "SHUTTLESET", "S2_")


class SplitRefused(ValueError):
    """The data cannot be split without leaking a match."""


def load_export(folder: str) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """(manifest, records) of one export folder. A wrong schema raises rather than half-loads."""
    with open(os.path.join(folder, "export_manifest.json"), encoding="utf-8") as fh:
        manifest = json.load(fh)
    if manifest.get("schema") != EXPORT_SCHEMA and manifest.get("schema_version") != EXPORT_SCHEMA:
        raise ValueError("not a %s export" % EXPORT_SCHEMA)
    records = []
    with open(os.path.join(folder, "records.jsonl"), encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                records.append(json.loads(line))
    return manifest, records


def _reference_text(rec: Dict[str, Any]) -> str:
    return json.dumps([rec.get("origin"), rec.get("source_refs")], default=str).upper()


def screen_record(rec: Dict[str, Any], labels: Sequence[str]) -> List[str]:
    """Every reason this event is not a supervised example (empty = it is one)."""
    out = []
    if rec.get("synthetic"):
        out.append("SYNTHETIC")
    if rec.get("training_eligible") is not True:
        out.append("EXPORT_MARKS_IT_INELIGIBLE")
    if not isinstance(rec.get("contact_frame"), int):
        out.append("NO_CONTACT_FRAME")
    if not isinstance(rec.get("hitter_track_id_at_contact"), int):
        out.append("NO_HITTER_TRACK_AT_CONTACT")
    if rec.get("stroke_label") not in labels:
        out.append("LABEL_OUTSIDE_THE_APPROVED_TAXONOMY")
    if not rec.get("match_id"):
        out.append("NO_MATCH_ID")
    if not rec.get("video_sha256"):
        out.append("NO_VIDEO_SHA256")
    annotator, reviewer = rec.get("annotator_id"), rec.get("reviewer_id")
    if not annotator or not reviewer or annotator == reviewer:
        out.append("NOT_INDEPENDENTLY_REVIEWED")
    if any(s in _reference_text(rec) for s in _REFERENCE_SOURCES):
        out.append("REFERENCE_DATASET_LABEL_IS_NOT_GROUND_TRUTH")
    return out


def screen(records: Iterable[Dict[str, Any]], labels: Sequence[str]
           ) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """(examples, {reason: count}). Quarantined events are counted, never lost."""
    examples, reasons = [], collections.Counter()
    for rec in records:
        bad = screen_record(rec, labels)
        if bad:
            reasons.update(bad)
        else:
            examples.append(rec)
    return examples, dict(sorted(reasons.items()))


def independent_groups(examples: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """{match_id: group}: matches sharing video bytes or a declared player are one group."""
    parent: Dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for rec in examples:
        match = "m:" + str(rec["match_id"])
        find(match)
        links = ["v:" + str(rec["video_sha256"])]
        links += ["p:" + str(p) for p in (rec.get("player_ids") or [])]
        for link in links:
            parent[find(match)] = find(link)
    return {str(rec["match_id"]): find("m:" + str(rec["match_id"])) for rec in examples}


def split_by_match(examples: Sequence[Dict[str, Any]], seed: int = 20261102) -> Dict[str, str]:
    """{event_id: partition}, deterministically, moving whole groups only."""
    groups = independent_groups(examples)
    distinct = sorted(set(groups.values()))
    if len(distinct) < len(PARTITIONS):
        raise SplitRefused("%d independent match group(s); at least %d are needed"
                           % (len(distinct), len(PARTITIONS)))
    order = list(distinct)
    random.Random(seed).shuffle(order)
    sizes = collections.Counter(groups[str(r["match_id"])] for r in examples)
    total = float(sum(sizes.values()))
    assignment = {order[0]: "HELDOUT", order[1]: "DEV", order[2]: "TRAIN"}
    have = {p: 0 for p in PARTITIONS}
    for g, p in assignment.items():
        have[p] += sizes[g]
    for g in order[3:]:
        # the partition furthest below its share takes the next group
        p = max(PARTITIONS, key=lambda q: SHARES[q] - have[q] / total)
        assignment[g] = p
        have[p] += sizes[g]
    return {str(r["event_id"]): assignment[groups[str(r["match_id"])]] for r in examples}


def verify_split(examples: Sequence[Dict[str, Any]], split: Dict[str, str]) -> List[str]:
    """Every leak in `split`, checked from the records rather than from how it was made."""
    bad = []
    seen: Dict[str, Dict[str, set]] = {"match_id": collections.defaultdict(set),
                                       "video_sha256": collections.defaultdict(set)}
    players: Dict[str, set] = collections.defaultdict(set)
    for rec in examples:
        p = split.get(str(rec["event_id"]))
        if p not in PARTITIONS:
            bad.append("EVENT_WITHOUT_A_PARTITION:%s" % rec["event_id"])
            continue
        for key in seen:
            seen[key][str(rec[key])].add(p)
        for player in rec.get("player_ids") or []:
            players[str(player)].add(p)
    for key, values in seen.items():
        bad += ["%s_IN_TWO_PARTITIONS" % key.upper() for v in values.values() if len(v) > 1]
    bad += ["PLAYER_IN_TWO_PARTITIONS" for v in players.values() if len(v) > 1]
    used = {split.get(str(r["event_id"])) for r in examples}
    bad += ["PARTITION_EMPTY:%s" % p for p in PARTITIONS if p not in used]
    return sorted(set(bad))


def manifest(examples: Sequence[Dict[str, Any]], split: Dict[str, str], labels: Sequence[str]
             ) -> Dict[str, Any]:
    """What a checkpoint records about its data. Counts and hashes: no path, no player name. The
    player is the annotation's slot (A to D), so every one of the four players is counted."""
    per_class = {p: {c: 0 for c in labels} for p in PARTITIONS}
    per_match: Dict[str, Dict[str, int]] = {}
    per_player: Dict[str, Dict[str, int]] = {}
    for rec in examples:
        per_class[split[str(rec["event_id"])]][rec["stroke_label"]] += 1
        row = per_match.setdefault(str(rec["match_id"]), {c: 0 for c in labels})
        row[rec["stroke_label"]] += 1
        who = per_player.setdefault(str(rec.get("hitter") or "NOT_RECORDED"), {c: 0 for c in labels})
        who[rec["stroke_label"]] += 1
    body = sorted((str(r["event_id"]), split[str(r["event_id"])], r["stroke_label"],
                   str(r["video_sha256"])) for r in examples)
    return {"version": VERSION, "events": len(examples), "labels": list(labels),
            "per_partition_per_class": per_class, "per_match_per_class": per_match,
            "per_player_per_class": dict(sorted(per_player.items())),
            "videos": len({str(r["video_sha256"]) for r in examples}),
            "matches": len(per_match),
            "dataset_sha256": hashlib.sha256(json.dumps(body).encode()).hexdigest()}


def perception_for(video_sha256: str, analysis_dir: Optional[str] = None
                   ) -> Optional[Tuple[Dict[str, Any], List[dict]]]:
    """A stored analysis and its frame records for these bytes, by the digest in the file name."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    folder = analysis_dir or os.path.join(root, "outputs", "analysis")
    prefix = str(video_sha256).lower()[:32]
    if not os.path.isdir(folder):
        return None
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as fh:
            doc = json.load(fh)
        stem = os.path.splitext(os.path.basename(str(doc.get("video") or "")))[0].lower()
        if stem == prefix:
            lines = os.path.join(folder, os.path.splitext(name)[0] + ".jsonl")
            if not os.path.isfile(lines):
                return None
            with open(lines, encoding="utf-8") as fh:
                return doc, [json.loads(x) for x in fh if x.strip()]
    return None
