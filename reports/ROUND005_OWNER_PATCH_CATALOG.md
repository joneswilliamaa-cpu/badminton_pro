# Round 005: owner patch catalog

For the project owner, who decides whether each patch is applied, and the engineer who applies it. Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, A3.

**None of these patches is applied.** Each one waits for the decision named beside it in `ROUND005_OWNER_DECISION_REGISTER.md`. Each was validated on a scratch copy of the code, never on the working tree (`ROUND005_OWNER_PATCH_VALIDATION.json`).

## How to apply one (after your decision)

```
python -X utf8 scripts/owner_patch.py check  reports/round005_owner_patches/P01.json
python -X utf8 scripts/owner_patch.py apply  reports/round005_owner_patches/P01.json --confirm --decision-ref "<your decision note>"
python -X utf8 scripts/owner_patch.py revert reports/round005_owner_patches/P01.json --confirm   # rollback
```

How the tool behaves:
- **Hash guard.** Each patch records the SHA-256 of every file before and after. `apply` refuses with HASH MISMATCH, writing nothing, if a file has changed since the patch was prepared. `revert` restores the exact bytes.
- **Line endings are kept.** `git apply` is deliberately not used: with `core.autocrlf=true` it rewrote whole files.
- **After applying:** run the listed tests, then the full regression (`scripts/guarded_regression.py run`). Then regenerate the packaging context: `validate_docker_context.py --write-dockerignore`, then `--write-manifest`.
- **Two patches on one file.** P05 and P08 both edit `docker-compose.yml`. After applying one, the other is refused by its hash guard and must be rebuilt from the new file. It is never misapplied.

## Catalog

| Patch | Decision | Title | Files | Validated | New test failures if applied | Re-freeze |
| --- | --- | --- | --- | --- | --- | --- |
| P01 | 1d | N4: experimental label on every distance and speed metric tile | `streamlit_app/dashboard/components/metric_card.py` | apply / exact revert / tamper refused | none | no |
| P02 | 1e | N5: enforce the video container signature on the single-user upload path | `streamlit_app/services/pipeline_service.py` | apply / exact revert / tamper refused | tests/test_upload_single_user.py: 12; src/tests/test_streamlit_dashboard.py: 76 | no |
| P03 | 2 | Blank the legacy player_id for UNCERTAIN and HITTER_UNKNOWN contacts | `streamlit_app/services/hitter_evidence_service.py` | apply / exact revert / tamper refused | tests/test_contact_attribution.py: 02, 04; tests/test_hitter_pipeline_integration.py: 02, 10 | no |
| P04 | 5 | Per-run stopwatch and failure counter in src/unified_pipeline.py (O7, O19) | `src/unified_pipeline.py` | apply / exact revert / tamper refused | none | **yes**: the current bytes are recorded in 82 snapshot records under `outputs/contact_stroke/dashboard_wiring/` (`protected_*.json`); earlier rounds treat the file as hash-pinned (`OWNER_PATCH_REQUIRED.md` 2.3) |
| P05 | 15 | Resource limits for the app container as required, owner-set values | `deploy/secure/docker-compose.yml` | apply / exact revert / tamper refused | none | no |
| P06 | 16 | Match report: per-player counts by hitter state beside the decoder table | `streamlit_app/services/match_report_service.py` | apply / exact revert / tamper refused | none | no |
| P07 | 18 | Serialise display-name writes inside player_display_service (root fix) | `streamlit_app/services/player_display_service.py` | apply / exact revert / tamper refused | none | no |
| P08 | 19 | Give the production container a writable, persistent data volume | `deploy/secure/docker-compose.yml`<br>`Dockerfile` | apply / exact revert / tamper refused | none | no |
| P09 | 1a/1b/1c | Reject the round-004 edits to your three files (restore their pre-round-004 bytes) | `streamlit_app/services/event_report_service.py`<br>`streamlit_app/dashboard/views/players.py`<br>`streamlit_app/dashboard/views/overview.py` | apply / exact revert / tamper refused | tests/test_identity_warnings.py: 13 | no |
| P10 | 21 | Upgrade three runtime pins with published security fixes (certifi, pillow, urllib3) | `requirements/runtime.lock.txt` | apply / exact revert / tamper refused | none | no |

## Patches

### 1. P01 (decision 1d): N4: experimental label on every distance and speed metric tile

