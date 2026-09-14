# STEP 15A — Small-Shuttle Detection Failure Audit

**Status: AUDIT COMPLETE. NOTHING PROMOTED. PRODUCTION UNCHANGED.**

Checkpoint SHA-256 `f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2` unchanged ·
threshold 0.55 unchanged · tile 256/64 unchanged · `keep_best_only: true` unchanged ·
temporal filter still off · no shuttle tracking added · no model retrained.

---

## FINAL DECISION

> ## `MULTIPLE_CAUSES_REQUIRE_TARGETED_PLAN`

Two distinct failure regimes were measured, they have different causes, and a single fix
addresses neither:

| regime | share of ground truth | measured cause | what would fix it |
|---|---|---|---|
| **below ~6 px** equivalent diameter | 19.6 % of test GT | **resolution** — recall rises monotonically with magnification (4→8× lifts the 4–6 px band by **+13.96 pp**) | more effective scale, at a cost that is currently prohibitive |
| **6 px and above** | 80.4 % of test GT | **representation / data** — recall plateaus at **~0.80** and does not move at all with magnification, tiling or interpolation | training data and model capacity, not pixels |

Neither `RESOLUTION_STRATEGY_WORTH_TESTING` nor a pure `DATA_GAP_CONFIRMED` is honest on
its own. The overall response to magnification is **negative** (−6.24 pp on validation),
so "raise the resolution" would make production worse; but the small tail genuinely is
scale-limited, so "it's purely a data problem" would be wrong too.

`TILING_STRATEGY_WORTH_TESTING` is explicitly **rejected on measurement** — see §8.

---

## 1. Executive summary

**The headline finding is that shuttle size is not the whole story, and the part of the
story it does explain is the smaller part.**

1. **The recall curve has a cliff and a ceiling, and the ceiling is the bigger problem.**
   Recall is 0.00 below 4 px, climbs steeply between 4 and 7 px, and then **flattens at
   ~0.80 and never rises further** — it actually declines above 11 px. On the frozen test
   split, 80.4 % of ground truth sits in the flat region. Making those shuttles bigger
   changes nothing, because they are already big enough.

2. **Two thirds of misses are not weak detections — they are silence.**
   **64.94 %** of frozen-test false negatives produce **no candidate at all**, even at a
   0.01 inference floor, 55× below the production threshold. This is not a thresholding
   problem and it cannot be recovered by any post-processing, ranking or tracking.

3. **Magnification was tested directly and made production recall worse.**
   Presenting the same object at 8× instead of 4× moved overall validation recall
   **0.6337 → 0.5713** while nearly doubling false positives and costing 5.7× the latency.
   The 4–6 px band improved (+13.96 pp) and the 6–8 px band got *worse*. The measured
   answer to "can the existing model recover small shuttles at a better effective scale"
   is: **only the very smallest, and not without losing more elsewhere than it gains.**

4. **Tiling is not the problem, but it is load-bearing.**
   No tile-seam effect survives correction for multiple comparisons on either split, and
   the only Bonferroni-significant stratum points the *wrong way* (shuttles near a seam
   were detected **more** often). But full-frame inference at 1.6× collapses recall to
   **0.1093**. Tiling is doing essential work; the specific 256/64 grid is not costing
   anything.

5. **What does predict failure, once size is held fixed, is background clutter.**
   In the 6–8 px band on the frozen test split, missed shuttles sit on backgrounds with
   markedly higher local variation than found ones (median `background_ring_std` 34.5 vs
   25.2, rank-biserial **−0.387**, p = 2.2e-13). This replicated on both splits. Motion
   did not replicate. Brightness showed no monotone effect on either split.

6. **The most damning evidence is visual.** The 24 highest-contrast small misses
   (contact sheet `valid_missed_small_highest_contrast.png`) are bright, sharp,
   unoccluded shuttles against dark or uniform backgrounds — unmistakable to a human — and
   22 of 24 produced **NO_RESPONSE**. A model that cannot fire on those is not short of
   pixels.

**Recommended next step: targeted retraining/data work, not a resolution or tiling
change.** This requires the user's approval because it collides with the standing "do not
retrain" constraint. Details and the alternative in §20.

---

## 2. Frozen production baseline (STEP 1)

Every value below was **read back from the file that owns it** and cross-checked; the
audit aborts if any disagree. Full record: `SMALL_SHUTTLE_BASELINE_MANIFEST.json` and
`outputs/small_shuttle_audit/baseline_manifest.json`.

| item | value | source |
|---|---|---|
| checkpoint | `runs/shuttle_medium_1024/checkpoint_best_total.pth` | config |
| size | 134,093,907 bytes | filesystem |
| **SHA-256** | `f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2` | computed |
| architecture | RF-DETR Medium, 1 class, 10 queries | config |
| model resolution | 1024 | config |
| precision | fp16 | config |
| **confidence threshold** | **0.55** (yaml == `PRODUCTION_DEFAULTS` == audit constant) | 3-way cross-check |
| source frame | native video resolution (variable) | `pipeline.decode` |
| preprocess | `cv2.resize(frame, (640,640), INTER_AREA)` then BGR→RGB | `rfdetr_backend.preprocess_detect` |
| aspect ratio preserved | **No** — the 640×640 frame is a stretch | measured |
| network frame | 640 × 640 | constant |
| tile / overlap | 256 / 64 | config |
| tile origins per axis | `[0, 192, 384]` | `tile_origins(640,256,64)` |
| **tiles per frame** | **9** | derived |
| tile resampling | none — tiles are crops | `predict_tiled` |
| model input resize | tile 256 px → 1024 px inside `RFDETR.predict()` | rfdetr `resize_to` |
| **effective magnification** | **4.0×** | derived |
| NMS IoU / scope | 0.45 / across tiles, per frame | config |
| `keep_best_only` | true | config |
| `frames_per_batch` | 1 | config |
| temporal filter | disabled | config |
| declared production metrics (frozen test) | P 0.728 · R 0.677 · F1 0.702 · 0.243 FP/frame | `SHUTTLE_THRESHOLD_055_PRODUCTION_REPORT.md` |

**Baseline verified: yes. Problems: none.**

### Harness cross-check

The per-ground-truth harness written for this audit reproduces the previous audit's
frozen-test figures **exactly**, from an independent code path:

| quantity | STEP 14A audit | this audit | match |
|---|---|---|---|
| detector-candidate recall (any candidate ≥ 0.55) | 0.6767 | **0.6767** | exact |
| production-emitted recall (rank-1 only) | 0.6087 | **0.6087** | exact |

---

## 3. Dataset and leakage status

| | train | valid | test |
|---|---|---|---|
| images | 8,945 | 1,936 | 1,926 |
| shuttle annotations | 8,966 | 1,930 | 1,853 |
| image size | 640 × 640 | 640 × 640 | 640 × 640 |

Splits are **grouped by source clip** (`rfdetr_data/shuttle_merged/groups.json`), so no
rally spans two splits. This was verified in `RACKET_SHUTTLE_PRODUCTION_VALIDATION_REPORT.md`
and is not re-litigated here.

**Leakage control applied in this audit (STEP 14).** Every cut used downstream — the
recall-collapse diameter, the "tiny" edge, and all three appearance percentiles — was
derived **once on validation** and written to
`outputs/small_shuttle_audit/calibration_from_valid.json`. The frozen-test run **loads
that file and cannot recompute it**; `--stage analyze` refuses `--split test` outright.
A test is pinned to both behaviours.

The frozen test split was evaluated in **one pass** for the analysis (§4–§13) and **one
pass** for the interventions (§14). No result below was inspected and then re-run with an
adjusted configuration.

### One thing this corpus cannot tell us

The corpus ships at 640 × 640. The pre-resize originals are **not in the repository**, so
the additional information lost in the native-video → 640 stretch is **not measurable
here**. That is stated plainly rather than estimated:

