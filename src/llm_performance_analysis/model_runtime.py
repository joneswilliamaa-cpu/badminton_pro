"""
The model runtime. Local-only, network-disabled, tool-less, and fail-closed.

WHAT THIS DELIBERATELY CANNOT DO
    No download. No network. No tool calling. No filesystem browsing. No shell. It resolves
    ONE declared model from a local cache and generates text from a string. If the model is
    not on this machine it reports MODEL_ABSENT and the caller degrades - it does not fetch
    one, and it does not substitute a different model that happens to be present.

    That last point is not hypothetical here. This machine has `Qwen3-VL-8B-Instruct`
    cached. It is a different model of a different size and modality, and running it while
    the artefacts say `Qwen2.5-1.5B` would make every recorded digest a lie. So the resolver
    matches the DECLARED name and refuses anything else.

WHY THE STUB EXISTS AND WHY IT IS SAFE
    `StubGenerator` returns a fixed, caller-supplied string. It exists so the grounding,
    numeric, claim and injection validators - which are the whole safety value of this layer
    and are entirely model-independent - can be exercised and measured without weights. It
    is constructible only in Python, is never reachable from configuration, and every
    artefact it touches is stamped `GENERATOR: STUB`, so a stub result can never be read as
    a measurement of the model.
"""
from __future__ import annotations

import hashlib
import os
import time
from typing import Any, Dict, Optional, Tuple

from .schema import LLMAnalysisError

GENERATOR_MODEL = "MODEL"
GENERATOR_STUB = "STUB"
GENERATOR_ABSENT = "ABSENT"


class ModelUnavailable(RuntimeError):
    """The declared model cannot be run here. Always degraded, never retried in a loop."""


