# BADMINTON-PRODUCTION-READINESS-005: final report

For the project owner, and the reviewers, operators and advisers who will act on the release
decision. Date: 2026-11-18.

Git HEAD `d516b481483891e650677688f77f74cbfb2548a5` (branch `main`), the same commit as at the
start of the round. **Nothing was committed, pushed, tagged, published or released.**

## 1. Executive status

| Area | Status | In one line |
| --- | --- | --- |
| Overall engineering | **PARTIAL** | what can be built and tested without outside parties is done and passing; deployment qualification needs a provider, Docker, approvals and people |
| Security | **PARTIAL**; external review **PENDING_EXTERNAL_SECURITY_REVIEW** | 178 automated security tests pass, 0 injections in 182 hostile renders; 2 new defects found and fixed; no independent penetration test exists |
| Authentication | **PENDING_CONFIGURATION**; real provider **NOT_VALIDATED_WITH_REAL_IDENTITY_PROVIDER** | no provider configured; no real sign-in took place |
| Docker | **PENDING_DOCKER** | no container runtime on this machine; no build is claimed; a HIGH deployment defect found statically (no writable data volume) |
| Tenant isolation | **PARTIAL** (release-gate condition PASS) | enforced at the service boundary; a cross-tenant lost update on the shared name file found and fixed; not tested with a real provider |
| Analytics | **PASS on synthetic data** | no analytics code changed; all integrated tests pass; real-world accuracy NOT_EVALUATED_NO_ELIGIBLE_DATA |
| AI Coach | **PARTIAL** | 110 answers, 0 unsupported numbers, 0 false availability claims; **the real language-model path is NOT_VALIDATED** (no model text reached the screen) |
| Model governance | **PENDING_OWNER_ACTION** | 0 of 15 approved; 9 checkpoints re-hashed and matching; 3 core models REPLACEMENT_REQUIRED |
| Dataset governance | **PENDING_OWNER_ACTION** | counts confirmed against the per-file manifests; nothing approved |
| Legal and consent | **BLOCKED_EXTERNAL_DEPENDENCY** | review pack and workflows prepared; 0 consent declarations; no legal review |
| Commercial release | **COMMERCIAL_RELEASE_BLOCKED** | release gate RELEASE_BLOCKED, 2 of 15 conditions pass |

The contact release flag is unchanged (INTEGRATED_DISABLED). No model was trained, enabled or
packaged. No restricted media was opened: the guard recorded 0 refused attempts in the final
regression. The 25 refusals in the outside-runner pass were attempts the guard blocked before
any byte was read.

## 2. Workstreams

| # | Workstream | Status | Implemented | Tested | Remaining blockers | Risk |
| --- | --- | --- | --- | --- | --- | --- |
| A | Owner decisions | **PENDING_OWNER_ACTION** | 29-row register (round-004 IDs kept; 1f and 18 to 23 added); 10 decision-ready patches and a hash-guarded apply/revert tool | every patch applied, reverted byte-exact and tamper-refused on a scratch copy; tests run before and after | your decisions | — |
| B | Security validation | PARTIAL / PENDING_EXTERNAL_SECURITY_REVIEW | name-store write lock (R15); failure detail kept server-side (R16); 13 new tests; threat model, penetration-test package, remediation register R1 to R23 | 178/0 in the final run; probe 0/182 | independent tester; R17 to R23 owner items | MEDIUM |
| C | Identity provider | PENDING_CONFIGURATION | comparison of the two supported routes; configuration contract; real sign-in checklist the gate enforces | app-side checks with stand-ins only (74/0) | provider choice and configuration (decision 7) | HIGH for release |
| D | Docker | PENDING_DOCKER | environment audit; build procedure; build-context audit (ACCEPTED, 441 files, no footage, weights, data, secrets or tests); static container review; lock-file vulnerability scan | context validator; `pip-audit` (OSV) on the runtime lock: **60 advisories in certifi, pillow, urllib3** | a Docker machine (decision 8); decisions 19, 15a, 21 | HIGH for release |
| E | Infrastructure | PARTIAL | performance baseline on the RTX 3060; resource-limit options from measurements; backup and recovery plan; reliability probes | 4 measured runs; 4 failure probes | values (15a), policy and restore test (15b); a job queue (R23) | MEDIUM |
| F | Model and dataset provenance | PENDING_OWNER_ACTION | model matrix (15) and dataset matrix (22 collections), evidence gaps, approval checklists | checkpoint hashes re-verified; counts reconciled from manifests; files stat-checked, never opened | approvals with evidence (decision 14) | — |
| G | Legal and first-party footage | BLOCKED_EXTERNAL_DEPENDENCY | legal review pack; recording protocol; consent workflow; annotation protocol; real-footage gate mapping | the gate refuses an unknown video for every use (exit 1); 0 cleared for evaluation | lawyer, rights reviewer, consent, annotators, approver | — |
| H | Analytics regression | PASS (synthetic) | no change | full regression VALID_PASS; outside modules identical to round 004 | real footage | LOW |
| I | Release gate | RELEASE_BLOCKED (working as intended) | 15 independent conditions; refuses development builds, mock providers, synthetic video, registry presence and automated tests as evidence | 12 tests (6 new) | every PENDING condition | — |

