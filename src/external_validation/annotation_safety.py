"""
Reliability for the blind annotation app (brief section 27): a decoder crash must never lose a
saved label, and the reviewer must be able to carry on where they were.

The annotation CONTRACT is untouched: records are still written only by `annotation.record` /
`annotation.withdraw`, with the same schema, the same reviewer-scope rule and the same LOCK.
This module adds, around that contract:

    SafeVideoReader     one decoder per video behind a lock (the 2026-10-06 crash was concurrent
                        seeks on ONE shared FFmpeg context: `fctx->async_lock` in
                        libavcodec/pthread_frame.c), FFmpeg frame-threading off, a re-open on a
                        failed read, and LAST-SAFE-FRAME recovery: the nearest readable frame,
                        reported as such, never shown as the requested one
    journal             a write-ahead transaction log per reviewer: BEGIN (the label the reviewer
                        submitted) is fsynced before `annotation.record` runs, COMMITTED after
                        the record is durable. A BEGIN without COMMIT is checked against the
                        store on start: present -> RECOVERED; absent -> shown to the reviewer to
                        re-submit. Nothing is ever written to the store on the reviewer's behalf
    durable()           fsync of the store after a write (the contract closes the file; this
                        makes the bytes survive an OS-level crash too)
    read_store()        a tolerant reader: intact records + damaged lines (a crash mid-write
                        leaves a truncated last line, which makes a strict reader refuse the
                        whole store and the labels LOOK lost)
    repair_store()      explicit, backed-up repair: the damaged lines move to a quarantine file,
                        the intact lines are rewritten atomically. Never automatic
    checkpoint          per reviewer: video, frame, candidate and the unsaved form (draft
                        autosave), written atomically on every change and restored on start
                        (resume / session recovery after a restart)
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from typing import Dict, List, Optional, Tuple

# FFmpeg frame-threading is the code path that asserted; one decoding thread per capture
# avoids it. Set before any capture is opened; an explicit operator setting wins.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "threads;1")

from src.external_validation import common as K                    # noqa: E402

SAFETY_DIR = os.path.join(K.ANNOT_DIR, "_safety")
JOURNAL_DIR = os.path.join(SAFETY_DIR, "journal")
CHECKPOINT_DIR = os.path.join(SAFETY_DIR, "sessions")
DECODER_LOG = os.path.join(SAFETY_DIR, "decoder_errors.jsonl")

OK, OK_AFTER_REOPEN, NEAREST_SAFE_FRAME, UNREADABLE = (
    "OK", "OK_AFTER_REOPEN", "NEAREST_SAFE_FRAME", "UNREADABLE")


def _safe_name(s: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in str(s))[:120] or "_"


def _append_durable(path: str, rec: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = (json.dumps(rec, ensure_ascii=False, default=str) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0),
                 0o644)
    try:
        os.write(fd, line)                       # one write call per line
        os.fsync(fd)
    finally:
        os.close(fd)


_PATH_LOCKS: Dict[str, threading.Lock] = {}
_PATH_LOCKS_GUARD = threading.Lock()


def _path_lock(path: str) -> threading.Lock:
    with _PATH_LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(os.path.abspath(path), threading.Lock())


def _write_atomic(path: str, data: dict) -> None:
    """Temp file + fsync + replace. Writers of one path are serialised, and a replace that
    Windows refuses for a moment (another process has the file open) is retried; the temp file
    never survives a failure."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{uuid.uuid4().hex}.part"
    with _path_lock(path):
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=1, default=str)
                fh.flush()
                os.fsync(fh.fileno())
            for i in range(20):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:
                    if i == 19:
                        raise
                    time.sleep(0.02 * (i + 1))
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass


