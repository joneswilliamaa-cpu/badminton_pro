# Four-player doubles: an explainable rule-based stroke classifier (2026-11-02)

**Verdict: the rule-based classifier is built, tested on generated rallies, and switched off.** For
each contact the side-first attribution assigned to a player track, it names one of seven strokes,
with the rule that fired and the evidence that rule read. Otherwise it reports UNKNOWN with the
reason. It is not a trained model. Its score is evidence strength, not a probability. **Its accuracy
on real footage is unknown:** no independently annotated doubles footage exists to measure it on
(section 9). The classes it names are the **proposed** taxonomy, which nobody has approved. Every
production flag is unchanged and off.

Current regression record: `rules22_RUN_20261102T205924` (VALID_PASS).
Rollback: `outputs/stroke_classification/rollback/four_player_rule_stroke_20261102/`.
Builds on `reports/FOUR_PLAYER_STROKE_ADAPTATION.md` (the TCN path, unchanged by this round).

---

## 1. What was inspected

| Component | What the repository actually has |
|---|---|
| TCN stroke classifier and doubles adaptation | `src/doubles_stroke/` (31 × 122 window of the attributed hitter plus partner and opponents). No trained or approved checkpoint, so every TCN record reads UNKNOWN (`MODEL_UNAVAILABLE`). Not changed; the rules write their own block beside it. |
| Hitter attribution | `src/contact_events/hitter_attribution.py` (`/3`). It takes the side from the shuttle's turn, then picks a player on that side. It names a **track**, or reports UNKNOWN with reasons, and gives an uncalibrated strength. |
| Contact detection | The served contact detector's events (`result["contact"]["events"]`: frame and side). An earlier round measured precision 0.73 and recall 0.56. This round did not re-measure them. |
| Player tracking and stable ids | Local track ids per camera run. `players[].identity.stable_player_id` is written only when the identity layer runs, and is often null. |
| Pose | **ViTPose** (COCO-17, `src/components/pose_estimator.py`) on measured rows only. **The pipeline has no RTMPose output.** RTMPose is named only in one benchmark script's list of model families. |
| Shuttle | Each trajectory point is tagged OBSERVED, INTERPOLATED, PREDICTED or MISSING (`shuttle_trajectory.py`). Earlier rounds measured detection recall at about 0.68. |
| Racket | Detector **boxes** per frame. `players[].racket_association` names a racket for a track only when the racket-association layer is enabled, which it is not by default. **There is no racket angle, face or speed anywhere in the pipeline.** |
| Court geometry and landing | One validated court per camera shot (court_policy's plan), plus placement and orientation checks. The landing layer estimates only a rally's **last** flight; a mid-rally flight ends at the next contact. |
| Taxonomy | Proposed: smash, clear, drop, drive, net_shot, lift, serve (`config/doubles_stroke_class_definitions.proposed.json`). Block, push/rush, net kill and press are named non-classes. There is no approved taxonomy (`config/doubles_stroke_taxonomy.json` is absent). |
| Dashboard | The coach panel (`trajectory_evidence_service.py` and `views/trajectory_evidence.py`). It appears only on the flagged dashboard route, which is off. |
| Protected state | 59 protected files and the 15 court-side frozen files were not touched. Rollout `LEGACY_ALL_OFF`, release `INTEGRATED_DISABLED`, training `TRAINING_BLOCKED`. |

## 2. The classifier

Two new modules, kept apart from the TCN path so the two can be compared later:

- `src/doubles_stroke/rule_features.py` (`doubles_stroke_rule_features/1`) measures signals from the existing records only.
- `src/doubles_stroke/rules.py` (`doubles_stroke_rules/1`) turns signals into bands, evaluates the rules, settles conflicts, scores evidence strength, and writes the `hitter_stroke_rules` block.

**Whose stroke.** Only a contact the attribution layer named a TRACK for. If the attribution is
UNKNOWN, so is the stroke, and nothing is measured. There is no nearest-player and no rear-partner
fallback. A wrong attribution is not corrected: the named track's own evidence is read, and the
record says which track that was. The contact also abstains when:
- the track has no measured row at the contact;
- its box jumps by more than half its height between frames in the 31-frame window (a possible track switch);
- the identity layer marks it `AMBIGUOUS` or still a candidate.

**Court.** The shot must have a validated court whose placement is plausible and whose orientation
is OK. The hitter's feet must stand on the attributed half, within 2 m of the court lines.

**Evidence minimum.** The same rule as the TCN path: at least 8 measured hitter-pose frames and at
least 3 observed shuttle points in the 31-frame window.

## 3. Features used

Each signal is MEASURED with a unit, or MISSING, AMBIGUOUS or UNAVAILABLE with a reason. Nothing is imputed.

| Signal | Unit | From |
|---|---|---|
| `contact.height_bh` | hitter box heights above the shoulder line | the observed shuttle point at the contact (±2 frames) and the hitter's shoulders. At the contact the shuttle is at the racket, at about the hitter's depth. **The wrist never stands in for a missing shuttle point.** |
| `hitter.arm_raised_bh` | box heights above the shoulder line | the **higher** visible wrist. Left and right labels are mirrored in about 13 % of the project's pose data, so handedness is never used. |
| `hitter.depth_m` | m from the net | the hitter's feet (ankle midpoint, else the box bottom) on the shot's validated court |
| `hitter.feet_speed_mps`, `hitter.depth_velocity_mps` | m/s | the feet over the 15 frames before the contact |
| `pair.depth_vs_partner_m` | m (negative: the hitter is nearer the net) | the hitter and the partner, with roles fixed at the contact |
| `flight.time_to_next_s` | s | the next contact, and only when it is on the **other** side within 3 s |
| `flight.end_depth_m` | m from the net | the next hitter's feet (from that contact's attribution), else the landing layer's ESTIMATED landing for a rally's last flight |
| `racket.offset_from_wrist_bh` | box heights | the associated racket box against the higher wrist. Only when the association layer ran; otherwise UNAVAILABLE. |
| `rally.serve_context` | TRUE / FALSE / UNKNOWN | the rally records, else the gap to the previous contact. A contact within 2.5 s of the camera shot's start is UNKNOWN. |

