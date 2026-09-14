"""
SESSION REGISTRY: append-only pre-registration of recording sessions.

A SESSION is one recording occasion: one venue, one camera setup, one sitting. It is the
unit of statistical independence here, because everything inside a session shares venue,
lighting, players and camera - and a model that has seen one clip from a session has
effectively seen the conditions of every other clip from it.

WHY THIS EXISTS SEPARATELY FROM THE CLIP REGISTRY
    848 clips cut from one recording are 848 clips and ONE session. Counting them as 848
    independent samples would manufacture diversity that does not exist, and it is the
    single easiest way to make an evaluation look far stronger than it is.

PRE-REGISTRATION
    A session must be registered BEFORE the pipeline runs on it. Registration records what
    is claimed about the footage and its file digests; running the pipeline afterwards
    cannot change the claim retroactively. A session registered after inspection is marked
    as such and can never enter the frozen split - not as a punishment, but because nobody
    can afterwards distinguish "this was always the plan" from "this looked good".
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REGISTRY_VERSION = "session_registry/1"

# ---- evaluation roles a session may hold
UNASSIGNED = "UNASSIGNED"
FROZEN_CANDIDATE = "FROZEN_CANDIDATE"
DEVELOPMENT = "DEVELOPMENT"
VALIDATION = "VALIDATION"
FROZEN = "FROZEN"
ROLES: Tuple[str, ...] = (UNASSIGNED, FROZEN_CANDIDATE, DEVELOPMENT, VALIDATION, FROZEN)

# Only these two are legal starting roles. A session cannot be registered straight into
# FROZEN: that would let the frozen set be chosen rather than allocated.
INITIAL_ROLES: Tuple[str, ...] = (UNASSIGNED, FROZEN_CANDIDATE)

# ---- what is claimed about the content, and how well that claim is supported
DECLARED_BADMINTON = "DECLARED_BADMINTON"
DECLARED_NOT_BADMINTON = "DECLARED_NOT_BADMINTON"
NOT_DECLARED = "NOT_DECLARED"
BADMINTON_STATUSES = (DECLARED_BADMINTON, DECLARED_NOT_BADMINTON, NOT_DECLARED)

# ---- provenance with respect to model inspection
PRE_REGISTERED_UNINSPECTED = "PRE_REGISTERED_UNINSPECTED"
INSPECTED_AFTER_REGISTRATION = "INSPECTED_AFTER_REGISTRATION"
REGISTERED_AFTER_INSPECTION = "REGISTERED_AFTER_INSPECTION"
SELECTION_CONTAMINATED = "SELECTION_CONTAMINATED"
PROVENANCE_STATUSES = (PRE_REGISTERED_UNINSPECTED, INSPECTED_AFTER_REGISTRATION,
                       REGISTERED_AFTER_INSPECTION, SELECTION_CONTAMINATED)

# A session in any of these states can never enter the frozen split.
FROZEN_INELIGIBLE = (REGISTERED_AFTER_INSPECTION, SELECTION_CONTAMINATED)

REQUIRED_SESSION_FIELDS: Tuple[str, ...] = (
    "session_id", "source", "clip_ids", "file_digests", "metadata_digest",
    "registration_timestamp", "declared_badminton_status", "provenance_status",
    "selection_history", "evaluation_role")


class RegistryError(ValueError):
    """Refusal to register or mutate in a way that would destroy the audit trail."""


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


def file_digest(path: str, n: int = 32) -> Optional[Dict[str, Any]]:
    """Content hash plus size. None when the file is unreadable, never a fabricated hash."""
    try:
        h = hashlib.sha256()
        size = 0
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 22), b""):
                h.update(chunk)
                size += len(chunk)
        return {"sha256": h.hexdigest()[:n], "bytes": size}
    except OSError:
        return None


class SessionRegistry:
    """
    Append-only. Every registration and every role change is a logged, digest-chained entry.

    Nothing is ever edited in place. `role_of()` reads the current role by replaying the
    log, so a session cannot silently change role: the change is either in the chain or it
    did not happen.
    """

    def __init__(self) -> None:
        self.entries: List[Dict[str, Any]] = []
        self.mutations: List[Dict[str, Any]] = []
        # ONE chain in append order; `entries` and `mutations` are views onto it.
        self._log: List[Dict[str, Any]] = []
        self._chain = "genesis"

    # ---------------------------------------------------------------- registration
    def register(self, session_id: str, source: str, clip_paths: Sequence[str],
                 declared_badminton_status: str, provenance_status: str,
                 selection_history: Sequence[str] = (),
                 evaluation_role: str = UNASSIGNED,
                 metadata: Optional[Dict[str, Any]] = None,
                 registration_timestamp: Optional[str] = None) -> Dict[str, Any]:
        if any(e["session_id"] == session_id for e in self.entries):
            raise RegistryError(f"session {session_id!r} is already registered; the "
                                f"registry is append-only and never re-registers")
        if declared_badminton_status not in BADMINTON_STATUSES:
            raise RegistryError(f"unknown declared_badminton_status "
                                f"{declared_badminton_status!r}")
        if provenance_status not in PROVENANCE_STATUSES:
            raise RegistryError(f"unknown provenance_status {provenance_status!r}")
        if evaluation_role not in INITIAL_ROLES:
            raise RegistryError(
                f"initial role must be one of {INITIAL_ROLES}, got {evaluation_role!r}. A "
                f"session registered straight into DEVELOPMENT/VALIDATION/FROZEN would be "
                f"chosen for its split rather than allocated to one.")
        digests = {p: file_digest(p) for p in clip_paths}
        unreadable = sorted(p for p, d in digests.items() if d is None)
        meta = dict(metadata or {})
        entry = {
            "session_id": session_id,
            "source": source,
            "clip_ids": [os.path.basename(p) for p in clip_paths],
            "clip_paths": list(clip_paths),
            "file_digests": digests,
            "unreadable_files": unreadable,
            "metadata": meta,
            "metadata_digest": digest(meta),
            "registration_timestamp": registration_timestamp or time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "declared_badminton_status": declared_badminton_status,
            "declared_by": "OPERATOR",
            "provenance_status": provenance_status,
            "selection_history": list(selection_history),
            "evaluation_role": evaluation_role,
            "frozen_eligible": provenance_status not in FROZEN_INELIGIBLE,
            "frozen_ineligible_reason": (
                None if provenance_status not in FROZEN_INELIGIBLE
                else f"provenance_status is {provenance_status}"),
            "prev_chain": self._chain,
        }
        entry["entry_digest"] = digest({k: v for k, v in entry.items()
                                        if k != "entry_digest"})
        self._chain = entry["entry_digest"]
        self.entries.append(entry)
        self._log.append(entry)
        self.mutations.append({"op": "REGISTER", "session_id": session_id,
                               "role": evaluation_role, "chain": self._chain})
        return entry

    # ---------------------------------------------------------------- role changes
    def assign_role(self, session_id: str, role: str, reason: str,
                    authority: str) -> Dict[str, Any]:
        """
        Change a session's evaluation role, logged with a reason and a named authority.

        Assigning FROZEN to an ineligible session is refused outright rather than logged
        as a warning: the frozen split is the one place where a bad entry cannot be
        undone by noticing it later.
        """
        entry = self.get(session_id)
        if role not in ROLES:
            raise RegistryError(f"unknown role {role!r}")
        if not reason or not authority:
            raise RegistryError("a role change requires both a reason and an authority")
        if role == FROZEN and not entry["frozen_eligible"]:
            raise RegistryError(
                f"refusing to move {session_id!r} to FROZEN: "
                f"{entry['frozen_ineligible_reason']}. Selection-contaminated or "
                f"post-inspection footage cannot be a held-out test set.")
        current = self.role_of(session_id)
        if current == FROZEN and role != FROZEN:
            raise RegistryError(
                f"{session_id!r} is FROZEN and cannot be moved to {role}. Moving footage "
                f"out of the frozen split after the fact is how a disappointing result "
                f"becomes a development set.")
        mut = {"op": "ASSIGN_ROLE", "session_id": session_id, "from": current,
               "to": role, "reason": reason, "authority": authority,
               "prev_chain": self._chain}
        mut["entry_digest"] = digest({k: v for k, v in mut.items()
                                      if k != "entry_digest"})
        self._chain = mut["entry_digest"]
        self.mutations.append(mut)
        self._log.append(mut)
        return mut

    def mark_inspected(self, session_id: str, what: str) -> Dict[str, Any]:
        """Record that the pipeline has now run on this session."""
        self.get(session_id)
        mut = {"op": "MARK_INSPECTED", "session_id": session_id, "what": what,
               "prev_chain": self._chain}
        mut["entry_digest"] = digest({k: v for k, v in mut.items()
                                      if k != "entry_digest"})
        self._chain = mut["entry_digest"]
        self.mutations.append(mut)
        self._log.append(mut)
        return mut

    # ---------------------------------------------------------------- reads
    def get(self, session_id: str) -> Dict[str, Any]:
        for e in self.entries:
            if e["session_id"] == session_id:
                return e
        raise RegistryError(f"session {session_id!r} is not registered")

    def role_of(self, session_id: str) -> str:
        """Replay the log. The current role is what the chain says it is."""
        self.get(session_id)
        role = self.get(session_id)["evaluation_role"]
        for m in self.mutations:
            if m.get("op") == "ASSIGN_ROLE" and m["session_id"] == session_id:
                role = m["to"]
        return role

    def inspected(self, session_id: str) -> bool:
        return any(m.get("op") == "MARK_INSPECTED" and m["session_id"] == session_id
                   for m in self.mutations)

    def verify_chain(self) -> Dict[str, Any]:
        """
        Recompute every digest along the SINGLE chain, in the order things happened.

        Registrations and mutations interleave - a session is registered, marked
        inspected, then another is registered - and they share one chain. An earlier
        version walked entries and mutations as two separate sequences and declared the
        whole registry broken. That is the failure a chain check must not have: an
        integrity alarm that fires on correct data teaches people to ignore it.
        """
        prev, broken = "genesis", []
        for item in self._ordered_log():
            label = {"session_id": item.get("session_id"), "op": item.get("op", "REGISTER")}
            if item.get("prev_chain") != prev:
                broken.append({**label, "reason": "chain mismatch"})
            recomputed = digest({k: v for k, v in item.items() if k != "entry_digest"})
            if recomputed != item["entry_digest"]:
                broken.append({**label, "reason": "digest mismatch"})
            prev = item["entry_digest"]
        return {"intact": not broken, "broken": broken, "head": prev,
                "entries": len(self.entries), "mutations": len(self.mutations),
                "chain_length": len(self._ordered_log())}

    def _ordered_log(self) -> List[Dict[str, Any]]:
        """Everything carrying a digest, in append order. One chain, not two."""
        return [x for x in self._log if "entry_digest" in x]

    # ---------------------------------------------------------------- independence
    def independent_sessions(self, require_badminton: bool = True,
                             require_frozen_eligible: bool = False) -> List[str]:
        """
        Sessions that count towards the independence requirement.

        A session counts once. Clips do not count, and neither does a session's size: a
        15 GB recording of one afternoon is one session, exactly like a 3 MB phone clip.
        """
        out = []
        for e in self.entries:
            if require_badminton and e["declared_badminton_status"] != DECLARED_BADMINTON:
                continue
            if require_frozen_eligible and not e["frozen_eligible"]:
                continue
            out.append(e["session_id"])
        return sorted(out)

    def summary(self) -> Dict[str, Any]:
        badminton = self.independent_sessions()
        eligible = self.independent_sessions(require_frozen_eligible=True)
        return {
            "registry_version": REGISTRY_VERSION,
            "sessions_registered": len(self.entries),
            "clips_registered": sum(len(e["clip_ids"]) for e in self.entries),
            "badminton_sessions": badminton,
            "badminton_session_count": len(badminton),
            "frozen_eligible_sessions": eligible,
            "frozen_eligible_count": len(eligible),
            "roles": {e["session_id"]: self.role_of(e["session_id"])
                      for e in self.entries},
            "chain": self.verify_chain(),
            "clip_vs_session_note":
                "clips_registered is deliberately not an independence count. Clips cut "
                "from one recording share venue, lighting, players and camera; counting "
                "them as independent samples is the easiest way to make an evaluation "
                "look stronger than the footage supports.",
        }


def independence_check(registry: SessionRegistry, minimum: int,
                       require_frozen_eligible: bool = True) -> Dict[str, Any]:
    """
    Does the corpus meet the declared minimum number of independent sessions?

    Returns a verdict, never a raise, because "not yet" is an ordinary state of a corpus
    under construction and the caller needs the detail to report a blocker.
    """
    eligible = registry.independent_sessions(require_frozen_eligible=require_frozen_eligible)
    allb = registry.independent_sessions()
    ok = len(eligible) >= int(minimum)
    return {
        "minimum_required": int(minimum),
        "badminton_sessions": len(allb),
        "frozen_eligible_sessions": len(eligible),
        "eligible_session_ids": eligible,
        "met": ok,
        "verdict": "MET" if ok else "NOT_MET",
        "blocker": None if ok else (
            f"{len(eligible)} frozen-eligible independent badminton session(s) registered, "
            f"{minimum} required. Contaminated or post-inspection footage does not count "
            f"towards this total however much of it there is."),
    }
