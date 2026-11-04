# PERCEPTION PRODUCTION AUDIT

**Audit date:** 2026-10-08 · **READ-ONLY** · no model, threshold, config or test changed.

Scope: player detection, tracking inputs, shuttle, racket, court, pose. Tracking identity is
in `IDENTITY_PRODUCTION_AUDIT.md`.

---

## 0. Summary table

| Component | Class | Headline measured number | Biggest unmitigated risk |
|---|---|---|---|
| Court | **A** | median court error 7.15 / 5.90 cm; valid quads 98.7 / 100 % | validates on non-badminton (1 % football, 2 % real 1080p badminton) → **court validity is not a sport discriminator** |
| Player detection | **B** | recall is the bottleneck, ~30 % of frames | small / far / occluded players; no recall figure on broadcast framing |
| Racket | **B** | P 0.810 / R 0.613 / F1 0.698 | *"localises them poorly"*; box area varies 45× |
| Shuttle | **B** | P 0.728 / R 0.677 / F1 0.702 @ thr 0.55 | **7.1 % of detections sit inside a racket box**; confounder gate disabled |
| Pose | **B** | AP 0.6446, PCK@0.10 0.8547 | **wrists 0.736/0.783, p90 71.2 px; ~13.5 % mirrored, undetectable by confidence** |
| Shuttle temporal filter | **A** (disabled) | REJECTED_TEMPORAL fired 2× in 1926 frames | none — correct disable |
| Shuttle validity gate | **H** | NOT_MEASURED | the racket-head confounder is **unguarded in production** |

---

## 1. Player detection

| Item | Value | Source |
|---|---|---|
| Model | RF-DETR medium, resolution 768 | `src/components/detectors.py::PersonComponent` |
| Checkpoint | `runs/person_medium_768/checkpoint_best_total.pth` | exists on disk (verified) |
| SHA256 recorded | **NO** — no manifest pins it | `models/` contains no production checkpoint |
| Licence | in-house weights on CC BY 4.0 Roboflow data; **attribution required and not emitted** | `reports/production_data_provenance.md` §1 |
| Preprocess | `preprocess_detect()` shared with racket + shuttle | `rfdetr_backend.py`, imported from legacy `pipeline.py` |
| Confidence floor | **0.10** — an explicit override of `configs/tracking.yaml` | `config/unified_pipeline.yaml` `detector_overrides.person_min_confidence` |
| Track creation gate | `new_track_confidence_threshold: 0.70` | `configs/tracking.yaml` |
| NMS | via `pipeline.nms` | `rfdetr_backend.py:40` |
| Batch | chunk 8, FP16 | `runtime` |
| Frame sampling | `stride: 1` (no skipping) | `runtime.stride` |
| Tiling | none for person | — |

### What is measured

- Detection recovery lifts evidenced availability **85.4 % → 87.2 %**, and the 0.10 floor is
  what makes that possible: at 0.50 those boxes never reach ByteTrack's second association
  stage and recovery silently stops working.
- `PLAYER_TRACKING_PRODUCTION_REPORT.md`: *"Association is not the limit; recall is."*
  **~30 % of frames** lack a detection for a player who is on court.
- **35.7 % of reportable player records are Kalman PREDICTIONS** — the detector did not see
  that player on that frame. This is the single most important downstream caveat and the
  pipeline handles it correctly (pose refuses predicted boxes as a hard `ConfigError`;
  identity refuses them as evidence).

### What is NOT measured — gaps against the audit checklist

