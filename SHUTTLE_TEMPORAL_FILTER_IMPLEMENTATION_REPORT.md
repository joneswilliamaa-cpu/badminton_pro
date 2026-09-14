# Shuttle Temporal Consistency Filter — Implementation Report

**Production decision: DO_NOT_SHIP (enabled). The component is implemented, integrated,
tested and shipped DISABLED.**

The filter is built, correct and costs 0.006–0.009 ms/frame. It is disabled because the
measured evidence says enabling it loses recall and buys nothing: on the frozen held-out
split it changes precision by **−0.0004**, recall by **−0.0010**, F1 by **−0.0007**, and
false positives per frame by **0.0000**.

No model was retrained or replaced, the checkpoint is unchanged, and the production
shuttle threshold remains 0.55.

---

## A. Baseline

Detector @ 0.55, production 9-tile path, argmax-confidence selection — the current
shipped behaviour.

| split | precision | recall | F1 | FP/frame | single-frame share |
|---|---:|---:|---:|---:|---:|
| validation (1936 frames) | 0.7679 | 0.5622 | 0.6491 | 0.1694 | 0.2365 |
| **test (1926 frames)** | **0.7586** | **0.6087** | **0.6754** | **0.1864** | **0.2741** |

These differ from the threshold-promotion report's 0.728 / 0.677 / 0.702 for a reason
worth stating: that evaluation scored **every** detection per frame, while the production
pipeline emits **at most one** (`keep_best_only`). Scored the way production actually
behaves, recall is 0.6087, not 0.6767. **The single-shuttle-per-frame policy already
costs ~7 points of recall** — an incidental finding, not caused by this work.

## B. Problem

Confidence thresholding improved precision but not temporal coherence. On the unseen
night clip, raising 0.35 → 0.55 cut detections 34 → 14 while the single-frame share
*rose* 38.2% → 42.9%. The hypothesis was that isolated detections are largely false
positives and could be suppressed by motion plausibility.

**The measurement refutes the hypothesis.** Displacement between consecutive detections
on the validation split, px/frame:

| | p50 | p90 | p95 | p99 | max |
|---|---:|---:|---:|---:|---:|
| **TRUE positives** | 10.81 | 245.71 | 349.00 | 498.63 | 649.04 |
| **FALSE positives** | 10.87 | 248.55 | 353.98 | 471.93 | 639.21 |

The distributions are indistinguishable. A shuttle can cross an entire 640 px frame in
one frame interval, so "implausible displacement" has almost no discriminative power.
Confidence separates no better: TP median 0.63, FP median 0.62.

## C. Design

`src/components/shuttle_temporal_filter.py` — CPU-only, deterministic, no GPU, no network,
no Kalman output, no ReID.

**State.** A `deque` bounded at `history_size`, holding only real detector observations
(frame index, timestamp, centre, confidence, shot id). Resets on: hard shot boundary,
shot-id change, backwards/repeated frame index, non-monotonic timestamp, gap beyond
`reset_gap_frames`, explicit `reset()`.

**Evidence signals** — all IMAGE_SPACE:
1. *Temporal support* — count of prior observations kinematically compatible with the
   candidate.
2. *Motion plausibility* — displacement per frame against the most recent observation,
   using real timestamps when available.
3. *Direction consistency* — cosine between prior velocity and candidate displacement.
   **Shipped disabled as a rejection cause** (`direction_cos_min: -1.0`): the measurement
   gave it no discriminative power, and a shuttle legitimately reverses after every hit.
4. *Short-gap recovery* — `max_gap_frames` counts **missing** frames, so frame 100 → 103
   (two missing) is recoverable. No synthetic detection is emitted for the gap.
5. *Confidence* — used only as an evidence feature to withhold rejection. The detector's
   score is never modified.
6. *Shot-boundary awareness* — reuses the existing validated detector; the first
   detection of a new shot is never rejected for being far from the previous shot.

**Court geometry is deliberately not used.** The shuttle is frequently above or outside
the court polygon, and the court is valid on only 6–100% of frames depending on content,
so a court-dependent filter would degrade exactly where it is needed most.
`uses_court_evidence` is `False` and pinned by test.

**The conservative rule.** Absence of history is *not* evidence of a false positive, so a
candidate with no compatible history is `INSUFFICIENT_HISTORY` — and is **emitted**.
Rejection requires positive evidence against a real prior observation in the same shot.

