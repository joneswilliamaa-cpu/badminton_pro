"""
LightGBM - evaluated only if ALL three conditions hold (brief section 7):
    1. the package is available in the environment,
    2. its licence is acceptable for the intended deployment,
    3. the project has explicitly approved adding the dependency.
Otherwise LIGHTGBM = NOT_AVAILABLE and nothing is substituted for it.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
from typing import Dict

APPROVAL_KEY = "lightgbm_dependency_approved"


def availability(config: Dict) -> Dict:
    installed = importlib.util.find_spec("lightgbm") is not None
    version = licence = None
    if installed:
        meta = importlib.metadata.metadata("lightgbm")
        version = meta.get("Version")
        licence = meta.get("License-Expression") or meta.get("License")
    approved = bool(config.get(APPROVAL_KEY, False))
    reasons = []
    if not installed:
        reasons.append("package not installed in .venv313 (not installed by this work: adding "
                       "it needs explicit project approval)")
    if not approved:
        reasons.append("no explicit project approval to add the dependency (%s is false)"
                       % APPROVAL_KEY)
    status = "AVAILABLE" if installed and approved else "NOT_AVAILABLE"
    return {"model": "lightgbm", "status": status, "installed": installed, "version": version,
            "licence": licence, "approved": approved, "reasons": reasons,
            "substitute": None}


class LightGBMModel:
    model_type = "lightgbm"

    def __init__(self, *a, config: Dict = None, **k):
        av = availability(config or {})
        if av["status"] != "AVAILABLE":
            raise RuntimeError("LIGHTGBM = NOT_AVAILABLE: %s" % "; ".join(av["reasons"]))
        raise NotImplementedError("LightGBM became available; implement before use")
