"""
The temporal stroke classifier: labels, modalities, dataset contract, inference, validation.

THE FAILURE THIS SUITE EXISTS TO CATCH
    An untrained model emitting a confident softmax. A randomly-initialised 9-logit head
    produces output that looks exactly like a prediction, and nothing about its shape reveals
    that it means nothing. So the untrained path is tested first and hardest.

A NOTE ON THE TRAINED-PATH FIXTURE
    Several tests build a real checkpoint from a randomly-initialised model and load it. That
    exercises the forward pass, the modality masking and the fusion policy end to end. It is
    NOT an accuracy measurement and no test here asserts that any prediction is correct -
    only that the plumbing carries it faithfully.
"""
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke_temporal import classifier as CL   # noqa: E402
from src.stroke_temporal import dataset as DS      # noqa: E402
from src.stroke_temporal import labels as LB       # noqa: E402
from src.stroke_temporal import modalities as MO   # noqa: E402
from src.stroke_temporal import validation as VL   # noqa: E402

_PASSED, _FAILED = [], []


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


def _raises(fn, fragment=""):
    try:
        fn()
    except (LB.LabelError, CL.ClassifierError, MO.ModalityError, DS.DatasetError) as exc:
        assert fragment.lower() in str(exc).lower(), (fragment, str(exc))
        return str(exc)
    raise AssertionError("expected a refusal containing %r" % fragment)


def m(v, unit="ratio"):
    return {"value": v, "unit": unit, "state": "MEASURED"}


SMASH_REC = {
    "feature_status": "AVAILABLE", "event_id": "ev1",
    "spatial": {"contact_height_m": m(2.7, "meters")},
    "shuttle_geometry": {"post_contact_speed": m(30.0, "meters_per_second"),
                         "shuttle_trajectory_angle": m(-35.0, "degrees"),
                         "shuttle_vertical_velocity": m(-18.0, "meters_per_second"),
                         "estimated_landing_normalised": m(0.5, "normalised")},
    "racket_geometry": {"racket_speed": m(19.0, "meters_per_second")},
    "court_geometry": {"player_to_net_distance_m": m(5.0, "meters")},
    "temporal": {"temporal_coverage_ratio": m(1.0)}}
EV = {"event_id": "ev1", "contact_frame": 500, "probability": 0.9,
      "window_start": 485, "window_end": 515}


def window(fill=0.1):
    import numpy as np
    return np.full((31, 104), fill, dtype="float64")


def sample(label="smash", match="M1", player="P1", **over):
    # The digest is derived from the match, because two matches in one video file would make
    # a match-disjoint split leak the video - and the leakage check is right to say so. A
    # fixture that reused one digest across matches made test_16 fail, correctly.
    row = {"sample_id": "s_%s_%s" % (match, label), "video_id": "V_" + match,
           "video_sha256": ("%s" % match).ljust(64, "0"),
           "match_id": match, "player_id": player,
           "contact_frame": 500, "window_start": 485, "window_end": 515, "fps": 30.0,
           "label": label, "annotation_status": "APPROVED", "rights_status": "VERIFIED",
           "taxonomy_version": "production_9_class_v1", "reviewer_id": "a-reviewer",
           "feature_quality": 0.9,
           # two independent passes (owner decision 2026-10-12: one pass is never final)
           "resolved_via": "AGREED", "annotator": ["a-reviewer", "b-reviewer"]}
    row.update(over)
    return row


class Checkpoint:
    """A real 9-class checkpoint from random weights. A fixture, never an accuracy claim."""

    def __enter__(self):
        import torch
        self.dir = tempfile.mkdtemp(prefix="tsc_")
        clf = CL.TemporalStrokeClassifier()
        net = clf.build()
        self.path = os.path.join(self.dir, "random_9class.pt")
        torch.save({"state_dict": net.state_dict(), "n_classes": 9,
                    "classes": LB.classes()}, self.path)
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)
        return False


# ------------------------------------------------------------------ taxonomy
@check("test_01_exactly_nine_classes_in_frozen_order")
def _t01():
    c = LB.classes()
    assert c == ["smash", "drop", "clear", "drive", "lift", "net_shot",
                 "high_serve", "flick_serve", "low_serve"], c
    assert len(set(c)) == 9
    assert LB.label_to_index()["smash"] == 0
    assert LB.index_to_label()[8] == "low_serve"
    assert set(LB.serve_classes()) == {"high_serve", "flick_serve", "low_serve"}


