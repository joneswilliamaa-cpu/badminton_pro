"""
Support vector machines on the ROBUST_ASINH_MASKED encoding. Probabilities are NOT produced by an
internal Platt fit: the one-vs-rest decision values are the logits, and the project's temperature
protocol (fitted and adopted on VALIDATION only) turns them into probabilities, exactly as for
every other model.
"""
from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_alternatives.classical import ClassicalModel, DENSE, to_nine  # noqa: E402

LINEAR_DEFAULTS = {"C": 0.1, "class_weight": "balanced", "max_iter": 5000}
RBF_DEFAULTS = {"C": 3.0, "gamma": "scale", "class_weight": "balanced"}


class LinearSVMModel(ClassicalModel):
    model_type = "linear_svm"
    preprocessing = DENSE

    def __init__(self, representation, params=None, seed=0):
        super().__init__(representation, dict(LINEAR_DEFAULTS, **(params or {})), seed)

    def _fit(self, Z, y, Z_val, y_val):
        from sklearn.svm import LinearSVC
        p = self.params
        self.est = LinearSVC(C=float(p["C"]), class_weight=p["class_weight"],
                             max_iter=int(p["max_iter"]), random_state=self.seed, dual="auto")
        self.est.fit(Z, y)

    def _scores(self, Z):
        return to_nine(self.est.classes_, self.est.decision_function(Z), -1e3)


class RBFSVMModel(ClassicalModel):
    model_type = "rbf_svm"
    preprocessing = DENSE
    deterministic = True

    def __init__(self, representation, params=None, seed=0):
        super().__init__(representation, dict(RBF_DEFAULTS, **(params or {})), seed)

    def _fit(self, Z, y, Z_val, y_val):
        from sklearn.svm import SVC
        p = self.params
        self.est = SVC(kernel="rbf", C=float(p["C"]), gamma=p["gamma"],
                       class_weight=p["class_weight"], decision_function_shape="ovr")
        self.est.fit(Z, y)

    def _scores(self, Z):
        return to_nine(self.est.classes_, self.est.decision_function(Z), -1e3)
