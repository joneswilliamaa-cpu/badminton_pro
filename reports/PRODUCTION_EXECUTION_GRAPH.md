# PRODUCTION EXECUTION GRAPH

**Audit date:** 2026-10-08 · **READ-ONLY** · traced from imports and call sites, not from README claims.

---

## 1. The real call chain

```
User browser (localhost:8501 / :8502, NO AUTH)
  |
  v
streamlit_app/pages/02_*.py : 160          OR  streamlit_app/dashboard/views/overview.py : 175
  |                                                    (also views/shots.py : 1218)
  v
streamlit_app/services/pipeline_service.py
  :424  start_analysis()        -> refuses a 2nd concurrent run of the same video_id
  :345  AnalysisRun.command()   -> builds argv
  :363  AnalysisRun.run()       -> subprocess.Popen, parses @@PROGRESS@@ / @@RESULT@@
  |                                timeout_seconds default 3600.0
  v
subprocess:  python -u scripts/analyse_video.py --video <path> --seconds <n>
                      --start <s> --declared 1 [--sport badminton] [--annotate <path>]
  |
  v
scripts/analyse_video.py
  :203  session_id = "upload_" + digest({"p": basename(video)}, 10)      <-- FILENAME ONLY
  :204  SessionRegistry().register(...)  + mark_inspected()
  :219  load config/unified_pipeline.yaml  + configs/tracking.yaml
  :225  cfg = EFS.build_production_config(cfg, ...)   <-- FORCES experimental_full_stack
  :243  apply_validated_thresholds(cfg)
  :302  pipe = UnifiedPerceptionPipeline(cfg, base)
  :310  pipe.run(video, on_record=..., on_frame=...)
  :333  CPI.resolve_analysis(result, ...)             <-- PERSISTENT IDENTITY POST-PASS
  :339  write outputs/analysis/<session_id>.json
  :341  emit @@RESULT@@
  |
  v
outputs/analysis/<session_id>.jsonl   (one frame record per line, SCHEMA_VERSION "1.0")
outputs/analysis/<session_id>.json    (aggregate result doc)
  |
  v
Dashboard read path -> streamlit_app/services/contact_stroke_service.py
  :212  StrokeClassifier.load(outputs/stroke_models/BFMD_offline_tcn.pt)   <-- AT RENDER TIME
        ContactDetector.load(outputs/contact_models/contact_offline_h15_tcn_E_full.pt)
```

**Two facts that are not in any README:**

1. `src/experimental_full_stack.py` is not a side experiment. `build_production_config()` is
   **the production configuration builder**, and it sets `pipeline_mode =
   "experimental_full_stack"`. Every dashboard analysis runs in experimental mode by design.
2. **Stroke and contact events are not produced by the pipeline.** They are computed on page
   render from the stored `.jsonl` by two checkpoints loaded inside the Streamlit process.
   They are absent from the `.jsonl` and from the annotated video.

---

## 2. Stage-by-stage graph

Legend — Evidence: `MEASURED` = compared to labels on held-out data · `NOT_VALIDATED` = the
component ran, nothing checked it · `NOT_MEASURED` = no ground truth exists · `UNAVAILABLE` =
disabled/absent.

### Stage 0 — Upload & validation

| | |
|---|---|
| Impl | `streamlit_app/services/pipeline_service.py` |
| Input | browser file upload |
| Output | `outputs/uploads/<sanitised>` |
| Config | `ALLOWED_EXTENSIONS = (.mp4,.mov,.avi,.mkv)`; `MAX_UPLOAD_BYTES = 2 GB`; `_SAFE = re.compile(r"[^A-Za-z0-9._-]+")`; `.streamlit/config.toml maxUploadSize 2048` |
| Validates | **the file, not the content.** Decodability, resolution, fps. Explicitly NOT "is this badminton" — court validity measured 1 % on football, 2 % on real 1080p badminton, so sport is **operator-declared** |
| Errors | `PipelineError("ALREADY_RUNNING")`; `ANALYSIS_TIMEOUT` at 3600 s; `PIPELINE_FAILED` |
| Tests | yes (upload limit agreement asserted against `dashboard_config.yaml`) |
| Status | **B** — no authn/authz, no rate limit, no virus/codec sandboxing |

