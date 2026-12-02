# BADMINTON-PRODUCTION-READINESS-004: final report

For the project owner, and for the engineers and reviewers who will act on the release decision.
Date: 2026-11-18. Git HEAD `d516b481483891e650677688f77f74cbfb2548a5` (branch `main`), the same
commit as at the start of the round. **Nothing was committed, pushed, tagged or published.**

## 1. Overall

| Item | State |
| --- | --- |
| Overall technical status | **PARTIAL**. The engineering work the brief asks for is in place and tested on synthetic data. Everything a real deployment needs from outside the code is still missing: an identity provider, Docker, approvals, consent and legal review |
| Production readiness | **not declared**. The evidence is incomplete (§10) |
| Commercial release | **COMMERCIAL_RELEASE_BLOCKED** |
| Release gate (`scripts/production_release_gate.py`) | **RELEASE_BLOCKED**: 2 of 8 checks pass (`ROUND004_RELEASE_GATE_RESULTS.json`) |
| Production flags | unchanged; the contact release stays INTEGRATED_DISABLED |
| Full regression (final run, started after the last code edit) | **VALID_PASS**: 124/124 modules, 4,067 passed, 4 failed (4 = the four known baseline failures), 0 new; restricted-video guard 211 processes, 0 refused attempts (`readiness004c_RUN_20261118T045228`) |
| Rollback | drilled on a scratch copy, including the tamper test; see §13 |

## 2. Workstream statuses

| # | Workstream | Status | Risk |
| --- | --- | --- | --- |
| A | Security audit and upload isolation | **PARTIAL**: 0 executable injections in 182 hostile renders on 25 pages; uploads verified at 1, 2, 4, 8 and 16 at once, including a process killed mid-upload. No real provider, no container, no independent penetration test | MEDIUM |
| B | Backend tenant isolation | **PARTIAL**: enforced at the service boundary in every production or multi-user process; 17 B3 tests. A cross-tenant IDOR (HIGH) and invalid principals (MEDIUM) were found and fixed. Not validated with a real provider | MEDIUM |
| C | Hitter attribution in downstream figures | **PARTIAL**: one canonical record (`canonical_contact/1`) used for stroke counts, the report, player analytics, rally lines, the Coach and the JSON export. Real-world accuracy **NOT_EVALUATED_NO_ELIGIBLE_DATA**. Legacy `player_id`: **PENDING_OWNER_ACTION** | MEDIUM |
| D | Doubles identity | **PARTIAL**: exactly 4 or 2 canonical slots are checked; suspected-swap warnings appear on all five surfaces; nothing is swapped or corrected. Identity resolution is **NOT_SUPPORTED** (no approved method) | MEDIUM |
| E | AI Coach | **PARTIAL**: canonical rally source confirmed; **O20 CLOSED**; 13-family audit; benchmark 110 answers, 0 unsupported numbers, 0 false availability claims, rally count 8 vs 8. Synthetic data only | LOW to MEDIUM |
| F | Authentication | **PENDING_CONFIGURATION**, **NOT_VALIDATED_WITH_REAL_IDENTITY_PROVIDER** | HIGH for release |
| G | Docker and deployment | **PENDING_DOCKER** (Docker is not installed; no build is claimed); deployment reviewed statically; release gate fails closed | HIGH for release |
| H | Owner decisions | **PENDING_OWNER_ACTION**: 17 register items; none decided by this round | — |
| I | Testing and rollback | full regression **VALID_PASS**; outside-runner modules: 46 run under the guard, 2,185 passed, 29 failed, none caused by this round's code (§12); rollback drilled (§13) | — |

## 3. A: security (`ROUND004_SECURITY_AUDIT.md`, `ROUND004_SECURITY_TEST_RESULTS.json`)

- **Hostile values (A1, A2).** 7 payload classes plus an empty name, used as player display names
  and rendered on all 25 pages (182 renders): 0 reached an executable HTML
  context, and no page raised an exception.
  - The probe's first rule flagged the single-quote payload on 8 pages. Every case was in element
    text, where a quote cannot open anything.
  - The rule was corrected and the probe rerun. No page was changed to obtain the pass.
- **Upload isolation (A3).** `tests/test_upload_round004.py` (8 tests) plus the round-003 upload
  suites cover:
  - 1, 2, 4, 8 and 16 simultaneous uploads;
  - identical names, identical contents and different contents;
  - duplicate requests;
  - failures among 16 uploads;
  - a process killed mid-upload: no partial file becomes a stored file, and the dead upload is
    swept once stale.
