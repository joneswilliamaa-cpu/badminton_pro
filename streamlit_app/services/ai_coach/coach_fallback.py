"""
The answer shown when the language layer cannot be used.

IT IS NOT A DEGRADED ANSWER
    The deterministic facts are complete and correct on their own. The language layer
    exists to make them read more naturally, not to make them true, so falling back costs
    fluency and nothing else.

    That is why the reader is never shown a verification error: the measurements were
    always the answer, and the model was only ever the phrasing.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.ai_coach import response_validator as RV         # noqa: E402

SOURCE_MODEL = "QWEN_LANGUAGE_LAYER"
SOURCE_DETERMINISTIC = "DETERMINISTIC_ANALYTICS_REPORT"

REASONS = {
    "MODEL_ABSENT": ("The declared model is not installed, so the measurements are "
                     "reported directly. No other model is used in its place."),
    "MODEL_IDENTITY_MISMATCH": ("The installed model does not match the declared "
                                "identity, so the measurements are reported directly."),
    "VALIDATION_FAILED": ("The rewritten wording did not match the measurements, so the "
                          "measured report is shown instead."),
    "GENERATION_FAILED": ("The language layer did not return a rewrite, so the measured "
                          "report is shown instead."),
    "MODE_IS_DETERMINISTIC": ("This answer is computed rather than written, so no "
                              "language model is involved."),
    "DATA_MODE": "Data mode shows the measurements without a language layer.",
}


def build(insights: Dict[str, Any], reason: str,
          detail: Optional[str] = None) -> Dict[str, Any]:
    """The deterministic facts as a finished coach response."""
    facts = insights.get("facts") or []
    return {
        "text": insights.get("text", ""),
        "sentences": [f["text"] for f in facts],
        "source": SOURCE_DETERMINISTIC,
        "source_label": "📊 Deterministic Analytics Report",
        "model_used": False,
        "reason": reason,
        "reason_text": REASONS.get(reason, "The measured report is shown."),
        "detail": detail,
        "metrics_used": insights.get("metrics_used") or [],
        "unavailable": insights.get("unavailable") or [],
    }


def from_model(text: str, insights: Dict[str, Any]) -> Dict[str, Any]:
    """A validated rewrite as a finished coach response."""
    return {
        "text": " ".join(str(text or "").split()),
        "sentences": RV.split_sentences(text),
        "source": SOURCE_MODEL,
        "source_label": "🟢 Qwen2.5-1.5B-Instruct",
        "model_used": True,
        "reason": None,
        "reason_text": None,
        "detail": None,
        "metrics_used": insights.get("metrics_used") or [],
        "unavailable": insights.get("unavailable") or [],
    }
