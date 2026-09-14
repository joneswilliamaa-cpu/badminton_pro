# Contact / Rally / Attribution / Shot — ground-truth evaluation

```
OVERALL: REFUSED_INSUFFICIENT_EVIDENCE
FROZEN:  NOT OPENED — budget 0/1 spent, 1 remaining
```

The workflow ran every stage in order and refused before the frozen evaluation. **That is
the correct outcome, not a failure of the implementation.** Two inputs are missing and
neither is producible by code: human labels, and an authority to say what passing means.

---

## 1. Production decision

| layer | state | accuracy |
|---|---|---|
| `CONTACT` | `REFUSED_INSUFFICIENT_EVIDENCE` | `NOT_MEASURED` |
| `RALLY` | `REFUSED_INSUFFICIENT_EVIDENCE` | `NOT_MEASURED` |
| `PLAYER_RACKET_ATTRIBUTION` | `REFUSED_INSUFFICIENT_EVIDENCE` | `NOT_MEASURED` |
| `CONTACT_EVENT_ATTRIBUTION` | `REFUSED_INSUFFICIENT_EVIDENCE` | `NOT_MEASURED` |
| `SHOT_CLASSIFICATION` | `REFUSED_INSUFFICIENT_EVIDENCE` | `NOT_MEASURED` |
| `PLAYER_PERFORMANCE` | `REFUSED_INSUFFICIENT_EVIDENCE` | `NOT_MEASURED` |
| `MATCH_ANALYTICS` | `REFUSED_INSUFFICIENT_EVIDENCE` | `NOT_MEASURED` |

No layer is promoted, none is `NOT_PROMOTED`, and none is `VALIDATED`. `NOT_PROMOTED` would
mean an evaluation ran against declared criteria and fell short; no evaluation ran.

## 2. Corpus

| | |
|---|---|
| registered candidates | 848 |
| previously registered, selection-independent | 848 |
| **distinct sessions among candidates** | **1** — `['video_based_frame_level_badminton_dataset']` |
| already-used clips (leakage comparison set) | 7 |
| registered before inspection | 848 |
| pre-registration violations | 0 |
| physical events annotated | **0** |
| candidate events awaiting review | 45 |

**The session count is the structural finding.** 848 clips cut from one published research
dataset are **one** session, not 848: they share capture conditions, players and venue.
Counting them as independent sessions would manufacture diversity that does not exist, and a
session-disjoint three-way split needs at least three.

## 3. Review

| | |
|---|---|
| independent human reviewers | **0** |
| inter-reviewer agreement | `NOT_MEASURED` |
| adjudicated events | 0 (queued 0) |
| adjudication state | `NOT_APPLICABLE` |

Agreement is `NOT_MEASURED` because it needs two independent humans and there are none.
Adjudication is `NOT_APPLICABLE` because there are no disagreements to resolve — which is a
different fact from having resolved them all.

**This implementation did not register itself as a reviewer.** Agreement between two
instances of one process measures nothing, and a model's reading of footage is precisely the
prediction the evaluation exists to test.

## 4. Label contamination

| check | state |
|---|---|
| `labels_created_without_model_predictions` | `UNVERIFIED` |
| `reviewers_did_not_see_model_output` | `UNVERIFIED` |
| `adjudicators_did_not_use_model_output` | `UNVERIFIED` |
| `labels_not_generated_by_the_pipeline` | `UNVERIFIED` |
| `labels_not_copied_from_model_output` | `UNVERIFIED` |
| `no_frozen_label_influenced_parameter_selection` | `UNVERIFIED` |

Every check is `UNVERIFIED` because there are no labels and no process asserting how they
were made. **`UNVERIFIED` blocks use as ground truth exactly as `FAIL` does**: nobody
asserting that reviewers were blind is not the same as their having been blind.

## 5. Leakage

| severity | count |
|---|---|
| BLOCKING | 0 |
| NON_BLOCKING | 0 |
| INFO | 3392 |
| UNVERIFIED | 2544 |

- comparison actually performed: **True**
- independent: **False**
- unverified methods: `['PERCEPTUAL_OVERLAP', 'PIXEL_OVERLAP', 'TEMPORAL_OVERLAP']`

Zero blocking findings — no byte, session, filename or selection-history overlap with the
already-used clips. But **independence is still `False`**, because pixel, perceptual and
temporal overlap cannot be checked without decoding every candidate against every comparison
clip. A method that did not run cannot support a claim of independence, and differing
filenames are not evidence of anything.

## 6. Selection provenance

| method | contaminated clips |
|---|---|
| first node only | `[]` |
| **transitive** | `['video1_kff', 'video2_edwin', 'video4_allindia', 'video5', 'video6']` |

a first-node audit asks only which clips a parameter was directly selected against, and every parameter above was DECLARED rather than selected, so it reports none. Resolved through the detectors those parameters consume, most of the corpus is implicated.

