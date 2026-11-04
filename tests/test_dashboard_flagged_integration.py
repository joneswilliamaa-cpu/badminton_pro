"""
Tests for the dashboard wiring of the flagged contact analysis (Option A): the coach view routes
through streamlit_app/services/contact_analysis_router.py, legacy by default.

The brief's twelve required tests are test_01 .. test_12; the frame-dimension cases (1280x720,
1920x1080, portrait, invalid metadata, decoded video) are in test_09. The real served checkpoints
and the three stored production analyses are used where output equivalence is the point.

    python tests/test_dashboard_flagged_integration.py      (or pytest)
"""
from __future__ import annotations

import ast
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

from streamlit_app.services import video_eligibility_service as _VE       # noqa: E402
# this file generates its clips in the temp folder; no footage is read
_CLIPS = tempfile.mkdtemp(prefix="flagged_clips_")      # this module's generated clips, and only them
_VE.register_synthetic_dir(_CLIPS)
import contact_stroke_baseline as B                                       # noqa: E402
import stored_analysis_media as SAM                                       # noqa: E402
from src.contact_events import court_policy as CP                      # noqa: E402
from src.contact_events import production_flags as PF                  # noqa: E402
from streamlit_app.services import contact_analysis_router as CAR      # noqa: E402

SAM.install()       # the three stored analyses load with synthetic stand-ins for their videos
for _aid in SAM.STAND_IN_SIZE:      # each stand-in is a generated clip, named as one by its own path
    _VE.register_synthetic(SAM.stand_in_clip(_aid))

_PASSED, _FAILED = [], []
CSS_SHA = "6aa2a68c0745b745e0a37bb43c6aa18f8335fe5647f17c466185c9a11da90575"
BEFORE = os.path.join(ROOT, "outputs", "contact_stroke", "dashboard_wiring",
                      "protected_before.json")
ALL_ADDITIVE = {"shuttle_trajectory": True, "temporal_contact": True,
                "doubles_attribution": True, "contact_diagnostics": True}
SMALL = [[540.0, 300.0], [740.0, 300.0], [800.0, 510.0], [480.0, 510.0]]   # 54,600 px^2


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


def _view():
    from streamlit_app.dashboard.views import contact_stroke as V
    return V


def _ctx(aid):
    from streamlit_app.services import dashboard_state as DSTATE
    from streamlit_app.services import pipeline_service as PS
    analysis = PS.load_analysis(aid)            # media replaced: SAM.install(), below the imports
    return {"analysis": analysis, "key": DSTATE.cache_key(analysis), "labels": {}}


def _strip(r):
    return json.dumps(B._strip(r), sort_keys=True, default=str)


def _digest(res):
    core = {k: B._strip(res.get(k)) for k in ("contact", "stroke", "rally", "events")}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()


def _with(route=None, flags=None, fn=None):
    CAR.override_for_tests(route)
    PF.override_for_tests(flags)
    try:
        return fn()
    finally:
        CAR.override_for_tests(None)
        PF.override_for_tests(None)


def _clear():
    V = _view()
    V._analysis.clear()
    V._flagged_analysis.clear()


def _legacy_reference(aid):
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    from streamlit_app.services import pipeline_service as PS
    analysis = PS.load_analysis(aid)
    frames = PS.frame_records(aid)
    return CID.apply(CSS.analyse(_view()._models(), frames, analysis, {}), frames, analysis)


def _hom_for(quad):
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    from src.stroke.court_frame import _homography
    court = [[0.0, 0.0], [COURT_WIDTH_M, 0.0], [COURT_WIDTH_M, COURT_LENGTH_M],
             [0.0, COURT_LENGTH_M]]
    return _homography(quad, court).tolist()


def _recs(quad, n=30, players=()):
    return [{"frame_index": f, "timestamp_seconds": f / 30.0,
             "shot": {"shot_id": 0, "is_boundary": False},
             "court": {"valid": True, "homography_image_to_court": _hom_for(quad)},
             "players": list(players), "rackets": [], "shuttle": None} for f in range(n)]


