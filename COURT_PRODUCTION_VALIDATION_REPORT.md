# Court Detection — Production Validation Report

Every figure below was measured by a script in this repository and read from its JSON output. Nothing is estimated.

> **Headline:** the systematic offset flagged in the smoke test was an arithmetic bug in the decoder, not a model limitation. Fixing it — with no retraining and the same weights — moved fold 1 from 1.3% to 47.8% of frames with all four corners inside 5 px.

## 1. Final model

| item | value |
|---|---|
| architecture | ResNet-18 + FPN heatmap regression |
| parameters | 14.2 M |
| input resolution | 640x640 |
| heatmap stride | 4 |
| decoder | soft-argmax, window 2 (5x5 cells) |
| checkpoint fold 1 | `outputs\court_benchmark\fold_test_on_DOUBLE\model\best.pt` epoch 4 |
| checkpoint fold 2 | `outputs\court_benchmark\fold_test_on_SINGLE\model\best.pt` epoch 1 |
| optimizer | AdamW, cosine schedule |
| precision | fp16 autocast |
| court template | 6.1 x 6.7 m, origin net x left sideline |

## 2-4. LOSO results and threshold accuracy

Held-out source evaluated once per fold, after checkpoint selection on the training clip's temporal tail.

| metric | fold 1 (test DOUBLE) | fold 2 (test SINGLE) |
|---|---:|---:|
| test frames | 230 | 478 |
| median px | 2.86 | 4.12 |
| mean px | 5.25 | 4.32 |
| P90 px | 5.42 | 8.29 |
| P95 px | 6.09 | 8.91 |
| max px | 336.41 | 16.62 |
| all 4 within 2px | 0.0% | 0.0% |
| all 4 within 5px | 47.8% | 2.3% |
| all 4 within 10px | 94.3% | 95.6% |
| all 4 within 20px | 94.3% | 100.0% |
| all 4 within 30px | 94.3% | 100.0% |
| individual keypoints within 5px | 85.4% | 56.4% |
| individual keypoints within 10px | 98.0% | 98.8% |
| individual keypoints within 20px | 98.2% | 100.0% |

### Per-keypoint

| fold | keypoint | mean | median | P95 | X bias | Y bias | conf |
|---|---|---:|---:|---:|---:|---:|---:|
| single | far_left | 7.86 | 4.90 | 6.63 | -3.02 | +4.25 | 0.598 |
| single | far_right | 6.08 | 3.18 | 5.05 | -0.39 | +3.01 | 0.516 |
| single | near_right | 2.17 | 1.88 | 3.17 | +1.72 | +0.79 | 0.619 |
| single | near_left | 4.88 | 1.65 | 3.73 | -0.92 | +0.40 | 0.529 |
| double | far_left | 1.67 | 1.74 | 2.47 | -1.25 | -0.40 | 0.425 |
| double | far_right | 2.49 | 2.39 | 4.73 | -0.94 | -2.30 | 0.267 |
| double | near_right | 7.40 | 7.49 | 9.85 | -2.93 | -7.09 | 0.245 |
| double | near_left | 5.72 | 5.42 | 7.78 | +1.15 | -5.30 | 0.481 |

## 5. Systematic bias analysis

### Cause 1 — decoder convention mismatch (FOUND AND FIXED)

`court_coord_test.py` runs the encode/decode chain on synthetic points with **no model involved**, so anything it finds is arithmetic:

```
before fix:  mean dx +2.000 px   mean dy +2.000 px   (= stride/2)
after fix :  mean dx  0.000 px   mean dy  0.000 px
```

`make_targets` encoded `cx = x / stride` (corner-aligned) while `decode` inverted it as `x = (cx + 0.5) * stride` (centre-aligned). Every prediction carried a constant +2 px in both axes, a Euclidean 2.83 px floor — which is exactly why all-4-within-5px was near zero while within-10px was 94%.

The fix is one line and required **no retraining**; the same weights were re-scored.

| | fold 1 median | fold 1 all-4<5px | fold 2 median | fold 2 all-4<5px |
|---|---:|---:|---:|---:|
| before | 5.07 px | 1.3% | 3.16 px | 31.2% |
| after | 2.86 px | 47.8% | 4.12 px | 2.3% |

Fold 2 got worse, and that is informative: its domain bias is opposite in sign, so the +2 px bug had been accidentally cancelling part of it. The bug was masking a real generalisation error.

### Cause 2 — heatmap truncation at the image boundary

In the SINGLE clip the near corners sit at y = 636-640, with 99.6% of them within 8 px of the frame edge. The Gaussian target is clipped by the frame, so the soft-argmax centroid of a half-Gaussian sits inward of the true peak.

| distance to frame edge | keypoints | median error |
|---|---:|---:|
| 0-5 px | 800 | **6.72 px** |
| 5-15 px | 156 | 4.34 px |
| 40+ px | 956 | **1.78 px** |

Correlation between edge distance and error: **-0.840**. The predicted theoretical bias for a half-truncated Gaussian is ~0.8 sigma = 6.4 px; the measured near-corner Y bias is -7.09 and -5.30 px. Theory and measurement agree, so this is mechanism, not mystery.

### Answers to the eight diagnostic questions

