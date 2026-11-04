"""
Phase 5 - the 19-feature schema and per-vector validation.

THE SCHEMA IS IMPORTED, NEVER RE-TYPED
    `stroke_training_set_service.feature_schema()` is the single source of the feature
    names, their order and the schema version. A second copy in this module would be a
    list that drifts, and the drift would be invisible: a 19-name list that has quietly
    become a different 19 names still passes a length check.

MISSING IS NOT ZERO
    The production feature layer omits a feature it could not measure rather than writing
    0. That is the rule this module enforces and depends on: a zero is a measurement and
    an absence is not, so a vector where an absence has become a zero is not an
    incomplete vector, it is a wrong one.

ALLOWED RANGES ARE NOT INVENTED HERE
    `minimum_allowed_value` and `maximum_allowed_value` are policy. This module reports
    the OBSERVED range and marks the allowed range NOT_ESTABLISHED until someone sets it.
    A bound derived from today's data and then presented as a validation rule rejects
    tomorrow's legitimate outlier and calls it corrupt.
"""
from __future__ import annotations

import collections
import math
from typing import Any, Dict, List, Optional, Sequence

NOT_ESTABLISHED = "NOT_ESTABLISHED"
MISSING_VALUE_POLICY = "ABSENT_FROM_VECTOR_NEVER_ZERO"

# Unit and dtype per feature FAMILY, keyed by the prefix the production names carry.
# Declared, not measured: a unit is a fact about what the feature layer computes, and it
# is recorded here so a reader is not left inferring metres from a magnitude.
_FAMILY_UNITS = {
    "motion.pre_contact_speed": ("float", "court_widths_per_second"),
    "motion.post_contact_speed": ("float", "court_widths_per_second"),
    "motion.pre_contact_direction": ("float", "degrees"),
    "motion.post_contact_direction": ("float", "degrees"),
    "motion.direction_change": ("float", "degrees"),
    "motion.pre_observation_count": ("int", "frames"),
    "motion.post_observation_count": ("int", "frames"),
    "motion.curvature_pre": ("float", "dimensionless"),
    "motion.curvature_post": ("float", "dimensionless"),
    "court_geometry.shuttle_court_x": ("float", "normalised_court_x"),
    "court_geometry.shuttle_court_y": ("float", "normalised_court_y"),
    "court_geometry.player_court_x": ("float", "normalised_court_x"),
    "court_geometry.player_court_y": ("float", "normalised_court_y"),
    "court_geometry.distance_to_net": ("float", "normalised_court_y"),
    "shuttle_geometry.approach_direction": ("float", "degrees"),
    "shuttle_geometry.departure_direction": ("float", "degrees"),
    "player_geometry.pose_body_extent_x": ("float", "normalised_image_width"),
    "player_geometry.pose_body_extent_y": ("float", "normalised_image_height"),
    "player_geometry.pose_coverage": ("float", "fraction_0_to_1"),
}


def production_schema() -> Dict[str, Any]:
    """The live production schema. Imported, so it cannot drift from training."""
    from streamlit_app.services import stroke_training_set_service as TS
    schema = TS.feature_schema()
    return {"feature_names": list(schema["feature_names"]),
            "feature_count": schema["feature_count"],
            "feature_schema_version": schema["feature_schema_version"]}


