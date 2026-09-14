# Unified Perception Pipeline — Implementation Report

Every number in this report was measured in this session on an RTX 3060 (12288 MB).
Nothing is quoted from a docstring without re-measuring it, and nothing is claimed
production-ready without evidence.

**Result: a single execution path now produces player ID + player position + court
coordinates + racket + shuttle for the same decoded frame.** On a 10 s 720p clip, 244 of
600 frames carry all four simultaneously. That capability did not exist in either source
pipeline.

---

## 1. Architecture before

Two disjoint programs, five independent frame loops, no overlap in capability.

| | `pipeline.py` | `perception_pipeline.py` |
|---|---|---|
| frames | **whole video buffered in RAM** | chunked, 8 at a time |
| model residency | one at a time: load → all frames → free | all resident |
| passes over frames | **4** (decode, person, racket, shuttle, render) | 1 |
| person / racket / shuttle | ✅ ✅ ✅ | ✅ ❌ ❌ |
| tracking, IDs, recovery, provenance | ❌ | ✅ |
| court | manual 4-point clicks, **drawing only** | learned 24-pt, per frame |

`pipeline.py` contains zero references to `player_tracking`; no file imported both the
racket/shuttle detectors and the tracking package. Neither program could answer "which
player hit the shuttle", because no frame ever carried a player id *and* a shuttle box.

### The claim that had to be tested first

`pipeline.py`'s design rests on one sentence: *"Holding person + racket + shuttle resident
at once peaks near 12 GB on a 12 GB card and stalls."* That forces sequential loading,
which forces full-video buffering, which makes a single frame loop impossible.

**Re-measured with FP16 + `optimize_for_inference`, all four models resident:**

| chunk | weights | peak allocated | reserved | GPU delta |
|---|---:|---:|---:|---:|
| 4 | 672.7 MB | 1529.8 MB | 1803.6 MB | 1841 MB |
| 8 | 671.3 MB | 1928.7 MB | 2363.5 MB | ~1978 MB |

No growth across repeated iterations. **The 12 GB figure does not hold** — all four fit in
~2 GB, the same envelope `perception_pipeline.py` already used. This single measurement is
what made the whole integration possible.

---

## 2. Architecture after

```
VideoReader  (the ONLY decode loop; owns frame_index + timestamp_seconds)
     |
  chunk of 8
     |
     +-- preprocess_detect  640x640 INTER_AREA RGB   ── shared by person/racket/shuttle
     +-- preprocess_court   640 CHW ImageNet norm    ── court only (different format)
     |
   BATCHED (stateless):  court · person · racket · shuttle(9 tiles/frame)
     |
   SEQUENTIAL per frame (tracker is stateful):
     shot boundary → tracker(+recovery) → player filter → continuity.observe
     |
   assemble → schema validate → JSONL (streamed, released)
```

GPU stages batch across the chunk; the tracker is stepped one frame at a time in decode
order because frame N's association depends on frame N−1. Shot-boundary detection runs
*before* `tracker.update` so a cut is known when the tracker needs it.

---

## 3. Components reused

Nothing validated was rewritten. Adapters wrap; they do not fork.

| reused verbatim | from | why not re-implemented |
|---|---|---|
| `tile_origins`, `nms`, `unpack`, `as_list` | `pipeline.py` | pure functions the shuttle checkpoint was validated against; re-typing risks a silent divergence in tile restoration |
| `PersonDetector` | `player_tracking` | the class every detection/recovery result was measured against; already emits the `Detection` dataclass |
| `CourtMapper` / `CourtFrame` | `player_tracking` | fit-residual self-validation is the court's trust signal |
| `ByteTrackCourt`, `RecoveryGate` | `player_tracking` | 70.0%→90.1% exact count, 85.4%→87.2% evidenced availability are properties of *this* code |
| `PlayerFilter`, `is_player` | `player_tracking` | 0 false promotions over 1800 frames |
| `ShotBoundaryDetector` | `player_tracking` | hard-cut + dissolve, verified by eye |
| `IdentityContinuityAnalyzer` | `player_tracking` | lifecycle capture only — see §11 |
| `to_jsonable` | `player_tracking` | already maps non-finite floats to `null` |

