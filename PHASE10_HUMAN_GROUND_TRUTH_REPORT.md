# Phase 10 — Persist Real Domain Governance & Create Human Ground Truth

```
REVIEWERS_REGISTERED         0        AUTHORIZED_DOMAIN_REVIEWERS   0
DEFINITIONS_APPROVED      0 / 7       DOMAIN_QUESTIONS_RESOLVED  0 / 12
FIRST_REVIEW_COMPLETED       0        SECOND_REVIEW_COMPLETED       0
DOUBLE_ANNOTATED             0
LABELED 0 · AMBIGUOUS 0 · UNOBSERVABLE 0 · UNKNOWN 0 · REQUIRES_REVIEW 0
CONFLICTED 0 · CONFLICTS_RESOLVED 0
INTER_RATER_POLICY    NOT_APPROVED    INTER_RATER_AGREEMENT   NOT_MEASURABLE
APPROVED_GROUND_TRUTH        0        TRAINING_CANDIDATES           0
DATASET_READY               NO        FIT_CALLS                     0
FIRST_FAILING_GATE   HUMAN_ANNOTATED
```

**Phase 10 persisted nothing, because the environment contains no human decision to
persist.**

§1 requires this phase to stop and report the blocker rather than invent a reviewer
identity, a qualification, a ruling, an approval or an annotation. The critical integrity
rule forbids substituting Claude, an AI, a model, a software developer or a repository
author for a badminton domain reviewer. **I am none of the permitted roles, and I created
nothing.**

---

## A. Reviewer provenance

```
TAXONOMY_DOMAIN_REVIEW.json    reviewers []           decision_history absent
REVIEWER_REGISTRY.json         0 reviewers            blocker: no human reviewer registered
ATTRIBUTION_REVIEWER_REGISTRY  0 reviewers            NO_REVIEWERS_REGISTERED since 2026-08-27
environment variables          none matching reviewer / annotator / badminton
configuration files            none supplying reviewer input
this conversation              no reviewer identity, qualification, ruling or annotation
```

Every registry in the repository is empty, and the attribution layer has been waiting on
the same thing since August. There is no source of human input in this runtime, so
`REVIEWERS_REGISTERED` stays 0 and no downstream step could legitimately begin.

## B. Definition approval status

```
DEFINITIONS_TOTAL        7        DEFINITIONS_APPROVED   0
approval_status          PENDING on all seven
approved_definition      null on all seven
```

The seven labels keep `repository_definition` and `repository_gloss` with their source
file and section. Those are **provenance**, and nothing copied them into
`approved_definition` — that copy is only ever the recorded outcome of an approval call
with a named reviewer and a timestamp on it.

## C. Domain-question status

```
DOMAIN_QUESTIONS_TOTAL   12       RESOLVED   0
DEFENCE boundary         Q1 · Q2 · Q10, all OPEN
acceptable rulings       DROP_DEFENCE_ANNOTATE_TRAJECTORY_ONLY
                         DEFENCE_AS_INDEPENDENT_SECOND_AXIS
```

No question was answered from general badminton knowledge. A model that can produce a
plausible sentence about what DEFENCE means is exactly the thing this gate exists to keep
out.

## D. Annotation packet provenance

```
packet_version        blind_annotation_packet/1
packets               14        computed from the live corpus, never hardcoded
seed                  a function of (packet_version, reviewer_id), never a model score
all packets safe      True      verified field by field against the forbidden list
```

The packets are ready and were ready before this phase. Every one carries only the window,
the contact frame, a clip-local player reference, the menu, the ambiguity reasons and the
taxonomy version. No feature value, no prediction, no probability, no split membership,
no upstream status, and an opaque `pkt_…` identifier that encodes no class.

## E–F. First and second review statistics

```
FIRST_REVIEW_COMPLETED    0        SECOND_REVIEW_COMPLETED   0
ANNOTATION_REQUIRED      14
```

Nothing to report, and nothing invented to fill the table.

## G. Inter-rater agreement

```
DOUBLE_ANNOTATED      0     AGREEMENT_COUNT   0     DISAGREEMENT_COUNT   0
AGREEMENT_RATE        null  (not 0.0 — a rate over nothing is undefined)
INTER_RATER_POLICY    NOT_APPROVED
```

No policy was approved and no threshold was invented. Agreement is `NOT_MEASURABLE` with
fewer than two independent reviewers — never 1.0, and never fabricated.

## H–I. Conflicts and adjudications

None, because there are no annotations to disagree about.

## J. Ground-truth approval

```
APPROVED_GROUND_TRUTH   0
first failing condition AUTHORIZED_REVIEWER
```

Thirteen conditions, evaluated per event. Nothing passed, and no event was promoted
because another one did.

## K. Training candidates

```
TRAINING_CANDIDATES   0        FIRST_FAILING_GATE   HUMAN_ANNOTATED
SPLIT_UNIT            MATCH    unchanged
FIT_CALLS             0
```

## L. Remaining blockers

```
NO_ELIGIBLE_DOMAIN_REVIEWER_REGISTERED
NO_HUMAN_ANNOTATION_EXISTS
STROKE_DEFINITION_NOT_APPROVED
INTER_RATER_POLICY_NOT_APPROVED
INSUFFICIENT_PROJECT_GROUND_TRUTH
```

---

## What this phase built instead, because it was the thing actually missing

**Until now nothing in this repository could persist a governance decision.**

`register_reviewer`, `record_decision`, `approve_definition` and `record_annotation` all
appended to a list the caller supplied, and **no code anywhere wrote that list to disk**.
Phase 9.5 verified the governance path by holding those lists in memory — which was
correct for a verification and hid the fact that the production path had no final step.

