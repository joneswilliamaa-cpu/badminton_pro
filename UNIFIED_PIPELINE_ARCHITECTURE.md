# Unified Perception Pipeline — Architecture and Migration Plan

STEP 2 deliverable. Written before any production code was modified. Every number here
was measured in this session; nothing is quoted from a docstring without re-checking it.

---

## 0. The measurement that decides the architecture

`pipeline.py` states:

> SEQUENTIAL MODELS. Holding person + racket + shuttle resident at once peaks near
> 12 GB on a 12 GB card and stalls. Each model is loaded, run over every frame, and
> freed before the next.

That single claim forces its whole design: sequential model loading requires every frame
to be available on every pass, which requires the entire video in RAM, which makes a
single canonical frame loop impossible.

**Re-measured on the RTX 3060 with FP16 + `optimize_for_inference`, all four models
(court + person + racket + shuttle) resident simultaneously:**

| chunk | weights allocated | peak allocated | reserved | actual GPU delta |
|---|---:|---:|---:|---:|
| 4 | 672.7 MB | 1529.8 MB | 1803.6 MB | 1841 MB |
| 8 | 671.3 MB | **1928.7 MB** | 2363.5 MB | ~1978 MB |

Steady state over 3 combined iterations does not grow. Court inference is the dominant
consumer (1315.7 MB peak at chunk 8, before any detector is loaded).

**Conclusion: the 12 GB figure does not hold under the current FP16 configuration.**
All four models fit in ~2 GB of a 12.3 GB card — the same envelope
`perception_pipeline.py` already occupies today (1.85 GB peak). The sequential-loading
constraint is obsolete, and the single-frame-loop architecture the integration requires
is available at no memory cost.

This is the enabling fact for everything below.

---

## 1. Architecture before

```
PIPELINE A  pipeline.py                        PIPELINE B  perception_pipeline.py
------------------------------                 ---------------------------------
decode()  -> ALL frames into RAM               VideoCapture -> chunk of 8
   |                                              |
   +-- load person -> run over ALL frames         +-- preprocess person (640 RGB)
   |   free                                       +-- preprocess court  (640 CHW norm)
   +-- build court_mask from person boxes         +-- detector.detect_batch
   +-- load racket -> run over ALL frames         +-- court.infer_batch
   |   free                                       +-- per frame, sequentially:
   +-- load shuttle -> run TILED over ALL             shot boundary
   |   free                                          tracker.update (+ recovery)
   +-- court from calibrate.json (DRAWING ONLY)      player filter
   +-- render loop over ALL frames                   continuity.observe
   +-- one big JSON                                  serialize
                                                  +-- one big JSON
4 passes over the frame list                   1 pass
person + racket + shuttle                      person + court + tracking
NO tracking, NO player IDs                     NO racket, NO shuttle
```

Five independent frame loops exist across the two programs. There is no execution path
producing player ID + player position + racket + shuttle + court coordinates for one
frame.

---

## 2. Architecture after

One process, one reader, one frame index, all models resident.

```
                        VideoReader (THE only decode loop)
                                   |
                      chunk of N frames + frame_index + timestamp
                                   |
             +---------------------+---------------------+
             |                                           |
   preprocess_detect (640x640 INTER_AREA RGB)   preprocess_court (640 CHW ImageNet)
   shared by person / racket / shuttle tiles              |
             |                                           |
   +---------+---------+------------------+       CourtDetector.infer_batch
   |         |                            |              |
 Person    Racket                 Shuttle (9 tiles)      |
 detect    detect                 detect + NMS           |
   |         |                            |              |
   +---------+----------------------------+--------------+
                                   |
                 PER FRAME, STRICTLY SEQUENTIAL (tracker is stateful)
                                   |
      ShotBoundary -> Tracker(+Recovery) -> PlayerFilter -> Continuity.observe
                                   |
                        UnifiedFrameState assembly
                                   |
                     schema validation -> JSONL (streamed)
                                   |
                        optional annotated frame -> writer
```

**Batching rule.** GPU stages are batched across the chunk because they are stateless.
The tracker is strictly sequential — frame N's association depends on frame N−1 — so the
CPU stage walks the chunk one frame at a time. This is exactly the existing
`perception_pipeline.py` discipline, extended to three more detectors.

---

## 3. Component dependency graph

```
UnifiedPerceptionPipeline
├── VideoReader                     new      (the single frame timeline)
├── CourtDetector          adapter → player_tracking.court_mapper.CourtMapper      REUSED
├── PersonDetector         adapter → player_tracking.person_detector.PersonDetector REUSED
├── RacketDetector         adapter → rfdetr + pipeline.unpack/as_list              REUSED
├── ShuttleDetector        adapter → pipeline.tile_origins / nms / unpack          REUSED
├── PlayerTracker          adapter → player_tracking.tracker.ByteTrackCourt        REUSED
│                                  + player_tracking.detection_recovery.RecoveryGate
│                                  + player_tracking.player_filter.PlayerFilter
├── ShotBoundaryDetector          → player_tracking.shot_boundary                  REUSED
├── IdentityContinuityAnalyzer    → player_tracking.identity_continuity            REUSED
│                                   (lifecycle capture only — classifier NOT used)
└── PerceptionSchema              new      (versioned record + validation)
```

Nothing in `player_tracking/` is modified. Adapters wrap; they do not fork.

---

## 4. Canonical frame flow

There is exactly one authority for time:

```python
frame_index      = int(start_sec * fps) + decoded_offset     # source video frame number
timestamp_seconds = frame_index / fps
```

Both are stamped by `VideoReader` at decode and carried through every component as
function arguments. No component owns a counter. No component reopens the video.