- Expected behaviour: Every metric tile for movement_distance, average_speed or maximum_speed (Overview, Players, Performance, Compare) shows 'Experimental estimate: tracking noise is known to inflate this value.' under the value. Other tiles are unchanged. Measured before the patch: the Overview tiles 'Movement Distance 151.27 m', 'Average Speed 1.65 m/s' and 'Maximum Measured Speed 4.00 m/s' carry no label.
- Your files touched: none
- Risk if accepted: wording appears on more tiles; a test that freezes tile HTML may need its expected text updated
- Risk if rejected or delayed: distance and speed tiles keep looking like established physical measurements
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P01.diff`. Patch record: `reports/round005_owner_patches/P01.json` (sha256 `5227fe483f2cdce3`).
- `streamlit_app/dashboard/components/metric_card.py`: LF, before `3c3405eded3d91da`, after `3ee4d925b6769de0`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_output_safety.py`: 15/1, then 15/1
  - `src/tests/test_dashboard_pillars.py`: 51/0, then 51/0
  - `src/tests/test_coach_dashboard.py`: 76/0, then 76/0
  - `tests/test_movement_smoothing.py`: 15/0, then 15/0
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_output_safety.py` test_15_every_reviewed_entry_still_matches_a_real_sink
- Note: The coach insight cards ('Movement', 'Speed') are not covered: their text comes from the Coach templates, whose validators are pinned. The page-level limitation bullet already states the limitation on Overview.

### 2. P02 (decision 1e): N5: enforce the video container signature on the single-user upload path

- Expected behaviour: A local (single-operator) upload whose bytes do not start like a video container is refused before it is stored, as the multi-user path already does. Real videos are unaffected.
- Your files touched: `streamlit_app/services/pipeline_service.py`
- Risk if accepted: a test that uploads non-video bytes through the single-user path fails until its payload carries a video header (see the validation record)
- Risk if rejected or delayed: locally, a renamed non-video is stored and only refused when decoded
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P02.diff`. Patch record: `reports/round005_owner_patches/P02.json` (sha256 `9e1a584dcf0ec6b4`).
- `streamlit_app/services/pipeline_service.py`: CRLF, before `f3aa04b4c1022bae`, after `62f3ecc9dba734fe`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_upload_single_user.py`: 13/0, then 12/1
  - `tests/test_upload_isolation.py`: 17/0, then 17/0
  - `src/tests/test_streamlit_dashboard.py`: 110/0, then 109/1
  - `tests/test_security_round005.py`: 12/1, then 12/1
- Newly failing when applied (these tests encode the current behaviour; updating them is part of accepting): `tests/test_upload_single_user.py` test_12_the_single_user_path_records_that_the_signature_check_is_not_enforced; `src/tests/test_streamlit_dashboard.py` test_76_a_streamed_upload_hashes_what_it_writes
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_security_round005.py` test_13_no_live_store_was_touched

### 3. P03 (decision 2): Blank the legacy player_id for UNCERTAIN and HITTER_UNKNOWN contacts

- Expected behaviour: After the hitter layer runs, a contact, stroke, event or rally step whose hitter is UNCERTAIN or HITTER_UNKNOWN has player_id None. Older surfaces that read player_id (match report, CSV, per-side tables built from result_for) then show 'Unattributed' instead of the decoder's guess. decoder_player_id keeps the guess for audit. The pinned contact service and its own per-side table are not touched.
- Your files touched: none
- Risk if accepted: per-side contact totals on older surfaces fall (uncertain contacts move to 'Unattributed'); tests that assert the legacy value need review
- Risk if rejected or delayed: older surfaces keep showing the decoder's guess for uncertain contacts
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P03.diff`. Patch record: `reports/round005_owner_patches/P03.json` (sha256 `9742a0b60b7bd1ab`).
- `streamlit_app/services/hitter_evidence_service.py`: LF, before `3ff13ae05d95ff8a`, after `aa7cf00f0026c554`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_contact_attribution.py`: 16/3, then 14/5
  - `tests/test_hitter_pipeline_integration.py`: 16/4, then 14/6
  - `tests/test_canonical_rally_contract.py`: 14/1, then 14/1
  - `tests/test_dashboard_flagged_integration.py`: 0/1, then 0/1
