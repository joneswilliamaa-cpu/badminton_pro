"""
End-to-end player perception: video -> stable player IDs -> per-frame JSON.

VIDEO -> FRAME READER -> PERSON RF-DETR -> DETECTION FILTER -> TRACKER
      -> TRACK MANAGEMENT -> COURT ASSOCIATION -> PERCEPTION JSON

Per-stage timing is collected inline rather than by a separate profiling run, so the
benchmark numbers describe the code that actually produced the output rather than a
lookalike. GPU stages are synchronised before the clock is read; without that, CUDA's
asynchronous launch would attribute detector time to whatever ran next.

Batching note
    The detector and the court model both want batches, but the tracker is strictly
    sequential — frame N's association depends on frame N-1's state. So frames are
    processed in chunks: detect + court-infer the whole chunk on GPU, then walk the
    chunk one frame at a time through the tracker on CPU.
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter

import cv2
import numpy as np
import torch

from .court_mapper import CourtMapper
from .detection_recovery import RecoveryGate
from .identity_continuity import IdentityContinuityAnalyzer
from .shot_boundary import ShotBoundaryDetector
from .player_filter import PlayerFilter, is_player
from .person_detector import PersonDetector
from .schemas import (EventType, FrameRecord, PlayerRecord, TrackState,
                      to_jsonable)
from .tracker import ByteTrackCourt


class Stopwatch:
    def __init__(self):
        self.t = Counter()
        self.n = Counter()

    def add(self, key, dt):
        self.t[key] += dt
        self.n[key] += 1

    def summary(self, frames):
        return {k: {"total_s": round(self.t[k], 4),
                    "ms_per_frame": round(1000.0 * self.t[k] / max(frames, 1), 3),
                    "calls": int(self.n[k])} for k in sorted(self.t)}


def _sync(device):
    if device == "cuda":
        torch.cuda.synchronize()


class PerceptionPipeline:
    def __init__(self, cfg, chunk=8, fp16=True, enable_recovery=None):
        self.cfg = cfg
        if enable_recovery is None:
            enable_recovery = cfg.get("detection_recovery", {}).get("enabled", False)
        self.enable_recovery = bool(enable_recovery)
        self.chunk = int(chunk)
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.detector = PersonDetector(cfg, fp16=fp16, batch=chunk)
        self.court = CourtMapper(os.path.join(here, cfg["court"]["checkpoint"]),
                                 cfg, device=self.device)
        gate = RecoveryGate(cfg) if self.enable_recovery else None
        self.tracker = ByteTrackCourt(cfg, court_mapper=self.court, recovery=gate)
        self.shots = ShotBoundaryDetector(cfg)
        # CPU-only observer; created in run() once the frame size and fps are known
        self.continuity = None
        self.pfilter = PlayerFilter(cfg)
        self.watch = Stopwatch()

    def run(self, video, start=0.0, seconds=0.0, stride=1, on_frame=None):
        from streamlit_app.services import video_eligibility_service as VE
        VE.require(video)
        cap = cv2.VideoCapture(video)
        if not cap.isOpened():
            raise SystemExit(f"cannot open {video}")
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if start > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(start * fps))
        want = int(seconds * fps) if seconds > 0 else total

        # the gap-scaled ID-switch court criterion needs the real frame rate
        self.tracker.fps = float(fps) / max(stride, 1)
        if self.cfg.get("identity_continuity", {}).get("enabled", False):
            self.continuity = IdentityContinuityAnalyzer(
                self.cfg, (W, H), float(fps) / max(stride, 1))

        if self.device == "cuda":
            torch.cuda.reset_peak_memory_stats()

        # BASELINE A is captured during the SAME pass as B/NEW so all three describe
        # identical frames; recomputing it in a separate run would risk a different
        # decode path or frame alignment.
        raw_stats = []
        records, chunk_frames, chunk_meta = [], [], []
        prev_player_count = None
        read = 0
        t_start = time.perf_counter()

        def process_chunk():
            nonlocal prev_player_count
            if not chunk_frames:
                return
            t0 = time.perf_counter()
            small = [self.detector.preprocess(f) for f in chunk_frames]
            self.watch.add("preprocess_person", time.perf_counter() - t0)

            t0 = time.perf_counter()
            det_batches = self.detector.detect_batch(small, (W, H))
            _sync(self.device)
            self.watch.add("detector_inference", time.perf_counter() - t0)

            t0 = time.perf_counter()
            court_in = [self.court.preprocess(f) for f in chunk_frames]
            self.watch.add("preprocess_court", time.perf_counter() - t0)

            t0 = time.perf_counter()
            court_out = self.court.infer_batch(court_in, (W, H))
            _sync(self.device)
            self.watch.add("court_inference", time.perf_counter() - t0)

            for k, (frame, idx) in enumerate(chunk_meta):
                dets = det_batches[k]
                cf = court_out[k]

                hi_thr = self.cfg["tracker"]["high_confidence_threshold"]
                hi_dets = [d for d in dets if d.confidence >= hi_thr]
                n_in = 0
                if cf.valid:
                    from .court_mapper import inside_court
                    m = self.cfg["player_filter"]["court_margin_m"]
                    n_in = sum(1 for d in hi_dets
                               if inside_court(cf.image_to_court(d.foot_xy), m))
                raw_stats.append({"frame_index": int(idx),
                                  "court_valid": bool(cf.valid),
                                  "high_conf_total": len(hi_dets),
                                  "high_conf_in_court": int(n_in),
                                  "all_detections": len(dets)})

                t0 = time.perf_counter()
                is_cut, cut_dist = self.shots.feed(frame, idx)
                self.watch.add("shot_boundary", time.perf_counter() - t0)

                t0 = time.perf_counter()
                n_rec_before = len(self.tracker.recovery_events)
                tracks = self.tracker.update(dets, idx, cf, is_shot_boundary=is_cut)
                dt = time.perf_counter() - t0
                # recovery runs inside the tracker update; attribute its share by the
                # frames on which it actually did work, so the two are not conflated
                if len(self.tracker.recovery_events) > n_rec_before:
                    self.watch.add("detection_recovery", dt * 0.5)
                    self.watch.add("tracker_update", dt * 0.5)
                else:
                    self.watch.add("tracker_update", dt)

                t0 = time.perf_counter()
                players = self.pfilter.update(tracks, cf.valid)
                self.watch.add("player_filter", time.perf_counter() - t0)

                if self.continuity is not None:
                    t0 = time.perf_counter()
                    self.continuity.observe(
                        idx, tracks, cf.valid, self.tracker.shot_id,
                        is_shot_boundary=is_cut,
                        is_dissolve=idx in set(self.shots.dissolves),
                        is_player_fn=is_player)
                    self.watch.add("identity_continuity", time.perf_counter() - t0)

                if not cf.valid:
                    self.tracker.frame_idx = idx
                    self.tracker._emit(EventType.COURT_INVALID, None,
                                       reason=cf.reason)

                t0 = time.perf_counter()
                recs = []
                for t in tracks:
                    if not (is_player(t) or self.cfg["output"]["draw_non_players"]):
                        continue
                    if t.state not in (TrackState.CONFIRMED, TrackState.LOST):
                        continue
                    x1, y1, x2, y2 = t.bbox
                    v = t.velocity_mps(fps / max(stride, 1))
                    recs.append(PlayerRecord(
                        track_id=int(t.track_id),
                        status=t.state.value,
                        bbox_xyxy=[float(x1), float(y1), float(x2), float(y2)],
                        confidence=float(t.confidence),
                        foot_image_xy=[float(v_) for v_ in t.foot_xy],
                        court_position_m=(None if t.court_xy is None
                                          else [float(t.court_xy[0]),
                                                float(t.court_xy[1])]),
                        velocity_mps=(None if v is None
                                      else [float(v[0]), float(v[1])]),
                        track_age_frames=int(t.age),
                        frames_since_seen=int(t.time_since_update),
                        detection_source=t.detection_source,
                        detector_confidence=t.detector_confidence,
                        recovery_confidence=t.recovery_confidence,
                        frames_since_real_detection=int(t.frames_since_real_detection),
                        court_half=t.court_half,
                        is_player=bool(is_player(t)),
                        player_score=float(t.player_score)))
                fr = FrameRecord(frame_index=int(idx),
                                 timestamp_sec=float(idx / fps),
                                 court=cf.to_dict(), players=recs)
                records.append(fr.to_dict())
                self.watch.add("serialization", time.perf_counter() - t0)

                n_players = sum(1 for r in recs if r.is_player)
                if prev_player_count is not None and n_players != prev_player_count:
                    self.tracker.frame_idx = idx
                    self.tracker._emit(EventType.PLAYER_COUNT_CHANGED, None,
                                       previous=int(prev_player_count),
                                       current=int(n_players))
                prev_player_count = n_players

                if on_frame is not None:
                    on_frame(frame, idx, records[-1], cf, tracks)

            chunk_frames.clear()
            chunk_meta.clear()

        while read < want:
            t0 = time.perf_counter()
            ok, frame = cap.read()
            self.watch.add("frame_read", time.perf_counter() - t0)
            if not ok:
                break
            idx = read
            read += 1
            if stride > 1 and (idx % stride):
                continue
            chunk_frames.append(frame)
            chunk_meta.append((frame, int(start * fps) + idx))
            if len(chunk_frames) >= self.chunk:
                process_chunk()
        process_chunk()
        cap.release()

        wall = time.perf_counter() - t_start
        peak_vram = (torch.cuda.max_memory_allocated() / 1e6
                     if self.device == "cuda" else 0.0)
        meta = {
            "video": os.path.abspath(video),
            "width": W, "height": H, "fps": float(fps),
            "total_frames_in_video": int(total),
            "frames_processed": len(records),
            "stride": int(stride),
            "start_sec": float(start), "seconds": float(seconds),
            "device": self.device,
            "court_checkpoint": self.cfg["court"]["checkpoint"],
            "court_trained_on": list(self.court.trained_on),
            "person_weights": self.cfg["detector"]["weights"],
            "wall_seconds": round(wall, 3),
            "fps_end_to_end": round(len(records) / max(wall, 1e-9), 3),
            "peak_vram_mb": round(peak_vram, 1),
            "stage_timing": self.watch.summary(len(records)),
            "recovery_enabled": self.enable_recovery,
            "shot_boundaries": list(self.shots.cuts),
            "dissolves": list(self.shots.dissolves),
            "n_recovery_events": len(self.tracker.recovery_events),
            "n_recovery_rejections": len(self.tracker.recovery_rejections),
        }
        return meta, records, self.tracker.events, raw_stats


def write_outputs(out_dir, meta, records, events):
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "perception.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": to_jsonable(meta), "frames": records}, f, indent=1)
    with open(os.path.join(out_dir, "tracking_events.json"), "w", encoding="utf-8") as f:
        json.dump(to_jsonable(events), f, indent=1)
