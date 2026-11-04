# Dashboard integration of the flagged contact analysis (Option A)

**For:** the project owner and engineers.

**Date:** 2026-10-10.

**Final status: `INTEGRATED_DISABLED`**. The layers are wired and every switch is off; this is not `PRODUCTION_READY`.

**Scope:** authorised by the owner's brief "SAFE DASHBOARD WIRING OF EXPERIMENTAL DOUBLES CONTACT LAYERS", which reads: "Implement Option A only: integrate `src/contact_events/flagged_analysis.py` into `views/contact_stroke.py` through a disabled-by-default, backward-compatible feature-flag path."

- **Nothing is enabled:** the integration route is `legacy`, and all five experimental flags are at their defaults.
- **Not changed:** `contact_stroke_service.py`, the stroke pipeline fingerprint, the external-validation manifest and every recorded model fingerprint are byte-identical (§4).

## 1. The call graph, after the change

```
run_coach_dashboard.py (8502)
 └ dashboard/app.py  VIEWS["events"] = views/contact_stroke.render
    └ views/contact_stroke._result(ctx)                      ← the only edited function body
       ├ decision = contact_analysis_router.decide()          (new service; reads config only)
       │
       ├ decision.route == "legacy"   (DEFAULT)
       │   └ _analysis(_cache_key, session_id, _labels_key)   @st.cache_data — UNCHANGED
       │      └ contact_identity_service.apply(contact_stroke_service.analyse(...))
       │
       └ decision.route == "flagged_analysis"   (only when explicitly routed)
           └ _flagged_result → _flagged_analysis(config_key, session_id, _labels_key)
              │                                  @st.cache_data — a SEPARATE cache;
              │                                  config_key is hashed
              └ contact_analysis_router.run
                 ├ decoded_frame_geometry(analysis)            (only if a flag is non-default)
                 ├ flagged_analysis.analyse(..., frame_geometry, analysis_path)
                 │    all five flags default → contact_stroke_service.analyse(...) itself
                 │    otherwise → shot_court_analysis / production_layers
                 ├ contact_identity_service.apply(...)          (unchanged; legacy court)
                 └ court_identity_consistency(...)              (only when a flag is non-default)
              cacheable(result) raises Uncacheable for a failed / fallen-back result,
              which _flagged_result returns for this render only
```

`result_for(ctx)`, the Reports page's accessor, calls `_result`, so it takes the same branch.

## 2. Branch conditions (`contact_analysis_router.decide`)

| order | condition | route | reason |
|---|---|---|---|
| 1 | `config/contact_dashboard_integration.json` invalid, unreadable, of another schema, carrying unknown keys, or named by `CONTACT_DASHBOARD_INTEGRATION` but missing | legacy | `INTEGRATION_CONFIG_INVALID` |
| 2 | route is not `flagged_analysis`. The shipped file says `legacy`; a missing default file means legacy | legacy | `ROUTE_LEGACY` |
| 3 | the flagged entry point cannot be imported | legacy | `FLAGGED_ENTRY_UNAVAILABLE:<error>` |
| 4 | `config/contact_production_flags.json` malformed: wrong type, unknown flag or policy, unreadable | legacy | `EXPERIMENTAL_CONFIG_INVALID` |
| 5 | the flags contract is not `contact_production_flags/1` | legacy | `EXPERIMENTAL_CONFIG_INCOMPATIBLE` |
| — | otherwise | flagged_analysis | `ROUTED_BY_INTEGRATION_CONFIG` |

**Under the flagged route, the five flags decide what runs.** With all five at their defaults, `flagged_analysis.analyse` returns `contact_stroke_service.analyse(...)` itself, so the page is identical to legacy (test 02).

**No module activates because a file exists:**

- The integration file must say `flagged_analysis` explicitly.
- Every experimental flag must be a literal JSON `true` or the policy name.
- A file with an empty `flags` object enables nothing.

**Both files are read once per process.** A change takes effect on a dashboard restart.

## 3. Files changed

