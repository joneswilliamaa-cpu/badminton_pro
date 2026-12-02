"""
Rally segmentation and match-event benchmark (SYNTHETIC_ONLY).

A stream of generated rallies (src/contact_events/synthetic_rally.py) separated by dead time with
no shuttle is passed through the dashboard's path: contact_stroke_service.analyse (production
contact TCN, then the rally block: pipeline-published rallies if present, else src.rally over
this run's contacts). Ground-truth rally = first contact (serve) to the landing frame, both
placed by the generator. Scored: rally precision / recall / F1 at temporal IoU >= tiou_min,
start/end boundary error, shot-count error per matched rally, and event ordering.

Kalman predictions play no part here: the records carry detector-provenance shuttle points only.
"""
from __future__ import annotations

import copy
import time
from typing import Dict, List

import numpy as np

from evaluation import core as C
from evaluation.metrics import temporal_metrics as TM

GAP_FRAMES = 180          # 6 s of dead time between rallies at 30 fps


def stream(n: int, rng):
    from src.contact_events import synthetic_rally as SR
    records, gt = [], []
    offset = 0
    for i in range(n):
        k = int(rng.integers(3, 8))
        f, hitter, contacts = int(rng.integers(20, 30)), int(rng.choice([1, 2])), []
        for _ in range(k):
            contacts.append((f, hitter))
            f += int(rng.integers(18, 36))
            hitter = 1 if hitter == 2 else 2
        w = SR.rally(contacts=tuple(contacts), video_id="synthetic_rally_stream")
        recs = w["records"]
        idle = copy.deepcopy(recs[-1])
        idle["shuttle"] = None
        for r in recs:
            r = copy.deepcopy(r)
            r["frame_index"] += offset
            r["timestamp_seconds"] = r["frame_index"] / w["fps"]
            records.append(r)
        gt.append({"start": contacts[0][0] + offset, "end": w["landing"]["frame"] + offset,
                   "shots": len(contacts),
                   "contacts": [c[0] + offset for c in contacts]})
        offset += len(recs)
        for _ in range(GAP_FRAMES):
            r = copy.deepcopy(idle)
            r["frame_index"] = offset
            r["timestamp_seconds"] = offset / w["fps"]
            records.append(r)
            offset += 1
    return records, gt, w


def run(cfg: Dict) -> List[Dict]:
    from src.contact_events import synthetic_rally as SR
    from streamlit_app.services import contact_stroke_service as CSS
    rc = cfg["rally"]
    rng = np.random.default_rng(int(cfg["seed"]) + 7)
    records, gt, w = stream(int(rc["rallies"]), rng)
    bundle = CSS.ModelBundle().load()
    t0 = time.perf_counter()
    res = CSS.analyse(bundle, records, SR.analysis(w))
    secs = time.perf_counter() - t0
    block = res.get("rally") or {}
    rows = block.get("rallies") or []
    pred = [(r["start_frame"], r["end_frame"]) for r in rows
            if r.get("start_frame") is not None and r.get("end_frame") is not None]
    seg = TM.match_segments([(g["start"], g["end"]) for g in gt], pred, float(rc["tiou_min"]))
    shot_err = []
    if gt and pred:
        m = np.array([[TM.tiou((g["start"], g["end"]), p) for p in pred] for g in gt])
        from scipy.optimize import linear_sum_assignment
        cost = np.where(m >= rc["tiou_min"], 1 - m, 1e9)
        ri, ci = linear_sum_assignment(cost)
        for a, b in zip(ri, ci):
            if cost[a, b] < 1e9:
                shot_err.append(rows[b]["stroke_count"] - gt[a]["shots"])
    starts = [r["start_frame"] for r in rows if r.get("start_frame") is not None]
    ordered = all(a <= b for a, b in zip(starts, starts[1:]))
    overlaps = sum(1 for a, b in zip(pred, pred[1:]) if b[0] < a[1])
    metrics = {"gt_rallies": len(gt), "predicted_rallies": len(rows),
               "rally_source": block.get("source"), "rally_message": block.get("message"),
               "precision": seg["precision"], "recall": seg["recall"], "f1": seg["f1"],
               "tiou_min": rc["tiou_min"], "mean_tiou": seg["mean_tiou"],
               "mean_start_error_frames": seg["mean_start_error"],
               "mean_end_error_frames": seg["mean_end_error"],
               "shot_count_error_mean": float(np.mean(shot_err)) if shot_err else None,
               "shot_count_exact_rallies": sum(1 for e in shot_err if e == 0),
               "events_in_time_order": ordered, "overlapping_predicted_rallies": overlaps,
               "rally_winner": "NOT_IMPLEMENTED: no layer observes a point outcome "
                               "(winner_predicted is always None)",
               "gt_contacts": sum(g["shots"] for g in gt),
               "detected_contacts": len((res.get("contact") or {}).get("events") or []),
               "seconds": round(secs, 2)}
    ck = C.checkpoint_sha("rt.contact-detector")
    rec = C.new_record("rally_segmentation", model_id="rt.contact-detector",
                       model_sha256=ck["disk_sha256"], config=dict(rc, gap_frames=GAP_FRAMES),
                       dataset_id="synthetic:synthetic_rally_stream",
                       dataset_provenance="SYNTHETIC_GENERATED (src/contact_events/synthetic_rally.py)",
                       data_kind="SYNTHETIC", ground_truth_version=SR.GENERATOR_VERSION)
    rec["metrics"] = metrics
    rec["frame_count"] = len(records)
    rec["resolution"] = list(SR.FRAME_WH)
    rec["processing_seconds"] = round(secs, 2)
    rec["failure_count"] = overlaps + (0 if ordered else 1)
    rec["limitations"] = [
        "generated rallies with clean dead time; real between-rally footage (walking, "
        "replays, crowd) is NOT represented",
        "rally boundaries depend on contacts, so contact recall caps rally recall",
        "real rally accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA"]
    rec["evidence"] = ["streamlit_app/services/contact_stroke_service.py:_rally_block",
                       "src/rally/segmenter.py"]
    C.decide(rec, "SYNTHETIC_ONLY")
    return [rec]
