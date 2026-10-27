"""
Perception-only run for an identity BENCHMARK clip - the production configuration, no
identity layer, no session registry, its own output folder.

    python scripts/player_identity_perceive.py --video X.mp4 --start 560 --seconds 180 --name heldout_compilation_560

WHY NOT scripts/analyse_video.py
    analyse_video names its session from the video's FILENAME alone, so a second segment of a
    video already analysed would overwrite that analysis; and it runs the identity layer, whose
    output must not exist for a test clip until its ground truth is labelled and frozen.

Writes outputs/player_identity_benchmark/perception/<name>.jsonl and <name>.meta.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
OUT = os.path.join(HERE, "outputs", "player_identity_benchmark", "perception")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--name", required=True)
    a = ap.parse_args()
    import yaml
    from src import experimental_full_stack as EFS
    from src.config_validation import apply_validated_thresholds
    from src.unified_pipeline import UnifiedPerceptionPipeline
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    cfg = EFS.build_production_config(cfg, domain_sport="badminton", domain_declared=True,
                                      enable_llm=False)
    cfg["video"] = {"start_sec": a.start, "seconds": a.seconds}
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    apply_validated_thresholds(cfg)
    os.makedirs(OUT, exist_ok=True)
    jsonl = os.path.join(OUT, f"{a.name}.jsonl")
    if os.path.exists(jsonl):
        raise SystemExit(f"refusing to overwrite {jsonl}")
    t0 = time.perf_counter()
    n = [0]
    pipe = UnifiedPerceptionPipeline(cfg, base)
    with open(jsonl + ".part", "w", encoding="utf-8") as fh:
        def on_record(rec):
            fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
            n[0] += 1
            if n[0] % 300 == 0:
                print(f"{a.name}: {n[0]} frames {time.perf_counter() - t0:.0f}s", flush=True)
        meta = pipe.run(a.video, on_record=on_record)
    os.replace(jsonl + ".part", jsonl)
    wall = time.perf_counter() - t0
    doc = {"name": a.name, "video": os.path.abspath(a.video), "start_sec": a.start,
           "seconds": a.seconds, "frames": n[0], "wall_seconds": round(wall, 2),
           "fps_end_to_end": round(n[0] / wall, 3) if wall else None,
           "peak_vram_mb": meta.get("peak_vram_mb"), "jsonl": jsonl,
           "stage_timing": {k: v.get("ms_per_frame")
                            for k, v in (meta.get("stage_timing") or {}).items()}}
    json.dump(doc, open(os.path.join(OUT, f"{a.name}.meta.json"), "w"), indent=1)
    print("DONE", json.dumps({k: doc[k] for k in ("name", "frames", "wall_seconds",
                                                    "fps_end_to_end")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
