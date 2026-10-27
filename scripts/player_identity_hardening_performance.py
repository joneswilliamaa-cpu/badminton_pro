"""
Cost of the identity layer per MODE (legacy = BASELINE v1, v3_rejected = V3, candidate = V4),
plus the kinematically validated analytics, measured on stored analyses. CPU only.

    python scripts/player_identity_hardening_performance.py               # V3 record (legacy, v3)
    python scripts/player_identity_hardening_performance.py --v4          # V4 record (all three)
    python scripts/player_identity_hardening_performance.py --v5          # V5 record (legacy, V4, V5)
    python scripts/player_identity_hardening_performance.py --v6          # V6 record (+ V5.1, V6)

V6 modes: `v6` is V6 AS SHIPPED (both sources off); `v6_eval_full` is the benchmark-only
configuration with both candidate sources on (evaluation_only - refused by config validation,
so it is merged here directly), with the OCR disk cache OFF so every read is a real inference.

Each (session, mode) runs in a FRESH process, so peak resident memory and "was torch / CUDA
ever imported" belong to that run alone. BEFORE is the perception run as recorded in the
analysis document; the identity post-pass is added to its wall time for the end-to-end FPS.
Run on a quiet machine: a parallel test suite inflates every number here.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "hardening_performance.json")
SESSIONS = ("upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1")
MODES = ("legacy", "v3_rejected")        # the V3 record (hardening_performance.json)
V4_MODES = ("legacy", "v3_rejected", "candidate")
V4_OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "v4_performance.json")
V5_MODES = ("legacy", "candidate", "v5")
V5_OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "v5_performance.json")
# V5.1: the shipped v5_1 configuration, and the same with the adaptive body crops (arm F)
V51_MODES = ("legacy", "candidate", "v5", "v5_1", "v5_1_adaptive")
V51_OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "v5_1_performance.json")
V6_MODES = ("legacy", "candidate", "v5_1", "v6", "v6_eval_full")
V6_OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "v6_performance.json")
# The production candidate: V4 (the budget's reference), the two baselines it must not damage,
# the shipped candidate, and the candidate with both evidence sources on - which is the
# configuration the budget is scored against, because a providers-off configuration contains
# none of the cost the candidate exists to add.
PROD_MODES = ("legacy", "candidate", "v5_1", "v6", "v6_production",
              # arm P1 of the production benchmark - jersey only. It is the best-scoring arm,
              # and the embedding arm P2 scored WORSE, so this is the configuration whose cost
              # the budget actually has to be measured against.
              "v6_production_jersey",
              "v6_production_eval_full")
PROD_OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark",
                        "production_performance.json")
EVAL_FULL = ("v6_eval_full", "v6_production_eval_full", "v6_production_jersey")
# the persistent identity manager as shipped (no model; answers from the configured store -
# none exist for these sessions), against production (legacy), V4 (the budget's reference),
# V5.1 and V6-P
PERSISTENT_MODES = ("legacy", "candidate", "v5_1", "v6_production", "persistent")
PERSISTENT_OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark",
                              "persistent_performance.json")


def ollama_vram_mb():
    """VRAM the Ollama server holds for loaded models (its own process: not in torch's count)."""
    import urllib.request
    try:
        ps = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=5).read())
        return round(sum(m.get("size_vram") or 0 for m in ps.get("models") or []) / 2 ** 20, 1)
    except Exception:                                                     # noqa: BLE001
        return None


