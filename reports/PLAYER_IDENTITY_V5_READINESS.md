# Player identity V5 - production readiness

## FINAL STATUS: NOT_READY_FOR_PRODUCTION

- **Production mode: `legacy` (unchanged).**
- **V5: `v5`, candidate, frozen (V5_PREREGISTRATION.json, 2026-10-06 19:46), opt-in only.**
- **V4: `candidate`, frozen, opt-in, NOT_READY (record kept as `PRODUCTION_READINESS_V4.json`).**
- **V3: rejected (`v3_rejected`).**

**Record.**

- `outputs/player_identity_benchmark/V5_READINESS.json` (2026-10-06 20:41), also written as
  `PRODUCTION_READINESS.json`, which the production guard reads.
- Produced by `scripts/player_identity_v5_readiness.py` from measured artefacts only.
- The V4 record was archived once and is never overwritten by a re-run.

**Rules.**

- PRODUCTION_READY only if all 26 mandatory gates PASS.
- BLOCKED and NOT_EVALUATED are not PASS. Nothing was relaxed to reach a status.
- The accuracy gates (G06-G18) pass only on the new final held-out test
  (`v4_test_compilation_900`), scored once on frozen, independently double-annotated human labels.
  Those labels do not exist, so the gates are NOT_EVALUATED.
- The development, regression and consumed results are shown as supporting evidence. Their labels
  are model-made, and the consumed clips have now been seen.

**PASS 9 · FAIL 1 · BLOCKED 5 · NOT_EVALUATED 11.**

## 1. The 26 gates

| gate | status | evidence (supporting evidence is model-made) |
|---|---|---|
| G01 two independent human annotators | **BLOCKED** | `config/reviewer_registry.json` has 1 active reviewer; A and B must be two distinct registered people. Label packets are ready: dev 28, val 30, test 37 tracks. Request PENDING |
| G02 identity-annotation scope | **BLOCKED** | 0 reviewers hold `player_identity_annotation` |
| G03 disagreements resolved | **BLOCKED** | nothing to adjudicate: no annotation exists |
| G04 ground-truth hash frozen | **BLOCKED** | `ground_truth/FROZEN_HUMAN_VERIFIED_V2.json` does not exist |
| G05 new held-out test exists | PASS | perception for `v4_test_compilation_900` exists; the identity layer has never run on it (0 resolutions) |
| G06 V5 evaluated once on the held-out test | NOT_EVALUATED | no `v5_results_final.json`: the benchmark refuses the final stage while G01-G04 are blocked |
| G07 no tuning after the final test | NOT_EVALUATED | final not scored; 0 V5 amendments |
| G08 camera-cut recovery improves | NOT_EVALUATED | supporting: returning events re-identified, consumed test 3/6 -> 6/6, video5 3/6 -> 4/6, consumed validation 0/68 -> 22/68 (with 11 false merges), development 2/10 -> 2/10. Unconfirmed share on new footage 93% -> 84% and 85% -> 57% (label-free) |
| G09 same-kit teammates acceptable | NOT_EVALUATED | supporting: **FAIL**. Consumed validation: NAVY 2 and LIGHTBLUE 2 same-team merges; P1 / P2 mix the two NAVY players (F-V5-1). PASS on the consumed test (YELLOW) |
| G10 cross-team false merges zero | NOT_EVALUATED | supporting: 0 on every clip, every arm |
| G11 no singles regression | PASS | video5 IDF1 0.862 vs V4 0.805, 3 vs 3 participants; Tokyo 0.995 vs 0.995, 2 vs 2. Model-made labels: a no-regression guard, not an accuracy claim |
| G12 no doubles regression | PASS | development 0.407 vs 0.357 (7 vs 8 participants); junior 1.0 vs 1.0; consumed validation 0.550 vs 0.118 (4 vs 8); consumed test 0.997 vs 0.810. Model-made labels |
| G13 player-count accuracy | NOT_EVALUATED | supporting: consumed validation 8 -> 4 (CONSISTENT); new development 6 -> 4; development 7 and video5 3 still ANOMALY |
| G14 background not promoted | NOT_EVALUATED | supporting: 0 background observations with an id, 0 false player identities, every clip |
| G15 IDF1 acceptable | NOT_EVALUATED | supporting: V5 >= V4 on all 6 labelled clips |
| G16 coverage materially improves | NOT_EVALUATED | supporting: any-id coverage up on every cut clip. *Confirmed* coverage is below V4's on development, video5 and Tokyo, by design (the RECOVERY_PENDING window) |
| G17 switches acceptable | NOT_EVALUATED | supporting: development 9 -> 8, video5 2 -> 1, **consumed validation 5 -> 14** |
| G18 fragmentation acceptable | NOT_EVALUATED | supporting: development 7 -> 6, consumed validation 5 -> 4, others equal |
| G19 speed validation | PASS | kinematic tests pass (hardening 24/24, V4 29/29). Every published peak <= 12.42 m/s (0.3-10.8). Caveat: below the record is not athletically validated |
| G20 stroke ownership uses player_id | PASS | layer 31/31, V5 tests 24/24 (w23) |
| G21 rally ownership uses player_id | PASS | layer 31/31, hardening 24/24, V5 24/24 |
| G22 dashboard uses player_id | PASS | tests plus a live render of the development clip in V5: 7 "Player N" cards, no exceptions, no raw track ids, PLAYER_IDENTITY_ANOMALY banner (7 for 4) |
| G23 AI Coach uses validated identity | **BLOCKED** | the coach now states each player's uncertain share (28-29% live) and that identity is NOT human-validated. The identities themselves are not validated (G01-G04) |
| G24 performance budget | PASS | V5 / V4 identity time 1.00-1.27x; end-to-end FPS drop 0.66-0.93%; no torch, no CUDA, 0 extra VRAM (PLAYER_IDENTITY_V5_PERFORMANCE.md) |
| G25 all relevant tests pass | **FAIL** | 125 modules, 25 failing (section 2) |
| G26 no frozen artefact silently changed | PASS | V5, V4 and V3 registrations, FROZEN.json and FROZEN_V3_HELDOUT.json match or carry a documented amendment (V3 9, V4 4, V5 0). Pinned stroke files unchanged (layer test_29 / test_30) |

