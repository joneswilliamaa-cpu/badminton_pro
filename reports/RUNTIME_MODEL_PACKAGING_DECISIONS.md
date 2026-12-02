# Runtime model packaging decisions

For the project owner and the legal reviewer who would approve any change. Audit date: 2026-11-11.

The record of these decisions is `config/runtime_model_registry.json`. The policy that enforces
them is `src/asset_governance/model_policy.py` (ModelPackagingPolicy), applied at runtime by the
guard in `packaging/runtime_guard/`.

**A packaging decision is not a licence.** A model that loads, passes tests, has a checkpoint on
disk or is used by production code has no distribution right because of that. No status below was
raised: nothing was approved, and no historical record was overwritten.

## 1. Summary

| Model | Role | Packaging status | Commercial status | Run locally | In a Docker image | Commercial use |
| --- | --- | --- | --- | --- | --- | --- |
| `rt.person-detector` | player detection | **PENDING_EVIDENCE** | pending review | yes (development, evaluation) | **no** | **no** |
| `rt.racket-detector` | racket detection | **PENDING_EVIDENCE** | pending review | yes | **no** | **no** |
| `rt.shuttle-detector` | shuttle detection | **PENDING_EVIDENCE** | pending review | yes | **no** | **no** |
| `rt.court-keypoints` | court keypoints / homography | **REPLACEMENT_REQUIRED** | COMMERCIAL_USE_BLOCKED | yes, within research scope | **no** | **no** |
| `rt.pose-vitpose-b` | 2-D pose | **PENDING_EVIDENCE** | pending review | yes | **no** | **no** |
| `rt.contact-detector` | contact events | **REPLACEMENT_REQUIRED** | COMMERCIAL_USE_BLOCKED | yes, within research scope | **no** | **no** |
| `rt.stroke-classifier` | stroke type | **REPLACEMENT_REQUIRED** | COMMERCIAL_USE_BLOCKED | yes, within research scope | **no** | **no** |
| `cond.llm-narration-qwen2.5-1.5b` | grounded narration | PENDING_EVIDENCE | pending review | yes, if cached | no | no |
| `cond.ai-coach-qwen2.5-1.5b-instruct-ollama` | AI coach (Ollama) | PENDING_EVIDENCE | pending review | yes, if Ollama runs | no (refused by the guard) | no |
| `cond.jersey-vlm-qwen3-vl-8b-ollama` | jersey reading | RESEARCH_ONLY | COMMERCIAL_USE_BLOCKED | benchmark only | no | no |
| `cond.jersey-ocr-easyocr` | jersey OCR | RESEARCH_ONLY | COMMERCIAL_USE_BLOCKED | benchmark only | no | no |
| `cond.person-reid` | re-identification | BLOCKED (no model) | COMMERCIAL_USE_BLOCKED | no | no | no |
| `cond.shuttleset22-tabular-stroke` | tabular stroke baseline | RESEARCH_ONLY | COMMERCIAL_USE_BLOCKED | yes | no | no |
| `cond.nine-class-temporal-stroke` | nine-class stroke slot | PENDING_EVIDENCE (untrained) | no model | abstains | no | no |
| `cond.doubles-hitter-stroke` | doubles stroke slot | PENDING_EVIDENCE (untrained) | no model | abstains | no | no |

**PACKAGE_APPROVED: none.** So `commercial_production` mode runs no model, and the application
reports that inference is unavailable.

**Commercial release: BLOCKED.**

## 2. Decisions on the seven core roles

### 2.1 to 2.3 Person, racket and shuttle detectors: PENDING_EVIDENCE

**Evidence for:**

- The weights were trained by this project. The training configs and logs are present under
  `runs/<run>/`.
- The base weights are RF-DETR Medium, licensed Apache-2.0 (VERIFIED).
- Both source sets carry a CC BY 4.0 label in their Roboflow export (README and COCO `licenses`
  block):
  - `badminton-crsqf` v1, 9,900 images;
  - `shuttle-4sodm` v2, 10,750 exported images.

**Re-checked 2026-11-11:**

- Both Roboflow projects are still public. The Universe image API returned 9,900 and 4,478 source
  images respectively.
- The API returns no licence field, and the Universe search does not list either project.
- **The current licence is therefore not confirmed.**

**Missing evidence:**

- the live licence of each exact version;
- which videos the frames were cut from;
- whether the uploaders could license those frames;
- consideration of the identifiable players shown in them.

**Risk:** CC BY covers only what an uploader owns. Frames cut from broadcast or other third-party
video would not be covered, whatever the label says.

**Required action:**

1. Confirm both licences on the live pages.
2. Establish the frame sources.
3. If either check fails, retrain on cleared data (`reports/MODEL_REPLACEMENT_READINESS.md` §4).

**Approval role:** project owner and a legal reviewer.

### 2.4 Court keypoints: REPLACEMENT_REQUIRED

**Evidence against:**

- The training record names `dataset/shuttle.v1i.coco` (2,362 images from four clips). One clip is
  named as a BWF TV broadcast; the others are tournament and highlight video.
- `config/dataset_attributions.json` records the third-party content as BLOCKED.
- The backbone was initialised from ImageNet weights, whose terms are research/non-commercial.

**Missing evidence:** a written rights decision on the source clips. This would be needed to keep
these weights.

**Required action:** do one of the following:

- re-annotate on first-party or licensed footage, and retrain;
- use the calibration path, which needs no learned model;
- obtain that rights decision.

**Approval role:** project owner (the replacement); legal reviewer (any decision to keep the
weights).

### 2.5 Pose (ViTPose-B): PENDING_EVIDENCE

