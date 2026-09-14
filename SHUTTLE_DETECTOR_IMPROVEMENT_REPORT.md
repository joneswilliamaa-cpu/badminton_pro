# Shuttle Detector Improvement — Report

**Production is unchanged.** Baseline checkpoint SHA-256
`f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2` verified intact after
every step. Threshold 0.55, tile 256/64, `keep_best_only`, temporal filter off — all
untouched. Two new checkpoints were trained into separate directories and neither is
promoted. **250 tests passing, 0 failing.**

---

## FINAL DECISION

> # `NEEDS_IMPROVEMENT`

The targeted-data candidate **moved the groups it targeted** — 4–6 px recall +6.43 pp,
detector silence on small shuttles −11.3 pp, and it recovers 11.4 % of the instances the
baseline could not see at all. It paid for every one of those gains out of larger objects
(8–11 px **−5.06 pp**), and came out **−1.72 pp worse overall**.

It is not actively harmful — precision *improved* (+1.46 pp) and false positives *fell*
10 % — so this is not `DO_NOT_SHIP`. It is simply not better, and replacing a production
checkpoint requires a reason.

**The control is what makes this interpretable, and it is the most important number in the
report.** Three epochs of fine-tuning on the *unchanged* data gave **+2.00 pp** overall
recall. So the targeted rebalance did not merely fail to help — it **cost 3.72 pp against
what the identical compute bought on the original data**.

---

## 1. Baseline state (STEP 1)

Frozen before anything changed. Record: `outputs/shuttle_improvement/baseline_manifest.json`.

| item | value |
|---|---|
| checkpoint | `runs/shuttle_medium_1024/checkpoint_best_total.pth` |
| **SHA-256** | `f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2` |
| bytes | 134,093,907 |
| threshold | **0.55** (yaml == `PRODUCTION_DEFAULTS` == audit constant) |
| tile / overlap / tiles per frame | 256 / 64 / **9** |
| model resolution / queries / magnification | 1024 / 10 / **4.0×** |
| NMS IoU / policy | 0.45 across tiles / `keep_best_only` |
| temporal filter | disabled |
| evaluation set | 1,926 frames, frame-id list hashed `e720637265ae2bf0…` |
| dataset manifest hashes | recorded for all three splits |

**Baseline metrics reproduced exactly by this harness**: detector-candidate recall
**0.6767**, production-emitted recall **0.6087**, precision **0.7586**, F1 **0.6754**,
**0.243** false positives/frame. Shuttle stage 211.6 ms/frame, 1076.4 MB peak VRAM.

The baseline SHA-256 was re-verified after both training runs and after every evaluation.
It never changed.

---

## 2. Failure analysis (STEP 2)

`failure_records.jsonl` (7,979 records), `failure_summary.json`, 9 contact sheets.
Every ground-truth instance carries video/source id, frame index, timestamp, ground-truth
box, predicted boxes, confidence, pixel size, tile index, distance to tile edge, clutter
measurement and outcome.

### Ground-truth outcomes, frozen test (1,853 instances)

| category | count | share |
|---|---|---|
| DETECTED_TOP1 | 1,128 | 60.87 % |
| DETECTED_LOWER_RANK | 126 | 6.80 % |
| **FALSE_NEGATIVE_OTHER** | **377** | **20.35 %** |
| FALSE_NEGATIVE_SMALL | 135 | 7.29 % |
| FALSE_NEGATIVE_CLUTTER | 74 | 3.99 % |
| INVALID_OR_UNCERTAIN | 13 | 0.70 % |

Recall by clutter band — **the gradient that drove the whole intervention**:

| band | n | recall | no-response share |
|---|---|---|---|
| low | 807 | **0.7497** | 18.6 % |
| medium | 851 | 0.6463 | 21.3 % |
| high | 195 | **0.5077** | **29.7 %** |

### False positives

468 on the frozen test (0.243/frame). Categories that could be **named** from visual
adjudication: `BACKGROUND_OBJECT` (broadcast monitors in shot, 4), `WALL_OR_SIGN` (an
HSBC hoarding hexagon, 1), `COURT_LINE_OR_MARKING` (2), `PLAYER_OR_RACKET_CONFUSION` (1).