- **Findings** (`ROUND004_REMEDIATION_REGISTER.md`, R1 to R14):
  - Fixed: entry-point-dependent enforcement (CRITICAL in a multi-user deployment), the
    cross-tenant IDOR (HIGH), invalid principals (MEDIUM) and a misleading rename message (LOW).
  - Open and external: R5 identity provider, R6 Docker.
  - Owner actions: R7 to R10 and R13.
  - Accepted: R11 and R12.
  - R14 (Coach model-server latency) is recorded, not changed.

## 4. B: tenant isolation (`ROUND004_TENANT_ISOLATION_AUDIT.md`)

**What changed.** In round 003 the access checks applied only when the app was started through
`secure_app.py`. Now `streamlit_app/security/boundary.py` settles the mode once per process, at
the first import of any service or of the scoreboard store. It enforces whenever:
- the deployment is production or multi-user;
- the sign-in mode is `proxy` or `oidc`;
- enforcement is switched on;
- any of these settings holds an unreadable value.

Enforcement cannot be switched off in production.

The guard now:
- treats a principal without a user, a tenant or a known role as absent;
- refuses to adopt any path inside managed storage;
- in production, adopts only from a configured import folder.

**B3 tests.** `tests/test_service_boundary.py`, 17 tests through the real backend. They cover:
- cross-user analysis, video, name, scoreboard, report and export;
- background jobs;
- missing identity, expired session and invalid tenant;
- header tenant switching;
- direct service invocation in a fresh production process;
- same-tenant operations that must still work.

No owner or pinned file was edited for this.

## 5. C: hitter attribution (`ROUND004_HITTER_ATTRIBUTION_INTEGRATION.md`, `ROUND004_HITTER_ATTRIBUTION_TESTS.json`)

**The rule** lives in `streamlit_app/services/contact_attribution_service.py`:

| State | Counted for a player? |
| --- | --- |
| CONFIRMED | yes, in the confirmed column |
| INFERRED | yes, in a separate column, never added to confirmed |
| UNCERTAIN, HITTER_UNKNOWN | no: kept as events and counted as "not attributed" |
| no state (legacy record) | NOT_EVALUATED, never zero |

**No invented confidence:** `attribution_confidence` is None and `attribution_confidence_calibrated`
is false.

