"""
Resolution and validation of the LLM analysis configuration.

WHY `enabled: true` IS NOT A PROMOTION
    Enabling yields an EXPERIMENTAL observer. `mode: production` is refused outright, and
    `action` accepts only `observe`; `emit`, `publish` and `answer_user` are refused BY NAME
    so the error explains itself. No combination of keys produces a layer permitted to put
    generated text in front of a user as production output.

WHY EVERY GENERATION PARAMETER SHIPS NULL
    Choosing a temperature or a token budget is choosing how the model behaves, and the
    honest way to choose is against a declared evaluation with an authority behind it. Until
    then a null gates generation off rather than silently defaulting: an unset temperature
    must not become 0.7 because 0.7 is a common value.
"""
from __future__ import annotations

import math
import os
from typing import Any, Dict, Optional, Tuple

DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "mode": "experimental",
    "action": "observe",
    "policy_version": "llm_performance_analysis/1",
    "schema_version": "llm_performance_analysis/1",
    # ---- model. The name is DECLARED; nothing here downloads it.
    "model_family": "qwen",
    "model_name": "Qwen2.5-1.5B",
    "model_path": None,
    "local_only": True,
    "allow_network": False,
    "device": "auto",
    # ---- NOT CALIBRATED. All null; generation is refused until an authority sets them.
    "max_new_tokens": None,
    "temperature": None,
    "top_p": None,
    "repetition_penalty": None,
    "seed": None,
    "timeout_seconds": None,
    # ---- DECLARED STRUCTURAL. Bounds and shapes, never behaviour of the model.
    "max_evidence_cells": 48,
    "max_question_chars": 512,
    "cache_max_entries": 256,
    "prompt_version": "llm_analysis_prompt/1",
    # ---- validator policy. DECLARED, not tuned - see numeric_validator.
    "numeric_rounding_max_decimals": 6,
    "numeric_relative_tolerance": 0.0,
}

_MODES = ("experimental",)
_REFUSED_MODES = ("production", "staging", "shadow")
_ACTIONS = ("observe",)
# `score_match` and `declare_winner` are listed even though nothing implements them:
# an action that is refused BY NAME produces an error explaining why the capability
# does not exist, while an unlisted one produces "not in the allowed list", which
# reads like an oversight somebody could fix.
_REFUSED_ACTIONS = ("emit", "publish", "answer_user", "promote", "autonomous",
                    "score_match", "declare_winner", "rank_players")
_NULLABLE = ("model_path", "max_new_tokens", "temperature", "top_p",
             "repetition_penalty", "seed", "timeout_seconds")
_INT_KEYS = ("max_new_tokens", "seed", "max_evidence_cells", "max_question_chars",
             "cache_max_entries", "numeric_rounding_max_decimals")
_POSITIVE = ("max_evidence_cells", "max_question_chars", "cache_max_entries")
_GENERATION_SET = ("max_new_tokens", "temperature", "top_p", "repetition_penalty")
_POLICY_VERSIONS = ("llm_performance_analysis/1",)
_SCHEMA_VERSIONS = ("llm_performance_analysis/1",)
_SUPPORTED_MODELS = ("Qwen2.5-1.5B",)

# Config keys this layer REFUSES TO HAVE. Kept here rather than in the shared
# `config_validation` module because two existing test modules scan that file for these very
# words; the vocabulary belongs with the contract it describes.
REFUSED_CONFIG_KEYS = ("allow_hallucination", "skip_grounding", "skip_validation",
                       "trust_model_output", "force", "override", "bypass",
                       "allow_unvalidated", "disable_claim_validator",
                       "disable_numeric_validator", "auto_promote", "network",
                       "allow_download", "tools", "enable_tools", "shell", "filesystem")

EVIDENCE_CLASS = {
    "model_name": "DECLARED_NOT_MEASURED",
    "max_new_tokens": "NOT_CALIBRATED",
    "temperature": "NOT_CALIBRATED",
    "top_p": "NOT_CALIBRATED",
    "repetition_penalty": "NOT_CALIBRATED",
    "seed": "NOT_CALIBRATED",
    "timeout_seconds": "NOT_CALIBRATED",
    "max_evidence_cells": "DECLARED_STRUCTURAL",
    "max_question_chars": "DECLARED_STRUCTURAL",
    "cache_max_entries": "DECLARED_STRUCTURAL",
    "prompt_version": "DECLARED_STRUCTURAL",
    "numeric_rounding_max_decimals": "DECLARED_NOT_TUNED",
    "numeric_relative_tolerance": "DECLARED_NOT_TUNED",
}


class ConfigError(ValueError):
    """Raised for an invalid configuration. Never caught and defaulted away."""


def _bool(v, name):
    if not isinstance(v, bool):
        raise ConfigError(f"{name} must be a bool, got {v!r}")
    return v


