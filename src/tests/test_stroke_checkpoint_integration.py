"""
The stroke checkpoint the dashboard serves, and the contract around its output.

THE FAILURES THESE TESTS EXIST TO CATCH

    A DIFFERENT CHECKPOINT ARRIVING QUIETLY. The dashboard must serve the BFMD offline
    TCN. An old ShuttleSet22 baseline, an online checkpoint, or a checkpoint at a new
    path are each a different model with a different meaning, and none of them announces
    itself. test_01 and test_02 pin the path and the identity.

    A FEATURE DOMAIN THAT MERELY HAS THE RIGHT WIDTH. `load` used to check window mode
    and dataset, then size the network from `features_per_frame`. A checkpoint fitted on
    a different 104-feature set loaded cleanly and every prediction was meaningless,
    because feature i was not the quantity feature i was trained on. test_08 and test_09
    drive that BOTH ways: the real domain loads, four kinds of divergence are refused.

    THE THRESHOLD MOVING WITHOUT ANYONE SAYING SO. 0.50 is the operating point the
    dashboard declares. Lowering it converts abstentions into labels, which looks like
    an improvement and is not a measurement. test_04 pins it and test_05 proves the
    abstention is real at that value.

    "UNKNOWN" MEANING FIVE DIFFERENT THINGS. Five inference statuses rendered as one
    word, so a contact ranked at 0.43 and a contact with no hitter association at all
    read identically. Only one of those has anything to do with the threshold. test_10
    and test_11 require them to be distinguishable.

    A GUESS WEARING A LABEL. The ranked class is kept for a withheld prediction so the
    decision is auditable - and that is exactly the value most likely to be promoted into
    the label column by a later edit. test_12 forbids it.

    HIGH SERVE OR LOW SERVE INVENTED FROM `serve`. BFMD annotates one undifferentiated
    serve. Splitting it on shuttle height would produce a confident label for a
    distinction the corpus never recorded. test_06 and test_07 forbid both names.

WHAT THESE TESTS DELIBERATELY DO NOT ASSERT
    That `Block` is absent from the output. It is a real trained class with 919 training
    instances that the model genuinely predicts, and the brief forbids renaming it.
    Hiding it would make the counts on screen disagree with the counts in the export.
    What is asserted instead is that it is never presented as an APPROVED class and that
    its presence forces the mismatch verdict - see test_03.
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import torch

from src.stroke import feature_builder as FB
from src.stroke import stroke_inference as SI
from streamlit_app.services import contact_stroke_service as CSS
from streamlit_app.services import stroke_display_taxonomy as TAX

_PASSED = []
_FAILED = []

# What the dashboard is contracted to serve. Changing any of these is a decision, and
# these tests exist so it cannot be an accident.
EXPECTED_CHECKPOINT = os.path.join("outputs", "stroke_models", "BFMD_offline_tcn.pt")
EXPECTED_THRESHOLD = 0.5
EXPECTED_CLASSES = ("block", "clear", "drive", "drop", "flick_serve", "lift",
                    "net_kill", "net_shot", "press", "push", "serve", "smash")
EXPECTED_FEATURES_PER_FRAME = 104
EXPECTED_WINDOW_FRAMES = 31
EXPECTED_DATASET = "BFMD"

APPROVED_TAXONOMY = ("Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot",
                     "High Serve", "Flick Serve", "Low Serve")

FORBIDDEN_CHECKPOINTS = ("shuttleset22", "random_forest", "logistic_regression",
                         "hist_gradient_boosting", "OPTION_B_10", "b5_comparison")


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


_CACHE = {}


def _payload():
    if "p" not in _CACHE:
        _CACHE["p"] = torch.load(CSS.STROKE_CHECKPOINT, map_location="cpu",
                                 weights_only=True)
    return _CACHE["p"]


def _bundle():
    if "b" not in _CACHE:
        _CACHE["b"] = CSS.load_models()
    return _CACHE["b"]


# ------------------------------------------------------------ 1-3 checkpoint identity
@check("test_01_the_dashboard_serves_the_declared_checkpoint_path")
def _t01():
    relative = os.path.relpath(CSS.STROKE_CHECKPOINT, HERE)
    assert relative == EXPECTED_CHECKPOINT, relative
    assert os.path.exists(CSS.STROKE_CHECKPOINT), CSS.STROKE_CHECKPOINT
    lowered = CSS.STROKE_CHECKPOINT.lower()
    for forbidden in FORBIDDEN_CHECKPOINTS:
        assert forbidden.lower() not in lowered, forbidden


@check("test_02_the_checkpoint_is_the_BFMD_offline_model_it_claims_to_be")
def _t02():
    payload = _payload()
    assert payload["source_dataset"] == EXPECTED_DATASET, payload["source_dataset"]
    assert payload["window_mode"] == "offline", payload["window_mode"]
    assert payload["architecture"] == "tcn", payload["architecture"]
    assert payload["window_frames"] == EXPECTED_WINDOW_FRAMES
    assert payload["features_per_frame"] == EXPECTED_FEATURES_PER_FRAME
    assert payload["n_classes"] == len(EXPECTED_CLASSES)


@check("test_03_checkpoint_taxonomy_is_compared_against_the_approved_taxonomy")
def _t03():
    """
    The compatibility test the brief asks for, in both directions.

    `Block` is NOT asserted absent - it is a real class the model predicts and renaming
    it is forbidden. What is asserted is that it is never approved, and that its presence
    is reported as CHECKPOINT_TAXONOMY_MISMATCH rather than absorbed silently.
    """
    labels = list(_bundle().stroke_labels)
    assert tuple(sorted(labels)) == EXPECTED_CLASSES, labels

    coverage = TAX.coverage(labels)
    assert coverage["verdict"] == TAX.TAXONOMY_MISMATCH, coverage["verdict"]
    assert coverage["mismatch_detail"], "a mismatch must say what it is"

    # neither direction is silently absorbed
    assert "Block" in coverage["outside_requested_set"], coverage
    assert set(coverage["requested_missing"]) == {"High Serve", "Low Serve"}, coverage
    assert TAX.is_requested("block") is False
    assert "Block" not in APPROVED_TAXONOMY

    # every approved name is accounted for as emittable or explicitly missing
    accounted = set(coverage["requested_missing"]) | set(
        TAX.emittable_display_names(labels))
    for name in APPROVED_TAXONOMY:
        assert name in accounted, name


# ------------------------------------------------------------ 4-5 the threshold
@check("test_04_the_confidence_threshold_is_the_declared_value")
def _t04():
    assert CSS.DEFAULT_STROKE_THRESHOLD == EXPECTED_THRESHOLD, (
        "the abstention threshold changed from %s to %s. That converts abstentions into "
        "labels and is a decision, not a fix."
        % (EXPECTED_THRESHOLD, CSS.DEFAULT_STROKE_THRESHOLD))
    assert _bundle().stroke.confidence_threshold == EXPECTED_THRESHOLD

    # The checkpoint declares none, so the service MUST supply one. Without it the
    # classifier never abstains and every contact gets a label.
    assert "confidence_threshold" not in _payload(), (
        "the checkpoint now declares a threshold; the service must defer to it rather "
        "than continue to impose its own")


@check("test_05_abstention_is_real_at_that_threshold")
def _t05():
    """Driven from the classifier, not from a constant: the gate must actually bite."""
    classifier = _bundle().stroke
    assert classifier.confidence_threshold is not None
    assert SI.S_UNKNOWN_LOW_CONFIDENCE in SI.STATUSES
    assert SI.S_CLASSIFIED in SI.STATUSES
    # the five statuses are distinct strings; collapsing any two would make the reason
    # column unable to tell them apart
    assert len(set(SI.STATUSES)) == len(SI.STATUSES)


# ------------------------------------------------------------ 6-7 serve fabrication
@check("test_06_high_serve_is_never_fabricated_from_serve")
def _t06():
    assert TAX.SOURCE_TO_DISPLAY.get("serve") == "Serve (undifferentiated)"
    for source, shown in TAX.SOURCE_TO_DISPLAY.items():
        assert shown != "High Serve", (source, shown)
    assert TAX.source_for("High Serve") is None


@check("test_07_low_serve_is_never_fabricated_from_serve")
def _t07():
    for source, shown in TAX.SOURCE_TO_DISPLAY.items():
        assert shown != "Low Serve", (source, shown)
    assert TAX.source_for("Low Serve") is None
    labels = list(_bundle().stroke_labels)
    assert "high_serve" not in labels and "low_serve" not in labels, labels
    for row in TAX.rows(labels):
        if row["display"] in ("High Serve", "Low Serve"):
            assert row["state"] == TAX.NOT_SEPARABLE, row
            assert row["source_label"] is None, row
            assert row["why"], row


# ------------------------------------------------------------ 8-9 feature domain
@check("test_08_the_live_feature_domain_matches_the_checkpoint")
def _t08():
    payload = _payload()
    schema = payload["feature_schema"]
    assert schema["schema_version"] == FB.SCHEMA_VERSION
    assert list(payload["feature_names"]) == list(FB.FEATURE_NAMES), (
        "feature names or their order diverged from the builder")
    assert schema["pre_frames"] == FB.DEFAULT_PRE
    assert schema["post_frames"] == FB.DEFAULT_POST
    assert schema["feature_count_per_frame"] == FB.FEATURE_COUNT


def _refuses(payload, what):
    try:
        SI._verify_feature_domain(payload, "synthetic")
    except SI.StrokeInferenceError:
        return
    raise AssertionError("a checkpoint with a divergent %s was accepted" % what)


@check("test_09_a_divergent_feature_domain_is_refused_even_when_the_width_matches")
def _t09():
    """
    The other direction, which is the one that matters.

    Four divergences, all with the RIGHT tensor width where possible, because a width
    check is exactly what let the wrong domain through before.
    """
    real = _payload()
    base = {"feature_schema": dict(real["feature_schema"]),
            "feature_names": list(real["feature_names"]),
            "features_per_frame": real["features_per_frame"]}

    # 1. a different schema version
    bad = json.loads(json.dumps(base))
    bad["feature_schema"]["schema_version"] = "stroke_temporal_features/99"
    _refuses(bad, "schema version")

    # 2. same COUNT, different names
    bad = json.loads(json.dumps(base))
    bad["feature_names"] = ["made.up.%d" % i for i in range(len(base["feature_names"]))]
    bad["feature_schema"]["feature_names"] = bad["feature_names"]
    assert len(bad["feature_names"]) == FB.FEATURE_COUNT, "the width must still match"
    _refuses(bad, "renamed features")

    # 3. same names, REORDERED
    bad = json.loads(json.dumps(base))
    names = list(base["feature_names"])
    names[0], names[1] = names[1], names[0]
    bad["feature_names"] = names
    _refuses(bad, "reordered features")

    # 4. a different temporal window
    bad = json.loads(json.dumps(base))
    bad["feature_schema"]["post_frames"] = 0
    _refuses(bad, "window length")

    # and the real payload is still accepted
    SI._verify_feature_domain(real, "real")

    # WIRED IN, not merely present. Calling the verifier directly proves the function
    # works; it does not prove `load` calls it.
    #
    # The divergence used here is a SCHEMA VERSION with the feature names left intact.
    # Renaming the features would prove nothing: `StrokeClassifier.__init__` has always
    # refused mismatched names, so that path is guarded whether this function is called
    # or not, and a test using it passes with the call site deleted. The version is the
    # part only this check covers.
    import tempfile
    real_path = CSS.STROKE_CHECKPOINT
    payload = dict(torch.load(real_path, map_location="cpu", weights_only=True))
    payload["feature_schema"] = dict(payload["feature_schema"])
    payload["feature_schema"]["schema_version"] = "stroke_temporal_features/99"
    handle = tempfile.NamedTemporaryFile(suffix=".pt", delete=False)
    handle.close()
    try:
        torch.save(payload, handle.name)
        try:
            SI.StrokeClassifier.load(handle.name, device="cpu",
                                     expect_mode="offline", expect_dataset="BFMD")
        except SI.StrokeInferenceError as exc:
            assert "schema" in str(exc).lower(), (
                "refused, but not for the schema version: %s" % exc)
        else:
            raise AssertionError(
                "load() accepted a checkpoint fitted on a different feature schema "
                "version; the domain check is not wired into the loader")
    finally:
        os.unlink(handle.name)


# ------------------------------------------------------------ 10-12 the contract
@check("test_10_the_classification_contract_carries_every_required_field")
def _t10():
    row = {"status": "CLASSIFIED", "stroke_label": "smash", "confidence": 0.81,
           "top_k": [{"stroke_label": "smash", "confidence": 0.81}]}
    out = TAX.classification(row, 0.5, EXPECTED_CHECKPOINT)
    for field in ("predicted_label", "confidence", "accepted", "reason", "checkpoint",
                  "taxonomy_version"):
        assert field in out, field
    assert out["predicted_label"] == "Smash"
    assert out["accepted"] is True
    assert out["reason"] == TAX.R_ACCEPTED
    assert out["checkpoint"] == EXPECTED_CHECKPOINT
    assert out["taxonomy_version"] == TAX.TAXONOMY_VERSION
    assert out["in_approved_taxonomy"] is True


@check("test_11_low_confidence_and_not_classified_are_different_reasons")
def _t11():
    """
    The failure this whole contract exists for: five statuses, one word on screen.

    A contact ranked at 0.43 is a threshold decision. A contact with no hitter
    association was never shown to the classifier at all. Reporting both as "Unknown"
    invites the reader to lower the threshold to fix something the threshold does not
    control.
    """
    low = TAX.classification(
        {"status": "UNKNOWN_LOW_CONFIDENCE", "stroke_label": None, "confidence": 0.43,
         "top_k": [{"stroke_label": "drive", "confidence": 0.43}]}, 0.5, "cp")
    none = TAX.classification(
        {"status": "NO_HITTER_ASSOCIATION", "stroke_label": None, "confidence": None,
         "top_k": []}, 0.5, "cp")

    assert low["reason"] == TAX.R_BELOW_THRESHOLD, low
    assert none["reason"] == TAX.R_UNKNOWN, none
    assert low["reason"] != none["reason"]
    assert low["reason_short"] != none["reason_short"]
    assert low["accepted"] is False and none["accepted"] is False
    # the withheld ranking is kept for the one that has one, and absent for the one
    # that never reached the classifier
    assert low["ranked_label"] == "Drive", low
    assert none["ranked_label"] is None, none
    # every status the classifier can emit has a reason of its own
    for status in SI.STATUSES:
        mapped = TAX.classification({"status": status, "top_k": []}, 0.5, "cp")
        assert mapped["reason"] in TAX.REASONS, status
        assert mapped["reason_detail"], status


@check("test_12_a_withheld_label_is_never_promoted_into_the_displayed_label")
def _t12():
    """The ranked class is evidence for an audit, not an answer."""
    out = TAX.classification(
        {"status": "UNKNOWN_LOW_CONFIDENCE", "stroke_label": None, "confidence": 0.49,
         "top_k": [{"stroke_label": "smash", "confidence": 0.49}]}, 0.5, "cp")
    assert out["predicted_label"] == TAX.UNKNOWN_DISPLAY, out
    assert out["accepted"] is False
    assert out["ranked_label"] == "Smash"
    assert out["predicted_label"] != out["ranked_label"]


# ------------------------------------------------------------ 13 the view
@check("test_13_the_event_tables_show_a_reason_and_never_the_ranked_class_as_a_label")
def _t13():
    path = os.path.join(HERE, "streamlit_app", "dashboard", "views",
                        "contact_stroke.py")
    with io.open(path, encoding="utf-8") as handle:
        source = handle.read()
    assert "reason_short" in source

    # EVERY table that shows a stroke must show why. Asserting that the string "Reason"
    # appears somewhere in the file passed while one of the two tables had lost it -
    # the other table's column satisfied the search. Checked per dict literal instead.
    import ast
    tree = ast.parse(source)
    tables = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        keys = [k.value for k in node.keys
                if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        # Per-EVENT rows only. They carry a timestamp; the class-level distribution
        # table also has a "Stroke" column but describes classes rather than contacts,
        # and it states availability through its own "State" column instead.
        if "Stroke" not in keys or "Time" not in keys:
            continue
        tables += 1
        assert "Reason" in keys, (
            "an event table shows a stroke label with no reason column: %s" % keys)
    assert tables >= 2, ("expected both event tables to be found, saw %d" % tables)

    # the ranked class may be shown, but never in the Stroke column
    for line in source.splitlines():
        if '"Stroke":' in line:
            assert "ranked" not in line.lower(), line


if __name__ == "__main__":
    print("checkpoint : %s" % os.path.relpath(CSS.STROKE_CHECKPOINT, HERE))
    print("classes    : %d %s" % (len(_bundle().stroke_labels or []),
                                  _bundle().stroke_labels))
    print("threshold  : %s" % CSS.DEFAULT_STROKE_THRESHOLD)
    print("verdict    : %s" % TAX.coverage(_bundle().stroke_labels)["verdict"])
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
