# Contributor IP register

Status: **PENDING.** No contributor agreement, IP assignment, employment or institutional
agreement exists in this repository. Nothing below is a signature, a transfer or a claim of
ownership. It records what the git history shows and what still has to be decided.

Last reviewed: 2026-11-10, from `git log --all` on `E:\badmitnton` (HEAD `d516b48`, plus
uncommitted changes in the working tree). `scripts/validate_licensing.py` fails if a git
author is missing from this register, and it refuses any contribution marked VERIFIED without
a recorded legal review. The machine-readable copy of section 1 is `ownership.contributions`
in `config/project_licensing.json`.

## 1. Contributors found in the git history

Owner decisions on ownership are recorded in `OWNERSHIP_DECISION_REGISTER.md`. An owner
decision is not verified legal ownership, and it does not sign or complete any assignment.

Each contributor is classified separately. **No contributor is assumed to be an employee.**

| # | Identity as recorded by git | Period | Commits | Where | Ownership classification | IP assignment | Outstanding |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | `joneswilliamaa-cpu` <joneswilliam1011@gmail.com> | 2026-09-14 to 2026-11-04 | 6 (`e271bb1`, `f80e08f`, `8a8c99e`, `bb4363a`, `530a38d`, `d516b48`) | `main`: every tracked file (2,358 at `d516b48`) | **OWNER_APPROVED** by the project owner on 2026-11-10 (`OWNERSHIP_DECISION_REGISTER.md`, D-OWN-1). Legal ownership NOT_VERIFIED: basis unknown, no document reviewed. Employment status NOT DETERMINED. Not assumed to be an employee, of `captainx.ai` or anyone else. | NOT REQUIRED if C1 is the owner; otherwise PENDING | Confirm the legal name of C1 and that C1 is the owner. Confirm that no employer, client, university or funding body has a claim on work done in this period (section 4). |
| C2 | `soorajvt` <techops@captainx.ai> | 2026-10-07 | 1 (`a14e1da`) | Branch `origin/sooraj-pipeline` only, **not merged into `main`** (section 2) | **EMPLOYMENT_BASED_PENDING_VERIFICATION.** The owner reports that C2 may be an employee of the company. Not verified: no employment document has been reviewed. | **NOT REQUESTED** (section 3.4) | Supporting documents (section 3.2), then legal review. Kept separate from C1 and from `main` until C2's identity and employment status are verified. |

## 2. The `sooraj-pipeline` contribution (C2), separately classified

