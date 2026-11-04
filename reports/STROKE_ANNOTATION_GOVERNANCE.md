# Stroke annotation governance

**For:** the project owner, who alone can register people, grant permissions and approve; and the reviewers, annotators and adjudicators who will later work under these rules.

**Date:** 2026-10-11; updated 2026-10-12 with the owner's policy decisions (§9).

**Status: `BLOCKED`.** No one can approve the annotation contract, annotate, adjudicate or record a rights decision today.

- **Approving authorities:** 0.
- **Stroke permissions:** 0. The permission ledger does not exist yet.
- **Approval or decision records:** 0. None was created, and the code cannot create one by itself.

**Evidence:** `python -X utf8 scripts/stroke_annotation_governance.py status` (exit 1) → `outputs/stroke_classification/governance_status.json`.

## 1. What was built, and why it extends the registry instead of replacing it

**Identity stays where it was.** `config/reviewer_registry.json` (`reviewer_registry/2`) still says *who* a person is:

- `reviewer_id`, `display_name`, `role`, `status`, `registered_at`;
- the owner writes these entries, as before.

**Permissions are new, and live only in a ledger:** `config/stroke_permission_ledger.jsonl`.

- **Append-only and hash-chained.** Every entry carries the previous entry's sha256.
- **Every grant and revocation stays in it** with who authorised it, when it takes effect and where the authorisation is written down.

**Why not more `scope` entries in the registry:** a scope can be edited without trace, and the registry's existing `scope_changes` history is inline and unchained. A permission that changes without audit history is exactly what this milestone must prevent. So **a stroke scope typed into the registry grants nothing**; that rule has its own test.

**No second app was built.** The governance layer sits behind:

- the existing per-video data gate;
- the annotation store;
- the pre-training gate.

**Code:**

| file | role |
|---|---|
| `src/stroke_temporal/governance.py` (`stroke_governance/1`) | the ledger, effective permissions, approval logs |
| `src/stroke_temporal/rights_review.py` (`footage_rights_review/2`) | human footage-rights decisions; invalidation for reconsideration (2026-10-12) |
| `src/stroke_temporal/heldout_freeze.py` (`stroke_heldout_freeze/1`, 2026-10-12) | the freeze of acceptance criteria and minimums before held-out labelling |
| `src/stroke_temporal/audit_anchor.py` (`audit_anchor/1`, 2026-10-12) | head hashes of every audit log, kept outside the working copy; read-only verification |
| `scripts/stroke_annotation_governance.py` | the owner's command line: read-only `status`, plus the recorded acts in §5 |

## 2. Permissions

| permission | lets a person | granted by |
|---|---|---|
| `STROKE_ANNOTATE_PASS_1` | record the first labelling pass | the owner, or an effective contract approver |
| `STROKE_ANNOTATE_PASS_2` | record the independent second pass | the owner, or an effective contract approver |
| `STROKE_ADJUDICATE` | resolve a pass-1 / pass-2 disagreement | the owner, or an effective contract approver |
| `STROKE_CONTRACT_APPROVE` | approve the annotation contract | **the owner only** |
| `STROKE_REQUIREMENTS_APPROVE` | approve the training-data requirements and a training dataset manifest | **the owner only** |
| `DATASET_RIGHTS_REVIEW` | record a footage-rights decision | **the owner only** |

**"The owner"** is the reserved **system identity** `PROJECT_OWNER`, never a reviewer.

- **It cannot be registered.** A registry entry that spells it in any case, spacing, separator or character width (`project owner`, `Project-Owner`, full-width letters) is refused.
  - The reserved id holds no permission.
  - While such an entry exists, the registry is reported `REVIEWER_REGISTRY_UNSOUND`, and **no permission, approval or rights decision can be recorded** until it is removed.
  - The legacy annotation app never lists it as a reviewer.