**Deliberately not used:**
- **Shuttle image speed.** It mixes height and depth, so flight time between two contacts is used instead.
- **Racket angle.** No such measurement exists.
- **Contact height in metres.** The camera is monocular, so heights are relative to the hitter's own body.

## 4. The rules

Condition kinds: **REQUIRED** must be evaluable and hold; **CONSTRAINT**, if evaluable, must hold;
**SUPPORT** only raises the score. A missing signal makes its condition NOT_EVALUABLE, never failed.

| Class | Rule | Required | Constraints | Support | Rationale |
|---|---|---|---|---|---|
| smash | RB-SMASH-1 | height OVERHEAD; flight FAST | hitter depth MID/REAR | arm RAISED; racket ABOVE; pair BEHIND/LEVEL | overhead contact, short flight; not from the front court (a net kill is not a smash) |
| clear | RB-CLEAR-1 | height OVERHEAD; flight SLOW | flight end REAR; hitter depth MID/REAR | arm RAISED; racket ABOVE | overhead contact, long flight ending at the back |
| drop | RB-DROP-1 | height OVERHEAD; flight end FRONT | flight MEDIUM/SLOW | arm RAISED; racket ABOVE | overhead contact, flight ending in the front court, not fast |
| drive | RB-DRIVE-1 | height MID; flight FAST | hitter depth MID/REAR; flight end MID/REAR | — | waist-to-head contact, short flight; not from the front court (a push or rush is not a drive) |
| net_shot | RB-NET-1 | hitter depth FRONT; height MID/UNDERHAND; flight end FRONT | flight MEDIUM/SLOW | motion TOWARD_NET/STILL; pair FRONT | contact below the head from the front court, answered or landing at the front |
| lift | RB-LIFT-1 | height MID/UNDERHAND; flight end REAR | hitter depth FRONT/MID; flight MEDIUM/SLOW | racket BELOW | contact below the head, flight ending at the back |
| serve | RB-SERVE-1 | serve context TRUE; feet STATIONARY; height MID/UNDERHAND | hitter depth FRONT/MID | — | first contact of a rally, feet still, contact below the head (Laws, 9.1) |

**Conflicts.** When every REQUIRED band is evaluable, the seven rules exclude each other.
Conflicts arise from missing evidence, and every conflict is an abstention; there is no tie-break:

| Outcome | Result |
|---|---|
| one candidate, nothing undecided | CLASSIFIED, with that rule's id |
| a candidate plus another rule not ruled out | UNKNOWN, `RULE_CONFLICT`; each rule not ruled out is listed |
| no candidate, some rule undecided | UNKNOWN, `INSUFFICIENT_EVIDENCE`; the missing signals are listed |
| every rule excluded | UNKNOWN, `NO_RULE_MATCHED`, `POSSIBLY_A_STROKE_OUTSIDE_THE_TAXONOMY` |