- **SOURCE_PIXEL_SIZE** is reported in the 640 × 640 coordinate space — which is *exactly*
  what production feeds the detector (`preprocess_detect` produces the same 640 frame), so
  this is the operationally meaningful size.
- **MODEL_EFFECTIVE_SIZE** = 640-space size × `resolution / tile` = **× 4.0**.
- Native-video pixel size is **UNKNOWN** for corpus clips. For the one clip where native
  resolution *is* known (the unseen night video, §17), it is reported.

---

## 4. Object size distribution (STEP 2)

Equivalent diameter = `sqrt(w · h)`. Per-instance data:
`outputs/small_shuttle_audit/size_distribution_{valid,test}.csv`.

| | valid | frozen test |
|---|---|---|
| median width | 5.0 px | 5.5 px |
| median height | 10.5 px | 11.0 px |
| median area | 52.5 px² | 57.75 px² |
| **median equivalent diameter** | **7.246 px** | **7.599 px** |
| **median MODEL-EFFECTIVE diameter (× 4.0)** | **28.98 px** | **30.40 px** |

Frozen-test diameter percentiles (640-space px):

| p1 | p5 | p10 | p25 | p50 | p75 | p90 | p95 | p99 |
|---|---|---|---|---|---|---|---|---|
| 2.55 | 4.47 | 5.12 | 6.33 | 7.60 | 9.25 | 11.09 | 12.54 | 15.85 |

The annotation convention is a **tall box** (median aspect h/w ≈ 2.0), consistent across
both source corpora.

**Why the model-effective size matters.** RF-DETR Medium is single-scale with a stride-16
feature map. At the production 4.0× magnification the median shuttle occupies
30.4 / 16 = **1.9 feature cells**. The dataset build notes flagged this in advance
(`rfdetr_data/shuttle_merged/NOTES.txt`: "below the ~2 cells needed to localise"). The
measurement below shows that prediction was correct *for the smallest instances only* —
above ~6 px the model has enough cells and still fails.

---

## 5. Recall by shuttle size (STEP 3)

Recall here is **detector-candidate recall**: does *any* post-NMS candidate at 0.55 match
the ground truth at IoU ≥ 0.5. This deliberately excludes the `keep_best_only` emission
policy, which was measured separately in STEP 14A and costs a further ~6.8 pp. Auditing
detection capability and auditing emission policy are different questions.

### Frozen test (1,853 GT)

| bucket | GT | TP | FN | recall | 95 % CI | **no-response share** | median conf of TP | median loc. err |
|---|---|---|---|---|---|---|---|---|
| < 4 px | 52 | 0 | 52 | **0.0000** | [0.000, 0.069] | 0.981 | – | – |
| 4–6 px | 311 | 110 | 201 | **0.3537** | [0.303, 0.408] | 0.485 | 0.62 | 0.76 px |
| 6–8 px | 681 | 526 | 155 | **0.7724** | [0.739, 0.802] | 0.125 | 0.63 | 0.85 px |
| 8–10 px | 478 | 383 | 95 | **0.8013** | [0.763, 0.835] | 0.082 | 0.64 | 0.98 px |
| 10–15 px | 306 | 222 | 84 | **0.7255** | [0.673, 0.773] | 0.176 | 0.65 | 1.01 px |
| 15–25 px | 23 | 13 | 10 | 0.5652 | [0.368, 0.744] | 0.304 | 0.64 | 1.56 px |
| 25 px+ | 2 | 0 | 2 | 0.0000 | [0.000, 0.658] | 1.000 | – | – |

### Validation (1,930 GT)

| bucket | GT | recall | 95 % CI | no-response share |
|---|---|---|---|---|
| < 4 px | 67 | **0.0000** | [0.000, 0.054] | 1.000 |
| 4–6 px | 360 | **0.3389** | [0.292, 0.389] | 0.519 |
| 6–8 px | 857 | **0.6978** | [0.666, 0.728] | 0.159 |
| 8–10 px | 472 | **0.7458** | [0.705, 0.783] | 0.157 |
| 10–15 px | 168 | **0.7619** | [0.692, 0.820] | 0.184 |
| 15–25 px | 5 | 0.4000 | [0.118, 0.769] | 0.200 |
| 25 px+ | 1 | 0.0000 | [0.000, 0.794] | 1.000 |

Plots: `plots/{valid,test}_recall_by_bucket.png`, `plots/{valid,test}_recall_vs_size.png`,
`plots/{valid,test}_missrate_vs_size.png`. Tables:
`size_stratified_metrics_{valid,test}.csv`.

### Three-level outcome — the split that matters

| outcome | valid | frozen test | meaning |
|---|---|---|---|
| **DETECTED** | 1,202 (62.28 %) | 1,254 (67.67 %) | a candidate ≥ 0.55 matched |
| **SUB_THRESHOLD** | 231 (11.97 %) | 210 (11.33 %) | the detector fired on it, but below 0.55 |
| **NO_RESPONSE** | 497 (25.75 %) | 389 (20.99 %) | **no box at all, even at a 0.01 floor** |

**NO_RESPONSE accounts for 64.94 % of frozen-test misses and 68.27 % of validation misses.**
The distinction is load-bearing: a sub-threshold miss might be recovered by scoring,
calibration or context; a no-response miss cannot be recovered by anything downstream of
the detector.

---

## 6. Small-object recall collapse point

> ### `SMALL_OBJECT_RECALL_COLLAPSE_POINT = 5.0 px` equivalent diameter (640-space)
> ### = **20.0 px** in the detector's own input, ≈ **1.25 stride-16 feature cells**

**Rule (fixed before measurement):** the largest diameter at which the local 1-px-window
recall is still below 0.50, requiring that recall stays below 0.50 for every smaller
diameter measured.

**This value is identical on both splits** — derived on validation, and independently
reproduced by the frozen-test curve. That is a genuine replication, not a fitted
parameter carried across.

Supporting local-window figures (validation):

| diameter | n in window | recall | model-effective |
|---|---|---|---|
| 2.5 px | 31 | 0.000 | 10.0 px |
| 4.5 px | 193 | 0.161 | 18.0 px |
| 6.5 px | 606 | 0.662 | 26.0 px |
| 8.5 px | 463 | 0.758 | 34.0 px |
| 10.5 px | 141 | 0.794 | 42.0 px |

Statement supported by the curve: **recall falls below 50 % once the equivalent shuttle
diameter drops below 5.0 px in the 640-space frame (20 px as the model sees it), and
reaches zero below 4 px.**

---

## 7. Continuous size analysis (STEP 4)

The relationship is **neither a gradual degradation nor a single clean cliff** — it is a
cliff followed by a ceiling.

- **Below 4 px:** flat at zero. 0/52 on test, 0/67 on validation.
- **4 → 7 px:** a steep, near-linear rise. This is the cliff, and it is real.
- **7 → 11 px:** a **plateau at 0.78–0.82** on test, 0.75–0.80 on validation.
- **Above 11 px:** a slow **decline** to ~0.60 by 13–14 px (test), with widening intervals.

**The logistic fit is reported and then set aside.** A two-parameter logistic on diameter
gives p50 = 5.65 px (slope 0.331) on validation but p50 = 3.21 px (slope 0.163) on test.
That instability is not noise in the data — it is the model being wrong: a monotone
logistic cannot represent a curve that plateaus and then declines, so the fit is dragged
around by the upper tail. **The local-window curve is the primary evidence; the logistic
is descriptive only** and no threshold in this report is taken from it.

**The plateau is the central quantitative fact of this audit.** Between 8 and 10 px — where
the model has ~2.5 feature cells and the object is unambiguously resolvable — one shuttle
in five is still missed, and 8.2 % of them produce no response whatsoever.

---

## 8. Tile geometry analysis (STEP 5)

Per-ground-truth geometry: which tiles contain the box, whether any tile contains it
*whole*, distance to the nearest **interior** seam (the frame border is deliberately not
counted as a seam), and whether it appears in overlapping tiles.
Data: `tile_geometry_metrics_{valid,test}.csv`.

