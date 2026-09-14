# CONTACT_PROMOTION_REPORT

# PRODUCTION DECISION

```
CONTACT_EVENT_PROMOTION:    REFUSED
```

`REFUSED`, not `NOT_PROMOTED`: frozen integrity did not pass, so nothing was measured and there is
no measurement to have fallen short of a bar. The frozen test was **not opened** and its
single-look budget is intact — `access_count` is 0 and has never been anything else.

Attempting to generate an enabled contact configuration raises `ConfigError`. The production
configuration is byte-unchanged.

---

## 1. Policy completeness

```
policy_state                              : DRAFT
complete (lockable)                       : false
completeness problems                     : 16
declared dimensions                       : 9 of 9 required
required dimensions missing               : none
required dimensions with a null threshold : 8
evaluation unit                           : PHYSICAL_EVENT_GROUP
```

The **omission** failure that voided the previous policy is fixed. All nine dimensions are now
declared — `decision_coverage` and `frozen_integrity` included, the two the previous policy left
out entirely — each with a full metric specification: definition, evaluation unit, numerator,
denominator, positive class, and the treatment of ambiguous ground truth, ambiguous predictions
and unavailable predictions.

What remains is an **authority** failure, not an omission: eight of nine thresholds are null
because no source with authority to set them exists. See section 2.

`validate_contact_promotion_policy()` rejects a policy for any of: a missing dimension, a null
required threshold, a missing comparison operator, an unspecified numerator/denominator/ambiguity
handling, a threshold sourced from frozen data, a self-disclaiming phrase on a live threshold, a
dimension that needs frozen access to set its own bar, or a non-event evaluation unit. Only a
`LOCKED` policy may open the frozen evaluation.

## 2. Policy source audit

Permitted sources: development data, validation data, a pre-existing **approved** requirement, an
explicitly documented product constraint. Forbidden: frozen labels, frozen predictions, frozen
error analysis, frozen metric distributions.

For contact accuracy this repository has **none** of the permitted sources:

- the only candidate numbers sit in a block whose own `source` field reads *"PROPOSED … NOT used
  to promote anything now"* — explicitly not an approved requirement;
- no documented product constraint on contact accuracy exists;
- development data cannot supply a bar. It records what the system **does**; a threshold states
  what it **must achieve**. Deriving the second from the first guarantees a pass.

So the eight accuracy thresholds are null with origin `REQUIRES_PRODUCT_OWNER_APPROVAL`, and the
disclaimed numbers are carried as `candidate_threshold` with artefact, digest and the exact reason
they are not adopted. Approval is then a one-step change; self-approval would be the same act the
previous workflow correctly refused.

```
no_threshold_derived_from_frozen_data       : true
frozen_access_used_to_build_this_policy     : false
```

## 3. Locked dimensions and thresholds

```
LOCK_STATE                  : REFUSED_NOT_LOCKED
locked                      : false
frozen_evaluation_permitted : false
frozen_access_count_before  : 0
policy digest               : 893ac4abf470d4cf...
inputs digested             : 11
```

| dimension | required | comparison | threshold | origin |
|---|---|---|---|---|
| `precision` | yes | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `recall` | yes | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `f1` | yes | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `decision_coverage` | yes | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `ambiguity_rate` | yes | `<=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `timing_accuracy` | yes | `<=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `clip_generalization` | yes | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `sample_adequacy` | yes | `>=` | **null** | `REQUIRES_PRODUCT_OWNER_APPROVAL` |
| `frozen_integrity` | yes | `==` | **`PASS`** | `PRE_EXISTING_APPROVED_REQUIREMENT` |

`frozen_integrity` is the one dimension with a real threshold, because the brief states it as a
structural requirement rather than a tunable bar. There is no version of it with a weaker value,
so declaring it invents nothing.

The lock **refused**, and the refusal still records all 11 input digests — promotion policy,
development labels, validation labels, adjudicated labels, split definition, event grouping,
evaluation code, policy code, metric definitions, contact-candidate model artefact, temporal
segmentation artefact — so the exact inputs this refusal was computed against are reproducible.
`verify_lock` recomputes every one and reports per input which moved.

