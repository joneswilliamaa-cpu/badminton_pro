"""
Tests for the contact-evidence round: the video timebase (on synthetic CFR / VFR videos whose
every frame encodes its own index), the data-usage registry, the evidence diagnostics and the
pre-registered evaluation plan.

    python tests/test_contact_evidence_diagnostics.py      (or pytest)
"""
from __future__ import annotations

import json
import os
import random
import sys
import tempfile
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                        # noqa: E402

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import timebase as TB                          # noqa: E402

_PASSED, _FAILED = [], []
BITS = 10
W, H = 320, 176


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


# ==================================================================== synthetic video
def _pattern(i):
    img = np.zeros((H, W, 3), dtype=np.uint8)
    bw = W // BITS
    for b in range(BITS):
        if (i >> b) & 1:
            img[:, b * bw:(b + 1) * bw] = 255
    return img


def _read_index(img):
    bw = W // BITS
    g = img.mean(axis=2)
    return sum((1 << b) for b in range(BITS) if g[:, b * bw + 4:(b + 1) * bw - 4].mean() > 128)


def _write(path, pts_ms):
    import av
    c = av.open(path, "w")
    s = c.add_stream("libx264", rate=25)
    s.width, s.height, s.pix_fmt = W, H, "yuv420p"
    s.time_base = Fraction(1, 1000)
    s.options = {"bf": "2", "g": "12", "crf": "18"}       # B-frames: decode != display order
    for i, t in enumerate(pts_ms):
        f = __import__("av").VideoFrame.from_ndarray(_pattern(i), format="bgr24")
        f.pts, f.time_base = int(t), Fraction(1, 1000)
        for pkt in s.encode(f):
            c.mux(pkt)
    for pkt in s.encode():
        c.mux(pkt)
    c.close()


_CACHE = {}


def _videos():
    if _CACHE:
        return _CACHE
    d = tempfile.mkdtemp(prefix="timebase_test_")
    n = 120
    cfr = [i * 40 for i in range(n)]                       # 25 fps
    vfr, t = [], 0
    for i in range(n):                                     # 25 fps with three gaps
        vfr.append(t)
        t += 200 if i in (30, 61, 90) else 40
    for name, pts in (("cfr", cfr), ("vfr", vfr)):
        p = os.path.join(d, name + ".mp4")
        _write(p, pts)
        _CACHE[name] = (p, pts)
    return _CACHE


# ==================================================================== 1. timebase
def test_01_probe_tells_cfr_from_vfr():
    v = _videos()
    c = TB.probe(v["cfr"][0])
    assert c["cfr"] is True and c["frames"] == 120 and c["nominal_fps"] == 25.0, c
    f = TB.probe(v["vfr"][0])
    assert f["cfr"] is False and f["irregular_intervals"] == 3, f
    assert f["nominal_fps"] == 25.0 and f["largest_interval_s"] == 0.2
    assert f["average_fps_from_table"] < 25.0
    assert c["timing_class"] == "CFR" and f["timing_class"] == "VFR_OR_GAPS"
    # rounding jitter (the encoder here quantises to its frame grid, so test the pure function)
    j = TB.timing_stats([i * 40 + (1 if i % 3 == 0 else 0) for i in range(60)], 0.001)
    assert j["cfr"] is False and j["timing_class"] == "CFR_WITH_TIMESTAMP_JITTER", j
    g = TB.timing_stats([i * 40 + (160 if i > 30 else 0) for i in range(60)], 0.001)
    assert g["timing_class"] == "VFR_OR_GAPS" and g["irregular_intervals"] == 1


def test_02_frame_table_preserves_written_presentation_times():
    v = _videos()
    for name in ("cfr", "vfr"):
        path, pts = v[name]
        t = TB.frame_table(path)
        assert len(t) == len(pts)
        want = [(p - pts[0]) / 1000.0 for p in pts]
        assert max(abs(a - b) for a, b in zip(t.times, want)) < 1e-6, name


def test_03_exact_frame_returns_the_frame_with_that_index():
    v = _videos()
    rnd = random.Random(7)
    for name in ("cfr", "vfr"):
        path, _ = v[name]
        table = TB.frame_table(path)
        for i in sorted(rnd.sample(range(120), 12)) + [0, 31, 62, 91, 119]:
            assert _read_index(TB.exact_frame(path, i, table)) == i, (name, i)


def test_04_opencv_sequential_decode_is_presentation_order():
    v = _videos()
    for name in ("cfr", "vfr"):
        seq = TB.opencv_sequential(v[name][0], 119)
        assert [_read_index(img) for img in seq] == list(range(120)), name