# ==================================================================== 1-4
def test_01_all_flags_disabled_uses_the_legacy_path():
    assert CAR.load().route == CAR.LEGACY, "the shipped integration file must route legacy"
    assert PF.load().is_default, "the shipped flags must be the defaults"
    CAR.override_for_tests(None)
    PF.override_for_tests(None)
    d = CAR.decide()
    assert d["route"] == CAR.LEGACY and d["reason"] == "ROUTE_LEGACY"
    V = _view()
    orig_run, orig_flagged = CAR.run, V._flagged_result
    CAR.run = lambda *a, **k: (_ for _ in ()).throw(AssertionError("flagged route used"))
    V._flagged_result = lambda *a, **k: (_ for _ in ()).throw(AssertionError("flagged used"))
    try:
        _clear()
        res = V._result(_ctx(B.ANALYSES[0]))
    finally:
        CAR.run, V._flagged_result = orig_run, orig_flagged
    assert "contact_flags" not in res and "court_identity_consistency" not in res
    # rendering the legacy route loads no experimental module at all
    code = ("import sys,json; sys.path.insert(0,%r); sys.path.insert(0,%r);"
            "import test_dashboard_flagged_integration as T;"
            "from streamlit_app.dashboard.views import contact_stroke as V;"
            "V._result(T._ctx(T.B.ANALYSES[0]));"
            "print(json.dumps(sorted(m for m in sys.modules if m.startswith('src.contact_events'))))"
            ) % (ROOT, os.path.join(ROOT, "tests"))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for k in (PF.ENV, CAR.ENV):
        env.pop(k, None)
    p = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True,
                       text=True, cwd=ROOT, env=env, timeout=600)
    mods = json.loads(p.stdout.strip().splitlines()[-1])
    # the test helper itself imports court_policy and production_flags; nothing else may load
    assert set(mods) <= {"src.contact_events", "src.contact_events.court_policy",
                         "src.contact_events.production_flags"}, mods


def test_02_legacy_outputs_identical_on_the_three_stored_analyses():
    from streamlit_app.services import contact_stroke_service as CSS
    base = json.load(open(B.BASE, encoding="utf-8"))["analyse_digests"]
    V = _view()
    for aid in B.ANALYSES:
        frames, analysis = SAM.load(aid)
        assert _digest(CSS.analyse(V._models(), frames, analysis)) == base[aid]["sha256"], aid
        ref = _strip(_legacy_reference(aid))
        _clear()
        assert _strip(V._result(_ctx(aid))) == ref, aid + " (view, legacy route)"
        # the flagged ROUTE with every experimental flag at its default is the legacy result
        _clear()
        routed = _with(CAR.FLAGGED, None, lambda: V._result(_ctx(aid)))
        assert _strip(routed) == ref, aid + " (view, flagged route, default flags)"
        assert "contact_flags" not in routed


def test_03_existing_frozen_baseline_verification_succeeds():
    p = subprocess.run([sys.executable, "-X", "utf8",
                        os.path.join(ROOT, "scripts", "contact_stroke_baseline.py"), "verify"],
                       cwd=ROOT, capture_output=True, text=True,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=900)
    assert p.returncode == 0, p.stdout[-2000:] + p.stderr[-2000:]
    doc = json.load(open(B.VERIFY, encoding="utf-8"))
    assert doc["files_changed_unauthorised"] == []
    assert set(doc["files_changed"]) <= {"streamlit_app/dashboard/views/contact_stroke.py"}
    assert all(doc["analyse_identical"].values())


