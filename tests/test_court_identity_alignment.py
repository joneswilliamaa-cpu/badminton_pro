"""
Tests for court alignment (court_alignment/1) and the aligned contact -> player bridge
(contact_identity_alignment/1): camera cuts, changing frame dimensions, clipped courts, invalid
homographies, corner-order permutations, missing identity, within-shot inconsistency, consensus,
one court for every consumer, determinism, and the default-off guarantee.

    python tests/test_court_identity_alignment.py      (or pytest)
"""
from __future__ import annotations

import itertools
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                        # noqa: E402

from src.contact_events import court_alignment as CAL                  # noqa: E402
from src.contact_events import court_policy as CP                      # noqa: E402
from src.contact_events import identity_alignment as IAL               # noqa: E402
from src.contact_events import production_flags as PF                  # noqa: E402

_PASSED, _FAILED = [], []
GOOD = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
OTHER = [[300.0, 300.0], [980.0, 300.0], [1180.0, 700.0], [100.0, 700.0]]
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


def _rec(f, shot=0, quad=GOOD, hom=None, valid=True, players=(), boundary=False):
    h = hom if hom is not None else (_hom_for(quad) if quad is not None else None)
    return {"frame_index": f, "timestamp_seconds": f / 30.0,
            "shot": {"shot_id": shot, "is_boundary": boundary},
            "court": {"valid": bool(valid and h is not None), "homography_image_to_court": h},
            "players": list(players), "rackets": [],
            "shuttle": {"bbox": [637, 397, 643, 403], "confidence": 0.9}}


def _two_shots(q0=GOOD, q1=OTHER, v1=True, n=30):
    return ([_rec(f, 0, q0) for f in range(n)]
            + [_rec(f, 1, q1, valid=v1, boundary=(f == n)) for f in range(n, 2 * n)])


def _close(a, b, tol=0.01):
    return max(abs(x - y) for p, q in zip(a, b) for x, y in zip(p, q)) < tol


# ==================================================================== tests
def test_01_disabled_by_default_and_fail_safe():
    assert CAL.load_config().enabled is False, "the shipped alignment config must be off"
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "a.json")
        for bad in ({"schema": CAL.CONFIG_SCHEMA, "enabled": "true"},
                    {"schema": CAL.CONFIG_SCHEMA, "enabled": True, "x": 1},
                    {"schema": "other/1", "enabled": True}, "{nope", "[]"):
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(bad if isinstance(bad, str) else json.dumps(bad))
            c = CAL.load_config(p)
            assert c.enabled is False and c.status == "CONFIG_ERROR_FAIL_SAFE", bad
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"schema": CAL.CONFIG_SCHEMA}, fh)
        assert CAL.load_config(p).enabled is False, "existence alone enables nothing"
        assert CAL.load_config(os.path.join(d, "missing.json")).enabled is False
    from streamlit_app.services import contact_analysis_router as CAR
    CAL.override_for_tests(None)
    off = CAR.alignment_decision(PF.override_for_tests({"court_policy": "shot_consensus"}))
    assert off["applied"] is False and off["reason"] == "DISABLED"
    CAL.override_for_tests(True)
    try:
        wrong = CAR.alignment_decision(PF.override_for_tests({"shuttle_trajectory": True}))
        right = CAR.alignment_decision(PF.override_for_tests({"court_policy": "shot_consensus"}))
    finally:
        CAL.override_for_tests(None)
        PF.override_for_tests(None)
    assert wrong["applied"] is False and wrong["reason"] == "REQUIRES_COURT_POLICY_SHOT_CONSENSUS"
    assert right["applied"] is True


def test_02_camera_cuts_scope_every_court_to_its_own_shot():
    prov = CAL.build(_two_shots(), G, None, "v")
    c0, i0 = prov.court_at(5)
    c1, i1 = prov.court_at(45)
    assert _close(c0.quad, GOOD) and _close(c1.quad, OTHER)
    assert (i0["shot_id"], i1["shot_id"]) == (0, 1) and i0["fingerprint"] != i1["fingerprint"]
    none, info = prov.court_at(500)
    assert none is None and info["reasons"] == [CAL.A_NO_RUN]
    # a shot without a valid court never inherits the previous shot's court (no stale geometry)
    stale = CAL.build(_two_shots(v1=False), G, None, "v")
    c, info = stale.court_at(45)
    assert c is None and info["status"] == CAL.ABSTAIN and info["reasons"] == [CAL.A_NO_VALID]
    # a frame-index gap: frames inside the gap belong to no run
    gap = [_rec(f) for f in range(0, 20)] + [_rec(f) for f in range(40, 60)]
    gp = CAL.build(gap, G, None, "v")
    assert gp.court_at(30)[0] is None and gp.court_at(30)[1]["reasons"] == [CAL.A_NO_RUN]
    assert gp.court_at(45)[0] is not None


