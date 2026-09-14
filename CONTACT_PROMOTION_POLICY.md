# CONTACT_PROMOTION_POLICY

STEPS 2-4 of CONTACT_EVENT_PROMOTION_POLICY_COMPLETION.
Machine-readable artefact: `CONTACT_PROMOTION_POLICY.json`.

## State

```
policy_state                    : DRAFT
complete (lockable)             : False
completeness problems           : 16
declared dimensions             : 9 of 9 required
required dimensions missing     : none
required dimensions with a null threshold : ['ambiguity_rate', 'clip_generalization', 'decision_coverage', 'f1', 'precision', 'recall', 'sample_adequacy', 'timing_accuracy']
evaluation unit                 : PHYSICAL_EVENT_GROUP
frozen access used to build this policy : False
no threshold derived from frozen data   : True
```

Only a `LOCKED` policy may open the frozen evaluation. This policy is `DRAFT`, so the frozen
evaluation cannot be opened and the budget stays unspent.

## Why the thresholds are null

this workflow specifies METRICS and refuses to author accuracy THRESHOLDS. A threshold is an authority statement about what is good enough, and the only candidate values in this repository sit inside a block that disclaims itself ('PROPOSED ... NOT used to promote anything now'), which makes them explicitly not a pre-existing APPROVED requirement. They are carried as candidate_threshold with full provenance so an owner can approve them in one step. Self-approving them would be the same act the previous workflow correctly refused.

Permitted threshold sources: development data, validation data, pre-existing APPROVED requirement, explicitly documented product constraint.
Forbidden threshold sources: frozen labels, frozen predictions, frozen error analysis, frozen metric distributions.

`decision_coverage` and `frozen_integrity` are the two dimensions the previous policy omitted
entirely. Both are now declared with full metric specifications. `frozen_integrity` also carries
a real threshold, because it is a structural requirement stated by the brief rather than a
tunable bar: there is no version of it with a weaker value.

## The nine dimensions

