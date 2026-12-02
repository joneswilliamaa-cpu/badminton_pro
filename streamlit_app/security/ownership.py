"""
Who owns each analysis, upload and video.

The stored analyses are plain files with no owner field, and this module does not rewrite
them. Ownership lives beside them in one registry file, written atomically under a lock.

RULES
    * A resource is visible to its owner, and to others in the same tenant who hold the
      tenant-view permission.
    * A resource with NO registry entry (everything stored before this registry existed)
      belongs to nobody. Only a role holding `view_unassigned_records` can see it. Ownership
      of old records is never guessed: an authorised person assigns it (see `assign`).
    * An identifier is not a credential. Knowing a session id grants nothing.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from streamlit_app.security import policy as POLICY

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY_ENV = "BADMINTON_OWNERSHIP_REGISTRY"
DEFAULT_REGISTRY = os.path.join(ROOT, "outputs", "access", "ownership.json")
SCHEMA = "access_ownership/1"

ANALYSIS, UPLOAD, VIDEO = "analysis", "upload", "video"
KINDS = (ANALYSIS, UPLOAD, VIDEO)


def registry_path() -> str:
    return os.environ.get(REGISTRY_ENV) or DEFAULT_REGISTRY


class _Lock:
    """
    A lock file taken with an exclusive create, so it holds across processes as well as
    threads and needs nothing outside the standard library. A lock left behind by a process
    that died is taken over after STALE seconds.
    """
    STALE, TIMEOUT = 30.0, 30.0

    def __init__(self, path: str):
        self.path = path + ".lock"

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        deadline = time.time() + self.TIMEOUT
        while True:
            try:
                handle = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(handle, str(os.getpid()).encode())
                os.close(handle)
                return self
            except (FileExistsError, PermissionError):
                try:
                    if time.time() - os.path.getmtime(self.path) > self.STALE:
                        os.remove(self.path)
                        continue
                except OSError:
                    pass
                if time.time() > deadline:
                    raise TimeoutError("ownership registry is locked")
                time.sleep(0.005)

    def __exit__(self, *_exc):
        for _attempt in range(100):
            try:
                os.remove(self.path)
                return False
            except FileNotFoundError:
                return False
            except PermissionError:
                time.sleep(0.005)
        return False


def _lock(path: str) -> _Lock:
    return _Lock(path)


def _read(path: str) -> Dict[str, Any]:
    if not os.path.isfile(path):
        return {"schema": SCHEMA, "resources": {}}
    with open(path, encoding="utf-8") as handle:
        doc = json.load(handle)
    if doc.get("schema") != SCHEMA or not isinstance(doc.get("resources"), dict):
        raise ValueError("ownership registry is not %s" % SCHEMA)
    return doc


def _write(path: str, doc: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = "%s.%d.%d.tmp" % (path, os.getpid(), time.time_ns())
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=1, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _key(kind: str, resource_id: str) -> str:
    if kind not in KINDS:
        raise ValueError("unknown resource kind %r" % kind)
    return "%s:%s" % (kind, resource_id)


def grants(kind: str, resource_id: str) -> List[Dict[str, Any]]:
    """Every (tenant, owner) recorded for the resource. Empty means unassigned."""
    path = registry_path()
    with _lock(path):
        return list(_read(path)["resources"].get(_key(kind, resource_id), []))


def claim(principal, kind: str, resource_id: str, via: str = "created") -> None:
    """
    Record that this principal owns the resource. Idempotent.

    Two people may each own the same content-addressed video (they uploaded the same
    bytes); each gets a grant and neither sees the other's analyses.
    """
    path = registry_path()
    with _lock(path):
        doc = _read(path)
        entries = doc["resources"].setdefault(_key(kind, resource_id), [])
        for entry in entries:
            if entry["owner_id"] == principal.user_id and \
                    entry["tenant_id"] == principal.tenant_id:
                return
        entries.append({"tenant_id": principal.tenant_id, "owner_id": principal.user_id,
                        "via": via, "at": round(time.time(), 3)})
        _write(path, doc)


def assign(actor, kind: str, resource_id: str, tenant_id: str, owner_id: str) -> None:
    """An authorised person assigns an unowned record. Requires `manage_users`."""
    if not actor.can(POLICY.MANAGE_USERS):
        raise PermissionError("assigning ownership needs the manage_users permission")
    path = registry_path()
    with _lock(path):
        doc = _read(path)
        entries = doc["resources"].setdefault(_key(kind, resource_id), [])
        entries.append({"tenant_id": tenant_id, "owner_id": owner_id,
                        "via": "assigned_by:%s" % actor.user_id, "at": round(time.time(), 3)})
        _write(path, doc)


def release(principal, kind: str, resource_id: str) -> int:
    """Drop this principal's own grant. Returns how many grants remain."""
    path = registry_path()
    with _lock(path):
        doc = _read(path)
        key = _key(kind, resource_id)
        entries = [e for e in doc["resources"].get(key, [])
                   if not (e["owner_id"] == principal.user_id
                           and e["tenant_id"] == principal.tenant_id)]
        if entries:
            doc["resources"][key] = entries
        else:
            doc["resources"].pop(key, None)
        _write(path, doc)
        return len(entries)


def can_view(principal, kind: str, resource_id: Optional[str]) -> bool:
    if principal is None or not resource_id:
        return False
    entries = grants(kind, str(resource_id))
    if not entries:
        return principal.can(POLICY.VIEW_UNASSIGNED)
    for entry in entries:
        if entry["tenant_id"] != principal.tenant_id:
            continue
        if entry["owner_id"] == principal.user_id and principal.can(POLICY.VIEW_OWN):
            return True
        if principal.can(POLICY.VIEW_TENANT):
            return True
    return False


def is_owner(principal, kind: str, resource_id: Optional[str]) -> bool:
    if principal is None or not resource_id:
        return False
    return any(e["owner_id"] == principal.user_id and e["tenant_id"] == principal.tenant_id
               for e in grants(kind, str(resource_id)))


def unassigned(kind: str, resource_ids) -> List[str]:
    """Which of these ids have no owner. For the migration report; guesses nothing."""
    path = registry_path()
    with _lock(path):
        known = _read(path)["resources"]
    return [r for r in resource_ids if _key(kind, r) not in known]
