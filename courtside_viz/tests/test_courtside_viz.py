"""
courtside_viz - COURTSIDE-style visualization over this project's models and events.

    python -X utf8 courtside_viz/tests/test_courtside_viz.py      (or pytest)

SYNTHETIC ONLY. Perception records are built with the project's own schema constructors and
checked by its validator, so they have exactly the shape RF-DETR, ViTPose and the tracker write.
Videos are drawn into temporary folders outside the repository. No stored analysis, dataset or
real video is read. Where the served stroke model is needed it is loaded through the
dashboard's own loader with weights-only loading forced; the contact detector is a stub that
fixes contacts so a test can name them. Nothing is trained or downloaded.
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import sys
import tempfile

os.environ.setdefault("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "1")
HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
ROOT = os.environ.get("COURTSIDE_VIZ_REPO_ROOT") or os.path.dirname(PKG)
for p in (ROOT, os.path.dirname(PKG)):
    if p not in sys.path:
        sys.path.insert(0, p)
# Safety net: a governance log written during these tests is anchored here, never into the
# user's real anchor journal. Removed when the run ends.
os.environ["BADMINTON_AUDIT_ANCHOR_DIR"] = tempfile.mkdtemp(prefix="csv_anchor_guard_")
import atexit                                                               # noqa: E402
atexit.register(shutil.rmtree, os.environ["BADMINTON_AUDIT_ANCHOR_DIR"], True)

import cv2                                                                  # noqa: E402
import numpy as np                                                          # noqa: E402

from courtside_viz import adapter as AD                                     # noqa: E402
from courtside_viz import court as CT                                       # noqa: E402
from courtside_viz import demo as DM                                        # noqa: E402
from courtside_viz import orchestrator as OR                                # noqa: E402
from courtside_viz import render as RN                                      # noqa: E402
from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M  # noqa: E402
from src.schemas import perception_schema as S                              # noqa: E402

_PASSED, _FAILED = [], []
W, H = DM.REF_W, DM.REF_H
SOUND, FLIPPED, MIRRORED = DM.SOUND_QUAD, DM.FLIPPED_QUAD, DM.MIRRORED_QUAD
CONTACTS = DM.CONTACTS
N = 60
homography, to_court, records = DM.homography, DM.to_court, DM.records

def write_video(path, n=N, w=W, h=H):
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (w, h))
    assert vw.isOpened()
    for t in range(n):
        img = np.full((h, w, 3), (40, 90, 40), np.uint8)
        q = np.asarray([[x * w / W, y * h / H] for x, y in SOUND], np.int32)
        cv2.polylines(img, [q], True, (230, 230, 230), 2)
        cv2.putText(img, "SYNTHETIC %d" % t, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1,
                    (255, 255, 255), 2)
        vw.write(img)
    vw.release()
    return path


def result_with(outcomes):
    """A contact/stroke result as the services shape it, for the adapter and renderer."""
    from streamlit_app.services import stroke_display_taxonomy as TAX
    status_of = {"PREDICTED": ("CLASSIFIED", "drop", 0.91),
                 "ABSTAINED": ("UNKNOWN_LOW_CONFIDENCE", None, 0.41),
                 "ATTRIBUTION_UNRESOLVED": ("NO_HITTER_ASSOCIATION", None, None)}
    events = []
    for (frame, side), outcome in zip(CONTACTS, outcomes):
        status, label, score = status_of[outcome]
        attributed = outcome == "PREDICTED"
        events.append({"frame_id": frame, "timestamp_seconds": frame / 30.0, "side": side,
                       "player_id": "Player 1" if attributed else None,
                       # the tracklet the identity layer bound the contact to (far player)
                       "track_id": 1 if attributed else 2,
                       "stroke_status": status, "stroke_label": label,
                       "stroke": TAX.display_for(label), "stroke_confidence": score,
                       "contact_confidence": 0.9, "rally_id": "RALLY_01",
                       "classification": {"checkpoint": "outputs/stroke_models/x.pt"}})
    return {"events": events, "stroke": {"state": "OK"},
            "contact": {"events": [{"frame": f, "side": s} for f, s in CONTACTS]},
            "models": {"stroke_available": True,
                       "stroke_model": {"model_version": "stroke_temporal_model/1"}}}


def tmp():
    return tempfile.mkdtemp(prefix="csv_test_")


# ==================================================================== 1-3 court frames
def test_01_the_two_court_frames_are_one_reflection_apart():
    for x, y in ((0.0, 0.0), (1.2, 3.4), (COURT_WIDTH_M, COURT_LENGTH_M)):
        cx, cy = CT.project_to_courtside(x, y)
        assert cx == x and abs(cy - (COURT_LENGTH_M - y)) < 1e-9, (cx, cy)
        bx, by = CT.courtside_to_project(cx, cy)
        assert bx == x and abs(by - y) < 1e-9, (bx, by)
    assert CT.half_of(1.0) == "FAR" and CT.half_of(COURT_LENGTH_M - 1.0) == "NEAR"
    # the project's far baseline is COURTSIDE's y = 13.40, its near baseline COURTSIDE's 0
    assert CT.project_to_courtside(0.0, 0.0)[1] == COURT_LENGTH_M
    assert CT.project_to_courtside(0.0, COURT_LENGTH_M)[1] == 0.0


def test_02_positions_keep_their_side_and_their_left_right():
    rec = records(n=1)[0]
    view = AD.frame_view(rec)
    assert view["court"]["state"] == CT.COURT_SOUND, view["court"]
    far, near = view["players"]
    assert CT.half_of(far["court_xy"][1]) == "FAR" and CT.half_of(near["court_xy"][1]) == "NEAR"
    # a foot moved to the image-left lands at a smaller court x
    Hm = rec["court"]["homography_image_to_court"]
    assert to_court(Hm, 400, 580)[0] < to_court(Hm, 900, 580)[0]
    # and the mini-court draws far above near, as the camera sees it
    assert CT.to_px(*far["court_xy"])[1] < CT.to_px(*near["court_xy"])[1]


def test_03_a_flipped_or_mirrored_court_places_nobody():
    for quad, reason in ((FLIPPED, "FLIPPED"), (MIRRORED, "MIRRORED")):
        rec = records(quad, n=1)[0]
        view = AD.frame_view(rec)
        assert view["court"]["state"] == CT.COURT_FAILED, view["court"]
        assert reason in view["court"]["reasons"], view["court"]
        assert all(p["court_xy"] is None and p["court_xy_status"] == CT.COURT_FAILED
                   for p in view["players"])
        vm = AD.build([rec])
        drawn = RN.minimap(vm, 0)
        blank = CT.render_minimap()
        # no player dot was drawn; only the refusal text differs from the blank court
        diff = np.any(drawn != blank, axis=2)
        ys, xs = np.nonzero(diff)
        assert len(ys) and ys.max() < 40, "something other than the refusal text was drawn"
    # no court at all
    rec = records(n=1)[0]
    rec["court"] = S.make_court(False, reason_invalid="NO_LINES")
    assert AD.frame_view(rec)["court"]["state"] == CT.COURT_NONE


# ==================================================================== 4-6 adapter
def test_04_the_adapter_maps_the_project_schema_and_invents_nothing():
    recs = records(n=3)
    for r in recs:
        S.validate(r)                 # the fixtures have exactly the shape the pipeline writes
    view = AD.frame_view(recs[0])
    p = view["players"][0]
    assert p["track_label"] == "T1" and p["track_id"] == 1
    assert len(p["keypoints"]) == 17 and p["keypoints"][15][2] == 0.9
    assert view["shuttle"]["court_xy"] == AD.UNAVAILABLE      # no court position for a shuttle
    bare = records(n=1, pose=False, shuttle=False)[0]
    S.validate(bare)
    bv = AD.frame_view(bare)
    assert bv["shuttle"] is None and all(q["keypoints"] is None for q in bv["players"])
    assert "player" not in p and "name" not in p              # a track is never a person here


def test_05_events_show_a_label_only_when_the_classifier_named_one():
    ev = AD.event_views(result_with(["PREDICTED", "ATTRIBUTION_UNRESOLVED"]))
    a, b = ev[20], ev[40]
    assert (a["outcome"], a["label"], a["score"], a["player"]) == \
        ("PREDICTED", "Drop", 0.91, "Player 1")
    assert (b["outcome"], b["label"], b["score"], b["player"]) == \
        ("ATTRIBUTION_UNRESOLVED", None, None, AD.UNATTRIBUTED)
    withheld = AD.event_views(result_with(["ABSTAINED", "ABSTAINED"]))[20]
    assert withheld["label"] is None and withheld["score"] is None
    assert RN.call_text(a) == "DROP  score 0.91" and "%" not in RN.call_text(a)
    assert RN.call_text(withheld) == "STROKE WITHHELD"
    assert RN.call_text(b) == "NO HITTER - NOT CLASSIFIED"
    forged = dict(withheld, label="Smash")                     # a label on a non-prediction
    assert RN.call_text(forged) == "STROKE WITHHELD"
    # the adapter's own guard, independent of the trace: an upstream row that wrongly carries
    # a label and a score on an abstention is drawn without either
    from streamlit_app.services import stroke_report_diagnostics as SRD
    real = SRD.event_trace
    SRD.event_trace = lambda result, diagnostics=None: [
        dict(r, label="Smash", source_label="smash", score=0.97) for r in real(result,
                                                                              diagnostics)]
    try:
        leaked = AD.event_views(result_with(["ABSTAINED", "ATTRIBUTION_UNRESOLVED"]))
    finally:
        SRD.event_trace = real
    assert [(v["label"], v["score"]) for v in leaked.values()] == [(None, None), (None, None)]


def test_06_every_layer_draws_what_the_records_hold_and_nothing_else():
    recs = records()
    vm = AD.build(recs, result_with(["PREDICTED", "ABSTAINED"]))
    frame = np.zeros((H, W, 3), np.uint8)
    out = RN.annotate(frame, recs[20], vm, 20)
    d = out["drawn"]
    assert d["base"] is True and d["skeletons"] == 2 and d["minimap"] is True
    assert d["trail_points"] == RN.TRAIL_FRAMES + 1 and d["rings"] == 1
    # the ring sits on the shuttle of the contact frame
    sx, sy = (int(v) for v in vm["frames"][20]["shuttle"]["xy"])
    assert out["image"][sy - 14:sy + 14, sx - 14:sx + 14].any()
    # without pose or shuttle, those layers draw nothing
    bare = records(pose=False, shuttle=False)
    vb = AD.build(bare, result_with(["PREDICTED", "ABSTAINED"]))
    db = RN.annotate(frame, bare[20], vb, 20)["drawn"]
    assert (db["skeletons"], db["trail_points"], db["rings"]) == (0, 0, 0)


# ==================================================================== 7 replay
def test_07_the_court_replay_needs_no_video():
    real = cv2.VideoCapture

    def refuse(*a, **k):
        raise AssertionError("the replay opened a video")

    cv2.VideoCapture = refuse
    try:
        vm = AD.build(records(), result_with(["PREDICTED", "ABSTAINED"]))
        r = RN.replay_frame(vm, 20)
    finally:
        cv2.VideoCapture = real
    assert r["court_state"] == CT.COURT_SOUND and r["image"].shape[2] == 3


# ==================================================================== 8-12 orchestrator
class _Gate:
    def __init__(self, verdict, sha):
        self.verdict, self.sha, self.calls = verdict, sha, []

    def check(self, sha, path, uses):
        self.calls.append((sha, tuple(uses)))
        return {"verdict": self.verdict if sha == self.sha else "BLOCKED",
                "reasons": [] if self.verdict == "PASS" else ["NO_RIGHTS_DECLARATION"]}


def test_08_an_uncleared_video_is_refused_before_a_byte_is_read():
    from four_player_annotation import rights as R
    d = tmp()
    try:
        path = write_video(os.path.join(d, "v.mp4"), n=5)
        real_fp = R.fingerprint
        R.fingerprint = lambda p: (_ for _ in ()).throw(AssertionError("bytes were read"))
        seen = []
        try:
            for verdict in ("BLOCKED", "FAIL"):
                try:
                    OR.run(path, "a" * 64, _Gate(verdict, "a" * 64), d,
                           perceive=lambda *a: seen.append("perceive"),
                           analyse=lambda *a: seen.append("analyse"))
                    raise AssertionError("not refused")
                except OR.Refused as exc:
                    assert "NOT_CLEARED_FOR_PRODUCT_USE" in str(exc)
        finally:
            R.fingerprint = real_fp
        assert seen == []
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_09_cleared_records_do_not_clear_other_bytes():
    d = tmp()
    try:
        path = write_video(os.path.join(d, "v.mp4"), n=5)
        seen = []
        try:
            OR.run(path, "b" * 64, _Gate("PASS", "b" * 64), d,
                   perceive=lambda *a: seen.append(1), analyse=lambda *a: seen.append(1))
            raise AssertionError("not refused")
        except OR.Refused as exc:
            assert "NOT_THE_CLEARED_BYTES" in str(exc)
        assert seen == []
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_10_end_to_end_on_a_cleared_synthetic_video_each_stage_runs_once():
    """The project gate (a synthetic world cleared for 'product' on ITS video only), the served
    stroke model, the real report diagnostics - and one call per stage."""
    from streamlit_app.services import contact_stroke_service as CSS
    d = tmp()
    try:
        world = DM.world(d, fresh=True)
        gate = world["gate"]
        assert gate.check(world["sha256"], world["video_path"],
                          ("product",))["verdict"] == "PASS"
        n, w, h = DM.video_shape(world["video_path"])
        recs = records(n=n, scale=w / float(W))
        calls = {"perceive": 0, "analyse": 0, "classify": 0}
        bundle = CSS.load_models()
        bundle.contact = DM.StubContactDetector()
        real = bundle.stroke.classify_contact

        def counting(*a, **k):
            calls["classify"] += 1
            return real(*a, **k)

        bundle.stroke.classify_contact = counting

        def perceive(path, start, seconds):
            calls["perceive"] += 1
            return recs, {"stride": 1}

        def analyse(records_, analysis):
            calls["analyse"] += 1
            return CSS.analyse(bundle, records_, analysis, {})

        out = OR.run(world["video_path"], world["sha256"], gate, os.path.join(d, "out"),
                     perceive=perceive, analyse=analyse)
        assert (calls["perceive"], calls["analyse"]) == (1, 1), calls
        assert calls["classify"] == len(CONTACTS), calls       # once per contact, no more
        assert out["gate"]["verdict"] == "PASS" and out["contacts"] == len(CONTACTS)
        assert out["stroke_model_status"] in ("PREDICTED", "ABSTAINED"), out["by_outcome"]
        r = out["rendered"]
        assert r["ok"] and r["frames_written"] == n and r["frames_with_record"] == n
        assert r["skeletons"] == 2 * n and r["rings"] > 0 and r["minimap_frames"] == n
        assert os.path.getsize(r["path"]) > 0
        # the same gate refuses the demo world's grant for any other bytes
        other = write_video(os.path.join(d, "other.mp4"), n=5)
        from four_player_annotation import rights as R
        try:
            OR.run(other, R.fingerprint(other), gate, os.path.join(d, "out2"),
                   perceive=perceive, analyse=analyse)
            raise AssertionError("the demo grant cleared another video")
        except OR.Refused:
            pass
        assert calls["perceive"] == 1
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_11_the_default_perception_is_the_project_pipeline_called_once():
    import src.unified_pipeline as UP
    made, runs = [], []

    class FakePipeline:
        def __init__(self, cfg, base, device=None):
            made.append(cfg)
            self.device = "cpu"

        def run(self, video, on_record=None, on_frame=None):
            runs.append(video)
            for r in records(n=3):
                on_record(r)
            return {}

    real = UP.UnifiedPerceptionPipeline
    UP.UnifiedPerceptionPipeline = FakePipeline
    try:
        recs, meta = OR.perceive_with_project_pipeline("synthetic.mp4", 1.5, 4.0)
    finally:
        UP.UnifiedPerceptionPipeline = real
    assert len(made) == 1 and runs == ["synthetic.mp4"] and len(recs) == 3
    cfg = made[0]
    assert cfg["video"] == {"start_sec": 1.5, "seconds": 4.0}
    assert cfg["output"]["annotated_video"] is False
    assert cfg["benchmark"]["enabled"] is False


def test_12_the_analysis_models_load_once_per_process():
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    loads = []
    real = (CSS.load_models, CSS.analyse, CID.apply, dict(OR._MODELS))
    CSS.load_models = lambda: loads.append(1) or object()
    CSS.analyse = lambda b, r, a, l: {"events": []}
    CID.apply = lambda res, r, a: res
    OR._MODELS.update({"bundle": None, "loads": 0})
    try:
        OR.analyse_with_project_services([], {})
        OR.analyse_with_project_services([], {})
    finally:
        CSS.load_models, CSS.analyse, CID.apply = real[:3]
        OR._MODELS.clear()
        OR._MODELS.update(real[3])
    assert loads == [1]


# ==================================================================== 13-14 safety
def test_13_licence_isolation_and_no_frozen_file_touched():
    banned = re.compile(r"^\s*(import|from)\s+(ultralytics|yolo|torch\.optim)|\.fit\(|"
                        r"\.train\(\)|load_state_dict|hf_hub_download|from_pretrained", re.M)
    for dp, dn, fn in os.walk(PKG):
        dn[:] = [x for x in dn if x not in ("__pycache__", "tests")]
        for f in fn:
            if f.endswith(".py"):
                m = banned.search(open(os.path.join(dp, f), encoding="utf-8").read())
                assert m is None, (f, m.group(0))
            assert not f.lower().endswith((".mp4", ".mov", ".jpg", ".png", ".pt", ".pth",
                                           ".onnx", ".db", ".duckdb")), f
    notice = open(os.path.join(PKG, "LICENSE_COURTSIDE.txt"), encoding="utf-8").read()
    assert "MIT License" in notice and "Jayden Lim" in notice and "5c356f05" in notice
    # Owner decision 2026-11-02: the overlay is embedded in the coach dashboard. Exactly one
    # production file may name this package, and only its drawing code: its orchestrator runs models.
    embedded = os.path.join(ROOT, "streamlit_app", "services", "courtside_overlay_service.py")
    uses = re.compile(r"\bcourtside_viz\b")
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for f in fn:
                if f.endswith((".py", ".yaml", ".yml", ".json")):
                    path = os.path.join(dp, f)
                    text = open(path, encoding="utf-8", errors="ignore").read()
                    if os.path.normcase(path) == os.path.normcase(embedded):
                        imported = set(re.findall(r"from courtside_viz import (\w+)", text))
                        assert imported == {"adapter", "render"}, imported
                        assert "orchestrator" not in text.replace("its orchestrator", "")
                        continue
                    assert not uses.search(text), path
    # the pinned analysis service is byte-identical
    sha = hashlib.sha256(open(os.path.join(ROOT, "streamlit_app", "services",
                                           "contact_stroke_service.py"), "rb").read())
    assert sha.hexdigest().startswith("6aa2a68c0745b745")
    assert not os.path.exists(os.path.join(PKG, "pages"))


def test_14_the_viewer_app_renders_the_synthetic_demo():
    from streamlit.testing.v1 import AppTest
    d = tmp()
    os.environ["COURTSIDE_VIZ_DEMO_DIR"] = d
    try:
        at = AppTest.from_file(os.path.join(PKG, "app.py"), default_timeout=600)
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        assert any("SYNTHETIC" in w.value for w in at.warning)
        assert len(at.get("image")) >= 2         # annotated frame + court replay
    finally:
        os.environ.pop("COURTSIDE_VIZ_DEMO_DIR", None)
        import streamlit as st
        st.cache_resource.clear()
        st.cache_data.clear()
        shutil.rmtree(d, ignore_errors=True)


# ==================================================================== 15-17 layers in detail
def test_15_the_skeleton_draws_existing_keypoints_above_the_confidence_floor_only():
    rec = records(n=1)[0]
    kps = rec["players"][1]["pose"]["keypoints"]          # the near player
    kps[9]["confidence"] = 0.1                            # left wrist below the floor
    view = AD.frame_view(rec)
    near = view["players"][1]
    img = np.zeros((H, W, 3), np.uint8)
    RN.draw_skeleton(img, near["keypoints"], (0, 255, 0))
    k = near["keypoints"]

    def lit(a, b):
        x, y = int((k[a][0] + k[b][0]) / 2), int((k[a][1] + k[b][1]) / 2)
        return bool(img[y - 1:y + 2, x - 1:x + 2].any())

    assert lit(5, 7) and lit(6, 8) and lit(13, 15)        # bones between confident joints
    assert not lit(7, 9)                                  # the elbow-wrist bone is not drawn
    # the joints are the record's own coordinates, unchanged
    assert k[15][:2] == (kps[15]["x"], kps[15]["y"])


def test_16_the_trail_is_chronological_fading_and_never_fills_a_gap():
    recs = records(n=20)
    keep = {10, 12, 15}
    for r in recs:
        if r["frame_index"] not in keep:
            r["shuttle"] = None
    view = AD.build(recs)
    img = np.zeros((H, W, 3), np.uint8)
    assert RN.draw_trail(img, view, 15) == 3              # only the detections that exist
    xy = {f: tuple(int(v) for v in view["frames"][f]["shuttle"]["xy"]) for f in keep}
    old, new = img[xy[10][1], xy[10][0]], img[xy[15][1], xy[15][0]]
    assert int(new.sum()) > int(old.sum()) > 0            # older points fade
    # nothing is drawn where the shuttle was NOT detected (frame 11's position)
    y11 = int((210 + 11 * 15 + 0) * 1.0)
    assert not img[y11 - 1:y11 + 2, 652:654].any()
    # and a frame after the trail window draws none of them
    assert RN.draw_trail(np.zeros((H, W, 3), np.uint8), view, 15 + RN.TRAIL_FRAMES + 1) == 0


def test_17_the_replay_marks_only_an_attributed_contact_on_the_court():
    recs = records()
    view = AD.build(recs, result_with(["PREDICTED", "ATTRIBUTION_UNRESOLVED"]))
    first = RN.replay_frame(view, 20, scale=28.0)
    assert first["contact_marker"] is True
    far = view["frames"][20]["players"][0]["court_xy"]
    assert RN.contact_court_position(view, view["events"][20]) == far
    px, py = CT.to_px(far[0], far[1], 28.0)
    ring = first["image"][py - 13:py + 14, px - 13:px + 14]
    assert (ring == np.array(RN.RING_C, np.uint8)).all(axis=2).any()
    # the unresolved contact is stated, not placed
    second = RN.replay_frame(view, 40, scale=28.0)
    assert second["contact_marker"] is False
    assert RN.contact_court_position(view, view["events"][40]) is None
    # each guard holds on its own: the adapter drops the tracklet of an unattributed contact,
    # and the replay refuses an UNATTRIBUTED hitter even when handed a tracklet
    assert view["events"][40]["track_id"] is None
    forged = dict(view["events"][40], track_id=2)
    assert RN.contact_court_position(view, forged) is None
    # an unsound court at the contact frame places no marker either
    bad = records(FLIPPED)
    vb = AD.build(bad, result_with(["PREDICTED", "ATTRIBUTION_UNRESOLVED"]))
    assert RN.replay_frame(vb, 20)["contact_marker"] is False


# ============================================ side-first attribution and landing (round 2)
LAYERS_ON = {"side_first_attribution": True, "landing_estimate": True}
RALLY = ((8, 2), (26, 1), (44, 2), (62, 1))


def _synthetic_rally(width):
    from src.contact_events import synthetic_rally as SR
    return SR.scaled(SR.rally(contacts=RALLY, landing_m=(4.6, 11.6), final_frames=20,
                              settle_frames=8), width / 1280.0)


def test_18_the_gated_path_attaches_the_layers_once_and_only_when_switched_on():
    """On the cleared synthetic video: the same perception and analysis calls as before, the
    layers attached to that one result, and nothing new at all while the switch is off."""
    from src.contact_events import synthetic_rally as SR
    from src.contact_events import trajectory_layers as TRL
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    d = tmp()
    try:
        world = DM.world(d, fresh=True)
        n, w, h = DM.video_shape(world["video_path"])
        syn = _synthetic_rally(w)
        outs = {}
        for label, switch in (("off", None), ("on", LAYERS_ON)):
            calls = {"perceive": 0, "analyse": 0}
            bundle = CSS.ModelBundle()
            bundle.contact = SR.StubContactDetector(syn["contacts"])

            def perceive(path, start, seconds):
                calls["perceive"] += 1
                return copy.deepcopy(syn["records"]), {"stride": 1}

            def analyse(records_, analysis):
                calls["analyse"] += 1
                return CID.apply(CSS.analyse(bundle, records_, analysis, {}), records_, analysis)
            TRL.override_for_tests(switch)
            try:
                outs[label] = OR.run(world["video_path"], world["sha256"], world["gate"],
                                     os.path.join(d, label), perceive=perceive, analyse=analyse)
            finally:
                TRL.override_for_tests(None)
            assert (calls["perceive"], calls["analyse"], bundle.contact.calls) == (1, 1, 1), calls
        off, on = outs["off"], outs["on"]
        assert "trajectory_layers" not in off
        assert "landings" not in off["view"] and "side_first_attribution" not in off["view"]
        assert not {"side_first_attribution", "landing_estimate"} & set(off["result"])
        assert "landing_marker_frames" not in off["rendered"]
        # switched on: the layers sit on the same result the view and the report read
        assert on["trajectory_layers"]["switch"] == {**TRL.DEFAULTS, **LAYERS_ON}
        assert on["trajectory_layers"]["landing_estimate"]["by_status"]["ESTIMATED"] == 1
        att = on["view"]["side_first_attribution"]
        # the serve (no shuttle seen before it) cannot be decided by the shuttle's path: UNKNOWN
        assert [att[f]["track_label"] for f, _ in RALLY] == [None, "T1", "T2", "T1"]
        assert att[8]["attribution"] == "UNKNOWN" and att[8]["reasons"] == ["SIDE_UNRESOLVED"]
        land = [x for x in on["view"]["landings"] if x["status"] == "ESTIMATED"]
        assert len(land) == 1 and abs(land[0]["court_xy"][0] - 4.6) < 0.1 and \
            abs(land[0]["court_xy"][1] - 11.6) < 0.1
        lf = land[0]["landing_frame"]
        assert on["rendered"]["landing_marker_frames"] == min(n - 1, lf + RN.LAND_FRAMES) - lf + 1
        # everything the report already showed is unchanged
        for k in ("contacts", "stroke_model_status", "by_outcome", "court_states", "records"):
            assert on[k] == off[k], k
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_19_a_landing_is_drawn_only_when_estimated_and_only_on_a_sound_court():
    from src.contact_events import synthetic_rally as SR
    syn = SR.rally(contacts=RALLY, landing_m=(4.6, 11.6), final_frames=20, settle_frames=8)
    lf = 82
    result = {"events": [], "landing_estimate": {"state": "OK", "records": [
        {"status": "ESTIMATED", "contact_frame": 62, "landing_frame": lf,
         "court_xy_m": [4.6, 11.6], "uncertainty_m": 0.1, "line_call": {"call": "IN"},
         "half": "NEAR", "reasons": []},
        {"status": "ABSTAINED", "contact_frame": 30, "landing_frame": 40, "court_xy_m": None,
         "reasons": ["SHUTTLE_LEFT_THE_FRAME"]}]},
        "side_first_attribution": {"state": "OK", "records": [
            {"frame": 62, "attribution": "TRACK", "track_id": 1, "side": "top",
             "confidence": 0.9, "reasons": []},
            {"frame": 44, "attribution": "UNKNOWN", "track_id": 7, "side": "bottom",
             "confidence": 0.4, "reasons": ["SIDE_EVIDENCE_CONFLICT"]}]}}
    view = AD.build(syn["records"], result, frame_wh=(1280, 720))
    assert [x["status"] for x in view["landings"]] == ["ESTIMATED", "ABSTAINED"]
    assert "court_xy" not in view["landings"][1]          # an abstention carries no point
    assert view["side_first_attribution"][44] == {"attribution": "UNKNOWN", "track_label": None,
                                                  "side": None, "confidence": None,
                                                  "reasons": ["SIDE_EVIDENCE_CONFLICT"]}
    assert RN.landings_on(view, lf + 3) and not RN.landings_on(view, lf - 1)
    # the marker expires: checked on frames the records HOLD (a frame past the records draws
    # nothing anyway, so testing there would prove nothing)
    early = copy.deepcopy(result)
    early["landing_estimate"]["records"][0]["landing_frame"] = 30
    ve = AD.build(syn["records"], early, frame_wh=(1280, 720))
    last = 30 + RN.LAND_FRAMES
    assert last + 1 in ve["frames"]
    assert RN.landings_on(ve, last) and not RN.landings_on(ve, last + 1)
    assert RN.replay_frame(view, lf + 3)["landing_marker"] is True
    # an estimate is labelled as one, with its uncertainty; a refusal says it was refused
    assert RN.replay_frame(view, lf + 3)["layer_labels"] == [
        "landing (est.) IN +/-0.10 m, unverified"]
    assert RN.replay_frame(view, 33)["layer_labels"] == [
        "landing refused: SHUTTLE_LEFT_THE_FRAME"]
    assert RN.replay_frame(view, 30 + RN.LAND_FRAMES + 1)["layer_labels"] == []
    assert RN.side_first_text(view["side_first_attribution"][44]) == \
        "side-first: UNKNOWN SIDE_EVIDENCE_CONFLICT"
    assert RN.side_first_text(view["side_first_attribution"][62]) == \
        "side-first (unverified): T1 top"
    img = RN.minimap(view, lf + 3, 28.0)
    px, py = CT.to_px(4.6, 11.6, 28.0)
    assert (img[py - 4:py + 5, px - 4:px + 5] == np.array(RN.LAND_C, np.uint8)).all(axis=2).any()
    # the same landing on a frame whose own court fails the check is not drawn
    bad = copy.deepcopy(syn["records"])
    for rec in bad:
        rec["court"]["homography_image_to_court"] = SR.image_to_court_h(SR.ROTATED_QUAD)
    vb = AD.build(bad, result, frame_wh=(1280, 720))
    assert RN.landings_on(vb, lf + 3) == [] and RN.replay_frame(vb, lf + 3)["landing_marker"] is False
    # a layer that failed draws nothing and adds no key
    failed = {"events": [], "landing_estimate": {"available": False, "state": "LAYER_FAILED"}}
    assert "landings" not in AD.build(syn["records"], failed)


def test_21_the_gated_path_runs_in_order_and_refuses_before_any_layer():
    """With the layers switched on: an uncleared video is refused before perception, analysis or
    any layer runs; a cleared one runs gate, byte check, perception, analysis, layers,
    diagnostics, view and render - in that order, once each."""
    from four_player_annotation import rights as R
    from src.contact_events import synthetic_rally as SR
    from src.contact_events import trajectory_layers as TRL
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    from streamlit_app.services import stroke_report_diagnostics as SRD
    d = tmp()
    log = []
    patched = []

    def spy(obj, name, tag):
        real = getattr(obj, name)

        def wrapper(*a, **k):
            log.append(tag)
            return real(*a, **k)
        setattr(obj, name, wrapper)
        patched.append((obj, name, real))
    try:
        world = DM.world(d, fresh=True)
        n, w, h = DM.video_shape(world["video_path"])
        syn = _synthetic_rally(w)
        bundle = CSS.ModelBundle()
        bundle.contact = SR.StubContactDetector(syn["contacts"])

        def perceive(path, start, seconds):
            log.append("perceive")
            return copy.deepcopy(syn["records"]), {"stride": 1}

        def analyse(records_, analysis):
            log.append("analyse")
            return CID.apply(CSS.analyse(bundle, records_, analysis, {}), records_, analysis)
        spy(world["gate"], "check", "gate")
        spy(R, "fingerprint", "bytes")
        spy(TRL, "attach", "layers")
        spy(SRD, "diagnose", "diagnose")
        spy(AD, "build", "view")
        spy(RN, "render_video", "render")
        TRL.override_for_tests(LAYERS_ON)
        # uncleared bytes: a second synthetic video the records know nothing about
        other = os.path.join(d, "other.mp4")
        write_video(other)
        try:
            OR.run(other, "0" * 64, world["gate"], os.path.join(d, "x"), perceive=perceive,
                   analyse=analyse)
            raise AssertionError("an uncleared video was processed")
        except OR.Refused:
            pass
        assert log == ["gate"], log
        log.clear()
        OR.run(world["video_path"], world["sha256"], world["gate"], os.path.join(d, "ok"),
               perceive=perceive, analyse=analyse)
        assert log == ["gate", "bytes", "perceive", "analyse", "layers", "diagnose", "view",
                       "render"], log
    finally:
        TRL.override_for_tests(None)
        for obj, name, real in reversed(patched):
            setattr(obj, name, real)
        shutil.rmtree(d, ignore_errors=True)


def test_20_without_the_layers_the_view_and_the_drawing_are_what_they_were():
    recs = records()
    view = AD.build(recs, result_with(["PREDICTED", "ATTRIBUTION_UNRESOLVED"]))
    assert set(view) == {"view_version", "frames", "events", "court_states", "court_frame"}
    assert set(RN.replay_frame(view, 20)) == {"image", "court_state", "contact_marker"}
    drawn = RN.annotate(np.zeros((H, W, 3), np.uint8), recs[20], view, 20)["drawn"]
    assert set(drawn) == {"base", "skeletons", "trail_points", "rings", "minimap"}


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
