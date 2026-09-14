# Phase 11 — Rigorous Human Ground-Truth Collection

```
REVIEWERS_REGISTERED         0        AUTHORIZED_DOMAIN_REVIEWERS   0
DEFINITIONS_APPROVED      0 / 7       DOMAIN_QUESTIONS_RESOLVED  0 / 12
FIRST_REVIEW_COMPLETED       0        SECOND_REVIEW_COMPLETED       0
DOUBLE_ANNOTATED             0
LABELED 0 · AMBIGUOUS 0 · UNOBSERVABLE 0 · UNKNOWN 0 · REQUIRES_REVIEW 0
CONFLICTED 0 · CONFLICTS_RESOLVED 0
INTER_RATER_POLICY    NOT_APPROVED    INTER_RATER_AGREEMENT   0 / 0 / 0
APPROVED_GROUND_TRUTH        0        TRAINING_CANDIDATES           0
DATASET_READY               NO        FIT_CALLS                     0
FIRST_FAILING_GATE   HUMAN_ANNOTATED

FINAL AUDIT   PASSES: NO    1 PASS · 3 FAIL · 8 VACUOUS
```

**No reviewer, definition, ruling, policy, annotation or approval was created by this
process.** The environment contains no human decision, and the critical rule requires
leaving each item unanswered rather than supplying one.

---

## The defect this phase found

**`inter_rater_policy()` returned `NOT_APPROVED` as a hardcoded constant.**

There was no function, no file and no command by which an approving authority could
record an inter-rater policy. The `INTER_RATER_SATISFIED` condition — which Phase 9.5
identified as the *single* outstanding item in an otherwise fully verified positive path —
**could never have opened, whatever any human decided.**

```
before   def inter_rater_policy():
             return {"state": INTER_RATER_POLICY_NOT_APPROVED, "threshold": None, ...}
             # no parameter, no file, no writer

after    reads PROJECT_INTER_RATER_POLICY.json
         governance_store.persist_inter_rater_policy writes it
         scripts/record_domain_governance.py approve-policy is the intake
```

**This is the third gate of exactly this shape**, and the pattern is now worth naming:

```
Phase 9.5   approved_target_labels looked for a condition key nobody publishes
            -> returned [] unconditionally, forever
Phase 10    nothing anywhere could persist a governance decision
            -> a reviewer at the keyboard could record nothing
Phase 11    inter_rater_policy was a constant
            -> the last gate in the chain had no way in
```

Each was invisible for the same reason: **the closed state was the correct state.** A
verification that only checks today's answer cannot tell a gate that is shut from a gate
that is sealed. All three were found by asking what would happen if a human arrived.

### The policy path, verified

```
approved by an APPROVING_AUTHORITY        accepted, persisted, readable
approved by a SOFTWARE_DEVELOPER          refused: may not approve
approved by an unregistered id            refused: not in the registry
submitted with a missing field            refused: incomplete, and it names the field
a second approval                         a NEW record, supersedes the first, both kept
```

Seven fields are required and none has a default:
`independent_reviewer_definition`, `double_annotation_scope`, `agreement_metric`,
`ambiguous_treatment`, `conflict_definition`, `adjudication_authority`,
`minimum_agreement`.

**`minimum_agreement` is required and may legitimately say that no minimum is set.** What
it may not be is absent — an unstated threshold and a deliberate absence of one read
identically downstream, and only one of them is a decision. No numeric threshold is
invented anywhere: `test_no_threshold_is_invented_anywhere` fails on any float constant in
either the reader or the writer.

## The twelve-point final audit

§15 asked for a complete pre-readiness audit. None existed, so `final_ground_truth_audit`
now runs all twelve checks over whatever is actually there:

```
VACUOUS  HUMAN_PROVENANCE               every label names the human who applied it
VACUOUS  AUTHORIZED_REVIEWERS           every annotator holds a domain-decision role
FAIL     DEFINITIONS_APPROVED           every target definition is approved
FAIL     QUESTIONS_RESOLVED             all twelve domain questions are resolved
FAIL     INTER_RATER_POLICY_APPROVED    an approved inter-rater policy exists
VACUOUS  CONFLICTS_RESOLVED             no disagreement is outstanding
VACUOUS  FEATURES_UNCHANGED             every vector matches its annotation fingerprint
VACUOUS  NO_CLASSIFIER_OUTPUT           no model label or probability in the corpus
VACUOUS  NO_PUBLIC_LABELS               no public dataset label entered the corpus
PASS     SPLIT_ISOLATION                no match straddles two partitions
VACUOUS  NO_DUPLICATE_EVENT             no event approved twice
VACUOUS  NO_EVENT_BOTH_WAYS             no event both approved and blocked
```

