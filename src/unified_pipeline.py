"""
The unified perception pipeline: one video, one frame timeline, one pass, all models
resident.

WHAT THIS REPLACES
    pipeline.py made four passes over a fully-buffered frame list, loading person,
    racket and shuttle one at a time because holding all three was believed to peak near
    12 GB. perception_pipeline.py made one chunked pass but had no racket or shuttle.
    Neither could answer "which player hit the shuttle", because no frame ever carried
    a player id AND a shuttle box AND court geometry.

    Measured on this hardware, all four models resident peak at 1928.7 MB of 12288 MB at
    chunk 8. The sequential-loading constraint does not hold under FP16, which is what
    makes the single-pass design below possible.

ORDERING RULES THAT MATTER
    GPU stages are batched across the chunk because they are stateless.
    The tracker is stepped ONE FRAME AT A TIME in decode order, because frame N's
    association depends on frame N-1. Batching it would silently corrupt every track.

    Shot-boundary detection must run BEFORE tracker.update for the same frame: the
    tracker needs to know a cut happened in order to strand existing tracks in the
    previous shot and block recovery across it.

FAILURE ISOLATION
    Every component call goes through `_guard`. A component that raises degrades its own
    field, records a status and a one-time traceback, and the frame continues. Nothing is
    swallowed silently: counts and the first traceback per component reach the manifest.
"""
from __future__ import annotations

import os
import sys
import time
import traceback
from collections import Counter
from typing import Dict, List, Optional

import numpy as np
import torch

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from src.components.detectors import (CourtComponent, PersonComponent,  # noqa: E402
                                      RacketComponent, ShuttleComponent)
from src.components.player_tracker import PlayerTrackerComponent        # noqa: E402
from src.components.rfdetr_backend import preprocess_detect             # noqa: E402
from src.components import pose_quality as PQ                           # noqa: E402
from src.components.shuttle_temporal_filter import ShuttleTemporalFilter  # noqa: E402
from src.components.video_reader import VideoReader                     # noqa: E402
from src.config_validation import (resolve_contact_detection_config,   # noqa: E402
                                   resolve_contact_event_attribution_config,
                                   resolve_contact_event_segmentation_config,
                                   resolve_player_racket_attribution_config,
                                   resolve_shot_feature_extraction_config,
                                   resolve_shot_classification_config,
                                   resolve_rally_segmentation_config,
                                   resolve_player_performance_analytics_config,
                                   resolve_match_analytics_config,
                                   resolve_pipeline_mode,
                                   resolve_experimental_full_stack_config,
                                   assert_experimental_outputs_permitted,
                                   resolve_identity_config,
                                   resolve_racket_association_config,
                                   resolve_shuttle_association_config,
                                   resolve_shuttle_validity_config,
                                   resolve_pose_config)
from src.schemas import perception_schema as S                          # noqa: E402


class Stopwatch:
    """Per-stage timing. CUDA is synchronised only when benchmarking."""

    def __init__(self, cuda_sync: bool, device: str):
        self.t = Counter()
        self.n = Counter()
        self.frames = Counter()
        self.samples: Dict[str, List[float]] = {}
        self._sync = cuda_sync and device == "cuda"

    def sync(self):
        if self._sync:
            torch.cuda.synchronize()

    def add(self, key, dt, n_frames: int = 1):
        """
        Record one call covering `n_frames` frames.

        Samples are stored PER FRAME (dt / n_frames). GPU stages are timed once per
        chunk and CPU stages once per frame, so raw per-call durations are not
        comparable across stages - printing a 1673 ms chunk next to a 0.2 ms frame
        invites exactly the wrong conclusion about where the time goes. Everything
        reported is therefore per-frame amortised, and `frames_per_call` records how
        many frames each measurement covered so the amortisation stays auditable.
        """
        self.t[key] += dt
        self.n[key] += 1
        self.frames[key] += int(n_frames)
        self.samples.setdefault(key, []).append(1000.0 * dt / max(n_frames, 1))

    def summary(self, frames: int) -> dict:
        out = {}
        for k in sorted(self.t):
            v = np.array(self.samples.get(k, []), float)
            calls = int(self.n[k])
            e = {"total_s": round(self.t[k], 4), "calls": calls,
                 "frames_per_call": round(self.frames[k] / max(calls, 1), 2),
                 "unit": "ms per frame (amortised over the call's frames)",
                 "ms_per_frame": round(1000.0 * self.t[k] / max(frames, 1), 4)}
            if len(v):
                e.update({"mean_ms": round(float(v.mean()), 4),
                          "p50_ms": round(float(np.percentile(v, 50)), 4),
                          "p95_ms": round(float(np.percentile(v, 95)), 4),
                          "p99_ms": round(float(np.percentile(v, 99)), 4)})
            out[k] = e
        return out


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