**Serve gating** is symmetric:
- serve context TRUE scores only the serve rule;
- FALSE excludes the serve rule;
- UNKNOWN leaves the serve rule undecided, so an underhand or mid-height contact then abstains.

**Score: evidence strength, not a probability.** It is the mean, over all the classified rule's
conditions, of:
- 0 when the condition is not evaluable;
- otherwise min(1, how far the value sits inside its band ÷ that band's scale).

So missing support lowers the score, and a value just past a threshold scores near 0. When a stroke
is named, rule agreement is total: one candidate, none undecided. Each record carries:
- `confidence_meaning: RULE_EVIDENCE_STRENGTH_NOT_A_PROBABILITY`;
- `calibrated: false`;
- `is_trained_model: false`.

## 5. Thresholds and units

Every threshold was declared before any data was scored and none was tuned; there is no real data
to tune on. They can be overridden in `config/doubles_stroke_rules.json` (absent today). An unknown
key, a non-number or inconsistent bands make the whole layer `CONFIG_INVALID`, and no record is
produced.

| Setting | Default | Unit | Why |
|---|---|---|---|
| overhead_min_contact_height_bh | 0.20 | box heights above the shoulders | about the top of the head |
| underhand_max_contact_height_bh | −0.33 | box heights above the shoulders | about waist level |
| front_max_depth_m | 2.2 | m from the net | just behind the short service line (1.98 m) |
| rear_min_depth_m | 4.4 | m from the net | two thirds of the 6.70 m half court |
| fast_max_flight_s | 0.70 | s | a smash or drive crosses in well under a second |
| slow_min_flight_s | 1.10 | s | a clear or lift spends over a second in the air |
| stationary_max_feet_speed_mps | 0.5 | m/s | a server's feet stay on the floor |
| motion_min_speed_mps | 0.5 | m/s | slower movement is not a direction |
| arm_raised_min_wrist_height_bh | 0.10 | box heights | the higher wrist clearly above the shoulders |
| racket_min_offset_bh | 0.05 | box heights | racket clearly above or below the wrist |
| pair_depth_margin_m | 0.5 | m | clearly in front of or behind the partner |
| min_confidence | 0.0 | 0 to 1 | no floor: no evaluation exists to choose one |
| strength_scale | per band | each signal's unit | how far inside a band counts as full strength |
| window_pre_frames / window_post_frames | 15 / 15 | frames | the existing contact window |
| min_keypoint_confidence | 0.3 | keypoint score | below it, not visible |
| contact_search_frames | 2 | frames | how far from the contact the shuttle point and pose may be |
| min_motion_frames | 5 | frames | measured feet needed for a speed |
| max_box_jump_bh_per_frame | 0.5 | box heights per frame | a larger jump: possible track switch, abstain |
| max_flight_s | 3.0 | s | a longer gap is not one flight |
| rally_gap_s | 2.5 | s | the landing layer's rally gap |
| off_court_margin_m | 2.0 | m | feet further outside the lines are implausible |

## 6. Classes

| Supported (proposed, not approved) | smash, clear, drop, drive, net_shot, lift, serve |
|---|---|
| **Unsupported, always UNKNOWN** | block, push/rush, net kill, press; serve types (high, low, flick) are not separated |
| What happens to an unsupported stroke | No rule matches it (`NO_RULE_MATCHED`) or two rules do (`RULE_CONFLICT`). It is never moved to the nearest class. The tests check that a front-court push is not a drive and a front-court kill is not a smash. |
| With an approved taxonomy | Its labels are used. A rule whose class is not in it is not scored. A taxonomy class with no rule is listed and can never be output. |

## 7. Dashboard

On the coach panel, a separate table titled **"Rule-based stroke (explainable rules, not a trained
model)"** shows, for each contact:
- frame, hitter, stable player;
- stroke, rule-based confidence (as text), rule;
- evidence (the bands read), why unknown;
- mode `RULE_BASED`.

The caption says:
- the score is not a probability;
- the classes are proposed, not approved;
- accuracy on real footage has not been measured.

The TCN's stroke column above it is unchanged, so the two stay separate. A refused, failed or
misconfigured rule layer is printed, never hidden. All of this appears only on the flagged route
with the switch on, and both are off.

