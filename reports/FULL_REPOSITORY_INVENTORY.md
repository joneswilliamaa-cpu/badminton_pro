# FULL REPOSITORY INVENTORY

**Audit date:** 2026-10-08
**Audit mode:** READ-ONLY. No source, config, test, model, dataset or schema was modified.
**Repository root:** `e:\badmitnton`
**Git HEAD:** `bb4363a1748332b85c190694ee6cf3f865ceaac8` — "Fix README encoding and document the project", Mon Sep 14 2026, branch `main`
**Declared production identity:** `config/player_identity.yaml` → `player_identity.mode: legacy` — **CONFIRMED UNCHANGED**

---

## 0. How to read this document

Every row cites a file that was read or a command that was run. Where a fact could not be
established from the repository, the cell says `UNKNOWN` rather than a guess. Where the
repository's own documentation makes a claim that the code or filesystem contradicts, both
are shown and the contradiction is named.

Production-readiness classes used throughout:

| Class | Meaning |
|---|---|
| **A** | PRODUCTION READY — evidence of correctness on held-out data, tested, observable |
| **B** | PRODUCTION READY WITH RISK — works, but a named risk is unmitigated |
| **C** | VALIDATED BUT NOT PRODUCTION READY — measured, but a gate blocks it |
| **D** | EXPERIMENTAL — runs, uncalibrated or unvalidated |
| **E** | RESEARCH ONLY — not intended for a user |
| **F** | BROKEN |
| **G** | DEAD / UNUSED |
| **H** | UNKNOWN |

---

## 1. Scale of the repository

Measured by directory walk, excluding `.venv*`, `site-packages`, `__pycache__`:

| Area | Python files |
|---|---|
| `src/` | 328 |
| `scripts/` | 241 |
| `streamlit_app/` | 222 |
| `outputs/` (generated scripts/artifacts) | 55 |
| `tests/` (root) | 36 |
| `player_tracking/` | 18 |
| root-level loose scripts | ~90 |
| **Total (approx.)** | **~1,250** |

| Other | Count / size |
|---|---|
| Root-level `.md` + `.json` governance/report documents | **483** |
| `reports/` documents | ~300 |
| Test files (`test_*.py`) | **165** (164 in `src/tests` + `tests`, 1 in `tests/external_validation`) |
| `outputs/` total size | **13.8 GB** |
| Completed analysis sessions on disk | 13 |

`src/` subpackage breakdown:

| Package | .py | Role |
|---|---|---|
| `src/tests` | 131 | test suite (lives inside `src`, not `tests/`) |
| `src/components` | 32 | the perception + downstream layer implementations |
| `src/llm_performance_analysis` | 22 | governed LLM evidence layer |
| `src/eval` | 18 | evaluation harnesses, session registry |
| `src/stroke_alternatives` | 17 | experimental stroke model arms |
| `src/identity` | 16 | persistent player identity (legacy→V6-P) |
| `src/stroke_multimodal` | 13 | experimental multimodal stroke |
| `src/external_validation` | 11 | blind annotation app + frozen eval |
| `src/stroke` | 11 | stroke feature builder, train, inference |
| `src/contact` | 10 | contact detector train/infer |
| `src/rally` | 8 | rally corpus/eval |
| `src/stroke_decision` | 7 | rule-based stroke decision engine |
| `src/stroke_temporal` | 6 | temporal stroke classifier |
| `src/governance` | 4 | approval/threshold authority |
| `src/data`, `src/evaluation` | 3 each | dataset + eval helpers |
| `src/analysis`, `src/benchmarks`, `src/features`, `src/models`, `src/schemas`, `src/training` | 2 each | misc |

---

## 2. CRITICAL FINDING — the production tree is largely uncommitted

`git status --porcelain` returns **41 modified tracked files** and **several hundred
untracked paths**. The untracked set includes code and configuration that the production
path imports at runtime:

