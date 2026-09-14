# Project Event Annotation & Ground Truth — Report

```
PROJECT_EVENTS_WITH_FEATURES:  14      ANNOTATED:              0
UNANNOTATED:                   14      APPROVED_GROUND_TRUTH:  0
AMBIGUOUS: 0   UNOBSERVABLE: 0   UNKNOWN: 0   CONFLICTED: 0
TRAINING_CANDIDATES:            0
CLASS_COUNTS:                  {}      (no label has been applied by anyone)

ANNOTATION_AVAILABLE:  NO       DATASET_READY:         NO
MODEL_TRAINED:         NO       MODEL_EVALUATED:       NO
ACTIVATION_APPROVED:   NO       PRODUCTION_VALIDATED:  NO
```

**14 project events are ready to be annotated. Zero can be, because no reviewer with a
role permitted to make a badminton-domain judgement is registered.**

That is the whole blocker, and it is a person rather than a code change. Everything
downstream of a reviewer exists and has been executed against a test roster: the blind
packet, the randomised queue, the recording path, provenance, conflict detection, and the
separation of annotation availability from dataset readiness.

---

## 1. The 14 candidates, computed rather than assumed

Four requirements, checked per event. 48 project events exist; 14 clear all four.

```
requirement                    events   needs
CANONICAL_CONTACT_EVENT            48   a contact event with an event id
PRODUCTION_FEATURE_VECTOR          18   a vector from the project's own extractor
VALID_FEATURE_SCHEMA               18   every declared name, in the schema's order
USABLE_VIDEO_EVIDENCE              39   a content digest and a peak frame

ALL FOUR                           14
```

The count is derived, and `test_01` fails if the constant 14 appears anywhere in the
service. The 4 events that have a vector but drop out are in path-adopted analyses with
no content digest — the same `adopt_local_path` gap that Phase 7 found behind the
`UNKNOWN:video_digest` sentinel.

```
analysis            candidates
upload_5f3b8c2ce1            7
upload_1855839a44            3
upload_996d06fb8b            2
upload_acde4ff912            2
```

Every candidate carries its own per-requirement verdict, so an event that drops out of the
set says which requirement it lost rather than quietly disappearing.

## 2. The blind packet — and what the protocol actually forbids

`SHOT_ANNOTATION_PROTOCOL.md` §10 is stricter than the obvious reading. A packet may not
carry predictions or scores — **and also not feature values, availability masks, split
membership, upstream layer statuses, or any identifier that encodes the answer**.

```
packet contains          packet_id (opaque) · packet_version · protocol_version ·
                         taxonomy_version · window · context_frames · peak_frame ·
                         player_reference · menu · unclear_reasons · label_meaning ·
                         instructions

packet must never carry  25 fields, including feature_vector, features_measured,
                         feature_completeness_ratio, classification_label, decision,
                         attribution_status, split membership and any video path
```

**A reviewer shown the pipeline's measurements is being shown a version of the pipeline's
answer.** That is why feature values are excluded even though they are not predictions.

The packet is assembled from an ALLOWED list, not filtered from a candidate — filtering
leaks the first field somebody forgets to remove. `verify_packet` then re-checks the
rendered packet against the forbidden list at any depth, so the whitelist and the
blacklist would both have to fail together. All 14 published packets verify safe.

Packet ids are opaque digests. The protocol records why: the found corpus stores clips
under names like `Backhand_clear/...`, and an id or path of that shape hands the reviewer
the answer.

**This did not reuse `stroke_annotation_service.review_packet`**, which publishes a
`classifier` block "for audit, never as a suggestion". That is right for reviewing a
finished annotation and wrong for making one. The existing function is untouched; the two
answer different questions.

## 3. The queue: randomised per reviewer, deterministic, and blind to the model

```
annotation_packet_version   blind_annotation_packet/1
randomization_seed          sha256(packet_version, reviewer_id) — never a model score
ordering inputs             packet_version, reviewer_id
ordering excludes           model confidence · predicted class · difficulty · class balance
sampling                    NONE — every eligible event is queued in full
```

The same reviewer gets the same order every run; two reviewers get different orders over
the same 14 events. The protocol requires this so a run of similar events cannot create
the same drift in two reviewers (`test_17`).

The opaque packet id maps back to the exact event through an `event_reference` block kept
**outside** the packets, so the reviewer's view stays opaque while the recorded annotation
still names the analysis and event.

## 4. Who may create ground truth