A qualified badminton reviewer sitting at this keyboard today could not have recorded a
single decision. That is the gap Phase 10 was actually for, and it is now closed.

### `streamlit_app/services/governance_store.py`

```
persist_reviewer     registers AND writes to TAXONOMY_DOMAIN_REVIEW.json
persist_decision     resolves a question AND writes it to decision_history
persist_approval     approves a definition AND writes it to definition_approvals
persist_annotation   records an annotation AND writes it to SHOT_GROUND_TRUTH_CORPUS.json
store_status         what the stores hold, and what is missing
verify_append_only   refuses any write that shortens, reorders or edits a history
```

It creates no content. Every field comes from its caller, a caller with nothing to say
gets a refusal, and `test_the_store_invents_nothing` walks the AST for a non-empty string
default on any parameter.

**The gates apply on the write path, not only in memory.** Verified against temporary
copies:

```
claude / assistant / every FORBIDDEN_AUTHORITY   refused at registration
blank qualification_basis                        refused
duplicate reviewer id                            refused
SOFTWARE_DEVELOPER registering                   ALLOWED — the role exists
SOFTWARE_DEVELOPER deciding or approving         refused
SOFTWARE_DEVELOPER annotating                    refused
unregistered reviewer deciding                   refused
```

**Append-only is enforced rather than promised.** A write is compared per record against
the file on disk:

```
extend the history         accepted
shorten it                 refused
edit an existing record    refused: "a correction must be a NEW record"
reorder it                 refused, via a chained digest
```

A second annotation on the same event leaves the first byte-identical and produces a
conflict with `resolution: None`. Each write keeps the previous file as `.previous`.

### `scripts/record_domain_governance.py`

The intake a real reviewer runs:

```
python scripts/record_domain_governance.py packets
python scripts/record_domain_governance.py register --reviewer-id … --name … \
       --role BADMINTON_DOMAIN_REVIEWER --qualification "…"
python scripts/record_domain_governance.py decide   --question Q1 --status APPROVED \
       --decision DROP_DEFENCE_ANNOTATE_TRAJECTORY_ONLY --rationale "…" --reviewer-id …
python scripts/record_domain_governance.py approve  --label SMASH \
       --mode ADOPT_REPOSITORY_WORDING --rationale "…" --reviewer-id …
python scripts/record_domain_governance.py annotate --packet-id pkt_… --state LABELED \
       --label SMASH --rationale "…" --reviewer-id …
python scripts/record_domain_governance.py status
```

Every human field is `required=True` with no default. `packets` prints the blind packet
and re-verifies it; `decide` reports whether the DEFENCE boundary is actually settled and
lists the two acceptable rulings, so a free-text ruling cannot be mistaken for one. The
`--state` choices are the protocol's five; `UNCLEAR` is not offered.

### One diagnosability fix

`reviewer_gate` put the registry-wide blocker first, so asking about a specific developer
returned `NO_ELIGIBLE_DOMAIN_REVIEWER_REGISTERED` — true, and not the reason that call
failed. A blocker about the named reviewer now leads, with the registry-wide one as
context.

## What happens the moment a real reviewer exists

Phase 9.5 proved the path end to end with ephemeral fixtures, and the store now persists
it. In order:

```
1  register                       14 blind packets become available
2  resolve Q1/Q2/Q10 together     the DEFENCE boundary settles with a named ruling
3  resolve the other nine         DOMAIN_QUESTIONS_RESOLVED passes
4  approve the seven definitions  DEFINITION_APPROVED passes, and the seven target
                                  classes become reachable
5  annotate the 14 packets        FIRST_REVIEW_COMPLETED reaches 14
6  a second reviewer              agreement becomes measurable at all
7  approve an inter-rater policy  the last outstanding approval condition
```

Steps 1–5 are available today and need one person. Step 6 needs a second. Step 7 is a
decision nobody has made.

**No estimator was fit, no label was produced by this process, no approval was
fabricated, and no gate was weakened to make a number non-zero.**

## Regression

```
TOTAL_PASSED     4698        TOTAL_FAILED   18        TOTAL_SKIPPED   0
NEW_TESTS_PASSED   29        NEW_TESTS_FAILED   0     NEW_REGRESSIONS  0

PRE_EXISTING_FAILURES  18
PHASE_10_FAILURES       0
```

Against the Phase 9.5 baseline of **4669 passed / 18 failed / 0 skipped**, this phase adds
29 tests and no failures. The failure LIST is identical.

The rally-corpus scanner was run against the artefacts before the suite, as it has been
since Phase 8, and flagged nothing.

### One test failure inside the new module

```
an unauthorised reviewer cannot annotate
```

The annotation WAS refused — with `NO_ELIGIBLE_DOMAIN_REVIEWER_REGISTERED` rather than
naming the developer's role. `reviewer_gate` appended the registry-wide blocker first, so
a caller asking about one specific person was told about the registry instead. True, and
not the reason that call failed.

Fixed in the service rather than in the test: a blocker about the NAMED reviewer now
leads, with the registry-wide one kept as context. Three other modules that assert on
those blockers were re-run and pass unchanged.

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

### The production stores after the whole suite ran

```
reviewers 0 · decisions 0 · approvals 0 · annotations 0 · empty True
definition_approved  False
```

Every test in this module writes to a temporary copy of the two governance files and
removes it afterwards. The real ones were never opened for writing, and the count above is
read after the full 4,698-test run.

## Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

Neither surface changed in this phase. The coach dashboard's annotation panel still shows
counts, states, blockers and the queue's shape — no reviewer id, name or qualification
text — and it is not the annotation station. The intake is a command-line tool precisely
so that blind annotation happens away from a surface that also renders the pipeline's own
analytics.