class UnifiedPerceptionPipeline:
    def __init__(self, cfg: dict, base_cfg: dict, device: Optional[str] = None):
        self.cfg = cfg
        self.base = base_cfg
        rt = cfg["runtime"]
        want = rt.get("device", "auto")
        self.device = (("cuda" if torch.cuda.is_available() else "cpu")
                       if want == "auto" else want)
        self.chunk = int(rt["chunk"])
        self.fp16 = bool(rt["fp16"]) and self.device == "cuda"
        self.isolate = bool(rt.get("isolate_component_failures", True))
        self.failures = ComponentFailure()
        bm = cfg.get("benchmark", {})
        self.watch = Stopwatch(bool(bm.get("cuda_sync", False)) and bool(bm.get("enabled")),
                               self.device)

        # ---- load every model ONCE, here. Never inside the frame loop.
        t0 = time.perf_counter()
        self.court = (CourtComponent(base_cfg, device=self.device)
                      if cfg["court"]["enabled"] else None)
        self.person = PersonComponent(base_cfg, fp16=self.fp16, batch=self.chunk)
        self.racket = (RacketComponent(cfg["racket"], self.fp16, self.chunk)
                       if cfg["racket"]["enabled"] else None)
        self.shuttle = (ShuttleComponent(cfg["shuttle"], self.fp16, self.chunk)
                        if cfg["shuttle"]["enabled"] else None)
        # ADDITIVE and OFF unless configured. The import is deliberately lazy: it pulls
        # in transformers, and a production run with pose disabled must not pay for a
        # dependency it does not use, nor fail if it is absent.
        self.pose = None
        self.pose_gate = None
        self.pose_cfg = resolve_pose_config(cfg)
        if self.pose_cfg["enabled"]:
            from src.components.pose_estimator import PoseEstimator
            self.pose = PoseEstimator(self.pose_cfg, device=self.device, fp16=self.fp16)
            qg = self.pose_cfg["quality_gate"]
            if qg["enabled"]:
                # STEP 2-9. Loading is strict: a missing or unlocked threshold file is a
                # hard failure here rather than a fallback to built-in numbers, because a
                # gate running on undocumented thresholds still stamps HIGH on things.
                from src.components.pose_quality import PoseQualityGate, Thresholds
                path = qg["thresholds_file"]
                if not os.path.isabs(path):
                    path = os.path.join(_HERE, path)
                self.pose_gate = PoseQualityGate(
                    Thresholds.load(path),
                    enabled=True,
                    emit_low_quality_keypoints=self.pose_cfg["output"][
                        "low_quality_pose"],
                    include_quality_metadata=self.pose_cfg["output"][
                        "include_quality_metadata"],
                    recovered_max_status=qg["recovered_max_status"])
        # ---- identity: a SEPARATE LAYER above the tracker, never inside it. Additive
        # and OFF unless configured; when off, no `identity` key reaches any record.
        self.identity_cfg = resolve_identity_config(cfg)
        self.identity_model = None
        if self.identity_cfg["enabled"]:
            from src.identity.manager import IdentityModel
            mp = self.identity_cfg["model_file"]
            if not os.path.isabs(mp):
                mp = os.path.join(_HERE, mp)
            self.identity_model = IdentityModel.load(mp)
        # ---- racket association: an ADDITIVE layer above the tracker and the racket
        # detector, never inside either. Frame-scoped and CPU-only. When disabled, no
        # `racket_association` key reaches any record.
        self.assoc_cfg = resolve_racket_association_config(cfg)
        self.assoc: Optional[object] = None
        # ---- player-racket-shuttle association: an ADDITIVE layer above the racket
        # association and the shuttle detector, never inside either. Frame-scoped,
        # CPU-only, and it consumes only what those two already published. When disabled,
        # no `player_racket_shuttle_association` key reaches any record.
        self.shuttle_assoc_cfg = resolve_shuttle_association_config(cfg)
        self.shuttle_assoc: Optional[object] = None
        # ---- shuttle validity / confounder gate: an ADDITIVE layer between the shuttle
        # detector and BOTH association layers, never inside any of them. Frame-scoped and
        # CPU-only. Resolved here so an enabled-but-uncalibrated block raises ConfigError
        # before a model is touched. When disabled, no `shuttle_validity` key reaches any
        # record and no detection can be withheld.
        self.validity_cfg = resolve_shuttle_validity_config(cfg)
        self.validity: Optional[object] = None
        # ---- multi-frame contact candidate detection: an ADDITIVE layer ABOVE everything
        # else and the LAST perception stage. It consumes the production shuttle, this
        # frame's rackets and - optionally, provenance-marked - the association records; it
        # feeds nothing back into any of them, and nothing downstream of it exists. Resolved
        # here so an enabled-but-uncalibrated block raises ConfigError before a model is
        # touched. When disabled, no `contact_candidate` key reaches any record.
        self.contact_cfg = resolve_contact_detection_config(cfg)
        self.contact: Optional[object] = None
        # ---- temporal contact event segmentation: an ADDITIVE layer above the contact
        # candidate layer and the LAST perception stage. It consumes ONLY the frame-level
        # observations that layer already produced - it reruns no detector and reads no pixel -
        # and it feeds nothing back into anything. Resolved here so an enabled-but-uncalibrated
        # block, or one enabled without its upstream input, raises ConfigError before a model
        # is touched. When disabled, no `contact_event` key reaches any record.
        self.segmentation_cfg = resolve_contact_event_segmentation_config(cfg)
        self.segmentation: Optional[object] = None
        # ADDITIVE, same discipline. Two SEPARATE layers, each resolved here so an invalid
        # block, an uncalibrated enable, an `emit` action, a `production` mode or an enable
        # without its upstream layer raises ConfigError before a model is touched. When disabled,
        # no attribution key reaches any record.
        self.attribution_cfg = resolve_player_racket_attribution_config(cfg)
        self.attribution: Optional[object] = None
        self.event_attribution_cfg = resolve_contact_event_attribution_config(cfg)
        # ADDITIVE. Resolved always so a bad block fails loudly at construction, but the
        # extractor is only built when the block is enabled - a disabled run therefore
        # adds no key and stays byte-identical to one made before this layer existed.
        self.shot_feature_cfg = resolve_shot_feature_extraction_config(cfg)
        self.shot_features = None
        # ADDITIVE, same discipline. Resolved always so a bad block fails loudly at
        # construction. `enabled: true` is unreachable from the production config - it
        # requires the research-harness flag, which refuses `emit`, refuses `production`
        # and stamps every record NOT_VALIDATED - so a shipped run adds no key at all.
        self.shot_classification_cfg = resolve_shot_classification_config(cfg)
        self.shot_classifier = None
        # ADDITIVE, same discipline. Unlike the shot layers, this one's evidence - court,
        # players, shuttle and the camera shot-boundary detector - is all production
        # enabled, so it produces real candidates when switched on. That makes the honesty
        # burden heavier, not lighter: enabling still requires five calibrated values that
        # ship null, and `mode: production` is refused outright.
        self.rally_cfg = resolve_rally_segmentation_config(cfg)
        self.rally = None
        # ADDITIVE, and the only DOWNSTREAM ANALYTICS layer in the pipeline: it consumes
        # finished frame records and is strictly read-only with respect to perception. It
        # enables nothing, changes no threshold and touches no checkpoint. Resolved always
        # so a bad block fails loudly at construction; `mode: production` is refused because
        # metric correctness is NOT_MEASURED, and the badminton domain is DECLARED rather
        # than inferred because court validity was measured and does not discriminate it.
        self.analytics_cfg = resolve_player_performance_analytics_config(cfg)
        self.analytics = None
        # ADDITIVE, and the TOP of the stack: a downstream observer that aggregates
        # match-level structure from finished frame records and the analytics layers below.
        # Strictly read-only; it enables nothing, changes no threshold and touches no
        # checkpoint. Resolved always so a bad block fails loudly at construction. There is
        # no path to production: `mode` accepts only `experimental` and `action` only
        # `observe`, and emit/promote/score_match/declare_winner are refused by name.
        self.match_cfg = resolve_match_analytics_config(cfg)
        self.match = None
        # ---- PIPELINE MODE. `production` unless something explicitly says otherwise, so
        # every configuration that existed before this mode did continues to mean exactly
        # what it meant. Resolved BEFORE a model is touched, and the production guard runs
        # here so an experimental layer enabled under a production label fails closed at
        # construction rather than after writing records.
        self.pipeline_mode = resolve_pipeline_mode(cfg)
        self.efs_cfg = resolve_experimental_full_stack_config(cfg)
        assert_experimental_outputs_permitted(cfg)
        self.experimental = (self.pipeline_mode == "experimental_full_stack"
                             and bool(self.efs_cfg.get("enabled")))
        # The SOURCE frame rate, set per video in run(). Never assumed: a 60 fps
        # clip and a 30 fps clip disagree about what a two-frame gap means.
        self.source_fps = None
        self.event_attribution: Optional[object] = None
        self.identity: Optional[object] = None
        self.load_seconds = round(time.perf_counter() - t0, 3)
        self.tracker: Optional[PlayerTrackerComponent] = None

    # ------------------------------------------------------------------ helpers
    def _guard(self, component: str, fn, fallback):
        """Run fn(); on failure record it, return `fallback`, and mark the status."""
        try:
            return fn(), S.STATUS_OK
        except Exception as exc:                       # noqa: BLE001
            if not self.isolate:
                raise
            self.failures.record(component, exc)
            return fallback, S.STATUS_FAILED

    def model_metadata(self) -> dict:
        meta = S.model_metadata(
            person=self.person.meta,
            racket=None if self.racket is None else self.racket.meta,
            shuttle=None if self.shuttle is None else self.shuttle.meta,
            court=None if self.court is None else self.court.meta)
        if self.pose is not None:
            meta["pose_model"] = self.pose.meta
        return meta

    # --------------------------------------------------------------------- run
    def run(self, video: str, on_record=None, on_frame=None):
        """
        Stream the video. Yields nothing; calls on_record(record) per frame so the
        caller can serialise and release. The whole video is never held in memory.
        """
        vcfg = self.cfg["video"]
        rt = self.cfg["runtime"]
        reader = VideoReader(video, float(vcfg["start_sec"]), float(vcfg["seconds"]),
                             int(rt.get("stride", 1)))
        video_id = os.path.splitext(os.path.basename(video))[0]
        frame_wh = (reader.width, reader.height)

        # CPU-only, per-video state. Constructed even when disabled so the manifest can
        # record its configuration; when disabled it is a pass-through.
        self.shuttle_filter = ShuttleTemporalFilter(
            self.cfg.get("shuttle_temporal_filter", {}))

        # Per-video validity state. Constructed here, not in __init__, for the same reason
        # identity and the associators are: the racket correspondence history it carries is
        # a property of ONE video's frame timeline and must never leak across videos.
        # Constructed even when disabled so the manifest can record its configuration;
        # when disabled it is a pass-through that evaluates nothing.
        self.validity = None
        if self.validity_cfg["enabled"]:
            from src.components.shuttle_validity import ShuttleValidityGate
            self.validity = ShuttleValidityGate(self.validity_cfg)

        # Per-video contact state, constructed here for the same reason: the temporal window
        # it carries is a property of ONE video's frame timeline and must never leak across
        # videos. It is NOT constructed when disabled, so a disabled run pays nothing at all
        # rather than paying a little.
        self.contact = None
        if self.contact_cfg["enabled"]:
            from src.components.contact_detection import ContactDetector
            self.contact = ContactDetector(self.contact_cfg, video_id=video_id,
                                           frame_wh=frame_wh)

        # Per-video segmentation state, constructed here for the same reason everything else
        # temporal is: an event must never span two videos. NOT constructed when disabled, so a
        # disabled run pays nothing at all rather than paying a little.
        # ADDITIVE. One instance per video, for the same reason the temporal layers are: a
        # bounded attribution profile must never span two videos. NOT constructed when disabled,
        # so a disabled run pays nothing at all rather than paying a little.
        self.attribution = None
        self.event_attribution = None
        if self.attribution_cfg["enabled"]:
            from src.components.player_racket_attribution import PlayerRacketAttributor
            self.attribution = PlayerRacketAttributor(self.attribution_cfg)
        if self.event_attribution_cfg["enabled"]:
            from src.components.player_racket_attribution import ContactEventAttributor
            self.event_attribution = ContactEventAttributor(self.event_attribution_cfg)
        if self.shot_feature_cfg["enabled"]:
            from src.components.shot_features import ShotFeatureExtractor
            self.shot_features = ShotFeatureExtractor(self.shot_feature_cfg)
        # Per-video classification state, for the same reason everything else stateful is
        # per-video: the already-classified event set belongs to ONE video's timeline and
        # must never leak across videos. NOT constructed when disabled, so a disabled run
        # pays nothing at all rather than paying a little.
        self.shot_classifier = None
        if self.shot_classification_cfg["enabled"]:
            from src.components.shot_classification import ShotClassificationLayer
            self.shot_classifier = ShotClassificationLayer(self.shot_classification_cfg)
        # Per-video rally state, for the same reason every temporal layer is per-video: a
        # rally must never span two videos, and the id namespace belongs to one timeline.
        # NOT constructed when disabled, so a disabled run pays nothing at all.
        self.rally = None
        if self.rally_cfg["enabled"]:
            from src.components.rally_segmentation import RallySegmenter
            self.rally = RallySegmenter(self.rally_cfg, video_id=video_id,
                                        fps=reader.effective_fps)

        # Per-video analytics state, for the same reason every accumulating layer is
        # per-video: an analytics_player_id is scoped to ONE clip, and the layer RAISES if a
        # record from another video reaches it rather than pooling two people under one id.
        # NOT constructed when disabled, so a disabled run pays nothing at all.
        self.analytics = None
        if self.analytics_cfg["enabled"]:
            from src.components.player_performance import PlayerPerformanceAnalytics
            self.analytics = PlayerPerformanceAnalytics(
                self.analytics_cfg, video_id=video_id, fps=reader.effective_fps)

        # Per-video match state. A match is ONE video: the layer RAISES if a record from
        # another video reaches it rather than pooling two sources under one analysis id.
        # NOT constructed when disabled, so a disabled run pays nothing at all.
        self.match = None
        if self.match_cfg["enabled"]:
            from src.components.match_analytics import MatchAnalytics
            self.match = MatchAnalytics(
                self.match_cfg, video_id=video_id, fps=reader.effective_fps,
                resolved_config=dict(self.match_cfg),
                model_metadata=self.model_metadata(), video_path=video)

        self.segmentation = None
        if self.segmentation_cfg["enabled"]:
            from src.components.contact_event_segmentation import ContactEventSegmenter
            self.segmentation = ContactEventSegmenter(
                self.segmentation_cfg, video_id=video_id,
                upstream_policy_version=self.contact_cfg["policy_version"])

        self.source_fps = reader.effective_fps
        self.tracker = PlayerTrackerComponent(
            self.base, fps=reader.effective_fps, frame_wh=frame_wh,
            enable_recovery=bool(self.cfg["players"]["enable_recovery"]),
            enable_continuity=bool(self.cfg["players"]["enable_continuity_lifecycle"]))

        # Per-video identity state. Constructed here, not in __init__, because the video
        # id and the frame rate are properties of the video, and identity must never leak
        # across videos - cross_video identity is unmeasured and disabled.
        # Per-video association state (temporal support expires with the video and
        # resets at every shot boundary), constructed here for the same reason identity
        # is: it must never leak across videos.
        self.assoc = None
        if self.assoc_cfg["enabled"]:
            from src.components.racket_association import RacketAssociator
            self.assoc = RacketAssociator(self.assoc_cfg)

        self.shuttle_assoc = None
        if self.shuttle_assoc_cfg["enabled"]:
            from src.components.shuttle_association import ShuttleAssociator
            self.shuttle_assoc = ShuttleAssociator(self.shuttle_assoc_cfg)

        self.identity = None
        if self.identity_model is not None:
            from src.identity.appearance import AppearanceEmbedder
            from src.identity.manager import StableIdentityManager
            acfg = self.identity_cfg["appearance"]
            emb = (AppearanceEmbedder(mode=acfg["mode"], backend=acfg["backend"],
                                      device=self.device,
                                      aggregation=acfg["aggregation"],
                                      min_box_height_px=acfg["min_box_height_px"])
                   if acfg["mode"] != "disabled" else None)
            self.identity = StableIdentityManager(
                self.identity_cfg, video_id=video_id, fps=reader.effective_fps,
                model=self.identity_model, embedder=emb)

        if self.device == "cuda":
            torch.cuda.reset_peak_memory_stats()

        include_np = bool(self.cfg["players"]["include_non_players"])
        emit_kp = bool(self.cfg["court"].get("emit_keypoints", False))
        keep_best = bool(self.cfg["shuttle"].get("keep_best_only", True))
        diag_totals = Counter()
        n_records = 0
        t_start = time.perf_counter()

        for chunk in reader.chunks(self.chunk):
            t_chunk = time.perf_counter()
            images = [f.image for f in chunk]

            # ---- shared detector preprocessing (person + racket + shuttle tiles)
            t0 = time.perf_counter()
            small = [preprocess_detect(im) for im in images]
            self.watch.add("preprocess_detect", time.perf_counter() - t0, len(chunk))

            # ---- court preprocessing + inference (separate input format, by necessity)
            court_out, court_status = [None] * len(chunk), S.STATUS_SKIPPED
            if self.court is not None:
                t0 = time.perf_counter()
                cin = [self.court.preprocess(im) for im in images]
                self.watch.add("preprocess_court", time.perf_counter() - t0, len(chunk))
                t0 = time.perf_counter()
                court_out, court_status = self._guard(
                    "court", lambda: self.court.detect_chunk(cin, frame_wh),
                    [None] * len(chunk))
                self.watch.sync()
                self.watch.add("court_inference", time.perf_counter() - t0, len(chunk))
                del cin

            # ---- person
            t0 = time.perf_counter()
            person_out, person_status = self._guard(
                "person", lambda: self.person.detect_chunk(small, frame_wh),
                [[] for _ in chunk])
            self.watch.sync()
            self.watch.add("person_inference", time.perf_counter() - t0, len(chunk))

            # ---- racket
            racket_out, racket_status = [[] for _ in chunk], S.STATUS_SKIPPED
            if self.racket is not None:
                t0 = time.perf_counter()
                racket_out, racket_status = self._guard(
                    "racket", lambda: self.racket.detect_chunk(small, frame_wh),
                    [[] for _ in chunk])
                self.watch.sync()
                self.watch.add("racket_inference", time.perf_counter() - t0, len(chunk))

            # ---- shuttle (tiled)
            shuttle_out, shuttle_status = [[] for _ in chunk], S.STATUS_SKIPPED
            if self.shuttle is not None:
                t0 = time.perf_counter()
                shuttle_out, shuttle_status = self._guard(
                    "shuttle", lambda: self.shuttle.detect_chunk(small, frame_wh),
                    [[] for _ in chunk])
                self.watch.sync()
                self.watch.add("shuttle_inference", time.perf_counter() - t0, len(chunk))

            # ---- SEQUENTIAL per-frame stage: tracker is stateful
            for k, fr in enumerate(chunk):
                rec = self._process_one(
                    fr, video_id, frame_wh,
                    court_out[k] if k < len(court_out) else None,
                    person_out[k] if k < len(person_out) else [],
                    racket_out[k] if k < len(racket_out) else [],
                    shuttle_out[k] if k < len(shuttle_out) else [],
                    {"court_status": court_status, "player_status": person_status,
                     "racket_status": racket_status, "shuttle_status": shuttle_status},
                    include_np, emit_kp, keep_best)
                for key, val in rec["diagnostics"].items():
                    diag_totals[f"{key}={val}"] += 1
                n_records += 1
                if on_record is not None:
                    on_record(rec)
                if on_frame is not None:
                    on_frame(fr, rec)

            # End-to-end cost of everything above, amortised over the chunk's frames.
            # Recorded as a Stopwatch key rather than derived from per-stage sums so it
            # includes decode, serialisation and anything not individually timed. GPU
            # work is per chunk, so a raw per-frame wall clock would credit the whole
            # batch to the first frame; amortising is the only comparable unit.
            self.watch.add("end_to_end_frame", time.perf_counter() - t_chunk, len(chunk))

            # release chunk tensors/buffers promptly
            del small, images, court_out, person_out, racket_out, shuttle_out

        wall = time.perf_counter() - t_start
        reader.release()
        peak_vram = (torch.cuda.max_memory_allocated() / 1e6
                     if self.device == "cuda" else 0.0)
        meta = {
            **reader.meta(),
            "video_id": video_id,
            "schema_version": S.SCHEMA_VERSION,
            "device": self.device,
            "fp16": self.fp16,
            "chunk": self.chunk,
            "records_written": n_records,
            "model_load_seconds": self.load_seconds,
            "wall_seconds": round(wall, 3),
            "fps_end_to_end": round(n_records / max(wall, 1e-9), 3),
            "peak_vram_mb": round(peak_vram, 1),
            "stage_timing": self.watch.summary(n_records),
            "diagnostics_totals": {k: int(v) for k, v in diag_totals.items()},
            "component_failures": self.failures.to_dict(),
            "tracking": self.tracker.stats(),
            "shuttle_temporal_filter": self.shuttle_filter.summary(),
            "models": self.model_metadata(),
        }
        if self.pose is not None:
            meta["pose"] = self.pose.stats()
            meta["pose"]["provenance_policy"] = dict(self.pose_cfg["provenance"])
            meta["pose"]["provenance_source"] = self.pose_cfg["provenance_source"]
        if self.pose_gate is not None:
            meta["pose_quality_gate"] = self.pose_gate.stats()
        if self.identity is not None:
            meta["identity"] = self.identity.stats()
        if self.assoc is not None:
            meta["racket_association"] = self.assoc.stats()
        if self.shuttle_assoc is not None:
            meta["player_racket_shuttle_association"] = self.shuttle_assoc.stats()
        if self.validity is not None:
            meta["shuttle_validity"] = self.validity.stats()
        if self.contact is not None:
            # FLUSH BEFORE STATS. An event whose de-duplication group is still open when the
            # video ends has no later frame to be emitted on, because the JSONL is written
            # once per frame and never rewritten. Those events are published HERE, in the
            # manifest, so the loss is measurable instead of invisible - and deliberately not
            # injected into the last frame's record, which would attribute an event to a
            # frame it did not occur on.
            self.contact.flush()
            meta["contact_detection"] = self.contact.stats()
        if self.segmentation is not None:
            # FLUSH BEFORE STATS, same reasoning as the contact layer: an event still open when
            # the video ends has no later frame to be published on, so it is reported HERE in
            # the manifest rather than lost, and deliberately not injected into the last
            # frame's record.
            self.segmentation.flush()
            meta["contact_event_segmentation"] = self.segmentation.stats()
        if self.attribution is not None:
            meta["player_racket_attribution"] = self.attribution.stats()
        if self.event_attribution is not None:
            meta["contact_event_attribution"] = self.event_attribution.stats()
        if self.shot_features is not None:
            meta["shot_features"] = self.shot_features.stats()
        if self.shot_classifier is not None:
            meta["shot_classification"] = self.shot_classifier.stats()
        if self.rally is not None:
            # Close any rally still open at end of video. Its end is OBSERVED, never
            # VALIDATED: the video running out is not evidence that a rally finished.
            self.rally.flush()
            meta["rally_segmentation"] = self.rally.stats()
        if self.analytics is not None:
            # FINALIZE HERE, not per frame. A player's analytics are an aggregate over an
            # observation window, and the window is only complete when the video is. The
            # records go in the MANIFEST rather than being injected into the last frame,
            # which would attribute a whole video's movement to one frame - the same
            # mistake the contact layer's end-of-video flush exists to avoid.
            meta["player_performance_analytics"] = self.analytics.stats()
            meta["player_performance_analytics"]["records"] = self._analytics_records()
        if self.match is not None:
            # FINALIZE LAST, and AFTER the player analytics above, because the match record
            # aggregates those records. Reading them from the manifest rather than
            # recomputing movement here is deliberate: a second movement implementation
            # would be a second thing to drift.
            ppa_records = None
            if self.analytics is not None:
                ppa_records = [r for r in
                               meta["player_performance_analytics"]["records"]
                               if isinstance(r, dict) and "movement" in r]
            meta["match_analytics"] = self.match.stats()
            meta["match_analytics"]["record"] = self._match_record(ppa_records)
        return meta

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

    # ------------------------------------------------------------- one frame
    def _process_one(self, fr, video_id, frame_wh, court_frame, detections,
                     rackets, shuttles, status, include_np, emit_kp, keep_best):
        # 1. shot boundary BEFORE the tracker sees the frame
        t0 = time.perf_counter()
        (cut, _dist), _ = self._guard(
            "shot_boundary", lambda: self.tracker.feed_shot_boundary(fr.image, fr.index),
            (False, 0.0))
        self.watch.add("shot_boundary", time.perf_counter() - t0)

        court_valid = bool(court_frame is not None and court_frame.valid)

        # 2. tracker + recovery
        t0 = time.perf_counter()
        tracks, player_status = self._guard(
            "tracker",
            lambda: self.tracker.update(detections, fr.index, court_frame, cut), [])
        self.watch.add("tracker_update", time.perf_counter() - t0)
        if player_status == S.STATUS_FAILED:
            status = {**status, "player_status": S.STATUS_FAILED}

        # 3. player filter
        t0 = time.perf_counter()
        self._guard("player_filter",
                    lambda: self.tracker.filter_players(tracks, court_valid), None)
        self.watch.add("player_filter", time.perf_counter() - t0)

        # 4. lifecycle capture for the future continuity module
        t0 = time.perf_counter()
        self._guard("continuity",
                    lambda: self.tracker.observe_continuity(
                        fr.index, tracks, court_valid, cut,
                        fr.index in self.tracker.dissolves), None)
        self.watch.add("continuity_observe", time.perf_counter() - t0)

        # 5. assemble
        t0 = time.perf_counter()
        court_rec = self._court_record(court_frame, emit_kp, status["court_status"])
        reported = self.tracker.reportable(tracks, include_np)
        # Court position is solved ONCE per track, here, and shared by the player record
        # and the pose quality gate. Two independent calls would be two chances for the
        # published court_position and the published court_distance to disagree.
        court_pos = [self._court_position(t, court_frame, court_valid) for t in reported]
        # ---- pose: additive, index-aligned to `reported`, never gating it.
        # A pose failure degrades the pose field only; the player record is produced
        # either way, so no player can ever disappear because their crop failed.
        poses, pose_status = self._pose_for(reported, fr, court_pos)
        # ---- identity: runs AFTER the tracker and never feeds back into it. A failure
        # degrades the identity field only; the player record is produced either way.
        ids = self._identity_for(reported, fr, court_valid, cut)
        # ---- racket association: runs AFTER pose and AFTER the racket detections for
        # this frame exist, and never feeds back into either. Its inputs are the racket
        # boxes and the player records it is about to be attached to, so the player
        # records are built once, associated, then rebuilt with the association attached.
        # Building them twice is cheap and keeps the associator reading exactly the
        # published shape rather than a parallel view of it.
        base_players = [self._player_record(t, court_pos[i], poses[i], ids[i])
                        for i, t in enumerate(reported)]
        racket_recs = [S.make_object(b, s) for b, s in rackets]
        assoc = self._association_for(base_players, racket_recs, fr, cut)
        # ---- player-racket ATTRIBUTION. A SEPARATE layer from the association above: it
        # computes its own single-frame geometry and its own bounded temporal evidence, and it
        # reads the association record only as one more evidence channel. It is given the
        # players WITH their association records attached so that channel is visible to it, and
        # it feeds nothing back into any of them. The slot is ASSOCIATION_OMITTED-equivalent
        # when the layer is off, so a disabled run adds no key.
        assoc_players = [self._player_record(t, court_pos[i], poses[i], ids[i], assoc[i])
                         for i, t in enumerate(reported)]
        attrib = self._attribution_for(assoc_players, racket_recs, fr, cut)
        if self.experimental and self.attribution is not None:
            # PRODUCTION ISOLATION. This layer's record is per PLAYER, so attaching it the
            # normal way adds a key inside the production `players[]` objects - which is a
            # mutation of an existing production field, not an additive namespace. The ARM
            # caught it: 478 of 480 frames differed with player ids and detector outputs
            # both unchanged. In experimental mode the records therefore go to the
            # namespace, carrying their own local_track_id so the alignment to `players` is
            # explicit rather than positional.
            players = [self._player_record(t, court_pos[i], poses[i], ids[i], assoc[i])
                       for i, t in enumerate(reported)]
            # published into the namespace once `rec` exists, a few lines below
            experimental_attribution = [
                {"local_track_id": int(t.track_id), "player_racket_attribution": attrib[i]}
                for i, t in enumerate(reported)]
        else:
            experimental_attribution = None
            players = [self._player_record(t, court_pos[i], poses[i], ids[i], assoc[i],
                                           attrib[i])
                       for i, t in enumerate(reported)]
        if pose_status is not None:
            # ADDITIVE 5th diagnostic, present only when the module is enabled. A
            # consumer seeing `pose: null` on a detected player would otherwise have no
            # way to tell a component failure from an ordinary skip.
            status = {**status, "pose_status": pose_status}
        # ---- shuttle: temporal filter mediates candidate selection and emission.
        # When disabled this reduces to the previous behaviour (argmax confidence), so
        # the production path is unchanged by default.
        shuttle_rec, temporal_rec = self._shuttle_record(
            shuttles, fr, keep_best, cut)
        # ---- shuttle validity / confounder gate: runs AFTER the shuttle detector has
        # produced this frame's candidate and BEFORE either association layer consumes it.
        # In `observe` mode it publishes a verdict and returns the candidate untouched, so
        # the production path is unchanged. In `gate` mode a non-usable candidate is
        # withheld - from the published `shuttle` field as well as from the association
        # layers, because a consumer must never be able to act on a detection this layer
        # has already judged a confounder.
        shuttle_rec, validity_rec = self._shuttle_validity_for(
            shuttle_rec, racket_recs, fr, cut)

        rec = S.make_frame_record(
            video_id=video_id, frame_index=fr.index, timestamp_seconds=fr.timestamp,
            court=court_rec, players=players, rackets=racket_recs,
            shuttle=shuttle_rec, diagnostics=dict(status),
            shot={"shot_id": self.tracker.shot_id, "is_boundary": bool(cut),
                  "is_dissolve": bool(fr.index in self.tracker.dissolves)})
        # ADDITIVE: the frame-level temporal decision lives in the meta block, so the
        # record's top-level key set is unchanged and existing consumers keep working.
        rec["system"]["shuttle_temporal"] = temporal_rec
        # ADDITIVE: the key is added ONLY when the layer is enabled, so a disabled run is
        # field-for-field identical to one made before the layer existed.
        if validity_rec is not None:
            rec["system"]["shuttle_validity"] = validity_rec
        # ---- player-racket attribution, in experimental mode only. Kept OUT of the
        # production `players[]` objects: this layer's record is per player, and attaching
        # it there would change an existing production field rather than add a namespace.
        if experimental_attribution is not None:
            self._experimental_ns(rec)["player_racket_attribution"] =                 experimental_attribution
        # ---- player-racket-shuttle association: the LAST perception stage. It runs only
        # after the players (with their racket associations) and the production shuttle
        # for this frame both exist, and it feeds nothing back into either. The key is
        # added ONLY when the layer is enabled, so a disabled run is byte-identical to one
        # made before the layer existed.
        if self.shuttle_assoc is not None:
            _node = self._shuttle_association_for(
                players, racket_recs, shuttle_rec, fr, cut)
            if self.experimental:
                self._experimental_ns(rec)["player_racket_shuttle_association"] = _node
            else:
                rec["system"]["player_racket_shuttle_association"] = _node
        # ---- multi-frame contact candidate detection: the LAST perception stage. It runs
        # after everything it reads already exists and feeds nothing back into any of them.
        # The key is added ONLY when the layer is enabled, so a disabled run is
        # field-for-field identical to one made before the layer existed.
        if self.contact is not None:
            _node = self._contact_for(
                rec, players, racket_recs, shuttle_rec, validity_rec, fr, frame_wh, cut)
            if self.experimental:
                self._experimental_ns(rec)["contact_candidate"] = _node
            else:
                rec["system"]["contact_candidate"] = _node
        # ---- temporal contact event segmentation: strictly AFTER the contact layer, because
        # its only input is that layer's frame-level observation for this frame. The key is
        # added ONLY when the layer is enabled, so a disabled run is field-for-field identical
        # to one made before the layer existed.
        if self.segmentation is not None:
            _node = self._segmentation_for(fr, cut)
            if self.experimental:
                self._experimental_ns(rec)["contact_event"] = _node
            else:
                rec["system"]["contact_event"] = _node
        # ---- contact-event attribution: strictly AFTER segmentation, because its only inputs
        # are that layer's event record and the player-racket attribution layer's temporal
        # evidence. The key is added ONLY when the layer is enabled, so a disabled run is
        # field-for-field identical to one made before the layer existed.
        if self.event_attribution is not None:
            _node = self._event_attribution_for(
                self._ns(rec).get("contact_event"), players, fr)
            if self.experimental:
                self._experimental_ns(rec)["contact_event_attribution"] = _node
            else:
                rec["system"]["contact_event_attribution"] = _node
        # ---- shot feature extraction: strictly LAST, because it reads the record every
        # earlier layer has finished writing. Additive, fail-closed and observe-only; the
        # key is added ONLY when the layer is enabled.
        if self.shot_features is not None:
            _node = self._shot_features_for(rec, fr)
            if self.experimental:
                self._experimental_ns(rec)["shot_features"] = _node
            else:
                rec["system"]["shot_features"] = _node
        # ---- shot classification: strictly AFTER feature extraction, because the feature
        # record is its only evidence. Additive, fail-closed and observe-only; the key is
        # added ONLY when the layer is enabled, which the production config cannot do.
        if self.shot_classifier is not None:
            _node = self._shot_classification_for(rec)
            if self.experimental:
                self._experimental_ns(rec)["shot_classification"] = _node
            else:
                rec["system"]["shot_classification"] = _node
        # ---- rally segmentation: strictly LAST. It reads the finished record - court,
        # players, shuttle, camera shot boundary, and the contact event key only if that
        # layer is enabled. Additive, fail-closed and observe-only.
        if self.rally is not None:
            _node = self._rally_for(rec)
            if self.experimental:
                self._experimental_ns(rec)["rally"] = _node
            else:
                rec["system"]["rally"] = _node
        # ---- player performance analytics: strictly LAST, and READ-ONLY. It consumes the
        # finished record every layer above has written and feeds nothing back into any of
        # them. Additive, fail-closed and observe-only; the key is added ONLY when the layer
        # is enabled, so a disabled run is field-for-field identical to one made before the
        # layer existed. The aggregate is produced at end of video, not here.
        if self.analytics is not None:
            _node = self._analytics_for(rec)
            if self.experimental:
                self._experimental_ns(rec)["player_performance_analytics"] = _node
            else:
                rec["system"]["player_performance_analytics"] = _node
        # ---- match analytics: strictly LAST, after every layer including the player
        # analytics it aggregates. Read-only, additive, fail-closed and observe-only; the
        # key is added ONLY when the layer is enabled. The MATCH record is produced at end
        # of video, not here.
        if self.match is not None:
            _node = self._match_for(rec)
            if self.experimental:
                self._experimental_ns(rec)["match_analytics"] = _node
            else:
                rec["system"]["match_analytics"] = _node
        S.validate(rec)
        self.watch.add("assemble_validate", time.perf_counter() - t0)
        return rec

    def _shot_features_for(self, rec: dict, frame_index: int) -> dict:
        """
        Extract features for whatever contact event candidate this frame carries.

        FAIL-CLOSED at two levels: the extractor already converts its own exceptions into
        a structured UNAVAILABLE record, and `_guard` catches anything that escapes. A
        failure here records a diagnostic and returns an empty record; it never removes a
        detection, never modifies an upstream field and never stops the frame.
        """
        from src.components import shot_features as SF
        self.shot_features.observe(rec)
        ns = self._ns(rec)
        event = ns.get("contact_event")
        attribution = ns.get("contact_event_attribution")
        payload = None
        if isinstance(event, dict):
            payload = dict(event)
            if isinstance(attribution, dict):
                payload["attribution"] = attribution
        out, status = self._guard(
            "shot_features",
            lambda: self.shot_features.extract(payload, self.source_fps),
            SF.ShotFeatureExtractor({}).extract(None))
        if status == S.STATUS_FAILED:
            out = dict(out)
            out["reason_codes"] = sorted(set(list(out["reason_codes"])
                                             + [SF.R_COMPONENT_FAILED]))
        return out

    def _shot_classification_for(self, rec: dict) -> dict:
        """
        Classify whatever contact event this frame carries, against the feature record the
        previous stage just wrote.

        FAIL-CLOSED at two levels, exactly as the feature layer is: the classifier converts
        its own exceptions into a structured UNAVAILABLE record, and `_guard` catches
        anything that escapes. A failure here records a diagnostic and returns an empty
        record; it never removes a detection, never modifies an upstream field, never
        discards the production record and never stops the frame.
        """
        from src.components import shot_classification as SC
        system = self._ns(rec)
        event = system.get("contact_event")
        attribution = system.get("contact_event_attribution")
        payload = None
        if isinstance(event, dict):
            payload = dict(event)
            if isinstance(attribution, dict):
                payload["attribution"] = attribution
        out, status = self._guard(
            "shot_classification",
            lambda: self.shot_classifier.classify(
                payload, system.get("shot_features"),
                bool((rec.get("court") or {}).get("valid"))),
            SC.empty_record())
        if status == S.STATUS_FAILED:
            out = dict(out)
            out["reasons"] = sorted(set(list(out["reasons"]) + [SC.R_COMPONENT_FAILED]))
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

    def _court_record(self, cf, emit_kp, status):
        if cf is None:
            return S.make_court(False, reason_invalid=(
                "court component failed" if status == S.STATUS_FAILED
                else "court detection disabled"))
        # a court that did not validate publishes NO homography - a consumer must not be
        # able to transform anything with geometry the model itself rejected
        H = cf.H_img_to_court if cf.valid else None
        return S.make_court(
            valid=bool(cf.valid), confidence=cf.confidence,
            keypoints_image=None,
            homography=(None if H is None else np.asarray(H, float).tolist()),
            reason_invalid=(cf.reason or None) if not cf.valid else None,
            fit_residual_m=cf.fit_residual_m, n_points=cf.n_points)

    def _shuttle_record(self, shuttles, fr, keep_best, is_cut):
        """
        Apply the temporal filter and build both the production shuttle field and the
        frame-level decision record.

        A REJECTED candidate never reaches `shuttle`; it is preserved under
        `system.shuttle_temporal.rejected_candidate` for debugging. Nothing is ever
        synthesised, interpolated or carried forward: if no candidate is emitted the
        production field is null.
        """
        t0 = time.perf_counter()
        d = self.shuttle_filter.evaluate(
            list(shuttles), fr.index, fr.timestamp,
            shot_id=self.tracker.shot_id, is_shot_boundary=bool(is_cut))
        self.watch.add("shuttle_temporal_filter", time.perf_counter() - t0)

        enabled = self.shuttle_filter.enabled
        if not shuttles or d.candidate_index is None:
            return None, S.make_shuttle_temporal(d.status, d.reason, d.temporal_support,
                                                 None, enabled)
        box, conf = shuttles[d.candidate_index]
        if not d.emit:
            return None, S.make_shuttle_temporal(
                d.status, d.reason, d.temporal_support,
                S.make_object(box, conf), enabled)
        rec = S.make_shuttle(box, conf,
                             temporal_status=(d.status if enabled else None),
                             temporal_support=(d.temporal_support if enabled else None),
                             temporal_reason=(d.reason if enabled else None))
        return rec, S.make_shuttle_temporal(d.status, d.reason, d.temporal_support,
                                            None, enabled)

    def _shuttle_validity_for(self, shuttle_rec, racket_recs, fr, is_cut):
        """
        The frame's confounder verdict, and the shuttle candidate the association layers
        should actually see.

        Returns `(shuttle_for_downstream, validity_record_or_None)`. A None record means
        the layer is disabled and NO key is published.

        FAILURE ISOLATION. A raise inside the gate degrades this ONE field to a
        NOT_EVALUATED record carrying the failure reason, and - critically - returns the
        shuttle UNTOUCHED. A component that cannot decide must not be able to delete a
        detection: that is what fail-closed means for a layer whose only power is removal.
        The diagnostic still reaches `component_failures`, so the degradation is observable
        rather than swallowed.

        ARCHITECTURAL NOTE. PLAYER_RACKET_ASSOCIATION consumes players and rackets and no
        shuttle at all, so it is provably unaffected by this layer no matter what it
        decides. Only PLAYER_RACKET_SHUTTLE_ASSOCIATION reads the shuttle. Both are
        downstream of this call site, which is what makes the ordering claim structural.
        """
        if self.validity is None:
            return shuttle_rec, None
        from src.components import shuttle_validity as SV
        t0 = time.perf_counter()
        rec, st = self._guard(
            "shuttle_validity",
            lambda: self.validity.evaluate(
                shuttle_rec, racket_recs, fr.index,
                shot_id=self.tracker.shot_id, is_shot_boundary=bool(is_cut)), None)
        self.watch.add("shuttle_validity", time.perf_counter() - t0)
        if rec is None or st == S.STATUS_FAILED:
            return shuttle_rec, S.make_shuttle_validity(
                SV.NOT_EVALUATED, SV.R_COMPONENT_FAILED,
                self.validity_cfg["policy_version"],
                enabled=True, action=self.validity_cfg["action"])

        status = rec["shuttle_validity_status"]
        usable = status in S.SHUTTLE_VALIDITY_USABLE
        gating = self.validity_cfg["action"] == "gate"
        # NOT_EVALUATED is never a reason to withhold. It means the layer did not look -
        # no shuttle this frame, or an unusable box - and withholding on it would let an
        # absence of evidence delete a detection.
        withhold = bool(gating and shuttle_rec is not None
                        and status != SV.NOT_EVALUATED and not usable)
        out = S.make_shuttle_validity(
            status, rec["decision_reason"], rec["policy_version"],
            score=rec["shuttle_validity_score"],
            evidence=rec["shuttle_validity_evidence"],
            enabled=True, action=self.validity_cfg["action"],
            suppressed_candidate=(dict(shuttle_rec) if withhold else None))
        return (None if withhold else shuttle_rec), out

    def _contact_for(self, rec, players, racket_recs, shuttle_rec, validity_rec, fr,
                     frame_wh, is_cut):
        """
        The frame's single multi-frame contact-candidate record.

        WHAT IT CONSUMES, and why each one
            `rec["shuttle"]`      the POST-validity-gate shuttle, i.e. exactly the detection
                                  the association layers are allowed to see. Reading the
                                  pre-gate candidate would let this layer act on a detection
                                  another layer had already judged a confounder.
            `racket_recs`         this frame's racket boxes, in source pixels.
            `diagnostics`         so a shuttle that is absent because the DETECTOR FAILED is
                                  not stored as a frame where the shuttle was not there. A
                                  trajectory computed across a component failure would be a
                                  fabricated observation of absence.
            `validity_rec`        only to learn whether the gate WITHHELD a candidate, which
                                  is again a different fact from a non-detection. Unreachable
                                  in the shipped configuration and implemented anyway, so
                                  that promoting that gate cannot silently change what this
                                  buffer records.
            `players`             OPTIONAL and provenance-marked. Both association layers are
                                  disabled, so in production this contributes nothing; when
                                  an operator enables them the evidence is recorded with its
                                  provenance and still carries no weight.

        FAILURE ISOLATION. A raise inside the detector degrades this ONE field to a
        `NONE / R_COMPONENT_FAILED` record. It never drops a frame, never drops a player,
        never touches the shuttle, the rackets, the pose, the tracker or any association
        record, and never stops the frame. Because the only implemented action is `observe`,
        this layer has no power to remove anything, which bounds the damage a bug in it can do
        to a missing diagnostic.
        """
        from src.components import contact_detection as CD
        t0 = time.perf_counter()
        withheld = bool(isinstance(validity_rec, dict)
                        and validity_rec.get("suppressed_candidate") is not None)
        out, _st = self._guard(
            "contact_detection",
            lambda: self.contact.observe(
                frame_index=fr.index, timestamp=fr.timestamp,
                shuttle=rec.get("shuttle"), rackets=racket_recs,
                shuttle_status=rec["diagnostics"].get("shuttle_status", S.STATUS_OK),
                withheld_upstream=withheld,
                shot_id=self.tracker.shot_id, is_shot_boundary=bool(is_cut),
                players=players), None)
        self.watch.add("contact_detection", time.perf_counter() - t0)
        if out is None:
            return CD.empty_record(
                CD.NONE, [CD.R_COMPONENT_FAILED], self.contact_cfg["policy_version"],
                enabled=True, mode=self.contact_cfg["mode"],
                action=self.contact_cfg["action"], emitted_on_frame_index=fr.index)
        return out

    def _segmentation_for(self, fr, is_cut):
        """
        The frame's single temporal-contact-event record.

        WHAT IT CONSUMES, AND WHAT IT DELIBERATELY DOES NOT
            `self.contact.last_observation` - the frame-level decision the contact layer just
            made, exposed read-only. That is the WHOLE input. This layer reruns no detector,
            no pose, no association and no window feature extraction, and it never sees a
            pixel: everything it knows arrived through one small frozen dataclass.

            It does NOT consume the contact layer's PUBLISHED record. That record is already
            de-duplicated by the contact layer's own grouper, so segmenting it would be
            grouping groups - and it is precisely that grouper whose best-rank status
            aggregation hides a REJECTED observation, which this layer exists to avoid
            inheriting.

        FAIL OPEN. A raise inside the segmenter degrades this ONE field to a
        `NONE / R_COMPONENT_FAILED` record. It never drops or duplicates a frame, never touches
        the shuttle, the rackets, the players, the pose, the tracker, any association record or
        the contact record, and never stops the frame. Because the only implemented action is
        `observe`, this layer has no power to remove anything at all, which bounds the damage a
        bug in it can do to a missing diagnostic.
        """
        from src.components import contact_event_segmentation as CES
        t0 = time.perf_counter()
        upstream_enabled = self.contact is not None
        observation = getattr(self.contact, "last_observation", None)
        out, _st = self._guard(
            "contact_event_segmentation",
            lambda: self.segmentation.segment(
                observation, frame_index=fr.index, timestamp=fr.timestamp,
                shot_id=self.tracker.shot_id, is_shot_boundary=bool(is_cut),
                upstream_enabled=upstream_enabled), None)
        self.watch.add("contact_event_segmentation", time.perf_counter() - t0)
        if out is None:
            return CES.empty_record(
                CES.NONE, [CES.R_COMPONENT_FAILED],
                self.segmentation_cfg["policy_version"], enabled=True,
                mode=self.segmentation_cfg["mode"],
                action=self.segmentation_cfg["action"],
                emitted_on_frame_index=fr.index)
        return out

    def _pose_for(self, reported, fr, court_pos):
        """
        One pose slot per reportable track, in the same order.

        Returns `(poses, status)`. When the module is disabled the status is None and
        every slot is POSE_OMITTED, which keeps the `pose` key out of the record
        entirely and leaves the output byte-identical to a pose-less run.

        Court validity is NOT consulted for whether to RUN pose. Pose depends on a player
        box and pixels, not on geometry, and players are still reported when the court
        fails - roughly two thirds of the measured frames. Gating pose on the court would
        silently delete pose from exactly those frames. Court geometry enters only as the
        quality gate's NEAR / FAR / UNKNOWN flag, and its absence yields UNKNOWN rather
        than a guess.
        """
        if self.pose is None:
            return [S.POSE_OMITTED] * len(reported), None
        t0 = time.perf_counter()
        boxes = [t.bbox for t in reported]
        provs = [S.TRACKER_PROVENANCE.get(t.detection_source, S.PREDICTED)
                 for t in reported]
        results, st = self._guard(
            "pose", lambda: self.pose.estimate_frame(fr.image, boxes, provs), None)

        if self.pose_gate is None:
            self.watch.add("pose", time.perf_counter() - t0)
            if results is None:
                # The component itself threw. Every player still gets a record; the pose
                # field is an explicit null, not a stale skeleton and not a missing key.
                return [None] * len(reported), S.STATUS_FAILED
            return [r.to_record() for r in results], st

        # ---- gated. A batch-level failure yields MISSING + POSE_INFERENCE_FAILED per
        # player rather than a bare null, so a consumer can tell it apart from a player
        # the module deliberately never looked at.
        t1 = time.perf_counter()
        out = []
        for i, t in enumerate(reported):
            cd = PQ.court_distance_from_position(
                None if court_pos[i] is None else court_pos[i][1],
                net_y_m=self.pose_gate.t.court.get("net_y_m", 6.70))
            if results is None and not self.pose.eligible(provs[i]):
                # The component died, but THIS player was never eligible for pose in the
                # first place. Calling that MISSING would blame the failure for a player
                # the policy had already excluded, and would make a Kalman prediction
                # look like a pose that was attempted and lost.
                out.append(self.pose_gate.not_attempted(PQ.NOT_REAL_DETECTION, cd))
                continue
            out.append(self.pose_gate.evaluate(
                None if results is None else results[i], provs[i], t.bbox, cd))
        self.watch.add("pose_quality_gate", time.perf_counter() - t1)
        self.watch.add("pose", time.perf_counter() - t0)
        return out, (S.STATUS_FAILED if results is None else st)

    @staticmethod
    def _court_position(t, court_frame, court_valid):
        """
        Ground-contact point through the homography validated THIS frame, or None.

        Never carried over from the track's history: a stale homography is not evidence.
        """
        if not court_valid or court_frame is None:
            return None
        x1, _y1, x2, y2 = [float(v) for v in t.bbox]
        return court_frame.image_to_court(((x1 + x2) / 2.0, y2))

    def _identity_for(self, reported, fr, court_valid, is_cut):
        """
        One identity slot per reportable track, in the same order.

        When the layer is disabled every slot is IDENTITY_OMITTED, which keeps the key out
        of the record entirely. A raise inside the manager degrades every slot to an
        explicit null rather than removing a player or, worse, leaving a stale identity in
        place from the previous frame.
        """
        if self.identity is None:
            return [S.IDENTITY_OMITTED] * len(reported)
        t0 = time.perf_counter()
        recs, st = self._guard(
            "identity",
            lambda: self.identity.update(
                fr.index, reported, court_valid, self.tracker.shot_id,
                is_shot_boundary=bool(is_cut),
                is_dissolve=bool(fr.index in self.tracker.dissolves)), None)
        self.watch.add("identity", time.perf_counter() - t0)
        if recs is None:
            return [None] * len(reported)
        return [recs.get(int(t.track_id)) for t in reported]

    def _association_for(self, players, rackets, fr, is_cut):
        """
        One association slot per player record, in the same order.

        When the layer is disabled every slot is ASSOCIATION_OMITTED, which keeps the key
        out of the record entirely. A raise inside the associator degrades every slot to
        an explicit null rather than removing a player - no frame is ever lost to
        association resolution.
        """
        if self.assoc is None:
            return [S.ASSOCIATION_OMITTED] * len(players)
        t0 = time.perf_counter()
        recs, _st = self._guard(
            "racket_association",
            lambda: self.assoc.associate(
                players, rackets, fr.index, shot_id=self.tracker.shot_id,
                is_shot_boundary=bool(is_cut)), None)
        self.watch.add("racket_association", time.perf_counter() - t0)
        if recs is None:
            return [None] * len(players)
        return list(recs)

    def _shuttle_association_for(self, players, rackets, shuttle, fr, is_cut):
        """
        The frame's single player-racket-shuttle record.

        FAILURE ISOLATION (STEP 16). A raise inside the associator degrades this ONE field
        to a NOT_EVALUATED record carrying the failure reason - it never drops a player,
        never drops the shuttle, never touches tracker state, never modifies the racket
        association or the pose, and never stops the frame. The diagnostic goes to
        `component_failures` in the manifest, so the degradation is observable rather than
        swallowed.

        The associator is told whether the racket layer ran at all. Without it no player
        can carry `racket_association: ASSOCIATED`, and reporting NONE ("we looked and
        found nobody") would be a different and false statement from NOT_EVALUATED ("the
        evidence this decision needs was not produced").
        """
        from src.components import shuttle_association as SA
        t0 = time.perf_counter()
        rec, _st = self._guard(
            "player_racket_shuttle_association",
            lambda: self.shuttle_assoc.associate(
                players, rackets, shuttle, fr.index,
                shot_id=self.tracker.shot_id, is_shot_boundary=bool(is_cut),
                racket_layer_enabled=self.assoc is not None), None)
        self.watch.add("shuttle_association", time.perf_counter() - t0)
        if rec is None:
            return SA.empty_record(SA.NOT_EVALUATED, SA.R_COMPONENT_FAILED)
        return rec

    def _attribution_for(self, players, rackets, fr, is_cut):
        """
        One player-racket attribution slot per player record, in the same order.

        FAILURE ISOLATION. A raise inside the attributor degrades this ONE field to an explicit
        null per player - it never drops a player, never drops a racket, never touches tracker
        state, never modifies the association or the pose, and never stops the frame. This layer
        has no authority to corrupt perception output, and returning `[None] * n` rather than a
        partial list is what makes that structural rather than hoped for.
        """
        if self.attribution is None:
            return [S.ATTRIBUTION_OMITTED] * len(players)
        t0 = time.perf_counter()
        recs, _st = self._guard(
            "player_racket_attribution",
            lambda: self.attribution.attribute(
                players, rackets, fr.index, shot_id=self.tracker.shot_id,
                is_shot_boundary=bool(is_cut)), None)
        self.watch.add("player_racket_attribution", time.perf_counter() - t0)
        if recs is None or len(recs) != len(players):
            return [None] * len(players)
        return list(recs)

    def _event_attribution_for(self, contact_event, players, fr):
        """
        The frame's single contact-event attribution record.

        Consumes the contact event candidate and the player-racket layer's temporal evidence.
        A guard trip degrades to an UNAVAILABLE record naming the failure, never to an
        attribution.
        """
        from src.components import player_racket_attribution as PRA
        t0 = time.perf_counter()
        rec, _st = self._guard(
            "contact_event_attribution",
            lambda: self.event_attribution.attribute(
                contact_event, self.attribution, players), None)
        self.watch.add("contact_event_attribution", time.perf_counter() - t0)
        if rec is None:
            return PRA.empty_event_record(
                PRA.UNAVAILABLE, [PRA.CE_COMPONENT_FAILED, PRA.CE_NOT_A_VERIFIED_HITTER],
                self.event_attribution_cfg["policy_version"], enabled=True,
                mode=self.event_attribution_cfg["mode"],
                action=self.event_attribution_cfg["action"])
        return rec

    @staticmethod
    def _player_record(t, court_pos, pose=S.POSE_OMITTED,
                       identity=S.IDENTITY_OMITTED,
                       racket_association=S.ASSOCIATION_OMITTED,
                       player_racket_attribution=S.ATTRIBUTION_OMITTED):
        x1, y1, x2, y2 = [float(v) for v in t.bbox]
        prov = S.TRACKER_PROVENANCE.get(t.detection_source, S.PREDICTED)
        return S.make_player(
            local_track_id=int(t.track_id),
            bbox=(x1, y1, x2, y2),
            # a Kalman prediction carries NO detector confidence, by invariant
            confidence=(None if prov == S.PREDICTED else t.detector_confidence),
            provenance=prov,
            confirmed=(t.state.value == "confirmed"),
            court_position=court_pos,
            foot_image_xy=((x1 + x2) / 2.0, y2),
            frames_since_seen=int(t.time_since_update),
            track_age_frames=int(t.age),
            frames_since_real_detection=int(t.frames_since_real_detection),
            # True / False / None(unknown - no court evidence). Never coerced to a bool:
            # "not classified" and "classified as a non-player" are different facts.
            is_player=PlayerTrackerComponent.classification(t),
            court_half=t.court_half,
            pose=pose,
            identity=identity,
            racket_association=racket_association,
            player_racket_attribution=player_racket_attribution)
