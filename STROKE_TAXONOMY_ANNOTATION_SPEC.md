# Stroke Taxonomy Definition & Annotation Specification

```
DEFINITION_APPROVED     NO      7 of 7 labels DEFINITION_PENDING_DOMAIN_APPROVAL
ANNOTATION_AVAILABLE    NO      0 annotated events
DATASET_READY           NO
MODEL_TRAINED           NO
MODEL_EVALUATED         NO
ACTIVATION_APPROVED     NO
PRODUCTION_VALIDATED    NO

ACTIVE_LABELS           ("SHOT_CANDIDATE",)   UNCHANGED
SERVE                   INACTIVE              UNCHANGED
HIGH/LOW/FLICK_SERVE    NOT_DECLARED          UNCHANGED
Validation status       NOT_VALIDATED         UNCHANGED
```

**No model was trained. No label was activated. No definition was invented.**

---

## 1. The current seven-class taxonomy

All seven are `DECLARED_INACTIVE` in `SHOT_LABEL_TAXONOMY.json` and remain so:

```
SMASH   CLEAR   DROP   DRIVE   LIFT   NET_SHOT   DEFENCE
```

The taxonomy also declares `SERVE` (level 3), five level-2 trajectory categories
(`DEFENSIVE`, `OFFENSIVE`, `OVERHEAD`, `UNDERHAND`, `NET_AREA`), two level-1 record
classes, and `NO_SHOT_DECISION` at level 0. The FOREHAND/BACKHAND axis is **BLOCKED**, a
stronger state than inactive: supplying labelled data does not unblock it.

## 2. Definitions supported by authoritative sources

**None.**

The repository contains **two** hand-authored wordings for each label, and neither names an
approving badminton authority:

```
SHOT_LABEL_TAXONOMY.json   labels.<NAME>.definition
                           e.g. SMASH: "A steeply downward power shot."
                           generated_by: "hand-authored, reviewed as part of the
                           SHOT_CLASSIFICATION layer"
                           measurable_definition: null on EVERY label

SHOT_ANNOTATION_PROTOCOL.md §2   a definition plus a distinguishing test per label
                           e.g. SMASH: "Struck steeply downward with power from above."
                                test: "Overhead contact, steep downward angle, visibly
                                the fastest shot in the rally."
                           The document calls these "binding" on reviewers.
                           No authority is named and no approval field exists.
```

**Both are recorded as provenance in `STROKE_LABEL_SPECIFICATION.json` under
`existing_wording`, with the file and section each came from. The approved `definition`
field stays `null` on all seven.**

That distinction is the point of this phase. "Binding on reviewers" is a procedural fact;
"approved by a badminton authority" is a different one. Copying the first into the second
would launder an unattributed gloss into an approved definition — the same failure as
inventing one, but harder to notice afterwards.

`test_04` asserts the strongest available form of "not invented": every recorded string
must appear **verbatim** in the file it claims to come from. Nothing was written from the
label name.

## 3. Definitions still pending

All seven: `DEFINITION_PENDING_DOMAIN_APPROVAL`.

Every `positive_criteria`, `negative_criteria`, `other_policy` and `unclear_policy` field
is empty. They are populated when an authority approves wording, not before.

## 4. Domain decisions required

Twelve open questions, each recorded with what raised it and which labels it affects. Ten
are the brief's; two the repository had already raised itself.

```
Q1   What exactly qualifies as DEFENCE?                          DEFENCE
Q2   Is DEFENCE a stroke type or a tactical classification?      DEFENCE, LIFT, DRIVE
Q3   Does LIFT correspond to a specific observable form?         LIFT
Q4   Should WRIST SMASH be included in SMASH?                    SMASH
Q5   Should PASSIVE DROP be included in DROP?                    DROP
Q6   Should CROSS-COURT NET SHOT be included in NET_SHOT?        NET_SHOT
Q7   How should PUSH be treated?                                 DRIVE, NET_SHOT
Q8   How should RUSH be treated?                                 NET_SHOT, SMASH
Q9   How should LOB be treated?                                  LIFT
Q10  How should defensive return variants be treated?            DEFENCE, LIFT, DRIVE
Q11  Are the protocol §2 definitions adopted, amended, replaced?  all seven
Q12  Is a measurable definition required before annotation?       all seven
```

**Q2 is not a new observation — the repository raised it first**, and its wording is
better than anything I would write, so it is cited rather than restated:

> `SMASH` describes a trajectory; `DEFENCE` describes a posture and a tactical situation.
> A lifted return of a smash is both a `LIFT` and a defensive shot, so the two axes
> overlap and a reviewer forced onto one axis will split inconsistently.
>
> **This must be resolved by an authority before annotation begins.** Two acceptable
> resolutions: drop `DEFENCE` and annotate the trajectory only; or make defence a second,
> independent axis. **Not acceptable:** leaving it as a sibling and letting reviewers
> decide case by case. *That manufactures disagreement that looks like reviewer noise but
> is actually a specification defect.*
> — `SHOT_ANNOTATION_PROTOCOL.md` §3

