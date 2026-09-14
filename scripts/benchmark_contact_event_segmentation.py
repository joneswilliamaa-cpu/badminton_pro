"""
Benchmark TEMPORAL_CONTACT_EVENT_SEGMENTATION at 720p and 1080p, baseline against observe.

FRESH PROCESS PER MEASUREMENT. Running two arms in one interpreter lets the first one's CUDA
allocator state, cuDNN autotuning cache and Python heap decide the second one's numbers, and
`torch.cuda.max_memory_allocated` is a process-lifetime high-water mark - so an in-process A/B
can only ever report the first arm's peak or higher. The difference being measured here is far
smaller than that contamination.

WHAT THE ARMS ARE, AND WHY THE UPSTREAM LAYER IS ON IN BOTH
    baseline   contact detection ENABLED, the segmentation block ABSENT ENTIRELY
    observe    contact detection ENABLED, segmentation enabled, action observe, locked policy

    Segmentation consumes the contact layer's output, so a comparison with that layer off would
    measure nothing. The attributable cost is therefore the SEGMENTATION STAGE timing, measured
    directly; the end-to-end delta is reported but is dominated by GPU variance three orders of
    magnitude larger, and no speed claim is made from it.

    python scripts/benchmark_contact_event_segmentation.py --seconds 10 --repeats 2
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
from typing import Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

OUT = os.path.join(HERE, "benchmark", "contact_event_segmentation_benchmark.json")
LOCK = os.path.join(HERE, "CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json")
UPSTREAM = os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")

CLIPS = {
    "720p": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
             300.0, "1280x720 doubles, court valid throughout"),
    "1080p": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
              200.0, "1920x1080 broadcast doubles, camera cuts"),
}
ARMS = ("baseline", "observe")

CHILD = r'''
import json, os, sys, copy
sys.path.insert(0, r"{here}")
import yaml
from src.config_validation import apply_validated_thresholds, validate_threshold
from src.unified_pipeline import UnifiedPerceptionPipeline

payload = json.loads(sys.argv[1])
with open(os.path.join(r"{here}", "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
with open(os.path.join(r"{here}", cfg["base_config"]), encoding="utf-8") as f:
    base = yaml.safe_load(f)
base["detector"]["min_confidence"] = validate_threshold(
    cfg["detector_overrides"]["person_min_confidence"], "person")

# The upstream contact layer is ENABLED in BOTH arms: segmentation consumes its output, so an
# arm with it off would measure nothing.
cfg["contact_detection"] = payload["upstream_block"]
if payload["arm"] == "baseline":
    cfg.pop("contact_event_segmentation", None)
else:
    cfg["contact_event_segmentation"] = payload["block"]
cfg["video"] = {{"start_sec": payload["start"], "seconds": payload["seconds"]}}
cfg["output"]["annotated_video"] = False
cfg["benchmark"] = {{"enabled": True, "cuda_sync": True, "warmup_frames": 0}}
apply_validated_thresholds(cfg)

pipe = UnifiedPerceptionPipeline(cfg, base)
n = {{"c": 0}}
meta = pipe.run(payload["video"], on_record=lambda rec: n.__setitem__("c", n["c"] + 1))

rss = None
try:
    import psutil
    rss = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
except Exception:
    pass

st = meta["stage_timing"]
seg = meta.get("contact_event_segmentation") or {{}}
out = {{
    "arm": payload["arm"],
    "frames": meta["records_written"],
    "wall_seconds": meta["wall_seconds"],
    "fps_end_to_end": meta["fps_end_to_end"],
    "peak_vram_mb": meta["peak_vram_mb"],
    "rss_mb": None if rss is None else round(rss, 1),
    "device": meta["device"], "chunk": meta["chunk"],
    "end_to_end_ms_per_frame": st.get("end_to_end_frame", {{}}).get("ms_per_frame"),
    "contact_ms_per_frame": st.get("contact_detection", {{}}).get("ms_per_frame", 0.0),
    "segmentation_ms_per_frame": st.get(
        "contact_event_segmentation", {{}}).get("ms_per_frame", 0.0),
    "segmentation_p95_ms": st.get("contact_event_segmentation", {{}}).get("p95_ms"),
    "segmentation_p99_ms": st.get("contact_event_segmentation", {{}}).get("p99_ms"),
    "stage_ms_per_frame": {{k: v["ms_per_frame"] for k, v in st.items()}},
    "segmentation_key_in_manifest": "contact_event_segmentation" in meta,
    "events_emitted": seg.get("events_emitted"),
    "event_status_counts": seg.get("published_status_counts"),
    "max_observations_held": seg.get("max_observations_held"),
}}
print("@@RESULT@@" + json.dumps(out))
'''


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def nested_block(locked, enabled=True):
    return {
        "enabled": bool(enabled), "mode": "experimental",
        "policy_version": locked["policy_version"], "action": "observe",
        "grouping": {"max_gap_frames": locked["max_gap_frames"],
                     "max_gap_seconds": locked["max_gap_seconds"],
                     "max_event_duration_frames": locked["max_event_duration_frames"],
                     "separate_on_racket_change": locked["separate_on_racket_change"]},
        "support": {"min_support_count": locked["min_support_count"]},
        "state": {"reset_gap_frames": locked["reset_gap_frames"],
                  "max_retained_observations": locked["max_retained_observations"],
                  "max_active_events": locked["max_active_events"]},
    }


def upstream_block(up):
    return {
        "enabled": True, "mode": "experimental",
        "policy_version": up["policy_version"], "action": "observe",
        "temporal": {"pre_frames": up["pre_frames"], "post_frames": up["post_frames"],
                     "max_gap_frames": up["max_gap_frames"],
                     "reset_gap_frames": up["reset_gap_frames"],
                     "proximity_window_frames": up["proximity_window_frames"]},
        "trajectory": {"direction_change_threshold": up["direction_change_threshold"],
                       "speed_change_threshold": up["speed_change_threshold"]},
        "proximity": {"threshold": up["proximity_threshold"]},
        "dedup": {"window_frames": up["dedup_window_frames"],
                  "max_group_frames": up["max_group_frames"]},
        "confounder_guard": {"enabled": up["use_confounder_guard"],
                             "containment_min": up["confounder_containment_min"],
                             "max_relative_motion_norm":
                                 up["confounder_max_relative_motion_norm"]},
        "association_evidence": False, "debug_visualisation": False,
    }


def run_child(arm, video, start, seconds, block, up_block):
    code = CHILD.format(here=HERE)
    payload = json.dumps({"arm": arm, "video": video, "start": start, "seconds": seconds,
                          "block": block, "upstream_block": up_block})
    p = subprocess.run([sys.executable, "-c", code, payload], cwd=HERE,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    tail = [ln for ln in text.strip().splitlines() if ln.strip()][-8:]
    raise SystemExit(f"child failed for arm {arm} (exit {p.returncode}):\n  "
                     + "\n  ".join(tail))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--repeats", type=int, default=2)
    a = ap.parse_args()

    locked = read(LOCK)["selected_config"]
    up = read(UPSTREAM)["selected_config"]
    block, up_block = nested_block(locked), upstream_block(up)

    doc = {
        "what_this_measures": "the cost of temporal contact event segmentation in observe mode "
                              "against a build where its config block does not exist",
        "contact_classification": "NOT_MEASURED",
        "method": {
            "fresh_process_per_measurement": True,
            "why": "peak VRAM is a process-lifetime high-water mark and the CUDA allocator, "
                   "cuDNN cache and Python heap all carry over, so an in-process A/B cannot "
                   "resolve a sub-millisecond CPU stage",
            "upstream_contact_layer": "ENABLED IN BOTH ARMS - segmentation consumes its output, "
                                      "so an arm with it off would measure nothing",
            "cuda_sync": True,
            "amortisation": "every number is per-frame amortised the way the pipeline's own "
                            "Stopwatch amortises; chunk-level time is never compared with "
                            "per-frame time",
            "seconds_per_run": a.seconds, "repeats_per_arm": a.repeats,
        },
        "operating_point": locked,
        "upstream_operating_point": up,
        "resolutions": {},
    }

    for label, (video, start, why) in CLIPS.items():
        if not os.path.exists(video):
            doc["resolutions"][label] = {"status": "SOURCE MISSING", "why": why}
            print(f"  {label:<8} SOURCE MISSING")
            continue
        runs: Dict[str, List[dict]] = {arm: [] for arm in ARMS}
        for rep in range(a.repeats):
            for arm in ARMS:
                r = run_child(arm, video, start, a.seconds, block, up_block)
                runs[arm].append(r)
                print(f"  {label:<8} {arm:<9} rep{rep + 1}  {r['frames']:4d} frames  "
                      f"{r['end_to_end_ms_per_frame']:8.3f} ms/frame  "
                      f"{r['fps_end_to_end']:7.2f} fps  vram {r['peak_vram_mb']:8.1f} MB  "
                      f"contact {r['contact_ms_per_frame']:.4f}  "
                      f"seg {r['segmentation_ms_per_frame']:.4f} ms")

        def agg(arm, key):
            vals = [r[key] for r in runs[arm] if r.get(key) is not None]
            return None if not vals else round(statistics.median(vals), 4)

        b_ms, o_ms = agg("baseline", "end_to_end_ms_per_frame"), agg(
            "observe", "end_to_end_ms_per_frame")
        b_v, o_v = agg("baseline", "peak_vram_mb"), agg("observe", "peak_vram_mb")
        node = {
            "why": why, "resolution": label,
            "frames": runs["baseline"][0]["frames"],
            "device": runs["baseline"][0]["device"],
            "chunk": runs["baseline"][0]["chunk"],
            "baseline": {
                "ms_per_frame": b_ms, "fps": agg("baseline", "fps_end_to_end"),
                "peak_vram_mb": b_v, "rss_mb": agg("baseline", "rss_mb"),
                "contact_stage_ms_per_frame": agg("baseline", "contact_ms_per_frame"),
                "segmentation_stage_ms_per_frame": agg("baseline",
                                                      "segmentation_ms_per_frame"),
                "segmentation_key_in_manifest":
                    runs["baseline"][0]["segmentation_key_in_manifest"]},
            "observe": {
                "ms_per_frame": o_ms, "fps": agg("observe", "fps_end_to_end"),
                "peak_vram_mb": o_v, "rss_mb": agg("observe", "rss_mb"),
                "contact_stage_ms_per_frame": agg("observe", "contact_ms_per_frame"),
                "segmentation_stage_ms_per_frame": agg("observe",
                                                      "segmentation_ms_per_frame"),
                "segmentation_stage_p95_ms": agg("observe", "segmentation_p95_ms"),
                "segmentation_stage_p99_ms": agg("observe", "segmentation_p99_ms"),
                "segmentation_key_in_manifest":
                    runs["observe"][0]["segmentation_key_in_manifest"],
                "events_emitted": runs["observe"][0]["events_emitted"],
                "event_status_counts": runs["observe"][0]["event_status_counts"],
                "max_observations_held": runs["observe"][0]["max_observations_held"]},
            "delta": {
                "ms_per_frame": (None if (b_ms is None or o_ms is None)
                                 else round(o_ms - b_ms, 4)),
                "peak_vram_mb": (None if (b_v is None or o_v is None)
                                 else round(o_v - b_v, 1)),
                "rss_mb": (None if (agg("baseline", "rss_mb") is None
                                    or agg("observe", "rss_mb") is None)
                           else round(agg("observe", "rss_mb")
                                      - agg("baseline", "rss_mb"), 1))},
            "per_run": runs,
            "note": "the end-to-end delta is dominated by run-to-run variance in the GPU "
                    "stages, which are three orders of magnitude larger than this CPU-only "
                    "layer. NO end-to-end speed claim is made in either direction; the "
                    "attributable cost is the segmentation stage timing, measured directly.",
        }
        doc["resolutions"][label] = node
        print(f"  {label:<8} MEDIAN  baseline {b_ms} -> observe {o_ms} ms/frame   "
              f"segmentation stage {node['observe']['segmentation_stage_ms_per_frame']} "
              f"ms/frame   VRAM delta {node['delta']['peak_vram_mb']} MB   "
              f"RSS delta {node['delta']['rss_mb']} MB")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\n-> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
