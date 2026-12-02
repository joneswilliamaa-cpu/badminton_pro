# Model training-data provenance

For the project owner and whoever reviews licensing. Date: 2026-11-11.

- **Records:** `config/model_training_dependencies.json`, checked by
  `scripts/check_asset_dependencies.py` (result: CONSISTENT).
- **Training-data hashes:** the aggregate SHA-256 of each training collection, taken from
  `config/dataset_provenance.json`.
- **Licence status:** from `config/third_party_components.json`, which this round did not change.

**Quarantining or moving training videos does not change a model's status.** A model trained
on restricted footage stays restricted, whether or not the footage is still on disk. Every
checkpoint is preserved unchanged: none was moved, edited or retrained.

## 1. Summary

| Model | Role | Runtime | Training data | Restricted dependency | Commercial use | Packaging |
| --- | --- | --- | --- | --- | --- | --- |
| `checkpoint:contact-detector` | contact (hit) detector | yes | BFMD | **yes**: BWF TV broadcast | **COMMERCIAL_USE_BLOCKED** | NOT_APPROVED |
| `checkpoint:stroke-classifier` | stroke classifier | yes | BFMD | **yes**: BWF TV broadcast | **COMMERCIAL_USE_BLOCKED** | NOT_APPROVED |
| `checkpoint:court-keypoints` | court keypoints | yes | Roboflow shuttle.v1i | **yes**: content BLOCKED (broadcast frames) | **COMMERCIAL_USE_BLOCKED** | NOT_APPROVED |
| `checkpoint:person-detector` | player detector | yes | Roboflow badminton-crsqf | not known; content NEEDS_REVIEW | NEEDS_LEGAL_REVIEW | NOT_APPROVED |
| `checkpoint:racket-detector` | racket detector | yes | Roboflow badminton-crsqf | not known; content NEEDS_REVIEW | NEEDS_LEGAL_REVIEW | NOT_APPROVED |
| `checkpoint:shuttle-detector` | shuttle detector | yes | Roboflow shuttle-4sodm + badminton-crsqf | not known; content NEEDS_REVIEW | NEEDS_LEGAL_REVIEW | NOT_APPROVED |
| `checkpoint:experimental-stroke-models` | research arms (about 80 artefacts) | no | BFMD, ShuttleSet, FineBadminton-20K | **yes** | **COMMERCIAL_USE_BLOCKED** | NOT_APPROVED |
| `checkpoint:shuttleset22-tabular-baselines` | research tabular baselines (13 files) | no | ShuttleSet22 tables | annotations of BWF matches | NEEDS_LEGAL_REVIEW | NOT_APPROVED |
| `model:vitpose-base-simple` | pose | yes | upstream | weights Apache-2.0; upstream data not reviewed | NOT_APPROVED | NOT_APPROVED |
| `model:rf-detr-medium-base` | detector base weights | no (fine-tuned in) | upstream (COCO) | - | NOT_APPROVED | NOT_APPROVED |
| `model:qwen2.5-1.5b-instruct` | AI coach narration | no | upstream | - | NOT_APPROVED | NOT_APPROVED |

**Unmatched checkpoints:** none. Every checkpoint file in the repository maps to one of these
models; the 13 ShuttleSet22 files were the last to be added. An unmatched checkpoint would be
UNKNOWN_PROVENANCE, and the packaging gate refuses it.

## 2. Per model

### 2.1 Contact detector

- **Checkpoint:** `outputs/contact_models/contact_offline_h15_tcn_E_full.pt`, SHA-256
  `568aca8c8398b281c075dbee90bb8d711dcc14793a1464abe9350eb86590f4d4`, 704,469 bytes.
- **Architecture:** temporal convolutional network on 31-frame offline windows, 96 features per
  frame.
- **Training record:** `outputs/contact_models/contact_offline_h15_E_full_training_report.json`
  (contact_trainer/1, trained 2026-09-18, 12 videos split by video).
