# Production hardening: final report

For the project owner and engineers. Date: 2026-11-14. Task
BADMINTON-PRODUCTION-HARDENING-002. Commit `d516b481` plus uncommitted changes; nothing was
committed or pushed. Evidence labels: every analytics number below is **SYNTHETIC_ONLY**;
real-world accuracy is **NOT_EVALUATED_NO_ELIGIBLE_DATA**.

## 1. Verdict

The round built the security boundary and the analytics corrections, and tested them. It did
not make the product ready for a shared deployment or for commercial release. Four things are
still yours to do before any second user touches it: apply three small patches to files that
hold your uncommitted work, configure a real identity provider, build and test the container,
and close the listed authorisation gaps.

Nothing was enabled. No model was approved, trained or downloaded. No rights, consent or
licensing record, checkpoint or dataset was changed. `INTEGRATED_DISABLED`,
`COMMERCIAL_RELEASE_BLOCKED` and `NOT_CLEARED` stand.

## 2. Status

| Status | Value | Basis |
| --- | --- | --- |
| SECURITY_INVENTORY_COMPLETE | YES | `SECURITY_TEST_REPORT.md` section 5; `evaluation/results/html_sink_audit.json` |
| XSS_REMEDIATION_COMPLETE | PARTIAL | 0 open sinks in editable files; 3 exploitable values remain in 2 owner-held files (patches ready) |
| UPLOAD_ISOLATION_COMPLETE | PARTIAL | fixed through `secure_app.py`; the single-user path needs owner patch 03 |
| AUTHENTICATION_IMPLEMENTED | PARTIAL | fail-closed boundary, tested; never exercised with a real provider |
| AUTHENTICATION_PROVIDER_CONFIGURED | PENDING_CONFIGURATION | `AUTH_PROVIDER_CONFIGURATION_REQUIRED` |
| AUTHORIZATION_IMPLEMENTED | PARTIAL | server-side, in front of the storage functions, only when started through `secure_app.py`; two permissions unchecked at their functions |
| TENANT_ISOLATION_VERIFIED | PARTIAL | verified for list, load, frames, uploads and runs; name, scoreboard and report stores covered only indirectly |
| SECURE_DEPLOYMENT_CONFIGURED | PARTIAL | configuration written and statically checked; no image built, nothing run |
| CANONICAL_RALLY_IMPLEMENTED | PARTIAL | every dashboard page reads one source; two coach services do not |
| HITTER_ATTRIBUTION_REMEDIATED | PARTIAL | module and synthetic benchmark; not wired (the service is hash-pinned) |
| DOUBLES_IDENTITY_REMEDIATED | PARTIAL | uncertainty is flagged, not corrected; not wired |
| MOVEMENT_METRICS_REMEDIATED | PARTIAL | no estimator met all four pre-set criteria; nothing switched on |
| PLAYER_IDENTITY_NORMALIZED | PARTIAL | one naming module and tests; page labels unchanged (owner decision) |
| AI_COACH_REMEDIATED | PARTIAL | routing fixed, capability registry added; 6 of 13 question families unsupported by the records |
| SHUTTLE_PERFORMANCE_PROFILED | YES | `PIPELINE_PROFILING_REPORT.md` |
| PIPELINE_OPTIMIZATION_COMPLETE | NO | no candidate was worth applying; speed unchanged |
| MEMORY_STABILITY_VERIFIED | YES | one process, one short video, ten runs; no long-video or multi-user case |
| FIRST_PARTY_RECORDING_GUIDE_COMPLETE | YES | document |
| CONSENT_WORKFLOW_COMPLETE | YES | document; **legal review outstanding**; never executed |
| ANNOTATION_GUIDELINES_COMPLETE | YES | document; untested on real footage |
| TWO_ANNOTATOR_WORKFLOW_COMPLETE | YES | procedure and agreement code; never executed |
| DATASET_SPLIT_POLICY_COMPLETE | YES | document and leakage checks |
| FOCUSED_TESTS_PASS | YES | 171 new tests in 11 modules |
| FULL_REGRESSION_PASS | YES | `hardening2_RUN_20261114T142751`: 108/108 modules, 3,835 passed, 4 baseline failures, 0 new |
| ROLLBACK_VERIFIED | YES | drill on a scratch copy: 61 of 61 modified files restored to their original hashes, 85 of 85 created files removed; a tampered copy stops and deletes nothing. Not run on the live tree |
| INTEGRATED_DISABLED | YES | record check on the final run |
| COMMERCIAL_RELEASE_BLOCKED | YES | unchanged |

## 3. The 24 questions

Test identifiers are `module` + test number. Reports are in `reports/`.

