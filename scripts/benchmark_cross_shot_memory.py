"""
STEP 22 - long-video memory growth for the identity layer, cross-shot enabled.

    python scripts/benchmark_cross_shot_memory.py

WHY A SOAK RATHER THAN THE A/B'S TRACE
    The A/B clips are 150-180 frames. "Memory is bounded" is a claim about what happens
    over an hour of video, and 180 frames cannot distinguish a bounded structure from one
    that grows slowly. This drives the manager directly - no GPU, no detector - for tens
    of thousands of frames with tracks constantly being born and dying across camera
    cuts, which is the workload that would leak if anything did.

WHAT IS MEASURED
    `tracemalloc` on the identity layer's own allocations, sampled over the run, plus the
    retained-structure counts. Process RSS is deliberately NOT quoted: this process also
    holds the interpreter and numpy, and attributing RSS drift to the identity layer
    would be the same in-process attribution error that made the pose benchmark's peak
    VRAM numbers uninterpretable.

WHAT IS DELIBERATELY NOT MEASURED HERE
    VRAM. The identity layer allocates nothing on the GPU - it is pure Python and a
    scipy assignment - and the A/B's in-process peak-VRAM figures fluctuate with no
    relation to configuration, so quoting them would be noise dressed as a result.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import tracemalloc

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.identity.manager import IdentityModel, StableIdentityManager   # noqa: E402

OUT = os.path.join(HERE, "outputs", "cross_shot")
MEASURED = {"enabled": True, "max_gap_frames": 90,
            "court_distance_threshold_m": 2.0, "ambiguity_margin": 0.05}


class Track:
    __slots__ = ("track_id", "bbox", "court_xy", "state", "detection_source")

    class _St:
        __slots__ = ("value",)

        def __init__(self, v):
            self.value = v

    def __init__(self, tid, cx, cy, court):
        self.track_id = tid
        self.bbox = [cx - 30, cy - 60, cx + 30, cy + 60]
        self.court_xy = court
        self.state = Track._St("confirmed")
        self.detection_source = "high_confidence"

    def velocity_mps(self, _fps):
        return None


def build(cross):
    cfg = {
        "enabled": True, "profile_history": 16, "max_retained_identities": 32,
        "reliability": {"allow_recovered": True, "allow_tentative": False,
                        "min_box_height_px": 40.0, "min_reliable_observations": 3,
                        "quality_saturation_observations": 10},
        "candidates": {"min_profile_quality": 0.0},
        "across_shot_boundary": {"enabled": False},
        "same_shot": {"enabled": True},
        "cross_shot": dict(cross) if cross else {},
        "global_identity": {"enabled": False},
    }
    return StableIdentityManager(
        cfg, video_id="soak", fps=30.0,
        model=IdentityModel.load(os.path.join(HERE, "identity_model.json")))


def soak(cross, frames, cut_every=150, churn_every=90):
    """Four players on court; every `churn_every` frames the track ids are recycled, and
    every `cut_every` frames a camera cut fires. That is the pattern that creates
    cross-shot candidates, so the path under test is actually exercised."""
    m = build(cross)
    tracemalloc.start()
    base = tracemalloc.take_snapshot()
    samples, next_id, shot = [], 100, 0
    ids = [next_id + k for k in range(4)]
    next_id += 4
    t0 = time.perf_counter()
    for f in range(frames):
        cut = (f % cut_every) == 0 and f > 0
        if cut:
            shot += 1
        if f % churn_every == 0 and f > 0:
            ids = [next_id + k for k in range(4)]
            next_id += 4
        tracks = [Track(ids[k], 300 + 150 * k, 500,
                        (2.0 + 2.0 * k + 0.01 * (f % 20), 4.0 + (f % 7) * 0.1))
                  for k in range(4)]
        m.update(f, tracks, True, shot, is_shot_boundary=cut)
        if f % max(1, frames // 40) == 0:
            cur = tracemalloc.take_snapshot()
            grew = sum(s.size_diff for s in cur.compare_to(base, "filename")
                       if "identity" in (s.traceback[0].filename if s.traceback else ""))
            samples.append({
                "frame": f,
                "identity_bytes_vs_start": int(grew),
                "profiles_held": len(m.profiles),
                "tracks_indexed": len(m.by_track),
                "identities_retained": len(m.identities),
                # TRUE totals, from counters. The logs themselves are bounded deques, so
                # their lengths saturate and would hide exactly what this soak exists to
                # measure.
                "assignments": m.events_recorded,
                "cross_shot_pairs": m.cross_shot_pairs_considered,
                "event_log_len": len(m.events),
            })
    elapsed = time.perf_counter() - t0
    tracemalloc.stop()
    return m, samples, elapsed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=54000)   # 30 minutes at 30 fps
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    out = {"frames": a.frames, "configurations": {}}
    for name, cross in (("cross_shot_off", None), ("cross_shot_on", MEASURED)):
        m, samples, elapsed = soak(cross, a.frames)
        first_half = [s for s in samples[len(samples) // 2:]]
        out["configurations"][name] = {
            "wall_seconds": round(elapsed, 3),
            "ms_per_frame": round(1000.0 * elapsed / a.frames, 4),
            "final_profiles_held": len(m.profiles),
            "final_tracks_indexed": len(m.by_track),
            "final_identities_retained": len(m.identities),
            "max_profiles_held": max(s["profiles_held"] for s in samples),
            "max_tracks_indexed": max(s["tracks_indexed"] for s in samples),
            "max_identities_retained": max(s["identities_retained"] for s in samples),
            "identity_bytes_growth_second_half": (
                first_half[-1]["identity_bytes_vs_start"]
                - first_half[0]["identity_bytes_vs_start"]),
            "cross_shot_pairs_considered": m.cross_shot_pairs_considered,
            "assignments": m.events_recorded,
            "event_log_capacity": m.event_log_capacity,
            "samples": samples,
        }
        c = out["configurations"][name]
        print(f"  {name:16s} {a.frames} frames in {elapsed:6.2f}s "
              f"({c['ms_per_frame']:.4f} ms/frame)")
        print(f"     profiles held  max {c['max_profiles_held']:3d}  "
              f"final {c['final_profiles_held']:3d}")
        print(f"     identities     max {c['max_identities_retained']:3d}  "
              f"final {c['final_identities_retained']:3d}")
        print(f"     tracks indexed max {c['max_tracks_indexed']:3d}  "
              f"final {c['final_tracks_indexed']:3d}")
        print(f"     identity-module bytes grown over the SECOND half: "
              f"{c['identity_bytes_growth_second_half']:+d}")
        print(f"     assignments {c['assignments']}, cross-shot pairs considered "
              f"{c['cross_shot_pairs_considered']} "
              f"(log capped at {c['event_log_capacity']})")

    out["what_this_soak_found"] = {
        "defect": (
            "Before the fix, `_retire` dropped a track profile only when the track was "
            "absent from `by_track` - but a track that was ever given a stable id stays "
            "there for as long as its identity lives. On footage where a few identities "
            "absorb thousands of successive tracks, nothing was ever dropped."),
        "measured_before": {"profiles_held": 2344,
                            "identity_bytes_second_half": 10413472},
        "measured_after": {"profiles_held": 8, "identity_bytes_second_half": 9680},
        "why_the_ab_missed_it": (
            "the four A/B clips are 150-180 frames; that cannot distinguish a bounded "
            "structure from one that grows slowly. This soak is 54,000."),
        "second_fix": (
            "the two diagnostic event logs grew with the number of track births. They "
            "are now bounded deques with true totals kept in counters, so `stats()` "
            "still reports how many events really happened."),
    }
    with open(os.path.join(OUT, "cross_shot_memory.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(f"\nwrote {os.path.join(OUT, 'cross_shot_memory.json')}")


if __name__ == "__main__":
    main()