**Candidate selection.** 7.7% of validation frames carry more than one candidate after
NMS (histogram: 0→523, 1→1264, 2→102, 3→44, 4→3). Selection prefers a temporally
compatible candidate, then highest confidence, then candidate order — deterministic, with
no future information.

**Schema (additive, backward compatible).** `shuttle` keeps its shape and gains
`provenance` (always `DETECTOR`), `temporal_status`, `temporal_support`,
`temporal_reason`. The frame-level decision — including any **rejected** candidate — goes
under `system.shuttle_temporal`. A rejected candidate never appears in `shuttle`; the
schema raises if both are set, and raises if `REJECTED_TEMPORAL` appears on a production
shuttle. The record's top-level key set is unchanged, so existing consumers and existing
tests are unaffected.

## D. Calibration

Split discipline: `measure` and `sweep` read the **validation** cache only; the script
refuses to sweep on test. The test cache was opened only by `evaluate`.

| parameter | value | derivation |
|---|---:|---|
| `max_px_per_frame` | 498.63 | **p99 of measured TP displacement** on validation |
| `max_gap_frames` | 2 | 2 missing frames = delta ≤ 3 = **p95** of measured detection gaps |
| `reset_gap_frames` | 30 | 1.0 s at 30 fps |
| `history_size` | 8 | p95 gap is 3 frames, so 8 always spans the usable window |
| `reject_below_confidence` | 0.60 | swept over {0.60, 0.70, 0.80, 1.01} |
| `direction_cos_min` | −1.0 | disabled — no measured discriminative power |

Sweep over 60 configurations. **Every setting that removes a meaningful number of false
positives removes more true positives:**

| `max_px_per_frame` | FP removed | TP removed | best F1 |
|---:|---:|---:|---:|
| 245.71 (p90) | 15 | **64** | 0.6437 |
| 349.00 (p95) | 9 | 27 | 0.6433 |
| 443.15 (p98) | 1 | 10 | 0.6465 |
| **498.63 (p99)** | **0** | **1** | **0.6493** |
| 516.77 (p99.5) | 0 | 1 | 0.6487 |

Best validation F1 0.6493 vs baseline 0.6491 — **+0.0002**. For contrast, the threshold
promotion traded 489 FP for 86 TP (5.7 : 1 the right way); the best aggressive filter
setting here is 64 TP for 15 FP — **4.3 : 1 the wrong way**.

**A calibration constant was assumed, and it matters.** The COCO splits carry no frame
rate, so offline timestamps assume 30 fps. Frame-delta gating is exact; any per-second
quantity inherits that assumption. Live runs use real timestamps.

## E. Frozen held-out test

Configuration frozen in `outputs/shuttle_temporal_filter/frozen_config.json` before the
test cache was opened.

| metric | baseline | + filter | delta |
|---|---:|---:|---:|
| precision | 0.7586 | 0.7582 | **−0.0004** |
| recall | 0.6087 | 0.6077 | **−0.0010** |
| F1 | 0.6754 | 0.6747 | **−0.0007** |
| FP/frame | 0.1864 | 0.1864 | **0.0000** |
| single-frame share | 0.2741 | 0.2748 | +0.0007 |

Status counts: ACCEPTED 1344, INSUFFICIENT_HISTORY 580, **REJECTED_TEMPORAL 2**.
Removed: **1 true positive and 1 false positive.**

**Disclosure — the held-out split was evaluated twice.** After the first freeze, a unit
test revealed that `max_gap_frames` counted the frame *delta* rather than *missing*
frames, so the brief's own worked example (frame 100 → 103) was not accepted at
`max_gap_frames: 2`. The semantic was corrected and the value re-derived from the **same
validation distribution** (p95 delta 3 → 2 missing frames), leaving the numeral unchanged
but improving its calibration from p75 to p95. Both runs produced identical headline
deltas; only the ACCEPTED/INSUFFICIENT_HISTORY split moved (1280/644 → 1344/580). This is
disclosed rather than presenting only the second run.

## F. Unseen / night evaluation

Filter OFF vs ON through the real pipeline, identical frames.

**MEASURED**

