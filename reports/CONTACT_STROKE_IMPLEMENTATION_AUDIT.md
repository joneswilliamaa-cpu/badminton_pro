# Contact and stroke: implementation audit

**For:** engineers working on contact detection, stroke recognition and rallies, and the project owner.

**Date:** 2026-10-10. Read from the repository. Nothing in this audit changes production.

## 1. What production actually runs

There are **two** contact paths, and the YAML flags only control one of them.

| | the dashboard's Contact & Stroke page (LIVE) | the unified perception pipeline layers (OFF) |
|---|---|---|
| entry point | `run_coach_dashboard.py` → `streamlit_app/dashboard/app.py`, section `events` (`production: True`) → `views/contact_stroke.py` → `services/contact_stroke_service.analyse()` | `scripts/analyse_video.py` / `run_unified_pipeline.py` → `src/unified_pipeline.py` with `config/unified_pipeline.yaml` |
| contact | `src.contact.detect.ContactDetector`, a learned TCN (`outputs/contact_models/contact_offline_h15_tcn_E_full.pt`, 167,810 parameters), offline 31-frame window, **no racket feature**, event threshold 0.80 from a validation-calibrated sidecar | `src/components/contact_detection.py` (rule-based, racket-proximity) and `contact_event_segmentation`: `enabled: false` |
| stroke | `src.stroke.stroke_inference.StrokeClassifier` with `outputs/stroke_models/BFMD_offline_tcn.pt`: 12 BFMD classes, 7 of the requested ones emittable, threshold 0.5 (a dashboard constant) | `shot_feature_extraction`, `shot_classification`: `enabled: false` |
| rally | `rally_service.summary()` if the pipeline wrote rally records, else `src.rally.segmenter` over the detected contacts with the calibrated BFMD policy | `rally_segmentation`: `enabled: false` |
| when | at **display time**, over the stored `outputs/analysis/<session>.jsonl` (perception is not re-run) | at analysis time |

**Consequence: "enable the contact layer" means two different things.**

- Setting `contact_detection.enabled: true` in `config/unified_pipeline.yaml` would not change what coaches see.
- What coaches see is controlled by the existence of the two checkpoints that `contact_stroke_service` loads.

**Both served models were fitted on BFMD**, whose terms are research-only (LICENSE_BLOCKED for production, `reports/bfmd_rights_assessment.md`). This is pre-existing and not changed here.

## 2. Reusable modules (reused, not rebuilt)

| module | what it gives | used by this work |
|---|---|---|
| `src/contact/detect.py` | `ContactDetector`; `temporal_nms`, which is greedy by probability, so a lower floor only adds peaks; `perception_to_evidence`; wrist-first association plus an alternation prior | wrapped unchanged by `src/contact_events/candidates.py` |
| `src/contact/evaluate.py` | `match_events`: one-to-one matching, mandatory tolerance, `EVENT_TOLERANCE` = 5 frames | the matcher of record |
| `streamlit_app/services/contact_stroke_service.court_frame_for` | production's court: the corner reader, then the homography fallback | evaluation uses it so the court is production's |
| `src/rally/segmenter.py` | `evidence_from_perception` and `segment` (Phase 13 records) | target of the rally adapter |
| `src/stroke/feature_builder.py` | 104 features per frame, a 31-frame window (pre 15 / post 15), `*_present` masks, "missing evidence is masked, not imputed", 0 racket columns (BFMD has no racket labels) | stroke work is gated (§6); not run |
| `src/stroke/model.py` | MLP, GRU and TCN backbones; `build_model(arch, n_classes, window, n_features)` | gated; not run |
| `src/components/shot_features.py` | grouped, unit-carrying geometry with MEASURED / MISSING / UNAVAILABLE / AMBIGUOUS / NOT_VALIDATED; disabled | not needed for this increment |
| `scripts/phase5e_unified_rebuild.perceive` | the span-perception runner | pattern reused for the doubles spans |

## 3. Annotation availability (details in `CONTACT_GROUND_TRUTH_READINESS.md`)

| source | contact labels | labelled by | reviewed | used to fit a contact detector | rights |
|---|---|---|---|---|---|
| BFMD singles | 11,301 hits plus 973 bounces and 210 net hits | human (dataset authors), 1 annotation per task | no | **yes**: trained, calibrated and tested the served detector | research only |
| BFMD doubles | 5,450 hits plus 583 bounces and 209 net hits, 7 matches | human, 1 annotation per task | no | no | research only |
| High Serve contact marks | 188 events (185 confirmed, 3 not visible) | human, 1 registered reviewer | no | no | broadcast, LICENSE_BLOCKED |
| external validation | 4 rows, 3 events | human | no | no | — |
| contact GT corpus | 66 packets, **0 settled** | — | — | — | — |

**No contact label in the repository has been independently reviewed by a second person.**

**`phase5b_serve_seed.flight_onset` is not a contact.**

- **What it measures:** shuttle departure from the server, from detections.
- **Its record against human contacts:** 28.5 % within ±3 frames and 44.8 % with no estimate, so it FAILED its pre-registered gate.
- **Status:** it is on the refused-sources list.