**A finding this phase adds:** the protocol's §4 table of mandatory rulings covers nine
ambiguous cases and **DEFENCE appears in none of them**. The most contested label is the
one with no boundary ruling. `test_07` pins that, so it fails the moment somebody writes
one.

## 5. OTHER policy

```
OTHER   "A genuine shot event that is not one of the seven target classes.
         Chosen instead of rounding to the nearest class."
```

The reviewer can identify the event; it simply is not in our taxonomy. A push, a rush, a
driven flight — ShuttleSet has eleven such labels — must be recordable without inventing a
mapping. Forcing one into `DRIVE` records a class nobody chose.

**OTHER is an annotation state, not a taxonomy label.** It is not in
`SHOT_LABEL_TAXONOMY.json`, cannot reach `ACTIVE_LABELS`, and `test_13` asserts both.

## 6. UNCLEAR policy

```
UNCLEAR  "The class cannot be reliably determined."
         Requires a reason:
            AMBIGUOUS     the event is visible and sits genuinely between two classes
            UNOBSERVABLE  it cannot be seen well enough to judge at all
```

**The brief asks for one state; the protocol already had two, and the split is better.**
`AMBIGUOUS` ("a slow smash / fast drop") and `UNOBSERVABLE` ("shuttle leaves frame before
landing") have different remedies — the first needs a definitional ruling, the second
needs better footage. Adding `UNCLEAR` as a third parallel state would have made the
vocabulary worse.

So `UNCLEAR` is the label and `unclear_reason` carries which protocol ruling applies. It
is **required**: `annotate(label="UNCLEAR")` without a reason raises.

**OTHER ≠ UNCLEAR.** OTHER is "I know what this is and it is not ours"; UNCLEAR is "I
cannot tell". A reviewer certain the shot is a push has identified it — recording that as
uncertainty would be recording uncertainty that does not exist.

## 7. NOT_A_SHOT policy

```
NOT_A_SHOT  "The event is not a shot at all."
```

The contact layer is unvalidated and its known failure is the shuttle detector firing on a
racket head. A reviewer must be able to reject the packet's premise.

**A non-candidate event cannot be given a stroke class at all.** `stroke_labels_permitted`
returns only `(NOT_A_SHOT, UNCLEAR)` for an event the classifier never labelled — asserting
a stroke from a packet that carries no shot candidate is a claim the packet cannot support
(`test_26`).

## 8. Annotation workflow

```
annotate(event_id, analysis_id, label, annotator_id, reviewer_kind, unclear_reason)
```

Every argument is required from the caller. There is **no default label, no inferred
annotator, and no path that reads the classifier's output**. An unnamed annotator raises;
an out-of-vocabulary label raises rather than being coerced to the nearest valid one.

The record carries `event_id`, `analysis_id`, `ground_truth_label`, `annotator_id`,
`reviewer_kind`, `annotation_timestamp`, `annotation_version`, plus the event context the
packet was drawn from — frame, peak frame, `player_track_id`, `attribution_state`,
`evidence_level`, `feature_completeness_ratio`, `feature_count`. **A missing measurement
stays `None`**; `test_20` asserts it never becomes `0`.

`test_16` walks the AST for any dict literal whose `ground_truth_label` value mentions a
classifier field. That is the single line that would invalidate every downstream number.

## 9. Multi-annotator workflow

```
2 reviewers, same label        AGREEMENT      agreed_label set
2 reviewers, different         DISAGREEMENT   agreed_label None
3 reviewers: SMASH SMASH DRIVE DISAGREEMENT   agreed_label None
1 reviewer                     NOT_MEASURABLE never AGREEMENT, never 1.0
MODEL_ASSISTED annotation      excluded from the independent count
```

**No majority is ever taken.** Two SMASH and one DRIVE is a disagreement, not a SMASH:
`SHOT_ANNOTATION_PROTOCOL.md` §9 requires a third independent adjudicator, and picking the
modal label here would quietly become the adjudication policy nobody approved. `test_23`
walks the AST for any `Counter`, `most_common`, `mode` or `argmax` call.

## 10. ShuttleSet mapping status

Unchanged and kept separate. **5 MAPPED, 3 EXCLUDED, 11 REQUIRES_REVIEW**, document
unapproved, `target_label()` returning `None` for all nineteen source labels.

No ShuttleSet label supplies a project definition. `test_38` asserts no source label or its
gloss appears anywhere in `STROKE_LABEL_SPECIFICATION.json`.

## 11. Current project data availability

```
canonical shot events across 10 analyses     48
events carrying a feature vector             18
events attributed to a track                  7
events with a complete feature bundle         2
independently annotated events                0
registered reviewers                          0
```

**Eighteen annotatable events against a seven-class taxonomy**, before any of the twelve
definitional questions is answered.

## 12. The annotation interface — and what it is not

A review surface was built into the Shot & Serve page: one event, its evidence, the
classifier's answer under **CURRENT CLASSIFIER**, and the human menu under **GROUND
TRUTH**, which reads `NOT_ANNOTATED`. Nothing preselects, defaults to, or suggests the
classifier's label, and `test_18` checks the code rather than the output, because a
default is invisible in a rendering.

**It is deliberately not a protocol-compliant annotation station, and it says so on
screen.** The protocol's §7 requires reviewers to work alone, to be registered with a
`person_key`, to see packets in randomised order, and never to see a model output. A panel
inside the coach dashboard satisfies none of those — the classifier's label is on the same
screen **by design**, because this surface exists to let somebody inspect the pairing.

So its buttons are inert and **nothing is written to the ground-truth corpus**
(`test_47`). Building a surface that quietly produced annotations violating the protocol
the repository already wrote would have been worse than building nothing.

## 13. Validation status

`NOT_VALIDATED`, unchanged. `SHOT_EVALUATION.json` still reads `NOT_MEASURED` with null
metrics and 0 ground-truth events.

Approving definitions would set `DEFINITION_APPROVED` and **nothing else**. The seven
states are separate and the order is not reversible.

## 14. Files

```
NEW      STROKE_LABEL_SPECIFICATION.json                        7 labels, 12 questions
NEW      streamlit_app/services/stroke_annotation_service.py    vocabulary, record, agreement
NEW      src/tests/test_stroke_annotation_spec.py               50 tests

EDITED   streamlit_app/dashboard/views/shots.py                 one review panel

INTENTIONALLY UNTOUCHED
  SHOT_LABEL_TAXONOMY.json          no label added, none activated, no definition edited
  SHOT_ANNOTATION_PROTOCOL.md       the existing protocol is cited, never rewritten
  SHOT_GROUND_TRUTH_CORPUS.json     still 0 annotations, 0 reviewers
  SHOT_EVALUATION.json · EVALUATION_POLICY.json · SHUTTLESET_LABEL_MAPPING.json
  src/components/*   src/eval/*   config/*   outputs/*
```

## 15. Tests

**50 new tests** in `src/tests/test_stroke_annotation_spec.py`, covering §17.A–W.

The three worth naming, because each guards a failure that would be invisible afterwards:

```
test_04   every recorded wording appears VERBATIM in the file it cites
          — the strongest available form of "not invented"
test_16   AST: no dict literal assigns a classifier field to ground_truth_label
          — the one line that would invalidate every downstream number
test_23   AST: no Counter / most_common / mode / argmax anywhere
          — taking a majority would quietly become the adjudication policy
```

### Three scans had to be narrowed, all the same trap

A module that refuses something must name it, and a substring scan then flags the refusal:

- `NO_AUTOMATIC_ADJUDICATION` contains "No majority is taken" — the scan now walks the AST
  for a counting-and-picking call instead.
- The annotation service imports `shuttleset_service` for a readiness roll-up, which is
  legitimate; the scan now targets `SSET.target_label` and `mapping_status`, not the
  import.
- The view's caption is written as adjacent string literals across three lines, so the
  sentence a reader sees never appears contiguously in the source. The test searches the
  parsed string constants, which Python folds at parse time.

In each case the rule stayed and the scan got more precise.

## 16. Regression

Full suite, all 81 modules, dashboards stopped:

```
TOTAL 4223 passed, 18 failed

New this phase
  test_stroke_annotation_spec.py        50 pass   0 fail
Green from earlier phases
  test_shuttleset_integration.py        45 pass   0 fail
  test_shot_evidence_audit.py           56 pass   0 fail
```

Baseline at the start of this phase was **4173 passed, 18 failed**. The count is unchanged
and the composition is unchanged:

```
15   the stalled analysis upload_b44dd2375c  (240 declared frames, 20 written)
 2   two tests hardcoding measured values from analyses re-run on 09-09
 1   the known pre-existing test_28 digest failure
 0   caused by this phase
```

### Two violations of my own, caught by existing tests

Both were in the annotation panel and both were real:

```
test_shot_evidence_audit.test_46      arithmetic in the view — `index % len(buttons)`
test_shot_serve_dashboard.test_13     `as_stroke` in the view — my function was named
                                      can_be_labelled_as_stroke, and the ban is on a
                                      module mapping a candidate into a stroke category
```

The first was fixed by moving the menu layout into the service as `menu_rows()`, where
arithmetic belongs and a test can tell layout from analytics. The second by renaming the
function to `stroke_labels_permitted` — it decides which labels a human may choose, which
is the opposite of a mapping, and the clearer name does not fight the rule. **Neither test
was weakened**, and both modules are green.

No existing test was modified this phase.

---

## Final position

**Definitions first, then annotation, then a dataset, then a model, then evaluation, then
activation.** This phase completed the preparation for the first step and did not take it:
the specification exists, and every definition in it is null pending a badminton domain
authority.

The nearest blocker is not technical. Twelve questions need a person who knows badminton,
and one of them — whether DEFENCE names a posture or a trajectory — changes the meaning of
three of the seven classes. Annotating before that is answered would produce disagreement
that looks like reviewer noise and is a specification defect, which is the repository's own
phrasing and remains the right one.
