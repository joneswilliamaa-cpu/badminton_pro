# Player identity: performance

Source: `scripts/player_identity_hardening_performance.py --production` →
`outputs/player_identity_benchmark/production_performance.json` (measured 2026-10-07T22:06),
21 runs over 3 clips × 7 identity modes. Host: RTX 3060, the same machine and the same
measuring script every earlier phase used.

**Budget (V5.1's, unchanged): identity ≤ 2 × V4 ms/frame AND end-to-end FPS degradation
≤ 1%.**

---

## 1. Verdict

| configuration | within budget? |
|---|---|
| `v6_production` — shipped candidate (no new evidence source) | **yes**, 1.09–1.48× V4, FPS drop ≤ 0.335% |
| `v6_production_jersey` — **arm P1, the best-scoring arm** | **yes**, 1.10–1.51× V4, FPS drop ≤ 0.361% |
| `v6_production_eval_full` — arm P2, + identity embedding | **no**, 1.70–6.05× V4, FPS drop up to 3.45% |

**The arm that scores best is also the arm that fits the budget.** The arm that breaks the
budget is the one the benchmark measured as *less* accurate (compilation IDF1 0.436 against
P1's 0.454). Dropping the embedding costs nothing and saves everything.

---

## 2. Measured

V4 is the budget's reference, re-measured in the same run.

**`upload_85833c4c32`** (doubles, 11 cuts — the clip that needs OCR)

| mode | ms/frame | × V4 | FPS | drop | peak RSS | torch |
|---|---|---|---|---|---|---|
| V4 (`candidate`) | 2.301 | 1.00 | 1.3520 | — | — | no |
| V5.1 | 2.325 | 1.01 | 1.3519 | 0.007% | 172.7 MB | no |
| V6 shipped | 2.322 | 1.01 | 1.3519 | 0.007% | 173.0 MB | no |
| **`v6_production`** | **2.754** | **1.20** | 1.3511 | **0.067%** | 173.1 MB | no |
| **`v6_production_jersey`** | **2.766** | **1.20** | 1.3511 | **0.067%** | 179.7 MB | no |
| `v6_production_eval_full` | 3.912 | 1.70 | 1.3490 | 0.222% | 1088.8 MB | **yes** |

**`upload_0e46ae10d1`** (singles)

| mode | ms/frame | × V4 | drop | peak RSS | torch |
|---|---|---|---|---|---|
| V4 | 3.847 | 1.00 | — | — | no |
| V5.1 | 3.894 | 1.01 | 0.009% | 120.8 MB | no |
| **`v6_production`** | 4.212 | **1.09** | 0.076% | 121.1 MB | no |
| **`v6_production_jersey`** | 4.236 | **1.10** | 0.080% | 127.0 MB | no |
| `v6_production_eval_full` | 18.552 | **4.82** | **3.016%** | 1043.9 MB | yes |

**`upload_acde4ff912`** (doubles, no cuts)

| mode | ms/frame | × V4 | drop | peak RSS | torch |
|---|---|---|---|---|---|
| V4 | 3.117 | 1.00 | — | — | no |
| V5.1 | 4.056 | 1.30 | 0.212% | 124.4 MB | no |
| **`v6_production`** | 4.598 | **1.48** | 0.335% | 123.9 MB | no |
| **`v6_production_jersey`** | 4.719 | **1.51** | 0.361% | 130.0 MB | no |
| `v6_production_eval_full` | 18.850 | **6.05** | **3.446%** | 1046.3 MB | yes |

---

## 3. Per-stage (brief section 32)

Reported separately. `upload_85833c4c32`, shipped `v6_production`, seconds over the clip:

| stage | seconds | note |
|---|---|---|
| **track purity (new)** | **0.802** | the component this phase adds |
| ingest | 0.285 | |
| V4 tracklet purity split | 0.185 | pre-existing |
| cross-cut resolver total | 0.047 | |
| gallery scoring | 0.011 | |
| confirmation windows | 0.010 | |
| recovery windows | 0.002 | |
| assignment (Hungarian) | 0.0001 | |
| jersey OCR | **0.000** | see §4 |
| ReID embedding | — | provider off |

Purity latency measured independently: **0.22–0.30 s per 1,000 frames**, and it scales down
with `stride` as designed.

CPU: single-threaded in the identity pass. **GPU and VRAM: `torch` is never imported by the
shipped candidate or by the jersey arm, and `torch_peak_vram_mb` is 0.0.** Only the embedding
arm loads torch, and that is where the ~1 GB of RSS comes from.

---

## 4. The OCR cost rules worked — and the figure needs a caveat

V6 measured jersey OCR at **234.1 s on `upload_85833c4c32`, 92.4% of its entire identity pass,
for 125 reads over 23 chains, with `resolved_by_jersey: 0`.**

In this harness the jersey arm made **0 OCR reads and spent 0.0 s** on all three clips. On
`upload_85833c4c32` the resolver considered 15 chains across 14 same-kit batches and read none
of them: the purity gate refused every one, because none had positively established purity.

**The caveat, stated plainly: a 0-read measurement is not proof that the OCR path is cheap.**
This harness resolves through the production code path, which uses the shipped crop
configuration (`v6.crops.min_height_px: 150`). The benchmark harness uses a more permissive
crop configuration (80 px) and therefore does trigger reads — and there the candidate's cost
rules are what can be compared:

| clip | V6_D reads | candidate (P1) reads | change |
|---|---|---|---|
| `heldout_compilation_560` | 258 | **167** | −35% |
| `upload_85833c4c32` | 125 | **56** | −55% |

So three separate effects reduce OCR cost, each measured: the purity gate refuses chains
outright, `skip_when_resolved` refuses batches the cheaper evidence already settled, and
`conflict_stop` ends a chain whose reads keep disagreeing instead of spending its budget.

---

## 5. Fast path / slow path

| path | stages | shipped cost |
|---|---|---|
| **fast** | ingest, court, motion, history, pose, appearance, lower body, **purity**, assignment, confirmation, gallery | 2.75–4.72 ms/frame |
| **slow** | jersey OCR, ReID embedding | entered only for an unresolved same-kit case whose purity is established |

The slow path is genuinely demand-driven: 0 reads on the three performance clips, 0 reads on
every regression and validation clip in the benchmark, and reads only where a same-kit conflict
exists on the two development clips.

---

## 6. Recommendation

1. **Do not ship the identity embedding.** 4.8–6.1× V4, 3.0–3.4% FPS, ~1 GB RSS, torch loaded
   — and it scores *worse* than jersey alone. There is no local model that separates same-kit
   teammates, so this cost buys nothing.
2. **The jersey path fits the budget**, and its remaining risk is cost variance rather than
   mean cost: a clip with many readable back-facing chains would spend real OCR seconds. A
   per-video OCR time ceiling, with the overrun reported as `UNAVAILABLE` rather than silently
   skipped, is the next thing to build.
3. **Purity is the dominant new cost** (0.80 s of a 2.75 s pass on the dev clip) and is a pure
   CPU cost with no model. `stride` trades it directly against sensitivity if a longer clip
   ever needs that.
