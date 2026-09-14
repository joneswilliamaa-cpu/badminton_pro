# Pose Accuracy Validation Report

Evaluation of the integrated ViTPose component against the badminton COCO-17 ground
truth. Nothing was retrained, no weights were modified, and no production component
outside the pose module was touched. **263 tests pass** (229 before this work + 34 new).

---

## 1. Executive summary

```
PURE_POSE_STATUS      = CONDITIONALLY_READY
END_TO_END_POSE_STATUS = CONDITIONALLY_READY
OCCLUSION_STATUS      = NOT_MEASURED
```

> ## Overall decision: `CONDITIONALLY_READY`

**Frozen test, leak-free, ground-truth boxes (705 persons, 75 clip-disjoint groups):**
AP **0.6446** · AP50 **0.7786** · AP75 **0.6823** · PCK@0.10 **0.8547** [0.8204, 0.9268]
· median error **5.98 px** (0.027 of box size).

The decision is **not** based on that global AP. Three measured findings hold it back
from `READY_FOR_PRODUCTION`, and each is specific:

1. **Wrists are the weakest joint and the most badminton-critical one.**
   PCK@0.10 = **0.736 (left) / 0.783 (right)** against 0.94–0.96 for face keypoints, with
   a p90 error of **64–71 px**. Any stroke, swing or shuttle-contact analysis rests on the
   wrist, and roughly one wrist in four is outside a 10 %-of-box tolerance.
2. **~13.5 % of persons show a whole-person left/right disagreement, and confidence does
   not flag it.** Mean keypoint confidence on those persons is 0.884 versus 0.895 on the
   rest — indistinguishable. Any analytic that depends on which hand or which foot is
   which is unreliable on roughly one player in seven, with no warning signal.
3. **Far-court players are measurably worse than near-court**: PCK@0.10 **0.765** vs
   **0.835** on validated court geometry. Badminton is played at both ends.

What *is* solid: coverage is 99.9 %, the coordinate mapping is correct, confidence is
**strongly and monotonically calibrated** (PCK@0.10 rises 0.31 → 0.89 across confidence
buckets), and the end-to-end pipeline loses **nothing** to box quality.

**Fit for production use now:** player position, gross movement, footwork envelope,
body orientation. **Not yet fit:** anything keyed on left/right identity, and anything
keyed on precise wrist trajectory.

---

## 2. Dataset validity

### 2.1 Recomputed counts — nothing taken from metadata

| split | images | annotations | persons | keypoints | clips | corrupt | dangling refs | wrong kp count | non-finite | out-of-image | dup ann ids |
|---|---|---|---|---|---|---|---|---|---|---|---|
| train | 2,941 | 3,346 | 3,346 | 56,882 | 368 | 0 | 0 | 0 | 0 | 0 | 0 |
| valid | 627 | 719 | 719 | 12,223 | 75 | 0 | 0 | 0 | 0 | 0 | 0 |
| test | 589 | 719 | 719 | 12,223 | 75 | 0 | 0 | 0 | 0 | 0 | 0 |
| **total** | **4,157** | **4,784** | **4,784** | **81,328** | **518** | **0** | **0** | **0** | **0** | **0** | **0** |

4,784 annotations confirms the stated figure. Every annotation carries exactly 17
keypoints; **zero** annotation problems of any kind were found.

### 2.2 Keypoint ordering — remediation verified

**One** keypoint order across all seven stroke categories in all three splits, and it is
canonical COCO-17. The per-category ordering defect of the raw export is fixed in the
corpus used here. A test pins both the order and its mapping to the production
component's underscore names.

### 2.3 Visibility — the limitation, measured

**All 81,328 visibility flags are `v = 2`.** `v = 1` (occluded) and `v = 0` (unlabelled)
never occur. Consequently occlusion and visibility correctness are **NOT MEASURED**
anywhere in this report, and a test fails if a `v = 0` or `v = 1` ever appears — because
that would invalidate the caveat every section here rests on.

