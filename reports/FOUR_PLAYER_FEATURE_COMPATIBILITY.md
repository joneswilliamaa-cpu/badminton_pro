# Four-player adapter: feature compatibility with the served classifier

**Report version:** 1 (2026-10-13, round 9).

**Result: the served classifier's input can be built for one doubles player without inventing any value, except for one feature group, and that group is why no doubles event may be classified yet.**

- **100 of the 104 features per frame come out identical** when the classifier is shown only the hitter's own track. Measured on synthetic two-player records: zero cells differ.
- **The other 4 are the opponent group.** Doubles has two opponents and the model has room for one. The adapter leaves the group in the builder's own "missing" form. Whether the classifier's answers survive that is **not measured**.
- **The experiment that would measure it is `BLOCKED`** and was not run: the checkpoint's licence is unresolved, so the checkpoint was not loaded, and no labelled singles data is authorised for it.
- **No model was loaded or run on any footage. No accuracy figure appears in this report.** Everything executed used synthetic records and untrained weights, which test software logic only.

**How to read the labels:** VERIFIED (read from the code, or computed today), RECORDED (quoted from an existing project record), DECLARED (a constant chosen here, not fitted to data), PROPOSAL, BLOCKED.

## 1. The model contract (VERIFIED by reading the source)

| item | value | where |
|---|---|---|
| model class | `TemporalStrokeModel`, a temporal convolutional network: three dilated blocks, then learned pooling over time, then one linear layer | `src/stroke/model.py` |
| input tensor | `(N, 31, 104)` float32; any other shape raises | `TemporalStrokeModel.forward` |
| window | 15 frames before the contact, the contact, 15 after; "offline" (it reads frames after the contact) | `feature_builder.window_frames` |
| frame rate | every training window was built with `fps = 30.0` | `temporal_dataset.py`, line 258 |
| normalisation | per-feature mean and scale, **stored inside the model** and applied in `forward`; fitted on the training partition only | `FeatureNormaliser` |
| missing values | each optional group has a `present` flag; absent evidence is flag 0 and values 0; nothing is interpolated or carried forward | `feature_builder` docstring and `WindowBuilder.build` |
| class order | 12 BFMD labels in alphabetical order, rebuilt from the checkpoint's stored list | `labels.taxonomy_from_dict` |
| output | one label of that taxonomy, and the largest softmax value as an uncalibrated score | `StrokeClassifier.classify_contact` |
| loading | `StrokeClassifier.load` opens the file with full unpickling (`weights_only=False`). An existing open item in a protected file; not changed here | `stroke_inference.py`, line 268 |

**Feature layout, in order (VERIFIED; the order is pinned by hash in the new tests):**

| columns | group | count |
|---|---|---|
| 0–33 | pose shape, relative to the player's own box | 34 |
| 34–50 | pose visibility | 17 |
| 51–62 | hitter body: present flag, court position, box size, velocity, acceleration | 12 |
| 63–78 | arm joints in court coordinates; wrist speed and acceleration | 16 |
| 79–89 | shuttle: present flag, court position, velocity, acceleration, direction | 11 |
| 90–96 | hitter–shuttle interaction | 7 |
| **97–100** | **opponent** | **4** |
| 101–103 | context: court valid, is-contact-frame, relative position in the window | 3 |

**Checkpoint identity (VERIFIED today by hashing the file; the file was not opened as a model):**

| | value |
|---|---|
| path | `outputs/stroke_models/BFMD_offline_tcn.pt` |
| size | 1,248,203 bytes |
| sha256 | `cb4b12b225660c1cff0b21132426340717aaa1fbb189284d1db025317d5317d9` |
| manifest's recorded sha256 | the same (`production_model_manifest.json`, `currently_served_checkpoint`) |
| licence status in the manifest | `UNRESOLVED`; redistribution `NOT_PERMITTED_PENDING_DETERMINATION` |

**Its only accuracy figure (RECORDED):** validation macro-F1 0.600 on two BFMD singles videos. The training report states `test_partition_read: false`. It is not a test result, and it says nothing about doubles.

## 2. The four opponent features, exactly (VERIFIED)

| column | name | value when an opponent is present |
|---|---|---|
| 97 | `opponent.present` | 1.0 |
| 98 | `opponent.court_x` | the opponent's feet, x in normalised court coordinates |
| 99 | `opponent.court_y` | the opponent's feet, y in normalised court coordinates |
| 100 | `opponent.distance_to_player` | distance between the opponent's feet and the hitter's feet, in court units |

