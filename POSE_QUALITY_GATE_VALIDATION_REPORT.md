# POSE QUALITY GATE — VALIDATION REPORT

Produced for STEPS 2–15. The production decision is in
[POSE_QUALITY_GATE_DECISION.md](POSE_QUALITY_GATE_DECISION.md).

Artefacts: `pose_quality_thresholds.json` · `outputs/pose_quality/{calibration_valid,
gate_eval_valid, gate_eval_test, gate_eval_test_firstpass, recovered_policy, enablement_ab,
benchmark, features_valid, infeasible_sweep}.json`

---

## 1. Current baseline

| | |
|---|---|
| pose model | ViTPose-base-simple, revision `a93ac0c6…`, FP16 forward / FP32 post-processing |
| pose weights SHA-256 | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` |
| batch size | 4 |
| state before this task | integrated, **`pose.enabled: false`**, recovered skipped, 263 tests passing |
| accuracy already established | frozen test AP 0.6446 · AP50 0.7786 · AP75 0.6823 · PCK@0.10 0.8547 · median error 5.98 px |

No model was retrained, no checkpoint was modified, and the shuttle production threshold
remains 0.55.

---

## 2. Data and split integrity

The corpus and its two defects were established in
[POSE_ACCURACY_VALIDATION_REPORT.md](POSE_ACCURACY_VALIDATION_REPORT.md) and are re-used,
not re-derived: **24 cross-split pixel-duplicate pairs**, none byte-identical, invisible to
SHA-256 and to filename-derived clip grouping. The exclusion list
`outputs/pose_accuracy/leaked_eval_images.json` is applied by every script in this task.

| split | persons after exclusion | leaked images excluded |
|---|---|---|
| valid (calibration) | 703 | 12 |
| test (frozen) | 706 | 12 |

No leaked example was reintroduced into validation or test selection at any point.

**A third defect was found during this task**, in the court-distance stratification — see
§8. It affects a conclusion in the previous report.

---

## 3. Existing pose flow audit

Full trace in [POSE_QUALITY_GATE_AUDIT.md](POSE_QUALITY_GATE_AUDIT.md). Verified correct:
source-pixel coordinates, COCO-17 ordering (and the underscore/hyphen mapping between the
component and the corpus), the crop-to-frame inverse affine, the FP16→FP32 heatmap
boundary, provenance handling, behaviour on court-invalid frames, and failure containment.

Two findings shaped the design:

**`confidence` is a heatmap peak, not a probability, and exceeds 1.0.** Measured across
11,951 validation keypoints: min 0.0101, **max 1.1504**, with **812 keypoints (6.79%) above
1.0**, spread over **437 of 703 persons (62.2%)**. This is the first place that range has
been written down. The gate does not clamp it — clamping fabricates — and never treats it
as a probability.

**All four "no pose" outcomes collapsed to `pose: null`.** A consumer could not tell "never
eligible" from "inference failed". That is the gap the five-state status closes.

One bug was found and fixed, in code written for this task: the gate's first version graded
a skeleton containing a non-finite coordinate instead of rejecting it, which would have
written `NaN` into the JSONL. `PoseEstimator._validate` makes it unreachable in production,
but the gate is the last layer before serialisation. Fixed and pinned by
`test_invalid_coordinates_are_rejected_safely_7`.

---

## 4. Quality schema

Additive, backward-compatible, `SCHEMA_VERSION` unchanged at `"1.0"`. **Everything lives
inside the existing `pose` value.** No player-level key, no diagnostics key and no
top-level record key is added or renamed — all three key sets are frozen by existing tests
and by every existing consumer.

```jsonc
"pose": {
  "status":    "HIGH | MEDIUM | LOW | MISSING | NOT_ATTEMPTED",
  "attempted": true,
  "keypoints": [ {"x":…, "y":…, "confidence":…} × 17 ]   // null when there is none
  "model":     "usyd-community/vitpose-base-simple",     // null when there is none
  "source":    "measured",                               // null when there is none
  "quality": {
    "overall_score": 0.9123,                 // the mean keypoint confidence, and only that
    "mean_keypoint_confidence": 0.9123,
    "median_keypoint_confidence": 0.9310,
    "minimum_keypoint_confidence": 0.6851,
    "critical_lower_body_confidence": 0.9034,
    "wrist_confidence": 0.8802,
    "geometry_valid": true,
    "geometry_failures": [],
    "court_distance": "NEAR | FAR | UNKNOWN",
    "left_right_reliable": false,            // never true; enforced in the schema
    "occlusion_measured": false,             // never true; enforced in the schema
    "reliable_features":  [ … ],
    "restricted_features":[ … ],
    "reasons": [ … ]
  }
}
```

**Two shapes, selected by the gate flag.** With `quality_gate.enabled: false` — the code
default when the section is absent — `pose` keeps exactly its previous shape (`null`, or
`{keypoints, model, source}`) and output is byte-identical to before. With the gate on,
`pose` is always an object, which is what makes absence, failure and rejection
distinguishable.

**Reason codes, and the ones that were deleted.** Every code below fired at least once in
the measured runs; counts are from the frozen test (§12) and the production A/B (§14):

| code | frozen test | production A/B (4 clips, 630 frames) |
|---|---|---|
| `NOT_REAL_DETECTION` | — | **578** |
| `POSE_INFERENCE_FAILED` | 0 | **1,039** in the injected-failure arm |
| `DEGENERATE_BOX` | **1** | 0 |
| `LOW_MEAN_CONFIDENCE` | **604** | 436 |
| `LOW_MINIMUM_CONFIDENCE` | **370** | 210 |
| `LOW_CRITICAL_LOWER_BODY_CONFIDENCE` | **364** | 427 |
| `INVALID_SKELETON_GEOMETRY` | **3** | 2 |
| `KEYPOINT_OUT_OF_BOUNDS` | **3** | 2 |
| `FAR_COURT` | **345** | 314 |
| `COURT_DISTANCE_UNKNOWN` | **728** | 540 |
| `LEFT_RIGHT_UNRELIABLE` | **1,350** | 1,039 |
| `WRIST_CONFIDENCE_LOW` | **379** | 440 |
| `RECOVERED_PROVENANCE_CAP` | **31** | 168 |
| `POSE_NOT_ENABLED` | module disabled — exercised in tests |

A **limb-ratio geometry check was measured and dropped**. Across 3,346 annotated train
poses the thigh-to-torso ratio spans **0.00 to 29.58**, because the corpus itself contains
degenerate torso annotations (`torso_length_norm` reaches 0.0158). Any bound outside that
range could never fire. Shipping it would have created a reason code that cannot occur.
It is measured and published in `pose_quality_thresholds.json`, and not enforced.

---

## 5. Provenance policy

| provenance | policy | basis |
|---|---|---|
| `detected` | pose runs, graded normally | unchanged |
| `recovered` | **pose runs, capped at MEDIUM** | measured, §5.1 |
| `predicted` | **never**; `predicted: true` is a hard `ConfigError` | 35.7% of records are predictions |

### 5.1 The recovered measurement

The pose corpus is still images with no tracker, so it has no provenance. What it does have
is the production person detector, so each annotated person can be matched to the
detector's own box and pose scored on **recovery-band** boxes (detector confidence in the
`detection_recovery` band `[0.10, 0.60)`) against **stage-1** boxes (≥ 0.60). That isolates
the part of `recovered` that pose actually cares about — the box.

The decision rule was written before the run (`scripts/pose_recovered_policy.py`):
default NOT_ATTEMPTED; promote to allowed-capped-at-MEDIUM only if the band has ≥ 20
persons and is within 5 pp of both stage-1 boxes and ground-truth boxes.

| arm | n | per-person PCK@0.10 |
|---|---|---|
| recovery-band detector boxes | 24 | **0.8480** |
| stage-1 detector boxes | 662 | 0.8829 |
| ground-truth boxes, same 24 persons | 24 | 0.8333 |
| ground-truth boxes, same 662 persons | 662 | 0.8816 |

Gap vs stage-1 **0.0349** (bar 0.05) · gap vs ground-truth boxes **−0.0147** — recovery-band
boxes are marginally *better* than the corpus's own annotation boxes. All three conditions
pass → **RECOVERED_ALLOWED_MAX_MEDIUM**.

**The uncertainty, published next to the verdict.** The rule is a point-estimate rule and
n = 24. Bootstrap 95% CI on the stage-1-minus-band gap: **[−0.077, +0.171]** — the 0.05 bar
sits inside the interval, so the data is consistent with no gap and with a gap twice the
bar. The verdict follows the rule as declared; moving a bar after seeing the number it was
written to judge is the failure this whole file is arranged against. The **MEDIUM cap** is
the response to that uncertainty: a weak detection never supports a HIGH claim.

Corroborated on the frozen test: recovery-band n=31 PCK@0.10 **0.8729** against stage-1
n=614 **0.8626** — again no penalty. What none of this can measure: the tracker's IoU,
geometry, staleness and court gates that a production recovery must also pass, and the
identity claim that the box is the *same player*. Both are stated as unmeasured.

---

## 6. Confidence analysis

Measured on the 703 leak-free validation persons.

| signal | min | p5 | p25 | p50 | p90 | max |
|---|---|---|---|---|---|---|
| mean keypoint confidence | 0.535 | 0.797 | 0.873 | 0.910 | 0.945 | 0.980 |
| median keypoint confidence | 0.561 | 0.850 | 0.909 | 0.931 | 0.959 | 0.981 |
| minimum keypoint confidence | 0.010 | 0.176 | 0.536 | 0.685 | 0.856 | 0.915 |
| critical lower-body confidence | 0.195 | 0.756 | 0.876 | 0.903 | 0.939 | 0.988 |
| minimum wrist confidence | 0.046 | 0.348 | 0.741 | 0.898 | 0.975 | 1.033 |

### 6.1 The finding that shaped the whole design

**Per-person aggregate confidence barely separates a broken pose from a good one.** For the
88 validation persons with strict PCK@0.10 below 0.5:

| | mean confidence p25 | p50 | p75 |
|---|---|---|---|
| BAD poses (PCK < 0.5, n=88) | 0.864 | **0.900** | 0.928 |
| everything else (n=615) | 0.876 | **0.912** | 0.934 |

The distributions are all but identical. AUC for detecting a broken pose from a per-person
signal — 0.50 is chance:

| signal | AUC (strict PCK<0.5) | AUC (side-agnostic PCK<0.5) |
|---|---|---|
| mean confidence | 0.546 | 0.436 |
| minimum confidence | 0.529 | **0.318** |
| lower-body mean | 0.424 | 0.562 |
| fraction of keypoints above 0.7 | 0.541 | 0.375 |

A `mean_conf < 0.90` rule catches half the bad poses at 15% precision. Minimum confidence
is *worse than chance* on catastrophic failures — the most broken poses are, if anything,
slightly more confident.

This does **not** contradict the previous report's finding that *per-keypoint* confidence
is monotonically calibrated (PCK 0.31 → 0.54 → 0.71 → 0.85 → 0.89 across buckets). Both are
true and they answer different questions: a low-confidence *keypoint* is likely wrong, but
88% of keypoints sit in the top bucket, so a *person's* average says little about whether
that person's skeleton is broken. The dominant per-person failure is whole-person mirroring
(§9), which carries entirely normal confidence.

**Consequence for the design:** the gate is honest about being a *coarse* filter. It buys a
real 21.7 pp separation between its ends (§13) — but a substantial share of bad poses land
in HIGH, and the report says so rather than implying HIGH means correct.

---

## 7. Geometry validation

Bounds derived from **train** ground truth only (3,346 annotated poses), each placed beyond
the most extreme *real* annotated pose by a safety factor, so no legitimate badminton
posture can trip them.

| check | train GT extreme | safety | bound | fires on |
|---|---|---|---|---|
| `min_keypoint_span_norm` | min 0.4609 | ×0.5 | **0.2304** | a collapsed skeleton |
| `min_torso_length_norm` | min 0.0158 | ×0.5 | **0.0079** | a zero-extent torso |
| `max_outside_box_norm` | max 0.1393 | ×2.0 | **0.2786** | a catastrophic transform |

Firing rates on real predictions:

| split / clip | poses | geometry rejections |
|---|---|---|
| validation | 703 | **1** — that pose scored PCK@0.10 **0.118** |
| frozen test | 705 | **3** |
| kff_1080p (production video) | 272 | **2** |
| span / torso checks | — | 0 observed; catastrophe guards, exercised in tests |

The one validation rejection is the point: an out-of-bounds keypoint caught a genuinely
broken skeleton with **zero false positives**. `PoseEstimator._validate` had accepted it —
its bound is one full frame width, far looser than a catastrophe needs.

`test_geometry_bounds_do_not_reject_real_badminton_poses` pins the other direction: a full
lunge (400×120 box), a jump smash (80×400) and a far-court player (60×60) all pass.

---

## 8. Near/far analysis — **and a correction to the previous report**

The gate derives `NEAR`/`FAR` only from a validated homography, and `UNKNOWN` otherwise.
Image y-position is never used. That part is correct and unchanged.

**The corpus cannot support any near/far accuracy claim.** A far-court player is farther
from the camera and must appear *smaller*. Measured median box size:

| split | NEAR | FAR | perspective check |
|---|---|---|---|
| validation | 200.4 px | **365.8 px** | **FAILS** |
| frozen test | 175.0 px | **215.7 px** | **FAILS** |

In both splits the "FAR" group's boxes are *larger*. Both splits are also dominated by a
single clip — validation's labels are 89% from `combination-of-views_mp4`, a montage that
cuts between camera angles; the test's are 99% from `SAIT_D2_2`. The court model is
validated on broadcast video and these are stills and montages far outside that domain.

Consequences, stated plainly:

1. **No court-distance cap could be calibrated.** `far_max_status` is `null` because the
   evidence was *rejected*, not because far court was measured to be fine. The calibration
   script applies the perspective check automatically and refuses to set a cap when it
   fails.
2. **The frozen test's FAR-HIGH figure (PCK@0.10 0.6422, n=24) is not usable evidence.**
   It would suggest HIGH over-claims on far court, but it rests on labels that fail the
   same check. It is reported, and not acted on.
3. **The previous report's conclusion "far court is 6.9 pp worse than near" (0.7654 vs
   0.8348) is not supported.** It used this same derivation. The numbers reproduce exactly;
   what has changed is that the labels behind them are now known to be unreliable. Treat
   near/far pose accuracy as **NOT ESTABLISHED** until a video-domain ground truth exists.

`court_distance` is still published, because in production the court model runs on
broadcast video inside its validated domain, and `FAR_COURT` / `COURT_DISTANCE_UNKNOWN`
remain as warning reasons. What is withheld is any *policy* built on them.

`UNKNOWN` never downgrades a pose: roughly two thirds of production frames have no valid
court (measured here: 240/240 valid on edwin, but 5/120 on kff and 1/120 on video21), and
capping on UNKNOWN would delete the quality signal from most footage for a reason that says
nothing about the pose.

---

## 9. Left/right safety policy

`left_right_reliable` is **`false` in every record**, at every quality level, and the schema
**raises** if anything sets it true. There is no `left_right_confidence`, no
`side_confidence`, no `dominant_hand` — a test greps the output for those names.

The basis: ~13.5% of persons are **whole-person mirrored** (13.48% on the frozen test,
11.4% on validation), the per-person swap distribution is starkly bimodal rather than
per-joint noise, the attribution between model and annotation is unresolved, and
**confidence cannot see it** — mirrored persons average 0.8834 against 0.8951 for the rest.
Building a side confidence out of pose confidence would fabricate exactly the signal the
measurement shows does not exist.

Restricted at every level: `left_right_identity`, `racket_hand_identity`,
`forehand_backhand_classification`. No heuristic correction was attempted, because there is
no independent ground truth to validate one against.

---

## 10. Wrist safety policy

`wrist_trajectory` and `shuttle_contact_determination` are **RESTRICTED at every level,
including HIGH**. `capabilities()` does not even accept wrist confidence as an argument — a
confident wrist is still a wrist with PCK@0.10 0.736/0.783 and a 64–71 px p90 error.

Measured on the frozen test, wrists only:

| bucket | wrist PCK@0.10 | wrist p90 error |
|---|---|---|
| all persons | 0.7596 | 68.1 px |
| HIGH | 0.8771 | — |
| MEDIUM | 0.6426 | — |
| LOW | 0.5714 | — |

HIGH does lift wrists materially (0.877 vs 0.643) — and 0.877 with a long tail is still not
a basis for stroke mechanics. `WRIST_CONFIDENCE_LOW` (below the 0.74 floor, p25 of the
validation distribution) is emitted as information; it changes no permission.

---

## 11. Threshold calibration

Validation split only. `scripts/calibrate_pose_quality.py` contains `_forbid_test`, which
raises on any split other than `valid`; the frozen test is unreachable from that file.

**The selection rule was written before the sweep** and never changed. Constraints:
HIGH PCK ≥ 0.90 · LOW PCK ≤ 0.75 · separation ≥ 0.15 · HIGH coverage ≥ 0.40 · LOW coverage
≤ 0.25 · monotone · every bucket ≥ 20 persons. Objective: maximise HIGH coverage; tie-break
on larger separation, then the numerically smallest thresholds.

**A fixed escalation ladder, also declared in advance**, tried in order — first feasible
wins:

| # | grid | accuracy target | outcome |
|---|---|---|---|
| 1 | blind | strict | **INFEASIBLE** — 0 of 8,820 |
| 2 | blind | side-agnostic | **INFEASIBLE** — 0 of 8,820 |
| 3 | **measured** | **strict** | **FEASIBLE — 1,050 of 13,824 → SELECTED** |
| 4 | measured | side-agnostic | not reached |

**Why the blind grid failed, and why that is a search-space fix rather than a moved
goalpost.** Every one of its 8,820 candidates put fewer than 20 persons in LOW. Its MEDIUM
candidates topped out at 0.65 while the measured mean confidence has min 0.535 and p5
0.797 — the grid simply did not span the data. The replacement grid's candidates are
*percentiles of the measured signals*, so it covers the distribution by construction. **The
rule's constraints are byte-identical between passes**; only the candidate values changed.
Both failures are recorded in `pose_quality_thresholds.json → selection_attempts`.

The side-agnostic target was on the ladder as a fallback and **was never used** — the strict
target, the same metric the accuracy report published, turned out to be feasible.

### Locked thresholds

```json
"confidence": {"high_mean": 0.873, "high_critical_lower_body": 0.832,
               "high_minimum": 0.482, "medium_mean": 0.611,
               "medium_critical_lower_body": 0.622, "wrist_usable_minimum": 0.74},
