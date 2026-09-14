# Stroke Classifier Training & Benchmark — Report

```
TRAINING_ELIGIBLE:      0        TRAIN_ROWS: 0   VALIDATION_ROWS: 0   TEST_ROWS: 0
TRAINING_PERMITTED:     NO       FIRST BLOCKER:  DATASET_NOT_READY

LOGISTIC_REGRESSION     AVAILABLE    NOT_ATTEMPTED
RANDOM_FOREST           AVAILABLE    NOT_ATTEMPTED
XGBOOST                 UNAVAILABLE  XGBOOST_UNAVAILABLE

SELECTED_MODEL:         none         TEST PARTITION:  never read
MODEL_TRAINED:  NO   MODEL_EVALUATED:  NO
ACTIVATION_APPROVED: NO   PRODUCTION_VALIDATED: NO

FIT CALLS:              0
```

**NO ESTIMATOR WAS FIT. NO MODEL METRICS WERE FABRICATED. NO MODEL ARTIFACT WAS CREATED
AS A TRAINED MODEL.**

This is CASE B, and it is a result rather than a failure. The complete pipeline exists —
three estimators, validation-only selection, one untouched test evaluation, a versioned
artefact and a registry — and it refuses to run.

---

## 1. Why the gate is shut

Ten requirements, each read from the frozen manifest, the split manifest or a policy
service. Seven are unmet.

```
requirement                        met   needs
FREEZE_MANIFEST_CONSISTENT         yes   the frozen manifest matches the live services
DATASET_READY                      no    DATASET_READY is YES in the frozen manifest
TRAINING_ELIGIBLE_ROWS             no    at least one training-eligible row
DOMAIN_APPROVED_ROWS               no    at least one domain-approved label mapping
TRAIN_ROWS                         no    a non-empty TRAIN partition
VALIDATION_ROWS                    no    a non-empty VALIDATION partition
TEST_ROWS                          no    a non-empty TEST partition
FEATURE_SCHEMA_COMPATIBLE          yes   the matrix's schema matches the live schema
SPLIT_ISOLATION_VERIFIED           yes   no group in two partitions, on any key
EVALUATION_POLICY_APPROVED         no    an approved policy, or one permitting training
```

```
TRAINING_BLOCKERS
  DATASET_NOT_READY
  NO_ELIGIBLE_TRAINING_ROWS
  DOMAIN_MAPPING_NOT_APPROVED
  INSUFFICIENT_SPLIT_DATA
  EVALUATION_POLICY_NOT_APPROVED
```

Three requirements DO hold, and they matter: the freeze manifest is consistent with what
the services currently produce, the feature schema matches, and split isolation is
verified on all five keys. **The pipeline is not blocked by its own plumbing.**

## 2. Zero fits, proved at runtime

Every `.fit` in the service lives in one function, `_fit_estimator`, which raises
`TrainingRefused` unless it is handed an open gate and a non-empty matrix. Two independent
checks:

```
test_06   AST: no function other than _fit_estimator fits anything
test_02   runtime: every public function is called; MT.fit_calls() does not move
test_04   a fit against a shut gate raises, and the counter does not move
test_05   a fit with an open gate and zero rows raises NO_ELIGIBLE_TRAINING_ROWS
```

The runtime counter is there because a source scan cannot see a fit reached through a
lambda or a `getattr`. `fit_calls()` is 0 in the published artefact.

## 3. The CASE A path was executed, on a synthetic fixture

**A fit path that has never run is one that breaks the day the gate opens.** §35 says the
phase succeeds when the repository can deterministically do CASE A *or* CASE B, so both
are tested. CASE A runs against a fixture built inside the test module — pipeline
verification, never data. `test_13` asserts no artefact contains a `feature_vector`,
`design`, `targets` or `class_probabilities`, so the fixture cannot have leaked into one.

What it demonstrated, on 120 train / 45 validation / 45 test synthetic rows over the real
19-name schema:

```
                        validation macro-F1     validation accuracy
LOGISTIC_REGRESSION            0.2858                 0.2889
RANDOM_FOREST                  0.6841                 0.6889
XGBOOST                        not available

SELECTED (on validation)  RANDOM_FOREST
TEST, read exactly once   macro-F1 0.8013   weighted-F1 0.8013   accuracy 0.8000

per class      support  TP  FP  FN      F1
  SMASH             15  12   2   3   0.8276
  CLEAR             15  11   5   4   0.7097
  DROP              15  13   2   2   0.8667

confusion (rows observed, columns predicted)
  SMASH  [12,  3,  0]
  CLEAR  [ 2, 11,  2]
  DROP   [ 0,  2, 13]

per dataset    ShuttleSet 0.7746    ShuttleSet22 0.8278
probabilities  MEASURED, threshold_applied None
```