### Stage 1 — Frame extraction

| | |
|---|---|
| Impl | `src/components/video_reader.py::VideoReader.chunks()`, called `src/unified_pipeline.py:321,460` |
| Config | `runtime.chunk: 8`, `runtime.stride: 1`, `video.start_sec`, `video.seconds` |
| Output | `Frame(index, timestamp, image)` streamed; **whole video never held in memory** |
| Note | `frame_index` is always the SOURCE frame number, so a strided run stays comparable |
| Status | **A** |

### Stage 2 — Shot boundary (runs BEFORE the tracker)

| | |
|---|---|
| Impl | `tracker.feed_shot_boundary(fr.image, fr.index)` — `unified_pipeline.py:672` |
| Why first | the tracker must know a cut happened to strand tracks in the previous shot and block recovery across it |
| Fallback | `_guard` → `(False, 0.0)` — **a failed cut detector makes a real cut invisible, and tracks then continue across it** |
| Evidence | MEASURED (7 cuts in 60 s on the validation clip) |
| Status | **B** |

### Stage 3 — Court detection

| | |
|---|---|
| Impl | `src/components/detectors.py::CourtComponent` (24-point learned model) |
| Model | `outputs/court_full/production_all_clips/model/best.pt` |
| Config | `court.enabled: true`, `court.emit_keypoints: false` |
| Output | `S.make_court(valid, confidence, homography_image_to_court, reason_invalid, fit_residual_m, n_points)` |
| Hard rule | a court that did not validate publishes **NO homography** (`unified_pipeline.py:1077`), and `S.validate` rejects a `court_position` on an invalid-court frame |
| Measured | median court error **7.15 / 5.90 cm**; P90 9.33 / 7.48; P95 10.67 / 8.40; valid quadrilaterals **98.7 % / 100 %**; ordering errors 3 / 0 (2 folds, LOSO) |
| Known | near-corner Y bias −7.09 / −5.30 px, correlation with edge distance −0.840 — mechanism understood, **no correction applied** (would be fitting the test set) |
| Fallback | `[None]*len(chunk)` → `court_valid=False`, `court_status="FAILED"` |
| Status | **A** |

### Stage 4 — Player detection

| | |
|---|---|
| Impl | `detectors.py::PersonComponent` (RF-DETR medium 768) |
| Model | `runs/person_medium_768/checkpoint_best_total.pth` |
| Config | `detector_overrides.person_min_confidence: 0.10` — **an override of `configs/tracking.yaml`.** The low floor feeds ByteTrack's second association stage; track CREATION stays gated at `new_track_confidence_threshold: 0.70` |
| Measured | detection recovery moves evidenced availability 85.4 % → 87.2 %; **recall is the measured bottleneck (~30 % of frames)** |
| Fallback | `[[] for _ in chunk]` → `players: []`, silently |
| Status | **B** |

### Stage 5 — Tracking

| | |
|---|---|
| Impl | `src/components/player_tracker.py::PlayerTrackerComponent.update()` — `unified_pipeline.py:681` |
| Algorithm | ByteTrack association + Kalman prediction + low-confidence recovery |
| Ordering | **stepped one frame at a time in decode order.** Batching would corrupt every track (documented at `unified_pipeline.py:19-22`) |
| Provenance | `detected` / `recovered` / `predicted`, mapped one-way from the tracker's vocabulary (`perception_schema.py:36-41`) |
| Measured | 4 players → 4 IDs in every continuous shot; **0 confirmed in-play ID switches** (manual, both clips); 2 heuristic flags, both at shot boundaries; 107 lost episodes; 26 tracks across 7 cuts; 35 % of track births within 12 frames of a cut |
| **NOT measured** | **MOTA / IDF1 / HOTA — no ground-truth track ids exist for this footage** |
| Fallback | `[]` + `player_status` forced to `FAILED` |
| Status | **B** |

