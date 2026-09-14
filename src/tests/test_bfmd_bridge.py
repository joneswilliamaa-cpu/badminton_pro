"""
Phase 16 - the BFMD bridge, and the fifteen things that must stay true about crossing it.

THE TEMPTATION THIS PHASE GUARDS AGAINST
    Phase 15 established that BFMD has 8,706 usable-looking labels. Phase 16 establishes
    that the project's own extractor can compute NINE of nineteen features from BFMD
    observations. Both are real, and together they make a bridge look nearly finished.
    It is not, and the gap is not the sort a test suite can close - so these tests pin the
    places where someone could make it LOOK closed.
"""
import ast
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import rally_corpus as RC                                  # noqa: E402
from streamlit_app.services import bfmd_audit_service as BF              # noqa: E402
from streamlit_app.services import bfmd_bridge_service as BR             # noqa: E402
from streamlit_app.services import final_dataset_freeze as FF            # noqa: E402
from streamlit_app.services import player_display_service as PDS         # noqa: E402
from streamlit_app.services import pose_feature_service as PF            # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS         # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402

SERVICE = os.path.join(HERE, "streamlit_app", "services", "bfmd_bridge_service.py")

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


OPEN_GATE = {"gates": [{"gate": g, "status": "PASS"} for g in FF.MANDATORY_GATES]}


# =================================================================== 1. separation
@check("test_01_source_labels_stay_separate_from_ground_truth")
def _t01():
    hit = BF._all_hits()[0]
    ev = BR.source_event(hit)
    assert ev["source_label"], ev
    assert ev["approved_target_label"] is None, ev
    assert ev["ground_truth_label"] is None, ev
    assert ev["mapping_status"] == BF.NOT_AUTHORISED, ev
    assert ev["is_a_project_contact_event"] is False, ev
    gt = BR.ground_truth_status()
    assert gt["project_ground_truth_records"] == 0, gt
    assert gt["bfmd_contributed"] == 0, gt
    assert gt["bfmd_is_project_ground_truth"] is False, gt


@check("test_02_a_bfmd_event_is_not_shaped_like_a_project_event")
def _t02():
    """Field names differ so a BFMD record cannot be mistaken for a project one."""
    ev = BR.source_event(BF._all_hits()[0])
    for project_field in ("peak_frame", "start_frame", "end_frame", "event_id",
                          "contact_status", "label", "track_id"):
        assert project_field not in ev, project_field
    assert ev["record_type"] == "BFMD_SOURCE_EVENT", ev


@check("test_03_the_four_label_states_are_never_collapsed")
def _t03():
    schema = BR.candidate_schema()
    for field in ("source_label", "approved_target_label", "ground_truth_label"):
        assert field in schema["required_fields"], field
    meaning = schema["field_meaning"]
    assert "null" in meaning["approved_target_label"], meaning["approved_target_label"]
    assert "null" in meaning["ground_truth_label"], meaning["ground_truth_label"]
    assert schema["populated_rows"] == 0, schema
    assert "source annotation" in BR.GROUND_TRUTH_SEPARATION.lower()


# =================================================================== 2. lexical
@check("test_04_lexical_equality_never_authorises_a_mapping")
def _t04():
    cov = BR.label_coverage()
    six = [r for r in cov["rows"] if r["bfmd_source_label"]]
    assert len(six) == 6, [r["target_class"] for r in six]
    for row in six:
        assert row["mapping_status"] == BF.NOT_AUTHORISED, row
        assert row["approved_target_label"] is None, row
        # the spellings really do match - that is the point
        assert row["bfmd_source_label"].replace("_", "") == \
            row["target_class"].replace("_", "").lower(), row


@check("test_05_no_literal_maps_a_source_word_to_a_target_class")
def _t05():
    targets = set(PF.declared_targets()["labels"])
    sources = {"clear", "drop", "smash", "drive", "lift", "net_shot", "block",
               "push", "press", "net_kill", "serve", "flick_serve", "hit"}
    for node in ast.walk(ast.parse(_code_only(_source()))):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (isinstance(k, ast.Constant) and isinstance(v, ast.Constant)
                        and isinstance(k.value, str) and isinstance(v.value, str)
                        and k.value in sources and v.value in targets):
                    raise AssertionError(f"literal mapping {k.value!r} -> {v.value!r}")


