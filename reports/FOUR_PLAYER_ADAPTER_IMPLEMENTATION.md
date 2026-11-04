# Four-player stroke adapter: implementation

**Report version:** 1 (2026-10-13, round 9).

**Status: implemented, disabled, and connected to nothing.** The adapter turns one hit event and four-player tracking records into the served two-player classifier's input for the hitter alone, or into an explicit rejection.

- **It cannot produce a stroke prediction today.** Two standing gates refuse every event: the checkpoint's licence is unresolved, and the masked opponent group is not validated.
- **No model was trained, fine-tuned, loaded or run on footage.** The served checkpoint was hashed and never opened as a model. Tests use synthetic records and untrained weights.
- **No release flag, protected file, checkpoint or existing output changed.** `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are as they were.

**Run label for this round:** `fourplayer9`.

**How to read the labels:** VERIFIED (read from the code, or run today), RECORDED (quoted from an existing project record), DECLARED (a constant chosen here, not fitted to data), PROPOSAL, BLOCKED.

## 1. What was built

| file | what it is |
|---|---|
| `src/stroke_doubles/four_player_stroke_adapter.py` | the adapter (`four_player_stroke_adapter/1`) |
| `config/four_player_stroke_adapter.json` | its own switch: `enabled: false`, masking validation `null` |
| `tests/test_four_player_stroke_adapter.py` | 16 tests, synthetic only |

**Three existing files were edited**, each backed up first: the regression list gained the new test module, and two isolation allow-lists gained its name (section 8).

**Nothing imports the adapter except its own test.** A test scans the source tree for any other use.

## 2. What it reuses, unchanged

| reused | from | used for |
|---|---|---|
| the feature builder and its window | `src/stroke/feature_builder.py` | the model's input |
| the pose converter and `StrokeClassifier.classify_contact` | `src/stroke/stroke_inference.py` | perception pose → builder pose; the classifier's public call |
| the court object | `src/stroke/court_frame.py` | court coordinates |
| the hitter rule | `src/contact_events/doubles_attribution.py`, through `DoublesStrokePipeline.attribute_hitter` | which track hit |
| evidence context, hit de-duplication, video checks | `src/stroke_doubles/pipeline.py` | the per-shot court, camera runs, timeline and shuttle trajectory |

**None of these files changed.** The classifier's weights and its public interface are untouched. The doubles pipeline's own answer for doubles is still `unsupported`.

## 3. How one event is processed

```
hit event + frame records + video facts
  1  switch off?                         -> DISABLED, nothing is read
  2  video: doubles only; frame rate 30
  3  hit: frame, anchor status, timestamp
  4  window: 31 frames inside one camera run, not before frame 0
  5  court: the camera shot has a validated court
  6  timestamps: present, increasing, one second long, agree with the hit
  7  hitter: the existing rule names a track id, or the event stops here
  8  track: that id is one track for the whole window
  9  pose: the hitter has a measured pose at the contact frame
 10  window build: the unchanged builder, given that track's own rows only
 11  built-window checks: shape, finite values, opponent group masked,
     pose frames are the hitter's own
 12  gates: model permission, opponent representation, feature contract
 13  the unchanged classifier