**The control is the whole point.** A raw "44 % of misses are near a seam" claim was
already shown to be an artefact in a previous audit, so here the seam-exposed miss rate is
compared against the seam-exposed rate of ground truth *of the same size*, with an interval
on the difference (Newcombe hybrid-score) and a Bonferroni correction across the six
strata tested.

### Excess miss probability near a seam (within 8 px)

| stratum | n | excess | 95 % CI | sig. at 95 % | **sig. after Bonferroni** |
|---|---|---|---|---|---|
| **valid, ALL** | 1930 | **+0.0007** | [−0.046, +0.049] | no | **no** |
| valid, < 4 px | 67 | +0.0000 | [−0.194, +0.070] | no | no |
| valid, 4–6 px | 360 | −0.1170 | [−0.233, −0.004] | yes | **no** |
| valid, 6–8 px | 857 | +0.0374 | [−0.029, +0.106] | no | no |
| valid, 8–10 px | 472 | +0.0339 | [−0.049, +0.123] | no | no |
| valid, 10–15 px | 168 | +0.1701 | [+0.022, +0.329] | yes | **no** |
| **test, ALL** | 1853 | **−0.0144** | [−0.061, +0.033] | no | **no** |
| test, < 4 px | 52 | +0.0000 | [−0.215, +0.092] | no | no |
| test, 4–6 px | 311 | +0.1024 | [−0.022, +0.211] | no | no |
| test, 6–8 px | 681 | **−0.0975** | [−0.158, −0.029] | yes | **yes** |
| test, 8–10 px | 478 | +0.0079 | [−0.067, +0.092] | no | no |
| test, 10–15 px | 306 | +0.0845 | [−0.023, +0.199] | no | no |

> ## `NO_MEASURABLE_TILE_SEAM_EFFECT`

Reasoning, stated so it can be checked:

1. Pooled over all sizes, the excess is **+0.07 pp on validation and −1.44 pp on test**,
   both with intervals comfortably spanning zero (±5 pp).
2. Four strata reach nominal 95 % significance across the two splits — **with opposite
   signs**. On validation the 4–6 px band favours the seam and the 10–15 px band opposes
   it; on test the 4–6 px band flips sign and the 6–8 px band flips sign. That is the
   signature of multiple testing, not of a mechanism.
3. **The single result that survives Bonferroni correction points the wrong way**: on test,
   6–8 px shuttles near a seam were missed **9.75 pp less** often than those away from one.
   No tiling defect predicts that.
4. The mechanism-level criterion is nearly empty: **exactly one** ground-truth box per
   split is cut by every tile boundary that contains it, and both are the degenerate
   71.8 px / 75.1 px annotations discussed in §13.

**Tiling nonetheless does essential work.** §14 measures full-frame inference at 1.6×
magnification: recall **0.1093**. The 9-tile grid is worth 52 pp of recall. What is *not*
worth anything is changing it — §14 also shows the 16-tile / 128-overlap variant moves
overall recall by −0.31 pp.

---

## 9. Frame location analysis (STEP 6)

3 × 3 grid on the box centre, in 640-space. Data: `location_metrics_{valid,test}.csv`.

### Frozen test

| region | GT | recall | 95 % CI | median diameter | median clutter | recall in 6–8 px band |
|---|---|---|---|---|---|---|
| top_left | 69 | 0.6377 | [0.520, 0.741] | 6.87 | 22.2 | 0.857 |
| top_centre | 433 | 0.7275 | [0.684, 0.767] | 7.78 | 22.1 | 0.779 |
| top_right | 82 | **0.7683** | [0.666, 0.846] | 7.25 | 26.7 | 0.800 |
| middle_left | 65 | **0.5846** | [0.463, 0.696] | 7.60 | 29.5 | 0.600 |
| middle_centre | 923 | 0.6652 | [0.634, 0.695] | 7.60 | 29.2 | 0.787 |
| middle_right | 85 | 0.6588 | [0.553, 0.751] | 7.87 | 30.0 | 0.800 |
| bottom_left | 56 | 0.6250 | [0.494, 0.740] | 7.53 | 29.8 | 0.737 |
| bottom_centre | 75 | 0.6267 | [0.514, 0.727] | 7.58 | 27.2 | 0.522 |
| bottom_right | 65 | 0.6462 | [0.525, 0.751] | 8.22 | 27.6 | 0.778 |

**No location effect is claimed.** Three reasons:

1. **It does not replicate.** On validation, `middle_centre` was the *worst* region
   (0.5666) and `top_centre` among the best (0.6984); on test `middle_centre` recovers to
   0.6652 and the worst region becomes `middle_left`. The ordering is not stable.
2. **The intervals overlap.** Every region outside the two large ones has 56–85 samples;
   `top_right` [0.666, 0.846] and `middle_left` [0.463, 0.696] are the only pair that
   barely separate, out of 36 possible pairs.
3. **There is a confound and it is reported rather than controlled away.** The top row
   carries systematically *less* background clutter (median ring σ 22.1–26.7) than the
   middle and bottom rows (27.2–30.0), and clutter is the one appearance factor that does
   predict failure (§10). The apparent "top of frame is easier" is at least partly "the
   top of the frame is empty ceiling and banner, the middle is full of players".

Ground truth is heavily concentrated: `middle_centre` + `top_centre` hold 1,356 of 1,853
test instances (73 %). The corner regions are too thin to resolve anything.

---

## 10. Motion, blur and appearance analysis (STEP 7)

Every comparison is run **inside a diameter band**, because comparing all true positives
with all false negatives would only rediscover that misses are smaller. Effect size is the
rank-biserial correlation from a tie-corrected Mann-Whitney rank-sum (no scipy in these
venvs; the test is implemented and unit-tested in-repo). Data:
`appearance_metrics_{valid,test}.csv`.

### The 6–8 px band — the largest band, on both splits

| metric | valid: TP vs FN medians | valid rb | valid p | test: TP vs FN medians | test rb | test p | **replicates?** |
|---|---|---|---|---|---|---|---|
| **background_ring_std** (clutter) | 27.5 vs **36.8** | **−0.339** | 3.2e-15 | 25.2 vs **34.5** | **−0.387** | 2.2e-13 | **YES** |
| **grad_peak_ratio** (object sharpness) | 1.435 vs 1.200 | **+0.238** | 2.9e-08 | 1.848 vs 1.319 | **+0.314** | 2.8e-09 | **YES** |
| **contrast_snr** | 0.804 vs 0.644 | **+0.175** | 4.7e-05 | 1.093 vs 0.702 | **+0.279** | 1.3e-07 | **YES** |
| laplacian_var (context texture) | 1567 vs 2236 | −0.225 | 1.8e-07 | 1150 vs 1882 | −0.215 | 4.9e-05 | yes (same as clutter) |
| aspect h/w (streak proxy) | 2.00 vs 2.10 | −0.091 | 0.033 | 1.909 vs 2.091 | −0.148 | 0.005 | weak, but yes |
| michelson contrast | 0.091 vs 0.089 | +0.110 | 0.010 | 0.111 vs 0.095 | +0.132 | 0.012 | weak |
| contrast_abs | 23.4 vs 23.0 | +0.021 | 0.63 | 24.2 vs 24.7 | +0.029 | 0.58 | null |
| **displacement px/frame** | 8.25 vs 4.65 | +0.181 | 1.2e-04 | 11.41 vs 11.31 | **+0.054** | **0.374** | **NO** |

### Motion blur is not supported as a cause

Three independent reasons, all measured:

1. **Displacement did not replicate.** On validation, found shuttles were moving *faster*
   than missed ones (rb +0.181) — already the opposite of the motion-blur hypothesis. On
   test the effect vanished entirely (rb +0.054, p = 0.374). Neither split supports "fast
   shuttles are missed"; one weakly supports the reverse and the other supports nothing.
