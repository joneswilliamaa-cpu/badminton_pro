# Runtime model inventory

For the project owner, legal reviewer and release engineers. Audit date: 2026-11-11.

- **Machine-readable record:** `config/runtime_model_registry.json` (schema `runtime_model_registry/1`), generated from measured hashes and the existing records; validated by `src/asset_governance/model_policy.py`.
- **How the models were found:** a static import graph from the two production entry points (the dashboard, `streamlit_app/dashboard/app.py`, and the analysis subprocess, `scripts/analyse_video.py`), intersected with every model-loading call in the code (`torch.load`, `RFDETRMedium(...)`, `from_pretrained`, `torch.jit.load`, `joblib.load`, `easyocr.Reader`, Ollama HTTP). Each loader's gate was then read in its config.
- **Hashes:** repository checkpoints from `config/dataset_provenance.json`, re-verified against the disk; upstream caches measured on this machine on 2026-11-11.

## 1. The count

**Seven model roles run in the default production configuration.** The brief's figure holds, but only for the default configuration. **Eight more roles are reachable from runtime code** and are off, absent, untrained or served by a separate process by default. They are inventoried so the packaging policy covers every loader; the count is not forced to seven.

| Tier | Roles | Meaning |
| --- | ---: | --- |
| `CORE_DEFAULT_ON` | 7 | runs by default (perception subprocess or dashboard display time) |
| `CONDITIONAL_PRESENT_IF_CACHED` | 1 | runs if the weights happen to be in the local cache |
| `CONDITIONAL_OUT_OF_PROCESS` | 1 | served by a local Ollama server, user-selectable |
| `CONDITIONAL_OFF` | 3 | gated off in config/player_identity.yaml; benchmark use only |
| `CONDITIONAL_REFUSES_OUT_OF_DOMAIN` | 1 | loads, but refuses this pipeline's feature domain |
| `CONDITIONAL_UNTRAINED` | 2 | no checkpoint exists; the loader abstains |

Not runtime roles (listed in the registry as upstream components): the RF-DETR Medium base weights (the fine-tuned checkpoints carry full weights) and the torchvision ResNet-18 ImageNet weights used to initialise the court model. The COURTSIDE visualisation package's own orchestrator also runs models, but it belongs to a separate app (port 8537); only its drawing modules are used by the dashboard, and the orchestrator is not in the image.

## 2. The seven core roles

| ID | Role | Architecture / framework | Version | Checkpoint SHA-256 | Size | Loader |
| --- | --- | --- | --- | --- | ---: | --- |
| `rt.person-detector` | player (person) detection | RF-DETR Medium (DINOv2 backbone, DETR decoder), 1 class; PyTorch via rfdetr 1.9.1 | runs/person_medium_768 best-total checkpoint (fine-tune of RF-DETR Medium) | `3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4` | 131.6 MB | `player_tracking/person_detector.py` (PersonDetector -> RFDETRMedium(pretrain_weights=...), via `src/components/detectors.py:PersonComponent`; corrected 2026-11-12, see `reports/DEFECT_REMEDIATION_REPORT.md` D4) |
| `rt.racket-detector` | racket detection | RF-DETR Medium, 1 class; PyTorch via rfdetr 1.9.1 | runs/racket_medium_1152 best-total checkpoint | `94ce5838f36a5d5a5cef4e7332ff3f10eadec97671ca9616776b8a088bb52811` | 135.9 MB | `src/components/rfdetr_backend.py` (RFDETRMedium(pretrain_weights=...)) |
| `rt.shuttle-detector` | shuttlecock detection | RF-DETR Medium on 256 px tiles, 1 class; PyTorch via rfdetr 1.9.1 | runs/shuttle_medium_1024 best-total checkpoint | `f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2` | 134.1 MB | `src/components/rfdetr_backend.py` (RFDETRMedium(pretrain_weights=...)) |
| `rt.court-keypoints` | court line keypoints (24 points) -> image-to-court homography | ResNet-18 keypoint heatmap regressor (court_model.CourtHeatmapNet), ImageNet-initialised backbone; PyTorch | outputs/court_full/production_all_clips (70 epochs, best epoch 20) | `13b1db3f245423f20001b1f2ab55e4ac26fc3a8e8979c91ddee19203e3718309` | 56.9 MB | `player_tracking/court_mapper.py` (CourtMapper.__init__ -> torch.load(weights_only=True)) |
| `rt.pose-vitpose-b` | 2-D human pose (17 COCO keypoints) per detected player | ViTPose-B, simple decoder; PyTorch via transformers 5.14.1 (VitPoseForPoseEstimation) | usyd-community/vitpose-base-simple @ a93ac0c67e0b7e2c55287d21d4c460c8f3c54d45 | `85375373893ddd3641f3912821073e53f5435f9e966e1dca59d004454bfe4fdf` | 343.7 MB | `src/components/pose_estimator.py` (VitPoseForPoseEstimation.from_pretrained(repo, revision, dtype)) |
| `rt.contact-detector` | racket-shuttle contact (hit) events from stored perception | temporal convolutional network over 31-frame offline windows, 96 features per frame (contact_temporal_features/1); PyTorch | contact_offline_h15_tcn_E_full (trainer contact_trainer/1, 2026-09-18) | `568aca8c8398b281c075dbee90bb8d711dcc14793a1464abe9350eb86590f4d4` | 0.7 MB | `src/contact/detect.py` (ContactDetector.load(checkpoint, expect_mode='offline')) |
| `rt.stroke-classifier` | stroke type per contact (12 BFMD source classes, displayed through the coach taxonomy) | temporal convolutional network over 31-frame offline windows, 104 features per frame (stroke_temporal_features/1); PyTorch | BFMD_offline_tcn (trainer stroke_trainer/1, 2026-09-18) | `cb4b12b225660c1cff0b21132426340717aaa1fbb189284d1db025317d5317d9` | 1.2 MB | `src/stroke/stroke_inference.py` (StrokeClassifier.load(checkpoint, expect_mode='offline', expect_dataset='BFMD', confidence_threshold=0.5)) |

