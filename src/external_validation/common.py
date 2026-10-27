"""Paths, vocabularies and small helpers shared by the external-validation pipeline."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
from typing import Dict, Iterable, List

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VAL_DIR = os.path.join(ROOT, "validation_external")          # temporary, removable
RAW_DIR = os.path.join(VAL_DIR, "raw")
FRAMES_DIR = os.path.join(VAL_DIR, "frames")
FEATURES_DIR = os.path.join(VAL_DIR, "features")
PERCEPTION_DIR = os.path.join(VAL_DIR, "perception")
ANNOT_DIR = os.path.join(VAL_DIR, "annotations")
GROUND_TRUTH = os.path.join(ANNOT_DIR, "ground_truth.jsonl")  # NEVER read by inference
INVENTORY = os.path.join(VAL_DIR, "inventory.json")
CANDIDATES = os.path.join(VAL_DIR, "candidate_events.jsonl")
CANDIDATE_HINTS = os.path.join(VAL_DIR, "candidate_source_labels.hidden.jsonl")
OUT_DIR = os.path.join(ROOT, "outputs", "external_validation")  # kept after cleanup
MANIFEST_DIR = os.path.join(ROOT, "models", "frozen_external_validation")
MANIFEST = os.path.join(MANIFEST_DIR, "model_manifest.json")
REPORTS = os.path.join(ROOT, "reports")
LOCK = os.path.join(REPORTS, "EXTERNAL_VALIDATION_LOCK.json")
# the ONLY directories cleanup may remove
TEMPORARY = (RAW_DIR, FRAMES_DIR, FEATURES_DIR, PERCEPTION_DIR)

LABEL = "EXPERIMENTAL_EXTERNAL_VALIDATION"
PRODUCTION_CLASSES = ("Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot", "High Serve",
                      "Flick Serve", "Low Serve")
REJECTION_STATES = ("UNCERTAIN", "NOT_A_STROKE", "INSUFFICIENT_EVIDENCE", "REVIEW_REQUIRED")
ALLOWED_LABELS = PRODUCTION_CLASSES + REJECTION_STATES
GROUPS = {"A": "different source", "B": "different match / players",
          "C": "different real-world recording"}
MIN_PER_CLASS = 30
PREFERRED_PER_CLASS = 50
STATUSES = ("EXTERNAL_VALIDATION_PASS", "EXTERNAL_VALIDATION_PASS_WITH_LIMITATIONS",
            "EXTERNAL_VALIDATION_INSUFFICIENT_DATA", "EXTERNAL_VALIDATION_FAIL",
            "EXTERNAL_VALIDATION_BLOCKED")


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha256_file(path: str, chunk: int = 1 << 22) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def sha256_json(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def rel(path: str) -> str:
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:
        return path.replace(os.sep, "/")


def git_commit():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip() or None
    except OSError:
        return None


def jl(path: str) -> List[Dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
    os.replace(tmp, path)


def write_jsonl(path: str, rows: Iterable[Dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, path)
