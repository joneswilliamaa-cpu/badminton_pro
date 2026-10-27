"""
Typed, fail-closed nine-class stroke inference (`stroke_inference_result/1`).

A thin layer over `classifier.TemporalStrokeClassifier` (which reuses `src/stroke/model.py`
unchanged). It adds what that classifier lacks (reports/STROKE_CLASSIFICATION_AUDIT.md, D7):

    - a VERIFIED load: a nine-class checkpoint must declare its feature contract
      (schema version, names in order, window, mode), the frozen class order and taxonomy
      version, and finite fitted normaliser statistics - or it is refused. Loading is
      `weights_only=True`, so a checkpoint cannot run code. The two 12-class BFMD checkpoints
      stay refused by name.
    - input validation: shape (31, 104), a numeric dtype, every value finite. A malformed
      tensor is REJECTED_INPUT; nothing is coerced (the old path turned inf into 0).
    - one typed result for every outcome - CLASSIFIED, ABSTAINED, REJECTED_INPUT or ERROR -
      carrying the probabilities for all nine classes in the authoritative order, the model
      and feature-contract versions, the contact-event reference, the timestamp and its
      provenance, the window-evidence summary and the reasons.

WHAT IT NEVER DOES
    - return a class when the model is UNTRAINED, the input was rejected, the window evidence
      is not eligible, or the forward pass failed;
    - call a softmax maximum a probability of being right: `confidence_calibrated` is False,
      and no calibration exists to make it True;
    - choose a threshold. `abstain_below_confidence` is None unless the owner sets it from
      approved development data; with None, no confidence-based abstention happens and the
      result says so.
"""
from __future__ import annotations

import hashlib
import math
import os
import time
from typing import Any, Dict, List, Optional

import numpy as np

from src.stroke import feature_builder as FB
from src.stroke_temporal import classifier as CL
from src.stroke_temporal import labels as LB
from src.stroke_temporal import window_evidence as WE

RESULT_VERSION = "stroke_inference_result/1"

CLASSIFIED = "CLASSIFIED"
ABSTAINED = "ABSTAINED"
REJECTED_INPUT = "REJECTED_INPUT"
ERROR = "ERROR"
STATUSES = (CLASSIFIED, ABSTAINED, REJECTED_INPUT, ERROR)

A_UNTRAINED = "MODEL_UNTRAINED_NO_NINE_CLASS_CHECKPOINT"
A_EVIDENCE = "WINDOW_EVIDENCE_NOT_ELIGIBLE"
A_BELOW = "BELOW_CONFIDENCE_THRESHOLD"
A_CONTACT = "CONTACT_NOT_CLASSIFIABLE"

DISPLAY = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive",
           "lift": "Lift", "net_shot": "Net Shot", "high_serve": "High Serve",
           "flick_serve": "Flick Serve", "low_serve": "Low Serve"}


