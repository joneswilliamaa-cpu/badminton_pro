# Player Identity V6: identity-embedding (ReID) evaluation

Status: **no approved identity embedding exists. V6 ships with `v6.reid.enabled: false`.**
None of the three embeddings measured here separates same-kit teammates well enough to act as
evidence. The one model registered for V6 (below) is a benchmark-only candidate.

Source: `scripts/player_identity_v6_reid_benchmark.py` →
`outputs/player_identity_benchmark/v6_reid_benchmark.json` (measured 2026-10-07T07:33). It was
run **before** any embedding entered V6 (brief section 27).

## 1. What exists locally

| candidate | what it is | trained for person ReID? | licence | registry status |
|---|---|---|---|---|
| `hsv_shirt` | HSV histogram of the shirt (V4/V5 appearance) | no | n/a (own code) | already in V4/V5 |
| `imagenet_resnet50` | torchvision ResNet-50, ImageNet weights from the local torch hub cache | no (ImageNet classification) | BSD-3 (torchvision) | not registered |
| `detector_dinov2` | DINOv2 backbone of the project's own person detector `runs/person_medium_768/checkpoint_best_total.pth` (RF-DETR Medium), last feature map mean-pooled, 384-d | no (trained for person **detection**) | Apache-2.0 (RF-DETR / DINOv2) | `config/player_identity_reid.yaml`: `person_detector_dinov2_backbone`, `GENERAL_APPEARANCE_EMBEDDING`, **LICENCE_VERIFIED_NOT_APPROVED** |

**No ReID-trained checkpoint exists in the repository or the caches**
(`reid_trained_models_measured: []`). None was downloaded, as the brief requires. A
person-ReID model (for example an OSNet / CLIP-ReID checkpoint) would need an explicit owner
decision on provenance and licence first. Its usual training sets (Market-1501, MSMT17) carry
non-commercial terms, which is why none was fetched.

Registered candidate hash: `3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4`.
`DetectorBackboneEmbedding` verifies this sha256 before loading and refuses the model on a
mismatch (test v13).

## 2. Protocol

- Crops: real detections of labelled players on the 6 development, validation and regression
  clips (3,857 crops). The final test clip `v4_test_compilation_900` was never read.
  **Labels are model-made.**
- Unit: (clip, person, scene, team). The embedding is the mean of ≥ 3 crops, as V6 would use
  a chain.
- Pairs:
  - 657 positive (same person, different scene);
  - 698 same-kit negative (teammates in the same kit), the F-V5-1 case;
  - 1,374 cross-team negative.

## 3. Results

| embedding | AUC all | **AUC same-kit** | AUC cross-team | TAR @ FAR 1% (same-kit) | TAR @ FAR 10% | teammate ranking acc. | best-threshold false merge / false split (same-kit, in-sample) | ms / crop |
|---|---|---|---|---|---|---|---|---|
| hsv_shirt | 0.872 | **0.621** | 1.000 | 0.082 | 0.256 | 0.658 | 0.271 / 0.521 | 0.02 |
| imagenet_resnet50 | 0.884 | **0.686** | 0.984 | 0.073 | 0.304 | 0.740 | 0.249 / 0.472 | 2.3 |
| detector_dinov2 | 0.877 | **0.669** | 0.983 | 0.073 | 0.312 | 0.737 | 0.205 / 0.515 | 11.4 |

"Teammate ranking accuracy" is the share of 638 comparisons in which a unit's own other-scene
unit is closer than its teammate's.

Peak RSS 1.86 GB; peak VRAM 310 MB (ResNet-50 + DINOv2 together).

## 4. Reading

- **Cross-team** is solved already: the shirt histogram reaches AUC 1.0. V5's cross-team guard
  rests on this.
- **Same-kit** is the open problem (F-V5-1), and no embedding solves it.
  - The best AUC is 0.686.
  - At a 1% false-accept rate, only 7–8% of true matches are accepted.
  - The in-sample best threshold still false-merges 20–27% of teammate pairs and splits about
    half of the true pairs.
- The learned embeddings beat the histogram by only about 0.05–0.07 AUC on teammates. Neither
  is trained to tell two people in identical clothing apart; that is what a ReID model is for,
  and none is available.
- **Label noise caveat.** The jersey benchmark found that at least one development unit
  (`upload_85833c4c32`, `PARTNER_BLUEKIT`, scene 11) is visibly Shetty: "SHETTY" is printed on
  the back (see `PLAYER_IDENTITY_V6_JERSEY.md` §5). Such units turn true positives into
  "same-kit negatives" and lower every same-kit AUC above a little. The ranking between
  embeddings is unlikely to change, and the gap to usable separation (AUC ≥ 0.95) is far too
  large for label noise to close.

## 5. Consequences for V6

1. **ReID never decides identity.** In V6 an embedding is one weighted component of the
   cross-cut score (`v6.reid.weight`, default 1.0), and its availability state is explicit:
   - `UNAVAILABLE` when disabled or unapproved;
   - `INFERENCE_FAILED` with the reason when inference fails;
   - per-crop rejections (`too_small`, `blurred`, `flat`).

   "Similarity > threshold → identity" is never implemented (tests v10, v12).
2. The registered candidate (`detector_dinov2`) goes into the ablation (arms B, D, E) **for
   measurement only**, through `v6.evaluation_only`, which config validation refuses outside
   benchmark scripts. See `PLAYER_IDENTITY_V6_BENCHMARK.md`.
3. Production remains `reid.enabled: false`. Enabling an embedding requires all of:
   - an entry in `config/player_identity_reid.yaml` with `approval.status: APPROVED`,
     `approved_by` and `approved_at`, which config validation checks (test v02);
   - the checkpoint's sha256 matching that entry;
   - an ablation result that passes the development gates.

## 6. What would change this

A ReID-trained model whose licence and provenance the owner approves, measured with this
benchmark at same-kit AUC well above 0.9 on these units, followed by human-verified labels
(gates 1–5) to replace the model-made ones.
