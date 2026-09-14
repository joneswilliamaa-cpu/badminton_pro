# POSE QUALITY GATE — STEP 1: AUDIT OF THE EXISTING POSE DATA FLOW

Traced before any production behaviour was modified. Every claim below is either read off
the source at the line cited or measured; nothing is asserted from the previous reports
without re-checking it.

Scope: `src/components/pose_estimator.py`, `src/unified_pipeline.py`,
`src/schemas/perception_schema.py`, `config/unified_pipeline.yaml`.

---

## 1. The path a pose takes, end to end

```
VideoReader.chunks(8)
  └─ frame.image                                    BGR uint8, SOURCE resolution
     │
     ├─ tracker.update(...)                         ONE FRAME AT A TIME (stateful)
     │     └─ Track.bbox                            SOURCE pixels, xyxy
     │        Track.detection_source ∈ {high_confidence, recovered_low_confidence,
     │                                  predicted}
     │
     └─ tracker.reportable(tracks, include_non_players)
           └─ reported[i]                           the ONLY input to pose

unified_pipeline._pose_for(reported, fr, court_pos)
  ├─ boxes = [t.bbox for t in reported]             no box is created here
  ├─ provs = [TRACKER_PROVENANCE[t.detection_source]]  → detected / recovered / predicted
  └─ self._guard("pose", …)                         a raise degrades pose ONLY

PoseEstimator.estimate_frame(frame_bgr, boxes_xyxy, provenances)
  ├─ out = [PoseResult(None, FAIL_INFERENCE)] * n   one slot per input box, up front
  ├─ per box:  eligible(prov)?      no → SKIP_PROVENANCE
  │            box_is_usable(box)?  no → SKIP_DEGENERATE_BOX
  │            else                    → keep.append(i)        ← indices carried explicitly
  ├─ cv2.cvtColor(BGR → RGB)
  ├─ processor(rgb, boxes=[xywh])   → pixel_values (N, 3, 256, 192)
  ├─ .half()                        → FP16 forward, chunked at batch_size = 4
  ├─ out.heatmaps.float()           ← THE FP16 → FP32 BOUNDARY
  ├─ post_process_pose_estimation   → inverse affine, back to SOURCE pixels
  └─ _validate(entry, frame_wh)     → 17 finite points inside [-w, 2w] × [-h, 2h], or None

perception_schema.make_player(..., pose=…)
  └─ validate(rec) → _validate_pose(...)             raises rather than publishing
```

