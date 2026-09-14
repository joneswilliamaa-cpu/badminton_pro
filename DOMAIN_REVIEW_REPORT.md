# Domain Review & Taxonomy Approval — Report

```
DEFINITION_APPROVED:    NO
ANNOTATION_AVAILABLE:   NO
DATASET_READY:          NO
MODEL_TRAINED:          NO
MODEL_EVALUATED:        NO
ACTIVATION_APPROVED:    NO
PRODUCTION_VALIDATED:   NO

ACTIVE_LABELS:              ("SHOT_CANDIDATE",)
SERVE_STATUS:               INACTIVE
UNDECLARED_SERVE_SUBTYPES:  HIGH_SERVE, LOW_SERVE, FLICK_SERVE
VALIDATION_STATUS:          NOT_VALIDATED
```

**No definition was approved, because no domain reviewer is registered. Twenty-one exact
blockers, each traceable to a file.**

---

## 1. Current taxonomy state — unchanged

```
ACTIVE_LABELS                              ("SHOT_CANDIDATE",)
SMASH CLEAR DROP DRIVE LIFT NET_SHOT DEFENCE   INACTIVE
SERVE                                      INACTIVE
HIGH_SERVE LOW_SERVE FLICK_SERVE           NOT_DECLARED
FOREHAND / BACKHAND axis                   BLOCKED
```

Nothing was added, removed, renamed or aliased. `test_40`–`test_42` assert each.

## 2. Repository definition provenance

Two hand-authored wordings exist per label and **both are provenance, not approval**:

```
SHOT_LABEL_TAXONOMY.json        labels.<NAME>.definition
SHOT_ANNOTATION_PROTOCOL.md §2  a definition plus a distinguishing test
```

`STROKE_DEFINITION_APPROVAL.json` holds them in structurally separate fields:

```json
{
  "label": "SMASH",
  "repository_definition": "Struck steeply downward with power from above.",
  "repository_definition_source": {"file": "SHOT_ANNOTATION_PROTOCOL.md",
                                   "section": "§2 Label definitions"},
  "approved_definition": null,
  "approval_status": "PENDING",
  "approving_reviewer": null
}
```

A reviewer **may** adopt that wording verbatim — `ADOPT_REPOSITORY_WORDING` — and doing so
produces an approval record with a name, a timestamp and a rationale on it. **Nothing
copies the string automatically** (`test_21`, `test_23`), and `test_22` asserts every
recorded string still matches its source file byte for byte.

## 3. The twelve domain questions

All twelve loaded from `STROKE_LABEL_SPECIFICATION.json`. There is no second list of
questions in the service, and `test_01` asserts no question text is written into it.

```
ID   Question                                                Affects              Status
Q1   What exactly qualifies as DEFENCE?                      DEFENCE              OPEN
Q2   Is DEFENCE a stroke type or a tactical classification?  DEFENCE LIFT DRIVE   OPEN
Q3   Does LIFT correspond to a specific observable form?     LIFT                 OPEN
Q4   Should WRIST SMASH be included in SMASH?                SMASH                OPEN
Q5   Should PASSIVE DROP be included in DROP?                DROP                 OPEN
Q6   Should CROSS-COURT NET SHOT be in NET_SHOT?             NET_SHOT             OPEN
Q7   How should PUSH be treated?                             DRIVE NET_SHOT       OPEN
Q8   How should RUSH be treated?                             NET_SHOT SMASH       OPEN
Q9   How should LOB be treated?                              LIFT                 OPEN
Q10  How should defensive return variants be treated?        DEFENCE LIFT DRIVE   OPEN
Q11  Are the protocol §2 definitions adopted/amended?        all seven            OPEN
Q12  Is a measurable definition required before annotation?  all seven            OPEN
```

Four statuses are available: `OPEN`, `APPROVED`, `REJECTED`, `NEEDS_REVISION`. Only
`APPROVED` and `REJECTED` resolve a question — **`NEEDS_REVISION` is an outcome that does
not clear the gate**: somebody looked and asked for more, which is not a ruling.

## 4. The DEFENCE boundary

`Q1`, `Q2` and `Q10` are all DEFENCE questions and **all three must resolve**. The ruling
must name one of the two resolutions the protocol already declared acceptable:

```
DROP_DEFENCE_ANNOTATE_TRAJECTORY_ONLY
DEFENCE_AS_INDEPENDENT_SECOND_AXIS
```

