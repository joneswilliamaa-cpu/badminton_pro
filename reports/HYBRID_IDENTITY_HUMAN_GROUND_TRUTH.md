# Hybrid identity: independent human ground truth

**Status: BLOCKED on people.**

- **The system:** the blind two-reviewer + adjudication system exists and its tests pass.
- **The people:** none are registered. The registry holds one reviewer, who has no identity scope. Therefore:
  - 0 sessions exist;
  - 0 labels exist;
  - 0 frozen ground truth exists.
- **Every identity number so far** in this project is measured against model-made labels.

The evidence classes are as in `HYBRID_IDENTITY_REAL_USER_TRIAL.md`: [MEASURED] / [HUMAN-VALIDATED] / [INFERRED] / [BLOCKED].

## 1. State of the identity ground-truth system [MEASURED]

**Tests.** `python scripts/identity_gt_tests.py` (2026-10-09, log `outputs/hybrid_identity_trial/identity_gt_tests.log`, results `artifacts/identity_ground_truth/test_results.json`):

- `test_identity_gt`: 42 passed;
- `security`: 17 passed;
- `ui`: 8 passed;
- `regression`: 6 passed;
- the 15 existing annotation modules compared with their recorded baseline show **0 new failures**.

The one failing test, `test_domain_review_ground_truth::test_the_status_artefact_reports_every_required_figure`, is in the baseline: it is pre-existing and unrelated.

**Readiness.** `python scripts/identity_gt.py readiness` gives **GROUND_TRUTH_NOT_READY**.

- **Passing (G01, G03–G06, G16–G19):** audit, server-side reviewer isolation, the primary UI hiding model predictions, immutable A/B submissions, no last-write-wins, security tests, export isolation, cache isolation, and no regression.
- **Failing:** G02 (no independent A/B assignments), G07–G15 (nothing reviewed, adjudicated or frozen) and G20 (no frozen final split).

**Registry.** `config/reviewer_registry.json` has `reviewer_registry_state: EMPTY` for identity work. Its one entry is:

- `joneswilliam1011@gmail.com`, ACTIVE;
- scopes `serve_subtype_annotation` and `external_validation_annotation`;
- none of `player_identity_annotation`, `player_identity_adjudication` or `player_identity_gt_admin`.

No reviewer was invented and no scope was added in this work.

## 2. What the existing "ground truth" files are [MEASURED]

| file (`outputs/player_identity_benchmark/ground_truth/`) | `annotator` field |
|---|---|
| `reviews/upload_85833c4c32.v1_1.json` | claude-opus-5-5 … "NOT a human review" |
| `video5_s0.json`, `upload_acde4ff912.json`, `upload_0e46ae10d1.json` | claude-opus-5-5 … "NOT a human reviewer from config/reviewer_registry.json" |
| `heldout_compilation_560.json`, `heldout_ashith_1000.json` | claude-opus-5-5 (model) |

These are **model-made labels**. The readiness gates report them as such, and they never satisfy R11–R13.

## 3. Protocol, fixed before any annotation

1. **Unit.**
   - The unit is one tracker segment from the frozen GT manifest. A segment is a tracker track split at gaps of more than 60 frames, built from tracker output only (`src/identity_gt/manifest.py`).
   - A reviewer answers a segment with identity segments that exactly partition its frame range. A person change inside a tracker segment is a boundary; the tracker output is never rewritten.
