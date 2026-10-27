"""
BLIND inference for one locked event. Receives an InferenceEvent (event id, video, contact frame,
hitter side) and NOTHING else - this module never opens the ground-truth file.

Path (the training corpus' own, unchanged):
    unified perception, fresh state, span contact-55..contact+55 (the 5B/5F per-event path)
    -> phase5b_serve_seed.qc_one with the HUMAN contact (the Phase 5C contact policy)
    -> phase5c_qc.contact_local_quad + refine (the Phase 5E sequence)
    -> [31, 104] window from the unchanged WindowBuilder, missing evidence masked
    -> src/stroke_multimodal/input_adapter.make_sample (canonical sample, racket stream)
    -> the frozen predictor (src/stroke_alternatives registry, common predict interface)
A window that fails QC is INSUFFICIENT_EVIDENCE - never padded, never classified.
"""
from __future__ import annotations

import gzip
import json
import os
import sys
import time
from typing import Dict

import numpy as np

from src.external_validation import common as K
from src.external_validation.annotation import InferenceEvent

if K.ROOT not in sys.path:
    sys.path.insert(0, K.ROOT)
for _p in (os.path.join(K.ROOT, "scripts"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SPAN = 55
SIDE = {"far": "top", "near": "bottom"}


def perception_path(event_id: str) -> str:
    return os.path.join(K.PERCEPTION_DIR, event_id + ".json.gz")


def perceive(pipe, ev: InferenceEvent, video_path: str) -> Dict:
    """Fresh-state perception of the event's span (cached; atomic write)."""
    out = perception_path(ev.event_id)
    if os.path.exists(out):
        return {"cached": True, "path": out}
    import cv2
    from player_tracking.schemas import to_jsonable
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.release()
    lo, hi = max(0, ev.contact_frame - SPAN), ev.contact_frame + SPAN
    pipe.cfg["video"]["start_sec"] = lo / fps
    pipe.cfg["video"]["seconds"] = (hi - lo + 1) / fps
    recs = []
    t0 = time.perf_counter()
    pipe.run(video_path, on_record=recs.append)
    secs = time.perf_counter() - t0
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with gzip.open(out + ".part", "wt", encoding="utf-8") as fh:
        json.dump({"event_id": ev.event_id, "span": [lo, hi], "fps": fps, "seconds": secs,
                   "records": to_jsonable(recs)}, fh)
    os.replace(out + ".part", out)
    return {"cached": False, "path": out, "seconds": round(secs, 1)}


def candidate(ev: InferenceEvent, video_rel: str) -> Dict:
    """The candidate dict qc_one expects - label fields deliberately empty (blind)."""
    return {"event_id": ev.event_id, "dataset": "EXTERNAL_VALIDATION",
            "target": "external_blind", "video_id": ev.validation_video_id,
            "source_label": None, "proposed_class": None, "label_basis": "BLIND",
            "side_source": "HUMAN", "source_player": None,
            "provenance": {"video_path": video_rel}, "contact_annotation": None,
            "interval": None, "video_path": video_rel,
            "search": [ev.contact_frame - 3, ev.contact_frame + 3],
            "side": SIDE[ev.hitter_side], "clip_starts_at_contact": False,
            "label_consistency": None}


def window(ev: InferenceEvent, video_rel: str) -> Dict:
    """QC + features through the frozen training path. Returns {'X': [31,104] | None, 'qc': rec}."""
    import phase5b_serve_seed as S
    import phase5c_qc as Q5C
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)          # as scripts/phase5f_qc.names()
    c = candidate(ev, video_rel)
    old = S.perc_path
    try:
        S.perc_path = lambda _c: perception_path(ev.event_id)
        rec = S.qc_one(c, False, FB, names,
                       human={"contact_frame": ev.contact_frame,
                              "annotator_id": "HUMAN (external validation)"})
        X = rec.pop("_X", None)
        quad = Q5C.contact_local_quad(c, rec) if rec["qc_status"] != "REJECTED" else None
        rec = Q5C.refine(rec, c, quad)
    finally:
        S.perc_path = old
    ready = rec["qc_status"] != "REJECTED" and X is not None and rec.get("feature_complete")
    return {"X": np.asarray(X, np.float32) if ready else None, "qc": rec}


def sample(ev: InferenceEvent, X: np.ndarray, qc: Dict):
    from src.stroke_multimodal import config as C, input_adapter as IA
    with gzip.open(perception_path(ev.event_id), "rt", encoding="utf-8") as fh:
        recs = json.load(fh)["records"]
    by_f = {r["frame_index"]: r for r in recs if isinstance(r.get("frame_index"), int)}
    meta = {"event_id": ev.event_id, "contact_frame": ev.contact_frame,
            "window": [ev.contact_frame - C.PRE, ev.contact_frame + C.POST],
            "side": SIDE[ev.hitter_side], "class": None, "hitter": None,
            "canonical_video": ev.validation_video_id, "match_id": None}
    if X.shape != (C.WINDOW, C.N_FEATURES):
        raise ValueError("window %s is not [31, 104]" % (X.shape,))
    return IA.make_sample(X, meta, by_f, C.feature_schema()["names"])


def evidence_summary(s, qc: Dict) -> Dict:
    return {"engineered_measured_fraction": round(float(np.mean(s.engineered_mask)), 3),
            "pose_measured_fraction": round(float(np.mean(s.pose_mask)), 3),
            "shuttle_measured_frames": int(s.shuttle_mask[:, 0].sum()),
            "racket_measured_frames": int(s.racket_mask[:, 0].sum()),
            "evidence": dict(s.evidence),
            "court_frame_distance": qc.get("court_frame_distance"),
            "player_track_quality": qc.get("player_track_quality"),
            "shuttle_track": qc.get("shuttle_track"),
            "automatic_contact_suggestion": qc.get("automatic_suggestion"),
            "contact_estimate": qc.get("contact_estimate")}


def infer(ev: InferenceEvent, video_rel: str, predictor, pipe, model_sha: str,
          fingerprint: str) -> Dict:
    p = perceive(pipe, ev, os.path.join(K.ROOT, video_rel))
    w = window(ev, video_rel)
    qc = w["qc"]
    base = {"event_id": ev.event_id, "validation_video_id": ev.validation_video_id,
            "contact_frame": ev.contact_frame, "hitter_side": ev.hitter_side,
            "contact_source": "HUMAN", "qc_status": qc.get("qc_status"),
            "rejection_reason": qc.get("rejection_reason"),
            "rejection_detail": qc.get("rejection_detail"),
            "pipeline_fingerprint": fingerprint, "model_sha256": model_sha,
            "perception_seconds": p.get("seconds")}
    if w["X"] is None:
        return dict(base, status="INSUFFICIENT_EVIDENCE", predicted_class=None,
                    confidence=None, probabilities=None, review_state=None,
                    feature_valid=False)
    s = sample(ev, w["X"], qc)
    out = predictor.predict(s)
    return dict(base, status="PREDICTED", feature_valid=True,
                predicted_class=out["candidate_class"], decided_class=out["stroke_class"],
                confidence=out["confidence"], probabilities=out["probabilities"],
                review_state=out["review_state"], review_reasons=out["review_reasons"],
                model_version=out["model_version"], **{"window_evidence": evidence_summary(s, qc)})
