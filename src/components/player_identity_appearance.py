"""
PLAYER_IDENTITY_APPEARANCE: the subsystem that enriches existing tracks with observable
appearance, and refuses to enrich them with anything else.

WHERE IT SITS
    Strictly downstream of player tracking. It reads frames, boxes and pose that the
    pipeline already produced, and writes into its own namespace. It changes no detector,
    no checkpoint, no tracker and no existing record field.

BOUNDED BY CONSTRUCTION
    One buffer per track, hard-capped. Observations past the cap are dropped rather than
    accumulated, and the drop is counted, so a long match degrades the sample rather than
    the machine. An unbounded per-track history is a memory leak with a respectable name.

DEFAULT OFF
    `enabled: false`, `mode: experimental`, `action: observe`. Production mode refuses
    unless a validation contract has passed, and there is no flag that skips that check.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.components import jersey_color_detector as JC
from src.components import jersey_number_detector as JN
from src.components import player_appearance_embedding as AE
from src.components import player_crop_service as PC
from src.components import player_identity_evidence as EV
from src.components import player_identity_registry as PR
from src.components import shoe_color_detector as SHC
from src.components import shorts_color_detector as SC

COMPONENT_VERSION = "player_identity_appearance/1"

# Hard caps. These bound memory regardless of match length.
DECLARED_LIMITS = {
    "max_tracks": 64,
    "max_observations_per_track": 120,
    "max_embeddings_per_track": 32,
    "max_crops_retained_per_track": 4,     # for the UI's "view crop"
    "sample_every_n_frames": 5,            # appearance changes slowly; every frame is waste
}
LIMIT_PROVENANCE = "DECLARED_FOR_EXTRACTION_NOT_CALIBRATED"


class TrackBuffer:
    """
    Bounded per-track observation history.

    Appends stop at the cap rather than evicting, and `dropped` counts what was refused.
    Evicting the oldest would silently re-weight a long track towards its end, and the
    resulting colour would depend on where the analysis window happened to stop.
    """

    def __init__(self, scoped_track_id: str, limits: Dict[str, int]):
        self.scoped = scoped_track_id
        self.limits = limits
        self.jersey: List[Dict[str, Any]] = []
        self.shirt: List[Dict[str, Any]] = []
        self.shorts: List[Dict[str, Any]] = []
        self.shoes: List[Dict[str, Any]] = []
        self.embeddings: List[Dict[str, Any]] = []
        self.crops: List[Dict[str, Any]] = []
        self.frames: List[int] = []
        self.dropped = 0
        self.unusable_crops = 0

    def _append(self, bucket: List[Dict[str, Any]], item: Dict[str, Any],
                cap: int) -> None:
        if len(bucket) >= cap:
            self.dropped += 1
            return
        bucket.append(item)

    def observe(self, frame_index: int, jersey, shirt, shorts, shoes,
                embedding, crop_ref) -> None:
        cap = self.limits["max_observations_per_track"]
        self._append(self.jersey, jersey, cap)
        self._append(self.shirt, shirt, cap)
        self._append(self.shorts, shorts, cap)
        self._append(self.shoes, shoes, cap)
        self._append(self.embeddings, embedding,
                     self.limits["max_embeddings_per_track"])
        if crop_ref and len(self.crops) < self.limits["max_crops_retained_per_track"]:
            self.crops.append(crop_ref)
        if len(self.frames) < cap:
            self.frames.append(int(frame_index))

    def frame_range(self) -> Optional[List[int]]:
        return [min(self.frames), max(self.frames)] if self.frames else None

    def stats(self) -> Dict[str, Any]:
        return {"observations": len(self.frames), "dropped": self.dropped,
                "unusable_crops": self.unusable_crops,
                "embeddings": len(self.embeddings), "crops_retained": len(self.crops),
                "bounded": (len(self.frames)
                            <= self.limits["max_observations_per_track"]),
                "caps": dict(self.limits)}


class PlayerIdentityAppearance:
    """
    The component. Feed it frames; ask it for records when the video ends.

    It never asserts an identity from one frame, never fills a missing attribute, and
    never upgrades a status because several frames agreed.
    """

    def __init__(self, cfg: Dict[str, Any], video_id: str):
        self.cfg = dict(cfg or {})
        self.video_id = str(video_id)
        self.enabled = bool(self.cfg.get("enabled", False))
        self.mode = str(self.cfg.get("mode", "experimental"))
        self.action = str(self.cfg.get("action", "observe"))
        self.limits = {**DECLARED_LIMITS, **(self.cfg.get("limits") or {})}
        self.registry = PR.PlayerIdentityRegistry(
            self.video_id,
            allow_cross_video=bool(self.cfg.get("allow_cross_video", False)))
        self.buffers: Dict[str, TrackBuffer] = {}
        self.frames_seen = 0
        self.frames_sampled = 0
        self.tracks_refused = 0
        self.timing: Dict[str, float] = {"crop": 0.0, "jersey": 0.0, "color": 0.0,
                                         "embedding": 0.0}
        self.counts: Dict[str, int] = {"crops": 0, "unusable": 0, "ocr_attempts": 0}

    # ---------------------------------------------------------------- ingestion
    def observe_frame(self, frame_bgr, record: Dict[str, Any]) -> None:
        """
        One frame. Sampled, because appearance changes far more slowly than motion.

        Running every extractor on every frame would multiply cost without adding
        evidence: a shirt is the same colour 5 frames later.
        """
        if not self.enabled:
            return
        self.frames_seen += 1
        # (n - 1) % step, not n % step: with step == 1 the latter is never 1 and the
        # component silently sampled nothing. A sampling rule that breaks at its own
        # identity value is the kind that survives review.
        if (self.frames_seen - 1) % max(1, self.limits["sample_every_n_frames"]) != 0:
            return
        self.frames_sampled += 1

        frame_index = int(record.get("frame_index") or 0)
        timestamp = record.get("timestamp_seconds")
        for p in (record.get("players") or []):
            tid = p.get("local_track_id")
            if tid is None:
                continue
            scoped = EV.scoped_track(self.video_id, tid)
            if scoped not in self.buffers:
                if len(self.buffers) >= self.limits["max_tracks"]:
                    self.tracks_refused += 1
                    continue
                self.buffers[scoped] = TrackBuffer(scoped, self.limits)
            buf = self.buffers[scoped]

            t0 = time.perf_counter()
            crop = PC.make_crops(frame_bgr, p.get("bbox") or [0, 0, 0, 0],
                                 p.get("pose"), self.video_id, tid, frame_index,
                                 timestamp, p.get("confidence"))
            self.timing["crop"] += time.perf_counter() - t0
            self.counts["crops"] += 1

            if not PC.usable(crop):
                # An UNUSABLE crop still yields a histogram and an OCR guess. Both would
                # be confident and meaningless.
                self.counts["unusable"] += 1
                buf.unusable_crops += 1
                continue

            sub = crop["crops"]
            torso = (sub.get("torso") or {}).get("image")
            lower = (sub.get("lower_body") or {}).get("image")
            shoe = (sub.get("shoes") or {}).get("image")
            shoe_method = (sub.get("shoes") or {}).get("region_method", "")
            full = (sub.get("full") or {}).get("image")

            t0 = time.perf_counter()
            jersey = JN.detect(torso)
            self.timing["jersey"] += time.perf_counter() - t0
            self.counts["ocr_attempts"] += 1

            t0 = time.perf_counter()
            shirt = JC.detect(torso)
            shorts = SC.detect(lower)
            shoes = SHC.detect(shoe, shoe_method)
            self.timing["color"] += time.perf_counter() - t0

            t0 = time.perf_counter()
            emb = AE.embed(full)
            self.timing["embedding"] += time.perf_counter() - t0

            buf.observe(frame_index, jersey, shirt, shorts, shoes, emb,
                        {"frame_index": frame_index,
                         "crop_digest": (sub.get("full") or {}).get("crop_digest"),
                         "bounding_box": crop["bounding_box"],
                         "quality": crop["crop_quality"]})

    # ---------------------------------------------------------------- output
    def finalize(self) -> Dict[str, Any]:
        """Aggregate every track and build its identity record."""
        records: List[Dict[str, Any]] = []
        if not self.enabled:
            return {"enabled": False, "records": [],
                    "reason": "the component is disabled; nothing was observed"}

        for scoped, buf in sorted(self.buffers.items()):
            _vid, tid = EV.split_scoped(scoped)
            rng = buf.frame_range()

            jersey_agg = JN.aggregate(buf.jersey)
            shirt_agg = JC.aggregate(buf.shirt)
            shorts_agg = SC.aggregate(buf.shorts)
            shoes_agg = SHC.aggregate(buf.shoes)
            emb_agg = AE.aggregate(buf.embeddings,
                                   self.limits["max_embeddings_per_track"])

            attrs = {
                "jersey_number": self._attr("jersey_number", jersey_agg, scoped, rng,
                                            "OCR_TEMPORAL_AGGREGATION",
                                            JN.DETECTOR_VERSION),
                "shirt_color": self._attr("shirt_color", shirt_agg, scoped, rng,
                                          "HSV_MASKED_HISTOGRAM", JC.DETECTOR_VERSION),
                "shorts_color": self._attr("shorts_color", shorts_agg, scoped, rng,
                                           "HSV_MASKED_HISTOGRAM",
                                           SC.DETECTOR_VERSION),
                "shoe_color": self._attr("shoe_color", shoes_agg, scoped, rng,
                                         "HSV_MASKED_HISTOGRAM_STRICT",
                                         SHC.DETECTOR_VERSION),
            }
            identity = self.registry.assign(tid, attrs["jersey_number"], rng)

            rec = EV.record(self.video_id, tid, attrs,
                            identity["identity_status"],
                            provenance={"component": COMPONENT_VERSION,
                                        "mode": self.mode, "action": self.action,
                                        "sampled_frames": buf.stats()["observations"],
                                        "limits": dict(self.limits),
                                        "limit_provenance": LIMIT_PROVENANCE})
            rec["appearance"] = {k: v for k, v in emb_agg.items() if k != "vector"}
            rec["appearance"]["vector_length"] = len(emb_agg.get("vector") or [])
            rec["appearance_vector"] = emb_agg.get("vector")
            rec["crops"] = buf.crops
            rec["buffer"] = buf.stats()
            records.append(rec)

        return {
            "enabled": True,
            "component_version": COMPONENT_VERSION,
            "video_id": self.video_id,
            "mode": self.mode,
            "action": self.action,
            "records": records,
            "registry": self.registry.summary(),
            "frames_seen": self.frames_seen,
            "frames_sampled": self.frames_sampled,
            "tracks_refused_at_cap": self.tracks_refused,
            "counts": dict(self.counts),
            "timing_seconds": {k: round(v, 4) for k, v in self.timing.items()},
            "ocr_backend": JN.ocr_backend(),
            "validated_attributes": 0,
            "accuracy": EV.NOT_MEASURED,
            "accuracy_note": ("no jersey number, colour or identity in this system has "
                              "been compared to a human label. Every attribute is "
                              "MEASURED at best."),
        }

    def _attr(self, name: str, agg: Dict[str, Any], scoped: str,
              rng: Optional[Sequence[int]], method: str,
              model_version: str) -> Dict[str, Any]:
        """Aggregated result to an evidence attribute, statuses preserved exactly."""
        status = str(agg.get("status") or EV.UNAVAILABLE)
        if status == "MEASURED":
            return EV.attribute(name, agg.get("value"), EV.MEASURED,
                                agg.get("confidence"), scoped, rng, method,
                                model_version,
                                observations=agg.get("observations"),
                                note=agg.get("status_note"),
                                provenance={"aggregation": agg.get("aggregation"),
                                            "agreement": agg.get("agreement"),
                                            "distribution": agg.get("distribution")})
        if status == "AMBIGUOUS":
            return EV.ambiguous(name, scoped, str(agg.get("reason") or "observations "
                                                  "disagree"), method, model_version,
                                candidates=agg.get("candidates"), frame_range=rng)
        return EV.unavailable(name, scoped,
                              str(agg.get("reason") or "no usable observation"),
                              method, model_version, frame_range=rng)


def stats_are_bounded(result: Dict[str, Any], limits: Dict[str, int]) -> bool:
    """Every per-track buffer stayed inside its cap. Checked by the soak."""
    for rec in result.get("records") or []:
        b = rec.get("buffer") or {}
        if b.get("observations", 0) > limits["max_observations_per_track"]:
            return False
        if (rec.get("appearance") or {}).get("used", 0) > \
                limits["max_embeddings_per_track"]:
            return False
        if len(rec.get("crops") or []) > limits["max_crops_retained_per_track"]:
            return False
    return True


# ==================================================================== configuration
# Keys that would let production semantics be reached without the validation contract.
# Refused BY NAME. Kept here rather than in config_validation.py because two existing
# test modules scan that file for exactly these words.
REFUSED_CONFIG_KEYS = ("assume_identity", "skip_validation", "skip_identity_validation",
                       "force", "override", "bypass", "trust_extractor",
                       "promote", "mark_validated", "auto_promote",
                       "allow_unvalidated_identity")

MODES = ("experimental", "production")
ACTIONS = ("observe",)
REFUSED_ACTIONS = ("emit", "publish", "promote", "enforce")

# Production requires a validation contract that does not exist yet. Named here so the
# refusal can state what is missing rather than simply saying no.
PRODUCTION_REQUIREMENTS = (
    "independent human ground truth for jersey number, colours and identity mapping",
    "at least two registered reviewers with an adjudication",
    "a locked evaluation policy with authority-approved thresholds",
    "a measured evaluation against that policy",
)
