"""
Provenance completeness, checked before a response is returned.

WHY A SEPARATE VALIDATOR
    A response whose provenance is incomplete is unauditable: nobody can later say which
    model, which prompt version and which evidence produced it. That is a defect even when
    every claim is perfectly grounded, because the grounding cannot be re-checked.
"""
from __future__ import annotations

from typing import Any, Dict, List

REQUIRED_FIELDS = ("pipeline_version", "config_digest", "source_video_id",
                   "analytics_artifact_digest", "model_declared", "model_digest",
                   "prompt_version", "generation_config_digest",
                   "llm_layer_validation_status")

# Provenance must not imply the underlying analytics are validated. They are not.
FORBIDDEN_VALUES = {"llm_layer_validation_status": ("VALIDATED",),
                    "analytics_validation_status": ("VALIDATED",)}


def validate_provenance(prov: Dict[str, Any]) -> Dict[str, Any]:
    missing: List[str] = [k for k in REQUIRED_FIELDS if k not in (prov or {})]
    bad: List[str] = []
    for k, forbidden in FORBIDDEN_VALUES.items():
        if (prov or {}).get(k) in forbidden:
            bad.append(f"{k}={prov[k]!r}")
    return {"missing_fields": missing, "forbidden_values": bad,
            "ok": not missing and not bad,
            "note": "provenance must never imply the underlying badminton analytics are "
                    "validated; they are NOT_VALIDATED and this layer cannot change that."}


__all__ = ["validate_provenance", "REQUIRED_FIELDS"]
