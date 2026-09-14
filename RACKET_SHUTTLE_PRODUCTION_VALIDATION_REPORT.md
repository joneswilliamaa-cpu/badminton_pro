# Racket and Shuttle Detector — Production Validation Report

Every number was measured in this session on an RTX 3060. No model was retrained,
replaced or re-thresholded; the shipped checkpoints were run in their production
configuration and only measured. `config/unified_pipeline.yaml` is unchanged
(racket 0.45, shuttle 0.35) — pinned by test.

---

## 1. Executive summary

**Racket: CONDITIONALLY_READY. Shuttle: NEEDS_IMPROVEMENT.**

| | racket | shuttle (frame level) |
|---|---:|---:|
| precision @ production threshold | **0.810** | **0.583** |
| recall | **0.613** | **0.723** |
| F1 | 0.698 | 0.646 |
| AP50 / AP50-95 | 0.581 / 0.241 | 0.587 / 0.168 |
| false positives per frame | 0.287 | **0.497** (≈894/min at 30 fps) |
| unseen-clip precision (manual) | **0.818** (9 TP / 2 FP / 2 uncertain) | **0.0** (0 TP / 1 FP) |
| latency | 48.2 ms/frame | **209.5 ms/frame** |

Three findings drive the decisions.

1. **The racket detector finds rackets but localises them poorly.** At IoU 0.3 precision
   is 0.935; at 0.5 it is 0.810; at 0.75 it collapses to 0.323. **92% of its "false
   positives" are boxes on real rackets** with IoU between 0.1 and 0.5 — not
   hallucinations. It generalises: 0.818 precision on an unseen night clip versus 0.810
   in-domain.

2. **The shuttle detector's precision is materially worse than the tile-level number
   suggests, and its cost is entirely GPU.** Tile-level precision 0.777 falls to **0.583**
   at frame level, because production runs 12.2× more background tiles per positive than
   the tile test set contains. Of the 209.5 ms/frame, **208.4 ms (99.5%) is the nine
   forward passes**; tiling, box restoration and NMS together cost 0.12 ms.

3. **The shuttle detector does not generalise to unseen conditions.** On an unseen night
   clip it produced **1 detection in 24 frames (0.042/frame) and it was a false positive**
   on a wall beside a floodlight, against 0.542/frame in-domain — a 13× collapse.

## 2. Scope and non-goals

Measured: accuracy, failure modes, generalisation, temporal consistency, threshold
behaviour, latency attribution. **Not** done: retraining, replacing, optimising, or
changing any production threshold. Protected files (`pipeline.py`,
`perception_pipeline.py`, `player_tracking/`, `calibrate.py`, checkpoints, existing tests)
were not modified.

## 3. Model inventory

| | racket | shuttle |
|---|---|---|
| checkpoint | `runs/racket_medium_1152/checkpoint_best_total.pth` | `runs/shuttle_medium_1024/checkpoint_best_total.pth` |
| architecture | RF-DETR Medium | RF-DETR Medium |
| inference resolution | 1152 | 1024 |
| queries | 20 | 10 |
| production threshold | 0.45 | 0.35 |
| inference | single pass on a 640×640 frame | 3×3 tiles, 256 px, 64 overlap, origins [0,192,384], + NMS 0.45 |
| median GT object | 18.9 px side | **7.6 px side** |

## 4–5. Evaluation data and leakage

Full detail in `dataset_audit.md` / `leakage_audit.json`.

**Both training datasets are source-clip disjoint with zero exact duplicate images**
(racket 41/8/8 clips, shuttle 313/65/65). The raw Roboflow exports
(`dataset/Shuttle.v2i.coco`, `dataset/badminton.v1i.coco`) are **100% leaky** — every test
clip appears in train — and no metric is quoted from them.

Because the cleaned splits are clip-disjoint, **NATIVE_SPLIT_RESULT and
LEAKAGE_CONTROLLED_RESULT are the same measurement** here; they are not reported twice.

**A parser bug nearly inverted this verdict.** The first clip-id parser required ≥2-digit
frame numbers, so single-digit frames became singleton "clips", every split looked
disjoint, and leaky datasets were reported clean. Caught by a sanity check on recovered
clip ids, fixed, and pinned by `test_single_digit_frame_numbers_are_parsed`. A per-split
`clip_recovery.status` field now flags the failure mode automatically.

