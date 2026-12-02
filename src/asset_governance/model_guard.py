"""
Runtime model guard: enforces the packaging policy at the moment a model file is opened, without
editing any loader (several loaders are hash-pinned by frozen manifests). Standard library only.

Installed by packaging/runtime_guard/sitecustomize.py, which Python imports automatically in
every process whose PYTHONPATH includes that folder (the Docker image sets it). It does nothing in
`development`. In `evaluation` and `commercial_production` it:

  1. refuses, BEFORE access, any open() of a model-weight file (by extension, any mode, read or
     write) unless the file's sha256 belongs to a registry model permitted in this mode
     (commercial_production: PACKAGE_APPROVED with both approval records). A write is always
     refused: nothing may download weights into the container.
  2. refuses any open() under a model cache folder (Hugging Face, torch hub, EasyOCR, Ollama),
     which stops `from_pretrained` before it reaches weights loaded natively by safetensors.
  3. wraps safetensors' native loaders, which do not raise the Python open audit event.
  4. refuses connections to the local Ollama port (11434): an out-of-process model cannot be
     verified by hash, so it is refused until the registry approves it.
  5. sets HF_HUB_OFFLINE / TRANSFORMERS_OFFLINE so nothing is fetched.

Refusals raise PermissionError("MODEL_PACKAGING_REFUSED ...") - loaders already turn an exception
into an explicit unavailable state - and are logged as JSON lines with a path hash, never a name.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time

WEIGHT_EXT = (".pt", ".pth", ".ckpt", ".bin", ".safetensors", ".onnx", ".joblib", ".pkl", ".pickle",
              ".gguf", ".h5", ".engine", ".tflite", ".msgpack", ".pb", ".mlmodel", ".ts")
OLLAMA_PORT = 11434
_STATE = {"installed": False, "mode": None, "allowed": set(), "log": None, "refusals": 0}
_TL = threading.local()      # per-thread re-entrancy flag: hashing a file opens it too


def cache_roots() -> list:
    home = os.path.expanduser("~")
    roots = [os.environ.get("HF_HOME") or os.path.join(home, ".cache", "huggingface"),
             os.environ.get("TORCH_HOME") or os.path.join(home, ".cache", "torch"),
             os.path.join(home, ".EasyOCR"), os.path.join(home, ".ollama")]
    return [os.path.normcase(os.path.abspath(r)) for r in roots if r]


def _norm(path) -> str:
    try:
        return os.path.normcase(os.path.abspath(os.fsdecode(path)))
    except Exception:                                                     # noqa: BLE001
        return ""


def _log(event: dict) -> None:
    path = _STATE["log"]
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:      # .jsonl: not a weight extension
            fh.write(json.dumps(event, sort_keys=True) + "\n")
    except OSError:
        pass


def _refuse(kind: str, target: str, why: str):
    _STATE["refusals"] += 1
    _log({"event": "MODEL_PACKAGING_REFUSED", "kind": kind, "why": why, "mode": _STATE["mode"],
          "target_sha256": hashlib.sha256(target.encode("utf-8", "replace")).hexdigest(),
          "ext": os.path.splitext(target)[1].lower(), "pid": os.getpid(), "time": time.time()})
    raise PermissionError("MODEL_PACKAGING_REFUSED (%s, mode %s): %s" % (kind, _STATE["mode"], why))


def _file_sha(path: str) -> str:
    h = hashlib.sha256()
    with _io_open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


import io as _io                                                          # noqa: E402
_io_open = _io.open


def check_path(path, writing: bool = False) -> None:
    """Raise PermissionError when the policy forbids opening this path in the installed mode."""
    if not _STATE["installed"] or getattr(_TL, "busy", False):
        return
    p = _norm(path)
    if not p:
        return
    is_weight = p.endswith(WEIGHT_EXT)
    in_cache = any(p == r or p.startswith(r.rstrip(os.sep) + os.sep) for r in cache_roots())
    if not (is_weight or in_cache):
        return
    if writing:
        _refuse("open-write", p, "writing model files is never allowed in this mode")
    if in_cache and not is_weight:
        _refuse("model-cache", p, "model cache folders are closed in this mode")
    if not os.path.isfile(p):
        return                                   # the loader reports the missing file itself
    _TL.busy = True
    try:
        sha = _file_sha(p)
    finally:
        _TL.busy = False
    if sha not in _STATE["allowed"]:
        _refuse("open", p, "this file's sha256 is not a model permitted in %s" % _STATE["mode"])


def _hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        mode = args[1] if len(args) > 1 else "r"
        flags = args[2] if len(args) > 2 else 0
        writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
            (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
        check_path(args[0], writing=bool(writing))
    elif event == "socket.connect" and len(args) > 1:
        addr = args[1]
        if isinstance(addr, tuple) and len(addr) >= 2 and addr[1] == OLLAMA_PORT:
            _refuse("socket.connect", "ollama:%s" % OLLAMA_PORT,
                    "out-of-process models cannot be verified by hash")


def _wrap_safetensors(mod) -> None:
    for name in ("safe_open", "load_file"):
        orig = getattr(mod, name, None)
        if orig is None or getattr(orig, "_model_guard", False):
            continue

        def wrapped(filename, *a, __orig=orig, **k):
            check_path(filename)
            return __orig(filename, *a, **k)
        wrapped._model_guard = True
        setattr(mod, name, wrapped)


class _PostImport:
    """Wraps safetensors' native loaders as soon as they are imported."""
    TARGETS = ("safetensors", "safetensors.torch")

    def find_spec(self, name, path, target=None):
        if name not in self.TARGETS:
            return None
        import importlib.util
        sys.meta_path.remove(self)
        try:
            spec = importlib.util.find_spec(name)
        finally:
            sys.meta_path.insert(0, self)
        if spec is None or spec.loader is None:
            return spec
        loader = spec.loader
        exec_module = loader.exec_module

        def patched(module, __exec=exec_module):
            __exec(module)
            _wrap_safetensors(module)
        try:
            loader.exec_module = patched
        except (AttributeError, TypeError):
            pass
        return spec


