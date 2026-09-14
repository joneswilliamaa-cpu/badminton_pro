"""
Tests for the ATTRIBUTION GROUND TRUTH corpus, blind review, agreement, adjudication,
leakage audit, splits, frozen ledger, promotion policy and event-level metrics.

ADDITIVE ONLY. Nothing here weakens an existing assertion, and nothing here enables a
production layer. Several tests exist specifically to prove that the second point holds.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_ground_truth as G                      # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_ground_truth")


# ======================================================================== helpers
def _row(clip="c1", frame=0, tid=1, status="ATTRIBUTED", racket=0, gap=0.1, ce=None):
    return {"clip_id": clip, "frame_index": frame, "player_track_id": tid,
            "status": status, "racket_index": racket, "gap_norm": gap,
            "contact_event_id": ce}


def _registry(kinds=("HUMAN", "HUMAN")):
    reg = G.ReviewerRegistry()
    for i, kind in enumerate(kinds, 1):
        reg.register(f"rev_{i}", kind, "2026-08-27T00:00:00+00:00")
    return reg


def _ann(eid, rev="rev_1", **kw):
    base = dict(event_id=eid, reviewer_id=rev, review_timestamp="2026-08-27T01:00:00+00:00",
                contact_truth="NO_CONTACT", racket_truth="RACKET_ID", racket_number=1,
                player_truth="PLAYER_TRACK_OR_LOCAL_ID", player_letter="A",
                player_racket_truth="ASSOCIATED", optional_reason="clear grip")
    base.update(kw)
    return G.make_annotation(**base)


EID = "ai_c1_001_000000"


# ======================================================================== 1. grouping
def test_01_incident_ids_are_deterministic_and_well_formed():
    rows = [_row(frame=f) for f in range(0, 5)]
    a = G.group_incidents(rows, 5, 30, 6)
    b = G.group_incidents(list(reversed(rows)), 5, 30, 6)
    assert [i.event_id for i in a] == [i.event_id for i in b]
    assert all(G.valid_event_id(i.event_id) for i in a)


def test_02_duplicate_physical_event_is_impossible_one_bucket_one_incident():
    # 40 consecutive frames of one track at spacing 30 -> exactly two buckets, never more.
    rows = [_row(frame=f) for f in range(0, 40)]
    inc = G.group_incidents(rows, 5, 30, 6)
    assert len(inc) == 2
    assert len({i.event_id for i in inc}) == 2


def test_03_cross_stratum_duplicate_cannot_be_constructed():
    # One moment carrying four different model statuses across its frames still yields ONE
    # incident with ONE stratum: strata are assigned to incidents, never to frames.
    rows = [_row(frame=f, status=s) for f, s in
            enumerate(("ATTRIBUTED", "AMBIGUOUS", "REJECTED", "UNAVAILABLE"))]
    inc = G.group_incidents(rows, 5, 30, 6)
    assert len(inc) == 1
    assert inc[0].sampling_stratum in G.STRATA
    assert G.assert_one_incident_one_group(inc)["ok"]


def test_04_two_tracks_at_one_moment_are_two_incidents_not_a_duplicate():
    rows = [_row(frame=0, tid=1), _row(frame=0, tid=2)]
    inc = G.group_incidents(rows, 5, 30, 6)
    assert len(inc) == 2
    assert {i.player_track_id for i in inc} == {1, 2}
    assert G.assert_one_incident_one_group(inc)["ok"]


def test_05_spacing_is_global_not_per_stratum():
    # Positives and negatives of one track inside one spacing window collapse together.
    rows = ([_row(frame=f, status="ATTRIBUTED") for f in range(0, 10)]
            + [_row(frame=f, status="UNAVAILABLE") for f in range(10, 20)])
    inc = G.group_incidents(rows, 5, 30, 6)
    assert len(inc) == 1, "independent per-stratum thinning would have produced two"


def test_06_peak_is_the_geometric_minimum_not_the_model_status():
    rows = [_row(frame=0, gap=0.9, status="ATTRIBUTED"),
            _row(frame=3, gap=0.1, status="UNAVAILABLE"),
            _row(frame=6, gap=0.5, status="ATTRIBUTED")]
    inc = G.group_incidents(rows, 5, 30, 6)[0]
    assert inc.peak_frame == 3


def test_07_peak_ties_break_on_the_lowest_frame_index():
    rows = [_row(frame=7, gap=0.25), _row(frame=2, gap=0.25)]
    assert G.group_incidents(rows, 5, 30, 6)[0].peak_frame == 2


def test_08_window_never_spans_a_dropout_longer_than_the_gap_bound():
    rows = [_row(frame=0, gap=0.1), _row(frame=20, gap=0.9)]
    inc = G.group_incidents(rows, 5, 30, 6)[0]
    assert inc.temporal_start == inc.temporal_end == 0


def test_09_grouping_assertions_catch_a_hand_built_violation():
    good = G.group_incidents([_row(frame=0)], 5, 30, 6)[0]
    bad = G.Incident(**{**good.to_dict(), "status_counts": (), "contact_event_ids": (),
                        "peak_frame": 99})
    report = G.assert_one_incident_one_group([good, bad])
    assert not report["ok"] and any("peak outside" in p for p in report["problems"])


def test_10_malformed_event_id_is_rejected():
    assert not G.valid_event_id("nonsense")
    assert not G.valid_event_id("ai_c1_1_0")
    assert G.valid_event_id(EID)


# ======================================================================== 2. blindness
def test_11_reviewer_view_is_whitelisted():
    packet = {"packet_id": "p", "event_id": EID, "clip_id": "c1", "peak_frame": 1,
              "attribution_status": "ATTRIBUTED", "association_score": 0.99,
              "sampling_stratum": G.S_ATTRIBUTED, "player_track_id": 7}
    view = G.reviewer_view(packet)
    assert set(view) <= set(G.REVIEWER_PACKET_FIELDS)
    for banned in ("attribution_status", "association_score", "sampling_stratum",
                   "player_track_id"):
        assert banned not in view


def test_12_forbidden_key_anywhere_in_the_tree_is_found():
    leaks = G.find_leaks({"a": {"b": [{"association_score": 1.0}]}}, "p")
    assert leaks and leaks[0].kind == "FORBIDDEN_KEY"


def test_13_forbidden_value_in_prose_is_found():
    leaks = G.find_leaks({"note": "the model said ATTRIBUTED"}, "p")
    assert leaks and leaks[0].detail == "ATTRIBUTED"


def test_14_the_reviewers_own_vocabulary_survives_the_scan():
    # THE SELF-REFERENCE TRAP: a packet must print the answer choices, and four of them
    # are also model statuses. Banning the token would reject the form it protects.
    text = " / ".join(sorted({v for f in G.REVIEWER_TRUTH_FIELDS
                              for v in G.TRUTH_VOCABULARY[f]}))
    assert G.find_leaks({"questions": [text]}, "p") == []


def test_15_assert_blind_raises_rather_than_warning():
    try:
        G.assert_blind({"score": 1.0}, "p")
    except G.GroundTruthError:
        return
    raise AssertionError("a leaking packet must raise")


# ======================================================================== 3. reviewers
def test_16_unregistered_reviewer_is_rejected():
    reg = _registry()
    try:
        G.validate_annotation(_ann(EID, rev="ghost"), {EID}, reg, set())
    except G.GroundTruthError as e:
        assert "not registered" in str(e)
        return
    raise AssertionError("unregistered reviewer accepted")


def test_17_duplicate_submission_is_rejected():
    store = G.AnnotationStore()
    reg = _registry()
    store.add(_ann(EID), {EID}, reg)
    try:
        store.add(_ann(EID), {EID}, reg)
    except G.GroundTruthError as e:
        assert "already annotated" in str(e)
        return
    raise AssertionError("duplicate annotation accepted")


def test_18_invalid_label_is_rejected():
    try:
        G.validate_annotation(_ann(EID, contact_truth="MAYBE"), {EID}, _registry(), set())
    except G.GroundTruthError:
        return
    raise AssertionError("invalid label accepted")


def test_19_derived_field_may_not_be_submitted_by_a_reviewer():
    ann = _ann(EID)
    ann["contact_attribution_truth"] = "CORRECT_PLAYER"
    try:
        G.validate_annotation(ann, {EID}, _registry(), set())
    except G.GroundTruthError as e:
        assert "DERIVED" in str(e) or "derived" in str(e)
        return
    raise AssertionError("a reviewer entered a prediction-relative label")


def test_20_annotation_after_the_frozen_lock_is_rejected():
    try:
        G.validate_annotation(_ann(EID), {EID}, _registry(), set(),
                              frozen_locked_events={EID})
    except G.GroundTruthError as e:
        assert "locked frozen split" in str(e)
        return
    raise AssertionError("post-lock annotation accepted")


def test_21_identified_class_must_carry_its_identity():
    try:
        G.validate_annotation(_ann(EID, player_letter=None), {EID}, _registry(), set())
    except G.GroundTruthError as e:
        assert "player_letter" in str(e)
        return
    raise AssertionError("a named player with no name was accepted")


def test_22_a_letter_not_shown_in_the_packet_is_rejected():
    try:
        G.validate_annotation(_ann(EID, player_letter="Z"), {EID}, _registry(), set(),
                              packet_letters={EID: ["A", "B"]})
    except G.GroundTruthError as e:
        assert "not shown" in str(e)
        return
    raise AssertionError("a letter absent from the packet was accepted")


def test_23_an_unexplained_abstention_is_rejected():
    try:
        G.validate_annotation(
            _ann(EID, player_truth="AMBIGUOUS", player_letter=None, optional_reason=""),
            {EID}, _registry(), set())
    except G.GroundTruthError as e:
        assert "must say why" in str(e)
        return
    raise AssertionError("an unexplained abstention was accepted")


def test_24_reviewer_prose_that_leaks_a_prediction_is_rejected():
    try:
        G.validate_annotation(_ann(EID, optional_reason="the model said ATTRIBUTED"),
                              {EID}, _registry(), set())
    except G.GroundTruthError as e:
        assert "leaks" in str(e)
        return
    raise AssertionError("leaking prose accepted")


def test_25_annotations_are_append_only_and_digest_stable():
    store = G.AnnotationStore()
    reg = _registry()
    store.add(_ann(EID), {EID}, reg)
    d = store.digest()
    store.rows()[0]["player_truth"] = "AMBIGUOUS"        # mutating the COPY changes nothing
    assert store.digest() == d
    assert G.verify_annotations_immutable(store, d)["immutable"]


# ======================================================================== 4. agreement
def test_26_agreement_is_not_measured_below_two_human_reviewers():
    store = G.AnnotationStore()
    reg = _registry(("MODEL_ASSISTED",))
    reg2 = G.ReviewerRegistry()
    reg2.register("rev_1", "MODEL_ASSISTED", "t")
    store.add(_ann(EID), {EID}, reg2)
    doc = G.agreement(store, reg2)
    assert doc["INTER_REVIEWER_AGREEMENT"] == G.NOT_MEASURED
    assert doc["per_dimension"] is None
    assert reg.independent_human_reviewers() == 0


def test_27_a_model_assisted_reviewer_never_counts_toward_agreement():
    reg = G.ReviewerRegistry()
    reg.register("pass_a", "MODEL_ASSISTED", "t")
    reg.register("pass_b", "MODEL_ASSISTED", "t")
    assert reg.independent_human_reviewers() == 0
    assert not reg.agreement_measurable()


def test_28_agreement_is_reported_per_dimension_never_collapsed():
    reg = _registry()
    store = G.AnnotationStore()
    store.add(_ann(EID, rev="rev_1"), {EID}, reg)
    store.add(_ann(EID, rev="rev_2", racket_truth="NO_RACKET", racket_number=None),
              {EID}, reg)
    doc = G.agreement(store, reg)
    assert doc["INTER_REVIEWER_AGREEMENT"] == "MEASURED"
    assert set(doc["per_dimension"]) == set(G.REVIEWER_TRUTH_FIELDS)
    assert doc["per_dimension"]["racket_truth"]["raw_agreement"] == 0.0
    assert doc["per_dimension"]["player_truth"]["raw_agreement"] == 1.0


def test_29_kappa_is_none_when_it_is_undefined():
    assert G.cohens_kappa(["A", "A"], ["A", "A"], ["A", "B"]) is None


def test_30_self_consistency_is_named_separately_from_agreement():
    reg = _registry(("MODEL_ASSISTED", "MODEL_ASSISTED"))
    store = G.AnnotationStore()
    store.add(_ann(EID, rev="rev_1"), {EID}, reg)
    store.add(_ann(EID, rev="rev_2"), {EID}, reg)
    assert G.agreement(store, reg)["INTER_REVIEWER_AGREEMENT"] == G.NOT_MEASURED
    sc = G.self_consistency(store, "rev_1", "rev_2")
    assert sc["SELF_CONSISTENCY"] == "MEASURED"
    assert "not" in sc["what_this_is_not"].lower()


# ======================================================================== 5. adjudication
def test_31_unresolved_disagreement_never_becomes_a_label():
    adj = G.make_adjudication(EID, G.UNRESOLVED, "adj", "t", "reviewers disagree")
    assert adj["resolved"] == {}
    assert adj["outcome"] not in G.SETTLED_OUTCOMES
    assert G.settled_labels(G.AnnotationStore(), [adj]) == {}


def test_32_an_unsettled_outcome_carrying_labels_is_rejected():
    try:
        G.make_adjudication(EID, G.UNRESOLVED, "adj", "t", "why",
                            resolved={"player_truth": "AMBIGUOUS"})
    except G.GroundTruthError as e:
        assert "not a settled label" in str(e)
        return
    raise AssertionError("an unresolved event was given labels")


def test_33_adjudication_without_a_reason_is_rejected():
    try:
        G.make_adjudication(EID, G.UNRESOLVED, "adj", "t", "   ")
    except G.GroundTruthError:
        return
    raise AssertionError("reasonless adjudication accepted")


def test_34_adjudication_preserves_the_original_disagreement():
    labels = {"rev_1": {"player_truth": "PLAYER_TRACK_OR_LOCAL_ID"},
              "rev_2": {"player_truth": "AMBIGUOUS"}}
    adj = G.make_adjudication(EID, G.UNRESOLVED, "adj", "t", "disagreement",
                              reviewer_labels=labels)
    assert adj["reviewer_labels"] == labels
    assert adj["raw_annotations_unmodified"] is True


def test_35_the_derived_field_cannot_be_adjudicated_directly():
    try:
        G.make_adjudication(EID, G.ADJUDICATED, "adj", "t", "why",
                            resolved={"contact_attribution_truth": "CORRECT_PLAYER"})
    except G.GroundTruthError as e:
        assert "derived" in str(e)
        return
    raise AssertionError("a derived field was adjudicated")


def test_36_derived_contact_attribution_needs_both_sides():
    v, _ = G.derive_contact_attribution_truth(
        {"contact_truth": "CONTACT", "contact_player_letter": "A"}, "A", "ATTRIBUTED")
    assert v == "CORRECT_PLAYER"
    v, _ = G.derive_contact_attribution_truth(
        {"contact_truth": "CONTACT", "contact_player_letter": "A"}, "B", "ATTRIBUTED")
    assert v == "WRONG_PLAYER"
    v, _ = G.derive_contact_attribution_truth({"contact_truth": "NO_CONTACT"}, None, None)
    assert v == "NO_ATTRIBUTABLE_PLAYER"
    v, _ = G.derive_contact_attribution_truth({"contact_truth": "AMBIGUOUS"}, "A",
                                              "ATTRIBUTED")
    assert v == "AMBIGUOUS"


# ======================================================================== 6. leakage
def _packet(eid, clip="c1", tid=1, start=0, end=6, peak=3, stratum=G.S_ATTRIBUTED, rk=1):
    return {"event_id": eid, "clip_id": clip, "player_track_id": tid,
            "temporal_start": start, "temporal_end": end, "peak_frame": peak,
            "sampling_stratum": stratum, "subject_racket_number": rk}


def test_37_byte_identical_export_of_one_incident_is_critical():
    with tempfile.TemporaryDirectory() as d:
        a = os.path.join(d, "a.jpg")
        b = os.path.join(d, "b.jpg")
        for p in (a, b):
            with open(p, "wb") as f:
                f.write(b"same-bytes")
        packets = [_packet("ai_c1_001_000000"), _packet("ai_c1_002_000000", tid=2)]
        packets[1]["subject_racket_number"] = 1
        packets[1]["peak_frame"] = 3
        audit = G.duplicate_audit(packets, {"ai_c1_001_000000": [a],
                                            "ai_c1_002_000000": [b]})
        kinds = {f["type"] for f in audit["findings"]}
        assert G.LEAK_BYTE_IDENTICAL in kinds
        assert any(f["severity"] == G.SEV_CRITICAL for f in audit["findings"])


def test_38_same_frame_different_subject_is_informational_not_a_duplicate():
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, "a.jpg"), os.path.join(d, "b.jpg")
        for p in (a, b):
            with open(p, "wb") as f:
                f.write(b"same-bytes")
        packets = [_packet("ai_c1_001_000000", rk=1), _packet("ai_c1_002_000000", tid=2,
                                                              rk=2)]
        audit = G.duplicate_audit(packets, {"ai_c1_001_000000": [a],
                                            "ai_c1_002_000000": [b]})
        rows = [f for f in audit["findings"] if f["type"] == G.LEAK_SAME_SOURCE_FRAME]
        assert rows and rows[0]["severity"] == G.SEV_INFO


def test_39_filename_variants_normalise_to_one_stem():
    assert G.filename_stem("a/sheet-01 (copy).jpg") == G.filename_stem("b/sheet_01.JPG")
    assert G.filename_stem("x/Sheet01.jpeg") == G.filename_stem("y/sheet-01.png")


def test_40_overlapping_windows_of_one_track_are_critical():
    packets = [_packet("ai_c1_001_000000", start=0, end=10),
               _packet("ai_c1_001_000005", start=5, end=15)]
    audit = G.duplicate_audit(packets, {})
    rows = [f for f in audit["findings"] if f["type"] == G.LEAK_TEMPORAL_OVERLAP]
    assert rows and rows[0]["severity"] == G.SEV_CRITICAL


def test_41_overlapping_windows_of_two_tracks_are_informational():
    packets = [_packet("ai_c1_001_000000", tid=1, start=0, end=10),
               _packet("ai_c1_002_000005", tid=2, start=5, end=15)]
    rows = [f for f in G.duplicate_audit(packets, {})["findings"]
            if f["type"] == G.LEAK_TEMPORAL_OVERLAP]
    assert rows and rows[0]["severity"] == G.SEV_INFO


def test_42_clip_overlap_and_event_overlap_across_splits_are_critical():
    packets = [_packet("ai_c1_001_000000")]
    rows = G.cross_split_leakage({"DEV": ["ai_c1_001_000000"],
                                  "FROZEN": ["ai_c1_001_000000"]}, packets)
    kinds = {r["type"] for r in rows}
    assert G.LEAK_CLIP_OVERLAP in kinds and G.LEAK_EVENT_CROSSES_SPLIT in kinds
    assert all(r["severity"] == G.SEV_CRITICAL for r in rows)


def test_43_perceptual_hash_is_available_or_the_check_declares_itself_absent():
    # dhash needs cv2. If it is unavailable the audit must return None rather than a
    # silent pass: an unrun check that reports CLEAN is worse than no check.
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "not-an-image.jpg")
        with open(p, "wb") as f:
            f.write(b"nope")
        assert G.dhash_bits(p) is None


# ======================================================================== 7. provenance
def _nodes():
    return {
        "root": G.ParamNode("root", 1, G.DATA_CALIBRATED, "a.json", "grid",
                            ("clip_a",), (), ""),
        "child": G.ParamNode("child", 1, G.INHERITED_CALIBRATION, "b.yaml", "inherited",
                             (), ("root",), ""),
        "unused": G.ParamNode("unused", 0, G.NOT_IN_USE, "b.yaml", "none",
                              ("clip_z",), (), ""),
    }


def test_44_provenance_resolves_transitively_not_to_the_first_config_node():
    res = G.resolve_provenance(_nodes())
    assert res["nodes"]["child"]["resolved_source_clips"] == ["clip_a"]
    assert "child <- root" in res["nodes"]["child"]["resolution_chains"]


def test_45_a_parameter_that_reaches_no_decision_contaminates_nothing():
    res = G.resolve_provenance(_nodes())
    assert res["nodes"]["unused"]["contaminates_clips"] == []
    assert "clip_z" not in res["contaminated_clips"]


def test_46_a_provenance_cycle_raises():
    nodes = {"a": G.ParamNode("a", 1, G.DATA_CALIBRATED, None, "s", (), ("b",), ""),
             "b": G.ParamNode("b", 1, G.DATA_CALIBRATED, None, "s", (), ("a",), "")}
    try:
        G.resolve_provenance(nodes)
    except G.GroundTruthError as e:
        assert "cycle" in str(e)
        return
    raise AssertionError("a provenance cycle was resolved")


def test_47_clip_disjointness_alone_never_confers_frozen_eligibility():
    res = G.resolve_provenance(_nodes())
    cls = G.classify_clips({"clip_a": {"content_class": G.BADMINTON, "events": 5}}, res)
    row = cls["clips"]["clip_a"]
    assert G.CONTAMINATED_BY_SELECTION in row["selection_states"]
    assert row["frozen_eligible"] is False
    assert G.CLIP_DISJOINT not in row["selection_states"]


def test_48_validation_exposure_alone_blocks_eligibility():
    clean = G.resolve_provenance({})
    cls = G.classify_clips({"c": {"content_class": G.BADMINTON, "events": 9}}, clean,
                           validation_exposed={"c": "its per-clip performance is published"})
    assert cls["clips"]["c"]["frozen_eligible"] is False
    assert G.VALIDATION_EXPOSED in cls["clips"]["c"]["selection_states"]


def test_49_negative_control_never_counts_toward_badminton_diversity():
    clean = G.resolve_provenance({})
    cls = G.classify_clips({"ctrl": {"content_class": G.NEGATIVE_CONTROL, "events": 40}},
                           clean)
    assert cls["clips"]["ctrl"]["frozen_eligible"] is True
    assert cls["clips"]["ctrl"]["counts_toward_badminton_diversity"] is False
    assert cls["frozen_eligible_badminton_clips"] == []


# ======================================================================== 8. splits
def _inc(clip, tid, start):
    return G.group_incidents([_row(clip=clip, tid=tid, frame=start)], 5, 30, 6)[0]


def test_50_a_split_refuses_on_selection_contamination():
    res = G.resolve_provenance(_nodes())
    cls = G.classify_clips({"clip_a": {"content_class": G.BADMINTON, "events": 9}}, res)
    doc = G.build_split([_inc("clip_a", 1, 0)], cls)
    assert doc["SPLIT_STATUS"] == G.SPLIT_REFUSED_CONTAMINATION
    assert doc["frozen_clips"] == []
    assert doc["no_fake_manifest_written"] is True


def test_51_a_split_refuses_on_insufficient_badminton_diversity():
    clean = G.resolve_provenance({})
    cls = G.classify_clips({"only": {"content_class": G.BADMINTON, "events": 9},
                            "ctrl": {"content_class": G.NEGATIVE_CONTROL, "events": 9}},
                           clean)
    inc = [_inc("only", 1, 0), _inc("only", 2, 100), _inc("ctrl", 1, 0),
           _inc("ctrl", 2, 100)]
    doc = G.build_split(inc, cls, settled={"x": {}})
    assert doc["SPLIT_STATUS"] == G.SPLIT_REFUSED_DIVERSITY


def test_52_a_valid_split_is_reachable_when_the_evidence_exists():
    clean = G.resolve_provenance({})
    cls = G.classify_clips({f"c{i}": {"content_class": G.BADMINTON, "events": 9}
                            for i in range(2)}, clean)
    inc = [_inc("c0", 1, 0), _inc("c0", 2, 100), _inc("c1", 1, 0), _inc("c1", 2, 100)]
    doc = G.build_split(inc, cls, settled={"x": {}})
    assert doc["SPLIT_STATUS"] == G.SPLIT_VALID
    assert sorted(doc["frozen_clips"]) == ["c0", "c1"]


def test_53_a_near_empty_clip_does_not_satisfy_the_clip_minimum():
    clean = G.resolve_provenance({})
    cls = G.classify_clips({"a": {"content_class": G.BADMINTON, "events": 9},
                            "b": {"content_class": G.BADMINTON, "events": 1}}, clean)
    doc = G.build_split([_inc("a", 1, 0), _inc("a", 2, 100), _inc("b", 1, 0)], cls,
                        settled={"x": {}})
    assert doc["SPLIT_STATUS"] == G.SPLIT_REFUSED_DIVERSITY


# ======================================================================== 9. frozen budget
def test_54_frozen_ledger_starts_at_zero_and_refuses_a_second_look():
    with tempfile.TemporaryDirectory() as d:
        led = G.FrozenLedger(os.path.join(d, "a.json"), os.path.join(d, "b.json"))
        assert led.access_count() == 0
        led.open_once("e1", "t", "s", "l", "p")
        assert led.access_count() == 1
        try:
            led.open_once("e2", "t", "s", "l", "p")
        except G.FrozenBudgetError as e:
            assert "already been opened" in str(e)
            return
        raise AssertionError("the frozen test was opened twice")


def test_55_disagreeing_ledgers_are_an_integrity_failure_not_a_retry():
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, "a.json"), os.path.join(d, "b.json")
        led = G.FrozenLedger(a, b)
        led.open_once("e1", "t", "s", "l", "p")
        doc = G.read_json(b)
        doc["opened"] = 0
        G.write_json(b, doc)
        assert led.verify_integrity()["INTEGRITY"] == "FAIL"
        try:
            led.access_count()
        except G.FrozenBudgetError:
            return
        raise AssertionError("disagreeing ledgers were tolerated")


def test_56_a_refusal_is_recorded_and_spends_nothing():
    with tempfile.TemporaryDirectory() as d:
        led = G.FrozenLedger(os.path.join(d, "a.json"), os.path.join(d, "b.json"))
        led.record_refusal("e1", "t", ["policy locked"])
        assert led.access_count() == 0
        assert len(led.load()["refusals"]) == 1


def test_57_missing_gates_produce_refusal_not_a_look():
    rep = G.frozen_gate_report({g: True for g in G.FROZEN_GATES if g != "policy locked"})
    assert rep["FROZEN_EVALUATION"] == G.FROZEN_REFUSED
    assert rep["failed_gates"] == ["policy locked"]
    assert G.frozen_gate_report({g: True for g in G.FROZEN_GATES})[
        "FROZEN_EVALUATION"] == "MAY_OPEN"


# ======================================================================== 10. policy
def test_58_a_policy_with_null_thresholds_is_refused():
    doc = G.build_promotion_policy({}, None, None)
    assert doc["PROMOTION_POLICY"] == G.POLICY_REFUSED
    assert doc["locked_at"] is None
    assert set(doc["dimensions"]) == set(G.REQUIRED_POLICY_DIMENSIONS)
    assert all(r["threshold"] is None for r in doc["dimensions"].values())


def test_59_a_threshold_from_an_unapproved_origin_is_refused():
    dims = {d: {"threshold": 0.5, "origin": "GUESS"} for d in G.REQUIRED_POLICY_DIMENSIONS}
    assert G.build_promotion_policy(dims, "t", "me")["PROMOTION_POLICY"] == G.POLICY_REFUSED


def test_60_a_threshold_derived_from_its_own_measurement_is_refused():
    dims = {d: {"threshold": 0.5, "origin": "EXPLICIT_PRODUCT_OWNER_DECISION",
                "derived_from_measurement": True}
            for d in G.REQUIRED_POLICY_DIMENSIONS}
    doc = G.build_promotion_policy(dims, "t", "me")
    assert doc["PROMOTION_POLICY"] == G.POLICY_REFUSED
    assert any("derived from the measurement" in u for u in doc["unmet"])


def test_61_a_complete_approved_policy_locks():
    dims = {d: {"threshold": 0.5, "origin": "APPROVED_PRODUCT_REQUIREMENT"}
            for d in G.REQUIRED_POLICY_DIMENSIONS}
    doc = G.build_promotion_policy(dims, "2026-01-01", "owner")
    assert doc["PROMOTION_POLICY"] == G.POLICY_LOCKED and doc["approved_by"] == "owner"


# ======================================================================== 11. metrics
def _mrow(eid, clip, status, pl, truth_letter, pair, event_status=None, **kw):
    return {"event_id": eid, "clip_id": clip,
            "truth": {"player_racket_truth": pair, "player_letter": truth_letter,
                      "contact_truth": kw.get("contact_truth", "NO_CONTACT"),
                      "contact_attribution_truth": kw.get("cat")},
            "prediction": {"status": status, "player_letter": pl,
                           "event_status": event_status or status,
                           "one_to_one_violation": kw.get("o2o", 0),
                           "predicted_player_violation": kw.get("pred", 0),
                           "stale_attribution": kw.get("stale", 0)}}


def test_62_ambiguous_truth_leaves_both_numerator_and_denominator():
    rows = [_mrow("ai_c1_001_000000", "c1", "ATTRIBUTED", "A", "A", "ASSOCIATED"),
            _mrow("ai_c1_002_000000", "c1", "ATTRIBUTED", "A", None, "AMBIGUOUS")]
    m = G.attribution_metrics(rows, "DEV")["player_racket_association"]
    assert m["precision"]["denominator"] == 1 and m["precision"]["numerator"] == 1


def test_63_an_ambiguous_prediction_is_a_miss_for_recall_and_absent_from_precision():
    rows = [_mrow("ai_c1_001_000000", "c1", "AMBIGUOUS", None, "A", "ASSOCIATED")]
    m = G.attribution_metrics(rows, "DEV")["player_racket_association"]
    assert m["precision"]["denominator"] == 0
    assert m["recall"]["denominator"] == 1 and m["recall"]["numerator"] == 0


def test_64_a_wrong_player_is_not_a_false_association_and_vice_versa():
    rows = [_mrow("ai_c1_001_000000", "c1", "ATTRIBUTED", "B", "A", "ASSOCIATED"),
            _mrow("ai_c1_002_000000", "c1", "ATTRIBUTED", "A", None, "NOT_ASSOCIATED")]
    m = G.attribution_metrics(rows, "DEV")["player_racket_association"]
    assert m["wrong_association_rate"]["numerator"] == 1
    assert m["false_association_rate"]["numerator"] == 1
    assert m["precision"]["numerator"] == 0 and m["precision"]["denominator"] == 2


def test_65_duplicate_events_are_counted_once():
    row = _mrow("ai_c1_001_000000", "c1", "ATTRIBUTED", "A", "A", "ASSOCIATED")
    m = G.attribution_metrics([row, dict(row)], "DEV")
    assert m["duplicate_events_dropped"] == 1
    assert m["player_racket_association"]["n_events"] == 1
    assert m["violations"]["duplicate_attribution_violations"] == 1


def test_66_a_zero_denominator_is_not_measured_never_zero():
    rows = [_mrow("ai_c1_001_000000", "c1", "UNAVAILABLE", None, None, "NOT_ASSOCIATED")]
    c = G.attribution_metrics(rows, "DEV")["contact_event_attribution"]
    assert c["precision"]["value"] is None
    assert "NOT_MEASURED" in c["precision"]["NOT_MEASURED_reason"]


def test_67_every_accuracy_metric_declares_its_own_denominator_and_exclusions():
    rows = [_mrow("ai_c1_001_000000", "c1", "ATTRIBUTED", "A", "A", "ASSOCIATED")]
    m = G.attribution_metrics(rows, "DEV")["player_racket_association"]
    for key in ("precision", "recall", "wrong_association_rate", "false_association_rate"):
        for field in ("numerator", "denominator", "positive_class",
                      "handling_of_ambiguous_truth", "handling_of_ambiguous_prediction",
                      "handling_of_unavailable_prediction"):
            assert field in m[key], f"{key} is missing {field}"


def test_68_predicted_player_and_one_to_one_violations_are_counted():
    rows = [_mrow("ai_c1_001_000000", "c1", "ATTRIBUTED", "A", "A", "ASSOCIATED",
                  pred=1, o2o=1, stale=1)]
    v = G.attribution_metrics(rows, "DEV")["violations"]
    assert v["predicted_player_violations"] == 1
    assert v["one_to_one_violations"] == 1
    assert v["stale_attribution_violations"] == 1


def test_69_bootstrap_resamples_clips_not_events():
    assert G.clip_bootstrap([(5, 5)]) is None, "one clip supports no interval"
    lo, hi = G.clip_bootstrap([(5, 5), (0, 5)])
    assert 0.0 <= lo <= hi <= 1.0 and lo < hi


def test_70_the_metric_unit_is_the_physical_event():
    m = G.attribution_metrics([], "DEV")
    assert "PHYSICAL EVENT" in m["metric_unit"]
    assert m["bootstrap_unit"].startswith("CLIP")


# ======================================================================== 12. artefacts
def _read(name):
    return G.read_json(os.path.join(HERE, name))


def test_71_the_shipped_production_configuration_is_still_disabled():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        text = f.read()
    import yaml
    cfg = yaml.safe_load(text)
    assert cfg["player_racket_attribution"]["enabled"] is False
    assert cfg["contact_event_attribution"]["enabled"] is False
    for key in ("attribution_threshold", "ambiguity_margin", "max_gap_player_heights",
                "min_consecutive_support"):
        assert cfg["player_racket_attribution"][key] is None, key
    assert cfg["contact_event_attribution"]["min_interval_overlap_frames"] is None
    assert cfg["shuttle"]["threshold"] == 0.55


def test_72_the_measurement_policy_is_never_written_to_the_shipped_config():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        text = f.read()
    import yaml
    cfg = yaml.safe_load(text)
    block = cfg["player_racket_attribution"]
    assert block["attribution_threshold"] != 0.8
    assert block["min_consecutive_support"] != 2


def test_73_the_split_refusal_artefact_exists_and_no_manifest_was_written():
    doc = _read("ATTRIBUTION_FROZEN_SPLIT_REFUSAL.json")
    if doc is None:
        return                                    # workflow not run in this checkout
    assert doc["SPLIT_STATUS"] in (G.SPLIT_REFUSED_CONTAMINATION, G.SPLIT_REFUSED_DIVERSITY,
                                   G.SPLIT_REFUSED_EVIDENCE)
    assert doc["frozen_clips"] == []
    assert not os.path.exists(os.path.join(HERE, "ATTRIBUTION_SPLIT_MANIFEST.json")), \
        "a manifest was written for a split that does not validly exist"


def test_74_the_promotion_policy_artefact_is_refused_with_every_dimension_present():
    doc = _read("ATTRIBUTION_PROMOTION_POLICY.json")
    if doc is None:
        return
    assert doc["PROMOTION_POLICY"] == G.POLICY_REFUSED
    assert set(doc["dimensions"]) == set(G.REQUIRED_POLICY_DIMENSIONS)
    assert all(r["threshold"] is None for r in doc["dimensions"].values())


def test_75_the_frozen_budget_is_unspent():
    doc = _read("ATTRIBUTION_FROZEN_ACCESS_LOG.json")
    if doc is None:
        return
    assert doc["opened"] == 0
    assert doc["history"] == []
    mirror = G.read_json(os.path.join(OUT, "frozen_access_log_mirror.json"))
    assert mirror is not None and mirror["opened"] == 0


def test_76_the_provenance_graph_finds_the_racket_association_chain():
    doc = _read("ATTRIBUTION_PROVENANCE_GRAPH.json")
    if doc is None:
        return
    node = doc["nodes"].get("player_racket_attribution.tau_player_heights")
    assert node is not None
    assert node["provenance_class"] == G.INHERITED_CALIBRATION
    assert node["resolved_source_clips"], "an inherited value with no source clips"
    assert any("racket_association" in c for c in node["resolution_chains"])


def test_77_no_clip_is_frozen_eligible_for_the_attribution_lineage():
    doc = _read("ATTRIBUTION_PROVENANCE_GRAPH.json")
    if doc is None:
        return
    assert doc["clip_classification"]["frozen_eligible_badminton_clips"] == []


def test_78_published_metrics_are_labelled_development_only():
    doc = G.read_json(os.path.join(OUT, "development_metrics.json"))
    if doc is None:
        return
    assert doc["split"] == "DEVELOPMENT"
    assert "DEVELOPMENT ONLY" in doc["scope_warning"]
    assert doc["label_provenance"]["inter_reviewer_agreement"] == G.NOT_MEASURED


def test_79_every_published_artefact_is_finite():
    for name in ("ATTRIBUTION_PROVENANCE_GRAPH.json", "ATTRIBUTION_LEAKAGE_AUDIT.json",
                 "ATTRIBUTION_PROMOTION_POLICY.json",
                 "ATTRIBUTION_FROZEN_SPLIT_REFUSAL.json"):
        doc = _read(name)
        if doc is not None:
            assert G.non_finite(doc) == [], name


def test_80_the_corpus_has_no_duplicate_or_cross_stratum_incident():
    doc = G.read_json(os.path.join(OUT, "incidents.json"))
    if doc is None:
        return
    assert doc["grouping_checks"]["ok"]
    seen = set()
    for row in doc["incidents"]:
        assert row["event_id"] not in seen
        seen.add(row["event_id"])


def test_81_every_stored_annotation_still_validates_against_its_packet():
    reg_doc = G.read_json(os.path.join(OUT, "reviewer_registry.json"))
    man = G.read_json(os.path.join(OUT, "packet_manifest.json"))
    anns = G.read_json(os.path.join(OUT, "annotations.json"))
    if not (reg_doc and man and anns):
        return
    reg = G.ReviewerRegistry.from_dict(reg_doc)
    packets = {p["event_id"]: p for p in man["packets"]}
    letters = {e: p["player_letters"] for e, p in packets.items()}
    numbers = {e: p["racket_numbers"] for e, p in packets.items()}
    seen = set()
    for row in anns["annotations"]:
        G.validate_annotation(row, set(packets), reg, seen, None, letters, numbers)
        seen.add((row["event_id"], row["reviewer_id"]))


def test_82_stored_reviewer_packets_are_blind():
    if not os.path.isdir(os.path.join(OUT, "reviewer_packets")):
        return
    n = 0
    for name in sorted(os.listdir(os.path.join(OUT, "reviewer_packets"))):
        path = os.path.join(OUT, "reviewer_packets", name, "reviewer_packet.json")
        if os.path.exists(path):
            G.assert_blind(G.read_json(path), name)
            n += 1
    assert n > 0


def test_83_the_workflow_module_declares_no_forbidden_vocabulary():
    # THE SELF-REFERENCE TRAP AGAIN: the scan must not flag the module's own declaration
    # of what it bans, so the constant assignments are excised before scanning.
    path = os.path.join(HERE, "src", "eval", "attribution_ground_truth.py")
    with open(path, encoding="utf-8") as f:
        src = f.read()
    for const in ("FORBIDDEN_PACKET_KEYS", "FORBIDDEN_PACKET_SUBSTRINGS",
                  "OUT_OF_SCOPE_ANNOTATIONS"):
        src = re.sub(rf"{const}\s*=\s*\([^)]*\)", "", src, flags=re.S)
    for banned in G.OUT_OF_SCOPE_ANNOTATIONS:
        assert f'"{banned}"' not in src, f"{banned} is out of scope but appears as a field"


def test_84_global_player_id_is_never_introduced_as_annotation_truth():
    assert "global_player_id" in G.OUT_OF_SCOPE_ANNOTATIONS
    assert all("global" not in f for f in G.ANNOTATION_FIELDS)
    assert all("global" not in f for f in G.TRUTH_FIELDS)


def test_85_stroke_and_handedness_are_out_of_scope():
    for banned in ("forehand_backhand", "racket_hand", "stroke_type"):
        assert banned in G.OUT_OF_SCOPE_ANNOTATIONS
        assert banned not in G.ANNOTATION_FIELDS


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "attribution_ground_truth")
