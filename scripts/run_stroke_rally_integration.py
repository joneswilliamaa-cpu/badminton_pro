"""
END-TO-END INTEGRATION TEST (Phase 16).

    existing detections -> existing tracking -> existing pose -> existing shuttle
    trajectory -> existing contact detection -> NEW stroke classifier -> NEW rally segmenter

On a video the stroke model was never trained on, and never validated against either: the
BFMD entry in `badminton_dataset/unified/splits/unseen_video_test.txt`.

WHAT IS ACTUALLY RUN
    The real perception stack, from the real video file, through
    `src.unified_pipeline.UnifiedPerceptionPipeline`. No perception component is modified,
    reconfigured for accuracy, or replaced by annotation data. The contact layers are
    ENABLED, which requires the experimental pipeline mode - in the shipped production
    config they are disabled and `mode: production` is refused, so an experimental run is
    the only way to obtain a detected contact at all. That is recorded, not glossed.

WHY A BOUNDED WINDOW
    The unseen match is 159,600 frames. The window is chosen to contain whole annotated
    rallies so a boundary can be scored, and its bounds come from the ANNOTATION, not from
    looking at the output.

TWO CONTACT ARMS, REPORTED SEPARATELY
    detected   contacts from the pipeline's own contact layer. This is the honest
               end-to-end number and it is the one that matters.
    annotated  contacts from the corpus, same window, same everything else. This isolates
               how much of any end-to-end loss is the contact layer versus the two new
               components.
    Pooling them would hide which link failed.

OUTPUTS
    outputs/integration/<video>_integration.json   every record and metric
    outputs/integration/<video>_annotated.mp4      the annotated video Phase 16 asks for
"""
from __future__ import annotations

import argparse
import collections
import copy
import datetime
import io
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

OUT_DIR = os.path.join(HERE, "outputs", "integration")
INTEGRATION_VERSION = "stroke_rally_integration/1"

