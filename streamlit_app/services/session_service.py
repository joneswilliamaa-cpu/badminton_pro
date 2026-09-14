"""
Session and cache service.

TWO RULES THIS ENFORCES
    1. No video bytes in session state. Streamlit session state lives in memory per user;
       a 300 MB upload held there is 300 MB per browser tab. Paths and digests only.

    2. A cache key names everything that could change the answer: the video digest, the
       pipeline version, the config digest and the model digest. A cache keyed on the
       filename alone returns last week's analytics for this week's configuration, and
       nothing on screen would look wrong.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Keys the dashboard is allowed to keep. Anything else is a leak waiting to happen.
SESSION_KEYS = (
    "uploaded_video",       # {path, video_id, display_name, bytes} - never the bytes
    "video_id",
    "video_metadata",
    "analysis_id",
    "analysis",             # the structured pipeline result
    "pipeline_status",
    "selected_player",
    "selected_rally",
    "selected_frame",
    "llm_history",
    "declared_sport",
    "overlays",
)

# Any key holding raw media would defeat rule 1. Checked by a test.
FORBIDDEN_SESSION_VALUE_TYPES = (bytes, bytearray, memoryview)


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


def pipeline_version() -> str:
    try:
        from src.eval import ground_truth_workflow as GT
        return GT.WORKFLOW_VERSION
    except Exception:                                                     # noqa: BLE001
        return "unknown"


def config_digest() -> str:
    """Digest of the shipped configuration the pipeline will actually resolve."""
    try:
        import yaml
        with open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                  encoding="utf-8") as f:
            return digest(yaml.safe_load(f))
    except Exception:                                                     # noqa: BLE001
        return "unknown"


def model_digest() -> str:
    try:
        from streamlit_app.services import llm_service as LS
        v = LS.verify_model()
        return str(v.get("weight_digest") or v.get("state") or "unknown")
    except Exception:                                                     # noqa: BLE001
        return "unknown"


def cache_key(video_id: str, **extra: Any) -> str:
    """
    The only cache key this dashboard uses.

    Every component that could change the result is named. Omitting the config digest is
    the classic failure: the analytics would be cached against the video alone and a
    changed threshold would silently return the old numbers.
    """
    return digest({
        "video_id": video_id,
        "pipeline_version": pipeline_version(),
        "config_digest": config_digest(),
        "model_digest": model_digest(),
        **extra,
    }, 24)


def cache_key_parts(video_id: str, **extra: Any) -> Dict[str, Any]:
    """The same inputs, shown to the user so a cache hit is explainable."""
    return {"video_id": video_id, "pipeline_version": pipeline_version(),
            "config_digest": config_digest(), "model_digest": model_digest(),
            **extra}


# ============================================================ session state
def init(state: Any) -> None:
    for k in SESSION_KEYS:
        state.setdefault(k, [] if k == "llm_history" else None)
    if state.get("overlays") is None:
        state["overlays"] = {"court": True, "players": True, "rackets": True,
                             "shuttle": True, "player_ids": True,
                             "contact_candidates": True, "contact_events": True,
                             "rally_boundaries": True, "shot_labels": True}


def reset(state: Any) -> None:
    """Clear the analysis but keep nothing stale behind. A partial reset is worse than none."""
    for k in SESSION_KEYS:
        state[k] = [] if k == "llm_history" else None
    init(state)


def audit(state: Any) -> Dict[str, Any]:
    """Report anything in session state that should not be there."""
    offenders = []
    for k in list(state.keys()):
        try:
            v = state[k]
        except Exception:                                                 # noqa: BLE001
            continue
        if isinstance(v, FORBIDDEN_SESSION_VALUE_TYPES):
            offenders.append({"key": k, "type": type(v).__name__,
                              "bytes": len(v) if hasattr(v, "__len__") else None})
    return {"offenders": offenders, "clean": not offenders,
            "rule": "session state holds paths and digests, never media bytes"}


def remember_question(state: Any, row: Dict[str, Any], limit: int = 40) -> None:
    hist = list(state.get("llm_history") or [])
    hist.append({k: row.get(k) for k in
                 ("asked", "status", "summary", "latency_s", "player_id")})
    state["llm_history"] = hist[-limit:]
