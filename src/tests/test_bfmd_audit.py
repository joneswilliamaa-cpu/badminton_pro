"""
Phase 15 - BFMD, and the eighteen things that must stay true about importing it.

WHAT THESE TESTS ARE REALLY GUARDING
    BFMD contains 8,706 shots spelled like six of this project's targets. That makes it
    the first artefact this project has met where a single line of code - one dictionary
    mapping six lowercase words to six uppercase ones - would appear to unblock
    everything. Most of what follows exists to make that line impossible to add quietly.

    Wherever a test pins a refusal, another test opens the same door against an injected
    fixture, because a refusal that cannot be lifted is a wall, not a gate.
"""
import ast
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import bfmd_audit_service as BF            # noqa: E402
from streamlit_app.services import final_dataset_freeze as FF          # noqa: E402
from streamlit_app.services import pose_feature_service as PF          # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS       # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT  # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS   # noqa: E402

SERVICE = os.path.join(HERE, "streamlit_app", "services", "bfmd_audit_service.py")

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


def _source():
    with open(SERVICE, encoding="utf-8") as fh:
        return fh.read()


def _code_only(text):
    """The module's code with docstrings stripped - it necessarily NAMES its refusals."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and \
                    isinstance(body[0].value, ast.Constant) and \
                    isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return ast.unparse(tree)


def _called(text):
    names = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                names.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                names.add(fn.attr)
    return names


PRESENT = BF.present()


# =================================================================== 1. source
@check("test_01_the_bfmd_source_is_recorded")
def _t01():
    m = BF.manifest(with_digests=False)
    assert m["source_repository"] == "https://github.com/Ning-D/BFMD", m
    assert len(m["source_commit_or_version"]) == 40, m["source_commit_or_version"]
    assert m["download_source"].startswith("https://drive.google.com/"), m
    assert m["dataset_page"], m
    assert "CVPR" in m["paper"], m["paper"]


@check("test_02_the_missing_licence_is_reported_as_missing")
def _t02():
    """A dataset with no licence file must not be described as permissively licensed."""
    m = BF.manifest(with_digests=False)
    assert m["licence_state"] == "NO_SPDX_LICENCE_DECLARED", m["licence_state"]
    terms = m["licence_terms"].lower()
    assert "non-commercial" in terms and "not be redistributed" in terms, terms
    assert m["dataset_version"] == "NO_TAGGED_RELEASE", m["dataset_version"]


@check("test_03_no_video_was_acquired")
def _t03():
    m = BF.manifest(with_digests=False)
    assert m["videos_acquired"] is False, m
    v = BF.video_availability()
    assert v["downloaded_by_this_phase"] is False, v
    assert v["videos_redistributed_by_bfmd"] is False, v
    assert v["availability"] == "REFERENCED_NOT_REDISTRIBUTED", v
    # the substance: a URL existing is not a video being available, and that was
    # not checked. Assert what the sentence SAYS, not a phrase from the key's name.
    caveat = v["availability_is_not_asserted"].lower()
    assert "not tested" in caveat, caveat


# =================================================================== 2. digest
@check("test_04_the_dataset_digest_is_deterministic")
def _t04():
    if not PRESENT:
        raise AssertionError("the BFMD package must be present for this audit")
    a = BF.manifest()["dataset_digest"]
    b = BF.manifest()["dataset_digest"]
    assert a and b and a == b, (a, b)
    assert len(a) == 64, a


@check("test_05_the_digest_definition_is_order_independent")
def _t05():
    m = BF.manifest()
    definition = m["dataset_digest_definition"].lower()
    assert "sorted" in definition, definition
    code = _code_only(_source())
    assert "sorted(" in code, "the digest must sort before hashing"
    # recompute it here by the stated definition and require agreement
    import hashlib
    joined = "\n".join(f"{r['path']}:{r['sha256']}"
                       for r in sorted(m["files"], key=lambda r: r["path"]))
    assert hashlib.sha256(joined.encode("utf-8")).hexdigest() == m["dataset_digest"]


@check("test_06_every_acquired_file_carries_its_own_digest")
def _t06():
    m = BF.manifest()
    assert m["files"], "the manifest must list files"
    for row in m["files"]:
        assert row["sha256"] and len(row["sha256"]) == 64, row["path"]
        assert row["bytes"] > 0, row["path"]


# =================================================================== 3. raw labels
@check("test_07_raw_labels_are_preserved_verbatim")
def _t07():
    raw = BF.raw_shot_labels()
    labels = {r["raw_label"] for r in raw["by_label"]}
    # lower-case with underscores, exactly as BFMD writes them
    for expected in ("clear", "drop", "smash", "drive", "lift", "net_shot", "block",
                     "push", "press", "net_kill", "serve", "flick_serve"):
        assert expected in labels, expected
    assert raw["distinct_labels"] == 12, raw["distinct_labels"]
    assert raw["total_records"] == 11301, raw["total_records"]


@check("test_08_unknown_labels_are_not_discarded")
def _t08():
    """press and net_kill fit nothing. They must still be counted and named."""
    raw = BF.raw_shot_labels()
    counted = sum(r["count"] for r in raw["by_label"])
    assert counted == raw["total_records"], (counted, raw["total_records"])
    cov = BF.target_coverage()
    leftovers = {r["bfmd_label"] for r in cov["unmatched_bfmd_labels"]}
    for orphan in ("press", "net_kill", "push", "block"):
        assert orphan in leftovers, orphan
    counts = BF.class_counts()
    assert counts["totals"]["records"] == (
        counts["totals"]["in_six_direct_classes"] + counts["totals"]["block"] +
        counts["totals"]["unresolved"]), counts["totals"]


@check("test_09_both_label_sources_are_reported_when_they_disagree")
def _t09():
    raw = BF.raw_shot_labels()
    second = raw["second_source"]
    assert second["typed_total"] != raw["total_records"], \
        "the two sources genuinely differ; both counts must be published"
    assert second["disagreement_with_authoritative"] == 448, second
    assert raw["authoritative_source"] == "annotations/hit_inferred", raw


# =================================================================== 4. counts
@check("test_10_exact_class_counts_are_reproducible")
def _t10():
    a = BF.class_counts()
    b = BF.class_counts()
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    expected = {"CLEAR": 606, "DROP": 905, "SMASH": 1354, "DRIVE": 868,
                "LIFT": 2098, "NET_SHOT": 2875}
    for target, count in expected.items():
        assert a["per_target_class"][target]["raw_count"] == count, \
            (target, a["per_target_class"][target]["raw_count"])
    assert a["block"]["raw_count"] == 919, a["block"]


@check("test_11_every_class_reports_all_six_required_dimensions")
def _t11():
    counts = BF.class_counts()
    for target, m in counts["per_target_class"].items():
        for key in ("raw_count", "unique_matches", "unique_rallies", "unique_sets",
                    "unique_players", "unique_contact_frames"):
            assert key in m, (target, key)
            assert isinstance(m[key], int), (target, key, m[key])


@check("test_12_the_size_report_publishes_both_readme_claims")
def _t12():
    size = BF.size_report()
    assert size["readme_claims"]["overview"]["hit_events"] == 16751
    assert size["readme_claims"]["data_package"]["shots"] == 11301
    assert size["reconciliation"]["hit_events"]["agrees"] is True, \
        size["reconciliation"]["hit_events"]
    # rallies genuinely do not reconcile; the report must say so rather than pick one
    assert size["reconciliation"]["rallies"]["agrees"] is False
    assert size["authoritative_measurement"], size


# =================================================================== 5. BLOCK
@check("test_13_BLOCK_is_not_mapped_to_DEFENCE")
def _t13():
    cov = BF.target_coverage()
    defence = next(r for r in cov["rows"] if r["target_label"] == "DEFENCE")
    assert defence["bfmd_label"] is None, defence
    assert defence["lexical_state"] == BF.NO_MATCH, defence
    assert defence["approved_target_label"] is None, defence
    assert cov["defence"]["state"] == "NOT_ESTABLISHED", cov["defence"]
    assert cov["defence"]["count"] is None, \
        "a count of 0 would claim BFMD has no defensive shots"
    counts = BF.class_counts()
    assert counts["defence"]["count"] == "NOT_ESTABLISHED", counts["defence"]


@check("test_14_every_forbidden_mapping_is_declared_and_refused")
def _t14():
    cov = BF.target_coverage()
    declared = {(r["bfmd_label"], r["target_label"])
                for r in cov["forbidden_without_approval"]}
    for pair in (("block", "DEFENCE"), ("push", "DRIVE"), ("net_kill", "NET_SHOT"),
                 ("hit", "ANY_STROKE"), ("press", "DEFENCE"),
                 ("forehand", "CLEAR"), ("backhand", "DRIVE")):
        assert pair in declared, pair
    for row in cov["forbidden_without_approval"]:
        assert row["applied"] is False, row


@check("test_15_no_mapping_dictionary_maps_a_bfmd_label_to_a_target")
def _t15():
    """
    The structural check: no literal in this module pairs a source word with a target.

    A test that only reads the service's OUTPUT could be satisfied by a mapping that is
    present but currently switched off. This reads the source instead.
    """
    targets = set(PF.declared_targets()["labels"])
    sources = {"clear", "drop", "smash", "drive", "lift", "net_shot", "block",
               "push", "press", "net_kill", "serve", "flick_serve"}
    tree = ast.parse(_code_only(_source()))
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (isinstance(k, ast.Constant) and isinstance(v, ast.Constant)
                        and isinstance(k.value, str) and isinstance(v.value, str)
                        and k.value in sources and v.value in targets):
                    raise AssertionError(
                        f"a literal mapping {k.value!r} -> {v.value!r} exists")


# =================================================================== 6/7. separation
@check("test_16_source_labels_are_separate_from_ground_truth")
def _t16():
    rows = BF.source_records(limit=200)
    assert rows, "records must be produced"
    for row in rows:
        assert row["source_label"], row
        assert row["approved_target_label"] is None, row
        assert row["ground_truth_label"] is None, row
        assert row["classification_label"] is None, row
        assert row["mapping_status"] == BF.NOT_AUTHORISED, row
        assert row["source_label"] != row["approved_target_label"]


@check("test_17_no_code_path_copies_a_source_label_into_a_target_field")
def _t17():
    tree = ast.parse(_code_only(_source()))
    banned = {"approved_target_label", "ground_truth_label", "classification_label"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value in banned:
                    assert isinstance(v, ast.Constant) and v.value is None, \
                        f"{k.value} must be a literal None, got {ast.unparse(v)}"
    # the rule must name all four fields and say they are never copied between
    rule = BF.SEPARATION_RULE
    for field in ("source_label", "approved_target_label", "ground_truth_label",
                  "classification_label"):
        assert field in rule, field
    assert "no code path copies one into another" in rule, rule


@check("test_18_no_synthetic_label_is_generated")
def _t18():
    raw = BF.raw_shot_labels()
    source_labels = {r["raw_label"] for r in raw["by_label"]}
    for row in BF.source_records(limit=500):
        assert row["source_label"] in source_labels, row["source_label"]
    cov = BF.target_coverage()
    for row in cov["rows"] + cov["unmatched_bfmd_labels"]:
        assert row["approved_target_label"] is None, row


@check("test_19_lexical_match_and_authorisation_are_separate_axes")
def _t19():
    cov = BF.target_coverage()
    direct = [r for r in cov["rows"] if r["lexical_state"] == BF.DIRECT_MATCH]
    assert len(direct) == 6, [r["target_label"] for r in direct]
    for row in direct:
        assert row["mapping_status"] == BF.NOT_AUTHORISED, row
    assert "separate axes" in cov["lexical_is_not_semantic"].lower()


# =================================================================== 8/9. pose
@check("test_20_the_keypoint_order_is_validated_rather_than_assumed")
def _t20():
    pose = BF.pose_audit()
    assert pose["keypoint_names"] is None, pose["keypoint_names"]
    assert pose["keypoint_names_state"] == "NOT_DECLARED_IN_THE_DATA", pose
    assert pose["keypoint_order"] == "ASSERTED_BY_README_PROSE_ONLY", pose
    compare = pose["compatible_with_project_schema"]
    assert compare["orders_can_be_compared"] is False, compare
    assert compare["counts_agree"] is True, compare


@check("test_21_no_silent_keypoint_permutation_occurs")
def _t21():
    compare = BF.pose_audit()["compatible_with_project_schema"]
    assert compare["mapping_version"] is None, compare
    assert compare["reordering_required"] == "UNKNOWN_UNTIL_BFMD_DECLARES_AN_ORDER"
    assert "permuted" in compare["no_silent_reordering"].lower(), \
        compare["no_silent_reordering"]
    code = _code_only(_source())
    for banned in ("reorder", "permute", "reindex"):
        assert f"def {banned}" not in code, banned


@check("test_22_missing_metadata_is_never_read_as_zero_missing_joints")
def _t22():
    pose = BF.pose_audit()
    missing = pose["missing_joints"]
    assert missing["missing_joint_rate"] is None, missing
    assert missing["missing_joint_rate_state"] == BF.NOT_MEASURED, missing
    assert pose["visibility_field"]["present"] is False, pose["visibility_field"]
    assert pose["visibility_field"]["state"] == BF.NOT_MEASURED
    assert pose["left_right_reliability"]["state"] == BF.NOT_MEASURED


@check("test_23_confidence_is_not_reported_as_a_probability")
def _t23():
    conf = BF.pose_audit()["confidence_field"]
    assert conf["max"] > 1.0, conf
    assert conf["exceeds_one"] is True, conf
    assert "probability" in conf["note"].lower(), conf["note"]


@check("test_24_the_pose_player_identity_gap_is_reported")
def _t24():
    identity = BF.pose_audit()["player_identity"]
    assert identity["present"] is False, identity
    assert identity["state"] == BF.UNAVAILABLE, identity


# =================================================================== 10. players
@check("test_25_player_mapping_uses_the_central_resolver")
def _t25():
    from streamlit_app.services import player_display_service as PDS
    p = BF.player_alignment()
    assert p["central_resolver"] == PDS.SERVICE_VERSION, p["central_resolver"]
    assert p["this_module_defines_no_resolver"] is True, p
    assert p["mapping_state"] == BF.UNAVAILABLE, p
    assert p["mapping_blocked_by"], p


@check("test_26_this_module_defines_no_second_player_resolver")
def _t26():
    tree = ast.parse(_source())
    defined = {n.name for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for banned in ("resolve", "resolve_all", "display_map", "display_name",
                   "assign_name", "player_name"):
        assert banned not in defined, banned


@check("test_27_player_1_is_not_assumed_to_be_Player_1")
def _t27():
    p = BF.player_alignment()
    assert "assumption" in p["player_1_is_not_Player_1"].lower(), p
    assert "side" in p["side_is_not_a_player"].lower(), p


# =================================================================== 11. alignment
@check("test_28_frame_alignment_is_deterministic")
def _t28():
    a = json.dumps(BF.alignment_audit(), sort_keys=True, default=str)
    b = json.dumps(BF.alignment_audit(), sort_keys=True, default=str)
    assert a == b, "two calls must agree"
    align = BF.alignment_audit()
    assert align["shots_checked"] == 11301, align["shots_checked"]
    assert sum(align["status_counts"].values()) == align["shots_checked"]


@check("test_29_no_frame_was_shifted_to_improve_alignment")
def _t29():
    align = BF.alignment_audit()
    assert align["status_counts"].get(BF.UNALIGNED, 0) > 0, \
        "this corpus genuinely has unaligned shots; a zero would be suspicious"
    assert "no record was moved" in align["no_frames_were_shifted"].lower()
    for row in align["rows_sample"]:
        if row["alignment_status"] == BF.EXACT:
            assert row["alignment_offset"] == 0, row
        elif row["alignment_status"] == BF.UNALIGNED:
            assert row["alignment_offset"] is None, row


# =================================================================== 12/13. splits
@check("test_30_split_leakage_risk_is_detected")
def _t30():
    s = BF.split_audit()
    rec = s["player_recurrence"]
    assert rec["players_in_more_than_one_match"] > 0, rec
    assert rec["match_level_split_is_not_player_disjoint"] is True, rec
    assert rec["distinct_players"] < rec["matches"] * 2, \
        "players recur; that is the leak this must surface"


@check("test_31_no_split_is_invented")
def _t31():
    s = BF.split_audit()
    assert s["SPLIT_STATUS"] == "NOT_PROVIDED", s["SPLIT_STATUS"]
    assert s["no_split_was_invented"] is True, s
    for key in ("train_matches", "validation_matches", "test_matches"):
        assert s[key] is None, f"{key} must be null, not 0"


@check("test_32_match_level_grouping_is_preserved")
def _t32():
    s = BF.split_audit()
    assert s["authoritative_grouping_unit"] == "match_id", s
    units = s["grouping_units"]
    assert units["match_id"]["distinct"] == 12, units["match_id"]
    assert units["rally_grouping"]["globally_unique"] is False, \
        "rally numbering restarts each game"
    assert units["clip_id"]["present"] is False, units["clip_id"]


@check("test_33_duplicates_are_reported_and_nothing_is_deduplicated")
def _t33():
    d = BF.duplicate_audit()
    assert d["raw_records"] == 11301, d
    assert d["unique_records"] == d["raw_records"], d
    assert d["nothing_was_deduplicated"] is True, d
    assert d["source_supplies_a_shot_identifier"] is False, d
    assert d["stray_files_in_the_package"], \
        "the shipped .json.bak must be surfaced, not silently skipped"


# =================================================================== 14. schemas
@check("test_34_the_production_feature_schema_is_unchanged")
def _t34():
    base = TS.feature_schema()
    assert base["feature_schema_version"] == "stroke_feature_schema/1", base
    assert base["feature_count"] == len(SDS.FEATURE_SCHEMA), base
    names = tuple(base["feature_names"])
    for name in names:
        assert not name.startswith("bfmd."), name
    compat = BF.feature_compatibility()
    assert compat["base_stroke_feature_schema"]["unchanged_by_this_phase"] is True
    assert compat["pose_feature_schema"]["unchanged_by_this_phase"] is True


@check("test_35_no_feature_vector_is_claimed_possible")
def _t35():
    compat = BF.feature_compatibility()
    assert compat["feature_vector_possible_anywhere"] is False, compat
    for row in compat["rows"]:
        assert row["feature_vector_possible"] is False, row
        assert row["contact_available"] in (BF.UNAVAILABLE, BF.NOT_APPLICABLE), row
    assert compat["the_blocking_layer"] == "CONTACT_EVENTS", compat


@check("test_36_contact_events_are_unmatched_and_no_candidate_is_manufactured")
def _t36():
    c = BF.contact_event_compatibility()
    assert c["project_contact_events_on_bfmd_footage"] == 0, c
    assert c["EXACT_MATCH"] == 0 and c["CANDIDATE"] == 0, c
    assert c["UNMATCHED"] == c["bfmd_shot_annotations"], c
    assert c["contact_detection_unchanged"] is True, c


@check("test_37_local_video_matching_is_not_decided_by_filename")
def _t37():
    m = BF.local_video_matching()
    assert m["EXACT_MATCHES"] == 0, m["exact"]
    assert m["POSSIBLE_MATCHES"] == 0, m["possible"]
    assert m["BFMD_MATCHES"] == 19, m
    assert "duration" in m["decision_rule"].lower()
    assert "name similarity" in m["filenames_were_not_used"].lower()


@check("test_38_the_video_matcher_can_actually_match_something")
def _t38():
    """
    The matcher has only ever returned zero. This proves it is capable of non-zero.

    Without it, a matcher that always returns 'no match' would pass test_37 perfectly.
    """
    import csv
    listing = os.path.join(BF.DATA_ROOT, "Badminton_video_list.csv")
    with open(listing, encoding="utf-8") as fh:
        first = next(csv.DictReader(fh))
    seconds = float(first["youtube_duration_s"])
    fake = [{"path": "injected/fixture.mp4", "seconds": seconds},
            {"path": "injected/near.mp4", "seconds": seconds + 30.0},
            {"path": "injected/far.mp4", "seconds": 12.0}]
    m = BF.local_video_matching(local=fake)
    assert m["EXACT_MATCHES"] >= 1, m
    assert m["POSSIBLE_MATCHES"] >= 1, m
    assert m["exact"][0]["bfmd_match"] == first["match_name"], m["exact"][0]


# =================================================================== 15/16. training
@check("test_39_no_training_occurs")
def _t39():
    called = _called(_code_only(_source()))
    for banned in ("fit", "fit_transform", "partial_fit", "train", "select",
                   "evaluate_test"):
        assert banned not in called, f"{banned}() must not be called here"
    code = _code_only(_source())
    for banned in ("sklearn", "xgboost", "LogisticRegression", "RandomForest"):
        assert banned not in code, banned


@check("test_40_FIT_CALLS_remains_zero_across_every_entry_point")
def _t40():
    before = MT.fit_calls()
    BF.manifest(with_digests=False)
    BF.structure_audit()
    BF.raw_shot_labels()
    BF.target_coverage()
    BF.class_counts()
    BF.duplicate_audit()
    BF.split_audit()
    BF.pose_audit()
    BF.alignment_audit()
    BF.player_alignment()
    BF.trajectory_audit()
    BF.video_availability()
    BF.contact_event_compatibility()
    BF.feature_compatibility()
    BF.size_report()
    BF.readiness()
    BF.source_records(limit=50)
    assert MT.fit_calls() == before == 0, (before, MT.fit_calls())
    assert MT.test_read_count() == 0


@check("test_41_bfmd_does_not_make_the_classifier_training_ready")
def _t41():
    r = BF.readiness()
    assert r["STROKE_CLASSIFIER_TRAINING_READY"] is False, r
    assert r["answers"]["BFMD_TRAINING_READY"] is False, r["answers"]
    assert r["answers"]["BFMD_LABEL_MAPPING_READY"] is False, r["answers"]
    # the six matching labels exist and change nothing
    assert BF.target_coverage()["direct_match_count"] == 6
    assert "spelling" in r["why_six_matching_labels_do_not_make_it_ready"].lower()


@check("test_42_the_seven_readiness_flags_are_answered_separately")
def _t42():
    r = BF.readiness()
    for key in BF.READINESS_KEYS:
        assert key in r["answers"], key
        assert isinstance(r["answers"][key], bool), key
        assert r["reasons"].get(key), key
    assert r["answers"]["BFMD_ANNOTATIONS_READY"] is True, \
        "the annotations really are present and parse"
    assert r["answers"]["BFMD_ALIGNMENT_READY"] is True, \
        "alignment really is 96% exact"


@check("test_43_no_readiness_flag_is_pinned_shut")
def _t43():
    """
    Every flag must be capable of True. A flag that cannot flip is not a flag.

    This is the check that catches a gate sealed with `and False`, which is exactly the
    shape this module's first draft shipped.
    """
    r = BF.readiness(mapping_authorised=True, keypoint_order_established=True,
                     videos_present=True, contact_events_on_bfmd_footage=500)
    for key in BF.READINESS_KEYS:
        assert r["answers"][key] is True, \
            f"{key} stayed False with every condition satisfied: {r['reasons'][key]}"


@check("test_44_withholding_any_one_condition_blocks_training_readiness")
def _t44():
    base = dict(mapping_authorised=True, keypoint_order_established=True,
                videos_present=True, contact_events_on_bfmd_footage=500)
    for key in ("mapping_authorised", "keypoint_order_established", "videos_present"):
        kwargs = dict(base)
        kwargs[key] = False
        r = BF.readiness(**kwargs)
        assert r["answers"]["BFMD_TRAINING_READY"] is False, \
            f"withholding {key} must block training readiness"
    kwargs = dict(base)
    kwargs["contact_events_on_bfmd_footage"] = 0
    assert BF.readiness(**kwargs)["answers"]["BFMD_TRAINING_READY"] is False


# =================================================================== 17. governance
@check("test_45_governance_state_is_unchanged")
def _t45():
    gate = FF.freeze_gate()
    statuses = {row["gate"]: row["status"] for row in gate["gates"]}
    for name in (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_QUESTIONS,
                 FF.G_GROUND_TRUTH, FF.G_EVALUATION):
        assert statuses[name] == "BLOCKED", (name, statuses[name])
    assert gate["first_failing_gate"] == FF.G_HUMAN, gate["first_failing_gate"]
    assert BF.readiness()["governance_untouched"] is True


@check("test_46_this_module_writes_nothing_to_the_governance_store")
def _t46():
    called = _called(_code_only(_source()))
    for banned in ("persist_reviewer", "persist_decision", "persist_approval",
                   "persist_annotation", "persist_inter_rater_policy",
                   "record_annotation", "adjudicate", "attempt_freeze"):
        assert banned not in called, banned


# =================================================================== 18. provenance
@check("test_47_record_fingerprints_are_deterministic_and_unique")
def _t47():
    rows = BF.source_records(limit=1500)
    a = [BF.record_fingerprint(
        {"source_file": r["source_file"], "source_record_index": r["source_record_id"],
         "match_id": r["match_id"], "set_id": r["set_id"],
         "rally_index": r["rally_index"], "hit_frame": r["hit_frame"],
         "source_label": r["source_label"]}) for r in rows]
    assert a == [r["fingerprint"] for r in rows], "fingerprints must be reproducible"
    assert len(set(a)) == len(a), "fingerprints must be unique"
    d = BF.duplicate_audit()
    assert d["fingerprint_collisions"] == 0, d


@check("test_48_a_fingerprint_does_not_depend_on_any_target_label")
def _t48():
    """
    A record keeps its identity when a mapping is later approved.

    If the fingerprint moved, every provenance reference written before the approval
    would silently stop resolving.
    """
    hit = {"source_file": "annotations/hit_inferred/x.json", "source_record_index": 3,
           "match_id": "M", "set_id": 1, "rally_index": 2, "hit_frame": 100,
           "source_label": "smash"}
    before = BF.record_fingerprint(hit)
    after = BF.record_fingerprint(dict(hit, approved_target_label="SMASH",
                                       ground_truth_label="SMASH",
                                       mapping_status="AUTHORISED"))
    assert before == after, "a target label must not enter the fingerprint"
    assert BF.record_fingerprint(dict(hit, hit_frame=101)) != before, \
        "but a real source coordinate must change it"


@check("test_49_every_record_is_traceable_to_its_source")
def _t49():
    for row in BF.source_records(limit=100):
        for key in ("source_dataset", "dataset_version", "source_file",
                    "source_record_id", "match_id", "set_id", "rally_index",
                    "hit_frame", "fingerprint"):
            assert row.get(key) is not None, (key, row)
        assert row["dataset_version"] == BF.SOURCE_COMMIT, row
        assert os.path.exists(os.path.join(BF.DATA_ROOT,
                                           row["source_file"].replace("/", os.sep))), \
            row["source_file"]


@check("test_50_the_artifacts_exist_and_agree_with_the_services")
def _t50():
    for name in ("BFMD_DATASET_MANIFEST.json", "BFMD_RAW_SHOT_LABELS.json",
                 "BFMD_TARGET_LABEL_COVERAGE.json", "BFMD_POSE_AUDIT.json",
                 "BFMD_ALIGNMENT_AUDIT.json", "BFMD_SPLIT_AUDIT.json",
                 "BFMD_FEATURE_COMPATIBILITY.json", "BFMD_DATASET_AUDIT.md",
                 "PHASE15_STATUS.txt"):
        path = os.path.join(HERE, name)
        assert os.path.exists(path), name
        assert os.path.getsize(path) > 500, name
    with open(os.path.join(HERE, "BFMD_TARGET_LABEL_COVERAGE.json"),
              encoding="utf-8") as fh:
        cov = json.load(fh)
    assert cov["direct_match_count"] == 6, cov["direct_match_count"]
    assert cov["defence"]["state"] == "NOT_ESTABLISHED"
    with open(os.path.join(HERE, "PHASE15_STATUS.txt"), encoding="utf-8") as fh:
        status = fh.read()
    assert "DEFENCE_COUNT                   = NOT_ESTABLISHED" in status, \
        "the status block must publish DEFENCE as NOT_ESTABLISHED"
    assert "FIT_CALLS                          = 0" in status


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