- **Training data:** BFMD.
  - `bfmd-videos`: 19 videos, 13.11 GB, aggregate `fee6441286219dfa…`, all RESTRICTED_BROADCAST.
  - Feature windows: `outputs/contact_windows/`, part of `bfmd-feature-caches`, RESEARCH_ONLY.
  - Annotations: `dataset/BFMD_data/annotations`, listed in `datasets/MANIFEST.json`.
- **Licence evidence:** BFMD declares no licence, and its README says "Video copyright belongs
  to BWF TV; do not redistribute" (`reports/bfmd_rights_assessment.json`).
- **Status:** COMMERCIAL_USE_BLOCKED. Its six sibling variants in `outputs/contact_models/`
  (h10, h20, online, and arms A/B/C) share the same data and status.

### 2.2 Stroke classifier

- **Checkpoint:** `outputs/stroke_models/BFMD_offline_tcn.pt`, SHA-256
  `cb4b12b225660c1cff0b21132426340717aaa1fbb189284d1db025317d5317d9`, 1,248,203 bytes.
- **Architecture:** temporal convolutional network on 31-frame offline windows, 104 features per
  frame.
- **Training record:** `outputs/stroke_models/BFMD_offline_training_report.json`
  (`source_dataset: "BFMD"`, 12 videos split by video).
- **Training data:** the same as 2.1.
- **Status:** COMMERCIAL_USE_BLOCKED. `BFMD_online_tcn.pt` shares it.

### 2.3 Court keypoint model

- **Checkpoint:** `outputs/court_full/production_all_clips/model/best.pt`, SHA-256
  `13b1db3f245423f20001b1f2ab55e4ac26fc3a8e8979c91ddee19203e3718309`, 56,948,651 bytes.
- **Architecture:** ResNet-18 keypoint regressor (ImageNet backbone), input 640.
- **Training record:** `outputs/court_full/production_all_clips/result.json`
  (`args.data = dataset/shuttle.v1i.coco`, 70 epochs, best epoch 20); log
  `runs_court_full_production.log`.
- **Training data:** `roboflow-shuttle-a3n01`, 2,362 images, aggregate `5ee9f546bbd90f90…`.
  - The record lists four clips; one is named "…-BWF-TV-1080p-h264-Trim".
  - The others are an all-India ranking tournament, a Kerala state ranking event and a Lin Dan
    vs Lee Chong Wei highlights video.
- **Licence evidence:** the CC BY 4.0 label is the uploader's. `dataset_attributions.json`
  records the third-party content as **BLOCKED**.
- **Status:** COMMERCIAL_USE_BLOCKED. The fold models in `outputs/court_full/` and
  `outputs/court_benchmark/` share it.

### 2.4 to 2.6 Person, racket and shuttle detectors

| Model | Checkpoint (SHA-256) | Resolution | Training-ready data | Source sets |
| --- | --- | --- | --- | --- |
| person | `runs/person_medium_768/checkpoint_best_total.pth` (`3da646f9…40b4`) | 768 | `rfdetr_data/person_only` | badminton-crsqf (via `dataset_clean`) |
| racket | `runs/racket_medium_1152/checkpoint_best_total.pth` (`94ce5838…2811`) | 1152 | `rfdetr_data/racket_clean` | badminton-crsqf |
| shuttle | `runs/shuttle_medium_1024/checkpoint_best_total.pth` (`f26ba4eb…92f2`) | 1024, 256 px tiles | `rfdetr_data/shuttle_tiled` | Shuttle.v2i + badminton-crsqf |

- **Base weights:** RF-DETR Medium (Apache-2.0).
- **Training configs:** `runs/<run>/training_config.json` and `hparams.yaml`.
- **Logs:** `runs/<run>/metrics.csv` and `runs_person.log`, `runs_racket.log`, `runs_shuttle.log`.
- **How the data was built:** `prepare_training.py` and `build_shuttle.py`.
- **Training-data hashes:**
  - `rfdetr-person-only`: 23,997 files, `6e76eb54…`;
  - `rfdetr-shuttle`: 74,791 files, `c20c22ed…`;
  - source sets: `e6ff021f…` (badminton-crsqf), `7107da42…` (shuttle-4sodm).