| ID | Input -> output | Device / precision | Runtime dependencies | Configuration |
| --- | --- | --- | --- | --- |
| `rt.person-detector` | BGR video frame (H x W x 3, uint8), resized to 768 -> boxes xyxy in frame pixels, score in [0,1], class 'person'; 30 queries, score floor 0.50 | CUDA preferred (device: auto), CPU possible but far below real time; fp16 on CUDA (fp16: true), fp32 on CPU | torch 2.13.0+cu126, torchvision 0.28.0+cu126, rfdetr 1.9.1, supervision 0.30.0, numpy, opencv-python-headless | {"resolution": 768, "num_queries": 30, "score_threshold": 0.5} |
| `rt.racket-detector` | BGR frame resized to 1152 -> boxes xyxy in frame pixels, score, class 'racket'; 20 queries, score floor 0.45 | CUDA preferred; fp16 on CUDA | torch 2.13.0+cu126, rfdetr 1.9.1, numpy, opencv-python-headless | {"resolution": 1152, "num_queries": 20, "score_threshold": 0.45} |
| `rt.shuttle-detector` | BGR frame tiled (640 / 256 / 64 tile origins) -> boxes xyxy in frame pixels, score, class 'shuttle'; 10 queries, score floor 0.35 | CUDA preferred; fp16 on CUDA | torch 2.13.0+cu126, rfdetr 1.9.1, numpy, opencv-python-headless | {"resolution": 1024, "num_queries": 10, "score_threshold": 0.35, "tiling": "tile_origins(640, 256, 64)"} |
| `rt.court-keypoints` | BGR frame resized to 640 -> 24 court keypoints with confidence; homography image<->court metres with a fit residual that marks the court valid or not per frame | CUDA preferred; fp32 | torch 2.13.0+cu126, numpy, opencv-python-headless | {"input_size": 640, "keypoints": 24} |
| `rt.pose-vitpose-b` | frame + person boxes (xyxy pixels) -> 17 COCO-order keypoints (x, y in frame pixels, score) per box; quality gate status | CUDA preferred; fp16 on CUDA, fp32 on CPU | torch 2.13.0+cu126, transformers 5.14.1, safetensors 0.8.0, huggingface-hub 1.26.1 | {"batch_size": 4, "num_experts": 1, "quality_gate": true} |
| `rt.contact-detector` | 31 x 96 window of per-frame features from stored perception -> contact events (frame, score, associated player) with status | CUDA if available else CPU; fp32 | torch 2.13.0+cu126, numpy | {"window_frames": 31, "mode": "offline", "half_window": 15, "threshold": "declared by the checkpoint"} |
| `rt.stroke-classifier` | 31 x 104 window around a contact -> one of 12 BFMD labels with probability, or UNKNOWN below the 0.5 threshold | CUDA if available else CPU; fp32 | torch 2.13.0+cu126, numpy | {"window_frames": 31, "mode": "offline", "confidence_threshold": 0.5} |

### Provenance and permissions (core roles)