2. **Vocabulary.** PLAYER_1…PLAYER_n (n from the manifest's per-clip basis), UNKNOWN, OFF_COURT and TRANSITION. No free text decides a label.
3. **Blindness.**
   - Primary reviewers never see model predictions, hybrid decisions, trial answers or the other reviewer's work. This is enforced server-side (G03, G04) and by the security tests.
   - Each reviewer sees only their own assignment.
4. **Independence.**
   - PRIMARY_A and PRIMARY_B are two different registered people, each with `player_identity_annotation`.
   - The ADJUDICATOR is a third person with `player_identity_adjudication`.
   - No one holds two roles for the same session. No GT reviewer is a trial participant for the same clips.
5. **Disagreements.**
   - These are computed by the system: UNKNOWN_VS_PLAYER, OFF_COURT_VS_PLAYER, TRANSITION_BOUNDARY_DISAGREEMENT, and label mismatch.
   - Each is resolved by the adjudicator, with a written basis.
   - **A disagreement is never replaced by a model label.** An unresolvable case stays UNKNOWN.
6. **Quality checks before freezing:**
   - both reviews are locked;
   - agreement is reported per session (`scripts/identity_gt.py agreement`);
   - every disagreement is adjudicated (G10);
   - the final records are deterministically ordered (G12) and hashed (G13);
   - a repeated freeze reproduces the hash (G14).
7. **Freeze.**
   - The ground truth is frozen per session, with a version and a sha256.
   - A frozen session is never edited. A correction is a new version.

## 4. Ground truth for the trial items (ready, unused) [MEASURED]

**A task list for the trial clips.** `scripts/hybrid_trial_gt_manifest.py` builds a GT manifest version `identity-gt-trial-1` for the trial clips from tracker output only.

- **Dry run:** `outputs/hybrid_identity_trial/gt_manifest_dry_run.json`.
- **Segments to label:** **154** in total:
  - heldout_compilation_560: 85;
  - heldout_ashith_1000: 29;
  - upload_85833c4c32: 26;
  - upload_0e46ae10d1: 10;
  - upload_acde4ff912: 4.
- **video5_s0 (item i18):** not covered, because it has no frame records in the manifest's format.

Freezing the list (`--freeze`) is an admin step, because it shows the footage to reviewers.

**Joining items to ground truth.** `trial_item_provenance.json` (internal, verified byte-identical with the frozen pictures) names the tracker segment and box behind every trial picture. `scripts/hybrid_trial_item_truth.py` reads only FROZEN, hash-verified GT and derives each item's truth:

- **Continuity:** the same PLAYER_n in every picture gives "same throughout"; two or more different PLAYER_n give "not the same".
- **Crossing:** NO_SWAP or SWAPPED come from the four before/after labels.
- **Anything else is UNDETERMINED:** UNKNOWN, OFF_COURT, TRANSITION or a missing record. It is excluded from accuracy and never guessed.
- **Matching:** the video is matched by sha256 and the track by its id.

Test 72 pins these rules. It also pins the analysis refusing truth that has no adjudication source or that comes from model-made labels.

## 5. Authorization [MEASURED]

- Role-to-scope enforcement (`ROLE_SCOPE` in `src/identity_gt/schema.py`) and token handling are covered by `test_identity_gt_security.py` (17 passed).
- Admin and reviewer commands take tokens from `IDENTITY_GT_TOKEN` or `--token-file`, never from a command-line argument.
- Only `player_identity_gt_admin` may initialise sessions, assign roles, freeze and export.

## 6. Exact administrative actions [BLOCKED until done by the owner]

1. **Register the people.** In `config/reviewer_registry.json`, add one entry per person, with the same fields as the existing entry: `reviewer_id`, `display_name`, `role`, `status: ACTIVE`, `registered_at`, `scope`, `identity_source`.
   - Annotator A: `scope: ["player_identity_annotation"]`.
   - Annotator B: a different person, `scope: ["player_identity_annotation"]`.
   - Adjudicator: a third person, `scope: ["player_identity_adjudication"]`.
   - Admin: `scope: ["player_identity_gt_admin"]`. This may be the owner, but not one of the three above for the same sessions.

   Each scope change is recorded with `authorised_by`, as the existing entry's `scope_changes` shows.
2. **Confirm footage use** for the clips to be labelled (the same rights and participant-consent decision as the trial).
3. **Run the system:**
   - `python scripts/identity_gt.py issue-admin-token --reviewer-id <admin> --operator <name>`;
   - `python scripts/hybrid_trial_gt_manifest.py --freeze`, for the trial clips;
   - for each video, `python scripts/identity_gt.py init-session --benchmark-version identity-gt-trial-1 --video-id <clip>`, then `assign --session <id> --role PRIMARY_A|PRIMARY_B|ADJUDICATOR --reviewer-id <id>`.

   Tokens are printed once and handed to each person. Reviewers label in the identity GT app (port 8534).
4. **Adjudicate and freeze:**
   - `agreement`, then `start-adjudication`;
   - the adjudicator resolves the disagreements;
   - `freeze --session <id> --gt-version <v>`, then `verify`.
5. **Derive item truth:** `python scripts/hybrid_trial_item_truth.py --gt <frozen dir> --hash <hash> …`.
6. **A final test** needs the same process on new, source-independent footage (`HYBRID_IDENTITY_FINAL_SPLIT_AUDIT.md`).

**Gate effect:** R11, R12 and R13 stay BLOCKED until steps 1–4 are done by the people named. Nothing in this work can substitute for them.

## 7. Prepared on 2026-10-09 (second round) [MEASURED]

**Role separation: a gap found and closed.**

- **The gap.** The service already refused one person holding two of A, B and adjudicator in a session. It did not stop someone with the admin scope from being assigned as annotator or adjudicator. Nor did it stop a reviewer of an unfinished session from receiving an admin token. An admin sees every session's progress and, as host operator, can read the store, so either would break blindness.
- **The fix.** `src/identity_gt/service.py` now refuses both (`assign`, `issue_admin_token`). This only adds refusals: a valid team is unaffected.
- **Pinned by:** `test_identity_gt.py::test_43` (GT module 43/43).

**Team readiness, read-only.** `python scripts/hybrid_gt_team.py check` reports `team_formable: false`. It is missing:

- 2 annotators;
- 1 adjudicator;
- 1 admin.

The registry was not touched. `template` writes `outputs/hybrid_identity_trial/reviewer_registry_entries.TEMPLATE.json` for the owner; its status values are placeholders, so an unedited copy authorises nobody.

**Workflow rehearsal.** `python scripts/hybrid_gt_team.py rehearse` gave **28/28 PASS** (`gt_workflow_rehearsal.json`).

- **Setting:** a temporary store and registry with TEST principals and synthetic videos. The sandbox was deleted, and no label in it is ground truth.
- **Role separation:** the same person as A and B; a second A; an annotator as adjudicator; an admin-scope holder as annotator or adjudicator. All refused.
- **Authorization:**
  - unregistered, inactive, unrelated-scope and wrong-scope reviewers are refused;
  - an annotator cannot create, assign, read agreement, freeze or export;
  - the adjudicator cannot submit primary labels;
  - a revoked token is refused.
- **Blindness:** no model output reaches an annotator; B cannot see A's answers.
- **Permissions:** no adjudication before both reviews lock; a locked review is immutable.
- **Workflow:** agreement → adjudication → freeze → verify (hash reproduced) → repeated freeze verifies → export.

**The queue, staged and validated.** `python scripts/hybrid_trial_gt_manifest.py stage` pinned `identity-gt-trial-1`:

- 154 segments, sha256 `f2f71821…`;
- `outputs/hybrid_identity_trial/gt_queue/`, with `queue.csv`.

`validate` ran the pinned queue in a sandbox: 5 of 5 videos open with matching hashes, 154 of 154 segments are listed, 154 of 154 first frames decode, and no label was submitted. Every person picture of 18 of the 19 trial items lies inside a queued segment of the same track; i18 does not. The queue was **not** frozen into the real store, because that is the admin step O4.

**The reviewer instructions:** `HYBRID_IDENTITY_GT_REVIEW_PROTOCOL.md`.