@check("test_02_forbidden_labels_are_refused_not_mapped")
def _t02():
    for bad in ("serve", "generic_serve", "push", "push_shot", "block", "block_shot",
                "net_kill", "kill", "press", "Service", "forehand", "backhand"):
        _raises(lambda b=bad: LB.validate(b), "")
    for good in LB.classes():
        assert LB.validate(good) == good


@check("test_03_no_source_mapping_exists_in_the_label_module")
def _t03():
    src = io.open(LB.__file__, encoding="utf-8").read()
    body = src.split('"""', 2)[-1]
    for pattern in ('"push": "drive"', "'push': 'drive'", '"block": "net_shot"',
                    '"kill": "smash"', '"serve": "high_serve"', '"serve": "low_serve"'):
        assert pattern not in body, "a prohibited mapping exists: %s" % pattern
    assert "no push->drive" in src or "no_source_mapping_exists" in src


@check("test_04_review_states_are_not_classes")
def _t04():
    for state in LB.REVIEW_STATES:
        assert state not in LB.classes()
        assert state.lower() not in LB.classes()
    assert len(LB.classes()) == 9, "a review state took a logit"
    d = LB.describe()
    assert "never occupy a model logit" in d["review_states_are_not_classes"]


# ------------------------------------------------------------------ modalities
@check("test_05_every_feature_column_belongs_to_exactly_one_modality")
def _t05():
    d = MO.describe()
    assert d["feature_count"] == 104, d["feature_count"]
    assert d["window"] == 31 and d["pre_frames"] == 15 and d["post_frames"] == 15
    assert d["every_column_is_grouped"] is True
    total = sum(d["columns_per_modality"].values())
    assert total == 104, d["columns_per_modality"]
    g = MO.groups()
    seen = [i for cols in g.values() for i in cols]
    assert len(seen) == len(set(seen)) == 104, "a column is in two modalities or none"


@check("test_06_the_racket_modality_is_empty_and_says_why")
def _t06():
    d = MO.describe()
    assert d["columns_per_modality"]["racket"] == 0
    assert d["racket_features_present"] is False
    assert "distribution mismatch" in d["racket_absent_reason"]
    assert d["racket_proxy"]


@check("test_07_two_ablation_arms_are_degenerate_and_are_flagged")
def _t07():
    a = MO.ablation_arms()
    assert a["arm_count"] == 7
    assert a["degenerate_arms"] == ["B_pose_racket", "D_pose_racket_shuttle"], \
        a["degenerate_arms"]
    assert a["distinguishable_arm_count"] == 5
    assert a["arms"]["B_pose_racket"]["identical_to"] == "A_pose_only"
    assert a["arms"]["D_pose_racket_shuttle"]["identical_to"] == "C_pose_shuttle"
    assert a["why_arms_are_degenerate"]
    # and the non-degenerate arms genuinely differ in column count
    counts = [a["arms"][k]["column_count"] for k in
              ("A_pose_only", "C_pose_shuttle", "E_pose_racket_shuttle_court",
               "F_all_modalities")]
    assert counts == sorted(set(counts)), counts


@check("test_08_masking_uses_NaN_and_presence_flags_never_zero_values")
def _t08():
    import numpy as np
    w = window(fill=0.7)
    masked = MO.mask_modalities(w, ["shuttle"])
    cols = MO.groups()["shuttle"]
    names = list(MO.FB.FEATURE_NAMES)
    flag = names.index("shuttle.present")
    value_cols = [c for c in cols if c != flag]
    assert np.all(np.isnan(masked[:, value_cols])), \
        "a masked shuttle value is not NaN; zero-filling would present absence as 0.0"
    assert np.all(masked[:, flag] == 0.0), "the presence flag was not cleared"
    # untouched modalities survive
    pose = MO.groups()["pose"]
    assert np.all(masked[:, pose] == 0.7)