## 2. G25 in detail

125 modules ran (`v5_tests.json`, 124 + `test_player_identity_v5.py`); 25 are failing. None is
caused by V5, but they are failures, so the gate fails. **No test was edited to pass.**

**22 pre-existing.** The same test names fail in the V4 record. 20 of them also fail in the
pre-identity baseline; the other two (`test_stroke_inference`, `test_unseen_video_pipeline`)
fail in code and artefacts untouched since 2026-09-22 / 09-19.

- `test_badminton_court`, `test_bfmd_audit`, `test_bfmd_bridge`, `test_bfmd_dataset`
- `test_coach_dashboard` (test_16), `test_coach_insights`, `test_coach_intelligence_phase`,
  `test_coach_phase2`, `test_dashboard_pillars`
- `test_domain_review_ground_truth`, `test_final_freeze_gate`, `test_final_training_dataset`
- `test_governance_persistence`, `test_governance_readiness`, `test_interactive_dashboard`
- `test_project_annotation`, `test_rally_segmentation`, `test_shot_serve_dashboard`
- `test_stroke_inference`, `test_stroke_model_training`, `test_unseen_video_pipeline`
- `test_visual_disambiguation`

**1 timeout.** `test_bfmd_freeze_audit` at 40 minutes, as in the V4 run. It is a heavy BFMD data
audit with no identity dependency.

**3 parallel-run interactions.** Each passes when its module runs alone:

| test | in the suite run | alone |
|---|---|---|
| `test_player_display_names` test_42 | fails (also in the V4 run) | 62 / 0 (re-run 2026-10-06) |
| `test_coach_intelligence` test_41 | fails | 64 / 0 |
| `test_coach_dashboard` test_44 | fails | 75 / 1: only the pre-existing test_16 |

- display_names writes a shared display-name store that other modules also write.
- The two coach failures are Streamlit AppTest pages under parallel load.
- The suite result stands as recorded.