**1. Which vulnerabilities were fixed?** Of 11 found: fixed are HTML injection through the
shared dashboard components, HTML injection through the coach's live question, any user
analysing any server file path (now OWNER and ADMIN only), and the container starting the app
with no gate (configuration only). Fixed only through the multi-user entry: simultaneous
uploads overwriting each other. Built but not complete: authentication (no provider) and
ownership of stored analyses (gaps). Open: two injection points in owner-held files, CSV
formula injection, remote content through a stored name in plain Markdown.
Evidence: `SECURITY_TEST_REPORT.md` section 5.

**2. Were all 54 XSS locations reviewed?** Yes, and the count is larger than the brief's: 286
calls carrying 355 values in 56 files. 106 encoded at the sink, 96 built by an encoding
builder, 117 static, 23 reviewed and exempted with a recorded reason, 3 literals, 10 in
owner-held files. Of those 10, 3 values are exploitable (`views/players.py:163`,
`dashboard/app.py:139-142`). Evidence: `SECURITY_XSS_REMEDIATION.md`,
`evaluation/security/html_sink_review.json`; `test_output_safety` 01-16 (tests 14 and 15 fail on
a new unencoded sink or a stale exemption). The payloads `<script>alert(1)</script>`,
`<img src=x onerror=alert(1)>` and `<svg onload=alert(1)>` are tested as strings; no browser
was driven.

**3. Are concurrent uploads safe?** Through `secure_app.py`: yes, 2 of 2, 4 of 4 and 8 of 8
arrive intact. Through the existing function: no, 0 intact at 2, 4 and 8 users, until patch 03
is applied. Evidence: `evaluation/results/upload_collision.json`; `test_upload_isolation`
01-17; `UPLOAD_ISOLATION_AND_CONCURRENCY.md`. Threads in one process only.

**4. Is authentication genuinely enforced?** Through `secure_app.py`: yes, and with no
configuration the page shows only a closed message. Through `run_coach_dashboard.py` or
`run_dashboard.py`: no; those are single-user launchers bound to 127.0.0.1. No real provider
has been connected, so sign-in has never been exercised end to end.
Evidence: `test_access_control` 01-10, 23, 25.

**5. Can one user access another user's data?** Through the functions the pages use, started
through `secure_app.py`: no (`test_access_control` 11, 12, 14, 15, 16; a foreign id returns
exactly what a missing id returns). Not verified: the display-name store, the scoreboard
store, slot documents and report downloads, which are reached only after an analysis loads
through the guard. Historical analyses have no owner and are visible to OWNER and ADMIN only;
ownership was not guessed. Evidence: `TENANT_ISOLATION_REPORT.md` section 5.

**6. Are database and download permissions enforced?** There is no database; analyses are
files. Listing, loading and frame reads are enforced. "Export reports" and "Edit match
metadata" are defined permissions that are not checked at their own functions: a VIEWER who
can load an analysis can download its report and rename its players.
Evidence: `AUTHENTICATION_AND_AUTHORIZATION_AUDIT.md` section 6.

**7. Is network exposure secure?** Not established. The configuration puts the app on an
internal network behind a proxy that authenticates, strips client-supplied identity headers
and adds a shared secret. It was checked statically (`test_secure_deployment` 01-14). No image
was built and nothing was run, because Docker is not available here. The older dashboard
(8501) and the annotation apps (8530-8538) have no gate and must stay local.
Evidence: `SECURE_DEPLOYMENT_ARCHITECTURE.md`.

**8. Do all pages report identical rally counts?** All dashboard pages: yes, on the synthetic
analysis (8 everywhere, no false zero). Two coach services still read the pipeline's rally
layer alone and say "not available" where the pages show a count; they never show a different
number. Evidence: `test_canonical_rallies` 13, 14, 12;
`evaluation/results/history/dashboard_views-20261113T063448Z-8ac6a6.json`;
`CANONICAL_RALLY_DATA_REMEDIATION.md` section 6.

**9. Does hitter attribution work after a missed contact?** In the new module, on 90 synthetic
rallies: accuracy after a missed contact goes from 0.695 to 0.936 on the 71% of hits it
commits to, and it answers `HITTER_UNKNOWN` for the rest (wrong answers 40 to 6). It is not
wired into the product, because the service that would call it is hash-pinned.
Evidence: `evaluation/results/side_evidence.json`; `test_side_evidence` 01-16;
`HITTER_ATTRIBUTION_REMEDIATION.md`.

**10. Is doubles identity stable?** No. Swaps during partner occlusion are not corrected; no
evidence in the pipeline can correct them without re-identification. The new layer marks the
doubtful frames: silently wrong slot-frames fall from 1,304 to 9 in the overlap scenario, at
the cost of flagging about a third of clean crossings. Not wired.
Evidence: `evaluation/results/doubles_slot_certainty.json`; `test_doubles_slot_certainty`
01-13; `DOUBLES_IDENTITY_REMEDIATION.md`.