### Stage 6 — Player filter + continuity capture

| | |
|---|---|
| Impl | `tracker.filter_players(tracks, court_valid)` `:690`; `tracker.observe_continuity(...)` `:696` |
| Purpose | remove officials/spectators via court association; capture lifecycle for a FUTURE continuity module |
| Note | the continuity **classifier is never run** — `config/unified_pipeline.yaml` states it scores SAME_PLAYER F1 = 0.0 and `global_player_id` is always null |
| Fallback | `None`, silently skipped, counted only |
| Status | **B** (filter) / **G** (continuity classifier) |

### Stage 7 — Racket detection

| | |
|---|---|
| Impl | `detectors.py::RacketComponent` |
| Model | `runs/racket_medium_1152/checkpoint_best_total.pth`, resolution 1152, `num_queries 20`, threshold **0.45**, `max_detections 20` |
| Measured | frame-level **P 0.810 / R 0.613 / F1 0.698**; unseen night clip P 0.818 (9 TP / 2 FP / 2 uncertain). Report's own words: *"finds rackets but localises them poorly"* |
| Note | racket box **area varies 45×** across the corpus → racket extent is not a stable unit; 1976 of 2773 detections are on multi-racket frames |
| Status | **B** |

### Stage 8 — Shuttle detection

| | |
|---|---|
| Impl | `detectors.py::ShuttleComponent`, 9-tile (`tile_origins(640,256,64)` → [0,192,384] per axis) |
| Model | `runs/shuttle_medium_1024/checkpoint_best_total.pth`, resolution 1024, `num_queries 10`, `nms_iou 0.45`, `frames_per_batch 1`, `keep_best_only: true` |
| Threshold | **0.55**, promoted from 0.35 on held-out test (1926 clip-disjoint frames): P 0.583→**0.728**, R 0.723→**0.677**, F1 0.646→**0.702**, FP/frame 0.497→**0.243** |
| Known | tile→frame precision drop **−19.4 pp** (0.777 → 0.583) — tile precision is optimistic by construction (12.2× fewer background tiles). **81 % of FPs do not survive to the next frame** |
| Known | **169 of 2384 shuttle detections (7.1 %) have their centre INSIDE a racket box** — racket-head confounder. The guard for this (`shuttle_validity`) is **DISABLED with null thresholds** |
| Fallback | `[[] …]` → `shuttle: null` |
| Status | **B** |

### Stage 9 — Pose

| | |
|---|---|
| Impl | `src/components/pose_estimator.py::PoseEstimator` (lazy import) — `unified_pipeline.py:713` |
| Model | `usyd-community/vitpose-base-simple` @ revision `a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45`, `batch_size 4`, `num_experts 1` |
| Provenance policy | `detected: true`, `recovered: true` (capped at MEDIUM, `RECOVERED_PROVENANCE_CAP`), **`predicted: false` is a hard `ConfigError`** — 35.7 % of reportable records are Kalman predictions and posing them would emit 17 plausible coordinates for an observation that never happened |
| Quality gate | `pose_quality.py::PoseQualityGate`, thresholds from `pose_quality_thresholds.json` (decision-locked, strict load). LOW-quality poses **withhold keypoints** |
| Measured | AP **0.6446** / AP50 0.7786 / AP75 0.6823; PCK@0.10 **0.8547** [0.8204, 0.9268]; coverage 0.999 (705/706) |
| Known weaknesses | **wrists PCK@0.10 0.736 (L) / 0.783 (R)**, p90 error **71.2 px**; **~13.5 % of persons whole-person mirrored** and confidence does not separate them (0.883 vs 0.895); far-court 0.765 vs near-court |
| Enforced consequence | `perception_schema._validate_quality` **hard-fails** if `left_right_reliable` is not `false` or `occlusion_measured` is not `false`. `ALWAYS_RESTRICTED` contains `shuttle_contact_determination` + `wrist_trajectory` at **every** level including HIGH |
| Cost | +16.37 ms/frame pooled; VRAM 1938.5 → 2116.4 MB |
| Status | **B** |