**Index alignment is the safety property.** `out` is allocated at full length before any
filtering, and the surviving indices travel in `keep` rather than being reconstructed by
matching afterwards. `out[i]` therefore belongs to the track that supplied
`boxes_xyxy[i]`, always ([pose_estimator.py:272-340](src/components/pose_estimator.py#L272-L340)).
If the model returns a different number of results than were sent, the whole frame's poses
are discarded rather than assigned positionally — misassignment would hand one player
another player's body, which is worse than no pose.

---

## 2. Verification of each item the brief asked about

### 2.1 Source pixel coordinate conventions — CORRECT

Input boxes and output keypoints are both SOURCE VIDEO PIXELS. The HF processor encodes
each box as (center, scale) and inverts that affine transform during post-processing, so
no coordinate maths is duplicated in this repository. That inversion is verified by a
translation-equivariance test rather than assumed
(`test_pose_estimator.test_keypoints_are_in_source_image_coordinates`).

Every coordinate space in the pipeline, for the record:

| space | used by | note |
|---|---|---|
| SOURCE video pixels | `bbox`, pose `keypoints`, `foot_image_xy` | what reaches JSON |
| NET 640×640 | person / racket detectors | never leaves the detector |
| TILE 256 (overlap 64) | shuttle | 9 tiles |
| MODEL 1024 | shuttle detector internal | |
| POSE_CROP 256×192 | ViTPose | inverted before publication |
| COURT metres | `court_position` | image → court homography |

### 2.2 Keypoint ordering — CORRECT, and two vocabularies exist

The component publishes canonical COCO-17 with **underscores**
(`COCO17_KEYPOINT_NAMES`, [pose_estimator.py:52](src/components/pose_estimator.py#L52)).
The evaluation corpus declares the same order with **hyphens** (`COCO17_HYPHEN`).
`to_component_names()` is the single place the two meet and a test pins the mapping, so a
rename on either side fails loudly instead of silently permuting joints. The order is
published in the run manifest, so no consumer has to guess it.

### 2.3 Crop-to-frame coordinate transform — CORRECT, with a loose sanity bound

`_validate` rejects a skeleton whose points fall outside `[-w, 2w] × [-h, 2h]`. The bound
is deliberately loose because a real skeleton may extrapolate a limb just past a frame
edge and clipping that would be fabricating a coordinate. It catches only a catastrophic
affine inversion.

**Gap found.** A bound of one frame width is far looser than a catastrophic failure needs.
A skeleton collapsed onto a single point, or one displaced by half a frame, passes
`_validate` untouched. This is one of the gaps the quality gate's geometry checks close,
with bounds derived from the ground truth rather than from the frame size — and on the
frozen test those checks fired 3 times, on poses `_validate` had accepted.

### 2.4 FP16 → FP32 post-processing — CORRECT, and load-bearing

The transformer runs in FP16. `post_process_pose_estimation` is numpy-based and raises
`TypeError: array type dtype('float16') not supported`, so the heatmaps — and **only** the
heatmaps — are cast at `out.heatmaps.float()`
([pose_estimator.py:233](src/components/pose_estimator.py#L233)). FP16 is not disabled to
work around this. Measured on real crops in the benchmark task: max keypoint movement
across batch sizes 0.099 px, 0% of keypoints moved more than 2 px.

### 2.5 Confidence representation — **DEFECT IN THE DOCUMENTATION, NOT IN THE CODE**

`confidence` is the model's own **heatmap peak value**. It is *not* a probability and it
is *not* bounded by 1.

Measured over the 11,951 validation keypoints:

| | value |
|---|---|
| minimum | 0.0101 |
| maximum | **1.1504** |
| keypoints above 1.0 | **812 / 11,951 = 6.79%** |
| persons with at least one | **437 / 703 = 62.2%** |

Nothing breaks — the schema requires only that the value be finite — but a consumer that
assumed `[0, 1]` and, say, multiplied confidences into a likelihood would be wrong on two
thirds of players. This audit is the first place that range is written down. The quality
gate does **not** clamp it, because clamping would fabricate a number; it documents it and
uses it only for ordering, never as a probability.

### 2.6 Provenance handling — CORRECT, and it is the whole point

`TRACKER_PROVENANCE` maps the tracker's vocabulary to the schema's, one way, explicitly,
so a rename on either side is a test failure rather than a silent relabel.
`estimate_frame` consults `provenance_allowlist` **before** the box ever enters a batch.
The rule is then enforced a second time at the serialisation boundary in `_validate_pose`,
so a config change or a future caller cannot route around it.

Measured share of reportable records that are Kalman predictions: **35.7% pooled**, 7%–75%
by clip. Posing them would emit seventeen plausible coordinates for a player the detector
never saw.

### 2.7 Behaviour on invalid court frames — CORRECT, and deliberately so

Pose does **not** consult court validity. Players are still reported when the court fails —
roughly two thirds of measured production frames — and gating pose on the court would
silently delete pose from exactly those frames. Pinned by
`test_pose_integration_contract.test_court_failure_does_not_suppress_pose`.

Court geometry enters the new gate only as the `NEAR` / `FAR` / `UNKNOWN` flag, and its
absence yields `UNKNOWN`, never a guess.

### 2.8 Behaviour when pose inference fails — CORRECT at the component, **THIN AT THE RECORD**

Three layers, all working:

1. inside `estimate_frame`, a batch-level exception degrades only that frame's poses;
2. `_guard("pose", …)` in the pipeline catches a component-level raise, counts it, keeps
   the first traceback, and sets `pose_status: failed`;
3. no per-frame state exists anywhere, so a failed frame cannot yield the previous frame's
   skeleton.

**Gap found.** At the *record* level all four outcomes — never eligible, degenerate box,
inference failed, invalid output — collapse to the same `pose: null`. A consumer reading
one player cannot tell "the system chose not to look" from "it looked and failed". That is
precisely the distinction STEP 2 asks for, and it is why the gated form is an object even
when there is no skeleton.

---

## 3. Bugs found

**One, in code I wrote for this task, not in the pre-existing pipeline.** The gate's first
implementation graded a skeleton containing a non-finite coordinate instead of rejecting
it: `pose_features` returns `None` for any non-finite derived value, so the geometry check
abstained, confidence graded normally, and `to_record()` would have published `NaN` — which
is not valid JSON. `PoseEstimator._validate` already rejects non-finite output so nothing
in production could reach it, but the gate is the last thing between a skeleton and the
file. Fixed with `_all_finite`, which degrades to `MISSING` / `POSE_INFERENCE_FAILED`;
pinned by `test_invalid_coordinates_are_rejected_safely_7` across x, y, confidence, all
three non-finite values, and degenerate boxes.

**No correctness bug was found in the pre-existing pose flow.** Nothing in the person
detector, ByteTrack, court model, racket model, shuttle model or the trained pose weights
was modified.

---

## 4. Gaps this audit hands to the quality gate

| # | gap | closed by |
|---|---|---|
| 1 | absence and failure are indistinguishable at the record | five-state `status`, `attempted` |
| 2 | `_validate`'s bound is a frame width — a collapsed skeleton passes | geometry checks calibrated on train ground truth |
| 3 | nothing tells a consumer which parts of a skeleton are trustworthy | `reliable_features` / `restricted_features` |
| 4 | `confidence` looks like a probability and is not | documented; used for ordering only |
| 5 | left/right labels look authoritative and are wrong ~13.5% of the time | `left_right_reliable: false`, enforced in the schema |
| 6 | no way to say "measured, but not good enough to use" | `LOW` + withheld keypoints + reason codes |

---

## 5. What was NOT changed

Per the brief, and verified by the A/B regression in
[POSE_QUALITY_GATE_VALIDATION_REPORT.md](POSE_QUALITY_GATE_VALIDATION_REPORT.md):

person detector · ByteTrack · detection recovery · detection provenance · player filter ·
court model and homography validation · racket detector · shuttle detector · shuttle
production threshold 0.55 · JSONL streaming · existing schema fields · existing
checkpoints · existing tests.

`SCHEMA_VERSION` remains `"1.0"`. The player-level key set and the top-level record key set
are unchanged; everything the gate adds lives inside the existing `pose` value.