# =================================================================== 3. BLOCK
@check("test_06_BLOCK_is_never_mapped_to_DEFENCE")
def _t06():
    cov = BR.label_coverage()
    defence = next(r for r in cov["rows"] if r["target_class"] == "DEFENCE")
    assert defence["bfmd_source_label"] is None, defence
    assert defence["count"] == BF.DEFENCE_STATE, defence
    assert defence["approved_target_label"] is None, defence
    assert cov["block_count"] == 919, cov
    for source in ("block", "push", "press", "net_kill", "hit"):
        assert source in cov["defence_sources_refused"], source
    assert cov["defence_state"] == BR.NO_AUTHORITATIVE_MAPPING, cov


@check("test_07_no_defence_count_is_inferred_anywhere")
def _t07():
    audit = BR.candidate_audit(limit=500)
    for row in audit["rows_sample"]:
        assert row["approved_target_label"] is None, row
        assert row["source_label"] != "DEFENCE", row
    text = json.dumps(BR.label_coverage(), default=str)
    assert '"DEFENCE": 919' not in text, "block's count must never appear as DEFENCE's"


# =================================================================== 4. no copying
@check("test_08_project_features_are_not_copied_from_bfmd")
def _t08():
    exp = BR.feature_experiment()
    note = exp["no_bfmd_value_was_copied_into_a_project_feature"].lower()
    assert "observations" in note, note
    # structural: this module must not write into any of the 19 schema names
    code = _code_only(_source())
    for name in SDS.FEATURE_SCHEMA:
        assert f'"{name}"' not in code, f"{name} must not be assigned here"


@check("test_09_the_experiment_used_the_projects_own_extractor")
def _t09():
    exp = BR.feature_experiment()
    assert exp["precomputed_by"].endswith("probe_bfmd_features.py"), exp
    script = os.path.join(HERE, "scripts", "probe_bfmd_features.py")
    assert os.path.exists(script), script
    with open(script, encoding="utf-8") as fh:
        text = fh.read()
    assert "ShotFeatureExtractor" in text, "the project's own extractor must be used"
    assert "_audit_features" in text, \
        "the canonical flattening must be reused, not reimplemented"


@check("test_10_the_experiment_reports_nine_of_nineteen")
def _t10():
    exp = BR.feature_experiment()
    assert exp["run_b"]["features_measured_count"] == 9, exp["run_b"]
    assert exp["run_b"]["features_withheld_count"] == 10, exp["run_b"]
    supplied = set(exp["the_nine_and_the_ten"]["supplied_by_bfmd"])
    assert all(n.startswith("motion.") for n in supplied), supplied
    withheld = exp["run_b"]["features_withheld"]
    assert sum(1 for n in withheld if n.startswith("court_geometry.")) == 5, withheld
    assert sum(1 for n in withheld if n.startswith("player_geometry.")) == 3, withheld
    assert sum(1 for n in withheld if n.startswith("shuttle_geometry.")) == 2, withheld


@check("test_11_run_a_shows_a_bfmd_hit_is_refused_as_an_event")
def _t11():
    exp = BR.feature_experiment()
    assert exp["run_a"]["shots_producing_base_features"] == 0, exp["run_a"]
    reasons = exp["run_a"]["reason_counts"]
    assert "CONTACT_EVENT_STATUS_IS_NOT_A_CANDIDATE" in reasons, reasons
    assert reasons["CONTACT_EVENT_STATUS_IS_NOT_A_CANDIDATE"] == \
        exp["bfmd_shots_attempted"], reasons
    assert set(exp["run_a"]["status_counts"]) == {"UNAVAILABLE"}, exp["run_a"]


@check("test_12_the_capability_probe_is_labelled_as_not_a_candidate")
def _t12():
    exp = BR.feature_experiment()
    what = exp["run_b"]["what_it_is"].lower()
    assert "capability probe" in what, what
    # assert the substance, not a phrase: it must disclaim BOTH that the output is a
    # training candidate and that anything was kept
    assert "training candidate" in what, what
    assert "not kept" in what or "was kept" in what, what
    audit = BR.candidate_audit(limit=100)
    assert audit["training_eligible"] == 0, audit


