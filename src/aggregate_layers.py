"""
The torch-free half of UnifiedPerceptionPipeline: failure isolation and the aggregate
layers (rally segmentation, player performance analytics, match analytics).

These methods read finished frame records and nothing else - no model, no pixel, no CUDA.
They live here, and UnifiedPerceptionPipeline inherits them, so that a CPU-only process
(src/chunk_merge.py replaying the aggregates over a merged chunked run) executes the SAME
code as the pipeline instead of a copy that could drift. Moved verbatim from
src/unified_pipeline.py; behaviour is unchanged.

A subclass must provide: cfg, isolate, failures, watch (with .add), experimental,
rally / analytics / match (or None), and the resolved *_cfg blocks read by
_upstream_enablement.
"""
from __future__ import annotations

import time
import traceback
from collections import Counter
from typing import Dict, List

from src.schemas import perception_schema as S


class ComponentFailure:
    """Records degradation without hiding it."""

    def __init__(self):
        self.counts = Counter()
        self.first_traceback: Dict[str, str] = {}

    def record(self, component: str, exc: BaseException):
        self.counts[component] += 1
        if component not in self.first_traceback:
            self.first_traceback[component] = "".join(
                traceback.format_exception_only(type(exc), exc)).strip()

    def to_dict(self) -> dict:
        return {"failure_counts": {k: int(v) for k, v in self.counts.items()},
                "first_error_per_component": dict(self.first_traceback)}