### Stage 10 — Stable (within-video) identity

| | |
|---|---|
| Impl | `src/identity/manager.py::StableIdentityManager` — `unified_pipeline.py:716` |
| Model | `identity_model.json` (court-gated rule, not a network) |
| Config | `identity.enabled: true`; `profile_history 16`; `max_retained_identities 32`; `event_log_capacity 512` |
| Output | `stable_player_id` (within-video, may be null); **`global_player_id` ALWAYS NULL** — `S.validate` hard-fails on a non-null value |
| Selected on evidence | court-plane distance alone reached SAME_PLAYER F1 **0.875** vs **0.0** for the shipped classifier; no temporal/spatial/motion/appearance config beat it |
| Memory | fixed after a measured 54,000-frame soak found 2,344 retained profiles and +10.4 MB drift; after the fix 8 profiles, +10.9 KB |
| `cross_shot` | **DISABLED**, `max_gap_frames` / `court_distance_threshold_m` / `ambiguity_margin` all **`null`**. The mined corpus has **ZERO** confirmed SAME_PLAYER episodes and comes from ONE video |
| `across_shot_boundary` | **DISABLED** |
| `appearance` | **`mode: disabled`** |
| `global_identity` | **DISABLED**; `enabled: true` is a hard `ConfigError` |
| Status | **B** |

### Stage 11 — Racket association *(DISABLED)*

| | |
|---|---|
| Impl | `src/components/racket_association.py::RacketAssociator` — constructed only if enabled (`:428`) |
| Config | `racket_association.enabled: false`; locked operating point `acceptance_threshold 0.86255` retained |
| Frozen test | 14 episodes / 2 held-out videos: 9/9 correct, **0 false associations**, 5/5 correct rejections; Wilson CI **[0.70, 1.00]** |
| Why disabled | 31 labelled episodes is too thin; 2 of 7 clips unlabelled. Broader revalidation → **NEEDS_IMPROVEMENT, precision 0.7333, 4 false associations on 32 held-out episodes, racket-id flip-rate upper bound 0.114** |
| Status | **C** |

### Stage 12 — Player-racket attribution *(ENABLED by build_production_config)*

| | |
|---|---|
| Impl | `src/components/player_racket_attribution.py::PlayerRacketAttributor` — `:735` |
| Shipped yaml | `enabled: false`, every calibrated value `null`, `mode: production` raises |
| **Actual runtime** | **ENABLED** via `DECLARED_PARAMETERS`, `mode: experimental`, `action: observe` |
| Isolation | in experimental mode the record is moved **out of `players[]`** into `experimental_analytics.player_racket_attribution` — an ARM found 478 of 480 frames differed when it was attached inline |
| Evidence | **NOT_VALIDATED.** No attribution ground truth exists |
| Status | **D** |

### Stage 13 — Shuttle temporal filter *(DISABLED, correctly)*

| | |
|---|---|
| Impl | `shuttle_temporal_filter.py::ShuttleTemporalFilter` — `:769` |
| Measured refutation | TP displacement p50 10.81 / p90 245.71 / p99 498.63 px/frame vs FP p50 10.87 / p90 248.55 / p99 471.93 — **indistinguishable**. Every FP-removing setting removes more TPs (245.71 → 15 FP removed for 64 TP lost) |
| Frozen test | P 0.7586→0.7582, R 0.6087→0.6077, F1 0.6754→0.6747; `REJECTED_TEMPORAL` fired **twice in 1926 frames** |
| Status | **A** (as a documented, evidence-backed disable) |