# =================================================================== 5. schema
@check("test_13_the_production_19_feature_schema_is_unchanged")
def _t13():
    base = TS.feature_schema()
    assert base["feature_schema_version"] == "stroke_feature_schema/1", base
    assert base["feature_count"] == len(SDS.FEATURE_SCHEMA), base
    for name in base["feature_names"]:
        assert not name.startswith("bfmd."), name
    compat = json.load(open(os.path.join(
        HERE, "BFMD_PROJECT_FEATURE_COMPATIBILITY.json"), encoding="utf-8"))
    assert compat["production_schema"]["unchanged_by_this_phase"] is True
    assert compat["production_schema"]["count"] == base["feature_count"]


@check("test_14_the_bridge_declares_its_own_schema_versions")
def _t14():
    versions = {BR.BRIDGE_SCHEMA_VERSION, BR.CANDIDATE_SCHEMA_VERSION,
                TS.feature_schema()["feature_schema_version"],
                PF.POSE_FEATURE_SCHEMA_VERSION}
    assert len(versions) == 4, versions


# =================================================================== 6. pose order
@check("test_15_the_pose_keypoint_order_cannot_be_silently_assumed")
def _t15():
    pose = BR.pose_schema_status()
    assert pose["POSE_SCHEMA_STATUS"] == BR.UNVERIFIED, pose
    assert pose["bfmd_declares_names"] is False, pose
    assert pose["bfmd_declares_order"] is False, pose
    assert pose["explicit_mapping_established"] is False, pose
    assert pose["mapping_version"] is None, pose
    assert pose["mapping_rows"] == [], pose
    assert pose["no_permutation_was_guessed"] is True, pose


@check("test_16_unverified_pose_forbids_joint_identity_features")
def _t16():
    pose = BR.pose_schema_status()
    consequence = pose["consequence"].lower()
    assert "joint identity" in consequence, consequence
    for banned in ("elbow", "wrist", "shoulder"):
        assert banned in consequence, banned
    # and the experiment must not have produced a joint-dependent feature
    exp = BR.feature_experiment()
    for name in exp["the_nine_and_the_ten"]["supplied_by_bfmd"]:
        assert not name.startswith("player_geometry."), name


# =================================================================== 7. trajectory
@check("test_17_trajectory_semantics_must_be_verified")
def _t17():
    traj = BR.trajectory_status()
    assert traj["TRAJECTORY_COMPATIBILITY"] == BR.UNVERIFIED, traj
    assert traj["court_reference"].startswith("NONE"), traj
    assert traj["player_relationship"].startswith("NONE"), traj
    assert traj["canonical_implementation_unchanged"] is True, traj
    assert traj["what_is_not_provable"], traj


@check("test_18_the_trajectory_producer_is_named_as_a_model")
def _t18():
    traj = BR.trajectory_status()
    assert "TrackNet" in traj["producer"], traj["producer"]
    assert "not human annotation" in traj["producer"].lower(), traj["producer"]


# =================================================================== 8. players
@check("test_19_the_central_player_resolver_is_reused")
def _t19():
    p = BR.player_alignment()
    assert p["central_resolver"] == PDS.SERVICE_VERSION, p
    assert p["this_module_defines_no_resolver"] is True, p
    assert p["PLAYER_ALIGNMENT"] == BR.UNAVAILABLE, p


