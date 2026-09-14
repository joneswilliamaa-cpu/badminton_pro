"""
Appearance-descriptor matching, with the one claim it may never make.

THE DESCRIPTOR IS NOT A RE-IDENTIFICATION MODEL
    It is a 432-dimensional HSV colour-structure histogram. Two tracks with similar
    vectors were wearing similar colours in similar proportions. That is all it means.

    So similarity is offered for exploration and candidate retrieval WITHIN one video,
    every result is labelled SIMILARITY_NOT_IDENTITY, and `merge_across_videos` raises
    rather than returning a poor answer.
"""
from __future__ import annotations

import math
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.identity_mapping import track_identity_models as TIM  # noqa: E402

SIMILARITY_NOT_IDENTITY = "SIMILARITY_NOT_IDENTITY"
CROSS_VIDEO_MERGE_REFUSED = "CROSS_VIDEO_MERGE_REFUSED"


class IdentityClaimRefused(RuntimeError):
    """Raised when a caller asks the descriptor to assert two tracks are one person."""


def cosine(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    if not a or not b or len(a) != len(b):
        return None
    dot = sum(float(x) * float(y) for x, y in zip(a, b))
    na = math.sqrt(sum(float(x) * float(x) for x in a))
    nb = math.sqrt(sum(float(y) * float(y) for y in b))
    if na == 0.0 or nb == 0.0:
        return None
    return round(dot / (na * nb), 6)


def similarity(record_a: Dict[str, Any], record_b: Dict[str, Any]) -> Dict[str, Any]:
    """
    Colour-structure similarity between two tracks IN THE SAME VIDEO.

    The result carries what it is not, in the same dictionary as the number, so a caller
    reading `score` cannot avoid also having been told it is not identity.
    """
    from streamlit_app.services.identity_mapping import identity_scope as SCOPE
    video_a = SCOPE.record_video_id(record_a)
    video_b = SCOPE.record_video_id(record_b)
    if video_a != video_b:
        raise IdentityClaimRefused(
            f"{CROSS_VIDEO_MERGE_REFUSED}: {video_a!r} and {video_b!r} are different "
            f"videos. A colour-structure descriptor cannot establish that two tracks in "
            f"different footage are the same person, and this system does not claim it.")

    return {
        "score": cosine(record_a.get("appearance_vector") or [],
                        record_b.get("appearance_vector") or []),
        "means": SIMILARITY_NOT_IDENTITY,
        "kind": TIM.DESCRIPTOR_KIND,
        "allowed_uses": list(TIM.DESCRIPTOR_ALLOWED),
        "prohibited_uses": list(TIM.DESCRIPTOR_PROHIBITED),
        "note": TIM.DESCRIPTOR_NOTE,
        "same_person": None,
        "same_person_note": "not determinable from this descriptor, and not claimed.",
    }


def merge_across_videos(*_args, **_kwargs):
    """Always raises. The refusal is a callable fact, not a convention in a comment."""
    raise IdentityClaimRefused(
        f"{CROSS_VIDEO_MERGE_REFUSED}: tracks are never merged across videos on "
        f"appearance similarity. {TIM.DESCRIPTOR_NOTE}")


def rank_similar(target: Dict[str, Any], others: Sequence[Dict[str, Any]],
                 limit: int = 5) -> Dict[str, Any]:
    """Visually similar tracks within one video, ordered, and labelled as not identity."""
    scored: List[Dict[str, Any]] = []
    for other in others:
        if other is target:
            continue
        try:
            result = similarity(target, other)
        except IdentityClaimRefused:
            continue
        if result["score"] is None:
            continue
        scored.append({"track_id": other.get("track_id"),
                       "scoped_track_id": other.get("scoped_track_id"),
                       "score": result["score"]})
    scored.sort(key=lambda s: (-s["score"], str(s["scoped_track_id"])))
    return {"candidates": scored[:limit], "means": SIMILARITY_NOT_IDENTITY,
            "note": TIM.DESCRIPTOR_NOTE,
            "ranking_note": ("ordered by colour-structure similarity for exploration. "
                             "This is not a ranking of who is more likely to be the "
                             "same person.")}