class CheckpointRefused(ValueError):
    """A checkpoint that cannot be served correctly. Never caught and turned into a model."""


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_payload(payload: Dict[str, Any]) -> None:
    """The contract a nine-class checkpoint must declare. Missing is refused, not assumed."""
    if not isinstance(payload, dict):
        raise CheckpointRefused("checkpoint is not a mapping")
    schema = payload.get("feature_schema") or {}
    version = schema.get("schema_version") or payload.get("feature_schema_version")
    if version != FB.SCHEMA_VERSION:
        raise CheckpointRefused("feature schema %r; this build produces %r"
                                % (version, FB.SCHEMA_VERSION))
    names = payload.get("feature_names") or schema.get("feature_names")
    if list(names or []) != list(FB.FEATURE_NAMES):
        raise CheckpointRefused("feature names missing or not in the builder's order")
    if int(payload.get("window_frames") or -1) != CL.WINDOW_FRAMES:
        raise CheckpointRefused("window_frames %r; required %d"
                                % (payload.get("window_frames"), CL.WINDOW_FRAMES))
    if payload.get("window_mode") != FB.MODE_OFFLINE:
        raise CheckpointRefused("window_mode %r; the production binding is offline"
                                % payload.get("window_mode"))
    for key, live in (("pre_frames", FB.DEFAULT_PRE), ("post_frames", FB.DEFAULT_POST)):
        if int(schema.get(key, -1)) != int(live):
            raise CheckpointRefused("%s %r; required %d" % (key, schema.get(key), live))
    if payload.get("taxonomy_version") != LB.TAXONOMY_VERSION:
        raise CheckpointRefused("taxonomy_version %r; required %r"
                                % (payload.get("taxonomy_version"), LB.TAXONOMY_VERSION))
    if list(payload.get("classes") or []) != LB.classes():
        raise CheckpointRefused("class list missing or not in the frozen order %s"
                                % LB.classes())
    sd = payload.get("state_dict") or {}
    mean, scale, fitted = (sd.get("norm.mean"), sd.get("norm.scale"), sd.get("norm.fitted"))
    if mean is None or scale is None or fitted is None:
        raise CheckpointRefused("no fitted feature normaliser in the state_dict")
    m, s = np.asarray(mean, dtype=np.float64), np.asarray(scale, dtype=np.float64)
    if m.shape != (FB.FEATURE_COUNT,) or s.shape != (FB.FEATURE_COUNT,) \
            or not np.all(np.isfinite(m)) or not np.all(np.isfinite(s)) or np.any(s <= 0) \
            or float(np.asarray(fitted).reshape(-1)[0]) != 1.0:
        raise CheckpointRefused("normaliser statistics are not finite, fitted and positive")