def test_05_the_seek_verifier_reports_what_actually_happened():
    """Whatever OpenCV's seek does on these files, the verifier must agree with the pixels."""
    v = _videos()
    for name in ("cfr", "vfr"):
        path = v[name][0]
        idx = [5, 31, 47, 62, 91, 110]
        for row in TB.verify_opencv_seek(path, idx):
            landed = TB.opencv_seek(path, row["index"])
            truth = _read_index(landed) if landed is not None else None
            assert row["seek_lands_on"] == truth, (name, row, truth)
            assert row["exact"] == (truth == row["index"]), (name, row)


def test_06_the_fps_assumption_is_exact_on_cfr_and_wrong_on_vfr():
    v = _videos()
    c = TB.frame_table(v["cfr"][0]).fps_assumption_error(25.0)
    f = TB.frame_table(v["vfr"][0]).fps_assumption_error(25.0)
    assert c["max_abs_error_s"] < 1e-6
    assert f["final_frame_error_s"] > 0.47              # three gaps of 160 ms extra each


def test_07_time_to_index_round_trips_and_refuses_gaps():
    t = TB.frame_table(_videos()["vfr"][0])
    for i in (0, 30, 31, 61, 62, 119):
        assert t.time_to_index(t.index_to_time(i)) == i
    gap_middle = (t.index_to_time(30) + t.index_to_time(31)) / 2.0
    _raises(lambda: t.time_to_index(gap_middle), TB.TimebaseError, "gap")
    _raises(lambda: t.index_to_time(120), TB.TimebaseError)


def test_08_cross_decoder_correspondence_is_measured_not_assumed():
    rows = TB.cross_decoder_offset(_videos()["vfr"][0], [10, 31, 62])
    for r in rows:
        assert r["offset"] == 0 and r["residual_mad"] is not None, r


def test_09_events_are_typed_and_never_matched_across_kinds():
    t = TB.frame_table(_videos()["cfr"][0])
    c = TB.event_at(TB.RACKET_SHUTTLE_CONTACT, 10, t, "HUMAN", "a" * 64)
    o = TB.event_at(TB.SHUTTLE_FLIGHT_ONSET, 12, t, "ESTIMATE", "a" * 64)
    e = TB.event_at(TB.RALLY_END, 100, t, "SEGMENTER", "a" * 64)
    assert c.time_s == 0.4
    _raises(lambda: TB.require_same_kind([c], [o]), TB.TimebaseError, "different kinds")
    _raises(lambda: TB.require_same_kind([c], [e]), TB.TimebaseError, "different kinds")
    other = TB.event_at(TB.RACKET_SHUTTLE_CONTACT, 10, t, "DETECTOR", "b" * 64)
    _raises(lambda: TB.require_same_kind([c], [other]), TB.TimebaseError, "timebases")
    _raises(lambda: TB.TimedEvent(TB.SHUTTLE_FLIGHT_ONSET, 1, 0.0, "HUMAN", "x"),
            TB.TimebaseError, "estimate")
    _raises(lambda: TB.TimedEvent("CONTACT", 1, 0.0, "HUMAN", "x"), TB.TimebaseError)


# ==================================================================== 2. data usage
def test_10_usage_registry_is_append_only_chained_and_overlap_aware():
    p = os.path.join(tempfile.mkdtemp(), "reg.jsonl")
    DU.append("CONSUMED_FINAL_TEST", [DU.unit_key("D", "m1", (100, 200))], "r", "e", p)
    DU.append("DEVELOPMENT", [DU.unit_key("D", "m2", None)], "r", "e", p)
    assert DU.verify_chain(p) == []
    t = DU.used(p)
    assert DU.usages_of(DU.unit_key("D", "m1", (150, 300)), t) == {"CONSUMED_FINAL_TEST"}
    assert DU.usages_of(DU.unit_key("D", "m1", (201, 300)), t) == set()
    assert DU.usages_of(DU.unit_key("D", "m2", (5, 9)), t) == {"DEVELOPMENT"}
    _raises(lambda: DU.append("TRAINING", ["x|y|"], "r", "e", p), DU.UsageError)
    _raises(lambda: DU.append("DEVELOPMENT", [], "r", "e", p), DU.UsageError)
    lines = open(p, encoding="utf-8").read().splitlines()
    lines[0] = lines[0].replace('"r"', '"edited"')
    open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    assert DU.verify_chain(p), "a tampered entry went undetected"


def test_11_the_real_registry_records_the_consumed_final_test():
    assert DU.verify_chain() == []
    uses = {e["usage"] for e in DU.entries()}
    assert {"DETECTOR_TRAINING", "CONSUMED_FINAL_TEST", "DEVELOPMENT"} <= uses
    plan = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "eval", "plan.json"),
                          encoding="utf-8"))
    t = DU.used()
    for u in plan["doubles"]["units"]:
        if u["split"] == "FINAL_TEST":
            assert "CONSUMED_FINAL_TEST" in DU.usages_of(
                DU.unit_key("BFMD_DOUBLES", u["match"], u["interval"]), t)