### 2.4 Leakage — **FOUND**, quantified, and excluded

Clip-id grouping says the splits are disjoint: **zero** clip overlap between any pair.
Exact SHA-256 duplicates spanning splits: **zero**.

Both of those are misleading.

> ### 24 cross-split pixel-level duplicate pairs exist.
> ### **None of them is byte-identical**, so a SHA-256 check finds nothing.

| | images | annotations | affected share |
|---|---|---|---|
| valid | 12 / 627 | 16 / 719 | **2.23 %** of annotations |
| test | 12 / 589 | 13 / 719 | **1.81 %** of annotations |

**How the duplicates were identified.** A 16×16 dHash *proposes* every pair within 16
bits; a **pixel comparison decides**. The measured MAE distribution is cleanly bimodal:

| pixel MAE | 0.0 | 0.1 | 0.5 | **gap** | 1.2 | 1.5 | 1.8 | 2.0+ |
|---|---|---|---|---|---|---|---|---|
| pairs | 19 | 4 | 1 | — | 2 | 2 | 1 | … |

The threshold (MAE ≤ 1.0 with ≤ 1 % of pixels differing by more than 8 levels) sits **in
the empty gap**, not at a round number.

**Why clip grouping cannot see this.** The same source frame was exported more than once
under different Roboflow filenames — `Screenshot-…-095857_png_jpg.rf.<hash>` in test
against `Screenshot-…-095857_png_png.rf.<hash>` in train — and in some cases under
corrupted names (`5-Mistakes-that-s-RUINING…` vs `5-Mistakes-thata-s-RUINING…`). All 24
files **are** present in `groups.json`; the corpus's own grouping assigns them to
different groups because that grouping is itself derived from those filenames. **A
filename-derived grouping structurally cannot detect a filename-variation leak.**

**Action taken.** All 24 affected evaluation images are excluded. Every headline number
in this report is leak-free. The contaminated figure is also reported (§2.5) rather than
merely asserted to be similar.

### 2.5 What the leak was actually worth

| metric | test leak-free | test contaminated | delta |
|---|---|---|---|
| AP | **0.6446** | 0.6430 | −0.0016 |
| AP50 | **0.7786** | 0.7770 | −0.0016 |
| PCK@0.10 | **0.8547** | 0.8530 | −0.0017 |
| median pixel error | **5.98** | 6.01 | +0.03 |

The leak **did not inflate** the metrics — the duplicated samples are marginally *harder*
than average. It was removed anyway: split validity is not a question of effect size, and
a contaminated test set cannot be defended by the fact that it happened not to matter.

---

## 3. Model integrity

| | |
|---|---|
| model | `usyd-community/vitpose-base-simple` |
| revision (pinned, honoured at load) | `a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45` |
| **weights SHA-256 before evaluation** | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` |
| **weights SHA-256 after evaluation** | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` |
| unchanged | **yes**, asserted by test |
| inference dtype | float16 |
| post-processing dtype | float32 |
| input | 256 × 192 |
| batch size | 4 |
| provenance allowlist | `["detected"]` |

**Inference parity:** the production `src.components.pose_estimator.PoseEstimator` is used
unmodified. There is no evaluation-only preprocessing path, no separate crop logic, and
no separate decoding — the evaluation measures the deployed component.

---

## 4. Primary metrics — frozen test, controlled (ground-truth) boxes

**705 persons scored of 706 evaluated** (coverage 0.999; one pose failed and is counted,
not dropped). 95 % CIs are percentile bootstrap **resampling clips, not keypoints** —
keypoints within a rally are strongly correlated and a keypoint-level bootstrap would
produce an interval several times too narrow.

