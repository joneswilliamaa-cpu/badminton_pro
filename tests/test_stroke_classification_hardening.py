"""
Tests for the nine-class stroke hardening work: the frozen taxonomy and class mapping, the
feature-contract checks, the validity mask and window-integrity checks beside the unchanged
104 x 31 builder, typed fail-closed inference, the contact-event adapter, the configuration
switch and the dashboard router integration (legacy unchanged, cache separation), the
evaluation harness, the readiness refusal, and protection of the frozen pipeline.

    python tests/test_stroke_classification_hardening.py      (or pytest)

Model-loading tests use a SYNTHETIC checkpoint: the existing architecture with random weights and
a normaliser fitted on random numbers, written to a temporary folder and deleted. It is a test
fixture for the loading and determinism contracts, not a model, and is never saved in the repo.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                       # noqa: E402

from src.stroke import feature_builder as FB                           # noqa: E402
from src.stroke.court_frame import KEYPOINT_NAMES, CourtFrame          # noqa: E402
from src.stroke_temporal import contact_adapter as SCA                 # noqa: E402
from src.stroke_temporal import evaluation as EV                       # noqa: E402
from src.stroke_temporal import inference as INF                       # noqa: E402
from src.stroke_temporal import labels as LB                           # noqa: E402
from src.stroke_temporal import runtime_config as RC                   # noqa: E402
from src.stroke_temporal import window_evidence as WE                  # noqa: E402

_PASSED, _FAILED = [], []
QUAD = [[200, 100], [1080, 100], [1180, 700], [100, 700]]
NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
        "low_serve"]


class _Pickled:
    """A non-tensor object: a checkpoint carrying it must not load with weights_only=True."""


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


def _pose(cx, cy, missing=()):
    kps, vis = [], []
    for i, n in enumerate(KEYPOINT_NAMES):
        kps.append([cx + (i % 3) * 4 - 4, cy - 120 + i * 7])
        vis.append(0.0 if n in missing else 0.9)
    return {"keypoints_pixels": kps, "visibility": vis,
            "bbox": [cx - 30, cy - 130, cx + 30, cy + 10]}


def _built(contact=50, n=70, wrists_hidden_at=(), shuttle_gap_every=4, court_valid=True):
    court = CourtFrame("v", QUAD)
    poses, shuttle = {}, {}
    for f in range(n):
        hide = ("left_wrist", "right_wrist") if f in wrists_hidden_at else ()
        poses[f] = [_pose(640, 650, hide), _pose(640, 160)]
        if shuttle_gap_every and f % shuttle_gap_every != 0:
            shuttle[f] = {"x": 600 + f, "y": 400 - f}
    b = FB.WindowBuilder(court)
    out = b.build(contact, "bottom", poses, shuttle,
                  {f: True for f in range(n)} if court_valid else None)
    return out, b.frames_for(contact)


def _ckpt(d, name="synthetic_nine.pt"):
    import torch
    from src.stroke import model as SM
    torch.manual_seed(0)
    net = SM.build_model("tcn", n_classes=9, window=31, n_features=104, source_dataset="",
                         window_mode="offline", hidden=128, dropout=0.3)
    net.norm.fit(torch.randn(4, 31, 104))
    payload = {"state_dict": net.state_dict(), "classes": LB.classes(), "n_classes": 9,
               "taxonomy_version": LB.TAXONOMY_VERSION,
               "feature_schema": {"schema_version": FB.SCHEMA_VERSION,
                                  "pre_frames": 15, "post_frames": 15},
               "feature_names": list(FB.FEATURE_NAMES), "window_frames": 31,
               "window_mode": "offline", "fixture": "SYNTHETIC_TEST_FIXTURE_NOT_A_MODEL"}
    path = os.path.join(d, name)
    torch.save(payload, path)
    return path


# ==================================================================== B: taxonomy
def test_01_the_nine_classes_ids_order_and_spellings_are_the_frozen_contract():
    prod = json.load(open(os.path.join(ROOT, "config", "stroke_taxonomy.production.json"),
                          encoding="utf-8"))
    ds = json.load(open(os.path.join(ROOT, "config", "stroke_taxonomy.dataset.json"),
                        encoding="utf-8"))
    assert prod["taxonomy_version"] == "stroke-9-class-v1" and prod["class_count"] == 9
    assert [c["id"] for c in prod["classes"]] == list(range(9))
    assert [c["name"] for c in prod["classes"]] == NINE
    assert ds["frozen"] is True and ds["classes"] == NINE
    assert LB.classes() == NINE and LB.label_to_index() == {c: i for i, c in enumerate(NINE)}
    display = {c["name"]: c["display"] for c in prod["classes"]}
    assert INF.DISPLAY == display
    # never merged, never reduced: lift and clear, net_shot, the three serves stay separate
    assert len(set(NINE)) == 9 and {"lift", "clear", "net_shot"} <= set(NINE)
    assert {"high_serve", "flick_serve", "low_serve"} <= set(NINE)
    for bad in ("block", "net_kill", "press", "push", "serve"):
        assert bad in prod["off_taxonomy_labels_that_must_never_be_mapped_in"]
        assert bad not in NINE
    p1, p2 = EV.protocol(), EV.protocol()
    assert p1["protocol_sha256"] == p2["protocol_sha256"] and p1["class_order"] == NINE


def test_02_incompatible_checkpoints_and_schemas_are_refused_explicitly():
    with tempfile.TemporaryDirectory() as d:
        good = _ckpt(d)
        INF.StrokeInference(good)                                      # loads
        cases = {
            "class list": dict(classes=list(reversed(NINE))),
            "taxonomy_version": dict(taxonomy_version="stroke-6-class"),
            "feature schema": dict(feature_schema={"schema_version": "stroke_temporal_features/2",
                                                   "pre_frames": 15, "post_frames": 15}),
            "feature names": dict(feature_names=list(reversed(FB.FEATURE_NAMES))),
            "window_frames": dict(window_frames=21),
            "window_mode": dict(window_mode="online"),
            "pre_frames": dict(feature_schema={"schema_version": FB.SCHEMA_VERSION,
                                               "pre_frames": 30, "post_frames": 0}),
        }
        for frag, over in cases.items():
            import torch
            payload = torch.load(good, map_location="cpu", weights_only=True)
            payload.update(over)
            _raises(lambda: INF.verify_payload(payload), INF.CheckpointRefused, frag)
        import torch
        payload = torch.load(good, map_location="cpu", weights_only=True)
        payload["state_dict"] = {k: v for k, v in payload["state_dict"].items()
                                 if not k.startswith("norm.")}
        _raises(lambda: INF.verify_payload(payload), INF.CheckpointRefused, "normaliser")
        payload = torch.load(good, map_location="cpu", weights_only=True)
        payload["state_dict"]["norm.scale"][3] = 0.0
        _raises(lambda: INF.verify_payload(payload), INF.CheckpointRefused, "normaliser")
        evil = os.path.join(d, "pickled.pt")
        torch.save({"state_dict": {}, "obj": _Pickled()}, evil)
        _raises(lambda: INF.StrokeInference(evil), INF.CheckpointRefused, "weights_only")
    _raises(lambda: INF.StrokeInference(os.path.join(
        ROOT, "outputs", "stroke_models", "BFMD_offline_tcn.pt")), INF.CheckpointRefused,
        "12-class")
    _raises(lambda: INF.StrokeInference(os.path.join(ROOT, "no_such.pt")),
            INF.CheckpointRefused, "no checkpoint")


# ==================================================================== C: features
def test_03_the_v1_contract_is_unchanged_and_missing_evidence_is_never_a_zero():
    assert FB.SCHEMA_VERSION == "stroke_temporal_features/1" and FB.FEATURE_COUNT == 104
    assert len(FB.window_frames(50)) == 31 and FB.DEFAULT_PRE == FB.DEFAULT_POST == 15
    out, frames = _built(wrists_hidden_at=(50,))
    x, a = out["features"], frames.index(50)
    m = WE.validity_mask(x)
    near = FB.FEATURE_INDEX["interaction.shuttle_to_nearest_wrist"]
    assert x[a, FB.FEATURE_INDEX["shuttle.present"]] == 1.0 and x[a, near] == 0.0
    assert not m[a, near], "a 0.0 written for an absent wrist must not read as a measurement"
    for j in ("left_wrist", "right_wrist"):
        assert not m[a, FB.FEATURE_INDEX[f"joint.{j}.court_x"]]
    # every group the builder zero-fills: an unmeasured value is exactly 0.0 there
    zero_filled = [n for n in FB.FEATURE_NAMES if n.startswith(
        ("player.court", "shuttle.court", "opponent.", "joint.")) and "speed" not in n
        and "accel" not in n]
    for n in zero_filled:
        j = FB.FEATURE_INDEX[n]
        assert np.all(x[~m[:, j], j] == 0.0), n
    # a shuttle-absent frame: every shuttle position column is unmeasured
    gap = frames.index(48)                                          # 48 % 4 == 0
    assert x[gap, FB.FEATURE_INDEX["shuttle.present"]] == 0.0
    assert not m[gap, FB.FEATURE_INDEX["shuttle.court_x"]]
    # court validity not supplied: the builder writes 1, the mask says unmeasured
    out2, _ = _built(court_valid=False)
    cv = FB.FEATURE_INDEX["context.court_valid"]
    assert np.all(out2["features"][:, cv] == 1.0)
    assert not WE.validity_mask(out2["features"], court_valid_supplied=False)[:, cv].any()
    # acceleration against a stand-in (0, 0) velocity is unmeasured even when non-zero
    ax = FB.FEATURE_INDEX["shuttle.ax"]
    assert not m[0, ax]


def test_04_short_clips_gaps_cuts_timestamps_and_malformed_tensors():
    out, frames = _built()
    x = out["features"]
    ok = WE.assess(x, contact_frame=50, window_frames=frames, record_frames=range(70))
    assert ok["eligible"] and ok["reasons"] == [] and WE.F_TIME_UNVERIFIED in ok["flags"]
    short = WE.assess(x, contact_frame=50, window_frames=frames, record_frames=range(40, 60))
    assert WE.W_BEFORE_ANALYSIS in short["reasons"] and WE.W_AFTER_ANALYSIS in short["reasons"]
    assert not short["eligible"]
    gap = WE.assess(x, contact_frame=50, window_frames=frames,
                    record_frames=[f for f in range(70) if f != 44])
    assert gap["reasons"] == [WE.W_FRAME_GAP] and gap["detail"]["missing_frames"] == 1
    cut = WE.assess(x, contact_frame=50, window_frames=frames, record_frames=range(70),
                    shot_by_frame={f: (0 if f < 58 else 1) for f in range(70)}, cut_frames=[58])
    assert WE.W_CAMERA_CUT in cut["reasons"] and cut["detail"]["cut_frames"] == [58]

    class _TL:
        def __init__(self, rel, gap):
            self.rel, self.gap = rel, gap

        def time_of(self, f):
            return {"t": None if self.rel == "UNRELIABLE" else f / 30.0, "source": "PTS",
                    "reliability": self.rel}

        def crosses_gap(self, a, b):
            return self.gap
    tg = WE.assess(x, contact_frame=50, window_frames=frames, record_frames=range(70),
                   timeline=_TL("VERIFIED", True))
    assert tg["reasons"] == [WE.W_TIMESTAMP_GAP]
    tu = WE.assess(x, contact_frame=50, window_frames=frames, record_frames=range(70),
                   timeline=_TL("UNRELIABLE", False))
    assert WE.W_TIME_UNRELIABLE in tu["reasons"]
    tv = WE.assess(x, contact_frame=50, window_frames=frames, record_frames=range(70),
                   timeline=_TL("VERIFIED", False))
    assert tv["eligible"] and WE.F_TIME_UNVERIFIED not in tv["flags"]
    bad = WE.assess(x[:20], contact_frame=50, window_frames=frames, record_frames=range(70))
    assert bad["reasons"] == [WE.W_SHAPE] and not bad["eligible"]
    nan = x.copy()
    nan[3, 7] = np.nan
    assert WE.W_NONFINITE in WE.assess(nan, contact_frame=50, window_frames=frames,
                                       record_frames=range(70))["reasons"]
    swapped = x.copy()
    lx, rx = (FB.FEATURE_INDEX["pose.left_shoulder.x_rel"],
              FB.FEATURE_INDEX["pose.right_shoulder.x_rel"])
    swapped[10:, [lx, rx]] = swapped[10:, [rx, lx]]
    assert WE.F_LEFT_RIGHT_SWAP in WE.assess(
        swapped, contact_frame=50, window_frames=frames, record_frames=range(70))["flags"]
    assert WE.F_LEFT_RIGHT_SWAP not in ok["flags"]
    nopose = x.copy()
    a = frames.index(50)
    pose_cols = [FB.FEATURE_INDEX[f"pose.{k}.visibility"] for k in KEYPOINT_NAMES] + [
        FB.FEATURE_INDEX["player.present"], FB.FEATURE_INDEX["player.bbox_w_norm"]]
    nopose[a, pose_cols] = 0.0
    assert WE.W_NO_POSE_AT_CONTACT in WE.assess(nopose, contact_frame=50, window_frames=frames,
                                                record_frames=range(70))["reasons"]


# ==================================================================== D: inference
def test_05_malformed_input_untrained_and_ineligible_evidence_never_yield_a_class():
    eng = INF.StrokeInference()
    assert eng.model_state == "UNTRAINED"
    good = np.zeros((31, 104), dtype=np.float32)
    for bad, frag in ((None, "NO_FEATURES"), (np.zeros((30, 104)), "SHAPE"),
                      (np.zeros((31, 103)), "SHAPE"),
                      (np.full((31, 104), np.nan), "NONFINITE"),
                      (np.full((31, 104), np.inf), "NONFINITE"),
                      (np.zeros((31, 104), dtype=bool), "DTYPE"),
                      (np.array([["a"] * 104] * 31, dtype=object), "DTYPE")):
        r = eng.classify(bad)
        assert r["status"] == INF.REJECTED_INPUT and r["predicted_class"] is None
        assert any(frag in x for x in r["abstention"]["reasons"]), r["abstention"]
    r = eng.classify(good)
    assert r["status"] == INF.ABSTAINED and r["abstention"]["reasons"] == [INF.A_UNTRAINED]
    assert r["probabilities"] is None and r["predicted_class"] is None
    assert r["confidence_calibrated"] is False and r["is_ground_truth"] is False
    assert r["class_order"] == NINE and r["result_version"] == "stroke_inference_result/1"
    assert r["feature_contract"]["feature_schema"] == "stroke_temporal_features/1"
    ev = {"eligible": False, "reasons": [WE.W_CAMERA_CUT]}
    r2 = eng.classify(good, window_evidence=ev, contact={"event_id": "e1"},
                      timestamp={"t": 1.0, "source": "PTS_PYAV", "reliability": "VERIFIED"},
                      frame_index=30)
    assert r2["status"] == INF.ABSTAINED
    assert r2["abstention"]["reasons"] == [INF.A_EVIDENCE, WE.W_CAMERA_CUT]
    assert r2["contact_event"] == {"event_id": "e1"} and r2["frame_index"] == 30
    assert r2["timestamp"]["source"] == "PTS_PYAV"


def test_06_a_verified_checkpoint_classifies_deterministically_and_recovers_from_errors():
    out, frames = _built()
    x = out["features"]
    with tempfile.TemporaryDirectory() as d:
        eng = INF.StrokeInference(_ckpt(d))
        assert eng.model_state == "TRAINED" and eng.model_ref()["checkpoint_sha256"]
        r1, r2 = eng.classify(x), eng.classify(x)
        assert r1["status"] == INF.CLASSIFIED and r1["probabilities"] == r2["probabilities"]
        assert len(r1["probabilities"]) == 9 and abs(sum(r1["probabilities"]) - 1.0) < 1e-4
        assert r1["predicted_class"]["id"] == int(np.argmax(r1["probabilities"]))
        assert r1["predicted_class"]["name"] == NINE[r1["predicted_class"]["id"]]
        assert r1["confidence"] == max(r1["probabilities"])
        assert r1["confidence_calibrated"] is False
        strict = INF.StrokeInference(_ckpt(d), abstain_below_confidence=0.999)
        r3 = strict.classify(x)
        assert r3["status"] == INF.ABSTAINED and r3["abstention"]["reasons"] == [INF.A_BELOW]
        assert r3["probabilities"] is not None and r3["predicted_class"] is None
        _raises(lambda: INF.StrokeInference(abstain_below_confidence=1.5), ValueError)
        broken = INF.StrokeInference(_ckpt(d))
        broken.clf.predict = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        r4 = broken.classify(x)
        assert r4["status"] == INF.ERROR and r4["predicted_class"] is None
        assert r4["abstention"]["reasons"] == ["INFERENCE_FAILED:RuntimeError"]


# ==================================================================== E: contact adapter
def test_07_contact_policy_duplicates_states_timestamps_and_hitter_identity():
    served = {"contact": {"events": [
        {"frame": 20, "side": "top", "player_id": "PLAYER_01", "timestamp_seconds": 0.667,
         "camera_shot_id": 0},
        {"frame": 20, "side": "top", "player_id": "PLAYER_01", "timestamp_seconds": 0.667},
        {"frame": 40, "side": "bottom", "timestamp_seconds": float("nan")}]}}
    src = SCA.contacts_from(served, "served")
    assert src["source"] == SCA.SRC_SERVED and len(src["contacts"]) == 3
    kept, dropped = SCA.dedupe(src["contacts"])
    assert [c["frame_index"] for c in kept] == [20, 40]
    assert dropped == [{"event_id": "served_20", "frame_index": 20,
                        "reason": "DUPLICATE_CONTACT_SUPPRESSED"}]
    for st, want in ((SCA.S_CONFIRMED, SCA.P_NOT_VALIDATED),
                     (SCA.S_CANDIDATE, SCA.P_NOT_CONFIRMED), (SCA.S_SERVED, SCA.P_SERVED)):
        v = SCA.verification({"status": st, "observed_shuttle_frames": 3})
        assert v["provisional"] and not v["verified"] and v["reasons"] == [want]
    pred_only = SCA.verification({"status": SCA.S_CONFIRMED, "observed_shuttle_frames": 0})
    assert SCA.P_NO_OBSERVED in pred_only["reasons"] and not pred_only["verified"]

    def never():
        raise AssertionError("evidence must not be built for a refused contact")
    bad_time = SCA.classify_one(kept[1], never, None, "MODEL_LOAD_REFUSED:x", served)
    assert bad_time["timestamp"] is None
    assert bad_time["timestamp_note"] == "CONTACT_TIME_MISSING_OR_INVALID_NOT_INVENTED"
    assert bad_time["status"] == INF.ABSTAINED and bad_time["predicted_class"] is None
    for t in (-1.0, None, float("inf"), True):
        c = dict(kept[0], time={"t": t, "source": "X", "reliability": "VERIFIED"})
        assert SCA.classify_one(c, never, None, "MODEL_LOAD_REFUSED:x", served)[
            "timestamp"] is None
    assert SCA._hitter_identity(served, 20)["identity"] == "UNKNOWN"
    att = {"doubles_attribution": {"state": "OK", "records": [
        {"frame": 20, "attribution": "TRACK", "track_id": 7, "persistent_player_id": None},
        {"frame": 40, "attribution": "UNKNOWN", "reasons": ["AMBIGUOUS_NEAREST_PLAYERS"]}]}}
    h = SCA._hitter_identity(att, 20)
    assert h["identity"] == "ATTRIBUTED_TRACK" and h["track_id"] == 7
    assert SCA._hitter_identity(att, 40)["reasons"] == ["AMBIGUOUS_NEAREST_PLAYERS"]


def test_08_rejected_unverifiable_and_missing_contacts_never_produce_a_stroke():
    cfg = RC.StrokeConfig({**RC.DEFAULT, "enabled": True, "contact_source": "auto"},
                          RC.STATUS_LOADED)
    det = {"contact": {"events": []}, "contact_event_detection": {"state": "OK", "events": [
        {"event_id": "a", "frame_index": 10, "status": SCA.S_REJECTED, "time": {"t": 0.3}},
        {"event_id": "b", "frame_index": 30, "status": SCA.S_UNVERIFIABLE,
         "reasons": ["WINDOW_CROSSES_CAMERA_CUT"], "time": {"t": 1.0}},
        {"event_id": "b", "frame_index": 31, "status": SCA.S_CONFIRMED, "time": {"t": 1.03}}]}}
    orig = SCA._Evidence
    SCA._Evidence = lambda *a, **k: (_ for _ in ()).throw(AssertionError("built evidence"))
    try:
        out = SCA.run(det, [], None, cfg)
    finally:
        SCA._Evidence = orig
    assert out["contact_source"] == SCA.SRC_DETECTOR and out["state"] == "OK"
    reasons = sorted(s["reason"] for s in out["skipped"])
    assert reasons == ["CONTACT_REJECTED", "DUPLICATE_CONTACT_SUPPRESSED"]
    assert len(out["strokes"]) == 1 and out["strokes"][0]["status"] == INF.ABSTAINED
    assert out["strokes"][0]["abstention"]["reasons"][:2] == [INF.A_CONTACT, SCA.S_UNVERIFIABLE]
    assert out["strokes"][0]["provisional"] is True
    none = SCA.run({"contact": {"events": []}}, [], None, cfg)
    assert none["state"] == "NO_CONTACTS" and none["strokes"] == []
    want_det = RC.StrokeConfig({**RC.DEFAULT, "enabled": True, "contact_source": "detector"},
                               RC.STATUS_LOADED)
    nd = SCA.run({"contact": {"events": [{"frame": 5, "side": "top"}]}}, [], None, want_det)
    assert nd["state"] == "NO_CONTACT_SOURCE" and nd["strokes"] == []


# ==================================================================== H: configuration
def test_09_the_switch_is_off_by_default_and_every_doubt_is_off():
    shipped = RC.load(os.path.join(ROOT, "config", "stroke_classification.json"))
    assert shipped.enabled is False and shipped.status == RC.STATUS_LOADED
    with tempfile.TemporaryDirectory() as d:
        assert RC.load(os.path.join(d, "absent.json")).status == RC.STATUS_NO_FILE
        bad_docs = ["{not json", json.dumps([1]), json.dumps({"enabled": True}),
                    json.dumps({**RC.DEFAULT, "enabled": "yes"}),
                    json.dumps({**RC.DEFAULT, "enabled": True, "checkpoint": "C:/x.pt"}),
                    json.dumps({**RC.DEFAULT, "enabled": True, "checkpoint": "../x.pt"}),
                    json.dumps({**RC.DEFAULT, "enabled": True,
                                "abstain_below_confidence": 1.5}),
                    json.dumps({**RC.DEFAULT, "enabled": True, "contact_source": "both"}),
                    json.dumps({**RC.DEFAULT, "enabled": True, "extra": 1})]
        for i, txt in enumerate(bad_docs):
            p = os.path.join(d, "c%d.json" % i)
            open(p, "w", encoding="utf-8").write(txt)
            c = RC.load(p)
            assert c.status == RC.STATUS_FAIL_SAFE and c.enabled is False, txt
        p = os.path.join(d, "on.json")
        open(p, "w", encoding="utf-8").write(json.dumps({**RC.DEFAULT, "enabled": True}))
        os.environ[RC.ENV] = p
        try:
            assert RC.load().enabled is True
        finally:
            del os.environ[RC.ENV]
    k_off = RC.cache_key_part(RC.StrokeConfig(RC.DEFAULT, RC.STATUS_LOADED))
    k_on = RC.cache_key_part(RC.StrokeConfig({**RC.DEFAULT, "enabled": True}, RC.STATUS_LOADED))
    assert k_off != k_on and k_off["versions"]["feature_schema"] == FB.SCHEMA_VERSION
    assert "path" not in json.dumps(k_on).lower()


# ==================================================================== H: router + dashboard
def test_10_legacy_is_unchanged_and_the_experimental_block_is_isolated():
    import test_dashboard_flagged_integration as T
    from streamlit_app.services import contact_analysis_router as CAR
    import contact_stroke_baseline as B
    V = T._view()
    aid = B.ANALYSES[0]
    ctx = T._ctx(aid)
    frames = B._load(aid)[0]
    legacy_ref = T._legacy_reference(aid)
    try:
        RC.override_for_tests(None)
        T._clear()
        off = T._with(CAR.FLAGGED, None, lambda: V._result(ctx))
        assert "stroke_classification_v2" not in off
        assert T._digest(off) == T._digest(legacy_ref)
        key_off = T._with(CAR.FLAGGED, None, lambda: CAR.config_key(
            ctx, V._models(), CAR.decide()))
        RC.override_for_tests({"enabled": True})
        key_on = T._with(CAR.FLAGGED, None, lambda: CAR.config_key(
            ctx, V._models(), CAR.decide()))
        assert key_off != key_on, "the stroke switch must change the flagged cache key"
        T._clear()
        legacy_route = V._result(ctx)                                  # shipped route: legacy
        assert "stroke_classification_v2" not in legacy_route
        on = T._with(CAR.FLAGGED, None, lambda: V._result(ctx))
        sv = on["stroke_classification_v2"]
        assert sv["state"] == "OK" and sv["experimental"] is True
        assert sv["model"]["state"] == "UNTRAINED" and sv["strokes"]
        for s in sv["strokes"]:
            assert s["status"] != INF.CLASSIFIED and s["predicted_class"] is None
            assert s["provisional"] is True and s["is_ground_truth"] is False
        assert T._digest(on) == T._digest(legacy_ref), "contact / stroke rows must not change"
        blob = json.dumps(sv, default=str)
        assert ".mp4" not in blob and ROOT not in blob and "\\\\" not in blob
        allon = {"court_policy": "shot_consensus", "shuttle_trajectory": True,
                 "temporal_contact": True, "doubles_attribution": True,
                 "contact_diagnostics": False}
        full = T._with(CAR.FLAGGED, allon, lambda: CAR.run(V._models(), frames,
                                                           ctx["analysis"], {}))
        assert full["stroke_classification_v2"]["contact_source"] == SCA.SRC_DETECTOR
        assert full["contact_monitoring"]["stroke_v2"]["model_state"] == "UNTRAINED"
        orig = SCA.run
        SCA.run = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            failed = T._with(CAR.FLAGGED, None, lambda: CAR.run(
                V._models(), frames, ctx["analysis"], {}))
        finally:
            SCA.run = orig
        assert failed["stroke_classification_v2"]["state"] == "LAYER_FAILED"
        assert T._digest(failed) == T._digest(legacy_ref)
        RC.override_for_tests({"enabled": True,
                               "checkpoint": "outputs/stroke_models/BFMD_offline_tcn.pt"})
        refused = T._with(CAR.FLAGGED, None, lambda: CAR.run(
            V._models(), frames, ctx["analysis"], {}))
        rv = refused["stroke_classification_v2"]
        assert rv["model"]["state"] == "LOAD_REFUSED"
        assert all(s["abstention"]["reasons"][0].startswith("MODEL_LOAD_REFUSED")
                   for s in rv["strokes"])
    finally:
        RC.override_for_tests(None)
        T._clear()


# ==================================================================== G: evaluation
def test_11_the_harness_scores_honestly():
    def item(i, truth, pred, group="g1", verified=False, cond="day"):
        p = {"status": "CLASSIFIED", "predicted_class": {"name": pred}} if pred else \
            {"status": "ABSTAINED", "predicted_class": None}
        return {"item_id": i, "group": group, "truth": truth, "prediction": p,
                "contact_verified": verified, "conditions": {"light": cond}}
    items = [item(1, "smash", "smash"), item(2, "smash", "drop"), item(3, "drop", "drop", "g2"),
             item(4, "drop", None, "g2"), item(5, "clear", "OUTSIDE_TAXONOMY:block", "g3",
                                                   verified=True),
             item(6, "UNCERTAIN", "smash"), item(7, None, "smash"),
             item(8, "lift", "lift", "g3", verified=True, cond="night")]
    r = EV.evaluate(items, resamples=200)
    m = r["metrics"]
    assert r["scored"] == 6 and r["excluded_truth_states"] == {"UNCERTAIN": 1, "None": 1}
    assert m["macro_f1_all_nine"] == "NOT_MEASURABLE"
    assert set(m["classes_missing"]) == {"drive", "net_shot", "high_serve", "flick_serve",
                                         "low_serve"}
    assert m["abstention_rate"] == round(1 / 6, 4)
    assert m["selective_accuracy"] == round(3 / 5, 4)
    assert m["accuracy_supplementary"] == round(3 / 6, 4)
    assert m["per_class"]["drop"]["recall"] == 0.5 and m["per_class"]["drop"]["precision"] == 0.5
    assert m["per_class"]["clear"]["recall"] == 0.0 and m["per_class"]["smash"]["low_support"]
    assert r["confusion"]["clear"]["OUTSIDE_TAXONOMY"] == 1
    assert r["confusion"]["drop"]["ABSTAIN"] == 1
    assert r["intervals"]["ci95"]["macro_f1_supported"] is not None
    assert r["by_contact_verification"]["verified"]["n"] == 2
    assert r["by_contact_verification"]["provisional"]["n"] == 4
    assert set(r["by_condition"]["light"]) == {"day", "night"}
    assert str(r["calibration"]).startswith("NOT_EVALUATED")
    one = EV.evaluate([item(1, "smash", "smash")], resamples=50)
    assert one["intervals"]["ci95"]["macro_f1_supported"] is None
    assert EV.baseline_prediction({"status": "CLASSIFIED", "stroke_label": "block"})[
        "predicted_class"]["name"].startswith(EV.OUTSIDE)
    assert EV.baseline_prediction({"status": "CLASSIFIED", "stroke_label": "serve"})[
        "predicted_class"]["name"].startswith(EV.OUTSIDE)
    assert EV.baseline_prediction({"status": "CLASSIFIED", "stroke_label": "smash"})[
        "predicted_class"]["name"] == "smash"
    assert EV.baseline_prediction({"status": "UNKNOWN_LOW_CONFIDENCE",
                                   "stroke_label": None})["status"] == "ABSTAINED"
    base = [item(i, "smash", "drop", "g%d" % (i % 3)) for i in range(9)]
    cand = [item(i, "smash", "smash", "g%d" % (i % 3)) for i in range(9)]
    cmp_ = EV.compare(base, cand, resamples=100)
    assert cmp_["state"] == "COMPARED" and cmp_["macro_f1_difference"] == 1.0
    assert EV.evaluate([], resamples=10)["state"] == "NOTHING_TO_SCORE"


# ==================================================================== F: readiness / final
def test_12_training_and_final_evaluation_refuse_without_their_prerequisites():
    import stroke_evaluation_harness as SEH
    import stroke_training_readiness as STR
    rc = STR.main()
    doc = json.load(open(STR.OUT, encoding="utf-8"))
    assert (doc["status"] == "READY") == all(c["pass"] for c in doc["checks"])
    assert doc["training_or_calibration_permitted"] == (doc["status"] == "READY")
    assert rc == (0 if doc["status"] == "READY" else 1)
    assert "@" not in json.dumps(doc), "no reviewer id may be written"
    with tempfile.TemporaryDirectory() as d:
        saved = (SEH.MANIFEST, SEH.AUTH)
        SEH.MANIFEST, SEH.AUTH = os.path.join(d, "m.json"), os.path.join(d, "a.json")
        try:
            assert SEH.cmd_final() == 2
        finally:
            SEH.MANIFEST, SEH.AUTH = saved


# ==================================================================== I: protection
def test_13_frozen_pipeline_services_checkpoints_and_manifests_are_unchanged():
    from src.external_validation import common as K
    from src.external_validation import manifest as MF
    from src.stroke_multimodal import fingerprint as FP
    import contact_stroke_baseline as B
    before = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "dashboard_wiring",
                                         "protected_r4_before.json"), encoding="utf-8"))
    live = FP.compute()["fingerprint"]
    assert live == before["live_stroke_pipeline_fingerprint"]
    manifest = json.load(open(K.MANIFEST, encoding="utf-8"))
    assert manifest["pipeline_fingerprint"] == live
    MF.verify(manifest)
    authorised = set(before["authorised_sha256"])
    for rel, h in before["protected_sha256"].items():
        if rel not in authorised:
            assert B.sha(rel) == h, f"protected file changed: {rel}"
    assert B.sha("outputs/stroke_models/BFMD_offline_tcn.pt").startswith("cb4b12b225660c1c")


def test_14_the_recorded_real_upload_path_check_covers_the_stroke_layer():
    path = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness",
                        "upload_path_verification.json")
    doc = json.load(open(path, encoding="utf-8"))
    assert doc["all_pass"] is True
    names = [c["check"] for c in doc["checks"]]
    assert any("stroke" in n for n in names), "re-run scripts/upload_path_verification.py"
    sv = doc["steps"]["stroke_v2"]
    assert sv["disabled_equals_legacy"] and sv["model_state"] == "UNTRAINED"
    assert sv["classified"] == 0 and sv["all_provisional"]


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
