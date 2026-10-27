"""
The hybrid identity store: append-only SQLite (brief sections 12, 13, 22, 23).

Every table has triggers that abort UPDATE and DELETE (and INSERT OR REPLACE). Nothing is ever
rewritten: an answer is a STATEMENT row; a correction is another statement row of kind
CORRECTION that names what it corrects; an anchor or gallery entry that is no longer valid gets
an INVALIDATED event, and the original row stays. Each user's statements form a sha256 hash
chain, so a row edited behind the triggers' back is detected.

There is no last-write-wins: a segment the user already answered cannot be answered again by a
plain answer (refused); only an explicit correction with a reason supersedes it. One user's
statements never touch another user's resolution - every query is keyed by user.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Sequence

SCHEMA_VERSION = "hybrid_identity_store/1"
TABLES = ("meta", "users", "tokens", "token_events", "questions", "statements", "anchors",
          "anchor_events", "gallery", "gallery_events", "audit_log")

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
  created_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (token_id TEXT PRIMARY KEY, token_sha256 TEXT NOT NULL UNIQUE,
  user_id TEXT NOT NULL REFERENCES users(user_id), issued_at TEXT NOT NULL,
  expires_at TEXT NOT NULL, issued_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS token_events (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  token_id TEXT NOT NULL REFERENCES tokens(token_id), event TEXT NOT NULL, at TEXT NOT NULL,
  reason TEXT);
CREATE TABLE IF NOT EXISTS questions (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  question_id TEXT NOT NULL, user_id TEXT NOT NULL REFERENCES users(user_id),
  video_id TEXT NOT NULL, kind TEXT NOT NULL, payload_json TEXT NOT NULL, asked_at TEXT NOT NULL,
  UNIQUE(user_id, video_id, question_id));
CREATE TABLE IF NOT EXISTS statements (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  statement_id TEXT NOT NULL UNIQUE, user_id TEXT NOT NULL REFERENCES users(user_id),
  video_id TEXT NOT NULL, identity_segment_id TEXT NOT NULL, me INTEGER, kind TEXT NOT NULL,
  question_id TEXT, selected_player_id TEXT, evidence_key TEXT,
  evidence_snapshot_json TEXT NOT NULL, correction_json TEXT, created_at TEXT NOT NULL,
  confirmation_version TEXT NOT NULL, prev_sha256 TEXT NOT NULL,
  record_sha256 TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS anchors (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  anchor_id TEXT NOT NULL UNIQUE, user_id TEXT NOT NULL REFERENCES users(user_id),
  player_profile_id TEXT NOT NULL, identity_segment_id TEXT NOT NULL,
  source_video_id TEXT NOT NULL, frame_start INTEGER NOT NULL, frame_end INTEGER NOT NULL,
  representative_frames_json TEXT NOT NULL, anchor_features_json TEXT,
  court_context_json TEXT, pose_context_json TEXT, appearance_context_json TEXT,
  jersey_context_json TEXT, created_at TEXT NOT NULL, confidence TEXT NOT NULL,
  confirmation_source TEXT NOT NULL, statement_id TEXT NOT NULL, version TEXT NOT NULL,
  record_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS anchor_events (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  anchor_id TEXT NOT NULL REFERENCES anchors(anchor_id), event TEXT NOT NULL,
  at TEXT NOT NULL, reason TEXT NOT NULL, statement_id TEXT);
CREATE TABLE IF NOT EXISTS gallery (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id TEXT NOT NULL UNIQUE, user_id TEXT NOT NULL REFERENCES users(user_id),
  profile_id TEXT NOT NULL, source_video_id TEXT NOT NULL, identity_segment_id TEXT NOT NULL,
  trust TEXT NOT NULL, origin TEXT NOT NULL, anchor_id TEXT, features_json TEXT NOT NULL,
  admitted_at TEXT NOT NULL, admission_json TEXT NOT NULL, record_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gallery_events (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id TEXT NOT NULL REFERENCES gallery(entry_id), event TEXT NOT NULL, at TEXT NOT NULL,
  reason TEXT NOT NULL, statement_id TEXT);
CREATE TABLE IF NOT EXISTS audit_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL,
  user_id TEXT, action TEXT NOT NULL, outcome TEXT NOT NULL, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_st_user_video ON statements(user_id, video_id, seq);
CREATE INDEX IF NOT EXISTS ix_q_user_video ON questions(user_id, video_id, seq);
CREATE INDEX IF NOT EXISTS ix_g_user ON gallery(user_id, seq);
"""


