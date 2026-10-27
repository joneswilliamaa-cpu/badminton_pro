"""
The real-user trial of the hybrid identity questions - NON-PRODUCTION instances only.

    reports/HYBRID_IDENTITY_REAL_USER_TRIAL.md      the protocol, consent, metrics and status

A trial is a frozen item set (outputs/hybrid_identity_trial/trial_manifest.json, built by
scripts/hybrid_trial_build.py): CONTINUITY ("Is this the same player in all of these pictures?")
and CROSSING ("Did these two players swap places here?") questions, each with pre-rendered,
sha256-pinned pictures. Every participant sees the same items in their own random order.

What this module guarantees:
  * it runs only with `instance: trial` and `trial.enabled` (config.validate keeps a trial store
    apart from production), and refuses to start a session until the owner has confirmed the
    footage may be shown (`trial.footage_use_confirmed_by`) and the participant has consented to
    the recorded consent text (its sha256 is stored with the consent);
  * participants are pseudonymous (an opaque participant id and a sign-in code; no name, email or
    device data);
  * everything is APPEND-ONLY (database triggers refuse UPDATE / DELETE) and hash-chained per
    participant; a changed answer is a new CHANGE event, a withdrawal a new WITHDRAW record;
  * the server records when an item was FIRST shown in a session and when it was answered
    (response time is measured, not reported by the client; a re-render of the same page - a
    Streamlit rerun - is not a new showing);
  * a session with no activity for `trial.session_timeout_minutes` is closed: it refuses further
    answers and counts as abandoned unless it was finished;
  * a picture whose bytes no longer match its sha256 is never shown: the item is recorded as
    EVIDENCE_CHANGED and skipped;
  * nothing a participant sees names a model outcome, a category, a tracker id or a score.

Analysis (accuracy against INDEPENDENT ground truth, response times, "can't tell", corrections,
abandonment, agreement, coverage recovered by replaying answers through the resolver) is
scripts/hybrid_trial_analyze.py. Test principals (`is_test`) are excluded from every analysis.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import io
import json
import os
import random
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, Iterator, List, Optional

from src.identity.hybrid import config as HC
from src.identity.hybrid import questions as Q

TRIAL_VERSION = "hybrid_trial/1"
ROOT = HC.ROOT
LABELS = {Q.CONTINUITY: {Q.SAME_THROUGHOUT: "Same player", Q.NOT_THE_SAME: "Different players",
                         Q.NOT_SURE: "I can't tell"},
          Q.CROSSING: {Q.NO_SWAP: "No - the same players (no swap)",
                       Q.SWAPPED: "Yes - they swapped", Q.NOT_SURE: "I can't tell"}}
USER_FACING_ITEM_KEYS = ("item_id", "kind", "question", "choices", "images", "sequence")

_TABLES = """
CREATE TABLE IF NOT EXISTS participants (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  participant_id TEXT NOT NULL UNIQUE, user_id TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
  operator TEXT NOT NULL, is_test INTEGER NOT NULL, record_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS consents (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  participant_id TEXT NOT NULL, consent_version TEXT NOT NULL, consent_text_sha256 TEXT NOT NULL,
  agreed INTEGER NOT NULL, at TEXT NOT NULL, record_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL UNIQUE, participant_id TEXT NOT NULL, manifest_sha256 TEXT NOT NULL,
  order_json TEXT NOT NULL, seed INTEGER NOT NULL, started_at TEXT NOT NULL,
  code_fingerprint TEXT NOT NULL, record_sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL UNIQUE, session_id TEXT NOT NULL, participant_id TEXT NOT NULL,
  item_id TEXT, kind TEXT NOT NULL, choice TEXT, confidence INTEGER, at_ms INTEGER NOT NULL,
  detail_json TEXT, prev_sha256 TEXT NOT NULL, record_sha256 TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS withdrawals (seq INTEGER PRIMARY KEY AUTOINCREMENT,
  participant_id TEXT NOT NULL, at TEXT NOT NULL, requested_by TEXT NOT NULL,
  reason TEXT NOT NULL, record_sha256 TEXT NOT NULL);
"""
_TABLE_NAMES = ("participants", "consents", "sessions", "events", "withdrawals")
EVENT_KINDS = ("SHOWN", "ANSWER", "CHANGE", "FINISH", "EVIDENCE_CHANGED")


class TrialError(Exception):
    pass


class TrialRefused(TrialError):
    pass


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _sha(obj: Any) -> str:
    return hashlib.sha256(_canon(obj).encode()).hexdigest()


def file_sha256(path: str) -> Optional[str]:
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _abs(p: str) -> str:
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


class TrialStore:
    """Append-only SQLite in the trial namespace (`<store_root>/trial/trial.sqlite3`)."""

    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(_TABLES)
            for t in _TABLE_NAMES:
                for op in ("UPDATE", "DELETE"):
                    c.execute(f"CREATE TRIGGER IF NOT EXISTS ro_{t}_{op.lower()} BEFORE {op} ON "
                              f"{t} BEGIN SELECT RAISE(ABORT, 'hybrid_trial: {t} is "
                              f"append-only'); END")

    @contextlib.contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    @contextlib.contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock, self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            c.execute("COMMIT")

    def rows(self, sql: str, args=()) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]


def load_manifest(path: str) -> Dict[str, Any]:
    with io.open(_abs(path), encoding="utf-8") as fh:
        return json.load(fh)


def user_facing_item(item: Dict[str, Any]) -> Dict[str, Any]:
    """What a participant may see: the question, the labelled choices and the pictures. Never
    the category, the selection reason, the clip, a frame range, a target or a model outcome."""
    out = {k: item[k] for k in USER_FACING_ITEM_KEYS if k in item}
    out["choices"] = [{"choice": c, "label": LABELS[item["kind"]][c]} for c in item["choices"]]
    out["images"] = [{"label": im["label"], "path": im["path"], "sha256": im["sha256"],
                      "time_s": im.get("time_s")} for im in item.get("images", [])]
    if item.get("sequence"):
        out["sequence"] = [{"path": im["path"], "sha256": im["sha256"],
                            "time_s": im.get("time_s")} for im in item["sequence"]]
    return out


class TrialService:
    """The trial session API (sign-in codes come from the trial instance's hybrid service)."""

    def __init__(self, cfg: Dict[str, Any], hybrid_service, root: Optional[str] = None,
                 manifest: Optional[Dict[str, Any]] = None):
        if cfg.get("instance") != "trial" or not cfg["trial"]["enabled"]:
            raise TrialRefused("the trial runs only on a trial instance with trial.enabled")
        self.cfg = cfg
        self.svc = hybrid_service
        self.root = os.path.abspath(root or HC.store_root(cfg))
        if os.path.normcase(self.root) == os.path.normcase(_abs(HC.PRODUCTION_STORE_DIR)):
            raise TrialRefused("the trial store must not be the production store")
        self.store = TrialStore(os.path.join(self.root, "trial", "trial.sqlite3"))
        tc = cfg["trial"]
        if manifest is None:
            if not tc["manifest"] or not os.path.exists(_abs(tc["manifest"])):
                raise TrialRefused("no trial manifest (scripts/hybrid_trial_build.py)")
            manifest = load_manifest(tc["manifest"])
            self.manifest_sha256 = file_sha256(_abs(tc["manifest"]))
        else:
            self.manifest_sha256 = _sha(manifest)
        self.manifest = manifest
        self.items = {it["item_id"]: it for it in manifest["items"]}
        txt = tc.get("consent_text")
        self.consent_text_sha256 = file_sha256(_abs(txt)) if txt else None

    # ------------------------------------------------------------------ participants
    def register_participant(self, operator: str, is_test: bool = False) -> Dict[str, str]:
        """A pseudonymous participant and their sign-in code (shown once)."""
        if not operator or not str(operator).strip():
            raise TrialError("an operator name is required")
        pid = "tp_" + secrets.token_hex(6)
        tok = self.svc.issue_user_token(pid, operator)
        rec = {"participant_id": pid, "user_id": pid, "created_at": _now(),
               "operator": str(operator).strip(), "is_test": int(bool(is_test))}
        rec["record_sha256"] = _sha(rec)
        with self.store.tx() as c:
            c.execute("INSERT INTO participants(participant_id, user_id, created_at, operator, "
                      "is_test, record_sha256) VALUES (?,?,?,?,?,?)",
                      tuple(rec[k] for k in ("participant_id", "user_id", "created_at",
                                             "operator", "is_test", "record_sha256")))
        return {"participant_id": pid, "token": tok["token"]}

    def _participant(self, token: str) -> Dict[str, Any]:
        u = self.svc.authenticate(token)
        rows = self.store.rows("SELECT * FROM participants WHERE user_id=?", (u.user_id,))
        if not rows:
            raise TrialRefused("this sign-in code is not a trial participant")
        p = rows[0]
        if self.store.rows("SELECT 1 FROM withdrawals WHERE participant_id=?",
                           (p["participant_id"],)):
            raise TrialRefused("this participant has withdrawn")
        return p

    def consent(self, token: str, agree: bool) -> Dict[str, Any]:
        p = self._participant(token)
        if not self.consent_text_sha256:
            raise TrialRefused("no consent text is configured (trial.consent_text)")
        rec = {"participant_id": p["participant_id"],
               "consent_version": self.cfg["trial"]["consent_version"] or "unversioned",
               "consent_text_sha256": self.consent_text_sha256, "agreed": int(bool(agree)),
               "at": _now()}
        rec["record_sha256"] = _sha(rec)
        with self.store.tx() as c:
            c.execute("INSERT INTO consents(participant_id, consent_version, consent_text_sha256,"
                      " agreed, at, record_sha256) VALUES (?,?,?,?,?,?)",
                      tuple(rec[k] for k in ("participant_id", "consent_version",
                                             "consent_text_sha256", "agreed", "at",
                                             "record_sha256")))
        return {"agreed": bool(agree)}

    def has_consented(self, participant_id: str) -> bool:
        rows = self.store.rows("SELECT agreed, consent_text_sha256 FROM consents WHERE "
                               "participant_id=? ORDER BY seq", (participant_id,))
        return bool(rows) and rows[-1]["agreed"] == 1 and \
            rows[-1]["consent_text_sha256"] == self.consent_text_sha256

    def withdraw(self, participant_id: str, requested_by: str, reason: str) -> None:
        rec = {"participant_id": participant_id, "at": _now(), "requested_by": requested_by,
               "reason": reason}
        rec["record_sha256"] = _sha(rec)
        with self.store.tx() as c:
            c.execute("INSERT INTO withdrawals(participant_id, at, requested_by, reason, "
                      "record_sha256) VALUES (?,?,?,?,?)",
                      tuple(rec[k] for k in ("participant_id", "at", "requested_by", "reason",
                                             "record_sha256")))

    # ------------------------------------------------------------------ sessions
    def start_session(self, token: str) -> str:
        p = self._participant(token)
        if not self.cfg["trial"].get("footage_use_confirmed_by") and not p["is_test"]:
            raise TrialRefused("the owner has not confirmed that the trial footage may be shown "
                               "(trial.footage_use_confirmed_by)")
        if not self.has_consented(p["participant_id"]):
            raise TrialRefused("consent is required before the first question")
        seed = secrets.randbits(31)
        order = sorted(self.items)
        random.Random(seed).shuffle(order)
        rec = {"session_id": "ts_" + secrets.token_hex(8), "participant_id": p["participant_id"],
               "manifest_sha256": self.manifest_sha256, "order_json": _canon(order),
               "seed": seed, "started_at": _now(), "code_fingerprint": HC.code_fingerprint()}
        rec["record_sha256"] = _sha(rec)
        with self.store.tx() as c:
            c.execute("INSERT INTO sessions(session_id, participant_id, manifest_sha256, "
                      "order_json, seed, started_at, code_fingerprint, record_sha256) VALUES "
                      "(?,?,?,?,?,?,?,?)",
                      tuple(rec[k] for k in ("session_id", "participant_id", "manifest_sha256",
                                             "order_json", "seed", "started_at",
                                             "code_fingerprint", "record_sha256")))
        return rec["session_id"]

    def _timeout_ms(self) -> int:
        return int(self.cfg["trial"].get("session_timeout_minutes") or 60) * 60_000

    def session_state(self, session_id: str, now_ms: Optional[int] = None) -> str:
        """FINISHED, OPEN, or TIMED_OUT (no activity for session_timeout_minutes)."""
        ev = self.store.rows("SELECT kind, at_ms FROM events WHERE session_id=? ORDER BY seq",
                             (session_id,))
        if any(e["kind"] == "FINISH" for e in ev):
            return "FINISHED"
        s = self.store.rows("SELECT started_at FROM sessions WHERE session_id=?", (session_id,))
        if not s:
            raise TrialRefused("no such session")
        last = ev[-1]["at_ms"] if ev else int(datetime.datetime.fromisoformat(
            s[0]["started_at"]).timestamp() * 1000)
        now_ms = int(time.time() * 1000) if now_ms is None else now_ms
        return "TIMED_OUT" if now_ms - last > self._timeout_ms() else "OPEN"

    def current_session(self, token: str) -> Optional[str]:
        """The participant's latest OPEN session (to resume after a page reload), or None."""
        p = self._participant(token)
        rows = self.store.rows("SELECT session_id FROM sessions WHERE participant_id=? ORDER BY "
                               "seq DESC LIMIT 1", (p["participant_id"],))
        if rows and self.session_state(rows[0]["session_id"]) == "OPEN":
            return rows[0]["session_id"]
        return None

    def _session(self, p, session_id, open_only: bool = True) -> Dict[str, Any]:
        rows = self.store.rows("SELECT * FROM sessions WHERE session_id=? AND participant_id=?",
                               (session_id, p["participant_id"]))
        if not rows:
            raise TrialRefused("no such session for this participant")
        if open_only:
            st = self.session_state(session_id)
            if st != "OPEN":
                raise TrialRefused(f"this session is {st.lower().replace('_', ' ')}")
        return rows[0]

    def _event(self, p, session_id, item_id, kind, choice=None, confidence=None, detail=None):
        assert kind in EVENT_KINDS
        with self.store.tx() as c:
            prev = c.execute("SELECT record_sha256 FROM events WHERE participant_id=? ORDER BY "
                             "seq DESC LIMIT 1", (p["participant_id"],)).fetchone()
            rec = {"event_id": "te_" + secrets.token_hex(8), "session_id": session_id,
                   "participant_id": p["participant_id"], "item_id": item_id, "kind": kind,
                   "choice": choice, "confidence": confidence,
                   "at_ms": int(time.time() * 1000),
                   "detail_json": _canon(detail) if detail is not None else None,
                   "prev_sha256": prev[0] if prev else _sha({"genesis": p["participant_id"]})}
            rec["record_sha256"] = _sha(rec)
            cols = list(rec)
            c.execute(f"INSERT INTO events({','.join(cols)}) VALUES "
                      f"({','.join('?' * len(cols))})", tuple(rec[k] for k in cols))
        return rec

    def _answered(self, session_id) -> Dict[str, str]:
        out = {}
        for e in self.store.rows("SELECT item_id, kind, choice FROM events WHERE session_id=? "
                                 "AND kind IN ('ANSWER','CHANGE','EVIDENCE_CHANGED') ORDER BY seq",
                                 (session_id,)):
            out[e["item_id"]] = e["choice"] or e["kind"]
        return out

    def _intact(self, item) -> bool:
        for im in list(item.get("images", [])) + list(item.get("sequence") or []):
            if file_sha256(_abs(im["path"])) != im["sha256"]:
                return False
        return True

    def next_item(self, token: str, session_id: str) -> Optional[Dict[str, Any]]:
        """The next unanswered item of this session's random order (records SHOWN), or None."""
        p = self._participant(token)
        s = self._session(p, session_id)
        done = self._answered(session_id)
        for iid in json.loads(s["order_json"]):
            if iid in done:
                continue
            item = self.items[iid]
            if not self._intact(item):
                self._event(p, session_id, iid, "EVIDENCE_CHANGED",
                            detail={"why": "a picture no longer matches its sha256"})
                continue
            if not self.store.rows("SELECT 1 FROM events WHERE session_id=? AND item_id=? AND "
                                   "kind='SHOWN'", (session_id, iid)):
                self._event(p, session_id, iid, "SHOWN")
            out = user_facing_item(item)
            out["position"] = len(done) + 1
            out["of"] = len(self.items)
            return out
        return None

    def answer(self, token: str, session_id: str, item_id: str, choice: str,
               confidence: Optional[int] = None) -> Dict[str, Any]:
        p = self._participant(token)
        self._session(p, session_id)
        item = self.items.get(item_id)
        if item is None:
            raise TrialError("no such item")
        if choice not in item["choices"]:
            raise TrialError(f"choice must be one of {item['choices']}")
        if confidence is not None and confidence not in (1, 2, 3):
            raise TrialError("confidence is 1 (not sure), 2 or 3 (very sure)")
        if item_id in self._answered(session_id):
            raise TrialError("already answered: use change_answer")
        shown = self.store.rows("SELECT at_ms FROM events WHERE session_id=? AND item_id=? AND "
                                "kind='SHOWN' ORDER BY seq LIMIT 1", (session_id, item_id))
        if not shown:
            raise TrialError("this item was not shown in this session")
        e = self._event(p, session_id, item_id, "ANSWER", choice, confidence)
        return {"recorded": e["event_id"], "response_ms": e["at_ms"] - shown[0]["at_ms"]}

    def change_answer(self, token: str, session_id: str, item_id: str, choice: str,
                      confidence: Optional[int] = None) -> Dict[str, Any]:
        """A NEW event: the earlier answer stays on record."""
        p = self._participant(token)
        self._session(p, session_id)
        item = self.items.get(item_id)
        if item is None or choice not in item["choices"]:
            raise TrialError("no such item or choice")
        prev = self._answered(session_id).get(item_id)
        if prev is None:
            raise TrialError("nothing to change: this item has no answer yet")
        if prev == choice:
            raise TrialError("that is already the answer on record")
        e = self._event(p, session_id, item_id, "CHANGE", choice, confidence,
                        detail={"previous": prev})
        return {"recorded": e["event_id"]}

    def answered_items(self, token: str, session_id: str) -> List[Dict[str, Any]]:
        """This participant's answers so far, to offer "change my answer"."""
        p = self._participant(token)
        self._session(p, session_id, open_only=False)
        return [{"item_id": k, "choice": v, "question": self.items[k]["question"],
                 "label": LABELS[self.items[k]["kind"]].get(v, v),
                 "item": user_facing_item(self.items[k])}
                for k, v in self._answered(session_id).items() if k in self.items]

    def finish(self, token: str, session_id: str, stopped_early: bool = False) -> None:
        """The participant ends the session (all items, or "stop here" at any time)."""
        p = self._participant(token)
        self._session(p, session_id)
        self._event(p, session_id, None, "FINISH",
                    detail={"stopped_early": bool(stopped_early),
                            "answered": len(self._answered(session_id))})

    # ------------------------------------------------------------------ audit
    def verify_chains(self) -> List[str]:
        problems = []
        for p in self.store.rows("SELECT participant_id FROM participants"):
            prev = _sha({"genesis": p["participant_id"]})
            for e in self.store.rows("SELECT * FROM events WHERE participant_id=? ORDER BY seq",
                                     (p["participant_id"],)):
                body = {k: e[k] for k in ("event_id", "session_id", "participant_id", "item_id",
                                          "kind", "choice", "confidence", "at_ms",
                                          "detail_json", "prev_sha256")}
                if e["prev_sha256"] != prev:
                    problems.append(f"{e['event_id']}: chain link broken")
                if _sha(body) != e["record_sha256"]:
                    problems.append(f"{e['event_id']}: content does not match its sha256")
                prev = e["record_sha256"]
        return problems

    def export(self) -> Dict[str, Any]:
        """Every raw record (for scripts/hybrid_trial_analyze.py)."""
        return {t: self.store.rows(f"SELECT * FROM {t} ORDER BY seq") for t in _TABLE_NAMES}
