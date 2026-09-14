"""
The grounding gate, as one named entry point.

Sequencing lives in `claim_validator.validate_model_output`; this module exposes it under
the name the contract uses and adds the one convenience the caller wants: a boolean plus the
single failure that fired.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .claim_validator import validate_model_output


def ground(text: str, bundle: Dict[str, Any], relative_tolerance: float = 0.0,
           max_decimals: int = 6) -> Dict[str, Any]:
    """Validate generated text against its evidence bundle. Never raises."""
    try:
        return validate_model_output(text, bundle, relative_tolerance, max_decimals)
    except Exception as exc:                                            # noqa: BLE001
        # A validator that throws must not become a validator that passes.
        return {"ok": False, "failure": "UNSUPPORTED_CLAIM",
                "detail": f"grounding validator raised {type(exc).__name__}",
                "parsed": None, "claims": []}


__all__ = ["ground", "validate_model_output"]
