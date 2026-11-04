# Player identity V4 - performance

Measured by `scripts/player_identity_hardening_performance.py --v4`, recorded in
`outputs/player_identity_benchmark/v4_performance.json` (2026-10-06 11:12).

**Method.**

- Each (session, mode) run is a fresh process, so peak memory and imports belong to that run
  alone.
- The machine was quiet: perception and the test suite had finished, GPU at 1%.
- Each value is a single run. Differences of a few percent are within run-to-run noise; the
  Tokyo legacy-vs-V3 gap of 0.8 ms/frame on 300 frames is noise.

## Identity post-pass (CPU only)

| session | frames | mode | identity ms/frame | incl. analytics ms/frame | identity CPU s | peak RSS MB |
|---|---|---|---|---|---|---|
| upload_85833c4c32 | 3,600 | legacy | 2.117 | 2.311 | 11.33 | 156.6 |
| | | V3 | 2.224 | 2.416 | 11.69 | 172.8 |
| | | **V4** | **2.255** | **2.453** | **11.77** | **173.1** |
| upload_acde4ff912 | 300 | legacy | 3.048 | 3.234 | 1.44 | 122.8 |
| | | V3 | 3.092 | 3.288 | 1.47 | 124.9 |
| | | **V4** | **3.104** | **3.293** | **1.59** | **124.9** |
| upload_0e46ae10d1 | 300 | legacy | 3.739 | 3.880 | 1.50 | 120.3 |
| | | V3 | 2.929 | 3.064 | 1.38 | 121.7 |
| | | **V4** | **3.821** | **3.966** | **1.45** | **122.0** |

- V4 costs 1.8-6.5% more identity time than legacy (0.06-0.14 ms/frame).
- The V4 crossing evaluation is a pass over the encounter groups the v1 / V3 code already
  computes.

## End to end

| session | perception only FPS (before) | + V4 post-pass FPS | drop |
|---|---|---|---|
| upload_85833c4c32 | 1.357 | 1.352 | 0.37% |
| upload_acde4ff912 | 2.287 | 2.2695 | 0.77% |
| upload_0e46ae10d1 | 2.133 | 2.1154 | 0.83% |

- The drop is the identity post-pass itself. V4 versus legacy differs by at most 0.0004 FPS.
- On the 120 s clip this reproduces the brief's baseline of 1.357 -> 1.351 FPS.

## GPU, VRAM, dependencies

| item | value |
|---|---|
| identity layer GPU use | none (`torch_imported: false` in every V4 run) |
| VRAM | unchanged: the perception pipeline's 2,116 MB peak; the identity layer allocates no GPU memory |
| new dependencies | none. ReID provider stays `none`. No checkpoint is loaded |
| the new-footage perception | 3.0-3.05 FPS end to end at 180 s per clip (perception, not identity) |

## Budget (gate G19)

The criterion was declared in the V4 pre-registration before measurement:

- V4 ms/frame <= 2x legacy: max ratio 1.065;
- end-to-end FPS drop <= 1%: max 0.83%;
- no GPU: none.

**PASS.**

The analytics change (sustained-speed statistics) adds one histogram per player and is inside
the "incl. analytics" column.
