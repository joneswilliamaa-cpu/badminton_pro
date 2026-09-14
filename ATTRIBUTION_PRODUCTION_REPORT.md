# ATTRIBUTION PRODUCTION REPORT

```
PRODUCTION_DECISION                : REFUSED
REASON                             : REFUSED_INSUFFICIENT_INDEPENDENT_EVIDENCE
ATTRIBUTION_GROUND_TRUTH_CORPUS    : PARTIAL
PROVENANCE                         : REGISTERED_BEFORE_INSPECTION
FOOTAGE_LEAKAGE                    : CLEAN
INTER_REVIEWER_AGREEMENT           : NOT_MEASURED
SPLIT_STATUS                       : REFUSED_REVIEWER_EVIDENCE
PROMOTION_POLICY                   : REFUSED_NOT_LOCKED
FROZEN_EVALUATION                  : REFUSED_NOT_OPENED
FROZEN_ACCESS_COUNT                : 0
PLAYER_RACKET_ACCURACY             : NOT_MEASURED (frozen)
CONTACT_EVENT_ATTRIBUTION_ACCURACY : NOT_MEASURED
```

## What changed

**The contamination blocker is cleared.** Before this task every badminton clip available to the pipeline was selection-contaminated for the attribution lineage. 848 clips across 50 recording sessions are now registered, audited and **selection-history independent** — 0 leakage findings against the seven existing clips on byte identity, pixel duplication, perceptual similarity, temporal subsequence overlap and the selection-history graph.

**The blocker is now human review.** No amount of footage substitutes for it.

## What still blocks promotion

| blocker | state |
|---|---|
| two independent human reviewers | **0** registered |
| settled ground-truth labels | **0** |
| locked promotion policy | **REFUSED_NOT_LOCKED** — 22 unmet requirements |
| sample adequacy authority | **NOT_APPROVED** |
| valid frozen split | **REFUSED_REVIEWER_EVIDENCE** |

Each of these blocks on its own. None is a matter of degree.

## Production safety

| check | result |
|---|---|
| ARM A (block absent) == ARM B (enabled: false) | **PASS** |
| ARM C existing production fields changed | **0** |
| determinism | **PASS** |
| soak 54,000 frames RSS drift | **0.047 MB** |
| one-to-one violations (soak) | **0** |
| NaN / Infinity (soak) | **0** |
| detector checkpoints modified | **0** |
| production configuration modified | **0** |
| `shuttle.threshold` | **0.55**, pinned |

The attribution layers remain `enabled: false`, `mode: experimental`, `action: observe`, with all four calibrated parameters `null`. Nothing in this workflow changed that, and a test pins it.

## Stage latency

| stage | cost |
|---|---|
| player–racket attribution | 0.013 ms/frame |
| contact-event attribution | ~0.005 ms/event |

No end-to-end improvement is claimed. At these costs the delta is far inside measurement noise and the harness runs no detector.

## Exact recommended next step

**Recruit two independent human reviewers and have them annotate the 37 blind packets already rendered under `outputs/attribution_independent/reviewer_packets/`.**

Everything else is already in place and will run unattended once those labels exist: agreement, adjudication, the split builder, the policy lock and the single-look frozen guard. The one thing that cannot be automated is the one thing missing.

In parallel, and independently: **a product owner must set a threshold against each of the ten promotion dimensions**, because a locked policy is required before the frozen split may be opened and no threshold in this repository carries an approved authority.
