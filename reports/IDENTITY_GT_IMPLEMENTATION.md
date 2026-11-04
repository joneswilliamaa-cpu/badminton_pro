# Identity ground truth: implementation

A two-reviewer, blind, server-side isolated human ground-truth system for persistent player
identity. It is validation infrastructure. It labels nothing, it reads no model's identity output,
and production stays `player_identity.mode: legacy`.

The audit that preceded it is `IDENTITY_GT_AUDIT.md`. Its security evidence is in
`IDENTITY_GT_SECURITY.md`, and its status is in `IDENTITY_GT_READINESS.md`
(**GROUND_TRUTH_NOT_READY**).

## 1. Components

| path | role |
|---|---|
| `src/identity_gt/schema.py` | vocabulary, entities, state machines, identity-segment validation, canonical JSON |
| `src/identity_gt/store.py` | SQLite store, append-only by trigger; database-level guards; hash chains; the only multi-reviewer query |
| `src/identity_gt/auth.py` | bearer tokens (sha256 stored only), sealed principals, registry checks, claim checks |
| `src/identity_gt/manifest.py` | benchmark manifest from tracker output only; representative frames; freeze / verify |
| `src/identity_gt/cuts.py` | camera cuts from pixels (re-implemented; imports no identity module) |
| `src/identity_gt/frames.py` | frame decode, image sha256, one-box rendering |
| `src/identity_gt/agreement.py` | name mapping, frame and segment metrics, kappa validity, disagreement taxonomy |
| `src/identity_gt/freeze.py` | final ground truth: build, renumber, order, canonical JSON, SHA256, write once, verify |
| `src/identity_gt/split.py` | DEVELOPMENT / FINAL_EVALUATION split with exposure and leakage rules |
| `src/identity_gt/service.py` | **the one place every rule is enforced** |
| `src/identity_gt/api.py` | WSGI JSON API (stdlib), loopback only |
| `src/identity_gt/readiness.py` | the 20 readiness gates; the static audit checks |
| `src/identity_gt/reports.py` | markdown renderings of agreement and freeze records |
| `identity_gt_app/app.py` | the review screen: primary, adjudicator, read-only admin |
| `scripts/identity_gt.py` | operator command line (every command in brief section 32) |
| `scripts/identity_gt_tests.py` | runs the new and existing test modules; compares with the pre-change baseline |
| `scripts/run_identity_gt_app.py` | launches the screen on 127.0.0.1:8534 |

The UI lives outside `streamlit_app/` on purpose. Any app under that directory also serves
`streamlit_app/pages/` (the coach dashboard, which shows identity output). The new directory has
no `pages/`, and its single page is registered with a hidden `st.navigation`.

## 2. Data model (brief section 4)

Store: `artifacts/identity_ground_truth/store/identity_gt.sqlite3`, schema
`identity_gt_store/1`, 14 tables. **Every table has BEFORE UPDATE and BEFORE DELETE triggers that
abort.** `recursive_triggers` is on, so `INSERT OR REPLACE` aborts too. No state is a mutable
column:

- a session's status is its latest `session_events` row;
- an assignment's status is its latest `assignment_events` row;
- a token's revocation is a `token_events` row.

| entity (brief) | table(s) | notes |
|---|---|---|
| IdentityAnnotationSession | `sessions` + `session_events` | one session per video; CREATED → ASSIGNED → REVIEWING → REVIEW_LOCKED → ADJUDICATION → FROZEN; INVALIDATED from any state |
| IdentityAnnotationAssignment | `assignments` + `assignment_events` | PRIMARY_A / PRIMARY_B / ADJUDICATOR; ASSIGNED → STARTED → LOCKED, or REVOKED |
| IdentityAnnotationSubmission | `submissions` | one row per identity segment of one revision; `prev_sha256` → `submission_sha256` chain per assignment |
| IdentityAnnotationAdjudication | `adjudications` (+ `disagreements`) | new rows only; versioned per disagreement; chained per session |
| IdentityGroundTruth | `ground_truth_versions` + `sessions/<id>/final/<version>/` | one frozen version per session |
| — | `tokens`, `token_events`, `manifests`, `agreement_snapshots`, `audit_log`, `meta` | |

Database-level guards (triggers) hold even if the service had a bug:

| trigger | refuses |
|---|---|
| `g_submission_open` | a submission for a LOCKED or REVOKED assignment |
| `g_submission_reviewing` | a submission unless the session is REVIEWING |
| `g_submission_primary` | a submission not from a primary assignment of its own session |
| `g_adjudication_open` | an adjudication outside ADJUDICATION, not by the session's adjudicator, or for another session's disagreement |
| `g_session_transition` | a session event that does not start from the current status |
| `g_assignment_final` | any assignment event after LOCKED or REVOKED |

Unit of work: the **tracker segment**, one raw track id within one camera shot, split again after
more than 2 s without a real box.

- Cuts are the union of the perception records' shot changes and pixel cuts. The stored shot ids
  of both compilation spans are constant, so pixel cuts are what split them.
- A reviewer's answer is a list of identity segments that **exactly partitions** the tracker
  segment's frame range. A person change inside a tracker segment is a boundary; the tracker
  output is never split.
- `off_court` and `transition_boundary` are derived by the server from the labels, never taken
  from the client.

Vocabulary: `PLAYER_1..PLAYER_n` (n per video from the frozen manifest, up to 32), `UNKNOWN`,
`OFF_COURT`, `TRANSITION`. Uncertainty is `CONFIDENT | UNSURE`. A note of up to 500 characters is
optional; the reviewer's own and the adjudicator's views show it, and the final ground truth does
not include it.

## 3. Authorization (brief section 24)

**Root of trust:** the operator on the server host. `scripts/identity_gt.py issue-admin-token`
issues the first ADMIN token, and only for a reviewer who is ACTIVE in
`config/reviewer_registry.json` with the admin scope. Admins assign reviewers; each assignment
issues that reviewer's token, which is shown once.

| role | registry scope required | can |
|---|---|---|
| PRIMARY_A, PRIMARY_B | `player_identity_annotation` | read their own assignment's items and frames, submit, lock, export their own submissions |
| ADJUDICATOR | `player_identity_adjudication` | read disagreements and add decisions, only in ADJUDICATION |
| ADMIN | `player_identity_gt_admin` | register manifests, create sessions, assign, revoke, start adjudication, freeze, verify, export the final GT (FROZEN only), invalidate |

- A, B and the adjudicator must be three different people (enforced per session).
- Tokens look like `igt_<16 hex>.<43 chars>` and are stored as sha256 only. They expire after
  30 days and can be revoked or reissued.
- Every call re-authenticates. The token must exist, be unexpired and unrevoked; the reviewer
  must still be ACTIVE with the scope (the registry is re-read on every call); the assignment
  must not be revoked; the session must not be invalidated.
- `Principal` has a sealed constructor: only `authenticate()` can build one.
- Any `reviewer_id`, `assignment_id`, `session_id` or `role` in a URL path, query string or body
  is a **claim**. It is compared with the principal and refused as `FORGED_IDENTITY` when it
  differs. Two different values for the same key in one request is itself a forgery. Every
  refusal is written to `audit_log`, never with a token secret.

**No reviewer holds any of the three scopes today.** The registry has one ACTIVE reviewer. Nothing
in this work wrote to the registry.

## 4. API endpoints (brief section 33E)

`python scripts/identity_gt.py serve-api --port 8535` binds 127.0.0.1 only. The token is accepted
only as `Authorization: Bearer`; a token in the URL is refused. Unknown query parameters are
refused. Every response carries `Cache-Control: no-store, private, max-age=0`, `Pragma: no-cache`
and `Vary: Authorization`.

| method | path | role |
|---|---|---|
| GET | `/api/v1/me` | any |
| POST | `/api/v1/start` | primary |
| GET | `/api/v1/items`, `/api/v1/items/{item_id}` | primary |
| GET | `/api/v1/items/{item_id}/frames/{frame}?kind=full\|crop` | primary, adjudicator (in ADJUDICATION) |
| GET / POST | `/api/v1/submissions` | primary (own only) |
| POST | `/api/v1/lock` (`{"confirm": true}`) | primary |
| GET | `/api/v1/export` | primary (own submissions only) |
| GET | `/api/v1/sessions/{session_id}/items`, `/api/v1/assignments/{assignment_id}/submissions`, `/api/v1/reviewers/{reviewer_id}/submissions` | primary; **the path ids are claims**, so another reviewer's id gets 403 |
| GET | `/api/v1/adjudication/disagreements` | adjudicator |
| POST | `/api/v1/adjudication/decisions` | adjudicator |
| GET | `/api/v1/admin/sessions[/{id}]` | admin |
| POST | `/api/v1/admin/sessions/{id}/assignments`, `/start-adjudication`, `/freeze`, `/invalidate` | admin |
| GET | `/api/v1/admin/sessions/{id}/export` | admin, FROZEN only |

