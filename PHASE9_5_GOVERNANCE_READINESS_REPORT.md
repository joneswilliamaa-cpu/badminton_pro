# Phase 9.5 — Governance Readiness Verification

```
GOVERNANCE_READY = YES

REVIEWER_REGISTRATION_READY        YES
DEFINITION_APPROVAL_READY          YES
DOMAIN_QUESTION_RESOLUTION_READY   YES
BLIND_ANNOTATION_READY             YES
SECOND_REVIEW_READY                YES
CONFLICT_ADJUDICATION_READY        YES
GROUND_TRUTH_APPROVAL_READY        YES, except the inter-rater policy

CURRENT_REVIEWERS               0
CURRENT_APPROVED_DEFINITIONS    0
CURRENT_RESOLVED_QUESTIONS      0
CURRENT_ANNOTATIONS             0
CURRENT_TRAINING_CANDIDATES     0

FIT_CALLS                       0
```

**The governance system is ready, and the production state is still completely blocked.**

Both halves matter. A system that were ready but open would be one that had decided
something on its own; a system that were blocked but not ready would fail on the day a
reviewer arrives. This phase verified the second half by driving the entire path with
ephemeral fixtures and then asserting that nothing reached the real stores.

---

## 1. What was proved by running it

A complete in-memory governance fixture — three reviewers, twelve question decisions,
seven definition approvals, **none of it persisted** — carries the system to:

```
definition_approved            True         blockers                    0
all nine gate conditions       True
ground-truth approval          12 of 13 conditions pass
training eligibility           11 of 12 gates pass
```

The single outstanding item in each case is the same one:

```
INTER_RATER_SATISFIED                BLOCKED
INTER_RATER_REQUIREMENTS_SATISFIED   BLOCKED
```

**That is the correct result.** No agreement policy is approved, so no threshold exists to
satisfy, and none was invented to get past it. §5 requires the missing policy to block
ground truth, and it does.

Everything upstream of that one gate is demonstrably operational:

```
AUTHORIZED_REVIEWER          YES     VALID_PROTOCOL              YES
VALID_TAXONOMY               YES     DEFINITION_APPROVED         YES
DOMAIN_QUESTIONS_RESOLVED    YES     HUMAN_ANNOTATION_EXISTS     YES
SUPPORTED_LABEL_OR_STATE     YES     NO_UNRESOLVED_CONFLICT      YES
COMPLETE_PROVENANCE          YES     NO_CLASSIFIER_LEAKAGE       YES
STABLE_FEATURE_IDENTITY      YES     ADJUDICATION_WHERE_REQUIRED NOT_APPLICABLE
```

## 2. The defect this phase found

**`stroke_training_set_service.approved_target_labels` could never return a non-empty
list.** It looked for a condition key named `<LABEL>_definition_approved`, and
`get_definition_approval_status` publishes nine GENERIC conditions and no per-label ones:

```
published conditions   all_questions_resolved · all_definitions_approved ·
                       defence_resolved · reviewers_registered ·
                       approvals_carry_provenance · annotation_semantics_finalised ·
                       ambiguous_unobservable_separate · protocol_versioned ·
                       internally_consistent

looked for             SMASH_definition_approved, CLEAR_definition_approved, ...
found                  nothing, ever
```

So it returned an empty tuple unconditionally — **and would have gone on returning it
after all seven definitions were genuinely approved.** The training gate would then have
read `APPROVED_LABEL: NO` with a blocker saying "no approved target class" while seven
approved definitions sat on disk with reviewers, timestamps and rationales attached.

This is exactly the failure mode this project exists to prevent, and it was invisible
because the current answer — an empty list — is also the correct answer today. Phases 6
and 7 both quoted `approved_target_labels: []` as evidence that no definition was
approved. That was true, but for the wrong reason.

Fixed to read `domain_review_service.definition_states`, the per-label accessor.
`test_defect_approved_target_labels_is_reachable` pins both halves: empty against the live
state, and the full seven against a fixture.

```
LIVE      []                                                    (correct)
FIXTURE   CLEAR · DROP · SMASH · DRIVE · LIFT · NET_SHOT · DEFENCE
```

## 3. Single source of truth

Verified, one source each:

```
taxonomy               SHOT_LABEL_TAXONOMY.json      via stroke_service
reviewer authorization domain_review_service         registry + DOMAIN_DECISION_ROLES
domain questions       STROKE_LABEL_SPECIFICATION    via DOMAIN_REVIEW_QUESTIONS.json
definition approval    STROKE_DEFINITION_APPROVAL    via definition_states
annotation states      project_annotation_service    ANNOTATION_STATES
ground-truth approval  project_annotation_service    APPROVAL_CONDITIONS
ground-truth corpus    SHOT_GROUND_TRUTH_CORPUS.json one file
```

`test_02` walks the annotation service's AST and fails on any local re-declaration of
`REVIEWER_ROLES`, `DOMAIN_DECISION_ROLES`, `DEFENCE_RULINGS` or `QUESTION_STATUSES`, and
asserts the delegations by name. Neither service names the taxonomy file.

**One provenance detail is a join, not a duplicate.** A definition approval records the
reviewer's id and role; the qualification basis lives in the registry and joins by that
id. That is the better arrangement — two copies could diverge — and `test_D` asserts the
join resolves rather than demanding the field be duplicated.

## 4. The DEFENCE ruling: recorded is not resolved

A free-text ruling on Q1 **is accepted and recorded** by `record_decision` — the history is
append-only and auditable, and refusing to record it would lose the fact that somebody
tried. But the gate does not treat it as a resolution:

```
free-text ruling recorded       history length 1
defence_ruling.resolved         False
defence_ruling.ruling           None

one of the two named rulings    DROP_DEFENCE_ANNOTATE_TRAJECTORY_ONLY
defence_ruling.resolved         True
```

That separation is the point: "somebody wrote something" and "the boundary is settled" are
different claims, and only one of the two named rulings settles it. Q1, Q2 and Q10 stay
linked.

## 5. The blocked state, with the right vocabulary

```
NO_ELIGIBLE_DOMAIN_REVIEWER_REGISTERED   active
NO_HUMAN_ANNOTATION_EXISTS               active
STROKE_DEFINITION_NOT_APPROVED           active
INTER_RATER_POLICY_NOT_APPROVED          active
INSUFFICIENT_PROJECT_GROUND_TRUTH        active
```

The four gate values stay distinct and are all in live use:

```
INTER_RATER_REQUIREMENTS_SATISFIED   BLOCKED          an approval that does not exist
HUMAN_ANNOTATED                      NO               checked, and absent
APPROVED_LABEL                       NOT_CHECKED      never reached
CONFLICT_RESOLVED                    NOT_APPLICABLE   no conflict on this event
```

## 6. The blind packet is still blind

All 14 packets verify safe. No feature name appears in any packet; no prediction,
probability, confidence, availability mask, split membership or upstream status. Packet
ids are opaque digests carrying no stroke name, and the published queue contains no file
path, no `.mp4`, and no `Backhand_`/`Forehand_` fragment.

## 7. Feature immutability, both directions

```
fingerprint captured inside record_annotation    yes, on every record
unchanged vector                                 MATCHES
mutated vector                                   FEATURE_VECTOR_MUTATED
                                                 -> STABLE_FEATURE_IDENTITY NO
                                                 -> ground-truth approval False
                                                 -> GROUND_TRUTH_APPROVED gate NO
                                                 -> training eligibility False
```

The negative test runs the mutation through to the training gate, so the block is
demonstrated end to end rather than asserted at the first step.

## 8. Ground-truth separation and the narrow leakage test

`ground_truth_label`, `classification_label` and `prediction_probability` remain three
fields; the latter two are None on every record, and no reviewer-confidence field exists
at all. The Phase 8 `NO_CLASSIFIER_LEAKAGE` scan was **narrowed, not relaxed**, during
Phase 9: `classification_label` may be read only as an operand of an `is None`
comparison — the one shape needed to prove it is empty. The guard was itself tested
against a plain assignment and an equality comparison to confirm it rejects both.

## 9. Both protocol identifiers

```
annotation record protocol_version                   annotation_protocol/1
SHOT_GROUND_TRUTH_CORPUS.json protocol_version       annotation_protocol/1   agree
label_specification_protocol_version                 shot_annotation/1
STROKE_LABEL_SPECIFICATION.json protocol_version     shot_annotation/1       agree
```

The two are asserted to differ from each other and to match their own sources, so neither
can drift into the other's field. Permanently regression-tested.

## 10. Append-only, on every record type

