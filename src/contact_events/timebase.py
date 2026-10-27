"""
One explicit timestamp convention for video frames and contact events.

THE CONVENTION (`video_timebase/1`)
    frame index   0-based position of a frame in PRESENTATION order, i.e. the order a full
                  sequential decode yields (OpenCV `cap.read()` from frame 0 and PyAV
                  `container.decode()` produce the same order for the files checked here).
    frame time    that frame's presentation timestamp: `pts x stream.time_base`, in seconds,
                  measured from the stream's FIRST presented frame.
    index -> time look the index up in the frame table. `index / fps` is correct ONLY for a
                  video whose table is verified constant-rate (`probe(...)["cfr"]`).
    time -> index nearest table entry, refused beyond half a frame interval.
    image at N    an exact decode: seek to the keyframe before the table's pts and decode
                  forward to the frame whose pts EQUALS it (`exact_frame`). OpenCV
                  `CAP_PROP_POS_FRAMES` is trusted only on a video where `verify_opencv_seek`
                  passed, because OpenCV turns an index into a time with the AVERAGE rate.

WHY (measured, `reports/VIDEO_TIMESTAMP_VALIDATION.md`)
    FineBadminton `0025.mp4` is a 25 fps stream with 172 timestamp gaps (up to ~0.2 s).
    OpenCV reports the average, 24.72 fps; a seek computed from it lands up to 3 frames away
    from the frame a sequential decode calls N, and `frame / fps` drifts from the true time.

DECODERS ARE NOT INTERCHANGEABLE
    Two decoders (OpenCV's FFmpeg build and PyAV's) can convert YUV to BGR slightly
    differently, so "frame N" from one is matched to the other by image similarity, never
    assumed equal (`cross_decoder_offset`).

EVENTS ARE TYPED
    A racket-shuttle contact, a shuttle flight onset (an estimate from detections), a rally
    start/end (a segmenter boundary), a bounce and a net hit are different events.
    `TimedEvent` carries its kind, and `require_same_kind` refuses to match across kinds.
"""
from __future__ import annotations

import bisect
import collections
import dataclasses
import hashlib
from fractions import Fraction
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

TIMEBASE_VERSION = "video_timebase/1"

RACKET_SHUTTLE_CONTACT = "RACKET_SHUTTLE_CONTACT"
SHUTTLE_FLIGHT_ONSET = "SHUTTLE_FLIGHT_ONSET"
RALLY_START = "RALLY_START"
RALLY_END = "RALLY_END"
SHUTTLE_BOUNCE = "SHUTTLE_BOUNCE"
NET_HIT = "NET_HIT"
EVENT_KINDS = (RACKET_SHUTTLE_CONTACT, SHUTTLE_FLIGHT_ONSET, RALLY_START, RALLY_END,
               SHUTTLE_BOUNCE, NET_HIT)
SOURCES = ("HUMAN", "DETECTOR", "ESTIMATE", "SEGMENTER")


class TimebaseError(ValueError):
    pass


# ==================================================================== probing
def probe(path: str) -> Dict[str, Any]:
    """
    Packet-level timing of the first video stream, without decoding a frame.

    `timing_class`: CFR (every interval equals the modal one within a tick),
    CFR_WITH_TIMESTAMP_JITTER (irregular intervals, but no frame strays half a frame from
    the average-rate grid that `index / fps` assumes), or VFR_OR_GAPS (real gaps or rate changes).
    """
    import av
    c = av.open(path)
    try:
        s = c.streams.video[0]
        tb = s.time_base
        pts = [p.pts for p in c.demux(s) if p.pts is not None]
        info = {"container": c.format.name, "codec": s.codec_context.name,
                "time_base": str(tb), "average_rate": float(s.average_rate or 0) or None,
                "base_rate": float(s.base_rate or 0) or None,
                "declared_frames": s.frames or None,
                "width": s.codec_context.width, "height": s.codec_context.height}
    finally:
        c.close()
    if not pts:
        raise TimebaseError(f"{path}: no packet carries a pts; the timebase is unknown")
    info.update(timing_stats(pts, float(tb)))
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        info["opencv_fps"] = float(cap.get(cv2.CAP_PROP_FPS) or 0) or None
        info["opencv_frame_count"] = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) or None
        cap.release()
    except Exception:                                                     # noqa: BLE001
        info["opencv_fps"] = info["opencv_frame_count"] = None
    return info


