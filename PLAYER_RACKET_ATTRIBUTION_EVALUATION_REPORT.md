# PLAYER–RACKET ATTRIBUTION — EVALUATION REPORT

```
PLAYER_RACKET_ACCURACY : MEASURED (DEVELOPMENT ONLY)
PRODUCTION_DECISION    : DO_NOT_SHIP_ENABLED
```

This is the **first measured accuracy** for this layer anywhere in the repository. It is also not a promotion input, and the reasons are structural rather than a matter of degree.

## 1. What was measured

21 physical ownership incidents with settled labels, over 6 clips, one row per incident. Frames and packets are never the unit: a long incident would otherwise outvote a short one for reasons that have nothing to do with correctness.

| metric | value |
|---|---|
| precision | 11/13 = 0.8462  ·  Wilson [0.5776, 0.9567]  ·  clip-bootstrap [0.625, 1.0] over 6 clips |
| recall | 11/17 = 0.6471  ·  Wilson [0.413, 0.8269]  ·  clip-bootstrap [0.5625, 0.875] over 5 clips |
| F1 | 0.7334 |
| wrong-association rate | 1/13 = 0.0769  ·  Wilson [0.0137, 0.3331]  ·  clip-bootstrap [0.0, 0.1429] over 6 clips |
| false-association rate | 1/13 = 0.0769  ·  Wilson [0.0137, 0.3331]  ·  clip-bootstrap [0.0, 0.3636] over 6 clips |
| ambiguity rate | 0.0476 |
| unavailable rate | 0.2381 |

### How to read each denominator

| metric | positive class | ambiguous truth | ambiguous prediction | unavailable prediction |
|---|---|---|---|---|
| `precision` | an ATTRIBUTED prediction whose named player is the player the reviewer named | events whose association truth is AMBIGUOUS or UNAVAILABLE are EXCLUDED from both numerator and denominator - they are not counted as errors and not as successes | AMBIGUOUS predictions are not in the denominator: the layer made no claim | UNAVAILABLE predictions are not in the denominator |
| `recall` | a truly associated player-racket pair the layer named correctly | excluded | counted as a miss - the layer did not name the pair | counted as a miss |
| `wrong_association_rate` | an ATTRIBUTED prediction naming the WRONG player for a pair that is genuinely associated | excluded | not in the denominator | not in the denominator |
| `false_association_rate` | an ATTRIBUTED prediction on a pair the reviewer judged NOT_ASSOCIATED | excluded | not in the denominator | not in the denominator |

**The clip-bootstrap interval, not the point estimate, is the honest headline.** Events inside one clip share camera, venue, lighting and players and are not independent draws, so resampling events would narrow the interval on evidence that is not there.

## 2. Per clip

| clip | events | attributed | settled |
|---|---|---|---|
| `night_portrait` | 1 | 1 | 1 |
| `video1_kff` | 2 | 1 | 2 |
| `video2_edwin` | 9 | 6 | 9 |
| `video3_usopen` | 4 | 1 | 4 |
| `video4_allindia` | 4 | 3 | 4 |
| `video5_lindan` | 1 | 1 | 1 |

No clip contributes enough settled events to carry a per-clip estimate. The table is here to show the **imbalance**, not to be read as six results: `video2_edwin` alone contributes 9 of 21.

## 3. Why this is not a promotion input

| requirement | state |
|---|---|
| clip-disjoint frozen split | **REFUSED_SELECTION_CONTAMINATION** — every clip is in the provenance of a parameter that reaches attribution |
| two independent human reviewers | **NOT_MEASURED** — one MODEL_ASSISTED reviewer |
| locked promotion policy | **REFUSED_NOT_LOCKED** — no approved threshold origin exists |
| frozen evaluation | **REFUSED_NOT_OPENED** — budget unspent at 0 |

Any one of those would block promotion. All four hold.

## 4. Violations and invariants

| invariant | count |
|---|---|
| `one_to_one_violations` | 0 |
| `predicted_player_violations` | 0 |
| `stale_attribution_violations` | 0 |
| `duplicate_attribution_violations` | 0 |

Determinism **PASS** over 240 frames, including 60 exact-tie frames that resolve to `AMBIGUOUS` on both runs rather than to a winner chosen by iteration order.

Soak **PASS** over 54,000 frames: RSS drift 0.047 MB, 0 duplicate ownership events, 0 non-finite values, state bounded at its caps.

## 5. Limitations, stated rather than implied

1. Development only. These numbers describe the data the upstream parameters were chosen on.
2. One reviewer, no measured agreement, so label error is not separable from model error.
3. 21 settled events is a small sample and the intervals say so.
4. Six clips, one of them contributing nearly half the settled events.
5. The recovered-player policy costs three of the five misses and is unmeasured in both directions.
6. The layer names a player on 0.2593 of the events a reviewer could not settle. Whether those are right is unknown by construction.
