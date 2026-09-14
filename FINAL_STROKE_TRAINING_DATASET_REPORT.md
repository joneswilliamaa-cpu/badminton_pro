# Final Stroke Training Dataset — Report

```
SOURCE_ANNOTATIONS:        88,840        MAPPED:                    37,672
DOMAIN_APPROVED:                0        VIDEO_EXACT:                   39
FRAME_EXACT:                    0        CONTACT_EVENT_EXACT:           48
FEATURES_EXTRACTED:            18        FEATURES_VALID:                18
DUPLICATES:                 6,901        EXCLUDED:                   8,992
TRAINING_ELIGIBLE:              0        BLOCKED:                   88,840
TRAIN_ROWS: 0              VALIDATION_ROWS: 0              TEST_ROWS: 0
DATASET_READY:  NO         MATRIX_ROWS: 0
```

**Zero rows are training-eligible, and the reason is not one shortfall but two.**

```
88,840 public annotations   HAVE a human stroke label
                            terminally VIDEO_UNAVAILABLE — no project video exists, so
                            no project feature vector can ever be extracted for them

    14 project events       HAVE a schema-compatible project feature vector
                            terminally NO_INDEPENDENT_STROKE_LABEL — nobody has watched
                            the footage
```

Both halves of a training row are already in this repository, on different objects, and
nothing joins them. That is the whole finding, and it is why `TRAINING_ELIGIBLE = 0` is a
measurement rather than a failure to build the machinery.

---

## 1. The twelve gates, and how many things clear each

Counted across BOTH candidate sources, with each source's share, because one column of
zeroes would have hidden whichever half exists.

```
gate                                     public          project
                                    (of 88,840)       (of 48)
DOMAIN_MAPPING_APPROVED                       0    not applicable
SOURCE_ANNOTATION_VALID                  88,840    not applicable
VIDEO_IDENTITY_EXACT                          0                39
FRAME_ALIGNMENT_EXACT                         0    not applicable
CONTACT_EVENT_EXACT                           0                48
FEATURE_EXTRACTION_SUCCEEDED                  0                18
FEATURE_SCHEMA_COMPATIBLE                     0                18
FEATURE_COMPLETENESS_POLICY_SATISFIED         0                 0
PROVENANCE_COMPLETE                      88,840                39
NOT_DUPLICATE                            88,840                48
SPLIT_ISOLATION_HELD                     88,840                48
LABEL_IS_APPROVED_TARGET                      0                 0
```

A gate reports **SATISFIED / FAILED / NOT_CHECKED / NOT_APPLICABLE**, and the last two are
not each other. A feature extraction never attempted because there was no video is a
different fact from one that ran and produced nothing. A source-label mapping is not
merely unchecked for a project event — it does not apply to one, and treating that as a
blocker printed an approval blocker on all 48 events while hiding the label shortfall that
actually stops them (`test_53`, `test_46`).

## 2. Primary blocker and terminal blocker

```
                     primary                                  terminal
88,840   DOMAIN_MAPPING_NOT_APPROVED               VIDEO_UNAVAILABLE
    25   FEATURE_EXTRACTION_UNAVAILABLE            FEATURE_EXTRACTION_UNAVAILABLE
    14   FEATURE_COMPLETENESS_POLICY_NOT_APPROVED  NO_INDEPENDENT_STROKE_LABEL
     9   VIDEO_IDENTITY_UNRESOLVED                 VIDEO_IDENTITY_UNRESOLVED
```

The primary blocker is the first unsatisfied gate in the brief's order — and that gate is
an approval. **Printed alone it says a signature releases 88,840 rows, which is false**:
after the approval every one of them is still `VIDEO_UNAVAILABLE`. So a terminal blocker
is reported beside it: the first blocker no decision can clear.

The classification is per **blocker**, not per gate, and that distinction cost a
correction. `LABEL_IS_APPROVED_TARGET` fails two different ways — a row whose source label
has no approved target class waits on an approval, and a row with no label at all waits on
annotation work. Treating the whole gate as decision-clearable made 14 project events read
as one signature from trainable when what they need is a reviewer (`test_29`).

## 3. Five ways to fail, not 1,852

```
candidates  strokes  unsatisfied gates                                    primary
     1,804   88,840  8 of 12                            DOMAIN_MAPPING_NOT_APPROVED
        25       25  4 of 12                         FEATURE_EXTRACTION_UNAVAILABLE
        14       14  2 of 12               FEATURE_COMPLETENESS_POLICY_NOT_APPROVED
         5        5  6 of 12                              VIDEO_IDENTITY_UNRESOLVED
         4        4  4 of 12                              VIDEO_IDENTITY_UNRESOLVED
```

