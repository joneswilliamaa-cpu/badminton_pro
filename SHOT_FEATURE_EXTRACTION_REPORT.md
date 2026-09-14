# SHOT FEATURE EXTRACTION

## 1. Production decision

```
SHOT_FEATURE_EXTRACTION : READY_FOR_MEASUREMENT
PRODUCTION              : DO_NOT_SHIP_ENABLED
```

## 2. IMPLEMENTED / MEASURED / VALIDATED / NOT_MEASURED / PROMOTED / RESTRICTED

| category | content |
|---|---|
| **IMPLEMENTED** | the extractor, its config resolver, its schema validator, its pipeline wiring, seven feature families, four-state degradation, bounded buffers, fail-closed extraction and full provenance |
| **MEASURED** | ARM A/B/C **PASS**, determinism **PASS**, soak **54,000 frames / 0.449 MB drift**, stage cost, negative control **PASS** |
| **VALIDATED** | **nothing.** No feature has been checked against any ground truth, because none exists |
| **NOT_MEASURED** | feature accuracy, predictive value, contact correctness, attribution correctness |
| **PROMOTED** | **nothing.** The layer ships disabled with every calibrated parameter null, and no upstream layer was enabled to make it work |
| **RESTRICTED** | `left_arm_velocity` · `right_arm_velocity` · `left_wrist_trajectory` · `right_wrist_trajectory` · `racket_hand` · `handedness` · `stroke_side` — never computed, named in the record with the tag `NOT_RELIABLE_LEFT_RIGHT` |

## 3. The distinction the layer exists to preserve

**MEASURED GEOMETRY is not VALIDATED SHOT EVIDENCE.**

A shuttle-to-racket gap of zero is a *distance of zero*. The repository has a documented failure where the shuttle detector fires on a racket head and produces an association score of exactly 1.0, indistinguishable from a true contact. So `shuttle_containment` reads 1.0 in both cases, `contact_evidence_status` reads `MEASURED` — meaning *the distance was measured* — and there is no `confirmed_contact` key, no code path that adds one, and a schema check that refuses a record containing one.

## 4. Four states, never collapsed to null

| state | meaning |
|---|---|
| `MEASURED` | computed from observations |
| `MISSING` | the observation was never made |
| `UNAVAILABLE` | the input exists but its own status forbids using it |
| `AMBIGUOUS` | the evidence was weighed and did not settle |
| `NOT_VALIDATED` | computable, and its meaning is unproven |

A cell in any state but `MEASURED` carries `value: null`, and the schema **refuses** a non-measured cell that still holds a number — that is precisely how an imputed value gets consumed as an observation.

## 5. Degradation is per feature, never per event

| upstream state | what is withheld | what survives |
|---|---|---|
| `CONTACT_UNAVAILABLE` | everything | nothing — status `UNAVAILABLE` |
| `CONTACT_EVENT_AMBIGUOUS` | nothing extra | all side-agnostic geometry |
| `ATTRIBUTION_UNAVAILABLE` | player and pose features | temporal, motion, shuttle and racket geometry |
| `ATTRIBUTION_AMBIGUOUS` | player features, marked `AMBIGUOUS` | everything else |
| `POSE_LOW` | every pose feature, **not imputed** | player box geometry |
| `COURT_INVALID` | every metric court feature and every `metric_value` | all pixel-space features |
| shuttle absent | motion and contact geometry | racket and player geometry |
| racket absent | racket and contact geometry | motion and player geometry |

An event is never rejected because one optional feature is missing.

## 6. Units are declared, never implied

Every feature carries its own unit: `pixels` · `pixels_per_second` · `pixels_per_second_squared` · `degrees` · `frames` · `seconds` · `meters` · `meters_per_second` · `ratio` · `count` · `hertz`, or an explicit null. A metric value appears **beside** a pixel value and never instead of it — the pixel measurement is what was observed and the metre value is what a homography says it means, and only one of those survives a bad homography.

## 7. Temporal windows are seconds, not frames

The window is `pre_window_seconds` and `post_window_seconds`, converted to frames using the **source** frame rate. A 60 fps clip and a 30 fps clip get the same amount of time rather than the same number of frames. The rate is taken from source metadata, then measured from observed timestamps, and only then from the declared default — `frame_rate_source` records which.

## 8. Production compatibility — ARM A / B / C

| clip | why | frames | A ≡ B | C: existing fields changed | C: extra keys |
|---|---|---|---|---|---|
| `video2_edwin` | 720p60 badminton | 240 | **True** | **0** | `shot_features` |
| `video1_kff` | 1080p broadcast badminton | 120 | **True** | **0** | `shot_features` |
| `video4_allindia` | 720p multi-player badminton | 120 | **True** | **0** | `shot_features` |
| `video21_amateur` | NEGATIVE CONTROL - football, not badminton | 120 | **True** | **0** | `shot_features` |

