"""
Deterministic, bounded response cache.

THE KEY INCLUDES THE EVIDENCE DIGEST, WHICH IS THE WHOLE POINT
    A cache that keyed on the question alone would serve yesterday's answer about today's
    match. The key covers the normalised question, the resolved entity, the evidence digest,
    the model digest, the prompt digest and the generation-config digest - so changing ANY
    of them is a miss, and an unchanged everything is a hit.

BOUNDED, WITH EVICTIONS COUNTED
    An unbounded cache in a long-running process is a leak with a friendly name. Eviction is
    oldest-first and counted, so a workload that thrashes the cache says so instead of
    quietly growing.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, Optional

from .schema import digest


class CacheCorruption(RuntimeError):
    """A stored entry did not match its key. Treated as a miss, and counted."""


def cache_key(normalized_query: str, resolved_entity: Any, evidence_digest: str,
              model_digest: str, prompt_digest: str,
              generation_config_digest: str) -> str:
    return digest({
        "q": normalized_query,
        "entity": resolved_entity,
        "evidence": evidence_digest,
        "model": model_digest,
        "prompt": prompt_digest,
        "generation": generation_config_digest,
    }, 32)


class ResponseCache:
    """Bounded LRU-by-insertion. Deterministic: no clock, no randomness."""

    def __init__(self, max_entries: int = 256):
        self.max_entries = max(1, int(max_entries))
        self._d: "collections.OrderedDict[str, dict]" = collections.OrderedDict()
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.corruptions = 0

    def get(self, key: str) -> Optional[dict]:
        entry = self._d.get(key)
        if entry is None:
            self.misses += 1
            return None
        # INTEGRITY CHECK. A stored entry carries the key it was stored under; a mismatch
        # means the store was mutated behind our back, and the safe response is to drop it
        # and recompute rather than serve something whose provenance is now unknown.
        if entry.get("_key") != key:
            self.corruptions += 1
            self._d.pop(key, None)
            self.misses += 1
            return None
        self.hits += 1
        self._d.move_to_end(key)
        import copy
        return copy.deepcopy(entry["value"])

    def put(self, key: str, value: dict) -> None:
        import copy
        while len(self._d) >= self.max_entries:
            self._d.popitem(last=False)
            self.evictions += 1
        self._d[key] = {"_key": key, "value": copy.deepcopy(value)}

    def stats(self) -> dict:
        return {"entries": len(self._d), "capacity": self.max_entries,
                "hits": self.hits, "misses": self.misses, "evictions": self.evictions,
                "corruptions": self.corruptions,
                "bounded": len(self._d) <= self.max_entries}
