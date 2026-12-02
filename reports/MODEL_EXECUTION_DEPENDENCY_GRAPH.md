# Model execution dependency graph

For engineers working on the analysis pipeline. Date: 2026-11-12. Built from the code paths
actually executed, not from earlier reports:

- the production configuration that `scripts/analyse_video.py` builds;
- the end-to-end run in `tests/test_full_validation_pipeline.py`;
- the dashboard's `contact_stroke_service.analyse`.

## 1. Two execution phases

An analysis runs in two separate places.

1. **Perception and analytics: one pass over the video, in a subprocess.** The dashboard starts
   `scripts/analyse_video.py` (`pipeline_service.AnalysisRun`, 3,600 s timeout). That script
   drives `src/unified_pipeline.py:UnifiedPerceptionPipeline`, which writes one record per frame to
   `outputs/analysis/<session>.jsonl`. It then runs the persistent-identity post-pass
   (`src/components/player_identity.py:resolve_analysis`).
2. **Contact and stroke: at display time, in the dashboard process.**
   `streamlit_app/services/contact_stroke_service.analyse` reads the stored records and runs the two
   temporal models (contact TCN, stroke TCN). It also builds the rally block. The result is cached
   per session (`st.cache_data`).

```mermaid
flowchart TD
    V[Video file] --> G{video_eligibility_service<br/>owner policy UNRESTRICTED for analysis}
    G -->|refused under RECORDS policy| X[VIDEO_NOT_ELIGIBLE]
    G --> R[VideoReader<br/>one frame timeline]
    subgraph P1 [Phase 1: scripts/analyse_video.py subprocess, one pass]
      R --> PRE[preprocess_detect 640x640]
      PRE --> PD[rt.person-detector<br/>player_tracking/person_detector.py]
      PRE --> RD[rt.racket-detector<br/>rfdetr_backend.load_rfdetr]
      PRE --> SD[rt.shuttle-detector<br/>rfdetr_backend, 256 px tiles]
      R --> CK[rt.court-keypoints<br/>player_tracking/court_mapper.py]
      PD --> TR[PlayerTrackerComponent<br/>ByteTrack + recovery + PlayerFilter]
      CK --> TR
      TR --> PO[rt.pose-vitpose-b<br/>detected players only]
      TR --> ID[identity layer in-pipeline]
      SD --> CC[contact candidate layer<br/>rule-based, experimental]
      RD --> CC
      CC --> CE[contact event segmentation + attribution<br/>experimental]
      CE --> SF[shot features / shot classification<br/>experimental]
      CE --> RS[rally segmentation layer<br/>experimental]
      TR --> PA[player performance analytics]
      PA --> MA[match analytics, observe only]
      TR --> J[(records .jsonl)]
      PO --> J
      CK --> J
      SD --> J
      RD --> J
      RS --> J
      J --> PI[persistent identity post-pass<br/>match mode singles/doubles]
      PI --> AJ[(analysis .json)]
    end
    subgraph P2 [Phase 2: dashboard process, at display time]
      AJ --> SLOT[doubles_slot_service.view<br/>S1/S2 or D1-D4 + PlayerPerformanceAnalytics]
      J --> CS[contact_stroke_service.analyse]
      CS --> CT[rt.contact-detector<br/>offline TCN, src/contact/detect.py]
      CT --> ST[rt.stroke-classifier<br/>offline TCN, src/stroke/stroke_inference.py]
      CS --> RB{rally block}
      RS -.pipeline rallies preferred.-> RB
      CT -.else src.rally over TCN contacts.-> RB
      SLOT --> VIEWS[25 dashboard views]
      CS --> VIEWS
      VIEWS --> COACH[AI Coach<br/>deterministic facts, optional Ollama rewrite]
      COACH --> OL[cond.ai-coach qwen2.5:1.5b<br/>out of process]
      J --> SB[scoreboard OCR<br/>manual calibration, AI Lab page]
    end
```

## 2. The 15 model roles

**Abbreviations used in the Packaging column:**

- **PE**: PENDING_EVIDENCE
- **RR**: REPLACEMENT_REQUIRED
- **RO**: RESEARCH_ONLY
- **BL**: BLOCKED