A free-text ruling does **not** resolve it (`test_27`) — that would let the boundary look
settled while reviewers still split, which is the specification defect the protocol named:

> `SMASH` describes a trajectory; `DEFENCE` describes a posture and a tactical situation…
> leaving it as a sibling and letting reviewers decide case by case manufactures
> disagreement that looks like reviewer noise but is actually a specification defect.
> — `SHOT_ANNOTATION_PROTOCOL.md` §3

**The ruling cannot be inferred from anything.** `test_28` walks the service's AST and
fails on any import of a feature or model layer and on any `predict`, `classify`,
`target_label` or `similarity` call. There is no path from a feature name, a model
prediction, a ShuttleSet mapping or this process's reasoning to a DEFENCE definition.

## 5. Reviewer provenance

Five roles, kept apart because two of them are routinely confused:

```
REPOSITORY_AUTHOR           wrote the prose now held as provenance     may not decide
SOFTWARE_DEVELOPER          built the pipeline                         may not decide
ANNOTATION_REVIEWER         labels events under an approved protocol   may not decide
BADMINTON_DOMAIN_REVIEWER   can say what a stroke is                   MAY DECIDE
APPROVING_AUTHORITY         may sign a taxonomy off                    MAY DECIDE
```

**A software developer is not a domain authority by having written the code**, and the
person who authored the glosses is not thereby qualified to approve them (`test_07`,
`test_08`, `test_24`).

`qualification_basis` is mandatory free text supplied by the caller. **Nothing infers it**
— a reviewer is a badminton authority because somebody stated the basis, not because a
role string was passed (`test_09`).

**This process cannot register itself.** `register_reviewer` imports
`threshold_authority.FORBIDDEN_AUTHORITIES` — "claude", "assistant", "model", "system",
"qwen" among them — and refuses them (`test_10`). The module cannot supply the authority
whose absence it reports.

```
Registered reviewers:                 0
Reviewers permitted to decide:        0
```

## 6. Decision history

Append-only. A revision **adds** an entry that names the digest it supersedes and leaves
the original in place (`test_16`); `test_17` walks the AST of every store-touching
function and fails on `remove`, `pop`, `clear`, `insert` or `del`.

Every decision requires a rationale — an unexplained ruling cannot be reviewed, disagreed
with, or revised on any basis (`test_13`) — and `OPEN` is refused as a decision, because
it is the absence of one (`test_14`).

## 7. The approval gate — 21 exact blockers

```
Q1 remains OPEN                                    Q7 remains OPEN
Q2 remains OPEN                                    Q8 remains OPEN
Q3 remains OPEN                                    Q9 remains OPEN
Q4 remains OPEN                                    Q10 remains OPEN
Q5 remains OPEN                                    Q11 remains OPEN
Q6 remains OPEN                                    Q12 remains OPEN

SMASH definition has no approved domain decision
CLEAR definition has no approved domain decision
DROP definition has no approved domain decision
DRIVE definition has no approved domain decision
LIFT definition has no approved domain decision
NET_SHOT definition has no approved domain decision
DEFENCE definition has no approved domain decision

DEFENCE boundary remains unresolved
no reviewer with role BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY is registered
```

Nine conditions, reported separately. Four already hold:

```
all_questions_resolved              false
all_definitions_approved            false
defence_resolved                    false
reviewers_registered                false
approvals_carry_provenance          TRUE
annotation_semantics_finalised      TRUE
ambiguous_unobservable_separate     TRUE
protocol_versioned                  TRUE   (shot_annotation/1)
internally_consistent               TRUE
```

**The gate is falsifiable.** `test_35` drives the whole positive path — register a domain
reviewer, resolve all twelve questions including a named DEFENCE ruling, approve all seven
definitions — and asserts the blocker list becomes empty. A gate that could never pass
would make today's NO meaningless.

## 8. AMBIGUOUS versus UNOBSERVABLE

Preserved as two states, never merged, with different remedies:

```
AMBIGUOUS      evidence supports more than one class   remedy: a domain ruling
UNOBSERVABLE   the evidence is insufficient            remedy: better footage
```

`test_38` asserts no model confidence, score or probability is ever read by this module —
whether an event is one or the other is a reviewer's judgement about the evidence.