**Verified: `PersonDetector.preprocess` is byte-identical to `pipeline.py`'s 640×640
INTER_AREA→RGB**, so one preprocessed tensor feeds person, racket *and* shuttle tiles. The
court model genuinely needs a second path (INTER_LINEAR + ImageNet normalisation + CHW);
that is the only duplicated preprocessing, and it is unavoidable.

## 4. Components modified

**None.** `pipeline.py`, every module in `player_tracking/`, `calibrate.py`,
`court_mask.py`, `configs/tracking.yaml` and all six original test files are untouched and
still runnable. The unified pipeline is purely additive.

### Files created

```
src/unified_pipeline.py                     one frame loop, all models resident
src/components/video_reader.py              the single frame timeline
src/components/rfdetr_backend.py            one loader + shared decode helpers
src/components/detectors.py                 person / racket / shuttle / court adapters
src/components/player_tracker.py            tracking-stack adapter
src/components/renderer.py                  debug render (off by default)
src/schemas/perception_schema.py            versioned record + validation
config/unified_pipeline.yaml
scripts/run_unified_pipeline.py             JSONL streaming
scripts/benchmark_unified_pipeline.py
scripts/validate_timeline.py
src/tests/{perception_schema,frame_synchronization,failure_isolation,unified_pipeline}
```

### One deliberate behavioural change

| | `pipeline.py` | unified | reason |
|---|---|---|---|
| person threshold | 0.50 | **0.10** | ByteTrack's second stage recovers tracks from low-confidence boxes. At 0.50 those never reach the tracker and detection recovery silently stops working. Track *creation* stays gated at 0.70, so the low floor feeds association only and cannot invent players. |

`config/unified_pipeline.yaml` does **not** duplicate tracker/recovery/court parameters —
it inherits `configs/tracking.yaml`, so the two entry points cannot drift. A test pins
this.

---

## 5. Frame synchronization verification

One `VideoReader` owns `frame_index` (the **source** video frame number) and
`timestamp_seconds = frame_index / fps`. No component holds a counter or reopens the
video.

`scripts/validate_timeline.py` re-validates a finished JSONL from disk. Results on three
clips:

| clip | records | index continuous | timestamps monotonic | `t == idx/fps` | schema |
|---|---:|---|---|---|---|
| Edwin Joy 720p, 10 s | 600 | ✅ 18000–18599 | ✅ | ✅ | ✅ all |
| Singapore 1080p, 12 s | 360 | ✅ 6000–6359 | ✅ | ✅ | ✅ all |
| Pixel 6 night (unseen) | 300 | ✅ 0–299 | ✅ | ✅ | ✅ all |

Zero gaps, zero duplicates, zero non-monotonic timestamps, and **zero frames where a
court coordinate appeared without a valid court**.

Unit-tested separately: strided runs place detections on the *same* source indices as a
full run; chunking neither reorders nor drops; a synthetic video whose pixel content
encodes its own ordinal confirms decode and indexing are not off by one.

---

## 6. Schema example

Real record, frame 18377 (trimmed to one player and one racket):

```json
{
 "schema_version": "1.0",
 "video_id": "EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026",
 "frame_index": 18377,
 "timestamp_seconds": 306.2833,
 "court": {
  "valid": true, "confidence": 0.9224,
  "homography_image_to_court": [[0.014, 0.0628, -35.5403],
                                [-0.0046, 0.1404, -50.3682],
                                [0.0002, 0.0091, -2.6983]],
  "fit_residual_m": 0.1203, "n_points": 24, "reason_invalid": null
 },
 "players": [{
   "local_track_id": 1,
   "global_player_id": null,
   "bbox": [324.26, 269.63, 529.21, 619.98],
   "confidence": 0.8262,
   "provenance": "detected",
   "confirmed": true,
   "court_position": {"x": 3.0821, "y": 11.3869},
   "foot_image_xy": [426.73, 619.98],
   "track_age_frames": 378, "frames_since_seen": 0,
   "frames_since_real_detection": 0,
   "is_player": true, "court_half": "near"
 }],
 "rackets": [{"bbox": [498.0, 365.62, 550.5, 437.34], "confidence": 0.7441}],
 "shuttle": {"bbox": [914.25, 263.67, 928.75, 284.48], "confidence": 0.5981},
 "shot": {"shot_id": 0, "is_boundary": false, "is_dissolve": false},
 "system": {"court_valid": true, "geometry_available": true},
 "diagnostics": {"court_status": "ok", "player_status": "ok",
                 "racket_status": "ok", "shuttle_status": "ok"}
}
```

