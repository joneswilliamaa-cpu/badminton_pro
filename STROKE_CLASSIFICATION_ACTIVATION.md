# Stroke Classification Activation — Report

```
STROKE_DATASET_REQUIRED
NO_GROUND_TRUTH_DATA
ACTIVATION_POLICY_NOT_CONFIGURED

Strokes activated:        0
Model trained:            none
Held-out evaluation:      not run
ACTIVE_LABELS:            ("SHOT_CANDIDATE",)   UNCHANGED
SERVE:                    INACTIVE              UNCHANGED
HIGH/LOW/FLICK_SERVE:     NOT_DECLARED          UNCHANGED
Validation status:        NOT_VALIDATED         UNCHANGED
```

**Phase 14 fired.** There is no independently annotated stroke dataset, so no training
happened, no model exists, and no label was activated. What was built is the machinery
that would do all three the moment a corpus exists — plus the refusals that currently
stop it, each traced to the file that produces it.

---

## 1. Number of annotated events

**Zero.**

```
SHOT_GROUND_TRUTH_CORPUS.json
  state                              EMPTY
  annotated_events                   0
  candidate_events_awaiting_review   0
  reviewers                          []
  why_empty  "no independent human reviewer has produced a label for this domain."
```

This is not an absence of a file. The corpus exists, is well-formed, declares the label
vocabulary, and states 0 with a reason. `annotated_event_count()` returns a **measured
zero**, not a fallback.

The `annotations_by_event()` reader accepts a row only when `reviewer_kind` is
`INDEPENDENT_HUMAN`. A `MODEL_ASSISTED` row is a proposal and is never counted.

## 2. Per-class annotation counts

```
CLEAR      0      DRIVE      0      SERVE     0
DROP       0      LIFT       0
SMASH      0      NET_SHOT   0
```

`dataset_report({})` returns `per_class == {}`, not a dictionary of seven zeros —
`test_39` asserts that specifically. Seven classes each showing 0 would look like seven
classes that were looked for and not found.

## 3. Usable events, and what is available to annotate

```
total events           48
annotated events        0
usable events           0        (usable = has a feature vector AND a human label)
excluded events        48
  NO_FEATURE_VECTOR    30
  NOT_ANNOTATED        18
reconciles             usable + excluded == total   ✓
```

**18 events are ready for a human to label today**, across five analyses:

```
analysis              events  with features  attributed  complete (ratio 1.0)
upload_1855839a44          3              3           2                    2
upload_5f3b8c2ce1         26              7           5                    0
upload_5fc664c081          2              2           0                    0
upload_996d06fb8b          7              2           0                    0
upload_acde4ff912          3              2           0                    0
upload_af9cbeec82          3              2           0                    0
upload_0e46ae10d1          4              0           0                    0
upload_7e2d2e46f0          0              0           0                    0
upload_b44dd2375c          0              0           0                    0   (see §14)
upload_d77844af3d          0              0           0                    0
```

Eighteen events, spread over six analyses, against a seven-class taxonomy. Even if every
one were labelled tomorrow and perfectly balanced, that is roughly 2.5 examples per class
— and §5's rule would mark every class `INSUFFICIENT_GROUND_TRUTH`. **The blocker is not
only that annotation has not happened; it is that this footage does not yet contain
enough events to annotate.**

## 4. Train / validation / test analyses

**None assigned**, because there is nothing to split. The split machinery exists and is
tested.

The split unit is the **analysis**, never the event. Two events from one rally in one
video are not independent observations; splitting them across train and test measures how
well a model memorises a video. `split_plan()` assigns roles per analysis and reports
`leakage` for any event id appearing in two roles.

`test_15` proves the guarantee on the real stored analyses: with two analyses in TRAIN and
one in TEST, the two event-id sets are non-empty and disjoint. `test_16` proves an
unassigned analysis is not silently swept into training.

## 5. Model used

**None.** No classifier was trained, so no model file, no feature importances, no
hyperparameters and no accuracy exist.

Phase 4 asks for a baseline chosen from existing dependencies. That choice was not made,
because it cannot be: a model needs labels, and there are none. Choosing and persisting an
untrained estimator would produce a `MODEL.json` that looks like progress and predicts
nothing.