| Role | Loaded by (verified) | Called from | Consumers of its output | Default production run | Packaging |
| --- | --- | --- | --- | --- | --- |
| rt.person-detector | `player_tracking/person_detector.py:PersonDetector` (wrapped by `src/components/detectors.py:PersonComponent`) | unified pipeline, every frame | tracker, pose crops, slots, analytics | yes | PE |
| rt.racket-detector | `src/components/rfdetr_backend.py:load_rfdetr` | unified pipeline | contact candidate layer, racket association (off), attribution | yes | PE |
| rt.shuttle-detector | `rfdetr_backend.py` (tiled) | unified pipeline | contact candidates, shuttle record, contact/stroke TCN windows | yes | PE |
| rt.court-keypoints | `player_tracking/court_mapper.py:CourtMapper` | unified pipeline | court positions, player filter, every metric in metres | yes | RR |
| rt.pose-vitpose-b | `src/components/pose_estimator.py` (HF snapshot, pinned revision) | unified pipeline, detected players only | contact/stroke TCN features, identity | yes | PE |
| rt.contact-detector | `src/contact/detect.py:ContactDetector.load` | `contact_stroke_service.analyse` (dashboard) | stroke classifier, rally block, coach, reports | at display time | RR |
| rt.stroke-classifier | `src/stroke/stroke_inference.py:StrokeClassifier.load` | `contact_stroke_service.analyse` | strokes/shots views, coach event answers | at display time | RR |
| cond.llm-narration | `src/llm_performance_analysis/model_runtime.py` | only with `enable_llm` (False in production config) | AI performance analysis | no | PE |
| cond.ai-coach (Ollama) | HTTP to 127.0.0.1:11434 | `ai_coach/coach_service.py` | coach rewrite; validator rejects or shows | when Ollama runs | PE |
| cond.jersey-vlm | HTTP to Ollama | identity V6 evidence | identity (gates off) | no | RO |
| cond.jersey-ocr-easyocr | `jersey_number_detector.py` | identity | identity (gates off) | no | RO |
| cond.person-reid | `src/identity/person_reid.py` | identity | none (no approved model) | no | BL |
| cond.shuttleset22-tabular | `stroke_classification_service.py` (joblib) | Stroke Classification view | that view only; refuses this pipeline's features | no | RO |
| cond.nine-class-temporal | `src/stroke_temporal/inference.py` | none (no checkpoint) | none | no | PE |
| cond.doubles-hitter-stroke | `src/doubles_stroke/inference.py` | none (no checkpoint) | none | no | PE |

All six repository checkpoints matched their registry SHA-256 on disk on 2026-11-12. ViTPose was
verified by the pose evaluator's digest check before and after the run.

## 3. Duplicate and parallel paths (verified)

| Capability | Paths that exist | Which one the user sees |
| --- | --- | --- |
| RF-DETR loading | `player_tracking/person_detector.py` (person) and `src/components/rfdetr_backend.py` (racket, shuttle); legacy `pipeline.py` constructs its own | person and racket/shuttle use different code paths |
| Contact detection | (1) pipeline contact-candidate layer, rule-based, experimental; (2) contact TCN in the dashboard; (3) `src/contact_events` trajectory layers (flag-gated, evaluation scope only) | (2) for contact counts; (1) feeds the pipeline's rally layer |
| Rally segmentation | (1) pipeline rally layer over rule-based contacts; (2) `src/rally` segmenter over TCN contacts | (1) when it published rallies, else (2) |
| Stroke / shot type | pipeline shot classification (experimental), stroke TCN, ShuttleSet22 tabular, nine-class and doubles slots (untrained) | the stroke TCN |
| Player identity | in-pipeline identity layer; persistent post-pass (legacy / V4 / V5 / V5.1 / V6 / persistent modes); `doubles_slots` canonical view | the canonical slots (S1/S2, D1-D4) |
| Analysis loading | `pipeline_service.load_analysis` is defined twice; the second definition (line 652) replaces the first (line 547) | the second |

## 4. Device and fallback behaviour

- **`device: auto`.** `unified_pipeline.py:145`, `court_mapper.py:70`, `contact/detect.py:380` and
  `stroke_inference.py:267` silently choose the CPU when CUDA is absent. The run records `device`
  in its metadata, but nothing warns the user, and the runtime estimate assumes the GPU.
- **Commercial mode.** In `commercial_production` the model guard refuses every unapproved weight
  file. Each loader then reports an explicit error; none falls back to another model
  (`reports/RELEASE_READINESS_REPORT.md`).
- **Component failures.** Failures inside the pipeline are isolated per component and counted in
  `component_failures` with status FAILED, never converted into empty detections silently. The
  end-to-end runs here recorded 0.