Every candidate carries its own primary and terminal blocker; identical full gate records
are stored once as a **gate signature**. 1,804 copies of the same twelve outcomes would
have been four megabytes saying one thing, and would have buried the fact worth knowing:
**14 candidates fail only two gates.** Those are the closest thing this repository has to a
training row.

## 4. Candidate granularity, and how it is checked

A public candidate is one **(dataset, match, source label) cell** — 1,804 of them. That is
where the evidence actually differs: video, alignment and event state are per match, and
mapping state is per source label, so every stroke in a cell has identical gates.

The cell counts are reconciled against **two independent sources**, because either alone
could agree with a miscount:

```
against the mapping's per-label totals      19 labels x 2 datasets   0 discrepancies
against the manifest's per-match totals     102 matches             0 discrepancies
total                                       88,840                 exact
```

Read from the CSVs, not from the README and not from an earlier report. The phase before
this one lost seven files to an unencoded path, and recounting was the only thing that
caught it.

## 5. The feature schema is 19 wide — and 74 is not a schema size

```
feature_schema_version           stroke_feature_schema/1
production_feature_layer         shot_features/1
feature_count                    19        read as len(FEATURE_SCHEMA) at call time
features_measured, observed      0 x30 · 50 x2 · 51 · 52 x3 · 56 · 59 x5 · 65 x3 · 72 · 74 x2
```

An earlier audit reported "74 features" on a complete event. **74 is
`shot_classification.diagnostics.features_measured` — a per-event count of quantities the
raw feature layer managed to measure — and it takes nine distinct values across the
48-event corpus.** Sizing a matrix by its maximum would build a 74-wide row for a 19-wide
schema. `test_20` asserts the count against the live schema and asserts that neither 74 nor
65 appears as a constant anywhere in the service.

Two further things the schema decides, both of which were wrong in a first draft:

- **A short vector is compatible, not mismatched.** `feature_vector` omits any feature it
  did not measure rather than filling it with 0, so a partial event yields 9–18 names.
  Calling that `FEATURE_SCHEMA_MISMATCH` sent a reader to look for a naming bug that was
  not there; how many names are enough is the completeness question (`test_22`).
- **An empty vector is not compatible either.** An empty dict passes a subset check
  trivially, which put the 30 events with no measured feature in the same column as the 18
  that have one — and the column read 48 (`test_21`).

## 6. Feature completeness: undeclared, not merely unset

```
policy                      badminton_full_stack_v1 / evaluation_policy/1
approved                    false
completeness threshold      null
threshold DECLARED in the policy at all      NO
declared completeness fields                 []
```

The evaluation policy does not carry a null completeness threshold waiting to be filled
in — **it carries no completeness field at all**. "Nobody has chosen a value" and "nobody
has declared the knob" are different states of the world, and only the second explains why
there is nothing to approve. No value is chosen here; `test_24` walks the AST of
`completeness_policy` and fails on any float constant, so 0.9, 0.95 and 1.0 are all
unreachable.

## 7. Ground-truth separation

```
source_ground_truth_label    the external annotation, in its own spelling
project_training_label        the target class a DOMAIN-APPROVED mapping assigns
classification_label          what this project's classifier emitted. Never a label.
```

`classification_label` is `None` on every candidate and every audit entry (`test_26`).
`test_25` walks every dict literal in the service and fails if a value assigned to either
of the first two fields mentions a classification, a prediction or a score — the ban is on
the assignment, not on the word, so the module can name the rule it enforces.

`MAPPED` is not `DOMAIN_APPROVED`. Five source labels are mapped; `target_label()` returns
`None` for all five, because the mapping document is unapproved and no reviewer with an
eligible role is registered (`test_03`).

## 8. Source labels are preserved exactly

```
19 source labels · 2 datasets · 88,840 strokes
過度切球  present    (the spelling in the DATA)
過渡切球  absent     (the spelling in the README)
未知球種  2,485      EXCLUDED — the annotators' own refusal to name the stroke
```

The unknown label is found by **exact equality** on the gloss the mapping records, not by a
prefix match: a changed gloss then yields `None` rather than a silently wrong number, and
`test_31` pins the 2,485.

## 9. The split

