"""
The dashboard's stroke-classification integration.

THE FAILURE THESE TESTS EXIST TO CATCH
    All ten features the classifier expects also exist, by name, in this project's own
    19-feature schema. Slicing ten of nineteen and calling predict() runs cleanly and
    returns confident labels from a model that has never seen those units - court
    fractions against metres, bearings in (-180, 180] against [0, 360). Nothing errors.

    test_06 is the one that matters: a vector from this project's pipeline must be
    REFUSED, not scored.

AND THE SERVE
    A serve has no contact coordinate anywhere in ShuttleSet22, so it has no vector. It
    comes back as UNREPRESENTABLE_SERVE with a null confidence, and test_08 proves no
    fabricated vector ever reaches the model.
"""
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.governance import model_release_status as release
from streamlit_app.services import stroke_classification_service as SC

_PASSED = []
_FAILED = []

OFFICIAL_RUN = os.path.join(HERE, "artifacts", "shuttleset22", "20260916T045933Z")
B5_RUN = os.path.join(HERE, "artifacts", "shuttleset22", "comparison",
                      "OPTION_B_5_FEATURE", "20260916T080827Z")
FREEZE = os.path.join(HERE, "artifacts", "shuttleset22",
                      "b5_comparison_20260916T052354Z", "baseline_freeze",
                      "checksums.json")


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


def _sample(limit=20):
    path = os.path.join(OFFICIAL_RUN, "dataset", "test.jsonl")
    rows = []
    with io.open(path, encoding="utf-8") as handle:
        handle.readline()
        for line in handle:
            row = json.loads(line)
            rows.append({"features": row["features"], "frame_num": row["frame_num"],
                         "player_id": row.get("player_name"),
                         "source_label": row["training_label"]})
            if len(rows) >= limit:
                break
    return rows


_BUNDLE = SC.load_classifier()


@check("test_01_the_classifier_loads_with_its_schema_and_class_map")
def _t01():
    assert _BUNDLE["strategy"] == "OPTION_B_10_FEATURE"
    assert len(_BUNDLE["feature_names"]) == 10
    assert _BUNDLE["feature_schema_version"] == "shuttleset22_option_b_10/1"
    assert _BUNDLE["class_map"]["class_count"] == 18
    assert _BUNDLE["model_name"] == "random_forest"


@check("test_02_a_missing_checkpoint_raises_rather_than_returning_a_stand_in")
def _t02():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        try:
            SC.load_classifier(tmp)
        except SC.ClassifierUnavailable as error:
            assert "no completed run" in str(error)
            return
    raise AssertionError("an empty run directory produced a classifier")


@check("test_03_the_feature_schema_is_read_from_the_checkpoint_not_restated")
def _t03():
    from src.features import shuttleset22_adapter as adapter
    declared = list(adapter.feature_names_for("OPTION_B_10_FEATURE"))
    assert _BUNDLE["feature_names"] == declared
    assert sorted(SC.TRAINED_DOMAIN) == sorted(declared), \
        "the domain table and the feature list disagree"


@check("test_04_a_valid_non_serve_record_is_classified_with_a_confidence")
def _t04():
    result = SC.classify(_sample(20), _BUNDLE)
    scored = [p for p in result["predictions"] if p["stroke_label"]
              and p["stroke_label"] != SC.UNREPRESENTABLE_SERVE]
    assert len(scored) == 20, len(scored)
    known = {c["label"] for c in _BUNDLE["class_map"]["classes"]}
    for prediction in scored:
        assert prediction["stroke_label"] in known, prediction["stroke_label"]
        assert 0.0 <= prediction["confidence"] <= 1.0
        assert prediction["feature_strategy"] == "OPTION_B_10_FEATURE"
        assert prediction["is_serve"] is False