**Two biases carried forward, not buried:**

- **Racket test set is filtered to easy frames.** `train_racket.py` kept only frames where
  `#racket >= #person`. **Measured racket recall is an upper bound on production recall.**
- **Tile test set is enriched with positives.** neg/pos 0.35 versus 4.28 in production —
  12.2× fewer background tiles. Tile precision is optimistic by construction.

## 6. Racket accuracy

`rfdetr_data/racket_clean` test — 637 images, 1274 instances, 640×640, threshold 0.45,
IoU 0.5 unless stated.

| metric | value |
|---|---:|
| precision / recall / F1 | 0.8102 / 0.6130 / 0.6979 |
| AP50 / AP75 / AP50-95 | 0.5810 / — / 0.2413 |
| TP / FP / FN | 781 / 183 / 493 |
| FP per image / FN per image | 0.287 / 0.774 |
| matched vs unmatched score (median) | 0.719 vs 0.579 |
| valid split (consistency check) | P 0.793 / R 0.601 / F1 0.684 |

**IoU sensitivity — the central result:**

| IoU | precision | recall | F1 |
|---:|---:|---:|---:|
| 0.30 | **0.935** | 0.707 | 0.805 |
| 0.50 | 0.810 | 0.613 | 0.698 |
| 0.75 | 0.323 | 0.244 | 0.278 |

The detector reliably indicates *where a racket is*; it does not produce a tight box.

## 7. Racket error analysis

183 false positives, 493 false negatives, classified from measured signals.

| category | n | share |
|---|---:|---:|
| FALSE_POSITIVE_NEAR_TRUE_BOX | 168 | **91.8%** |
| FALSE_POSITIVE_PLAYER_BODY | 9 | 4.9% |
| FALSE_POSITIVE_BACKGROUND | 6 | 3.3% |
| FALSE_NEGATIVE_SMALL | 240 | **48.7%** |
| FALSE_NEGATIVE_OCCLUDED | 137 | 27.8% |
| FALSE_NEGATIVE_OTHER | 116 | 23.5% |

Zero occurrences: BRIGHT_OBJECT, DUPLICATE, TILE_BOUNDARY, OTHER (FP);
MOTION_BLUR, PARTIAL, LOW_LIGHT, TILE_BOUNDARY (FN).

Contact sheets in `racket/error_examples/`, sampled deterministically. Visual review of
`FALSE_POSITIVE_NEAR_TRUE_BOX` confirms the classification: every box sits on a player's
racket hand.

## 8. Shuttle tile-level results — DEBUG ONLY

`rfdetr_data/shuttle_tiled` test — 4430 tiles of 256×256, threshold 0.35.

| metric | value |
|---|---:|
| precision / recall / F1 | 0.7771 / 0.7302 / 0.7529 |
| AP50 / AP50-95 | 0.6206 / 0.1760 |
| TP / FP / FN | 2433 / 698 / 899 |

**This is not a production number** and must not be quoted as one — see §5.

## 9. Shuttle frame-level results — PRODUCTION PATH

`rfdetr_data/shuttle_merged` test — 1926 frames of 640×640, full 9-tile inference, box
restoration and NMS exactly as production runs them.

| metric | value |
|---|---:|
| precision / recall / F1 | **0.5834** / 0.7232 / 0.6458 |
| AP50 / AP50-95 | 0.5869 / 0.1680 |
| TP / FP / FN | 1340 / 957 / 513 |
| FP per frame | **0.497** (≈894/minute at 30 fps) |
| duplicates removed by NMS | **1508 of 3805 (39.6%)** |
| valid split (consistency) | P 0.621 / R 0.675 / F1 0.647 |

**Tile → frame: precision 0.777 → 0.583 (−19.4 pp) while recall barely moves
(0.730 → 0.723).** Exactly the predicted effect of 12.2× more background tiles.

### Error taxonomy (957 FP, 513 FN)

