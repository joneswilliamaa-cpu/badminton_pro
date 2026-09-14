# POSE QUALITY GATE — PRODUCTION DECISION

# `PROMOTE_POSE`

`config/unified_pipeline.yaml` → `pose.enabled: true`, `pose.quality_gate.enabled: true`.

Evidence: [POSE_QUALITY_GATE_VALIDATION_REPORT.md](POSE_QUALITY_GATE_VALIDATION_REPORT.md)
· audit: [POSE_QUALITY_GATE_AUDIT.md](POSE_QUALITY_GATE_AUDIT.md) · thresholds:
`pose_quality_thresholds.json`

---

## The one result the decision rests on

A quality gate that cannot separate quality is decorative metadata. On the **leak-free
frozen test**, evaluated once with the policy already locked:

| quality | n | PCK@0.10 | 95% CI (clip bootstrap) | AP | median error |
|---|---|---|---|---|---|
| **HIGH** | 358 | **0.9004** | [0.8528, 0.9337] | 0.7597 | 4.92 px |
| **MEDIUM** | 326 | **0.8156** | [0.7918, 0.9363] | 0.5092 | 7.07 px |
| **LOW** | 21 | **0.6835** | [0.5540, 0.8981] | 0.4865 | 9.69 px |

Separation **+21.7 pp**, strictly monotone, and monotone on AP as well. Thresholds were
selected on the validation split alone, and every bucket landed within half a percentage
point of where validation put it (HIGH −0.28 pp, MEDIUM +0.08 pp, LOW +0.44 pp). The labels
mean the same thing on data they were not chosen against.

---

## Acceptance criteria

| # | criterion | result | evidence |
|---|---|---|---|
| C1 | leak-free frozen test evaluation completed | **PASS** | 706 persons, 12 leaked images excluded, one locked-policy pass |
| C2 | thresholds selected only from validation | **PASS** | `decision_lock.selection_split = "valid"`; `_forbid_test` makes the test split unreachable from the calibration script; the loader refuses any unlocked or test-selected file |
| C3 | HIGH meaningfully better than LOW | **PASS** | +21.7 pp, monotone, all buckets ≥ 21 persons |
| C4 | no pose on PREDICTED players | **PASS** | 0 across 4 clips / 630 frames; enforced at the estimator, the schema and the config (`predicted: true` is a hard `ConfigError`) |
| C5 | no stale pose across frames | **PASS** | 0 repeated identical skeletons per track; the gate holds no per-frame state |
| C6 | pose failure cannot crash the pipeline | **PASS** | injected-failure arm produced every frame and every player on all 4 clips |
| C7 | no NaN or Infinity in JSONL | **PASS** | `assert_no_nan` on every record + token scan; a non-finite-coordinate bug was found and fixed |
| C8 | existing perception outputs unchanged | **PASS** | field-by-field record diff, 4 clips, identical apart from `pose` and `pose_status`; no unexpected key at any level |
| C9 | pose weights SHA-256 unchanged | **PASS** | `85375373…4fdf` before and after evaluation |
| C10 | all existing 263 tests pass | **PASS** | 263/263, none modified |
| C11 | new quality-gate tests pass | **PASS** | 51/51 — **314 total** |
| C12 | latency and VRAM within the production budget | **PASS (qualified)** | see below |
| C13 | wrist analytics explicitly restricted | **PASS** | restricted at every level; `capabilities()` cannot even see wrist confidence |
| C14 | left/right analytics explicitly restricted | **PASS** | `left_right_reliable: false` always, and the schema raises if set true |
| C15 | occlusion robustness not claimed | **PASS** | `occlusion_measured: false` always, schema-enforced |
| C16 | unknown court geometry stays UNKNOWN | **PASS** | derived only from a validated homography; image y never used |
| C17 | production behaviour reproducible | **PASS** | byte-identical repeat runs; frozen test reproduced exactly across two passes |

### C12, stated honestly

**VRAM is unambiguous.** 1938.5 MB → **2116.4 MB** (+177.9), identical at every
configuration and on every clip, reproducing the earlier pose benchmark to the decimal. The
gate itself allocates no GPU memory.

**Latency has no declared numeric budget** — none has ever been set for this pipeline, so
"within budget" cannot be checked against a number. What can be stated is the measurement:

| | 720p | 1080p |
|---|---|---|
| baseline | 275.3 ms/frame | 301.2–303.7 |
| pose | **+34.5** | **+22.7 to +34.3** |
| of which, enabling `recovered` | **+5.7** (paired measurement, same clip) | — |
| the quality gate itself | **0.46** (p50 0.41, p95 0.75) | 0.23–0.41 |

Pose costs 7.5–12.5% of frame time and scales with posed players per frame, not with
resolution. The gate is under 0.15% — its end-to-end delta changes sign across clips
(+2.79, −3.77, −3.03), i.e. it is below the between-process noise floor, so the stage timer
is the only defensible figure. **This is a cost, not a verdict; if a throughput target
exists that this breaches, that is an operator decision and the numbers above are what it
should be made on.**