**Eight checks are VACUOUS, and that is the important design decision.** With no
annotations, "no unauthorised annotator" is *true* — there are no annotators. Reporting it
PASS would be honest word by word and would let an empty corpus show a green audit. A
vacuous check is not a pass, and the audit cannot pass while any remains.

The one genuine PASS is real: split isolation holds across 104 groups with zero overlaps on
all five keys, and the split's inputs exclude annotation order, reviewer identity,
classifier confidence and predicted class.

## A. Reviewer provenance

```
REVIEWERS_REGISTERED   0        AUTHORIZED_DOMAIN_REVIEWERS   0
```

`TAXONOMY_DOMAIN_REVIEW.json`, `REVIEWER_REGISTRY.json` and
`ATTRIBUTION_REVIEWER_REGISTRY.json` are all empty. No environment variable, configuration
file or conversational input supplied a reviewer identity or a qualification basis.

**Reviewer 2 is unavailable, and that is recorded rather than worked around.** With fewer
than two independent reviewers, agreement is `NOT_MEASURABLE` — never 1.0, never a rate
over an empty set.

## B–C. Definitions and domain questions

```
DEFINITIONS_APPROVED       0 / 7     all PENDING, approved_definition null
DOMAIN_QUESTIONS_RESOLVED  0 / 12    Q1 · Q2 · Q10 (DEFENCE) all OPEN
```

Repository prose stays provenance. No question was answered from model knowledge, and the
DEFENCE boundary was not settled by free text — the gate requires one of the two named
protocol rulings, and `record_decision` recording a free-text ruling does not make
`defence_ruling.resolved` true.

## D. Annotation packet provenance

```
packets 14 · computed from the live corpus · all verified safe
opaque pkt_… ids · no class, no path, no feature value, no prediction
```

## E–K. Reviews, agreement, conflicts, approval, candidates

All zero, and nothing invented to fill the tables. Every event remains blocked at
`HUMAN_ANNOTATED`.

## L. Remaining blockers

```
NO_ELIGIBLE_DOMAIN_REVIEWER_REGISTERED
NO_HUMAN_ANNOTATION_EXISTS
STROKE_DEFINITION_NOT_APPROVED
INTER_RATER_POLICY_NOT_APPROVED
INSUFFICIENT_PROJECT_GROUND_TRUTH
```

## What a reviewer can now run, end to end

Every step below is implemented, tested and reachable. The chain has no missing link left.

```
scripts/record_domain_governance.py register        --reviewer-id … --role … --qualification …
scripts/record_domain_governance.py decide          --question Q1 --decision <named ruling> …
scripts/record_domain_governance.py approve         --label SMASH --mode … --rationale …
scripts/record_domain_governance.py approve-policy  --agreement-metric … --minimum-agreement … 
scripts/record_domain_governance.py packets
scripts/record_domain_governance.py annotate        --packet-id pkt_… --state LABELED --label …
scripts/record_domain_governance.py audit
scripts/record_domain_governance.py status
```

Phase 9.5 verified the decision path, Phase 10 gave it persistence, and Phase 11 removed
the last sealed gate and added the audit that says when it is genuinely done.

**The only remaining input is a qualified human — and a second one, if agreement is ever
to be measurable.**

## Regression

```
TOTAL_PASSED     4717        TOTAL_FAILED   18        TOTAL_SKIPPED   0
NEW_TESTS_PASSED   19        NEW_TESTS_FAILED   0     NEW_REGRESSIONS  0

PRE_EXISTING_FAILURES  18
PHASE_11_FAILURES       0
```

Against the Phase 10 baseline of **4698 passed / 18 failed / 0 skipped**, this phase adds
19 tests and no failures. The failure LIST is identical. The rally-corpus scanner was run
against the artefacts before the suite and flagged nothing.

### Two of my own tests met legitimate new code

Both were corrected precisely rather than loosened:

```
test_28 (Phase 9)     the audit's leak check reads `classification_label is not None`
                      to COLLECT violations; the guard permitted only `is None`.
                      Both are emptiness tests and neither uses the value, so both are
                      permitted — and the widened guard was re-checked against a plain
                      assignment and an equality comparison to confirm it still
                      rejects them.

test_the_intake…      (Phase 10) asserted the command set EQUALS a fixed six. Adding
                      `approve-policy` and `audit` is legitimate growth, so it is now a
                      SUBSET check: the six required commands must be present.
```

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

No existing test was weakened and no failure deleted.

### The production stores after the whole suite

```
reviewers 0 · decisions 0 · approvals 0 · annotations 0 · inter_rater_policies 0
empty True
```

Every test writes to a temporary copy and removes it. The count above is read after the
full 4,717-test run.

## Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

Neither surface changed. No reviewer qualification or provenance text reaches the coach
dashboard — it renders registered and eligible COUNTS and the role names only, and the
intake remains a command-line tool so blind annotation happens away from a surface that
also shows the pipeline's own analytics.