**11. Are movement metrics still inflated?** Yes, in the product: nothing was switched on. The
raw path overstates distance by 57% to 267% on the synthetic paths and reports 80 m for a
player standing still for 10 s. Evidence: `MOVEMENT_METRICS_REMEDIATION.md`.

**12. Is the smoother more accurate than the raw data?** On synthetic paths, much: the best
estimator is within 1.0% to 3.2% of true distance. But none met all four criteria set before
the benchmark: one reports 3.25 m for a still player, and the variant that fixes that
understates a clean path by 6.1%. So none is recommended as it stands.
Evidence: `evaluation/results/movement_smoothing.json`; `test_movement_smoothing` 01-15.

**13. Is player naming consistent?** No. "Player 1" (slot, near side) and "PLAYER_01" (court
half, far side) are different numbering spaces, and in singles PLAYER_01 is Player 2. A naming
module and tests now state the mapping; the page labels were left alone because the wording is
your decision (three options in the report).
Evidence: `test_player_naming` 01-10; `PLAYER_IDENTITY_NAMING.md`.

**14. Which coach question types are supported?** Of 13 families: 5 supported (among them
movement and distance, rally statistics, and data availability), 2 partial (comparison of two
players, court zones), 6 unsupported because no record observes them (anything about score,
winner or outcome among them). Unsupported questions are refused, not answered with a nearby
number. On 24 questions: 0 unsupported numbers of 252, 12 refusals, model text shown 0 of 24,
median 7.7 s. Evidence: `streamlit_app/services/ai_coach/capabilities.py`;
`evaluation/results/history/ai_coach-20261112T182338Z-e180fd.json`; `test_coach_capabilities`
01-09; `AI_COACH_REMEDIATION.md`.

**15. How much did shuttle detection improve?** It did not. Speed is unchanged at 3.4 frames
per second. The shuttle stage is 204.8 ms per frame (69.8% of the run), and 93% of that is the
model's forward pass over 9 tiles. The best safe candidate saves 5.1% of the stage at twice
the GPU memory. Evidence: `evaluation/results/shuttle_profile.json`;
`PERFORMANCE_OPTIMIZATION_REPORT.md`.

**16. Was quality reduced?** No. No production default changed, so detection output is
unchanged. Candidates that would change output were measured and not applied.

**17. Is memory stable?** Over ten consecutive analyses of one short video in one process:
yes. GPU memory identical after every run, process memory 2,298 to 2,326 MB with no trend,
handles and open files flat. Not tested: long videos, several users at once.
Evidence: `evaluation/results/memory_stability_raw.json`; `PIPELINE_PROFILING_REPORT.md`
section 4.

**18. Is the consent process ready?** As a document and as gates in code, yes. It has not been
reviewed by a lawyer, and it has never been used: there is no consent record and none was
created. Evidence: `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md`;
`test_data_readiness` 01-20.

**19. Can annotation be done by two annotators?** The procedure, the agreement measures and the
adjudication rules exist and are tested on synthetic labels. No annotator has been assigned and
nothing has been annotated under it.
Evidence: `docs/data_collection/ANNOTATION_ADJUDICATION_WORKFLOW.md`;
`evaluation/data_readiness/agreement.py`.

**20. Did the full regression pass?** Yes: `hardening2_RUN_20261114T142751`, VALID_PASS,
108 of 108 modules, 3,835 passed, 4 failed (the same 4 as the baseline), 0 new, not
interrupted. Separately, 27 existing modules that the runner does not run were run by hand:
18 failures that also fail on the pre-round code, and 2 new ones that this round caused and
then removed by reverting two service edits. CI was not run.
Evidence: `FULL_REGRESSION_REPORT.md`; `<run>/outside_runner_modules.json`.

**21. Were existing user changes preserved?** Yes, with one disclosed exception. Of the 23
tracked files you had modified, 22 are byte-identical in `git diff` to the copy taken at the
start. `scripts/contact_stroke_tests.py` was edited: 11 test modules appended to the runner's
list, nothing of yours altered. Evidence: `PRODUCTION_HARDENING_ROLLBACK.md` (owner-files
table); `OWNER_PATCH_REQUIRED.md` sections 3 and 4.

**22. Is rollback verified?** Yes, by a drill on a scratch copy, not on the live tree:
`restore.sh` exited 0, restored 61 of 61 modified files to their original SHA-256 and removed
85 of 85 created files; a second copy with one file edited afterwards stopped with HASH
MISMATCH and deleted nothing. Three backups were reconstructed, not taken beforehand:
`packaging/PACKAGING_MANIFEST.json` and `evaluation/benchmarks/ai_coach.py` (both match hashes
recorded last round) and `.dockerignore` (not hash-proven; it is a generated file).
Evidence: `PRODUCTION_HARDENING_ROLLBACK.md` section 2;
`outputs/stroke_classification/rollback/production_hardening_20261112/restore.sh`.