**Not caught by the runner.** The pytest-style modules `test_contact_association` and
`test_contact_detection_learned` were run under pytest: 36 + 36 passed.

## 3. Hashes

| what | sha256 |
|---|---|
| `src/identity/player_identity.py` | `2a76eb28bee0e38ca05c8d4c290193b785394a26ee8550d30dacc6ce62ef764d` |
| `src/identity/player_identity_v5.py` | `490f36a4a4b2d42ebac74a3ba102e287c9d63065518477f6d97bd47500020b66` |
| `src/identity/person_reid.py` | `c73633947e128b4f6f3280807e0eedcfdda782f4f0d1b5f5ea7c00bc61f22489` |
| `src/identity/player_identity_io.py` | `5170f6b65a3f452ffa50aaec8e81e473dded4a56622a516728aacccb455a73e6` |
| `config/player_identity.yaml` | `4541b7847ac9cb6eac85ed40cbb2ba9e21b784d1198a0852933b9ea94a5e29ea` |
| `config/reid_models.json` (ReID registry, empty) | `642faba3d8eb1b65b8c0af46c884aa401a8b6c3c926a678f2bac1bba49006fa0` |
| ReID checkpoint | **none**: no approved model |
| `scripts/player_identity_v5_benchmark.py` | `7d0a6d4a4f1dec827736d806d072eb010530a0f4628a9c68013c754ce119f968` |
| human ground truth | **none**: FROZEN_HUMAN_VERIFIED_V2.json does not exist |
| `config/reviewer_registry.json` | `07ca8dfd819edacc534949e9fe85d817618d9e1e214c26bc3d3096e934fd2136` |
| `V5_PREREGISTRATION.json` (file) | `5b783fb84cf3d429...` |

## 4. Legacy / V4 / V5 / V5 + ReID

| | legacy | V4 | V5 (no ReID) | V5 + ReID |
|---|---|---|---|---|
| status | production | candidate, NOT_READY | candidate, NOT_READY | NOT_RUN: no approved model |
| default | **yes** | no | no | - |
| cross-cut re-identification | none | none (V4 links only within a shot) | joint assignment of V4 chains to persistent players | - |
| development IDF1 | 0.312 | 0.357 | 0.407 | - |
| consumed validation IDF1 / same-team merges | 0.118 / 1 | 0.118 / 1 | 0.550 / 4 | - |
| consumed test IDF1 | 0.810 | 0.810 | 0.997 | - |
| new footage unconfirmed (dev / val) | 93% / 85% | 92% / 89% | 84% / 57% | - |
| cross-team merges | 0 | 0 | 0 | - |
| final held-out test | not run | not run | not run | not run |

## 5. What would have to happen for READY

1. **Two distinct human annotators.** The project owner registers a second reviewer in
   `config/reviewer_registry.json` and grants `player_identity_annotation` to both. They label
   the prepared packets independently. Disagreements are resolved by a human, and
   `ground_truth/FROZEN_HUMAN_VERIFIED_V2.json` is written.
2. **Fix F-V5-1 before the final test, not after.** Same-kit teammates are swapped when shirt and
   lower body saturate and pose and history create the margin.
   - The proposed V5.1 rule: a cross-cut confirmation must keep its margin on appearance-type
     channels alone.
   - It must be developed on the human-labelled NEW development segment, never on the consumed
     clips, and then re-frozen.
   - Scoring the final test with V5 as frozen would very likely fail G09 and G17.
3. **Optionally, an approved person-ReID model.** It is the only signal that could separate
   same-kit teammates. It must be licence- and provenance-checked and added to
   `config/reid_models.json` with its hash. It must never be downloaded silently.
4. **Score the final test once:**
   `python scripts/player_identity_v5_benchmark.py --stage final`.
5. **G06-G18 must then pass on it.** The suite must be green; the 22 pre-existing failing
   modules belong to other layers.
6. **Re-run** `python scripts/player_identity_v5_readiness.py`.

Until then production stays `legacy`. `mode: production` stays refused by
`config_validation.player_identity_production_allowed`. No default was switched.
