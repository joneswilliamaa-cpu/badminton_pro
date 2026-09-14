"""
Cache identity for the interactive dashboard.

WHAT THE CACHE IS FOR
    Changing a player in a selectbox, switching a tab, or opening an evidence drawer must
    never re-run CV inference. Those interactions read artefacts that already exist on
    disk. Only a genuinely different run should produce a different answer.

WHAT THE KEY MUST CONTAIN
    video_digest, pipeline_version, config_digest, model_digest. If any input that could
    change the answer is missing from the key, the cache serves a stale result that looks
    exactly like a fresh one - which is worse than not caching, because nothing on screen
    indicates it happened.

AN ABSENT COMPONENT IS RECORDED AS ABSENT, NOT SKIPPED
    When a digest cannot be determined, the key carries the literal "UNKNOWN:<name>"
    rather than dropping the field. Two runs that differ only in an unknowable component
    then still collide - but visibly, and `key_completeness()` reports which parts are
    unknown so a caller can decide not to trust the cache at all.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "cache_service/1"

# The interactions that must never invalidate the cache. Listed so the test can assert
# the list rather than trusting a comment.
INTERACTION_ONLY = ("player", "chart_metric", "tab", "evidence_panel", "view",
                    "time_range", "highlight")

_DIGEST_RE = re.compile(r"([0-9a-f]{16,64})")


def video_digest(analysis: Optional[Dict[str, Any]]) -> str:
    """
    The content digest of the analysed video.

    Taken from the stored upload's filename, which pipeline_service names by SHA-256 of
    the bytes. The display name is never used: two uploads of the same footage under
    different names are the same video, and the same name over different bytes is not.
    """
    if not analysis:
        return "UNKNOWN:video_digest"
    for source in (analysis.get("video"), analysis.get("jsonl"),
                   analysis.get("session_id")):
        m = _DIGEST_RE.search(str(source or ""))
        if m:
            return m.group(1)
    for p in analysis.get("players") or []:
        pid = str(p.get("analytics_player_id") or "")
        if ":" in pid:
            m = _DIGEST_RE.search(pid.split(":", 1)[0])
            if m:
                return m.group(1)
    return "UNKNOWN:video_digest"


def pipeline_version() -> str:
    try:
        from src import experimental_full_stack as EFS
        v = getattr(EFS, "PIPELINE_VERSION", None)
        if v:
            return str(v)
        return "components:%d" % len(getattr(EFS, "PRODUCTION_COMPONENTS", ()) or ())
    except Exception:                                                     # noqa: BLE001
        return "UNKNOWN:pipeline_version"


def config_digest() -> str:
    """
    A digest of the configuration ON DISK, read rather than built.

    The dashboard is forbidden from calling the config builder: building a production
    config is an action, and a read-only view must not be able to take one even
    incidentally. Hashing the file gives the same invalidation behaviour with no
    capability attached.
    """
    import glob as _glob
    paths = sorted(_glob.glob(os.path.join(ROOT, "configs", "*.yaml"))
                   + _glob.glob(os.path.join(ROOT, "configs", "*.yml")))
    if not paths:
        return "UNKNOWN:config_digest"
    h = hashlib.sha256()
    for path in paths:
        # The name goes in too: deleting a config changes behaviour, and hashing only
        # contents would leave the digest unchanged when a file disappears.
        h.update(os.path.basename(path).encode("utf-8"))
        try:
            with open(path, "rb") as f:
                h.update(f.read())
        except OSError:
            return "UNKNOWN:config_digest"
    return h.hexdigest()[:16]


def model_digest() -> str:
    try:
        from streamlit_app.services import llm_service as LS
        v = LS.verify_instruct_model()
        return str(v.get("digest") or ("ABSENT:" + str(v.get("state"))))
    except Exception:                                                     # noqa: BLE001
        return "UNKNOWN:model_digest"


def cache_key(analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The four components, the combined key, and what is unknown about it."""
    parts = {
        "video_digest": video_digest(analysis),
        "pipeline_version": pipeline_version(),
        "config_digest": config_digest(),
        "model_digest": model_digest(),
    }
    combined = hashlib.sha256(
        json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()[:24]
    unknown = sorted(k for k, v in parts.items() if str(v).startswith("UNKNOWN:"))
    return {
        "service_version": SERVICE_VERSION,
        "parts": parts,
        "key": combined,
        "unknown_components": unknown,
        "complete": not unknown,
        "trustworthy": not unknown,
        "rule": ("a cache key missing an input that can change the answer serves a stale "
                 "result indistinguishable from a fresh one. Unknown parts are recorded "
                 "as UNKNOWN rather than dropped."),
    }


def key_completeness(analysis: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    k = cache_key(analysis)
    return {"complete": k["complete"], "unknown": k["unknown_components"],
            "key": k["key"]}


def invalidates(change: str) -> bool:
    """
    Whether a named change should invalidate cached analytics.

    Every UI interaction returns False. Only the four key components return True, which is
    what makes "changing the player selector must not re-run inference" a testable claim
    rather than a promise.
    """
    name = str(change or "").strip().lower()
    if name in INTERACTION_ONLY:
        return False
    return name in ("video_digest", "pipeline_version", "config_digest", "model_digest",
                    "video", "config", "model", "pipeline")