Detailed reports: `ROUND005_*` in `reports/` (§10).

## 3. What was found and fixed (code changes this round)

| # | Finding | Severity | Fix | Evidence |
| --- | --- | --- | --- | --- |
| R15 | Two simultaneous renames of the shared display-name file lost one, in 20 of 20 trials with 2 writers, mostly silently; one tenant's rename could erase another's | MEDIUM | writes serialised in the guard (`streamlit_app/security/guard.py`), which covers every enforced (multi-user) process; root fix for your file is P07 | `test_security_round005` 02 and 03 fail without the lock and pass with it |
| R16 | A failed analysis showed the raw exception and 25 log lines (stack traces, server paths) to the user | LOW | in enforced processes: code, a plain sentence and a reference on the page; detail to the server log (`views/shots.py`) | `test_security_round005` 07 |
| — | The release gate had 8 conditions | — | 15, with stricter evidence rules (`scripts/production_release_gate.py`) | `test_production_release_gate` 07 to 12 |

Found and **not** fixed, because each needs your decision:

| # | Finding | Severity | Prepared |
| --- | --- | --- | --- |
| R17 | The production container has no writable volume for `/app/outputs`. As configured, it cannot store uploads or analyses (static; not run) | HIGH | P08, decision 19 |
| R18 | ADMIN has exactly the OWNER permission set | LOW to MEDIUM | decision 20 |
| — | 3 runtime dependencies carry 60 published advisories | — | P10, decision 21 |
| R21 to R23 | orphan partial records, an uncoded storage error, runs lost on restart | LOW to MEDIUM | proposals |

## 4. Test evidence

| Stage | Result |
| --- | --- |
| 1. Syntax and import | every Python file changed or created this round compiles; the changed modules import |
| 2 to 11. Full regression | `readiness005_RUN_20261118T173756`, started after the last code edit: **VALID_PASS**, 125 of 125 modules, **4,086 passed, 4 failed**. The 4 are the known baseline failures (`test_bfmd_contact_recall` 24, `test_rally_segmentation` 48, `test_stroke_inference` causal-safe, `test_stroke_model_training` 11). **0 new failures**, 0 skips reported. The restricted-video guard covered 213 processes with 0 refused attempts. The run is recorded as the current run |
| Stage views of that run | security 112/0, authentication 47/0, tenant isolation 69/0, upload concurrency 38/0, analytics 2,307/4 (the baseline 4), Coach 47/0, dashboard 187/0, PDF and export 14/0, release gate 52/0 (`ROUND005_FULL_TEST_RESULTS.json`) |
| Security record (12 modules) | 178 passed, 0 failed; hostile-value probe 0 injections in 182 renders, rerun after the last UI edit |
| 12. External modules (46, outside the runner) | 2,185 passed, 29 failed, **identical to round 004**; 0 new; the 19 failing modules are pre-existing or the guard's refusal to open real video (`ROUND005_EXTERNAL_TEST_RECONCILIATION.md`) |
| 13. Release gate | RELEASE_BLOCKED, 2 of 15 pass (`ROUND005_RELEASE_GATE_RESULTS.json`) |
| Owner patches | 10 of 10: apply, exact revert, tamper refused (`ROUND005_OWNER_PATCH_VALIDATION.json`) |
| Coach benchmark | 110 answers; 0 errors, 0 unsupported numbers, 0 false availability; rally count 8 = 8; model text shown 0 of 13 |
| Shared state | 63 watched files hashed around every run, benchmark, probe and measurement: unchanged except the deliberate packaging-manifest regeneration; `SHOT_LABEL_TAXONOMY.json` equals HEAD; the audit log is unchanged at 62 lines; the live analysis store is unchanged (36 records) |