@check("test_05_a_record_missing_a_feature_is_refused_not_imputed")
def _t05():
    record = _sample(1)[0]
    broken = dict(record["features"])
    broken.pop("motion.direction_change")
    result = SC.classify([dict(record, features=broken)], _BUNDLE)
    prediction = result["predictions"][0]
    assert prediction["stroke_label"] is None
    assert prediction["confidence"] is None
    assert prediction["warning"] == SC.WARN_MISSING_FEATURES
    assert "motion.direction_change" in prediction["validation"]["missing_features"]


@check("test_06_a_vector_from_this_projects_pipeline_is_refused")
def _t06():
    """
    The load-bearing test. The project's own 19-feature schema uses these ten names with
    different units - metres rather than court fractions, [0, 360) rather than
    (-180, 180]. Scoring one would return a confident, meaningless label.
    """
    pipeline_like = {
        "court_geometry.shuttle_court_x": 2.62,
        "court_geometry.shuttle_court_y": 0.76,
        "court_geometry.player_court_x": 2.90,
        "court_geometry.player_court_y": 4.60,
        "court_geometry.distance_to_net": 5.95,
        "motion.pre_contact_speed": 310.93,
        "motion.pre_contact_direction": 93.77,
        "motion.post_contact_speed": 385.66,
        "motion.post_contact_direction": 258.11,
        "motion.direction_change": 7.58,
    }
    result = SC.classify([{"features": pipeline_like, "frame_num": 1}], _BUNDLE)
    prediction = result["predictions"][0]
    assert prediction["stroke_label"] is None, \
        "a pipeline-domain vector was scored; it must be refused"
    assert prediction["warning"] == SC.WARN_OUT_OF_DOMAIN
    offending = {e["feature"] for e in
                 prediction["validation"]["out_of_domain_features"]}
    assert "motion.pre_contact_speed" in offending
    assert "court_geometry.player_court_y" in offending


@check("test_07_a_non_finite_value_is_refused")
def _t07():
    record = _sample(1)[0]
    for bad in (float("nan"), float("inf")):
        broken = dict(record["features"])
        broken["motion.pre_contact_speed"] = bad
        result = SC.classify([dict(record, features=broken)], _BUNDLE)
        assert result["predictions"][0]["warning"] == SC.WARN_NON_FINITE
        assert result["predictions"][0]["stroke_label"] is None


@check("test_08_a_serve_is_refused_and_no_vector_is_fabricated_for_it")
def _t08():
    for label in (SC.SHORT_SERVE, SC.LONG_SERVE):
        result = SC.classify(
            [{"features": None, "frame_num": 5, "player_id": "P",
              "source_label": label}], _BUNDLE)
        prediction = result["predictions"][0]
        assert prediction["is_serve"] is True
        assert prediction["stroke_label"] == SC.UNREPRESENTABLE_SERVE
        assert prediction["confidence"] is None
        assert prediction["warning"] == SC.WARN_SERVE
    # And the service never builds a vector: it has no feature-construction call at all.
    import ast
    source = io.open(os.path.join(HERE, "streamlit_app", "services",
                                  "stroke_classification_service.py"),
                     encoding="utf-8").read()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            name = (node.func.attr if isinstance(node.func, ast.Attribute)
                    else getattr(node.func, "id", None))
            assert name not in ("build_vector", "adapt", "to_court"), name


@check("test_09_the_summary_aggregates_what_actually_happened")
def _t09():
    records = _sample(10)
    records.append({"features": None, "frame_num": 99,
                    "source_label": SC.SHORT_SERVE})
    broken = dict(records[0]["features"])
    broken.pop("motion.direction_change")
    records.append({"features": broken, "frame_num": 100})
    summary = SC.classify(records, _BUNDLE)["summary"]
    assert summary["total_records"] == 12
    assert summary["classified_strokes"] == 10
    assert summary["unsupported_serves"] == 1
    assert summary["rejected_non_serves"] == 1
    assert summary["rejection_reasons"] == {SC.WARN_MISSING_FEATURES: 1}
    assert sum(summary["predicted_distribution"].values()) == 10
    assert 0.0 <= summary["average_confidence"] <= 1.0
    assert summary["low_confidence_predictions"] <= 10


