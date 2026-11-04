"""
Tests for production readiness: the evaluation manifest validator and hitter labels, metrics with
match-level intervals, the rollout gate, an end-to-end rollback drill through the coach view,
privacy-safe monitoring and decision logging, and the recorded runtime verification.

    python tests/test_production_readiness.py      (or pytest)
"""
from __future__ import annotations

import copy
import json
import logging
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.contact_events import evaluation_manifest as EM               # noqa: E402
from src.contact_events import production_flags as PF                  # noqa: E402
from src.contact_events import rollout as RO                           # noqa: E402

_PASSED, _FAILED = [], []
A, B_, C = "annotator-a", "annotator-b", "adjudicator-c"
REGISTRY = {"reviewers": [
    {"reviewer_id": A, "status": "ACTIVE", "scope": ["contact_annotation"]},
    {"reviewer_id": B_, "status": "ACTIVE", "scope": ["contact_annotation"]},
    {"reviewer_id": C, "status": "ACTIVE", "scope": ["contact_adjudication"]}]}


def _video(sha="a" * 64, group="g1", part="HELDOUT", discipline="DOUBLES"):
    return {"video_sha256": sha, "group_id": group, "partition": part, "discipline": discipline,
            "rights": {"declaration_ref": "decl-1", "basis": "owned recording",
                       "consent_ref": "consent-1", "declared_by": C,
                       "permitted_use": ["EVALUATION"]},
            "decode": {"decoder": "pyav", "decoder_version": "14.0", "timebase": "PTS",
                       "timing_class": "CFR", "nominal_fps": 30.0, "frame_count": 9000},
            "camera_cuts": {"detector": "shot_boundary/1", "cut_frames": [120, 900]},
            "annotation": {"protocol_version": "contact_annotation_protocol/3",
                           "annotators": [A, B_], "adjudicator": C,
                           "pass_files_sha256": {"1": "b" * 64, "2": "c" * 64},
                           "adjudicated_sha256": "d" * 64},
            "scored_intervals": [[0, 8999]],
            "hitter_labels": {"schema": EM.HITTER_SCHEMA, "present": True, "coverage": 1.0}}


def _manifest(videos):
    return {"schema": EM.MANIFEST_SCHEMA, "dataset_id": "ds-1", "frozen_at": "2026-10-11",
            "protocol": {"contact": "contact_annotation_protocol/3"},
            "matching_rules": {"tolerance_ms": 166.7, "one_to_one": True}, "videos": videos}


def test_01_a_complete_manifest_validates_and_each_requirement_is_enforced():
    never_used = lambda sha: set()                                     # noqa: E731
    ok = _manifest([_video(), _video("e" * 64, "g2", "DEV", "SINGLES")])
    assert EM.validate(ok, REGISTRY, never_used) == []

    def broken(mutate):
        m = copy.deepcopy(ok)
        mutate(m)
        return EM.validate(m, REGISTRY, never_used)
    cases = [
        (lambda m: m["videos"][0]["rights"].pop("consent_ref"), "RIGHTS_MISSING:consent_ref"),
        (lambda m: m["videos"][0]["rights"].update(permitted_use=["TRAINING"]),
         "RIGHTS_NOT_PERMITTED_FOR_EVALUATION"),
        (lambda m: m["videos"][0]["annotation"].update(annotators=[A, A]),
         "TWO_DISTINCT_ANNOTATORS_REQUIRED"),
        (lambda m: m["videos"][0]["annotation"].update(adjudicator=A),
         "DISTINCT_ADJUDICATOR_REQUIRED"),
        (lambda m: m["videos"][0]["annotation"].update(annotators=[A, "stranger"]),
         "ANNOTATOR_NOT_REGISTERED_FOR_contact_annotation"),
        (lambda m: m["videos"][0]["annotation"].update(adjudicator=B_),
         "ADJUDICATOR_NOT_REGISTERED_FOR_contact_adjudication"),
        (lambda m: m["videos"][1].update(group_id="g1"), "IN_MORE_THAN_ONE_PARTITION"),
        (lambda m: m["videos"][1].update(video_sha256="a" * 64), "DUPLICATE_VIDEO"),
        (lambda m: m["videos"][0]["decode"].update(timing_class="VFR_OR_GAPS",
                                                   timebase="INDEX_OVER_FPS"),
         "VFR_REQUIRES_PTS"),
        (lambda m: m["videos"][0].update(hitter_labels={}),
         "DOUBLES_ATTRIBUTION_NEEDS_HITTER_LABELS"),
        (lambda m: m["videos"][0].pop("camera_cuts"), "CAMERA_CUTS"),
        (lambda m: m["videos"][0]["annotation"].update(pass_files_sha256={}),
         "ANNOTATION_FILES_NOT_HASHED"),
        (lambda m: m.update(template=True), "TEMPLATE_IS_NOT_A_DATASET"),
        (lambda m: m["matching_rules"].pop("one_to_one"), "MATCHING_RULES_INCOMPLETE"),
    ]
    for mutate, code in cases:
        errs = broken(mutate)
        assert any(code in e for e in errs), (code, errs)
    # a held-out video with ANY prior use is refused; DEV is not checked against it
    used = {"a" * 64: {"CONSUMED_FINAL_TEST"}}
    errs = EM.validate(ok, REGISTRY, lambda sha: used.get(sha, set()))
    assert errs == ["videos[0]:HELDOUT_PREVIOUSLY_USED:CONSUMED_FINAL_TEST"], errs
    assert "REVIEWER_REGISTRY_NOT_CHECKED" in EM.validate(ok, None, never_used)
    assert "USAGE_REGISTRY_NOT_CHECKED" in EM.validate(ok, REGISTRY, None)