| metric | frozen test | validation | note |
|---|---|---|---|
| **AP** | **0.6446** | 0.6790 | OKS, COCO sigmas, pycocotools |
| **AP50** | **0.7786** | 0.8123 | |
| **AP75** | **0.6823** | 0.7343 | |
| APM | 0.2065 | 0.2493 | **only 16 persons** — see below |
| APL | 0.6767 | 0.7063 | 687 persons; carries the result |
| **PCK@0.05** | **0.7174** | 0.7522 | 95 % CI [0.6527, 0.8407] |
| **PCK@0.10** | **0.8547** | 0.8716 | 95 % CI [0.8204, 0.9268] |
| **PCK@0.20** | **0.9272** | 0.9321 | 95 % CI [0.9114, 0.9595] |
| median pixel error | 5.98 px | 7.27 px | |
| median normalised error | 0.0269 | 0.0238 | |

**PCK normalisation, stated explicitly:** a keypoint is correct when its distance to the
ground truth is at most `alpha × max(bbox_width, bbox_height)`. The longer box side is
used (rather than the diagonal, sqrt(area), or a head segment) because this corpus has no
head annotation and a badminton box is strongly non-square — lunges are wide, jumps are
tall.

> **APM must not be read as a finding.** COCO splits medium/large by *area* at
> 96² = 9216 px². Badminton player boxes are far above that: **687 of 703 validation
> persons are COCO-large and only 16 are COCO-medium**. APM 0.2065 rests on those 16
> samples and is reported only for completeness.

Validation sits ~3.4 pp above test on AP. Both splits are 75 clip-disjoint groups; the
gap is consistent with between-split difficulty variation, and no threshold or policy was
tuned on either.

---

## 5. Per-keypoint results — frozen test, all 17

| # | keypoint | critical | median px | p90 px | PCK@0.05 | **PCK@0.10** | PCK@0.20 |
|---|---|---|---|---|---|---|---|
| 0 | nose | | 3.57 | 14.6 | 0.787 | 0.952 | 0.976 |
| 1 | left-eye | | 3.27 | 15.1 | 0.813 | 0.943 | 0.992 |
| 2 | right-eye | | 2.86 | 13.1 | 0.837 | 0.955 | 0.982 |
| 3 | left-ear | | 4.07 | 19.5 | 0.763 | 0.942 | 0.990 |
| 4 | right-ear | | 3.46 | 17.7 | 0.806 | 0.942 | 0.976 |
| 5 | **left-shoulder** | ★ | 6.42 | 27.7 | 0.760 | 0.853 | 0.969 |
| 6 | **right-shoulder** | ★ | 6.27 | 28.3 | 0.790 | 0.861 | 0.976 |
| 7 | **left-elbow** | ★ | 5.33 | 50.4 | 0.702 | 0.784 | 0.862 |
| 8 | **right-elbow** | ★ | 5.38 | 46.5 | 0.715 | 0.804 | 0.878 |
| 9 | **left-wrist** | ★ | 8.99 | **71.2** | 0.573 | **0.736** | 0.791 |
| 10 | **right-wrist** | ★ | 8.25 | **64.1** | 0.624 | **0.783** | 0.840 |
| 11 | **left-hip** | ★ | **10.41** | 29.4 | 0.555 | 0.836 | 0.963 |
| 12 | **right-hip** | ★ | **10.48** | 28.6 | 0.532 | 0.833 | 0.976 |
| 13 | **left-knee** | ★ | 5.03 | 42.6 | 0.757 | 0.838 | 0.913 |
| 14 | **right-knee** | ★ | 4.98 | 43.4 | 0.759 | 0.840 | 0.916 |
| 15 | **left-ankle** | ★ | 6.38 | 53.0 | 0.706 | 0.817 | 0.884 |
| 16 | **right-ankle** | ★ | 6.26 | 57.4 | 0.716 | 0.813 | 0.879 |

**Wrists are the worst keypoint in the set** — PCK@0.10 0.736 / 0.783 and a p90 error of
64–71 px. They are also the joint badminton analytics needs most. This is the single most
important number in the report and it is deliberately not averaged away.

