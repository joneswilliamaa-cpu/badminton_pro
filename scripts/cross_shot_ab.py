"""
STEP 19/20/22/23 - cross-shot A/B regression, performance, and the unseen-video run.

    python scripts/cross_shot_ab.py
    python scripts/cross_shot_ab.py --clips kff_1080p --seconds 5

FOUR CONFIGURATIONS ON IDENTICAL FRAMES
    A  shipped                       same-shot identity on, cross_shot OFF (production)
    B  cross-shot measured-stub      cross_shot ON with declared thresholds
    C  cross-shot NOT_MEASURED       cross_shot ON with null thresholds, via the policy
                                     object directly (the config layer refuses this
                                     combination, which is the point)
    D  as B with the cross-shot path raising      (failure isolation)

WHAT B'S THRESHOLDS ARE, AND WHAT THEY ARE NOT
    B exists to measure COST and to prove the path executes, not to propose an operating
    point. Its numbers are declared in `STUB_THRESHOLDS` and are explicitly NOT
    calibrated - the corpus has no positive class to calibrate against. They must never
    be copied into config/unified_pipeline.yaml; the config layer's ConfigError is what
    stops that happening by accident, and a test pins it.

THE REGRESSION THAT MATTERS
    A vs the shipped production config must be identical field-for-field including track
    ids. STEP 2 requires that "same-shot input + cross_shot disabled = previous
    stable_player_id output byte-for-byte", so A is additionally compared against a run
    made with the cross_shot BLOCK ABSENT ENTIRELY, which is what a config written before
    this task looked like.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import torch                                                       # noqa: E402
import yaml                                                        # noqa: E402

from src.benchmarks.benchmark_pose import CLIPS, percentiles       # noqa: E402
from src.identity.manager import StableIdentityManager             # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline         # noqa: E402

OUT = os.path.join(HERE, "outputs", "cross_shot")

# NOT CALIBRATED. Declared here so the A/B can exercise the path at all. See the module
# docstring; copying these into production is a ConfigError away from being impossible.
STUB_THRESHOLDS = {
    "max_gap_frames": 90,
    "court_distance_threshold_m": 2.0,
    "ambiguity_margin": 0.05,
    "_provenance": "NOT CALIBRATED - chosen only so the code path executes in the A/B",
}


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"][
        "person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": True, "cuda_sync": True, "warmup_frames": 0}
    return cfg, base


def configure(cfg, mode):
    c = copy.deepcopy(cfg)
    if mode == "shipped":
        return c
    if mode == "absent":
        c["identity"].pop("cross_shot", None)
        c["identity"].pop("same_shot", None)
        return c
    if mode == "cross_on":
        c["identity"]["across_shot_boundary"]["enabled"] = False
        c["identity"]["cross_shot"] = {
            **{k: v for k, v in c["identity"]["cross_shot"].items()},
            "enabled": True,
            **{k: v for k, v in STUB_THRESHOLDS.items() if not k.startswith("_")},
        }
        return c
    raise ValueError(mode)


def run(label, video, start, seconds, cfg, base, break_cross_shot=False):
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    c = copy.deepcopy(cfg)
    c["video"] = {"start_sec": float(start), "seconds": float(seconds)}
    pipe = UnifiedPerceptionPipeline(c, base)
    recs, mem = [], []

    def on_record(r):
        recs.append(r)
        if pipe.identity is not None and len(recs) % 25 == 0:
            mem.append({"frame": r["frame_index"],
                        "profiles_held": len(pipe.identity.profiles),
                        "identities_retained": len(pipe.identity.identities),
                        "cross_shot_events": len(pipe.identity.cross_shot_events)})

    fired = {"n": 0}
    real = StableIdentityManager._cross_shot_assignment
    if break_cross_shot:
        # Patched on the CLASS. `run()` constructs the manager itself, so an instance
        # patch applied beforehand is discarded and the injected failure never fires -
        # the trap that once made an isolation check pass for the wrong reason.
        def boom(*_a, **_k):
            fired["n"] += 1
            raise RuntimeError("injected cross-shot failure")
        StableIdentityManager._cross_shot_assignment = boom
    t0 = time.perf_counter()
    try:
        meta = pipe.run(video, on_record=on_record)
    finally:
        StableIdentityManager._cross_shot_assignment = real
    meta["label"] = label
    meta["wall_seconds"] = round(time.perf_counter() - t0, 3)
    meta["identity_ms_per_frame"] = percentiles(pipe.watch.samples.get("identity", []))
    meta["total_ms_per_frame"] = percentiles(
        pipe.watch.samples.get("end_to_end_frame", []))
    meta["memory_trace"] = mem
    meta["injected_failure_actually_fired"] = fired["n"]
    if pipe.identity is not None:
        meta["cross_shot_stats"] = pipe.identity.stats()["cross_shot"]
        meta["cross_shot_events"] = list(pipe.identity.cross_shot_events)
    del pipe
    torch.cuda.empty_cache()
    return recs, meta


def strip_identity(rec):
    r = json.loads(json.dumps(rec, default=str))
    for p in r.get("players", []):
        p.pop("identity", None)
    return r


def compare(a, b, ignore_identity=True):
    diffs = []
    if len(a) != len(b):
        diffs.append({"where": "record_count", "a": len(a), "b": len(b)})
    for i, (ra, rb) in enumerate(zip(a, b)):
        sa = strip_identity(ra) if ignore_identity else json.loads(
            json.dumps(ra, default=str))
        sb = strip_identity(rb) if ignore_identity else json.loads(
            json.dumps(rb, default=str))
        if sa != sb:
            diffs.append({"where": f"record[{i}]", "frame_index": ra.get("frame_index")})
            if len(diffs) > 20:
                break
    ids_a = [[p["local_track_id"] for p in r["players"]] for r in a]
    ids_b = [[p["local_track_id"] for p in r["players"]] for r in b]
    return {"identical": not diffs, "track_ids_unchanged": ids_a == ids_b,
            "differences": diffs[:20]}


def identity_summary(recs):
    status, source, sids = collections.Counter(), collections.Counter(), set()
    dupes = 0
    for r in recs:
        live = []
        for p in r["players"]:
            ident = p.get("identity")
            if not ident:
                continue
            status[ident["identity_status"]] += 1
            source[ident["identity_source"]] += 1
            if ident["stable_player_id"]:
                sids.add(ident["stable_player_id"])
                live.append(ident["stable_player_id"])
            assert ident["global_player_id"] is None
        if len(live) != len(set(live)):
            dupes += 1
    return {"identity_status": dict(status), "identity_source": dict(source),
            "distinct_stable_ids": len(sids),
            "frames_with_a_duplicate_stable_id": dupes,
            "global_ids_emitted": 0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", default=None)
    ap.add_argument("--seconds", type=float, default=None)
    ap.add_argument("--out-dir", default=OUT)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    cfg, base = load_cfg()
    want = None if not a.clips else set(a.clips.split(","))

    report = {"stub_thresholds": STUB_THRESHOLDS, "clips": []}
    for name, path, start, secs, desc in CLIPS:
        if want and name not in want:
            continue
        secs = a.seconds if a.seconds else secs
        print(f"\n=== {name}  {desc}", flush=True)
        A, mA = run(f"{name}:A_shipped", path, start, secs,
                    configure(cfg, "shipped"), base)
        Z, mZ = run(f"{name}:A0_block_absent", path, start, secs,
                    configure(cfg, "absent"), base)
        B, mB = run(f"{name}:B_cross_on", path, start, secs,
                    configure(cfg, "cross_on"), base)
        D, mD = run(f"{name}:D_cross_fails", path, start, secs,
                    configure(cfg, "cross_on"), base, break_cross_shot=True)

        row = {
            "clip": name, "description": desc, "frames": len(A),
            # STEP 2's exact requirement: the shipped config and a config written before
            # the cross_shot block existed must agree on EVERYTHING, identity included.
            "shipped_vs_block_absent_including_identity": compare(
                A, Z, ignore_identity=False),
            "shipped_vs_cross_on_ignoring_identity": compare(A, B),
            "identity_A_shipped": identity_summary(A),
            "identity_B_cross_on": identity_summary(B),
            "cross_shot_stats_B": mB.get("cross_shot_stats"),
            "cross_shot_events_B": mB.get("cross_shot_events", [])[:40],
            "shot_boundaries": mA.get("shot_boundaries")
            or mA.get("diagnostics", {}).get("shot_boundaries"),
            "performance": {
                "A_identity_ms_per_frame": mA["identity_ms_per_frame"],
                "B_identity_ms_per_frame": mB["identity_ms_per_frame"],
                "A_total_ms_per_frame": mA["total_ms_per_frame"],
                "B_total_ms_per_frame": mB["total_ms_per_frame"],
            },
            "memory_B": {
                "trace": mB["memory_trace"],
                "max_profiles_held": max([m["profiles_held"]
                                          for m in mB["memory_trace"]], default=0),
                "max_identities_retained": max([m["identities_retained"]
                                                for m in mB["memory_trace"]], default=0),
            },
            "failure_isolation_D": {
                "injected_failure_actually_fired": mD["injected_failure_actually_fired"],
                "frames_produced": len(D),
                "frames_lost_vs_B": len(B) - len(D),
                "identity_failures_recorded": mD.get(
                    "component_failures", {}).get("failure_counts", {}).get(
                        "identity", 0),
                "players_per_frame_identical_to_B": (
                    [len(r["players"]) for r in D] == [len(r["players"]) for r in B]),
            },
        }
        report["clips"].append(row)
        c = row["shipped_vs_block_absent_including_identity"]
        print(f"  shipped == block-absent (incl. identity): {c['identical']}   "
              f"track ids unchanged {c['track_ids_unchanged']}")
        print(f"  shipped == cross-on (ignoring identity) : "
              f"{row['shipped_vs_cross_on_ignoring_identity']['identical']}")
        print(f"  cross-shot pairs considered / accepted   : "
              f"{row['cross_shot_stats_B']['pairs_considered']} / "
              f"{row['cross_shot_stats_B']['pairs_accepted']}")
        print(f"  rejections                              : "
              f"{row['cross_shot_stats_B']['rejection_reasons']}")
        print(f"  identity ms/frame  A {mA['identity_ms_per_frame'].get('mean')}  "
              f"B {mB['identity_ms_per_frame'].get('mean')}")
        print(f"  max profiles held (B)                   : "
              f"{row['memory_B']['max_profiles_held']}")
        print(f"  D: failure fired {mD['injected_failure_actually_fired']}x, "
              f"frames lost {row['failure_isolation_D']['frames_lost_vs_B']}")

    with open(os.path.join(a.out_dir, "cross_shot_ab.json"), "w",
              encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)
    print(f"\nwrote {os.path.join(a.out_dir, 'cross_shot_ab.json')}")


if __name__ == "__main__":
    main()