Coordinate spaces are unambiguous: `bbox` and `foot_image_xy` are **source video pixels**,
`court_position` is **court metres**. Nothing in the 640×640 detector space survives to the
record.

Three rules are enforced by `validate()`, not trusted:

1. **`court_position` cannot exist when `court.valid` is false.** No interpolation, no
   last-known-good. An invalid court also publishes **no homography**, so a consumer
   cannot transform anything with geometry the model itself rejected.
2. **`global_player_id` is always `null`** (§11).
3. **A `predicted` player carries no detector confidence** — a Kalman prediction must not
   look like detector evidence.

---

## 7. Integration test results

| suite | tests | result |
|---|---:|---|
| `test_perception_schema` | 16 | ✅ |
| `test_frame_synchronization` | 7 | ✅ |
| `test_failure_isolation` | 12 | ✅ |
| `test_unified_pipeline` | 13 | ✅ |
| **new total** | **48** | ✅ |
| 6 pre-existing suites | 71 | ✅ unchanged |
| **grand total** | **119** | **0 failing** |

All run without GPU, video fixtures or model weights. Every requested integration test is
covered: same frame index across components · timestamp synchronisation · court invalid
does not stop tracking · shuttle failure does not stop the pipeline · racket failure does
not stop the pipeline · invalid JSON values rejected · model loaded once · `court_position`
null when court invalid · tile coordinate restoration · deterministic output order.

### A real defect the tests caught

`test_court_failure_does_not_stop_player_tracking` failed on first run. `PlayerFilter` can
only separate a player from an umpire using court geometry; with no court fix it holds the
score and `is_player()` returns `False`. My adapter treated that as "not a player" and
dropped the track — so **court failure silently emptied the players list**, exactly what
the brief forbids.

Fixed by distinguishing three states: `True` / `False` / **`None` = unknown**. A track is
dropped only when the court actively said it is not a player; an unclassified track is
reported with `is_player: null`. Two tests now pin this.

A second test caught my own benchmark being misleading: GPU stages are timed per chunk of
8 and CPU stages per frame, and printing `1673 ms` next to `0.2 ms` invites the wrong
conclusion. All timings are now per-frame amortised with `frames_per_call` recorded.

---

## 8. Unseen video validation

**Pixel 6 night badminton** (720×1280 portrait, handheld, outdoor, floodlit) — genuinely
unseen by every model and every prior report.

- 300/300 records, timeline valid, no component failures.
- Court valid on **6.0%** of frames; rejected elsewhere with a stated reason
  (`fit residual 455 cm exceeds 50 cm`).
- Provenance: **388 predicted / 131 detected / 1 recovered**.
- Visual review: player boxes are mostly Kalman ghosts, and the racket (0.52) and shuttle
  (0.62) boxes in the frame I inspected are **false positives on a wall object and a
  floodlight**.

**The detectors generalise poorly to this footage.** The pipeline mechanics are correct —
provenance labels the ghosts honestly, the court refuses to publish geometry, all four
components land on the same frame — but the *content* is weak. This is reported as a
finding, not smoothed over.

Two other candidate clips were rejected as invalid test material after inspection:
`21_ Video.mp4` is a screen recording of a web app, and `1. Ardor 04-07-2027` is a football
pitch. Both are worth noting because **the court model correctly rejected both** — the
football pitch in particular, since an earlier court model once drew a badminton court
across one.

**Edwin Joy 720p** (in-domain, court-model training source) is where alignment was verified
by eye at frame 18377: 4 players each with a track ID, provenance and court position —
(3.1, 11.6) m and (3.5, 9.6) m near side, (2.4, 4.9) m and (3.2, 3.6) m far side on a
13.40 m court — plus a racket box on the actual racket and a shuttle box. Near/far
assignment and metric values are physically consistent, and boxes sit exactly on the
players: **no frame offset**.

