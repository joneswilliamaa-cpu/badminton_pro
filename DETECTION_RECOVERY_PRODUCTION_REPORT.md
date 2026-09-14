# Person Detection Recovery — Production Report

Every figure was measured by a script in this repository and read from its JSON output.
Baseline and recovered pipelines were run on **identical decoded frames** in the same
process, and the raw-detector baseline was captured *inside* each pass so no separate
decode could misalign it. Both facts are asserted in `metrics/comparison.json`
(`identical_frames: true`, `baseline_A_identical_across_passes: true`).

> **Headline:** the previously-reported 90.1% was partly illusory. 17.3% of reported
> player rows were Kalman predictions carrying a stale confidence value, indistinguishable
> from detections. After adding provenance and gated recovery, all-4 frames backed by
> **real detector evidence** rose from **85.4% → 87.2%** while predicted-only rows fell
> 904 → 860 — the system reports *fewer* four-player frames and *more* true ones.

---

## 1. Baseline problem

Two problems, only one of which was known.

**Known:** the detector supplies all four players in 70.0% of court-valid frames.

**Found during this task:** the perception schema could not distinguish evidence from
inference. A LOST track's Kalman box was emitted with the `confidence` field left at the
last real detection's value:

| | count | share |
|---|---:|---:|
| reported player rows | 5240 | |
| rows with `frames_since_seen > 0` (no detector evidence) | **904** | **17.3%** |
| all-4 frames relying on ≥1 predicted box | 37 / 712 | 5.2% |

So the honest detector-evidenced baseline was **85.4%**, not 90.1%. Fixing this is
Step 10, and it changes what every later number means.

## 2. Detector miss attribution (Step 1)

`analysis/miss_analysis.json` — 1029 misses, categorised by measurable rules, first match
wins. Structural causes are tested before appearance causes, because a missing player
during a close-up is not a "small player" problem even though the measurement would say so.

| category | count | share |
|---|---:|---:|
| COURT_INVALID | 400 | 38.9% |
| EDGE_OF_FRAME | 307 | 29.8% |
| CAMERA_CUT | 126 | 12.2% |
| **LOW_CONFIDENCE** | **121** | **11.8%** |
| **DETECTION_THRESHOLD** | **54** | **5.2%** |
| UNKNOWN / MOTION_BLUR / PARTIAL_OCCLUSION | 21 | 2.1% |

**Only 175 misses (17.0%) have actual detector evidence near the prediction.** The other
83% are structural — there is no box to recover, and any system that "fixed" them would
be inventing players. This hard-bounds the achievable gain and is the single most
important number for setting expectations.

## 3. Confidence analysis (Step 2)

`analysis/confidence_analysis.json`. A sub-threshold detection is treated as a real
player when it overlaps a confirmed player track (IoU ≥ 0.15) — the only ground truth
available without hand labelling, and honest because those tracks were established from
high-confidence evidence on earlier frames.

| threshold | candidates | player-matched | non-player | precision | recall |
|---:|---:|---:|---:|---:|---:|
| 0.10 | 1307 | 504 | 803 | 0.386 | 1.000 |
| 0.25 | 515 | 251 | 264 | 0.487 | 0.498 |
| 0.40 | 297 | 167 | 130 | 0.562 | 0.331 |
| 0.50 | 170 | 108 | 62 | 0.635 | 0.214 |

**Confidence alone cannot separate players from non-players.** Raising the threshold buys
precision slowly (0.386 → 0.635) and destroys recall fast (1.00 → 0.21). This is the
measured justification for *not* lowering the global threshold and instead gating on
context — the band is opened wide and the gates do the discrimination.

A separate probe found the detector's own floor was hiding candidates: re-running at
0.03 exposed **538 extra detections in 240 frames (+55%)** that the pipeline had never
seen. 31% of accepted recoveries come from below the old 0.10 floor.

## 4. Recovery architecture (Steps 3–4)

```
Stage A  high-confidence detections            -> normal association
Stage B  confirmed track missing this frame    -> Kalman prediction + court + velocity
Stage C  low-confidence candidates             -> Hungarian PROPOSES a pairing
Stage D  seven gates                           -> gate DISPOSES; accept or stay predicted
```

