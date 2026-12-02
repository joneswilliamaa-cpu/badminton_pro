# Round 006: performance revalidation

For the project owner and whoever sizes the production host. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, F and F2.

**Status: PARTIAL.** Measured on the same development machine and method as round 005, with
generated synthetic clips. Not a production capacity figure. Records:
`ROUND006_PIPELINE_PROFILE.json`, and the scratch `perf6.json`.

## 1. Reproduction of the round-005 figures

| Measurement | Round 005 | Round 006 | Reproduced? |
| --- | --- | --- | --- |
| 720p, 20 s clip, single analysis | 181.3 s (0.110× real time) | 200.1 s (0.100×); first run 230.0 s | yes, within 10 to 20%, slower this round |
| Shuttle detection share | 207 of 281 ms/frame (74%) | 215 of 304 ms/frame (**71%**) | yes |
| Two analyses at once (distinct clips this round) | 185 s and 349 s; no throughput gain | 208 s and 389 s (0.103× combined); **no throughput gain** | yes |
| GPU memory per analysis | about 2.4 GB above idle | 2.4 GB (4.8 GB for two) | yes |
| RAM per analysis | about 2.5 GB | 2.5 GB (5.0 GB for two) | yes |
| CPU, process tree mean | about 1,310% | 306% to 375% | **no**: much lower this round |
| Timeout limit | 3,600 s caps video at about 6.5 min | at 0.10×, about 6.0 min | yes |

The slower wall time and the much lower CPU use point to a different host state this round
(power plan, thermal state or background load). The figures were not adjusted. The stage
proportions, the GPU-bound behaviour and the memory figures reproduce.

## 2. Profile by the brief's 12 stages (720p, ms per frame, end to end 304 ms)

| Stage | ms/frame | Share | Note |
| --- | --- | --- | --- |
| 1 Video decoding | 2.55 | 0.8% | VideoReader alone, best of 3 passes |
| 2 Frame extraction / preprocessing | 1.22 | 0.4% | |
| 3 Person detection | 16.8 | 5.5% | |
| 4 **Shuttle detection** | **215.4** | **70.9%** | tiled RF-DETR |
| 5 Racket detection | 33.4 | 11.0% | |
| 6 Tracking | 0.05 | ~0% | no people in synthetic clips |
| 7 Pose estimation | 0.01 | ~0% | **no people detected, so ViTPose barely runs.** Real play adds about 16 ms/frame (earlier rounds) |
| 8 Court processing | 34.3 | 11.3% | inference + preprocessing |
| 9 Contact detection | 0.13 | ~0% | |
| 10 Stroke classification | — | — | not a pipeline stage: runs when a page asks (`contact_stroke_service`) |
| 11 Analytics | 0.03 | ~0% | |
| 12 Rendering and export | per report | — | match report build 0.002 s, PDF 0.171 s (11.8 KB) |

The bottleneck is shuttle detection. It was identified, not changed (`ROUND006_OPTIMIZATION_RESULTS.md`).

## 3. Limits

- Synthetic clips without people understate tracking, pose and contact cost.
- One machine; Windows; no container; the GPU was shared with nothing else.
- The production image ships no model weights (none is PACKAGE_APPROVED), so a production
  container cannot run this analysis today.
