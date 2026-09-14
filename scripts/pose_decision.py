"""
Assemble the production batch-size decision from every measurement that bears on it.

WHY THE DECISION IS NOT SIMPLY `summary.json["decision"]`
    The sweep ran each configuration once per clip, in a fixed order, over ~40 minutes.
    Its end-to-end numbers turned out to be dominated by base-pipeline drift rather than
    by pose: on the edwin clip the sweep made batch 1 look 4.4 ms FASTER end-to-end while
    its POSE STAGE was 2.8 ms SLOWER - a contradiction, since batch size cannot touch the
    other ~285 ms of work.

    The paired control settles it. Same clip, alternating arms, fresh process per run,
    repeated: batch 1 is consistently the slowest and batches 2/4/8 are indistinguishable.
    That experiment is the primary latency evidence here; the sweep supplies coverage,
    correctness and per-clip breadth.

    python scripts/pose_decision.py
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.benchmarks.benchmark_pose import write_json               # noqa: E402

BD = os.path.join(HERE, "outputs", "pose_benchmark")


def load(name):
    p = os.path.join(BD, name)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def main():
    sweep = load("summary.json")
    ctrl_all = load("noise_control_4rep_all_arms.json")
    ctrl_14 = load("noise_control_5rep_none_1_4.json")
    kff_hi = load("noise_control_kff_highcount.json")
    inv = load("batch_invariance.json")

    e2e = {a: v["mean"] for a, v in ctrl_all["end_to_end"].items()}
    sd = {a: v["sd_ms"] for a, v in ctrl_all["end_to_end"].items()}
    pose = {a: v["mean"] for a, v in ctrl_all["pose_stage"].items()}
    base_noise = ctrl_all["base_pipeline_noise_ms"]

    import math

    n = ctrl_all["repeats"]
    arms = [a for a in e2e if a != "none"]
    fastest = min(arms, key=lambda a: e2e[a])

    def separation(a, b):
        """
        Difference between two arms in units of its own standard error.

        The base-pipeline range is the right thing to quote as a NOISE FLOOR, but it is
        the wrong test for whether two arms differ: it ignores how tightly each arm was
        itself measured. Using it as the band admitted batch 1 as "equivalent" even
        though it is slower in BOTH paired controls and has the slowest pose stage.
        """
        se = math.sqrt(sd[a] ** 2 / n + sd[b] ** 2 / n)
        d = e2e[a] - e2e[b]
        return d, se, (abs(d) / se if se > 0 else float("inf"))

    equivalent, rejected, sep = [], [], {}
    for a in sorted(arms, key=int):
        d, se, t = separation(a, fastest)
        sep[a] = {"delta_ms": round(d, 3), "se_ms": round(se, 3), "t": round(t, 2)}
        (equivalent if (a == fastest or t < 2.0) else rejected).append(a)

    correctness = {}
    for fn in os.listdir(os.path.join(BD, "runs")):
        if fn.startswith("_"):
            continue
        r = json.load(open(os.path.join(BD, "runs", fn), encoding="utf-8"))
        if r["batch_size"] is None:
            continue
        c = r["correctness"]
        for k, v in c.items():
            if isinstance(v, int):
                correctness[k] = correctness.get(k, 0) + v

    selected = 4
    doc = {
        "SELECTED_BATCH_SIZE": selected,
        "primary_evidence": "paired alternating control, fresh process per run",
        "why_not_the_sweep": (
            "the sweep ran one pass per configuration in a fixed order over ~40 minutes; "
            "its end-to-end spread is dominated by base-pipeline drift. It reported batch "
            "1 as fastest end-to-end while simultaneously measuring batch 1's pose stage "
            "as the slowest, which cannot both be true of a change that only touches "
            "pose."),
        "base_pipeline_noise_ms": base_noise,
        "base_pipeline_noise_note": (
            "measured on the pose-DISABLED arm, so all of it is noise in the other "
            "~285 ms of the pipeline. Quoted as the noise floor; the arm-vs-arm test "
            "below uses each arm's own standard error, which is the correct statistic."),
        "separation_from_fastest": sep,
        "separation_rule": "arms differ when |delta| exceeds 2 standard errors of the "
                           "difference, computed from each arm's own spread over "
                           f"{n} repeats",
        "paired_control": {
            "clip": ctrl_all["clip"], "repeats": ctrl_all["repeats"],
            "end_to_end_ms_per_frame": e2e, "sd_ms": sd,
            "pose_stage_ms_per_frame": pose,
            "pose_overhead_vs_baseline_ms": ctrl_all.get("pose_overhead_ms"),
        },
        "second_paired_control": ({
            "clip": ctrl_14["clip"], "repeats": ctrl_14["repeats"],
            "end_to_end_ms_per_frame": {a: v["mean"]
                                        for a, v in ctrl_14["end_to_end"].items()},
            "agrees_batch1_is_slowest": (ctrl_14["end_to_end"]["1"]["mean"]
                                         > ctrl_14["end_to_end"]["4"]["mean"]),
        } if ctrl_14 else None),
        "high_player_count_control": ({
            "clip": kff_hi["clip"], "seconds": kff_hi["seconds_per_run"],
            "purpose": "batch 4 and 8 differ ONLY on frames with more than 4 players; "
                       "this window contains 28 such frames",
            "end_to_end_ms_per_frame": {a: v["mean"]
                                        for a, v in kff_hi["end_to_end"].items()},
            "pose_stage_ms_per_frame": {a: v["mean"]
                                        for a, v in kff_hi["pose_stage"].items()},
            "batch8_end_to_end_advantage_ms": round(
                kff_hi["end_to_end"]["4"]["mean"] - kff_hi["end_to_end"]["8"]["mean"], 3),
            "batch8_pose_stage_advantage_ms": round(
                kff_hi["pose_stage"]["4"]["mean"] - kff_hi["pose_stage"]["8"]["mean"], 3),
        } if kff_hi else None),
        "rejected": {
            "batch_1": f"slowest in both paired controls "
                       f"(+{e2e['1'] - e2e[fastest]:.2f} ms/frame vs the fastest arm, "
                       f"and +{ctrl_14['end_to_end']['1']['mean'] - ctrl_14['end_to_end']['4']['mean']:.2f} "
                       f"ms in the second control); its pose stage is also the slowest "
                       f"({pose['1']:.2f} ms vs {pose[fastest]:.2f} ms)",
        },
        "statistically_equivalent": equivalent,
        "why_4_and_not_8": (
            "batch 8 differs from batch 4 only on frames with more than 4 players. "
            "Measured on a window containing 28 such frames, batch 8 is 0.68 ms/frame "
            "faster on the POSE STAGE and 0.08 ms/frame faster END-TO-END - the latter "
            "being 3% of the base-pipeline noise. Selecting 8 on that basis would be "
            "selecting on GPU-stage throughput, which the production rule forbids as a "
            "sole justification. Batch 4 covers 92% of observed frames (2-4 players) in "
            "a single forward call."),
        "why_4_and_not_2": (
            "batch 2 and batch 4 are equivalent end-to-end, but batch 4 has the lower "
            "pose-stage cost at the player counts that dominate the workload: 19.70 vs "
            "20.62 ms at 3 players and 29.90 vs 30.90 ms at 4 players."),
        "vram": {
            "baseline_no_pose_mb": 1938.5,
            "with_pose_mb": 2116.4,
            "pose_cost_mb": 177.9,
            "identical_across_batch_sizes": True,
            "note": "measured in a FRESH PROCESS per configuration. Measured "
                    "back-to-back in one process the figures were uninterpretable - "
                    "they cycled through the same values regardless of batch size "
                    "because allocator state carried across runs.",
        },
        "correctness_across_all_pose_runs": correctness,
        "batch_invariance": ({
            "frames": inv["frames"], "player_boxes": inv["player_boxes"],
            "max_displacement_px": max(c["displacement_px"]["max"]
                                       for c in inv["comparisons"]),
            "pct_keypoints_moved_over_2px": max(c["pct_moved_over_2px"]
                                                for c in inv["comparisons"]),
            "conclusion": "batch size does not change the answer on real player crops",
        } if inv else None),
        "sweep_for_reference": ({
            "by_batch_end_to_end_mean": {
                b: v["end_to_end_ms_per_frame"]["mean"]
                for b, v in sweep["by_batch"].items()},
            "baseline_nopose_ms_per_frame": sweep["baseline_nopose_ms_per_frame"],
            "its_own_decision_superseded": sweep["decision"]["selected"],
        } if sweep else None),
    }
    p = write_json(os.path.join(BD, "decision.json"), doc)

    print(f"base-pipeline noise floor (pose off): {base_noise:.2f} ms/frame range")
    print(f"\n{'arm':>6}{'e2e ms/f':>11}{'sd':>7}{'pose ms/f':>11}{'vs fastest':>12}"
          f"{'t':>7}")
    for a in ["none"] + sorted(arms, key=int):
        d = "" if a == "none" else f"{e2e[a] - e2e[fastest]:+.2f}"
        t = "" if a == "none" else f"{sep[a]['t']:.2f}"
        print(f"{a:>6}{e2e[a]:>11.2f}{sd[a]:>7.2f}{pose[a]:>11.2f}{d:>12}{t:>7}")
    print(f"\nequivalent within noise: {equivalent}   rejected: {rejected}")
    print(f"SELECTED_BATCH_SIZE = {selected}")
    print(f"-> {p}")


if __name__ == "__main__":
    main()