```
eligible roles     BADMINTON_DOMAIN_REVIEWER · APPROVING_AUTHORITY
refused roles      SOFTWARE_DEVELOPER · REPOSITORY_AUTHOR · ANNOTATION_REVIEWER
registered         0
eligible           0
```

Delegated entirely to `domain_review_service` — the roster, the roles and the refusal of
this process's own identity all live there, and a second copy of that rule could disagree
with the first about who gets to define a stroke.

`qualification_basis` is mandatory free text a human supplied. Nothing derives it from a
role string, an email domain, or a history of previous annotations. A blank basis is
refused, and the identities in `threshold_authority.FORBIDDEN_AUTHORITIES` — including
`claude`, `assistant`, `ai` and `model` — cannot be registered at all (`test_09`).

**I am not eligible to produce these labels, and did not.**

## 5. The recording path, executed against a test roster

A path that has never run is one that breaks the day a reviewer registers. The following
was exercised end to end with an in-memory roster that never reaches the on-disk registry
(`test_29` asserts it is still empty):

```
domain reviewer labels an event   -> LABELED, full provenance recorded
software developer attempts one   -> refused: role may not make a domain judgement
blank rationale                   -> refused: a label nobody explained cannot be adjudicated
UNCLEAR without a reason          -> refused: AMBIGUOUS and UNOBSERVABLE are not merged
invented label "SUPER_SMASH"      -> refused: not in the annotation vocabulary
two reviewers disagree            -> CONFLICT, both preserved, resolution None
```

A recorded annotation carries every field §7 requires:

```
annotation_id · analysis_id · event_id · video_digest · peak_frame
reviewer_id · reviewer_role · reviewer_qualification_basis
annotation_status · source_evidence_reference · ground_truth_label · rationale
created_at · protocol_version · taxonomy_version
```

plus `feature_schema_version`, `label_specification_version` and `candidate_source`.

**Two different `protocol_version` identifiers exist in this repository** and I picked the
wrong one first. `STROKE_LABEL_SPECIFICATION.json` declares `shot_annotation/1`;
`SHOT_GROUND_TRUTH_CORPUS.json` records `annotation_protocol/1`. Recording the former
under a bare `protocol_version` would have put an annotation and the corpus it joins on
different protocols without saying so. Both are now recorded, each named for what it is,
and `test_34` asserts the record's `protocol_version` equals the corpus's.

## 6. Conflicts are preserved, never resolved

```
status                CONFLICT
resolution            null
resolution_policy     CONFLICT_RESOLUTION_POLICY_NOT_APPROVED
automatic_resolution  REFUSED
```

Every annotation is kept. No winner is chosen: there is no approved conflict-resolution
policy, and majority vote is not a substitute for one — with two reviewers there is no
majority, and with three a 2:1 split is still a disagreement somebody has to adjudicate.
`test_24` scans the service for `majority`, `most_common`, `Counter(` and `mode(`.

The protocol's own adjudication rule is stricter still: a **third** independent person
sees both labels and the footage, and the adjudicated label is written as an ADDITIONAL
record with both originals unchanged.

## 7. AMBIGUOUS is not UNOBSERVABLE

```
AMBIGUOUS      more than one stroke class is genuinely supported by the evidence
UNOBSERVABLE   the evidence needed to determine the stroke is not visible or sufficient
```

They are never merged. One says the footage shows something that genuinely sits between
two classes; the other says the footage does not show enough to choose. A reviewer who
records the first is making a statement about badminton; the second is a statement about
the camera. Collapsing them would lose which of the two a re-shoot could fix.

`UNKNOWN` and `REQUIRES_REVIEW` are separate again, and `NOT_ANNOTATED` — the current
state of all 14 — means no human has looked.

## 8. Ground truth cannot come from the model

```
ground_truth_label       from an independent human annotation, and nothing else
classification_label     null
prediction_probability   null
ground_truth_source      INDEPENDENT_HUMAN_ANNOTATION
```

The classifier's output is not an input to any function in this service. `test_27` walks
every dict literal and fails if a value assigned to `ground_truth_label` mentions a
classification, prediction, score or decision. `test_28` fails on any call that reads a
prediction field off an event, and on any import of the training service, the LLM service,
the narration service or the coach.

`MODEL_TRAINED` is still NO — there is no production classifier whose output could have
leaked here even if the wiring allowed it.

## 9. Annotation availability is not dataset readiness

```
ANNOTATION_AVAILABLE   NO   at least one valid human annotation exists
DATASET_READY          NO   every criterion the dataset service already enforces
```

