# Round 005: analytics regression

For the project owner and the engineers who maintain the analytics. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, workstream H.

**Status: PASS on synthetic data. Real-world accuracy: NOT_EVALUATED_NO_ELIGIBLE_DATA.**
- No analytics code was changed this round. The only product changes were in `guard.py` (a
  write lock) and `shots.py` (how failures are shown).
- The owner patches that would change analytics output (P01, P03, P06, P09) are prepared and
  **not applied**.
- The legacy `player_id` behaviour is unchanged (decision 2).

## 1. Evidence (final regression `readiness005_RUN_20261118T173756`, VALID_PASS)

| Area | Modules (passed / failed) |
| --- | --- |
| Singles and doubles slots | `test_doubles_slots` 24/0, `test_doubles_slot_certainty` 13/0, `test_identity_warnings` 15/0 |
| Player tracking and identity | `test_doubles_identity_integration` 17/0, `test_court_identity_alignment` 12/0 |
| Suspected-swap warnings | `test_identity_warnings` 15/0 (no silent correction; `identity_changed: false`) |
| Contact detection and hitter attribution | `test_contact_attribution` 19/0, `test_hitter_attribution` 17/0, `test_hitter_pipeline_integration` 20/0, `test_court_side_attribution` 10/0 |
| Stroke statistics | `test_doubles_stroke_classification` 40/0, `test_doubles_stroke_model` 42/0, `test_doubles_stroke_rules` 22/0, plus the src stroke suites (3 baseline failures, unchanged) |
| Rally records | `test_canonical_rally_contract` 15/0, `test_rally_boundaries` 29/0, `test_rally_state_machine` 26/0, `test_rally_failure_isolation` 17/0, `test_rally_story_stroke` 48/0, `test_stroke_rally_dashboard` 58/0; `test_rally_segmentation` 112/1 (baseline test 48, unchanged) |
| Court position and movement | `test_court_published_homography` 5/0, `test_court_side_validation` 10/0, `test_movement_smoothing` 15/0 |
| Scoreboard | `test_scoreboard_ocr` 15/0, `test_scoreboard_edge_glyph` 3/0 |
| PDF reports and exports | `test_stroke_report_diagnostics` 14/0; `test_contact_attribution` 13 (report section) and 18 (export) |
| AI Coach | `test_coach_contract` 23/0, `test_coach_contract_004` 9/0, `test_coach_o20` 6/0, `test_coach_capabilities` 9/0; benchmark in `ROUND005_COACH_VALIDATION.md` |
| Dashboard pages (outside the runner) | the 14 known pre-existing failures, unchanged (`ROUND005_EXTERNAL_TEST_RECONCILIATION.md`) |

## 2. H1: hitter attribution

| Requirement | Evidence |
| --- | --- |
| Four statuses kept: CONFIRMED, INFERRED, UNCERTAIN, HITTER_UNKNOWN | `test_contact_attribution` 01 to 12 |
| Confirmed and inferred counted separately | `test_contact_attribution` 05, 08, 12 |
| Uncertain events never silently assigned | `test_contact_attribution` 02, 04, 07, 08, 17 |
| Unknown hitters do not distort player statistics | `test_contact_attribution` 09, 12 ("not attributed" kept separately) |
| PDF and dashboard agree | both read `contact_attribution_service` (`test_contact_attribution` 13, 16) |
| Coach uses the same evidence | `test_contact_attribution` 15 |
| Legacy `player_id` unchanged | `test_contact_attribution` 19; changing it is patch P03, decision 2 |

## 3. H2: doubles identity

| Requirement | Evidence |
| --- | --- |
| Exactly four canonical slots for doubles, two for singles | `test_identity_warnings` 01, 08, 09; `test_doubles_slots` |
| No duplicate player cards | `test_identity_warnings` 09 (duplicates give SLOT_COUNT_MISMATCH, shown as an incomplete list) |
| Suspected swaps visible | `test_identity_warnings` 02, 03, 12, 13, 15 |
| No silent identity correction | `test_identity_warnings` 10, 11 |
| Tracker ids are not permanent identities | `test_identity_warnings` 05 (listed as evidence only) |

## 4. Limits

- Synthetic analyses and scenes only. No real video was evaluated: 0 are cleared
  (`ROUND005_REAL_FOOTAGE_GATE.md`).
- The Coach's answer engine does not read the doubles warnings yet.