**Switch:** `"hitter_stroke_rules"` in `config/contact_trajectory_layers.json` (the file is absent,
so it is off).
- It needs `side_first_attribution` on. Without that layer it reports `NEEDS_SIDE_FIRST_ATTRIBUTION` and classifies nothing.
- The rollout gate lists it as a feature and BLOCKS it: no owner authorisation, no passing independent evaluation, and it depends on attribution.

## 8. Evaluation path

`scripts/doubles_evaluation.py` scores predictions against independently annotated doubles truth. It
refuses with exit 3 unless the rights records clear every video for `evaluation`, and it refuses
synthetic rows. For rule-based predictions (`rule_predictions(block)` turns the layer's block into
prediction rows) it reports:

- accuracy, per-class precision, recall and F1, the confusion matrix, abstention rate;
- **rule coverage**: labelled events a rule named, and per rule how often it fired, on which true labels, and how often it was right on the correct hitter;
- performance per player, per match and per camera view;
- strokes named on a **wrong hitter**, counted separately and never scored as correct;
- true labels outside the taxonomy, and how often a rule named a class there anyway.

The TCN and the rules are scored by the same function from separate prediction files, so they can
be compared on the same truth.

## 9. Real-footage evaluation: blocked

| Measure | Result |
|---|---|
| Accuracy, per-class P/R/F1, confusion | NOT MEASURED |
| Abstention rate, rule coverage | NOT MEASURED |
| Per player, per match | NOT MEASURED |
| Incorrect hitter attribution | NOT MEASURED |
| Independently labelled doubles events | 0 |

What blocks it, in order (each item is a record or a person; this round created none):
1. Rights and consent records for each doubles video.
2. Annotators and an adjudicator registered, and the annotation contract approved.
3. Independent hitter and stroke labels, reviewed by a second person, and exported.
4. Run the layer on those matches and score them with `scripts/doubles_evaluation.py`.
5. Taxonomy approval, then a production decision. Both are separate owner steps.

**The synthetic tests are not accuracy evidence.** The generated rallies were built so that each
rule's conditions hold. They show the code reads the right player's evidence and decides as
documented; they do not show how often the rules agree with a human on real footage.

## 10. Limitations and known failure cases

1. **Serves are rarely reached.** The side-first attribution needs shuttle points before a contact,
   and a serve has none, so on real records the serve is usually attributed UNKNOWN and the serve
   rule never runs. The tests give the serve's attribution record directly.
2. **Front-court exchanges are often unattributed.** With both hitters near the net the shuttle's
   image path is nearly flat, so the attribution refuses. Net shots and pushes will mostly read
   UNKNOWN.
3. **Missed contacts distort flight time.** The contact detector missed about 44 % of contacts in
   an earlier measurement. One missed contact makes the next contact land on the same side; that is
   caught (`NEXT_CONTACT_ON_THE_SAME_SIDE`). Two missed contacts are not caught, and the flight time
   triples.
4. **Contact height needs the shuttle at the contact.** The shuttle is often unseen there (racket
   occlusion; recall about 0.68 overall), and then most rules abstain.
5. **Overhead versus mid at head height.** A flat drive taken at head height can read OVERHEAD and
   then match nothing, or a smash if its flight is fast.
6. **A defensive clear from a low contact reads as a lift.** The two are separated only by contact
   height. That is the confusion the taxonomy itself records between them.
7. **Depths assume the shot's court quad is the court's outer lines.** A consistently misplaced
   court that passes the placement check shifts every depth.
8. **Racket evidence is absent by default.** Racket support counts as 0, which lowers every
   overhead score.
9. **Every threshold is declared, not fitted,** and `min_confidence` is 0.

## 11. Tests

`tests/test_doubles_stroke_rules.py`: 22 tests, all on generated rallies.

| Brief's test | Test |
|---|---|
| all four player ids | 01: each of tracks 1 to 4 is read from its own rows, with its own partner and stable id |
| hitter attribution failure | 02 (UNKNOWN; a wrong track is read, never corrected), 03 (track jump, ambiguous identity, track absent at the contact) |
| each supported rule | 04: all seven, each from a world built for it |
| conflicting rules | 05: candidate plus undecided; two candidates; no tie-break |
| missing pose or shuttle | 07: no pose, no shuttle, no shuttle at the contact (the wrist does not stand in), hidden wrists |
| invalid court geometry | 08: no validated court, implausible placement, feet on the other half, feet off the court |
| unknown stroke | 06: no rule matches; a push is not a drive; a kill is not a smash |
| unsupported taxonomy classes | 09: a class outside the approved list, a class with no rule, no taxonomy at all |
| thresholds and units | 10, 11: documented units and reasons, band edges, bad settings refuse, a threshold change changes the answer, the score's definition |
| dashboard output | 15, 16: rows, the separate table, captions, a failed layer shown |
| disabled features | 17: off by default, needs attribution, refusal, rollout gate |
| regression compatibility | 18: nothing else in the result changes, the generator's default output is unchanged, cache key |
| also | 12 (moving server), 13 (racket), 14 (serve context and gating), 19 (no video opened, no model imports), 20 (evaluation and rule coverage), 21 (runner lists it), 22 (flight checks) |

