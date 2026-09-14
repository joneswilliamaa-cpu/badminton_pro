"""
Fetch the official ShuttleSet stroke annotations, and audit what actually arrived.

WHY THIS IS A SCRIPT AND NOT VENDORED DATA
    ShuttleSet's 104 annotation CSVs are third-party data this repository cannot yet
    consume: the dataset ships YouTube URLs, not video files, and without the source
    video the existing feature pipeline has nothing to run on. Copying 36,484 stroke rows
    into the tree would add bulk that no code path reads. The retrieval is recorded here
    instead, so the audit is reproducible and the decision artefacts
    (SHUTTLESET_LABEL_MAPPING.json) are the only things that live in the repo.

WHAT IT DOES NOT DO
    It downloads no video, trains nothing, and writes nothing into outputs/. It fetches
    annotations into a directory you name and prints what it found.

USAGE
    python scripts/fetch_shuttleset.py --out <directory> [--audit]

    Three of the 44 match folder names contain literal spaces, so every path segment is
    percent-encoded. An unencoded fetch silently loses 7 of the 104 set files.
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
import time
import urllib.parse
import urllib.request

RAW = "https://raw.githubusercontent.com/wywyWang/CoachAI-Projects/main"
FETCH_VERSION = "shuttleset_fetch/2"

# The two ShuttleSet datasets share a layout, so one fetcher serves both. ShuttleSet22
# lives under the IJCAI-23 challenge directory rather than beside ShuttleSet, which is
# the only structural difference between them.
DATASETS = {
    "ShuttleSet": {
        "base": f"{RAW}/ShuttleSet/set",
        "source": "https://github.com/wywyWang/CoachAI-Projects/tree/main/ShuttleSet",
        "paper": "https://arxiv.org/abs/2306.04948",
        "venue": "KDD 2023",
    },
    "ShuttleSet22": {
        "base": f"{RAW}/CoachAI-Challenge-IJCAI2023/ShuttleSet22/set",
        "source": ("https://github.com/wywyWang/CoachAI-Projects/tree/main/"
                   "CoachAI-Challenge-IJCAI2023/ShuttleSet22"),
        "paper": "https://arxiv.org/abs/2306.15664",
        "venue": "IJCAI 2024 Demo / IT4PSS @ IJCAI 2023",
    },
}

# Retained so callers written against the single-dataset version keep working.
BASE = DATASETS["ShuttleSet"]["base"]
SOURCE = DATASETS["ShuttleSet"]["source"]


def _get(url: str, timeout: int = 60) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
    with urllib.request.urlopen(request, timeout=timeout) as handle:
        return handle.read()


def _rows(path: str):
    # utf-8-sig: the published CSVs carry a BOM, and without it the first column name
    # becomes "﻿id" and every lookup of "id" misses.
    with io.open(path, encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def fetch(out: str, dataset: str = "ShuttleSet") -> dict:
    """Download match.csv, homography.csv and every set CSV. Returns what arrived."""
    if dataset not in DATASETS:
        raise ValueError(f"unknown dataset {dataset!r}; known: {sorted(DATASETS)}")
    base = DATASETS[dataset]["base"]
    os.makedirs(out, exist_ok=True)
    for name in ("match.csv", "homography.csv"):
        path = os.path.join(out, name)
        if not os.path.exists(path):
            try:
                io.open(path, "wb").write(_get(f"{base}/{name}"))
            except Exception:                                   # noqa: BLE001
                # Absent is recorded, never substituted from the other dataset.
                pass

    matches = _rows(os.path.join(out, "match.csv"))
    fetched = 0
    missing = []
    for row in matches:
        folder = row["video"]
        for number in range(1, int(row.get("set") or 0) + 1):
            path = os.path.join(out, "set", folder, f"set{number}.csv")
            if os.path.exists(path):
                fetched += 1
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            url = f"{base}/{urllib.parse.quote(folder)}/set{number}.csv"
            try:
                io.open(path, "wb").write(_get(url))
                fetched += 1
            except Exception as error:                          # noqa: BLE001
                missing.append({"match": folder, "set": number,
                                "error": str(error)[:120]})
            time.sleep(0.05)
    return {"dataset": dataset, "matches": len(matches), "set_files": fetched,
            "missing": missing,
            "downloaded_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat()}


def audit(out: str, dataset: str = "ShuttleSet") -> dict:
    """Read what arrived and report it. Assumes nothing from the README."""
    matches = _rows(os.path.join(out, "match.csv"))
    root = os.path.join(out, "set")
    files = []
    for folder in sorted(os.listdir(root)):
        directory = os.path.join(root, folder)
        if os.path.isdir(directory):
            files += [(folder, name, os.path.join(directory, name))
                      for name in sorted(os.listdir(directory))
                      if name.endswith(".csv")]

    schemas = collections.Counter()
    strokes = []
    for folder, name, path in files:
        rows = _rows(path)
        if rows:
            schemas[tuple(rows[0].keys())] += 1
        for row in rows:
            row["_match"], row["_set"] = folder, name
        strokes += rows

    types = collections.Counter(row.get("type") for row in strokes)
    frames = []
    unparseable = 0
    for row in strokes:
        try:
            frames.append(int(float(row.get("frame_num"))))
        except (TypeError, ValueError):
            unparseable += 1

    collisions = 0
    for folder, name, path in files:
        seen = collections.Counter(row.get("frame_num") for row in _rows(path))
        collisions += sum(1 for count in seen.values() if count > 1)

    columns = list(strokes[0].keys()) if strokes else []
    empty = {c: sum(1 for row in strokes
                    if row.get(c) is None or str(row.get(c)).strip() == "")
             for c in columns}

    # The video reference column, whichever the dataset uses — or the fact that it has
    # none. ShuttleSet ships YouTube urls; ShuttleSet22 ships no video column at all.
    video_column = next((c for c in (matches[0] if matches else {})
                         if c in ("url", "video_url", "link")), None)

    return {
        "fetch_version": FETCH_VERSION,
        "dataset": dataset,
        "source": DATASETS.get(dataset, {}).get("source", SOURCE),
        "paper": DATASETS.get(dataset, {}).get("paper"),
        "venue": DATASETS.get(dataset, {}).get("venue"),
        "match_columns": list(matches[0]) if matches else [],
        "video_reference_column": video_column,
        "matches": len(matches),
        "set_files": len(files),
        "strokes": len(strokes),
        "rallies": len({(r["_match"], r["_set"], r.get("rally")) for r in strokes}),
        "distinct_schemas": len(schemas),
        "columns": columns,
        "label_counts": dict(types.most_common()),
        "frame_min": min(frames) if frames else None,
        "frame_max": max(frames) if frames else None,
        "frames_unparseable": unparseable,
        "frames_equal_zero": sum(1 for f in frames if f == 0),
        "frames_with_multiple_strokes": collisions,
        "players": dict(collections.Counter(r.get("player") for r in strokes)),
        "empty_by_column": {c: n for c, n in empty.items() if n},
        "matches_without_a_video_reference": (
            [m["video"] for m in matches] if not video_column
            else [m["video"] for m in matches
                  if not (m.get(video_column) or "").strip()]),
        "video_files_shipped": False,
        "checksums": _checksums(out),
    }


def _checksums(out: str) -> dict:
    """A digest per annotation file, so a re-fetch can be compared to this one."""
    digests = {}
    for root, _, names in os.walk(out):
        for name in sorted(names):
            if not name.endswith(".csv"):
                continue
            path = os.path.join(root, name)
            with io.open(path, "rb") as handle:
                digests[os.path.relpath(path, out).replace("\\", "/")] = \
                    hashlib.sha256(handle.read()).hexdigest()[:16]
    return digests


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="directory to fetch into")
    parser.add_argument("--dataset", default="ShuttleSet", choices=sorted(DATASETS))
    parser.add_argument("--audit", action="store_true", help="print the audit as JSON")
    args = parser.parse_args()

    result = fetch(args.out, args.dataset)
    print(json.dumps(result, indent=1))
    if args.audit:
        print(json.dumps(audit(args.out, args.dataset), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
