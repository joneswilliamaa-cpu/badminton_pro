"""
Video navigation and CANDIDATE contact moments for human inspection. Pure functions: nothing
here writes a record, decodes a frame or decides a hitter or a stroke.

CANDIDATES are moments the software proposes for a person to look at - never labels:
    AI_CONTACT_EVENT                    the contact events already present in the stored AI
                                        outputs (read-only; no model is run here)
    SHUTTLE_DIRECTION_CHANGE_HEURISTIC  an optional, UNVALIDATED rule over the stored AI shuttle
                                        track: frames where the shuttle's horizontal or vertical
                                        direction reverses. No model; its precision and recall
                                        on badminton footage have never been measured
Every candidate is UNCONFIRMED until a person creates an event for it, and an event created
from one starts with hitter and stroke UNRESOLVED (annotation.py). A candidate never carries a
hitter, a player or a stroke.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np

from four_player_annotation import schema as SC

HEURISTIC = "SHUTTLE_DIRECTION_CHANGE_HEURISTIC"
UNCONFIRMED, IMPORTED, NEAR_EVENT = "UNCONFIRMED", "IMPORTED_AS_EVENT", "NEAR_AN_EVENT"
CANDIDATE_FIELDS = ("frame", "source", "source_ref", "interval")
# colours (RGB) of the timeline strip
COL_BG, COL_CAND, COL_EVENT, COL_NOW = (40, 40, 40), (255, 165, 0), (70, 130, 255), (230, 40, 40)


def fmt_time(seconds: Optional[float]) -> str:
    """m:ss.mmm (or '-' when unknown)."""
    if seconds is None:
        return "-"
    ms = int(round(float(seconds) * 1000))
    return "%d:%02d.%03d" % (ms // 60000, (ms // 1000) % 60, ms % 1000)


def neighbours(frame: int, n_frames: int, radius: int, step: int = 1) -> List[int]:
    """Frames around `frame` (radius frames each side, every `step`), clamped to the video."""
    step = max(1, int(step))
    return sorted({max(0, min(n_frames - 1, frame + d))
                   for d in range(-radius, radius + 1, step)} | {frame})


def play_frames(start: int, n_frames: int, count: int) -> List[int]:
    """The frames a playback of `count` frames from `start` shows (never past the end)."""
    return list(range(max(0, start), min(n_frames, max(0, start) + max(0, count))))


def shuttle_turn_candidates(analysis, min_speed_px: float = 2.0, min_gap: int = 8,
                            max_hole: int = 2) -> List[Dict[str, Any]]:
    """The heuristic: a direction reversal of the stored shuttle centre between two
    near-contiguous detections, both moves at least `min_speed_px` per frame; proposals closer
    than `min_gap` frames are merged into the first. Unvalidated; proposes, never decides."""
    pts = {}
    for f, rec in analysis.by_frame.items():
        sh = rec.get("shuttle")
        if sh:
            x1, y1, x2, y2 = sh["bbox"]
            pts[f] = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
    frames = sorted(pts)
    out: List[int] = []
    for a, b, c in zip(frames, frames[1:], frames[2:]):
        if b - a > max_hole or c - b > max_hole:
            continue
        v1 = [(pts[b][i] - pts[a][i]) / (b - a) for i in (0, 1)]
        v2 = [(pts[c][i] - pts[b][i]) / (c - b) for i in (0, 1)]
        turned = any(v1[i] * v2[i] < 0 and abs(v1[i]) >= min_speed_px and
                     abs(v2[i]) >= min_speed_px for i in (0, 1))
        if turned and (not out or b - out[-1] >= min_gap):
            out.append(b)
    return [{"frame": f, "source": HEURISTIC, "source_ref": "heuristic:%d" % f,
             "interval": None} for f in out]


def candidate_rows(candidates: Iterable[Dict[str, Any]], events: Sequence[Dict[str, Any]],
                   time_of, tolerance: int) -> List[Dict[str, Any]]:
    """Each candidate with its time and status. UNCONFIRMED unless a person has made an event
    for it (IMPORTED_AS_EVENT, by its source reference) or one lies within the duplicate
    tolerance (NEAR_AN_EVENT). Only the candidate fields are carried - never a hitter or stroke."""
    by_ref = {}
    for e in events:
        for ref in e.get("source_refs") or []:
            by_ref[ref.get("source_ref")] = e
    active = [e for e in events if e["status"] != SC.REJECTED and not e.get("deleted")]
    rows = []
    for c in sorted(candidates, key=lambda c: (c["frame"], c["source_ref"])):
        row = {k: c.get(k) for k in CANDIDATE_FIELDS}
        row["time_s"] = time_of(c["frame"])
        e = by_ref.get(c["source_ref"])
        near = [x for x in active if abs(x["contact_frame"] - c["frame"]) <= tolerance]
        if e is not None:
            row.update(status=IMPORTED, event_id=e["event_id"], event_status=e["status"])
        elif near:
            row.update(status=NEAR_EVENT, event_id=near[0]["event_id"],
                       event_status=near[0]["status"])
        else:
            row.update(status=UNCONFIRMED, event_id=None, event_status=None)
        rows.append(row)
    return rows


def step_candidate(rows: Sequence[Dict[str, Any]], frame: int, direction: int) -> Optional[int]:
    """The next (direction > 0) or previous candidate frame from `frame`, or None."""
    frames = sorted({r["frame"] for r in rows})
    if direction > 0:
        later = [f for f in frames if f > frame]
        return later[0] if later else None
    earlier = [f for f in frames if f < frame]
    return earlier[-1] if earlier else None


def timeline_image(n_frames: int, current: int, candidate_frames: Iterable[int],
                   event_frames: Iterable[int], width: int = 960, height: int = 28
                   ) -> np.ndarray:
    """An RGB strip: candidates (orange, top half), events (blue, bottom half), the current
    frame (red, full height)."""
    img = np.zeros((height, width, 3), dtype=np.uint8)
    img[:, :] = COL_BG

    def x_of(f: int) -> int:
        return int(round(f / max(1, n_frames - 1) * (width - 1)))

    for f in candidate_frames:
        x = x_of(f)
        img[: height // 2, max(0, x - 1): x + 2] = COL_CAND
    for f in event_frames:
        x = x_of(f)
        img[height // 2:, max(0, x - 1): x + 2] = COL_EVENT
    x = x_of(current)
    img[:, max(0, x - 1): x + 2] = COL_NOW
    return img
