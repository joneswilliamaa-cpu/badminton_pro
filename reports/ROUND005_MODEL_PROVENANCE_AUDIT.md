# Round 005: model provenance audit

For the project owner, legal counsel, and whoever will approve or replace each model.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, F1, F2 and F4.

**Status: 0 of 15 runtime models approved. PENDING_OWNER_ACTION.**
- The registry is `config/runtime_model_registry.json`. Its statuses are preserved; this audit
  changed none.
- The per-model matrix, with every evidence field, is `ROUND005_MODEL_APPROVAL_MATRIX.csv`.
- Nothing was trained and no weights were changed.

## 1. Revalidation against the files on disk (read-only hashing)

| Result | Models |
| --- | --- |
| Checkpoint found; SHA-256 equals the registry | 9: person, racket, shuttle, court, ViTPose (upstream cache), contact, stroke, Qwen2.5-1.5B narration (upstream cache), EasyOCR (upstream cache) |
| Out of process (Ollama store); the registry records no digest | 2: `qwen2.5:1.5b`, server digest `65ec06548149…`; `qwen3-vl:8b`, server digest `901cae732162…`. The digests were read from the local server this round and are not yet bound in the registry |
| Directory artefact | 1: ShuttleSet22 tabular stroke (`artifacts/shuttleset22/`, 192 files hashed; the registry records no single digest) |
| No checkpoint exists | 3: person ReID (blocked), nine-class temporal stroke (untrained), doubles hitter stroke (untrained) |

No mismatch was found: every recorded digest matches its file.

## 2. The core models (CORE_DEFAULT_ON) and their blockers

| Model | Architecture | Trained on | Training-source provenance | Upstream licence | Packaging decision | Blocker |
| --- | --- | --- | --- | --- | --- | --- |
| rt.person-detector | RF-DETR Medium, 1 class | Roboflow `badminton-crsqf` | UNKNOWN: the uploader does not say where the 9,900 frames came from | RF-DETR base Apache-2.0 (verified) | PENDING_EVIDENCE | live dataset licence unconfirmed (CC BY 4.0 label only in the export); frame origins; identifiable people |
| rt.racket-detector | RF-DETR Medium | `badminton-crsqf` | UNKNOWN | Apache-2.0 base | PENDING_EVIDENCE | as above |
| rt.shuttle-detector | RF-DETR Medium | `shuttle-4sodm`, `badminton-crsqf` | UNKNOWN for both | Apache-2.0 base | PENDING_EVIDENCE | live licences and frame sources of both sets |
| rt.court-keypoints | ResNet-18 keypoint head | Roboflow `shuttle-a3n01` | **BROADCAST**: BWF TV and tournament highlight frames the uploader did not own | ImageNet torchvision weights | **REPLACEMENT_REQUIRED** | partly trained on broadcast footage; needs retraining on cleared data or a written rights decision |
| rt.pose-vitpose-b | ViTPose-B (upstream) | upstream COCO-family keypoint data | upstream image provenance not reviewed | upstream model card | PENDING_EVIDENCE | **an upstream model licence does not by itself clear its training data**; review needed |
| rt.contact-detector | temporal CNN | **BFMD** (19 BWF TV matches) | BROADCAST, RESTRICTED | — | **REPLACEMENT_REQUIRED** | LICENSE_BLOCKED; would need written licences from BWF and the BFMD authors, or retraining on cleared first-party data |
| rt.stroke-classifier | temporal CNN | **BFMD** | BROADCAST, RESTRICTED | — | **REPLACEMENT_REQUIRED** | as contact |

## 3. Optional roles

| Model | State | Blocker |
| --- | --- | --- |
| cond.llm-narration-qwen2.5-1.5b | PENDING_EVIDENCE | owner decision that narration ships; publisher's acceptable-use terms |
| cond.ai-coach-qwen2.5-1.5b-instruct-ollama | PENDING_EVIDENCE | owner decision; hash-pinned deployment of the quantised build (the server digest above is evidence, not a pin) |
| cond.jersey-vlm-qwen3-vl-8b-ollama | RESEARCH_ONLY, off | licence record for the variant; no accuracy result justifies enabling it; jersey recognition is not authorised |
| cond.jersey-ocr-easyocr | RESEARCH_ONLY, off | weights licence and training-data terms (CRAFT detector: SynthText / ICDAR) |
| cond.person-reid | BLOCKED, no model | ReID is not authorised; no commercially usable training data |
| cond.shuttleset22-tabular-stroke | RESEARCH_ONLY | ShuttleSet22 licence terms (annotations of BWF broadcast matches) |
| cond.nine-class-temporal-stroke, cond.doubles-hitter-stroke | untrained | trained checkpoint on cleared data; approved taxonomy |

## 4. Approval workflow (no approval was created)

The release gate (`models`, `runtime_packaging`) accepts a model only when the registry entry
carries **both** of the following, each with `approved_by`, `approved_on`, `statement` and
`evidence`:
- `approvals.owner_approval`;
- `approvals.legal_approval`.

In addition, `approvals.approved_checkpoint_sha256` must equal the checkpoint digest, and the
`packaging_decision` must be `PACKAGE_APPROVED`. `tests/test_production_release_gate.py` 05 and
11 pin this. Presence in the registry is not approval.

Evidence checklist per model, to be completed by people:

| Item | Required |
| --- | --- |
| Identifiable evidence | the dataset's licence text as served at the time of review (link and archived copy); the upstream model licence; the third-party code licences |
| Training-source provenance | where every training image or clip came from, and the right to use it |
| People in the training data | the basis for using identifiable people's images |
| Authorised reviewer | named owner and named legal reviewer |
| Explicit decision | approve / approve with scope / refuse / replace |
| Decision date | ISO date |
| Scope of permitted use | development / evaluation / commercial deployment |
| Commercial-use decision | yes / no, with reason |
| Redistribution decision | whether the weights may ship inside the image |
| Evidence reference | location of the archived evidence |
| Audit trail | the registry entry is the record; its history is kept in version control |

## 5. Practical outlook (facts, not a decision)

- Three core roles (court, contact, stroke) are REPLACEMENT_REQUIRED by the records. A commercial
  release needs them retrained on cleared data, or replaced.
- Training is prohibited this round.
- The real-footage gate shows 0 cleared videos (`ROUND005_REAL_FOOTAGE_GATE.md`).
