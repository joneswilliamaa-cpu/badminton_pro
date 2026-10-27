"""
Tests for the contact production pipeline additions: the frame timeline (presentation timestamps,
gaps, VFR, seeks, duplicates), the timeline-aware trajectory (elapsed-time linking, capped
prediction, court plausibility), the temporal contact-event detector (association, fast rallies,
prediction-only rejection, cuts and gaps), attribution beyond distance (wrist motion), the
evaluation harness, the annotation workflow, the release gates, the court service additions, and
observability.

    python tests/test_contact_production_pipeline.py      (or pytest)
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.contact_events import court_alignment as CAL                  # noqa: E402
from src.contact_events import court_policy as CP                      # noqa: E402
from src.contact_events import event_detector as ED                    # noqa: E402
from src.contact_events import shuttle_trajectory as ST                # noqa: E402
from src.contact_events import timeline as TL                          # noqa: E402

_PASSED, _FAILED = [], []
GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
G = {"width": 1280, "height": 720, "source": "TEST", "status": "VALID"}


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


def _hom_for(quad):
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    from src.stroke.court_frame import _homography
    court = [[0.0, 0.0], [COURT_WIDTH_M, 0.0], [COURT_WIDTH_M, COURT_LENGTH_M],
             [0.0, COURT_LENGTH_M]]
    return _homography(quad, court).tolist()


def _rec(f, shot=0, shuttle=None, t=None, boundary=False, players=(), quad=GOOD, kp=None):
    return {"frame_index": f, "timestamp_seconds": f / 30.0 if t is None else t,
            "shot": {"shot_id": shot, "is_boundary": boundary},
            "court": {"valid": True, "homography_image_to_court": _hom_for(quad),
                      "keypoints_image": kp},
            "players": list(players), "rackets": [],
            "shuttle": ({"bbox": [shuttle[0] - 3, shuttle[1] - 3, shuttle[0] + 3,
                                  shuttle[1] + 3], "confidence": 0.9} if shuttle else None)}


# ==================================================================== timeline
def test_01_timeline_uses_presentation_timestamps_and_finds_gaps():
    import test_contact_inference_hardening as H
    v = H._videos()
    cfr = TL.build([{"frame_index": i, "timestamp_seconds": i / 25.0} for i in range(160)],
                   v["cfr"])
    d = cfr.describe()
    assert d["source"] == TL.SRC_PTS and d["mapping"] == TL.MAP_SEQUENTIAL and d["gaps"] == []
    assert cfr.time_of(40)["reliability"] == TL.VERIFIED and abs(cfr.time_of(40)["t"] - 1.6) < 1e-9
    recs = [{"frame_index": i, "timestamp_seconds": i / 25.0} for i in range(160)]
    vfr = TL.build(recs, v["vfr"])
    d = vfr.describe()
    assert [g["before_index"] for g in d["gaps"]] == [41, 91], d["gaps"]
    assert abs(vfr.time_of(41)["t"] - 1.8) < 1e-9, "the gap is time, not one frame"
    assert d["index_over_fps_max_drift_s"] > 0.3 and "VARIABLE_FRAME_RATE_OR_GAPS" in d["flags"]
    assert vfr.crosses_gap(30, 50) and not vfr.crosses_gap(50, 80)
    out = vfr.time_of(500)
    assert out["t"] is None and out["reliability"] == TL.UNRELIABLE
    assert vfr.time_of("12")["reliability"] == TL.UNRELIABLE
    assert v["vfr"] not in json.dumps(d), "no path in the timeline description"


def test_02_seeks_duplicates_and_missing_video_are_explicit():
    import test_contact_inference_hardening as H
    v = H._videos()
    seek = TL.build([{"frame_index": i, "timestamp_seconds": i / 25.0} for i in range(50, 90)],
                    v["cfr"])
    assert seek.describe()["mapping"] == TL.MAP_SEEK
    assert seek.time_of(60)["reliability"] == TL.UNVERIFIED
    trial = TL.build([{"frame_index": i, "timestamp_seconds": i / 25.0} for i in range(50, 90)],
                     v["cfr"], index_verified=True)
    assert trial.time_of(60)["reliability"] == TL.VERIFIED
    nov = TL.build([{"frame_index": i, "timestamp_seconds": i / 30.0} for i in range(10)])
    t = nov.time_of(3)
    assert t["source"] == TL.SRC_INDEX and t["reliability"] == TL.UNVERIFIED
    assert "ASSUMES_CONSTANT_FRAME_RATE" in t["flags"] and "PTS_UNAVAILABLE" in nov.doc["flags"]
    gone = TL.build([{"frame_index": 0, "timestamp_seconds": 0.0}], "Z:/absent/video.mp4")
    assert "VIDEO_NOT_AVAILABLE" in gone.doc["flags"]
    dups = TL.build([{"frame_index": 0, "timestamp_seconds": 0.0},
                     {"frame_index": 0, "timestamp_seconds": 0.0},
                     {"frame_index": 1, "timestamp_seconds": 0.0}])
    assert "DUPLICATE_RECORD_FRAMES" in dups.doc["flags"]
    assert "NONINCREASING_RECORD_TIMESTAMPS" in dups.doc["flags"]
    from src.contact_events import timebase as TB
    orig = TL._table
    TL._table = lambda path: (_ for _ in ()).throw(TB.TimebaseError(
        "x: duplicate presentation timestamps; order is ambiguous"))
    try:
        amb = TL.build([{"frame_index": 0, "timestamp_seconds": 0.0}], v["cfr"])
    finally:
        TL._table = orig
    assert amb.source == TL.SRC_INDEX and "DUPLICATE_PTS" in amb.doc["flags"]


def test_03_vfr_video_with_timestamp_gaps_regression():
    """A variable-frame-rate container with timestamp gaps: the timeline must take each frame's
    PRESENTATION timestamp and flag the gap, never assume index / fps. Synthetic: a video written
    in a temporary folder with known pts (40 ms steps, 200 ms jumps after frames 40 and 90).
    (Until 2026-10-25 this read the container of a real FineBadminton video; a research-only
    file is not opened by the test suite.)"""
    import test_contact_inference_hardening as H
    v = H._videos()["vfr"]
    assert os.path.realpath(v).startswith(os.path.realpath(tempfile.gettempdir()))
    tl = TL.build([{"frame_index": i, "timestamp_seconds": i / 25.0} for i in range(160)], v)
    d = tl.describe()
    assert d["timing_class"] == "VFR_OR_GAPS", d
    # `before_index`: the frame that follows the gap (the 200 ms step comes before frames 41, 91)
    assert [(g["before_index"], g["gap_s"]) for g in d["gaps"]] == [(41, 0.2), (91, 0.2)], d

    assert abs(tl.time_of(41)["t"] - 1.800) < 1e-3, tl.time_of(41)
    assert abs(tl.time_of(91)["t"] - 3.960) < 1e-3, tl.time_of(91)
    assert abs(41 / 25.0 - tl.time_of(41)["t"]) > 0.05, "index/fps would be wrong here"
    # the constant-rate twin has no gap and agrees with index / fps
    c = TL.build([{"frame_index": i, "timestamp_seconds": i / 25.0} for i in range(160)],
                 H._videos()["cfr"]).describe()
    assert c["timing_class"] != "VFR_OR_GAPS" and not c["gaps"], c


# ==================================================================== trajectory
def test_04_trajectory_links_on_elapsed_time_and_caps_prediction():
    # a dropped frame (indices contiguous, twice the interval in TIME) is a timestamp gap: the
    # trajectory splits there and nothing links, interpolates or predicts across it
    recs = [_rec(f, shuttle=(100.0 + 50 * f, 300.0)) for f in range(6)] +         [_rec(6, shuttle=(1300.0, 300.0), t=7 / 30.0), _rec(7, shuttle=(1350.0, 300.0),
                                                           t=8 / 30.0)]
    times = {r["frame_index"]: r["timestamp_seconds"] for r in recs}
    tr = ST.build(recs, times=times, cfg={"max_predict_frames": 2})
    assert [s["starts_because"] for s in tr["segments"]] == ["START", "TIMESTAMP_GAP"]
    assert ST.point(tr, 5)["segment"] != ST.point(tr, 6)["segment"]
    # within a segment, a slightly long interval counts as the frames of time it took
    jit = [_rec(f, shuttle=(100.0 + 50 * f, 300.0)) for f in range(6)]
    tj = ST.build(jit, times={f: f / 30.0 + (0.012 if f == 5 else 0.0) for f in range(6)})
    assert len(tj["segments"]) == 1 and tj["breaks"] == []
    recs2 = [_rec(f, shuttle=(100.0 + 20 * f, 300.0)) for f in range(5)] + \
        [_rec(f) for f in range(5, 12)] + [_rec(12, shuttle=(400.0, 300.0))]
    off = ST.build(recs2)
    assert all(ST.point(off, f)["status"] == ST.MISSING for f in range(5, 12)), "default off"
    tr = ST.build(recs2, cfg={"max_predict_frames": 2})
    p5, p6, p7 = (ST.point(tr, f) for f in (5, 6, 7))
    assert p5["status"] == p6["status"] == ST.PREDICTED and p7["status"] == ST.MISSING
    assert p5["evidence"] is False and "PREDICTION_ONLY" in p5["flags"]
    assert abs(p5["x"] - 200.0) < 1e-9 and p6["uncertainty_px"] > p5["uncertainty_px"]
    assert all(p["status"] == ST.OBSERVED for p in ST.observed_near(tr, 6, 2))
    # court plausibility is a FLAG, never a deletion
    far = ST.build([_rec(0, shuttle=(100.0, 300.0)), _rec(1, shuttle=(105.0, 1500.0))],
                   court_quads={0: GOOD})
    p = ST.point(far, 1)
    assert p["status"] == ST.OBSERVED and "OUTSIDE_COURT_REGION" in p["flags"]
    assert "OUTSIDE_COURT_REGION" not in ST.point(far, 0)["flags"]


# ==================================================================== event detector
def _cand(f, prob=0.95, status="CANDIDATE_CONFIRMED", reasons=(), span=None):
    return {"frame": f, "detector_probability": prob, "detector_threshold": 0.8,
            "status": status, "reasons": list(reasons), "nms_span": span or [f - 1, f + 1]}


def _scene(n=200, shuttle_every=1, shot_change=None, t_of=None):
    recs = []
    for f in range(n):
        shot = 0 if (shot_change is None or f < shot_change) else 1
        recs.append(_rec(f, shot=shot, boundary=(f == shot_change),
                         shuttle=(300.0 + 2 * f, 400.0) if f % shuttle_every == 0 else None,
                         t=None if t_of is None else t_of(f)))
    return recs


def _detect(recs, cands, cfg=None, courts="all"):
    tl = TL.build(recs)
    times = tl.times_for([r["frame_index"] for r in recs])
    traj = ST.build(recs, cfg={"max_predict_frames": 2}, times=times)
    runs = CP.shot_runs(recs)
    cb = {r["shot_id"]: object() for r in runs} if courts == "all" else courts
    return ED.detect(cands, traj, tl, runs, cb, 30.0, "vid_test", cfg)


def test_05_one_event_per_contact_without_merging_fast_exchanges():
    recs = _scene()
    r = _detect(recs, [_cand(100), _cand(103, prob=0.9)])          # 0.1 s apart: one contact
    assert r["counts"] == {ED.CONFIRMED: 1} and r["duplicates_merged"] == 1
    assert r["events"][0]["frame_index"] == 100 and r["events"][0]["members"] == [100, 103]
    r = _detect(recs, [_cand(100), _cand(108)])                    # 0.267 s: two real contacts
    assert r["counts"] == {ED.CONFIRMED: 2}, r["counts"]
    # a chain of near candidates cannot stretch one contact past the window
    r = _detect(recs, [_cand(100), _cand(105), _cand(110)])
    assert len(r["events"]) == 2
    e = r["events"][0]
    lo, hi = e["uncertainty_interval_s"]
    assert lo <= e["time"]["t"] <= hi and e["time"]["source"] == TL.SRC_INDEX
    assert ED.ASSOCIATION_WINDOW_S == 0.2


def test_06_prediction_only_never_confirms_and_cuts_gaps_are_unverifiable():
    # no observed shuttle near frame 100 (only predictions / missing): REJECTED
    recs = [_rec(f, shuttle=(300.0 + 2 * f, 400.0) if f < 97 else None) for f in range(200)]
    r = _detect(recs, [_cand(100)])
    e = r["events"][0]
    assert e["status"] == ED.REJECTED and e["reasons"] == ["NO_OBSERVED_SHUTTLE_AT_CONTACT"]
    assert e["trajectory_evidence"]["observed_frames"] == []
    # a camera cut inside the evidence window
    r = _detect(_scene(shot_change=105), [_cand(100)])
    assert r["events"][0]["status"] == ED.UNVERIFIABLE
    assert "WINDOW_CROSSES_CAMERA_CUT" in r["events"][0]["reasons"]
    # a timestamp gap inside the window
    r = _detect(_scene(t_of=lambda f: f / 30.0 + (0.5 if f >= 105 else 0.0)), [_cand(100)])
    assert "TIMESTAMP_GAP_IN_WINDOW" in r["events"][0]["reasons"]
    # no court for the shot
    r = _detect(_scene(), [_cand(100)], courts={})
    assert r["events"][0]["reasons"] == ["NO_COURT_FOR_SHOT"]
    # below threshold: rejected, unless the trajectory corroborates a hit
    r = _detect(_scene(), [_cand(100, prob=0.5, status="CANDIDATE_REJECTED")])
    assert r["events"][0]["status"] == ED.REJECTED
    v = [_rec(f, shuttle=(300.0 + 10 * f, 400.0) if f <= 100 else (1300.0 - 10 * (f - 100),
                                                                     400.0)) for f in range(200)]
    r = _detect(v, [_cand(100, prob=0.5, status="CANDIDATE_REJECTED")])
    e = [e for e in r["events"] if e["kind"] == "DETECTOR"][0]
    assert e["status"] == ED.CANDIDATE and e["trajectory_corroborated"]
    # sparse evidence from the candidate layer: candidate, never confirmed
    r = _detect(_scene(), [_cand(100, status="CANDIDATE_UNRESOLVED",
                                 reasons=["SPARSE_SHUTTLE_EVIDENCE"])])
    assert r["events"][0]["status"] == ED.CANDIDATE
    # a trajectory turn on its own is only ever a candidate
    r = _detect(v, [])
    assert {e["status"] for e in r["events"]} <= {ED.CANDIDATE, ED.UNVERIFIABLE}


def test_07_cold_tracker_and_analysis_edge_are_not_confirmed():
    recs = [_rec(f, shuttle=(300.0 + 2 * f, 400.0)) for f in range(300, 400)]
    r = _detect(recs, [_cand(320)])                       # starts mid-video: cold tracker
    assert r["events"][0]["status"] == ED.CANDIDATE and r["events"][0]["reasons"] == \
        ["TRACKER_COLD"]
    r = _detect(_scene(n=110), [_cand(105)])
    assert r["events"][0]["reasons"] == ["WINDOW_TRUNCATED_AT_ANALYSIS_END"]


# ==================================================================== attribution
def _player(tid, box, wrists):
    x1, y1, x2, y2 = box
    body = {"x": (x1 + x2) / 2.0, "y": y1 + 0.3 * (y2 - y1), "confidence": 0.9}
    kps = [dict(body) for _ in range(17)]
    if wrists is not None:
        kps[9] = {"x": wrists[0], "y": wrists[1], "confidence": 0.9}
        kps[10] = dict(kps[9])
    else:
        kps[9] = kps[10] = {"x": 0.0, "y": 0.0, "confidence": 0.01}
    return {"local_track_id": tid, "bbox": [x1, y1, x2, y2], "confidence": 0.9,
            "provenance": "detected", "is_player": True, "foot_image_xy": [(x1 + x2) / 2, y2],
            "pose": {"status": "HIGH", "keypoints": kps}}


def test_08_attribution_needs_motion_not_distance_alone():
    from src.contact_events import doubles_attribution as DA
    from src.contact_events import player_evidence as PE
    from src.stroke.court_frame import CourtFrame

    def run(w3, w4):
        recs = [_rec(f, players=[_player(3, (300, 450, 380, 650), w3(f)),
                                 _player(4, (620, 450, 700, 650), w4(f))],
                     shuttle=(510.0, 465.0)) for f in range(60)]
        by = {r["frame_index"]: r for r in recs}
        run = CP.shot_runs(recs)[0]
        win = PE.window(by, 50, run, CourtFrame("v", GOOD, net=None))
        return DA.attribute({"frame": 50, "side": "bottom"}, ST.build(recs), win,
                            PE.tracker_state(50, run, 30.0), True, "v", {})
    # the nearest wrist is still; an ELIGIBLE partner's wrist (within reach) swings fast
    near_static = run(lambda f: (500, 470), lambda f: (545 + 15 * (f % 2), 470))
    assert near_static["attribution"] == DA.UNKNOWN
    assert DA.U_MOTION_CONFLICT in near_static["unknown_reasons"]
    near_moving = run(lambda f: (440 + f, 470), lambda f: (700, 600))
    assert near_moving["attribution"] == DA.TRACK and near_moving["track_id"] == 3
    rows = {r["track_id"]: r for r in near_moving["evidence_refs"]["players_considered"]}
    assert rows[3]["wrist_motion"] > 0 and rows[3]["wrist_motion_unit"] == "px_per_frame"


def test_09_persistent_ids_reach_the_attribution_record_only():
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.services import player_identity_service as PIDS

    class _Res:
        players = ["P1"]

        def event_contract(self, track, frame):
            return {"player_id": "P1", "identity_state": "RESOLVED"}
    out = {"contact": {"events": [{"frame": 50, "player_id": "PLAYER_02"}]},
           "doubles_attribution": {"state": "OK", "records": [
               {"frame": 50, "attribution": "TRACK", "track_id": 3},
               {"frame": 70, "attribution": "UNKNOWN", "track_id": None}]}}
    orig = PIDS.resolution
    PIDS.resolution = lambda a: _Res()
    try:
        CAR._persistent_ids_for_attribution(out, {})
    finally:
        PIDS.resolution = orig
    a, b = out["doubles_attribution"]["records"]
    assert a["persistent_player_id"] == "P1" and b["persistent_player_id"] is None
    assert out["contact"]["events"] == [{"frame": 50, "player_id": "PLAYER_02"}]


# ==================================================================== harness
def test_10_harness_scores_duplicates_timing_and_clustered_intervals():
    from src.contact_events import evaluation_harness as EH
    r = EH.score([100, 200, 300], [101, 103, 199, 400], 5, time_of=lambda f: f / 30.0)
    assert (r["tp"], r["fp"], r["fn"], r["duplicates"]) == (2, 2, 1, 1)
    assert r["timing_n"] == 2 and abs(r["timing_abs_ms_sum"] - 2000 / 30.0) < 1e-6
    units = []
    for g in range(4):
        for k in range(3):
            a = EH.score([10, 50, 90], [10, 50, 95], 5)
            x = EH.score([10, 50, 90], [11, 52], 5)
            units.append({"group": f"g{g}", "minutes": 0.5, "discipline": "DOUBLES",
                          "arms": {"A_legacy": {**a, "abstained": 0, "detector_events": 0},
                                   "D_temporal": {**x, "abstained": 1, "detector_events": 3}},
                          "truth_meta": [{"frame": f, "discipline": "DOUBLES",
                                          "camera_cut": False, "shuttle_coverage": "HIGH(>=0.5)",
                                          "player_count": "3-4"} for f in (10, 50, 90)]})
    agg = EH.aggregate(units, "D_temporal", b=200)
    assert agg["clusters"] == 4 and agg["recall"]["value"] == round(2 / 3, 4)
    assert agg["abstention_rate"]["value"] == round(1 / 3, 4)
    d = EH.paired_difference(units, "D_temporal", b=200)
    assert d["recall_difference"] == round(2 / 3 - 1, 4) and d["clusters"] == 4
    s = EH.strata_recall(units, "D_temporal")
    assert s["discipline=DOUBLES"]["truth"] == 36
    p1, p2 = EH.protocol(166.7, {"seed": 1}), EH.protocol(166.7, {"seed": 1})
    assert p1["protocol_sha256"] == p2["protocol_sha256"]
    assert set(EH.ARMS) == {"A_legacy", "B_court", "C_trajectory", "D_temporal",
                            "E_court_trajectory", "F_court_temporal", "G_full"}


def test_11_the_final_evaluation_refuses_without_dataset_and_authorisation():
    import contact_evaluation_harness as CEH
    assert CEH.cmd_final() == 2
    frozen = json.load(open(os.path.join(CEH.OUT, "protocol.json"), encoding="utf-8"))
    assert frozen["matching"]["tolerance_ms"] == 5000.0 / 30.0
    assert frozen["bootstrap"]["seed"] == 20261010


# ==================================================================== annotation workflow
def _lab(ann, p, t, kind="CONTACT", box=None, vis="VISIBLE"):
    return {"schema": "contact_reference_label/1", "label_id": f"{ann}-{t}",
            "video_sha256": "a" * 64, "annotator": ann, "pass": p,
            "protocol_version": "contact_annotation_protocol/3",
            "event": {"kind": kind, "t_s": t, "frame_index": int(t * 30), "uncertainty_s": 0.03,
                      "visibility": vis, "camera_cut_near": False, "missing_evidence": [],
                      "hitter": ({"kind": "PERSON_BOX", "box": box} if box else None)}}


def test_12_two_passes_agreement_and_independent_adjudication():
    from src.contact_events import annotation_workflow as AW
    p1 = [_lab("a", 1, 1.00, box=[0, 0, 10, 10]), _lab("a", 1, 2.00), _lab("a", 1, 3.00),
          _lab("a", 1, 4.0, kind="UNOBSERVABLE_CONTACT")]
    p2 = [_lab("b", 2, 1.02, box=[1, 0, 11, 10]), _lab("b", 2, 2.12),
          _lab("b", 2, 5.00, box=[0, 0, 5, 5])]
    assert AW.validate_label(p1[0]) == []
    assert "TIME" in AW.validate_label({**p1[0], "event": {**p1[0]["event"], "t_s": -1}})
    ag = AW.agreement(p1, p2)
    assert ag["matched"] == 2 and ag["event_agreement_f1"] == round(4 / 6, 4)
    q = AW.adjudication_queue(p1, p2)
    reasons = sorted(r for item in q["queue"] for r in item["reason"])
    assert reasons == ["ONLY_IN_PASS_1", "ONLY_IN_PASS_2", "TIME_DISAGREEMENT",
                       "UNOBSERVABLE_CONTACT"], reasons
    assert len(q["accepted_without_adjudication"]) == 1
    assert q["accepted_without_adjudication"][0]["t_s"] == 1.01
    decisions = [{"decision": "CONTACT", "t_s": 2.05}, {"decision": "NO_CONTACT"},
                 {"decision": "CONTACT", "t_s": 5.0}, {"decision": "UNOBSERVABLE"}]
    _raises(lambda: AW.apply_adjudication(q, decisions, "a", ["a", "b"]), ValueError,
            "must not be one of the annotators")
    _raises(lambda: AW.apply_adjudication(q, decisions[:2], "c", ["a", "b"]), ValueError)
    ref = AW.apply_adjudication(q, decisions, "c", ["a", "b"])
    assert ref["contacts"] == 3 and ref["unobservable"] == 1
    f1, f2 = AW.freeze(p1, p2, ref), AW.freeze(p1, p2, ref)
    assert f1 == f2 and len(f1["adjudicated_sha256"]) == 64


# ==================================================================== release gates
def test_13_release_gates_and_state_machine():
    from src.contact_events import release_gates as RG
    live = RG.evaluate()
    assert live["release_state"] in ("INTEGRATED_DISABLED", "IMPLEMENTATION_INCOMPLETE")
    for k in ("acceptance_criteria_authorised", "rights_cleared_independent_dataset",
              "human_approval_before_activation", "no_unresolved_critical_defects"):
        assert live["gates"][k]["status"] != RG.PASS, k
    assert live["gates"]["independent_evaluation_passed"]["status"] == RG.NOT_RUN
    with tempfile.TemporaryDirectory() as d:
        orig = dict(RG.FILES)

        def put(name, doc):
            p = os.path.join(d, name + ".json")
            json.dump(doc, open(p, "w"))
            RG.FILES[name] = p
        try:
            put("regression", {"modules": {m: {"passed": 5, "failed": 0} for m in (
                "tests/test_contact_production_pipeline.py",
                "tests/test_doubles_contact_intelligence.py",
                "tests/test_production_readiness.py")},
                "regression": {"comparison": {"m": {"new_failures": []}}}})
            put("runtime_verification", {"all_pass": True})
            put("defects", {"defects": []})
            put("criteria_authorisation", {"approved_by": "owner"})
            put("dataset_check", {"status": "BLOCKED"})
            for k in ("independent_results", "activation_approval"):
                RG.FILES[k] = os.path.join(d, "absent.json")
            assert RG.evaluate()["release_state"] == "INTEGRATED_DISABLED"
            put("dataset_check", {"status": "READY_FOR_INDEPENDENT_EVALUATION"})
            assert RG.evaluate()["release_state"] == "READY_FOR_INDEPENDENT_EVALUATION"
            put("independent_results", {"dataset_independent": True, "rights_cleared": True,
                                        "disciplines": ["SINGLES", "DOUBLES"],
                                        "arms": {"G": {"acceptance": {"passed": False}}}})
            assert RG.evaluate()["release_state"] == "VALIDATION_FAILED"
            put("independent_results", {"dataset_independent": True, "rights_cleared": True,
                                        "disciplines": ["SINGLES", "DOUBLES"],
                                        "arms": {"G": {"acceptance": {"passed": True}}}})
            assert RG.evaluate()["release_state"] == "PRODUCTION_READY_PENDING_APPROVAL"
            put("runtime_verification", {"all_pass": False})
            assert RG.evaluate()["release_state"] == "IMPLEMENTATION_INCOMPLETE"
            put("runtime_verification", {"all_pass": True})
            # a failure in a module with no baseline (the project's own suites) fails the gate
            reg = {"modules": {m: {"passed": 5, "failed": 0} for m in (
                "tests/test_contact_production_pipeline.py",
                "tests/test_doubles_contact_intelligence.py",
                "tests/test_production_readiness.py")},
                "regression": {"comparison": {"m": {"new_failures": []}}}}
            reg["modules"]["tests/test_dashboard_flagged_integration.py"] = {"passed": 11,
                                                                            "failed": 1}
            put("regression", reg)
            ev = RG.evaluate()
            assert ev["release_state"] == "IMPLEMENTATION_INCOMPLETE"
            assert ev["gates"]["regression_tests"]["evidence"]["new_modules_failing"] == [
                "tests/test_dashboard_flagged_integration.py"]
            # a baseline module that never ran (no summary) is a failure, not a silent pass
            reg["modules"]["tests/test_dashboard_flagged_integration.py"] = {"passed": 12,
                                                                            "failed": 0}
            reg["modules"]["src/tests/x.py"] = {"passed": None, "failed": None}
            reg["regression"]["comparison"]["src/tests/x.py"] = {"new_failures": [],
                                                                  "no_summary": True}
            put("regression", reg)
            ev = RG.evaluate()
            assert ev["gates"]["regression_tests"]["status"] == RG.FAIL
            assert ev["gates"]["regression_tests"]["evidence"]["modules_without_summary"] == [
                "src/tests/x.py"]
        finally:
            RG.FILES.clear()
            RG.FILES.update(orig)


# ==================================================================== court service
def test_14_court_service_keypoints_recovery_and_validity_interval():
    bad_kp = [_rec(f, kp=[[1.0, float("nan")]]) for f in range(30)]
    s = CAL.build(bad_kp, G, None, "v").shots[0]
    assert s["status"] == CAL.ABSTAIN and s["rejected"].get("MALFORMED_KEYPOINTS") == 10
    ok_kp = [_rec(f, kp=None) for f in range(30)]
    assert CAL.build(ok_kp, G, None, "v").shots[0]["status"] == CAL.ALIGNED
    # recovery after a cut: shot 1 has no valid court, shot 2 recovers its own
    other = [[300.0, 300.0], [980.0, 300.0], [1180.0, 700.0], [100.0, 700.0]]
    recs = ([_rec(f, 0, quad=GOOD) for f in range(30)]
            + [dict(_rec(f, 1, boundary=(f == 30)), court={"valid": False,
                                                          "homography_image_to_court": None})
               for f in range(30, 60)]
            + [_rec(f, 2, quad=other, boundary=(f == 60)) for f in range(60, 90)])
    p = CAL.build(recs, G, None, "v")
    st = {s["shot_id"]: s for s in p.shots}
    assert st[0]["status"] == CAL.ALIGNED and st[1]["status"] == CAL.ABSTAIN
    assert st[2]["status"] == CAL.ALIGNED and abs(st[2]["quad"][0][0] - 300.0) < 0.01
    assert p.court_at(45)[0] is None and abs(p.court_at(75)[0].quad[0][0] - 300.0) < 0.01
    assert st[2]["valid_from_s"] == 2.0 and abs(st[2]["valid_to_s"] - 89 / 30.0) < 1e-9
    gc = st[0]["geometry_confidence"]
    assert gc["accepted_candidates"] == 10 and gc["support_share"] == 1.0 and \
        gc["calibrated"] is False and st[0]["source"] == CAL.ALIGNMENT_VERSION


# ==================================================================== observability
def test_15_flagged_pipeline_end_to_end_with_observability():
    import contact_stroke_baseline as B
    import test_dashboard_flagged_integration as T
    from streamlit_app.services import contact_analysis_router as CAR
    import stored_analysis_media as SAM
    base = json.load(open(B.BASE, encoding="utf-8"))["analyse_digests"]
    # the stored records; the analysis's video is a synthetic stand-in whose container
    # timestamps ARE the recorded ones (the real file has no rights record and is not opened)
    frames, analysis = SAM.load(B.ANALYSES[0])
    allon = {"shuttle_trajectory": True, "temporal_contact": True, "doubles_attribution": True,
             "contact_diagnostics": True}
    r = T._with(CAR.FLAGGED, allon, lambda: CAR.run(T._view()._models(), frames, analysis, {}))
    assert T._digest(r) == base[B.ANALYSES[0]]["sha256"], "additive layers changed production"
    ed = r["contact_event_detection"]
    assert ed["state"] == "OK" and ed["validated"] is False and ed["timeline_source"] == "PTS_PYAV"
    assert r["contact_timeline"]["reliability_summary"] == {"VERIFIED": len(frames)}
    m = r["contact_monitoring"]
    for k in ("timing", "frames", "timeline", "shuttle", "contact_events",
              "flags_fingerprint"):
        assert k in m, k
    assert isinstance(m["timing"]["processing_s"], float)
    ab = m["contact_events"]["abstention_share"]
    assert ab is None or 0.0 <= ab <= 1.0
    blob = json.dumps(m)
    assert frames[0]["video_id"] not in blob and ".mp4" not in blob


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
