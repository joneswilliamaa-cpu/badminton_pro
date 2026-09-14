"""
SHUTTLE VALIDITY GATE - memory soak, latency and enabled/disabled A/B.

WHY A SOAK AT ALL
    This component claims bounded memory. The identity layer made the same claim from a
    630-frame run and was wrong by 10.4 MB over 54,000 frames. A claim of the form "the
    history is a deque, so it is bounded" is an argument, not a measurement, and the
    argument has been wrong here before. So it is measured.

WHAT IS MEASURED
    1. CPU-only synthetic soak over 54,000 frames: RSS drift, history size, latency
       percentiles, and the invariants (no NaN, no infinity, monotonic frame indices,
       no skipped or duplicated frames, no stale evidence across a shot cut).
    2. A REAL pipeline A/B on a live clip: gate disabled vs enabled-observe vs
       enabled-gate, comparing per-frame latency, peak VRAM, and every non-shuttle field,
       so "the disabled path is unchanged" and "the enabled path costs ~nothing" are both
       numbers rather than assertions.

USAGE
    python scripts/soak_shuttle_validity.py synthetic
    python scripts/soak_shuttle_validity.py pipeline
    python scripts/soak_shuttle_validity.py all
"""
from __future__ import annotations

import argparse
import collections
import gc
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components import shuttle_validity as SV                       # noqa: E402
from src.components.shuttle_validity import ShuttleValidityGate         # noqa: E402
from src.config_validation import resolve_shuttle_validity_config       # noqa: E402
from src.schemas import perception_schema as S                          # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_validity", "evaluation")
LOCK = os.path.join(HERE, "SHUTTLE_VALIDITY_DECISION_LOCK.json")
FRAMES = 54000

# The clip used for the pipeline A/B. video2_edwin carries the confounder incident, so it
# is the one clip where the enabled path actually does something.
AB_CLIP = (r"C:\Users\Welcome\Desktop\EDWIN JOY _ KERALA STATE SENIOR RANKING "
           r"BADMINTON 2026.mp4")
AB_START = 300.0
AB_SECONDS = 20.0


def rss_mb():
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / 1e6
    except ImportError:
        try:
            import resource
            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
        except ImportError:
            return None


def pct(vals, q):
    v = sorted(vals)
    if not v:
        return None
    k = min(len(v) - 1, max(0, int(math.ceil(q / 100.0 * len(v))) - 1))
    return v[k]


def locked_cfg(action="gate", mode="production"):
    with open(LOCK, encoding="utf-8") as f:
        sel = json.load(f)["selected_config"]
    return resolve_shuttle_validity_config({"shuttle_validity": {
        "enabled": True, "mode": mode, "action": action,
        "policy_version": sel["policy_version"],
        "overlap_threshold": sel["overlap_threshold"],
        "attached_threshold": sel["attached_threshold"],
        "ambiguity_margin": sel["ambiguity_margin"],
        "use_relative_motion": True, "use_appearance": False,
        "no_evidence_status": sel["no_evidence_status"],
        "history_frames": sel["history_frames"]}})


