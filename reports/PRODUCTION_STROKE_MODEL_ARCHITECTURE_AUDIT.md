# Production stroke model - architecture audit (Phase A)

Audited 2026-10-03 before any implementation. Every statement below names the file it was read
from. Nothing here was assumed.

## 1. What exists and is reused unchanged

| Component | Where | Reuse |
|---|---|---|
| 31-frame window, [15 pre, contact, 15 post] | `src/stroke/feature_builder.py` (`DEFAULT_PRE=15`, `DEFAULT_POST=15`, `window_frames`) | unchanged |
| 104-feature builder | `src/stroke/feature_builder.py` `WindowBuilder`, `FEATURE_NAMES` (schema `stroke_temporal_features/1`) | unchanged; consumed, never recomputed |
| Missing evidence | `_safe()` writes absence as 0.0 **plus** a presence flag (`player.present`, `shuttle.present`, `opponent.present`, `context.court_valid`); kinematics may be derived from present neighbours (`scripts/phase5b_serve_seed.mask_violations`, the enforced contract) | the multimodal adapter makes this explicit as a per-feature mask derived from exactly that contract |
| Feature groups | `feature_builder.FEATURE_GROUPS` (pose_shape, pose_visibility, player, joints, shuttle, interaction, opponent, context) and `src/stroke_temporal/modalities.py` | modality columns are taken from these names |
| Pose keypoints | `src/stroke/court_frame.KEYPOINT_NAMES` - COCO-17 from ViTPose `usyd-community/vitpose-base-simple` @ `a93ac0c6` (`config/unified_pipeline.yaml`) | J = 17 joints, C = 3 (x_rel, y_rel, visibility) |
| Pose skeleton | NOT defined anywhere in `src/`. The pinned pose model's own config (`~/.cache/huggingface/.../a93ac0c6/config.json`) publishes `edges` (19, 0-indexed) and `id2label`, whose order matches `KEYPOINT_NAMES` index for index | the ST-GCN graph is READ from that file, validated against `KEYPOINT_NAMES`, and frozen with its sha256 - no edge is invented |
| Perception records | `outputs/phase5e/perception/*.json.gz` (and 5B/5C/5F per-event caches): per frame `players[]` (bbox, confidence, pose keypoints), `rackets[]` (bbox, confidence), `shuttle` (bbox, confidence), `court` (homography, confidence), `shot` | the racket stream is read from here; nothing else is recomputed |
| Hitter association | `scripts/phase5b_serve_seed.hitter_box` -> `src.stroke.court_frame.associate_hitter` | reused to find the racket nearest the hitter |
| Model components | `src/stroke/model.py`: `FeatureNormaliser` (train-only fit, held as buffers), `AttentionPool`, `MLPBackbone`, `GRUBackbone`, `TCNBackbone`/`_TCNBlock`, `FocalLoss` (gamma 0 = weighted CE), `build_model` | imported, not copied; baselines A-C ARE these models |
| Training / evaluation | `src/stroke/train.py` (seeded, macro-F1 selection, TEST never read during selection), `src/stroke/evaluate.py` | the multimodal trainer follows the same discipline |
| Existing inference | `src/stroke/stroke_inference.py` (`StrokeClassifier`, `perception_to_evidence`), served checkpoints `outputs/stroke_models/BFMD_*_tcn.pt` | untouched; the new inference API is separate (`src/stroke_multimodal/inference.py`) |
| Evidence vocabulary | `config/stroke_attribute_schema.json` `attribute_evidence_states`: MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED | reused verbatim for modality evidence |
| Class list | `config/stroke_attribute_schema.json` `stroke_classes` = smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve - already the brief's frozen order | frozen in `configs/stroke_multimodal/class_mapping.json` |
| Rally segmentation | `src/components/rally_segmentation.py` (`rally/1`) | NOT replaced. It is **disabled** in `config/unified_pipeline.yaml`, so no record carries rally fields: rally context is UNAVAILABLE and is masked, never fabricated. Enabling it would change the frozen perception config. |
| Contact detection | `src/components/contact_detection.py` - disabled in the pipeline config; corpus contacts are annotations corroborated by `phase5b_serve_seed.flight_onset` | unchanged |
| Dataset artifacts | Phase 5E `outputs/phase5e/unified_{features.npz,metadata.jsonl}` (3,186 windows; keys/classes/X); Phase 5F/5G/5H in progress | EXPERIMENTAL training reads 5E; the corpus path is configurable |
| Production gates | `outputs/phase5h/phase5h_final_status.json` (`gates`, `final_status`) | the production training mode refuses to run unless every gate passes |

## 2. Findings that shape the design

1. **The pose, shuttle and context streams already exist inside the 104 features.** The pose
   block is 17 joints x (x_rel, y_rel, visibility) of the hitter; the shuttle block is court
   position, velocity, acceleration and direction; player/opponent court geometry is context.
   The multimodal adapter RE-ARRANGES these columns (e.g. pose -> [31, 17, 3] for the graph)
   instead of recomputing anything, so there is one feature path.
2. **The racket stream is the only genuinely new evidence.** `feature_builder.RACKET_STATUS`
   kept racket out because BFMD had no racket annotation and training on annotations while
   serving detector output would mismatch. Since Phase 5E every window - training and serving -
   is built from the SAME perception output, so a detector-derived racket stream is consistent.
   Racket association is disabled in the pipeline, so the adapter takes the racket box nearest
   the hitter (project hitter association); no association layer is invented.
3. **No rally context exists** in the current perception records (rally segmentation disabled).
4. **ONNX export is not available**: neither `onnx` nor `onnxruntime` is installed in any of
   the three venvs. TorchScript is available; ONNX needs an environment decision.
5. **No official training is possible yet**: Phase 5H is NOT_READY_FOR_SPLIT (rights,
   source-independence gate, serve-class coverage, open fingerprint incident, Phase 5F
   incomplete). All runs in this work are EXPERIMENTAL and are labelled so.
6. **The 7-class annotation service** (`streamlit_app/services/stroke_annotation_service.py`)
   and `src/stroke/`, `src/stroke_temporal/` are not modified.

## 3. Hardware

torch 2.13.0+cu126, CUDA 12.6, NVIDIA GeForce RTX 3060 (12 GB), shared with the running
Phase 5F perception rebuild.