**The first fixture was linearly separable and both models scored macro-F1 1.0.** That
exercised the tie branch — `selected_model` stayed None and the test partition was never
read, which is the declared behaviour — and never reached the test evaluation. The fixture
is now deliberately non-separable so the two models diverge, and `test_62` keeps a
separable one to pin the tie behaviour.

Also verified there: a repeated run is identical (`test_60`), the fit sees TRAIN only
(`test_63` — fitted row count 120 against a 210-row matrix), and a class absent from TEST
reports `support` 0 with `NOT_EVALUATED` metrics rather than 0.0 (`test_56`).

## 4. XGBoost is unavailable, and nothing impersonates it

```
LOGISTIC_REGRESSION   sklearn 1.9.0    AVAILABLE
RANDOM_FOREST         sklearn 1.9.0    AVAILABLE
XGBOOST               xgboost —        UNAVAILABLE
```

Measured by importing, not assumed from a name. XGBoost is not importable in `.venv313`,
and **this repository declares no dependency manifest at all** — no `requirements.txt`, no
`pyproject.toml`, no `environment.yml` — so what counts as an accepted dependency can only
be read off the installed interpreter. Installing it would change a runtime that is pinned
to back existing checkpoints, for a training run that cannot execute.

So it is reported `XGBOOST_UNAVAILABLE` with the exact command that would change that:

```
.venv313\Scripts\python.exe -m pip install xgboost
```

The XGBoost branch is implemented and runs the moment the package is present.
`test_31` asserts its configured estimator is `xgboost.XGBClassifier` while Random
Forest's is `sklearn.*`, so a forest can never be reported under the XGBoost name — that
would make every comparison in this report a fabrication.

**This is a judgement call, and the owner may disagree.** If XGBoost should be installed,
say so and the third row fills in.

## 5. Features: 19, read live, and no identifier among them

```
feature_schema_version   stroke_feature_schema/1
feature_count            19        read as len(FEATURE_SCHEMA) at call time
identifier_leaks         []        feature_leakage: false
```

The design matrix admits ONLY the live schema's names, in its order, so identifiers are
excluded by construction rather than by remembering to drop them. `dataset` is among the
watched identifiers, so **no model can learn `dataset → label`**; dataset identity is
carried beside the matrix for the per-dataset breakdown and never inside it (`test_17`,
`test_59`).

`test_15` fails on the constants 74 and 65 anywhere in the service. 74 is
`features_measured`, a per-event diagnostic that takes nine distinct values across the
corpus; a matrix sized by its maximum would be 74 wide for a 19-wide schema.

**The 25 watched identifiers are declared here and in
`stroke_model_training_service.IDENTIFIER_FIELDS`, and deliberately NOT in the JSON
artefact:**

```
    dataset
    dataset_version
    match_id
    set_id
    rally_id
    stroke_id
    video_digest
    analysis_id
    event_id
    peak_frame
    partition_key
    sample_id
    label
    source_label
    source_ground_truth_label
    project_training_label
    classification_label
    prediction
    predicted_class
    ground_truth
    ground_truth_label
    taxonomy_version
    mapping_version
    alignment_version
    feature_schema_version
```

One of them is `rally_id`, and `rally_corpus.scan_for_rally_labels` searches JSON files
for that quoted key — so publishing the list made `STROKE_MODEL_EVALUATION.json` read as
a rally ground-truth corpus. **This is the third time that trap has fired in this
repository** (after `SHUTTLESET_TRAINING_DATASET.json` and
`FINAL_STROKE_TRAINING_DATASET.json`), and the remedy is the same every time: stop
publishing the list, never add the file to the scanner's exclusions. `test_13b` now
asserts all three of this phase's artefacts are unflagged AND absent from those
exclusions.

## 6. Targets: none approved, and the exclusions are named

```
target_labels                []
SHOT_CANDIDATE               excluded — the candidate marker, not a stroke subtype
SERVE                        excluded — declared INACTIVE, not approved
HIGH_SERVE / LOW_SERVE /     excluded — NOT_DECLARED: absent from the taxonomy, so not a
FLICK_SERVE                             class that could be trained even with approval
every other declared label   excluded — no approved definition
```

Every label the taxonomy declares is either a target or carries a reason for not being
one (`test_24`). Nothing is added, renamed or merged.

The target comes from `project_training_label` and never from `classification_label`.
With no approved mapping, `target_label()` returns None for all 19 source labels — which
is the first reason there is nothing to fit (`test_25`, `test_26`).

## 7. Class balance: reported, not corrected

```
imbalance_action    NO_AUGMENTATION
class_weight        null           on all three estimators
```

No oversampling, undersampling, synthesis or perturbation. No augmentation policy exists
in the repository, so none is applied. `class_weight` is null and stays null: `balanced`
would be a decision that a rare stroke's errors cost more, and nobody has made it.