"geometry":   {"min_keypoint_span_norm": 0.2304, "min_torso_length_norm": 0.0079,
               "max_outside_box_norm": 0.2786},
"court":      {"far_max_status": null, "net_y_m": 6.70}
```

Decision lock: `locked: true`, `selection_split: "valid"`,
`frozen_test_used_for_selection: false`. The gate **refuses to load** a file that is
unlocked, selected on any other split, or that does not assert the test was excluded — a
gate running on undocumented thresholds still stamps HIGH on things.

Validation result at the selected point:

| | n | coverage | PCK@0.10 |
|---|---|---|---|
| HIGH | 485 | 0.690 | **0.9032** |
| MEDIUM | 196 | 0.279 | 0.8148 |
| LOW | 22 | 0.031 | 0.6791 |

---

## 12. Frozen test results

One pass on the locked configuration; disclosure of a second pass in §17.

**706 leak-free persons, 705 posed, 1 NOT_ATTEMPTED (degenerate box), 0 MISSING.**

| status | n | share |
|---|---|---|
| HIGH | 358 | 50.7% |
| MEDIUM | 326 | 46.2% |
| LOW | 21 | 3.0% |
| NOT_ATTEMPTED | 1 | 0.1% |
| MISSING | 0 | 0% |

Overall on the same 705 persons: PCK@0.10 **0.8547** · AP **0.6446** · median error
**5.98 px** — reproducing the previous report exactly, which is the cross-check that the
gate changed nothing about the underlying inference.

---

## 13. Quality-level accuracy comparison — **the acceptance property**

| quality | n | clips | PCK@0.10 | 95% CI (clip bootstrap) | AP | median err | p90 err | wrist PCK |
|---|---|---|---|---|---|---|---|---|
| **HIGH** | 358 | — | **0.9004** | [0.8528, 0.9337] | 0.7597 | 4.92 px | — | 0.8771 |
| **MEDIUM** | 326 | — | **0.8156** | [0.7918, 0.9363] | 0.5092 | 7.07 px | — | 0.6426 |
| **LOW** | 21 | — | **0.6835** | [0.5540, 0.8981] | 0.4865 | 9.69 px | — | 0.5714 |

**Separation HIGH − LOW = +0.2169. Strictly monotone. AP is monotone too
(0.760 > 0.509 > 0.487). ACCEPTANCE: PASS.**

The generalisation is the strongest single result here — validation against frozen test:

| | HIGH | MEDIUM | LOW | separation |
|---|---|---|---|---|
| validation (selected on) | 0.9032 | 0.8148 | 0.6791 | 0.2241 |
| **frozen test** | **0.9004** | **0.8156** | **0.6835** | **0.2169** |
| difference | −0.0028 | +0.0008 | +0.0044 | −0.0072 |

Every bucket moved by under half a percentage point. A policy that had overfit 703 persons
would not do that.

**Honest limits on this table.** LOW holds 21 persons and its CI [0.554, 0.898] overlaps
MEDIUM's — the *ordering* is solid and reproduced, the LOW *value* is not precise.
MEDIUM's upper CI bound (0.936) exceeds its point estimate substantially because the clip
bootstrap is dominated by a few large clips. And per §6, HIGH does not mean *correct*: a
substantial share of broken poses still land there, because confidence cannot see the
dominant failure mode.

---

## 14. End-to-end regression (STEP 11/12)

Four production clips, four configurations each, identical decode settings:
**A** pose off · **B** pose + gate · **C** pose, gate off · **D** as B with the pose forward
pass replaced by one that raises.

Comparison is **field-by-field on every record**, not spot checks — an ID switch introduced
by a timing change would pass every spot check and fail this.

**All four clips, 630 frames, every check passing:**

| property | result |
|---|---|
| A vs B identical in every field except `players[].pose` and `diagnostics.pose_status` | **yes, all 4 clips** |
| unexpected new keys, at any level | **none** |
| frame indices and timestamps identical | **yes** |
| track IDs unchanged | **yes** |
| court / racket / shuttle output unchanged | **yes** |
| poses on predicted players | **0** |
| stale pose (identical 17 coordinates repeating for one track) | **0** |
| NaN / Infinity in output | **0** |
| injected pose failure lost a frame, player, racket or shuttle | **no — A and D frame counts identical on all 4 clips** |

Under the injected failure the pipeline produced every frame and every player. On
edwin_720p the pose component recorded `failed_inference: 470, skipped_provenance: 49` and
the gate turned that into exactly `MISSING: 470, NOT_ATTEMPTED: 49` — ineligible players
were never blamed on the failure. Nothing was swallowed: the estimator's own counters carry
it, and when the failure is raised one level higher (so `_guard` sees it) the traceback
reaches `component_failures` in the manifest, which
`test_pose_inference_failure_does_not_stop_the_pipeline_4` pins.

### 14.1 What the gate actually does on production video

Its behaviour varies enormously by footage, which is the point of having one:

| clip | frames | graded | HIGH | MEDIUM | LOW | NOT_ATTEMPTED | LOW share of graded |
|---|---|---|---|---|---|---|---|
| edwin_720p — in-domain, court valid throughout | 180 | 470 | **241** | 228 | **1** | 49 | **0.2%** |
| kff_1080p — broadcast, camera cuts | 150 | 327 | 62 | 60 | **205** | 178 | **62.7%** |
| video21_1080p — amateur, cuts | 150 | 173 | 7 | 143 | 23 | 171 | 13.3% |
| night_portrait — unseen night clip, portrait | 150 | 69 | 31 | 35 | 3 | 180 | 4.3% |

On clean in-domain footage one pose in 470 is rejected and 51% are HIGH. On broadcast
footage with cuts the gate rejects **63% of graded poses**. On the night clip, 180 of 249
records are Kalman predictions and are never attempted at all. That is a filter doing work,
not decoration.

Recovered players contributed 168 poses across the four clips, all capped at MEDIUM and all
carrying `RECOVERED_PROVENANCE_CAP`.

---

## 15. Performance

Three configurations, **one fresh process each**, CUDA synchronised, warm-up discarded,
every figure in **milliseconds per frame** with GPU stages amortised over their chunk and
`frames_per_call` published alongside. Chunk and frame timings are never mixed.

| clip | res | base total | +pose | +gate (end-to-end) | **gate stage itself** | FPS A → C | peak VRAM A → C |
|---|---|---|---|---|---|---|---|
| edwin_720p | 1280×720 | 275.29 | **+34.47** | +2.79 | **0.458** (p50 0.414, p95 0.749) | 3.61 → 3.18 | 1938.5 → 2116.4 |
| kff_1080p | 1920×1080 | 303.69 | **+34.28** | −3.77 | **0.408** (p50 0.329, p95 0.920) | 3.26 → 2.96 | 1938.5 → 2116.4 |
| video21_1080p | 1920×1080 | 301.21 | **+22.72** | −3.03 | **0.229** (p50 0.221, p95 0.512) | 3.28 → 3.08 | 1938.5 → 2116.4 |

p50 / p95 total ms per frame:

| clip | A p50/p95 | B p50/p95 | C p50/p95 |
|---|---|---|---|
| edwin_720p | 275.4 / 278.4 | 310.0 / 319.0 | 313.3 / 322.0 |
| kff_1080p | 302.5 / 324.0 | 335.8 / 358.4 | 328.1 / 364.4 |
| video21_1080p | 304.0 / 316.8 | 330.2 / 341.2 | 326.8 / 335.8 |

**The gate's end-to-end delta changes sign across clips (+2.79, −3.77, −3.03), which means
it is below the between-process noise floor.** The defensible statement is the one from its
own stage timer: **0.23–0.46 ms per frame**, under 0.15% of frame time. Quoting the
end-to-end delta as the gate's cost would be reading noise.

**Peak VRAM is identical in every configuration and on every clip**: 1938.5 MB without pose,
2116.4 MB with it, **+177.9 MB** — reproducing the earlier benchmark to the decimal. The
gate itself is pure Python on 17 points and allocates no GPU memory.

Pose cost scales with players per frame, not resolution: 720p and 1080p both cost ~34 ms at
2.7 posed players per frame, and video21 costs 22.7 ms at 1.0. This is consistent with the
previous benchmark's +16.37 ms pooled at 1.38 players/frame.

---

## 16. Test results

**313 tests pass, 0 fail** — 263 existing plus **50 new** in
`src/tests/test_pose_quality_gate.py`. **No existing test was modified.**

The 20 the brief enumerates, plus 30 more: config resolution (predicted is a hard error;
two provenance spellings must agree; unknown keys are errors not silent no-ops), output
policy (LOW withholds keypoints; the four states are pairwise distinguishable), schema
enforcement (`left_right_reliable: true` and `occlusion_measured: true` are both rejected;
an ungraded record may not claim reliable features; a keypointless record may not declare a
source), and wiring (`court_position` and `court_distance` come from one homography solve;
the gate is timed per frame; gate stats reach the manifest).

Three are structural rather than behavioural: `_forbid_test` makes the frozen test
unreachable from the calibration script; the threshold loader refuses any unlocked or
test-selected file; and `test_quality_labels_correlate_with_measured_accuracy_18` reads the
frozen-test artefact so the suite fails if the evidence ever stops supporting the claim
this report makes.

---

## 17. Weight integrity and evaluation discipline

| | |
|---|---|
| pose weights SHA-256 before evaluation | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` |
| after | **identical** |
| shuttle threshold | 0.55, untouched |
| models retrained | none |

**The frozen test was accessed twice.** Disclosed rather than buried. The second pass fixed
a bug in the *evaluation harness*, not in the policy: the recovered arm was labelling
stage-1 boxes as `recovered`, which applied the MEDIUM cap to its own control and made the
two arms look alike for the wrong reason. It also added the median-box-size field used by
the perspective check in §8.

Verified byte-identical between the two passes: `coverage`, `by_quality_level`, `overall`,
`separation`, `per_keypoint_HIGH`. The only changes were `RECOVERED_PROVENANCE_CAP` 644 → 31
(the fix) and the new field. No threshold, no metric definition and no model changed.
`outputs/pose_quality/gate_eval_test_firstpass.json` is retained so the comparison is
checkable.
