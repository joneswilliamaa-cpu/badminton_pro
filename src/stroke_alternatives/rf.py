"""Random forest (scikit-learn). Missing values are routed natively (sklearn >= 1.4)."""
from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_alternatives.classical import ClassicalModel, NATIVE, EPS, to_nine  # noqa: E402

DEFAULTS = {"n_estimators": 500, "max_depth": None, "min_samples_leaf": 1,
            "max_features": "sqrt", "class_weight": "balanced", "n_jobs": -1}


class RandomForestModel(ClassicalModel):
    model_type = "random_forest"
    preprocessing = NATIVE

    def __init__(self, representation, params=None, seed=0):
        super().__init__(representation, dict(DEFAULTS, **(params or {})), seed)

    def _fit(self, Z, y, Z_val, y_val):
        from sklearn.ensemble import RandomForestClassifier
        p = self.params
        self.est = RandomForestClassifier(
            n_estimators=int(p["n_estimators"]), max_depth=p["max_depth"],
            min_samples_leaf=int(p["min_samples_leaf"]), max_features=p["max_features"],
            class_weight=p["class_weight"], n_jobs=int(p["n_jobs"]), random_state=self.seed)
        self.est.fit(Z, y)

    def _scores(self, Z):
        return np.log(to_nine(self.est.classes_, self.est.predict_proba(Z), 0.0) + EPS)

    def feature_importance(self) -> np.ndarray:
        return self.est.feature_importances_