UNSEEN_VIDEO = "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF"
VIDEO_DIR = os.path.join(HERE, "dataset", "BFMD_data", "videos")


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ==================================================================== config
def build_config(base_cfg_path: str, start_sec: float, seconds: float,
                 stride: int = 1) -> Tuple[dict, dict]:
    """
    The shipped config, plus the experimental switches the contact layers require.

    Every threshold that governs a WORKING component is left exactly as shipped. The only
    additions turn on layers that ship disabled, and they go through each layer's own
    resolver, which accepts or refuses on its own terms.
    """
    import yaml
    with io.open(base_cfg_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    base_path = os.path.join(HERE, cfg["base_config"])
    with io.open(base_path, encoding="utf-8") as f:
        base = yaml.safe_load(f)

    from src.config_validation import apply_validated_thresholds, validate_threshold
    ov = cfg.get("detector_overrides", {})
    if "person_min_confidence" in ov:
        base["detector"]["min_confidence"] = validate_threshold(
            ov["person_min_confidence"], "person")
    apply_validated_thresholds(cfg)

    cfg["video"] = {"start_sec": float(start_sec), "seconds": float(seconds)}
    cfg.setdefault("runtime", {})["stride"] = int(stride)
    cfg["runtime"]["isolate_component_failures"] = True

    # ---- the experimental stack switches. All three are required by design; any partial
    # state raises, which is what stops a config merge from enabling this by accident.
    cfg["pipeline_mode"] = "experimental_full_stack"
    cfg["experimental_full_stack"] = {
        "enabled": True, "mode": "observe", "allow_experimental_execution": True,
        "policy_version": "experimental_full_stack/1", "layers": None,
        "domain_sport": "badminton", "domain_declared": True,
    }
    # ---- contact detection + temporal grouping. Values copied verbatim from
    # EXPERIMENTAL_FULL_STACK_CONFIG.yaml; none was tuned here.
    cfg["contact_detection"] = {
        "enabled": True, "mode": "experimental", "action": "observe",
        "proximity": {"threshold": 0.08},
        "temporal": {"pre_frames": 3, "post_frames": 3, "max_gap_frames": 2},
        "trajectory": {"direction_change_threshold": 35.0,
                       "speed_change_threshold": 0.45},
        "dedup": {"window_frames": 5},
        "confounder_guard": {"containment_min": 0.6,
                             "max_relative_motion_norm": 0.35},
    }
    cfg["contact_event_segmentation"] = {
        "enabled": True, "mode": "experimental", "action": "observe",
        "grouping": {"max_gap_frames": 3, "max_event_duration_frames": 20},
        "support": {"min_support_count": 2},
    }
    cfg["player_racket_attribution"] = {
        "enabled": True, "mode": "experimental", "action": "observe",
        "attribution_threshold": 0.55, "ambiguity_margin": 0.1,
        "min_consecutive_support": 2, "max_gap_player_heights": 1.5,
    }
    cfg["contact_event_attribution"] = {
        "enabled": True, "mode": "experimental", "action": "observe",
        "min_interval_overlap_frames": 1,
    }
    return cfg, base


# ==================================================================== perception
def run_perception(video: str, cfg: dict, base: dict,
                   verbose: bool = True) -> Tuple[List[dict], dict]:
    """Run the existing pipeline and collect its per-frame records. Nothing is modified."""
    from src.unified_pipeline import UnifiedPerceptionPipeline
    t0 = time.perf_counter()
    pipe = UnifiedPerceptionPipeline(cfg, base)
    records: List[dict] = []

    # `run` yields nothing; it calls back per frame so the whole video is never held in
    # memory. The window here is bounded and small enough to retain, which is why the
    # callback appends rather than serialising.
    def on_record(rec: dict) -> None:
        records.append(rec)
        if verbose and len(records) % 250 == 0:
            print(f"    perception {len(records)} frames "
                  f"({time.perf_counter() - t0:.0f}s)", file=sys.stderr, flush=True)

    manifest = pipe.run(video, on_record=on_record)
    return records, {"manifest": manifest if isinstance(manifest, dict) else {},
                     "seconds": round(time.perf_counter() - t0, 1),
                     "frames": len(records)}


def cached_perception(video: str, cfg: dict, base: dict, cache_path: str,
                     verbose: bool = True) -> Tuple[List[dict], dict]:
    """
    Run perception, or reuse a cached run over the identical window.

    Caching exists so a re-render or a metric change does not cost another 17 minutes of
    RF-DETR. The cache key includes the window, so a different window always re-runs rather
    than silently reusing the wrong frames.
    """
    key = {"video": os.path.basename(video), "window": cfg.get("video"),
           "stride": cfg.get("runtime", {}).get("stride")}
    if os.path.exists(cache_path):
        try:
            with io.open(cache_path, encoding="utf-8") as fh:
                doc = json.load(fh)
            if doc.get("key") == key:
                if verbose:
                    print(f"  reusing cached perception ({len(doc['records'])} frames)",
                          file=sys.stderr)
                return doc["records"], doc["perf"]
            if verbose:
                print("  cached perception is for a different window; re-running",
                      file=sys.stderr)
        except (OSError, ValueError):
            pass
    records, perf = run_perception(video, cfg, base, verbose)
    os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
    with io.open(cache_path, "w", encoding="utf-8") as fh:
        json.dump({"key": key, "perf": perf, "records": records}, fh)
    return records, perf


def extract_detected_contacts(records: Sequence[dict]) -> List[dict]:
    """
    Pull contact events out of the finished records.

    Reads the experimental namespace first, because in experimental mode the pipeline writes
    downstream layers under `experimental_analytics`. A contact event's peak frame is the
    anchor the stroke classifier needs.
    """
    out: List[dict] = []
    seen: set = set()
    for rec in records:
        for ns_key in ("experimental_analytics", "system"):
            ns = rec.get(ns_key) or {}
            ev = ns.get("contact_event")
            if not isinstance(ev, dict):
                continue
            status = str(ev.get("status") or "")
            if "CANDIDATE" not in status.upper():
                continue
            peak = ev.get("peak_frame")
            if peak is None:
                peak = rec.get("frame_index")
            if not isinstance(peak, int) or peak in seen:
                continue
            seen.add(peak)
            attr = ns.get("contact_event_attribution") or {}
            out.append({
                "contact_frame": int(peak),
                "event_id": ev.get("event_id"),
                "status": status,
                "player_id": attr.get("player_id") or attr.get("attributed_player_id"),
                "attribution_status": attr.get("status"),
                "side": None,
                "source": "pipeline_contact_layer",
            })
            break
    out.sort(key=lambda d: d["contact_frame"])
    return out


def extract_learned_contacts(records: Sequence[dict], video_id: str, court,
                             checkpoint: str, fps: float = 30.0,
                             verbose: bool = True) -> Tuple[List[dict], Dict[str, Any]]:
    """
    Contacts from the LEARNED detector, over the identical perception records.

    Additive: this does not change what `extract_detected_contacts` means, and the two are
    reported as separate arms so the comparison is against the same downstream components on
    the same frames rather than against a different run.

    The detector reads only what the working perception layers publish, through
    `perception_to_evidence` - the same adapter the contact evaluation uses - so nothing here
    reaches into the annotation corpus. The side comes from the detector's own association
    layer rather than from `side_from_geometry`, because that layer is measured (0.853 side
    accuracy on this video) and the nearest-player geometric fallback is not (0.688).
    """
    from src.contact import detect as CDET

    det = CDET.ContactDetector.load(checkpoint, expect_mode="offline")
    poses, shuttle, valid = CDET.perception_to_evidence(records)
    frames = [r["frame_index"] for r in records if isinstance(r.get("frame_index"), int)]
    lo, hi = min(frames), max(frames)
    t0 = time.perf_counter()
    out = det.detect_video(video_id, court, poses, shuttle, valid, fps, (lo, hi),
                           verbose=verbose)
    elapsed = time.perf_counter() - t0
    contacts = [{
        "contact_frame": int(e["frame"]),
        "event_id": f"learned_{e['frame']}",
        "status": "LEARNED_CANDIDATE",
        "probability": e.get("probability"),
        "player_id": e.get("player_id"),
        "player_index": e.get("player_index"),
        "attribution_status": e.get("association_method"),
        "side": e.get("side"),
        "side_geometric": e.get("side_geometric"),
        "player_confidence": e.get("player_confidence"),
        "confidence_calibrated": False,
        "source": "learned_contact_detector",
    } for e in out["events"]]
    contacts.sort(key=lambda d: d["contact_frame"])
    meta = {
        "detector_version": out["detector_version"],
        "model_version": out["model_version"],
        "threshold": out["threshold"],
        "threshold_selected_on": out["threshold_selected_on"],
        "window_mode": out["window_mode"],
        "frames_scored": out["frames_scored"],
        "frames_not_scored": out["frames_not_scored"],
        "candidate_frames": out["candidate_frames"],
        "association": out.get("association"),
        "association_method": out.get("association_method"),
        "seconds": round(elapsed, 3),
        "frames_per_second": (round(len(frames) / elapsed, 1) if elapsed > 0 else None),
        "evidence_source": "live perception records via perception_to_evidence",
        "checkpoint": os.path.relpath(checkpoint, HERE).replace("\\", "/"),
    }
    return contacts, meta


def side_from_geometry(records: Sequence[dict], contact_frame: int,
                       court) -> Optional[str]:
    """
    Which half of the court the striking player is on, from the pipeline's own players.

    Used when the contact layer names no side. The player nearest the shuttle at the contact
    frame is taken as the striker, and its FEET decide the side. Returns None when there is
    no shuttle or no player - it does not fall back to a coin flip.
    """
    import math
    rec = next((r for r in records if r.get("frame_index") == contact_frame), None)
    if rec is None:
        return None
    sh = rec.get("shuttle")
    if not (isinstance(sh, dict) and isinstance(sh.get("bbox"), (list, tuple))):
        return None
    sx = (float(sh["bbox"][0]) + float(sh["bbox"][2])) / 2.0
    sy = (float(sh["bbox"][1]) + float(sh["bbox"][3])) / 2.0
    best, best_d = None, None
    for p in rec.get("players") or []:
        bb = p.get("bbox")
        if not (isinstance(bb, (list, tuple)) and len(bb) == 4):
            continue
        cx = (float(bb[0]) + float(bb[2])) / 2.0
        cy = max(float(bb[1]), float(bb[3]))
        d = math.hypot(cx - sx, cy - sy)
        if best_d is None or d < best_d:
            best, best_d = (cx, cy), d
    if best is None:
        return None
    _, court_y = court.to_court(*best)
    return court.side_of(court_y)


# ==================================================================== the run
def integrate(video_id: str = UNSEEN_VIDEO, start_sec: float = 345.5,
              seconds: float = 110.0, stride: int = 1,
              confidence_threshold: float = 0.5, render: bool = True,
              out_dir: str = OUT_DIR, config: Optional[str] = None,
              contact_model: Optional[str] = None,
              verbose: bool = True) -> Dict[str, Any]:
    from src.rally import BOUNDARY_GROUND_TRUTH
    from src.rally import evaluate as RV
    from src.rally import rally_corpus_loader as RC
    from src.rally import segmenter as SEG
    from src.rally.calibrate import IOU_THRESHOLD, TOLERANCE_FRAMES, load_policy
    from src.stroke.court_frame import load_court_frame, side_from_notes
    from src.stroke.stroke_inference import StrokeClassifier

    video = os.path.join(VIDEO_DIR, f"{video_id}.mp4")
    if not os.path.exists(video):
        raise SystemExit(f"video not found: {video}")

    # ---- guard: this video must genuinely be held out
    splits = RC.load_splits()
    train_videos = {v for (d, v) in splits["train"]}
    if video_id in train_videos:
        raise SystemExit(
            f"{video_id!r} is in the TRAIN split. The unseen-video test must not run on a "
            f"video the model was fitted on.")
    unseen = {v for (d, v) in splits["unseen_video_test"]}

    cfg_path = config or os.path.join(HERE, "config", "unified_pipeline.yaml")
    cfg, base = build_config(cfg_path, start_sec, seconds, stride)
    if verbose:
        print(f"  video   {video_id[:60]}", file=sys.stderr)
        print(f"  window  {start_sec}s +{seconds}s stride {stride}", file=sys.stderr)
    os.makedirs(out_dir, exist_ok=True)
    safe0 = "".join(c if c.isalnum() or c in "-_." else "_" for c in video_id)[:70]
    records, perf = cached_perception(
        video, cfg, base,
        os.path.join(out_dir, f"{safe0}_perception_cache.json"), verbose)
    if not records:
        raise SystemExit("perception produced no records")
    frames = [r["frame_index"] for r in records]
    lo, hi = min(frames), max(frames)
    fps = 30.0

    court = load_court_frame(video_id)
    detected = extract_detected_contacts(records)
    for c in detected:
        c["side"] = side_from_geometry(records, c["contact_frame"], court)

    annotated_contacts = [c for c in RC.load_contacts("BFMD", video_id)
                          if lo <= c["contact_frame"] <= hi]

    # ---- the LEARNED contact arm. Same records, same court, same downstream components.
    learned: List[dict] = []
    learned_meta: Optional[Dict[str, Any]] = None
    ckpt = contact_model or os.path.join(HERE, "outputs", "contact_models",
                                         "contact_offline_h15_tcn_E_full.pt")
    if os.path.exists(ckpt):
        if verbose:
            print(f"  learned contact detector: {os.path.basename(ckpt)}",
                  file=sys.stderr)
        learned, learned_meta = extract_learned_contacts(records, video_id, court, ckpt,
                                                         fps, verbose)
    elif verbose:
        print(f"  no learned contact checkpoint at {ckpt}; that arm is skipped",
              file=sys.stderr)

    clf = StrokeClassifier.load(
        os.path.join(HERE, "outputs", "stroke_models", "BFMD_offline_tcn.pt"),
        confidence_threshold=confidence_threshold)
    policy = load_policy("BFMD")

    truth = [r for r in SEG.ground_truth_records(video_id, "BFMD", fps)
             if r.get("boundary_source") == BOUNDARY_GROUND_TRUTH
             and r["start_frame"] >= lo and r["end_frame"] <= hi]

    # THREE arms, and the order is the argument.
    #   detected  = the shipped rule-based contact layer. The 27% arm. Unchanged.
    #   learned   = the new contact detector, same records, same stroke model, same policy.
    #   annotated = contacts from the corpus, so the downstream components are seen in
    #               isolation. This is the ceiling, not an end-to-end result.
    # Reporting all three is what separates "contact detection improved" from "the chain
    # improved", and they are never pooled.
    arm_specs = [("detected", detected)]
    if learned_meta is not None:
        arm_specs.append(("learned", learned))
    arm_specs.append(("annotated", annotated_contacts))

    arms: Dict[str, Any] = {}
    for arm, contacts in arm_specs:
        if verbose:
            print(f"  arm {arm}: {len(contacts)} contacts", file=sys.stderr)
        strokes = clf.classify_perception_run(video_id, records, contacts, court, fps)
        labels = {s["contact_frame"]: {"stroke_label": s["stroke_label"],
                                       "confidence": s["confidence"]}
                  for s in strokes}
        stream, ev_meta = SEG.evidence_from_perception(records, contacts, fps, labels)
        seg = SEG.segment(stream, video_id, policy, fps,
                          RC.load_rally_outcomes("BFMD", video_id),
                          RC.load_rally_intervals("BFMD", video_id))
        status_counts = collections.Counter(s["status"] for s in strokes)
        # Stroke accuracy is only measurable where a ground-truth label exists for that
        # exact frame. On the detected arm most frames have none, and that is stated rather
        # than filled in.
        gt_by_frame = {c["contact_frame"]: c["source_stroke_label"]
                       for c in annotated_contacts}
        gt_side = {c["contact_frame"]: c.get("side") for c in annotated_contacts}
        graded = [(s, gt_by_frame[s["contact_frame"]]) for s in strokes
                  if s["contact_frame"] in gt_by_frame and s["stroke_label"]]
        correct = sum(1 for s, g in graded if s["stroke_label"] == g)
        rally_metrics = None
        if truth:
            rally_metrics = RV.evaluate_video(truth, seg["rallies"], video_id,
                                              IOU_THRESHOLD, TOLERANCE_FRAMES, fps)
        # ---- contact quality for THIS arm, against the annotated contacts in the window.
        # Two numbers, because the published 27% was a count ratio with no frame matching and
        # replacing it with a matched recall would be comparing different quantities.
        contact_quality = None
        if arm != "annotated":
            from src.contact.evaluate import match_events, temporal_error_stats
            tf = sorted(c["contact_frame"] for c in annotated_contacts)
            pf = sorted(c["contact_frame"] for c in contacts)
            mm = match_events(tf, pf, 5)
            # Side accuracy is measured ONLY on matched pairs, and against the side of the
            # contact each prediction actually matched - not against whichever annotated
            # contact happens to be nearest, which would flatter a mistimed prediction.
            by_pred_frame = {c["contact_frame"]: c for c in contacts}
            matched_sides = []
            for x in mm["matches"]:
                p = by_pred_frame.get(pf[x["predicted_index"]])
                t = gt_side.get(tf[x["truth_index"]])
                if p is not None and p.get("side") and t:
                    matched_sides.append((p["side"], t))
            contact_quality = {
                "annotated_contacts": len(tf),
                "predicted_events": len(pf),
                "count_ratio": round(len(pf) / max(1, len(tf)), 6),
                "count_ratio_note": ("events / annotated contacts, NO frame matching. This "
                                     "is the protocol the published 27% used."),
                "tp": mm["tp"], "fp": mm["fp"], "fn": mm["fn"],
                "precision": mm["precision"], "recall": mm["recall"], "f1": mm["f1"],
                "tolerance_frames": 5,
                "exact_frame_hits": sum(1 for x in mm["matches"] if x["abs_error"] == 0),
                "temporal_error": temporal_error_stats(mm["matches"], fps),
                "side_accuracy_on_matched": (
                    round(sum(1 for a, b in matched_sides if a == b) / len(matched_sides), 6)
                    if matched_sides else None),
                "side_evaluated_on_matched": len(matched_sides),
            }

        arms[arm] = {
            "contacts": len(contacts),
            "contact_quality": contact_quality,
            "stroke_records": strokes,
            "stroke_status_counts": dict(status_counts),
            "stroke_classified": status_counts.get("CLASSIFIED", 0),
            "stroke_graded_against_ground_truth": len(graded),
            "stroke_correct": correct,
            "stroke_accuracy_on_graded": (round(correct / len(graded), 6)
                                          if graded else None),
            "stroke_accuracy_note": ("measured only on contacts that coincide with an "
                                     "annotated contact frame; the rest have no label to "
                                     "compare against and are not counted either way"),
            "rally_evidence": ev_meta,
            "rallies": seg["rallies"],
            "rally_count": seg["rally_count"],
            "rally_stats": {k: v for k, v in seg["stats"].items() if k != "policy"},
            "rally_metrics": (None if rally_metrics is None
                              else {k: v for k, v in rally_metrics.items()
                                    if k != "matches"}),
            "per_frame_rally": seg["per_frame"],
        }

    # ---- failure isolation, on the real end-to-end stream
    import dataclasses
    stream, _ = SEG.evidence_from_perception(records, detected, fps, {})
    base_b = [(r["start_frame"], r["end_frame"])
              for r in SEG.segment(stream, video_id, policy, fps)["rallies"]]
    blank = [dataclasses.replace(e, stroke_label=None) for e in stream]
    blank_b = [(r["start_frame"], r["end_frame"])
               for r in SEG.segment(blank, video_id, policy, fps)["rallies"]]

    report = {
        "integration_version": INTEGRATION_VERSION,
        "generated_at": _now(),
        "video_id": video_id,
        "video_path": os.path.relpath(video, HERE).replace("\\", "/"),
        "video_is_in_unseen_split": video_id in unseen,
        "video_in_train_split": False,
        "window": {"start_sec": start_sec, "seconds": seconds, "stride": stride,
                   "frame_range": [lo, hi], "frames": len(records), "fps": fps},
        "window_provenance": ("bounds chosen from the ANNOTATED rally intervals so whole "
                             "rallies are contained; not chosen by inspecting output"),
        "perception": {
            "seconds": perf["seconds"],
            "frames": perf["frames"],
            "fps_achieved": round(perf["frames"] / max(1e-6, perf["seconds"]), 2),
            "components_modified": "none",
            "contact_layers": "ENABLED via experimental pipeline mode; the shipped "
                              "production config disables them and refuses mode: production",
        },
        "stroke_model": clf.describe(),
        "rally_policy": policy,
        "learned_contact_detector": learned_meta,
        "components_unchanged_by_the_learned_arm": [
            "src/components/contact_detection.py",
            "src/components/contact_event_segmentation.py",
            "src/stroke/stroke_inference.py",
            "src/rally/segmenter.py",
            "src/unified_pipeline.py",
        ],
        "arm_meanings": {
            "detected": ("the shipped rule-based contact layer, unchanged. This is the arm "
                         "that produced the published 27%"),
            "learned": ("the learned contact detector over the IDENTICAL perception records, "
                        "feeding the IDENTICAL stroke checkpoint and rally policy"),
            "annotated": ("contacts taken from the corpus. The downstream components in "
                          "isolation - a ceiling, not an end-to-end result"),
        },
        "annotated_rallies_in_window": len(truth),
        "arms": arms,
        "failure_isolation_end_to_end": {
            "rallies_with_stroke_labels": len(base_b),
            "rallies_without_stroke_labels": len(blank_b),
            "boundaries_identical": base_b == blank_b,
            "requirement": "a bad stroke classification must not change rally boundaries",
        },
        "validation_status": "NOT_VALIDATED",
    }

    os.makedirs(out_dir, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in video_id)[:70]
    jpath = os.path.join(out_dir, f"{safe}_integration.json")
    with io.open(jpath, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    report["report_file"] = os.path.relpath(jpath, HERE).replace("\\", "/")

    if render:
        # EVERY arm is rendered, named for what it is. Rendering only the rule-based arm would
        # show mostly NO RALLY - honest, but it would not demonstrate the new components at
        # all, because that layer found 12 of 45 contacts. Rendering only the
        # ground-truth-contact arm would be the opposite dishonesty: it would look like
        # end-to-end performance when the contact stream was supplied. The learned arm is the
        # one that is both end-to-end AND worth looking at, and it is labelled as such.
        from scripts.render_stroke_rally_overlay import render as _render
        report["annotated_videos"] = {}
        render_specs = [
            ("detected", "endtoend_rulebased_contacts",
             "TRUE END TO END with the SHIPPED RULE-BASED contact layer"),
        ]
        if learned_meta is not None:
            render_specs.append(
                ("learned", "endtoend_learned_contacts",
                 "TRUE END TO END with the LEARNED contact detector. Same perception "
                 "records, same stroke checkpoint, same rally policy as the arm above."))
        render_specs.append(
            ("annotated", "gtcontacts_components_only",
             "contacts supplied from the annotation corpus, so this shows the stroke "
             "classifier and rally segmenter in isolation - NOT end-to-end"))
        for arm_name, suffix, note in render_specs:
            mp4 = os.path.join(out_dir, f"{safe}_{suffix}.mp4")
            rinfo = _render(video, records, arms[arm_name], court, mp4,
                            start_sec, seconds, stride, verbose)
            rinfo["arm"] = arm_name
            rinfo["what_this_shows"] = note
            report["annotated_videos"][arm_name] = rinfo
        # The primary reference is the best END-TO-END arm, which is the learned one when it
        # ran. `annotated_videos` still carries all of them, so nothing is hidden by this.
        report["annotated_video"] = report["annotated_videos"].get(
            "learned", report["annotated_videos"]["detected"])
        with io.open(jpath, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, ensure_ascii=False)
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--video-id", default=UNSEEN_VIDEO)
    ap.add_argument("--start", type=float, default=345.5)
    ap.add_argument("--seconds", type=float, default=110.0)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--confidence-threshold", type=float, default=0.5)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--config", default=None)
    ap.add_argument("--contact-model", default=None,
                    help="learned contact checkpoint for the third arm; defaults to "
                         "outputs/contact_models/contact_offline_h15_tcn_E_full.pt. The arm "
                         "is skipped if the file is absent.")
    a = ap.parse_args(argv)
    rep = integrate(a.video_id, a.start, a.seconds, a.stride, a.confidence_threshold,
                    not a.no_render, a.out_dir, a.config, a.contact_model)
    sys.stdout.reconfigure(encoding="utf-8")
    slim = {
        "video_id": rep["video_id"],
        "in_unseen_split": rep["video_is_in_unseen_split"],
        "window": rep["window"],
        "perception": rep["perception"],
        "learned_contact_detector": (
            None if rep.get("learned_contact_detector") is None else
            {k: rep["learned_contact_detector"][k] for k in
             ("model_version", "threshold", "threshold_selected_on", "frames_scored",
              "seconds", "frames_per_second", "association_method")}),
        "arm_meanings": rep["arm_meanings"],
        "annotated_rallies_in_window": rep["annotated_rallies_in_window"],
        "arms": {k: {
            "contacts": v["contacts"],
            "contact_quality": (None if v.get("contact_quality") is None else {
                m: v["contact_quality"][m] for m in
                ("annotated_contacts", "predicted_events", "count_ratio", "recall",
                 "precision", "f1", "exact_frame_hits", "side_accuracy_on_matched")}),
            "stroke_status_counts": v["stroke_status_counts"],
            "stroke_graded": v["stroke_graded_against_ground_truth"],
            "stroke_accuracy_on_graded": v["stroke_accuracy_on_graded"],
            "rally_count": v["rally_count"],
            "rally_metrics": (None if v["rally_metrics"] is None else {
                m: v["rally_metrics"][m] for m in
                ("annotated_rallies", "predicted_rallies", "rally_f1",
                 "rally_precision", "rally_recall", "temporal_iou_mean",
                 "start_frame_error", "end_frame_error")}),
        } for k, v in rep["arms"].items()},
        "failure_isolation_end_to_end": rep["failure_isolation_end_to_end"],
        "annotated_video": rep.get("annotated_video"),
        "report_file": rep["report_file"],
    }
    print(json.dumps(slim, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