- Newly failing when applied (these tests encode the current behaviour; updating them is part of accepting): `tests/test_contact_attribution.py` test_02_an_incorrect_attribution_is_uncertain_and_counted_for_nobody, test_04_multiple_possible_hitters_keep_both_candidates_and_name_none; `tests/test_hitter_pipeline_integration.py` test_02_after_a_missed_contact_the_sequence_alone_names_nobody, test_10_doubles_partner_overlap_downgrades_a_named_hitter_to_uncertain
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_contact_attribution.py` test_13_the_report_carries_the_split_and_labels_the_legacy_counts, test_15_the_coach_states_the_split_when_contacts_are_not_attributed, test_16_the_pages_show_the_split; `tests/test_hitter_pipeline_integration.py` test_16_the_accessor_every_page_uses_returns_contacts_with_a_hitter_state, test_17_the_pinned_contact_service_and_decoder_were_not_edited, test_18_the_canonical_rally_set_carries_the_same_states, test_19_the_contact_and_stroke_page_shows_the_states_and_the_counts; `tests/test_canonical_rally_contract.py` test_15_on_the_generated_analysis_every_consumer_reports_the_same_rallies

### 4. P04 (decision 5): Per-run stopwatch and failure counter in src/unified_pipeline.py (O7, O19)

- Expected behaviour: Each run() starts with fresh stage timing and failure counts, so a warm instance reports its own run (about 295 ms per stage) rather than an accumulated 593 / 889 ms. Detection, tracking and every output record are unchanged.
- Your files touched: `src/unified_pipeline.py`
- Risk if accepted: the file is hash-pinned: applying it fails the pins listed in the validation record until the owner re-freezes them
- Risk if rejected or delayed: stage timing and failure counts stay wrong on reused instances; the benchmark keeps working around it with per-run deltas
- Reversible: yes. Re-freeze required: yes.
- Diff: `reports/round005_owner_patches/P04.diff`. Patch record: `reports/round005_owner_patches/P04.json` (sha256 `f1cd43d4c587fc24`).
- `src/unified_pipeline.py`: CRLF, before `a1c03f4ebc21de88`, after `f3f6eff0c3059871`
- Tests run on the copy (baseline passed/failed, then patched):
  - `src/tests/test_unified_pipeline.py`: 13/0, then 13/0
  - `tests/test_full_validation_pipeline.py`: 0/8, then 0/8
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_full_validation_pipeline.py` test_01_one_record_per_frame_on_the_source_timeline, test_02_a_25_fps_source_is_timed_at_25_fps, test_03_stage_contracts_hold_on_every_record, test_04_records_persist_and_reload_identically, test_05_annotated_video_has_one_frame_per_record, test_06_handles_and_gpu_memory_are_released, test_07_a_corrupt_input_fails_cleanly_and_the_next_run_succeeds, test_08_the_gate_follows_the_owner_policy_and_refuses_under_records

### 5. P05 (decision 15): Resource limits for the app container as required, owner-set values

- Expected behaviour: docker compose refuses to start the app until APP_CPU_LIMIT and APP_MEMORY_LIMIT are set; the values are the owner's (no value is chosen by this patch). Stop grace period defaults to 60 s so a running request can finish.
- Your files touched: none
- Risk if accepted: the deployment needs two more settings; a GPU reservation is separate
- Risk if rejected or delayed: one runaway analysis can starve the host; the release gate condition resource_limits stays PENDING_OWNER_ACTION
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P05.diff`. Patch record: `reports/round005_owner_patches/P05.json` (sha256 `5243dfcd8fe6f07d`).
- `deploy/secure/docker-compose.yml`: LF, before `673fdf15f08fb521`, after `8ae0e32ed9f26d33`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_secure_deployment.py`: 14/0, then 14/0
  - `tests/test_production_release_gate.py`: 12/0, then 12/0
- Note: Not validated with Docker (PENDING_DOCKER). The release gate also needs config/production_resource_limits.json written by the owner.

### 6. P06 (decision 16): Match report: per-player counts by hitter state beside the decoder table