## 7. Split

**Status: `REFUSED` — no manifest was written.**

1. **SELECTION_CONTAMINATION** — 5 clip(s) are contaminated through transitive parameter provenance
2. **INSUFFICIENT_REVIEWERS** — 0 independent human reviewers; two are required before any label is ground truth
3. **NO_GROUND_TRUTH_EVENTS** — no adjudicated physical events exist to split
4. **ADEQUACY_POLICY_NOT_LOCKED** — no authority has declared minimum evidence requirements
5. **INSUFFICIENT_INDEPENDENT_SESSIONS** — 1 uncontaminated session(s); splits are session-disjoint so three are required

A frozen split with too few events is worse than none: it looks like an evaluation and
cannot support one. Corpus adequacy: `False`, policy locked
`False`.

## 8. Policy

**Status: `REFUSED_NOT_LOCKED`** · authority: `None`

Missing dimensions: `null`

Thresholds must come from a named human authority or an approved policy document. This
implementation is not an authority: a threshold it chose, after seeing what the system
scores, would be a description of the result rather than a criterion for it.

## 9. Lock

**State: `INCOMPLETE`** — missing `['dataset_digest', 'split_manifest_digest', 'annotation_digest', 'threshold_digest', 'evaluation_policy_digest']`

Each absence has a cause: `{"dataset_digest": "no annotated dataset exists", "annotation_digest": "no annotations exist", "split_manifest_digest": "the split was refused", "threshold_digest": "no authority has declared thresholds", "evaluation_policy_digest": "no policy is locked"}`

## 10. Frozen evaluation

**`REFUSED`** · failed preconditions:
`['annotation_independent', 'lock_valid', 'policy_locked', 'provenance_clean', 'split_valid']`

| | |
|---|---|
| budget spent | 0 / 1 |
| remaining | 1 |
| refusals recorded | 4 |

**The refusal cost nothing.** Preconditions are checked before the budget, so a run that
never read the frozen data has not spent the single look. There is no `--force`, `--override`
or `--rerun`: those flags do not exist rather than being rejected.

## 11. Accuracy

| domain | precision | recall | F1 | other |
|---|---|---|---|---|
| CONTACT | `NOT_MEASURED` | `NOT_MEASURED` | `NOT_MEASURED` | timing `NOT_MEASURED` |
| RALLY | `NOT_MEASURED` | `NOT_MEASURED` | `NOT_MEASURED` | boundary error `NOT_MEASURED` |
| ATTRIBUTION | — | — | — | accuracy `NOT_MEASURED`, false-attribution rate `NOT_MEASURED` |
| SHOT | — | — | macro-F1 `NOT_MEASURED` | per-class `NOT_MEASURED` |

Not one of these is an estimate, a placeholder or a proxy. The evaluators that would produce
them are implemented and tested against synthetic fixtures with known answers — they have
nothing to run on.

## 12. What the evaluators do when evidence exists

Verified on fixtures, so the machinery is known to work rather than hoped to:

- **one-to-one matching** — ten model detections of one physical contact earn **one** true
  positive and nine false positives, not ten true positives
- **tolerance is mandatory** — matching raises without a declared tolerance, so one can never
  be back-filled from model behaviour
- **ambiguity is excluded and counted**, never forced into a decision
- **attribution separates detection from identity** — a correctly detected event attributed
  to the wrong player is a false attribution, never a partial success
- **shot classes below minimum support are `NOT_MEASURED`**, never scored
- **bootstrap resamples clips, not events**, because events within a clip are correlated

## 13. Tests

`before 2058 · new 75 · after 2133 ·
failures 0` across 36 modules. No existing test modified or
weakened.

Two defects in this workflow were found by running it and are fixed with regression tests:
an empty leakage audit reported `independent: True`, and every clip declaring
`SELECTION_HISTORY_INDEPENDENT` was flagged as contaminated — 848 false blockers that buried
the real ones.

## 14. Exact next action

**The binding blocker is zero independent human reviewers.** Everything downstream of
annotation is built, tested and waiting.

1. register two genuinely independent human reviewers (distinct identity keys)
2. have them label blind against the four protocols already written
3. adjudicate disagreements with a third reviewer
4. obtain a named authority to declare the thresholds and tolerances in EVALUATION_POLICY.json
5. acquire footage from at least three distinct SESSIONS - the 848 independent clips resolve to one, and a session-disjoint three-way split needs three

The session requirement is the one that needs planning rather than effort: the independent
footage this repository holds is a single source, and no amount of annotation turns one
session into three.

## 15. What must not happen next

The LLM analysis layer consumes the **final evidence contract** from this cycle. That
contract currently says every analytic is `NOT_MEASURED`, and the layer is built to report
exactly that. Promoting it now would put a fluent explanation on top of measurements nobody
has checked — which is the failure mode the whole stack has been built to refuse.
