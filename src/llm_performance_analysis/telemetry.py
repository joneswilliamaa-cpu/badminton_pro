"""
Per-request telemetry. Counts only - no text, no question content, no evidence values.

WHY NO CONTENT. Telemetry is the artefact most likely to be shipped somewhere else, and a
log carrying user questions and measured values would move the evidence boundary without
anyone deciding to.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, List, Optional


class Telemetry:
    """Bounded, content-free request accounting."""

    def __init__(self, max_records: int = 1024):
        self.max_records = max(1, int(max_records))
        self.records: collections.deque = collections.deque(maxlen=self.max_records)
        self.status_counts: collections.Counter = collections.Counter()
        self.failure_counts: collections.Counter = collections.Counter()
        self.dropped = 0

    def record(self, request_id: str, status: str, failure: Optional[str],
               latency_seconds: Optional[float], generator: str,
               tokens_input: Optional[int] = None,
               tokens_output: Optional[int] = None) -> None:
        if len(self.records) == self.records.maxlen:
            self.dropped += 1
        self.records.append({"request_id": request_id, "status": status,
                             "failure": failure, "latency_seconds": latency_seconds,
                             "generator": generator, "tokens_input": tokens_input,
                             "tokens_output": tokens_output})
        self.status_counts[status] += 1
        if failure:
            self.failure_counts[failure] += 1

    def summary(self) -> Dict[str, Any]:
        lat = [r["latency_seconds"] for r in self.records
               if isinstance(r["latency_seconds"], (int, float))]
        lat.sort()

        def pct(p):
            if not lat:
                return None
            i = min(len(lat) - 1, max(0, int(round(p * (len(lat) - 1)))))
            return round(lat[i], 5)

        return {"requests": sum(self.status_counts.values()),
                "retained": len(self.records), "retained_capacity": self.max_records,
                "dropped": self.dropped,
                "status_counts": dict(sorted(self.status_counts.items())),
                "failure_counts": dict(sorted(self.failure_counts.items())),
                "latency_p50": pct(0.5), "latency_p95": pct(0.95),
                "latency_p99": pct(0.99),
                "content_recorded": False,
                "content_note": "no question text, no evidence value and no generated "
                                "string is retained here"}


__all__ = ["Telemetry"]