`predict()` exists and returns, for every event in the repository:

```
NO_PREDICTION            no stroke classifier has been trained
INSUFFICIENT_FEATURES    the event has no measured feature vector
UNSUPPORTED_LABEL        when a stroke label is requested by name
```

with `label: None` and `confidence: None`. **No confidence value is invented** — `test_36`
scans the function for `0.5`, `1.0`, `random` and `uniform`.

## 6. Feature schema

Declared and versioned as `stroke_feature_schema/1`. Nineteen features, each named by the
block that publishes it so a vector can never mix two meanings of "speed":

```
motion.pre_contact_speed          motion.post_contact_speed
motion.pre_contact_direction      motion.post_contact_direction
motion.pre_observation_count      motion.post_observation_count
motion.direction_change           motion.curvature_pre / curvature_post
court_geometry.shuttle_court_x / shuttle_court_y
court_geometry.player_court_x / player_court_y / distance_to_net
player_geometry.pose_body_extent_x / pose_body_extent_y / pose_coverage
shuttle_geometry.approach_direction / departure_direction
```

Every value is **copied** from `shot_features` via the canonical event record. A feature in
any state other than MEASURED is **absent from the vector**, never present holding 0 or
None — an imputed zero is a value nobody observed, and once inside a vector it is
indistinguishable from a real measurement (`test_08`).

No second feature extractor exists: `test_09` walks the AST and fails on any trigonometry,
and bans `shot_features`, `experimental_analytics` and `_block(` from the module.

## 7. Held-out metrics

**Not computed.** `SHOT_EVALUATION.json` is unchanged:

```
status                  NOT_MEASURED
metrics                 null
ground_truth_events     0
blockers                no human annotations exist
                        no authority-approved threshold policy
                        no valid evaluation split
not_measured_is_not_failure:
   "NOT_MEASURED means the evaluation could not legally run. It is not a score of zero
    and must never be read as one."
```

## 8. Per-class results

None. See §7 — a per-class F1 from zero examples is not a small number, it is not a number.

## 9. Activation decisions

The policy evaluates seven requirements per label, in order, and **all** must hold:

```
1. DECLARED_IN_TAXONOMY
2. CLASSIFIER_DECISION_EXISTS
3. INDEPENDENT_GROUND_TRUTH_EXISTS
4. SUFFICIENT_TEST_SUPPORT
5. HELD_OUT_EVALUATION_COMPLETED
6. THRESHOLDS_EXPLICITLY_CONFIGURED
7. EVALUATION_PASSES_THRESHOLDS
```

Result across the whole taxonomy:

```
stroke labels governed        20
activatable today              0
first unmet requirement       CLASSIFIER_DECISION_EXISTS   (declared strokes)
                              DECLARED_IN_TAXONOMY         (serve subtypes)
```

Every stroke name fails at requirement 2 before ground truth is even reached: the
classifier implements a decision rule for exactly one label, and it is not a stroke. Even
if a corpus appeared tomorrow, requirements 2, 4, 5, 6 and 7 would all still be unmet.

**No threshold was invented.** `EVALUATION_POLICY.json` reads `NOT_APPROVED` with every
threshold null and no authority named. `threshold_authority.check_authority` would refuse
an approval from this process anyway — its `FORBIDDEN_AUTHORITIES` list contains
`"claude"`, `"assistant"`, `"model"` and `"system"`. `test_22` walks the AST of
`activation_decision` and fails on any float constant or any integer other than 0: the
only numeric comparisons are "does any exist at all", never a quality bar.

### One distinction the policy had to make

`SHOT_CANDIDATE` is **active** and would fail requirement 3. Reporting it as blocked would
say an already-active label is stuck, which is false. It is a **RECORD_CLAIM** — its truth
condition is "the feature contract was satisfied", a property of the record — whereas every
stroke name is a **WORLD_CLAIM**: "a smash happened". Stroke annotation could neither
confirm nor refute a record claim, so the policy does not govern it, and grants it nothing
(`may_activate` stays False). `test_25` pins this.

## 10. Labels still inactive