### Stage 14 — Shuttle validity / confounder gate *(DISABLED)*

| | |
|---|---|
| Impl | `shuttle_validity.py::ShuttleValidityGate` — `:773` |
| Config | `enabled: false`, `mode: experimental`, `action: observe`, all 3 thresholds `null` |
| Problem it would solve | 5 false associations on the association layer's dev split were **all one racket-head incident, all scoring exactly 1.0** — identical geometry to a genuine contact |
| Why not promoted | labelled on ONE clip, substantially ONE incident; only 5 of 8 labelled confounders carry the needed motion evidence; **frozen test contains ZERO labelled racket confounders**; one labelled confounder inside the tuning incident scores 0.0145 |
| Status | **H** (NOT_MEASURED) |

### Stage 15 — Frame record assembly + validation

| | |
|---|---|
| Impl | `S.make_frame_record` `:775`; `S.validate(rec)` `:885` |
| Schema | `SCHEMA_VERSION = "1.0"` (`perception_schema.py:33`) |
| Required keys | `video_id, frame_index, timestamp_seconds, court, players, rackets, shuttle, system, diagnostics` (+ `shot`, `schema_version`) |
| Enforced invariants | court valid ⇔ homography present; no `court_position` without a valid court; no duplicate `local_track_id` in a frame; non-degenerate bbox; `global_player_id` must be null; a `predicted` player must not carry a detector confidence; pose = exactly 17 finite keypoints; `left_right_reliable` must be `false`; `occlusion_measured` must be `false` |
| **RISK** | **`S.validate` is NOT wrapped in `_guard`.** A schema violation raises out of `_process_one` → out of `run()` → kills the subprocess → `pipeline_service` reports `PIPELINE_FAILED exit <code>; no result record`. This is the only hard-fail path in an otherwise fully isolated pipeline, and it discards the whole analysis |
| Status | **B** |

### Stages 16-24 — Downstream layers

All nine are **force-enabled by `build_production_config`** with
`DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED` parameters, write to
`rec["experimental_analytics"]`, and are declared `NOT_VALIDATED` in
`LAYER_SEMANTIC_STATUS`.

Dependency graph, declared as data at `src/experimental_full_stack.py:DEPENDENCY_GRAPH` and
validated as a topologically-sorted DAG:

```
perception
 |-- contact_detection
 |     '-- contact_event_segmentation
 |            |-- contact_event_attribution  <-- also needs player_racket_attribution
 |            '-- shot_feature_extraction    <-- also needs contact_event_attribution
 |                   '-- shot_classification
 |-- player_racket_attribution
 |-- rally_segmentation ------------------.
 '-- player_performance_analytics --------+-- match_analytics
```