Invalidation rules recorded in the lock: changing a threshold, a metric definition, the split or
the event grouping invalidates it, and a changed policy requires a new lock and must not reuse any
frozen result obtained under the old one.

## 4. Frozen integrity

```
FROZEN_INTEGRITY : FAILED
checks run       : 14   passed: 3   failed: 6   not measured: 5
```

| check | result |
|---|---|
| frozen access count == 0 before opening | PASS |
| all access logs agree | PASS |
| a decision lock exists | **FAILED** |
| the policy state is LOCKED | **FAILED** |
| policy completeness passes | **FAILED** |
| no required dimension has a null threshold | **FAILED** |
| no frozen-derived threshold appears in the policy | NOT_MEASURED (no locked policy to check) |
| frozen split digest matches the registered digest | NOT_MEASURED (nothing registered) |
| frozen labels digest matches the registered digest | NOT_MEASURED (nothing registered) |
| frozen event grouping digest matches the registered digest | NOT_MEASURED (nothing registered) |
| every other locked input is unmoved | NOT_MEASURED (nothing registered) |
| no frozen prediction or metric artefact already exists | PASS |
| the frozen split is free of selection history | **FAILED** |
| settled ground-truth labels exist to evaluate against | **FAILED** |

The four `NOT_MEASURED` entries are honest rather than convenient: with no lock there is no
*registered* digest, so reporting "the split digest does not match" would describe a mismatch that
did not happen. The missing lock is already a failed check of its own.

The audit runs **before** the frozen data is touched, which is the whole point of its position in
the pipeline: a refusal costs nothing.

### The finding that matters most

```
frozen test clips                        : ['video1_kff', 'video2_edwin']
clips used to SELECT the operating point : ['video1_kff', 'video2_edwin']
contaminated frozen clips                : ['video1_kff', 'video2_edwin']
eligible frozen clips                    : ['night_portrait', 'video5_lindan']  (2)
```

All nine calibrated contact-detection parameters were fitted on `video1_kff` and `video2_edwin`,
and the segmentation spans are derived from those numbers. Those two clips are the designated
frozen test. **The frozen test consists of the clips the operating point was fitted on.**

The split is clip-disjoint, and that is precisely why this deserves stating: disjointness was
satisfied and was not sufficient. It only says the frozen clips are absent from the other half of
*this* split; it says nothing about whether they were used to choose the thing being measured.

A second split definition also exists on disk (`packet_key.json`) and disagrees with the manifest
on **66 of 66 packets** — the two are essentially inverted. Two split definitions are two
different held-out sets; exactly one may be pinned, and it must be the one free of selection
history.

Full analysis: `CONTACT_REJECTION_ANALYSIS.md`.

## 5. Frozen access count

```
FROZEN_EVALUATION      : REFUSED_NOT_OPENED
access count before    : 0
access count after     : 0
budget unspent         : true
logs agree             : true
  CONTACT_FROZEN_ACCESS_LOG.json                                : 0
  outputs/contact_ground_truth/frozen_evaluation_access_log.json : 0
append only            : true
refusals recorded      : yes
```

There is **one** frozen test, so there is one budget. Two logs exist on disk for historical
reasons and the effective count is the **maximum** of both: if either records an access, the
budget is spent. A disagreement between them is an integrity failure, not something to average.

The refusal is appended to both logs. An unrecorded refusal is indistinguishable from a step
nobody ran. `open_frozen_evaluation_once` raises `FrozenAccessViolation` when the effective count
is already ≥ 1, and takes no bypass parameter.

## 6. Event-level dataset size

```
evaluation unit           : PHYSICAL_EVENT_GROUP
physical event groups     : 45
review packets            : 66
packets per group         : 1->30  2->10  3->4  4->1
groups with >1 packet     : 15
mixed-stratum groups      : 15
adjacent group pairs within the 13-frame grouping span : 0
labelled event groups     : 0
```

