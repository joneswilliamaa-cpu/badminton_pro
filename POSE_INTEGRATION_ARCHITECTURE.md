# Player Pose Estimation — Integration Architecture (STEP 1–2)

**No production code has been changed.** This document is the audit, the integration
design, the model evidence, the risks and the validation plan. Implementation begins at
STEP 5 and only after this is agreed.

Probe artefacts: `outputs/pose/step1_compatibility_probe.json`,
`outputs/pose/step1_vitpose_probe.json`.

---

## 0. What the audit found that changes the plan

Four findings, in order of how much they affect the design:

1. **43–75 % of player records are Kalman *predictions*, not detections.** Running pose on
   them would manufacture skeleton evidence from a box with no observation behind it.
   This is the single biggest design decision and it is addressed in §6.
2. **Real COCO-17 pose ground truth already exists in this repository** —
   `dataset_clean/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco`, 4,784
   annotations, already clip-grouped into disjoint 368/75/75 splits. Quantitative AP /
   PCK validation is possible. **But every visibility flag is `v=2`** (§11.3), which
   constrains what can be validated.
3. **No pose library is installed** (`mmpose`, `ultralytics`, `rtmlib`, `onnxruntime`:
   all absent). Two backends are reachable without new heavy dependencies:
   `transformers.VitPoseForPoseEstimation` (already installed, 5.14.1) and
   `torchvision.keypointrcnn` (weights already in the local cache). Both were probed (§4).
4. **Player boxes are 125–760 px tall** — unlike the 7 px shuttle, players are comfortably
   resolvable. Pose is not facing the resolution problem that dominated the shuttle work.

---

## 1. Existing pipeline — audited interfaces

### 1.1 The frame loop

`src/unified_pipeline.py:run()` iterates `reader.chunks(self.chunk)` (chunk = 8). Inside
one chunk:

| order | stage | granularity | timed as |
|---|---|---|---|
| 1 | `preprocess_detect` → 640×640 RGB | **chunk** | `preprocess_detect` |
| 2 | `court.preprocess` + `court.detect_chunk` | **chunk** | `preprocess_court`, `court_inference` |
| 3 | `person.detect_chunk(small, frame_wh)` | **chunk** | `person_inference` |
| 4 | `racket.detect_chunk` | **chunk** | `racket_inference` |
| 5 | `shuttle.detect_chunk` (9 tiles) | **chunk** | `shuttle_inference` |
| 6 | `_process_one(...)` per frame | **per frame, sequential** | see below |

`_process_one` is sequential **because the tracker is stateful**. Inside it:

| order | step | timed as |
|---|---|---|
| 1 | shot boundary | `shot_boundary` |
| 2 | `tracker.update(...)` + recovery | `tracker_update` |
| 3 | `tracker.filter_players(...)` | `player_filter` |
| 4 | `tracker.observe_continuity(...)` | `continuity_observe` |
| 5 | **assemble** — court record, **player records**, racket, shuttle, `S.validate` | `assemble_validate` |

### 1.2 The exact object pose must attach to

`src/unified_pipeline.py:_process_one`, step 5:

```python
players = [self._player_record(t, court_frame, court_valid)
           for t in self.tracker.reportable(tracks, include_np)]
```

`reportable()` returns tracker `Track` objects in CONFIRMED or LOST state, minus those the
court actively classified as non-players. `_player_record(t, ...)` converts one `Track`
into one schema dict via `S.make_player(...)`.

**This list comprehension is the integration point.** Everything pose needs is in scope
there: the `Track` (carrying `track_id`, `bbox`, `detection_source`), the frame, and the
court.

### 1.3 Coordinate spaces — the chain that must not be got wrong

There are **four** spaces in this pipeline and only one of them is correct for output:

| space | size | who lives here |
|---|---|---|
| **SOURCE** | native video, e.g. 1280×720 / 1920×1080 | `fr.image`, **all published boxes**, court homography input |
| NET | 640×640 (anisotropic stretch) | detector input, `preprocess_detect` output |
| TILE | 256×256 crops of NET | shuttle only |
| MODEL | 1024 / 1152 / 768 | inside `RFDETR.predict()` |