| Untracked path | Why it matters |
|---|---|
| `config/player_identity.yaml` | **the file that defines production identity mode** |
| `src/identity/player_identity.py` | the production identity resolver |
| `src/identity/player_identity_v5.py`, `_v5_1.py`, `_v6.py`, `_v6_crops.py`, `_v6_evidence.py`, `player_identity_production.py`, `track_purity.py`, `person_reid.py`, `player_identity_io.py`, `player_identity_overlay.py` | the whole identity stack |
| `src/components/player_identity.py` | `resolve_analysis`, called by `scripts/analyse_video.py` |
| `src/components/kinematic_validity.py` | live in `player_performance.py` |
| `src/features/`, `src/stroke/`, `src/stroke_temporal/`, `src/stroke_decision/`, `src/stroke_multimodal/`, `src/stroke_alternatives/`, `src/contact/`, `src/rally/`, `src/governance/`, `src/data/`, `src/models/`, `src/training/`, `src/analysis/`, `src/evaluation/`, `src/external_validation/` | all untracked |
| `streamlit_app/services/contact_stroke_service.py` | **the service that loads and serves the stroke checkpoint to users** |
| `streamlit_app/dashboard/views/contact_stroke.py`, `reports.py`, `stroke_analyst.py`, `stroke_classification.py` | live UI pages |
| `models/`, `reports/`, `artifacts/`, `data/`, `badminton_dataset/`, `bfmd_training/`, `stroke_classification/`, `stroke_governance/` | all generated/model artefacts |
| ~160 `scripts/*.py` | including every `player_identity_*` benchmark and calibration script |
| ~70 `test_*.py` | including `test_player_identity_production.py`, `test_stroke_*` |
| `config/stroke_taxonomy.production.json`, `config/temporal_stroke_classifier.json`, `config/stroke_*.json`, `config/video_source_licenses.json` | production contracts |

**Consequence:** the committed git history at HEAD does **not** describe the system that
runs. There is no code rollback point for the identity layer, the stroke service, the
production taxonomy or the UI. Classified **P0** in `PRODUCTION_BLOCKERS_FULL_AUDIT.md`.

---

## 3. Entry points

| Path | Purpose | Production? | Class |
|---|---|---|---|
| `streamlit_app/app.py` (via `run_dashboard.py`) | main dashboard, port 8501, loopback | **YES** | B |
| `streamlit_app/dashboard/app.py` (via `run_coach_dashboard.py`) | coach dashboard, port 8502, loopback | **YES** | B |
| `streamlit_app/services/pipeline_service.py` | upload validation + subprocess orchestration; runs **no** inference | **YES** | B |
| `scripts/analyse_video.py` | **the production runner.** Only invoked as a subprocess by `pipeline_service.AnalysisRun.command()` (`:345`) | **YES** | B |
| `src/unified_pipeline.py` | `UnifiedPerceptionPipeline` — one video, one pass, all models resident | **YES** | B |
| `src/experimental_full_stack.py` | `build_production_config()` is **called by the production path** (`scripts/analyse_video.py:225`) | **YES (see §5)** | D |
| `scripts/resolve_player_identity.py` | offline identity re-resolution over a stored analysis; no GPU | operator tool | B |
| `scripts/run_unified_pipeline.py` | second CLI over the same pipeline class; does **not** call `build_production_config`, so every downstream layer stays disabled and `pipeline_mode` stays `production` | benchmark | D |
| `pipeline.py` | superseded 4-pass runner. `main()` is dead, but the **module is a live production dependency**: `src/components/rfdetr_backend.py:40` imports `as_list, nms, tile_origins, unpack` from it | library only | G (as runner) / B (as library) |
| `infer_video.py` | third copy of detector-only logic, tiling re-implemented inline | none | G |
| `streamlit_app/_retired_pages/*.py` | retired UI, still contains `start_analysis` calls | none | G |
| `streamlit_app/manual_stroke_annotation_app.py`, `serve_review_app.py`, `high_serve_contact_app.py`, `external_validation_annotation_app.py` | annotation tools | internal | D |
| `scripts/run_production_full_stack.py`, `run_experimental_full_stack.py`, `benchmark_unified_pipeline.py`, + ~235 others | benchmarks, governance, dataset builders | none | E |
| root-level `court_*.py`, `train_*.py`, `build_*.py`, `validate*_*.py`, `shuttle_*.py` (~90 files) | historical training/validation scripts | none | E |

---

## 4. Production components — the per-frame stage order actually executed

Traced from `src/unified_pipeline.py`. GPU stages are batched per chunk (stateless); the
tracker and everything after it run **one frame at a time in decode order**.

### Per chunk (`run()` loop, `:460`)

