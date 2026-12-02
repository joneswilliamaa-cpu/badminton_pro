"""
Benchmark records: one schema, append-only history, full reproducibility metadata.

Every benchmark result is a dict built by `new_record` and written by `save_record`:

  - `benchmark_id` is unique (name + UTC time + random suffix) and the file is created with
    exclusive mode, so a historical result can never be overwritten;
  - the record carries the git commit (and whether the tree was dirty), the model id and the
    SHA-256 of the exact checkpoint file, a hash of the configuration, the dataset id and its
    provenance status, the ground-truth version, and the hardware/software environment;
  - `result` uses the vocabulary of the brief and is checked: PASS needs measured metrics on
    eligible real data and a passing acceptance check; synthetic data can never yield PASS.

Run from the repository root.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import platform
import secrets
import subprocess
import sys
from typing import Any, Dict, Iterable, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "evaluation", "results")
HISTORY = os.path.join(RESULTS, "history")
SCHEMA_PATH = os.path.join(ROOT, "evaluation", "schemas", "benchmark_result.schema.json")
SCHEMA = "benchmark_result/1"

RESULT_LABELS = ("PASS", "PARTIAL", "FAIL", "NOT_IMPLEMENTED", "NOT_TESTED",
                 "NOT_EVALUATED_NO_ELIGIBLE_DATA", "SYNTHETIC_ONLY", "BLOCKED")
# what the numbers were measured on
DATA_KINDS = ("REAL_ELIGIBLE", "SYNTHETIC", "NONE")

_SHA_CACHE: Dict[str, tuple] = {}


# ------------------------------------------------------------------------------- hashing
def sha256_file(path: str) -> Optional[str]:
    """SHA-256 of a file's bytes, cached by (size, mtime). None if the file does not exist."""
    if not path or not os.path.isfile(path):
        return None
    st = os.stat(path)
    key = os.path.abspath(path)
    hit = _SHA_CACHE.get(key)
    if hit and hit[0] == (st.st_size, st.st_mtime_ns):
        return hit[1]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    _SHA_CACHE[key] = ((st.st_size, st.st_mtime_ns), h.hexdigest())
    return h.hexdigest()


def config_hash(obj: Any) -> str:
    """SHA-256 of the canonical JSON form of a configuration object."""
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def code_hash(paths: Iterable[str]) -> str:
    """SHA-256 over the bytes of the given source files (relative to the root), in order."""
    h = hashlib.sha256()
    for rel in paths:
        h.update(rel.replace(os.sep, "/").encode())
        p = os.path.join(ROOT, rel)
        with open(p, "rb") as f:
            h.update(f.read())
    return h.hexdigest()


# --------------------------------------------------------------------------- environment
def git_state() -> Dict[str, Any]:
    def run(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                                  timeout=60).stdout.strip()
        except Exception:                                                  # noqa: BLE001
            return ""
    head = run("rev-parse", "HEAD")
    dirty = bool(run("status", "--porcelain", "--untracked-files=no"))
    return {"commit": head or None, "tracked_files_modified": dirty,
            "note": "uncommitted changes exist; the commit alone does not reproduce the tree"
            if dirty else None}


def _cpu_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


def environment(include_torch: bool = True) -> Dict[str, Any]:
    env: Dict[str, Any] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu": _cpu_name(),
        "logical_cpus": os.cpu_count(),
    }
    try:
        import psutil
        env["ram_gb"] = round(psutil.virtual_memory().total / 2 ** 30, 1)
    except Exception:                                                      # noqa: BLE001
        env["ram_gb"] = None
    env["torch"] = env["cuda"] = env["gpu"] = env["gpu_memory_gb"] = None
    if include_torch:
        try:
            import torch
            env["torch"] = torch.__version__
            env["cuda"] = torch.version.cuda
            if torch.cuda.is_available():
                p = torch.cuda.get_device_properties(0)
                env["gpu"] = p.name
                env["gpu_memory_gb"] = round(p.total_memory / 2 ** 30, 1)
        except Exception:                                                  # noqa: BLE001
            pass
    return env


# ----------------------------------------------------------------------------- records
def new_record(benchmark: str, *, model_id: Optional[str], model_sha256: Optional[str],
               config: Any, dataset_id: Optional[str], dataset_provenance: str,
               data_kind: str, ground_truth_version: Optional[str],
               include_torch: bool = True) -> Dict[str, Any]:
    if data_kind not in DATA_KINDS:
        raise ValueError("data_kind must be one of %s" % (DATA_KINDS,))
    now = _dt.datetime.now(_dt.timezone.utc)
    return {
        "schema": SCHEMA,
        "benchmark_id": "%s-%s-%s" % (benchmark, now.strftime("%Y%m%dT%H%M%SZ"),
                                      secrets.token_hex(3)),
        "benchmark": benchmark,
        "timestamp_utc": now.isoformat(timespec="seconds"),
        "git": git_state(),
        "model_id": model_id,
        "model_sha256": model_sha256,
        "config_hash": config_hash(config),
        "config": config,
        "dataset_id": dataset_id,
        "dataset_provenance": dataset_provenance,
        "data_kind": data_kind,
        "ground_truth_version": ground_truth_version,
        "environment": environment(include_torch),
        "resolution": None,
        "frame_count": None,
        "processing_seconds": None,
        "metrics": {},
        "failure_count": 0,
        "result": None,
        "acceptance": None,
        "limitations": [],
        "evidence": [],
    }


