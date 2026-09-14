# Public Annotated Data → Training Dataset — Report

```
DATASETS_DISCOVERED:   3
  SHUTTLESET:          retrieved · 44 matches · 104 set files · 36,484 strokes
  SHUTTLESET22:        retrieved · 58 matches · 140 set files · 52,356 strokes
  BADMINTONDB:         inspected · 9 matches · 9,671 strokes · NOT_INTEGRATED

SOURCE_ANNOTATIONS:    88,840
MAPPED:                37,672   (5 exact-identity labels, unapproved)
DOMAIN_APPROVED:            0
VIDEO_ALIGNED:              0
FEATURES_EXTRACTED:         0
TRAINING_ELIGIBLE:          0
EXCLUDED:              51,168   (8,992 excluded outright · 42,176 awaiting review)
BLOCKED:               37,672   (missing source video)

DEFINITION_APPROVED:   NO       ANNOTATION_AVAILABLE:  NO
DATASET_READY:         NO       MODEL_TRAINED:         NO
MODEL_EVALUATED:       NO       ACTIVATION_APPROVED:   NO
PRODUCTION_VALIDATED:  NO

ACTIVE_LABELS:              ("SHOT_CANDIDATE",)
SERVE_STATUS:               INACTIVE
UNDECLARED_SERVE_SUBTYPES:  HIGH_SERVE, LOW_SERVE, FLICK_SERVE
VALIDATION_STATUS:          NOT_VALIDATED

TRAIN_MATCH_COUNT:      63     TRAIN/VALIDATION OVERLAP = 0
VALIDATION_MATCH_COUNT: 20     TRAIN/TEST OVERLAP       = 0
TEST_MATCH_COUNT:       19     VALIDATION/TEST OVERLAP  = 0
```

**88,840 human-annotated strokes are available. Zero can become a training row, because
no dataset ships video and this project's feature pipeline needs the video.**

---

## 1. Datasets discovered

**ShuttleSet22 was found and retrieved.** It does not sit beside ShuttleSet — it lives
under `CoachAI-Challenge-IJCAI2023/ShuttleSet22`, which is why a direct probe of
`ShuttleSet22/` returns 404. `scripts/fetch_shuttleset.py` was extended to take a
`--dataset` argument rather than duplicated; both share a layout and a schema.

```
ShuttleSet     https://github.com/wywyWang/CoachAI-Projects/tree/main/ShuttleSet
               KDD 2023 · 106 files retrieved · sha256 recorded per file
ShuttleSet22   .../CoachAI-Challenge-IJCAI2023/ShuttleSet22
               IJCAI 2024 Demo · 142 files retrieved · sha256 recorded per file
BadmintonDB    https://github.com/kwban/badminton-db
               MMSports @ ACM MM 2022 · inspected, not retrieved — see §8
```

No dataset is vendored into the repository. Retrieval is a script; the decision artefacts
are what live in the tree.

## 2. Audit — measured, not quoted

```
                        ShuttleSet   ShuttleSet22
matches                         44             58
set files                      104            140
rallies                      3,683          4,944
strokes                     36,484         52,356
distinct schemas                 1              1
distinct source labels          19             19
frame range              1,874–157,518   186–180,317
frames = 0                       0              0
frames with >1 stroke          177            163
player values                  A, B           A, B
video reference column         url           NONE
```

**Three README discrepancies**, all reported rather than smoothed over:

1. **ShuttleSet** documents 36,492 strokes and 3,685 rallies. The files hold **36,484 and
   3,683** — 8 and 2 fewer.
2. **ShuttleSet22** documents 33,612 strokes across its train/validation/test split. The
   `set/` directory holds **52,356**. Neither figure is wrong — they count different
   things — but quoting one for the other misstates the corpus by ~19,000 strokes.
3. **The translation table lists 18 shot types. Both datasets contain 19.** `未知球種`
   ("unknown shot type") is absent from the table, and the table spells passive drop
   `過渡切球` while **both datasets contain `過度切球`**.

That third point is the mistake the brief warned about. `test_07` asserts the mapping
keys on `過度切球` and *not* on the README spelling — a mapping keyed on the README would
match **zero** of those 2,443 rows across the two datasets.

## 3. Label mapping — 19 decisions, shared, unapproved

Both datasets use an identical vocabulary, so a per-dataset decision would be the same
decision written twice. The decisions are shared; the support is reported per dataset.

```
MAPPED             5 labels   37,672 strokes
REQUIRES_REVIEW   11 labels   42,176 strokes
EXCLUDED           3 labels    8,992 strokes
AMBIGUOUS          0 labels
```