- **A look-alike is refused, never taken as the owner.** `authorised_by: project_owner` and similar spellings are refused, not normalised.
- **The tools still cannot verify who types the exact name.** Anyone who can run the command line can claim it. That is why every act needs a written authorisation reference, is chained, and has its head anchored outside the working copy (§7).

## 3. The rules

Each refusal is an error with its reason. Nothing is coerced.

**Identity:**

- The person must be in the registry with a `display_name` and an ISO `registered_at`, and must be `ACTIVE`.
- The two APPROVE permissions also require the role `APPROVING_AUTHORITY`, the role the project's annotation policy names.
- An `INACTIVE` status overrides any grant immediately.

**Changes:**

- **No self-grant.** `authorised_by` must be someone else.
- **Every grant and revocation needs an authorisation reference:** where the authorisation is written down.
- The approval permissions and rights review are granted and revoked **only by `PROJECT_OWNER`**.
- **Grants can have an end date** (`effective_until`); an expired grant stops counting.
- **Revocation is an appended entry.** The grant stays in the history, and a question about the past ("was this person authorised on that date?") still gets the true answer.
- **Revoking a labelling permission** needs `PROJECT_OWNER` or an effective contract approver, the same authority that could have granted it.

**No escalation through the ledger file (closed 2026-10-12).** Until this round, a correctly chained `GRANT` entry appended *around* `grant()` was honoured whatever it said. Now every grant is re-validated **each time the permission is used**, and one that breaks a rule grants nothing:

- an owner-only permission granted by anyone but `PROJECT_OWNER`;
- a labelling permission granted by someone who was not then an effective contract approver;
- a self-grant;
- a grant without a reference;
- a grantor imitating the owner's name.

Such entries are listed in `status()["unauthorised_ledger_grants"]`, and the status reports `LEDGER_HOLDS_UNAUTHORISED_GRANTS`.

The check of a grantor reads only owner-authorised entries, so validation can never loop. Two approvers granting each other labelling permissions terminates, and both lose approval power by separation of duties.

**Separation of duties.** It is enforced when a grant is made **and** re-checked every time a permission is used.

- An approver holds no labelling permission, and a labeller cannot be made an approver. **An annotator therefore cannot approve their own contract.**
- One person may hold both pass permissions, but **never records both passes of the same event**.
- **An adjudicator never adjudicates an event they annotated.**

**Failing closed:**

- **A broken ledger makes nothing effective.** A single edited byte in any entry is enough, and nothing more may be appended to it.
- The same holds for every approval log, the rights-review log and the annotation store.

## 4. Approvals and decisions

**Approval logs.** Each is append-only and hash-chained, and binds an approval to **one version and its exact bytes**.

| subject | log | permission |
|---|---|---|
| annotation contract | `config/stroke_annotation_contract.approvals.jsonl` | `STROKE_CONTRACT_APPROVE` |
| training-data requirements policy | `config/stroke_training_requirements.approvals.jsonl` | `STROKE_REQUIREMENTS_APPROVE` |
| training dataset manifest | `config/stroke_training_dataset.approvals.jsonl` | `STROKE_REQUIREMENTS_APPROVE` |

**How an approval is judged:**

| status | when |
|---|---|
| `APPROVED` | an entry for this version and these bytes, by someone who held the permission **when they approved and still holds it** |
| `NOT_APPROVED` | no approval entry at all (**today, for all three**) |
| `STALE` | approvals exist, but for other bytes or another version; or the approver has since been revoked |
| `INVALID` | the approver did not hold the permission when they approved (including an entry typed in by hand, or backdated), or the log's chain is broken |

**Footage-rights decisions:** `config/footage_rights_review_ledger.jsonl`.

- **Who:** a person holding `DATASET_RIGHTS_REVIEW` records one of `RIGHTS_CLEARED`, `NEEDS_MORE_EVIDENCE`, `REJECTED` or `LICENSE_BLOCKED` for **one content sha256**.
- **What it must cite:**
  - an evidence reference;
  - for `RIGHTS_CLEARED`, the permitted uses and the sha256 of the rights declaration it rests on.