**The majority were left `UNKNOWN` and no category was ever assigned automatically.** Most
false positives are a 5–7 px blob on plain court with no attributable object; inventing
`LIGHT_OR_FLOODLIGHT` for them would be fabrication. `LIGHT_OR_FLOODLIGHT` and
`ADJACENT_COURT_OBJECT` from the brief's list **were not observed at all**. A test pins
that the mining path can never write a named category.

### A hypothesis raised and then killed by its own measurement

The corpus warns that its unlabelled frames are "capped, not trusted". 12.6 % of training
frames are unlabelled, and the frozen baseline fires at ≥ 0.55 on **17.9 %** of them.
A blind 48-panel adjudication put **52 %** of those firings as confidently real shuttles
(lower bound; 97.9 % including uncertain) — so the corpus genuinely does contain "shuttle
labelled as background".

That looked like a mechanical explanation for detector silence. **It is not.** Tracing it
through the tile sampler, only **52 of 5,199 empty training tiles (1.0 %, and 0.26 % of
the whole training set)** actually carry a shuttle. That cannot explain a 33 % miss rate.

Also worth recording: the same adjudication on the **test** split found only **10.4 %**
confidently-real. The train/test asymmetry is large, and it is the reason no claim is made
that the frozen test's precision is understated.

---

## 3. Dataset gaps (STEP 3)

Full table: `dataset_gap_report.md`. Exposure ratio = training share ÷ failure share;
below 1.0 means training under-covers the stratum relative to where the model fails.

| stratum | train share | failure share | **exposure** | verdict |
|---|---|---|---|---|
| **high clutter** | 11.61 % | 18.03 % | **0.644** | act — largest actionable gap |
| **4–5 px** | 9.68 % | 16.80 % | **0.576** | act — demonstrably learnable |
| 2–4 px | 3.52 % | 6.63 % | 0.531 | **do NOT act** — below the resolution floor |
| 12–15 px | 1.78 % | 3.54 % | 0.503 | act cautiously — mostly motion streaks |
| 5–6 px | 15.69 % | 17.03 % | 0.921 | near parity |
| low clutter | 49.03 % | 31.20 % | 1.571 | over-covered |

**Lighting: the gap is the opposite of the assumed one.** Training spans mean-grey 62–89;
the unseen clip sits at **129.9**, outside that range on the *bright* side. Brightness
terciles show no monotone recall effect on either split, so this is coverage, not a
demonstrated failure cause.

**Venue, camera angle, camera distance, indoor/outdoor: `UNKNOWN`.** None are recorded
anywhere in the corpus. No exposure ratio can be computed and **no claim that the corpus
lacks venue diversity is made** — that would be a guess. This is a metadata failure, not a
data-volume failure.

---

## 4. New targeted data (STEP 4 and STEP 6)

### What was specified

`collection_spec.md` sizes every ask from a measured deficit — no round numbers:
**+940 high-clutter boxes** (to take 11.61 % → 20 %), **+790 boxes at 4–6 px** (→ 17 %),
**8–12 exhaustively labelled rally segments** (because NO_RESPONSE cases cannot be
detector-proposed), **300–500 frames at grey 90–160**, **600–900 hard negatives**, across
**24 recording setups** (6 venues × 2 cameras × 2 zooms). Total ≈ 3,100–4,400 frames,
about a 40 % addition. Explicitly **no collection below 4 px**.

### What was actually testable

**No new footage exists in this repository and none was manufactured.** What was tested is
a re-derivation of the existing corpus, driven by the same measured gaps:

| change | quantity | evidence |
|---|---|---|
| high-clutter positive tiles duplicated ×2 | 1,595 | exposure 0.644, 24 pp recall gap |
| 4–5 px positive tiles duplicated ×2 | 1,490 | exposure 0.576, band responds to scale |
| contaminated empty tiles excluded | 52 | baseline fires ≥ 0.55 on them |
| hard negatives prioritised | 738 of 818 mined | baseline's own FPs, **TRAIN only** |
| leaked training twins removed | 35 frames / 45 tiles | pixel duplicates of eval frames |

Result: 24,158 training tiles (17,895 positive) against the baseline's 20,054 (14,855).
Negative-to-positive ratio held at 0.35 so the prior is not a second variable. Validation
and test tiles are **byte-identical** to the originals (SHA-256 verified).

**This is a test of oversampling, not of collection.** The distinction matters for the
conclusion and is not blurred anywhere in this report.

