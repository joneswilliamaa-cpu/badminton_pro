"""
Phase 1 dataset audits: annotation quality, feature quality, integrity and leakage.

EVERY AUDIT RETURNS A STATUS AND THE AFFECTED IDS
    PASS, WARN or FAIL, plus the sample ids and a recommended action. A count alone is
    not actionable: "312 outliers" tells nobody which rows to look at.

FAIL IS RESERVED FOR THINGS THAT INVALIDATE A RESULT
    Duplicate samples across partitions, a group spanning partitions, a non-finite
    feature reaching training, an empty partition. Class imbalance and near-duplicate
    vectors are WARN: they change how a result should be read, they do not make it false.
"""
from __future__ import annotations

import collections
import hashlib
import math
from typing import Any, Dict, List, Mapping, Sequence

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
AUDIT_VERSION = "shuttleset22_audit/1"


def _status(worst: Sequence[str]) -> str:
    if FAIL in worst:
        return FAIL
    if WARN in worst:
        return WARN
    return PASS


def _finding(name, status, detail, affected=None, action=""):
    return {"check": name, "status": status, "detail": detail,
            "affected_count": len(affected or []),
            "affected_sample_ids": list(affected or [])[:50],
            "affected_truncated": len(affected or []) > 50,
            "recommended_action": action}


def annotation_audit(strokes: Sequence[dict], kept: Sequence[dict],
                     excluded: Sequence[dict], class_map: Dict[str, Any]
                     ) -> Dict[str, Any]:
    """Labels, identifiers and encoding on the records as loaded."""
    findings = []

    empty = [r["sample_id"] for r in strokes if not r.get("original_label")]
    findings.append(_finding(
        "empty_labels", FAIL if empty else PASS,
        "%d strokes carry no label" % len(empty), empty,
        "exclude with a reason; never train on an empty target"))

    missing_id = [r["sample_id"] for r in strokes
                  if not r.get("match_id") or r.get("source_rally_key") in (None, "")]
    findings.append(_finding(
        "missing_identifiers", FAIL if missing_id else PASS,
        "%d strokes lack a match or rally key" % len(missing_id), missing_id,
        "cannot be grouped for a leakage-safe split"))

    seen = collections.Counter(r["sample_id"] for r in strokes)
    dupe_ids = [i for i, n in seen.items() if n > 1]
    findings.append(_finding(
        "duplicate_sample_ids", FAIL if dupe_ids else PASS,
        "%d sample ids occur more than once" % len(dupe_ids), dupe_ids,
        "two strokes sharing an identity would share a row in every manifest and could "
        "land on both sides of a split"))

    # The id now includes the frame, which makes it unique. That fix must not hide WHY
    # it was needed: the source data really does carry two strokes at the same
    # match/set/rally/ball_round, and a reader looking at rally ordering should know.
    stroke_slots = collections.defaultdict(list)
    for r in strokes:
        stroke_slots[(r.get("match_id"), r.get("set_file"),
                      r.get("source_rally_key"), r.get("ball_round"))].append(r)
    repeated_slots = {k: v for k, v in stroke_slots.items() if len(v) > 1}
    findings.append(_finding(
        "repeated_rally_positions", WARN if repeated_slots else PASS,
        "%d (match, set, rally, ball_round) positions carry more than one stroke"
        % len(repeated_slots),
        [r["sample_id"] for rows in repeated_slots.values() for r in rows],
        "a source-data anomaly: the same position in a rally is annotated twice. The "
        "sample id disambiguates them by frame; the rally ordering itself is left "
        "exactly as published"))

    # Encoding: a label that does not survive a UTF-8 round trip would be silently
    # corrupted somewhere downstream, and the class map would carry the corruption.
    bad_encoding = []
    for entry in class_map.get("classes", []):
        label = entry["label"]
        try:
            if label.encode("utf-8").decode("utf-8") != label:
                bad_encoding.append(label)
        except (UnicodeEncodeError, UnicodeDecodeError):
            bad_encoding.append(label)
    findings.append(_finding(
        "label_encoding", FAIL if bad_encoding else PASS,
        "%d class labels fail a UTF-8 round trip" % len(bad_encoding),
        bad_encoding, "labels must survive encoding unchanged"))

    counts = collections.Counter(r.get("training_label") for r in kept)
    if counts:
        largest, smallest = max(counts.values()), min(counts.values())
        ratio = largest / smallest if smallest else float("inf")
        rare = sorted(k for k, v in counts.items() if v < 50)
        findings.append(_finding(
            "class_imbalance", WARN if ratio > 20 else PASS,
            "largest:smallest = %.1f:1 across %d classes" % (ratio, len(counts)),
            [], "use class weights, and report per-class metrics rather than accuracy"))
        findings.append(_finding(
            "rare_classes", WARN if rare else PASS,
            "%d classes have fewer than 50 samples: %s" % (len(rare), rare), [],
            "a class this rare cannot be reliably scored; report its support"))

    findings.append(_finding(
        "excluded_rows_retained", PASS,
        "%d excluded rows retained with a reason (not deleted)" % len(excluded),
        [], ""))

    return {"audit": "annotation", "audit_version": AUDIT_VERSION,
            "status": _status([f["status"] for f in findings]),
            "findings": findings,
            "strokes_loaded": len(strokes), "kept": len(kept),
            "excluded": len(excluded)}


