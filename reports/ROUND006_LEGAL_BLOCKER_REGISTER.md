# Round 006: legal blocker register

For the project owner and legal counsel. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, workstream K.

No blocker below was closed this round. No consent, rights, licence, ownership, reviewer or
approval record was created or changed.

| # | Blocker | Status | Who can close it | Evidence needed |
| --- | --- | --- | --- | --- |
| L1 | Contact and stroke models trained on BFMD (BWF TV broadcast) | BLOCKED_EXTERNAL_DEPENDENCY | rights holders (BWF, BFMD authors) or retraining on cleared data | written licence, or replacement models |
| L2 | Court model trained partly on broadcast frames | BLOCKED_EXTERNAL_DEPENDENCY | rights holder / retraining | rights decision or replacement |
| L3 | Detector datasets' live licences and frame sources unconfirmed | PENDING_OWNER_ACTION | owner + legal | licence as served, uploader's source statement |
| L4 | Upstream model terms (ViTPose, Qwen, EasyOCR, jersey VLM) unreviewed | PENDING_OWNER_ACTION | legal | licence and acceptable-use review |
| L5 | 0 of 15 models approved | PENDING_OWNER_ACTION | owner + legal | approvals bound to checkpoint hashes |
| L6 | No dataset approved; 160,976 files in blocking statuses | PENDING_OWNER_ACTION | dataset approver + legal | per-collection approval records |
| L7 | No participant consent (0 declarations) | BLOCKED_EXTERNAL_DEPENDENCY | participants, session leads | signed forms + consent declarations |
| L8 | Consent form, recording protocol, retention and minors not legally reviewed | BLOCKED_EXTERNAL_DEPENDENCY | a lawyer | review of `ROUND005_LEGAL_REVIEW_PACK.md` |
| L9 | No rights reviewer, dataset approver, annotators or adjudicator | PENDING_OWNER_ACTION | owner | named people with permissions |
| L10 | 0 real videos cleared for evaluation; real-world accuracy NOT_EVALUATED_NO_ELIGIBLE_DATA | BLOCKED_EXTERNAL_DEPENDENCY | the people in L7 to L9 | the records in `ROUND005_REAL_FOOTAGE_GATE.md` |
| L11 | No customer terms (upload warranty, people in footage, derived data ownership) | PENDING_OWNER_ACTION | owner + legal | terms of service |
| L12 | LICENSE file is a draft | PENDING_OWNER_ACTION | owner + legal | final licence |

**Commercial deployment remains blocked** until all necessary model, dataset and footage rights
are verified.
