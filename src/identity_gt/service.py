"""
The identity ground-truth service: the ONE place the rules are enforced.

Every public method takes the caller's raw access token first and re-authenticates it (auth.py);
the reviewer, role, session and assignment come from the token, never from the request. Request
values naming any of them are CLAIMS: compared with the principal, refused as FORGED_IDENTITY
when different, and audited. The Streamlit UI and the WSGI API are thin layers over this class;
neither decides anything.

Blindness, enforced here and below:
  * primary payloads are built from an ALLOWLIST of manifest fields plus the caller's own
    submissions; no session status, no other reviewer's anything, no model output (the manifest
    carries none: manifest.assert_blind);
  * the store's only multi-reviewer query requires both locks in its own WHERE clause;
  * adjudication is available only in ADJUDICATION, which requires both locks;
  * caches are keyed by the authenticated principal and consulted only after authorization;
  * reviewer exports are scoped to the caller; the final ground truth is exportable only by an
    ADMIN and only after FROZEN.
"""
from __future__ import annotations

import collections
import datetime
import io
import json
import os
import re
import secrets
import shutil
import threading
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from src.identity_gt import agreement as AG
from src.identity_gt import auth as A
from src.identity_gt import freeze as FZ
from src.identity_gt import manifest as MF
from src.identity_gt import reports as RP
from src.identity_gt import schema as S
from src.identity_gt import store as ST

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_ROOT = os.path.join(ROOT, "artifacts", "identity_ground_truth")
DEFAULT_REGISTRY = os.path.join(ROOT, "config", "reviewer_registry.json")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
MAX_RATIONALE_CHARS = 2000

INSTRUCTIONS = """\
You are creating human ground truth.

Identify the actual person shown in the highlighted box of this tracker segment.

- Do not judge whether the tracking system is correct, and do not try to fix it.
- If the tracker segment contains two different people, split it: place an identity
  boundary where the person changes. Use TRANSITION for frames where you cannot tell who it is
  because the change is happening (overlap, occlusion).
- If you cannot determine who it is reliably, choose UNKNOWN.
- If the person is not a participating player (umpire, line judge, coach, spectator, ball
  crew), choose OFF_COURT.
- Mark UNSURE when you chose a label but are not confident in it.
- Name players in order of first appearance in YOUR item list: the first player you identify is
  PLAYER_1, the next new player PLAYER_2, and so on. Keep each name for the same person in every
  item.
- Do not use model predictions, dashboards, overlays or any previous system label. This screen
  shows none.
- Your answers are independent and will be compared with another reviewer's. You cannot see
  theirs and they cannot see yours.
- LOCK REVIEW is final: after it, you cannot change any answer.
"""

ADJUDICATOR_INSTRUCTIONS = """\
You are settling the places where two independent reviewers disagreed.

- Each disagreement shows Reviewer A's label and Reviewer B's label for the same frames. The
  reviewers named players independently, so B's label is also shown in A's naming where the
  two clearly refer to the same person.
- Choose the final identity in Reviewer A's naming (PLAYER_n as A used it; an unused number for a
  person A never named), or UNKNOWN / OFF_COURT / TRANSITION.
- Give a rationale for every decision. The original answers are never changed: your decision is
  recorded alongside them.
"""


def _now(clock: Callable[[], datetime.datetime]) -> str:
    return A.iso(clock())


class ScopedCache:
    """LRU cache whose key ALWAYS starts with the authenticated principal's scope (token,
    reviewer, role, session, assignment). There is no API to store or read an entry without a
    Principal, and a Principal can only come from authenticate(); so an entry computed for
    reviewer A can never be served to reviewer B, whatever B sends."""

    def __init__(self, max_entries: int = 256):
        self.max_entries = max_entries
        self._d: "collections.OrderedDict[tuple, Any]" = collections.OrderedDict()
        self._lock = threading.Lock()

    def get_or_compute(self, principal: A.Principal, view: str, version: Any,
                       compute: Callable[[], Any]) -> Any:
        if not isinstance(principal, A.Principal):
            raise S.Forbidden("cache access requires an authenticated principal")
        key = (principal.scope_key(), view, version)
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                return self._d[key]
        value = compute()
        with self._lock:
            self._d[key] = value
            self._d.move_to_end(key)
            while len(self._d) > self.max_entries:
                self._d.popitem(last=False)
        return value

    def keys(self) -> List[tuple]:
        with self._lock:
            return list(self._d)


