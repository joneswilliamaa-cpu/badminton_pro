# Hybrid identity: ReID and jersey providers

**Status: no provider is approved, so all stay disabled.**

- **Licences:** all three candidates have verified licences compatible with commercial use.
- **The deciding fact:** none has been measured on human-labelled footage, because none exists.
- **What the model-made measurements show:**
  - no embedding separates same-kit teammates (best AUC 0.686);
  - the jersey reader names the wrong player on about 1 in 24 decided units.

Improving a small development benchmark is not grounds to enable one.

## 1. Audit table [MEASURED from the registries and earlier benchmarks]

| | DINOv2 backbone embedding | Qwen3-VL-8B (jersey OCR) | EasyOCR (jersey OCR) |
|---|---|---|---|
| registry | `config/player_identity_reid.yaml` (`person_detector_dinov2_backbone`) | `config/player_identity_jersey.yaml` (`qwen3_vl_8b_ollama`) | `config/player_identity_jersey.yaml` (`easyocr_en`) |
| what it is | GENERAL appearance embedding: DINOv2-small encoder of the project's RF-DETR person detector, 384-d. **Not trained for re-identification** | vision-language model reading printed names (Q4_K_M GGUF via Ollama) | CRAFT detector + english_g2 recogniser |
| licence | Apache-2.0 (RF-DETR code and weights; DINOv2 upstream) | Apache-2.0 (Ollama licence layer, sha `7339fa41…`; HF card); Ollama MIT | Apache-2.0; CRAFT weights MIT |
| provenance | checkpoint `runs/person_medium_768/checkpoint_best_total.pth`, sha `3da646f9…` | model blob sha `ed12a467…`, pulled 2026-07-11 | weights sha `4a5efbfb…` (craft) and `e2272681…` (english_g2); downloads disabled |
| training data | the project's own detection data (no identity labels) | **undisclosed** (web-scale): provenance risk | synthetic and public text data (upstream) |
| privacy | local GPU | local Ollama server (no data leaves the machine) | local |
| runtime | 11.4 ms per crop | 1.83 s per read, about 6 GB VRAM while loaded, plus a new Ollama server dependency | 0.02 s per read |
| approval state | `LICENCE_VERIFIED_NOT_APPROVED`, approved_by null | same | same |
| in the hybrid layer | channel `reid_benchmark`: benchmark runs only; excluded from `PRODUCTION_CHANNELS` | not wired | not wired |

## 2. Accuracy

**On human-labelled footage: NOT MEASURED [BLOCKED].** No human identity ground truth exists (`HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md`).

**On model-made labels, development footage only [MEASURED, not human-validated]:**

ReID (`reports/PLAYER_IDENTITY_V6_REID.md`). The pairs are 657 positives, 698 same-kit negatives and 1,374 cross-team negatives.

| embedding | AUC all | AUC same-kit | TAR @ FAR 1 % (same-kit) | in-sample best false merge / split (same-kit) |
|---|---|---|---|---|
| shirt HSV histogram (production) | 0.872 | 0.621 | 0.082 | 0.271 / 0.521 |
| ImageNet ResNet-50 | 0.884 | 0.686 | 0.073 | 0.249 / 0.472 |
| DINOv2 backbone | 0.877 | 0.669 | 0.073 | 0.205 / 0.515 |

- Cross-team is already solved: the shirt histogram reaches AUC 1.0.
- Same-kit, the failure that matters, is not solved by any embedding. Usable separation would need about AUC ≥ 0.95.

Jersey (`reports/PLAYER_IDENTITY_V6_JERSEY.md`, unit consensus over 3 keyframes):

| provider | correct | **false recognition** | misread | ambiguous | not detected |
|---|---|---|---|---|---|
| Qwen3-VL | 22 | **1** | 1 | 30 | 58 |
| EasyOCR | 10 | 0 | 3 | 40 | 57 |

- Names are on the back only.
- Nothing below 200 px is read correctly, which covers most far-court broadcast players.
- Shirt numbers are unreliable and are never scored.
- The V6 identity arms built on these providers ended `NO_ADMISSIBLE_ARM` (`PLAYER_IDENTITY_V6_READINESS.md`).

## 3. Failure behaviour [MEASURED]

- **Test 73 (`src/tests/test_hybrid_identity.py`):**
  - a crossing model whose only weight is on the ReID channel cannot decide anything under `PRODUCTION_CHANNELS`, even when a ReID value is present;
  - a provider that failed or timed out leaves the channel unmeasured (`reid_benchmark: None`, n = 0). One stray value is below the 2-sample minimum, so it is not used. There is never a substitute value;
  - an event whose only channel is unmeasured is NOT_EVALUABLE: asked if possible, never decided.
- **Test 62:** a missing or invalid crossing model makes every crossing UNRESOLVED or NEEDS_USER_CONFIRMATION, never a merge.
- **In the hybrid layer**, providers are never called at analysis time. A provider outage therefore cannot slow or break an analysis.

## 3b. Evaluation gate (2026-10-09) [MEASURED]

`python scripts/hybrid_provider_eval_gate.py` (writes `outputs/hybrid_identity/provider_eval_gate.json`) decides whether a provider may be evaluated at all. It requires:

- the provider's registry approval (`APPROVED`, with `approved_by` and `approved_at`);
- independently labelled data: identity GT `GROUND_TRUTH_READY` and a source-independent final test.

Today it says **no** for all three providers, for both reasons, and exits 1. **No provider evaluation was run.**

## 4. What approving a provider would take

1. Human ground truth on source-independent footage (`HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md`, `HYBRID_IDENTITY_FINAL_SPLIT_AUDIT.md`).
2. The provider beats the production channels on **same-kit** pairs there, by a margin fixed before scoring. For example, same-kit AUC ≥ 0.95, or for jersey reading, 0 false recognitions in ≥ 300 decided units.
3. Runtime within the approved performance policy (R14/R15).
4. The owner records the approval in the registry (`approval.status`, `approved_by`, `approved_at`).

Only then may a provider's channel be added to `PRODUCTION_CHANNELS`, through a new pre-registration.

**Decision now:** all three stay disabled.