# ==================================================================== 3. diagnostics
from src.contact_events import diagnostics as D                        # noqa: E402
from src.contact_events import eval_plan as EP                         # noqa: E402


def _recs(shuttle_at=(), racket=True, wrist=True, cut=None, people=2):
    out = {}
    for f in range(0, 200):
        players = [{"bbox": [100, 100, 160, 300], "local_track_id": k,
                    "pose": {"keypoints": [{"x": 130.0, "y": 150.0, "confidence": 0.9}] * 17
                             if wrist else []}} for k in range(people)]
        out[f] = {"frame_index": f, "court": {"valid": True},
                  "shot": {"shot_id": 1 if (cut is not None and f >= cut) else 0,
                           "is_boundary": cut is not None and f == cut},
                  "players": players,
                  "shuttle": ({"bbox": [128, 148, 132, 152], "provenance": "DETECTOR"}
                              if f in shuttle_at else None),
                  "rackets": [{"bbox": [120, 140, 140, 160]}] if racket else []}
    return out


def test_12_shuttle_patterns_are_classified_from_the_evidence():
    fps = 30.0
    cases = {"PRESENT_AT_CONTACT": range(95, 106), "LATE_ONLY": range(104, 116),
             "EARLY_ONLY": range(86, 97), "GAP_AROUND_CONTACT": [90, 91, 109, 110],
             "ABSENT": []}
    for want, frames in cases.items():
        sh = D.shuttle_frames(_recs(shuttle_at=set(frames)))
        got = D.shuttle_pattern(100, sh, fps)
        assert got["pattern"] == want, (want, got)
    late = D.shuttle_pattern(100, D.shuttle_frames(_recs(shuttle_at=set(range(104, 116)))), 30.0)
    assert late["first_at_or_after_offset_frames"] == 4 and late["detections_near"] == 5


def test_13_detector_outcome_and_attribution_follow_the_declared_order():
    sc = {f: 0.2 for f in range(90, 111)}
    o = D.detector_outcome(100, [102], sc, 0.8, 30.0, 5)
    assert o["outcome"] == "DETECTED"
    o = D.detector_outcome(100, [109], sc, 0.8, 30.0, 5)
    assert o["outcome"] == "DETECTED_LATE" and o["nearest_event_offset_frames"] == 9
    pat = {"pattern": "PRESENT_AT_CONTACT"}
    assert D.attribute(o, pat, True, False) == \
        "TIMING_DISAGREEMENT/DETECTOR_TIMING_OR_LABEL_CONVENTION"
    assert D.attribute(o, pat, False, False) == "TIMING_DISAGREEMENT/POSSIBLE_CLOCK_ERROR"
    assert D.attribute(o, pat, True, True) == "TIMING_DISAGREEMENT/POSSIBLE_CLOCK_ERROR"
    o = D.detector_outcome(100, [], {}, 0.8, 30.0, 5)
    assert o["outcome"] == "NOT_SCORED"
    assert D.attribute(o, {"pattern": "ABSENT"}, True, False) == "SHUTTLE_DETECTOR_MISS"
    assert D.attribute(o, {"pattern": "LATE_ONLY"}, True, False) == "SHUTTLE_EVIDENCE_GAP"
    o = D.detector_outcome(100, [160], sc, 0.8, 30.0, 5)
    assert o["outcome"] == "SCORED_BELOW_THRESHOLD" and o["peak_probability_within_tolerance"] == 0.2
    assert D.attribute(o, pat, True, False) == "CONTACT_MODEL_LOW_SCORE"


def test_14_geometry_reports_racket_and_wrist_consistency():
    recs = _recs(shuttle_at=set(range(95, 106)))
    g = D.geometry(100, recs, D.shuttle_frames(recs), 30.0)
    assert g["racket_shuttle"] == "CONSISTENT" and g["shuttle_inside_racket_box"] is True
    assert g["nearest_wrist_distance_h"] == 0.0 and g["wrist_visible_players"] == 2
    none = _recs(shuttle_at=set(range(95, 106)), racket=False, wrist=False)
    g2 = D.geometry(100, none, D.shuttle_frames(none), 30.0)
    assert g2["racket_shuttle"] == "UNAVAILABLE" and g2["nearest_wrist_distance_h"] is None


