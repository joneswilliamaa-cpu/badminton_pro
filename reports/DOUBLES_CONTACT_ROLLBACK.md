# Doubles contact intelligence: rollback

**For:** whoever operates the coach dashboard, and the project owner.

**Date:** 2026-10-10.

## 1. Current state (updated 2026-10-10, after the Option A wiring)

- **Service and fingerprint:** `streamlit_app/services/contact_stroke_service.py` is byte-identical to its recorded baseline (sha256 `6aa2a68c…`). The stroke pipeline fingerprint and the frozen external-validation manifest are unchanged.
- **The view is edited (authorised).** `streamlit_app/dashboard/views/contact_stroke.py` routes through `streamlit_app/services/contact_analysis_router.py`. Its pre-change copy is `outputs/contact_stroke/rollback/views_contact_stroke.pre_wiring.py` (sha256 `6d01f8bf…`, equal to the recorded baseline).
- **Everything is off.** The route is `legacy` (`config/contact_dashboard_integration.json`) and all five experimental flags are at their defaults (`config/contact_production_flags.json`). So the page runs the unchanged legacy cached function, and the legacy route imports no module of `src/contact_events` (test 01).
- **Identity:** `player_identity.mode: legacy`, hybrid identity `enabled: false`; neither was touched.

## 2. How to roll back

The view is wired (Option A). §2.1 and §2.1b switch behaviour off without touching code; §2.2 removes the wiring.

### 2.1 Turn the behaviour off (seconds, no code change)

1. Set every flag in `config/contact_production_flags.json` back to its default:
   - `court_policy: production_first_valid`;
   - the four booleans `false`.
   Alternatively, **delete the file**: a missing file means every default. If `CONTACT_PRODUCTION_FLAGS` is set in the dashboard's environment, unset it. A named file that is missing is a configuration error, and that also yields every default.
2. **Restart the dashboard process.**
   - The flags are read once per process. The restart is what applies the change, and it also empties the in-memory `st.cache_data` that may hold results computed under the old flags.
   - Restart only a process you have confirmed is this project's dashboard. Do not kill by port alone.
3. **Verify:**
   - `python scripts/contact_stroke_baseline.py verify` → exit 0;
   - `python tests/test_doubles_contact_intelligence.py` → test_17 and test_18 pass.

**After this, results carry no `contact_flags`, `court_plan`, `shuttle_trajectory`, `contact_candidates`, `doubles_attribution`, `contact_diagnostics` or `stroke_gate` key.** Test 18 proves that a rollback to defaults returns the production digest, with no experimental key, in the same process after a reload.

### 2.1b Route the page back to legacy (seconds, no code change)

1. Set `"route": "legacy"` in `config/contact_dashboard_integration.json`, or delete the file.
   - A missing default file means legacy.
   - An invalid file also means legacy (`INTEGRATION_CONFIG_INVALID`).
   - If `CONTACT_DASHBOARD_INTEGRATION` is set in the dashboard's environment, unset it.
2. Restart the dashboard. The route is read once per process, and the restart also empties both caches.

**Even without a restart, the legacy cache cannot hold a flagged result.** The two routes cache in separate functions.

### 2.2 Remove the wiring itself

- **The view (as wired 2026-10-10):**
  1. Copy `outputs/contact_stroke/rollback/views_contact_stroke.pre_wiring.py` over `streamlit_app/dashboard/views/contact_stroke.py`. The sha256 must read `6d01f8bf04b6cd63…`, the value recorded in `production_baseline.json`.
  2. Set the view entry in `outputs/contact_stroke/production_change_authorisations.json` to `REVERTED_NOT_APPLIED`.
  3. Restart.
  4. Run `python scripts/contact_stroke_baseline.py verify`. It should exit 0 with `files_changed: []`.
  5. Optionally, delete `streamlit_app/services/contact_analysis_router.py` and `config/contact_dashboard_integration.json`; nothing else imports them.
- **If the service was re-edited** under a re-frozen manifest:
  - restore it from `outputs/contact_stroke/rollback/contact_stroke_service.pre_doubles.py`, which is byte-exact with sha256 `6aa2a68c0745b745…`;
  - restore the external-validation manifest to the version frozen before the re-freeze (it will need its own backup at that time);
  - run `MF.verify`.

### 2.3 What a rollback never touches

- **Stored analyses:** perception is not re-run, and records are only read.
- **Trial results** (`outputs/contact_stroke/trial/doubles_results`) and dry-run outputs.
- **The data-usage registry, plan v1 and the consumed final-test record.**
- **Identity data, anchors and resolutions.**

## 3. State and caches

There is nothing stale to clear, because the layers hold no state outside a call:

- **No module-level cache.** Every block is computed from the call's own records.
- **Per-shot evidence:** the per-shot path gives the detector only one contiguous run's evidence per pass.
- **No cross-video leakage:** consecutive videos give the same result as fresh runs (test 18: A, B, A).
- **The flag snapshot** is per process, by design. A restart replaces it.
- **The trial app** reads JSON files only.

## 4. Artefacts kept for audit and recovery

| file | what it is |
|---|---|
| `outputs/contact_stroke/rollback/contact_stroke_service.pre_doubles.py` | byte-exact original service (`6aa2a68c…`) |
| `outputs/contact_stroke/rollback/contact_stroke_service.flag_gated_edit.reverted.py` | the reverted authorised edit, for review |
| `outputs/contact_stroke/rollback/contact_stroke_service.doubles.diff` | its diff (4 hunks) |
| `outputs/contact_stroke/production_change_authorisations.json` | the owner's authorisations, verbatim: the service edit `REVERTED_NOT_APPLIED`, the view wiring `APPLIED` |
| `outputs/contact_stroke/rollback/views_contact_stroke.pre_wiring.py` | byte-exact view before the wiring (`6d01f8bf…`) |
| `outputs/contact_stroke/dashboard_wiring/protected_before.json`, `protected_after.json`, `protected_compare.json` | every protected hash and the live stroke fingerprint, before and after the wiring |
| `outputs/contact_stroke/production_verify.pre_doubles.json` | the baseline verification taken before any change this round |
