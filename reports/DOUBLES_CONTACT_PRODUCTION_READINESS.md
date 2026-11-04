# Doubles contact intelligence: production readiness

**For:** the project owner.

**Date:** 2026-10-10.

## Verdict

- **Status: `INTEGRATED_DISABLED`** (updated 2026-10-10, Option A).
- **Wiring:** the layers are wired into the coach dashboard at the view boundary (`DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md`). The route is `legacy` and all five flags are off, so what a coach sees is unchanged.
- **Frozen contracts:** `contact_stroke_service.py`, the stroke pipeline fingerprint and the external-validation manifest are byte-identical.
- **Layers:** every new layer is built and tested, and stays behind a default-off flag.
- **Enablement:** **not ready.** Nothing should be enabled before a fresh, authorised evaluation, and that evaluation is `PREDICTIVE_EVALUATION_BLOCKED` (`CONTACT_EVALUATION_READINESS.md`).

## 1. What exists, by result category

| category | content |
|---|---|
| **implemented software behaviour** | per-shot court plan with revalidation and typed unavailability; per-run detection; live-RF-DETR shuttle trajectory (observed / interpolated / missing); four-player evidence windows with keypoint masks and warm-up state; doubles attribution with explicit UNKNOWN and separate metrics; temporal-contact contract, outcome layer and refusing `train()`; stroke gate; flags; ready-to-wire entry point; trial UI |
| **verified integration correctness** | 21 new tests and the existing suites (§4); baseline digests identical; frozen manifest verifies; additive layers leave production keys identical on 3 uploads and 21 development rallies |
| **diagnostic observations** | development doubles: per-shot court recall 0.622 → 0.737 and precision 0.815 → 0.827; attribution coverage about 0.07; 22 of 43 camera shots without a reliable court (the layer reports) |
| **fresh predictive evaluation** | **none: blocked** |
| **untested hypotheses** | that any layer improves singles or doubles contact detection or attribution on new footage |

## 2. The flags (`config/contact_production_flags.json`, `contact_production_flags/1`)

| flag | default | when on | changes a production key? | state |
|---|---|---|---|---|
| `court_policy` | `production_first_valid` | `shot_consensus`: a court per camera shot, the detector per contiguous run, typed `COURT_UNAVAILABLE` | **yes**: `contact`, `stroke`, `rally`, `events` | **disabled** |
| `shuttle_trajectory` | `false` | adds `shuttle_trajectory` | no (tested) | **disabled** |
| `temporal_contact` | `false` | adds `contact_candidates` (`CONTACT_CANDIDATE` / `CONTACT_UNCERTAIN` / `NO_CONTACT_BELOW_THRESHOLD`) and `stroke_gate` | no (tested) | **disabled** |
| `doubles_attribution` | `false` | adds `doubles_attribution` (a track or UNKNOWN per contact) | no (tested) | **disabled** |
| `contact_diagnostics` | `false` | adds `contact_diagnostics` (timebase, warm-up, court candidates, trajectory points, player windows) | no (tested) | **disabled** |

**Every result produced under any non-default flag carries `contact_flags`:**

- the values, and a 16-hex fingerprint of them;
- the status and the file's base name;
- `court_policy_effective`, and any fallback reason;
- the layer, entry and module versions.

**So a changed output is attributable to an exact configuration.**

## 3. Phase 11 requirements

| requirement | met? | how it is shown |
|---|---|---|
| all flags default to production behaviour | yes | shipped file = `DEFAULTS`; test 17; `contact_stroke_baseline.py verify` |
| a module cannot activate because its configuration file exists | yes | a file with empty `flags` = defaults; only a literal JSON `true` / the policy name enables (test 18) |
| existing models and weights unchanged | yes | checkpoint hashes = baseline (test 20); `train()` refuses; no model file written |
| disabled flags preserve baseline outputs | yes | 3/3 digests through both `CSS.analyse` and `FA.analyse` (test 17) |
| state and caches isolated across videos and camera cuts | yes | no module state; A, B, A identical (test 18); one detector pass per run, with that run's evidence only (test 02) |
| configuration errors fail safe | yes | bad policy, string or integer for a boolean, unknown key, unreadable file, missing named file → every default, `CONFIG_ERROR_FAIL_SAFE` (test 18) |
| rollback restores the previous path without stale state | yes | flags fixed per process; reload to defaults gives the production digest with no experimental key (test 18); `DOUBLES_CONTACT_ROLLBACK.md` |
| interactions tested individually and in combination | yes, partly | each boolean alone, all 6 pairs, all four (test 17); `shot_consensus` alone (tests 02, 03, 16) and with all four (test 18, dry run). Not all 32 combinations |
| output changes attributable to policy / model / config version | yes | `contact_flags` block |
| **integrated into the real production call graph** | **yes, disabled** | `views/contact_stroke._result` → `contact_analysis_router.decide()`; default route legacy (`DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md`) |
| dashboard cache cannot mix legacy and experimental results | yes | separate cached functions; hashed configuration key; failures never cached (`DASHBOARD_CACHE_AND_COURT_CONSISTENCY.md`, tests 06–07) |

## 4. Tests

**New:** `tests/test_doubles_contact_intelligence.py`, **21 / 21 passed**. These are the brief's 20 required tests plus the trial view.

**Existing contact suites** (run after the revert):

- `test_contact_inference_hardening` 22 / 22;
- `test_contact_stroke_increment` 29 / 29;
- `test_contact_evidence_diagnostics` 20 / 20.

**Their premises:**

- Three of their assertions were briefly widened while the service edit was in place.
- **All three were restored to their original strict form after the revert:** production reaches no `src.contact_events` module, and no protected file differs.