@check("test_09_select_modalities_is_the_complement_of_masking")
def _t09():
    import numpy as np
    w = window(0.5)
    only_pose = MO.select_modalities(w, ["pose"])
    assert np.all(only_pose[:, MO.groups()["pose"]] == 0.5)
    for mod in ("shuttle", "player", "court", "joint_kinematics"):
        cols = [c for c in MO.groups()[mod]
                if list(MO.FB.FEATURE_NAMES)[c] not in
                ("shuttle.present", "player.present", "opponent.present",
                 "context.court_valid")]
        if cols:
            assert np.all(np.isnan(only_pose[:, cols])), mod


@check("test_10_an_unknown_modality_is_refused")
def _t10():
    _raises(lambda: MO.mask_modalities(window(), ["racquet"]), "unknown modality")
    _raises(lambda: MO.mask_modalities([[1, 2, 3]], ["pose"]), "expected a")


# ------------------------------------------------------------------ dataset
@check("test_11_the_dataset_contract_is_a_conjunction")
def _t11():
    assert DS.check_sample(sample()) == [], DS.check_sample(sample())
    for field, bad in (("rights_status", "REVIEW_REQUIRED"), ("rights_status", None),
                       ("annotation_status", "PENDING"), ("annotation_status", "UNCERTAIN"),
                       ("label", "serve"), ("label", "block"), ("label", None),
                       ("taxonomy_version", "production_9class_v1"),
                       ("reviewer_id", None), ("feature_quality", 0.2),
                       ("resolved_via", None), ("resolved_via", "SINGLE_PASS"),
                       ("annotator", ["a-reviewer"]), ("annotator", ["x", "x"]),
                       ("annotator", "a-reviewer")):
        reasons = DS.check_sample(sample(**{field: bad}))
        assert reasons, "%s=%r was accepted" % (field, bad)


@check("test_12_an_incomplete_or_off_centre_window_is_refused")
def _t12():
    assert DS.check_sample(sample(window_end=505)), "a 21-frame window was accepted"
    assert DS.check_sample(sample(window_start=None)), "missing bounds accepted"
    off = sample(contact_frame=490)
    reasons = DS.check_sample(off)
    assert any("centred" in r or "inside" in r for r in reasons), reasons


@check("test_13_blocked_training_sources_are_refused_by_name")
def _t13():
    for src in ("BFMD", "bfmd_offline", "BWF TV", "BWF"):
        reasons = DS.check_sample(sample(source_dataset=src))
        assert any("blocked training source" in r for r in reasons), (src, reasons)
    assert DS.check_sample(sample(source_dataset="OWN_FOOTAGE")) == []


@check("test_14_zero_eligible_is_explained_not_silent")
def _t14():
    el = DS.eligible()
    assert el["eligible_count"] == 0, "expectation stale: samples now exist"
    assert el["classes_with_zero"] == LB.classes()
    assert el["all_nine_represented"] is False
    r = DS.report()
    assert r["training_possible"] is False
    assert r["training_blocked_because"]
    assert "0 eligible samples" in r["training_blocked_because"]


@check("test_15_a_split_needs_three_matches_and_says_so_otherwise")
def _t15():
    s = DS.split([])
    assert s["possible"] is False
    assert "at least 3 matches" in s["reason"]
    assert s["counts"] == {"train": 0, "val": 0, "test": 0}
    one = DS.split([sample(match="M1"), sample(match="M2")])
    assert one["possible"] is False, "a 2-match split was produced"


@check("test_16_a_match_disjoint_split_has_no_leakage")
def _t16():
    rows = []
    for i in range(1, 7):
        for lab in ("smash", "drop", "clear"):
            rows.append(sample(label=lab, match="M%d" % i, player="P%d" % i))
    s = DS.split(rows)
    assert s["possible"] is True
    assert s["no_leakage"] is True, s["leakage"]
    for key in ("match_id", "video_id", "video_sha256", "sample_id"):
        assert s["leakage"][key] == [], (key, s["leakage"][key])
    assert all(s["counts"][side] > 0 for side in ("train", "val", "test")), s["counts"]
    assert s["match_independent_split_supported"] is True