# ======================================================================= decoding
class SafeVideoReader:
    """Serialised, recoverable frame reads from one video. `read(f)` returns
    (rgb image | None, the frame actually decoded | None, status)."""

    def __init__(self, path: str, search: int = 12, capture_factory=None,
                 log_path: Optional[str] = None):
        self.path = path
        self.search = int(search)
        self.lock = threading.Lock()
        self._factory = capture_factory
        self.cap = None
        self.errors: List[dict] = []
        self.log_path = log_path              # None: the module's DECODER_LOG at log time

    def _open(self):
        if self._factory is not None:
            return self._factory(self.path)
        import cv2
        return cv2.VideoCapture(self.path)

    def _read_raw(self, f: int):
        try:
            if self.cap is None:
                self.cap = self._open()
            import cv2
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
            ok, img = self.cap.read()
            if not ok or img is None:
                return None
            return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        except Exception as exc:                                         # noqa: BLE001
            self._log("READ_EXCEPTION", f, f"{type(exc).__name__}: {exc}"[:200])
            return None

    def _reopen(self) -> None:
        try:
            if self.cap is not None:
                self.cap.release()
        except Exception:                                                # noqa: BLE001
            pass
        self.cap = None

    def _log(self, kind: str, frame: int, detail: str = "") -> None:
        rec = {"at": K.now(), "video": self.path, "frame": int(frame), "kind": kind,
               "detail": detail}
        self.errors.append(rec)
        path = self.log_path or DECODER_LOG
        if path:
            try:
                _append_durable(path, rec)
            except OSError:
                pass

    def read(self, f: int) -> Tuple[Optional[object], Optional[int], str]:
        f = max(0, int(f))
        with self.lock:
            img = self._read_raw(f)
            if img is not None:
                return img, f, OK
            self._log("READ_FAILED", f)
            self._reopen()
            img = self._read_raw(f)
            if img is not None:
                return img, f, OK_AFTER_REOPEN
            for d in range(1, self.search + 1):
                for g in (f - d, f + d):
                    if g < 0:
                        continue
                    img = self._read_raw(g)
                    if img is not None:
                        self._log("NEAREST_SAFE_FRAME", f, f"showing {g}")
                        return img, g, NEAREST_SAFE_FRAME
            self._log("UNREADABLE", f)
            return None, None, UNREADABLE


