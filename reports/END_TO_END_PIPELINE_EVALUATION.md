# End-to-end pipeline evaluation

For engineers and the project owner. Date: 2026-11-12. Result label: **SYNTHETIC_ONLY** (generated
video).

No eligible real video exists, so the real flow from an authorised match video to an AI Coach
answer has never been validated on real footage.

## 1. How the path was exercised

| Part | How |
| --- | --- |
| Perception and analytics | `tests/test_full_validation_pipeline.py` builds the production configuration exactly as `scripts/analyse_video.py` does and drives `UnifiedPerceptionPipeline.run` with the same record and frame callbacks on rendered match video. Outputs go to a temporary folder; no session is registered |
| Dashboard and coach | a complete synthetic analysis (records + analysis JSON + persistent identity post-pass) is loaded into the real dashboard entry script (AppTest) and the real coach. See `DASHBOARD_VALIDATION_REPORT.md` and `AI_COACH_EVALUATION.md` |
| Integration record | `pipeline_end_to_end-*` in `evaluation/results/history/` |

## 2. Integration matrix

| Stage | Input | Output | Tested | Result | Evidence |
| --- | --- | --- | --- | --- | --- |
| Video validation | file path | CLEARED / REFUSED by the owner policy | yes | **pass**: UNRESTRICTED policy clears for analysis and says `product_cleared: false`; under RECORDS the file is refused before it is opened | test 08 |
| Frame extraction | file | frames on the source timeline | yes | **pass**: one record per frame, contiguous indices, timestamp = index / fps (to 0.1 ms) at 30 and 25 fps | tests 01, 02 |
| Person / racket / shuttle detection | frames | boxes | yes (contract) | **pass**: every frame carries detector status; 0 component failures. Rendered players are detected at confidence 0.11–0.53 | test 03, performance records |
| Player tracking | detections + court | tracks with provenance | yes | **pass**: Kalman predictions carry no detector confidence and no pose. Accuracy: `PLAYER_TRACKING_EVALUATION.md` | test 03 |
| Pose | detected players | 17 keypoints | yes | **pass**: detected players only. Accuracy on real data: `MODEL_EVALUATION_REPORT.md` | test 03 |
| Court calibration | frames | validated homography; court positions | yes | **pass**: positions only on valid courts. **Defect D1 fixed** | test 03, court records |
| Shuttle trajectory | detections | per-frame shuttle | contract only | temporal filter OFF; no interpolation | — |
| Contact (pipeline, rule-based) | shuttle + rackets | experimental candidates | contract only | no failure; no accuracy measured | — |
| Contact (TCN) / stroke | stored records | events + labels | yes | `SHUTTLE_TRAJECTORY_EVALUATION.md`, `STROKE_CLASSIFICATION_EVALUATION.md` | contact record |
| Rally segmentation | contacts | rallies | yes | `RALLY_SEGMENTATION_EVALUATION.md` | rally record |
| Match analytics | records | player measurements | yes | `MOVEMENT_ANALYTICS_EVALUATION.md` | movement record |
| Persistence | records | `.jsonl` + `.json` (files, no database) | yes | **pass**: reloads identically | test 04 |
| Annotated rendering | frame + record | video | yes | **pass**: one decodable frame per record; 3.7 ms/frame | test 05 |
| Resource lifecycle | completed and failed runs | released handles, freed VRAM | yes | **pass** (O8: no try/finally, but the handle is released once the error is handled) | test 06 |
| Failure recovery | truncated container | clean failure, next run complete | yes | **pass** | test 07 |
| Dashboard | analysis | 25 views | yes | `DASHBOARD_VALIDATION_REPORT.md` | dashboard record |
| AI Coach | context + events | answers | yes | `AI_COACH_EVALUATION.md` | coach record |

## 3. Investigated issues

| Issue | Finding |
| --- | --- |
| Schemas | no inconsistency found between stage outputs and consumers on the exercised path |
| Frame indexing | indices are source frame numbers |
| FPS | the frame rate comes from the container (25 and 30 fps checked) |
| Timestamps | rounded to 0.1 ms in the record |
| Track IDs vs canonical slots | raw track IDs are local; the dashboard uses canonical slots (S1/S2, D1–D4). The persistent identity layer's P-ids and the coach's court-half PLAYER_01/02 are separate numberings (open item O15) |
| Coordinate systems | image pixels for boxes and wrist association; court metres only through the validated homography |
| Missing court calibration | positions are absent, never guessed; analytics produces no distance (movement invariant) |
| Empty outputs | an empty stage is reported by status; component exceptions are counted as FAILED, never hidden as empty detections |
| Duplicate inference | none inside the pipeline (one pass). The dashboard re-runs the contact/stroke TCN per session (≈1 ms/frame) |
| GPU memory | no leak across three sequential runs (identical allocated peak; returns to baseline after `del`) |
| **Defect O7 (hash-pinned file)** | the pipeline's stage timing and failure counter accumulate across `run()` calls on one instance |
| **Defect D1 (fixed)** | the court homography published on valid frames was not the validated one |

## 4. Not covered

- The analysis subprocess launched from the dashboard (`AnalysisRun`). Its configuration is
  reproduced exactly here, but the Streamlit upload widget and the progress protocol were not
  exercised in a browser.
- Real footage, at any stage.
