"""
Cost of the persistent player identity layer, measured on stored analyses.

    python scripts/player_identity_performance.py

BEFORE = the perception run as recorded in the analysis document (detector + tracker +
analytics; wall time, end-to-end FPS, peak VRAM). AFTER = that run plus this layer's
post-pass, measured here in a fresh process: wall time, CPU time, peak resident memory,
whether torch / CUDA was ever imported, and the appearance (ReID-substitute) share.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SESSIONS = ("upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1")
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "performance.json")


def peak_rss_mb():
    try:
        import psutil
        p = psutil.Process()
        mi = p.memory_info()
        peak = getattr(mi, "peak_wset", None) or getattr(mi, "peak_rss", None) or mi.rss
        return round(peak / 2 ** 20, 1)
    except Exception:                                                     # noqa: BLE001
        return None


def measure(session: str, appearance: bool) -> dict:
    from src.identity import player_identity as PI
    from src.identity import player_identity_io as IO
    from src.components import player_identity as CPI
    from src.config_validation import resolve_player_performance_analytics_config
    base_path = os.path.join(ROOT, "outputs", "analysis_pre_identity", f"{session}.json")
    if not os.path.exists(base_path):
        base_path = os.path.join(ROOT, "outputs", "analysis", f"{session}.json")
    base = json.load(open(base_path, encoding="utf-8"))
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import resolve_player_identity as RPI
    cfg = RPI.production_config()
    from src.config_validation import resolve_player_identity_config
    icfg = resolve_player_identity_config(cfg)
    icfg["appearance"] = appearance
    t0, c0 = time.perf_counter(), time.process_time()
    res = CPI.resolve_jsonl(base["jsonl"], base["video"], icfg)
    t1, c1 = time.perf_counter(), time.process_time()
    agg = CPI.persistent_player_records(base["jsonl"], res,
                                        resolve_player_performance_analytics_config(cfg))
    t2, c2 = time.perf_counter(), time.process_time()
    frames = res["stats"]["frames"]
    before_wall = base.get("wall_seconds")
    after_wall = (before_wall or 0) + (t2 - t0)
    return {
        "session": session, "frames": frames, "appearance": appearance,
        "BEFORE": {"pipeline_wall_seconds": before_wall,
                   "pipeline_fps_end_to_end": base.get("fps_end_to_end"),
                   "peak_vram_mb": base.get("peak_vram_mb"),
                   "identity_stage_ms_per_frame_online_layer":
                       (base.get("stage_timing") or {}).get("identity")},
        "AFTER": {"identity_post_pass_wall_seconds": round(t1 - t0, 3),
                  "persistent_analytics_wall_seconds": round(t2 - t1, 3),
                  "post_pass_total_wall_seconds": round(t2 - t0, 3),
                  "post_pass_cpu_seconds": round(c2 - c0, 3),
                  "post_pass_ms_per_frame": round(1000 * (t2 - t0) / max(1, frames), 3),
                  "pipeline_plus_post_pass_fps": (round(frames / after_wall, 4)
                                                  if before_wall else None),
                  "breakdown_seconds": res["timing_seconds"],
                  "appearance_video_pass": {k: (res.get("appearance_run") or {}).get(k)
                                            for k in ("frames_decoded", "crops_embedded",
                                                      "decode_seconds", "embed_seconds",
                                                      "total_seconds")}},
    }


def main():
    out = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "runs": []}
    for s in SESSIONS:
        for app in (False, True):
            r = measure(s, app)
            out["runs"].append(r)
            print(s, "appearance" if app else "no-appearance",
                  r["AFTER"]["post_pass_total_wall_seconds"], "s",
                  r["AFTER"]["post_pass_ms_per_frame"], "ms/frame")
    out["process"] = {"peak_resident_mb": peak_rss_mb(),
                      "torch_imported": "torch" in sys.modules,
                      "cuda_initialised": bool("torch" in sys.modules and
                                               sys.modules["torch"].cuda.is_initialized()),
                      "gpu_memory_used_by_post_pass_mb": 0.0 if "torch" not in sys.modules
                      else None}
    json.dump(out, open(OUT, "w"), indent=1)
    print(json.dumps(out["process"]))


if __name__ == "__main__":
    main()
