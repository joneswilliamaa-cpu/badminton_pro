# BADMINTON-PRODUCTION-READINESS-003: final report

For the project owner and the engineers who review this round. Date: 2026-11-17. Short version:
`PRODUCTION_READINESS_003_EXECUTIVE_SUMMARY.md`.

Scope: security completion, analytics integration, AI Coach consistency and first-party data
readiness.

**State throughout and at the end: INTEGRATED_DISABLED, COMMERCIAL_RELEASE_BLOCKED, licences
NOT_CLEARED.**
- Nothing was committed or pushed. HEAD is `d516b48`, nothing is staged, and Git history is
  unchanged.

## 1. Final statuses

| Status | Value | Basis |
| --- | --- | --- |
| OWNER_PATCHES_REVIEWED | **YES** | all three, against your current tree (`OWNER_PATCH_REQUIRED.md` §0) |
| OWNER_PATCHES_APPLIED | **PARTIAL** | 01 and 02 applied by exact string replacement; 03 replaced by a call to the shared upload service |
| XSS_REMEDIATION_COMPLETE | **YES** | `FINAL_XSS_REMEDIATION.md`; probe of 25 pages, 0 raw values in HTML sinks |
| SINGLE_USER_UPLOAD_ISOLATION_COMPLETE | **YES** | `UPLOAD_ISOLATION_FINAL.md` |
| MULTI_USER_UPLOAD_ISOLATION_COMPLETE | **YES** | same |
| AUTH_PROVIDER_INTEGRATION_COMPLETE | **PARTIAL** | the application side is complete; it has never met a real provider |
| AUTH_PROVIDER_CONFIGURED | **PENDING_CONFIGURATION** | `evaluation/results/auth_configuration_check.json` lists 5 missing items |
| AUTHENTICATION_VERIFIED | **NOT_EVALUATED** | no real sign-in; none simulated as real |
| AUTHORIZATION_VERIFIED | **PARTIAL** | enforced and tested through `secure_app.py` only |
| TENANT_ISOLATION_VERIFIED | **PARTIAL** | see §5 |
| CANONICAL_RALLY_COMPLETE | **YES** | `CANONICAL_RALLY_INTEGRATION_FINAL.md` |
| COACH_RALLY_INTEGRATION_COMPLETE | **YES** | `COACH_RALLY_TEST_MIGRATION.md` |
| HITTER_ATTRIBUTION_WIRED | **PARTIAL** | the real path carries states; the PDF report and per-player stroke counts do not (N1) |
| DOUBLES_IDENTITY_DETECTION_WIRED | **PARTIAL** | replayed from the real tracker output; not inside the tracker loop; not shown on the Players page (N2) |
| PLAYER_IDENTITY_NORMALIZED | **PARTIAL** | the Coach resolves every reference form; the page wording is your decision |
| MOVEMENT_METRICS_SAFE | **PARTIAL** | labelled on the Coach and analytics pillar; Overview, Players and two reports not yet (N4) |
| COACH_13_FAMILIES_DOCUMENTED | **YES** | `config/coach_capability_registry.json` |
| COACH_6_UNSUPPORTED_FAMILIES_RESOLVED | **YES** | each has a decision and a stated answer |
| COACH_GROUNDING_VERIFIED | **YES, on synthetic data only** | 0 unsupported numbers in 24 answers |
| LEGAL_REVIEW_PACK_COMPLETE | **YES** | the pack is complete; **no legal approval is given or implied** |
| RECORDING_WORKFLOW_READY | **YES, as documents** | checklists for singles and doubles |
| CONSENT_WORKFLOW_READY | **PARTIAL** | template and procedure exist; legal review outstanding; no consent record created |
| TWO_ANNOTATOR_WORKFLOW_READY | **PARTIAL** | code and procedure tested; never run with real annotators |
| DATASET_SPLIT_VALIDATED | **YES, on generated records** | leakage checks for match, session and evaluation labels |
| FOCUSED_TESTS_PASS | **YES** | 9 new modules, 152 tests |
| EXTERNAL_SUITES_PASS | **PARTIAL** | 0 new failures; 15 modules still fail with failures that predate this round |
| FULL_REGRESSION_PASS | **YES** | `readiness003c_RUN_20261116T212520`, VALID_PASS |
| ROLLBACK_VERIFIED | **YES** | drill on a scratch copy; `PRODUCTION_READINESS_003_ROLLBACK.md` |
| INTEGRATED_DISABLED | **YES** | `release_gates.evaluate()` returns INTEGRATED_DISABLED |
| COMMERCIAL_RELEASE_BLOCKED | **YES** | unchanged |