| Stage | Impl | Shipped yaml | Runtime | Evidence |
|---|---|---|---|---|
| 16 player-racket-shuttle assoc | `shuttle_association.py` | disabled, nulls | **DISABLED** (not in `DOWNSTREAM_LAYERS`) | UNAVAILABLE |
| 17 contact candidate | `contact_detection.py` | disabled, every value null | **ENABLED**, observe | **NOT_VALIDATED** — `CONTACT_ACCURACY = NOT_MEASURED`, no contact GT in the repo |
| 18 contact event segmentation | `contact_event_segmentation.py` | disabled, nulls | **ENABLED**, observe | NOT_VALIDATED. Fixes a known upstream defect: `positive + rejected → CONTACT_EVENT_AMBIGUOUS`, never CANDIDATE |
| 19 contact-event attribution | `player_racket_attribution.py::ContactEventAttributor` | disabled, nulls | **ENABLED**, observe | NOT_VALIDATED |
| 20 shot feature extraction | `shot_features.py` | disabled, nulls | **ENABLED**, observe | geometry MEASURED, **semantics NOT_VALIDATED**. Schema **refuses** a record containing CLEAR/DROP/SMASH/DRIVE/LIFT/NET_SHOT/FOREHAND/BACKHAND/SERVE |
| 21 shot classification | `shot_classification.py` | unreachable (`research_harness` required) | **ENABLED** via declared params | **one active label `SHOT_CANDIDATE`**, `model_version: null`, `training_status: NOT_TRAINED`. **Cannot name a stroke** |
| 22 rally segmentation | `rally_segmentation.py` | disabled, 5 nulls | **ENABLED**, observe, `OBSERVATIONAL` | **NOT_VALIDATED — no rally GT exists.** State machine NO_RALLY → RALLY_CANDIDATE → RALLY_ACTIVE, + AMBIGUOUS, + ENDED(terminal). A missing shuttle drives AMBIGUOUS, not ENDED; `end_on_camera_cut: true` |
| 23 player performance analytics | `player_performance.py` | disabled, nulls, `domain_declaration: NOT_DECLARED` | **ENABLED**, `domain_declaration: BADMINTON` (operator-declared) | movement/observation **MEASURED**; intensity thresholds all `null` so intensity is UNAVAILABLE. Scope violation (`AnalyticsScopeError`) deliberately **NOT** routed through `_guard` |
| 24 match analytics | `match_analytics.py` | disabled, `domain_declared: false` | **ENABLED**, observe | NOT_VALIDATED. `emit`/`promote`/`score_match`/`declare_winner` refused **by name** |

### Stage 25 — Persistent player identity post-pass

| | |
|---|---|
| Impl | `src/components/player_identity.py::resolve_analysis` ← `scripts/analyse_video.py:333` → `src/identity/player_identity.py` |
| Mode | **`legacy`** (= BASELINE v1), from `config/player_identity.yaml` |
| Why post-pass | a tracklet is only judged once it has ended; perception is 2,654 s for a 120 s clip, so identity can be re-resolved without re-running a detector |
| Writes | `result["players"]` (persistent participants), `non_participant_identities`, `track_players` (previous per-track records, kept), `player_identity` (resolution, schema `player_identity/1`) |
| Also | forces `kinematic_validation: True` so an impossible step never becomes a speed |
| **Does NOT rewrite the `.jsonl`** | the per-frame records keep raw `local_track_id`; player ids are re-derived on read |
| Failure | wrapped in `except Exception` → `result["player_identity_error"]`, and **the per-track result is published instead** (`analyse_video.py:332-336`) |
| Status | **B** |

### Stage 26 — Display-time contact + stroke *(NOT in the pipeline)*

| | |
|---|---|
| Impl | `streamlit_app/services/contact_stroke_service.py` |
| Contact | `src/contact/detect.py::ContactDetector` ← `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` |
| **Stroke** | `src/stroke/stroke_inference.py::StrokeClassifier` ← `outputs/stroke_models/BFMD_offline_tcn.pt`, `expect_mode="offline"`, `expect_dataset="BFMD"` |
| Why here | perception is 99.7 % of the cost (1,203 s vs 3.8 s on a 110 s clip) |
| **Consequence** | these events are **not** in the `.jsonl` and **not** in the annotated video. The `.jsonl` and the UI disagree about what the analysis contains |
| Security | both load via `torch.load(..., weights_only=False)` — `src/stroke/stroke_inference.py:268`, `src/contact/detect.py:381` → **arbitrary code execution on checkpoint load** |
| Status | **F / D** — see `STROKE_PRODUCTION_AUDIT.md` |

### Stage 27 — AI Coach

