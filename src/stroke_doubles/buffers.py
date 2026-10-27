"""
Bounded per-player evidence buffers for live (streaming) use: `four_player_buffers/1`.

The batch path (DoublesStrokePipeline.predict_events) reads a whole stored video. A live
consumer sees one frame at a time; this keeps, for at most FOUR tracked players, only the last
`max_frames` of each player's OWN rows - memory follows the window, not the video.

SLOTS A-D ARE BUFFER POSITIONS, NOT PEOPLE
    A tracker id gets the first free slot when first seen (A, then B, ...). The slot is the
    track's for as long as the track lives; it is never re-pointed at another id. A track not
    seen for more than `stale_frames` is RETIRED: its buffer is emptied and its slot freed, so a
    later track that takes the slot starts EMPTY - an old player's observations can never flow
    into a new id (stale-track contamination). Which PERSON a track is remains the identity
    layer's answer (`event_identity(track_id, frame)`); nothing here claims it.

REFUSED, AND COUNTED
    a fifth simultaneous track (OVER_CAPACITY: never evicts an active one), a duplicated track
    id inside one frame (both rows dropped for that frame), an out-of-order or repeated frame,
    a row without an integer track id.
"""
from __future__ import annotations

import collections
from typing import Any, Deque, Dict, List, Optional, Tuple

VERSION = "four_player_buffers/1"
SLOTS = ("A", "B", "C", "D")


class FourPlayerBuffers:
    def __init__(self, max_frames: int = 90, stale_frames: int = 30):
        if not (isinstance(max_frames, int) and max_frames > 0 and isinstance(stale_frames, int)
                and stale_frames >= 0):
            raise ValueError("max_frames > 0 and stale_frames >= 0 are required")
        self.max_frames, self.stale_frames = max_frames, stale_frames
        self._slot_of: Dict[int, str] = {}
        self._rows: Dict[int, Deque[Tuple[int, Optional[float], dict]]] = {}
        self._last_seen: Dict[int, int] = {}
        self.last_frame: Optional[int] = None
        self.counts = collections.Counter()
        self.retired: List[Dict[str, Any]] = []

    # ---- feeding
    def push(self, record: Dict[str, Any]) -> Dict[str, Any]:
        f = record.get("frame_index") if isinstance(record, dict) else None
        if not isinstance(f, int) or isinstance(f, bool):
            self.counts["RECORD_WITHOUT_FRAME"] += 1
            return {"accepted": False, "reason": "RECORD_WITHOUT_FRAME"}
        if self.last_frame is not None and f <= self.last_frame:
            self.counts["OUT_OF_ORDER_OR_REPEATED_FRAME"] += 1
            return {"accepted": False, "reason": "OUT_OF_ORDER_OR_REPEATED_FRAME"}
        self.last_frame = f
        t = record.get("timestamp_seconds")
        rows: Dict[int, List[dict]] = collections.defaultdict(list)
        for p in record.get("players") or []:
            tid = p.get("local_track_id") if isinstance(p, dict) else None
            if not isinstance(tid, int) or isinstance(tid, bool):
                self.counts["ROW_WITHOUT_TRACK_ID"] += 1
                continue
            rows[tid].append(p)
        for tid, ps in sorted(rows.items()):
            if len(ps) > 1:
                self.counts["DUPLICATE_TRACK_ID_IN_FRAME"] += 1
                continue
            if tid not in self._slot_of:
                free = [s for s in SLOTS if s not in self._slot_of.values()]
                if not free:
                    self.counts["OVER_CAPACITY"] += 1
                    continue
                self._slot_of[tid] = free[0]
                self._rows[tid] = collections.deque(maxlen=self.max_frames)
            self._rows[tid].append((f, t, ps[0]))
            self._last_seen[tid] = f
        for tid in [k for k, last in self._last_seen.items() if f - last > self.stale_frames]:
            self.retired.append({"track_id": tid, "slot": self._slot_of[tid], "last_frame":
                                 self._last_seen[tid], "retired_at_frame": f})
            del self._slot_of[tid], self._rows[tid], self._last_seen[tid]
        return {"accepted": True, "frame_index": f}

    # ---- reading
    def slot_of(self, track_id: int) -> Optional[str]:
        return self._slot_of.get(track_id)

    def track_of(self, slot: str) -> Optional[int]:
        return next((t for t, s in self._slot_of.items() if s == slot), None)

    def snapshot(self) -> Dict[str, Any]:
        return {"version": VERSION, "last_frame": self.last_frame,
                "slots": {s: (None if self.track_of(s) is None else {
                    "track_id": self.track_of(s),
                    "frames_buffered": len(self._rows[self.track_of(s)]),
                    "last_seen": self._last_seen[self.track_of(s)]}) for s in SLOTS},
                "counts": dict(self.counts), "retired": list(self.retired[-20:])}

    def sequence(self, track_id: int, start: int, end: int) -> Dict[str, Any]:
        """The same result as DoublesStrokePipeline.prepare_player_sequence over the frames this
        buffer still holds - built from this track's OWN rows only."""
        from src.stroke_doubles.pipeline import player_sequence
        by_frame = {f: {"frame_index": f, "timestamp_seconds": t, "players": [row]}
                    for f, t, row in self._rows.get(track_id, ())}
        out = player_sequence(by_frame, track_id, start, end)
        held = [f for f, _, _ in self._rows.get(track_id, ())]
        out["buffer"] = {"slot": self.slot_of(track_id),
                         "oldest_buffered_frame": held[0] if held else None,
                         "request_starts_before_buffer": bool(held) and start < held[0]}
        return out