No test was weakened, deleted or skipped. One test condition changed meaning: the gate's
`authentication` condition now means "configured". The real sign-in became its own required
condition, so the gate as a whole is not weaker (`ROUND005_RELEASE_GATE_AUDIT.md`).

## 5. Measurements (development machine; synthetic clips)

- **Speed:** one analysis runs at 0.11× real time (3.3 frames/s); 1080p costs the same as 720p.
- **Bottleneck:** shuttle detection takes 207 of 281 ms per frame.
- **Per analysis:** GPU memory about 2.4 GB, RAM about 2.5 GB, about 13 CPU cores busy.
- **Concurrency:** two analyses at once gave no extra throughput.
- **Timeout:** the 3,600 s analysis timeout limits videos to about 6.5 minutes.

Details: `ROUND005_PERFORMANCE_BASELINE.md`.

## 6. Owner decisions still required

All 29 rows of `ROUND005_OWNER_DECISION_REGISTER.md` are pending; none was made for you.

| ID | Exact action |
| --- | --- |
| 1a, 1b, 1c, 1f | keep or reject round 004's edits to `event_report_service.py`, `views/players.py`, `views/overview.py` (reject: P09) |
| 1d | label every distance and speed tile (P01) or not |
| 1e | enforce the video signature on local uploads (P02, 2 tests to update) or not |
| 2 | blank the legacy `player_id` for uncertain hitters (P03, 4 tests to review) or keep it |
| 3 | choose the player label wording |
| 4 | keep boundary-only enforcement, or add checks inside `pipeline_service.py` (after committing your changes) |
| 5 | approve P04 and re-freeze `src/unified_pipeline.py`'s recorded hashes, or leave the timing defect |
| 6 | accept or reword the O20 sentence |
| 7 | choose the sign-in route and provider; name who maintains the role file; configure it |
| 8 | provide a machine with Docker |
| 9 to 13 | engage a lawyer; name a rights reviewer, two annotators and a dataset approver; collect consent |
| 14 | approve, scope or refuse each model and dataset with evidence |
| 15a | choose CPU and memory limits (P05 makes them required) and write `config/production_resource_limits.json` |
| 15b | choose RPO, RTO and retention; run and record a restore test |
| 16 | add the hitter split to the match report (P06) or not |
| 17 | keep the research apps out of shared deployments, or give them a tenant model |
| 18 | add the name-store lock inside `player_display_service.py` (P07) |
| 19 | add the container data volume (P08) |
| 20 | decide whether ADMIN may manage users |
| 21 | upgrade certifi, pillow and urllib3 (P10), then rerun the full regression |
| 22, 23 | gate the developer toggle by role; per-tenant upload storage |

## 7. External dependencies

| Dependency | Status | Unblocks |
| --- | --- | --- |
| Identity provider | not configured | `authentication`, `real_authentication` |
| Docker-enabled machine | none | `deployment`, `container_security`, `dependencies`; R17 verification |
| Independent security tester | none | `external_penetration_test` |
| Lawyer / legal reviewer | none | consent form, retention, commercial use, model and dataset questions |
| Rights reviewer | none | footage clearance |
| Dataset approver | none | `datasets` |
| Annotators (two) and an adjudicator | none | labelled first-party data |
| Participant consent | 0 declarations | `rights_and_consent`, `real_footage_evaluation` |

## 8. Legal and licensing blockers

- **Models: 0 of 15 approved.**
  - Contact and stroke models were trained on BFMD (BWF TV broadcast; LICENSE_BLOCKED).
  - The court model was partly trained on broadcast frames.
  - Person, racket and shuttle detectors use Roboflow sets whose live licence and frame origins
    are unconfirmed.
  - ViTPose, Qwen and EasyOCR have upstream terms that are not reviewed.
- **Datasets** (confirmed against the per-file manifests):

  | Category | Files |
  | --- | --- |
  | Need legal review | 131,753 |
  | Research-only | 14,663 |
  | Restricted broadcast | 11,435 |
  | Unknown provenance | 3,125 |
  | Licensed, but no approval record | 8,314 |

  One collection record disagrees with its manifest by 16 files, a record-keeping item for the
  owner.
- **First-party data:** no consent, no reviewer, no approved annotation contract.
- **Dependencies:** 60 published advisories in 3 runtime packages.

No consent, rights, licence, ownership, reviewer or approval record was created or changed.

## 9. Git and preservation