Verified: `PersonDetector.detect_batch` multiplies boxes by `sx, sy = W/NET, H/NET`
before constructing `Detection`, so **tracker boxes are already in SOURCE pixels**, and
`fr.image` is the untouched SOURCE frame.

**Consequence: pose needs no coordinate gymnastics on the input side.** The crop comes
straight from `fr.image[y1:y2, x1:x2]` using the published bbox. A fifth space is
introduced — POSE_CROP (256×192) — and §7 defines the one mapping back out of it.

### 1.4 Schema contract

`src/schemas/perception_schema.py`, `SCHEMA_VERSION = "1.0"`.
`validate()` enforces, among other things:

- top-level keys `video_id, frame_index, timestamp_seconds, court, players, rackets, shuttle, system, diagnostics`
- `global_player_id` must be `None`
- no duplicate `local_track_id` in a frame
- player bbox = 4 finite numbers, non-degenerate
- **no `court_position` when `court.valid` is false**
- a `predicted` player must carry no detector confidence
- `_clean()` maps every non-finite float to `None`, `_bbox()` rounds to 2 dp

The precedent for additive extension already exists: the shuttle temporal filter added
keys to `shuttle` and put the frame-level decision under `system.shuttle_temporal`,
specifically so the top-level key set stayed unchanged. **Pose will follow that
precedent** (§5).

### 1.5 Failure isolation that already exists

`_guard(component, fn, fallback)` records the exception in `ComponentFailure`, returns the
fallback and lets the frame continue; `isolate_component_failures: true` in config.
Component statuses flow into `diagnostics`. **Pose reuses this mechanism — it does not
invent a second one.**

### 1.6 Measured baseline the pose module must not damage

| | value |
|---|---|
| total pipeline | 283.5 ms/frame @1280×720, 300.7 ms @720×1280 |
| shuttle stage | 208–210 ms/frame (**69 % of total**) |
| peak VRAM, all four models resident | **1,938 MB of 12,288 MB** |
| end-to-end | 3.31–3.52 FPS |
| test suite | **251 passing** |

---

## 2. Players per frame and box size — measured, not assumed

From four existing production runs (`outputs/perception/*.jsonl`, 1,560 frames):

| clip | players/frame mean | max | distribution |
|---|---|---|---|
| 21__Video | 2.27 | 4 | 0:2, 1:50, 2:128, 3:104, 4:16 |
| EDWIN_JOY | **3.56** | 5 | 2:33, 3:190, 4:369, 5:5 |
| KFF_Singapore | 3.12 | **6** | 2:117, 3:130, 4:83, 6:28 |
| Pixel_6_Night | 1.73 | 4 | 1:109, 2:160, 3:25, 4:4 |

Player bbox height in SOURCE pixels: **p10 125–227, p50 203–760, p90 352–1001.**

Two consequences:

- **A batch of 4–8 covers essentially every frame.** Batch candidates 1/2/4/8 will be
  benchmarked (STEP 10 of the brief) but the measured distribution already says the
  useful range is small.
- **Far players are large enough to pose.** The p10 box is 125 px tall against a 256 px
  model input — upsampling, not downsampling. This is the opposite of the shuttle problem.

### The provenance split — the number that drives §6

| clip | detected | recovered | **predicted** | predicted share |
|---|---|---|---|---|
| 21__Video | 357 | 31 | 294 | **43 %** |
| EDWIN_JOY | 1,727 | 254 | 157 | 7 % |
| KFF_Singapore | 721 | 47 | 356 | **32 %** |
| Pixel_6_Night | 131 | 1 | 388 | **75 %** |

---

## 3. Where pose goes — the integration point in detail