## 9. ShuttleSet — unchanged

```
5 MAPPED · 3 EXCLUDED · 11 REQUIRES_REVIEW · document unapproved
target_label() returns None for all 19 source labels
```

No ShuttleSet label supplies a project definition (`test_47`), and no nearest-label or
similarity matching exists anywhere in this phase.

## 10. Training and activation — both still blocked

```
MODEL_TRAINED         NO    no annotations exist to train on
MODEL_EVALUATED       NO    no model
ACTIVATION_APPROVED   NO    the activation policy's own seven requirements are unmet
PRODUCTION_VALIDATED  NO    no project-domain labelled test set
```

**Taxonomy approval and model activation are separate gates.** `test_39` proves it the
hard way: it drives the definition gate to fully passed and then asserts that every other
state is still false and `activation_report()["activated"]` is still empty. Approving what
a label *means* grants nothing to a classifier that may *emit* it.

## 11. One real defect, found by its own incoherence

`questions()` originally read each question's status from the stored file only, so a
decision held in the in-memory history never reached the gate. The blocker then printed:

```
Q1 remains APPROVED
```

— a sentence that cannot be true. `questions()` is now history-aware and the positive-path
tests (`test_15`, `test_35`, `test_39`) exercise it.

A second defect was found the same way: `record_decision`, `approve_definition` and
`register_reviewer` each copied the caller's store with `list(...)` before appending, so an
append-only history appended to nothing. Both are fixed and both are now covered.

## 12. Files

```
NEW   DOMAIN_REVIEW_QUESTIONS.json                        12 questions as review records
NEW   TAXONOMY_DOMAIN_REVIEW.json                         reviewers, history, blockers
NEW   STROKE_DEFINITION_APPROVAL.json                     provenance vs approval, per label
NEW   ANNOTATION_PROTOCOL_APPROVAL.md                     PENDING, with the reason
NEW   streamlit_app/services/domain_review_service.py     the gate
NEW   src/tests/test_domain_review_approval.py            56 tests

EDIT  streamlit_app/dashboard/views/shots.py              one review panel

UNTOUCHED
  SHOT_LABEL_TAXONOMY.json · SHOT_ANNOTATION_PROTOCOL.md · STROKE_LABEL_SPECIFICATION.json
  SHOT_GROUND_TRUTH_CORPUS.json · EVALUATION_POLICY.json · SHUTTLESET_LABEL_MAPPING.json
  SHOT_EVALUATION.json · src/** · config/** · outputs/**
```

The dashboard panel shows each question, its provenance, its status, and
**DOMAIN DECISION REQUIRED** where unresolved. **No classifier output appears in it**
(`test_54`) — a model prediction is not evidence about what a stroke *is*, and placing one
beside an open definitional question would invite a reviewer to read it as a suggestion.

## 13. Regression

Full suite, all 82 modules, dashboards stopped:

```
TOTAL      4297
passed     4279
failed       18
skipped       0   (this suite has no skip mechanism; a test either runs or fails)
new          56   test_domain_review_approval.py
```

Baseline at the start of this phase was **4223 passed, 18 failed**. The count and the
composition are unchanged:

```
15   the stalled analysis upload_b44dd2375c   (240 declared frames, 20 written)
 2   two tests hardcoding measured values from analyses re-run on 09-09
 1   the known pre-existing test_28 digest failure
 0   caused by this phase
```

All three groups are pre-existing and were verified in the previous two phases by moving
the stalled analysis aside and re-running (9 of 11 affected modules go green; the other
two fail for the separate hardcoded-value reason). Nothing about them was modified.

### Two existing scans narrowed — neither weakened

Both were mine, both were the same defect, and both got **more** precise:

```
test_stroke_annotation_spec.test_49   uppercased the view before searching for a stroke
test_shot_evidence_audit.test_44      label literal, so the lowercase dict key
                                      gate["defence"] read as a DEFENCE label
```

A stroke label is UPPERCASE wherever it is written in this repository, so dropping the
`.upper()` still catches every real label literal — verified by probing the narrowed scan
with an injected `X = "SMASH"`, which it still rejects — and stops matching lowercase
identifiers. Uppercasing destroyed the exact signal the scan relied on.

The view itself was also fixed rather than excused: it had written "the DEFENCE boundary
is unresolved" into a string of its own. That sentence now comes from
`defence_ruling()["headline"]`, so the view names no label and the two surfaces cannot
drift.