Mutation: **248 / 248 mutants killed (0 could not be applied).** 0 restricted-video attempts, nothing left behind. 51 mutants are new this round, one per
safeguard:
- the wrist standing in for the shuttle, track jumps, feet on the other half or off the court;
- same-side and over-long flights, the landing estimate, serve context;
- racket association, the higher wrist, the motion's sign, keypoint confidence;
- every gate in `rules.py`, the conflict rule, the serve gate, the score's cap and floor;
- the taxonomy checks, the settings checks, the record's mode, version and reason fields;
- the switch and its dependency, the cache key, the rollout entry;
- the panel rows and rule coverage.

**The first full run caught 245 of 248.** The three rule-coverage mutants in
`scripts/doubles_evaluation.py` survived. My test imported that script as a top-level module, so the
harness's mutated copy (placed on the `scripts` package path) was never loaded. The test now
imports it as `from scripts import doubles_evaluation`, as the other doubles test does. All three
were then caught, and the full run above is the one on the final files.

## 12. Regression and protected state

**Full regression: `rules22_RUN_20261102T205924`, `VALID_PASS`.** It is now the current record.

| | previous (`adapt22_RUN_20261102T170435`) | this round |
|---|---|---|
| modules | 83 | 84 (`tests/test_doubles_stroke_rules.py` added) |
| passed | 3,453 | **3,475** |
| failed | 4 | **4, the same four** |
| new failures | | **0** |
| guard (deny mode) | | **0 restricted attempts**, 128 guarded processes |

**Known failures, unchanged, not caused by this round:**
- `src/tests/test_bfmd_contact_recall.py` 24 (`the_project_corpus_remains_isolated`)
- `src/tests/test_rally_segmentation.py` 48
- `test_stroke_inference` (online checkpoint)
- `test_stroke_model_training` 11

**Three existing tests changed, with the same strictness, because the switch gained a key:**
- `tests/test_trajectory_layers.py` and `courtside_viz/tests/test_courtside_viz.py` compared the
  switch's values with an exact two-key dict. They now compare with the full defaults plus those two
  keys, which still pins every key's value.
- `tests/test_production_readiness.py` lists each feature's evaluation in its "everything passed"
  check. `hitter_stroke_rules` was added to that list.

**Callers that build a switch with only the two old keys** (several test helpers do) raised on the
new key in my first focused run. The attach step now reads a missing key as off
(`Switch.on`), and a mutant pins that.

**Suites outside the regression runner,** on the final files:

| Suite | Result | Note |
|---|---|---|
| `four_player_annotation/tests/test_four_player_annotation.py` | 51 / 1 | Test 15 (`court_side_validation.py:774 FILE_PATH`): known, failing since 2026-10-22 |
| `four_player_annotation/tests/test_hitter_ground_truth.py` | 20 / 0 | |
| `src/tests/test_coach_dashboard.py` | 75 / 1 | Test 16 (player detail charts): known, same result in the previous round |
| `src/tests/test_streamlit_dashboard.py` | 110 / 0 | |
| `tests/test_footage_rights_gate.py` | 93 / 0 | |
| `tests/test_court_side_validation.py`, `tests/test_court_side_attribution.py` | 10 / 0, 10 / 0 | |
| `src/tests/test_annotation_app_reliability.py` | 9 / 0 | |
| `courtside_viz/tests/test_courtside_viz.py` | 21 / 0 | test 18 updated for the new switch key |

Every result is the same as in the previous round.

