"""
Tests for the INDEPENDENT ATTRIBUTION EVALUATION CORPUS workflow: footage registry,
independence audit, content roles, event mining, blind packets, reviewer identity,
agreement, adjudication, splits, sample adequacy, policy lock, the dual-log frozen guard
and the decision engine.

ADDITIVE ONLY. No existing assertion is modified or weakened, and several tests here exist
specifically to prove that the production layers stay disabled.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_independent")
FOOT = os.path.join(HERE, "outputs", "attribution_footage")


# ======================================================================== helpers
def _rec(vid="nf_x_0001", sha="a" * 64, **kw):
    base = dict(video_id=vid, source_id="src", source_type="TEST",
                capture_date_if_known=None, venue_if_known=None, resolution="1920x1080",
                fps=30.0, duration=2.0, sha256=sha, file_size=1234,
                registration_timestamp="2026-08-27T00:00:00+0000",
                registered_before_inspection=True, first_observation_status=F.UNSEEN,
                selection_history_status=F.SELECTION_HISTORY_INDEPENDENT,
                validation_history_status="NEVER", frozen_history_status="NEVER",
                previously_observed=False, badminton_content_status="DECLARED_UNVERIFIED",
                content_role=F.BADMINTON_DRILL, provenance_digest="", path=f"/tmp/{vid}.mp4")
    base.update(kw)
    return F.FootageRecord(**base)


def _roster(types=(F.INDEPENDENT_HUMAN, F.INDEPENDENT_HUMAN)):
    r = F.ReviewerRoster()
    for i, t in enumerate(types, 1):
        r.register(f"rev_{i}", t, f"person_{i}", "2026-08-27")
    return r


def _label(eid="e1", rid="rev_1", rtype=F.INDEPENDENT_HUMAN, **kw):
    base = dict(event_id=eid, reviewer_id=rid, reviewer_type=rtype,
                timestamp="2026-08-27T01:00:00+0000",
                annotation_version=F.ANNOTATION_VERSION, packet_digest="d1",
                player_racket_label=F.PR_SAME_PLAYER, player_letter="A",
                contact_event_label=F.CE_NO_CONTACT, contact_player_letter=None,
                abstention_reason="")
    base.update(kw)
    return base


def _sig(bits="0" * 64, frames=("p1", "p2", "p3", "p4")):
    return {"frames_sampled": len(frames), "total_frames": 60,
            "pixel": list(frames), "perceptual": [bits] * len(frames),
            "background": bits}


# ================================================== 1-2. registration ordering
def test_01_new_clip_registered_before_inspection():
    with tempfile.TemporaryDirectory() as d:
        reg = F.FootageRegistry(os.path.join(d, "r.json"))
        reg.register(_rec())
        row = reg.current()["nf_x_0001"]
        assert row["registered_before_inspection"] is True
        assert row["pre_registration_violation"] is False
        assert row["first_observation_status"] == F.UNSEEN


def test_02_late_registration_is_refused_as_frozen_evidence():
    with tempfile.TemporaryDirectory() as d:
        reg = F.FootageRegistry(os.path.join(d, "r.json"))
        reg.register(_rec(), analytical_use=["appears in a capture manifest"])
        row = reg.current()["nf_x_0001"]
        assert row["pre_registration_violation"] is True
        assert row["registered_before_inspection"] is False
        assert row["first_observation_status"] == F.CONTAMINATED
        audit = F.audit_footage({"nf_x_0001": {**row, "signatures": _sig()}}, {}, set())
        assert audit["clips"]["nf_x_0001"]["frozen_eligible"] is False
        assert F.REFUSED in audit["clips"]["nf_x_0001"]["audit_statuses"]


def test_02b_provenance_cannot_be_retroactively_rewritten():
    with tempfile.TemporaryDirectory() as d:
        reg = F.FootageRegistry(os.path.join(d, "r.json"))
        reg.register(_rec(), analytical_use=["prior use"])
        for field in ("registered_before_inspection", "registration_timestamp", "sha256",
                      "pre_registration_violation"):
            try:
                reg.amend("nf_x_0001", {field: "whatever"}, "trying to rewrite history")
            except F.FootageError:
                continue
            raise AssertionError(f"{field} was retroactively amended")


def test_02c_digest_chain_detects_a_silent_rewrite():
    with tempfile.TemporaryDirectory() as d:
        reg = F.FootageRegistry(os.path.join(d, "r.json"))
        reg.register(_rec("nf_a_0001"))
        reg.register(_rec("nf_b_0001", sha="b" * 64))
        assert reg.verify_chain()["chain_intact"]
        reg.entries[0]["payload"]["resolution"] = "tampered"
        assert not reg.verify_chain()["chain_intact"]
        assert "nf_a_0001" in reg.verify_chain()["broken_links"]


def test_02d_duplicate_registration_is_refused():
    with tempfile.TemporaryDirectory() as d:
        reg = F.FootageRegistry(os.path.join(d, "r.json"))
        reg.register(_rec())
        try:
            reg.register(_rec())
        except F.FootageError as e:
            assert "already registered" in str(e)
            return
        raise AssertionError("a video was registered twice")


# ================================================== 3-6. content-based duplicates
def test_03_byte_duplicate_detected():
    a = F.audit_footage({"n1": {"sha256": "z" * 64, "path": "n1.mp4",
                                "signatures": _sig()}},
                        {"old": {"sha256": "z" * 64, "path": "old.mp4",
                                 "signatures": _sig("1" * 64, ("q",))}}, set())
    assert F.CONTENT_DUPLICATE in a["clips"]["n1"]["audit_statuses"]
    assert a["clips"]["n1"]["frozen_eligible"] is False
    assert any(f["type"] == "BYTE_IDENTICAL" for f in a["findings"])


def test_04_pixel_duplicate_detected_when_bytes_differ():
    a = F.audit_footage(
        {"n1": {"sha256": "a" * 64, "path": "n1.mp4",
                "signatures": _sig("0" * 64, ("shared", "x"))}},
        {"old": {"sha256": "b" * 64, "path": "old.mp4",
                 "signatures": _sig("1" * 64, ("shared", "y"))}}, set())
    assert any(f["type"] == "PIXEL_DUPLICATE" for f in a["findings"])
    assert a["clips"]["n1"]["frozen_eligible"] is False


def test_05_perceptual_duplicate_detected_when_pixels_differ():
    near = "0" * 60 + "1111"                  # 4 bits from all-zero
    a = F.audit_footage(
        {"n1": {"sha256": "a" * 64, "path": "n1.mp4", "signatures": _sig("0" * 64, ("p",))}},
        {"old": {"sha256": "b" * 64, "path": "old.mp4",
                 "signatures": _sig(near, ("q",))}}, set())
    assert any(f["type"] == "PERCEPTUAL_NEAR_DUPLICATE" for f in a["findings"])
    assert F.NEAR_DUPLICATE in a["clips"]["n1"]["audit_statuses"]


def test_06_temporal_overlap_detected_by_shared_subsequence():
    same = "0" * 64
    a = F.audit_footage(
        {"n1": {"sha256": "a" * 64, "path": "n1.mp4",
                "signatures": {"pixel": ["1", "2", "3", "4"],
                               "perceptual": [same] * 4, "background": same}}},
        {"old": {"sha256": "b" * 64, "path": "old.mp4",
                 "signatures": {"pixel": ["5", "6", "7", "8"],
                                "perceptual": [same] * 4, "background": same}}}, set())
    assert any(f["type"] == "TEMPORAL_OVERLAP" for f in a["findings"])


def test_06b_filename_similarity_never_decides_a_status():
    a = F.audit_footage(
        {"clip": {"sha256": "a" * 64, "path": "/x/rally (1).mp4",
                  "signatures": _sig("0" * 64, ("p",))}},
        {"old": {"sha256": "b" * 64, "path": "/y/rally.mp4",
                 "signatures": _sig("1" * 64, ("q",))}}, set())
    name_findings = [f for f in a["findings"] if f["type"] == "FILENAME_SIMILARITY"]
    assert name_findings and name_findings[0]["severity"] == "INFO"
    assert a["clips"]["clip"]["frozen_eligible"] is True, \
        "a name match must not disqualify a clip"


def test_06c_normalised_names_collapse_variants():
    assert F.normalised_name("a/rally (1).mp4") == F.normalised_name("b/Rally.MP4")
    assert F.normalised_name("x/shot-01 copy.mp4") == F.normalised_name("y/shot_01.mp4")


# ================================================== 7-9. provenance & independence
def test_07_recursive_provenance_resolution():
    nodes = {"root": G.ParamNode("root", 1, G.DATA_CALIBRATED, "a", "grid", ("clip_a",),
                                 (), ""),
             "mid": G.ParamNode("mid", 1, G.INHERITED_CALIBRATION, "b", "inh", (),
                                ("root",), ""),
             "leaf": G.ParamNode("leaf", 1, G.INHERITED_CALIBRATION, "c", "inh", (),
                                 ("mid",), "")}
    res = G.resolve_provenance(nodes)
    assert res["nodes"]["leaf"]["resolved_source_clips"] == ["clip_a"], \
        "resolution stopped before the root"
    assert "leaf <- mid <- root" in res["nodes"]["leaf"]["resolution_chains"]


def test_08_direct_selection_contamination_disqualifies():
    a = F.audit_footage({"c": {"sha256": "a" * 64, "path": "c.mp4",
                               "signatures": _sig()}}, {}, {"c"})
    assert F.SELECTION_CONTAMINATED in a["clips"]["c"]["audit_statuses"]
    assert a["clips"]["c"]["frozen_eligible"] is False


def test_09_transitive_selection_contamination_disqualifies():
    nodes = {"root": G.ParamNode("root", 1, G.DATA_CALIBRATED, "a", "grid",
                                 ("deep_clip",), (), ""),
             "used": G.ParamNode("used", 1, G.INHERITED_CALIBRATION, "b", "inh", (),
                                 ("root",), "")}
    res = G.resolve_provenance(nodes)
    contaminated = set(res["contaminated_clips"])
    assert "deep_clip" in contaminated
    a = F.audit_footage({"deep_clip": {"sha256": "a" * 64, "path": "d.mp4",
                                       "signatures": _sig()}}, {}, contaminated)
    assert a["clips"]["deep_clip"]["frozen_eligible"] is False


def test_10_clip_disjointness_is_reported_separately():
    a = F.audit_footage({"new": {"sha256": "a" * 64, "path": "n.mp4",
                                 "signatures": _sig("0" * 64, ("p",))}},
                        {"old": {"sha256": "b" * 64, "path": "o.mp4",
                                 "signatures": _sig("1" * 64, ("q",))}}, set())
    assert a["clips"]["new"][F.CLIP_DISJOINT] is True


def test_11_clip_disjoint_does_not_imply_selection_independent():
    a = F.audit_footage({"new": {"sha256": "a" * 64, "path": "n.mp4",
                                 "signatures": _sig()}}, {}, {"new"})
    row = a["clips"]["new"]
    assert row[F.CLIP_DISJOINT] is True
    assert row[F.SELECTION_HISTORY_INDEPENDENT] is False, \
        "disjointness was allowed to stand in for independence"


def test_11b_previously_observed_is_disclosed_not_auto_disqualifying():
    a = F.audit_footage({"c": {"sha256": "a" * 64, "path": "c.mp4",
                               "signatures": _sig(), "previously_observed": True}},
                        {}, set())
    row = a["clips"]["c"]
    assert F.PREVIOUSLY_OBSERVED in row["audit_statuses"]
    assert row["previously_observed_disclosed"] is True
    assert row["frozen_eligible"] is True


# ================================================== 12. content roles
def test_12_non_badminton_never_counts_toward_diversity():
    for role in (F.NEGATIVE_CONTROL, F.NON_BADMINTON, F.UNKNOWN, F.INVALID):
        v = F.validate_content_role("c", role,
                                    {"racket_detections": 999,
                                     "mean_players_per_frame": 4.0,
                                     "court_valid_rate": 1.0})
        assert v["counts_toward_badminton_diversity"] is False, role


def test_12b_a_declared_badminton_role_needs_supporting_evidence():
    weak = F.validate_content_role("c", F.BADMINTON_MATCH,
                                   {"racket_detections": 0,
                                    "mean_players_per_frame": 0.0,
                                    "court_valid_rate": 0.0})
    assert weak["badminton_content_status"] == "UNSUPPORTED"
    assert weak["counts_toward_badminton_diversity"] is False
    good = F.validate_content_role("c", F.BADMINTON_MATCH,
                                   {"racket_detections": 40,
                                    "mean_players_per_frame": 2.0,
                                    "court_valid_rate": 0.9})
    assert good["counts_toward_badminton_diversity"] is True


# ================================================== 13-14. event grouping
def _row(clip="c1", frame=0, tid=1, status="ATTRIBUTED", gap=0.1):
    return {"clip_id": clip, "frame_index": frame, "player_track_id": tid,
            "status": status, "racket_index": 0, "gap_norm": gap,
            "contact_event_id": None}


def test_13_event_grouping_shares_one_id_per_incident():
    rows = [_row(frame=f) for f in range(0, 10)]
    inc = G.group_incidents(rows, 5, 30, 6)
    assert len(inc) == 1
    assert G.assert_one_incident_one_group(inc)["ok"]


def test_14_cross_stratum_duplicate_is_unrepresentable():
    rows = ([_row(frame=f, status="ATTRIBUTED") for f in range(0, 10)]
            + [_row(frame=f, status="UNAVAILABLE") for f in range(11, 20)])
    inc = G.group_incidents(rows, 5, 30, 6)
    assert len(inc) == 1, "a positive and a negative one frame apart became two samples"
    assert len({i.sampling_stratum for i in inc}) == 1


def test_14b_spacing_is_global_across_strata():
    rows = [_row(frame=0, status="ATTRIBUTED"), _row(frame=1, status="REJECTED"),
            _row(frame=2, status="AMBIGUOUS"), _row(frame=3, status="UNAVAILABLE")]
    assert len(G.group_incidents(rows, 5, 30, 6)) == 1


# ================================================== 15. blindness
def _packet(**kw):
    p = {"packet_id": "p1", "event_id": "e1", "video_id": "v1", "frame_start": 0,
         "frame_peak": 3, "frame_end": 6, "player_letters": ["A", "B"],
         "racket_numbers": [1, 2], "subject_racket_number": 1,
         "images": {"sheet": "x.jpg"}, "questions": ["Q"], "instructions": "I",
         "label_vocabulary": {"player_racket": list(F.PLAYER_RACKET_LABELS)},
         "packet_digest": "d", "render_digest": "r", "schema_version": "v"}
    p.update(kw)
    return p


def test_15_packet_blindness_against_the_pristine_spec():
    r = F.check_blindness(_packet())
    assert r["blindness_status"] == "BLIND"
    assert r["undeclared_fields"] == [] and r["forbidden_tokens"] == []


def test_15b_undeclared_field_is_a_leak():
    r = F.check_blindness(_packet(attribution_score=0.97))
    assert r["blindness_status"] == "LEAKED"
    assert "attribution_score" in r["undeclared_fields"]


def test_15c_forbidden_token_in_rendered_caption_is_a_leak():
    r = F.check_blindness(_packet(), "event e1  ATTRIBUTED to track 5")
    assert r["blindness_status"] == "LEAKED"
    assert "ATTRIBUTED" in r["forbidden_tokens"]


def test_15d_the_label_vocabulary_itself_is_not_a_leak():
    # THE SELF-REFERENCE TRAP. A form must print its own answers, and
    # NO_PLAYER_ATTRIBUTABLE contains ATTRIBUT-. A naive substring search rejects the
    # very material it protects.
    text = " / ".join(F.PLAYER_RACKET_LABELS + F.CONTACT_EVENT_LABELS)
    r = F.check_blindness(_packet(), text)
    assert r["blindness_status"] == "BLIND", r["forbidden_tokens"]


def test_15e_split_membership_is_not_shown():
    r = F.check_blindness(_packet(), "this packet is in the FROZEN split")
    assert r["blindness_status"] == "LEAKED"


def test_15f_assert_blind_packet_raises():
    try:
        F.assert_blind_packet(_packet(), "score 0.9 threshold 0.8")
    except F.FootageError:
        return
    raise AssertionError("a leaking packet was accepted")


# ================================================== 16-18. reviewers
def test_16_one_person_cannot_hold_two_reviewer_ids():
    r = F.ReviewerRoster()
    r.register("rev_a", F.INDEPENDENT_HUMAN, "alice", "t")
    try:
        r.register("rev_b", F.INDEPENDENT_HUMAN, "alice", "t")
    except F.FootageError as e:
        assert "already registered as" in str(e)
        return
    raise AssertionError("one person was registered twice")


def test_17_two_independent_humans_are_required():
    assert _roster((F.INDEPENDENT_HUMAN,)).independent_human_reviewers() == 1
    assert _roster().independent_human_reviewers() == 2
    one = _roster((F.INDEPENDENT_HUMAN,))
    doc = F.agreement([_label()], one)
    assert doc["INTER_REVIEWER_AGREEMENT"] == G.NOT_MEASURED
    assert "fewer than two" in doc["structural_reason"]


def test_18_model_assisted_never_counts_as_independent_human():
    r = F.ReviewerRoster()
    r.register("m1", F.MODEL_ASSISTED, "model_1", "t")
    r.register("m2", F.MODEL_ASSISTED, "model_2", "t")
    assert r.independent_human_reviewers() == 0
    labels = [_label(rid="m1", rtype=F.MODEL_ASSISTED),
              _label(rid="m2", rtype=F.MODEL_ASSISTED)]
    doc = F.agreement(labels, r)
    assert doc["INTER_REVIEWER_AGREEMENT"] == G.NOT_MEASURED
    assert doc["per_dimension"] is None


def test_18b_a_label_claiming_the_wrong_reviewer_type_is_rejected():
    r = _roster()
    try:
        F.validate_label(_label(rtype=F.MODEL_ASSISTED), {"e1"}, r, set())
    except F.FootageError as e:
        assert "registered as" in str(e)
        return
    raise AssertionError("a reviewer misdeclared their own type")


def test_18c_packet_digest_mismatch_is_rejected():
    try:
        F.validate_label(_label(), {"e1"}, _roster(), set(),
                         packet_digests={"e1": "different"})
    except F.FootageError as e:
        assert "packet_digest" in str(e)
        return
    raise AssertionError("a label described material other than the packet on file")


def test_18d_unexplained_abstention_is_rejected():
    try:
        F.validate_label(_label(player_racket_label=F.PR_AMBIGUOUS, player_letter=None,
                                abstention_reason=""), {"e1"}, _roster(), set())
    except F.FootageError as e:
        assert "must say why" in str(e)
        return
    raise AssertionError("an unexplained abstention was accepted")


# ================================================== 19. agreement
def test_19_agreement_computation_is_per_dimension_at_event_level():
    r = _roster()
    labels = [_label(eid="e1", rid="rev_1"),
              _label(eid="e1", rid="rev_2", player_racket_label=F.PR_DIFFERENT_PLAYER,
                     player_letter="B"),
              _label(eid="e2", rid="rev_1"), _label(eid="e2", rid="rev_2")]
    doc = F.agreement(labels, r)
    assert doc["INTER_REVIEWER_AGREEMENT"] == "MEASURED"
    assert doc["unit"] == "PHYSICAL EVENT"
    assert doc["shared_events"] == 2
    assert doc["per_dimension"]["player_racket_label"]["raw_agreement"] == 0.5
    assert doc["per_dimension"]["contact_event_label"]["raw_agreement"] == 1.0


def test_19b_kappa_is_withheld_when_prevalence_makes_it_invalid():
    r = _roster()
    labels = []
    for i in range(20):
        for rid in ("rev_1", "rev_2"):
            labels.append(_label(eid=f"e{i}", rid=rid))
    doc = F.agreement(labels, r)
    block = doc["per_dimension"]["player_racket_label"]
    assert block["statistic"] == G.NOT_MEASURED
    assert block["value"] is None
    assert block["statistic_note"]


# ================================================== 20. adjudication
def test_20_adjudication_preserves_reviewer_labels():
    r = _roster()
    labels = [_label(eid="e1", rid="rev_1"),
              _label(eid="e1", rid="rev_2", player_racket_label=F.PR_NO_ASSOCIATION,
                     player_letter=None)]
    doc = F.adjudicate(labels, r, "adj_1")
    row = doc["adjudications"][0]
    assert row["outcome"] == F.ADJ_UNRESOLVED
    assert row["final_label"] is None
    assert len(row["reviewer_labels"]) == 2
    assert row["raw_labels_unmodified"] is True


def test_20b_consensus_needs_two_independent_humans():
    r = _roster()
    labels = [_label(eid="e1", rid="rev_1"), _label(eid="e1", rid="rev_2")]
    doc = F.adjudicate(labels, r, "adj_1")
    assert doc["adjudications"][0]["outcome"] == F.ADJ_CONSENSUS
    assert doc["settled"] == 1
    single = F.adjudicate([_label(eid="e1", rid="rev_1")],
                          _roster((F.INDEPENDENT_HUMAN,)), "adj_1")
    assert single["adjudications"][0]["outcome"] == F.ADJ_UNRESOLVED
    assert single["settled"] == 0


def test_20c_ambiguous_evidence_is_never_forced_into_an_identity():
    r = _roster()
    labels = [_label(eid="e1", rid="rev_1", player_racket_label=F.PR_AMBIGUOUS,
                     player_letter=None, abstention_reason="occluded"),
              _label(eid="e1", rid="rev_2", player_racket_label=F.PR_AMBIGUOUS,
                     player_letter=None, abstention_reason="occluded")]
    doc = F.adjudicate(labels, r, "adj_1")
    assert doc["adjudications"][0]["outcome"] == F.ADJ_AMBIGUOUS
    assert doc["adjudications"][0]["final_label"] is None
    assert doc["settled"] == 0


# ================================================== 21. event leakage
def test_21_event_level_leakage_detection():
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    from scripts.build_attribution_evaluation_split import event_leakage
    events = [{"event_id": "a", "clip_id": "c", "player_track_id": 1,
               "temporal_start": 0, "temporal_end": 10, "sampling_stratum": G.S_ATTRIBUTED,
               "frames": 5},
              {"event_id": "b", "clip_id": "c", "player_track_id": 1,
               "temporal_start": 5, "temporal_end": 15, "sampling_stratum": G.S_ATTRIBUTED,
               "frames": 5}]
    r = event_leakage(events, [], {"c": "s1"})
    assert any(f["type"] == "OVERLAPPING_TEMPORAL_WINDOW" and f["severity"] == "CRITICAL"
               for f in r["findings"])
    assert r["blocking"]


def test_21b_duplicate_render_is_critical():
    from scripts.build_attribution_evaluation_split import event_leakage
    packets = [{"event_id": "a", "video_id": "c", "render_digest": "same"},
               {"event_id": "b", "video_id": "c", "render_digest": "same"}]
    r = event_leakage([], packets, {})
    assert any(f["type"] == "DUPLICATE_RENDER" for f in r["findings"])


def test_21c_two_players_over_one_window_is_not_a_duplicate():
    from scripts.build_attribution_evaluation_split import event_leakage
    events = [{"event_id": "a", "clip_id": "c", "player_track_id": 1,
               "temporal_start": 0, "temporal_end": 10,
               "sampling_stratum": G.S_ATTRIBUTED, "frames": 5},
              {"event_id": "b", "clip_id": "c", "player_track_id": 2,
               "temporal_start": 5, "temporal_end": 15,
               "sampling_stratum": G.S_ATTRIBUTED, "frames": 5}]
    r = event_leakage(events, [], {"c": "s1"})
    assert not r["blocking"]


# ================================================== 22. sample adequacy
def test_22_null_thresholds_make_adequacy_not_approved():
    r = F.sample_adequacy({"c": 5}, {"c": 3}, 2, 1,
                          {k: None for k in ("min_meaningful_clips", "min_events_per_clip",
                                             "max_positive_share",
                                             "min_multi_player_events",
                                             "min_ambiguity_events")})
    assert r["SAMPLE_ADEQUACY"] == "NOT_APPROVED"
    assert all(c["threshold_authority"] == F.NOT_APPROVED for c in r["checks"])


def test_22b_approved_thresholds_can_pass_and_fail():
    th = {"min_meaningful_clips": 2, "min_events_per_clip": 2, "max_positive_share": 0.9,
          "min_multi_player_events": 1, "min_ambiguity_events": 1}
    ok = F.sample_adequacy({"a": 5, "b": 5}, {"a": 3, "b": 3}, 4, 2, th)
    assert ok["SAMPLE_ADEQUACY"] == "PASS"
    bad = F.sample_adequacy({"a": 5}, {"a": 5}, 0, 0, th)
    assert bad["SAMPLE_ADEQUACY"] == "FAIL"
    assert "minimum_meaningful_frozen_clips" in bad["failed"]


# ================================================== 23-26. policy lock
def _full_dims(threshold=0.5, authority="APPROVED_PRODUCT_REQUIREMENT"):
    return {d: {"definition": "d", "unit": "rate", "numerator": "n", "denominator": "d",
                "positive_class": "p", "negative_class": "n", "ambiguous_handling": "x",
                "unavailable_handling": "y", "threshold": threshold,
                "threshold_authority": authority, "parameter_source": "s"}
            for d in F.POLICY_DIMENSIONS}


def test_23_policy_lock_digest_covers_dimensions_and_lineage():
    a = F.build_policy(_full_dims(), {"config_digest": "c1"}, "owner", "t")
    b = F.build_policy(_full_dims(), {"config_digest": "c2"}, "owner", "t")
    assert a["PROMOTION_POLICY"] == "LOCKED"
    assert a["policy_digest"] != b["policy_digest"], "lineage is outside the digest"


def test_23b_a_null_threshold_or_unapproved_authority_refuses_the_lock():
    assert F.build_policy(_full_dims(threshold=None), {}, "o", "t")[
        "PROMOTION_POLICY"] == "REFUSED_NOT_LOCKED"
    assert F.build_policy(_full_dims(authority="I_MADE_IT_UP"), {}, "o", "t")[
        "PROMOTION_POLICY"] == "REFUSED_NOT_LOCKED"


def test_23c_every_dimension_must_be_fully_defined():
    dims = _full_dims()
    dims["WRONG_PLAYER_RATE"]["numerator"] = None
    doc = F.build_policy(dims, {}, "o", "t")
    assert doc["PROMOTION_POLICY"] == "REFUSED_NOT_LOCKED"
    assert any("numerator is undefined" in u for u in doc["unmet"])


def test_24_config_mutation_invalidates_the_lock():
    p = F.build_policy(_full_dims(), {"config_digest": "c1", "checkpoint_hashes": {}},
                       "o", "t")
    v = F.verify_lock(p, {"config_digest": "CHANGED", "checkpoint_hashes": {}})
    assert not v["lock_intact"] and "config_digest" in v["moved_inputs"]


def test_25_checkpoint_mutation_invalidates_the_lock():
    p = F.build_policy(_full_dims(), {"checkpoint_hashes": {"racket": "h1"}}, "o", "t")
    v = F.verify_lock(p, {"checkpoint_hashes": {"racket": "h2"}})
    assert not v["lock_intact"] and "checkpoint_hashes" in v["moved_inputs"]


def test_26_split_mutation_invalidates_the_lock():
    p = F.build_policy(_full_dims(), {"split_digest": "s1"}, "o", "t")
    assert not F.verify_lock(p, {"split_digest": "s2"})["lock_intact"]


def test_26b_annotation_schema_mutation_invalidates_the_lock():
    p = F.build_policy(_full_dims(), {"annotation_schema_digest": "a1"}, "o", "t")
    assert not F.verify_lock(p, {"annotation_schema_digest": "a2"})["lock_intact"]


def test_26c_there_is_no_override_flag():
    import inspect
    sig = inspect.signature(F.build_policy)
    assert set(sig.parameters) == {"dimensions", "lineage", "approved_by", "locked_at"}


# ================================================== 27-30. frozen guard
def _ledger(d):
    return F.DualFrozenLedger(os.path.join(d, "a.json"), os.path.join(d, "b.json"))


def test_27_access_count_starts_at_zero():
    with tempfile.TemporaryDirectory() as d:
        assert _ledger(d).access_count() == 0


def test_28_exactly_one_frozen_evaluation_is_allowed():
    with tempfile.TemporaryDirectory() as d:
        led = _ledger(d)
        info = led.open_once("e1", {"config_digest": "c"})
        assert info["effective_access_count"] == 1
        assert info["FROZEN_INTEGRITY"] == "PASS"


def test_29_second_frozen_evaluation_is_refused():
    with tempfile.TemporaryDirectory() as d:
        led = _ledger(d)
        led.open_once("e1", {})
        try:
            led.open_once("e2", {})
        except F.FrozenIntegrityFailure as e:
            assert "already been opened" in str(e)
            return
        raise AssertionError("the frozen test was opened twice")


def test_30_dual_log_disagreement_is_an_integrity_failure():
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, "a.json"), os.path.join(d, "b.json")
        led = F.DualFrozenLedger(a, b)
        led.open_once("e1", {})
        doc = G.read_json(b)
        doc["opened"] = 0
        doc["history"] = []
        G.write_json(b, doc)
        info = led.integrity()
        assert info["FROZEN_INTEGRITY"] == "FROZEN_INTEGRITY_FAILURE"
        assert info["effective_access_count"] == 1, "max(), not min() and not average"
        try:
            led.open_once("e2", {})
        except F.FrozenIntegrityFailure:
            return
        raise AssertionError("a look was allowed while the logs disagreed")


def test_30b_a_refusal_records_and_spends_nothing():
    with tempfile.TemporaryDirectory() as d:
        led = _ledger(d)
        led.record_refusal("e1", ["policy is locked"])
        assert led.access_count() == 0
        assert len(G.read_json(os.path.join(d, "a.json"))["refusals"]) == 1


def test_30c_preconditions_refuse_when_any_gate_fails():
    ok = {k: True for k in F.FROZEN_PRECONDITIONS}
    assert F.frozen_preconditions(ok)["may_open"] is True
    for gate in F.FROZEN_PRECONDITIONS:
        bad = dict(ok)
        bad[gate] = False
        r = F.frozen_preconditions(bad)
        assert r["may_open"] is False and r["failed"] == [gate]


# ================================================== 31-34. decision engine
def _gates(ok=True):
    return {k: ok for k in F.FROZEN_PRECONDITIONS}


def _metrics(good=True):
    return {"PLAYER_RACKET_PRECISION": 0.95 if good else 0.40,
            "PLAYER_RACKET_RECALL": 0.90 if good else 0.30,
            "PLAYER_RACKET_F1": 0.92 if good else 0.34,
            "CONTACT_EVENT_ATTRIBUTION_ACCURACY": 0.91 if good else 0.20,
            "WRONG_PLAYER_RATE": 0.02 if good else 0.40,
            "FALSE_ATTRIBUTION_RATE": 0.01 if good else 0.50,
            "DECISION_COVERAGE": 0.80, "AMBIGUITY_RATE": 0.05,
            "CROSS_CLIP_GENERALIZATION": 4, "SAMPLE_ADEQUACY": 1.0,
            "FROZEN_INTEGRITY": 1.0}


def _policy():
    dims = _full_dims()
    for d in dims:
        dims[d]["threshold"] = {"WRONG_PLAYER_RATE": 0.10, "AMBIGUITY_RATE": 0.30,
                                "FALSE_ATTRIBUTION_RATE": 0.05,
                                "CROSS_CLIP_GENERALIZATION": 2,
                                "DECISION_COVERAGE": 0.5, "SAMPLE_ADEQUACY": 1.0,
                                "FROZEN_INTEGRITY": 1.0}.get(d, 0.80)
    return F.build_policy(dims, {"config_digest": "c"}, "owner", "2026-01-01")


def test_31_frozen_result_determinism():
    from scripts.evaluate_attribution_frozen import frozen_metrics
    rows = [{"event_id": f"e{i}", "clip_id": "c", "session_id": "s1",
             "truth": F.PR_SAME_PLAYER, "truth_letter": "A",
             "contact_truth": F.CE_NO_CONTACT, "contact_correct": False,
             "prediction": "ATTRIBUTED", "pred_letter": "A", "reason_codes": []}
            for i in range(6)]
    a = json.dumps(frozen_metrics(rows), sort_keys=True)
    b = json.dumps(frozen_metrics(list(reversed(rows))), sort_keys=True)
    assert a == b, "frozen metrics depend on row order"


def test_32_refused_decision_path():
    d = F.decide(_gates(False), None, _policy(), {"SAMPLE_ADEQUACY": "PASS"},
                 {"FROZEN_INTEGRITY": "PASS"})
    assert d["DECISION"] == F.DECISION_REFUSED
    assert d["reason"] == F.REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE
    assert d["failed_gates"]


def test_32b_refused_when_the_policy_is_not_locked():
    unlocked = F.build_policy({}, {}, None, None)
    d = F.decide(_gates(), _metrics(), unlocked, {"SAMPLE_ADEQUACY": "PASS"},
                 {"FROZEN_INTEGRITY": "PASS"})
    assert d["DECISION"] == F.DECISION_REFUSED
    assert d["reason"] == "PROMOTION_POLICY_NOT_LOCKED"


def test_32c_refused_when_adequacy_thresholds_are_unapproved():
    d = F.decide(_gates(), _metrics(), _policy(), {"SAMPLE_ADEQUACY": "NOT_APPROVED"},
                 {"FROZEN_INTEGRITY": "PASS"})
    assert d["DECISION"] == F.DECISION_REFUSED
    assert d["reason"] == "SAMPLE_ADEQUACY_THRESHOLDS_NOT_APPROVED"


def test_32d_refused_on_frozen_integrity_failure():
    d = F.decide(_gates(), _metrics(), _policy(), {"SAMPLE_ADEQUACY": "PASS"},
                 {"FROZEN_INTEGRITY": "FROZEN_INTEGRITY_FAILURE"})
    assert d["DECISION"] == F.DECISION_REFUSED
    assert d["reason"] == "FROZEN_INTEGRITY_FAILURE"


def test_33_not_promoted_decision_path():
    d = F.decide(_gates(), _metrics(good=False), _policy(), {"SAMPLE_ADEQUACY": "PASS"},
                 {"FROZEN_INTEGRITY": "PASS"})
    assert d["DECISION"] == F.NOT_PROMOTED
    assert d["reason"] == "LOCKED_CRITERIA_NOT_MET"
    assert "PLAYER_RACKET_PRECISION" in d["failed_gates"]
    assert "WRONG_PLAYER_RATE" in d["failed_gates"], \
        "a rate dimension was compared in the wrong direction"


def test_34_promoted_decision_path_on_synthetic_fixtures():
    d = F.decide(_gates(), _metrics(good=True), _policy(), {"SAMPLE_ADEQUACY": "PASS"},
                 {"FROZEN_INTEGRITY": "PASS"})
    assert d["DECISION"] == F.PROMOTED
    assert d["failed_gates"] == []
    assert all(c["result"] == "PASS" for c in d["criteria"])


def test_34b_a_missing_required_dimension_refuses_rather_than_promotes():
    m = _metrics()
    m["CONTACT_EVENT_ATTRIBUTION_ACCURACY"] = None
    d = F.decide(_gates(), m, _policy(), {"SAMPLE_ADEQUACY": "PASS"},
                 {"FROZEN_INTEGRITY": "PASS"})
    assert d["DECISION"] == F.DECISION_REFUSED
    assert d["reason"] == "REQUIRED_DIMENSION_NOT_MEASURED"


def test_34c_the_decision_engine_reads_thresholds_only_from_the_policy():
    # Behavioural, not a source scan: the engine legitimately assigns
    # `threshold = row["threshold"]`, so grepping for that string tests nothing. What
    # matters is that moving the POLICY moves the decision while the metrics stand still.
    strict = _full_dims()
    for d in strict:
        strict[d]["threshold"] = 0.0 if d in ("WRONG_PLAYER_RATE", "AMBIGUITY_RATE",
                                              "FALSE_ATTRIBUTION_RATE") else 0.999
    tough = F.build_policy(strict, {"config_digest": "c"}, "owner", "t")
    assert F.decide(_gates(), _metrics(True), tough, {"SAMPLE_ADEQUACY": "PASS"},
                    {"FROZEN_INTEGRITY": "PASS"})["DECISION"] == F.NOT_PROMOTED
    assert F.decide(_gates(), _metrics(True), _policy(), {"SAMPLE_ADEQUACY": "PASS"},
                    {"FROZEN_INTEGRITY": "PASS"})["DECISION"] == F.PROMOTED


def test_34d_the_decision_engine_writes_nothing():
    import inspect
    src = inspect.getsource(F.decide)
    for banned in ("write_json", "open(", "os.remove", "save("):
        assert banned not in src, f"the decision engine performs I/O: {banned}"


# ================================================== 35-40. production safety
def test_35_production_config_is_unchanged_and_disabled():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    assert cfg["player_racket_attribution"]["enabled"] is False
    assert cfg["player_racket_attribution"]["mode"] == "experimental"
    assert cfg["player_racket_attribution"]["action"] == "observe"
    assert cfg["contact_event_attribution"]["enabled"] is False
    assert cfg["shuttle"]["threshold"] == 0.55
    for k in ("attribution_threshold", "ambiguity_margin", "max_gap_player_heights",
              "min_consecutive_support"):
        assert cfg["player_racket_attribution"][k] is None, k


def test_36_observe_mode_field_isolation_is_still_verified():
    arm = G.read_json(os.path.join(HERE, "outputs", "player_racket_attribution",
                                   "arm_abc.json"))
    if arm is None:
        return
    assert arm["verdict"] == "PASS"
    for clip, row in arm["clips"].items():
        if "skipped" in row:
            continue
        assert row["A_absent_equals_B_disabled"] is True, clip
        assert row["C_existing_production_fields_changed"] == 0, clip
        assert row["C_extra_keys_permitted"] is True, clip


def test_37_long_soak_memory_bound_holds():
    soak = G.read_json(os.path.join(HERE, "outputs", "player_racket_attribution",
                                    "soak.json"))
    if soak is None:
        return
    assert soak["frames"] >= 54000
    assert soak["profiles_bounded"] and soak["intervals_bounded"]
    assert soak["one_to_one_violations"] == 0
    assert soak["predicted_violations"] == 0 if "predicted_violations" in soak else True


def test_38_non_finite_values_are_rejected_before_publication():
    assert G.non_finite({"a": float("nan")}) == ["a"]
    assert G.non_finite({"a": {"b": [1.0, float("inf")]}}) == ["a.b[1]"]
    for name in ("ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json",
                 "ATTRIBUTION_EVENT_GROUPS.json",
                 "ATTRIBUTION_PROMOTION_POLICY.json"):
        doc = G.read_json(os.path.join(HERE, name))
        if doc is not None:
            assert G.non_finite(doc) == [], name


def test_39_one_to_one_ownership_holds_on_the_new_corpus():
    preds = G.read_json(os.path.join(OUT, "predictions.json"))
    if not preds:
        return
    per_frame = {}
    for key, p in preds.items():
        clip, tid, frame = key.rsplit("|", 2)
        if p.get("status") != "ATTRIBUTED":
            continue
        k = (clip, frame, p.get("racket_detection_id"))
        assert k not in per_frame, f"racket attributed to two players at {k}"
        per_frame[k] = tid


def test_40_no_stale_or_predicted_attribution_on_the_new_corpus():
    preds = G.read_json(os.path.join(OUT, "predictions.json"))
    if not preds:
        return
    for key, p in preds.items():
        if p.get("status") == "ATTRIBUTED":
            assert p.get("provenance") != "predicted", key
            assert p.get("confirmed") is True, key


# ================================================== artefact invariants
def test_41_the_registry_chain_on_disk_is_intact():
    doc = G.read_json(os.path.join(HERE, "ATTRIBUTION_FOOTAGE_REGISTRY.json"))
    if doc is None:
        return
    assert doc["chain"]["chain_intact"] is True
    assert doc["chain"]["broken_links"] == []
    assert all(v["registered_before_inspection"] for v in doc["videos"].values())


def test_42_no_split_manifest_exists_while_the_split_is_refused():
    refusal = G.read_json(os.path.join(HERE,
                                       "ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json"))
    if refusal is None:
        return
    assert refusal["SPLIT_STATUS"] in F.SPLIT_STATES
    assert refusal["SPLIT_STATUS"] != F.SPLIT_VALID
    assert not os.path.exists(
        os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json")), \
        "a manifest was written for a split that does not validly exist"


def test_43_the_frozen_budget_on_disk_is_unspent():
    a = G.read_json(os.path.join(HERE, "ATTRIBUTION_FROZEN_ACCESS_LOG_A.json"))
    b = G.read_json(os.path.join(OUT, "frozen_access_log_b.json"))
    if a is None or b is None:
        return
    assert a["opened"] == 0 and b["opened"] == 0
    assert a["history"] == [] and b["history"] == []


def test_44_every_stored_packet_is_blind():
    d = os.path.join(OUT, "reviewer_packets")
    if not os.path.isdir(d):
        return
    n = 0
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name, "reviewer_packet.json")
        if os.path.exists(p):
            doc = G.read_json(p)
            r = F.check_blindness({k: v for k, v in doc.items()
                                   if k != "blindness_status"})
            assert r["blindness_status"] == "BLIND", (name, r)
            n += 1
    assert n > 0


def test_45_existing_clips_were_not_reclassified():
    audit = G.read_json(os.path.join(HERE, "ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json"))
    prov = G.read_json(os.path.join(HERE, "ATTRIBUTION_PROVENANCE_GRAPH.json"))
    if audit is None or prov is None:
        return
    contaminated = set(prov["contaminated_clips"])
    for clip, row in audit["existing_clip_status"].items():
        assert row["selection_contaminated"] == (clip in contaminated), clip
    assert len(contaminated) == 7, "an existing clip was quietly declared independent"




def test_46_no_lock_is_not_a_broken_lock():
    # A false "checkpoint hashes changed" would send somebody hunting a mutation that
    # never happened. The two states must be distinguishable.
    unlocked = F.build_policy({}, {"config_digest": "c1"}, None, None)
    v = F.verify_lock(unlocked, {"config_digest": "c1"})
    assert v["lock_state"] == "NO_LOCK_TO_VERIFY"
    assert v["moved_inputs"] == [], "an unlocked policy reported inputs as moved"
    assert v["lock_intact"] is False
    locked = F.build_policy(_full_dims(), {"config_digest": "c1"}, "o", "t")
    assert F.verify_lock(locked, {"config_digest": "c1"})["lock_state"] == "INTACT"
    assert F.verify_lock(locked, {"config_digest": "c2"})["lock_state"] == "INPUTS_MOVED"


def test_47_content_validator_reads_the_key_the_stats_actually_publish():
    # This check failed vacuously: it read `racket_detections` while the stats writer
    # published `rackets`, so every clip reported zero rackets while thousands were
    # detected. A check that fails vacuously is worse than no check - it looks like a
    # finding.
    doc = G.read_json(os.path.join(OUT, "content_roles.json"))
    stats = G.read_json(os.path.join(OUT, "capture_stats.json"))
    if not doc or not stats:
        return
    for cid, row in doc["clips"].items():
        assert row["evidence"]["racket_detections"] == stats[cid]["rackets"], cid
    assert any(r["counts_toward_badminton_diversity"] for r in doc["clips"].values()), \
        "no clip supports the declared role while rackets were detected"


if __name__ == "__main__":
    from _runner import main
    main(dict(globals()), "attribution_independent")
