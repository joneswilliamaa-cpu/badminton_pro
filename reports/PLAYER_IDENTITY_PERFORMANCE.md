# Persistent player identity manager: performance

Source: `scripts/player_identity_hardening_performance.py --persistent` →
`outputs/player_identity_benchmark/persistent_performance.json` (measured 2026-10-08T20:15).

- 15 runs: 3 stored sessions × 5 identity modes, each in a fresh process, so peak RSS and "was
  torch ever imported" belong to that run alone.
- Same host (RTX 3060) and same script as every earlier identity phase; the machine was quiet
  (it ran last in its chain).
- The V6-P report this file replaces is archived as `PLAYER_IDENTITY_V6P_PERFORMANCE.md`.

## 1. What was measured (brief section 29)

| quantity | how |
|---|---|
| **full perception without identity** | the stored analysis run's own wall time (detector + ByteTrack + pose + shuttle + analytics), recorded when it ran: `BEFORE` |
| **identity only** | the identity post-pass, measured now: wall ms/frame, CPU seconds, peak RSS, torch / CUDA use |
| **full perception with identity** | `BEFORE` + the post-pass (identity + kinematically validated analytics), as end-to-end FPS |

Perception was **not** re-run for this measurement. Identity is a post-pass over stored frame
records, so the identity cost is measured directly and added to the stored perception time.

## 2. Results

| session | frames | perception FPS (no identity) | mode | identity ms/frame | identity CPU s | end-to-end FPS with identity | FPS drop | peak RSS | torch / CUDA |
|---|---|---|---|---|---|---|---|---|---|
| `upload_85833c4c32` | 3,600 | 1.357 | legacy (production) | 2.095 | 11.3 | 1.3523 | 0.35 % | 158 MB | no / no |
| | | | V4 | 2.209 | 11.5 | 1.3521 | 0.36 % | 175 MB | no / no |
| | | | V5.1 | 2.219 | 12.1 | 1.3521 | 0.36 % | 174 MB | no / no |
| | | | V6-P | 2.666 | 13.6 | 1.3513 | 0.42 % | 174 MB | no / no |
| | | | **persistent** | **2.640** | 13.6 | **1.3513** | **0.42 %** | 175 MB | **no / no** |
| `upload_acde4ff912` | 300 | 2.287 | legacy | 2.916 | 1.25 | 2.2704 | 0.73 % | 124 MB | no / no |
| | | | V4 | 3.012 | 1.23 | 2.2699 | 0.75 % | 126 MB | no / no |
| | | | V5.1 | 3.879 | 1.67 | 2.2655 | 0.94 % | 126 MB | no / no |
| | | | V6-P | 4.428 | 1.66 | 2.2626 | 1.07 % | 126 MB | no / no |
| | | | **persistent** | **4.465** | 1.73 | **2.2625** | **1.07 %** | 126 MB | **no / no** |
| `upload_0e46ae10d1` | 300 | 2.133 | legacy | 3.732 | 1.41 | 2.1157 | 0.81 % | 121 MB | no / no |
| | | | V4 | 3.746 | 1.56 | 2.1157 | 0.81 % | 123 MB | no / no |
| | | | V5.1 | 3.771 | 1.47 | 2.1156 | 0.82 % | 123 MB | no / no |
| | | | V6-P | 4.121 | 1.52 | 2.1140 | 0.89 % | 123 MB | no / no |
| | | | **persistent** | **4.075** | 1.69 | **2.1142** | **0.88 %** | 123 MB | **no / no** |

**VRAM:** the perception run peaked at 2,116 MB. The persistent mode as shipped adds **0 MB**:
it loads no model, never imports torch and never initialises CUDA.

**Per answer** (dashboard, end-to-end check on `upload_85833c4c32`): one answer is appended to
the store in milliseconds; re-resolving the 3,600-frame video with it took **21–28 s** on this
host. That includes the one video decode for appearance crops; perception is not re-run.

**Not shipped, for reference** (`PLAYER_IDENTITY_V6_PERFORMANCE.md`): the jersey VLM costs
1.8 s per read and about 6 GB of VRAM in the Ollama process. The embedding candidate costs
11.4 ms per crop.

## 3. Against the budget (gates G7, G8)

**G7: identity ≤ 2× V4 ms/frame AND end-to-end FPS drop ≤ 1%.** This is the budget every
earlier identity phase was held to, declared in `persistent_identity_readiness.py` before this
run.

| session | persistent vs V4 | FPS drop | verdict |
|---|---|---|---|
| `upload_85833c4c32` | 1.20× | 0.42 % | within |
| `upload_acde4ff912` | 1.48× | **1.07 %** | **over by 0.07 points** |
| `upload_0e46ae10d1` | 1.09× | 0.88 % | within |

**G7 FAILS**, on the 10-second `upload_acde4ff912` session. On a 300-frame clip the identity
pass's fixed costs (one video decode, purity analysis, assignment) are spread over very few
frames:

- legacy (production) itself costs 0.73 % there, V5.1 0.94 % and V6-P 1.07 %;
- the persistent mode's increment over production is 0.34 points;
- on the 2-minute session it is 0.07 points.

The gate is defined against perception **without** identity, so it is not re-read as
"increment over production" after the measurement. That would be fitting the criterion to the
result. A budget for very short clips is a product decision.

**G8: VRAM within the production budget.** PASS: 0 MB added, no torch, no CUDA, on all three
sessions.

## 4. Real time

Not claimed. Perception runs at 1.4–2.3 frames per second on this host. That is the pipeline,
not identity, and identity adds 0.4–1.1 % to it.
