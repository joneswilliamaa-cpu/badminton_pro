"""
ShuttleSet22 loader: raw CSVs -> audited stroke records, with the approved label policy.

THE LABEL POLICY IS READ, NOT DECIDED
    `reports/label_review/shuttleset22_label_decisions.json` holds the decisions a named
    human recorded. This module applies them and refuses to run if a label under review
    has no decision. It contains no default handling for an undecided label, because a
    default here would quietly become the policy.

WHAT IS PRESERVED
    Every record keeps its stable sample id, its source file, match, set, rally, ball
    round, frame number, player slot and the ORIGINAL label string. Excluded rows are
    returned alongside the kept ones with an exclusion reason - never dropped on the
    floor, because a corpus that shrinks silently reports better numbers every run.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA_DIR = os.path.join(HERE, "data", "shuttleset22")
LABEL_DECISIONS = os.path.join(HERE, "reports", "label_review",
                               "shuttleset22_label_decisions.json")

SAMPLE_ID_PREFIX = "ss22-"
LOADER_VERSION = "shuttleset22_loader/1"

KEEP_AS_CLASS = "KEEP_AS_ITS_OWN_CLASS"
EXCLUDE = "EXCLUDE_FROM_TRAINING"
MAP_TO_CANONICAL = "MAP_TO_CANONICAL_CLASS"
AUXILIARY = "KEEP_AS_AUXILIARY_UNKNOWN"
DEFER = "PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW"


class LabelPolicyError(RuntimeError):
    """Refusal to load a corpus whose label policy is incomplete."""


def sample_id(match: str, set_file: str, rally: Any, ball_round: Any,
              frame: Any = None) -> str:
    """
    Content-derived and stable: a re-sort must not rename a sample.

    `frame` is part of the key because match|set|rally|ball_round is NOT unique in this
    corpus - set3.csv of the Ginting/Gemke match carries two rows for rally 25,
    ball_round 1, 964 frames apart. Without the frame they collide, and a collision means
    two different strokes share an identity in every manifest and split downstream.
    """
    joined = "|".join(str(p) for p in (match, set_file, rally, ball_round, frame))
    return SAMPLE_ID_PREFIX + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _rows(path: str) -> List[dict]:
    # utf-8-sig: the published CSVs carry a BOM, and without it "id" never matches.
    with io.open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def load_label_policy(path: str = LABEL_DECISIONS) -> Dict[str, Any]:
    """
    The approved policy. Raises when a label under review has no decision, or when the
    decision is to defer - "review it later" is an answer, not a resolution.
    """
    if not os.path.exists(path):
        raise LabelPolicyError(f"no label policy at {path}")
    with io.open(path, encoding="utf-8") as handle:
        record = json.load(handle)
    if not record.get("policy_approved"):
        raise LabelPolicyError("the label policy is not approved")

    policy, deferred = {}, []
    for row in record.get("labels") or []:
        label = row.get("exact_original_spelling")
        decision = row.get("reviewer_decision")
        if not decision:
            raise LabelPolicyError(f"{label!r} has no recorded decision")
        if decision == DEFER:
            deferred.append(label)
        policy[label] = {"decision": decision,
                         "decided_by": row.get("decided_by"),
                         "decided_at": row.get("decided_at"),
                         "canonical_class": row.get("canonical_class")}
    if deferred:
        raise LabelPolicyError(
            f"{deferred} deferred to manual review; the corpus cannot be built until "
            f"each is resolved")
    return policy


def load_strokes(data_dir: str = DATA_DIR) -> Dict[str, Any]:
    """Every stroke in the corpus, joined to its match metadata."""
    match_rows = _rows(os.path.join(data_dir, "match.csv"))
    by_video = {m.get("video"): m for m in match_rows}

    set_root = os.path.join(data_dir, "set")
    if not os.path.isdir(set_root):
        raise FileNotFoundError(
            f"{set_root} is absent. Fetch first:\n"
            f"  python scripts/fetch_shuttleset.py --out {data_dir} "
            f"--dataset ShuttleSet22")

    strokes, files = [], []
    for folder in sorted(os.listdir(set_root)):
        directory = os.path.join(set_root, folder)
        if not os.path.isdir(directory):
            continue
        meta = by_video.get(folder, {})
        for name in sorted(os.listdir(directory)):
            if not name.endswith(".csv"):
                continue
            path = os.path.join(directory, name)
            files.append({"match_id": folder, "set_file": name,
                          "bytes": os.path.getsize(path)})
            for line, row in enumerate(_rows(path), start=2):
                rally = row.get("rally")
                strokes.append({
                    "sample_id": sample_id(folder, name, rally,
                                           row.get("ball_round"),
                                           row.get("frame_num")),
                    "match_id": folder,
                    "set_file": name,
                    "source_path": os.path.join("set", folder, name).replace("\\", "/"),
                    "source_line": line,
                    "source_rally_key": rally,
                    "ball_round": row.get("ball_round"),
                    "frame_num": row.get("frame_num"),
                    "time": row.get("time"),
                    "player_slot": row.get("player"),
                    "original_label": row.get("type"),
                    "winner_name": meta.get("winner"),
                    "loser_name": meta.get("loser"),
                    "tournament": meta.get("tournament"),
                    "year": meta.get("year"),
                    "_raw": row,
                })
    return {"strokes": strokes, "files": files, "matches": match_rows,
            "loader_version": LOADER_VERSION}


def resolve_player(record: dict) -> Optional[str]:
    """
    The A/B slot resolved to a person.

    The ShuttleSet22 README states player A is the match WINNER. A split on the slot
    column isolates nobody, so this join is what makes a player-disjoint split possible
    at all.
    """
    slot = (record.get("player_slot") or "").strip().upper()
    if slot == "A":
        return record.get("winner_name")
    if slot == "B":
        return record.get("loser_name")
    return None


def apply_label_policy(strokes: Sequence[dict],
                       policy: Dict[str, Any]) -> Dict[str, Any]:
    """
    Split the corpus into kept and excluded records under the approved policy.

    A label with no decision and no policy entry is KEPT and counted as an ordinary
    class, because every label in this corpus that is not under review is a published
    stroke type. A label under review is handled exactly as recorded.
    """
    kept, excluded, auxiliary = [], [], []
    actions = collections.Counter()
    for record in strokes:
        label = record.get("original_label")
        entry = policy.get(label)
        if not label:
            record = dict(record, exclusion_reason="EMPTY_LABEL",
                          applied_action="EXCLUDED")
            excluded.append(record)
            actions["EMPTY_LABEL"] += 1
            continue
        if entry is None:
            record = dict(record, training_label=label, applied_action="KEPT_AS_IS")
            kept.append(record)
            actions["KEPT_AS_IS"] += 1
            continue

        decision = entry["decision"]
        if decision == EXCLUDE:
            excluded.append(dict(record, exclusion_reason=decision,
                                 applied_action="EXCLUDED",
                                 decided_by=entry["decided_by"]))
            actions[decision] += 1
        elif decision == KEEP_AS_CLASS:
            kept.append(dict(record, training_label=label,
                             applied_action=decision,
                             decided_by=entry["decided_by"]))
            actions[decision] += 1
        elif decision == MAP_TO_CANONICAL:
            target = entry.get("canonical_class")
            if not target:
                raise LabelPolicyError(
                    f"{label!r} is mapped to a canonical class but none is named")
            kept.append(dict(record, training_label=target,
                             applied_action=decision,
                             original_label_preserved=label,
                             decided_by=entry["decided_by"]))
            actions[decision] += 1
        elif decision == AUXILIARY:
            auxiliary.append(dict(record, training_label=None,
                                  applied_action=decision,
                                  decided_by=entry["decided_by"]))
            actions[decision] += 1
        else:
            raise LabelPolicyError(f"unhandled decision {decision!r} for {label!r}")

    return {
        "kept": kept, "excluded": excluded, "auxiliary": auxiliary,
        "actions": dict(actions),
        "counts_before": dict(collections.Counter(
            r.get("original_label") for r in strokes)),
        "counts_after": dict(collections.Counter(
            r.get("training_label") for r in kept)),
        "total_before": len(strokes),
        "total_kept": len(kept),
        "total_excluded": len(excluded),
        "total_auxiliary": len(auxiliary),
        "reconciles": len(kept) + len(excluded) + len(auxiliary) == len(strokes),
    }


def build_class_map(kept: Sequence[dict]) -> Dict[str, Any]:
    """
    A stable class map. Sorted by the label string, never by frequency: a
    frequency-ordered map renumbers every class when one sample is added, and a
    checkpoint trained under the old numbering then predicts the wrong names.
    """
    labels = sorted({r["training_label"] for r in kept if r.get("training_label")})
    counts = collections.Counter(r.get("training_label") for r in kept)
    return {
        "class_map_version": "shuttleset22_class_map/1",
        "ordering": "lexicographic by the original label string, so the index is stable "
                    "when counts change",
        "classes": [{"class_index": i, "label": label, "count": counts[label],
                     "codepoints": [hex(ord(c)) for c in label]}
                    for i, label in enumerate(labels)],
        "label_to_index": {label: i for i, label in enumerate(labels)},
        "class_count": len(labels),
    }
