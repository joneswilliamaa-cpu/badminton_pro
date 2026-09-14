"""
The pose INTEGRATION contract, exercised through the real pipeline with fake models.

No GPU, no weights, no transformers. `PoseEstimator` is replaced by a fake that returns
canned skeletons, because what is under test here is the WIRING, not the model:

  * pose is ADDITIVE - with the module off, the record is exactly what it was before
  * a predicted player can never carry a pose, enforced at the schema boundary
  * a pose failure degrades the pose field and NEVER removes the player
  * court failure does not suppress pose
  * pose[i] belongs to players[i]

The model's own behaviour is measured in test_pose_estimator.py, which does use the GPU.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import src.components.pose_estimator as PE
import src.unified_pipeline as UP
from player_tracking.config import load_config
from player_tracking.court_mapper import CourtFrame
from player_tracking.schemas import Detection, to_jsonable
from src.schemas import perception_schema as S
from _runner import main

FPS, N, W, H = 30.0, 24, 320, 180
_TMP = {}

# The player-record key set BEFORE pose existed. Frozen here on purpose: an accidental
# rename or removal of any of these breaks every existing consumer, and "the tests still
# pass" must not be achievable by editing this tuple.
LEGACY_PLAYER_KEYS = frozenset({
    "local_track_id", "global_player_id", "bbox", "confidence", "provenance",
    "confirmed", "court_position", "foot_image_xy", "track_age_frames",
    "frames_since_seen", "frames_since_real_detection", "is_player", "court_half"})


def synth_video():
    if "path" in _TMP:
        return _TMP["path"]
    d = tempfile.mkdtemp(prefix="pose_contract_")
    p = os.path.join(d, "synth.mp4")
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for _ in range(N):
        img = np.full((H, W, 3), 40, np.uint8)
        cv2.rectangle(img, (60, 40), (110, 150), (200, 200, 200), -1)
        cv2.rectangle(img, (200, 40), (250, 150), (180, 180, 180), -1)
        vw.write(img)
    vw.release()
    _TMP["path"] = p
    return p


# ------------------------------------------------------------------------- fakes
class FakeCourt:
    def __init__(self, valid=True, **_):
        self.valid = valid
        self.meta = {"checkpoint": "fake"}

    def preprocess(self, f):
        return np.zeros((3, 8, 8), np.float32)

    def detect_chunk(self, batch, wh):
        Hm = np.array([[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]])
        return [CourtFrame(self.valid, 0.05, 24, 0.9,
                           Hm if self.valid else None,
                           np.linalg.inv(Hm) if self.valid else None,
                           "" if self.valid else "fit residual 300 cm") for _ in batch]


class FakePerson:
    def __init__(self, *_, **__):
        self.meta = {"checkpoint": "fake"}

    def detect_chunk(self, small, wh):
        return [[Detection((60, 40, 110, 150), 0.95),
                 Detection((200, 40, 250, 150), 0.93)] for _ in small]


class FakeNone:
    def __init__(self, *_, **__):
        self.meta = {"checkpoint": "fake"}

    def detect_chunk(self, small, wh):
        return [[] for _ in small]


class FakePose:
    """Canned skeletons. Records what it was asked so alignment can be checked."""

    def __init__(self, mcfg, device="cpu", fp16=False, fail=False, garbage=False):
        self.batch_size = int(mcfg.get("batch_size", 4))
        self.allowlist = tuple(mcfg.get("provenance_allowlist", ("detected",)))
        self.fail, self.garbage = fail, garbage
        self.calls, self.counts = [], {k: 0 for k in
                                       (PE.POSE_OK, PE.SKIP_PROVENANCE,
                                        PE.SKIP_DEGENERATE_BOX, PE.FAIL_INFERENCE,
                                        PE.FAIL_INVALID_OUTPUT)}
        self.meta = {"model": "fake-pose", "keypoint_names": list(PE.COCO17_KEYPOINT_NAMES),
                     "uses_own_person_detector": False}

    def eligible(self, prov):
        return prov in self.allowlist

    def estimate_frame(self, frame_bgr, boxes, provs):
        self.calls.append((len(boxes), tuple(provs)))
        if self.fail:
            raise RuntimeError("pose exploded")
        out = []
        for b, p in zip(boxes, provs):
            if not self.eligible(p):
                out.append(PE.PoseResult(None, PE.SKIP_PROVENANCE, "fake-pose"))
                self.counts[PE.SKIP_PROVENANCE] += 1
                continue
            # a distinctive, box-derived skeleton so misassignment is detectable
            x1, y1 = float(b[0]), float(b[1])
            kps = [(x1 + i, y1 + 2 * i, 0.9) for i in range(17)]
            if self.garbage:
                kps = kps[:5]
            out.append(PE.PoseResult(kps, PE.POSE_OK, "fake-pose"))
            self.counts[PE.POSE_OK] += 1
        return out

    def stats(self):
        return {"counts": dict(self.counts)}


def build(pose_cfg=None, court_valid=True, pose_fail=False, pose_garbage=False):
    cfg = {
        "runtime": {"chunk": 5, "fp16": False, "device": "cpu", "stride": 1,
                    "isolate_component_failures": True},
        "video": {"start_sec": 0.0, "seconds": 0.0},
        "court": {"enabled": True, "emit_keypoints": False},
        "players": {"include_non_players": False, "enable_recovery": True,
                    "enable_continuity_lifecycle": True},
        "racket": {"enabled": False}, "shuttle": {"enabled": False,
                                                  "keep_best_only": True},
        "output": {}, "benchmark": {"enabled": False, "cuda_sync": False},
    }
    if pose_cfg is not None:
        cfg["pose"] = pose_cfg
    base = load_config()
    orig = (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
            UP.ShuttleComponent, PE.PoseEstimator)
    UP.CourtComponent = lambda *a, **k: FakeCourt(valid=court_valid)
    UP.PersonComponent = lambda *a, **k: FakePerson()
    UP.RacketComponent = lambda *a, **k: FakeNone()
    UP.ShuttleComponent = lambda *a, **k: FakeNone()
    PE.PoseEstimator = lambda mcfg, **k: FakePose(mcfg, fail=pose_fail,
                                                  garbage=pose_garbage, **k)
    try:
        pipe = UP.UnifiedPerceptionPipeline(cfg, base)
        recs = []
        meta = pipe.run(synth_video(), on_record=recs.append)
        return pipe, recs, meta
    finally:
        (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
         UP.ShuttleComponent, PE.PoseEstimator) = orig


ON = {"enabled": True, "batch_size": 4, "provenance_allowlist": ["detected"]}


def players_of(recs):
    return [p for r in recs for p in r["players"]]


# ------------------------------------------------------- additive / backward compat
def test_pose_disabled_leaves_the_record_exactly_as_it_was():
    """
    Not just 'pose is null' - the key must be ABSENT, so a run with the module off is
    indistinguishable from a run made before pose existed.
    """
    pipe, recs, meta = build(pose_cfg=None)
    assert pipe.pose is None
    ps = players_of(recs)
    assert ps, "no players to check"
    for p in ps:
        assert "pose" not in p
        assert set(p) == LEGACY_PLAYER_KEYS
    assert "pose" not in meta
    assert "pose_model" not in meta["models"]
    assert "pose" not in json.dumps(to_jsonable(recs))


def test_pose_disabled_explicitly_is_the_same_as_absent():
    _, a, _ = build(pose_cfg=None)
    _, b, _ = build(pose_cfg={"enabled": False})
    assert json.dumps(to_jsonable(a)) == json.dumps(to_jsonable(b))


def test_pose_enabled_adds_exactly_one_key_and_changes_nothing_else():
    _, off, _ = build(pose_cfg=None)
    _, on, _ = build(pose_cfg=ON)
    assert len(off) == len(on)
    for ro, rn in zip(off, on):
        for p in rn["players"]:
            assert set(p) == LEGACY_PLAYER_KEYS | {"pose"}
        # strip the two additive fields and the records must be identical
        stripped = json.loads(json.dumps(to_jsonable(rn)))
        for p in stripped["players"]:
            p.pop("pose", None)
        assert stripped["diagnostics"].pop("pose_status") == "ok"
        assert stripped == json.loads(json.dumps(to_jsonable(ro)))


def test_schema_version_is_unchanged():
    _, recs, _ = build(pose_cfg=ON)
    assert S.SCHEMA_VERSION == "1.0"
    assert all(r["schema_version"] == "1.0" for r in recs)


def test_top_level_record_keys_are_unchanged():
    _, on, _ = build(pose_cfg=ON)
    _, off, _ = build(pose_cfg=None)
    assert set(on[0]) == set(off[0])


# --------------------------------------------------------------- provenance gating
def test_detected_players_get_a_pose_and_predicted_players_get_null():
    _, recs, _ = build(pose_cfg=ON)
    seen_det = seen_pred = 0
    for p in players_of(recs):
        if p["provenance"] == "detected":
            assert p["pose"] is not None, "a detected player has no pose"
            assert len(p["pose"]["keypoints"]) == 17
            assert p["pose"]["source"] == "measured"
            seen_det += 1
        elif p["provenance"] == "predicted":
            assert p["pose"] is None, "a Kalman prediction was given a skeleton"
            seen_pred += 1
    assert seen_det > 0, "the fixture produced no detected players"
    # predicted records are not guaranteed by this fixture; only the rule is asserted
    assert seen_pred >= 0


def test_recovered_players_are_not_posed_under_the_default_allowlist():
    _, recs, _ = build(pose_cfg=ON)
    for p in players_of(recs):
        if p["provenance"] == "recovered":
            assert p["pose"] is None


def test_the_allowlist_is_what_the_component_is_given():
    pipe, _, _ = build(pose_cfg={"enabled": True, "batch_size": 2,
                                 "provenance_allowlist": ["detected", "recovered"]})
    assert pipe.pose.allowlist == ("detected", "recovered")
    assert pipe.pose.batch_size == 2


# ------------------------------------------------------------- schema enforcement
def _record_with_pose(pose, provenance="detected"):
    court = S.make_court(False, reason_invalid="test")
    pl = S.make_player(1, (10, 10, 50, 120), 0.9 if provenance != "predicted" else None,
                       provenance, True, pose=pose)
    return S.make_frame_record("v", 0, 0.0, court, [pl], [], None,
                               {k: "ok" for k in S.COMPONENTS})


def _rejects(pose, provenance="detected"):
    try:
        S.validate(_record_with_pose(pose, provenance))
        return False
    except S.SchemaError:
        return True


def good_pose():
    return {"keypoints": [{"x": 1.0 + i, "y": 2.0, "confidence": 0.5}
                          for i in range(17)],
            "model": "vitpose-base-simple", "source": "measured"}


def test_schema_accepts_a_well_formed_pose_and_a_null_pose():
    S.validate(_record_with_pose(good_pose()))
    S.validate(_record_with_pose(None))
    S.validate(_record_with_pose(None, "predicted"))
    S.validate(_record_with_pose(S.POSE_OMITTED))


def test_schema_rejects_a_pose_on_a_predicted_player():
    """The invariant, enforced at serialisation - not only where pose is produced."""
    assert _rejects(good_pose(), "predicted")


def test_schema_rejects_the_wrong_number_of_keypoints():
    for n in (0, 5, 16, 18, 34):
        p = good_pose()
        p["keypoints"] = p["keypoints"][:n] if n <= 17 else p["keypoints"] * 2
        assert _rejects(p), f"{n} keypoints was accepted"


def test_schema_rejects_non_finite_keypoints():
    for bad in (float("nan"), float("inf"), -float("inf")):
        for field in ("x", "y", "confidence"):
            p = good_pose()
            p["keypoints"][3][field] = bad
            assert _rejects(p), f"{field}={bad} was accepted"


def test_schema_rejects_a_pose_that_is_not_measured():
    """
    A carried-forward or interpolated pose must not be publishable as an observation.
    Interpolation is not implemented; if it ever is, widening POSE_SOURCES has to be a
    deliberate edit that this test forces someone to make.
    """
    for src in ("interpolated", "predicted", "reused", "smoothed", None, ""):
        p = good_pose()
        p["source"] = src
        assert _rejects(p), f"source={src!r} was accepted"


def test_schema_rejects_a_malformed_pose_object():
    assert _rejects({"keypoints": good_pose()["keypoints"], "source": "measured"})
    assert _rejects({"keypoints": good_pose()["keypoints"], "model": "",
                     "source": "measured"})
    assert _rejects({"model": "m", "source": "measured"})
    assert _rejects([1, 2, 3])
    p = good_pose()
    p["keypoints"][0] = {"x": 1.0, "y": 2.0}
    assert _rejects(p)


def test_make_player_omits_the_key_by_default():
    assert "pose" not in S.make_player(1, (0, 0, 1, 1), 0.5, "detected", True)
    assert S.make_player(1, (0, 0, 1, 1), 0.5, "detected", True, pose=None)["pose"] is None
    assert repr(S.POSE_OMITTED) == "POSE_OMITTED"


def test_schema_and_component_agree_on_the_pose_vocabulary():
    """Two modules define these; drift between them would be silent."""
    assert S.POSE_N_KEYPOINTS == PE.N_KEYPOINTS == 17
    assert S.POSE_SOURCE_MEASURED == PE.POSE_MEASURED == "measured"
    assert set(S.POSE_SOURCES) == set(PE.POSE_SOURCES)
    assert len(PE.COCO17_KEYPOINT_NAMES) == S.POSE_N_KEYPOINTS


# ------------------------------------------------------------ failure containment
def test_pose_failure_preserves_every_player():
    """A pose crash must cost the pose field, never a player row."""
    _, ok, _ = build(pose_cfg=ON)
    _, broken, meta = build(pose_cfg=ON, pose_fail=True)
    assert len(broken) == len(ok) == N
    assert [len(r["players"]) for r in broken] == [len(r["players"]) for r in ok], \
        "a pose failure changed the player list"
    for p in players_of(broken):
        assert "pose" in p and p["pose"] is None
    assert all(r["diagnostics"]["pose_status"] == "failed" for r in broken), \
        "the failure is invisible to a consumer reading one frame"
    assert meta["component_failures"]["failure_counts"].get("pose", 0) > 0
    assert "pose exploded" in \
        meta["component_failures"]["first_error_per_component"]["pose"], \
        "the pose error was swallowed instead of recorded"


def test_invalid_pose_output_is_rejected_by_the_schema_not_published():
    """A short skeleton from the component must not reach a consumer."""
    try:
        build(pose_cfg=ON, pose_garbage=True)
        published = True
    except S.SchemaError:
        published = False
    assert not published, "a 5-keypoint pose was serialised"


def test_court_failure_does_not_suppress_pose():
    """
    Players are reported without a court - the majority of measured frames. Gating pose
    on court validity would silently delete pose from exactly those frames.
    """
    _, recs, _ = build(pose_cfg=ON, court_valid=False)
    assert all(r["court"]["valid"] is False for r in recs)
    posed = sum(1 for p in players_of(recs) if p.get("pose") is not None)
    detected = sum(1 for p in players_of(recs) if p["provenance"] == "detected")
    assert detected > 0 and posed == detected, \
        f"court-invalid frames posed {posed} of {detected} detected players"


# ---------------------------------------------------------------- alignment / wiring
def test_pose_is_aligned_to_its_own_player():
    """
    The fake derives its skeleton from the box it was handed, so a swap is visible:
    keypoint 0 must equal the player's own (x1, y1).
    """
    _, recs, _ = build(pose_cfg=ON)
    checked = 0
    for r in recs:
        for p in r["players"]:
            if p["pose"] is None:
                continue
            k0 = p["pose"]["keypoints"][0]
            assert abs(k0["x"] - p["bbox"][0]) < 0.51, "pose belongs to another player"
            assert abs(k0["y"] - p["bbox"][1]) < 0.51
            checked += 1
    assert checked > 0


def test_pose_is_called_once_per_frame_with_every_reportable_track():
    pipe, recs, _ = build(pose_cfg=ON)
    assert len(pipe.pose.calls) == len(recs) == N
    for (n_boxes, provs), r in zip(pipe.pose.calls, recs):
        assert n_boxes == len(r["players"])
        assert list(provs) == [p["provenance"] for p in r["players"]]


def test_pose_model_metadata_reaches_the_manifest():
    _, _, meta = build(pose_cfg=ON)
    assert meta["models"]["pose_model"]["uses_own_person_detector"] is False
    assert len(meta["models"]["pose_model"]["keypoint_names"]) == 17
    assert "pose" in meta
    # the four existing model entries are untouched
    _, _, off = build(pose_cfg=None)
    assert set(off["models"]) <= set(meta["models"])


def test_pose_is_timed_as_its_own_stage():
    pipe, _, meta = build(pose_cfg=ON)
    assert "pose" in meta["stage_timing"]
    assert meta["stage_timing"]["pose"]["frames_per_call"] == 1.0, \
        "pose must be timed per frame, not amortised over a chunk"
    assert "end_to_end_frame" in meta["stage_timing"]


# ---------------------------------------------------------------- serialisation
def test_output_is_json_clean_and_deterministic():
    _, a, _ = build(pose_cfg=ON)
    _, b, _ = build(pose_cfg=ON)
    sa = json.dumps(to_jsonable(a), separators=(",", ":"))
    assert sa == json.dumps(to_jsonable(b), separators=(",", ":"))
    for r in a:
        S.assert_no_nan(r)
    assert "NaN" not in sa and "Infinity" not in sa
    for p in players_of(a):
        if p["pose"]:
            for k in p["pose"]["keypoints"]:
                assert all(math.isfinite(k[f]) for f in ("x", "y", "confidence"))


def test_an_old_consumer_still_works_against_a_pose_enabled_record():
    """Simulates a reader written before pose: it must not notice the new key."""
    _, recs, _ = build(pose_cfg=ON)

    def legacy_reader(rec):
        out = []
        for p in rec["players"]:
            out.append((p["local_track_id"], tuple(p["bbox"]), p["provenance"],
                        p["confidence"], p["is_player"]))
        return out

    assert sum(len(legacy_reader(r)) for r in recs) > 0
    for r in recs:
        legacy_reader(r)
        S.validate(r)


if __name__ == "__main__":
    main(dict(globals()), "test_pose_integration_contract")