```
reviewer registration    appended in place; a duplicate id is refused
definition approval      a re-approval is a NEW record; the first survives
domain question decision a revision is a NEW record; current_decisions resolves the latest
annotation               appended; earlier records are identity-stable
adjudication             an ADDITIONAL record; both originals unchanged
governance revision      carries previous_decision and supersedes
```

`test_every_record_type_is_append_only` re-approves SMASH with new wording and re-decides
Q1 with the second named ruling, then asserts the originals are still in place and the
current view resolves to the latest.

## 11. Dynamic counts

The service is correct at 0, 1 and many: an empty corpus yields no candidates, no packets
and no gate rows; a single analysis yields fewer than the full set. No corpus count
appears as a constant in either service.

## 12. Training remains impossible

```
FIT_CALLS                     0        before and after the whole fixture run
training_permitted            False
MODEL_TRAINED/EVALUATED       NO
ACTIVATION_APPROVED           NO       PRODUCTION_VALIDATED   NO
dataset freeze                unchanged, consistent, training_permitted False
```

## 13. Nothing reached the real stores

The critical rule, asserted after every fixture:

```
DRV.reviewers()                                   []
definition_approved                               False
unresolved questions                              12
resolved questions                                0
STROKE_DEFINITION_APPROVAL.json labels            0 approved, 0 with wording
SHOT_GROUND_TRUTH_CORPUS state                    EMPTY
annotations                                       0
annotation_available                              False
```

Every fixture lived in a caller-supplied list. `register_reviewer`, `record_decision` and
`approve_definition` all append to the store they are handed, which is what makes an
ephemeral run possible without a mocking layer.

## 14. Regression

```
TOTAL_PASSED     4669        TOTAL_FAILED   18        TOTAL_SKIPPED   0
NEW_TESTS_PASSED   34        NEW_TESTS_FAILED   0     NEW_REGRESSIONS  0

PRE_EXISTING_FAILURES  18
PHASE_9.5_FAILURES      0
```

Entering this phase the suite stood at **4635 passed / 18 failed**. It now stands at
**4669 / 18**, and the failure LIST is identical.

**No regression, on the first full run.** The rally-corpus scanner was run against the
artefacts before the suite, as it has been since Phase 8, and flagged nothing.

The `approved_target_labels` fix was checked against the five modules that read it —
`test_final_training_dataset`, `test_stroke_model_training`, `test_project_annotation`,
`test_domain_review_ground_truth`, `test_domain_review_approval` — before the suite ran.
All passed unchanged, because the live answer is still `[]`: the fix changes what the
function does when definitions ARE approved, and nothing is.

### Three test failures inside the new module

```
approver_role        `definition_states` publishes `approving_reviewer` (an id) and the
                     approval record carries `approving_reviewer_role`. I guessed a
                     field name -> assert the registry JOIN instead
majority             `conflicts()` names majority vote in its docstring in order to
                     refuse it -> scan code with prose stripped
_code_only           a heredoc mangled two escapes while writing the helper
```

The first is the same shape as the five Phase 8/9 failures — asserting something I
expected rather than reading the value — and it is now in memory as a rule.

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

No existing test was modified and no assertion weakened. The one existing test that was
edited across Phases 9 and 9.5 — `test_project_annotation.test_28` — was **narrowed**:
it now permits exactly one read shape where it previously permitted none, and the
narrowing was itself tested against the shapes it must still reject.

## 15. Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

No governance or reviewer information was added to either surface in this phase. The
coach dashboard's annotation panel renders counts, states, blockers and the queue's
shape; it shows the registered and eligible reviewer COUNTS and the role names, and no
reviewer id, name or qualification text. It is not the annotation station, and blind
annotation remains a separate activity governed by the protocol.

## 16. What a registered reviewer unblocks, in order

Everything below is now verified to work. None of it is a code change.

```
1  register                     -> 14 blind packets become available
2  resolve Q1/Q2/Q10 together   -> the DEFENCE boundary settles with a named ruling
3  resolve the other nine       -> DOMAIN_QUESTIONS_RESOLVED passes
4  approve the seven definitions-> DEFINITION_APPROVED passes, and the seven target
                                   classes become reachable for the first time
5  a second reviewer            -> agreement becomes measurable at all
6  an inter-rater policy        -> the last outstanding approval condition
```

Steps 1–4 are available today. Step 5 needs a second person. Step 6 is the only one this
verification could not carry to YES, and it is a decision nobody has made rather than a
gap in the system.