def test_15_false_contacts_are_typed_and_flagged_never_rescored():
    recs = _recs(shuttle_at=set(range(140, 150)), wrist=False, people=5, cut=152)
    sh = D.shuttle_frames(recs)
    f = D.false_contact_row(145, recs, sh, 30.0, 15, truth=[100], other_events={146: "BOUNCE"},
                            tol=5)
    assert f["kind"] == "AT_BOUNCE"
    assert "SHUTTLE_INSIDE_RACKET_BOX_WITHOUT_WRIST" in f["flags"]
    assert "CAMERA_CUT_IN_WINDOW" in f["flags"] and "FIVE_OR_MORE_PEOPLE" in f["flags"]
    g = D.false_contact_row(110, _recs(), {}, 30.0, 15, truth=[100], other_events={}, tol=5)
    assert g["kind"] == "NEAR_A_TRUE_CONTACT" and "NO_SHUTTLE_AT_DETECTION" in g["flags"]
    assert "status" not in f and "status" not in g      # evidence only, no decision


# ==================================================================== 4. evaluation plan
def test_16_the_registered_plan_preserves_the_acceptance_bar():
    plan = EP.load()
    EP.check_acceptance(plan)
    assert EP.approved_policy_change() is None
    bar = EP.existing_bar()
    assert plan["acceptance"]["criteria"] == bar
    assert bar["event_level_precision"]["minimum"] == 0.8
    assert bar["event_level_recall"]["minimum"] == 0.7
    assert bar["false_contact_rate"]["maximum_per_minute"] == 2.0
    weaker = json.loads(json.dumps(plan))
    weaker["acceptance"]["criteria"]["event_level_recall"]["minimum"] = 0.5
    _raises(lambda: EP.check_acceptance(weaker), EP.PlanError, "differ")


def test_17_a_changed_plan_file_is_refused():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "plan.json")
    open(p, "w", encoding="utf-8").write('{"a": 1}')
    open(p + ".sha256", "w", encoding="utf-8").write(EP.sha_file(p))
    assert EP.load(p) == {"a": 1}
    open(p, "w", encoding="utf-8").write('{"a": 2}')
    _raises(lambda: EP.load(p), EP.PlanError, "changed")


def test_18_used_units_are_refused_as_next_final_test():
    t = DU.used()
    plan = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "eval", "plan.json"),
                          encoding="utf-8"))
    consumed = [DU.unit_key("BFMD_DOUBLES", u["match"], u["interval"])
                for u in plan["doubles"]["units"] if u["split"] == "FINAL_TEST"]
    assert len(EP.check_dataset(consumed, t)) == len(consumed)
    assert EP.check_dataset([DU.unit_key("NEW_SOURCE", "never_seen", None)], t) == []
    singles = [DU.unit_key("BFMD_SINGLES", m, (0, 10)) for m in (
        "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF",)]
    assert EP.check_dataset(singles, t)[0]["usages"] == ["DETECTOR_TRAINING"]


def test_19_cluster_bootstrap_resamples_whole_matches():
    per = {"m1": {"tp": 40, "n": 50}, "m2": {"tp": 10, "n": 50}, "m3": {"tp": 45, "n": 50}}
    a = EP.cluster_bootstrap(per, "tp", "n", b=2000)
    b = EP.cluster_bootstrap(per, "tp", "n", b=2000)
    assert a == b and a["value"] == 0.6333 and a["clusters"] == 3
    lo, hi = a["ci95"]
    assert lo <= 0.4 and hi >= 0.8, a          # far wider than a Wilson interval on n = 150
    assert EP.cluster_bootstrap({}, "tp", "n")["value"] is None


def test_20_decide_requires_every_primary_criterion():
    plan = EP.load()
    good = {"precision": {"ci95": [0.82, 0.9]}, "recall": {"value": 0.8, "ci95": [0.72, 0.85]},
            "false_contacts_per_minute": {"value": 1.5},
            "timing": {"median_abs_frames": 1, "p90_abs_frames": 4}, "clips": 8,
            "max_clip_share": 0.2, "contact_labels": 300, "no_contact_labels": 300,
            "independent_reviewers": 2, "adjudication_complete": True,
            "abstained_share": 0.1, "forced_decisions_on_uncertain_truth": 0}
    assert EP.decide(good, plan)["verdict"] == "PASS"
    for key, bad in (("precision", {"ci95": [0.79, 0.9]}),
                     ("false_contacts_per_minute", {"value": 2.1}),
                     ("independent_reviewers", 1),
                     ("forced_decisions_on_uncertain_truth", 1),
                     ("max_clip_share", 0.6)):
        r = EP.decide(dict(good, **{key: bad}), plan)
        assert r["verdict"] == "FAIL", (key, r)
    consumed_like = {"precision": {"ci95": [0.669, 0.786]},
                     "recall": {"value": 0.558, "ci95": [0.5, 0.615]},
                     "false_contacts_per_minute": {"value": 14.8}}
    r = EP.decide(consumed_like, plan)
    assert r["verdict"] == "FAIL" and {"precision_lower_bound", "recall_lower_bound",
                                       "false_contacts_per_minute"} <= set(r["failed"])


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
