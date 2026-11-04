# Player identity: production readiness

**FINAL_STATUS: `NOT_READY_FOR_PRODUCTION`**

Production remains `legacy`. Source:
`scripts/player_identity_production_readiness.py` →
`outputs/player_identity_benchmark/PRODUCTION_READINESS.json`.

| | count |
|---|---|
| PASS | **23** |
| FAIL | **4** |
| BLOCKED | **5** |
| NOT_EVALUATED | **1** |
| mandatory gates | **33** |

Rule, recorded in the artefact and not relaxed: *PRODUCTION_READY only if all 33 mandatory
gates are PASS; BLOCKED and NOT_EVALUATED are not PASS; nothing is relaxed to reach it.*

Candidate scored: benchmark arm **P1** — `mode: v6_production` with the jersey evidence source
on and the identity embedding off. All labels are **model-made**.

---

## 1. The three sentences that matter

**The candidate does what it was built to do.** F-V6-1 — the impure chain that V6 confirmed to
the wrong player — is contained (gate 03), F-V5-1 is not reintroduced (gate 04), cross-team
merges stay at zero (gate 05), and on the clip that broke both earlier versions the candidate
is the first configuration to make cross-cut identity links and get **all** of them right:
precision 0.989, 14 of 68 recovered, **0 wrong same-team links, 0 same-team merges, 0 cut false
merges** — against V6's 2 wrong links and 1 of each merge.

**It costs almost nothing.** 1.10–1.51× V4 identity latency against a 2× budget, FPS
degradation ≤ 0.361% against 1%, ≤ 180 MB RSS, `torch` never imported, 0 VRAM. And it is
*cheaper* than V6 where it matters: 35–55% fewer OCR reads.

**It is still not production ready**, for four reasons that are measured and five that are
governance. None of them is fixable by tuning.

---

## 2. What fails, and why none of it was tuned away

### Gates 07 and 08 — material recovery (FAIL)

Both are governed by the pre-declared benchmark gate PG10, which has two conditions:

| condition | required | measured | verdict |
|---|---|---|---|
| compilation coverage ≥ V5.1 + 0.10 | +0.10 | **+0.234** (0.2981 vs 0.0644) | passes widely |
| `v4_dev_compilation_120` unconfirmed share ≤ V5.1 − 0.05 | −0.05 | **−0.041** (0.9276 vs 0.9688) | **misses by 0.009** |

One failing mandatory gate means `NO_ADMISSIBLE_ARM` whatever the margin. **The gate was
declared before the run and is not relaxed.** A 0.009 miss is still a miss; writing it down is
the only legitimate response.

The underlying reason recovery stops where it does is not the resolver. On the compilation one
team's two founding chains have **no readable printed name at all** — front-facing, or too few
back views — so the jersey cannot help them, and no available embedding separates same-kit
teammates.

### Gates 11 and 12 — false splits and fragmentation (FAIL)

| clip | false splits (cand / V5.1) | fragmentation (cand / V5.1) | tracklets |
|---|---|---|---|
| `heldout_compilation_560` | **1 / 0** | **1 / 0** | 116 / 116 |
| every other labelled clip | equal | equal | equal |

One false split and one extra fragmentation, on one clip. They are the direct price of making
14 cross-cut links where V5.1 made none: a version that links nothing cannot split anything
either. Tracklet counts are **identical** on every clip, and the pre-declared fragmentation
gate PG8 ("tracklets ≤ V5.1 + 5%") passes.

I chose "≤ V5.1" as the operational meaning of "acceptable", which the brief leaves undefined.
**Loosening it to "≤ V5.1 + 1" after seeing the result would be fitting the criterion to the
measurement**, so it stays, the gates fail, and the magnitude is stated here so a reader can
judge it.

### Gates 21, 22, 25 — human validation (BLOCKED)

1 active reviewer, 0 holding `player_identity_annotation`, no frozen human ground truth, and
the ground-truth hash is `null`.

**Worse than a staffing gap.** F-ANN-1: the annotation store keeps the latest record per event
**across** reviewers, lets any authorised reviewer withdraw an event, and shows everyone's
labels under "Your labels so far". A second reviewer would therefore see the first's answers
before giving their own, so the current tool **cannot** produce the blind independent review
section 36 requires. `annotation.py` and `common.py` are the frozen annotation contract, so
this is not fixable inside this phase. Adding a second reviewer now would produce correlated
labels and freeze them as "validation", which is worse than having none.

### Gate 24 — model approval (BLOCKED)

Both providers are `LICENCE_VERIFIED_NOT_APPROVED` with `approved_by: null`. Licences are
verified (Apache-2.0 each, gate 23 PASS); verifying a licence is not approving a model, and the
registry keeps the two apart. **The candidate's entire coverage gain comes from the jersey
path**, so this single BLOCKED gate is what stops the candidate being more than V5.1 in
practice.

### Gate 32 — the final test (BLOCKED), gate 33 (NOT_EVALUATED)