**Hips have the largest median error (10.4 px) but recover to PCK@0.20 ≈ 0.97.** That
pattern — consistently offset, rarely wildly wrong — is characteristic of a *definitional*
difference in where the hip keypoint is placed between this corpus and COCO, not of a
localisation failure. Reported as measured; the cause is not established here.

**Face keypoints are excellent** (PCK@0.10 0.94–0.96) and contribute nothing to badminton
analytics. A global AP is buoyed by five such keypoints out of seventeen, which is exactly
why this table exists.

---

## 6. Player size analysis

Bucket edges are **derived from the TRAIN split only** — box-height percentiles 33 and 67,
giving **202.8 px** and **286.3 px** — and were fixed before any evaluation result was
seen. The train split is never evaluated, so the buckets cannot have been shaped by the
results they organise.

| bucket | persons (test) | PCK@0.10 | median px error |
|---|---|---|---|
| SMALL (< 202.8 px) | 327 | **0.8225** | 5.41 |
| MEDIUM (202.8–286.3) | 240 | **0.8949** | 5.68 |
| LARGE (> 286.3 px) | 138 | **0.8615** | 8.79 |

**Not monotone.** Small players are worst on PCK, as expected. But LARGE is *also* below
MEDIUM, while having the largest absolute error — large players are typically close to the
camera, in extended strokes, often partly out of frame, and the harder pose costs more
than the extra resolution buys.

---

## 7. Near / far court analysis

Regions come from the **validated court model's homography** — the ground-contact point
projected to court metres, split at the net (y = 6.70 m on the 13.40 m template). Region
is never inferred from box size or from accuracy, which would make the explanation and
the thing explained the same variable.

**Court geometry was available for 219 of 577 test images (38 %).** Most of this corpus is
stills, screenshots and close-ups from sources the court model has never seen; it declines
on those, and they are reported as UNKNOWN rather than assigned a region on a guess.

| region | persons | PCK@0.10 |
|---|---|---|
| **NEAR_COURT** | 151 | **0.8348** |
| **FAR_COURT** | 182 | **0.7654** |
| UNKNOWN (no valid court) | 372 | 0.9065 |

> **Far-court players are 6.9 pp worse than near-court.** Camera perspective has a
> measured effect on pose accuracy.

The UNKNOWN stratum scores highest, which is expected and not a finding about geometry:
those are predominantly large, centred, well-lit instructional stills — the easiest images
in the corpus, and the ones least likely to contain a recognisable court.

---

## 8. Left / right analysis

**Raw swap rate: 0.1451** over 3,963 evaluable pairs (test). That figure alone would be a
serious indictment of the model. It is not what is happening.

**The rate is near-uniform across all eight pairs** — eyes 0.125, ears 0.112, shoulders
0.108, elbows 0.101, wrists 0.109, hips 0.124, knees 0.120, ankles 0.123 (validation).
Genuine per-joint confusion is joint-specific: wrists and ankles confuse far more than
eyes. Uniformity across every pair points at whole *persons* being mirrored.

**Per-person swap counts are starkly bimodal** (validation, persons with ≥ 6 evaluable
pairs):

| swaps per person | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|
| persons | **439** | 11 | 9 | 1 | 1 | 1 | **41** | **5** |

439 persons with none, 46 with six or seven, 22 in between. **This is whole-person
mirroring, not per-joint confusion.**

**An independent test agrees.** Mirroring the ground-truth sides reduces error for
80 / 703 persons (11.4 %); for **63 (9.0 %)** the keypoints are accurate *only* after
mirroring and inaccurate before. On the frozen test the equivalent share is **13.5 %**.

**Sensitivity bound.** Scoring each person against the better of {GT as given, GT
mirrored} — an optimistic bound, never a headline:

| | strict (test) | side-agnostic bound | gap |
|---|---|---|---|
| PCK@0.05 | 0.7174 | 0.7789 | +6.2 pp |
| PCK@0.10 | 0.8547 | 0.9208 | +6.6 pp |
| PCK@0.20 | 0.9272 | 0.9636 | +3.6 pp |

