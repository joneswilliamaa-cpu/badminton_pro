"""
The production baseline analyses (outputs/analysis/upload_*.json) WITHOUT the videos they name.

Those analyses name real videos: one upload in outputs/uploads and two files elsewhere on the
machine, none with a rights record. Until 2026-10-25, tests that ran the flagged route on them made
the served timeline (PyAV: container timestamps) and the frame-geometry check (OpenCV: the first
frame) open those files - on every full regression. A guarded run caught it.

Here every stored analysis gets a SYNTHETIC stand-in clip in the temp folder instead:
  - one frame per recorded frame index (the records are contiguous from 0);
  - container timestamps = the analysis's OWN recorded timestamp_seconds (stored records);
  - frame size 720x1280: decoded from the upload when its test was written (test 09 of
    test_dashboard_flagged_integration pinned it), and for the other two the smallest standard
    size their recorded detections are consistent with (checked by test 09 against
    court_policy.resolve_frame_size). The stand-in is SYNTHETIC: what it decodes to is not a claim
    about the real files.
Every other path-like media reference is replaced by a path in the temp folder that does not exist.
The records themselves are untouched, and no real video is opened, hashed or stat'ed here.

Imports nothing of src/ (a test asserts which project modules the legacy route loads), and PyAV
only when a stand-in clip is first written.
"""
from __future__ import annotations

import atexit
import copy
import json
import os
import re
import shutil
import tempfile
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STAND_IN_SIZE = {"upload_af9cbeec82": (720, 1280), "upload_84103b506e": (720, 1280),
                 "upload_0e46ae10d1": (720, 1280)}
RECORDED_SIZE = {"upload_84103b506e": (720, 1280)}        # decoded when test 09 was written
MEDIA = re.compile(r"\.(mp4|mov|avi|mkv|m4v|webm|mts|mpg|mpeg|wmv|flv)$", re.I)
_DIR = []
_CLIPS = {}


def _dir():
    if not _DIR:
        _DIR.append(tempfile.mkdtemp(prefix="stand_in_media_"))
        atexit.register(shutil.rmtree, _DIR[0], True)
    return _DIR[0]


def records(aid):
    with open(os.path.join(ROOT, "outputs", "analysis", aid + ".jsonl"), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def stand_in_clip(aid, frames=None):
    """The synthetic clip for one stored analysis (written once per process, in temp)."""
    if aid in _CLIPS:
        return _CLIPS[aid]
    import av
    import numpy as np
    frames = frames if frames is not None else records(aid)
    idx = [int(r["frame_index"]) for r in frames]
    assert idx == list(range(len(idx))), "records are not contiguous from frame 0: " + aid
    w, h = STAND_IN_SIZE[aid]
    path = os.path.join(_dir(), aid + ".stand_in.mp4")
    c = av.open(path, "w")
    s = c.add_stream("libx264", rate=30)
    s.width, s.height, s.pix_fmt = w, h, "yuv420p"
    s.time_base = Fraction(1, 90000)
    img = np.full((h, w, 3), 64, dtype=np.uint8)
    last = -1
    for r in frames:
        pts = max(last + 1, int(round(float(r["timestamp_seconds"]) * 90000)))
        f = av.VideoFrame.from_ndarray(img, format="bgr24")
        f.pts, f.time_base = pts, Fraction(1, 90000)
        for pkt in s.encode(f):
            c.mux(pkt)
        last = pts
    for pkt in s.encode():
        c.mux(pkt)
    c.close()
    _CLIPS[aid] = path
    return path


def _absent(aid, where):
    p = os.path.join(_dir(), "absent", "%s.%s.mp4" % (aid, re.sub(r"\W+", "_", where)))
    assert not os.path.exists(p)
    return p


def stand_in(analysis, frames=None):
    """A copy of a stored analysis whose `video` is its synthetic stand-in clip and whose other
    path-like media references point at nothing."""
    aid = analysis.get("session_id")
    assert aid in STAND_IN_SIZE, "no stand-in for analysis %r" % aid
    a = copy.deepcopy(analysis)

    def walk(x, where):
        if isinstance(x, dict):
            return {k: walk(v, where + "." + str(k)) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v, "%s[%d]" % (where, i)) for i, v in enumerate(x)]
        if isinstance(x, str) and MEDIA.search(x) and ("/" in x or "\\" in x):
            return _absent(aid, where)
        return x
    a = walk(a, "")
    a["video"] = stand_in_clip(aid, frames)
    return a


def media_strings(doc, where=""):
    """(location, value) of every string in `doc` that names a video file."""
    if isinstance(doc, dict):
        for k, v in doc.items():
            yield from media_strings(v, where + "." + str(k))
    elif isinstance(doc, list):
        for i, v in enumerate(doc):
            yield from media_strings(v, "%s[%d]" % (where, i))
    elif isinstance(doc, str) and MEDIA.search(doc):
        yield where, doc


def install():
    """In THIS process, pipeline_service.load_analysis returns a stored baseline analysis with its
    media replaced (stand_in). The dashboard view re-reads the analysis by session id (its cache is
    keyed on a string), so replacing it where the test builds its context is not enough."""
    from streamlit_app.services import pipeline_service as PS
    if getattr(PS.load_analysis, "_stand_in_media", False):
        return
    orig = PS.load_analysis

    def load_analysis(session_id, *a, **k):
        doc = orig(session_id, *a, **k)
        if isinstance(doc, dict) and doc.get("session_id") in STAND_IN_SIZE:
            return stand_in(doc)
        return doc
    load_analysis._stand_in_media = True
    PS.load_analysis = load_analysis


def load(aid):
    """contact_stroke_baseline._load(aid), with the analysis's media replaced (see stand_in)."""
    frames = records(aid)
    with open(os.path.join(ROOT, "outputs", "analysis", aid + ".json"), encoding="utf-8") as fh:
        analysis = json.load(fh)
    return frames, stand_in(analysis, frames)