## 4. Data leakage risks

1. **BFMD singles is not independent of the served detector or the stroke models.**
   - All 12 matches were used for training, calibration or testing.
   - The "unseen" video has since been read by many studies, so it is no longer a first look.
2. **One player graph.** All 12 BFMD singles matches form one connected player component, so a player-disjoint split is impossible (`APPROVED_DATASET_CONFIGURATION.json`).
3. **High Serve marks vs BFMD:** 0 same-match risks and 18 one-player overlaps with the detector's training matches. Contact physics does not depend on identity; this is reported, not excluded.
4. **Doubles DEV vs FINAL_TEST:** they share one pair (Rankireddy/Shetty). DEV is used only for harness debugging, never tuning.
5. **Anchoring:** High Serve annotators saw the failed flight-onset suggestion (labelled as failed). Their marks disagree with it 123 times and agree twice, so anchoring is limited but not zero.
6. **Duplicate uploads:** two of the three stored analyses used for the parity check (`upload_84103b506e`, `upload_0e46ae10d1`) are the same video, so parity covers two distinct videos.

## 5. Runtime configuration

**Verified, not assumed:**

- `config/unified_pipeline.yaml` has every contact, shot and rally layer `enabled: false` (test 26).
- The dashboard path is live and is not governed by those flags (§1).
- The new experimental config, `config/contact_candidates.experimental.json`, ships `enabled: false`. **No production code reads it:** an import walk from the dashboard, `analyse_video.py`, `run_coach_dashboard.py` and `run_unified_pipeline.py` never reaches `src.contact_events` (test 25).

## 6. Taxonomies

| taxonomy | where | status |
|---|---|---|
| frozen 9-class | `config/stroke_taxonomy.production.json`, `stroke-9-class-v1`: smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve | "DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT" |
| frozen 7-class annotation contract | `STROKE_LABEL_SPECIFICATION.json` via `streamlit_app/services/stroke_annotation_service.py`: SMASH, CLEAR, DROP, DRIVE, LIFT, NET_SHOT, DEFENCE | pending domain approval; **not modified** |
| proposed 6-class experiment | smash, drop, clear, drive, net_kill, serve (plus serve subtype where supported) | defined in `src/contact_events/stroke_gate.py`; lift and net_shot are **excluded, never mapped** |
| served checkpoint | 12 BFMD classes | mismatches the 9 in both directions (memory: stroke-checkpoint-served) |

**Two version strings exist for the 9-class taxonomy:** `stroke-9-class-v1` (config) and `production_9_class_v1` (manual annotation manifests). This is recorded here, not reconciled.

## 7. Stroke baseline and known failures

- **Served model:** 0.688 end-to-end accuracy on 16 gradeable contacts (`reports/end_to_end_stroke_report.md`).
- **Experimental bake-off:** MLP 0.896 unseen macro-F1 on one video (`reports/STROKE_MODEL_BASELINE_REPORT.md`). No production stroke model exists.
- **Pre-existing failures:** `scripts/contact_stroke_tests.py baseline` ran 47 modules before this work's code could reach them; every new file is imported by nothing existing. Four failures, each attributed to something older than this round:

| module :: test | cause |
|---|---|
| `test_stroke_inference` :: `test_the_online_checkpoint_is_causal_safe` | `BFMD_online_tcn.pt` was fitted with `pre_frames=30`; the build uses 15 |
| `test_stroke_model_training` :: `test_11_a_stale_manifest_would_block_training` | stale training manifest |
| `test_rally_segmentation` :: `test_48_no_PROJECT_rally_ground_truth…` | flags 5 Fine-Badminton Zenodo CSVs (start/end columns) extracted in an earlier phase; none of this work's outputs |
| `test_bfmd_contact_recall` :: `test_24_the_project_corpus_remains_isolated` | `outputs/analysis` sessions written 2026-09-17 to 10-06 (`upload_84103b506e`, `upload_85833c4c32`, `upload_fbc41c248c`); this work wrote nothing there |

## 8. Changes proposed and made (the smallest safe increment)

All of it is new files. No existing contract, model, threshold or production configuration changed.

1. **`contact_ground_truth/1` plus read-only adapters** for every source, with validation. A model-made label is refused as truth, and so is any source on the refused list.
2. **`contact_candidate_event/1`:** the served detector wrapped unchanged.
   - Every above-threshold event is production's event; parity with production is verified.
   - Each event gets evidence references, named missing evidence and a status: CONFIRMED (the evidence the features need is present), UNRESOLVED (abstain, with reasons) or REJECTED (a sub-threshold peak, kept for review).
   - Racket evidence is reported and never decisive.
3. **An evaluation protocol:**
   - a frozen sampling plan and split, plus a leakage audit;
   - tolerance declared in milliseconds;
   - Wilson and Garwood intervals;
   - a write-once protocol;
   - FINAL_TEST read once.
4. **A rally adapter:** explicit, provenance-preserving and disabled by default.
5. **A stroke gate:** keeps stroke training and evaluation closed until contact quality is established, plus taxonomy-integrity and split-isolation checks.
