"""
XGBoost (multi:softprob) for the EXPERIMENTAL benchmark.

ENVIRONMENT. xgboost 3.4.1 (Apache-2.0) is NOT installed in .venv313. It was installed there once
after a pip dry run showed no other package change, but it changed the behaviour of existing
code: streamlit_app/services/stroke_model_training_service.py treats XGBoost as optional and
its never-exercised XGBoost branch failed on string labels (14 new test failures). The install was
reverted (the venv is identical to its prior state) and an isolated copy lives in
outputs/stroke_alternatives/vendor/xgboost-3.4.1/ (git-ignored), imported ONLY here, lazily, when
an XGBoost model is actually built or loaded. Override the location with STROKE_ALT_XGBOOST_PATH.
Installing XGBoost into the production environment requires fixing that service first.

Missing values are routed natively. Early stopping watches VALIDATION log-loss only; the tree
count is bounded by n_estimators. Serialised with XGBoost's own JSON format (no pickle).
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C                           # noqa: E402
from src.stroke_alternatives.classical import (ClassicalModel, NATIVE, EPS,  # noqa: E402
                                               class_balanced_weights)

VENDOR = os.environ.get("STROKE_ALT_XGBOOST_PATH") or os.path.join(
    ROOT, "outputs", "stroke_alternatives", "vendor", "xgboost-3.4.1")


def source() -> str:
    if importlib.util.find_spec("xgboost") is not None:
        return "site-packages"
    if os.path.exists(os.path.join(VENDOR, "xgboost", "__init__.py")):
        return "vendored: %s" % C.relpath(VENDOR)
    return "NOT_AVAILABLE"


AVAILABLE = source() != "NOT_AVAILABLE"


def xgb():
    """Import xgboost (site-packages first, else the isolated copy) without leaving it on sys.path."""
    if "xgboost" in sys.modules:
        return sys.modules["xgboost"]
    if importlib.util.find_spec("xgboost") is not None:
        return importlib.import_module("xgboost")
    if not os.path.isdir(VENDOR):
        raise RuntimeError("XGBOOST = NOT_AVAILABLE (no site-packages copy, no vendored copy)")
    sys.path.insert(0, VENDOR)
    try:
        return importlib.import_module("xgboost")
    finally:
        sys.path.remove(VENDOR)


DEFAULTS = {"max_depth": 6, "learning_rate": 0.05, "n_estimators": 600, "subsample": 0.8,
            "colsample_bytree": 0.7, "early_stopping_rounds": 50, "device": "cpu",
            "n_jobs": -1, "min_child_weight": 1.0, "reg_lambda": 1.0}


class XGBoostModel(ClassicalModel):
    model_type = "xgboost"
    preprocessing = NATIVE
    file_name = "model.json"

    def __init__(self, representation, params=None, seed=0):
        if not AVAILABLE:
            raise RuntimeError("XGBOOST = NOT_AVAILABLE (package not installed or vendored)")
        super().__init__(representation, dict(DEFAULTS, **(params or {})), seed)

    def _make(self):
        p = self.params
        return xgb().XGBClassifier(
            objective="multi:softprob", num_class=C.N_CLASSES, tree_method="hist",
            max_depth=int(p["max_depth"]), learning_rate=float(p["learning_rate"]),
            n_estimators=int(p["n_estimators"]), subsample=float(p["subsample"]),
            colsample_bytree=float(p["colsample_bytree"]),
            min_child_weight=float(p["min_child_weight"]), reg_lambda=float(p["reg_lambda"]),
            early_stopping_rounds=int(p["early_stopping_rounds"]) or None,
            eval_metric="mlogloss", device=p["device"], n_jobs=int(p["n_jobs"]),
            random_state=self.seed, missing=np.nan)

    def _fit(self, Z, y, Z_val, y_val):
        self.est = self._make()
        kw = {"sample_weight": class_balanced_weights(y), "verbose": False}
        if Z_val is not None and self.params.get("early_stopping_rounds"):
            kw["eval_set"] = [(Z_val, y_val)]
        elif self.params.get("early_stopping_rounds"):
            raise ValueError("early stopping needs the VALIDATION partition")
        self.est.fit(Z, y, **kw)
        self.fit_info = {"best_iteration": int(getattr(self.est, "best_iteration", -1)
                                               if getattr(self.est, "best_iteration", None)
                                               is not None else -1),
                         "n_trees_bound": int(self.params["n_estimators"]),
                         "xgboost_source": source()}

    def _scores(self, Z):
        return np.log(self.est.predict_proba(Z) + EPS)

    def _save_model(self, path):
        self.est.save_model(path)

    def _load_model(self, path):
        self.est = self._make()
        self.est.load_model(path)

    def feature_importance(self) -> np.ndarray:
        return self.est.feature_importances_