def install(mode: str, registry_path: str, log_path=None) -> dict:
    """Install the guard for `mode` (no-op in development). Idempotent."""
    if _STATE["installed"] or mode == "development":
        return status()
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from src.asset_governance import model_policy as MP
    policy = MP.ModelPackagingPolicy(registry_path=registry_path, mode=mode)
    allowed = set()
    for mid in policy.model_ids():
        try:
            policy.assert_packaging_allowed(mid, mode)
        except MP.PolicyError:
            continue
        ck = policy.registry_model(mid).get("checkpoint") or {}
        for h in [ck.get("sha256")] + [f.get("sha256") for f in (ck.get("files") or {}).values()
                                       if isinstance(f, dict)]:
            if isinstance(h, str) and MP.SHA_RX.match(h):
                allowed.add(h)
    _STATE.update(installed=True, mode=mode, allowed=allowed, log=log_path)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    sys.addaudithook(_hook)
    sys.meta_path.insert(0, _PostImport())
    for name in _PostImport.TARGETS:
        if name in sys.modules:
            _wrap_safetensors(sys.modules[name])
    avail = policy.runtime_availability(mode)
    _log({"event": "MODEL_GUARD_ACTIVE", "mode": mode, "approved_hashes": len(allowed),
          "summary": avail["summary"], "pid": os.getpid(), "time": time.time()})
    _STATE["summary"] = avail["summary"]
    return status()


def status() -> dict:
    return {"installed": _STATE["installed"], "mode": _STATE["mode"],
            "approved_hashes": len(_STATE["allowed"]), "refusals": _STATE["refusals"],
            "summary": _STATE.get("summary")}
