# VALIDATED_CONTACT_EVENT_PROMOTION_REPORT

The promotion / rejection decision for contact events produced by
Multi-Frame Shuttle–Racket Contact Candidate Detection → Temporal Contact Event Segmentation.

Question: **do these events have enough measured evidence to be consumed downstream?**

Answer: **no.** `PRODUCTION_DECISION = DO_NOT_SHIP_ENABLED`. The contact layers stay disabled,
the production configuration is byte-unchanged, and no event is published as validated.

Machine-readable artefacts: `CONTACT_PROMOTION_INPUT_AUDIT.json`,
`CONTACT_PROMOTION_DECISION.json`, `VALIDATED_CONTACT_ERROR_TAXONOMY.json`,
`outputs/contact_promotion/{frozen_integrity,promotion_metrics,promotion_action,production_safety}.json`.

---

## The two findings that decide this

**1. No promotion policy was predeclared.** The locked decision artefact does contain an
`acceptance_criteria` block, but it fails on two independent grounds:

- it declares **6 of the 8 required dimensions**. `decision_coverage` and `frozen_integrity`
  are **absent**, so a decision on those axes would need a bar invented now — after the
  evaluation.
- its own `source` field reads *"PROPOSED … they are NOT used to promote anything now."* A
  criteria block that states it is not a promotion policy is not one.

Authoring the two missing thresholds in this task would be exactly the forbidden move. They
were not authored. `PROMOTION_POLICY_STATUS = NOT_PREDECLARED`.

**2. The frozen evaluation was never performed** — `access_count = 0`, artefact state
`REFUSED_NOT_OPENED`. This is recorded as `NOT_PERFORMED`, deliberately **not** as `INVALID`.
`INVALID` would assert that an evaluation ran and was corrupted, which would also imply the
single-look budget had been spent. It has not been. A future first look is still a first look.

Either finding alone blocks promotion. Together with zero ground-truth labels, every accuracy
figure is **NOT_MEASURED**.

---

## SYSTEM

| layer | state | evidence |
|---|---|---|
| Candidate detection | `enabled: false`, `mode: experimental`, `action: observe` | read from the **resolved** config, not the YAML text |
| Temporal segmentation | `enabled: false`, `mode: experimental`, `action: observe` | same |
| Validation state | **NOT_VALIDATED** — no validated contact stage exists | `PROMOTION_ACTION = REFUSED` |
| Downstream contract | implemented, validated by tests, documented, **not wired into pipeline output** | `CONTACT_DOWNSTREAM_CONTRACT.md` |

Neither layer's upstream decision (`READY_FOR_MEASUREMENT`, entailing
`DO_NOT_SHIP_ENABLED`) is upgraded by this task.

## DATA

| quantity | value | state |
|---|---|---|
| Unique clips | 6 | MEASURED |
| Unique physical contact events | **45** (from 66 review packets) | MEASURED |
| CONTACT labels | **0** | NOT_MEASURED |
| NO_CONTACT labels | **0** | NOT_MEASURED |
| UNCERTAIN labels | **0** | NOT_MEASURED |
| Registered reviewers | **0** | MEASURED |
| Reviewer annotation documents | **0** (store `ABSENT`) | MEASURED |
| Inter-reviewer agreement | **NOT_MEASURED** (0 independent reviewers) | NOT_MEASURED |
| Adjudications | 0, `ADJUDICATION = NOT_APPLICABLE` | NOT_APPLICABLE |

Every promotion metric is defined at the **physical contact event** level. Frames, packets and
overlapping temporal windows are never the unit: 66 packets correspond to 45 physical events, so
a per-packet metric over-counts by **46.7%** and a per-packet interval is several times too
narrow.

## INTEGRITY

```
INPUT_AUDIT                : PASS   (13/13 artefacts, 9 cross-checks, 0 non-finite values)
LEAKAGE_STATUS             : AUDITED_GROUPED_AND_CLIP_DISJOINT
SPLIT VALIDITY             : clip_disjoint true, event leakage 0, clip leakage 0
FROZEN ACCESS COUNT        : 0        (budget intact)
FROZEN_EVALUATION_STATUS   : NOT_PERFORMED
FROZEN TEST RE-RUN HERE    : false
```

13 integrity checks were run against the frozen artefacts, **read only**. Two fail:

| check | required | measured |
|---|---|---|
| frozen access count == 1 | 1 | **0** |
| evaluation policy is complete (`timing_tolerance_frames` set) | set | **null** |

The null timing tolerance is an independent reason no frozen metric could exist: the rule that
decides whether a prediction matches a ground truth was never fixed, so **no true positive is
definable**.

