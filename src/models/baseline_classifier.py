"""
Baseline stroke classifiers over the approved 12-feature vector.

THREE MODELS, CHOSEN ON VALIDATION ONLY
    Logistic regression as the linear reference, random forest and histogram gradient
    boosting as the non-linear ones. The test split is not read during selection - it is
    loaded once, at the end, by the evaluation step.

CLASS WEIGHTS ARE ON BY DEFAULT
    The corpus is imbalanced about 356:1. Unweighted, a classifier maximises accuracy by
    predicting the majority class and scores well while being useless, so the imbalance
    strategy is declared in the config rather than left implicit.

SCALING IS FITTED ON TRAIN ONLY
    A scaler fitted on the whole corpus has seen the test partition's distribution, which
    is leakage even though no label crossed the boundary.
"""
from __future__ import annotations

from typing import Any, Dict, Sequence

MODEL_VERSION = "shuttleset22_baseline/1"
SUPPORTED = ("logistic_regression", "random_forest", "hist_gradient_boosting")


def build(name: str, seed: int, class_weight: str = "balanced",
          params: Dict[str, Any] = None):
    """Construct one baseline. Unknown names are refused, never silently defaulted."""
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    params = dict(params or {})
    if name == "logistic_regression":
        # Scaling matters here and nowhere else: the twelve features mix normalised
        # court positions (0..1) with bearings (-180..180), and an unscaled linear model
        # would be dominated by the angles.
        return Pipeline([
            ("scale", StandardScaler()),
            # `multi_class` was removed in scikit-learn 1.9 (multinomial is simply the
            # behaviour for a multi-class target), and `n_jobs` has had no effect since
            # 1.8. Passing either is a warning today and an error tomorrow.
            ("model", LogisticRegression(
                max_iter=params.pop("max_iter", 2000), random_state=seed,
                class_weight=class_weight, **params))])
    if name == "random_forest":
        return RandomForestClassifier(
            n_estimators=params.pop("n_estimators", 400),
            min_samples_leaf=params.pop("min_samples_leaf", 2),
            random_state=seed, class_weight=class_weight, n_jobs=-1, **params)
    if name == "hist_gradient_boosting":
        # class_weight is supported from sklearn 1.7; passed explicitly so the imbalance
        # strategy is the same across all three models.
        return HistGradientBoostingClassifier(
            max_iter=params.pop("max_iter", 300),
            early_stopping=params.pop("early_stopping", True),
            validation_fraction=params.pop("validation_fraction", 0.15),
            random_state=seed, class_weight=class_weight, **params)
    raise ValueError(f"{name!r} is not one of {SUPPORTED}")


def to_matrix(vectors: Sequence[dict], feature_names: Sequence[str]):
    """Vectors -> (X, y, ids), in the schema's declared feature order."""
    import numpy as np
    X = np.array([[v["features"][n] for n in feature_names] for v in vectors],
                 dtype=float)
    y = [v["training_label"] for v in vectors]
    ids = [v["sample_id"] for v in vectors]
    return X, y, ids
