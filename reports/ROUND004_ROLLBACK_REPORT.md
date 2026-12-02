# Round 004 rollback

For whoever needs to undo BADMINTON-PRODUCTION-READINESS-004. Nothing was committed or
pushed (HEAD `d516b48`), so this record, not Git, restores the round.

## 1. How to undo

```sh
sh outputs/stroke_classification/rollback/production_readiness_004_20261117/restore.sh <repository root>
```

- Step 0 checks **every** affected file against the hash this record holds before
  anything is written. One file edited after this record stops the whole restore
  with `HASH MISMATCH`, and nothing is restored or deleted.
- Step 1 copies the 22 byte-exact backups back and verifies each original SHA-256.
- Step 2 removes the 37 files this round created.
- Regression run folders are evidence and stay unless `REMOVE_RUN_RECORDS=1`.
- Undo rounds newest first: this one, then round 003 (`PRODUCTION_READINESS_003_ROLLBACK.md`).
  Round 003's own restore stops on the files this round changed, by design.
- This report (`reports/ROUND004_ROLLBACK_REPORT.md`) is written after the hashes and is not removed by the script.

## 2. Drill

**ROLLBACK_VERIFIED.** On a scratch copy of the 59 affected files, `restore.sh` exited 0: 22 of 22 modified files restored to their original SHA-256 (line endings preserved in 22), 37 of 37 created files removed. On a second copy with `streamlit_app/dashboard/views/players.py` edited after the record, the preflight stopped with HASH MISMATCH (exit 1) and every file was left exactly as it was: yes.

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
| `streamlit_app/dashboard/views/overview.py` | edited (backup in before/) |
| `streamlit_app/dashboard/views/players.py` | edited (backup in before/) |
| `streamlit_app/services/doubles_slot_service.py` | not touched |
| `streamlit_app/services/event_report_service.py` | edited (backup in before/) |
| `streamlit_app/services/match_report_service.py` | not touched |
| `streamlit_app/services/match_visuals_service.py` | not touched |
| `streamlit_app/services/performance_summary_service.py` | not touched |
| `streamlit_app/services/pipeline_service.py` | not touched |
| `streamlit_app/services/player_display_service.py` | not touched |
| `streamlit_app/services/player_identity_service.py` | not touched |
| `streamlit_app/services/player_performance_service.py` | not touched |
| `tests/test_doubles_slots.py` | not touched |

## 4. Other checks

- Uncommitted files at the start: 408. Changed without a backup: none.
- Hash-pinned files unchanged: yes.
- Model, dataset, rights, consent and flag records unchanged: yes.
- Files deleted by this round: none.
- HEAD unchanged: yes; staged files: none.

## 5. Modified files (22)

