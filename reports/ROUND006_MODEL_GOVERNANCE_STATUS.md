# Round 006: model governance status

For the project owner, legal counsel and the future model reviewer. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, workstream K.

**Status: PENDING_OWNER_ACTION. 0 of 15 runtime models approved.** No model was approved,
trained, enabled or packaged. No weights changed.

## Revalidated this round

The checkpoints were re-hashed read-only against `config/runtime_model_registry.json`. The
resulting matrix is byte-identical to `ROUND005_MODEL_APPROVAL_MATRIX.csv`:

| Result | Models |
| --- | --- |
| Hash matches the registry | 9: person, racket, shuttle, court, ViTPose, contact, stroke, Qwen2.5 narration, EasyOCR |
| Out of process (Ollama), no registry digest | 2 |
| Directory artefact (192 files) | 1: ShuttleSet22 tabular |
| No checkpoint | 3: ReID, nine-class stroke, doubles hitter |

The registry file is unchanged.

## Blockers, model by model (unchanged)

| Model | Training source | Status | What clears it |
| --- | --- | --- | --- |
| contact detector, stroke classifier | **BFMD: BWF TV broadcast** | REPLACEMENT_REQUIRED | written rights from BWF and the BFMD authors, or retraining on cleared first-party data. **Blocked until rights are independently established** |
| court keypoints | Roboflow `shuttle-a3n01` (broadcast frames) | REPLACEMENT_REQUIRED | a rights decision on the source clips, or retraining |
| person, racket, shuttle detectors | Roboflow sets, live licence unconfirmed, frame origins unknown | PENDING_EVIDENCE | licence as served (archived), frame sources and rights, basis for identifiable people |
| ViTPose | upstream (COCO-family) | PENDING_EVIDENCE | review of upstream training-data terms; packaging decision |
| Qwen narration / Coach | upstream | PENDING_EVIDENCE | licence and acceptable-use review; hash-pinned quantised build |
| Jersey VLM, EasyOCR | upstream | RESEARCH_ONLY, off | licence records; jersey recognition is not authorised |
| ReID | none | BLOCKED | not authorised |
| ShuttleSet22 tabular | annotations of BWF broadcast | RESEARCH_ONLY | dataset terms |
| nine-class, doubles hitter | untrained | — | training on cleared data (prohibited this round) |

## Evidence checklist for an authorised reviewer, per model

Each model needs:
- the checkpoint SHA-256 (in the matrix);
- the licence evidence (archived copy);
- the training-data source and the right to use it;
- the basis for identifiable people;
- the rights and consent scope;
- the authorised reviewer (owner and legal);
- the approval date;
- the permitted usage (development / evaluation / commercial);
- the redistribution decision;
- the evidence reference.

The full list is in `ROUND005_MODEL_PROVENANCE_AUDIT.md` §4. The release gate accepts an
approval only when it is bound to the checkpoint hash (`models`, `runtime_packaging`).
