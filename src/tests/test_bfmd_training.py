"""
The BFMD training pipeline: audit, review, taxonomy, features, leakage, splits, gates.

THE TWO FAILURES THESE TESTS EXIST TO CATCH
    A gate that opens by accident lets unapproved data into training. A gate that CANNOT
    be opened by any input is worse: the closed state looks correct forever, so every
    check of today's answer passes while the pipeline is permanently dead. This
    repository has hit the second four times, so all fifteen readiness conditions are
    driven to BOTH positions, and each is closed ALONE to prove it reads its own evidence.

AND THE NUMBER THAT FLATTERS
    A complete feature vector exists on the project event NEAREST each annotation,
    whatever the alignment. Attaching it regardless would report 1,139 trainable vectors
    where 915 are uniquely attributable and the audited set is 759. test_36 and test_37
    pin the two exclusions that produce the honest number, because the error would have
    made the corpus look larger in exactly the direction everyone wants.
"""
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from bfmd_training import audit, features, gates, leakage, review, splits, taxonomy

ARTIFACTS = os.path.join(HERE, "artifacts")

_PASSED = []
_FAILED = []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def _sample(**kw):
    base = {"source_match_id": "M1", "source_rally_grouping_key": "g1:r0",
            "source_shot_id": "s1", "source_hit_frame": 100, "source_label": "lift",
            "player_name": "A Player", "mapping_status": "NOT_AUTHORISED",
            "contact_match_status": "EXACT_MATCH"}
    base.update(kw)
    return base


# ==================================================================== 1. audit
@check("test_01_sample_ids_are_content_derived_and_stable")
def _t01():
    """
    Row-order ids rename every sample when the corpus is re-read in a different order,
    and a split manifest written against the old numbering then points at other strokes.
    """
    first = audit.sample_id("M1", "s1", 100)
    assert first == audit.sample_id("M1", "s1", 100)
    assert first != audit.sample_id("M1", "s1", 101)
    assert first != audit.sample_id("M2", "s1", 100)
    assert first.startswith(audit.SAMPLE_ID_PREFIX)


@check("test_02_nothing_is_deleted_by_the_audit")
def _t02():
    rows = [_sample(source_shot_id="a"), _sample(source_shot_id="b", player_name=None),
            _sample(source_shot_id="c", source_label=None)]
    built = audit.build_samples(rows, [], {"M1": {}})
    assert built["reconciles"], built
    assert built["sample_count"] + built["quarantined_count"] == len(rows)
    assert built["quarantined_count"] == 2, built


@check("test_03_quarantine_records_the_reason_rather_than_dropping_the_row")
def _t03():
    built = audit.build_samples([_sample(source_shot_id="x", player_name=None)], [],
                                {"M1": {}})
    assert built["quarantined_count"] == 1
    reasons = built["quarantined"][0]["quarantine_reasons"]
    assert "MISSING_PLAYER_IDENTIFIER" in reasons, reasons
    assert all(r in audit.QUARANTINE_REASONS for r in reasons), reasons


@check("test_04_a_missing_video_is_a_quarantine_reason_not_a_silent_pass")
def _t04():
    built = audit.build_samples([_sample(source_shot_id="x")], [], {})
    assert "MISSING_VIDEO_REFERENCE" in built["quarantined"][0]["quarantine_reasons"]


@check("test_05_the_near_duplicate_window_must_be_supplied")
def _t05():
    """
    A threshold is policy. A default in the signature would decide policy in the least
    visible place it can be decided.
    """
    import inspect
    sig = inspect.signature(audit.near_duplicates)
    assert sig.parameters["window_frames"].default is inspect.Parameter.empty
    sig2 = inspect.signature(leakage.player_disjoint_possible)
    assert sig2.parameters["partitions"].default is inspect.Parameter.empty
    rows = [dict(_sample(source_shot_id="a"), sample_id="1", contact_frame=100),
            dict(_sample(source_shot_id="b"), sample_id="2", contact_frame=108),
            dict(_sample(source_shot_id="c"), sample_id="3", contact_frame=400)]
    assert audit.near_duplicates(rows, 15)["pair_count"] == 1
    assert audit.near_duplicates(rows, 5)["pair_count"] == 0


