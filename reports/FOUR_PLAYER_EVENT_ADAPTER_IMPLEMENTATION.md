# Four-player hit events and the shared stroke interface: implementation

**Date:** 2026-10-12.

**Status:**

- adapters **`INTEGRATED_OFFLINE_ONLY`**: no production path imports them, and the use gates refuse everything except schema work and synthetic tests;
- hit-event evaluation **`NOT_EVALUATED`**;
- stroke classification **`NOT_READY`**;
- training and production **`BLOCKED`**.

**Companion reports:**

- `DRONE_BD_CONTROLAREA_AUDIT.md` (Phase A);
- `BADMINTON_HIT_DETECTION_AUDIT.md` (Phase B);
- `SHARED_STROKE_CLASSIFIER_READINESS.md` (Phase D).

## 1. What was built

| phase | deliverable |
|---|---|
| A | Drone_BD **schema-only** adapter + box metrics + use gate: `external_sources.parse_drone_bd_rows`, `box_metrics`, `require_use('drone_bd', …)` |
| B | hit-detection prediction parser + use gate: `external_sources.parse_hit_predictions`, `to_contacts`, `require_use('hit_detection', …)` |
| C | the four-player hit-event adapter `hit_event_adapter.adapt` (`four_player_hit_event/1`): predictions → `doubles_stroke_event/3` through the existing doubles pipeline |
| D | the shared classifier interface `shared_interface` (`shared_stroke_classifier_io/1`) + `NullStrokeClassifier` |
| E | `tests/test_four_player_event_adapter.py`: 17 synthetic tests covering the 16 required areas + metrics |
| F | metric functions (`box_metrics`, `hit_event_metrics`) tested on synthetic data. **No evaluation was run**: no eligible labelled data |

## 2. Files

**New:**

- `src/stroke_doubles/external_sources.py`;
- `src/stroke_doubles/hit_event_adapter.py`;
- `src/stroke_doubles/shared_interface.py`;
- `tests/test_four_player_event_adapter.py`;
- the four reports.

**Existing files modified**, each backed up byte-exact first in `outputs/stroke_classification/rollback/four_player_events_round5_20261012/`:

| file | change |
|---|---|
| `scripts/contact_stroke_tests.py` | the new suite added to the regression list |
| `tests/test_doubles_stroke_classification.py` | test_22: the new test file added to the isolation allow-list |
| `tests/test_bst_stroke_classifier.py` | test_32: the new test file added to `doubles_tooling` |

**Unchanged:**

- the doubles pipeline, contract, attribution rule, trajectory, player evidence and every config;
- `config/doubles_stroke_classification.json` (still `enabled: false`, backend null).

## 3. The adapter (Phase C)

**Data flow:**

1. **Predictions** (`{frame, label, score?}`).
2. **`parse_hit_predictions`.** Malformed rows are rejected with a reason, and `nohit` rows are counted.
3. **`to_contacts`.** Each hit becomes a `CONTACT_CANDIDATE` anchor with:
   - `frame_index = frame + frame_offset` (declared);
   - `time = frame_index / fps` (`FRAME_OVER_FPS`, `UNVERIFIED`);
   - the side **hint**;
   - the source prediction kept verbatim.
4. **Frames absent from the records** are skipped (`FRAME_NOT_IN_RECORDS`).
5. **`DoublesStrokePipeline.predict_events`**, exactly as shipped:
   - same-frame / same-id duplicates are suppressed (`contact_adapter.dedupe`);
   - hits within the event tolerance of the previous kept hit are suppressed (`WITHIN_EVENT_TOLERANCE_OF_FRAME_n`);
   - hitter: `doubles_attribution`;
   - stroke: `unsupported` for DOUBLES and UNKNOWN_FORMAT, `no_classifier` for SINGLES without a backend.
6. **The wrapper** (`four_player_hit_event/1`) adds:
   - `hit_provenance: PREDICTED`;
   - `source_prediction` (label, score typed `SOURCE_SOFTMAX_UNCALIBRATED`, source frame);
   - `side_hint` (value, half, `used_as: ATTRIBUTION_HALF_CONSTRAINT_ONLY`);
   - `side_hint_agreement` (AGREES / DISAGREES / NOT_COMPARABLE);
   - `players_at_hit`: every player row at the hit frame, each with its own track id, box, provenance, detection confidence, pose status, upper-body keypoints (an invisible joint is null, never guessed) and their count, and court position; plus the count of players, `four_players_present`, `over_capacity` and duplicate ids. Full COCO-17 sequences over the window come from `shared_interface.build_input`;
   - the shuttle trajectory over the attribution window, statuses verbatim;
   - `hitter_is_dataset_identity: false`.