def test_03_changing_frame_dimensions_are_caught_per_shot():
    small = {"bbox": [600, 400, 700, 600], "provenance": "detected"}
    big = {"bbox": [1500, 600, 1900, 1070], "provenance": "detected"}  # a 1920x1080 frame
    recs = ([_rec(f, 0, GOOD, players=[small]) for f in range(30)]
            + [_rec(f, 1, OTHER, players=[big], boundary=(f == 30)) for f in range(30, 60)])
    prov = CAL.build(recs, G, None, "v")
    s = {x["shot_id"]: x for x in prov.shots}
    assert s[0]["status"] == CAL.ALIGNED
    assert s[1]["status"] == CAL.ABSTAIN and s[1]["reasons"] == [CAL.A_SHOT_FRAME]
    # no valid size at all: every shot abstains; nothing is assumed
    for geom in (None, {"width": 0, "height": 720, "source": "TEST"},
                 {"status": "UNAVAILABLE", "reasons": ["VIDEO_NOT_AVAILABLE"]}):
        p = CAL.build(_two_shots(), geom, None, "v")
        assert all(x["status"] == CAL.ABSTAIN and x["reasons"][0] == CAL.A_FRAME_SIZE
                   for x in p.shots), geom
    # the same court at 1920x1080 with the quad scaled: aligned, decided on its own frame
    scaled = [[x * 1.5, y * 1.5] for x, y in GOOD]
    p = CAL.build([_rec(f, 0, scaled) for f in range(30)],
                  {"width": 1920, "height": 1080, "source": "TEST"}, None, "v")
    assert p.shots[0]["status"] == CAL.ALIGNED and _close(p.shots[0]["quad"], scaled)


def test_04_a_clipped_court_is_accepted_and_flagged():
    clipped = [[380.0, 320.0], [900.0, 320.0], [1150.0, 800.0], [130.0, 800.0]]   # y 800 > 720
    p = CAL.build([_rec(f, 0, clipped) for f in range(30)], G, None, "v")
    s = p.shots[0]
    assert s["status"] == CAL.ALIGNED and "COURT_EXTENDS_BEYOND_FRAME" in s["flags"]
    inside = CAL.build([_rec(f, 0, GOOD) for f in range(30)], G, None, "v").shots[0]
    assert inside["flags"] == []


def test_05_invalid_homographies_are_rejected():
    inv = np.array([[1.0, 0.0, 1.0], [0.0, 1.0, 1.0], [1.0, 1.0, 0.0]])   # maps (0,0) to w = 0
    at_infinity = np.linalg.inv(inv).tolist()
    for hom in ([[0.0] * 3] * 3, [[float("nan")] * 3] * 3, [[1.0, 0.0], [0.0, 1.0]],
                at_infinity, [[1e-300, 0, 0], [0, 1e-300, 0], [0, 0, 1e-300]]):
        assert CP.check_quad(CP.quad_from_homography(hom), (1280, 720)), hom
        p = CAL.build([_rec(f, 0, hom=hom) for f in range(30)], G, None, "v")
        s = p.shots[0]
        assert s["status"] == CAL.ABSTAIN and s["reasons"] == [CAL.A_ALL_REJECTED], (hom, s)
    # a mirrored court (left/right swapped by the homography) is rejected too
    mirrored = [GOOD[1], GOOD[0], GOOD[3], GOOD[2]]
    s = CAL.build([_rec(f, 0, mirrored) for f in range(30)], G, None, "v").shots[0]
    assert s["status"] == CAL.ABSTAIN and "MIRRORED" in s["rejected"]


def test_06_every_non_canonical_corner_order_is_rejected():
    accepted = [perm for perm in itertools.permutations(range(4))
                if not CP.check_quad([GOOD[i] for i in perm], (1280, 720))]
    assert accepted == [(0, 1, 2, 3)], accepted
    # and on other shapes: a narrow far court, a portrait frame, a wide-angle court
    for quad, wh in (([[560.0, 300.0], [720.0, 300.0], [900.0, 700.0], [380.0, 700.0]],
                      (1280, 720)),
                     ([[260.0, 500.0], [460.0, 500.0], [520.0, 710.0], [200.0, 710.0]],
                      (720, 1280)),
                     (OTHER, (1280, 720))):
        ok = [perm for perm in itertools.permutations(range(4))
              if not CP.check_quad([quad[i] for i in perm], wh)]
        assert ok == [(0, 1, 2, 3)], (quad, ok)


