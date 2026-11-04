# Four-player doubles: adapting the stroke classifier (2026-11-02)

**Verdict: the classifier is technically adapted to four-player doubles, and nothing more can be
claimed.** It reads the attributed hitter's own evidence and where the other three players stand,
and abstains when the hitter is unknown or the evidence is too thin. The training and evaluation
pipelines are ready for independently annotated doubles footage. **No model is trained**, the
**taxonomy is not validated**, and **nothing has been evaluated on real doubles matches**, because
the annotations, rights records and approvals those steps need do not exist (section 9). Production
stays disabled.

Current regression record: `adapt22_RUN_20261102T170435` (VALID_PASS).
Rollback: `outputs/stroke_classification/rollback/four_player_stroke_adaptation_20261102/`.
Builds on `reports/FOUR_PLAYER_DOUBLES_INTEGRATION.md` (the same day's earlier round).

---

## 1. What was inspected, and what it showed

| Component | Finding, checked against the files this round |
|---|---|
| Stroke classifier | `src/stroke/model.py` (TCN, GRU, MLP backbones) and `src/stroke/feature_builder.py` (31 × 104 window). Both are **protected** files and were not edited. The TCN takes any number of columns and classes, so it has no singles assumption itself. |
| Its singles assumptions | The builder binds the hitter **by court side**, which two partners share, and its four `opponent.*` columns describe **exactly one** opponent. On doubles those columns were always zero, and nothing described the partner. |
| Training code | `src/stroke/train.py train_one`: AdamW, focal loss weighted by inverse TRAIN class frequency, early stopping on validation macro-F1. Reused unchanged. |
| Weights in the repository | `outputs/stroke_models/BFMD_offline_tcn.pt` and `BFMD_online_tcn.pt` (BFMD, licence blocked, singles input); experimental arms under `outputs/stroke_training/`, `outputs/stroke_multimodal/` and `models/stroke_classifier/experimental/`, trained on the Phase 5E corpus (BFMD and other third-party sources) with the singles 104-column schema. **No weights are usable here:** none was trained on doubles, all use the singles input, and all derive from data this project may not train on. COURTSIDE ships no fitted model; BST has no verifiable weights. |
| Hitter attribution | `src/contact_events/hitter_attribution.py` (`/3`): side from the shuttle's turn, then the player's position, wrist reach and track stability; `UNKNOWN` with a reason when the evidence is short. It names a **track**, not a person. Unchanged. |
| Stable player IDs | `players[].identity.stable_player_id`, written by the identity layer only when it runs, and often null. `global_player_id` is always null. |
| Pose, shuttle, court | ViTPose keypoints per measured row (a predicted row has none); shuttle points tagged observed, predicted or interpolated; one validated court per camera shot. |
| Taxonomy | `config/doubles_stroke_class_definitions.proposed.json` (7 proposed classes with definitions, 4 named non-classes); `config/courtside_taxonomy_mapping.proposed.json` marks every row EXACT, APPROXIMATE or UNSUPPORTED and sends unsupported ones to `UNKNOWN`. Both are **PROPOSED, not approved**. `config/doubles_stroke_taxonomy.json` (the approval) does not exist. |
| Eligibility | `streamlit_app/services/video_eligibility_service.py` on every product route; 0 rights and 0 consent declarations, so no real video is cleared for any use. |
| State | HEAD `530a38d`, nothing staged; rollout `LEGACY_ALL_OFF`; release `INTEGRATED_DISABLED`; four-player training `TRAINING_BLOCKED`; trajectory layers off. |

## 2. The adaptation

**Approach: keep the model, replace the input's singles parts.** The TCN, its training loop and
its checkpoint format are reused. What changes is the window (`src/doubles_stroke/features.py`,
`doubles_stroke_features/1`):

| Per frame | Columns | Source |
|---|---|---|
| Hitter | 100 | the builder's columns without `opponent.*`, from **the attributed track's rows only**: bbox-relative pose, court position and motion, arm-chain and wrist motion, observed shuttle, shuttle-to-hitter interaction, frame context |
| Partner, front opponent, rear opponent | 3 × 7 | present, court x and y, distance from the net, dx, dy and distance to the hitter |
| Formation | 1 | the hitter's distance from the net minus the partner's |

Window: 31 frames, 15 before and 15 after the contact (offline mode). 31 × 122.

**Roles are fixed at the contact by track id**, from measured rows only. The partner is the one
other track on the hitter's half; the opponents are the tracks on the other half, front being
nearer the net (at equal depth, the lower track id). If two tracks claim the partner's place, or
three the opponents', that role stays empty and the reason is recorded. A missing role is zeros
with `present = 0`, never an imputed position.

**Minimum evidence, declared and not tuned:** the hitter's measured pose in at least 8 of the 31
frames, and at least 3 observed shuttle points. Below either, the contact reads `UNKNOWN`
(`INSUFFICIENT_HITTER_POSE`, `INSUFFICIENT_OBSERVED_SHUTTLE`). A smash and a drop look alike at the
contact and differ in the flight after it, so a window with no flight is not classified.

**Why this approach.** The project's own TCN already reads this pose and shuttle data, and has
known behaviour on the singles version of this input. A pose-graph network was considered and not
chosen: the project has no doubles labels to train a larger model, and the first labelled set
will be small (the owner's earlier minimum was 3 matches and 30 events per class). The choice is
a decision made before data exists. Once labelled doubles data exists, it should be compared on
DEV against the rule baseline and a GRU.

**Training and inference build the window with the same function**, so they cannot drift apart.

**Whose stroke.** The classifier reads the track the attribution named and nobody else. An
`UNKNOWN` hitter gets no stroke. A wrong attribution is not corrected silently: the record says
which track was read, and the evaluation never counts that stroke as the true hitter's.

## 3. Taxonomy

- Each proposed class has an explicit definition and its likely confusions in
  `config/doubles_stroke_class_definitions.proposed.json`: smash, clear, drop, drive, net_shot,
  lift, serve. Block, push/rush, net kill and press are named as not classes: they are recorded
  `UNKNOWN` with a reason, never mapped to a class by resemblance.
- The mapping from other taxonomies keeps EXACT only where the raw labels are the same stroke,
  marks APPROXIMATE where they are not, and sends UNSUPPORTED rows to `UNKNOWN`.
- **New this round:** a served model's classes must be **exactly the approved taxonomy's labels,
  in the same order**, and the checkpoint must record the same classes. Otherwise it does not load
  (`MODEL_CLASSES_ARE_NOT_THE_APPROVED_TAXONOMY`, `CHECKPOINT_CLASSES_DIFFER_FROM_THE_APPROVED_CLASSES`).
  With no approved taxonomy, no model loads (`TAXONOMY_NOT_APPROVED`).
- **Not validated.** `src/eval/doubles_taxonomy_validation.py` returns `NOT_VALIDATED_NO_DATA`:
  no independently annotated doubles events exist. Nothing was approved or frozen.

## 4. Training pipeline

`python -X utf8 scripts/doubles_stroke_train.py --export <folder> --train`

| Requirement | How it is met |
|---|---|
| Eligibility gate | every video must be cleared by the rights records for its partition's use (`training` for TRAIN and DEV, `evaluation` for HELDOUT); no video is opened, the windows come from stored perception records |
| Independent hitter and stroke labels | an example needs a hitter track at the contact, a label in the approved taxonomy, and an annotator and a different reviewer; anything else is quarantined and counted |
| No leakage | whole match groups (matches sharing a video or a declared player) go to one partition; at least 3 groups; `verify_split` checks the result independently |
| All four players | every annotated stroke of any of the four players is an example; counts per player (annotation slot A to D) are recorded |
| Counts | per partition per class, per match per class, per player per class, windows built per partition, per player and per match, and events left out by reason |
| Imbalance and missing labels | inverse-frequency class weights in a focal loss; events without a usable label are quarantined and counted, never guessed |
| Saved | checkpoint (tensors only, `weights_only=True`), the network's real window and width, classes, feature schema, taxonomy labels, dataset manifest, minimum-evidence rule, window-build counts, validation and HELDOUT metrics; status `TRAINED_NOT_APPROVED` |
| Restrictions | the project readiness check, an approved taxonomy and the owner's authorisation naming the dataset's sha256 must all pass, or nothing is read; BFMD, broadcast, ShuttleSet and S² labels are refused as ground truth |

**Today it refuses** (exit 3): `TRAINING_BLOCKED` from the readiness check, no approved taxonomy,
no annotation export, no owner authorisation.

## 5. Evaluation

`scripts/doubles_evaluation.py --truth <truth.jsonl> --pred <pred.jsonl> --classes <labels>` scores
matches excluded from training, after the rights records clear each video for `evaluation`:

- hitter accuracy, coverage and abstention;
- stroke accuracy, per-class precision, recall and F1, confusion matrix, abstention rate;
- **stroke given the correct hitter**, and **strokes named on a wrong hitter**, counted apart;
- true labels outside the taxonomy, and how often the model named a class there anyway;
- everything grouped by **player** (the true hitter), **match**, **camera view** and **condition**;
- dataset sizes and class counts per match.

A training run reports HELDOUT the same way, grouped by match, annotated player and camera view.
The annotation export has no camera-view field, so that group reads `NOT_RECORDED` until one is
added; none is invented.

### Real footage: none

| Measure | Result |
|---|---|
| Hitter accuracy and coverage | NOT MEASURED |
| Stroke accuracy, per-class P/R/F1, confusion | NOT MEASURED |
| Abstention rate | NOT MEASURED |
| Per player, per match, per camera view | NOT MEASURED |
| Labelled doubles events | 0 |

### Synthetic: known-answer tests only

The tests use generated rallies whose hitters are known. They show the code reads the right
player's evidence; they say nothing about accuracy on real footage. The earlier round's synthetic
attribution check (2,189 of 4,448 contacts attributed, 0 wrong, 51 % abstained) still applies and
is not a production figure.

## 6. Pipeline and dashboard

Each attributed contact in the `hitter_stroke` block (`doubles_hitter_stroke/2`) carries:
`event_id`, `frame`, `hitter_track_id`, `hitter_stable_player_id` (or null, with
`hitter_identity_reason`), `hitter_attribution_status` and `hitter_attribution_confidence`,
`stroke`, `confidence` (an uncalibrated model score), `status`, `abstention_reason` (null only when
a stroke is named), `model_version` (layer, feature schema and checkpoint sha256, or `no_model:`
with the reason), and the evidence counts and roles.

The coach dashboard's trajectory evidence panel shows, per contact: hitter, stable player id, side,
hitter strength, why no hitter, stroke, stroke confidence, stroke note (the abstention reason),
stroke model, court checks and evidence. The embedded trajectory and stroke overlay takes each
contact's stroke from the same rows, and its consistency check still compares the two. All of it
appears only on the flagged dashboard route, which is off.

## 7. Tests

`tests/test_doubles_stroke_model.py`: 42 tests (12 new this round, 4 updated to the 122-column
window).

| Brief's test | Test |
|---|---|
| all four players classified | 31: each of the four tracks gets its own window, partner and opponents |
| attribution passed correctly | 32: track, status and confidence reach the record unchanged |
| incorrect attribution | 32: the named track is read and reported; the evaluation counts the stroke apart |
| unknown hitter abstains | 14, 33 |
| unsupported taxonomy classes | 23, 34: a model with a class outside the approved list, or in another order, is refused; unsupported truths are not scored as a class |
| missing pose or shuttle | 35: no pose, too little pose, no flight; a missing partner is masked |
| checkpoint loading and inference | 12, 18, 36: a saved checkpoint loads and classifies through the layer; wrong classes, wrong schema or wrong width are refused |
| split isolation | 04 to 07 |
| eligibility gate | 08 to 11, 28, 38: the gate's checks, and no video is opened |
| dashboard | 39: status, model version and stable id in the panel rows the overlay reads |
| disabled features | 40: with the layers off nothing is added and the panel is absent |
| roles | 42: depth order, ambiguity, predicted rows, role values |

Mutation: **197 of 197 mutants caught** by `tests/trajectory_layers_mutation.py`, 0 could not be applied,
0 restricted-video attempts, nothing left behind. 26 mutants are new this round. They cover:
- roles, the minimum-evidence rule and the taxonomy and checkpoint checks;
- the stable id, abstention reason, attribution status and model version on each record;
- the training window and the checkpoint's recorded shape;
- HELDOUT tags and per-player counts;
- the evaluation's wrong-hitter and outside-taxonomy rules, and the panel's two new fields.

Four earlier mutants were re-targeted to lines this round rewrote. One earlier mutant
(`verify_split` ignoring a leak) only produced a syntax error; it now replaces the line with
`pass`, so it tests behaviour.

## 8. Regression and protected state

**Full regression: `adapt22_RUN_20261102T170435`, `VALID_PASS`.** It is now the current record.

| | previous (`fourplayer22_RUN_20261102T140850`) | this round |
|---|---|---|
| modules | 83 | 83 (none added or removed) |
| passed | 3,441 | **3,453** (12 added, all in `tests/test_doubles_stroke_model.py`, 30 to 42) |
| failed | 4 | **4, the same four** |
| new failures | | **0** |
| guard (deny mode) | | **0 restricted attempts**, 127 guarded processes |

**Known failures, unchanged, not caused by this round:**
- `src/tests/test_bfmd_contact_recall.py` 24 (`the_project_corpus_remains_isolated`)
- `src/tests/test_rally_segmentation.py` 48
- `test_stroke_inference` (online checkpoint)
- `test_stroke_model_training` 11

**Suites outside the regression runner,** run on the final files:

| Suite | Result | Note |
|---|---|---|
| `four_player_annotation/tests/test_four_player_annotation.py` | 51 / 1 | Test 15 (`court_side_validation.py:774 FILE_PATH`): known, failing since 2026-10-22 |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | 20 / 0 | |
| `src/tests/test_coach_dashboard.py` | 75 / 1 | Test 16 (player charts): known, same result in the previous round |
| `src/tests/test_streamlit_dashboard.py` | 110 / 0 | |
| `tests/test_footage_rights_gate.py` | 93 / 0 | |
| `tests/test_court_side_validation.py`, `tests/test_court_side_attribution.py` | 10 / 0, 10 / 0 | |
| `src/tests/test_annotation_app_reliability.py` | 9 / 0 | |
| `courtside_viz/tests/test_courtside_viz.py` | 21 / 0 | |

Every result is the same as in the previous round.

| Check, on the final files | Result |
|---|---|
| Protected files (`dashboard_wiring_protection` compare `fp_before` to `adapt_after`) | **59 compared, 0 changed**; live fingerprint identical; manifest verification OK; rollback materials preserved; git HEAD unchanged |
| Court-side freeze (`verify_freeze`) | no difference |
| Rollout state | `LEGACY_ALL_OFF`, 9 flags, 0 on, 0 violations |
| Release state | `INTEGRATED_DISABLED` |
| Four-player training readiness | `TRAINING_BLOCKED`, exit 3, 0 of 8 gates, 0 supervised examples, `training_started: false` |
| Switch and approval files | absent: `config/contact_trajectory_layers.json`, `config/coach_video_candidates.json`, `config/doubles_stroke_model.json`, `config/doubles_stroke_taxonomy.json` |
| Stroke readiness baseline (`after_four_player_stroke_adaptation_20261102` vs `after_four_player_doubles_scoping_20261102`) | only the expected changes: the current record, +12 passed tests, this round's rollback folder, and the earlier round's snapshot hash (that snapshot was rewritten at 15:53, after the 15:40 baseline) |
| Footage | no real or restricted video opened, decoded, hashed or processed |
| Training | none started; nothing downloaded or fitted |

**Nothing is committed and nothing is staged.** HEAD is still `530a38d`.

**What this round changed.** No tracked file was edited. Two files are new:
`src/doubles_stroke/features.py` and this report. Nine files, all untracked since earlier rounds,
were edited:
- `src/doubles_stroke/inference.py`, `training.py` and `dataset.py`;
- `scripts/doubles_evaluation.py`;
- `streamlit_app/services/trajectory_evidence_service.py` and
  `streamlit_app/dashboard/views/trajectory_evidence.py`;
- `config/doubles_stroke_model.proposed.json` (a proposal; it switches nothing on);
- `tests/test_doubles_stroke_model.py` and `tests/trajectory_layers_mutation.py`.

Three more files were backed up in case they needed editing, and are unchanged. A listing of the
whole tree, taken before the mutation run, matched the listing after the regression, the checks
and the outside suites.

## 9. What blocks the rest, in order

Every item is a record or a person; this round created none of them.

1. **Rights and consent** for each doubles video of the owner's, through the project's footage
   rights process, and its partition in `config/coach_video_candidates.json`.
2. **People:** at least two annotators and an adjudicator registered, and the annotation contract
   approved.
3. **Annotations:** independent hitter and stroke labels on the owner's doubles footage in the
   four-player annotation app, reviewed by a second person, and exported. Adding a camera-view
   field to the export would let the evaluation group by it.
4. **Taxonomy:** validate the proposed classes on those labels, then write
   `config/doubles_stroke_taxonomy.json` with `status: APPROVED`, the labels in order, and an
   approval reference.
5. **Training authorisation:** `config/doubles_stroke_training_authorisation.json` naming the
   export's dataset sha256.
6. Then training runs, HELDOUT is read once, and `scripts/doubles_evaluation.py` scores the excluded
   matches.
7. **Serving:** `config/doubles_stroke_model.json` written by the owner after that evaluation.
8. **Production activation:** a separate approval.

## 10. Completion criteria

| Criterion | State |
|---|---|
| Model technically adapted to four-player doubles | **Met** (code and tests) |
| Receives the attributed hitter's evidence | **Met** |
| Training pipeline supports independently annotated doubles footage | **Met**, and refuses today |
| Taxonomy validated | **Not met**: no annotations |
| Evaluated on independent doubles matches | **Not met**: no cleared, annotated footage |
| Dashboard shows results and uncertainty | **Met**, on the flagged route, which is off |
| Tests pass with no new regressions | **Met**: 0 new failures; the known failures are listed in section 8 |
| Production disabled | **Met** |

**The task is not complete.** The classifier is not trained, not validated and not production-ready.

## 11. Rollback

See `outputs/stroke_classification/rollback/four_player_stroke_adaptation_20261102/ROLLBACK.md`.
