"""
The POSE QUALITY GATE contract. No GPU, no weights, no transformers.

WHAT IS UNDER TEST
    The gate's grading, its refusals, its capability matrix, the additive schema, the
    config resolver, and the pipeline wiring - all against a fake pose model, because what
    matters here is the POLICY, not the network. The network's own behaviour is measured
    in test_pose_estimator.py and its accuracy in the frozen-test evaluation.

THREE PROPERTIES THIS FILE EXISTS TO PROTECT
    1. A Kalman prediction can never carry keypoints, by any route, including a config.
    2. `left_right_reliable` can never be true, and no confidence can make it true.
    3. Thresholds can only come from a locked, validation-selected file, and the
       calibration script cannot read the frozen test split.

NO EXISTING TEST IS MODIFIED. The legacy pose contract (`pose` null or
{keypoints, model, source}) is what the gate-OFF path still produces, and
test_pose_integration_contract.py continues to pin it unchanged.
"""
from __future__ import annotations

import copy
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
import src.components.pose_quality as PQ
import src.unified_pipeline as UP
from player_tracking.config import load_config
from player_tracking.court_mapper import CourtFrame
from player_tracking.schemas import Detection, to_jsonable
from src.config_validation import ConfigError, resolve_pose_config
from src.schemas import perception_schema as S
from _runner import main

FPS, N, W, H = 30.0, 24, 320, 180
_TMP = {}

# The frozen player key set, repeated here rather than imported so that this file fails
# independently if someone widens it. The gate must add NOTHING at the player level.
LEGACY_PLAYER_KEYS = frozenset({
    "local_track_id", "global_player_id", "bbox", "confidence", "provenance",
    "confirmed", "court_position", "foot_image_xy", "track_age_frames",
    "frames_since_seen", "frames_since_real_detection", "is_player", "court_half"})


# ------------------------------------------------------------------------ fixtures
def thresholds(**over) -> PQ.Thresholds:
    doc = {
        "decision_lock": {"locked": True, "locked_at": "2026-08-24T12:03:12+00:00",
                          "selection_split": "valid",
                          "frozen_test_used_for_selection": False},
        "confidence": {"high_mean": 0.873, "high_critical_lower_body": 0.832,
                       "high_minimum": 0.482, "medium_mean": 0.611,
                       "medium_critical_lower_body": 0.622,
                       "wrist_usable_minimum": 0.74},
        "geometry": {"min_keypoint_span_norm": 0.2304,
                     "min_torso_length_norm": 0.0079,
                     "max_outside_box_norm": 0.2786},
        "court": {"far_max_status": None, "net_y_m": 6.70},
    }
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(doc.get(k), dict):
            doc[k] = {**doc[k], **v}
        else:
            doc[k] = v
    return PQ.Thresholds(doc, "test-thresholds")


BOX = (100.0, 100.0, 200.0, 340.0)          # w 100, h 240 -> norm 240


def skeleton(conf=0.95, box=BOX):
    """
    A plausible upright player inside `box`, with every joint where anatomy puts it.

    Built from box-relative fractions so it scales with the box and so a geometry check
    that fires on this fixture is a real defect in the check, not a defect in the fixture.
    """
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    cx = x1 + w / 2.0
    fr = [(0.50, 0.06), (0.46, 0.04), (0.54, 0.04), (0.42, 0.05), (0.58, 0.05),
          (0.34, 0.18), (0.66, 0.18), (0.26, 0.34), (0.74, 0.34),
          (0.20, 0.48), (0.80, 0.48), (0.40, 0.52), (0.60, 0.52),
          (0.38, 0.72), (0.62, 0.72), (0.36, 0.95), (0.64, 0.95)]
    del cx
    cs = conf if isinstance(conf, (list, tuple)) else [conf] * 17
    return [(x1 + fx * w, y1 + fy * h, float(cs[i])) for i, (fx, fy) in enumerate(fr)]


def result(kps=None, status=PE.POSE_OK):
    return PE.PoseResult(kps, status, "fake-pose")


def gate(**kw):
    t = kw.pop("thresholds", None) or thresholds()
    kw.setdefault("recovered_max_status", "MEDIUM")
    return PQ.PoseQualityGate(t, enabled=True, **kw)


# ------------------------------------------------------------------ pipeline fakes
def synth_video():
    if "path" in _TMP:
        return _TMP["path"]
    d = tempfile.mkdtemp(prefix="pose_gate_")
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