| file | change | protected? |
|---|---|---|
| `streamlit_app/dashboard/views/contact_stroke.py` | **edited, authorised:** imports the router; adds `_flagged_analysis` (a separate cache) and `_flagged_result`; `_result` branches on `decide()`. `_analysis` and every other function are unchanged. Pre-change copy: `outputs/contact_stroke/rollback/views_contact_stroke.pre_wiring.py` (sha256 `6d01f8bf…`, equal to the recorded baseline) | contact baseline only; **not** in the stroke fingerprint |
| `streamlit_app/services/contact_analysis_router.py` | **new:** the branch, cache identity, decoded frame size, court / identity consistency, failure handling | — |
| `config/contact_dashboard_integration.json` | **new:** `"route": "legacy"` | — |
| `src/contact_events/court_policy.py` | frame geometry (`resolve_frame_size`, `validate_frame_size`, `records_extent`); **the 1280×720 default is removed**; the plan refuses without a valid size | — |
| `src/contact_events/flagged_analysis.py`, `shot_court_analysis.py`, `production_layers.py` | pass the frame geometry and the analysis path through; record them | — |
| `scripts/contact_stroke_baseline.py` | `verify` reports an APPLIED owner-authorised change separately and passes only if every `analyse()` digest is identical | — |
| `outputs/contact_stroke/production_change_authorisations.json` | the view's authorisation recorded verbatim, `APPLIED`. The service's remains `REVERTED_NOT_APPLIED` and still fails verification if that file changes | — |
| `scripts/dashboard_wiring_protection.py` | **new:** before / after capture of every protected hash and fingerprint | — |
| `scripts/doubles_contact_dry_run.py`, `scripts/doubles_contact_trial_run.py` | supply the decoded frame size | — |
| `scripts/contact_stroke_tests.py` | the new test module added to its list | — |
| `tests/test_dashboard_flagged_integration.py` | **new:** 12 tests | — |
| `tests/test_doubles_contact_intelligence.py` | tests 02, 03, 16 supply a frame size (the plan no longer assumes one); test 20 skips only an APPLIED authorised file | — |
| `tests/test_contact_inference_hardening.py` test 19, `tests/test_contact_stroke_increment.py` tests 25, 27 | premises updated for this authorised wiring, each stated in the test | §5 |

## 4. Protected hashes and fingerprints, before vs after

Captured by `scripts/dashboard_wiring_protection.py`; the files are in `outputs/contact_stroke/dashboard_wiring/`.

| check | before (17:32) | after (18:11) | result |
|---|---|---|---|
| `contact_stroke_service.py` sha256 | `6aa2a68c0745b745…` | `6aa2a68c0745b745…` | **identical** |
| live stroke pipeline fingerprint (`fingerprint.compute()`) | `870a3bc8db682a00…` | `870a3bc8db682a00…` | **identical** |
| frozen external-validation manifest: file hash and `MF.verify` | OK | OK | **identical; verifies** |
| `src/stroke_multimodal/fingerprint.py` | — | — | **identical** |
| 21 recorded experimental-model fingerprints, plus the two Phase 5E fingerprint records | — | — | **identical** |
| frozen annotation contracts, consumed evaluation records, plan v1, data-usage registry, identity configs; 25 of the 26 contact-baseline files (the 26th is the authorised view) | — | — | **identical** |
| **total protected files compared** | 59 | 59 | **0 changed** |
| `contact_stroke_baseline.py verify` | exit 0 | exit 0 | analyse digests identical |
| the one authorised file: `views/contact_stroke.py` | `6d01f8bf…` | `5c7bc1c7…` | changed, as authorised |
| rollback materials | — | — | every earlier file unchanged; the view backup was added |
| git | HEAD `bb4363a`, 531 status entries | HEAD `bb4363a`, 534 | the only differences are the 3 new untracked files: the router, the integration config and the new test module. **Every pre-existing user change is untouched** |

**Records:** `protected_before.json`, `protected_after.json`, `protected_compare.json` (compare exit 0), and `git_status_before.txt` / `git_status_after.txt`.

## 5. Tests

**New: `tests/test_dashboard_flagged_integration.py`, 12 / 12 passed.**

| # | test | what it proves |
|---|---|---|
| 01 | all flags disabled uses the legacy path | the shipped config routes legacy; the flagged function is never called; rendering legacy loads no experimental module |
| 02 | legacy outputs identical on the three stored analyses | via the view: legacy route == `CID.apply(CSS.analyse)`; the flagged route with default flags == legacy; `CSS.analyse` digests == baseline |
| 03 | the frozen baseline verification succeeds | `contact_stroke_baseline.py verify` exit 0; no unauthorised change; digests identical |
| 04 | service and fingerprint hashes unchanged | service sha `6aa2a68c…`; live fingerprint == the before-capture == the manifest's; `MF.verify` passes; all protected files equal |
| 05 | malformed configuration fails safe | 6 malformed integration files, a missing named file, malformed flags and an incompatible flags contract → legacy; the view renders the legacy result |
| 06 | cache keys differ when result-affecting inputs differ | every flag, the combination, the video, the labels, a contract version; deterministic; no path or name |
| 07 | switching flags cannot return stale outputs | flag A → B → A → legacy in one process; a forced failure is not cached |
| 08 | state isolated across videos and camera cuts | A, B, A equals fresh A; per-shot detector passes with disjoint frames and their own courts |
| 09 | actual frame dimensions drive court validation | 1280×720 / 720×1280 / 1920×1080 / scaled court; invalid metadata (8 kinds); unavailable and inconsistent sizes; predicted and unclipped boxes; decoded landscape and portrait videos; the real portrait upload |
| 10 | court-policy mismatch with legacy identity is reported | `POLICY_MISMATCH` / `CONSISTENT` / `NOT_APPLICABLE`; on a real analysis through the view; identity files unchanged |
| 11 | the trial UI stays separate | no production import reaches `trial_apps` or the trial modules, and the trial app imports no dashboard module |
| 12 | contact, stroke and identity surfaces unchanged | with an identity resolution, legacy and flagged-default routes give identical contact, stroke, rally and event rows; the fresh regression record has no new failure |

