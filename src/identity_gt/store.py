"""
The authoritative identity ground-truth store: SQLite, append-only BY THE DATABASE.

Every table has triggers that abort UPDATE and DELETE (and `INSERT OR REPLACE`, whose implicit
delete fires them because `recursive_triggers` is on). State is never a mutable column: a
session's status is its latest `session_events` row, an assignment's is its latest
`assignment_events` row, a token's revocation is a `token_events` row.

Database-level guards (they hold even if the service layer had a bug):
  * no submission after the assignment is LOCKED or REVOKED;
  * a submission only while the session is REVIEWING, by a PRIMARY assignment of that session;
  * an adjudication only while the session is in ADJUDICATION, for one of its disagreements;
  * a session transition must start from the session's current status (no lost races).

Query-level isolation: the only function that returns submissions of more than one assignment,
`locked_session_submissions`, carries "both primary assignments are LOCKED" in its own WHERE
clause, so no caller can read reviewer B's rows while either review is open.

Each assignment's submissions form a sha256 hash chain (prev_sha256 -> submission_sha256), and
its LOCK records the chain head, so a row inserted or altered behind the triggers' back is
detected by `verify_chain`.
"""
from __future__ import annotations

import contextlib
import os
import sqlite3
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from src.identity_gt import schema as S

STORE_SCHEMA_VERSION = "identity_gt_store/1"

TABLES: Tuple[str, ...] = (
    "meta", "manifests", "sessions", "session_events", "assignments", "assignment_events",
    "tokens", "token_events", "submissions", "agreement_snapshots", "disagreements",
    "adjudications", "ground_truth_versions", "audit_log")

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS manifests (
  manifest_id TEXT PRIMARY KEY, benchmark_version TEXT NOT NULL, dataset_version TEXT NOT NULL,
  manifest_sha256 TEXT NOT NULL, path TEXT NOT NULL, registered_at TEXT NOT NULL,
  registered_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY, manifest_id TEXT NOT NULL REFERENCES manifests(manifest_id),
  manifest_sha256 TEXT NOT NULL, dataset_version TEXT NOT NULL, benchmark_version TEXT NOT NULL,
  video_id TEXT NOT NULL, video_sha256 TEXT NOT NULL, created_at TEXT NOT NULL,
  created_by TEXT NOT NULL, metadata_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS session_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL REFERENCES sessions(session_id),
  from_status TEXT, to_status TEXT NOT NULL, at TEXT NOT NULL, by_reviewer TEXT NOT NULL,
  reason TEXT);
CREATE TABLE IF NOT EXISTS assignments (
  assignment_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
  reviewer_id TEXT NOT NULL, reviewer_role TEXT NOT NULL, assigned_at TEXT NOT NULL,
  assigned_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assignment_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id),
  event TEXT NOT NULL, at TEXT NOT NULL, by_reviewer TEXT NOT NULL, head_sha256 TEXT,
  reason TEXT);
CREATE TABLE IF NOT EXISTS tokens (
  token_id TEXT PRIMARY KEY, token_sha256 TEXT NOT NULL UNIQUE, role TEXT NOT NULL,
  reviewer_id TEXT NOT NULL, session_id TEXT, assignment_id TEXT, issued_at TEXT NOT NULL,
  expires_at TEXT NOT NULL, issued_by TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS token_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, token_id TEXT NOT NULL REFERENCES tokens(token_id),
  event TEXT NOT NULL, at TEXT NOT NULL, by_reviewer TEXT NOT NULL, reason TEXT);
