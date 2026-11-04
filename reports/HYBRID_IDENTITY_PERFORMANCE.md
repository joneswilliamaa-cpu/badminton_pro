# Hybrid persistent player identity: performance

Source: `scripts/hybrid_identity_performance.py` → `outputs/hybrid_identity/hybrid_performance.json`
(measured 2026-10-09; RTX 3060 host, run with nothing else running). **Policy v3** (the
same-team merge fix, code `ed655152…`); the policy v2 run is kept as
`hybrid_performance_before_segment_fix.json` and is within noise of it (`HYBRID_IDENTITY_SEGMENT_REGRESSION.md` §8).

## Method

- Each session runs in a fresh process, so peak memory and "was torch / CUDA initialised" belong
  to that run alone.
- **Perception is not re-run.** Its wall time is the stored analysis's own.
- **The hybrid layer's cost is exactly what rollout `shadow` or `hybrid` adds after the
  production post-pass:** re-reading the frame records, one appearance decode, the base
  resolution (the persistent stack), the policy, and the comparison with production.
- **One answer** is one "Is this you?" re-resolution: a reference plus a second segment, so the
  base resolves again with an anchor. A lone "Which player?" answer is cheaper.

**Policy, declared in `config/hybrid_identity.yaml` before measuring.** PROPOSED; the owner
approves it.

- Long video (≥ 60 s): FPS drop from the hybrid layer ≤ 1 %.
- Short video: the added wall time is what a user waits, so the budget is absolute: ≤ 10 s.

## Results

| session | video | frames | perception FPS (stored) | production post-pass | **hybrid adds** | hybrid ms/frame | **FPS drop** | one answer | peak RSS | torch / CUDA | policy |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `upload_85833c4c32` | 120 s | 3,600 | 1.36 | 7.5 s | **9.6 s** (v2 9.4) | 2.7 | **0.36 %** (v2 0.35) | **2.3 s** | 222 MB | no / no | LONG: within |
| `upload_acde4ff912` | 10 s | 300 | 2.29 | 0.9 s | **1.3 s** | 4.4 | 0.99 % | (no second segment) | 167 MB | no / no | SHORT: within (1.3 s ≤ 10 s) |
| `upload_0e46ae10d1` | 10 s | 300 | 2.13 | 1.1 s | **1.0 s** | 3.2 | 0.68 % | 0.12 s | 164 MB | no / no | SHORT: within |

- **VRAM:** 0 MB added. The layer loads no model, never imports torch and never initialises
  CUDA.
- **Off** (the shipped state): the hook returns before reading anything, so the cost is 0.

## Reading the numbers

- **Long video.** Rollout `shadow` or `hybrid` costs about 0.35 % of end-to-end throughput, well
  inside the 1 % budget. Most of it is the second appearance decode. Reusing the production
  post-pass's frames would remove it; that is not done, because the production post-pass is not
  touched.
- **Short video.** About 1 s added. As a share, the 10-second clip sits at 1.00 %. This is why
  the short-video budget is absolute: on a very short clip the fixed costs are a large share of
  very little time. Earlier identity phases measured the same effect (the persistent manager's
  G7: 1.07 % with legacy itself at 0.73 %).
- **A question round-trip:** about 2.3 s per answer on a 2-minute video, and about 0.1 s on a
  10-second one.

Real time is not claimed: perception itself runs at 1.4–2.3 FPS on this host.
