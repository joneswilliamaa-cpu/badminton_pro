"""
GROUND-TRUTH CONTACT EVALUATION WORKFLOW. No GPU, no weights, no video.

ADDITIVE. No existing test file is modified; every test here is new and none weakens an
existing assertion.

SYNTHETIC FIXTURES ARE USED TO TEST THE MEASURING INSTRUMENT, NEVER TO MEASURE THE MODEL.
The metric functions are exercised against hand-built predicted/truth lists whose correct
answer is known by construction. That is how a measuring instrument is verified. None of these
fixtures touches the real label store, and no result from them is reported as a measurement of
the contact pipeline - `CONTACT_PRECISION` stays NOT_MEASURED.

THE LOAD-BEARING TESTS, and what each one would have caught:

  test_packets_are_not_independent_samples
      The central finding. 66 packets are 45 physical events, and 15 groups contain BOTH
      sampling strata - the same incident as a model hit and a model miss. Any statistic over
      packets over-counts.

  test_clip_bootstrap_resamples_clips_not_items
      Bootstrapping events or frames reports an interval several times too narrow and is the
      single easiest way to manufacture a promotable-looking result from a tiny corpus.

  test_undefined_metrics_are_null_not_zero
      A precision of 0.0 and "precision was never measured" are opposite statements.

  test_frozen_evaluation_refuses_without_labels
      An evaluation that runs on an empty ground truth would emit zeros that read as
      measurements.

  test_a_reviewer_session_exposes_no_model_information
      Blindness is checked on the session's surface, not promised in a docstring.
"""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import yaml

from src.eval import contact_event_metrics as M
from src.eval import contact_ground_truth as G
from _runner import main

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CFG_PATH = os.path.join(ROOT, "config", "unified_pipeline.yaml")
MANIFEST = os.path.join(ROOT, "CONTACT_PACKET_MANIFEST.json")
GROUPS = os.path.join(ROOT, "CONTACT_EVENT_GROUPS.json")
SPLIT = os.path.join(ROOT, "CONTACT_SPLIT_MANIFEST.json")
AGREE = os.path.join(ROOT, "CONTACT_INTER_REVIEWER_AGREEMENT.json")
ADJ = os.path.join(ROOT, "CONTACT_ADJUDICATION.json")
LOCK = os.path.join(ROOT, "CONTACT_EVALUATION_DECISION_LOCK.json")
FROZEN = os.path.join(ROOT, "CONTACT_FROZEN_METRICS.json")
FINAL = os.path.join(ROOT, "CONTACT_GROUND_TRUTH_FINAL.json")
REGISTRY = os.path.join(ROOT, "outputs", "contact_ground_truth", "reviewer_registry.json")

REVIEWERS = {"REVIEWER_A", "REVIEWER_B", "ADJUDICATOR"}