Other recorded states:
- Container validation is **PENDING_DOCKER**; Docker is not installed and was not installed.
- `OWNER_REFREEZE_REQUIRED.md` was **not created**, because no hash-pinned file needed changing.

## 2. Owner patches: reviewed and applied

| Patch | Outcome | Why |
| --- | --- | --- |
| 01 `players.py` title escape | applied | exact lines reconcile with your work; 3 lines added, 2 changed |
| 02 `app.py` sidebar file-name escape | applied | same |
| 03 `pipeline_service.py` isolated upload | **replaced** | the patch only made the staging name unique. The brief asks for one shared service, so the staging block (29 lines, none of them yours) now calls `upload_staging.store_isolated` (14 lines) |

`git apply` passed its check for 01 and 02, but it converted both files from LF to CRLF, so
every line changed. That was undone:
- both files were restored from byte-exact backups;
- they were then edited by string replacement.

The only differences from your versions are the patch lines. The other two files of yours that
were edited are listed in §12.

## 3. Security fixes and evidence

| Fix | Evidence |
| --- | --- |
| Three exploitable values encoded: player name and descriptor in `views/players.py`, the file name in a `title` attribute in `app.py` | `tests/test_final_xss.py` (13) |
| A fourth found and fixed: `components/player_card.select_card` wrote a stored name raw | same; `evaluation/results/stored_name_probe.json`, 25 pages, 0 raw values in HTML sinks |
| `pillars/player_analytics.stat_row` encoded (hardening) | `evaluation/security/html_sink_review.json` updated; `tests/test_output_safety.py` passes |
| Upload isolation, one service for both entries | `tests/test_upload_single_user.py` (13): 2, 4 and 8 simultaneous users, identical names and contents, interruption, cancellation, failure, concurrent cleanup, repeats |
| Pre-existing Windows rename race between identical uploads | `upload_staging.Upload._place`: 2 of 480 failed before, 0 of 1,600 after; test 13 repeats it 40 times |
| Server-side checks on renaming, scoreboard records and every download | `tests/test_authorization_final.py` (14) |
| Deployment | `.dockerignore` and `packaging/PACKAGING_MANIFEST.json` regenerated (context ACCEPTED); `0.0.0.0` inside the private container network left as is, deliberately (`REAL_AUTH_PROVIDER_INTEGRATION.md` §6) |

## 4. Auth provider status

**PENDING_CONFIGURATION.** No provider, account, credential or secret was invented.

**What was built:**
- the `proxy` route, where oauth2-proxy verifies the provider's tokens;
- in `oidc` mode, independent application-side checks of issuer, audience, expiry, verified
  e-mail, role mapping and an optional role claim;
- `scripts/check_auth_configuration.py`, which reports exactly what is missing;
- `deploy/secure/oauth2_proxy.env.example`, with the secret settings as comments only.

**How it was tested:** `tests/test_auth_provider.py` (16) uses hand-built provider answers. That
is supplementary evidence, not a real sign-in.

**Limit:** `oidc` mode cannot run here because `authlib` is not installed.

Detail: `REAL_AUTH_PROVIDER_INTEGRATION.md`.

## 5. Tenant isolation

These are verified through the functions the pages call, when the app starts through
`secure_app.py`:
- analyses, videos and runs;
- player names (read and write);
- scoreboard records (read and write);
- downloads.

A foreign analysis id gets the same answer as a missing one. User administration is
NOT_APPLICABLE: no function adds users or changes roles.

**Not verified:**
- a process started without `secure_app.py` (item 2.1, your file);
- slot documents and derived caches, which are reached only indirectly;
- a real signed-in browser.

Detail: `AUTHORIZATION_AND_TENANT_ISOLATION_FINAL.md`.

## 6. Canonical rally

`canonical_rally_service/2` publishes records under schema `canonical_rally/2`. Each record has:
- a stable rally id and the analysis id;
- frames and timestamps;
- ordered event ids;
- `hitter_refs`, where a player id appears only for CONFIRMED or INFERRED contacts;
- the winner, which is always unavailable: never inferred;
- confidence, availability, provenance and the schema version.

Both Coach services (`coach_intelligence`, `coach_recommendations`) read it, as do the router,
match story, player journey and the Rallies page.