def _hub_dir_for(model_name: str) -> Optional[str]:
    """
    Where a locally cached copy of the DECLARED model would live.

    Reads only the HuggingFace cache location, which is a directory listing rather than a
    network call. Returns None when nothing matches - never a near-match.
    """
    roots = []
    env = os.environ.get("HF_HOME") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if env:
        roots.append(os.path.join(env, "hub") if not env.rstrip("/\\").endswith("hub")
                     else env)
    roots.append(os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub"))
    short = model_name.split("/")[-1]
    for root in roots:
        if not os.path.isdir(root):
            continue
        for entry in sorted(os.listdir(root)):
            if not entry.startswith("models--"):
                continue
            # `models--Qwen--Qwen2.5-1.5B` -> `Qwen2.5-1.5B`
            if entry.split("--")[-1].lower() != short.lower():
                continue
            snaps = os.path.join(root, entry, "snapshots")
            if not os.path.isdir(snaps):
                continue
            for snap in sorted(os.listdir(snaps)):
                p = os.path.join(snaps, snap)
                if os.path.isdir(p):
                    return p
    return None


def probe_model(model_name: str, model_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Is the DECLARED model runnable here, without touching the network?

    Returns a structured report either way. `present: False` is an ordinary measured
    outcome, not an error - the layer is required to degrade rather than acquire.
    """
    path = model_path or _hub_dir_for(model_name)
    report: Dict[str, Any] = {
        "declared_model": model_name,
        "resolved_path_kind": ("EXPLICIT" if model_path else
                               ("LOCAL_CACHE" if path else "NOT_FOUND")),
        # A DIRECTORY IS NOT A MODEL. An earlier version treated any existing cache
        # directory as present, so a cache holding config.json and a tokenizer but no
        # weights reported present:True and failed only at generation time. That is
        # fail-open in the one place this layer must fail closed. Presence now requires
        # loadable weights, verified below.
        "present": False,
        "network_used": False,
        "substitute_considered": False,
        "weight_digest": None,
        "config_digest": None,
        "files": [],
    }
    report["directory_present"] = bool(path and os.path.isdir(path))
    if not report["directory_present"]:
        report["reason"] = (
            f"{model_name} is not present in the local model cache and this runtime never "
            f"downloads. Generation is UNAVAILABLE; every model-dependent metric is "
            f"NOT_MEASURED.")
        return report
    try:
        names = sorted(os.listdir(path))
    except OSError as exc:                                              # noqa: BLE001
        report["present"] = False
        report["reason"] = f"model directory unreadable: {type(exc).__name__}"
        return report
    report["files"] = [n for n in names if not n.startswith(".")][:32]
    weights = [n for n in names if n.endswith((".safetensors", ".bin", ".pt", ".gguf"))]
    tokenizers = [n for n in names if n.startswith("tokenizer") or n == "vocab.json"]
    report["weight_files"] = weights
    report["has_weights"] = bool(weights)
    report["has_tokenizer"] = bool(tokenizers)
    report["has_config"] = os.path.isfile(os.path.join(path, "config.json"))
    report["present"] = bool(weights and tokenizers and report["has_config"])
    if not report["present"]:
        missing = [k for k, v in (("weights", weights), ("tokenizer", tokenizers),
                                  ("config.json", report["has_config"])) if not v]
        report["reason"] = (
            f"{model_name} has a cache directory but is not runnable: missing "
            f"{', '.join(missing)}. Generation is UNAVAILABLE and every model-dependent "
            f"metric is NOT_MEASURED. A directory is not a model.")
    h = hashlib.sha256()
    for n in names:
        f = os.path.join(path, n)
        if not os.path.isfile(f):
            continue
        st = os.stat(f)
        # Size and name rather than content: a multi-gigabyte content hash on every load
        # would cost more than the load. Labelled as an identity digest, like the video one.
        h.update(f"{n}|{st.st_size}".encode("utf-8"))
    report["weight_digest"] = h.hexdigest()[:16]
    report["weight_digest_kind"] = "IDENTITY_DIGEST_NOT_CONTENT_HASH"
    cfg = os.path.join(path, "config.json")
    if os.path.isfile(cfg):
        with open(cfg, "rb") as fh:
            report["config_digest"] = hashlib.sha256(fh.read()).hexdigest()[:16]
    return report


class LocalQwenRuntime:
    """
    The real runtime. Constructed lazily and never at import time.

    FAIL-CLOSED BY CONSTRUCTION. `load()` raises `ModelUnavailable` when the declared model
    is absent, and the caller turns that into a structured ANALYSIS_UNAVAILABLE response.
    There is no retry loop: a model that is not on disk will not appear on the second try,
    and a timeout that fired once will fire again.
    """

    generator_kind = GENERATOR_MODEL

    def __init__(self, resolved_config: Dict[str, Any]):
        self.cfg = dict(resolved_config)
        if self.cfg.get("allow_network"):
            raise LLMAnalysisError("allow_network must be false at the runtime boundary")
        self._model = None
        self._tok = None
        self.probe = probe_model(self.cfg["model_name"], self.cfg.get("model_path"))
        self.load_seconds: Optional[float] = None

    # ---------------------------------------------------------------- load
    def load(self):
        """Load the declared model from the local cache. Never downloads."""
        if not self.probe["present"]:
            raise ModelUnavailable(self.probe.get("reason", "model absent"))
        if self._model is not None:
            return
        # OFFLINE IS SET BEFORE THE IMPORT, not after: transformers reads these at import.
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        t0 = time.perf_counter()
        try:
            from transformers import AutoModelForCausalLM, AutoTokenizer
            path = self.cfg.get("model_path") or _hub_dir_for(self.cfg["model_name"])
            self._tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
            self._model = AutoModelForCausalLM.from_pretrained(path,
                                                               local_files_only=True)
            self._model.eval()
        except Exception as exc:                                        # noqa: BLE001
            raise ModelUnavailable(f"MODEL_LOAD_FAILURE: {type(exc).__name__}: {exc}") \
                from None
        self.load_seconds = time.perf_counter() - t0

    # ---------------------------------------------------------------- generate
    def generate(self, prompt: str) -> Tuple[str, Dict[str, Any]]:
        """
        One generation. Returns `(text, telemetry)`.

        Every generation parameter comes from the resolved configuration and every one of
        them ships null, so an enabled layer has had them supplied deliberately. Nothing is
        defaulted here.
        """
        self.load()
        import torch
        gen = {k: self.cfg[k] for k in ("max_new_tokens", "temperature", "top_p",
                                        "repetition_penalty")}
        if any(v is None for v in gen.values()):
            raise ModelUnavailable(
                "generation parameters are null; refusing to invent them at call time")
        seed = self.cfg.get("seed")
        if seed is not None:
            torch.manual_seed(int(seed))
        t0 = time.perf_counter()
        enc = self._tok(prompt, return_tensors="pt")
        with torch.no_grad():
            out = self._model.generate(
                **enc,
                max_new_tokens=int(gen["max_new_tokens"]),
                do_sample=bool(gen["temperature"]),
                temperature=float(gen["temperature"]) or None,
                top_p=float(gen["top_p"]),
                repetition_penalty=float(gen["repetition_penalty"]),
                pad_token_id=self._tok.eos_token_id)
        text = self._tok.decode(out[0][enc["input_ids"].shape[1]:],
                                skip_special_tokens=True)
        dt = time.perf_counter() - t0
        return text, {"generator": self.generator_kind,
                      "latency_seconds": round(dt, 4),
                      "tokens_input": int(enc["input_ids"].shape[1]),
                      "tokens_output": int(out.shape[1] - enc["input_ids"].shape[1]),
                      "model_digest": self.probe.get("weight_digest")}


class StubGenerator:
    """
    A TEST DOUBLE. Returns exactly what it was constructed with.

    NOT REACHABLE FROM CONFIGURATION. It exists so the validator stack can be exercised
    against known-good and known-bad candidate outputs, which is the only way to measure
    whether a hallucination would actually be caught. Every artefact it produces is stamped
    `generator: STUB`, and the report says plainly that a stub result measures this code and
    says nothing about the model.
    """

    generator_kind = GENERATOR_STUB

    def __init__(self, canned: str, latency_seconds: float = 0.0,
                 raise_timeout: bool = False):
        self.canned = canned
        self.latency = float(latency_seconds)
        self.raise_timeout = bool(raise_timeout)
        self.calls = 0

    def load(self):
        return None

    def generate(self, prompt: str) -> Tuple[str, Dict[str, Any]]:
        self.calls += 1
        if self.raise_timeout:
            raise TimeoutError("MODEL_TIMEOUT (injected)")
        return self.canned, {"generator": self.generator_kind,
                             "latency_seconds": self.latency,
                             "tokens_input": len(prompt.split()),
                             "tokens_output": len(self.canned.split()),
                             "model_digest": "STUB"}


class AbsentGenerator:
    """The generator used when the declared model is not on this machine."""

    generator_kind = GENERATOR_ABSENT

    def __init__(self, reason: str):
        self.reason = reason

    def load(self):
        raise ModelUnavailable(self.reason)

    def generate(self, prompt: str):
        raise ModelUnavailable(self.reason)


def build_runtime(resolved_config: Dict[str, Any]):
    """Pick a runtime WITHOUT ever substituting a different model."""
    probe = probe_model(resolved_config["model_name"], resolved_config.get("model_path"))
    if not probe["present"]:
        return AbsentGenerator(probe.get("reason", "model absent")), probe
    return LocalQwenRuntime(resolved_config), probe
