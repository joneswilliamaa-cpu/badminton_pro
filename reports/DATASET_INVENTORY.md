# Dataset inventory

For the project owner and whoever reviews data rights. Generated 2026-11-10T18:36:16+00:00 from `config/dataset_provenance.json` (the registry built by `scripts/scan_dataset_provenance.py`). Every number below is computed from the registry; none is typed by hand.

## 1. Scope

**Scanned:** the whole working tree `E:\badmitnton` (virtual environments and `.git` excluded) and the external dataset folder `%LOCALAPPDATA%\badminton_pro\external_datasets`.

**Governed files:** every video, image, archive, model checkpoint and feature cache, identified by extension **and** by leading bytes, so a renamed file is still caught.

**Total: 169290 files, 102.54 GB.** Each was hashed with SHA-256. A rescan re-uses a recorded hash only when the file's size and modification time are unchanged.

| Location asked about | Found |
| --- | --- |
| datasets/ | not present; the data lives in `dataset/` (singular), `dataset_clean/` and `rfdetr_data/`. `datasets/MANIFEST.json` is new: it is the dataset-level index |
| data/ | `data/raw/broadcast` (50 yt-dlp downloads) and annotation/manifest folders |
| videos/, raw_videos/ | not present |
| outputs/, outputs/uploads/ | present: renders, frames, caches and 7 dashboard uploads |
| outputs/analysis/ | not present; analysis JSON lives in other `outputs/` folders and was not touched |
| model training directories | `runs/`, `outputs/*models*`, `outputs/stroke_training`, `models/`, `artifacts/` |
| Roboflow exports | `dataset/` (4 originals), `dataset_clean/` (2 modified copies + court_corner), `rfdetr_data/` (6 training exports) |
| extracted / cached frames | `badminton_dataset/extracted/bfmd` (11,317 BFMD frames); frames and crops across `outputs/` |
| ZIP / TAR archives | 2 zip archives in `badminton_dataset/raw/` (Fine-Badminton, VideoBadminton); about 12,600 `.jsonl.gz` caches |
| Docker build contexts | none existed before this round (no Dockerfile or .dockerignore anywhere) |
| Git-tracked media | none. The only tracked governed files are 2 `.npz` feature windows (section 5) |
| Git LFS objects | none: no `.gitattributes` LFS filter and no `.git/lfs` folder |
| symlinks / junctions | 0 |
| external dataset mounts | `%LOCALAPPDATA%/badminton_pro/external_datasets/S2DoublesDataset` (tabular, no governed media) |

## 2. By provenance status

| Status | Files | Size | By kind |
| --- | ---: | ---: | --- |
| RESTRICTED_BROADCAST | 11435 | 76.13 GB | archive 1, image 11317, video 117 |
| RESEARCH_ONLY | 14663 | 4.85 GB | archive 12564, checkpoint 96, feature 131, video 1872 |
| LICENSED_DATASET | 8314 | 460.07 MB | image 8314 |
| UNKNOWN_PROVENANCE | 3125 | 2.26 GB | archive 57, feature 187, image 2842, video 39 |
| NEEDS_LEGAL_REVIEW | 131753 | 18.84 GB | checkpoint 50, image 131702, video 1 |

The evidence rules are in `config/asset_collections.json`. The detailed classification is in `reports/FOOTAGE_CLASSIFICATION_REPORT.md`.

## 3. By collection

Each collection's per-file SHA-256 list, with each file's status and size, is `outputs/provenance/hashes/<collection>.sha256`. The aggregate is a SHA-256 over the sorted (path, SHA-256) pairs; it is abbreviated here and given in full in the registry.