| | |
|---|---|
| Impl | `streamlit_app/services/ai_coach/coach_service.py` |
| Model | `Qwen2.5-1.5B-Instruct` Q4_K_M, Ollama HTTP `localhost:11434`, declared digest `65ec0654…`, `temperature 0.0`, `seed 0`, no retry |
| Order | classify mode → build insights (**facts computed first**) → optional model rewrite → `response_validator.validate_rewrite` → UI |
| Fail paths | `MODEL_ABSENT` / `MODEL_IDENTITY_MISMATCH` / `GENERATION_FAILED` / `VALIDATION_FAILED` → all return `FALLBACK.build(insights, …)`, the deterministic report. `fallback_model: "REFUSED"` |
| Governed layer | `src/llm_performance_analysis/` — 5-stage validator, flat id-addressed evidence whitelist, `mode` accepts only `experimental`, `emit`/`publish`/`answer_user` **refused by name** → **cannot reach a user** |
| Status | **B** |

---

## 3. Failure isolation and fallback behaviour

Single chokepoint — `src/unified_pipeline.py:294-303`:

```python
def _guard(self, component, fn, fallback):
    try:
        return fn(), S.STATUS_OK
    except Exception as exc:
        if not self.isolate:
            raise
        self.failures.record(component, exc)
        return fallback, S.STATUS_FAILED
```

`self.isolate` defaults **True** (`:150`) and `scripts/analyse_video.py` **never** disables
it (only `scripts/run_unified_pipeline.py` exposes `--fail-fast`). So in production every
component exception is caught, counted, and the frame continues.

`ComponentFailure` keeps a per-component `Counter` plus **only the first**
`format_exception_only` string (no stack frames) → surfaced in the manifest and copied to
the result doc.

| Component | Fallback | What a consumer sees |
|---|---|---|
| court | `[None]*n` | `court.valid=false`, `court_status="FAILED"` |
| person | `[[]…]` | `players: []` — **indistinguishable from "no players on court"** except via `player_status` |
| racket | `[[]…]` | `rackets: []` |
| shuttle | `[[]…]` | `shuttle: null` |
| shot_boundary | `(False, 0.0)` | **a real cut becomes invisible; tracks continue across it** |
| tracker | `[]` | `players: []`, `player_status="FAILED"` |
| player_filter / continuity | `None` | silently skipped, counted only |
| shot_features | empty record + `R_COMPONENT_FAILED` | reason code present |
| shuttle_validity | NOT_EVALUATED record, **shuttle returned untouched** | fail-closed for a removal-only layer — correct |
| aggregate records failing schema | **replaced** by `{"status":"REFUSED_BY_SCHEMA","validation_status":"NOT_VALIDATED","error":…}` | never dropped, never published as-is — correct |
| `AnalyticsScopeError` | **NOT guarded — propagates** | deliberate: a cross-video record must not be absorbed under an existing player id |
| `S.validate(rec)` | **NOT guarded — propagates** | **kills the whole analysis** |

Other swallow sites in `scripts/analyse_video.py`:

- `:296-299` annotation write → `writer["error"]` (*"Annotation is a convenience. Losing it must never lose the analysis"*)
- `:332-336` **whole persistent-identity resolution** → `result["player_identity_error"]`, raw tracker-derived players published instead
- `:247-253` frame-count probe → `total=None` (progress bar only)

---

## 4. Duplicate / dead / divergent paths

