"""
Trial-only frame source on the authoritative timebase (`video_timebase/1`).

WHAT IT REPLACES, AND WHERE
    The production pipeline reads frames through `src.components.video_reader.VideoReader`:
    an OpenCV `CAP_PROP_POS_FRAMES` seek to `int(start_sec x fps)`, then `index / fps` as the
    timestamp. On the five gap-carrying FineBadminton videos that seek lands 1-4 frames off
    and `index / fps` drifts by up to 0.70 s (`reports/VIDEO_TIMESTAMP_VALIDATION.md`).

    `PtsFrameReader` has the same interface, so the UNCHANGED pipeline can run on it - but only
    inside `use_pts_reader(...)`, which swaps the name `src.unified_pipeline.VideoReader` for
    the duration of one trial run in one process and restores it on exit. No production file
    is edited and no production default changes.

THE GUARANTEES
    interval     `interval_to_indices` returns exactly the frames whose presentation time lies
                 in [start_s, end_s]. A boundary inside a timestamp gap, or outside the video,
                 is REFUSED (never snapped silently); `gap_policy="inside"` snaps inward and the
                 result says so.
    index        0-based presentation order; each decoded frame's pts is checked against the
                 frame table and its index assigned FROM the table, never counted.
    time         the frame's presentation time; never `index / nominal fps`.
    contiguity   a frame the decoder failed to produce between two it did produce is recorded
                 as missing, and `strict=True` (the default) raises on it.
"""
from __future__ import annotations

import contextlib
import math
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src.contact_events import timebase as TB

READER_VERSION = "pts_frame_reader/1"


class TrialReaderError(TB.TimebaseError):
    pass


def modal_interval_s(table: TB.FrameTable) -> float:
    times = table.times
    deltas = sorted(round(b - a, 9) for a, b in zip(times, times[1:]))
    if not deltas:
        raise TrialReaderError("a single-frame table has no interval")
    import collections
    return collections.Counter(deltas).most_common(1)[0][0]


def interval_to_indices(table: TB.FrameTable, start_s: float, end_s: float,
                        gap_policy: str = "refuse") -> Dict[str, Any]:
    """The frames whose presentation time lies in [start_s, end_s], with the evidence."""
    if gap_policy not in ("refuse", "inside"):
        raise TrialReaderError(f"gap_policy {gap_policy!r} not in ('refuse', 'inside')")
    if not (math.isfinite(start_s) and math.isfinite(end_s)) or end_s < start_s:
        raise TrialReaderError(f"invalid interval [{start_s}, {end_s}]")
    times = table.times
    half = modal_interval_s(table) / 2.0
    duration = times[-1]
    if start_s < -half or end_s > duration + half:
        raise TrialReaderError(f"interval [{start_s:.6f}, {end_s:.6f}] s lies outside the "
                               f"video (0 .. {duration:.6f} s)")
    notes = []
    for name, t in (("start", start_s), ("end", end_s)):
        try:
            table.time_to_index(min(max(t, 0.0), duration))
        except TB.TimebaseError:
            if gap_policy == "refuse":
                raise TrialReaderError(f"the requested {name} {t:.6f} s falls inside a "
                                       f"timestamp gap; refused (gap_policy='inside' snaps "
                                       f"inward and records it)")
            notes.append(f"{name} {t:.6f} s inside a gap: snapped inward")
    eps = 1e-9
    idx = [i for i, t in enumerate(times) if start_s - eps <= t <= end_s + eps]
    if not idx:
        raise TrialReaderError(f"no frame has a presentation time in [{start_s}, {end_s}]")
    first, last = idx[0], idx[-1]
    gaps = [i for i in range(first + 1, last + 1) if times[i] - times[i - 1] > 1.5 * 2 * half]
    return {"first_index": first, "last_index": last, "frames": last - first + 1,
            "requested_s": [start_s, end_s],
            "realised_s": [round(times[first], 6), round(times[last], 6)],
            "gaps_inside": [{"before_index": i, "gap_s": round(times[i] - times[i - 1], 6)}
                            for i in gaps],
            "notes": notes, "gap_policy": gap_policy}


