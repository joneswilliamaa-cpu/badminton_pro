"""
LLM_PERFORMANCE_ANALYSIS - a grounded explanation layer over badminton analytics.

SHIPS DISABLED. The model is an explanation layer and never an evidence source: it may
describe measurements, restate them and say what is missing, and it may never upgrade
NOT_VALIDATED into VALIDATED, UNAVAILABLE into zero, AMBIGUOUS into confirmed, or MISSING
into "no event happened".
"""
from .config import DEFAULTS, ConfigError, resolve_config, generation_config   # noqa: F401
from .schema import (SCHEMA_VERSION, LLMAnalysisError, EvidenceBoundaryError,  # noqa: F401
                     make_evidence_bundle, make_response, validate_response,
                     evidence_cell, digest)