- Expected behaviour: The match report JSON gains the same 'hitter_attribution' block the event report has (per player: confirmed and inferred kept apart; uncertain and unknown counted as not attributed), and labels its existing per-player table as the side decoder's assignment.
- Your files touched: `streamlit_app/services/match_report_service.py`
- Risk if accepted: the JSON export gains two keys; a consumer with a strict schema may need it
- Risk if rejected or delayed: the match report and the event report disagree about who hit what
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P06.diff`. Patch record: `reports/round005_owner_patches/P06.json` (sha256 `aff04d97d8bd7e2b`).
- `streamlit_app/services/match_report_service.py`: LF, before `71a23fc8697e0bdb`, after `f62036babf5de378`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_contact_attribution.py`: 16/3, then 16/3
  - `tests/test_stroke_report_diagnostics.py`: 5/9, then 5/9
  - `src/tests/test_match_format.py`: 18/2, then 18/2
  - `src/tests/test_production_dashboard.py`: 16/2, then 16/2
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_contact_attribution.py` test_13_the_report_carries_the_split_and_labels_the_legacy_counts, test_15_the_coach_states_the_split_when_contacts_are_not_attributed, test_16_the_pages_show_the_split; `tests/test_stroke_report_diagnostics.py` test_01_the_served_classifier_runs_on_every_eligible_two_player_contact, test_02_the_feature_window_has_the_shape_the_checkpoint_expects, test_03_class_indices_statuses_and_outcomes_map_without_a_gap, test_07_a_model_that_did_not_load_is_reported_as_unavailable, test_08_a_court_that_fails_the_check_is_named_and_no_label_is_forced, test_09_the_same_rally_on_a_sound_court_passes_and_classifies, test_10_the_live_report_never_leaves_the_model_field_blank, test_11_the_diagnostics_change_nothing_and_load_no_model, test_14_an_inconsistent_cross_check_shows_no_per_contact_verdict; `src/tests/test_match_format.py` test_01_the_format_is_measured_and_never_defaulted, test_05_doubles_half_statistics; `src/tests/test_production_dashboard.py` test_01_the_navigation_is_exactly_the_nine_production_pages, test_07_no_production_page_can_emit_the_obsolete_classifier_message

### 7. P07 (decision 18): Serialise display-name writes inside player_display_service (root fix)

- Expected behaviour: Renames in one process can no longer overwrite each other. Round 005 measured 20 of 20 trials losing a name with 2 simultaneous writers. The guard already serialises writes in every enforced (multi-user) process; this patch covers the single-operator path and any caller that bypasses the guard. Several processes sharing one store would still need a file lock.
- Your files touched: `streamlit_app/services/player_display_service.py`
- Risk if accepted: none known; writes wait for one another (milliseconds)
- Risk if rejected or delayed: outside an enforced process, simultaneous renames can still be lost
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P07.diff`. Patch record: `reports/round005_owner_patches/P07.json` (sha256 `ceb7285d4f9e12ee`).
- `streamlit_app/services/player_display_service.py`: LF, before `ab579086c6e5cfaf`, after `dfc8bda64705d70a`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_security_round005.py`: 12/1, then 12/1
  - `src/tests/test_player_display_names.py`: 62/0, then 62/0
  - `tests/test_player_naming.py`: 10/0, then 10/0
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_security_round005.py` test_13_no_live_store_was_touched

### 8. P08 (decision 19): Give the production container a writable, persistent data volume