| File | Before | After | Line endings |
| --- | --- | --- | --- |
| `.dockerignore` | `5f11bc2aaa8a0ef0` | `a30d0cf1a6dafaf6` | LF → LF |
| `outputs/contact_stroke/regression_history/CURRENT_RUN` | `4e1e8c02093632d8` | `d338ffb7b6837cd4` | NONE → NONE |
| `outputs/contact_stroke/regression_history/INDEX.json` | `c2e9dff8a5562f62` | `2ce2fdc7c7a442ce` | CRLF → CRLF |
| `outputs/contact_stroke/test_results.json` | `6c3fe169ed45a7dd` | `0ffff4161437aa5c` | LF → LF |
| `packaging/PACKAGING_MANIFEST.json` | `4d5b8c411d526d98` | `cbcf0beb6662e245` | LF → LF |
| `scripts/contact_stroke_tests.py` | `931bb3d9e8e5e004` | `050af2c7d3b07fc4` | LF → LF |
| `src/scoreboard/__init__.py` | `6a08423a7f4d9ade` | `8a6ba20525bd5eaa` | LF → LF |
| `streamlit_app/dashboard/views/ai_coach.py` | `7e4a279d5f2b319c` | `0f5aaa2e2ac070f5` | LF → LF |
| `streamlit_app/dashboard/views/contact_stroke.py` | `c182524d5c695627` | `884420501b4eec80` | LF → LF |
| `streamlit_app/dashboard/views/identity_review.py` | `05dfbaf841ede0d4` | `b6f15675407ca59e` | LF → LF |
| `streamlit_app/dashboard/views/overview.py` | `d7e5551c86cc73f7` | `dc41a0c8d55f8cf7` | LF → LF |
| `streamlit_app/dashboard/views/performance.py` | `ff86e816951cdba5` | `2049290169f5d0ed` | LF → LF |
| `streamlit_app/dashboard/views/players.py` | `381ab2f637ff0e34` | `898afab51834532d` | LF → LF |
| `streamlit_app/dashboard/views/rallies.py` | `965c34b39323c0e5` | `f8d499a2c39950ef` | LF → LF |
| `streamlit_app/security/guard.py` | `2443ff33d36b8bba` | `9f8f618ed0e947be` | LF → LF |
| `streamlit_app/services/__init__.py` | `e3b0c44298fc1c14` | `0a801c2bfb8f958f` | NONE → LF |
| `streamlit_app/services/ai_coach/canonical_context.py` | `5d50fd8b83d02819` | `2a7c934277849af5` | LF → LF |
| `streamlit_app/services/ai_coach/event_facts.py` | `8681339261e4b9d1` | `49aecf795ccaaccb` | LF → LF |
| `streamlit_app/services/ai_coach/insight_engine.py` | `9b5bdd96aa8c2cd5` | `1c9bd13c2e51f243` | LF → LF |
| `streamlit_app/services/ai_coach/insight_rules.py` | `e663a3c8d816523a` | `a7a645ed1a1eea15` | LF → LF |
| `streamlit_app/services/ai_coach/insight_templates.py` | `886b43a0fe8bfd61` | `0a1d608ffdef7960` | LF → LF |
| `streamlit_app/services/event_report_service.py` | `8e3b179a9a5a9268` | `fab6cdc6a0bbb8f5` | LF → LF |

## 6. Created files (37, plus this report)

- `evaluation/benchmarks/coach_contract_004.py`
- `evaluation/results/hostile_value_probe.json`
- `evaluation/security/hostile_value_probe.py`
- `reports/BADMINTON_PRODUCTION_READINESS_004_FINAL.md`
- `reports/PRODUCTION_READINESS_004_EXECUTIVE_SUMMARY.md`
- `reports/ROUND004_AUTHENTICATION_AUDIT.md`
- `reports/ROUND004_AUTH_TEST_RESULTS.json`
- `reports/ROUND004_CHANGE_MANIFEST.json`
- `reports/ROUND004_COACH_BENCHMARK.json`
- `reports/ROUND004_COACH_CONTRACT_AUDIT.md`
- `reports/ROUND004_DEPLOYMENT_SECURITY_AUDIT.md`
- `reports/ROUND004_DOCKER_BUILD_REPORT.md`
- `reports/ROUND004_DOUBLES_IDENTITY_INTEGRATION.md`
- `reports/ROUND004_FILE_HASH_AUDIT.json`
- `reports/ROUND004_HITTER_ATTRIBUTION_INTEGRATION.md`
- `reports/ROUND004_HITTER_ATTRIBUTION_TESTS.json`
- `reports/ROUND004_IDENTITY_TEST_RESULTS.json`
- `reports/ROUND004_O20_RESOLUTION.md`
- `reports/ROUND004_OWNER_ACTION_REQUIRED.md`
- `reports/ROUND004_OWNER_DECISION_REGISTER.md`
- `reports/ROUND004_RELEASE_GATE_RESULTS.json`
- `reports/ROUND004_REMEDIATION_REGISTER.md`
- `reports/ROUND004_SECURITY_AUDIT.md`
- `reports/ROUND004_SECURITY_TEST_RESULTS.json`
- `reports/ROUND004_TENANT_ISOLATION_AUDIT.md`
- `scripts/production_release_gate.py`
- `streamlit_app/dashboard/components/identity_warnings.py`
- `streamlit_app/security/boundary.py`
- `streamlit_app/services/contact_attribution_service.py`
- `streamlit_app/services/identity_warning_service.py`
- `tests/test_coach_contract_004.py`
- `tests/test_coach_o20.py`
- `tests/test_contact_attribution.py`
- `tests/test_identity_warnings.py`
- `tests/test_production_release_gate.py`
- `tests/test_service_boundary.py`
- `tests/test_upload_round004.py`

Full hashes: `reports/ROUND004_FILE_HASH_AUDIT.json`. Every change with its reason and tests: `reports/ROUND004_CHANGE_MANIFEST.json`.