@check("test_17_player_independence_is_measured_not_claimed")
def _t17():
    # every match has its own player -> disjoint components -> supported
    rows = [sample(match="M%d" % i, player="P%d" % i) for i in range(1, 7)]
    s = DS.split(rows)
    assert s["player_component_count"] == 6, s["player_components"]
    assert s["player_independent_split_supported"] is True

    # one shared player across every match -> one component -> NOT supported
    shared = []
    for i in range(1, 7):
        shared.append(sample(match="M%d" % i, player="SHARED"))
        shared.append(sample(match="M%d" % i, player="P%d" % i))
    s2 = DS.split(shared)
    assert s2["player_component_count"] == 1, s2["player_components"]
    assert s2["player_independent_split_supported"] is False
    assert "No player-independent split exists" in s2["player_independence_note"]
    assert s2["players_shared_across_splits"], "sharing was not reported"


# ------------------------------------------------------------------ classifier
@check("test_18_an_untrained_model_never_returns_a_label")
def _t18():
    clf = CL.TemporalStrokeClassifier()
    assert clf.state == CL.UNTRAINED
    p = clf.predict(window(), event_id="e")
    assert p["model_label"] is None, "an untrained model produced a label"
    assert p["model_confidence"] is None
    assert p["model_scores"] == {}
    assert p["decision_state"] == LB.INSUFFICIENT_EVIDENCE
    assert "UNTRAINED" in " ".join(p["reasons"])


@check("test_19_an_incomplete_window_is_refused_before_any_forward_pass")
def _t19():
    clf = CL.TemporalStrokeClassifier()
    p = clf.predict(window(), temporal_window_complete=False)
    assert p["model_label"] is None
    assert "TEMPORAL_WINDOW_INCOMPLETE" in p["reasons"]


@check("test_20_a_wrong_window_shape_is_refused")
def _t20():
    clf = CL.TemporalStrokeClassifier()
    import numpy as np
    for bad in (np.zeros((21, 104)), np.zeros((31, 50)), np.zeros((31,))):
        p = clf.predict(bad)
        assert p["model_label"] is None
        assert any("SHAPE" in r for r in p["reasons"]), (bad.shape, p["reasons"])


@check("test_21_the_twelve_class_bfmd_checkpoints_are_refused_by_name")
def _t21():
    for name in CL.FORBIDDEN_CHECKPOINTS:
        _raises(lambda n=name: CL.TemporalStrokeClassifier(checkpoint=n),
                "12-class")
    assert "BFMD_offline_tcn.pt" in CL.FORBIDDEN_CHECKPOINTS


@check("test_22_a_real_nine_class_checkpoint_loads_and_predicts")
def _t22():
    with Checkpoint() as ck:
        clf = CL.TemporalStrokeClassifier(checkpoint=ck.path)
        assert clf.state == CL.TRAINED
        p = clf.predict(window(), event_id="e")
        assert p["model_label"] in LB.classes(), p["model_label"]
        assert 0.0 <= p["model_confidence"] <= 1.0
        assert set(p["model_scores"]) == set(LB.classes())
        assert abs(sum(p["model_scores"].values()) - 1.0) < 0.01
        assert p["latency_ms"] >= 0.0


@check("test_23_inference_is_deterministic")
def _t23():
    with Checkpoint() as ck:
        clf = CL.TemporalStrokeClassifier(checkpoint=ck.path)
        a = clf.predict(window(0.3))
        b = clf.predict(window(0.3))
        assert a["model_scores"] == b["model_scores"]
        assert a["model_label"] == b["model_label"]


@check("test_24_modality_ablation_changes_the_active_columns")
def _t24():
    for mods, expected in (("pose",), None), (("pose", "shuttle"), None):
        clf = CL.TemporalStrokeClassifier(modalities=list(mods))
        d = clf.describe()
        assert d["modalities_used"] == list(mods)
        assert d["active_column_count"] == sum(
            MO.describe()["columns_per_modality"][m] for m in mods)
    _raises(lambda: CL.TemporalStrokeClassifier(modalities=["nope"]), "unknown modality")