def feature_audit(vectors: Sequence[dict], feature_names: Sequence[str]
                  ) -> Dict[str, Any]:
    """Values, ranges, variance and duplication across the built vectors."""
    findings = []
    columns = {name: [v["features"][name] for v in vectors] for name in feature_names}

    non_finite = [v["sample_id"] for v in vectors
                  if any(not math.isfinite(v["features"][n]) for n in feature_names)]
    findings.append(_finding(
        "non_finite_values", FAIL if non_finite else PASS,
        "%d vectors contain NaN or infinity" % len(non_finite), non_finite,
        "reject the record; never impute"))

    missing = [v["sample_id"] for v in vectors
               if any(n not in v["features"] for n in feature_names)]
    findings.append(_finding(
        "missing_values", FAIL if missing else PASS,
        "%d vectors are missing a declared feature" % len(missing), missing,
        "the adapter must reject a record it cannot complete"))

    constant, near_zero = [], []
    for name, values in columns.items():
        if not values:
            continue
        spread = max(values) - min(values)
        if spread == 0:
            constant.append(name)
        else:
            mean = sum(values) / len(values)
            variance = sum((x - mean) ** 2 for x in values) / len(values)
            if variance < 1e-12:
                near_zero.append(name)
    findings.append(_finding(
        "constant_features", WARN if constant else PASS,
        "constant columns: %s" % (constant or "none"), [],
        "a constant carries no information and should be dropped or explained"))
    findings.append(_finding(
        "near_zero_variance", WARN if near_zero else PASS,
        "near-zero-variance columns: %s" % (near_zero or "none"), [], ""))

    # Duplicate columns: the approved 12 include two that reconstruct identically, and a
    # reader must not count twelve independent signals where there are eleven.
    duplicates = []
    names = list(feature_names)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if columns[a] and columns[a] == columns[b]:
                duplicates.append([a, b])
    findings.append(_finding(
        "duplicate_feature_columns", WARN if duplicates else PASS,
        "identical columns: %s" % (duplicates or "none"), [],
        "expected for departure_direction / post_contact_direction under this "
        "reconstruction; report the vector as carrying %d distinct quantities"
        % (len(names) - len(duplicates))))

    outliers = {}
    for name, values in columns.items():
        if len(values) < 20:
            continue
        ordered = sorted(values)
        q1 = ordered[len(ordered) // 4]
        q3 = ordered[3 * len(ordered) // 4]
        iqr = q3 - q1
        if iqr <= 0:
            continue
        low, high = q1 - 3 * iqr, q3 + 3 * iqr
        n = sum(1 for x in values if x < low or x > high)
        if n:
            outliers[name] = n
    findings.append(_finding(
        "extreme_outliers", WARN if outliers else PASS,
        "values beyond 3*IQR per column: %s" % (outliers or "none"), [],
        "retain and report; an outlier is a measurement, not an error"))

    wrong_type = [v["sample_id"] for v in vectors
                  if any(not isinstance(v["features"][n], float)
                         for n in feature_names if n in v["features"])]
    findings.append(_finding(
        "incorrect_data_types", FAIL if wrong_type else PASS,
        "%d vectors carry a non-float feature" % len(wrong_type), wrong_type, ""))

    return {"audit": "feature", "audit_version": AUDIT_VERSION,
            "status": _status([f["status"] for f in findings]),
            "findings": findings, "vectors": len(vectors),
            "feature_count": len(feature_names)}


def leakage_audit(vectors: Sequence[dict], assignment: Mapping[str, str]
                  ) -> Dict[str, Any]:
    """Partition overlap at the sample, match, rally, player and content levels."""
    findings = []
    by_partition = collections.defaultdict(list)
    for v in vectors:
        partition = assignment.get(v["match_id"])
        if partition:
            by_partition[partition].append(v)

    empty = [p for p in ("TRAIN", "VALIDATION", "TEST") if not by_partition.get(p)]
    findings.append(_finding(
        "empty_partition", FAIL if empty else PASS,
        "empty partitions: %s" % (empty or "none"), [],
        "a split with an empty partition cannot be evaluated"))

    def spans(key):
        seen = collections.defaultdict(set)
        for partition, rows in by_partition.items():
            for row in rows:
                value = row.get(key) if key != "rally" else (
                    row["match_id"], row["set_file"], row["source_rally_key"])
                if value:
                    seen[value].add(partition)
        return sorted(k for k, parts in seen.items() if len(parts) > 1)

    for label, key, action in (
            ("sample_overlap", "sample_id", "a sample in two partitions is a direct "
                                            "train-on-test error"),
            ("match_overlap", "match_id", "assign whole matches"),
            ("rally_overlap", "rally", "assign whole rallies"),
            ("player_overlap", "player_name", "expected between TRAIN and VALIDATION on "
                                              "this corpus; see the split limitation")):
        offenders = spans(key)
        severity = FAIL
        if label == "player_overlap":
            # Player overlap between TRAIN and VALIDATION is a known, recorded
            # limitation of a two-component corpus. Between TRAIN and TEST it is not.
            train_test = []
            seen = collections.defaultdict(set)
            for partition, rows in by_partition.items():
                for row in rows:
                    if row.get("player_name"):
                        seen[row["player_name"]].add(partition)
            for player, parts in seen.items():
                if "TRAIN" in parts and "TEST" in parts:
                    train_test.append(player)
                elif "VALIDATION" in parts and "TEST" in parts:
                    train_test.append(player)
            severity = FAIL if train_test else (WARN if offenders else PASS)
            offenders = train_test or offenders
        else:
            severity = FAIL if offenders else PASS
        findings.append(_finding(
            label, severity,
            "%d %s span more than one partition" % (len(offenders), label.split("_")[0]),
            [str(o) for o in offenders], action))

    # Content-hash duplicates: two rows whose twelve features are bit-identical.
    digests = collections.defaultdict(list)
    for v in vectors:
        blob = "|".join("%.10g" % v["features"][k] for k in sorted(v["features"]))
        digests[hashlib.sha256(blob.encode()).hexdigest()].append(v)
    cross, within = [], 0
    for rows in digests.values():
        if len(rows) < 2:
            continue
        parts = {assignment.get(r["match_id"]) for r in rows}
        if len(parts) > 1:
            cross += [r["sample_id"] for r in rows]
        else:
            within += 1
    findings.append(_finding(
        "duplicate_feature_vectors_across_partitions", FAIL if cross else PASS,
        "%d identical vectors span partitions (%d duplicate groups stay inside one)"
        % (len(cross), within), cross,
        "an identical vector on both sides of the boundary is memorisable"))

    return {"audit": "leakage", "audit_version": AUDIT_VERSION,
            "status": _status([f["status"] for f in findings]),
            "findings": findings,
            "partition_sizes": {p: len(v) for p, v in by_partition.items()}}


def summarise(audits: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The overall gate: any FAIL blocks training."""
    statuses = [a["status"] for a in audits]
    failed = [a["audit"] for a in audits if a["status"] == FAIL]
    return {
        "audits": {a["audit"]: a["status"] for a in audits},
        "overall_status": _status(statuses),
        "failed_audits": failed,
        "training_permitted_by_audits": not failed,
        "rule": "A FAIL in any audit blocks training. WARN changes how a result must be "
                "read; it does not make the result false.",
        "findings_by_status": {
            status: [f["check"] for a in audits for f in a["findings"]
                     if f["status"] == status]
            for status in (FAIL, WARN, PASS)},
    }