class PtsFrameReader:
    """Drop-in for `VideoReader` over [first_index, last_index], decoded and indexed by pts."""

    def __init__(self, path: str, first_index: int, last_index: int,
                 table: Optional[TB.FrameTable] = None, strict: bool = True):
        import av
        self.path = path
        self.table = table or TB.frame_table(path)
        n = len(self.table)
        if not (0 <= first_index <= last_index < n):
            raise TrialReaderError(f"frames [{first_index}, {last_index}] outside 0..{n - 1}")
        self.first_index, self.last_index = int(first_index), int(last_index)
        self.strict = bool(strict)
        c = av.open(path)
        try:
            s = c.streams.video[0]
            self.width = int(s.codec_context.width)
            self.height = int(s.codec_context.height)
        finally:
            c.close()
        self.fps = 1.0 / modal_interval_s(self.table)
        self.stride = 1
        self._index_of = {p: i for i, p in enumerate(self.table.pts)}
        self.verification = {"decoded": 0, "yielded": 0, "pts_not_in_table": 0,
                             "missing_indices": [], "seek_backoffs": 0}

    @property
    def effective_fps(self) -> float:
        return self.fps

    @property
    def total_frames(self) -> int:
        return len(self.table)

    def _frames(self) -> Iterator[Tuple[int, Any]]:
        import av
        tb = float(self.table.time_base)
        target = self.table.pts[self.first_index]
        for back_s in (0.0, 1.0, 4.0, 16.0, None):
            c = av.open(self.path)
            try:
                s = c.streams.video[0]
                if back_s is not None:
                    at = max(self.table.pts[0], int(target - back_s / tb))
                    c.seek(int(at), stream=s, backward=True, any_frame=False)
                expect = self.first_index
                started = False
                for frame in c.decode(s):
                    if frame.pts is None:
                        continue
                    self.verification["decoded"] += 1
                    i = self._index_of.get(frame.pts)
                    if i is None:
                        self.verification["pts_not_in_table"] += 1
                        if self.strict:
                            raise TrialReaderError(f"decoded pts {frame.pts} is not in the "
                                                   "frame table")
                        continue
                    if i < self.first_index:
                        continue
                    if not started:
                        if i != self.first_index:
                            break           # the seek landed after the first frame: back off
                        started = True
                    if i > self.last_index:
                        return
                    if i != expect:
                        missing = list(range(expect, i))
                        self.verification["missing_indices"] += missing
                        if self.strict:
                            raise TrialReaderError(f"decoder skipped frames {missing[:5]}")
                    expect = i + 1
                    yield i, frame.to_ndarray(format="bgr24")
                if started:
                    return
            finally:
                c.close()
            self.verification["seek_backoffs"] += 1
        raise TrialReaderError(f"frame {self.first_index} was never decoded")

    def __iter__(self):
        from src.components.video_reader import Frame
        for i, img in self._frames():
            self.verification["yielded"] += 1
            yield Frame(index=i, timestamp=self.table.index_to_time(i), image=img)

    def chunks(self, size: int):
        buf = []
        for f in self:
            buf.append(f)
            if len(buf) >= size:
                yield buf
                buf = []
        if buf:
            yield buf

    def release(self):
        return None

    def meta(self) -> Dict[str, Any]:
        return {"video": self.path, "reader": READER_VERSION, "fps": round(self.fps, 6),
                "effective_fps": round(self.fps, 6), "width": self.width,
                "height": self.height, "total_frames_in_video": len(self.table),
                "first_index": self.first_index, "last_index": self.last_index,
                "stride": 1, "frames_processed": self.verification["yielded"],
                "verification": dict(self.verification)}


@contextlib.contextmanager
def use_pts_reader(path: str, first_index: int, last_index: int,
                   table: Optional[TB.FrameTable] = None, strict: bool = True):
    """
    Within this block, `src.unified_pipeline.VideoReader(...)` returns a PtsFrameReader for
    [first_index, last_index] of `path` (the pipeline's start_sec / seconds are ignored).
    The original name is restored on exit, even on error.
    """
    import src.unified_pipeline as UP
    original = UP.VideoReader
    made: List[PtsFrameReader] = []

    def factory(video, start_sec=0.0, seconds=0.0, stride=1):
        if video != path:
            raise TrialReaderError(f"the trial reader was opened for {path!r}, not {video!r}")
        r = PtsFrameReader(path, first_index, last_index, table, strict)
        made.append(r)
        return r

    UP.VideoReader = factory
    try:
        yield made
    finally:
        UP.VideoReader = original
