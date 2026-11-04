# Contact runtime evidence audit

**For:** engineers and the project owner.

**Date:** 2026-10-10. Read from the code and the stored artifacts; nothing was changed.

**Scope:** the path that produces the contacts and strokes a coach sees, from the video file to the screen.

## 1. The runtime path

**The coach dashboard is the only live contact path.** `config/unified_pipeline.yaml` does not control it: every contact, shot and rally layer there is `enabled: false`, and none of them is on this path.

```
run_coach_dashboard.py (port 8502)
 └ streamlit_app/dashboard/app.py, section "events" ("Contact & Stroke", production: True)
    └ views/contact_stroke.py
       ├ _models()      @st.cache_resource → contact_stroke_service.load_models()   (once per process)
       └ _analysis()    @st.cache_data(ttl=1800), keyed on the analysis cache key
          ├ pipeline_service.load_analysis(session)        outputs/analysis/<session>.json
          ├ pipeline_service.frame_records(session)        outputs/analysis/<session>.jsonl (≤ 100,000 lines)
          ├ contact_stroke_service.analyse(bundle, frames, analysis)
          │   ├ perception_to_evidence(frames)            players[].bbox, players[].pose.keypoints, shuttle.bbox, court.valid
          │   ├ court_frame_for(...)                      ONE static court: corner keypoints, else the inverted homography
          │   ├ ContactDetector.detect_video(...)         contact events (+ side association)
          │   ├ StrokeClassifier.classify_contact(...)    one stroke per contact
          │   └ _rally_block(...)                         pipeline rally records, else src.rally.segmenter over these contacts
          └ contact_identity_service.apply(...)           re-keys contacts to persistent players if a resolution exists
```

**When it runs:** at **display time**, over the stored per-frame records the pipeline wrote earlier. Perception is not re-run.

**Silent limit:** `frame_records` reads at most **100,000 lines**. An analysis longer than that (about 55 minutes at 30 fps) is cut off with no notice, and contacts beyond the cut are never detected.

## 2. The served models

| | contact | stroke |
|---|---|---|
| checkpoint | `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` | `outputs/stroke_models/BFMD_offline_tcn.pt` |
| architecture | TCN, 167,810 parameters, offline (reads 15 frames after the anchor) | TCN (`stroke_temporal_model/1`), 12 classes |
| input | 31-frame window × 96 features: shuttle 17, player 24, pose 46, interaction 6, context 3. **No racket feature** | 31-frame window × 104 features, with `*_present` masks |
| trained | 2026-09-18, `contact_trainer/1`, seed 20260918, video-level split of the 12 BFMD singles matches; hard negatives at ±2 to ±8 frames; test not read during training | 2026-09-18, `stroke_trainer/1`, BFMD singles, selected on validation macro-F1 |
| labels | BFMD human hit frames (`badminton_dataset/unified/annotations/contacts/contact_annotations.jsonl`), single annotator | BFMD human shot types (12 classes) |
| training evidence | **BFMD's annotation layers**: TrackNet shuttle trajectories (`shuttle_trajectories.jsonl`), BFMD pose, BFMD court | the same family |
| inference evidence | **live perception**: RF-DETR shuttle, ViTPose-base pose, the pipeline's court | live perception |
| thresholds | frame level 0.70 (in the checkpoint); **event level 0.80 served** (validation-calibrated sidecar, rule "best F1 with event recall ≥ 0.80"); NMS window 6 frames; candidate reach 3 frames; association margin 20 px | 0.50: a dashboard constant (`DEFAULT_STROKE_THRESHOLD`); the checkpoint declares none |
| rights | BFMD: research only, BWF video | same |

**The training/inference evidence gap is the structural fact behind the measured shortfall.**

