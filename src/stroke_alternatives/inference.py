"""
ONE inference interface for every stroke classifier, so the application never needs to know
whether the model underneath is an MLP, a TCN, a random forest, XGBoost, a prototype model or the
multimodal Transformer:

    predict(sample: StrokeSample) -> {
        "stroke_class", "class_id", "confidence", "probabilities", "model_type",
        "model_version", "evidence_state", "pipeline_fingerprint", "review_state", ...}

FAIL-SAFE. Load time (registry.load) fails closed on a changed class mapping, feature schema,
representation, normaliser or pipeline fingerprint, or an altered file. At predict time a
malformed or incomplete sample raises (InvalidInput / MissingInput); a well-formed sample without
enough evidence returns REVIEW_REQUIRED with no stroke class - never a guess.
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, inference as MINF        # noqa: E402
from src.stroke_multimodal.input_adapter import StrokeSample             # noqa: E402
from src.stroke_alternatives import representations as R, calibration as CAL  # noqa: E402

InvalidInput = MINF.InvalidInput
MissingInput = MINF.MissingInput
REVIEW_DEFAULTS = {"confident": 0.70, "uncertain": 0.40, "require_player_at_contact": True,
                   "require_any_of": ["pose", "shuttle"]}
RESULT_KEYS = ("stroke_class", "class_id", "confidence", "probabilities", "model_type",
               "model_version", "evidence_state", "pipeline_fingerprint")


def validate(s) -> None:
    """The multimodal API's input contract, applied to every model type."""
    if not isinstance(s, StrokeSample):
        raise InvalidInput("expected a StrokeSample, got %s" % type(s).__name__)
    for k, shape in MINF.SHAPES.items():
        v = getattr(s, k, None)
        if v is None:
            raise MissingInput("required input %s is missing" % k)
        v = np.asarray(v)
        if v.shape != shape:
            raise InvalidInput("%s has shape %s, expected %s" % (k, v.shape, shape))
        if k.endswith("mask"):
            if v.dtype != bool:
                raise InvalidInput("%s must be boolean, got %s" % (k, v.dtype))
        elif not np.isfinite(v).all():
            raise InvalidInput("%s contains non-finite values" % k)
    for m in MINF.MODALITY_EVIDENCE[:5]:
        if (s.evidence or {}).get(m) not in C.evidence_states():
            raise MissingInput("evidence state for %s is %r, not one of %s" % (
                m, (s.evidence or {}).get(m), C.evidence_states()))


_PLAYER = None


def review(s, conf: float, cfg: Dict):
    global _PLAYER
    if _PLAYER is None:
        _PLAYER = C.feature_schema()["names"].index("player.present")
    why = []
    if cfg["require_player_at_contact"] and s.engineered_features[C.PRE, _PLAYER] <= 0.5:
        why.append("no hitter observed at the contact frame")
    need = cfg["require_any_of"]
    if need and not any(s.evidence.get(m) == "MEASURED" for m in need):
        why.append("none of %s is MEASURED" % need)
    if conf < cfg["uncertain"]:
        why.append("confidence %.3f < %.2f" % (conf, cfg["uncertain"]))
    if why:
        return C.REVIEW_REQUIRED, why
    if conf < cfg["confident"]:
        return C.REVIEW_UNCERTAIN, ["confidence %.3f < %.2f" % (conf, cfg["confident"])]
    return C.REVIEW_CONFIDENT, []


def result(s, p: np.ndarray, model_type: str, model_version: str, status: str,
           fingerprint: str, dataset_version: str, cfg: Dict) -> Dict:
    p = np.asarray(p, np.float64)
    if p.shape != (C.N_CLASSES,) or not np.isfinite(p).all():
        raise InvalidInput("model produced %s probabilities, expected the 9 frozen classes"
                           % (p.shape,))
    k = int(p.argmax())
    conf = float(p[k])
    state, why = review(s, conf, cfg)
    decided = state != C.REVIEW_REQUIRED
    return {"stroke_class": C.CLASS_NAMES[k] if decided else None,
            "class_id": k if decided else None, "confidence": conf,
            "probabilities": {C.CLASS_NAMES[i]: float(p[i]) for i in range(C.N_CLASSES)},
            "model_type": model_type, "model_version": model_version, "model_status": status,
            "evidence_state": {m: s.evidence.get(m, "UNAVAILABLE")
                               for m in MINF.MODALITY_EVIDENCE},
            "review_state": state, "review_reasons": why, "candidate_class": C.CLASS_NAMES[k],
            "pipeline_fingerprint": fingerprint, "dataset_version": dataset_version,
            "feature_schema_version": C.feature_schema()["version"],
            "sample_id": s.sample_id, "contact_frame": int(s.contact_frame)}


class Predictor:
    model_type = "?"
    model_version = "?"

    def predict_batch(self, samples: Sequence) -> List[Dict]:
        raise NotImplementedError

    def predict(self, sample) -> Dict:
        return self.predict_batch([sample])[0]


class ClassicalPredictor(Predictor):
    """Random forest / XGBoost / SVM / k-NN / prototype behind the common interface."""

    def __init__(self, model, record: Dict, review_cfg: Optional[Dict] = None):
        self.model = model
        self.record = record
        self.model_type = record["model_type"]
        self.model_version = record["model_version"]
        self.temperature = float(record.get("temperature") or 1.0)
        self.status = "PRODUCTION" if record["mode"] == C.MODE_PRODUCTION else \
            "%s - NOT A PRODUCTION MODEL" % record["mode"]
        self.cfg = dict(REVIEW_DEFAULTS, **(review_cfg or {}))

    def predict_batch(self, samples):
        if not samples:
            return []
        for s in samples:
            validate(s)
        arrays = {k: np.concatenate([R.sample_arrays(s)[k] for s in samples])
                  for k in R.sample_arrays(samples[0])}
        X = R.build(arrays, self.model.representation)
        P = CAL.probabilities(self.model.scores(X), self.temperature)
        return [result(s, p, self.model_type, self.model_version, self.status,
                       self.record["pipeline_fingerprint"], self.record["dataset_fingerprint"],
                       self.cfg) for s, p in zip(samples, P)]


class NeuralPredictor(Predictor):
    """The existing src/stroke_multimodal StrokeClassifier behind the common interface."""

    def __init__(self, clf: "MINF.StrokeClassifier", record: Dict,
                 review_cfg: Optional[Dict] = None):
        self.clf = clf
        self.record = record
        self.model_type = record["model_type"]
        self.model_version = record["model_version"]
        self.temperature = float(record.get("temperature") or 1.0)
        self.cfg = dict(REVIEW_DEFAULTS, **(review_cfg or {}))

    def predict_batch(self, samples):
        if not samples:
            return []
        for s in samples:
            validate(s)
        import torch
        with torch.no_grad():
            logits = self.clf.net(self.clf._batch(samples))["logits"].float().cpu().numpy()
        P = CAL.probabilities(logits, self.temperature)
        status = "PRODUCTION" if self.clf.mode == C.MODE_PRODUCTION else \
            "%s - NOT A PRODUCTION MODEL" % self.clf.mode
        return [result(s, p, self.model_type, self.model_version, status,
                       self.clf.pipeline_fingerprint, self.clf.dataset_version, self.cfg)
                for s, p in zip(samples, P)]
