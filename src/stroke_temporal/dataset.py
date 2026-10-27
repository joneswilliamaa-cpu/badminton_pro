"""
The training dataset contract, and the split that prevents leakage.

THE CONTRACT (section 14) IS A CONJUNCTION
    A sample is eligible only when ALL of these hold:
        rights_status == VERIFIED
        annotation_status == APPROVED
        resolved by TWO independent passes (owner decision 2026-10-12): resolved_via AGREED or
            ADJUDICATED, two different annotators, and for ADJUDICATED a third person as
            adjudicator. A single pass is never final, whatever its status says
        label in the frozen nine
        the 31-frame window is complete
        evidence quality passes
    Each clause is checked and reported separately, so "0 eligible" can always be traced to a
    specific missing thing rather than to a blanket refusal.

THE SPLIT (section 15)
    Match-disjoint, because neighbouring frames of one stroke must never straddle a split
    boundary and two strokes from one match share lighting, camera and players. Player overlap
    is measured by treating each match as an edge between its players: if the resulting graph
    has fewer than three components, a player-independent split does not exist and this module
    says so rather than calling a match split player-independent.

WHAT THIS MODULE WILL NOT DO
    Fabricate a sample, relax a clause, or admit a licence-blocked source. The four prohibited
    training sources - BFMD, unverified BWF footage, unknown-rights footage and unapproved
    annotations - are refused by explicit check, not by hoping none is passed in.
"""
from __future__ import annotations

import collections
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_temporal import labels as LB                            # noqa: E402
from src.stroke_temporal import modalities as MO                        # noqa: E402

DATASET_VERSION = "temporal_stroke_dataset/1"
WINDOW_FRAMES = 31

REQUIRED_FIELDS = ("sample_id", "video_id", "video_sha256", "match_id", "player_id",
                   "contact_frame", "window_start", "window_end", "fps", "label",
                   "annotation_status", "rights_status", "taxonomy_version")

VERIFIED = "VERIFIED"
APPROVED = "APPROVED"

# Sources that may never contribute a training sample, whatever a row claims about itself.
BLOCKED_SOURCES = ("BFMD", "bfmd", "BWF", "BWF TV", "bwf_tv")

ANNOTATION_LOG = os.path.join(ROOT, "data", "production", "annotations",
                              "stroke_annotations.jsonl")
ANNOTATED_MANIFEST = os.path.join(ROOT, "data", "production", "manifest",
                                  "annotated_production_manifest.jsonl")

TRAIN_MATCHES, VAL_MATCHES, TEST_MATCHES = 8, 2, 2


class DatasetError(ValueError):
    """A contract violation. Never downgraded to a warning."""