| dimension | status | comparison | threshold | origin | candidate awaiting approval |
|---|---|---|---|---|---|
| `precision` | required | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | `0.8` |
| `recall` | required | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | `0.7` |
| `f1` | required | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | - |
| `decision_coverage` | required | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | - |
| `ambiguity_rate` | required | `<=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | `0.4` |
| `timing_accuracy` | required | `<=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | `{"median_abs_frame_error_maximum": 2, "p90_abs_frame_error_maximum": 5}` |
| `clip_generalization` | required | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | `{"minimum_clips_in_frozen_test": 3, "no_single_clip_may_contribute": "more than 50% of CONTACT labels"}` |
| `sample_adequacy` | required | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` | `{"contact_labels": 60, "no_contact_labels": 60, "clips": 4, "independent_reviewers": 2, "adjudication": "complete"}` |
| `frozen_integrity` | required | `==` | `"PASS"` | `PRE_EXISTING_APPROVED_REQUIREMENT` | - |

## Full specifications

### `precision`

```
required                        : True
evaluation unit                 : PHYSICAL_EVENT_GROUP
threshold                       : null
comparison                      : >=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : development_validation_only (when a source exists)
derived before frozen access    : True
frozen access required          : False
```

**Definition.** event-level precision: of the contact events the system emits as a definitive contact claim, the fraction that match a ground-truth CONTACT event under the locked matching tolerance

**Numerator.** matched definitive predicted events (TP)

**Denominator.** TP + FP, where FP is a definitive predicted event matching no ground-truth CONTACT event

**Positive class.** ground-truth CONTACT

**Ambiguous ground truth.** EXCLUDE_FROM_PRECISION_AND_REPORT_SEPARATELY - a reviewer who could not tell has not said the prediction is wrong

**Ambiguous prediction.** NOT_A_PREDICTION - a predicted AMBIGUOUS event makes no contact claim, so it is excluded from precision and counted in ambiguity_rate and decision_coverage instead

**Unavailable prediction.** NOT_A_PREDICTION - CONTACT_UNAVAILABLE asserts nothing and is counted only in decision_coverage

**Evaluation method.** greedy-by-distance one-to-one matching within clip at the locked tolerance, then TP / (TP + FP); bound on the CLIP-level interval lower bound, never the point estimate

**Threshold source.** NONE. This repository contains no approved contact-accuracy requirement and no documented product constraint on contact accuracy. An audit of every prior decision lock found contact accuracy recorded as NOT_MEASURED throughout.

**Derivation.** NONE YET. A precision bar is a product statement about the cost of a false contact to the downstream consumer. It cannot be derived from development data, because development data says what the system DOES, not what it MUST achieve.

**Rationale.** binds the lower bound of the clip-level interval, because a point estimate from a small corpus can clear any bar by chance


### `recall`

```
required                        : True
evaluation unit                 : PHYSICAL_EVENT_GROUP
threshold                       : null
comparison                      : >=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : development_validation_only (when a source exists)
derived before frozen access    : True
frozen access required          : False
```

**Definition.** event-level recall: of the ground-truth CONTACT events, the fraction matched by a definitive predicted event under the locked tolerance

**Numerator.** matched ground-truth CONTACT events (TP)

**Denominator.** TP + FN over ground-truth CONTACT events only

**Positive class.** ground-truth CONTACT

**Ambiguous ground truth.** EXCLUDED from the denominator and reported separately

**Ambiguous prediction.** NOT A RETRIEVAL. A real contact routed to AMBIGUOUS counts against recall, so the layer receives no credit for avoiding a false positive by declining to decide

**Unavailable prediction.** NOT A RETRIEVAL - counts against recall

**Evaluation method.** TP / (TP + FN) at the locked tolerance; bound on the clip-level interval lower bound

**Threshold source.** NONE. This repository contains no approved contact-accuracy requirement and no documented product constraint on contact accuracy. An audit of every prior decision lock found contact accuracy recorded as NOT_MEASURED throughout.

**Derivation.** NONE YET. A recall bar is a product statement about how many real contacts may be missed before the downstream feature is not worth shipping.

**Rationale.** a high-precision layer that finds a third of the contacts is not a contact detector, so recall is a required dimension and not advisory


### `f1`

```
required                        : True
evaluation unit                 : PHYSICAL_EVENT_GROUP
threshold                       : null
comparison                      : >=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : development_validation_only (when a source exists)
derived before frozen access    : True
frozen access required          : False
```

**Definition.** harmonic mean of event-level precision and recall, computed from the UNROUNDED precision and recall so rounding never compounds

**Numerator.** 2 * precision * recall

**Denominator.** precision + recall

**Positive class.** ground-truth CONTACT

**Ambiguous ground truth.** inherited from precision and recall

**Ambiguous prediction.** inherited from precision and recall

**Unavailable prediction.** inherited from precision and recall

**Evaluation method.** null when either precision or recall is undefined - never zero

**Threshold source.** NONE. This repository contains no approved contact-accuracy requirement and no documented product constraint on contact accuracy. An audit of every prior decision lock found contact accuracy recorded as NOT_MEASURED throughout.

**Derivation.** NONE YET. F1 is reported as a summary and is NOT a substitute for the two dimensions it summarises: a policy that binds only F1 can be satisfied by trading recall away.

**Rationale.** required, but it never replaces the separate precision and recall bars


### `decision_coverage`

```
required                        : True
evaluation unit                 : PHYSICAL_EVENT_GROUP
threshold                       : null
comparison                      : >=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : development_validation_only (when a source exists)
derived before frozen access    : True
frozen access required          : False
```

**Definition.** the fraction of ELIGIBLE ground-truth events that receive a usable decision under the locked downstream contract - that is, a public status the contract marks consumable, or an explicit definitive rejection

**Numerator.** eligible ground-truth events on which the system produced a DEFINITIVE decision (a consumable contact claim, or an explicit rejection)

**Denominator.** eligible ground-truth events = CONTACT + NO_CONTACT events; UNCERTAIN ground truth is not eligible because there is no correct decision to cover

**Positive class.** not applicable - coverage counts decisions, not correctness

**Ambiguous ground truth.** EXCLUDED from the denominator, because an event no reviewer could resolve cannot demand a decision

**Ambiguous prediction.** NOT COVERED. This is the whole point of the dimension: a layer can drive precision arbitrarily high by routing everything it is unsure about to AMBIGUOUS, and coverage is what makes that visible

**Unavailable prediction.** NOT COVERED

**Evaluation method.** definitive / eligible, reported ALWAYS alongside conditional performance; conditional performance may never be quoted without it

**Threshold source.** NONE. This repository contains no approved contact-accuracy requirement and no documented product constraint on contact accuracy. An audit of every prior decision lock found contact accuracy recorded as NOT_MEASURED throughout. This dimension was entirely ABSENT from the prior criteria block, which is one of the two reasons the previous promotion workflow refused.

**Derivation.** NONE YET. Coverage is a product statement about how often the downstream consumer may receive no answer at all.

**Rationale.** without a coverage bar, precision alone can be satisfied by answering almost nothing


### `ambiguity_rate`

```
required                        : True
evaluation unit                 : PHYSICAL_EVENT_GROUP
threshold                       : null
comparison                      : <=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : development_validation_only (when a source exists)
derived before frozen access    : True
frozen access required          : False
```

**Definition.** the share of emitted events published as AMBIGUOUS, plus the counts of real CONTACT and real NO_CONTACT events sent to AMBIGUOUS, plus forced decisions on UNCERTAIN ground truth

**Numerator.** events published AMBIGUOUS

**Denominator.** all emitted events (AMBIGUOUS + definitive)

**Positive class.** not applicable

**Ambiguous ground truth.** a definitive prediction on UNCERTAIN truth is counted as a FORCED DECISION and reported; it is never scored as correct or incorrect

**Ambiguous prediction.** THE SUBJECT of this dimension

**Unavailable prediction.** counted separately from AMBIGUOUS - the two mean different things

**Evaluation method.** rate over emitted events, plus the four against-ground-truth counts once labels exist

**Threshold source.** NONE. This repository contains no approved contact-accuracy requirement and no documented product constraint on contact accuracy. An audit of every prior decision lock found contact accuracy recorded as NOT_MEASURED throughout.

**Derivation.** NONE YET. The MEASURED corpus-wide ambiguous share is 0.6154 (40 of 65 emitted events), which is a GENERATION statistic and is recorded as evidence - not as a threshold. Setting the bar from the system's own current behaviour would guarantee it passes.

**Rationale.** ambiguity is a legitimate answer and a poor product. It is bounded, not forbidden.


### `timing_accuracy`

```
required                        : True
evaluation unit                 : PHYSICAL_EVENT_GROUP
threshold                       : null
comparison                      : <=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : development_validation_only (when a source exists)
derived before frozen access    : True
frozen access required          : False
```

**Definition.** absolute event timing error between a predicted event's reference frame and its matched ground-truth contact instant, over MATCHED pairs only

**Numerator.** not a ratio - a distribution of |predicted_frame - truth_frame| over matched pairs

**Denominator.** matched pairs; unmatched predictions have no referent and are excluded rather than counted as zero error or as the tolerance

**Positive class.** ground-truth CONTACT

**Ambiguous ground truth.** excluded - an unresolved instant has no reference time

**Ambiguous prediction.** excluded, because an AMBIGUOUS event claims no instant

**Unavailable prediction.** excluded

**Evaluation method.** median and tail-percentile absolute frame error over matched pairs, with the annotation tolerance published beside it; early and late rates reported separately because a systematic offset is correctable and jitter is not

**Threshold source.** NONE. This repository contains no approved contact-accuracy requirement and no documented product constraint on contact accuracy. An audit of every prior decision lock found contact accuracy recorded as NOT_MEASURED throughout.

**Derivation.** BLOCKED BY A MISSING ANNOTATION PROTOCOL. This dimension needs TWO numbers and neither is available. (1) The matching tolerance that decides TP from FP: it must dominate the annotation's own temporal precision, and no annotation protocol exists to state that precision, so any tolerance chosen now could be tighter than the annotation and would measure the annotation rather than the model. (2) The acceptance bar on the error itself, which is a product statement. Frame-level agreement is explicitly NOT an acceptable substitute.

**Rationale.** an event at the wrong time is not a usable event, however correct its existence
**Sub-criteria.** `{"matching_tolerance_frames": null, "matching_tolerance_state": "UNDERIVABLE_WITHOUT_AN_ANNOTATION_PROTOCOL"}`

### `clip_generalization`

```
required                        : True
evaluation unit                 : CLIP, with per-clip event-level metrics inside each clip
threshold                       : null
comparison                      : >=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : development_validation_only (when a source exists)
derived before frozen access    : True
frozen access required          : False
```

**Definition.** whether performance holds ACROSS clips rather than being carried by one: the number of frozen clips carrying each class, the worst-clip precision and recall, the spread across clips, and the largest share of positives any single clip contributes

**Numerator.** per-clip event-level TP

**Denominator.** per-clip event-level TP + FP for precision, TP + FN for recall

**Positive class.** ground-truth CONTACT

**Ambiguous ground truth.** excluded per clip, exactly as in precision and recall

**Ambiguous prediction.** excluded per clip

**Unavailable prediction.** excluded per clip

**Evaluation method.** per-clip metrics ALWAYS reported; a pooled score is never accepted as generalization evidence. Uncertainty by resampling CLIPS, never packets or frames; with too few clips report GENERALIZATION_STATUS = LIMITED rather than an interval that pretends to prove breadth

**Threshold source.** NONE. This repository contains no approved contact-accuracy requirement and no documented product constraint on contact accuracy. An audit of every prior decision lock found contact accuracy recorded as NOT_MEASURED throughout.

**Derivation.** NONE YET. The minimum clip count is a product statement about the range of conditions the feature must survive. Note the structural fact recorded in the audit: only 2 clips are eligible for a frozen test once selection history is respected.

**Rationale.** a pooled metric carried by one clip is one observation


### `sample_adequacy`

```
required                        : True
evaluation unit                 : PHYSICAL_EVENT_GROUP
threshold                       : null
comparison                      : >=
threshold origin                : REQUIRES_PRODUCT_OWNER_APPROVAL
threshold source split          : not applicable - a dataset property, not a split-derived statistic
derived before frozen access    : True
frozen access required          : False
```

**Definition.** whether the frozen corpus is large and balanced enough for the measured numbers to mean anything: labelled events per class, clip count, independent reviewer count, and adjudication completeness

**Numerator.** settled labelled event groups per class

**Denominator.** not a ratio - absolute minimums per class, plus structural requirements

**Positive class.** ground-truth CONTACT

**Ambiguous ground truth.** UNCERTAIN events count toward neither class minimum and are reported separately

**Ambiguous prediction.** not applicable - this dimension describes the dataset, not the predictions

**Unavailable prediction.** not applicable

**Evaluation method.** every sub-criterion evaluated independently and reported; ALL must hold

**Threshold source.** PARTIAL. The STRUCTURAL half is a pre-existing approved requirement stated by the promotion brief itself: at least two independent reviewers and completed adjudication. The NUMERIC half - minimum labelled events per class and minimum clips - has no approved source.

**Derivation.** the structural sub-criteria are taken from the brief and are recorded as satisfied or not; the numeric minimums require a product owner. A power calculation cannot substitute, because it needs an assumed effect size that is itself a product statement.

**Rationale.** this dimension is what stops a strong point estimate from a tiny frozen test producing a promotion
**Sub-criteria.** `{"at_least_two_independent_reviewers": {"threshold": 2, "comparison": ">=", "threshold_origin": "PRE_EXISTING_APPROVED_REQUIREMENT", "source": "the promotion brief: agreement is NOT_MEASURED unless real independent reviewer labels exist", "measured": 0, "satisfied": false}, "adjudication_complete": {"threshold": true, "comparison": "==", "threshold_origin": "PRE_EXISTING_APPROVED_REQUIREMENT", "source": "the promotion brief", "measured": false, "satisfied": false}, "minimum_labelled_events_per_class": {"threshold": null, "comparison": ">=", "threshold_origin": "REQUIRES_PRODUCT_OWNER_APPROVAL", "candidate_threshold": 60, "measured": {"CONTACT": 0, "NO_CONTACT": 0, "UNCERTAIN": 0, "UNRESOLVED_CONFLICTING_LABELS": 0}, "satisfied": false}}`

### `frozen_integrity`

```
required                        : True
evaluation unit                 : THE EVALUATION ITSELF
threshold                       : "PASS"
comparison                      : ==
threshold origin                : PRE_EXISTING_APPROVED_REQUIREMENT
threshold source split          : not applicable
derived before frozen access    : True
frozen access required          : False
```

**Definition.** whether the frozen evaluation was conducted under conditions that make its result a held-out measurement: budget unspent before the run, policy locked first, every pinned digest unchanged, no pre-existing frozen artefact, no frozen-derived threshold, and no frozen clip present in the selection history of the layers being measured

**Numerator.** not a ratio - a conjunction of structural conditions

**Denominator.** not applicable

**Positive class.** not applicable

**Ambiguous ground truth.** not applicable

**Ambiguous prediction.** not applicable

**Unavailable prediction.** not applicable

**Evaluation method.** frozen_integrity_audit(); every condition must hold, and a failure leaves the access budget UNSPENT

**Threshold source.** the promotion brief: FROZEN_INTEGRITY must be PASS for promotion. This is a structural requirement, not a tunable bar, so declaring it here invents nothing.

**Derivation.** stated requirement, adopted verbatim. There is no version of this dimension with a weaker threshold.

**Rationale.** the only dimension whose threshold needs no owner, because a contaminated measurement has no value at any accuracy level


## Completeness problems, which are why this policy cannot be locked

- dimension 'ambiguity_rate' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- dimension 'clip_generalization' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- dimension 'decision_coverage' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- dimension 'f1' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- dimension 'precision' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- dimension 'recall' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- dimension 'sample_adequacy' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- dimension 'timing_accuracy' has threshold_origin 'REQUIRES_PRODUCT_OWNER_APPROVAL', which names no data and no authority
- required dimension 'ambiguity_rate' has a NULL threshold, so promotion on it is impossible
- required dimension 'clip_generalization' has a NULL threshold, so promotion on it is impossible
- required dimension 'decision_coverage' has a NULL threshold, so promotion on it is impossible
- required dimension 'f1' has a NULL threshold, so promotion on it is impossible
- required dimension 'precision' has a NULL threshold, so promotion on it is impossible
- required dimension 'recall' has a NULL threshold, so promotion on it is impossible
- required dimension 'sample_adequacy' has a NULL threshold, so promotion on it is impossible
- required dimension 'timing_accuracy' has a NULL threshold, so promotion on it is impossible

## What has to happen to make this policy lockable

1. A product owner approves a numeric threshold for each of the eight accuracy dimensions. The
   candidate values above are carried with provenance so approval is a one-step change; this
   workflow will not self-approve them.
2. An annotation protocol is written that **states the temporal precision it supports**. Only
   then can `timing_accuracy.matching_tolerance_frames` be set to a value guaranteed to dominate
   the annotation's own precision.
3. The corpus prerequisites in `CONTACT_PROMOTION_DATA_AUDIT.md` are satisfied.
4. Re-run `--policy --lock`. The lock refuses until `validate_contact_promotion_policy` returns
   zero problems.
