# Court geometry evaluation

For engineers and the project owner. Date: 2026-11-12.

**Result labels:**

- court geometry: **SYNTHETIC_ONLY**;
- real-venue accuracy: **NOT_EVALUATED_NO_ELIGIBLE_DATA**.

The court model is **REPLACEMENT_REQUIRED** for commercial use (trained partly on broadcast frames)
and is not represented as commercially usable. It ran in development mode for technical
measurement only.

## 1. What the court stage does

| Element | Detail |
| --- | --- |
| Model | ResNet-18 + FPN heatmaps predict 24 regulation keypoints (`player_tracking/court_mapper.py`) |
| Keypoints used | those with confidence above 0.15 |
| Fit | an image→court homography, fitted with RANSAC (0.25 m) |
| Validity | the frame is valid when the median residual over the keypoints is within `max_fit_residual_m` = 0.5 m |
| Coordinates | court metres, origin at the far-left doubles corner, x across (0–6.10), y toward the camera (0–13.40). Both singles and doubles lines are in the 24-point template; the doubles outer rectangle is the court frame |

## 2. The validation/publication invariant (code, generated keypoints)

**Setup:**

- 840 keypoint sets with known truth: 0.5–3 px noise, 0–12 of 24 points shifted by 20 or 80 px.
- They were fed through the real `infer_batch`; only the network's heatmap decode was replaced.
- The error is that of the **published** homography over a grid on the court, on frames marked
  valid.

| Metric | Before D1 fix | After D1 fix |
| --- | --- | --- |
| Frames marked valid | 833 of 840 | 833 of 840 |
| Valid frames whose published court is off by more than 0.5 m | **3** | **0** |
| Worst published error on a valid frame | **0.891 m** | 0.408 m |
| Mean error on clean inputs (noise ≤ 1.5 px, ≤ 4 outliers) | 0.0134 m | 0.0130 m |

**Records:**

- before: `court_geometry_invariant-20261112T035338Z-1c9cf5`;
- after: `court_geometry_invariant-20261112T052652Z-3cb57a`.

**Root cause:** validity came from one fit, while a second, independent court→image RANSAC fit
(3 px) was published, and nothing checked it.

**Fix:** the validated fit is the one published (D1, `DEFECT_REMEDIATION_REPORT.md`).

**Answers to the brief's questions:**

- *Is the correct homography validated and published?* Yes, now.
- *Are the RANSAC and final outputs consistent?* Yes, by construction.
- *Is the reported `fit_residual_m` the published homography's own residual?* Yes. Regression test
  02 pins it.

## 3. The model on rendered courts

**Rendering:** courts drawn with regulation line widths and a known camera. They have flat colours
and no players or crowd.

**Records:**

- before: `court_keypoints-20261112T035409Z-b67ff2`;
- after: `court_keypoints-20261112T052723Z-18962b`.

| Condition | Frames | Valid | Median keypoint error | Median reprojection error at true keypoints (after / before) | Prediction jitter |
| --- | --- | --- | --- | --- | --- |
| static 720p | 60 | 100% | 1.88 px | 0.042 m / 0.038 m | 0.12 px |
| static 1080p | 60 | 100% | 2.69 px | 0.042 m / 0.040 m | 0.23 px |
| panning + tilting camera (720p) | 60 | 100% | 1.96 px | 0.043 m / 0.037 m | 0.87 px beyond the true camera motion |
| heavy noise, blur, JPEG 40 | 30 | 100% | 1.92 px | 0.047 m / 0.040 m | 0.38 px |
| **near half of the court hidden** | 30 | **100%** | 11.8 px | **0.243 m / 0.422 m** | 5.5 px |
| **no court lines at all** | 30 | **0%** | — | — | — |

**Findings:**

1. **Missing court lines fail safe.** A floor with no lines is never valid.
2. **A partly hidden court is still marked valid.** With half the court hidden, every frame passed
   validation. Positions on the hidden half carry 0.24 m (after the fix) to 0.42 m (before) of
   error at the true keypoints. That is within the 0.5 m bound, but large exactly where the
   near-court players stand.
   - The bound applies to the confident keypoints, not to the court area the homography is used
     on (open item O5).
   - A coverage requirement (keypoints from both halves) would have to be validated on real venues.
3. **The fix trades some error on clean renders for consistency.** Error on clean renders rose by
   2–6 mm. The validated estimator is fitted with a metre-space threshold, the earlier one with a
   pixel threshold. On the synthetic keypoint comparison the two were equal on average (0.0130
   versus 0.0134 m), and the change removes the inconsistency.
4. **Jitter is sub-pixel on a static camera.** On a moving camera, frame-to-frame error is about
   0.9 px.
5. **Timing:** about 19 ms per frame for one court inference plus the fit. The pipeline measured
   14.4 ms for court inference and 7 ms for court preprocessing in the performance runs.

## 4. Not evaluated

| Item | Why |
| --- | --- |
| Accuracy against manually annotated court corners on real venues | no cleared annotated frames. The court training set (`shuttle-a3n01`) includes a BWF broadcast and was not opened |
| Invalid-homography rate on real footage, court-line alignment under real occlusion (players on lines), real calibration stability | the same reason |

**Data requirement:** at least 300 annotated frames from at least 10 venues.