# ==================================================================== 2. review
@check("test_06_a_decision_requires_a_named_reviewer_and_a_named_label")
def _t06():
    record = review.build_queue([dict(_sample(), sample_id="s")], "t/1", 15)[0]
    for reviewer, decision, label in ((None, review.APPROVED, "SERVE_LOW"),
                                      ("", review.APPROVED, "SERVE_LOW"),
                                      ("dr.x", review.APPROVED, None),
                                      ("dr.x", "RUBBER_STAMPED", "SERVE_LOW")):
        try:
            review.record_decision(record, reviewer, decision, "t", None, label)
        except review.ReviewError:
            continue
        raise AssertionError(f"accepted {reviewer!r}/{decision!r}/{label!r}")


@check("test_07_a_recorded_approval_actually_records_the_label")
def _t07():
    """The OPEN direction. A workflow nobody can complete is not a workflow."""
    record = review.build_queue([dict(_sample(), sample_id="s")], "t/1", 15)[0]
    done = review.record_decision(record, "dr.lee", review.APPROVED, "2026-01-01",
                                  "clear low serve", "SERVE_LOW")
    assert done["review_status"] == review.APPROVED
    assert done["approved_training_label"] == "SERVE_LOW"
    assert done["mapping_status"] == review.APPROVED
    assert done["reviewer_id"] == "dr.lee"
    cleared = review.approved_for_training([done])
    assert cleared["approved_sample_count"] == 1, cleared


@check("test_08_all_three_approval_conditions_are_required_independently")
def _t08():
    base = {"sample_id": "s", "mapping_status": review.APPROVED,
            "approved_training_label": "SERVE_LOW", "review_status": review.APPROVED}
    assert review.approved_for_training([base])["approved_sample_count"] == 1
    for field, value in (("mapping_status", "NOT_AUTHORISED"),
                         ("approved_training_label", None),
                         ("review_status", review.PENDING)):
        weakened = dict(base, **{field: value})
        assert review.approved_for_training([weakened])["approved_sample_count"] == 0, \
            f"{field} was not required"


@check("test_09_reviewer_disagreement_becomes_conflict_and_is_never_tie_broken")
def _t09():
    disagree_status = [
        {"sample_id": "s", "review_status": review.APPROVED, "reviewer_id": "a",
         "approved_training_label": "SERVE_LOW"},
        {"sample_id": "s", "review_status": review.REJECTED, "reviewer_id": "b",
         "approved_training_label": None}]
    out = review.reconcile(disagree_status)
    assert out["resolved_status"]["s"] == review.CONFLICT
    assert out["unresolved_label_conflicts"] == 1
    # agreeing on APPROVED while naming DIFFERENT labels is not agreement
    disagree_label = [
        {"sample_id": "s", "review_status": review.APPROVED, "reviewer_id": "a",
         "approved_training_label": "SERVE_LOW"},
        {"sample_id": "s", "review_status": review.APPROVED, "reviewer_id": "b",
         "approved_training_label": "SERVE_FLICK"}]
    assert review.reconcile(disagree_label)["resolved_status"]["s"] == review.CONFLICT
    # genuine agreement resolves
    agree = [dict(d, approved_training_label="SERVE_LOW") for d in disagree_label]
    assert review.reconcile(agree)["resolved_status"]["s"] == review.APPROVED


@check("test_10_the_queue_proposes_a_spelling_not_a_mapping")
def _t10():
    built = audit.build_samples([_sample(source_label="Lift")], [], {"M1": {}})
    row = review.build_queue(built["samples"], "t/1", 15)[0]
    assert row["existing_label"] == "Lift"
    assert row["proposed_normalised_label"] == "lift"
    assert row["approved_training_label"] is None
    assert row["review_status"] == review.PENDING
    assert row["frame_range"] == [85, 115]