| # | Stage | Call site | Model / config |
|---|---|---|---|
| 1 | frame decode | `VideoReader.chunks(self.chunk)` `:460` | chunk 8, stride 1 |
| 2 | shared detector preprocess | `preprocess_detect(im)` `:467` | `rfdetr_backend` |
| 3 | court preprocess + inference | `self.court.detect_chunk` `:477` | `outputs/court_full/production_all_clips/model/best.pt`, 24-point |
| 4 | person detection | `self.person.detect_chunk` `:484` | `runs/person_medium_768/checkpoint_best_total.pth`, RF-DETR, conf floor 0.10 |
| 5 | racket detection | `self.racket.detect_chunk` `:493` | `runs/racket_medium_1152/checkpoint_best_total.pth`, res 1152, thr 0.45 |
| 6 | shuttle detection | `self.shuttle.detect_chunk` `:503` | `runs/shuttle_medium_1024/checkpoint_best_total.pth`, 9-tile, thr **0.55** |

### Per frame (`_process_one`, `:668`)

| # | Stage | Call site | Status |
|---|---|---|---|
| 1 | shot boundary (**before** tracker) | `tracker.feed_shot_boundary` `:672` | MEASURED |
| 2 | tracker + recovery | `tracker.update` `:681` | ByteTrack + Kalman, MEASURED |
| 3 | player filter | `tracker.filter_players` `:690` | MEASURED |
| 4 | continuity lifecycle capture | `tracker.observe_continuity` `:696` | capture only; classifier never run (SAME_PLAYER F1 = 0.0) |
| 5 | court record | `_court_record` `:704` | MEASURED |
| 6 | court position | `_court_position` `:709` | solved once, shared |
| 7 | pose | `_pose_for` `:713` | ViTPose-base-simple, rev `a93ac0c6…`, quality gate ON |
| 8 | stable identity (within-video) | `_identity_for` `:716` | court-gated; `global_player_id` **always null** |
| 9 | player records | `_player_record` `:723` | — |
| 10 | racket objects | `S.make_object` `:725` | — |
| 11 | racket association | `_association_for` `:726` | **DISABLED** in config |
| 12 | player-racket attribution | `_attribution_for` `:735` | **ENABLED by `build_production_config`**, NOT_VALIDATED |
| 13 | shuttle select + temporal filter | `_shuttle_record` `:769` | filter DISABLED (measured to cost recall, buy nothing) |
| 14 | shuttle validity gate | `_shuttle_validity_for` `:773` | **DISABLED** |
| 15 | assemble frame record | `S.make_frame_record` `:775` | SCHEMA_VERSION `"1.0"` |
| 16 | player-racket-shuttle association | `_shuttle_association_for` `:797` | **DISABLED** |
| 17 | contact candidate (multi-frame) | `_contact_for` `:807` | **ENABLED**, NOT_VALIDATED, uncalibrated |
| 18 | contact event segmentation | `_segmentation_for` `:817` | **ENABLED**, NOT_VALIDATED |
| 19 | contact-event attribution | `_event_attribution_for` `:827` | **ENABLED**, NOT_VALIDATED |
| 20 | shot feature extraction | `_shot_features_for` `:837` | **ENABLED**, geometry MEASURED / semantics NOT_VALIDATED |
| 21 | shot classification | `_shot_classification_for` `:846` | **ENABLED**, one label `SHOT_CANDIDATE`, no model |
| 22 | rally segmentation | `_rally_for` `:855` | **ENABLED**, NOT_VALIDATED, no rally GT |
| 23 | player performance analytics | `_analytics_for` `:866` | **ENABLED**, movement MEASURED |
| 24 | match analytics | `_match_for` `:876` | **ENABLED**, NOT_VALIDATED |
| 25 | schema validation | `S.validate(rec)` `:885` | **NOT inside `_guard`** — a violation kills the subprocess |

### End of video (`run()` tail, `:541`)

`reader.release()` → manifest assembly (`schema_version`, `stage_timing`,
`diagnostics_totals`, `component_failures`, `tracking`, `models`) → `contact.flush()`
`:582` → `segmentation.flush()` `:589` → `rally.flush()` `:605` → `_analytics_records()`
`:614` → `_match_record()` `:626`.

Then in `scripts/analyse_video.py`: **persistent player identity post-pass**
(`CPI.resolve_analysis`, `:333`) → write `outputs/analysis/<session>.json` → emit
`@@RESULT@@`.

### At display time (NOT in the pipeline)

