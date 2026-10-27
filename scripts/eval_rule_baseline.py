"""
Re-measure the EXISTING rule-based contact layer under the repo's CALIBRATED config.

    .venv313/Scripts/python.exe scripts/eval_rule_baseline.py

WHY THIS RUN EXISTS
    The 27% figure in `reports/stroke_rally_integration_report.md` was produced with the
    contact thresholds hardcoded in `scripts/run_stroke_rally_integration.py`, which were
    copied from `EXPERIMENTAL_FULL_STACK_CONFIG.yaml`. Those are NOT the repository's
    calibrated values. The differences are large and all in the direction of suppressing
    detections:

        proximity threshold        0.08  ran   vs  0.586  calibrated   7.3x tighter
        direction change (deg)     35.0  ran   vs  140.1  calibrated   4.0x stricter
        speed change              0.45   ran   vs  0.989  calibrated   2.2x stricter
        confounder containment    0.6    ran   vs  1.0    calibrated
        confounder rel-motion     0.35   ran   vs  0.025  calibrated   14x wider rejector
        dedup window (frames)     5      ran   vs  6      calibrated
        max group frames          64 (default) vs  29     calibrated

    So "27%" could be an artefact of the configuration rather than a property of the detector,
    and until that is separated the comparison against a learned detector means nothing. This
    script runs the SAME component, unmodified, under both configurations on the SAME cached
    perception records, and reports both.

    The calibrated values are read from `CONTACT_DETECTION_MODEL.json` -> `selected_config`,
    which `CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json` records as locked. They are not
    retyped here, so this script cannot disagree with the lock.

NOTHING IN THE RULE-BASED LAYER IS MODIFIED
    `src/components/contact_detection.py` and `src/components/contact_event_segmentation.py`
    are imported and driven exactly as `src/unified_pipeline.py` drives them. The only thing
    that changes between arms is the config dict.

TWO METRICS, BECAUSE THE ORIGINAL ONE IS A COUNT RATIO
    The published 27% is `detected_events / annotated_contacts` with NO frame matching - the
    integration report states that none of the 12 detected frames coincided with an annotated
    frame. Reporting only a matched-pairs recall here would be comparing two different
    quantities, so both are reported for every arm:

        count_ratio       events / annotated contacts, the original protocol, reproduced
        matched recall    one-to-one greedy matching within +-5 frames, the protocol every
                          learned-detector number in this project uses

    A count ratio can exceed 1.0 and can be high while every event is in the wrong place. It
    is reported because it is what the earlier number was, not because it is a good metric.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

OUT_DIR = os.path.join(ROOT, "outputs", "contact_eval")
CACHE = os.path.join(
    ROOT, "outputs", "integration",
    "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF"
    "_perception_cache.json")
UNSEEN_VIDEO = "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF"

# Verbatim from `scripts/run_stroke_rally_integration.py::build_config`, which is what
# produced the published 27%. Nested, because that is the shape it is written in there.
RAN_NESTED = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "proximity": {"threshold": 0.08},
    "temporal": {"pre_frames": 3, "post_frames": 3, "max_gap_frames": 2},
    "trajectory": {"direction_change_threshold": 35.0, "speed_change_threshold": 0.45},
    "dedup": {"window_frames": 5},
    "confounder_guard": {"containment_min": 0.6, "max_relative_motion_norm": 0.35},
}
# The segmentation block is identical in both arms: only the DETECTOR config is in question.
SEG_NESTED = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "grouping": {"max_gap_frames": 3, "max_event_duration_frames": 20},
    "support": {"min_support_count": 2},
}


def locked_detector_config() -> dict:
    """The calibrated operating point, read from the lock rather than retyped."""
    with io.open(os.path.join(ROOT, "CONTACT_DETECTION_MODEL.json"), encoding="utf-8") as f:
        return dict(json.load(f)["selected_config"])


def resolve(detector_nested: dict, which: str) -> dict:
    """
    Push a nested block through the repo's own resolver, so it is validated the same way.

    Both blocks are always supplied together: the segmentation resolver deliberately refuses to
    be enabled while `contact_detection` is not, because with the detector off it would consume
    nothing and publish NONE forever. That cross-check is a real guard and is honoured rather
    than bypassed.
    """
    from src.config_validation import (resolve_contact_detection_config,
                                       resolve_contact_event_segmentation_config)
    whole = {"contact_detection": detector_nested,
             "contact_event_segmentation": SEG_NESTED}
    if which == "detector":
        return resolve_contact_detection_config(whole)
    return resolve_contact_event_segmentation_config(whole)


# ==================================================================== the replay
def replay(records: Sequence[dict], det_cfg: dict, seg_cfg: dict, video_id: str,
           frame_wh) -> Dict[str, Any]:
    """
    Drive the real detector and the real segmenter over cached perception records.

    Mirrors `src/unified_pipeline.py` lines ~1208-1213 exactly: the same argument names, the
    same objects out of the same record fields, and the segmenter fed from the detector's
    `last_observation`. The cached `rackets` are the identical dicts the live pipeline passed
    in, so this replay is not an approximation of the live path.
    """
    from src.components.contact_detection import ContactDetector
    from src.components.contact_event_segmentation import ContactEventSegmenter

    det = ContactDetector(det_cfg, video_id=video_id, frame_wh=frame_wh)
    seg = ContactEventSegmenter(seg_cfg, video_id=video_id,
                                upstream_policy_version=det.policy.policy_version)
    det_events: List[dict] = []
    seg_events: List[dict] = []
    for r in records:
        fi = r.get("frame_index")
        ts = r.get("timestamp_seconds")
        shot = r.get("shot") or {}
        drec = det.observe(
            frame_index=fi, timestamp=ts,
            shuttle=r.get("shuttle"), rackets=r.get("rackets") or [],
            shuttle_status=(r.get("diagnostics") or {}).get("shuttle_status", "ok"),
            withheld_upstream=False,
            shot_id=shot.get("shot_id"), is_shot_boundary=bool(shot.get("is_boundary")),
            players=r.get("players"))
        if drec["status"] != "NONE":
            det_events.append(drec)
        srec = seg.segment(det.last_observation, frame_index=fi, timestamp=ts,
                           shot_id=shot.get("shot_id"),
                           is_shot_boundary=bool(shot.get("is_boundary")),
                           upstream_enabled=True)
        if srec["status"] != "NONE":
            seg_events.append(srec)
    # The tail matters: an event still open at the end has no later frame to be published on,
    # and dropping it would understate recall by exactly one event.
    det_events.extend(det.flush())
    seg_events.extend(seg.flush())

    POS = ("CANDIDATE", "HIGH_EVIDENCE")
    det_pos = sorted({int(e["frame_index"]) for e in det_events
                      if str(e.get("status")) in POS})
    # The published 27% came from the SEGMENTER's record, matched on "CANDIDATE" in the
    # status string and using `peak_frame`. Reproduced exactly.
    seg_pos = sorted({int(e["peak_frame"]) for e in seg_events
                      if "CANDIDATE" in str(e.get("status", "")).upper()
                      and e.get("peak_frame") is not None})
    return {
        "detector_stats": det.stats(),
        "segmenter_stats": seg.stats(),
        "detector_positive_frames": det_pos,
        "segmenter_candidate_frames": seg_pos,
        "detector_event_count": len(det_pos),
        "segmenter_event_count": len(seg_pos),
    }


def score(pred_frames: Sequence[int], truth_frames: Sequence[int], tolerance: int,
          fps: float = 30.0) -> Dict[str, Any]:
    """Both metrics for one arm: the original count ratio and matched-pairs P/R/F1."""
    from src.contact.evaluate import match_events, temporal_error_stats
    m = match_events(list(truth_frames), list(pred_frames), tolerance)
    n_truth = max(1, len(truth_frames))
    return {
        "annotated_contacts": len(truth_frames),
        "predicted_events": len(pred_frames),
        # THE ORIGINAL PROTOCOL. A ratio of counts with no matching at all; it is what "27%"
        # was, and it is reported so the comparison is like for like.
        "count_ratio": round(len(pred_frames) / n_truth, 6),
        "count_ratio_note": ("events / annotated contacts, NO frame matching. This is the "
                            "protocol the published 27% used."),
        "tp": m["tp"], "fp": m["fp"], "fn": m["fn"],
        "precision": m["precision"], "recall": m["recall"], "f1": m["f1"],
        "tolerance_frames": tolerance,
        "temporal_error": temporal_error_stats(m["matches"], fps),
        "exact_frame_hits": sum(1 for x in m["matches"] if x["abs_error"] == 0),
    }


def learned_arm(records: Sequence[dict], video_id: str, fps: float,
                tolerance: int, truth: Sequence[int]) -> Dict[str, Any]:
    """
    The learned detector on the IDENTICAL cached perception records.

    This is the end-to-end path, not the annotation-corpus path: pose and shuttle come from
    the live detectors via `perception_to_evidence`, exactly as they do for the rule-based
    arms. Any difference against the annotation-corpus evaluation is the cost of live
    perception, and is reported rather than smoothed over.
    """
    from src.contact import detect as CDET
    from src.stroke.court_frame import load_court_frame

    ckpt = os.path.join(ROOT, "outputs", "contact_models",
                        "contact_offline_h15_tcn_E_full.pt")
    d = CDET.ContactDetector.load(ckpt, expect_mode="offline")
    poses, shuttle, valid = CDET.perception_to_evidence(records)
    court = load_court_frame(video_id)
    frames = [r["frame_index"] for r in records]
    out = d.detect_video(video_id, court, poses, shuttle, valid, fps,
                         (min(frames), max(frames)))
    pred = [e["frame"] for e in out["events"]]
    s = score(pred, truth, tolerance, fps)
    s["threshold"] = out["threshold"]
    s["evidence_source"] = "live perception records via perception_to_evidence"
    s["frames_scored"] = out["frames_scored"]
    s["association_method"] = out.get("association_method")
    s["side_accuracy_note"] = ("measured in the contact evaluation, not here; this arm "
                              "exists to compare DETECTION on identical evidence")
    s["predicted_frames"] = pred
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--video-id", default=UNSEEN_VIDEO)
    ap.add_argument("--tolerance", type=int, default=5)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out", default=os.path.join(OUT_DIR, "rule_baseline_recheck.json"))
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    if not os.path.exists(a.cache):
        raise SystemExit(
            f"no perception cache at {a.cache}\n"
            f"Run `python scripts/run_stroke_rally_integration.py --no-render` first; it "
            f"writes the cache this script replays.")
    with io.open(a.cache, encoding="utf-8") as fh:
        doc = json.load(fh)
    records = doc["records"]
    frames = [r["frame_index"] for r in records]
    lo, hi = min(frames), max(frames)
    print(f"cache: {len(records)} records, frames {lo}-{hi}")

    from src.rally import rally_corpus_loader as RC
    truth = sorted(c["contact_frame"] for c in RC.load_contacts("BFMD", a.video_id)
                   if lo <= c["contact_frame"] <= hi)
    print(f"annotated contacts in window: {len(truth)}")

    # frame size: not carried on the records, so taken from the video itself
    frame_wh = (1280, 720)
    try:
        import cv2
        cap = cv2.VideoCapture(os.path.join(ROOT, "dataset", "BFMD_data", "videos",
                                            f"{a.video_id}.mp4"))
        if cap.isOpened():
            frame_wh = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                        int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        cap.release()
    except Exception:
        pass
    print(f"frame size: {frame_wh[0]}x{frame_wh[1]}")

    seg_cfg = resolve(RAN_NESTED, "segmentation")
    arms: Dict[str, Any] = {}

    # ---- arm 1: exactly what produced the published 27%
    print("\n[1/3] rule-based, UNCALIBRATED config (reproduces the published run)")
    ran_cfg = resolve(RAN_NESTED, "detector")
    r1 = replay(records, ran_cfg, seg_cfg, a.video_id, frame_wh)
    arms["rule_uncalibrated"] = {
        "config": {k: ran_cfg[k] for k in sorted(ran_cfg) if k != "parameter_evidence_class"},
        "config_source": ("scripts/run_stroke_rally_integration.py::build_config, copied "
                          "from EXPERIMENTAL_FULL_STACK_CONFIG.yaml"),
        "detector_only": score(r1["detector_positive_frames"], truth, a.tolerance, a.fps),
        "detector_plus_segmenter": score(r1["segmenter_candidate_frames"], truth,
                                         a.tolerance, a.fps),
        "detector_positive_frames": r1["detector_positive_frames"],
        "segmenter_candidate_frames": r1["segmenter_candidate_frames"],
        "gate_reason_counts": r1["detector_stats"]["reason_counts"],
        "window_status_counts": r1["detector_stats"]["window_status_counts"],
        "evidence_available": r1["detector_stats"]["evidence_available"],
        "starved_terms": r1["detector_stats"]["starved_terms"],
    }
    print(f"      detector events {r1['detector_event_count']}, "
          f"+segmenter {r1['segmenter_event_count']}, "
          f"count ratio {arms['rule_uncalibrated']['detector_plus_segmenter']['count_ratio']}, "
          f"matched recall "
          f"{arms['rule_uncalibrated']['detector_plus_segmenter']['recall']}")

    # ---- arm 2: the repository's own locked operating point
    print("\n[2/3] rule-based, CALIBRATED locked config")
    cal_flat = locked_detector_config()
    r2 = replay(records, cal_flat, seg_cfg, a.video_id, frame_wh)
    arms["rule_calibrated"] = {
        "config": dict(cal_flat),
        "config_source": "CONTACT_DETECTION_MODEL.json::selected_config (locked)",
        "detector_only": score(r2["detector_positive_frames"], truth, a.tolerance, a.fps),
        "detector_plus_segmenter": score(r2["segmenter_candidate_frames"], truth,
                                         a.tolerance, a.fps),
        "detector_positive_frames": r2["detector_positive_frames"],
        "segmenter_candidate_frames": r2["segmenter_candidate_frames"],
        "gate_reason_counts": r2["detector_stats"]["reason_counts"],
        "window_status_counts": r2["detector_stats"]["window_status_counts"],
        "evidence_available": r2["detector_stats"]["evidence_available"],
        "starved_terms": r2["detector_stats"]["starved_terms"],
    }
    print(f"      detector events {r2['detector_event_count']}, "
          f"+segmenter {r2['segmenter_event_count']}, "
          f"count ratio {arms['rule_calibrated']['detector_plus_segmenter']['count_ratio']}, "
          f"matched recall "
          f"{arms['rule_calibrated']['detector_plus_segmenter']['recall']}")

    # ---- arm 3: the learned detector on the identical evidence
    print("\n[3/3] learned detector on the SAME cached perception records")
    arms["learned"] = learned_arm(records, a.video_id, a.fps, a.tolerance, truth)
    print(f"      events {arms['learned']['predicted_events']}, "
          f"count ratio {arms['learned']['count_ratio']}, "
          f"matched recall {arms['learned']['recall']}, "
          f"precision {arms['learned']['precision']}")

    report = {
        "what_this_measures": (
            "whether the rule-based contact layer's low recall is an artefact of the "
            "uncalibrated configuration it was run with, or a property of the detector"),
        "video_id": a.video_id,
        "video_is_held_out": True,
        "window": {"frame_range": [lo, hi], "frames": len(records)},
        "annotated_contacts_in_window": len(truth),
        "annotated_contact_frames": truth,
        "tolerance_frames": a.tolerance,
        "evidence_source": ("one shared cached perception run; all three arms consume the "
                            "identical records, so a difference between arms is a "
                            "difference in the contact layer and nothing else"),
        "components_modified": [],
        "arms": arms,
        "segmentation_config": {k: v for k, v in seg_cfg.items()
                                if k != "parameter_evidence_class"},
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)

    print("\n" + "=" * 78)
    hdr = (f"{'arm':<34}{'events':>8}{'ratio':>8}{'recall':>8}{'prec':>8}{'F1':>8}"
           f"{'exact':>7}")
    print(hdr)
    print("-" * len(hdr))
    for name, key in (("rule uncalibrated (det only)", ("rule_uncalibrated", "detector_only")),
                      ("rule uncalibrated (+segmenter)",
                       ("rule_uncalibrated", "detector_plus_segmenter")),
                      ("rule CALIBRATED (det only)", ("rule_calibrated", "detector_only")),
                      ("rule CALIBRATED (+segmenter)",
                       ("rule_calibrated", "detector_plus_segmenter"))):
        s = arms[key[0]][key[1]]
        print(f"{name:<34}{s['predicted_events']:>8}{s['count_ratio']:>8.3f}"
              f"{s['recall']:>8.3f}{s['precision']:>8.3f}{s['f1']:>8.3f}"
              f"{s['exact_frame_hits']:>7}")
    s = arms["learned"]
    print(f"{'LEARNED tcn h15 (same records)':<34}{s['predicted_events']:>8}"
          f"{s['count_ratio']:>8.3f}{s['recall']:>8.3f}{s['precision']:>8.3f}"
          f"{s['f1']:>8.3f}{s['exact_frame_hits']:>7}")
    print("=" * 78)
    print(f"\nwrote {os.path.relpath(a.out, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
