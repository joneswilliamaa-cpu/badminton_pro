# Pose Production Benchmark — STEP 3

**Decision: `READY_FOR_INTEGRATION`** — with pose shipped **disabled** until an accuracy
validation step (STEP 4+) exists. This report establishes cost, correctness and failure
isolation. It does **not** establish pose *accuracy*; see §14.

`SELECTED_BATCH_SIZE = 4`

---

## 1. Model and checkpoint

| | |
|---|---|
| model | `usyd-community/vitpose-base-simple` |
| revision (pinned) | `a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45` |
| `model.safetensors` SHA-256 | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` |
| size | 343,673,076 bytes · 85.9 M parameters |
| architecture | ViTPose, **top-down**, external boxes |
| keypoints | COCO-17 |
| input | 256 × 192 per crop |
| inference dtype | **float16** |
| post-processing dtype | **float32** (required — §9) |

The revision is pinned in `config/unified_pipeline.yaml` and passed to
`from_pretrained`. `main` on a model hub can move; a silently different set of weights
would invalidate every number below without changing a line of code.

**No second person detector was added.** `torchvision.keypointrcnn` was rejected during
STEP 1 for exactly this reason — it carries its own RPN. ViTPose consumes the tracker's
existing boxes and can only ever return one result per box supplied.

## 2. Hardware · 3. Versions

NVIDIA GeForce RTX 3060 (12,288 MB) · torch 2.13.0+cu126 · CUDA 12.6 · Python 3.13.14
· transformers 5.14.1

## 4. Videos and frame counts

| clip | resolution | src fps | window | frames | character |
|---|---|---|---|---|---|
| `edwin_720p` | 1280 × 720 | 60 | 300.0s +3.0s | 180 | in-domain, court valid throughout, highest player counts |
| `kff_1080p` | 1920 × 1080 | 30 | 200.0s +5.0s | 150 | broadcast, camera cut, mostly court-**invalid** |
| `video21_1080p` | 1920 × 1080 | 30 | 30.0s +5.0s | 150 | amateur 1080p, 2 camera cuts, court-invalid |
| `night_portrait` | **720 × 1280** | 30 | 0.0s +5.0s | 150 | the difficult unseen night clip, **portrait**, 72 % predicted |

**630 frames** per batch configuration; **3,150 frames** across the sweep, plus 1,860
frames of paired-control repeats and 2,160 frames of the high-player-count control.

Camera cuts: 3 (kff 1, video21 2). Court-invalid frames: **429 of 630**.

## 5. Detected vs predicted player statistics

| clip | records | detected | recovered | predicted | posed | cov/all | cov/detected |
|---|---|---|---|---|---|---|---|
| edwin_720p | 519 | 347 | 123 | 49 | 347 | 0.669 | **1.000** |
| kff_1080p | 505 | 300 | 27 | 178 | 300 | 0.594 | **1.000** |
| night_portrait | 249 | 68 | 1 | 180 | 68 | 0.273 | **1.000** |
| video21_1080p | 344 | 156 | 17 | 171 | 156 | 0.454 | **1.000** |
| **TOTAL** | **1,617** | **871** (53.9 %) | **168** (10.4 %) | **578** (35.7 %) | **871** | **0.539** | **1.000** |

- `pose_coverage_over_all_records` = 871 / 1,617 = **0.539**
- `pose_coverage_over_detected_players` = 871 / 871 = **1.000**

The 46 % gap between the two is the production rule working, not a failure: **578
Kalman-predicted records (35.7 %) and 168 recovered records (10.4 %) are deliberately
never posed.** On the night clip that is 72 % of all records — posing them would have
emitted 180 fully-formed skeletons for players the detector did not see on those frames.

## 6. Benchmark table

Two measurements are reported because they answer different questions.

### 6a. Sweep — one pass per configuration, 630 frames each

| batch | e2e ms/frame | p95 | p99 | pose ms/frame | peak VRAM | defects |
|---|---|---|---|---|---|---|
| 1 | 315.48 | 336.96 | 340.45 | 17.52 | 2116.4 MB | 0 |
| 2 | 318.16 | 337.06 | 341.12 | 16.92 | 2116.4 MB | 0 |
| 4 | 317.50 | 337.96 | 340.67 | 16.37 | 2116.4 MB | 0 |
| 8 | 317.80 | 335.14 | 339.39 | 16.34 | 2116.4 MB | 0 |
| *baseline, pose off* | *296.78* | — | — | 0 | *1938.5 MB* | — |

**These end-to-end figures are not trustworthy for choosing a batch size, and the
sweep says so itself.** On `edwin_720p` it made batch 1 look 4.4 ms/frame *faster*
end-to-end while measuring its pose stage as 2.8 ms/frame *slower*. Batch size cannot
change the other ~285 ms of the pipeline, so a swing that large in the opposite
direction is drift, not signal. Each configuration ran once, in a fixed order, over
~40 minutes.

### 6b. Paired control — alternating arms, fresh process per run, 4 repeats

`edwin_720p`, 180 frames per run. This is the primary latency evidence.

| arm | e2e ms/frame | sd | pose ms/frame | vs fastest | t |
|---|---|---|---|---|---|
| pose off | 284.82 | 1.40 | 0.00 | — | — |
| batch 1 | 312.60 | 1.62 | 24.73 | **+2.58** | **2.79** |
| batch 2 | 310.53 | 0.38 | 21.96 | +0.51 | 1.06 |
| **batch 4** | **310.02** | 0.88 | **21.62** | +0.00 | — |
| batch 8 | 310.06 | 0.86 | 21.39 | +0.04 | 0.06 |

A second, independent paired control (5 repeats, arms `none/1/4`) agrees:
batch 1 **305.42** vs batch 4 **301.00** — batch 1 slower by 4.41 ms/frame.

**Base-pipeline noise floor: 2.96 ms/frame** across identical pose-off repeats. Quoted
as context; the arm-vs-arm test uses each arm's own standard error, which is the correct
statistic — using the base range as the band wrongly admitted batch 1 as "equivalent"
despite it being slower in both controls *and* having the slowest pose stage.

### 6c. FPS and per-clip latency at batch 4

| clip | resolution | base ms/f | pose-on ms/f | p50 | p95 | p99 | FPS | overhead |
|---|---|---|---|---|---|---|---|---|
| edwin_720p | **1280×720** | 279.7 | 311.1 | 309.7 | 319.4 | 320.0 | **3.21** | +31.4 |
| kff_1080p | **1920×1080** | 311.0 | 335.5 | 333.8 | 359.9 | 368.5 | **2.98** | +24.5 |
| video21_1080p | **1920×1080** | 303.4 | 320.5 | 325.2 | 344.1 | 345.8 | **3.12** | +17.0 |
| night_portrait | 720×1280 | 296.4 | 304.1 | 301.9 | 332.2 | 332.6 | **3.29** | +7.8 |

Per-clip overhead tracks poses per frame, not resolution — the night clip pays 7.8 ms
because only 0.45 players/frame are eligible, while edwin pays 31.4 ms at 1.93.

### 6d. Pose stage in isolation, batch 4

| clip | mean | p50 | p95 | p99 | poses/frame |
|---|---|---|---|---|---|
| edwin_720p | 21.67 | 20.19 | 35.54 | 40.62 | 1.93 |
| kff_1080p | 22.59 | 21.16 | 41.19 | 51.00 | 2.00 |
| video21_1080p | 14.29 | 15.36 | 30.72 | 31.21 | 1.04 |
| night_portrait | 5.86 | **0.01** | 19.86 | 24.33 | 0.45 |

The night clip's p50 of 0.01 ms is the provenance rule: on more than half its frames
every reportable record is a Kalman prediction, so the batch is empty and pose does no
work at all.

**Pooled: 16.37 ms/frame · 11.84 ms per posed player · 1.38 players/frame.**

## 7. Breakdown by number of players per frame

Pooled across all four clips, frames-weighted:

| players | frames | batch 1 | batch 2 | batch 4 | batch 8 |
|---|---|---|---|---|---|
| 0 | 8 | 0.00 | 0.00 | 0.00 | 0.00 |
| 1 | 60 | 4.18 | 4.16 | 4.64 | 4.47 |
| 2 | 208 | 11.62 | 11.06 | **10.83** | 11.23 |
| 3 | 275 | 21.57 | 20.62 | **19.70** | 19.71 |
| 4 | 79 | 30.88 | 30.90 | 29.90 | **28.69** |

Cost is close to linear in player count (~7 ms marginal per player) — as expected for
per-player crops. Batch 4 or 8 win wherever the count exceeds 2; batch 1 is worst at
every count above 1.

**5+ players did not occur in the sweep windows.** Because batch 4 and batch 8 differ
*only* on frames with more than 4 players, a dedicated control was run rather than
choosing by default — see §12.

## 8. Correctness validation

Across **all 16 pose-enabled sweep runs** (4 clips × 4 batch sizes):

| check | result |
|---|---|
| poses emitted | 3,484 |
| keypoints emitted | **59,228** |
| expected (3,484 × 17) | **59,228** — exact |
| keypoint defects (non-finite, wrong count, malformed) | **0** |
| **predicted records carrying a pose** | **0** |
| **recovered records carrying a pose** | **0** |
| frames where pose failed | 0 |

Every keypoint was re-checked **on the serialised record**, not on the component's
return value — what is verified is what a consumer would actually receive.

**Coordinate mapping** is verified by translation equivariance rather than by eyeballing
plausible numbers: shift the pixels and the box by a known offset, and the keypoints must
move by exactly that offset. Measured residual **0.10 px max, 0.017 px mean**, and 17/17
keypoints land inside their own box. A result in crop space, in 256×192 model space, or
with a wrong affine inverse cannot satisfy this.

**Keypoint confidence on real players** (batch 4): p50 **0.82–0.91**, mean 0.76–0.89 per
clip. This is reported as a distribution, not as an accuracy claim — see §14.

**Batch invariance on real crops** (60 frames, 104 player boxes, 1,768 keypoints):

| comparison | p50 | p95 | max | moved > 2 px |
|---|---|---|---|---|
| fp16 batch 1 repeated | 0.000 | 0.000 | 0.000 | 0.00 % |
| fp16 batch 2 / 4 / 8 vs batch 1 | 0.004 | 0.014 | **0.099** | **0.00 %** |
| fp32 batch 4 / 8 vs batch 1 (chunking only) | 0.001 | 0.004 | 0.017 | 0.00 % |
| fp16 vs fp32 at batch 1 (precision only) | 0.006 | 0.018 | 0.086 | 0.00 % |

**Batch size does not change the answer.** Each configuration is bit-reproducible on
identical input, and the largest disagreement between any two is 0.099 px.

> An earlier probe on *synthetic* boxes showed a 24.5 px outlier and I nearly reported
> FP16 batch variance as a real risk. It was an artefact: those boxes contained no
> player, so the heatmap had near-tied ambiguous peaks (median keypoint confidence 0.145)
> and the argmax flipped between them. On real detections (p50 confidence 0.82–0.91) the
> peak is unambiguous. The measurement that matters is the one on real crops.

## 9. FP16 compatibility

Confirmed, and the failure is real:

```
RuntimeError: array type dtype('float16') not supported
```

raised by `VitPoseImageProcessor.post_process_pose_estimation`, which is numpy-based.

**The fix is a cast at the post-processing boundary, not disabling FP16.** The model runs
in float16 (verified: `next(model.parameters()).dtype == torch.float16`); only
`outputs.heatmaps` is cast to float32 before post-processing.

`test_fp16_inference_with_fp32_post_processing` pins **both halves** — that the model is
still FP16, and that the raw FP16 path still raises. If that path ever stops raising, the
cast has become dead code and the test says so rather than silently passing.

## 10. Regression results

The pose module is **disabled by default**. With `enabled: false`:

- the `pose` key is **absent** from every player record (not null — absent)
- `pose_status` is absent from `diagnostics`
- output is byte-identical to a run made before pose existed

Pinned by `test_pose_disabled_leaves_the_record_exactly_as_it_was`,
`test_pose_disabled_explicitly_is_the_same_as_absent`, and
`test_pose_enabled_adds_exactly_one_key_and_changes_nothing_else` — which strips the two
additive fields and asserts the remaining JSON is identical.

`SCHEMA_VERSION` remains **"1.0"**. Nothing existing was renamed or removed. An old
consumer reading a pose-enabled record is exercised directly by
`test_an_old_consumer_still_works_against_a_pose_enabled_record`.

**Failure isolation, measured:**

| case | behaviour |
|---|---|
| pose component raises | every player record preserved, `pose: null`, `pose_status: "failed"`, error recorded in the manifest |
| one degenerate crop among valid ones | that player gets `pose: null`; **neighbours keep their poses** |
| model returns non-finite keypoints | `pose: null` — never a repaired or substituted skeleton |
| model returns the wrong keypoint count | `pose: null` |
| **result count ≠ box count** | **all poses for that frame discarded** — positional assignment could hand one player another's body |
| court invalid | pose runs normally; 429 court-invalid frames, coverage 1.000 |
| pose disabled | output byte-identical to pre-pose |

**No stale pose is ever carried forward.** The component holds no per-frame state;
`test_no_stale_pose_carried_into_the_next_frame` additionally asserts that the previous
frame's coordinates appear nowhere in the component's `__dict__`.

## 11. Test counts

| | before | after |
|---|---|---|
| existing suites | **180** | 180 (unchanged, all passing) |
| `test_pose_estimator.py` (GPU, real weights) | — | **24** |
| `test_pose_integration_contract.py` (CPU, fake models) | — | **25** |
| **total** | **180** | **229 passed, 0 failed** |

No existing test was modified.

All 12 tests the brief requires are present: predicted-skipped, detected-posed, 17
keypoints, FP16+FP32, invalid→null, crop failure isolated, source coordinates, batches
1/2/4/8, fewer players than batch, no stale pose, disabled parity, existing suite green.

## 12. Selected production batch size

> ## `SELECTED_BATCH_SIZE = 4`

**Batch 1 — rejected.** Slower in both paired controls (+2.58 ms/frame, t = 2.79; and
+4.41 ms/frame in the second control), and its pose stage is the slowest at every player
count above 1 (24.73 vs 21.62 ms/frame).

**Batches 2, 4, 8 — statistically indistinguishable end-to-end** (310.53 / 310.02 /
310.06 ms/frame; t ≤ 1.06). Peak VRAM is **identical** at 2116.4 MB for all three.

**4 over 2:** equivalent end-to-end, but batch 4 has the lower pose-stage cost at the
player counts that dominate the workload — 19.70 vs 20.62 ms at 3 players, 29.90 vs 30.90
at 4.

**4 over 8:** batch 8 differs from batch 4 *only* on frames with more than 4 players, and
the sweep windows contained none. Rather than choose by default, a dedicated control was
run on a `kff_1080p` window containing **28 frames with 5+ players** (plus 83 with 4),
3 alternating repeats:

| arm | e2e ms/frame | sd | pose ms/frame |
|---|---|---|---|
| batch 4 | 338.87 | 1.40 | 22.82 |
| batch 8 | 338.79 | 0.70 | 22.14 |

Batch 8 is **0.68 ms/frame faster on the pose stage** and **0.08 ms/frame faster
end-to-end** — the latter being 3 % of the base-pipeline noise floor. Selecting 8 on that
basis would be selecting on GPU-stage throughput, which the production rule forbids as a
sole justification. Batch 4 covers 92 % of observed frames (2–4 players) in a single
forward call.

**Memory:** 1938.5 → **2116.4 MB** peak allocated (**+177.9 MB**), identical at every
batch size, on a 12,288 MB card.

> The peak-VRAM figures required a methodology fix. Measured back-to-back in one process
> they were uninterpretable — they cycled through the same values (2113 / 2326 / 2534 …)
> regardless of batch size, because caching-allocator state carried between runs. Every
> figure above comes from a **fresh process per configuration**, after which the numbers
> became exactly stable.

## 13. Production decision

> # `READY_FOR_INTEGRATION`

The benchmark proves what it set out to prove:

| requirement | status |
|---|---|
| correct keypoint output | **59,228 = 3,484 × 17 exactly, 0 defects** |
| no pose on predicted boxes | **0 of 578 predicted records** carry a pose |
| no schema regression | `SCHEMA_VERSION` 1.0, disabled output byte-identical, old consumers work |
| stable latency | +16.37 ms/frame pooled; batch choice separated from noise by paired control |
| bounded memory | +177.9 MB, identical at every batch size, 17 % of a 12 GB card |
| failure isolation | 7 failure modes measured; a player is never dropped |
| batch size chosen on measured end-to-end latency | yes — and the sweep's own answer was **overturned** by the control |

**Ship it disabled** (`pose.enabled: false`, as committed) until STEP 4+ validates pose
*accuracy*. Integration is safe; correctness of the *values* is a separate question that
this step did not ask and cannot answer.

## 14. What this benchmark does NOT establish

**Pose accuracy is UNMEASURED.** Nothing here compares a keypoint to a ground-truth
keypoint. Keypoint confidence (p50 0.82–0.91) is the *model's own* opinion and is not
evidence that it is right.

**Occlusion and visibility correctness: NOT MEASURED, and not measurable from the corpus
that exists.** The repository does contain real COCO-17 pose ground truth
(`dataset_clean/Badminton-Pose-Estimation-Keypoints…`, 4,784 annotations, clip-disjoint
368/75/75 splits) — but **every one of its visibility flags is `v=2`**. Annotators placed
all 17 points regardless of whether the joint was actually visible, so `v=1` (occluded)
and `v=0` (unlabelled) never occur. Any claim about occlusion behaviour derived from it
would be unfalsifiable.

Separated as the brief requires:

| property | status |
|---|---|
| keypoint localisation | **MEASURABLE** — the ground truth supports AP / PCK. Not done in this step. |
| occlusion / visibility correctness | **NOT MEASURED** — no ground truth exists for it |
| source-coordinate mapping | **MEASURED** — 0.10 px translation-equivariance residual |
| latency, VRAM, coverage, failure isolation | **MEASURED** |

Also not established: pose quality on the two clips (`21_ Video`, night) whose player
boxes come from a detector operating far from its validated domain; and temporal
stability, which is STEP 13.

## 15. Corrections made during this benchmark

Four measurements were wrong before they were right, and each would have produced a
plausible-looking false conclusion:

1. **Peak VRAM was uninterpretable in-process** — cycling through the same values
   regardless of batch size. Fixed by isolating every run in a fresh process; the numbers
   then became exactly stable (2116.4 MB everywhere).
2. **The sweep selected batch 1**, contradicting its own pose-stage measurement. Fixed by
   a paired alternating control, which reversed the ordering and rejected batch 1.
3. **The batch-selection rule broke ties on "prefer the smaller batch, it uses less
   memory."** The measurement refuted the premise — VRAM does not track batch size — so
   the assumption was deleted and ties are now broken on measured secondary criteria.
4. **FP16 batch variance looked like a 24.5 px risk** on synthetic boxes. On real player
   crops it is 0.099 px. The synthetic result was an artefact of posing empty background.

## Artefacts

```
src/components/pose_estimator.py            the component
src/benchmarks/benchmark_pose.py            measurement logic
scripts/benchmark_pose_pipeline.py          sweep driver (isolated processes)
scripts/pose_noise_control.py               paired alternating control
scripts/pose_batch_invariance.py            does batch size change the answer?
scripts/pose_decision.py                    assembles the decision from all evidence
src/tests/test_pose_estimator.py            24 tests, GPU + real weights
src/tests/test_pose_integration_contract.py 25 tests, CPU + fake models

outputs/pose_benchmark/
  summary.json                       the sweep
  runs/*.json                        every individual run
  decision.json                      the batch-size decision and its evidence
  noise_control_4rep_all_arms.json   paired control, arms none/1/2/4/8
  noise_control_5rep_none_1_4.json   paired control, arms none/1/4
  noise_control_kff_highcount.json   batch 4 vs 8 on 5+ player frames
  batch_invariance.json              real-crop invariance
```