| Field | What the repository shows |
| --- | --- |
| Commit | `a14e1da6ebde2f035e12f3752f87e84418597254`, "Add chunk merge for parallel per-minute video processing" |
| Author and committer | `soorajvt` <techops@captainx.ai>, both. `soorajvt` is a git configuration name, not a verified legal name. `techops@` reads as a role or team mailbox, so the address may not identify one person. |
| Date | 2026-10-07 17:52:13 +0530. That is the committing machine's clock and time zone. It is not evidence of where, or for whom, the work was done. |
| Branch point | `bb4363a` on `main` (2026-09-14). The branch has never been merged. |
| New files | `src/chunk_merge.py` (728 lines), `src/tests/test_chunk_merge.py` (371), `scripts/merge_chunks.py` (96), `src/aggregate_layers.py` (213) |
| Edited file | `src/unified_pipeline.py`: 191 lines removed, 3 added (an import, and the class now inherits `AggregateLayersMixin`) |
| C1's code inside it | 132 of the 133 distinct lines removed from `src/unified_pipeline.py` reappear in `src/aggregate_layers.py`; the commit message says they "move verbatim". That code was written by C1 on `main` (2026-09-14). **Moving it does not make it C2's work or C2's employer's.** C2's original material is the three other new files, the mixin wrapper, and the 3 edited lines. |
| On `main` today | None of the four new files exists in the working tree, and no file on `src/` or `scripts/` imports `chunk_merge` or `AggregateLayersMixin` (checked 2026-11-10). The product does not run this code. |
| AI assistance | The commit carries `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (section 5). |

## 3. Employment-based ownership assessment (C2)

### 3.1 The rule to apply, subject to legal review

Copyright Act, 1957 (India). A computer program is a literary work (s. 2(o)). Under s. 17
the author is the first owner, but proviso (c) says that for "a work made in the course of
the author's employment under a contract of service or apprenticeship ... the employer
shall, in the absence of any agreement to the contrary, be the first owner of the copyright
therein". (This wording must be checked against the official India Code text at legal review.)

If proviso (c) applies, the employer owns the work from creation, and **no assignment from
C2 is needed or requested**. It applies only if all of the following hold, and each must be
shown by a document, not inferred from git:

| # | Condition | Evidence in the repository | Document required |
| --- | --- | --- | --- |
| 1 | C2 is an identified person, and that person is the author of `a14e1da` | Git name `soorajvt` and a role mailbox only | Identity confirmation from the employer (legal name; that this person made the commit) |
| 2 | The relationship is a **contract of service** (employment or apprenticeship), not a **contract for service** (contractor, consultant, agency staff, intern on a services contract) | NONE | Employment agreement or appointment letter |
| 3 | The employing **legal entity** is identified | NONE. `captainx.ai` is a web domain, not a legal entity | Registered name of the employer (for an Indian company: name and CIN) |
| 4 | Employment covered 2026-10-07 | NONE | Joining date, and exit date if any, from HR records |
| 5 | The work was made **in the course of** that employment, within assigned duties | NONE. The work concerns this product's video pipeline, but whether that was C2's job is not recorded | Role description, or a written assignment of the task |
| 6 | No **agreement to the contrary** exists | NONE FOUND (absence in the repository is not proof that none exists) | Confirmation from the employer and from C2, plus the IP clause of the employment agreement |
| 7 | Indian law governs the employment | NONE. A `+0530` time zone is not evidence | Governing-law clause, or the place of employment |

### 3.2 Documents to obtain (none received yet)

1. Employment agreement or appointment letter, including its IP or invention-assignment clause.
2. HR confirmation of C2's legal name, role, and employment dates.
3. The employer's registered legal name (and CIN for an Indian company).
4. A role description or task record covering the chunk-merge work.
5. Written confirmation from the employer, and from C2, that no contrary agreement exists.
6. If the employer is **not** the project owner: the agreement between the employer and the
   project owner under which the project may use the code (section 3.3).

### 3.3 What each outcome means

| Finding after document review | Copyright owner of C2's original material | What is needed |
| --- | --- | --- |
| Employee, in the course of employment, no contrary agreement, and the employer **is** the project owner | The employing legal entity, as first owner (s. 17(c)) | Nothing from C2. Record the entity in `project_licensing.json`, then legal review |
| Same, but the employer is **not** the project owner | The employing legal entity | A written assignment or licence **from the employer** to the project owner (s. 18; s. 19 requires writing signed by the assignor). Not from C2 |
| Employee, but the work was **outside** the course of employment | C2 personally | Assignment or licence from C2 |
| A contrary agreement exists | Whoever that agreement names | Follow the agreement |
| Contractor or consultant (contract for service) | C2, or C2's firm, unless a written assignment exists | Written assignment under s. 19. Proviso (c) does not apply |
| Facts cannot be established | Unresolved | Do not merge the branch |

Under s. 19, if a written assignment does not state its duration it is deemed to be five
years (s. 19(5)), and if it does not state its territory it is presumed to extend to India
only (s. 19(6)). Any assignment drafted for this project should state both.

### 3.4 Assignment policy for C2

**No IP assignment is requested from C2 now.** If C2 is the company's employee and the work was
in the course of employment, the company already owns it and a personal assignment is
unnecessary. One is requested only if document review shows one of the cases in 3.3 that
needs it. The branch is not on `main` and is not in the product, so nothing is blocked
in the meantime. **Do not merge `sooraj-pipeline` until this section is resolved.**

### 3.5 Recording the outcome

When the documents have been reviewed:

1. Fill in each row of 3.1 with the document that establishes it. Store the documents outside
   the repository and record only where each is held.
2. Record the employing legal entity's exact registered name as `copyright_owner` of C2's
   contribution in `config/project_licensing.json`, and set `employer_legal_entity`.
3. A lawyer reviews the finding. Record `legal_review.reviewed_by` and `reviewed_on`.
4. Only then set the contribution's status to `VERIFIED`. The validator refuses VERIFIED
   without documents reviewed and a legal review, and refuses a named owner before VERIFIED.

## 4. Items for legal review

1. **C2's ownership** (section 3): employment status, employing entity, course of employment,
   contrary agreements, and whether Indian law applies.
2. **Employer, client or institution of C1.** Nothing in the repository says whether C1 built
   this as an individual, as an employee (of any organisation), as a contractor, or with an
   institution. Any of those can carry an IP claim. A brief written statement from C1
   resolves it. **C1 is not assumed to be an employee of `captainx.ai`.** If C1 were employed
   by the same company, s. 17(c) could make the company the owner of `main` too. That
   question is open, not presumed.
3. **The relationship between C1, C2 and "the company".** The owner's update (2026-11-10)
   refers to "the company" without naming it. Whether that company is the organisation
   behind `captainx.ai`, and whether it or C1 is the project owner, is not recorded.
4. **AI-assisted authorship** (section 5).
5. **Adapted third-party code** is not owned by any contributor or employer and stays under
   its own licence: COURTSIDE (MIT, Jayden Lim) and BST (MIT, Jing-Yuan Chang). See NOTICE.

## 5. AI-assisted contributions

Four commit messages carry the trailer `Co-Authored-By: Claude ... <noreply@anthropic.com>`:
`e271bb1`, `530a38d`, `d516b48` (by C1) and `a14e1da` (by C2). Much of the working tree was
written with an AI coding assistant. Whether, and how far, AI-generated code is protected by
copyright depends on the jurisdiction and on the human contribution to it. Under Indian law,
the author of a computer-generated work is "the person who causes the work to be created"
(s. 2(d)(vi)). How that applies here is recorded for **legal review**. It is not a
contributor needing an assignment.

## 6. Status summary

| Item | Status |
| --- | --- |
| Contributors identified in git | VERIFIED (2 author identities) |
| Legal identity of each contributor | PENDING |
| Ownership of `main` (C1): owner decision | OWNER_APPROVED (2026-11-10, D-OWN-1); not an engineering blocker |
| Ownership of `main` (C1): legal ownership | NOT_VERIFIED |
| Ownership of `sooraj-pipeline` (C2) | EMPLOYMENT_BASED_PENDING_VERIFICATION (outside D-OWN-1) |
| Employing legal entity of C2 | PENDING (not identified) |
| Employment documents reviewed | none (0 of 6 in section 3.2) |
| Employer or institutional claims on C1 | NEEDS_REVIEW |
| Assignment from C2 | NOT REQUESTED (only if section 3.3 shows one is needed) |
| Assignment or confirmation from C1 | PENDING |
| Legal review | PENDING |
| Signed agreements on file | none |

To record a completed assignment: store the signed document outside the repository, add its
date, the parties and where it is held to this table, and only then change the item's
status. Templates: `CONTRIBUTOR_IP_ASSIGNMENT_TEMPLATE.md`, `CONTRIBUTOR_CONSENT_TEMPLATE.md`.
