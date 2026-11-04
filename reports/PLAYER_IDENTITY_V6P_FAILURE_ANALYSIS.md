# Player identity: failure analysis

Every failure below is measured on **model-made** labels. Where my own inspection of a crop
disagrees with a label, that is stated as an inspection and not a human verification. **No
label was changed.**

---

## F-V6-1 — an impure chain turns one correct read into two wrong links

**Status: CONTAINED by the production candidate (gate PG1 PASS on every arm).**

| | |
|---|---|
| clip | `heldout_compilation_560`, shot 15, frames 20590–20948 |
| labels | raw track 33 = NAVEEN f20373–20768, VISHWANATHAN f20770–20945 — a tracker swap inside one shot |
| V4 | kept track 33 as one identity, so chain `C15.P63` contains both men |
| the read | best keyframes (BACK-facing first) all came from the VISHWANATHAN half; consensus "YSWANATHAN". The crop at f20858 visibly reads "VISWANATHAN" — **the read is correct for the frames it read** |
| V6_D | the chain's name matched P1's, so the whole chain was CONFIRMED to P1 |
| cascade | V5.1's exclusion rule then gave the batch's other same-kit chain the remaining identity |
| result | **2 wrong same-team links, 1 same-team merge, 1 cut false merge** |

**Cause**, three independent contributions:

1. No signal in `build_tracklets` can see a same-kit swap at a crossing. Its main split signal,
   foot-point jump, is at or below chance for this failure (AUC 0.449) — a tracker swaps people
   when they are close and slow, which is when the foot point does not move.
2. `chains()` keys by (V4 player id, scene), so a chain inherits V4's conclusion and nothing
   re-checks a chain's internal consistency.
3. `jersey_of(chain)` pooled keyframes over the whole chain. Consensus guards against a bad
   *read*; nothing guarded against a chain that is two people. The exclusion rule assumes pure
   chains too.

**Fix, and why this one:**

| arm | purity | decision | player | confirmed? |
|---|---|---|---|---|
| V6_D | — | `CROSS_CUT_CONFIRMED` | **P1** | **yes, the wrong man** |
| P0 / P1 / P2 / P3 | `TRACK_SUSPECT` 0.822 | `CROSS_CUT_AMBIGUOUS` | none | **no** |

The chain's purity is not positively established, so it may neither name a player nor anchor an
exclusion, and a `PURITY_TRACK_SUSPECT` interval marks the frames the evidence objects to. Both
the cause and the cascade are closed.

**Why the fix is containment rather than a cure.** The chain is still not split, because
splitting is not affordable (see F-PROD-1). Purity recall on this clip is 0.50, and one of track
33's two swaps has **no appearance evidence at all** in either window. So the mechanism is
"a unit I cannot vouch for loses its privileges", not "I find every impure unit".

---

## F-PROD-1 — track splitting cannot be afforded on this footage

Not a defect; a measured limit that shaped the design.

44 labelled identity changes inside raw tracks on the two development clips (30 + 14), 39 of
them same-kit. Local appearance separates them well (lower-body AUC 0.910 / 0.959). But the base
rate is 30 positives against ~8,700 scorable negatives, and the clustered detector's best
precision anywhere is **0.385** — 8 spurious cuts to catch 5 of 30 — while recall 0.73 costs
**158 spurious cuts on a clip with 25 raw tracks**.

So `split: false` ships. Arm P3 (splitting on) came out **byte-identical to P2 on every clip**:
at the shipped threshold it makes no cuts at all. Reported as what it is — an inert ablation
arm, not a benefit.

---

## F-PROD-2 — the gallery gate was a net harm, and was switched off

**The one real regression this phase introduced, found and removed.**

Round 1 of the benchmark scored 7 of 11 gates. On the compilation the candidate produced **10
wrong same-team links, 2 same-team merges and 2 cut false merges** where V5.1 produced none,
added a participant on `upload_85833c4c32` (7 → 8), and added one on the **validation** clip
(4 → 5).

"Purity" is three independent gates, so attributing that to purity would have been a guess.
`production_attribution.json` switched each off in turn:

| arm | compilation IDF1 | parts | wrong same-team | team merges | cut false merges |
|---|---|---|---|---|---|
| V5.1 | 0.121 | 4 | 0 | 0 | 0 |
| all three gates | 0.2415 | 4 | **10** | **2** | **2** |
| **no gallery gate** | **0.121** | **4** | **0** | **0** | **0** |
| no naming gate | 0.2415 | 4 | 10 | 2 | 2 |
| no exclusion gate | 0.2415 | 4 | 10 | 2 | 2 |

