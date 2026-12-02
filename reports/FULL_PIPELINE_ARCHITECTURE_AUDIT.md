# Full pipeline architecture audit

For engineers and the project owner. Date: 2026-11-12. Commit `d516b48` plus uncommitted
changes. Each statement below was checked against the current code or an executed run in this
round; where an earlier report disagrees, the code wins and the disagreement is listed in §6.

The diagram and the 15-role table are in `reports/MODEL_EXECUTION_DEPENDENCY_GRAPH.md`.

## 1. Entry points

| Entry point | What it starts | Verified how |
| --- | --- | --- |
| `run_coach_dashboard.py` → `streamlit_app/dashboard/app.py` | the coach dashboard (25 views, `VIEWS` table) on 127.0.0.1:8502; the Docker image runs it on 0.0.0.0:8502 | AppTest rendering of all 25 views (`evaluation/benchmarks/dashboard_views.py`) |
| `scripts/analyse_video.py` | one analysis, as a subprocess of the dashboard (`pipeline_service.AnalysisRun`) | its configuration reproduced in `tests/test_full_validation_pipeline.py`, 8 checks pass |
| `run_dashboard.py`, `run_local_analysis.py` | the technical dashboard and the local-analysis app | not exercised this round |
| `scripts/evaluation_scope.py` | the contact evaluation scope (8538) | not exercised; 0 videos cleared for evaluation |
| `pipeline.py` | legacy perception entry point (shuttle threshold 0.35, not the validated 0.55) | not on any production path |

## 2. The production analysis path, stage by stage

The production configuration is the one `analyse_video.py` builds:

- `config/unified_pipeline.yaml`;
- `EFS.build_production_config` with the badminton domain declared;
- `apply_validated_thresholds`.

**Enabled in that configuration:** court, racket, shuttle, pose, identity, contact detection,
contact event segmentation, player-racket attribution, contact event attribution, shot feature
extraction, shot classification, rally segmentation, player performance analytics, match
analytics, and the experimental full-stack observer.

**Disabled:** racket association, player-racket-shuttle association, shuttle validity, and the
shuttle temporal filter.

Every layer after pose runs in `experimental` mode and stamps its records NOT_VALIDATED.

| Stage | Input | Output | Code | Tested this round |
| --- | --- | --- | --- | --- |
| Video validation | file path | CLEARED / REFUSED (owner policy UNRESTRICTED) | `video_eligibility_service.check_path`, `VideoReader` | test 08 |
| Frame extraction | file | `Frame(index, timestamp, image)` on the source timeline | `src/components/video_reader.py` | tests 01, 02 |
| Person / racket / shuttle detection | 640×640 preprocessed frames (shuttle: 256 px tiles) | boxes + confidences | `detectors.py`, `person_detector.py`, `rfdetr_backend.py` | person recall on licensed data; racket/shuttle not evaluable |
| Court detection | frame | 24 keypoints → validated image→court homography | `court_mapper.py` | rendered courts + invariant; **D1 fixed** |
| Player tracking | detections + court | tracks (confirmed/lost), `is_player` true/false/null, provenance detected/recovered/predicted | `player_tracker.py` (ByteTrack, recovery, PlayerFilter) | 12 synthetic scenarios |
| Pose | detected players only | 17 keypoints | `pose_estimator.py` | licensed dataset (real) |
| Shuttle trajectory | shuttle detections | per-frame shuttle record; temporal filter OFF | `unified_pipeline._shuttle_record` | stage contract only |
| Contact candidates / events | shuttle + rackets | experimental candidates, events, attribution | `contact_detection.py`, `contact_event_segmentation.py` | stage contract only |
| Rally segmentation (pipeline) | contact events, court, players, shuttle | experimental rally records | `rally_segmentation.py` | stage contract only |
| Player analytics | finished records | distance, speeds, coverage (MEASURED / NOT_VALIDATED) | `player_performance.py` | synthetic paths |
| Persistence | records | `outputs/analysis/<session>.jsonl` + `.json` (file-based; no database) | `analyse_video.py` | test 04 |
| Persistent identity | records | match mode, participants | `player_identity.resolve_analysis` | synthetic analysis |
| Canonical slots | analysis | S1/S2 or D1-D4 + per-slot analytics | `src/doubles_slots`, `doubles_slot_service.view` | 12 scenarios + synthetic analysis |
| Contact + stroke (TCN) | stored records | events with side, stroke label/status | `contact_stroke_service.analyse` | 30 + 20 synthetic rallies |
| Rally block | pipeline rallies, else TCN contacts | rallies with stroke counts | `contact_stroke_service._rally_block` | 20-rally stream |
| Scoreboard OCR | frames + manual calibration | readings, score events, games | `src/scoreboard` | 8 generated conditions; **D2 fixed** |
| Annotated rendering | frame + record | annotated video | `src/components/renderer.py` | test 05 |
| Dashboard | analysis + services | 25 views | `streamlit_app/dashboard` | AppTest, 2 states × 25 views |
| AI Coach | context + events result | deterministic facts, optional model rewrite | `services/ai_coach` | 8 questions × 3 repeats, real model |