class StrokeInference:
    """One engine per process. Deterministic: CPU, eval mode, no sampling."""

    def __init__(self, checkpoint: Optional[str] = None,
                 abstain_below_confidence: Optional[float] = None):
        if abstain_below_confidence is not None and not (
                isinstance(abstain_below_confidence, (int, float))
                and 0.0 < float(abstain_below_confidence) < 1.0):
            raise ValueError("abstain_below_confidence must be None or in (0, 1)")
        self.threshold = None if abstain_below_confidence is None \
            else float(abstain_below_confidence)
        self.clf = CL.TemporalStrokeClassifier()
        self.checkpoint_sha256: Optional[str] = None
        self.load_error: Optional[str] = None
        if checkpoint:
            self._load(checkpoint)

    def _load(self, path: str) -> None:
        if os.path.basename(path) in CL.FORBIDDEN_CHECKPOINTS:
            raise CheckpointRefused("%s is a refused 12-class BFMD checkpoint"
                                    % os.path.basename(path))
        if not os.path.exists(path):
            raise CheckpointRefused("no checkpoint file")
        import torch
        try:
            payload = torch.load(path, map_location="cpu", weights_only=True)
        except Exception as exc:                                       # noqa: BLE001
            raise CheckpointRefused("not loadable with weights_only=True: %s"
                                    % type(exc).__name__)
        verify_payload(payload)
        try:
            self.clf.load(path)
        except CL.ClassifierError as exc:
            raise CheckpointRefused(str(exc)[:200])
        self.checkpoint_sha256 = _sha256(path)

    # ------------------------------------------------------------------ describe
    @property
    def model_state(self) -> str:
        return self.clf.state

    def model_ref(self) -> Dict[str, Any]:
        return {"state": self.clf.state, "classifier_version": CL.CLASSIFIER_VERSION,
                "arch": self.clf.arch,
                "checkpoint_sha256": (self.checkpoint_sha256 or "")[:16] or None,
                "abstain_below_confidence": self.threshold}

    @staticmethod
    def contract_ref() -> Dict[str, Any]:
        return {"feature_schema": FB.SCHEMA_VERSION, "window_frames": CL.WINDOW_FRAMES,
                "features_per_frame": FB.FEATURE_COUNT, "window_mode": FB.MODE_OFFLINE,
                "validity": WE.VALIDITY_VERSION, "window_evidence": WE.WINDOW_EVIDENCE_VERSION,
                "taxonomy": LB.TAXONOMY_VERSION, "class_order": LB.classes()}

    # ------------------------------------------------------------------ validate
    @staticmethod
    def validate(features) -> List[str]:
        if features is None:
            return ["NO_FEATURES"]
        try:
            arr = np.asarray(features)
        except Exception as exc:                                       # noqa: BLE001
            return ["NOT_ARRAY_LIKE:%s" % type(exc).__name__]
        if arr.dtype == object or arr.dtype.kind not in "fiu":
            return ["DTYPE_%s_NOT_NUMERIC" % arr.dtype]
        if arr.shape != (CL.WINDOW_FRAMES, FB.FEATURE_COUNT):
            return ["SHAPE_%s_EXPECTED_%s" % (list(arr.shape),
                                              [CL.WINDOW_FRAMES, FB.FEATURE_COUNT])]
        bad = int(np.sum(~np.isfinite(arr.astype(np.float64))))
        if bad:
            return ["NONFINITE_VALUES:%d" % bad]
        return []

    # ------------------------------------------------------------------ classify
    def classify(self, features, *, window_evidence: Optional[Dict[str, Any]] = None,
                 contact: Optional[Dict[str, Any]] = None,
                 timestamp: Optional[Dict[str, Any]] = None,
                 frame_index: Optional[int] = None,
                 provenance: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        t0 = time.perf_counter()
        ev = window_evidence or {}
        out: Dict[str, Any] = {
            "result_version": RESULT_VERSION, "status": None,
            "predicted_class": None, "probabilities": None,
            "class_order": LB.classes(), "confidence": None,
            "confidence_kind": "softmax_maximum", "confidence_calibrated": False,
            "abstention": {"abstained": False, "reasons": []},
            "model": self.model_ref(), "feature_contract": self.contract_ref(),
            "contact_event": contact, "frame_index": frame_index,
            "timestamp": timestamp,
            "window_evidence": {k: ev.get(k) for k in (
                "eligible", "reasons", "flags", "coverage", "validity", "detail")}
            if ev else None,
            "provenance": dict(provenance or {}),
            "is_ground_truth": False, "deterministic": True}

        def done(status: str, reasons: List[str]) -> Dict[str, Any]:
            out["status"] = status
            if status != CLASSIFIED:
                out["abstention"] = {"abstained": True, "reasons": reasons}
            out["timing"] = {"latency_ms": round((time.perf_counter() - t0) * 1000, 3)}
            return out

        bad = self.validate(features)
        if bad:
            return done(REJECTED_INPUT, ["INPUT_REJECTED:" + b for b in bad])
        if ev and not ev.get("eligible", False):
            return done(ABSTAINED, [A_EVIDENCE] + list(ev.get("reasons") or []))
        if self.clf.state != CL.TRAINED:
            return done(ABSTAINED, [A_UNTRAINED])
        try:
            pred = self.clf.predict(np.asarray(features, dtype=np.float64))
            scores = pred.get("model_scores") or {}
            probs = [float(scores[c]) for c in LB.classes()]
            if len(probs) != 9 or not all(math.isfinite(p) for p in probs):
                raise ValueError("model returned %d scores, some non-finite" % len(probs))
        except Exception as exc:                                       # noqa: BLE001
            return done(ERROR, ["INFERENCE_FAILED:%s" % type(exc).__name__])
        best = int(np.argmax(probs))
        out["probabilities"] = [round(p, 6) for p in probs]
        out["confidence"] = round(probs[best], 6)
        if self.threshold is not None and probs[best] < self.threshold:
            out["below_threshold_candidate"] = LB.classes()[best]
            return done(ABSTAINED, [A_BELOW])
        name = LB.classes()[best]
        out["predicted_class"] = {"id": best, "name": name, "display": DISPLAY[name]}
        return done(CLASSIFIED, [])