One observation is recorded as **informational, not as tampering**: the decision lock's
timestamp is later than the last recorded frozen refusal. The lock is rewritten with a fresh
timestamp on every `--select` run, and the frozen test was never accessed, so there is nothing
the lock could have been written to fit. Wall-clock ordering is therefore not usable as
integrity evidence here, and that is stated rather than glossed.

Digest verification: split-manifest digest matches the value pinned in the lock; detection
model, segmentation lock, event grouping, frozen artefact and production config digests are all
recorded in `CONTACT_PROMOTION_DECISION.json`.

On the label-store digest: it is a digest over an **empty** store. Verifying it proves nothing
was added or edited since the lock. It is not evidence that labels exist.

## FROZEN PERFORMANCE

```
CONTACT_PRECISION  : NOT_MEASURED
CONTACT_RECALL     : NOT_MEASURED
CONTACT_F1         : NOT_MEASURED
CONFIDENCE INTERVALS : NOT_MEASURED
TP / FP / FN       : NOT_MEASURED
GT_CONTACT / GT_NO_CONTACT / GT_UNCERTAIN : 0 / 0 / 0
DECISION_COVERAGE  : NOT_MEASURED
TIMING_ACCURACY    : NOT_MEASURED
BOUNDARY ACCURACY  : NOT_MEASURED
```

Not zero. A precision of 0.0 against an empty ground truth would claim every prediction was
wrong when no prediction was checked. `prf()` returns `None` with an explicit reason instead;
recall of 0.0 remains legitimate when real false negatives exist, because that is a measured
retrieval failure.

### Ambiguity behaviour

Measured against ground truth: **NOT_MEASURED**. `contact_emitted_as_ambiguous`,
`no_contact_emitted_as_ambiguous` and forced decisions on UNCERTAIN truth all need labels.

Measurable without labels, and labelled a **generation statistic**:

| quantity | value |
|---|---|
| Emitted events (corpus, 7 clips) | 65 |
| `CONTACT_EVENT_CANDIDATE` | 22 |
| `CONTACT_EVENT_AMBIGUOUS` | **40** |
| `CONTACT_EVENT_REJECTED` | 3 |
| Predicted ambiguous share | **0.6154** |

A `REJECTED` event counts as a **definitive** decision — it is the confounder verdict, not a
refusal to decide. Only `AMBIGUOUS` is non-definitive.

The proposed cap on ambiguous share is 0.40. The measured 0.6154 exceeds it, on a label-free
measurement. That cap sits in the same self-disclaimed criteria block, so it cannot be used to
*promote*; it can still be reported as a bar the current behaviour does not clear.

Conditional performance is **NOT_MEASURED** and is never reported without decision coverage:
high precision at low coverage describes a self-selected easy subset, not the layer.

## GENERALIZATION

```
GENERALIZATION_EVIDENCE : NOT_MEASURED
```

Per-clip precision, recall and F1, worst-clip performance, cross-clip spread, clips containing
CONTACT and clips containing NO_CONTACT are all **NOT_MEASURED** — no clip carries a label.

The generalization function deliberately returns `NOT_MEASURED` rather than a verdict when no
locked clip-generalization policy is supplied. Inventing the bar there would be inventing it
after the measurement.

Structural limits that will still bind once labels exist: the frozen split holds **2 clips**,
below the proposed 3-clip minimum, and two of the six clips contribute a single packet each.
More clips are needed; the bar should not be lowered.

Behavioural spread that exists without labels: emitted event rate ranges from **2.0 to 37.3
events per minute** across the six badminton clips (and 0.0 on `video21_amateur`, the
not-badminton negative control), tracking shuttle-detection availability rather than play
intensity. That is a reason to doubt generalization, not evidence of it.

## FAILURES

```
TAXONOMY STATUS : NOT_MEASURED
classified errors : 0
```

An empty taxonomy is **not** a clean bill of health. Classifying an error requires knowing a
prediction is wrong, which requires a label.

- Dominant false-contact mechanisms: **NOT_MEASURED**
- Dominant missed-contact mechanisms: **NOT_MEASURED**
- Temporal failures (early / late / split / merged / duplicate): **NOT_MEASURED**
- UNKNOWN: 0 of 0 classified

The classifier is implemented and tested against fixtures whose correct attribution is known by
construction, with misses attributed **upstream-first** so a miss on a frame with no shuttle
detection is charged to detection, not to contact logic.