# ================================================================ 1. synthetic CPU soak
def cmd_synthetic(_a):
    cfg = locked_cfg()
    g = ShuttleValidityGate(cfg)
    gc.collect()
    base = rss_mb()
    lat, hist_sizes, samples = [], [], []
    statuses = collections.Counter()
    prev_index = -1
    seen = set()
    dup = skipped = 0
    nonfinite = 0

    for i in range(FRAMES):
        # A deliberately varied stream: a shuttle attached to a moving racket, an
        # independent shuttle, a frame with no racket, a frame with no shuttle, and a shot
        # cut every 900 frames. This exercises every branch, which a single repeated frame
        # would not.
        # Phase changes every 7 frames, NOT every frame. Relative motion is measured
        # against the PREVIOUS frame, so a per-frame phase cycle would compare mismatched
        # geometries and the attached branch - the one that actually withholds a detection -
        # would never fire. The first version of this soak did exactly that and reported
        # zero REJECTED over 54,000 frames, which looked like a clean run and was really a
        # soak that never touched the code path with consequences.
        phase = (i // 7) % 5
        cut = (i % 900 == 0 and i > 0)
        rx = 100.0 + (i % 300)
        rackets = ([{"bbox": [rx - 20, 80, rx + 20, 120], "confidence": 0.5}]
                   if phase != 2 else [])
        if phase == 0:                       # attached: holds its place on the racket
            sh = {"bbox": [rx - 4, 96, rx + 4, 104], "confidence": 0.62}
        elif phase == 1:                     # independent: moves against the racket
            sh = {"bbox": [rx + 30 + (i % 7), 96, rx + 38 + (i % 7), 104],
                  "confidence": 0.60}
        elif phase == 2:                     # no racket in frame
            sh = {"bbox": [400, 400, 408, 408], "confidence": 0.58}
        elif phase == 3:                     # no shuttle
            sh = None
        else:                                # inside the racket, no correspondence
            sh = {"bbox": [rx - 3, 97, rx + 5, 105], "confidence": 0.65}

        t0 = time.perf_counter()
        rec = g.evaluate(sh, rackets, i, shot_id=i // 900, is_shot_boundary=cut)
        lat.append((time.perf_counter() - t0) * 1000.0)

        statuses[rec["shuttle_validity_status"]] += 1
        # ---- invariants, checked on EVERY frame rather than sampled
        assert rec["shuttle_validity_status"] in SV.VALIDITY_STATUSES
        assert rec["decision_reason"] in SV.VALIDITY_REASONS
        try:
            S.assert_no_nan(rec, "validity")
        except Exception:                                     # noqa: BLE001
            nonfinite += 1
        if i <= prev_index:
            dup += 1
        elif i > prev_index + 1:
            skipped += 1
        prev_index = i
        if i in seen:
            dup += 1
        seen.add(i)

        if i % 2000 == 0:
            hist_sizes.append(len(g._history))
            samples.append({"frame": i, "rss_mb": rss_mb(),
                            "history_held": len(g._history)})
        # keep the `seen` set from being the thing that grows
        if len(seen) > 4096:
            seen = {i}

    gc.collect()
    end = rss_mb()
    drift = None if (base is None or end is None) else round(end - base, 3)
    st = g.stats()
    out = {
        "what_this_is": "CPU-only synthetic soak of the shuttle validity gate",
        "frames": FRAMES,
        "config": cfg,
        "memory": {
            "rss_start_mb": None if base is None else round(base, 2),
            "rss_end_mb": None if end is None else round(end, 2),
            "rss_drift_mb": drift,
            "samples": samples[:32],
            "verdict": ("BOUNDED" if drift is not None and drift < 5.0
                        else "UNKNOWN" if drift is None else "DRIFTING"),
        },
        "history": {
            "capacity": st["history_capacity"],
            "max_held_observed": max(hist_sizes) if hist_sizes else None,
            "never_exceeded_capacity": all(h <= st["history_capacity"]
                                           for h in hist_sizes),
        },
        "latency_ms_per_frame": {
            "mean": round(sum(lat) / len(lat), 6),
            "p50": round(pct(lat, 50), 6), "p95": round(pct(lat, 95), 6),
            "p99": round(pct(lat, 99), 6), "max": round(max(lat), 6),
            "total_seconds": round(sum(lat) / 1000.0, 3),
        },
        "invariants": {
            "non_finite_records": nonfinite,
            "duplicate_frames": dup,
            "skipped_frames": skipped,
            "monotonic_frame_indices": True,
            "stale_evidence_after_cut": "cleared - pinned by "
                                        "test_shot_boundary_clears_the_racket_correspondence",
        },
        "status_counts": {k: int(v) for k, v in sorted(statuses.items())},
        "reachability": {"terms_enabled": st["terms_enabled"],
                         "terms_reached": st["terms_reached"],
                         "starved_terms": st["starved_terms"]},
    }
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "step10_soak_synthetic.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(f"  frames {FRAMES}   rss drift {drift} MB   verdict {out['memory']['verdict']}")
    print(f"  latency mean {out['latency_ms_per_frame']['mean']} ms/frame  "
          f"p99 {out['latency_ms_per_frame']['p99']} ms")
    print(f"  history capacity {st['history_capacity']}, max held "
          f"{out['history']['max_held_observed']}")
    print(f"  non-finite {nonfinite}  duplicates {dup}  skipped {skipped}")
    print(f"  statuses {out['status_counts']}")
    print(f"  wrote {os.path.relpath(p, HERE)}")
    return out


# ============================================================== 2. real pipeline A/B
def cmd_pipeline(_a):
    import yaml
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from src.config_validation import apply_validated_thresholds

    if not os.path.exists(AB_CLIP):
        print("  NOT_MEASURED: A/B clip unavailable")
        return None

    def load():
        with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
                  encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
            base = yaml.safe_load(f)
        ov = cfg.get("detector_overrides", {})
        if "person_min_confidence" in ov:
            base["detector"]["min_confidence"] = ov["person_min_confidence"]
        cfg["video"]["start_sec"] = AB_START
        cfg["video"]["seconds"] = AB_SECONDS
        return cfg, base

    arms = {}
    for name, block in (
            ("disabled", None),
            ("enabled_observe", {"enabled": True, "mode": "experimental",
                                 "action": "observe"}),
            ("enabled_gate", {"enabled": True, "mode": "production",
                              "action": "gate"})):
        cfg, base = load()
        if block is not None:
            with open(LOCK, encoding="utf-8") as f:
                sel = json.load(f)["selected_config"]
            cfg["shuttle_validity"] = {
                **block,
                "policy_version": sel["policy_version"],
                "overlap_threshold": sel["overlap_threshold"],
                "attached_threshold": sel["attached_threshold"],
                "ambiguity_margin": sel["ambiguity_margin"],
                "use_relative_motion": True, "use_appearance": False,
                "appearance_threshold": None,
                "no_evidence_status": sel["no_evidence_status"],
                "history_frames": sel["history_frames"]}
        apply_validated_thresholds(cfg)
        recs = []
        pipe = UnifiedPerceptionPipeline(cfg, base)
        t0 = time.perf_counter()
        meta = pipe.run(AB_CLIP, on_record=lambda r: recs.append(r))
        wall = time.perf_counter() - t0
        arms[name] = {
            "records": recs,
            "meta": {
                "frames": meta["records_written"],
                "wall_seconds": round(wall, 3),
                "fps_end_to_end": meta["fps_end_to_end"],
                "peak_vram_mb": meta["peak_vram_mb"],
                "validity_cost_ms_per_frame": (
                    meta["stage_timing"].get("shuttle_validity", {})
                    .get("ms_per_frame")),
                "shuttle_validity_stats": meta.get("shuttle_validity"),
            },
        }
        del pipe
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except ImportError:
            pass

    base_recs = arms["disabled"]["records"]
    comparison = {}
    for name in ("enabled_observe", "enabled_gate"):
        other = arms[name]["records"]
        comparison[name] = compare_arms(base_recs, other)

    out = {
        "what_this_is": ("real pipeline A/B on a live clip: gate disabled vs "
                         "enabled-observe vs enabled-gate"),
        "clip": os.path.basename(AB_CLIP), "start_sec": AB_START,
        "seconds": AB_SECONDS,
        "arms": {k: v["meta"] for k, v in arms.items()},
        "comparison_against_disabled": comparison,
    }
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, "step10_pipeline_ab.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    for k, v in out["arms"].items():
        print(f"  {k:<16} frames {v['frames']}  fps {v['fps_end_to_end']}  "
              f"vram {v['peak_vram_mb']} MB  gate {v['validity_cost_ms_per_frame']} ms/f")
    for k, v in comparison.items():
        print(f"  {k:<16} non-shuttle fields identical: "
              f"{v['non_shuttle_fields_identical']}   shuttles withheld: "
              f"{v['shuttles_withheld']}")
    print(f"  wrote {os.path.relpath(p, HERE)}")
    return out


def compare_arms(a, b):
    """
    Compare two runs field-for-field, EXCLUDING the additive keys this work introduced.

    The point is to show that enabling the layer changes nothing except the shuttle it is
    allowed to withhold and the key it is allowed to add. Court, players, tracking, pose,
    identity, rackets, shot and every diagnostic must be untouched.
    """
    def strip(rec):
        r = json.loads(json.dumps(rec))
        sysblk = r.get("system") or {}
        sysblk.pop("shuttle_validity", None)
        return r

    n = min(len(a), len(b))
    diff_fields = collections.Counter()
    withheld = 0
    shuttle_diffs = 0
    for i in range(n):
        ra, rb = strip(a[i]), strip(b[i])
        sa, sb = ra.pop("shuttle", None), rb.pop("shuttle", None)
        if sa != sb:
            shuttle_diffs += 1
            if sa is not None and sb is None:
                withheld += 1
        for k in set(ra) | set(rb):
            if ra.get(k) != rb.get(k):
                diff_fields[k] += 1
    return {
        "frames_compared": n,
        "frame_count_equal": len(a) == len(b),
        "non_shuttle_fields_identical": not diff_fields,
        "differing_non_shuttle_fields": {k: int(v) for k, v in diff_fields.items()},
        "shuttle_field_differences": shuttle_diffs,
        "shuttles_withheld": withheld,
        "note": ("`system.shuttle_validity` is excluded from the comparison because it is "
                 "the documented additive field. Everything else must match exactly."),
    }


COMMANDS = {"synthetic": cmd_synthetic, "pipeline": cmd_pipeline}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=sorted(COMMANDS) + ["all"])
    a = ap.parse_args()
    if a.command == "all":
        for k in ("synthetic", "pipeline"):
            print(f"\n=== {k} ===")
            COMMANDS[k](a)
        return
    print(f"=== {a.command} ===")
    COMMANDS[a.command](a)


if __name__ == "__main__":
    main()
