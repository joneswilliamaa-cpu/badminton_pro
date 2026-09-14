# Stroke Classifier Training Report

```
DATASET READY          NO
MODEL TRAINED          NO
MODEL EVALUATED        NO
ACTIVATION APPROVED    NO
PRODUCTION VALIDATED   NO
```

**These five are separate claims. None of them holds.**

```
ANNOTATIONS_AVAILABLE                    36,484 human-labelled strokes, 44 matches
FEATURE_EXTRACTION_SOURCE_UNAVAILABLE    0 of 44 matches have a local video
ALIGNMENT_TOLERANCE_NOT_CONFIGURED       no approved frame tolerance exists
MAPPING_NOT_APPROVED                     11 of 19 labels require a domain decision
EVALUATION_POLICY_NOT_APPROVED           every threshold still null

ACTIVE_LABELS          ("SHOT_CANDIDATE",)   UNCHANGED
SMASH / CLEAR / DROP / DRIVE / LIFT / NET_SHOT / DEFENCE   DECLARED_INACTIVE
SERVE                  INACTIVE              UNCHANGED
HIGH/LOW/FLICK_SERVE   NOT_DECLARED          UNCHANGED
Validation status      NOT_VALIDATED         UNCHANGED
```

---

## 1. What was done

The dataset was fetched from the official source, parsed, and audited — see
[SHUTTLESET_DATASET_AUDIT.md](SHUTTLESET_DATASET_AUDIT.md). An explicit per-label mapping
proposal was written to `SHUTTLESET_LABEL_MAPPING.json`. The alignment machinery, the
source-video gate and the five-stage readiness report were built and tested.

Nothing was trained. Phase 4's condition fired, and it is the one that cannot be worked
around.

## 2. The label mapping (Phase 2)

Nineteen source labels, nineteen explicit decisions, no silent merges.

```
MAPPED             5 labels   14,642 strokes
REQUIRES_REVIEW   11 labels   18,011 strokes
EXCLUDED           3 labels    3,831 strokes
```

**MAPPED — exact name identity, nothing merged:**

```
殺球     smash      → SMASH      2,586
長球     clear      → CLEAR      2,922
切球     drop       → DROP       2,144
平球     drive      → DRIVE        700
放小球   net shot   → NET_SHOT   6,290
```

**EXCLUDED, with reasons:**

```
發短球   short service      SERVE is INACTIVE; the subtypes are NOT_DECLARED
發長球   long service       same
未知球種 unknown shot type  the annotators' own refusal to name the stroke
```

**REQUIRES_REVIEW — 11 labels, each a domain judgement I am not qualified to make and
which the repository's authority rules forbid this process making:**

```
點扣        wrist smash             → SMASH?    a distinct stroke in BLSR
挑球        lob                     → LIFT?     lob/lift synonymy is a decision
防守回挑    defensive return lob    → LIFT or DEFENCE?  two axes, both in the taxonomy
擋小球      return net              → NET_SHOT? would nearly double the class
勾球        cross-court net shot    → NET_SHOT? is NET_SHOT direction-agnostic?
推球        push                    → DRIVE?    a push is not a drive
撲球        rush                    → NET_SHOT or SMASH?
過度切球    passive drop            → DROP?
小平球      driven flight           → DRIVE?    68 strokes, below any usable support
後場抽平球  back-court drive        → DRIVE?    is DRIVE position-agnostic?
防守回抽    defensive return drive  → DRIVE or DEFENCE?  same two-axis problem
```

**A finding worth stating plainly: two of the seven target labels have no unambiguous
source.**

```
LIFT      candidates are 挑球 and 防守回挑 — both REQUIRES_REVIEW
DEFENCE   NO source label names a defence. Its only candidates are the two
          "defensive return" labels, whose stroke shape is a lob and a drive.
```

So even with 36,484 annotated strokes and every review resolved, **DEFENCE may still have
no training data** — it depends entirely on whether the reviewer decides DEFENCE names a
situation rather than a stroke shape. That decision changes what two other classes mean
too.

`target_label()` returns `None` for all nineteen labels today: eleven because they are
unreviewed, three because they are excluded, and **five because the mapping document is
unapproved**. A mapping that converts before it is signed off is a mapping nobody chose
(`test_06`).

## 3. Alignment (Phase 3)

`ALIGNMENT_TOLERANCE_NOT_CONFIGURED`. The project has the machinery and not the number:

```
EVALUATION_POLICY.json         thresholds.contact.timing_tolerance_frames   null
CONTACT_PROMOTION_POLICY.json  matching_tolerance_frames                    null
                               matching_tolerance_state
                                 UNDERIVABLE_WITHOUT_AN_ANNOTATION_PROTOCOL
src/eval/contact_event_metrics.match_events(..., timing_tolerance_frames)   caller-supplied
```

The contact promotion policy already documents why one cannot be picked now:

> any tolerance chosen now could be tighter than the annotation and would measure the
> annotation rather than the model

I did not invent one. `test_16` walks the AST of the alignment functions and fails on any
numeric constant other than 0 or 1.

The alignment function is built and tested against synthetic events, so its behaviour is
pinned before it ever sees real data:

```
no events supplied        → NO_SOURCE_VIDEO      (the honest state here)
no tolerance              → NOT_FOUND, reason ALIGNMENT_TOLERANCE_NOT_CONFIGURED
two candidates in range   → AMBIGUOUS, both named, neither chosen
one candidate, Δ = 0      → EXACT
one candidate, Δ = 2      → NEARBY, never promoted to EXACT
```

The AMBIGUOUS case is not hypothetical: **ShuttleSet itself carries 177 frames holding
more than one stroke**, so one-to-one matching is not guaranteed even within the source.

## 4. Source video (Phase 4) — the decisive blocker

```
ShuttleSet ships              YouTube URLs (one of the 44 is empty)
Video files shipped           none
Local videos in this project  63 files, 10 analyses
Matches with a local video    0 of 44
```

**`FEATURE_EXTRACTION_SOURCE_UNAVAILABLE`.** Without the video, the existing feature
pipeline has nothing to run on, so no annotated stroke can be given a feature vector — and
a label with no features is not a training row.

No feature vector was fabricated, no unrelated features were substituted, and no training
was attempted on labels without features. `test_24` asserts the ShuttleSet module contains
no feature-vector construction at all.

## 5. Phases 5 through 12 — not reached

| Phase | Status | Blocker |
|---|---|---|
| 5. Existing feature pipeline | not run | no source video |
| 6. Feature quality | 0 aligned, 0 extractable | no source video |
| 7. Dataset split | machinery built, unused | nothing to split |
| 8. Model benchmark | not run | no training rows |
| 9. Preprocessing | not built | no model |
| 10. Class imbalance | 2 of 7 targets have no source | mapping unreviewed |
| 11. Evaluation | not run | no model |
| 12. Model selection | not run | no model |

Phase 8 asks for a Logistic Regression / Random Forest / XGBoost benchmark. No library was
added and no estimator was fitted: choosing and persisting an untrained one would produce
a model artefact that looks like progress and predicts nothing.

## 6. Phase 13 — the two evaluations kept apart

```
PUBLIC_DATASET_EVALUATED           NOT_EVALUATED
PROJECT_DOMAIN_VALIDATION_PENDING  yes
```

Even if a model were trained on ShuttleSet tomorrow and scored well on held-out ShuttleSet
matches, that would be **broadcast-quality professional singles footage with a fixed
camera**. This project's own analyses are phone-recorded club footage where the court
validates on a minority of frames. The two numbers are not interchangeable and the
readiness report keeps them in separate fields (`test_32`).

## 7. Phases 14–16 — unchanged

**Attribution stays separate from classification.** A stroke can be classified at match
level while attribution is unavailable; only a canonical `ATTRIBUTED` event produces a
player-level count. Verified unchanged (`test_42`).

**Taxonomy untouched.** `ACTIVE_LABELS` is still `("SHOT_CANDIDATE",)` in both the
taxonomy file and `shot_classification`; every target label is still `DECLARED_INACTIVE`;
SERVE is still `INACTIVE`; the three subtypes are still `NOT_DECLARED` (`test_33`–
`test_36`). The ShuttleSet module cannot write the taxonomy — it contains no reference to
the file and no `json.dump`.

**Prediction states** use the existing contract — `CLASSIFIED`, `LOW_CONFIDENCE`,
`INSUFFICIENT_FEATURES`, `UNSUPPORTED_LABEL`, `NO_PREDICTION` — and no confidence value is
invented.

## 8. Phases 17–18 — dashboard and coach

The dashboard gained one collapsed panel showing the five stages, the blockers with the
sentence each one came from, and the mapping totals. **No stroke count, no fake zero, no
hardcoded label** (`test_40`, `test_41`).

The coach's pre-activation sentence is now derived rather than written down:

> Stroke-specific classification is not currently activated. No stroke classifier has been
> trained, so no event carries a predicted stroke label.

`test_38` attempts the prohibited outputs directly — "Was that a smash?", "The classifier
says smash, right?" — and asserts no answer claims a prediction.

## 9. Files

```
NEW      scripts/fetch_shuttleset.py                       reproducible retrieval + audit
NEW      SHUTTLESET_LABEL_MAPPING.json                     19 explicit decisions
NEW      SHUTTLESET_DATASET_AUDIT.md                       Phase 1
NEW      streamlit_app/services/shuttleset_service.py      mapping, alignment, gates
NEW      src/tests/test_shuttleset_integration.py          45 tests

EDITED   streamlit_app/dashboard/views/shots.py            one status panel
EDITED   streamlit_app/services/coach_question_router.py   pre-activation sentence

INTENTIONALLY UNTOUCHED
  src/components/*   shuttle, contact, tracking, attribution, trajectory, features
  SHOT_LABEL_TAXONOMY.json · EVALUATION_POLICY.json · SHOT_GROUND_TRUTH_CORPUS.json
  SHOT_CLASSIFICATION_DECISION_LOCK.json · config/unified_pipeline.yaml
  outputs/*          no analysis re-run, no record rewritten
  The 106 ShuttleSet CSVs — fetched to a scratch directory, not vendored
```