# ==================================================================== 3-4. taxonomy
@check("test_11_a_partially_approved_taxonomy_is_refused")
def _t11():
    serve = taxonomy.scaffold_serve()
    serve["approved"] = True
    for cls in serve["classes"][:2]:
        cls["reviewer_approval"] = True
    out = taxonomy.validate(serve, taxonomy.scaffold_defence(),
                            taxonomy.scaffold_defence_mapping({}))
    assert out["serve_taxonomy_approved"] is False
    assert any("PARTIALLY approved" in p for p in out["problems"]), out["problems"]
    # and fully approved passes, so the gate is not sealed
    for cls in serve["classes"]:
        cls["reviewer_approval"] = True
    out2 = taxonomy.validate(serve, taxonomy.scaffold_defence(),
                             taxonomy.scaffold_defence_mapping({}))
    assert out2["serve_taxonomy_approved"] is True, out2["problems"]


@check("test_12_the_defence_axis_must_be_one_of_the_named_options")
def _t12():
    defence = taxonomy.scaffold_defence()
    defence["approved"] = True
    for cls in defence["classes"]:
        cls["reviewer_approval"] = True
    for axis in (None, "", "ANYTHING", "yes", "response_to_attack"):
        defence["axis_selected"] = axis
        out = taxonomy.validate(taxonomy.scaffold_serve(), defence,
                                taxonomy.scaffold_defence_mapping({}))
        assert out["defence_definition_approved"] is False, axis
    for axis in taxonomy.DEFENCE_AXES:
        defence["axis_selected"] = axis
        out = taxonomy.validate(taxonomy.scaffold_serve(), defence,
                                taxonomy.scaffold_defence_mapping({}))
        assert out["defence_definition_approved"] is True, axis


@check("test_13_the_chinese_labels_are_preserved_and_unmapped")
def _t13():
    mapping = taxonomy.scaffold_defence_mapping(
        {"防守回挑": 871, "防守回抽": 807})
    sources = [e["source_label"] for e in mapping["entries"]]
    assert "防守回挑" in sources and "防守回抽" in sources
    for entry in mapping["entries"]:
        assert entry["source_label_preserved_verbatim"] is True
        assert entry["approved_project_class"] is None, entry
        assert entry["proposed_project_class"] is None, entry
        assert entry["reviewer_decision"] is None
        assert entry["mapping_status"] == "NOT_AUTHORISED"
        assert entry["proposed_english_gloss"]           # a gloss exists
    assert mapping["entries"][0]["occurrences_in_external_corpus"] == 871
    assert mapping["approved"] is False


@check("test_14_every_drafted_class_carries_every_required_field")
def _t14():
    for scaffold in (taxonomy.scaffold_serve(), taxonomy.scaffold_defence()):
        for cls in scaffold["classes"]:
            missing = [f for f in taxonomy.CLASS_FIELDS if f not in cls]
            assert not missing, (cls.get("class_id"), missing)
            assert cls["reviewer_approval"] is None
            assert cls["inclusion_criteria"] and cls["exclusion_criteria"]
        assert scaffold["approved"] is False
        assert scaffold["approved_class_count"] == 0


# ==================================================================== 5. features
@check("test_15_the_schema_is_imported_from_production_not_restated")
def _t15():
    from streamlit_app.services import stroke_training_set_service as TS
    schema = features.production_schema()
    assert schema["feature_names"] == list(TS.feature_schema()["feature_names"])
    assert schema["feature_count"] == 19, schema["feature_count"]
    source = io.open(os.path.join(HERE, "bfmd_training", "features.py"),
                     encoding="utf-8").read()
    assert "feature_schema()" in source


@check("test_16_incomplete_and_invalid_vectors_are_different_failures")
def _t16():
    names = features.production_schema()["feature_names"]
    complete = {n: 1.0 for n in names}
    assert features.validate_vector(complete, names)["complete"] is True
    missing = dict(complete)
    missing.pop(names[0])
    out = features.validate_vector(missing, names)
    assert out["complete"] is False and out["invalid"] is False, out
    assert out["missing_count"] == 1
    for bad in (float("nan"), float("inf")):
        broken = dict(complete, **{names[0]: bad})
        result = features.validate_vector(broken, names)
        assert result["invalid"] is True and result["complete"] is False, bad
    text = dict(complete, **{names[0]: "fast"})
    assert features.validate_vector(text, names)["non_numeric"] == [names[0]]
    assert features.validate_vector(None, names)["missing_count"] == 19


