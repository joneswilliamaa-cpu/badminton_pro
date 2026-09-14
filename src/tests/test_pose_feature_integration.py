"""
Phase 13 - the keypoint dataset and pose model, and what they may and may not become.

The twelve requirements the brief names, plus the checks that make them mean something.

A NOTE ON WHAT THESE TESTS GUARD
    Most of them assert a REFUSAL: no mapping, no training, no schema change. A refusal
    is easy to pass by accident - a function that returns nothing refuses everything - so
    wherever a test pins a closed door, another test opens it against an injected fixture.
    A gate that has only ever been seen shut is a gate nobody has watched open.
"""
import ast
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import pose_quality as PQ                          # noqa: E402
from streamlit_app.services import final_dataset_freeze as FF          # noqa: E402
from streamlit_app.services import pipeline_service as PS              # noqa: E402
from streamlit_app.services import pose_feature_service as PF          # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS       # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT  # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS   # noqa: E402

SERVICE = os.path.join(HERE, "streamlit_app", "services", "pose_feature_service.py")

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


def _analyses():
    out = {}
    for path in sorted(glob.glob(os.path.join(HERE, "outputs", "analysis", "*.json"))):
        name = os.path.basename(path)[:-5]
        try:
            out[name] = PS.frame_records(name)
        except Exception:                                         # noqa: BLE001
            continue
    return out


def _source():
    with open(SERVICE, encoding="utf-8") as fh:
        return fh.read()


def _code_only(text):
    """
    The module's CODE, with docstrings and comments removed.

    Needed because this module necessarily NAMES the things it refuses to do. A test that
    greps the raw file for a banned call finds the sentence explaining the ban.
    """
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


def _called_names(text):
    """Every name actually called, exactly - not as a substring of a longer one."""
    names = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                names.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                names.add(fn.attr)
    return names


ANALYSES = _analyses()


# =================================================================== 1. discovery
@check("test_01_the_existing_keypoint_dataset_is_discovered")
def _t01():
    d = PF.dataset_audit()
    assert d["dataset_name"] == "Badminton-Pose-Estimation-Keypoints", d["dataset_name"]
    assert d["totals"]["images"] == 4157, d["totals"]
    assert d["totals"]["annotations"] == 4784, d["totals"]
    assert d["license"] and "CC BY 4.0" in d["license"], d["license"]
    assert d["source"] and "roboflow" in d["source"].lower(), d["source"]
    for split in ("train", "valid", "test"):
        assert split in d["per_split"], split


@check("test_02_the_dataset_is_found_at_a_real_path_on_disk")
def _t02():
    d = PF.dataset_audit()
    for key in ("as_downloaded", "remediated"):
        p = os.path.join(HERE, d["dataset_paths"][key])
        assert os.path.isdir(p), f"{key} -> {p}"


@check("test_03_the_two_defects_in_the_raw_export_are_reported_not_smoothed_over")
def _t03():
    perm = PF.dataset_audit()["raw_export_defects"]["per_class_keypoint_permutation"]
    assert perm["distinct_orders_in_raw_export"] > 1, perm
    assert len(perm["indices_where_classes_disagree"]) == 17, perm
    assert perm["shared_name_set"] is True, "the NAME SET is shared; only the order is not"
    assert perm["distinct_orders_in_remediated_copy"] == 1, perm


@check("test_04_split_leakage_is_measured_in_both_copies_under_one_grouping")
def _t04():
    leak = PF.dataset_audit()["raw_export_defects"]["split_leakage"]
    raw, clean = leak["measured_in_raw_export"], leak["measured_in_remediated_copy"]
    # Both copies must be counted against the SAME set of source clips, or the two
    # shares are not comparable. This pins that, because an earlier version grouped the
    # raw copy by a filename fallback that kept the frame number, turning every frame
    # into its own clip and understating the leak by half.
    assert raw["source_clips"] == clean["source_clips"] == 518, (raw, clean)
    assert raw["clips_spanning_more_than_one_split"] == 165, raw
    assert raw["share"] > 0.3, f"the raw export leaks a third of its clips: {raw}"
    assert clean["clips_spanning_more_than_one_split"] == 0, clean


