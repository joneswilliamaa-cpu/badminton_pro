# Player identity V5.1 - performance

**Measurement.**

- `scripts/player_identity_hardening_performance.py --v5_1` ->
  `outputs/player_identity_benchmark/v5_1_performance.json`.
- Each (session, mode) is a fresh process.
- GPU at 1% before the run; nothing else heavy was running (the test suite started afterwards).
- Machine: Intel 64 family 6 model 183, 24 logical CPUs; NVIDIA GeForce RTX 3060 12 GB.
- Single runs: differences of a few percent are noise. The first process of the run (development
  legacy, 2.99 ms/frame) is slower than the same work in later processes.
- `v5_1_adaptive` = the shipped V5.1 with `body_crops.adaptive_selection: true` (arm F).

## 1. Identity post-pass (CPU only)

| session | frames | mode | identity ms/frame | incl. analytics ms/frame | identity CPU s | peak RSS MB |
|---|---|---|---|---|---|---|
| upload_85833c4c32 (dev, 11 cuts) | 3,600 | V4 | 2.173 | 2.367 | - | 173.4 |
| | | V5 | 2.170 | 2.374 | 11.94 | 174.2 |
| | | **V5.1** | **2.186** | **2.385** | **11.61** | **173.4** |
| | | V5.1 + adaptive crops | 2.236 | 2.430 | 11.86 | 175.7 |
| upload_acde4ff912 (junior, 0 cuts) | 300 | V4 | 3.032 | 3.231 | - | 125.6 |
| | | V5 | 3.926 | 4.114 | 1.64 | 125.4 |
| | | **V5.1** | **3.852** | **4.039** | **1.59** | **125.4** |
| | | V5.1 + adaptive crops | 3.827 | 4.020 | 1.59 | 125.1 |
| upload_0e46ae10d1 (Tokyo, 2 cuts) | 300 | V4 | 3.727 | 3.877 | - | 122.0 |
| | | V5 | 3.746 | 3.888 | 1.42 | 122.3 |
| | | **V5.1** | **3.756** | **3.910** | **1.53** | **122.0** |
| | | V5.1 + adaptive crops | 3.766 | 3.911 | 1.52 | 122.0 |

**V5.1 vs V5:** +0.016 / -0.07 / +0.01 ms/frame. The junior clip's V5 / V5.1 cost over V4 is the
one-off `scipy.optimize` import (0.25 s on 300 frames; PLAYER_IDENTITY_V5_PERFORMANCE.md).

## 2. The cross-cut resolver

| clip | mode | total s | gallery scoring s (comparisons) | assignment s (solves) | recovery window s | window checks s | ReID s |
|---|---|---|---|---|---|---|---|
| development | V5 | 0.036 | 0.012 (392) | 0.0001 (34) | 0.002 | - | 0 |
| | V5.1 | 0.045 | 0.010 (396) | 0.0001 (35) | 0.002 | 0.011 | 0 |
| Tokyo | V5 | 0.003 | 0.001 (32) | 0.0000 (8) | 0.0006 | - | 0 |
| | V5.1 | 0.004 | 0.001 (32) | 0.0000 (8) | 0.0006 | 0.0005 | 0 |

**Cost of the V5.1 checks.**

- The added cost is the window checks: per-window profiles of a chain against every other player,
  appearance-type only.
- It grows with chains x windows x players. On the 19-cut compilation clip it stays well under a
  second.
- No per-frame work is added.

**Adaptive body crops (arm F).**

| clip | partial crops requested | embedded | seconds |
|---|---|---|---|
| development | 329 | 240 | 0.128 |
| junior | 15 | 13 | 0.006 |
| Tokyo | 9 | 9 | 0.004 |

They are computed in the same decode pass and only for a v5_1 resolution that asks for them.

## 3. End to end

| session | perception FPS (before) | + V5.1 post-pass FPS | drop |
|---|---|---|---|
| development | 1.357 | 1.352 | 0.35% |
| junior | 2.287 | 2.266 | 0.93% |
| Tokyo | 2.133 | 2.116 | 0.82% |

Perception dominates: about 0.045x realtime at 30 fps on the development clip.

## 4. Memory, GPU, VRAM, ReID

| resource | V5 | V5.1 | V5.1 + adaptive |
|---|---|---|---|
| peak RSS (development) | 174.2 MB | 173.4 MB | 175.7 MB |
| torch imported / CUDA / GPU | no | no | no |
| extra VRAM | 0 | 0 | 0 |
| ReID latency | NOT_MEASURED: no approved model | NOT_MEASURED | NOT_MEASURED |

- If an approved ReID model is added, it must use tracklet / keyframe-level embeddings, batched
  and cached (never per frame), with its VRAM and latency measured and reported.
- None was added: nothing was downloaded.

## 5. Budget (readiness gate 28)

The criterion: V5.1 identity time at most 2x V4's, end-to-end FPS drop at most 1%, no GPU without
ReID.

| clip | V5.1 / V4 | FPS drop | GPU | result |
|---|---|---|---|---|
| development | 1.01x | 0.35% | none | PASS |
| junior | 1.27x | 0.93% | none | PASS |
| Tokyo | 1.01x | 0.82% | none | PASS |

**Gate 28: PASS. No meaningful production regression.**
