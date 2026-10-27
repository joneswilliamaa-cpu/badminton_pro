"""
The dashboard's door to the ShuttleSet22 stroke classifier.

THE FAILURE THIS SERVICE EXISTS TO PREVENT
    All ten features the classifier expects also exist, by name, in this project's own
    19-feature schema. Slicing ten of nineteen and calling `predict()` runs without an
    error and returns confident labels. It would be meaningless:

        feature                        trained on          this pipeline
        court_geometry.player_court_x  0.22 .. 0.77        1.75 .. 4.27
        court_geometry.player_court_y  0.06 .. 0.94        1.73 .. 12.49
        motion.pre_contact_speed       0.20 .. 1.66       72.94 .. 1783.48
        motion.post_contact_direction  -133 .. 133         36 .. 335

    ShuttleSet22 is normalised to court fractions with bearings in (-180, 180]; this
    pipeline measures metres with bearings in [0, 360). Nine of the ten features have
    almost no distributional overlap. Same names, different quantities.

    So every vector is checked against the domain the model was fitted on, and one that
    falls outside is REFUSED rather than scored. A refusal is visible; a confident wrong
    label is not.

SERVES
    ShuttleSet22 publishes no contact coordinate for any serve, so a serve has no vector
    to classify. It is returned as UNREPRESENTABLE_SERVE with a null confidence, never
    guessed and never given a fabricated position.
"""
from __future__ import annotations

import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SERVICE_VERSION = "stroke_classification_service/1"

OFFICIAL_RUN = os.path.join(ROOT, "artifacts", "shuttleset22", "20260916T045933Z")
SERVE_AUDIT = os.path.join(ROOT, "reports", "serve_data_audit.json")

SHORT_SERVE = "發短球"
LONG_SERVE = "發長球"
SERVE_LABELS = (SHORT_SERVE, LONG_SERVE)

UNREPRESENTABLE_SERVE = "UNREPRESENTABLE_SERVE"

# Warnings a caller may receive. Each names a condition, never a guess.
WARN_SERVE = "SERVE_NOT_REPRESENTABLE"
WARN_MISSING_FEATURES = "MISSING_REQUIRED_FEATURES"
WARN_NON_FINITE = "NON_FINITE_FEATURE_VALUE"
WARN_OUT_OF_DOMAIN = "FEATURES_OUTSIDE_TRAINED_DOMAIN"
WARN_LOW_CONFIDENCE = "LOW_CONFIDENCE"
WARN_MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"

LOW_CONFIDENCE_BELOW = 0.5

# The domain the classifier was fitted on, measured from its own training partition and
# widened by half a range at each end. A vector outside this is not a rare stroke - it is
# a different measurement system, and the model has never seen anything like it.
TRAINED_DOMAIN = {
    "court_geometry.shuttle_court_x": (-0.5, 1.5),
    "court_geometry.shuttle_court_y": (-0.5, 1.5),
    "court_geometry.player_court_x": (-0.5, 1.5),
    "court_geometry.player_court_y": (-0.5, 1.5),
    "court_geometry.distance_to_net": (-0.5, 1.5),
    "motion.pre_contact_speed": (0.0, 20.0),
    "motion.post_contact_speed": (0.0, 20.0),
    "motion.pre_contact_direction": (-180.0, 180.0),
    "motion.post_contact_direction": (-180.0, 180.0),
    "motion.direction_change": (-180.0, 180.0),
}


class ClassifierUnavailable(RuntimeError):
    """The approved classifier cannot be loaded. Nothing is predicted in its place."""