- **Edits stay visible.** If that declaration is later edited, the decision becomes `STALE` and stops counting. Both the edit and the old decision stay visible.
- **A later decision supersedes an earlier one.** Nothing is erased.
- **What a decision cannot do:**
  - lift a documentary `LICENSE_BLOCKED` finding;
  - turn a filename, an upload record or technical access into a right.
- **Revocation (owner decision, 2026-10-12):** revoking a rights reviewer **blocks their future decisions and never silently invalidates past ones.**
  - A decision made while the reviewer was authorised stays `DECIDED`.
  - Every audit shows `reviewer_authorised_now: false` beside it. The data gate row carries `rights_reviewer_authorised_now`.
  - An approval, by contrast, stops counting when its approver is revoked, because it is an ongoing endorsement. The held-out freeze is the exception: it is a historical fact, like a rights decision.
- **Reconsideration on new evidence: the documented process.**

  ```text
  python -X utf8 scripts/stroke_annotation_governance.py invalidate-rights-decision \
      --entry <the decision's entry_sha256> --actor <a DATASET_RIGHTS_REVIEW holder, or PROJECT_OWNER> \
      --reason "<why it must be reconsidered>" --evidence "<where the new evidence is held>" --confirm
  ```

  1. An `INVALIDATE` entry is **appended**. The original decision stays in the log, and nothing is edited or deleted.
  2. The bytes become `INVALIDATED` → **BLOCKED** until a **new** decision is recorded after the invalidation. Nothing falls back to an older decision.
  3. A reason and a new evidence reference are required. A decision cannot be invalidated twice.
- **Licence-blocked footage never becomes eligible through a routine review decision:**
  - A documentary `LICENSE_BLOCKED` finding in the rights registry is never lifted by this log. The data gate FAILs it whatever any decision says, and the command line refuses to record `RIGHTS_CLEARED` for such bytes.
  - A `LICENSE_BLOCKED` decision in this log stands against every later decision. `record()` refuses `RIGHTS_CLEARED`, and even a decision appended around `record()` does not count.
  - Only `PROJECT_OWNER`, citing documentary evidence such as a new licence, can invalidate a `LICENSE_BLOCKED` decision. A rights reviewer cannot.

## 5. What you do, in order (the agent does none of this)

**Identity first.** Add each person to `config/reviewer_registry.json` yourself, with:

- `reviewer_id`;
- `display_name`;
- `role` (`APPROVING_AUTHORITY` or `BADMINTON_DOMAIN_REVIEWER`);
- `status: ACTIVE`;
- `registered_at`.

**The minimum staffing** is four permission holders across at least four people:

| need | permission | rule |
|---|---|---|
| 1 approving authority | `STROKE_CONTRACT_APPROVE`, `STROKE_REQUIREMENTS_APPROVE` | role `APPROVING_AUTHORITY`; holds no labelling permission |
| 2 annotators | `STROKE_ANNOTATE_PASS_1`, `STROKE_ANNOTATE_PASS_2` | two different people do the two passes of any event |
| 1 adjudicator | `STROKE_ADJUDICATE` | never someone who annotated the event |
| 1 rights reviewer | `DATASET_RIGHTS_REVIEW` | may be the approving authority; that is your choice |

**Then the recorded acts.** Every command refuses without `--confirm`, and refuses unless the actor holds the permission. `REF` is where your written authorisation lives, for example a dated signed note.