---

## 5. Leakage audit (STEP 5)

Full detail: `shuttle_dataset_audit.md`.

Clean: **0 corrupt images, 0 out-of-bounds boxes, 0 non-positive boxes, 0 implausibly
large boxes, 0 exact duplicates spanning splits, 0 clip-id overlap between splits.**
94 degenerate boxes (0.73 %) counted and surfaced, not deleted.

### The finding

**36 of 1,926 frozen-test frames (1.87 %) and 8 of 1,936 validation frames are pixel-level
duplicates of a training frame.** All 44 cross a clip-id boundary.

Both source corpora name frames `000NN_mp4-K` under **independent numbering schemes over
overlapping footage**, so `00013_mp4` in one and `00044_mp4` in the other can be the same
match. Clip-grouped splitting cannot see that.

Two methodological notes, because the first two attempts were wrong:

- An 8 × 8 **average** hash reported 29 cross-split groups. Discarded — on static-camera
  court footage every frame of a rally collapses to one hash value.
- A 16 × 16 dHash found Hamming-0 pairs, but calibration showed **only 36 % of Hamming-0
  pairs are actually duplicates**. A hash-only rule would have over-reported badly.
- The rule used is **pixel MAE ≤ 6.0 and ≤ 2 % of pixels differing by more than 8 levels**,
  chosen from a measured MAE-by-Hamming-band table.

**Measured impact: ≤ 0.4 pp on every headline metric** (emitted recall 0.6087 → 0.6050,
precision 0.7586 → 0.7560). On the 25 leaked boxes the baseline scores 0.88 against 0.6087
overall — memorisation is visible — but they are 1.35 % of the set. **The baseline stands.**
Both all-frames and leak-free numbers are reported throughout, and the 35 training twins
were removed from the targeted set.

---

## 6. Training experiment design (STEP 6)

`experiment_config.yaml`. Two arms from the same initialisation, **one variable**:

| | control | candidate |
|---|---|---|
| data | `shuttle_tiled` (original) | `shuttle_targeted` (rebalanced) |
| tiles | 20,054 | 24,158 |
| everything else | identical | identical |

Schedule for both: 3 epochs, batch 3 × accum 5, lr 5e-5 / encoder 7.5e-6, 1 warm-up epoch,
seed 20260823, `run_test: False`. Wall time 2.70 h and 3.10 h.

**Architecture was not touched** — the brief forbids changing architecture and data
together, and nothing about the model moved.

### The control is the point

Fine-tuning any converged model for three more epochs moves its metrics. Without an arm
that gets the same extra training on the original data, a candidate gain cannot be
attributed to the data. The control is what turned "targeted data didn't help" into
"targeted data cost 3.72 pp against the same compute spent on the original data".

---

## 7. Overall metrics (STEP 7) — frozen test, 1,853 instances

| metric | baseline | control | candidate | candidate vs baseline |
|---|---|---|---|---|
| detector-candidate recall | 0.6767 | **0.6967** | 0.6595 | **−1.72 pp** |
| 95 % CI | [0.6551, 0.6977] | [0.6754, 0.7172] | [0.6376, 0.6807] | overlapping |
| production-emitted recall | 0.6087 | **0.6276** | 0.5942 | −1.45 pp |
| precision | 0.7586 | 0.7646 | **0.7732** | **+1.46 pp** |
| F1 | 0.6754 | **0.6894** | 0.6720 | −0.34 pp |
| false positives / frame | 0.1864 | 0.1859 | **0.1677** | **−10.0 % rel.** |
| AP50 | 0.5533 | **0.5664** | 0.5292 | −2.41 pp |
| AP50-95 | 0.1599 | **0.1630** | 0.1475 | −1.24 pp |

Leak-free (1,828 instances): baseline 0.6740 / control 0.6953 / candidate 0.6603 — same
ordering.

---

## 8. Stratified metrics (STEP 7)

### By size — the whole story in one table

| band | n | baseline | control | candidate | cand vs base |
|---|---|---|---|---|---|
| 0–4 px | 52 | 0.0000 | 0.0000 | 0.0000 | 0.00 |
| **4–6 px** | 311 | 0.3537 | 0.3987 | **0.4180** | **+6.43 pp** |
| 6–8 px | 681 | 0.7724 | **0.7944** | 0.7518 | −2.06 pp |
| 8–11 px | 613 | 0.7977 | **0.8173** | 0.7471 | **−5.06 pp** |
| > 11 px | 196 | **0.6582** | 0.6378 | 0.6224 | −3.58 pp |

