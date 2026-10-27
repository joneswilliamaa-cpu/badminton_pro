"""
PHASE 5A section 20 - can a REAL serve clip become a (31, 104) window through the project's
own perception + feature path?

    .venv313/Scripts/python.exe scripts/probe_serve_feature_integration.py

WHAT RUNS, UNCHANGED
    scripts/run_unified_pipeline.load_configs      the shipped config and validated thresholds
    src.unified_pipeline.UnifiedPerceptionPipeline person, pose, racket, shuttle, court
    src.stroke.stroke_inference.perception_to_evidence / court_frame_from_perception
    streamlit_app.services.contact_stroke_service.court_frame_for  (homography fallback)
    src.stroke.feature_builder.WindowBuilder.build

    Nothing in src/ or src/stroke_temporal/ is modified. No model is trained, no checkpoint is
    written, no label is produced.

THE CONTACT ANCHOR IS NOT MEASURED
    None of the probed sources publishes a contact frame. FineBadminton's `start_frame` is the
    start of the hit segment, and on 0068.mp4 contact was seen by eye ~+2 frames after it for
    the high serve and ~+10 for the short serve. VideoBadminton clips were seen by eye to begin
    at or just after contact. Each anchor below is that eyeballed frame, recorded with its method
    as NOT_VALIDATED. The tensor this produces proves the PATH works; it is not a training sample.

OUTPUT
    reports/serve_integration_probe.json
    reports/serve_integration_windows.npz
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import cv2                                                               # noqa: E402
import numpy as np                                                       # noqa: E402

OUT_JSON = os.path.join(ROOT, "reports", "serve_integration_probe.json")
OUT_NPZ = os.path.join(ROOT, "reports", "serve_integration_windows.npz")

FB_VIDEO = os.path.join(ROOT, "badminton_dataset", "raw", "finebadminton", "videos", "0068.mp4")
VB_DIR = os.path.join(ROOT, "badminton_dataset", "raw", "videobadminton", "extract",
                      "VideoBadminton_Dataset")

# (probe id, dataset, video, source label, source start_frame, anchor offset, side, anchor method)
PROBES = [
    ("finebadminton_0068_high_serve", "FineBadminton", FB_VIDEO, "high serve", 34713, 2, "top",
     "FineBadminton start_frame + 2, contact read by eye on this clip; NOT_VALIDATED"),
    ("finebadminton_0068_short_serve", "FineBadminton", FB_VIDEO, "short serve", 70978, 10, "top",
     "FineBadminton start_frame + 10, contact read by eye on this clip; NOT_VALIDATED"),
    ("finebadminton_0068_flick_high_serve", "FineBadminton", FB_VIDEO,
     "high serve+flick serve", 56891, 10, "top",
     "FineBadminton start_frame + 10, contact read by eye on this clip; NOT_VALIDATED"),
    ("videobadminton_short_serve_A", "VideoBadminton",
     os.path.join(VB_DIR, "00_Short Serve",
                  "2022-09-06_19-37-10_dataset_set1_168_016182_016202_A_00.mp4"),
     "Short Serve", 0, 2, "bottom",
     "clip frame 2; the clip was seen by eye to begin ~2 frames before contact; NOT_VALIDATED"),
    ("videobadminton_long_serve_A", "VideoBadminton",
     os.path.join(VB_DIR, "13_Long Serve",
                  "2022-08-30_18-59-37_dataset_set1_004_000707_000752_A_13.mp4"),
     "Long Serve", 0, 0, "bottom",
     "clip frame 0; the clip was seen by eye to begin at/just after contact; NOT_VALIDATED"),
]
ZEN_VIDEO = os.path.join(ROOT, "badminton_dataset", "raw", "fine_badminton_zenodo", "extract",
                         "videos", "SF - 2014 China Open -  Lin Dan vs Chou Tien Chen.mp4")
PROBES += [
    ("finebadmintonzen_chinaopen2014_high_serve", "Fine-Badminton", ZEN_VIDEO, "High Serve",
     49174, 5, "top",
     "Fine-Badminton interval start (motion start) + 5; shuttle seen leaving the racket by "
     "frame 49180; NOT_VALIDATED"),
    ("finebadmintonzen_chinaopen2014_short_serve", "Fine-Badminton", ZEN_VIDEO, "Short Serve",
     8526, 4, "bottom",
     "Fine-Badminton interval start (motion start) + 4; shuttle seen at the net by frame 8534; "
     "NOT_VALIDATED"),
]
MARGIN = 40          # frames of perception either side of the anchor


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def video_meta(path):
    cap = cv2.VideoCapture(path)
    meta = {"fps": cap.get(cv2.CAP_PROP_FPS), "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
            "width": int(cap.get(3)), "height": int(cap.get(4))}
    cap.release()
    return meta


def run_perception(pipe_cls, cfg, base, video):
    pipe = pipe_cls(cfg, base)
    records = []
    t0 = time.perf_counter()
    pipe.run(video, on_record=records.append)
    return records, round(time.perf_counter() - t0, 1)


def court_frame_index(court_frame_for, pid, ordered_records):
    """The frame whose court the unchanged fallback picked: the first valid one in this order."""
    for rec in ordered_records:
        c = (rec or {}).get("court") or {}
        if c.get("valid") and isinstance(c.get("homography_image_to_court"), list):
            return rec.get("frame_index")
    return None


def build_arm(FB, court, fps, anchor, side, poses, shuttle, valid, meta, present,
              shot_ids):
    """One court choice -> the unchanged WindowBuilder, plus what association saw at the anchor."""
    from src.stroke.court_frame import pose_feet_image
    if court is None:
        return {"tensor_built": False, "reject_reason": "NO_COURT_FRAME"}
    # Every pose row at the anchor, its feet in court space and the half that puts it in.
    # Recorded so a rejection can be explained, not guessed at.
    seen = []
    for p in poses.get(anchor, []):
        feet = pose_feet_image(p)
        cx, cy = court.to_court(*feet) if feet is not None else (None, None)
        seen.append({"bbox": [round(v, 1) for v in p["bbox"]],
                     "has_keypoints": bool(p.get("keypoints_pixels")),
                     "feet_image": None if feet is None else [round(v, 1) for v in feet],
                     "court_xy": None if cx is None else [round(float(cx), 4),
                                                          round(float(cy), 4)],
                     "court_side": None if cy is None else court.side_of(cy)})
    wb = FB.WindowBuilder(court, fps=fps, mode=FB.MODE_OFFLINE)
    out = wb.build(anchor, side, poses, shuttle, valid)
    window = wb.frames_for(anchor)
    shots = {shot_ids.get(f) for f in window if f in shot_ids}
    arm = {"anchor_frame_candidates": seen,
           "tensor_built": out.get("features") is not None,
           "reject_reason": out.get("reject_reason"),
           "association": out.get("association"),
           "pose_frames": out.get("pose_frames"),
           "shuttle_frames": out.get("shuttle_frames"),
           "window_frames": [window[0], window[-1]],
           "window_shot_ids": sorted(x for x in shots if x is not None),
           "window_crosses_shot_boundary": len(shots - {None}) > 1,
           "window_frames_outside_source": sum(1 for f in window
                                               if f < 0 or f >= meta["frames"])}
    if arm["tensor_built"]:
        X = np.asarray(out["features"], dtype=np.float32)
        arm.update({
            "shape": list(X.shape),
            "nan_count": int(np.isnan(X).sum()),
            "inf_count": int(np.isinf(X).sum()),
            "contact_index_in_window": window.index(anchor),
            "presence_frames": {n: int((X[:, i] > 0.5).sum()) for n, i in present.items()},
            "presence_pre_contact": {n: int((X[:15, i] > 0.5).sum())
                                     for n, i in present.items()},
            "presence_post_contact": {n: int((X[16:, i] > 0.5).sum())
                                      for n, i in present.items()},
            "_X": X,
        })
    return arm


def main():
    import copy
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.stroke import feature_builder as FB
    from src.stroke.stroke_inference import court_frame_from_perception, perception_to_evidence
    from streamlit_app.services.contact_stroke_service import court_frame_for

    cfg0, base0, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    names = list(FB.FEATURE_NAMES)
    present = {n: names.index(n) for n in names if n.endswith(".present")}

    results, windows = [], {}
    for pid, dataset, video, label, start, offset, side, method in PROBES:
        meta = video_meta(video)
        fps = meta["fps"] if meta["fps"] and meta["fps"] > 0 else 30.0
        anchor = int(start + offset)
        cfg, base = copy.deepcopy(cfg0), copy.deepcopy(base0)
        lo = max(0, anchor - MARGIN)
        cfg["video"]["start_sec"] = lo / fps
        cfg["video"]["seconds"] = (2 * MARGIN + 1) / fps
        print("probe %s: %s anchor %d (%s)" % (pid, os.path.basename(video), anchor, label),
              flush=True)
        records, secs = run_perception(UnifiedPerceptionPipeline, cfg, base, video)
        fidx = [r.get("frame_index") for r in records if isinstance(r.get("frame_index"), int)]

        poses, shuttle, valid = perception_to_evidence(records)
        direct = court_frame_from_perception(pid, records)
        # TWO COURT ARMS, same unchanged function, different record order.
        #   first_valid     records in decode order - what the dashboard passes. The function
        #                   returns the FIRST frame with a valid court, which can be tens of
        #                   frames from the contact.
        #   anchor_nearest  the same records ordered by distance to the anchor, so the court
        #                   comes from the valid frame closest to the contact.
        # Both are reported; neither is tuned.
        by_dist = sorted(records, key=lambda r: abs(int(r.get("frame_index", 1 << 30)) - anchor))
        courts = {"first_valid": direct if direct is not None else court_frame_for(pid, records),
                  "anchor_nearest": direct if direct is not None else court_frame_for(pid, by_dist)}
        entry = {
            "probe_id": pid, "dataset": dataset,
            "video": os.path.relpath(video, ROOT).replace("\\", "/"),
            "video_sha256": sha256_of(video), "video_meta": meta,
            "source_label": label, "source_start_frame": start,
            "contact_anchor": anchor, "contact_anchor_method": method, "side": side,
            "perception": {
                "seconds": secs, "records": len(records),
                "frame_index_range": [min(fidx), max(fidx)] if fidx else None,
                "frames_with_pose": sum(1 for f in poses
                                        if any(p.get("keypoints_pixels") for p in poses[f])),
                "frames_with_player_box": len(poses),
                "frames_with_shuttle": len(shuttle),
                "frames_with_valid_court": sum(1 for v in valid.values() if v),
            },
            "court_frame_from_perception": "BUILT" if direct is not None else "NONE",
            "court_frame_source": ("keypoints_image" if direct is not None else
                                   "homography fallback (contact_stroke_service.court_frame_for)"),
            # Shot boundaries the pipeline itself published inside the perception span. A window
            # that crosses one mixes two camera shots, so its pre-contact rows describe other
            # footage even though every presence flag reads 1.
            "shot_boundaries": sorted(r["frame_index"] for r in records
                                      if ((r.get("shot") or {}).get("is_boundary"))),
            "shot_id_by_frame": {int(r["frame_index"]): (r.get("shot") or {}).get("shot_id")
                                 for r in records if isinstance(r.get("frame_index"), int)},
            "pose_frames_by_index": sorted(f for f in poses
                                           if any(p.get("keypoints_pixels") for p in poses[f])),
            "arms": {},
        }
        entry["court_source_frame"] = {
            "first_valid": court_frame_index(court_frame_for, pid, records),
            "anchor_nearest": court_frame_index(court_frame_for, pid, by_dist)}
        for arm, court in courts.items():
            entry["arms"][arm] = build_arm(FB, court, fps, anchor, side, poses, shuttle, valid,
                                           meta, present, entry["shot_id_by_frame"])
            if entry["arms"][arm].get("tensor_built"):
                windows["%s|%s" % (pid, arm)] = entry["arms"][arm].pop("_X")
        results.append(entry)

    doc = {
        "generated_by": "scripts/probe_serve_feature_integration.py",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "purpose": "PHASE 5A section 20: real serve clip -> perception -> (31, 104)",
        "not_a_training_sample": True,
        "src_modified": False,
        "feature_count": len(names),
        "presence_columns": present,
        "probes": results,
    }
    with io.open(OUT_JSON, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, default=str)
    keys = sorted(windows)
    np.savez_compressed(OUT_NPZ, keys=np.array(keys),
                        X=(np.stack([windows[k] for k in keys]) if keys
                           else np.zeros((0, 31, len(names)), np.float32)))
    for r in results:
        for arm, a in r["arms"].items():
            print("  %-32s %-15s court@%s built=%s shape=%s reject=%s pose=%s shuttle=%s "
                  "outside=%s" % (r["probe_id"], arm, r["court_source_frame"][arm],
                                  a.get("tensor_built"), a.get("shape"), a.get("reject_reason"),
                                  a.get("pose_frames"), a.get("shuttle_frames"),
                                  a.get("window_frames_outside_source")))


if __name__ == "__main__":
    main()
