"""
Stroke event windows for BST (`bst_segmentation/1`). BST classifies a CLIP AROUND A HIT; it is
never run on arbitrary sliding windows, and no event boundary is invented.

WHERE A HIT COMES FROM
    The project's existing contact events (`src/stroke_temporal/contact_adapter.contacts_from`),
    never re-detected here. CONTACT_CONFIRMED, CONTACT_CANDIDATE and SERVED_UNVERIFIED events are
    anchors; CANDIDATE_REJECTED gives no stroke; CONTACT_UNVERIFIABLE gives no window (the reason
    is reported). Contact detection is not validated, so every BST result is a CANDIDATE.

THE UPSTREAM WINDOWS, PORTED (ShuttleSet/gen_my_dataset.py, commit fb9b310)
    t = fps // 2 (0.5 s)
    middle_in_a_sec                  [hit - t, hit + t)                       -> seq_len 30
    between_2_hits_with_max_limits   start = previous hit (same rally) else hit - t
                                     end   = next hit + t//2 (same rally) else hit + t
                                     clamped to [hit - 1.5 s, hit + 1.5 s + t//2)  -> seq_len 100
    Upstream knows the rally from the annotation. Contact events here carry no rally id, so a
    neighbouring hit counts only when it is in the SAME camera shot (`shot_id`, never null);
    otherwise the upstream no-neighbour fallback applies. The 1.5 s clamp bounds the effect.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

VERSION = "bst_segmentation/1"
STRATEGIES = ("middle_in_a_sec", "between_2_hits_with_max_limits")
ANCHOR_STATUSES = ("CONTACT_CONFIRMED", "CONTACT_CANDIDATE", "SERVED_UNVERIFIED")
NO_STROKE = "CANDIDATE_REJECTED"
NO_WINDOW = "CONTACT_UNVERIFIABLE"


def window(frame: int, fps: float, strategy: str, prev_hit: Optional[int] = None,
           next_hit: Optional[int] = None) -> Dict[str, int]:
    """[start, end) frame window for one hit, exactly as upstream cuts its clips."""
    if strategy not in STRATEGIES:
        raise ValueError("unknown segmentation strategy %r" % strategy)
    if not (isinstance(frame, int) and not isinstance(frame, bool)) or not fps or fps <= 0:
        raise ValueError("a window needs an integer hit frame and a positive fps")
    t = int(fps // 2)
    if strategy == "middle_in_a_sec":
        return {"start": frame - t, "end": frame + t}
    limit = int(fps * 3 // 2)
    eps = t // 2
    start = prev_hit if prev_hit is not None else frame - t
    end = next_hit + eps if next_hit is not None else frame + t
    start = max(start, frame - limit)
    end = min(end, frame + limit + eps)
    return {"start": start, "end": end}


def plan(contacts: Sequence[Dict[str, Any]], fps: float, strategy: str) -> Dict[str, Any]:
    """One window per anchor contact, plus every contact that got none and why."""
    anchors = sorted((c for c in contacts if c.get("status") in ANCHOR_STATUSES
                      and isinstance(c.get("frame_index"), int)),
                     key=lambda c: c["frame_index"])
    skipped = []
    for c in contacts:
        st = c.get("status")
        if st == NO_STROKE:
            skipped.append({"event_id": c.get("event_id"), "frame_index": c.get("frame_index"),
                            "reason": "CONTACT_REJECTED_NO_STROKE"})
        elif st == NO_WINDOW:
            skipped.append({"event_id": c.get("event_id"), "frame_index": c.get("frame_index"),
                            "reason": "CONTACT_UNVERIFIABLE_NO_WINDOW"})
        elif st not in ANCHOR_STATUSES or not isinstance(c.get("frame_index"), int):
            skipped.append({"event_id": c.get("event_id"), "frame_index": c.get("frame_index"),
                            "reason": "NOT_A_CONTACT_ANCHOR"})
    out: List[Dict[str, Any]] = []
    for i, c in enumerate(anchors):
        f, shot = c["frame_index"], c.get("shot_id")

        def same(o):
            return o is not None and shot is not None and o.get("shot_id") == shot
        prev = anchors[i - 1] if i > 0 and same(anchors[i - 1]) else None
        nxt = anchors[i + 1] if i + 1 < len(anchors) and same(anchors[i + 1]) else None
        w = window(f, fps, strategy, prev and prev["frame_index"], nxt and nxt["frame_index"])
        out.append({**w, "event_id": c.get("event_id"), "frame_index": f,
                    "contact_status": c.get("status"), "shot_id": shot,
                    "time": c.get("time"), "neighbours_used": [x for x, o in
                                                               (("previous", prev), ("next", nxt))
                                                               if o is not None]})
    return {"version": VERSION, "strategy": strategy, "windows": out, "skipped": skipped}