Small-shuttle silence fell hard: no-response in 4–6 px **0.5370 → 0.4244** (control:
0.5113). But it rose in 8–11 px, 0.1158 → 0.1631. **The model moved its operating scale
down; it did not get better at seeing shuttles.**

### By clutter — the intervention failed on its primary target

| band | n | baseline | control | candidate |
|---|---|---|---|---|
| low | 814 | 0.7482 | 0.7482 | 0.7211 |
| medium | 845 | 0.6473 | **0.6852** | 0.6379 |
| high | 194 | 0.5052 | **0.5309** | **0.4948** |

High clutter was the largest measured gap and the main reason for the rebalance. Doubling
high-clutter positives produced **0.4948 — below the baseline and well behind the
control**. Three more epochs on unmodified data did more for clutter than data explicitly
rebalanced toward it.

### The NO_RESPONSE-derived group — the one place targeting led

| stratum | n | baseline | control | candidate |
|---|---|---|---|---|
| instances the baseline could not see at all | 438 | 0.0000 | 0.1050 | **0.1142** |

### In-domain, unseen venue, low light

| stratum | n | baseline | control | candidate |
|---|---|---|---|---|
| darkest clip tercile | 350 | 0.7000 | **0.7057** | 0.6571 |
| brighter two thirds | 1,503 | 0.6713 | **0.6946** | 0.6600 |
| unseen venue | — | — | — | **UNKNOWN — no venue labels exist; see §9** |

---

## 9. Unseen-video results (STEP 7/C4)

Full detail: `unseen_video_validation.md`. **No ground truth on either clip — counts only.**

| clip | baseline firing frames | resolvable? | control | candidate | result |
|---|---|---|---|---|---|
| `smoke.mp4` (119 fr) | 68 | **yes** | +7.35 % coverage | **−7.35 %** | **PASS** |
| `night.mp4` (319 fr) | **7** | **no** | +28.8 % (2 frames) | −57.1 % (4 frames) | **NOT RESOLVABLE** |

On the night clip a 25 % relative change is **1.8 frames**. Reporting the −57.1 % as a
robustness failure would be reading noise as signal.

One flagged observation with no claim attached: on `smoke.mp4` the candidate's mean
detection run drops from **7.56 to 4.85 frames** while covering only 7 % fewer frames —
its detections are more fragmented in time.

---

## 10–11. Production latency and VRAM (STEP 8)

Full detail: `production_benchmark.md`. Measured inside the real unified pipeline,
CUDA-synchronised, per-frame amortised.

| clip | arm | shuttle inference | p95 | total pipeline | FPS | peak VRAM |
|---|---|---|---|---|---|---|
| 720 × 1280 | baseline | 210.1 ms | 210.7 | 300.7 ms | 3.31 | 1938.3 MB |
| 720 × 1280 | candidate | 210.4 ms | 211.4 | 301.2 ms | 3.30 | 1938.3 MB |
| 1280 × 720 | baseline | 210.8 ms | 211.8 | 283.5 ms | 3.50 | 1938.3 MB |
| 1280 × 720 | candidate | 210.6 ms | 211.6 | 282.5 ms | 3.52 | 1938.3 MB |

Shuttle-stage isolation on the frozen test: baseline 211.61 / control 211.98 / candidate
212.00 ms, **peak allocated VRAM 1076.4 MB identical across all three**.

**There is no 1080p source clip in this repository** — recorded, not substituted. It
matters little: every detector is fed a 640 × 640 resize, and the shuttle stage differs by
0.3 % between the two available native resolutions.

---

## 12. Regression results (STEP 9)

`regression_and_benchmark.json`. Same clip, same frames, only the shuttle checkpoint
swapped.

| check | baseline | candidate |
|---|---|---|
| frames | 240 | 240 |
| duplicate frame indices | **0** | **0** |
| skipped frames | **0** | **0** |
| non-monotonic timestamps | **0** | **0** |
| valid JSON | **yes** | **yes** |
| NaN or infinity anywhere in the record tree | **0** | **0** |

Component isolation over 240 frames — **PASS**:

| component | result |
|---|---|
| court + homography | **unchanged** |
| players | **unchanged** |
| player track ids | **unchanged** |
| detection recovery / provenance | **unchanged** (inside the players payload) |
| rackets | **unchanged** |
| frame index, timestamp, shot boundary | **unchanged** |
| shuttle | differs on 3 frames — the only thing allowed to change |

**Test suite: 250 passed, 0 failed.** 24 new tests; no existing test modified.

---

## 13. What improved

1. **4–6 px recall: +6.43 pp** (0.3537 → 0.4180), beating the control by +1.93 pp.
   Replicated on validation (+6.94 pp).
2. **Detector silence on small shuttles: −11.3 pp** (no-response 0.5370 → 0.4244),
   more than four times the control's −2.6 pp.
3. **Recovery of previously invisible instances: 11.42 %** of the 438 the baseline could
   not see at any confidence — ahead of the control's 10.50 %.
4. **Precision +1.46 pp and false positives −10 %.** The candidate is the most
   conservative of the three.
5. **The control: +2.00 pp overall recall, +1.31 pp AP50, at no precision cost**
   (0.7586 → 0.7646) and no extra false positives.

## 14. What did not improve

1. **Overall recall: −1.72 pp.** The intervention is net negative.
2. **High clutter — the primary target — got worse**: 0.5052 → 0.4948, and 3.61 pp behind
   the control. The largest measured gap was addressed and the fix did not work.
3. **8–11 px: −5.06 pp**, 6–8 px −2.06 pp, > 11 px −3.58 pp. Every band above the target
   regressed.
4. **AP50 −2.41 pp, AP50-95 −1.24 pp.**
5. **Nothing at all below 4 px** — 0.0000 for all three models, as predicted.
6. **The label-noise hypothesis** was real but 40× too small to matter (0.26 % of training).

## 15. Remaining failure modes

| mode | share of frozen-test misses | status |
|---|---|---|
| `FALSE_NEGATIVE_OTHER` — median 7.5 px, sharp, in contrast, whole inside a tile | **20.35 % of all GT** | **unexplained by anything measured** |
| detector silence (no candidate at a 0.01 floor) | 23.6 % of all GT | reduced 0.06 pp — essentially untouched |
| below 4 px | 2.8 % of all GT | architectural floor, not a data gap |
| high clutter | 10.5 % of GT, recall 0.4948 | **worse after the intervention** |
| motion streaks above 11 px | 10.6 % of GT | untouched |

## 16. Final production decision

> # `NEEDS_IMPROVEMENT`

| criterion | requirement | measured (candidate, frozen test) | result |
|---|---|---|---|
| **C1 RECALL** | +2.0 pp overall **or** a targeted group +5.0 pp with no other group regressing > 2.0 pp | overall **−1.72 pp**; 4–6 px **+6.43 pp** but 6–8 px −2.06 pp and 8–11 px −5.06 pp | **FAIL** |
| **C2 PRECISION** | ≥ 0.700, no worse than −3.0 pp | **0.7732** (+1.46 pp) | PASS |
| **C3 FALSE POSITIVES** | ≤ 0.28/frame, not more than +50 % rel. | **0.1677** (−10.0 % rel.) | PASS |
| **C4 UNSEEN ROBUSTNESS** | coverage within −25 %, candidates within +100 % | −7.35 % on the resolvable clip | PASS |
| **C5 LATENCY** | within +5 % | +0.2 % vs baseline in the same harness | PASS |
| **C6 VRAM** | within +10 % | 1076.4 MB, identical | PASS |
| **C7 PIPELINE REGRESSION** | suite passes, no frame/schema/component changes | 250 tests pass; all components byte-identical | PASS |

Six of seven pass. **C1 fails, and C1 is the reason to change a checkpoint.**

`NEEDS_IMPROVEMENT` rather than `DO_NOT_SHIP` because nothing is violated: the candidate's
recall CI overlaps the baseline's, its F1 is flat (−0.34 pp), and it is *better* on
precision and false positives. It is a lateral trade, not a regression.

### The control was not promoted either, and the reason is methodological

The control reaches **+2.00 pp** on the frozen test — exactly the C1 bar. But on
**validation**, where selection is required to happen, it reached only **+1.61 pp** and
failed C1. Promoting it now because it crossed the line on the held-out split is precisely
the test-set selection the protocol forbids. The decision was locked on validation before
the frozen test was touched (`decision_lock_valid.json`) and it stands.