def timing_stats(pts: Sequence[int], tbf: float) -> Dict[str, Any]:
    """Timing statistics and class of a list of presentation timestamps (any order)."""
    pts = sorted(pts)
    deltas = [b - a for a, b in zip(pts, pts[1:])]
    hist = collections.Counter(deltas)
    modal, _n = hist.most_common(1)[0] if hist else (None, 0)
    off = [d for d in deltas if modal is None or abs(d - modal) > 1]
    # How far the real presentation times sit from the AVERAGE-rate grid - the grid that
    # `index / fps` assumes. Millisecond rounding jitter stays far inside half a frame of it;
    # a 200 ms gap, a dropped frame or a rate change does not.
    step = (pts[-1] - pts[0]) / float(len(pts) - 1) if len(pts) > 1 else None
    dev = (max(abs((p - pts[0]) - i * step) for i, p in enumerate(pts)) * tbf
           if step else None)
    frame_s = step * tbf if step else None
    if not off and len(pts) == len(set(pts)):
        timing_class = "CFR"
    elif dev is not None and frame_s and dev < 0.5 * frame_s:
        timing_class = "CFR_WITH_TIMESTAMP_JITTER"
    else:
        timing_class = "VFR_OR_GAPS"
    return {
        "timing_class": timing_class,
        "max_deviation_from_cfr_grid_s": None if dev is None else round(dev, 6),
        "timebase_version": TIMEBASE_VERSION,
        "frames": len(pts), "duplicate_pts": len(pts) - len(set(pts)),
        "modal_interval_s": round(modal * tbf, 6) if modal else None,
        "nominal_fps": round(1.0 / (modal * tbf), 4) if modal else None,
        "average_fps_from_table": (round((len(pts) - 1) / ((pts[-1] - pts[0]) * tbf), 4)
                                   if len(pts) > 1 and pts[-1] > pts[0] else None),
        "irregular_intervals": len(off),
        "largest_interval_s": round(max(deltas) * tbf, 6) if deltas else None,
        "smallest_interval_s": round(min(deltas) * tbf, 6) if deltas else None,
        "duration_s": round((pts[-1] - pts[0]) * tbf, 6),
        "cfr": not off and len(pts) == len(set(pts)),
    }


@dataclasses.dataclass(frozen=True)
class FrameTable:
    """Presentation timestamps in order; index i <-> times[i] (seconds from the first frame)."""
    pts: Tuple[int, ...]
    time_base: Fraction
    source_sha256: Optional[str] = None

    @property
    def times(self) -> List[float]:
        t0 = self.pts[0]
        return [float((p - t0) * self.time_base) for p in self.pts]

    def __len__(self):
        return len(self.pts)

    def index_to_time(self, index: int) -> float:
        if not (0 <= int(index) < len(self.pts)):
            raise TimebaseError(f"frame index {index} outside 0..{len(self.pts) - 1}")
        return float((self.pts[int(index)] - self.pts[0]) * self.time_base)

    def time_to_index(self, seconds: float) -> int:
        """Nearest frame; refused if no frame lies within half a modal interval."""
        times = self.times
        i = bisect.bisect_left(times, float(seconds))
        cands = [j for j in (i - 1, i) if 0 <= j < len(times)]
        if not cands:
            raise TimebaseError("empty frame table")
        j = min(cands, key=lambda k: abs(times[k] - seconds))
        deltas = [b - a for a, b in zip(times, times[1:])] or [0.0]
        modal = collections.Counter(round(d, 6) for d in deltas).most_common(1)[0][0]
        if abs(times[j] - seconds) > modal / 2.0 + 1e-9:
            raise TimebaseError(f"no frame within half an interval of {seconds:.6f} s "
                                f"(nearest {times[j]:.6f} s: a timestamp gap)")
        return j

    def fps_assumption_error(self, fps: float) -> Dict[str, float]:
        """How far `index / fps` (the CFR assumption) is from the true time, over the table."""
        errs = [abs(i / float(fps) - t) for i, t in enumerate(self.times)]
        return {"max_abs_error_s": round(max(errs), 6),
                "max_abs_error_frames_at_fps": round(max(errs) * float(fps), 3),
                "final_frame_error_s": round(errs[-1], 6)}


def frame_table(path: str) -> FrameTable:
    import av
    c = av.open(path)
    try:
        s = c.streams.video[0]
        pts = sorted(p.pts for p in c.demux(s) if p.pts is not None)
        tb = Fraction(s.time_base.numerator, s.time_base.denominator)
    finally:
        c.close()
    if not pts:
        raise TimebaseError(f"{path}: no packet carries a pts")
    if len(pts) != len(set(pts)):
        raise TimebaseError(f"{path}: duplicate presentation timestamps; order is ambiguous")
    return FrameTable(tuple(pts), tb)


# ==================================================================== decoding
def exact_frame(path: str, index: int, table: Optional[FrameTable] = None):
    """The BGR image of frame `index`, by pts equality after a keyframe seek (PyAV)."""
    import av
    table = table or frame_table(path)
    target = table.pts[int(index)]
    tb = float(table.time_base)
    # A keyframe seek can land AFTER the target (B-frame reordering, timestamp gaps), so the
    # seek point backs off until the decoder produces the target pts - or gives up at the
    # start of the stream, which always works.
    for back_s in (0.0, 1.0, 4.0, 16.0, None):
        c = av.open(path)
        try:
            s = c.streams.video[0]
            if back_s is not None:
                at = max(table.pts[0], int(target - back_s / tb))
                c.seek(int(at), stream=s, backward=True, any_frame=False)
            for frame in c.decode(s):
                if frame.pts is None:
                    continue
                if frame.pts == target:
                    return frame.to_ndarray(format="bgr24")
                if frame.pts > target + int(2.0 / tb):
                    break               # well past it: this seek point was too late
        finally:
            c.close()
    raise TimebaseError(f"frame {index} (pts {target}) was never produced by the decoder")