**VERDICT: PASS.** ARM A (block absent) ≡ ARM B (`enabled: false`) with zero differing frames on every clip: the key is *absent*, not null and not `{}`. ARM C added exactly `system.shot_features` and changed no existing production field.

### What ARM C actually extracted

`{"UNAVAILABLE": 600}`

**Every record is `UNAVAILABLE`, and that is the correct answer.** The shipped configuration has contact detection and contact event segmentation disabled, so no contact event candidate exists and there is nothing to extract features from. The layer reports `NO_CONTACT_EVENT_CANDIDATE_TO_EXTRACT_FROM` rather than inventing an event, and **no upstream layer was enabled to raise that number**. Feature coverage on real footage is therefore measured only through the harness, where the upstream event is supplied directly.

## 9. Determinism

**PASS** over 47 records. Byte-identical serialization, feature ordering, event mapping, statuses, provenance, reason-code ordering and unavailable-feature ordering. The comparison is made **without** `sort_keys`, so key order has to match too.

## 10. Memory

**54,000 frames** · RSS drift **0.449 MB** · retained 120/120 observations · 8/8 active events · 0 extraction failures.

Both buffers are `deque(maxlen=)` and an ordered event map capped by policy. The frame index is pruned alongside the deque, so it cannot outlive its buffer.

## 11. Performance

| resolution | observe | extract | combined |
|---|---|---|---|
| 720p | 0.0123 ms/frame | 0.13141 ms/event | 0.01273 ms/frame |
| 1080p | 0.01234 ms/frame | 0.13513 ms/event | 0.01277 ms/frame |

VRAM delta **0 MB**, CPU only — the extractor loads no model and reads no pixel.

The two resolutions differ only in coordinate magnitude, and the numbers say so. **No end-to-end speed difference is claimed**: at this cost the delta is far inside measurement noise.

One thing was wrong first: the benchmark divided *total* wall time by the event count, charging 20,000 `observe` calls to a handful of extractions and reporting an extraction cost roughly 45× the real one. The two are now timed separately.

## 12. Negative control — non-badminton footage

**PASS** on `video21_amateur` (120 records).

| check | result |
|---|---|
| shot-type labels present | `none` |
| hitter claim present | False |
| `confirmed_contact` present | False |
| court values emitted | 0 |
| unavailable features reported | 0 |

## 13. No shot classification

`CLEAR` · `DROP` · `SMASH` · `DRIVE` · `LIFT` · `NET_SHOT` · `FOREHAND` · `BACKHAND` · `SERVE` are not outputs of this layer. Three independent guards: the schema refuses a record containing any of them as a value, the ARM C harness scans every emitted record for them, and a test scans the extractor's own source.

That last check needed the same fix this project has now made five times: the module must **name** the labels it refuses to emit, so the constant that declares them is excised before the source is scanned. Without that, the check rejects the very declaration that defines it. The same applies to `restricted_features`, which names `racket_hand` in order to forbid it — the schema excises that block before scanning for forbidden keys.

## 14. Fail-closed

Two levels. The extractor converts its own exceptions into a structured `UNAVAILABLE` record with `SHOT_FEATURE_EXTRACTION_COMPONENT_FAILED`; the pipeline wraps the call in `_guard`, which records a diagnostic and returns an empty record. Neither path removes a detection, modifies an upstream field or stops the frame. A failure does not poison the instance — the next event extracts normally, and a test proves it.

## 15. Tests

**54 passing, 0 failing** in `src/tests/test_shot_features.py`, covering all 38 required categories plus six schema-contract tests. Additive only; no existing assertion was modified or weakened.

## 16. What is NOT measured

| quantity | state |
|---|---|
| feature accuracy | **NOT_MEASURED** |
| whether these features predict shot type | **NOT_MEASURED** |
| whether the underlying contact is real | **NOT_MEASURED** |
| whether the attributed player is the hitter | **NOT_MEASURED** |

`stats()` publishes the literal string `NOT_MEASURED` for feature accuracy so a consumer cannot mistake an extractor rate for a correctness rate.

## 17. Known limitations

1. **Every upstream input is unvalidated.** This layer cannot be better than its inputs and does not claim to be.
2. **Player and pose features are unavailable in the shipped configuration**, because attribution is disabled. That is the correct answer, not a gap to fill.
3. **Racket orientation is not available.** A bounding box has an aspect ratio; a racket has a face angle, and the first does not give the second.
4. **Left/right is restricted**, so no swing-side feature exists at any quality level.
5. **The contact-window geometry cannot separate a real strike from the documented racket-head false positive.** No threshold in this layer would help; the fix belongs upstream.

## 18. Next required step

Validate the upstream contact event candidates as events, and measure attribution accuracy on an independent frozen split. Until both exist, a calibrated temporal window for this layer would be a window chosen against nothing.