```
                      ┌─────────────── chunk-level, batched on GPU ───────────────┐
VideoReader ─► preprocess ─► court ─► person ─► racket ─► shuttle
                      └──────────────────────────────────────────────────────────┘
                                            │
                      ┌───────────── per-frame, sequential (tracker is stateful) ──┐
                      │  shot_boundary                                             │
                      │        ▼                                                   │
                      │  tracker.update  ──►  filter_players  ──►  continuity      │
                      │        ▼                                                   │
                      │  reportable(tracks)  ── list[Track], SOURCE-pixel bboxes    │
                      │        ▼                                                   │
                      │  ╔══════════════════════════════════════════════════════╗  │
                      │  ║  NEW: PoseComponent.estimate_frame(fr.image, tracks) ║  │
                      │  ║    crop ─► batch ─► ViTPose ─► remap ─► quality gate ║  │
                      │  ╚══════════════════════════════════════════════════════╝  │
                      │        ▼                                                   │
                      │  _player_record(t, court, valid, pose=poses[t.track_id])   │
                      │        ▼                                                   │
                      │  make_frame_record ─► S.validate ─► JSONL                  │
                      └────────────────────────────────────────────────────────────┘
```

**Pose runs after `reportable()` and before `_player_record()`, inside the existing
per-frame block.** It is batched *within one frame* (2–6 players), not across the chunk.

Why not batch across the chunk: the tracker is sequential and its output for frame *k+1*
does not exist while frame *k* is being assembled. Batching across the chunk would require
either a second pass over the chunk (holding 8 decoded SOURCE frames and re-entering the
loop) or moving pose out of the per-frame block and re-associating by track id afterwards.
Both add a synchronisation surface for **2–6 crops**, which the probe already runs in
11.3 ms. **The measured player count does not justify the restructuring risk.** This is
recorded as a decision, and the chunk-level variant will be benchmarked as an alternative
in STEP 16 rather than assumed away.

### Files that will change (all additive)

| file | change |
|---|---|
| `src/components/pose_estimator.py` | **new** — `PoseComponent`, crop/batch/remap/quality |
| `src/schemas/perception_schema.py` | `make_pose()`, `make_keypoint()`, pose branch in `validate()`, `POSE_STATUSES` |
| `src/unified_pipeline.py` | construct `PoseComponent`; one `_guard`ed call; pass `pose=` to `_player_record` |
| `config/unified_pipeline.yaml` | new `pose:` block, `enabled: false` until validated |
| `src/components/renderer.py` | optional skeleton drawing, behind `draw_pose` |
| `src/tests/test_pose_*.py` | **new** |

**No change to** court, person, tracker, recovery, provenance, continuity, racket,
shuttle, the shuttle threshold, JSONL streaming, or any existing schema field.

---

## 4. Model selection — probed, not assumed

All four candidates were run in **this venv on this GPU** with real frames and
player-sized boxes.

| backend | loads? | ms / 4 players | ms / player | VRAM | params | takes external boxes? |
|---|---|---|---|---|---|---|
| **ViTPose-base-simple, fp16** | **yes** | **11.26** | **2.82** | **231 MB** | 85.9 M | **yes** |
| ViTPose-base-simple, fp32 | yes | 25.97 | 6.49 | 413 MB | 85.9 M | yes |
| ViTPose-plus-small, fp16 | yes | 18.97 | 4.74 | 98 MB | 33.1 M | yes, + `dataset_index` |
| ViTPose-plus-small, fp32 | yes | 16.48 | 4.12 | 186 MB | 33.1 M | yes, + `dataset_index` |
| torchvision KeypointRCNN | yes | — (126.7 ms **whole frame**) | — | **4,248 MB** | ~59 M | **no** |

### Recommendation: **ViTPose-base-simple, fp16, top-down**

| criterion | evidence |
|---|---|
| uses existing player boxes | native top-down; the HF processor takes `boxes=[[x,y,w,h], …]` |
| **no second person detector** | satisfied. KeypointRCNN is disqualified on this alone — it carries its own RPN |
| latency | **11.26 ms for 4 players = 3.8 % on top of a 300 ms pipeline** |
| VRAM | **+231 MB on 1,938 MB used of 12,288 MB** |
| batched inference | yes, one forward for all players in the frame |
| far players | 256×192 input vs a p10 box of 125 px — upsampling |
| environment | `transformers` 5.14.1 already installed; **no new dependency** |
| keypoints | COCO-17, matching the repository's ground truth exactly |

**Why not ViTPose-plus-small** despite being 2.6× smaller: it is a mixture-of-experts model
requiring a `dataset_index` argument, and it measured *slower* than base-simple at fp16
(18.97 vs 11.26 ms) — the MoE routing costs more than the parameter saving buys. VRAM is
not the binding constraint here; 10 GB is free.