def pyav_sequential(path: str, upto: int):
    """Images 0..upto in presentation order, decoded sequentially by PyAV."""
    import av
    c = av.open(path)
    out = []
    try:
        s = c.streams.video[0]
        frames = []
        for frame in c.decode(s):
            frames.append((frame.pts, frame.to_ndarray(format="bgr24")))
            if len(frames) > upto + 8:                 # reorder margin for B-frames
                break
        frames.sort(key=lambda t: t[0])
        out = [img for _p, img in frames[:upto + 1]]
    finally:
        c.close()
    return out


def opencv_sequential(path: str, upto: int):
    import cv2
    cap = cv2.VideoCapture(path)
    out = []
    try:
        for _ in range(upto + 1):
            ok, img = cap.read()
            if not ok:
                break
            out.append(img)
    finally:
        cap.release()
    return out


def opencv_seek(path: str, index: int):
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(index))
        ok, img = cap.read()
    finally:
        cap.release()
    return img if ok else None


def thumb(img, size=(48, 27)):
    import cv2
    import numpy as np
    g = cv2.cvtColor(cv2.resize(img, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return g.astype(np.float32)


def _mad(a, b) -> float:
    import numpy as np
    return float(np.mean(np.abs(a - b)))


def best_match(img, candidates: Dict[int, Any]) -> Tuple[Optional[int], Optional[float]]:
    """The candidate index whose image is closest (mean absolute difference on a thumbnail)."""
    if img is None or not candidates:
        return None, None
    t = thumb(img)
    scored = sorted((_mad(t, thumb(c)), k) for k, c in candidates.items())
    return scored[0][1], round(scored[0][0], 3)


def verify_opencv_seek(path: str, indices: Sequence[int], radius: int = 6) -> List[Dict]:
    """
    For each index: which OpenCV-SEQUENTIAL frame does an OpenCV `POS_FRAMES` seek return?
    Same decoder on both sides, so a zero offset means the seek is exact for that index.
    """
    top = max(indices) + radius
    seq = opencv_sequential(path, top)
    out = []
    for i in indices:
        img = opencv_seek(path, i)
        cands = {k: seq[k] for k in range(max(0, i - radius), min(len(seq), i + radius + 1))}
        j, mad = best_match(img, cands)
        out.append({"index": int(i), "seek_lands_on": j, "offset": None if j is None else j - i,
                    "residual_mad": mad, "exact": j == i and mad is not None and mad < 0.5})
    return out


def cross_decoder_offset(path: str, indices: Sequence[int], radius: int = 4) -> List[Dict]:
    """PyAV exact frame N vs OpenCV sequential frames near N: offset and residual."""
    top = max(indices) + radius
    seq = opencv_sequential(path, top)
    table = frame_table(path)
    out = []
    for i in indices:
        img = exact_frame(path, i, table)
        cands = {k: seq[k] for k in range(max(0, i - radius), min(len(seq), i + radius + 1))}
        j, mad = best_match(img, cands)
        out.append({"index": int(i), "opencv_sequential_match": j,
                    "offset": None if j is None else j - i, "residual_mad": mad})
    return out


# ==================================================================== typed events
@dataclasses.dataclass(frozen=True)
class TimedEvent:
    kind: str
    frame: int
    time_s: float
    source: str
    timebase: str                       # e.g. "video_timebase/1:<video sha256 prefix>"
    provenance: Optional[str] = None

    def __post_init__(self):
        if self.kind not in EVENT_KINDS:
            raise TimebaseError(f"event kind {self.kind!r} not in {EVENT_KINDS}")
        if self.source not in SOURCES:
            raise TimebaseError(f"event source {self.source!r} not in {SOURCES}")
        if self.kind == SHUTTLE_FLIGHT_ONSET and self.source == "HUMAN":
            raise TimebaseError("flight onset is an estimate from detections, not a human "
                                "contact mark")


def event_at(kind: str, frame: int, table: FrameTable, source: str, video_sha256: str,
             provenance: Optional[str] = None) -> TimedEvent:
    return TimedEvent(kind, int(frame), table.index_to_time(frame), source,
                      f"{TIMEBASE_VERSION}:{video_sha256[:16]}", provenance)


def require_same_kind(a: Iterable[TimedEvent], b: Iterable[TimedEvent]) -> str:
    kinds = {e.kind for e in a} | {e.kind for e in b}
    if len(kinds) > 1:
        raise TimebaseError(f"refusing to match events of different kinds: {sorted(kinds)}")
    bases = {e.timebase for e in a} | {e.timebase for e in b}
    if len(bases) > 1:
        raise TimebaseError(f"refusing to match events on different timebases: {sorted(bases)}")
    return next(iter(kinds)) if kinds else ""


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()