**"Feet"** is the midpoint of the visible ankles, else the bottom centre of the box.

**When the builder treats an opponent as present:**

- **at the contact frame:** exactly one pose row lies on the other side of the net from the hitter;
- **at every other frame:** after the hitter's row is chosen, exactly one other pose row with a usable foot point remains.

**Otherwise all four are 0.** With three other players in the frame, that is every frame.

## 3. What the unchanged two-player path does with four-player frames (VERIFIED)

Three behaviours, each reproduced on synthetic four-player records. The first two are pinned in the new tests (03 and 04). The third was reproduced once, by a probe kept outside the repository; its inputs and outcome are given below the table.

| path | what happens | consequence |
|---|---|---|
| the feature builder, given all four rows | two poses stand on the contact's side → `AMBIGUOUS_SAME_SIDE` → rejected | it fails closed |
| the feature builder, when the true hitter is not detected at the contact frame | one pose is left on that side, and it is accepted as the hitter | **the partner is classified as the hitter, silently** |
| **the served dashboard service** | before the builder runs, each frame with more than two rows is reduced to two: the player farthest up the court and the player nearest the camera (`_one_player_per_side`, by court-y rank) | **on a doubles clip the "hitter" is whichever partner stands further back.** In the synthetic check the forward player hit and the rear partner's pose was used |

**Reproduction of the third row.** Four synthetic players, two per half. On the near half, track 3 stands forward and swings at the shuttle; track 4 stands behind. At the contact frame the service's reduction kept tracks 1 and 4. The builder then accepted track 4 as the hitter. The project's hitter rule, on the same records, named track 3.

**The third row corrects an earlier working note,** which recorded that the served classifier refuses a normal doubles event. That is true of the builder alone. The served service never hands it four rows: it reduces them by position first, so the classifier runs, on a pose that may be the partner's.

**This is existing behaviour of a protected file. It was not changed.** The dashboard already presents doubles results per court half, not per person, so the label is not attributed to a named player. What is new is that the pose behind the label may belong to the half's other player. It is listed as an owner decision in `FOUR_PLAYER_ADAPTATION_DECISION.md`.

**Inside the window, the builder follows the hitter by nearest feet**, because its pose rows carry no identity. With partners close together that link can move to the other player.

## 4. The single-hitter view (VERIFIED on synthetic records)

**The adapter decides the hitter first, as a tracker id, and then gives the unchanged builder only that id's own rows.** Each frame holds that one row or nothing.

- The builder's side test then has one candidate.
- Its nearest-feet link can only take that row. The adapter checks afterwards that the number of pose frames the builder used equals the number of the hitter's own measured rows, and rejects the event otherwise.
- A frame where the hitter's row is absent, predicted by the tracker, or without a 17-keypoint pose is a missing frame: flag 0, values 0. No other player's row is used.

**Equivalence check.** On two-player synthetic records, the builder's unmodified window and the single-hitter view of the same records were compared cell by cell:

| | result |
|---|---|
| the 100 non-opponent columns | **identical; 0 cells differ** |
| opponent columns in the unmodified window | present = 1 in all 31 frames |
| opponent columns in the single-hitter view | 0 in all 31 frames |

**So the single-hitter view changes exactly one thing about the model's input: the opponent group.**

## 5. Input differences from training, and unsupported inputs

**Recorded before any code was written. None of these has been measured against data.**

| # | difference | adapter's handling |
|---|---|---|
| 1 | **the opponent group is masked in every frame**; in singles training an opponent was usually present | event rejected unless masking is validated for this checkpoint (section 6) |
| 2 | **the partner is not an input**; the model has none | recorded on every result (`partner_modelled: false`) |
| 3 | training courts carried a measured net line; the per-shot court has none, so the net is taken as the court's midline | the builder's own documented fallback; not changed |
| 4 | the per-shot court object carries no frame size, so the builder would normalise box sizes by an assumed 1280 × 720 | the adapter gives the builder the same quad with the video's real size |
| 5 | training shuttle positions were annotations; here they are detections | only `OBSERVED` trajectory points are used; interpolated, predicted and rejected points are left missing |
| 6 | training poses were BFMD's annotation rows; here they are the pose model's output, with its confidence used as visibility | the classifier's own converter, unchanged |
| 7 | training footage was singles broadcast; player spacing, movement and occlusion differ in doubles | not addressable without labelled doubles data |
| 8 | whether BFMD's court quad marks the singles or the doubles sidelines | **not verified.** The annotation names four corners and does not say which lines. If it is the singles court, x positions are scaled differently from the project's doubles-width court |