**Where it is used:**
- stroke counts and the JSON export (`views/contact_stroke.py`);
- the PDF and Markdown report (`event_report_service.py`, owner proposal N1, applied at the
  brief's direction);
- player analytics (`views/performance.py`);
- rally lines (`views/rallies.py`);
- the Coach (`ai_coach/event_facts.py`).

**Tests.** 19 in `tests/test_contact_attribution.py`, covering all eight required cases.

**Synthetic counts** (model output on generated data, not accuracy): CONFIRMED 14, INFERRED 2,
UNCERTAIN 4, HITTER_UNKNOWN 0.

**Not changed:**
- the legacy `player_id` (owner decision);
- `match_report_service.py` (owner file; proposal);
- the pinned contact service.

## 6. D: doubles identity (`ROUND004_DOUBLES_IDENTITY_INTEGRATION.md`, `ROUND004_IDENTITY_TEST_RESULTS.json`)

**Slot check.** `identity_warning_service.canonical_slots` checks for exactly four slots in
doubles and two in singles. Any other count, or a duplicate, is SLOT_COUNT_MISMATCH.

**Slot names.** The slots keep the keys D1 to D4. In this project `PLAYER_01` already means the
far court half, so renaming would create an ambiguity. The wording is the owner's decision.

**Warnings** appear on five surfaces:
- the Players page;
- the match overview;
- the rally timeline;
- the tracking diagnostics;
- the Coach context.

Each warning:
- is labelled SUSPECTED_SWAP_UNRESOLVED;
- carries `identity_changed: false`;
- never uses correction wording;
- lists tracker ids as evidence only.

**Methods.** No ReID, jersey recognition or face recognition was used.

**Tests.** 15 synthetic scenes in `tests/test_identity_warnings.py`.

**Limits:**
- There is no resolution. A swap stays unresolved until a person confirms it.
- The Coach's answer engine does not read the context yet.

## 7. E: AI Coach (`ROUND004_COACH_CONTRACT_AUDIT.md`, `ROUND004_COACH_BENCHMARK.json`, `ROUND004_O20_RESOLUTION.md`)

**E1: canonical rally source.** Every Coach service, page and report reads rallies through
`canonical_rally_service`. The Coach's rally count equals the canonical count (8 vs 8).

A real defect was fixed: the rally fact quoted "-1.00 s" for an invalid rally. Only positive,
finite durations are quoted now, and the fact declares every value it states.

**E2: O20 is CLOSED.** The page looked up a court position for the first player of an answer
only. This was reproduced on the pre-round code and fixed. AVAILABLE, PARTIAL and UNAVAILABLE are
defined, and the reliability is EXPERIMENTAL. `tests/test_coach_o20.py` has 6 tests. No
validator, fallback or recommendation guard was edited.

**E3: 13-family audit.** The audit gives every family:
- required data;
- source service;
- calculation;
- the fallback when data is missing;
- the unsupported conditions;
- whether it is safe to answer.

**E4: benchmark.** It ran 110 answers across 8 data conditions, plus a real-model
pass (Qwen2.5-1.5B-Instruct, READY):

| Check | Result |
| --- | --- |
| Errors | 0 |
| Unsupported numerical claims (judged by declaration, not value matching) | **0** |
| False availability claims | **0** |
| Validated model rewrites shown | 0 of 13. The model pass had 6 REFUSED (the unsupported families), 3 VALIDATION_FAILED (model text rejected) and 4 OK (served from the deterministic report). The grounding results therefore describe the deterministic path |

Grounding checks were not weakened.

**Recorded findings:**
- The Coach makes two model calls. Round 003's "deterministic" benchmark stubbed only the first;
  this round's benchmark stubs both.
- Each answer re-queries the model server, and on this machine `::1` connections stall (R14).

## 8. F: authentication (`ROUND004_AUTHENTICATION_AUDIT.md`, `ROUND004_AUTH_TEST_RESULTS.json`)

| Item | State |
| --- | --- |
| Status | **PENDING_CONFIGURATION** |
| Missing configuration | 5 items: sign-in mode, proxy shared secret, role mapping, oauth2-proxy provider settings, TLS certificate |
| Real-provider validation | **NOT_VALIDATED_WITH_REAL_IDENTITY_PROVIDER** |
| Simulated provider labelled as real | none |
| Secrets read or written | none |

Every F2 requirement is mapped to the component that meets it. Each is marked as either tested
here with stand-in claims or reviewed as configuration. The seven real sign-in checks are left
for a person to perform.

## 9. G: Docker and deployment (`ROUND004_DOCKER_BUILD_REPORT.md`, `ROUND004_DEPLOYMENT_SECURITY_AUDIT.md`, `ROUND004_RELEASE_GATE_RESULTS.json`)

**Docker: PENDING_DOCKER.** Docker is not installed, so there was no build, scan or run.

**Static checks of the deployment files:**
- runs as non-root user `coach`;
- the entry point is `secure_app`;
- the production mode is set;
- read-only filesystem, all capabilities dropped, no-new-privileges;
- the app listens on an internal network only.

**Packaging context.** The generated `.dockerignore` block and `PACKAGING_MANIFEST.json` were
regenerated with the documented commands, after the first regression showed them stale. The
change is 4 added and 15 changed files, exactly this round's. No allowlist or deny rule changed.

**Deployment findings for the owner:**
- no CPU or memory limits;
- no documented backup of the two volumes.

**Release gate** (new, fails closed, reads records and writes none):

| Check | State |
| --- | --- |
| authentication | PENDING_CONFIGURATION: provider configuration is incomplete: sign-in mode, proxy shared secret, role mapping file, oauth2-proxy provider settings, TLS certificate |
| tenant_enforcement | PASS |
| models | PENDING_OWNER_ACTION: 15 of 15 runtime models carry no owner + legal approval bound to their checkpoint |
| datasets | PENDING_OWNER_ACTION: NEEDS_LEGAL_REVIEW: 131753 files; RESEARCH_ONLY: 14663 files; RESTRICTED_BROADCAST: 11435 files; UNKNOWN_PROVENANCE: 3125 files; LICENSED_DATASET assets still need a dataset approval record; none exists |
| rights_and_consent | PENDING_OWNER_ACTION: no participant consent declaration exists; no first-party footage is cleared |
| dependencies | PENDING_DOCKER: no dependency check has been run inside a built image |
| security_tests | PASS |
| deployment | PENDING_DOCKER: no real container build has been validated |

## 10. Why production readiness is not declared

Release requires each of the following, and none of them can be produced by engineering:
- a real identity provider, validated by a person;
- a built and scanned image;
- approval of the 15 runtime models (0 approved);
- dataset licence evidence;
- participant consent (0 declarations);
- a rights reviewer;
- a dataset approver;
- two annotators;
- a lawyer's review.

Every accuracy figure that matters to a coach is NOT_EVALUATED_NO_ELIGIBLE_DATA on real footage:
- hitter attribution;
- doubles identity;
- Coach answers.

## 11. Legal and licensing blockers

- **Models: 0 of 15 approved.**
  - Contact, stroke and court checkpoints: COMMERCIAL_USE_BLOCKED.
  - Person, racket and shuttle detectors: NEEDS_LEGAL_REVIEW.
  - ViTPose: NOT_APPROVED.
- **Datasets:**

  | Category | Files |
  | --- | --- |
  | NEEDS_LEGAL_REVIEW | 131,753 |
  | RESEARCH_ONLY | 14,663 |
  | RESTRICTED_BROADCAST | 11,435 |
  | UNKNOWN_PROVENANCE | 3,125 |

- **BFMD-derived models: LICENSE_BLOCKED.**
- **BWF broadcast footage:** restricted.
- **Participant consent:** none recorded.
- **Legal review:** the first-party data pack has not been reviewed.

No record of consent, rights, licence, ownership, reviewer or approval was created or changed.

## 12. Testing

| Stage | Result |
| --- | --- |
| New modules (7, 80 tests) | pass in the final regression |
| Full regression, run 1 (`readiness004_RUN_20261118T005001`) | **VALID_FAIL**, recorded as not current |
| Full regression, run 2 (`readiness004b_RUN_20261118T025003`) | **VALID_FAIL**, recorded as not current |
| Full regression, final run (`readiness004c_RUN_20261118T045228`) | **VALID_PASS**, started after the last code edit |
| Outside-runner modules | 46 run under the guard: 2,185 passed, 29 failed, none caused by this round's code (detail below) |
| Shared-state check around each run | 63 shared files hashed before and after every run, the benchmark and the probe: unchanged each time. `SHOT_LABEL_TAXONOMY.json` equals HEAD; audit log still 62 lines |

Both failed runs were caused by this round. Their causes and fixes:

| Run | Failure | Cause | Fix |
| --- | --- | --- | --- |
| 1 | 2 packaging modules | the generated packaging files were stale | both files regenerated |
| 1 | 2 new subprocess tests | they wrote synthetic video names into a child's command line, which the restricted-video guard refuses (no file was read) | the names now reach the child through its environment; every assertion unchanged |
| 1 and 2 | `src/tests/test_stroke_rally_dashboard.py` 52 | `views/rallies.py` must contain no Mult, Pow or Mod operator, and the new hitter line used `%` string formatting | `str.format`; the test was not edited. Run 1's record had misattributed this failure to the four modules above; a correction was added to its record |

Before each rerun:
- the affected modules passed under the deny-mode guard (65 tests, then 58 + 74);
- the live results record was restored from the current valid run, its hash verified.

Outside-runner modules (46; run one at a time under the deny-mode guard; record:
`readiness004c_RUN_20261118T045228/outside_runner_modules.json`):

| Group | Modules | Detail |
| --- | --- | --- |
| Same counts as round 003 | 41 | including 14 known failing modules, unchanged |
| Real-footage tests the guard refused | 3 | `test_player_identity_hardening` h01, `test_player_identity_layer` 28 and `test_source_video_alignment` 14. They need real video; not rerun without the guard |
| A module that opens BFMD at import | 1 | `test_phase5e_unified_rebuild`. The guard refused the open, so nothing was collected. BFMD is LICENSE_BLOCKED |
| Guard artefact | 1 | `test_streamlit_dashboard` 17 and 18 store their own synthetic `.mp4` bytes inside the repository. Both pass without the guard; the uploads folder was identical afterwards |

Round 003 ran these modules without the guard (2,352 passed, 27 failed).

The hostile-value probe was rerun after the last code edit: 0 injections in 182 renders,
no page exceptions.

## 13. Rollback (`ROUND004_ROLLBACK_REPORT.md`, `ROUND004_CHANGE_MANIFEST.json`, `ROUND004_FILE_HASH_AUDIT.json`)

The rollback is generated last, from the full change record, by the round's scratch tool:
- `restore.sh` in `outputs/stroke_classification/rollback/production_readiness_004_20261117/`;
- the change manifest;
- the file hash audit.

Before anything is written, `restore.sh` checks the hash of **every** affected file. A file
edited after the record stops the whole restore with HASH MISMATCH, and nothing is restored or
deleted.

The drill runs on a scratch copy of the working tree, never on the tree itself:
- every modified file is restored byte-exact, line endings included;
- every created file is removed;
- a tampered copy must stop untouched.

A trial drill during the round was VERIFIED. The final drill's result is in
`ROUND004_ROLLBACK_REPORT.md`, which is written after this report.

## 14. Owner decisions still required

See `ROUND004_OWNER_DECISION_REGISTER.md` (17 items) and `ROUND004_OWNER_ACTION_REQUIRED.md`.
The most important:
1. identity provider and role mapping;
2. a Docker build machine;
3. model and dataset approvals;
4. consent, rights reviewer, dataset approver, annotators and legal review;
5. review of the three edits made to owner files at the brief's direction (N1, N2/N3 and the
   overview warning);
6. N4 and N5, legacy `player_id`, label wording, `match_report_service`, in-file tenant checks;
7. the `unified_pipeline.py` re-freeze;
8. resource limits and backups.

No owner decision was taken on the owner's behalf.