```text
python -X utf8 scripts/stroke_annotation_governance.py grant --reviewer ID \
    --permission STROKE_CONTRACT_APPROVE --authorised-by PROJECT_OWNER --reference REF --confirm
python -X utf8 scripts/stroke_annotation_governance.py approve-contract --approver ID --reference REF --confirm
python -X utf8 scripts/stroke_annotation_governance.py rights-decision --sha256 HEX --decision RIGHTS_CLEARED \
    --reviewer ID --evidence REF --uses storage,annotation,training,evaluation --declaration-sha256 HEX --confirm
python -X utf8 scripts/stroke_annotation_governance.py approve-requirements --approver ID --reference REF --confirm
python -X utf8 scripts/stroke_annotation_governance.py freeze-heldout --approver ID --reference REF --confirm
python -X utf8 scripts/stroke_annotation_governance.py approve-dataset --approver ID --reference REF --manifest PATH --confirm
python -X utf8 scripts/stroke_annotation_governance.py authorise-evaluation --approver ID --reference REF --confirm
python -X utf8 scripts/stroke_annotation_governance.py invalidate-rights-decision --entry SHA --actor ID \
    --reason R --evidence REF --confirm
python -X utf8 scripts/stroke_annotation_governance.py revoke --reviewer ID --permission P --authorised-by PROJECT_OWNER --reference REF --confirm
```

**After every act:**

- The command prints the new entry's `entry_sha256` and whether its head was anchored outside the working copy (§7).
- Copy that hash to a place you control.

**The order matters:**

1. grant permissions;
2. approve the contract;
3. record rights decisions;
4. approve the requirements policy;
5. **set the two open acceptance criteria, then freeze the criteria with the minimums** (`freeze-heldout`). This must happen **before any held-out label exists**;
6. annotate (two blind passes, then adjudication);
7. build the manifest (`annotation_readiness.build_manifest`) and approve it;
8. only then apply the training-config proposal (`STROKE_DATA_AND_TRAINING_READINESS.md` §A.7);
9. for the single held-out evaluation, `authorise-evaluation` for the frozen evaluation manifest.

## 6. Today, measured

| item | value |
|---|---|
| registry | 1 reviewer: ACTIVE, role `BADMINTON_DOMAIN_REVIEWER`, scopes `serve_subtype_annotation` and `external_validation_annotation`. **0 approving authorities**; 0 reserved-identity entries; `registry_problems: []` |
| ledger | absent → every permission has 0 holders; 0 unauthorised grants |
| blockers | `NO_APPROVING_AUTHORITY_WITH_CONTRACT_APPROVAL`, `NO_REQUIREMENTS_APPROVER`, `NEEDS_TWO_ANNOTATORS_AND_A_SEPARATE_ADJUDICATOR`, `NO_DATASET_RIGHTS_REVIEWER` |
| contract | `nine_class_annotation_contract/1`, `NOT_APPROVED` (`NO_APPROVAL_RECORD`), sha `2df5f6e1…` |
| requirements policy | `NOT_APPROVED` (`NO_APPROVAL_RECORD`), sha `d77fc42b…` |
| held-out freeze | `NOT_APPROVED` (`NO_HELDOUT_FREEZE_APPROVAL`). The criteria file `fcc01c52…` still has the owner's two values unset: `per_class_recall_lower_bound_floor` and `abstention_rate_ceiling` |
| dataset manifest | absent |
| rights decisions | 0 |
| audit anchors | `verify-anchors` → `OK`: every covered log `ABSENT`, anchor journal empty (`outputs/stroke_classification/audit_anchor_verification.json`) |

**Evidence:** `outputs/stroke_classification/governance_status.json`.

**Nobody was registered or nominated.** The one registered reviewer was given no permission, and no approval, freeze, decision, consent or label was created. Registering a real person needs your explicit authorisation and their identity details, so **the reviewer requirement stays `BLOCKED`**.

## 7. The audit logs: anchoring, limits and verification

**What each log is:** an append-only JSONL file in which every entry carries the sha256 of the previous one (`prev_entry_sha256`) and of its own content (`entry_sha256`). That covers:

- the permission ledger;
- the contract, requirements, held-out-freeze, dataset and evaluation approval logs;
- the rights-review log;
- the annotation store.

**What the chain alone shows:**

- an edited entry;
- an entry deleted from the middle;
- entries reordered.

**What the chain alone cannot show:**

- **A consistent rewrite.** Someone who rewrites a file from the start and recomputes every hash gets a chain that verifies. Nothing secret goes into a hash, so anyone with write access can do it.
- **A deletion from the end, or of the whole file.** The remaining entries still verify.