| Stage | Where | Note |
|---|---|---|
| contact detection (served) | `streamlit_app/services/contact_stroke_service.py:212` → `src.contact.detect.ContactDetector` | loads `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` (0.672 MB) |
| **stroke classification (served)** | same file, `STROKE_CHECKPOINT` `:65` → `src.stroke.stroke_inference.StrokeClassifier` | loads `outputs/stroke_models/BFMD_offline_tcn.pt` (1.19 MB) — **the source of the "Strokes" numbers users see** |

This is the single most important structural finding in the inventory: **the stroke labels
shown to users are not produced by the pipeline at all.** They are computed on page render
from the stored `.jsonl`, by a checkpoint the repository's own manifest marks `REJECTED`.
See §6 and `reports/STROKE_PRODUCTION_AUDIT.md`.

---

## 5. The production config is not the shipped config

`config/unified_pipeline.yaml` ships every downstream layer `enabled: false` with every
calibrated value `null`. **That file is not what runs.**

`scripts/analyse_video.py:225` calls `EFS.build_production_config(cfg, …)`
(`src/experimental_full_stack.py:661`), which:

1. calls `expand_experimental_config` → deep-merges `DECLARED_PARAMETERS` into all nine
   `DOWNSTREAM_LAYERS` (`src/experimental_full_stack.py:147-162`), force-enabling them;
2. sets `cfg["pipeline_mode"] = MODE_EXPERIMENTAL` (= `"experimental_full_stack"`), `:680`;
3. sets `cfg["experimental_full_stack"] = {"enabled": True, "allow_experimental_execution": True, …}`.

`DECLARED_PARAMETERS` is self-labelled
`DECLARED_FOR_MEASUREMENT = "DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED"` with the comment
*"EVERY VALUE HERE IS DECLARED FOR MEASUREMENT AND NONE IS CALIBRATED."*

Therefore `self.experimental` is **True on every production dashboard run**
(`src/unified_pipeline.py:283`), and all downstream records are written to a new top-level
`experimental_analytics` key instead of `system`.

`LAYER_SEMANTIC_STATUS` (`src/experimental_full_stack.py:185-196`) marks **all nine
downstream layers `NOT_VALIDATED`**, including `shot_feature_extraction` and
`player_performance_analytics`.

---

## 6. Models and checkpoints — existence verified on disk

| Model | Path | On disk | Size | Recorded SHA256 | Licence |
|---|---|---|---|---|---|
| Player (RF-DETR medium 768) | `runs/person_medium_768/checkpoint_best_total.pth` | YES | — | not in a manifest | in-house on CC BY 4.0 data; **attribution required, not emitted** |
| Racket (RF-DETR medium 1152) | `runs/racket_medium_1152/checkpoint_best_total.pth` | YES | — | not in a manifest | same |
| Shuttle (RF-DETR medium 1024) | `runs/shuttle_medium_1024/checkpoint_best_total.pth` | YES | — | not in a manifest | same |
| Court (24-point) | `outputs/court_full/production_all_clips/model/best.pt` | YES | — | not in a manifest | same |
| Pose (ViTPose) | `usyd-community/vitpose-base-simple` @ `a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45` | HF cache | — | `model.safetensors` sha256 pinned **in the config comment** | **NOT VERIFIED** |
| Contact detector | `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` | YES | 0.672 MB | — | **UNCERTAIN — trained on BFMD** |
| **Stroke classifier (served)** | `outputs/stroke_models/BFMD_offline_tcn.pt` | YES | 1.19 MB | `cb4b12b225660c1cff0b21132426340717aaa1fbb189284d1db025317d5317d9` (verified by me, matches manifest) | **UNCERTAIN — trained on BFMD** |
| Stroke classifier (9-class production) | `production_model_manifest.json` → `checkpoint_path: null` | **NO** | — | `null` | n/a |
| LLM (governed layer) | declared `Qwen2.5-1.5B`, local-only | UNKNOWN (probe not executed) | — | — | Apache-2.0 (verified locally) |
| LLM (shipped coach) | `Qwen2.5-1.5B-Instruct` Q4_K_M via Ollama `localhost:11434`, digest `65ec0654…` | UNKNOWN | — | declared digest checked at runtime | Apache-2.0 |
| ReID (V6 benchmark) | `person_detector_dinov2_backbone` | — | — | — | Apache-2.0, `LICENCE_VERIFIED_NOT_APPROVED`, **not enabled** |
| Jersey OCR (V6 benchmark) | `qwen3_vl_8b_ollama` | — | — | — | Apache-2.0, `LICENCE_VERIFIED_NOT_APPROVED`, **not enabled** |