def decide(rec: Dict[str, Any], label: str) -> Dict[str, Any]:
    """Set the result label, refusing the combinations the brief forbids."""
    if label not in RESULT_LABELS:
        raise ValueError(label)
    if label == "PASS":
        if rec["data_kind"] != "REAL_ELIGIBLE":
            raise ValueError("PASS needs eligible real data; synthetic results are SYNTHETIC_ONLY")
        acc = rec.get("acceptance") or {}
        if acc.get("verdict") != "MET":
            raise ValueError("PASS needs an acceptance verdict of MET")
        if not rec["metrics"]:
            raise ValueError("PASS needs measured metrics")
    if label == "SYNTHETIC_ONLY" and rec["data_kind"] != "SYNTHETIC":
        raise ValueError("SYNTHETIC_ONLY describes synthetic data only")
    if label == "NOT_EVALUATED_NO_ELIGIBLE_DATA" and rec["data_kind"] != "NONE":
        raise ValueError("a result measured on data is not NOT_EVALUATED")
    rec["result"] = label
    return rec


def validate(rec: Dict[str, Any]) -> None:
    import jsonschema
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        jsonschema.validate(rec, json.load(f))
    if rec["result"] not in RESULT_LABELS:
        raise ValueError("result label missing")


def save_record(rec: Dict[str, Any], history_dir: str = HISTORY) -> str:
    """Write one record to the append-only history. Never overwrites."""
    validate(rec)
    os.makedirs(history_dir, exist_ok=True)
    path = os.path.join(history_dir, rec["benchmark_id"] + ".json")
    with open(path, "x", encoding="utf-8", newline="\n") as f:      # 'x': refuse overwrite
        json.dump(rec, f, indent=1, sort_keys=False, default=_json_default)
    return path


def _json_default(o):
    try:
        import numpy as np
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
    except ImportError:
        pass
    return str(o)


def load_history(history_dir: str = HISTORY) -> List[Dict[str, Any]]:
    out = []
    if not os.path.isdir(history_dir):
        return out
    for n in sorted(os.listdir(history_dir)):
        if n.endswith(".json"):
            with open(os.path.join(history_dir, n), encoding="utf-8") as f:
                out.append(json.load(f))
    return out


def latest_by_benchmark(records: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The most recent record per (benchmark, scenario) key."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in sorted(records, key=lambda r: r["timestamp_utc"]):
        key = r["benchmark"] + ("/" + r["config"]["scenario"]
                                if isinstance(r.get("config"), dict) and r["config"].get("scenario")
                                else "")
        out[key] = r
    return out


# --------------------------------------------------------------------- registry lookups
def registry_model(model_id: str) -> Dict[str, Any]:
    with open(os.path.join(ROOT, "config", "runtime_model_registry.json"), encoding="utf-8") as f:
        reg = json.load(f)
    for m in reg["models"]:
        if m["model_id"] == model_id:
            return m
    raise KeyError(model_id)


def checkpoint_sha(model_id: str) -> Dict[str, Any]:
    """Registry hash and, for a repository checkpoint, the hash of the file on disk now."""
    m = registry_model(model_id)
    ck = m.get("checkpoint") or {}
    out = {"registry_sha256": ck.get("sha256"), "path": ck.get("path"), "disk_sha256": None,
           "matches_registry": None}
    if ck.get("location") == "REPOSITORY" and ck.get("path"):
        d = sha256_file(os.path.join(ROOT, ck["path"]))
        out["disk_sha256"] = d
        out["matches_registry"] = (d == ck.get("sha256")) if d else False
    return out


def acceptance(metric_values: Dict[str, Any], component: str) -> Dict[str, Any]:
    """Compare measured values with evaluation/config/acceptance_thresholds.yaml.

    A threshold of TARGET_PENDING_OWNER_APPROVAL can never be met. Synthetic or unmeasured
    values are reported as NOT_ASSESSED rather than compared."""
    import yaml
    with open(os.path.join(ROOT, "evaluation", "config", "acceptance_thresholds.yaml"),
              encoding="utf-8") as f:
        th = yaml.safe_load(f)
    comp = (th.get("components") or {}).get(component) or {}
    rows, pending, failed, met = [], 0, 0, 0
    for name, spec in (comp.get("metrics") or {}).items():
        target = spec.get("target")
        val = metric_values.get(name)
        if target == "TARGET_PENDING_OWNER_APPROVAL":
            status = "TARGET_PENDING_OWNER_APPROVAL"
            pending += 1
        elif val is None:
            status = "NOT_MEASURED"
            failed += 1
        else:
            op = spec.get("direction", "min")
            ok = val >= target if op == "min" else val <= target
            status = "MET" if ok else "NOT_MET"
            met += ok
            failed += (not ok)
        rows.append({"metric": name, "value": val, "target": target, "status": status})
    verdict = ("NO_CRITERIA" if not rows else
               "MET" if failed == 0 and pending == 0 else
               "TARGET_PENDING_OWNER_APPROVAL" if failed == 0 else "NOT_MET")
    return {"component": component, "verdict": verdict, "rows": rows}