```

**Stages 2 to 11 stop at the first that fails.** The reasons of the standing gates (step 12) are added to every rejection, so a result names every reason that applied.

**"Verified hit event" here means an anchor from the existing contact events whose own fields pass step 3.** No contact in this project is validated, and every result says `contact_validated: false`.

## 4. The rules the brief set, and where each is enforced

| rule | enforcement | test |
|---|---|---|
| a separate module; weights and the classifier's interface unchanged | new file; the classifier's method signatures and the feature order are pinned | 02 |
| resolve the hitter with tracker ids and the existing rule | step 7 calls the existing rule; the detector's side is only a hint | 03, 07 |
| require a known hitter, a valid court, a valid window | steps 4, 5, 7 | 07, 08, 09 |
| **never replace a missing hitter pose with a partner's** | the view holds the hitter's own id only; step 9 rejects a contact frame without that id's measured pose | 04 |
| **never use nearest-feet selection in place of tracker identity** | each frame of the view has one row or none, so the builder's nearest-feet link can only take the hitter's row; step 11 rejects the event if the builder's pose-frame count is not the hitter's own | 06, 11 |
| unknown hitter, track switches, missing pose, invalid court, invalid timestamps, missing shuttle handled explicitly | each is a named reason code | 04, 06–10 |
| build the input with the existing builder | step 10 | 11, 12 |
| **masking is an experiment; reject when unvalidated** | step 12: `OPPONENT_MASKING_NOT_VALIDATED` | 13 |
| structured status, prediction if legitimate, both confidences, exclusion reasons | the result record (section 6) | 15 |
| disabled and disconnected | own switch off; nothing imports it | 01, 14 |

## 5. Track identity inside the window

**The hitter's track id must be one track for all 31 frames.** Checked from the tracker's own ids and the track's own motion. Nothing here chooses a row.

| check | rejects when | reason code |
|---|---|---|
| lifetime | the id does not exist at or before the window's first frame, or at or after its last, inside the same camera run | `HITTER_TRACK_STARTS_INSIDE_WINDOW`, `HITTER_TRACK_ENDS_INSIDE_WINDOW` |
| uniqueness | the id is on two rows of one frame | `HITTER_TRACK_ID_DUPLICATED_IN_A_FRAME` |
| motion | the box centre moves more than half the box's height between consecutive frames (DECLARED; about 25 m/s for a 1.7 m player) | `HITTER_TRACK_POSITION_JUMP` |
| overlap | the hitter's box overlaps another player's anywhere in the window | `HITTER_TRACK_OVERLAPS_ANOTHER_PLAYER_IN_WINDOW` |
| capacity | more than four track ids in the window | `MORE_THAN_FOUR_PLAYER_TRACKS_IN_WINDOW` |

**A gap is not a switch.** The same id missing for a few frames in the middle of the window is that many missing frames, masked. It is not rejected.

**These checks will reject many real doubles events.** Partners overlap often, and a tracker id switch usually creates a fifth id. That is the intended cost. Coverage on real footage is **not measured**. It cannot exceed the hitter rule's own coverage, which was about 7% of contacts on development doubles rallies (RECORDED: 10 of 139, measured 2026-10-10, before the rule was tightened).

## 6. The result record (`four_player_stroke_adapter_result/1`)

| field | content |
|---|---|
| `status` | `DISABLED`, `REJECTED`, `ABSTAINED`, `SOFTWARE_TEST_ONLY`, `PREDICTED_UNVALIDATED` or `ERROR` |
| `rejection_stage`, `exclusion_reasons` | the stage that stopped the event, and every reason code |
| `hitter` | `track:<id>` or `unknown`; court half; the rule's score, typed `UNCALIBRATED_RULE_SCORE`; the rule's own reasons |
| `stroke` | label, score (typed `uncalibrated`), top three, taxonomy, model version. All null unless trained, permitted weights produced them |
| `software_test_output` | the output of untrained weights, kept apart from `stroke`; it is never a prediction |
| `gates` | the state of the three gates |
| `input_quality` | players in the window, measured pose frames, shuttle statuses, tracker state, court-valid frames |
| always | `validated: false`, `contact_validated: false`, `production_taxonomy_label: null`, `partner_modelled: false`, `opponents_modelled: false` |

**The hitter score and the model score are separate fields.** Neither is derived from the other.

**A label is one of the checkpoint's 12 source labels.** It is never mapped to the production classes.

**Statuses reachable today with the project's real records: `DISABLED` and `REJECTED`.** `PREDICTED_UNVALIDATED` and `ABSTAINED` are reached in tests only by simulating a permission that does not exist.

## 7. The three gates

| gate | passes when | today |
|---|---|---|
| **model permission** | the weights are trained weights whose use the model manifest permits | **blocked.** The manifest records `license_status: UNRESOLVED`. No value is recognised as permitting: the owner decides that vocabulary, and the gate is changed with it |
| **opponent representation** | a validation record for this exact checkpoint is supplied: protocol, checkpoint hash, authorised singles data, not a doubles evaluation, the owner's decision and reference | **blocked.** No record exists; the experiment has not been run |
| **feature contract** | the classifier's feature names and order, schema version, window, input shape and normaliser match this build's builder | passes for a matching classifier |

**Turning the adapter's switch on does not open either blocked gate.**

**`load_served_classifier` refuses** while the permission is unresolved, and also refuses a file whose bytes are not the manifest's.

**The record format for masking validation is a PROPOSAL.** It checks that a record says the right things. It does not check who wrote it. Before the adapter is ever enabled, the record should be bound to the project's approvals log like other owner decisions. That is not built.

## 8. Files changed, and how to roll back

**Rollback folder:** `outputs/stroke_classification/rollback/four_player_round9_20261013/` (`SNAPSHOT.json` lists every file with its hash).

| file | change | to roll back |
|---|---|---|
| `scripts/contact_stroke_tests.py` | one line: the new test module added to the regression list | restore the copy in the rollback folder |
| `tests/test_doubles_stroke_classification.py` | the new test file added to the doubles isolation allow-list | restore |
| `tests/test_bst_stroke_classifier.py` | the new test file added to the same allow-list as BST sees it | restore |
| the three files of section 1, and this round's three reports | created | delete |

**Backups were verified byte for byte** when made, and again after the edits.

**Records created by the round (new files; nothing existing was overwritten):**

- protection captures `protected_fourplayer9_before.json` and `protected_fourplayer9_after.json`, with their comparisons;
- state records `before_four_player_round9_20261013.json` and `after_four_player_round9_20261013.json`;
- the regression run folder (section 9).

## 9. Tests and results

**Every test uses invented records in memory.** They show that the adapter accepts, rejects and refuses correctly. They are not evidence that any stroke is recognised.

| check | result |
|---|---|
| adapter tests | **16 of 16 passed** |
| mutation check: 69 single-safeguard removals, each in a temporary copy | **69 of 69 detected** by at least one test |
| doubles suite, BST suite, four-player event and readiness suites, after the allow-list edits | 35 of 35, 36 of 36, 17 of 17, 15 of 15 |
| full regression | **`VALID_PASS`**: 66 of 66 modules ran; 3,060 passed, 4 failed; 0 new failures |
| protected files, before against after | 59 compared, 0 changed; pipeline fingerprint identical; the frozen external-validation manifest verifies |
| release state, rollout state, training readiness | `INTEGRATED_DISABLED`; `LEGACY_ALL_OFF`, all 7 flags off; `TRAINING_BLOCKED`, 0 of 8 gates. Each is the same before and after |
| served checkpoint | same bytes before and after (sha256 `cb4b12b2…`, 1,248,203 bytes) |

**Regression run `fourplayer9_RUN_20261013T065351`** (06:53 to 08:17 on 2026-10-13; launched once, not interrupted):

| | round 7 | this round |
|---|---|---|
| modules run | 65 of 65 | 66 of 66 |
| tests passed | 3,044 | 3,060 |
| tests failed | 4 | 4 |
| new failures against the baseline | 0 | 0 |

**The 16 extra passes are the adapter's suite.** No other count moved.

**The four failures are the same four as in round 7 and in the stored baseline.** None is in a file this round touched:

- `test_bfmd_contact_recall`: `test_24_the_project_corpus_remains_isolated`
- `test_rally_segmentation`: `test_48_no_PROJECT_rally_ground_truth_exists_in_this_repository`
- `test_stroke_inference`: `test_the_online_checkpoint_is_causal_safe`
- `test_stroke_model_training`: `test_11_a_stale_manifest_would_block_training`

**The record was checked as a real measurement:** every expected module is present with a summary, and the same check applied to a known-invalid record fails, as it must. The run is now the current regression record.

**Two faults were found and fixed before the regression.** Both were in the new test file, not the adapter:

- a hand-worked expectation for macro-F1 was wrong (2/3 was written for a class whose F1 is 1/2); the function was right;
- the test named the BST adapter's config file in a hash list, which BST's isolation test counts as a use of BST. The name was removed; the scan was not widened.

**What each test covers:**

| test | covers |
|---|---|
| 01 | disabled by default; a disabled adapter reads nothing; an unreadable config is disabled |
| 02 | four-player input accepted; the two-player classifier's signatures, feature order and answer unchanged; singles and unknown formats refused |
| 03 | two players on one side; the detector's side is a hint only; equally close partners stay unknown |
| 04 | missing hitter pose at contact is never replaced, including the case where the unchanged builder would take the partner |
| 05 | a missing partner changes nothing |
| 06 | id exchange, id replaced, id born in the window, duplicated id, overlap; a gap is not a switch |
| 07 | unknown hitter; over capacity; unmeasured half; a failed attribution |
| 08 | no validated court; a court is never borrowed from another camera shot; real frame size reaches the builder |
| 09 | window boundaries; timestamps; frame rate; the hit's own fields |
| 10 | no shuttle; malformed shuttle rows; interpolated points are not fed |
| 11 | feature order, layout, shape, normaliser; the tensor the model receives is the adapter's window |
| 12 | masked against unmodified windows; the experiment refuses trained weights |
| 13 | refusal without model permission or masking validation; the checkpoint is never loaded |
| 14 | no write under the repository; protected files and rollout flags unchanged; importing loads no model framework; no other user of the module |
| 15 | every result has the same fields and serialises |
| 16 | the same input gives the same output; no state carries between videos |

## 10. Constants, and where they come from

| constant | value | basis |
|---|---|---|
| training frame rate | 30 | VERIFIED: every training window was built with `fps = 30.0` |
| frame-rate tolerance | 0.5 | DECLARED; admits 29.97; nothing is resampled |
| window time-span tolerance | one frame at 30 per second | DECLARED |
| hit time against the timeline | half a frame at 30 per second | DECLARED |
| largest step for one track | half a box height per frame | DECLARED; refusal only |

**No acceptance threshold, approval, taxonomy, data right or model metric was invented.**

## 11. Observations about reused code (not changed)

1. **The served dashboard service reduces doubles frames by position before classifying.** Details and the synthetic reproduction are in `FOUR_PLAYER_FEATURE_COMPATIBILITY.md`, section 3.
2. **The hitter rule accepts a wrist that does not move.** Its description says the chosen player needs a moving wrist. The code only requires that a speed could be computed, and a speed of exactly zero passes. On a synthetic rally with no swing at all, a player standing within reach was named the hitter. Real pose output jitters, so in practice the requirement amounts to "a wrist visible in two frames". Reported, not changed: the rule is the project's existing attribution logic.

## 12. What was not done

- No training, fine-tuning, publishing, distribution or deployment.
- The checkpoint was not loaded, and no inference ran on any footage.
- The singles compatibility experiment was not run (`BLOCKED`; see the compatibility report).
- No doubles evaluation.
- No change to the classifier, the builder, the hitter rule, the doubles pipeline or any dashboard route.
- The five report drafts from the earlier adaptation brief were not copied into `reports/`. They stay staged; this round's three reports supersede them.