`models/` contains **no production checkpoint** — only `models/stroke_classifier/README.md`
and 18 `.pt` files under `models/stroke_classifier/experimental/`.

---

## 7. Datasets

| Dataset | Source | Licence | Commercial | Status |
|---|---|---|---|---|
| `Badminton-Pose-Estimation-Keypoints.v1` | Roboflow Universe | CC BY 4.0 | Yes | VERIFIED — **attribution required, not emitted anywhere in the product** |
| `Shuttle.v2i.coco` | Roboflow Universe | CC BY 4.0 | Yes | same |
| `shuttle.v1i.coco` | Roboflow Universe | CC BY 4.0 | Yes | same |
| `badminton.v1i.coco` | Roboflow Universe | CC BY 4.0 | Yes | same |
| **`BFMD_data`** | **BWF TV broadcasts via YouTube** | **NO LICENCE FILE PRESENT** | **NO** | **`LICENSE_BLOCKED`** — dataset page states verbatim: *"provided solely for non-commercial academic research and must not be redistributed"*, *"All video content belongs to BWF TV"* |
| `ShuttleSet22` | research corpus | NO LICENCE FILE | UNKNOWN | NOT VERIFIED; not in production flow |

`reports/bfmd_rights_assessment.md` records **14.94 GB of BWF broadcast video held locally**
in `dataset/BFMD_data/videos` + `videos_doubles` as **real files, not symlinks**, protected
only by `.gitignore`. There is no packaging mechanism (`Dockerfile`, `.dockerignore`,
`MANIFEST.in`, `setup.py`, `pyproject.toml` all **ABSENT**), so any tree-copying packaging
step would include them.

---

## 8. Ground truth infrastructure

| Corpus | State | Evidence |
|---|---|---|
| Stroke / project ground truth | **`GROUND_TRUTH_NOT_READY`** | `PROJECT_GROUND_TRUTH_STATUS.json`: `ANNOTATION_COMPLETED: 0`, `DOUBLE_ANNOTATED: 0`, `APPROVED_GROUND_TRUTH: 0`, `eligible_reviewers: 0`, `first_failing_gate: HUMAN_ANNOTATED`, inter-rater `MEASURABLE: false` |
| Inter-rater policy | `INTER_RATER_POLICY_NOT_APPROVED`, all 7 required fields missing | same file |
| Identity human GT | **ABSENT** | `PRODUCTION_READINESS.json` gate 22: `FROZEN_HUMAN_PLAYER_IDENTITY.json` `exists: false`; `labels: "MODEL_MADE"` |
| Blind annotation | **NOT SATISFIED (F-ANN-1)** | gate 25: *"the store is last-write-wins across reviewers and the app shows everyone's labels as 'Your labels so far'"* |
| Reviewers | 1 active, **0 with identity scope**; 0 eligible domain reviewers for stroke | gate 21; `PROJECT_GROUND_TRUTH_STATUS.json` |
| Contact GT | none anywhere in the repo | `config/unified_pipeline.yaml` contact block: *"there is NO contact/hit ground truth anywhere in this repository"* |
| Rally GT | none | rally block: *"no rally ground truth exists anywhere in this repository"* |
| `ground_truth_hash` | **`null`** | `PRODUCTION_READINESS.json` → `hashes.ground_truth: null` |

---

## 9. Infrastructure — what exists and what does not

Verified by direct existence test:

| Artefact | Status |
|---|---|
| `.github/` (CI) | **ABSENT** |
| `.gitlab-ci.yml` | **ABSENT** |
| `.pre-commit-config.yaml` | **ABSENT** |
| `Dockerfile` | **ABSENT** |
| `docker-compose.yml` | **ABSENT** |
| `requirements.txt` | **ABSENT** |
| `pyproject.toml` | **ABSENT** |
| `setup.py` / `setup.cfg` | **ABSENT** |
| `pytest.ini` / `tox.ini` | **ABSENT** (pytest reports `inifile: None`) |
| `Makefile` | **ABSENT** |
| `environment.yml` | **ABSENT** |
| `.flake8` / `.ruff.toml` / `mypy.ini` | **ABSENT** |
| `.streamlit/config.toml` | PRESENT — loopback bind `127.0.0.1:8501`, `maxUploadSize 2048`, `gatherUsageStats false` |
| Database | **NONE.** Storage is `outputs/analysis/*.json` + `*.jsonl` on local disk |
| Health check / readiness endpoint | **ABSENT** |
| Monitoring / alerting | **ABSENT** |
| Structured logging | **ABSENT** in the production path (`print`/`emit` to stdout only) |
| Secrets in repo | **NONE FOUND.** No `.env`, `.pem`, `.key`, credential files. The only API key reference is `ROBOFLOW_API_KEY` read from `os.environ` (`scripts/prepare_roboflow_annotation_batch.py:45,409`) — correct pattern |

