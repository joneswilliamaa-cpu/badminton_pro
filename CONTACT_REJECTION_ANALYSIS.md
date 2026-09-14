# CONTACT_REJECTION_ANALYSIS

Why the automatic promotion decision is `REFUSED`, what each blocker actually is, and the exact
order in which they must be cleared.

```
decision                 : REFUSED
reason codes             : 10
failed dimensions        : ['frozen_integrity']
not measured dimensions  : ['ambiguity_rate', 'clip_generalization', 'decision_coverage', 'f1',
                            'precision', 'recall', 'sample_adequacy', 'timing_accuracy']
frozen access count      : 0  (budget intact)
override available       : false
```

`REFUSED` rather than `NOT_PROMOTED` because frozen integrity did not pass. Nothing was measured,
so there is no measurement to have fallen short of a bar. The distinction matters: `NOT_PROMOTED`
would imply the system was tested and found wanting.

---

## Blocker 1 — the frozen test is contaminated by selection history

**This is the finding that would have invalidated the evaluation even with a complete policy and
a full set of labels.**

```
frozen test clips                        : ['video1_kff', 'video2_edwin']
clips used to SELECT the operating point : ['video1_kff', 'video2_edwin']
contaminated frozen clips                : ['video1_kff', 'video2_edwin']
```

`CONTACT_DETECTION_MODEL.json` records `selection_split = "development (clip-disjoint)"` with
`split.development = ["video2_edwin", "video1_kff"]`, and **all nine** of its calibrated
parameters carry `"split": "development"`:

```
pre_frames/post_frames, max_gap_frames, proximity.threshold,
trajectory.direction_change_threshold, trajectory.speed_change_threshold,
confounder_guard.containment_min, confounder_guard.max_relative_motion_norm,
dedup.window_frames, dedup.max_group_frames
```

The segmentation layer inherits this transitively: its `max_gap_frames = 6` is
`pre 3 + post 3`, and `max_event_duration_frames = 13` is `pre 3 + 1 + post 3 + max_gap 6`. Both
are therefore functions of numbers fitted on `video1_kff` and `video2_edwin`.

`CONTACT_SPLIT_MANIFEST.json` then designates those same two clips as the frozen test.

**Every calibrated parameter in the contact pipeline traces back to the two clips that were
subsequently designated as the held-out set.** Opening that frozen test would measure the
operating point on its own fitting data. The result would be optimistically biased and would not
be a held-out measurement, at any accuracy level.

The split is clip-disjoint, and that is exactly why this is worth stating plainly: clip
disjointness was satisfied and was not sufficient. Disjointness only says the frozen clips are
absent from the *other half of this split*. It says nothing about whether they were used to
**choose** the thing being measured.

### A second split definition disagrees with the first

```
outputs/contact_detection/keys/packet_key.json
  night_portrait -> frozen_test    video1_kff  -> development
  video5_lindan  -> frozen_test    video2_edwin -> development
  video3_usopen  -> validation     video4_allindia -> validation

CONTACT_SPLIT_MANIFEST.json
  development : night_portrait, video3_usopen, video4_allindia, video5_lindan
  frozen_test : video1_kff, video2_edwin

packets where the two definitions disagree : 66 of 66
```

The two definitions are essentially inverted. Two split definitions for one corpus are two
different held-out sets, and exactly one may be pinned by a lock. The one that must be pinned is
the one free of selection history.

### What a valid frozen split would look like

```
eligibility rule : a clip may serve in the frozen test only if it was used neither to select
                   nor to validate any calibrated parameter of the layers under evaluation
eligible clips   : ['night_portrait', 'video5_lindan']
eligible count   : 2
```

Only two clips qualify, and `night_portrait` contributes a single packet. That is below any
reasonable clip-generalization minimum. **The corpus cannot currently support a valid frozen
test at all**, independent of labelling.

This is not repaired here. The brief forbids modifying the frozen split after a policy is locked;
no policy is locked, so the split *may* be corrected — but a correction must be adopted
deliberately, before labelling and before locking, not chosen by the workflow that will be
measured by it.

---

## Blocker 2 — no labels, and no independent reviewers

```
settled labels (packets)   : 0
labelled event groups      : 0
CONTACT / NO_CONTACT / UNCERTAIN : 0 / 0 / 0
registered reviewers       : 0
independent reviewers with annotations : 0
MULTI_REVIEWER_AGREEMENT   : NOT_MEASURED
ADJUDICATION               : NOT_APPLICABLE
labels invented by this workflow    : 0
agreement fabricated by this workflow : false
```

Eight of the nine required dimensions are `NOT_MEASURED` as a direct consequence. None is zero.

The reviewer registry is empty by design: `validate_annotation` rejects an unregistered
`reviewer_id`, which structurally prevents an automated process from writing labels. That gate is
the reason no label was invented here — a mechanism rather than a promise.

---

## Blocker 3 — no promotion policy can be locked