def _immutable() -> str:
    out = []
    for t in TABLES:
        out.append(f"CREATE TRIGGER IF NOT EXISTS ro_{t}_u BEFORE UPDATE ON {t} BEGIN SELECT "
                   f"RAISE(ABORT, 'hybrid_identity: append-only store; {t} is immutable'); END;")
        out.append(f"CREATE TRIGGER IF NOT EXISTS ro_{t}_d BEFORE DELETE ON {t} BEGIN SELECT "
                   f"RAISE(ABORT, 'hybrid_identity: append-only store; {t} rows are never "
                   f"deleted'); END;")
    return "\n".join(out)


class StoreConflict(Exception):
    pass


def canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def sha(obj: Any) -> str:
    return hashlib.sha256(canon(obj).encode()).hexdigest()


STATEMENT_HASH_FIELDS = ("statement_id", "user_id", "video_id", "identity_segment_id", "me",
                         "kind", "question_id", "selected_player_id", "evidence_key",
                         "evidence_snapshot_json", "correction_json", "created_at",
                         "confirmation_version", "prev_sha256")


def statement_digest(rec: Dict[str, Any]) -> str:
    return sha({k: rec[k] for k in STATEMENT_HASH_FIELDS})


def genesis(user_id: str) -> str:
    return hashlib.sha256(("GENESIS:" + user_id).encode()).hexdigest()


class Store:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        conn = self._raw()
        try:
            conn.executescript(_DDL + "\n" + _immutable())
            if conn.execute("SELECT 1 FROM meta WHERE key='schema'").fetchone() is None:
                conn.execute("INSERT INTO meta(key, value) VALUES ('schema', ?)",
                             (SCHEMA_VERSION,))
        finally:
            conn.close()

    def _raw(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None,
                               check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA recursive_triggers=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    @contextlib.contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._raw()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            raise StoreConflict(str(exc)) from None
        except sqlite3.DatabaseError as exc:
            if "hybrid_identity:" in str(exc):
                raise StoreConflict(str(exc)) from None
            raise
        finally:
            conn.close()

    @contextlib.contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self._raw()
        try:
            yield conn
        finally:
            conn.close()


def rows(cur) -> List[Dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


def statements(conn, user_id: str, video_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """ONE user's statements (optionally one video), in append order."""
    if video_id is None:
        return rows(conn.execute("SELECT * FROM statements WHERE user_id=? ORDER BY seq",
                                 (user_id,)))
    return rows(conn.execute("SELECT * FROM statements WHERE user_id=? AND video_id=? "
                             "ORDER BY seq", (user_id, video_id)))


def chain_head(conn, user_id: str) -> str:
    r = conn.execute("SELECT record_sha256 FROM statements WHERE user_id=? ORDER BY seq DESC "
                     "LIMIT 1", (user_id,)).fetchone()
    return r["record_sha256"] if r else genesis(user_id)


def verify_chain(recs: Sequence[Dict[str, Any]], user_id: str) -> List[str]:
    problems, prev = [], genesis(user_id)
    for r in recs:
        if r["prev_sha256"] != prev:
            problems.append(f"{r['statement_id']}: chain link broken")
        if statement_digest(r) != r["record_sha256"]:
            problems.append(f"{r['statement_id']}: content does not match its sha256")
        prev = r["record_sha256"]
    return problems


def valid(conn, table: str, key: str, ids_table: str, user_id: str) -> List[Dict[str, Any]]:
    """Rows of `table` for one user without an INVALIDATED event."""
    return rows(conn.execute(
        f"SELECT * FROM {table} t WHERE t.user_id=? AND NOT EXISTS (SELECT 1 FROM {ids_table} e "
        f"WHERE e.{key}=t.{key} AND e.event='INVALIDATED') ORDER BY t.seq", (user_id,)))