**Why not RTMPose / YOLO-Pose:** both require a new dependency stack (`mmpose`+`mmcv`, or
`ultralytics`) into a version-pinned venv that backs four validated checkpoints. RTMPose is
genuinely a strong production choice and would likely be faster still, but it is **not
justified at a measured 3.8 % overhead**. Recorded as a revisit trigger: if pose ever
becomes a bottleneck, RTMPose via ONNX Runtime is the first thing to try.

### Two compatibility gotchas found by the probe

1. **fp16 heatmaps break the HF post-processor** — `post_process_pose_estimation` goes
   through numpy and raises `array type dtype('float16') not supported`. Fix: cast
   `outputs.heatmaps = outputs.heatmaps.float()` before post-processing. fp16 is kept for
   the forward pass, where the speed is.
2. **ViTPose-plus requires `dataset_index`** or it raises `ValueError: dataset_index must
   be provided when using multiple experts`.

Both will be pinned by tests so a version bump surfaces as a failure, not a silent fallback.

---

## 5. Canonical keypoint schema and the additive record

**COCO-17**, in the order the repository's own ground truth already uses (unified by
`remediate.py`, which remaps every source category onto one canonical joint order):

```
0 nose        1 left_eye      2 right_eye     3 left_ear      4 right_ear
5 left_shoulder   6 right_shoulder   7 left_elbow   8 right_elbow
9 left_wrist     10 right_wrist     11 left_hip    12 right_hip
13 left_knee     14 right_knee      15 left_ankle  16 right_ankle
```

This covers every landmark the brief requires. Note the corpus uses hyphens
(`left-shoulder`); the schema will publish underscores and a test will pin the mapping.

```jsonc
"pose": {
  "status": "POSE_VALID",              // POSE_VALID | POSE_LOW_CONFIDENCE | POSE_PARTIAL
                                       // | POSE_INVALID | POSE_SKIPPED_PREDICTED_BOX
                                       // | POSE_FAILED | POSE_DISABLED
  "model": "usyd-community/vitpose-base-simple",
  "keypoint_standard": "COCO-17",
  "coordinate_space": "source_frame_pixels",
  "keypoints": [
    {"name": "left_shoulder", "x": 123.4, "y": 456.7, "confidence": 0.92, "visible": true}
    // ... always 17 entries, in canonical order, or null when status has no pose
  ],
  "quality": {
    "visible_keypoints": 15,
    "mean_confidence": 0.81,
    "torso_visible": true,
    "lower_body_visible": true,
    "left_right_consistent": true,
    "clipped": false,
    "clipped_keypoints": 0,
    "non_finite_keypoints": 0
  }
}
```

Rules, mirroring the existing schema's conventions:

- `x`/`y` in **SOURCE frame pixels**, rounded 2 dp. Crop coordinates are never published.
- Non-finite → `null` via the existing `_clean()`. **A keypoint entry always exists**;
  its `x`/`y`/`confidence` may be `null`. That keeps the array length fixed at 17 for
  every consumer.
- When there is no pose at all, `"keypoints": null` and `"quality": null`, with `status`
  saying why — exactly the shape the brief specifies.
- `players[].pose` is a **new key inside an existing object**. The top-level key set is
  unchanged, so `validate()`'s existing assertions and every existing test still hold.

**Backward compatibility:** old consumers read `players[i]["bbox"]`, `["provenance"]`,
`["court_position"]` and ignore unknown keys. `SCHEMA_VERSION` stays `"1.0"` **only if**
the additive-key policy is deemed non-breaking; if it is bumped to `"1.1"` the existing
tests asserting `"1.0"` would fail, which would violate "existing tests must keep
passing". **Recommendation: keep `"1.0"`, add `pose_schema_version` inside the pose block.**
Flagging this explicitly because it is a judgement call the user may want to overrule.

---

## 6. Track ↔ pose association, and the Kalman problem

### The association is structural, not a matching step

```
Track (track_id, bbox in SOURCE px, detection_source)
    └─► crop index i in the per-frame batch      ← i is the ONLY link
            └─► ViTPose output row i
                    └─► pose attached to that same Track's record
```