```
split_unit        MATCH                (a token, compared exactly)
split_method      ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS
random_seed       null                 randomness_used: false
groups            104 = 94 public + 10 project
TRAIN 63          VALIDATION 21        TEST 20
row counts        0 / 0 / 0
overlaps          group 0 · match 0 · match-name 0 · source-video 0 · set 0
```

`split_unit` is the token `MATCH`; the content-keying qualification lives in
`split_unit_note`. Prose in a token field cost a regression last phase, and `test_41`
asserts the field is a single word.

**No RNG is consulted, so `random_seed` is null and `randomness_used` is false.** Recording
a seed for an algorithm that never draws from one would be false provenance. `test_44`
asserts the split is byte-identical across two calls and that the service imports no
random module.

**The split places project analyses as groups too.** It did not at first, and the isolation
gate was then unverifiable for every project event — which surfaced as `LEAKAGE_DETECTED`
on 14 of them. An unplaced group is `SPLIT_ISOLATION_NOT_VERIFIED`; claiming a leak nobody
found is the same class of error as a false zero (`test_46`).

## 10. Class distribution — no rebalancing of any kind

```
target class   mapped source labels   candidate strokes   eligible   state
NET_SHOT       放小球                            15,552          0   NOT_AN_APPROVED_TARGET
CLEAR          長球                               7,922          0   NOT_AN_APPROVED_TARGET
SMASH          殺球                               6,618          0   NOT_AN_APPROVED_TARGET
DROP           切球                               6,086          0   NOT_AN_APPROVED_TARGET
DRIVE          平球                               1,494          0   NOT_AN_APPROVED_TARGET
LIFT           —                                      0          0   no mapped source
DEFENCE        —                                      0          0   no mapped source
```

`rebalancing`, `oversampling`, `undersampling` and `synthesis` are all `NONE`, and no class
was dropped for being small (`test_47`, `test_49` — the per-class table covers every label
the taxonomy declares).

**A class with candidates and no eligible rows is blocked; a class with no candidates is
unmapped.** Both read 0 in the `eligible` column, and collapsing them would make LIFT
indistinguishable from SMASH. The percentage column is `None`, not `0.0`: a percentage of
zero eligible rows is undefined, and 0.0 would read as "measured, and it is nothing".

`AMBIGUOUS` and `UNOBSERVABLE` are 0 — **measured zeroes over an empty corpus**, since no
reviewer has marked anything either way, and stated as such rather than left to look like
unchecked ones.

## 11. Duplicates: recorded, excluded, never deleted

```
duplicate source strokes            6,901
duplicate matches                       8   (16 match records, 8 in each dataset)
primary identity      dataset + match_id + set_id + rally_id + stroke_id
cross-dataset identity  match folder name plus identical per-stroke content
duplicate events                        0   over video_digest + event_id
duplicate feature vectors               0   no two eligible rows exist to compare
```

Both copies of a duplicated match share one `partition_key`, so they cannot straddle a
partition even before de-duplication. A duplicate keeps `duplicate_of`,
`duplicate_reason` and `duplicate_status` and stays in the audit corpus — a deleted
duplicate leaves the count unexplained (`test_40`).

## 12. Training matrix versus audit corpus

```
FINAL_STROKE_TRAINING_DATASET.json    eligible rows only          0 rows
STROKE_DATASET_BLOCKERS.json          every candidate + its gates  1,852 entries
```

No blocked row is admitted to the matrix with a null or zero-filled vector. A zero-filled
row is a training example asserting the shuttle did not move, and a model fitted on it
would learn from a measurement nobody took (`test_17`, `test_33`, `test_34`).

**The 23 matrix fields are declared here and in
`stroke_training_set_service.MATRIX_FIELDS`, and deliberately NOT in the JSON artefact:**

```
    sample_id
    candidate_source
    dataset
    dataset_version
    match_id
    set_id
    rally_id
    stroke_id
    source_video_reference
    video_digest
    analysis_id
    event_id
    peak_frame
    source_ground_truth_label
    project_training_label
    classification_label
    feature_schema_version
    feature_vector
    mapping_version
    alignment_version
    training_eligible
    exclusion_reason
    provenance
```

One of them is `rally_id`, and `rally_corpus.scan_for_rally_labels` searches JSON files
for exactly that quoted key — so publishing the field list made the dataset artefact read
as a rally ground-truth corpus, and `test_rally_segmentation.test_48` failed. **The fix
was to stop publishing the list, not to add the file to the scanner's exclusions**: this
artefact may one day hold real rally-identified rows, and a scan excluded from it then
would be a scan that had been quietly switched off (`test_36b`). It is the same trap the
previous phase hit with `SHUTTLESET_TRAINING_DATASET.json`, and the same remedy.