`no_gallery` came out byte-identical to V5.1; `no_naming` and `no_exclusion` byte-identical to
all-gates-on. The same pattern held on the other two labelled clips.

**Mechanism.** Withholding gallery writes changes *which* samples reach a gallery, which made
the resolver **less** conservative rather than more: V5.1's 0 cross-cut links became 14, of
which only 3 were right. A safety mechanism that makes the system take more risk is not a
safety mechanism.

**Decision.** `purity_gates_gallery` ships `false`. `may_write_gallery` stays implemented and
switchable, because the rule is sound in principle and the measurement says this purity signal
is not yet good enough to drive it. Round 2 was scored once; PG2 and PG4 moved to PASS and PG1
held. Round 1 is kept as `production_selection_round1.json`.

---

## F-PROD-3 — purity precision is low, and fires on a clean clip

On `heldout_ashith_1000` — which has **no** labelled within-track change and where identity
already reaches IDF1 0.9967 — the analyzer still fires 25 spans: precision 0.0. On the
development clips precision is 0.263 and 0.192.

This is affordable only because of what a false positive costs: a chain loses the right to name
a player, which it would mostly not have exercised. It would **not** be affordable if purity cut
tracks (F-PROD-1) or vetoed gallery writes (F-PROD-2). The benchmark confirms no damage: the
validation clip and all three regression clips are identical to V5.1 under the candidate.

---

## F-PROD-4 — purity is unmeasurable on much of the data

| clip | boundaries examined | **unmeasurable** |
|---|---|---|
| `video5_s0` | 505 | **505 (100%)** |
| `upload_0e46ae10d1` | 305 | 117 |
| `heldout_compilation_560` | 6,466 | 994 |

`video5_s0` yields `TRACK_UNCERTAIN` for all 9 of its tracks, yet scores IDF1 0.862 today. This
is what forced the privilege asymmetry: treating unmeasurable purity as *impure* would have
penalised a clip for an unobservable — the same mistake as scoring an absent OCR read as a
mismatch. Treating it as *pure* is what produced F-V6-1. It is its own state, with its own
policy.

---

## F-PROD-5 — the candidate does not deliver "material" cut recovery

Gate PG10, the only failing gate, is two-part:

- compilation coverage ≥ V5.1 + 0.10 → **0.2981 vs 0.0644, +0.234, passes widely**
- `v4_dev_compilation_120` unconfirmed share ≤ V5.1 − 0.05 → **0.9276 vs 0.9688, −0.041 where
  −0.05 was required: misses by 0.009**

Not relaxed. One failing mandatory gate means `NO_ADMISSIBLE_ARM` whatever the margin.

The underlying reason recovery stops where it does is not the resolver: on the compilation one
team's two founding chains have **no readable printed name at all** (front-facing, or too few
back views), so the jersey cannot help them, and no embedding separates same-kit teammates.

---

## Inherited and unchanged

- **F-V6-3 — the embedding is not identity evidence.** Best same-kit AUC 0.686, 7% TAR at 1%
  FAR. Arm P2 (with it) scores *worse* than P1 (without), and it is the only arm that breaks
  the performance budget.
- **F-V6-4 — the VLM invents names** on unreadable shirts. Consensus contains it; it still costs
  reads, and `conflict_stop` is the new mitigation.
- **F-V6-6 — the labels are wrong where the jersey is right.** `upload_85833c4c32` scene 11:
  all 5 crops read "SHETTY" and the crop shows "SHETTY", against the label. Queued for human
  review.
- **F-ANN-1 — the annotation store cannot provide independent second review.** It keeps the
  latest record per event across reviewers, lets any authorised reviewer withdraw an event, and
  shows everyone's labels as "Your labels so far". `annotation.py` and `common.py` are the
  frozen contract, so this is not fixable here and it blocks gates 21–22 and 25 at the source.

---

## Blockers outside this code

- **Human ground truth**: 1 active reviewer, 0 with `player_identity_annotation` scope, and the
  tool above cannot deliver a blind second pass. Gates 21, 22, 25 and every accuracy gate that
  needs the final test stay BLOCKED or NOT_EVALUATED.
- **Model approval**: both providers `LICENCE_VERIFIED_NOT_APPROVED`, `approved_by: null`.
- **Final test**: `v4_test_compilation_900` untouched, correctly, because nothing is frozen.