**Rules the tests enforce:**

| rule | how |
|---|---|
| near / far never becomes A / B / C / D | the hint only makes the other half ineligible, in a shot with a validated court. **Without a validated court the hint is inert**, so a wrong near / far prediction is not caught (test 07 records this) |
| ambiguity → `unknown_hitter` | two same-half players equally close → `AMBIGUOUS_NEAREST_PLAYERS` (test 07) |
| observed vs predicted | the hit is always PREDICTED; tracker `predicted` boxes stay `predicted`; only OBSERVED shuttle points are evidence (tests 04, 09, 12) |
| per-player sequences independent | `pipeline.player_sequence`, one track id each (test 09; doubles test 06) |
| duplicates | the pipeline's existing policy, every suppression reported (test 08) |
| formats | SINGLES / DOUBLES / UNKNOWN_FORMAT preserved; UNKNOWN fails closed (test 10) |
| no hard-coded paths, hidden fetches or services | inputs are in-memory rows; the network / framework scan covers the new modules (test 16) |

**Fields rejected:**

- any source field other than `frame`, `label` or `score` (counted in `rejected_fields`, never carried);
- the source score as the event's confidence (it stays beside the event).

**Conversions** are listed in `BADMINTON_HIT_DETECTION_AUDIT.md` §6 and `DRONE_BD_CONTROLAREA_AUDIT.md` §5.

## 4. Interfaces and versions

| name | version |
|---|---|
| source schemas + gates | `external_sources/1` |
| adapter output | `four_player_hit_event/1` (wraps `doubles_stroke_event/3`, unchanged) |
| classifier I/O | `shared_stroke_classifier_io/1` (`…_input/1`, `…_output/1`) |

## 5. Deliberately not done

- No dataset, video or checkpoint was fetched or loaded. No notebook was executed. No TensorFlow was installed.
- No stroke class, hitter or identity was inferred from boxes, control-area labels or near / far.
- No model, no fake prediction, no training.
- No production config changed; nothing enabled; no gate bypassed.

## 6. Tests

**Run:** `.venv313/Scripts/python.exe -X utf8 tests/test_four_player_event_adapter.py`

| # | test | required area |
|---|---|---|
| 01 | four-player parsing (Drone_BD slots; four players at the hit, own ids) | 1 |
| 02 | invalid / missing boxes rejected, never repaired | 2 |
| 03 | frame offset, fps time, frames outside the records, non-integer offset | 3 |
| 04 | shuttle gaps: non-OBSERVED points are not evidence; Drone_BD unlabelled frames | 4 |
| 05 | near / far vocabulary, rejection of other labels, hint mapping | 5 |
| 06 | `nohit` rows counted, not events | 6 |
| 07 | attribution: candidate, wrong half → unknown, ambiguity → unknown, inert hint without a court | 7 |
| 08 | duplicates: the same frame and within tolerance | 8 |
| 09 | missing pose, occlusion, predicted boxes; visibility masks | 9 |
| 10 | SINGLES / DOUBLES / UNKNOWN_FORMAT through both layers | 10 |
| 11 | window boundaries: record start, camera cut, invalid half windows, zero window | 11 |
| 12 | provenance: hit PREDICTED, contact unvalidated, scores typed; predicted boxes in box metrics | 12 |
| 13 | malformed prediction and Drone_BD rows; rejected source fields | 13 |
| 14 | JSON round-trip; output invariants (no A–D, no score without a class, never validated) | 14 |
| 15 | licence / eligibility gates; the shipped config keeps the pipeline DISABLED | 15 |
| 16 | write audit hook, protected-file hashes, import isolation, no framework / network code | 16 |
| 17 | hit-event metrics on synthetic frames (matcher, duplicates, timing, side accuracy only with side truth) | Phase F |

**Focused results** (after the files were applied):

```
.venv313/Scripts/python.exe -X utf8 tests/test_four_player_event_adapter.py      17 passed, 0 failed
.venv313/Scripts/python.exe -m pytest -q tests/test_four_player_event_adapter.py 17 passed
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_stroke_classification.py  35 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 tests/test_bst_stroke_classifier.py          36 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 tests/test_s2_doubles_dataset.py             12 passed, 0 failed
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_dataset_inspection.py     7 passed, 0 failed
```

