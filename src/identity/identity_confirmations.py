"""
User-assisted identity: confirmations, the constraints they impose, and the cross-video registry.

WHAT A CONFIRMATION IS
    A person looked at representative frames of ONE track segment and said which player it is:

        PLAYER      "this is Player N"   (N = a player shown to them, with that player's own
                                          reference frames; the reference segment is recorded)
        NEW_PLAYER  "this is a player you have not shown me"
        IGNORE      "this is not a player" (umpire, line judge, spectator, coach)
        REJECT      "this is NOT Player N" (a negative constraint only)
        REVOKE      withdraws the person's earlier answer for that segment

    Confirmations are APPEND-ONLY. The latest answer per segment wins; nothing is overwritten,
    so every identity decision can be traced back to the exact answer and the exact frames the
    person was shown (`presented_frames`).

WHAT IT BECOMES (`UserConstraints`)
    PLAYER answers link a segment to the reference segment of the player chosen: union-find
    over segments gives USER IDENTITY CLASSES ("these segments are one person"). A class whose
    segments are on screen at the same time is a contradiction - two people cannot be one -
    so its confirmations are reported as USER_CONFIRMATION_CONFLICT and NOT applied. A segment
    id that no longer exists (the configuration changed) is re-mapped only when exactly one
    segment of the same track covers >= 90 % of the confirmed frames; otherwise STALE.

CROSS-VIDEO (`UserPlayerRegistry`)
    A video's players are `video_identity_id = "<video_id>:<player_id>"`. Nothing ever links two
    videos automatically. A `persistent_user_player_id` exists only after a person linked a
    video identity to it; `proposals()` may SUGGEST a match ("possible match: user_player_1")
    with its similarity, and that suggestion stays a suggestion until confirmed.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import threading
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

PLAYER, NEW_PLAYER, IGNORE, REJECT, REVOKE = "PLAYER", "NEW_PLAYER", "IGNORE", "REJECT", "REVOKE"
DECISIONS = (PLAYER, NEW_PLAYER, IGNORE, REJECT, REVOKE)
SCHEMA = "identity_confirmation/1"

APPLIED, STALE, CONFLICT, SUPERSEDED, REVOKED, REMAPPED = (
    "APPLIED", "STALE", "USER_CONFIRMATION_CONFLICT", "SUPERSEDED", "REVOKED", "REMAPPED")


class ConfirmationError(ValueError):
    pass


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def make_confirmation(video_id: str, track_segment_id: str, decision: str, *,
                      confirmed_by: str, track_id: Optional[int] = None,
                      start_frame: Optional[int] = None, end_frame: Optional[int] = None,
                      target_player_id: Optional[str] = None,
                      target_player_label: Optional[str] = None,
                      target_reference_segment_id: Optional[str] = None,
                      presented_frames: Optional[Sequence[int]] = None,
                      reference_frames: Optional[Sequence[int]] = None,
                      resolution_digest: Optional[str] = None,
                      config_digest: Optional[str] = None, note: str = "",
                      confirmed_at: Optional[str] = None) -> dict:
    """One answer. Refuses an answer that cannot be applied unambiguously."""
    if decision not in DECISIONS:
        raise ConfirmationError(f"decision must be one of {DECISIONS}, got {decision!r}")
    if not video_id or not track_segment_id:
        raise ConfirmationError("a confirmation needs the video and the track segment")
    if not confirmed_by or not str(confirmed_by).strip():
        raise ConfirmationError("a confirmation records who confirmed it")
    if decision in (PLAYER, REJECT) and not target_reference_segment_id:
        raise ConfirmationError(f"{decision} needs the reference segment of the player shown "
                                f"(the identity the person compared against)")
    if decision in (PLAYER, REJECT) and target_reference_segment_id == track_segment_id:
        raise ConfirmationError("a segment cannot be confirmed against itself")
    rec = {
        "schema": SCHEMA, "video_id": str(video_id), "track_segment_id": str(track_segment_id),
        "track_id": None if track_id is None else int(track_id),
        "start_frame": None if start_frame is None else int(start_frame),
        "end_frame": None if end_frame is None else int(end_frame),
        "decision": decision,
        "target_player_id": target_player_id, "target_player_label": target_player_label,
        "target_reference_segment_id": target_reference_segment_id,
        "presented_frames": [int(f) for f in (presented_frames or [])],
        "reference_frames": [int(f) for f in (reference_frames or [])],
        "confirmed_by": str(confirmed_by), "confirmed_at": confirmed_at or _now(),
        "resolution_digest": resolution_digest, "config_digest": config_digest,
        "note": str(note or ""),
    }
    body = json.dumps({k: v for k, v in rec.items() if k != "confirmation_id"}, sort_keys=True)
    rec["confirmation_id"] = "uc_" + hashlib.sha256(body.encode()).hexdigest()[:16]
    return rec


# ======================================================================= the store
class ConfirmationStore:
    """Append-only JSON lines, one file per video. Every append is flushed and fsynced; a
    damaged line is skipped and reported, never fatal (an interrupted write loses at most the
    answer being written)."""

    _locks: Dict[str, threading.Lock] = defaultdict(threading.Lock)

    def __init__(self, root: str):
        self.root = root

    def path_for(self, video_id: str) -> str:
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in str(video_id))
        return os.path.join(self.root, f"{safe}.jsonl")

    def append(self, conf: dict) -> dict:
        if conf.get("schema") != SCHEMA:
            raise ConfirmationError("not an identity_confirmation/1 record")
        path = self.path_for(conf["video_id"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        line = json.dumps(conf, ensure_ascii=False, sort_keys=True) + "\n"
        with self._locks[path]:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
        return conf

    def read(self, video_id: str) -> Tuple[List[dict], List[int]]:
        """(records in append order, damaged line numbers)."""
        path = self.path_for(video_id)
        out, bad = [], []
        if not os.path.exists(path):
            return out, bad
        with open(path, encoding="utf-8") as fh:
            for n, line in enumerate(fh, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    bad.append(n)
                    continue
                if isinstance(rec, dict) and rec.get("schema") == SCHEMA:
                    out.append(rec)
                else:
                    bad.append(n)
        return out, bad

    def digest(self, video_id: str) -> Optional[str]:
        path = self.path_for(video_id)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()


def latest_per_segment(records: Iterable[dict]) -> Tuple[Dict[str, dict], List[dict]]:
    """The answer in force per segment, and the superseded / revoked ones (for the record)."""
    cur: Dict[str, dict] = {}
    old: List[dict] = []
    for r in records:
        seg = r["track_segment_id"]
        if seg in cur:
            old.append(dict(cur[seg], status=SUPERSEDED, superseded_by=r["confirmation_id"]))
        if r["decision"] == REVOKE:
            if seg in cur:
                old[-1]["status"] = REVOKED
            cur.pop(seg, None)
            continue
        cur[seg] = r
    return cur, old


# ======================================================================= constraints
class _UF:
    def __init__(self):
        self.p: Dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


class UserConstraints:
    """What the answers in force mean for one resolution's segments.

    `segments`: segment id -> (track_id, start_frame, end_frame, frames: set of real frames).
    """

    def __init__(self):
        self.class_of: Dict[str, str] = {}         # segment -> class id
        self.members: Dict[str, List[str]] = {}    # class -> segments
        self.new_classes: set = set()               # classes the person called NEW_PLAYER
        self.confirmed: Dict[str, dict] = {}        # segment -> the confirmation that put it in
        self.reference: Dict[str, dict] = {}        # reference segment -> the confirmation
        self.ignore: Dict[str, dict] = {}           # segment -> confirmation
        self.reject: Dict[str, List[Tuple[str, dict]]] = defaultdict(list)  # seg -> [(ref, c)]
        self.status: Dict[str, dict] = {}           # confirmation_id -> {status, why}
        self.conflict_segments: Dict[str, List[str]] = {}  # segment -> conflicting conf ids
        self.remapped: Dict[str, str] = {}          # old segment id -> current one
        self.superseded: List[dict] = []

    @property
    def empty(self) -> bool:
        return not (self.class_of or self.ignore or self.reject)

    def of(self, segment_id: str) -> Optional[str]:
        return self.class_of.get(segment_id)

    def source_of(self, segment_id: str) -> Optional[str]:
        if segment_id in self.confirmed:
            return "USER_CONFIRMED"
        if segment_id in self.reference:
            return "USER_REFERENCE"
        return None

    def summary(self) -> dict:
        st = defaultdict(int)
        for v in self.status.values():
            st[v["status"]] += 1
        return {"classes": len(self.members), "confirmed_segments": len(self.confirmed),
                "reference_segments": len(self.reference), "ignored_segments": len(self.ignore),
                "rejections": sum(len(v) for v in self.reject.values()),
                "status_counts": dict(st), "superseded": len(self.superseded),
                "remapped": dict(self.remapped),
                "conflicts": {k: v for k, v in self.status.items()
                              if v["status"] in (CONFLICT, STALE)}}

    @classmethod
    def build(cls, records: Iterable[dict], segments: Dict[str, tuple], video_id: str,
              max_overlap: int = 0) -> "UserConstraints":
        uc = cls()
        recs = [r for r in records if r.get("video_id") == video_id]
        cur, uc.superseded = latest_per_segment(recs)

        def resolve_seg(seg: Optional[str], c: dict, field: str) -> Optional[str]:
            if seg is None:
                return None
            if seg in segments:
                return seg
            # remap only when exactly one segment of the same track covers the confirmed span
            tid, lo, hi = c.get("track_id"), c.get("start_frame"), c.get("end_frame")
            if field == "target":
                return None
            if tid is None or lo is None or hi is None:
                return None
            span = max(1, hi - lo + 1)
            hits = [s for s, (t, a, b, _) in segments.items() if t == tid and
                    (min(b, hi) - max(a, lo) + 1) >= 0.9 * span]
            if len(hits) == 1:
                uc.remapped[seg] = hits[0]
                return hits[0]
            return None

        uf = _UF()
        new_marks: List[str] = []
        for seg, c in cur.items():
            cid = c["confirmation_id"]
            s = resolve_seg(seg, c, "segment")
            if s is None:
                uc.status[cid] = {"status": STALE, "why": f"segment {seg} not in this resolution"}
                continue
            d = c["decision"]
            if d == IGNORE:
                uc.ignore[s] = c
                uc.status[cid] = {"status": APPLIED}
                continue
            if d == NEW_PLAYER:
                uf.find(s)
                new_marks.append(s)
                uc.confirmed[s] = c
                uc.status[cid] = {"status": APPLIED}
                continue
            ref = c.get("target_reference_segment_id")
            r = ref if ref in segments else None
            if r is None:
                uc.status[cid] = {"status": STALE,
                                  "why": f"reference segment {ref} not in this resolution"}
                continue
            if d == REJECT:
                uc.reject[s].append((r, c))
                uc.status[cid] = {"status": APPLIED}
                continue
            uf.union(s, r)                                    # PLAYER
            uc.confirmed[s] = c
            uc.reference.setdefault(r, c)
            uc.status[cid] = {"status": APPLIED}
        # classes
        members: Dict[str, List[str]] = defaultdict(list)
        for s in set(uc.confirmed) | set(uc.reference):
            members[uf.find(s)].append(s)
        # a class whose segments are on screen at once is two people: not applied
        for root, segs in list(members.items()):
            clash = []
            for i, a in enumerate(segs):
                for b in segs[i + 1:]:
                    if len(segments[a][3] & segments[b][3]) > max_overlap:
                        clash.append((a, b))
            if clash:
                bad = {x for ab in clash for x in ab}
                confs = sorted({(uc.confirmed.get(x) or uc.reference.get(x))["confirmation_id"]
                                for x in bad})
                for cid in confs:
                    uc.status[cid] = {"status": CONFLICT,
                                      "why": "segments on screen at the same time were "
                                             "confirmed as one player",
                                      "pairs": [list(p) for p in clash]}
                for x in segs:
                    uc.conflict_segments[x] = confs
                    uc.confirmed.pop(x, None)
                    uc.reference.pop(x, None)
                del members[root]
        # a REJECT that contradicts a PLAYER answer of the same class is also a conflict
        for s, rs in list(uc.reject.items()):
            for ref, c in rs:
                if s in uf.p and ref in uf.p and uf.find(s) == uf.find(ref) and \
                        uf.find(s) in members:
                    uc.status[c["confirmation_id"]] = {
                        "status": CONFLICT, "why": "rejected a player the same person "
                                                   "confirmed for a linked segment"}
        for n, (root, segs) in enumerate(sorted(members.items(), key=lambda kv: min(
                segments[x][1] for x in kv[1]))):
            k = f"U{n + 1}"
            uc.members[k] = sorted(segs, key=lambda x: segments[x][1])
            for x in segs:
                uc.class_of[x] = k
        for s in new_marks:
            if s in uc.class_of:
                uc.new_classes.add(uc.class_of[s])
        return uc

    def rejected_classes(self, segment_id: str) -> set:
        return {self.class_of[ref] for ref, c in self.reject.get(segment_id, [])
                if ref in self.class_of and
                self.status.get(c["confirmation_id"], {}).get("status") == APPLIED}


# ======================================================================= cross-video
class UserPlayerRegistry:
    """`persistent_user_player_id`s, created and linked ONLY by explicit confirmation."""

    def __init__(self, path: str):
        self.path = path

    def load(self) -> dict:
        if not os.path.exists(self.path):
            return {"schema": "identity_user_registry/1", "users": {}, "links": []}
        with open(self.path, encoding="utf-8") as fh:
            return json.load(fh)

    def _save(self, doc: dict) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)

    @staticmethod
    def video_identity_id(video_id: str, player_id: str) -> str:
        return f"{video_id}:{player_id}"

    def link(self, video_identity_id: str, *, confirmed_by: str,
             user_player_id: Optional[str] = None, display_name: Optional[str] = None,
             profile: Optional[List[float]] = None) -> dict:
        """A person said "this video identity is <user player>" (or a new one). Returns the
        link record. Never called by the resolver."""
        if not confirmed_by:
            raise ConfirmationError("a cross-video link records who confirmed it")
        doc = self.load()
        if user_player_id is None:
            user_player_id = f"user_player_{len(doc['users']) + 1}"
            while user_player_id in doc["users"]:
                user_player_id += "_"
        u = doc["users"].setdefault(user_player_id, {"display_name": display_name,
                                                     "created_at": _now(),
                                                     "profiles": []})
        if display_name:
            u["display_name"] = display_name
        if profile is not None:
            u["profiles"].append({"video_identity_id": video_identity_id,
                                  "vector": [round(float(v), 6) for v in profile]})
        rec = {"video_identity_id": video_identity_id, "user_player_id": user_player_id,
               "confirmed_by": confirmed_by, "confirmed_at": _now(), "status": "CONFIRMED"}
        doc["links"] = [x for x in doc["links"] if x["video_identity_id"] != video_identity_id]
        doc["links"].append(rec)
        self._save(doc)
        return rec

    def unlink(self, video_identity_id: str, *, confirmed_by: str) -> bool:
        doc = self.load()
        n = len(doc["links"])
        doc["links"] = [x for x in doc["links"] if x["video_identity_id"] != video_identity_id]
        if len(doc["links"]) != n:
            doc.setdefault("unlinked", []).append({"video_identity_id": video_identity_id,
                                                   "by": confirmed_by, "at": _now()})
            self._save(doc)
            return True
        return False

    def user_of(self, video_identity_id: str) -> Optional[str]:
        return next((x["user_player_id"] for x in self.load()["links"]
                     if x["video_identity_id"] == video_identity_id), None)

    def proposals(self, profiles: Dict[str, Optional[List[float]]], min_similarity: float
                  ) -> List[dict]:
        """Suggestions only: for each video identity, the registered user players whose stored
        profile resembles it. Status PROPOSED until a person confirms; never linked here."""
        import numpy as np
        doc = self.load()
        out = []
        for vid, vec in profiles.items():
            if vec is None:
                out.append({"video_identity_id": vid, "status": "NO_PROFILE",
                            "candidates": []})
                continue
            v = np.asarray(vec, float)
            cands = []
            for uid, u in doc["users"].items():
                sims = []
                for p in u.get("profiles") or []:
                    w = np.asarray(p["vector"], float)
                    if w.shape != v.shape:
                        continue
                    den = float(np.linalg.norm(v) * np.linalg.norm(w))
                    if den > 0:
                        sims.append(float(np.dot(v, w) / den))
                if sims and max(sims) >= min_similarity:
                    cands.append({"user_player_id": uid, "similarity": round(max(sims), 4),
                                  "display_name": u.get("display_name")})
            cands.sort(key=lambda x: -x["similarity"])
            linked = self.user_of(vid)
            out.append({"video_identity_id": vid,
                        "status": "CONFIRMED" if linked else ("PROPOSED" if cands
                                                              else "NO_MATCH"),
                        "linked_user_player_id": linked, "candidates": cands,
                        "note": "a suggestion; a person must confirm before any link exists"})
        return out
