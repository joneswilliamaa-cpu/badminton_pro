# Contact analysis: production readiness audit

**For:** the project owner.

**Date:** 2026-10-11.

**Status: `BLOCKED`.** The software is wired, disabled, verified and ready to be evaluated. The independent evaluation it needs cannot run: no consented footage, no annotators, no hitter labels, no authorisation (`CONTACT_EVALUATION_READINESS.md`). **This is not `PRODUCTION_READY`, and nothing was enabled.**

**Companion reports:**

- `COURT_IDENTITY_ALIGNMENT_DESIGN.md`
- `CONTACT_EVALUATION_READINESS.md`
- `PRODUCTION_ROLLOUT_AND_ROLLBACK.md`

## 1. What was inspected, not assumed

| item | finding |
|---|---|
| entry point | `run_coach_dashboard.py` → `streamlit run streamlit_app/dashboard/app.py` on 127.0.0.1:8502 (port from `COACH_DASHBOARD_PORT`) |
| contact view | `views/contact_stroke._result` asks `contact_analysis_router.decide()`; legacy → `_analysis` (cached on session id) → `contact_identity_service.apply(contact_stroke_service.analyse(...))` |
| configuration | read once per process: `config/contact_dashboard_integration.json` (route `legacy`), `config/contact_production_flags.json` (all five off), `config/court_identity_alignment.json` (off, new). Each has an environment override and fails safe to off |
| git | HEAD `bb4363a` (unchanged); the working tree carries the owner's pre-existing uncommitted changes plus this project's untracked files; nothing committed |

## 2. The running dashboards: observed read-only, none contacted, stopped or restarted

| port | pid | started | role |
|---|---|---|---|
| 8501 | 28972 | 2026-10-06 05:01 | technical dashboard |
| **8502** | **31524** | **2026-10-09 22:42** | **coach dashboard, running the hybrid-identity TRIAL configuration** (launched with `HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml`, `instance: trial`, `enabled: true`) |
| 8531 | 26304 | 2026-10-06 18:38 | High Serve annotation app |
| 8533 | 30148 | 2026-10-07 00:07 | external-validation annotation app |

**Has 8502 loaded the current contact code? It cannot be established without touching it.**

- **Which code it started with:** the process started on 9 Oct, **before** the view edit (10 Oct 17:38) and before the router existed.
- **When a reload would happen:** the installed Streamlit (`.streamlit/config.toml`: `fileWatcherType = "poll"`) watches modules under the main script's folder (`streamlit_app/dashboard/`). When one changes, it evicts them all **at the next script run**. So 8502 re-imports the edited view, and imports the router fresh, only after some session reruns after 17:38.
- **Module caching:** services outside that folder stay cached for the process's life.
- **The evidence:**
  - Two connections are established to 8502; I did not open them.
  - Its working set is 109 MB. That suggests the torch-backed Contact & Stroke page has not been rendered in it, but it is not proof.
- **Why it doesn't change what a coach sees:** with the route `legacy`, old and new view code produce the same output (§3, test 02).
- **To be certain, restart 8502.** It is your process; I did not restart it.

**Unresolved:** 8502 runs the **hybrid-identity trial instance**. It was left that way on 9 Oct by an earlier round, and is documented in memory and `HYBRID_IDENTITY_REAL_USER_TRIAL.md`. Sessions there refuse to start while `footage_use_confirmed_by` is null.

- **Production config:** `config/hybrid_identity.yaml` stays `enabled: false`.
- **To return 8502 to pure production:** restart it **without** `HYBRID_IDENTITY_CONFIG`.

## 3. Controlled runtime verification (fresh processes, real dashboard script)

**Command:** `python scripts/runtime_verification.py` → `outputs/contact_stroke/production_readiness/runtime_verification.json`, **10 / 10 checks pass**.

**How the configuration scenarios ran:** each in a **fresh Python process**, with its configuration given through environment variables pointing at temporary files. Each rendered the full coach dashboard script (`streamlit_app/dashboard/app.py`) with Streamlit's AppTest at the Contact & Stroke section, on `upload_af9cbeec82`.

| scenario | environment | decision | app | output |
|---|---|---|---|---|
| default | — | legacy, `ROUTE_LEGACY` | no exception, 8 tables | legacy (digest `5bd77930a32c…` = legacy reference) |
| missing integration file | `CONTACT_DASHBOARD_INTEGRATION=<tmp>/missing.json` | legacy, `INTEGRATION_CONFIG_INVALID` | no exception | legacy |
| malformed integration file | route `"experimental"` | legacy, `INTEGRATION_CONFIG_INVALID` | no exception | legacy |
| flagged route, flags off | route `flagged_analysis` | flagged, `ROUTED_BY_INTEGRATION_CONFIG` | no exception | **identical to legacy**, no experimental key |
| malformed experimental flags | flagged route + `doubles_attribution: "yes"` | legacy, `EXPERIMENTAL_CONFIG_INVALID` | no exception | legacy |