# ------------------------------------------------------------------ validation
@check("test_25_the_model_is_primary_and_rules_validate")
def _t25():
    with Checkpoint() as ck:
        clf = CL.TemporalStrokeClassifier(checkpoint=ck.path)
        p = clf.predict(window(), event_id="ev1")
        # force the model onto smash so agreement is testable with the smash-shaped record
        p["model_label"], p["model_confidence"] = "smash", 0.9
        out = VL.StrokeValidationFusion().validate(
            p, shot_feature_record=SMASH_REC, contact_event=EV,
            rally_context={"is_rally_opening": False}, video_id="V")
        assert out["stroke"]["label"] == "smash", out["stroke"]
        assert out["stroke"]["state"] == LB.CONFIDENT
        assert out["validation"]["rule_agreement"] is True
        assert out["validation"]["physical_consistency"] == "CONSISTENT"
        assert out["evidence"]["rule_label"] == "smash"
        assert out["evidence"]["explanation"]["evidence_for"], \
            "a decision was made with no supporting evidence listed"


@check("test_26_model_rule_disagreement_is_ambiguous")
def _t26():
    p = {"classifier_version": "t", "model_state": CL.TRAINED, "model_label": "lift",
         "model_confidence": 0.95, "model_scores": {}, "event_id": "ev1",
         "latency_ms": 0.0, "reasons": []}
    out = VL.StrokeValidationFusion().validate(
        p, shot_feature_record=SMASH_REC, contact_event=EV,
        rally_context={"is_rally_opening": False})
    assert out["stroke"]["label"] is None, out["stroke"]
    assert out["stroke"]["state"] == LB.AMBIGUOUS
    assert out["validation"]["rule_agreement"] is False
    assert out["validation"]["abstained"] is True
    assert out["validation"]["physical_consistency"] in ("CONTRADICTED", "PARTIAL_SUPPORT")


@check("test_27_a_confident_model_cannot_override_the_rules")
def _t27():
    for conf in (0.99, 1.0):
        p = {"classifier_version": "t", "model_state": CL.TRAINED, "model_label": "drop",
             "model_confidence": conf, "model_scores": {}, "event_id": "ev1",
             "latency_ms": 0.0, "reasons": []}
        out = VL.StrokeValidationFusion().validate(
            p, shot_feature_record=SMASH_REC, contact_event=EV,
            rally_context={"is_rally_opening": False})
        assert out["stroke"]["label"] is None, conf
        assert out["stroke"]["state"] == LB.AMBIGUOUS


@check("test_28_serve_gating_works_in_both_directions")
def _t28():
    fus = VL.StrokeValidationFusion()
    # a model naming a serve on a mid-rally contact is contradicted
    p = {"classifier_version": "t", "model_state": CL.TRAINED,
         "model_label": "high_serve", "model_confidence": 0.95, "model_scores": {},
         "event_id": "ev1", "latency_ms": 0.0, "reasons": []}
    out = fus.validate(p, shot_feature_record=SMASH_REC, contact_event=EV,
                       rally_context={"is_rally_opening": False})
    assert out["stroke"]["label"] is None
    assert out["stroke"]["state"] == LB.AMBIGUOUS
    assert out["validation"]["physical_consistency"] == \
        "SERVE_CONTEXT_CONTRADICTS_MODEL"

    # a model naming a rally class on a rally-opening below-waist contact is contradicted
    low = dict(SMASH_REC)
    low["spatial"] = {"contact_height_m": m(1.0, "meters")}
    p2 = dict(p); p2["model_label"] = "lift"
    out2 = fus.validate(p2, shot_feature_record=low, contact_event=EV,
                        rally_context={"is_rally_opening": True})
    assert out2["stroke"]["label"] is None
    assert out2["validation"]["physical_consistency"] == \
        "SERVE_CONTEXT_CONTRADICTS_MODEL"


@check("test_29_low_model_confidence_abstains")
def _t29():
    p = {"classifier_version": "t", "model_state": CL.TRAINED, "model_label": "smash",
         "model_confidence": 0.2, "model_scores": {}, "event_id": "ev1",
         "latency_ms": 0.0, "reasons": []}
    out = VL.StrokeValidationFusion().validate(
        p, shot_feature_record=SMASH_REC, contact_event=EV,
        rally_context={"is_rally_opening": False})
    assert out["stroke"]["label"] is None
    assert out["stroke"]["state"] == LB.UNCERTAIN