@check("test_10_the_csv_and_json_exports_carry_the_status_and_limitations")
def _t10():
    result = SC.classify(_sample(5), _BUNDLE)
    rows = SC.to_csv_rows(result["predictions"])
    assert len(rows) == 5
    for column in ("frame_num", "stroke_label", "confidence", "is_serve",
                   "warning", "feature_strategy", "model_status"):
        assert column in rows[0], column

    payload = SC.export_payload(result)
    assert payload["status"]["research_status"] == release.RESEARCH_ONLY
    assert payload["status"]["production_ready"] is False
    joined = " ".join(payload["limitations"]).lower()
    assert "research only" in joined
    assert "serve" in joined and "contact coordinate" in joined
    assert "rally" in joined


@check("test_11_the_page_reports_research_only_and_cannot_claim_readiness")
def _t11():
    status = SC.model_status()
    assert status["research_status"] == release.RESEARCH_ONLY
    assert status["shippability"] == release.DO_NOT_SHIP
    assert status["production_ready"] is False
    assert status["model_status"] == "research_only"
    assert any(b["id"] == "SERVE_NOT_REPRESENTABLE" for b in status["blockers"])

    source = io.open(os.path.join(HERE, "streamlit_app", "dashboard", "views",
                                  "stroke_classification.py"),
                     encoding="utf-8").read()
    # The page must gate its claims through the release module, not decide for itself.
    assert "model_release_status" in source
    assert "may_display" in source
    for forbidden in release.FORBIDDEN_DISPLAY:
        assert release.may_display(forbidden) is False, forbidden


@check("test_12_the_official_b10_artifacts_are_unchanged")
def _t12():
    frozen = json.load(io.open(FREEZE, encoding="utf-8"))
    changed = []
    for rel, record in frozen["files"].items():
        digest = hashlib.sha256()
        with open(os.path.join(OFFICIAL_RUN, rel), "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != record["sha256"]:
            changed.append(rel)
    assert not changed, changed
    summary = json.load(io.open(os.path.join(OFFICIAL_RUN, "baseline",
                                             "final_summary.json"), encoding="utf-8"))
    assert summary["test"]["macro_f1"] == 0.4229


@check("test_13_the_provisional_b5_run_is_untouched")
def _t13():
    summary = json.load(io.open(os.path.join(B5_RUN, "baseline",
                                             "final_summary.json"), encoding="utf-8"))
    assert summary["approved_feature_strategy"] == "OPTION_B_5_FEATURE"
    assert summary["execution_scope"] == "comparison"
    assert summary["test"]["macro_f1"] == 0.2039
    assert os.path.exists(os.path.join(B5_RUN, "baseline", "checkpoints"))


@check("test_14_nothing_was_trained_and_no_strategy_was_promoted")
def _t14():
    import ast
    from src.governance import phase1_gate as gate
    assert gate.evaluate()["selected_strategy"] == "OPTION_B_10_FEATURE"
    for relative in (("streamlit_app", "services",
                      "stroke_classification_service.py"),
                     ("streamlit_app", "dashboard", "views",
                      "stroke_classification.py")):
        source = io.open(os.path.join(HERE, *relative), encoding="utf-8").read()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = (node.func.attr if isinstance(node.func, ast.Attribute)
                        else getattr(node.func, "id", None))
                assert name not in ("fit", "record_strategy", "approve",
                                    "record_label_decision"), (relative, name)


@check("test_15_the_dashboard_registries_still_agree")
def _t15():
    """Regression: the view registry and the navigation registry must not diverge."""
    from streamlit_app.dashboard import app
    from streamlit_app.dashboard.components import navigation
    keys = [section["key"] for section in navigation.SECTIONS]
    assert set(app.VIEWS) == set(keys), set(app.VIEWS).symmetric_difference(keys)
    assert "stroke_classification" in app.VIEWS
    assert callable(app.VIEWS["stroke_classification"])
    assert len(keys) == len(set(keys)), "a navigation key is duplicated"


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
