# Production readiness 003: executive summary

For the project owner. Date: 2026-11-17. Round BADMINTON-PRODUCTION-READINESS-003 (2026-11-15 to
2026-11-17). Full detail: `BADMINTON_PRODUCTION_READINESS_003_FINAL.md`.

**The project stays INTEGRATED_DISABLED and COMMERCIAL_RELEASE_BLOCKED.** No model, dataset,
rights record, consent record, production flag or hash-pinned file was changed. Nothing was
committed or pushed (HEAD `d516b48`).

## What is now done

- **Security.** The three remaining HTML-injection points are fixed, plus a fourth found in the
  player card. A hostile stored name reaches no HTML output on any of the 25 dashboard pages.
- **Uploads.** The single-user and multi-user paths both use one isolated upload service. 8
  simultaneous uploads arrive intact; before this round, none did.
  - A pre-existing Windows race between identical uploads was also fixed: 2 of 480 uploads
    failed before, 0 of 1,600 after.
- **Authorization.** Player renaming, scoreboard records and every download are now checked on
  the server, in addition to videos, analyses and runs.
- **Rallies.** There is one canonical rally record (schema `canonical_rally/2`), and both Coach
  services now read it.
- **Hitter attribution.** It is wired into the real path. Every contact now carries CONFIRMED,
  INFERRED, UNCERTAIN or HITTER_UNKNOWN.
- **Doubles.** Possible identity swaps are flagged from the real tracker output. Nothing is ever
  swapped silently.
- **Movement.** Distance and speed are labelled experimental wherever the Coach and the analytics
  pillar show them.
- **AI Coach.** All 13 question families are documented in `config/coach_capability_registry.json`.
  The 6 unsupported families each get a stated answer instead of unrelated numbers.
  - The benchmark found 0 unsupported numbers in 24 answers.
- **First-party data.**
  - Ready: a legal review pack, recording checklists for singles and doubles, a consent
    template, a two-annotator workflow in code, and split leakage checks.
  - Not created: no consent record, no approval and no footage.

## Evidence

| Check | Result |
| --- | --- |
| Full regression `readiness003c_RUN_20261116T212520` | **VALID_PASS**: 117/117 modules, 3,987 passed, 4 failures (the 4 baseline failures), 0 new |
| New tests | 9 modules, 152 tests, all pass |
| 46 test modules outside the runner | 31 clean; 27 failures in 15 modules, every one of which fails identically without this round's changes; 0 new |
| Earlier runs this round | 2 failed runs, recorded and never made current; both causes fixed in code, no test changed to pass |
| Your 23 files with uncommitted work | 19 untouched; 4 edited and backed up (patches 01 and 02, the upload block that replaces patch 03, the test runner list) |
| Rollback | `PRODUCTION_READINESS_003_ROLLBACK.md`; restore drill on a scratch copy |

## What is still blocked, and why

| Blocker | Needs |
| --- | --- |
| No real sign-in has ever happened (AUTH_PROVIDER_CONFIGURED = PENDING_CONFIGURATION) | your identity provider's details and credentials |
| The container image has never been built (PENDING_DOCKER) | Docker on a build machine |
| Access checks exist only when the app starts through `secure_app.py` | your decision on putting checks inside `pipeline_service.py` (item 2.1) |
| Hitter, doubles and movement labels do not reach the PDF report, the Players page or Overview | your approval of proposals N1 to N5 (your files) |
| No real-footage accuracy for anything | first-party footage with consent, and a legal review of the pack |