2. **The correct metric was used, and it points at contrast, not motion.** An earlier draft
   of this audit used `laplacian_var` as a blur rule. That was wrong and was corrected:
   `laplacian_var` is computed over the *context patch*, so it measures how textured the
   surroundings are — false negatives score **higher** on it, and using it as a blur rule
   would have labelled busy crowds as motion blur. It was replaced with `grad_peak_ratio`,
   an object-level measure (peak Sobel magnitude inside the box ÷ p95 of the surrounding
   ring). That does discriminate — but it tracks `contrast_snr` and inverse
   `background_ring_std`, i.e. it is measuring *how much the object stands out*, not how
   smeared it is.
3. **The aspect-ratio streak proxy is real but tiny** (rb −0.09 / −0.15). Missed shuttles
   are marginally more elongated. Visual inspection of the 24 largest misses
   (`valid_largest_missed.png`) shows most of them *are* long faint motion streaks with
   near-zero contrast — but they are 24 instances out of 600 misses, and they are captured
   by the contrast rule, not by a motion rule.

**Answer to "among shuttles between 6–8 effective px, does blur predict failure?" —
No. Background clutter does.**

### Displacement coverage caveat

Displacement is computed only where the corpus contains a neighbouring frame from the same
clip within ±3 frames *and* both frames carry exactly one shuttle. That covers 533 of 681
test rows in the 6–8 px band. The corpus is sampled frames, not contiguous video; rows
without a usable neighbour are **null**, never interpolated.

---

## 11. Occlusion analysis (STEP 8)

There is **no occlusion annotation in this corpus and no person boxes**, so occlusion
cannot be measured at population scale. It was estimated from a blind sample instead, and
the limits of that are stated rather than glossed.

**Procedure** (`small_shuttle_visibility_labels.py`, results in `visibility_valid.json`):

- **Sample:** 48 validation ground-truth shuttles under 10 px, chosen by evenly-spaced
  deterministic sampling over `(clip, frame_number)` — reproducible, no seed.
- **Blinding:** the contact sheet drew every box in a single colour and printed only the
  diameter. *The first render of this sheet colour-coded the box green/red by detection
  outcome. That render was discarded and the sheet regenerated blind; a unit test now pins
  the blind branch so it cannot regress.*
- **Evaluator:** the automated agent producing this audit, working from the rendered sheet
  alone. **This is not an independent human annotator** and the labels carry that caveat.
- **Unblinding:** outcomes were joined only after all 48 labels were committed to file.

| visibility | n | detected | recall | 95 % CI | median diameter |
|---|---|---|---|---|---|
| VISIBLE | 42 | 23 | 0.548 | [0.400, 0.688] | 6.93 px |
| PARTIALLY_OCCLUDED | 6 | 1 | 0.167 | [0.030, 0.564] | 6.75 px |
| HEAVILY_OCCLUDED | 0 | – | – | – | – |
| UNKNOWN | 0 | – | – | – | – |

**What this supports:** occlusion affects roughly **12.5 %** of small shuttles
(6/48; Wilson [5.9 %, 24.7 %]) and **heavy occlusion is absent from this sample entirely**.
Occlusion is therefore not a major contributor to a 32 % miss rate.

**What this does not support:** the recall gap between occluded and visible (0.167 vs
0.548) has 6 samples on one side. The intervals overlap. **No claim is made that occlusion
causes misses**, only that it is uncommon.

---

## 12. Background and visual context analysis (STEP 9)

### Population scale — automatic, both splits

`background_ring_std` (standard deviation of the ring surrounding the ground-truth box) is
the **strongest size-controlled predictor of failure found anywhere in this audit**, and it
replicates: rank-biserial **−0.339** (valid) and **−0.387** (test) in the 6–8 px band,
strengthening to −0.452 in the 8–10 px band on validation. Missed shuttles sit on
backgrounds roughly **35 % more variable** than found ones of the same size.

### Semantic labels — from the same blind 48-panel sample

| background context | n | recall | 95 % CI |
|---|---|---|---|
| COURT_FLOOR | 14 | 0.714 | [0.454, 0.883] |
| DARK_LOW_LIGHT | 4 | 1.000 | [0.510, 1.000] |
| CROWD | 3 | 0.667 | [0.208, 0.939] |
| ADVERT_TEXT | 5 | 0.400 | [0.118, 0.769] |
| COURT_LINE | 5 | 0.400 | [0.118, 0.769] |
| NET | 3 | 0.333 | [0.062, 0.792] |
| ADVERT_BOARD | 10 | 0.300 | [0.108, 0.603] |
| PLAYER_BODY | 3 | 0.000 | [0.000, 0.562] |
| PLAYER_RACKET | 1 | 0.000 | [0.000, 0.794] |

**These cells are too small to carry weight individually** and are reported for direction
only. The direction they point — plain court easy, player bodies and advertising hoardings
hard — is consistent with the population-scale clutter result, which is what makes it worth
printing at all.

### Contact sheets

All in `outputs/small_shuttle_audit/contact_sheets/`, selected by **measurable extremum
only** — no image was opened before it was chosen:

| sheet | selection rule |
|---|---|
| `*_smallest_detected.png` | 24 smallest true positives |
| `*_median_detected_small.png` | detected < 8 px, evenly spaced by diameter |
| `*_largest_missed.png` | 24 largest false negatives |
| `*_smallest_missed.png` | 24 smallest false negatives |
| `*_missed_small_lowest_contrast.png` | missed < 8 px, lowest `contrast_snr` |
| `*_missed_small_highest_contrast.png` | missed < 8 px, **highest** `contrast_snr` |
| `*_worst_localisation.png` | detected, largest centre error |
| `*_no_response_at_floor.png` | NO_RESPONSE, evenly spaced by diameter |
| `*_sub_threshold.png` | SUB_THRESHOLD, by descending score |
| `*_blind_visibility_sample.png` | the blind sample of §11 |

**Two sheets carry findings that the numbers alone do not.**

`valid_missed_small_highest_contrast.png` — the 24 *most visible* small misses. They are
crisp, bright, unoccluded shuttles against dark crowds, plain green court and uniform walls,
at SNR 7.9–15.8. **Twenty-two of the twenty-four are NO_RESPONSE.** These are the cases
that make a pure resolution explanation untenable: the object is 4–6 px, but it is also
maximally distinguishable, and the detector emits nothing at a 0.01 floor.

`valid_largest_missed.png` — the 24 largest misses (11–72 px). Almost all are long, faint
**motion streaks** at SNR 0.0–0.7, plus a handful of boxes drawn over a player's body or
racket. This is what the declining tail above 11 px in §7 actually consists of: the
annotation follows a smear, and the detector was trained on compact shuttles.

---

## 13. Miss taxonomy (STEP 11)

Every false negative receives **exactly one** primary label, assigned by ordered rules.
Three tests pin the accounting: all FNs labelled, each exactly once, no true positive
present. Data: `miss_taxonomy_{valid,test}.csv`, per-row in `miss_rows_{valid,test}.csv`.

**The ordering is evidence-driven and is stated because it decides who gets the credit
when two rules apply.** Hardest evidence first: a degenerate annotation is not a detector
failure at all; a box no tile contains whole is a verified mechanism; size comes next
because it has the largest measured effect; clutter precedes contrast and blur because it
has the strongest *size-controlled* effect (§10); everything left over is `OTHER` rather
than being forced into a confident category. A co-occurrence table reports what the
ordering absorbed.

### Frozen test — 599 misses