| category | n | share |
|---|---:|---:|
| FALSE_POSITIVE_TILE_BOUNDARY | 421 | 44.0% |
| FALSE_POSITIVE_NEAR_TRUE_BOX | 352 | 36.8% |
| FALSE_POSITIVE_BACKGROUND | 174 | 18.2% |
| FALSE_POSITIVE_DUPLICATE | 8 | 0.8% |
| FALSE_POSITIVE_BRIGHT_OBJECT | 2 | 0.2% |
| FALSE_NEGATIVE_SMALL | 270 | 52.6% |
| FALSE_NEGATIVE_TILE_BOUNDARY | 103 | 20.1% |
| FALSE_NEGATIVE_OTHER | 100 | 19.5% |
| FALSE_NEGATIVE_LOW_LIGHT | 24 | 4.7% |
| FALSE_NEGATIVE_PARTIAL | 13 | 2.5% |
| FALSE_NEGATIVE_MOTION_BLUR | 3 | 0.6% |

Zero: FP_PLAYER_BODY, FP_OTHER, FN_OCCLUDED.

**The tile-boundary counts need a control, and it changes the conclusion.** Seams cover a
large share of a 640 px frame, so a lot of *everything* is near one:

| | near-seam rate |
|---|---:|
| random 7 px box (chance) | 31.3% |
| **true positives** | **43.7%** |
| false positives | **62.0%** |
| false negatives | 41.5% |

- **False positives ARE elevated** — 62.0% vs a 43.7% true-positive baseline. Excess:
  **175 false positives, 18.3% of all FPs, genuinely attributable to tile seams** — not
  the raw 44%.
- **False negatives are NOT elevated** (41.5% ≈ 43.7%). The
  `FALSE_NEGATIVE_TILE_BOUNDARY` row is an artefact of rule ordering, not a seam effect,
  and is recorded as such in the JSON.

## 10. Shuttle detection temporal consistency

Consecutive annotated frame pairs from the same clip (frame numbers differing by 1), both
carrying ground truth. **No tracker is involved** — a miss is a detector dropout.

| | shuttle (887 pairs) | racket (237 pairs) |
|---|---:|---:|
| detected on both | 64.3% | 78.1% |
| dropout after detection | 13.0% | 8.0% |
| recovered after a miss | 13.4% | 6.3% |
| missed on both | 9.4% | 7.6% |
| **false-positive persistence** | **18.7%** | 31.7% |
| centre displacement (median / p95) | 29.0 / 400.9 px | 4.8 / 152.6 px |

**81% of shuttle false positives do not survive to the next frame.** The precision problem
is largely *flicker*, which a temporal filter could suppress without touching the
detector. This is the single most actionable measurement in the report.

## 11. Unseen video evaluation

Protocol in `unseen/evaluation_protocol.md`; verdicts in `unseen/manual_audit.json`.
Sampling is a seeded uniform stride (seed 7, 24 frames), independent of the detections, so
it cannot favour frames where the model did well — pinned by
`test_manual_audit_sampling_is_deterministic`. **No mAP is computed**: these clips have no
ground truth.

| clip | class | reviewed | TP | FP | UNCERTAIN | precision (decided) | det/frame |
|---|---|---:|---:|---:|---:|---:|---:|
| Pixel 6 night — **UNSEEN** | racket | 13 | 9 | 2 | 2 | **0.818** | 0.542 |
| Pixel 6 night — **UNSEEN** | shuttle | 1 | 0 | 1 | 0 | **0.0** | **0.042** |
| Edwin Joy — CROSS_SOURCE control | shuttle | 13 | 8 | 1 | 4 | 0.889 | 0.542 |

**Racket generalises.** 0.818 unseen versus 0.810 in-domain.

**Shuttle does not.** A 13× drop in detection rate (0.042 vs 0.542 per frame) and its one
detection was a false positive on a bright wall region beside a floodlight.

**Recall is not claimed from these samples.** Establishing a false negative requires
knowing the shuttle was visible and undetected, which is frequently undecidable at 7 px —
especially at night. 4 of 13 in-domain shuttle verdicts are UNCERTAIN, and that share is
reported rather than resolved by guessing.

**Conditions with no data — no coverage is claimed:** daylight outdoor, alternative camera
angles, other broadcast styles, and singles-versus-doubles as a controlled comparison.

## 12. Threshold analysis