## 13. The freeze

```
dataset_manifest_version   stroke_dataset_freeze/1
taxonomy_version           shot_taxonomy/1
mapping_version            shuttleset_label_mapping/1
alignment_version          annotation_video_alignment/1
feature_schema_version     stroke_feature_schema/1   (19 features)
split_version              stroke_split/2
reproducibility_digest     8ce0503459095a9e
checksums                  split_plan 018a0b4e480b2173 · feature_schema 078b2f32372b0541
                           class_counts f3cdaa08fb3cfb59 · matrix_rows 4f53cda18c2baa0c
                           blockers 2e77aea4df317741
dataset_ready              false          training_permitted   false
model_artifacts            []
```

Two runs over unchanged inputs differ in `created_at` and nothing else (`test_56`). The
digest deliberately excludes the timestamp, or a freeze could never be compared with
itself. `consumed_by` states that the training phase must read this manifest and **refuse
to run while `dataset_ready` is false**.

## 14. Reuse, and one dead accessor repaired

Nothing here is a second copy of an existing layer. Mapping decisions come from
`shuttleset_service`, video identity from `source_video_service`, alignment from
`shuttleset_service.align`, feature vectors from `stroke_dataset_service.feature_vector`,
the taxonomy from `stroke_service`, approval from `domain_review_service`. Four tests scan
the AST for a duplicate feature extractor, taxonomy resolver, identity resolver or
alignment policy (`test_67`–`test_70`).

Three things were changed outside the new module, each because reuse required it:

- **`source_video_service.source_video_rows()` was dead and wrong.** Its docstring
  promised one row per annotated match; its body SYNTHESISED rows, numbering them
  `<dataset>:match_1` from the per-dataset total — the right count of rows and not one
  real match id. Nothing called it and no test pinned it, so nothing had broken yet; a
  caller would have joined on identifiers no dataset contains. It now returns the
  manifest's own rows.
- **`stroke_service.taxonomy_version()` was added.** The freeze manifest needs the
  taxonomy version, and reading `SHOT_LABEL_TAXONOMY.json` directly would have made this
  module a second reader of that file. `test_68` catches exactly that.
- **The `UNKNOWN:video_digest` sentinel is compared by name.** `cache_service.video_digest`
  returns that string when the analysed path carries no content hash, and it is truthy — a
  bare truth test on it reported EXACT video identity for a video whose bytes this project
  never hashed (`test_09`). Nine project events sit behind that sentinel.

## 15. What would change these numbers

1. **A source video, ingested through the normal upload path.** It unblocks the 88,840
   public annotations' terminal gate and nothing else does.
2. **An independent reviewer labelling project events.** 14 already have a
   schema-compatible feature vector; a label each and they clear eleven of twelve gates.
3. **An approved feature-completeness policy** — the twelfth, and the only one both
   sources need.
4. **A registered badminton domain reviewer**, for the mapping and the definitions.

Items 2 and 3 together would produce the first training rows in this repository, from its
own footage, without any public annotation being involved.

## 16. Regression

```
TOTAL                4462 passed   18 failed   0 skipped
new tests              77          test_final_training_dataset.py, all passing
pre-existing failures  18
new failures            0
```

Entering this phase the suite stood at **4385 passed / 18 failed**. It now stands at
**4462 / 18**, and the failure LIST is identical — not merely the count. Diffing the list
rather than the total is the lesson the previous phase paid for: `test_ai_analysis_ui`
`test_02` passes or fails depending on whether the local model server answers, so a total
can move without any code changing.

### The regression this phase caused, and how it was fixed

`test_rally_segmentation.test_48_no_rally_ground_truth_exists_in_this_repository` failed
on the first full run:

```
FINAL_STROKE_TRAINING_DATASET.json    keys ['rally_id']    21,186 bytes
```

`rally_corpus.scan_for_rally_labels` searches JSON files for quoted rally annotation keys,
and the matrix's published field list contains `"rally_id"` — so **the dataset artefact
read as a rally ground-truth corpus.** The scan was doing exactly its job.

Two fixes were available and only one is honest. Adding the file to the scanner's
`SELF_REFERENCE_PATHS` would have silenced it — and this artefact is precisely the file
that may one day carry real rally-identified training rows, so an exclusion added now
would be a scan quietly switched off later. **The field list was removed from the JSON
instead**, and lives in `MATRIX_FIELDS` and in §12 above, both pinned by tests. The scan
keeps full strength, `test_rally_segmentation` is back to 112/112, and `test_36b` now
asserts that none of this phase's four artefacts is flagged AND that none of them appears
in the scanner's exclusion list.