| category | count | share | median diameter | share NO_RESPONSE |
|---|---|---|---|---|
| **FALSE_NEGATIVE_OTHER** | **297** | **49.58 %** | 7.55 px | 0.60 |
| FALSE_NEGATIVE_SMALL | 96 | 16.03 % | 4.58 px | 0.88 |
| FALSE_NEGATIVE_CLUTTERED_BACKGROUND | 73 | 12.19 % | 6.93 px | 0.51 |
| FALSE_NEGATIVE_BLURRED | 41 | 6.84 % | 6.71 px | 0.56 |
| FALSE_NEGATIVE_LOW_CONTRAST | 39 | 6.51 % | 9.68 px | 0.41 |
| FALSE_NEGATIVE_TINY | 39 | 6.51 % | 3.46 px | 0.97 |
| FALSE_NEGATIVE_ANNOTATION_UNCERTAIN | 13 | 2.17 % | 0.71 px | 1.00 |
| FALSE_NEGATIVE_TILE_EFFECT | 1 | 0.17 % | 75.13 px | 1.00 |
| FALSE_NEGATIVE_OCCLUDED | **not assignable** | – | – | – |
| UNKNOWN | 0 | 0.00 % | – | – |

### Validation — 728 misses

| category | count | share | median diameter | share NO_RESPONSE |
|---|---|---|---|---|
| FALSE_NEGATIVE_OTHER | 425 | 58.38 % | 6.89 px | 0.62 |
| FALSE_NEGATIVE_SMALL | 122 | 16.76 % | 4.54 px | 0.84 |
| FALSE_NEGATIVE_CLUTTERED_BACKGROUND | 112 | 15.38 % | 6.98 px | 0.50 |
| FALSE_NEGATIVE_LOW_CONTRAST | 61 | 8.38 % | 8.75 px | 0.54 |
| FALSE_NEGATIVE_TINY | 51 | 7.01 % | 3.16 px | 1.00 |
| FALSE_NEGATIVE_BLURRED | 46 | 6.32 % | 6.98 px | 0.74 |
| FALSE_NEGATIVE_ANNOTATION_UNCERTAIN | 16 | 2.20 % | 1.11 px | 1.00 |
| FALSE_NEGATIVE_TILE_EFFECT | 1 | 0.14 % | 71.77 px | 1.00 |

### Co-occurrence — what the ordering absorbed (frozen test, 599 misses)

| condition | misses satisfying | share |
|---|---|---|
| **detector gave no response at 0.01** | **389** | **64.94 %** |
| within 8 px of a seam | 163 | 27.21 % |
| diameter < 5.0 px (collapse point) | 148 | 24.71 % |
| object blur below TP p10 | 105 | 17.53 % |
| clutter above TP p90 | 96 | 16.03 % |
| contrast below TP p10 | 70 | 11.69 % |
| diameter < 4.0 px | 52 | 8.68 % |
| cut by every tile boundary | 1 | 0.17 % |

### Two honest admissions about this taxonomy

**1. `FALSE_NEGATIVE_OTHER` is the largest category, at 49.58 %, and that is a finding, not
a gap.** These 297 misses are above the collapse diameter (median 7.55 px), whole inside a
tile, in contrast, sharp and on a clean background — and 60 % of them produce no detector
response at all. **Nothing measured in this audit explains them.** They are not padded into
`SMALL` or `BLURRED` to make the table look decisive. This category *is* the plateau of §7,
and it is the single largest block of recoverable recall in the system.

**2. `FALSE_NEGATIVE_OCCLUDED` is not assignable and is left empty rather than estimated.**
There is no occlusion annotation and no person detector output on this corpus. The blind
sample (§11) puts partial occlusion at ~12.5 % of small shuttles, which — if it applied
uniformly — would draw roughly 75 test misses out of `OTHER` and `CLUTTERED_BACKGROUND`.
That figure is **not** entered into the table, because a 48-sample rate applied to 599
misses is an extrapolation, not a measurement.

---

## 14. Controlled intervention experiments (STEP 12)

Seven configurations, **identical checkpoint, identical 0.55 threshold, identical NMS,
identical frames**. The only things that move are how the frame is cut into tiles and at
what scale each tile reaches the model.

**Frames:** a deterministic subsample — every 2nd image of the split in sorted filename
order — used identically by every configuration. Validation: **968 of 1,936 frames, 961 of
1,930 ground-truth shuttles**. The subsample is representative: config A scores 0.6337 on
it against 0.6228 on the full split.

**Design — what each configuration isolates:**

| id | tile | overlap | model res | magnification | tiles/frame | isolates |
|---|---|---|---|---|---|---|
| A | 256 | 64 | 1024 | **4.00×** | 9 | production, unchanged |
| B | 192 | 48 | 1024 | 5.33× | 25 | magnification via smaller tile |
| C | 128 | 32 | 1024 | **8.00×** | 49 | magnification via smaller tile |
| D | 256 | **128** | 1024 | 4.00× | 16 | **tile geometry only**, magnification fixed |
| E | 256 | 64 | **1536** | 6.00× | 9 | magnification via **model resolution** |
| F | **640** | 0 | 1024 | **1.60×** | 1 | no tiling at all |
| G | 256 | 64 | 1024 | 4.00× | 9 | **interpolation only** — cubic pre-upscale |

### Validation results (selection split)

| config | recall | 95 % CI | < 4 px | **4–6 px** | **6–8 px** | 8–10 px | 10–15 px | precision | FP/frame |
|---|---|---|---|---|---|---|---|---|---|
| **A_BASELINE** | **0.6337** | [0.603, 0.664] | 0.000 | 0.341 | **0.7067** | 0.751 | 0.813 | 0.748 | 0.212 |
| B_TILE192 | 0.6285 | [0.598, 0.659] | 0.029 | **0.441** | **0.7067** | 0.679 | 0.736 | 0.673 | 0.303 |
| C_TILE128 | **0.5713** | [0.540, 0.602] | 0.029 | **0.480** | 0.659 | 0.548 | 0.615 | 0.579 | 0.413 |
| D_OVERLAP128 | 0.6306 | [0.600, 0.661] | 0.000 | 0.313 | **0.7067** | 0.755 | 0.813 | 0.720 | 0.244 |
| E_RES1536 | 0.6129 | [0.582, 0.643] | 0.000 | 0.374 | 0.697 | 0.675 | 0.780 | 0.758 | 0.194 |
| F_FULLFRAME | **0.1093** | [0.091, 0.131] | 0.000 | 0.000 | 0.014 | 0.198 | 0.560 | 0.343 | 0.208 |
| G_UPSCALE_CUBIC | 0.6285 | [0.598, 0.659] | 0.000 | 0.318 | 0.700 | 0.764 | 0.813 | 0.757 | 0.200 |

Bucket sample sizes: <4 px 34 · 4–6 px 179 · 6–8 px 416 · 8–10 px 237 · 10–15 px 91.

### The magnification ladder

| magnification | config | overall recall | 4–6 px | 6–8 px |
|---|---|---|---|---|
| 1.60× | F | **0.1093** | 0.000 | 0.014 |
| **4.00×** | **A (production)** | **0.6337** | 0.341 | 0.7067 |
| 5.33× | B | 0.6285 | 0.441 | 0.7067 |
| 6.00× | E | 0.6129 | 0.374 | 0.697 |
| 8.00× | C | 0.5713 | **0.480** | 0.659 |

**Reading the ladder:**

- **1.60× → 4.00× is worth +52.4 pp.** Tiling is not optional.
- **4.00× → 8.00× costs −6.24 pp overall** while buying **+13.96 pp in the 4–6 px band**.
  Magnification helps exactly the population it should help, and hurts everything else.
- **The 6–8 px band is immovable.** A, B and D — 4.00×, 5.33× and a different tile grid —
  all land on **0.7067**, and only the 8× configuration shifts it, downward.
- **Route does not matter.** Reaching ~6× by shrinking the tile (B, 5.33×) or by raising
  the model resolution (E, 6.00×) gives the same picture, at very different cost.

### A tie that was checked rather than reported

Three configurations landing on **exactly** 0.7067 in the 6–8 px band looked like a bug, so
it was verified rather than written up. A separate run (`--tag tiecheck`, every 8th
validation frame, per-ground-truth outcomes saved) shows the configurations produce
**different detection sets**:

| comparison | identical sets? | disagreements | A-only | other-only |
|---|---|---|---|---|
| A vs B_TILE192 | **no** | 10 / 100 | 4 | 6 |
| A vs D_OVERLAP128 | **no** | 5 / 100 | 3 | 2 |

**Changing the tiling changes *which* shuttles are found; it does not change *how many*.**
Gains and losses cancel. That is a stronger statement than the tie alone.

### Tile geometry and interpolation, in isolation

| comparison | what moves | Δ recall |
|---|---|---|
| A → D | overlap 64 → 128, 9 → 16 tiles, magnification unchanged | **−0.0031** |
| A → G | cubic pre-upscale replaces the model's internal resize | **−0.0052** |

Both null. **Neither the tile overlap nor the interpolation filter is costing recall.**
G's preprocessing cost is real and visible in §18 (11.8 ms/frame) for no benefit.

---

## 15. Resolution-limited vs representation-limited (STEP 13)

**Decision rule, fixed before the measurement:** `RESOLUTION_LIMITED` if doubling
magnification from the production 4.0× to 8.0× moves overall recall by ≥ 5 pp;
`PARTIALLY_RESOLUTION_LIMITED` if ≥ 2 pp; otherwise the limit is not scale.

**Measured: −6.24 pp.** The rule returns:

> ### `LIKELY_REPRESENTATION_OR_DATA_LIMITED` — for the bulk of the distribution

with the qualification that makes the final decision `MULTIPLE_CAUSES`:

> ### the sub-6 px tail **is** resolution-limited (4–6 px band: **+13.96 pp** at 8×)

### The evidence, separated by regime

**Above 6 px — representation or data, not pixels:**

1. Recall plateaus at ~0.80 and then declines; §7.
2. Doubling magnification does not move the 6–8 px band except downward; §14.
3. Changing tile geometry moves it not at all (−0.31 pp); §14.
4. Changing the interpolation filter moves it not at all (−0.52 pp); §14.
5. 60 % of the 297 unexplained `OTHER` misses — median 7.55 px, sharp, in contrast, whole
   inside a tile — produce **no response at a 0.01 floor**; §13.
6. The 24 highest-contrast small misses are visually unmistakable and 22 produce no
   response; §12.

**Below 6 px — genuinely resolution-limited, and unaffordable:**

1. The 4–6 px band responds monotonically to magnification: 0.341 → 0.441 → 0.480.
2. The < 4 px band is 0.000 at 4× and only 0.029 (validation) / 0.045 (test) at 8×, on 34
   and 22 instances. **Below 4 px nothing helps.**
3. The cost of the 8× configuration is **5.7× the latency**, **1.95× the false positives**
   and a precision drop from 0.748 to 0.579.

### What this evidence cannot establish

**This does not isolate architecture.** B, C and E move the object scale *and* the
train/test scale statistics at the same time — the checkpoint was trained at tile 256 /
resolution 1024, so every off-baseline configuration is also a domain shift. This asymmetry
matters and cuts in our favour: **a null result is the stronger inference.** An improvement
under B/C/E could have been scale *or* an accident of the shift; a *non*-improvement cannot
be blamed on insufficient scale, because the scale was in fact delivered. The 6–8 px band
was handed twice the pixels and did not move.

The phrase "model architecture failure" is therefore **not** used anywhere in this report.

---

## 16. Frozen test results (STEP 14)

The held-out split was touched **twice in total**: once for the per-ground-truth analysis
(§4–§13), once for the intervention comparison below. Both used configurations and cuts
frozen on validation beforehand. No result was inspected and then re-run.

### Which configurations were carried to the frozen split, and why

Five of the seven. The two that were dropped were dropped **on validation evidence**, not
after seeing test results:

| config | carried? | reason |
|---|---|---|
| A, B, C | yes | the magnification ladder — the question the audit exists to answer |
| D | yes | the tile-geometry control at fixed magnification |
| F | yes | the low-magnification anchor |
| E_RES1536 | **no** | on validation it behaved as B does at a similar magnification (recall 0.6129 at 6.00× vs 0.6285 at 5.33×), at **2.0× production VRAM** (2151 MB vs A's 1076 MB, both at GPU batch 9 — a like-for-like comparison) and 3.1× the latency. It adds a cost axis, not an answer. |
| G_UPSCALE_CUBIC | **no** | on validation the interpolation effect was −0.52 pp, i.e. null. Re-measuring a null on the held-out split spends the split for nothing. |

`interpolation_only_delta_A_to_G` is therefore reported as **n/a** on the frozen split, not
as zero.

### Frozen test intervention results

**963 of 1,926 frames, 920 of 1,853 ground-truth shuttles** (every 2nd image, sorted).
Config A scores 0.6880 on the subsample against 0.6767 on the full split.

| config | magnif. | recall | 95 % CI | < 4 px | **4–6 px** | **6–8 px** | 8–10 px | 10–15 px | precision | FP/frame |
|---|---|---|---|---|---|---|---|---|---|---|
| **A_BASELINE** | 4.00× | **0.6880** | [0.657, 0.717] | 0.000 | 0.346 | **0.763** | **0.800** | **0.731** | **0.740** | **0.232** |
| B_TILE192 | 5.33× | 0.6598 | [0.629, 0.690] | 0.045 | 0.508 | 0.724 | 0.727 | 0.641 | 0.675 | 0.303 |
| C_TILE128 | 8.00× | 0.5967 | [0.565, 0.628] | 0.045 | **0.546** | 0.690 | 0.612 | 0.500 | 0.548 | 0.470 |
| D_OVERLAP128 | 4.00× | 0.6859 | [0.655, 0.715] | 0.045 | 0.315 | 0.758 | 0.804 | 0.737 | 0.710 | 0.268 |
| F_FULLFRAME | 1.60× | 0.1815 | [0.158, 0.208] | 0.000 | 0.000 | 0.020 | 0.245 | 0.609 | 0.460 | 0.203 |

Bucket sample sizes: <4 px 22 · 4–6 px 130 · 6–8 px 355 · 8–10 px 245 · 10–15 px 156.

### Every validation conclusion replicated, and two got stronger

| quantity | validation | **frozen test** | verdict |
|---|---|---|---|
| 4.0× → 8.0× overall recall | **−6.24 pp** | **−9.13 pp** | replicated, **worse** |
| 4.0× → 8.0× in the 4–6 px band | **+13.96 pp** | **+20.00 pp** | replicated, **stronger** |
| 6–8 px band under 8× | −4.80 pp | −7.33 pp | replicated |
| tile geometry only (A → D) | −0.31 pp | **−0.21 pp** | replicated null |
| full-frame (1.60×) | 0.1093 | 0.1815 | replicated collapse |
| best configuration | A (baseline) | **A (baseline)** | **production wins on both splits** |
| STEP 13 call | `LIKELY_REPRESENTATION_OR_DATA_LIMITED` | **same** | replicated |
| recall-collapse point | 5.0 px | **5.0 px** | exact |
| clutter effect, 6–8 px | rb −0.339 | rb −0.387 | replicated |
| motion/displacement effect, 6–8 px | rb +0.181, p 1.2e-04 | rb +0.054, **p 0.374** | **did not replicate** |
| seam excess, pooled | +0.07 pp, n.s. | −1.44 pp, n.s. | replicated null |

**On both splits the production configuration is the best of everything tested.** Nothing
measured here would improve it, which is why nothing is proposed for promotion.

---

## 17. Unseen video observations (STEP 15)

Clip: `runs/night.mp4`, 1280 × 720 native, 30 fps, first 20 s = **319 frames**.
Data: `outputs/small_shuttle_audit/night_measured.json`.

> **There is no ground truth for this clip.** No recall, precision or false-negative rate
> is computed anywhere in this section. A detection that appears under one configuration
> and not another is a *different detection*, not a *recovered shuttle*.

### MEASURED

| quantity | A_BASELINE (4.0×) | C_TILE128 (8.0×) |
|---|---|---|
| frames with ≥ 1 candidate | 7 / 319 | 6 / 319 |
| **frame coverage** | **0.0219** | **0.0188** |
| candidates per frame | 0.0219 | 0.0188 |
| frames with > 1 candidate | **0** | **0** |
| detection runs | 3 | 5 |
| single-frame runs | 1 | 4 |
| mean run length | 2.33 frames | 1.20 frames |
| detection size, 640-space median | 10.12 px | 7.00 px |
| detection size, model-effective median | 40.5 px | 56.0 px |
| size range (640-space) | 9.03 – 10.37 px | 5.54 – 9.06 px |
| median confidence | 0.621 | 0.578 |
| ms/frame (CUDA-synced, amortised) | **206.7** | **1172.1** |
| peak VRAM allocated | 1076.4 MB | 882.0 MB |

Native → 640 scale on this clip: **0.500 in x, 0.889 in y** (anisotropic, aspect not
preserved). A 10.1 px 640-space detection corresponds to roughly 14–20 native pixels
depending on axis.

### What the numbers do and do not say

- **Detections are extremely sparse: 2.2 % frame coverage over 20 seconds.** Whether that
  is because the shuttle is rarely in frame, rarely in play, or rarely detected is
  **UNKNOWN** without labels.
- **8× magnification produced fewer detections, not more** (6 vs 7), at **5.7× the
  latency**. This is consistent with the labelled splits, where 8× also reduced overall
  recall — but on unlabelled footage it is a count, not a recall claim.
- Detections under 8× are systematically **smaller** in 640-space (median 7.0 vs 10.1 px),
  i.e. the higher-magnification configuration is firing on a different, smaller population.
  Whether those are shuttles is **UNKNOWN**.
- Temporal persistence is poor under both: mean run 2.3 frames (A) and 1.2 frames (C), with
  4 of C's 5 runs being isolated single frames.
- Consistent with the STEP 14A finding on this clip: **no frame produced more than one
  candidate**, so multi-candidate strategies remain inert here.

### UNKNOWN

True recall · true precision · actual false-negative rate · whether any individual
detection is a shuttle · whether any additional detection under C is a recovery.

**No claim is made that any configuration improves unseen-video accuracy.**

---

## 18. Performance (STEP 16)

All figures **per frame, amortised, with `torch.cuda.synchronize()` around every stage**,
first 8 frames excluded as warm-up, 955 timed frames on the frozen test subsample. No
per-chunk timing is compared with per-frame timing anywhere.
Device: RTX 3060, 12,288 MB.

| config | tiles/frame | GPU batch | preprocess | **shuttle inference** | postprocess | **total** | p50 | p95 | FPS (shuttle stage) | peak VRAM allocated | peak VRAM reserved |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **A_BASELINE (production)** | 9 | 9 | 0.1 ms | **204.8 ms** | 0.1 ms | **205.0 ms** | 204.6 | 210.2 | **4.88** | **1076.4 MB** | 1327.5 MB |
| B_TILE192 | 25 | 5 | 0.2 ms | 619.3 ms | 0.1 ms | 619.5 ms | 619.4 | 636.8 | 1.61 | 691.9 MB | 845.2 MB |
| C_TILE128 | 49 | 7 | 0.2 ms | 1174.5 ms | 0.1 ms | 1174.8 ms | 1174.0 | 1194.5 | 0.85 | 882.0 MB | 1111.5 MB |
| D_OVERLAP128 | 16 | 16 | 0.1 ms | 366.4 ms | 0.1 ms | 366.6 ms | 366.8 | 370.0 | 2.73 | 1738.1 MB | 2214.6 MB |
| F_FULLFRAME | 1 | 1 | 0.1 ms | 41.4 ms | 0.0 ms | 41.6 ms | 41.4 | 47.3 | 24.03 | 313.9 MB | 377.5 MB |
| E_RES1536 *(validation only)* | 9 | 9 | 0.1 ms | 631.7 ms | 0.0 ms | 631.9 ms | – | 635.9 | 1.58 | 2151.2 MB | 2671.8 MB |
| G_UPSCALE_CUBIC *(validation only)* | 9 | 9 | **11.8 ms** | 239.1 ms | 0.1 ms | 250.9 ms | – | 255.3 | 3.99 | 1182.7 MB | 1344.3 MB |

### Baseline cross-check

205.0 ms/frame for the production configuration matches the figure recorded independently
in `config/unified_pipeline.yaml` (208.1 ms/frame, shuttle stage, `frames_per_batch: 1`) to
within 1.5 %. The harness is timing the same thing the pipeline does.

### Two caveats on these numbers

1. **The VRAM column is not a clean comparison across configurations.** GPU batch size is
   chosen per configuration as the largest divisor of the tile count at or below 16, so
   that no `predict()` call has to be padded with phantom tiles. B therefore runs at batch
   5 and D at batch 16, and B's lower peak VRAM (692 MB vs A's 1076 MB) is a batch-size
   artefact, not a property of 192-px tiles. Latency is dominated by total tile count and
   is comparable; peak VRAM is not.
2. **Device-level free/total memory was not captured per configuration**; allocated and
   reserved are PyTorch's own counters. Every configuration fits comfortably in 12 GB.

### Cost of the only configuration that helps small shuttles

C_TILE128 buys +20.0 pp in the 4–6 px band on the frozen test split for:

- **5.7× latency** (205 → 1175 ms/frame; the shuttle stage alone drops to 0.85 FPS)
- **+2.03× false positives** (0.232 → 0.470 per frame ≈ 418 → 846 per minute at 30 fps)
- **precision 0.740 → 0.548**
- **−9.13 pp overall recall**

That is not a production trade, and it is not proposed as one.

---

## 19. Tests (STEP 17)

**27 new tests**, all passing. **No existing test was modified.**

| # | brief requirement | test |
|---|---|---|
| 1 | object size calculation | `test_object_size_calculation` |
| 2 | source → model size transformation | `test_source_to_model_size_transformation`, `test_intervention_magnification_matches_the_size_transform` |
| 3 | size bucket assignment | `test_size_bucket_assignment` |
| 4 | boundary bucket cases | `test_size_bucket_boundaries_are_half_open` |
| 5 | tile seam distance calculation | `test_tile_seam_distance_calculation` |
| 6 | multiple-tile exposure | `test_multiple_tile_exposure`, `test_tile_exposure_matches_the_grid_used_by_production` |
| 7 | miss taxonomy accounting | `test_miss_taxonomy_accounting` |
| 8 | every FN counted exactly once | `test_every_false_negative_is_counted_exactly_once` |
| 9 | TPs not in the miss taxonomy | `test_true_positives_never_enter_the_miss_taxonomy` |
| 10 | production configuration unchanged | `test_production_configuration_unchanged` |
| 11 | **checkpoint SHA-256 unchanged** | `test_checkpoint_sha256_unchanged` |
| 12 | threshold remains 0.55 | `test_threshold_remains_055` |
| 13 | legacy production inference unchanged | `test_legacy_production_inference_unchanged` |
| 14 | identical input → identical output | `test_identical_baseline_input_produces_identical_baseline_output` |
| 15 | size analysis reproducible | `test_size_analysis_is_reproducible` |

Beyond the brief — the guards that keep this audit's own conclusions honest:

