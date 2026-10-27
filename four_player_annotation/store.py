"""
Persistence: one SQLite file per store.

WHY SQLITE: it is in the standard library (nothing new to install), every change is one atomic
transaction (a crash mid-save loses the change, never half of it), and the file is not one of
the text formats the project's repository-wide label audits read - so a store of real
annotations is found by those audits only when a person EXPORTS it.

TABLES
    meta            schema version and the store's mode: REAL or SYNTHETIC (never both)
    events          the current state of each event, with a revision number
    match_settings  per video: the track -> slot map and the team map, set by people
    review_records  the blind two-pass protocol's records (samples, pass readings,
                    adjudications), each with a revision number; read and written only through
                    `blind.py`, which enforces who may see what. Added with CREATE ... IF NOT
                    EXISTS, so a store made before it simply gains the empty table
    audit           APPEND-ONLY history: every create, edit, status change, setting and export,
                    each entry hash-chained to the previous one. Triggers refuse UPDATE and
                    DELETE on this table.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional

STORE_VERSION = "four_player_annotation_store/1"
REAL, SYNTHETIC = "REAL", "SYNTHETIC"

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    video_sha256 TEXT NOT NULL,
    origin_key TEXT NOT NULL,
    contact_frame INTEGER NOT NULL,
    status TEXT NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL,
    record TEXT NOT NULL,
    UNIQUE (video_sha256, origin_key));
CREATE TABLE IF NOT EXISTS match_settings (
    video_sha256 TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    revision INTEGER NOT NULL, PRIMARY KEY (video_sha256, key));
CREATE TABLE IF NOT EXISTS review_records (
    kind TEXT NOT NULL, key TEXT NOT NULL, video_sha256 TEXT NOT NULL,
    revision INTEGER NOT NULL, record TEXT NOT NULL, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    event_id TEXT, video_sha256 TEXT, detail TEXT NOT NULL,
    prev_sha256 TEXT, entry_sha256 TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
    BEGIN SELECT RAISE(ABORT, 'audit history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
    BEGIN SELECT RAISE(ABORT, 'audit history is append-only'); END;
"""


class StoreError(ValueError):
    pass


class ConflictError(StoreError):
    """The event changed since the caller read it (another tab or person saved first)."""