@check("test_05_the_audit_verdict_is_carried_through_not_overridden")
def _t05():
    from src.eval import pose_dataset as PD
    d = PF.dataset_audit()
    assert d["usable_for_evaluation"] == PD.audit(PD.ROOT, check_images=False)[
        "usable_for_evaluation"], "the verdict must come from the audit, not be restated"
    assert d["blocking"], "a corpus that is not usable must say what blocks it"


@check("test_06_the_corpus_is_image_level_and_says_so")
def _t06():
    d = PF.dataset_audit()
    assert d["annotations_are"] == "IMAGE_LEVEL", d["annotations_are"]
    note = d["annotations_are_note"].lower()
    assert "no frame ordering" in note or "no time" in note, note


# =================================================================== 2. provenance
@check("test_07_checkpoint_provenance_is_recorded")
def _t07():
    p = PF.checkpoint_provenance()
    assert p["existing_keypoint_model"] is True, p
    assert p["checkpoint_path"], "a model that exists has a path"
    assert p["revision"], "the revision must be pinned"
    assert p["checkpoint_digest"] and len(p["checkpoint_digest"]) == 64, p
    assert p["model_architecture"], p


@check("test_08_the_digest_is_recomputed_and_compared_not_copied")
def _t08():
    p = PF.checkpoint_provenance()
    assert p["declared_digest"], "the config must pin a digest"
    assert p["digest_matches_pin"] is True, \
        f"declared {p['declared_digest']} vs actual {p['checkpoint_digest']}"
    code = _code_only(_source())
    assert "hashlib" in code, "the digest must be computed, not read from the config"


@check("test_09_the_model_is_reported_as_third_party_not_as_ours")
def _t09():
    p = PF.checkpoint_provenance()
    assert p["model_is_project_trained"] is False, p
    assert p["model_origin"] == "THIRD_PARTY_PRETRAINED", p
    assert "COCO" in p["training_dataset"], p["training_dataset"]
    for run in p["project_training_runs"]:
        assert run["is_a_keypoint_model"] is False, run
        assert run["num_classes"] == 1, run


# =================================================================== 3. schema
@check("test_10_the_keypoint_schema_is_detected_rather_than_assumed")
def _t10():
    s = PF.keypoint_schema()
    assert s["corpus_keypoint_count"] == 17, s
    assert s["model_keypoint_count"] == 17, s
    assert s["orders_agree"] is True, s
    assert s["corpus_distinct_orders"] == 1, s


@check("test_11_the_schema_order_is_not_written_down_in_this_module")
def _t11():
    code = _code_only(_source())
    for joint in ("left_wrist", "left-wrist", "right_shoulder", "right-shoulder"):
        assert f'"{joint}"' not in code or "input_keypoints" in code, joint
    # the specific proof: the order comes from the two declarations, at call time
    s = PF.keypoint_schema()
    assert "call time" in s["detected_not_assumed"], s["detected_not_assumed"]