def one(session: str, mode: str) -> dict:
    import psutil
    proc = psutil.Process()
    from src.components import player_identity as CPI
    from src.config_validation import (resolve_player_identity_config,
                                       resolve_player_performance_analytics_config)
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import resolve_player_identity as RPI
    base_path = os.path.join(ROOT, "outputs", "analysis_pre_identity", f"{session}.json")
    base = json.load(open(base_path, encoding="utf-8"))
    cfg = RPI.production_config()
    import yaml
    from src.identity import player_identity as PI
    # from the yaml AS WRITTEN: a resolved config already carries legacy's forced values
    sec = yaml.safe_load(open(os.path.join(ROOT, "config", "player_identity.yaml"),
                              encoding="utf-8"))["player_identity"]
    if mode in EVAL_FULL:
        from src.identity import player_identity_v6_evidence as EV
        use_reid = mode != "v6_production_jersey"
        icfg = PI.merge_config(dict(
            sec, mode=("v6" if mode == "v6_eval_full" else "v6_production"),
            v6={"evaluation_only": True,
                "jersey": {"enabled": True, "provider": "qwen3_vl_8b_ollama"},
                "reid": {"enabled": use_reid,
                         "provider": ("person_detector_dinov2_backbone" if use_reid
                                      else "none")}}))
        # the OCR cache is bypassed on purpose: a cached read measures the cache, not the cost
        orig = EV.make_jersey
        EV.make_jersey = lambda name, purpose="identity", **k: orig(name, purpose,
                                                                    cache_dir=None)
    elif mode == "v5_1_adaptive":
        c51 = copy.deepcopy(sec.get("v5_1") or {})
        c51.setdefault("body_crops", {})["adaptive_selection"] = True
        icfg = resolve_player_identity_config({"player_identity": dict(sec, mode="v5_1",
                                                                       v5_1=c51)})
        assert icfg["mode"] == "v5_1" and icfg["v5_1"]["body_crops"]["adaptive_selection"]
    else:
        icfg = resolve_player_identity_config({"player_identity": dict(sec, mode=mode)})
        assert icfg["mode"] == mode and (mode == "legacy") != icfg["swap"]["enabled"]
    # never import torch here: whether the identity layer imports it is itself measured
    _t = sys.modules.get("torch")
    vram0 = _t.cuda.memory_allocated() if _t is not None and _t.cuda.is_available() else None
    ov0 = ollama_vram_mb() if mode in EVAL_FULL else None
    t0, c0 = time.perf_counter(), time.process_time()
    res = CPI.resolve_jsonl(base["jsonl"], base["video"], icfg)
    t1, c1 = time.perf_counter(), time.process_time()
    agg = CPI.persistent_player_records(base["jsonl"], res,
                                        resolve_player_performance_analytics_config(cfg))
    t2, c2 = time.perf_counter(), time.process_time()
    frames = res["stats"]["frames"]
    mi = proc.memory_info()
    peak = getattr(mi, "peak_wset", None) or getattr(mi, "peak_rss", None) or mi.rss
    before_wall = base.get("wall_seconds")
    app = res.get("appearance_run") or {}
    return {
        "session": session, "mode": mode, "frames": frames,
        "BEFORE": {"pipeline_wall_seconds": before_wall,
                   "pipeline_fps_end_to_end": base.get("fps_end_to_end")
                   or (round(frames / before_wall, 4) if before_wall else None),
                   "peak_vram_mb": base.get("peak_vram_mb")},
        "identity_wall_seconds": round(t1 - t0, 3),
        "identity_cpu_seconds": round(c1 - c0, 3),
        "identity_ms_per_frame": round(1000 * (t1 - t0) / frames, 3),
        "identity_fps": round(frames / (t1 - t0), 1),
        "validated_analytics_wall_seconds": round(t2 - t1, 3),
        "post_pass_ms_per_frame": round(1000 * (t2 - t0) / frames, 3),
        "pipeline_plus_post_pass_fps": (round(frames / (before_wall + (t2 - t0)), 4)
                                        if before_wall else None),
        "breakdown_seconds": res.get("timing_seconds"),
        "video_pass": {k: app.get(k) for k in (
            "frames_decoded", "crops_embedded", "decode_seconds", "embed_seconds",
            "lower_body_crops", "lower_body_seconds", "reid", "reid_seconds",
            "partial_requested", "partial_crops", "partial_seconds",
            "observations_with_partial_crop")},
        "peak_rss_mb": round(peak / 2 ** 20, 1),
        "torch_imported": "torch" in sys.modules,
        "cuda_initialised": bool("torch" in sys.modules and
                                 getattr(sys.modules["torch"], "cuda", None) and
                                 sys.modules["torch"].cuda.is_initialized()),
        "gpu_used": False if "torch" not in sys.modules else None,
        "participants": len(agg["participants"]),
        "identity_version": res.get("identity_version"),
        "v5_timing": (res.get("v5") or {}).get("timing"),
        "camera_cuts": len(res.get("camera_cuts") or []) if "camera_cuts" in res else None,
        "extra_vram_bytes": (None if vram0 is None else
                             sys.modules["torch"].cuda.memory_allocated() - vram0),
        "v6": None if mode not in ("v6", "v6_production") + EVAL_FULL else {
            "identity_crops": app.get("v6_identity_crops"),
            "jersey": {k: ((res.get("v5") or {}).get("v6") or {}).get("jersey", {}).get(k)
                       for k in ("ocr_reads", "chains_read", "ocr_latency_s",
                                 "batches_with_jersey", "resolved_by_jersey", "conflicts")},
            "torch_peak_vram_mb": (round(sys.modules["torch"].cuda.max_memory_allocated()
                                         / 2 ** 20, 1)
                                   if "torch" in sys.modules and
                                   sys.modules["torch"].cuda.is_available() else None),
            "ollama_vram_mb_before": ov0,
            "ollama_vram_mb_after": ollama_vram_mb() if mode in EVAL_FULL else None},
        # Brief section 32: the stages reported SEPARATELY. The purity pass is new, so it gets
        # its own line rather than disappearing into the resolver's total.
        "stages_seconds": None if mode not in ("v6_production", "v6") + EVAL_FULL else {
            "purity": ((res.get("v5") or {}).get("timing") or {}).get("purity_s"),
            "jersey_ocr": ((res.get("v5") or {}).get("timing") or {}).get("jersey_s"),
            "reid_embedding": app.get("reid_seconds"),
            "gallery_scoring": ((res.get("v5") or {}).get("timing") or {}).get(
                "gallery_scoring_s"),
            "assignment": ((res.get("v5") or {}).get("timing") or {}).get("assignment_s"),
            "confirmation_windows": ((res.get("v5") or {}).get("timing") or {}).get(
                "window_checks_s"),
            "recovery_windows": ((res.get("v5") or {}).get("timing") or {}).get(
                "recovery_window_s"),
            "ingest": (res.get("timing_seconds") or {}).get("ingest_s"),
            "tracklet_purity_split_v4": (res.get("timing_seconds") or {}).get("purity_s"),
            "cross_cut_total": ((res.get("v5") or {}).get("timing") or {}).get("total_s"),
        },
        "purity": None if mode not in ("v6_production",) + EVAL_FULL else
        ((res.get("v5") or {}).get("purity") or {}),
    }


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--one":
        print("RESULT " + json.dumps(one(sys.argv[2], sys.argv[3])))
        return
    v4, v5, v51 = "--v4" in sys.argv, "--v5" in sys.argv, "--v5_1" in sys.argv
    v6, prod = "--v6" in sys.argv, "--production" in sys.argv
    pers = "--persistent" in sys.argv
    modes, out_path = ((PERSISTENT_MODES, PERSISTENT_OUT) if pers else
                       (PROD_MODES, PROD_OUT) if prod else
                       (V6_MODES, V6_OUT) if v6 else
                       (V51_MODES, V51_OUT) if v51 else (V5_MODES, V5_OUT) if v5 else
                       (V4_MODES, V4_OUT) if v4 else (MODES, OUT))
    runs = []
    for s in SESSIONS:
        for mode in modes:
            p = subprocess.run([sys.executable, "-W", "ignore", os.path.abspath(__file__),
                                "--one", s, mode], cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            line = next((ln for ln in p.stdout.splitlines() if ln.startswith("RESULT ")),
                        None)
            if line is None:
                runs.append({"session": s, "mode": mode, "error": p.stderr[-800:]})
                continue
            r = json.loads(line[7:])
            runs.append(r)
            print(s, mode, r["identity_ms_per_frame"], "ms/frame identity;",
                  r["post_pass_ms_per_frame"], "ms/frame incl. analytics; fps",
                  r["pipeline_plus_post_pass_fps"], "; rss", r["peak_rss_mb"],
                  "MB; torch", r["torch_imported"])
    json.dump({"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "runs": runs},
              open(out_path, "w"), indent=1)
    print("written", out_path)


if __name__ == "__main__":
    main()