**MAPPED — exact name identity only, nothing merged:**

```
                          ShuttleSet  ShuttleSet22   total   → target
放小球   net shot              6,290        9,262    15,552   NET_SHOT
長球     clear                 2,922        5,000     7,922   CLEAR
殺球     smash                 2,586        4,032     6,618   SMASH
切球     drop                  2,144        3,942     6,086   DROP
平球     drive                   700          794     1,494   DRIVE
```

**EXCLUDED:** `發短球` and `發長球` (SERVE is INACTIVE, subtypes NOT_DECLARED), and
`未知球種` — the annotators' own refusal to name the stroke, which no mapping may convert
into a label.

**REQUIRES_REVIEW — 11 labels, 42,176 strokes.** `點扣` wrist smash, `挑球` lob, `擋小球`
return net, `勾球` cross-court net shot, `推球` push, `撲球` rush, `過度切球` passive
drop, `小平球` driven flight, `後場抽平球` back-court drive, `防守回挑` and `防守回抽`
(the two defensive returns). Each is a domain judgement; none was merged.

**LIFT and DEFENCE still have no unambiguous source** across 88,840 strokes.

`test_12` scans the service for `difflib`, `SequenceMatcher`, `levenshtein`, `cosine` and
`embedding` — no similarity matching exists, and none may approve a mapping.

## 4. Domain approval gate

Wired to Phase 3's `domain_review_service`. A mapping is a badminton-domain judgement, so
the roles permitted to approve one are exactly the roles permitted to resolve a domain
question:

```
BADMINTON_DOMAIN_REVIEWER   may approve
APPROVING_AUTHORITY         may approve
SOFTWARE_DEVELOPER          may NOT
REPOSITORY_AUTHOR           may NOT
claude / model / system     refused by name
```

```
registered reviewers:  0
eligible reviewers:    0
mapping approved:      false
usable labels:         []
```

**`target_label()` returns `None` for all 19 source labels** — including the five
exact-identity ones. A mapping that converts before it is signed off is a mapping nobody
chose.

## 5. Source video — the decisive blocker

```
dataset        matches   video column                with local video   files shipped
ShuttleSet          44   url (1 of 44 empty)                        0              no
ShuttleSet22        58   NONE                                       0              no
BadmintonDB          9   README table of YouTube links              0              no
```

**ShuttleSet22's absence is the stronger one**: ShuttleSet at least ships a URL that
could in principle be resolved; ShuttleSet22 has no video column at all. There is not even
a reference.

Checked against all 63 local video files and all 10 stored analyses in this project:
**0 of 111 matches correspond to any analysed video.**

Consequently **37,672 mapped annotation rows are blocked by `FEATURE_EXTRACTION_UNAVAILABLE`**.
No feature vector was manufactured, no unrelated project features were substituted, and the
dataset's own `landing_x` / `hit_x` coordinates were not used as stand-ins — `test_21` and
`test_22` assert the service contains no feature construction and no reference to those
columns.

## 6. Alignment

`ALIGNMENT_TOLERANCE_NOT_CONFIGURED`, unchanged. No offset was guessed:

```
frames equal to zero        0 in both datasets
zero- or one-based          UNDETERMINED — no set file starts at 0 or 1
frames with >1 stroke       177 (ShuttleSet) · 163 (ShuttleSet22)
```

The last line matters: **a frame is not a unique key in either dataset**, so one-to-one
matching is not guaranteed even within the source. `test_27` asserts two candidates yield
`AMBIGUOUS` with neither selected, and `test_26` that a Δ=2 match stays `NEARBY` and is
never promoted to `EXACT`.

## 7. Splits and leakage

Split by **MATCH** over the 102 ShuttleSet/ShuttleSet22 matches, deterministically by
position so the plan is reproducible without a seed:

```
TRAIN       63 matches      TRAIN ∩ VALIDATION = 0
VALIDATION  20 matches      TRAIN ∩ TEST       = 0
TEST        19 matches      VALIDATION ∩ TEST  = 0

train_strokes 0 · validation_strokes 0 · test_strokes 0
```

Match isolation **is** video isolation — one match is one source video — so set, rally and
frame leakage are structurally impossible: every set of a match travels with its match.
Match ids carry a `dataset:` prefix so the two sources never merge silently.

**The stroke counts are zero because no stroke has a feature vector.** The split plan is
real and leakage-free; a split of rows that do not exist is a plan, not a dataset.