**23. What still prevents real-world validation?** There is no eligible footage. No first-party
recording exists with consent records and ground truth, no annotator is assigned, and every
video on disk is restricted or has no rights record. Every accuracy figure in this round is
synthetic.

**24. What still prevents commercial release?** Unchanged from the release-readiness round: 0
of 7 core models are approved for commercial use, licensing is NOT_CLEARED, and there is no
real-world accuracy evidence. Added by this round's findings: no configured identity provider,
no built or tested container, open authorisation gaps, three unapplied patches, and no
dependency scan, static analysis or independent security review.

## 4. What you need to do

| # | Action | Where |
| --- | --- | --- |
| 1 | Apply the three patches (two injection fixes, one upload fix); each passes `git apply --check` | `reports/owner_patches/`, `OWNER_PATCH_REQUIRED.md` section 1 |
| 2 | Decide whether the two tests that pin `RLY.summary(` may be updated, so the coach services can read the canonical rally set | `CANONICAL_RALLY_DATA_REMEDIATION.md` section 6 |
| 3 | Supply an identity provider, a proxy secret and a role mapping | `AUTHENTICATION_AND_AUTHORIZATION_AUDIT.md` section 7 |
| 4 | Build the image on a machine with Docker and run the checklist | `SECURE_DEPLOYMENT_ARCHITECTURE.md` section 6 |
| 5 | Decide the player label wording (options A, B, C) | `PLAYER_IDENTITY_NAMING.md` |
| 6 | Decide whether to wire the hitter and doubles layers (needs a re-freeze of pinned files) | `OWNER_PATCH_REQUIRED.md` sections 2.3, 2.4 |
| 7 | Have the consent workflow reviewed by a lawyer before any recording | `docs/data_collection/CONSENT_AND_RIGHTS_WORKFLOW.md` |
| 8 | Approve or change the provisional performance targets (`TARGET_PENDING_OWNER_APPROVAL`) | `PERFORMANCE_OPTIMIZATION_REPORT.md` |

## 5. Disclosures

- One file holding your uncommitted changes was edited (`scripts/contact_stroke_tests.py`,
  additions only).
- Two service edits were made and then reverted after they broke two existing tests outside
  the runner. The first full regression did not catch this, because the runner does not
  include those suites.
- New findings this round: the coach says court position is unavailable while coverage is
  shown for Player 2 (O20); about 15 CPU cores are busy during one analysis (not
  investigated); the online stroke checkpoint was fitted with a 30-frame window and the build
  uses 15 (cause of O6; the loader's refusal is correct).
- Tests wrote 62 denial records to `outputs/access/audit.jsonl` before the access tests were
  isolated. `outputs/player_names.json` was rewritten by an existing test; it is `{}` now and
  was `{}` at the two earlier recorded checks, but it was not backed up first.
- Not run: CI, a browser, a real identity provider, a container build, `bandit`, `pip-audit`.

## 6. Reports

`PRODUCTION_HARDENING_EXECUTIVE_SUMMARY`, `SECURITY_XSS_REMEDIATION`,
`UPLOAD_ISOLATION_AND_CONCURRENCY`, `AUTHENTICATION_AND_AUTHORIZATION_AUDIT`,
`TENANT_ISOLATION_REPORT`, `SECURE_DEPLOYMENT_ARCHITECTURE`,
`CANONICAL_RALLY_DATA_REMEDIATION`, `HITTER_ATTRIBUTION_REMEDIATION`,
`DOUBLES_IDENTITY_REMEDIATION`, `MOVEMENT_METRICS_REMEDIATION`, `PLAYER_IDENTITY_NAMING`,
`AI_COACH_REMEDIATION`, `STROKE_AND_SCOREBOARD_REMEDIATION`, `PIPELINE_PROFILING_REPORT`,
`PERFORMANCE_OPTIMIZATION_REPORT`, `FIRST_PARTY_DATA_READINESS`, `SECURITY_TEST_REPORT`,
`FULL_REGRESSION_REPORT`, `PRODUCTION_HARDENING_ROLLBACK`, `OWNER_PATCH_REQUIRED`, and this
report. Benchmarks and their results are under `evaluation/` (`security`, `concurrency`,
`movement`, `attribution`, `doubles`, `performance`, `data_readiness`, with results in
`evaluation/results/`). No `evaluation/analytics/` folder was created: the rally and coach
benchmarks already live in `evaluation/benchmarks/`.
