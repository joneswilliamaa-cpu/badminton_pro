"""
HybridIdentityService: the user-facing workflow, and the one place its rules are enforced
(brief sections 9-14, 19-24, 26-29, 40: authorization, cache isolation, concurrent sessions).

    issue_user_token(user_id, operator)       host-operator bootstrap (CLI)
    register_video(video_id, loader, path)    a video whose tracker output can be identified
    question(token, video_id)                 the ONE question worth asking now, or None
    frames(token, video_id, identity_segment_id)   representative frames to show with it
    answer(token, video_id, question_id, choice)    validate, store, anchor, re-resolve
    correct(token, video_id, identity_segment_id, me, reason)   "this isn't me" (or "it was")
    identity(token, video_id)                 what the user may see: their segments by label
    decisions(token, video_id)                the full auditable decisions (the user's own)
    profile(token) / budget(token)

Who the caller is comes ONLY from a server-held token (sha256 stored); a user_id in a request is
a claim, refused when it differs. Every query is keyed by that user; the cache key starts with
the user's scope. A user's answers never change another user's identity view.
"""
from __future__ import annotations

import collections
import dataclasses
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from src.identity import persistent_identity_manager as PM
from src.identity.hybrid import config as HC
from src.identity.hybrid import gallery as G
from src.identity.hybrid import policy as P
from src.identity.hybrid import questions as Q
from src.identity.hybrid import resolver as R
from src.identity.hybrid import store as ST
from src.identity.hybrid import telemetry as TM

CONFIRMATION_VERSION = "hybrid_confirmation/1"
TOKEN_RE = re.compile(r"^hid_[0-9a-f]{16}\.[A-Za-z0-9_\-]{40,64}$")
TOKEN_TTL_DAYS = 365
_SEAL = object()


class HybridError(Exception):
    status = 400


class Unauthorized(HybridError):
    status = 401


class Forbidden(HybridError):
    status = 403


class NotFound(HybridError):
    status = 404


class Conflict(HybridError):
    status = 409


@dataclasses.dataclass(frozen=True)
class User:
    user_id: str
    token_id: str
    _seal: Any = dataclasses.field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if self._seal is not _SEAL:
            raise Forbidden("a user session can only be created by authenticate()")

    def scope(self) -> tuple:
        return (self.user_id, self.token_id)


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class ScopedCache:
    """Entries keyed by the authenticated user's scope; nothing else can read or write one."""

    def __init__(self, n: int = 64):
        self.n, self._d, self._lock = n, collections.OrderedDict(), threading.Lock()

    def get(self, user: User, key: Any, compute: Callable[[], Any]) -> Any:
        if not isinstance(user, User):
            raise Forbidden("cache access requires an authenticated user")
        k = (user.scope(), key)
        with self._lock:
            if k in self._d:
                self._d.move_to_end(k)
                return self._d[k]
        v = compute()
        with self._lock:
            self._d[k] = v
            while len(self._d) > self.n:
                self._d.popitem(last=False)
        return v

    def keys(self):
        with self._lock:
            return list(self._d)