Existing tests pinned the import line; the code was fixed to satisfy them and they were not
changed. One test of this project's own (`tests/test_canonical_rallies.py` 12) was updated,
because it asserted the old source by design. That is recorded in
`COACH_RALLY_TEST_MIGRATION.md`.

Tests: `tests/test_canonical_rally_contract.py` (15).

## 7. Hitter attribution

`hitter_evidence_service.apply` runs after the hash-pinned contact service, in
`views/contact_stroke.result_for`. Every page, the JSON export and the Coach therefore see a
state on every contact.

`_result` stays byte-identical to its legacy output: three existing tests freeze it, and the
first regression run failed precisely because the layer had been placed there.

Rules followed:
- no hitter is assigned because they hit last;
- a missed contact is not forced;
- predicted tracking is never treated as a detection.

On the synthetic analysis: CONFIRMED 14, INFERRED 2, UNCERTAIN 4, HITTER_UNKNOWN 0.

**Not wired:** the PDF and Markdown reports and per-player stroke counts (proposal N1, your
file).

**No accuracy figure exists:** there is no eligible real footage.

Tests: `tests/test_hitter_pipeline_integration.py` (20). Detail:
`HITTER_ATTRIBUTION_PIPELINE_INTEGRATION.md`.

## 8. Doubles identity

`doubles_identity_evidence_service.evaluate` replays the slot assignment the real tracker and
assigner produced and marks where identity is in doubt (D1 to D4). It never swaps, corrects or
invents an identity; a person confirms.

A test on the real tracker and assigner shows the replay reaches the same states as a watcher
inside the loop.

| Shown on | Status |
| --- | --- |
| Identity review page | yes |
| Hitter layer (an uncertain slot makes its contacts UNCERTAIN) | yes |
| Coach context | yes |
| Players page | **no**: your file (N2) |

**Doubles identity is not solved:** doubt is detected, not resolved. No ReID model was added
and nothing was trained.

Tests: `tests/test_doubles_identity_integration.py` (17). Detail:
`DOUBLES_IDENTITY_PIPELINE_INTEGRATION.md`.

## 9. Coach families

All 13 families are in `config/coach_capability_registry.json`, the one definition the code
loads:

| State | Families |
| --- | --- |
| SUPPORTED | reliability, missing_data |
| SUPPORTED_WITH_LIMITATIONS | court_zones, rally_statistics, stroke_distribution |
| EXPERIMENTAL | player_movement, player_comparison |
| UNAVAILABLE_DATA | improvement_recommendation, match_outcome, playing_ability |
| NOT_IMPLEMENTED | movement_patterns, evidence_for_recommendation, scoreboard |

**The 6 unsupported families.** Three already had refusals. The other three used to fall through
and list every movement number; each now gets a stated answer with no number and no model
call.

**Grounding benchmark** (`ai_coach-20261116T134714Z-3a8ccd.json`, local model, 24 answers):

| Measure | Result |
| --- | --- |
| Unsupported numbers | 0 |
| Factual accuracy | 1.0 |
| Numbers in answers | 90 (was 252) |
| Validator rejections | 3 (was 12) |
| Median latency | 4.1 s (was 7.7 s) |

Disclosed artefact: the benchmark's "0 derived differences" comes from a tolerance match (1.89
against an unrelated 1.9 s gap). The tracer should match by field.

**Still open:**
- finding O20: court position is reported "not available" next to a coverage figure;
- the answer engine does not yet read the new canonical context.

Tests: `tests/test_coach_contract.py` (23). Detail: `AI_COACH_CONTRACT_AND_CAPABILITY_FINAL.md`.

## 10. Data collection and annotation readiness

**Prepared:**
- `FIRST_PARTY_DATA_LEGAL_REVIEW_PACK.md`: the questions a lawyer must answer. **No legal status
  was changed.**
- Recording checklists for singles and doubles.
- `docs/data_collection/templates/consent_record.template.json` and
  `dataset_manifest.template.json`. These are templates; no record was completed.
- `evaluation/data_readiness/annotation_workflow.py`: two blind annotators, comparison,
  adjudication and an intact audit log. Conflicts are never auto-merged and uncertain labels are
  never forced. Tests: `tests/test_annotation_workflow.py` (21).
- Split leakage checks in `readiness_gates.py`:
  - the same match in two partitions (`match_uid`);
  - evaluation labels reused in training (`label_set_id`);
  - sessions sharing a match are kept together.