**Anchoring (new, 2026-10-12).** After every append to a log inside the repository, the log's entry count and newest `entry_sha256` are appended to an **anchor journal outside the working copy** (`src/stroke_temporal/audit_anchor.py`).

- **Where:** `$BADMINTON_AUDIT_ANCHOR_DIR` if set, else the per-user application-data folder (`badminton_pro/audit_anchors`). Reports never print that folder's path.
- **Inside the repository is refused,** because it would travel, and could be rewritten, with the logs.
- **The journal is itself hash-chained.**
- **Tests and sandboxes never write to it.** Only logs inside the repository are anchored automatically, and tests use temporary folders; test 28 checks that the real folder is untouched.
- **A failed anchor write** never undoes the entry. It is reported in the command's output (`anchor: ANCHOR_WRITE_FAILED`), and `verify-anchors` shows it as `EXTENDED`.

**The verification procedure** (read-only):

```text
python -X utf8 scripts/stroke_annotation_governance.py verify-anchors      # exit 0 OK, 1 WARN, 2 FAIL
```

| state | meaning | action |
|---|---|---|
| `CONSISTENT` | the log ends exactly at its last anchored entry | none |
| `EXTENDED` | entries appended after the last anchor (an anchor write failed, or someone appended outside the tools) | find who appended them; re-anchor only after checking them |
| `REWRITTEN` | the anchored entry is no longer at its anchored position, or the log is shorter | **treat as tampering:** stop using the log and restore it from a trusted copy |
| `MISSING` | an anchored log was deleted | restore it |
| `UNANCHORED` | a log exists that was never anchored | it predates anchoring, or was created outside the tools |
| `ABSENT` | no log, no anchor | nothing to check (today, for all eight logs) |

**Then compare by hand:**

1. Take the newest `entry_sha256` of each log, from the command output or the file's last line.
2. Compare it with the copy you kept outside this machine.
3. A difference means a rewrite that the local anchor may also have missed.

**Limits that remain, stated plainly:**

- **Same machine, same account.** The anchor folder is outside the working copy but on the same computer, under the same user. Whoever can rewrite a log can usually rewrite the anchor journal too. The anchor raises the bar and makes accidents visible; **it is not proof**.
  - For real assurance, set `BADMINTON_AUDIT_ANCHOR_DIR` to storage the repository's users cannot write, or keep each printed head hash somewhere independent: an email to yourself, a signed note, a commit on another machine.
- **No signatures.** An entry says who acted, but nothing cryptographically proves that the named person typed it. The `PROJECT_OWNER` name, in particular, is unauthenticated.
- **No login system.** Identity is what the registry says. Run the tools on the responsible person's own machine, as with the existing annotation apps.
- **Clocks.** `recorded_at`, `approved_at` and `decided_at` come from the local clock. A wrong clock is not detected. This matters for the held-out freeze, which is why the freeze's approval record, not the timestamps, is the primary evidence.
- **Concurrency.** There is no file lock. Two processes appending to one log at the same moment could fork its chain, which then **fails closed**: everything that depends on that log is blocked until a person repairs it. Run one recording tool at a time.
- **The existing nine-class app is not yet wired to the two-pass store.** The integration plan is in `STROKE_NINE_CLASS_ANNOTATION_CONTRACT.md` §7. Until then, that app's single-pass export refuses everything (§9).

## 8. Tests

All fixtures are synthetic, in temporary folders: invented identities, grants citing `synthetic-test-fixture`, nothing written to a real record or to the real anchor folder.

**`tests/test_stroke_annotation_governance.py`: 28 / 28.**

