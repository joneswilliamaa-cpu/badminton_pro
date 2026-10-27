"""
Atomic artifact writing with provenance.

WHY ATOMIC
    A report half-written by an interrupted run is worse than no report: it looks like
    evidence. Every write goes to a temporary file in the same directory and is then
    replaced into place, so a reader sees either the previous version or the complete new
    one.

WHY PREVIOUS REPORTS ARE PRESERVED
    Historical evidence is the audit trail. A superseded report is moved aside with a
    timestamp rather than overwritten, unless the caller explicitly says not to.
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import shutil
import sys
from typing import Any, Dict, Iterable, Optional, Sequence

from stroke_governance import PIPELINE_VERSION

HISTORY_DIR = "_superseded"


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha256_file(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def provenance(inputs: Optional[Sequence[str]] = None,
               root: str = ".") -> Dict[str, Any]:
    """Timestamp, versions and input hashes - the reproducibility block."""
    return {
        "generated_at": now(),
        "pipeline_version": PIPELINE_VERSION,
        "python": sys.version.split()[0],
        "input_hashes": {p: sha256_file(os.path.join(root, p))
                         for p in (inputs or [])},
        "deterministic": ("This artifact is a pure function of its inputs; rerunning "
                          "with the same inputs reproduces it apart from the "
                          "timestamp."),
    }


def _preserve(path: str, keep_history: bool) -> Optional[str]:
    if not keep_history or not os.path.exists(path):
        return None
    directory = os.path.join(os.path.dirname(path) or ".", HISTORY_DIR)
    os.makedirs(directory, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = os.path.basename(path)
    target = os.path.join(directory, f"{base}.{stamp}")
    shutil.copy2(path, target)
    return target


def write_json(path: str, payload: Dict[str, Any],
               keep_history: bool = True) -> Dict[str, Any]:
    """Atomically write a JSON artifact, preserving any previous version."""
    preserved = _preserve(path, keep_history)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=1, default=str))
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return {"path": path, "bytes": os.path.getsize(path),
            "sha256": sha256_file(path), "previous_preserved_as": preserved}


def write_jsonl(path: str, header: Dict[str, Any], rows: Iterable[dict],
                keep_history: bool = True) -> Dict[str, Any]:
    """Atomically write a JSONL artifact with a header record."""
    preserved = _preserve(path, keep_history)
    tmp = path + ".tmp"
    count = 0
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({**header, "_header": True},
                                ensure_ascii=False, default=str) + "\n")
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            count += 1
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return {"path": path, "rows": count, "bytes": os.path.getsize(path),
            "sha256": sha256_file(path), "previous_preserved_as": preserved}