Frame skipping, if enabled, is explicit: `stride` is recorded in the run manifest and
`frame_index` continues to refer to the true source frame number, so a skipped run and a
full run place identical detections on identical indices.

---

## 5. Data contracts

### 5.1 Coordinate spaces — the largest source of silent error

| stage | space | conversion |
|---|---|---|
| detector input | 640×640 stretched | `cv2.resize(frame, (640,640), INTER_AREA)` |
| shuttle tile output | tile-local px | `+ (origin_x, origin_y)` → 640-space |
| all detector output | **source video pixels** | `× (W/640, H/640)` |
| court keypoints | source video pixels | `× (W/640, H/640)` |
| court position | **court metres** | `H_img_to_court @ bottom_center` |

**Every bbox that leaves a component is in SOURCE pixels.** `pipeline.py` deferred that
scaling to serialisation time; the unified pipeline applies it at the detector boundary,
matching `PersonDetector`'s existing behaviour. Court metres appear only in
`players[].court_position` and only when `court.valid`.

### 5.2 Existing → unified field mapping

| `PlayerRecord` (existing) | unified schema |
|---|---|
| `track_id` | `local_track_id` |
| — | `global_player_id` (always `null`, see §7) |
| `bbox_xyxy` | `bbox` |
| `detector_confidence` / `confidence` | `confidence` |
| `detection_source` | `provenance`, remapped |
| `status` | `confirmed` (`status == "confirmed"`) |
| `court_position_m` | `court_position {x, y}` or `null` |

Provenance remap (the spec's vocabulary differs from the tracker's; the mapping is
lossless and one-way):

```
high_confidence          -> "detected"
recovered_low_confidence -> "recovered"
predicted                -> "predicted"
```

`detector_confidence` is `None` exactly when provenance is `predicted`. That invariant is
already enforced in `Track.mark_missed` and is preserved, not re-derived.

---

## 6. Threshold reconciliation — a real behavioural decision

| model | `pipeline.py` | `configs/tracking.yaml` | unified | why |
|---|---|---|---|---|
| person | 0.50 | **0.10** | **0.10** | ByteTrack's second stage recovers tracks from low-confidence boxes. At 0.50 those boxes never reach the tracker and detection recovery — validated at 85.4%→87.2% evidenced availability — silently stops working. |
| racket | 0.45 | — | 0.45 | unchanged |
| shuttle | 0.35 | — | 0.35 | unchanged |

Track *creation* remains gated at 0.70 (`new_track_confidence_threshold`), so the lower
floor feeds association only and cannot invent players. This is the one place where the
merge changes a detector's operating point, and it changes it toward the configuration
that was actually validated.

---

## 7. What this task does NOT deliver

- `global_player_id` is **always `null`.** The identity continuity classifier scores
  SAME_PLAYER F1 = 0.0 (0 of 13 real continuations) with a diagnosed root cause in the
  temporal model. Fixing it is out of scope here, and `local_track_id` must not be
  presented as a permanent identity.
- No racket↔player association, no shuttle tracking, no hit detection, no stroke
  classification, no rally segmentation.
- Lifecycle information is captured so the future continuity module has what it needs.

---

## 8. Failure isolation

Each component call is wrapped. A failure degrades one field and is recorded; it never
aborts the video.

```
court fails    -> court.valid=false, court_position=null for every player,
                  tracking continues on IoU + motion (already supported per frame)
racket fails   -> rackets=[]      diagnostics.racket_status="failed"
shuttle fails  -> shuttle=null    diagnostics.shuttle_status="failed"
person fails   -> players=[]      diagnostics.player_status="failed"  (tracker still ages tracks)
```

Every record carries `diagnostics` with one status per component. Errors are counted and
the first traceback per component is retained in the run manifest — degraded results are
never silently swallowed.

---

## 9. Migration plan

| step | action | risk |
|---|---|---|
| 1 | Create `src/` tree; import from `player_tracking` and `pipeline` | none — additive only |
| 2 | Schema + synthetic-record validation | none |
| 3 | Court + person + tracking through the new loop; compare against `track_players.py` on identical frames | medium — must reproduce existing behaviour |
| 4 | Add racket (plain 640 inference) | low |
| 5 | Add shuttle (tiled, reuse `tile_origins`/`nms`) | medium — tile coordinate restoration must be tested |
| 6 | JSONL streaming | low |
| 7 | Debug renderer, off by default | none |
| 8 | Integration tests; keep all 71 existing tests green | none |
| 9 | Unseen-video validation + 100-frame timeline check | — |
| 10 | Benchmark 720p / 1080p per stage | — |

**Rollback:** the unified pipeline is additive. `pipeline.py` and `track_players.py`
remain runnable and unmodified throughout, so any failure reverts by simply not using
`scripts/run_unified_pipeline.py`.

---

## 10. Files

**Created**

```
src/unified_pipeline.py
src/components/{court_detector,person_detector,racket_detector,shuttle_detector,player_tracker}.py
src/components/video_reader.py
src/schemas/perception_schema.py
config/unified_pipeline.yaml
scripts/{run_unified_pipeline,benchmark_unified_pipeline}.py
src/tests/{test_perception_schema,test_frame_synchronization,test_failure_isolation,test_unified_pipeline}.py
```

**Modified:** none.

**Untouched and still runnable:** `pipeline.py`, every module in `player_tracking/`,
`calibrate.py`, `court_mask.py`, `court_validate.py`, all six existing test files, all
four trained checkpoints, `configs/tracking.yaml`.

The unified pipeline reads `configs/tracking.yaml` values through its own
`config/unified_pipeline.yaml` rather than duplicating them, so tracker and recovery
parameters cannot drift between the two entry points.