class IdentityGTService:
    def __init__(self, root: Optional[str] = None, registry_path: Optional[str] = None,
                 clock: Optional[Callable[[], datetime.datetime]] = None):
        self.root = os.path.abspath(root or os.environ.get("IDENTITY_GT_ROOT") or DEFAULT_ROOT)
        self.registry_path = os.path.abspath(registry_path
                                             or os.environ.get("IDENTITY_GT_REGISTRY")
                                             or DEFAULT_REGISTRY)
        self.store = ST.Store(os.path.join(self.root, "store", "identity_gt.sqlite3"))
        self.clock = clock or A.utcnow
        self.cache = ScopedCache(256)
        self.frame_cache = ScopedCache(512)
        self._manifests: Dict[str, tuple] = {}
        self._mlock = threading.Lock()

    # ------------------------------------------------------------------------ plumbing
    @property
    def is_real_store(self) -> bool:
        return (os.path.normcase(self.root) == os.path.normcase(os.path.abspath(DEFAULT_ROOT))
                and os.path.normcase(self.registry_path)
                == os.path.normcase(os.path.abspath(DEFAULT_REGISTRY)))

    def _audit(self, p: Optional[A.Principal], action: str, outcome: str, detail: str = "",
               session_id: Optional[str] = None, token: Any = None) -> None:
        token_id = p.token_id if p else None
        if token_id is None and isinstance(token, str) and token.startswith(A.TOKEN_PREFIX):
            token_id = token[len(A.TOKEN_PREFIX):len(A.TOKEN_PREFIX) + 16]
        try:
            with self.store.tx() as c:
                c.execute("INSERT INTO audit_log(at, token_id, reviewer_id, role, session_id, "
                          "assignment_id, action, outcome, detail) VALUES (?,?,?,?,?,?,?,?,?)",
                          (_now(self.clock), token_id, p.reviewer_id if p else None,
                           p.role if p else None, session_id or (p.session_id if p else None),
                           p.assignment_id if p else None, action, outcome, detail[:500]))
        except Exception:                                              # noqa: BLE001
            pass                    # an audit failure never turns a refusal into an acceptance

    def _principal(self, token: Any, roles: Sequence[str], action: str,
                   claims: Optional[Mapping[str, Any]] = None) -> A.Principal:
        try:
            with self.store.read() as c:
                p = A.authenticate(c, token, self.registry_path, self.clock())
        except S.IdentityGTError as exc:
            self._audit(None, action, "DENIED", str(exc), token=token)
            raise
        if p.role not in roles:
            self._audit(p, action, "DENIED", f"role {p.role} may not {action}")
            raise S.Forbidden(f"{action} is not available to {p.role}")
        try:
            A.check_claims(p, claims)
        except S.Forbidden as exc:
            self._audit(p, action, "DENIED", str(exc))
            raise
        if p.session_id is not None:
            with self.store.read() as c:
                if ST.session_status(c, p.session_id) == S.INVALIDATED:
                    self._audit(p, action, "DENIED", "session invalidated")
                    raise S.Forbidden("this annotation session was invalidated by an admin")
        return p

    def _session_row(self, conn, session_id: str) -> Dict[str, Any]:
        row = ST.one(conn.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)))
        if row is None:
            raise S.NotFound(f"no session {session_id!r}")
        return row

    def _manifest(self, path: str, sha: str) -> Dict[str, Any]:
        st = os.stat(path)
        key = (st.st_mtime_ns, st.st_size)
        with self._mlock:
            hit = self._manifests.get(path)
            if hit and hit[0] == key and hit[1] == sha:
                return hit[2]
        m = MF.load_manifest(path, expected_sha256=sha)
        with self._mlock:
            self._manifests[path] = (key, sha, m)
        return m

    def _video(self, conn, session: Dict[str, Any]) -> Dict[str, Any]:
        mrow = ST.one(conn.execute("SELECT * FROM manifests WHERE manifest_id=?",
                                   (session["manifest_id"],)))
        m = self._manifest(mrow["path"], session["manifest_sha256"])
        return MF.video_entry(m, session["video_id"])

    def _item(self, video: Dict[str, Any], item_id: Any) -> Dict[str, Any]:
        for it in video["items"]:
            if it["item_id"] == item_id:
                return it
        raise S.NotFound(f"no item {item_id!r} in this assignment")

    def _assignment(self, conn, assignment_id: str) -> Dict[str, Any]:
        a = ST.one(conn.execute("SELECT * FROM assignments WHERE assignment_id=?",
                                (assignment_id,)))
        if a is None:
            raise S.NotFound("no such assignment")
        return dict(a, status=ST.assignment_status(conn, assignment_id))

    def _transition(self, conn, session_id: str, target: str, by: str,
                    reason: Optional[str] = None) -> None:
        cur = ST.session_status(conn, session_id)
        S.check_session_transition(cur, target)
        conn.execute("INSERT INTO session_events(session_id, from_status, to_status, at, "
                     "by_reviewer, reason) VALUES (?,?,?,?,?,?)",
                     (session_id, cur, target, _now(self.clock), by, reason))

    def _assignment_event(self, conn, assignment_id: str, event: str, by: str,
                          head: Optional[str] = None, reason: Optional[str] = None) -> None:
        cur = ST.assignment_status(conn, assignment_id)
        S.check_assignment_transition(cur, event)
        conn.execute("INSERT INTO assignment_events(assignment_id, event, at, by_reviewer, "
                     "head_sha256, reason) VALUES (?,?,?,?,?,?)",
                     (assignment_id, event, _now(self.clock), by, head, reason))

    def _issue(self, conn, reviewer_id: str, role: str, session_id: Optional[str],
               assignment_id: Optional[str], issued_by: str, ttl_days: int) -> Dict[str, str]:
        tok = A.new_token()
        expires = A.iso(self.clock() + datetime.timedelta(days=int(ttl_days)))
        conn.execute("INSERT INTO tokens(token_id, token_sha256, role, reviewer_id, session_id, "
                     "assignment_id, issued_at, expires_at, issued_by) VALUES "
                     "(?,?,?,?,?,?,?,?,?)",
                     (tok["token_id"], tok["sha256"], role, reviewer_id, session_id,
                      assignment_id, _now(self.clock), expires, issued_by))
        return {"token": tok["raw"], "token_id": tok["token_id"], "expires_at": expires}

    def _session_dir(self, session_id: str) -> str:
        return os.path.join(self.root, "sessions", session_id)

    # ------------------------------------------------------------------- bootstrap (CLI)
    def issue_admin_token(self, reviewer_id: str, operator: str,
                          ttl_days: int = A.DEFAULT_TTL_DAYS) -> Dict[str, str]:
        """Host-operator bootstrap: the first ADMIN token. Requires the registry scope; the
        operator name is recorded. Never callable through the API."""
        A.check_reviewer(self.registry_path, reviewer_id, S.ADMIN)
        if not operator or not str(operator).strip():
            raise S.ValidationError("the operator issuing an admin token must be named")
        with self.store.tx() as c:
            # four different people (2026-10-09): someone reviewing an unfinished session
            # must not also administer the store, which shows every session's progress
            busy = [a["session_id"] for a in ST.rows(c.execute(
                "SELECT assignment_id, session_id FROM assignments WHERE reviewer_id=?",
                (reviewer_id,)))
                if ST.assignment_status(c, a["assignment_id"]) != S.A_REVOKED and
                ST.session_status(c, a["session_id"]) not in (S.FROZEN, S.INVALIDATED)]
            if busy:
                raise S.Conflict(f"{reviewer_id} holds a reviewer role in unfinished "
                                 f"session(s) {sorted(set(busy))}: the admin and the three "
                                 f"reviewers must be four different people")
            out = self._issue(c, reviewer_id, S.ADMIN, None, None, f"operator:{operator}",
                              ttl_days)
        self._audit(None, "issue_admin_token", "OK", f"{reviewer_id} by operator {operator}")
        return out

    # ---------------------------------------------------------------------------- admin
    def register_manifest(self, token: str, manifest_path: str) -> Dict[str, Any]:
        p = self._principal(token, (S.ADMIN,), "register_manifest")
        path = os.path.abspath(manifest_path)
        m = MF.load_manifest(path)
        MF.assert_blind(m)
        expected = os.path.join(MF.manifest_dir(self.root, m["benchmark_version"]),
                                "manifest.json")
        if not os.path.exists(expected) or os.path.normcase(os.path.abspath(expected)) != \
                os.path.normcase(path):
            raise S.ValidationError("register only a FROZEN manifest: "
                                    f"{os.path.relpath(expected, self.root)} under this store")
        sha = MF.manifest_sha256(m)
        manifest_id = f"{m['benchmark_version']}@{sha[:12]}"
        with self.store.tx() as c:
            old = ST.one(c.execute("SELECT * FROM manifests WHERE manifest_id=?",
                                   (manifest_id,)))
            if old is None:
                c.execute("INSERT INTO manifests(manifest_id, benchmark_version, "
                          "dataset_version, manifest_sha256, path, registered_at, "
                          "registered_by) VALUES (?,?,?,?,?,?,?)",
                          (manifest_id, m["benchmark_version"], m["dataset_version"], sha,
                           path, _now(self.clock), p.reviewer_id))
        self._audit(p, "register_manifest", "OK", manifest_id)
        return {"manifest_id": manifest_id, "manifest_sha256": sha,
                "videos": [v["video_id"] for v in m["videos"]],
                "status": "ALREADY_REGISTERED" if old else "REGISTERED"}

    def create_session(self, token: str, manifest_id: str, video_id: str,
                       metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        p = self._principal(token, (S.ADMIN,), "create_session")
        with self.store.read() as c:
            mrow = ST.one(c.execute("SELECT * FROM manifests WHERE manifest_id=?",
                                    (manifest_id,)))
        if mrow is None:
            raise S.NotFound(f"manifest {manifest_id!r} is not registered")
        m = self._manifest(mrow["path"], mrow["manifest_sha256"])
        v = MF.video_entry(m, video_id)
        vpath = v.get("video_path")
        if not vpath or not os.path.exists(vpath):
            raise S.Conflict(f"the video file for {video_id} is not available at {vpath}")
        actual = S.sha256_file(vpath)
        if v.get("video_sha256") and actual != v["video_sha256"]:
            raise S.IntegrityError(f"{vpath} does not match the manifest's video_sha256")
        st = os.stat(vpath)
        meta = dict(metadata or {}, video_size=st.st_size, video_mtime_ns=st.st_mtime_ns,
                    item_count=len(v["items"]), player_label_count=v["player_label_count"])
        sid = "igs_" + secrets.token_hex(6)
        with self.store.tx() as c:
            c.execute("INSERT INTO sessions(session_id, manifest_id, manifest_sha256, "
                      "dataset_version, benchmark_version, video_id, video_sha256, created_at, "
                      "created_by, metadata_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (sid, manifest_id, mrow["manifest_sha256"], m["dataset_version"],
                       m["benchmark_version"], video_id, actual, _now(self.clock),
                       p.reviewer_id, S.canonical_json(meta)))
            self._transition(c, sid, S.CREATED, p.reviewer_id, "session created")
        self._audit(p, "create_session", "OK", f"{sid} {manifest_id} {video_id}", sid)
        return {"session_id": sid, "status": S.CREATED, "video_id": video_id,
                "items": len(v["items"])}

    def assign(self, token: str, session_id: str, reviewer_id: str, role: str,
               ttl_days: int = A.DEFAULT_TTL_DAYS) -> Dict[str, Any]:
        """Assign one reviewer to one role and issue their token (shown once)."""
        p = self._principal(token, (S.ADMIN,), "assign")
        if role not in S.ASSIGNABLE_ROLES:
            raise S.ValidationError(f"role must be one of {list(S.ASSIGNABLE_ROLES)}")
        entry = A.check_reviewer(self.registry_path, reviewer_id, role)
        # four different people (2026-10-09): an admin sees every session's progress and can
        # read the store, so nobody holding the admin scope may annotate or adjudicate
        if S.ROLE_SCOPE[S.ADMIN] in (entry.get("scope") or []) or \
                reviewer_id == p.reviewer_id:
            raise S.Conflict(f"{reviewer_id} holds the admin scope "
                             f"{S.ROLE_SCOPE[S.ADMIN]!r}: the admin and the three reviewers "
                             f"must be four different people")
        with self.store.tx() as c:
            self._session_row(c, session_id)
            status = ST.session_status(c, session_id)
            open_for = ((S.CREATED, S.ASSIGNED, S.REVIEWING) if role in S.PRIMARY_ROLES
                        else (S.CREATED, S.ASSIGNED, S.REVIEWING, S.REVIEW_LOCKED,
                              S.ADJUDICATION))
            if status not in open_for:
                raise S.Conflict(f"{role} cannot be assigned while the session is {status}")
            every = ST.rows(c.execute("SELECT * FROM assignments WHERE session_id=?",
                                      (session_id,)))
            for a in every:
                if a["reviewer_id"] == reviewer_id and a["reviewer_role"] != role:
                    raise S.Conflict(f"{reviewer_id} already holds {a['reviewer_role']} in "
                                     f"this session: A, B and the adjudicator must be three "
                                     f"different people")
            if any(a["reviewer_role"] == role and ST.assignment_status(
                    c, a["assignment_id"]) != S.A_REVOKED for a in every):
                raise S.Conflict(f"{role} is already assigned in this session (revoke it "
                                 f"first)")
            aid = "iga_" + secrets.token_hex(6)
            c.execute("INSERT INTO assignments(assignment_id, session_id, reviewer_id, "
                      "reviewer_role, assigned_at, assigned_by) VALUES (?,?,?,?,?,?)",
                      (aid, session_id, reviewer_id, role, _now(self.clock), p.reviewer_id))
            tok = self._issue(c, reviewer_id, role, session_id, aid, p.reviewer_id, ttl_days)
            active = {a["reviewer_role"] for a in ST.active_assignments(c, session_id)}
            if status == S.CREATED and set(S.PRIMARY_ROLES) <= active:
                self._transition(c, session_id, S.ASSIGNED, p.reviewer_id,
                                 "both primary reviewers assigned")
        self._audit(p, "assign", "OK", f"{aid} {role} {reviewer_id}", session_id)
        return {"assignment_id": aid, "session_id": session_id, "reviewer_id": reviewer_id,
                "role": role, **tok}

    def reissue_token(self, token: str, assignment_id: str,
                      ttl_days: int = A.DEFAULT_TTL_DAYS) -> Dict[str, Any]:
        p = self._principal(token, (S.ADMIN,), "reissue_token")
        with self.store.tx() as c:
            a = self._assignment(c, assignment_id)
            if a["status"] == S.A_REVOKED:
                raise S.Conflict("the assignment is revoked")
            A.check_reviewer(self.registry_path, a["reviewer_id"], a["reviewer_role"])
            for t in ST.rows(c.execute("SELECT token_id FROM tokens WHERE assignment_id=?",
                                       (assignment_id,))):
                if not ST.one(c.execute("SELECT 1 AS x FROM token_events WHERE token_id=? "
                                        "AND event='REVOKED'", (t["token_id"],))):
                    c.execute("INSERT INTO token_events(token_id, event, at, by_reviewer, "
                              "reason) VALUES (?,?,?,?,?)",
                              (t["token_id"], "REVOKED", _now(self.clock), p.reviewer_id,
                               "reissued"))
            tok = self._issue(c, a["reviewer_id"], a["reviewer_role"], a["session_id"],
                              assignment_id, p.reviewer_id, ttl_days)
        self._audit(p, "reissue_token", "OK", assignment_id, a["session_id"])
        return dict(tok, assignment_id=assignment_id)

    def revoke_token(self, token: str, token_id: str, reason: str) -> Dict[str, Any]:
        p = self._principal(token, (S.ADMIN,), "revoke_token")
        if not reason or not reason.strip():
            raise S.ValidationError("a revocation needs a reason")
        with self.store.tx() as c:
            if ST.one(c.execute("SELECT 1 AS x FROM tokens WHERE token_id=?",
                                (token_id,))) is None:
                raise S.NotFound("no such token")
            if not ST.one(c.execute("SELECT 1 AS x FROM token_events WHERE token_id=? AND "
                                    "event='REVOKED'", (token_id,))):
                c.execute("INSERT INTO token_events(token_id, event, at, by_reviewer, reason) "
                          "VALUES (?,?,?,?,?)",
                          (token_id, "REVOKED", _now(self.clock), p.reviewer_id, reason))
        self._audit(p, "revoke_token", "OK", token_id)
        return {"token_id": token_id, "revoked": True}

    def revoke_assignment(self, token: str, assignment_id: str, reason: str) -> Dict[str, Any]:
        p = self._principal(token, (S.ADMIN,), "revoke_assignment")
        if not reason or not reason.strip():
            raise S.ValidationError("a revocation needs a reason")
        with self.store.tx() as c:
            a = self._assignment(c, assignment_id)
            if ST.session_status(c, a["session_id"]) == S.FROZEN:
                raise S.Conflict("the session is frozen")
            self._assignment_event(c, assignment_id, S.A_REVOKED, p.reviewer_id,
                                   reason=reason)
        self._audit(p, "revoke_assignment", "OK", assignment_id, a["session_id"])
        return {"assignment_id": assignment_id, "status": S.A_REVOKED}

    def invalidate(self, token: str, session_id: str, reason: str) -> Dict[str, Any]:
        p = self._principal(token, (S.ADMIN,), "invalidate")
        if not reason or not reason.strip():
            raise S.ValidationError("an invalidation needs a reason")
        with self.store.tx() as c:
            self._session_row(c, session_id)
            self._transition(c, session_id, S.INVALIDATED, p.reviewer_id, reason)
        self._audit(p, "invalidate", "OK", reason, session_id)
        return {"session_id": session_id, "status": S.INVALIDATED, "reason": reason}

    def session(self, token: str, session_id: str) -> Dict[str, Any]:
        """Admin view of one session, as the brief's IdentityAnnotationSession plus progress."""
        p = self._principal(token, (S.ADMIN,), "session_status")
        with self.store.read() as c:
            return self._session_view(c, session_id)

    def sessions(self, token: str) -> List[Dict[str, Any]]:
        self._principal(token, (S.ADMIN,), "list_sessions")
        with self.store.read() as c:
            return [self._session_view(c, r["session_id"]) for r in ST.rows(c.execute(
                "SELECT session_id FROM sessions ORDER BY created_at, session_id"))]

    def _session_view(self, c, session_id: str) -> Dict[str, Any]:
        s = self._session_row(c, session_id)
        events = ST.session_events(c, session_id)
        status = events[-1]["to_status"]
        frozen = next((e for e in events if e["to_status"] == S.FROZEN), None)
        inval = next((e for e in events if e["to_status"] == S.INVALIDATED), None)
        asg = []
        for a in ST.rows(c.execute("SELECT * FROM assignments WHERE session_id=? ORDER BY "
                                   "assigned_at, assignment_id", (session_id,))):
            st = ST.assignment_status(c, a["assignment_id"])
            started = ST.assignment_event_at(c, a["assignment_id"], S.A_STARTED)
            locked = ST.assignment_event_at(c, a["assignment_id"], S.A_LOCKED)
            subs = ST.own_submissions(c, a["assignment_id"])
            asg.append(dict(S.IdentityAnnotationAssignment(
                assignment_id=a["assignment_id"], session_id=session_id,
                reviewer_id=a["reviewer_id"], reviewer_role=a["reviewer_role"],
                assigned_at=a["assigned_at"], started_at=started and started["at"],
                locked_at=locked and locked["at"], status=st).to_dict(),
                items_answered=len(ST.latest_revisions(subs)), submissions=len(subs)))
        gt = ST.one(c.execute("SELECT * FROM ground_truth_versions WHERE session_id=?",
                              (session_id,)))
        sess = S.IdentityAnnotationSession(
            session_id=session_id, dataset_version=s["dataset_version"],
            benchmark_version=s["benchmark_version"], status=status, video_id=s["video_id"],
            video_sha256=s["video_sha256"], created_at=s["created_at"],
            created_by=s["created_by"],
            reviewer_assignments=tuple(a["assignment_id"] for a in asg),
            frozen_at=frozen and frozen["at"], frozen_by=frozen and frozen["by_reviewer"],
            invalidation_reason=inval and inval["reason"],
            metadata=json.loads(s["metadata_json"]))
        return dict(sess.to_dict(), assignments=asg, manifest_id=s["manifest_id"],
                    manifest_sha256=s["manifest_sha256"], events=events,
                    ground_truth=gt)

    # ------------------------------------------------------------------------- primaries
    def whoami(self, token: str, claims: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        p = self._principal(token, S.ROLES, "whoami", claims)
        out = {"reviewer_id": p.reviewer_id, "display_name": p.display_name, "role": p.role}
        if p.assignment_id:
            with self.store.read() as c:
                a = self._assignment(c, p.assignment_id)
                out["assignment"] = {"assignment_id": a["assignment_id"],
                                     "status": a["status"]}
                if p.role == S.ADJUDICATOR:
                    st = ST.session_status(c, p.session_id)
                    out["adjudication_available"] = st in (S.ADJUDICATION, S.FROZEN)
        return out

    def _own(self, c, p: A.Principal) -> List[Dict[str, Any]]:
        return ST.own_submissions(c, p.assignment_id)

    def _own_version(self, c, p: A.Principal) -> tuple:
        r = c.execute("SELECT COUNT(*) AS n, MAX(seq) AS m FROM submissions WHERE "
                      "assignment_id=?", (p.assignment_id,)).fetchone()
        return (r["n"], r["m"], ST.assignment_status(c, p.assignment_id))

    @staticmethod
    def _item_summary(it: Dict[str, Any], latest: Dict[str, List[Dict[str, Any]]]
                      ) -> Dict[str, Any]:
        mine = latest.get(it["item_id"])
        return {"item_id": it["item_id"], "track_segment_id": it["track_segment_id"],
                "track_id": it["track_id"], "frame_start": it["frame_start"],
                "frame_end": it["frame_end"], "time_start_s": it["time_start_s"],
                "time_end_s": it["time_end_s"], "observation_count": it["observation_count"],
                "starts_after_cut": bool(it.get("starts_after_cut")),
                "answered": mine is not None,
                "revision": mine[0]["revision"] if mine else None}

    @staticmethod
    def _item_public(it: Dict[str, Any], video: Dict[str, Any]) -> Dict[str, Any]:
        """ALLOWLIST: tracker context only. Nothing from any identity layer exists in a
        manifest, and nothing outside this list leaves the service in a primary payload."""
        ctx = int(round(2.0 * float(video["fps"])))
        return {"item_id": it["item_id"], "track_segment_id": it["track_segment_id"],
                "track_id": it["track_id"], "shot_id": it["shot_id"],
                "frame_start": it["frame_start"], "frame_end": it["frame_end"],
                "time_start_s": it["time_start_s"], "time_end_s": it["time_end_s"],
                "observation_count": it["observation_count"],
                "observations": [list(o) for o in it["observations"]],
                "starts_after_cut": bool(it.get("starts_after_cut")),
                "cut_frame": it.get("cut_frame"),
                "context_frames": [max(video["span"]["first_frame"], it["frame_start"] - ctx),
                                   min(video["span"]["last_frame"], it["frame_end"] + ctx)],
                "representative_frames": [
                    {"frame": r["frame"], "timestamp_s": r["timestamp_s"],
                     "bbox": list(r["bbox"]), "reasons": list(r["reasons"]),
                     "image_sha256": r.get("image_sha256")}
                    for r in it["representative_frames"]]}

    @staticmethod
    def _sub_public(r: Dict[str, Any]) -> Dict[str, Any]:
        return {"submission_id": r["submission_id"], "item_id": r["item_id"],
                "track_segment_id": r["track_segment_id"],
                "identity_segment_id": r["identity_segment_id"], "revision": r["revision"],
                "segment_index": r["segment_index"], "frame_start": r["frame_start"],
                "frame_end": r["frame_end"], "semantic_identity": r["semantic_identity"],
                "uncertainty": r["uncertainty"], "off_court": bool(r["off_court"]),
                "transition_boundary": bool(r["transition_boundary"]), "note": r["note"],
                "annotation_version": r["annotation_version"],
                "submitted_at": r["submitted_at"], "submission_sha256": r["submission_sha256"]}

    def work_items(self, token: str, claims: Optional[Mapping[str, Any]] = None
                   ) -> Dict[str, Any]:
        p = self._principal(token, S.PRIMARY_ROLES, "work_items", claims)
        with self.store.read() as c:
            session = self._session_row(c, p.session_id)
            video = self._video(c, session)
            version = self._own_version(c, p)

            def compute():
                latest = ST.latest_revisions(self._own(c, p))
                items = [self._item_summary(it, latest) for it in video["items"]]
                return {"video_id": video["video_id"], "fps": video["fps"],
                        "frame_size": video["frame_size"],
                        "player_label_count": video["player_label_count"],
                        "vocabulary": S.vocabulary(video["player_label_count"]),
                        "uncertainty_values": list(S.UNCERTAINTY),
                        "assignment_status": version[2],
                        "items": items, "answered": sum(1 for i in items if i["answered"]),
                        "total": len(items)}

            return self.cache.get_or_compute(p, "work_items", version, compute)

    def work_item(self, token: str, item_id: str, claims: Optional[Mapping[str, Any]] = None
                  ) -> Dict[str, Any]:
        p = self._principal(token, S.PRIMARY_ROLES, "work_item", claims)
        with self.store.read() as c:
            session = self._session_row(c, p.session_id)
            video = self._video(c, session)
            it = self._item(video, item_id)
            own = [r for r in self._own(c, p) if r["item_id"] == item_id]
            latest = ST.latest_revisions(own).get(item_id) or []
            return {"item": self._item_public(it, video),
                    "player_label_count": video["player_label_count"],
                    "vocabulary": S.vocabulary(video["player_label_count"]),
                    "fps": video["fps"], "frame_size": video["frame_size"],
                    "my_answer": [self._sub_public(r) for r in latest],
                    "my_history": [self._sub_public(r) for r in own]}

    def my_submissions(self, token: str, claims: Optional[Mapping[str, Any]] = None
                       ) -> List[Dict[str, Any]]:
        p = self._principal(token, S.PRIMARY_ROLES, "my_submissions", claims)
        with self.store.read() as c:
            version = self._own_version(c, p)
            return self.cache.get_or_compute(
                p, "my_submissions", version,
                lambda: [self._sub_public(r) for r in self._own(c, p)])

    def player_reminders(self, token: str) -> Dict[str, Dict[str, Any]]:
        """For each PLAYER label the caller has used: where THEY first used it. Built from the
        caller's own answers only - a memory aid, never another reviewer's naming."""
        p = self._principal(token, S.PRIMARY_ROLES, "player_reminders")
        with self.store.read() as c:
            video = self._video(c, self._session_row(c, p.session_id))
            latest = ST.latest_revisions(self._own(c, p))
        by_item = {it["item_id"]: it for it in video["items"]}
        out: Dict[str, Dict[str, Any]] = {}
        for segs in sorted(latest.values(), key=lambda s: (s[0]["frame_start"],
                                                           s[0]["item_id"])):
            for s in segs:
                lab = s["semantic_identity"]
                if not S.is_player(lab) or lab in out:
                    continue
                it = by_item.get(s["item_id"])
                frames = [o for o in (it or {}).get("observations", [])
                          if s["frame_start"] <= o[0] <= s["frame_end"]]
                if frames:
                    o = frames[len(frames) // 2]
                    out[lab] = {"item_id": s["item_id"], "frame": int(o[0]),
                                "bbox": [int(v) for v in o[1:5]]}
        return dict(sorted(out.items(), key=lambda kv: S.player_number(kv[0])))

    def start(self, token: str, claims: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """Open the caller's own assignment for review (idempotent)."""
        p = self._principal(token, S.PRIMARY_ROLES, "start", claims)
        with self.store.tx() as c:
            self._open_review(c, p)
            st = ST.assignment_status(c, p.assignment_id)
        self._audit(p, "start", "OK")
        return {"assignment_id": p.assignment_id, "status": st}

    def _open_review(self, c, p: A.Principal) -> None:
        status = ST.session_status(c, p.session_id)
        if status == S.ASSIGNED:
            self._transition(c, p.session_id, S.REVIEWING, p.reviewer_id,
                             "first primary reviewer started")
        elif status != S.REVIEWING:
            raise S.Conflict("this assignment is not open for review")
        st = ST.assignment_status(c, p.assignment_id)
        if st == S.A_ASSIGNED:
            self._assignment_event(c, p.assignment_id, S.A_STARTED, p.reviewer_id)
        elif st != S.A_STARTED:
            raise S.Conflict(f"your review is {st}; answers can no longer change")

    def submit(self, token: str, item_id: str, identity_segments: Any,
               claims: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """Append one immutable revision of the caller's answer for one tracker segment."""
        p = self._principal(token, S.PRIMARY_ROLES, "submit", claims)
        try:
            with self.store.tx() as c:
                session = self._session_row(c, p.session_id)
                video = self._video(c, session)
                it = self._item(video, item_id)
                segs = S.validate_identity_segments(identity_segments, it["frame_start"],
                                                    it["frame_end"],
                                                    video["player_label_count"])
                self._open_review(c, p)
                r = c.execute("SELECT MAX(revision) AS m FROM submissions WHERE "
                              "assignment_id=? AND item_id=?",
                              (p.assignment_id, item_id)).fetchone()
                revision = int(r["m"] or 0) + 1
                prev = ST.chain_head(c, p.assignment_id)
                now = _now(self.clock)
                ids = []
                for k, s in enumerate(segs):
                    rec = {"submission_id": "igsub_" + secrets.token_hex(8),
                           "session_id": p.session_id, "assignment_id": p.assignment_id,
                           "reviewer_id": p.reviewer_id, "video_id": video["video_id"],
                           "item_id": item_id, "track_segment_id": it["track_segment_id"],
                           "identity_segment_id": f"{it['track_segment_id']}#R{revision:03d}"
                                                  f".I{k:02d}",
                           "revision": revision, "segment_index": k,
                           "segment_count": len(segs), "frame_start": s["frame_start"],
                           "frame_end": s["frame_end"],
                           "semantic_identity": s["semantic_identity"],
                           "uncertainty": s["uncertainty"], "off_court": s["off_court"],
                           "transition_boundary": s["transition_boundary"], "note": s["note"],
                           "annotation_version": S.ANNOTATION_VERSION, "submitted_at": now,
                           "prev_sha256": prev}
                    rec["submission_sha256"] = ST.submission_digest(rec)
                    prev = rec["submission_sha256"]
                    c.execute("INSERT INTO submissions(submission_id, session_id, "
                              "assignment_id, reviewer_id, video_id, item_id, "
                              "track_segment_id, identity_segment_id, revision, segment_index, "
                              "segment_count, frame_start, frame_end, semantic_identity, "
                              "uncertainty, off_court, transition_boundary, note, "
                              "annotation_version, submitted_at, prev_sha256, "
                              "submission_sha256) VALUES "
                              "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                              tuple(rec[k] for k in (
                                  "submission_id", "session_id", "assignment_id",
                                  "reviewer_id", "video_id", "item_id", "track_segment_id",
                                  "identity_segment_id", "revision", "segment_index",
                                  "segment_count", "frame_start", "frame_end",
                                  "semantic_identity", "uncertainty", "off_court",
                                  "transition_boundary", "note", "annotation_version",
                                  "submitted_at", "prev_sha256", "submission_sha256")))
                    ids.append(rec["submission_id"])
        except S.IdentityGTError as exc:
            self._audit(p, "submit", "REFUSED", f"{item_id}: {exc}")
            raise
        self._audit(p, "submit", "OK", f"{item_id} r{revision} x{len(ids)}")
        return {"item_id": item_id, "revision": revision, "submission_ids": ids}

    def lock(self, token: str, confirm: bool = False,
             claims: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """LOCK REVIEW: final for the caller. Says nothing about the other reviewer."""
        p = self._principal(token, S.PRIMARY_ROLES, "lock", claims)
        if confirm is not True:
            raise S.ValidationError("locking is final: confirm=True is required")
        with self.store.tx() as c:
            if ST.session_status(c, p.session_id) != S.REVIEWING:
                raise S.Conflict("this assignment is not open for review")
            st = ST.assignment_status(c, p.assignment_id)
            if st != S.A_STARTED:
                raise S.Conflict(f"your review is {st}")
            video = self._video(c, self._session_row(c, p.session_id))
            own = self._own(c, p)
            latest = ST.latest_revisions(own)
            missing = [it["item_id"] for it in video["items"] if it["item_id"] not in latest]
            if missing:
                raise S.Conflict(f"{len(missing)} item(s) have no answer yet; answer every "
                                 f"item (UNKNOWN is an answer) before locking")
            problems = ST.verify_chain(own, p.assignment_id)
            if problems:
                raise S.IntegrityError("; ".join(problems[:3]))
            head = ST.chain_head(c, p.assignment_id)
            self._assignment_event(c, p.assignment_id, S.A_LOCKED, p.reviewer_id, head=head)
            locked_roles = {a["reviewer_role"] for a in ST.active_assignments(c, p.session_id)
                            if a["status"] == S.A_LOCKED}
            if set(S.PRIMARY_ROLES) <= locked_roles:
                self._transition(c, p.session_id, S.REVIEW_LOCKED, p.reviewer_id,
                                 "both primary reviews locked")
        self._audit(p, "lock", "OK", f"head {head[:16]}")
        return {"assignment_id": p.assignment_id, "status": S.A_LOCKED,
                "items": len(latest), "chain_head": head}

    def export_mine(self, token: str, claims: Optional[Mapping[str, Any]] = None
                    ) -> Dict[str, Any]:
        """A primary reviewer's export: their own submissions, nothing else, ever."""
        p = self._principal(token, S.PRIMARY_ROLES, "export_mine", claims)
        with self.store.read() as c:
            rows = [self._sub_public(r) for r in self._own(c, p)]
        self._audit(p, "export_mine", "OK", f"{len(rows)} rows")
        return {"scope": "OWN_SUBMISSIONS_ONLY", "assignment_id": p.assignment_id,
                "rows": rows}

    # ---------------------------------------------------------------------- frames
    def frame_image(self, token: str, item_id: str, frame: int, kind: str = "full",
                    claims: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        p = self._principal(token, S.PRIMARY_ROLES + (S.ADJUDICATOR,), "frame_image", claims)
        if kind not in ("full", "crop"):
            raise S.ValidationError("kind must be full or crop")
        frame = int(frame)
        with self.store.read() as c:
            session = self._session_row(c, p.session_id)
            if p.role == S.ADJUDICATOR and ST.session_status(c, p.session_id) not in (
                    S.ADJUDICATION, S.FROZEN):
                raise S.Forbidden("frames are available to the adjudicator only during "
                                  "adjudication")
            video = self._video(c, session)
        it = self._item(video, item_id)
        pub = self._item_public(it, video)
        lo, hi = pub["context_frames"]
        if not lo <= frame <= hi:
            raise S.ValidationError(f"frame {frame} is outside this item's viewing range "
                                    f"{lo}-{hi}")
        bbox = AG.bbox_at(it, frame)
        expected = next((r.get("image_sha256") for r in it["representative_frames"]
                         if r["frame"] == frame), None)

        def compute():
            from src.identity_gt import frames as FR
            self._check_video(session, video)
            img = FR.source(video["video_path"]).read(frame)
            if img is None:
                raise S.Conflict(f"frame {frame} could not be decoded")
            got = FR.frame_sha256(img)
            png = (FR.render_crop(img, bbox) if kind == "crop" and bbox is not None
                   else FR.render_full(img, bbox))
            return {"png": png, "image_sha256": got}

        out = self.frame_cache.get_or_compute(p, "frame", (item_id, frame, kind), compute)
        return {"item_id": item_id, "frame": frame,
                "timestamp_s": round(frame / float(video["fps"]), 3), "bbox": bbox,
                "png": out["png"], "image_sha256": out["image_sha256"],
                "matches_manifest": (None if expected is None
                                     else out["image_sha256"] == expected)}

    def _check_video(self, session: Dict[str, Any], video: Dict[str, Any]) -> None:
        meta = json.loads(session["metadata_json"])
        path = video["video_path"]
        if not path or not os.path.exists(path):
            raise S.Conflict("the video file is not available")
        st = os.stat(path)
        if (st.st_size, st.st_mtime_ns) != (meta.get("video_size"), meta.get("video_mtime_ns")):
            if S.sha256_file(path) != session["video_sha256"]:
                raise S.IntegrityError("the video file changed since the session was created")

    # ------------------------------------------------------------------- adjudication
    def start_adjudication(self, token: str, session_id: str) -> Dict[str, Any]:
        p = self._principal(token, (S.ADMIN,), "start_adjudication")
        with self.store.tx() as c:
            session = self._session_row(c, session_id)
            if ST.session_status(c, session_id) != S.REVIEW_LOCKED:
                raise S.Conflict("adjudication starts only after BOTH primary reviews are "
                                 "locked (session REVIEW_LOCKED)")
            active = ST.active_assignments(c, session_id)
            by_role = {a["reviewer_role"]: a for a in active}
            if S.ADJUDICATOR not in by_role:
                raise S.Conflict("assign an ADJUDICATOR first")
            res, a_asg, b_asg, subs = self._locked_comparison(c, session, by_role)
            report = dict(res["report"], computed_at=_now(self.clock))
            c.execute("INSERT INTO agreement_snapshots(session_id, computed_at, report_json, "
                      "report_sha256) VALUES (?,?,?,?)",
                      (session_id, report["computed_at"], S.canonical_json(report),
                       S.sha256_obj(res["report"])))
            for d in res["disagreements"]:
                c.execute("INSERT INTO disagreements(disagreement_id, session_id, item_id, "
                          "ordinal, record_json) VALUES (?,?,?,?,?)",
                          (d["disagreement_id"], session_id, d["item_id"], d["ordinal"],
                           S.canonical_json(d)))
            self._transition(c, session_id, S.ADJUDICATION, p.reviewer_id,
                             f"{len(res['disagreements'])} disagreement(s)")
        self._write_review_exports(session_id, session, a_asg, b_asg, subs, report,
                                   res["disagreements"])
        self._audit(p, "start_adjudication", "OK", f"{len(res['disagreements'])}", session_id)
        return {"session_id": session_id, "status": S.ADJUDICATION,
                "disagreements": len(res["disagreements"]), "report": report}

    def _locked_comparison(self, c, session, by_role):
        a_asg, b_asg = by_role.get(S.PRIMARY_A), by_role.get(S.PRIMARY_B)
        if not a_asg or not b_asg or a_asg["status"] != S.A_LOCKED or \
                b_asg["status"] != S.A_LOCKED:
            raise S.Conflict("both primary reviews must be locked")
        subs = ST.locked_session_submissions(c, session["session_id"])
        sa = [r for r in subs if r["assignment_id"] == a_asg["assignment_id"]]
        sb = [r for r in subs if r["assignment_id"] == b_asg["assignment_id"]]
        for asg, rows_ in ((a_asg, sa), (b_asg, sb)):
            lock = ST.assignment_event_at(c, asg["assignment_id"], S.A_LOCKED)
            problems = ST.verify_chain(rows_, asg["assignment_id"], lock["head_sha256"])
            if problems:
                raise S.IntegrityError(f"{asg['reviewer_role']}: " + "; ".join(problems[:3]))
        video = self._video(c, session)
        res = AG.compute(session["session_id"], video, ST.latest_revisions(sa),
                         ST.latest_revisions(sb))
        return res, a_asg, b_asg, {"A": sa, "B": sb, "video": video}

    def agreement(self, token: str, session_id: str) -> Dict[str, Any]:
        """Agreement for a session whose primary reviews are both locked (admin)."""
        p = self._principal(token, (S.ADMIN,), "agreement")
        with self.store.read() as c:
            session = self._session_row(c, session_id)
            snap = ST.one(c.execute("SELECT * FROM agreement_snapshots WHERE session_id=?",
                                    (session_id,)))
            if snap:
                return json.loads(snap["report_json"])
            if ST.session_status(c, session_id) != S.REVIEW_LOCKED:
                raise S.Conflict("agreement is computed only once both reviews are locked")
            by_role = {a["reviewer_role"]: a for a in ST.active_assignments(c, session_id)}
            res, *_ = self._locked_comparison(c, session, by_role)
        self._audit(p, "agreement", "OK", "", session_id)
        return res["report"]

    def disagreements(self, token: str, claims: Optional[Mapping[str, Any]] = None
                      ) -> Dict[str, Any]:
        p = self._principal(token, (S.ADJUDICATOR,), "disagreements", claims)
        with self.store.read() as c:
            st = ST.session_status(c, p.session_id)
            if st not in (S.ADJUDICATION, S.FROZEN):
                raise S.Forbidden("disagreements are available only after both reviews are "
                                  "locked and adjudication has started")
            session = self._session_row(c, p.session_id)
            video = self._video(c, session)
            snap = ST.one(c.execute("SELECT * FROM agreement_snapshots WHERE session_id=?",
                                    (p.session_id,)))
            ds = [json.loads(r["record_json"]) for r in ST.rows(c.execute(
                "SELECT * FROM disagreements WHERE session_id=? ORDER BY ordinal",
                (p.session_id,)))]
            adj = ST.latest_adjudications(ST.rows(c.execute(
                "SELECT * FROM adjudications WHERE session_id=? ORDER BY seq",
                (p.session_id,))))
        report = json.loads(snap["report_json"]) if snap else {}
        for d in ds:
            a = adj.get(d["disagreement_id"])
            d["decision"] = None if a is None else {
                k: a[k] for k in ("adjudication_id", "final_identity", "final_uncertainty",
                                  "rationale", "created_at", "adjudication_version")}
            d["item"] = self._item_public(self._item(video, d["item_id"]), video)
        return {"session_status": st,
                "vocabulary": S.vocabulary(video["player_label_count"]),
                "uncertainty_values": list(S.UNCERTAINTY),
                "name_mapping": (report.get("name_mapping") or {}).get(
                    "reviewer_b_to_reviewer_a", {}),
                "fps": video["fps"], "disagreements": ds,
                "decided": sum(1 for d in ds if d["decision"]), "total": len(ds)}

    def adjudicate(self, token: str, disagreement_id: str, final_identity: str,
                   final_uncertainty: str, rationale: str,
                   claims: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        return self.adjudicate_many(token, [disagreement_id], final_identity,
                                    final_uncertainty, rationale, claims)[0]

    def adjudicate_many(self, token: str, disagreement_ids: Sequence[str], final_identity: str,
                        final_uncertainty: str, rationale: str,
                        claims: Optional[Mapping[str, Any]] = None) -> List[Dict[str, Any]]:
        """Record decisions as NEW rows. The two original reviews are never touched."""
        p = self._principal(token, (S.ADJUDICATOR,), "adjudicate", claims)
        if not rationale or not str(rationale).strip():
            raise S.ValidationError("every adjudication needs a rationale")
        if len(rationale) > MAX_RATIONALE_CHARS:
            raise S.ValidationError(f"rationale is limited to {MAX_RATIONALE_CHARS} characters")
        if final_uncertainty not in S.UNCERTAINTY:
            raise S.ValidationError(f"final_uncertainty must be one of {list(S.UNCERTAINTY)}")
        out = []
        with self.store.tx() as c:
            if ST.session_status(c, p.session_id) != S.ADJUDICATION:
                raise S.Conflict("adjudication is open only while the session is in "
                                 "ADJUDICATION")
            video = self._video(c, self._session_row(c, p.session_id))
            if final_identity not in S.vocabulary(video["player_label_count"]):
                raise S.ValidationError(f"{final_identity!r} is not in the vocabulary")
            for did in disagreement_ids:
                if ST.one(c.execute("SELECT 1 AS x FROM disagreements WHERE disagreement_id=? "
                                    "AND session_id=?", (did, p.session_id))) is None:
                    raise S.NotFound(f"no disagreement {did!r} in this session")
                r = c.execute("SELECT MAX(adjudication_version) AS m FROM adjudications "
                              "WHERE disagreement_id=?", (did,)).fetchone()
                head = c.execute("SELECT adjudication_sha256 FROM adjudications WHERE "
                                 "session_id=? ORDER BY seq DESC LIMIT 1",
                                 (p.session_id,)).fetchone()
                rec = {"adjudication_id": "igadj_" + secrets.token_hex(8),
                       "session_id": p.session_id, "disagreement_id": did,
                       "adjudicator_id": p.reviewer_id, "assignment_id": p.assignment_id,
                       "final_identity": final_identity, "final_uncertainty": final_uncertainty,
                       "rationale": str(rationale).strip(), "created_at": _now(self.clock),
                       "adjudication_version": int(r["m"] or 0) + 1,
                       "prev_sha256": head["adjudication_sha256"] if head
                       else ST.genesis("adjudication:" + p.session_id)}
                rec["adjudication_sha256"] = ST.adjudication_digest(rec)
                c.execute("INSERT INTO adjudications(adjudication_id, session_id, "
                          "disagreement_id, adjudicator_id, assignment_id, final_identity, "
                          "final_uncertainty, rationale, created_at, adjudication_version, "
                          "prev_sha256, adjudication_sha256) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          tuple(rec[k] for k in (
                              "adjudication_id", "session_id", "disagreement_id",
                              "adjudicator_id", "assignment_id", "final_identity",
                              "final_uncertainty", "rationale", "created_at",
                              "adjudication_version", "prev_sha256",
                              "adjudication_sha256")))
                out.append({k: rec[k] for k in ("adjudication_id", "disagreement_id",
                                                "final_identity", "final_uncertainty",
                                                "adjudication_version")})
        self._audit(p, "adjudicate", "OK", f"{len(out)} decision(s)")
        return out

    # --------------------------------------------------------------------------- freeze
    def _build(self, c, session_id: str, version: str):
        session = self._session_row(c, session_id)
        by_role = {a["reviewer_role"]: a for a in ST.active_assignments(c, session_id)}
        a_asg, b_asg = by_role.get(S.PRIMARY_A), by_role.get(S.PRIMARY_B)
        res, a_asg, b_asg, subs = self._locked_comparison(c, session, by_role)
        ds = [json.loads(r["record_json"]) for r in ST.rows(c.execute(
            "SELECT * FROM disagreements WHERE session_id=? ORDER BY ordinal", (session_id,)))]
        if [d["disagreement_id"] for d in ds] != \
                [d["disagreement_id"] for d in res["disagreements"]]:
            raise S.IntegrityError("the stored disagreements no longer match the locked "
                                   "reviews")
        adj_rows = ST.rows(c.execute("SELECT * FROM adjudications WHERE session_id=? ORDER BY "
                                     "seq", (session_id,)))
        doc, unresolved = FZ.build_ground_truth(
            session, subs["video"], ST.latest_revisions(subs["A"]),
            ST.latest_revisions(subs["B"]), ds, ST.latest_adjudications(adj_rows), version,
            a_asg["assignment_id"], b_asg["assignment_id"])
        return session, doc, unresolved, by_role, adj_rows, ds

    def freeze(self, token: str, session_id: str, ground_truth_version: str) -> Dict[str, Any]:
        """Freeze the final ground truth once. Re-running on a frozen session VERIFIES (same
        hash) instead of writing; any change needs a new session and a new version."""
        p = self._principal(token, (S.ADMIN,), "freeze")
        if not isinstance(ground_truth_version, str) or \
                not _VERSION_RE.match(ground_truth_version):
            raise S.ValidationError(f"ground_truth_version must match {_VERSION_RE.pattern}")
        with self.store.read() as c:
            status = ST.session_status(c, session_id)
        if status == S.FROZEN:
            v = self.verify(token, session_id)
            if v["ground_truth_version"] != ground_truth_version:
                raise S.Conflict(f"session already frozen as {v['ground_truth_version']}")
            return dict(v, status="ALREADY_FROZEN")
        final_root = os.path.join(self._session_dir(session_id), "final")
        written = None
        with self.store.tx() as c:
            if ST.session_status(c, session_id) != S.ADJUDICATION:
                raise S.Conflict("freeze requires the session to be in ADJUDICATION")
            if ST.one(c.execute("SELECT 1 AS x FROM ground_truth_versions WHERE "
                                "ground_truth_version=?", (ground_truth_version,))):
                raise S.Conflict(f"ground truth version {ground_truth_version} already exists")
            session, doc, unresolved, by_role, adj_rows, ds = self._build(
                c, session_id, ground_truth_version)
            if unresolved:
                raise S.Conflict(f"{len(unresolved)} disagreement(s) are not adjudicated")
            gt_hash = FZ.ground_truth_hash(doc)
            frozen_at = _now(self.clock)
            meta = {
                "ground_truth_version": ground_truth_version, "session_id": session_id,
                "benchmark_version": session["benchmark_version"],
                "dataset_version": session["dataset_version"],
                "video_id": session["video_id"], "video_sha256": session["video_sha256"],
                "manifest_id": session["manifest_id"],
                "manifest_sha256": session["manifest_sha256"],
                "frozen_at": frozen_at, "frozen_by": p.reviewer_id,
                "reviewers": {r: {"assignment_id": a["assignment_id"],
                                  "reviewer_id": a["reviewer_id"]}
                              for r, a in sorted(by_role.items())},
                "lock_heads": {r: ST.assignment_event_at(c, a["assignment_id"],
                                                         S.A_LOCKED)["head_sha256"]
                               for r, a in sorted(by_role.items()) if r in S.PRIMARY_ROLES},
                "disagreements": len(ds), "adjudication_records": len(adj_rows),
                "records": doc["record_count"], "ordering": list(S.GT_ORDERING),
                "registry_path": self.registry_path,
                "registry_sha256": S.sha256_file(self.registry_path)
                if os.path.exists(self.registry_path) else None,
                "real_store": self.is_real_store,
                "hash_rule": "sha256 of the canonical JSON of identity_ground_truth.json "
                             "(sorted keys, compact separators, UTF-8; no timestamps inside)"}
            try:
                written = FZ.write_final(final_root, doc, meta)
                c.execute("INSERT INTO ground_truth_versions(session_id, ground_truth_version, "
                          "ground_truth_hash, frozen_at, frozen_by, directory) VALUES "
                          "(?,?,?,?,?,?)", (session_id, ground_truth_version, gt_hash,
                                            frozen_at, p.reviewer_id, written["directory"]))
                self._transition(c, session_id, S.FROZEN, p.reviewer_id, gt_hash)
            except BaseException:
                if written and os.path.isdir(written["directory"]):
                    shutil.rmtree(written["directory"], ignore_errors=True)
                raise
        self._write_freeze_exports(session_id, adj_rows, doc, meta, written)
        self._audit(p, "freeze", "OK", f"{ground_truth_version} {gt_hash}", session_id)
        return {"session_id": session_id, "status": S.FROZEN,
                "ground_truth_version": ground_truth_version, "ground_truth_hash": gt_hash,
                "records": doc["record_count"], "directory": written["directory"],
                "files": written["files"]}

    def verify(self, token: str, session_id: str) -> Dict[str, Any]:
        """Recompute the frozen ground truth from the append-only store and compare: hash,
        files, ordering. The freeze is reproducible only if all three hold."""
        p = self._principal(token, (S.ADMIN,), "verify")
        with self.store.read() as c:
            gt = ST.one(c.execute("SELECT * FROM ground_truth_versions WHERE session_id=?",
                                  (session_id,)))
            if gt is None:
                raise S.Conflict("this session has no frozen ground truth")
            _, doc, unresolved, *_ = self._build(c, session_id, gt["ground_truth_version"])
        recomputed = FZ.ground_truth_hash(doc) if not unresolved else None
        problems = FZ.verify_files(gt["directory"], gt["ground_truth_hash"])
        out = {"session_id": session_id, "ground_truth_version": gt["ground_truth_version"],
               "ground_truth_hash": gt["ground_truth_hash"], "recomputed_hash": recomputed,
               "reproduced": recomputed == gt["ground_truth_hash"] and not problems,
               "ordered": FZ.is_ordered(doc.get("records") or []),
               "file_problems": problems, "directory": gt["directory"]}
        self._audit(p, "verify", "OK" if out["reproduced"] else "MISMATCH", "", session_id)
        return out

    def export_final(self, token: str, session_id: str) -> Dict[str, Any]:
        """The final ground truth: ADMIN only, FROZEN only, verified before it is returned."""
        p = self._principal(token, (S.ADMIN,), "export_final")
        with self.store.read() as c:
            if ST.session_status(c, session_id) != S.FROZEN:
                self._audit(p, "export_final", "DENIED", "not frozen", session_id)
                raise S.Conflict("the final ground truth is exportable only after FROZEN")
            gt = ST.one(c.execute("SELECT * FROM ground_truth_versions WHERE session_id=?",
                                  (session_id,)))
        problems = FZ.verify_files(gt["directory"], gt["ground_truth_hash"])
        if problems:
            raise S.IntegrityError("; ".join(problems))
        with io.open(os.path.join(gt["directory"], FZ.GT_JSON), encoding="utf-8") as fh:
            doc = json.load(fh)
        self._audit(p, "export_final", "OK", gt["ground_truth_version"], session_id)
        return {"ground_truth_hash": gt["ground_truth_hash"], "document": doc,
                "directory": gt["directory"]}

    # ------------------------------------------------------------------ file exports
    def _write_review_exports(self, session_id, session, a_asg, b_asg, subs, report, ds):
        d = self._session_dir(session_id)
        for sub, rows_ in (("reviewer_A", subs["A"]), ("reviewer_B", subs["B"])):
            os.makedirs(os.path.join(d, sub), exist_ok=True)
            with io.open(os.path.join(d, sub, "submissions.jsonl"), "w", encoding="utf-8",
                         newline="\n") as fh:
                for r in rows_:
                    rr = dict(r)
                    rr.pop("seq", None)
                    rr["off_court"] = bool(rr["off_court"])
                    rr["transition_boundary"] = bool(rr["transition_boundary"])
                    fh.write(S.canonical_json(rr) + "\n")
        os.makedirs(os.path.join(d, "adjudication"), exist_ok=True)
        _dump(os.path.join(d, "adjudication", "disagreements.json"), ds)
        with self.store.read() as c:
            mrow = ST.one(c.execute("SELECT * FROM manifests WHERE manifest_id=?",
                                    (session["manifest_id"],)))
        shutil.copyfile(mrow["path"], os.path.join(d, "manifest.json"))
        os.makedirs(os.path.join(d, "reports"), exist_ok=True)
        _dump(os.path.join(d, "reports", "agreement_report.json"), report)
        with io.open(os.path.join(d, "reports", "agreement_report.md"), "w", encoding="utf-8",
                     newline="\n") as fh:
            fh.write(RP.agreement_markdown(report))

    def _write_freeze_exports(self, session_id, adj_rows, doc, meta, written):
        d = self._session_dir(session_id)
        os.makedirs(os.path.join(d, "adjudication"), exist_ok=True)
        _dump(os.path.join(d, "adjudication", "decisions.json"), adj_rows)
        os.makedirs(os.path.join(d, "reports"), exist_ok=True)
        with io.open(os.path.join(d, "reports", "freeze_report.md"), "w", encoding="utf-8",
                     newline="\n") as fh:
            fh.write(RP.freeze_markdown(doc, meta, written))


def _dump(path: str, obj: Any) -> None:
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=1, sort_keys=True, ensure_ascii=False, default=str)