CREATE TABLE IF NOT EXISTS submissions (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL UNIQUE,
  session_id TEXT NOT NULL REFERENCES sessions(session_id),
  assignment_id TEXT NOT NULL REFERENCES assignments(assignment_id),
  reviewer_id TEXT NOT NULL, video_id TEXT NOT NULL, item_id TEXT NOT NULL,
  track_segment_id TEXT NOT NULL, identity_segment_id TEXT NOT NULL,
  revision INTEGER NOT NULL, segment_index INTEGER NOT NULL, segment_count INTEGER NOT NULL,
  frame_start INTEGER NOT NULL, frame_end INTEGER NOT NULL, semantic_identity TEXT NOT NULL,
  uncertainty TEXT NOT NULL, off_court INTEGER NOT NULL, transition_boundary INTEGER NOT NULL,
  note TEXT NOT NULL, annotation_version TEXT NOT NULL, submitted_at TEXT NOT NULL,
  prev_sha256 TEXT NOT NULL, submission_sha256 TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS agreement_snapshots (
  session_id TEXT PRIMARY KEY REFERENCES sessions(session_id), computed_at TEXT NOT NULL,
  report_json TEXT NOT NULL, report_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS disagreements (
  disagreement_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
  item_id TEXT NOT NULL, ordinal INTEGER NOT NULL, record_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS adjudications (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, adjudication_id TEXT NOT NULL UNIQUE,
  session_id TEXT NOT NULL REFERENCES sessions(session_id),
  disagreement_id TEXT NOT NULL REFERENCES disagreements(disagreement_id),
  adjudicator_id TEXT NOT NULL, assignment_id TEXT NOT NULL, final_identity TEXT NOT NULL,
  final_uncertainty TEXT NOT NULL, rationale TEXT NOT NULL, created_at TEXT NOT NULL,
  adjudication_version INTEGER NOT NULL, prev_sha256 TEXT NOT NULL,
  adjudication_sha256 TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS ground_truth_versions (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
  ground_truth_version TEXT NOT NULL UNIQUE, ground_truth_hash TEXT NOT NULL,
  frozen_at TEXT NOT NULL, frozen_by TEXT NOT NULL, directory TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, token_id TEXT, reviewer_id TEXT,
  role TEXT, session_id TEXT, assignment_id TEXT, action TEXT NOT NULL, outcome TEXT NOT NULL,
  detail TEXT);
CREATE INDEX IF NOT EXISTS ix_sub_assignment ON submissions(assignment_id, seq);
CREATE INDEX IF NOT EXISTS ix_sub_session ON submissions(session_id, seq);
CREATE INDEX IF NOT EXISTS ix_sev_session ON session_events(session_id, seq);
CREATE INDEX IF NOT EXISTS ix_aev_assignment ON assignment_events(assignment_id, seq);
CREATE INDEX IF NOT EXISTS ix_adj_disagreement ON adjudications(disagreement_id, seq);

CREATE TRIGGER IF NOT EXISTS g_submission_open BEFORE INSERT ON submissions
WHEN EXISTS (SELECT 1 FROM assignment_events WHERE assignment_id = NEW.assignment_id
             AND event IN ('LOCKED', 'REVOKED'))
BEGIN SELECT RAISE(ABORT, 'identity_gt: assignment is locked or revoked; submissions are final'); END;

CREATE TRIGGER IF NOT EXISTS g_submission_reviewing BEFORE INSERT ON submissions
WHEN (SELECT to_status FROM session_events WHERE session_id = NEW.session_id
      ORDER BY seq DESC LIMIT 1) IS NOT 'REVIEWING'
BEGIN SELECT RAISE(ABORT, 'identity_gt: submissions are accepted only while the session is REVIEWING'); END;

CREATE TRIGGER IF NOT EXISTS g_submission_primary BEFORE INSERT ON submissions
WHEN NOT EXISTS (SELECT 1 FROM assignments WHERE assignment_id = NEW.assignment_id
                 AND session_id = NEW.session_id AND reviewer_id = NEW.reviewer_id
                 AND reviewer_role IN ('PRIMARY_A', 'PRIMARY_B'))
BEGIN SELECT RAISE(ABORT, 'identity_gt: a submission must come from a primary assignment of its own session'); END;

CREATE TRIGGER IF NOT EXISTS g_adjudication_open BEFORE INSERT ON adjudications
WHEN (SELECT to_status FROM session_events WHERE session_id = NEW.session_id
      ORDER BY seq DESC LIMIT 1) IS NOT 'ADJUDICATION'
  OR NOT EXISTS (SELECT 1 FROM disagreements WHERE disagreement_id = NEW.disagreement_id
                 AND session_id = NEW.session_id)
  OR NOT EXISTS (SELECT 1 FROM assignments WHERE assignment_id = NEW.assignment_id
                 AND session_id = NEW.session_id AND reviewer_role = 'ADJUDICATOR'
                 AND reviewer_id = NEW.adjudicator_id)
BEGIN SELECT RAISE(ABORT, 'identity_gt: adjudication only in ADJUDICATION, by the session adjudicator, for one of its disagreements'); END;

CREATE TRIGGER IF NOT EXISTS g_session_transition BEFORE INSERT ON session_events
WHEN NEW.from_status IS NOT (SELECT to_status FROM session_events
                             WHERE session_id = NEW.session_id ORDER BY seq DESC LIMIT 1)
BEGIN SELECT RAISE(ABORT, 'identity_gt: session transition does not start from the current status'); END;

CREATE TRIGGER IF NOT EXISTS g_assignment_final BEFORE INSERT ON assignment_events
WHEN EXISTS (SELECT 1 FROM assignment_events WHERE assignment_id = NEW.assignment_id
             AND event IN ('LOCKED', 'REVOKED'))
BEGIN SELECT RAISE(ABORT, 'identity_gt: a locked or revoked assignment never changes again'); END;
"""


def _immutability_ddl() -> str:
    out = []
    for t in TABLES:
        out.append(f"CREATE TRIGGER IF NOT EXISTS ro_{t}_u BEFORE UPDATE ON {t} BEGIN "
                   f"SELECT RAISE(ABORT, 'identity_gt: append-only store; {t} rows are "
                   f"immutable'); END;")
        out.append(f"CREATE TRIGGER IF NOT EXISTS ro_{t}_d BEFORE DELETE ON {t} BEGIN "
                   f"SELECT RAISE(ABORT, 'identity_gt: append-only store; {t} rows are never "
                   f"deleted'); END;")
    return "\n".join(out)


# the fields a submission's sha256 covers (everything but the row counter and the hash itself)
SUBMISSION_HASH_FIELDS: Tuple[str, ...] = (
    "submission_id", "session_id", "assignment_id", "reviewer_id", "video_id", "item_id",
    "track_segment_id", "identity_segment_id", "revision", "segment_index", "segment_count",
    "frame_start", "frame_end", "semantic_identity", "uncertainty", "off_court",
    "transition_boundary", "note", "annotation_version", "submitted_at", "prev_sha256")
ADJUDICATION_HASH_FIELDS: Tuple[str, ...] = (
    "adjudication_id", "session_id", "disagreement_id", "adjudicator_id", "assignment_id",
    "final_identity", "final_uncertainty", "rationale", "created_at", "adjudication_version",
    "prev_sha256")


def genesis(scope: str) -> str:
    return S.sha256_text("GENESIS:" + scope)


def submission_digest(rec: Dict[str, Any]) -> str:
    d = {k: rec[k] for k in SUBMISSION_HASH_FIELDS}
    d["off_court"] = bool(d["off_court"])
    d["transition_boundary"] = bool(d["transition_boundary"])
    return S.sha256_obj(d)


def adjudication_digest(rec: Dict[str, Any]) -> str:
    return S.sha256_obj({k: rec[k] for k in ADJUDICATION_HASH_FIELDS})


class Store:
    def __init__(self, path: str):
        self.path = os.path.abspath(path)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        conn = self._raw()
        try:
            conn.executescript(_DDL + "\n" + _immutability_ddl())
            row = conn.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
            if row is None:
                conn.execute("INSERT INTO meta(key, value) VALUES ('schema', ?)",
                             (STORE_SCHEMA_VERSION,))
            elif row["value"] != STORE_SCHEMA_VERSION:
                raise S.IntegrityError(f"store schema {row['value']!r} is not "
                                       f"{STORE_SCHEMA_VERSION!r}")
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
        """One write transaction, taken with BEGIN IMMEDIATE so two writers serialise."""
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
            raise S.Conflict(str(exc)) from None
        except sqlite3.DatabaseError as exc:
            if "identity_gt:" in str(exc):
                raise S.Conflict(str(exc)) from None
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


# ------------------------------------------------------------------------------ row helpers
def rows(cur) -> List[Dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


def one(cur) -> Optional[Dict[str, Any]]:
    r = cur.fetchone()
    return dict(r) if r is not None else None


def session_status(conn, session_id: str) -> Optional[str]:
    r = conn.execute("SELECT to_status FROM session_events WHERE session_id=? "
                     "ORDER BY seq DESC LIMIT 1", (session_id,)).fetchone()
    return r["to_status"] if r else None


def session_events(conn, session_id: str) -> List[Dict[str, Any]]:
    return rows(conn.execute("SELECT * FROM session_events WHERE session_id=? ORDER BY seq",
                             (session_id,)))


def assignment_status(conn, assignment_id: str) -> Optional[str]:
    if one(conn.execute("SELECT 1 AS x FROM assignments WHERE assignment_id=?",
                        (assignment_id,))) is None:
        return None
    r = conn.execute("SELECT event FROM assignment_events WHERE assignment_id=? "
                     "ORDER BY seq DESC LIMIT 1", (assignment_id,)).fetchone()
    return r["event"] if r else S.A_ASSIGNED


def assignment_event_at(conn, assignment_id: str, event: str) -> Optional[Dict[str, Any]]:
    return one(conn.execute("SELECT * FROM assignment_events WHERE assignment_id=? AND event=? "
                            "ORDER BY seq LIMIT 1", (assignment_id, event)))


def active_assignments(conn, session_id: str) -> List[Dict[str, Any]]:
    out = []
    for a in rows(conn.execute("SELECT * FROM assignments WHERE session_id=? ORDER BY "
                               "assigned_at, assignment_id", (session_id,))):
        st = assignment_status(conn, a["assignment_id"])
        if st != S.A_REVOKED:
            out.append(dict(a, status=st))
    return out


def own_submissions(conn, assignment_id: str) -> List[Dict[str, Any]]:
    """Submissions of ONE assignment. The service passes the caller's own assignment id,
    taken from the authenticated principal - never from the request."""
    return rows(conn.execute("SELECT * FROM submissions WHERE assignment_id=? ORDER BY seq",
                             (assignment_id,)))


def locked_session_submissions(conn, session_id: str) -> List[Dict[str, Any]]:
    """Both primary reviewers' submissions - ONLY when both primary assignments are LOCKED.
    The lock condition is part of the query itself."""
    return rows(conn.execute(
        """
        SELECT s.* FROM submissions s
        JOIN assignments a ON a.assignment_id = s.assignment_id
        WHERE s.session_id = ? AND a.reviewer_role IN ('PRIMARY_A', 'PRIMARY_B')
          AND 2 = (SELECT COUNT(DISTINCT a2.reviewer_role) FROM assignments a2
                   JOIN assignment_events e ON e.assignment_id = a2.assignment_id
                   WHERE a2.session_id = s.session_id
                     AND a2.reviewer_role IN ('PRIMARY_A', 'PRIMARY_B')
                     AND e.event = 'LOCKED')
        ORDER BY s.seq
        """, (session_id,)))


def chain_head(conn, assignment_id: str) -> str:
    r = conn.execute("SELECT submission_sha256 FROM submissions WHERE assignment_id=? "
                     "ORDER BY seq DESC LIMIT 1", (assignment_id,)).fetchone()
    return r["submission_sha256"] if r else genesis(assignment_id)


def verify_chain(records: Sequence[Dict[str, Any]], assignment_id: str,
                 locked_head: Optional[str] = None) -> List[str]:
    """Every way one assignment's submission chain is broken. Empty means intact."""
    problems: List[str] = []
    prev = genesis(assignment_id)
    for r in records:
        if r["prev_sha256"] != prev:
            problems.append(f"{r['submission_id']}: prev_sha256 does not link to the previous "
                            f"submission")
        if submission_digest(r) != r["submission_sha256"]:
            problems.append(f"{r['submission_id']}: content does not match its sha256")
        prev = r["submission_sha256"]
    if locked_head is not None and prev != locked_head:
        problems.append("the chain head differs from the head recorded at LOCK")
    return problems


def latest_revisions(records: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """{item_id: identity segments of the latest revision}. Within ONE assignment only: the
    caller passes one reviewer's records, so A and B never compete for the same key."""
    best: Dict[str, int] = {}
    for r in records:
        if r["revision"] > best.get(r["item_id"], 0):
            best[r["item_id"]] = r["revision"]
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in records:
        if r["revision"] == best[r["item_id"]]:
            out.setdefault(r["item_id"], []).append(r)
    for k in out:
        out[k].sort(key=lambda x: x["segment_index"])
    return out


def latest_adjudications(records: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for r in records:
        cur = out.get(r["disagreement_id"])
        if cur is None or r["adjudication_version"] > cur["adjudication_version"]:
            out[r["disagreement_id"]] = r
    return out
