# Round 005 rollback

For whoever needs to undo BADMINTON-PRODUCTION-READINESS-005. Nothing was committed or
pushed (HEAD `d516b48`), so this record, not Git, restores the round.

## 1. How to undo

```sh
sh outputs/stroke_classification/rollback/production_readiness_005_20261118/restore.sh <repository root>
```

- Step 0 checks **every** affected file against the hash this record holds before
  anything is written. One file edited after this record stops the whole restore
  with `HASH MISMATCH`, and nothing is restored or deleted.
- Step 1 copies the 10 byte-exact backups back and verifies each original SHA-256.
- Step 2 removes the 66 files this round created.
- Regression run folders are evidence and stay unless `REMOVE_RUN_RECORDS=1`.
- Undo rounds newest first: this one, then round 004 (`ROUND004_ROLLBACK_REPORT.md`).
  Round 004's own restore stops on the files this round changed, by design.
- This report (`reports/ROUND005_ROLLBACK_REPORT.md`) is written after the hashes and is not removed by the script.

## 2. Drill

**ROLLBACK_VERIFIED.** On a scratch copy of the 76 affected files, `restore.sh` exited 0: 10 of 10 modified files restored to their original SHA-256 (line endings preserved in 10), 66 of 66 created files removed, file permissions preserved in 10. On a second copy with `scripts/contact_stroke_tests.py` edited after the record, the preflight stopped with HASH MISMATCH (exit 1) and every file was left exactly as it was: yes.

The drill ran on scratch copies. The live tree was not rolled back.

## 3. Owner files (23)

| File | This round |
| --- | --- |
| `run_coach_dashboard.py` | not touched |
| `run_dashboard.py` | not touched |
| `run_local_analysis.py` | not touched |
| `scripts/contact_stroke_tests.py` | edited (backup in before/) |
| `scripts/evaluation_scope.py` | not touched |
| `src/doubles_slots/assign.py` | not touched |
| `src/doubles_slots/run.py` | not touched |
| `src/doubles_slots/validate.py` | not touched |
| `streamlit_app/dashboard/app.py` | not touched |
| `streamlit_app/dashboard/components/navigation.py` | not touched |
| `streamlit_app/dashboard/state.py` | not touched |
| `streamlit_app/dashboard/views/overview.py` | not touched |
| `streamlit_app/dashboard/views/players.py` | not touched |
| `streamlit_app/services/doubles_slot_service.py` | not touched |
| `streamlit_app/services/event_report_service.py` | not touched |
| `streamlit_app/services/match_report_service.py` | not touched |
| `streamlit_app/services/match_visuals_service.py` | not touched |
| `streamlit_app/services/performance_summary_service.py` | not touched |
| `streamlit_app/services/pipeline_service.py` | not touched |
| `streamlit_app/services/player_display_service.py` | not touched |
| `streamlit_app/services/player_identity_service.py` | not touched |
| `streamlit_app/services/player_performance_service.py` | not touched |
| `tests/test_doubles_slots.py` | not touched |

## 4. Other checks

- Uncommitted files at the start: 452. Changed without a backup: evaluation/results/hostile_value_probe.json.
- Hash-pinned files unchanged: yes.
- Model, dataset, rights, consent and flag records unchanged: yes.
- Files deleted by this round: none.
- HEAD unchanged: yes; staged files: none.

## 5. Modified files (10)

| File | Before | After | Line endings |
| --- | --- | --- | --- |
| `.dockerignore` | `a30d0cf1a6dafaf6` | `a30d0cf1a6dafaf6` | LF → LF |
| `outputs/contact_stroke/regression_history/CURRENT_RUN` | `d338ffb7b6837cd4` | `1ef39f4aef4fb649` | NONE → NONE |
| `outputs/contact_stroke/regression_history/INDEX.json` | `2ce2fdc7c7a442ce` | `d1ce3d8df4390a7f` | CRLF → CRLF |
| `outputs/contact_stroke/test_results.json` | `0ffff4161437aa5c` | `cc83e54a2dcb6737` | LF → LF |
| `packaging/PACKAGING_MANIFEST.json` | `cbcf0beb6662e245` | `3f0cf95aa1d370d8` | LF → LF |
| `scripts/contact_stroke_tests.py` | `050af2c7d3b07fc4` | `7a3498dcb77da10c` | LF → LF |
| `scripts/production_release_gate.py` | `86b8eaa83148905a` | `995b4d56ba50eeae` | LF → LF |
| `streamlit_app/dashboard/views/shots.py` | `73be38f4fe6b3f57` | `ea7e768971d1d92f` | LF → LF |
| `streamlit_app/security/guard.py` | `9f8f618ed0e947be` | `f1e8d9298622c531` | LF → LF |
| `tests/test_production_release_gate.py` | `3a7d28fe0615c6e3` | `94e19931b722f2ee` | LF → LF |