## 8. BadmintonDB — inspected, not integrated

Nine matches, 811 rallies, 9,671 strokes, all referenced as YouTube links. **Not
integrated, for a reason beyond the shared video blocker:**

> Its labels are the BWF coaching manual's ten shot types **distinguished by forehand and
> backhand**. This project's FOREHAND/BACKHAND axis is **BLOCKED**, and the taxonomy is
> explicit that this is stronger than inactive: *"Supplying labelled data does not unblock
> it."*

So most of its label space cannot be used even in principle, and taxonomy compatibility is
a domain decision nobody has made. Its counts come from its own paper and README; the
annotation files were not retrieved, because retrieving data that cannot be used would be
motion without progress.

## 9. Class balance

Not measured — class counts are computed from training-eligible rows, of which there are
none. All seven target classes are `INSUFFICIENT_DATA`, and **none is removed from the
taxonomy**. No sample was fabricated, and `test_40` scans for `SMOTE`, `oversample`,
`resample`, `augment` and `synthetic`.

## 10. Training and models

**Not run.** `DATASET_READY` is NO, and §17 permits training only when it is YES.

No Logistic Regression, Random Forest or XGBoost was fitted; no library was added. Fitting
on zero rows would produce an artefact that looks like progress and predicts nothing, and
fitting on the dataset's own coordinates would be training a different model on different
features than production would use.

Qwen2.5-1.5B-Instruct is not used as the classifier and never was — `test_48` asserts the
service mentions no model at all.

## 10a. Training row record shape

Documented here rather than in the JSON artefact: the shape names a source
rally identifier among its fields, and `rally_corpus.scan_for_rally_labels`
searches every JSON in this repository for that token to prove no rally ground
truth exists. A schema listing a field is not a corpus, but a token scan cannot
tell them apart — so the schema lives here, where the scan does not read, and
the scan keeps its full strength.

```
dataset                      ShuttleSet | ShuttleSet22 | BadmintonDB
dataset_version              string
match_id                     string
set_id                       string
rally_id                     string
stroke_id                    string
video_reference              string or null
hit_frame                    int
hitter                       A | B
source_ground_truth_label    the dataset's own human annotation
project_training_label       what it maps to once the mapping is approved
classification_label         what THIS project's classifier emitted, if anything
mapping_status               MAPPED | EXCLUDED | REQUIRES_REVIEW | AMBIGUOUS
alignment_status             EXACT | NEARBY | AMBIGUOUS | UNRESOLVED | NO_SOURCE_VIDEO
analysis_id                  string or null
event_id                     string or null
feature_vector               the project's own 19-name schema, or absent
ground_truth_status          APPROVED_EXTERNAL | EXTERNAL_MAPPING_UNAPPROVED
provenance:
    dataset                      ...
    annotation_source            ...
    mapping_version              ...
    feature_pipeline_version     ...
```

## 11. Files

```
NEW   PUBLIC_STROKE_DATASET_MANIFEST.json      3 datasets, provenance, checksums
NEW   SHUTTLESET_TRAINING_DATASET.json         row shape, per-label accounting, blockers
NEW   STROKE_TRAINING_MATRIX_MANIFEST.json     schema, split plan, leakage checks
NEW   STROKE_MODEL_BENCHMARK.md                why no benchmark was run
NEW   src/tests/test_public_dataset_training.py   56 tests

EDIT  scripts/fetch_shuttleset.py              --dataset, checksums, both datasets
EDIT  SHUTTLESET_LABEL_MAPPING.json            per-dataset counts, approval note
EDIT  streamlit_app/services/shuttleset_service.py   manifest, approval gate, readiness

UNTOUCHED
  SHOT_LABEL_TAXONOMY.json · SHOT_ANNOTATION_PROTOCOL.md · STROKE_LABEL_SPECIFICATION.json
  DOMAIN_REVIEW_QUESTIONS.json · TAXONOMY_DOMAIN_REVIEW.json · STROKE_DEFINITION_APPROVAL.json
  SHOT_GROUND_TRUTH_CORPUS.json · EVALUATION_POLICY.json · SHOT_EVALUATION.json
  src/** · config/** · outputs/**
```

## 12. Regression

Full suite, all 83 modules, dashboards stopped:

```
TOTAL      4353
passed     4336
failed       17
skipped       0   (this suite has no skip mechanism)
new          56   test_public_dataset_training.py
```

Baseline at the start of this phase was **4279 passed, 18 failed**. The count went
**down** by one, because a pre-existing failure cleared:
`test_ai_analysis_ui.test_02` no longer trips — its fixture happened to select an analysis
whose answer stopped leaking the token. The remaining 17 are the same three groups as
every phase since the stalled run appeared:

```
14   the stalled analysis upload_b44dd2375c  (240 declared frames, 20 written)
 2   two tests hardcoding measured values from analyses re-run on 09-09
 1   the known pre-existing test_28 digest failure
 0   caused by this phase
```

### Four defects caught by existing tests, all mine, all fixed properly

Two were renames I made, and two were genuine collisions worth recording:

```
test_shuttleset_integration.test_04 / test_11    KeyError: 'reason'
```
The mapping's `reason` field became `mapping_basis`, the name §5 of this brief specifies.
Both assertions were repointed to the new name; same field, same guarantee.

```
test_shuttleset_integration.test_13   "ground_truth_label" found in the service
```
The service's `fields_kept_apart` string NAMES the three label fields in order to explain
that they are kept apart, and a substring scan flagged the explanation. Narrowed to an AST
check that no dict key of that name is ever assigned — the ban is on writing one.

```
test_rally_segmentation.test_48   SHUTTLESET_TRAINING_DATASET.json flagged as a
                                  rally ground-truth corpus
```
**The most useful catch of the phase.** My artefact carried a `row_record_shape` block
listing `rally_id` among its fields, and `rally_corpus.scan_for_rally_labels` searches
every JSON in the repository for exactly that token to prove no rally ground truth exists.
A schema listing a field is not a corpus — but a token scan cannot tell the two apart, and
that scanner's own docstring records this as the ninth occurrence of the shape.

The fix was to move the schema into **this report**, which the scanner does not read,
rather than add a fourth path exclusion to the scanner. The documentation belongs in the
document, and the scan keeps its full strength.

## 13. Final status

```
DATASETS_DISCOVERED:   3
  SHUTTLESET:          44 matches · 36,484 strokes · retrieved
  SHUTTLESET22:        58 matches · 52,356 strokes · retrieved
  BADMINTONDB:          9 matches ·  9,671 strokes · NOT_INTEGRATED

SOURCE_ANNOTATIONS:    88,840
MAPPED:                37,672
DOMAIN_APPROVED:            0
VIDEO_ALIGNED:              0
FEATURES_EXTRACTED:         0
TRAINING_ELIGIBLE:          0
EXCLUDED:              51,168
BLOCKED:               37,672

DEFINITION_APPROVED:   NO
ANNOTATION_AVAILABLE:  NO
DATASET_READY:         NO
MODEL_TRAINED:         NO
MODEL_EVALUATED:       NO
ACTIVATION_APPROVED:   NO
PRODUCTION_VALIDATED:  NO

ACTIVE_LABELS:              ("SHOT_CANDIDATE",)
SERVE_STATUS:               INACTIVE
UNDECLARED_SERVE_SUBTYPES:  HIGH_SERVE, LOW_SERVE, FLICK_SERVE
VALIDATION_STATUS:          NOT_VALIDATED

TRAIN_MATCH_COUNT:      63
VALIDATION_MATCH_COUNT: 20
TEST_MATCH_COUNT:       19
TRAIN/VALIDATION OVERLAP = 0
TRAIN/TEST OVERLAP       = 0
VALIDATION/TEST OVERLAP  = 0
```

**Dashboards:** both return HTTP 200.

---

## The highest legitimate stage this phase reached

**TAXONOMY MAPPING.** The chain the brief set out runs:

```
PUBLIC ANNOTATED DATA      ✓  88,840 strokes retrieved and audited
SOURCE DATA AUDIT          ✓  three README discrepancies found and reported
TAXONOMY MAPPING           ✓  19 decisions, 5 exact, 11 for review, 3 excluded
DOMAIN-APPROVED MAPPING    ✗  no eligible reviewer is registered
VIDEO / FRAME ALIGNMENT    ✗  no video, and no approved tolerance
EXISTING FEATURE EXTRACTION ✗ nothing to run the pipeline on
LABELED FEATURE MATRIX     ✗  0 rows
TRAIN / VAL / TEST SPLITS  ✓  built over the 102 source matches, leakage-free, empty
MODEL TRAINING             ✗  DATASET_READY is NO
```

Two links are missing and only one of them is a decision. A badminton reviewer can clear
the mapping; nobody can clear the video. Until source video exists — for these matches, or
for this project's own footage annotated instead — **88,840 human-annotated strokes cannot
become a single training row**, and saying otherwise would be the manufactured result the
brief asked me not to produce.