The inspection suite prints one ffmpeg `moov atom not found` line. It comes from a local video's container probe and was already in the previous run's log; it is not new.

**Before the files were applied**, the suite was run against the repository with the staged modules overlaid (nothing copied in) while the previous regression was running: 17 / 17.

**Mutation check** (session-local script, not in the repository): 28 mutants of the three new modules. Examples: hint swapped, gate opened, predicted boxes counted, evidence on every shuttle point, `validated` allowed, any hitter id accepted. **28 / 28 killed**; the unmutated suite passes 17 / 17.

## 7. Isolation

- **Doubles test_22 and BST test_32** allow-list the new test file. **Nothing else imports `src.stroke_doubles`.**
- **The new test's own scan:** no module in `src`, `streamlit_app`, `scripts`, `player_tracking` or `config` (outside the package) names the three new modules.

## 8. Full regression, gates and protected files

**Order followed.** The previous round's regression (`datasets4_RUN_20261012T185907`) was already running when this work began. Nothing was copied into the repository and no competing run was started until it finished and was recorded (`VALID_PASS`, 63 / 63 modules, 3,012 passed, 0 new failures). Only then were the backups taken and the files applied.

**Run `fourplayer5_RUN_20261012T202535`:** `scripts/contact_stroke_tests.py run` (`.venv313`, Python 3.13.14), 20:25–21:48 IST. Exactly one run.

| | result |
|---|---|
| verdict (`scripts/contact_regression_record_check.py`) | **`VALID_PASS`**; the known-invalid control record still fails (`INVALID_INCOMPLETE`) |
| modules | 64 / 64 executed (the 63 before + the new suite); 0 incomplete; 0 startup crashes |
| tests | 3,029 passed, 4 failed. The 4 are the pre-existing baseline failures: `bfmd_contact_recall` test_24, `rally_segmentation` test_48, `stroke_inference` online-checkpoint check, `stroke_model_training` test_11 |
| new failures | **0** (47 existing modules compared) |
| the new suite inside the run | `tests/test_four_player_event_adapter.py`: 17 passed, 0 failed |
| release gates (`scripts/contact_release_gates.py`) | `regression_tests` PASS; release state **`INTEGRATED_DISABLED`** (unchanged). Still FAIL: `acceptance_criteria_authorised`, `rights_cleared_independent_dataset`, `no_unresolved_critical_defects`, `human_approval_before_activation`. Still NOT_RUN: `independent_evaluation_passed`, `singles_and_doubles_documented` |
| rollout gate (`scripts/contact_rollout_gate.py`) | live state **`LEGACY_ALL_OFF`**, no violations |
| protected files | `dashboard_wiring_protection.py compare datasets4_after fourplayer5_after`: 59 compared, **0 changed**; live fingerprint identical; manifests OK; rollback materials preserved; git HEAD unchanged |
| readiness baseline | before / after (`outputs/stroke_classification/baselines/{before,after}_four_player_events_round5_20261012.json`): 142 fields; the only differences are the capture time, one more untracked file, the current regression record, and tests passed (3,012 → 3,029). No flag, config, fingerprint or governance field changed |

**Record:** `outputs/contact_stroke/regression_history/fourplayer5_RUN_20261012T202535/`. It is now `CURRENT_RUN`, superseding `datasets4_RUN_20261012T185907`, which stays valid for the previous round's code.

**What the run covers.** The three modules, the test file and the three edited files were in place before the run started and were not touched during it. The four reports were written into `reports/` after it finished. No test enumerates that folder, so the run's result applies to the code as it stands.

**Rollback:** `outputs/stroke_classification/rollback/four_player_events_round5_20261012/` holds the three byte-exact backups and the list of files this change created. To roll back, restore the three backups and delete the listed files.

## 9. Limitations and next steps

**Limitations:**

- every metric function is verified on synthetic data only;
- the side hint cannot catch a wrong near / far when the shot has no validated court;
- the hit-detection source's frame placement is uncertain by up to 6 frames (its label rule), wider than the project tolerance.

**Next steps (owner):**

1. Licences / terms from both authors, or a decision not to pursue them.
2. First-party consented doubles footage with human hit, hitter and stroke labels (`FOUR_PLAYER_STROKE_TRAINING_PLAN.md`).
3. Owner acceptance values in `config/doubles_stroke_acceptance_criteria.json`.