66 packets are 45 physical incidents. A packet-level count over-states the evidence by **46.7%**
and a packet-level interval is several times too narrow, so every quantity is per event group.

Fifteen groups are **mixed-stratum**: the same physical incident is present as both a model hit
and a model miss. Scored per packet, one incident would count as both.

```
CONTACT    : 0        NO_CONTACT : 0
UNCERTAIN  : 0        UNRESOLVED_CONFLICTING : 0
```

## 7. Number of clips

```
clips                                   : 6
clips containing NO_CONTACT events      : none
max fraction of positives from one clip : null (no positives)
clips eligible for a frozen test        : 2
```

Per clip: `video5_lindan` 13 groups, `video2_edwin` 12, `video4_allindia` 10, `video1_kff` 8,
`night_portrait` 1, `video3_usopen` 1. Two clips contribute a single event group each.

## 8-15. Frozen metrics

```
PRECISION             : NOT_MEASURED
RECALL                : NOT_MEASURED
F1                    : NOT_MEASURED
DECISION_COVERAGE     : NOT_MEASURED
AMBIGUITY_RATE        : NOT_MEASURED
TIMING_ACCURACY       : NOT_MEASURED
CLIP_GENERALIZATION   : NOT_MEASURED
GENERALIZATION_STATUS : NOT_MEASURED
SAMPLE_ADEQUACY       : NOT_MEASURED
FROZEN_INTEGRITY      : FAILED
TP / FP / FN          : NOT_MEASURED / NOT_MEASURED / NOT_MEASURED
```

None of these is zero. A precision of 0.0 against an empty ground truth would claim that every
prediction was wrong when no prediction was checked.

Uncertainty, when it becomes measurable, resamples **clips** and never packets or frames: events
within a clip share court, lighting, players, camera and detector failure modes, and several
packets can represent one event. With fewer than three clips carrying data the workflow reports
`GENERALIZATION_STATUS = LIMITED` rather than an interval presented as proof of breadth — verified
by test, on a fixture where the frozen evaluation really does open.

## 16-18. Criteria outcomes

```
passed        : []
failed        : ['frozen_integrity']
not measured  : ['ambiguity_rate', 'clip_generalization', 'decision_coverage', 'f1',
                 'precision', 'recall', 'sample_adequacy', 'timing_accuracy']
reason codes  : FROZEN_INTEGRITY_NOT_PASS
                METRIC_NOT_MEASURED::precision, ::recall, ::f1, ::decision_coverage,
                ::ambiguity_rate, ::timing_accuracy, ::clip_generalization, ::sample_adequacy
                CRITERION_FAILED::frozen_integrity
```

`NOT_MEASURED` is never converted to `PASS`. A dimension with a null threshold is also
`NOT_MEASURED` even when a measurement exists, because nothing can be shown to pass an undeclared
bar — verified by a test that feeds perfect metrics into the draft policy and still gets
`NOT_PROMOTED`.

## 19. Production configuration state

```
contact_detection          : enabled false, mode experimental, action observe
contact_event_segmentation : enabled false, mode experimental, action observe
shuttle threshold          : 0.55
racket_association         : false
player_racket_shuttle_association : false
shuttle_validity           : false
shuttle_temporal_filter    : false
matches required disabled state : true
production config digest unchanged : true
PRODUCTION_GATE            : CONFIG_ERROR_RAISED
```

Read from the **resolved** configuration, not the YAML text, so a value moved into a default
cannot pass a grep while changing behaviour.

`production_config_patch` raises `ConfigError` unless the decision is `PROMOTED`, the decision
reproduces its own digest, the policy is `LOCKED`, no locked parameter is null, and the parameters
do not name the frozen test as their source. On `PROMOTED` it returns a **separate** patch document
for deliberate application; it never edits the existing configuration.

Downstream state: `CONTACT_UNAVAILABLE`, not consumable. Consumers may infer neither `CONTACT` nor
`NO_CONTACT` nor `AMBIGUOUS` as validated truth. Player attribution, shot classification and
player-racket-shuttle association are all untouched and remain disabled.