So whole-person side disagreement accounts for **at most ~6.6 pp** of PCK@0.10.

### Which side is wrong?

**Not determinable from this corpus, and not claimed.** Two measurements constrain it:

- **It does not cluster by clip.** Of 23 validation clips with ≥ 3 persons, **zero** are
  ≥ 80 % mirrored; 16 have none and 7 are partial. A consistent annotator convention error
  would flip whole clips. It does not.
- **It varies four-fold by posture**: NetShot 0.200, Smash 0.181, Lift 0.090,
  ForeHand 0.084, Service 0.071, BackHand 0.069, **ReadyPosition 0.051**. It concentrates
  on twisted, extended, frequently back-facing strokes — exactly where anatomical
  left/right is genuinely ambiguous to a human annotator *and* to a model.

Visual inspection of the deterministic disagreement sheet is consistent with this: the
predicted skeletons trace the players' limbs correctly and the error lines cross
diagonally, i.e. keypoints are in the right *places* with the opposite *side* labels.

**The production consequence does not depend on resolving the attribution.** Whichever
side is at fault, a downstream consumer cannot rely on left/right identity for ~13 % of
players, and **confidence gives no warning** (0.884 on mirrored vs 0.895 on the rest).
Resolving it requires independent re-annotation of a sample, which does not exist.

---

## 9. Confidence calibration

Validation, PCK@0.10 by confidence bucket:

| bucket | keypoints | PCK@0.10 | median px error |
|---|---|---|---|
| 0.0–0.2 | 93 | **0.3118** | 41.78 |
| 0.2–0.4 | 70 | 0.5429 | 27.22 |
| 0.4–0.6 | 308 | 0.7110 | 19.06 |
| 0.6–0.8 | 1,015 | 0.8463 | 14.30 |
| 0.8–1.0 | 10,465 | **0.8859** | **6.40** |

> **Monotonic on both splits, and pinned by a test.** Accuracy rises with confidence at
> every step and median error falls 6.5×.

Keypoint confidence **is** usable as a quality signal by downstream analytics. Two caveats,
both measured: 88 % of keypoints land in the top bucket, so a threshold buys selectivity
only at the margin; and confidence does **not** detect the left/right disagreement of §8,
which is the one failure mode a consumer would most want flagged. No threshold is selected
here — that is a separate decision requiring its own evidence.

---

## 10. Error analysis

Rules were defined first, then counted, then compared. Median normalised error overall is
**0.0214** (validation).

| category (rule) | n | error | rest | **ratio** |
|---|---|---|---|---|
| another annotated player's box covers > 10 % of this one | 28 | 0.0364 | 0.0208 | **1.75** |
| a GT keypoint lies outside its own annotated box | 9 | 0.0313 | 0.0212 | **1.48** |
| COCO-medium area (< 9216 px²) | 16 | 0.0255 | 0.0212 | 1.20 |
| crop sharpness below p25 (Laplacian variance) | 176 | 0.0241 | 0.0207 | 1.17 |
| box height below p25 | 176 | 0.0230 | 0.0209 | 1.10 |
| mean keypoint confidence < 0.5 | **0** | — | 0.0214 | — |

**Player overlap is the strongest measured factor** (1.75×), but on only 28 persons —
reported with its sample size rather than as a headline.

**Blur and small size are real but weak** (1.17× and 1.10× on 176 persons each). Neither
is the dominant failure mode, and neither would have been distinguishable from noise
without the counts.

**No person in the validation split has mean confidence below 0.5.** The model is
confident essentially everywhere, which is consistent with §9's finding that 88 % of
keypoints sit in the top bucket and reinforces that confidence cannot be used to screen
whole persons.

---

## 11. Visual validation

Nine deterministic contact sheets per split in
`outputs/pose_accuracy/contact_sheets/`. Selection is by measured extremum over a list
sorted by `(metric, file_name, ann_id)` — no image was opened before it was chosen, and
re-running reproduces the same panels.