Sweeps 0.05–0.90. Inference ran once at a 0.01 floor; each threshold filters then applies
NMS — the order production uses — so the sweep and the headline number cannot disagree.

**Selection protocol:** best-F1 threshold chosen on the **validation** split, then
evaluated **once** on the held-out test split. Production config unchanged.

| model | selected on valid | test @ selected | test @ production | ΔF1 |
|---|---:|---|---|---:|
| racket | 0.40 (valid F1 0.684) | P 0.771 / R 0.638 / F1 **0.6985** | P 0.810 / R 0.613 / F1 0.6979 | **+0.0006** |
| shuttle | 0.55 (valid F1 0.679) | P 0.728 / R 0.677 / F1 **0.7015** | P 0.583 / R 0.723 / F1 0.6458 | **+0.0557** |

- **The racket threshold 0.45 is validated as effectively optimal** (+0.0006 available).
- **The shuttle threshold 0.35 is measurably too low.** 0.55 raises precision 0.583 → 0.728
  and **halves false positives (0.497 → 0.243 per frame)** for 4.6 pp of recall. This is an
  unbiased estimate. **It is reported as evidence; the config was not changed.**
- The shuttle model emits almost no scores above ~0.7 — F1 is 0.0 at threshold 0.75.

## 13. Latency attribution

120 frames at 720p, 16 warm-up frames discarded, CUDA-synchronised per stage.

| stage | mean ms | median | p95 | FPS equiv |
|---|---:|---:|---:|---:|
| **racket** preprocess (shared 640 resize) | 0.963 | 0.861 | 1.302 | — |
| **racket** GPU inference | 47.223 | 46.308 | 51.545 | 21.18 |
| **racket** postprocess | 0.006 | 0.006 | 0.008 | — |
| **racket TOTAL** | **48.192** | 47.485 | 52.509 | **20.75** |
| **shuttle** preprocess (shared) | 0.963 | 0.861 | 1.302 | — |
| **shuttle** tile generation | 0.103 | 0.097 | 0.148 | — |
| **shuttle** GPU inference | **208.441** | 208.718 | 213.373 | 4.80 |
| **shuttle** box restoration | 0.007 | 0.006 | 0.010 | — |
| **shuttle** NMS | 0.013 | 0.002 | 0.049 | — |
| **shuttle TOTAL** | **209.528** | 209.705 | 214.666 | **4.77** |

Peak VRAM, both detectors resident: **1284.8 MB**.

**GPU inference is 99.5% of the shuttle's cost.** Tiling + restoration + NMS = 0.123 ms
(0.06%). Racket here is batch-1; the unified pipeline batches 8 and measures 32.7 ms/frame.

**Any shuttle optimisation must reduce the number or size of forward passes. Optimising
the tiling, restoration or NMS code cannot recover measurable time.**

## 14. Accuracy vs compute

The shuttle costs **4.3× the racket detector** and delivers *lower* precision (0.583 vs
0.810). Conceptual options — none implemented, none measured, no improvement claimed:

| option | expected compute effect | accuracy risk | complexity | retrain? |
|---|---|---|---|---|
| **A. Court-aware ROI before tiling** | tiles only where the court is; could cut 9→4–6 passes | shuttle above/behind the court lost; court is valid on only 6–100% of frames by content, so the fallback must be all-9 | medium | no |
| **B. Dynamic search region from the previous detection** | large when locked on; 9 passes on re-acquisition | 13.0% dropout rate means re-acquisition is frequent; risks compounding misses | medium | no |
| **C. Detect every N frames + future tracker** | linear saving (N=2 → ~50%) | shuttle moves a median 29 px and p95 401 px between frames — interpolation is unsafe at p95 | medium (needs the tracker first) | no |
| **D. Smaller shuttle backbone** | potentially large | unknown; current AP50-95 is already 0.168 | high | **yes** |
| **E. Adaptive tile count** | data-dependent | needs a reliable "where to look" signal, which is the problem itself | medium | no |
| **F. Coarse-to-fine two-stage** | large if stage 1 is cheap | stage 1 must not miss a 7 px object — the original reason for tiling | high | likely |

**Not on this list but supported by the measurements:** raising the threshold to 0.55
(§12) halves false positives at zero compute cost, and temporal filtering (§10) could
suppress ~81% of the remainder. Both are cheaper than any architectural change and neither
requires retraining.

