# Player identity V5 - person re-identification (ReID)

## Status: UNAVAILABLE - no approved person-ReID model exists

V5 implements the pluggable ReID interface the brief asks for and runs without a model. Every V5
record carries `reid: {state: UNAVAILABLE, value: null}`: no score is fabricated, and unavailable
evidence carries no weight. The "V5 with ReID" arm is NOT_RUN. Records:
`outputs/player_identity_benchmark/v5_reid_benchmark.json`, `config/reid_models.json`.

## 1. Interface (`src/identity/person_reid.py`)

| method | contract |
|---|---|
| `available()` | True only for a model loaded from the approved registry |
| `extract_embedding(crop)` | unit vector, or None. None is returned for an invalid crop (None, wrong shape, non-finite), a low-quality crop (below the model's minimum size, flat), an unavailable model or a runtime error; each reason is counted in `meta()["rejected_crops"]` |
| `compare(a, b)` | cosine mapped to [0, 1], or None |
| `batch_compare(query, gallery)` | one similarity (or None) per gallery entry |
| `embed(frame, boxes)` | the video-pass adapter used by `player_identity_io.embed_video` |

Failure modes, none of which raises:

| case | result |
|---|---|
| `provider: none` | UNAVAILABLE |
| `cross_cut_reid.enabled: false` | DISABLED |
| a name not in the registry | UNAVAILABLE ("not in config/reid_models.json") |
| file missing | UNAVAILABLE |
| sha256 mismatch | UNAVAILABLE |
| incomplete registry entry | UNAVAILABLE |
| `architecture: imagenet_classifier` | refused by name |
| TorchScript load error | UNAVAILABLE with the exception |

Config validation refuses any provider that is neither `none` nor approved. All of this is
covered by tests w18-w20.

## 2. What may be loaded: `config/reid_models.json`

An entry is a deployment decision and must carry:

- the file path and sha256;
- architecture and training data;
- the licence of the weights;
- input size and embedding dimension;
- who approved it (a `reviewer_id` from `config/reviewer_registry.json`) and when.

**The registry is empty.** Nothing is downloaded automatically. No model may silently become a
production dependency.

## 3. Local inventory (2026-10-06)

`scripts/player_identity_v5_reid_benchmark.py` searched the torch hub cache, the Hugging Face
cache, the rtmlib cache and the project's `runs/`:

| kind | files | person ReID? |
|---|---|---|
| ImageNet classifiers (ResNet18/50, AlexNet, VGG16, DenseNet121, GoogLeNet, MobileNet v2/v3, SqueezeNet) | 9 | no. The hardening measured ResNet18 / ResNet50 crop features at AUC 0.59 / 0.57 on same-kit teammates, no better than the HSV colour channels (0.56-0.63) |
| pose models (keypoint R-CNN, ViTPose base / plus-small, RTMPose-m) | 6 | no: keypoints, not identity |
| language / vision-language models (Qwen2.5-1.5B, Qwen3-VL-8B) | 7 | no: general models without person-ReID training; 8B parameters |
| the project's detectors (person / racket / shuttle) | 20 | no: detection |
| person-ReID checkpoints (OSNet, Market-1501, MSMT17, torchreid, fastreid, boxmot) | **0** | - |

## 4. What adding a model would take (not done)

1. Choose a person-ReID model whose weights' licence permits this deployment. Note that
   Market-1501 / DukeMTMC / MSMT17-trained weights inherit those datasets' research-only terms.
   Record its provenance.
2. Export it to TorchScript.
3. Pin the sha256.
4. Have a registered reviewer approve the entry in `config/reid_models.json`.
5. Run `scripts/player_identity_v5_reid_benchmark.py`. It records:
   - embedding dimension;
   - CPU/GPU latency per crop;
   - extra VRAM;
   - the AUC of same person vs same-kit teammate, and of same person vs other team, on labelled
     development crops.
6. Run the V5 benchmark's `V5_ReID` arm. It appears automatically once a model is approved:
   the video pass embeds the same crops the shirt encoder uses, and the cross-cut resolver
   weighs `reid` at 1.0.
7. Re-freeze V5. A new model is a new candidate, not a config flip.

## 5. Performance

- **ReID latency:** 0 ms. No embedding is computed.
- **ReID VRAM:** 0. No model is loaded.
- The identity layer stays CPU-only (`torch_imported: false`, PLAYER_IDENTITY_V5_PERFORMANCE.md).