def test_04_service_and_fingerprint_hashes_are_unchanged():
    from src.external_validation import common as K
    from src.external_validation import manifest as MF
    from src.stroke_multimodal import fingerprint as FP
    assert B.sha("streamlit_app/services/contact_stroke_service.py") == CSS_SHA
    before = json.load(open(BEFORE, encoding="utf-8"))
    live = FP.compute()["fingerprint"]
    assert live == before["live_stroke_pipeline_fingerprint"]
    manifest = json.load(open(K.MANIFEST, encoding="utf-8"))
    assert manifest["pipeline_fingerprint"] == live
    MF.verify(manifest)                                     # raises on any drift
    authorised = set(before["authorised_sha256"])          # the view: the one authorised file
    for rel, h in before["protected_sha256"].items():
        if rel in authorised:
            continue
        assert B.sha(rel) == h, f"protected file changed: {rel}"


# ==================================================================== 5-8
def test_05_malformed_configuration_fails_safe_to_legacy():
    with tempfile.TemporaryDirectory(dir=_CLIPS) as d:
        path = os.path.join(d, "integration.json")

        def write(doc):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(doc if isinstance(doc, str) else json.dumps(doc))
        for bad in ({"schema": CAR.INTEGRATION_SCHEMA, "route": "experimental"},
                    {"schema": "other/1", "route": CAR.FLAGGED},
                    {"schema": CAR.INTEGRATION_SCHEMA, "route": CAR.FLAGGED, "x": 1},
                    {"schema": CAR.INTEGRATION_SCHEMA, "route": True}, "{not json", "[]"):
            write(bad)
            CAR.reload(path)
            dec = CAR.decide()
            assert dec["route"] == CAR.LEGACY and dec["reason"] == "INTEGRATION_CONFIG_INVALID", bad
        # existence alone routes nowhere new
        write({"schema": CAR.INTEGRATION_SCHEMA})
        CAR.reload(path)
        assert CAR.decide()["route"] == CAR.LEGACY
        CAR.reload(os.path.join(d, "missing.json"))
        assert CAR.decide()["reason"] == "INTEGRATION_CONFIG_INVALID"
    CAR.override_for_tests(None)
    # routed, but the experimental flags are malformed -> legacy
    dec = _with(CAR.FLAGGED, {"doubles_attribution": "yes"}, CAR.decide)
    assert dec["route"] == CAR.LEGACY and dec["reason"] == "EXPERIMENTAL_CONFIG_INVALID"
    # routed, flags VALID under their own schema, but not the schema this router supports
    orig = PF.FLAGS_VERSION
    PF.FLAGS_VERSION = "contact_production_flags/9"
    try:
        dec = _with(CAR.FLAGGED, {}, CAR.decide)
    finally:
        PF.FLAGS_VERSION = orig
    assert dec["route"] == CAR.LEGACY and dec["reason"] == "EXPERIMENTAL_CONFIG_INCOMPATIBLE"
    # and the view, under a malformed flags file, renders the legacy result
    V = _view()
    _clear()
    res = _with(CAR.FLAGGED, {"court_policy": "best_guess"},
                lambda: V._result(_ctx(B.ANALYSES[1])))
    assert _strip(res) == _strip(_legacy_reference(B.ANALYSES[1]))


def test_06_cache_keys_differ_when_result_affecting_inputs_differ():
    from src.contact_events import temporal_contact as TC
    V = _view()
    ctx = _ctx(B.ANALYSES[0])

    def key(flags=None, c=ctx, labels="{}"):
        return _with(CAR.FLAGGED, flags,
                     lambda: CAR.config_key(c, V._models(), CAR.decide(), labels))
    k0 = key()
    assert k0 == key(), "the key must be deterministic"
    assert k0.startswith(CAR.FLAGGED + ":") and all(ch in "0123456789abcdef"
                                                    for ch in k0.split(":")[1])
    seen = {k0}
    for flags in ({"court_policy": "shot_consensus"}, {"shuttle_trajectory": True},
                  {"temporal_contact": True}, {"doubles_attribution": True},
                  {"contact_diagnostics": True}, ALL_ADDITIVE):
        k = key(flags)
        assert k not in seen, flags
        seen.add(k)
    assert key(c=_ctx(B.ANALYSES[1])) != k0, "two videos share a key"
    assert key(labels='{"1": "x"}') != k0, "display labels are result-affecting"
    orig = TC.CONTRACT_VERSION
    TC.CONTRACT_VERSION = "contact_temporal_contract/99"
    try:
        assert key() != k0, "a feature-contract version change must change the key"
    finally:
        TC.CONTRACT_VERSION = orig
    parts = _with(CAR.FLAGGED, None,
                  lambda: CAR.key_parts(ctx, V._models(), CAR.decide(), "{}"))
    blob = json.dumps(parts)
    assert ".mp4" not in blob and ":\\" not in blob and "WhatsApp" not in blob
    for k in ("flags", "flags_fingerprint", "court_policy", "versions", "video"):
        assert k in parts, k
    for k in ("contact_model", "stroke_model", "contact_checkpoint_sha256",
              "stroke_checkpoint_sha256", "feature_contract", "service"):
        assert parts["versions"].get(k), k


