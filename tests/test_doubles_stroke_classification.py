"""
Doubles (four-player) stroke events - src/stroke_doubles: hit -> hitter -> stroke, disabled.

    python tests/test_doubles_stroke_classification.py      (or pytest)

Synthetic four-player rallies only (court homography, boxes, COCO-17 poses, shuttle), in memory.
Hitter attribution is the EXISTING doubles_attribution rule; these tests prove the new layer
wires it without changing it, keeps every player's sequence separate, never emits a doubles
stroke class (no four-player classifier exists), and never invents a score, hash or label.
No accuracy is claimed anywhere: no labelled doubles data exists.
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import doubles_attribution as DA               # noqa: E402
from src.stroke_doubles import contract as K                            # noqa: E402
from src.stroke_doubles import metrics as MX                            # noqa: E402
from src.stroke_doubles import pipeline as P                            # noqa: E402

_PASSED, _FAILED = [], []
GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
FPS = 30.0
DOUBLES = {"fps": FPS, "width": 1280, "height": 720, "match_format": "DOUBLES"}
SINGLES = {**DOUBLES, "match_format": "SINGLES"}
NAME = "Jane Q Player-Match-Final"
BOXES = {1: (500, 250, 560, 400), 2: (700, 250, 760, 400),       # FAR half
         3: (400, 450, 480, 640), 4: (800, 450, 880, 640)}       # NEAR half
CONTACT = 48


# ==================================================================== fixtures
def _hom(quad):
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    from src.stroke.court_frame import _homography
    return _homography(quad, [[0.0, 0.0], [COURT_WIDTH_M, 0.0],
                              [COURT_WIDTH_M, COURT_LENGTH_M], [0.0, COURT_LENGTH_M]]).tolist()


def _player(tid, box, wrist=None, prov="detected"):
    x1, y1, x2, y2 = box
    body = {"x": (x1 + x2) / 2.0, "y": y1 + 0.3 * (y2 - y1), "confidence": 0.9}
    kps = [dict(body) for _ in range(17)]
    w = {"x": wrist[0], "y": wrist[1], "confidence": 0.9} if wrist else \
        {"x": body["x"], "y": body["y"], "confidence": 0.05}
    kps[9], kps[10] = dict(w), dict(w)
    return {"local_track_id": tid, "bbox": [x1, y1, x2, y2], "confidence": 0.9,
            "provenance": prov, "is_player": True, "foot_image_xy": [(x1 + x2) / 2.0, y2],
            "track_age_frames": 100, "frames_since_real_detection": 0, "frames_since_seen": 0,
            "confirmed": True,
            "identity": {"identity_source": "TRACK_CONTINUITY", "identity_status": "ACTIVE",
                         "identity_score": None, "stable_player_id": NAME + "_player_01"},
            "pose": {"status": "HIGH", "keypoints": kps}}


def _rec(f, players, shuttle=None, shot=0, valid=True):
    return {"frame_index": f, "timestamp_seconds": f / FPS, "video_id": NAME,
            "shot": {"shot_id": shot, "is_boundary": False, "is_dissolve": False},
            "court": ({"valid": True, "homography_image_to_court": _hom(GOOD)} if valid
                      else {"valid": False, "homography_image_to_court": None}),
            "players": players, "rackets": [],
            "shuttle": ({"bbox": [shuttle[0] - 3, shuttle[1] - 3, shuttle[0] + 3,
                                  shuttle[1] + 3], "confidence": 0.9} if shuttle else None)}


def _swing(f, contact, at):
    """A wrist that moves into the shuttle around the contact: measurable motion."""
    if contact - 3 <= f <= contact + 2:
        return (at[0] + 4 * (f - contact), at[1] - 3 * (f - contact))
    return None


def rally(n=90, hitter=3, contact=CONTACT, shuttle_at=(510.0, 465.0), boxes=None,
          shuttle=True, valid=lambda f: True, shot=lambda f: 0, track_of=lambda tid, f: tid,
          extra=lambda f: [], wrist_of=None):
    boxes = dict(boxes or BOXES)
    out = []
    for f in range(n):
        ps = []
        for tid, box in boxes.items():
            wr = _swing(f, contact, (shuttle_at[0] - 5, shuttle_at[1] + 5)) \
                if tid == hitter else None
            if wrist_of is not None:
                wr = wrist_of(tid, f) or wr
            ps.append(_player(track_of(tid, f), box, wrist=wr))
        sh = (shuttle_at[0] + (f - contact), shuttle_at[1]) if shuttle else None
        out.append(_rec(f, ps + extra(f), shuttle=sh, shot=shot(f), valid=valid(f)))
    return out


def hit(frame=CONTACT, side="bottom", eid="src1", status="CONTACT_CANDIDATE"):
    return {"event_id": eid, "frame_index": frame, "status": status, "side": side,
            "time": {"t": frame / FPS}}


def on(**kw):
    return P.DoublesStrokePipeline({**P.DEFAULTS, "enabled": True, "config_problems": [],
                                    **kw}, backend=kw.pop("backend", None))


class StubBackend:
    """A stand-in classifier: returns what it is told, records whether it was called."""
    model_id = "stub"

    def __init__(self, status=K.C_CLASSIFIED, label="smash", score=0.9):
        self.status, self.label, self.score, self.calls = status, label, score, 0

    def validate_checkpoint(self):
        return {"ok": True, "reasons": []}

    def load_model(self):
        return True

    def classify(self, hit_, attribution, ctx, video):
        self.calls += 1
        if self.status != K.C_CLASSIFIED:
            return {"status": self.status, "model_id": "stub", "reasons": ["STUB"]}
        return {"status": K.C_CLASSIFIED, "model_id": "stub", "stroke_label": self.label,
                "class_id": 0, "confidence": self.score, "taxonomy": "stub_taxonomy",
                "checkpoint_sha256": "f" * 64}


def one(pipe, frames, contact, video=DOUBLES):
    res = pipe.predict_events(frames, [contact], video)
    assert res["status"] == "OK", res
    assert len(res["events"]) == 1, res
    return res["events"][0]


# ==================================================================== configuration
def test_01_shipped_config_is_disabled_and_fails_closed():
    raw = json.load(open(P.CONFIG_PATH, encoding="utf-8"))
    assert raw["enabled"] is False and raw["classifier_backend"] is None
    assert raw["status"] == "INTEGRATED_DISABLED"
    cfg = P.load_config()
    assert cfg["enabled"] is False and cfg["config_problems"] == []
    h = P.DoublesStrokePipeline().health_check()
    assert h["status"] == "NOT_OPERATIONAL" and h["classifier_loaded"] is False
    assert h["doubles_classification"].startswith("UNSUPPORTED")
    import tempfile
    tmp = tempfile.mkdtemp(prefix="dbl_cfg_")
    for doc, problem in (({"enabled": "yes"}, "ENABLED_NOT_A_BOOLEAN"),
                         ({"enabled": True, "classifier_backend": "tempose"},
                          "CLASSIFIER_BACKEND_NOT_SUPPORTED"),
                         ({"enabled": True, "device": "tpu"}, "DEVICE_NOT_SUPPORTED"),
                         ({"enabled": True, "abstain_below_score": 1.5},
                          "ABSTAIN_THRESHOLD_INVALID")):
        p = os.path.join(tmp, "c%d.json" % len(os.listdir(tmp)))
        json.dump(doc, open(p, "w"))
        c = P.load_config(p)
        assert c["enabled"] is False and any(x.startswith(problem)
                                             for x in c["config_problems"]), (doc, c)
    assert P.load_config(os.path.join(tmp, "missing.json"))["enabled"] is False


def test_02_disabled_reads_nothing():
    def frames():
        raise AssertionError("a disabled layer must not read frames")
        yield
    res = P.DoublesStrokePipeline().predict_events(frames(), [hit()], DOUBLES)
    assert res["status"] == "DISABLED" and res["events"] == []


def test_03_video_context_is_validated_first():
    for bad, reason in (({**DOUBLES, "fps": 0}, "INVALID_FPS"),
                        ({**DOUBLES, "width": 1280.0}, "INVALID_FRAME_SIZE:width"),
                        ({**DOUBLES, "match_format": "MIXED"}, "MATCH_FORMAT_INVALID")):
        res = on().predict_events(rally(), [hit()], bad)
        assert res["status"] == "INSUFFICIENT_INPUT" and res["events"] == []
        assert any(r.startswith(reason) for r in res["reasons"]), (bad, res)


# ==================================================================== model loading
def test_04_checkpoint_validation_and_missing_weights():
    p = on()
    assert p.validate_checkpoint()["reasons"] == ["NO_CLASSIFIER_BACKEND_CONFIGURED"]
    assert p.load_model() is False and p.load_problem == "NO_CLASSIFIER_BACKEND_CONFIGURED"
    b = on(classifier_backend="bst")
    v = b.validate_checkpoint()
    assert v["ok"] is False and v["reasons"] == ["NO_CHECKPOINT_REGISTERED"], v
    assert b.load_model() is False, "BST's own config keeps it disabled"
    assert b.health_check()["status"] == "ATTRIBUTION_ONLY"

    class Broken(StubBackend):
        def load_model(self):
            raise RuntimeError("weights missing")
    p = on(backend=Broken())
    assert p.load_model() is False and p.load_problem == "LOAD_FAILED:RuntimeError"


# ==================================================================== four players
def test_05_four_simultaneous_players_and_the_right_hitter():
    ev = one(on(), rally(hitter=3), hit())
    assert ev["hitter_attribution_status"] == K.HITTER_CANDIDATE and ev["track_id"] == 3
    assert ev["player_side"] == "NEAR" and ev["input_quality"]["players_in_window"] == 4
    assert ev["input_quality"]["capacity_exceeded"] is False
    far = rally(hitter=1, shuttle_at=(535.0, 300.0))
    ev = one(on(), far, hit(side="top"))
    assert (ev["track_id"], ev["player_side"]) == (1, "FAR"), ev
    assert ev["attribution_score_type"] == "UNCALIBRATED_RULE_SCORE"
    five = rally(extra=lambda f: [_player(5, (600, 500, 660, 650))])
    ev = one(on(), five, hit())
    assert ev["input_quality"]["capacity_exceeded"] is True


def test_06_per_player_sequences_never_mix_tracks():
    frames = rally(n=60, track_of=lambda tid, f: tid)
    by = {r["frame_index"]: r for r in frames}
    p = on()
    s3 = p.prepare_player_sequence(by, 3, 10, 40)
    assert s3["observed_frames"] == 30 and s3["coverage"] == 1.0
    assert all(o["bbox"] == list(BOXES[3]) for o in s3["observations"])
    assert len(s3["observations"][0]["keypoints"]) == 17
    # a crossing: tracks 3 and 4 swap places at frame 25 - each id keeps ITS OWN boxes
    cross = [_rec(f, [_player(3, BOXES[3] if f < 25 else BOXES[4]),
                      _player(4, BOXES[4] if f < 25 else BOXES[3])]) for f in range(60)]
    by = {r["frame_index"]: r for r in cross}
    s3 = p.prepare_player_sequence(by, 3, 10, 40)
    assert [o["bbox"] for o in s3["observations"]] == \
        [list(BOXES[3])] * 15 + [list(BOXES[4])] * 15, "the id is followed, not the place"
    # an id switch 3 -> 7: the sequence of 3 ends; nothing of 7 is taken in
    sw = [_rec(f, [_player(3 if f < 25 else 7, BOXES[3])]) for f in range(60)]
    s3 = p.prepare_player_sequence({r["frame_index"]: r for r in sw}, 3, 10, 40)
    assert s3["observed_frames"] == 15 and s3["missing_frames"] == 15 and s3["longest_gap"] == 15
    # predicted boxes carry no measured pose; a duplicated id in one frame is refused
    pr = [_rec(f, [_player(3, BOXES[3], prov="predicted" if f % 2 else "detected")])
          for f in range(20)]
    s = p.prepare_player_sequence({r["frame_index"]: r for r in pr}, 3, 0, 20)
    assert s["predicted_frames"] == 10 and s["observed_frames"] == 10
    dup = [_rec(f, [_player(3, BOXES[3]), _player(3, BOXES[4])]) for f in range(5)]
    s = p.prepare_player_sequence({r["frame_index"]: r for r in dup}, 3, 0, 5)
    assert s["observed_frames"] == 0 and "DUPLICATE_TRACK_ID_IN_FRAME" in s["flags"]
    assert p.prepare_player_sequence({}, 3, 0, 10_000)["status"] == "INVALID_WINDOW"
    assert p.prepare_player_sequence({}, "3", 0, 10)["status"] == "INVALID_TRACK_ID"


def test_07_crossing_and_occlusion_at_the_contact_give_unknown():
    boxes = {**BOXES, 4: (450, 450, 530, 640)}                         # overlaps track 3
    ev = one(on(), rally(boxes=boxes,
                         wrist_of=lambda tid, f: (512, 468) if tid == 4 else None), hit())
    assert ev["hitter_attribution_status"] == K.HITTER_UNKNOWN and ev["track_id"] is None
    assert {DA.U_OVERLAP, DA.U_AMBIGUOUS} & set(ev["hitter_unknown_reasons"]), ev
    assert [3, 4] in ev["input_quality"]["overlapping_pairs"]
    assert ev["classification_status"] in (K.C_UNSUPPORTED, K.C_NOT_ATTEMPTED)


def test_08_the_nearest_player_is_not_automatically_the_hitter():
    # nearest wrist belongs to a FAR player while the contact is on the NEAR half
    far_reach = rally(hitter=None, boxes={1: (480, 200, 560, 330), 3: (300, 450, 380, 640)},
                      wrist_of=lambda tid, f: (512, 466) if tid == 1 else None)
    ev = one(on(), far_reach, hit(side="bottom"))
    assert ev["hitter_attribution_status"] == K.HITTER_UNKNOWN
    assert DA.U_SIDE in ev["hitter_unknown_reasons"] or DA.U_NO_REACH in \
        ev["hitter_unknown_reasons"], ev["hitter_unknown_reasons"]
    # the nearest eligible player is still, while a partner within reach swings faster
    still = rally(hitter=None, boxes={3: (440, 450, 520, 640), 4: (560, 450, 640, 650)},
                  wrist_of=lambda tid, f: (507, 470) if tid == 3 else
                  ((560 - 6 * (f % 5), 520 - 5 * (f % 5)) if tid == 4 else None))
    ev = one(on(), still, hit())
    assert ev["hitter_attribution_status"] == K.HITTER_UNKNOWN, ev


def test_09_missing_shuttle_or_pose():
    ev = one(on(), rally(shuttle=False), hit())
    assert ev["hitter_attribution_status"] == K.HITTER_UNKNOWN
    assert DA.U_NO_SHUTTLE in ev["hitter_unknown_reasons"]
    assert ev["input_quality"]["shuttle_valid"] is False
    nowrist = rally(hitter=None)                                       # every wrist invisible
    ev = one(on(), nowrist, hit())
    assert DA.U_NO_WRIST in ev["hitter_unknown_reasons"], ev["hitter_unknown_reasons"]
    assert ev["input_quality"]["pose_valid"] is False


def test_10_court_geometry_failure_and_recovery_per_camera_shot():
    first = rally(valid=lambda f: False, shot=lambda f: 0)              # no court in shot 0
    second = [dict(r, frame_index=r["frame_index"] + 90,
                   timestamp_seconds=(r["frame_index"] + 90) / FPS,
                   shot={"shot_id": 1, "is_boundary": False, "is_dissolve": False})
              for r in rally()]                                        # a valid court again
    res = on().predict_events(first + second, [hit(CONTACT, eid="a"),
                                               hit(90 + CONTACT, eid="b")], DOUBLES)
    a, b = res["events"]
    assert a["input_quality"]["court_geometry_valid"] is False
    assert a["player_side"] is None, "no court, no side claim"
    assert "NO_VALID_COURT_FOR_SHOT" not in a["hitter_unknown_reasons"]
    assert b["input_quality"]["court_geometry_valid"] is True and b["player_side"] == "NEAR"
    assert b["hitter_attribution_status"] == K.HITTER_CANDIDATE and b["track_id"] == 3
    assert res["court_plan"] == {"shots_with_court": 1, "shots_without_court": 1}


def test_11_duplicates_and_track_id_changes():
    frames = rally()
    res = on().predict_events(frames, [hit(eid="s1"), hit(eid="s2"), hit(frame=60, eid="s1"),
                                       hit()], DOUBLES)
    assert len(res["events"]) == 1, res["events"]
    assert sum(1 for s in res["skipped"] if s["reason"] == "DUPLICATE_CONTACT_SUPPRESSED") == 3
    # the tracker renumbers the hitter AFTER the contact: the event keeps the id at the contact
    sw = rally(track_of=lambda tid, f: 7 if (tid == 3 and f > CONTACT + 5) else tid)
    ev = one(on(), sw, hit())
    assert ev["track_id"] == 3
    again = one(on(), sw, hit())
    assert json.dumps(ev, sort_keys=True) == json.dumps(again, sort_keys=True)
    other = one(on(), rally(hitter=4, shuttle_at=(845.0, 465.0)), hit())
    assert other["event_id"] == ev["event_id"] and other["track_id"] == 4, \
        "the event id is the video and frame, never the player"


def test_12_only_anchor_contacts_become_events():
    res = on().predict_events(rally(), [
        hit(eid="r", status="CANDIDATE_REJECTED"), hit(frame=20, eid="u",
                                                       status="CONTACT_UNVERIFIABLE"),
        {"event_id": "n", "frame_index": None, "status": "CONTACT_CANDIDATE"},
        {"frame": CONTACT, "side": "bottom"}], DOUBLES)
    reasons = sorted(s["reason"] for s in res["skipped"])
    assert reasons == ["NOT_A_HIT_ANCHOR:CANDIDATE_REJECTED",
                       "NOT_A_HIT_ANCHOR:CONTACT_UNVERIFIABLE", "NO_INTEGER_FRAME"], reasons
    assert len(res["events"]) == 1 and res["events"][0]["contact_status"] == "SERVED_UNVERIFIED"


# ==================================================================== classification
def test_13_doubles_is_never_classified():
    stub = StubBackend()
    p = on(backend=stub)
    ev = one(p, rally(), hit(), DOUBLES)
    assert ev["classification_status"] == K.C_UNSUPPORTED and stub.calls == 0
    assert "NO_VALIDATED_FOUR_PLAYER_STROKE_CLASSIFIER" in ev["reasons"]
    ev = one(p, rally(), hit(), {**DOUBLES, "match_format": "UNKNOWN_FORMAT"})
    assert ev["classification_status"] == K.C_UNSUPPORTED and stub.calls == 0
    assert "MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED" in ev["reasons"]
    for e in (ev,):
        assert (e["stroke_label"], e["class_id"], e["confidence"], e["checkpoint_sha256"],
                e["model_id"]) == (None, None, None, None, None)


def test_14_singles_classification_paths():
    two = {1: BOXES[1], 3: BOXES[3]}
    ev = one(on(), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_NO_CLASSIFIER
    stub = StubBackend()
    ev = one(on(backend=stub), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_CLASSIFIED and ev["stroke_label"] == "smash"
    assert ev["confidence"] == 0.9 and ev["confidence_type"] == "uncalibrated"
    assert ev["score_calibrated"] is False and ev["classification_status"] == "classified"
    assert ev["validated_stroke_event"] is False and ev["production_taxonomy_label"] is None
    ev = one(on(backend=StubBackend()), rally(boxes=two, shuttle=False), hit(), SINGLES)
    assert ev["classification_status"] == K.C_NOT_ATTEMPTED, "no stroke for an unknown hitter"
    ev = one(on(backend=StubBackend(status=K.C_UNKNOWN)), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_UNKNOWN and ev["stroke_label"] is None


def test_15_low_score_abstention_only_with_an_owner_threshold():
    two = {1: BOXES[1], 3: BOXES[3]}
    ev = one(on(backend=StubBackend(score=0.4), abstain_below_score=0.6), rally(boxes=two),
             hit(), SINGLES)
    assert ev["classification_status"] == K.C_UNKNOWN and ev["confidence"] is None
    assert "SCORE_BELOW_OWNER_THRESHOLD" in ev["reasons"]
    ev = one(on(backend=StubBackend(score=0.8), abstain_below_score=0.6), rally(boxes=two),
             hit(), SINGLES)
    assert ev["classification_status"] == K.C_CLASSIFIED
    ev = one(on(backend=StubBackend(score=0.4)), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_CLASSIFIED, "no threshold set: none applied"
    ev = one(on(backend=StubBackend(score=float("nan"))), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_ERROR and ev["confidence"] is None


def test_16_bst_backend_is_singles_only_and_must_agree_on_the_hitter():
    from src.stroke_bst import classifier as BC
    two = {1: BOXES[1], 3: BOXES[3]}
    ev = one(on(classifier_backend="bst"), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_MODEL_UNAVAILABLE
    assert "BST_DISABLED" in ev["reasons"], ev["reasons"]

    class FakeBST:
        cfg = {"variant": {"segmentation": "middle_in_a_sec"}}

        def __init__(self, hitter):
            self.hitter = hitter

        def classify_event(self, by_frame, window, video):
            assert video["match_format"] == "SINGLES"
            return {"status": BC.CANDIDATE, "hitter_track_id": self.hitter, "class_id": 3,
                    "stroke_label": "smash", "confidence": 0.7, "taxonomy": "t",
                    "checkpoint_sha256": "a" * 64, "reasons": []}
    ev = one(on(backend=P.BSTSinglesBackend(FakeBST(hitter=1))), rally(boxes=two), hit(),
             SINGLES)
    assert ev["classification_status"] == K.C_UNKNOWN
    assert "BST_HITTER_DISAGREES_WITH_ATTRIBUTION" in ev["reasons"]
    ev = one(on(backend=P.BSTSinglesBackend(FakeBST(hitter=3))), rally(boxes=two), hit(),
             SINGLES)
    assert ev["classification_status"] == K.C_CLASSIFIED and ev["checkpoint_sha256"] == "a" * 64


# ==================================================================== contract
def test_17_contract_never_invents_values():
    ev = one(on(), rally(), hit())
    for k in ("schema", "event_id", "frame_index", "timestamp_ms", "track_id", "player_side",
              "stroke_label", "class_id", "confidence", "confidence_type",
              "hit_detected", "hitter_attribution_status", "classification_status",
              "input_quality", "model_id", "checkpoint_sha256"):
        assert k in ev, k
    assert ev["timestamp_ms"] == round(CONTACT / FPS * 1000) and ev["hit_detected"] is True
    assert ev["schema"] == "doubles_stroke_event/3" and ev["score_calibrated"] is None
    assert ev["contact_validated"] is False and ev["validated_stroke_event"] is False
    assert (ev["confidence"], ev["confidence_type"], ev["checkpoint_sha256"]) == (None,) * 3
    assert set(ev["input_quality"]) >= {"pose_valid", "shuttle_valid", "court_geometry_valid"}
    assert ev["classification_status"] in K.CLASSIFICATION_STATUSES
    assert not set(K.NEVER_EMITTED) & set(K.CLASSIFICATION_STATUSES)


def _classified_v3(base, label="smash"):
    """A valid v3 record of a classified event, built from a real pipeline event (no classifier
    is permitted to run, so the classified fields are set here, synthetically)."""
    ev = dict(base)
    ev.update({"classification_status": K.C_CLASSIFIED, "classification_reason": None,
               "stroke_label": label, "class_id": 0, "confidence": 0.71,
               "confidence_type": "uncalibrated", "score_calibrated": False,
               "class_scores": {label: 0.71, "drop": 0.29}, "model_id": "synthetic_model",
               "checkpoint_sha256": "a" * 64})
    return ev


ORDER = ["smash", "clear", "drop", "drive", "net_shot", "lift", "serve"]
GOOD_ID = {"player_id": "P2", "source": "IDENTITY_STAGE", "status": "RESOLVED"}


def test_36_v4_extends_v3_additively_and_round_trips():
    v3 = one(on(), rally(), hit())
    assert K.validate_v3(v3) == []
    ident = GOOD_ID if v3["hitter_attribution_status"] == K.HITTER_CANDIDATE else None
    v4 = K.extend_to_v4(v3, identity=ident, score_kind=K.SCORE_NONE, class_order=None,
                        taxonomy_status=K.TAXONOMY_DRAFT)
    assert v4["schema"] == K.EVENT_SCHEMA_V4 and K.validate_v4(v4) == []
    assert json.loads(json.dumps(v4)) == v4                      # serialisable as is
    assert K.to_v3(v4) == v3                                     # a v3 consumer sees no change
    assert {k: v4[k] for k in v3 if k != "schema"} == {k: v3[k] for k in v3 if k != "schema"}
    assert K.validate_v4(v3) == ["NOT_A_V4_EVENT:doubles_stroke_event/3"]
    assert "NOT_A_V3_EVENT:doubles_stroke_event/4" in K.validate_v3(v4)
    assert v4["training_eligibility"] == {"eligible": False,
                                          "reasons": [K.MODEL_OUTPUT_NEVER_TRAINING]}
    assert v4["provenance"]["validation_status"] == "UNVALIDATED"
    for bad in (None, [], "x", {"schema": K.EVENT_SCHEMA}):
        assert K.validate_v4(bad) and K.validate_v3(bad), bad
        try:
            K.extend_to_v4(bad, identity=None, score_kind=K.SCORE_NONE, class_order=None,
                           taxonomy_status=None)
            raise AssertionError("a malformed record was extended")
        except (ValueError, TypeError):
            pass


def test_37_player_identity_comes_only_from_the_identity_stage():
    base = one(on(), rally(), hit())
    known = dict(base, hitter_attribution_status=K.HITTER_CANDIDATE, track_id=7)
    unknown = dict(base, hitter_attribution_status=K.HITTER_UNKNOWN, track_id=None)
    ok = K.extend_to_v4(known, identity=GOOD_ID, score_kind=K.SCORE_NONE, class_order=None,
                        taxonomy_status=K.TAXONOMY_DRAFT)
    assert ok["player_identity"]["player_id"] == "P2" and ok["track_id"] == 7
    cases = [(known, {**GOOD_ID, "player_id": "P5"}, "PLAYER_ID_NOT_P1_TO_P4"),
             (known, {**GOOD_ID, "source": "CLASSIFIER"}, "PLAYER_ID_NOT_FROM_THE_IDENTITY_STAGE"),
             (known, {**GOOD_ID, "status": "UNRESOLVED"}, "PLAYER_ID_WITHOUT_RESOLVED_IDENTITY"),
             (unknown, GOOD_ID, "PLAYER_ID_WITHOUT_A_CANDIDATE_HITTER"),
             (dict(known, track_id="P2"), GOOD_ID, "PLAYER_ID_COPIED_FROM_TRACK_ID"),
             (known, {"player_id": None, "source": None, "status": "RESOLVED"},
              "RESOLVED_IDENTITY_WITHOUT_PLAYER_ID"),
             (known, {"player_id": None, "source": None, "status": "WHATEVER"},
              "IDENTITY_STATUS_INVALID")]
    for ev, ident, code in cases:
        try:
            K.extend_to_v4(ev, identity=ident, score_kind=K.SCORE_NONE, class_order=None,
                           taxonomy_status=K.TAXONOMY_DRAFT)
            raise AssertionError("accepted: %s" % code)
        except ValueError as exc:
            assert code in str(exc), (code, str(exc))
    # a classifier cannot rewrite the identity afterwards: the validator catches it
    tampered = dict(ok, player_identity={"player_id": "P1", "source": "CLASSIFIER",
                                         "status": "RESOLVED"})
    assert "PLAYER_ID_NOT_FROM_THE_IDENTITY_STAGE" in K.validate_v4(tampered)
    # and the extension never changes the hitter, the track or the stroke
    for k in ("hitter_attribution_status", "track_id", "player_side", "stroke_label",
              "classification_status"):
        assert ok[k] == known[k], k


def test_38_predictions_abstentions_labels_and_checkpoint_provenance():
    base = one(on(), rally(), hit())
    v3 = _classified_v3(base)
    assert K.validate_v3(v3) == []
    good = dict(score_kind=K.SCORE_SOFTMAX, class_order=ORDER, taxonomy_status=K.TAXONOMY_DRAFT)
    v4 = K.extend_to_v4(v3, identity=None, checkpoint_status=K.CHECKPOINT_VERIFIED, **good)
    assert K.validate_v4(v4) == [] and v4["production_taxonomy_label"] is None

    def refused(ev, code, **kw):
        args = {**good, "checkpoint_status": K.CHECKPOINT_VERIFIED, **kw}
        try:
            K.extend_to_v4(ev, identity=None, **args)
            raise AssertionError("accepted: %s" % code)
        except ValueError as exc:
            assert code in str(exc), (code, str(exc))
    refused(v3, "CLASSIFIED_WITHOUT_A_VERIFIED_CHECKPOINT", checkpoint_status=K.CHECKPOINT_NOT_LOADED)
    refused(dict(v3, checkpoint_sha256="xyz"), "CHECKPOINT_SHA256_MALFORMED")
    refused(dict(v3, checkpoint_sha256=None), "VERIFIED_CHECKPOINT_WITHOUT_ITS_SHA256")
    refused(v3, "STROKE_LABEL_OUTSIDE_THE_CLASS_ORDER", class_order=["clear", "drop"])
    refused(_classified_v3(base, "push"), "UNRESOLVED_LABEL_USED_AS_A_STROKE",
            class_order=ORDER + ["push"])
    refused(v3, "UNRESOLVED_LABEL_WITH_A_STROKE", unresolved_label="return_of_serve")
    refused(v3, "TAXONOMY_STATUS_INVALID", taxonomy_status="FINAL")
    refused(dict(v3, stroke_label=None), "STROKE_LABEL_AND_STATUS_DISAGREE")
    # an explicit abstention keeps the unresolved source label verbatim, never as a stroke
    abst = dict(base, classification_status=K.C_UNKNOWN, classification_reason="UNRESOLVED_LABEL",
                stroke_label=None)
    a4 = K.extend_to_v4(abst, identity=None, score_kind=K.SCORE_NONE, class_order=None,
                        taxonomy_status=K.TAXONOMY_DRAFT, unresolved_label="push")
    assert K.validate_v4(a4) == [] and a4["stroke_label"] is None and a4["unresolved_label"] == "push"
    assert "serve" in K.DRAFT_LABELS and "return_of_serve" in K.KNOWN_UNRESOLVED


def test_39_score_semantics_are_never_interchangeable():
    v3 = _classified_v3(one(on(), rally(), hit()))
    kw = dict(class_order=ORDER, taxonomy_status=K.TAXONOMY_DRAFT,
              checkpoint_status=K.CHECKPOINT_VERIFIED)
    for kind, ev, code in ((K.SCORE_LOGITS, v3, "LOGITS_ARE_NOT_A_CONFIDENCE"),
                           (K.SCORE_SIMILARITY, v3, "CONFIDENCE_WITHOUT_A_PROBABILITY"),
                           (K.SCORE_NONE, dict(v3, confidence=None),
                            "SCORES_WITHOUT_A_KIND"),
                           (K.SCORE_SOFTMAX, dict(v3, confidence=1.5), "CONFIDENCE_OUT_OF_RANGE"),
                           ("probability", v3, "SCORE_KIND_INVALID"),
                           (K.SCORE_SOFTMAX, dict(v3, class_scores={"smash": 0.7, "push": 0.3}),
                            "SCORE_FOR_A_CLASS_OUTSIDE_THE_ORDER")):
        try:
            K.extend_to_v4(ev, identity=None, score_kind=kind, **kw)
            raise AssertionError("accepted: %s" % code)
        except ValueError as exc:
            assert code in str(exc), (code, str(exc))
    try:
        K.extend_to_v4(v3, identity=None, score_kind=K.SCORE_SOFTMAX, class_order=None,
                       taxonomy_status=K.TAXONOMY_DRAFT, checkpoint_status=K.CHECKPOINT_VERIFIED)
        raise AssertionError("scores without a class order were accepted")
    except ValueError as exc:
        assert "SCORES_WITHOUT_A_CLASS_ORDER" in str(exc)
    # logits may be carried as scores, never as a confidence
    lg = K.extend_to_v4(dict(v3, confidence=None, class_scores={"smash": 2.3, "drop": -0.4}),
                        identity=None, score_kind=K.SCORE_LOGITS, **kw)
    assert K.validate_v4(lg) == [] and lg["confidence"] is None


def test_40_model_events_are_never_training_data_and_production_stays_off():
    v4 = K.extend_to_v4(one(on(), rally(), hit()), identity=None, score_kind=K.SCORE_NONE,
                        class_order=None, taxonomy_status=K.TAXONOMY_DRAFT)
    for te in ({"eligible": True, "reasons": []},
               {"eligible": False, "reasons": []}, None, "yes"):
        assert "MODEL_EVENT_MARKED_TRAINING_ELIGIBLE" in K.validate_v4(dict(v4, training_eligibility=te))
    assert "VALIDATION_STATUS_NOT_UNVALIDATED" in K.validate_v4(
        dict(v4, provenance={"checkpoint_status": K.CHECKPOINT_NA, "validation_status": "VALIDATED"}))
    for missing in K.V4_FIELDS:
        assert "V4_FIELD_MISSING:%s" % missing in K.validate_v4(
            {k: v for k, v in v4.items() if k != missing})
    # nothing in the production path emits or reads v4 (only the contract and this test)
    uses = re.compile(r"\b(extend_to_v4|validate_v4|EVENT_SCHEMA_V4)\b")
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for f in fn:
                p = os.path.join(dp, f)
                if f.endswith(".py") and os.path.normpath(p) != os.path.normpath(K.__file__) and \
                        uses.search(open(p, encoding="utf-8", errors="ignore").read()):
                    hits.append(os.path.relpath(p, ROOT))
    assert hits == [], hits
    # (the four-player adapter's own switch is asserted off by that adapter's test 01; naming its
    # config here would make this file one of its users in that adapter's isolation scan)
    for cfg in ("config/doubles_stroke_classification.json", "config/bst_stroke_classifier.json"):
        assert json.load(open(os.path.join(ROOT, cfg), encoding="utf-8"))["enabled"] is False, cfg
    from src.contact_events import rollout as RO
    assert RO.state()["state"] == "LEGACY_ALL_OFF"
    assert one(on(), rally(), hit())["schema"] == K.EVENT_SCHEMA      # the pipeline still emits v3


def test_18_deterministic_and_device_independent():
    import torch
    real = torch.cuda.is_available

    def boom():
        raise AssertionError("no CUDA access without a classifier")
    torch.cuda.is_available = boom
    try:
        a = on(device="cuda").predict_events(rally(), [hit()], DOUBLES)
        b = on(device="cpu").predict_events(rally(), [hit()], DOUBLES)
    finally:
        torch.cuda.is_available = real
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_19_long_video_latency_and_bounded_events():
    n, contacts = 2700, list(range(60, 2640, 90))
    frames = [_rec(f, [_player(t, BOXES[t]) for t in BOXES],
                   shuttle=(510.0, 465.0)) for f in range(n)]
    t0 = time.perf_counter()
    res = on().predict_events(frames, [hit(c, eid=str(c)) for c in contacts], DOUBLES)
    per_event_ms = (time.perf_counter() - t0) * 1000 / len(contacts)
    assert len(res["events"]) == len(contacts)
    assert per_event_ms < 250, per_event_ms
    assert max(len(json.dumps(e)) for e in res["events"]) < 8000, "no frame series in events"
    print("    %d frames, %d events: %.1f ms per event (context included)"
          % (n, len(contacts), per_event_ms))


def test_20_no_network_during_inference():
    real_connect, real_cc = socket.socket.connect, socket.create_connection

    def refuse(*a, **k):
        raise AssertionError("network access during inference")
    socket.socket.connect = refuse
    socket.create_connection = refuse
    try:
        on(backend=StubBackend()).predict_events(rally(), [hit()], DOUBLES)
        on(classifier_backend="bst").predict_events(rally(boxes={1: BOXES[1], 3: BOXES[3]}),
                                                    [hit()], SINGLES)
    finally:
        socket.socket.connect, socket.create_connection = real_connect, real_cc
    banned = re.compile(r"\b(requests|urllib|http\.client|torch\.hub|download|\.backward\(|"
                        r"optim\.|\.train\(\))")
    pkg = os.path.join(ROOT, "src", "stroke_doubles")
    for f in sorted(os.listdir(pkg)):
        if f.endswith(".py"):
            m = banned.search(open(os.path.join(pkg, f), encoding="utf-8").read())
            assert m is None, (f, m.group(0))


def test_21_no_player_names_or_paths_leak():
    res = on().predict_events(rally(), [hit()], DOUBLES)
    text = json.dumps(res)
    assert NAME not in text and "player_01" not in text
    assert "vid_" in res["events"][0]["event_id"] or res["events"][0]["event_id"].startswith(
        "ce_")


# ==================================================================== isolation and gates
USES = re.compile(r"\bsrc\.stroke_doubles\b|\bstroke_doubles\s+import\b|"
                  r"doubles_stroke_classification\.json")


def test_22_isolated_and_production_unchanged():
    for use in ("from src.stroke_doubles import pipeline",
                "open('config/doubles_stroke_classification.json')"):
        assert USES.search(use), use
    assert not USES.search('NEW = ["tests/test_doubles_stroke_classification.py"]')
    allowed = {os.path.normpath(p) for p in (
        "scripts/doubles_stroke_offline_evaluation.py", "scripts/doubles_stroke_benchmark.py",
        "scripts/doubles_stroke_mutation_check.py",
        "tests/test_doubles_stroke_classification.py",
        "tests/test_bst_stroke_classifier.py",            # enforces BST's transitive isolation
        # read-only dataset tooling (round 4): inspection scripts and their tests
        "scripts/s2_doubles_inspect.py", "scripts/doubles_dataset_inspect.py",
        "tests/test_s2_doubles_dataset.py", "tests/test_doubles_dataset_inspection.py",
        # round 5: the hit-event adapter / shared-interface tests (synthetic only)
        "tests/test_four_player_event_adapter.py",
        # round 6: the data inventory / training-readiness script and its tests (read-only)
        "scripts/four_player_training_readiness.py",
        "tests/test_four_player_training_readiness.py",
        # round 9: the four-player stroke adapter's tests (synthetic only; adapter disabled)
        "tests/test_four_player_stroke_adapter.py",
        # 2026-10-22: the research stroke-inference tests (synthetic only; disabled)
        "tests/test_four_player_stroke_research.py",
        # 2026-10-22: the read-only upstream evidence audit and its tests
        "scripts/upstream_evidence_audit.py", "tests/test_upstream_evidence_audit.py",
        # 2026-10-23: the court-side attribution experiment (diagnostic only) and its tests
        "scripts/court_side_attribution_experiment.py",
        "tests/test_court_side_attribution.py",
        # 2026-10-23: the frozen court-side validation protocol (evaluator CLI) and its tests
        "scripts/court_side_validation.py", "tests/test_court_side_validation.py")}
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "tests", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "stroke_doubles")]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if not f.endswith((".py", ".yaml", ".yml")) or rel in allowed:
                    continue
                if USES.search(open(os.path.join(dp, f), encoding="utf-8",
                                    errors="ignore").read()):
                    hits.append(rel)
    assert hits == [], hits
    bst = json.load(open(os.path.join(ROOT, "config", "bst_stroke_classifier.json"),
                         encoding="utf-8"))
    assert bst["enabled"] is False and bst["checkpoint"] is None
    from src.contact_events import rollout as RO
    assert RO.state()["state"] == "LEGACY_ALL_OFF"
    stroke = json.load(open(os.path.join(ROOT, "config", "stroke_classification.json"),
                            encoding="utf-8"))
    assert stroke.get("enabled") is False
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    assert '"tests/test_doubles_stroke_classification.py"' in runner


def test_23_attribution_rule_is_reused_unchanged():
    assert DA.DEFAULT_CONFIG["max_reach_ratio"] == 0.6 and DA.DEFAULT_CONFIG[
        "min_margin_ratio"] == 0.15 and DA.DEFAULT_CONFIG["require_motion_agreement"] is True
    assert DA.DEFAULT_CONFIG["racket_evidence"] == "EXCLUDED_NOT_VALIDATED"
    ev = one(on(), rally(), hit())
    assert ev["versions"]["attribution_config"] == DA.config_fingerprint(DA.DEFAULT_CONFIG)


# ==================================================================== evaluation
def test_24_offline_evaluation_refuses_without_data():
    script = os.path.join(ROOT, "scripts", "doubles_stroke_offline_evaluation.py")
    out = os.path.join(ROOT, "outputs", "stroke_classification", "doubles",
                       "evaluation_status.json")
    before = os.path.getmtime(out) if os.path.exists(out) else None
    r = subprocess.run([sys.executable, script, "--check"], capture_output=True, text=True,
                       cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 3, (r.returncode, r.stdout[-400:], r.stderr[-400:])
    doc = json.loads(r.stdout)
    assert doc["status"] == "BLOCKED" and doc["metrics"] is None
    assert doc["singles"]["status"] == "BLOCKED" and doc["doubles"]["status"] == "BLOCKED"
    assert "NO_VALIDATED_FOUR_PLAYER_STROKE_CLASSIFIER" in doc["doubles"]["blockers"]
    assert "NO_FROZEN_EVALUATION_MANIFEST" in doc["blockers"]
    after = os.path.getmtime(out) if os.path.exists(out) else None
    assert before == after, "--check without --write writes nothing"


def test_25_evaluation_metrics_are_correct():
    ref = [{"frame": 100, "track_id": 3, "stroke": "smash", "conditions": ["crossing"]},
           {"frame": 200, "track_id": 1, "stroke": "clear"},
           {"frame": 300, "track_id": 4, "stroke": "drop"},
           {"frame": 400, "track_id": None, "stroke": None}]

    def ev(f, track, status, label=None, cls="classified"):
        return {"frame_index": f, "track_id": track, "hitter_attribution_status": status,
                "stroke_label": label, "classification_status": cls if label else
                "unknown_stroke"}
    pred = [ev(101, 3, "candidate", "smash"),
            ev(203, 2, "candidate", "clear"),
            ev(299, None, "unknown_hitter"),
            ev(600, 1, "candidate", "drive")]
    m = MX.event_metrics(pred, ref, tol_frames=5, labels=["smash", "clear", "drop", "drive"])
    assert (m["hit_detection"]["tp"], m["hit_detection"]["fp"], m["hit_detection"]["fn"]) == \
        (3, 1, 1)
    h = m["hitter_attribution"]
    assert (h["matched_reference_hits_with_known_hitter"], h["attributed"], h["correct"]) == \
        (3, 2, 1)
    assert h["accuracy_on_attributed"] == 0.5 and h["accuracy_unknown_counted_wrong"] == 0.3333
    assert m["stroke_given_hitter"] == {"n": 1, "correct": 1, "accuracy": 1.0}
    assert m["end_to_end"] == {"reference_hits": 4, "correct": 1, "rate": 0.25}
    assert m["abstention"]["unknown_hitter_rate"] == 0.25
    assert m["timing"]["abs_median_frames"] == 1
    assert m["hit_detection"]["missed_rate"] == 0.25
    dup = MX.event_metrics(pred + [ev(104, 3, "candidate", "smash")], ref, 5,
                           ["smash", "clear", "drop", "drive"])["hit_detection"]
    assert dup["duplicate_events"] == 1 and dup["duplicate_rate"] == 0.2, dup
    assert dup["fp"] == 2, "a duplicate is still a false positive; it is also counted apart"
    c = m["classification"]
    assert c["per_class"]["clear"]["recall"] == 1.0, "stroke scored even with the wrong hitter"
    assert c["confusion"]["drop"]["ABSTAINED"] == 1
    s = MX.stratified(pred, ref, 5, ["smash"], key=lambda r: r.get("conditions") or ["none"],
                      min_support=2)
    assert s["crossing"]["metrics"] is None and s["none"]["reference_hits"] == 3
    assert abs(s["none"]["metrics"]["hit_recall"] - 2 / 3) < 1e-5   # the matcher rounds to 6 dp


def test_26_evaluation_run_separates_formats_and_compares_a_baseline():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import doubles_stroke_offline_evaluation as EV
    two = {1: BOXES[1], 3: BOXES[3]}
    occluded = {**BOXES, 4: (450, 450, 530, 640)}
    ref = [{"frame": CONTACT, "track_id": 3, "stroke": "smash", "side": "NEAR"}]
    videos = [{"frames": rally(), "contacts": [hit()], "video": DOUBLES, "reference": ref},
              {"frames": rally(boxes=occluded,                 # 4's wrist ON the shuttle
                               wrist_of=lambda tid, f: (510 + (f - CONTACT), 465)
                               if tid == 4 else None),
               "contacts": [hit()], "video": DOUBLES, "reference": ref},
              {"frames": rally(boxes=two), "contacts": [hit()], "video": SINGLES,
               "reference": ref}]
    out = EV.run(videos, on(), ["smash", "clear"], tol_frames=5, min_support=1)
    assert set(out) == {"singles", "doubles", "versions"}
    v = out["versions"]
    assert v["pipeline"] == P.VERSION and v["event_schema"] == K.EVENT_SCHEMA
    assert v["attribution_config"] == DA.config_fingerprint(DA.DEFAULT_CONFIG)
    assert v["pipeline_config_sha256"] and len(v["pipeline_config_sha256"]) == 64
    assert out["doubles"]["by_match"] and out["doubles"]["by_camera"]
    d = out["doubles"]
    h = d["metrics"]["hitter_attribution"]
    assert (h["matched_reference_hits_with_known_hitter"], h["attributed"], h["correct"]) == \
        (2, 1, 1), h
    b = d["baseline_nearest_wrist"]
    assert (b["attributed"], b["correct"]) == (2, 1), "nearest wrist picks 4 when occluded"
    assert d["metrics"]["stroke_given_hitter"] == {"n": 1, "correct": 0, "accuracy": 0.0}
    assert d["metrics"]["end_to_end"]["rate"] == 0.0, "no doubles stroke class is ever emitted"
    assert d["by_side"]["NEAR"]["reference_hits"] == 2
    assert out["singles"]["metrics"]["classification"]["coverage"] == 0.0

# ==================================================================== round 2 (2026-10-12)
def _manifest():
    """A SYNTHETIC, in-memory manifest that satisfies the schema - never written anywhere."""
    def session(sid, fmt, part, group, slots):
        return {"session_id": sid, "dataset": "synthetic", "video_sha256": "a" * 64,
                "match_format": fmt, "partition": part, "group": group,
                "permissions": {"rights_decision_ref": "r-1", "consent_ref": "c-1",
                                "declaration_sha256": "e" * 64},
                "provenance": {"source": "synthetic", "obtained_by": "x"},
                "player_slots": slots,
                "annotators": {"pass_1": "a1", "pass_2": "a2", "adjudicator": "a3"},
                "label_files": {k: "b" * 64 for k in ("pass_1_sha256", "pass_2_sha256",
                                                      "adjudicated_sha256")},
                "events": [{"frame": 48, "timestamp_s": 1.6,
                            "hitter": {"kind": "PERSON_BOX", "box": list(BOXES[3]),
                                       "player_slot": "P3", "side": "NEAR"},
                            "stroke": "smash", "stroke_status": "LABELLED",
                            "conditions": ["crossing"]}],
                "exclusions": [{"frames": [0, 10], "reason": "warm-up"}]}
    return {"schema": "doubles_stroke_evaluation_manifest/1", "template": False,
            "manifest_version": "1", "annotation_version": "v3",
            "classifier_taxonomy": {"id": "t", "labels": ["smash", "clear"]},
            "acceptance_criteria": {"path": "c.json", "sha256": "c" * 64},
            "contact_manifest": {"path": "m.json", "sha256": "d" * 64},
            "sessions": [session("s1", "DOUBLES", "HELDOUT", "g1", ["P1", "P2", "P3", "P4"]),
                         session("s2", "SINGLES", "HELDOUT", "g2", ["P1", "P3"]),
                         session("s3", "DOUBLES", "DEV", "g3", ["P1", "P2", "P3", "P4"])]}


def test_27_evaluation_manifest_schema():
    import copy
    from src.stroke_doubles import evaluation_manifest as EM
    assert EM.validate(_manifest()) == []
    tpl = json.load(open(os.path.join(ROOT, "config",
                                      "doubles_stroke_evaluation_manifest.template.json"),
                         encoding="utf-8"))
    assert "TEMPLATE_IS_NOT_A_DATASET" in EM.validate(tpl)
    cases = [
        (lambda m: m["sessions"][2].update(group="g1"), "GROUP_IN_SEVERAL_PARTITIONS:g1"),
        (lambda m: m["sessions"][0].update(player_slots=["P1", "P2", "P3"]),
         "sessions[0]:DOUBLES_NEEDS_FOUR_PLAYER_SLOTS"),
        (lambda m: m["sessions"][0]["events"][0].update(stroke="drop"),
         "sessions[0].events[0]:STROKE_NOT_IN_CLASSIFIER_TAXONOMY"),
        (lambda m: m["sessions"][0]["events"][0].update(hitter={}),
         "sessions[0].events[0]:DOUBLES_EVENT_NEEDS_HITTER_LABEL"),
        (lambda m: m["sessions"][0]["provenance"].update(player_name="someone"),
         "NAME_FIELD_FORBIDDEN:/sessions[0]/provenance/player_name"),
        (lambda m: m["sessions"][0].update(partition="DEV"), "HELDOUT_HAS_NO_DOUBLES_SESSION"),
        (lambda m: m["sessions"][1].update(partition="DEV"), "HELDOUT_HAS_NO_SINGLES_SESSION"),
        (lambda m: m["sessions"][0]["annotators"].update(pass_2="a1"),
         "sessions[0]:THREE_DISTINCT_ANNOTATORS_REQUIRED"),
        (lambda m: m["sessions"][0]["permissions"].update(consent_ref=None),
         "sessions[0]:PERMISSION_REFERENCE_MISSING:consent_ref"),
        (lambda m: m["sessions"][0]["events"][0].update(conditions=["fog"]),
         "sessions[0].events[0]:CONDITION_UNKNOWN:fog"),
        (lambda m: m.update(template=True), "TEMPLATE_IS_NOT_A_DATASET")]
    for mutate, expected in cases:
        m = copy.deepcopy(_manifest())
        mutate(m)
        assert expected in EM.validate(m), (expected, EM.validate(m))
    players = [{"local_track_id": t, "bbox": list(b)} for t, b in BOXES.items()]
    refs = EM.reference_events(_manifest()["sessions"][0], lambda f: players)
    assert refs == [{"frame": 48, "track_id": 3, "hitter_match": "MATCHED", "match": "g1",
                     "camera": None, "stroke": "smash", "side": "NEAR",
                     "conditions": ["crossing"]}], refs
    s = EM.summary(_manifest())
    assert s["HELDOUT/DOUBLES"]["hitter_boxes"] == 1 and s["HELDOUT/DOUBLES"]["groups"] == 1


def test_28_invalid_geometry_is_its_own_status():
    from src.stroke_bst import classifier as BC
    two = {1: BOXES[1], 3: BOXES[3]}

    class CourtStub(StubBackend):
        requires_court_geometry = True
    stub = CourtStub()
    ev = one(on(backend=stub), rally(boxes=two, valid=lambda f: False), hit(), SINGLES)
    assert ev["classification_status"] == K.C_INVALID_GEOMETRY and stub.calls == 0
    assert "CLASSIFIER_NEEDS_A_VALID_COURT_FOR_THE_SHOT" in ev["reasons"]
    ev = one(on(backend=CourtStub()), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_CLASSIFIED, "a valid court lets it run"

    class FakeBST:
        cfg = {"variant": {"segmentation": "middle_in_a_sec"}}

        def classify_event(self, by_frame, window, video):
            return {"status": BC.INSUFFICIENT_INPUT, "reasons": ["TOO_FEW_VALID_FRAMES"],
                    "input_quality": {"court_geometry_valid": False}}
    ev = one(on(backend=P.BSTSinglesBackend(FakeBST())), rally(boxes=two), hit(), SINGLES)
    assert ev["classification_status"] == K.C_INVALID_GEOMETRY
    assert P.BSTSinglesBackend.requires_court_geometry is True


def test_29_overlapping_candidate_events_are_one_hit():
    res = on().predict_events(rally(), [hit(CONTACT, eid="a"), hit(CONTACT + 3, eid="b"),
                                        hit(CONTACT + 5, eid="c"), hit(CONTACT + 6, eid="d")],
                              DOUBLES)
    frames = [e["frame_index"] for e in res["events"]]
    assert frames == [CONTACT, CONTACT + 6], frames
    why = sorted(s["reason"] for s in res["skipped"])
    assert why == ["WITHIN_EVENT_TOLERANCE_OF_FRAME_%d" % CONTACT] * 2, why
    raw = on().detect_candidate_hit([hit(CONTACT, eid="a"), hit(CONTACT + 3, eid="b")], "v")
    assert len(raw["hits"]) == 2, "without fps no tolerance is assumed"


# ==================================================================== round 3 (2026-10-12)
def test_30_four_player_buffers_are_separate_bounded_and_never_inherit():
    from src.stroke_doubles import buffers as B
    buf = B.FourPlayerBuffers(max_frames=20, stale_frames=5)
    frames = rally(n=60)
    for r in frames[:30]:
        assert buf.push(r)["accepted"]
    snap = buf.snapshot()
    assert {s: v["track_id"] for s, v in snap["slots"].items()} == \
        {"A": 1, "B": 2, "C": 3, "D": 4}, "first-seen order, one slot per track"
    assert all(v["frames_buffered"] == 20 for v in snap["slots"].values()), "bounded"
    seq = buf.sequence(3, 5, 30)                           # the buffer holds 10..29 only
    assert seq["observed_frames"] == 20 and all(o["bbox"] == list(BOXES[3])
                                                for o in seq["observations"])
    assert seq["buffer"]["oldest_buffered_frame"] == 10
    assert seq["buffer"]["request_starts_before_buffer"] is True
    by = {r["frame_index"]: r for r in frames}
    want = P.player_sequence(by, 3, 10, 30)
    assert [o["frame"] for o in seq["observations"]] == [o["frame"] for o in want["observations"]]
    assert buf.sequence(3, 10, 30)["buffer"]["request_starts_before_buffer"] is False
    # a fifth player while four are active: refused, nobody evicted
    buf.push(_rec(30, [_player(t, BOXES[t]) for t in BOXES] + [_player(9, (600, 500, 660,
                                                                          650))]))
    assert buf.counts["OVER_CAPACITY"] == 1 and buf.slot_of(9) is None
    # track 2 disappears; after `stale_frames` it is retired, and a NEW track takes slot B empty
    for f in range(31, 40):
        buf.push(_rec(f, [_player(t, BOXES[t]) for t in (1, 3, 4)]))
    assert buf.slot_of(2) is None and any(r["track_id"] == 2 for r in buf.retired)
    buf.push(_rec(40, [_player(t, BOXES[t]) for t in (1, 3, 4)] + [_player(7, BOXES[2])]))
    assert buf.slot_of(7) == "B" and buf.sequence(7, 0, 41)["observed_frames"] == 1, \
        "a new track never inherits a retired track's observations"
    assert buf.push(_rec(35, []))["reason"] == "OUT_OF_ORDER_OR_REPEATED_FRAME"
    buf.push(_rec(41, [_player(1, BOXES[1]), _player(1, BOXES[2])]))
    assert buf.counts["DUPLICATE_TRACK_ID_IN_FRAME"] == 1


def test_31_event_carries_match_rally_window_and_versions():
    frames = rally()
    for r in frames:
        r["experimental_analytics"] = {"rally": {"rally_id": "rally_0007" if r["frame_index"]
                                                 >= 20 else None}}
    ev = one(on(), frames, hit())
    assert ev["match_ref"].startswith("vid_") and NAME not in ev["match_ref"]
    assert ev["rally_id"] == "rally_0007" and ev["rally_id_status"] == "OBSERVED_NOT_VALIDATED"
    lo, hi = ev["frame_range"]
    assert lo <= CONTACT <= hi and hi - lo <= 31
    assert ev["classification_reason"] == "NO_VALIDATED_FOUR_PLAYER_STROKE_CLASSIFIER"
    assert ev["class_scores"] is None and ev["model_version"] is None
    assert ev["versions"]["pipeline"] == P.VERSION and ev["versions"]["attribution_config"]
    plain = one(on(), rally(), hit())
    assert plain["rally_id"] is None and plain["rally_id_status"] == "NO_RALLY_ID_AT_FRAME"

    class Scored(StubBackend):
        def classify(self, *a):
            out = super().classify(*a)
            return {**out, "class_scores": [{"class_id": 0, "probability": 0.9}],
                    "preprocessing_version": "pp/1", "model_version": "m/1"}
    two = {1: BOXES[1], 3: BOXES[3]}
    ev = one(on(backend=Scored()), rally(boxes=two), hit(), SINGLES)
    assert ev["class_scores"] == [{"class_id": 0, "probability": 0.9}]
    assert (ev["preprocessing_version"], ev["model_version"]) == ("pp/1", "m/1")
    assert ev["classification_reason"] is None


def test_32_out_of_order_and_malformed_inputs():
    res = on().predict_events(rally(n=200), [hit(150, eid="b"), hit(48, eid="a")], DOUBLES)
    assert [e["frame_index"] for e in res["events"]] == [48, 150], "frame order, not input order"
    bad = rally()
    for r in bad[40:56]:
        r["players"][2]["pose"]["keypoints"] = r["players"][2]["pose"]["keypoints"][:5]
        r["shuttle"] = {"bbox": "broken", "confidence": None}
    ev = one(on(), bad, hit())
    assert ev["hitter_attribution_status"] in (K.HITTER_CANDIDATE, K.HITTER_UNKNOWN)
    assert ev["classification_status"] == K.C_UNSUPPORTED
    seq = on().prepare_player_sequence({r["frame_index"]: r for r in bad}, 3, 40, 56)
    assert "POSE_MISSING_OR_MALFORMED" in seq["flags"]


def test_33_rights_gate_trusts_the_review_log_not_the_manifest():
    import copy
    import tempfile
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import stroke_governance_fixtures as FX
    from src.stroke_doubles import evaluation_manifest as EM
    from src.stroke_temporal import rights_review as RR
    tmp = tempfile.mkdtemp(prefix="dbl_rights_")
    paths = FX.world(tmp)                                  # synthetic: 3 videos cleared
    rr = RR.RightsReviews(paths["rights_reviews"], paths["reviewers"], paths["ledger"])
    m = _manifest()
    for i, sess in enumerate(m["sessions"]):
        sha = FX.sha(i)
        sess["video_sha256"] = sha
        sess["permissions"]["declaration_sha256"] = RR.declaration_sha(FX.rights_decl(sha))
        sess["permissions"]["rights_decision_ref"] = rr.history(sha)[-1]["entry_sha256"][:16]
    assert EM.rights_check(m, rr) == [], EM.rights_check(m, rr)
    m2 = copy.deepcopy(m)
    m2["sessions"][0]["video_sha256"] = FX.sha(9)          # never reviewed
    assert EM.rights_check(m2, rr)[0].startswith("sessions[0]:RIGHTS_NOT_DECIDED")
    m3 = copy.deepcopy(m)
    m3["sessions"][1]["permissions"]["declaration_sha256"] = "0" * 64   # declaration changed
    assert EM.rights_check(m3, rr)[0].startswith("sessions[1]:RIGHTS_NOT_DECIDED:DECLARATION")
    m4 = copy.deepcopy(m)
    m4["sessions"][2]["permissions"]["rights_decision_ref"] = "deadbeef"
    assert EM.rights_check(m4, rr) == [
        "sessions[2]:RIGHTS_REFERENCE_DOES_NOT_NAME_THE_CURRENT_DECISION"]
    # a later decision clears the bytes for storage only: evaluation is not a permitted use
    sha1 = FX.sha(1)
    rr.record(content_sha256=sha1, decision="RIGHTS_CLEARED", reviewer="rev1",
              evidence_reference=FX.REF, permitted_uses=["storage"],
              declaration_sha256=RR.declaration_sha(FX.rights_decl(sha1)))
    m5 = copy.deepcopy(m)
    m5["sessions"][1]["permissions"]["rights_decision_ref"] = \
        rr.history(sha1)[-1]["entry_sha256"][:16]
    assert EM.rights_check(m5, rr) == ["sessions[1]:EVALUATION_USE_NOT_PERMITTED"], \
        EM.rights_check(m5, rr)
    real = RR.RightsReviews()
    assert all("RIGHTS_NOT_DECIDED" in x for x in EM.rights_check(m, real)), \
        "the real log holds no decision for synthetic content"


def test_34_acceptance_criteria_are_owner_values_and_fail_closed():
    import copy
    from src.stroke_doubles import acceptance as ACC
    doc = ACC.load()
    assert doc["status"] == "PROPOSED_NOT_APPROVED" and ACC.state(doc) == "PROPOSED"
    assert all(r["value"] is None for f in ACC.FORMATS for r in doc["thresholds"][f]), \
        "no threshold was invented"
    assert ACC.check_report({}, doc)["verdict"] == "INCOMPLETE"
    filled = copy.deepcopy(doc)
    for f in ACC.FORMATS:
        for r in filled["thresholds"][f]:
            r["value"] = 0.5 if r["metric"] != "timing.abs_median_frames" else 3
    assert ACC.state(filled) == "PROPOSED", "values without an approval reference"
    filled["owner_approval_reference"] = "synthetic-test-only"
    assert ACC.state(filled) == "VALID"
    good = MX.event_metrics(
        [{"frame_index": 100, "track_id": 3, "hitter_attribution_status": "candidate",
          "stroke_label": "smash", "classification_status": "classified"}],
        [{"frame": 100, "track_id": 3, "stroke": "smash"}], 5, ["smash"])
    assert ACC.check_report({"SINGLES": good, "DOUBLES": good}, filled)["verdict"] == "PASS"
    out = ACC.check_report({"SINGLES": good}, filled)
    assert out["verdict"] == "INCOMPLETE" and any(m.startswith("DOUBLES:") for m in out["missing"])
    worse = copy.deepcopy(good)
    worse["hit_detection"]["precision"] = 0.1
    out = ACC.check_report({"SINGLES": good, "DOUBLES": worse}, filled)
    assert out["verdict"] == "FAIL" and out["failed"][0]["metric"] == "hit_detection.precision"
    broken = copy.deepcopy(filled)
    broken["thresholds"]["DOUBLES"] = broken["thresholds"]["DOUBLES"][1:]
    assert ACC.state(broken) == "INVALID"


def test_35_no_write_attempt_inside_the_repository():
    """Content hashes cannot show that nothing was WRITTEN; an audit hook can. Every open for
    writing, rename, replace or removal under the repository during inference and the gate check
    is recorded (temporary folders excepted)."""
    import tempfile
    root = os.path.normcase(os.path.abspath(ROOT))
    tmp = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
    seen, on_flag = [], [True]

    def hook(event, args):
        if not on_flag[0]:
            return
        path, writing = None, False
        if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            path = args[0]
            mode, flags = (args[1] if len(args) > 1 else None), (args[2] if len(args) > 2
                                                                  else 0)
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
                bool(isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR |
                                                         os.O_APPEND | os.O_CREAT))
        elif event in ("os.rename", "os.remove", "os.rmdir", "os.mkdir", "shutil.rmtree",
                       "shutil.move", "shutil.copyfile") and args:
            path, writing = args[0], True
        if writing and isinstance(path, (str, os.PathLike)):
            full = os.path.normcase(os.path.abspath(os.fspath(path)))
            if full.startswith(root) and not full.startswith(tmp):
                seen.append((event, full))
    sys.addaudithook(hook)
    try:
        on().predict_events(rally(), [hit()], DOUBLES)
        on(classifier_backend="bst").predict_events(rally(boxes={1: BOXES[1], 3: BOXES[3]}),
                                                    [hit()], SINGLES)
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import doubles_stroke_offline_evaluation as EV
        EV.prerequisites()
    finally:
        on_flag[0] = False                   # an audit hook cannot be removed; it is disarmed
    assert seen == [], seen[:5]


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