- **Two different shuttle sources:** the detector learned contacts from TrackNet shuttle tracks that cover **96.18 %** of contact frames. It is served live RF-DETR detections, which on the consumed doubles set left 27 of 283 contacts with 0–3 detections nearby.
- **It was measured:** recall is 0.931 on annotation evidence vs 0.844 on live perception (the service's own model card), and 0.558 on unseen doubles (`CONTACT_DETECTION_EVALUATION.md`).

## 3. How each evidence type contributes

**Measured by the feature-arm ablation** (`reports/contact_ablation_report.md`; event level, tolerance 5 frames, unseen BFMD video, each arm at its own validation-calibrated threshold):

| arm | features | unseen recall | unseen precision | timing MAE |
|---|---|---|---|---|
| A: shuttle only | 20 | **0.9386** | 0.8972 | 0.611 frames |
| E: full (served) | 96 | 0.9309 | **0.9476** | **0.542 frames** |

**What each evidence type does:**

- **Shuttle evidence carries the recall.** The other 76 features buy precision and timing, and adding pose lowers recall slightly (by 0.0115).
- **The candidate bound:** a frame is scored only when a shuttle detection exists within 3 frames of it. A contact with no shuttle detection nearby is **never scored**. This is structural, not a low score.
- **Racket evidence contributes nothing** to the contact decision. The pipeline detects rackets (RF-DETR, threshold 0.45), but no racket feature exists: BFMD has no racket labels to supervise one.
- **Pose and motion** enter as court-projected wrist, elbow and shoulder positions, wrist speed and acceleration, and wrist-to-shuttle distance and closing speed.
- **Player association** (who hit) is separate:
  - first the nearest wrist in **image pixels**, with a 20 px margin;
  - then a side decoder under an alternation prior.

## 4. Frame clock and timestamps on this path

| step | what it assumes | where it breaks |
|---|---|---|
| the pipeline (`src/components/video_reader.py`) | `frame_index = int(start_sec × fps) + i` after an OpenCV `POS_FRAMES` seek; `timestamp = index / fps` | on a VFR file, OpenCV's `fps` is an average and its seek is inexact (`VIDEO_TIMESTAMP_VALIDATION.md`) |
| the dashboard (`_contact_rows`) | `timestamp_seconds = frame / fps` (fps from the analysis) | the same constant-rate assumption |
| BFMD labels | 0-based decode order, 30 fps | consistent with sequential decode on the doubles checked |
| High Serve labels | the annotation app's direct `POS_FRAMES` seek | 22 marks on two VFR videos disagree with perception by 1 to 3 frames |

## 5. What reaches the coach UI

- **Every peak ≥ 0.80 after temporal NMS** becomes a row with:
  - time (`frame / fps`) and frame;
  - a positional player reference (PLAYER_01 = far half, PLAYER_02 = near half), re-keyed to a persistent player when the identity layer has a resolution;
  - "Confidence" (the uncalibrated peak sigmoid);
  - the rally.
- **No abstention and no evidence check stand between the model and the screen.** The experimental candidate layer is not connected (an import walk from every entry point never reaches `src.contact_events`).
- **The confidence slider is a display filter.** Its default is 0.80; it hides rows and re-runs nothing, and it says so.

## 6. How confidence, uncertainty and missing evidence are reported

| what | how it is shown | gap |
|---|---|---|
| contact confidence | the per-row "Confidence", with the caption "the probability is an uncalibrated sigmoid" | uncalibrated; not a frequency of being right |
| model quality | an expander quoting recall 0.931 / timing 0.54 frames "on held-out BFMD footage", with a warning that the figures describe the model, not this video | **no precision is quoted** (the model card carries recall and timing only), and nothing describes performance on doubles, live perception or other broadcasts. On unseen doubles the measured figures are P 0.73 / R 0.56 |
| missing evidence | layer-level only: no court → the contact layer declines; no frames → declines | **no per-event missing-evidence or abstention reason**; an event found with almost no shuttle evidence looks like any other |
| player association | method shown; positional references explained | per-event association status is not shown |
| stroke uncertainty | "Unknown" below the stroke threshold, with a status breakdown | — |

## 7. Findings for the owner (nothing changed)

1. **The served contact model learned on one evidence distribution and runs on another.** It was trained on TrackNet shuttle tracks and served live RF-DETR detections. This mismatch, plus shuttle detection near contacts, is the dominant failure (Phase 2 report).
2. **The UI's model card quotes BFMD annotation-evidence recall** without precision and without the live-perception or doubles figures.
3. **Contact timestamps assume a constant frame rate** at every step.
4. **`frame_records` silently truncates at 100,000 frames.**
5. **Pose is ViTPose-base, not RTMPose** as the brief stated. No pose model was changed.
