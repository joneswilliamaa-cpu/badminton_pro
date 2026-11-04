# Player identity V4 - production readiness

## FINAL STATUS: NOT_READY_FOR_PRODUCTION

- **Production mode: `legacy` (unchanged).**
- **V4: `candidate`, frozen (V4_PREREGISTRATION.json), opt-in only.**
- **V3: rejected (`v3_rejected`, kept for reproduction).**

Record: `outputs/player_identity_benchmark/V4_READINESS.json`, also written as
`PRODUCTION_READINESS.json`, which the production guard reads. The V3 record is kept as
`PRODUCTION_READINESS_V3_REJECTED.json`. Produced by `scripts/player_identity_v4_readiness.py`
from measured artefacts only.

**Rules.**

- A gate PASSES only on its primary evidence.
- For the accuracy gates (3-12) that evidence is the new final held-out test scored on frozen,
  independently double-annotated labels. It does not exist yet, so those gates are
  NOT_EVALUATED. That is not PASS.
- The development, regression and consumed results are shown as supporting evidence; their
  labels are model-made.

## The 22 gates

| # | gate | status | evidence |
|---|---|---|---|
| 1 | independent human ground truth | **FAIL** | no FROZEN_V4_HUMAN.json. The reviewer registry has ONE active reviewer, so annotator A + B is impossible, and no reviewer holds a `player_identity_annotation` scope. Packets are ready (dev 28, val 30, test 37 tracks) |
| 2 | new held-out footage evaluated | **FAIL** | v4_test_compilation_900 has perception records only; the identity layer has never run on it (the benchmark refuses until human labels are frozen) |
| 3 | same-kit teammates acceptable | NOT_EVALUATED | supporting: FAIL on development (team IDF1 0.39 / 0.32, NAVY below legacy 0.322), video5 and consumed validation; PASS on junior, Tokyo, consumed test |
| 4 | no unacceptable cross-team merges | NOT_EVALUATED | supporting: 0 cross-team merges on all 6 clips |
| 5 | IDF1 not regressed | NOT_EVALUATED | supporting: V4 >= legacy on all 6 (dev +0.045, all others equal) |
| 6 | coverage not collapsed | NOT_EVALUATED | supporting: V4 >= legacy on all 6 |
| 7 | singles acceptable | **FAIL** | video5_s0: 3 participants for singles (legacy also 3); Tokyo passes. No human-labelled singles clip exists |
| 8 | doubles acceptable | NOT_EVALUATED | supporting: FAIL on development and consumed validation (8 participants for 4); PASS on junior and consumed test |
| 9 | player count correct | NOT_EVALUATED | supporting: FAIL on development (8 / 4), video5 (3 / 2), consumed validation (8 / 4); legacy identical |
| 10 | background people not promoted | NOT_EVALUATED | supporting: 0 background observations with an id and 0 false player identities on all 6 |
| 11 | identity switches not regressed | NOT_EVALUATED | supporting: V4 <= legacy on all 6 (dev 9 vs 11) |
| 12 | fragmentation not regressed | NOT_EVALUATED | supporting: V4 <= legacy on all 6 (dev 7 vs 9) |
| 13 | speed validation correct | PASS | kinematic tests pass (h15-h19, v20, v21, v27); every published peak <= 12.42 m/s (now 3.4-10.8). Caveat: below the record does not mean athletically validated |
| 14 | invalid kinematics excluded | PASS | the same tests; INVALID / UNCERTAIN steps reach no speed, distance, timeline or heatmap |
| 15 | stroke ownership uses player_id | PASS | layer test_17 |
| 16 | rally ownership uses player_id | PASS | layer test_18, hardening h21 |
| 17 | dashboard uses player_id | PASS | layer test_20, v23, h20, plus the live check: 8 persistent "Player N" cards and the PLAYER_IDENTITY_ANOMALY banner on upload_85833c4c32 |
| 18 | AI Coach uses VALIDATED persistent identities | **FAIL** | the coach reads persistent records and, after a fix found live, states identity limits correctly. The identities themselves are not validated (gate 1) |
| 19 | performance within budget | PASS | V4 2.26 / 3.10 / 3.82 ms/frame vs legacy 2.12 / 3.05 / 3.74; end-to-end FPS drop <= 0.83%; no GPU |
| 20 | all regression tests pass | **FAIL** | 124 modules, 24 still failing (next section) |
| 21 | no frozen artefact silently changed | PASS | V4 and V3 registrations match (V3: 6 documented amendments); frozen ground truths unchanged; pinned stroke files unchanged (layer test_29 / test_30) |
| 22 | benchmark labels independently reviewed | **FAIL** | every label in use is model-made; verification PENDING |

