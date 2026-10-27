"""
Four-player stroke adapter - src/stroke_doubles/four_player_stroke_adapter.py: a single-hitter
view of four-player records for the served two-player temporal classifier, disabled.

    python tests/test_four_player_stroke_adapter.py      (or pytest)

Synthetic only: invented four-player rallies in memory and UNTRAINED weights (random
initialisation) around the real classifier class. The served checkpoint is hashed, never opened
as a model; no dataset or video is read. These tests prove the adapter accepts, rejects and
refuses correctly - never that any stroke is recognised. Nothing here is model-accuracy evidence.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                         # noqa: E402

from src.contact_events import doubles_attribution as DA                  # noqa: E402
from src.stroke import feature_builder as FB                               # noqa: E402
from src.stroke_doubles import four_player_stroke_adapter as A            # noqa: E402
from src.stroke_doubles import safe_checkpoint as SCK                     # noqa: E402
from src.stroke_doubles import pipeline as P                               # noqa: E402

_PASSED, _FAILED = [], []
GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
FPS = 30.0
DOUBLES = {"fps": FPS, "width": 1280, "height": 720, "match_format": "DOUBLES"}
NAME = "Jane Q Player-Match-Final"
BOXES = {1: (500, 250, 560, 400), 2: (700, 250, 760, 400),       # FAR half (top)
         3: (400, 450, 480, 640), 4: (800, 450, 880, 640)}       # NEAR half (bottom)
THREE = {k: BOXES[k] for k in (1, 3, 4)}
CONTACT = 48
SHUTTLE_AT = (510.0, 465.0)
T = A.PURPOSE_TEST
ON = {**A.DEFAULTS, "enabled": True, "config_problems": []}
IX = FB.FEATURE_INDEX
FEATURE_NAMES_SHA256 = "f6ad24672a51328234875165715379f9e8831d15dbebc916bda2255b33206c94"


# ==================================================================== fixtures
def _hom(quad):
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    from src.stroke.court_frame import _homography
    return _homography(quad, [[0.0, 0.0], [COURT_WIDTH_M, 0.0],
                              [COURT_WIDTH_M, COURT_LENGTH_M], [0.0, COURT_LENGTH_M]]).tolist()


def _player(tid, box, wrist=None, prov="detected", pose=True):
    """An anatomically placed COCO-17 pose: the ankles are on the box's bottom edge, so the
    builder's feet and the tracker's foot point name the same court half."""
    x1, y1, x2, y2 = box
    w, h, cx = x2 - x1, y2 - y1, (x1 + x2) / 2.0
    pts = [(cx, y1 + 0.08 * h), (cx - 0.05 * w, y1 + 0.06 * h), (cx + 0.05 * w, y1 + 0.06 * h),
           (cx - 0.1 * w, y1 + 0.07 * h), (cx + 0.1 * w, y1 + 0.07 * h),
           (cx - 0.25 * w, y1 + 0.2 * h), (cx + 0.25 * w, y1 + 0.2 * h),
           (cx - 0.35 * w, y1 + 0.35 * h), (cx + 0.35 * w, y1 + 0.35 * h),
           (cx - 0.4 * w, y1 + 0.5 * h), (cx + 0.4 * w, y1 + 0.5 * h),
           (cx - 0.15 * w, y1 + 0.55 * h), (cx + 0.15 * w, y1 + 0.55 * h),
           (cx - 0.15 * w, y1 + 0.78 * h), (cx + 0.15 * w, y1 + 0.78 * h),
           (cx - 0.15 * w, float(y2)), (cx + 0.15 * w, float(y2))]
    kps = [{"x": float(x), "y": float(y), "confidence": 0.9} for x, y in pts]
    if wrist is not None:
        kps[10] = {"x": float(wrist[0]), "y": float(wrist[1]), "confidence": 0.9}
    return {"local_track_id": tid, "bbox": [x1, y1, x2, y2], "confidence": 0.9,
            "provenance": prov, "is_player": True, "foot_image_xy": [cx, y2],
            "track_age_frames": 100, "frames_since_real_detection": 0, "frames_since_seen": 0,
            "confirmed": True,
            "identity": {"identity_source": "TRACK_CONTINUITY", "identity_status": "ACTIVE",
                         "identity_score": None, "stable_player_id": NAME + "_player_01"},
            "pose": {"status": "HIGH", "keypoints": kps} if pose else
            {"status": "MISSING", "keypoints": []}}


def _rec(f, players, shuttle=None, shot=0, valid=True, t=None):
    if shuttle is None or isinstance(shuttle, dict):
        sh = shuttle                                       # none, or a malformed row verbatim
    else:
        sh = {"bbox": [shuttle[0] - 3, shuttle[1] - 3, shuttle[0] + 3, shuttle[1] + 3],
              "confidence": 0.9}
    out = {"frame_index": f, "video_id": NAME,
           "shot": {"shot_id": shot, "is_boundary": False, "is_dissolve": False},
           "court": ({"valid": True, "homography_image_to_court": _hom(GOOD)} if valid
                     else {"valid": False, "homography_image_to_court": None}),
           "players": players, "rackets": [], "shuttle": sh}
    ts = f / FPS if t is None else t(f)
    if ts is not None:
        out["timestamp_seconds"] = ts
    return out


def _swing(f, contact, at):
    if contact - 3 <= f <= contact + 2:
        return (at[0] + 4 * (f - contact), at[1] - 3 * (f - contact))
    return None


def rally(n=90, hitter=3, contact=CONTACT, shuttle_at=SHUTTLE_AT, boxes=None,
          shuttle=lambda f: True, valid=lambda f: True, shot=lambda f: 0, wrist_of=None,
          present=lambda tid, f: True, pose=lambda tid, f: True,
          prov=lambda tid, f: "detected", box_of=None, tid_of=None, extra=None, t=None):
    """`shuttle(f)`: True (a detection), False (none) or a dict (a malformed row, verbatim).
    `box_of(tid, f)`: another box that frame; `tid_of(tid, f)`: the id the tracker reports for
    the player that started as `tid`; `extra(f)`: more player rows."""
    boxes = dict(boxes or BOXES)
    out = []
    for f in range(n):
        ps = []
        for tid, box in boxes.items():
            if not present(tid, f):
                continue
            b = (box_of(tid, f) if box_of else None) or box
            wr = _swing(f, contact, (shuttle_at[0] - 5, shuttle_at[1] + 5)) \
                if tid == hitter else None
            if wrist_of is not None:
                wr = wrist_of(tid, f) or wr
            shown = (tid_of(tid, f) if tid_of else None) or tid
            ps.append(_player(shown, b, wrist=wr, prov=prov(tid, f), pose=pose(tid, f)))
        ps += list(extra(f)) if extra else []
        s = shuttle(f)
        sh = s if isinstance(s, dict) else \
            ((shuttle_at[0] + (f - contact), shuttle_at[1]) if s else None)
        out.append(_rec(f, ps, shuttle=sh, shot=shot(f), valid=valid(f), t=t))
    return out


def hit(frame=CONTACT, side="bottom", **kw):
    return {"event_id": "c%d" % frame, "frame_index": frame, "status": "CONTACT_CANDIDATE",
            "side": side, "timestamp_seconds": frame / FPS, **kw}


class _Tax:
    """Twelve synthetic class names: nothing a test emits can read as a stroke label."""
    dataset = A.SYNTHETIC_SOURCE
    labels = tuple("synthetic_%02d" % i for i in range(12))

    def __len__(self):
        return len(self.labels)

    def label(self, i):
        return self.labels[int(i)]

    def index(self, name):
        return self.labels.index(name)


_CACHE = {}


def classifier(source=A.SYNTHETIC_SOURCE, threshold=None, fitted=False):
    """The real StrokeClassifier class around UNTRAINED weights (random initialisation).
    `source="BFMD"` only CLAIMS a trained source, to exercise the permission gate."""
    key = (source, threshold, fitted)
    if key not in _CACHE:
        import torch
        from src.stroke import model as M
        from src.stroke import stroke_inference as SINF
        torch.manual_seed(0)
        net = M.build_model("tcn", 12, FB.DEFAULT_PRE + FB.DEFAULT_POST + 1, FB.FEATURE_COUNT,
                            source, "offline").eval()
        if fitted:
            net.norm.fitted.fill_(1.0)
        payload = {"source_dataset": source, "window_mode": "offline", "architecture": "tcn",
                   "feature_names": list(FB.FEATURE_NAMES), "feature_schema": FB.schema_dict(),
                   "n_classes": 12, "features_per_frame": FB.FEATURE_COUNT}
        _CACHE[key] = SINF.StrokeClassifier(net, _Tax(), payload, torch.device("cpu"), threshold)
    return _CACHE[key]


def adapter(clf="synthetic", config=None, **kw):
    return A.FourPlayerStrokeAdapter(config={**ON, **(config or {})},
                                     classifier=classifier() if clf == "synthetic" else clf,
                                     **kw)


def one(frames=None, video=DOUBLES, contact=CONTACT, purpose=T, ad=None, contacts=None, **kw):
    ad = ad if ad is not None else adapter(**kw)
    res = ad.classify_events(frames if frames is not None else rally(),
                             contacts if contacts is not None else [hit(contact)], video,
                             purpose)
    assert res["status"] == "OK" and len(res["events"]) == 1, res
    return res["events"][0]


def refused(e, stage, *codes):
    assert e["status"] == A.REJECTED and e["rejection_stage"] == stage, \
        (e["status"], e["rejection_stage"], e["exclusion_reasons"])
    for c in codes:
        assert c in e["exclusion_reasons"], (c, e["exclusion_reasons"])
    assert e["stroke"]["label"] is None and e["stroke"]["confidence"] is None
    assert e["software_test_output"] is None
    return e


def context(frames, video=DOUBLES):
    pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
    ctx = pipe.build_context(frames, video)
    return pipe, ctx, ctx.court_for(ctx.run_for(CONTACT))


def view_of(frames, track_id=3, side="bottom", video=DOUBLES):
    _, ctx, court = context(frames, video)
    return A.build_hitter_window(ctx, court, video, CONTACT, track_id, side)


class FixedHitter(P.DoublesStrokePipeline):
    """The attribution answer fixed by the test, to reach the adapter's OWN later checks.
    Never a stand-in for the rule: every other test runs the real doubles_attribution."""

    def __init__(self, track_id=3, side="NEAR", pairs=()):
        super().__init__(config=dict(P.DEFAULTS), backend=None)
        self._fixed = (track_id, side, pairs)

    def attribute_hitter(self, hit, ctx):
        tid, side, pairs = self._fixed
        return {"attribution": "TRACK", "track_id": tid, "confidence": {"value": 0.5},
                "unknown_reasons": [], "_player_side": side, "players_in_window": 4,
                "capacity_exceeded": False, "overlapping_pairs": [list(p) for p in pairs],
                "tracker_state": {"state": "WARM"}}


def _sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def _manifest():
    return json.load(open(A.MODEL_MANIFEST, encoding="utf-8"))


def _temp_manifest(d, **fields):
    p = os.path.join(d, "manifest.json")
    json.dump(fields, open(p, "w", encoding="utf-8"))
    return p


# ==================================================================== 1. disabled by default
def test_01_disabled_by_default_and_reads_nothing():
    cfg = json.load(open(A.CONFIG_PATH, encoding="utf-8"))
    assert cfg["schema"] == A.CONFIG_SCHEMA and cfg["enabled"] is False
    assert cfg["opponent_masking_validation"] is None
    assert A.load_config()["enabled"] is False and A.load_config()["config_problems"] == []

    class Unreadable:
        def __iter__(self):
            raise AssertionError("a disabled adapter read the records")
    shipped = A.FourPlayerStrokeAdapter(classifier=classifier())
    res = shipped.classify_events(Unreadable(), Unreadable(), DOUBLES, T)
    assert res["status"] == A.DISABLED and res["events"] == []
    e = shipped.classify_event(hit(), None, DOUBLES, T)
    assert e["status"] == A.DISABLED and e["stroke"]["label"] is None
    # an unreadable or inconsistent config is disabled, with the reason
    with tempfile.TemporaryDirectory() as d:
        for text, code in (("{not json", "CONFIG_UNREADABLE:JSONDecodeError"),
                           ("[]", "CONFIG_UNREADABLE:ValueError"),
                           ('{"enabled": "yes"}', "ENABLED_NOT_A_BOOLEAN"),
                           ('{"enabled": true, "opponent_masking_validation": "ok"}',
                            "MASKING_VALIDATION_NOT_AN_OBJECT")):
            p = os.path.join(d, "c.json")
            open(p, "w", encoding="utf-8").write(text)
            c = A.load_config(p)
            assert c["enabled"] is False and code in c["config_problems"], (text, c)
        assert A.load_config(os.path.join(d, "absent.json"))["enabled"] is False


# ==================================================================== 2. four players accepted
def test_02_four_player_input_accepted_and_the_two_player_contract_unchanged():
    e = one()
    assert e["status"] == A.SOFTWARE_TEST_ONLY and e["rejection_stage"] is None
    assert e["hitter"]["hitter_id"] == "track:3" and e["hitter"]["court_side"] == "NEAR"
    assert e["window"] == [CONTACT - 15, CONTACT + 15]
    q = e["input_quality"]
    assert q["players_in_window"] == 4 and q["measured_pose_frames"] == 31
    assert q["opponent_group"] == {"columns": [97, 98, 99, 100],
                                   "features": list(A.OPPONENT_FEATURES),
                                   "state": "MASKED_IN_EVERY_FRAME"}
    # untrained weights never produce a prediction: the output is kept apart from `stroke`
    assert e["stroke"]["label"] is None and e["stroke"]["confidence"] is None
    out = e["software_test_output"]
    assert out["label"] in _Tax.labels and 0.0 < out["confidence"] <= 1.0
    assert "UNTRAINED_SYNTHETIC_WEIGHTS_OUTPUT_IS_NOT_A_PREDICTION" in e["exclusion_reasons"]
    assert e["validated"] is False and e["contact_validated"] is False
    assert e["production_taxonomy_label"] is None
    assert e["partner_modelled"] is False and e["opponents_modelled"] is False
    # the legacy two-player contract: same signatures, same feature order, same answer
    from src.stroke import stroke_inference as SINF
    assert list(inspect.signature(SINF.StrokeClassifier.classify_contact).parameters) == [
        "self", "video_id", "contact_frame", "side", "court", "poses_by_frame",
        "shuttle_by_frame", "court_valid_by_frame", "player_id", "fps", "top_k"]
    assert list(inspect.signature(FB.WindowBuilder.build).parameters) == [
        "self", "contact_frame", "side", "poses_by_frame", "shuttle_by_frame",
        "court_valid_by_frame"]
    assert hashlib.sha256("\n".join(FB.FEATURE_NAMES).encode()).hexdigest() == \
        FEATURE_NAMES_SHA256
    two = rally(boxes={1: BOXES[1], 3: BOXES[3]})
    _, ctx, court = context(two)
    poses, shuttle, valid = SINF.perception_to_evidence(two)
    legacy = classifier().classify_contact("v", CONTACT, "bottom", court, poses, shuttle, valid)
    assert legacy["status"] == SINF.S_CLASSIFIED and legacy["association"] == "ASSOCIATED"
    # singles and an unknown format are not this adapter's input
    s = one(two, {**DOUBLES, "match_format": "SINGLES"})
    refused(s, "VIDEO", "SINGLES_USE_THE_EXISTING_TWO_PLAYER_PATH")
    u = one(video={**DOUBLES, "match_format": "UNKNOWN_FORMAT"})
    refused(u, "VIDEO", "MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED")


# ==================================================================== 3. two players, one side
def test_03_two_players_on_the_same_side():
    from src.stroke import stroke_inference as SINF
    frames = rally()
    _, ctx, court = context(frames)
    poses, shuttle, valid = SINF.perception_to_evidence(frames)
    # the UNCHANGED builder, given four-player frames, cannot bind the side to one pose
    raw = FB.WindowBuilder(court, fps=FPS).build(CONTACT, "bottom", poses, shuttle, valid)
    assert raw["status"] == "REJECTED"
    assert raw["reject_reason"] == "HITTER_NOT_ASSOCIATED_AMBIGUOUS_SAME_SIDE"
    # the adapter decides the hitter by tracker id first; its view holds that id's rows only
    v = view_of(frames)
    assert v["built"]["status"] == "OK" and v["built"]["association"] == "ASSOCIATED"
    assert all(len(rows) == 1 and rows[0]["local_track_id"] == 3 for rows in v["poses"].values())
    assert one(frames)["hitter"]["track_id"] == 3
    # the detector's side is only a hint: without one, the hitter's own measured half is used
    e = one(frames, contacts=[hit(side=None)])
    assert e["status"] == A.SOFTWARE_TEST_ONLY and e["hitter"]["court_side"] == "NEAR"
    # the half names two people: equally close partners stay an unknown hitter, never a pick
    amb = one(rally(wrist_of=lambda tid, f: (512, 468) if tid == 4 else None))
    refused(amb, "HITTER", "HITTER_UNKNOWN", "ATTRIBUTION:" + DA.U_AMBIGUOUS)
    assert amb["hitter"]["hitter_id"] == "unknown" and amb["hitter"]["track_id"] is None


# ==================================================================== 4. hitter pose at contact
def test_04_a_missing_hitter_pose_is_never_replaced():
    nopose = rally(pose=lambda tid, f: not (tid == 3 and f == CONTACT))
    e = refused(one(nopose), "POSE", "HITTER_POSE_MISSING_AT_CONTACT")
    assert e["hitter"]["track_id"] == 3                 # attributed, and still not classified
    v = view_of(nopose)
    assert v["poses"][CONTACT] == [] and v["built"]["features"] is None
    assert v["built"]["reject_reason"] == "HITTER_NOT_ASSOCIATED_NO_POSE"
    assert all(r["local_track_id"] == 3 for rows in v["poses"].values() for r in rows)
    absent = rally(present=lambda tid, f: not (tid == 3 and f == CONTACT))
    refused(one(absent), "POSE", "HITTER_TRACK_ABSENT_AT_CONTACT")
    predicted = rally(prov=lambda tid, f: "predicted" if (tid == 3 and f == CONTACT)
                      else "detected")
    refused(one(predicted), "POSE", "HITTER_BOX_PREDICTED_AT_CONTACT")
    # the trap this closes: the true hitter (track 4) is undetected at the contact frame, and
    # the unchanged builder then takes the only pose left on that half - the partner
    from src.stroke import stroke_inference as SINF
    trap = rally(hitter=4, shuttle_at=(790.0, 465.0),
                 present=lambda tid, f: not (tid == 4 and f == CONTACT))
    _, ctx, court = context(trap)
    poses, shuttle, valid = SINF.perception_to_evidence(trap)
    raw = FB.WindowBuilder(court, fps=FPS).build(CONTACT, "bottom", poses, shuttle, valid)
    assert raw["status"] == "OK" and raw["association"] == "ASSOCIATED"
    assert [p["local_track_id"] for p in poses[CONTACT]] == [1, 2, 3]     # 3 is the partner
    e = refused(one(trap), "POSE", "HITTER_TRACK_ABSENT_AT_CONTACT")
    assert e["hitter"]["track_id"] == 4                 # never re-pointed at the partner


# ==================================================================== 5. partner pose
def test_05_a_missing_partner_changes_nothing():
    base = view_of(rally())["built"]["features"]
    for frames in (rally(pose=lambda tid, f: tid != 4),             # partner without a pose
                   rally(present=lambda tid, f: tid != 4),          # partner not detected
                   rally(pose=lambda tid, f: tid == 3)):            # only the hitter has a pose
        e = one(frames)
        assert e["status"] == A.SOFTWARE_TEST_ONLY and e["hitter"]["track_id"] == 3
        assert np.array_equal(view_of(frames)["built"]["features"], base)
    assert one(rally())["software_test_output"] == \
        one(rally(present=lambda tid, f: tid != 4))["software_test_output"]


# ==================================================================== 6. track identity
def test_06_track_identity_changes_inside_the_window():
    C = CONTACT
    # the tracker exchanges the partners' ids: track 3's box is suddenly the partner's
    swap = rally(box_of=lambda tid, f: (BOXES[4] if tid == 3 else BOXES[3])
                 if (tid in (3, 4) and f >= C + 5) else None)
    refused(one(swap), "TRACK", "HITTER_TRACK_POSITION_JUMP")
    # the hitter's id is replaced by a new id; the new id's rows are never taken in
    ends = rally(boxes=THREE, tid_of=lambda tid, f: 7 if (tid == 3 and f >= C + 6) else None)
    refused(one(ends), "TRACK", "HITTER_TRACK_ENDS_INSIDE_WINDOW")
    v = view_of(ends)
    assert all(r["local_track_id"] == 3 for rows in v["poses"].values() for r in rows)
    assert v["measured_pose_frames"] == 21 and v["poses"][C + 6] == []
    starts = rally(boxes=THREE, tid_of=lambda tid, f: 9 if (tid == 3 and f < C - 6) else None)
    refused(one(starts), "TRACK", "HITTER_TRACK_STARTS_INSIDE_WINDOW")
    # with four players the same switch makes a fifth id: refused one stage earlier
    five = rally(tid_of=lambda tid, f: 7 if (tid == 3 and f >= C + 6) else None)
    refused(one(five), "HITTER", "MORE_THAN_FOUR_PLAYER_TRACKS_IN_WINDOW")
    # one id on two rows of a frame
    dup = rally(extra=lambda f: [_player(3, BOXES[4])] if f == C + 4 else [])
    refused(one(dup, ad=adapter(pipeline=FixedHitter())), "TRACK",
            "HITTER_TRACK_ID_DUPLICATED_IN_A_FRAME")
    # the partner's box overlaps the hitter's inside the window, away from the contact
    over = rally(box_of=lambda tid, f: (440, 450, 520, 640)
                 if (tid == 4 and C + 8 <= f <= C + 10) else None)
    e = refused(one(over), "TRACK", "HITTER_TRACK_OVERLAPS_ANOTHER_PLAYER_IN_WINDOW")
    assert [3, 4] in e["input_quality"]["overlapping_pairs"]
    # NOT a switch: the same id missing for three frames is three missing frames, masked
    gap = rally(present=lambda tid, f: not (tid == 3 and C + 8 <= f <= C + 10))
    e = one(gap)
    assert e["status"] == A.SOFTWARE_TEST_ONLY and e["input_quality"]["measured_pose_frames"] == 28
    x = view_of(gap)["built"]["features"]
    rows = [C + 8 - (C - 15), C + 9 - (C - 15), C + 10 - (C - 15)]
    assert (x[rows, IX["player.present"]] == 0).all() and (x[rows, :51] == 0).all()
    assert (np.delete(x[:, IX["player.present"]], rows) == 1).all()
    # a Kalman-predicted box is not a measured pose either
    pred = rally(prov=lambda tid, f: "predicted" if (tid == 3 and f == C + 9) else "detected")
    v = view_of(pred)
    assert v["predicted_box_frames"] == 1 and v["poses"][C + 9] == []
    # the lifetime rule looks at the camera run, not just the window
    by = {r["frame_index"]: r for r in gap}
    run = {"first_frame": 0, "last_frame": 89}
    assert A.track_problems(by, run, 3, C - 15, C + 15, []) == []
    assert A.track_problems(by, run, 3, C - 15, C + 15, [[3, 4]]) == [
        "HITTER_TRACK_OVERLAPS_ANOTHER_PLAYER_IN_WINDOW"]
    assert A.track_problems(by, run, 99, C - 15, C + 15, []) == [
        "HITTER_TRACK_STARTS_INSIDE_WINDOW", "HITTER_TRACK_ENDS_INSIDE_WINDOW"]


# ==================================================================== 7. unknown hitter
def test_07_unknown_hitter_attribution():
    # nobody's wrist is within reach of the shuttle: no hitter, so no stroke is attempted
    e = refused(one(rally(hitter=None, shuttle_at=(640.0, 430.0))), "HITTER", "HITTER_UNKNOWN",
                "ATTRIBUTION:" + DA.U_NO_REACH)
    h = e["hitter"]
    assert h["hitter_id"] == "unknown" and h["track_id"] is None and h["court_side"] is None
    assert h["attribution_status"] == "unknown_hitter" and h["attribution_confidence"] is None
    assert h["attribution_confidence_type"] is None and DA.U_NO_REACH in h["unknown_reasons"]
    # a known hitter carries the rule's score, typed, and kept apart from the model's score
    k = one()
    assert k["hitter"]["attribution_status"] == "candidate"
    assert 0.0 <= k["hitter"]["attribution_confidence"] <= 1.0
    assert k["hitter"]["attribution_confidence_type"] == "UNCALIBRATED_RULE_SCORE"
    assert k["hitter"]["attribution_confidence"] != k["software_test_output"]["confidence"]
    # more than four tracks: the rule only looked at four of them
    five = {**BOXES, 5: (600, 450, 680, 640)}
    refused(one(rally(boxes=five)), "HITTER", "MORE_THAN_FOUR_PLAYER_TRACKS_IN_WINDOW")
    # the hitter's half was not measured, or the attribution itself failed
    refused(one(ad=adapter(pipeline=FixedHitter(side=None))), "HITTER",
            "HITTER_COURT_HALF_NOT_MEASURED")

    class Broken(P.DoublesStrokePipeline):
        def attribute_hitter(self, hit, ctx):
            raise RuntimeError("boom")
    e = one(ad=adapter(pipeline=Broken(config=dict(P.DEFAULTS), backend=None)))
    assert e["status"] == A.ERROR and e["rejection_stage"] == "HITTER"
    assert e["exclusion_reasons"] == ["ATTRIBUTION_FAILED:RuntimeError"]
    assert e["stroke"]["label"] is None and e["software_test_output"] is None
    # the tracker's half and the builder's half disagree: the builder's own rule refuses
    e = refused(one(ad=adapter(pipeline=FixedHitter(side="FAR"))), "FEATURES",
                "BUILDER:HITTER_NOT_ASSOCIATED_NO_CANDIDATE_ON_SIDE")


# ==================================================================== 8. court geometry
def test_08_invalid_court_geometry():
    e = refused(one(rally(valid=lambda f: False)), "COURT",
                "NO_VALIDATED_COURT_FOR_THE_CAMERA_SHOT")
    assert e["hitter"]["attribution_status"] == "not_run"
    # the court is the camera shot's: a shot without one is refused although another has one
    other = rally(valid=lambda f: f < 30, shot=lambda f: 0 if f < 30 else 1, n=120)
    refused(one(other, contact=70), "COURT", "NO_VALIDATED_COURT_FOR_THE_CAMERA_SHOT")
    # the builder is given the video's real frame size, not an assumed 1280 x 720
    frames = rally()
    _, ctx, court = context(frames)
    assert (court.width, court.height) == (0.0, 0.0)                  # the plan's court has none
    for video in (DOUBLES, {**DOUBLES, "width": 1920, "height": 1080}):
        v = A.build_hitter_window(ctx, court, video, CONTACT, 3, "bottom")
        assert (v["court"].width, v["court"].height) == (video["width"], video["height"])
        assert v["court"].quad == court.quad
        row = v["built"]["features"][15]
        assert abs(row[IX["player.bbox_w_norm"]] - 80.0 / video["width"]) < 1e-6
        assert abs(row[IX["player.bbox_h_norm"]] - 190.0 / video["height"]) < 1e-6


# ==================================================================== 9. window and timestamps
def test_09_invalid_window_and_timestamps():
    C = CONTACT
    refused(one(rally(shot=lambda f: 0 if f < 40 else 1)), "WINDOW",
            "WINDOW_CROSSES_RUN_START:CAMERA_CUT")
    refused(one(rally(contact=10), contact=10), "WINDOW", "WINDOW_BEFORE_FRAME_ZERO")
    refused(one(rally(contact=80), contact=80), "WINDOW", "WINDOW_CROSSES_RUN_END")
    gap = [r for r in rally() if r["frame_index"] != C + 9]             # a dropped frame
    refused(one(gap), "WINDOW", "WINDOW_CROSSES_RUN_END")
    # timestamps: missing, repeated, another frame rate, or disagreeing with the hit's own
    refused(one(rally(t=lambda f: None if f == C + 4 else f / FPS)), "TIMESTAMPS",
            "WINDOW_TIMESTAMP_MISSING")
    refused(one(rally(t=lambda f: (C + 3) / FPS if f == C + 4 else f / FPS)), "TIMESTAMPS",
            "WINDOW_TIMESTAMPS_NOT_INCREASING")
    slow = one(rally(t=lambda f: f / 25.0))
    refused(slow, "TIMESTAMPS", "WINDOW_TIME_SPAN_NOT_THE_TRAINING_SPAN",
            "HIT_TIME_DISAGREES_WITH_TIMELINE")
    refused(one(video={**DOUBLES, "fps": 25.0}), "VIDEO", "FRAME_RATE_NOT_THE_TRAINING_RATE")
    refused(one(video={**DOUBLES, "fps": 60.0}), "VIDEO", "FRAME_RATE_NOT_THE_TRAINING_RATE")
    assert one(video={**DOUBLES, "fps": 29.97})["status"] == A.SOFTWARE_TEST_ONLY
    # the hit event's own fields
    ad = adapter()
    frames = rally()
    ctx = ad.pipe.build_context(frames, DOUBLES)
    good = ad.pipe.detect_candidate_hit([hit()], ctx.video_id, fps=FPS)["hits"][0]
    assert A.verify_hit(good) == [] and ad.classify_event(good, ctx, DOUBLES, T)["status"] == \
        A.SOFTWARE_TEST_ONLY
    for change, code in (({"contact_time_s": float("nan")}, "HIT_TIMESTAMP_INVALID"),
                         ({"contact_time_s": -1.0}, "HIT_TIMESTAMP_INVALID"),
                         ({"contact_time_s": "1.6"}, "HIT_TIMESTAMP_INVALID"),
                         ({"frame_index": -3}, "HIT_FRAME_NOT_A_NON_NEGATIVE_INTEGER"),
                         ({"frame_index": 48.0}, "HIT_FRAME_NOT_A_NON_NEGATIVE_INTEGER"),
                         ({"frame_index": True}, "HIT_FRAME_NOT_A_NON_NEGATIVE_INTEGER"),
                         ({"event_id": None}, "HIT_EVENT_ID_MISSING"),
                         ({"contact_status": "REJECTED"}, "HIT_NOT_AN_ANCHOR:REJECTED"),
                         ({"contact_status": "validated"}, "HIT_NOT_AN_ANCHOR:validated"),
                         ({"side": "left"}, "HIT_SIDE_INVALID")):
        refused(ad.classify_event({**good, **change}, ctx, DOUBLES, T), "EVENT", code)
    refused(ad.classify_event(None, ctx, DOUBLES, T), "EVENT", "HIT_NOT_AN_OBJECT")
    refused(ad.classify_event({**good, "contact_time_s": 9.0}, ctx, DOUBLES, T), "TIMESTAMPS",
            "HIT_TIME_DISAGREES_WITH_TIMELINE")
    refused(ad.classify_event({**good, "frame_index": 500}, ctx, DOUBLES, T), "WINDOW",
            "HIT_FRAME_NOT_IN_THE_RECORDS")
    refused(ad.classify_event(good, ctx, DOUBLES, "production"), "PURPOSE",
            "PURPOSE_NOT_SUPPORTED:production")
    bad = ad.classify_events(frames, [hit()], {**DOUBLES, "fps": 0}, T)
    assert bad["status"] == "INSUFFICIENT_INPUT" and bad["reasons"] == ["INVALID_FPS"]


# ==================================================================== 10. shuttle
def test_10_missing_or_malformed_shuttle():
    C = CONTACT
    refused(one(rally(shuttle=lambda f: False)), "HITTER", "HITTER_UNKNOWN",
            "ATTRIBUTION:" + DA.U_NO_SHUTTLE)
    # with a hitter given but no observed shuttle anywhere in the window: the adapter's own stop
    e = refused(one(rally(shuttle=lambda f: False), ad=adapter(pipeline=FixedHitter())),
                "SHUTTLE", "NO_OBSERVED_SHUTTLE_IN_WINDOW")
    assert e["input_quality"]["observed_shuttle_frames"] == 0
    # malformed rows are counted and left missing: never repaired, never an exception
    bad = rally(shuttle=lambda f: ({"bbox": [float("nan"), 1, 2, 3], "confidence": 0.9}
                                   if C + 6 <= f <= C + 7 else
                                   {"bbox": [1, 2, 3], "confidence": 0.9} if f == C + 8 else
                                   {"bbox": "bad"} if f == C + 9 else True))
    e = one(bad)
    assert e["status"] == A.SOFTWARE_TEST_ONLY
    q = e["input_quality"]
    assert q["shuttle_status_counts"] == {"OBSERVED": 27, "REJECTED_INVALID_BOX": 4}
    assert q["observed_shuttle_frames"] == 27 and q["shuttle_observed_at_contact"] is True
    x = view_of(bad)["built"]["features"]
    rows = [f - (C - 15) for f in range(C + 6, C + 10)]
    block = [IX[n] for n in ("shuttle.present", "shuttle.court_x", "shuttle.court_y")]
    assert (x[rows][:, block] == 0).all()
    assert (x[[r for r in range(31) if r not in rows], IX["shuttle.present"]] == 1).all()
    # an interpolated point is not a measurement: the gap stays a gap in the model's input
    gap = rally(shuttle=lambda f: not (C + 6 <= f <= C + 7))
    v = view_of(gap)
    assert v["shuttle_status_counts"] == {"INTERPOLATED": 2, "OBSERVED": 29}
    assert C + 6 not in v["shuttle"] and C + 7 not in v["shuttle"]
    assert (v["built"]["features"][[21, 22]][:, block] == 0).all()
    assert v["built"]["shuttle_frames"] == 29 == v["observed_shuttle_frames"]


# ==================================================================== 11. the feature contract
def test_11_feature_order_normalisation_and_tensor_shape():
    import torch
    assert FB.FEATURE_COUNT == 104 and len(FB.FEATURE_NAMES) == 104
    assert [len(FB.FEATURE_GROUPS[g]) for g in (
        "pose_shape", "pose_visibility", "player", "joints", "shuttle", "interaction",
        "opponent", "context")] == [34, 17, 12, 16, 11, 7, 4, 3]
    assert A.opponent_columns() == [97, 98, 99, 100]
    assert [FB.FEATURE_NAMES[i] for i in A.opponent_columns()] == list(A.OPPONENT_FEATURES)
    v = view_of(rally())
    x = v["built"]["features"]
    assert x.shape == (31, 104) and str(x.dtype) == "float32" and np.isfinite(x).all()
    assert A.window_problems(v) == []
    assert x[:, IX["context.is_contact_frame"]].tolist() == [0.0] * 15 + [1.0] + [0.0] * 15
    assert np.allclose(x[:, IX["context.relative_position"]], np.arange(-15, 16) / 15.0)
    assert (x[:, IX["player.present"]] == 1).all() and (x[:, 97:101] == 0).all()
    assert (x[:, 34:51] == np.float32(0.9)).all()             # visibility = pose confidence
    # the window the model receives IS the adapter's window, and the normaliser is the model's
    clf = classifier()
    seen = []
    h = clf.net.register_forward_pre_hook(lambda m, inp: seen.append(inp[0].clone()))
    try:
        one(rally())
    finally:
        h.remove()
    assert len(seen) == 1 and tuple(seen[0].shape) == (1, 31, 104)
    assert np.array_equal(seen[0][0].numpy(), x)
    assert tuple(clf.net.norm.mean.shape) == tuple(clf.net.norm.scale.shape) == (104,)
    assert A.feature_contract_problems(clf) == []
    # a classifier that does not match this build's builder is refused, by what differs
    ok = {"payload": clf.payload, "window_mode": "offline", "pre": 15, "post": 15,
          "net": clf.net, "source_dataset": A.SYNTHETIC_SOURCE}
    cases = [({"payload": {**clf.payload, "feature_names": list(reversed(FB.FEATURE_NAMES))}},
              "FEATURE_NAMES_OR_ORDER_MISMATCH"),
             ({"payload": {**clf.payload, "feature_schema": {"schema_version": "other/9"}}},
              "FEATURE_SCHEMA_VERSION_MISMATCH"),
             ({"window_mode": "online"}, "WINDOW_MODE_NOT_OFFLINE"),
             ({"pre": 10}, "WINDOW_LENGTH_MISMATCH"),
             ({"net": types.SimpleNamespace(n_features=100, window=31, norm=clf.net.norm)},
              "MODEL_INPUT_SHAPE_MISMATCH"),
             ({"net": types.SimpleNamespace(n_features=104, window=31, norm=None)},
              "NORMALISER_MISSING_OR_WRONG_SHAPE"),
             ({"source_dataset": "BFMD"}, "NORMALISER_NOT_FITTED")]
    for change, code in cases:
        probs = A.feature_contract_problems(types.SimpleNamespace(**{**ok, **change}))
        assert probs == [code], (change, probs)
    bad = types.SimpleNamespace(**{**ok, "pre": 10, "classify_contact": None})
    e = refused(one(ad=adapter(clf=bad)), "FEATURES", "WINDOW_LENGTH_MISMATCH")
    assert e["gates"]["feature_contract"] == {"ok": False, "reasons": ["WINDOW_LENGTH_MISMATCH"]}
    # the builder's schema is read by NAME: a moved opponent group stops everything
    names, groups, index = FB.FEATURE_NAMES, FB.FEATURE_GROUPS, FB.FEATURE_INDEX
    try:
        FB.FEATURE_GROUPS = {**groups, "opponent": groups["opponent"][:3]}
        assert A.builder_contract_problems() == ["BUILDER_OPPONENT_GROUP_CHANGED"]
        refused(one(), "FEATURES", "BUILDER_OPPONENT_GROUP_CHANGED")
        FB.FEATURE_GROUPS = groups
        FB.FEATURE_INDEX = {**index, "opponent.court_x": 3}
        assert A.builder_contract_problems() == ["BUILDER_OPPONENT_GROUP_CHANGED"]
    finally:
        FB.FEATURE_NAMES, FB.FEATURE_GROUPS, FB.FEATURE_INDEX = names, groups, index
    # how often training masked the opponent group is read from a FITTED normaliser only
    assert A.training_masked_share(clf) is None
    from src.stroke import model as M
    norm = M.FeatureNormaliser(104)
    data = torch.zeros(10, 31, 104)
    data[:7, :, 97] = 1.0
    norm.fit(data)
    fitted = types.SimpleNamespace(net=types.SimpleNamespace(norm=norm))
    assert A.training_masked_share(fitted) == 0.3
    # a window that is not the hitter's own, or not masked, never passes
    broken = {**v, "built": {**v["built"], "pose_frames": 30}}
    assert A.window_problems(broken) == ["POSE_FRAMES_NOT_THE_HITTERS_OWN"]
    y = x.copy()
    y[4, 98] = 0.25
    assert A.window_problems({**v, "built": {**v["built"], "features": y}}) == [
        "OPPONENT_GROUP_NOT_MASKED"]
    y = x.copy()
    y[4, 3] = np.nan
    assert A.window_problems({**v, "built": {**v["built"], "features": y}}) == [
        "NON_FINITE_FEATURES"]
    assert A.window_problems({**v, "built": {**v["built"], "features": x[:30]}}) == [
        "WINDOW_SHAPE_OR_TYPE_MISMATCH"]


# ==================================================================== 12. opponent masking
def test_12_opponent_masking_against_the_original_representation():
    from src.stroke import stroke_inference as SINF
    from src.stroke.court_frame import CourtFrame
    cols = A.opponent_columns()
    other = [i for i in range(FB.FEATURE_COUNT) if i not in cols]
    # two-player records: the unmodified window (one hitter, one opponent) ...
    two = rally(boxes={1: BOXES[1], 3: BOXES[3]})
    _, ctx, court = context(two)
    sized = CourtFrame(court.video_id, court.quad, net=None, width=1280, height=720)
    poses, shuttle, valid = SINF.perception_to_evidence(two)
    U = FB.WindowBuilder(sized, fps=FPS).build(CONTACT, "bottom", poses, shuttle, valid)
    assert U["association"] == "ASSOCIATED"
    U = U["features"]
    assert (U[:, cols[0]] == 1).all() and (U[:, cols[1:]] != 0).all()
    # ... and the single-hitter view of the same records: ONLY the opponent group differs
    V = A.build_hitter_window(ctx, court, DOUBLES, CONTACT, 3, "bottom")["built"]["features"]
    assert np.array_equal(U[:, other], V[:, other]) and (V[:, cols] == 0).all()
    masked = U.copy()
    masked[:, cols] = 0.0
    assert np.array_equal(masked, V)
    # the experiment: the same windows twice; software logic only with untrained weights
    W = np.stack([U, U * np.float32(0.5), V])
    clf = classifier()
    labels = ["synthetic_03", "synthetic_07", "synthetic_03"]
    r = A.compare_opponent_masking(clf, W, labels, ["a", "a", "b"], purpose=T)
    assert r["protocol"] == A.MASKING_PROTOCOL and r["is_doubles_evaluation"] is False
    assert r["evidence_grade"] == "SOFTWARE_TEST_ONLY" and r["windows"] == 3
    assert r["columns_masked"] == cols and r["other_columns_changed"] == 0
    assert r["opponent_present_share_of_frames"] == round(2 / 3, 6)
    assert r["windows_with_opponent_never_present"] == 1
    assert r["training_masked_share_of_frames"] is None
    assert r["decision"] == "OWNER_DECISION_REQUIRED_NO_ACCEPTANCE_VALUE_SET"
    assert 0.0 <= r["prediction_agreement"] <= 1.0
    assert r["predictions_changed"] == sum(c["windows"] for c in r["changes"])
    assert set(r["labelled"]) == {"unmodified", "masked", "by_group"}
    assert r["labelled"]["by_group"]["a"]["windows"] == 2
    # each of the four columns is masked: a value left in any one of them would survive
    for c in cols:
        Xc = V.copy()
        Xc[:, c] = 3.0
        rc = A.compare_opponent_masking(clf, np.stack([Xc]), purpose=T)
        assert rc["mean_abs_top_score_change"] > 0.0, c
    same = A.compare_opponent_masking(clf, np.stack([V, V]), purpose=T)     # already masked
    assert same["prediction_agreement"] == 1.0 and same["mean_abs_top_score_change"] == 0.0
    assert same["changes"] == [] and "labelled" not in same
    # the scoring, on a case worked by hand: per-class F1 = 2tp / (2tp + fp + fn) is
    # 2/4, 4/5 and 0/1 for the three classes that have labels; the other nine are not scored
    s = A._scores(np.array([0, 0, 1, 1, 2]), np.array([0, 1, 1, 1, 0]), 12)
    assert s == {"accuracy": 0.6, "macro_f1": round((0.5 + 0.8 + 0.0) / 3, 6),
                 "classes_scored": 3}
    for bad in (W[:, :30], W[0], np.zeros((0, 31, 104), np.float32),
                np.full((1, 31, 104), np.nan, np.float32)):
        try:
            A.compare_opponent_masking(clf, bad, purpose=T)
            raise AssertionError("accepted windows of shape %r" % (bad.shape,))
        except ValueError:
            pass
    # trained weights: blocked by the records, and the model never runs
    claimed = classifier("BFMD", fitted=True)
    ran = []
    h = claimed.net.register_forward_pre_hook(lambda m, inp: ran.append(1))
    try:
        for purpose in (A.PURPOSE_INFERENCE, T):
            try:
                A.compare_opponent_masking(claimed, W, purpose=purpose)
                raise AssertionError("ran trained weights for %s" % purpose)
            except A.ModelUseBlocked:
                pass
        try:
            A.compare_opponent_masking(clf, W, purpose=A.PURPOSE_INFERENCE)
            raise AssertionError("synthetic weights accepted as a model")
        except A.ModelUseBlocked:
            pass
    finally:
        h.remove()
    assert ran == []
    st = A.compatibility_experiment_status()
    assert st["status"] == "BLOCKED" and st["metrics"] is None
    assert st["is_doubles_evaluation"] is False
    assert st["blockers"] == A.checkpoint_permission()["reasons"] + [
        "NO_LABELLED_SINGLES_DATA_AUTHORISED_FOR_THIS_EXPERIMENT"]
    auth = {"use": A.MASKING_PROTOCOL, "dataset": "x", "partitions": ["val"],
            "match_format": "SINGLES", "owner_approval_reference": "synthetic-test-reference"}
    assert A.data_authorisation_problems(auth) == []
    for change, code in (({"use": "training"}, "DATA_AUTHORISATION_NOT_FOR_" +
                          A.MASKING_PROTOCOL),
                         ({"partitions": ["val", "test"]},
                          "DATA_AUTHORISATION_NAMES_AN_UNREAD_TEST_PARTITION"),
                         ({"partitions": ["unseen_video_test"]},
                          "DATA_AUTHORISATION_NAMES_AN_UNREAD_TEST_PARTITION"),
                         ({"partitions": []}, "DATA_AUTHORISATION_WITHOUT_DATASET_OR_PARTITIONS"),
                         ({"dataset": None}, "DATA_AUTHORISATION_WITHOUT_DATASET_OR_PARTITIONS"),
                         ({"match_format": "DOUBLES"}, "DATA_AUTHORISATION_NOT_SINGLES"),
                         ({"owner_approval_reference": " "},
                          "DATA_AUTHORISATION_WITHOUT_OWNER_DECISION")):
        assert A.data_authorisation_problems({**auth, **change}) == [code], change
    # even a complete data record leaves the checkpoint's own permission in the way
    assert A.compatibility_experiment_status(data_authorisation=auth)["blockers"] == \
        A.checkpoint_permission()["reasons"]


# ==================================================================== 13. permission gates
def test_13_refusal_without_model_permission_or_masking_validation():
    m = _manifest()
    sha = m["currently_served_checkpoint"]["sha256"]
    licence = ["CHECKPOINT_LICENCE_UNRESOLVED"] if m.get("license_status") == "UNRESOLVED" \
        else ["CHECKPOINT_LICENCE_STATUS_NOT_RECOGNISED:%s" % m.get("license_status")]
    perm = A.checkpoint_permission()
    assert perm["permitted"] is False and perm["reasons"] == licence
    assert perm["licence_status"] == m.get("license_status")
    # no classifier at all: every evidence check passes, and it is still refused
    e = refused(one(clf=None), "MODEL_PERMISSION", "NO_CLASSIFIER_PROVIDED",
                "OPPONENT_MASKING_NOT_VALIDATED")
    assert e["hitter"]["track_id"] == 3 and e["input_quality"]["measured_pose_frames"] == 31
    # weights that claim the trained source: refused on the manifest's record, never run
    claimed = classifier("BFMD", fitted=True)
    ran = []
    h = claimed.net.register_forward_pre_hook(lambda mod, inp: ran.append(1))
    try:
        e = refused(one(clf=claimed, purpose=A.PURPOSE_INFERENCE), "MODEL_PERMISSION",
                    *licence, "OPPONENT_MASKING_NOT_VALIDATED")
        assert e["gates"]["model_permission"]["weights"] == "TRAINED:BFMD"
        assert e["gates"]["model_permission"]["served_checkpoint_sha256"] == sha
        refused(one(clf=claimed), "MODEL_PERMISSION", *licence,
                "SYNTHETIC_TEST_REQUIRES_SYNTHETIC_WEIGHTS")
        # a complete masking record does not unlock the weights
        record = {"schema": A.MASKING_VALIDATION_SCHEMA, "protocol": A.MASKING_PROTOCOL,
                  "checkpoint_sha256": sha, "evaluated_on": "AUTHORISED_LABELLED_SINGLES",
                  "is_doubles_evaluation": False, "decision": "MASKING_ACCEPTED_BY_OWNER",
                  "owner_approval_reference": "synthetic-test-reference"}
        assert A.masking_validation_problems(record, sha) == []
        e = refused(one(clf=claimed, purpose=A.PURPOSE_INFERENCE,
                        config={"opponent_masking_validation": record}), "MODEL_PERMISSION",
                    *licence)
        assert e["gates"]["opponent_representation"]["allowed"] is True
        assert "OPPONENT_MASKING_NOT_VALIDATED" not in e["exclusion_reasons"]
        # another licence value is not a permission either: nothing is recognised as permitting
        with tempfile.TemporaryDirectory() as d:
            for value in ("RESOLVED", "PERMITTED", None, 1):
                p = _temp_manifest(d, license_status=value,
                                   currently_served_checkpoint={"sha256": sha})
                assert A.checkpoint_permission(p) == {
                    "permitted": False, "licence_status": value, "redistribution_status": None,
                    "reasons": ["CHECKPOINT_LICENCE_STATUS_NOT_RECOGNISED:%s" % value]}
                refused(one(clf=claimed, purpose=A.PURPOSE_INFERENCE, manifest_path=p),
                        "MODEL_PERMISSION", "CHECKPOINT_LICENCE_STATUS_NOT_RECOGNISED:%s" % value)
            assert A.checkpoint_permission(os.path.join(d, "absent.json"))["reasons"] == [
                "MODEL_MANIFEST_UNREADABLE"]
    finally:
        h.remove()
    assert ran == [], "weights claiming a trained source were run"
    refused(one(purpose=A.PURPOSE_INFERENCE), "MODEL_PERMISSION",
            "SYNTHETIC_WEIGHTS_ARE_NOT_A_TRAINED_MODEL", "OPPONENT_MASKING_NOT_VALIDATED")
    # the masking record: each missing statement is named
    for change, code in (({"schema": "x"}, "MASKING_VALIDATION_NOT_A_" +
                          A.MASKING_VALIDATION_SCHEMA),
                         ({"protocol": "other/1"}, "MASKING_VALIDATION_PROTOCOL_MISMATCH"),
                         ({"checkpoint_sha256": "0" * 64},
                          "MASKING_VALIDATION_FOR_ANOTHER_CHECKPOINT"),
                         ({"evaluated_on": "DOUBLES"},
                          "MASKING_VALIDATION_DATA_NOT_AUTHORISED_SINGLES"),
                         ({"is_doubles_evaluation": True},
                          "MASKING_VALIDATION_MUST_NOT_CLAIM_A_DOUBLES_EVALUATION"),
                         ({"decision": "LOOKS_FINE"}, "MASKING_VALIDATION_WITHOUT_OWNER_DECISION"),
                         ({"owner_approval_reference": ""},
                          "MASKING_VALIDATION_WITHOUT_OWNER_DECISION")):
        assert A.masking_validation_problems({**record, **change}, sha) == [code], change
    assert A.masking_validation_problems(None, sha) == ["OPPONENT_MASKING_NOT_VALIDATED"]
    assert A.masking_validation_problems(record, None) == [
        "MASKING_VALIDATION_FOR_ANOTHER_CHECKPOINT"]
    # the served checkpoint is identified by hashing its bytes, and is never loaded here
    ident = A.checkpoint_identity()
    path = os.path.join(ROOT, m["currently_served_checkpoint"]["path"].replace("\\", "/"))
    assert ident["present"] == os.path.isfile(path) and ident["manifest_sha256"] == sha
    if ident["present"]:
        assert ident["sha256"] == _sha(path) and ident["bytes"] == os.path.getsize(path)
        assert ident["matches_manifest"] == (_sha(path) == sha)
    from src.stroke import stroke_inference as SINF
    real_load = SINF.StrokeClassifier.load
    real_perm = A.checkpoint_permission

    def never(*a, **k):
        raise AssertionError("the checkpoint was opened as a model")
    SINF.StrokeClassifier.load = never
    try:
        try:
            A.load_served_classifier()
            raise AssertionError("the served checkpoint was loaded")
        except A.ModelUseBlocked as exc:
            assert licence[0] in str(exc)
        # SIMULATED permission (no such record exists): a file that is not the manifest's is
        # still refused before it is opened
        A.checkpoint_permission = lambda path=None: {"permitted": True, "reasons": [],
                                                     "licence_status": "SIMULATED_IN_A_TEST"}
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "w.bin"), "wb").write(b"not the checkpoint")
            p = _temp_manifest(d, currently_served_checkpoint={"path": "w.bin", "sha256": sha})
            assert A.checkpoint_identity(p)["matches_manifest"] is False
            try:
                A.load_served_classifier(p)
                raise AssertionError("a file that is not the manifest's was loaded")
            except A.ModelUseBlocked as exc:
                assert "not the manifest's file" in str(exc)
            p = _temp_manifest(d, currently_served_checkpoint={
                "path": "w.bin", "sha256": hashlib.sha256(b"not the checkpoint").hexdigest()})
            assert A.checkpoint_identity(p)["matches_manifest"] is True
            assert A.checkpoint_identity(_temp_manifest(d, currently_served_checkpoint={
                "path": "gone.bin", "sha256": sha}))["present"] is False
        # what the result looks like AFTER both gates, under that simulated permission:
        # a source-taxonomy label, unvalidated, never a production class
        cfg = {"opponent_masking_validation": record}
        e = one(clf=claimed, purpose=A.PURPOSE_INFERENCE, config=cfg)
        assert e["status"] == A.PREDICTED_UNVALIDATED and e["rejection_stage"] is None
        assert e["stroke"]["label"] in _Tax.labels and e["software_test_output"] is None
        assert e["stroke"]["confidence_type"] == "uncalibrated"
        assert e["stroke"]["taxonomy"] == "source_specific:BFMD"
        assert e["validated"] is False and e["production_taxonomy_label"] is None
        assert e["exclusion_reasons"] == [
            "SINGLES_TRAINED_MODEL_ON_A_DOUBLES_INPUT_NEVER_EVALUATED"]
        # a low score stays low: the label is withheld, the score is kept
        low = one(clf=classifier("BFMD", threshold=0.999, fitted=True),
                  purpose=A.PURPOSE_INFERENCE, config=cfg)
        assert low["status"] == A.ABSTAINED and low["stroke"]["label"] is None
        assert low["stroke"]["confidence"] == e["stroke"]["confidence"]
        # trained weights are never run for a software test, permitted or not
        refused(one(clf=claimed, config=cfg), "MODEL_PERMISSION",
                "SYNTHETIC_TEST_REQUIRES_SYNTHETIC_WEIGHTS")
        # without the masking record the event is rejected even then
        refused(one(clf=claimed, purpose=A.PURPOSE_INFERENCE), "OPPONENT_REPRESENTATION",
                "OPPONENT_MASKING_NOT_VALIDATED")
    finally:
        SINF.StrokeClassifier.load = real_load
        A.checkpoint_permission = real_perm
    assert A.checkpoint_permission()["permitted"] is False


# ==================================================================== 14. nothing is enabled
PROTECTED = ("src/stroke/feature_builder.py", "src/stroke/court_frame.py",
             "src/stroke/stroke_inference.py", "src/stroke/model.py",
             "src/contact_events/doubles_attribution.py",
             "src/contact_events/player_evidence.py", "src/stroke_doubles/pipeline.py",
             "streamlit_app/services/contact_stroke_service.py", "src/unified_pipeline.py",
             "config/doubles_stroke_classification.json", "config/stroke_classification.json",
             "config/four_player_stroke_adapter.json",
             "config/stroke_taxonomy.production.json", "config/unified_pipeline.yaml",
             "production_model_manifest.json")
# (the BST adapter's own config is deliberately not named here: its isolation test treats any
# file that names it as a user of BST, and this adapter has nothing to do with BST)


def _state():
    from src.contact_events import rollout as RO
    files = list(PROTECTED) + [_manifest()["currently_served_checkpoint"]["path"].replace(
        "\\", "/")]
    return {"hashes": {p: _sha(os.path.join(ROOT, p)) for p in files},
            "rollout": RO.state()}


def test_14_importing_and_running_enables_nothing():
    before = _state()
    root = os.path.normcase(os.path.abspath(ROOT))
    tmp = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
    seen, armed = [], [True]

    def hook(event, args):
        if not armed[0]:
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
                       "shutil.move", "shutil.copyfile", "socket.connect") and args:
            path, writing = (args[0] if event != "socket.connect" else root), True
        if writing and isinstance(path, (str, os.PathLike)):
            full = os.path.normcase(os.path.abspath(os.fspath(path)))
            if full.startswith(root) and not full.startswith(tmp):
                seen.append((event, full))
    sys.addaudithook(hook)
    try:
        ok = one()
        none = one(clf=None)
        A.FourPlayerStrokeAdapter().classify_events(rally(), [hit()], DOUBLES, T)
        health = A.FourPlayerStrokeAdapter().health_check()
        A.compatibility_experiment_status()
        A.compare_opponent_masking(classifier(), np.stack([view_of(rally())["built"][
            "features"]]), purpose=T)
    finally:
        armed[0] = False                     # an audit hook cannot be removed; it is disarmed
    assert seen == [], seen[:5]
    assert _state() == before, "a protected file or a rollout flag changed"
    assert health["enabled"] is False and health["status"] == "NOT_OPERATIONAL"
    assert health["checkpoint_permission"]["permitted"] is False
    assert health["gates"]["model_permission"]["permitted"] is False
    assert health["gates"]["opponent_representation"]["allowed"] is False
    # importing the module loads no model framework and no dashboard code
    code = ("import sys; sys.path.insert(0, %r); "
            "import src.stroke_doubles.four_player_stroke_adapter as A; "
            "print(sorted(m for m in ('torch', 'streamlit', 'cv2') if m in sys.modules))" % ROOT)
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True,
                       text=True, cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 0 and r.stdout.strip() == "[]", (r.stdout, r.stderr[-400:])
    # no player name or identity string from the records reaches a result
    text = json.dumps([ok, none], allow_nan=False)
    assert NAME not in text and "player_01" not in text and "stable_player_id" not in text
    # nothing outside the package and this test reaches the adapter; the regression runner's
    # list names the TEST file, which is not a use of the module
    uses = re.compile(r"\bfour_player_stroke_adapter\b")
    assert uses.search("from src.stroke_doubles import four_player_stroke_adapter as A")
    assert not uses.search('NEW = ["tests/test_four_player_stroke_adapter.py"]')
    own = {os.path.normpath("config/four_player_stroke_adapter.json")}     # its own switch
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "config", "tests"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "stroke_doubles")]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if f.endswith((".py", ".yaml", ".yml", ".json")) and rel not in own and \
                        rel != os.path.normpath("tests/test_four_player_stroke_adapter.py") and \
                        uses.search(open(os.path.join(dp, f), encoding="utf-8",
                                         errors="ignore").read()):
                    hits.append(rel)
    for f in ("pipeline.py", "run_dashboard.py", "run_coach_dashboard.py"):
        p = os.path.join(ROOT, f)
        if os.path.isfile(p) and uses.search(open(p, encoding="utf-8", errors="ignore").read()):
            hits.append(f)
    assert hits == [], hits
    # no network, training or process code in the module, and no weights beside it
    pkg = os.path.dirname(os.path.abspath(A.__file__))
    banned = re.compile(r"\b(tensorflow|keras|requests|urllib|http\.client|socket|gdown|"
                        r"torch\.hub|subprocess|\.backward\(|optim\.|\.fit\(|\.train\(\)|"
                        r"torch\.save|state_dict)")
    m = banned.search(open(os.path.join(pkg, "four_player_stroke_adapter.py"),
                           encoding="utf-8").read())
    assert m is None, m.group(0)
    assert not [f for f in os.listdir(pkg) if f.endswith((".pt", ".pth", ".h5", ".ckpt",
                                                          ".bin", ".onnx", ".safetensors"))]


# ==================================================================== 15. the result record
def test_15_results_are_structured_and_serialisable():
    C = CONTACT
    results = [one(), one(clf=None), one(rally(valid=lambda f: False)),
               one(rally(hitter=None, shuttle_at=(640.0, 430.0))),
               one(rally(pose=lambda tid, f: not (tid == 3 and f == C))),
               one(video={**DOUBLES, "fps": 25.0}),
               one(rally(shot=lambda f: 0 if f < 40 else 1)),
               one(rally(shuttle=lambda f: False), ad=adapter(pipeline=FixedHitter())),
               A.FourPlayerStrokeAdapter(classifier=classifier()).classify_event(
                   hit(), None, DOUBLES, T)]
    keys = set(results[0])
    for e in results:
        assert set(e) == keys, set(e) ^ keys
        assert e["schema"] == A.RESULT_SCHEMA and e["version"] == A.VERSION
        assert e["status"] in A.STATUSES
        assert e["rejection_stage"] is None or e["rejection_stage"] in A.STAGES
        assert (e["status"] == A.REJECTED) == (e["rejection_stage"] is not None)
        assert e["validated"] is False and e["contact_validated"] is False
        assert e["production_taxonomy_label"] is None
        assert e["stroke"]["label"] is None                    # no trained weights were run
        if e["status"] != A.SOFTWARE_TEST_ONLY:
            assert e["software_test_output"] is None
        if e["status"] == A.REJECTED:
            assert e["exclusion_reasons"], e
        h = e["hitter"]
        assert h["hitter_id"] == "unknown" or re.fullmatch(r"track:\d+", h["hitter_id"])
        assert (h["hitter_id"] == "unknown") == (h["attribution_confidence"] is None)
        assert json.loads(json.dumps(e, allow_nan=False)) == e
    assert {e["status"] for e in results} == {A.SOFTWARE_TEST_ONLY, A.REJECTED, A.DISABLED}
    # a whole video: every anchor once, duplicates set aside by the existing policy
    res = adapter().classify_events(rally(), [hit(), hit(), hit(C + 2), {"frame": "x"}],
                                    DOUBLES, T)
    assert [e["frame_index"] for e in res["events"]] == [C] and len(res["skipped"]) == 3
    assert res["counts"] == {A.SOFTWARE_TEST_ONLY: 1} and res["label"] == "UNVERIFIED"
    mixed = adapter().classify_events(rally(n=120), [hit(C), hit(100)], DOUBLES, T)
    assert mixed["counts"] == {"REJECTED:HITTER": 1, A.SOFTWARE_TEST_ONLY: 1}


# ==================================================================== 16. no shared state
def test_16_deterministic_and_no_state_between_videos():
    a, b = rally(), rally(hitter=4, shuttle_at=(790.0, 465.0))
    ad = adapter()
    first = [ad.classify_events(v, [hit()], DOUBLES, T) for v in (a, b, a)]
    again = [adapter().classify_events(v, [hit()], DOUBLES, T) for v in (b, a)]
    assert first[0] == first[2] == again[1] and first[1] == again[0]
    assert [r["events"][0]["hitter"]["track_id"] for r in first] == [3, 4, 3]
    assert first[0]["events"][0]["software_test_output"] != \
        first[1]["events"][0]["software_test_output"]
    assert json.dumps(first[0], sort_keys=True) == json.dumps(again[1], sort_keys=True)


def test_18_the_ablation_feeds_its_own_predictions_to_the_preregistered_analysis():
    # (2026-10-26) synthetic, untrained weights only: the wiring, not a result
    from src.eval import ablation_analysis as AA
    from src.stroke import feature_builder as FB
    clf = classifier()
    rng = np.random.default_rng(3)
    W = rng.normal(size=(90, clf.net.window, FB.FEATURE_COUNT)).astype(np.float32)
    W[::2, :, A.opponent_columns()[0]] = 1.0                 # opponent present in half the windows
    labels = ["synthetic_03"] * 90
    groups = ["m1"] * 30 + ["m2"] * 30 + ["m3"] * 30
    ids = ["e%03d" % i for i in range(90)]
    st = {"min_matches": 3, "min_events_per_reported_class": 30, "max_macro_f1_degradation": 0.05,
          "max_per_class_f1_loss": 0.10, "bootstrap_replicates": 200, "seed": 1,
          "low_support_policy": "BLOCK"}
    r = A.compare_opponent_masking(clf, W, labels, groups, purpose=A.PURPOSE_TEST,
                                   event_ids=ids, declared_classes=["synthetic_03"],
                                   analysis_settings=st)
    pre = r["preregistered_analysis"]
    names = [clf.taxonomy.label(i) for i in range(len(clf.taxonomy))]
    assert pre["version"] == AA.VERSION and pre["class_order"] == names
    assert pre["status"] in (AA.MEETS, AA.FAILS, AA.INCONCLUSIVE), pre.get("reasons")
    assert pre["point_estimates"]["predictions_changed"] == r["predictions_changed"]
    assert pre["sample"] == {"events": 90, "matches": 3,
                             "events_per_match": {"m1": 30, "m2": 30, "m3": 30},
                             "support_per_class": {n: (90 if n == "synthetic_03" else 0)
                                                   for n in names}}
    # partial inputs are refused, never analysed partly
    for kw in ({"event_ids": ids}, {"event_ids": ids, "declared_classes": ["synthetic_03"]},
               {"analysis_settings": st}):
        try:
            A.compare_opponent_masking(clf, W, labels, groups, purpose=A.PURPOSE_TEST, **kw)
            raise AssertionError("a partial analysis ran: %s" % sorted(kw))
        except ValueError:
            pass
    plain = A.compare_opponent_masking(clf, W, labels, groups, purpose=A.PURPOSE_TEST)
    assert "preregistered_analysis" not in plain
    assert {k: v for k, v in r.items() if k != "preregistered_analysis"} == plain


class _RunsCodeWhenUnpickled:
    """A payload object whose unpickling would write a marker file: the safe loader must refuse
    it without running it."""

    def __init__(self, marker):
        self.marker = marker

    def __reduce__(self):
        return (open, (self.marker, "w"))


def _synthetic_payload(**over):
    import torch
    from src.stroke import model as M
    labels = sorted(["clear", "drop", "smash"])
    net = M.build_model("tcn", len(labels), FB.DEFAULT_PRE + FB.DEFAULT_POST + 1,
                        FB.FEATURE_COUNT, "BFMD", FB.MODE_OFFLINE, 16, 0.1)
    p = {"architecture": "tcn", "model_version": "stroke_temporal_model/1", "dropout": 0.1,
         "hidden": 16, "n_classes": len(labels), "source_dataset": "BFMD",
         "window_mode": FB.MODE_OFFLINE, "window_frames": FB.DEFAULT_PRE + FB.DEFAULT_POST + 1,
         "features_per_frame": FB.FEATURE_COUNT, "feature_names": list(FB.FEATURE_NAMES),
         "feature_schema": {"schema_version": FB.SCHEMA_VERSION, "window_mode": FB.MODE_OFFLINE,
                            "pre_frames": FB.DEFAULT_PRE, "post_frames": FB.DEFAULT_POST,
                            "window_length_frames": FB.DEFAULT_PRE + FB.DEFAULT_POST + 1,
                            "feature_names": list(FB.FEATURE_NAMES)},
         "taxonomy": {"source_dataset": "BFMD",
                      "classes": [{"class_index": i, "source_label": l, "count": 10}
                                  for i, l in enumerate(labels)]},
         "state_dict": {k: v.clone() for k, v in net.state_dict().items()}}
    p.update(over)
    return p


def _save(d, name, payload):
    import torch
    path = os.path.join(d, name)
    torch.save(payload, path)
    return path, hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_17_checkpoint_loading_is_hash_first_safe_and_structurally_validated():
    # (2026-10-26) the served classifier's own loader uses torch.load(weights_only=False); the
    # adapter's path reads the bytes once, checks the trusted sha256 on THOSE bytes, and only
    # then deserialises them with weights_only=True, validating every name and shape
    import torch
    # the safe loader only LOADS: no training, saving, network or process code, and no
    # unrestricted deserialisation anywhere in its code (its docstring may name the unsafe call)
    text = open(SCK.__file__, encoding="utf-8").read()
    code = text.split('"""', 2)[2]
    banned = re.compile(r"\b(tensorflow|keras|requests|urllib|http\.client|socket|gdown|"
                        r"torch\.hub|subprocess|\.backward\(|optim\.|\.fit\(|\.train\(\)|"
                        r"torch\.save)|weights_only\s*=\s*False")
    m = banned.search(code)
    assert m is None, m.group(0)
    assert code.count("torch.load(") == 1 and "weights_only=True" in code
    with tempfile.TemporaryDirectory() as d:
        good, good_sha = _save(d, "good.pt", _synthetic_payload())
        clf = SCK.load_verified_classifier(good, good_sha)
        assert clf.net.n_features == FB.FEATURE_COUNT and len(clf.taxonomy) == 3
        assert A.feature_contract_problems(clf) == [] or \
            A.feature_contract_problems(clf) == ["NORMALISER_NOT_FITTED"]
        # a hash mismatch is refused BEFORE anything is deserialised
        calls, real_load = [], torch.load
        torch.load = lambda *a, **k: calls.append(1) or real_load(*a, **k)
        try:
            for bad_sha, code in (("0" * 64, "CHECKPOINT_SHA256_MISMATCH"),
                                  (good_sha.upper(), "CHECKPOINT_SHA256_MISMATCH"),
                                  (None, "NO_TRUSTED_SHA256"), ("abc", "NO_TRUSTED_SHA256"),
                                  (good_sha + "0", "NO_TRUSTED_SHA256")):
                try:
                    SCK.load_verified_classifier(good, bad_sha)
                    raise AssertionError("accepted %r" % bad_sha)
                except SCK.CheckpointRejected as exc:
                    assert str(exc) == code, (bad_sha, str(exc))
            assert calls == [], "a checkpoint was deserialised before its hash was trusted"
        finally:
            torch.load = real_load

        def rejected(payload_or_bytes, *codes):
            if isinstance(payload_or_bytes, bytes):
                p = os.path.join(d, "raw.pt")
                open(p, "wb").write(payload_or_bytes)
                sha = hashlib.sha256(payload_or_bytes).hexdigest()
            else:
                p, sha = _save(d, "case.pt", payload_or_bytes)
            try:
                SCK.load_verified_classifier(p, sha)
            except SCK.CheckpointRejected as exc:
                assert any(c in str(exc) for c in codes), (codes, str(exc))
                return
            raise AssertionError("accepted a checkpoint that should fail %s" % (codes,))

        rejected(b"not a checkpoint at all", "SAFE_LOAD_REFUSED")
        sd = _synthetic_payload()["state_dict"]
        rejected(_synthetic_payload(state_dict={**sd, "extra.weight": torch.zeros(2)}),
                 "UNEXPECTED_TENSOR:extra.weight")
        first = sorted(sd)[0]
        rejected(_synthetic_payload(state_dict={k: v for k, v in sd.items() if k != first}),
                 "MISSING_TENSOR:%s" % first)
        rejected(_synthetic_payload(state_dict={**sd, first: torch.zeros(1, 1)}),
                 "TENSOR_SHAPE_MISMATCH:%s" % first)
        rejected(_synthetic_payload(state_dict={k: v.tolist() for k, v in sd.items()}),
                 "STATE_DICT_NOT_TENSORS")
        rejected(_synthetic_payload(architecture="lstm"), "ARCHITECTURE_NOT_TCN")
        rejected(_synthetic_payload(feature_names=list(reversed(FB.FEATURE_NAMES))),
                 "FEATURE_NAMES_OR_ORDER_MISMATCH")
        rejected(_synthetic_payload(window_frames=21), "INPUT_SHAPE_MISMATCH")
        rejected(_synthetic_payload(n_classes=5), "CLASS_COUNT_INCONSISTENT")
        rejected(_synthetic_payload(window_mode="online"), "WINDOW_MODE_NOT_OFFLINE")
        no_tax = _synthetic_payload()
        no_tax.pop("taxonomy")
        rejected(no_tax, "MISSING_KEY:taxonomy")
        # a serialised Python object is refused, and its code never runs
        marker = os.path.join(d, "code_ran.txt")
        rejected(_synthetic_payload(note=_RunsCodeWhenUnpickled(marker)), "SAFE_LOAD_REFUSED")
        assert not os.path.exists(marker), "unpickling executed code"
    # the served checkpoint: refused by the permission gate before a byte of it is read
    ckpt = os.path.normcase(os.path.abspath(os.path.join(
        ROOT, A.read_manifest()["currently_served_checkpoint"]["path"])))
    opened, armed = [], [True]

    def hook(event, args):
        if armed[0] and event == "open" and args and isinstance(args[0], (str, os.PathLike)) \
                and os.path.normcase(os.path.abspath(os.fspath(args[0]))) == ckpt:
            opened.append(event)
    sys.addaudithook(hook)
    try:
        try:
            A.load_served_classifier()
            raise AssertionError("the served checkpoint loaded without permission")
        except A.ModelUseBlocked as exc:
            assert "CHECKPOINT_LICENCE_UNRESOLVED" in str(exc), exc
    finally:
        armed[0] = False
    assert opened == [], "the checkpoint was opened although its use is not permitted"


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
