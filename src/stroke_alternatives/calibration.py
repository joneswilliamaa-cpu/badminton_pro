"""
Calibration for every model, through the multimodal benchmark's protocol
(src/stroke_multimodal/calibration.decide_temperature): a temperature is fitted on VALIDATION,
adopted only if it improves held-out calibration on both video-hash halves of VALIDATION, and
never fitted, chosen or checked on test or unseen windows.

Scores are logit-like: decision values (SVM), cosine/distance logits (prototype), network logits,
or log-probabilities (random forest, XGBoost, k-NN - softmax(log p / T) re-sharpens p).
"""
from __future__ import annotations

import os
import sys
from typing import Dict, Sequence

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import calibration as MCAL, metrics as MT    # noqa: E402

reliability_plot = MCAL.reliability_plot


def decide(val_scores: np.ndarray, y_val: np.ndarray, val_videos: Sequence[str]) -> Dict:
    return MCAL.decide_temperature(np.asarray(val_scores, np.float64), y_val, val_videos)


def probabilities(scores: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    return MT.softmax(np.asarray(scores, np.float64), temperature)