**Evidence for:**

- The weights licence is Apache-2.0 (VERIFIED).
- Revision `a93ac0c6…` and its SHA-256 are pinned in `config/unified_pipeline.yaml`.

**Missing evidence:**

- a review of the upstream training-data terms (COCO-family images carry mixed licences);
- an owner decision: package the weights in the image, or ship them on a mount.

**Risk:** the lowest of the seven. The open question is upstream data, not the weights licence.

**Approval role:** project owner and a legal reviewer.

### 2.6 and 2.7 Contact detector and stroke classifier: REPLACEMENT_REQUIRED

**Evidence against:**

- Both training reports name BFMD.
- All 19 BFMD videos are RESTRICTED_BROADCAST.
- BFMD declares no licence, and its README says "Video copyright belongs to BWF TV; do not
  redistribute".

**Quarantining the videos does not change this.** The weights were fitted on that footage.

**Missing evidence:** a written licence from BWF and the BFMD authors. This would be needed to keep
the weights.

**Required action:** retrain on first-party, consented footage, using the same feature schemas
(`reports/MODEL_REPLACEMENT_READINESS.md` §2).

**Approval role:** project owner (the replacement); legal reviewer (any licence).

### 2.8 The four CC BY datasets, one at a time

Each Roboflow set was checked on its own. A CC BY label on one does not carry over to another, and
the label covers only what the uploader owned.

| Dataset (version) | Used by | Licence evidence | Current licence (2026-11-10/11) | Frame sources | Effect on packaging |
| --- | --- | --- | --- | --- | --- |
| `badminton-crsqf` v1 (9,900 images) | person, racket, shuttle detectors (training) | export README and COCO `licenses` block: CC BY 4.0 | **NOT confirmed**: public, but the API returns no licence field | unknown | keeps the three detectors at PENDING_EVIDENCE |
| `shuttle-4sodm` v2 (10,750 exported) | shuttle detector (training) | export README and COCO block: CC BY 4.0 | **NOT confirmed**: as above | unknown | as above |
| `shuttle-a3n01` v1 (2,362 images) | court keypoints (training) | export README and COCO block: CC BY 4.0 | **NOT confirmed**: as above | four clips, one named as a BWF TV broadcast | does not help: the frames are third-party broadcast content, so the court model stays REPLACEMENT_REQUIRED whatever the label |
| `badminton-pose-estimation-keypoints` v1 (4,157 exported) | pose **evaluation** ground truth only; trains no runtime model | export README and COCO block: CC BY 4.0 | **VERIFIED**: the Universe search API listed it as CC BY 4.0 on 2026-11-10 | not reviewed | none: no packaged model was fitted on it; the attribution notice is in `docs/legal/DATASET_ATTRIBUTION.md` |

## 3. Conditional roles

- **Narration (Qwen2.5-1.5B):** pending an owner decision that narration ships. The weights licence
  is Apache-2.0, VERIFIED.
- **AI coach (Qwen2.5-1.5B-Instruct, Ollama):** pending as well. The model runs out of process, so
  its hash cannot be verified. The guard refuses the Ollama port in `commercial_production` until
  the registry approves a pinned build.
- **Jersey VLM and EasyOCR:** RESEARCH_ONLY. Their own registries mark them
  LICENCE_VERIFIED_NOT_APPROVED for benchmark purposes only, and the identity gates are off.
  - The installed VLM is the Thinking variant, while the licence record covers Instruct.
  - The EasyOCR weights licence is NEEDS_REVIEW.
- **Person re-identification:** BLOCKED. No model exists, and the public ReID weights are trained
  on non-commercial research sets.
- **ShuttleSet22 tabular classifier:** RESEARCH_ONLY. It refuses this pipeline's feature domain,
  and the ShuttleSet22 licence is not restated.
- **Nine-class and doubles stroke slots:** untrained. Their loaders abstain. They are the
  replacement slots for `rt.stroke-classifier`.

## 4. How the decisions are enforced

| Mode (`BADMINTON_DEPLOYMENT_MODE`) | What may load | Enforced by |
| --- | --- | --- |
| `development` (unset) | registered models within their `permitted_modes`; existing loaders unchanged | policy API only (no guard) |
| `evaluation` | models whose `permitted_modes` include `evaluation`, matched by SHA-256 | runtime guard |
| `commercial_production` (any other value, too) | PACKAGE_APPROVED models with both approval records and a matching SHA-256: **none today** | runtime guard; image packaging; release gate |

In `commercial_production` and `evaluation`, the guard refuses the following before access:

- every model-weight file whose hash is not permitted;
- every write of a weight file;
- the model cache folders (Hugging Face, torch hub, EasyOCR, Ollama);
- connections to the local Ollama port.

Refusals are logged by hash, never by name, and nothing falls back to another model. This was
verified:

- in tests 09–12 of `tests/test_release_readiness.py`;
- end to end on a clean environment (`reports/DOCKER_IMAGE_AUDIT.md`).

**To change a decision:**

1. Collect the missing evidence above.
2. Set `packaging_decision` to PACKAGE_APPROVED.
3. Add both `approvals` records (`approved_by`, `approved_on`, `statement`, `evidence`), with
   `approved_checkpoint_sha256` equal to the checkpoint's hash.
4. List the checkpoint's hash in `config/docker_packaging_allowlist.json` `approved_checkpoints`.
5. Set the matching `config/model_training_dependencies.json` entry to `PACKAGED_APPROVED`.

`scripts/check_release_readiness.py model-registry` fails if these records disagree. None of these
steps may be taken without the named approvals.
