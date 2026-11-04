# Player identity V5.1 - production readiness

## FINAL STATUS: NOT_READY_FOR_PRODUCTION

- **Production mode: `legacy` (unchanged).** `mode: production` is refused by the guard, which
  now reads this record.
- **V5.1: `v5_1`, candidate only, NOT frozen.** No ablation arm passed the pre-declared
  development / validation gates (PLAYER_IDENTITY_V5_1_BENCHMARK.md section 2).
- **V5 and V4:** frozen candidates, NOT_READY (records archived as `PRODUCTION_READINESS_V5.json`
  and `PRODUCTION_READINESS_V4.json`).

**Record.**

- `outputs/player_identity_benchmark/V5_1_READINESS.json`, also written as
  `PRODUCTION_READINESS.json`.
- Produced by `scripts/player_identity_v5_1_readiness.py` from measured artefacts.

**Rule.** PRODUCTION_READY only if all 30 mandatory gates are PASS. BLOCKED and NOT_EVALUATED
are not PASS.

**Candidate evaluated.** V5.1 as shipped in the configuration (arm E). Supporting evidence is
model-made.

**PASS 14 · BLOCKED 7 · NOT_EVALUATED 9 · FAIL 0.** The 9 NOT_EVALUATED gates have no primary
evidence: the human-labelled final test does not exist. **The supporting evidence fails gates 11
and 13.**

## 1. The 30 gates (brief section 36)

| # | gate | status | evidence |
|---|---|---|---|
| 1 | two independent human reviewers | **BLOCKED** | 1 active reviewer in `config/reviewer_registry.json` |
| 2 | both hold `player_identity_annotation` | **BLOCKED** | 0 reviewers hold it |
| 3 | disagreement resolution complete | **BLOCKED** | no annotation exists |
| 4 | frozen ground-truth hash exists | **BLOCKED** | `ground_truth/FROZEN_HUMAN_VERIFIED_V2.json` does not exist |
| 5 | F-V5-1 fixed on development / validation | PASS | shipped V5.1: 0 WRONG cross-cut links and 0 cross-cut false merges on both development clips; compilation same-team merges 4 -> 0; validation clean (V5 on the compilation: 8 WRONG, 11 cut false merges). Model-made labels |
| 6 | dedicated F-V5-1 regression test passes | PASS | `test_player_identity_v5_1.py` 24/24 (t03 swap rejected, t04 correct teammates recovered) |
| 7 | final test untouched during tuning | PASS | no identity output of `v4_test_compilation_900` exists; the benchmark refuses the final stage |
| 8 | final test scored exactly once after freeze | **BLOCKED** | V5.1 is not frozen (no admissible arm) and the reviewer gate is blocked |
| 9 | same-kit false merges acceptable | NOT_EVALUATED | supporting: compilation same-team merges V4 1 / V5 4 / V5.1 0 |
| 10 | cross-team false merges zero | NOT_EVALUATED | supporting: 0 on every labelled clip |
| 11 | camera-cut identity coverage materially improves | NOT_EVALUATED | **supporting FAILS:** new compilation segment unconfirmed 96.9% vs V4 91.9%; compilation re-identified 0/68 (development gate DG6 FAIL). New validation segment 81.8% vs V4 88.6% |
| 12 | IDF1 improves or stays within baseline | NOT_EVALUATED | supporting: >= V4 - 0.02 on every labelled clip; compilation 0.121 vs V5 0.550 |
| 13 | coverage does not collapse | NOT_EVALUATED | **supporting FAILS:** compilation coverage 0.064 vs V4 0.128 / V5 0.563 |
| 14 | singles does not regress | PASS | video5 0.862 (V4 0.805), Tokyo 0.995 (= V4) |
| 15 | doubles does not regress | PASS | criterion vs V4: development 0.409, junior 1.0, compilation 0.121 (V4 0.118), Ashith 0.997. **Against V5 the compilation regresses (0.550 -> 0.121)** |
| 16 | player-count accuracy acceptable | NOT_EVALUATED | supporting: compilation 4 (consistent); development 7, video5 3 (anomaly) |
| 17 | background people remain excluded | NOT_EVALUATED | supporting: 0 background observations with an id on every clip |
| 18 | identity switches acceptable | NOT_EVALUATED | supporting: compilation 0 (V4 5, V5 14) |
| 19 | fragmentation acceptable | NOT_EVALUATED | supporting: compilation 0 (V4 5, V5 4) |
| 20 | speed validation passes | PASS | kinematic tests: hardening 24/24, V4 29/29, V5.1 24/24 (t23) |
| 21 | stroke ownership uses player_id | PASS | layer 31/31, V5.1 t21 |
| 22 | rally ownership uses player_id | PASS | layer 31/31, V5.1 t21 |
| 23 | dashboard uses player_id | PASS | tests + live render of a v5_1 resolution: 7 "Player N" cards, anomaly banner, no exceptions, no raw track ids (`v5_1_render_verification.json`) |
| 24 | AI Coach uses validated identity | **BLOCKED** | the coach states each player's uncertain share (24-34%) and that identity is NOT human-validated; the identities are not validated (gates 1-4) |
| 25 | annotation app is reliable | PASS | reliability tests 9/9; external-validation suite 61/61; the contract files are unchanged; running under the supervisor on 8533 |
| 26 | identity / V5.1 tests pass | PASS | V5.1 24/24, V5 24/24, V4 29/29, hardening 24/24, layer 31/31, annotation reliability 9/9 |
| 27 | no new repository regressions | PASS | 127 modules (section 2): no test fails that did not fail in the V5 run, except one that passes alone |
| 28 | performance within budget | PASS | V5.1 / V4 identity time 1.01-1.27x, end-to-end FPS drop <= 0.93%, no GPU |
| 29 | frozen artefacts unchanged | PASS | V3 / V4 / V5 registrations carry evidenced amendments (23/23 earlier-mode resolutions reproduce); pinned stroke files (layer test_30); annotation contract sha256 unchanged |
| 30 | code / config / benchmark / ground-truth hashes recorded | **BLOCKED** | code, config, benchmark, calibration, ReID registry and reviewer registry recorded; **no ground truth exists to hash** |

