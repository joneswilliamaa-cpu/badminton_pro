"""
The STABLE / GLOBAL PLAYER IDENTITY contract. No GPU, no weights.

THREE PROPERTIES THIS FILE EXISTS TO PROTECT
    1. A false MERGE is worse than a false split. Every ambiguous or unsupported case must
       resolve to a NEW identity, never to the best available candidate.
    2. `global_player_id` is null, and no configuration can change that.
    3. Missing evidence is NULL, never zero - at the scorer, at the combiner and at the
       serialisation boundary.

NO EXISTING TEST IS MODIFIED. Identity is additive and off unless configured, so the
frozen player key set that test_pose_integration_contract and test_pose_quality_gate pin
is untouched.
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
import src.identity.evidence as EV
import src.unified_pipeline as UP
from player_tracking.config import load_config
from player_tracking.court_mapper import CourtFrame
from player_tracking.schemas import Detection, TrackState, to_jsonable
from src.config_validation import ConfigError, resolve_identity_config
from src.identity.appearance import AppearanceEmbedder, DISABLED, EXPERIMENTAL
from src.identity.manager import IdentityModel, StableIdentityManager
from src.schemas import perception_schema as S
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MODEL_FILE = os.path.join(ROOT, "identity_model.json")
FPS, N, W, H = 30.0, 24, 320, 180
_TMP = {}

LEGACY_PLAYER_KEYS = frozenset({
    "local_track_id", "global_player_id", "bbox", "confidence", "provenance",
    "confirmed", "court_position", "foot_image_xy", "track_age_frames",
    "frames_since_seen", "frames_since_real_detection", "is_player", "court_half"})


# ------------------------------------------------------------------------ fixtures
def model() -> IdentityModel:
    return IdentityModel.load(MODEL_FILE)


def cfg(**over) -> dict:
    c = resolve_identity_config({"identity": {"enabled": True}})
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(c.get(k), dict):
            c[k] = {**c[k], **v}
        else:
            c[k] = v
    return c


class FakeTrack:
    """The minimum surface the identity layer touches. Nothing else is invented."""

    def __init__(self, track_id, bbox, court_xy=None, source="high_confidence",
                 confirmed=True):
        self.track_id = int(track_id)
        self.bbox = list(bbox)
        self.court_xy = court_xy
        self.detection_source = source
        self.state = TrackState.CONFIRMED if confirmed else TrackState.TENTATIVE

    def velocity_mps(self, fps):
        return None


def manager(**over) -> StableIdentityManager:
    return StableIdentityManager(cfg(**over), video_id="vid", fps=FPS, model=model())


def feed(mgr, frames, court_valid=True, shot_id=1, **kw):
    """Run a list of per-frame track lists through the manager."""
    out = []
    for i, tracks in enumerate(frames):
        out.append(mgr.update(i, tracks, court_valid, shot_id, **kw))
    return out


def steady(track_id, n, x=100.0, court=(3.0, 3.0), source="high_confidence",
           confirmed=True, start=0):
    """`n` frames of one track sitting still - enough to build a usable profile."""
    return [[FakeTrack(track_id, (x, 100, x + 60, 300), court, source, confirmed)]
            for _ in range(n)]


# ------------------------------------------------------------------ pipeline fakes
def synth_video():
    if "path" in _TMP:
        return _TMP["path"]
    d = tempfile.mkdtemp(prefix="identity_")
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


def build(identity_cfg=None, court_valid=True, break_identity=False):
    conf = {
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
    if identity_cfg is not None:
        conf["identity"] = copy.deepcopy(identity_cfg)
    base = load_config()
    orig = (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
            UP.ShuttleComponent)
    UP.CourtComponent = lambda *a, **k: FakeCourt(valid=court_valid)
    UP.PersonComponent = lambda *a, **k: FakePerson()
    UP.RacketComponent = lambda *a, **k: FakeNone()
    UP.ShuttleComponent = lambda *a, **k: FakeNone()
    try:
        pipe = UP.UnifiedPerceptionPipeline(conf, base)
        recs = []
        if break_identity:
            # Patched on the CLASS, not on the instance. `run()` constructs the manager
            # itself - the video id and frame rate are properties of the video - so an
            # instance patch applied before `run()` is silently discarded, and the
            # injected failure would never fire.
            def boom(*_a, **_k):
                raise RuntimeError("identity exploded")
            real_update = StableIdentityManager.update
            StableIdentityManager.update = boom
            try:
                meta = pipe.run(synth_video(), on_record=recs.append)
            finally:
                StableIdentityManager.update = real_update
            return pipe, recs, meta
        meta = pipe.run(synth_video(), on_record=recs.append)
        return pipe, recs, meta
    finally:
        (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
         UP.ShuttleComponent) = orig


ON = {"enabled": True}


def players_of(recs):
    return [p for r in recs for p in r["players"]]


# ======================================================================== 1, 2, 3
def test_no_identity_is_assigned_to_a_tentative_track_1():
    mgr = manager()
    feed(mgr, steady(1, 12, confirmed=False))
    assert mgr.by_track == {}, "a never-confirmed track was given an identity"
    assert mgr.record_for(1)["stable_player_id"] is None
    assert mgr.record_for(1)["identity_source"] == EV.SRC_UNKNOWN
    # and the profile refuses it explicitly
    prof = mgr.profiles[1]
    assert prof.reliable_observation_count == 0
    assert not prof.usable_for_identity(mgr.reliability)


def test_predicted_only_records_cannot_create_identity_evidence_2():
    mgr = manager()
    feed(mgr, steady(1, 20, source="predicted"))
    assert mgr.by_track == {}, "a predicted-only track was given an identity"
    prof = mgr.profiles[1]
    assert prof.n_predicted == 20 and prof.reliable_observation_count == 0
    assert prof.representative_boxes == [], "a predicted box entered the profile"
    assert prof.court_position_history == []
    ok, why = EV.TrackIdentityProfile.observation_is_reliable(
        "predicted", True, (60, 200), mgr.reliability)
    assert ok is False and why == "PREDICTED_OBSERVATION"


def test_predicted_records_cannot_create_pose_derived_identity_evidence_3():
    """
    Pose evidence is only ever built from RELIABLE observations, and a predicted
    observation is never reliable - so a Kalman box cannot contribute a pose feature to
    an identity decision by any route.
    """
    mgr = manager()
    feed(mgr, steady(1, 20, source="predicted"))
    assert mgr.profiles[1].pose_features is None
    ev = EV.score_pair({"gap_frames": 10, "same_shot": True,
                        "pose_similarity": None}, mgr.model.raw)
    assert ev.pose is None
    # and a pose score never reaches the combined value while it is None
    v, meta = ev.combine({"pose": 1.0})
    assert v is None and meta["components_used"] == []


# ======================================================================== 4, 5, 6, 7
def test_track_fragmentation_can_reuse_a_stable_player_id_4():
    """The whole point: one player, two tracker ids, one stable id."""
    mgr = manager()
    frames = steady(1, 10, court=(3.0, 3.0))
    frames += [[] for _ in range(5)]                       # the track dies
    frames += steady(2, 10, court=(3.1, 3.05))             # reborn, same place
    feed(mgr, frames)
    a = mgr.by_track.get(1)
    b = mgr.by_track.get(2)
    assert a is not None and b is not None
    assert a == b, f"fragmentation created a second identity: {a} vs {b}"
    assert mgr.counts[EV.MATCH_EXISTING_STABLE_ID] == 1
    ev = [e for e in mgr.events if e["new_track_id"] == 2][0]
    assert ev["identity_score"] is not None and ev["identity_score"] >= 0.4


def test_a_different_player_is_not_falsely_merged_5():
    mgr = manager()
    frames = steady(1, 10, x=100.0, court=(1.0, 1.0))
    frames += [[] for _ in range(5)]
    frames += steady(2, 10, x=900.0, court=(9.0, 11.0))    # far across the court
    feed(mgr, frames)
    assert mgr.by_track[1] != mgr.by_track[2], "two players were merged"
    assert mgr.counts[EV.MATCH_EXISTING_STABLE_ID] == 0


def test_an_ambiguous_candidate_remains_unresolved_6():
    """Two old identities equally close to one new track must not be guessed between."""
    mgr = manager()
    frames = [[FakeTrack(1, (100, 100, 160, 300), (3.0, 3.0)),
               FakeTrack(2, (300, 100, 360, 300), (3.0, 3.02))] for _ in range(10)]
    frames += [[] for _ in range(5)]
    frames += [[FakeTrack(3, (200, 100, 260, 300), (3.0, 3.01))] for _ in range(10)]
    feed(mgr, frames)
    ev = [e for e in mgr.events if e["new_track_id"] == 3][0]
    assert ev["outcome"] == EV.AMBIGUOUS, f"ambiguity was resolved anyway: {ev}"
    assert ev["score_margin"] is not None and ev["score_margin"] < 0.05
    assert mgr.by_track[3] not in (mgr.by_track[1], mgr.by_track[2]), \
        "an ambiguous track inherited an identity"


def test_one_to_one_assignment_prevents_a_duplicate_identity_7():
    """Two new tracks may not both claim the same old identity."""
    mgr = manager()
    frames = steady(1, 10, court=(3.0, 3.0))
    frames += [[] for _ in range(5)]
    frames += [[FakeTrack(2, (100, 100, 160, 300), (3.05, 3.0)),
                FakeTrack(3, (110, 100, 170, 300), (3.02, 3.02))] for _ in range(10)]
    feed(mgr, frames)
    assigned = [mgr.by_track[t] for t in (2, 3)]
    assert len(set(assigned)) == 2, f"one identity was given to two live tracks: {assigned}"
    assert mgr.counts[EV.MATCH_EXISTING_STABLE_ID] <= 1


# ======================================================================== 8, 9
def test_shot_boundary_policy_is_enforced_8():
    mgr = manager()
    frames = steady(1, 10, court=(3.0, 3.0))
    feed(mgr, frames, shot_id=1)
    later = steady(2, 10, court=(3.02, 3.01))
    for i, tracks in enumerate(later):
        mgr.update(20 + i, tracks, True, 2, is_shot_boundary=(i == 0))
    assert mgr.by_track[1] != mgr.by_track[2], \
        "identity crossed a shot boundary with the policy disabled"
    ev = [e for e in mgr.events if e["new_track_id"] == 2][0]
    assert ev["outcome"] in (EV.NEW_STABLE_ID, EV.NO_CANDIDATE)

    # with the policy enabled but appearance required and absent, it still refuses
    mgr2 = manager(across_shot_boundary={"enabled": True, "require_appearance": True})
    feed(mgr2, steady(1, 10, court=(3.0, 3.0)), shot_id=1)
    for i, tracks in enumerate(steady(2, 10, court=(3.02, 3.01))):
        mgr2.update(20 + i, tracks, True, 2, is_shot_boundary=(i == 0))
    assert mgr2.by_track[1] != mgr2.by_track[2], \
        "a cross-shot match was made without the appearance evidence it requires"


def test_replay_and_graphic_frames_do_not_silently_inherit_identity_9():
    """A dissolve is a graphic transition; identity must not walk through one."""
    mgr = manager(across_shot_boundary={"enabled": True, "require_appearance": False,
                                        "minimum_match_score": 0.0,
                                        "allow_dissolve": False})
    feed(mgr, steady(1, 10, court=(3.0, 3.0)), shot_id=1)
    for i, tracks in enumerate(steady(2, 10, court=(3.01, 3.0))):
        mgr.update(20 + i, tracks, True, 2, is_shot_boundary=(i == 0),
                   is_dissolve=(i == 0))
    assert mgr.by_track[1] != mgr.by_track[2], "identity crossed a dissolve"
    ev = [e for e in mgr.events if e["new_track_id"] == 2][0]
    assert ev["shot_transition"] == "DISSOLVE_OR_WIPE"


# ======================================================================== 10, 11
def test_appearance_disabled_produces_no_appearance_score_10():
    emb = AppearanceEmbedder(mode=DISABLED)
    assert emb.active is False and emb.influences_decision is False
    out = emb.extract([np.zeros((100, 50, 3), np.uint8)] * 3)
    assert out == [None, None, None]
    mgr = manager()
    assert mgr.embedder is None
    feed(mgr, steady(1, 10) + [[]] * 5 + steady(2, 10))
    for e in mgr.events:
        if e["evidence"]:
            assert e["evidence"]["appearance"] is None
    # experimental computes but must not decide
    exp = AppearanceEmbedder(mode=EXPERIMENTAL)
    assert exp.active is True and exp.influences_decision is False


def test_missing_evidence_stays_null_never_zero_11():
    ev = EV.IdentityEvidence(temporal=0.5, spatial=None, court_position=None)
    assert ev.spatial is None and ev.court_position is None
    assert "spatial" in ev.missing() and "temporal" in ev.available()
    d = ev.to_dict()
    assert d["spatial"] is None and d["appearance"] is None
    # the combiner divides by the AVAILABLE weight, not the full weight vector
    v, meta = ev.combine({"temporal": 1.0, "spatial": 1.0, "court_position": 1.0})
    assert abs(v - 0.5) < 1e-9, "a missing component was folded in as zero"
    assert meta["components_used"] == ["temporal"]
    # a genuinely zero score is NOT the same thing
    ev2 = EV.IdentityEvidence(temporal=0.5, spatial=0.0)
    v2, _ = ev2.combine({"temporal": 1.0, "spatial": 1.0})
    assert abs(v2 - 0.25) < 1e-9
    # and with nothing available at all, the answer is None - not 0.0
    assert EV.IdentityEvidence().combine({"temporal": 1.0})[0] is None


def test_the_scorers_return_none_for_unavailable_inputs():
    assert EV.decay(None, 2.0) is None
    assert EV.decay(float("nan"), 2.0) is None
    assert EV.scale_score(None, 0.35) is None
    assert EV.scale_score(0.0, 0.35) is None
    assert EV.temporal_prior(None, model().temporal) is None
    # outside the identity window is a REAL statement, so it is 0.0 not None
    t = model().temporal
    assert EV.temporal_prior(t["max_gap_frames"] + 1, t) == 0.0


# ======================================================================== 12, 13
def test_identity_disabled_is_byte_identical_12():
    _, off, _ = build(identity_cfg=None)
    _, disabled, _ = build(identity_cfg={"enabled": False})
    a = json.dumps(to_jsonable(off), separators=(",", ":"))
    assert a == json.dumps(to_jsonable(disabled), separators=(",", ":"))
    for p in players_of(off):
        assert "identity" not in p
        assert set(p) == LEGACY_PLAYER_KEYS
    assert "identity" not in json.dumps(to_jsonable(off))


def test_enabling_identity_adds_exactly_one_key_and_changes_nothing_else():
    _, off, _ = build(identity_cfg=None)
    _, on, _ = build(identity_cfg=ON)
    assert len(off) == len(on)
    for ro, rn in zip(off, on):
        assert [p["local_track_id"] for p in ro["players"]] == \
               [p["local_track_id"] for p in rn["players"]], "track ids moved"
        stripped = json.loads(json.dumps(to_jsonable(rn)))
        for p in stripped["players"]:
            assert set(p) == LEGACY_PLAYER_KEYS | {"identity"}
            p.pop("identity")
        assert stripped == json.loads(json.dumps(to_jsonable(ro)))
    assert set(on[0]) == set(off[0])
    assert S.SCHEMA_VERSION == "1.0"


def test_global_player_id_defaults_to_null_13():
    _, recs, meta = build(identity_cfg=ON)
    seen = 0
    for p in players_of(recs):
        assert p["global_player_id"] is None
        assert p["identity"]["global_player_id"] is None
        assert p["identity"]["global_player_id_withheld_because"] == \
            "GLOBAL_IDENTITY_DISABLED"
        seen += 1
    assert seen > 0
    assert meta["identity"]["global_identity"]["emitted"] == 0
    # and no configuration can turn it on
    try:
        resolve_identity_config({"identity": {"enabled": True,
                                              "global_identity": {"enabled": True}}})
        raised = False
    except ConfigError:
        raised = True
    assert raised, "global identity could be enabled by configuration"


def test_the_schema_rejects_a_non_null_global_player_id():
    ident = _identity_record()
    ident["global_player_id"] = "player_007"
    try:
        S.validate(_record_with(ident))
        raised = False
    except S.SchemaError:
        raised = True
    assert raised, "a global_player_id was accepted"


# ======================================================================== 14
def test_identity_memory_is_bounded_over_a_long_stream_14():
    """
    Fifty short-lived tracks in sequence must not leave fifty live profiles behind.

    Unbounded retention is a correctness bug in a streaming pipeline, not a performance
    one: it changes behaviour on long videos in a way short tests never see.
    """
    mgr = manager(max_retained_identities=8)
    frame = 0
    for tid in range(1, 51):
        for _ in range(6):
            mgr.update(frame, [FakeTrack(tid, (100 + tid, 100, 160 + tid, 300),
                                         (float(tid % 6), 3.0))], True, 1)
            frame += 1
        for _ in range(90):                       # long enough to close the window
            mgr.update(frame, [], True, 1)
            frame += 1
    assert len(mgr.identities) <= 8, f"{len(mgr.identities)} identities retained"
    assert len(mgr.profiles) <= 16, f"{len(mgr.profiles)} profiles retained"
    for ident in mgr.identities.values():
        assert len(ident.profile.representative_boxes) <= 16
        assert len(ident.profile.court_position_history) <= 16
    assert mgr.stats()["memory"]["bounded"] is True


# ======================================================================== 15
def test_side_restricted_pose_features_cannot_enter_identity_scoring_15():
    """
    ~13% of players are whole-person left/right mirrored and pose confidence does not
    expose it, so a left/right pose correspondence would be wrong for one player in eight
    with nothing flagging it. The identity scorer accepts one pose number - a
    SIDE-AGNOSTIC similarity - and there is nowhere to put a sided feature.
    """
    src = open(os.path.join(ROOT, "src", "identity", "evidence.py"),
               encoding="utf-8").read()
    src += open(os.path.join(ROOT, "src", "identity", "manager.py"),
                encoding="utf-8").read()
    for forbidden in ("left_wrist", "right_wrist", "left_elbow", "right_elbow",
                      "racket_hand", "forehand", "backhand", "left_ankle",
                      "right_ankle", "handedness", "dominant_hand"):
        assert forbidden not in src, \
            f"the identity layer references a side-dependent pose feature: {forbidden}"
    feat = {"gap_frames": 10, "same_shot": True,
            "pose_similarity": 0.9, "left_wrist_distance": 1.0}
    ev = EV.score_pair(feat, model().raw)
    assert ev.pose == 0.9
    assert "left_wrist_distance" not in ev.raw, \
        "an unrecognised sided feature leaked into the published evidence"


def test_the_evidence_vocabulary_is_side_agnostic_and_fixed():
    assert set(EV.COMPONENTS) == {"temporal", "spatial", "court_position", "motion",
                                  "appearance", "pose", "shot_context"}
    assert set(S.IDENTITY_EVIDENCE_COMPONENTS) == set(EV.COMPONENTS)
    assert set(S.IDENTITY_STATES) == set(EV.IDENTITY_STATES)
    assert set(S.IDENTITY_SOURCES) == set(EV.IDENTITY_SOURCES)


# ================================================================ failure isolation
def test_an_identity_failure_does_not_stop_the_pipeline():
    _, ok, _ = build(identity_cfg=ON)
    _, broken, meta = build(identity_cfg=ON, break_identity=True)
    assert len(broken) == len(ok) == N
    assert [len(r["players"]) for r in broken] == [len(r["players"]) for r in ok]
    for p in players_of(broken):
        assert "identity" in p and p["identity"] is None, \
            "a failed identity layer left something other than an explicit null"
    assert meta["component_failures"]["failure_counts"].get("identity", 0) > 0
    assert "identity exploded" in \
        meta["component_failures"]["first_error_per_component"]["identity"]


def test_a_court_invalid_run_still_produces_records_and_no_court_evidence():
    _, recs, _ = build(identity_cfg=ON, court_valid=False)
    assert all(r["court"]["valid"] is False for r in recs)
    assert players_of(recs), "a court-invalid run produced no players"
    for p in players_of(recs):
        ev = p["identity"]["identity_evidence"]
        assert ev["court_position"] is None, \
            "court evidence was produced without a validated homography"


def test_a_court_invalid_continuation_abstains_rather_than_guessing():
    """The court-gated model must produce NO DECISION, not a guess, without geometry."""
    mgr = manager()
    frames = steady(1, 10, court=None)
    frames += [[] for _ in range(5)]
    frames += steady(2, 10, court=None)
    feed(mgr, frames, court_valid=False)
    assert mgr.by_track[1] != mgr.by_track[2], "a guess was made without court evidence"
    ev = [e for e in mgr.events if e["new_track_id"] == 2]
    if ev:
        assert ev[0]["identity_score"] is None or ev[0]["outcome"] != \
            EV.MATCH_EXISTING_STABLE_ID


# ================================================================ model / schema
def test_the_identity_model_is_locked_and_selected_on_development_only():
    with open(MODEL_FILE, encoding="utf-8") as f:
        doc = json.load(f)
    lock = doc["decision_lock"]
    assert lock["locked"] is True
    assert lock["frozen_test_used_for_selection"] is False
    assert lock["frozen_test_video"] not in lock["development_videos"]
    for bad in ({"locked": False}, {"frozen_test_used_for_selection": True}):
        d = copy.deepcopy(doc)
        d["decision_lock"].update(bad)
        try:
            IdentityModel(d, "bad")
            raised = False
        except ValueError:
            raised = True
        assert raised, f"an unlocked identity model was accepted: {bad}"


def test_the_frozen_test_video_is_unreachable_from_calibration():
    from scripts import calibrate_identity as CAL
    assert CAL.TEST_VIDEO not in CAL.DEV_VIDEOS
    try:
        CAL._forbid_test([{"video_id": CAL.TEST_VIDEO}])
        raised = False
    except ValueError:
        raised = True
    assert raised, "calibration accepted the frozen test video"
    assert CAL._forbid_test([{"video_id": "video1"}]) is not None


def test_the_temporal_model_is_not_tied_to_the_tracker_window():
    """
    The structural defect STEP 2 exists to fix: the shipped score used
    exp(-(gap-1)/(max_lost_frames/2)), which is dead for every episode that can exist.
    """
    t = model().temporal
    assert t["max_gap_frames"] > 30, \
        "the identity window did not outgrow the tracker's survival window"
    assert t["short_gap_boundary_frames"] == 30
    # flat inside each band - NOT a decay
    assert EV.temporal_prior(31, t) == EV.temporal_prior(60, t)
    assert EV.temporal_prior(2, t) == EV.temporal_prior(20, t)
    assert EV.temporal_prior(t["max_gap_frames"] + 1, t) == 0.0
    assert t["long_gap_prior"] > t["short_gap_prior"], \
        "the measured base rates were inverted"


def test_the_schema_enforces_the_identity_contract():
    good = _identity_record()
    S.validate(_record_with(good))
    S.validate(_record_with(None))

    def rejects(mutate):
        p = copy.deepcopy(good)
        mutate(p)
        try:
            S.validate(_record_with(p))
            return False
        except S.SchemaError:
            return True

    assert rejects(lambda p: p.update(identity_status="FANTASTIC"))
    assert rejects(lambda p: p.update(identity_source="VIBES"))
    assert rejects(lambda p: p.update(identity_score=1.5))
    assert rejects(lambda p: p.update(identity_score=float("nan")))
    assert rejects(lambda p: p.update(global_player_id="x"))
    assert rejects(lambda p: p["identity_evidence"].pop("pose"))
    assert rejects(lambda p: p["identity_evidence"].update(pose=2.0))
    assert rejects(lambda p: p["identity_evidence"].update(left_wrist=0.5))
    assert rejects(lambda p: p.update(stable_player_id=None,
                                      identity_status="MATCHED"))
    # the score must never be renamed to something that implies calibration
    assert rejects(lambda p: p.update(identity_confidence=0.9))


def test_the_score_is_never_called_a_confidence():
    _, recs, _ = build(identity_cfg=ON)
    txt = json.dumps(to_jsonable(recs))
    assert "identity_confidence" not in txt
    for p in players_of(recs):
        assert "identity_score" in p["identity"]


# ================================================================ config resolution
def test_identity_is_off_unless_asked_for():
    assert resolve_identity_config({})["enabled"] is False
    assert resolve_identity_config({"identity": {"enabled": True}})["enabled"] is True
    pipe, _, _ = build(identity_cfg=None)
    assert pipe.identity is None and pipe.identity_model is None


def test_unknown_identity_config_keys_are_errors():
    for bad in ({"identity": {"enabld": True}},
                {"identity": {"enabled": True, "reliability": {"allow_precited": True}}},
                {"identity": {"enabled": True, "appearance": {"mode": "on"}}},
                {"identity": {"enabled": True, "across_shot_boundary": {"typo": 1}}}):
        try:
            resolve_identity_config(bad)
            raised = False
        except ConfigError:
            raised = True
        assert raised, f"a typo was silently ignored: {bad}"


def test_the_production_config_matches_the_measured_policy():
    import yaml
    with open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    c = resolve_identity_config(raw)
    assert c["enabled"] is True
    assert c["global_identity"]["enabled"] is False
    assert c["across_shot_boundary"]["enabled"] is False
    assert c["appearance"]["mode"] == "disabled", \
        "appearance was promoted without the measurement supporting it"
    assert c["reliability"]["allow_tentative"] is False
    # nothing else in production moved
    assert raw["shuttle"]["threshold"] == 0.55
    assert raw["pose"]["batch_size"] == 4


def test_the_three_ids_are_never_aliased():
    _, recs, _ = build(identity_cfg=ON)
    checked = 0
    for p in players_of(recs):
        sid = p["identity"]["stable_player_id"]
        if sid is None:
            continue
        assert sid != str(p["local_track_id"])
        assert not sid.isdigit(), "stable_player_id is a bare track number"
        assert p["identity"]["global_player_id"] is None
        checked += 1
    assert checked > 0


def test_stats_reach_the_manifest_and_declare_the_model():
    _, _, meta = build(identity_cfg=ON)
    s = meta["identity"]
    assert s["model"]["weight_profile"] == "COURT_GATED"
    assert s["model"]["frozen_test_video"] == "video4"
    assert s["appearance"]["mode"] == "disabled"
    assert s["memory"]["bounded"] is True
    _, _, off = build(identity_cfg=None)
    assert "identity" not in off


# ---------------------------------------------------------------------- helpers
def _identity_record():
    return {"stable_player_id": "vid_player_01", "global_player_id": None,
            "global_player_id_withheld_because": "GLOBAL_IDENTITY_DISABLED",
            "identity_status": "MATCHED", "identity_score": 0.81,
            "identity_source": "MULTI_EVIDENCE_MATCH",
            "identity_evidence": {c: None for c in EV.COMPONENTS}}


def _record_with(identity, provenance="detected"):
    court = S.make_court(False, reason_invalid="test")
    pl = S.make_player(1, (10, 10, 50, 120),
                       0.9 if provenance != "predicted" else None,
                       provenance, True, identity=identity)
    return S.make_frame_record("v", 0, 0.0, court, [pl], [], None,
                               {k: "ok" for k in S.COMPONENTS})


if __name__ == "__main__":
    main(dict(globals()), "test_identity")