These are calculated separately and by different services. `test_35` records one
annotation against a test corpus and asserts availability flips to YES while readiness
stays NO — the two are not the same claim, and one valid annotation does not make a
dataset.

`ANNOTATION_REVIEW_COMPLETED` and `GROUND_TRUTH_APPROVED` are also distinct: the first
says every eligible event has been looked at, the second says the labels were applied
under **approved definitions** and have cleared acceptance. The stroke definitions are not
approved, so no annotation could be accepted as ground truth even if one existed.

## 10. 14 is a small corpus, and it is reported as one

```
INSUFFICIENT_PROJECT_GROUND_TRUTH
```

No minimum sample count is invented. The existing policy declares none, so sufficiency is
reported as a named blocker rather than judged against a number chosen to make the answer
come out yes. `test_37` fails on any float constant in the service, and `test_38` on any
invented inter-rater threshold.

Inter-rater agreement is `INTER_RATER_POLICY_NOT_APPROVED`. The protocol already records
why a naive threshold would mislead here: with a skewed class prevalence, expected chance
agreement can exceed 0.9 and kappa becomes unstable, so it is withheld rather than forced.
Fewer than two independent reviewers means agreement is `NOT_MEASURABLE` — never 1.0.

## 11. Public data stays separate

The 88,840 public annotations remain `VIDEO_UNAVAILABLE` and are not merged with these 14
events. Similar-looking labels are not the same provenance, and the service carries no
reference to ShuttleSet at all (`test_40` scans for it).

```
PROJECT_SOURCE     14 events, project video, project feature vector
PUBLIC_ANNOTATION  88,840 strokes, no project video — unchanged by this phase
```

## 12. One corpus, and a view over it

`SHOT_GROUND_TRUTH_CORPUS.json` is THE ground-truth corpus and is still `EMPTY`.
`PROJECT_STROKE_GROUND_TRUTH.json` is a projection over it for this phase's reporting and
says so in its own body — annotations are never written there, because two stores would
eventually hold two different answers for one event.

## 13. What happens next

1. **Register a badminton domain reviewer** with a stated qualification basis. That alone
   makes 14 blind packets available and unblocks the first project ground truth.
2. **A second independent reviewer**, if agreement is to be measurable at all. One
   reviewer produces labels; two produce a measurement of how reliable they are.
3. **Approve the stroke definitions**, without which annotations are recorded but cannot
   be accepted as ground truth.
4. **An approved inter-rater policy**, and a conflict-resolution policy before the first
   disagreement.

Item 1 is the only one that changes anything today, and it is not a code change.

## 14. Regression

```
TOTAL                4587 passed   18 failed   0 skipped
new tests              54          test_project_annotation.py, all passing
pre-existing failures  18
new failures            0
```

Entering this phase the suite stood at **4533 passed / 18 failed**. It now stands at
**4587 / 18**, and the failure LIST is identical — not merely the count.

**No regression was caused, and that is the first time in four phases.** The reason is
worth recording: the rally-corpus scanner had flagged a new artefact in Phase 4, Phase 6
and Phase 7, always for the same reason — a published identifier vocabulary containing
`rally_id`. This phase ran that scanner against the three new artefacts **before** the
suite rather than after, found nothing, and `test_50` now pins it. A check moved earlier
is worth more than the same check moved faster.

### Four test failures inside the new module, and what each was

Two were self-reference traps — the module naming a thing in order to ban it:

```
classification_status   listed in PACKET_FORBIDDEN_FIELDS to forbid it
                        -> scan for a READ of the field on the AST, not the word
json.dumps              `_digest` serialises for HASHING, and "json.dump" is a
                        substring of it -> match the called name EXACTLY
```

Two were wrong assertions of mine, both the same shape: **I asserted a phrase that lives
in the field NAME rather than in its value.**

```
qualification_is_never_inferred   value says "Nothing derives it from a role string";
                                  the word "never" is only in the key
is_a_view_not_a_corpus            value says "the one ground-truth corpus is ...";
                                  the phrase "not a corpus" is only in the key
```

Both fields said the right thing. The tests now assert the substance of the sentence
instead of a word I expected to find in it.

### One design error found by reading the output

The annotation record first carried `protocol_version: shot_annotation/1`, taken from
`STROKE_LABEL_SPECIFICATION.json`. The corpus it is appended to records
`annotation_protocol/1`. **Two different identifiers, one field name** — an annotation and
its corpus would have sat on different protocols with nothing saying so. Both are now
recorded under distinct names, and `test_34` asserts the record's `protocol_version`
equals the corpus's.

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