def test_07_switching_flags_cannot_return_stale_cached_outputs():
    V = _view()
    aid = B.ANALYSES[0]
    _clear()
    legacy = V._result(_ctx(aid))
    r1 = _with(CAR.FLAGGED, {"shuttle_trajectory": True}, lambda: V._result(_ctx(aid)))
    assert "shuttle_trajectory" in r1 and "doubles_attribution" not in r1
    r2 = _with(CAR.FLAGGED, {"doubles_attribution": True}, lambda: V._result(_ctx(aid)))
    assert "doubles_attribution" in r2 and "shuttle_trajectory" not in r2, "stale result"
    r3 = _with(CAR.FLAGGED, {"shuttle_trajectory": True}, lambda: V._result(_ctx(aid)))
    assert r3["contact_flags"]["fingerprint"] == r1["contact_flags"]["fingerprint"]
    # back to legacy: the legacy cache never held a flagged result
    r4 = V._result(_ctx(aid))
    assert "contact_flags" not in r4 and _strip(r4) == _strip(legacy)
    # a failed experimental result is never cached
    from src.contact_events import shot_court_analysis as SCA
    orig = SCA.analyse
    SCA.analyse = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        bad = _with(CAR.FLAGGED, {"court_policy": "shot_consensus"},
                    lambda: V._result(_ctx(aid)))
    finally:
        SCA.analyse = orig
    assert bad["contact_flags"].get("court_policy_fallback")
    good = _with(CAR.FLAGGED, {"court_policy": "shot_consensus"},
                 lambda: V._result(_ctx(aid)))
    assert not good["contact_flags"].get("court_policy_fallback"), "a failure was cached"
    assert good["contact_flags"]["court_policy_effective"] == "shot_consensus"
    _raises(lambda: CAR.cacheable(bad), CAR.Uncacheable, "COURT_POLICY_FELL_BACK")


class _StubContact:
    half, nms_window = 15, 6

    def __init__(self):
        self.calls = []

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps,
                     frame_range=None, **_kw):
        lo, hi = frame_range
        self.calls.append({"range": (lo, hi), "quad_x0": round(court.quad[0][0], 1),
                           "frames": sorted(set(poses) | set(shuttle) | set(court_valid))})
        f = (lo + hi) // 2
        ev = {"frame": f, "probability": 0.95, "side": "bottom", "side_geometric": "bottom",
              "player_index": None, "player_id": None, "player_confidence": 0.5,
              "association_method": "geometric_wrist_pixels", "support": 3,
              "span": [f - 1, f + 1]}
        return {"events": [ev], "threshold": 0.8, "threshold_level": "event",
                "threshold_selected_on": "validation", "frames_scored": hi - lo + 1,
                "frames_not_scored": {}, "candidate_frames": 3,
                "association_method": "chain", "association_outcomes": {},
                "association": {"chains": []}}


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