- **Status: NEEDS_LEGAL_REVIEW.** Neither Roboflow licence was confirmed online, and the footage
  behind the frames is not recorded. No record shows restricted footage, but none clears it
  either.

### 2.7 Research models

- **Experimental stroke models:** `outputs/stroke_training/`, `outputs/stroke_alternatives/`,
  `outputs/stroke_multimodal/`, `models/stroke_classifier/` and `outputs/stroke_models/experimental_*`.
  They were trained on BFMD and broadcast-derived serve corpora, so they are
  COMMERCIAL_USE_BLOCKED. They are not on the product route.
- **ShuttleSet22 tabular baselines:** `artifacts/shuttleset22/`. scikit-learn models on stroke
  tables (no video). NEEDS_LEGAL_REVIEW.

### 2.8 Pretrained upstream models

ViTPose-B, RF-DETR Medium and Qwen2.5-1.5B-Instruct are downloaded by their packages into user
caches, not stored in the repository. Their weights licences are Apache-2.0, VERIFIED in the
licensing audit. Their upstream training-data terms were not reviewed. None is approved for
packaging.

## 3. Runtime dependencies and the image

The production pipeline needs **seven runtime models**:

- contact detector, stroke classifier, court keypoints;
- person, racket and shuttle detectors;
- ViTPose.

**None is approved for packaging, and none is in the image.** The Dockerfile expects models on a
`/models` volume, but the code still loads them from repository paths such as `runs/…` and
`outputs/…`. A container started today would therefore have no models.

This is reported, not hidden:

- `validate_docker_context.py` prints every runtime model with its packaging status;
- `--release` mode **fails** until each model has a recorded decision.

The decisions are the owner's. For each model, one of:

| Decision | What it needs |
| --- | --- |
| `PACKAGED_APPROVED` | commercial approval for the model, its SHA-256 in `approved_checkpoints`, and a change to `packaging` in `config/model_training_dependencies.json` |
| `EXTERNAL_MOUNT_APPROVED` | the same approval, plus a code change so the model loads from `/models` |
| Replacement | a model retrained on cleared data (section 4) |

The three COMMERCIAL_USE_BLOCKED models cannot take either of the first two in a commercial
release.

## 4. Replacement training plans (proposals; nothing was retrained)

### 4.1 Contact detector

- **Option A: data.** Record first-party footage with a participant consent process
  (`config/first_party_recording_consent.json`; `docs/legal/CONTRIBUTOR_CONSENT_TEMPLATE.md`
  covers contributors, not players).
- **Option A: labels.** Annotate contacts through the existing annotation tooling, with blind
  double annotation.
- **Option A: training.** Retrain with the same feature schema (contact_temporal_features/1) and
  the frozen evaluation protocol.
- **Option B:** obtain a written licence from BWF (the broadcast owner) and the BFMD authors,
  covering commercial model training and distribution.
- **Either way:** the model is unusable commercially until A or B is in place. The current
  checkpoint stays for research.

### 4.2 Stroke classifier

The same as 4.1. Earlier work also established that the needed serve subtypes are missing from
every source with cleared video (`reports/HIGH_SERVE_DATA_REQUIREMENT.md`). First-party
recording has to cover those classes deliberately.

### 4.3 Court keypoint model

- **Option A:** re-annotate court keypoints on first-party or licensed footage. The court is a
  fixed geometry; the current model was trained on 2,362 images drawn from only four clips, so
  venue variety matters more than frame count.
- **Option B:** a written rights decision on the five source clips behind shuttle.v1i.
- **Option C:** use the calibration path that needs no learned court model (see the earlier court
  work).

### 4.4 Detectors (person, racket, shuttle)

These need a legal review, not necessarily retraining:

- confirm both Roboflow licences on the live pages;
- establish where the frames came from;
- if either fails, retrain on cleared data with the same recipes (`train_person.py`,
  `train_racket.py`, `train_shuttle.py`).