| ID | Training data (collections) | Licence evidence | Source footage | Third-party code | Redistribution | Commercial use | Release status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `rt.person-detector` | rfdetr-person-only, clean-badminton-crsqf, roboflow-badminton-crsqf | roboflow:badminton-crsqf: export README and COCO licenses block say CC BY 4.0 (uploader's label); 2026-11-11: the Roboflow Universe image API still serves the project publicly; the API returns no licence field and the Universe search does not list it, so the current licence is NOT confirmed | UNKNOWN: the uploader does not say which videos the 9,900 frames came from | rfdetr (Apache-2.0), torch/torchvision (BSD-3-Clause), supervision (MIT) | NOT_ESTABLISHED | NOT_ESTABLISHED | NOT_APPROVED (config/model_training_dependencies.json packaging NOT_APPROVED; commercial NEEDS_LEGAL_REVIEW) |
| `rt.racket-detector` | rfdetr-person-only, clean-badminton-crsqf, roboflow-badminton-crsqf | roboflow:badminton-crsqf: CC BY 4.0 label in the export; 2026-11-11: the Roboflow Universe image API still serves the project publicly; the API returns no licence field and the Universe search does not list it, so the current licence is NOT confirmed | UNKNOWN | rfdetr (Apache-2.0), torch (BSD-3-Clause) | NOT_ESTABLISHED | NOT_ESTABLISHED | NOT_APPROVED |
| `rt.shuttle-detector` | rfdetr-shuttle, roboflow-shuttle-4sodm, clean-badminton-crsqf | roboflow:shuttle-4sodm: CC BY 4.0 label in the export; 2026-11-11: the Roboflow Universe image API still serves the project publicly; the API returns no licence field and the Universe search does not list it, so the current licence is NOT confirmed; roboflow:badminton-crsqf: CC BY 4.0 label in the export; 2026-11-11: the Roboflow Universe image API still serves the project publicly; the API returns no licence field and the Universe search does not list it, so the current licence is NOT confirmed | UNKNOWN for both sets | rfdetr (Apache-2.0), torch (BSD-3-Clause) | NOT_ESTABLISHED | NOT_ESTABLISHED | NOT_APPROVED |
| `rt.court-keypoints` | roboflow-shuttle-a3n01 | roboflow:shuttle-a3n01: CC BY 4.0 label in the export; third-party content recorded as BLOCKED in config/dataset_attributions.json; 2026-11-11: the Roboflow Universe image API still serves the project publicly; the API returns no licence field and the Universe search does not list it, so the current licence is NOT confirmed | BROADCAST: frames from a BWF TV broadcast and other tournament/highlight video the uploader did not own | torch/torchvision (BSD-3-Clause), ImageNet-pretrained ResNet-18 weights (ImageNet terms are research/non-commercial) | NOT_PERMITTED (third-party broadcast content) | NOT_PERMITTED | COMMERCIAL_USE_BLOCKED |
| `rt.pose-vitpose-b` | upstream | weights: Apache-2.0 (VERIFIED in config/third_party_components.json); training_data: NOT_REVIEWED: COCO images carry mixed Flickr licences; the model card's data terms were not assessed | NOT_APPLICABLE (no project footage); upstream image provenance not reviewed | transformers (Apache-2.0), torch (BSD-3-Clause) | WEIGHTS_LICENCE_PERMITS (Apache-2.0); training-data review pending | NOT_ESTABLISHED | NOT_APPROVED |
| `rt.contact-detector` | bfmd-videos, bfmd-feature-caches | dataset:bfmd: no licence declared; README: 'Video copyright belongs to BWF TV; do not redistribute' (reports/bfmd_rights_assessment.json) | BROADCAST: 19 BWF TV match videos (RESTRICTED_BROADCAST in config/dataset_provenance.json) | torch (BSD-3-Clause) | NOT_PERMITTED | NOT_PERMITTED | COMMERCIAL_USE_BLOCKED |
| `rt.stroke-classifier` | bfmd-videos, bfmd-feature-caches | dataset:bfmd: no licence declared; README forbids redistribution | BROADCAST: BWF TV | torch (BSD-3-Clause) | NOT_PERMITTED | NOT_PERMITTED | COMMERCIAL_USE_BLOCKED |

### Lineage (checkpoint -> run -> manifest -> dataset -> source media)

- **`rt.person-detector`**: checkpoint -> runs/person_medium_768 -> train_person.py (DATA = rfdetr_data/person_only) -> prepare_training.py (SRC = dataset_clean/badminton.v1i.coco) -> Roboflow badminton-crsqf v1 -> source footage NOT RECORDED.
- **`rt.racket-detector`**: checkpoint -> runs/racket_medium_1152 -> train_racket.py (DATA = rfdetr_data/racket_clean) -> build_racket.py -> dataset_clean/badminton.v1i.coco -> Roboflow badminton-crsqf v1 -> source footage NOT RECORDED.
- **`rt.shuttle-detector`**: checkpoint -> runs/shuttle_medium_1024 -> train_shuttle.py (DATA = rfdetr_data/shuttle_tiled) -> build_shuttle.py (SRC_SHUTTLE = dataset/Shuttle.v2i.coco, SRC_BADMINTON = dataset_clean/badminton.v1i.coco) -> Roboflow shuttle-4sodm v2 + badminton-crsqf v1 -> source footage NOT RECORDED.
- **`rt.court-keypoints`**: checkpoint -> outputs/court_full/production_all_clips -> result.json args.data = dataset/shuttle.v1i.coco -> Roboflow shuttle-a3n01 v1 (2,362 images) -> four source clips, one named as BWF TV broadcast, others tournament and highlight video.
- **`rt.pose-vitpose-b`**: pretrained upstream; not trained by this project; training-data terms not reviewed.
- **`rt.contact-detector`**: checkpoint -> training report (12 BFMD videos split by video) -> outputs/contact_windows/ -> dataset/BFMD_data (19 videos) -> BWF TV broadcasts.
- **`rt.stroke-classifier`**: checkpoint -> training report (source_dataset BFMD, 12 videos) -> outputs/stroke_windows/ -> dataset/BFMD_data -> BWF TV broadcasts.

## 3. The eight conditional roles

| ID | Tier | Role | Model / version | Weights hash | Gate today |
| --- | --- | --- | --- | --- | --- |
| `cond.llm-narration-qwen2.5-1.5b` | `CONDITIONAL_PRESENT_IF_CACHED` | grounded narration of computed evidence (AI performance analysis) | Qwen/Qwen2.5-1.5B @ 8faed761d45a263340a0528343f099c05c9a4323 | `a961db72e75d52b18e6b0c9d379e51a26973b233385e0e127fdda7d648aec796` | NOT_APPROVED |
| `cond.ai-coach-qwen2.5-1.5b-instruct-ollama` | `CONDITIONAL_OUT_OF_PROCESS` | AI coach answers (Ollama backend, user-selectable) | ollama library qwen2.5:1.5b, model layer sha256:183715c435899236... | none | NOT_APPROVED |
| `cond.jersey-vlm-qwen3-vl-8b-ollama` | `CONDITIONAL_OFF` | jersey name/number reading for identity (V6) | ollama library qwen3-vl:8b, model layer sha256:ed12a4674d727a74... | none | config/player_identity.yaml v6.jersey enabled false, provider none; registry status LICENCE_VERIFIED_NOT_APPROVED (benchmark purpose only) |
| `cond.jersey-ocr-easyocr` | `CONDITIONAL_OFF` | jersey number OCR for identity | craft_mlt_25k.pth + english_g2.pth | `4a5efbfb48b4081100544e75e1e2b57f8de3d84f213004b14b85fd4b3748db17` | config/player_identity.yaml ocr false; registry status LICENCE_VERIFIED_NOT_APPROVED |
| `cond.person-reid` | `CONDITIONAL_OFF` | learned person re-identification across camera cuts | None | none | config/player_identity.yaml reid false, cross_cut_reid enabled false |
| `cond.shuttleset22-tabular-stroke` | `CONDITIONAL_REFUSES_OUT_OF_DOMAIN` | ShuttleSet22 tabular stroke classifier (dashboard door; refuses this pipeline's feature domain) | artifacts/shuttleset22/<run>/baseline/checkpoints/*.joblib (13 files) | none | NEEDS_LEGAL_REVIEW |
| `cond.nine-class-temporal-stroke` | `CONDITIONAL_UNTRAINED` | nine-class stroke classifier (approved taxonomy) | None | none | UNTRAINED |
| `cond.doubles-hitter-stroke` | `CONDITIONAL_UNTRAINED` | stroke of the attributed hitter in doubles | None | none | UNTRAINED |

## 4. What the inventory found beyond the models

- **A missing runtime file.** `scripts/resolve_player_identity.py` is loaded by file path by two dashboard services; the previous image omitted it, so the doubles-slot and identity-review views would have failed in the container. It is now packaged (`reports/DOCKER_IMAGE_AUDIT.md`).
- **Unreachable code in the image.** 275 of the previous image's 622 Python files were not reachable from its entry point, including research, annotation and retired modules and the COURTSIDE orchestrator. The image now holds exactly the 358-file import closure.
- **Two different narration models.** The previous record listed one Qwen entry for the dashboard. The code declares two: Qwen2.5-1.5B (base, Hugging Face cache) for grounded narration and Qwen2.5-1.5B-Instruct (quantised, Ollama) for the AI coach. They are separate registry entries.
- **The installed jersey VLM is the Thinking variant** of Qwen3-VL-8B; the licence record covers the Instruct variant.
- **Two production-navigation pages label themselves research only** (Stroke Classification and Stroke Analyst). They are unchanged; hiding them is an owner decision (`reports/RELEASE_READINESS_REPORT.md`).
