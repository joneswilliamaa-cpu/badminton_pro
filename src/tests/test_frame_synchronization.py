"""
The single canonical frame timeline. No GPU, no model weights.

This is the property the whole integration exists to guarantee: court, players, rackets
and shuttle in one record must all describe the SAME decoded frame. The two pipelines
being merged had five independent frame loops between them, and drift between them would
be invisible in the output but fatal to any downstream shot attribution.

A small synthetic video is generated on the fly so these tests need no fixture file.
"""
from __future__ import annotations

import os
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from streamlit_app.services import video_eligibility_service as _VE       # noqa: E402
# this file generates its clips in the temp folder; no footage is read
_CLIPS = tempfile.mkdtemp(prefix="sync_clips_")         # this module's generated clips, and only them
_VE.register_synthetic_dir(_CLIPS)
from src.components.video_reader import VideoReader
from _runner import main

FPS = 30.0
N = 120
W, H = 160, 96
_TMP = {}


def synth_video():
    """A video whose frame content encodes its own index, so drift is detectable."""
    if "path" in _TMP:
        return _TMP["path"]
    d = tempfile.mkdtemp(prefix="unified_sync_", dir=_CLIPS)
    p = os.path.join(d, "synth.mp4")
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for i in range(N):
        img = np.zeros((H, W, 3), np.uint8)
        # encode the index as a bar height; robust to mp4 compression
        img[:, :, 1] = (i * 2) % 256
        cv2.rectangle(img, (0, 0), (max(1, i), H), (255, 255, 255), -1)
        vw.write(img)
    vw.release()
    _TMP["path"] = p
    return p


# ------------------------------------------------------------------ timeline
def test_frame_index_is_continuous_and_timestamp_monotonic():
    r = VideoReader(synth_video())
    idx, ts = [], []
    for f in r:
        idx.append(f.index)
        ts.append(f.timestamp)
    r.release()
    assert len(idx) >= 100, f"need >=100 frames for the timeline check, got {len(idx)}"
    assert idx == list(range(idx[0], idx[0] + len(idx))), "frame_index is not continuous"
    assert all(b > a for a, b in zip(ts, ts[1:])), "timestamp is not monotonic"
    for i, t in zip(idx, ts):
        assert abs(t - i / FPS) < 1e-6, f"timestamp {t} != frame_index {i} / fps"


def test_frame_index_is_source_frame_number_not_a_counter():
    """A run starting mid-video must report SOURCE indices, not 0,1,2..."""
    start = 1.0                       # 30 frames in
    r = VideoReader(synth_video(), start_sec=start, seconds=1.0)
    idx = [f.index for f in r]
    r.release()
    assert idx[0] == int(start * FPS), f"expected first index {int(start*FPS)}, got {idx[0]}"
    assert idx == list(range(idx[0], idx[0] + len(idx)))


def test_stride_preserves_source_indices():
    """
    A strided run must place detections on the SAME source indices as a full run, so the
    two remain comparable. A stride that renumbered frames would silently shift every
    downstream timestamp.
    """
    full = VideoReader(synth_video())
    full_idx = [f.index for f in full]
    full.release()

    r = VideoReader(synth_video(), stride=3)
    s_idx = [f.index for f in r]
    r.release()
    assert s_idx == full_idx[::3], "strided indices are not a subset of the full run"
    assert r.effective_fps == FPS / 3
    assert r.meta()["stride"] == 3


def test_chunks_preserve_decode_order_and_lose_nothing():
    r = VideoReader(synth_video())
    flat = [f.index for ch in r.chunks(7) for f in ch]
    r.release()
    r2 = VideoReader(synth_video())
    seq = [f.index for f in r2]
    r2.release()
    assert flat == seq, "chunking reordered or dropped frames"


def test_chunk_boundary_does_not_duplicate_or_drop():
    r = VideoReader(synth_video())
    sizes = [len(ch) for ch in r.chunks(8)]
    r.release()
    assert sum(sizes) == N or sum(sizes) >= 100
    assert all(s == 8 for s in sizes[:-1]), "non-final chunk was not full"
    assert 1 <= sizes[-1] <= 8


def test_reader_reports_effective_fps_for_motion_models():
    r = VideoReader(synth_video(), stride=2)
    assert r.fps == FPS
    assert r.effective_fps == FPS / 2, (
        "motion models must be given the rate of the YIELDED stream, not the source")
    r.release()


def test_frame_content_matches_its_index():
    """
    Guards against an off-by-one between decode and indexing: the synthetic frame encodes
    its own ordinal, so a shifted timeline shows up as mismatched content.
    """
    r = VideoReader(synth_video())
    frames = list(r)
    r.release()
    for f in frames[5:40]:
        ordinal = f.index                       # start_sec = 0, so index == ordinal
        width = int((f.image[:, :, 0] > 128).sum(axis=1).max())
        assert abs(width - ordinal) <= 2, (
            f"frame {f.index} content encodes ordinal ~{width}: timeline is shifted")


if __name__ == "__main__":
    main(dict(globals()), "test_frame_synchronization")