One diagnostic threshold is **deliberately null**: `static_displacement_max_norm`. No
static-shuttle bound is locked anywhere, so the `STATIC_FALSE_SHUTTLE` branch is left
unreachable and any error it would have explained falls to `UNKNOWN`. Inventing the number
would let the classifier manufacture a confident explanation from a threshold nobody validated.

Two **unverified mechanism hypotheses** are recorded, counted in no tally:

| clip | hypothesis | evidence |
|---|---|---|
| `video4_allindia` | `STATIC_FALSE_SHUTTLE` | shuttle detected on 70.9% of frames, median frame-to-frame displacement 0.035 px, p75 0.287 px — and the corpus's largest candidate count |
| `video3_usopen` | `TRACK_IDENTITY_LOSS` | detection rate 0.163, p90 displacement 1278 px at 1920×1080 |

`video4_allindia` is the cheapest high-information target for the first annotation round.

## PRODUCTION SAFETY

```
SAFETY_VERDICT : PASS
```

| check | result |
|---|---|
| A (blocks absent) ≡ B (blocks present, disabled) | **byte-identical on every clip, both layers** |
| Existing production fields changed | **0** |
| Extra keys when enabled | `contact_candidate`, `contact_event` — nothing else |
| C (promoted configuration) | **NOT_APPLICABLE** — no promoted config exists |
| Upstream invariance (players, track ids, pose, rackets, shuttles, frame count, ordering) | unchanged |
| Record integrity in all three arms | monotonic, 0 duplicates, records == unique frame indices |
| Detector checkpoints | person / racket / shuttle / court **all unmoved** |
| Shuttle threshold | **0.55**, read from the resolved config |
| Contact layers in production config | `enabled: false`, no `validated` mode |
| Production config digest after `--promote` | **unchanged** |
| Determinism | PASS, 7 clips, records and event ids byte-identical on replay |
| Long-run soak | 54,000 frames, RSS drift **0.246 MB**, observations 5/64 bounded, active events 1/1, 0 duplicate peaks, 0 discarded, 0 NaN/Inf |
| Held observations, first vs last quarter | 1.0 → 1.0 (no growth with event count) |

Arm C is `NOT_APPLICABLE` rather than skipped: constructing a promoted configuration to
benchmark it would mean enabling a `validated` mode the evidence does not support.

### Performance

Fresh process per measurement, CUDA synchronised, repeats per arm.

| resolution | frames | baseline ms/frame | observe ms/frame | end-to-end delta | segmentation stage ms/frame | stage p99 | peak VRAM base → observe |
|---|---|---|---|---|---|---|---|
| 720p | 600 | 325.947 | 326.323 | +0.376 | **0.0159** | 0.045 | 2116.4 → 2116.4 MB |
| 1080p | 300 | 345.117 | 347.178 | +2.061 | **0.0159** | 0.048 | 2116.4 → 2116.4 MB |

The end-to-end deltas are **not** claimed as a regression: they are two orders of magnitude
larger than the attributable stage cost and are dominated by GPU variance. The attributable cost
is the segmentation stage at 0.0159 ms/frame at both resolutions. Peak VRAM is identical.

Validated-stage latency: **NOT_APPLICABLE** — there is no validated stage to measure.

## What was built

| artefact | purpose |
|---|---|
| `src/eval/contact_promotion.py` | input audit, three-valued frozen integrity, policy validation, the decision engine, the downstream contract, fail-closed behaviour, the promotion gate, the error taxonomy |
| `scripts/contact_promotion_workflow.py` | eight stages: `--audit-inputs --frozen-integrity --metrics --taxonomy --decide --promote --contract --safety` |
| `src/tests/test_contact_promotion.py` | **92 tests**, covering all 30 required categories |

The driver imports **no** frozen-evaluation entry point, so no stage can re-run the frozen test
to obtain a better score.

Test suite: **23 modules, 945 passed, 0 failed** (before this task: 22 modules, 853 passed;
+92 new tests, 0 regressions).

### Design decisions worth challenging

**Gate order puts `PROMOTION_POLICY_PREDECLARED` before `GROUND_TRUTH_MEASURED`.** A missing
policy is not fixable by measuring — declaring the bar is a prerequisite *of* measuring. Naming
`READY_FOR_MEASUREMENT` while no policy is locked would invite the sequence the brief forbids:
measure first, then write criteria that pass. Every gate is published regardless, so the
ordering names the first blocker without hiding any other. Under the alternative ordering the
named outcome would be `READY_FOR_MEASUREMENT`; both keep the layers disabled.