@check("test_20_this_module_defines_no_second_resolver")
def _t20():
    defined = {n.name for n in ast.walk(ast.parse(_source()))
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for banned in ("resolve", "resolve_all", "display_map", "display_name",
                   "assign_name"):
        assert banned not in defined, banned


# =================================================================== 9. alignment
@check("test_21_frame_alignment_is_deterministic")
def _t21():
    a = json.dumps(BR.temporal_alignment(), sort_keys=True, default=str)
    b = json.dumps(BR.temporal_alignment(), sort_keys=True, default=str)
    assert a == b, "two calls must agree"


@check("test_22_the_96_percent_figure_is_recomputed_not_quoted")
def _t22():
    t = BR.temporal_alignment()
    assert t["recomputed_here"] is True, t["recomputed_here"]
    exact = t["status_counts"].get(BF.EXACT, 0)
    raw = 100.0 * exact / t["shots_checked"]
    # the service rounds to 4 decimal places, so the tolerance is half a unit in the
    # last published place - not an arbitrary epsilon
    assert abs(t["exact_share"] - raw) <= 5e-5, (t["exact_share"], raw)
    assert 96.0 <= t["exact_share"] <= 96.5, t["exact_share"]


@check("test_23_an_unaligned_shot_has_a_null_pose_frame")
def _t23():
    t = BR.temporal_alignment()
    for row in t["rows"]:
        if row["alignment_status"] == BF.UNALIGNED:
            assert row["pose_frame"] is None, row
            assert row["alignment_offset"] is None, row
        elif row["alignment_status"] == BF.EXACT:
            assert row["alignment_offset"] == 0, row
            assert row["pose_frame"] == row["hit_frame"], row


# =================================================================== 10. grouping
@check("test_24_match_level_grouping_is_preserved_and_no_split_is_created")
def _t24():
    g = BR.grouping_proposal()
    assert g["SPLIT_STATUS"] == "NOT_PROVIDED", g
    assert g["no_split_was_created"] is True, g
    assert g["proposed_grouping_key"] == "match_id", g
    assert g["candidate_keys"]["match_id"]["sufficient_alone"] is False, g
    assert g["player_overlap"]["players_in_more_than_one_match"] > 0, g


@check("test_25_the_grouping_caveat_names_the_player_leak")
def _t25():
    g = BR.grouping_proposal()
    caveat = g["proposed_grouping_key_caveat"].lower()
    assert "player" in caveat and "disjoint" in caveat, caveat
    assert g["candidate_keys"]["rally_grouping"]["sufficient_alone"] is False, g


# =================================================================== 11. rally
@check("test_26_bfmd_rally_metadata_stays_external_provenance")
def _t26():
    r = BR.rally_provenance()
    assert r["BFMD_RALLY_PROVENANCE_STATUS"] == BR.EXTERNAL_CORPUS_RALLY_ANNOTATION, r
    assert r["promoted_to_project_rally_ground_truth"] is False, r
    assert r["project_rally_layer_unchanged"] is True, r
    assert r["annotates_project_footage"] is False, r
    assert r["annotates_project_footage_evidence"], r


@check("test_27_bfmd_detection_was_not_suppressed")
def _t27():
    """The scanner must still find them. Suppression is what this test forbids."""
    scan = RC.scan_for_rally_labels(HERE)
    assert scan["candidate_count"] > 0, \
        "BFMD really does carry rally annotations; the scan must still say so"
    for path in RC.SELF_REFERENCE_PATHS:
        assert "BFMD" not in path.upper(), \
            f"BFMD must never be added to SELF_REFERENCE_PATHS: {path}"
    excluded = " ".join(scan["excluded_self_reference"]).upper()
    assert "BFMD" not in excluded, "BFMD must not be excluded from the scan"


@check("test_28_every_scanner_candidate_is_classified_not_dropped")
def _t28():
    scan = RC.scan_for_rally_labels(HERE)
    c = RC.classify_rally_candidates(scan)
    assert c["candidates_classified"] == scan["candidate_count"], c
    assert c["every_candidate_is_classified"] is True, c
    assert c["project_rally_ground_truth_count"] == 0, c["project_rally_ground_truth"]
    assert c["external_corpus_rally_annotation_count"] == scan["candidate_count"], c


@check("test_29_the_classifier_is_not_a_blanket_pass")
def _t29():
    """
    The check that stops the classification becoming an exclusion list by another name.

    With nothing declared, every candidate must land in the PROJECT bucket. With a corpus
    declared as OVERLAPPING project footage, likewise.
    """
    scan = RC.scan_for_rally_labels(HERE)
    assert scan["candidate_count"] > 0, "need candidates to classify"
    none_declared = RC.classify_rally_candidates(scan, external=())
    assert none_declared["project_rally_ground_truth_count"] == scan["candidate_count"]

    overlapping = RC.classify_rally_candidates(scan, external=(
        {"corpus": "X", "root": os.path.join("dataset", "BFMD_data"),
         "overlaps_project_footage": True,
         "approved_as_project_ground_truth": False},))
    assert overlapping["project_rally_ground_truth_count"] == scan["candidate_count"]

    approved = RC.classify_rally_candidates(scan, external=(
        {"corpus": "X", "root": os.path.join("dataset", "BFMD_data"),
         "overlaps_project_footage": False,
         "approved_as_project_ground_truth": True},))
    assert approved["project_rally_ground_truth_count"] == scan["candidate_count"], \
        "a corpus already approved as project ground truth is not 'external'"


@check("test_30_no_project_artefact_publishes_a_rally_annotation_key")
def _t30():
    """
    This phase's own artefacts must not trip the scanner.

    They did, once: the bridge schema published a bare `rally_index`. The remedy was to
    rename the field, NOT to exclude the file - which is how this trap has been closed
    every previous time.
    """
    scan = RC.scan_for_rally_labels(HERE)
    c = RC.classify_rally_candidates(scan)
    flagged = {h["path"].replace("\\", "/") for h in c["project_rally_ground_truth"]}
    for artefact in ("BFMD_PROJECT_BRIDGE_SCHEMA.json",
                     "BFMD_PROJECT_FEATURE_COMPATIBILITY.json",
                     "BFMD_TRAINING_CANDIDATE_AUDIT.json",
                     "BFMD_TRAINING_CANDIDATE_SCHEMA.json"):
        assert artefact not in flagged, artefact
    ev = BR.source_event(BF._all_hits()[0])
    assert "rally_index" not in ev, "the bare key must not be republished"
    assert ev["bfmd_rally_grouping_key"], ev


# =================================================================== 12. synthetic
@check("test_31_no_synthetic_label_is_created")
def _t31():
    raw = {r["raw_label"] for r in BF.raw_shot_labels()["by_label"]}
    for row in BR.candidate_audit(limit=1000)["rows_sample"]:
        assert row["source_label"] in raw, row["source_label"]
        assert row["approved_target_label"] is None, row
        assert row["ground_truth_label"] is None, row
        assert row["training_eligible"] is False, row


@check("test_32_candidate_states_are_explicit_and_complete")
def _t32():
    audit = BR.candidate_audit(limit=1000)
    for row in audit["rows_sample"]:
        assert row["candidate_state"] in BR.CANDIDATE_STATES, row
    assert sum(audit["state_counts"].values()) == audit["records"], audit
    assert audit["state_counts"].get(BR.CANDIDATE, 0) == 0, \
        "no record may be a CANDIDATE while four gates refuse"


@check("test_33_the_candidate_state_machine_is_not_pinned_shut")
def _t33():
    """CANDIDATE must be reachable, or the state is decorative."""
    o = BR.candidate_audit(limit=1000, gate=OPEN_GATE, mapping_authorised=True,
                           project_events_available=True)
    assert o["state_counts"].get(BR.CANDIDATE, 0) > 0, o["state_counts"]
    assert o["state_counts"].get(BR.REQUIRES_REVIEW, 0) > 0, \
        "labels with no target counterpart must STILL require review"


@check("test_34_withholding_any_gate_blocks_every_candidate")
def _t34():
    for kwargs in ({"mapping_authorised": False, "project_events_available": True},
                   {"mapping_authorised": True, "project_events_available": False}):
        a = BR.candidate_audit(limit=400, gate=OPEN_GATE, **kwargs)
        assert a["state_counts"].get(BR.CANDIDATE, 0) == 0, (kwargs, a["state_counts"])
    blocked = BR.candidate_audit(limit=400, mapping_authorised=True,
                                 project_events_available=True)
    assert blocked["state_counts"].get(BR.CANDIDATE, 0) == 0, \
        "live governance still refuses"


# =================================================================== 13/14. training
@check("test_35_no_classifier_training_occurs")
def _t35():
    called = _called(_code_only(_source()))
    for banned in ("fit", "fit_transform", "partial_fit", "train", "select",
                   "evaluate_test"):
        assert banned not in called, f"{banned}() must not be called here"
    code = _code_only(_source())
    for banned in ("sklearn", "xgboost", "LogisticRegression", "RandomForest"):
        assert banned not in code, banned


@check("test_36_FIT_CALLS_remains_zero_across_every_entry_point")
def _t36():
    before = MT.fit_calls()
    BR.required_context()
    BR.feature_experiment()
    BR.pose_schema_status()
    BR.trajectory_status()
    BR.player_alignment()
    BR.temporal_alignment()
    BR.grouping_proposal()
    BR.label_coverage()
    BR.candidate_schema()
    BR.candidate_audit(limit=100)
    BR.ground_truth_status()
    BR.rally_provenance()
    BR.bridge_readiness()
    assert MT.fit_calls() == before == 0, (before, MT.fit_calls())
    assert MT.test_read_count() == 0


@check("test_37_the_bridge_is_not_ready_and_says_why")
def _t37():
    r = BR.bridge_readiness()
    assert r["STROKE_CLASSIFIER_TRAINING_READY"] is False, r
    assert r["answers"]["BFMD_BRIDGE_READY"] is False, r["answers"]
    assert r["features_supplied_by_bfmd"] == 9, r
    assert r["features_withheld"] == 10, r


@check("test_38_no_readiness_flag_is_pinned_shut")
def _t38():
    full = copy.deepcopy(BR.feature_experiment())
    full["run_b"]["features_withheld_count"] = 0
    r = BR.bridge_readiness(mapping_authorised=True, project_events_available=True,
                            pose_order_verified=True, trajectory_verified=True,
                            experiment=full)
    for key, value in r["answers"].items():
        assert value is True, f"{key} stayed False with every condition satisfied"


# =================================================================== 15. governance
@check("test_39_governance_state_is_unchanged")
def _t39():
    gate = FF.freeze_gate()
    statuses = {row["gate"]: row["status"] for row in gate["gates"]}
    for name in (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_QUESTIONS,
                 FF.G_GROUND_TRUTH, FF.G_EVALUATION):
        assert statuses[name] == "BLOCKED", (name, statuses[name])
    assert gate["first_failing_gate"] == FF.G_HUMAN, gate["first_failing_gate"]
    assert BR.bridge_readiness()["governance_untouched"] is True


@check("test_40_this_module_writes_nothing_to_the_governance_store")
def _t40():
    called = _called(_code_only(_source()))
    for banned in ("persist_reviewer", "persist_decision", "persist_approval",
                   "persist_annotation", "persist_inter_rater_policy",
                   "record_annotation", "adjudicate", "attempt_freeze"):
        assert banned not in called, banned


@check("test_41_the_bridge_overall_state_is_the_weakest_link")
def _t41():
    ctx = BR.required_context()
    states = {r["state"] for r in ctx["layers"]}
    assert BR.UNAVAILABLE in states, ctx["state_counts"]
    assert BR.REQUIRES_PROJECT_MEASUREMENT in states, ctx["state_counts"]
    assert ctx["overall_state"] != BR.COMPATIBLE, ctx
    assert "weakest link" in ctx["overall_reason"].lower(), ctx["overall_reason"]


@check("test_42_the_racket_gap_is_stated_plainly")
def _t42():
    ctx = BR.required_context()
    racket = next(r for r in ctx["layers"] if r["context_layer"] ==
                  "racket_observations")
    assert racket["state"] == BR.UNAVAILABLE, racket
    assert "no racket layer" in racket["what_bfmd_supplies"].lower(), racket
    why = BR.feature_experiment()["the_nine_and_the_ten"]["why_withheld"]
    assert "racket" in why[
        "shuttle_geometry.approach_direction / departure_direction"].lower()


@check("test_43_the_authoritative_production_config_is_used_and_named")
def _t43():
    """
    The probe must run under the config that ACTUALLY executes, and say which that is.

    An earlier version of this test pinned the opposite claim - that the feature layer
    ships disabled with null windows - by reading config/unified_pipeline.yaml. That file
    is a BASE: analyse_video.py expands it through build_production_config(), which
    enables the layer with 0.25 s windows. Reading the base and calling it "shipped"
    described a configuration the pipeline never runs.
    """
    exp = BR.feature_experiment()
    cfg = exp["configuration"]
    assert cfg["authoritative"] == "PRODUCTION_RUNTIME_CONFIG", cfg["authoritative"]
    assert "build_production_config" in cfg["produced_by"], cfg["produced_by"]
    assert "BASE" in cfg["base_config"], cfg["base_config"]

    runtime = exp["run_b"]["probe_policy"]
    assert runtime["enabled"] is True, "the layer is ENABLED at runtime"
    assert runtime["pre_window_seconds"] == 0.25, runtime
    assert runtime["post_window_seconds"] == 0.25, runtime
    assert runtime["min_pre_observations"] == 2, runtime
    assert runtime["min_post_observations"] == 2, runtime
    assert runtime["min_temporal_coverage"] == 0.5, runtime


@check("test_43b_the_probe_config_is_read_from_its_source_of_truth")
def _t43b():
    """
    The runtime config must be READ, not retyped, or it drifts from the pipeline.

    Pinning the numbers in a test is not enough: the probe itself has to obtain them from
    build_production_config, so a change there reaches the probe without anybody editing
    two places and getting one of them wrong.
    """
    script = os.path.join(HERE, "scripts", "probe_bfmd_features.py")
    with open(script, encoding="utf-8") as fh:
        text = fh.read()
    assert "build_production_config" in text, \
        "the probe must read the authoritative config, not hardcode it"
    import yaml
    from src import experimental_full_stack as EFS
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as fh:
        base = yaml.safe_load(fh)
    live = EFS.build_production_config(base, domain_sport="badminton",
                                       domain_declared=True,
                                       enable_llm=False)["shot_feature_extraction"]
    used = BR.feature_experiment()["run_b"]["probe_policy"]
    for key in ("enabled", "pre_window_seconds", "post_window_seconds",
                "min_pre_observations", "min_post_observations",
                "min_temporal_coverage"):
        assert used[key] == live[key], (key, used[key], live[key])


@check("test_43c_no_artefact_claims_the_feature_layer_is_disabled")
def _t43c():
    """The corrected claim must not survive anywhere, in code or in a published file."""
    targets = [os.path.join(HERE, "streamlit_app", "services",
                            "bfmd_bridge_service.py"),
               os.path.join(HERE, "scripts", "probe_bfmd_features.py"),
               os.path.join(HERE, "BFMD_PROJECT_ALIGNMENT_REPORT.md"),
               os.path.join(HERE, "BFMD_PROJECT_FEATURE_COMPATIBILITY.json"),
               os.path.join(HERE, "PHASE16_STATUS.txt")]
    banned = ("shipped_config_would_produce_nothing", "shipped config gap",
              "produces no features for ANY event")
    for path in targets:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for phrase in banned:
            assert phrase not in text, f"{os.path.basename(path)} still claims: {phrase}"


@check("test_44_the_artifacts_exist_and_agree_with_the_services")
def _t44():
    for name in ("BFMD_PROJECT_BRIDGE_SCHEMA.json",
                 "BFMD_PROJECT_FEATURE_COMPATIBILITY.json",
                 "BFMD_PROJECT_ALIGNMENT_REPORT.md",
                 "BFMD_TRAINING_CANDIDATE_AUDIT.json",
                 "BFMD_TRAINING_CANDIDATE_SCHEMA.json",
                 "BFMD_RALLY_PROVENANCE.md", "PHASE16_STATUS.txt"):
        path = os.path.join(HERE, name)
        assert os.path.exists(path), name
        assert os.path.getsize(path) > 500, name
    with open(os.path.join(HERE, "PHASE16_STATUS.txt"), encoding="utf-8") as fh:
        status = fh.read()
    assert "DEFENCE                         = NOT_ESTABLISHED" in status, status[:400]
    assert "FIT_CALLS                          = 0" in status
    assert "TRAINING_ELIGIBLE               = 0" in status
    audit = json.load(open(os.path.join(HERE, "BFMD_TRAINING_CANDIDATE_AUDIT.json"),
                           encoding="utf-8"))
    assert audit["training_eligible"] == 0, audit


@check("test_45_the_rally_decision_is_documented")
def _t45():
    path = os.path.join(HERE, "BFMD_RALLY_PROVENANCE.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    for required in ("SELF_REFERENCE_PATHS", "PROJECT_RALLY_GROUND_TRUTH",
                     "EXTERNAL_CORPUS_RALLY_ANNOTATION", "PUBLIC_ANNOTATION"):
        assert required in text, required
    assert "test_48b" in text, "the discrimination test must be documented"


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