## 15. Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

Both restarted after the annotation panel was added, because a running Streamlit server
keeps imported service modules cached. `test_53` renders the section through `AppTest` and
asserts the recorded status reaches the page. `test_51` asserts the panel contains no
classifier, prediction, probability or confidence, and `test_52` that it computes nothing.

## 16. Phase 9 — the review lifecycle beyond the first label

Phase 8 built annotation. Phase 9 built everything between an annotation and approved
ground truth, and every piece was executed against an in-memory roster before being
reported as working.

```
REVIEWERS_REGISTERED            0      AUTHORIZED_DOMAIN_REVIEWERS   0
DEFINITIONS_APPROVED         0 / 7     DOMAIN_QUESTIONS_RESOLVED  0 / 12
FIRST_REVIEW_COMPLETED          0      SECOND_REVIEW_COMPLETED       0
DOUBLE_ANNOTATED                0      CONFLICTED / RESOLVED      0 / 0
INTER_RATER_POLICY   NOT_APPROVED      INTER_RATER_AGREEMENT  NOT_MEASURABLE
APPROVED_GROUND_TRUTH           0      TRAINING_CANDIDATES           0
FIRST_FAILING_GATE   HUMAN_ANNOTATED   FIT_CALLS                     0
```

### The state vocabulary is not the label vocabulary

A reviewer submits **LABELED / AMBIGUOUS / UNOBSERVABLE / UNKNOWN / REQUIRES_REVIEW**.
`UNCLEAR` is a member of the underlying LABEL vocabulary that `stroke_annotation_service`
owns; **no state is named UNCLEAR**, and `label_for_state` is the single place the two
meet. Concentrating the translation means a reviewer who chooses AMBIGUOUS can never be
recorded as UNOBSERVABLE by a second translation somewhere else.

`LABELED` is the only state that carries a class and it requires one; every other state
refuses a class outright, so a reviewer who cannot name a stroke never has one recorded
for them.

### The second reviewer sees exactly what the first saw, and nothing else

```
second_review_packet == blind_packet     byte-identical
leaks checked for   rev_one · the rationale · LABELED · ANNOTATED · agreement
                    -> none present
```

The second packet is the same blind packet. Nothing about the first review reaches it —
not the label, not the rationale, not the fact that a first review exists. **A second
reviewer who can tell they are second is a second reviewer who can guess what to agree
with.**

`may_review` answers whether a reviewer may proceed and returns nothing about the
existing annotation. It also refuses a repeat by the same person: a second annotation
from one reviewer is not independent, and counting it toward agreement would measure how
consistent one person is and report it as how reliable the label is.

### Agreement is raw, human-only, and carries no verdict

```
raters             INDEPENDENT_HUMAN annotations only
excluded raters    classifier predictions · model confidence · synthetic labels ·
                   public dataset labels
reported           AGREEMENT_COUNT · DISAGREEMENT_COUNT · TOTAL_DOUBLE_ANNOTATED
kappa              withheld
```

Comparing a human to a classifier measures whether the human agrees with the machine,
which is the opposite of what agreement is for. Public dataset labels are not raters
either — they describe different footage.

With fewer than two independent reviewers, agreement is **NOT_MEASURABLE** — never 1.0.
The protocol withholds kappa when expected chance agreement exceeds 0.9, which a skewed
stroke prevalence produces, so it is not computed at all here.

A rate is a count divided by a count. **Whether it is high enough is a policy question,
and the policy is NOT_APPROVED**, so no verdict is given.

### Adjudication needs a third person

Exercised: two reviewers disagreed CLEAR vs DROP; **both disputants were refused as
adjudicator** — one of the disagreeing reviewers cannot settle their own disagreement —
and a third with role APPROVING_AUTHORITY settled it as AMBIGUOUS. The adjudication is an
ADDITIONAL record; both originals survive unchanged, so the disagreement stays visible
after it is settled.

An adjudicator may return AMBIGUOUS. That is a valid protocol outcome, not a failure to
decide, and the event is then excluded from accuracy metrics while remaining in the
ambiguity rate.

A third annotation creating a 2:1 split resolves nothing. `test_R` scans the service for
`majority`, `most_common`, `Counter(`, `mode(` and `argmax`.

### Features are fingerprinted at annotation time

```
fingerprint captured   inside record_annotation, from the live extractor
unchanged vector       MATCHES
changed vector         FEATURE_VECTOR_MUTATED -> blocks the event
```