## 20. Disabled compatibility

```
A (blocks absent) == B (blocks present, enabled false) : byte-identical on every clip, both layers
existing production fields changed                    : 0
C (observe) extra system keys                         : contact_candidate, contact_event only
300-frame regression fixture                          : 300 compared, IDENTICAL, 0 changed
no skipped or duplicate frames                        : true
detector checkpoints                                  : person / racket / shuttle / court unmoved
```

Clip roles: `video2_edwin` 720p, `video1_kff` 1080p, `video21_amateur` non-badminton negative
control.

## 21. Determinism

```
verdict                       : PASS
clips checked                 : 7
deterministic event ids       : true
records byte-identical on replay : true
```

## 22. Performance and memory

```
soak frames                : 54,000
RSS drift                  : 0.246 MB
observations held           : 5 / 64  (bounded)
active events               : 1 / 1   (bounded)
duplicate published peaks   : 0
events discarded on reset   : 0
NaN or Infinity found       : 0
held observations, first vs last quarter : 1.0 -> 1.0 (no growth with event count)
```

Stage cost, measured previously in fresh processes with repeats: 0.0159 ms/frame at both 720p and
1080p, peak VRAM identical between arms. No end-to-end change is claimed — the end-to-end deltas
are two orders of magnitude larger than the attributable stage cost and are dominated by GPU
variance.

`SAFETY_VERDICT: PASS`

## 23. Test counts

```
new module : src/tests/test_contact_promotion_policy.py   58 passed, 0 failed
full suite : 24 modules   1003 passed   0 failed
before     : 23 modules    945 passed   0 failed
```

+58 tests, 0 regressions. No existing test was modified or weakened.

All 30 required categories are covered, including: every promotion outcome reachable
(`PROMOTED`, `NOT_PROMOTED`, `REFUSED`); the frozen evaluation opening exactly once on a fixture
and raising on a second attempt; a threshold edit, a metric-definition edit, a split edit, a
grouping edit and an added label each invalidating the lock; a shared budget where log
disagreement is an integrity failure; `ConfigError` on every non-promoting state; a hand-edited
decision failing to reproduce its digest; and the absence of any override parameter in the module
or bypass flag in the driver.

## 24. Exact next action

**Get a product owner to approve the eight accuracy thresholds, and adopt a frozen split whose
clips appear in no layer's selection history.** Both must happen before any labelling.

In order, because the order is forced by the pipeline:

1. **Fix the split.** Adopt a frozen test free of selection history. With six clips only
   `night_portrait` and `video5_lindan` qualify, which is not enough — collect more footage.
   Reconcile the two conflicting split definitions so exactly one exists.
2. **Write an annotation protocol that declares its own temporal precision.** Until then
   `timing_accuracy.matching_tolerance_frames` is not derivable and a match has no definition.
3. **Approve the eight thresholds.** Candidates with provenance are in
   `CONTACT_PROMOTION_POLICY.json`.
4. **Register ≥2 independent human reviewers; annotate the 45 event groups**, not the 66 packets;
   adjudicate.
5. **Fix `thin()`** in `scripts/make_contact_packets.py` to enforce spacing across strata before
   extending the corpus.
6. **Re-run `--audit --policy --lock`.** The lock refuses until completeness returns zero problems
   and the audit reports `LABEL_EVIDENCE = SUFFICIENT`.
7. **Re-run `--integrity`, then `--frozen` once.** The budget is intact.

Any other order writes a threshold or a split after seeing something it should not have seen.

---

## Honesty statement

No label was invented. No reviewer agreement was fabricated. No threshold was derived from frozen
data — none was derived at all, because no source with authority to set one exists. The frozen
evaluation was not opened and was not re-run. The frozen split was not modified. No disabled layer
was enabled and the production configuration is byte-unchanged. `READY_FOR_PRODUCTION` is not
reported, because the automatic decision is not `PROMOTED`.

```
CONTACT_EVENT_PROMOTION: REFUSED
```