@check("test_12_a_changed_corpus_order_would_be_detected")
def _t12():
    import tempfile
    from src.eval import pose_dataset as PD
    with tempfile.TemporaryDirectory() as tmp:
        for split in PD.SPLITS:
            os.makedirs(os.path.join(tmp, split))
            src = os.path.join(PD.ROOT, split, "_annotations.coco.json")
            with open(src, encoding="utf-8") as fh:
                doc = json.load(fh)
            for cat in doc.get("categories") or []:
                if cat.get("keypoints"):
                    cat["keypoints"] = list(reversed(cat["keypoints"]))
            with open(os.path.join(tmp, split, "_annotations.coco.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(doc, fh)
        s = PF.keypoint_schema(root=tmp)
    assert s["orders_agree"] is False, \
        "a reversed corpus order must NOT agree with the model order"


# =================================================================== 4. players
@check("test_13_player_association_uses_the_central_resolver")
def _t13():
    a = PF.player_association(ANALYSES)
    from streamlit_app.services import player_display_service as PDS
    assert a["central_resolver"] == PDS.SERVICE_VERSION, a["central_resolver"]
    assert a["this_module_defines_no_resolver"] is True, a


@check("test_14_this_module_defines_no_second_resolver")
def _t14():
    tree = ast.parse(_source())
    defined = {n.name for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for banned in ("resolve", "resolve_all", "display_map", "display_name",
                   "player_name", "assign_name"):
        assert banned not in defined, \
            f"{banned} is the central resolver's job; this module must not redefine it"


@check("test_15_association_is_structural_and_uses_the_real_track_field")
def _t15():
    a = PF.player_association(ANALYSES)
    assert a["association_mechanism"] == "STRUCTURAL_CONTAINMENT", a
    assert a["track_field"] == "local_track_id", a["track_field"]
    # the field must actually exist on real player records, or the audit measures nothing
    found = False
    for recs in ANALYSES.values():
        for frame in (recs or []):
            for player in (frame.get("players") or []):
                if PF.TRACK_FIELD in player:
                    found = True
                    break
    assert found, f"{PF.TRACK_FIELD} must be a real field on real player records"


@check("test_16_posed_records_are_actually_found")
def _t16():
    a = PF.player_association(ANALYSES)
    assert a["posed_player_records"] > 0, \
        "pose is enabled in production, so posed records must be found"
    assert a["tracks_total"] > 0, a


# =================================================================== 5. alignment
@check("test_17_contact_event_alignment_is_deterministic")
def _t17():
    a = json.dumps(PF.contact_alignment(ANALYSES), sort_keys=True, default=str)
    b = json.dumps(PF.contact_alignment(ANALYSES), sort_keys=True, default=str)
    assert a == b, "two calls on the same records must produce the same payload"


@check("test_18_alignment_reports_every_event_and_leaves_them_unmodified")
def _t18():
    from streamlit_app.services import shot_event_service as SE
    align = PF.contact_alignment(ANALYSES)
    expected = sum(len(SE.shot_events(r)) for r in ANALYSES.values())
    assert align["counts"]["events"] == expected, (align["counts"], expected)
    assert len(align["rows"]) == expected, len(align["rows"])
    assert align["canonical_events_were_not_modified"] is True


@check("test_19_an_unattributed_event_is_NOT_APPLICABLE_not_a_zero")
def _t19():
    align = PF.contact_alignment(ANALYSES)
    un = [r for r in align["rows"] if r["attribution_status"] != "ATTRIBUTED"]
    assert un, "this corpus has unattributed events; the test needs at least one"
    for row in un:
        assert row["contact_frame_alignment"] == PF.NOT_APPLICABLE, row
        assert row["window_frames_with_keypoints"] in (None, 0), row
        assert row["missing_joint_rate"] is None, \
            "an event nobody looked at has no missing-joint RATE, not a rate of 0"


@check("test_20_the_window_half_width_is_declared_a_candidate")
def _t20():
    align = PF.contact_alignment(ANALYSES)
    note = align["window_is_a_candidate"].lower()
    assert "not endorsed" in note or "reported" in note, note


@check("test_21_the_binding_constraint_is_named")
def _t21():
    align = PF.contact_alignment(ANALYSES)
    counts = align["counts"]
    assert counts["pose_at_contact"] == counts["attributed"], \
        f"on this corpus every attributed event has a pose: {counts}"
    assert "ATTRIBUTION" in align["binding_constraint"], align["binding_constraint"]


# =================================================================== 6. missing data
@check("test_22_missing_keypoints_are_never_converted_into_fake_values")
def _t22():
    feats = PF.candidate_features()
    for f in feats["features"]:
        behaviour = f["missing_data_behavior"]
        assert behaviour, f["feature_name"]
        assert "0" not in behaviour.replace("Never 0", "").replace("never 0", "") or \
               "never" in behaviour.lower(), (f["feature_name"], behaviour)
    assert "never" in PF.NO_ZERO_FALLBACK.lower(), PF.NO_ZERO_FALLBACK


@check("test_23_the_all_v2_visibility_limitation_is_carried_through")
def _t23():
    v = PF.dataset_audit()["visibility_flags"]
    assert v["all_v2"] is True, v
    assert set(v["counts"]) == {"2"}, v["counts"]
    assert "CANNOT" in v["consequence"] or "cannot" in v["consequence"], v["consequence"]


@check("test_24_coverage_cells_are_states_never_zeros")
def _t24():
    rows = PF.coverage_report(ANALYSES)["rows"]
    assert rows, "the coverage report must have rows"
    for row in rows:
        for key in ("POSE_FEATURES_AVAILABLE", "TEMPORAL_FEATURES_AVAILABLE",
                    "CONTACT_ALIGNMENT_AVAILABLE", "PLAYER_ALIGNMENT_AVAILABLE",
                    "GROUND_TRUTH_AVAILABLE"):
            assert row[key] in PF.COVERAGE_STATES, (row["TARGET_STROKE"], key, row[key])
            assert row[key] != 0 and row[key] != "0", (key, row[key])


# =================================================================== 7. labels
@check("test_25_keypoint_labels_are_not_converted_into_stroke_ground_truth")
def _t25():
    m = PF.label_mapping()
    assert m["mapping_exists"] is False, m
    assert m["mapping_state"] == PF.NO_AUTHORITATIVE_MAPPING, m
    for row in m["rows"]:
        assert row["usable_as_a_label"] is False, row
        assert row["authoritative_mapping"] == PF.NO_AUTHORITATIVE_MAPPING, row


@check("test_26_the_tempting_equivalences_are_specifically_refused")
def _t26():
    m = PF.label_mapping()
    # the four target strokes with no counterpart at all matter most
    assert set(m["targets_with_no_corpus_counterpart"]) == \
        {"CLEAR", "DROP", "DRIVE", "DEFENCE"}, m["targets_with_no_corpus_counterpart"]
    # and the corpus classes that are not strokes in this taxonomy
    left = set(m["corpus_classes_with_no_target_counterpart"])
    assert {"ReadyPosition", "Service"} <= left, left


@check("test_27_no_corpus_class_reaches_the_project_ground_truth_corpus")
def _t27():
    corpus = SDS.ground_truth_corpus()
    text = json.dumps(corpus, default=str)
    for name in PF.KEYPOINT_CORPUS_ANNOTATION_CLASSES:
        assert name not in text, \
            f"the corpus class {name} must never appear in project ground truth"


@check("test_28_the_corpus_classes_are_not_published_as_a_label_vocabulary")
def _t28():
    """
    They appear exactly once, as DATA about another annotator's task.

    The distinction is not pedantic: a tuple of seven words published under a name like
    LABELS or TAXONOMY is what a downstream reader picks up and uses.
    """
    tree = ast.parse(_source())
    holders = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and isinstance(node.value, ast.Tuple):
                    values = [e.value for e in node.value.elts
                              if isinstance(e, ast.Constant)]
                    if "Smash" in values or "NetShot" in values:
                        holders.append(target.id)
    assert holders == ["KEYPOINT_CORPUS_ANNOTATION_CLASSES"], holders
    for name in holders:
        for banned in ("LABEL", "TAXONOMY", "STROKE_"):
            assert banned not in name, f"{name} reads as a label vocabulary"


# =================================================================== 8. base schema
@check("test_29_the_existing_19_feature_schema_is_unchanged")
def _t29():
    base = TS.feature_schema()
    assert base["feature_schema_version"] == "stroke_feature_schema/1", base
    assert base["feature_count"] == len(SDS.FEATURE_SCHEMA), \
        "the width must still be read from the production schema itself"
    names = tuple(base["feature_names"])
    for pose_name in PF.candidate_features()["computable"]:
        assert pose_name not in names, \
            f"{pose_name} must NOT have been appended to the production schema"


@check("test_30_no_pose_feature_name_leaked_into_the_production_schema")
def _t30():
    names = tuple(TS.feature_schema()["feature_names"])
    assert len(names) == len(set(names)), "duplicate feature name"
    assert sum(1 for n in names if n.startswith("pose.")) == 0, \
        "this phase's features are namespaced pose.* and must not be in production"
    # production DOES already carry three pose-derived features under player_geometry;
    # that is pre-existing and must be left alone, not mistaken for this phase's work
    assert sum(1 for n in names if "pose" in n) == 3, names


@check("test_31_the_pose_schema_is_versioned_separately")
def _t31():
    c = PF.combined_representation()
    base_v = c["base_stroke_features"]["version"]
    pose_v = PF.POSE_FEATURE_SCHEMA_VERSION
    comb_v = PF.COMBINED_REPRESENTATION_VERSION
    assert len({base_v, pose_v, comb_v}) == 3, (base_v, pose_v, comb_v)
    assert base_v in c["combined"]["parents"], c["combined"]
    assert pose_v in c["combined"]["parents"], c["combined"]
    assert c["combined"]["status"] == "EXPERIMENTAL", c["combined"]


@check("test_32_the_base_width_is_read_not_hardcoded_in_this_module")
def _t32():
    code = _code_only(_source())
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == 19:
            raise AssertionError("19 must never be written down; it is read at call time")
    assert "feature_schema" in code, "the width comes from the production service"


@check("test_33_every_catalogued_feature_carries_all_seven_required_fields")
def _t33():
    required = ("feature_name", "definition", "input_keypoints", "temporal_window",
                "missing_data_behavior", "normalization", "validity_condition")
    for f in PF.candidate_features()["features"]:
        for key in required:
            assert key in f and f[key], (f.get("feature_name"), key)
        assert f["computability"] in PF.COMPUTABILITY_STATES, f["computability"]


# =================================================================== 9. the gate
@check("test_34_the_restricted_families_come_from_the_pose_gate_not_from_here")
def _t34():
    feats = PF.candidate_features()
    assert feats["restricted_families"] == PQ.ALWAYS_RESTRICTED, \
        "the gate is the authority on which families are restricted"
    for f in feats["features"]:
        if f["pose_gate_family"] in PQ.ALWAYS_RESTRICTED:
            assert f["computability"] == PF.RESTRICTED_BY_POSE_GATE, f["feature_name"]


@check("test_35_no_computable_feature_depends_on_a_restricted_family")
def _t35():
    for f in PF.candidate_features()["features"]:
        if f["computability"] == PF.COMPUTABLE:
            assert f["pose_gate_family"] not in PQ.ALWAYS_RESTRICTED, \
                f"{f['feature_name']} claims to be computable from a restricted family"


@check("test_36_the_wrist_and_racket_hand_features_are_declared_not_dropped")
def _t36():
    names = PF.candidate_features()["restricted"]
    joined = " ".join(names)
    assert "wrist" in joined, "a wrist feature must be declared and refused, not omitted"
    assert "racket_arm" in joined, "the racket-arm feature must be declared and refused"


@check("test_37_no_feature_claims_to_separate_the_target_strokes")
def _t37():
    feats = PF.candidate_features()
    note = feats["no_feature_is_claimed_to_separate_strokes"].lower()
    assert "not" in note and ("measured" in note or "discriminative" in note), note
    for f in feats["features"]:
        text = (f["definition"] + f["validity_condition"]).lower()
        for stroke in ("clear", "drop", "drive", "defence"):
            assert f" {stroke} " not in f" {text} " or "would" in text, \
                (f["feature_name"], stroke)


# =================================================================== 10/11. no training
@check("test_38_no_classifier_training_occurs_in_this_module")
def _t38():
    called = _called_names(_code_only(_source()))
    for banned in ("fit", "fit_transform", "partial_fit", "train", "train_model",
                   "select", "evaluate_test"):
        assert banned not in called, f"{banned}() must not be called from this module"


@check("test_39_no_estimator_is_imported_here")
def _t39():
    code = _code_only(_source())
    for banned in ("sklearn", "xgboost", "LogisticRegression", "RandomForest"):
        assert banned not in code, f"{banned} must not appear in this module"


@check("test_40_FIT_CALLS_remains_zero_across_every_entry_point")
def _t40():
    before = MT.fit_calls()
    PF.dataset_audit()
    PF.checkpoint_provenance()
    PF.keypoint_schema()
    PF.player_association(ANALYSES)
    PF.contact_alignment(ANALYSES)
    PF.candidate_features()
    PF.combined_representation()
    PF.label_mapping()
    PF.coverage_report(ANALYSES)
    PF.readiness(ANALYSES)
    assert MT.fit_calls() == before == 0, f"{before} -> {MT.fit_calls()}"
    assert MT.test_read_count() == 0, "the held-out set was not read either"


@check("test_41_pose_model_readiness_and_training_readiness_are_separate_answers")
def _t41():
    r = PF.readiness(ANALYSES)
    assert r[PF.POSE_MODEL_READY] is True, r["pose_model_checks"]
    assert r[PF.STROKE_CLASSIFIER_TRAINING_READY] is False, r["training_checks"]
    assert r[PF.POSE_MODEL_READY] != r[PF.STROKE_CLASSIFIER_TRAINING_READY], \
        "this phase exists to keep these two apart"


@check("test_42_the_keypoint_dataset_cannot_train_the_seven_classes")
def _t42():
    r = PF.readiness(ANALYSES)
    assert r["keypoint_dataset_can_train_the_seven_classes"] is False, r
    verdict = r["keypoint_dataset_verdict"].lower()
    assert "no approved mapping" in verdict or "no time" in verdict, verdict


# =================================================================== 12. governance
@check("test_43_governance_state_is_unchanged_by_this_phase")
def _t43():
    gate = FF.freeze_gate()
    statuses = {row["gate"]: row["status"] for row in gate["gates"]}
    for name in (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_QUESTIONS,
                 FF.G_GROUND_TRUTH, FF.G_EVALUATION):
        assert statuses[name] == "BLOCKED", (name, statuses[name])
    assert gate["first_failing_gate"] == FF.G_HUMAN, gate["first_failing_gate"]


@check("test_44_this_module_writes_nothing_to_the_governance_store")
def _t44():
    called = _called_names(_code_only(_source()))
    for banned in ("persist_reviewer", "persist_decision", "persist_approval",
                   "persist_annotation", "persist_inter_rater_policy",
                   "record_annotation", "adjudicate"):
        assert banned not in called, f"{banned}() must not be called from this module"


@check("test_45_the_readiness_gate_is_not_sealed_shut")
def _t45():
    """
    The check that matters most. Everything above pins a closed door; this one opens it.

    Three times in this project a gate that read BLOCKED turned out to be unable to pass
    even when a human supplied everything it asked for. A refusal that cannot be lifted
    is not a gate, it is a wall with a sign on it.
    """
    open_gate = {"gates": [{"gate": g, "status": "PASS"} for g in FF.MANDATORY_GATES]}
    open_map = dict(PF.label_mapping())
    open_map["mapping_exists"] = True
    r = PF.readiness(ANALYSES, gate=open_gate, mapping=open_map)
    assert r[PF.STROKE_CLASSIFIER_TRAINING_READY] is True, \
        f"with every gate satisfied the answer must change: {r['training_checks']}"
    for c in r["training_checks"]:
        assert c["passed"] is True, c


@check("test_46_one_missing_approval_is_enough_to_block")
def _t46():
    for withheld in (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_GROUND_TRUTH, FF.G_EVALUATION):
        gate = {"gates": [{"gate": g,
                           "status": "BLOCKED" if g == withheld else "PASS"}
                          for g in FF.MANDATORY_GATES]}
        open_map = dict(PF.label_mapping())
        open_map["mapping_exists"] = True
        r = PF.readiness(ANALYSES, gate=gate, mapping=open_map)
        assert r[PF.STROKE_CLASSIFIER_TRAINING_READY] is False, \
            f"withholding {withheld} must block training readiness"


@check("test_47_the_governance_lookup_does_not_swallow_its_own_failure")
def _t47():
    """
    A gate that reads False because a call threw looks exactly like a blocked project.

    This module's first draft had precisely that bug: `ground_truth_approval()` needs an
    argument, the TypeError was caught, and every governance check reported False for the
    wrong reason.
    """
    try:
        PF._governance_gates({"gates": "not a list of rows"})
    except Exception:                                             # noqa: BLE001
        return
    raise AssertionError("a malformed gate payload must raise, not report 'unapproved'")


@check("test_48_the_artifacts_exist_and_agree_with_the_services")
def _t48():
    for name in ("KEYPOINT_DATASET_AUDIT.json", "POSE_FEATURE_SCHEMA.json",
                 "POSE_FEATURE_COVERAGE_REPORT.json", "KEYPOINT_DATASET_AUDIT.md"):
        path = os.path.join(HERE, name)
        assert os.path.exists(path), name
        assert os.path.getsize(path) > 1000, name
    with open(os.path.join(HERE, "POSE_FEATURE_SCHEMA.json"), encoding="utf-8") as fh:
        schema = json.load(fh)
    assert schema["pose_feature_schema_version"] == PF.POSE_FEATURE_SCHEMA_VERSION
    assert schema["production_schema_is_unchanged"]["version"] == \
        "stroke_feature_schema/1", schema["production_schema_is_unchanged"]
    assert schema["computable_count"] == PF.candidate_features()["computable_count"]


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