def test_08_state_is_isolated_across_videos_and_camera_cuts():
    V = _view()
    a, b = B.ANALYSES[0], B.ANALYSES[1]
    flags = {"court_policy": "shot_consensus", **ALL_ADDITIVE}
    _clear()
    ra = _with(CAR.FLAGGED, flags, lambda: V._result(_ctx(a)))
    rb = _with(CAR.FLAGGED, flags, lambda: V._result(_ctx(b)))
    _clear()
    ra2 = _with(CAR.FLAGGED, flags, lambda: V._result(_ctx(a)))     # recomputed, not cached
    assert _strip(ra) == _strip(ra2), "a video's result depends on what ran before it"
    assert ra["court_plan"]["shots"][0]["quad"] != rb["court_plan"]["shots"][0]["quad"]
    # camera cuts: through the router, each shot gets one pass with only its own frames
    good = [[380.0, 320.0], [900.0, 320.0], [1070.0, 680.0], [210.0, 680.0]]
    other = [[300.0, 300.0], [980.0, 300.0], [1180.0, 700.0], [100.0, 700.0]]
    recs = []
    for f in range(120):
        s = 0 if f < 60 else 1
        recs.append({"frame_index": f, "timestamp_seconds": f / 30.0,
                     "shot": {"shot_id": s, "is_boundary": f == 60},
                     "court": {"valid": True, "homography_image_to_court":
                               _hom_for(good if s == 0 else other)},
                     "players": [], "rackets": [],
                     "shuttle": {"bbox": [637, 397, 643, 403], "confidence": 0.9}})
    bundle = _StubBundle()
    geom = {"width": 1280, "height": 720, "source": "TEST", "status": "VALID"}
    orig = CAR.decoded_frame_geometry
    CAR.decoded_frame_geometry = lambda analysis: geom
    try:
        out = _with(CAR.FLAGGED, {"court_policy": "shot_consensus"},
                    lambda: CAR.run(bundle, recs, {"fps": 30}, {}))
    finally:
        CAR.decoded_frame_geometry = orig
    c0, c1 = bundle.contact.calls
    assert c0["range"] == (0, 59) and c1["range"] == (60, 119)
    assert max(c0["frames"]) <= 59 and min(c1["frames"]) >= 60
    assert (c0["quad_x0"], c1["quad_x0"]) == (380.0, 300.0), "a court crossed the cut"
    assert [e["camera_shot_id"] for e in out["contact"]["events"]] == [0, 1]