**Inputs the adapter refuses (each is a named reason on the result):**

| input | reason code |
|---|---|
| singles, or a format that is not established | `SINGLES_USE_THE_EXISTING_TWO_PLAYER_PATH`, `MATCH_FORMAT_NOT_ESTABLISHED_FAIL_CLOSED` |
| a frame rate more than 0.5 from 30 (DECLARED; admits 29.97) | `FRAME_RATE_NOT_THE_TRAINING_RATE` |
| a window that starts before frame 0, crosses a camera cut or a dropped frame | `WINDOW_BEFORE_FRAME_ZERO`, `WINDOW_CROSSES_RUN_START`, `WINDOW_CROSSES_RUN_END` |
| a camera shot with no validated court | `NO_VALIDATED_COURT_FOR_THE_CAMERA_SHOT` |
| a missing or repeated timestamp, a window that does not span one second, a hit time that disagrees with the timeline | `WINDOW_TIMESTAMP_MISSING`, `WINDOW_TIMESTAMPS_NOT_INCREASING`, `WINDOW_TIME_SPAN_NOT_THE_TRAINING_SPAN`, `HIT_TIME_DISAGREES_WITH_TIMELINE` |
| an unknown hitter, or more than four tracks in the window | `HITTER_UNKNOWN` with the rule's reasons, `MORE_THAN_FOUR_PLAYER_TRACKS_IN_WINDOW` |
| a hitter track that is not one track for the whole window | `HITTER_TRACK_STARTS_INSIDE_WINDOW`, `HITTER_TRACK_ENDS_INSIDE_WINDOW`, `HITTER_TRACK_ID_DUPLICATED_IN_A_FRAME`, `HITTER_TRACK_POSITION_JUMP`, `HITTER_TRACK_OVERLAPS_ANOTHER_PLAYER_IN_WINDOW` |
| no measured hitter pose at the contact frame | `HITTER_TRACK_ABSENT_AT_CONTACT`, `HITTER_BOX_PREDICTED_AT_CONTACT`, `HITTER_POSE_MISSING_AT_CONTACT` |
| no observed shuttle in the window | `NO_OBSERVED_SHUTTLE_IN_WINDOW` |

## 6. The compatibility experiment: `opponent_masking_compatibility/1`

**Status: `BLOCKED`. Not run.**

| blocker | source |
|---|---|
| `CHECKPOINT_LICENCE_UNRESOLVED` | the model manifest. Under this round's rule, an unresolved permission limits work to source inspection and interface design, so the checkpoint was not loaded |
| `NO_LABELLED_SINGLES_DATA_AUTHORISED_FOR_THIS_EXPERIMENT` | no record authorises a labelled singles set for it. The only labelled set is BFMD, whose terms are research-only and which this project treats as `LICENSE_BLOCKED` |

**The protocol, as implemented in `compare_opponent_masking` (PROPOSAL until the owner accepts it):**

1. **Data:** labelled singles windows built by the unchanged builder. Validation partition only. The two test partitions were never read by the training run and stay unread; an authorisation that names them is refused.
2. **Two arms, same windows:** unmodified, and with columns 97–100 set to 0. Nothing else differs; the function reports the number of other cells changed, which must be 0.
3. **Reported:** how often the opponent was present in these windows; the share of predictions that change, and which class moves to which; the mean change in the top score; accuracy and macro-F1 for both arms; the same per video.
4. **Also reported:** the share of training frames in which the opponent group was masked. It can be read from the normaliser stored in the checkpoint (one minus the stored mean of `opponent.present`), without running the model. It needs the checkpoint to be loaded, so it is blocked with the rest.
5. **Decision:** none is made by the code. No acceptance value has been set, and setting one is the owner's decision. The result is labelled `OWNER_DECISION_REQUIRED_NO_ACCEPTANCE_VALUE_SET`.

**This is an ablation on singles data. It is not a doubles evaluation and must not be reported as one.** It can show that masking harms the classifier on singles. It cannot show that the classifier works on doubles.

**What was executed instead (software logic only, not evidence):** the function ran on synthetic windows with untrained weights. The tests confirm that only the four columns change, that each of the four is masked, that trained weights are refused, and that the scoring matches a case worked by hand.

## 7. What is not claimed

- No doubles evaluation was performed. No doubles footage is cleared for evaluation, and no labelled doubles set exists.
- No four-player generalisation, doubles accuracy or test performance is claimed.
- Masking the opponent group is an experiment. It is not shown to be safe.
- The 12 BFMD labels are not mapped to the production classes.