`test_28` checks the AST for the operations rather than the words — the module's own
`AUGMENTATION_NOTE` names them in order to declare that none is performed, and a substring
scan flagged the declaration.

## 8. Selection and the test set

```
selection_metric        macro_f1
selection_partition     VALIDATION
test_was_consulted      false
tie_break_policy        NONE_DECLARED
```

`test_34` asserts the string `TEST` does not appear anywhere in `select()`. Accuracy is
reported because it is asked for and is not the selector: a majority-class predictor
scores well on it, and the candidate corpus is imbalanced 15,552 to 1,494.

Ties are reported, not broken. The evaluation policy declares no tie-breaker, so a rule
invented here would decide which model ships.

The test partition is read in exactly one place, once, after selection. With nothing
selected it was never read, and every metric reads `NOT_EVALUATED` — never 0.0, which
would say a model was measured and scored nothing.

## 9. No threshold is invented

Probabilities are preserved as the estimator produced them —
`class_probabilities`, `predicted_class`, `maximum_probability` — with
`threshold_applied: None`. `test_39` fails on the float constants 0.5, 0.7, 0.8 and 0.9
anywhere in the service. Turning a probability into a decision is a threshold policy, and
that policy is separate and unapproved.

## 10. The comparison table

```
Model                State          Val macro-F1   Val wtd-F1   Test macro-F1  Accuracy
LOGISTIC_REGRESSION  NOT_ATTEMPTED  NOT_EVALUATED  NOT_EVALUATED NOT_EVALUATED  NOT_EVALUATED
RANDOM_FOREST        NOT_ATTEMPTED  NOT_EVALUATED  NOT_EVALUATED NOT_EVALUATED  NOT_EVALUATED
XGBOOST              UNAVAILABLE    NOT_EVALUATED  NOT_EVALUATED NOT_EVALUATED  NOT_EVALUATED
```

`test_38` asserts every cell is exactly `NOT_EVALUATED` and never 0 or 0.0. Test columns
are filled only for the SELECTED model even in CASE A: filling them for every candidate
would mean evaluating all of them on test, which is what turns a held-out set into a
tuning set.

## 11. The artefact and the registry

```
model_name / model_version      null
model_state                     NO_MODEL
checkpoint_path                 null
dataset_freeze_digest           8ce0503459095a9e
taxonomy_version                shot_taxonomy/1
mapping_version                 shuttleset_label_mapping/1
feature_schema_version          stroke_feature_schema/1   (19 features)
split_version / split_unit      stroke_split/2 / MATCH
random_seed                     20260910
validation_metrics              NOT_EVALUATED
test_metrics                    NOT_EVALUATED
registry_status                 NO_MODEL
on_successful_training          TRAINED_NOT_ACTIVATED
never_automatic                 PRODUCTION, ACTIVE
```

Every provenance field a trained artefact would carry is present and null with a reason.
A manifest with the fields omitted would be indistinguishable from one written before the
fields existed.

## 12. The manifest is consumed, never rebuilt

`training_gate` reads the published freeze; `feature_matrix` reads the frozen split's
group placement rather than computing one. `test_10` fails on any call to
`train_test_split`, `GroupShuffleSplit`, `KFold`, `StratifiedKFold`, `GroupKFold` or
`shuffle`.

A staleness check recomputes the freeze digest from the live services and compares it with
the stored one, across eleven fields. It currently matches. A mismatch blocks training and
is reported — never repaired by re-freezing, which would make the check unable to fail.

## 13. The seven gates

```
DEFINITION_APPROVED     NO      ANNOTATION_AVAILABLE    NO
DATASET_READY           NO      MODEL_TRAINED           NO
MODEL_EVALUATED         NO      ACTIVATION_APPROVED     NO
PRODUCTION_VALIDATED    NO
```

Five are read from `domain_review_service`, which owns them; `MODEL_TRAINED` and
`MODEL_EVALUATED` are measured here. They are reported separately because a trained model
with no activation approval is a legitimate and expected state — and on a successful fit
this module would set the first two and leave the rest exactly as they are. It writes
neither the taxonomy nor `ACTIVE_LABELS`.

```
ACTIVE_LABELS               ('SHOT_CANDIDATE',)
SERVE_STATUS                DECLARED_INACTIVE
UNDECLARED_SERVE_SUBTYPES   HIGH_SERVE, LOW_SERVE, FLICK_SERVE  (all NOT_DECLARED)
VALIDATION_STATUS           NOT_VALIDATED
```

## 14. Qwen is not the classifier

`test_51` scans the service's code and imports for `qwen`, `llm`, `ollama`, `llama`,
`generate(`, `prompt`, and for any import of `llm_service`, `narration_service` or
`ai_coach`. None is present, and every configured estimator names a scikit-learn or
XGBoost class. Qwen stays on language and narration.

## 15. Environment