# ==================================================================== 9 frame dimensions
def test_09_actual_frame_dimensions_drive_court_validation():
    # validation before any geometry
    for w, h, why in ((0, 720, "WIDTH_OUT_OF_RANGE"), (-1280, 720, "WIDTH_OUT_OF_RANGE"),
                      (float("nan"), 720, "WIDTH_NON_FINITE"), ("1280", 720,
                                                                "WIDTH_NOT_A_NUMBER"),
                      (True, 720, "WIDTH_NOT_A_NUMBER"), (1280, 10 ** 6, "HEIGHT_OUT_OF_RANGE"),
                      (1280.5, 720, "WIDTH_NOT_WHOLE_PIXELS"), (None, None, "WIDTH_NOT_A_NUMBER")):
        wh, reasons = CP.validate_frame_size(w, h)
        assert wh is None and why in reasons, (w, h, reasons)
    for w, h in ((1280, 720), (1920, 1080), (720, 1280), (1080, 1920), (640, 480)):
        assert CP.validate_frame_size(w, h) == ((float(w), float(h)), [])
    # the same small court: inside the 5 % rule at 1280x720 and 720x1280 (same area), outside
    # it at 1920x1080; scaled by 1.5 with the frame, it is inside again - the size is used for
    # the area share only, never to rescale the quad
    portrait = [[x - 280.0, y + 200.0] for x, y in SMALL]          # same shape, inside 720 px
    for (w, h), quad, status in (((1280, 720), SMALL, CP.COURT_AVAILABLE),
                                 ((720, 1280), portrait, CP.COURT_AVAILABLE),
                                 ((1920, 1080), SMALL, CP.COURT_UNAVAILABLE)):
        plan = CP.shot_plan(_recs(quad), geometry={"width": w, "height": h, "source": "TEST"})
        shot = plan["shots"][0]
        assert shot["status"] == status, (w, h, shot)
        assert plan["frame_wh"] == [float(w), float(h)]
        if status == CP.COURT_UNAVAILABLE:
            assert shot["rejected"].get("TOO_SMALL") == 10 and shot["reasons"] == [CP.U_ALL_REJECTED]
        else:
            assert max(abs(a - b) for p, q in zip(shot["quad"], quad)
                       for a, b in zip(p, q)) < 0.01
    big = [[x * 1.5, y * 1.5] for x, y in SMALL]
    plan = CP.shot_plan(_recs(big), geometry={"width": 1920, "height": 1080, "source": "TEST"})
    assert plan["shots"][0]["status"] == CP.COURT_AVAILABLE
    # no size, an invalid size, or a size the detections exceed -> every shot unavailable, never
    # a 1280x720 assumption
    for geom, status in ((None, CP.GEOM_UNAVAILABLE),
                         ({"width": 0, "height": 720, "source": "TEST"}, CP.GEOM_INVALID),
                         ({"width": 320, "height": 180, "source": "TEST"}, None)):
        players = [{"bbox": [600, 400, 700, 600], "provenance": "detected"}]
        plan = CP.shot_plan(_recs(SMALL, players=players), geometry=geom)
        assert plan["frame_wh"] is None and plan["shots"][0]["status"] == CP.COURT_UNAVAILABLE
        assert plan["shots"][0]["reasons"][0] == CP.U_NO_FRAME_SIZE
        assert plan["frame_geometry"]["status"] == (status or CP.GEOM_INCONSISTENT), geom
    # an unclipped detection a little past the edge (RF-DETR does this) is not a wrong size;
    # detections at another resolution's scale (x1.5: 1280 -> 1920) are
    for bbox, status in (([1000, 10, 1304, 718], CP.GEOM_VALID),
                         ([1500, 600, 1900, 1070], CP.GEOM_INCONSISTENT)):
        r = CP.resolve_frame_size(_recs(SMALL, players=[{"bbox": bbox,
                                                         "provenance": "detected"}]),
                                  geometry={"width": 1280, "height": 720})
        assert r["status"] == status, (bbox, r)
    # a Kalman-predicted box past the edge is not evidence of the wrong size
    pred = [{"bbox": [1200, 400, 1400, 600], "provenance": "predicted"},
            {"bbox": [600, 400, 700, 600], "provenance": "detected"}]
    r = CP.resolve_frame_size(_recs(SMALL, players=pred), geometry={"width": 1280,
                                                                   "height": 720})
    assert r["status"] == CP.GEOM_VALID and r["records_extent"] == [700.0, 600.0]
    # the analysis may declare the size; a declared invalid size is INVALID, not defaulted
    assert CP.resolve_frame_size([], {"width": 1920, "height": 1080})["status"] == CP.GEOM_VALID
    assert CP.resolve_frame_size([], {"width": "x", "height": 1080})["status"] == CP.GEOM_INVALID
    # decoded frames: landscape and portrait synthetic videos, a missing file, no path returned
    import cv2
    import numpy as np
    with tempfile.TemporaryDirectory(dir=_CLIPS) as d:
        for (w, h) in ((320, 176), (176, 320)):
            path = os.path.join(d, f"clip_{w}x{h}.avi")
            vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 25.0, (w, h))
            for i in range(5):
                vw.write(np.full((h, w, 3), i * 40, dtype=np.uint8))
            vw.release()
            g = CAR.decoded_frame_geometry({"video": path})
            assert g["status"] == CP.GEOM_VALID and (g["width"], g["height"]) == (w, h), g
            assert path not in json.dumps(g) and d not in json.dumps(g)
        g = CAR.decoded_frame_geometry({"video": os.path.join(d, "absent.mp4")})
        assert g["status"] == CP.GEOM_UNAVAILABLE and g["reasons"] == ["VIDEO_NOT_AVAILABLE"]
        assert CAR.decoded_frame_geometry({})["status"] == CP.GEOM_UNAVAILABLE
    # the portrait upload's REAL detections are consistent with its 720x1280 frame. The size was
    # decoded from the upload when this test was written; the upload itself (no rights record)
    # is no longer opened: its synthetic stand-in clip has the recorded size
    frames, analysis = SAM.load(B.ANALYSES[1])
    assert B._load(B.ANALYSES[1])[0] == frames                   # the stored records, unchanged
    assert SAM.RECORDED_SIZE[B.ANALYSES[1]] == (720, 1280)
    g = CAR.decoded_frame_geometry(analysis)
    assert (g["width"], g["height"]) == (720, 1280) and g["container_agrees"] is True
    r = CP.resolve_frame_size(frames, analysis, g)
    assert r["status"] == CP.GEOM_VALID and r["frame_wh"] == [720.0, 1280.0]
    # every stand-in's size is one the analysis's own detections are consistent with (and the
    # wrong orientation is not), so a stand-in never makes inconsistent records look valid
    for aid in B.ANALYSES:
        recs = SAM.records(aid)
        w, h = SAM.STAND_IN_SIZE[aid]
        ok = CP.resolve_frame_size(recs, None, {"width": w, "height": h, "source": "TEST"})
        bad = CP.resolve_frame_size(recs, None, {"width": h, "height": w, "source": "TEST"})
        assert ok["status"] == CP.GEOM_VALID and bad["status"] == CP.GEOM_INCONSISTENT, aid
        sa = SAM.stand_in(json.load(open(os.path.join(ROOT, "outputs", "analysis", aid + ".json"),
                                         encoding="utf-8")), recs)
        temp = os.path.normcase(tempfile.gettempdir()) + os.sep
        assert os.path.normcase(sa["video"]).startswith(temp), "the stand-in lives in temp"
        # every other media PATH points into temp at nothing (nothing outside temp is stat'ed);
        # bare file names, which name no folder, are left as recorded
        for where, s in SAM.media_strings(sa):
            if where != ".video" and ("/" in s or "\\" in s):
                assert os.path.normcase(s).startswith(temp) and not os.path.exists(s), where