| sheet | rule |
|---|---|
| `01_best` | lowest median normalised error |
| `02_median` | evenly spaced by error, centre of the range |
| `03_worst` | highest median normalised error |
| `04_smallest` / `05_largest` | box-height extremes (far / near court) |
| `06_side_disagreement` | accurate only against mirrored ground truth |
| `07_overlap` | multiple annotated players, worst first |
| `08_smash` | Smash / Lift — extended, airborne postures |
| `09_low_confidence` | lowest mean keypoint confidence |

Drawing: **ground truth in green circles, prediction in magenta crosses**, and a red line
joining a prediction to its ground truth whenever the error exceeds PCK@0.10 — failures
are visible, not implied.

The worst-error sheet shows the highest-error case at **confidence 0.14** — the model
flagged it. Several other worst cases are frames with a second player, matching the
measured overlap effect.

---

## 12. End-to-end comparison

Arm B replaces ground-truth boxes with the **production person detector's** boxes, matched
to each ground-truth person at IoU ≥ 0.5.

> **Arm B can only score the persons the detector found, and the ones it misses are the
> hard ones.** Comparing B on its 645 survivors against A on all 705 would flatter the
> pipeline. The like-for-like row below restricts A to exactly the persons B could score.

| arm | persons | AP | PCK@0.10 |
|---|---|---|---|
| **A. controlled (GT boxes), all** | 705 | **0.6446** | **0.8547** |
| A. controlled, restricted to detector-matched | 645 | 0.6594 | 0.8637 |
| **B. end-to-end (detected boxes)** | 645 | **0.6622** | **0.8631** |

```
PURE_POSE_AP    = 0.6446   (705 persons, ground-truth boxes)
END_TO_END_AP   = 0.6622   (645 persons, detected boxes)
```

**On identical persons, box source makes essentially no difference** (AP 0.6594 → 0.6622;
PCK@0.10 0.8637 → 0.8631). The detector's boxes are, if anything, marginally *better* for
pose than this corpus's annotation boxes — plausibly because they are tighter and closer
to the box distribution ViTPose was trained on. **Box quality is not a bottleneck.**

The real end-to-end cost is coverage:

| | test | validation |
|---|---|---|
| GT persons evaluated | 706 | 703 |
| detector matched | 645 | 686 |
| **detector missed** | **61 (8.64 %)** | 17 (2.42 %) |
| mean IoU of matched boxes | 0.795 | 0.803 |

**8.64 % of ground-truth players receive no pose at all** in the end-to-end path, because
the person detector did not find them. That is a detection failure, not a ViTPose failure,
and it is counted separately rather than folded into either AP.

Note this corpus is stills, screenshots and clips from many sources — well outside the
person detector's validated video domain — so 8.64 % is a pessimistic bound for the
detector on real match video, where it is measured elsewhere at far higher recall.

---

## 13. Known limitations

1. **All ground-truth visibility flags are `v = 2`.** Occlusion and visibility correctness
   are **NOT MEASURED** and cannot be measured from this corpus. Nothing in this report
   claims otherwise, and a test enforces it.
2. **The corpus contains cross-split leakage** — 24 pixel-duplicate pairs invisible to both
   SHA-256 and clip grouping. Excluded here; measured impact ≤ 0.4 pp. **The corpus itself
   is still contaminated for anyone who uses it without this exclusion list**
   (`outputs/pose_accuracy/leaked_eval_images.json`).
3. **APM rests on 16 persons.** 687 of 703 are COCO-large. APM 0.2065 is not a usable
   finding.
4. **Court region covers only 38 % of test images.** The near/far result stands on 151 and
   182 persons; the remaining 372 are UNKNOWN.
5. **Left/right attribution is unresolved.** ~13.5 % of persons disagree with the ground
   truth on sides. Measurement shows it is whole-person and posture-linked, not
   clip-linked, but *which* side is correct needs independent re-annotation that does not
   exist.
