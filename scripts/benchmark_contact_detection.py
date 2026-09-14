"""
STEP 12: benchmark the contact layer at 720p and 1080p, baseline against observe mode.

FRESH PROCESS PER MEASUREMENT, AND THAT IS THE POINT
    Every arm runs in its OWN subprocess. Running two arms in one interpreter lets the first
    one's CUDA allocator state, cuDNN autotuning cache and Python heap decide the second one's
    numbers, and the difference being measured here is well under a millisecond per frame -
    smaller than that contamination. `torch.cuda.max_memory_allocated` is also a
    process-lifetime high-water mark, so a second arm in the same process can only ever report
    the first arm's peak or higher.

WHAT IS COMPARED, AND WHAT IS NOT
    Reported per frame and amortised the way the pipeline's own Stopwatch amortises: GPU stages
    are timed once per chunk and CPU stages once per frame, so a raw per-call duration is not
    comparable across stages. Chunk-level time is NEVER printed next to per-frame time.

    baseline   the `contact_detection` config block is ABSENT ENTIRELY
    observe    the block is present, enabled, action observe, at the locked operating point

    python scripts/benchmark_contact_detection.py
    python scripts/benchmark_contact_detection.py --seconds 10 --repeats 2
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import statistics
import subprocess
import sys
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                            # noqa: E402

OUT = os.path.join(HERE, "benchmark", "contact_detection_benchmark.json")
MODEL_PATH = os.path.join(HERE, "CONTACT_DETECTION_MODEL.json")

CLIPS = {
    "720p": (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
             300.0, "1280x720 doubles, court valid throughout, pose-rich"),
    "1080p": (r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
              200.0, "1920x1080 broadcast doubles, camera cuts, multi-racket"),
}
ARMS = ("baseline", "observe")


def locked_config() -> dict:
    with open(MODEL_PATH, encoding="utf-8") as f:
        return dict(json.load(f)["selected_config"])


def nested_block(locked: dict) -> dict:
    return {
        "enabled": True, "mode": "experimental",
        "policy_version": locked["policy_version"], "action": "observe",
        "temporal": {"pre_frames": locked["pre_frames"],
                     "post_frames": locked["post_frames"],
                     "max_gap_frames": locked["max_gap_frames"],
                     "reset_gap_frames": locked["reset_gap_frames"],
                     "proximity_window_frames": locked["proximity_window_frames"]},
        "trajectory": {"direction_change_threshold": locked["direction_change_threshold"],
                       "speed_change_threshold": locked["speed_change_threshold"]},
        "proximity": {"threshold": locked["proximity_threshold"]},
        "dedup": {"window_frames": locked["dedup_window_frames"],
                  "max_group_frames": locked["max_group_frames"]},
        "confounder_guard": {
            "enabled": locked["use_confounder_guard"],
            "containment_min": locked["confounder_containment_min"],
            "max_relative_motion_norm": locked["confounder_max_relative_motion_norm"]},
        "association_evidence": False, "debug_visualisation": False,
    }


# ------------------------------------------------------------------------ the child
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

if payload["arm"] == "baseline":
    cfg.pop("contact_detection", None)
else:
    cfg["contact_detection"] = payload["block"]
cfg["video"] = {{"start_sec": payload["start"], "seconds": payload["seconds"]}}
cfg["output"]["annotated_video"] = False
# CUDA synchronisation ON: without it every GPU stage timing is the time to ENQUEUE work.
cfg["benchmark"] = {{"enabled": True, "cuda_sync": True, "warmup_frames": 0}}
apply_validated_thresholds(cfg)

pipe = UnifiedPerceptionPipeline(cfg, base)
n = {{"c": 0}}
def on_record(rec):
    n["c"] += 1
meta = pipe.run(payload["video"], on_record=on_record)

rss = None
try:
    import psutil
    rss = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
except Exception:
    pass

st = meta["stage_timing"]
out = {{
    "arm": payload["arm"],
    "frames": meta["records_written"],
    "wall_seconds": meta["wall_seconds"],
    "fps_end_to_end": meta["fps_end_to_end"],
    "peak_vram_mb": meta["peak_vram_mb"],
    "rss_mb": None if rss is None else round(rss, 1),
    "device": meta["device"],
    "chunk": meta["chunk"],
    "end_to_end_ms_per_frame": st.get("end_to_end_frame", {{}}).get("ms_per_frame"),
    "measured_stage_total_ms_per_frame": round(
        sum(v["ms_per_frame"] for v in st.values()
            if v is not st.get("end_to_end_frame")), 4),
    "contact_ms_per_frame": st.get("contact_detection", {{}}).get("ms_per_frame", 0.0),
    "contact_p95_ms": st.get("contact_detection", {{}}).get("p95_ms"),
    "contact_p99_ms": st.get("contact_detection", {{}}).get("p99_ms"),
    "stage_ms_per_frame": {{k: v["ms_per_frame"] for k, v in st.items()}},
    "contact_stats": meta.get("contact_detection"),
    "contact_key_in_manifest": "contact_detection" in meta,
}}
print("@@RESULT@@" + json.dumps(out))
'''


def run_child(arm: str, video: str, start: float, seconds: float, block: dict) -> dict:
    code = CHILD.format(here=HERE)
    payload = json.dumps({"arm": arm, "video": video, "start": start,
                          "seconds": seconds, "block": block})
    p = subprocess.run([sys.executable, "-c", code, payload], cwd=HERE,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    out = (p.stdout or "") + (p.stderr or "")
    for line in out.splitlines():
        if line.startswith("@@RESULT@@"):
            return json.loads(line[len("@@RESULT@@"):])
    tail = [ln for ln in out.strip().splitlines() if ln.strip()][-8:]
    raise SystemExit(f"child failed for arm {arm} (exit {p.returncode}):\n  "
                     + "\n  ".join(tail))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--repeats", type=int, default=2)
    a = ap.parse_args()

    locked = locked_config()
    block = nested_block(locked)
    doc = {
        "what_this_measures": "the cost of the contact layer in observe mode against a build "
                              "where its config block does not exist",
        "contact_accuracy": "NOT_MEASURED",
        "method": {
            "fresh_process_per_measurement": True,
            "why": "a second arm in the same interpreter inherits the first's CUDA allocator "
                   "state, cuDNN autotuning cache and Python heap, and "
                   "torch.cuda.max_memory_allocated is a process-lifetime high-water mark - "
                   "so an in-process A/B can only report the first arm's peak or higher",
            "cuda_sync": True,
            "amortisation": "GPU stages are timed per chunk and CPU stages per frame; every "
                            "number reported is per-frame amortised, and chunk-level time is "
                            "never compared with per-frame time",
            "seconds_per_run": a.seconds,
            "repeats_per_arm": a.repeats,
            "arms": {"baseline": "the contact_detection config block is ABSENT ENTIRELY",
                     "observe": "block present, enabled, action observe, locked operating "
                                "point"},
        },
        "operating_point": locked,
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
                r = run_child(arm, video, start, a.seconds, block)
                runs[arm].append(r)
                print(f"  {label:<8} {arm:<9} rep{rep + 1}  "
                      f"{r['frames']:4d} frames  "
                      f"{r['end_to_end_ms_per_frame']:8.3f} ms/frame  "
                      f"{r['fps_end_to_end']:7.2f} fps  "
                      f"vram {r['peak_vram_mb']:8.1f} MB  "
                      f"contact {r['contact_ms_per_frame']:.4f} ms")

        def agg(arm, key):
            vals = [r[key] for r in runs[arm] if r.get(key) is not None]
            return None if not vals else round(statistics.median(vals), 4)

        base_ms = agg("baseline", "end_to_end_ms_per_frame")
        obs_ms = agg("observe", "end_to_end_ms_per_frame")
        base_vram = agg("baseline", "peak_vram_mb")
        obs_vram = agg("observe", "peak_vram_mb")
        node = {
            "why": why,
            "resolution": label,
            "frames": runs["baseline"][0]["frames"],
            "device": runs["baseline"][0]["device"],
            "chunk": runs["baseline"][0]["chunk"],
            "baseline": {
                "ms_per_frame": base_ms,
                "fps": agg("baseline", "fps_end_to_end"),
                "peak_vram_mb": base_vram,
                "rss_mb": agg("baseline", "rss_mb"),
                "contact_stage_present": any(r["contact_ms_per_frame"]
                                             for r in runs["baseline"]),
                "contact_key_in_manifest": runs["baseline"][0]["contact_key_in_manifest"],
            },
            "observe": {
                "ms_per_frame": obs_ms,
                "fps": agg("observe", "fps_end_to_end"),
                "peak_vram_mb": obs_vram,
                "rss_mb": agg("observe", "rss_mb"),
                "contact_stage_ms_per_frame": agg("observe", "contact_ms_per_frame"),
                "contact_stage_p95_ms": agg("observe", "contact_p95_ms"),
                "contact_stage_p99_ms": agg("observe", "contact_p99_ms"),
                "contact_key_in_manifest": runs["observe"][0]["contact_key_in_manifest"],
                "events_emitted": (runs["observe"][0].get("contact_stats") or {})
                                  .get("events_emitted"),
                "published_status_counts": (runs["observe"][0].get("contact_stats") or {})
                                           .get("published_status_counts"),
            },
            "delta": {
                "ms_per_frame": (None if (base_ms is None or obs_ms is None)
                                 else round(obs_ms - base_ms, 4)),
                "peak_vram_mb": (None if (base_vram is None or obs_vram is None)
                                 else round(obs_vram - base_vram, 1)),
            },
            "per_run": runs,
            "note": ("the end-to-end delta is dominated by run-to-run variance in the GPU "
                     "stages, which are three orders of magnitude larger than this layer. "
                     "The attributable cost is the CONTACT STAGE timing, which is measured "
                     "directly."),
        }
        doc["resolutions"][label] = node
        print(f"  {label:<8} MEDIAN  baseline {base_ms} ms/frame -> observe {obs_ms} "
              f"ms/frame   contact stage {node['observe']['contact_stage_ms_per_frame']} "
              f"ms/frame   VRAM delta {node['delta']['peak_vram_mb']} MB")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\n-> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