# ==================================================================== 10-12
class _FakeResolution:
    players = ["P1"]

    def label(self, pid):
        return "Player 1"

    def event_contract(self, track, frame):
        return {"player_id": "P1", "player_identity_confidence": 0.9,
                "identity_state": "RESOLVED", "track_segment_id": None}


def test_10_court_policy_mismatch_with_legacy_identity_is_reported():
    from streamlit_app.services import player_identity_service as PIDS
    orig = PIDS.resolution
    try:
        PIDS.resolution = lambda analysis: _FakeResolution()
        mm = CAR.court_identity_consistency(
            {"contact_flags": {"court_policy_effective": "shot_consensus"},
             "doubles_attribution": {}}, {})
        same = CAR.court_identity_consistency(
            {"contact_flags": {"court_policy_effective": "production_first_valid"}}, {})
        PIDS.resolution = lambda analysis: None
        na = CAR.court_identity_consistency(
            {"contact_flags": {"court_policy_effective": "shot_consensus"}}, {})
    finally:
        PIDS.resolution = orig
    assert mm["status"] == CAR.POLICY_MISMATCH and mm["identity_behaviour"] == "UNCHANGED_LEGACY"
    assert mm["attribution_validated"] is False and mm["attribution_aligned_with_identity"] is False
    assert mm["identity_matching_policy"] == "production_first_valid"
    assert same["status"] == CAR.CONSISTENT and na["status"] == CAR.NOT_APPLICABLE
    # on a real analysis through the view: the block is present, identity code untouched
    V = _view()
    _clear()
    res = _with(CAR.FLAGGED, {"court_policy": "shot_consensus", "doubles_attribution": True},
                lambda: V._result(_ctx(B.ANALYSES[0])))
    block = res["court_identity_consistency"]
    assert block["contact_geometry_policy"] == "shot_consensus"
    assert block["status"] in (CAR.POLICY_MISMATCH, CAR.NOT_APPLICABLE)
    assert res["doubles_attribution"]["identity_alignment"].startswith("NOT_ALIGNED")
    before = json.load(open(BEFORE, encoding="utf-8"))["protected_sha256"]
    for rel in ("streamlit_app/services/contact_identity_service.py",
                "config/player_identity.yaml"):
        assert B.sha(rel) == before[rel], rel