class FakeCourt:
    def __init__(self, valid=True, **_):
        self.valid = valid
        self.meta = {"checkpoint": "fake"}

    def preprocess(self, f):
        return np.zeros((3, 8, 8), np.float32)

    def detect_chunk(self, batch, wh):
        Hm = np.array([[0.01, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 1.0]])
        return [CourtFrame(self.valid, 0.05, 24, 0.9, Hm if self.valid else None,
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
    """Canned skeletons scaled to whatever box it is handed."""

    def __init__(self, mcfg, device="cpu", fp16=False, fail=False, conf=0.95):
        self.batch_size = int(mcfg.get("batch_size", 4))
        self.allowlist = tuple(mcfg.get("provenance_allowlist", ("detected",)))
        self.fail, self.conf, self.calls = fail, conf, []
        self.counts = {k: 0 for k in (PE.POSE_OK, PE.SKIP_PROVENANCE,
                                      PE.SKIP_DEGENERATE_BOX, PE.FAIL_INFERENCE,
                                      PE.FAIL_INVALID_OUTPUT)}
        self.meta = {"model": "fake-pose",
                     "keypoint_names": list(PE.COCO17_KEYPOINT_NAMES),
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
                out.append(result(None, PE.SKIP_PROVENANCE))
                self.counts[PE.SKIP_PROVENANCE] += 1
                continue
            out.append(result(skeleton(self.conf, tuple(float(v) for v in b))))
            self.counts[PE.POSE_OK] += 1
        return out

    def stats(self):
        return {"counts": dict(self.counts)}


def build(pose_cfg=None, court_valid=True, pose_fail=False, conf=0.95):
    cfg = {
        "runtime": {"chunk": 5, "fp16": False, "device": "cpu", "stride": 1,
                    "isolate_component_failures": True},
        "video": {"start_sec": 0.0, "seconds": 0.0},
        "court": {"enabled": True, "emit_keypoints": False},
        "players": {"include_non_players": False, "enable_recovery": True,
                    "enable_continuity_lifecycle": True},
        "racket": {"enabled": False},
        "shuttle": {"enabled": False, "keep_best_only": True},
        "output": {}, "benchmark": {"enabled": False, "cuda_sync": False},
    }
    if pose_cfg is not None:
        cfg["pose"] = copy.deepcopy(pose_cfg)
    base = load_config()
    orig = (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
            UP.ShuttleComponent, PE.PoseEstimator)
    UP.CourtComponent = lambda *a, **k: FakeCourt(valid=court_valid)
    UP.PersonComponent = lambda *a, **k: FakePerson()
    UP.RacketComponent = lambda *a, **k: FakeNone()
    UP.ShuttleComponent = lambda *a, **k: FakeNone()
    PE.PoseEstimator = lambda mcfg, **k: FakePose(mcfg, fail=pose_fail, conf=conf, **k)
    try:
        pipe = UP.UnifiedPerceptionPipeline(cfg, base)
        recs = []
        meta = pipe.run(synth_video(), on_record=recs.append)
        return pipe, recs, meta
    finally:
        (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
         UP.ShuttleComponent, PE.PoseEstimator) = orig


THRESHOLD_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "pose_quality_thresholds.json")

GATED = {"enabled": True, "batch_size": 4,
         "provenance": {"detected": True, "recovered": True, "predicted": False},
         "quality_gate": {"enabled": True, "thresholds_file": THRESHOLD_FILE,
                          "recovered_max_status": "MEDIUM"},
         "output": {"low_quality_pose": False, "include_quality_metadata": True}}
UNGATED = {"enabled": True, "batch_size": 4, "provenance_allowlist": ["detected"]}


def players_of(recs):
    return [p for r in recs for p in r["players"]]


# ======================================================================== 1-3, 5
def test_predicted_player_never_receives_a_pose_1():
    """The whole point. Checked at the gate, in the pipeline, and in the schema."""
    g = gate()
    out = g.evaluate(result(None, PE.SKIP_PROVENANCE), "predicted", BOX)
    assert out["status"] == PQ.NOT_ATTEMPTED
    assert out["attempted"] is False
    assert out["keypoints"] is None
    assert PQ.NOT_REAL_DETECTION in out["quality"]["reasons"]

    _, recs, _ = build(pose_cfg=GATED)
    for p in players_of(recs):
        if p["provenance"] == "predicted":
            assert p["pose"]["keypoints"] is None
            assert p["pose"]["status"] == PQ.NOT_ATTEMPTED


def test_detected_eligible_player_can_receive_a_pose_2():
    g = gate()
    out = g.evaluate(result(skeleton(0.95)), "detected", BOX)
    assert out["status"] == PQ.HIGH
    assert out["attempted"] is True
    assert len(out["keypoints"]) == 17
    assert out["source"] == "measured"

    _, recs, _ = build(pose_cfg=GATED)
    graded = [p for p in players_of(recs)
              if p["pose"]["status"] in S.POSE_GRADED_STATUSES]
    assert graded, "the fixture produced no graded poses"
    assert all(p["provenance"] in ("detected", "recovered") for p in graded)


def test_recovered_player_follows_the_configured_policy_3():
    """Allowed but CAPPED. A confident recovered skeleton must not reach HIGH."""
    capped = gate(recovered_max_status="MEDIUM")
    out = capped.evaluate(result(skeleton(0.99)), "recovered", BOX)
    assert out["status"] == PQ.MEDIUM, "the recovered cap did not apply"
    assert PQ.RECOVERED_PROVENANCE_CAP in out["quality"]["reasons"]
    # the same skeleton as a detected player is HIGH, so the cap is what changed it
    assert capped.evaluate(result(skeleton(0.99)), "detected", BOX)["status"] == PQ.HIGH
    # and with no cap configured, recovered grades like anything else
    assert gate(recovered_max_status=None).evaluate(
        result(skeleton(0.99)), "recovered", BOX)["status"] == PQ.HIGH


def test_missing_differs_from_not_attempted_5():
    g = gate()
    missing = g.evaluate(result(None, PE.FAIL_INFERENCE), "detected", BOX)
    not_att = g.evaluate(result(None, PE.SKIP_PROVENANCE), "predicted", BOX)
    assert missing["status"] == PQ.MISSING and not_att["status"] == PQ.NOT_ATTEMPTED
    assert missing["attempted"] is True and not_att["attempted"] is False
    assert PQ.POSE_INFERENCE_FAILED in missing["quality"]["reasons"]
    assert PQ.NOT_REAL_DETECTION in not_att["quality"]["reasons"]
    assert missing["status"] != not_att["status"]
    # a degenerate box is NOT_ATTEMPTED too, but for its own reason
    deg = g.evaluate(result(None, PE.SKIP_DEGENERATE_BOX), "detected", BOX)
    assert deg["status"] == PQ.NOT_ATTEMPTED
    assert PQ.DEGENERATE_BOX in deg["quality"]["reasons"]


# ======================================================================== 4, 6
def test_pose_inference_failure_does_not_stop_the_pipeline_4():
    _, ok, _ = build(pose_cfg=GATED)
    _, broken, meta = build(pose_cfg=GATED, pose_fail=True)
    assert len(broken) == len(ok) == N
    assert [len(r["players"]) for r in broken] == [len(r["players"]) for r in ok]
    graded = [p for p in players_of(broken)
              if p["pose"]["status"] in S.POSE_GRADED_STATUSES]
    assert not graded, "a failing model still produced graded poses"
    missing = [p for p in players_of(broken) if p["pose"]["status"] == PQ.MISSING]
    assert missing, "the failure produced no MISSING records"
    assert all(PQ.POSE_INFERENCE_FAILED in p["pose"]["quality"]["reasons"]
               for p in missing)
    assert all(p["provenance"] != "predicted" for p in missing), \
        "a component crash blamed itself for a player that was never eligible"
    # an ineligible player is still NOT_ATTEMPTED, not swept into the failure
    for p in players_of(broken):
        if p["provenance"] == "predicted":
            assert p["pose"]["status"] == PQ.NOT_ATTEMPTED
            assert PQ.NOT_REAL_DETECTION in p["pose"]["quality"]["reasons"]
    # the error is recorded, not swallowed
    assert meta["component_failures"]["failure_counts"].get("pose", 0) > 0
    assert "pose exploded" in \
        meta["component_failures"]["first_error_per_component"]["pose"]
    assert all(r["diagnostics"]["pose_status"] == "failed" for r in broken)


def test_no_stale_pose_carries_between_frames_6():
    """
    A carried-forward skeleton would show as the identical 17 coordinates reappearing
    for the same track after a frame that produced none. The gate holds no per-frame
    state, so this is a structural property - and it is checked anyway.
    """
    g = gate()
    a = g.evaluate(result(skeleton(0.95)), "detected", BOX)
    b = g.evaluate(result(None, PE.FAIL_INFERENCE), "detected", BOX)
    c = g.evaluate(result(None, PE.SKIP_PROVENANCE), "predicted", BOX)
    assert a["keypoints"] is not None
    assert b["keypoints"] is None and c["keypoints"] is None
    assert not hasattr(g, "_last") and not hasattr(g, "previous")
    # in the pipeline: a failing model yields no keypoints anywhere, ever
    _, broken, _ = build(pose_cfg=GATED, pose_fail=True)
    assert all(p["pose"]["keypoints"] is None for p in players_of(broken))


# ======================================================================== 7, 8, 9
def test_invalid_coordinates_are_rejected_safely_7():
    g = gate()
    for bad in (float("nan"), float("inf"), -float("inf")):
        for field in (0, 1, 2):                       # x, y, confidence
            kps = skeleton(0.95)
            k = list(kps[5])
            k[field] = bad
            kps[5] = tuple(k)
            out = g.evaluate(result(kps), "detected", BOX)
            # degrades cleanly rather than crashing, and publishes nothing
            assert out["status"] == PQ.MISSING, f"{bad} in field {field} was graded"
            assert out["keypoints"] is None
            assert PQ.POSE_INFERENCE_FAILED in out["quality"]["reasons"]
            txt = json.dumps(out, default=str)
            assert "NaN" not in txt and "Infinity" not in txt
            S.validate(_record_with(out))
    # a degenerate box degrades the same way instead of dividing by zero
    for box in ((10.0, 10.0, 10.0, 200.0), (10.0, 10.0, float("nan"), 200.0)):
        out = g.evaluate(result(skeleton(0.95)), "detected", box)
        assert out["status"] == PQ.MISSING and out["keypoints"] is None


def test_nan_and_infinity_never_enter_json_8():
    _, recs, _ = build(pose_cfg=GATED)
    txt = json.dumps(to_jsonable(recs), separators=(",", ":"))
    assert "NaN" not in txt and "Infinity" not in txt
    for r in recs:
        S.assert_no_nan(r)
    for p in players_of(recs):
        q = p["pose"].get("quality") or {}
        for k in ("overall_score", "mean_keypoint_confidence",
                  "minimum_keypoint_confidence", "critical_lower_body_confidence"):
            v = q.get(k)
            assert v is None or math.isfinite(v)


def test_geometry_failure_produces_an_explicit_reason_9():
    g = gate()
    # a collapsed skeleton: every joint on one point
    collapsed = [(150.0, 200.0, 0.95)] * 17
    out = g.evaluate(result(collapsed), "detected", BOX)
    assert out["status"] == PQ.LOW
    assert PQ.INVALID_SKELETON_GEOMETRY in out["quality"]["reasons"]
    assert out["quality"]["geometry_valid"] is False
    assert PQ.GEOM_COLLAPSED in out["quality"]["geometry_failures"]

    # a catastrophic transform: one joint far outside the box
    far = skeleton(0.95)
    far[9] = (BOX[0] - 5000.0, BOX[1], 0.95)
    out2 = g.evaluate(result(far), "detected", BOX)
    assert out2["status"] == PQ.LOW
    assert PQ.KEYPOINT_OUT_OF_BOUNDS in out2["quality"]["reasons"]
    assert PQ.GEOM_OUT_OF_BOUNDS in out2["quality"]["geometry_failures"]

    # and a perfectly ordinary skeleton is NOT rejected
    assert g.evaluate(result(skeleton(0.95)), "detected", BOX)[
        "quality"]["geometry_valid"] is True


def test_geometry_bounds_do_not_reject_real_badminton_poses():
    """
    The bounds were placed beyond the most extreme REAL annotated train pose on purpose.
    A wide lunge and a deep jump must both survive, or the check is policing posture
    rather than detecting failure.
    """
    g = gate()
    for box in ((0.0, 0.0, 400.0, 120.0),        # very wide: a full lunge
                (0.0, 0.0, 80.0, 400.0),         # very tall: a jump smash
                (0.0, 0.0, 60.0, 60.0)):         # small, far-court
        out = g.evaluate(result(skeleton(0.95, box)), "detected", box)
        assert out["quality"]["geometry_valid"] is True, f"rejected a real pose in {box}"


# ======================================================================== 10, 11
def test_court_invalid_frame_produces_unknown_not_a_guess_10():
    assert PQ.court_distance_from_position(None) == PQ.UNKNOWN
    assert PQ.court_distance_from_position(float("nan")) == PQ.UNKNOWN
    assert PQ.court_distance_from_position("nonsense") == PQ.UNKNOWN
    assert PQ.court_distance_from_position(2.0) == PQ.NEAR
    assert PQ.court_distance_from_position(9.0) == PQ.FAR

    _, recs, _ = build(pose_cfg=GATED, court_valid=False)
    assert all(r["court"]["valid"] is False for r in recs)
    for p in players_of(recs):
        q = p["pose"]["quality"]
        assert q["court_distance"] == "UNKNOWN"
        assert PQ.COURT_DISTANCE_UNKNOWN in q["reasons"] or not p["pose"]["attempted"]
    # court failure must not suppress pose
    graded = [p for p in players_of(recs)
              if p["pose"]["status"] in S.POSE_GRADED_STATUSES]
    assert graded, "a court-invalid frame produced no poses at all"


def test_far_court_follows_the_configured_policy_11():
    """FAR is a warning under the locked policy. A cap, when configured, must bite."""
    warn = gate()                                     # far_max_status: None
    out = warn.evaluate(result(skeleton(0.99)), "detected", BOX, PQ.FAR)
    assert out["status"] == PQ.HIGH
    assert PQ.FAR_COURT in out["quality"]["reasons"]
    assert out["quality"]["court_distance"] == "FAR"

    capped = gate(thresholds=thresholds(court={"far_max_status": "MEDIUM",
                                               "net_y_m": 6.70}))
    out2 = capped.evaluate(result(skeleton(0.99)), "detected", BOX, PQ.FAR)
    assert out2["status"] == PQ.MEDIUM
    assert PQ.FAR_COURT in out2["quality"]["reasons"]
    # NEAR is never capped by the FAR policy
    assert capped.evaluate(result(skeleton(0.99)), "detected", BOX,
                           PQ.NEAR)["status"] == PQ.HIGH


def test_an_unknown_court_distance_never_downgrades():
    """
    Roughly two thirds of production frames have no valid court. Capping on UNKNOWN
    would delete the quality signal from the majority of footage for a reason that says
    nothing about the pose.
    """
    g = gate()
    out = g.evaluate(result(skeleton(0.99)), "detected", BOX, PQ.UNKNOWN)
    assert out["status"] == PQ.HIGH
    assert PQ.COURT_DISTANCE_UNKNOWN in out["quality"]["reasons"]


# ======================================================================== 12, 13
def test_wrist_restrictions_survive_a_high_body_quality_12():
    """
    Measured wrist PCK@0.10 is 0.736/0.783 with a 64-71 px p90. No amount of body
    confidence changes that, so wrist_trajectory is restricted at HIGH too.
    """
    g = gate()
    out = g.evaluate(result(skeleton(0.99)), "detected", BOX)
    assert out["status"] == PQ.HIGH
    q = out["quality"]
    assert PQ.F_WRIST in q["restricted_features"]
    assert PQ.F_WRIST not in q["reliable_features"]
    assert PQ.F_SHUTTLE_CONTACT in q["restricted_features"]
    for status in (PQ.HIGH, PQ.MEDIUM, PQ.LOW):
        rel, res = PQ.capabilities(status)
        assert PQ.F_WRIST in res and PQ.F_WRIST not in rel
    # a high-confidence wrist drops the WRIST_CONFIDENCE_LOW reason but unlocks nothing
    low_wrist = skeleton(0.99)
    for j in (9, 10):
        low_wrist[j] = (low_wrist[j][0], low_wrist[j][1], 0.20)
    o2 = g.evaluate(result(low_wrist), "detected", BOX)
    assert PQ.WRIST_CONFIDENCE_LOW in o2["quality"]["reasons"]
    assert PQ.WRIST_CONFIDENCE_LOW not in out["quality"]["reasons"]
    assert PQ.F_WRIST in o2["quality"]["restricted_features"]


def test_left_right_dependent_features_are_always_restricted_13():
    g = gate()
    for conf in (0.99, 0.95, 0.70, 0.40):
        out = g.evaluate(result(skeleton(conf)), "detected", BOX)
        q = out["quality"]
        assert q["left_right_reliable"] is False
        assert PQ.LEFT_RIGHT_UNRELIABLE in q["reasons"]
        for f in (PQ.F_LEFT_RIGHT, PQ.F_RACKET_HAND, PQ.F_FOREHAND_BACKHAND):
            assert f in q["restricted_features"]
            assert f not in q["reliable_features"]


def test_there_is_no_fabricated_left_right_confidence():
    """
    Mirrored persons measured 0.883 mean confidence against 0.895 for the rest - no
    signal. A `left_right_confidence` field would be an invented number, so none exists.
    """
    out = gate().evaluate(result(skeleton(0.99)), "detected", BOX)
    flat = json.dumps(out).lower()
    for forbidden in ("left_right_confidence", "side_confidence",
                      "handedness_confidence", "dominant_hand"):
        assert forbidden not in flat


def test_the_schema_refuses_a_true_left_right_reliable():
    """Enforced at serialisation, so a future module cannot route around the policy."""
    out = gate().evaluate(result(skeleton(0.95)), "detected", BOX)
    out["quality"]["left_right_reliable"] = True
    try:
        S.validate(_record_with(out))
        raised = False
    except S.SchemaError:
        raised = True
    assert raised, "left_right_reliable=true was accepted"


def test_the_schema_refuses_a_true_occlusion_measured():
    out = gate().evaluate(result(skeleton(0.95)), "detected", BOX)
    out["quality"]["occlusion_measured"] = True
    try:
        S.validate(_record_with(out))
        raised = False
    except S.SchemaError:
        raised = True
    assert raised, "occlusion_measured=true was accepted despite an all-v=2 corpus"


def test_occlusion_is_never_claimed():
    out = gate().evaluate(result(skeleton(0.99)), "detected", BOX)
    assert out["quality"]["occlusion_measured"] is False
    assert PQ.F_OCCLUSION in out["quality"]["restricted_features"]
    assert PQ.F_OCCLUSION in PQ.ALWAYS_RESTRICTED


# ======================================================================== 14, 15
def test_pose_disabled_output_is_byte_identical_14():
    _, off, _ = build(pose_cfg=None)
    _, disabled, _ = build(pose_cfg={"enabled": False})
    _, gate_absent, _ = build(pose_cfg={"enabled": False,
                                        "quality_gate": {"enabled": True}})
    a = json.dumps(to_jsonable(off), separators=(",", ":"))
    assert a == json.dumps(to_jsonable(disabled), separators=(",", ":"))
    assert a == json.dumps(to_jsonable(gate_absent), separators=(",", ":")), \
        "asking for the gate while pose is off changed the output"
    for p in players_of(off):
        assert "pose" not in p and set(p) == LEGACY_PLAYER_KEYS


def test_everything_except_pose_is_unchanged_when_the_gate_runs_15():
    _, off, _ = build(pose_cfg=None)
    _, on, _ = build(pose_cfg=GATED)
    assert len(off) == len(on)
    for ro, rn in zip(off, on):
        assert [p["local_track_id"] for p in ro["players"]] == \
               [p["local_track_id"] for p in rn["players"]], "track ids changed"
        stripped = json.loads(json.dumps(to_jsonable(rn)))
        for p in stripped["players"]:
            assert set(p) == LEGACY_PLAYER_KEYS | {"pose"}, \
                "the gate added a player-level key"
            p.pop("pose")
        assert stripped["diagnostics"].pop("pose_status") == "ok"
        assert stripped == json.loads(json.dumps(to_jsonable(ro))), \
            "the gate changed something other than pose"


def test_the_gate_adds_no_new_diagnostics_or_top_level_key():
    _, off, _ = build(pose_cfg=None)
    _, on, _ = build(pose_cfg=GATED)
    assert set(on[0]) == set(off[0])
    assert set(on[0]["diagnostics"]) - set(off[0]["diagnostics"]) == {"pose_status"}
    assert set(on[0]["system"]) == set(off[0]["system"])
    assert S.SCHEMA_VERSION == "1.0"
    assert all(r["schema_version"] == "1.0" for r in on)


# ======================================================================== 16, 17
def test_quality_thresholds_come_only_from_validation_16():
    doc = json.load(open(THRESHOLD_FILE, encoding="utf-8"))
    lock = doc["decision_lock"]
    assert lock["locked"] is True
    assert lock["selection_split"] == "valid"
    assert lock["frozen_test_used_for_selection"] is False
    assert doc["selected_on"]["grid"] in ("blind_grid", "measured_grid")
    # the loader refuses anything else
    for bad in ({"selection_split": "test"}, {"locked": False},
                {"frozen_test_used_for_selection": True}):
        d = copy.deepcopy(doc)
        d["decision_lock"].update(bad)
        try:
            PQ.Thresholds(d, "bad")
            raised = False
        except ValueError:
            raised = True
        assert raised, f"an unlocked/test-selected threshold file was accepted: {bad}"


def test_the_frozen_test_cannot_influence_threshold_selection_17():
    """Structural, not a promise: the calibration script cannot read the test split."""
    from scripts import calibrate_pose_quality as CAL
    assert CAL.CALIBRATION_SPLIT == "valid"
    for split in ("test", "train", "anything"):
        try:
            CAL._forbid_test(split)
            raised = False
        except ValueError:
            raised = True
        assert raised, f"calibration accepted split {split!r}"
    assert CAL._forbid_test("valid") == "valid"
    src = open(CAL.__file__, encoding="utf-8").read()
    assert 'ap.add_argument("--split", default=CALIBRATION_SPLIT)' in src


# ======================================================================== 18
def test_quality_labels_correlate_with_measured_accuracy_18():
    """
    THE ACCEPTANCE PROPERTY, read from the frozen-test evaluation artefact.

    A gate whose labels do not track accuracy is decorative metadata. This asserts the
    measured separation rather than re-deriving it, so the test fails if the artefact
    ever stops supporting the claim the report makes.
    """
    p = os.path.join(os.path.dirname(THRESHOLD_FILE), "outputs", "pose_quality",
                     "gate_eval_test.json")
    if not os.path.exists(p):
        return                                  # evaluation not run in this checkout
    d = json.load(open(p, encoding="utf-8"))
    got = {r["quality"]: r for r in d["by_quality_level"]}
    assert got["HIGH"]["PCK@0.10"] > got["MEDIUM"]["PCK@0.10"] > got["LOW"]["PCK@0.10"]
    assert d["separation"]["acceptance"] == "PASS"
    assert d["separation"]["HIGH_minus_LOW_PCK@0.10"] > 0.10
    assert min(got[k]["persons"] for k in ("HIGH", "MEDIUM", "LOW")) >= 20
    assert d["decision_lock"]["selection_split"] == "valid"


def test_the_gate_grades_monotonically_by_confidence():
    """Directly: the same skeleton at falling confidence must not grade UP."""
    g = gate()
    order = {PQ.LOW: 0, PQ.MEDIUM: 1, PQ.HIGH: 2}
    seen = [order[g.evaluate(result(skeleton(c)), "detected", BOX)["status"]]
            for c in (0.99, 0.95, 0.88, 0.87, 0.80, 0.65, 0.50, 0.30)]
    assert seen == sorted(seen, reverse=True), f"grading was not monotone: {seen}"
    assert seen[0] == 2 and seen[-1] == 0, "the sweep never reached both ends"


# ======================================================================== 19, 20
def test_batch_size_remains_4_19():
    doc = json.load(open(os.path.join(os.path.dirname(THRESHOLD_FILE), "config",
                                      "unified_pipeline.yaml"), encoding="utf-8")
                    ) if False else None
    import yaml
    with open(os.path.join(os.path.dirname(THRESHOLD_FILE), "config",
                           "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg["pose"]["batch_size"] == 4
    assert resolve_pose_config(cfg)["batch_size"] == 4
    pipe, _, _ = build(pose_cfg=GATED)
    assert pipe.pose.batch_size == 4
    del doc


def test_pose_weights_sha256_is_unchanged_20():
    """
    The digest recorded before and after the frozen-test evaluation, and the one pinned
    in the config comment, must all agree. Nothing in this task retrains or fine-tunes.
    """
    expected = "85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf"
    root = os.path.dirname(THRESHOLD_FILE)
    with open(os.path.join(root, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        assert expected in f.read(), "the config no longer pins the measured checkpoint"
    p = os.path.join(root, "outputs", "pose_quality", "gate_eval_test.json")
    if not os.path.exists(p):
        return
    d = json.load(open(p, encoding="utf-8"))
    assert d["checkpoint_unchanged"] is True
    assert d["checkpoint_sha256_before"]["sha256"] == expected
    assert d["checkpoint_sha256_after"]["sha256"] == expected


# ============================================================ config resolution
def test_predicted_provenance_is_a_hard_config_error():
    for cfg in ({"pose": {"enabled": True, "provenance": {"predicted": True}}},
                {"pose": {"enabled": True,
                          "provenance_allowlist": ["detected", "predicted"]}}):
        try:
            resolve_pose_config(cfg)
            raised = False
        except ConfigError:
            raised = True
        assert raised, f"a config posing predicted players was accepted: {cfg}"


def test_two_provenance_spellings_must_agree():
    ok = resolve_pose_config({"pose": {"enabled": True,
                                       "provenance": {"recovered": False},
                                       "provenance_allowlist": ["detected"]}})
    assert ok["provenance_allowlist"] == ("detected",)
    try:
        resolve_pose_config({"pose": {"enabled": True,
                                      "provenance": {"recovered": False},
                                      "provenance_allowlist": ["detected",
                                                               "recovered"]}})
        raised = False
    except ConfigError:
        raised = True
    assert raised, "two disagreeing provenance settings were accepted"


def test_the_quality_gate_is_off_unless_asked_for():
    """Backward compatibility: a config that never mentions the gate keeps its output."""
    r = resolve_pose_config({"pose": {"enabled": True}})
    assert r["quality_gate"]["enabled"] is False
    assert resolve_pose_config({"pose": {"enabled": True, "quality_gate": {}}})[
        "quality_gate"]["enabled"] is True
    pipe, _, _ = build(pose_cfg=UNGATED)
    assert pipe.pose_gate is None


def test_unknown_pose_config_keys_are_errors_not_silent_no_ops():
    for cfg in ({"pose": {"enabled": True, "quality_gate": {"typo": 1}}},
                {"pose": {"enabled": True, "output": {"low_qualty_pose": True}}},
                {"pose": {"enabled": True, "provenance": {"detcted": True}}}):
        try:
            resolve_pose_config(cfg)
            raised = False
        except ConfigError:
            raised = True
        assert raised, f"a typo was silently ignored: {cfg}"


def test_the_production_config_matches_the_measured_policy():
    import yaml
    with open(os.path.join(os.path.dirname(THRESHOLD_FILE), "config",
                           "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    r = resolve_pose_config(cfg)
    assert r["provenance"]["predicted"] is False
    assert r["quality_gate"]["enabled"] is True
    assert r["quality_gate"]["recovered_max_status"] == "MEDIUM"
    assert r["output"]["low_quality_pose"] is False
    assert r["output"]["include_quality_metadata"] is True
    # the shuttle production threshold is untouched by any of this
    assert cfg["shuttle"]["threshold"] == 0.55


# ============================================================ output policy
def test_a_low_quality_pose_withholds_its_keypoints_by_default():
    g = gate(emit_low_quality_keypoints=False)
    out = g.evaluate(result(skeleton(0.30)), "detected", BOX)
    assert out["status"] == PQ.LOW
    assert out["keypoints"] is None, "a rejected skeleton was published anyway"
    assert out["source"] is None
    assert out["quality"]["reasons"], "no reason was given for withholding it"
    assert out["quality"]["reliable_features"] == []
    # and the withholding is a POLICY, reversible for auditing
    g2 = gate(emit_low_quality_keypoints=True)
    out2 = g2.evaluate(result(skeleton(0.30)), "detected", BOX)
    assert out2["status"] == PQ.LOW and len(out2["keypoints"]) == 17


def test_absence_and_rejection_are_distinguishable():
    g = gate()
    states = {
        "never_looked": g.evaluate(result(None, PE.SKIP_PROVENANCE), "predicted", BOX),
        "looked_and_failed": g.evaluate(result(None, PE.FAIL_INFERENCE), "detected", BOX),
        "looked_and_rejected": g.evaluate(result(skeleton(0.30)), "detected", BOX),
        "looked_and_accepted": g.evaluate(result(skeleton(0.99)), "detected", BOX),
    }
    assert len({(s["status"], s["attempted"], s["keypoints"] is None)
                for s in states.values()}) == 4, "two states are indistinguishable"


def test_quality_metadata_can_be_suppressed_without_losing_the_status():
    g = gate(include_quality_metadata=False)
    out = g.evaluate(result(skeleton(0.99)), "detected", BOX)
    assert "quality" not in out
    assert out["status"] == PQ.HIGH and len(out["keypoints"]) == 17
    S.validate(_record_with(out))


# ============================================================ vocabulary / schema
def test_the_schema_and_the_gate_agree_on_the_vocabulary():
    assert set(S.POSE_STATUSES) == set(PQ.STATUSES)
    assert set(S.POSE_GRADED_STATUSES) == {PQ.HIGH, PQ.MEDIUM, PQ.LOW}
    assert set(S.POSE_COURT_DISTANCES) == set(PQ.COURT_DISTANCES)
    assert S.POSE_N_KEYPOINTS == PQ.N_KP == 17


def test_every_reason_code_the_gate_can_emit_is_declared():
    g = gate()
    g.evaluate(result(skeleton(0.99)), "detected", BOX, PQ.FAR)
    g.evaluate(result(skeleton(0.30)), "recovered", BOX, PQ.UNKNOWN)
    g.evaluate(result([(150.0, 200.0, 0.9)] * 17), "detected", BOX, PQ.NEAR)
    g.evaluate(result(None, PE.SKIP_PROVENANCE), "predicted", BOX)
    g.evaluate(result(None, PE.FAIL_INFERENCE), "detected", BOX)
    g.evaluate(result(None, PE.SKIP_DEGENERATE_BOX), "detected", BOX)
    g.not_attempted()
    assert set(g.reason_counts) <= set(PQ.REASON_CODES)
    assert len(g.reason_counts) >= 8, "the fixture failed to exercise the vocabulary"


def test_reliable_and_restricted_always_partition_the_feature_set():
    for status in PQ.STATUSES:
        rel, res = PQ.capabilities(status)
        assert set(rel) | set(res) == set(PQ.ALL_FEATURES)
        assert not (set(rel) & set(res))
        for f in PQ.ALWAYS_RESTRICTED:
            assert f in res, f"{f} was permitted at {status}"


def test_no_permitted_feature_depends_on_a_named_side():
    """
    The property that makes the capability matrix safe under mirroring.

    A mirrored skeleton has the right SET of joint positions with the labels exchanged, so
    a side-agnostic quantity survives it and a side-attributed one does not. If a feature
    ever moves into `reliable` while depending on a named side, ~13.5% of players would be
    silently wrong and no reason code would say so.
    """
    for status in PQ.STATUSES:
        rel, _ = PQ.capabilities(status)
        assert not (set(rel) & set(PQ.SIDE_DEPENDENT)), \
            f"{status} permits a side-dependent feature: " \
            f"{sorted(set(rel) & set(PQ.SIDE_DEPENDENT))}"
    assert set(PQ.SIDE_DEPENDENT) <= set(PQ.ALWAYS_RESTRICTED)


def test_low_and_worse_permit_nothing():
    for status in (PQ.LOW, PQ.MISSING, PQ.NOT_ATTEMPTED):
        rel, _ = PQ.capabilities(status)
        assert rel == [], f"{status} permitted {rel}"


def test_the_schema_rejects_keypoints_on_a_predicted_player_in_the_gated_shape():
    out = gate().evaluate(result(skeleton(0.95)), "detected", BOX)
    try:
        S.validate(_record_with(out, provenance="predicted"))
        raised = False
    except S.SchemaError:
        raised = True
    assert raised, "a predicted player carried keypoints through the gated schema"
    # while a NOT_ATTEMPTED record on a prediction is fine - that is the point
    na = gate().evaluate(result(None, PE.SKIP_PROVENANCE), "predicted", BOX)
    S.validate(_record_with(na, provenance="predicted"))


def test_the_schema_rejects_an_inconsistent_gated_record():
    good = gate().evaluate(result(skeleton(0.95)), "detected", BOX)

    def rejects(mutate):
        p = copy.deepcopy(good)
        mutate(p)
        try:
            S.validate(_record_with(p))
            return False
        except S.SchemaError:
            return True

    assert rejects(lambda p: p.update(status="EXCELLENT"))
    assert rejects(lambda p: p.update(attempted="yes"))
    assert rejects(lambda p: p.update(status="MISSING"))          # keypoints present
    assert rejects(lambda p: p.update(status="NOT_ATTEMPTED", attempted=True))
    assert rejects(lambda p: p.update(source="interpolated"))
    assert rejects(lambda p: p["quality"].update(court_distance="MIDDLE"))
    assert rejects(lambda p: p["quality"].update(reasons="LOW_MEAN_CONFIDENCE"))
    assert rejects(lambda p: p["keypoints"].pop())
    assert rejects(lambda p: p["keypoints"][0].update(x=float("nan")))


def test_an_ungraded_record_may_not_claim_reliable_features():
    out = gate().evaluate(result(None, PE.FAIL_INFERENCE), "detected", BOX)
    out["quality"]["reliable_features"] = [PQ.F_POSITION]
    try:
        S.validate(_record_with(out))
        raised = False
    except S.SchemaError:
        raised = True
    assert raised, "a MISSING pose was allowed to permit analytics"


def test_a_keypointless_record_may_not_declare_a_source():
    out = gate().evaluate(result(None, PE.FAIL_INFERENCE), "detected", BOX)
    out["source"] = "measured"
    try:
        S.validate(_record_with(out))
        raised = False
    except S.SchemaError:
        raised = True
    assert raised, "a pose with no keypoints declared itself measured"


# ============================================================ wiring / alignment
def test_the_gate_is_index_aligned_to_its_own_player():
    """The fake scales its skeleton to the box, so a swap is visible in the output."""
    _, recs, _ = build(pose_cfg=GATED)
    checked = 0
    for r in recs:
        for p in r["players"]:
            kps = p["pose"].get("keypoints")
            if not kps:
                continue
            x1, y1, x2, y2 = p["bbox"]
            for k in kps:
                assert x1 - 1 <= k["x"] <= x2 + 1, "pose belongs to another player"
                assert y1 - 1 <= k["y"] <= y2 + 1
            checked += 1
    assert checked > 0


def test_the_gate_is_timed_as_its_own_stage():
    _, _, meta = build(pose_cfg=GATED)
    st = meta["stage_timing"]
    assert "pose_quality_gate" in st and "pose" in st
    assert st["pose_quality_gate"]["frames_per_call"] == 1.0, \
        "the gate must be timed per frame, not amortised over a chunk"


def test_gate_statistics_reach_the_manifest():
    _, _, meta = build(pose_cfg=GATED)
    g = meta["pose_quality_gate"]
    assert set(g["counts"]) == set(PQ.STATUSES)
    assert g["thresholds"]["selection_split"] == "valid"
    assert g["recovered_max_status"] == "MEDIUM"
    assert g["emit_low_quality_keypoints"] is False
    assert meta["pose"]["provenance_policy"]["predicted"] is False
    _, _, off = build(pose_cfg=None)
    assert "pose_quality_gate" not in off


def test_court_position_and_court_distance_come_from_one_solve():
    """Two independent solves are two chances for the record to contradict itself."""
    _, recs, _ = build(pose_cfg=GATED, court_valid=True)
    checked = 0
    for r in recs:
        for p in r["players"]:
            cp, cd = p["court_position"], p["pose"]["quality"]["court_distance"]
            if cp is None:
                assert cd == "UNKNOWN"
            else:
                assert cd == ("NEAR" if cp["y"] < 6.70 else "FAR")
                checked += 1
    assert checked > 0, "the fixture produced no court positions"


def test_an_old_consumer_still_works_against_a_gated_record():
    _, recs, _ = build(pose_cfg=GATED)
    for r in recs:
        for p in r["players"]:
            _ = (p["local_track_id"], tuple(p["bbox"]), p["provenance"],
                 p["confidence"], p["is_player"])
        S.validate(r)


def test_gated_output_is_deterministic():
    _, a, _ = build(pose_cfg=GATED)
    _, b, _ = build(pose_cfg=GATED)
    assert json.dumps(to_jsonable(a), separators=(",", ":")) == \
           json.dumps(to_jsonable(b), separators=(",", ":"))


# ---------------------------------------------------------------------- helper
def _record_with(pose, provenance="detected"):
    court = S.make_court(False, reason_invalid="test")
    pl = S.make_player(1, (10, 10, 50, 120),
                       0.9 if provenance != "predicted" else None,
                       provenance, True, pose=pose)
    return S.make_frame_record("v", 0, 0.0, court, [pl], [], None,
                               {k: "ok" for k in S.COMPONENTS})


if __name__ == "__main__":
    main(dict(globals()), "test_pose_quality_gate")