| clip | frames | court valid | players | rackets | shuttle | **all four together** |
|---|---:|---:|---:|---:|---:|---:|
| Edwin Joy 720p | 600 | 100% | 2138 rows / 7 IDs | 1229 | 254 | **244** |
| Singapore 1080p | 360 | 10.6% | 1124 rows / 13 IDs | 474 | 135 | 14 |
| Pixel 6 (unseen) | 300 | 6.0% | 520 rows / 14 IDs | 178 | 34 | 2 |

---

## 9. Performance

8 s per resolution, 16 warm-up frames discarded, CUDA synchronised for benchmarking only.
GPU stages amortised over their chunk so every row is per-frame comparable.

### 720p (1280×720, chunk 8)

| Stage | Mean ms | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|
| shuttle_inference | **209.650** | 209.544 | 210.986 | 211.873 |
| racket_inference | 32.664 | 32.639 | 33.176 | 33.275 |
| court_inference | 17.904 | 17.774 | 19.110 | 19.442 |
| person_inference | 14.340 | 14.299 | 15.004 | 15.092 |
| preprocess_court | 7.575 | 7.175 | 8.975 | 8.980 |
| preprocess_detect | 0.728 | 0.726 | 0.790 | 0.828 |
| shot_boundary | 0.535 | 0.524 | 0.608 | 0.686 |
| tracker_update | 0.313 | 0.290 | 0.486 | 0.535 |
| assemble + validate | 0.072 | 0.072 | 0.089 | 0.102 |
| continuity_observe | 0.028 | 0.028 | 0.038 | 0.042 |
| player_filter | 0.007 | 0.007 | 0.010 | 0.011 |
| **TOTAL** | **283.816** | | | |

**3.50 FPS end-to-end.**

### 1080p (1920×1080, chunk 8)

| Stage | Mean ms | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|
| shuttle_inference | **210.760** | 210.882 | 212.399 | 217.745 |
| court_inference | 46.180 | 47.964 | 65.841 | 67.506 |
| racket_inference | 32.876 | 32.600 | 33.296 | 37.764 |
| person_inference | 14.312 | 14.258 | 14.889 | 14.994 |
| preprocess_court | 7.861 | 7.621 | 9.730 | 10.189 |
| preprocess_detect | 1.152 | 1.140 | 1.291 | 1.315 |
| shot_boundary | 1.098 | 1.070 | 1.335 | 1.644 |
| tracker_update | 0.245 | 0.227 | 0.374 | 0.461 |
| assemble + validate | 0.043 | 0.042 | 0.056 | 0.070 |
| continuity_observe | 0.028 | 0.028 | 0.037 | 0.050 |
| player_filter | 0.004 | 0.004 | 0.005 | 0.006 |
| **TOTAL** | **314.559** | | | |

**3.15 FPS end-to-end.**

### Reading these numbers honestly

**The tiled shuttle detector costs ~210 ms/frame and is 67–74% of the total.** It is
resolution-independent (everything runs on a 640×640 frame) and it is *not* a regression I
introduced: `pipeline.py`'s own docstring records FP16 tiled shuttle at 5.0 FPS = 200
ms/frame. The earlier "14.5–22.1 FPS" figure was person + court only, with no racket and no
shuttle — not a comparable configuration.

**Disabling shuttle: 76.1 ms/frame, 12.77 FPS, 1731.5 MB** — a 3.6× speedup and the right
choice for player-only work. `--no-shuttle` is supported.

