# Round 005: legal review pack

For a qualified lawyer engaged by the project owner, and the owner who briefs them.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, G1.

**This pack contains no legal conclusion and approves nothing.** It was prepared by an
engineering assistant from the project's own records. It says what the platform does with
video, what the records say about rights, and the questions only a lawyer can answer. Templates
referred to here are drafts, not approved consent. Status: **BLOCKED_EXTERNAL_DEPENDENCY**
(decision 9).

It extends `reports/FIRST_PARTY_DATA_LEGAL_REVIEW_PACK.md` (round 003, first-party recording
only) to the whole commercial product. Read that pack first for the consent form questions.

## 1. Platform purpose and intended commercial use

- A coach or club uploads match or training video and receives:
  - player tracking;
  - contact and stroke statistics;
  - rally records;
  - reports (PDF, JSON, CSV);
  - an AI Coach that answers questions from the measured data.
- Intended deployment: a multi-tenant web service. Clubs are tenants, coaches and analysts are
  users, and sign-in is through a third-party identity provider.
- Commercial use is intended. Today the release is blocked by the project's own gate
  (`ROUND005_RELEASE_GATE_RESULTS.json`).

## 2. What happens to a video

| Step | What is done | Where | Retention today |
| --- | --- | --- | --- |
| Upload | stored under its content digest; the original name is kept as a label only | `outputs/uploads/` (container volume) | until deleted; no automatic expiry |
| Analysis | decoded frame by frame; people, racket and shuttle detected; body pose estimated (ViTPose); per-frame records written | `outputs/analysis/` | until deleted |
| Derived data | positions, movement distance and speed, contacts, stroke labels, rally records, display names typed by users | analysis records, name store, scoreboard store | until deleted |
| AI Coach | measured facts are sent to a language model running on the same machine (no external API) | process memory | not stored |
| Reports and exports | generated on demand and downloaded by the user | browser | the user's copy |
| Access log | who did what, with opaque user ids (no e-mail) | `/data/access/audit.jsonl` | until deleted |

**Biometric-adjacent processing:** body keypoints and movement trajectories of identifiable
people. The platform does **not** use face recognition, jersey reading or re-identification.
Those components exist only as switched-off research code, and the release gate keeps them out.

## 3. Rights in the material the product depends on

| Material | What the records say | Source |
| --- | --- | --- |
| Uploaded user videos | the uploader's responsibility; no terms of service exist yet | — |
| Models (15 runtime roles) | 0 of 15 carry owner + legal approval. Contact and stroke models were trained on BFMD (LICENSE_BLOCKED); the court model partly on broadcast footage (RESEARCH_ONLY); person, racket and shuttle detectors on Roboflow Universe sets whose live licence and frame origins are not confirmed; ViTPose and Qwen are upstream models with their own licences | `ROUND005_MODEL_PROVENANCE_AUDIT.md`, `ROUND005_MODEL_APPROVAL_MATRIX.csv` |
| Datasets on disk | 131,753 files need legal review; 14,663 research-only; 11,435 restricted broadcast; 3,125 unknown provenance; 8,314 under a dataset licence still needing an approval record | `ROUND005_DATASET_PROVENANCE_AUDIT.md` |
| First-party footage | none recorded; 0 consent declarations | `config/first_party_recording_consent.json` |
| Software | project code ownership and third-party notices are recorded; the LICENSE is a draft | `docs/legal/OWNERSHIP_DECISION_REGISTER.md`, licensing records |

**Do not assume an upstream model licence covers its training data, or a dataset licence covers
every clip in the dataset.** The records keep these separate on purpose.

## 4. Questions for the lawyer

1. **Customer terms.** What must the customer terms say about:
   - the customer's warranty that they may upload and have processed each video;
   - the people shown in it (players, umpires, spectators, minors);
   - who owns the derived statistics?
2. **Privacy and data protection,** in each country of operation:
   - What is the lawful basis for processing identifiable players' images and pose and movement
     data?
   - Is pose or movement data special-category or biometric data under the applicable law?
   - Is a data protection impact assessment required?
3. **Minors.** Junior players are common in coaching. What guardian consent, age checks and
   retention limits apply?
4. **Retention and deletion.** What maximum retention applies to:
   - uploaded video;
   - analysis records;
   - access logs?

   The platform has no automatic expiry today.
5. **Processor relationships.** Must the identity provider, hosting provider and backup storage
   be named as processors or sub-processors? Do cross-border transfers need contractual
   clauses?
6. **Model training.** May customer uploads ever be used to train or evaluate models? The
   current answer in code is no: only cleared first-party footage may be, through the gate in
   `ROUND005_REAL_FOOTAGE_GATE.md`. Is an explicit opt-in required?
7. **Model distribution.** Can the product ship each model as listed in the model matrix?
   Specifically:
   - Is retraining on licensed data needed for the BFMD-derived and broadcast-derived models?
   - Is attribution or notice needed for the Apache-2.0, MIT and BSD components?
8. **Datasets.** For each dataset family in the dataset matrix: may it be used for training,
   evaluation or redistribution, and is a commercial product covered?
9. **First-party recording.** The consent form and recording protocol questions of the round-003
   pack, §6. Also: is venue or coach consent needed in addition to participant consent?
10. **Withdrawal.** What must happen to footage, derived data and any trained model when a
    participant withdraws consent?

## 5. Documents supplied with this pack

| Document | Status |
| --- | --- |
| `docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`, `docs/legal/CONTRIBUTOR_CONSENT_TEMPLATE.md` | templates, NOT approved |
| `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md`, `FIRST_PARTY_RECORDING_GUIDE.md` | process drafts |
| `ROUND005_FIRST_PARTY_RECORDING_PROTOCOL.md`, `ROUND005_CONSENT_WORKFLOW_SPEC.md` | this round's protocol and workflow specification |
| `ROUND005_MODEL_APPROVAL_MATRIX.csv`, `ROUND005_DATASET_APPROVAL_MATRIX.csv`, `ROUND005_LICENSING_EVIDENCE_GAPS.md` | inventories and evidence gaps |
| `config/first_party_recording_consent.json`, `config/footage_rights_declaration.json` | the record schemas a decision would be written into, by a person |

## 6. What this pack does not do

It gives no legal conclusion. It drafts no terms. It records no consent and no clearance.
