# Player identity: person ReID

**Conclusion: no usable ReID model exists for this system, and the candidate ships without
one. No ReID performance is claimed.**

Sources: `v6_reid_benchmark.json`, `production_selection.json`,
`production_performance.json`, `config/player_identity_reid.yaml`,
`src/identity/person_reid.py`, `src/identity/player_identity_v6_evidence.py`.

---

## 1. Availability

**No ReID-trained checkpoint exists locally.** `config/reid_models.json` is empty. An inventory
of 42 local model files found ImageNet classifiers, pose models, detectors and (V)LMs — no
re-identification model.

**Nothing was downloaded.** Public person-ReID weights are almost all trained on Market-1501,
MSMT17 or DukeMTMC. Those datasets are released for non-commercial research and DukeMTMC was
withdrawn, so a legally usable checkpoint for a product needs checking dataset by dataset. The
brief forbids a silent download and none was made.

The one local candidate is the DINOv2 backbone inside the project's **own person detector**
(`runs/person_medium_768/checkpoint_best_total.pth`), fine-tuned for person *detection*, not
identity.

| | |
|---|---|
| registered name | `person_detector_dinov2_backbone` |
| checkpoint sha256 | `3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4` |
| architecture | DINOv2 windowed, small, patch 16; 256×128 crop → four 384-d maps |
| licence | RF-DETR Apache-2.0; DINOv2 weights Apache-2.0 upstream |
| approval | **`LICENCE_VERIFIED_NOT_APPROVED`**, `approved_by: null` |
| provenance | the project's own training run |

Verifying a licence is not approving a model. The registry keeps the two apart, and gate 24
stays BLOCKED until an owner decides.

---

## 2. Measured separation

3,857 crops: 657 positive pairs, 698 same-kit negatives, 1,374 cross-team negatives.

| embedding | **same-kit teammate AUC** | cross-team AUC |
|---|---|---|
| `hsv_shirt` (the existing colour channel) | 0.621 | 0.983 |
| `imagenet_resnet50` | **0.686** | 1.000 |
| `detector_dinov2` (the registered candidate) | 0.669 | 0.998 |

TAR at 1% FAR on same-kit pairs: **7%**.

Every embedding separates *teams* nearly perfectly and fails on *teammates* — which is the only
case that matters, because cross-team merges have been 0 in every arm of every phase without
any embedding at all.

---

## 3. Operational confirmation

The benchmark tested the embedding as a live identity component (arm P2 = P1 + embedding):

| arm | compilation IDF1 | precision | coverage | re-id |
|---|---|---|---|---|
| **P1** (jersey only) | **0.454** | 0.989 | 0.298 | 14/68 |
| P2 (+ embedding) | 0.436 | 0.988 | 0.283 | 13/68 |

**Adding the embedding made the result worse on every metric.** It also equals V5.1 exactly on
`upload_85833c4c32`, the validation clip and all three regression clips — the same "changes
nothing" finding the V6 phase recorded for its arm B.

And it is expensive: the embedding arm is the only configuration that breaks the performance
budget (4.8–6.1× V4, 3.0–3.4% FPS, ~1 GB RSS, `torch` imported), against 1.10–1.51× and
`torch` never imported for the jersey arm.

---

## 4. The provider interface

`src/identity/person_reid.py` and `player_identity_v6_evidence.py` implement the pluggable
provider the brief's section 15 specifies: `available()`, `model_info()`, `health_check()`,
`extract_embedding()`, `compare()`, `batch_compare()`.

A provider is constructed through a factory and **degrades to a disabled implementation
carrying a `reason`** — never an exception into the identity pipeline. A missing file, a
refused sha256, a failed load or an unapproved status all end as `UNAVAILABLE`, the component
carries weight 0, and the weighted score renormalises over MEASURED components only. Verified
by test `p32`: a provider scripted to raise on every batch does not stop the pipeline.

Every production model requires source, architecture, checkpoint, sha256, licence, approval,
input size, embedding dimension, CPU latency, GPU latency, memory and provenance in
`config/player_identity_reid.yaml` before it can be used for identity.

---

## 5. What is explicitly not claimed

- **ReID does not solve same-kit identity.** 0.686 AUC is not identity evidence.
- **No threshold was tuned to make it look usable.** The thresholds are the declared ones; the
  arm was scored and it lost.
- **If an approved ReID model appears, it must be benchmarked independently first** — the
  standalone pair benchmark before any identity arm — and nothing in the current numbers should
  be read as a prediction of what a real ReID model would do.
- **The system runs correctly without it.** That is the shipped state: `v6.reid.enabled:
  false`, provider `none`, and the component reports `UNAVAILABLE` with its reason rather than
  a zero.
