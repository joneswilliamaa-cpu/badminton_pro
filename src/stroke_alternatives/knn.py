"""
k-NN - a DIAGNOSTIC baseline. It stores every training row, so memory and per-query cost grow
linearly with the corpus: O(N_train x D) distance work per query by brute force. Both are recorded
with the model so the cost is visible next to its accuracy.
"""
from __future__ import annotations

import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_alternatives.classical import ClassicalModel, DENSE, EPS, to_nine  # noqa: E402

DEFAULTS = {"n_neighbors": 5, "weights": "distance", "metric": "euclidean"}


class KNNModel(ClassicalModel):
    model_type = "knn"
    preprocessing = DENSE
    deterministic = True

    def __init__(self, representation, params=None, seed=0):
        super().__init__(representation, dict(DEFAULTS, **(params or {})), seed)

    def _fit(self, Z, y, Z_val, y_val):
        from sklearn.neighbors import KNeighborsClassifier
        p = self.params
        self.est = KNeighborsClassifier(n_neighbors=int(p["n_neighbors"]), weights=p["weights"],
                                        metric=p["metric"], algorithm="brute")
        self.est.fit(Z, y)
        self.fit_info = {"stored_rows": int(Z.shape[0]), "dims": int(Z.shape[1]),
                         "stored_bytes": int(Z.nbytes),
                         "query_cost": "O(N_train x D) = %d x %d distance terms per query"
                                       % (Z.shape[0], Z.shape[1])}

    def _scores(self, Z):
        return np.log(to_nine(self.est.classes_, self.est.predict_proba(Z), 0.0) + EPS)