**Failure probes on the flagged route** (`court_policy: shot_consensus`):

| probe | outcome |
|---|---|
| invalid video (path absent) | frame size `UNAVAILABLE` (`VIDEO_NOT_AVAILABLE`), contact `NO_COURT_GEOMETRY`, 0 contacts, **not cached** (`FRAME_SIZE_UNREADABLE`) |
| decoder error (random bytes as .mp4) | `UNAVAILABLE` (`VIDEO_NOT_DECODABLE`), not cached |
| invalid court geometry (every homography flipped) | every shot `COURT_UNAVAILABLE`, 0 contacts, no exception |
| cache cross-contamination (legacy → flagged → legacy, one process) | legacy never carries an experimental key; flagged does; legacy identical before and after |
| `CSS.analyse` on the fixture | equals the recorded baseline digest |

**A pre-existing legacy finding, reported and not changed.** On deliberately flipped courts, the **legacy** path still emits all 8 contacts. It uses the first valid-flagged homography unvalidated. This is today's production behaviour, and the reason the per-shot court policy exists. Changing it needs the evaluation and your authorisation.

## 4. Protected files and hashes

| file | sha256 (prefix) | state |
|---|---|---|
| `streamlit_app/services/contact_stroke_service.py` | `6aa2a68c0745b745` | **byte-identical** to the recorded baseline |
| live stroke pipeline fingerprint (`fingerprint.compute()`) | `870a3bc8db682a00` | **identical**; the frozen external-validation manifest verifies |
| `models/frozen_external_validation/model_manifest.json` + 21 recorded experimental-model fingerprints + the Phase 5E records | — | unchanged (`scripts/dashboard_wiring_protection.py compare`, §6) |
| contact checkpoint / stroke checkpoint | `568aca8c8398b281` / `cb4b12b225660c1c` | unchanged |
| `streamlit_app/services/contact_identity_service.py`, `config/player_identity.yaml` (mode legacy), `config/hybrid_identity.yaml` (enabled false) | — | unchanged |
| frozen annotation contracts (`STROKE_LABEL_SPECIFICATION.json`, `config/stroke_taxonomy.production.json`), `CONTACT_GROUND_TRUTH_FINAL.json`, plan v1, data-usage registry, consumed final-test record | — | unchanged |
| `streamlit_app/dashboard/views/contact_stroke.py` | `5c7bc1c70ae82166` | unchanged this round (the owner-authorised wiring of 2026-10-10) |

## 5. Files changed this round

| file | change |
|---|---|
| `src/contact_events/court_alignment.py` | **new:** `court_alignment/1`, one shot-scoped court representation; abstains |
| `src/contact_events/identity_alignment.py` | **new:** `contact_identity_alignment/1`, the aligned contact → player bridge beside the unchanged legacy one |
| `src/contact_events/monitoring.py` | **new:** privacy-safe monitoring summary |
| `src/contact_events/evaluation_manifest.py` | **new:** manifest schema and validator, hitter-label schema, box → track matching, metrics with match-cluster intervals |
| `src/contact_events/rollout.py` | **new:** rollout gate and live state |
| `config/court_identity_alignment.json` | **new:** `"enabled": false` |
| `streamlit_app/services/contact_analysis_router.py` | alignment hook (applies only when enabled and `shot_consensus`), the alignment configuration in the cache key, a decision log, a monitoring summary on flagged results. **Legacy route unchanged** |
| `src/contact_events/flagged_analysis.py`, `shot_court_analysis.py` | accept the alignment provider (used only under `shot_consensus`) |
| `scripts/runtime_verification.py`, `contact_rollout_gate.py`, `contact_evaluation_dataset_check.py`, `build_registered_video_hashes.py` | **new**, read-only checks (the last writes only its index) |
| `scripts/dashboard_wiring_protection.py` | lists files only in the rollback folder |
| `scripts/contact_stroke_tests.py` | the two new test modules added |
| `tests/test_court_identity_alignment.py`, `tests/test_production_readiness.py` | **new**, 12 + 8 tests |
| `tests/test_contact_inference_hardening.py` test 19, `tests/test_contact_stroke_increment.py` test 25 | allow-list extended by exactly the three new flag-gated modules the router now reaches (`court_alignment`, `identity_alignment`, `monitoring`). The trial modules stay forbidden, and every other assertion is unchanged |

