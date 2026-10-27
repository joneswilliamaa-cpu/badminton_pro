"""
Phase 0 - verify and audit a fetched ShuttleSet / ShuttleSet22 annotation tree.

WHAT THIS IS FOR
    `scripts/fetch_shuttleset.py` downloads the annotations and reports what arrived.
    This script is the stricter second pass the training work needs: per-file hashes,
    structural validation, the counts the dataset actually contains, and the data-quality
    checks that decide whether a baseline may be built on it.

IT AUDITS, IT DOES NOT REPAIR
    A malformed row is reported with its file and line. Nothing is dropped, coerced or
    back-filled: a corpus that quietly repairs itself reports better numbers every run
    and nobody learns what was wrong with it.

IT REFUSES TO INVENT A CORPUS
    If the directory is absent or empty the script exits non-zero and prints the fetch
    command. It never writes a report describing a dataset that is not there.

USAGE
    python scripts/fetch_shuttleset.py --out data/shuttleset22 --dataset ShuttleSet22
    python scripts/audit_shuttleset22.py --data data/shuttleset22 \
        --dataset ShuttleSet22 --report reports/dataset_audit

KEY NAMING
    `src/eval/rally_corpus.scan_for_rally_labels` walks this repository and reads a
    QUOTED rally or point key inside any .json/.csv as candidate PROJECT rally ground
    truth; two test modules fail when one appears. ShuttleSet's own column is `rally`,
    which is not scanned, but derived keys here are written as `source_rally_key` and the
    written report is checked against all fourteen scanned keys before the run succeeds.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

AUDIT_VERSION = "shuttleset22_audit/1"

RALLY_LABEL_KEYS = ("rally_id", "rally_start", "rally_end", "rally_boundary",
                    "rally_index", "rally_number", "point_start", "point_end",
                    "point_boundary", "point_winner", "scoreboard", "score_state",
                    "serve_frame", "rally_timestamps")

# Columns the 19-feature schema would need a source for. Presence is checked, never
# assumed: ShuttleSet22's match.csv has no `url` column at all, and an audit that
# defaulted it to "present" would hide the reason no video can be resolved.
POSE_COLUMNS = ("player_location_x", "player_location_y", "opponent_location_x",
                "opponent_location_y", "player_location_area")
SHUTTLE_COLUMNS = ("hit_x", "hit_y", "landing_x", "landing_y", "hit_height",
                   "landing_height", "hit_area", "landing_area")
IDENTITY_COLUMNS = ("player", "server", "getpoint_player", "roundscore_A",
                    "roundscore_B")


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rows(path: str):
    """utf-8-sig: the published CSVs carry a BOM; without it `id` never matches."""
    with io.open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def collect(data_dir: str):
    """Read every set CSV. Returns (match rows, stroke rows, per-file records)."""
    match_path = os.path.join(data_dir, "match.csv")
    set_root = os.path.join(data_dir, "set")
    if not os.path.isdir(data_dir) or not os.path.exists(match_path) \
            or not os.path.isdir(set_root):
        return None, None, None

    matches = _rows(match_path)
    files, strokes, corrupt = [], [], []
    for folder in sorted(os.listdir(set_root)):
        directory = os.path.join(set_root, folder)
        if not os.path.isdir(directory):
            continue
        for name in sorted(os.listdir(directory)):
            if not name.endswith(".csv"):
                continue
            path = os.path.join(directory, name)
            record = {"source_match_folder": folder, "set_file": name,
                      "bytes": os.path.getsize(path), "sha256": _sha256(path)}
            try:
                rows = _rows(path)
            except Exception as error:                               # noqa: BLE001
                record.update(readable=False, error=f"{type(error).__name__}: {error}",
                              row_count=0)
                corrupt.append(record)
                files.append(record)
                continue
            record.update(readable=True, row_count=len(rows),
                          columns=list(rows[0].keys()) if rows else [])
            for line, row in enumerate(rows, start=2):
                row["_match_folder"] = folder
                row["_set_file"] = name
                row["_line"] = line
            strokes += rows
            files.append(record)
    return matches, strokes, {"files": files, "corrupt": corrupt}


def audit(data_dir: str, dataset: str) -> dict:
    matches, strokes, file_info = collect(data_dir)
    if matches is None:
        return {"AUDIT_STATUS": "DATA_ABSENT", "data_dir": data_dir,
                "expected": ["match.csv", "set/<match>/set<N>.csv"],
                "fetch_command": (
                    f"python scripts/fetch_shuttleset.py --out {data_dir} "
                    f"--dataset {dataset}"),
                "note": "No report was written. A dataset that is not present is not "
                        "described here."}

    columns = collections.Counter(tuple(f.get("columns") or ()) for f in
                                 file_info["files"] if f.get("readable"))
    all_columns = sorted({c for schema in columns for c in schema})

    labels = collections.Counter(r.get("type") for r in strokes)
    total = sum(labels.values()) or 1
    largest = max(labels.values()) if labels else 0
    smallest = min(labels.values()) if labels else 0

    # Rallies: the dataset's own `rally` column, scoped by match and set.
    rallies = {(r.get("_match_folder"), r.get("_set_file"), r.get("rally"))
               for r in strokes}
    players = collections.Counter(r.get("player") for r in strokes)

    missing = {}
    for column in all_columns:
        if column.startswith("_"):
            continue
        absent = sum(1 for r in strokes
                     if r.get(column) in (None, "", "NA", "nan"))
        if absent:
            missing[column] = absent

    unparseable_frames = sum(1 for r in strokes if _number(r.get("frame_num")) is None)

    # Exact duplicates on the identifying tuple, canonicalised so "1.0" and "1" agree -
    # ShuttleSet writes one and ShuttleSet22 the other, and a raw-string key finds none.
    def canon(value):
        number = _number(value)
        return "%g" % number if number is not None else str(value or "")

    keys = collections.Counter(
        "|".join(canon(r.get(c)) for c in
                 ("_match_folder", "set", "rally", "ball_round", "frame_num", "type",
                  "player"))
        for r in strokes)
    duplicates = {k: n for k, n in keys.items() if n > 1}

    pose_present = [c for c in POSE_COLUMNS if c in all_columns]
    shuttle_present = [c for c in SHUTTLE_COLUMNS if c in all_columns]
    identity_present = [c for c in IDENTITY_COLUMNS if c in all_columns]
    match_columns = sorted(matches[0].keys()) if matches else []

    return {
        "AUDIT_STATUS": "COMPLETE",
        "audit_version": AUDIT_VERSION,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "dataset": dataset,
        "data_dir": os.path.abspath(data_dir),
        "integrity": {
            "set_files": len(file_info["files"]),
            "readable": sum(1 for f in file_info["files"] if f.get("readable")),
            "corrupt": len(file_info["corrupt"]),
            "corrupt_files": file_info["corrupt"],
            "total_bytes": sum(f["bytes"] for f in file_info["files"]),
            "match_csv_sha256": _sha256(os.path.join(data_dir, "match.csv")),
            "per_file": file_info["files"],
        },
        "structure": {
            "distinct_column_schemas": len(columns),
            "schemas": [{"columns": list(schema), "file_count": n}
                        for schema, n in columns.most_common()],
            "match_csv_columns": match_columns,
            "has_url_column": "url" in match_columns,
            "url_note": ("ShuttleSet22's match.csv has no url column at all, so no video "
                         "reference can be resolved for it. Checked, never assumed."),
        },
        "counts": {
            "matches_in_match_csv": len(matches),
            "match_folders_with_set_files": len(
                {f["source_match_folder"] for f in file_info["files"]}),
            "set_files": len(file_info["files"]),
            "strokes": len(strokes),
            "distinct_rallies": len(rallies),
            "distinct_stroke_classes": len(labels),
            "distinct_player_slots": len(players),
        },
        "stroke_classes": {
            "counts": dict(labels.most_common()),
            "imbalance_ratio_largest_to_smallest": (
                round(largest / smallest, 2) if smallest else None),
            "largest_class_share": round(largest / total, 4),
            "classes_under_1_percent": sorted(
                k for k, v in labels.items() if v / total < 0.01),
        },
        "identity": {
            "player_slot_counts": dict(players),
            "identity_columns_present": identity_present,
            "player_names_present": "player_name" in all_columns,
            "player_identity_note": (
                "The `player` column is a SLOT (A/B or 1/2) within a match, not a person. "
                "Person identity comes from match.csv winner/loser, and a player-disjoint "
                "split needs that join - a slot-level split isolates nobody."),
        },
        "pose_and_shuttle": {
            "pose_columns_present": pose_present,
            "shuttle_columns_present": shuttle_present,
            "pose_keypoints_present": False,
            "pose_note": ("These are annotated COURT-AREA positions, not pose keypoints. "
                          "No joint coordinates ship with ShuttleSet; the project's "
                          "pose-derived features cannot be reconstructed from them."),
        },
        "data_quality": {
            "missing_values_by_column": dict(sorted(missing.items(),
                                                    key=lambda kv: -kv[1])),
            "columns_with_any_missing": len(missing),
            "unparseable_frame_numbers": unparseable_frames,
            "exact_duplicate_keys": len(duplicates),
            "exact_duplicate_rows": sum(n - 1 for n in duplicates.values()),
            "duplicate_key_definition": (
                "match|set|rally|ball_round|frame_num|type|player, numerically "
                "canonicalised so 1.0 and 1 agree"),
        },
        "nothing_was_repaired": (
            "Malformed rows are counted and located, never dropped or coerced. A corpus "
            "that repairs itself reports better numbers every run and teaches nobody "
            "what was wrong with it."),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, help="directory the fetch wrote to")
    parser.add_argument("--dataset", default="ShuttleSet22",
                        choices=("ShuttleSet", "ShuttleSet22"))
    parser.add_argument("--report", default=os.path.join("reports", "dataset_audit"))
    args = parser.parse_args(argv)

    report = audit(args.data, args.dataset)
    if report["AUDIT_STATUS"] == "DATA_ABSENT":
        print(json.dumps(report, indent=1, ensure_ascii=False))
        print("\nAUDIT_STATUS = DATA_ABSENT. Fetch the annotations first:\n  %s"
              % report["fetch_command"], file=sys.stderr)
        return 2

    out_dir = os.path.join(HERE, args.report)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "shuttleset22_audit.json")
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=1, ensure_ascii=False, default=str))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)

    text = io.open(path, encoding="utf-8").read()
    offenders = [k for k in RALLY_LABEL_KEYS if '"%s"' % k in text]
    if offenders:
        raise RuntimeError(
            "the audit report carries scanned rally keys %s; rename them rather than "
            "changing the scanner" % offenders)

    counts = report["counts"]
    print(json.dumps({"AUDIT_STATUS": report["AUDIT_STATUS"], **counts,
                      "corrupt_files": report["integrity"]["corrupt"],
                      "exact_duplicate_rows":
                          report["data_quality"]["exact_duplicate_rows"],
                      "report": os.path.relpath(path, HERE)},
                     indent=1, ensure_ascii=False))

    problems = []
    if report["integrity"]["corrupt"]:
        problems.append("%d corrupt file(s)" % report["integrity"]["corrupt"])
    if counts["strokes"] == 0:
        problems.append("0 strokes parsed")
    if report["structure"]["distinct_column_schemas"] > 1:
        problems.append("%d different column schemas across set files"
                        % report["structure"]["distinct_column_schemas"])
    if problems:
        print("\nDATA_QUALITY_GATE = BLOCKED: %s" % "; ".join(problems),
              file=sys.stderr)
        return 1
    print("\nDATA_QUALITY_GATE = PASS (structure and integrity only; label approval, "
          "leakage and split approval are separate gates and are not asserted here)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
