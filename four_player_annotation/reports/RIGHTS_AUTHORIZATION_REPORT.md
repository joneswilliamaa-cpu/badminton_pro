# Rights authorization workflow (four-player annotation app)

**Version:** 1 (2026-10-21). **Scope:** a valid, auditable path for a legitimately authorized real video to pass the existing rights gate, and a clear account of why each video is refused today.

**Outcome: no real video is authorized, and none could be.** None of the records that would authorize one exist:
- no rights declaration;
- no consent declaration;
- no rights-review decision;
- no permission ledger, so nobody holds any permission;
- no contract approval;
- no owner candidate list.

Every real video stays refused, for exactly the reasons it was refused before (§5). The rights gate was not weakened, bypassed or replaced. It was repaired in one place, where it failed open on withdrawn consent, and the app adds one stricter check on top of it.

- No rights, consent, permission, approval or audit record was created or changed.
- No taxonomy was approved, nothing was trained or loaded, and no flag was changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

## 1. Where each blocker comes from

Every blocker comes from `src/stroke_temporal/data_readiness.validate_candidate`, which the app calls through `four_player_annotation/rights.py`. Each fires because the record it reads does not exist.

| blocker in the UI | gate check | record it reads | why it fires today | who must supply it |
|---|---|---|---|---|
| `NO_RIGHTS_REVIEW_DECISION` | `rights_review` | `config/footage_rights_review_ledger.jsonl` (`footage_rights_review/2`, hash-chained) | the file does not exist; no `DATASET_RIGHTS_REVIEW` holder exists either, because `config/stroke_permission_ledger.jsonl` does not exist | a person granted `DATASET_RIGHTS_REVIEW` by `PROJECT_OWNER` |
| `NO_RIGHTS_DECLARATION` | `rights_declaration` | `config/footage_rights_declaration.json` | `declarations` is empty (state `EMPTY`) | the person who obtained the footage (rights holder or authorised agent) |
| `NO_SESSION_ID_FOR_CONSENT` (consent and collection context) | `player_consent`, `collection_context` | session id from the owner candidate list, then `config/first_party_recording_consent.json` | no owner candidate list exists (`four_player_annotation/config/owner_candidates.json` is absent), so no session is linked; the consent file's `declarations` is also empty | the recording-session holder of the signed consent documents writes the consent entry; `PROJECT_OWNER` links the video to the session |
| `STORAGE_NEEDS_A_VALID_RIGHTS_DECLARATION` | `storage_permitted` | the rights declaration | follows from `NO_RIGHTS_DECLARATION` | as for the declaration; the rights decision must also name `storage` (§3) |
| `NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR` | `reviewer_authorization` | reviewers in the owner candidate list, then the permission ledger | no owner list; no ledger. `config/reviewer_registry.json` holds one ACTIVE person with role `BADMINTON_DOMAIN_REVIEWER` and no ledger permission | `PROJECT_OWNER` registers people, grants `STROKE_ANNOTATE_PASS_1` / `_PASS_2` / `STROKE_ADJUDICATE`, and assigns them |
| `ANNOTATION_CONTRACT_NOT_APPROVED` | `annotation_contract` | `config/stroke_annotation_contract.approvals.jsonl`, bound to the contract's bytes | the file does not exist; there is no `APPROVING_AUTHORITY` holding `STROKE_CONTRACT_APPROVE` | an approving authority granted `STROKE_CONTRACT_APPROVE` by `PROJECT_OWNER` |
| `NEAR_DUPLICATE_CHECK_NOT_RECORDED` (also shown) | `near_duplicate` | the owner candidate list | no owner list | `PROJECT_OWNER` |
| `DOCUMENTARY_FINDING:LICENSE_BLOCKED` (1 video) / `:NEEDS_HUMAN_RIGHTS_REVIEW` (1 video) | `documentary_finding` | `config/stroke_video_rights_registry.json` | a documentary finding exists for those bytes | `LICENSE_BLOCKED`: nothing but `PROJECT_OWNER` citing a new licence; `NEEDS_HUMAN_RIGHTS_REVIEW`: a `RIGHTS_CLEARED` decision |