def test_11_trial_ui_remains_separate_from_the_production_dashboard():
    roots = ["streamlit_app/dashboard/app.py", "run_coach_dashboard.py",
             "scripts/analyse_video.py", "scripts/run_unified_pipeline.py"]
    seen, todo, reached = set(), [os.path.join(ROOT, r) for r in roots
                                  if os.path.exists(os.path.join(ROOT, r))], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        for n in ast.walk(ast.parse(open(p, encoding="utf-8").read())):
            mods = []
            if isinstance(n, ast.Import):
                mods = [a.name for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                mods = [n.module] + [f"{n.module}.{a.name}" for a in n.names]
            for m in mods:
                reached.add(m)
                base = os.path.join(ROOT, *m.split("."))
                for f in (base + ".py", os.path.join(base, "__init__.py")):
                    if os.path.exists(f) and f not in seen:
                        todo.append(f)
    assert len(seen) > 50
    # `timebase` left this list on 2026-10-11: the flagged path's timeline (frame_timeline/1)
    # reads container timestamps through it. The trial reader and trial inference stay banned.
    bad = [m for m in reached if m.startswith(("trial_apps", "src.contact_events.trial_",
                                               "src.contact_events.data_usage"))]
    assert not bad, bad
    for p in (os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"),
              os.path.join(ROOT, "streamlit_app", "dashboard", "views", "contact_stroke.py")):
        assert "trial_apps" not in open(p, encoding="utf-8").read(), p
    trial = open(os.path.join(ROOT, "trial_apps", "contact_trial_app.py"), encoding="utf-8").read()
    assert "streamlit_app.dashboard" not in trial and "contact_analysis_router" not in trial
    assert not os.path.isdir(os.path.join(ROOT, "trial_apps", "pages"))


def test_12_contact_stroke_and_identity_surfaces_are_unchanged():
    """Identity re-keying, stroke rows and contact rows: legacy route vs the flagged route with
    the defaults, on a stored analysis WITH an identity resolution."""
    from streamlit_app.services import player_identity_service as PIDS
    V = _view()
    orig = PIDS.resolution
    PIDS.resolution = lambda analysis: _FakeResolution()
    try:
        _clear()
        legacy = V._result(_ctx(B.ANALYSES[0]))
        _clear()
        routed = _with(CAR.FLAGGED, None, lambda: V._result(_ctx(B.ANALYSES[0])))
    finally:
        PIDS.resolution = orig
    assert any(r.get("persistent_player_id") == "P1" for r in legacy["contact"]["events"]), \
        "the identity re-keying did not run"
    for k in ("contact", "stroke", "rally", "events"):
        assert json.dumps(B._strip(legacy[k]), sort_keys=True, default=str) == \
            json.dumps(B._strip(routed[k]), sort_keys=True, default=str), k
    # the regression record, when it postdates this round's code, has no new failure
    rec = os.path.join(ROOT, "outputs", "contact_stroke", "test_results.json")
    newest = max(os.path.getmtime(os.path.join(ROOT, f)) for f in (
        "streamlit_app/dashboard/views/contact_stroke.py",
        "streamlit_app/services/contact_analysis_router.py",
        "src/contact_events/court_policy.py"))
    if os.path.exists(rec) and os.path.getmtime(rec) > newest:
        comp = json.load(open(rec, encoding="utf-8"))["regression"]["comparison"]
        assert not [k for k, v in comp.items() if v.get("new_failures")
                    or v.get("unnamed_new_failures")], comp
    else:
        print("    (regression record predates this round's code: run "
              "scripts/contact_stroke_tests.py run)")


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