## 6. Created files (66, plus this report)

- `reports/BADMINTON_PRODUCTION_READINESS_005_FINAL.md`
- `reports/PRODUCTION_READINESS_005_EXECUTIVE_SUMMARY.md`
- `reports/ROUND005_ANALYTICS_REGRESSION.md`
- `reports/ROUND005_ANNOTATION_QUALITY_PROTOCOL.md`
- `reports/ROUND005_AUTHENTICATION_VALIDATION.md`
- `reports/ROUND005_AUTH_CONFIGURATION_GUIDE.md`
- `reports/ROUND005_AUTH_TEST_RESULTS.json`
- `reports/ROUND005_BACKUP_AND_RECOVERY_PLAN.md`
- `reports/ROUND005_CHANGE_MANIFEST.json`
- `reports/ROUND005_COACH_BENCHMARK.json`
- `reports/ROUND005_COACH_VALIDATION.md`
- `reports/ROUND005_CONSENT_WORKFLOW_SPEC.md`
- `reports/ROUND005_CONTAINER_SECURITY_REPORT.md`
- `reports/ROUND005_DATASET_APPROVAL_MATRIX.csv`
- `reports/ROUND005_DATASET_PROVENANCE_AUDIT.md`
- `reports/ROUND005_DEPENDENCY_SCAN.json`
- `reports/ROUND005_DOCKER_BUILD_REPORT.md`
- `reports/ROUND005_DOCKER_ENVIRONMENT_AUDIT.md`
- `reports/ROUND005_EXTERNAL_TEST_RECONCILIATION.md`
- `reports/ROUND005_FILE_HASH_AUDIT.json`
- `reports/ROUND005_FIRST_PARTY_RECORDING_PROTOCOL.md`
- `reports/ROUND005_FULL_TEST_RESULTS.json`
- `reports/ROUND005_IDENTITY_PROVIDER_COMPARISON.md`
- `reports/ROUND005_IMAGE_CONTENT_AUDIT.json`
- `reports/ROUND005_LEGAL_REVIEW_PACK.md`
- `reports/ROUND005_LICENSING_EVIDENCE_GAPS.md`
- `reports/ROUND005_MODEL_APPROVAL_MATRIX.csv`
- `reports/ROUND005_MODEL_PROVENANCE_AUDIT.md`
- `reports/ROUND005_MULTIUSER_RELIABILITY.md`
- `reports/ROUND005_OWNER_DECISION_REGISTER.md`
- `reports/ROUND005_OWNER_DECISION_SUMMARY.md`
- `reports/ROUND005_OWNER_PATCH_CATALOG.md`
- `reports/ROUND005_OWNER_PATCH_VALIDATION.json`
- `reports/ROUND005_PENETRATION_TEST_PLAN.md`
- `reports/ROUND005_PERFORMANCE_BASELINE.md`
- `reports/ROUND005_REAL_FOOTAGE_GATE.md`
- `reports/ROUND005_RELEASE_GATE_AUDIT.md`
- `reports/ROUND005_RELEASE_GATE_RESULTS.json`
- `reports/ROUND005_RESOURCE_LIMIT_PROPOSAL.md`
- `reports/ROUND005_SECURITY_REMEDIATION_REGISTER.json`
- `reports/ROUND005_SECURITY_REVALIDATION.md`
- `reports/ROUND005_SECURITY_TEST_RESULTS.json`
- `reports/ROUND005_THREAT_MODEL.md`
- `reports/round005_owner_patches/INDEX.json`
- `reports/round005_owner_patches/P01.diff`
- `reports/round005_owner_patches/P01.json`
- `reports/round005_owner_patches/P02.diff`
- `reports/round005_owner_patches/P02.json`
- `reports/round005_owner_patches/P03.diff`
- `reports/round005_owner_patches/P03.json`
- `reports/round005_owner_patches/P04.diff`
- `reports/round005_owner_patches/P04.json`
- `reports/round005_owner_patches/P05.diff`
- `reports/round005_owner_patches/P05.json`
- `reports/round005_owner_patches/P06.diff`
- `reports/round005_owner_patches/P06.json`
- `reports/round005_owner_patches/P07.diff`
- `reports/round005_owner_patches/P07.json`
- `reports/round005_owner_patches/P08.diff`
- `reports/round005_owner_patches/P08.json`
- `reports/round005_owner_patches/P09.diff`
- `reports/round005_owner_patches/P09.json`
- `reports/round005_owner_patches/P10.diff`
- `reports/round005_owner_patches/P10.json`
- `scripts/owner_patch.py`
- `tests/test_security_round005.py`

Full hashes: `reports/ROUND005_FILE_HASH_AUDIT.json`. Every change with its reason and tests: `reports/ROUND005_CHANGE_MANIFEST.json`.