class AggregateLayersMixin:
    def _guard(self, component: str, fn, fallback):
        """Run fn(); on failure record it, return `fallback`, and mark the status."""
        try:
            return fn(), S.STATUS_OK
        except Exception as exc:                       # noqa: BLE001
            if not self.isolate:
                raise
            self.failures.record(component, exc)
            return fallback, S.STATUS_FAILED

    def _match_record(self, ppa_records) -> dict:
        """
        The finished MATCH_ANALYTICS record, validated at the boundary.

        A record that fails validation is REPLACED by a refusal stub naming the violation,
        never dropped and never published as-is: dropping it would hide that a match summary
        was attempted, and publishing it would ship the unsafe claim the validator caught.
        """
        rec = self.match.finalize(ppa_records, self._upstream_enablement())
        try:
            return S.validate_match_analytics_record(rec)
        except S.SchemaError as exc:
            self.failures.record("match_analytics", exc)
            return {"analysis_id": rec.get("analysis_id"),
                    "status": "REFUSED_BY_SCHEMA",
                    "validation_status": "NOT_VALIDATED",
                    "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
                    "error": str(exc)}

    def _analytics_records(self) -> List[dict]:
        """
        The finished PLAYER_PERFORMANCE_RECORDs, each validated at the boundary.

        A record that fails validation is REPLACED by a refusal stub naming the violation,
        never dropped and never published as-is: dropping it would shrink the analytics set
        silently, and publishing it would ship the unsafe claim the validator just caught.
        """
        out: List[dict] = []
        for rec in self.analytics.finalize():
            try:
                out.append(S.validate_player_performance_record(rec))
            except S.SchemaError as exc:                              # noqa: PERF203
                self.failures.record("player_performance_analytics", exc)
                out.append({"analytics_player_id": rec.get("analytics_player_id"),
                            "status": "REFUSED_BY_SCHEMA",
                            "validation_status": "NOT_VALIDATED",
                            "error": str(exc)})
        return out

    def _rally_for(self, rec: dict) -> dict:
        """
        Advance the rally machine by one frame.

        FAIL-CLOSED at two levels: the segmenter converts its own exceptions into a
        structured RALLY_UNAVAILABLE record, and `_guard` catches anything that escapes. A
        failure records a diagnostic and returns an empty record; it never removes a
        detection, never modifies an upstream field and never stops the frame.

        The contact layer's enablement is passed EXPLICITLY rather than sniffed from the
        record, because an absent `contact_event` key and a disabled contact layer are the
        same shape but different facts - and only one of them may ever be read as evidence
        about contact.
        """
        from src.components import rally_segmentation as RS
        contact_enabled = bool(self.segmentation_cfg.get("enabled"))
        out, status = self._guard(
            "rally_segmentation",
            lambda: self.rally.observe(rec, contact_layer_enabled=contact_enabled,
                                       validated_contact_available=False),
            RS.empty_record())
        if status == S.STATUS_FAILED:
            out = dict(out)
            out["reason_codes"] = sorted(set(list(out["reason_codes"])
                                             + [RS.R_COMPONENT_FAILED]))
        return out

    def _upstream_enablement(self) -> Dict[str, bool]:
        """
        Which upstream layers are ENABLED, stated explicitly rather than sniffed.

        An absent `rally` key and a disabled rally layer are the same SHAPE in a record but
        different FACTS, and only one of them may ever be read as evidence that no rally
        occurred. Passing enablement explicitly is what keeps those apart downstream.
        """
        return {
            "rally_segmentation": bool(self.rally_cfg.get("enabled")),
            "player_performance_analytics": bool(self.analytics_cfg.get("enabled")),
            "contact_detection": bool(self.contact_cfg.get("enabled")),
            "contact_event_segmentation": bool(self.segmentation_cfg.get("enabled")),
            "contact_event_attribution": bool(self.event_attribution_cfg.get("enabled")),
            "player_racket_attribution": bool(self.attribution_cfg.get("enabled")),
            "shot_feature_extraction": bool(self.shot_feature_cfg.get("enabled")),
            "shot_classification": bool(self.shot_classification_cfg.get("enabled")),
        }

    def _match_for(self, rec: dict) -> dict:
        """
        Accumulate one frame of match evidence and publish the per-frame node.

        FAIL-CLOSED, with the same single exemption as the player analytics layer: a
        `MatchScopeError` propagates rather than degrading, because absorbing it would build
        one match record out of two videos.
        """
        from src.components import match_analytics as MA
        t0 = time.perf_counter()
        try:
            out = self.match.observe(rec, self._upstream_enablement())
        except MA.MatchScopeError:
            raise
        except Exception as exc:                                     # noqa: BLE001
            if not self.isolate:
                raise
            self.failures.record("match_analytics", exc)
            out = MA.empty_record()
            out["reason_codes"] = sorted(set(list(out["reason_codes"])
                                             + [MA.R_COMPONENT_FAILED]))
        self.watch.add("match_analytics", time.perf_counter() - t0)
        return out

    def _experimental_ns(self, rec: dict) -> dict:
        """
        The experimental namespace: a NEW top-level key, created only in experimental mode.

        Every downstream write below branches EXPLICITLY between this and `rec["system"]`
        rather than going through a chooser. Two existing tests assert the production write
        appears literally, after its enablement guard, and hiding it behind a helper broke
        them - correctly, because a reader of the call site could no longer see where the
        output goes either.
        """
        return rec.setdefault("experimental_analytics", {})

    def _ns(self, rec: dict) -> dict:
        """Where a downstream layer READS its upstream sibling from, in this mode."""
        if not self.experimental:
            return rec["system"]
        return self._experimental_ns(rec)

    def _analytics_for(self, rec: dict) -> dict:
        """
        Accumulate one frame of player evidence and publish the per-frame node.

        FAIL-CLOSED at two levels: the layer converts its own exceptions into a structured
        UNAVAILABLE node, and `_guard` catches anything that escapes. A failure records a
        diagnostic and returns an empty node; it never removes a player, never modifies an
        upstream field and never stops the frame.

        The one exception that is NOT degraded is a scope violation - a record from another
        video reaching a clip-scoped instance. That is a caller bug, and turning it into a
        tidy node would pool two people under one analytics id, which is the exact failure
        the identity contract exists to prevent.
        """
        from src.components import player_performance as PPA
        t0 = time.perf_counter()
        try:
            out = self.analytics.observe(rec)
        except PPA.AnalyticsScopeError:
            # NOT routed through `_guard`, on purpose. Degrading this one would let a
            # cross-video record be silently absorbed under an existing player's id, so it
            # propagates exactly as `IllegalTransition` does in the rally layer: a bug must
            # not be filed as a diagnostic.
            raise
        except Exception as exc:                                     # noqa: BLE001
            if not self.isolate:
                raise
            self.failures.record("player_performance_analytics", exc)
            out = PPA.empty_record()
            out["reason_codes"] = sorted(set(list(out["reason_codes"])
                                             + [PPA.R_COMPONENT_FAILED]))
        self.watch.add("player_performance_analytics", time.perf_counter() - t0)
        return out