| Item | Value |
| --- | --- |
| HEAD / branch | `d516b481483891e650677688f77f74cbfb2548a5` / `main`, unchanged |
| Staged files | none |
| Stashes | none |
| Working tree at the start | 452 uncommitted files (84 modified, 368 untracked), each recorded with hash, line endings, mode and mtime in `outputs/stroke_classification/rollback/production_readiness_005_20261118/uncommitted_files_before.json` |
| Working tree now | 84 tracked files modified (the same set), untracked files 433 |
| Files this round modified | 10, each backed up byte-exact before the first write |
| Of those, your files | 1: `scripts/contact_stroke_tests.py` (one module appended to the runner list) |
| Files created | the round-005 reports, the owner patches, two scripts, one test module |
| Files deleted | none |
| Hash-pinned files | unchanged (`src/unified_pipeline.py`, `contact_stroke_service.py`, `SHOT_LABEL_TAXONOMY.json` and the rest of the rollback tool's pin list) |
| Registries and consent / rights records | unchanged |
| Owner patches applied | none |
| Regenerated without a pre-round copy | `evaluation/results/hostile_value_probe.json` (generated probe output, untracked): its round-004 content (the same counts, measured 12:36) cannot be restored byte-exact, and is reproduced by rerunning the probe. Round 004's own `restore.sh` therefore stops on that file by design |
| Rollback | drilled on scratch copies (`ROUND005_ROLLBACK_REPORT.md`): exact restore, line endings and permissions preserved, created files removed; a tampered copy of your `scripts/contact_stroke_tests.py` stopped the restore with nothing changed. The final drill runs after this report and is recorded there |

## 10. Deliverables

Each was written from evidence. None is an empty placeholder.

| Workstream | Reports |
| --- | --- |
| A | `ROUND005_OWNER_DECISION_REGISTER.md`, `_SUMMARY.md`, `_PATCH_CATALOG.md`, `_PATCH_VALIDATION.json` (patches in `reports/round005_owner_patches/`) |
| B | `ROUND005_SECURITY_REVALIDATION.md`, `_THREAT_MODEL.md`, `_PENETRATION_TEST_PLAN.md`, `_SECURITY_REMEDIATION_REGISTER.json` (also `_SECURITY_TEST_RESULTS.json`, read by the gate) |
| C | `ROUND005_IDENTITY_PROVIDER_COMPARISON.md`, `_AUTH_CONFIGURATION_GUIDE.md`, `_AUTHENTICATION_VALIDATION.md`, `_AUTH_TEST_RESULTS.json` |
| D | `ROUND005_DOCKER_ENVIRONMENT_AUDIT.md`, `_DOCKER_BUILD_REPORT.md`, `_IMAGE_CONTENT_AUDIT.json` (the build context; no image exists), `_CONTAINER_SECURITY_REPORT.md`, `_DEPENDENCY_SCAN.json` |
| E | `ROUND005_PERFORMANCE_BASELINE.md`, `_RESOURCE_LIMIT_PROPOSAL.md`, `_BACKUP_AND_RECOVERY_PLAN.md`, `_MULTIUSER_RELIABILITY.md` |
| F | `ROUND005_MODEL_PROVENANCE_AUDIT.md`, `_MODEL_APPROVAL_MATRIX.csv`, `_DATASET_PROVENANCE_AUDIT.md`, `_DATASET_APPROVAL_MATRIX.csv`, `_LICENSING_EVIDENCE_GAPS.md` |
| G | `ROUND005_LEGAL_REVIEW_PACK.md`, `_FIRST_PARTY_RECORDING_PROTOCOL.md`, `_CONSENT_WORKFLOW_SPEC.md`, `_ANNOTATION_QUALITY_PROTOCOL.md`, `_REAL_FOOTAGE_GATE.md` |
| H | `ROUND005_ANALYTICS_REGRESSION.md`, `_COACH_VALIDATION.md` (with `_COACH_BENCHMARK.json`), `_FULL_TEST_RESULTS.json`, `_EXTERNAL_TEST_RECONCILIATION.md` |
| I | `ROUND005_RELEASE_GATE_AUDIT.md`, `_RELEASE_GATE_RESULTS.json` |
| Change control | `ROUND005_CHANGE_MANIFEST.json`, `_FILE_HASH_AUDIT.json`, `_ROLLBACK_REPORT.md` (generated last) |

## 11. Final release status

**COMMERCIAL_RELEASE_BLOCKED.** The release gate is RELEASE_BLOCKED, with 13 of 15 conditions
pending outside action. Production readiness is not declared.