---

## What is being promoted, precisely

**Enabled:** pose on `detected` and `recovered` players, quality gate on, LOW-quality
keypoints withheld, quality metadata published.

**Permitted at HIGH:** player position · player movement · court coverage · lower-body
geometry · footwork envelope · fine footwork · torso posture.
**Permitted at MEDIUM:** player position · player movement · court coverage · lower-body
geometry.
**Permitted at LOW / MISSING / NOT_ATTEMPTED:** nothing.

**Every permitted feature is side-agnostic**, and that is enforced by a test, not by
convention. A mirrored skeleton holds the right *set* of joint positions with the labels
exchanged, so a set-based quantity survives it; anything attributing a position to a named
side does not.

**Restricted at every level, including HIGH:** wrist trajectory · left/right identity ·
racket-hand identity · forehand/backhand classification · shuttle-contact determination ·
occlusion reasoning.

---

## Three limitations a reader should not miss

**1. HIGH does not mean correct.** Per-person confidence is a *coarse* filter. For the 88
validation persons with PCK below 0.5, mean confidence was 0.900 against 0.912 for
everyone else — AUC 0.55, and 0.32 for the most catastrophic failures, i.e. worse than
chance. The gate buys a real 21.7 pp separation between its ends and still lets a
substantial share of bad poses into HIGH. It cannot see the dominant per-person failure,
which is whole-person mirroring, and it does not claim to.

**2. Near/far pose accuracy is NOT ESTABLISHED, and this corrects the previous report.**
The near/far labels on this corpus fail a basic perspective check in *both* splits — the
"FAR" group's boxes are *larger* than the "NEAR" group's (validation 365.8 vs 200.4 px;
test 215.7 vs 175.0 px) — and each split's labels come almost entirely from one clip. The
previous report's conclusion that *"far court is 6.9 pp worse than near"* used this same
derivation and **is not supported**. No court-distance cap could be calibrated; the gate
publishes `court_distance` as metadata and a warning reason and builds no policy on it.

**3. `recovered` rests on 24 persons.** The pre-declared rule passed on point estimates
(band PCK 0.848 vs stage-1 0.883, gap 0.035 against a 0.05 bar; corroborated at 0.873 vs
0.863 on the frozen test), but the bootstrap 95% CI on the gap is **[−0.077, +0.171]** — the
bar sits inside it. The MEDIUM cap is the response: a weak detection never supports a HIGH
claim, and every such pose carries `RECOVERED_PROVENANCE_CAP`.

---

## Recorded configuration

```yaml
pose:
  enabled: true
  model: usyd-community/vitpose-base-simple
  revision: a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45
  batch_size: 4
  provenance:   {detected: true, recovered: true, predicted: false}
  quality_gate: {enabled: true, thresholds_file: pose_quality_thresholds.json,
                 recovered_max_status: MEDIUM}
  output:       {low_quality_pose: false, include_quality_metadata: true}
  num_experts: 1
```

```json
"confidence": {"high_mean": 0.873, "high_critical_lower_body": 0.832,
               "high_minimum": 0.482, "medium_mean": 0.611,
               "medium_critical_lower_body": 0.622, "wrist_usable_minimum": 0.74},
"geometry":   {"min_keypoint_span_norm": 0.2304, "min_torso_length_norm": 0.0079,
               "max_outside_box_norm": 0.2786},
"court":      {"far_max_status": null, "net_y_m": 6.70}
```

| artefact | SHA-256 |
|---|---|
| pose weights `model.safetensors` | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` |

Unchanged by this task: person detector · ByteTrack · detection recovery · detection
provenance · player filter · court model and homography validation · racket detector ·
shuttle detector · **shuttle threshold 0.55** · JSONL streaming · every existing schema
field · `SCHEMA_VERSION "1.0"` · every existing test.

Regression parity verified: 630 frames across four clips, every field except the additive
`pose` key and the `pose_status` diagnostic identical to a pose-disabled run.

---

## What must happen before the restrictions are lifted

Not as follow-up wishes — as the specific evidence each restriction is waiting on.

| restriction | what would lift it |
|---|---|
| left/right identity | independent re-annotation of the ~95 disagreeing persons, to settle whether the model or the corpus is mirrored |
| wrist trajectory | wrist accuracy measured against a video-domain ground truth, with p90 error as the acceptance criterion rather than PCK |
| near/far court policy | court-distance labels from broadcast video, where the court model is in-domain, that pass the perspective check |
| occlusion reasoning | a corpus with real v=0 / v=1 visibility flags; the current one is entirely v=2 |
| `recovered` at HIGH | a provenance-labelled video ground truth large enough to narrow the [−0.077, +0.171] interval |

**Stroke classification and badminton biomechanics remain out of scope.** The features they
need — racket hand, forehand/backhand, wrist trajectory, shuttle contact — are exactly the
ones this gate restricts at every quality level.