class _FakeResolution:
    players = ["P1"]

    def label(self, pid):
        return "Player 1"

    def event_contract(self, track, frame):
        return {"player_id": "P1", "player_identity_confidence": 0.9,
                "identity_state": "RESOLVED", "track_segment_id": None}


def _result(frames):
    return {"video_id": "v", "contact": {"events": [
        {"frame": f, "player_id": "PLAYER_02", "side": "bottom",
         "association_method": "chain_viterbi"} for f in frames]},
        "stroke": {"events": [{"frame": f} for f in frames]},
        "events": [{"frame_id": f} for f in frames],
        "rally": {"rallies": [{"sequence": [{"frame": f} for f in frames]}]}}


def test_07_missing_identity_and_abstention_are_explicit():
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import player_identity_service as PIDS
    recs = _two_shots(v1=False)
    prov = CAL.build(recs, G, None, "v")
    orig_res, orig_track = PIDS.resolution, CID.track_at_contact
    seen = []
    try:
        PIDS.resolution = lambda analysis: None
        out = IAL.apply(_result([10, 45]), recs, {}, prov)
        assert out["identity_alignment"]["status"] == "NO_IDENTITY_RESOLUTION"
        assert all("persistent_player_id" not in r for r in out["contact"]["events"])
        PIDS.resolution = lambda analysis: _FakeResolution()

        def track(row, court, poses, shuttle):
            seen.append((row["frame"], [list(map(float, p)) for p in court.quad]))
            return 7
        CID.track_at_contact = track
        res = _result([10, 45])
        out = IAL.apply(res, recs, {}, prov)
    finally:
        PIDS.resolution, CID.track_at_contact = orig_res, orig_track
    ok, abst = out["contact"]["events"]
    assert ok["persistent_player_id"] == "P1" and ok["track_id"] == 7
    assert ok["court_alignment"]["shot_id"] == 0 and ok["court_alignment"]["fingerprint"]
    assert abst["persistent_player_id"] is None and abst["track_id"] is None
    assert abst["identity_state"] == "ALIGNMENT_ABSTAINED:" + CAL.A_NO_VALID
    assert [f for f, _ in seen] == [10], "no lookup may run without an aligned court"
    assert _close(seen[0][1], GOOD)
    assert res["contact"]["events"][0]["player_id"] == "PLAYER_02", "input not mutated"
    assert out["stroke"]["events"][1]["identity_state"].startswith("ALIGNMENT_ABSTAINED")
    assert out["rally"]["rallies"][0]["sequence"][0]["hitter_player_id"] == "P1"
    assert out["identity_alignment"]["validated"] is False


