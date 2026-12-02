# Round 006: owner patch validation

For the project owner and any reviewer. Date: 2026-11-20. Task BADMINTON-PRODUCTION-READINESS-006,
workstream G.

Evidence comes in three layers:
1. **Round 005, scratch copy** (`ROUND005_OWNER_PATCH_VALIDATION.json`). Each patch was applied,
   reverted byte-exact, refused when tampered, and its tests were run before and after.
2. **Round 006, live tree.** Each target hash was re-verified with `owner_patch.py check`
   immediately before the patch was applied. The affected suites were then run on the patched
   tree under the restricted-video guard.
3. **The final full regression** (`ROUND006_ANALYTICS_TEST_RESULTS.json`).

| Patch | Decision | Checks before applying | After applying | Tests changed because the approved behaviour changed |
| --- | --- | --- | --- | --- |
| P01 experimental labels | 1d | hash check; round-005 scratch: no test change | dashboard modules pass | none |
| P02 local video check | 1e | hash check; round-005 scratch: 2 tests named | 179/180 affected-suite run (the 1 failure was a test-isolation bug in a new test, fixed); final regression | `test_upload_single_user` 12 rewritten to assert enforcement (non-video refused, nothing stored; real header stored as CONTENT_SIGNATURE_OK). `test_streamlit_dashboard` 76 payload gains a video header; its hashing assertions are unchanged |
| P03 blank legacy `player_id` | 2 | hash check; 4 tests named | as above | `test_contact_attribution` 02 and 19, `test_hitter_pipeline_integration` 02 and 10: each now asserts `player_id` is None **and** `decoder_player_id` holds the decoder's answer. Test 04 passes unchanged after the `legacy_player_id` follow-up fix |
| P04 timing counters | 5 | hash check | **broke the stroke-pipeline fingerprint** (`test_dashboard_flagged_integration` 04; every experimental stroke model and the frozen external-validation model would refuse to load) | none. **Reverted byte-exact** on the owner's informed decision |
| P05b required limits | 15a | P05 refused by its hash guard after P08 (by design); P05b rebuilt, diff shown, hash check | compose parses; `test_storage_round006` 01 | none |
| P06 match-report split | 16 | hash check | report modules pass | none |
| P07 rename lock | 18 | hash check | `test_security_round005` 02, 03 pass (guard lock + file lock) | none |
| P08 data volume | 19 | hash check | `test_storage_round006` 01 to 04 | none |
| P09 revert round-004 UI | 1a, 1b, 1c, 1f | hash check (files equal their round-004 after-state) | the three files equal their pre-round-004 bytes | `test_contact_attribution` 13 now asserts the event report has no hitter section and counts uncertain contacts as unattributed. `test_identity_warnings` 13 asserts the warning stays on Rallies and Identity diagnostics and is absent from Players and Overview |
| P10b dependencies | 21 | `pip check`, functional probe and 12 modules under both library sets: no difference | lock rescanned: 43 advisories | none |
| P11 ADMIN | 20 | hash check; diff shown | `test_authorization_round006` 01 to 03 (they fail under the old policy, checked) | none |

## Test changes

| Item | Value |
| --- | --- |
| Assertions removed without a replacement | **none** |
| Tests skipped | none |
| Tests renamed to describe the new behaviour | `test_12_the_single_user_path_enforces_the_signature_check`; `test_13_the_report_follows_owner_decisions_1a_and_2`; `test_19_the_legacy_player_id_follows_owner_decision_2`; `test_13_the_warning_appears_where_the_owner_kept_it` |
| Changed test files backed up | yes, byte-exact |