Hungarian proposes, the gate disposes. A proposal failing any gate is discarded and the
track remains `predicted` — an honestly-labelled absence rather than a weakly-justified
detection. Recovery may only ever *extend* an existing confirmed player track; it can
never create one.

## 5. Association and gating rules (Step 8)

All configurable in `configs/tracking.yaml`, all annotated with rationale.

| gate | value | why |
|---|---|---|
| confidence band | 0.03 – 0.60 | above 0.60 stage 1 already took it |
| IoU with prediction | ≥ 0.15 | context, not confidence, is the discriminator |
| centre distance | ≤ 1.20 × predicted height | scale-relative: a far player is half the pixels at the same real displacement |
| height ratio | 0.62 – 1.60 | same human across a few frames |
| aspect change | ≤ 1.80× | rejects box collapse onto a limb |
| court distance | ≤ 2.5 m *when valid* | auto-disabled when homography fails |
| staleness | ≤ 12 frames | prediction has drifted too far to claim identity |
| track eligibility | confirmed players only | the false-promotion guard |

`recovery_confidence` is the geometric mean of the passing terms and is reported
**separately from `detector_confidence`**, because "how strongly does context support
this claim" and "how sure was the detector" are different quantities.

Measured gate behaviour on video 1 — 322 accepted, 279 rejected:

| vetoing gate | count | share |
|---|---:|---:|
| track_eligibility | 195 | 69.9% |
| shot_boundary | 47 | 16.8% |
| geometry | 24 | 8.6% |
| court_distance | 5 | 1.8% |
| staleness | 4 | 1.4% |
| iou | 4 | 1.4% |

## 6. Shot-boundary handling (Step 7)

No shot segmentation existed, so it was built and **calibrated on the actual clip**, not
assumed. Bhattacharyya distance on 8×8×8 BGR histograms of a 160×90 downscale — chosen
over SSIM because it costs 1.06 ms/frame vs ~8 ms and a full camera change saturates the
cheap signal anyway.

The distribution is bimodal: 1775 of 1800 frames below 0.15, 7 above 0.45. **Visual
inspection of every candidate** found something a single threshold misses:

- All 7 above 0.45 are genuine hard cuts (court wide shot ↔ player close-up).
- The entire 0.15–0.45 band is **HSBC graphic-wipe dissolves**, arriving as *runs* of 4
  consecutive elevated frames (498–501, 720–723, 1183–1186, 1320–1323).

Hard cuts spike once; dissolves stay elevated. A second rule was added for runs ≥3 above
0.20. Final: **7 hard cuts + 4 dissolves = 11 boundaries.** A missed dissolve is not
cosmetic — it lets recovery run across a genuine change of shot, and 47 recovery
proposals were correctly vetoed at boundaries.

## 7. Court-aware recovery (Step 6)

The court gate is **disabled, not failed**, when the homography is unavailable — court
absence must never block recovery. Court validity differed sharply between the two test
videos (43.9% vs 99.0%), and the gate behaved correctly in both. On video 1, court
distance vetoed only 5 proposals; the gate is a safety net, not the main filter.

## 8. False-positive protection (Step 9)

| check | result |
|---|---|
| recoveries applied to a track that was never a player | **0** |
| non-player tracks, video 1 | 14 → **13** (no increase) |
| non-player tracks, video 2 | 0 → **0** |
| `track_eligibility` vetoes | 195 (69.9% of all rejections) |

The dominant rejection reason *is* the false-promotion guard. Umpire, service judge,
coaches and courtside staff were never promoted, and a low-confidence box near a
predicted player position was never sufficient on its own.

## 9. Before vs after (Step 11)

### Video 1 — KFF Singapore Open 2026 doubles (unseen by BOTH models)
1920×1080, 30 fps, 60 s from t=180 s, 1800 frames, 790 court-valid.

