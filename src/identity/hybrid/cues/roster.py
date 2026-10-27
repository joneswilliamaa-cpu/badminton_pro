"""
The match roster: who MAY appear, never what was seen.

A roster entry is a claim about the match (entered by a person, or taken from an official entry
list), with its source and verification status. It verifies a READING ("the number read is 7,
and 7 belongs to roster player X") - it never stands in for a reading that was not made: a
roster with one player left does not make that player the answer.

    {"schema": "hybrid_identity_roster/1", "match_id": "...",
     "teams": [{"team_id": "A", "display_name": "..."}],
     "players": [{"roster_player_id": "...", "team_id": "A", "display_name": "...",
                  "printed_name": "SHETTY" | null, "jersey_number": "7" | null,
                  "visual_reference": null | {...},
                  "source": "OWNER_ENTERED" | "OFFICIAL_ENTRY_LIST" | "MODEL_READ_UNVERIFIED" | ...,
                  "verification_status": "VERIFIED" | "UNVERIFIED",
                  "verified_by": "...", "verified_at": "..."}],
     "history": [{"version_sha256", "at", "by", "change"}]}

version = sha256 of the canonical content without `history`; every amendment appends the
previous version to `history` (append-only audit). Rosters live in config/rosters/<match_id>.json
and are written by people, never by the identity layer.
"""
from __future__ import annotations

import copy
import datetime
import io
import json
import os
import re
from typing import Any, Dict, List, Optional

from src.identity.hybrid.cues import common as C

SCHEMA = "hybrid_identity_roster/1"
VERIFIED, UNVERIFIED = "VERIFIED", "UNVERIFIED"
VERIFIED_UNIQUE, UNVERIFIED_UNIQUE = "VERIFIED_UNIQUE", "UNVERIFIED_UNIQUE"
MULTIPLE, NOT_IN_ROSTER, NO_ROSTER, INVALID_VALUE = (
    "MULTIPLE", "NOT_IN_ROSTER", "NO_ROSTER", "INVALID_VALUE")
NAME_MATCH = 0.80                    # fuzzy similarity for a printed-name match
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


class RosterError(ValueError):
    pass


def _norm_number(v: Any) -> Optional[str]:
    if v is None:
        return None
    t = re.sub(r"[^0-9]", "", str(v))
    if not 1 <= len(t) <= 3:
        raise RosterError(f"jersey_number {v!r} is not 1-3 digits")
    return str(int(t))


def _norm_name(v: Any) -> Optional[str]:
    from src.identity import player_identity_v6_evidence as V6E
    return V6E.normalize_name(v) if v else None


class Roster:
    def __init__(self, doc: Dict[str, Any]):
        self.doc = validate(doc)
        self.version = C.sha({k: v for k, v in self.doc.items() if k != "history"})
        self.players = {p["roster_player_id"]: p for p in self.doc["players"]}

    @property
    def match_id(self) -> str:
        return self.doc["match_id"]

    def _verified(self, ids: List[str]) -> bool:
        return all(self.players[i]["verification_status"] == VERIFIED for i in ids)

    def match_number(self, value: Optional[str], team_id: Optional[str] = None
                     ) -> Dict[str, Any]:
        try:
            n = _norm_number(value)
        except RosterError:
            return {"status": INVALID_VALUE, "players": []}
        if n is None:
            return {"status": INVALID_VALUE, "players": []}
        hits = [pid for pid, p in self.players.items() if p.get("jersey_number") == n
                and (team_id is None or p["team_id"] == team_id)]
        return self._result(hits)

    def match_name(self, value: Optional[str], team_id: Optional[str] = None
                   ) -> Dict[str, Any]:
        from src.identity import player_identity_v6_evidence as V6E
        nm = _norm_name(value)
        if nm is None:
            return {"status": INVALID_VALUE, "players": []}
        scored = []
        for pid, p in self.players.items():
            if team_id is not None and p["team_id"] != team_id:
                continue
            s = V6E.name_similarity(nm, p.get("printed_name"))
            if s is not None and s >= NAME_MATCH:
                scored.append((s, pid))
        exact = [pid for s, pid in scored if self.players[pid].get("printed_name") == nm]
        hits = exact if len(exact) == 1 else [pid for _, pid in scored]
        return self._result(hits)

    def _result(self, hits: List[str]) -> Dict[str, Any]:
        if not hits:
            return {"status": NOT_IN_ROSTER, "players": []}
        if len(hits) > 1:
            return {"status": MULTIPLE, "players": sorted(hits)}
        return {"status": VERIFIED_UNIQUE if self._verified(hits) else UNVERIFIED_UNIQUE,
                "players": hits}

    def team_of(self, roster_player_id: str) -> Optional[str]:
        p = self.players.get(roster_player_id)
        return p["team_id"] if p else None

    def amend(self, new_doc: Dict[str, Any], by: str, change: str) -> Dict[str, Any]:
        """A NEW roster document whose history records this version: the audit trail is
        append-only. Saving it is the caller's (a person's) action."""
        if not by or not change:
            raise RosterError("an amendment names who made it and what changed")
        out = copy.deepcopy(new_doc)
        out["history"] = list(self.doc.get("history") or []) + [{
            "version_sha256": self.version,
            "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "by": by, "change": change}]
        validate(out)
        return out


def validate(doc: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise RosterError(f"not a {SCHEMA} document")
    if not _ID.match(str(doc.get("match_id") or "")):
        raise RosterError("match_id is required (letters, digits, _.:-)")
    teams = {t.get("team_id") for t in doc.get("teams") or []}
    if not teams or None in teams:
        raise RosterError("teams need team_id")
    seen = set()
    out = copy.deepcopy(doc)
    for p in out.get("players") or []:
        pid = p.get("roster_player_id")
        if not pid or not _ID.match(str(pid)) or pid in seen:
            raise RosterError(f"roster_player_id {pid!r} missing, malformed or duplicated")
        seen.add(pid)
        if p.get("team_id") not in teams:
            raise RosterError(f"{pid}: team_id {p.get('team_id')!r} is not a roster team")
        p["jersey_number"] = _norm_number(p.get("jersey_number"))
        p["printed_name"] = _norm_name(p.get("printed_name"))
        st = p.get("verification_status")
        if st not in (VERIFIED, UNVERIFIED):
            raise RosterError(f"{pid}: verification_status must be VERIFIED or UNVERIFIED")
        if st == VERIFIED and not (p.get("verified_by") and p.get("verified_at")):
            raise RosterError(f"{pid}: VERIFIED needs verified_by and verified_at")
        if not p.get("source"):
            raise RosterError(f"{pid}: source is required")
    if not seen:
        raise RosterError("a roster lists at least one player")
    return out


def load(match_id: Optional[str], roster_dir: str) -> Optional[Roster]:
    """The roster for a match, or None when there is none. An invalid roster raises
    RosterError: a broken roster is never silently replaced by no roster."""
    if not match_id:
        return None
    root = roster_dir if os.path.isabs(roster_dir) else os.path.join(_root(), roster_dir)
    path = os.path.join(root, f"{match_id}.json")
    if not os.path.exists(path):
        return None
    with io.open(path, encoding="utf-8") as fh:
        return Roster(json.load(fh))


def _root() -> str:
    from src.identity.hybrid import config as HC
    return HC.ROOT