| Finding | Detail |
|---|---|
| **3 entry points over one pipeline class** | `scripts/analyse_video.py` (production, full stack) · `scripts/run_unified_pipeline.py` (raw yaml, layers off, `pipeline_mode=production`) · `scripts/run_production_full_stack.py` + `run_experimental_full_stack.py` (harnesses). They produce **different record shapes** from the same code |
| **Divergent output locations** | production → `outputs/analysis/<session>.jsonl`; benchmark CLI → `outputs/perception/<video_id>.jsonl` + `.summary.json`; legacy `pipeline.py` → one monolithic incompatible JSON |
| **`pipeline.py` is half-dead** | `main()` has no caller, but `src/components/rfdetr_backend.py:40` imports `as_list, nms, tile_origins, unpack` from it — a legacy module is a **production import** |
| **`infer_video.py`** | fully dead; re-implements tiling/NMS inline instead of reusing them |
| **Namespace coupling bug** | `scripts/analyse_video.py::StageCounters.observe` (`:103-112`) reads downstream statuses **only** from `rec["experimental_analytics"]`. Correct for production *because* production is forced experimental — but every downstream stage reports `reached: False` for any record made in true `production` mode. The UI's stage indicators are coupled to the experimental namespace |
| **Experimental code in the production path** | `src/experimental_full_stack.py` is imported and called by `scripts/analyse_video.py:200,225` and `scripts/resolve_player_identity.py:33-40` |
| **Dead appearance-identity cluster** | `src/components/player_identity_appearance.py` + `jersey_color_detector.py`, `jersey_number_detector.py`, `player_appearance_embedding.py`, `player_crop_service.py`, `shoe_color_detector.py`, `shorts_color_detector.py` — zero matches in `src/identity/` |
| **Retired UI still wired** | `streamlit_app/_retired_pages/01_Video_Analysis.py:144` still calls `start_analysis` |
| **The `.jsonl` / UI disagreement** | contact + stroke events exist only in the UI, computed at render; the stored frame records contain neither |

---

## 5. Measured latency (RTX 3060 12 GB, 4 real clips, `PRODUCTION_FULL_STACK_BENCHMARK.json`)

| Stage | ms/frame (range across 4 clips) |
|---|---|
| **shuttle_inference** | **203.06 – 204.47** ← dominant |
| racket_inference | 31.30 – 31.46 |
| court_inference | 17.61 – 45.77 |
| person_inference | 14.42 – 15.10 |
| pose | 17.90 – 32.16 |
| assemble_validate | 19.28 – 33.85 |
| preprocess_court | 9.03 – 10.21 |
| shot_boundary | 0.76 – 1.54 |
| tracker_update | 0.35 – 0.53 |
| pose_quality_gate | 0.27 – 0.55 |
| identity | 0.06 – 0.09 |
| all 9 downstream layers | p50 **0.1748**, p95 0.2549, p99 0.3159 (CPU) |
| **end_to_end_frame** | **307.70 – 334.31** |

| | |
|---|---|
| **FPS end-to-end** | **2.961 – 3.233** |
| **Peak VRAM** | **2116.4 MB** of 12287.5 (identical on all 4 clips) |
| RSS delta | +60.77 MB; VRAM delta 0.0 |
| CPU | 58.4 % → 86.4 % |
| `real_time_claim` | **"NONE"** — *"roughly a tenth of real time"* |

Extrapolated wall-clock at 3.1 FPS (not measured directly — the longest measured run is
6,000 frames):

| Source length @ 30 fps | Frames | Est. processing time |
|---|---|---|
| 30 s | 900 | ~4.8 min |
| 60 s | 1,800 | ~9.7 min |
| 5 min | 9,000 | ~48 min |
| 30 min | 54,000 | **~4.8 h** |
| 60 min | 108,000 | **~9.7 h** |

`pipeline_service.AnalysisRun.run()` has `timeout_seconds = 3600.0`, so **any source longer
than roughly 6 minutes of footage will hit `ANALYSIS_TIMEOUT`** at default settings.

---

## 6. Provenance recorded per run

In the manifest (`src/unified_pipeline.py:544-561`): `schema_version`, `video_id`, `device`,
`fp16`, `chunk`, `records_written`, `model_load_seconds`, `wall_seconds`, `fps_end_to_end`,
`peak_vram_mb`, `stage_timing`, `diagnostics_totals`, `component_failures`, `tracking`,
`shuttle_temporal_filter`, `models`, plus per-layer `stats()`.

**Absent from every production result:** git commit, code hash, config hash, dataset hash,
ground-truth hash, dependency versions, Python/torch/CUDA version, GPU name, random seed.
See §Reproducibility in `FINAL_PRODUCTION_READINESS_AUDIT.md`.

---

*End of execution graph.*