A first draft attached the fingerprint after the fact, which left the newest annotation on
an event without one, and the immutability check then read NOT_CHECKED for a vector that
had never moved. It is now taken before the record is returned, so the label is bound to
the exact measurement it was made against.

### Thirteen approval conditions, twelve training gates

Ground-truth approval is its own gate with 13 conditions. Even after two reviewers agreed
on an event with complete provenance, approval was still refused — on
`DEFINITION_APPROVED`, `DOMAIN_QUESTIONS_RESOLVED` and `INTER_RATER_SATISFIED`. **A
submitted label is review activity; ground truth is a decision about that activity.**

Training eligibility carries **YES / NO / NOT_APPLICABLE / NOT_CHECKED / BLOCKED**, and
all five appear in the current output. A gate nobody reached is NOT_CHECKED; a gate whose
approval does not exist is BLOCKED. Neither is NO, and none of them is 0.

```
DEFINITION_APPROVED                     NO       x14
INTER_RATER_REQUIREMENTS_SATISFIED      BLOCKED  x14
CONFLICT_RESOLVED                       NOT_APPLICABLE x14
APPROVED_LABEL / REVIEWER_AUTHORIZED    NOT_CHECKED x14
FIRST_FAILING_GATE                      HUMAN_ANNOTATED
```

### Counts follow the corpus

`test_counts_change_when_the_corpus_changes` runs the service over an empty corpus, a
single analysis and the full set, and asserts the counts move with it. The service is
correct at 0, 1 and many; no corpus count appears as a constant anywhere in it.

## 17. Phase 9 regression

```
TOTAL_PASSED     4635        TOTAL_FAILED   18        TOTAL_SKIPPED   0
NEW_TESTS_PASSED   48        NEW_TESTS_FAILED   0     NEW_REGRESSIONS  0

PRE_EXISTING_FAILURES  18
PHASE_9_FAILURES        0
```

Entering this phase the suite stood at **4587 passed / 18 failed**. It now stands at
**4635 / 18**, and the failure LIST is identical.

### The one regression, and why it was a narrowing rather than a loosening

`test_project_annotation.test_28_the_service_reads_no_classifier_field` — a Phase 8 test
of mine — failed on the first full run:

```
AssertionError: latest.get('classification_label')
```

Phase 9's ground-truth approval has a `NO_CLASSIFIER_LEAKAGE` condition, and the only way
to check that an annotation carries no model output is to **read the field and assert it
is None**. Phase 8's blanket ban on any `.get` mentioning `classification_label` was
correct while nothing read it, and became wrong the moment something had to prove it was
empty.

The fix permits exactly one shape and forbids every other:

```
permitted   latest.get("classification_label") is None
banned      label = latest.get("classification_label")
banned      if latest.get("classification_label") == "SMASH"
```

`_is_none_guarded` walks the AST and returns True only when the expression appears as an
operand of an `is None` comparison. **The guard was then checked against a plain
assignment and an equality comparison to confirm it rejects both** — a narrowing that
accepts everything is not a narrowing, and the only way to know is to try to defeat it.

### Three test failures inside the new module

All three were mine asserting a phrase I expected rather than the value's actual text:

```
"annotation order"    the note capitalises it mid-sentence -> compare case-insensitively
"train"               `training_candidates` is a function NAME that trains nothing
                      -> ban .fit / _fit_estimator / train_all instead
"not a zero"          the phrase is in the KEY `a_missing_gate_is_not_a_zero`;
                      the value says "Neither is NO, and none of them is 0"
```

**This shape has now cost five failures across two phases.** The rule going forward is to
assert the substance a sentence carries, read from the value, rather than a word expected
to be in it.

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

No existing test was modified and no assertion weakened. The rally-corpus scanner was run
against the artefacts before the suite, as in Phase 8, and flagged nothing.

## 18. Dashboards

```
run_dashboard.py        127.0.0.1:8501   http 200
run_coach_dashboard.py  127.0.0.1:8502   http 200
```

**The coach dashboard was NOT turned into the annotation station.** The panel is a status
display: counts, states, blockers and the queue's shape. It exposes no reviewer
credentials and no qualification text — `reviewer_gate` returns those for the recording
path, and the panel renders only the registered/eligible counts and the role names.

Blind annotation is a separate activity governed by the protocol, and putting it on a
product surface that also shows the pipeline's own analytics is how a reviewer ends up
seeing the answer.
