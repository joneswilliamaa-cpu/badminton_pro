"""
STEP 18 / 16 / 19 - cost, VRAM, failure isolation, bounded memory, and the disabled-mode
byte-identity check for PLAYER-RACKET-SHUTTLE ASSOCIATION.

    python scripts/benchmark_shuttle_association.py
    python scripts/benchmark_shuttle_association.py --only ab

Writes outputs/shuttle_association/evaluation/{benchmark,ab,soak,isolation}.json

WHAT IS MEASURED AND HOW IT IS AMORTISED
    Every timing is PER FRAME. GPU stages are timed once per chunk and CPU stages once per
    frame, so raw per-call durations are not comparable across stages - the pipeline's own
    Stopwatch already amortises, and nothing here prints a per-chunk number beside a
    per-frame one.

THE A/B IS THE LOAD-BEARING TEST
    "Disabled is byte-identical" is checked against a configuration in which the
    `player_racket_shuttle_association` BLOCK DOES NOT EXIST AT ALL - not merely against
    `enabled: false`. Those are different claims, and only the first one means a consumer
    written before this component existed sees exactly what it saw before.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time
import tracemalloc

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                          # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_association", "evaluation")

# One 720p source and one 1080p source, so the cost is reported per resolution rather than
# pooled across two very different frame sizes.
CLIPS = [
    ("edwin_720p", r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4",
     300.0, 1280, 720),
    ("kff_1080p", r"C:\Users\Welcome\Downloads\KFF Singapore Badminton Open 2026  Rankireddy_Shetty (IND) [4] vs Lee_Yang (TPE)  R16 - BWF TV (1080p, h264) - Trim.mp4",
     200.0, 1920, 1080),
]


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"][
        "person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    return cfg, base


def locked_block():
    """The calibrated operating point, read from the DECISION LOCK rather than restated,
    so the benchmark cannot measure a configuration that was never selected."""
    p = os.path.join(HERE, "PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        sel = json.load(f)["selected_config"]
    return {k: v for k, v in sel.items() if k != "enabled"}


def run(cfg, base, path, start, seconds, benchmark=True):
    import torch
    from src.unified_pipeline import UnifiedPerceptionPipeline
    c = copy.deepcopy(cfg)
    c["video"] = {"start_sec": float(start), "seconds": float(seconds)}
    c["benchmark"] = {"enabled": bool(benchmark), "cuda_sync": bool(benchmark),
                      "warmup_frames": 0}
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
    pipe = UnifiedPerceptionPipeline(c, base)
    recs = []
    meta = pipe.run(path, on_record=recs.append)
    if torch.cuda.is_available():
        meta["peak_reserved_mb"] = round(torch.cuda.max_memory_reserved() / 1e6, 1)
    del pipe
    return recs, meta


# ------------------------------------------------------------------------- STEP 18
def benchmark(cfg, base, seconds):
    block = locked_block()
    rows = {}
    for name, path, start, w, h in CLIPS:
        if not os.path.exists(path):
            rows[name] = {"status": "SOURCE MISSING"}
            continue
        off = copy.deepcopy(cfg)
        off["player_racket_shuttle_association"] = {
            **off.get("player_racket_shuttle_association", {}), "enabled": False}
        _, m_off = run(off, base, path, start, seconds)

        on = copy.deepcopy(cfg)
        if block is None:
            rows[name] = {"status": "NO DECISION LOCK - nothing calibrated to enable"}
            continue
        on["racket_association"] = {**on["racket_association"], "enabled": True}
        on["player_racket_shuttle_association"] = {**block, "enabled": True}
        _, m_on = run(on, base, path, start, seconds)

        def stage(m, key):
            s = m["stage_timing"].get(key)
            return None if s is None else s["ms_per_frame"]

        rows[name] = {
            "resolution": f"{w}x{h}",
            "frames": m_on["records_written"],
            "disabled": {
                "end_to_end_ms_per_frame": stage(m_off, "end_to_end_frame"),
                "fps": m_off["fps_end_to_end"],
                "peak_allocated_vram_mb": m_off["peak_vram_mb"],
                "peak_reserved_vram_mb": m_off.get("peak_reserved_mb"),
            },
            "enabled": {
                "end_to_end_ms_per_frame": stage(m_on, "end_to_end_frame"),
                "fps": m_on["fps_end_to_end"],
                "peak_allocated_vram_mb": m_on["peak_vram_mb"],
                "peak_reserved_vram_mb": m_on.get("peak_reserved_mb"),
                "shuttle_association_ms_per_frame": stage(m_on, "shuttle_association"),
                "racket_association_ms_per_frame": stage(m_on, "racket_association"),
            },
            "delta": {
                "end_to_end_ms_per_frame": round(
                    (stage(m_on, "end_to_end_frame") or 0)
                    - (stage(m_off, "end_to_end_frame") or 0), 4),
                "peak_allocated_vram_mb": round(
                    m_on["peak_vram_mb"] - m_off["peak_vram_mb"], 1),
            },
            "association_stats": m_on.get("player_racket_shuttle_association"),
            "note": "the enabled run also turns the RACKET layer on, because this layer "
                    "cannot run without it. The delta therefore covers BOTH layers and is "
                    "an upper bound on this one's cost; the per-stage timings separate "
                    "them.",
        }
        print(f"  {name:12s} {rows[name]['resolution']}  "
              f"e2e {rows[name]['disabled']['end_to_end_ms_per_frame']} -> "
              f"{rows[name]['enabled']['end_to_end_ms_per_frame']} ms/frame  "
              f"assoc {rows[name]['enabled']['shuttle_association_ms_per_frame']} "
              f"ms/frame  VRAM delta "
              f"{rows[name]['delta']['peak_allocated_vram_mb']} MB", flush=True)
    return rows


# -------------------------------------------------------------------- STEP 14 / 17
def ab(cfg, base, seconds):
    """
    Disabled must be byte-identical to a config in which the block does not exist.

    Also checks the ENABLED run for the things that must not move: track ids, player
    count, shuttle presence and the racket association itself.
    """
    name, path, start, _w, _h = CLIPS[0]
    if not os.path.exists(path):
        return {"status": "SOURCE MISSING"}

    absent = copy.deepcopy(cfg)
    absent.pop("player_racket_shuttle_association", None)
    a_recs, _ = run(absent, base, path, start, seconds, benchmark=False)

    disabled = copy.deepcopy(cfg)
    disabled["player_racket_shuttle_association"] = {
        **cfg.get("player_racket_shuttle_association", {}), "enabled": False}
    d_recs, _ = run(disabled, base, path, start, seconds, benchmark=False)

    same = (json.dumps(a_recs, sort_keys=True, default=str)
            == json.dumps(d_recs, sort_keys=True, default=str))
    key_diffs = sorted({k for a, d in zip(a_recs, d_recs)
                        for k in set(a["system"]) ^ set(d["system"])})

    out = {
        "clip": name, "frames": len(a_recs),
        "block_absent_vs_enabled_false_byte_identical": same,
        "system_key_differences": key_diffs,
    }

    block = locked_block()
    if block is not None:
        on = copy.deepcopy(cfg)
        on["racket_association"] = {**on["racket_association"], "enabled": True}
        on["player_racket_shuttle_association"] = {**block, "enabled": True}
        o_recs, meta = run(on, base, path, start, seconds, benchmark=False)
        out["enabled"] = {
            "track_ids_unchanged": all(
                [p["local_track_id"] for p in a["players"]]
                == [p["local_track_id"] for p in o["players"]]
                for a, o in zip(a_recs, o_recs)),
            "player_counts_unchanged": all(
                len(a["players"]) == len(o["players"])
                for a, o in zip(a_recs, o_recs)),
            "shuttle_presence_unchanged": all(
                (a["shuttle"] is None) == (o["shuttle"] is None)
                for a, o in zip(a_recs, o_recs)),
            "top_level_keys_unchanged": all(
                set(a) == set(o) for a, o in zip(a_recs, o_recs)),
            "only_new_system_key": sorted(
                {k for a, o in zip(a_recs, o_recs)
                 for k in set(o["system"]) - set(a["system"])}),
            "status_counts": (meta.get("player_racket_shuttle_association") or {})
            .get("status_counts"),
            "association_stats": meta.get("player_racket_shuttle_association"),
        }
    return out


# ------------------------------------------------------------------------- STEP 16
def isolation():
    """A component that raises must degrade ONE field and never stop the frame."""
    from src.components import shuttle_association as SA
    from src.unified_pipeline import UnifiedPerceptionPipeline

    class Boom:
        def associate(self, *a, **k):
            raise RuntimeError("injected failure")

    class Frame:
        index, timestamp, image = 5, 0.16, None

    class Tracker:
        shot_id = 1

    pipe = object.__new__(UnifiedPerceptionPipeline)
    pipe.isolate = True
    pipe.shuttle_assoc = Boom()
    pipe.assoc = object()
    pipe.tracker = Tracker()
    from src.unified_pipeline import ComponentFailure, Stopwatch
    pipe.failures = ComponentFailure()
    pipe.watch = Stopwatch(False, "cpu")
    rec = pipe._shuttle_association_for([], [], None, Frame(), False)
    return {
        "raised_out_of_the_pipeline": False,
        "status": rec["status"],
        "reason": rec["reason"],
        "names_a_pair": rec["associated_local_track_id"] is not None,
        "failure_recorded": dict(pipe.failures.counts),
        "first_error": pipe.failures.to_dict()["first_error_per_component"],
        "degraded_only_this_field": rec["status"] == SA.NOT_EVALUATED,
    }


# ------------------------------------------------------------------------- STEP 17
def soak(frames=54000):
    """
    Bounded memory over half an hour of 30 fps video, measured rather than asserted.

    The identity layer once claimed bounded memory from a 630-frame run and was wrong by
    10.4 MB over 54,000 frames. The pathological pattern here is CHURNING TRACK IDS with
    intermittent shuttles, which exercises both expiry rules at once.
    """
    from src.components.shuttle_association import ShuttleAssociator
    cfg = {"enabled": True, "association_threshold": 0.5, "ambiguity_margin": 0.05,
           "max_shuttle_gap_player_heights": 1.0, "use_temporal_evidence": True,
           "temporal_weight": 0.3, "temporal_expiry_frames": 5}
    a = ShuttleAssociator(cfg)
    tracemalloc.start()
    t0 = time.perf_counter()
    half = None
    max_support = 0
    for i in range(frames):
        tid = i // 300                       # a new track every 10 s, old ones die
        players = [{"local_track_id": tid, "bbox": [100, 100, 140, 200],
                    "provenance": "detected", "confirmed": True,
                    "racket_association": {"status": "ASSOCIATED",
                                           "racket_detection_id": 0,
                                           "association_score": 0.9}}]
        rackets = [{"bbox": [150, 140, 170, 160], "confidence": 0.7}]
        sh = ({"bbox": [158, 146, 166, 154], "confidence": 0.6}
              if i % 3 else None)            # shuttle on two frames in three
        a.associate(players, rackets, sh, i, shot_id=i // 900,
                    is_shot_boundary=(i % 900 == 0))
        max_support = max(max_support, len(a._support))
        if i == frames // 2:
            half = tracemalloc.get_traced_memory()[0]
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    wall = time.perf_counter() - t0
    return {
        "frames": frames,
        "ms_per_frame": round(1000.0 * wall / frames, 4),
        "support_entries_at_end": len(a._support),
        "max_support_entries_seen": max_support,
        "traced_bytes_at_half": half,
        "traced_bytes_at_end": cur,
        "drift_bytes_over_second_half": cur - half,
        "peak_traced_bytes": peak,
        "counter_totals": {k: v for k, v in a.stats().items()
                           if k.endswith("_counts") or k.startswith("frames")},
        "bounded": (cur - half) < 200_000 and len(a._support) <= 4,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--frames", type=int, default=54000)
    ap.add_argument("--only", default=None,
                    choices=["benchmark", "ab", "soak", "isolation"])
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    cfg, base = load_cfg()

    if a.only in (None, "isolation"):
        r = isolation()
        with open(os.path.join(OUT, "isolation.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1)
        print(f"  ISOLATION  {r}")

    if a.only in (None, "soak"):
        r = soak(a.frames)
        with open(os.path.join(OUT, "soak.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1)
        print(f"  SOAK       {a.frames} frames  {r['ms_per_frame']} ms/frame  "
              f"support<= {r['max_support_entries_seen']}  "
              f"drift {r['drift_bytes_over_second_half']} B  bounded={r['bounded']}")

    if a.only in (None, "ab"):
        r = ab(cfg, base, a.seconds)
        with open(os.path.join(OUT, "ab.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1)
        print(f"  A/B        byte-identical="
              f"{r.get('block_absent_vs_enabled_false_byte_identical')}  "
              f"{r.get('enabled', {})}")

    if a.only in (None, "benchmark"):
        r = benchmark(cfg, base, a.seconds)
        with open(os.path.join(OUT, "benchmark.json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1)


if __name__ == "__main__":
    main()