## 3. Defects in the architecture (confirmed by execution)

| # | Finding | Evidence | State |
| --- | --- | --- | --- |
| A1 | Court validity was decided on one homography and another was published | 3 of 840 synthetic trials valid at ~0.16 m while publishing 0.52–0.89 m error | fixed (D1) |
| A2 | The registry named the wrong loader for the person detector | code: `PersonComponent` wraps `player_tracking/person_detector.py` | fixed (D4) |
| A3 | Contact side attribution (alternation prior) assumes no contact is missed | side accuracy 0.95 after a detected contact, 0.61 after a missed one, below the geometric cue alone (0.87) | open: needs a gap-aware decoder validated on real contacts |
| A4 | The player filter's 1.5 m court margin keeps a seated umpire 1.2 m outside the sideline as `is_player=true`; only the slot layer (0.7 m) removes it | `singles_spectators`: 229 false-positive player boxes at tracker level, 0 in slots | open: consumers reading `is_player` (pose, pipeline analytics, contact attribution) see the umpire |
| A5 | No smoothing of court positions: homography/foot jitter is integrated into distance and speed | 5 cm jitter: distance +56% to +141%; 15 cm: +212% to +303% | open: needs a smoother validated on real reference paths |
| A6 | Court validity does not bound extrapolation | near half hidden: valid on 100% of frames, 0.42 m median error at the true keypoints | open |
| A7 | Only offline (non-causal) contact and stroke inference exists; the online checkpoint is incompatible (`pre_frames` 30 vs 15) | load refused; baseline test failure | open (retraining) |
| A8 | Parallel paths for contact (3), rally (2), stroke (5), identity (several modes) | §3 of the dependency graph | open (maintainability) |
| A9 | `pipeline_service.py` defines `load_analysis` twice | lines 547 and 652 | open (file has user changes) |
| A10 | Scoreboard localisation is manual (per-video calibration on the AI Lab page) | `src/scoreboard/store.py` | open (feature gap) |
| A11 | Upload staging file shared by concurrent sessions | `store_upload_stream` | open (file has user changes) |

## 4. Exception handling and fallbacks

- **Component exceptions.** Inside the pipeline they are caught per component by
  `UnifiedPerceptionPipeline._guard`, counted in `component_failures`, and the stage is stamped
  FAILED. They are not hidden as empty detections. The end-to-end runs recorded 0.
- **CPU fallback.** It is silent. See `MODEL_EXECUTION_DEPENDENCY_GRAPH.md` §4.
- **Missing models.** The dashboard's contact and stroke layers report a missing model as
  `contact_error` / `stroke_error`. In `commercial_production` the model guard makes every
  unapproved load fail with an explicit error.

## 5. Repeated or unnecessary inference

| Path | Behaviour | Assessment |
| --- | --- | --- |
| Contact and stroke TCN | run at display time per dashboard session (cached per session, not persisted) | a new session re-runs them (≈1 s per 1,000 frames including the rally block; 7.0 s for 7,027 frames) |
| Every frame | runs every detector at `stride: 1` | the shuttle detector dominates (about two thirds of frame time, in line with earlier measurements; see `PERFORMANCE_BENCHMARK_REPORT.md`) |

## 6. Claims in earlier reports that are no longer accurate

| Earlier claim | Current state |
| --- | --- |
| "the upload box is shut (0 of every record)" | the owner's analysis policy (2026-11-03) makes analysis UNRESTRICTED. The records gate still governs annotation, training and formal evaluation |
| `rt.person-detector` loader `src/components/rfdetr_backend.py` (registry, inventory report) | corrected (D4) |
| "peak VRAM 2,116 MB looks like a recorded constant" | it is measured (`reset_peak_memory_stats` then `max_memory_allocated`). It is constant because the allocation pattern is: 2,116.4 MB in every run at 720p and 1080p, 4 s and 20 s |