class HybridIdentityService:
    def __init__(self, cfg: Optional[Dict[str, Any]] = None, base_cfg: Optional[dict] = None,
                 root: Optional[str] = None):
        self.cfg = cfg or HC.load()
        self.root = os.path.abspath(root or HC.store_root(self.cfg))
        self.store = ST.Store(os.path.join(self.root, "store", "hybrid_identity.sqlite3"))
        self.resolver = R.HybridIdentityResolver(self.cfg, base_cfg or {"mode": "persistent"})
        self.cache = ScopedCache()
        self._videos: Dict[str, Dict[str, Any]] = {}
        self._vlock = threading.Lock()

    # ------------------------------------------------------------------ users
    def create_user(self, user_id: str, operator: str) -> None:
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,127}$", user_id or ""):
            raise HybridError("user_id must be 1-128 characters of [A-Za-z0-9._@-]")
        with self.store.tx() as c:
            if c.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone() is None:
                c.execute("INSERT INTO users(user_id, created_at, created_by) VALUES (?,?,?)",
                          (user_id, _now(), operator))

    def issue_user_token(self, user_id: str, operator: str) -> Dict[str, str]:
        if not operator:
            raise HybridError("the operator issuing a token must be named")
        self.create_user(user_id, operator)
        tid = secrets.token_hex(8)
        raw = f"hid_{tid}.{secrets.token_urlsafe(32)}"
        exp = (datetime.datetime.now(datetime.timezone.utc) +
               datetime.timedelta(days=TOKEN_TTL_DAYS)).isoformat(timespec="seconds")
        with self.store.tx() as c:
            c.execute("INSERT INTO tokens(token_id, token_sha256, user_id, issued_at, "
                      "expires_at, issued_by) VALUES (?,?,?,?,?,?)",
                      (tid, hashlib.sha256(raw.encode()).hexdigest(), user_id, _now(), exp,
                       f"operator:{operator}"))
        return {"token": raw, "token_id": tid, "user_id": user_id, "expires_at": exp}

    def revoke_token(self, token_id: str, reason: str) -> None:
        with self.store.tx() as c:
            c.execute("INSERT INTO token_events(token_id, event, at, reason) VALUES "
                      "(?, 'REVOKED', ?, ?)", (token_id, _now(), reason))

    def authenticate(self, token: Any, claims: Optional[Mapping[str, Any]] = None) -> User:
        if not isinstance(token, str) or not TOKEN_RE.match(token.strip()):
            self._audit(None, "authenticate", "DENIED", "malformed token")
            raise Unauthorized("a valid user token is required")
        dig = hashlib.sha256(token.strip().encode()).hexdigest()
        with self.store.read() as c:
            row = c.execute("SELECT * FROM tokens WHERE token_sha256=?", (dig,)).fetchone()
            revoked = row is not None and c.execute(
                "SELECT 1 FROM token_events WHERE token_id=? AND event='REVOKED'",
                (row["token_id"],)).fetchone() is not None
        if row is None or not hmac.compare_digest(row["token_sha256"], dig) or revoked:
            self._audit(None, "authenticate", "DENIED", "unknown or revoked token")
            raise Unauthorized("unknown or revoked user token")
        if datetime.datetime.fromisoformat(row["expires_at"]) <= datetime.datetime.now(
                datetime.timezone.utc):
            raise Unauthorized("this user token has expired")
        u = User(user_id=row["user_id"], token_id=row["token_id"], _seal=_SEAL)
        if claims and claims.get("user_id") not in (None, u.user_id):
            self._audit(u, "authenticate", "DENIED", "FORGED_USER")
            raise Forbidden("FORGED_USER: the request names a different user")
        return u

    def _audit(self, u: Optional[User], action: str, outcome: str, detail: str = "") -> None:
        try:
            with self.store.tx() as c:
                c.execute("INSERT INTO audit_log(at, user_id, action, outcome, detail) VALUES "
                          "(?,?,?,?,?)", (_now(), u.user_id if u else None, action, outcome,
                                          detail[:300]))
        except Exception:                                                   # noqa: BLE001
            pass

    # ------------------------------------------------------------------ videos
    def register_video(self, video_id: str, loader: Callable[[], Any],
                       video_path: Optional[str] = None) -> None:
        """`loader()` returns the identity manager with the video's tracker output (and
        appearance) ingested. It runs at most once per process."""
        with self._vlock:
            self._videos.setdefault(video_id, {"loader": loader, "path": video_path,
                                               "m": None, "base0": None,
                                               "lock": threading.Lock()})

    def _video(self, video_id: str) -> Dict[str, Any]:
        v = self._videos.get(video_id)
        if v is None:
            raise NotFound(f"video {video_id!r} is not registered")
        with v["lock"]:
            if v["m"] is None:
                v["m"] = v["loader"]()
            if v["base0"] is None:
                v["base0"] = self.resolver.finalize(v["m"], [])
        return v

    def video_path(self, video_id: str) -> Optional[str]:
        return (self._videos.get(video_id) or {}).get("path")

    # ------------------------------------------------------------------ resolution
    @staticmethod
    def _frames(row: Dict[str, Any]) -> List[Optional[int]]:
        """The frame span a statement was made about (its hashed evidence snapshot)."""
        try:
            fr = json.loads(row.get("evidence_snapshot_json") or "{}").get("frames")
        except ValueError:
            fr = None
        return list(fr) if fr and len(fr) == 2 else [None, None]

    @staticmethod
    def _ref_digest(row: Dict[str, Any]) -> Optional[str]:
        """The digest of what a verdict was given about (policy v4), or None."""
        try:
            return json.loads(row.get("evidence_snapshot_json") or "{}").get("ref_digest")
        except ValueError:
            return None

    @classmethod
    def _statement_dicts(cls, rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [{"statement_id": r["statement_id"], "identity_segment_id":
                 r["identity_segment_id"], "me": None if r["me"] is None else bool(r["me"]),
                 "seq": r["seq"], "created_at": r["created_at"],
                 "corrected": r["kind"] == "CORRECTION", "frames": cls._frames(r),
                 "kind": r["kind"], "ref_digest": cls._ref_digest(r)} for r in rows]

    @staticmethod
    def _verdict_refs(hyb: Optional[Dict[str, Any]]) -> Dict[str, str]:
        """target -> the digest of what it currently refers to (units and crossing events)."""
        if hyb is None:
            return {}
        out = {u["target"]: u["ref_digest"] for u in hyb.get("verdict_units") or []}
        out.update({ev["event_id"]: ev["ref_digest"] for ev in hyb.get("crossing_events") or []})
        return out

    def _resolve(self, u: User, video_id: str) -> Dict[str, Any]:
        v = self._video(video_id)
        with self.store.read() as c:
            sts = ST.statements(c, u.user_id, video_id)
            prof = G.profile_features(c, u.user_id, exclude_video=video_id)
        key = ("resolve", video_id, tuple(s["statement_id"] for s in sts),
               ST.sha(prof) if prof else None, HC.digest(self.cfg))
        return self.cache.get(u, key, lambda: self.resolver.resolve(
            v["m"], video_id=video_id, user_ref=f"user:{G.profile_id(u.user_id)}",
            statements=self._statement_dicts(sts), profile_features=prof,
            base0=v["base0"]))

    def _answered(self, u: User, video_id: str, hyb: Optional[Dict[str, Any]] = None):
        """The user's statements, issued questions, answered / skipped segments and answered
        question ids. With a resolution (`hyb`), a statement counts for a segment only when
        it was made about that segment's current frames (v3: never re-targeted)."""
        with self.store.read() as c:
            sts = ST.statements(c, u.user_id, video_id)
            issued = ST.rows(c.execute("SELECT * FROM questions WHERE user_id=? AND video_id=? "
                                       "ORDER BY seq", (u.user_id, video_id)))
        spans = ({d["identity_segment_id"]: [d["frame_start"], d["frame_end"]]
                  for d in hyb["decisions"]} if hyb is not None else None)
        refs = self._verdict_refs(hyb)

        def binds(s):
            t = s["identity_segment_id"]
            if R.is_verdict_target(t):
                # a verdict counts only for exactly what it was given about (policy v4)
                return hyb is None or (t in refs and self._ref_digest(s) == refs[t])
            if spans is None or t not in spans:
                return True
            fr = self._frames(s)
            return fr[0] is None or fr == spans[t]
        cur = [s for s in sts if binds(s)]
        answered = {s["identity_segment_id"] for s in cur if s["me"] is not None}
        skipped = {s["identity_segment_id"]: (s["evidence_key"] or "SKIPPED")
                   for s in cur if s["me"] is None}
        done_q = {s["question_id"] for s in sts if s["question_id"]}
        return cur, issued, answered, skipped, done_q

    # ------------------------------------------------------------------ questions
    def question(self, token: str, video_id: str, claims=None, more: bool = False
                 ) -> Optional[Dict[str, Any]]:
        """The next question. Past questions.max_per_video the system stops offering; with
        `more` (the person asked to keep helping) it continues (questions.continue_after_budget)."""
        u = self.authenticate(token, claims)
        hyb = self._resolve(u, video_id)["hybrid"]
        sts, issued, answered, skipped, done_q = self._answered(u, video_id, hyb)
        q = Q.next_question(hyb, answered, skipped, len(done_q), self.cfg,
                            round_=sum(1 for s in sts if s["kind"] == "CORRECTION"),
                            more=more)
        TM.emit("question", user=TM.anon(u.user_id), video_id=video_id,
                kind=q and q["kind"], asked_before=len(done_q), more=bool(more))
        if q is None:
            return None
        if q["question_id"] not in {r["question_id"] for r in issued}:
            with self.store.tx() as c:
                c.execute("INSERT INTO questions(question_id, user_id, video_id, kind, "
                          "payload_json, asked_at) VALUES (?,?,?,?,?,?)",
                          (q["question_id"], u.user_id, video_id, q["kind"], ST.canon(q),
                           _now()))
        return Q.user_facing(q)

    def frames(self, token: str, video_id: str, identity_segment_id: str, n: int = 4,
               claims=None) -> List[Dict[str, Any]]:
        """Frames (number + box) to draw for one identity segment - nothing else."""
        u = self.authenticate(token, claims)
        doc = self._resolve(u, video_id)
        d = next((x for x in doc["hybrid"]["decisions"]
                  if x["identity_segment_id"] == identity_segment_id), None)
        if d is None:
            raise NotFound("no such identity segment in this video")
        v = self._video(video_id)
        f = v["base0"][1]
        t = next((t for t in f.tracklets if t.id == d["track_segment_id"]), None)
        if t is None:
            return []
        obs = [o for o in t.real_obs if d["frame_start"] <= o.frame <= d["frame_end"]]
        seg = R.as_simple_segment(t.id, d["frame_start"], d["frame_end"], obs)
        reps = PM.representative_frames(f, seg, n, 0.5)
        return [{"frame": r["frame"], "bbox": r["bbox"]} for r in reps]

    def answer(self, token: str, video_id: str, question_id: str, choice: str,
               claims=None) -> Dict[str, Any]:
        u = self.authenticate(token, claims)
        before = self._resolve(u, video_id)
        sts, issued, answered, skipped, done_q = self._answered(u, video_id, before["hybrid"])
        q = next((json.loads(r["payload_json"]) for r in issued
                  if r["question_id"] == question_id), None)
        if q is None:
            self._audit(u, "answer", "DENIED", f"question {question_id} was not issued")
            raise Forbidden("this question was not asked to this user for this video")
        if question_id in done_q:
            raise Conflict("this question is already answered; use a correction to change "
                           "an answer")
        dec = {d["identity_segment_id"]: d for d in before["hybrid"]["decisions"]}
        new: List[Dict[str, Any]] = []
        if q["kind"] == Q.WHICH_PLAYER:
            opts = {o["option"]: o for o in q["options"]}
            if choice == Q.NOT_SURE:
                new.append((question_id, None, None))
            elif choice == Q.NONE_OF_THESE:
                new += [(o["identity_segment_id"], False, None) for o in q["options"]]
            elif choice in opts:
                new.append((opts[choice]["identity_segment_id"], True, None))
            else:
                raise HybridError(f"choice must be one of {q['choices']}")
        elif q["kind"] in Q.VERDICT_KINDS:
            if choice not in q["choices"]:
                raise HybridError(f"choice must be one of {q['choices']}")
            refs = self._verdict_refs(before["hybrid"])
            if refs.get(q["target"]) != q["ref_digest"]:
                raise Conflict("what this question showed has changed; ask again")
            new.append((q["target"], Q.VERDICT_ME[choice], q["ref_digest"]))
            dec[q["target"]] = {"ref_digest": q["ref_digest"]}
        else:
            if choice not in q["choices"]:
                raise HybridError(f"choice must be one of {q['choices']}")
            me = {Q.YES: True, Q.NOT_ME: False, Q.NOT_SURE: None}[choice]
            for iid in q["identity_segment_ids"]:
                key = ("PROPOSAL" if q["kind"] == Q.PROPOSAL else
                       (q.get("evidence_keys") or {}).get(iid))
                new.append((iid, me, key))
        held: Dict[str, bool] = {}                  # the answer each segment holds now
        for s in sts:
            if s["me"] is not None:
                held[s["identity_segment_id"]] = bool(s["me"])
        for iid, me, _ in new:
            # repeating what a segment already holds is redundant, not a conflict (e.g. "None
            # of these is me" after one of them was corrected to "not me"); a DIFFERENT answer
            # needs a correction
            if me is not None and iid in held and held[iid] != bool(me):
                raise Conflict(f"{iid} is already answered; use a correction to change it")
        out = []
        with self.store.tx() as c:
            for iid, me, key in new:
                d = dec.get(iid) or {}
                out.append(self._statement(c, u, video_id, iid, me, q["kind"], question_id,
                                           d, key, None))
                if me and not held.get(iid) and not R.is_verdict_target(iid):
                    self._anchor(c, u, video_id, d, out[-1])
        self._audit(u, "answer", "OK", f"{q['kind']} {choice}")
        TM.emit("answer", user=TM.anon(u.user_id), video_id=video_id, kind=q["kind"],
                answer=("NOT_SURE" if choice == Q.NOT_SURE else
                        "NONE_OF_THESE" if choice == Q.NONE_OF_THESE else "GIVEN"),
                statements=len(out))
        after = self._resolve(u, video_id)
        self._admit_auto(u, video_id, after)
        return {"recorded": len(out), "question_kind": q["kind"], "choice": choice}

    def _statement(self, c, u: User, video_id: str, iid: str, me: Optional[bool], kind: str,
                   question_id: Optional[str], d: Dict[str, Any], key: Optional[str],
                   correction: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        snap = {"state": d.get("state"), "rule": d.get("rule"),
                "measured": (d.get("evidence_summary") or {}).get("MEASURED"),
                "frames": [d.get("frame_start"), d.get("frame_end")]}
        if d.get("ref_digest"):
            snap["ref_digest"] = d["ref_digest"]          # a v4 verdict: what it was about
        rec = {"statement_id": "hs_" + secrets.token_hex(8), "user_id": u.user_id,
               "video_id": video_id, "identity_segment_id": iid,
               "me": None if me is None else int(bool(me)), "kind": kind,
               "question_id": question_id, "selected_player_id": d.get("player_id") or
               d.get("candidate_player_id"), "evidence_key": key,
               "evidence_snapshot_json": ST.canon(snap),
               "correction_json": ST.canon(correction) if correction else None,
               "created_at": _now(), "confirmation_version": CONFIRMATION_VERSION,
               "prev_sha256": ST.chain_head(c, u.user_id)}
        rec["record_sha256"] = ST.statement_digest(rec)
        cols = list(rec)
        c.execute(f"INSERT INTO statements({','.join(cols)}) VALUES "
                  f"({','.join('?' * len(cols))})", tuple(rec[k] for k in cols))
        return rec

    def _anchor(self, c, u: User, video_id: str, d: Dict[str, Any], st: Dict[str, Any]) -> None:
        """A USER_CONFIRMED anchor (HIGH trust) and its gallery entry."""
        v = self._video(video_id)
        f = v["base0"][1]
        t = next((t for t in f.tracklets if t.id == d.get("track_segment_id")), None)
        obs = [o for o in (t.real_obs if t else [])
               if d["frame_start"] <= o.frame <= d["frame_end"]]
        app = R.mean_appearance(obs)
        feats = None if app is None else [round(float(x), 6) for x in app]
        reps = PM.representative_frames(f, R.as_simple_segment(
            d["track_segment_id"], d["frame_start"], d["frame_end"], obs), 4, 0.5) if obs else []
        ev = d.get("evidence") or {}
        anchor = {"anchor_id": "ha_" + secrets.token_hex(8), "user_id": u.user_id,
                  "player_profile_id": G.profile_id(u.user_id),
                  "identity_segment_id": d["identity_segment_id"], "source_video_id": video_id,
                  "frame_start": d["frame_start"], "frame_end": d["frame_end"],
                  "representative_frames_json": ST.canon([{"frame": r["frame"],
                                                           "bbox": r["bbox"]} for r in reps]),
                  "anchor_features_json": ST.canon(feats) if feats else None,
                  "court_context_json": ST.canon(ev.get("court_position")),
                  "pose_context_json": ST.canon(ev.get("pose_consistency")),
                  "appearance_context_json": ST.canon(ev.get("appearance_similarity")),
                  "jersey_context_json": ST.canon(ev.get("jersey_similarity")),
                  "created_at": st["created_at"], "confidence": G.HIGH,
                  "confirmation_source": "USER_CONFIRMED",
                  "statement_id": st["statement_id"], "version": CONFIRMATION_VERSION}
        anchor["record_sha256"] = ST.sha(anchor)
        cols = list(anchor)
        c.execute(f"INSERT INTO anchors({','.join(cols)}) VALUES "
                  f"({','.join('?' * len(cols))})", tuple(anchor[k] for k in cols))
        if feats:
            self._gallery(c, u, video_id, d["identity_segment_id"], G.HIGH, G.ORIGIN_USER,
                          anchor["anchor_id"], feats, {"statement_id": st["statement_id"]})

    def _gallery(self, c, u, video_id, iid, trust, origin, anchor_id, feats, admission) -> bool:
        eid = G.entry_id(u.user_id, video_id, iid, trust, feats)
        if c.execute("SELECT 1 FROM gallery WHERE entry_id=?", (eid,)).fetchone():
            return False
        n = c.execute("SELECT COUNT(*) FROM gallery WHERE user_id=?", (u.user_id,)).fetchone()[0]
        if n >= int(self.cfg["gallery"]["max_entries_per_profile"]):
            return False
        rec = {"entry_id": eid, "user_id": u.user_id, "profile_id": G.profile_id(u.user_id),
               "source_video_id": video_id, "identity_segment_id": iid, "trust": trust,
               "origin": origin, "anchor_id": anchor_id, "features_json": ST.canon(feats),
               "admitted_at": _now(), "admission_json": ST.canon(admission)}
        rec["record_sha256"] = ST.sha(rec)
        cols = list(rec)
        c.execute(f"INSERT INTO gallery({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                  tuple(rec[k] for k in cols))
        return True

    def _admit_auto(self, u: User, video_id: str, doc: Dict[str, Any]) -> int:
        """LOW-trust gallery entries for validated automatic segments of the user's player."""
        if not self.cfg["gallery"]["auto_entries"]:
            return 0
        hyb = doc["hybrid"]
        up = hyb["user"]["player_id"]
        if up is None:
            return 0
        v = self._video(video_id)
        f = v["base0"][1]
        by_t = {t.id: t for t in f.tracklets}
        n = 0
        with self.store.tx() as c:
            for d in hyb["decisions"]:
                if d["state"] != P.AUTO_CONFIRMED or d["player_id"] != up:
                    continue
                adm = G.admission(d, hyb["decisions"], up, self.cfg, f.fps)
                if not adm["admitted"]:
                    continue
                t = by_t.get(d["track_segment_id"])
                obs = [o for o in (t.real_obs if t else [])
                       if d["frame_start"] <= o.frame <= d["frame_end"]]
                app = R.mean_appearance(obs)
                if app is None:
                    continue
                adm["reference_identity_segment_id"] = hyb["user"][
                    "reference_identity_segment_id"]
                n += self._gallery(c, u, video_id, d["identity_segment_id"], G.LOW,
                                   G.ORIGIN_AUTO, None, [round(float(x), 6) for x in app], adm)
        return n

    # ------------------------------------------------------------------ corrections
    def correct(self, token: str, video_id: str, identity_segment_id: str, me: bool,
                reason: str, claims=None) -> Dict[str, Any]:
        """"This isn't me" (me=False) or "that was me" (me=True) about one identity segment.
        Appends a CORRECTION; invalidates the anchors and gallery entries it contradicts;
        re-resolves; reports which decisions changed and which of them depended on it."""
        u = self.authenticate(token, claims)
        if not reason or not str(reason).strip():
            raise HybridError("a correction needs a reason")
        before = self._resolve(u, video_id)["hybrid"]
        dec = {d["identity_segment_id"]: d for d in before["decisions"]}
        d = dec.get(identity_segment_id)
        if d is None:
            raise NotFound("no such identity segment in this video")
        sts, *_ = self._answered(u, video_id, before)
        prev = [s for s in sts if s["identity_segment_id"] == identity_segment_id and
                s["me"] is not None]
        old_me = bool(prev[-1]["me"]) if prev else (True if d.get("is_user") else None)
        if old_me is not None and old_me == bool(me):
            raise Conflict("nothing to correct: that is already what the system holds")
        was_ref = before["user"]["reference_identity_segment_id"] == identity_segment_id
        corr = {"old_identity": {"state": d["state"], "is_user": d.get("is_user"),
                                 "statement": prev[-1]["statement_id"] if prev else None},
                "corrected_identity": "ME" if me else "NOT_ME", "reason": str(reason).strip(),
                "affected_identity_segment": identity_segment_id, "was_reference": was_ref}
        inv_a = inv_g = 0
        with self.store.tx() as c:
            st = self._statement(c, u, video_id, identity_segment_id, bool(me), "CORRECTION",
                                 None, d, None, corr)
            if not me:
                for a in G.valid_anchors(c, u.user_id):
                    if a["source_video_id"] == video_id and \
                            a["identity_segment_id"] == identity_segment_id:
                        c.execute("INSERT INTO anchor_events(anchor_id, event, at, reason, "
                                  "statement_id) VALUES (?, 'INVALIDATED', ?, ?, ?)",
                                  (a["anchor_id"], _now(), "corrected by the user",
                                   st["statement_id"]))
                        inv_a += 1
                for e in G.valid_entries(c, u.user_id):
                    adm = json.loads(e["admission_json"])
                    from_anchor = e["anchor_id"] and e["identity_segment_id"] == \
                        identity_segment_id and e["source_video_id"] == video_id
                    from_ref = (e["source_video_id"] == video_id and e["trust"] == G.LOW and
                                adm.get("reference_identity_segment_id") ==
                                identity_segment_id)
                    if from_anchor or from_ref or (e["source_video_id"] == video_id and
                                                   e["identity_segment_id"] ==
                                                   identity_segment_id):
                        c.execute("INSERT INTO gallery_events(entry_id, event, at, reason, "
                                  "statement_id) VALUES (?, 'INVALIDATED', ?, ?, ?)",
                                  (e["entry_id"], _now(), "depends on a corrected identity",
                                   st["statement_id"]))
                        inv_g += 1
            else:
                self._anchor(c, u, video_id, d, st)
        after = self._resolve(u, video_id)["hybrid"]
        self._admit_auto(u, video_id, self._resolve(u, video_id))
        new = {x["identity_segment_id"]: x for x in after["decisions"]}
        changed, explicit = [], []
        old_refs = {s["statement_id"] for s in prev}
        for iid, x in dec.items():
            y = new.get(iid)
            if y is None or (x["state"], x["player_id"]) != (y["state"], y["player_id"]):
                changed.append(iid)
                if iid == identity_segment_id or (set(x["anchor_references"]) & old_refs) or \
                        (was_ref and x.get("is_user")) or x.get("is_user"):
                    explicit.append(iid)
        self._audit(u, "correct", "OK", f"{identity_segment_id} -> {corr['corrected_identity']}")
        TM.emit("correction", user=TM.anon(u.user_id), video_id=video_id, kind="IDENTITY",
                invalidated_anchors=inv_a, invalidated_gallery_entries=inv_g)
        return {"statement_id": st["statement_id"], "invalidated_anchors": inv_a,
                "invalidated_gallery_entries": inv_g, "changed_decisions": changed,
                "dependent_changes": explicit,
                "other_changes": [i for i in changed if i not in explicit],
                "unchanged_decisions": len(dec) - len(changed)}

    # ------------------------------------------------------------------ verdicts (policy v4)
    def correct_verdict(self, token: str, video_id: str, target: str, same: bool, reason: str,
                        claims=None) -> Dict[str, Any]:
        """Change an earlier answer about a crossing / continuity unit: a CORRECTION statement
        bound to what the unit refers to NOW, appended (the earlier answer stays on record)."""
        u = self.authenticate(token, claims)
        if not reason or not str(reason).strip():
            raise HybridError("a correction needs a reason")
        if not R.is_verdict_target(target):
            raise HybridError("not a crossing or continuity question")
        before = self._resolve(u, video_id)["hybrid"]
        refs = self._verdict_refs(before)
        if target not in refs:
            raise NotFound("no such crossing or continuity unit in this video")
        sts, *_ = self._answered(u, video_id, before)
        prev = [s for s in sts if s["identity_segment_id"] == target and s["me"] is not None]
        if prev and bool(prev[-1]["me"]) == bool(same):
            raise Conflict("nothing to correct: that is already the answer on record")
        corr = {"old_answer": None if not prev else ("SAME" if prev[-1]["me"] else "NOT_SAME"),
                "corrected_answer": "SAME" if same else "NOT_SAME", "target": target,
                "reason": str(reason).strip()}
        with self.store.tx() as c:
            st = self._statement(c, u, video_id, target, bool(same), "CORRECTION", None,
                                 {"ref_digest": refs[target]}, refs[target], corr)
        after = self._resolve(u, video_id)["hybrid"]
        dec0 = {d["identity_segment_id"]: (d["state"], d["player_id"]) for d in before["decisions"]}
        dec1 = {d["identity_segment_id"]: (d["state"], d["player_id"]) for d in after["decisions"]}
        self._audit(u, "correct_verdict", "OK", f"{target} -> {corr['corrected_answer']}")
        TM.emit("correction", user=TM.anon(u.user_id), video_id=video_id, kind="VERDICT")
        return {"statement_id": st["statement_id"],
                "changed_decisions": sorted(k for k in set(dec0) | set(dec1)
                                            if dec0.get(k) != dec1.get(k))}

    def review_card(self, token: str, video_id: str, question_id: str, claims=None,
                    per_item: int = 3) -> Dict[str, Any]:
        """What a person looks at to answer a CONTINUITY / CROSSING question: frame numbers and
        boxes to draw, times and court positions - never a tracker id, player id or score."""
        u = self.authenticate(token, claims)
        with self.store.read() as c:
            row = c.execute("SELECT payload_json FROM questions WHERE user_id=? AND video_id=? "
                            "AND question_id=?", (u.user_id, video_id, question_id)).fetchone()
        if row is None:
            raise Forbidden("this question was not asked to this user for this video")
        q = json.loads(row[0])
        if q["kind"] not in Q.VERDICT_KINDS:
            raise HybridError("review cards are for crossing and continuity questions")
        hyb = self._resolve(u, video_id)["hybrid"]
        v = self._video(video_id)
        f = v["base0"][1]
        by_t = {t.id: t for t in f.tracklets}
        fps = float(f.fps or 30.0)

        def court_of(obs):
            pts = [o.court for o in obs if o.court is not None]
            if not pts:
                return None
            return [round(float(sorted(p[0] for p in pts)[len(pts) // 2]), 2),
                    round(float(sorted(p[1] for p in pts)[len(pts) // 2]), 2)]

        def pictures(tid_seg, lo, hi, n):
            t = by_t.get(tid_seg)
            obs = [o for o in (t.real_obs if t else []) if lo <= o.frame <= hi]
            if not obs:
                return {"frames": [], "time_s": [round(lo / fps, 2), round(hi / fps, 2)],
                        "court_position_m": None}
            reps = PM.representative_frames(f, R.as_simple_segment(tid_seg, lo, hi, obs), n, 0.5)
            return {"frames": [{"frame": r["frame"], "bbox": r["bbox"]} for r in reps],
                    "time_s": [round(lo / fps, 2), round(hi / fps, 2)],
                    "court_position_m": court_of(obs)}
        if q["kind"] == Q.CONTINUITY:
            dec = {d["identity_segment_id"]: d for d in hyb["decisions"]}
            items = []
            for k, iid in enumerate(q["identity_segment_ids"]):
                d = dec.get(iid)
                if d is None:
                    raise Conflict("what this question showed has changed; ask again")
                items.append(dict(pictures(d["track_segment_id"], d["frame_start"],
                                           d["frame_end"], per_item),
                                  label=f"Moment {k + 1}"))
            return {"question_id": question_id, "kind": q["kind"], "text": q["text"],
                    "items": items, "choices": q["choices"],
                    "explain": "Each group of pictures is one moment of the same tracked box. "
                               "Answer whether it is the same person in every moment. If you "
                               "cannot tell, say so: nothing will be guessed."}
        ev = next((e for e in hyb.get("crossing_events") or []
                   if e["event_id"] == q["target"]), None)
        if ev is None or ev["ref_digest"] != q["ref_digest"]:
            raise Conflict("what this question showed has changed; ask again")
        people = []
        for k, X in enumerate(ev["tracks"]):
            w = ev["windows"][str(X)]
            segs = ev["track_segments"][str(X)]
            people.append({"label": f"Player {k + 1}",
                           "before": pictures(segs["before"], w["before"][0], w["before"][1], 2),
                           "after": pictures(segs["after"], w["after"][0], w["after"][1], 2)})
        f0, f1 = ev["frames"]
        seq = []
        frames = list(range(max(0, f0 - 15), f1 + 16, max(1, (f1 - f0 + 30) // 8)))[:10]
        for fr in frames:
            boxes = []
            for k, X in enumerate(ev["tracks"]):
                for sid in {s_ for s_ in ev["track_segments"][str(X)].values() if s_}:
                    t = by_t.get(sid)
                    o = next((o for o in (t.real_obs if t else []) if o.frame == fr), None)
                    if o is not None:
                        boxes.append({"player": k + 1, "bbox": list(o.bbox)})
                        break
            seq.append({"frame": fr, "boxes": boxes})
        return {"question_id": question_id, "kind": q["kind"], "text": q["text"],
                "people": people, "sequence": seq, "time_s": ev["time_s"],
                "choices": q["choices"],
                "hypotheses": {Q.NO_SWAP: "Nobody swapped: Player 1 after is Player 1 before, "
                                          "and the same for Player 2.",
                               Q.SWAPPED: "They swapped: Player 1 after is the person who was "
                                          "Player 2 before, and the other way round.",
                               Q.NOT_SURE: "The pictures do not show it clearly - nothing "
                                           "will be guessed."},
                "explain": "The two players crossed here and the system could not check who is "
                           "who afterwards."}

    # ------------------------------------------------------------------ views
    def identity(self, token: str, video_id: str, claims=None) -> Dict[str, Any]:
        """What the user sees (section 30): their own segments with a plain label, and how
        much of the video is still open. No score, model, candidate or internal id."""
        u = self.authenticate(token, claims)
        hyb = self._resolve(u, video_id)["hybrid"]
        up = hyb["user"]["player_id"] or hyb["user"].get("auto_bound_player_id")
        mine, maybe = [], []
        for d in hyb["decisions"]:
            item = {"identity_segment_id": d["identity_segment_id"],
                    "time_start_s": d["time_start_s"], "time_end_s": d["time_end_s"],
                    "label": d["ui_label"]}
            if d.get("is_user"):
                mine.append(item)
            elif up is not None and d["state"] in (P.NEEDS_CONFIRMATION,
                                                   P.IDENTITY_CONFLICT) and \
                    up in (d.get("candidate_set") or []):
                maybe.append(item)
        return {"known": up is not None, "your_segments": mine, "needs_your_help": maybe,
                "labels": sorted({d["ui_label"] for d in hyb["decisions"]})}

    def decisions(self, token: str, video_id: str, claims=None) -> Dict[str, Any]:
        u = self.authenticate(token, claims)
        return self._resolve(u, video_id)["hybrid"]

    def resolution(self, token: str, video_id: str, claims=None) -> Dict[str, Any]:
        u = self.authenticate(token, claims)
        return self._resolve(u, video_id)

    def profile(self, token: str, claims=None) -> Dict[str, Any]:
        u = self.authenticate(token, claims)
        with self.store.read() as c:
            return G.profile(c, u.user_id)

    def budget(self, token: str, claims=None) -> Dict[str, Any]:
        """Section 19, for this user."""
        u = self.authenticate(token, claims)
        with self.store.read() as c:
            sts = ST.statements(c, u.user_id)
            qs = ST.rows(c.execute("SELECT * FROM questions WHERE user_id=?", (u.user_id,)))
        per_video = collections.Counter(q["video_id"] for q in qs)
        answered = [s for s in sts if s["kind"] != "CORRECTION" and s["me"] is not None]
        return {"confirmations_requested": len(qs),
                "confirmations_answered": len({s["question_id"] for s in answered}),
                "confirmations_rejected": len({s["question_id"] for s in sts
                                               if s["me"] == 0 and s["kind"] != "CORRECTION"}),
                "confirmations_skipped": len({s["question_id"] for s in sts if s["me"] is None}),
                "corrections": sum(1 for s in sts if s["kind"] == "CORRECTION"),
                "confirmations_per_video": dict(per_video)}