```
CLEAR   DROP   SMASH   DRIVE   LIFT   NET_SHOT   DEFENCE   SERVE
```

All eight remain `INACTIVE` in `SHOT_LABEL_TAXONOMY.json`, and the active label set is
still exactly `("SHOT_CANDIDATE",)` in both the taxonomy file and
`shot_classification.ACTIVE_LABELS`. `test_27` and `test_28` assert both.

## 11. Labels not declared

```
HIGH_SERVE   LOW_SERVE   FLICK_SERVE
```

Not in the taxonomy at all, and blocked at requirement 1. Nothing added them (`test_30`).

## 12. Player attribution limitations

Classification and attribution stay separate, exactly as before:

- A stroke can be `MATCH_LEVEL_CLASSIFIED` while attribution is unavailable. The event
  counts for the match and for nobody.
- Only a canonical `ATTRIBUTED` event ever produces a player-level row (`test_37`,
  `test_38`).
- Across the whole repository, **7 of 48 events** are attributed to a track.

Attribution was not modified by this phase.

## 13. Tests

**54 new tests** in `src/tests/test_stroke_activation_policy.py`. The guards are
structural, not numeric — the counts above will change as footage is added, but these must
not:

```
ground truth is independent of classifier output       test_01, test_02, test_04, test_05
video-level split prevents leakage                     test_15, test_16, test_17
classifier consumes canonical features                 test_07, test_09
no duplicate feature extractor                         test_09, test_47
insufficient classes stay inactive                     test_19, test_24
undeclared labels stay undeclared                      test_30
inactive labels stay inactive                          test_28, test_29
match-level separate from player attribution           test_37, test_38
ambiguous attribution creates no player count          test_38
no fake zeros                                          test_08, test_39, test_40, test_41
no unsupported predictions                             test_33, test_34, test_36
ACTIVE_LABELS changes only through the policy          test_27, test_31
serve remains inactive                                 test_29
validation status changes only after evaluation        test_51, test_52
no heuristic classifier                                test_48, test_49
no threshold invented                                  test_20, test_21, test_22
```

`test_02` is the important one: it walks the AST for a dict literal whose
`ground_truth_label` value mentions any classifier field. Training a classifier on its own
output measures self-consistency and reports it as accuracy, and that is the single
easiest way for this whole exercise to produce a convincing lie.

### Two of my own violations, caught by existing tests

While wiring the dashboard panels I wrote `len([r for r in rows if r["annotated"]])` and
`DS.ground_truth_corpus().get("annotated_events") or 0` into the view. Existing tests
caught both — `test_shot_classification_activation.test_50` (the view computes no
statistic) and `test_shot_serve_dashboard.test_56` (no zero fallback). The counting moved
into `queue_summary()`, and the fallback became `annotated_event_count()`, which returns a
measured zero rather than a defaulted one. Neither test was weakened.

## 14. Regression status

Full suite, all 77 modules, dashboards stopped:

```
TOTAL 4129 passed, 17 failed

New this phase
  test_stroke_activation_policy.py       54 pass   0 fail
Green from earlier phases
  test_shot_evidence_audit.py            56 pass   0 fail
  test_shot_classification_activation.py 55 pass   0 fail
```

Baseline at the end of the previous phase was **4091 passed, 1 failed**. The 16 extra
failures are **not** caused by this phase's changes, and I verified that rather than
asserting it.

### 16 failures, three causes, each confirmed

**(a) 14 failures — a stalled analysis on disk.** `upload_b44dd2375c` appeared during
this phase: a run of YONEX US Open footage whose summary declares **240 frames and 2
players** while its record file holds **20**. It grew between 19:03 and 19:41 and has been
static since; no pipeline process is running and `pipeline_service.running_for` returns
None. The run is dead.

Many test fixtures select "the last badminton analysis with players", which is now this
one. With 20 frames it has no rallies, no contact events and 2 tracks, so fixtures that
index `tracks[2]`, read `rally_summary["average_seconds"]`, or expect an integer candidate
count all fail.