It is the same trap the previous phase hit with `SHUTTLESET_TRAINING_DATASET.json` and the
same remedy — the second occurrence, which is why the test now checks the exclusion list
as well as the scan result.

### Three self-reference scan failures inside the new module

Every one was fixed by narrowing the scan, never by relaxing the rule:

```
startswith  flagged a lookup on the mapping's English gloss, not a filename
            -> the RECEIVER decides: path/video/file/match_id/reference/title/digest
hashlib     flagged the freeze checksum, which §25 requires
            -> asserted that only `_digest` hashes, over json.dumps, and opens no file
CLEAR       flagged DECISION_CLEARABLE_BLOCKERS
            -> matched on word boundaries, the same shape as the obSERVEd trap
```

The gloss lookup was also changed from a prefix match to **exact equality**, so a changed
gloss now yields `None` rather than a silently wrong 2,485.

### Four wrong numbers found and corrected before publication

None of these was caught by a test; each was caught by reading the output and asking
whether the figure could be true.

```
project events reported DOMAIN_MAPPING_NOT_APPROVED x48
    a project event has no external annotation to map      -> NOT_APPLICABLE added
FEATURE_SCHEMA_COMPATIBLE read 48
    an empty vector passes a subset check trivially        -> empty is NOT_CHECKED
PROVENANCE_INCOMPLETE was terminal on 14 events
    they have no mapping version to be missing             -> per-source requirements
LEAKAGE_DETECTED on 14 events
    the split placed no project group, so nothing was
    checked, let alone found leaking                       -> split covers both, and an
                                                              unplaced group is
                                                              SPLIT_ISOLATION_NOT_VERIFIED
```

The last one is the one worth remembering: **the fix was to place project analyses in the
split**, not to soften the blocker. Softening it would have left the isolation of every
project event permanently unverified.

`features_extracted` and three sibling chain counts were also literals — written as `0`
because the public annotations have none. That erased the 18 project events that DO carry
a vector from the production extractor, which is the only half of a training row this
repository already owns. Every chain figure is now tallied from the gates (`test_52`).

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

No existing test was modified and no assertion weakened. `upload_b44dd2375c` is the
user's data and was not touched.

## 17. Changes outside the new module

Three, each because reuse required it, and each covered by a test:

```
source_video_service.source_video_rows()   returned SYNTHESISED rows; now returns the
                                            manifest's own. Dead code, zero callers.
stroke_service.taxonomy_version()          added, so the freeze manifest does not open
                                            SHOT_LABEL_TAXONOMY.json for itself
dashboard/views/shots.py                   one panel added, reading frozen artefacts
                                            only; no arithmetic (test_72)
```

## 18. Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

Both restarted after the panel was added, because a running Streamlit server keeps
imported service modules cached. `test_75` renders the section through `AppTest` and
asserts the frozen figures reach the page — HTTP 200 proves the server is up, not that
the panel works.

---

# Phase 12 — Final Dataset Freeze Attempt

```
STATUS                 BLOCKED
FIRST_FAILING_GATE     HUMAN_ANNOTATED
TRAINING_EXECUTED      NO          FIT_CALLS   0      MODEL_TRAINED   NO
TEST_READ_COUNT        0
FREEZE_DIGEST          8ce0503459095a9e   (unchanged by this attempt)
```

**The repository's current authoritative state does not permit a final freeze or any
training.** That is the question Phase 12 asked, and it is the answer — not a failure to
complete the phase.

## The ten mandatory gates

```
STATUS        GATE                           COUNT                BLOCKING
BLOCKED       HUMAN_ANNOTATED                0                    1
BLOCKED       DEFINITIONS_APPROVED           0 / 7                7
BLOCKED       DOMAIN_QUESTIONS_RESOLVED      0 / 12               12
BLOCKED       INTER_RATER_POLICY_APPROVED    INTER_RATER_POLICY   7
BLOCKED       GROUND_TRUTH_APPROVED          0                    1
PASS          FEATURE_SCHEMA_COMPATIBLE      14 / 14              0
NOT_CHECKED   FEATURE_VECTOR_IMMUTABLE       NOT_CHECKED          0
NOT_CHECKED   PROVENANCE_COMPLETE            NOT_CHECKED          0
PASS          SPLIT_ISOLATION_VERIFIED       104                  0
BLOCKED       EVALUATION_POLICY_APPROVED     NOT_APPROVED         20
```

