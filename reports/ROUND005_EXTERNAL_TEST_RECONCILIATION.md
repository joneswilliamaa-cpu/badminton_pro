# Round 005: tests outside the regression runner

For the project owner and the engineers who maintain the test suites. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, H4 stage 12.

## 1. Result

| Item | Value |
| --- | --- |
| Modules | 46: the affected existing modules that `scripts/contact_stroke_tests.py` does not run (the list kept since round 003) |
| How run | one at a time, the way the runner runs a module, under `RESTRICTED_VIDEO_GUARD=deny`, after the final regression (started 2026-11-18T19:34:02) |
| Tests | **2,185 passed, 29 failed** |
| Compared with round 004 (same list, same guard) | **identical**: every module has the same passed and failed counts; 0 modules differ |
| New failures caused by round-005 code | **0** |
| Guard refusals | 25 (the same restricted-footage reads as in round 004; no file was opened) |
| Shared state | the 63 watched files are unchanged; `SHOT_LABEL_TAXONOMY.json` (rewritten by one of these tests) equals HEAD; the live audit log is unchanged at 62 lines |
| Record | `outputs/contact_stroke/regression_history/readiness005_RUN_20261118T173756/outside_runner_results.json` |

## 2. The 19 modules with failures (all pre-existing)

| Module | Failed | Failing tests | Classification (rounds 003 and 004) |
| --- | --- | --- | --- |
| `src/tests/test_coach_dashboard.py` | 2 | 16, 61 | pre-existing before round 002 |
| `src/tests/test_coach_dashboard_unified.py` | 1 | 52 | pre-existing |
| `src/tests/test_coach_insights.py` | 1 | 29 | pre-existing |
| `src/tests/test_coach_intelligence.py` | 1 | 54 | pre-existing |
| `src/tests/test_dashboard_pillars.py` | 2 | 41, 42 | pre-existing |
| `src/tests/test_final_freeze_gate.py` | 1 | 19 | pre-existing |
| `src/tests/test_final_training_dataset.py` | 3 | 34, 35, 52 | pre-existing |
| `src/tests/test_interactive_dashboard.py` | 1 | 28 | pre-existing |
| `src/tests/test_performance_consolidation.py` | 1 | 14 | pre-existing |
| `src/tests/test_player_display_names.py` | 3 | 44, 46, 49 | pre-existing |
| `src/tests/test_production_dashboard.py` | 1 | 01 | pre-existing |
| `src/tests/test_project_annotation.py` | 2 | 01, 49 | pre-existing |
| `src/tests/test_shot_serve_dashboard.py` | 4 | 15, 47, 65, 71 | pre-existing |
| `src/tests/test_video_analysis_workflow.py` | 1 | 29 | pre-existing |
| `src/tests/test_player_identity_hardening.py` | 1 | h01 | **guard**: needs a real video (refused, not opened) |
| `src/tests/test_player_identity_layer.py` | 1 | 28 | **guard**: real held-out clip |
| `src/tests/test_source_video_alignment.py` | 1 | 14 | **guard**: local real videos |
| `src/tests/test_streamlit_dashboard.py` | 2 | 17, 18 | **guard artefact**: synthetic bytes stored inside the repository root; both pass without the guard (round 004) |
| `tests/test_phase5e_unified_rebuild.py` | (not collected) | — | **guard**: opens BFMD (LICENSE_BLOCKED) at import |

The restricted-footage tests were not run without the guard: running them would mean opening
restricted video.