The batch is built by enumerating `reportable(tracks)` **in order**, and the output row
index is the list index. There is no nearest-neighbour step, no IoU re-matching, no second
identity system. A test will scramble box order and assert the poses follow their tracks.

### The Kalman-predicted box — the biggest correctness risk

**43 %, 32 % and 75 % of player records on three of four measured clips are
`provenance: "predicted"`** — a Kalman extrapolation with *no detection this frame*. The
schema already enforces that such a record carries **no detector confidence**, and the
project has a standing rule that *a Kalman prediction is not detector evidence*.

Running pose on a predicted box would:
- produce a full skeleton with real-looking confidences for a player the detector did not
  see this frame;
- place it at an extrapolated location that may have drifted;
- on the night clip, do this for **three quarters of all player records**.

**Proposed default: pose runs only on `detected` and `recovered` provenance.**
A predicted box gets:

```jsonc
"pose": {"status": "POSE_SKIPPED_PREDICTED_BOX", "keypoints": null, "quality": null}
```

Configurable via `pose.provenance_allowlist: [detected, recovered]`. This is consistent
with how the pipeline already treats predicted boxes, it removes a class of fabricated
evidence, and it cuts pose cost by 7–75 % depending on the clip.

**This is a recommendation, not a decision I will make silently.** The alternative —
posing predicted boxes and flagging them — is defensible if a downstream consumer wants
continuous skeletons. It will be measured in STEP 13 (do predicted-box poses actually
degrade?) rather than argued.

### Other association rules

- Pose failure **never** removes a player. The record is emitted with an explicit status.
- **Court failure does not block pose.** Pose depends on `fr.image` and the bbox only;
  it has no homography dependency. A frame with `court.valid: false` still gets poses.
- Non-player tracks (`is_player: false`) are excluded from pose by the same
  `reportable()` filter the record list already uses — no separate policy.

---

## 7. Coordinate remapping

The HF processor expands each box to the model's 4:3 aspect, crops, resizes to 256×192 and
records the affine parameters; `post_process_pose_estimation(outputs, boxes=…)` inverts it
and returns SOURCE-frame coordinates directly. The probe confirmed sane output
(`kp0_xy ≈ [450.7, 223.3]` on a 1280×720 frame).

**The processor's inverse will not be trusted blindly.** Two independent checks:

1. **Synthetic round-trip test** — place a keypoint at a known SOURCE position, run the
   forward transform, invert, assert recovery within 1 px. Pinned as a unit test.
2. **Clipping detection** — a box touching the frame edge produces a padded crop; any
   keypoint landing in the padded region is counted in `quality.clipped_keypoints`
   rather than silently reported as a real position.

---

## 8. Pose quality gate — design now, thresholds later

The brief forbids invented thresholds, so this section defines the **measurements** and
the **derivation procedure**; the numbers come from the validation split in STEP 8.

Measured per pose:

| signal | definition |
|---|---|
| `visible_keypoints` | count with confidence ≥ `kp_conf_min` |
| `mean_confidence` | mean over visible keypoints |
| `torso_visible` | both shoulders **and** both hips visible |
| `lower_body_visible` | both knees **and** both ankles visible |
| `left_right_consistent` | shoulder-width and hip-width plausible vs box width; no L/R crossing beyond tolerance |
| `clipped` | any keypoint in crop padding or outside the SOURCE frame |
| `non_finite_keypoints` | count of NaN/Inf before `_clean()` nulls them |

Status assignment, ordered and mutually exclusive:

```
POSE_INVALID          non_finite > 0, or visible_keypoints < min_valid_kp
POSE_PARTIAL          torso not visible, or lower body not visible
POSE_LOW_CONFIDENCE   mean_confidence < mean_conf_min
POSE_VALID            everything else
```

**Threshold derivation (STEP 8, on the VALIDATION split only):**
`kp_conf_min`, `min_valid_kp` and `mean_conf_min` will be read off the measured confidence
distribution against ground-truth-correct keypoints — specifically, the confidence at which
PCK@0.2 separation between correct and incorrect keypoints is maximised. Every threshold
lands in `config/unified_pipeline.yaml`, is documented with the distribution that produced
it, and is covered by a test.