| Collection | Layer | Files | Size | Status | Source | Licence | Intended use | Training dependency | Location | Aggregate SHA-256 |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- | --- |
| `broadcast-downloads` | - | 51 | 26.44 GB | NEEDS_LEGAL_REVIEW 1, RESTRICTED_BROADCAST 50 | yt-dlp downloads of the source videos ShuttleSet and BadmintonDB reference | none published for reuse (per-file record) | research: annotation alignment | - | repo: `data/raw/broadcast/` | `ec8251b8b4452657...` |
| `finebadminton20k-videos` | - | 29 | 19.88 GB | RESTRICTED_BROADCAST 29 | FineBadminton-20K (Hugging Face) | dataset card: apache-2.0; footage: BWF YouTube releases (the paper's own statement) | research | - | repo: `badminton_dataset/raw/finebadminton/` | `5ea20bede0126abe...` |
| `model-checkpoints` | - | 146 | 14.67 GB | NEEDS_LEGAL_REVIEW 50, RESEARCH_ONLY 96 | trained or fine-tuned by this project | see config/model_training_dependencies.json | inference / research | - | repo: `runs/`, `outputs/`, `models/`, `artifacts/` | `c8ec57a50f7449bf...` |
| `bfmd-videos` | - | 19 | 13.11 GB | RESTRICTED_BROADCAST 19 | BFMD (Badminton Full-Match Dense), YouTube broadcasts listed in Badminton_video_list.csv | NONE DECLARED; README: 'Video copyright belongs to BWF TV; do not redistribute' | research: contact and stroke model training and evaluation | checkpoint:contact-detector, checkpoint:stroke-classifier, checkpoint:experimental-stroke-models | repo: `dataset/BFMD_data/videos/`, `dataset/BFMD_data/videos_doubles/` | `fee6441286219dfa...` |
| `fine-badminton-zenodo` | - | 11 | 12.92 GB | RESTRICTED_BROADCAST 11 | Fine-Badminton (Zenodo) | CONFLICT: Zenodo record CC BY 4.0; shipped LICENSE and README CC BY-NC 4.0 | research: external validation | - | repo: `badminton_dataset/raw/fine_badminton_zenodo/` | `79d336e76559b9db...` |
| `bfmd-extracted-frames` | - | 11317 | 2.28 GB | RESTRICTED_BROADCAST 11317 | frames extracted from the 19 BFMD videos (frame_extraction_report: every extracted video is dataset 'bfmd') | inherits BFMD video: BWF TV, do not redistribute | research | - | repo: `badminton_dataset/extracted/` | `ca3ace9771030e93...` |
| `bfmd-feature-caches` | - | 12678 | 2.05 GB | RESEARCH_ONLY 12678 | feature windows and caches computed from BFMD and broadcast videos for the contact, stroke and serve research | inherits the source videos (BFMD: research only) | training / research caches | checkpoint:contact-detector, checkpoint:stroke-classifier | repo: `outputs/contact_windows/`, `outputs/stroke_windows/`, `outputs/stroke_multimodal/`, `outputs/stroke_alternatives/`, `outputs/phase5b/`, `outputs/phase5c/`, `outputs/phase5d/`, `outputs/phase5e/`, `outputs/phase5f/`, `outputs/phase5g/`, `outputs/phase5h/`, `reports/` | `c12cd254d239a332...` |
| `unclassified` | - | 2443 | 1.93 GB | UNKNOWN_PROVENANCE 2443 | not recorded | UNKNOWN | unknown | - | repo: (anything unmatched) | `dfb3b45fca63b7ab...` |
| `videobadminton` | - | 1873 | 1.80 GB | RESEARCH_ONLY 1873 | VideoBadminton (GitHub README Drive link) | LICENSE_UNKNOWN: no licence for the data; the paper (CC BY-NC-SA 4.0) says the data is available 'for research purposes' | research: serve inspection | - | repo: `badminton_dataset/raw/videobadminton/` | `80f0ac24db337462...` |
| `rfdetr-shuttle` | training_ready_export | 74791 | 1.72 GB | NEEDS_LEGAL_REVIEW 74791 | built by build_shuttle.py / build_shuttle_tiles.py from dataset/Shuttle.v2i.coco and dataset_clean/badminton.v1i.coco | inherits roboflow:shuttle-4sodm and roboflow:badminton-crsqf (both licence NEEDS_REVIEW, content NEEDS_REVIEW) | training: shuttle detector | checkpoint:shuttle-detector | repo: `rfdetr_data/shuttle_merged/`, `rfdetr_data/shuttle_tiled/`, `rfdetr_data/shuttle_targeted/` | `c20c22ed93fb338e...` |
| `external-validation-footage` | - | 6 | 1.58 GB | RESTRICTED_BROADCAST 5, UNKNOWN_PROVENANCE 1 | copies of operator-held videos for external validation | none recorded | research: external validation | - | repo: `validation_external/` | `6082f956b9efbc76...` |
| `rfdetr-person-only` | training_ready_export | 23997 | 1.22 GB | NEEDS_LEGAL_REVIEW 23997 | built by prepare_training.py from dataset_clean/badminton.v1i.coco | inherits roboflow:badminton-crsqf (CC BY 4.0 label, licence NEEDS_REVIEW, content NEEDS_REVIEW) | training: person and racket detectors | checkpoint:person-detector, checkpoint:racket-detector | repo: `rfdetr_data/person_only/`, `rfdetr_data/person_racket/`, `rfdetr_data/racket_clean/` | `6e76eb54594f826c...` |
| `dashboard-uploads` | - | 7 | 710.13 MB | RESTRICTED_BROADCAST 4, UNKNOWN_PROVENANCE 3 | videos uploaded through the dashboard (stored under the first 32 hex of their SHA-256) | none recorded | analysis input | - | repo: `outputs/uploads/` | `eceeff1b7c159193...` |
| `roboflow-shuttle-4sodm` | original_source | 10750 | 591.76 MB | NEEDS_LEGAL_REVIEW 10750 | Roboflow Universe workspace 'badminton-rojkf' ("Provided by a Roboflow user") | CC BY 4.0 | training: shuttle detector | checkpoint:shuttle-detector | repo: `dataset/Shuttle.v2i.coco/` | `7107da422ff65e7d...` |
| `clean-badminton-crsqf` | project_modified | 9900 | 501.93 MB | NEEDS_LEGAL_REVIEW 9900 | Roboflow Universe workspace 'my-workspace-ix0sm' ("Provided by a Roboflow user") | CC BY 4.0 | training source for rfdetr_data/ | checkpoint:person-detector, checkpoint:racket-detector, checkpoint:shuttle-detector | repo: `dataset_clean/badminton.v1i.coco/` | `18597a198bbfa6e1...` |
| `roboflow-badminton-crsqf` | original_source | 9900 | 501.93 MB | NEEDS_LEGAL_REVIEW 9900 | Roboflow Universe workspace 'my-workspace-ix0sm' ("Provided by a Roboflow user") | CC BY 4.0 | training: person, racket and shuttle detectors | checkpoint:person-detector, checkpoint:racket-detector, checkpoint:shuttle-detector | repo: `dataset/badminton.v1i.coco/` | `e6ff021fcc7d284f...` |
| `clean-pose` | project_modified | 4157 | 230.04 MB | LICENSED_DATASET 4157 | Roboflow Universe workspace "Badminton movement and Pose Estimation" (badminton-movement-and-pose-estimation) | CC BY 4.0 | evaluation: pose accuracy | - | repo: `dataset_clean/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco/` | `b7dc94a03f93fa46...` |
| `roboflow-pose` | original_source | 4157 | 230.04 MB | LICENSED_DATASET 4157 | Roboflow Universe workspace "Badminton movement and Pose Estimation" (badminton-movement-and-pose-estimation) | CC BY 4.0 | evaluation: pose accuracy | - | repo: `dataset/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco/` | `168e819fe4db3f79...` |
| `roboflow-shuttle-a3n01` | original_source | 2362 | 132.97 MB | NEEDS_LEGAL_REVIEW 2362 | Roboflow Universe workspace 'messi-z90nu' ("Provided by a Roboflow user") | CC BY 4.0 | training: court keypoint model | checkpoint:court-keypoints | repo: `dataset/shuttle.v1i.coco/` | `5ee9f546bbd90f90...` |
| `clean-court-corner` | project_modified | 694 | 39.04 MB | UNKNOWN_PROVENANCE 694 | Roboflow-style export (file names '*_jpeg.rf.<hash>.jpg'); no README, licence or source URL is kept with it | UNKNOWN | training: court-corner keypoint R-CNN (research) | - | repo: `dataset_clean/court_corner/` | `c060689d3f5b061e...` |
| `badminton-dataset-workspace` | - | 1 | 22.53 KB | NEEDS_LEGAL_REVIEW 1 | unified workspace over BFMD, ShuttleSet22, S2 and the Roboflow sets | mixed (see badminton_dataset/reports/license_and_usage_report.md) | research | - | repo: `badminton_dataset/` | `86ee61d7ad18e9ea...` |
| `external-s2-doubles` | - | 1 | 22.53 KB | NEEDS_LEGAL_REVIEW 1 | S2 Doubles (GitHub clone) | NONE DECLARED | research | - | external: `S2DoublesDataset/` | `cb4884dc9acf5b59...` |

## 4. Per-file records

`config/dataset_provenance.json` holds one record for every video, zip archive, checkpoint and feature cache: 2496 records. Each carries the fields the brief's schema asks for:

- identity: `asset_id`, `relative_path`, `sha256`, `size_bytes`, `media_type`;
- origin: `source`, `original_source_url`, `dataset_id`, `licence`;
- status: `rights_status` with `status_evidence`, `usage_permissions` (always empty), `quarantine_status`;
- use: `training_usage`, `commercial_usage`, `intended_use`, `training_dependency`;
- storage: `storage_root`, `modified_ns`.

Images and compressed JSON caches are summarised per collection, with their per-file hashes in the hash lists. The 2,842 quarantined images are listed by name in the quarantine manifests.

## 5. Git-tracked governed files

There are two: `asset_af940458f2448e43`, `asset_860b31227720325d`, the `.npz` feature windows `reports/bfmd_serve_windows.npz` and `reports/serve_integration_windows.npz`. They were computed from BFMD (RESEARCH_ONLY) and committed in `d516b48` (2026-11-04).

- They are not footage, and the packaging gate keeps them out of every image.
- **Untracking them needs an owner decision:** `git rm --cached` in a new commit, plus a separate decision about history that has already been pushed.
- No history was rewritten.

## 6. Duplicates and near-duplicates

- 42306 groups of byte-identical files, mostly training-export copies of dataset images.
  - Every group carries the strictest status of its members.
  - 6 groups were raised that way: RESEARCH_ONLY and UNKNOWN copies of research checkpoints.
- 10 near-duplicate **review signals**: the same broadcast recorded in two datasets, or the same frame count and fps with different bytes. They are review prompts and never changed a status.