**PASS 8 · FAIL 6 · NOT_EVALUATED 8.**

## Gate 20 in detail

124 modules ran (`v4_tests.json`); 24 are still failing:

- 22 pre-existing;
- 1 timeout (`test_bfmd_freeze_audit`, at 40 minutes; a heavy BFMD data audit with no identity dependency);
- 1 parallel-run interaction.

Two pytest-style modules (`test_contact_association`, `test_contact_detection_learned`) printed no summary under the per-module runner. They were run under pytest: 36 + 36 passed.

**Introduced by the identity work and FIXED.**

- `test_video_analysis_workflow` test_15: `video_analysis_service._movement` crashed on records
  without a frame index.
- It was introduced in the hardening phase; the service is fixed and the test is unchanged
  (34/34).

**Not code defects.**

- `test_player_display_names` test_42 passes alone (62/62). It fails only when run in parallel
  with modules that write the same display-name store.

**Pre-existing, not touched by this work.** These 22 modules fail with the same test names in
the pre-identity baseline (or, for the two not in that run - `test_stroke_inference` and
`test_unseen_video_pipeline` - in code and artefacts untouched since 2026-09-22 / 09-19):

- `test_badminton_court`, `test_bfmd_audit`, `test_bfmd_bridge`, `test_bfmd_dataset`
- `test_coach_dashboard`, `test_coach_insights`, `test_coach_intelligence_phase`,
  `test_coach_phase2`, `test_dashboard_pillars`
- `test_domain_review_ground_truth`, `test_final_freeze_gate`, `test_final_training_dataset`
- `test_governance_persistence`, `test_governance_readiness`, `test_interactive_dashboard`
- `test_project_annotation`, `test_rally_segmentation`, `test_shot_serve_dashboard`
- `test_stroke_inference` (online checkpoint fitted at pre_frames 30, build uses 15)
- `test_stroke_model_training`, `test_unseen_video_pipeline` (2026-09-19 integration artefact)
- `test_visual_disambiguation`

They are failures, so the gate fails. None was edited to pass.

## V4 against the V3 failure (brief section 27)

| figure | V3 | legacy | V4 | repeats V3 collapse |
|---|---|---|---|---|
| Tokyo IDF1 | 0.214 | 0.995 | 0.995 | no |
| consumed final-test IDF1 | 0.264 | 0.810 | 0.810 | no |
| consumed final-test coverage | 0.193 | 0.680 | 0.680 | no |

## What would have to happen for READY

1. **Two distinct human annotators.** The project owner registers a second reviewer and grants
   `player_identity_annotation` to both. They label the prepared packets independently,
   disagreements are resolved by a human, and `FROZEN_V4_HUMAN.json` is written.
2. **Score the final test once:**
   `python scripts/player_identity_v4_benchmark.py --stage final`.
3. **Gates 3-12 must then pass on it.** Given the label-free diagnostics (85-93% of new-footage
   observations unassigned after camera cuts, under legacy and V4 alike) and the inherited
   player-count errors, gates 6, 8 and 9 are unlikely to pass without new work on cross-cut
   re-association.
4. **The suite must be green.** The 22 pre-existing failing modules belong to other layers.
5. **Re-run** `scripts/player_identity_v4_readiness.py`.

Until then production stays `legacy`. `mode: production` stays refused by
`config_validation.player_identity_production_allowed`.