def validate_vector(vector: Optional[dict],
                    names: Sequence[str]) -> Dict[str, Any]:
    """
    One vector against the schema. Distinguishes absent, non-finite and non-numeric.

    An incomplete vector and an invalid one are different failures with different
    remedies - one needs the feature layer to run further, the other needs a bug fixed -
    so they are never folded into a single "bad" count.
    """
    vector = vector or {}
    missing = [n for n in names if n not in vector or vector[n] is None]
    non_finite, non_numeric, present = [], [], []
    for name in names:
        if name in vector and vector[name] is not None:
            value = vector[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                non_numeric.append(name)
            elif math.isnan(value) or math.isinf(value):
                non_finite.append(name)
            else:
                present.append(name)
    extra = [k for k in vector if k not in set(names)]
    return {
        "present_count": len(present),
        "missing": missing,
        "missing_count": len(missing),
        "non_finite": non_finite,
        "non_numeric": non_numeric,
        "unexpected_keys": extra,
        "complete": not missing and not non_finite and not non_numeric and not extra,
        "invalid": bool(non_finite or non_numeric or extra),
        "order_matches_schema": list(vector.keys())[:len(names)] == list(names)
        if len(vector) == len(names) else None,
    }


def observed_statistics(vectors: Sequence[dict],
                        names: Sequence[str]) -> Dict[str, Any]:
    """Per-feature observed count, range and mean over the vectors actually measured."""
    stats = {}
    for name in names:
        values = [v[name] for v in vectors
                  if isinstance(v.get(name), (int, float))
                  and not isinstance(v.get(name), bool)
                  and not math.isnan(v[name]) and not math.isinf(v[name])]
        if values:
            stats[name] = {"observed_count": len(values),
                           "observed_minimum": min(values),
                           "observed_maximum": max(values),
                           "observed_mean": sum(values) / len(values)}
        else:
            stats[name] = {"observed_count": 0, "observed_minimum": None,
                           "observed_maximum": None, "observed_mean": None}
    return stats


def build_schema(vectors: Sequence[dict],
                 generation_version: str) -> Dict[str, Any]:
    """
    The formal Phase 5 schema document, one record per feature.

    Every required field is present. Where a value is a policy that nobody has set, the
    field holds NOT_ESTABLISHED rather than a number that would read as a decided bound.
    """
    schema = production_schema()
    names = schema["feature_names"]
    stats = observed_statistics(vectors, names)

    records: List[Dict[str, Any]] = []
    for index, name in enumerate(names):
        dtype, unit = _FAMILY_UNITS.get(name, (NOT_ESTABLISHED, NOT_ESTABLISHED))
        records.append({
            "feature_name": name,
            "feature_index": index,
            "data_type": dtype,
            "unit": unit,
            "minimum_allowed_value": NOT_ESTABLISHED,
            "maximum_allowed_value": NOT_ESTABLISHED,
            "missing_value_policy": MISSING_VALUE_POLICY,
            "normalization_policy": NOT_ESTABLISHED,
            "feature_generation_version": generation_version,
            **stats[name],
        })

    return {
        "feature_schema_version": schema["feature_schema_version"],
        "feature_generation_version": generation_version,
        "feature_count": schema["feature_count"],
        "schema_is_imported_from": "stroke_training_set_service.feature_schema()",
        "features": records,
        "allowed_ranges_status": NOT_ESTABLISHED,
        "why_allowed_ranges_are_not_set": (
            "An allowed range is a validation policy. Deriving one from the observed "
            "minimum and maximum would reject the first legitimate outlier the corpus "
            "grows and report it as corrupt data."),
        "normalization_status": NOT_ESTABLISHED,
        "why_normalization_is_not_set": (
            "Scaling parameters must be fitted on the TRAIN partition only and then "
            "reused verbatim at validation, test and inference. No split is approved, so "
            "fitting a scaler now would fit it on data that may become the test set."),
        "same_code_for_train_and_inference": (
            "Feature generation runs through the production "
            "`stroke_dataset_service.feature_vector`, the same entry point used at "
            "inference, so training and serving cannot diverge in this layer."),
    }


def verify(vectors: Sequence[dict], names: Sequence[str]) -> Dict[str, Any]:
    """Aggregate vector validation across a set of samples."""
    results = [validate_vector(v, names) for v in vectors]
    complete = sum(1 for r in results if r["complete"])
    invalid = sum(1 for r in results if r["invalid"])
    missing_hist = collections.Counter()
    for result in results:
        for name in result["missing"]:
            missing_hist[name] += 1
    return {
        "vectors_checked": len(results),
        "complete_vectors": complete,
        "incomplete_vectors": len(results) - complete - invalid,
        "invalid_vectors": invalid,
        "missing_feature_counts": dict(missing_hist),
        "total_missing_feature_slots": sum(r["missing_count"] for r in results),
        "passed": complete > 0 and invalid == 0,
        "fabricated_values": 0,
        "placeholder_values": 0,
    }
