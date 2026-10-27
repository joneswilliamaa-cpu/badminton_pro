"""
Production inference interface: canonical StrokeSample -> one structured, evidence-labelled result.

FAIL CLOSED. Loading refuses (with a specific exception) on: an incomplete checkpoint, a class
mapping that is not the frozen 9-class order, a feature schema or skeleton that differs from the
live one, a pipeline fingerprint that differs from the live pipeline, or weights that do not fit
the configured architecture. An EXPERIMENTAL checkpoint loads only with allow_experimental=True
and every result it produces says EXPERIMENTAL.

NO NEW CLASSES. The output class is one of the 9 frozen classes, or None with REVIEW_REQUIRED.
Evidence fields report availability and measured fraction only - never an explanation.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Dict, List, Optional, Sequence

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, metrics as MT, model as MM  # noqa: E402
from src.stroke_multimodal import fingerprint as FP                     # noqa: E402
from src.stroke_multimodal.input_adapter import (StrokeSample, SHUTTLE_COLS,  # noqa: E402
                                                 SHUTTLE_EXTRA, RACKET_COLS, CONTEXT_COLS)

PRODUCTION_VERSION = "stroke_multimodal_v1"
REQUIRED_KEYS = ("state_dict", "config", "mode", "class_mapping", "class_mapping_sha256",
                 "feature_schema", "skeleton", "pipeline_fingerprint", "temperature",
                 "experiment_id", "dataset_fingerprint")
SHAPES = {"engineered_features": (C.WINDOW, C.N_FEATURES),
          "engineered_mask": (C.WINDOW, C.N_FEATURES),
          "pose": (C.WINDOW, 17, 3), "pose_mask": (C.WINDOW, 17),
          "shuttle": (C.WINDOW, len(SHUTTLE_COLS) + len(SHUTTLE_EXTRA)),
          "shuttle_mask": (C.WINDOW, len(SHUTTLE_COLS) + len(SHUTTLE_EXTRA)),
          "racket": (C.WINDOW, len(RACKET_COLS)), "racket_mask": (C.WINDOW, len(RACKET_COLS)),
          "context": (C.WINDOW, len(CONTEXT_COLS)), "context_mask": (C.WINDOW, len(CONTEXT_COLS))}
MODALITY_EVIDENCE = ("engineered_features", "pose", "shuttle", "racket", "context",
                     "rally_context")


class InferenceError(RuntimeError):
    """Base class: the classifier refuses to produce a result."""


class IncompatibleCheckpoint(InferenceError):
    pass


class UnknownClassMapping(InferenceError):
    pass


class FeatureSchemaMismatch(InferenceError):
    pass


class MissingInput(InferenceError):
    pass


class InvalidInput(InferenceError):
    pass


class ExperimentalModelRefused(InferenceError):
    pass


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


class StrokeClassifier:
    def __init__(self, checkpoint: str, device: Optional[str] = None,
                 allow_experimental: bool = False, current_fingerprint: Optional[Dict] = None,
                 review: Optional[Dict] = None):
        if not os.path.exists(checkpoint):
            raise IncompatibleCheckpoint("checkpoint not found: %s" % checkpoint)
        try:
            ck = torch.load(checkpoint, map_location="cpu", weights_only=True)
        except Exception as e:                                       # noqa: BLE001
            raise IncompatibleCheckpoint("checkpoint unreadable: %s" % e) from e
        missing = [k for k in REQUIRED_KEYS if k not in ck]
        if missing:
            raise IncompatibleCheckpoint("checkpoint lacks %s" % missing)
        # ---- class mapping: frozen order, frozen file
        names = [c["name"] for c in ck["class_mapping"]["classes"]] \
            if isinstance(ck["class_mapping"], dict) and "classes" in ck["class_mapping"] else None
        if names != list(C.CLASS_NAMES) or ck["class_mapping_sha256"] != C.class_mapping_sha256():
            raise UnknownClassMapping("checkpoint class mapping %s is not the frozen 9-class "
                                      "mapping %s" % (names, list(C.CLASS_NAMES)))
        # ---- feature schema + skeleton
        fs = C.feature_schema()
        if ck["feature_schema"].get("sha256") != fs["sha256"] or \
                ck["feature_schema"].get("version") != fs["version"]:
            raise FeatureSchemaMismatch("checkpoint feature schema %s/%s != live %s/%s" % (
                ck["feature_schema"].get("version"), str(ck["feature_schema"].get("sha256"))[:12],
                fs["version"], fs["sha256"][:12]))
        sk = C.skeleton()
        if _sha(ck["skeleton"]["edges"]) != _sha(sk["edges"]):
            raise FeatureSchemaMismatch("checkpoint skeleton differs from the pose model's")
        # ---- pipeline fingerprint: FAIL CLOSED
        FP.verify(ck["pipeline_fingerprint"], current_fingerprint)
        # ---- mode
        self.mode = ck["mode"]
        if self.mode != C.MODE_PRODUCTION and not allow_experimental:
            raise ExperimentalModelRefused("checkpoint %s is %s, not PRODUCTION" % (
                ck["experiment_id"], self.mode))
        self.config = ck["config"]
        try:
            self.net = MM.build(self.config, sk["edges"])
            self.net.load_state_dict(ck["state_dict"], strict=True)
        except Exception as e:                                       # noqa: BLE001
            raise IncompatibleCheckpoint("weights do not fit the configured model: %s" % e) from e
        self.dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.net.to(self.dev).eval()
        self.temperature = float(ck["temperature"])
        self.experiment_id = ck["experiment_id"]
        self.pipeline_fingerprint = ck["pipeline_fingerprint"]["fingerprint"]
        self.dataset_version = ck["dataset_fingerprint"]
        self.feature_schema_version = fs["version"]
        self.model_version = PRODUCTION_VERSION if self.mode == C.MODE_PRODUCTION else \
            "%s (%s)" % (self.experiment_id, self.mode)
        self.review = {"confident": 0.70, "uncertain": 0.40,
                       "require_player_at_contact": True,
                       "require_any_of": ["pose", "shuttle"]}
        self.review.update(self.config.get("review") or {})
        self.review.update(review or {})
        if not 0 <= self.review["uncertain"] <= self.review["confident"] <= 1:
            raise InferenceError("review thresholds must satisfy 0 <= uncertain <= confident <= 1")
        self._player_present = C.feature_schema()["names"].index("player.present")

    # ---------------------------------------------------------------- input
    def _validate(self, s: StrokeSample):
        if not isinstance(s, StrokeSample):
            raise InvalidInput("expected a StrokeSample, got %s" % type(s).__name__)
        for k, shape in SHAPES.items():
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
        for m in MODALITY_EVIDENCE[:5]:
            if s.evidence.get(m) not in C.evidence_states():
                raise MissingInput("evidence state for %s is %r, not one of %s" % (
                    m, s.evidence.get(m), C.evidence_states()))

    def _batch(self, samples: Sequence[StrokeSample]) -> Dict[str, torch.Tensor]:
        b = {}
        for k in SHAPES:
            arr = np.stack([np.asarray(getattr(s, k)) for s in samples])
            t = torch.as_tensor(arr, device=self.dev)
            b[k] = t.bool() if k.endswith("mask") else t.float()
        b["modality_available"] = torch.as_tensor(
            [[True, s.evidence["pose"] == "MEASURED",
              s.evidence["shuttle"] == "MEASURED" or s.evidence["racket"] == "MEASURED",
              s.evidence["context"] == "MEASURED"] for s in samples], device=self.dev)
        return b

    # ---------------------------------------------------------------- output
    def _evidence(self, s: StrokeSample) -> Dict:
        frac = {"engineered_features": float(np.mean(s.engineered_mask)),
                "pose": float(np.mean(s.pose_mask)),
                "shuttle": float(np.mean(s.shuttle_mask[:, 0])),
                "racket": float(np.mean(s.racket_mask[:, 0])),
                "context": float(np.mean(s.context_mask))}
        return {m: {"state": s.evidence.get(m, "UNAVAILABLE"),
                    "measured_fraction": frac.get(m)} for m in MODALITY_EVIDENCE}

    def _review(self, s: StrokeSample, conf: float):
        why = []
        if self.review["require_player_at_contact"] and \
                s.engineered_features[C.PRE, self._player_present] <= 0.5:
            why.append("no hitter observed at the contact frame")
        need = self.review["require_any_of"]
        if need and not any(s.evidence.get(m) == "MEASURED" for m in need):
            why.append("none of %s is MEASURED" % need)
        if conf < self.review["uncertain"]:
            why.append("confidence %.3f < %.2f" % (conf, self.review["uncertain"]))
        if why:
            return C.REVIEW_REQUIRED, why
        if conf < self.review["confident"]:
            return C.REVIEW_UNCERTAIN, ["confidence %.3f < %.2f" % (conf,
                                                                     self.review["confident"])]
        return C.REVIEW_CONFIDENT, []

    @torch.no_grad()
    def predict_batch(self, samples: Sequence[StrokeSample]) -> List[Dict]:
        if not samples:
            return []
        for s in samples:
            self._validate(s)
        logits = self.net(self._batch(samples))["logits"].float().cpu().numpy()
        probs = MT.softmax(logits, self.temperature)
        out = []
        for s, p in zip(samples, probs):
            k = int(p.argmax())
            conf = float(p[k])
            state, why = self._review(s, conf)
            decided = state != C.REVIEW_REQUIRED
            out.append({
                "stroke_class": C.CLASS_NAMES[k] if decided else None,
                "class_id": k if decided else None,
                "confidence": conf,
                "review_state": state, "review_reasons": why,
                "candidate_class": C.CLASS_NAMES[k],
                "probabilities": {C.CLASS_NAMES[i]: float(p[i]) for i in range(C.N_CLASSES)},
                "evidence": self._evidence(s),
                "sample_id": s.sample_id, "contact_frame": int(s.contact_frame),
                "model_version": self.model_version,
                "model_status": "PRODUCTION" if self.mode == C.MODE_PRODUCTION
                else "EXPERIMENTAL - NOT A PRODUCTION MODEL",
                "dataset_version": self.dataset_version,
                "feature_schema_version": self.feature_schema_version,
                "pipeline_fingerprint": self.pipeline_fingerprint,
                "temperature": self.temperature})
        return out

    def predict(self, sample: StrokeSample) -> Dict:
        return self.predict_batch([sample])[0]


# ==================================================================== AI coach
def coach_event(result: Dict, sample: StrokeSample, names: Optional[Sequence[str]] = None
                ) -> Dict:
    """
    The structured stroke event handed to analytics / the AI coach. The LLM never decides the
    class; every measurement carries its unit and evidence state, and absent values are None with
    MISSING / UNAVAILABLE - never a substitute number.
    """
    names = list(names or C.feature_schema()["names"])
    X, M = sample.engineered_features, sample.engineered_mask
    t = C.PRE

    def at(col):
        j = names.index(col)
        return (float(X[t, j]), "MEASURED") if M[t, j] else (None, "MISSING")
    speed, s_state = at("shuttle.speed")
    px, p_state = at("player.court_x")
    py, _ = at("player.court_y")
    return {"stroke": result["stroke_class"], "class_id": result["class_id"],
            "confidence": result["confidence"], "review_state": result["review_state"],
            "contact_frame": result["contact_frame"], "player_id": sample.player_id,
            "rally_id": None, "rally_id_state": "UNAVAILABLE",
            "shuttle_speed": {"value": speed, "state": s_state,
                              "unit": "normalised court units per second (court_frame)",
                              "validated_against_ground_truth": False},
            "contact_position": {"court_x": px, "court_y": py, "state": p_state,
                                 "unit": "normalised court coordinates (court_frame)"},
            "evidence_state": {m: v["state"] for m, v in result["evidence"].items()},
            "model_version": result["model_version"], "model_status": result["model_status"],
            "pipeline_fingerprint": result["pipeline_fingerprint"]}
