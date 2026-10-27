"""
Who is calling: principals derived ONLY from server-held bearer tokens (brief section 24).

* A token is issued by the operator CLI on the server host (`scripts/identity_gt.py`), for a
  reviewer who is ACTIVE in config/reviewer_registry.json AND carries the role's scope. Only its
  sha256 is stored; the raw token is shown once.
* Every call re-authenticates: the token must exist, be unexpired and unrevoked, its reviewer
  must still be ACTIVE with the scope (the registry is re-read), and its assignment must not be
  revoked. A stale browser session therefore loses access the moment any of that changes.
* A `Principal` can only be built here (sealed constructor). A reviewer id, assignment id,
  session id or role arriving from a client is a CLAIM, compared against the principal and
  refused as forged when it differs - never used to decide who the caller is.
"""
from __future__ import annotations

import dataclasses
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
from typing import Any, Dict, List, Mapping, Optional

from src.identity_gt import schema as S
from src.identity_gt import store as ST

TOKEN_PREFIX = "igt_"
_TOKEN_RE = re.compile(r"^igt_[0-9a-f]{16}\.[A-Za-z0-9_\-]{40,64}$")
DEFAULT_TTL_DAYS = 30
CLAIM_KEYS = ("reviewer_id", "assignment_id", "session_id", "role")

_SEAL = object()


@dataclasses.dataclass(frozen=True)
class Principal:
    token_id: str
    reviewer_id: str
    role: str
    session_id: Optional[str]
    assignment_id: Optional[str]
    display_name: str
    _seal: Any = dataclasses.field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if self._seal is not _SEAL:
            raise S.Forbidden("a principal can only be created by authenticate()")

    @property
    def is_primary(self) -> bool:
        return self.role in S.PRIMARY_ROLES

    def scope_key(self) -> tuple:
        """The authorization context every cache key carries."""
        return (self.token_id, self.reviewer_id, self.role, self.session_id,
                self.assignment_id)


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def iso(t: datetime.datetime) -> str:
    return t.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def token_sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_token() -> Dict[str, str]:
    token_id = secrets.token_hex(8)
    raw = f"{TOKEN_PREFIX}{token_id}.{secrets.token_urlsafe(32)}"
    return {"raw": raw, "token_id": token_id, "sha256": token_sha256(raw)}


# ------------------------------------------------------------------------------- registry
def load_registry(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {"reviewers": []}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def registry_reviewers(path: str) -> List[Dict[str, Any]]:
    return list(load_registry(path).get("reviewers") or [])


def check_reviewer(registry_path: str, reviewer_id: str, role: str) -> Dict[str, Any]:
    """The registry entry, or Forbidden naming exactly what is missing. Nothing is inferred
    from an email address or a display name, and nothing is ever written to the registry."""
    if role not in S.ROLES:
        raise S.ValidationError(f"role must be one of {list(S.ROLES)}")
    found = [r for r in registry_reviewers(registry_path)
             if r.get("reviewer_id") == reviewer_id]
    if not found:
        raise S.Forbidden(f"{reviewer_id!r} is not in the reviewer registry")
    r = found[0]
    if r.get("status") != "ACTIVE":
        raise S.Forbidden(f"reviewer {reviewer_id!r} is not ACTIVE")
    scope = S.ROLE_SCOPE[role]
    if scope not in (r.get("scope") or []):
        raise S.Forbidden(f"reviewer {reviewer_id!r} lacks the registry scope {scope!r} that "
                          f"{role} requires; adding it is the project owner's decision")
    return r


# --------------------------------------------------------------------------- authenticate
def authenticate(conn, raw: Any, registry_path: str,
                 now: Optional[datetime.datetime] = None) -> Principal:
    if not isinstance(raw, str) or not _TOKEN_RE.match(raw.strip()):
        raise S.AuthError("a valid access token is required")
    raw = raw.strip()
    digest = token_sha256(raw)
    row = ST.one(conn.execute("SELECT * FROM tokens WHERE token_sha256=?", (digest,)))
    if row is None or not hmac.compare_digest(row["token_sha256"], digest):
        raise S.AuthError("unknown access token")
    if ST.one(conn.execute("SELECT 1 AS x FROM token_events WHERE token_id=? AND "
                           "event='REVOKED'", (row["token_id"],))):
        raise S.AuthError("this access token was revoked")
    now = now or utcnow()
    if datetime.datetime.fromisoformat(row["expires_at"]) <= now:
        raise S.AuthError("this access token has expired")
    entry = check_reviewer(registry_path, row["reviewer_id"], row["role"])
    if row["assignment_id"]:
        a = ST.one(conn.execute("SELECT * FROM assignments WHERE assignment_id=?",
                                (row["assignment_id"],)))
        if a is None or a["reviewer_id"] != row["reviewer_id"] or \
                a["reviewer_role"] != row["role"] or a["session_id"] != row["session_id"]:
            raise S.AuthError("this access token does not match its assignment")
        if ST.assignment_status(conn, row["assignment_id"]) == S.A_REVOKED:
            raise S.AuthError("this assignment was revoked")
    return Principal(token_id=row["token_id"], reviewer_id=row["reviewer_id"],
                     role=row["role"], session_id=row["session_id"],
                     assignment_id=row["assignment_id"],
                     display_name=str(entry.get("display_name") or row["reviewer_id"]),
                     _seal=_SEAL)


def check_claims(principal: Principal, claims: Optional[Mapping[str, Any]]) -> None:
    """Refuse a request that names a different reviewer, assignment, session or role than the
    authenticated caller - wherever it came from (URL path, query string, body)."""
    if not claims:
        return
    mine = {"reviewer_id": principal.reviewer_id, "assignment_id": principal.assignment_id,
            "session_id": principal.session_id, "role": principal.role}
    for k in CLAIM_KEYS:
        if k in claims and claims[k] is not None and str(claims[k]) != str(mine[k]):
            raise S.Forbidden(f"FORGED_IDENTITY: the request names a {k} that is not the "
                              f"authenticated caller's")