**No protected file was modified.** No existing assertion was weakened. No pre-existing failure was hidden.

## 6. Tests and regression

**Commands, run from the repository root with `.venv313` and `PYTHONIOENCODING=utf-8`, all 2026-10-11.**

**New tests:**

| command | result |
|---|---|
| `python -X utf8 tests/test_court_identity_alignment.py` | **12 / 12** |
| `python -X utf8 tests/test_production_readiness.py` | **8 / 8** |

**Contact suites:**

| command | result |
|---|---|
| `python -X utf8 tests/test_dashboard_flagged_integration.py` | 12 / 12 |
| `python -X utf8 tests/test_doubles_contact_intelligence.py` | 21 / 21 |
| `python -X utf8 tests/test_contact_inference_hardening.py` | 22 / 22 |
| `python -X utf8 tests/test_contact_stroke_increment.py` | 29 / 29 |
| `python -X utf8 tests/test_contact_evidence_diagnostics.py` | 20 / 20 |
| `python -X utf8 src/tests/test_contact_stroke_dashboard.py` | 50 / 50 |

**Dashboard, identity and stroke suites:**

| command | result |
|---|---|
| `src/tests/test_production_dashboard.py` | 18 / 18 |
| `src/tests/test_player_display_names.py` | 62 / 62 |
| `src/tests/test_central_player_resolution.py` | 55 / 55 |
| `src/tests/test_match_format.py` | 20 / 20 |
| `src/tests/test_end_to_end_consistency.py` | 29 / 29 |
| `src/tests/test_player_identity_layer.py` | 31 / 31 |
| `src/tests/test_video_analysis_workflow.py` | 34 / 34 |
| `src/tests/test_performance_consolidation.py` | 16 / 16 |
| `src/tests/test_stroke_checkpoint_integration.py` | 13 / 13 |
| `tests/test_production_stroke_model.py` | 15 / 15 |
| `src/tests/test_coach_dashboard.py` | 75 / 76: test_16, **pre-existing** |
| `src/tests/test_interactive_dashboard.py` | 66 / 67: test_28, **pre-existing** |

**Why those two failures are pre-existing:**

- **test_16 (the player screen draws 1 chart, not 2):** it fails identically with the byte-exact pre-wiring view, on the 17 Sep fixture `upload_fbc41c248c`.
- **test_28 (`video_digest` UNKNOWN):** every input dates from August–September. It is a known fragile fixture (memory `coach-dashboard-redesign`).

**Full regression:** `python -X utf8 scripts/contact_stroke_tests.py run` covered 54 modules: **2,835 passed, 4 failed, 0 new failures** against the 2026-10-09 baseline. The 4 are the known pre-existing ones:

- `test_bfmd_contact_recall` test_24;
- `test_rally_segmentation` test_48;
- `test_stroke_inference` online-checkpoint causal-safety;
- `test_stroke_model_training` test_11.

**Baseline comparison:**

| command | result |
|---|---|
| `python -X utf8 scripts/contact_stroke_baseline.py verify` | exit 0. The only changed file is the authorised view; 0 unauthorised; all three `analyse()` digests identical; candidate-layer parity 3 / 3 |
| `python -X utf8 scripts/dashboard_wiring_protection.py compare` | exit 0. 59 protected files, 0 changed; live fingerprint identical; manifest verifies before and after; rollback materials preserved |
| `python -X utf8 scripts/runtime_verification.py` | 10 / 10 |
| `python -X utf8 scripts/contact_rollout_gate.py` | `LEGACY_ALL_OFF`, 0 violations, exit 0 |
| `python -X utf8 scripts/contact_evaluation_dataset_check.py` | **BLOCKED**, exit 1 |

## 7. Remaining blockers

1. **Independent evaluation** (blocks every production feature):
   - consented, rights-cleared, never-used footage;
   - two annotators and an adjudicator, registered;
   - protocol v3 with hitter boxes, and its tool;
   - a frozen manifest;
   - your authorisation.
2. **Identity evaluation** for the aligned bridge. The identity ground-truth system is NOT_READY on people.
3. **Human-review workflow** for UNKNOWN / uncertain hitters (`PRODUCTION_ROLLOUT_AND_ROLLBACK.md` §6), which does not exist yet.
4. **8502 runtime:**
   - it runs the hybrid-identity trial configuration;
   - whether it has reloaded the edited view is unknown.
   A restart by you resolves both.
5. **Legacy path finding:** the first-valid court is unvalidated (flipped courts still yield contacts). This is pre-existing and unchanged; fixing it is experiment E0.