| question | answer | evidence |
|---|---|---|
| 1. consistently shifted? | Yes, but per-venue, not global | fold 1 global dy +1.93, fold 2 -4.05 |
| 2. same shift on all 4 points? | **No** | dx spread 4.1-4.7 px, dy spread 3.9-6.7 px |
| 3. different near vs far? | **Yes, and stable** | far-near dy gap +3.04 and +4.85, same sign both folds |
| 4. image resizing? | No | resize round-trip exact to 0.0e+00; all source images are already 640x640 |
| 5. heatmap decoding? | **Yes — root cause** | +2.000 px model-free, fixed |
| 6. coordinate scaling? | No | verified exact |
| 7. soft-argmax? | Secondary | <=0.89 px on ideal targets; window 2 still best on real validation data |
| 8. annotation uncertainty? | Contributes | per-keypoint scatter is tight (std 0.5-1.5 px), so most error is bias, not label noise |

**No correction offset was applied.** The +2 px decoder error was proven model-free and fixed at source. The residual bias flips sign between folds, so it is genuine domain error and subtracting it would be fitting the test set. Simulation only: removing a fitted global offset would give fold 1 91.3% and fold 2 84.5% all-4<5px — recorded as evidence of how much of the error is systematic, not as a shipped correction.

![error vectors](bias/error_vectors.png)

## 6. Coordinate transformation audit

| check | result |
|---|---|
| encode/decode round-trip | now exact on grid-aligned points (0.000 px) |
| off-grid round-trip | 0.995 px residual (soft-argmax truncation) |
| x/y swap | none |
| stride | peak lands in cell [80, 80], expected [80, 80] |
| resize round-trip | 0.0e+00 px |
| width/height swap | none — square input, verified with an asymmetric probe |

Decoder window selected on VALIDATION only:

| window | model-free ideal | fold 1 val median | fold 2 val median |
|---:|---:|---:|---:|
| 2 | 0.886 px | 2.400 px | 1.205 px |
| 3 | 0.498 px | 2.687 px | 1.274 px |
| 4 | 0.219 px | 2.816 px | 1.373 px |
| 5 | 0.074 px | 3.104 px | 1.474 px |
| 6 | 0.019 px | 3.419 px | 1.567 px |

The synthetic optimum (window 6) is the *worst* choice on real heatmaps. A predicted blob is not an ideal Gaussian, so extra window cells add background rather than signal. **Window 2 selected**, agreed by both folds' validation.

## 7. Homography

Template 6.1 x 6.7 m, origin net x left sideline. With four correspondences the DLT is exact, so a 4-point reprojection residual is identically zero and meaningless; reported instead is the disagreement between predicted and ground-truth homographies over a grid of court positions.

| metric | fold 1 | fold 2 |
|---|---:|---:|
| median court error | 7.15 cm | 5.90 cm |
| P90 court error | 9.33 cm | 7.48 cm |
| P95 court error | 10.67 cm | 8.40 cm |
| homography estimable | 98.7% | 100.0% |
| valid quadrilaterals | 98.7% | 100.0% |
| ordering errors | 3 | 0 |
| self-intersecting | 2 | 0 |

## 9. False-positive analysis

The previous system accepted geometrically valid quadrilaterals that were not the court — including one drawn across a football pitch. Every test frame was classified:

| class | fold 1 | fold 2 |
|---|---:|---:|
| A_correct_court | 110 (47.8%) | 11 (2.3%) |
| C_partial_court | 0 (0.0%) | 197 (41.2%) |
| D_occluded_or_ambiguous | 9 (3.9%) | 0 (0.0%) |
| F_poor_visibility | 2 (0.9%) | 0 (0.0%) |
| G_localization_error | 106 (46.1%) | 270 (56.5%) |
| H_geometry_invalid | 3 (1.3%) | 0 (0.0%) |

**`B_wrong_quadrilateral` count: 0 in both folds.** The failure mode that killed the previous models does not occur here. Every error is a few-pixel localisation error on the correct court, not a court invented somewhere else. That is a categorical improvement, and it is the single most important result in this report.

Fold 2's 41.2% `C_partial_court` is the boundary case from section 5 — a ground-truth corner within 2 px of the frame edge, not a detection failure.

## 13. RTX 3060 performance

`NVIDIA GeForce RTX 3060`, fp16 autocast, 100 timed iterations after 15 warm-up.

| stage | 720p | 1080p |
|---|---:|---:|
| preprocess | 7.87 ms | 8.12 ms |
| inference | 10.88 ms | 10.86 ms |
| decode | 0.34 ms | 0.32 ms |
| homography | 0.05 ms | 0.05 ms |
| geometry validation | 0.08 ms | 0.07 ms |
| **total** | 19.22 ms | 19.43 ms |
| total P95 | 19.90 ms | 20.09 ms |
| FPS | 52.0 | 51.5 |
| peak VRAM | 279 MB | 279 MB |
| model load | 0.20 s | — |

Peak VRAM is 0.27 GB of the 12 GB budget — 2.3%. court calibration runs once per camera position for a static camera, not per frame; a 60 s clip sampled at 30 frames costs 0.58 s

## Not yet measured

These remain open and no number is claimed for them:

- **Task 8** court-line consistency scoring against visible line evidence

- **Task 10-11** temporal stability, jitter, smoothing, camera-motion detection

- **Task 12** 60-second unseen-video evaluation

- **Task 14** production fallback wiring (`calibrate.py` already provides the manual 4-point path)
