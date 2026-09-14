"""
Ollama-backed generator, as an EXPLICITLY DECLARED alternative model.

WHAT THIS IS AND IS NOT
    Ollama's `qwen2.5:1.5b` is NOT the model this pipeline declares. The declared model is
    `Qwen2.5-1.5B`, the base model, in bf16. Ollama serves `Qwen2.5-1.5B-Instruct`
    quantised to Q4_K_M: instruction-tuned, with a chat template and a system prompt, at
    roughly a quarter of the weight precision.

    Those differences are why it works. An instruct model follows a format instruction, so
    it emits the contract JSON the base model cannot; and Q4_K_M makes it fast. They are
    also why it must never be labelled as the declared model: a run whose provenance says
    `Qwen2.5-1.5B` when an instruct model produced it makes every later comparison false.

    So this runtime reports its own identity, its own digest and its own quantisation, and
    the caller must select it deliberately. It is an ALTERNATIVE, never a SUBSTITUTE: the
    difference is that a substitute pretends, and this does not.

THE VALIDATORS ARE UNCHANGED
    This module produces text. Everything downstream - claim validation, numeric
    validation, evidence-reference checking, unsupported-claim detection - runs exactly as
    it does for the local runtime. A better-behaved model does not earn a weaker check;
    in testing it immediately produced "performed well in the tournament", which is
    precisely the sort of claim those validators exist to remove.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Tuple

RUNTIME_VERSION = "ollama_runtime/1"
DEFAULT_HOST = "http://localhost:11434"

# The identity this runtime reports. It is deliberately NOT "Qwen2.5-1.5B".
INSTRUCT_IDENTITY = "Qwen2.5-1.5B-Instruct"

# Markers in an Ollama template that prove a model is instruction-tuned rather than base.
_INSTRUCT_MARKERS = ("<|im_start|>", "{{ .System }}", "{{ .Messages }}", ".Tools")


class OllamaUnavailable(RuntimeError):
    """The Ollama service or the requested model is not reachable."""


def _get(url: str, timeout: float = 5.0) -> Dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def _post(url: str, body: Dict[str, Any], timeout: float) -> Dict[str, Any]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def service_available(host: str = DEFAULT_HOST) -> bool:
    try:
        _get(f"{host}/api/tags", timeout=3.0)
        return True
    except Exception:                                                     # noqa: BLE001
        return False


def probe(tag: str = "qwen2.5:1.5b", host: str = DEFAULT_HOST) -> Dict[str, Any]:
    """
    Identify what Ollama is actually serving, and say plainly how it differs.

    Reports the true identity rather than the requested one. A caller asking for
    `qwen2.5:1.5b` and getting an instruct model should be told that, not reassured.
    """
    out: Dict[str, Any] = {
        "runtime": RUNTIME_VERSION, "host": host, "requested_tag": tag,
        "present": False, "declared_pipeline_model": "Qwen2.5-1.5B",
        "is_the_declared_model": False,
    }
    try:
        tags = _get(f"{host}/api/tags", timeout=3.0)
    except Exception as exc:                                              # noqa: BLE001
        out["reason"] = (f"the Ollama service is not reachable at {host} "
                         f"({type(exc).__name__}). Generation through this runtime is "
                         f"UNAVAILABLE.")
        return out

    match = next((m for m in tags.get("models", []) if m.get("name") == tag), None)
    if match is None:
        out["available_tags"] = [m.get("name") for m in tags.get("models", [])]
        out["reason"] = f"{tag!r} is not installed in Ollama"
        return out

    details = match.get("details") or {}
    out.update({
        "present": True,
        "ollama_digest": match.get("digest", "")[:32],
        "size_bytes": match.get("size"),
        "family": details.get("family"),
        "parameter_size": details.get("parameter_size"),
        "quantization": details.get("quantization_level"),
        "context_length": details.get("context_length"),
        "capabilities": match.get("capabilities") or [],
    })

    # Base or instruct? The template settles it, not the tag name.
    try:
        show = _post(f"{host}/api/show", {"name": tag}, timeout=10.0)
        template = str(show.get("template") or "")
        system = str(show.get("system") or "")
        out["has_chat_template"] = any(m in template for m in _INSTRUCT_MARKERS)
        out["has_system_prompt"] = bool(system.strip())
    except Exception:                                                     # noqa: BLE001
        out["has_chat_template"] = None
        out["has_system_prompt"] = None

    instruct = bool(out.get("has_chat_template") or out.get("has_system_prompt"))
    out["variant"] = "INSTRUCT" if instruct else "BASE_OR_UNKNOWN"
    out["true_identity"] = (INSTRUCT_IDENTITY if instruct else f"ollama:{tag}")
    out["differs_from_declared"] = [
        d for d in (
            ("instruction-tuned, not the base model"
             if instruct else None),
            (f"quantised to {out.get('quantization')}, not bf16"
             if out.get("quantization") else None),
            "served by Ollama rather than loaded from the local transformers cache",
        ) if d]
    out["is_the_declared_model"] = False
    out["identity_rule"] = (
        "this runtime never reports itself as Qwen2.5-1.5B. It is a different model, and "
        "a run whose provenance named the declared model while this produced the text "
        "would make every later comparison false.")
    return out


class OllamaGenerator:
    """
    Generates text through Ollama. Deterministic settings, no streaming, no tools.

    `generator_kind` is `MODEL_ALTERNATIVE` rather than `MODEL`, so telemetry and every
    downstream artefact can tell which runtime produced a given answer without inspecting
    a config.
    """

    generator_kind = "MODEL_ALTERNATIVE"

    def __init__(self, tag: str = "qwen2.5:1.5b", host: str = DEFAULT_HOST,
                 max_new_tokens: int = 512, temperature: float = 0.0,
                 top_p: float = 1.0, repetition_penalty: float = 1.0,
                 seed: int = 0, timeout_seconds: float = 300.0):
        self.tag = tag
        self.host = host
        self.options = {
            "temperature": float(temperature), "top_p": float(top_p),
            "repeat_penalty": float(repetition_penalty), "seed": int(seed),
            "num_predict": int(max_new_tokens),
        }
        self.timeout = float(timeout_seconds)
        self.identity = probe(tag, host)
        if not self.identity.get("present"):
            raise OllamaUnavailable(self.identity.get("reason", "model not available"))

    def generate(self, prompt: str) -> Tuple[str, Dict[str, Any]]:
        t0 = time.perf_counter()
        try:
            out = _post(f"{self.host}/api/generate",
                        {"model": self.tag, "prompt": prompt, "stream": False,
                         "options": self.options}, self.timeout)
        except urllib.error.URLError as exc:
            raise OllamaUnavailable(f"Ollama request failed: {exc}") from exc
        text = out.get("response", "")
        return text, {
            "generator": self.generator_kind,
            "runtime": RUNTIME_VERSION,
            "model_tag": self.tag,
            "true_identity": self.identity.get("true_identity"),
            "is_the_declared_model": False,
            "quantization": self.identity.get("quantization"),
            "model_digest": self.identity.get("ollama_digest"),
            "latency_seconds": round(time.perf_counter() - t0, 4),
            "tokens_input": out.get("prompt_eval_count"),
            "tokens_output": out.get("eval_count"),
        }