## 5. UI routes (brief section 33F)

`python scripts/run_identity_gt_app.py` runs `http://127.0.0.1:8534/`, a single page. There are no
other routes: a direct URL such as `/Players` falls back to the sign-in page (checked in a live
browser). What appears depends only on the signed-in token:

- **Primary reviewer:**
  - instructions;
  - item list with own progress;
  - tracker-segment context (track, frames, times, "begins after a camera cut");
  - representative frames with their reasons, frame numbers and timestamps;
  - a frame scrubber with the one tracker box;
  - "your players so far", from the reviewer's own answers only;
  - a timeline of their own identity segments;
  - label, certainty and note per segment, boundary insertion and merging;
  - save (a new revision), history, LOCK REVIEW (with a confirmation), and download of their own
    answers.
- **Adjudicator:** instructions; "nothing to adjudicate yet" until ADJUDICATION; then each
  disagreement with type, A's label, B's label (also in A's naming), notes, region frames and a
  scrubber; a decision form (final identity, certainty, required rationale, optional "apply to
  all with the same type and labels").
- **Admin:** read-only session status. Management is done with the command line on the host.

The screen never shows a predicted player id, model confidence, ReID similarity, jersey/OCR value,
purity, any V5 / V5.1 / V6 / V6-P / persistent result, an identity gallery, the other reviewer's
answers, their progress, or the session status. The payloads it receives do not contain them
either. The screen ignores query parameters entirely.

## 6. Manifests and split built from real data

| artifact | content | sha256 |
|---|---|---|
| `manifests/identity-gt-pilot-2/manifest.json` | PILOT: 10 of 57 tracker segments of `v4_dev_compilation_120` (DEVELOPMENT), evenly spaced | `e47914a2a7de3eeb63c18ff4b53564549ce545fe9d0891d74ac478677f5262f6` |
| `manifests/identity-gt-benchmark-2/manifest.json` | 171 tracker segments, 50,074 frames with a box: `v4_dev_compilation_120` 57, `v4_test_compilation_900` 61, `v4_val_ashith_140` 53 | `8b594c5bee14ec7138028b1e42b6576098d4e9c317eaa3aae6f59f302c7f6bfe` |
| `manifests/identity-gt-{pilot,benchmark}-1/` | **SUPERSEDED** before any session existed: split at the perception records' shot changes only (constant in both compilation spans), so segments could span cuts; kept unchanged with a `SUPERSEDED.md` | — |
| `splits/identity-gt-split-1/split_candidate.json` | **LEAKAGE_RISK, not frozen** (see §7) | — |

Benchmark details:

- Membership is the three clips earlier phases designated for human labelling (the V4 label
  packets).
- PLAYER labels: 8 for each compilation span (several matches), 4 for the mixed-doubles match.
- Pixel cuts per span: 12, 11 and 13; perception cuts: 0, 0 and 2.
- Representative frames: 773, all decoded. A sample of 60 re-decoded frames reproduced their
  frozen image hashes 60 of 60 (pilot: 4 of 4).
- JERSEY_VISIBLE could be chosen for only 6 of 171 segments: the pose model rarely reports a
  clear back-to-camera view.

Building the final-test clip's manifest read only its tracker records and pixels. No identity
layer has run on it, and the `test_r05` guard checks that no identity output exists for it.

## 7. Benchmark split (brief section 29)

The candidate puts `v4_dev_compilation_120` and `v4_val_ashith_140` in DEVELOPMENT and
`v4_test_compilation_900` in FINAL_EVALUATION, which is the role every identity phase reserved for
it.

- Its exposure is UNTOUCHED: no identity layer ever read it.
- But it is a span of the same highlights compilation (`f274affa…mp4`) as `v4_dev_compilation_120`
  and as two clips identity arms were **tuned on** (`upload_85833c4c32`,
  `heldout_compilation_560`).
- A compilation repeats players across rallies. Without a human declaration of match and player
  groups, overlap cannot be ruled out, so the rules give **LEAKAGE_RISK**, and a split is frozen
  only when CLEAN.
- Two ways out, both the owner's decision:
  1. a registered reviewer watches the spans and declares match and player groups
     (`split --declared-groups`); disjoint groups give CLEAN, shared players give LEAKAGE;
  2. a FINAL_EVALUATION clip from footage no identity arm has seen.

## 8. Commands (brief section 32)

Admin commands read the token from `IDENTITY_GT_TOKEN` or `--token-file`, never from an argument.

| # | step | command |
|---|---|---|
| 1 | audit | `python scripts/identity_gt.py audit` |
| 2 | initialize session | `python scripts/identity_gt.py init-session --benchmark-version identity-gt-pilot-2 --video-id v4_dev_compilation_120` (needs an admin token, first `issue-admin-token --reviewer-id <id> --operator <name>`) |
| 3 | create / freeze manifest | `python scripts/identity_gt.py freeze-manifest pilot` · `... freeze-manifest benchmark` |
| 4 | assign reviewers | `python scripts/identity_gt.py assign --session <S> --role PRIMARY_A --reviewer-id <A>` (and PRIMARY_B, ADJUDICATOR); each prints that reviewer's token once |
| 5 | start Reviewer A | A opens `http://127.0.0.1:8534/` (`python scripts/run_identity_gt_app.py`), signs in with their token, presses "Start my review" (or `IDENTITY_GT_TOKEN=<A> python scripts/identity_gt.py start`) |
| 6 | start Reviewer B | the same with B's token, independently |
| 7 | lock A | "LOCK REVIEW" on A's screen, or `IDENTITY_GT_TOKEN=<A> python scripts/identity_gt.py lock --confirm` |
| 8 | lock B | the same with B's token |
| 9 | calculate agreement | `python scripts/identity_gt.py agreement --session <S>` |
| 10 | start adjudication | `python scripts/identity_gt.py start-adjudication --session <S>`; the adjudicator then works on the screen |
| 11 | freeze final GT | `python scripts/identity_gt.py freeze --session <S> --gt-version <V>` |
| 12 | SHA256 | `python scripts/identity_gt.py sha256 --session <S>` |
| 13 | verify reproducibility | `python scripts/identity_gt.py verify --session <S>` (also: re-running `freeze` verifies instead of writing) |
| 14 | security tests | `python src/tests/test_identity_gt_security.py` |
| 15 | full regression tests | `python scripts/identity_gt_tests.py` |
| 16 | readiness report | `python scripts/identity_gt.py readiness` |

Split: `python scripts/identity_gt.py split [--declared-groups FILE] [--freeze]`.

## 9. Files written per session

```
artifacts/identity_ground_truth/
  store/identity_gt.sqlite3                     authoritative, append-only
  manifests/<benchmark_version>/manifest.json   frozen before annotation (+ manifest.sha256)
  splits/<split_version>/split_candidate.json   split_manifest.json only when CLEAN
  sessions/<session_id>/
    manifest.json                               copy, at adjudication start
    reviewer_A/submissions.jsonl                written only once BOTH reviews are locked
    reviewer_B/submissions.jsonl
    adjudication/disagreements.json             at adjudication start
    adjudication/decisions.json                 at freeze (every version of every decision)
    final/<ground_truth_version>/
      identity_ground_truth.json                the canonical document; its sha256 IS the GT hash
      identity_ground_truth.jsonl
      metadata.json
      SHA256SUMS
    reports/agreement_report.{json,md}, freeze_report.md
  readiness.json, test_results.json, regression_baseline.json
```

A frozen version directory is written once, atomically, and never overwritten. A change needs a
new session and a new version.

## 10. Rollback

The layer is additive. Nothing reads from it and nothing in production imports it. To remove it,
stop the screen (8534) and the API (8535), then delete:

- `src/identity_gt/`
- `identity_gt_app/`
- `scripts/identity_gt*.py` and `scripts/run_identity_gt_app.py`
- `src/tests/test_identity_gt*.py` and `src/tests/identity_gt_fixtures.py`

`artifacts/identity_ground_truth/` holds only manifests, the split candidate and test records
today. It holds no labels, since no session exists, but keep it if any session is ever created.
No existing file was changed, so nothing else needs to be reverted. `player_identity.mode` is
`legacy` and was never changed.