| | in-domain (600 frames) | unseen night (300 frames) |
|---|---:|---:|
| frames with a shuttle, OFF → ON | 154 → **154** | 14 → **14** |
| detection runs | 29 → 29 | 8 → 8 |
| single-frame share | 0.3793 → **0.3793** | 0.7500 → **0.7500** |
| **candidates suppressed** | **0** | **0** |
| status counts (ON) | ACCEPTED 137, INSUFF 463 | ACCEPTED 9, INSUFF 291 |
| racket / players / tracks / court | identical | identical |
| filter cost | 0.0085 ms/frame | 0.0062 ms/frame |

**On the night clip that motivated this entire step, the filter suppressed nothing and
the single-frame share is unchanged.** The temporal incoherence it was built to address
is untouched.

**MANUALLY_AUDITED** — none. With zero suppressions there is nothing to audit; no visual
example is presented, because selecting one would imply an effect that was not observed.

**UNKNOWN** — whether the night clip's 14 detections are true or false positives. The clip
has no ground truth, and no accuracy claim is made from it.

## G. Failure cases

`src/tests/test_shuttle_temporal_filter.py` — **29 tests, all passing**, covering all 19
mandatory cases: first frame · single high-confidence · single low-confidence · two
consistent consecutive · physically implausible · short valid gap · gap beyond reset ·
hard shot boundary · frame-index discontinuity · non-monotonic timestamp · missing frames
· multiple candidates · invalid court · court unavailable · filter disabled ·
configuration validation · no synthetic detections · no stale carry-forward · determinism.

Plus: rejection requires positive evidence; shot-id change resets; resets can be disabled;
tie-breaking is deterministic; state is bounded (500 frames → 4 observations at
`history_size=4`); the schema refuses a rejected candidate in the production field.

**The tests caught a real defect.** `max_gap_frames` counted frame delta rather than
missing frames, making the parameter mean one less than an operator would expect and
failing the brief's own example. Fixed and pinned.

**Configuration validation** rejects: non-bool for `enabled`, bool where numeric is
expected, NaN, infinity, negatives, out-of-range values, strings, and **unknown keys** —
a typo would otherwise leave a default silently in force. A missing section yields the
documented safe default, which is **disabled**.

## H. Performance

| | in-domain 720p | unseen night |
|---|---:|---:|
| filter mean | **0.0085 ms/frame** | **0.0062 ms/frame** |
| filter p95 | 0.0219 ms | 0.0152 ms |
| total OFF → ON | 285.4 → 286.7 ms | 295.7 → 297.1 ms |
| FPS OFF → ON | 3.485 → 3.469 | 3.360 → 3.346 |
| peak VRAM | 1938.5 → 1938.3 MB | 1938.5 → 1938.3 MB |

**0.004% of the 209 ms shuttle stage.** Memory cannot grow with video length: state is a
deque bounded at 8 observations of 6 scalars, pinned by test.

## I. Regression

**179 tests passing, 0 failing** (150 existing + 29 new). No existing test was modified.

With the filter enabled, both live A/Bs confirm every other component is byte-identical:
frame count, racket detections, player rows, distinct track ids, court-valid frames.
Protected files untouched: `pipeline.py`, `perception_pipeline.py`, `player_tracking/`,
`calibrate.py`, all checkpoints.

## J. Production decision

### **DO_NOT_SHIP (enabled).** Shipped **disabled**; `enabled: false` is the default in
config and in `TEMPORAL_FILTER_DEFAULTS`.

The evidence does not support enabling it:

- Held-out F1 **−0.0007**, precision **−0.0004**, recall **−0.0010**, FP/frame **0.0000**.
- `REJECTED_TEMPORAL` fired **twice in 1926 frames**; **zero** times on either live clip.
- Every sweep setting with real effect removed **more true positives than false
  positives** (worst: 64 TP for 15 FP).
- The night-clip temporal incoherence that motivated the work is **unchanged**.

The root cause is measured and is not an implementation shortcoming: **true-positive and
false-positive displacement distributions are identical**, so no motion-plausibility rule
can separate them. Shipping it enabled would trade recall for nothing.

The component is retained, integrated and tested because it is correct, costs nothing
when disabled, and is the harness any future temporal work will need.

### Recommended next step

**Do not pursue single-frame temporal filtering further.** The measurement closes that
avenue. The next lever with measured support is the one this work incidentally exposed:
`keep_best_only` caps the pipeline at one shuttle per frame and costs roughly **7 points
of recall** (0.6087 emitted vs 0.6767 when all detections are scored). Evaluating whether
the production path should emit more than one shuttle candidate per frame is a
better-evidenced next task than any further filtering.