@check("test_17_a_none_is_missing_and_never_a_measurement")
def _t17():
    names = features.production_schema()["feature_names"]
    nulled = {n: (None if n == names[0] else 1.0) for n in names}
    out = features.validate_vector(nulled, names)
    assert names[0] in out["missing"], out
    assert out["complete"] is False


@check("test_18_allowed_ranges_and_normalization_are_not_invented")
def _t18():
    names = features.production_schema()["feature_names"]
    schema = features.build_schema([{n: 0.5 for n in names}], "v/1")
    assert len(schema["features"]) == 19
    for record in schema["features"]:
        for field in ("feature_name", "feature_index", "data_type", "unit",
                      "minimum_allowed_value", "maximum_allowed_value",
                      "missing_value_policy", "normalization_policy",
                      "feature_generation_version"):
            assert field in record, (record.get("feature_name"), field)
        assert record["minimum_allowed_value"] == features.NOT_ESTABLISHED
        assert record["maximum_allowed_value"] == features.NOT_ESTABLISHED
        assert record["normalization_policy"] == features.NOT_ESTABLISHED
        assert record["missing_value_policy"] == features.MISSING_VALUE_POLICY
    assert [r["feature_index"] for r in schema["features"]] == list(range(19))
    assert [r["feature_name"] for r in schema["features"]] == list(names)


# ==================================================================== 6. leakage
@check("test_19_player_disjoint_feasibility_is_reachable_in_both_directions")
def _t19():
    joined = {"m1": {"p1", "p2"}, "m2": {"p2", "p3"}, "m3": {"p3", "p1"}}
    out = leakage.player_disjoint_possible(joined, 3)
    assert out["possible"] is False and out["components"] == 1, out
    separate = {"m%d" % i: {"p%d" % i} for i in range(3)}
    out2 = leakage.player_disjoint_possible(separate, 3)
    assert out2["possible"] is True and out2["components"] == 3, out2
    assert leakage.player_disjoint_possible(separate, 4)["possible"] is False


@check("test_20_pairwise_overlap_is_reported_per_partition_pair")
def _t20():
    samples = [{"match_id": "m1", "player_name": "A"},
               {"match_id": "m2", "player_name": "A"},
               {"match_id": "m3", "player_name": "B"}]
    assignment = {"m1": "TRAIN", "m2": "TEST", "m3": "VALIDATION"}
    out = leakage.pairwise_overlap(samples, assignment, "player_name")
    assert out["pairs"]["train_test"]["overlap_count"] == 1
    assert out["pairs"]["train_test"]["clean"] is False
    assert out["pairs"]["train_validation"]["clean"] is True
    assert out["any_overlap"] is True
    clean = leakage.pairwise_overlap(
        [{"match_id": "m1", "player_name": "A"},
         {"match_id": "m2", "player_name": "B"}],
        {"m1": "TRAIN", "m2": "TEST"}, "player_name")
    assert clean["any_overlap"] is False


@check("test_21_match_disjoint_alone_is_not_reported_as_leakage_safe")
def _t21():
    """
    The specific false conclusion. Matches do not overlap here and a player does, and
    the report must not come back clean.
    """
    samples = [{"match_id": "m1", "player_name": "A",
                "source_video": "m1", "source_rally_grouping_key": "g1:r0",
                "contact_frame": 10, "sample_id": "s1"},
               {"match_id": "m2", "player_name": "A",
                "source_video": "m2", "source_rally_grouping_key": "g1:r1",
                "contact_frame": 900, "sample_id": "s2"}]
    assignment = {"m1": "TRAIN", "m2": "TEST"}
    out = leakage.analyse(samples, assignment, {"m1": {"a"}, "m2": {"a"}}, {}, [],
                          1e-6, 15)
    assert out["levels"]["match"]["any_overlap"] is False, "matches do not overlap"
    assert out["levels"]["player"]["any_overlap"] is True
    assert out["leakage_checks_passed"] is False, "match-disjoint was taken as safe"
    assert out["UNSEEN_PLAYER_GENERALIZATION"] == leakage.NOT_MEASURABLE


