"""
Frame access for a video the rights gate has cleared - and for no other.

Timing and decoding are the project's own (`src/contact_events/timebase.py`): the container's
presentation timestamps give frame index <-> time, and a frame is decoded by pts equality after a
keyframe seek, so a seek can never land on the wrong frame (OpenCV seeking can). One
process-wide lock serialises decoding: a long-running FFmpeg decoder in this project has aborted
on frame threading before. Nothing is written; the file is opened read-only.
"""
from __future__ import annotations

import collections
import os
import threading
from typing import Any, Dict, Optional

from four_player_annotation import rights as R

DECODE_LOCK = threading.Lock()


class AccessRefused(PermissionError):
    pass


class Video:
    def __init__(self, path: str, gate: Dict[str, Any], cache_size: int = 48):
        if not isinstance(gate, dict) or gate.get("verdict") != R.PASS or \
                "annotation" not in (gate.get("uses") or []):
            raise AccessRefused("the rights gate has not cleared this video for annotation: %s"
                                % ", ".join((gate or {}).get("reasons") or ["NO_GATE_RESULT"]))
        # re-read every byte before the first frame is decoded: the cached hash would miss bytes
        # changed in place with their size and modification time restored
        sha = R.fingerprint(path, fresh=True)
        if sha != gate.get("sha256"):
            raise AccessRefused("the file's bytes are not the bytes the gate cleared")
        from src.contact_events import timebase as TB
        self.path = path
        self.sha256 = sha
        with DECODE_LOCK:
            self.probe = TB.probe(path)
            self.table = TB.frame_table(path)
        self._tb = TB
        self._cache: "collections.OrderedDict[int, Any]" = collections.OrderedDict()
        self._cache_size = max(4, int(cache_size))
        times = self.table.times
        deltas = [b - a for a, b in zip(times, times[1:])]
        modal = collections.Counter(round(d, 6) for d in deltas).most_common(1)[0][0] \
            if deltas else None
        self.meta = {
            "frame_count": len(self.table),
            "fps": round(1.0 / modal, 4) if modal else None,
            "duration_s": round(times[-1] + (modal or 0.0), 4) if times else None,
            "width": self.probe.get("width"), "height": self.probe.get("height"),
            "timing_class": self.probe.get("timing_class"),
            "codec": self.probe.get("codec"), "container": self.probe.get("container"),
            "declared_frames": self.probe.get("declared_frames"),
            "fingerprint_method": "sha256_of_file_bytes/1", "sha256": sha,
        }

    @property
    def frame_count(self) -> int:
        return len(self.table)

    def time_of(self, index: int) -> float:
        return round(self.table.index_to_time(int(index)), 6)

    def index_of(self, seconds: float) -> int:
        return self.table.time_to_index(float(seconds))

    def frame(self, index: int):
        """BGR image of frame `index` (0-based, container order)."""
        i = int(index)
        if not 0 <= i < self.frame_count:
            raise IndexError("frame %d outside 0..%d" % (i, self.frame_count - 1))
        if i in self._cache:
            self._cache.move_to_end(i)
            return self._cache[i]
        with DECODE_LOCK:
            img = self._tb.exact_frame(self.path, i, self.table)
        self._cache[i] = img
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return img


def file_facts(path: str) -> Dict[str, Any]:
    """Size and modification time only - safe for any file, cleared or not."""
    st = os.stat(path)
    return {"bytes": st.st_size, "modified_ns": st.st_mtime_ns}