def read(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def packet(pid="cp_0001", clip="clipX", centre=100, n=12):
    frames = []
    for off in range(-n, n + 1):
        frames.append({"frame_index": centre + off, "timestamp_s": (centre + off) / 30.0,
                       "offset_from_centre": off, "shuttle_detected": True,
                       "shuttle_state": "DETECTED",
                       "shuttle_bbox": [10.0, 10.0, 18.0, 18.0],
                       "racket_bboxes": [[0.0, 0.0, 40.0, 40.0]]})
    return {"packet_id": pid, "clip": clip, "width": 1280, "height": 720, "fps": 30.0,
            "coordinate_space": "SOURCE_VIDEO_PIXELS", "centre_frame_index": centre,
            "centre_timestamp_s": centre / 30.0, "context_frames_each_side": n,
            "frames": frames, "question": "does a contact occur?",
            "labels_allowed": list(G.LABELS), "instructions": ["look at the motion"],
            "label": None, "reviewer": None, "pass_number": None,
            "reviewer_confidence": None, "reviewer_notes": None,
            "adjudication_status": "NOT_REVIEWED", "adjudicated_label": None,
            "adjudicator": None}


def ann(pid, rid, label, seen=None, valid=True, notes=None):
    a = G.make_annotation(pid, rid, label, "2026-08-26T00:00:00Z",
                          "SHUTTLE_AND_RACKET_VISIBLE", notes, valid)
    G.validate_annotation(a, {pid}, REVIEWERS, seen)
    return a


def tmproot():
    d = tempfile.mkdtemp(prefix="cgt_")
    return d


# ================================================== 1-8: schema and annotation validation
def test_1_label_vocabulary_and_definitions_are_explicit():
    assert G.LABELS == ("CONTACT", "NO_CONTACT", "UNCERTAIN")
    assert set(G.LABEL_DEFINITIONS) == set(G.LABELS)
    for lab, text in G.LABEL_DEFINITIONS.items():
        assert len(text) > 40, f"{lab} has no real definition"
    assert G.UNCERTAIN not in G.BINARY_LABELS, (
        "UNCERTAIN must never be treated as a binary label - forcing it would manufacture "
        "agreement and hide the cases the detector cannot support")


def test_2_invalid_label_is_rejected():
    for bad in ("CONTACT_CONFIRMED", "MAYBE", "", None, "contact", 1):
        a = G.make_annotation("cp_0001", "REVIEWER_A", "CONTACT", "t",
                              "SHUTTLE_AND_RACKET_VISIBLE")
        a["label"] = bad
        try:
            G.validate_annotation(a, {"cp_0001"}, REVIEWERS)
        except G.GroundTruthError:
            continue
        raise AssertionError(f"label {bad!r} must be rejected")


def test_3_missing_packet_id_is_rejected():
    for bad in ("", None, 5):
        a = G.make_annotation("cp_0001", "REVIEWER_A", "CONTACT", "t",
                              "SHUTTLE_AND_RACKET_VISIBLE")
        a["packet_id"] = bad
        try:
            G.validate_annotation(a, {"cp_0001"}, REVIEWERS)
        except G.GroundTruthError:
            continue
        raise AssertionError(f"packet_id {bad!r} must be rejected")


def test_4_annotation_of_a_packet_outside_the_manifest_is_rejected():
    a = G.make_annotation("cp_9999", "REVIEWER_A", "CONTACT", "t",
                          "SHUTTLE_AND_RACKET_VISIBLE")
    try:
        G.validate_annotation(a, {"cp_0001"}, REVIEWERS)
    except G.GroundTruthError:
        return
    raise AssertionError("annotating a packet the audit never saw must be rejected")


def test_5_unknown_reviewer_is_rejected():
    a = G.make_annotation("cp_0001", "SOMEONE_ELSE", "CONTACT", "t",
                          "SHUTTLE_AND_RACKET_VISIBLE")
    try:
        G.validate_annotation(a, {"cp_0001"}, REVIEWERS)
    except G.GroundTruthError:
        return
    raise AssertionError("an unregistered reviewer must be rejected - independence cannot be "
                         "established for one")


def test_6_duplicate_reviewer_annotation_is_rejected():
    seen = set()
    ann("cp_0001", "REVIEWER_A", "CONTACT", seen)
    try:
        ann("cp_0001", "REVIEWER_A", "NO_CONTACT", seen)
    except G.GroundTruthError:
        # and a DIFFERENT reviewer on the same packet is fine
        ann("cp_0001", "REVIEWER_B", "NO_CONTACT", seen)
        return
    raise AssertionError("one reviewer voting twice on one packet must be rejected")


def test_7_non_finite_and_malformed_fields_are_rejected():
    a = G.make_annotation("cp_0001", "REVIEWER_A", "CONTACT", "t",
                          "SHUTTLE_AND_RACKET_VISIBLE")
    for field, bad in (("valid", "yes"), ("annotated_at", ""), ("notes", 5),
                       ("evidence_visibility", "MAYBE_VISIBLE"),
                       ("annotation_version", "v0")):
        b = dict(a)
        b[field] = bad
        try:
            G.validate_annotation(b, {"cp_0001"}, REVIEWERS)
        except G.GroundTruthError:
            continue
        raise AssertionError(f"{field}={bad!r} must be rejected")
    b = dict(a)
    b["valid"] = True
    b["notes"] = None
    G.validate_annotation(b, {"cp_0001"}, REVIEWERS)
    # unknown extra field
    c = dict(a)
    c["secret_score"] = 0.9
    try:
        G.validate_annotation(c, {"cp_0001"}, REVIEWERS)
    except G.GroundTruthError:
        return
    raise AssertionError("an unknown annotation field must be rejected")


def test_8_notes_are_optional_and_never_a_decision_channel():
    """Notes must be free text that no statistic reads, or the label stops being the label."""
    seen = set()
    a = ann("cp_0001", "REVIEWER_A", "UNCERTAIN", seen, notes="looks like a contact to me")
    assert a["notes"] is not None
    assert a["label"] == "UNCERTAIN", "the note must not change the label"
    # the agreement computation must read `label` only
    import inspect
    src = inspect.getsource(G._agreement_block) + inspect.getsource(G.agreement)
    assert '"notes"' not in src and "['notes']" not in src, (
        "the agreement computation must never read notes")


# ============================================ 9-10: reviewer blindness and isolation
def test_9_a_reviewer_session_exposes_no_model_information():
    root = tmproot()
    try:
        views = {"cp_0001": G.reviewer_view(packet())}
        s = G.AnnotationSession(root, G.ROUND_1, "REVIEWER_A", views, REVIEWERS)
        surface = [n for n in dir(s) if not n.startswith("__")]
        for banned in ("prediction", "predicted", "status", "score", "confidence",
                       "stratum", "labels", "annotations", "other", "adjudication",
                       "round_1", "peek"):
            assert not any(banned in n.lower() for n in surface), (
                f"the session exposes {banned!r} through {surface}")
        assert set(surface) >= {"packet", "packet_ids", "submit", "close"}
        # the packet handed over carries nothing forbidden
        assert not G.find_leaks(s.packet("cp_0001"), "cp_0001")
        # and it is a copy: mutating it cannot corrupt the corpus
        p = s.packet("cp_0001")
        p["frames"] = []
        assert s.packet("cp_0001")["frames"], "the session handed out a live reference"
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_10_reviewer_isolation_is_enforced_at_construction():
    root = tmproot()
    try:
        views = {"cp_0001": G.reviewer_view(packet())}
        s = G.AnnotationSession(root, G.ROUND_1, "REVIEWER_A", views, REVIEWERS)
        s.submit("cp_0001", "CONTACT", "t", "SHUTTLE_AND_RACKET_VISIBLE")
        s.close()
        # the same reviewer cannot re-open their own completed round
        try:
            G.AnnotationSession(root, G.ROUND_1, "REVIEWER_A", views, REVIEWERS)
            raise AssertionError("re-opening a completed round must be refused")
        except G.GroundTruthError:
            pass
        # and cannot be their own second opinion
        try:
            G.AnnotationSession(root, G.ROUND_2, "REVIEWER_A", views, REVIEWERS)
            raise AssertionError("round 2 by the round-1 reviewer must be refused")
        except G.GroundTruthError:
            pass
        # a DIFFERENT reviewer may open round 2, and sees no round-1 label
        s2 = G.AnnotationSession(root, G.ROUND_2, "REVIEWER_B", views, REVIEWERS)
        assert s2.packet("cp_0001").get("label") is None
        # The strongest available statement: the round-2 view is byte-identical to a pristine
        # sanitised view, so NOTHING from round 1 - not the label, the reviewer id, the
        # confidence, nor the timestamp - reached the second reviewer.
        fresh = G.reviewer_view(packet())
        assert (json.dumps(s2.packet("cp_0001"), sort_keys=True)
                == json.dumps(fresh, sort_keys=True)), "round 2 must not see round 1's label"
        # A substring scan for "CONTACT" cannot express this: the label VOCABULARY and the label
        # DEFINITIONS legitimately contain the word, because the reviewer has to choose from them.
        # Scan for the decision-carrying KEYS instead.
        blob = json.dumps(s2.packet("cp_0001"))
        for key in ("label", "reviewer_id", "annotations", "round", "reviewer_confidence"):
            assert f'"{key}"' not in blob, f"round 2 saw a decision channel: {key}"
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ================================================= 11-12: immutability and adjudication
def test_11_original_annotations_are_immutable():
    root = tmproot()
    try:
        views = {"cp_0001": G.reviewer_view(packet())}
        s = G.AnnotationSession(root, G.ROUND_1, "REVIEWER_A", views, REVIEWERS)
        s.submit("cp_0001", "CONTACT", "t", "SHUTTLE_AND_RACKET_VISIBLE")
        path = s.close()
        doc = read(path)
        recorded = {f"{G.ROUND_1}/REVIEWER_A": doc["digest"]}
        assert G.verify_annotations_immutable(root, recorded)["immutable"] is True
        # tamper
        doc["annotations"][0]["label"] = "NO_CONTACT"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        v = G.verify_annotations_immutable(root, recorded)
        assert v["immutable"] is False and v["changed"], "a tampered label must be detected"
        # and writing over a completed round is refused outright
        s2 = G.AnnotationSession.__new__(G.AnnotationSession)
        s2.root, s2.round, s2.reviewer_id = root, G.ROUND_1, "REVIEWER_A"
        s2._submitted = []
        try:
            s2.close()
            raise AssertionError("overwriting a completed round must be refused")
        except G.GroundTruthError:
            pass
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_12_adjudication_provenance_is_mandatory_and_originals_survive():
    a = G.make_adjudication("cp_0001", "CONTACT", "UNCERTAIN", "UNCERTAIN",
                            "the shuttle leaves the frame before the contact instant",
                            "ADJUDICATOR")
    assert a["reviewer_a_label"] == "CONTACT" and a["reviewer_b_label"] == "UNCERTAIN"
    assert a["final_label"] == "UNCERTAIN" and a["version"] == G.ADJUDICATION_VERSION
    for kwargs in ({"final_label": "MAYBE"}, {"adjudication_reason": ""},
                   {"adjudicator_id": ""}):
        base = dict(packet_id="cp_0001", reviewer_a_label="CONTACT",
                    reviewer_b_label="UNCERTAIN", final_label="UNCERTAIN",
                    adjudication_reason="r", adjudicator_id="ADJ")
        base.update(kwargs)
        try:
            G.make_adjudication(**base)
        except G.GroundTruthError:
            continue
        raise AssertionError(f"adjudication with {kwargs} must be rejected")


def test_12b_only_disagreements_enter_adjudication():
    r1 = {"REVIEWER_A": {"reviewer_id": "REVIEWER_A", "annotations": [
        ann("cp_0001", "REVIEWER_A", "CONTACT"), ann("cp_0002", "REVIEWER_A", "CONTACT"),
        ann("cp_0003", "REVIEWER_A", "NO_CONTACT")]}}
    r2 = {"REVIEWER_B": {"reviewer_id": "REVIEWER_B", "annotations": [
        ann("cp_0001", "REVIEWER_B", "CONTACT"), ann("cp_0002", "REVIEWER_B", "UNCERTAIN")]}}
    q = G.adjudication_queue(r1, r2)
    ids = {r["packet_id"]: r["queue_reason"] for r in q["queue"]}
    assert "cp_0001" not in ids, "an agreed packet must not enter adjudication"
    assert ids["cp_0002"] == "REVIEWERS_DISAGREED"
    assert ids["cp_0003"] == "COVERED_BY_ONLY_ONE_REVIEWER"


# ============================================== 13-14: packet leakage detection
def test_13_packet_metadata_leakage_is_detected():
    p = packet()
    assert not G.find_leaks(p, "cp_0001"), "the baseline packet must be clean"
    for key, value in (("score", 0.9), ("status", "HIGH_EVIDENCE"),
                       ("predicted_label", "CONTACT"), ("candidate_rank", 3),
                       ("threshold", 0.586), ("sampling_stratum", "MODEL_POSITIVE"),
                       ("event_id", "ct_abc"), ("evidence", {"proximity": 1.0}),
                       ("contact_confidence", 0.7)):
        q = copy.deepcopy(p)
        q[key] = value
        leaks = G.find_leaks(q, "cp_0001")
        assert leaks, f"a reviewer-visible {key!r} must be detected as a leak"
        assert all(x.severity == "HIGH" for x in leaks)
    # nested leaks are found too
    q = copy.deepcopy(p)
    q["frames"][0]["model"] = {"score": 0.9}
    assert G.find_leaks(q, "cp_0001"), "a nested score must be detected"


def test_14_the_sanitised_reviewer_view_is_clean_and_the_original_survives():
    p = packet()
    p["evidence"] = {"proximity": 1.0}
    p["status"] = "HIGH_EVIDENCE"
    before = copy.deepcopy(p)
    view = G.reviewer_view(p)
    assert not G.find_leaks(view, "cp_0001"), G.find_leaks(view, "cp_0001")
    assert p == before, "sanitising must not modify the original packet"
    assert view["packet_id"] == p["packet_id"] and len(view["frames"]) == len(p["frames"])
    assert "status" not in view and "evidence" not in view
    assert set(view["labels_allowed"]) == set(G.LABELS)


# ========================================== 15-17: duplicates and event grouping
def test_15_exact_duplicate_detection():
    a = packet("cp_0001", "clipX", 100)
    b = copy.deepcopy(a)
    b["packet_id"] = "cp_0002"
    # identical content except the id: digests differ, so the CONTENT probe must catch it
    d = G.duplicate_audit({"cp_0001": a, "cp_0002": b})
    assert d["exact_duplicates"] == 0, "different ids are not byte-identical"
    top = d["content_overlap_pairs"]
    assert top >= 1 and d["high_overlap_pairs"], (
        "two packets over the same frames must be caught by the CONTENT probe even though "
        "their digests differ - which is exactly why a digest alone is insufficient")
    assert d["high_overlap_pairs"][0]["frame_jaccard"] == 1.0
    # a true byte-identical pair
    same = {"x": a, "y": copy.deepcopy(a)}
    assert G.duplicate_audit(same)["exact_duplicates"] == 1


def test_16_pixel_near_duplicate_detection_is_corroborating_only():
    import numpy as np
    a, b = packet("cp_0001", "clipX", 100), packet("cp_0002", "clipX", 400)
    sig = {"cp_0001": np.zeros((4, 8)), "cp_0002": np.zeros((4, 8)) + 0.001}
    d = G.duplicate_audit({"cp_0001": a, "cp_0002": b}, sig, near_duplicate_threshold=0.02)
    assert d["pixel_near_duplicate_pairs"] == 1
    assert d["pixel_near_duplicate_detail"][0]["centre_distance_frames"] == 300
    assert "CORROBORATING ONLY" in d["pixel_signal_role"], (
        "same-clip sheets share a static court, so pixel similarity must never be the primary "
        "grouping key")
    far = {"cp_0001": np.zeros((4, 8)), "cp_0002": np.ones((4, 8))}
    assert G.duplicate_audit({"cp_0001": a, "cp_0002": b}, far)[
        "pixel_near_duplicate_pairs"] == 0


def test_17_temporal_event_grouping_is_transitive_and_clip_scoped():
    packets = {
        "p1": packet("p1", "clipA", 100), "p2": packet("p2", "clipA", 106),
        "p3": packet("p3", "clipA", 112), "p4": packet("p4", "clipA", 200),
        "p5": packet("p5", "clipB", 100),
    }
    g = G.group_events(packets, 6)
    assert g["event_groups"] == 3, g["group_size_distribution"]
    by_event = {}
    for pid, ev in g["packet_to_event"].items():
        by_event.setdefault(ev, set()).add(pid)
    assert {"p1", "p2", "p3"} in by_event.values(), (
        "a chain of pairwise-close packets is ONE incident, transitively")
    assert {"p4"} in by_event.values()
    assert {"p5"} in by_event.values(), "a different clip cannot share an incident"


def test_17b_grouping_fails_closed_on_an_ambiguous_chain():
    packets = {f"p{i}": packet(f"p{i}", "clipA", 100 + i * 5) for i in range(10)}
    try:
        G.group_events(packets, 6, fail_closed=True)
    except G.GroundTruthError as exc:
        assert "AMBIGUOUS" in str(exc)
        loose = G.group_events(packets, 6, fail_closed=False)
        assert loose["ambiguous_groups"], "the ambiguity must still be reported"
        return
    raise AssertionError("a chain spanning more than twice the bound must fail closed")


def test_17c_grouping_refuses_an_unparseable_clip_or_frame():
    for broken in ({"clip": None}, {"centre_frame_index": None},
                   {"centre_frame_index": "100"}):
        p = packet()
        p.update(broken)
        try:
            G.group_events({"cp_0001": p}, 6)
        except G.GroundTruthError:
            continue
        raise AssertionError(f"grouping must refuse {broken}")


# ============================================ 18-20: splits and cross-split leakage
def test_18_cross_split_leakage_is_rejected():
    packets = {"p1": packet("p1", "clipA", 100), "p2": packet("p2", "clipA", 104),
               "p3": packet("p3", "clipB", 100)}
    p2e = G.group_events(packets, 6)["packet_to_event"]
    bad = {"development": ["p1"], "frozen_test": ["p2", "p3"]}
    leak = G.cross_split_leakage(bad, p2e, packets)
    assert leak["event_leakage"] >= 1 and leak["clip_leakage"] >= 1
    assert leak["leakage_free"] is False
    good = {"development": ["p1", "p2"], "frozen_test": ["p3"]}
    assert G.cross_split_leakage(good, p2e, packets)["leakage_free"] is True


def test_19_the_split_is_clip_disjoint_and_deterministic():
    packets = {}
    for c in ("clipA", "clipB", "clipC", "clipD"):
        for i in range(6):
            packets[f"{c}_{i}"] = packet(f"{c}_{i}", c, 100 + i * 40)
    p2e = G.group_events(packets, 6)["packet_to_event"]
    a = G.build_split(packets, p2e, seed=7)
    b = G.build_split(packets, p2e, seed=7)
    assert a["packet_ids"] == b["packet_ids"], "the split must reproduce from its seed"
    assert a["clip_disjoint"] is True
    assert not set(a["development"]["clips"]) & set(a["frozen_test"]["clips"])
    assert a["leakage"]["leakage_free"] is True
    c = G.build_split(packets, p2e, seed=99)
    assert isinstance(c["packet_ids"], dict)
    assert a["stratified"] is False, (
        "stratifying would break clip disjointness, which the brief forbids")


def test_20_frozen_feasibility_is_insufficient_without_labels():
    packets = {f"clipA_{i}": packet(f"clipA_{i}", "clipA", 100 + i * 40) for i in range(4)}
    packets.update({f"clipB_{i}": packet(f"clipB_{i}", "clipB", 100 + i * 40)
                    for i in range(4)})
    p2e = G.group_events(packets, 6)["packet_to_event"]
    s = G.build_split(packets, p2e, labels=None, seed=1)
    assert s["FROZEN_TEST_FEASIBILITY"] == "INSUFFICIENT"
    assert "ZERO ground-truth labels" in s["feasibility_reason"]
    # a tiny labelled set is still insufficient, and says why
    tiny = {p: "CONTACT" for p in list(packets)[:3]}
    s2 = G.build_split(packets, p2e, labels=tiny, seed=1)
    assert s2["FROZEN_TEST_FEASIBILITY"] == "INSUFFICIENT"


# ================================================ 21-26: the metric machinery
def test_21_event_level_precision_recall_is_correct():
    """Verified against a fixture whose answer is known by construction."""
    truth = [{"id": "t1", "clip": "A", "frame": 100},
             {"id": "t2", "clip": "A", "frame": 200},
             {"id": "t3", "clip": "B", "frame": 300}]
    pred = [{"id": "p1", "clip": "A", "frame": 101},     # TP for t1
            {"id": "p2", "clip": "A", "frame": 500},     # FP
            {"id": "p3", "clip": "B", "frame": 299}]     # TP for t3
    r = M.evaluate(pred, truth, timing_tolerance_frames=3)
    e = r["event_level"]
    assert (e["tp"], e["fp"], e["fn"]) == (2, 1, 1), e
    # Reported metrics are rounded to 4 decimals for the report; F1 is derived from the UNROUNDED
    # precision and recall, so rounding never compounds. Tolerance is one rounding unit.
    tol = 5e-5
    assert abs(e["precision"] - 2 / 3) < tol, e["precision"]
    assert abs(e["recall"] - 2 / 3) < tol, e["recall"]
    assert abs(e["f1"] - 2 / 3) < tol, e["f1"]
    assert r["CONTACT_PRECISION"] == e["precision"]


def test_21b_a_clip_mismatch_is_never_a_match():
    truth = [{"id": "t1", "clip": "A", "frame": 100}]
    pred = [{"id": "p1", "clip": "B", "frame": 100}]
    e = M.evaluate(pred, truth, 5)["event_level"]
    assert (e["tp"], e["fp"], e["fn"]) == (0, 1, 1)


def test_22_temporal_matching_takes_the_closest_pair_first():
    """
    Matching in event order would let an early prediction claim a distant truth and strand the
    nearby one, inventing a false positive and a false negative from one correct detection.
    """
    truth = [{"id": "t1", "clip": "A", "frame": 100}, {"id": "t2", "clip": "A", "frame": 104}]
    pred = [{"id": "p1", "clip": "A", "frame": 103}, {"id": "p2", "clip": "A", "frame": 100}]
    m = M.match_events(pred, truth, timing_tolerance_frames=4)
    pairs = {(r["prediction_id"], r["truth_id"]) for r in m["matched"]}
    assert pairs == {("p2", "t1"), ("p1", "t2")}, pairs
    assert not m["false_positives"] and not m["false_negatives"]
    assert M.match_events(pred, truth, 4)["matched"] == m["matched"], "must be deterministic"


def test_23_duplicate_predictions_are_accounted_separately():
    truth = [{"id": "t1", "clip": "A", "frame": 100}]
    pred = [{"id": "p1", "clip": "A", "frame": 100}, {"id": "p2", "clip": "A", "frame": 101}]
    r = M.evaluate(pred, truth, 3)
    assert r["event_level"]["tp"] == 1 and r["event_level"]["fp"] == 1
    assert r["duplicate_detections"] == 1, (
        "'two detections of one contact' and 'one detection of a contact that is not there' "
        "are different failures and must be counted separately")
    assert r["false_positive_detail"][0]["is_duplicate_of_a_matched_truth"] is True


def test_24_merged_and_split_events_are_accounted():
    # one prediction covering two truths -> MERGED
    truth = [{"id": "t1", "clip": "A", "frame": 100}, {"id": "t2", "clip": "A", "frame": 104}]
    pred = [{"id": "p1", "clip": "A", "frame": 102}]
    ms = M.merge_split_accounting(pred, truth, 3)
    assert ms["merged_count"] == 1 and ms["split_count"] == 0
    assert set(ms["merged_events"][0]["truth_ids"]) == {"t1", "t2"}
    # two predictions on one truth -> SPLIT
    truth2 = [{"id": "t1", "clip": "A", "frame": 100}]
    pred2 = [{"id": "p1", "clip": "A", "frame": 98}, {"id": "p2", "clip": "A", "frame": 102}]
    ms2 = M.merge_split_accounting(pred2, truth2, 3)
    assert ms2["split_count"] == 1 and ms2["merged_count"] == 0
    assert set(ms2["split_events"][0]["prediction_ids"]) == {"p1", "p2"}


def test_25_timing_accuracy_is_measured_only_over_matched_pairs():
    truth = [{"id": "t1", "clip": "A", "frame": 100}, {"id": "t2", "clip": "A", "frame": 200}]
    pred = [{"id": "p1", "clip": "A", "frame": 102}, {"id": "p2", "clip": "A", "frame": 199}]
    t = M.evaluate(pred, truth, 5)["timing"]
    assert t["n"] == 2 and t["status"] == "MEASURED"
    assert t["median_abs_frame_error"] in (1, 2)
    assert t["max_abs_frame_error"] == 2
    assert abs(t["mean_signed_frame_error"] - 0.5) < 1e-9
    # no matches -> NOT_MEASURED, never a timing error of 0
    empty = M.timing_accuracy([])
    assert empty["status"] == M.NOT_MEASURED
    assert empty["median_abs_frame_error"] is None


def test_26_clip_bootstrap_resamples_clips_not_items():
    per_clip = {"A": {"tp": 8, "fp": 2, "fn": 1}, "B": {"tp": 1, "fp": 7, "fn": 4},
                "C": {"tp": 5, "fp": 1, "fn": 2}}
    ci = M.clip_bootstrap_ci(per_clip, "precision", iterations=2000, seed=1)
    assert ci is not None
    assert ci["resampling_unit"] == "CLIP" and ci["clips"] == 3
    assert ci["ci_lower"] <= ci["point_estimate"] <= ci["ci_upper"]
    assert ci["interval_width"] > 0.05, (
        "three heterogeneous clips must yield a wide interval; a narrow one would mean the "
        "resampling unit was wrong")
    assert M.clip_bootstrap_ci(per_clip, "precision", 2000, 1) == ci, "must be deterministic"
    # a single clip cannot support an interval
    assert M.clip_bootstrap_ci({"A": {"tp": 5, "fp": 1, "fn": 1}}, "precision") is None


def test_26b_undefined_metrics_are_null_not_zero():
    z = M.prf(0, 0, 0)
    assert z["precision"] is None and z["recall"] is None and z["f1"] is None
    assert z["precision_undefined_reason"] and z["recall_undefined_reason"]
    only_fn = M.prf(0, 0, 5)
    assert only_fn["precision"] is None, "no predictions is NOT a precision of 0"
    assert only_fn["recall"] == 0.0, "5 missed contacts IS a recall of 0"


def test_26c_an_empty_ground_truth_yields_not_measured():
    r = M.evaluate([{"id": "p1", "clip": "A", "frame": 10}], [], 3)
    assert r["status"] == M.NOT_MEASURED
    for k in ("CONTACT_PRECISION", "CONTACT_RECALL", "CONTACT_F1", "TIMING_ACCURACY"):
        assert r[k] == M.NOT_MEASURED, f"{k} must be NOT_MEASURED, not 0"
    assert r["predicted_events"] == 1
    assert "is not accuracy" in r["note"]


def test_26d_uncertain_ground_truth_is_excluded_and_reported():
    truth = [{"id": "t1", "clip": "A", "frame": 100}]
    unc = [{"id": "u1", "clip": "A", "frame": 300}]
    pred = [{"id": "p1", "clip": "A", "frame": 100}, {"id": "p2", "clip": "A", "frame": 301}]
    r = M.evaluate(pred, truth, 3, uncertain_truths=unc)
    assert r["event_level"]["tp"] == 1
    assert r["event_level"]["fp"] == 1, "the prediction on UNCERTAIN is still not a TP"
    assert r["ambiguity"]["predictions_landing_on_uncertain_truth"] == 1
    assert r["ambiguity"]["ground_truth_uncertain"] == 1
    assert "penalise the model for unclear footage" in \
        r["ambiguity"]["uncertain_exclusion_note"]


def test_26e_boundary_accuracy_is_not_measured_without_a_truth_extent():
    truth = [{"id": "t1", "clip": "A", "frame": 100}]
    pred = [{"id": "p1", "clip": "A", "frame": 100, "start_frame": 98, "end_frame": 103}]
    b = M.evaluate(pred, truth, 3)["boundary"]
    assert b["status"] == M.NOT_MEASURED
    assert "packet generator" in b["reason"]


def test_26f_agreement_statistics_are_correct_and_kappa_degeneracy_is_reported():
    a = ["CONTACT", "CONTACT", "NO_CONTACT", "UNCERTAIN"]
    b = ["CONTACT", "NO_CONTACT", "NO_CONTACT", "UNCERTAIN"]
    blk = G._agreement_block(a, b, ["p1", "p2", "p3", "p4"])
    assert blk["exact_agreement"] == 3 and blk["n_items"] == 4
    assert blk["disagreement_items"] == ["p2"]
    assert blk["cohens_kappa"] is not None
    assert blk["exact_agreement_wilson_95ci"][0] < 0.75 < blk["exact_agreement_wilson_95ci"][1]
    assert blk["sample_size_caveat"], "n=4 must carry a sample-size caveat"
    # both raters used one category -> kappa undefined, NOT 0 or 1
    deg = G._agreement_block(["CONTACT"] * 5, ["CONTACT"] * 5, list("abcde"))
    assert deg["exact_agreement_rate"] == 1.0
    assert deg["cohens_kappa"] is None and deg["cohens_kappa_undefined_reason"]


def test_26g_agreement_is_not_measured_without_two_reviewers():
    out = G.agreement({}, {})
    assert out["MULTI_REVIEWER_AGREEMENT"] == "NOT_MEASURED"
    assert out["packet_level"] is None and out["event_level"] is None
    one = {"REVIEWER_A": {"reviewer_id": "REVIEWER_A",
                          "annotations": [ann("cp_0001", "REVIEWER_A", "CONTACT")]}}
    assert G.agreement(one, {})["MULTI_REVIEWER_AGREEMENT"] == "NOT_MEASURED"
    # and one reviewer cannot be their own second opinion
    assert G.agreement(one, one)["MULTI_REVIEWER_AGREEMENT"] == "NOT_MEASURED"


def test_26h_event_level_agreement_collapses_correlated_packets():
    """Two packets of one event that a reviewer labels the same way are ONE opinion."""
    r1 = {"A": {"reviewer_id": "A", "annotations": [
        ann("p1", "REVIEWER_A", "CONTACT"), ann("p2", "REVIEWER_A", "CONTACT"),
        ann("p3", "REVIEWER_A", "NO_CONTACT")]}}
    r2 = {"B": {"reviewer_id": "B", "annotations": [
        ann("p1", "REVIEWER_B", "CONTACT"), ann("p2", "REVIEWER_B", "CONTACT"),
        ann("p3", "REVIEWER_B", "CONTACT")]}}
    p2e = {"p1": "e1", "p2": "e1", "p3": "e2"}
    out = G.agreement(r1, r2, p2e)
    assert out["packet_level"]["n_items"] == 3
    assert out["event_level"]["n_items"] == 2, (
        "two packets of one event must count once")
    assert out["event_level"]["exact_agreement"] == 1


# ================================== 27-30: artefacts, safety, determinism, hygiene
def test_27_the_real_packet_corpus_is_leak_free_after_sanitisation():
    man = read(MANIFEST)
    if man is None:
        return
    assert man["leak_count"] == 0, man["leaks"][:3]
    assert man["originals_modified"] is False
    assert man["sanitised_reviewer_packets_written"] == man["packets"]
    assert man["duplicate_packet_ids"] == []
    assert man["exact_duplicate_content_digests"] == []
    for r in man["packet_rows"]:
        assert r["content_digest"] and r["reviewer_view_digest"]
        assert r["label_present"] is False, "no packet may ship pre-labelled"
    probe = man["stratum_asymmetry_probe"]
    for k, v in probe.items():
        if isinstance(v, dict) and "separates" in v:
            assert v["separates"] is False, (
                f"{k} separates the sampling strata perfectly - a reviewer noticing it would "
                f"be reading the model, not the footage")


def test_28_packets_are_not_independent_samples():
    """THE CENTRAL FINDING, pinned so it cannot be quietly forgotten."""
    g = read(GROUPS)
    if g is None:
        return
    grouping = g["grouping"]
    assert grouping["packets"] > grouping["event_groups"], (
        "the corpus must be reported at event level; if these were ever equal the finding "
        "would need re-checking, not deleting")
    f = g["FINDING_effective_sample_size"]
    assert f["severity"] == "HIGH"
    assert f["over_count_if_packets_treated_as_independent"] == (
        grouping["packets"] - grouping["event_groups"])
    assert g["mixed_stratum_group_count"] > 0, (
        "mixed-stratum groups are the same incident as both a model hit and a model miss")
    assert grouping["ambiguous_groups"] == [], "grouping must not be ambiguous"


def test_29_the_frozen_evaluation_refuses_without_labels():
    fz = read(FROZEN)
    if fz is None:
        return
    assert fz["FROZEN_EVALUATION"] == "REFUSED_NOT_OPENED"
    assert fz["access_count"] == 0, "the frozen access budget must remain intact"
    assert fz["refusal_reasons"], "a refusal must name its reasons"
    for k in ("CONTACT_PRECISION", "CONTACT_RECALL", "CONTACT_F1", "TIMING_ACCURACY"):
        assert fz[k] == M.NOT_MEASURED, f"{k} must be NOT_MEASURED, not 0"


def test_29b_the_decision_lock_precedes_frozen_access_and_pins_the_inputs():
    lock = read(LOCK)
    if lock is None:
        return
    assert lock["locked"] is True
    assert lock["locked_before_frozen_test_access"] is True
    assert lock["frozen_test_never_used_for_selection"] is True
    assert lock["these_values_are_NOT_in_the_production_config"] is True
    assert lock["contact_precision"] == M.NOT_MEASURED
    # the lock pins the split and the labels, so a post-lock change is detectable
    assert "split_manifest_digest" in lock and "label_store_digest" in lock
    ac = lock["acceptance_criteria"]
    assert ac["source"].startswith("PROPOSED")
    assert "must NOT produce READY_FOR_PRODUCTION" in ac["hard_rule"]
    assert ac["event_level_precision"]["must_hold_for"].startswith("the LOWER bound")


def test_29c_the_selection_stage_declared_its_search_space_before_running():
    sel = read(os.path.join(ROOT, "CONTACT_EVALUATION_SELECTION.json"))
    if sel is None:
        return
    assert sel["declared_before_execution"] is True
    assert sel["search_space"] and sel["search_space_size"] <= 24, (
        "a small, declared search space - not hundreds of configurations searched until one "
        "looked good")
    assert sel["frozen_test_opened_during_selection"] is False
    assert sel["SELECTION"] == "NOT_PERFORMED"
    assert sel["evaluated_configurations"] == []


def test_30_no_nan_or_infinity_in_any_report_and_no_unmeasured_zero():
    def walk(node, trail):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{trail}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{trail}[{i}]")
        elif isinstance(node, float):
            assert math.isfinite(node), f"non-finite value at {trail}: {node}"
    for path in (MANIFEST, GROUPS, SPLIT, AGREE, ADJ, LOCK, FROZEN, FINAL,
                 os.path.join(ROOT, "CONTACT_EVALUATION_SELECTION.json")):
        d = read(path)
        if d is not None:
            walk(d, os.path.basename(path))
    final = read(FINAL)
    if final is not None:
        for k in ("CONTACT_PRECISION", "CONTACT_RECALL", "CONTACT_F1", "TIMING_ACCURACY",
                  "BOUNDARY_ACCURACY"):
            assert final[k] == M.NOT_MEASURED, (
                f"{k} is {final[k]!r}; an unmeasured metric must never be presented as a "
                f"number")
        assert final["PRODUCTION_DECISION"] == "DO_NOT_SHIP_ENABLED"
        assert final["MULTI_REVIEWER_AGREEMENT"] == M.NOT_MEASURED
        assert final["frozen_test_access_count"] == 0


def test_30b_production_configuration_is_untouched():
    with open(CFG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg["shuttle"]["threshold"] == 0.55, "the shuttle threshold must not move"
    assert cfg["racket"]["threshold"] == 0.45
    assert cfg["racket"]["enabled"] is True
    assert cfg["pose"]["enabled"] is True and cfg["pose"]["quality_gate"]["enabled"] is True
    assert cfg["players"]["enable_recovery"] is True
    assert cfg["identity"]["enabled"] is True
    for layer in ("shuttle_temporal_filter", "shuttle_validity", "racket_association",
                  "player_racket_shuttle_association", "contact_detection",
                  "contact_event_segmentation"):
        assert cfg[layer]["enabled"] is False, f"{layer} must remain disabled"
    # and no evaluation parameter leaked into the production config
    assert "timing_tolerance_frames" not in json.dumps(cfg)
    assert "min_support_count" not in json.dumps(
        cfg["contact_event_segmentation"]["support"]) or \
        cfg["contact_event_segmentation"]["support"]["min_support_count"] is None


def test_30c_no_reviewer_is_registered_and_that_is_declared():
    reg = read(REGISTRY)
    if reg is None:
        return
    assert reg["reviewers"] == {}, (
        "a registered reviewer asserts a real independent human is available. None is, so "
        "none may be registered - and an automated process must not become a reviewer.")
    assert "NOT_MEASURED" in reg["consequence"]
    assert reg["how_to_add_a_reviewer"]["rules"]


def test_30d_the_workflow_is_deterministic():
    packets = {}
    for c in ("clipA", "clipB", "clipC"):
        for i in range(5):
            packets[f"{c}_{i}"] = packet(f"{c}_{i}", c, 100 + i * 30)
    g1 = G.group_events(packets, 6)
    g2 = G.group_events(packets, 6)
    assert (json.dumps(g1, sort_keys=True, default=str)
            == json.dumps(g2, sort_keys=True, default=str))
    s1 = G.build_split(packets, g1["packet_to_event"], seed=5)
    s2 = G.build_split(packets, g2["packet_to_event"], seed=5)
    assert json.dumps(s1, sort_keys=True) == json.dumps(s2, sort_keys=True)


def test_30e_digests_are_content_stable_not_format_stable():
    a = {"x": 1, "y": [1, 2]}
    b = {"y": [1, 2], "x": 1}
    assert G.canonical_digest(a) == G.canonical_digest(b), (
        "the digest must be independent of key order, or immutability is unverifiable after a "
        "reformat")
    assert G.canonical_digest(a) != G.canonical_digest({"x": 1, "y": [2, 1]})


if __name__ == "__main__":
    main(dict(globals()), "test_contact_ground_truth")