```
PASSED      2 / 10        BLOCKED   6 / 10        NOT_CHECKED   2 / 10
```

**The two passes are real, not vacuous.** All 14 eligible events carry a
schema-compatible vector — and an EMPTY vector does not count as compatible, because an
empty set is a subset of any schema and admitting one would put an event with no
measurement into training. Split isolation holds across 104 groups with zero overlaps on
every leakage key.

## BLOCKED and NOT_CHECKED are reported apart

```
BLOCKED       an approval that does not exist       6 gates
NOT_CHECKED   a gate never reached                  2 gates
```

`FEATURE_VECTOR_IMMUTABLE` and `PROVENANCE_COMPLETE` are NOT_CHECKED: there are no
annotations, so there is no fingerprint to compare and no provenance to inspect. Nothing
is withholding an approval from them. Listing them beside the six BLOCKED gates under one
heading would lose which needs a decision and which needs data — and neither is a zero.

## The freeze digest was not moved

```
before the attempt    8ce0503459095a9e
after the attempt     8ce0503459095a9e
```

A failed attempt is not a new freeze. Rewriting the digest would erase the distinction
between a dataset that was legitimately frozen and one that was merely attempted, and a
later reader could not tell them apart.

## Each gate was watched opening, not only closing

A gate only ever seen shut is a gate nobody has watched open — the defect shape found
three times in Phases 9.5, 10 and 11. With a complete ephemeral governance fixture,
`DEFINITIONS_APPROVED` and `DOMAIN_QUESTIONS_RESOLVED` both flip to PASS, and with a
stored policy `INTER_RATER_POLICY_APPROVED` does too.

The gates that stay shut under every fixture are the ones needing something no approval
can supply: `HUMAN_ANNOTATED` needs a reviewer to watch footage, and
`EVALUATION_POLICY_APPROVED` needs twenty thresholds a named authority has not set.

## Training was not reached

```
FIT_CALLS         0    before and after the whole gate evaluation
TEST_READ_COUNT   0    the held-out partition was never read
XGBOOST           UNAVAILABLE, reported as such; no forest renamed
```

`test_read_count()` is a new process counter incremented in exactly one place. A held-out
set earns its name by being read once, and from inside the function that reads it a second
read looks identical to the first — a counter is the only way to know.

## Activation is untouched

```
MODEL_TRAINED NO · MODEL_EVALUATED NO · ACTIVATION_APPROVED NO · PRODUCTION_VALIDATED NO
ACTIVE_LABELS ('SHOT_CANDIDATE',)
```

## What would change this answer

In the order the gates fail:

1. **A registered badminton domain reviewer**, then annotations — `HUMAN_ANNOTATED`.
2. **Seven definition approvals and twelve question resolutions** — both verified to open.
3. **An approved inter-rater policy** — the path Phase 11 unsealed.
4. **Ground-truth approval**, which follows from 1–3.
5. **An approved evaluation policy**: twenty thresholds, each a decision a named authority
   has to make, and none of which this process may choose.

Items 1 and 5 are the two that no amount of software can supply.

## Regression

```
                        passed   failed
Phase 11 baseline        4717       18
Phase 12                 4743       18      (+26 passed, +0 failed)
```

The 26 are `src/tests/test_final_freeze_gate.py`, the module added this phase. The
failing set is byte-identical to the Phase 11 list — no failure appeared, and none
disappeared either, which matters just as much: a test that starts passing without anyone
fixing it is usually a test that stopped asking its question.

All eight governance and dataset modules pass whole:

```
test_final_training_dataset.py        77       test_stroke_model_training.py    71
test_project_annotation.py            54       test_domain_review_ground_truth.py 48
test_governance_readiness.py          34       test_governance_persistence.py   29
test_final_freeze_gate.py             26       test_ground_truth_audit.py       19
```

The 18 pre-existing failures are the same coach-narration and dashboard-story cases carried
since Phase 5, untouched by this phase. `test_interactive_dashboard.test_28` remains open by
prior explicit decision — it is a pipeline-layer video-digest issue, out of this phase's scope.

## Health checks

```
http://localhost:8501   200
http://localhost:8502   200
rally label scan        candidate_count = 0
```

The rally scanner was run after the artefacts were written, not before: the Phase 12 JSON
blocks are exactly the kind of artefact that has tripped it three times by publishing an
identifier vocabulary. It is clean.
