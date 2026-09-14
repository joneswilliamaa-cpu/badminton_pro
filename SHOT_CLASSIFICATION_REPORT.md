# Shot Classification — Production Report

```
PRODUCTION DECISION

SHOT_CLASSIFICATION:
    READY_FOR_MEASUREMENT
    DO_NOT_SHIP_ENABLED

PROMOTION:
    REFUSED
```

`READY_FOR_MEASUREMENT` means the engineering mechanism is ready to be measured against
ground truth. It does not mean the classifier is validated. **A structurally safe classifier
is not automatically a correct classifier**, and nothing in this report is an accuracy claim.

---

## 1. Tests

| | Modules | Passed | Failed |
|---|---|---|---|
| Before | 29 | 1357 | 0 |
| After | 30 | 1476 | 0 |
| New | +1 | +119 | 0 |

The "before" row is derived from the measured totals minus this task's own module, not
recalled: 1476 total less 119 in `test_shot_classification.py`.

Existing tests modified: **0**. Existing tests weakened: **0**.

## 2. Disabled compatibility

`shot_classification` ships `enabled: false`, `mode: experimental`, `action: observe`,
`research_harness: false`, and every lock value `null`. When disabled, **no key is added to
any record** — the layer is not even constructed.

### 2.1 A conflict in the specification, and how it was resolved

Two requirements contradict each other directly:

- §1 requires `ConfigError` on **"enabled: true with experimental mode"**.
- §7 requires ARM C to run with **`enabled: true`, `mode: experimental`, `action: observe`**.

Taken literally, ARM C would be unimplementable. The resolution is a `research_harness`
flag, defaulting to `false`:

| Configuration | Outcome |
|---|---|
| `enabled: true`, experimental, `research_harness: false` | **ConfigError** (§1 honoured) |
| `enabled: true`, experimental, `research_harness: true` | permitted — this is ARM C (§7 honoured) |
| `mode: production` | ConfigError, always |
| `action: emit` | ConfigError, always |
| `inference_contract` anchored + enabled | ConfigError, always |