---

## 9. Failure isolation

| case | required behaviour | mechanism |
|---|---|---|
| court invalid | tracking and pose continue | pose has no court dependency |
| pose invalid for one player | player record kept, status explicit | quality gate |
| pose model raises | frame continues, error recorded | existing `_guard("pose", …)` |
| **GPU OOM** | catch `torch.cuda.OutOfMemoryError`, empty cache, retry once at batch 1, then mark all poses `POSE_FAILED` for the frame | new, pose-local |
| pose disabled | **byte-identical output to today** | `enabled: false` → the `pose` key is omitted entirely, not set to null |
| model fails to load | pipeline starts without pose, status `POSE_DISABLED`, recorded in the manifest | constructor guard |

The disabled-parity requirement is strong and will be tested by running the pipeline with
pose off and diffing the JSONL against a pre-pose run — the same technique used for the
shuttle-checkpoint regression.

---

## 10. Validation plan

### 10.1 Ground truth — it exists, and its splits are already clean

`dataset_clean/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco`

| split | images | annotations | groups | role |
|---|---|---|---|---|
| train | 2,941 | 3,346 | 368 | **unused** — nothing is being trained |
| **valid** | 627 | 719 | 75 | threshold derivation, model selection |
| **frozen test** | 589 | 719 | 75 | one pass, confirmation only |
| **unseen video** | `runs/*.mp4`, `outputs/perception/*.jsonl` | — | — | no GT; manual audit only |

**Group disjointness verified: train∩valid = 0, train∩test = 0, valid∩test = 0** across
518 groups. All 17 keypoints present on every annotation; the per-category keypoint-order
defect in the raw Roboflow export was already fixed by `remediate.py`.

### 10.2 What can be measured quantitatively

On valid and frozen test, using GT boxes as the top-down input:
**AP, AP50, AP75 (OKS via pycocotools), PCK@0.1 / @0.2, per-keypoint error**, plus
per-keypoint breakdown for wrists and ankles specifically.

### 10.3 What cannot, and why

- **Occlusion behaviour cannot be validated against this GT.** Every one of the 81,328
  visibility flags is `v=2`. The annotators placed all 17 points regardless of whether the
  joint was actually visible, so `v=1` (occluded) and `v=0` (unlabelled) never occur. OKS
  will therefore score guessed-through-occlusion points as if they were visible ground
  truth, and the schema's `visible` field **has no ground truth to be validated against**.
  It will be reported as `MANUALLY AUDITED`, never as `MEASURED`.
- **The GT corpus is not this pipeline's video.** It is a separate Roboflow corpus at mixed
  resolutions (640×360, 1920×1080, 1280×720, 416×416 …). It measures the *model* on
  badminton imagery; it does **not** measure the *end-to-end pipeline path*
  (tracker box → crop → pose). Those are different claims and will be reported separately.
- **Pose quality on tracker-derived boxes** has no GT at all and will be manually audited
  on deterministic samples from pipeline output.

### 10.4 Manual audit protocol (the brief's §15 list)

Deterministic, evenly-spaced samples from pipeline output, rendered as contact sheets,
labelled blind to the quality gate's verdict — the same protocol used for the shuttle
audits, including the lesson that **the sheet must not colour-code the answer**:

wrist correctness · ankle correctness · left/right correctness · near vs far player ·
occlusion behaviour · fast motion · lunges · jumps · overhead strokes · doubles ·
different camera angles · different lighting.

Reported strictly as **MEASURED / MANUALLY AUDITED / UNKNOWN**, with
"pose visually plausible" kept separate from "pose quantitatively validated".

### 10.5 Temporal stability (STEP 13) — measure before smoothing

Raw only, no smoothing: per-keypoint inter-frame displacement, confidence stability,
left/right flip rate, missing-keypoint run length, jitter while the **court position** is
near-stationary (the court homography gives a movement reference the pixel domain does not).
Smoothing is evaluated **only if** jitter is separable from real movement, and must
demonstrate no lag on fast strokes before it can ship.

---

## 11. Risk register