def resolve_config(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Resolve the `llm_performance_analysis` block. Unknown keys are errors."""
    section = (cfg or {}).get("llm_performance_analysis")
    out = dict(DEFAULTS)
    if section is None:
        return out
    if not isinstance(section, dict):
        raise ConfigError(f"llm_performance_analysis must be a mapping, got "
                          f"{type(section).__name__}")
    # Accept the nested shape the brief writes, flattened into the resolved dict.
    flat: Dict[str, Any] = {}
    for k, v in section.items():
        if k == "model" and isinstance(v, dict):
            for mk, mv in v.items():
                flat[{"family": "model_family", "name": "model_name",
                      "path": "model_path"}.get(mk, mk)] = mv
        elif k == "generation" and isinstance(v, dict):
            flat.update(v)
        else:
            flat[k] = v

    unknown = set(flat) - set(DEFAULTS)
    if unknown:
        hit = sorted(set(unknown) & set(REFUSED_CONFIG_KEYS))
        if hit:
            raise ConfigError(
                f"llm_performance_analysis does not support {hit}. The grounding and numeric "
                f"validators are not optional features that can be switched off - they are "
                f"the reason generated text is allowed anywhere near a user. Network access, "
                f"tool execution and filesystem access are absent by design, not disabled.")
        raise ConfigError(
            f"unknown llm_performance_analysis key(s): {sorted(unknown)}. An unknown key is "
            f"an error so a misspelled safety flag cannot be silently ignored.")

    for k, v in flat.items():
        d = DEFAULTS[k]
        if k == "mode":
            if v in _REFUSED_MODES:
                raise ConfigError(
                    f"llm_performance_analysis.mode may not be {v!r}. No grounding "
                    f"evaluation has been run against this model, the evaluation corpus is "
                    f"synthetic, and no promotion policy is locked. Generated analytics "
                    f"are not production analytics.")
            if v not in _MODES:
                raise ConfigError(f"mode must be one of {_MODES}, got {v!r}")
            out[k] = v
        elif k == "action":
            if v in _REFUSED_ACTIONS:
                raise ConfigError(
                    f"llm_performance_analysis.action may not be {v!r}. `observe` is the "
                    f"only implemented action: it produces a validated record for "
                    f"inspection. `emit`, `publish` and `answer_user` would put generated "
                    f"text in front of a user as product, which requires a grounding "
                    f"evaluation that has not been run.")
            if v not in _ACTIONS:
                raise ConfigError(f"action must be one of {_ACTIONS}, got {v!r}")
            out[k] = v
        elif k == "model_name":
            if v not in _SUPPORTED_MODELS:
                raise ConfigError(
                    f"llm_performance_analysis.model_name {v!r} is not supported by this "
                    f"build (supported: {_SUPPORTED_MODELS}). Substituting a different "
                    f"model would invalidate every prompt and evaluation artefact recorded "
                    f"against the declared one.")
            out[k] = v
        elif k == "policy_version":
            if v not in _POLICY_VERSIONS:
                raise ConfigError(f"policy_version {v!r} is not supported")
            out[k] = v
        elif k == "schema_version":
            if v not in _SCHEMA_VERSIONS:
                raise ConfigError(f"schema_version {v!r} is not supported")
            out[k] = v
        elif k in ("model_family", "device", "prompt_version"):
            if not isinstance(v, str):
                raise ConfigError(f"{k} must be a string, got {v!r}")
            out[k] = v
        elif k == "model_path":
            if v is not None and not isinstance(v, str):
                raise ConfigError(f"model_path must be a string or null, got {v!r}")
            out[k] = v
        elif isinstance(d, bool):
            out[k] = _bool(v, f"llm_performance_analysis.{k}")
        elif k in _NULLABLE and v is None:
            out[k] = None
        else:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"llm_performance_analysis.{k} must be a number, "
                                  f"got {v!r}")
            if not math.isfinite(float(v)):
                raise ConfigError(
                    f"llm_performance_analysis.{k} must be finite, got {v!r}. A NaN "
                    f"threshold compares false against everything and would silently never "
                    f"fire.")
            if float(v) < 0:
                raise ConfigError(f"llm_performance_analysis.{k} must be >= 0, got {v!r}")
            if k in _INT_KEYS:
                if float(v) != int(v):
                    raise ConfigError(f"{k} must be a whole number, got {v!r}")
                out[k] = int(v)
            else:
                out[k] = float(v)

    if out["allow_network"]:
        raise ConfigError(
            "llm_performance_analysis.allow_network may not be true. The runtime is "
            "local-only by contract: a model that can reach the network can be given "
            "instructions the evidence boundary never sees.")
    if not out["local_only"]:
        raise ConfigError(
            "llm_performance_analysis.local_only may not be false. Resolving the model "
            "against a remote hub would make the running weights unverifiable against the "
            "digest recorded in the evaluation artefacts.")
    if out["temperature"] is not None and out["temperature"] > 0 and out["seed"] is None:
        raise ConfigError(
            "a non-zero temperature was supplied without a seed. Sampling without a seed "
            "makes the run irreproducible, and determinism of the validated result is a "
            "requirement of this layer, not a convenience.")

    if not out["enabled"]:
        return out

    # ---- everything below applies only to an enabled layer
    nulls = [k for k in _GENERATION_SET if out[k] is None]
    if nulls:
        raise ConfigError(
            f"llm_performance_analysis.enabled is true but {nulls} are null. Those values "
            f"are NOT CALIBRATED: no grounding evaluation has selected them, and a default "
            f"chosen here would decide how the model behaves without anyone having measured "
            f"the consequence. This is why `enabled: true` is not a one-line change.")
    if out["timeout_seconds"] is None:
        raise ConfigError(
            "llm_performance_analysis.enabled is true but timeout_seconds is null. A "
            "generation with no deadline can stall the caller indefinitely, and the "
            "analytics pipeline must continue when this layer fails.")
    for k in _POSITIVE:
        if out[k] <= 0:
            raise ConfigError(f"{k} must be positive")
    if out["temperature"] is not None and out["temperature"] > 2.0:
        raise ConfigError("temperature above 2.0 is refused: output becomes unparseable "
                          "long before it becomes useful")
    if out["top_p"] is not None and out["top_p"] > 1.0:
        raise ConfigError("top_p must be <= 1.0")
    return out


def generation_config(resolved: Dict[str, Any]) -> Dict[str, Any]:
    """The subset handed to the model runtime, and nothing else."""
    return {k: resolved[k] for k in ("max_new_tokens", "temperature", "top_p",
                                     "repetition_penalty", "seed", "timeout_seconds")}
