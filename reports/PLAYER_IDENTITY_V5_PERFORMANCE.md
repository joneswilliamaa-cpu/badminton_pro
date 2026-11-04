# Player identity V5 - performance

Measured by `scripts/player_identity_hardening_performance.py --v5`, recorded in
`outputs/player_identity_benchmark/v5_performance.json` (2026-10-06 20:38).

**Method.**

- Each (session, mode) run is a fresh process, so peak memory and imports belong to that run
  alone.
- Perception and the test suite had finished before the run (GPU at 0%, 945 MiB in use by other
  processes).
- Each value is a single run. Differences of a few percent are within run-to-run noise.
- Machine: Intel 64 family 6 model 183, 24 logical CPUs; NVIDIA GeForce RTX 3060 12 GB.

**Absolute numbers are not comparable with the V4 record.** In this session every component ran
about 2x slower than in `v4_performance.json` (11:12), including the parts V5 does not touch:

- legacy on the development clip: 2.12 -> 3.90 ms/frame;
- video decode: 4.6 -> 9.1 s;
- legacy resolve: 0.46 -> 0.91 s.

That is machine state, not code. Compare modes only within this run.

## 1. Identity post-pass (CPU only)

| session | frames | mode | identity ms/frame | incl. analytics ms/frame | identity FPS | identity CPU s | peak RSS MB |
|---|---|---|---|---|---|---|---|
| upload_85833c4c32 (development, 11 cuts) | 3,600 | legacy | 3.903 | 4.297 | 256 | 16.64 | 157.0 |
| | | V4 | 4.237 | 4.639 | 236 | 17.61 | 173.5 |
| | | **V5** | **4.302** | **4.680** | **233** | **17.91** | **173.5** |
| upload_acde4ff912 (junior, 0 cuts) | 300 | legacy | 2.853 | 3.037 | 351 | 1.38 | 122.8 |
| | | V4 | 3.020 | 3.199 | 331 | 1.34 | 124.9 |
| | | **V5** | **3.831** | **4.026** | **261** | **1.56** | **124.9** |
| upload_0e46ae10d1 (Tokyo, 2 cuts) | 300 | legacy | 3.659 | 3.804 | 273 | 1.38 | 120.5 |
| | | V4 | 3.733 | 3.887 | 268 | 1.47 | 121.7 |
| | | **V5** | **3.748** | **3.898** | **267** | **1.48** | **122.0** |

**V5 vs V4:**

- development: +0.07 ms/frame (+1.5%);
- Tokyo: +0.02 ms/frame (+0.4%);
- junior: +0.81 ms/frame (+27%). That is a one-off import, not per-frame work (section 2).

**Where the time goes.** The post-pass re-decodes the video to crop shirts and lower bodies. On
the development clip:

| step | V5 seconds | share |
|---|---|---|
| appearance (video decode 9.3 s + embedding 1.5 s + other) | 13.27 | 86% |
| resolve (ingest, purity, association, finalize, V5) | 1.44 | 9% |
| reading frame records | 0.70 | 5% |

Excluding appearance, V5 costs 0.60 ms/frame (V4 0.57, legacy 0.45).

## 2. The V5 resolver itself

Recorded in each resolution's `v5.timing`:

| clip | V5 total s | gallery scoring s (comparisons) | assignment s (solves) | recovery window s | ReID s |
|---|---|---|---|---|---|
| development | 0.076 | 0.031 (392) | 0.0002 (34) | 0.005 | 0 |
| junior | 0.247 | 0.0002 (4) | 0.0000 (1) | 0 | 0 |
| Tokyo | 0.003 | 0.001 (32) | 0.0000 (8) | 0.0007 | 0 |
| consumed validation (5,400 frames, 19 cuts; benchmark run) | 0.41 | 0.277 (808) | 0.0009 (162) | 0.081 | 0 |

**The junior 0.25 s is the cold import of `scipy.optimize`, not V5 work.**

- V5 imports `linear_sum_assignment` lazily at its first assignment. A cold
  `import scipy.optimize` takes 0.33 s on this machine.
- On Tokyo, legacy pays the same import inside its `associate` step (0.24 s, against 0.006 s on
  junior). By the time V5 runs there, scipy is loaded and V5 costs 0.003 s.
- On junior no earlier step needs scipy, so the import is charged to V5's `finalize`
  (0.013 -> 0.266 s).
- It is paid once per process. In the long-running dashboard process it is paid at most once.

**Scaling.**

- Gallery scoring grows with chains x players x samples. It is the largest V5 cost: 808
  comparisons in 0.28 s on the 19-cut clip.
- The joint assignment is negligible: 162 solves in under 1 ms.
- No per-frame work is added. V5 operates on chains, so the cost follows the number of cuts and
  chains, not the frame count.

## 3. End to end

| session | perception pipeline FPS (before) | + V5 post-pass FPS | drop |
|---|---|---|---|
| development | 1.357 | 1.348 | 0.66% |
| junior | 2.287 | 2.266 | 0.93% |
| Tokyo | 2.133 | 2.116 | 0.81% |

Perception dominates: 2,654 s for the 120 s development clip (0.045x realtime at 30 fps). The
identity post-pass, in any mode, is under 1% of it.

## 4. Memory, GPU, VRAM

| resource | legacy | V4 | V5 |
|---|---|---|---|
| peak RSS, development clip | 157.0 MB | 173.5 MB | 173.5 MB |
| peak RSS, 300-frame clips | 120-123 MB | 122-125 MB | 122-125 MB |
| torch imported | no | no | no |
| CUDA initialised | no | no | no |
| GPU used | no | no | no |
| extra VRAM | 0 | 0 | 0 |

- **V5 adds no memory over V4.** The gallery holds at most 16 samples per player, in memory, for
  one video, and is discarded with the resolution.
- **VRAM.** The 2,116 MB peak in the records is the perception pipeline's (detector, pose,
  shuttle), measured before identity runs. The identity layer adds 0 bytes in every mode.
- **With ReID.** A ReID model would run on the GPU and its VRAM would have to be measured and
  reported. No approved model exists (PLAYER_IDENTITY_V5_REID.md), so `reid_s` is 0 and nothing
  was loaded. **The ReID latency and VRAM figures are NOT_MEASURED.** They are not zero-cost
  claims.

## 5. Budget (readiness gate G24)

The criterion was declared before this run:

- V5 identity time at most 2x V4's;
- end-to-end FPS drop at most 1%;
- no GPU unless a ReID model runs.

| clip | V5 / V4 | end-to-end FPS drop | GPU | result |
|---|---|---|---|---|
| development | 1.02x | 0.66% | none | PASS |
| junior | 1.27x | 0.93% | none | PASS |
| Tokyo | 1.00x | 0.81% | none | PASS |

**G24: PASS.**

- The junior clip is the closest to the FPS bound, and it is there only because of the one-off
  scipy import on a 10-second clip.
- On a longer clip the import is amortised.
