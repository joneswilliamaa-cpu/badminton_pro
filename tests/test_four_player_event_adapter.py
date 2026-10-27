"""
Four-player hit events and the shared stroke-classifier interface - src/stroke_doubles/
{external_sources, hit_event_adapter, shared_interface}.

    python tests/test_four_player_event_adapter.py      (or pytest)

Synthetic only: invented four-player rallies in memory, invented hit-detection rows in the
source's (kwyoke/Badminton-hit-detection) prediction form, invented Drone_BD per-frame rows in
its CSV column form. No dataset, video or checkpoint is read or fetched; no model runs. These
tests prove the adapters convert, reject and refuse correctly - never that anything is accurate.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import doubles_attribution as DA                 # noqa: E402
from src.stroke_doubles import contract as K                              # noqa: E402
from src.stroke_doubles import external_sources as ES                     # noqa: E402
from src.stroke_doubles import hit_event_adapter as HA                    # noqa: E402
from src.stroke_doubles import pipeline as P                              # noqa: E402
from src.stroke_doubles import shared_interface as SI                     # noqa: E402

_PASSED, _FAILED = [], []
GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
FPS = 30.0
DOUBLES = {"fps": FPS, "width": 1280, "height": 720, "match_format": "DOUBLES"}
SINGLES = {**DOUBLES, "match_format": "SINGLES"}
UNKNOWN = {**DOUBLES, "match_format": "UNKNOWN_FORMAT"}
NAME = "Jane Q Player-Match-Final"
BOXES = {1: (500, 250, 560, 400), 2: (700, 250, 760, 400),       # FAR half (top)
         3: (400, 450, 480, 640), 4: (800, 450, 880, 640)}       # NEAR half (bottom)
CONTACT = 48
T = "synthetic_test"


# ==================================================================== fixtures
def _hom(quad):
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    from src.stroke.court_frame import _homography
    return _homography(quad, [[0.0, 0.0], [COURT_WIDTH_M, 0.0],
                              [COURT_WIDTH_M, COURT_LENGTH_M], [0.0, COURT_LENGTH_M]]).tolist()


def _player(tid, box, wrist=None, prov="detected", pose=True):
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
            "pose": {"status": "HIGH", "keypoints": kps} if pose else
            {"status": "MISSING", "keypoints": []}}


def _rec(f, players, shuttle=None, shot=0, valid=True):
    return {"frame_index": f, "timestamp_seconds": f / FPS, "video_id": NAME,
            "shot": {"shot_id": shot, "is_boundary": False, "is_dissolve": False},
            "court": ({"valid": True, "homography_image_to_court": _hom(GOOD)} if valid
                      else {"valid": False, "homography_image_to_court": None}),
            "players": players, "rackets": [],
            "shuttle": ({"bbox": [shuttle[0] - 3, shuttle[1] - 3, shuttle[0] + 3,
                                  shuttle[1] + 3], "confidence": 0.9} if shuttle else None)}


def _swing(f, contact, at):
    if contact - 3 <= f <= contact + 2:
        return (at[0] + 4 * (f - contact), at[1] - 3 * (f - contact))
    return None


def rally(n=90, hitter=3, contact=CONTACT, shuttle_at=(510.0, 465.0), boxes=None,
          shuttle=lambda f: True, valid=lambda f: True, shot=lambda f: 0, wrist_of=None,
          present=lambda tid, f: True, pose=lambda tid, f: True, prov=lambda tid, f: "detected"):
    boxes = dict(boxes or BOXES)
    out = []
    for f in range(n):
        ps = []
        for tid, box in boxes.items():
            if not present(tid, f):
                continue
            wr = _swing(f, contact, (shuttle_at[0] - 5, shuttle_at[1] + 5)) \
                if tid == hitter else None
            if wrist_of is not None:
                wr = wrist_of(tid, f) or wr
            ps.append(_player(tid, box, wrist=wr, prov=prov(tid, f), pose=pose(tid, f)))
        sh = (shuttle_at[0] + (f - contact), shuttle_at[1]) if shuttle(f) else None
        out.append(_rec(f, ps, shuttle=sh, shot=shot(f), valid=valid(f)))
    return out


def on(**kw):
    return P.DoublesStrokePipeline({**P.DEFAULTS, "enabled": True, "config_problems": [],
                                    **kw}, backend=None)


def pred(frame=CONTACT, label="hit_near", score=0.97, **extra):
    return {"frame": frame, "label": label, "score": score, **extra}


def adapt(rows, frames=None, video=DOUBLES, **kw):
    return HA.adapt(rows, frames if frames is not None else rally(), video, purpose=T,
                    pipeline=kw.pop("pipeline", on()), **kw)


def one(rows, frames=None, video=DOUBLES, **kw):
    res = adapt(rows, frames, video, **kw)
    assert res["status"] == "OK", res
    assert len(res["events"]) == 1, res
    return res["events"][0]


def drone_row(f, boxes=None, shuttle=None):
    row = {"frame": f}
    for k, b in enumerate(boxes if boxes is not None else
                          [(100, 100, 140, 200), (300, 100, 340, 200),
                           (100, 500, 140, 600), (300, 500, 340, 600)], start=1):
        if b is None:
            continue
        row.update({"p%dx_output0" % k: b[0], "p%dy_output0" % k: b[1],
                    "p%dx_output2" % k: b[2], "p%dy_output2" % k: b[3]})
    row["shuttle_x"], row["shuttle_y"] = (shuttle if shuttle else ("", ""))
    return row


# ==================================================================== 1. four-player parsing
def test_01_four_player_parsing():
    d = ES.parse_drone_bd_rows([drone_row(0), drone_row(1)], 1920, 1080)
    assert d["problems"] == {} and len(d["frames"]) == 2
    fr = d["frames"][0]
    assert fr["four_boxes"] is True
    assert [p["dataset_slot"] for p in fr["players"]] == ["P1", "P2", "P3", "P4"]
    assert all(p["track_id"] is None and p["provenance"] == "annotated" for p in fr["players"])
    assert "NOT stated" in d["slot_semantics"]
    # the adapter reports every player at the hit, each with its own track id
    ev = one([pred()])
    at = ev["players_at_hit"]
    assert at["count"] == 4 and at["four_players_present"] and not at["over_capacity"]
    assert [p["track_id"] for p in at["players"]] == [1, 2, 3, 4]
    assert all(p["bbox"] and p["provenance"] == "detected" for p in at["players"])
    assert at["duplicate_track_ids"] == []


# ==================================================================== 2. invalid boxes
def test_02_invalid_or_missing_boxes_are_rejected_not_repaired():
    rows = [drone_row(0, boxes=[(-5, 100, 40, 200),              # outside the frame
                                (float("nan"), 100, 340, 200),   # non-finite corner
                                None,                            # columns absent
                                (300, 500, 290, 600)])]          # x2 < x1
    d = ES.parse_drone_bd_rows(rows, 1920, 1080)
    assert d["frames"][0]["players"] == [] and d["frames"][0]["four_boxes"] is False
    assert d["problems"] == {"BOX_OUTSIDE_FRAME": 1, "BOX_MISSING": 2, "BOX_NOT_POSITIVE": 1}
    ok = ES.parse_drone_bd_rows([drone_row(0, boxes=[(0, 0, 1920, 1080), None, None, None])],
                                1920, 1080)
    assert ok["frames"][0]["players"][0]["bbox"] == [0.0, 0.0, 1920.0, 1080.0]  # edge is inside


# ==================================================================== 3. coordinates and frames
def test_03_frame_and_time_conversion():
    ev = one([pred(frame=18)], frame_offset=30)
    assert ev["event"]["frame_index"] == 48 and ev["source_prediction"]["source_frame"] == 18
    assert ev["event"]["timestamp_ms"] == 1600
    res = adapt([pred(frame=18)], frame_offset=90)                      # beyond the records
    assert res["events"] == [] and res["skipped"][0]["reason"] == "FRAME_NOT_IN_RECORDS"
    assert adapt([pred()], frame_offset=1.5)["status"] == "INSUFFICIENT_INPUT"
    c = ES.to_contacts(ES.parse_hit_predictions([pred(frame=60)]), 25.0)
    assert c[0]["time"] == {"t": 2.4, "source": "FRAME_OVER_FPS", "reliability": "UNVERIFIED"}
    d = ES.parse_drone_bd_rows([drone_row(0), drone_row(45)], 1920, 1080, fps=30.0,
                               frame_offset=100)
    assert [(f["source_frame"], f["frame_index"], f["timestamp_seconds"]) for f in d["frames"]] \
        == [(0, 100, 3.333333), (45, 145, 4.833333)]
    nofps = ES.parse_drone_bd_rows([drone_row(3)], 1920, 1080)
    assert nofps["frames"][0]["timestamp_seconds"] is None            # never assumed


# ==================================================================== 4. shuttle
def test_04_shuttle_timestamps_and_missing_points():
    gap = rally(shuttle=lambda f: not 40 <= f <= 44)
    ev = one([pred()], gap)
    pts = {p["frame"]: p for p in ev["shuttle"]["points"]}
    lo, hi = ev["shuttle"]["window"]
    assert len(ev["shuttle"]["points"]) == hi - lo + 1 and lo <= CONTACT <= hi
    for f in range(40, 45):
        assert pts[f]["status"] != "OBSERVED" and pts[f]["evidence"] is False, pts[f]
    assert pts[CONTACT]["status"] == "OBSERVED" and pts[CONTACT]["confidence"] == 0.9
    assert all(p["evidence"] == (p["status"] == "OBSERVED") for p in pts.values())
    d = ES.parse_drone_bd_rows([drone_row(0), drone_row(1, shuttle=(512, 300))], 1920, 1080)
    assert [f["shuttle_labelled"] for f in d["frames"]] == [False, True]
    assert d["frames"][0]["shuttle_px"] is None and d["frames"][1]["shuttle_px"] == [512, 300]


# ==================================================================== 5. near / far
def test_05_near_far_is_a_half_hint_never_a_player():
    assert ES.HIT_DETECTION["classes"] == ("nohit", "hit_near", "hit_far")
    assert ES.SIDE_HINT == {"hit_near": "bottom", "hit_far": "top"}
    p = ES.parse_hit_predictions([pred(1, "hit_near"), pred(2, "hit_far"), pred(3, "near"),
                                  pred(4, "HIT_FAR"), pred(5, "hit_A")])
    assert [h["label"] for h in p["hits"]] == ["hit_near", "hit_far"]
    assert [r["reason"].split(":")[0] for r in p["rejected"]] == ["LABEL_NOT_IN_SOURCE_VOCAB"] * 3
    near = one([pred(label="hit_near")])
    assert near["side_hint"] == {"value": "bottom", "court_half": "NEAR",
                                 "used_as": "ATTRIBUTION_HALF_CONSTRAINT_ONLY"}
    assert near["event"]["track_id"] == 3 and near["side_hint_agreement"] == "AGREES"
    assert near["hitter_is_dataset_identity"] is False
    for v in (near["event"]["track_id"], near["event"]["player_side"]):
        assert v not in ("A", "B", "C", "D", "near", "far")


# ==================================================================== 6. no hit
def test_06_nohit_rows_are_counted_not_events():
    res = adapt([pred(f, "nohit", 0.99) for f in range(10, 30)])
    assert res["status"] == "OK" and res["events"] == []
    assert res["accounting"]["nohit_rows"] == 20 and res["accounting"]["hits"] == 0
    mixed = adapt([pred(10, "nohit"), pred(CONTACT), pred(70, "nohit")])
    assert len(mixed["events"]) == 1 and mixed["accounting"]["nohit_rows"] == 2


# ==================================================================== 7. attribution
def test_07_four_player_attribution_or_unknown():
    ok = one([pred()])
    assert ok["event"]["hitter_attribution_status"] == K.HITTER_CANDIDATE
    assert ok["event"]["track_id"] == 3 and ok["event"]["player_side"] == "NEAR"
    # the wrong half named by the source: the near hitter becomes ineligible, and the hint
    # does NOT pick a far player instead
    wrong = one([pred(label="hit_far")])
    assert wrong["event"]["hitter_attribution_status"] == K.HITTER_UNKNOWN
    assert wrong["event"]["track_id"] is None and wrong["side_hint_agreement"] == "NOT_COMPARABLE"
    assert DA.U_SIDE in wrong["event"]["hitter_unknown_reasons"] or \
        DA.U_NO_REACH in wrong["event"]["hitter_unknown_reasons"]
    # two near players equally close: the half names two people, so the hitter stays unknown
    amb = one([pred()], rally(wrist_of=lambda tid, f: (512, 468) if tid == 4 else None))
    assert amb["event"]["hitter_attribution_status"] == K.HITTER_UNKNOWN
    assert amb["event"]["track_id"] is None
    assert DA.U_AMBIGUOUS in amb["event"]["hitter_unknown_reasons"]
    # without a validated court the existing rule cannot use a half at all: the hint is inert,
    # so a wrong near / far prediction is NOT caught - recorded, not hidden
    nc = one([pred(label="hit_far")], rally(valid=lambda f: False))
    assert nc["event"]["track_id"] == 3 and nc["event"]["player_side"] is None
    assert nc["side_hint_agreement"] == "NOT_COMPARABLE"
    # the classification is always a refusal for doubles
    assert {e["event"]["classification_status"] for e in (ok, wrong, amb, nc)} <= \
        {K.C_UNSUPPORTED, K.C_NOT_ATTEMPTED}
    assert all(e["event"]["stroke_label"] is None and e["event"]["confidence"] is None
               for e in (ok, wrong, amb, nc))


# ==================================================================== 8. duplicates
def test_08_duplicates_use_the_existing_policy():
    res = adapt([pred(CONTACT), pred(CONTACT), pred(CONTACT + 2), pred(80, "hit_far")])
    assert [e["event"]["frame_index"] for e in res["events"]] == [CONTACT, 80]
    reasons = sorted(s["reason"] for s in res["skipped"])
    assert reasons[0] == "DUPLICATE_CONTACT_SUPPRESSED"
    assert reasons[1].startswith("WITHIN_EVENT_TOLERANCE_OF_FRAME_%d" % CONTACT)
    assert len({e["event"]["event_id"] for e in res["events"]}) == 2


# ==================================================================== 9. pose / occlusion
def test_09_missing_pose_and_occlusion():
    nopose = rally(pose=lambda tid, f: tid != 3)
    ev = one([pred()], nopose)
    assert ev["event"]["hitter_attribution_status"] == K.HITTER_UNKNOWN
    assert DA.U_NO_WRIST in ev["event"]["hitter_unknown_reasons"]
    at = {p["track_id"]: p for p in ev["players_at_hit"]["players"]}
    assert at[3]["visible_upper_body_keypoints"] == 0 and at[3]["pose_status"] == "MISSING"
    assert all(v is None for v in at[3]["pose_keypoints"].values())    # never a guessed joint
    assert at[1]["visible_upper_body_keypoints"] > 0
    assert sum(v is not None for v in at[1]["pose_keypoints"].values()) == \
        at[1]["visible_upper_body_keypoints"]
    inp = SI.build_input(ev["event"], nopose, DOUBLES, 15, pipeline=on())
    p3 = next(p for p in inp["players"] if p["track_id"] == 3)
    assert "POSE_MISSING_OR_MALFORMED" in p3["flags"]
    assert all(kp == [None, None, None] for row in p3["keypoints"] for kp in row)
    # track 4 occluded around the hit; track 2 only predicted there
    occ = rally(present=lambda tid, f: not (tid == 4 and 40 <= f <= 55),
                prov=lambda tid, f: "predicted" if tid == 2 and 44 <= f <= 52 else "detected")
    ev = one([pred()], occ)
    assert ev["players_at_hit"]["count"] == 3 and not ev["players_at_hit"]["four_players_present"]
    prov = {p["track_id"]: p["provenance"] for p in ev["players_at_hit"]["players"]}
    assert prov == {1: "detected", 2: "predicted", 3: "detected"}
    inp = SI.build_input(ev["event"], occ, DOUBLES, 15, pipeline=on())
    lo = inp["contact_window"]["first"]
    vis = {p["track_id"]: p["visibility"] for p in inp["players"]}
    assert vis[4][CONTACT - lo] == "MISSING" and vis[2][CONTACT - lo] == "PREDICTED"
    assert vis[1][CONTACT - lo] == "OBSERVED"
    p2 = next(p for p in inp["players"] if p["track_id"] == 2)
    assert CONTACT not in p2["keypoint_frames"]                  # no pose from a predicted box


# ==================================================================== 10. singles / doubles
def test_10_singles_doubles_and_unknown_format():
    two = {1: BOXES[1], 3: BOXES[3]}
    s = one([pred()], rally(boxes=two), SINGLES)
    assert s["event"]["match_format"] == "SINGLES" and s["event"]["track_id"] == 3
    assert s["event"]["classification_status"] == K.C_NO_CLASSIFIER
    d = one([pred()])
    assert d["event"]["classification_status"] == K.C_UNSUPPORTED
    u = one([pred()], video=UNKNOWN)
    assert u["event"]["classification_status"] == K.C_UNSUPPORTED
    assert u["event"]["classification_reason"] == "MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED"
    null = SI.NullStrokeClassifier()
    out_s = null.classify(SI.build_input(s["event"], rally(boxes=two), SINGLES, 15,
                                         pipeline=on()))
    out_d = null.classify(SI.build_input(d["event"], rally(), DOUBLES, 15, pipeline=on()))
    out_u = null.classify(SI.build_input(u["event"], rally(), UNKNOWN, 15, pipeline=on()))
    assert out_s["event_status"] == SI.NO_VERIFIED_MODEL and out_s["hitter_id"] == "track:3"
    assert out_s["reasons"] == ["NO_VERIFIED_SINGLES_STROKE_MODEL"]
    assert out_d["reasons"] == ["NO_VERIFIED_DOUBLES_STROKE_MODEL"]
    assert out_u["event_status"] == SI.UNSUPPORTED_FORMAT
    four_in_singles = SI.build_input(d["event"], rally(), {**DOUBLES, "match_format":
                                                           "SINGLES"}, 15, pipeline=on())
    bad = null.classify(four_in_singles)
    assert bad["event_status"] == SI.INSUFFICIENT_INPUT
    assert "SINGLES_WITH_MORE_THAN_TWO_PLAYERS" in bad["reasons"]
    for o in (out_s, out_d, out_u, bad):
        assert o["stroke_class"] is None and o["stroke_confidence"] is None
        assert o["hitter_confidence"] is None and o["validated"] is False


# ==================================================================== 11. window boundaries
def test_11_window_boundaries():
    early = one([pred(frame=3)])
    inp = SI.build_input(early["event"], rally(), DOUBLES, 15, pipeline=on())
    w = inp["contact_window"]
    assert (w["first"], w["hit_frame"], w["last"]) == (0, 3, 18)
    n = w["last"] - w["first"] + 1
    assert all(len(p["visibility"]) == n for p in inp["players"]) and len(inp["shuttle"]) == n
    # a camera cut at frame 40 bounds the window: nothing from the previous shot is used
    cut = rally(shot=lambda f: 0 if f < 40 else 1)
    ev = one([pred()], cut)
    inp = SI.build_input(ev["event"], cut, DOUBLES, 15, pipeline=on())
    assert inp["contact_window"]["first"] == 40 and inp["contact_window"]["clipped"]["start"]
    for bad in (-1, 1.5, None, True):
        try:
            SI.build_input(ev["event"], cut, DOUBLES, bad, pipeline=on())
            raise AssertionError("accepted half window %r" % (bad,))
        except ValueError:
            pass
    zero = SI.build_input(ev["event"], cut, DOUBLES, 0, pipeline=on())
    assert zero["contact_window"]["first"] == zero["contact_window"]["last"] == CONTACT


# ==================================================================== 12. observed vs predicted
def test_12_observed_and_predicted_provenance_stay_apart():
    ev = one([pred()])
    assert ev["hit_provenance"] == HA.HIT_PREDICTED != HA.HIT_OBSERVED
    e = ev["event"]
    assert e["contact_status"] == "CONTACT_CANDIDATE" and e["contact_validated"] is False
    assert e["validated_stroke_event"] is False
    sp = ev["source_prediction"]
    assert sp["score"] == 0.97 and sp["score_kind"] == "SOURCE_SOFTMAX_UNCALIBRATED"
    assert e["confidence"] is None and e["attribution_score_type"] == "UNCALIBRATED_RULE_SCORE"
    # box metrics: a tracker-predicted box is not counted as a detection unless asked
    gt = ES.parse_drone_bd_rows([drone_row(0)], 1920, 1080)["frames"]
    boxes = [b["bbox"] for b in gt[0]["players"]]
    rec = {0: {"players": [{"bbox": boxes[0], "provenance": "detected"},
                           {"bbox": boxes[1], "provenance": "detected"},
                           {"bbox": boxes[2], "provenance": "recovered"},
                           {"bbox": boxes[3], "provenance": "predicted"}]}}
    m = ES.box_metrics(gt, rec)
    assert (m["tp"], m["fp"], m["fn"], m["runtime_predicted_boxes_seen"]) == (3, 0, 1, 1)
    assert m["four_player_count_accuracy"] == 0.0 and m["mean_iou"] == 1.0
    m2 = ES.box_metrics(gt, rec, include_predicted=True)
    assert (m2["tp"], m2["recall"], m2["four_player_count_accuracy"]) == (4, 1.0, 1.0)
    assert m["id_switches"].startswith("NOT_MEASURED")


# ==================================================================== 13. malformed
def test_13_malformed_annotations_are_rejected_and_counted():
    rows = [None, {"frame": "5", "label": "hit_near"}, pred(-1), pred(True),
            pred(6, score=1.5), pred(7, score=float("nan")), pred(8, score=True),
            pred(20), pred(9), pred(21, "hit_far")]
    p = ES.parse_hit_predictions(rows)
    assert [h["frame"] for h in p["hits"]] == [20, 21]
    assert [r["reason"] for r in p["rejected"]] == [
        "NOT_AN_OBJECT", "FRAME_NOT_A_NON_NEGATIVE_INTEGER", "FRAME_NOT_A_NON_NEGATIVE_INTEGER",
        "FRAME_NOT_A_NON_NEGATIVE_INTEGER", "SCORE_NOT_A_PROBABILITY",
        "SCORE_NOT_A_PROBABILITY", "SCORE_NOT_A_PROBABILITY", "FRAMES_OUT_OF_ORDER"]
    res = adapt([pred(player_id="A", hitter="B", stroke="smash")])
    assert res["rejected_fields"] == {"hitter": 1, "player_id": 1, "stroke": 1}
    text = json.dumps(res["events"])
    assert '"smash"' not in text and '"player_id"' not in text
    d = ES.parse_drone_bd_rows([{"p1x_output0": 1}, drone_row(2.5), drone_row(4),
                                drone_row(4), "row"], 1920, 1080)
    assert d["problems"] == {"FRAME_INVALID": 3, "DUPLICATE_FRAME": 1}
    assert [f["frame_index"] for f in d["frames"]] == [4]
    csv_like = {k: str(v) for k, v in drone_row(3).items()}      # csv.DictReader gives strings
    c = ES.parse_drone_bd_rows([csv_like], 1920, 1080)
    assert c["problems"] == {} and c["frames"][0]["frame_index"] == 3
    assert c["frames"][0]["four_boxes"] and c["frames"][0]["shuttle_labelled"] is False
    b = drone_row(5)
    b["p1x_output0"] = True                                      # a boolean is not a coordinate
    assert ES.parse_drone_bd_rows([b], 1920, 1080)["problems"] == {"BOX_MISSING": 1}
    for bad in ({"width": 0}, {"height": None}, {"fps": -30.0}, {"frame_offset": 1.5}):
        try:
            ES.parse_drone_bd_rows([drone_row(0)], **{"width": 1920, "height": 1080, **bad})
            raise AssertionError("accepted %r" % bad)
        except ValueError:
            pass


# ==================================================================== 14. schema round-trip
def test_14_schema_round_trip_and_output_invariants():
    ev = one([pred()])
    inp = SI.build_input(ev["event"], rally(), DOUBLES, 15, pipeline=on())
    assert SI.validate_input(inp) == []
    assert SI.from_json(SI.to_json(inp)) == json.loads(SI.to_json(inp))
    out = SI.NullStrokeClassifier().classify(inp)
    assert SI.from_json(SI.to_json(out)) == out
    assert out["schema"] == SI.OUTPUT_SCHEMA and out["schema_version"] == SI.VERSION
    good = SI.make_output(event_id="e", event_status=SI.PREDICTED_UNVALIDATED, model_id="m",
                          model_version="1", stroke_class="x", stroke_confidence=0.6,
                          hitter_track_id=3, hitter_confidence=0.5, taxonomy="t")
    assert SI.validate_output(good) == [] and good["stroke_confidence_type"] == "uncalibrated"
    tampered = [({"stroke_class": None}, "CONFIDENCE_WITHOUT_CLASS"),
                ({"stroke_confidence": 1.2}, "STROKE_CONFIDENCE_NOT_A_PROBABILITY"),
                ({"hitter_id": "A"}, "HITTER_ID_NOT_A_TRACK_OR_UNKNOWN"),
                ({"hitter_id": "near"}, "HITTER_ID_NOT_A_TRACK_OR_UNKNOWN"),
                ({"hitter_id": "unknown"}, "HITTER_CONFIDENCE_WITHOUT_HITTER"),
                ({"validated": True}, "VALIDATED_MUST_BE_FALSE"),
                ({"event_status": "validated"}, "EVENT_STATUS_INVALID:validated"),
                ({"taxonomy": None}, "PREDICTION_WITHOUT_MODEL_OR_TAXONOMY")]
    for change, code in tampered:
        assert code in SI.validate_output({**good, **change}), (change, code)
    assert "CLASS_ON_A_NON_PREDICTION_STATUS" in SI.validate_output(
        {**good, "event_status": SI.NO_VERIFIED_MODEL})
    try:
        SI.make_output(event_id="e", event_status=SI.NO_VERIFIED_MODEL, model_id=None,
                       model_version=None, stroke_confidence=0.9)
        raise AssertionError("a score without a class was accepted")
    except ValueError:
        pass
    try:
        SI.from_json(json.dumps({**good, "hitter_id": "C"}))
        raise AssertionError("a dataset letter was accepted as a hitter")
    except ValueError:
        pass
    try:
        SI.to_json({**good, "stroke_confidence": float("nan")})
        raise AssertionError("NaN serialised")
    except ValueError:
        pass
    broken = {**inp, "players": inp["players"] + [dict(inp["players"][0], track_id=99)]}
    assert "MORE_THAN_FOUR_PLAYERS" in SI.validate_input(broken)


# ==================================================================== 15. gates
def test_15_licence_and_eligibility_gates():
    for src in ("hit_detection", "drone_bd"):
        for use in ES.ALLOWED_USES:
            ES.require_use(src, use)
        for use in ES.BLOCKED_USES:
            try:
                ES.require_use(src, use)
                raise AssertionError("%s %s allowed" % (src, use))
            except ES.UsageBlocked as exc:
                assert "NO_LICENCE_DECLARED" in str(exc)
    try:
        ES.require_use("drone_bd", "fetch")
    except ES.UsageBlocked as exc:
        assert "DATA_NOT_HELD_LOCALLY" in str(exc) and "CONSENT" in str(exc)
    try:
        ES.require_use("hit_detection", "load_checkpoint")
    except ES.UsageBlocked as exc:
        assert "CHECKPOINT_UNVERIFIED_NO_CHECKSUM" in str(exc)
    for bad in (("other", "schema"), ("drone_bd", "anything")):
        try:
            ES.require_use(*bad)
            raise AssertionError(bad)
        except ES.UsageBlocked:
            pass
    for purpose in ("evaluate", "production", "train"):
        try:
            HA.adapt([pred()], rally(), DOUBLES, purpose=purpose, pipeline=on())
            raise AssertionError("adapt ran for %s" % purpose)
        except ES.UsageBlocked:
            pass
    # the project's own switch: with the shipped config the pipeline is off and nothing is read
    res = HA.adapt([pred()], rally(), DOUBLES, purpose=T)
    assert res["status"] == "DISABLED" and res["events"] == []
    cfg = json.load(open(os.path.join(ROOT, "config", "doubles_stroke_classification.json"),
                         encoding="utf-8"))
    assert cfg["enabled"] is False and cfg["classifier_backend"] is None


# ==================================================================== 16. isolation
PROTECTED = ("src/stroke/feature_builder.py", "src/stroke/court_frame.py",
             "src/stroke/stroke_inference.py", "streamlit_app/services/contact_stroke_service.py",
             "src/unified_pipeline.py", "src/stroke_multimodal/input_adapter.py",
             "src/stroke_multimodal/fingerprint.py", "config/stroke_taxonomy.production.json",
             "STROKE_LABEL_SPECIFICATION.json", "config/unified_pipeline.yaml",
             "config/doubles_stroke_classification.json",
             "streamlit_app/services/stroke_service.py")
NEW = ("external_sources.py", "hit_event_adapter.py", "shared_interface.py")


def _hashes():
    return {p: hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()
            for p in PROTECTED}


def test_16_isolation_and_protected_invariants():
    import tempfile
    before = _hashes()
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
        ev = one([pred()])
        SI.NullStrokeClassifier().classify(SI.build_input(ev["event"], rally(), DOUBLES, 15,
                                                          pipeline=on()))
        HA.adapt([pred()], rally(), DOUBLES, purpose=T)
    finally:
        armed[0] = False                     # an audit hook cannot be removed; it is disarmed
    assert seen == [], seen[:5]
    assert _hashes() == before
    # no player name or identity string from the records reaches any output
    inp = SI.build_input(ev["event"], rally(), DOUBLES, 15, pipeline=on())
    text = json.dumps(adapt([pred()])) + json.dumps(inp)
    assert NAME not in text and "player_01" not in text and "stable_player_id" not in text
    # nothing outside the doubles package and this test reaches the new modules
    uses = re.compile(r"\b(hit_event_adapter|external_sources|shared_interface)\b")
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "stroke_doubles")]
            for f in fn:
                if f.endswith((".py", ".yaml", ".yml", ".json")) and uses.search(
                        open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read()):
                    hits.append(os.path.relpath(os.path.join(dp, f), ROOT))
    assert hits == [], hits
    # no framework, network or training code in the new modules
    banned = re.compile(r"\b(tensorflow|keras|torch|requests|urllib|http\.client|socket|gdown|"
                        r"download|subprocess|\.backward\(|optim\.|\.fit\(|\.train\(\))")
    pkg = os.path.dirname(os.path.abspath(ES.__file__))
    for f in NEW:
        m = banned.search(open(os.path.join(pkg, f), encoding="utf-8").read())
        assert m is None, (f, m.group(0))
    assert not [f for f in os.listdir(pkg) if f.endswith((".pt", ".pth", ".h5", ".index",
                                                          ".ckpt", ".pb"))]


# ==================================================================== evaluation metrics
def test_17_hit_event_metrics_on_synthetic_frames():
    m = ES.hit_event_metrics([11, 13, 52, 200], [10, 50, 90], FPS,
                             pred_sides=["bottom", "bottom", "top", "top"],
                             gt_sides=["bottom", None, "top"])
    assert m["tolerance_frames"] == 5 and (m["tp"], m["fp"], m["fn"]) == (2, 2, 1)
    assert m["duplicates"] == 1 and m["missed"] == 1
    assert m["timing_abs_mean_frames"] == 1.5 and m["timing_abs_mean_ms"] == 50.0
    assert m["side_accuracy"] == {"n": 1, "correct": 1, "accuracy": 1.0}
    assert math.isclose(m["precision"], 0.5) and math.isclose(m["recall"], 2 / 3, abs_tol=1e-5)
    assert ES.hit_event_metrics([11], [10], FPS)["side_accuracy"].startswith("NOT_MEASURED")
    assert "stroke" not in json.dumps(m)                 # no stroke accuracy without labels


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