| metric | A raw detector | B tracking | NEW recovery |
|---|---:|---:|---:|
| all-4 rate (any provenance) | 0.700 | 0.901 | 0.873 |
| **all-4 rate (detector-evidenced)** | 0.700 | 0.854 | **0.872** |
| mean players | 3.530 | 3.786 | 3.809 |
| predicted-only rows | — | 904 | **860** |
| recovered rows | — | 273 | **322** |
| possible ID switches | — | 2 | **0** |
| non-player tracks | — | 14 | 13 |

**Read the first two rows together.** Headline all-4 *drops* 0.901 → 0.873 because
Baseline B was counting Kalman predictions toward its four. NEW converts 44 of those
fabrications into 49 real detections, so evidenced all-4 *rises* 0.854 → 0.872. That is
the intended trade: report fewer four-player frames, and mean it.

### Video 2 — EDWIN JOY Kerala doubles (person detector unseen; court model TRAINED on it)
1280×720, 60 fps, 60 s from t=300 s, 3600 frames, 3565 court-valid, **0 shot cuts**.

| metric | A raw detector | B tracking | NEW recovery |
|---|---:|---:|---:|
| all-4 rate (any provenance) | 0.231 | 0.733 | 0.744 |
| **all-4 rate (detector-evidenced)** | 0.231 | 0.621 | **0.664** |
| predicted-only rows | — | 873 | **703** |
| recovered rows | — | 2646 | **2873** |
| possible ID switches | — | 3 | **7** ⚠ |
| non-player tracks | — | 0 | 0 |

Larger gain (+4.3 pp evidenced), **but ID switches regressed 3 → 7.** Not mixed with
video 1; reported independently as the spec requires.

## 10. Recovered miss analysis (Step 12)

Video 1, from `analysis/recovery_events.json`:

| | count |
|---|---:|
| **TOTAL recovery proposals** | 601 |
| recovered by low-confidence association (gated) | **322** |
| — of those, below the old 0.10 floor | 100 (31%) |
| NOT recovered — non-player / unconfirmed track | 195 |
| NOT recovered — hard cut or dissolve | 47 |
| NOT recovered — implausible geometry | 24 |
| NOT recovered — court distance | 5 |
| NOT recovered — stale prediction | 4 |
| NOT recovered — insufficient IoU | 4 |
| **predicted-only (no detector evidence, reported as such)** | **860** |

Accepted recoveries: detector confidence median 0.216 (min 0.031), recovery confidence
median 0.972, gap median 1 frame (max 10). Predicted-only rows are **counted separately
and never as recovered detections.**

## 11. Failure cases

1. **ID switch regression on video 2 (3 → 7).** These are heuristic flags, not confirmed
   switches; video 1's flags were manually verified but video 2's were **not**. Keeping
   more tracks alive with real evidence also promoted 2 extra player tracks (15 → 17),
   which is the likely mechanism. This is an open regression, not a solved problem.
2. **83% of misses are unrecoverable by construction** — court invalid, edge of frame, or
   camera cut. No amount of association work touches them.
3. **VRAM +260 MB** (1524 → 1784 MB) from the lower candidate floor producing more boxes.
4. **Video 1 headline all-4 decreased** (0.901 → 0.873). Correct behaviour, but it will
   look like a regression to anyone reading only the old metric.
5. **Two tracks flip player ↔ non-player mid-clip** on video 1, indicating the hysteresis
   band is not wide enough in every case.

## 12. Performance benchmark (Step 13)

RTX 3060 12 GB, FP16, CUDA-synchronised before each clock read. Video 1, 1800 frames at
1920×1080.

| stage | ms/frame |
|---|---:|
| court inference | 31.771 |
| person detector inference | 14.129 |
| court preprocess | 10.113 |
| frame read | 2.759 |
| person preprocess | 1.224 |
| **shot boundary detection** | **1.059** |
| tracker update | 0.249 |
| serialization | 0.116 |
| **detection recovery** | **0.034** |
| player filter | 0.005 |
| **total measured** | **61.459** |

| | Baseline B | NEW |
|---|---:|---:|
| FPS (video 1) | 16.19 | **16.17** |
| FPS (video 2) | 22.09 | **22.11** |
| peak VRAM | 1524.2 MB | 1784.3 MB |