## 15. Production decision matrix

### Racket

| metric | measured | evidence | requirement | verdict |
|---|---|---|---|---|
| precision @0.45 | 0.810 | racket/metrics.json | ≥0.80 (PROVISIONAL) | **PASS** |
| recall @0.45 | 0.613 | racket/metrics.json | ≥0.70 (PROVISIONAL) | **FAIL** |
| localisation AP50-95 | 0.241 | COCO eval | ≥0.35 (PROVISIONAL) | **FAIL** |
| detection @IoU 0.3 | P 0.935 / R 0.707 | IoU sweep | — | strong |
| FP per frame | 0.287 | racket/metrics.json | ≤0.50 (PROVISIONAL) | **PASS** |
| unseen generalisation | 0.818 precision | manual_audit.json | no regression vs in-domain | **PASS** |
| temporal consistency | 78.1% persistence | temporal_consistency.json | — | acceptable |
| latency | 48.2 ms (32.7 batched) | racket_latency.json | ≤60 ms | **PASS** |
| VRAM | shared 1284.8 MB | racket_latency.json | ≤4 GB | **PASS** |
| data leakage | none | leakage_audit.json | clip-disjoint | **PASS** |
| ground-truth quality | biased toward easy frames | train_racket.py | — | **known bias** |

### Shuttle

| metric | measured | evidence | requirement | verdict |
|---|---|---|---|---|
| precision @0.35 frame level | **0.583** | frame_level_metrics.json | ≥0.75 (PROVISIONAL) | **FAIL** |
| recall @0.35 | 0.723 | frame_level_metrics.json | ≥0.70 (PROVISIONAL) | **PASS** |
| AP50 / AP50-95 | 0.587 / 0.168 | COCO eval | ≥0.60 / ≥0.30 | **FAIL** |
| FP per minute @30 fps | **894** | 0.497/frame | ≤300 (PROVISIONAL) | **FAIL** |
| unseen generalisation | 0.042 det/frame, 0/1 TP | manual_audit.json | within 2× of in-domain rate | **FAIL** |
| temporal consistency | 64.3% persistence, 13.0% dropout | temporal_consistency.json | — | weak |
| FP persistence | 18.7% | temporal_consistency.json | — | **favourable** |
| latency | **209.5 ms** | shuttle_latency.json | ≤60 ms | **FAIL** |
| VRAM | shared 1284.8 MB | shuttle_latency.json | ≤4 GB | **PASS** |
| data leakage | none | leakage_audit.json | clip-disjoint | **PASS** |
| frame-level GT | reconstructed and used | shuttle_merged test | must exist | **PASS** |

All requirements are marked **PROVISIONAL**: no downstream event-detection component
exists yet to derive them from. They are stated so the matrix is falsifiable, not
presented as validated targets.

## 16. Production status

### RACKET: **CONDITIONALLY_READY**

Conditions: downstream may rely on *racket presence and approximate position* (P 0.935 /
R 0.707 at IoU 0.3, and 0.818 precision on unseen footage), but **must not** rely on
precise racket geometry (AP50-95 0.241, P 0.323 at IoU 0.75), and must tolerate ~39%
of visible rackets being missed — a figure that is itself an upper bound because the test
set was filtered to easy frames.

### SHUTTLE: **NEEDS_IMPROVEMENT**

Frame-level precision 0.583 with ~894 false positives per minute, AP50-95 0.168, a 13×
collapse on unseen footage, and 209.5 ms/frame — 4.3× the racket detector's cost for lower
precision. It is not ready to feed event detection as configured.

## 17. Dominant failure modes

**Racket** — (1) imprecise localisation: 92% of FPs are boxes on real rackets, and
precision falls from 0.935 to 0.323 as IoU tightens from 0.3 to 0.75; (2) small rackets
(48.7% of FNs); (3) occluded rackets (27.8%).

**Shuttle** — (1) background false positives at production tile density, precision 0.583
with 0.497 FP/frame; (2) tile seams, 175 excess FPs (18.3%) above the true-positive
baseline; (3) small objects, 52.6% of FNs, median GT 7.6 px; (4) domain shift — near-total
failure on unseen night footage; (5) flicker: 13.0% single-frame dropout and only 18.7% FP
persistence.