### Recommended next steps, in evidence order

1. **Re-run the control arm properly.** It is the only thing that improved anything
   overall, at no precision cost, and it was never optimised — 3 epochs at one learning
   rate. Sweep epochs and learning rate **on validation**, then confirm once. This is
   cheap and has the strongest evidence behind it.
2. **Do not repeat oversampling.** Duplicating tiles adds sampling weight, not
   information: the model saw the same 1,595 crops twice and shifted its operating scale
   rather than learning what clutter looks like. (That mechanism is a **hypothesis** — this
   experiment measured the effect, not the cause.)
3. **Collect the data in `collection_spec.md`.** The gap audit's conclusion is untouched by
   this result: high clutter (exposure 0.644) and 4–6 px (0.576) are genuinely
   under-covered. What has been refuted is *re-weighting*, not *collection*.
4. **Record venue, camera, zoom and lighting at capture time.** Four of the brief's nine
   distribution questions are unanswerable and will stay unanswerable without this.
5. **Still do not add shuttle tracking.** 23.6 % of ground truth produces no candidate at
   any confidence; a tracker cannot consume a detection that does not exist.

---

## Deliverables

```
SHUTTLE_DETECTOR_IMPROVEMENT_REPORT.md      this report

shuttle_improvement.py            STEPS 1,2,3,5 - manifest, mining, gap, integrity
shuttle_visual_adjudication.py    STEP 2 - blind adjudication of unlabelled-frame firings
shuttle_leakage_verify.py         STEP 5 - pixel-level cross-split duplicate verification
build_shuttle_targeted.py         STEP 4/6 - hard-negative mine + targeted dataset build
train_shuttle_targeted.py         STEP 6 - the two-arm controlled fine-tune
eval_shuttle_candidate.py         STEP 7 - failure-stratified evaluation
regression_shuttle_candidate.py   STEP 8/9 - benchmark and end-to-end regression
unseen_shuttle_validation.py      C4 - unseen-video counts
src/tests/test_shuttle_improvement.py       24 tests

outputs/shuttle_improvement/
  baseline_manifest.json              frozen_test_frame_ids.txt
  failure_records.jsonl               failure_summary.json  failure_summary_{valid,test}.json
  failure_contact_sheets/  (9)        hard_negative_candidates.csv
  unlabelled_probe.json               unlabelled_adjudication.json
  unlabelled_frame_detections.csv     unlabelled_adjudicated_{train,test}.csv
  dataset_gap.json                    dataset_gap_report.md
  integrity_merged.json               shuttle_dataset_audit.md
  leakage_verification.json           cross_split_duplicates.csv  nearest_train_all.csv
  shuttle_split_manifest.json         collection_spec.md
  targeted_dataset_manifest.json      experiment_config.yaml
  training_{control,candidate}.json
  pergt_{model}_{valid,test}.csv      frames_{model}_{valid,test}.json
  stratified_{valid,test}.csv         stratified_metrics.json
  promotion_criteria.json             decision_lock_valid.json
  baseline_vs_candidate.md            production_benchmark.md
  unseen_video_validation.md          unseen_video_validation.json
  regression_and_benchmark.json

runs/shuttle_medium_1024_control/    control arm  (NOT promoted)
runs/shuttle_medium_1024_targeted/   candidate arm (NOT promoted)
rfdetr_data/shuttle_targeted/        the targeted training set
```

## Corrections made during this work

**Two mistakes were caught and fixed; both would have produced a plausible-looking wrong
answer.**

1. **The first evaluation round compared three copies of the baseline.**
   `checkpoint_best_total.pth` in a fine-tune run is bit-identical to the initialisation,
   because the initial evaluation is never beaten. All three models produced identical
   metrics including identical COCO AP — which reads exactly like a legitimate "targeted
   data changed nothing" result. Fixed to use `checkpoint_best_regular.pth`, with a
   runtime guard and a test.

2. **The first near-duplicate scan reported 29 phantom cross-split leaks.** An 8 × 8
   average hash collapses every frame of a static-camera rally to one value. Replaced with
   a 16 × 16 dHash **plus a pixel-level check**, after calibration showed only 36 % of
   Hamming-0 pairs are real duplicates.