| covers | test |
|---|---|
| missing approving authority | 01 |
| unauthorised approval (wrong role, no grant, inactive, unregistered, incomplete identity, hand-written or backdated entry) | 02 |
| grant rules: owner-only, no self-grant, reference required, separation both ways, registry scopes grant nothing | 03 |
| revoked and expired permissions; history kept; the past not rewritten | 04 |
| contract version mismatch, changed bytes, revoked approver (`STALE`), missing log, malformed contract | 05 |
| audit-history integrity: edited ledger, deleted approval, edited rights decision, edited label (all fail closed; nothing appends) | 06 |
| missing rights or consent; neither stands in for the other | 07 |
| rights decisions recorded, never made; edits to the declaration make them `STALE` | 08 |
| content-hash duplicates: a licence-blocked hash beats any label, filename or review | 09 |
| the two real duplicate uploads keep their findings | 10 |
| pass separation; unauthorised label submission (including a model as "reviewer") | 11 |
| adjudication preserves both originals; export in the guide's schema | 12 |
| the readiness steps; the manifest refuses until every video is ready | 13 |
| unapproved, incomplete, inconsistent or stale manifests | 14 |
| partition leakage; prior final-test use | 15 |
| the approved policy enforced clause by clause; an unapproved edit activates nothing | 16 |
| training refused before any data is loaded, with no weights; provenance includes the criteria and the freeze | 17 |
| the requirements policy is proposed and not in force | 18 |
| no real record exists; every recorded act refuses without `--confirm` | 19 |
| protected state unchanged; the live training config not repointed | 20 |
| **new:** review terms mapped onto the three states, `mapped_from` kept, contradictions refused, no new state | 21 |
| **new:** blind passes (no model output, other pass hidden) and no single pass final, in the store, the dataset and the legacy export | 22 |
| **new:** one class-to-ID mapping in the contract, guide and code; taxonomy, label specification and checkpoint unchanged | 23 |
| **new:** agreement calculated exactly as the policy records it; an unimplemented method FAILs | 24 |
| **new:** freeze before held-out labelling: refusals, store guard, early labels caught, edits make it `STALE`, revocation does not reopen it | 25 |
| **new:** rights decisions survive revocation (visibly); invalidation process; licence blocks never lapse through routine review | 26 |
| **new:** `PROJECT_OWNER` reserved (registration and look-alikes refused); escalation attempts, including forged ledger grants and mutual grants | 27 |
| **new:** anchors: a consistent rewrite, truncation, deletion and journal tampering are all caught; the real anchor folder untouched; no path leaks | 28 |

**Mutation check:** seven of the new safeguards were disabled in memory, one at a time:

- blinding;
- the term mapping;
- grant validation;
- the reserved name;
- licence-block persistence;
- freeze timestamps;
- rewrite detection.

Each time, the matching test failed.

**`tests/test_stroke_readiness_gates.py`: 15 / 15.** Its evaluation-runner test (14) now proves that the old single-file `approved_by` approvals count for nothing.

**For the full regression,** see `STROKE_CLASSIFICATION_INTEGRATION_AND_ROLLBACK.md` §11.

## 9. Owner policy decisions implemented (2026-10-12)