| Condition | Status |
|---|---|
| accuracy / recall on a labelled held-out person corpus | **UNKNOWN** — no person-detection mAP on production footage is published |
| false positives (spectators, officials, coaches) | mitigated by the court-association player filter, but **no FP rate is published**. `include_non_players: false` |
| small players | **UNKNOWN** |
| occlusion | `purity.occlusion_iou 0.50` exists in the identity layer; **no detection-level occlusion metric** |
| overlapping players | identity layer measures teammate confusion; detection-level **UNKNOWN** |
| camera angles / lighting | 4 clips (`video1_kff`, `video2_edwin`, `video4_allindia`, `video21_amateur`) + a non-badminton negative control. **No systematic angle/lighting sweep** |
| partial bodies | **UNKNOWN** |
| motion blur | **UNKNOWN** |
| doubles | identity IDF1 on doubles clips ranges **0.4089 – 1.0** — detection itself **UNKNOWN** |
| singles | identity IDF1 0.8618 / 0.9949 |
| camera cuts | **35 % of track births are within 12 frames of a cut**; 7 cuts in 60 s |

**Verdict: B — PRODUCTION READY WITH RISK.** The known-unknown is recall on footage unlike
the four validation clips. The pipeline degrades honestly (a missing player is absent, not
invented), which bounds the damage.

---

## 2. Tracking (mechanism; identity in the identity audit)

| Item | Value |
|---|---|
| Impl | `src/components/player_tracker.py::PlayerTrackerComponent` |
| Algorithm | ByteTrack two-stage association + Kalman prediction + low-confidence recovery |
| Ordering | one frame at a time, decode order — batching documented as corrupting every track |
| Cut handling | `feed_shot_boundary` runs **before** `update`; existing tracks are stranded in the previous shot and recovery is blocked across the cut |
| Provenance vocabulary | `high_confidence→detected`, `recovered_low_confidence→recovered`, `predicted→predicted` (one-way map, `perception_schema.py:36-41`) |

### Measured

| Metric | Value | Method |
|---|---|---|
| players → IDs in a continuous shot | **4 → 4, every shot** | manual |
| confirmed in-play ID switches | **0** | manual, frame-by-frame on every heuristic flag |
| heuristic-flagged switches | 2 — **both at shot boundaries**, both with court REJECTED (fit 303 cm / 339–445 cm) | heuristic + manual |
| lost episodes | 107 |
| tracks across 7 shot cuts | 26 |
| track births within 12 frames of a cut | **35 %** |
| **MOTA / IDF1 / HOTA** | **NOT COMPUTED** | *"No ground-truth track IDs exist for this footage"* |

### ID vocabulary separation — verified

`PRODUCTION_READINESS.json` gate 01 (`track_id_and_player_id_are_separate`) = **PASS**, with
evidence `test_player_identity_production.py p01-p05` (42 passed, 0 failed) and the published
five-field contract:

```
track_id, track_segment_id, player_id, player_identity_confidence, identity_state
(+ purity when present)
```

I independently confirmed the structural separation:

- the frame record carries **`local_track_id`** only (`_player_record`, `:1453`);
- `S.validate` hard-fails a non-null `global_player_id`;
- the identity post-pass writes `result["players"]` keyed by **`player_id`** and preserves
  the originals under **`track_players`** — the raw tracker output is **copied, not
  overwritten** (`src/components/player_identity.py` docstring + `copy` import);
- `Resolution.player_id(tid, frame, …)` maps **(track_id, frame) → player_id**, i.e. one
  `track_map` row per **SEGMENT**, which is what makes an impure track representable.

**No instance was found of `track_id` being used as `player_id`, or of raw tracking identity
being mutated in place.**

**Verdict: B.** The mechanism is sound and the ID contract is clean. The risk is that **no
standard MOT metric has ever been computed**, so claims like "0 ID switches" rest on manual
inspection of two clips.

---

## 3. Racket

| Item | Value |
|---|---|
| Model | RF-DETR medium, internal resolution **1152** |
| Checkpoint | `runs/racket_medium_1152/checkpoint_best_total.pth` (exists) |
| Threshold | **0.45** |
| `num_queries` | 20 · `max_detections` 20 |
| SHA256 / licence | not pinned; in-house on CC BY 4.0 data |

### Measured (`RACKET_SHUTTLE_PRODUCTION_VALIDATION_REPORT.md`)