def _read_jsonl(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    out = []
    for line in io.open(path, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


# ------------------------------------------------------------------ eligibility
def check_sample(row: Dict[str, Any]) -> List[str]:
    """Every reason this row may not train. Empty list means eligible."""
    reasons: List[str] = []

    missing = [f for f in REQUIRED_FIELDS if f not in row]
    if missing:
        reasons.append("missing required field(s): %s" % missing)

    if row.get("rights_status") != VERIFIED:
        reasons.append("rights_status=%r" % row.get("rights_status"))
    if row.get("annotation_status") != APPROVED:
        reasons.append("annotation_status=%r" % row.get("annotation_status"))

    label = row.get("label") or row.get("stroke_label")
    try:
        LB.validate(label)
    except LB.LabelError as exc:
        reasons.append(str(exc).split(".")[0])

    start, end = row.get("window_start"), row.get("window_end")
    contact = row.get("contact_frame")
    if start is None or end is None:
        reasons.append("window bounds are missing")
    elif (end - start) != WINDOW_FRAMES - 1:
        reasons.append("window spans %d frames, not %d" % (end - start + 1, WINDOW_FRAMES))
    elif contact is None or not (start <= contact <= end):
        reasons.append("contact_frame %r is not inside the window" % contact)
    elif (contact - start) != (WINDOW_FRAMES - 1) // 2:
        reasons.append("contact is not centred: %d before, %d after"
                       % (contact - start, end - contact))

    if row.get("taxonomy_version") != LB.TAXONOMY_VERSION:
        reasons.append("taxonomy_version=%r" % row.get("taxonomy_version"))

    source = str(row.get("source_dataset") or row.get("source") or "")
    if any(b in source for b in BLOCKED_SOURCES):
        reasons.append("source=%r is a blocked training source" % source)

    quality = row.get("feature_quality")
    if quality is not None and quality < 0.5:
        reasons.append("feature_quality=%.3f below 0.5" % quality)

    if not row.get("reviewer_id"):
        reasons.append("no reviewer_id; an APPROVED label with no reviewer is not a human "
                       "decision")

    # two independent passes, never one (src/stroke_temporal/annotation_store.py resolves them)
    via = row.get("resolved_via")
    annotators = row.get("annotator") if isinstance(row.get("annotator"), list) else []
    distinct = {a for a in annotators if a}
    if via not in ("AGREED", "ADJUDICATED") or len(annotators) != 2 or len(distinct) != 2:
        reasons.append("single pass is not final: needs resolved_via AGREED or ADJUDICATED "
                       "and two different annotators")
    elif via == "ADJUDICATED" and (not row.get("adjudicator")
                                   or row.get("adjudicator") in annotators):
        reasons.append("an ADJUDICATED label needs a third person as adjudicator")
    return reasons


def eligible(paths: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    The training set, plus the accounting for everything refused.

    Reads the annotation log and the annotated manifest. Both are the outputs of the manual
    annotation workflow; nothing else is a source of training labels.
    """
    sources = list(paths) if paths else [ANNOTATION_LOG, ANNOTATED_MANIFEST]
    rows: List[Dict[str, Any]] = []
    present = []
    for path in sources:
        found = _read_jsonl(path)
        if os.path.exists(path):
            present.append(os.path.relpath(path, ROOT))
        rows.extend(found)

    keep, refused = [], collections.Counter()
    for row in rows:
        reasons = check_sample(row)
        if reasons:
            for r in reasons:
                refused[r] += 1
        else:
            keep.append(row)

    by_class = collections.Counter(r.get("label") or r.get("stroke_label") for r in keep)
    return {
        "dataset_version": DATASET_VERSION,
        "sources_checked": [os.path.relpath(p, ROOT) for p in sources],
        "sources_present": present,
        "rows_read": len(rows),
        "eligible": keep,
        "eligible_count": len(keep),
        "refused_count": len(rows) - len(keep),
        "refusal_reasons": dict(refused),
        "class_distribution": {c: by_class.get(c, 0) for c in LB.classes()},
        "classes_with_zero": [c for c in LB.classes() if not by_class.get(c)],
        "all_nine_represented": all(by_class.get(c) for c in LB.classes()),
        "empty_explanation": (
            None if keep else
            "%d row(s) were read and none is eligible. The contract is a conjunction; the "
            "refusal counts above say which clause each row failed. An empty training set "
            "here means 'nothing qualifies', not 'no annotation workflow exists'."
            % len(rows)),
    }


# ------------------------------------------------------------------ splitting
def split(samples: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Match-disjoint split, with player overlap measured rather than assumed.

    Returns the assignment plus the leakage audit. With too few matches to fill three sides
    the split is reported IMPOSSIBLE rather than produced with an empty side - an empty
    validation set would make every leakage check pass trivially.
    """
    by_match: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
    for s in samples:
        by_match[str(s.get("match_id"))].append(s)
    matches = sorted(by_match)

    if len(matches) < 3:
        return {
            "possible": False,
            "reason": ("a match-disjoint train/val/test split needs at least 3 matches; %d "
                       "present. Producing it anyway would leave a side empty, and every "
                       "leakage check passes trivially on an empty side."
                       % len(matches)),
            "match_count": len(matches),
            "assignment": {}, "counts": {"train": 0, "val": 0, "test": 0},
            "match_independent_split_supported": len(matches) >= 3,
            "player_independent_split_supported": False,
            "player_components": [],
        }

    assignment: Dict[str, str] = {}
    for i, match in enumerate(matches):
        if i < TRAIN_MATCHES:
            assignment[match] = "train"
        elif i < TRAIN_MATCHES + VAL_MATCHES:
            assignment[match] = "val"
        else:
            assignment[match] = "test"
    # with few matches, guarantee each side is non-empty
    if len(matches) < TRAIN_MATCHES + VAL_MATCHES + TEST_MATCHES:
        assignment = {}
        for i, match in enumerate(matches):
            assignment[match] = ("train", "val", "test")[i % 3]

    sides: Dict[str, List[Dict[str, Any]]] = {"train": [], "val": [], "test": []}
    for match, side in assignment.items():
        sides[side].extend(by_match[match])

    # ---- leakage
    def field(side, key):
        return {str(s.get(key)) for s in sides[side] if s.get(key) is not None}

    leak = {}
    for key in ("match_id", "video_id", "video_sha256", "sample_id"):
        a, b, c = field("train", key), field("val", key), field("test", key)
        leak[key] = sorted((a & b) | (a & c) | (b & c))

    # ---- player independence, by graph components over matches as edges
    parent: Dict[str, str] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for match, rows in by_match.items():
        players = sorted({str(r.get("player_id")) for r in rows
                          if r.get("player_id") is not None})
        for p in players:
            find(p)
        for p in players[1:]:
            ra, rb = find(players[0]), find(p)
            if ra != rb:
                parent[ra] = rb

    comps: Dict[str, List[str]] = collections.defaultdict(list)
    for p in parent:
        comps[find(p)].append(p)
    components = [sorted(v) for v in comps.values()]

    players_by_side = {s: field(s, "player_id") for s in sides}
    shared_players = sorted(
        (players_by_side["train"] & players_by_side["val"])
        | (players_by_side["train"] & players_by_side["test"])
        | (players_by_side["val"] & players_by_side["test"]))

    return {
        "possible": True,
        "match_count": len(matches),
        "assignment": assignment,
        "counts": {s: len(v) for s, v in sides.items()},
        "per_class": {s: dict(collections.Counter(
            r.get("label") or r.get("stroke_label") for r in v))
            for s, v in sides.items()},
        "leakage": leak,
        "no_leakage": all(not v for v in leak.values()),
        "match_independent_split_supported": True,
        "player_count": len(parent),
        "player_components": components,
        "player_component_count": len(components),
        "player_independent_split_supported": len(components) >= 3,
        "players_shared_across_splits": shared_players,
        "player_independence_note": (
            "Measured, not assumed. %d player(s) form %d connected component(s) through "
            "shared matches; a three-way player-disjoint split needs at least 3. %s"
            % (len(parent), len(components),
               "A player-independent split exists." if len(components) >= 3 else
               "No player-independent split exists, so any metric from these splits "
               "measures generalisation to new MATCHES, not to new PLAYERS.")),
        "temporal_leakage_prevented_by": (
            "splitting on match_id, so every frame of a stroke stays on one side. Frames "
            "are never split individually."),
    }


def report() -> Dict[str, Any]:
    """The full dataset status: contract, distribution, split, modality shape."""
    el = eligible()
    sp = split(el["eligible"])
    return {
        "dataset_version": DATASET_VERSION,
        "taxonomy": LB.describe(),
        "modalities": MO.describe(),
        "eligibility": {k: v for k, v in el.items() if k != "eligible"},
        "split": sp,
        "training_possible": el["eligible_count"] > 0 and sp["possible"]
        and el["all_nine_represented"],
        "training_blocked_because": (
            None if (el["eligible_count"] > 0 and sp["possible"]
                     and el["all_nine_represented"]) else
            "; ".join(filter(None, [
                ("0 eligible samples" if not el["eligible_count"] else None),
                ("no match-disjoint split is possible" if not sp["possible"] else None),
                ("classes with zero samples: %s" % el["classes_with_zero"]
                 if el["classes_with_zero"] else None)]))),
    }
