"""
Tiling, coordinate spaces and configuration reconciliation. No GPU, no weights.

`test_tile_coordinate_restoration` is the most valuable test in this file. A tiling
offset error does not raise - it produces plausible boxes in the wrong place, which
survives every smoke test and corrupts every downstream position. It is checked here
against a fake model whose output is known exactly.
"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from src.components.rfdetr_backend import (NET, predict_plain, predict_tiled,
                                           scale_to_source, tile_origins)
from src.schemas import perception_schema as S
from _runner import main

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FakeDet:
    """Mimics a supervision Detections object closely enough for unpack()."""

    def __init__(self, boxes, scores):
        self.xyxy = np.asarray(boxes, np.float32)
        self.confidence = np.asarray(scores, np.float32)

    def __len__(self):
        return len(self.confidence)


class CentreBoxModel:
    """Returns one 10x10 box at the centre of every image it is given."""

    def __init__(self):
        self.calls = 0

    def predict(self, images, threshold=0.0):
        self.calls += 1
        out = []
        for im in images:
            h, w = im.shape[:2]
            cx, cy = w / 2.0, h / 2.0
            out.append(FakeDet([[cx - 5, cy - 5, cx + 5, cy + 5]], [0.9]))
        return out


# ------------------------------------------------------------------- tiling
def test_tile_origins_match_pipeline_exactly():
    axis = tile_origins(NET, 256, 64)
    assert axis == [0, 192, 384], f"tiling changed: {axis}"
    grid = [(ox, oy) for oy in axis for ox in axis]
    assert len(grid) == 9, "the shuttle checkpoint was validated on 9 tiles per frame"
    # every pixel of the 640 frame is covered by at least one tile
    covered = np.zeros(NET, bool)
    for o in axis:
        covered[o:o + 256] = True
    assert covered.all(), "tiling leaves a gap in the frame"


def test_tile_coordinate_restoration():
    """
    A box at the centre of tile (ox, oy) must land at (ox+128, oy+128) in 640-space.

    An error here yields plausible boxes in the wrong place and raises nothing, so it is
    checked against a model whose output position is known exactly.
    """
    axis = tile_origins(NET, 256, 64)
    origins = [(ox, oy) for oy in axis for ox in axis]
    model = CentreBoxModel()
    frame = np.zeros((NET, NET, 3), np.uint8)

    # nms_iou=1.0 keeps every box so each tile's restoration can be checked individually
    (boxes, scores), = predict_tiled(model, [frame], 0.0, origins, 256, nms_iou=1.0)
    got = sorted((round((b[0] + b[2]) / 2), round((b[1] + b[3]) / 2)) for b in boxes)
    want = sorted((ox + 128, oy + 128) for ox, oy in origins)
    assert got == want, f"tile offsets wrong\n got {got}\nwant {want}"
    assert len(scores) == 9


def test_tiled_nms_collapses_overlapping_duplicates():
    """Overlapping tiles see the same object twice; NMS must remove the duplicate."""
    axis = tile_origins(NET, 256, 64)
    origins = [(ox, oy) for oy in axis for ox in axis]

    class SameSpotModel:
        """Emits a box that maps to the SAME 640-space location from every tile."""

        def predict(self, images, threshold=0.0):
            out = []
            for k, im in enumerate(images):
                ox, oy = origins[k]
                # target 640-space point (400, 400) expressed tile-locally
                x, y = 400 - ox, 400 - oy
                if 0 <= x < 256 and 0 <= y < 256:
                    out.append(FakeDet([[x - 4, y - 4, x + 4, y + 4]], [0.8]))
                else:
                    out.append(FakeDet(np.zeros((0, 4)), []))
            return out

    (boxes, _), = predict_tiled(SameSpotModel(), [np.zeros((NET, NET, 3), np.uint8)],
                                0.0, origins, 256, nms_iou=0.45)
    assert len(boxes) == 1, f"NMS left {len(boxes)} duplicates of one object"
    cx = (boxes[0][0] + boxes[0][2]) / 2
    assert abs(cx - 400) < 1e-6


def test_multi_frame_tile_batching_keeps_frames_separate():
    """
    With frames_per_batch > 1 the tiles of several frames go to predict() in ONE call.
    The `dets[fi * per + k]` boundary must attribute each detection to the right frame -
    an off-by-one silently moves one frame's shuttle onto another, which is exactly the
    desynchronisation this integration exists to prevent.
    """
    axis = tile_origins(NET, 256, 64)
    origins = [(ox, oy) for oy in axis for ox in axis]
    per = len(origins)

    class PerFrameTagModel:
        """
        Frame f emits a box ONLY from tile 0, at x = 1000 + f (a unique tag).

        The counter is STATEFUL across predict() calls rather than derived from the
        position within one call. A per-call index would only equal the true frame number
        when every frame shares a single call, which would make the batched and
        unbatched runs incomparable and quietly weaken the test.
        """

        def __init__(self):
            self.tiles_seen = 0

        def predict(self, images, threshold=0.0):
            out = []
            for _ in images:
                fi, k = divmod(self.tiles_seen, per)
                self.tiles_seen += 1
                if k == 0:
                    tag = 1000 + fi
                    out.append(FakeDet([[tag, 10, tag + 6, 16]], [0.9]))
                else:
                    out.append(FakeDet(np.zeros((0, 4)), []))
            return out

    frames = [np.zeros((NET, NET, 3), np.uint8) for _ in range(4)]
    got = predict_tiled(PerFrameTagModel(), frames, 0.0, origins, 256,
                        nms_iou=1.0, frames_per_batch=4)   # all 4 frames in ONE call
    assert len(got) == 4, "output length must equal the number of input frames"
    for fi, (boxes, _) in enumerate(got):
        assert len(boxes) == 1, f"frame {fi} got {len(boxes)} boxes"
        # tile 0 has origin (0,0), so the restored x equals the tag unchanged
        assert boxes[0][0] == 1000 + fi, (
            f"frame {fi} received frame {int(boxes[0][0]) - 1000}'s detection")

    # and batching must not change the result versus one-frame-at-a-time
    single = predict_tiled(PerFrameTagModel(), frames, 0.0, origins, 256,
                           nms_iou=1.0, frames_per_batch=1)   # one call per frame
    assert [b for b, _ in single] == [b for b, _ in got]


def test_predict_plain_pads_short_returns():
    """A short predict() return must not shift subsequent frames' detections."""
    class ShortModel:
        def predict(self, images, threshold=0.0):
            return [FakeDet([[1, 2, 3, 4]], [0.5])]      # 1 result for N frames

    frames = [np.zeros((NET, NET, 3), np.uint8) for _ in range(4)]
    out = predict_plain(ShortModel(), frames, 0.0)
    assert len(out) == 4, "output not padded to the input length"
    assert out[1] == ([], []) and out[3] == ([], [])