- Expected behaviour: In the compose deployment the app's root filesystem is read-only and only /data/uploads and /data/access are writable, but the app writes to /app/outputs (uploads, analyses, the name store, scoreboards). The patch mounts a named volume at /app/outputs, creates it owned by the runtime user, and moves upload staging onto the same volume so the final rename stays atomic.
- Your files touched: none
- Risk if accepted: needs a Docker build to confirm; backups must now include the appdata volume
- Risk if rejected or delayed: as configured, the production container cannot store an upload or an analysis (static finding R5-D1; not run: PENDING_DOCKER)
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P08.diff`. Patch record: `reports/round005_owner_patches/P08.json` (sha256 `60f077ef4c2d2413`).
- `deploy/secure/docker-compose.yml`: LF, before `673fdf15f08fb521`, after `d3f6951394a10030`
- `Dockerfile`: LF, before `b698a28c51382121`, after `dd6e34c3c1fdbd88`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_secure_deployment.py`: 14/0, then 14/0
  - `tests/test_asset_governance.py`: 18/1, then 18/1
  - `tests/test_release_readiness.py`: 18/3, then 18/3
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_asset_governance.py` test_16_the_committed_records_are_consistent_and_the_real_context_passes; `tests/test_release_readiness.py` test_01_the_real_registry_is_complete_valid_and_approves_nothing, test_15_the_manifest_equals_the_resolved_context_and_the_closure, test_19_the_runtime_lock_is_minimal_pinned_and_complete
- Note: P05 and P08 both edit docker-compose.yml: apply one, then rebuild the other from the new file (each is guarded by the file hash, so the second is refused rather than misapplied).

### 9. P09 (decision 1a/1b/1c): Reject the round-004 edits to your three files (restore their pre-round-004 bytes)

- Expected behaviour: Restores event_report_service.py, views/players.py and views/overview.py to the exact bytes they had before round 004: the report's hitter section, the swap warnings on Players and Overview, and the refused-rename message are removed. Apply only the files of the decisions you reject (edit the patch file to keep only those entries).
- Your files touched: `streamlit_app/services/event_report_service.py`, `streamlit_app/dashboard/views/players.py`, `streamlit_app/dashboard/views/overview.py`
- Risk if accepted: the round-004 tests that pin these surfaces fail by design (listed in the validation record); removing them is part of the rejection
- Risk if rejected or delayed: (this patch IS the rejection) keeping the edits is the current state
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P09.diff`. Patch record: `reports/round005_owner_patches/P09.json` (sha256 `c096bca9b711d215`).
- `streamlit_app/services/event_report_service.py`: LF, before `fab6cdc6a0bbb8f5`, after `8e3b179a9a5a9268`
- `streamlit_app/dashboard/views/players.py`: LF, before `898afab51834532d`, after `381ab2f637ff0e34`
- `streamlit_app/dashboard/views/overview.py`: LF, before `dc41a0c8d55f8cf7`, after `d7e5551c86cc73f7`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_contact_attribution.py`: 16/3, then 16/3
  - `tests/test_identity_warnings.py`: 15/0, then 14/1
  - `tests/test_doubles_identity_integration.py`: 17/0, then 17/0
- Newly failing when applied (these tests encode the current behaviour; updating them is part of accepting): `tests/test_identity_warnings.py` test_13_every_page_that_names_players_draws_the_warning
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_contact_attribution.py` test_13_the_report_carries_the_split_and_labels_the_legacy_counts, test_15_the_coach_states_the_split_when_contacts_are_not_attributed, test_16_the_pages_show_the_split

### 10. P10 (decision 21): Upgrade three runtime pins with published security fixes (certifi, pillow, urllib3)

- Expected behaviour: The production image installs certifi 2026.10.18, pillow 13.0.0 and urllib3 2.8.0, the lowest versions that fix every advisory OSV lists for the current pins (60 distinct advisories: certifi 1, pillow 56, urllib3 3; ROUND005_DEPENDENCY_SCAN.json).
- Your files touched: none
- Risk if accepted: pillow 13 is a major version: Streamlit and reportlab compatibility must be confirmed by installing it and running the full regression and an image build (NOT_VALIDATED here); the development and inference locks pin the same versions and should move together
- Risk if rejected or delayed: the image ships packages with known, fixed vulnerabilities
- Reversible: yes. Re-freeze required: no.
- Diff: `reports/round005_owner_patches/P10.diff`. Patch record: `reports/round005_owner_patches/P10.json` (sha256 `8af126be939ace94`).
- `requirements/runtime.lock.txt`: LF, before `88b5a3ba8f6cab0c`, after `ca1b95b0f6647458`
- Tests run on the copy (baseline passed/failed, then patched):
  - `tests/test_release_readiness.py`: 18/3, then 18/3
  - `tests/test_production_release_gate.py`: 12/0, then 12/0
- Not observable on the copy (these fail there before patching, because the copy has no outputs/ records): `tests/test_release_readiness.py` test_01_the_real_registry_is_complete_valid_and_approves_nothing, test_15_the_manifest_equals_the_resolved_context_and_the_closure, test_19_the_runtime_lock_is_minimal_pinned_and_complete
- Note: A dependency manifest change: not applied. Validation on the scratch copy checks only that the lock still parses and the packaging tests pass; compatibility needs an install.

## Decisions with no patch

| Decision | Why no patch |
| --- | --- |
| 3 (label wording) | depends on the wording you choose |
| 4 (in-file checks in `pipeline_service.py`) | your file holds uncommitted work and defines `load_analysis` twice; the checks would duplicate the boundary's. Best written against your committed version |
| 6 (O20 wording) | wording only |
| 7, 8, 9 to 14, 15b, 17 | configuration, infrastructure, people or approvals, not code |
| 20 (ADMIN permissions) | a policy choice; one line in `streamlit_app/security/policy.py` once decided |
| 22, 23 | design choices; prepared on request |

P09 restores whole files. `views/players.py` carries both N2 (1b) and N3 (1c), so rejecting only one of them needs a patch for that file built from your decision.
