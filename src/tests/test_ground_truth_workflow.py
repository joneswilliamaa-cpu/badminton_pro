"""
Tests for the ground-truth evaluation workflow.

ADDITIVE ONLY. No existing assertion is modified or weakened.

TWO KINDS OF TEST HERE
    1. The machinery WORKS: metrics compute correctly on synthetic fixtures with known
       answers, splits build when inputs allow, agreement and adjudication behave.
    2. The machinery REFUSES: every guard is driven into its refusal path deliberately.

    The second kind matters more today, because the workflow's live output is a refusal and
    a refusal nobody tested is indistinguishable from a bug.

SYNTHETIC FIXTURES NEVER TOUCH THE REAL FROZEN BUDGET. Every frozen test constructs its own
ledger. The repository's single real look stays unspent.
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import ground_truth_workflow as G                          # noqa: E402


# ============================================================ 1. registration
def test_01_registry_is_append_only_and_chained():
    r = G.CorpusRegistry()
    r.register("c1", "s1", "src1", None, "badminton", "t0")
    r.register("c2", "s1", "src2", None, "badminton", "t1")
    v = r.verify_chain()
    assert v["chain_intact"] and v["entries"] == 2


def test_02_a_tampered_entry_breaks_the_chain():
    r = G.CorpusRegistry()
    r.register("c1", "s1", "src1", None, "badminton", "t0")
    r.register("c2", "s1", "src2", None, "badminton", "t1")
    r.entries[0]["declared_domain"] = "football"
    assert not r.verify_chain()["chain_intact"]


def test_03_duplicate_clip_id_is_refused():
    r = G.CorpusRegistry()
    r.register("c1", "s1", "src", None, "badminton", "t0")
    try:
        r.register("c1", "s2", "src", None, "badminton", "t1")
    except G.GroundTruthError:
        return
    raise AssertionError("a duplicate clip id was registered")


def test_04_a_split_role_cannot_be_assigned_at_registration():
    r = G.CorpusRegistry()
    for role in (G.DEVELOPMENT, G.VALIDATION, G.FROZEN):
        try:
            r.register(f"c_{role}", "s", "src", None, "badminton", "t",
                       evaluation_role=role)
        except G.GroundTruthError as exc:
            assert "before leakage and provenance have been audited" in str(exc)
            continue
        raise AssertionError(f"role {role} was accepted at registration")


def test_05_unassigned_and_frozen_candidate_are_the_only_initial_roles():
    r = G.CorpusRegistry()
    r.register("a", "s", "src", None, "badminton", "t", evaluation_role=G.UNASSIGNED)
    r.register("b", "s", "src", None, "badminton", "t",
               evaluation_role=G.FROZEN_CANDIDATE)
    assert len(r.entries) == 2


# ============================================================ 2. leakage
def test_06_byte_identity_is_blocking():
    cand = [{"clip_id": "new1", "session_id": "s_new", "source": "a.mp4",
             "file_digest": "deadbeef"}]
    known = [{"clip_id": "old1", "session_id": "s_old", "source": "b.mp4",
              "file_digest": "deadbeef"}]
    a = G.footage_leakage_audit(cand, known)
    blocking = [f for f in a["blocking"] if f["method"] == "BYTE_OVERLAP"]
    assert blocking and not a["independent"]


def test_07_shared_session_is_blocking():
    cand = [{"clip_id": "new1", "session_id": "shared", "source": "a.mp4",
             "file_digest": "x"}]
    known = [{"clip_id": "old1", "session_id": "shared", "source": "b.mp4",
              "file_digest": "y"}]
    a = G.footage_leakage_audit(cand, known)
    assert any(f["method"] == "SESSION_OVERLAP" for f in a["blocking"])


def test_08_differing_filenames_do_not_prove_independence():
    cand = [{"clip_id": "n", "session_id": "s1", "source": "totally_different.mp4",
             "file_digest": "x", "selection_history_status":
                 "SELECTION_HISTORY_INDEPENDENT"}]
    known = [{"clip_id": "o", "session_id": "s2", "source": "other.mp4",
              "file_digest": "y"}]
    a = G.footage_leakage_audit(cand, known)
    # no blocking finding, yet still not independent: three methods could not run
    assert not a["blocking"]
    assert not a["independent"]
    assert set(a["unverified_methods"]) >= {"PIXEL_OVERLAP", "PERCEPTUAL_OVERLAP",
                                            "TEMPORAL_OVERLAP"}


def test_09_an_empty_audit_is_not_a_pass():
    # REGRESSION: comparing zero candidates against zero known clips reported
    # independent=True, which is the most quotable kind of wrong answer.
    a = G.footage_leakage_audit([], [])
    assert a["independent"] is False
    assert a["vacuous"] is True
    assert a["comparison_performed"] is False


def test_10_selection_history_independent_is_not_contamination():
    # REGRESSION: treating every non-null selection history as contamination produced one
    # false blocker per clip and buried the real findings under 848 of them.
    cand = [{"clip_id": "n", "session_id": "s1", "source": "a.mp4", "file_digest": "x",
             "selection_history_status": "SELECTION_HISTORY_INDEPENDENT"}]
    known = [{"clip_id": "o", "session_id": "s2", "source": "b.mp4", "file_digest": "y"}]
    a = G.footage_leakage_audit(cand, known)
    sh = [f for f in a["findings"] if f["method"] == "SELECTION_HISTORY_OVERLAP"]
    assert sh and sh[0]["severity"] == G.INFO


def test_11_actual_prior_use_is_blocking():
    for status in G.CONTAMINATED_SELECTION_STATUSES:
        cand = [{"clip_id": "n", "session_id": "s1", "source": "a.mp4",
                 "file_digest": "x", "selection_history_status": status}]
        a = G.footage_leakage_audit(cand, [{"clip_id": "o", "session_id": "s2",
                                            "source": "b.mp4", "file_digest": "y"}])
        assert any(f["method"] == "SELECTION_HISTORY_OVERLAP" for f in a["blocking"]), \
            status


def test_12_unknown_selection_history_is_unverified_not_clean():
    cand = [{"clip_id": "n", "session_id": "s1", "source": "a.mp4", "file_digest": "x"}]
    a = G.footage_leakage_audit(cand, [{"clip_id": "o", "session_id": "s2",
                                        "source": "b.mp4", "file_digest": "y"}])
    sh = [f for f in a["findings"] if f["method"] == "SELECTION_HISTORY_OVERLAP"]
    assert sh[0]["severity"] == G.UNVERIFIED


# ============================================================ 3. provenance
def test_13_transitive_resolution_reaches_the_root():
    g = G.SelectionProvenanceGraph()
    g.add("clipX_param", "parameter", source_clips=["clipX"], selection_operation="sweep")
    g.add("mid", "parameter", source_clips=[])
    g.add("leaf", "parameter", source_clips=[])
    g.depends("mid", "clipX_param")
    g.depends("leaf", "mid")
    r = g.resolve("leaf")
    assert r["source_clips"] == ["clipX"], "resolution stopped before the root"


def test_14_first_node_and_transitive_differ():
    g = G.SelectionProvenanceGraph()
    g.add("root", "component", source_clips=["c1", "c2"])
    g.add("derived", "parameter", source_clips=[])
    g.depends("derived", "root")
    assert g.nodes["derived"]["source_clips"] == []      # first node: clean
    assert g.resolve("derived")["source_clips"] == ["c1", "c2"]   # transitive: not


def test_15_a_cycle_does_not_hang():
    g = G.SelectionProvenanceGraph()
    g.add("a", "p", source_clips=["c1"])
    g.add("b", "p")
    g.depends("a", "b")
    g.depends("b", "a")
    assert g.resolve("a")["source_clips"] == ["c1"]


def test_16_an_unknown_node_is_provenance_unverified():
    g = G.SelectionProvenanceGraph()
    r = g.resolve("never_declared")
    assert r["provenance"] == "PROVENANCE_UNVERIFIED"
    assert r["source_clips"] == []


# ============================================================ 4. reviewers
def test_17_one_person_cannot_be_two_independent_reviewers():
    r = G.ReviewerRegistry()
    r.register("rev_a", G.INDEPENDENT_HUMAN, "person_1", "t0")
    try:
        r.register("rev_b", G.INDEPENDENT_HUMAN, "person_1", "t1")
    except G.GroundTruthError as exc:
        assert "may not register as two independent reviewers" in str(exc)
        return
    raise AssertionError("one person registered as two independent reviewers")


def test_18_two_real_people_are_two_reviewers():
    r = G.ReviewerRegistry()
    r.register("rev_a", G.INDEPENDENT_HUMAN, "person_1", "t0")
    r.register("rev_b", G.INDEPENDENT_HUMAN, "person_2", "t1")
    assert r.to_dict()["independent_human_reviewers"] == 2


def test_19_model_assisted_reviewers_do_not_count_as_independent():
    r = G.ReviewerRegistry()
    r.register("rev_a", G.INDEPENDENT_HUMAN, "person_1", "t0")
    r.register("auto_1", G.MODEL_ASSISTED, "pipeline", "t1")
    d = r.to_dict()
    assert d["reviewer_count"] == 2 and d["independent_human_reviewers"] == 1


def test_20_the_live_registry_has_no_reviewers():
    # The binding blocker, asserted rather than described.
    reg = json.load(open(os.path.join(HERE, "REVIEWER_REGISTRY.json"), encoding="utf-8"))
    assert reg["independent_human_reviewers"] == 0


# ============================================================ 5. contamination
def test_21_unverified_blocks_use_as_ground_truth():
    a = G.label_contamination_audit([], declared=None)
    assert not a["usable_as_ground_truth"]
    assert set(a["unverified"]) == set(G.CONTAMINATION_CHECKS)


def test_22_a_model_sourced_annotation_fails_the_audit():
    a = G.label_contamination_audit(
        [{"reviewer_id": "model_v1", "unit": "e1"}],
        declared={c: True for c in G.CONTAMINATION_CHECKS})
    assert a["checks"]["labels_not_generated_by_the_pipeline"] == "FAIL"
    assert not a["usable_as_ground_truth"]


def test_23_all_declared_clean_passes():
    a = G.label_contamination_audit(
        [{"reviewer_id": "rev_a"}], declared={c: True for c in G.CONTAMINATION_CHECKS})
    assert a["usable_as_ground_truth"]


# ============================================================ 6. agreement
def test_24_agreement_needs_two_reviewers():
    r = G.agreement_report("contact", {"a": {"e1": "CONTACT"}}, ["a"])
    assert r["status"] == G.NOT_MEASURED


def test_25_agreement_is_computed_with_kappa():
    per = {"a": {"e1": "CONTACT", "e2": "NO_CONTACT", "e3": "CONTACT"},
           "b": {"e1": "CONTACT", "e2": "NO_CONTACT", "e3": "NO_CONTACT"}}
    r = G.agreement_report("contact", per, ["a", "b"])
    assert r["status"] == "MEASURED"
    p = r["pairs"][0]
    # the output is rounded to 4dp, so the tolerance has to admit that
    assert p["units"] == 3 and abs(p["agreement"] - 2 / 3) < 1e-4
    assert p["disagreement_count"] == 1 and p["cohen_kappa"] is not None


def test_26_agreement_is_not_accuracy():
    per = {"a": {"e1": "CONTACT"}, "b": {"e1": "CONTACT"}}
    r = G.agreement_report("contact", per, ["a", "b"])
    assert "not accuracy" in r["what_this_is_not"]


def test_27_model_assisted_reviewers_are_excluded_from_agreement():
    per = {"a": {"e1": "CONTACT"}, "auto": {"e1": "CONTACT"}}
    r = G.agreement_report("contact", per, ["a"])       # only `a` is an independent human
    assert r["status"] == G.NOT_MEASURED


# ============================================================ 7. adjudication
def test_28_adjudication_preserves_both_originals():
    led = G.AdjudicationLedger()
    led.queue("contact", "e1", "CONTACT", "NO_CONTACT", "a", "b")
    led.adjudicate("e1", "CONTACT", "adj_1", "racket deflection visible at 4x",
                   "CONTACT_PROTOCOL#boundaries")
    rec = led.records[0]
    assert rec["label_a"] == "CONTACT" and rec["label_b"] == "NO_CONTACT"
    assert rec["adjudicated_label"] == "CONTACT" and rec["state"] == "ADJUDICATED"
    assert led.to_dict()["originals_preserved"] is True


def test_29_adjudicating_an_unqueued_unit_is_refused():
    led = G.AdjudicationLedger()
    try:
        led.adjudicate("nope", "CONTACT", "adj", "r", "p")
    except G.GroundTruthError:
        return
    raise AssertionError("an unqueued unit was adjudicated")


def test_30_no_disagreements_is_not_applicable_not_complete():
    assert G.AdjudicationLedger().to_dict()["state"] == "NOT_APPLICABLE"


# ============================================================ 8. adequacy and split
def test_31_adequacy_without_a_policy_is_refused_not_locked():
    a = G.adequacy_check({"physical_events": 100}, None)
    assert not a["adequate"]
    assert all(r["state"] == G.REFUSED_NOT_LOCKED for r in a["dimensions"].values())


def test_32_an_empty_corpus_fails_adequacy_whatever_the_minimum():
    a = G.adequacy_check({"physical_events": 0}, {d: 1 for d in G.ADEQUACY_DIMENSIONS})
    assert a["corpus_is_empty"] and not a["adequate"]
    assert "empty corpus" in a["empty_corpus_conclusion"]


def test_33_split_refuses_and_writes_no_manifest():
    s = G.build_split_or_refuse([], [], [], {"policy_locked": False}, 0)
    assert s["status"] == "REFUSED" and s["manifest_written"] is False
    kinds = {b["blocker"] for b in s["blockers"]}
    assert {"INSUFFICIENT_REVIEWERS", "NO_GROUND_TRUTH_EVENTS",
            "ADEQUACY_POLICY_NOT_LOCKED"} <= kinds


def test_34_contamination_alone_blocks_a_split():
    clips = [{"clip_id": f"c{i}", "session_id": f"s{i}"} for i in range(4)]
    s = G.build_split_or_refuse(clips, [{"clip_id": "c0"}], ["c0"],
                                {"policy_locked": True}, 2)
    assert s["status"] == "REFUSED"
    assert any(b["blocker"] == "SELECTION_CONTAMINATION" for b in s["blockers"])


def test_35_one_session_cannot_be_split_three_ways():
    # 848 clips from one published dataset are ONE session.
    clips = [{"clip_id": f"c{i}", "session_id": "only_session"} for i in range(50)]
    s = G.build_split_or_refuse(clips, [{"clip_id": "c0"}], [],
                                {"policy_locked": True}, 2)
    assert s["status"] == "REFUSED"
    assert any(b["blocker"] == "INSUFFICIENT_INDEPENDENT_SESSIONS" for b in s["blockers"])


def test_36_a_valid_split_builds_and_is_disjoint():
    clips = [{"clip_id": f"c{i}", "session_id": f"s{i % 3}"} for i in range(9)]
    events = [{"clip_id": f"c{i}"} for i in range(9)]
    s = G.build_split_or_refuse(clips, events, [], {"policy_locked": True}, 2)
    assert s["status"] == "BUILT"
    assert all(v == "PASS" for v in s["checks"].values())
    sets = s["clips_by_role"]
    assert not (set(sets[G.DEVELOPMENT]) & set(sets[G.FROZEN]))
    assert not (set(sets[G.VALIDATION]) & set(sets[G.FROZEN]))


def test_37_the_split_is_built_on_sessions_not_clips():
    clips = [{"clip_id": f"c{i}", "session_id": f"s{i % 3}"} for i in range(9)]
    s = G.build_split_or_refuse(clips, [{"clip_id": "c0"}], [], {"policy_locked": True}, 2)
    # every clip of a session lands in the same role
    for role, ids in s["clips_by_role"].items():
        sessions = {c["session_id"] for c in clips if c["clip_id"] in ids}
        assert len(sessions) <= 1, (role, sessions)


# ============================================================ 9. metrics
def test_38_matching_is_one_to_one():
    gt = [{"frame": 10}]
    pred = [{"frame": 10}, {"frame": 11}, {"frame": 12}]
    m = G.match_one_to_one(gt, pred, 5)
    assert m["tp"] == 1 and m["fp"] == 2, "one incident earned more than one true positive"


def test_39_ten_model_frames_are_one_event():
    gt = [{"frame": 100, "label": "CONTACT"}]
    pred = [{"frame": 100 + i} for i in range(10)]
    r = G.contact_metrics(gt, pred, tolerance_frames=10)
    assert r["tp"] == 1 and r["fp"] == 9


def test_40_matching_requires_a_declared_tolerance():
    try:
        G.match_one_to_one([{"frame": 1}], [{"frame": 1}], None)
    except G.GroundTruthError as exc:
        assert "never derived from how the model performs" in str(exc)
        return
    raise AssertionError("matching ran without a declared tolerance")


def test_41_contact_metrics_exclude_ambiguous_and_count_them():
    gt = [{"frame": 10, "label": "CONTACT"}, {"frame": 50, "label": "AMBIGUOUS"},
          {"frame": 90, "label": "NO_CONTACT"}]
    r = G.contact_metrics(gt, [{"frame": 10}], 3)
    assert r["positives"] == 1 and r["ambiguous"] == 1
    assert r["tp"] == 1 and r["fn"] == 0
    assert abs(r["ambiguity_rate"] - 1 / 3) < 1e-4   # reported at 4dp


def test_42_contact_with_no_positives_is_not_measured():
    r = G.contact_metrics([{"frame": 1, "label": "AMBIGUOUS"}], [], 3)
    assert r["status"] == G.NOT_MEASURED


def test_43_rally_metrics_need_declared_tolerance_and_iou():
    for args in ((None, 0.5), (10, None)):
        try:
            G.rally_metrics([], [], *args)
        except G.GroundTruthError:
            continue
        raise AssertionError(f"rally metrics ran with {args}")


def test_44_rally_iou_matching_and_boundary_error():
    gt = [{"start": 0, "end": 100}, {"start": 200, "end": 300}]
    pred = [{"start": 5, "end": 95}, {"start": 500, "end": 600}]
    r = G.rally_metrics(gt, pred, 10, 0.5)
    assert r["tp"] == 1 and r["fp"] == 1 and r["fn"] == 1
    assert r["start_boundary_error"]["mean"] == 5.0
    assert r["end_boundary_error"]["mean"] == 5.0


def test_45_over_and_under_segmentation_are_counted():
    gt = [{"start": 0, "end": 100}]
    pred = [{"start": 0, "end": 40}, {"start": 60, "end": 100}]
    r = G.rally_metrics(gt, pred, 10, 0.3)
    assert r["over_segmentation"] == 1


def test_46_attribution_separates_detection_from_identity():
    gt = [{"event_id": "e1", "label": "PLAYER_A"}, {"event_id": "e2", "label": "PLAYER_B"}]
    r = G.attribution_metrics(gt, {"e1": "PLAYER_A", "e2": "PLAYER_A"})
    assert r["correct"] == 1 and r["false_attributions"] == 1
    assert r["attribution_accuracy"] == 0.5 and r["false_attribution_rate"] == 0.5
    assert "never as a partial success" in r["separation_note"]


def test_47_attribution_abstention_is_not_a_false_attribution():
    gt = [{"event_id": "e1", "label": "PLAYER_A"}]
    r = G.attribution_metrics(gt, {"e1": "AMBIGUOUS"})
    assert r["abstained"] == 1 and r["false_attributions"] == 0
    assert r["attribution_accuracy"] is None      # nothing was attempted


def test_48_shot_classes_below_minimum_support_are_not_measured():
    gt = [{"event_id": f"e{i}", "label": "SMASH"} for i in range(3)]
    r = G.shot_metrics(gt, {f"e{i}": "SMASH" for i in range(3)}, minimum_per_class=5)
    assert r["per_class"]["SMASH"]["status"] == G.NOT_MEASURED
    assert r["status"] == G.NOT_MEASURED


def test_49_shot_macro_f1_ignores_unmeasured_classes():
    gt = [{"event_id": f"e{i}", "label": "SMASH"} for i in range(5)]
    gt += [{"event_id": f"d{i}", "label": "DROP"} for i in range(2)]
    pred = {**{f"e{i}": "SMASH" for i in range(5)}, **{f"d{i}": "DROP" for i in range(2)}}
    r = G.shot_metrics(gt, pred, minimum_per_class=5)
    assert r["per_class"]["SMASH"]["status"] == "MEASURED"
    assert r["per_class"]["DROP"]["status"] == G.NOT_MEASURED
    assert r["classes_measured"] == 1 and r["macro_f1"] == 1.0


def test_50_bootstrap_resamples_clips_not_events():
    r = G.clip_bootstrap({"c1": [1.0] * 50, "c2": [0.0] * 50})
    assert r["resampling_unit"] == "clip" and r["status"] == "MEASURED"
    assert r["ci_low"] is not None and r["ci_high"] is not None


def test_51_bootstrap_with_one_clip_is_not_measured():
    r = G.clip_bootstrap({"c1": [1.0, 0.0]})
    assert r["status"] == G.NOT_MEASURED


def test_52_bootstrap_warns_below_ten_clips():
    r = G.clip_bootstrap({f"c{i}": [float(i % 2)] for i in range(4)})
    assert "precision_warning" in r


# ============================================================ 10. policy and lock
def test_53_a_missing_policy_is_refused_not_locked():
    p = G.load_evaluation_policy(None)
    assert p["status"] == G.REFUSED_NOT_LOCKED
    assert "not an authority" in p["reason"]


def test_54_a_policy_without_an_authority_is_refused(tmp="_tmp_policy.json"):
    path = os.path.join(HERE, tmp)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"contact": {"precision_threshold": 0.9}}, f)
    try:
        p = G.load_evaluation_policy(path)
        assert p["status"] == G.REFUSED_NOT_LOCKED
        assert "no authority" in p["reason"]
    finally:
        os.remove(path)


def test_55_an_incomplete_policy_is_refused(tmp="_tmp_policy2.json"):
    path = os.path.join(HERE, tmp)
    doc = {"authority": {"kind": "NAMED_HUMAN_AUTHORITY", "name": "someone"},
           "contact": {"precision_threshold": 0.9}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    try:
        p = G.load_evaluation_policy(path)
        assert p["status"] == G.REFUSED_NOT_LOCKED
        assert p["missing_dimensions"]
    finally:
        os.remove(path)


def test_56_a_complete_authorised_policy_locks(tmp="_tmp_policy3.json"):
    doc = {"authority": {"kind": "NAMED_HUMAN_AUTHORITY", "name": "Dr Example"}}
    for domain, dims in G.POLICY_DIMENSIONS.items():
        doc[domain] = {d: 1 for d in dims}
    path = os.path.join(HERE, tmp)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    try:
        p = G.load_evaluation_policy(path)
        assert p["status"] == "LOCKED" and p["policy_digest"]
    finally:
        os.remove(path)


def test_57_an_incomplete_lock_is_not_locked():
    lk = G.build_lock(dataset_digest=None)
    assert lk["state"] == "INCOMPLETE" and lk["missing_fields"]


def test_58_a_complete_lock_locks_and_detects_a_change():
    fields = {k: f"v_{k}" for k in G.LOCK_FIELDS}
    lk = G.build_lock(**fields)
    assert lk["state"] == "LOCKED"
    assert G.verify_lock(lk, fields)["ok"]
    changed = dict(fields)
    changed["model_checkpoint_digest"] = "different"
    v = G.verify_lock(lk, changed)
    assert not v["ok"] and v["mismatches"][0]["field"] == "model_checkpoint_digest"


def test_59_every_lock_field_is_compared():
    fields = {k: f"v_{k}" for k in G.LOCK_FIELDS}
    lk = G.build_lock(**fields)
    for k in G.LOCK_FIELDS:
        alt = dict(fields)
        alt[k] = "CHANGED"
        assert not G.verify_lock(lk, alt)["ok"], k


# ============================================================ 11. frozen guard
def test_60_a_refusal_costs_no_budget():
    led = G.FrozenAccessLedger()
    r = led.open_once("e1", {"lock_valid": False}, "t0")
    assert not r["opened"] and led.opened == 0 and r["remaining"] == 1
    assert led.to_dict()["refusal_count"] == 1


def test_61_all_preconditions_true_opens_exactly_once():
    led = G.FrozenAccessLedger()
    pre = G.frozen_preconditions(True, True, True, True, True, 0)
    assert led.open_once("e1", pre, "t0")["opened"] is True
    assert led.opened == 1
    pre2 = G.frozen_preconditions(True, True, True, True, True, led.opened)
    second = led.open_once("e2", pre2, "t1")
    assert not second["opened"], "the frozen data opened twice"


def test_62_a_second_attempt_refuses_even_with_perfect_preconditions():
    led = G.FrozenAccessLedger({"opened": 1})
    r = led.open_once("e2", G.frozen_preconditions(True, True, True, True, True, 0), "t")
    assert not r["opened"] and "budget" in json.dumps(r["record"]["failed_checks"])


def test_63_preconditions_are_checked_before_the_budget():
    # A broken setup must not spend the look it never used.
    led = G.FrozenAccessLedger()
    led.open_once("e1", {"lock_valid": False, "policy_locked": False}, "t")
    assert led.opened == 0
    assert led.open_once("e2", G.frozen_preconditions(True, True, True, True, True, 0),
                         "t2")["opened"] is True


def test_64_there_is_no_override_flag():
    src = open(G.__file__, encoding="utf-8").read()
    body = src[src.index("class FrozenAccessLedger"):]
    for token in ("force", "override", "rerun", "bypass"):
        assert f"{token}=" not in body and f'"{token}"' not in body, token
    assert "no_override_exists" in G.FrozenAccessLedger().to_dict()


def test_65_the_six_preconditions_are_declared():
    assert G.FROZEN_PRECONDITION_ORDER == (
        "lock_valid", "provenance_clean", "split_valid", "annotation_independent",
        "policy_locked", "access_count_zero")


def test_66_the_real_frozen_budget_is_unspent():
    # Synthetic fixtures above construct their own ledgers. The repository's single real
    # look must still be available.
    p = os.path.join(HERE, "FROZEN_EVALUATION_ACCESS_LOG.json")
    if not os.path.exists(p):
        return
    log = json.load(open(p, encoding="utf-8"))
    assert log["opened"] == 0, "the real frozen budget was consumed by a test"
    assert log["remaining"] == 1


# ============================================================ 12. decisions
def test_67_no_policy_means_refused_not_locked():
    d = G.layer_decision("contact", None, None)
    assert d["state"] == G.REFUSED_NOT_LOCKED


def test_68_no_ground_truth_means_not_measured():
    d = G.layer_decision("contact", {"status": G.NOT_MEASURED}, {"some": "policy"})
    assert d["state"] == G.NOT_MEASURED


def test_69_a_downstream_layer_is_not_promoted_by_an_upstream_pass():
    d = G.layer_decision("shot", {"status": G.NOT_MEASURED}, {"p": 1},
                         upstream_states={"contact": G.VALIDATED,
                                          "attribution": G.NOT_MEASURED})
    assert d["state"] != G.VALIDATED
    assert d["unvalidated_dependencies"] == ["attribution"]


def test_70_semantic_output_is_capped_by_unvalidated_dependencies():
    d = G.layer_decision("match_analytics", {"status": G.NOT_MEASURED}, {"p": 1},
                         upstream_states={"rally": G.VALIDATED,
                                          "attribution": G.NOT_MEASURED})
    assert d["semantic_outputs_capped_by"] == ["attribution"]
    assert "whatever its own score" in d["dependency_rule"]


# ============================================================ 13. live artefacts
def test_71_the_live_split_refused():
    p = os.path.join(HERE, "EVALUATION_SPLIT_MANIFEST.json")
    if not os.path.exists(p):
        return
    m = json.load(open(p, encoding="utf-8"))
    assert m["status"] == "REFUSED" and m["manifest_written"] is False


def test_72_no_fake_frozen_manifest_exists():
    p = os.path.join(HERE, "EVALUATION_SPLIT_MANIFEST.json")
    if not os.path.exists(p):
        return
    m = json.load(open(p, encoding="utf-8"))
    assert not m.get("clips_by_role"), "a frozen manifest was written despite refusal"


def test_73_the_four_protocols_exist_and_forbid_seeing_model_output():
    for name in ("CONTACT", "RALLY", "ATTRIBUTION", "SHOT"):
        p = os.path.join(HERE, f"ANNOTATION_PROTOCOL_{name}.md")
        assert os.path.exists(p), name
        text = open(p, encoding="utf-8").read()
        assert "MUST NOT see model output" in text, name


def test_74_the_shot_protocol_refuses_directory_names_as_labels():
    text = open(os.path.join(HERE, "ANNOTATION_PROTOCOL_SHOT.md"),
                encoding="utf-8").read()
    assert "Directory names are not labels" in text


def test_75_no_evaluation_reports_a_metric_it_did_not_measure():
    for name in ("CONTACT_EVALUATION.json", "RALLY_EVALUATION.json",
                 "ATTRIBUTION_EVALUATION.json", "SHOT_EVALUATION.json"):
        p = os.path.join(HERE, name)
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding="utf-8"))
        assert d["status"] == G.NOT_MEASURED, name
        assert d["metrics"] is None, name


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "ground_truth_workflow")