@check("test_22_near_duplicate_vectors_and_temporal_neighbours_are_detected")
def _t22():
    names = ["a", "b"]
    vectors = {"s1": {"a": 1.0, "b": 2.0}, "s2": {"a": 1.0, "b": 2.0},
               "s3": {"a": 9.0, "b": 9.0}, "s4": {"a": 1.0}}
    out = leakage.near_duplicate_vector_pairs(vectors, names, 1e-6)
    assert out["pair_count"] == 1, out
    assert out["not_compared"] == 1, "an incomplete vector has no distance"
    samples = [{"match_id": "m", "contact_frame": 100, "sample_id": "s1"},
               {"match_id": "m", "contact_frame": 105, "sample_id": "s2"}]
    crossing = leakage.temporal_neighbours(samples, {"m": "TRAIN"}, 15)
    assert crossing["crossing_pair_count"] == 0, "same partition is not leakage"


# ==================================================================== 7. splits
@check("test_23_the_split_is_deterministic_under_re_ordering")
def _t23():
    samples = [{"match_id": "m%d" % (i % 5), "player_name": "p%d" % i}
               for i in range(50)]
    players = {"m%d" % i: {"p%d" % i} for i in range(5)}
    first = splits.propose(samples, players, 7)
    second = splits.propose(list(reversed(samples)), players, 7)
    assert first["assignment"] == second["assignment"], "input order changed the split"
    assert splits.propose(samples, players, 8)["seed"] == 8


@check("test_24_the_split_reports_player_disjointness_separately_from_grouping")
def _t24():
    samples = [{"match_id": "m1", "player_name": "A"},
               {"match_id": "m2", "player_name": "A"},
               {"match_id": "m3", "player_name": "B"}]
    shared = splits.propose(samples, {"m1": {"a"}, "m2": {"a"}, "m3": {"b"}}, 1)
    assert shared["split_unit"] == "match"
    assert shared["player_disjoint"] is False
    assert "a" in shared["players_in_more_than_one_partition"]
    clean = splits.propose(samples, {"m1": {"a"}, "m2": {"b"}, "m3": {"c"}}, 1)
    assert clean["player_disjoint"] is True, clean


@check("test_25_the_approval_record_is_always_unapproved")
def _t25():
    """No argument makes this return true. Approval is a human edit of the file."""
    record = splits.approval_record(
        {"player_disjoint": True, "seed": 1, "split_unit": "match"},
        {"leakage_checks_passed": True}, [])
    assert record["approved"] is False, record
    assert record["reviewer_id"] == ""
    assert record["review_timestamp"] == ""
    for field in ("approved", "split_strategy", "player_disjoint",
                  "leakage_checks_passed", "reviewer_id", "review_timestamp",
                  "limitations"):
        assert field in record, field


# ==================================================================== 8. gates
_ALL_OPEN = {
    "registered_domain_reviewers": 1,
    "serve_taxonomy_approved": True,
    "defence_definition_approved": True,
    "defensive_label_mappings_approved": True,
    "related_labels_reviewed": True,
    "missing_video_policy_verified": True,
    "duplicate_handling_verified": True,
    "player_overlap_reported": True,
    "split_approved": True,
    "leakage_checks_passed": True,
    "feature_vectors_verified": True,
    "approved_training_samples": 10,
    "complete_feature_vectors": 10,
    "invalid_feature_vectors": 0,
    "unresolved_label_conflicts": 0,
    "training_eligible_samples": 10,
}