def _read(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as handle:
        return json.load(handle)


def model_status() -> Dict[str, Any]:
    """What the dashboard may say about this model, read from the governance records."""
    from src.governance import model_release_status as release
    state = release.evaluate()
    summary = _read(os.path.join(OFFICIAL_RUN, "baseline", "final_summary.json"))
    return {
        "service_version": SERVICE_VERSION,
        "feature_strategy": summary.get("approved_feature_strategy"),
        "feature_schema_version": (summary.get("feature_set_validation") or {}).get(
            "strategy"),
        "selected_model": summary.get("selected_model"),
        "run_directory": os.path.relpath(OFFICIAL_RUN, ROOT),
        "test_macro_f1": (summary.get("test") or {}).get("macro_f1"),
        "research_status": state["research_status"],
        "shippability": state["shippability"],
        "production_ready": state["production_ready"],
        "blockers": state["blockers"],
        "model_status": "research_only",
        "trained_on": "ShuttleSet22 human stroke annotations, not this project's video "
                      "pipeline output",
    }


def load_classifier(run_dir: str = OFFICIAL_RUN) -> Dict[str, Any]:
    """
    Load the approved checkpoint. Raises rather than returning a stand-in.

    joblib.load executes pickled code, so it is only pointed at a checkpoint this
    repository produced - never at an uploaded or downloaded file.
    """
    summary = _read(os.path.join(run_dir, "baseline", "final_summary.json"))
    if not summary:
        raise ClassifierUnavailable(
            "no completed run at %s; the dashboard cannot classify without one"
            % run_dir)
    name = summary.get("selected_model")
    path = os.path.join(run_dir, "baseline", "checkpoints", "%s.joblib" % name)
    if not os.path.exists(path):
        raise ClassifierUnavailable("the selected model %r has no checkpoint at %s"
                                    % (name, path))
    import joblib
    bundle = joblib.load(path)
    for field in ("model", "feature_names", "class_map"):
        if field not in bundle:
            raise ClassifierUnavailable("the checkpoint is missing %r" % field)
    return {
        "model": bundle["model"],
        "feature_names": list(bundle["feature_names"]),
        "class_map": bundle["class_map"],
        "feature_schema_version": bundle.get("feature_schema_version"),
        "model_name": name,
        "checkpoint": os.path.relpath(path, ROOT),
        "strategy": summary.get("approved_feature_strategy"),
    }


def validate_vector(features: Optional[Dict[str, Any]],
                    feature_names: Sequence[str]) -> Dict[str, Any]:
    """
    Whether one vector may be scored: present, finite, and inside the trained domain.

    The domain check is the one that matters. Absent it, a vector from this project's
    pipeline passes every other test and returns a confident label from a model that has
    never seen its units.
    """
    features = features or {}
    missing = [n for n in feature_names if n not in features
               or features[n] is None]
    non_finite, out_of_domain = [], []
    for name in feature_names:
        value = features.get(name)
        if value is None or name in missing:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            non_finite.append(name)
            continue
        if number != number or number in (float("inf"), float("-inf")):
            non_finite.append(name)
            continue
        low, high = TRAINED_DOMAIN.get(name, (float("-inf"), float("inf")))
        if not low <= number <= high:
            out_of_domain.append({"feature": name, "value": number,
                                  "trained_range": [low, high]})

    warning = None
    if missing:
        warning = WARN_MISSING_FEATURES
    elif non_finite:
        warning = WARN_NON_FINITE
    elif out_of_domain:
        warning = WARN_OUT_OF_DOMAIN

    return {
        "usable": warning is None,
        "warning": warning,
        "missing_features": missing,
        "non_finite_features": non_finite,
        "out_of_domain_features": out_of_domain,
        "expected_dimensions": len(feature_names),
        "supplied_dimensions": len([n for n in feature_names if n in features]),
    }


def is_serve(record: Dict[str, Any]) -> bool:
    """A serve by its recorded label, or by an explicit flag from the caller."""
    if record.get("is_serve") is True:
        return True
    return record.get("source_label") in SERVE_LABELS or \
        record.get("training_label") in SERVE_LABELS


def classify(records: Sequence[Dict[str, Any]],
             bundle: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Classify a sequence of stroke records. Refuses far more readily than it predicts.

    Each record supplies `features`, and optionally `frame_num`, `player_id`,
    `source_label` and `is_serve`. Nothing here builds a feature vector: constructing one
    for a stroke the pipeline could not measure is exactly the fabrication this service
    exists to avoid.
    """
    try:
        bundle = bundle or load_classifier()
    except ClassifierUnavailable as error:
        return {
            "service_version": SERVICE_VERSION,
            "predictions": [{
                "stroke_label": None, "confidence": None,
                "feature_strategy": None, "model_status": "unavailable",
                "frame_num": r.get("frame_num"), "player_id": r.get("player_id"),
                "is_serve": is_serve(r), "warning": WARN_MODEL_UNAVAILABLE,
            } for r in records],
            "error": str(error), "model": None,
            "summary": summarise([]),
        }

    names = bundle["feature_names"]
    status = model_status()

    scorable, predictions = [], []
    for record in records:
        base = {
            "stroke_label": None, "confidence": None,
            "feature_strategy": bundle["strategy"],
            "model_status": status["model_status"],
            "frame_num": record.get("frame_num"),
            "player_id": record.get("player_id"),
            "is_serve": is_serve(record), "warning": None,
        }
        if base["is_serve"]:
            # No serve in this corpus has a contact coordinate, so there is no vector to
            # score. The label says that rather than pretending to a prediction.
            base.update(stroke_label=UNREPRESENTABLE_SERVE, confidence=None,
                        warning=WARN_SERVE)
            predictions.append(base)
            continue
        check = validate_vector(record.get("features"), names)
        if not check["usable"]:
            base.update(warning=check["warning"], validation=check)
            predictions.append(base)
            continue
        scorable.append((len(predictions), record))
        predictions.append(base)

    if scorable:
        import numpy as np
        X = np.array([[float(r["features"][n]) for n in names]
                      for _, r in scorable], dtype=float)
        model = bundle["model"]
        labels = model.predict(X)
        probabilities = (model.predict_proba(X)
                         if hasattr(model, "predict_proba") else None)
        for row, (index, _record) in enumerate(scorable):
            confidence = (float(probabilities[row].max())
                          if probabilities is not None else None)
            predictions[index]["stroke_label"] = str(labels[row])
            predictions[index]["confidence"] = confidence
            if confidence is not None and confidence < LOW_CONFIDENCE_BELOW:
                predictions[index]["warning"] = WARN_LOW_CONFIDENCE

    return {
        "service_version": SERVICE_VERSION,
        "predictions": predictions,
        "model": {k: v for k, v in bundle.items() if k != "model"},
        "status": status,
        "summary": summarise(predictions),
    }


def summarise(predictions: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The dashboard's summary block. Counts only; nothing is inferred."""
    import collections
    scored = [p for p in predictions
              if p.get("stroke_label") and p["stroke_label"] != UNREPRESENTABLE_SERVE]
    serves = [p for p in predictions if p.get("is_serve")]
    rejected = [p for p in predictions
                if p.get("warning") and not p.get("is_serve")
                and p["warning"] != WARN_LOW_CONFIDENCE]
    confidences = [p["confidence"] for p in scored if p.get("confidence") is not None]
    low = [p for p in scored if p.get("confidence") is not None
           and p["confidence"] < LOW_CONFIDENCE_BELOW]
    return {
        "total_records": len(predictions),
        "classified_strokes": len(scored),
        "supported_strokes": len(scored),
        "unsupported_serves": len(serves),
        "rejected_non_serves": len(rejected),
        "rejection_reasons": dict(collections.Counter(
            p["warning"] for p in rejected)),
        "predicted_distribution": dict(collections.Counter(
            p["stroke_label"] for p in scored).most_common()),
        "average_confidence": (round(sum(confidences) / len(confidences), 4)
                               if confidences else None),
        "low_confidence_predictions": len(low),
        "low_confidence_threshold": LOW_CONFIDENCE_BELOW,
        "note": ("Serves are counted, never classified: ShuttleSet22 records no contact "
                 "coordinate for any of them, so a rally cannot be classified end to "
                 "end."),
    }


def to_csv_rows(predictions: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flat rows for the CSV export."""
    return [{
        "frame_num": p.get("frame_num"), "player_id": p.get("player_id"),
        "stroke_label": p.get("stroke_label"), "confidence": p.get("confidence"),
        "is_serve": p.get("is_serve"), "warning": p.get("warning"),
        "feature_strategy": p.get("feature_strategy"),
        "model_status": p.get("model_status"),
    } for p in predictions]


def export_payload(result: Dict[str, Any]) -> Dict[str, Any]:
    """The JSON export, carrying the status so a downstream reader cannot lose it."""
    return {
        "service_version": SERVICE_VERSION,
        "status": result.get("status") or model_status(),
        "summary": result.get("summary"),
        "predictions": result.get("predictions"),
        "limitations": [
            "RESEARCH ONLY. This model is not validated for production use.",
            "Serves cannot be classified: ShuttleSet22 records no contact coordinate "
            "for any of its 4,083 serve strokes.",
            "Rally-level classification is therefore incomplete, because every rally "
            "opens with a serve.",
            "The classifier was fitted on ShuttleSet22 annotations, whose feature units "
            "differ from this project's video pipeline. Vectors outside the trained "
            "domain are refused rather than scored.",
        ],
    }