**How records are bound to the bytes:**

| record | keyed by | bound to the exact bytes? |
|---|---|---|
| rights declaration | `video_sha256` | yes |
| rights decision | `content_sha256` and the declaration's own sha256 | yes. Editing the declaration makes the decision `STALE` |
| consent declaration | `session_id` only | **only through the owner candidate list** (§8) |
| contract approval | the contract's version and sha256 | the contract's bytes, not the video's |
| permissions | reviewer id, with effective dates | not per video |
| owner candidate list | `content_sha256` | yes, but the file is not chained or approved (§8) |

The fingerprint is `sha256_of_file_bytes/1`. A re-encode, a trim or one changed byte is different footage.

## 2. What changed, and why

| file | change | why |
|---|---|---|
| `src/stroke_temporal/data_readiness.py` (shared gate) | **repair:** a participant whose consent reference is `WITHDRAWN` (or carries `withdrawn_at`, `withdrawn: true` or `consent_status: WITHDRAWN`), or a withdrawn session, now FAILs `player_consent` with `CONSENT_WITHDRAWN` | the consent record's own withdrawal mechanism ("set that participant's consent reference to WITHDRAWN with a date") was read as a signed-document reference, so **a withdrawn session passed the gate**. The repair makes the gate stricter, never looser |
| `tests/test_stroke_readiness_gates.py` | test 16 (withdrawal, five forms, session-level, and a reference that merely mentions the word) | the shared module's own suite covers the repair |
| `four_player_annotation/rights.py` | intended uses `storage` + `annotation` (training: + `training`); the added `rights_reviewer_independence` check; `fingerprint(fresh=True)`; the evidence the checklist shows (declaration sha256, current decision and its reviewer, contract approval, each assigned person's permissions) | holding the bytes is a use the reviewer must name; separation of duties; an explicit check must re-read the bytes |
| `four_player_annotation/video.py` | opening a video re-reads its bytes before the first frame is decoded | the cached hash missed bytes changed in place with size and modification time restored |
| `four_player_annotation/authorization.py` (new) | the read-only checklist: states, plain explanations, roles, records, and the existing procedure for each open item, with this video's sha256 filled in | the single blocked table did not say what was missing or who must supply it |
| `four_player_annotation/app.py` | the source-and-fingerprint panel and the checklist replace the blocked table; pressing **Check rights** re-reads the bytes; the evaluation time and intended uses are shown; for a cleared video the checklist is behind a switch | |
| `four_player_annotation/tests/test_four_player_annotation.py` | tests 37–41 | |
| `four_player_annotation/tests/mutation_check.py` | 14 new mutants (140 in all) | |
| `four_player_annotation/README.md` | §3 authorization path, §4.2, tests, limitations | |

**Unchanged:**
- `governance.py`, `rights_review.py`, `annotation_contract.py`, `scripts/stroke_annotation_governance.py`;
- every record file, the demo gate, the schema, the export and the taxonomy.

## 3. The approval workflow and the roles it needs

The workflow already existed in the project, except for the withdrawal repair. It is the project's governance code plus records written by named people. What was missing was visibility: the app now shows, per video, each requirement's state, what is missing, who must supply it, and the exact procedure.

| requirement | authorized role | how it is recorded (existing procedure) |
|---|---|---|
| source and licence | the person who obtained the footage | an entry in `config/footage_rights_declaration.json` keyed by the video's sha256: rights basis (accepted values only), evidence reference, permitted uses, consent evidence. **A claim** until reviewed |
| rights review | a `DATASET_RIGHTS_REVIEW` holder (granted only by `PROJECT_OWNER`), not assigned to annotate the video | `python scripts/stroke_annotation_governance.py rights-decision --sha256 <sha> --decision RIGHTS_CLEARED --reviewer <id> --evidence <ref> --uses storage,annotation --declaration-sha256 <decl sha> --confirm`. It records the reviewer, time, evidence reference, uses, bytes and declaration in an append-only, hash-chained, externally anchored log |
| consent and collection context | the holder of the signed consent documents | one entry per session in `config/first_party_recording_consent.json`. Withdrawal is recorded by setting the participant's reference to `WITHDRAWN` and a date |
| link video to session, assign people, near-duplicate check, contract version | `PROJECT_OWNER` | `four_player_annotation/config/owner_candidates.json` (format in README §3) |
| people and permissions | `PROJECT_OWNER` (identity in `config/reviewer_registry.json`) | `... grant --reviewer <id> --permission STROKE_ANNOTATE_PASS_1 / STROKE_ANNOTATE_PASS_2 / STROKE_ADJUDICATE --authorised-by PROJECT_OWNER --reference <ref> --confirm` |
| annotation contract | an `APPROVING_AUTHORITY` holding `STROKE_CONTRACT_APPROVE`, holding no labelling permission | `... approve-contract --approver <id> --reference <ref> --confirm` |
| reconsideration or withdrawal of a decision | a `DATASET_RIGHTS_REVIEW` holder, or `PROJECT_OWNER` (only the owner for `LICENSE_BLOCKED`) | `... invalidate-rights-decision --entry <entry sha256> --actor <id> --reason <r> --evidence <ref> --confirm` |

**Separation of duties:**
- **Existing:** approvers hold no labelling permission; there is no self-grant; owner-only permissions are granted only by `PROJECT_OWNER`.
- **Added:** whoever cleared a video's rights may not be assigned to annotate or adjudicate that video (`RIGHTS_REVIEWER_IS_ASSIGNED_TO_THIS_VIDEO`, FAIL).

**Gate re-evaluation and revocation.** The gate runs on every page update and before every annotation action, so a withdrawal, expiry, revocation, invalidation or edit takes effect at once:
- a stale declaration makes the decision `STALE`;
- an expired grant blocks with state `EXPIRED`;
- a revoked contract approver makes the approval `STALE`;
- withdrawn consent gives `CONSENT_WITHDRAWN`.

Pressing **Check rights** re-reads the file's bytes, and opening a video always does.

**What the app does not do, and why.** It records no approval of any kind.
- **It has no authenticated identity.** A typed id is a claim, so an in-app approval form would let an annotator approve rights by typing a reviewer's id. The brief forbids exactly that.
- **The project's designated path is the governance CLI,** run with `--confirm` on the project host by the person named. Its own documentation says the coding agent never runs it.
- **Declarations and consent entries are written by the people who hold the evidence.** The records themselves say so.

The checklist therefore links to those procedures and never submits anything. A state of APPROVED appears only where the gate itself passed the check.

**Checklist states** (only where the records support them):
- `MISSING`: no record;
- `PENDING_REVIEW`: an unreviewed declaration, a stale or invalidated decision, consent not `COMPLETE`, a contract approval for other bytes or by a revoked approver;
- `APPROVED`;
- `REJECTED`: a REJECTED or LICENSE_BLOCKED decision, a forbidden use, withdrawn consent, a refused basis, the rights reviewer assigned to the video;
- `EXPIRED`: a permission past its `effective_until`, the only expiry any record carries;
- `BLOCKED`: everything else.

## 4. Tests and checks

| check | result |
|---|---|
| app suite, `python -X utf8 four_player_annotation/tests/test_four_player_annotation.py` | **41 passed, 0 failed** (36 before; tests 37-41 added) |
| app suite, pytest | **41 passed** |
| app mutation check, `four_player_annotation/tests/mutation_check.py` | **140 of 140 mutants detected**; the unmodified copy passed 41 of 41; nothing left behind. The 14 new mutants cover: storage as a use, reviewer independence, the added check blocking, fresh re-reads (rights, video, check button), the refusal checklist, approved-only-when-passed, unreviewed declaration, storage without review, expiry, withdrawal, stale contract approval, and the sha256 in the procedure |
| shared-gate mutants, in memory (the source on disk is never changed) | **3 of 3 detected** (withdrawal check removed, participant withdrawal ignored, `WITHDRAWN` prefix ignored), each by both the project's test 16 and the app's test 38 |
| project readiness suite, `tests/test_stroke_readiness_gates.py` | **16 passed** (test 16 added) |
| outside the regression list, `tests/test_footage_rights_gate.py` and `tests/test_video_acquisition.py` | 9 passed, 14 passed |
| **full regression**, `rights12_RUN_20261021T202041` (`scripts/contact_stroke_tests.py run`, 20:20-21:45) | **VALID_PASS**: 66 of 66 modules, **3,061 passed / 4 failed, 0 new failures**. The 4 failures are the same pre-existing ones as `annotation11_RUN_20261015T222720`: bfmd_contact_recall test_24, rally_segmentation test_48, stroke_inference online checkpoint, stroke_model_training test_11. Release gate on the record: PASS, `INTEGRATED_DISABLED`. The known-invalid control is still rejected (INVALID_INCOMPLETE). Recorded in `outputs/contact_stroke/regression_history/` as the current run |
| live check (own instance on 127.0.0.1:8545, redirected config and demo folder) | a real project video (`vid_a7fda09d8f8d`) refused with the source panel and checklist, 0 images, the check button as the only control, three governance commands with that sha256, no exception. The demo passes for storage and annotation with the practice banner and an all-APPROVED checklist. No real store created; server stopped |

## 5. Rights-gate results before and after, for the same fingerprints

Each row is the real gate on the same bytes, for annotation, from the records on disk, read before the first edit and again after the last. The refs are the first 12 hex digits of each sha256.

| video | known from | before | after | reasons |
|---|---|---|---|---|
| vid_09675ecf8436 | no project record | BLOCKED | BLOCKED | identical |
| vid_3df0dca45e08 | uploads folder | BLOCKED | BLOCKED | identical |
| vid_6cf5c762e49f | uploads folder | BLOCKED | BLOCKED | identical |
| vid_77ada341aa64 | no project record | BLOCKED | BLOCKED | identical |
| vid_8a92b8d4b568 | no project record | BLOCKED | BLOCKED | identical |
| vid_a7fda09d8f8d | no project record | BLOCKED | BLOCKED | identical |
| vid_c3b748e38dc3 | rights registry | **FAIL** (`DOCUMENTARY_FINDING:LICENSE_BLOCKED`) | FAIL | identical |
| vid_da70380a4e18 (the synthetic demo, through the real gate) | no project record | BLOCKED | BLOCKED | identical |
| vid_ea675ebaca6c | uploads folder | BLOCKED | BLOCKED | identical |
| vid_f274affa4d4f | rights registry | BLOCKED (also `DOCUMENTARY_FINDING:NEEDS_HUMAN_RIGHTS_REVIEW`) | BLOCKED | identical |

**Shared reasons.** Every video shows the same seven reasons, before and after: `ANNOTATION_CONTRACT_NOT_APPROVED`, `NEAR_DUPLICATE_CHECK_NOT_RECORDED`, `NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR`, `NO_RIGHTS_DECLARATION`, `NO_RIGHTS_REVIEW_DECISION`, `NO_SESSION_ID_FOR_CONSENT` and `STORAGE_NEEDS_A_VALID_RIGHTS_DECLARATION`. The two registry videos also carry their documentary finding.

**The only differences:**
- the intended uses are now `storage, annotation` (before: `annotation`);
- the added `rights_reviewer_independence` check reads `NOT_APPLICABLE` (`NO_CURRENT_RIGHTS_DECISION`).

**Unchanged:**
- 0 of 10 videos pass for training;
- the demo still passes only under its own practice gate, now for `storage, annotation`.

## 6. Protected files and flags

| check | result |
|---|---|
| record hashes (27: rights, consent, permission and approval logs, taxonomies, checkpoints, flag configs, owner documents) | **none changed** |
| records that would authorize a video | still absent: `config/stroke_permission_ledger.jsonl`, `config/footage_rights_review_ledger.jsonl`, `config/stroke_annotation_contract.approvals.jsonl`, `four_player_annotation/config/owner_candidates.json`; the declaration and consent files still hold 0 entries (hashes unchanged) |
| protected files (`compare rights_workflow_before rights_workflow_after`) | **59 compared, 0 changed**; live fingerprint identical; HEAD unchanged (`bb4363a`) |
| baseline (`before_` vs `after_rights_workflow_20261021`) | 12 of 13 sections identical; `regression` differs only because the current record moved to `rights12_RUN_20261021T202041` (same 4 pre-existing failures) |
| flags | `LEGACY_ALL_OFF`, 0 rollout flags on, stroke classification `enabled: false` |
| release / training | `INTEGRATED_DISABLED`; `TRAINING_BLOCKED`, `training_started: false` (readiness `--check` exit 3) |
| audit anchors | OK; the anchor folder in `%LOCALAPPDATA%` is still absent |
| practice demo world | unchanged by the checks |
| git status (all files) | new: `four_player_annotation/authorization.py`; this report and the rollback snapshot were written after the check. The other edited files were already untracked |
| app stores | no real store exists (`four_player_annotation/data/` holds only `.gitignore`) |

## 7. Backups and rollback

Byte-exact backups of the eight edited files are in `outputs/stroke_classification/rollback/rights_workflow_20261021/before/`, with every hash recorded in `SNAPSHOT.json` there. A ninth backup, `tests/test_footage_rights_gate.py`, was taken before editing began; that file was not changed.

**To roll back:**
1. Copy each backup over its file.
2. Delete `four_player_annotation/authorization.py` and this report.

No record file, store format or flag was changed, so nothing else needs undoing. Rolling back `data_readiness.py` reopens the withdrawal gap. Do it only together with the rest.

## 8. Remaining human decisions and missing evidence

**For any real video to be authorized for annotation, the project owner must provide:**
1. **A rights declaration** for the video's exact sha256, written by the person who obtained the footage, with an accepted rights basis and a reference to the documentary evidence.
2. **A consent declaration** for the recording session, written by the holder of the signed documents: every participant with their own consent reference, `temporal_annotation: true`, `declaration_status: COMPLETE`, recording owner, location and date.
3. **People:**
   - identities in `config/reviewer_registry.json`;
   - a permission ledger with `DATASET_RIGHTS_REVIEW` for a rights reviewer;
   - `STROKE_ANNOTATE_PASS_1` and `_PASS_2` for two annotators;
   - `STROKE_ADJUDICATE` for a third person;
   - `STROKE_CONTRACT_APPROVE` for an approving authority. All are granted by `PROJECT_OWNER`, and the rights reviewer must be none of the assigned people.
4. **A contract approval** of the current annotation contract.
5. **A rights decision** `RIGHTS_CLEARED` naming `storage,annotation` and the declaration's sha256.
6. **An owner candidate list entry:** session id, the three assigned people, a near-duplicate check and the contract version.

**Owner decisions this round surfaced (not implemented):**
- **Authenticated identity.** Neither the app nor the governance CLI authenticates its actor; the CLI's authority rests on access to the project host. The project already has a sealed, token-based model in `src/identity_gt/auth.py` that could be extended to governance acts.
- **Storage location and retention.** No record holds them; the rights declaration has no such fields, so the app cannot confirm them.
- **Consent-to-video link.** A consent declaration names a session, not bytes; the link rests on the owner candidate list.
- **The owner candidate list is unsigned.** It is a plain file that assigns people and links sessions, with no hash chain or approval.
- **A four-player annotation contract.** The gate checks the project's nine-class (singles) contract; no doubles contract exists.
- **The 2 videos with documentary findings.** One is `LICENSE_BLOCKED`, which only `PROJECT_OWNER` can lift with a new licence. One is `NEEDS_HUMAN_RIGHTS_REVIEW`.
- **The taxonomy** `four_player_doubles_draft` (draft-1) stays a draft until its owner approves it.