| # | risk | severity | mitigation |
|---|---|---|---|
| **R1** | Pose on Kalman-predicted boxes fabricates evidence for up to 75 % of records | **high** | §6 allowlist, default `detected`+`recovered`; measured in STEP 13 |
| **R2** | GT has no occlusion labels (all `v=2`) → occlusion claims unfalsifiable | **high** | never report occlusion as MEASURED; manual audit only |
| **R3** | GT corpus ≠ pipeline video → model AP overstates end-to-end quality | **high** | report the two separately; never merge them into one headline number |
| **R4** | Pose runs inside the sequential per-frame block; a slow pose stalls the loop | medium | batch within frame (2–6 crops, 11.3 ms measured); benchmark the chunk-level alternative |
| **R5** | fp16 heatmaps break HF post-processing | medium | cast to fp32 before post-process; pinned by test |
| **R6** | Adding `pose` to player records changes JSONL size and may break a strict consumer | medium | key omitted entirely when disabled; `SCHEMA_VERSION` unchanged; parity test |
| **R7** | Model weights are downloaded from HuggingFace at first use | medium | pin the revision, record the file hash in the manifest, verify on load |
| **R8** | GPU OOM with all five models resident | low | +231 MB on 1,938 of 12,288 MB; explicit OOM path anyway |
| **R9** | Quality-gate thresholds overfit to the validation split | medium | derive on valid, confirm once on frozen test, report both |
| **R10** | Left/right flips on a symmetric badminton stance corrupt footwork analysis downstream | medium | `left_right_consistent` in the gate; flip rate measured in STEP 13 |

---

## 12. Test plan (the brief's §16, mapped)

| # | requirement | test |
|---|---|---|
| 1 | pose schema validity | `validate()` accepts a well-formed pose, rejects malformed |
| 2 | no NaN / Infinity | non-finite keypoints → `null`, counted in quality |
| 3 | source-frame coordinate mapping | synthetic round-trip within 1 px |
| 4 | track↔pose association | scrambled box order, poses follow their tracks |
| 5 | pose failure isolation | model raises → frame completes, players intact |
| 6 | invalid pose handling | explicit status, player never dropped |
| 7 | **disabled-pose parity** | JSONL byte-identical to a pre-pose run |
| 8 | batching consistency | batch 1 vs 4 produce identical keypoints |
| 9 | deterministic serialization | same input → same bytes |
| 10 | court-invalid behaviour | `court.valid: false` still yields poses |
| 11 | missing player behaviour | zero players → no pose call, no crash |
| 12 | L/R keypoint schema consistency | canonical order, hyphen→underscore map pinned |
| 13 | pose quality gate | each status reachable, ordered, mutually exclusive |
| 14 | debug mode does not alter JSONL | render on/off produces identical records |

Plus, from this audit: fp16 post-processing guard, HF revision pin, OOM fallback,
provenance allowlist, and the existing 251 tests unchanged.

---

## 13. Proposed order of work, and what I am not doing yet

**Next (STEP 3–4):** a real benchmark of ViTPose-base-simple at batch 1/2/4/8 on pipeline
frames, and the frozen keypoint-schema module. Then implementation STEP 5–11, validation
12–17, and `POSE_PRODUCTION_VALIDATION_REPORT.md` at STEP 18.

**Not doing, per the brief:** stroke detection, stance classification, jump detection,
footwork analysis, racket-hand association, shuttle-player association. The schema above
carries wrists, ankles, hips and shoulders in SOURCE coordinates alongside the existing
`court_position`, which is what those modules will need — but none of them is built here.

**Not doing without your say-so:** enabling pose in production config (it ships
`enabled: false` until the validation report exists), and posing Kalman-predicted boxes.

### Two decisions I would like confirmed before STEP 5

1. **Skip pose on `predicted` boxes by default?** My recommendation is yes (§6). It affects
   7–75 % of player records depending on the clip, so it is the difference between "pose
   for every player row" and "pose only where a detector actually saw someone".
2. **Keep `SCHEMA_VERSION` at `"1.0"` with an additive `pose` key?** Bumping it to `"1.1"`
   would be more honest about the change but would break existing tests that assert
   `"1.0"`, which the brief forbids (§5).

I will proceed on the recommended defaults if you would rather not decide now — both are
config-level and reversible.