There are **four separate virtualenvs** in-tree (`.venv313`, `.venv-bench`, `.venv-gui`,
plus `.venv-bench`'s own) with no manifest describing which is authoritative. Measured
environment from a training report: Python 3.13.14, torch 2.13.0+cu126, Windows-11,
RTX 3060 — recorded in `outputs/stroke_models/BFMD_offline_training_report.json` but **not
pinned anywhere installable**.

---

## 10. Component-by-component inventory

### Perception

| Component | Path | Model/config | Measured | Class |
|---|---|---|---|---|
| Court detection | `src/components/detectors.py::CourtComponent` | 24-pt model, re-solves homography every frame | median court error **7.15 / 5.90 cm**, P95 **10.67 / 8.40 cm**, valid quadrilaterals **98.7 / 100 %** (2 folds) | **A** |
| Player detection | `detectors.py::PersonComponent` | RF-DETR 768, conf floor **0.10** (override), track creation gated at 0.70 | recall is the bottleneck (~30 % of frames lack detection); recovery 85.4 → 87.2 % evidenced availability | **B** |
| Tracking | `src/components/player_tracker.py` | ByteTrack + Kalman + recovery | 4 players → 4 IDs in every continuous shot; **0 confirmed in-play ID switches** (manual); 107 lost episodes; 26 tracks across 7 cuts. **MOTA/IDF1/HOTA NOT COMPUTED — no GT track ids** | **B** |
| Racket detection | `detectors.py::RacketComponent` | res 1152, thr 0.45 | frame-level **P 0.810 / R 0.613 / F1 0.698**; unseen clip P 0.818. *"finds rackets but localises them poorly"* | **B** |
| Shuttle detection | `detectors.py::ShuttleComponent` | 9-tile, thr 0.55 | frame-level **P 0.583 / R 0.723 / F1 0.646** at 0.35; promoted to 0.55 → **P 0.728 / R 0.677 / F1 0.702**; tile→frame precision drop **−19.4 pp** | **B** |
| Shuttle temporal filter | `shuttle_temporal_filter.py` | **DISABLED** | measured: every FP-removing setting removes more TPs. Correct default | **A** (as disabled) |
| Pose | `pose_estimator.py` + `pose_quality.py` | ViTPose-base-simple, rev pinned, batch 4, gate ON | AP **0.6446**, PCK@0.10 **0.8547**; **wrists 0.736 / 0.783** with p90 **71.2 px**; ~13.5 % whole-person mirrored, confidence does not separate; far-court 0.765 | **B** |
| Pose quality gate | `pose_quality.py` | `pose_quality_thresholds.json`, decision-locked | permanently restricts `shuttle_contact_determination` + `wrist_trajectory` at **every** level | **A** |
| Shot boundary | inside `player_tracker.py` | pixel-based | enables cut-aware tracking | **B** |

### Identity

| Component | Path | Production? | Class |
|---|---|---|---|
| `legacy` (= BASELINE v1) | `src/identity/player_identity.py`, `MODE_LEGACY` `:103`, `identity_version` → `"v1"` `:1048` | **YES — shipped** | **B** |
| Stable within-video identity | `src/identity/manager.py::StableIdentityManager` | YES; court-gated; `global_player_id` always null | **B** |
| V4 (`candidate`) | `player_identity.py` | opt-in only | **C** |
| V3 (`v3_rejected`) | `player_identity.py` | reproduction only — FAILED (IDF1 0.264 vs 0.810) | **E** |
| V5 | `player_identity_v5.py` | opt-in only | **C** |
| V5.1 | `player_identity_v5_1.py` | opt-in only | **C** |
| V6 | `player_identity_v6.py` | opt-in; both evidence sources OFF | **D** |
| V6-P + TrackPurity | `player_identity_production.py`, `track_purity.py` | **NOT reachable in production** | **C** |
| Cross-shot identity | `config/unified_pipeline.yaml` `identity.cross_shot` | **DISABLED**, all 3 thresholds `null` — corpus has **ZERO** SAME_PLAYER episodes | **H** (NOT_MEASURED) |
| Appearance ReID | `identity.appearance.mode: disabled` | measured ROC-AUC 0.948 (HSV) but added nothing; not promoted | **C** |
| Jersey OCR / person-ReID | `config/player_identity_jersey.yaml`, `_reid.yaml` | **nothing approved; both OFF** | **D** |
| Appearance identity cluster | `src/components/player_identity_appearance.py` + 6 helpers | imported **only** by a test and a config vocabulary lookup — **zero** matches in `src/identity/` | **G** |

### Stroke / events (served at display time)

| Component | Path | Class | Note |
|---|---|---|---|
| Contact detector (served) | `src/contact/detect.py` via `contact_stroke_service` | **D** | CONTACT_ACCURACY = NOT_MEASURED; no contact GT exists |
| **Stroke classifier (served)** | `src/stroke/stroke_inference.py` via `contact_stroke_service:212` | **F / D** | 12-class BFMD TCN, `production_status: REJECTED`, `test_partition_read: false` |
| Stroke feature builder | `src/stroke/feature_builder.py` | **B** | 104 features × 31 frames (pre 15 / post 15), masked not imputed, `causal_safe: false` |
| 9-class production taxonomy | `config/stroke_taxonomy.production.json` | **C** | `status: DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT` |
| In-pipeline `shot_classification` | `src/components/shot_classification.py` | **D** | one label `SHOT_CANDIDATE`; `model_version: null`; cannot name a stroke |
| Stroke decision engine | `src/stroke_decision/` | **E** | rule-based, experimental |
| Temporal / multimodal / alternative arms | `src/stroke_temporal/`, `src/stroke_multimodal/`, `src/stroke_alternatives/` | **E** | `src/stroke_multimodal/export.py:201` self-labels *"Not for production use"* |

### Analytics / downstream

| Component | Path | Enabled in production | Declared status | Class |
|---|---|---|---|---|
| `contact_detection` | `src/components/contact_detection.py` | YES (forced) | NOT_VALIDATED | **D** |
| `contact_event_segmentation` | `contact_event_segmentation.py` | YES (forced) | NOT_VALIDATED | **D** |
| `player_racket_attribution` | `player_racket_attribution.py` | YES (forced) | NOT_VALIDATED | **D** |
| `contact_event_attribution` | `player_racket_attribution.py` | YES (forced) | NOT_VALIDATED | **D** |
| `shot_feature_extraction` | `shot_features.py` | YES (forced) | output MEASURED / semantics NOT_VALIDATED | **D** |
| `shot_classification` | `shot_classification.py` | YES (forced) | NOT_VALIDATED | **D** |
| `rally_segmentation` | `rally_segmentation.py` | YES (forced) | NOT_VALIDATED | **D** |
| `player_performance_analytics` | `player_performance.py` | YES (forced) | movement MEASURED | **B** |
| `match_analytics` | `match_analytics.py` | YES (forced) | NOT_VALIDATED | **D** |
| `racket_association` | `racket_association.py` | **NO** | decision lock: NEEDS_IMPROVEMENT, P 0.7333, 4 false assoc | **C** |
| `player_racket_shuttle_association` | `shuttle_association.py` | **NO** | thresholds `null` | **H** |
| `shuttle_validity` | `shuttle_validity.py` | **NO** | thresholds `null`, observe-only | **H** |
| Kinematic validity | `src/components/kinematic_validity.py` | YES (via identity post-pass, `kinematic_validation: True`) | — | **B** |

### AI Coach / LLM

| Component | Path | Class | Note |
|---|---|---|---|
| Governed evidence layer | `src/llm_performance_analysis/` (22 files) | **C** | `mode` accepts only `experimental`; `emit`/`publish`/`answer_user` refused by name. **Cannot reach a user.** |
| Shipped coach | `streamlit_app/services/ai_coach/` | **B** | `Qwen2.5-1.5B-Instruct` Q4_K_M via Ollama; facts computed first, model only rephrases; 5-stage validator |
| Claim validator | `claim_validator.py`, `schema.py` | **A** | `FORBIDDEN_CLAIM_PATTERNS` blocks invented strokes/winners/weaknesses/verdicts; whole response discarded on any failure |
| Injection defence | `schema.INJECTION_PATTERNS` + delimited untrusted region | **A** | refuses rather than sanitises |
| Weakness detection | — | **MISSING** | "weakness" exists only as an intent keyword and a **forbidden output pattern** |
| Training plans | `streamlit_app/services/coach_recommendations.py` | **D** | 3-entry hardcoded `DRILL_MAPPING` (`:74`); no persistence, no completion, no progress, no re-evaluation |
| Multilingual | — | **MISSING** | no gettext/babel/i18n/locale anywhere |

### UI

| Page/view | Path | Class |
|---|---|---|
| Video analysis | `streamlit_app/pages/02_*.py`, `dashboard/views/overview.py` | **B** |
| Performance | `dashboard/views/performance.py` | **D** — unvalidated prediction counts in unbadged metric cards |
| Contact & Stroke | `dashboard/views/contact_stroke.py` | **B** — states plainly *"Every event on this page is a PREDICTION"* |
| Shots / Strokes / Stroke analyst | `views/shots.py`, `strokes.py`, `stroke_analyst.py` | **B** |
| Players | `views/players.py` | **B** |
| Rallies | `views/rallies.py` | **D** |
| AI Coach | `views/ai_coach.py` | **B** — intentionally hides per-turn model-vs-deterministic provenance |
| Reports | `views/reports.py` | **B** |
| Court heatmap | `dashboard/charts/court_heatmap.py` | **A** — raw observations, no smoothing, documented |
| Retired pages | `streamlit_app/_retired_pages/` | **G** |

---

## 11. Known-dead code

- `infer_video.py` — no importer.
- `pipeline.py::main()` — no caller (module still imported for pure helpers).
- `src/components/player_identity_appearance.py` + `jersey_color_detector.py`,
  `jersey_number_detector.py`, `player_appearance_embedding.py`, `player_crop_service.py`,
  `shoe_color_detector.py`, `shorts_color_detector.py` — test-only.
- `player_identity_registry.py`, `player_identity_evidence.py`, `player_identity_llm.py` —
  reachable only from `_retired_pages/` and tests.
- `streamlit_app/_retired_pages/` — whole directory.
- `_superseded/` — whole directory (untracked).
- ~90 root-level historical scripts and ~235 of 241 `scripts/*.py`.

---

## 12. Documentation

483 root-level `.md`/`.json` governance documents plus ~300 in `reports/`. Documentation
quality is **unusually high**: thresholds carry their selection provenance, negative results
are retained, and refusals are explained in-line. The problem is not absent documentation —
it is that **`README.md` and the document set describe intent and governance, not the
runtime**, and the runtime diverges (§5, §6). There is no single document that states "this
is what a production run executes" — which is why `reports/PRODUCTION_EXECUTION_GRAPH.md`
was produced by this audit.

---

## 13. Inventory-level risks

| # | Risk | Severity |
|---|---|---|
| 1 | Production identity config + code + stroke service + models are **untracked in git** | **P0** |
| 2 | Production runs in `experimental_full_stack` mode with 9 uncalibrated layers | **P0** |
| 3 | Served stroke checkpoint is `REJECTED` by the repo's own manifest, taxonomy-incompatible, never evaluated on test | **P0** |
| 4 | BFMD = `LICENSE_BLOCKED`; both served checkpoints are fitted on it | **P0** |
| 5 | 14.94 GB of BWF broadcast video in-tree with no packaging exclusion mechanism | **P0** |
| 6 | No CI, no dependency manifest, no container, no deployment artefact | **P0** |
| 7 | No human ground truth anywhere; `ground_truth_hash: null` | **P0** |
| 8 | `torch.load(..., weights_only=False)` on the two served checkpoints | **P1** |
| 9 | Dashboard has no authentication/authorization at all | **P1** |
| 10 | `session_id` derived from **filename only** → silent overwrite | **P1** |
| 11 | CC BY 4.0 attribution required and not emitted | **P1** |
| 12 | ~3.1 FPS end-to-end — ~1/10 of real time | **P1** |

---

*End of inventory. Companion documents: `PRODUCTION_EXECUTION_GRAPH.md`,
`PERCEPTION_PRODUCTION_AUDIT.md`, `IDENTITY_PRODUCTION_AUDIT.md`,
`STROKE_PRODUCTION_AUDIT.md`, `PRODUCTION_BLOCKERS_FULL_AUDIT.md`,
`FINAL_PRODUCTION_READINESS_AUDIT.md`, `PRODUCTION_AUDIT.json`.*