def _entry_sha(prev: Optional[str], at: str, actor: str, action: str, event_id: Optional[str],
               video_sha: Optional[str], detail: str) -> str:
    raw = json.dumps([prev, at, actor, action, event_id, video_sha, detail],
                     separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path: str, mode: str):
        if mode not in (REAL, SYNTHETIC):
            raise StoreError("mode must be REAL or SYNTHETIC")
        self.path = path
        self.mode = mode
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            self._open(mode)
        except BaseException:
            self._db.close()        # a refused store must not keep its file open (and locked)
            raise

    def _open(self, mode: str) -> None:
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript(_DDL)
        with self._tx():
            rows = dict(self._db.execute("SELECT key, value FROM meta").fetchall())
            if not rows:
                self._db.execute("INSERT INTO meta VALUES ('store_version', ?)", (STORE_VERSION,))
                self._db.execute("INSERT INTO meta VALUES ('mode', ?)", (mode,))
            elif rows.get("mode") != mode:
                raise StoreError("this store holds %s data and cannot be opened as %s: synthetic "
                                 "and real annotations are never mixed" % (rows.get("mode"),
                                                                            mode))
            elif rows.get("store_version") != STORE_VERSION:
                raise StoreError("unknown store version %r" % rows.get("store_version"))

    # ------------------------------------------------------------------ plumbing
    class _Tx:
        def __init__(self, store):
            self.s = store

        def __enter__(self):
            self.s._lock.acquire()
            self.s._db.execute("BEGIN IMMEDIATE")
            return self.s._db

        def __exit__(self, kind, exc, tb):
            try:
                self.s._db.execute("COMMIT" if kind is None else "ROLLBACK")
            finally:
                self.s._lock.release()
            return False

    def _tx(self):
        return Store._Tx(self)

    def close(self) -> None:
        self._db.close()

    def _audit(self, db, at: str, actor: str, action: str, event_id: Optional[str],
               video_sha: Optional[str], detail: Dict[str, Any]) -> None:
        prev = db.execute("SELECT entry_sha256 FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev = prev[0] if prev else None
        d = json.dumps(detail, sort_keys=True, ensure_ascii=False, default=str)
        db.execute("INSERT INTO audit (at, actor, action, event_id, video_sha256, detail, "
                   "prev_sha256, entry_sha256) VALUES (?,?,?,?,?,?,?,?)",
                   (at, actor, action, event_id, video_sha, d, prev,
                    _entry_sha(prev, at, actor, action, event_id, video_sha, d)))

    # ------------------------------------------------------------------ events
    def insert_event(self, rec: Dict[str, Any], origin_key: str, actor: str, action: str,
                     at: str, detail: Optional[Dict[str, Any]] = None) -> int:
        with self._tx() as db:
            try:
                db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
                           (rec["event_id"], rec["video_sha256"], origin_key,
                            rec["contact_frame"], rec["status"], int(rec["deleted"]), 1,
                            json.dumps(rec, sort_keys=True, ensure_ascii=False)))
            except sqlite3.IntegrityError as exc:
                raise StoreError("DUPLICATE_EVENT: %s" % exc) from exc
            self._audit(db, at, actor, action, rec["event_id"], rec["video_sha256"],
                        {**(detail or {}), "after": rec})
        return 1

    def update_event(self, rec: Dict[str, Any], expected_revision: int, actor: str,
                     action: str, at: str, detail: Optional[Dict[str, Any]] = None) -> int:
        with self._tx() as db:
            row = db.execute("SELECT revision, record FROM events WHERE event_id=?",
                             (rec["event_id"],)).fetchone()
            if row is None:
                raise StoreError("NO_SUCH_EVENT")
            if row[0] != expected_revision:
                raise ConflictError("EVENT_CHANGED_SINCE_IT_WAS_READ (revision %d, now %d)"
                                    % (expected_revision, row[0]))
            before = json.loads(row[1])
            new_rev = row[0] + 1
            db.execute("UPDATE events SET contact_frame=?, status=?, deleted=?, revision=?, "
                       "record=? WHERE event_id=?",
                       (rec["contact_frame"], rec["status"], int(rec["deleted"]), new_rev,
                        json.dumps(rec, sort_keys=True, ensure_ascii=False), rec["event_id"]))
            changed = {k: [before.get(k), rec.get(k)] for k in sorted(set(before) | set(rec))
                       if before.get(k) != rec.get(k) and k != "modified_at"}
            self._audit(db, at, actor, action, rec["event_id"], rec["video_sha256"],
                        {**(detail or {}), "revision": new_rev, "changed": changed})
        return new_rev

    def get(self, event_id: str) -> Optional[Dict[str, Any]]:
        row = self._db.execute("SELECT record, revision FROM events WHERE event_id=?",
                               (event_id,)).fetchone()
        if not row:
            return None
        rec = json.loads(row[0])
        rec["_revision"] = row[1]
        return rec

    def events(self, video_sha256: Optional[str] = None, include_deleted: bool = False
               ) -> List[Dict[str, Any]]:
        q, args = "SELECT record, revision FROM events", []
        where = []
        if video_sha256:
            where.append("video_sha256=?")
            args.append(video_sha256)
        if not include_deleted:
            where.append("deleted=0")
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY video_sha256, contact_frame, event_id"
        out = []
        for rec, rev in self._db.execute(q, args).fetchall():
            r = json.loads(rec)
            r["_revision"] = rev
            out.append(r)
        return out

    # ------------------------------------------------------------------ settings
    def setting(self, video_sha256: str, key: str) -> Optional[Dict[str, Any]]:
        row = self._db.execute("SELECT value, revision FROM match_settings WHERE "
                               "video_sha256=? AND key=?", (video_sha256, key)).fetchone()
        if not row:
            return None
        return {"value": json.loads(row[0]), "revision": row[1]}

    def put_setting(self, video_sha256: str, key: str, value: Any, actor: str, at: str) -> int:
        with self._tx() as db:
            row = db.execute("SELECT revision, value FROM match_settings WHERE video_sha256=? "
                             "AND key=?", (video_sha256, key)).fetchone()
            rev = (row[0] + 1) if row else 1
            db.execute("INSERT OR REPLACE INTO match_settings VALUES (?,?,?,?)",
                       (video_sha256, key, json.dumps(value, sort_keys=True), rev))
            self._audit(db, at, actor, "SET_" + key.upper(), None, video_sha256,
                        {"before": json.loads(row[1]) if row else None, "after": value,
                         "revision": rev})
        return rev

    # ------------------------------------------------------------------ review records
    def insert_record(self, kind: str, key: str, video_sha256: str, rec: Dict[str, Any],
                      actor: str, action: str, at: str) -> int:
        with self._tx() as db:
            try:
                db.execute("INSERT INTO review_records VALUES (?,?,?,?,?)",
                           (kind, key, video_sha256, 1,
                            json.dumps(rec, sort_keys=True, ensure_ascii=False)))
            except sqlite3.IntegrityError as exc:
                raise StoreError("DUPLICATE_RECORD: %s %s" % (kind, key)) from exc
            self._audit(db, at, actor, action, key, video_sha256, {"kind": kind, "after": rec})
        return 1

    def update_record(self, kind: str, key: str, rec: Dict[str, Any], expected_revision: int,
                      actor: str, action: str, at: str) -> int:
        with self._tx() as db:
            row = db.execute("SELECT revision, record, video_sha256 FROM review_records "
                             "WHERE kind=? AND key=?", (kind, key)).fetchone()
            if row is None:
                raise StoreError("NO_SUCH_RECORD: %s %s" % (kind, key))
            if row[0] != expected_revision:
                raise ConflictError("RECORD_CHANGED_SINCE_IT_WAS_READ (revision %d, now %d)"
                                    % (expected_revision, row[0]))
            before = json.loads(row[1])
            new_rev = row[0] + 1
            db.execute("UPDATE review_records SET revision=?, record=? WHERE kind=? AND key=?",
                       (new_rev, json.dumps(rec, sort_keys=True, ensure_ascii=False), kind,
                        key))
            changed = {k: [before.get(k), rec.get(k)] for k in sorted(set(before) | set(rec))
                       if before.get(k) != rec.get(k) and k != "modified_at"}
            self._audit(db, at, actor, action, key, row[2],
                        {"kind": kind, "revision": new_rev, "changed": changed})
        return new_rev

    def get_record(self, kind: str, key: str) -> Optional[Dict[str, Any]]:
        row = self._db.execute("SELECT record, revision FROM review_records WHERE kind=? AND "
                               "key=?", (kind, key)).fetchone()
        if not row:
            return None
        rec = json.loads(row[0])
        rec["_revision"] = row[1]
        return rec

    def records(self, kind: str, video_sha256: Optional[str] = None) -> List[Dict[str, Any]]:
        q, args = "SELECT record, revision FROM review_records WHERE kind=?", [kind]
        if video_sha256:
            q += " AND video_sha256=?"
            args.append(video_sha256)
        out = []
        for rec, rev in self._db.execute(q + " ORDER BY key", args).fetchall():
            r = json.loads(rec)
            r["_revision"] = rev
            out.append(r)
        return out

    # ------------------------------------------------------------------ audit
    def note(self, actor: str, action: str, at: str, detail: Dict[str, Any],
             video_sha256: Optional[str] = None) -> None:
        with self._tx() as db:
            self._audit(db, at, actor, action, None, video_sha256, detail)

    def history(self, event_id: Optional[str] = None) -> List[Dict[str, Any]]:
        q = "SELECT seq, at, actor, action, event_id, video_sha256, detail, prev_sha256, " \
            "entry_sha256 FROM audit"
        args = []
        if event_id:
            q += " WHERE event_id=?"
            args.append(event_id)
        rows = self._db.execute(q + " ORDER BY seq", args).fetchall()
        keys = ("seq", "at", "actor", "action", "event_id", "video_sha256", "detail",
                "prev_sha256", "entry_sha256")
        out = []
        for r in rows:
            d = dict(zip(keys, r))
            d["detail"] = json.loads(d["detail"])
            out.append(d)
        return out

    def verify_chain(self) -> List[str]:
        problems, prev = [], None
        for r in self._db.execute("SELECT seq, at, actor, action, event_id, video_sha256, "
                                  "detail, prev_sha256, entry_sha256 FROM audit ORDER BY seq"):
            seq, at, actor, action, eid, vsha, detail, p, e = r
            if p != prev:
                problems.append("entry %d: broken link" % seq)
            if _entry_sha(p, at, actor, action, eid, vsha, detail) != e:
                problems.append("entry %d: content changed" % seq)
            prev = e
        return problems