## 14. Final status

```
DEFINITION_APPROVED:    NO
ANNOTATION_AVAILABLE:   NO
DATASET_READY:          NO
MODEL_TRAINED:          NO
MODEL_EVALUATED:        NO
ACTIVATION_APPROVED:    NO
PRODUCTION_VALIDATED:   NO

ACTIVE_LABELS:              ("SHOT_CANDIDATE",)
SERVE_STATUS:               INACTIVE
UNDECLARED_SERVE_SUBTYPES:  HIGH_SERVE, LOW_SERVE, FLICK_SERVE
VALIDATION_STATUS:          NOT_VALIDATED
```

**Dashboards:** both return HTTP 200 — audit surface on 8501, coach dashboard on 8502.

---

## What remains unresolved before humans can produce trustworthy ground truth

The question this phase was built to answer, in the order the blockers must clear:

1. **Register a badminton domain reviewer** with a stated qualification basis. Nothing
   else can proceed, and this process cannot do it — the identity list forbids it by name.
2. **Rule on the DEFENCE boundary**, naming one of the protocol's two resolutions. All
   three of Q1, Q2 and Q10 must resolve. This one decision changes what LIFT and DRIVE
   mean as well.
3. **Resolve the other nine questions**, each with a rationale.
4. **Approve seven definitions** — adopting the repository wording verbatim is permitted
   and is itself a recorded decision.

Then, and only then, DEFINITION_APPROVED becomes YES — and every other state stays NO,
because taxonomy approval is not annotation, not a dataset, not a model, and not
activation.

---

# Phase 9 — governance status against the review lifecycle

```
DEFINITIONS_TOTAL           7      DEFINITIONS_APPROVED        0
DOMAIN_QUESTIONS_TOTAL     12      DOMAIN_QUESTIONS_RESOLVED   0
DEFENCE BOUNDARY        Q1 · Q2 · Q10, all OPEN
REVIEWERS_REGISTERED        0      AUTHORIZED_DOMAIN_REVIEWERS 0
DEFINITION_APPROVED        NO
```

**Nothing in this phase resolved a domain question or approved a definition, and nothing
should have.** Every resolution requires a named reviewer holding
`BADMINTON_DOMAIN_REVIEWER` or `APPROVING_AUTHORITY`, and the register is empty. Answering
a question from general model knowledge is exactly the substitution this file exists to
prevent: it would turn a plausible sentence into project authority.

## What Phase 9 added to governance

**Append-only revisions.** A correction to an earlier decision is a NEW revision carrying
`previous_decision`, `new_decision`, the reviewer, the timestamp and the reason. The
earlier decision stays in the history. A reversal that overwrote the original would leave
the record showing only the final answer, and an audit needs to see that somebody changed
their mind and why.

Verified by running it: two revisions, the second carrying the first intact and naming it
in `supersedes`. `test_O3` refuses a revision by a software developer.

**The DEFENCE relationship is untouched.** Q1, Q2 and Q10 remain the declared boundary
questions and remain OPEN. No free-text ruling was written for DEFENCE, and the approval
modes stay as the two the governance service already declares.

**Provenance is still separate from approval.** The seven labels keep
`repository_definition` and `repository_gloss` with their source file and section, and
`approved_definition` stays null. Repository prose is evidence of what the project has
written down; it is not a decision, and no path copies one into the other.

## The gates this leaves shut

```
DEFINITION_APPROVED           NO   0 of 7 definitions approved
DOMAIN_QUESTIONS_RESOLVED     NO   12 open, including the three DEFENCE questions
GROUND_TRUTH_APPROVED         NO   depends on both of the above
TRAINING_CANDIDATES            0   depends on ground-truth approval
```

## What a registered reviewer would unblock, in order

1. **Register**, with a stated qualification basis. Nothing infers it.
2. **Resolve the twelve questions**, Q1/Q2/Q10 together since they bound one class.
3. **Approve the seven definitions**, each as its own decision with a rationale — either
   by adopting the repository wording explicitly or by writing a new one.
4. **A second reviewer**, without whom agreement is NOT_MEASURABLE and stays that way.
5. **An inter-rater policy and a conflict-resolution policy**, before the first
   disagreement rather than after it.

Only step 1 is available today, and it is not a code change.