**Full regression** (`python scripts/contact_stroke_tests.py run`, finished 2026-10-10 after the revert): 51 modules, **2,803 passed, 4 failed, 0 new failures** against the 2026-10-09 baseline. The 4 failures were all already failing in that baseline:

- `test_bfmd_contact_recall` test_24;
- `test_rally_segmentation` test_48;
- `test_stroke_inference` online-checkpoint causal-safety;
- `test_stroke_model_training` test_11.

**Other modules that touch the contact service**, run separately:

| module | result |
|---|---|
| `test_end_to_end_consistency` | 29 / 29 |
| `test_match_format` | 20 / 20 |
| `test_performance_consolidation` | 16 / 16 |
| `test_player_identity_layer` | 31 / 31 (its test_30 failed while the service edit was in place, and passes after the revert) |
| `test_production_dashboard` | 18 / 18 |
| `test_video_analysis_workflow` | 34 / 34 |
| `test_phase5e_unified_rebuild` | 162 / 165 |
| `test_interactive_dashboard` | 66 / 67 |

**The 4 failures in the last two modules are unrelated to this round, and pre-existing:**

- **Phase 5E X and 26:** `outputs/phase5e/pipeline_fingerprint.json` was modified on 1 Oct, after the 30 Sep rebuild.
- **Phase 5E AC:** the High Serve service now holds 185 human confirmations, against 0 recorded on 30 Sep.
- **Interactive dashboard test_28:** `cache_service.video_digest` returns UNKNOWN on a 17 Sep analysis. All of its inputs date from August–September.

**Production parity:** `python scripts/contact_stroke_baseline.py verify` → exit 0. 0 of 26 protected files changed, 3 / 3 `analyse()` digests identical, and the candidate layer's parity 3 / 3. The frozen external-validation manifest verifies.

**After the Option A wiring** (2026-10-10, 18:11): the full regression ran 52 modules, **2,815 passed, 4 failed (the same pre-existing four), 0 new failures**. The new integration suite passed 12 / 12. Details are in `DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md` §5.

## 5. Privacy

**Trial outputs:**

- **Identifiers:** a video is `sha256:` plus 12 hex characters; a player is a local track number; a contact id is a hash.
- **Refusals:** `check_private` refuses any document carrying:
  - a file path or video extension;
  - any source match key, or a name token inside one;
  - a `stable_player_id`, `match` or `video_path` key.
- **On disk:** all four trial documents passed it.

**Experimental result blocks:** these carry no video id, file name or path (test 19). `Flags.describe` reports the configuration file's base name only.

## 6. The wiring decision (made: Option A)

**Option A was authorised and implemented on 2026-10-10.** The history and the options considered are kept below for the record.

**Why the edit was reverted.** The authorised edit of `contact_stroke_service.py` was made and kept outputs identical. But the file's bytes are part of the frozen stroke pipeline fingerprint, and the frozen external-validation model manifest failed closed on it. Changing a frozen contract is a stop condition, so the edit was reverted.

**The options for wiring `flagged_analysis.analyse` into the dashboard:**

| option | what it touches | consequence |
|---|---|---|
| **A. Wire through the view (recommended)** | `streamlit_app/dashboard/views/contact_stroke.py` (protected by the contact baseline, **not** in the stroke fingerprint): call `FA.analyse` instead of `CSS.analyse`, and pass the flags fingerprint as a **hashed** argument of `_analysis` | no frozen contract moves; the cache becomes keyed on the configuration, not only the session. Needs your explicit authorisation for that protected file |
| B. Re-apply the service edit and re-freeze the external-validation manifest | `contact_stroke_service.py`, plus `models/frozen_external_validation/model_manifest.json` | changes a frozen contract; the experimental stroke models' recorded fingerprints (`stroke_multimodal`, `stroke_alternatives`) would also need re-recording, or they refuse to run |
| C. Keep the layers trial-only | nothing | the trial app (`trial_apps/contact_trial_app.py`, view "Doubles contact layers") shows them; production never does |

**Even once wired, enabling any flag needs more:**

- **Evaluation:** the fresh evaluation, which needs consented footage, two annotators plus an adjudicator, a frozen dataset and your authorisation to run it once.
- **Doubles attribution:** additionally a protocol extension that records **who** hit, not only which half (`CONTACT_EVALUATION_READINESS.md` §3).
- **`court_policy` on footage with an identity resolution:** additionally a decision about `contact_identity_service`. It is identity code and was not edited, and it still matches contacts to tracks through the first-valid court.

## 7. Known limitations

- **Frame size (resolved 2026-10-10):** the court's `TOO_SMALL` test now uses the decoded frame size, validated and cross-checked against the detections. There is no 1280×720 default; without a valid size, every shot is `COURT_UNAVAILABLE` (`DASHBOARD_CACHE_AND_COURT_CONSISTENCY.md` §2).
- **Court / identity mismatch:** under `court_policy: shot_consensus`, identity matching still uses the legacy court. This is reported per result (`court_identity_consistency`), not reconciled. A versioned follow-up design is in `DASHBOARD_CACHE_AND_COURT_CONSISTENCY.md` §3.3.
- **Display time roughly doubles with every layer on:** 1.70 → 3.43 ms per stored frame on the dry run. A 100,000-frame analysis would add about 3 minutes at first view.
- **Attribution names a track for about 7 % of development doubles contacts.** The declared overlap rule dominates. It was deliberately not loosened without hitter labels.
- **Production records carry index / fps timestamps** (OpenCV), and presentation timestamps are not available on this path. They are reported as such. The trial path uses presentation timestamps.