Verified by experiment: I copied both files to the scratchpad, moved them out of
`outputs/analysis/`, re-ran the nine affected modules, and moved them back (sizes and
mtimes unchanged — 75,301 and 369,712 bytes, 19:03 and 19:41).

```
                                   with it present     with it set aside
test_coach_conversation            61 pass  2 fail     63 pass  0 fail
test_coach_intelligence            63 pass  1 fail     64 pass  0 fail
test_coach_intelligence_phase      39 pass  1 fail     40 pass  0 fail
test_coach_phase2                  47 pass  1 fail     48 pass  0 fail
test_rally_story_stroke            45 pass  3 fail     48 pass  0 fail
test_shot_serve_dashboard          75 pass  2 fail     77 pass  0 fail
test_stroke_rally_dashboard        57 pass  1 fail     58 pass  0 fail
```

**Nothing was changed to accommodate it.** These fixtures are fragile — "the last
analysis" is not a stable selector — but that is a separate piece of work and the tests
are not wrong: they are correctly reporting that the analysis they were handed cannot
support them. The stalled analysis is the user's data and was left exactly as found.

**(b) 2 failures — measured values that changed under two hardcoded tests.**
`upload_af9cbeec82` and `upload_5fc664c081` were re-run today at 18:33 and 18:54.

```
test_coach_insights.test_29_the_stated_scenario_produces_the_expected_sentences
    expects "19.56 m", "19.14 m", "0.43 m"
    the current records carry 29.08 / 31.55 / 54.54 / 65.68 m — those three values no
    longer exist in any analysis

test_visual_disambiguation.test_27_a_position_filter_narrows_candidates
    expects track_4 for "black shirt player on the right"
```

Both still fail with the stalled analysis set aside, so they have a different cause. Both
pin literal measurements from a specific analysis; re-running that analysis moved them.
Not touched — deciding whether to re-pin or re-derive them is the owner's call.

**(c) 1 failure — pre-existing and known.**
`test_interactive_dashboard.test_28_the_video_digest_comes_from_content_not_a_filename`,
the `adopt_local_path` digest issue. Untouched, as in every prior phase.

### Files

```
NEW      streamlit_app/services/stroke_dataset_service.py   queue, split, policy, predict
NEW      src/tests/test_stroke_activation_policy.py         54 tests

EDITED   streamlit_app/dashboard/views/shots.py             activation + annotation panels
EDITED   streamlit_app/services/coach_question_router.py    activation sentence, derived

INTENTIONALLY UNTOUCHED
  src/components/*            shuttle, contact, tracking, attribution, features, classifier
  src/eval/*                  shot_corpus, ground_truth_workflow, threshold_authority
  config/unified_pipeline.yaml
  SHOT_LABEL_TAXONOMY.json    no label added, none activated
  SHOT_GROUND_TRUTH_CORPUS.json · EVALUATION_POLICY.json · SHOT_EVALUATION.json
  SHOT_CLASSIFICATION_DECISION_LOCK.json
  outputs/*                   no analysis re-run, no record rewritten
```

Existing machinery reused rather than rebuilt: `src/eval/threshold_authority` for the
policy, `src/eval/shot_corpus` and `ground_truth_workflow` for the corpus vocabulary and
split-feasibility refusals already written, `shot_event_service` for the canonical event
and its features, `stroke_service` for the taxonomy read, and the central player resolver
for names.

---

## Final position

**No new stroke classification rule was introduced. No stroke was activated. No model was
trained. Nothing claims validation.**

What exists now that did not before: an annotation queue with feature vectors attached, a
split that cannot leak, a seven-requirement activation policy that reports which
requirement blocks each label, and five prediction states none of which is a zero.

What has to happen before any of it moves, in order:

1. **An independent human annotates events.** At least two reviewers, so agreement can be
   measured. 18 events are ready today; that is not enough for seven classes, so more
   footage has to be analysed first.
2. **A decision rule is implemented** for whichever labels the corpus can support.
3. **A named authority fills in and approves `EVALUATION_POLICY.json`.** Not this process
   — `threshold_authority` refuses it by name.
4. **A held-out evaluation runs** on analyses that never touched training.
5. **Only then** does a label activate, one at a time, and only the ones that pass.
