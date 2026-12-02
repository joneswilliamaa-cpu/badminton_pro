"""
Performance measurement helpers.

Percentiles are reported only when the sample can support them: p50 needs 5 samples, p95 needs
20 and p99 needs 100. Below that the value is None and `why` says so, so a p99 from twelve
samples is never printed.

`ResourceSampler` polls nvidia-smi (GPU utilisation and memory) and psutil (process CPU and
resident memory) on a background thread while a block runs.
"""
from __future__ import annotations

import subprocess
import threading
import time
from typing import Dict, List, Optional, Sequence

import numpy as np

MIN_SAMPLES = {"p50": 5, "p95": 20, "p99": 100}


def latency_summary(samples_ms: Sequence[float]) -> Dict[str, Optional[float]]:
    x = np.asarray(list(samples_ms), float)
    out: Dict[str, Optional[float]] = {"n": int(len(x)),
                                       "mean_ms": float(x.mean()) if len(x) else None}
    why = []
    for k, q in (("p50", 50), ("p95", 95), ("p99", 99)):
        if len(x) >= MIN_SAMPLES[k]:
            out[k + "_ms"] = float(np.percentile(x, q))
        else:
            out[k + "_ms"] = None
            why.append("%s needs >= %d samples" % (k, MIN_SAMPLES[k]))
    out["why_missing"] = why or None
    return out


def _nvidia_smi() -> Optional[Dict[str, float]]:
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=5)
        u, m = r.stdout.strip().splitlines()[0].split(",")
        return {"gpu_util_pct": float(u), "gpu_mem_used_mb": float(m)}
    except Exception:                                                      # noqa: BLE001
        return None


class ResourceSampler:
    def __init__(self, interval_s: float = 0.5):
        self.interval = interval_s
        self.samples: List[Dict[str, float]] = []
        self._stop = threading.Event()
        self._t: Optional[threading.Thread] = None

    def __enter__(self):
        import psutil
        self._proc = psutil.Process()
        self._proc.cpu_percent(None)
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()
        return self

    def _loop(self):
        while not self._stop.is_set():
            s = {"t": time.perf_counter(), "cpu_pct": self._proc.cpu_percent(None),
                 "rss_mb": self._proc.memory_info().rss / 2 ** 20}
            g = _nvidia_smi()
            if g:
                s.update(g)
            self.samples.append(s)
            self._stop.wait(self.interval)

    def __exit__(self, *exc):
        self._stop.set()
        if self._t:
            self._t.join(timeout=10)

    def summary(self) -> Dict[str, Optional[float]]:
        def col(k):
            v = [s[k] for s in self.samples if k in s]
            return v
        out = {"samples": len(self.samples)}
        for k in ("cpu_pct", "rss_mb", "gpu_util_pct", "gpu_mem_used_mb"):
            v = col(k)
            out[k + "_mean"] = float(np.mean(v)) if v else None
            out[k + "_peak"] = float(np.max(v)) if v else None
        out["note"] = ("cpu_pct is per process and can exceed 100 on several cores; "
                       "gpu_mem_used_mb is the whole device as nvidia-smi reports it")
        return out