```
python                  3.13.14 CPython
sklearn                 1.9.0
numpy                   2.4.4        scipy 1.18.0        joblib 1.5.3
xgboost                 UNAVAILABLE
random_seed             20260910
dependency_manifest     ABSENT
```

## 16. What would open the gate

In the order they bind:

1. **An approved domain mapping** — one badminton domain reviewer registered, and the
   mapping approved. That turns `project_training_label` from None into a class.
2. **A source of rows.** Phase 6 established the two candidate pools: 88,840 public
   annotations blocked terminally on `VIDEO_UNAVAILABLE`, and 14 project events that
   already carry a schema-compatible feature vector and need a stroke label. **The second
   is the shorter path** — annotate those 14 and the rows exist without acquiring any
   third-party footage.
3. **An approved evaluation policy**, or one that explicitly permits training without it.
4. **XGBoost installed**, if the third baseline is wanted.

Items 1–3 are decisions and annotation work. None of them is a code change here: the
pipeline runs unchanged the moment they hold.

## 17. Regression

```
TOTAL                4533 passed   18 failed   0 skipped
new tests              71          test_stroke_model_training.py, all passing
pre-existing failures  18
new failures            0
```

Entering this phase the suite stood at **4462 passed / 18 failed**. It now stands at
**4533 / 18**, and the failure LIST is identical — not merely the count.

### The regression this phase caused, and how it was fixed

`test_rally_segmentation.test_48_no_rally_ground_truth_exists_in_this_repository` failed
on the first full run:

```
STROKE_MODEL_EVALUATION.json    keys ['rally_id']    21,102 bytes
```

`rally_corpus.scan_for_rally_labels` searches JSON files for quoted rally annotation keys,
and `rally_id` is one of the 25 identifiers this phase watches for feature leakage.
Publishing the watched list made the evaluation artefact read as a rally ground-truth
corpus.

**This is the third time that trap has fired**, after `SHUTTLESET_TRAINING_DATASET.json`
in Phase 4 and `FINAL_STROKE_TRAINING_DATASET.json` in Phase 6. The pattern is now clear
enough to state as a rule: **any JSON artefact that publishes an identifier VOCABULARY
containing `rally_id` will be flagged** — a matrix field list, a watched-identifier list,
a row schema.

The remedy is the same every time and it is not the tempting one. Adding the file to the
scanner's `SELF_REFERENCE_PATHS` would silence it, and would switch the scan off for
exactly the files most likely to acquire real rally identifiers later. The list was
removed from the JSON instead and lives in `IDENTIFIER_FIELDS` and in §5 above, both
pinned by tests. `test_13b` now asserts all three of this phase's artefacts are unflagged
AND absent from those exclusions.

### Seven test failures inside the new module, and what each was

Three were self-reference traps — the module's own text declaring the ban:

```
resample        AUGMENTATION_NOTE says "resampled" to declare that nothing is
                -> scan CALLS on the AST, not the word
fit_transform   the LR config records "fit_transform touches TRAIN only", which is the
                provenance the test wants -> ban the CALL, not the substring
io.open         `_read` opens artefacts for reading, which is required
                -> ban write MODES, not the opener
```

A detail worth keeping: `_code_only()` strips bare-expression docstrings and comments, but
**a string assigned inside a dict literal survives it** — which is why the config strings
were flagged where a docstring would not have been.

Four were real gaps in the service, each fixed there rather than in the test:

```
XGBoost declared no class_weight key      -> added, recording the DECISION (XGBoost takes
                                             sample weights, not a class_weight argument)
by_dataset_note computed then dropped     -> carried through evaluate_test
the test result published no row count    -> added, so the confusion matrix reconciles
probabilities summed to 1 +/- 1.5e-6      -> the published values are rounded to six
                                             decimals; the tolerance is the rounding
```

One was a wrong assertion of mine: `test_29` asserted the phrase "which errors matter" in
a note that actually reads "errors cost more". The note was right; the test now asserts the
substance ("no approved policy", "balanced") rather than a phrase I guessed.

### The 18 pre-existing failures

Unchanged, unmodified, and all established before this phase:

```
14   the stalled analysis upload_b44dd2375c   240 declared frames, 20 rows written
 2   tests that hardcode measured values      test_coach_insights.test_29,
                                              test_visual_disambiguation.test_27
 1   test_interactive_dashboard.test_28       a path-adopted run has no content digest
 1   test_ai_analysis_ui.test_02              the model echoes an evidence-state token
                                              when a local model server answers
```

No existing test was modified and no assertion weakened.

## 18. Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

Both restarted after the training panel was added, because a running Streamlit server
keeps imported service modules cached. `test_66` renders the section through `AppTest` and
asserts the recorded run reaches the page — HTTP 200 proves the server is up, not that the
panel works. `test_64` asserts the panel contains no arithmetic and no `.fit(`.