6. **Domain mismatch.** This corpus is largely stills, instructional screenshots and
   short-form clips at mixed resolutions (640×360 to 1920×1080). It is **not** the
   broadcast/amateur match video the pipeline runs on. Accuracy on production video is
   **UNKNOWN** — there is no pose ground truth for those clips.
7. **Temporal stability is not evaluated here.** This corpus is unordered stills; jitter,
   flicker and cross-frame consistency require video ground truth.
8. **Two categories carry small samples**: player overlap (n = 28) and GT-keypoint-outside-
   box (n = 9). Directional only.

---

## 14. Production decision

> # `CONDITIONALLY_READY`

**Ready for**, on measured evidence:

- player position and court-space movement — hips PCK@0.20 0.96–0.98, ankles 0.88
- footwork envelope and gross stance — knees/ankles PCK@0.10 0.81–0.84
- confidence-gated consumption — calibration is monotonic and steep
- end-to-end deployment on found players — box quality costs nothing

**Not ready for**, on measured evidence:

- **anything keyed on left/right identity** — ~13.5 % whole-person disagreement,
  unflagged by confidence
- **precise wrist trajectory / stroke mechanics** — wrist PCK@0.10 0.736 / 0.783, p90
  error 64–71 px
- **far-court parity** — 6.9 pp below near-court
- **any occlusion-dependent claim** — NOT MEASURED, and unmeasurable from this corpus

**The conditions, in the order they would lift the status:**

1. **Resolve the left/right question** by independently re-annotating ~100 of the
   disagreeing persons. This single experiment decides whether §8 is a model defect or an
   annotation defect, and the answer changes what needs fixing.
2. **Create a small video-domain pose ground truth** from the actual production clips —
   the corpus evaluated here is not the deployment domain, and that gap is currently
   `UNKNOWN`.
3. **Treat wrist accuracy as the acceptance criterion** for any stroke-analysis feature,
   not global AP.

Pose remains **shipped disabled** (`pose.enabled: false`). Nothing in this evaluation
justifies enabling it by default, and nothing in it requires reverting the integration.

---

## Artefacts

```
src/eval/pose_dataset.py            corpus loading + independent audit
src/eval/pose_metrics.py            OKS AP, PCK, per-keypoint, swaps, calibration, CI
scripts/audit_pose_leakage.py       exhaustive cross-split duplicate check
scripts/eval_pose_accuracy.py       controlled + end-to-end evaluation
scripts/pose_error_analysis.py      swap clustering, area bands, failure categories
scripts/pose_contact_sheets.py      deterministic visual validation
src/tests/test_pose_evaluation.py   34 tests

outputs/pose_accuracy/
  dataset_audit.json                STEP 1, every recomputed count
  leakage_audit.json                24 duplicate pairs, MAE histogram, attribution
  leaked_eval_images.json           the exclusion list
  eval_valid.json                   validation, diagnostics
  eval_valid_e2e.json               validation, end-to-end + like-for-like
  eval_test.json                    FROZEN TEST
  eval_test_firstpass.json          first test pass, retained for the reproducibility test
  eval_test_contaminated.json       the same test WITH leaked images, for §2.5
  error_analysis_valid.json         swap clustering, area bands, failure categories
  contact_sheets/                   9 sheets per split
```

## Note on test-split discipline

Every diagnostic decision — size-bucket edges, the swap rule, the confidence bands, the
failure-category definitions, the leakage threshold — was made on **train or validation**.

**The frozen test was accessed twice**, and this is disclosed rather than smoothed over.
The first pass produced the primary numbers. It then became clear that arm B was being
scored on an easier subset than arm A, so a like-for-like view was added and the test
re-run. No model, threshold, policy or metric definition changed between the two passes —
only an additional reporting slice of the same deterministic predictions. **The second
pass reproduced the first exactly**, and a test asserts it
(`test_the_frozen_test_rerun_reproduced_the_first_pass`). A third run after a clip-parser
bug fix also reproduced the identical metrics, confirming the fix touched only grouping.
