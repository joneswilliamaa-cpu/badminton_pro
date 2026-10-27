"""
The 9-class temporal classifier: a thin wrapper over the EXISTING architecture.

WHAT IS REUSED
    `src/stroke/model.py` already provides MLP, GRU and TCN backbones with a
    FeatureNormaliser and AttentionPool, and `build_model(arch, n_classes, window,
    n_features, ...)` already parameterises both the class count and the feature count. So a
    9-class model over a modality subset needs NO new architecture, and none is written here.

WHAT THIS ADDS
    The production binding: 9 classes in the frozen taxonomy order, the 31-frame window, the
    modality mask that makes ablation real, and an inference path that returns scores plus an
    abstention when the evidence does not support a decision.

UNTRAINED IS A STATE, NOT AN ERROR
    No checkpoint exists for the 9-class space, and none can until approved annotations do.
    `predict()` on an untrained model returns UNTRAINED with no label rather than random
    logits dressed as scores. A randomly-initialised head produces confident-looking
    softmax output, which is the single most misleading thing this module could do.

WHY THE EXISTING CHECKPOINT IS NOT LOADED
    `outputs/stroke_models/BFMD_offline_tcn.pt` is a 12-class model whose classes include
    block, push, press and net_kill, trained on BFMD - which is LICENSE_BLOCKED. Loading it
    would import both a forbidden vocabulary and a forbidden training source.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_temporal import labels as LB                            # noqa: E402
from src.stroke_temporal import modalities as MO                        # noqa: E402

CLASSIFIER_VERSION = "temporal_stroke_classifier/1"
WINDOW_FRAMES = 31

# States the classifier itself may report, before any fusion.
TRAINED = "TRAINED"
UNTRAINED = "UNTRAINED"
MODEL_STATES = (TRAINED, UNTRAINED)

FORBIDDEN_CHECKPOINTS = ("BFMD_offline_tcn.pt", "BFMD_online_tcn.pt")

DEFAULT_ARCH = "tcn"
DEFAULT_HIDDEN = 128
DEFAULT_DROPOUT = 0.3


class ClassifierError(ValueError):
    """A refusal. Never caught and turned into a prediction."""


class TemporalStrokeClassifier:
    """
    Wraps the existing TemporalStrokeModel for the 9-class production space.

    The model is built lazily: constructing this object must not require torch, so the
    dataset contract, the modality report and the tests can all run on a machine that never
    touches a GPU.
    """

    version = CLASSIFIER_VERSION

    def __init__(self, arch: str = DEFAULT_ARCH,
                 modalities: Optional[Sequence[str]] = None,
                 hidden: int = DEFAULT_HIDDEN, dropout: float = DEFAULT_DROPOUT,
                 checkpoint: Optional[str] = None):
        self.arch = arch
        self.hidden = hidden
        self.dropout = dropout
        self.classes = LB.classes()
        self.label_to_index = LB.label_to_index()
        self.index_to_label = LB.index_to_label()
        self.window = WINDOW_FRAMES
        self.modalities = list(modalities) if modalities else list(MO.MODALITIES)
        unknown = sorted(set(self.modalities) - set(MO.MODALITIES))
        if unknown:
            raise ClassifierError("unknown modality/modalities: %s" % unknown)
        self.n_features = len(MO.describe()["columns_per_modality"]) and \
            MO.describe()["feature_count"]
        self._net = None
        self.checkpoint = checkpoint
        self.state = UNTRAINED
        if checkpoint:
            self.load(checkpoint)

    # ------------------------------------------------------------------ build
    def build(self):
        """Instantiate the existing architecture. Imports torch only when called."""
        if self._net is not None:
            return self._net
        from src.stroke import model as SM
        if self.arch not in SM.ARCHITECTURES:
            raise ClassifierError("arch=%r must be one of %s"
                                  % (self.arch, list(SM.ARCHITECTURES)))
        self._net = SM.build_model(
            self.arch, n_classes=len(self.classes), window=self.window,
            n_features=self.n_features, source_dataset="",
            window_mode="offline", hidden=self.hidden, dropout=self.dropout)
        return self._net

    def load(self, checkpoint: str):
        """
        Load a 9-class checkpoint, or refuse.

        The two BFMD checkpoints are refused by name: they are 12-class models carrying
        block, push, press and net_kill, trained on licence-blocked footage.
        """
        base = os.path.basename(checkpoint)
        if base in FORBIDDEN_CHECKPOINTS:
            raise ClassifierError(
                "%s is a 12-class BFMD checkpoint. Its vocabulary includes block, push, "
                "press and net_kill, and its training source is LICENSE_BLOCKED. It is "
                "refused rather than remapped onto the nine." % base)
        if not os.path.exists(checkpoint):
            raise ClassifierError("no checkpoint at %s" % checkpoint)
        import torch
        # weights_only=True deliberately. This module defines its own checkpoint format -
        # a state_dict plus a class list and a count - so it can require that the file
        # contain nothing but tensors and primitives. A checkpoint that will not load this
        # way contains pickled objects it has no business carrying, and refusing it is the
        # correct outcome rather than unpickling arbitrary code to be helpful.
        try:
            payload = torch.load(checkpoint, map_location="cpu", weights_only=True)
        except Exception as exc:                                       # noqa: BLE001
            raise ClassifierError(
                "%s could not be loaded safely (weights_only=True): %s: %s. A production "
                "checkpoint must contain only tensors and primitives."
                % (base, type(exc).__name__, exc))
        n = payload.get("n_classes") or len(payload.get("classes") or [])
        if n != len(self.classes):
            raise ClassifierError(
                "checkpoint declares %s classes but production requires %d. A class-count "
                "mismatch means the logit order is unknown, so the labels would be wrong "
                "rather than merely inaccurate." % (n, len(self.classes)))
        stored = list(payload.get("classes") or [])
        if stored and stored != self.classes:
            raise ClassifierError(
                "checkpoint class order %s differs from the frozen taxonomy order %s"
                % (stored, self.classes))
        self.build().load_state_dict(payload["state_dict"])
        self.checkpoint = checkpoint
        self.state = TRAINED
        return self

    # ------------------------------------------------------------------ predict
    def predict(self, window, *, event_id: Optional[str] = None,
                temporal_window_complete: bool = True,
                feature_quality: Optional[float] = None) -> Dict[str, Any]:
        """
        One prediction from a [31, 104] window.

        Refuses before it guesses: an incomplete window, a wrong shape, or an untrained model
        each produce a state and no label. A randomly-initialised head would emit a confident
        softmax, so UNTRAINED must be checked before any forward pass.
        """
        started = time.perf_counter()
        base = {
            "classifier_version": CLASSIFIER_VERSION,
            "event_id": event_id,
            "model_state": self.state,
            "arch": self.arch,
            "modalities_used": list(self.modalities),
            "window": self.window,
            "n_features": self.n_features,
            "checkpoint": self.checkpoint,
            "taxonomy_version": LB.TAXONOMY_VERSION,
            "model_label": None,
            "model_confidence": None,
            "model_scores": {},
            "decision_state": LB.INSUFFICIENT_EVIDENCE,
            "reasons": [],
        }

        if not temporal_window_complete:
            base["reasons"].append("TEMPORAL_WINDOW_INCOMPLETE")
            base["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            return base

        try:
            import numpy as np
            arr = np.asarray(window, dtype="float64")
        except Exception as exc:                                       # noqa: BLE001
            base["reasons"].append("WINDOW_NOT_ARRAY_LIKE:%s" % type(exc).__name__)
            base["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            return base

        if arr.shape != (self.window, self.n_features):
            base["reasons"].append(
                "WINDOW_SHAPE_%r_EXPECTED_%r" % (tuple(arr.shape),
                                                 (self.window, self.n_features)))
            base["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            return base

        if self.state != TRAINED:
            base["reasons"].append(
                "MODEL_UNTRAINED_NO_NINE_CLASS_CHECKPOINT_EXISTS")
            base["model_state"] = UNTRAINED
            base["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
            return base

        masked = MO.select_modalities(arr, self.modalities)
        scores = self._forward(masked)
        top = max(scores, key=lambda k: scores[k])
        base.update({
            "model_label": top,
            "model_confidence": scores[top],
            "model_scores": scores,
            "decision_state": LB.CONFIDENT,
            "reasons": [],
        })
        base["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
        return base

    def _forward(self, masked) -> Dict[str, float]:
        import numpy as np
        import torch
        net = self.build()
        net.eval()
        # NaN marks a masked or absent measurement. The normaliser cannot consume NaN, so it
        # is replaced HERE, at the tensor boundary, and the presence flags already carry the
        # fact that the value was absent. This is not imputation of a measurement: the model
        # is told via the flag that the channel is off.
        clean = np.nan_to_num(masked, nan=0.0, posinf=0.0, neginf=0.0)
        x = torch.from_numpy(clean[None, :, :]).float()
        with torch.no_grad():
            logits = net(x)
            probs = torch.softmax(logits, dim=1)[0].tolist()
        return {self.index_to_label[i]: round(float(p), 6) for i, p in enumerate(probs)}

    # ------------------------------------------------------------------ describe
    def describe(self) -> Dict[str, Any]:
        cols = MO.describe()["columns_per_modality"]
        return {
            "classifier_version": CLASSIFIER_VERSION,
            "arch": self.arch,
            "architecture_source": "src/stroke/model.py (reused unchanged)",
            "classes": self.classes,
            "n_classes": len(self.classes),
            "window": self.window,
            "n_features": self.n_features,
            "modalities_used": self.modalities,
            "columns_by_modality": {m: cols[m] for m in self.modalities},
            "active_column_count": sum(cols[m] for m in self.modalities),
            "hidden": self.hidden,
            "dropout": self.dropout,
            "model_state": self.state,
            "checkpoint": self.checkpoint,
            "trained": self.state == TRAINED,
            "why_untrained": (
                None if self.state == TRAINED else
                "no 9-class checkpoint exists. Training requires approved annotations on "
                "rights-cleared footage, of which the project currently holds 0."),
            "forbidden_checkpoints": list(FORBIDDEN_CHECKPOINTS),
        }