```
policy_state                    : DRAFT
complete (lockable)             : false
completeness problems           : 16
declared dimensions             : 9 of 9
required dimensions missing     : none
required dimensions with a null threshold : 8
```

The **omission** failure that voided the previous policy is fixed: all nine dimensions are now
declared, `decision_coverage` and `frozen_integrity` included, each with a full metric
specification — definition, unit, numerator, denominator, positive class, and the treatment of
ambiguous ground truth, ambiguous predictions and unavailable predictions.

What remains is an **authority** failure, not an omission. A threshold is a statement about what
is good enough, and the permitted sources are development data, validation data, a pre-existing
**approved** requirement, or a documented product constraint. For contact accuracy this
repository has none of them:

- the only candidate numbers live in a block whose own `source` field reads
  *"PROPOSED … NOT used to promote anything now"*, which makes them explicitly **not** an
  approved requirement;
- no documented product constraint on contact accuracy exists;
- development data cannot supply the bar. Development data says what the system **does**. A
  threshold says what it **must achieve**. Deriving the second from the first guarantees a pass.

So the eight accuracy thresholds are null, with origin `REQUIRES_PRODUCT_OWNER_APPROVAL`, and the
disclaimed numbers are carried as `candidate_threshold` with their provenance and digest — visible
enough to approve in one step, and clearly not adopted.

`frozen_integrity` is the one dimension with a real threshold (`== PASS`), because the brief
states it as a structural requirement rather than a tunable bar. There is no version of it with a
weaker value.

### The timing dimension has a second, independent blocker

```
matching_tolerance_frames : null
state                     : UNDERIVABLE_WITHOUT_AN_ANNOTATION_PROTOCOL
annotation protocol       : absent
```

`timing_accuracy` needs **two** numbers and neither is available:

1. the **matching tolerance** that separates a true positive from a false positive. It must
   dominate the annotation's own temporal precision, and no annotation protocol exists to state
   that precision. A tolerance tighter than the annotation would measure the annotation, not the
   model.
2. the **acceptance bar** on the error itself, which is a product statement.

Frame-level agreement is explicitly not an acceptable substitute: a layer can agree with the
ground truth on most frames while placing every event boundary wrongly.

---

## Why the decision is REFUSED and not NOT_PROMOTED

The decision function evaluates in a fixed order:

```
frozen integrity FAILED          -> REFUSED
any required metric NOT_MEASURED -> NOT_PROMOTED
any required criterion FAILED    -> NOT_PROMOTED
all required criteria PASS       -> PROMOTED
```

Frozen integrity failed, so the outcome is `REFUSED`. Both outcomes keep the layers disabled; the
difference is what they claim. `NOT_PROMOTED` says *we measured and it did not clear the bar*.
`REFUSED` says *the conditions for a trustworthy measurement were not met, so nothing was
measured*. Only the second is true here.

Every non-passing dimension is still published, so the ordering names the first blocker without
hiding the other eight.

---

## The order in which the blockers must be cleared

The order is forced by the pipeline, not chosen for convenience.

**1. Fix the split.** Adopt a frozen test whose clips appear in no layer's selection or
validation history. With the current six clips that means collecting more footage:
`night_portrait` and `video5_lindan` alone cannot support a frozen test. Reconcile the two split
definitions so exactly one exists.

**2. Write an annotation protocol that declares its own temporal precision.** Without it the
matching tolerance is not derivable, and precision and recall have no definition of a match.

**3. Get a product owner to approve the eight accuracy thresholds.** Before any labelling, and
therefore before any measurement. The candidates are already recorded with provenance.

**4. Register at least two independent human reviewers and annotate the 45 event groups** — not
the 66 packets. Adjudicate the disagreements.

**5. Fix `thin()` in `scripts/make_contact_packets.py`** to enforce minimum spacing across
strata before extending the corpus. Fifteen event groups currently hold the same incident as both
a model hit and a model miss.

**6. Re-run `--audit --policy --lock`.** The lock refuses until
`validate_contact_promotion_policy` returns zero problems and the corpus audit reports
`LABEL_EVIDENCE = SUFFICIENT`.

**7. Re-run `--integrity`, then `--frozen` exactly once.** The budget is intact: `access_count`
is 0 and has never been anything else, so the first look is still available.

Steps 1 to 3 must all precede step 4, and step 4 must precede step 7. Any other order writes a
threshold or a split after seeing something it should not have seen.

---

## What this rejection does *not* say

- It does not say the contact layers are broken. Engineering correctness is measured and passing:
  A ≡ B byte-identical, 300-frame fixture identical, determinism PASS, 54,000-frame soak PASS
  with 0.246 MB drift, checkpoints unmoved.
- It does not say contact accuracy is poor. Contact accuracy is **NOT_MEASURED**.
- It does not say the corpus is worthless. It says the corpus cannot currently support a *frozen*
  test, and that the 45 event groups remain a usable development and validation set.