def test_02_the_registered_video_index_refuses_consumed_footage_by_content():
    idx = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness",
                       "registered_video_hashes.json")
    doc = json.load(open(idx, encoding="utf-8"))
    vids = doc["videos"]
    assert len(vids) >= 53 and doc["missing_files"] == [] and doc["chain_problems"] == []
    consumed = [s for s, e in vids.items() if "CONSUMED_FINAL_TEST" in e["usages"]]
    assert consumed, "the consumed final-test footage must be indexed"
    blob = json.dumps(doc)
    assert ".mp4" not in blob and "dataset/" not in blob and "\\\\" not in blob
    m = _manifest([_video(sha=consumed[0])])
    errs = EM.validate(m, REGISTRY, lambda sha: set(vids.get(sha, {}).get("usages", [])))
    assert any("HELDOUT_PREVIOUSLY_USED" in e for e in errs), errs


def test_03_hitter_labels_and_box_to_track_matching():
    lab = {"schema": EM.HITTER_SCHEMA, "contact_ref": "c1", "video_sha256": "a" * 64,
           "frame": 10, "annotator": A, "pass": 1,
           "hitter": {"kind": "PERSON_BOX", "box": [100, 100, 200, 400], "side": "NEAR"}}
    assert EM.validate_hitter_label(lab) == []
    bad = dict(lab, hitter={"kind": "PERSON_BOX", "box": [200, 100, 100, 400]})
    assert "HITTER_BOX" in EM.validate_hitter_label(bad)
    assert "HITTER_KIND" in EM.validate_hitter_label(dict(lab, hitter={"kind": "GUESS"}))
    players = [{"local_track_id": 3, "bbox": [105, 110, 205, 405]},
               {"local_track_id": 4, "bbox": [400, 100, 500, 400]}]
    assert EM.hitter_track_from_box([100, 100, 200, 400], players) == {
        "track_id": 3, "status": "MATCHED"}
    both = players + [{"local_track_id": 5, "bbox": [100, 105, 200, 400]}]
    assert EM.hitter_track_from_box([100, 100, 200, 400], both)["status"] == "AMBIGUOUS"
    assert EM.hitter_track_from_box([700, 0, 800, 50], players)["track_id"] is None


def test_04_metrics_are_reported_with_match_level_intervals():
    per_match = {f"m{i}": {"tp": 8 + i % 3, "fp": 1 + i % 2, "fn": 2, "minutes": 5.0,
                           "abstained": 1, "candidates": 12, "timing_abs_frames_sum": 9,
                           "timing_n": 9, "attr_with_ref": 10, "attr_attributed": 6,
                           "attr_correct": 5} for i in range(6)}
    r = EM.metrics_with_ci(per_match, b=500)
    for k in ("precision", "recall", "false_contacts_per_minute", "timing_mae_frames",
              "abstention_rate", "attribution_accuracy_on_attributed",
              "attribution_accuracy_unknown_counted_wrong", "known_player_coverage"):
        assert r[k]["value"] is not None and r[k]["ci95"][0] <= r[k]["value"] <= r[k]["ci95"][1]
        assert r[k]["clusters"] == 6, k
    assert r["resampling_unit"] == "MATCH"
    assert r["known_player_coverage"]["value"] == 0.6
    assert r["attribution_accuracy_on_attributed"]["value"] == round(30 / 36, 4)


def test_05_the_rollout_gate_blocks_every_feature_without_evidence():
    st = RO.state()
    assert st["state"] == "LEGACY_ALL_OFF" and st["violations"] == []
    g = RO.gate()
    assert g["allowed"] == [], g["allowed"]
    feats = g["features"]
    assert "NO_HUMAN_REVIEW_WORKFLOW_FOR_UNKNOWN_HITTERS" in feats["doubles_attribution"]["reasons"]
    # dependencies are checked on their own
    partial = RO.gate({"doubles_attribution": True},
                      {"evaluations_passed": ["doubles_attribution"],
                       "features_authorised": ["doubles_attribution"],
                       "human_review_for_unknown_hitters": True})
    reasons = partial["features"]["doubles_attribution"]["reasons"]
    assert set(reasons) == {"DEPENDENCY_OFF:dashboard_route_flagged",
                            "DEPENDENCY_OFF:court_policy_shot_consensus",
                            "DEPENDENCY_OFF:court_identity_alignment"}, reasons
    # with all evidence and dependencies, the gate would allow; nothing here provides that
    full = RO.gate({k: True for k in RO.FEATURES},
                   {"evaluations_passed": ["court_policy_shot_consensus", "identity_alignment",
                                           "doubles_attribution", "side_first_attribution",
                                           "landing_estimate", "hitter_stroke_rules"],
                    "features_authorised": list(RO.FEATURES),
                    "human_review_for_unknown_hitters": True})
    assert sorted(full["allowed"]) == sorted(RO.FEATURES)
    # an evaluation file that is not independent never counts
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "eval.json")
        json.dump({"dataset_independent": False, "arms": {
            "court_policy_shot_consensus": {"acceptance": {"passed": True}}}}, open(p, "w"))
        assert RO.evidence(p)["evaluations_passed"] == []


