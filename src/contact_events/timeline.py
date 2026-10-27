"""
One authoritative mapping between decoded frames, presentation timestamps and event times
(`frame_timeline/1`).

Every consumer on the flagged contact path - court shots, tracker warm-up, player evidence, the
shuttle trajectory and contact events - takes its times from ONE Timeline built per video, so
they cannot disagree about when a frame happened. Frame indices and times stay separate fields
everywhere (`frame_index` is an integer position; `t` is seconds from the first frame).

WHERE A TIME COMES FROM (`source`)
    PTS_PYAV          presentation timestamps read from the container with PyAV (packets only, no
                      decode). Exact for every frame of the file.
    INDEX_OVER_FPS    the production records' own `timestamp_seconds` (OpenCV reader: index/fps).
                      A constant-frame-rate ASSUMPTION; on a VFR file it drifts (measured up to
                      0.70 s on FineBadminton 0025).

HOW FAR TO TRUST IT (`reliability`, per frame)
    VERIFIED      PTS, and the records' frame indices are known to be the same frames (the
                  analysis decoded sequentially from frame 0, and the counts agree)
    UNVERIFIED    a usable time whose frame correspondence or constant rate is NOT proven: index/
                  fps without the video, or PTS after a seek (OpenCV seeks land 1-4 frames off)
    UNRELIABLE    no time can be given: the frame is outside the table, or the container's
                  timestamps are ambiguous (duplicate pts)
    Nothing is interpolated across a gap, and no time is manufactured for a frame that has none.

WHAT IS DETECTED
    gaps (an interval > GAP_FACTOR x the median interval), duplicate or non-increasing timestamps,
    a VFR timing class (timebase.timing_stats), a frame-count mismatch between the records and the
    container, a records start after frame 0 (a seek), and the drift of index/fps from PTS.
"""
from __future__ import annotations

import collections
import functools
import os
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.contact_events import timebase as TB

TIMELINE_VERSION = "frame_timeline/1"
SRC_PTS = "PTS_PYAV"
SRC_INDEX = "INDEX_OVER_FPS"
VERIFIED = "VERIFIED"
UNVERIFIED = "UNVERIFIED"
UNRELIABLE = "UNRELIABLE"
MAP_SEQUENTIAL = "VALIDATED_SEQUENTIAL_FROM_FRAME_0"
MAP_READER = "VALIDATED_BY_PTS_READER"      # trial path: every frame verified by its pts
MAP_SEEK = "UNVERIFIED_AFTER_SEEK"
MAP_COUNT = "FRAME_COUNT_MISMATCH"
MAP_NO_VIDEO = "NO_VIDEO_TIMESTAMPS"
GAP_FACTOR = 1.5               # one dropped frame doubles the interval


@functools.lru_cache(maxsize=16)
def _table_cached(path: str, size: int, mtime: float):
    """Frame tables are cached per FILE IDENTITY (path, size, mtime), never across videos."""
    return TB.frame_table(path)


def _table(path: str):
    st = os.stat(path)
    return _table_cached(path, st.st_size, st.st_mtime)


def _gaps(times: Sequence[float]) -> Tuple[List[Dict[str, Any]], int, Optional[float]]:
    deltas = [b - a for a, b in zip(times, times[1:])]
    pos = [d for d in deltas if d > 0]
    med = statistics.median(pos) if pos else None
    gaps, bad = [], 0
    for i, d in enumerate(deltas):
        if d <= 0:
            bad += 1
        elif med and d > GAP_FACTOR * med:
            gaps.append({"before_index": i + 1, "gap_s": round(d, 6)})
    return gaps, bad, med


class Timeline:
    def __init__(self, doc: Dict[str, Any], pts_times: Optional[List[float]],
                 record_times: Dict[int, float]):
        self.doc = doc
        self._pts = pts_times
        self._rec = record_times

    @property
    def source(self) -> str:
        return self.doc["source"]

    def time_of(self, frame: Any) -> Dict[str, Any]:
        """{"frame_index", "t", "source", "reliability", "flags"}. `t` None when none exists."""
        if not isinstance(frame, int) or isinstance(frame, bool):
            return {"frame_index": frame, "t": None, "source": None,
                    "reliability": UNRELIABLE, "flags": ["NOT_A_FRAME_INDEX"]}
        flags = []
        if self._pts is not None:
            if 0 <= frame < len(self._pts):
                rel = VERIFIED if self.doc["mapping"] in (MAP_SEQUENTIAL, MAP_READER)                     else UNVERIFIED
                if rel == UNVERIFIED:
                    flags.append(self.doc["mapping"])
                return {"frame_index": frame, "t": round(self._pts[frame], 6),
                        "source": SRC_PTS, "reliability": rel, "flags": flags}
            return {"frame_index": frame, "t": None, "source": SRC_PTS,
                    "reliability": UNRELIABLE, "flags": ["FRAME_OUTSIDE_CONTAINER"]}
        t = self._rec.get(frame)
        if t is None:
            return {"frame_index": frame, "t": None, "source": SRC_INDEX,
                    "reliability": UNRELIABLE, "flags": ["NO_RECORD_FOR_FRAME"]}
        flags.append("ASSUMES_CONSTANT_FRAME_RATE")
        flags += [f for f in self.doc["flags"] if f in ("DUPLICATE_PTS",)]
        return {"frame_index": frame, "t": round(t, 6), "source": SRC_INDEX,
                "reliability": UNVERIFIED, "flags": flags}

    def times_for(self, frames: Sequence[int]) -> Dict[int, Optional[float]]:
        return {f: self.time_of(f)["t"] for f in frames}

    def crosses_gap(self, first: int, last: int) -> bool:
        """True when a detected timestamp gap lies inside (first, last]."""
        return any(first < g["before_index"] <= last for g in self.doc["gaps"])

    def describe(self) -> Dict[str, Any]:
        return dict(self.doc)