`v4_test_compilation_900` was **never read**. Nothing is frozen, because no arm is admissible
and no human ground truth exists. Gate 33 cannot be shown until 32 is, which is the correct
answer rather than a convenient one.

---

## 3. What passes

| gate | evidence |
|---|---|
| 01 ids separate | four ids distinct, one `track_map` row per **segment**, five-field contract published by `event_contract`; `event_identity` keeps its frozen four keys |
| 02 track purity implemented | `TrackPurityAnalyzer` with the five-call interface, five states, per-unit score and evidence, benchmarked on six clips |
| **03 F-V6-1 contained** | chain `C15.P63` → `TRACK_SUSPECT` 0.822, `CROSS_CUT_AMBIGUOUS`, `player_id: null`; all three privileges false. V6_D confirmed the same chain to the wrong player |
| **04 F-V5-1 not reintroduced** | 0 wrong same-team links and 0 cut false merges on both development clips |
| **05 cross-team merges zero** | 0 on every arm, every clip |
| 06 same-team merges within limit | ≤ V5.1 everywhere; 0 on the compilation against V6's 1 |
| 09 precision | 0.989 on the compilation against V5.1's 1.000 (within 0.02); ≥ V5.1 elsewhere |
| 10 recall | ≥ V5.1 − 0.02 everywhere; 0.295 vs 0.064 on the compilation |
| 13 player count | ≤ V5.1 on every clip (the round-1 extra participants are gone) |
| 14 background false players | 0 everywhere |
| 15, 16 singles / doubles | no regression on either format |
| **17–20 performance** | OCR not dominant; 1.10–1.51× V4; FPS drop ≤ 0.361%; ≤ 180 MB RSS, torch not imported, 0 VRAM |
| 23 licences verified | Apache-2.0 for both providers, verified locally |
| 26, 27 stroke / rally ownership | keyed by persistent `player_id`; an uncertain or non-participant event is **excluded and counted**, never given to a raw track |
| 28 dashboard | persistent identity with state and confidence; never a raw tracker id as a player; overlay shows `Player 1 \| P1 \| T13 \| S13.2 \| 0.93 \| CONFIRMED` and cannot alter inference |
| 29 AI Coach | three distinct identity texts with the uncertain percentage, plus "the identity itself is NOT validated against human-verified ground truth"; `player_id` is forbidden in the coach context and the block is enforced and asserted |
| **30 deterministic reproduction** | **119 comparisons, ALL IDENTICAL** — legacy, V3, V4, V5, every V5.1 arm and every V6 arm reproduce their stored resolutions exactly |
| 31 regression tests | 8 identity/annotation modules, **279 passed, 0 failed**; the V5.1 and V6 suites re-run under the new mode; **no existing test modified** |

---

## 4. One disclosed change between benchmark rounds

Round 1 scored 7 of 11 benchmark gates. On the compilation the candidate produced **10 wrong
same-team links, 2 same-team merges and 2 cut false merges** where V5.1 produced none, and
added a participant on a development clip **and on the validation clip**.

"Purity" is three independent gates, so attributing that to purity would have been a guess.
`scripts/player_identity_production_attribution.py` switched each off in turn:

- **the gallery gate was the sole cause of every regression** — with it off, the arm came out
  byte-identical to V5.1 on all three labelled clips;
- **the naming and exclusion gates had no measured effect on any metric** — and together they
  are what contains F-V6-1.

`purity_gates_gallery` was therefore changed to ship `false`, and round 2 was scored once.
Round 1 is kept as `production_selection_round1.json`.

**No declared threshold was moved and no gate was edited.** This was a mechanism decision
backed by an attribution experiment. `may_write_gallery` stays implemented and switchable,
because the rule is sound in principle and the measurement says this purity signal is not yet
good enough to drive it.

---

## 5. Hashes

Full set in `PRODUCTION_READINESS.json` under `hashes`: ten identity source files, the
configuration and its shipped digest, the ReID and OCR registries, the reviewer registry, the
benchmark script and results, the purity benchmark, the attribution run, the performance
record, the reproduction record, and the test module.

**`ground_truth: null`.** That one null is why this cannot be approved on evidence, whatever
the other 23 gates say.

---

## 6. What would change the verdict, in dependency order

1. **An annotation store capable of blind independent review** (F-ANN-1), then two scoped
   reviewers, blind annotation, recorded resolutions, and a frozen ground truth with its
   sha256. Unblocks 21, 22, 25 — and makes every other number mean something.
2. **Owner approval of the jersey provider.** Unblocks 24 and is what makes the candidate
   better than V5.1 in production rather than only in a benchmark.
3. **An explicit decision on gate PG10** (gates 07, 08): accept a candidate that improves
   safety without meeting the pre-declared recovery threshold, or keep developing. It must be a
   decision, not a relaxation.
4. **Either accept 1 false split on one clip, or reduce it** (gates 11, 12).
5. **Freeze**, then score the final test **once** (gates 32, 33).

Until then: `mode: legacy`.