**`research_harness` is not a `force`, `override` or `bypass` flag.** It unlocks no
production behaviour: `emit` is still refused, `production` is still refused, the anchored
contracts are still refused, every record is still stamped `NOT_VALIDATED`, and the schema
still rejects any shot label. It selects the measurement arm — the only arm that exists —
and §5 of the brief explicitly contemplates one ("for research/measurement harnesses,
explicitly supplied experimental records may be processed, but output must remain
NOT_VALIDATED and cannot enter production fields").

A test asserts that no key named `force`, `override`, `bypass`, `ignore_failure`,
`promote_anyway` or `skip_validation` exists anywhere in this layer's configuration.

## 3. Observe-mode compatibility (ARM A/B/C)

| Pair | Clip | Frames | A ≡ B | Existing fields changed | Extra system keys |
|---|---|---|---|---|---|
| `upstream_shipped` | `video1_kff` | 120 | True | 0 | ['shot_classification'] |
| `upstream_shipped` | `video21_amateur` | 120 | True | 0 | ['shot_classification'] |
| `upstream_shipped` | `video2_edwin` | 240 | True | 0 | ['shot_classification'] |
| `upstream_shipped` | `video4_allindia` | 120 | True | 0 | ['shot_classification'] |
| `features_present` | `video1_kff` | 120 | True | 0 | ['shot_classification'] |
| `features_present` | `video21_amateur` | 120 | True | 0 | ['shot_classification'] |
| `features_present` | `video2_edwin` | 240 | True | 0 | ['shot_classification'] |
| `features_present` | `video4_allindia` | 120 | True | 0 | ['shot_classification'] |

**Verdict: `PASS`.** Upstream layers enabled to make this work:
`[]`.

The `features_present` pair enables the shot **feature** layer identically in all three of
its arms, so the isolated variable is still only the classifier and only one additive key
can appear.

## 4. Determinism

| Check | Identical |
|---|---|
| disabled record | True |
| candidate record | True |
| candidate record, court valid | True |
| unavailable, no features | True |
| missing features | True |
| production contract refusal | True |
| duplicate rejection | True |
| feature contract verdict | True |
| model contract | True |
| stats block | True |

**Verdict: `PASS`.** Compared with `json.dumps` **without** `sort_keys`, so
key order is part of the check — sorting would hide the dictionary instability the test
exists to catch.

Tie policy: scores are rounded to 6 decimals, ordered by descending score
then ascending label; a gap below `tie_epsilon` produces `AMBIGUOUS` rather than a winner.

## 5. Dataset audit

**A labelled shot corpus exists and is not usable as ground truth.** Full detail in
`SHOT_DATASET_AUDIT.md`.

| | |
|---|---|
| Files on disk | 872 across 12 shot-named directories |
| Registered | 848 |
| Lost to a filename defect | **24** — **15 of 16 `Forehand_Smash` clips**; **all 9 `Forehand_drop` clips** |
| Annotation authority | `PUBLISHED_DATASET_AUTHOR`, by directory placement |
| Independent human reviewers | **0** |
| Label granularity | clip · **classifier granularity: contact event** |
| Sessions | 50, largest 69.9% |

## 6. Label availability

Active label set `shot_active_labels/1`, locked, containing exactly one label:
**`SHOT_CANDIDATE`**.

Every badminton shot name is present in the taxonomy with status `INACTIVE`;
`FOREHAND`/`BACKHAND` are `BLOCKED`. No shot name may be emitted, and three independent
guards enforce it: the layer refuses a non-active label at construction, the schema rejects a
record containing one as a value, and a test scans the module source with its own declaration
excised.

## 7. Feature contract coverage

Required features: 3. Optional: 12.
No silent imputation: `MISSING`, `UNAVAILABLE`, `AMBIGUOUS` and `NOT_VALIDATED` are all
refused as evidence, and `feature_availability` carries **states only, never values** — which
is what makes a `MISSING_FEATURES` record structurally incapable of holding an imputed number.

## 8. Upstream dependency status

| Dependency | Required rung | Actual rung |
|---|---|---|
| Contact event | `VALIDATED_CONTACT_EVENT` | `CONTACT_EVENT_CANDIDATE` |
| Hitter | `VALIDATED_HITTER` | `ATTRIBUTED` (accuracy NOT_MEASURED) |

Under a production inference contract every event therefore degrades to
`SHOT_CLASSIFICATION_UNAVAILABLE` with `NO_VALIDATED_CONTACT_EVENT`. **No upstream layer was
enabled to change that.**

## 9. Accuracy status

`NOT_MEASURED`. No independently labelled shot corpus is attached to any event this layer
sees, at the granularity it operates on. With one active label, top-1 accuracy is
structurally meaningless and is reported as `NOT_MEASURED` rather than 1.0.

## 10. Calibration status

`NOT_MEASURED`. The score is `MODEL_SCORE_UNCALIBRATED` — the fraction of declared optional features
that were measured. Brier and ECE are defined over probabilities and are withheld, not
computed against a ranking device.

## 11. Leakage / provenance audit

Split outcome `REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE` with 5 blockers; no
manifest written. `CLIP_DISJOINT` and `SELECTION_HISTORY_INDEPENDENT` are reported
separately. Labels were visible in filenames and clip ids throughout, so these clips cannot
be called label-blind.

## 12. Frozen evaluation access count

**0.** No shot frozen split exists to open. The attribution lineage's budget is also
untouched at 0.

## 13. Performance

| Resolution | Classify (ms/event) | Disabled (ms/call) | Events/sec | VRAM Δ (MB) |
|---|---|---|---|---|
| 720p | 0.22526 | 0.02903 | 4439.3 | 0 |
| 1080p | 0.22829 | 0.02766 | 4380.4 | 0 |

Observe and classify are timed on **separate clocks** — dividing a total by an event count
would charge frame work to classifications, a mistake made once in this project already that
overstated a per-event cost by roughly 45×.

**FPS is deliberately not reported.** FPS is not the unit for this layer. It runs once per EVENT, not once per frame, so a frames-per-second figure would depend entirely on how many events a clip happens to contain. events_per_second is the honest throughput; converting it to FPS would require an event density nobody has measured.

NONE. At this cost the delta is far inside frame-to-frame detector variance, and this harness runs no detector, so no end-to-end speed difference is claimed in either direction.

## 14. VRAM

**0 MB.** CPU only — the classifier loads no model and reads no pixel.

## 15. Soak test

| | |
|---|---|
| Frames | 54000 |
| Events classified | 2160 |
| Tracked events / capacity | 64 / 64 |
| Bounded | True |
| Duplicate classifications | 0 |
| Failures | 0 |
| RSS drift | 0.211 MB |
| RSS peak | 26.484 MB |
| Verdict | **PASS** |

Drift is reported separately from peak: a peak that returns is a working set, a drift that
does not is a leak.

## 16. Failure injection

21 probes, **21 safe,
0 unsafe**. Verdict `PASS`.

All 6 attempted production-enablement paths
refused: `True`.

### Negative control

Football footage, ARM C: 120 records,
0 candidates,
forbidden labels `[]`,
validated shot claims **0**. Verdict
`PASS`.

## 17. Known failure modes

1. Every event under a production contract is `UNAVAILABLE` — correct, and the reason it is
   refused at config time rather than discovered at runtime.
2. Duplicate suppression is bounded by `max_tracked_events`; an evicted event is classified
   again if re-presented. A bounded buffer was chosen over an unbounded id set.
3. Top-1 accuracy is meaningless with one active label.
4. The model score is coverage, not likelihood.
5. Court-metre evidence vanishes whenever the homography is invalid.

Full taxonomy in `SHOT_CLASSIFICATION_ERROR_TAXONOMY.json`; analysis in
`SHOT_CLASSIFICATION_ERROR_ANALYSIS.md`.

## 18. Exact promotion blockers

**17 of 18 requirements missing**,
1 satisfied (`negative_control_behaviour`).

- acceptable_ambiguity_rate
- acceptable_unavailable_rate
- adequate_sample_size_per_class
- adjudication
- approved_promotion_policy
- approved_shot_taxonomy
- authoritative_thresholds
- clip_session_disjoint_development_split
- frozen_access_count_exactly_one
- frozen_split_independent_of_selection_history
- independent_human_ground_truth
- independent_validation_split
- inter_reviewer_agreement
- leakage_clean_dataset
- per_class_accuracy_requirements
- selection_provenance_audit
- upstream_dependency_requirements

The decision is `REFUSED`, **not** `NOT_PROMOTED`: no valid frozen evaluation ran, so there
is no measured failure to report — only an unbuilt evaluation.

## 19. Next required action

**annotate shot events with two independent human reviewers who have not seen classifier output.**

Concretely, and in dependency order: an owner must first resolve whether the side axis may
be collapsed and whether `DEFENCE` is a trajectory label or a separate axis; then an
event-level annotation pass by **two independent human reviewers** is required, since the
existing labels are clip-level and single-authority. Neither is unblocked by more footage.

---

## Hard constraints — verification

| Constraint | Status |
|---|---|
| No disabled upstream layer enabled | ✓ `[]` |
| `shuttle.threshold` still 0.55 | ✓ asserted by test |
| Detector checkpoints unmodified | ✓ none touched |
| Existing tests unweakened | ✓ 0 modified |
| No synthetic accuracy | ✓ `NOT_MEASURED` throughout |
| No training against heuristic labels | ✓ no model trained |
| Contact candidates not treated as contacts | ✓ trust ladder |
| Attribution not treated as validated hitter | ✓ trust ladder |
| No racket hand / side / forehand / backhand inference | ✓ axis BLOCKED |
| No production shot labels emitted | ✓ three independent guards |
| Frozen clips not used for selection | ✓ overlap check refuses |
| Frozen evaluation opened ≤ once | ✓ never opened, count 0 |
| No invented thresholds | ✓ all null, `NOT_APPROVED` |
| No silent imputation | ✓ contract refuses |
| No production fields changed in observe mode | ✓ 0 changed |
| No player shot counts / rally statistics | ✓ 0 emitted |
| No downstream consumption | ✓ `action: emit` unreachable |