**The frozen gate defers on `NOT_PERFORMED` and is terminal on `INVALID`.** `INVALID` cannot be
repaired by re-running, so it decides immediately. `NOT_PERFORMED` is recoverable, so it blocks
but lets a later gate name the actionable blocker. It still appears in `blocking_gates`.

**`mode: validated` and `action: emit_validated_events` were NOT added to the accepted config
vocabulary.** Adding a mode name that asserts validation while none exists would make an
unearned claim reachable by a one-line config edit. The promotion path is a gated writer
instead: `promotion_config_patch` raises `PromotionRefused` for all four non-promoting outcomes,
for null locked parameters, and for parameters sourced from the frozen test. There is no
override flag.

**While promotion is not in force, every event maps to `CONTACT_UNAVAILABLE`** — not to
AMBIGUOUS, not to REJECTED. If unvalidated events were published as AMBIGUOUS and REJECTED, a
consumer could reasonably infer that anything *not* ambiguous or rejected had been validated.

**The contract is not wired into the pipeline output.** Publishing it is part of the promotion
action. With promotion refused, wiring it would add a field that can only ever say
`CONTACT_UNAVAILABLE` and would invite a consumer to depend on a contract carrying no evidence.

**Synthetic fixtures prove all five outcomes are reachable.** An engine that can only say no is
a constant, and a negative result from it would be unfalsifiable. Those fixtures include a
complete policy with real-looking numbers; none is written to the real lock, read by the real
workflow, or reflected in any reported metric.

## Downstream contract

Consumable statuses: **`CONTACT_VALIDATED` only.** `CONTACT_AMBIGUOUS`, `CONTACT_REJECTED` and
`CONTACT_UNAVAILABLE` must not enter downstream analytics. The `consumable` boolean and the
`status` field are validated to agree, so a consumer branching on the flag and one branching on
the status can never disagree. All four statuses have documented semantics in
`CONTACT_DOWNSTREAM_CONTRACT.md`.

Only `CONTACT_VALIDATED` events may feed future player attribution, racket attribution, shot
feature extraction or shot classification. **None of those is implemented in this task**, and
with zero validated events none has an input.

Fail-closed, on invalid config / missing calibration / unsupported policy version / malformed
event / absent upstream evidence: upstream detections preserved by identity, no event invented,
an explicit `CONTACT_UNAVAILABLE` with a reason code, and never a silent fallback to an
unvalidated threshold. A contact failure never deletes a shuttle detection, a racket detection,
a player record, a track id or a pose.

## Blockers, in the order they must be cleared

1. **Lock a complete promotion policy** declaring all eight dimensions, including the missing
   `decision_coverage` and `frozen_integrity`, without a self-disclaimer — **before** any
   measurement.
2. **Register ≥2 independent human reviewers** and annotate the **45 event groups**, not the 66
   packets. Start with `video4_allindia`.
3. **Set `timing_tolerance_frames`** from the measured distribution of annotated contact
   instants against predicted peaks.
4. **Fix `thin()`** in `scripts/make_contact_packets.py` to enforce minimum spacing *across*
   strata; 15 event groups currently contain the same incident as both a model hit and a model
   miss.
5. **Collect more clips.** Six clips cannot support a frozen test of three or more.
6. **Open the frozen evaluation once**, then re-run `--audit-inputs … --decide`. The budget is
   intact.

Promotion requires the **interval lower bound** to clear the bar, not the point estimate. A
strong point estimate from a tiny frozen test cannot produce `READY_FOR_PRODUCTION`; that is
enforced structurally by the sample-size and clip-generalization gates.

---

## FINAL DECISION

```
VALIDATED_CONTACT_EVENTS:        NOT_PROMOTED
PROMOTION_POLICY:                NOT_PREDECLARED
FROZEN_EVALUATION_INTEGRITY:     NOT_PERFORMED (access count 0, budget intact)
PRECISION:                       NOT_MEASURED
RECALL:                          NOT_MEASURED
F1:                              NOT_MEASURED
DECISION_COVERAGE:               NOT_MEASURED
AMBIGUITY_STATUS:                NOT_MEASURED
TIMING_ACCURACY:                 NOT_MEASURED
CLIP_GENERALIZATION:             NOT_MEASURED
SAMPLE_ADEQUACY:                 NOT_MEASURED
PRODUCTION_DECISION:             DO_NOT_SHIP_ENABLED
```

The evaluation and promotion machinery is implemented, verified and safe. The evidence required
to promote does not exist. No threshold was tuned, no label was created, no disabled layer was
enabled, the frozen test was not re-run, and the production configuration is byte-unchanged.

`DO_NOT_SHIP_ENABLED` is a valid production result, and it is the correct one here.
