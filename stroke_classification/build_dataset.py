"""
Build the approved stroke-classification training dataset.

INPUT   APPROVED_LABEL_MANIFEST.json  - reviewer-approved labels only
        TRAINING_CANDIDATES.jsonl     - engineering-eligible correspondences
        TRAINING_DATASET_SPLIT.json   - the deterministic match-level split
OUTPUT  STROKE_TRAINING_DATASET.jsonl - one row per approved sample
        STROKE_DATASET_MANIFEST.json  - versioned manifest, class counts, split report

WHAT IT REFUSES
    A row without an approved label. A row whose feature vector is incomplete. A
    duplicate sample or a duplicate feature vector. A sample whose match is unassigned.
    If zero labels are approved it writes an EMPTY manifest and stops - it never
    fabricates a row to make the dataset non-empty.

USAGE
    python -m stroke_classification.build_dataset
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

MANIFEST_IN = os.path.join(HERE, "APPROVED_LABEL_MANIFEST.json")
CANDIDATES = os.path.join(HERE, "TRAINING_CANDIDATES.jsonl")
SPLIT = os.path.join(HERE, "TRAINING_DATASET_SPLIT.json")
DATASET_OUT = os.path.join(HERE, "STROKE_TRAINING_DATASET.jsonl")
MANIFEST_OUT = os.path.join(HERE, "STROKE_DATASET_MANIFEST.json")
DATASET_VERSION = "stroke_training_dataset/1"


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _read_jsonl(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if not rec.get("_header"):
                rows.append(rec)
    return rows


def _json(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def build():
    approved = (_json(MANIFEST_IN, {}) or {}).get("approved", [])
    candidates = {r["candidate_id"]: r for r in _read_jsonl(CANDIDATES)}
    split = _json(SPLIT, {}) or {}
    assign = split.get("assignment", {})

    rows, excluded = [], []
    seen_samples, seen_vectors = set(), set()
    for entry in approved:
        sid = entry["sample_id"]
        cand = candidates.get(sid)

        def drop(reason):
            excluded.append({"sample_id": sid, "exclusion_reason": reason})

        if cand is None:
            drop("APPROVED_SAMPLE_NOT_IN_CANDIDATE_SET")
            continue
        if not entry.get("approved_stroke_class"):
            drop("NO_APPROVED_STROKE_CLASS")
            continue
        if cand["feature_completeness"] != "COMPLETE_19":
            drop("INCOMPLETE_FEATURE_VECTOR")
            continue
        if sid in seen_samples:
            drop("DUPLICATE_SAMPLE_ID")
            continue
        if cand["feature_record_id"] in seen_vectors:
            drop("DUPLICATE_FEATURE_VECTOR")
            continue
        part = assign.get(cand["source_match_id"])
        if part is None:
            drop("MATCH_NOT_ASSIGNED_TO_A_PARTITION")
            continue
        seen_samples.add(sid)
        seen_vectors.add(cand["feature_record_id"])
        rows.append({
            "sample_id": sid,
            "partition": part,
            "source_match_id": cand["source_match_id"],
            "source_rally_key": cand["source_rally_key"],
            "production_event_id": cand["production_event_id"],
            "approved_stroke_class": entry["approved_stroke_class"],
            "reviewer_id": entry["reviewer_id"],
            "reviewer_role": entry["reviewer_role"],
            "approved_at": entry["approved_at"],
            "confidence": entry.get("confidence"),
            "label_version": entry["label_version"],
            "feature_record_id": cand["feature_record_id"],
            "feature_schema_version": cand["feature_schema_version"],
            "evidence_references": entry.get("evidence_references"),
        })

    per_split = collections.Counter(r["partition"] for r in rows)
    per_class = collections.Counter(r["approved_stroke_class"] for r in rows)
    per_split_class = collections.defaultdict(collections.Counter)
    for r in rows:
        per_split_class[r["partition"]][r["approved_stroke_class"]] += 1

    # isolation: a match, rally or event may appear in exactly one partition
    def spanning(key):
        d = collections.defaultdict(set)
        for r in rows:
            d[r[key]].add(r["partition"])
        return [k for k, v in d.items() if len(v) > 1]

    isolation = {
        "matches_spanning_partitions": spanning("source_match_id"),
        "rallies_spanning_partitions": spanning("source_rally_key"),
        "events_spanning_partitions": spanning("production_event_id"),
    }
    duplicate_vectors = [k for k, v in collections.Counter(
        r["feature_record_id"] for r in rows).items() if v > 1]

    with io.open(DATASET_OUT, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "_header": True, "dataset_version": DATASET_VERSION,
            "generated_at": _now(), "row_count": len(rows),
            "empty_because": (None if rows else
                              "zero reviewer-approved labels exist"),
        }, ensure_ascii=False) + "\n")
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    digest = hashlib.sha256(
        json.dumps([r["sample_id"] for r in sorted(rows, key=lambda x: x["sample_id"])],
                   sort_keys=True).encode()).hexdigest()
    manifest = {
        "dataset_version": DATASET_VERSION, "generated_at": _now(),
        "row_count": len(rows),
        "is_empty": not rows,
        "empty_reason": (None if rows else
                         "Zero labels have been approved by a registered domain "
                         "reviewer. No rows were fabricated to fill the dataset."),
        "approved_labels_consumed": len(approved),
        "excluded": excluded,
        "excluded_count": len(excluded),
        "split_counts": dict(per_split),
        "class_counts": dict(per_class),
        "per_split_class_counts": {k: dict(v) for k, v in per_split_class.items()},
        "isolation": isolation,
        "isolation_clean": not any(isolation.values()),
        "duplicate_feature_vectors": duplicate_vectors,
        "content_digest": digest,
        "feature_schema_version": "stroke_feature_schema/1",
        "feature_count": 19,
        "ready_to_train": bool(rows) and not any(isolation.values())
        and not duplicate_vectors,
    }
    with io.open(MANIFEST_OUT, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(manifest, ensure_ascii=False, indent=1))
    return manifest


if __name__ == "__main__":
    m = build()
    print(json.dumps({k: v for k, v in m.items() if k != "excluded"}, indent=1))
    if m["is_empty"]:
        print("\nSTOPPING BEFORE TRAINING: " + m["empty_reason"], file=sys.stderr)
        raise SystemExit(1)
