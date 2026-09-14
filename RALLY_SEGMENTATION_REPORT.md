# Rally Segmentation — Production Report

```
RALLY_SEGMENTATION:
    READY_FOR_MEASUREMENT
    DO_NOT_SHIP_ENABLED

PROMOTION:
    REFUSED_NOT_LOCKED
```

`READY_FOR_MEASUREMENT` means the engineering mechanism is ready to be measured against
ground truth. It does not mean the boundaries are correct. **A structurally correct state
machine is not evidence that rally boundaries are correct**, and nothing in this report is
an accuracy claim.

`REFUSED_NOT_LOCKED` rather than `NOT_PROMOTED`, because no valid promotion decision was
attempted — there is nothing to have failed.

---

## 1. Tests

| | Modules | Passed | Failed |
|---|---|---|---|
| Before | 30 | 1476 | 0 |
| After | 31 | 1588 | 0 |
| New | +1 | +112 | 0 |

Existing tests modified: **0**. Existing tests weakened: **0**.

## 2. Disabled compatibility

The block ships `enabled: false`, `mode: experimental`, `action: observe`,
`evidence_mode: OBSERVATIONAL`, and all five calibrated values `null`. An absent block and a
disabled block resolve to identical configuration, and the layer is not constructed at all
when disabled — no key reaches any record.

## 3. Observe-mode compatibility (ARM A/B/C)

| Clip | Frames | A ≡ B | Existing fields changed | Extra system keys | Rally candidates |
|---|---|---|---|---|---|
| `video1_kff` | 240 | True | 0 | ['rally'] | 4 |
| `video21_amateur` | 240 | True | 0 | ['rally'] | 3 |
| `video2_edwin` | 480 | True | 0 | ['rally'] | 3 |
| `video4_allindia` | 240 | True | 0 | ['rally'] | 1 |

**Verdict: `PASS`.** Upstream layers enabled to make this work:
`[]`.

Lifecycle states observed across all clips: `{'NO_RALLY': 259, 'RALLY_ACTIVE': 276, 'RALLY_AMBIGUOUS': 570, 'RALLY_CANDIDATE': 87, 'RALLY_ENDED': 8}`

> **This layer actually produces output.** Unlike shot feature extraction and shot
> classification — which read disabled layers and therefore emit UNAVAILABLE on every frame
> — every signal this layer needs is production-enabled. The candidate counts above are
> real. They are also, on their own, entirely uninformative about whether any boundary is in
> the right place.

## 4. Determinism

| Check | Identical |
|---|---|
| disabled record | True |
| steady rally, 60 frames | True |
| dropout and recovery | True |
| gap to close | True |
| camera cut sequence | True |
| rally ids over four cycles | True |
| closed rally records | True |
| stats block | True |
| out-of-order refusal | True |
| 60 fps sequence | True |

**Verdict: `PASS`.** Compared with `json.dumps` **without** `sort_keys`, so
key order is part of the check.

Rally ids are derived from `video_id | policy_version | start_frame | sequence` through
SHA-1. They depend on no counter object, no memory address, no wall clock and no dictionary
order, and the monotonic sequence means a closed rally's id can never be reissued.

## 5. Dataset audit

**No rally ground truth exists anywhere in this repository.**
0 files carry a rally/point/scoreboard annotation key. Detail in
`RALLY_SEGMENTATION_DATASET_AUDIT.md`.

## 6. Provenance

**5 of 7 existing pipeline clips are contaminated**
for this lineage — through *inherited* upstream parameters, not through anything this layer
selected. A provenance audit stopping at this layer's own configuration would have reported
zero. Detail in `RALLY_SEGMENTATION_PROVENANCE_AUDIT.md`.

## 7. Accuracy

`RALLY_BOUNDARY_ACCURACY: NOT_MEASURED`. Start/end precision and recall, boundary timing
error, interval IoU, over- and under-segmentation rates are all `NOT_MEASURED`. The metric
functions exist and are tested against synthetic intervals; they refuse to run against no
ground truth rather than returning a proxy.

**No matching tolerance was declared.** It has no default anywhere in the code — whether a
predicted start 0.4 s from the true start counts as correct is the parameter that decides
the verdict, and it must be locked by an authority before a frozen set is opened.

## 8. Performance

| Resolution | Observe (ms/frame) | Disabled (ms/frame) | Overhead (ms/frame) | VRAM Δ (MB) |
|---|---|---|---|---|
| 720p | 0.02285 | 0.00204 | 0.02082 | 0 |
| 1080p | 0.0231 | 0.00216 | 0.02094 | 0 |

NONE. The overhead is far inside frame-to-frame detector variance and this harness runs no detector, so no end-to-end speed difference is claimed in either direction.

the two rows differ only in coordinate magnitude. The segmenter consumes availability booleans, not pixels, so it is resolution-independent by construction; reporting a resolution-dependent cost it does not have would be inventing a number.

## 9. Soak test

| | |
|---|---|
| Frames | 54000 |
| Rallies opened / closed | 361 / 360 |
| Unique ids issued | 361 |
| Ids reused | **0** |
| Observations / capacity | 120 / 120 |
| Closed history / capacity | 32 / 32 |
| Duplicate frames | 0 |
| Out-of-order frames | 0 |
| Failures | 0 |
| RSS drift | 0.0 MB |
| RSS peak | 42.953 MB |
| Verdict | **PASS** |

### Memory scaling — the leak test, measured rather than asserted

| Frames | Drift (MB) | Rallies | Closed history |
|---|---|---|---|
| 54000 | 0.0 | 361 | 32 |
| 108000 | 0.0 | 721 | 32 |
| 216000 | 0.066 | 1441 | 32 |