**Recovery costs 0.034 ms/frame — 0.06% of the budget, and FPS is unchanged.** The
tracker+recovery pair totals 0.283 ms/frame against the 0.384 ms baseline reference. The
real cost of this component is the shot-boundary detector at 1.059 ms, still under 2% of
the frame budget. 76% of the budget remains the two neural stages.

## 13. Production recommendation

**READY WITH LIMITATIONS.**

Ship it. The provenance fix alone justifies deployment: the previous schema could not
distinguish a detection from a prediction, and any downstream metric built on it was
silently contaminated. Recovery is free at 0.034 ms/frame, improves evidenced
availability on both videos, and its gates are demonstrably conservative (0 false
promotions, 69.9% of rejections are the non-player guard).

Do **not** ship it as "90.1% → higher". The honest claim is 85.4% → 87.2% evidenced on
video 1 and 62.1% → 66.4% on video 2, with fewer fabricated rows in both.

Before calling it production-clean, resolve the video-2 ID-switch regression (3 → 7) by
manual verification of those 7 flags.

---

```
BASELINE
--------
Raw all-4-player frames:        70.0%  (video 1, court-valid frames)   |  23.1% (video 2)
Tracking all-4-player frames:   90.1% headline / 85.4% detector-evidenced (video 1)
                                73.3% headline / 62.1% detector-evidenced (video 2)

RECOVERY
--------
Recovered low-confidence detections:  322 (video 1)   |  2873 (video 2)
                                      100 of 322 (31%) came from below the old 0.10 floor
Predicted-only frames:                860 rows (video 1, down from 904)
                                      703 rows (video 2, down from 873)
Recovered detector misses:            322 of 601 proposals (video 1)
Unrecovered misses:                   279 vetoed by gates (195 non-player, 47 shot
                                      boundary, 24 geometry, 5 court, 4 stale, 4 IoU)
                                      plus 854 of 1029 misses structurally unrecoverable
                                      (court invalid, edge of frame, camera cut)

QUALITY
-------
All-4-player frames before:     85.4% detector-evidenced (video 1) | 62.1% (video 2)
All-4-player frames after:      87.2% detector-evidenced (video 1) | 66.4% (video 2)
False player promotions:        0  (0 recoveries onto a never-player track;
                                    non-player tracks 14 -> 13 and 0 -> 0)
Confirmed in-play ID switches:  0 on video 1 (2 -> 0 flags, manually verified)
                                video 2 regressed 3 -> 7 heuristic flags, NOT manually
                                verified - open issue

PERFORMANCE
-----------
Detector:    14.129 ms/frame
Recovery:     0.034 ms/frame
Tracker:      0.249 ms/frame
Shot bound:   1.059 ms/frame
Court:       31.771 ms/frame
Total:       61.459 ms/frame measured
FPS:         16.17 (video 1, 1080p)  |  22.11 (video 2, 720p)
Peak VRAM:   1784.3 MB of 12288 MB (14.5%)

PRODUCTION STATUS
-----------------
READY WITH LIMITATIONS

EVIDENCE
--------
On identical frames of an unseen doubles clip, detector-evidenced all-4 availability rose
85.4% -> 87.2% while predicted-only rows fell 904 -> 860 and recovered rows rose 273 ->
322, with 0 recoveries onto a never-player track, non-player tracks 14 -> 13, and
possible ID switches 2 -> 0. A second unseen clip improved 62.1% -> 66.4% but regressed
3 -> 7 heuristic ID-switch flags that were not manually verified. Recovery costs 0.034
ms/frame with FPS unchanged (16.19 -> 16.17). 83% of detector misses were measured as
structurally unrecoverable, which bounds any further gain from association work.

NEXT STEP
---------
Manually verify the 7 possible ID-switch flags on video 2 and, if confirmed real, add a
recovery-specific identity guard: refuse a recovery whose candidate is closer to a
DIFFERENT confirmed player track than to the one being recovered. This is a single
comparison inside the existing gate, needs no new model, and directly targets the only
measured regression.
```