def test_06_rollback_drill_end_to_end_through_the_coach_view():
    import contact_stroke_baseline as B
    import test_dashboard_flagged_integration as T
    from src.contact_events import court_alignment as CAL
    from streamlit_app.services import contact_analysis_router as CAR
    V = T._view()
    aid = B.ANALYSES[0]
    T._clear()
    legacy = V._result(T._ctx(aid))
    with tempfile.TemporaryDirectory() as d:
        route = os.path.join(d, "route.json")
        flags = os.path.join(d, "flags.json")
        json.dump({"schema": CAR.INTEGRATION_SCHEMA, "route": CAR.FLAGGED}, open(route, "w"))
        json.dump({"schema": PF.FLAGS_VERSION, "flags": {
            "court_policy": "shot_consensus", "shuttle_trajectory": True,
            "temporal_contact": True, "doubles_attribution": True,
            "contact_diagnostics": True}}, open(flags, "w"))
        # ENABLE (in this process only) ...
        CAR.reload(route)
        PF.reload(flags)
        CAL.override_for_tests(True)
        try:
            on = V._result(T._ctx(aid))
            assert on["contact_flags"]["values"]["court_policy"] == "shot_consensus"
            assert on["contact_flags"]["court_alignment"]["applied"] is True
            assert "contact_monitoring" in on
        finally:
            # ... and ROLL BACK: the shipped files, re-read
            CAR.reload()
            PF.reload()
            CAL.override_for_tests(None)
    back = V._result(T._ctx(aid))
    assert "contact_flags" not in back and T._strip(back) == T._strip(legacy)
    assert CAR.decide()["route"] == CAR.LEGACY and PF.current().is_default
    assert CAL.current().enabled is False
    assert RO.state()["state"] == "LEGACY_ALL_OFF"


def test_07_monitoring_and_decision_logs_are_privacy_safe():
    from src.contact_events import monitoring as MON
    from streamlit_app.services import contact_analysis_router as CAR
    raw = "Jane Q Player-Match-Final"
    res = {"video_id": raw, "contact": {"state": "OK", "events": [{"frame": 1}],
                                        "suppressed_runs": [{"frames": 30}]},
           "contact_flags": {"analysis_path": "flagged_analysis", "fingerprint": "abc",
                             "court_policy_effective": "shot_consensus",
                             "frame_geometry": {"status": "VALID"}},
           "court_plan": {"shots": [{"status": "COURT_UNAVAILABLE",
                                     "reasons": ["NO_VALID_COURT_IN_SHOT"]}]},
           "doubles_attribution": {"state": "OK", "summary": {
               "attributed_to_a_track": 0, "unknown": 1,
               "unknown_reasons": {"AMBIGUOUS_NEAREST_PLAYERS": 1}}}}
    m = MON.summarise(res)
    blob = json.dumps(m)
    assert raw not in blob and m["video"].startswith("vid_") and m["is_signal_not_accuracy"]
    assert m["court_abstentions"] == {"NO_VALID_COURT_IN_SHOT": 1}
    assert m["frames_suppressed_no_court"] == 30 and m["attribution"]["needs_human_review"] == 1
    # the route decision is logged once per process per outcome, without paths or names
    records = []

    class _H(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())
    h = _H()
    log = logging.getLogger("contact_analysis_router")
    log.addHandler(h)
    log.setLevel(logging.INFO)
    CAR._LOGGED.clear()
    try:
        CAR.decide()
        CAR.decide()
    finally:
        log.removeHandler(h)
    assert len(records) == 1, records
    rec = json.loads(records[0])
    assert rec["event"] == "contact_route_decision" and rec["route"] == "legacy"
    assert ".json" not in records[0] and ":\\" not in records[0]


def test_08_the_recorded_runtime_verification_passed():
    p = os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness",
                     "runtime_verification.json")
    doc = json.load(open(p, encoding="utf-8"))
    assert doc["all_pass"] is True and len(doc["checks"]) >= 10
    for name in ("default", "missing_integration", "malformed_integration",
                 "flagged_defaults", "malformed_flags"):
        s = doc["scenarios"][name]
        assert s["app_exception"] == [] and s["result_digest"] == s["legacy_reference_digest"]
    assert doc["hashes"]["streamlit_app/services/contact_stroke_service.py"].startswith(
        "6aa2a68c0745b745")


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
