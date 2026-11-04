"""
Tests for the contact-and-stroke increment (src/contact_events, the evaluation and baseline
scripts, the experimental config).

Covers: timestamps and frame-rate conversion; ground-truth schema validation and the adapters
over the real label sources; candidate evidence, provenance, missing detections and abstention;
racket evidence never deciding; event matching and deduplication; split isolation; taxonomy
integrity; the rally adapter and its experimental-off state; production isolation and parity
with the recorded baseline.

    python tests/test_contact_stroke_increment.py      (or pytest)
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                                        # noqa: E402

from src.contact_events import candidates as C                         # noqa: E402
from src.contact_events import evaluation as E                         # noqa: E402
from src.contact_events import gt_adapters as A                        # noqa: E402
from src.contact_events import gt_schema as G                          # noqa: E402
from src.contact_events import rally_adapter as RA                     # noqa: E402
from src.contact_events import stroke_gate as SG                       # noqa: E402

_PASSED, _FAILED = [], []


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r} in the message"
        return
    raise AssertionError("did not raise")


# ==================================================================== fixtures
def _gt(**kw):
    base = dict(source="TEST", video_key="v1", fps=30.0, frame=100, timestamp_ms=3333.333,
                event_type="CONTACT", observability="OBSERVED", labeller_type="HUMAN",
                review_level="SINGLE_ANNOTATOR", annotator_ref="annotator_x",
                temporal_precision_frames=1, coverage_kind="POSITIVES_ONLY",
                rights={"usage": "RESEARCH_ONLY_EVALUATION"})
    base.update(kw)
    return G.make(**base)


def _kps(wrist_vis=0.9):
    k = [[100.0 + i, 200.0 + i, 0.9] for i in range(17)]
    for w in (9, 10):
        k[w][2] = wrist_vis
    return [{"x": a, "y": b, "confidence": c} for a, b, c in k]


def _records(n=200, cut_at=None, no_court_shot=None, shuttle_gap=(), no_pose=(),
             rackets=True, missing=()):
    recs = []
    for f in range(n):
        if f in missing:
            continue
        shot = 1 if (cut_at is not None and f >= cut_at) else 0
        rec = {"frame_index": f, "timestamp_seconds": f / 30.0,
               "court": {"valid": not (no_court_shot is not None and shot == no_court_shot)},
               "shot": {"shot_id": shot, "is_boundary": cut_at is not None and f == cut_at,
                        "is_dissolve": False},
               "players": [] if f in no_pose else [
                   {"bbox": [90, 180, 160, 400], "local_track_id": 3, "pose": {
                       "keypoints": _kps()}},
                   {"bbox": [500, 100, 560, 260], "local_track_id": 7, "pose": {
                       "keypoints": _kps()}}],
               "shuttle": None if f in shuttle_gap else {
                   "bbox": [110, 210, 116, 216], "confidence": 0.6, "provenance": "DETECTOR"},
               "rackets": [{"bbox": [105, 205, 125, 225], "confidence": 0.7}] if rackets else []}
        recs.append(rec)
    return recs


class FakeDetector:
    """Stands in for ContactDetector: fixed per-frame probabilities, the real temporal NMS."""
    half = 15
    nms_window = 6

    def __init__(self, probs, threshold=0.8):
        self.probs = dict(probs)
        self.threshold = threshold

    def detect_video(self, video_id, court, poses, shuttle, court_valid, fps,
                     frame_range=None, threshold=None):
        from src.contact import detect as CDET
        frames = sorted(self.probs)
        p = np.array([self.probs[f] for f in frames], dtype=np.float32)
        thr = self.threshold if threshold is None else threshold
        events = CDET.temporal_nms(frames, p, thr, self.nms_window)
        for e in events:
            e.update(side="near", player_index=0, player_confidence=0.4,
                     association={"status": "ASSOCIATED"})
        return {"detector_version": "fake/1", "model_version": "fake", "threshold": thr,
                "threshold_level": "event", "threshold_source": "test",
                "nms_window_frames": 6, "candidate_reach_frames": 3, "events": events,
                "event_count": len(events), "frames_scored": len(frames),
                "frames_not_scored": {}, "candidate_frames": len(frames),
                "association_method": "test", "association_outcomes": {},
                "scored_frames": frames, "scored_probabilities": p}


def _peak(center, height):
    return {center + d: height - 0.05 * abs(d) for d in range(-3, 4)}


# ==================================================================== 1. time
def test_01_timestamps_and_frame_rate_conversion():
    assert C.timestamp_ms(30, 30.0) == 1000.0
    assert C.timestamp_ms(25, 25.0) == 1000.0
    assert C.frames_for_seconds(8 / 30.0, 30.0) == 8
    assert C.frames_for_seconds(8 / 30.0, 25.0) == 6
    assert E.tolerance_frames(30.0) == 5 and E.tolerance_frames(25.0) == 4
    assert E.tolerance_frames(60.0) == 10
    for bad in (0, -1, None, "30"):
        _raises(lambda: C.timestamp_ms(1, bad), C.CandidateError)
        _raises(lambda: E.tolerance_frames(bad), ValueError)


# ==================================================================== 2. schema
def test_02_schema_validation_catches_every_defect_kind():
    good = _gt()
    assert G.validate([good])["counts"]["problems"] == 0
    cases = {
        "duplicate record_id": [good, dict(good)],
        "disagrees with frame": [_gt(timestamp_ms=9999.0)],
        "missing video reference": [_gt(video_key=None)],
        "model-generated": [_gt(labeller_type="MODEL")],
        "refused source": [_gt(source="phase5b_flight_onset")],
        "outside its coverage_interval": [_gt(coverage_kind="EXHAUSTIVE_IN_INTERVAL",
                                              coverage_interval=[0, 50])],
        "without side_origin": [_gt(side="top")],
        "invalid frame": [_gt(frame=-3)],
        "not in": [_gt(observability="MAYBE")],
        "beyond the video": [_gt(frame=500)],
    }
    for why, recs in cases.items():
        out = G.validate(recs, video_frames={"v1": 400})
        assert any(why in p["why"] for p in out["problems"]), (why, out["problems"])
    near = G.validate([_gt(), _gt(frame=101, timestamp_ms=3366.667)])
    assert near["counts"]["problems"] == 0 and near["counts"]["warnings"] == 1
    _raises(lambda: G.make(nonsense=1), G.GroundTruthError, "unknown field")


def test_03_a_model_named_annotator_is_refused_even_if_typed_human():
    out = G.validate([_gt(annotator_ref="claude-opus-5-5")])
    assert any("model-generated" in p["why"] for p in out["problems"])


def test_04_uncertain_occluded_unobservable_are_states_not_omissions():
    recs = [_gt(observability=o, frame=f, timestamp_ms=round(f * 1000 / 30, 3))
            for f, o in ((10, "UNCERTAIN"), (20, "OCCLUDED"), (30, "AMBIGUOUS"))]
    recs.append(_gt(observability="UNOBSERVABLE", frame=None, timestamp_ms=None))
    assert G.validate(recs)["counts"]["problems"] == 0


# ==================================================================== 3. adapters
def test_05_adapters_over_the_real_label_sources():
    s, sm = A.bfmd_singles()
    d, dm = A.bfmd_doubles()
    h, hm = A.high_serve()
    assert sum(1 for r in s if r["event_type"] == "CONTACT") == 11301
    assert sum(1 for r in d if r["event_type"] == "CONTACT") == 5450
    assert sm["used_to_fit_a_contact_detector"] is True
    assert dm["used_to_fit_a_contact_detector"] is False
    assert hm["used_to_fit_a_contact_detector"] is False
    for recs in (s, d, h):
        assert recs and G.validate(recs)["counts"]["problems"] == 0
        assert {r["labeller_type"] for r in recs} == {"HUMAN"}
        assert {r["review_level"] for r in recs} == {"SINGLE_ANNOTATOR"}
        assert {r["rights"]["usage"] for r in recs} == {"RESEARCH_ONLY_EVALUATION"}
    # BFMD sides are inferred by the dataset, never presented as marked
    assert {r["side_origin"] for r in s if r["side"]} == {"INFERRED"}
    # one record per high-serve EVENT (latest revision), not per store row
    assert hm["events"] == len(h) + sum(hm["excluded"].values())
    assert hm["rows"] >= hm["events"]


def test_06_no_email_or_raw_account_id_reaches_a_record():
    for recs, _ in (A.bfmd_doubles(), A.high_serve()):
        blob = json.dumps(recs)
        assert "@" not in blob, "an e-mail address leaked into contact ground truth"


# ==================================================================== 4. candidates
def test_07_statuses_reasons_and_production_equivalence():
    probs = {}
    probs.update(_peak(60, 0.95))       # above threshold, clean evidence -> CONFIRMED
    probs.update(_peak(120, 0.60))      # 0.5 x 0.8 <= p < 0.8           -> REJECTED
    probs.update(_peak(170, 0.30))      # below the candidate floor       -> no candidate
    res = C.build(FakeDetector(probs), _records(), 30.0, "vid", court=object())
    by = {c["frame"]: c for c in res["candidates"]}
    assert set(by) == {60, 120}
    assert by[60]["status"] == C.CONFIRMED and by[60]["reasons"] == []
    assert by[120]["status"] == C.REJECTED and by[120]["reasons"] == [C.R_BELOW]
    assert C.production_events(res) == [60] and C.confirmed_events(res) == [60]
    for c in res["candidates"]:
        assert c["validated"] is False and c["probability_calibrated"] is False
        assert c["schema"] == C.CANDIDATE_SCHEMA
        assert c["versions"]["config_sha256"] == C.config_sha256(C.DEFAULT_CONFIG)
        assert c["timestamp_ms"] == C.timestamp_ms(c["frame"], 30.0)
    p = by[60]["candidate_player"]
    assert p["local_track_id"] == 3 and p["persistent_identity"] is None


def test_08_abstention_reasons_each_fire_on_their_own_evidence():
    probs = _peak(100, 0.95)
    cases = {
        C.R_CUT: dict(cut_at=95),
        C.R_COURT: dict(cut_at=90, no_court_shot=1),
        C.R_TRUNC: dict(missing=set(range(85, 100))),
        C.R_SHUTTLE: dict(shuttle_gap=set(range(80, 121)) - {100}),
        C.R_POSE: dict(no_pose=set(range(95, 106))),
    }
    for reason, kw in cases.items():
        res = C.build(FakeDetector(probs), _records(**kw), 30.0, "v", court=object())
        c = next(c for c in res["candidates"] if c["frame"] == 100)
        assert c["status"] == C.UNRESOLVED, (reason, c["reasons"])
        assert reason in c["reasons"], (reason, c["reasons"])
        assert C.production_events(res) == [100]      # production would still show it
        assert C.confirmed_events(res) == []


def test_09_court_rule_is_per_camera_shot_not_per_frame():
    """A fixed camera whose court fits on SOME frames of the shot keeps its events."""
    recs = _records()
    for r in recs:
        r["court"]["valid"] = (r["frame_index"] % 50 == 0)     # flaky per-frame fit
    res = C.build(FakeDetector(_peak(101, 0.95)), recs, 30.0, "v", court=object())
    c = res["candidates"][0]
    assert c["status"] == C.CONFIRMED, c["reasons"]
    assert "COURT_FIT_ON_PEAK_FRAME" in c["evidence"]["missing_evidence"]


def test_10_racket_evidence_is_reported_never_decisive():
    probs = {}
    probs.update(_peak(60, 0.95))
    probs.update(_peak(120, 0.60))
    with_r = C.build(FakeDetector(probs), _records(rackets=True), 30.0, "v", court=object())
    without = C.build(FakeDetector(probs), _records(rackets=False), 30.0, "v", court=object())
    assert [(c["frame"], c["status"]) for c in with_r["candidates"]] == \
        [(c["frame"], c["status"]) for c in without["candidates"]]
    c = with_r["candidates"][0]
    assert c["evidence"]["racket_detections"] and \
        c["evidence"]["racket_role"] == "REPORTED_NEVER_DECISIVE"
    assert "RACKET_NEAR_PEAK" in without["candidates"][0]["evidence"]["missing_evidence"]


def test_11_missing_shuttle_on_peak_is_named_not_imputed():
    res = C.build(FakeDetector(_peak(100, 0.95)), _records(shuttle_gap={100}), 30.0, "v",
                  court=object())
    c = res["candidates"][0]
    assert "SHUTTLE_ON_PEAK_FRAME" in c["evidence"]["missing_evidence"]
    assert "100" not in c["evidence"]["shuttle_provenance"]


def test_12_candidate_ids_are_deterministic():
    a = C.build(FakeDetector(_peak(60, 0.95)), _records(), 30.0, "v", court=object())
    b = C.build(FakeDetector(_peak(60, 0.95)), _records(), 30.0, "v", court=object())
    assert [c["candidate_id"] for c in a["candidates"]] == \
        [c["candidate_id"] for c in b["candidates"]]


# ==================================================================== 5. matching
def test_13_matching_is_one_to_one_with_a_declared_tolerance():
    u = {"unit_id": "u", "kind": "EXHAUSTIVE", "region": [0, 300], "truth": [100, 200],
         "other_events": {250: "BOUNCE"}}
    s = E.score_unit(u, [99, 101, 205, 251, 290], 30.0)
    assert len(s["matched"]) == 2
    assert s["false_contacts"] == {101: "OTHER", 251: "AT_BOUNCE", 290: "OTHER"}
    assert s["missed"] == []
    s25 = E.score_unit(dict(u, truth=[100]), [105], 25.0)
    assert s25["tolerance"] == 4 and s25["missed"] == [100]   # 5 frames at 25 fps = 200 ms


def test_14_positives_only_units_never_count_false_contacts():
    u = {"unit_id": "p", "kind": "POSITIVES", "region": [0, 100], "truth": [50]}
    s = E.score_unit(u, [50, 80], 30.0)
    assert s["false_contacts"] == {} and s["unscored_predictions"] == [80]
    agg = E.aggregate([s], {})
    assert agg["precision"]["value"] is None and agg["precision"]["n"] == 0
    assert agg["recall"]["value"] == 1.0 and agg["unscored_predictions"] == 1


def test_15_rates_without_denominators_are_none_and_intervals_bound():
    assert E.rate(0, 0)["value"] is None and E.rate(0, 0)["ci95"] is None
    lo, hi = E.wilson(0, 30)
    assert lo == 0.0 and 0.10 < hi < 0.13
    pr = E.poisson_rate(0, 2.0)
    assert pr["value"] == 0.0 and pr["ci95"] is not None and pr["ci95"][1] > 1.5


def test_16b_an_empty_region_adds_no_exposure():
    s = E.score_unit({"unit_id": "e", "kind": "PRE_SERVE", "region": [50, 40], "truth": []},
                     [45], 30.0)
    assert s["seconds"] == 0 and s["predicted"] == [] and s["false_contacts"] == {}


def test_16_unobservable_truth_is_excluded_with_its_neighbourhood():
    u = {"unit_id": "x", "kind": "EXHAUSTIVE", "region": [0, 300], "truth": [],
         "exclude": [150]}
    s = E.score_unit(u, [149, 260], 30.0)
    assert s["predicted"] == [260] and s["false_contacts"] == {260: "OTHER"}


# ==================================================================== 6. rally adapter
def _cands():
    res = C.build(FakeDetector({**_peak(40, 0.95), **_peak(44, 0.9), **_peak(90, 0.92),
                                **_peak(140, 0.6)}), _records(), 30.0, "v", court=object())
    return res["candidates"]


def test_17_rally_adapter_is_disabled_by_default():
    cfg = RA.load_config()
    assert cfg["enabled"] is False
    out = RA.segment(_records(), _cands(), 30.0, "v")
    assert out["state"] == RA.DISABLED and out["rallies"] == []
    doc = json.load(open(RA.CONFIG_PATH, encoding="utf-8"))
    assert doc["enabled"] is False and doc["rally_adapter"]["enabled"] is False
    assert doc["mode"] == "experimental"


def test_18_rally_adapter_orders_dedups_and_keeps_provenance():
    cands = list(reversed(_cands()))                      # out of order on purpose
    contacts, prov, rep = RA.to_rally_contacts(cands, 30.0, "PRODUCTION_EQUIVALENT", 0.2)
    frames = [c["contact_frame"] for c in contacts]
    assert frames == sorted(frames)
    assert all(c["player_id"] is None for c in contacts)
    assert rep["excluded_by_policy"] == sum(1 for c in cands if c["status"] == C.REJECTED)
    assert len(rep["duplicates_merged"]) == 0 or all(
        abs(d["frames"][0] - d["frames"][1]) <= rep["dedup_window_frames"]
        for d in rep["duplicates_merged"])
    for f, p in prov.items():
        assert p["validated"] is False and p["candidate_id"].startswith("cc_")
    # an explicit duplicate pair inside the window keeps the higher probability
    a = dict(cands[0], frame=200, timestamp_ms=C.timestamp_ms(200, 30.0),
             detector_probability=0.81, candidate_id="cc_a", status=C.CONFIRMED)
    b = dict(a, frame=203, timestamp_ms=C.timestamp_ms(203, 30.0),
             detector_probability=0.99, candidate_id="cc_b")
    c2, p2, r2 = RA.to_rally_contacts([a, b], 30.0, "CONFIRMED_ONLY", 0.2)
    assert [c["contact_frame"] for c in c2] == [203]
    assert r2["duplicates_merged"][0]["kept"] == "cc_b"


def test_19_rally_adapter_refuses_bad_records():
    c = dict(_cands()[0])
    _raises(lambda: RA.to_rally_contacts([dict(c, timestamp_ms=1.0)], 30.0),
            RA.AdapterError, "disagrees")
    _raises(lambda: RA.to_rally_contacts([dict(c, schema="x")], 30.0), RA.AdapterError)
    _raises(lambda: RA.to_rally_contacts([c], 30.0, "EVERYTHING"), RA.AdapterError)
    _raises(lambda: RA.to_rally_contacts([], 0.0), RA.AdapterError)


def test_20_rally_adapter_through_the_real_segmenter_with_missing_events():
    from src.rally.calibrate import load_policy
    recs = _records(n=400)
    cands = C.build(FakeDetector({**_peak(40, 0.95), **_peak(90, 0.92),
                                  **_peak(140, 0.93)}), recs, 30.0, "v", court=object())
    on = {"enabled": True, "mode": "experimental", "policy": "CONFIRMED_ONLY",
          "dedup_window_seconds": 0.2}
    out = RA.segment(recs, cands["candidates"], 30.0, "v", on, load_policy("BFMD"))
    assert out["state"] == "OK"
    for r in out["rallies"]:
        for c in r["contacts"]:
            assert c["provenance"] is not None and c["provenance"]["validated"] is False
        assert r["contact_uncertainty"]["validated_contacts"] == 0
    none = RA.segment(recs, [], 30.0, "v", on, load_policy("BFMD"))
    assert none["state"] == "OK" and none["adapter"]["passed"] == 0


# ==================================================================== 7. stroke
def test_21_nine_class_taxonomy_is_intact():
    assert SG.nine_class() == list(SG.NINE_EXPECTED)


def test_22_six_class_never_maps_lift_or_net_shot():
    assert SG.to_six("lift")[0] is None and "never mapped to clear" in SG.to_six("lift")[2]
    assert SG.to_six("net_shot")[0] is None
    assert SG.to_six("high_serve") == ("serve", "high_serve", "SERVE_SUBTYPE_KEPT")
    assert SG.to_six("net_kill")[0] == "net_kill"
    _raises(lambda: SG.assert_no_prohibited_mapping({"lift": "clear"}), SG.TaxonomyError)
    _raises(lambda: SG.assert_no_prohibited_mapping({"net_shot": "net_kill"}),
            SG.TaxonomyError)
    assert set(SG.SIX) - set(SG.NINE_EXPECTED) == {"net_kill", "serve"}


def test_23_split_isolation_finds_player_match_and_video_leaks():
    rows = [{"split": "train", "player": ["A", "B"], "match": "m1", "video": "v1"},
            {"split": "test", "player": ["B", "C"], "match": "m2", "video": "v1"}]
    out = SG.split_isolation(rows)
    assert out["leaks"] == {"player": ["B"], "match": [], "video": ["v1"]}
    assert SG.split_isolation([{"split": "train", "player": ["A"], "match": "m",
                                "video": "v"}])["isolated"]["video"]


def test_24_stroke_gate_is_blocked_on_single_annotator_research_labels():
    acc = json.load(open(os.path.join(ROOT, "CONTACT_GROUND_TRUTH_FINAL.json"),
                         encoding="utf-8"))["acceptance_criteria"]
    g = SG.gate({"review_levels": {"SINGLE_ANNOTATOR"},
                 "usages": {"RESEARCH_ONLY_EVALUATION"},
                 "final_test": {"precision": {"ci95": [0.95, 0.99]},
                                "recall": {"ci95": [0.9, 0.95]}}, "acceptance": acc})
    assert g["status"] == "BLOCKED" and len(g["blockers"]) == 2
    ok = SG.gate({"review_levels": {"ADJUDICATED"}, "usages": {"PRODUCTION_ELIGIBLE"},
                  "final_test": {"precision": {"ci95": [0.85, 0.9]},
                                 "recall": {"ci95": [0.75, 0.8]}}, "acceptance": acc})
    assert ok["status"] == "OPEN"
    assert SG.gate({"review_levels": set(), "usages": set(), "final_test": None,
                    "acceptance": acc})["status"] == "BLOCKED"


# ==================================================================== 8. isolation
def _imports(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            out.add(n.module)
            out.update(f"{n.module}.{a.name}" for a in n.names)
    return out


def _file_of(mod):
    base = os.path.join(ROOT, *mod.split("."))
    for p in (base + ".py", os.path.join(base, "__init__.py")):
        if os.path.exists(p):
            return p
    return None


def test_25_production_entry_points_never_reach_the_new_package():
    roots = ["streamlit_app/dashboard/app.py", "scripts/analyse_video.py",
             "run_coach_dashboard.py", "run_unified_pipeline.py"]
    seen, todo = set(), [os.path.join(ROOT, r) for r in roots if os.path.exists(
        os.path.join(ROOT, r))]
    reached = set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        for m in _imports(p):
            reached.add(m)
            f = _file_of(m)
            if f and f not in seen:
                todo.append(f)
    assert len(seen) > 50, f"the import walk only reached {len(seen)} files"
    # Premise updated 2026-10-10 by the owner-authorised dashboard wiring (Option A,
    # reports/DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md): the coach view may now reach the
    # flag-gated layers through streamlit_app/services/contact_analysis_router.py - default route
    # legacy - and ONLY those. The trial path and the trial app stay unreachable.
    allowed = {"src.contact_events", "src.contact_events.production_flags",
               "src.contact_events.flagged_analysis", "src.contact_events.court_policy",
               "src.contact_events.shot_court_analysis", "src.contact_events.production_layers",
               "src.contact_events.shuttle_trajectory", "src.contact_events.player_evidence",
               "src.contact_events.doubles_attribution", "src.contact_events.temporal_contact",
               "src.contact_events.feature_contract_v2", "src.contact_events.candidates",
               "src.contact_events.stroke_gate", "src.contact_events.evaluation",
               "src.contact_events.evaluation.match",
               # added 2026-10-11 with the disabled court-alignment layer and monitoring
               # (reports/COURT_IDENTITY_ALIGNMENT_DESIGN.md); reached only on the flagged route
               "src.contact_events.court_alignment", "src.contact_events.identity_alignment",
               "src.contact_events.monitoring",
               # added 2026-10-11 (contact production-readiness brief): ONE frame/time timeline
               # for every flagged layer, built on the existing timebase module's container
               # timestamps, and the temporal contact-event detector. Both flagged, default off.
               "src.contact_events.timeline", "src.contact_events.timebase",
               "src.contact_events.event_detector",
               # owner-approved 2026-11-01 (reports/DASHBOARD_WIRING_20261101.md): the side-first
               # attribution and landing layers, attached on the flagged route only, behind
               # config/contact_trajectory_layers.json (absent = off)
               "src.contact_events.trajectory_layers",
               "src.contact_events.hitter_attribution",
               "src.contact_events.landing_estimate"}
    bad = sorted(m for m in reached if m.startswith("src.contact_events") and m not in allowed)
    assert not bad, f"production reaches the experimental package: {bad}"
    trial = [m for m in reached if m.startswith(("src.contact_events.trial_", "trial_apps"))]
    assert not trial, trial


def test_26_production_configuration_keeps_every_contact_layer_off():
    import yaml
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    for k in ("contact_detection", "contact_event_segmentation", "shot_classification",
              "shot_feature_extraction", "rally_segmentation", "contact_event_attribution",
              "player_racket_attribution"):
        assert cfg[k]["enabled"] is False, k


def test_27_production_files_match_the_recorded_baseline():
    path = os.path.join(ROOT, "outputs", "contact_stroke", "production_baseline.json")
    assert os.path.exists(path), "no production baseline recorded (scripts/contact_stroke_baseline.py record)"
    base = json.load(open(path, encoding="utf-8"))["files"]
    # An APPLIED owner-authorised change (recorded, never inferred) may differ; its output
    # equivalence is enforced by contact_stroke_baseline.py verify and
    # tests/test_dashboard_flagged_integration.py. Premise updated 2026-10-10 (Option A wiring).
    auth = os.path.join(ROOT, "outputs", "contact_stroke", "production_change_authorisations.json")
    authorised = ({a["file"] for a in json.load(open(auth, encoding="utf-8"))["authorisations"]
                   if a.get("status") == "APPLIED"} if os.path.exists(auth) else set())
    changed = []
    for rel, want in base.items():
        if rel.startswith("data/") or rel in authorised:   # human stores may legitimately grow
            continue
        h = hashlib.sha256(open(os.path.join(ROOT, rel), "rb").read()).hexdigest()
        if h != want:
            changed.append(rel)
    assert not changed, f"production files changed: {changed}"


def test_28_evaluation_files_are_written_once():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "cce", os.path.join(ROOT, "scripts", "contact_candidate_eval.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    d = tempfile.mkdtemp()
    p = os.path.join(d, "x.json")
    m.write_once(p, {"a": 1})
    _raises(lambda: m.write_once(p, {"a": 2}), SystemExit, "written once")
    assert m.load_verified(p) == {"a": 1}
    with open(p, "w", encoding="utf-8") as fh:
        fh.write('{"a": 3}')
    _raises(lambda: m.load_verified(p), SystemExit, "changed since")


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