| # | decision | implemented as | still needs a person |
|---|---|---|---|
| 1 | keep the three review states; map UNKNOWN, AMBIGUOUS, UNLABELABLE | `annotation_contract.map_review_term` at input (plus the guide's `REVIEW_REQUIRED`); `mapped_from` stored; no new canonical state | nothing |
| 2 | two blind independent passes; no AI suggestions; a single pass never final | every record must attest `blinding`; the store resolves only agreed or adjudicated events; `dataset.check_sample` refuses single-pass rows; the legacy app's export refuses every single-pass label | the contract approval; annotators |
| 3 | one canonical class-to-ID mapping | ids 0–8 from the protected taxonomy, checked in the contract validator; the guide's table now shows the ids, with app keys as a separate column; nothing renumbered | nothing |
| 4 | minimums prepared for approval; agreement calculation recorded; freeze before held-out labelling | policy `d77fc42b…` (agreement method, unit, match rule, uncertain-label handling, formula); acceptance criteria `fcc01c52…`; the freeze approval record, enforced by the store guard, the manifest builder, the training gate and the evaluation runner | approve the minimums; set the two open criteria; record the freeze |
| 5 | rights decisions auditable after revocation; invalidation process; licence blocks never routine | §4 | rights reviewers and decisions |
| 6 | `PROJECT_OWNER` reserved | §2, §3 | nothing |
| 7 | latest audit hash anchored outside the working copy; limits; verification | §7 | optionally, an independent anchor location |

## 10. Production readiness round (2026-10-12): authorisation audit

**Nothing real was created.** No person, permission, approval, freeze, rights decision or label. Every check below uses synthetic identities in temporary folders.

| control | evidence |
|---|---|
| only registered, authorised people perform their role's actions | `tests/test_stroke_production_readiness.py` test 07: a role-action matrix (contract approval, rights decision, pass 1, pass 2, adjudication) × 11 actors (annotators, adjudicator, rights reviewer, two approving authorities, an inactive and an incomplete identity, an unregistered id, `PROJECT_OWNER`). Exactly the permitted 7 of 55 succeed |
| forged ledger grants rejected when the rules are re-checked | governance test 27; mutation "forged ledger grants honoured" is killed |
| `PROJECT_OWNER` reserved in every spelling | governance test 27; mutation "PROJECT_OWNER not reserved" is killed |
| revoked reviewers: no future decisions, past decisions auditable | governance tests 04 and 26; mutation "revocations ignored" is killed |
| rights invalidation needs a reason and new evidence; history kept | governance test 26 |
| a licence block cannot be cleared by a routine reviewer; only the owner, with a licence reference | governance test 26; mutation "licence blocks lapse" is killed |
| plain JSON with `approved_by` is never an approval: contract, requirements, freeze, dataset, rights log, evaluation authorisation | production-readiness test 05 and readiness test 14; mutation "plain approved_by entries accepted" is killed |
| a document saying `status: APPROVED` with a name is not approved | production-readiness test 05 (the criteria read `VALID`, not `FROZEN`; the policy stays `NOT_APPROVED`) |
| two blind passes, or adjudication, before training eligibility | governance test 22; mutations "single pass treated as final" and "single-pass rows eligible" are killed |
| uncertain labels stay in agreement | governance test 24; mutation "uncertain labels collapsed" is killed |
| contradictory terms and class lists rejected, never guessed | governance test 21; production-readiness test 09 |
| anchors detect rewriting, truncation and deletion | governance test 28; mutation "anchor blind to rewrites" is killed |

**Mutation check:** `scripts/stroke_governance_mutation_check.py --write` → `outputs/stroke_classification/mutation_check.json`.

- **15 mutants, 15 killed, 0 survived.** Each is an in-memory monkeypatch, undone in `finally`.
- **The manifest-guard mutant ran against a temporary stand-in** for `data/production/manifest/`.
- **No file or real record was edited.** The production manifest's sha256 was identical before and after.

**New read-only commands:**

- `criteria-check`: the acceptance criteria's state (PROPOSED / VALID / FROZEN), every problem, and the owner decisions still missing.
- `status` now reports four separate `policy_states`:
  - the requirements document and its approval record;
  - the acceptance-criteria state;
  - the freeze record;
  - the note that counts come only from an approved manifest.

**New owner act:** `set-acceptance-values --recall-floor F --abstention-ceiling C --criteria-version V --authorised-by PROJECT_OWNER --reference REF --confirm`.

- It records the owner's two acceptance values.
- It refuses any other `authorised_by`, including look-alike spellings, a missing reference, values that do not validate, and criteria already frozen.
- **Recording is not approval:** `freeze-heldout` approves.

**Audit-artefact integrity at the end of this round:**

- **Rollback directories:** both `rollback/owner_policy_20261012/` and the new `rollback/production_readiness_20261012/` are present.
- **The earlier directory was not modified.**
- **Audit anchors:** `verify-anchors` reports `OK`; all eight logs are `ABSENT`, and the anchor journal is empty.
