"""
The ONLY door between this layer and the analytics artefacts.

WHY A STORE OBJECT AND NOT A FILE READ
    The model must not be able to reach the filesystem, and neither must the code path that
    builds its context. `AnalyticsStore` is constructed from already-loaded records by the
    caller; it exposes lookup by player id and nothing else. There is no `open()`, no glob,
    no path handling and no way to ask it for "everything".

WHAT IT REFUSES
    A player id from another video. Analytics identity is clip-local, so pooling two videos
    would attribute one person's movement to another - the same refusal the analytics layers
    make, restated here because this is where a user-supplied name arrives.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .schema import (LLMAnalysisError, MEASURED, NOT_VALIDATED, UNAVAILABLE,
                     CONTACT_UNAVAILABLE, digest, evidence_cell)


class AnalyticsScopeError(LLMAnalysisError):
    """A query that would cross a video boundary."""


class AnalyticsStore:
    """
    Read-only access to ONE video's analytics.

    It holds references to records the caller already produced. It never writes to them, and
    `player()` returns a deep-copied view so a downstream mistake cannot mutate the
    pipeline's output through this object.
    """

    def __init__(self, video_id: str,
                 player_records: Optional[Sequence[Dict[str, Any]]] = None,
                 match_record: Optional[Dict[str, Any]] = None,
                 pipeline_version: str = "unknown",
                 config_digest_value: str = "unknown",
                 upstream_enabled: Optional[Dict[str, bool]] = None):
        self.video_id = str(video_id)
        self._players: Dict[str, Dict[str, Any]] = {}
        for rec in (player_records or []):
            if not isinstance(rec, dict):
                continue
            pid = rec.get("analytics_player_id")
            clip = (rec.get("identity") or {}).get("source_clip")
            if pid is None:
                continue
            if clip is not None and str(clip) != self.video_id:
                raise AnalyticsScopeError(
                    f"player record for clip {clip!r} was given to a store scoped to "
                    f"{self.video_id!r}. Analytics identity is local to one video.")
            self._players[pid] = rec
        self._match = match_record
        self.pipeline_version = pipeline_version
        self.config_digest_value = config_digest_value
        self.upstream_enabled = dict(upstream_enabled or {})

    # ---------------------------------------------------------------- lookup
    @property
    def player_ids(self) -> List[str]:
        return sorted(self._players)

    def player(self, player_id: str) -> Optional[Dict[str, Any]]:
        rec = self._players.get(player_id)
        if rec is None:
            return None
        import copy
        return copy.deepcopy(rec)

    def match_record(self) -> Optional[Dict[str, Any]]:
        import copy
        return copy.deepcopy(self._match) if self._match is not None else None

    def has_analytics(self) -> bool:
        return bool(self._players) or self._match is not None

    # ---------------------------------------------------------------- status
    def evidence_status(self) -> Dict[str, str]:
        """
        The family-level status the bundle carries, derived from what is actually present.

        These are the statuses the model is told about the WORLD, as distinct from the
        per-cell statuses. They are derived, never asserted: `court_metrics` is UNAVAILABLE
        because no court cell measured, not because someone wrote that down.
        """
        movement = UNAVAILABLE
        court = UNAVAILABLE
        tracking = UNAVAILABLE
        for rec in self._players.values():
            obs = (rec.get("observation") or {}).get("frames_observed") or {}
            if obs.get("status") == MEASURED:
                tracking = MEASURED
            mv = (rec.get("movement") or {}).get("cumulative_pixel_distance") or {}
            if mv.get("status") == MEASURED:
                movement = MEASURED
            ct = (rec.get("movement") or {}).get("cumulative_court_distance_m") or {}
            if ct.get("status") == MEASURED:
                court = MEASURED
        return {
            "tracking": tracking,
            "movement": movement,
            "court_metrics": court,
            "contact_metrics": CONTACT_UNAVAILABLE,
            "shot_metrics": NOT_VALIDATED,
            "rally_metrics": NOT_VALIDATED,
            "match_outcome": UNAVAILABLE,
        }

    def provenance(self) -> Dict[str, Any]:
        """
        What produced this evidence. NO PATHS: the bundle is shown to the model verbatim.
        """
        return {
            "pipeline_version": self.pipeline_version,
            "config_digest": self.config_digest_value,
            "source_video_id": self.video_id,
            "analytics_artifact_digest": digest(
                {"players": sorted(self._players),
                 "match": (self._match or {}).get("analysis_id")}),
            "upstream_enabled": dict(self.upstream_enabled),
            "analytics_validation_status": "NOT_VALIDATED",
            "analytics_validation_note":
                "the underlying badminton analytics have not been validated against ground "
                "truth. This layer's job is to describe them faithfully, which is a "
                "different question from whether they are correct.",
        }

    # ---------------------------------------------------------------- catalogue
    def metric_catalogue(self) -> List[dict]:
        """
        What this analysis CAN answer, as citable cells.

        Used by AVAILABLE_METRICS and DATA_LIMITATIONS so that "what do you have" is
        answered from the same evidence path as everything else, rather than from prose the
        model composes freely.
        """
        cells: List[dict] = []
        families = [
            ("catalogue_tracking", "player visibility, frame counts, track continuity"),
            ("catalogue_movement_pixels",
             "cumulative pixel distance and pixel speed of a tracker-derived anchor"),
            ("catalogue_movement_court",
             "court-metre distance and speed, only where a homography validated"),
            ("catalogue_pose_availability",
             "how often a pose was produced, not how good the technique was"),
        ]
        status = self.evidence_status()
        avail = {"catalogue_tracking": status["tracking"],
                 "catalogue_movement_pixels": status["movement"],
                 "catalogue_movement_court": status["court_metrics"],
                 "catalogue_pose_availability": UNAVAILABLE}
        for name, desc in families:
            st = avail.get(name, UNAVAILABLE)
            cells.append(evidence_cell(
                name, desc if st == MEASURED else None, "none",
                st if st == MEASURED else UNAVAILABLE,
                source="metric_catalogue",
                note=desc if st != MEASURED else ""))
        return cells


def store_from_manifest(video_id: str, manifest: Dict[str, Any],
                        pipeline_version: str = "unknown",
                        config_digest_value: str = "unknown") -> AnalyticsStore:
    """
    Build a store from a pipeline manifest, WITHOUT touching the filesystem.

    The manifest is handed in by the caller. This function selects the two analytics blocks
    and nothing else, which is the same minimality rule the evidence bundle follows.
    """
    ppa = (manifest.get("player_performance_analytics") or {})
    ma = (manifest.get("match_analytics") or {})
    players = [r for r in (ppa.get("records") or []) if isinstance(r, dict)
               and "movement" in r]
    match = ma.get("record") if isinstance(ma.get("record"), dict) else None
    upstream = {
        "player_performance_analytics": bool(players),
        "match_analytics": match is not None,
        "rally_segmentation": bool((ma.get("record") or {}).get("rally_summary", {})
                                   .get("rally_candidate_count", {})
                                   .get("measurement_status") == MEASURED),
    }
    return AnalyticsStore(video_id, players, match, pipeline_version,
                          config_digest_value, upstream)
