"""
The pluggable ReID provider (persistent identity, brief section 13). OFF by default.

    p = make_reid_provider("person_detector_dinov2_backbone", purpose="identity")
    p.available()            -> False unless the owner APPROVED it in its registry
    p.metadata()             -> name, version, sha256, licence, source, approval, benchmark
    p.extract_embedding(crop)-> vector or None (never raises)
    p.compare(a, b)          -> similarity in [0, 1] or None

It is a thin interface over `player_identity_v6_evidence` - the one place a model is loaded,
after its sha256 is verified against `config/player_identity_reid.yaml`. Nothing is downloaded
or bundled. The identity system works with this provider unavailable (appearance_score =
unavailable), and an embedding is only ever ONE weighted component: it never decides alone.
"""
from __future__ import annotations

import json
import os
from typing import Any, Optional

import numpy as np

from src.identity import player_identity_v6_evidence as EV

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BENCHMARK = os.path.join(ROOT, "outputs", "player_identity_benchmark", "v6_reid_benchmark.json")
# registry name -> its key in the standalone ReID benchmark
BENCHMARK_KEYS = {"person_detector_dinov2_backbone": "detector_dinov2"}


class ReIDProvider:
    """The interface. A subclass supplies `_embed`."""

    def __init__(self, inner: Any, requested: Optional[str] = None):
        self.inner = inner
        self.requested = requested

    def available(self) -> bool:
        return bool(self.inner.available())

    def metadata(self) -> dict:
        info = dict(self.inner.model_info())
        if self.requested and info.get("name") in (None, "none"):
            info["name"] = self.requested           # refused: report what was asked for
        entry = EV._entry(EV.load_registry(EV.REID_REGISTRY), "models",
                          info.get("name")) or {}
        ap = entry.get("approval") or {}
        bench = None
        key = BENCHMARK_KEYS.get(info.get("name") or "")
        if key and os.path.exists(BENCHMARK):
            try:
                with open(BENCHMARK, encoding="utf-8") as fh:
                    r = (json.load(fh).get("results") or {}).get(key)
                bench = None if r is None else {k: r.get(k) for k in (
                    "roc_auc_same_kit", "roc_auc_cross_team", "tar_at_far_1pct_same_kit",
                    "teammate_ranking_accuracy", "latency_ms_per_crop")}
            except (OSError, ValueError):
                bench = None
        return {"name": info.get("name"), "version": entry.get("version") or info.get("kind"),
                "sha256": entry.get("sha256"), "license": entry.get("license"),
                "source": entry.get("source") or entry.get("checkpoint"),
                "approval_status": ap.get("status"), "approved_by": ap.get("approved_by"),
                "approved_at": ap.get("approved_at"), "available": self.available(),
                "reason": info.get("reason"), "benchmark": bench,
                "decides_alone": False}

    def extract_embedding(self, crop) -> Optional[np.ndarray]:
        if not self.available():
            return None
        try:
            got = self.inner.extract_embedding(crop)
        except Exception:                                                 # noqa: BLE001
            return None
        if isinstance(got, dict):
            got = got.get("embedding")
        return None if got is None else np.asarray(got, float)

    def compare(self, a, b) -> Optional[float]:
        if a is None or b is None:
            return None
        try:
            return self.inner.compare(np.asarray(a, float), np.asarray(b, float))
        except Exception:                                                 # noqa: BLE001
            return None


def make_reid_provider(name: Optional[str] = None, purpose: str = "identity",
                       registry_path: str = EV.REID_REGISTRY) -> ReIDProvider:
    """`none` / missing / unapproved -> an unavailable provider with its reason. Never raises,
    never downloads."""
    if not name or name == "none":
        return ReIDProvider(EV.DisabledReIDV6())
    return ReIDProvider(EV.make_reid_v6(name, purpose, registry_path=registry_path),
                        requested=name)