# ------------------------------------------------------------ coordinate space
def test_scale_to_source_maps_640_space_to_video_pixels():
    boxes = [[0, 0, 640, 640], [320, 320, 640, 640]]
    out = scale_to_source(boxes, (1920, 1080))
    assert out[0] == [0.0, 0.0, 1920.0, 1080.0]
    assert out[1] == [960.0, 540.0, 1920.0, 1080.0]
    # a square 640 frame is STRETCHED, not letterboxed: x and y scale independently
    assert out[1][0] / 320 != out[1][1] / 320


def test_scale_is_identity_for_a_640_square_source():
    boxes = [[10, 20, 30, 40]]
    assert scale_to_source(boxes, (NET, NET))[0] == [10.0, 20.0, 30.0, 40.0]


# ------------------------------------------------------------------- config
def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_config_does_not_duplicate_tracker_parameters():
    """
    Tracker / recovery / court settings must come from configs/tracking.yaml, not be
    copied here - two copies is how the unified entry point silently drifts away from
    the configuration every measured result was produced under.
    """
    cfg = load_cfg()
    assert cfg["base_config"] == "configs/tracking.yaml"
    for forbidden in ("tracker", "detection_recovery", "player_filter",
                      "court_association", "identity_continuity"):
        assert forbidden not in cfg, (
            f"{forbidden!r} is duplicated in unified_pipeline.yaml; it must be inherited")


def test_person_threshold_override_is_the_tracking_value():
    """
    ByteTrack's second stage recovers tracks from LOW-confidence boxes. pipeline.py used
    0.50; at that floor those boxes never reach the tracker and detection recovery -
    measured at 85.4% -> 87.2% evidenced availability - stops working.
    """
    cfg = load_cfg()
    with open(os.path.join(HERE, "configs", "tracking.yaml"), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    override = cfg["detector_overrides"]["person_min_confidence"]
    assert override == base["detector"]["min_confidence"] == 0.10
    # and track creation is still gated high, so the low floor cannot invent players
    assert base["tracker"]["new_track_confidence_threshold"] == 0.70


def test_shuttle_tiling_config_matches_the_validated_geometry():
    s = load_cfg()["shuttle"]
    assert (s["tile"], s["overlap"]) == (256, 64)
    assert tile_origins(NET, s["tile"], s["overlap"]) == [0, 192, 384]


def test_debug_render_is_off_by_default():
    """The production pipeline must run without rendering."""
    assert load_cfg()["output"]["annotated_video"] is False


def test_stride_defaults_to_no_frame_skipping():
    assert load_cfg()["runtime"]["stride"] == 1, "frame skipping must be opt-in"


def test_model_metadata_records_versions_and_tiling():
    meta = S.model_metadata(
        person={"checkpoint": "p.pth", "resolution": 768},
        racket={"checkpoint": "r.pth", "resolution": 1152},
        shuttle={"checkpoint": "s.pth", "resolution": 1024, "tiled": True},
        court={"checkpoint": "c.pt", "input_size": 640})
    assert set(meta) == {"person_model", "racket_model", "shuttle_model", "court_model"}
    assert meta["shuttle_model"]["tiled"] is True


if __name__ == "__main__":
    main(dict(globals()), "test_unified_pipeline")