| test | what it prevents |
|---|---|
| `test_blind_contact_sheet_does_not_leak_the_outcome` | the §11 sample silently becoming unblinded again |
| `test_test_split_uses_the_calibration_frozen_on_validation` | the frozen run re-deriving its own category cuts |
| `test_cooccurrence_reports_what_the_ordering_absorbed` | the taxonomy ordering hiding overlapping causes |
| `test_patch_metrics_separate_object_contrast_from_background_clutter` | the `laplacian_var`-as-blur error recurring |
| `test_collapse_point_returns_none_when_the_curve_never_crosses` | a collapse point being invented where the curve never dips |
| `test_wilson_interval_and_normal_quantile` | the Bonferroni z-quantile drifting |
| `test_mann_whitney_detects_a_shift_and_refuses_tiny_samples` | effect sizes being reported from 3-sample cells |
| `test_deterministic_sample_is_stable_and_spans_the_key` | contact sheets changing between runs |
| `test_intervention_gpu_batch_always_divides_the_tile_count` | padded `predict()` calls scoring phantom tiles |
| `test_intervention_never_moves_the_checkpoint_or_the_threshold` | a diagnostic run drifting off the production baseline |

### Full regression suite

| file | tests |
|---|---|
| `tests/test_continuity_ground_truth.py` | 16 |
| `tests/test_court_mapping.py` | 11 |
| `tests/test_id_switch_regression.py` | 16 |
| `tests/test_identity_continuity.py` | 17 |
| `tests/test_occlusion.py` | 4 |
| `tests/test_tracking.py` | 7 |
| `src/tests/test_detector_validation.py` | 17 |
| `src/tests/test_failure_isolation.py` | 12 |
| `src/tests/test_frame_synchronization.py` | 7 |
| `src/tests/test_perception_schema.py` | 16 |
| `src/tests/test_shuttle_candidate_audit.py` | 20 |
| `src/tests/test_shuttle_temporal_filter.py` | 29 |
| `src/tests/test_shuttle_threshold_promotion.py` | 14 |
| `src/tests/test_unified_pipeline.py` | 13 |
| **`src/tests/test_small_shuttle_audit.py`** | **27 (new)** |
| **total** | **226 passed, 0 failed** |

Previous baseline was 199. 199 + 27 = 226.

---

## 20. Production recommendation

### What to change now: nothing

No configuration measured in this audit beats production on either split. The 0.55
threshold, the 256/64 tile grid, `keep_best_only`, the disabled temporal filter and the
checkpoint all stay exactly as they are.

Specifically **rejected on evidence**:

| candidate change | why not |
|---|---|
| raise effective resolution (tile 128 or 192, or model res 1536) | overall recall **−6.2 pp / −9.1 pp**, FP **+2.0×**, latency **+5.7×** |
| change tile overlap 64 → 128 | −0.21 pp on the frozen split, +79 % latency |
| change the interpolation filter | −0.52 pp, +11.8 ms/frame preprocessing |
| full-frame inference | recall collapses to 0.18 |
| shuttle tracking | 64.9 % of misses were never observed by the detector; a tracker cannot consume a detection that does not exist |
| another motion/displacement heuristic | displacement failed to replicate on the frozen split (p = 0.374) |

### Where the recall actually is

Ordered by size of the prize, from the frozen test split:

| block | share of misses | share of all GT | tractable by |
|---|---|---|---|
| **`FALSE_NEGATIVE_OTHER`** — median 7.55 px, sharp, in contrast, whole inside a tile, 60 % producing no response at all | **49.6 %** | **16.0 %** | **training data / model capacity** |
| clutter + low contrast | 18.7 % | 6.0 % | training data (hard negatives, cluttered backgrounds) |
| below the 5.0 px collapse point | 22.5 % | 7.3 % | resolution — measured, and currently unaffordable |
| weak object edge / streaks | 6.8 % | 2.2 % | training data (motion-streaked positives) |
| degenerate annotations | 2.2 % | 0.7 % | annotation review |
| tile geometry | 0.2 % | 0.05 % | nothing — already negligible |

**Roughly two thirds of the recoverable recall sits in categories that no inference-time
change can touch.**

### The recommended path, and why it needs your decision

The evidence points at **targeted retraining with data aimed at the measured failure
modes** — specifically:

1. **Cluttered and player-adjacent backgrounds.** The single replicated size-controlled
   predictor of failure. Mine hard negatives and hard positives where the shuttle overlaps
   players, rackets, the net, and advertising hoardings.
2. **Motion-streaked positives.** The declining tail above 11 px is annotations following a
   smear; the model was trained on compact shuttles.
3. **Sub-6 px positives at higher effective magnification.** The 4–6 px band responds to
   scale (+20 pp at 8×) but 8× is unaffordable at inference. Training *at* higher
   magnification and inferring at 4× is a different proposition from inferring at 8×, and
   it was **not** tested here.
4. **Annotation review** of the ~2 % degenerate boxes (median 0.71 px on test).

**This collides with a standing constraint.** "Do not retrain the shuttle detector" has
been in force across the last several tasks, and this audit was explicitly scoped as "do
not retrain yet". So this is a recommendation for your decision, not something to start.

**If retraining stays off the table**, the honest position is that shuttle recall is
capped near **0.68 detector-candidate / 0.61 production-emitted** on this corpus, and the
remaining engineering value is downstream: deciding what the analytics layer does with a
shuttle observed in roughly two frames out of three, rather than trying to raise that
fraction with inference-time changes that have now been measured and found not to work.

### Deliverables

```
SMALL_SHUTTLE_FAILURE_AUDIT_REPORT.md          this report
SMALL_SHUTTLE_BASELINE_MANIFEST.json           STEP 1 frozen baseline

small_shuttle_audit.py                         STEPS 1-11, analysis harness
small_shuttle_intervention.py                  STEPS 12/13/15/16, GPU experiments
small_shuttle_visibility_labels.py             STEP 8/9, blind sample labels and join
src/tests/test_small_shuttle_audit.py          STEP 17, 27 tests

outputs/small_shuttle_audit/
  # the six filenames the brief names, each a copy of the FROZEN TEST version
  size_distribution.csv  size_stratified_metrics.csv  miss_taxonomy.csv
  tile_geometry_metrics.csv  location_metrics.csv  controlled_intervention_results.csv

  baseline_manifest.json                       STEP 1
  calibration_from_valid.json                  STEP 14, the frozen cuts
  audit_valid.json  audit_frozen_test.json     STEPS 2-11 summaries
  size_distribution_{valid,test}.csv           per-GT geometry, outcome, appearance
  size_stratified_metrics_{valid,test}.csv     STEP 3 buckets
  size_curve_{valid,test}.csv                  STEP 4 continuous curve
  tile_geometry_metrics_{valid,test}.csv       STEP 5
  location_metrics_{valid,test}.csv            STEP 6
  appearance_metrics_{valid,test}.csv          STEP 7/9
  miss_taxonomy_{valid,test}.csv               STEP 11
  miss_taxonomy_cooccurrence_{valid,test}.csv  STEP 11, what the ordering absorbed
  miss_rows_{valid,test}.csv                   STEP 11, per-miss labels and evidence
  domain_per_clip_{valid,test}.csv             STEP 10
  visibility_{valid}.json                      STEP 8
  visibility_sample_labelled_valid.csv         STEP 8, blind labels joined to outcomes
  visibility_recall_valid.csv                  STEP 8
  controlled_intervention_results_{valid,frozen_test}.csv    STEP 12
  intervention_{valid,frozen_test}.json        STEP 12/13/16
  intervention_per_gt_{frozen_test,tiecheck}.csv             STEP 12, per-GT outcomes
  night_measured.json                          STEP 15
  contact_sheets/  (20 sheets)                 STEP 9
  plots/  (6 charts)                           STEP 3/4
```

### Note on one correction made during this audit

An earlier draft used `laplacian_var` — computed over the *context patch* — as the blur
criterion in the miss taxonomy. That metric measures how textured the *surroundings* are,
and false negatives score higher on it, so the rule would have labelled busy crowd
backgrounds as motion blur. It was replaced with `grad_peak_ratio`, an object-level
measure, and a unit test now pins the distinction. The blind visibility sheet was likewise
re-rendered after the first version colour-coded each box by detection outcome. Both
corrections are described where they occur (§10, §11).
