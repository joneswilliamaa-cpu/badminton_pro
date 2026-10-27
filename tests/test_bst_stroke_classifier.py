"""
BST stroke classifier (src/stroke_bst): upstream equivalence, input validation, player isolation,
fail-closed behaviour and isolation from the production path.

    python tests/test_bst_stroke_classifier.py      (or pytest)

EVERY CHECKPOINT HERE IS SYNTHETIC: deterministic, UNTRAINED weights written to a temporary folder,
used only to exercise loading, validation and the result contract. No pretrained BST weight is
present in this repository, and no result here is a stroke classification of real play.
Real perception records are only read (no write, no network).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                       # noqa: E402
import torch                                                             # noqa: E402

from src.stroke_bst import classifier as C                              # noqa: E402
from src.stroke_bst import labels as L                                  # noqa: E402
from src.stroke_bst import model as M                                   # noqa: E402
from src.stroke_bst import preprocessing as PP                          # noqa: E402
from src.stroke_bst import segmentation as SEG                          # noqa: E402

_PASSED, _FAILED = [], []
GOLDEN = json.load(open(os.path.join(ROOT, "tests", "fixtures", "bst_upstream_golden.json"),
                        encoding="utf-8"))
VIDEO = {"fps": 30.0, "width": 1280, "height": 720, "match_format": "SINGLES"}
H = [[0.01, 0.0, 0.0], [0.0, 0.02, 0.0], [0.0, 0.0, 1.0]]    # px -> metres: x/100, y/50
TOP, BOTTOM = (300.0, 150.0), (300.0, 550.0)                   # ankle pixels -> y 3.0 m / 11.0 m
VARIANT_30 = {"architecture": "BST_CG_AP", "taxonomy": "bst_shuttleset_merged_25",
              "seq_len": 30, "pose_style": "JnB_bone", "segmentation": "middle_in_a_sec"}


# ==================================================================== helpers
def det_value(name, shape, k):
    """Deterministic, input-sensitive weights (tests/fixtures/bst_upstream_golden.json
    model_forward was produced by the UPSTREAM model with exactly these)."""
    z = np.random.default_rng(10000 + k).standard_normal(size=tuple(shape))
    if name.endswith("running_var"):
        return 1.0 + 0.2 * np.abs(z)
    if name.endswith("running_mean"):
        return 0.1 * z
    if len(shape) == 1 and name.endswith("weight"):
        return 1.0 + 0.1 * z
    if name.endswith("bias"):
        return 0.02 * z
    if "embedding" in name or "token" in name:
        return 0.5 * z
    return z / np.sqrt(max(1, int(np.prod(shape[1:]))))


def det_state(in_dim, seq, ncls, force_class=None):
    net = M.build(in_dim, seq, ncls)
    sd = net.state_dict()
    out = {}
    for k, (n, p) in enumerate(sd.items()):
        out[n] = torch.from_numpy(det_value(n, p.shape, k)).to(p.dtype) \
            if p.dtype.is_floating_point else p.clone()
    if force_class is not None:
        out["mlp_head.mlp.mlp.3.bias"][force_class] = 50.0
    return out


def checkpoint(tmp, in_dim=72, seq=30, ncls=25, force_class=None, state=None, name="ck.pt"):
    path = os.path.join(tmp, name)
    torch.save(state if state is not None else det_state(in_dim, seq, ncls, force_class), path)
    data = open(path, "rb").read()
    return {"path": path, "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data),
            "source_url": "test://synthetic-untrained", "upstream_commit": M.UPSTREAM_COMMIT,
            "licence_evidence": "synthetic test weights", "owner_approval_reference": "test-only"}


def config(tmp, **kw):
    doc = {"enabled": True, "variant": dict(VARIANT_30), "checkpoint": None, "device": "cpu",
           "batch_size": 4, "quality": {}}
    for k, v in kw.items():
        if k == "quality":
            doc["quality"].update(v)
        elif k == "variant":
            doc["variant"].update(v)
        else:
            doc[k] = v
    path = os.path.join(tmp, "cfg_%d.json" % len(os.listdir(tmp)))
    json.dump(doc, open(path, "w", encoding="utf-8"))
    return C.load_config(path)


def player(tid, ankle, f=0, status="MEDIUM", provenance="detected", is_player=True):
    ax, ay = ankle
    kp = np.zeros((17, 2))
    for j in range(17):
        kp[j] = (ax + (j % 5 - 2) * 6.0, ay - 160.0 + j * 9.0)
    kp[9] += (0.0, -3.0 * (f % 7))                     # a moving wrist: a temporal signal
    kp[15], kp[16] = (ax - 5.0, ay), (ax + 5.0, ay)     # ankle mean = (ax, ay)
    x0, y0 = kp.min(0) - 5.0
    x1, y1 = kp.max(0) + 5.0
    return {"bbox": [float(x0), float(y0), float(x1), float(y1)], "local_track_id": tid,
            "provenance": provenance, "is_player": is_player,
            "pose": {"status": status, "keypoints": [{"x": float(x), "y": float(y),
                                                      "confidence": 0.9} for x, y in kp]}}


def record(f, players=None, shuttle=(640.0, 360.0), court_valid=True, hom=H,
           shuttle_status="ACCEPTED", shuttle_prov="DETECTOR"):
    if players is None:
        players = [player(1, TOP, f), player(2, BOTTOM, f)]
    sh = None if shuttle is None else {
        "bbox": [shuttle[0] - 3, shuttle[1] - 3, shuttle[0] + 3, shuttle[1] + 3],
        "confidence": 0.8, "provenance": shuttle_prov, "temporal_status": shuttle_status}
    return {"frame_index": f, "timestamp_seconds": f / 30.0, "players": players, "shuttle": sh,
            "court": {"valid": court_valid, "homography_image_to_court": hom}}


def recs(start, end, **kw):
    return {f: record(f, **kw) for f in range(start, end)}


def win(frame=100, fps=30.0, status="CONTACT_CANDIDATE", strategy="middle_in_a_sec"):
    w = SEG.window(frame, fps, strategy)
    return {**w, "event_id": "e%d" % frame, "frame_index": frame, "contact_status": status,
            "time": {"t": frame / fps}, "strategy": strategy}


def clf(tmp, **kw):
    return C.BSTStrokeClassifier(config(tmp, **kw))


def with_tmp(fn):
    def run():
        tmp = tempfile.mkdtemp(prefix="bst_test_")
        try:
            fn(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    run.__name__ = fn.__name__
    return run


# ==================================================================== upstream equivalence
def test_01_label_orders_match_upstream():
    assert L.SHUTTLESET_MERGED_25 == GOLDEN["labels"]["shuttleset_merged_25"]
    assert L.SHUTTLESET_35 == GOLDEN["labels"]["shuttleset_35"]
    assert L.BADMINTONDB_18 == GOLDEN["labels"]["badmintondb_18"]
    assert L.N_CLASSES == {"bst_shuttleset_merged_25": 25, "bst_shuttleset_35": 35,
                           "bst_badmintondb_18": 18}
    assert L.describe("bst_shuttleset_merged_25", 0)["unknown"] is True
    assert L.describe("bst_shuttleset_35", 34)["unknown"] is True
    assert not any(L.describe("bst_badmintondb_18", i)["unknown"] for i in range(18))
    d = L.describe("bst_shuttleset_merged_25", 3)
    assert (d["label"], d["hitter_side"]) == ("smash", "TOP"), d
    d = L.describe("bst_shuttleset_merged_25", 15)
    assert (d["label"], d["hitter_side"]) == ("smash", "BOTTOM"), d
    d = L.describe("bst_badmintondb_18", 4)
    assert (d["label"], d["hitter_side"]) == ("net_kill", "BOTTOM"), d


def test_02_bst_labels_are_never_mapped_to_production():
    try:
        L.to_production_taxonomy("bst_shuttleset_merged_25", 3)
        raise AssertionError("mapping must be refused")
    except L.MappingRefused:
        pass
    for bad in (-1, 25, True, 1.0):
        try:
            L.describe("bst_shuttleset_merged_25", bad)
            raise AssertionError("class id %r must be refused" % (bad,))
        except ValueError:
            pass


def test_03_joint_order_and_bones_match_upstream_and_the_pose_model():
    from src.components.pose_estimator import COCO17_KEYPOINT_NAMES
    assert tuple(PP.COCO17) == tuple(COCO17_KEYPOINT_NAMES)
    assert [list(p) for p in PP.BONE_PAIRS_COCO] == GOLDEN["bone_pairs_coco"]
    assert (PP.in_dim("J_only"), PP.in_dim("JnB_bone")) == (34, 72)
    try:
        PP.pose_features(np.zeros((1, 2, 17, 2)), "Jn2B")
        raise AssertionError("an unported pose style must be refused")
    except ValueError:
        pass


def test_04_normalize_joints_matches_upstream():
    g = GOLDEN["normalize_joints"]
    kp = np.random.default_rng(g["keypoints_seed"]).uniform(100, 700, size=(2, 17, 2)).round(2)
    kp[0, 3] = 0.0
    bbox = np.array(g["bbox"])
    for flag, key in ((True, "center_align_true"), (False, "center_align_false")):
        got = PP.normalize_joints(kp, bbox, center_align=flag)
        assert np.allclose(got, np.array(g[key]), atol=1e-12, rtol=0), key


def test_05_shuttle_and_position_normalisation_match_upstream():
    g = GOLDEN["normalize_shuttlecock"]
    sh = np.random.default_rng(g["xy_seed"]).uniform(0, 1280, size=(7, 2)).round(2)
    sh[2] = 0.0
    assert np.allclose(PP.normalize_shuttlecock(sh, g["width"], g["height"]), g["out"],
                       atol=1e-12, rtol=0)
    g = GOLDEN["normalize_position"]
    assert g["court_info"] == PP.COURT_INFO_METRES
    assert np.allclose(PP.normalize_position(np.array(g["xy_m"]), g["court_info"]), g["out"],
                       atol=1e-12, rtol=0)


def _h(a):
    return hashlib.sha256(np.ascontiguousarray(a, dtype=np.float32).tobytes()).hexdigest()


def test_06_sequence_length_rule_matches_upstream():
    for name, c in GOLDEN["make_seq_len_same"].items():
        rng = np.random.default_rng(c["seed"])
        j = rng.normal(size=(c["T"], 2, 17, 2)).astype(np.float32)
        p = rng.normal(size=(c["T"], 2, 2)).astype(np.float32)
        s = rng.normal(size=(c["T"], 2)).astype(np.float32)
        jj, pp, ss, vl = PP.make_seq_len_same(c["target"], j, p, s)
        assert vl == c["video_len"], (name, vl)
        assert [list(jj.shape), list(pp.shape), list(ss.shape)] == c["out_shapes"], name
        assert (_h(jj), _h(pp), _h(ss)) == (c["joints_sha"], c["pos_sha"], c["shuttle_sha"]), name


def test_07_bones_match_upstream():
    g = GOLDEN["create_bones"]
    jb = np.random.default_rng(g["joints_seed"]).normal(size=(4, 2, 17, 2)).astype(np.float32)
    jb[1, 0, 5] = 0.0
    b = PP.create_bones(jb, PP.BONE_PAIRS_COCO)
    assert list(b.shape) == g["bones_shape"] and _h(b) == g["bones_sha"]


def test_08_vendored_model_reproduces_upstream_logits():
    for name, c in GOLDEN["model_forward"]["cases"].items():
        net = M.build(c["in_dim"], c["seq_len"], c["n_class"])
        net.load_state_dict(det_state(c["in_dim"], c["seq_len"], c["n_class"]), strict=True)
        net.eval()
        assert sum(p.numel() for p in net.parameters()) == c["n_params"], name
        assert len(net.state_dict()) == c["state_dict_keys"], name
        rng = np.random.default_rng(c["input_seed"])
        b, t = len(c["video_len"]), c["seq_len"]
        pose = (rng.normal(size=(b, t, 2, c["in_dim"])) * 0.5).astype(np.float32)
        sh = rng.uniform(0, 1, size=(b, t, 2)).astype(np.float32)
        pos = rng.uniform(0, 1, size=(b, t, 2, 2)).astype(np.float32)
        with torch.no_grad():
            out = net(torch.from_numpy(pose), torch.from_numpy(sh), torch.from_numpy(pos),
                      torch.tensor(c["video_len"])).numpy()
        assert np.allclose(out, np.array(c["logits"]), atol=2e-5, rtol=0), \
            (name, float(np.abs(out - np.array(c["logits"])).max()))
        assert np.abs(out[0] - out[1]).max() > 1e-2, "the golden must be input-sensitive"


# ==================================================================== configuration
def test_09_shipped_config_is_disabled_without_a_checkpoint():
    raw = json.load(open(C.CONFIG_PATH, encoding="utf-8"))
    assert raw["enabled"] is False and raw["checkpoint"] is None
    assert raw["status"] == "INTEGRATED_DISABLED"
    cfg = C.load_config()
    assert cfg["enabled"] is False and cfg["config_problems"] == []
    h = C.BSTStrokeClassifier().health_check()
    assert h["status"] == "NOT_OPERATIONAL" and h["pretrained_inference_operational"] is False
    assert h["load_problem"] == "DISABLED" and h["model_loaded"] is False


@with_tmp
def test_10_config_fails_closed(tmp):
    missing = C.load_config(os.path.join(tmp, "nope.json"))
    assert missing["enabled"] is False and missing["config_problems"][0].startswith(
        "CONFIG_UNREADABLE")
    bad = os.path.join(tmp, "bad.json")
    open(bad, "w").write("{not json")
    assert C.load_config(bad)["enabled"] is False
    for kw, problem in (({"enabled": "yes"}, "ENABLED_NOT_A_BOOLEAN"),
                        ({"variant": {"architecture": "BST_0"}}, "ARCHITECTURE_NOT_SUPPORTED"),
                        ({"variant": {"taxonomy": "production_9_class_v1"}}, "TAXONOMY_UNKNOWN"),
                        ({"variant": {"pose_style": "Jn2B"}}, "POSE_STYLE_NOT_SUPPORTED"),
                        ({"variant": {"seq_len": 100}}, "SEQ_LEN_DOES_NOT_MATCH"),
                        ({"device": "tpu"}, "DEVICE_NOT_SUPPORTED"),
                        ({"batch_size": 0}, "BATCH_SIZE_INVALID"),
                        ({"quality": {"min_pose_status": "ANY"}}, "QUALITY_INVALID"),
                        ({"quality": {"ambiguous_if_top2_margin_below": 1.5}},
                         "QUALITY_INVALID")):
        cfg = config(tmp, **kw)
        assert cfg["enabled"] is False, kw
        assert any(p.startswith(problem) for p in cfg["config_problems"]), (kw, cfg)
        r = C.BSTStrokeClassifier(cfg).classify_event(recs(85, 115), win(), VIDEO)
        assert r["status"] == C.DISABLED and r["class_id"] is None


def test_11_default_classifier_is_inert():
    c = C.BSTStrokeClassifier()
    before = dict(C._MODEL_CACHE)
    r = c.classify_event(recs(85, 115), win(), VIDEO)
    assert r["status"] == C.DISABLED
    assert (r["class_id"], r["confidence"], r["stroke_label"]) == (None, None, None)
    assert r["input_quality"] is None, "a disabled classifier does not even read the frames"
    assert c.model is None and C._MODEL_CACHE == before


# ==================================================================== checkpoint
@with_tmp
def test_12_checkpoint_validation(tmp):
    ck = checkpoint(tmp)
    ok = clf(tmp, checkpoint=ck).validate_checkpoint()
    assert ok["ok"] and ok["derived"] == {"seq_len": 30, "in_dim": 72, "n_class": 25}, ok
    assert "state" not in ok
    cases = [({**ck, "sha256": "0" * 64}, {}, "CHECKPOINT_SHA256_MISMATCH"),
             ({**ck, "sha256": "xyz"}, {}, "CHECKPOINT_SHA256_MALFORMED"),
             ({**ck, "size_bytes": ck["size_bytes"] + 1}, {}, "CHECKPOINT_SIZE_MISMATCH"),
             ({**ck, "upstream_commit": "0" * 40}, {}, "UPSTREAM_COMMIT_DIFFERS"),
             ({**ck, "path": os.path.join(tmp, "absent.pt")}, {}, "CHECKPOINT_FILE_MISSING"),
             (ck, {"variant": {"taxonomy": "bst_shuttleset_35"}}, "N_CLASS_MISMATCH"),
             (ck, {"variant": {"pose_style": "J_only"}}, "IN_DIM_MISMATCH"),
             (ck, {"variant": {"seq_len": 100, "segmentation": "between_2_hits_with_max_limits"}},
              "SEQ_LEN_MISMATCH")]
    for field in C.CHECKPOINT_FIELDS:
        cases.append(({**ck, field: None}, {}, "CHECKPOINT_RECORD_MISSING:%s" % field))
    for record_, kw, reason in cases:
        v = clf(tmp, checkpoint=record_, **kw).validate_checkpoint()
        assert not v["ok"] and any(r.startswith(reason) for r in v["reasons"]), (reason, v)
    st = det_state(72, 30, 25)
    st["extra.weight"] = torch.zeros(1)
    v = clf(tmp, checkpoint=checkpoint(tmp, state=st, name="extra.pt")).validate_checkpoint()
    assert not v["ok"] and v["reasons"][0].startswith("STATE_DICT_DIFFERS"), v
    st = det_state(72, 30, 25)
    st["mlp_head.mlp.mlp.3.bias"][0] = float("nan")
    v = clf(tmp, checkpoint=checkpoint(tmp, state=st, name="nan.pt")).validate_checkpoint()
    assert v["reasons"] == ["CHECKPOINT_HAS_NON_FINITE_WEIGHTS"], v
    v = clf(tmp, checkpoint=checkpoint(tmp, state={"a": [1, 2]}, name="list.pt")) \
        .validate_checkpoint()
    assert v["reasons"] == ["CHECKPOINT_NOT_A_STATE_DICT_OF_TENSORS"], v
    v = clf(tmp, checkpoint=checkpoint(tmp, state={"embedding_tem": torch.zeros(1, 31, 4)},
                                       name="partial.pt")).validate_checkpoint()
    assert v["reasons"][0].startswith("NOT_A_BST_CG_AP_STATE_DICT"), v


class _Opaque:                                       # not loadable with weights_only=True
    pass


@with_tmp
def test_13_unsafe_or_corrupt_checkpoints_are_refused_without_executing(tmp):
    v = clf(tmp, checkpoint=checkpoint(tmp, state={"x": _Opaque()}, name="obj.pt")) \
        .validate_checkpoint()
    assert v["reasons"][0].startswith("CHECKPOINT_NOT_A_SAFE_STATE_DICT"), v
    junk = os.path.join(tmp, "junk.pt")
    open(junk, "wb").write(os.urandom(4096))
    data = open(junk, "rb").read()
    rec = {**checkpoint(tmp), "path": junk, "sha256": hashlib.sha256(data).hexdigest(),
           "size_bytes": len(data)}
    c = clf(tmp, checkpoint=rec)
    r = c.classify_event(recs(85, 115), win(), VIDEO)
    assert r["status"] == C.MODEL_UNAVAILABLE and r["class_id"] is None, r
    assert any(x.startswith("CHECKPOINT_NOT_A_SAFE_STATE_DICT") for x in r["reasons"]), r


# ==================================================================== fallback
@with_tmp
def test_14_load_failure_falls_back_to_model_unavailable(tmp):
    c = clf(tmp)                                            # enabled, nothing registered
    r = c.classify_event(recs(85, 115), win(), VIDEO)
    assert r["status"] == C.MODEL_UNAVAILABLE and "NO_CHECKPOINT_REGISTERED" in r["reasons"]
    assert r["input_quality"]["valid_frames"] == 30, "inputs are still checked and reported"
    assert (r["class_id"], r["confidence"]) == (None, None)
    h = c.health_check()
    assert h["status"] == "NOT_OPERATIONAL" and h["load_problem"] == "NO_CHECKPOINT_REGISTERED"
    real = torch.cuda.is_available
    torch.cuda.is_available = lambda: False
    try:
        c = clf(tmp, checkpoint=checkpoint(tmp), device="cuda")
        r = c.classify_event(recs(85, 115), win(), VIDEO)
        assert r["status"] == C.MODEL_UNAVAILABLE
        assert r["reasons"] == ["CUDA_REQUESTED_BUT_UNAVAILABLE"], r
    finally:
        torch.cuda.is_available = real


@with_tmp
def test_15_exceptions_become_error_results(tmp):
    c = clf(tmp, checkpoint=checkpoint(tmp))
    real = PP.frame_inputs
    PP.frame_inputs = lambda *a, **k: 1 / 0
    try:
        r = c.classify_event(recs(85, 115), win(), VIDEO)
    finally:
        PP.frame_inputs = real
    assert r["status"] == C.ERROR and r["reasons"][0].startswith("ZeroDivisionError"), r
    assert (r["class_id"], r["confidence"]) == (None, None)
    c.load_model()
    real_cls = c.classify_sequence
    c.classify_sequence = lambda t: (_ for _ in ()).throw(RuntimeError("device lost"))
    try:
        r = c.classify_event(recs(85, 115), win(), VIDEO)
    finally:
        c.classify_sequence = real_cls
    assert r["status"] == C.ERROR and "device lost" in r["reasons"][-1], r
    assert (r["class_id"], r["confidence"]) == (None, None)


# ==================================================================== tensors
@with_tmp
def test_16_tensor_shapes_and_normalisation(tmp):
    c = clf(tmp)
    w = win()
    rb = recs(w["start"], w["end"])
    p = c.prepare_sequence(rb, w, VIDEO)
    assert p["reasons"] == [], p["reasons"]
    t = p["tensors"]
    assert t["pose"].shape == (1, 30, 2, 72) and t["pose"].dtype == np.float32
    assert t["pos"].shape == (1, 30, 2, 2) and t["shuttle"].shape == (1, 30, 2)
    assert t["video_len"].tolist() == [30]
    assert np.allclose(t["pos"][0, 0, 0], [3.0 / 6.10, 3.0 / 13.40], atol=1e-6)
    assert np.allclose(t["pos"][0, 0, 1], [3.0 / 6.10, 11.0 / 13.40], atol=1e-6)
    assert np.allclose(t["shuttle"][0, 0], [640 / 1280, 360 / 720], atol=1e-6)
    f0 = rb[w["start"]]["players"]
    kp = np.array([[[k["x"], k["y"]] for k in q["pose"]["keypoints"]] for q in f0])
    bb = np.array([q["bbox"] for q in f0])
    want = PP.normalize_joints(kp, bb, center_align=True)
    assert np.allclose(t["pose"][0, 0, :, :34].reshape(2, 17, 2), want, atol=1e-5)
    bones = PP.create_bones(want[None].astype(np.float32), PP.BONE_PAIRS_COCO)[0]
    assert np.allclose(t["pose"][0, 0, :, 34:].reshape(2, 19, 2), bones, atol=1e-5)


@with_tmp
def test_17_temporal_order_follows_frame_index_not_insertion(tmp):
    c = clf(tmp)
    w = win()
    rb = {f: record(f, players=[player(1, (200.0 + 2 * (f - w["start"]), 150.0), f),
                                player(2, BOTTOM, f)]) for f in range(w["start"], w["end"])}
    a = c.prepare_sequence(rb, w, VIDEO)["tensors"]
    xs = a["pos"][0, :, 0, 0]
    assert (np.diff(xs) > 0).all(), "slot TOP x must rise frame by frame"
    shuffled = dict(sorted(rb.items(), key=lambda kv: -kv[0]))
    b = c.prepare_sequence(shuffled, w, VIDEO)["tensors"]
    assert all(np.array_equal(a[k], b[k]) for k in a)


@with_tmp
def test_18_slots_are_top_then_bottom_whatever_the_list_order(tmp):
    c = clf(tmp)
    w = win()
    rb = {f: record(f, players=[player(7, BOTTOM, f), player(3, TOP, f)])
          for f in range(w["start"], w["end"])}
    p = c.prepare_sequence(rb, w, VIDEO)
    assert p["slot_track_ids"] == (3, 7)
    assert p["tensors"]["pos"][0, 0, 0, 1] < p["tensors"]["pos"][0, 0, 1, 1]


# ==================================================================== player isolation
@with_tmp
def test_19_players_are_never_mixed_in_a_slot(tmp):
    c = clf(tmp)
    w = win()

    def run(make):
        rb = {f: record(f, players=make(f)) for f in range(w["start"], w["end"])}
        return c.prepare_sequence(rb, w, VIDEO)

    mid = (w["start"] + w["end"]) // 2
    p = run(lambda f: [player(1 if f < mid else 9, TOP, f), player(2, BOTTOM, f)])
    assert "TRACK_CHANGED_IN_WINDOW" in p["reasons"] and p["tensors"] is None
    p = run(lambda f: [player(None, TOP, f), player(2, BOTTOM, f)])
    assert "TRACK_IDENTITY_UNKNOWN" in p["reasons"] and p["tensors"] is None
    p = run(lambda f: [player(5, TOP, f), player(5, BOTTOM, f)])
    assert "SAME_TRACK_IN_BOTH_SLOTS" in p["reasons"] and p["tensors"] is None
    p = run(lambda f: [player(1, TOP, f), player(2, BOTTOM, f), player(3, (100.0, 400.0), f)])
    assert p["quality"]["failed_frame_reasons"] == {PP.F_PLAYERS: 30} and p["tensors"] is None
    p = run(lambda f: [player(1, TOP, f), player(2, BOTTOM, f, provenance="predicted")])
    assert p["quality"]["valid_frames"] == 0, "a predicted box carries no measured pose"
    p = run(lambda f: [player(1, TOP, f), player(2, BOTTOM, f), player(3, (100.0, 400.0), f,
                                                                       is_player=False)])
    assert p["reasons"] == [], "a non-player person is not a player"
    p = run(lambda f: [player(1, TOP, f), player(2, BOTTOM, f), player(3, (1000.0, 400.0), f)])
    assert p["reasons"] == [] and p["slot_track_ids"] == (1, 2), "off-court people are ignored"
    r = c.classify_event({f: record(f, players=[player(1 if f < mid else 9, TOP, f),
                                                player(2, BOTTOM, f)])
                          for f in range(w["start"], w["end"])}, w, VIDEO)
    assert r["status"] == C.INSUFFICIENT_INPUT and r["class_id"] is None


# ==================================================================== missing data
@with_tmp
def test_20_missing_frames_are_zeros_never_interpolated(tmp):
    c = clf(tmp)
    w = win()
    rb = recs(w["start"], w["end"])
    gaps = (w["start"] + 4, w["start"] + 11, w["start"] + 20)
    for g in gaps:
        del rb[g]
    p = c.prepare_sequence(rb, w, VIDEO)
    assert p["reasons"] == [] and p["quality"]["valid_frames"] == 27
    assert p["quality"]["failed_frame_reasons"] == {PP.F_MISSING: 3}
    assert p["quality"]["interpolated_frames"] == 0
    for g in gaps:
        t = g - w["start"]
        assert not p["tensors"]["pose"][0, t].any() and not p["tensors"]["pos"][0, t].any()
        assert not p["tensors"]["shuttle"][0, t].any()
    rb = recs(w["start"], w["end"])
    for g in range(w["start"] + 5, w["start"] + 14):           # 9 consecutive > 0.25 s
        del rb[g]
    p = clf(tmp, quality={"min_valid_frame_fraction": 0.5}).prepare_sequence(rb, w, VIDEO)
    assert p["reasons"] == ["FAILED_RUN_TOO_LONG"], p["reasons"]
    p = c.prepare_sequence({}, w, VIDEO)
    assert "TOO_FEW_VALID_FRAMES" in p["reasons"] and p["tensors"] is None


@with_tmp
def test_21_missing_shuttle_is_counted_never_a_position(tmp):
    c = clf(tmp)
    w = win()
    rb = {f: record(f, shuttle=None if (f - w["start"]) % 3 == 0 else (640.0, 360.0))
          for f in range(w["start"], w["end"])}
    p = c.prepare_sequence(rb, w, VIDEO)
    assert p["reasons"] == [] and abs(p["quality"]["shuttle_detected_fraction"] - 2 / 3) < 1e-3
    assert not p["tensors"]["shuttle"][0, 0].any(), "upstream's no-detection encoding is (0, 0)"
    assert p["tensors"]["pose"][0, 0].any(), "the frame itself stays valid"
    p = c.prepare_sequence(recs(w["start"], w["end"], shuttle=None), w, VIDEO)
    assert p["reasons"] == ["TOO_FEW_SHUTTLE_DETECTIONS"] and p["tensors"] is None
    for kw in ({"shuttle_status": "REJECTED_TEMPORAL"}, {"shuttle_prov": "INTERPOLATED"},
               {"shuttle_prov": "PREDICTED"}):
        r = record(100, **kw)
        assert PP.shuttle_xy(r) is None, kw
        assert PP.frame_inputs(r, 1280, 720)["shuttle_present"] is False


@with_tmp
def test_22_invalid_court_and_low_pose_stop_the_event(tmp):
    c = clf(tmp)
    w = win()
    for kw in ({"court_valid": False}, {"hom": None}):
        p = c.prepare_sequence(recs(w["start"], w["end"], **kw), w, VIDEO)
        assert p["quality"]["court_geometry_valid"] is False and p["tensors"] is None, kw
        assert p["quality"]["failed_frame_reasons"] == {PP.F_COURT: 30}
    p = c.prepare_sequence(recs(w["start"], w["end"], hom=[[0.0] * 3] * 3), w, VIDEO)
    assert p["tensors"] is None, "a degenerate homography places nobody on court"
    rb = {f: record(f, players=[player(1, TOP, f, status="LOW"), player(2, BOTTOM, f)])
          for f in range(w["start"], w["end"])}
    p = c.prepare_sequence(rb, w, VIDEO)
    assert p["quality"]["failed_frame_reasons"] == {PP.F_POSE: 30}
    assert p["quality"]["pose_valid"] is False and p["tensors"] is None
    p = clf(tmp, quality={"min_pose_status": "LOW"}).prepare_sequence(rb, w, VIDEO)
    assert p["reasons"] == []
    rb = {f: record(f, players=[player(1, TOP, f, status="NOT_ATTEMPTED"), player(2, BOTTOM, f)])
          for f in range(w["start"], w["end"])}
    p = clf(tmp, quality={"min_pose_status": "LOW"}).prepare_sequence(rb, w, VIDEO)
    assert p["tensors"] is None, "an unattempted pose never passes"


@with_tmp
def test_23_video_context_is_validated_first(tmp):
    c = clf(tmp)
    rb, w = recs(85, 115), win()
    for bad, reason in (({**VIDEO, "fps": 0}, "INVALID_FPS"),
                        ({**VIDEO, "fps": float("nan")}, "INVALID_FPS"),
                        ({**VIDEO, "width": 1280.0}, "INVALID_FRAME_SIZE:width"),
                        ({**VIDEO, "height": None}, "INVALID_FRAME_SIZE:height"),
                        ({**VIDEO, "match_format": "DOUBLES"}, "MATCH_FORMAT_NOT_SINGLES:DOUBLES"),
                        ({**VIDEO, "match_format": "UNKNOWN_FORMAT"}, "MATCH_FORMAT_NOT_SINGLES"),
                        ({k: v for k, v in VIDEO.items() if k != "match_format"},
                         "MATCH_FORMAT_NOT_SINGLES")):
        r = c.classify_event(rb, w, bad)
        assert r["status"] == C.INSUFFICIENT_INPUT and any(x.startswith(reason)
                                                           for x in r["reasons"]), (bad, r)
        assert r["input_quality"] is None and r["class_id"] is None
    r = c.classify_event(rb, {**w, "end": w["start"]}, VIDEO)
    assert r["reasons"] == ["WINDOW_INVALID"]
    r = c.classify_event(rb, {**w, "end": w["start"] + 10000}, VIDEO)
    assert r["reasons"] == ["WINDOW_INVALID"], "an unbounded window is refused"


# ==================================================================== inference contract
@with_tmp
def test_24_candidate_and_unknown_results(tmp):
    w = win()
    rb = recs(w["start"], w["end"])
    c = clf(tmp, checkpoint=checkpoint(tmp, force_class=3, name="c3.pt"))
    r = c.classify_event(rb, w, VIDEO)
    assert r["status"] == C.CANDIDATE, r
    assert (r["class_id"], r["stroke_label"], r["hitter_side"]) == (3, "smash", "TOP")
    assert r["hitter_track_id"] == 1 and r["track_ids"] == {"top": 1, "bottom": 2}
    assert 0 < r["confidence"] <= 1 and r["confidence_kind"] == "softmax_maximum_uncalibrated"
    assert r["checkpoint_sha256"] == c.checkpoint_sha256
    assert r["production_taxonomy_label"] is None and r["production_mapping"] == "NOT_MAPPED"
    assert {"CONTACT_DETECTION_NOT_VALIDATED", "MODEL_NOT_VALIDATED_ON_PROJECT_DATA"} <= \
        set(r["reasons"])
    assert r["event_timestamp_seconds"] == w["frame_index"] / 30.0
    assert r["window"]["start_timestamp_seconds"] == w["start"] / 30.0
    assert r["window"]["last_timestamp_seconds"] == (w["end"] - 1) / 30.0
    u = clf(tmp, checkpoint=checkpoint(tmp, force_class=0, name="c0.pt")).classify_event(
        rb, w, VIDEO)
    assert u["status"] == C.UNKNOWN and u["stroke_label"] == "unknown" and u["hitter_side"] is None
    assert u["hitter_track_id"] is None
    assert "CONFIRMED_CLASSIFICATION" not in C.STATUSES


@with_tmp
def test_25_ambiguous_only_when_the_owner_sets_a_margin(tmp):
    w = win()
    rb = recs(w["start"], w["end"])
    ck = checkpoint(tmp)
    r = clf(tmp, checkpoint=ck).classify_event(rb, w, VIDEO)
    assert r["status"] in (C.CANDIDATE, C.UNKNOWN), r["status"]
    r = clf(tmp, checkpoint=ck, quality={"ambiguous_if_top2_margin_below": 0.99}).classify_event(
        rb, w, VIDEO)
    assert r["status"] in (C.AMBIGUOUS, C.UNKNOWN), r["status"]
    if r["status"] == C.AMBIGUOUS:
        assert r["top2_margin"] < 0.99


@with_tmp
def test_26_confidence_is_never_invented(tmp):
    c = clf(tmp, checkpoint=checkpoint(tmp))
    c.load_model()
    for row in (np.array([np.nan] * 25), np.array([np.inf] + [0.0] * 24), np.zeros((2, 25))):
        try:
            c.predict_with_confidence(row)
            raise AssertionError("a non-finite or malformed row must be refused")
        except ValueError:
            pass
    w = win()
    c.classify_sequence = lambda t: np.full((len(t), 25), np.nan, dtype=np.float32)
    r = c.classify_event(recs(w["start"], w["end"]), w, VIDEO)
    assert r["status"] == C.ERROR and r["reasons"] == ["NON_FINITE_MODEL_OUTPUT"], r
    assert (r["class_id"], r["confidence"], r["stroke_label"]) == (None, None, None)
    p = c.predict_with_confidence(np.arange(25, dtype=np.float64))
    assert abs(sum(x["probability"] for x in p["top3"]) - sum(sorted(
        np.exp(np.arange(25) - 24) / np.exp(np.arange(25) - 24).sum())[-3:])) < 1e-3


@with_tmp
def test_27_reproducible_batched_and_loaded_once(tmp):
    ck = checkpoint(tmp)
    a, b = clf(tmp, checkpoint=ck), clf(tmp, checkpoint=ck)
    ws = [win(100), win(140), win(180)]
    rb = recs(80, 200)
    one = [a.classify_event(rb, w, VIDEO) for w in ws]
    again = [a.classify_event(rb, w, VIDEO) for w in ws]
    batch = b.classify_events([(rb, w) for w in ws], VIDEO)
    assert json.dumps(one, sort_keys=True) == json.dumps(again, sort_keys=True)
    for x, y in zip(one, batch):
        assert x["class_id"] == y["class_id"] and abs(x["confidence"] - y["confidence"]) < 1e-5
    assert a.model is b.model, "one model per process per (checkpoint, device)"
    assert a.model.training is False


@with_tmp
def test_28_cpu_and_gpu_agree(tmp):
    if not torch.cuda.is_available():
        print("    (CUDA not available: CPU path only)")
        return
    ck = checkpoint(tmp)
    w = win()
    rb = recs(w["start"], w["end"])
    cpu = clf(tmp, checkpoint=ck)
    gpu = clf(tmp, checkpoint=ck, device="cuda")
    t = cpu.prepare_sequence(rb, w, VIDEO)["tensors"]
    assert cpu.load_model() and gpu.load_model() and gpu.device == "cuda"
    assert np.allclose(cpu.classify_sequence([t]), gpu.classify_sequence([t]), atol=1e-3)
    assert next(gpu.model.parameters()).is_cuda and not next(cpu.model.parameters()).is_cuda


# ==================================================================== segmentation
def test_29_windows_follow_the_upstream_clip_rules():
    assert SEG.window(100, 30, "middle_in_a_sec") == {"start": 85, "end": 115}
    s = "between_2_hits_with_max_limits"
    assert SEG.window(100, 30, s) == {"start": 85, "end": 115}
    assert SEG.window(100, 30, s, prev_hit=70, next_hit=130) == {"start": 70, "end": 137}
    assert SEG.window(100, 30, s, prev_hit=10, next_hit=300) == {"start": 55, "end": 152}
    assert SEG.window(100, 29.97, s, prev_hit=10, next_hit=300) == {"start": 56, "end": 151}
    for bad in ((100, 0, s), (100.5, 30, s), (100, 30, "sliding")):
        try:
            SEG.window(*bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    contacts = [{"event_id": "a", "frame_index": 100, "status": "CONTACT_CANDIDATE", "shot_id": 1},
                {"event_id": "b", "frame_index": 130, "status": "CONTACT_CONFIRMED", "shot_id": 1},
                {"event_id": "c", "frame_index": 160, "status": "CONTACT_CANDIDATE", "shot_id": 2},
                {"event_id": "d", "frame_index": 190, "status": "CANDIDATE_REJECTED", "shot_id": 2},
                {"event_id": "e", "frame_index": 220, "status": "CONTACT_UNVERIFIABLE"},
                {"event_id": "f", "frame_index": 250, "status": "SERVED_UNVERIFIED",
                 "shot_id": None},
                {"event_id": "g", "frame_index": None, "status": "CONTACT_CANDIDATE"}]
    p = SEG.plan(contacts, 30, s)
    got = {w["event_id"]: (w["start"], w["end"], w["neighbours_used"]) for w in p["windows"]}
    assert got == {"a": (85, 137, ["next"]), "b": (100, 145, ["previous"]),
                   "c": (145, 175, []), "f": (235, 265, [])}, got
    assert {x["event_id"]: x["reason"] for x in p["skipped"]} == {
        "d": "CONTACT_REJECTED_NO_STROKE", "e": "CONTACT_UNVERIFIABLE_NO_WINDOW",
        "g": "NOT_A_CONTACT_ANCHOR"}


# ==================================================================== long video
class _Rec(dict):
    live = 0
    peak = 0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        _Rec.live += 1
        _Rec.peak = max(_Rec.peak, _Rec.live)

    def __del__(self):
        _Rec.live -= 1


@with_tmp
def test_30_long_video_streams_with_bounded_memory(tmp):
    n, step = 20000, 300
    _Rec.live = _Rec.peak = 0

    def gen():
        for f in range(n):
            yield _Rec(record(f))
            if f == 5000:
                yield _Rec(record(4000))                      # out of order: dropped
    contacts = [{"event_id": "e%d" % f, "frame_index": f, "status": "CONTACT_CANDIDATE",
                 "shot_id": f, "time": {"t": f / 30.0}} for f in range(150, n - 100, step)]
    c = clf(tmp, batch_size=4)                               # enabled, no checkpoint
    out = list(c.stream(gen(), contacts, VIDEO))
    assert len(out) == len(contacts)
    assert [r["event_frame"] for r in out] == [x["frame_index"] for x in contacts]
    assert all(r["status"] == C.MODEL_UNAVAILABLE for r in out)
    assert all(r["input_quality"]["valid_frames"] == 30 for r in out)
    assert all(r["window"]["start_timestamp_seconds"] == r["window"]["start_frame"] / 30.0
               for r in out)
    assert _Rec.peak <= 4 * 30 + 2, "buffer must follow the windows, not the video (%d)" \
        % _Rec.peak


# ==================================================================== real records
def _real_session():
    from streamlit_app.services import pipeline_service as PS
    for sid in ("upload_5fc664c081", "upload_85833c4c32", "upload_0e46ae10d1"):
        p = os.path.join(PS.ANALYSIS_DIR, sid + ".jsonl")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as fh:
                return sid, [json.loads(line) for line in fh if line.strip()]
    return None, []


@with_tmp
def test_31_runs_on_real_stored_perception_records(tmp):
    """Structure only: real records are read (never written) and every frame is either used or
    refused with a reason. The match format is NOT known here, so the real path refuses; the
    test-only SINGLES context below checks mechanics, it is not a claim about the footage."""
    sid, records = _real_session()
    if not records:
        print("    (no stored session in this checkout: skipped)")
        return
    reasons = {}
    for r in records:
        fi = PP.frame_inputs(r, 1280, 720)
        reasons[fi["reason"] or "OK"] = reasons.get(fi["reason"] or "OK", 0) + 1
        if fi["ok"]:
            assert np.isfinite(fi["joints"]).all() and np.isfinite(fi["pos"]).all()
            assert ((fi["pos"] > -PP.IN_COURT_EPS) & (fi["pos"] < 1 + PP.IN_COURT_EPS)).all()
            assert None not in fi["track_ids"] and fi["pos"][0, 1] <= fi["pos"][1, 1]
    assert sum(reasons.values()) == len(records)
    assert set(reasons) <= {"OK", PP.F_COURT, PP.F_PLAYERS, PP.F_POSE, PP.F_MISSING}, reasons
    c = clf(tmp)
    fps = 30.0
    contacts = [{"event_id": "x%d" % r["frame_index"], "frame_index": r["frame_index"],
                 "status": "CONTACT_CANDIDATE", "shot_id": None}
                for r in records[30::60]]
    unknown = {"fps": fps, "width": 1280, "height": 720, "match_format": "UNKNOWN_FORMAT"}
    out = list(c.stream(iter(records), contacts, unknown))
    assert len(out) == len(contacts) and all(r["status"] == C.INSUFFICIENT_INPUT for r in out)
    assert all(r["class_id"] is None for r in out)
    test_only = {**unknown, "match_format": "SINGLES"}
    out = list(c.stream(iter(records), contacts, test_only))
    assert all(r["status"] in (C.INSUFFICIENT_INPUT, C.MODEL_UNAVAILABLE) for r in out)
    assert all(r["input_quality"]["frames"] == 30 for r in out)
    print("    %s: %d frames %s; %d synthetic anchors -> %s" % (
        sid[:9] + "...", len(records), reasons, len(out),
        sorted({r["status"] for r in out})))


# ==================================================================== isolation
USES_BST = re.compile(r"\bsrc\.stroke_bst\b|\bstroke_bst\s+import\b|bst_stroke_classifier\.json")


USES_DOUBLES = re.compile(r"\bsrc\.stroke_doubles\b|\bstroke_doubles\s+import\b|"
                          r"doubles_stroke_classification\.json")


def _users(pattern, own_dir):
    """Every source file (outside `own_dir`) whose text matches `pattern`."""
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "tests", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", own_dir)]
            for f in fn:
                if not f.endswith((".py", ".yaml", ".yml")):
                    continue
                try:
                    text = open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read()
                except OSError:
                    continue
                if pattern.search(text):
                    hits.append(os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT)))
    for f in ("pipeline.py", "run_dashboard.py", "run_coach_dashboard.py"):
        p = os.path.join(ROOT, f)
        if os.path.isfile(p) and pattern.search(open(p, encoding="utf-8",
                                                     errors="ignore").read()):
            hits.append(f)
    return hits


def _norm(paths):
    return {os.path.normpath(p) for p in paths}


def test_32_nothing_in_the_production_path_imports_bst():
    """No module outside the BST tooling imports the package or reads its config - directly,
    or THROUGH another layer. The one other user, the doubles layer (src/stroke_doubles, BST
    as its singles-only backend), is allowed only while nothing outside ITS tooling imports it,
    so production still cannot reach BST. (Naming a test file in the regression runner's list
    is not a use.)"""
    for use in ("from src.stroke_bst import classifier", "import src.stroke_bst.model",
                "open('config/bst_stroke_classifier.json')"):
        assert USES_BST.search(use), "the scan must recognise %r" % use
    assert not USES_BST.search('NEW = ["tests/test_bst_stroke_classifier.py"]')
    assert USES_DOUBLES.search("from src.stroke_doubles import pipeline")
    bst_tooling = _norm(("scripts/bst_offline_evaluation.py", "scripts/bst_benchmark.py",
                         "scripts/bst_mutation_check.py", "tests/test_bst_stroke_classifier.py"))
    doubles_layer = _norm(("src/stroke_doubles/pipeline.py",
                           "src/stroke_doubles/s2_dataset.py",     # BST label lists, read-only
                           "tests/test_doubles_stroke_classification.py"))
    doubles_tooling = _norm(("scripts/doubles_stroke_offline_evaluation.py",
                             "scripts/doubles_stroke_benchmark.py",
                             "scripts/doubles_stroke_mutation_check.py",
                             "tests/test_doubles_stroke_classification.py",
                             "tests/test_bst_stroke_classifier.py",
                             # read-only dataset tooling (round 4); none is a production path
                             "scripts/s2_doubles_inspect.py", "scripts/doubles_dataset_inspect.py",
                             "tests/test_s2_doubles_dataset.py",
                             "tests/test_doubles_dataset_inspection.py",
                             # round 5: hit-event adapter / shared-interface tests
                             "tests/test_four_player_event_adapter.py",
                             # round 6: data inventory / training-readiness tooling (read-only)
                             "scripts/four_player_training_readiness.py",
                             "tests/test_four_player_training_readiness.py",
                             # round 9: four-player stroke adapter tests (synthetic only)
                             "tests/test_four_player_stroke_adapter.py",
                             # 2026-10-22: research stroke-inference tests (synthetic only)
                             "tests/test_four_player_stroke_research.py",
                             # 2026-10-22: read-only upstream evidence audit and its tests
                             "scripts/upstream_evidence_audit.py",
                             "tests/test_upstream_evidence_audit.py",
                             # 2026-10-23: court-side attribution experiment and its tests
                             "scripts/court_side_attribution_experiment.py",
                             "tests/test_court_side_attribution.py",
                             # 2026-10-23: frozen court-side validation protocol and tests
                             "scripts/court_side_validation.py",
                             "tests/test_court_side_validation.py"))
    direct =[h for h in _users(USES_BST, "stroke_bst") if h not in bst_tooling | doubles_layer]
    assert direct == [], "BST must stay isolated: %s" % direct
    through = [h for h in _users(USES_DOUBLES, "stroke_doubles") if h not in doubles_tooling]
    assert through == [], "BST reachable through the doubles layer: %s" % through


def test_33_no_network_and_no_training_in_the_package():
    pkg = os.path.join(ROOT, "src", "stroke_bst")
    banned = re.compile(r"\b(requests|urllib|http\.client|socket|torch\.hub|gdown|"
                        r"load_state_dict_from_url|download|\.backward\(|optim\.|"
                        r"\.train\(\))")
    for f in sorted(os.listdir(pkg)):
        if f.endswith(".py"):
            text = open(os.path.join(pkg, f), encoding="utf-8").read()
            code = "\n".join(line for line in text.splitlines()
                             if not line.lstrip().startswith("#"))
            m = banned.search(code)
            assert m is None, "%s uses %r" % (f, m.group(0))
    lic = open(os.path.join(pkg, "LICENSE_BST.txt"), encoding="utf-8").read()
    assert "MIT License" in lic and "Jing-Yuan Chang" in lic
    assert M.UPSTREAM_COMMIT == GOLDEN["commit"]
    assert not [f for f in os.listdir(pkg) if f.endswith((".pt", ".pth", ".ckpt", ".bin"))]


def test_34_offline_evaluation_refuses_without_prerequisites():
    script = os.path.join(ROOT, "scripts", "bst_offline_evaluation.py")
    r = subprocess.run([sys.executable, script, "--check"], capture_output=True, text=True,
                       cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 3, (r.returncode, r.stdout[-500:], r.stderr[-500:])
    doc = json.loads(r.stdout)
    assert doc["status"] == "BLOCKED"
    assert {"NO_VERIFIED_CHECKPOINT", "NO_AUTHORISED_EVALUATION_SET"} <= set(doc["blockers"])
    assert doc["metrics"] is None


def test_35_evaluation_metrics_are_correct():
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import bst_offline_evaluation as EV
    m = EV.classification_metrics(["a", "a", "b", "b", "c"], ["a", "b", "b", "b", None],
                                  labels=["a", "b", "c"])
    assert m["coverage"] == 0.8 and m["n_scored"] == 4
    assert m["per_class"]["a"] == {"precision": 1.0, "recall": 0.5, "f1": 2 / 3, "support": 2}
    assert abs(m["per_class"]["b"]["precision"] - 2 / 3) < 1e-12
    assert m["per_class"]["b"]["recall"] == 1.0
    assert m["per_class"]["c"]["recall"] == 0.0 and m["per_class"]["c"]["support"] == 1
    assert m["confusion"]["a"] == {"a": 1, "b": 1, "c": 0, "ABSTAINED": 0}
    assert m["confusion"]["c"]["ABSTAINED"] == 1
    assert abs(m["macro_f1"] - (2 / 3 + 0.8 + 0.0) / 3) < 1e-12
    loc = EV.localisation_errors([100, 200, 300], [102, 195, None], fps=30.0)
    assert loc["n"] == 2 and loc["median_frames"] == 3.5 and loc["unmatched"] == 1


@with_tmp
def test_36_evaluation_run_scores_abstentions_as_misses(tmp):
    """The run loop on SYNTHETIC rows, records and untrained weights: the plumbing only."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import bst_offline_evaluation as EV
    c = clf(tmp, checkpoint=checkpoint(tmp, force_class=3, name="ev.pt"))
    good = recs(60, 260)
    bad = recs(60, 260, court_valid=False)
    rows = [{"session_id": "s_good", "event_frame": 100, "label": L.SHUTTLESET_MERGED_25[3],
             **VIDEO},
            {"session_id": "s_good", "event_frame": 200, "label": L.SHUTTLESET_MERGED_25[15],
             **VIDEO},
            {"session_id": "s_bad", "event_frame": 150, "label": L.SHUTTLESET_MERGED_25[3],
             **VIDEO}]
    res = EV.run(rows, lambda sid: list((good if sid == "s_good" else bad).values()), c)
    m = res["metrics"]
    assert res["statuses"] == {C.CANDIDATE: 2, C.INSUFFICIENT_INPUT: 1}, res["statuses"]
    assert m["n"] == 3 and m["n_scored"] == 2 and abs(m["coverage"] - 2 / 3) < 1e-12
    top = L.SHUTTLESET_MERGED_25[3]
    assert m["per_class"][top]["recall"] == 0.5 and m["per_class"][top]["precision"] == 0.5
    assert m["confusion"][top][EV.ABSTAINED] == 1
    try:
        EV.run([{**rows[0], "label": "smash"}], lambda sid: [], c)
        raise AssertionError("a label outside the checkpoint taxonomy must be refused")
    except ValueError:
        pass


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