## 2. Gate 27 in detail

The suite ran 127 modules (`v5_1_tests.json`): 125 earlier + `test_player_identity_v5_1` +
`test_annotation_app_reliability`.

**25 modules fail, against the V5 run:**

| group | modules |
|---|---|
| same failing tests as the V5 run (pre-existing) | badminton_court, bfmd_audit, bfmd_bridge, bfmd_dataset, coach_dashboard (test_16), coach_insights, coach_intelligence_phase, coach_phase2, dashboard_pillars, domain_review_ground_truth, final_freeze_gate, final_training_dataset, governance_persistence, governance_readiness, interactive_dashboard, project_annotation, rally_segmentation, shot_serve_dashboard, stroke_inference, stroke_model_training, unseen_video_pipeline, visual_disambiguation |
| parallel-run interaction, as in V4 and V5 (62/62 alone) | player_display_names (test_42) |
| timeout, as in V4 and V5 (40 min; BFMD data audit) | bfmd_freeze_audit |
| **new against V5: a parallel-run interaction** | coach_dashboard_unified test_48 "an assigned name reaches the unified page": failed only in the parallel run; **52/52 alone, twice**. Same shared display-name store as display_names test_42 |

- `test_contact_association` and `test_contact_detection_learned` are pytest-style and print no
  runner summary. Under pytest they pass 36 + 36.
- **No test was edited to pass.**

## 3. Hashes

| what | sha256 |
|---|---|
| `src/identity/player_identity_v5_1.py` | `2fd7d962e658ea0bcb0b894a9ecefa28a8e327756aa3bf912ba46eda18ff3af3` |
| `src/identity/player_identity.py` | `04b90d0cb84f01f7b735baba0af55ea17023640c1a034ee0403a7a94352bcfd2` |
| `src/identity/player_identity_io.py` | `f7c437a38c437735867d259886d551b08cd38f398344816b922515ec47c59a73` |
| `src/identity/player_identity_v5.py` (frozen, unedited) | `490f36a4a4b2d42ebac74a3ba102e287c9d63065518477f6d97bd47500020b66` |
| `src/identity/person_reid.py` (unedited) | `c73633947e128b4f6f3280807e0eedcfdda782f4f0d1b5f5ea7c00bc61f22489` |
| `src/external_validation/annotation_safety.py` | `68688755e78b2c0a4bf3de815f7a1bd8394d41f311383c95b02dbc4d9db0d3ca` |
| `config/player_identity.yaml` | `f5a3154a0b85885d54488a6cd2819a0e7d1db7f283eadf170ad7c8a1d5a0a758` |
| `scripts/player_identity_v5_1_benchmark.py` | `16283eef8e9e14784cc442b48242fc77e5ed0aac79328d27cbe02f88c2eea38e` |
| `scripts/player_identity_v5_1_calibrate.py` | `4970f92469baa1cf3d0e515d973f7a93ac7aa8246d995ec14024cf83d9ec99f2` |
| `config/reid_models.json` (empty registry) | `642faba3d8eb1b65b8c0af46c884aa401a8b6c3c926a678f2bac1bba49006fa0` |
| ReID model | **none** |
| human ground truth | **none** |
| `config/reviewer_registry.json` | `07ca8dfd819edacc534949e9fe85d817618d9e1e214c26bc3d3096e934fd2136` |
| annotation contract `annotation.py` / `common.py` (unchanged) | `33b00580...` / `d345e998...` |

## 4. What would have to happen for READY

1. **A discriminating signal for same-kit teammates** (V5.2).
   - V5.1 shows that with colour histograms one can have zero teammate swaps or same-kit cut
     recovery, not both.
   - Candidates: an approved person-ReID checkpoint, or a jersey-name OCR channel. Each must be
     licence- and provenance-checked, never silently downloaded, and developed on new labelled
     development footage.
2. **Two human reviewers.**
   - The project owner registers a second, distinct person in `config/reviewer_registry.json` and
     grants `player_identity_annotation` to both (see `reviewer_schema`; the existing entry shows
     the form).
   - Nobody can be added on the owner's behalf.
   - They label the prepared packets in `outputs/player_identity_benchmark/ground_truth/v4_new/`
     (annotator A and B templates for the dev, val and test segments). Disagreements are
     resolved, and `FROZEN_HUMAN_VERIFIED_V2.json` is written with its sha256.
3. **An admissible arm frozen** (`--stage freeze`), then the final test scored once
   (`--stage final`).
4. **Gates 9-19 pass on the final test, and gate 24 follows from gates 1-4.**
5. **Re-run** `scripts/player_identity_v5_1_readiness.py`. Only an all-PASS record admits
   `mode: production`, and even then the default is not switched automatically.