# ======================================================================= store
def durable(path: str) -> None:
    """fsync an existing file (after `annotation.record` closed it)."""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def read_store(path: str = K.GROUND_TRUTH) -> Tuple[List[dict], List[dict]]:
    """(intact records, damaged lines) - never raises on a damaged line."""
    good, bad = [], []
    if not os.path.exists(path):
        return good, bad
    with open(path, "rb") as fh:
        raw = fh.read()
    lines = raw.split(b"\n")
    for i, ln in enumerate(lines):
        if not ln.strip():
            continue
        try:
            good.append(json.loads(ln.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError):
            bad.append({"line": i + 1, "bytes": len(ln), "last_line": i >= len(lines) - 2,
                        "head": ln[:80].decode("utf-8", "replace")})
    return good, bad


def latest_per_event(records: List[dict]) -> List[dict]:
    """The same view `annotation.ground_truth` gives (latest record per event, withdrawn
    removed), from already-parsed records."""
    last = {}
    for r in records:
        if isinstance(r, dict) and r.get("event_id"):
            last[r["event_id"]] = r
    return [r for r in last.values() if not r.get("withdrawn")]


def repair_store(path: str = K.GROUND_TRUTH) -> dict:
    """Explicit repair after a crash mid-write: back the store up, move the damaged lines to
    `<store>.quarantine.jsonl`, rewrite the intact lines atomically. Never loses an intact line."""
    good, bad = read_store(path)
    if not bad:
        return {"status": "NOTHING_TO_REPAIR", "records": len(good)}
    stamp = time.strftime("%Y%m%dT%H%M%S")
    backup = f"{path}.backup-{stamp}"
    shutil.copy2(path, backup)
    with open(path, "rb") as fh:
        lines = fh.read().split(b"\n")
    bad_ix = {b["line"] - 1 for b in bad}
    with open(f"{path}.quarantine.jsonl", "ab") as q:
        for i in sorted(bad_ix):
            q.write(lines[i] + b"\n")
    tmp = f"{path}.{uuid.uuid4().hex}.part"
    with open(tmp, "wb") as fh:
        for i, ln in enumerate(lines):
            if ln.strip() and i not in bad_ix:
                fh.write(ln + b"\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    after, still_bad = read_store(path)
    if len(after) != len(good) or still_bad:
        shutil.copy2(backup, path)                       # restore: never leave a worse store
        return {"status": "REPAIR_ABORTED_RESTORED", "backup": backup}
    return {"status": "REPAIRED", "records": len(after), "quarantined": len(bad),
            "backup": backup}


# ======================================================================= journal
def _journal(reviewer: str, root: Optional[str] = None) -> str:
    return os.path.join(root or JOURNAL_DIR, f"{_safe_name(reviewer)}.jsonl")


def begin(reviewer: str, payload: dict, root: Optional[str] = None) -> str:
    """Write-ahead: the submitted label is durable BEFORE the store is touched."""
    txn = uuid.uuid4().hex
    _append_durable(_journal(reviewer, root), {"txn": txn, "state": "BEGIN", "at": K.now(),
                                               "payload": payload})
    return txn


def commit(reviewer: str, txn: str, event_id: str, root: Optional[str] = None) -> None:
    _append_durable(_journal(reviewer, root), {"txn": txn, "state": "COMMITTED", "at": K.now(),
                                               "event_id": event_id})


def abort(reviewer: str, txn: str, why: str, root: Optional[str] = None) -> None:
    _append_durable(_journal(reviewer, root), {"txn": txn, "state": "ABORTED", "at": K.now(),
                                               "why": str(why)[:300]})


def recover(reviewer: str, store: str = K.GROUND_TRUTH, root: Optional[str] = None
            ) -> List[dict]:
    """Every BEGIN without COMMIT / ABORT. If the store holds the label (the crash came after
    the write) it is marked RECOVERED; otherwise it is returned for the reviewer to re-submit
    (status UNCOMMITTED) - never written on their behalf."""
    path = _journal(reviewer, root)
    if not os.path.exists(path):
        return []
    rows, _ = read_store(path)
    closed = {r["txn"] for r in rows if r.get("state") in ("COMMITTED", "ABORTED",
                                                            "RECOVERED", "DISMISSED")}
    open_ = [r for r in rows if r.get("state") == "BEGIN" and r["txn"] not in closed]
    if not open_:
        return []
    recs, _ = read_store(store)
    out = []
    for r in open_:
        p = r.get("payload") or {}
        if p.get("kind") == "withdraw":
            hit = next((s for s in recs if s.get("event_id") == p.get("event_id") and
                        s.get("withdrawn") and s.get("withdrawn_by") == p.get("reviewer")),
                       None)
        else:
            hit = next((s for s in recs if s.get("event_id") == p.get("event_id") and
                        s.get("ground_truth_class") == p.get("label") and
                        s.get("reviewer") == p.get("reviewer") and not s.get("withdrawn")),
                       None)
        if hit is not None:
            _append_durable(path, {"txn": r["txn"], "state": "RECOVERED", "at": K.now(),
                                   "event_id": hit["event_id"]})
            out.append(dict(r, status="RECOVERED"))
        else:
            out.append(dict(r, status="UNCOMMITTED"))
    return out


def dismiss(reviewer: str, txn: str, root: Optional[str] = None) -> None:
    """The reviewer chose not to re-submit an uncommitted label."""
    _append_durable(_journal(reviewer, root), {"txn": txn, "state": "DISMISSED", "at": K.now()})


# ======================================================================= checkpoint
def _checkpoint(reviewer: str, root: Optional[str] = None) -> str:
    return os.path.join(root or CHECKPOINT_DIR, f"{_safe_name(reviewer)}.json")


def save_checkpoint(reviewer: str, state: dict, root: Optional[str] = None) -> None:
    """Position + unsaved draft, atomically (a crash leaves the old or the new file, never a
    half-written one)."""
    _write_atomic(_checkpoint(reviewer, root), dict(state, saved_at=K.now()))


def load_checkpoint(reviewer: str, root: Optional[str] = None) -> Dict:
    path = _checkpoint(reviewer, root)
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}
