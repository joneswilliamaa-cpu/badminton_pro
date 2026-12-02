# Round 005: licensing evidence gaps

For the project owner and legal counsel: what evidence is missing before any model or dataset
can be approved. Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, F.

No gap is closed by this document. Each row names the evidence that would close it and who can
provide it.

## 1. Models

| # | Gap | Affects | Evidence that would close it | Who |
| --- | --- | --- | --- | --- |
| M1 | BFMD footage is BWF TV broadcast; no licence covers training or commercial use | contact detector, stroke classifier (core) | a written licence from BWF **and** the BFMD authors; or retraining on cleared first-party footage | owner, legal; or new data |
| M2 | Court model trained on Roboflow `shuttle-a3n01`, whose frames are broadcast and tournament video the uploader did not own | court keypoints (core) | a rights decision on the source clips; or retraining on cleared data | owner, legal |
| M3 | Live licence of Roboflow `badminton-crsqf` v1 and `shuttle-4sodm` v2 unconfirmed (an export label only); frame origins unknown; identifiable players | person, racket, shuttle detectors (core) | the licence as currently served (archived); the uploader's statement of frame sources and rights; the basis for identifiable people | owner, legal |
| M4 | ViTPose upstream training data terms not reviewed | pose (core) | review of the model card and training-data terms; an owner packaging decision (in image or external mount) | legal |
| M5 | Qwen2.5 narration / Coach: acceptable-use terms and packaging not decided; quantised build not hash-pinned | optional | review of the publisher's licence and acceptable-use policy; a pinned digest (server digest recorded this round) | owner, legal |
| M6 | EasyOCR and the jersey VLM: weights licence and training-data terms; jersey recognition not authorised | optional, off | licence records; an authorisation to use jersey recognition | owner, legal |
| M7 | ShuttleSet22 tabular model: dataset terms (annotations of BWF broadcast matches) | optional, research only | ShuttleSet22 licence terms | legal |
| M8 | No approval record of any kind: owner, legal, checkpoint binding | all 15 | the approval fields per model (`ROUND005_MODEL_PROVENANCE_AUDIT.md` §4) | owner, legal |

## 2. Datasets

| # | Gap | Files | Evidence that would close it |
| --- | --- | --- | --- |
| D1 | NEEDS_LEGAL_REVIEW: mostly Roboflow-derived training sets and project checkpoints | 131,753 | per dataset: licence as served, item sources, basis for people |
| D2 | RESTRICTED_BROADCAST: BFMD videos and frames, broadcast downloads, FineBadminton-20K, Fine-Badminton | 11,435 | none can make broadcast footage usable without the broadcaster's licence; the gate refuses it |
| D3 | RESEARCH_ONLY: BFMD feature caches, VideoBadminton, research checkpoints | 14,663 | commercial use would need the rights holders' permission |
| D4 | UNKNOWN_PROVENANCE: `unclassified`, `clean-court-corner`, some uploads | 3,125 | the source of each item, or deletion from the training estate (not done here) |
| D5 | LICENSED_DATASET without an approval record | 8,314 (`roboflow-pose`, `clean-pose`) | an approval record by a named dataset approver |
| D6 | Licence conflict on Fine-Badminton (Zenodo CC BY 4.0 vs shipped CC BY-NC 4.0) | 11 | legal reading; treated as restricted meanwhile |
| D7 | Record-keeping: the `unclassified` collection record disagrees with its manifest by 16 files | 16 | the owner corrects the collection record |

## 3. First-party data

| # | Gap | Evidence |
| --- | --- | --- |
| F1 | No participant consent | signed forms + consent declarations (decision 11) |
| F2 | No rights reviewer, annotators, adjudicator, dataset approver | named and granted people (decisions 10, 12, 13) |
| F3 | Consent form and protocol not legally reviewed | decision 9 |
| F4 | Annotation contract not approved | owner approval of a contract version |

## 4. Software

| # | Gap | Evidence |
| --- | --- | --- |
| S1 | LICENSE file is a draft; ownership of contributed code recorded per contributor | `docs/legal/OWNERSHIP_DECISION_REGISTER.md`; owner and legal sign-off |
| S2 | Runtime dependencies: 3 packages carry published advisories (60 distinct) | upgrade per decision 21 (patch P10), then a full regression and an in-image scan |