@check("test_30_missing_evidence_abstains_rather_than_forcing_a_class")
def _t30():
    fus = VL.StrokeValidationFusion()
    p = {"classifier_version": "t", "model_state": CL.TRAINED, "model_label": "smash",
         "model_confidence": 0.95, "model_scores": {}, "event_id": "ev1",
         "latency_ms": 0.0, "reasons": []}
    for name, rec in (
            ("unavailable_upstream", {"feature_status": "UNAVAILABLE",
                                      "event_id": "ev1"}),
            ("no_record", None)):
        out = fus.validate(p, shot_feature_record=rec, contact_event=EV,
                           rally_context={"is_rally_opening": False})
        assert out["stroke"]["label"] is None, name
        assert out["stroke"]["state"] in (LB.INSUFFICIENT_EVIDENCE, LB.UNCERTAIN), name


@check("test_31_the_output_schema_matches_the_brief")
def _t31():
    with Checkpoint() as ck:
        clf = CL.TemporalStrokeClassifier(checkpoint=ck.path)
        p = clf.predict(window(), event_id="ev1")
        p["model_label"], p["model_confidence"] = "smash", 0.9
        out = VL.StrokeValidationFusion().validate(
            p, shot_feature_record=SMASH_REC, contact_event=EV,
            rally_context={"is_rally_opening": False})
    for top in ("event_id", "stroke", "model", "evidence", "validation", "latency_ms",
                "versions"):
        assert top in out, top
    for k in ("label", "confidence", "state"):
        assert k in out["stroke"], k
    for k in ("version", "scores"):
        assert k in out["model"], k
    for k in ("contact_confidence", "feature_quality", "rule_scores",
              "temporal_window_complete"):
        assert k in out["evidence"], k
    for k in ("rule_agreement", "abstained"):
        assert k in out["validation"], k
    assert out["versions"]["calibration_status"] == "NOT_CALIBRATED"
    assert "NOT a probability" in out["confidence_semantics"] or \
        "not a probability" in out["confidence_semantics"].lower()


@check("test_32_no_field_is_called_a_probability")
def _t32():
    p = {"classifier_version": "t", "model_state": CL.TRAINED, "model_label": "smash",
         "model_confidence": 0.9, "model_scores": {}, "event_id": "ev1",
         "latency_ms": 0.0, "reasons": []}
    out = VL.StrokeValidationFusion().validate(
        p, shot_feature_record=SMASH_REC, contact_event=EV,
        rally_context={"is_rally_opening": False})
    def walk(node, path=""):
        if isinstance(node, dict):
            for k, v in node.items():
                assert "probabilit" not in k.lower(), "%s%s" % (path, k)
                walk(v, path + k + ".")
    walk(out)


@check("test_33_laya_is_not_required_and_not_imported")
def _t33():
    import ast
    for name in ("labels", "modalities", "dataset", "classifier", "validation"):
        path = os.path.join(HERE, "src", "stroke_temporal", "%s.py" % name)
        src = io.open(path, encoding="utf-8").read()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = ((getattr(node, "module", "") or "") + " " +
                       " ".join(a.name for a in node.names)).lower()
                assert "laya" not in mod, (name, mod)
        # the word may appear in prose explaining that Laya is optional
        assert "stroke_decision.laya" not in src, name
    cfg = json.load(io.open(os.path.join(HERE, "config",
                                         "temporal_stroke_classifier.json"),
                            encoding="utf-8"))
    assert "Laya is never consulted" in cfg["laya_is_not_required"]


@check("test_34_the_existing_seven_class_contract_is_untouched")
def _t34():
    path = os.path.join(HERE, "streamlit_app", "services",
                        "stroke_annotation_service.py")
    src = io.open(path, encoding="utf-8").read()
    assert "NOT_A_SHOT" in src, "the 7-class contract appears modified"
    assert "stroke_temporal" not in src


@check("test_35_nothing_here_trains_or_fabricates_a_sample")
def _t35():
    for name in ("labels", "modalities", "dataset", "classifier", "validation"):
        src = io.open(os.path.join(HERE, "src", "stroke_temporal", "%s.py" % name),
                      encoding="utf-8").read()
        for banned in (".backward(", "optimizer", "optim.", ".step()"):
            assert banned not in src, (name, banned)
    # the dataset module reads only the annotation outputs
    src = io.open(DS.__file__, encoding="utf-8").read()
    assert 'io.open(path, "w"' not in src and 'io.open(path, "a"' not in src, \
        "the dataset module writes to a source file"


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