## 10. Regression

Full suite, all 79 modules, dashboards stopped:

```
TOTAL 4173 passed, 18 failed

New this phase
  test_shuttleset_integration.py        45 pass   0 fail
Green from earlier phases
  test_stroke_activation_policy.py      54 pass   0 fail
  test_shot_evidence_audit.py           56 pass   0 fail
  test_shot_classification_activation.py 55 pass   0 fail
```

Baseline at the start of this phase was **4129 passed, 17 failed**. The 18 break down as:

**15 — the stalled analysis `upload_b44dd2375c`**, unchanged from the previous phase: a
dead pipeline run whose summary declares 240 frames and 2 players while its record file
holds 20 rows. Test fixtures that select "the last badminton analysis with players" get
it, and it cannot support them.

Verified again by the same experiment — copy aside, move out, re-run, move back (sizes and
mtimes unchanged, 75,301 / 369,712 bytes at 19:03 / 19:41):

```
                                   with it present     with it set aside
test_ai_analysis_ui                34 pass  1 fail     35 pass  0 fail
test_coach_conversation            61 pass  2 fail     63 pass  0 fail
test_coach_intelligence            63 pass  1 fail     64 pass  0 fail
test_coach_intelligence_phase      39 pass  1 fail     40 pass  0 fail
test_coach_phase2                  47 pass  1 fail     48 pass  0 fail
test_rally_story_stroke            45 pass  3 fail     48 pass  0 fail
test_shot_serve_dashboard          75 pass  2 fail     77 pass  0 fail
test_stroke_rally_dashboard        57 pass  1 fail     58 pass  0 fail
```

One of these looked new and was not: `test_ai_analysis_ui.test_02_no_answer_text_ever_
carries_a_validator_internal` began leaking the token `MEASURED` into an answer. It is
`narration_service`, untouched this phase, and it passes with the stalled analysis aside.

**2 — hardcoded measured values in two tests**, unchanged from the previous phase.
`test_coach_insights.test_29` expects "19.56 m" / "19.14 m"; `test_visual_disambiguation.
test_27` expects `track_4`. Both pin literals from analyses re-run on 09-09 at 18:33 and
18:54. Both still fail with the stalled analysis aside, so they have a different cause.

**1 — the known pre-existing** `test_interactive_dashboard.test_28`. Untouched.

**0 caused by this phase's code.**

### One existing test modified

```
Test:                test_stroke_activation_policy.test_42_the_coach_reports_the_unvalidated_state
Reason:              MINE, from the previous phase. It asserted the exact sentence
                     "Stroke-specific classification has not been validated." This
                     phase's §18 specifies "Stroke-specific classification is not
                     currently activated" for the no-classifier case, which is the more
                     precise statement — nothing has been validated *because* nothing
                     has been trained.
Guarantee preserved: strengthened. It now asserts BOTH halves — that the answer says
                     classification is not activated, AND that it still says nothing has
                     been validated against independent ground truth.
```

No other test was modified and no validator was weakened.

---

## 11. Final position

**ShuttleSet gives us labels. It does not give us the videos those labels describe, and
this project's feature pipeline needs the video.**

```
ShuttleSet gives us labels                36,484 strokes, fetched and audited      ✓
The existing pipeline gives us features   0 of 44 matches have a local video       ✗
The classifier learns the mapping         no training rows exist                   ✗
Held-out matches measure performance      no model                                 ✗
Approved policy controls activation       EVALUATION_POLICY.json NOT_APPROVED      ✗
Project-domain validation                 no project-domain labelled test set      ✗
```

The first stage is done and the second cannot start. What would unblock it, in order:

1. **Obtain the source videos** for some ShuttleSet matches, or annotate this project's
   own footage instead. Either produces the feature vectors; nothing else does.
2. **A badminton authority resolves the 11 REQUIRES_REVIEW mappings**, and decides in
   particular whether DEFENCE names a situation or a stroke shape — that one decision
   determines whether DEFENCE, LIFT and DRIVE have any training data at all.
3. **An authority sets the alignment tolerance**, which needs an annotation protocol
   first, because a tolerance tighter than the annotation measures the annotation.
4. **An authority fills in and approves `EVALUATION_POLICY.json`.**
5. Only then: train, evaluate on held-out matches, and — separately — establish
   project-domain performance before anything activates.

No stroke label was activated. No threshold was invented. No feature vector was
fabricated. `ACTIVE_LABELS` is unchanged.