_CLOSERS = {
    "registered_domain_reviewer_exists": {"registered_domain_reviewers": 0},
    "serve_taxonomy_approved": {"serve_taxonomy_approved": False},
    "defence_definition_approved": {"defence_definition_approved": False},
    "defensive_label_mappings_approved": {"defensive_label_mappings_approved": False},
    "related_labels_reviewed": {"related_labels_reviewed": False},
    "missing_video_policy_verified": {"missing_video_policy_verified": False},
    "duplicate_handling_verified": {"duplicate_handling_verified": False},
    "player_overlap_reported": {"player_overlap_reported": False},
    "valid_split_approved": {"leakage_checks_passed": False},
    "feature_vectors_verified": {"feature_vectors_verified": False},
    "no_invalid_feature_vectors": {"invalid_feature_vectors": 1},
    "no_unresolved_label_conflicts": {"unresolved_label_conflicts": 1},
    "training_eligible_samples_positive": {"training_eligible_samples": 0},
}


@check("test_26_all_fifteen_conditions_can_be_true_at_once")
def _t26():
    out = gates.evaluate(_ALL_OPEN)
    assert out["all_passed"] is True, out["blocked"]
    assert out["passed"] == out["total"] == 15
    assert out["status"] == gates.PERMITTED
    assert gates.training_permitted(out) is True


@check("test_27_an_empty_state_fails_closed_on_every_condition_that_asserts_something")
def _t27():
    """
    Thirteen of the fifteen block. The other two - "no invalid vectors" and "no
    unresolved conflicts" - are genuinely TRUE of an empty corpus, because there are
    none of either. That is a vacuous pass, and it is safe only because it can never
    stand alone: the positive conditions (approved samples > 0, eligible samples > 0)
    block, so the set as a whole still fails closed. This test pins that reasoning, so a
    later change that removes the positive conditions cannot make an empty corpus
    trainable.
    """
    out = gates.evaluate({})
    assert out["status"] == gates.BLOCKED
    assert gates.training_permitted(out) is False
    vacuous = {"no_invalid_feature_vectors", "no_unresolved_label_conflicts"}
    passing = {c for c in gates.ALL_CONDITIONS if out["conditions"][c]}
    assert passing == vacuous, passing
    assert out["blocked_count"] == 13, out["blocked"]
    for positive in ("approved_training_samples_positive",
                     "training_eligible_samples_positive",
                     "feature_vectors_match_approved_samples"):
        assert out["conditions"][positive] is False, positive


@check("test_28_each_condition_closes_on_its_own_evidence_alone")
def _t28():
    """
    Fifteen conditions reading one shared boolean would satisfy test_26 and test_27 and
    fail only here.
    """
    for condition, closer in _CLOSERS.items():
        out = gates.evaluate({**_ALL_OPEN, **closer})
        closed = [c for c in gates.ALL_CONDITIONS if not out["conditions"][c]]
        assert closed == [condition], (
            f"closing {condition} also closed {[c for c in closed if c != condition]}"
            if len(closed) > 1 else f"{condition} did not close")


@check("test_29_approved_samples_and_complete_vectors_must_be_EQUAL")
def _t29():
    """
    A sample approved for training whose vector is incomplete would be trained on a
    vector somebody had to fill in, so ">=" is not good enough.
    """
    fewer = gates.evaluate({**_ALL_OPEN, "complete_feature_vectors": 9})
    assert fewer["conditions"]["feature_vectors_match_approved_samples"] is False
    more = gates.evaluate({**_ALL_OPEN, "complete_feature_vectors": 11})
    assert more["conditions"]["feature_vectors_match_approved_samples"] is False, \
        "more complete vectors than approved samples was accepted"
    zero = gates.evaluate({**_ALL_OPEN, "approved_training_samples": 0,
                           "complete_feature_vectors": 0})
    assert zero["conditions"]["feature_vectors_match_approved_samples"] is False, \
        "0 == 0 opened the gate"
    assert zero["conditions"]["approved_training_samples_positive"] is False


@check("test_30_the_split_gate_needs_approval_AND_clean_leakage")
def _t30():
    assert gates.evaluate({**_ALL_OPEN, "split_approved": False}
                          )["conditions"]["valid_split_approved"] is False
    assert gates.evaluate({**_ALL_OPEN, "leakage_checks_passed": False}
                          )["conditions"]["valid_split_approved"] is False


