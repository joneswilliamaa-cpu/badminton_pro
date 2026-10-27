"""
Structured logs and counters of the hybrid identity layer (policy v4).

One JSON object per line on the `identity.hybrid` logger, and process-local counters
(`snapshot()`), for: resolutions (state counts, crossing outcomes, verdicts applied / not
applied, the crossing model's status), questions, answers, corrections, and provider / model
failures. Personal data is kept out on purpose: a user is an 8-hex hash of the user id, never a
name or token; no frames, crops or embeddings are logged.
"""
from __future__ import annotations

import collections
import hashlib
import json
import logging
import threading
from typing import Any, Dict, Optional

LOG = logging.getLogger("identity.hybrid")
_LOCK = threading.Lock()
_COUNTS: collections.Counter = collections.Counter()


def anon(user_id: Optional[str]) -> Optional[str]:
    if user_id is None:
        return None
    return hashlib.sha256(("hybrid-user:" + str(user_id)).encode()).hexdigest()[:8]


def count(name: str, n: int = 1) -> None:
    with _LOCK:
        _COUNTS[name] += n


def snapshot() -> Dict[str, int]:
    with _LOCK:
        return dict(_COUNTS)


def emit(event: str, level: int = logging.INFO, **fields: Any) -> Dict[str, Any]:
    rec = {"event": event, **fields}
    count(f"event.{event}")
    try:
        LOG.log(level, json.dumps(rec, sort_keys=True, default=str))
    except Exception:            # logging must never break identity
        pass
    return rec


def resolution_summary(hyb: Dict[str, Any]) -> Dict[str, Any]:
    evs = hyb.get("crossing_events") or []
    out = collections.Counter(e.get("outcome") for e in evs)
    src = collections.Counter(e.get("outcome_source") for e in evs)
    return {"video_id": hyb.get("video_id"), "resolver_version": hyb.get("resolver_version"),
            "states": hyb.get("state_counts"),
            "crossing_events": len(evs), "crossing_outcomes": dict(out),
            "crossing_outcome_sources": dict(src),
            "crossing_model": (hyb.get("crossing_model") or {}).get("status"),
            "verdicts_applied": len((hyb.get("verdicts") or {}).get("applied") or {}),
            "verdicts_not_applied": len((hyb.get("verdicts") or {}).get("not_applied") or []),
            "statements_not_applied": len((hyb.get("user") or {}).get(
                "statements_not_applied") or [])}


def log_resolution(hyb: Dict[str, Any], user_id: Optional[str] = None,
                   where: str = "service") -> Dict[str, Any]:
    s = resolution_summary(hyb)
    st = (hyb.get("crossing_model") or {}).get("status")
    if st == "INVALID":
        emit("crossing_model_invalid", logging.WARNING, video_id=s["video_id"],
             why=(hyb.get("crossing_model") or {}).get("why"))
    unresolved = s["crossing_outcomes"].get("UNRESOLVED", 0) + \
        s["crossing_outcomes"].get("NEEDS_USER_CONFIRMATION", 0)
    count("crossings.unresolved", unresolved)
    return emit("resolution", user=anon(user_id), where=where, **s)