def build(records: Sequence[dict], video_path: Optional[str] = None,
          video_sha256: Optional[str] = None, nominal_fps: Optional[float] = None,
          index_verified: bool = False) -> Timeline:
    """The timeline for one analysis. Pure for the same inputs; the path is never stored.
    `index_verified`: the records came from a reader that verified every frame's pts against
    the container (trial_reader.PtsFrameReader), so their indices ARE container indices even
    when they start after frame 0."""
    rec_times: Dict[int, float] = {}
    dup_frames = 0
    for r in records:
        f = r.get("frame_index") if isinstance(r, dict) else None
        t = r.get("timestamp_seconds") if isinstance(r, dict) else None
        if isinstance(f, int) and not isinstance(f, bool) and isinstance(t, (int, float)):
            if f in rec_times:
                dup_frames += 1
                continue
            rec_times[f] = float(t)
    frames = sorted(rec_times)
    rec_series = [rec_times[f] for f in frames]
    rec_gaps, rec_bad, rec_med = _gaps(rec_series)
    doc: Dict[str, Any] = {
        "timeline_version": TIMELINE_VERSION, "video_sha256": video_sha256,
        "records": len(frames), "first_record_frame": frames[0] if frames else None,
        "last_record_frame": frames[-1] if frames else None,
        "duplicate_record_frames": dup_frames,
        "record_nonincreasing_timestamps": rec_bad,
        "nominal_fps": nominal_fps or (round(1.0 / rec_med, 4) if rec_med else None),
        "flags": [],
    }
    pts_times = None
    if video_path and os.path.isfile(video_path):
        try:
            import av
            table = _table(video_path)
            pts_times = table.times
            stats = TB.timing_stats(table.pts, float(table.time_base))
            gaps, bad, med = _gaps(pts_times)
            mapping = MAP_SEQUENTIAL
            if frames and frames[-1] >= len(pts_times):
                mapping = MAP_COUNT
            elif index_verified:
                mapping = MAP_READER
            elif frames and frames[0] != 0:
                mapping = MAP_SEEK
            drift = None
            common = [f for f in frames if f < len(pts_times)]
            if common:
                drift = round(max(abs(rec_times[f] - pts_times[f]) for f in common), 6)
            doc.update({"source": SRC_PTS, "decoder": f"pyav/{av.__version__}",
                        "container_frames": len(pts_times),
                        "timing_class": stats.get("timing_class"),
                        "nominal_fps": stats.get("nominal_fps") or doc["nominal_fps"],
                        "gaps": gaps, "nonincreasing_timestamps": bad,
                        "mapping": mapping, "index_over_fps_max_drift_s": drift})
            if mapping not in (MAP_SEQUENTIAL, MAP_READER):
                doc["flags"].append(mapping)
            if stats.get("timing_class") == "VFR_OR_GAPS":
                doc["flags"].append("VARIABLE_FRAME_RATE_OR_GAPS")
        except TB.TimebaseError as exc:
            pts_times = None
            doc["flags"].append("DUPLICATE_PTS" if "duplicate" in str(exc) else
                                "CONTAINER_TIMESTAMPS_UNREADABLE")
        except Exception as exc:                                          # noqa: BLE001
            pts_times = None
            doc["flags"].append("CONTAINER_UNREADABLE:%s" % type(exc).__name__)
    elif video_path is not None:
        doc["flags"].append("VIDEO_NOT_AVAILABLE")
    if pts_times is None:
        doc.update({"source": SRC_INDEX, "decoder": "opencv(records)", "container_frames": None,
                    "timing_class": None, "gaps": rec_gaps,
                    "nonincreasing_timestamps": rec_bad, "mapping": MAP_NO_VIDEO,
                    "index_over_fps_max_drift_s": None})
        doc["flags"].append("PTS_UNAVAILABLE")
    if rec_bad:
        doc["flags"].append("NONINCREASING_RECORD_TIMESTAMPS")
    if dup_frames:
        doc["flags"].append("DUPLICATE_RECORD_FRAMES")
    doc["flags"] = sorted(set(doc["flags"]))
    doc["reliability_summary"] = dict(collections.Counter(
        Timeline(doc, pts_times, rec_times).time_of(f)["reliability"] for f in frames))
    return Timeline(doc, pts_times, rec_times)