# ==================================================================== 9. live pipeline
@check("test_31_the_live_pipeline_is_blocked_and_trains_nothing")
def _t31():
    from bfmd_training import pipeline
    result = pipeline.run(write=False)
    evaluation = result["gates"]
    assert evaluation["all_passed"] is False
    assert evaluation["status"] == gates.BLOCKED
    assert evaluation["first_blocking_condition"] == "registered_domain_reviewer_exists"
    assert evaluation["observed"]["approved_training_samples"] == 0
    assert evaluation["observed"]["training_eligible_samples"] == 0
    assert result["split"]["player_disjoint"] is False
    assert result["leakage"]["UNSEEN_PLAYER_GENERALIZATION"] == leakage.NOT_MEASURABLE
    assert result["split_approval"]["approved"] is False
    from streamlit_app.services import stroke_model_training_service as MT
    assert MT.fit_calls() == 0, MT.fit_calls()


@check("test_32_the_cli_exits_non_zero_while_blocked")
def _t32():
    run = subprocess.run([sys.executable, "-m", "bfmd_training.pipeline", "--gates",
                          "--quiet"], cwd=HERE, capture_output=True, text=True,
                         env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    assert run.returncode == 1, (run.returncode, run.stderr[-400:])
    summary = json.loads(run.stdout)
    assert summary["STATUS"] == "TRAINING_BLOCKED"
    assert summary["training_started"] is False
    assert summary["player_disjoint"] is False


@check("test_33_no_model_directory_was_created")
def _t33():
    """
    An empty `best_model/` is indistinguishable from a failed training run, and a reader
    who finds one will reasonably assume a model exists.
    """
    assert not os.path.exists(os.path.join(ARTIFACTS, "stroke_classifier")), \
        "a model directory exists while training is blocked"
    source = io.open(os.path.join(HERE, "bfmd_training", "pipeline.py"),
                     encoding="utf-8").read()
    for forbidden in (".fit(", "sklearn", "torch", "xgboost", "lightgbm"):
        assert forbidden not in source, forbidden


@check("test_34_written_artifacts_carry_no_scanned_rally_key")
def _t34():
    """
    A quoted rally key in any .json/.csv under the repository is read by
    `rally_corpus.scan_for_rally_labels` as candidate project rally ground truth, and two
    other test modules fail. The artefact is fixed, never the scanner.
    """
    from bfmd_training import pipeline
    paths = []
    for root, _dirs, names in os.walk(ARTIFACTS):
        paths += [os.path.join(root, n) for n in names]
    offenders = pipeline._assert_no_rally_keys(paths)
    assert not offenders, offenders


@check("test_35_the_artifacts_on_disk_state_the_blocked_status")
def _t35():
    readiness = json.load(io.open(
        os.path.join(ARTIFACTS, "bfmd_training_readiness.json"), encoding="utf-8"))
    assert readiness["status"] == "TRAINING_BLOCKED"
    assert readiness["training_started"] is False
    assert readiness["fit_calls"] == 0
    approval = json.load(io.open(
        os.path.join(ARTIFACTS, "splits", "split_approval.json"), encoding="utf-8"))
    assert approval["approved"] is False
    for name in ("serve_taxonomy_v1.json", "defence_taxonomy_v1.json",
                 "defence_label_mapping_v1.json"):
        doc = json.load(io.open(os.path.join(ARTIFACTS, "taxonomy", name),
                                encoding="utf-8"))
        assert doc.get("approved") is False, name


# ============================================ 10. the number that would have flattered
@check("test_36_a_vector_is_withheld_when_the_annotation_does_not_align")
def _t36():
    """
    Every candidate carries its NEAREST project event whatever the alignment. Attaching
    that event's features to an UNMATCHED or AMBIGUOUS annotation labels one stroke with
    another stroke's measurements, and the count of complete vectors grows in exactly
    the direction everyone wants it to.
    """
    from bfmd_training import pipeline
    names = features.production_schema()["feature_names"]
    complete = {n: 1.0 for n in names}

    class _FakeEvents:
        EXACT_MATCH = "EXACT_MATCH"
        WITHIN_ALLOWED_WINDOW = "WITHIN_ALLOWED_WINDOW"

        @staticmethod
        def project_events(match):
            return [{"event_id": "e1"}, {"event_id": "e2"}]

    index = {
        "aligned": {"source_match_id": "M", "project_contact_event_id": "e1",
                    "contact_match_status": "EXACT_MATCH"},
        "unmatched": {"source_match_id": "M", "project_contact_event_id": "e2",
                      "contact_match_status": "UNMATCHED"},
        "ambiguous": {"source_match_id": "M", "project_contact_event_id": "e2",
                      "contact_match_status": "AMBIGUOUS"},
    }
    saved = sys.modules.get("streamlit_app.services.bfmd_dataset_service")
    import streamlit_app.services.bfmd_dataset_service as DS
    import streamlit_app.services.stroke_dataset_service as SDS
    real_events, real_vector = DS.project_events, SDS.feature_vector
    try:
        DS.project_events = _FakeEvents.project_events
        SDS.feature_vector = lambda event: dict(complete)
        out = pipeline.load_vectors(index)
    finally:
        DS.project_events, SDS.feature_vector = real_events, real_vector
        if saved is not None:
            sys.modules["streamlit_app.services.bfmd_dataset_service"] = saved

    assert out["vectors"]["aligned"] == complete
    assert out["vectors"]["unmatched"] == {}, "an unmatched annotation got features"
    assert out["vectors"]["ambiguous"] == {}, "an ambiguous annotation got features"
    withheld = out["complete_vectors_withheld_unaligned"]
    assert withheld.get("UNMATCHED") == 1 and withheld.get("AMBIGUOUS") == 1, withheld
    assert out["withheld_total"] == 2


@check("test_37_a_contested_event_gives_its_features_to_neither_annotation")
def _t37():
    """
    Two annotations aligning with one event is a duplicate-contact collision. Ownership
    is ENG-001, open and unowned, so picking one would decide an engineering question by
    implementation and training on both would teach one vector two labels.
    """
    from bfmd_training import pipeline
    names = features.production_schema()["feature_names"]
    complete = {n: 1.0 for n in names}
    index = {
        "a": {"source_match_id": "M", "project_contact_event_id": "shared",
              "contact_match_status": "EXACT_MATCH"},
        "b": {"source_match_id": "M", "project_contact_event_id": "shared",
              "contact_match_status": "WITHIN_ALLOWED_WINDOW"},
        "solo": {"source_match_id": "M", "project_contact_event_id": "own",
                 "contact_match_status": "EXACT_MATCH"},
    }
    import streamlit_app.services.bfmd_dataset_service as DS
    import streamlit_app.services.stroke_dataset_service as SDS
    real_events, real_vector = DS.project_events, SDS.feature_vector
    try:
        DS.project_events = lambda match: [{"event_id": "shared"}, {"event_id": "own"}]
        SDS.feature_vector = lambda event: dict(complete)
        out = pipeline.load_vectors(index)
    finally:
        DS.project_events, SDS.feature_vector = real_events, real_vector

    assert out["vectors"]["a"] == {}, "a contested annotation inherited the features"
    assert out["vectors"]["b"] == {}, "a contested annotation inherited the features"
    assert out["vectors"]["solo"] == complete, "an uncontested event was withheld"
    assert out["contested_event_count"] == 1, out["contested_event_count"]
    assert sum(out["complete_vectors_withheld_collision"].values()) == 2


@check("test_38_the_live_funnel_narrows_and_never_widens")
def _t38():
    doc = json.load(io.open(os.path.join(
        ARTIFACTS, "features", "stroke_feature_schema_v1.json"), encoding="utf-8"))
    funnel = doc["verification"]["funnel"]
    steps = [funnel["1_annotations_audited"],
             funnel["2_contact_aligned_with_a_project_event"],
             funnel["3_aligned_and_event_has_a_complete_vector"],
             funnel["4_uniquely_attributable_after_collision_exclusion"],
             funnel["5_audited_training_candidate_set_from_phase_28"]]
    assert steps == sorted(steps, reverse=True), steps
    assert steps[0] > steps[-1], steps
    assert doc["verification"]["complete_vectors"] == steps[3]


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