def test_08_a_court_inconsistent_within_a_shot_abstains():
    shifted = [[x + 100.0, y] for x, y in GOOD]          # the camera panned inside the shot
    recs = [_rec(f, 0, GOOD if (f // 3) % 2 == 0 else shifted) for f in range(60)]
    s = CAL.build(recs, G, None, "v").shots[0]
    assert s["status"] == CAL.ABSTAIN and s["reasons"] == [CAL.A_INCONSISTENT], s
    assert s["dispersion_m"]["median"] > CAL.CONSISTENCY_TOLERANCE_M
    jitter = [_rec(f, 0, [[x + (f % 5) - 2, y + (f % 3) - 1] for x, y in GOOD])
              for f in range(60)]
    s = CAL.build(jitter, G, None, "v").shots[0]
    assert s["status"] == CAL.ALIGNED and s["dispersion_m"]["median"] <= 0.5
    assert CAL.CONSISTENCY_TOLERANCE_M == 0.5, "the court layer's own 50 cm residual bound"


def test_09_too_few_agreeing_candidates_is_ambiguous():
    s = CAL.build([_rec(f, 0, GOOD) for f in range(6)], G, None, "v").shots[0]
    assert s["accepted"] == 2 and s["status"] == CAL.ABSTAIN
    assert s["reasons"] == [CAL.A_AMBIGUOUS]
    s = CAL.build([_rec(f, 0, GOOD) for f in range(9)], G, None, "v").shots[0]
    assert s["accepted"] == 3 and s["status"] == CAL.ALIGNED


class _StubContact:
    half, nms_window = 15, 6

    def __init__(self):
        self.calls = []

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps,
                     frame_range=None, **_kw):
        lo, hi = frame_range
        self.calls.append({"range": (lo, hi), "quad": [list(map(float, p)) for p in court.quad]})
        f = (lo + hi) // 2
        ev = {"frame": f, "probability": 0.95, "side": "bottom", "side_geometric": "bottom",
              "player_index": None, "player_id": None, "player_confidence": 0.5,
              "association_method": "chain_viterbi", "support": 3, "span": [f - 1, f + 1]}
        return {"events": [ev], "threshold": 0.8, "threshold_level": "event",
                "threshold_selected_on": "validation", "frames_scored": hi - lo + 1,
                "frames_not_scored": {}, "candidate_frames": 3, "association_method": "chain",
                "association_outcomes": {}, "association": {"chains": []}}


class _StubBundle:
    contact_error = stroke_error = None
    stroke = None
    stroke_describe: dict = {}
    contact_describe: dict = {}
    stroke_labels: list = []

    def __init__(self):
        self.contact = _StubContact()

    def describe(self):
        return {}


def test_10_one_aligned_court_reaches_every_consumer():
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import player_identity_service as PIDS
    recs = _two_shots()
    bundle = _StubBundle()
    seen = []
    orig = (CAR.decoded_frame_geometry, PIDS.resolution, CID.track_at_contact)
    CAR.decoded_frame_geometry = lambda analysis: G
    PIDS.resolution = lambda analysis: _FakeResolution()
    CID.track_at_contact = lambda row, court, poses, shuttle: (
        seen.append((row["frame"], [list(map(float, p)) for p in court.quad])) or 3)
    CAL.override_for_tests(True)
    CAR.override_for_tests(CAR.FLAGGED)
    PF.override_for_tests({"court_policy": "shot_consensus", "doubles_attribution": True})
    try:
        out = CAR.run(bundle, recs, {"fps": 30, "video_id": "Some Player Name"}, {})
    finally:
        CAR.decoded_frame_geometry, PIDS.resolution, CID.track_at_contact = orig
        CAL.override_for_tests(None)
        CAR.override_for_tests(None)
        PF.override_for_tests(None)
    q = {s["shot_id"]: s["quad"] for s in out["court_alignment"]["shots"]}
    d0, d1 = bundle.contact.calls
    assert _close(d0["quad"], q[0]) and _close(d1["quad"], q[1]), "detector used another court"
    assert [f for f, _ in seen] == [e["frame"] for e in out["contact"]["events"]]
    for (f, quad), e in zip(seen, out["contact"]["events"]):
        assert _close(quad, q[e["camera_shot_id"]]), "identity used another court"
        assert e["court_alignment"]["shot_id"] == e["camera_shot_id"]
    plan_quads = {s["shot_id"]: s["quad"] for s in out["court_plan"]["shots"]}
    assert all(_close(plan_quads[k], q[k]) for k in q), "attribution reads the plan"
    assert out["court_plan"]["aligned_by"] == CAL.ALIGNMENT_VERSION
    assert out["contact_flags"]["court_alignment"]["applied"] is True
    assert out["court_identity_consistency"]["status"] == CAR.ALIGNED
    assert out["doubles_attribution"]["identity_alignment"].startswith("ALIGNED")
    mon = json.dumps(out["contact_monitoring"])
    assert "Some Player Name" not in mon and out["contact_monitoring"]["video"].startswith("vid_")


def test_11_deterministic_and_order_independent():
    recs = _two_shots()
    a = CAL.build(recs, G, None, "v").describe()
    b = CAL.build(list(reversed(recs)), G, None, "v").describe()
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_12_without_alignment_the_legacy_bridge_is_used_unchanged():
    from streamlit_app.services import contact_analysis_router as CAR
    from streamlit_app.services import contact_identity_service as CID
    called = []
    orig_apply, orig_geom = CID.apply, CAR.decoded_frame_geometry
    CID.apply = lambda result, frames, analysis: called.append(True) or result
    CAR.decoded_frame_geometry = lambda analysis: G
    CAR.override_for_tests(CAR.FLAGGED)
    PF.override_for_tests({"court_policy": "shot_consensus"})
    try:
        out = CAR.run(_StubBundle(), _two_shots(), {"fps": 30}, {})
    finally:
        CID.apply, CAR.decoded_frame_geometry = orig_apply, orig_geom
        CAR.override_for_tests(None)
        PF.override_for_tests(None)
    assert called == [True], "the legacy contact_identity_service bridge must run"
    assert "identity_alignment" not in out and "court_alignment" not in out
    assert out["contact_flags"]["court_alignment"]["reason"] == "DISABLED"
    assert out["court_identity_consistency"]["status"] != CAR.ALIGNED
    assert out["court_plan"].get("aligned_by") is None
    # the identity service itself is byte-identical to its pre-round capture
    import contact_stroke_baseline as B
    before = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "dashboard_wiring",
                                         "protected_before.json"), encoding="utf-8"))
    rel = "streamlit_app/services/contact_identity_service.py"
    assert B.sha(rel) == before["protected_sha256"][rel]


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