**Bounded: True.** Four times the frames does not produce four
times the drift — rallies scale linearly while memory does not, which is what distinguishes
a working set from a leak.

> **A real unbounded buffer was found and fixed here.** The first soak showed 24.4 MB of
> drift. The observation buffer was correctly capped, but the per-rally *transition* list
> was not, and a transition record carries a full evidence-provenance block for its frame —
> a single 20,000-frame rally accumulated 20,000 of them. It is now bounded by
> `max_retained_transitions`, and dropped entries are **counted** in the closed record
> rather than silently discarded.

## 10. Failure injection

16 probes,
**16 safe,
0 unsafe**.
Verdict `PASS`.

All 8 attempted configuration escapes refused:
`True`.

## 11. Negative control

Football footage through ARM C: 240 records,
3 rally candidates,
forbidden keys `[]`,
**validated rally claims 0**. Verdict
`PASS`.

any validated rally, any badminton shot or hit claim, any point or winner, or any record whose validation_status is not NOT_VALIDATED. A RALLY_CANDIDATE on football footage is NOT itself a failure - the status asserts temporal coherence of the available signals, not that badminton occurred - but the count is reported so the distinction stays visible rather than being quietly reassuring.

### The control passes, and it also exposes the layer's real limit

| Clip | Frames | Shuttle detected | Court valid | 2+ players | Mean evidence | Rally candidates |
|---|---|---|---|---|---|---|
| `video1_kff` | 240 | 39 (16%) | 6 (2%) | 238 | 0.4881 | 4 |
| `video21_amateur` | 240 | 21 (9%) | 3 (1%) | 208 | 0.4092 | 3 |
| `video2_edwin` | 480 | 150 (31%) | 480 (100%) | 477 | 0.5629 | 3 |
| `video4_allindia` | 240 | 158 (66%) | 240 (100%) | 238 | 0.7706 | 1 |

**The football clip produced the same number of rally candidates as a real badminton
clip.** That is not a control failure — no validated rally, no shot claim, no point, and
every record `NOT_VALIDATED` — but it is the most important limitation in this report, and
it is measured rather than argued:

- The shuttle detector **false-fires on football**: 21 of
  240 frames carry a "shuttle".
- Players are abundant on a football pitch, so the two player signals stay true.
- **The court signal does not rescue it either.** Court validity looks like the obvious
  discriminator, and on two clips it is: 480/480
  and 240/240
  frames valid, versus 3/240
  on football. But `video1_kff` is real 1080p broadcast badminton and its court is valid on
  only 6/240 frames
  — **a lower rate than the football clip**. A discriminator that ranks a real badminton
  broadcast below football is not a discriminator, and court validity is in any case one
  supporting signal of five and is not required to open a rally.

**What this means:** the layer segments *temporally coherent periods of shuttle-and-player
activity*. It does not detect badminton, and no signal currently available to it does. Any consumer treating a `RALLY_CANDIDATE` as
evidence that badminton is being played would be wrong, and that is precisely why the
status is `RALLY_CANDIDATE` and never a confirmation.

## 12. Frozen evaluation

| | |
|---|---|
| Lock state | `INCOMPLETE` |
| Missing lock fields | `['dataset_digest', 'split_manifest', 'matching_tolerance_seconds', 'acceptance_criteria']` |
| Budget | 1 |
| Accesses spent | **0** |

The open was attempted and refused on an incomplete lock. A refused attempt records a
refusal and spends nothing.

## 13. Promotion blockers

**12 of 14 requirements missing**,
2 satisfied
(`negative_control_behaviour`, `transitive_selection_provenance_audit`).

- annotation_unit_is_rally_interval
- authoritative_acceptance_criteria
- evaluation_lock_complete
- frozen_access_count_exactly_one
- frozen_split_independent_of_selection_history
- independent_reviewer_agreement
- independent_validation_split
- leakage_clean_dataset
- matching_tolerance_declared
- rally_ground_truth_exists
- session_disjoint_development_split
- upstream_dependency_requirements

## 14. Next required action

**annotate rally intervals - no rally ground truth exists anywhere in this repository.**

Rally intervals must be annotated on real match footage by two independent reviewers, and an
authority must declare the boundary matching tolerance. Neither is unblocked by more
footage or more engineering.

---

## Hard constraints — verification

| Constraint | Status |
|---|---|
| No disabled upstream layer enabled | ✓ `[]` |
| `shuttle.threshold` still 0.55 | ✓ asserted by test |
| Detector checkpoints unmodified | ✓ none touched |
| Existing tests unweakened | ✓ 0 modified |
| No synthetic accuracy | ✓ `NOT_MEASURED` throughout |
| No proxy accuracy from shuttle visibility | ✓ metrics refuse without truth intervals |
| Contact candidates not treated as validated | ✓ evidence class |
| Disabled contact layer not read as "no contact" | ✓ `UNAVAILABLE` ≠ `MISSING` |
| No point, winner, score or shot count emitted | ✓ schema refuses the keys |
| A missing shuttle does not end a rally | ✓ drives `RALLY_AMBIGUOUS` |
| A closed rally cannot reopen | ✓ terminal state + monotonic sequence |
| Time-based bounds, not frame counts | ✓ 30/60 fps tested identical |
| No invented matching tolerance | ✓ no default exists |
| Frozen budget preserved | ✓ 0 of 1 |
| All stateful buffers bounded | ✓ measured at 1x/2x/4x |
| No production fields changed in observe mode | ✓ 0 changed |
