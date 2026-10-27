"""
Audit anchors (`audit_anchor/1`): the newest entry hash of every append-only audit log, kept
OUTSIDE the working copy, so that a consistent rewrite of a whole log - which its hash chain
alone cannot reveal - becomes detectable.

WHERE
    $BADMINTON_AUDIT_ANCHOR_DIR when set; otherwise the user's local application-data folder
    (%LOCALAPPDATA%\\badminton_pro\\audit_anchors on Windows, ~/.local/state/badminton_pro/
    audit_anchors elsewhere). A folder inside the repository is refused: it would travel - and
    be rewritten - together with the logs it is meant to check.
WHAT
    <folder>/<repository key>.anchors.jsonl, itself hash-chained: one line per append to a
    covered log, naming the log (repository-relative), its entry count and its newest
    `entry_sha256`.
WHICH LOGS
    Logs inside the repository (the real records) are anchored automatically. Logs anywhere
    else - tests, sandboxes - only when a folder is passed explicitly, so no test ever writes to
    the real anchor journal.
VERIFY (read-only)
    verify(): per log
        CONSISTENT   the log ends exactly at the last anchored entry
        EXTENDED     entries were appended after the last anchor (anchoring failed, or someone
                     appended outside the tools) - a warning, not proof of tampering
        REWRITTEN    the anchored entry is no longer at its position, or the log is shorter
        MISSING      an anchored log no longer exists
        UNANCHORED   a log exists that was never anchored
        ABSENT       no log, no anchor: nothing to check
    plus the anchor journal's own chain.
WHAT IT CANNOT DO
    Prove anything against someone who controls this machine's user account: whoever can
    rewrite a log can usually rewrite the anchor journal as well. It closes the "rewrite the
    whole file consistently" gap for anyone who cannot also reach the anchor folder, and it turns
    a silent rewrite into a visible mismatch for anyone who copies the head hash to a channel
    they control (reports/STROKE_ANNOTATION_GOVERNANCE.md section 7).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION = "audit_anchor/1"
ENV = "BADMINTON_AUDIT_ANCHOR_DIR"


def _entry_sha(entry: Dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k != "entry_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def inside_repository(path: str) -> bool:
    p, r = _norm(path), _norm(ROOT)
    return p == r or p.startswith(r.rstrip("\\/") + os.sep)


def default_dir() -> str:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return os.path.join(base, "badminton_pro", "audit_anchors")
    return os.path.join(os.path.expanduser("~"), ".local", "state", "badminton_pro",
                        "audit_anchors")


def resolve_dir(explicit: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """(folder, None) or (None, why the anchor is unsupported here)."""
    d = explicit or os.environ.get(ENV) or default_dir()
    if not d:
        return None, "NO_ANCHOR_LOCATION"
    if inside_repository(d):
        return None, "ANCHOR_FOLDER_INSIDE_THE_WORKING_COPY"
    return d, None


def repository_key() -> str:
    return hashlib.sha256(_norm(ROOT).encode()).hexdigest()[:12]


def journal_path(folder: str) -> str:
    return os.path.join(folder, "%s.anchors.jsonl" % repository_key())


def log_key(path: str) -> str:
    if inside_repository(path):
        return os.path.relpath(os.path.abspath(path), ROOT).replace("\\", "/")
    return _norm(path)


def _read(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _journal_problems(rows: List[Dict[str, Any]]) -> List[str]:
    out, prev = [], None
    for i, e in enumerate(rows):
        if e.get("prev_anchor_sha256") != prev:
            out.append("anchor %d: broken link" % i)
        if _entry_sha({k: v for k, v in e.items() if k != "anchor_sha256"}) != \
                e.get("anchor_sha256"):
            out.append("anchor %d: content changed" % i)
        prev = e.get("anchor_sha256")
    return out


def anchor(log_path: str, entries: int, head_sha256: str,
           folder: Optional[str] = None) -> Dict[str, Any]:
    """Record a log's head outside the working copy. Never raises: the log entry is already
    written, so a failure here is REPORTED (and shows up as EXTENDED in verify), not hidden."""
    if folder is None and not inside_repository(log_path):
        return {"status": "NOT_COVERED", "reason": "LOG_OUTSIDE_THE_REPOSITORY"}
    d, why = resolve_dir(folder)
    if d is None:
        return {"status": "UNSUPPORTED", "reason": why}
    jp = journal_path(d)
    try:
        rows = _read(jp)
        if _journal_problems(rows):
            return {"status": "ANCHOR_JOURNAL_BROKEN", "journal": os.path.basename(jp)}
        line = {"anchor_version": VERSION, "log": log_key(log_path), "entries": int(entries),
                "head_entry_sha256": head_sha256,
                "anchored_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "prev_anchor_sha256": rows[-1]["anchor_sha256"] if rows else None}
        line["anchor_sha256"] = _entry_sha(line)
        os.makedirs(d, exist_ok=True)
        with open(jp, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(line, sort_keys=True) + "\n")
    except (OSError, ValueError) as exc:
        return {"status": "ANCHOR_WRITE_FAILED", "reason": str(exc)[:200]}
    return {"status": "ANCHORED", "entries": int(entries), "head_entry_sha256": head_sha256}


def verify(log_paths: Iterable[str], folder: Optional[str] = None) -> Dict[str, Any]:
    """Read-only. status OK / WARN / FAIL, and the state of every log."""
    d, why = resolve_dir(folder)
    if d is None:
        return {"version": VERSION, "status": "UNSUPPORTED", "reason": why, "logs": {}}
    jp = journal_path(d)
    try:
        journal = _read(jp)
    except (OSError, ValueError):
        return {"version": VERSION, "status": "FAIL", "reason": "ANCHOR_JOURNAL_UNREADABLE",
                "logs": {}}
    broken = _journal_problems(journal)
    latest = {}
    for a in journal:
        latest[a.get("log")] = a
    logs: Dict[str, Dict[str, Any]] = {}
    for path in log_paths:
        key = log_key(path)
        a = latest.get(key)
        exists = os.path.exists(path)
        try:
            rows = _read(path) if exists else []
        except (OSError, ValueError):
            logs[key] = {"state": "REWRITTEN", "detail": "LOG_UNREADABLE"}
            continue
        chain_ok = all(_entry_sha(e) == e.get("entry_sha256") for e in rows) and all(
            rows[i].get("prev_entry_sha256") == (rows[i - 1].get("entry_sha256") if i else None)
            for i in range(len(rows)))
        if a is None:
            logs[key] = {"state": "UNANCHORED" if exists else "ABSENT", "entries": len(rows),
                         "own_chain": "OK" if chain_ok else "BROKEN"}
            continue
        n, head = int(a.get("entries") or 0), a.get("head_entry_sha256")
        if not exists:
            state, detail = "MISSING", "an anchored log no longer exists"
        elif len(rows) < n or rows[n - 1].get("entry_sha256") != head:
            state, detail = "REWRITTEN", "the anchored entry is not at its anchored position"
        elif len(rows) == n:
            state, detail = "CONSISTENT", None
        else:
            state, detail = "EXTENDED", "%d entr%s after the last anchor" % (
                len(rows) - n, "y" if len(rows) - n == 1 else "ies")
        logs[key] = {"state": state, "detail": detail, "entries": len(rows),
                     "anchored_entries": n, "anchored_head": (head or "")[:16],
                     "own_chain": "OK" if chain_ok else "BROKEN"}
    states = {v["state"] for v in logs.values()} | (
        {"BROKEN"} if any(v.get("own_chain") == "BROKEN" for v in logs.values()) else set())
    if broken or states & {"REWRITTEN", "MISSING", "BROKEN"}:
        status = "FAIL"
    elif states & {"EXTENDED", "UNANCHORED"}:
        status = "WARN"
    else:
        status = "OK"
    # the journal's folder is a local path (it names the user profile): reported only as
    # where it comes from, never verbatim
    return {"version": VERSION, "status": status, "journal": os.path.basename(jp),
            "journal_location": ("$%s" % ENV) if (folder is None and os.environ.get(ENV))
            else ("explicit folder" if folder else "default per-user application-data folder"),
            "journal_chain": "OK" if not broken else "BROKEN",
            "journal_entries": len(journal), "logs": logs}