## 18. Known limitations

- **Racket recall is an upper bound** — the test set was filtered to frames where
  `#racket >= #person`.
- **Tile-level shuttle metrics are not production metrics** and are labelled as such.
- **Unseen evaluation is one clip per model** with no ground truth; only precision-side
  verdicts, and 4 of 13 in-domain shuttle verdicts were UNCERTAIN.
- **No recall measured on unseen footage** — undecidable at 7 px by eye.
- **No daylight-outdoor, alternate-angle, or singles/doubles controlled comparison.**
- Production requirements are PROVISIONAL pending a downstream consumer.
- Racket latency (48.2 ms) is batch-1; the pipeline batches 8 and measures 32.7 ms.

## 19. Recommended next action

**Decision logic → CASE D and CASE B combined: freeze the racket; do not optimise the
shuttle's existing approach yet.**

Optimising a 209.5 ms detector whose frame-level precision is 0.583 and which fails on
unseen footage would make a weak component faster, not better. Two zero-compute levers are
already measured and unexploited: threshold 0.55 halves false positives (+0.056 F1,
unbiased), and 81% of remaining FPs do not survive one frame.

**Single next engineering task: raise the shuttle threshold to the validation-selected
0.55 in the production config and re-measure the unified pipeline end to end.** It is one
config value, the evidence for it is unbiased (selected on valid, confirmed once on test),
it halves the false-positive rate that most threatens downstream event detection, and it
must be verified in situ before any architectural work — which the latency attribution
shows can only come from reducing forward passes, not from optimising code.

---

```
1. RACKET STATUS:   CONDITIONALLY_READY
2. SHUTTLE STATUS:  NEEDS_IMPROVEMENT

3. PRIMARY EVIDENCE
   Racket  (637 frames, clip-disjoint test): P 0.810 R 0.613 F1 0.698, AP50 0.581,
           AP50-95 0.241, 0.287 FP/frame. IoU 0.3: P 0.935 R 0.707. IoU 0.75: P 0.323.
           92% of FPs are boxes on real rackets. Unseen clip precision 0.818 (9TP/2FP).
           48.2 ms/frame.
   Shuttle (1926 frames, production 9-tile path): P 0.583 R 0.723 F1 0.646, AP50 0.587,
           AP50-95 0.168, 0.497 FP/frame = ~894/min. Tile-level P 0.777 is inflated by
           12.2x fewer background tiles. NMS removes 39.6% of raw boxes. 175 excess FPs
           (18.3%) attributable to tile seams above the TP baseline. Unseen night clip:
           0.042 det/frame vs 0.542 in-domain, its 1 detection a false positive.
           209.5 ms/frame, of which 208.4 ms (99.5%) is GPU inference.

4. DATA VALIDITY
   YES - leakage-free evaluation achieved. Both training datasets are source-clip
   disjoint with 0 exact duplicates (racket 41/8/8 clips, shuttle 313/65/65), so the
   native split IS the leakage-controlled split. The raw Roboflow exports are 100% leaky
   and no metric is quoted from them. A clip-id parser bug that would have produced a
   false NO_LEAKAGE verdict was found, fixed and pinned by test. Two biases are carried
   forward explicitly: the racket test set was filtered to easy frames (recall is an
   upper bound), and the tile test set is positive-enriched (tile precision optimistic).

5. MAIN BOTTLENECK
   Racket  - localisation quality, not detection (AP50-95 0.241; P 0.935@IoU0.3 vs
             0.323@IoU0.75) and recall 0.613 on an already-easy test set.
   Shuttle - false positives and generalisation first, latency second. 0.583 precision
             and near-total failure on unseen footage are what block downstream use;
             209.5 ms is what blocks throughput.

6. NEXT RECOMMENDED STEP
   Raise the shuttle confidence threshold from 0.35 to the validation-selected 0.55 in
   config/unified_pipeline.yaml and re-measure the unified pipeline end to end. Unbiased
   estimate: precision 0.583 -> 0.728, false positives 0.497 -> 0.243 per frame, F1
   0.646 -> 0.702, for 4.6 pp of recall, at zero compute cost.
```