**Not done:**
- no footage was recorded or invented;
- no consent record was created;
- no annotator, reviewer or approver exists.

Detail: `FIRST_PARTY_DATA_OPERATIONAL_READINESS.md`.

## 11. Regression and external suites

| Run | Result | Cause and fix |
| --- | --- | --- |
| `readiness003_RUN_20261115T171220` | VALID_FAIL, not current | 3 new failures: the hitter layer inside `_result`. Moved to `result_for`; tests unchanged |
| `readiness003b_RUN_20261116T192547` | VALID_FAIL, not current | 4 release-state cascade failures (the live record held run 1's FAIL; restored from the current valid run, hash-verified, as in `courtside22`), plus the pre-existing upload race (fixed) |
| `readiness003c_RUN_20261116T212520` | **VALID_PASS, current** | 117/117 modules, 3,987 passed, 4 failed (the 4 baseline failures), 0 new. Guard: 193 processes, 0 restricted-access attempts |

**Outside the runner**, the final tree was re-run on 46 affected modules one at a time:
- 31 are clean; 2,352 tests passed and 27 failed.
- All 27 failures are pre-existing:
  - 11 modules fail exactly as in last round's pre-round baseline;
  - 4 fail identically with this round's pre-edit files swapped back in.
- `test_coach_conversation` 44, which this round briefly broke, passes (63/63).
- Record: `outputs/contact_stroke/regression_history/readiness003c_RUN_20261116T212520/outside_runner_modules.json`.

No test was weakened, skipped or changed to hide a failure. CI was not run.

## 12. User-file preservation

Of the 23 files holding your uncommitted work:

| Group | Count | Detail |
| --- | --- | --- |
| Untouched | 19 | each one's diff against HEAD is identical to the diff recorded at the start |
| Edited | 4 | listed below; each has a byte-exact backup with a verified SHA-256 |

The four edited files:
- `views/players.py` (patch 01);
- `dashboard/app.py` (patch 02);
- `services/pipeline_service.py` (the staging block only);
- `scripts/contact_stroke_tests.py` (9 modules appended to the runner list).

CRLF line endings were preserved.

One file outside your list, `SHOT_LABEL_TAXONOMY.json`, has a new modification time. Your existing
test `src/tests/test_shot_serve_dashboard.py` (lines 663 to 666) rewrites it during the outside
suite. Its content equals HEAD (same git object), and git reports it unmodified.

Live stores are unchanged:
- `outputs/player_names.json` (`{}`);
- `outputs/access/audit.jsonl` (62 lines).

## 13. Rollback verification

`outputs/stroke_classification/rollback/production_readiness_003_20261115/restore.sh` restores
every modified file from `before/` and removes every created file. Each step is checked by
SHA-256 and the script stops on the first mismatch.

The drill ran on a scratch copy, never the working tree:
- every modified file was restored and verified;
- every created file was removed;
- a copy with one created file edited afterwards stopped with HASH MISMATCH and deleted nothing.

Counts and the per-file table: `PRODUCTION_READINESS_003_ROLLBACK.md`.

## 14. Remaining owner decisions

1. **Identity provider:** issuer, client, secrets and the role mapping. Then a real sign-in test.
2. **Docker:** build and validate the image (PENDING_DOCKER). Install `authlib` only if you want
   `oidc` mode.
3. **Item 2.1:** put the access checks inside `pipeline_service.py`, so that enforcement does not
   depend on `secure_app.py`.
4. **Proposals N1 to N5** (`OWNER_PATCH_REQUIRED.md` §0), all in your files:
   - N1: hitter states in the reports;
   - N2: doubles doubt on the Players page;
   - N3: the refused-rename message;
   - N4: experimental labels on Overview, Players and two reports;
   - N5: `content_check=True` on the single-user upload.
5. **`player_id` for uncertain hitters:** whether to blank it in legacy fields as well.
6. **Player label wording:** "Player 1" versus "PLAYER_01" (`PLAYER_IDENTITY_NAMING.md`).
7. **`src/unified_pipeline.py`:** the stopwatch and failure counter need a documented re-freeze.
8. **Finding O20** in the Coach, and matching the benchmark tracer by field.
9. **Legal review of the data pack:** retention, minors, withdrawal, evaluation-only consent.
   Also needed: a rights reviewer, annotators and an approver.
10. **Models and datasets:** none approved; licences remain NOT_CLEARED.
