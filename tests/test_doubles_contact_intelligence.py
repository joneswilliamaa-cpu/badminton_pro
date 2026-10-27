"""
Tests for production doubles contact intelligence: the per-shot court plan, the shuttle
trajectory, four-player evidence windows, doubles attribution with UNKNOWN, the temporal-contact
contract, the stroke gate, timestamps and warm-up, the feature flags, rollback and privacy.

The twenty required tests (brief, Phase 12) are test_01 .. test_20. Synthetic records and stub
models for logic; the real served checkpoints only where baseline equivalence is the point
(test_17, test_18).

    python tests/test_doubles_contact_intelligence.py      (or pytest)
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import stored_analysis_media as SAM          # stored analyses with synthetic stand-in videos  # noqa: E402,E501
from src.contact_events import court_policy as CP                      # noqa: E402
from src.contact_events import doubles_attribution as DA               # noqa: E402
from src.contact_events import flagged_analysis as FA                  # noqa: E402
from src.contact_events import player_evidence as PE                   # noqa: E402
from src.contact_events import production_flags as PF                  # noqa: E402
from src.contact_events import shuttle_trajectory as ST                # noqa: E402
from src.contact_events import temporal_contact as TC                  # noqa: E402

_PASSED, _FAILED = [], []
GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
OTHER = [[300.0, 300.0], [980.0, 300.0], [1180.0, 700.0], [100.0, 700.0]]
FPS = 30.0
GEOM = {"width": 1280, "height": 720, "source": "TEST", "status": "VALID"}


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


def _player(tid, box, wrist=None, wconf=0.9, is_player=True, prov="detected"):
    x1, y1, x2, y2 = box
    body = {"x": (x1 + x2) / 2.0, "y": y1 + 0.3 * (y2 - y1), "confidence": 0.9}
    kps = [dict(body) for _ in range(17)]
    w = {"x": wrist[0], "y": wrist[1], "confidence": wconf} if wrist else \
        {"x": body["x"], "y": body["y"], "confidence": 0.05}
    kps[9], kps[10] = dict(w), dict(w)
    return {"local_track_id": tid, "bbox": [x1, y1, x2, y2], "confidence": 0.9,
            "provenance": prov, "is_player": is_player, "foot_image_xy": [(x1 + x2) / 2.0, y2],
            "track_age_frames": 100, "frames_since_real_detection": 0, "frames_since_seen": 0,
            "confirmed": True,
            "identity": {"identity_source": "TRACK_CONTINUITY", "identity_status": "ACTIVE",
                         "identity_score": None,
                         "stable_player_id": "Jane Q Player-Match-Final_player_01"},
            "pose": {"status": "HIGH", "keypoints": kps}}


def _rec(f, shot=0, quad=GOOD, valid=True, shuttle=None, players=(), t=None, boundary=False,
         role=None, conf=0.9):
    r = {"frame_index": f, "timestamp_seconds": f / FPS if t is None else t,
         "video_id": "Jane Q Player-Match-Final",
         "shot": {"shot_id": shot, "is_boundary": boundary, "is_dissolve": False},
         "court": ({"valid": True, "homography_image_to_court": _hom_for(quad)}
                   if (valid and quad is not None) else {"valid": False,
                                                         "homography_image_to_court": None}),
         "players": list(players), "rackets": [],
         "shuttle": ({"bbox": [shuttle[0] - 3, shuttle[1] - 3, shuttle[0] + 3,
                               shuttle[1] + 3], "confidence": conf} if shuttle else None)}
    if role:
        r["trial_role"] = role
    return r


class _StubContact:
    half, nms_window = 15, 6

    def __init__(self):
        self.calls = []

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps,
                     frame_range=None, **_kw):
        lo, hi = frame_range
        self.calls.append({"court_quad": [list(map(float, p)) for p in court.quad],
                           "range": (lo, hi),
                           "frames": sorted(set(poses) | set(shuttle) | set(court_valid))})
        f = (lo + hi) // 2
        ev = {"frame": f, "probability": 0.95, "side": "bottom", "side_geometric": "bottom",
              "player_index": None, "player_id": None, "player_confidence": 0.5,
              "association_method": "geometric_wrist_pixels", "support": 3, "span": [f - 1, f + 1]}
        return {"events": [ev], "threshold": 0.8, "threshold_level": "event",
                "threshold_selected_on": "validation", "frames_scored": hi - lo + 1,
                "frames_not_scored": {}, "candidate_frames": 3, "association_method": "chain",
                "association_outcomes": {"ASSOCIATED": 1}, "association": {"chains": []}}


class _StubStroke:
    confidence_threshold = 0.5

    def __init__(self):
        self.calls = []

    def classify_contact(self, video_id, frame, side, court, reduced, shuttle, court_valid,
                         player_id, fps):
        self.calls.append({"frame": frame, "court_quad": [list(map(float, p))
                                                           for p in court.quad],
                           "shuttle_frames": sorted(shuttle)})
        return {"contact_frame": frame, "stroke_label": None, "confidence": None,
                "status": "STUB", "top_k": []}


class _StubBundle:
    contact_error = stroke_error = None
    stroke_describe: dict = {}
    stroke_labels: list = []

    def __init__(self):
        self.contact, self.stroke = _StubContact(), _StubStroke()

    def describe(self):
        return {}


def _two_shot_records(shot1_quad=None, shot1_valid=True, n0=60, n1=60):
    recs = []
    for f in range(n0 + n1):
        s = 0 if f < n0 else 1
        recs.append(_rec(f, shot=s, quad=GOOD if s == 0 else shot1_quad,
                         valid=(True if s == 0 else shot1_valid),
                         boundary=(f == n0), shuttle=(640.0, 400.0 + (f % 5))))
    return recs


def _with_flags(values, fn):
    PF.override_for_tests(values)
    try:
        return fn()
    finally:
        PF.override_for_tests(None)


# ==================================================================== 1-4 court
def test_01_valid_court_selection_and_invalid_geometry_rejection():
    assert CP.check_quad(GOOD, (1280, 720)) == []
    cases = {
        "FLIPPED": [GOOD[3], GOOD[2], GOOD[1], GOOD[0]],
        "MIRRORED": [GOOD[1], GOOD[0], GOOD[3], GOOD[2]],
        "NON_CONVEX": [GOOD[0], GOOD[2], GOOD[1], GOOD[3]],          # self-intersecting
        "TOO_SMALL": [[600, 350], [640, 350], [650, 380], [590, 380]],
        "PERSPECTIVE_INVERTED": [[100, 320], [1200, 320], [900, 680], [400, 680]],
        "DEGENERATE": [[500, 400], [500, 400], [700, 600], [300, 600]],
        "MALFORMED": [[1, 2], [3, 4], [5]],
        "NON_FINITE": [[float("nan"), 1], [2, 3], [4, 5], [6, 7]],
    }
    for reason, q in cases.items():
        assert reason in CP.check_quad(q, (1280, 720)), (reason, CP.check_quad(q, (1280, 720)))
    assert CP.check_quad(None, (1280, 720)) == ["NON_FINITE"]          # /1 contract kept
    recs = [_rec(f) for f in range(30)]
    sc = CP.shot_court(recs, (1280, 720), sample_every=1)
    assert sc["status"] == CP.COURT_AVAILABLE and sc["accepted"] == 30
    assert max(abs(a - b) for p, q in zip(sc["quad"], GOOD) for a, b in zip(p, q)) < 0.01
    bad = [_rec(f, quad=cases["FLIPPED"]) for f in range(30)]
    sb = CP.shot_court(bad, (1280, 720), sample_every=1)
    assert sb["status"] == CP.COURT_UNAVAILABLE and sb["reasons"] == [CP.U_ALL_REJECTED]
    assert sb["rejected"]["FLIPPED"] == 30 and sb["quad"] is None


def test_02_no_court_reuse_across_camera_cuts():
    recs = _two_shot_records(shot1_valid=False)
    plan = CP.shot_plan(recs, (1280, 720), "TEST")
    st = {s["shot_id"]: s for s in plan["shots"]}
    assert st[0]["status"] == CP.COURT_AVAILABLE
    assert st[1]["status"] == CP.COURT_UNAVAILABLE and st[1]["reasons"] == [CP.U_NO_VALID]
    courts = CP.court_frames("v", plan)
    assert set(courts) == {0}, "shot 1 must not borrow shot 0's court"
    assert [r["starts_because"] for r in plan["runs"]] == ["START", "CAMERA_CUT"]
    # a second shot with its OWN court gets its own court, never the first one's
    plan2 = CP.shot_plan(_two_shot_records(shot1_quad=OTHER), (1280, 720), "TEST")
    c2 = CP.court_frames("v", plan2)
    assert abs(c2[1].quad[0][0] - OTHER[0][0]) < 0.01 and abs(c2[0].quad[0][0] - GOOD[0][0]) < 0.01
    # through the production entry point, with the flag on: one detector pass per shot,
    # each with only its own frames and its own court
    from streamlit_app.services import contact_stroke_service as CSS
    b = _StubBundle()
    res = _with_flags({"court_policy": "shot_consensus"},
                      lambda: FA.analyse(b, _two_shot_records(shot1_quad=OTHER), {"fps": 30},
                                         frame_geometry=GEOM))
    assert len(b.contact.calls) == 2
    c0, c1 = b.contact.calls
    assert c0["range"] == (0, 59) and c1["range"] == (60, 119)
    assert max(c0["frames"]) <= 59 and min(c1["frames"]) >= 60, "evidence crossed the cut"
    assert abs(c0["court_quad"][0][0] - GOOD[0][0]) < 0.01
    assert abs(c1["court_quad"][0][0] - OTHER[0][0]) < 0.01
    assert [e["camera_shot_id"] for e in res["contact"]["events"]] == [0, 1]
    assert res["contact_flags"]["court_policy_effective"] == "shot_consensus"


def test_03_missing_court_and_safe_abstention():
    from streamlit_app.services import contact_stroke_service as CSS
    recs = [_rec(f, valid=False, shuttle=(640.0, 400.0)) for f in range(60)]
    plan = CP.shot_plan(recs, (1280, 720), "TEST")
    assert plan["shots_with_court"] == 0
    assert plan["shots"][0]["status"] == CP.COURT_UNAVAILABLE
    b = _StubBundle()
    res = _with_flags({"court_policy": "shot_consensus"},
                      lambda: FA.analyse(b, recs, {"fps": 30}, frame_geometry=GEOM))
    assert res["contact"]["state"] == CSS.LAYER_NO_COURT and res["contact"]["events"] == []
    assert res["court_available"] is False and b.contact.calls == [] and b.stroke.calls == []
    assert "rally" in res, "court-free results are preserved, not dropped"
    assert "nothing was borrowed" in res["contact"]["message"]
    # one shot without a court beside one with: only that shot's frames are suppressed
    b2 = _StubBundle()
    res2 = _with_flags({"court_policy": "shot_consensus"},
                       lambda: FA.analyse(b2, _two_shot_records(shot1_valid=False),
                                           {"fps": 30}, frame_geometry=GEOM))
    sup = res2["contact"]["suppressed_runs"]
    assert len(sup) == 1 and sup[0]["shot_id"] == 1 and sup[0]["reasons"] == [CP.U_NO_VALID]
    assert [c["range"] for c in b2.contact.calls] == [(0, 59)]
    # the production default declines the same way it always did
    res3 = CSS.analyse(_StubBundle(), recs, {"fps": 30})
    assert res3["contact"]["state"] == CSS.LAYER_NO_COURT and "contact_flags" not in res3


def test_04_robust_court_aggregation_and_deterministic_output():
    recs = []
    for f in range(60):
        jitter = [[x + (f % 5) - 2, y + (f % 3) - 1] for x, y in GOOD]
        q = [GOOD[3], GOOD[2], GOOD[1], GOOD[0]] if f % 10 == 0 else jitter   # flipped outliers
        recs.append(_rec(f, quad=q))
    a = CP.shot_plan(recs, (1280, 720), "TEST", sample_every=1)
    s = a["shots"][0]
    assert s["status"] == CP.COURT_AVAILABLE
    assert s["rejected"] == {"FLIPPED": 6, "PERSPECTIVE_INVERTED": 6}, s["rejected"]
    assert max(abs(x - y) for p, q in zip(s["quad"], GOOD) for x, y in zip(p, q)) <= 2.0
    shuffled = list(reversed(recs))
    b = CP.shot_plan(shuffled, (1280, 720), "TEST", sample_every=1)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), "order-dependent"
    assert CP.revalidate(GOOD, (1280, 720)) == []
    assert "FLIPPED" in CP.revalidate([GOOD[3], GOOD[2], GOOD[1], GOOD[0]], (1280, 720))
    # the aggregate is revalidated before use: a median that fails is COURT_UNAVAILABLE
    orig = CP.revalidate
    CP.revalidate = lambda quad, wh, video_id="v": ["ROUND_TRIP_FAILED"]
    try:
        c = CP.shot_court(recs, (1280, 720), sample_every=1)
    finally:
        CP.revalidate = orig
    assert c["status"] == CP.COURT_UNAVAILABLE and c["reasons"][0] == CP.U_REVALIDATION


# ==================================================================== 5-9 trajectory
def _traj_recs(points, shot_of=lambda f: 0, t_of=None, conf=0.9):
    out = []
    for f, xy in points:
        out.append(_rec(f, shot=shot_of(f), shuttle=xy, conf=conf,
                        t=None if t_of is None else t_of(f)))
    return out


def test_05_shuttle_fragmentation_and_missing_detections():
    pts = [(f, (100.0 + 10 * f, 300.0)) for f in range(0, 10)]
    pts += [(f, None) for f in (10, 11)]                         # 2 missing -> interpolated
    pts += [(f, (100.0 + 10 * f, 300.0)) for f in range(12, 20)]
    pts += [(f, None) for f in range(20, 26)]                    # 6 missing -> stay MISSING
    pts += [(f, (100.0 + 10 * f, 300.0)) for f in range(26, 30)]
    pts += [(f, None) for f in range(30, 70)]                    # > reset gap -> new fragment
    pts += [(f, (900.0, 300.0)) for f in range(70, 74)]
    tr = ST.build(_traj_recs(pts))
    idx = ST.index(tr)
    assert idx[10]["status"] == ST.INTERPOLATED and idx[11]["status"] == ST.INTERPOLATED
    assert all(idx[f]["status"] == ST.MISSING and idx[f]["x"] is None for f in range(20, 26))
    assert len(tr["fragments"]) == 2 and tr["breaks"][0]["reason"] == "RESET_LONG_GAP"
    d = ST.diagnostics(tr, [15])
    assert d["status_counts"][ST.MISSING] == 46 and d["missing_intervals"]["count"] == 2
    assert d["missing_intervals"]["max_len"] == 40
    # window 7..23: observed 7-9 and 12-19, interpolated 10-11, missing 20-23
    assert d["around_contacts"][0]["observed"] == 11 and \
        d["around_contacts"][0]["interpolated"] == 2


def test_06_observed_versus_interpolated_shuttle_positions():
    pts = [(0, (100.0, 100.0)), (1, None), (2, (120.0, 100.0))]
    tr = ST.build(_traj_recs(pts))
    p1 = ST.point(tr, 1)
    assert p1["status"] == ST.INTERPOLATED and p1["evidence"] is False
    assert abs(p1["x"] - 110.0) < 1e-9 and p1["interpolated_from"] == [0, 2]
    assert ST.point(tr, 0)["evidence"] is True
    near = ST.observed_near(tr, 1, 1)
    assert [p["frame"] for p in near] == [0, 2], "an interpolated point is never evidence"
    # the contract never marks an interpolated frame as an observed shuttle
    run = CP.shot_runs(_traj_recs(pts))[0]
    win = PE.window({r["frame_index"]: r for r in _traj_recs(pts)}, 1, run, None)
    fw = TC.feature_window(1, tr, ST.index(tr), win, run, PE.tracker_state(1, run, FPS), False)
    assert TC.validate(fw) == []
    row = fw["values"][fw["frames"].index(1)]
    assert row[0] == 0.0 and row[1] == 1.0 and fw["masks"][fw["frames"].index(1)][1] is False


def test_07_abrupt_trajectory_changes_around_contacts():
    pts = [(f, (400.0 + 20 * f, 500.0 - 20 * f)) for f in range(0, 10)]       # up-right
    pts += [(f, (580.0 - 20 * (f - 9), 320.0 + 20 * (f - 9))) for f in range(10, 20)]  # back
    tr = ST.build(_traj_recs(pts))
    assert len(tr["fragments"]) == 1, "a hit is not a break"
    apex = ST.point(tr, 9)
    assert apex["direction_change_deg"] is not None and apex["direction_change_deg"] > 170
    for f, xy in pts:                                            # nothing smoothed
        p = ST.point(tr, f)
        assert abs(p["x"] - xy[0]) < 1e-9 and abs(p["y"] - xy[1]) < 1e-9
    # a teleport is not linked: low confidence -> rejected; high confidence -> new fragment
    jump = [(0, (100.0, 100.0)), (1, (110.0, 100.0)), (2, (1200.0 * 1.0, 100.0 + 600.0))]
    low = ST.build(_traj_recs(jump[:2]) + [_rec(2, shuttle=(1200.0, 700.0), conf=0.3)])
    assert ST.point(low, 2)["status"] == ST.REJECTED_JUMP
    high = ST.build(_traj_recs(jump))
    assert ST.point(high, 2)["status"] == ST.OBSERVED and len(high["fragments"]) == 2
    jmax = ST.DEFAULT_CONFIG["max_px_per_frame"]
    assert jmax == 498.63, "pinned to shuttle_temporal_filter.max_px_per_frame"


def test_08_timestamp_gaps_and_duplicate_timestamps():
    def t_of(f):
        return f / 25.0 + (0.4 if f >= 10 else 0.0)              # a 0.4 s gap before frame 10
    pts = [(f, (100.0 + 5 * f, 300.0)) for f in range(20)]
    tr = ST.build(_traj_recs(pts, t_of=t_of))
    starts = [s["starts_because"] for s in tr["segments"]]
    assert starts == ["START", "TIMESTAMP_GAP"], starts
    assert ST.point(tr, 9)["segment"] != ST.point(tr, 10)["segment"]
    dup = _traj_recs(pts[:5]) + [_rec(5, shuttle=(130.0, 300.0), t=4 / FPS)]
    td = ST.build(dup)
    assert td["segments"][-1]["starts_because"] == "DUPLICATE_OR_NONMONOTONIC_TIMESTAMP"
    twice = _traj_recs(pts[:5]) + _traj_recs(pts[2:3])           # duplicate frame index
    assert ST.build(twice)["accounting"]["duplicate_frames_dropped"] == 1
    assert ST.point(tr, 999)["status"] == ST.OUT_OF_RANGE
    assert ST.point(tr, "7")["status"] == ST.OUT_OF_RANGE
    gap = [_rec(f, shuttle=(100.0 + f, 300.0)) for f in (0, 1, 2, 5, 6)]   # missing 3,4
    assert [s["starts_because"] for s in ST.build(gap)["segments"]] == ["START", "FRAME_GAP"]
    assert [r["starts_because"] for r in CP.shot_runs(gap)] == ["START", "FRAME_GAP"]


def test_09_no_shuttle_track_linking_across_camera_cuts():
    pts = [(f, (100.0 + 10 * f, 300.0)) for f in range(10)] + [(10, None)] + \
          [(f, (100.0 + 10 * f, 300.0)) for f in range(11, 20)]
    tr = ST.build(_traj_recs(pts, shot_of=lambda f: 0 if f < 10 else 1))
    assert [s["starts_because"] for s in tr["segments"]] == ["START", "CAMERA_CUT"]
    assert ST.point(tr, 10)["status"] == ST.MISSING, "never interpolated across a cut"
    assert ST.point(tr, 9)["fragment"] != ST.point(tr, 11)["fragment"]
    assert all(p["frame"] >= 10 for p in ST.observed_near(tr, 11, 5))


# ==================================================================== 10-13 players
def _court_frame(quad=GOOD):
    from src.stroke.court_frame import CourtFrame
    return CourtFrame("v", quad, net=None)


def test_10_four_simultaneous_player_tracks():
    top = [(1, (500, 250, 560, 400)), (2, (700, 250, 760, 400))]
    bottom = [(3, (400, 450, 480, 640)), (4, (800, 450, 880, 640))]
    official = _player(9, (20, 50, 60, 150), is_player=None)            # outside the court
    recs = [_rec(f, players=[_player(t, b) for t, b in top + bottom] + [official])
            for f in range(40)]
    by = {r["frame_index"]: r for r in recs}
    run = CP.shot_runs(recs)[0]
    win = PE.window(by, 20, run, _court_frame())
    assert sorted(p["track_id"] for p in win["players"]) == [1, 2, 3, 4]
    assert win["n_plausible"] == 4 and not win["capacity_exceeded"]
    assert {"track_id": 9, "reason": "NOT_PLAUSIBLE"} in win["excluded_tracks"]
    o = win["players"][0]["series"][0]
    assert o["court_status"] == "VALID_SHOT_COURT" and o["court_xy"] is not None
    five = [_rec(f, players=[_player(t, b) for t, b in top + bottom] +
                 [_player(5, (600, 500, 660, 650))]) for f in range(40)]
    w5 = PE.window({r["frame_index"]: r for r in five}, 20, CP.shot_runs(five)[0],
                   _court_frame())
    assert w5["n_plausible"] == 4 and w5["capacity_exceeded"]
    assert any(e["reason"] == "OVER_CAPACITY" for e in w5["excluded_tracks"])
    nocourt = PE.window(by, 20, run, None)
    assert all(o["court_xy"] is None and o["court_status"] == "NO_VALID_COURT_FOR_SHOT"
               for p in nocourt["players"] for o in p["series"])


def test_11_occlusion_overlap_and_track_id_switches():
    recs = []
    for f in range(40):
        a = _player(3, (400, 450, 480, 640), wrist=(470, 470))
        b = _player(4, (450, 450, 530, 640), wrist=(475, 472))           # overlapping boxes
        recs.append(_rec(f, players=[a, b], shuttle=(472.0, 460.0)))
    by = {r["frame_index"]: r for r in recs}
    run = CP.shot_runs(recs)[0]
    win = PE.window(by, 30, run, _court_frame())
    assert all("IDENTITY_SWAP_RISK" in p["flags"] for p in win["players"])
    tr = ST.build(recs)
    att = DA.attribute({"frame": 30, "side": "bottom"}, tr, win,
                       PE.tracker_state(30, run, FPS), True, "v", {})
    assert att["attribution"] == DA.UNKNOWN
    assert DA.U_OVERLAP in att["unknown_reasons"] or DA.U_AMBIGUOUS in att["unknown_reasons"]
    # an id switch: track 3 ends, track 7 starts in the same place - kept as two tracks
    sw = [_rec(f, players=[_player(3 if f < 20 else 7, (400, 450, 480, 640))])
          for f in range(40)]
    ws = PE.window({r["frame_index"]: r for r in sw}, 20, CP.shot_runs(sw)[0], _court_frame())
    assert sorted(p["track_id"] for p in ws["players"]) == [3, 7], "no forced merge"


def test_12_missing_wrist_keypoints_and_pose_masks():
    row = _player(1, (400, 450, 480, 640))                             # wrists conf 0.05
    kp, mask = PE.keypoints(row)
    assert mask["left_wrist"] is False and kp["left_wrist"] is None
    assert mask["left_shoulder"] is True and kp["left_shoulder"] is not None
    nopose = dict(row, pose=None)
    kp2, mask2 = PE.keypoints(nopose)
    assert not any(mask2.values()) and all(v is None for v in kp2.values())
    recs = [_rec(f, players=[_player(1, (400, 450, 480, 640))], shuttle=(470.0, 470.0))
            for f in range(40)]
    by = {r["frame_index"]: r for r in recs}
    run = CP.shot_runs(recs)[0]
    win = PE.window(by, 30, run, _court_frame())
    tr = ST.build(recs)
    att = DA.attribute({"frame": 30, "side": "bottom"}, tr, win,
                       PE.tracker_state(30, run, FPS), True, "v", {})
    assert att["attribution"] == DA.UNKNOWN and DA.U_NO_WRIST in att["unknown_reasons"]
    fw = TC.feature_window(30, tr, ST.index(tr), win, run, PE.tracker_state(30, run, FPS), True)
    assert TC.validate(fw) == [] and not any(m[3] for m in fw["masks"])   # mask.reach all off


def test_13_ambiguous_player_attribution_returns_unknown():
    def recs_for(w4):
        return [_rec(f, players=[_player(3, (300, 450, 380, 650), wrist=(500, 470)),
                                 _player(4, (620, 450, 700, 650), wrist=w4)],
                     shuttle=(510.0, 465.0)) for f in range(60)]
    for w4, expect in (((520, 470), DA.UNKNOWN), ((700, 600), DA.TRACK)):
        recs = recs_for(w4)
        by = {r["frame_index"]: r for r in recs}
        run = CP.shot_runs(recs)[0]
        win = PE.window(by, 50, run, _court_frame())
        att = DA.attribute({"frame": 50, "side": "bottom"}, ST.build(recs), win,
                           PE.tracker_state(50, run, FPS), True, "v", {})
        assert att["attribution"] == expect, (w4, att["unknown_reasons"])
        if expect == DA.UNKNOWN:
            assert DA.U_AMBIGUOUS in att["unknown_reasons"] and att["track_id"] is None
        else:
            assert att["track_id"] == 3 and att["confidence"]["calibrated"] is False
    # the wrong half: a nearer wrist across the net is a SIDE_CONFLICT, not an override
    recs = [_rec(f, players=[_player(1, (500, 200, 560, 330), wrist=(512, 466))],
                 shuttle=(510.0, 465.0)) for f in range(60)]
    run = CP.shot_runs(recs)[0]
    win = PE.window({r["frame_index"]: r for r in recs}, 50, run, _court_frame())
    att = DA.attribute({"frame": 50, "side": "bottom"}, ST.build(recs), win,
                       PE.tracker_state(50, run, FPS), True, "v", {})
    assert att["attribution"] == DA.UNKNOWN and DA.U_SIDE in att["unknown_reasons"]


# ==================================================================== 14-16
def test_14_contact_and_attribution_metrics_are_separate():
    ref = [{"frame": 100, "track_id": 3}, {"frame": 200, "track_id": 4},
           {"frame": 300, "track_id": None}, {"frame": 400, "track_id": 3}]
    pred = [{"frame": 101, "attribution": DA.TRACK, "track_id": 3},
            {"frame": 199, "attribution": DA.TRACK, "track_id": 3},
            {"frame": 300, "attribution": DA.UNKNOWN, "track_id": None},
            {"frame": 600, "attribution": DA.TRACK, "track_id": 4}]
    m = DA.metrics(pred, ref, 5)
    c = m["contact_detection"]
    assert (c["tp"], c["fp"], c["fn"]) == (3, 1, 1) and c["precision"] == 0.75
    a = m["attribution"]
    assert a["matched_reference_contacts_with_known_hitter"] == 2
    assert a["attributed_to_a_track"] == 2 and a["correct"] == 1
    assert a["accuracy_on_attributed"] == 0.5 and m["known_player_coverage"] == 1.0
    lazy = [dict(p, attribution=DA.UNKNOWN, track_id=None) for p in pred]
    ml = DA.metrics(lazy, ref, 5)
    assert ml["contact_detection"] == c, "attribution never changes contact P/R"
    assert ml["known_player_coverage"] == 0.0
    assert ml["attribution"]["accuracy_on_attributed"] is None
    assert ml["attribution"]["accuracy_unknown_counted_wrong"] == 0.0


def test_15_warmup_events_are_excluded_from_scored_intervals():
    from src.contact_events import production_layers as PL
    recs = []
    for f in range(100):
        role = "WARMUP" if f < 40 else ("SCORED" if f < 90 else "CONTEXT")
        recs.append(_rec(f, role=role, shuttle=(640.0, 400.0),
                         players=[_player(1, (400, 450, 480, 640), wrist=(640, 400))]))
    result = {"contact": {"events": [{"frame": 20, "side": "bottom"},
                                     {"frame": 60, "side": "bottom"},
                                     {"frame": 95, "side": "bottom"}]}}
    ctx = PL.Context(recs, {"fps": 30}, result, timebase="TEST")
    out = PL.attribution_layer(ctx)
    assert [r["frame"] for r in out["records"]] == [60]
    assert sorted(e["frame"] for e in out["excluded_not_scored"]) == [20, 95]
    # warm-up state labels
    runs = CP.shot_runs([_rec(f, shot=0 if f < 50 else 1, boundary=(f == 50))
                         for f in range(0, 120)])
    assert PE.tracker_state(20, runs[0], FPS)["state"] == PE.PARTIAL      # video start
    assert PE.tracker_state(49, runs[0], FPS)["state"] == PE.WARM
    assert PE.tracker_state(70, runs[1], FPS)["state"] == PE.REINIT       # 5 frames after cut
    assert PE.tracker_state(110, runs[1], FPS)["state"] == PE.WARM
    mid = CP.shot_runs([_rec(f) for f in range(300, 330)])
    assert PE.tracker_state(320, mid[0], FPS)["state"] == PE.COLD        # starts mid-video
    assert PE.tracker_state(320, mid[0], FPS)["history_s"] == 0.167


def test_16_no_stroke_from_invalid_contact_evidence():
    from streamlit_app.services import contact_stroke_service as CSS
    from src.contact_events import production_layers as PL
    from src.contact_events import stroke_gate as SG
    b = _StubBundle()
    res = _with_flags({"court_policy": "shot_consensus"},
                      lambda: FA.analyse(b, _two_shot_records(shot1_valid=False),
                                          {"fps": 30}, frame_geometry=GEOM))
    assert [c["frame"] for c in b.stroke.calls] == [res["contact"]["events"][0]["frame"]]
    assert all(c["frame"] < 60 for c in b.stroke.calls), "no stroke from the court-less shot"
    assert all(max(c["shuttle_frames"]) < 60 for c in b.stroke.calls), "stroke evidence crossed"
    fake = {"stroke": {"events": [{"frame": 10}, {"frame": 20}, {"frame": 30}]}}
    cands = {"available": True, "candidates": [
        {"frame": 10, "outcome": TC.OUT_UNCERTAIN, "reasons": ["CAMERA_CUT_IN_WINDOW"],
         "detector_probability": 0.9, "tracker_state": "WARM"},
        {"frame": 20, "outcome": TC.OUT_CANDIDATE, "reasons": [],
         "detector_probability": 0.95, "tracker_state": "WARM"}]}
    g = PL.stroke_gate_layer(fake, cands)
    v = {x["frame"]: x["verdict"] for x in g["verdicts"]}
    assert v == {10: "STROKE_BLOCKED", 20: "STROKE_UNVERIFIED", 30: "STROKE_UNVERIFIED"}
    assert fake["stroke"]["events"] == [{"frame": 10}, {"frame": 20}, {"frame": 30}]
    assert g["taxonomy_unchanged"] and tuple(SG.nine_class()) == SG.NINE_EXPECTED
    assert SG.NINE_EXPECTED == ("smash", "drop", "clear", "drive", "lift", "net_shot",
                                "high_serve", "flick_serve", "low_serve")
    _raises(lambda: SG.assert_no_prohibited_mapping({"lift": "clear"}))
    _raises(lambda: TC.train(), TC.GateBlocked, "training refused")


# ==================================================================== 17-20
_BUNDLE = []


def _bundle():
    if not _BUNDLE:
        from streamlit_app.services import contact_stroke_service as CSS
        _BUNDLE.append(CSS.load_models())
    return _BUNDLE[0]


def _digest(res):
    import contact_stroke_baseline as B
    core = {"contact": B._strip(res.get("contact")), "stroke": B._strip(res.get("stroke")),
            "rally": B._strip(res.get("rally")), "events": B._strip(res.get("events"))}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


ALL_ADDITIVE = {"shuttle_trajectory": True, "temporal_contact": True,
                "doubles_attribution": True, "contact_diagnostics": True}


def test_17_disabled_flags_preserve_baseline_outputs():
    import contact_stroke_baseline as B
    from streamlit_app.services import contact_stroke_service as CSS
    base = json.load(open(B.BASE, encoding="utf-8"))["analyse_digests"]
    assert PF.load().is_default, "the shipped flags file must be all defaults"
    PF.override_for_tests(None)
    for aid in B.ANALYSES:
        frames, analysis = SAM.load(aid)
        res = CSS.analyse(_bundle(), frames, analysis)
        assert _digest(res) == base[aid]["sha256"], aid
        # the flagged entry point with every default IS the production analysis
        res0 = FA.analyse(_bundle(), frames, analysis)
        assert _digest(res0) == base[aid]["sha256"], aid + " (entry point, defaults)"
        for r in (res, res0):
            assert not ({"contact_flags", "court_plan", "shuttle_trajectory",
                         "contact_candidates", "doubles_attribution", "contact_diagnostics",
                         "stroke_gate"} & set(r))
        # every additive layer on: production keys still byte-identical
        res2 = _with_flags(ALL_ADDITIVE, lambda: FA.analyse(_bundle(), frames, analysis))
        assert _digest(res2) == base[aid]["sha256"], aid + " (additive layers changed output)"
        for k in ("shuttle_trajectory", "contact_candidates", "doubles_attribution",
                  "contact_diagnostics", "stroke_gate"):
            assert res2[k]["state"] == "OK", (k, res2[k])
        assert res2["contact_candidates"]["served_events_reproduced"] is True
    # each flag alone, and pairs, also leave the production keys untouched (on one fixture)
    frames, analysis = SAM.load(B.ANALYSES[0])
    keys = list(ALL_ADDITIVE)
    combos = [{k: True} for k in keys] + [{a: True, b: True} for i, a in enumerate(keys)
                                           for b in keys[i + 1:]]
    for combo in combos:
        r = _with_flags(combo, lambda: FA.analyse(_bundle(), frames, analysis))
        assert _digest(r) == base[B.ANALYSES[0]]["sha256"], combo
        assert r["contact_flags"]["values"] == {**PF.DEFAULTS, **combo}


def test_18_rollback_and_cache_isolation_across_consecutive_videos():
    import contact_stroke_baseline as B
    from streamlit_app.services import contact_stroke_service as CSS
    base = json.load(open(B.BASE, encoding="utf-8"))["analyse_digests"]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "flags.json")

        def write(flags):
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"schema": PF.FLAGS_VERSION, "flags": flags}, fh)
        # existence alone enables nothing
        write({})
        assert PF.load(path).is_default
        # fail safe: every malformed configuration yields every default
        for bad in ({"court_policy": "best_guess"}, {"doubles_attribution": "true"},
                    {"doubles_attribution": 1}, {"unknown_flag": True}):
            write(bad)
            f = PF.load(path)
            assert f.is_default and f.status == PF.STATUS_FAIL_SAFE, bad
        assert PF.load(os.path.join(d, "missing.json")).status == PF.STATUS_FAIL_SAFE
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        assert PF.load(path).is_default
        # frozen per process: a changed file is not seen until reload (restart)
        write({"court_policy": "shot_consensus", **ALL_ADDITIVE})
        before = PF.reload(path)
        assert before.court_policy == "shot_consensus"
        write({})
        assert PF.current().court_policy == "shot_consensus", "the snapshot must not drift"
        # consecutive videos under the experimental flags: A, B, A gives A twice the same
        fa, aa = SAM.load(B.ANALYSES[0])
        fb, ab = SAM.load(B.ANALYSES[1])
        r1 = FA.analyse(_bundle(), fa, aa)
        FA.analyse(_bundle(), fb, ab)
        r3 = FA.analyse(_bundle(), fa, aa)

        def strip(r):
            return json.dumps(B._strip(r), sort_keys=True, default=str)
        assert strip(r1) == strip(r3), "state leaked from one video into the next"
        assert r1["contact_flags"]["fingerprint"] == before.fingerprint
        # rollback: defaults restored -> the production digests again, no experimental key
        after = PF.reload(path)
        assert after.is_default
        r4 = FA.analyse(_bundle(), fa, aa)
        assert _digest(r4) == base[B.ANALYSES[0]]["sha256"] and "contact_flags" not in r4
    PF.override_for_tests(None)
    # the production service imports nothing of the package; the entry point with the
    # defaults imports only the flags, never the experimental layers
    code = ("import sys,json; sys.path.insert(0, %r); sys.path.insert(0, %r);"
            "import contact_stroke_baseline as B;"
            "from streamlit_app.services import contact_stroke_service as CSS;"
            "f,a=B._load(B.ANALYSES[0]); CSS.analyse(None, f, a); CSS.court_frame_for('v', f);"
            "m1=sorted(m for m in sys.modules if m.startswith('src.contact_events'));"
            "from src.contact_events import flagged_analysis as FA; FA.analyse(None, f, a);"
            "m2=sorted(m for m in sys.modules if m.startswith('src.contact_events'));"
            "print(json.dumps([m1, m2]))") % (ROOT, os.path.join(ROOT, "scripts"))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop(PF.ENV, None)
    p = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True,
                       text=True, cwd=ROOT, env=env, timeout=300)
    m1, m2 = json.loads(p.stdout.strip().splitlines()[-1])
    assert m1 == [], m1
    assert "src.contact_events.production_layers" not in m2, m2
    assert "src.contact_events.shot_court_analysis" not in m2, m2


def test_19_no_raw_player_names_or_file_paths_leak():
    import contact_stroke_baseline as B
    from streamlit_app.services import contact_stroke_service as CSS
    raw = "Jane Q Player-Match-Final"
    recs = [_rec(f, players=[_player(1, (400, 450, 480, 640), wrist=(470, 470))],
                 shuttle=(472.0, 466.0)) for f in range(60)]
    run = CP.shot_runs(recs)[0]
    win = PE.window({r["frame_index"]: r for r in recs}, 40, run, _court_frame())
    att = DA.attribute({"frame": 40, "side": "bottom"}, ST.build(recs), win,
                       PE.tracker_state(40, run, FPS), True, raw, {})
    blob = json.dumps([att, PE.compact(win), win], default=str)
    assert raw not in blob and "stable_player_id" not in blob and "Jane" not in blob
    assert att["candidate_event_id"].startswith("ce_")
    f = PF.Flags(PF.DEFAULTS, os.path.join("C:\\Users", "someone", "flags.json"), PF.STATUS_LOADED)
    assert f.describe()["source"] == "flags.json"
    # the experimental blocks of a real result carry no file name or path
    frames, analysis = SAM.load(B.ANALYSES[0])
    vid = frames[0]["video_id"]
    res = _with_flags(ALL_ADDITIVE, lambda: FA.analyse(_bundle(), frames, analysis))
    exp = {k: res[k] for k in ("shuttle_trajectory", "contact_candidates",
                               "doubles_attribution", "contact_diagnostics", "stroke_gate",
                               "contact_flags")}
    eblob = json.dumps(exp, default=str)
    assert vid not in eblob and ".mp4" not in eblob.lower() and ":\\" not in eblob
    # the doubles trial results (when produced) are pseudonymous too
    import doubles_contact_trial_run as R
    _raises(lambda: R.check_private({"x": "from Some-Match.mp4"}, []), SystemExit, "path")
    _raises(lambda: R.check_private({"x": "Rankireddy vs Liu"}, ["Rankireddy"]), SystemExit,
            "raw name")
    folder = os.path.join(ROOT, "outputs", "contact_stroke", "trial", "doubles_results")
    names = R.known_raw_names()
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        R.check_private(json.load(open(os.path.join(folder, name), encoding="utf-8")), names)


def test_20_frozen_contracts_and_regression_fixtures_unchanged():
    import contact_stroke_baseline as B
    base = json.load(open(B.BASE, encoding="utf-8"))
    authorised = B.authorised_files()               # only APPLIED owner authorisations
    assert "streamlit_app/services/contact_stroke_service.py" not in authorised
    for p, h in base["files"].items():
        if p in authorised:
            continue
        assert B.sha(p) == h, f"frozen file changed: {p}"
    # the frozen stroke pipeline fingerprint hashes contact_stroke_service.py byte for byte, and
    # the frozen external-validation model manifest fails closed on any drift
    from src.external_validation import common as K
    from src.external_validation import manifest as MF
    if os.path.exists(K.MANIFEST):
        MF.verify(json.load(open(K.MANIFEST, encoding="utf-8")))
    for p in ("STROKE_LABEL_SPECIFICATION.json", "config/stroke_taxonomy.production.json",
              "CONTACT_GROUND_TRUTH_FINAL.json", "config/unified_pipeline.yaml",
              "outputs/contact_models/contact_offline_h15_tcn_E_full.pt",
              "outputs/stroke_models/BFMD_offline_tcn.pt"):
        assert p in base["files"], p
    sha = hashlib.sha256(open(os.path.join(ROOT, "outputs", "contact_stroke", "eval",
                                           "final_runs.jsonl"), "rb").read()).hexdigest()
    assert sha == "fd7900c2cbdff947049f7c47f1c99565851efcdeede1addf404decacd3ff7ca2", \
        "the consumed final evaluation record changed"
    plan = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval",
                        "contact_evaluation_plan.v1.json")
    assert hashlib.sha256(open(plan, "rb").read()).hexdigest().startswith("0c6b10988493")
    from src.contact_events import data_usage as DU
    assert DU.verify_chain() == []
    import yaml
    ident = yaml.safe_load(open(os.path.join(ROOT, "config", "player_identity.yaml"),
                                encoding="utf-8"))
    assert ident["player_identity"]["mode"] == "legacy"
    hyb = yaml.safe_load(open(os.path.join(ROOT, "config", "hybrid_identity.yaml"),
                              encoding="utf-8"))
    assert hyb["persistent_identity"]["enabled"] is False
    assert PF.load().is_default and PF.DEFAULTS["court_policy"] == "production_first_valid"
    # the trajectory thresholds are the documented temporal-filter values, not new ones
    y = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                            encoding="utf-8"))["shuttle_temporal_filter"]
    assert ST.DEFAULT_CONFIG["max_px_per_frame"] == y["max_px_per_frame"]
    assert ST.DEFAULT_CONFIG["max_interp_missing_frames"] == y["max_gap_frames"]
    assert ST.DEFAULT_CONFIG["reset_gap_frames"] == y["reset_gap_frames"]
    assert ST.DEFAULT_CONFIG["reject_below_confidence"] == y["reject_below_confidence"]
    from streamlit_app.services import contact_stroke_service as CSS
    assert (PE.IN_COURT_X, PE.IN_COURT_Y) == (CSS.IN_COURT_X, CSS.IN_COURT_Y)
    assert not os.path.exists(os.path.join(ROOT, "outputs", "contact_models",
                                           "contact_temporal_contract_v1.pt"))


def test_21_doubles_trial_view_labels_unknown_and_shows_no_names():
    from streamlit.testing.v1 import AppTest
    d = tempfile.mkdtemp()
    doc = {"trial_id": "t1", "video": "sha256:abcdef123456", "source_kind": "TEST",
           "timebase": {"timing_class": "VFR_OR_GAPS",
                        "gaps_inside_scored_interval": [{"before_index": 441, "gap_s": 0.2}]},
           "trial_tracker_state": {"state": "WARM"},
           "court_plan": {"shots_with_court": 1, "shots": [
               {"shot_id": 0, "status": "COURT_AVAILABLE", "frames": 40, "accepted": 12,
                "rejected": {"FLIPPED": 2}, "reasons": []},
               {"shot_id": 1, "status": "COURT_UNAVAILABLE", "frames": 10, "accepted": 0,
                "rejected": {}, "reasons": ["NO_VALID_COURT_IN_SHOT"]}]},
           "contacts": [{"frame": 450, "timestamp_s_pts": 17.97, "camera_shot_id": 0,
                         "timestamp_s_index_over_fps": 18.2, "confidence": 0.93,
                         "role": "SCORED", "scored": True}],
           "contact_candidates": {"candidates": [{"frame": 450, "outcome": "CONTACT_UNCERTAIN",
                                                  "reasons": ["SPARSE_SHUTTLE_EVIDENCE"],
                                                  "tracker_state": "WARM"}]},
           "doubles_attribution": {"summary": {"attributed_to_a_track": 0, "unknown": 1,
                                               "known_player_coverage": 0.0},
                                   "records": [{"frame": 450, "timestamp_s": 17.97,
                                                "attribution": "UNKNOWN", "track_id": None,
                                                "confidence": {"value": None},
                                                "uncertainty_status": "UNRESOLVED",
                                                "unknown_reasons": ["AMBIGUOUS_NEAREST_PLAYERS"],
                                                "missing_evidence": [],
                                                "players_in_window": 4,
                                                "tracker_state": {"state": "WARM"},
                                                "court": {"available": True}}]},
           "diagnostics": {"trajectory_points": [[449, "OBSERVED", 10.0, 20.0, 0, 0],
                                                 [450, "INTERPOLATED", 11.0, 21.0, 0, 0]],
                           "versions": {"trajectory": ST.TRAJECTORY_VERSION}},
           "shuttle_trajectory": {"status_counts": {"OBSERVED": 1}},
           "player_tracks": [[450, 3, 1, 2, 3, 4, "detected", True, True]],
           "frames": [[449, 17.93, 0, "SCORED"], [450, 17.97, 0, "SCORED"]],
           "stroke_gate": {"verdicts": [{"frame": 450, "verdict": "STROKE_BLOCKED",
                                         "reason": "CONTACT_EVIDENCE_INSUFFICIENT"}],
                           "taxonomy_unchanged": True},
           "flags": {"fingerprint": "abc", "values": {"court_policy": "shot_consensus"}}}
    json.dump(doc, open(os.path.join(d, "t1.json"), "w"))
    os.environ["CONTACT_DOUBLES_TRIAL_RESULTS"] = d
    try:
        at = AppTest.from_file(os.path.join(ROOT, "trial_apps", "contact_trial_app.py"),
                               default_timeout=60)
        at.run()
        at.sidebar.radio[0].set_value("Doubles contact layers").run()
    finally:
        os.environ.pop("CONTACT_DOUBLES_TRIAL_RESULTS", None)
    assert not at.exception, at.exception
    text = " ".join([e.value for e in at.error] + [e.value for e in at.warning]
                    + [c.value for c in at.caption])
    assert "UNVERIFIED" in text and "Timestamp gap" in text and "not an accuracy" in text
    tables = [t.value for t in at.dataframe]
    att = next(t for t in tables if "Why unknown" in t.columns)
    assert list(att["Player"]) == ["UNKNOWN"] and list(att["Label"]) == ["UNVERIFIED"]
    court = next(t for t in tables if "Unavailable because" in t.columns)
    assert "NO_VALID_COURT_IN_SHOT" in list(court["Unavailable because"])
    assert ".mp4" not in str(at) and "stable_player_id" not in str(at)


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