Batching tiles across frames (`pipeline.py`'s `--tile-frames`) was implemented and
**measured to not help**: 1 → 208.1 ms/frame at 1273.9 MB, 2 → 198.1 ms at 2131.0 MB,
4 → **217.1 ms** at 3845.1 MB. The model is compute-bound, not launch-bound. Left at 1 on
that evidence, with the measurement recorded in the config.

---

## 10. GPU and host memory

| configuration | peak VRAM | peak RSS |
|---|---:|---:|
| 720p, all four models | 1938.5 MB | 2065.1 MB |
| 1080p, all four models | 2145.3 MB | 2076.7 MB |
| 720p, shuttle disabled | 1731.5 MB | — |
| model weights only (all four) | 672.7 MB | — |

**2145 MB of 12288 MB — 17.5%.** Memory is flat with video length: frames are decoded,
processed, serialised and released, so a 2-hour file costs the same as a 10 s one. The
whole-video buffering in `pipeline.py` is gone.

---

## 11. Known limitations

**Not solved, and not claimed:**

- **`global_player_id` is always `null`.** The identity continuity classifier scores
  SAME_PLAYER F1 = 0.0 against the frozen 56-episode ground truth, with a diagnosed root
  cause in the temporal model. `local_track_id` is a tracker id, **not a person**, and the
  schema refuses to carry a global id. Lifecycle data is captured for the future module.
- No racket↔player association, no shuttle tracking, no hit detection, no rally
  segmentation, no stroke classification, no ReID. Out of scope by instruction.

**Measured weaknesses:**

- **Throughput is 3.15–3.50 FPS with shuttle enabled** — far from real time, dominated by
  the tiled shuttle detector.
- **Court validity is content-dependent and generalises poorly**: 100% on in-domain 720p,
  10.6% on cut-heavy 1080p broadcast, 6.0% on unseen night footage. The court model was
  trained on 4 of the 5 clips in the corpus.
- **Racket and shuttle detectors remain unvalidated** — no precision/recall figure exists
  for either, and visual review on unseen night footage found clear false positives.
- Identity is not carried across shot cuts (by design).
- `court_mask.py`'s shuttle crowd-filter is **not** wired in. It needs person detections
  from the whole video, which a streaming pipeline does not have. Replacing it with real
  court geometry is plausible but unmeasured, so it was left out rather than swapped in
  untested.

---

## 12. Production status

One status per component, from measured evidence.

| Component | Status | Evidence |
|---|---|---|
| VideoReader / frame timeline | **VALIDATED** | 1260 records across 3 clips: continuous indices, monotonic timestamps, `t == idx/fps`; 7 unit tests incl. stride and content-ordinal checks |
| Perception schema + validation | **VALIDATED** | 16 tests; every record on disk re-validates; 3 encoding rules enforced |
| Failure isolation | **VALIDATED** | 12 tests; each component failure degrades one field, is recorded, and the video completes |
| Person detection + tracking + recovery | **VALIDATED** | reused unmodified; 2138 player rows / 7 IDs on 600 frames; provenance 1727 detected / 254 recovered / 157 predicted |
| Court detection + homography | **INTEGRATED_NOT_BENCHMARKED** | wired and correct where valid (metric positions physically consistent); accuracy itself unmeasured here, validity 6–100% by content |
| Racket detection | **INTEGRATED_NOT_BENCHMARKED** | synchronised output, correct placement in-domain; **no precision/recall measured**, false positives seen on unseen footage |
| Shuttle detection (tiled) | **INTEGRATED_NOT_BENCHMARKED** | tile restoration unit-tested exactly; **no precision/recall measured**; false positives on unseen footage |
| JSONL streaming output | **VALIDATED** | 1260 records written and re-validated from disk; memory flat with length |
| Debug renderer | **VALIDATED** | off by default; draws only from the record, never internal state |
| Model versioning / config | **VALIDATED** | manifest records all four checkpoints, resolutions, thresholds, tiling; no duplicated tracker params (test-pinned) |
| Identity continuity | **NEEDS_IMPROVEMENT** | lifecycle captured; classifier not run; SAME_PLAYER F1 = 0.0 |
| Player↔racket / player↔shuttle association | **NOT_IMPLEMENTED** | out of scope |

**Overall: the synchronized perception foundation is VALIDATED. The two object detectors
riding on it are INTEGRATED_NOT_BENCHMARKED**, because the integration is proven and their
accuracy is not.

---

## 13. Recommended next step

**Measure racket and shuttle detection accuracy on held-out frames.** They are now
synchronised into every record and are the only components with no accuracy figure at all,
which makes them the weakest link in anything built on top — and the shuttle also costs 67%
of runtime, so an accuracy number is what would justify or refute keeping the tiled
configuration.

Then, in order: fix the identity-continuity temporal model (diagnosed, harness ready) to
unlock `global_player_id`; and separate "no court visible" from "court model failed" in the
validity rate.