**Suites run after the change:**

| suite | result |
|---|---|
| `test_doubles_contact_intelligence` | 21 / 21 |
| `test_contact_inference_hardening` | 22 / 22 |
| `test_contact_stroke_increment` | 29 / 29 |
| `test_contact_evidence_diagnostics` | 20 / 20 |
| `test_contact_stroke_dashboard` | 50 / 50, including the view source rules |
| `test_production_dashboard` | 18 / 18 |
| `test_player_display_names` | 62 / 62 |
| `test_central_player_resolution` | 55 / 55 |
| `test_match_format` | 20 / 20 |
| `test_end_to_end_consistency` | 29 / 29 |
| `test_player_identity_layer` | 31 / 31 |
| `test_video_analysis_workflow` | 34 / 34 |
| `test_performance_consolidation` | 16 / 16 |
| `test_stroke_checkpoint_integration` | 13 / 13 |
| `test_production_stroke_model` | 15 / 15 |
| `test_coach_dashboard` | 75 / 76 |
| `test_interactive_dashboard` | 66 / 67 |

**The two failures are pre-existing:**

- **`test_coach_dashboard` test_16:** the player screen draws 1 chart, not 2. It fails **identically with the byte-exact pre-wiring view** loaded in place of the current one, on the same fixture (`upload_fbc41c248c`, 17 Sep).
- **`test_interactive_dashboard` test_28:** `cache_service.video_digest` returns UNKNOWN on the same 17 Sep analysis. Every input dates from August–September; it was already failing last round.

**Full regression** (`python scripts/contact_stroke_tests.py run`): 52 modules, **2,815 passed, 4 failed, 0 new failures**. The 4 are the known pre-existing ones:

- `test_bfmd_contact_recall` test_24;
- `test_rally_segmentation` test_48;
- `test_stroke_inference` online-checkpoint causal-safety;
- `test_stroke_model_training` test_11.

**Three existing tests had premises that this authorised change alters.** Each was narrowed to the new invariant and not deleted:

- **hardening test 19 / increment test 25:** "production reaches nothing in `src.contact_events`" became "production reaches only the flag-gated allow-list, and never the trial modules (`trial_*`, `timebase`, `data_usage`, `trial_apps`)".
- **increment test 27:** "no protected file differs" became "no protected file differs except an APPLIED owner-authorised one".

**Output equivalence for that one authorised file** is enforced by `verify` and by tests 02 and 03.

**No unrelated test was modified.**

## 6. Current flag values

| setting | value |
|---|---|
| integration route (`config/contact_dashboard_integration.json`) | `legacy` |
| `court_policy` | `production_first_valid` |
| `shuttle_trajectory` | `false` |
| `temporal_contact` | `false` |
| `doubles_attribution` | `false` |
| `contact_diagnostics` | `false` |
| identity mode (`config/player_identity.yaml`) | `legacy` (unchanged) |
| hybrid identity | `enabled: false` (unchanged) |

## 7. Rollback

**To turn the route off:**

1. Set `"route": "legacy"` in `config/contact_dashboard_integration.json`, or delete the file.
2. Restart the dashboard.

**To remove the wiring entirely:**

1. Copy `outputs/contact_stroke/rollback/views_contact_stroke.pre_wiring.py` over `streamlit_app/dashboard/views/contact_stroke.py`. Its sha256 `6d01f8bf…` is the recorded baseline.
2. Restart.
3. Run `python scripts/contact_stroke_baseline.py verify`, which should exit 0 with no changed file.

Full procedure: `DOUBLES_CONTACT_ROLLBACK.md`.

## 8. Evaluation

**Predictive evaluation remains `PREDICTIVE_EVALUATION_BLOCKED`.** It needs:

- consented footage;
- two independent contact annotators and a separate adjudicator;
- a frozen labelled dataset;
- your authorisation.

**Doubles attribution additionally needs** annotations naming the player who made each contact.

**Nothing was trained, calibrated or evaluated,** and no consumed final-test data was read. Every number in the dry run is a development diagnostic.