| Metric | Value |
|---|---|
| frame-level precision | **0.8102** |
| recall | **0.6130** |
| F1 | **0.6979** |
| valid-split consistency | P 0.793 / R 0.601 / F1 0.684 |
| unseen night clip (manual) | **P 0.818** — 9 TP / 2 FP / 2 uncertain |
| mAP | **NOT COMPUTED** — the manual clips have no exhaustive labels |

### Findings carried forward

1. *"The racket detector finds rackets but localises them poorly."* At IoU 0.3 precision is
   materially higher than at stricter IoU — so the boxes are **present but imprecise**.
2. **Racket box area varies 45×** across the corpus. Consequence, stated in
   `config/unified_pipeline.yaml`: racket extent *"is not a stable unit"*, which is why the
   association layer's `racket_metric` is a calibrated choice rather than an assumption.
3. `#racket >= #person` on many frames; **1976 of 2773 detections are on multi-racket
   frames** — one-to-one constraints are a real constraint, not a formality.
4. **Measured racket recall is an upper bound on production recall** (report's own words).

### Not measured

Occlusion behaviour, interaction with the player at contact, racket-id stability across
frames (an upper bound of **0.114 flip-rate** is recorded only in the association layer's
decision lock).

**Verdict: B.** Safe for an observe-only layer; **not** safe as the geometric basis of a
contact or ownership claim — which is exactly why `racket_association` ships disabled.

---

## 4. Shuttle

| Item | Value |
|---|---|
| Model | RF-DETR medium, internal resolution **1024** |
| Checkpoint | `runs/shuttle_medium_1024/checkpoint_best_total.pth` (exists) |
| Tiling | **9 tiles** — `tile_origins(640, 256, 64)` → [0, 192, 384] per axis; `tile: 256`, `overlap: 64` |
| Threshold | **0.55** (promoted from 0.35) |
| `num_queries` | 10 · `nms_iou` 0.45 · `frames_per_batch` 1 · `keep_best_only: true` |
| Cost | **203–204 ms/frame — the single dominant stage** |

### Threshold promotion — method and result

Selected by best F1 on the **validation** split, then evaluated **once** on a held-out test
split of **1926 clip-disjoint frames** through the production 9-tile path:

| Metric | thr 0.35 | thr 0.55 |
|---|---|---|
| precision | 0.583 | **0.728** |
| recall | 0.723 | **0.677** (−4.6 pp, accepted) |
| F1 | 0.646 | **0.702** |
| FP / frame | 0.497 | **0.243** (~894 → ~437 per minute @ 30 fps) |

Thresholding is post-inference, so it costs nothing on the GPU. The documented default in
`src/config_validation.py::PRODUCTION_DEFAULTS` is also 0.55, so omitting the key cannot
revert production.

### Measured weaknesses

| Finding | Value |
|---|---|
| **tile → frame precision drop** | **0.777 → 0.583 (−19.4 pp)** while recall barely moves. Tile precision is optimistic by construction — 12.2× fewer background tiles |
| FP persistence | **81 % of shuttle false positives do not survive to the next frame** |
| **racket-head confounder** | **169 of 2384 detections (7.1 %) have their centre INSIDE a racket box** |
| unseen night clip | **precision 0.0** (0 TP / 1 FP) — a single decided detection, so the number is an n=1 observation, not a rate, but it is not reassuring |
| recall plateau | *"shuttle recall in this pipeline plateaus near 0.68, and is worse on broadcast framing"* (`scripts/analyse_video.py` stage note) |
| temporal motion filtering | **refuted by measurement** — TP and FP displacement distributions are indistinguishable (p50 10.81 vs 10.87; p99 498.63 vs 471.93) |

### The unguarded confounder — the most important perception risk

A racket head is small, bright and shuttle-coloured in this footage. When the detector fires
on one:

- the shuttle box sits **inside** the racket box,
- shuttle-to-racket gap = **0**,
- containment = **1.0**,
- which is **exactly the geometry a genuine contact produces**.

Measured consequence: **five false associations on the association layer's dev split were
all one incident of this kind, all scoring exactly 1.0.** No association threshold separates
them, because the geometry is identical.

The layer built to guard this — `shuttle_validity` — ships `enabled: false`, `action:
observe`, all three thresholds `null`, for stated and correct reasons: the confounder class
is labelled on ONE clip and is substantially ONE incident; only 5 of 8 labelled confounders
carry the needed motion evidence; the **frozen test contains ZERO labelled racket
confounders**; and one labelled confounder inside the tuning incident itself scores 0.0145.

**So the guard is honestly withheld, and the hazard is therefore live** for every downstream
layer that consumes shuttle-racket geometry — which in production means
`contact_detection`, `contact_event_segmentation` and `shot_feature_extraction`, all three
force-enabled. `contact_detection.confounder_guard.enabled: true` partially mitigates it,
but its `containment_min` and `max_relative_motion_norm` are **`null`/declared, not
calibrated**.

**Verdict: B for the detector, H for the confounder guard.** The detector's numbers are
honestly obtained and the threshold promotion is methodologically clean. The confounder is
the dominant correctness risk in the perception stack.

---

## 5. Court

| Item | Value |
|---|---|
| Model | learned **24-point** keypoint model |
| Checkpoint | `outputs/court_full/production_all_clips/model/best.pt` |
| Homography | **re-solved every frame** → pan/zoom compensated |
| Published direction | **IMAGE → COURT (metres)** only; the inverse is deliberately not published so no consumer guesses |
| Template | 6.1 × 6.7 m, origin at net × left sideline |
| Decoder | soft-argmax, **window 2**, selected on VALIDATION only and agreed by both folds |
| Manual calibration | `calibrate.py` exists and is **deliberately not wired in** — per-clip and static |
| `emit_keypoints` | `false` (doubles JSONL size, no consumer) |

### Measured (`COURT_PRODUCTION_VALIDATION_REPORT.md`, leave-one-segment-out, 2 folds)

| Metric | Fold 1 | Fold 2 |
|---|---|---|
| median court error | **7.15 cm** | **5.90 cm** |
| P90 court error | 9.33 cm | 7.48 cm |
| P95 court error | 10.67 cm | 8.40 cm |
| valid quadrilaterals | **98.7 %** | **100.0 %** |
| ordering errors | 3 | 0 |
| off-grid round-trip residual | 0.995 px (soft-argmax truncation) |

### Engineering quality worth recording

- A **+2 px decoder bug was proven model-free and fixed at source**, not compensated. Fold 2
  got *worse* after the fix, which revealed that the bug had been accidentally cancelling a
  real generalisation error — *"The bug was masking a real generalisation error."*
- Near-corner Y bias **−7.09 / −5.30 px**, correlation with edge distance **−0.840**;
  predicted half-truncated-Gaussian bias ~0.8σ = 6.4 px. *"Theory and measurement agree, so
  this is mechanism, not mystery."*
- **No correction offset was applied** — the residual bias flips sign between folds, so
  subtracting it would be fitting the test set. A simulation showing fold 1 → 91.3 % and
  fold 2 → 84.5 % all-4-under-5px is recorded as *evidence*, not shipped.
- Annotation noise is small (per-keypoint std 0.5–1.5 px), so most error is **bias, not
  label noise**.
- Reported geometry error is the **disagreement between predicted and GT homographies over a
  grid of court positions**, not a 4-point reprojection residual — which with 4
  correspondences would be identically zero and meaningless.

This is the strongest-validated component in the repository.

### The one serious caveat

Court validity was **measured as a sport discriminator and it failed**: it validated on
**1 % of football frames and 2 % of real 1080p broadcast badminton frames**. The previous
system *"accepted geometrically valid quadrilaterals that were not the court — including one
drawn across a football pitch."*

Two consequences:

1. The sport must be **operator-declared** and is never inferred — correctly implemented
   (`domain_declaration`, `domain_sport` + `domain_declared` both required, negative control
   proving a hardcoded BADMINTON publishes court positions for footballers).
2. **2 % validation on real broadcast badminton** means that on broadcast footage the
   homography is unavailable on the large majority of frames, so every court-metre metric
   (distance in m, court speed in m/s, coverage, heatmap) is unavailable or thin on exactly
   the footage a commercial user is most likely to upload. This is a **product-scope** risk,
   not a model defect.

**Verdict: A.** Validated, honest, and the failure mode is declared rather than hidden.

---

## 6. Pose

| Item | Value |
|---|---|
| Model | `usyd-community/vitpose-base-simple` |
| Revision | **pinned** `a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45` |
| Weight SHA256 | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` — recorded **in a YAML comment**, not programmatically verified at load |
| Licence | **NOT VERIFIED** (`reports/production_data_provenance.md` §2) |
| Batch | 4 (1 is measurably slower, t=2.79; 2/4/8 indistinguishable) |
| `num_experts` | 1 — pinned so ViTPose+ MoE variants cannot be selected by accident |
| Keypoints | 17, validated as **exactly 17 finite** at the schema boundary |
| Cost | +16.37 ms/frame pooled (11.84 ms/posed player, 1.38 players/frame); VRAM 1938.5 → 2116.4 MB |

### Provenance policy — the load-bearing setting

| Provenance | Posed? | Rationale |
|---|---|---|
| `detected` | yes | — |
| `recovered` | yes, **capped at MEDIUM** with `RECOVERED_PROVENANCE_CAP` | measured: PCK@0.10 **0.848** vs 0.883 for stage-1 boxes — a 3.5 pp gap against a 5 pp bar, but only **24 persons** and bootstrap 95 % CI on the gap **[−0.077, 0.171]** does not exclude a larger gap |
| `predicted` | **NEVER — `predicted: true` is a hard `ConfigError`** | 35.7 % of reportable records are Kalman predictions; posing them would emit 17 plausible coordinates for an observation that never happened |

### Measured accuracy (`POSE_ACCURACY_VALIDATION_REPORT.md`, 706 persons evaluated)

| Metric | Value |
|---|---|
| AP | **0.6446** · AP50 0.7786 · AP75 0.6823 |
| PCK@0.05 | 0.7174 — CI [0.6527, 0.8407] |
| **PCK@0.10** | **0.8547** — CI [0.8204, 0.9268] |
| PCK@0.20 | 0.9272 |
| coverage | **0.999** (705 / 706; one failure counted) |
| confidence calibration | **strongly and monotonically calibrated** — PCK@0.10 rises 0.31 → 0.89 across confidence bins |

### The three measured defects that constrain the whole product

1. **Wrists are the weakest joint and the most badminton-critical one.**
   PCK@0.10 **0.736 (left) / 0.783 (right)** vs 0.94–0.96 for face keypoints. Left-wrist
   median error 8.99 px but **p90 71.2 px**. Roughly **one wrist in four** is outside a
   10 %-of-box tolerance.
2. **~13.5 % of persons are whole-person left/right MIRRORED**, and **pose confidence does
   not separate them** (0.883 vs 0.895). There is therefore **no validated method to
   establish physical sides** from this model.
3. **Far-court players are measurably worse than near-court**: PCK@0.10 **0.765** vs higher
   near-court.

### How the gate enforces those defects — this is done correctly

`src/schemas/perception_schema.py::_validate_quality` **hard-fails at the boundary** if:

- `quality.left_right_reliable is not False` → *"no validated method establishes physical
  sides from this model"*;
- `quality.occlusion_measured is not False` → *"every ground-truth visibility flag in the
  evaluation corpus is v=2, so occlusion correctness has never been measured"*;
- a non-graded pose carries any `reliable_features`;
- `quality.court_distance` is not one of the permitted values — near/far is published **only
  from a validated homography** and is otherwise UNKNOWN.

And `pose_quality.ALWAYS_RESTRICTED` contains **`shuttle_contact_determination` and
`wrist_trajectory` at every quality level, including HIGH**. So the already-shipped pose
policy **forbids exactly the feature a contact layer would most want** — which is why
`contact_detection.evidence.pose_support` is always `null` with provenance
`NOT_PERMITTED`, and the schema rejects any other value.

A LOW-quality pose publishes its status and reasons but **withholds the keypoints**
(`output.low_quality_pose: false`), so a consumer cannot accidentally use a skeleton the
gate rejected.

### Player association

Poses are **index-aligned to `reported`** and additive — a pose failure degrades the pose
field only, and no player can disappear because their crop failed. Temporal smoothing is
**not applied** (none found), so pose is per-frame.

**Verdict: B — PRODUCTION READY WITH RISK.** The model is mediocre on the joints that matter
most, and the repository *knows this and has encoded it as a hard refusal* rather than a
caveat. That is the correct engineering response. The residual risk is that any future
feature wanting wrist precision is blocked, which is a product-capability ceiling, not a
correctness bug.

---

## 7. Cross-cutting perception risks

| # | Risk | Severity | Evidence |
|---|---|---|---|
| P-1 | **Racket-head shuttle confounder is unguarded in production.** 7.1 % of shuttle detections sit inside a racket box and produce containment 1.0 / gap 0.0 — identical to a real contact | **P1** | `config/unified_pipeline.yaml` shuttle_validity + contact blocks; 5 dev false associations all scoring 1.0 |
| P-2 | **`shot_boundary` failure is silent and consequential.** `_guard` fallback `(False, 0.0)` makes a real cut invisible, and the tracker then carries tracks across it | **P1** | `unified_pipeline.py:672-675` |
| P-3 | **`person` detector failure produces `players: []`**, indistinguishable from an empty court except via the `player_status` diagnostic, which the UI does not surface per-frame | **P1** | `unified_pipeline.py:485-487` |
| P-4 | **No MOT metric has ever been computed** (MOTA/IDF1/HOTA) because no GT track ids exist | **P1** | `PLAYER_TRACKING_PRODUCTION_REPORT.md` §11 |
| P-5 | **Court validates on 2 % of real 1080p broadcast badminton** → court-metre analytics are largely unavailable on realistic input | **P1** | `COURT_PRODUCTION_VALIDATION_REPORT.md`; `player_performance_analytics` domain note |
| P-6 | **No checkpoint SHA256 is verified at load** for person/racket/shuttle/court. Hashes exist for the stroke checkpoint and the pose weights (in a comment) only | **P1** | `models/` empty of production checkpoints; no manifest |
| P-7 | **ViTPose licence NOT VERIFIED** | **P1** | `reports/production_data_provenance.md` §2 |
| P-8 | **CC BY 4.0 attribution required for all four Roboflow datasets and emitted nowhere in the product** | **P1** | same, §1 |
| P-9 | Shuttle inference is **203 ms/frame = 65 % of the frame budget**, and batching was measured to buy 5 % at double the VRAM (negative at 4) | **P2** | `PRODUCTION_FULL_STACK_BENCHMARK.json`; shuttle block comments |
| P-10 | Validation breadth is **4 clips + 1 negative control**. No systematic sweep over angle, lighting, resolution, blur, doubles, partial bodies | **P2** | benchmark clip list |
| P-11 | `pipeline.py` (legacy) is a **production import** for `as_list/nms/tile_origins/unpack` | **P3** | `rfdetr_backend.py:40` |

---

## 8. What perception gets right

Recorded because an audit that only lists faults misrepresents the system:

- Every threshold carries its **selection provenance** and the split it was selected on.
- **Negative results are retained and acted on** — the shuttle temporal filter and the
  appearance ReID were both measured, both failed, and both ship disabled with the numbers
  in the config file.
- **Absence is never zero.** A court that did not validate publishes no homography; a
  missing shuttle is `null`; an unmeasured quantity is UNAVAILABLE.
- **Provenance is enforced, not documented.** A Kalman prediction cannot be posed, cannot be
  identity evidence, and cannot carry a detector confidence — each enforced by a raise.
- **Failure isolation is observable**: counts and first-traceback per component reach the
  manifest and the result document.
- The pose quality gate **restricts the features the model cannot support**, permanently,
  at the schema boundary.

---

*End of perception audit.*
