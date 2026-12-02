# Ownership decision register

This register records decisions the **project owner** makes about ownership of the
original code. An owner decision is **not** independently verified legal ownership. Legal
ownership becomes VERIFIED only when the supporting documents have been reviewed and a legal
review is recorded (`ownership.legal_verification` in `config/project_licensing.json`).
`scripts/validate_licensing.py` checks that every owner approval in the record is entered
here, and that the two are never confused.

Nothing in this register is a signature, an IP assignment, or a transfer of rights.

## Decisions

### D-OWN-1: Code ownership (Blocker 3), 2026-11-10

| Field | Entry |
| --- | --- |
| Status | **OWNER_APPROVED**, subject to the actual supporting ownership evidence |
| Decision | Proceed with the project's ownership decision. Code ownership (Blocker 3) is **not an active engineering blocker**. |
| Owner's words | "I approve proceeding with the project's ownership decision. I do not want Blocker 3 to remain an active engineering blocker." |
| Given by | The project owner, as a written instruction in the project's Claude Code session. The session account is joneswilliam1011@gmail.com, which is also the e-mail of git identity C1 (`joneswilliamaa-cpu`). The owner's legal name was not provided. |
| Date | 2026-11-10 |
| Scope | Ownership of the original code on `main`: contribution **C1-main** |
| Not in scope | **C2-sooraj-pipeline**: unmerged and not in the product. It stays EMPLOYMENT_BASED_PENDING_VERIFICATION (contributor register, section 3). Also third-party code, models, checkpoints and datasets, which stay under their own licences and records. |
| Copyright holder named | **None.** The approval does not name a holder. LICENSE keeps its placeholder, and NOTICE, the About page and the PDFs name no holder. |
| Legal ownership | **NOT_VERIFIED.** No ownership document has been reviewed, and no legal review is recorded. |
| Signatures and assignments | **None exist, and this decision creates none.** No contributor assignment is recorded as completed. |
| Git history and contributor records | Unchanged. Both contributors stay in `CONTRIBUTOR_IP_REGISTER.md` and in `ownership.contributions`. |
| Effect on commercial clearance | None. The project stays **NOT_CLEARED** because of the model and dataset restrictions, which this decision does not touch. |

#### What remains open under D-OWN-1 (legal follow-up, not engineering work)

1. The copyright holder's legal name, an individual or an entity, supplied by the owner.
2. C1's written statement that no employer, client, institution or funder has a claim on
   work done between 2026-09-14 and 2026-11-04.
3. A legal review of the evidence. Only after it may `legal_verification.status` become
   VERIFIED.
4. C2's employment documents, separately (contributor register, section 3.2). These are
   needed only before `sooraj-pipeline` is merged.

## Recording a further decision

1. Add a section `D-OWN-<n>` with the same fields, quoting the owner's words exactly.
2. Update `ownership.owner_decision` in `config/project_licensing.json` (approver, date and
   verbatim text are required).
3. Run `scripts/validate_licensing.py --write-notice --write-report` and `tests/test_licensing.py`.

Never record a signature or a completed assignment here. A signed document is stored
outside the repository and listed under the contribution's `signed_documents` (date,
parties, where it is held). The validator refuses a completed assignment without one.