| Check, on the final files | Result |
|---|---|
| Protected files (`dashboard_wiring_protection` compare `fp_before` to `rules_after`) | **59 compared, 0 changed**; live fingerprint identical; manifest verification OK; rollback materials preserved; git HEAD unchanged |
| Court-side freeze (`verify_freeze`) | no difference |
| Rollout state | `LEGACY_ALL_OFF`, 10 flags, 0 on, 0 violations |
| Release state | `INTEGRATED_DISABLED` |
| Four-player training readiness | `TRAINING_BLOCKED`, exit 3, `training_started: false` |
| Switch and approval files | absent: `config/contact_trajectory_layers.json`, `config/doubles_stroke_rules.json`, `config/coach_video_candidates.json`, `config/doubles_stroke_model.json`, `config/doubles_stroke_taxonomy.json` |
| Stroke readiness baseline (`after_four_player_rule_stroke_20261102` vs `after_four_player_stroke_adaptation_20261102`) | only the expected changes: the new switch key (`hitter_stroke_rules: false`), the current record, +22 passed tests, this round's rollback folder, one more untracked entry, and the previous round's rollback folder gaining its snapshot (written after that round's baseline) |
| Whole-tree listing | identical before the mutation run and after the regression, the checks and the outside suites |
| Footage | no real or restricted video opened, decoded, hashed or processed |
| Training | none; the rules need none |


## 13. Production flags now

| Flag or state | Value |
|---|---|
| `config/contact_production_flags.json` | court_policy `production_first_valid`; shuttle_trajectory, temporal_contact, doubles_attribution, contact_diagnostics all `false` (unchanged) |
| `config/contact_trajectory_layers.json` | absent: side_first_attribution, landing_estimate and hitter_stroke_rules all off |
| `config/doubles_stroke_rules.json` | absent: the declared defaults |
| Dashboard route | legacy |
| Rollout | `LEGACY_ALL_OFF`, 10 features, 0 on, 0 violations (`hitter_stroke_rules` is new and BLOCKED) |
| Release | `INTEGRATED_DISABLED` |
| Four-player training | `TRAINING_BLOCKED` (nothing was trained; the rules need no training) |

## 14. Files

**Nothing is committed and nothing is staged.** HEAD is still `530a38d`.

**Created (4):**
- `src/doubles_stroke/rule_features.py`
- `src/doubles_stroke/rules.py`
- `tests/test_doubles_stroke_rules.py`
- this report

**Modified (12).** Three are tracked files that already had uncommitted changes from earlier rounds:
- `src/contact_events/rollout.py`: the `hitter_stroke_rules` feature and its requirements;
- `scripts/contact_stroke_tests.py`: the new test module (84 modules);
- `tests/test_production_readiness.py`: the new feature's evaluation in the all-evidence list.

Nine are untracked files from earlier rounds:
- `src/contact_events/trajectory_layers.py`: the third switch key, `Switch.on`, the attach step, the cache key;
- `src/contact_events/synthetic_rally.py`: optional per-contact heights (the default output is byte-identical);
- `streamlit_app/services/trajectory_evidence_service.py` and
  `streamlit_app/dashboard/views/trajectory_evidence.py`: the rule rows and their separate table;
- `scripts/doubles_evaluation.py`: `rule_predictions` and rule coverage;
- `tests/trajectory_layers_mutation.py`: 51 mutants, and the rule tests added to each mutant's run;
- `tests/test_trajectory_layers.py` and `courtside_viz/tests/test_courtside_viz.py`: the switch comparison (section 12);
- `src/doubles_stroke/__init__.py`: docstring only.

**Backed up and left unchanged (3):** `tests/test_trajectory_evidence_panel.py`,
`src/eval/trajectory_scoring.py`, `streamlit_app/services/courtside_overlay_service.py`.

**Not changed:**
- the TCN path (`src/doubles_stroke/` model, features, inference, training and dataset modules);
- every protected, fingerprinted and frozen file;
- every manifest and earlier baseline;
- every rights, consent, reviewer, approval and taxonomy record;
- every production flag.

**Records written under `outputs/` (git-ignored):**
- the regression run folder;
- the readiness baseline `outputs/stroke_classification/baselines/after_four_player_rule_stroke_20261102.json`;
- this round's rollback folder;
- the protection capture `rules_after`.

The baseline counts 16 files in the rollback folder. One of them was a stray Python bytecode cache
folder inside `before/`, written at 19:17 when I imported the backed-up `synthetic_rally.py` to
confirm the generator's default output was unchanged. I removed it after the baseline was taken; the
folder now holds the 15 backups plus `SNAPSHOT.json` and `ROLLBACK.md`.

## 15. Rollback

See `outputs/stroke_classification/rollback/four_player_rule_stroke_20261102/ROLLBACK.md`.

**The task is complete as code and tests only.** The rule-based classifier is not validated on real
footage and not production-ready. Its classes are proposed, not approved.
