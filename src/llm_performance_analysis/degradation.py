"""
How this layer degrades, declared as data.

THE INVARIANT: the analytics pipeline must continue. Nothing in this module can remove a
detection, change a track, mutate an analytics record or stop a frame - the layer is
downstream of everything and writes to nothing.

NO RETRY LOOPS. A model that is absent will still be absent on the second call; a timeout
that fired once will fire again; malformed JSON regenerated is malformed JSON twice. Each
failure below maps to exactly one structured outcome, once.
"""
from __future__ import annotations

from typing import Dict

from .schema import (STATUS_AMBIGUOUS_PLAYER, STATUS_ANALYSIS_UNAVAILABLE,
                     STATUS_INVALID_EVIDENCE_REFERENCE, STATUS_INVALID_MODEL_JSON,
                     STATUS_NO_ANALYTICS, STATUS_PROMPT_INJECTION, STATUS_STALE_EVIDENCE,
                     STATUS_UNSUPPORTED_CLAIM, STATUS_UNSUPPORTED_NUMERIC_CLAIM)

DEGRADATION_TABLE: Dict[str, Dict[str, object]] = {
    "MODEL_ABSENT": {"status": STATUS_ANALYSIS_UNAVAILABLE, "retries": 0,
                     "pipeline_continues": True,
                     "note": "the declared model is not on this machine; nothing is "
                             "downloaded and no other model is substituted"},
    "MODEL_LOAD_FAILURE": {"status": STATUS_ANALYSIS_UNAVAILABLE, "retries": 0,
                           "pipeline_continues": True},
    "MODEL_TIMEOUT": {"status": STATUS_ANALYSIS_UNAVAILABLE, "retries": 0,
                      "pipeline_continues": True,
                      "note": "a deadline that fired once will fire again"},
    "INVALID_MODEL_JSON": {"status": STATUS_INVALID_MODEL_JSON, "retries": 0,
                           "pipeline_continues": True,
                           "note": "malformed output is refused, never repaired: guessing "
                                   "what it meant is the inference this layer prevents"},
    "UNSUPPORTED_CLAIM": {"status": STATUS_UNSUPPORTED_CLAIM, "retries": 0,
                          "pipeline_continues": True,
                          "note": "the whole response is discarded, not partially rendered"},
    "INVALID_EVIDENCE_REFERENCE": {"status": STATUS_INVALID_EVIDENCE_REFERENCE,
                                   "retries": 0, "pipeline_continues": True},
    "NUMERIC_MISMATCH": {"status": STATUS_UNSUPPORTED_NUMERIC_CLAIM, "retries": 0,
                         "pipeline_continues": True,
                         "note": "the incorrect figure must not reach the user"},
    "AMBIGUOUS_PLAYER": {"status": STATUS_AMBIGUOUS_PLAYER, "retries": 0,
                         "pipeline_continues": True,
                         "note": "the system never chooses between two candidate players"},
    "NO_ANALYTICS_AVAILABLE": {"status": STATUS_NO_ANALYTICS, "retries": 0,
                               "pipeline_continues": True},
    "STALE_EVIDENCE": {"status": STATUS_STALE_EVIDENCE, "retries": 0,
                       "pipeline_continues": True,
                       "note": "an evidence digest that no longer matches the store is a "
                               "cache miss, never a served answer"},
    "CACHE_CORRUPTION": {"status": None, "retries": 0, "pipeline_continues": True,
                         "note": "treated as a miss and counted; never served"},
    "PROMPT_INJECTION_ATTEMPT": {"status": STATUS_PROMPT_INJECTION, "retries": 0,
                                 "pipeline_continues": True,
                                 "note": "refused BEFORE generation"},
}

MUTATION_FORBIDDEN = ("production_config", "model_checkpoints", "analytics_artifacts",
                      "upstream_pipeline_outputs", "detections", "tracking", "association",
                      "contact", "shot", "rally")

__all__ = ["DEGRADATION_TABLE", "MUTATION_FORBIDDEN"]
