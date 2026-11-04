# Player identity: benchmark and ablation

**Selection: `NO_ADMISSIBLE_ARM`.** Ten of eleven pre-declared gates pass on every production
arm. One fails, so nothing is frozen and the final test was not run.

Script: `scripts/player_identity_production_benchmark.py --stage select` →
`outputs/player_identity_benchmark/production_selection.json`. Round 1 is kept as
`production_selection_round1.json`. Metric machinery is the V6 benchmark's, unchanged, so these
numbers are comparable with the V5.1 and V6 tables rather than a fresh measurement of the same
thing.

**All labels are model-made.** `v4_test_compilation_900` (the final test) was never read.

---

## 1. Arms and roles

| role | clips |
|---|---|
| DEVELOPMENT | `upload_85833c4c32`, `heldout_compilation_560` (the F-V5-1 / F-V6-1 clip) |
| VALIDATION | `heldout_ashith_1000` |
| REGRESSION | `video5_s0`, `upload_acde4ff912`, `upload_0e46ae10d1` |
| LABEL-FREE | `v4_dev_compilation_120` (dev), `v4_val_ashith_140` (val) |
| FINAL TEST | `v4_test_compilation_900` — untouched |

| arm | configuration |
|---|---|
| `A_V5_1` | V5.1 as shipped — baseline 1 |
| `V6` | V6 as shipped (both sources off, so == V5.1) — baseline 2 |
| `V6_D` | V6 with both sources on, benchmark-only — **the arm that failed F-V6-1** |
| `P0` | `v6_production`, purity gates on, both sources off |
| `P1` | P0 + jersey text |
| `P2` | P1 + identity embedding |
| `P3` | P2 + purity **splitting** (the fragmentation ablation) |

`V6_D` is in the table because the question is not "is the candidate better than V5.1" but
"does the purity gate remove F-V6-1 without removing what V6 bought". Only `P1` vs `V6_D`
answers that.

---

## 2. Gates (declared in the script before any run)

| gate | P0 | P1 | P2 | P3 |
|---|---|---|---|---|
| PG1 F-V6-1 contained | PASS | PASS | PASS | PASS |
| PG2 F-V5-1 not reintroduced | PASS | PASS | PASS | PASS |
| PG3 no cross-team merges or links | PASS | PASS | PASS | PASS |
| PG4 no regression vs V5.1 | PASS | PASS | PASS | PASS |
| PG5 no regression vs shipped V6 | PASS | PASS | PASS | PASS |
| PG6 validation | PASS | PASS | PASS | PASS |
| PG7 regression clips clean | PASS | PASS | PASS | PASS |
| PG8 fragmentation acceptable | PASS | PASS | PASS | PASS |
| PG9 background false players zero | PASS | PASS | PASS | PASS |
| **PG10 material cut recovery** | **FAIL** | **FAIL** | **FAIL** | **FAIL** |
| PG11 OCR cost reduced | PASS | PASS | PASS | PASS |
| admissible | no | no | no | no |

### Why PG10 fails

PG10 is a two-part gate: compilation coverage ≥ V5.1 + 0.10 **and** new-development
unconfirmed share ≤ V5.1 − 0.05.

- Coverage: **0.2981 vs V5.1's 0.0644 — +0.234, passes by a wide margin.**
- Unconfirmed share on `v4_dev_compilation_120`: **0.9276 vs V5.1's 0.9688 — −0.041, where
  −0.05 was required. A near-miss of 0.009.**

It was pre-declared and is not relaxed. One failing mandatory gate means
`NO_ADMISSIBLE_ARM`, whatever the margin.

---

## 3. The headline: `heldout_compilation_560`

Development, 19 cuts, doubles, same-kit teams — the clip that broke V5 (F-V5-1) and V6
(F-V6-1).

| | IDF1 | precision | recall | coverage | players | merges | same-team | cross-team | switches | frag. | re-id | cut false merges | **wrong same-team links** | OCR reads |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Legacy | 0.118 | 0.517 | 0.066 | 0.128 | 8 | 1 | 1 | 0 | 5 | 5 | 0/68 | 0 | – | – |
| V4 | 0.118 | 0.517 | 0.066 | 0.128 | 8 | 1 | 1 | 0 | 5 | 5 | 0/68 | 0 | – | – |
| V5 | 0.550 | 0.763 | 0.430 | 0.563 | 4 | 4 | 4 | 0 | 14 | 4 | 22/68 | **11** | **8** | – |
| V5.1 | 0.121 | 1.000 | 0.064 | 0.064 | 4 | 0 | 0 | 0 | 0 | 0 | 0/68 | 0 | 0 | – |
| V6 shipped | 0.121 | 1.000 | 0.064 | 0.064 | 4 | 0 | 0 | 0 | 0 | 0 | 0/68 | 0 | 0 | 0 |
| **V6_D** | 0.571 | 0.947 | 0.409 | 0.432 | 4 | 1 | 1 | 0 | 6 | 2 | 21/68 | **1** | **2** | 258 |
| **P1** | **0.454** | **0.989** | 0.295 | 0.298 | 4 | **0** | **0** | **0** | 2 | 1 | **14/68** | **0** | **0** | **167** |
| P2 | 0.436 | 0.988 | 0.280 | 0.283 | 4 | 0 | 0 | 0 | 2 | 1 | 13/68 | 0 | 0 | 167 |
| P3 | 0.436 | 0.988 | 0.280 | 0.283 | 4 | 0 | 0 | 0 | 2 | 1 | 13/68 | 0 | 0 | 167 |

**P1 against V6_D — the comparison this phase exists for.** The candidate gives up 0.117 IDF1
and 7 re-identifications, and in exchange:

- wrong same-team links **2 → 0**
- same-team merges **1 → 0**
- cross-cut false merges **1 → 0**
- precision **0.947 → 0.989**
- OCR reads **258 → 167 (−35%)**

**P1 against V5.1.** From 0/68 cut recoveries and 0.064 coverage to **14/68 and 0.298**, at
precision 0.989, with zero merges of any kind and zero wrong links. That is material recovery
bought without any safety cost — it is simply 0.009 short of what PG10 pre-declared as
"material" on the second of its two conditions.

**P2 and P3 are both slightly worse than P1.** The identity embedding subtracts (0.454 →
0.436), consistent with every earlier phase's finding that no local model separates same-kit
teammates. Purity splitting (P3) is byte-identical to P2 on every clip: at the shipped
threshold it makes no cuts.

---

## 4. Every other clip

**`upload_85833c4c32`** (development, 11 cuts, doubles) — the candidate is identical to V5.1 on
every metric, at **56 OCR reads against V6_D's 125 (−55%)**:

| | IDF1 | P | R | cov | players | merges | re-id | OCR |
|---|---|---|---|---|---|---|---|---|
| Legacy | 0.312 | 0.491 | 0.228 | 0.465 | 8 | 6 | 0/10 | – |
| V4 | 0.357 | 0.542 | 0.266 | 0.491 | 8 | 4 | 2/10 | – |
| V5 / V5.1 / V6 / V6_D | 0.409 | 0.618 | 0.305 | 0.494 | 7 | 4 | 2/10 | 0 / 125 |
| **P0 / P1 / P2 / P3** | **0.409** | 0.618 | 0.305 | 0.494 | **7** | 4 | 2/10 | 0 / **56** |

**`heldout_ashith_1000`** (validation): V5, V5.1, V6, V6_D and every production arm are
identical — IDF1 0.9967, precision 1.000, 6/6 re-identified, 0 merges, 4 players, 0 OCR reads.
Legacy and V4: 0.810, 3/6.

**Regression clips**: every production arm equals V5.1 exactly, with 0 OCR reads.

| clip | IDF1 | P | R | cov | players | re-id |
|---|---|---|---|---|---|---|
| `video5_s0` (singles) | 0.862 | 0.917 | 0.813 | 0.886 | 3 | 4/6 |
| `upload_acde4ff912` (doubles, no cuts) | 1.000 | 1.000 | 1.000 | 1.000 | 4 | – |
| `upload_0e46ae10d1` (singles) | 0.995 | 1.000 | 0.990 | 0.990 | 2 | 2/2 |

**Cross-team merges and cross-team wrong links: 0 everywhere, every arm, every clip.**

**Label-free** (share of in-court observations not confirmed; lower is better):

| segment | V5.1 | V6_D | P0 | P1 | P2 / P3 |
|---|---|---|---|---|---|
| `v4_dev_compilation_120` | 0.9688 | 0.769 | 0.9688 | **0.9276** | 0.7749 |
| `v4_val_ashith_140` | 0.818 | 0.769 | 0.8183 | 0.6775 | 0.7749 |

---

## 5. Round 1, and the one change made between rounds

Round 1 (`production_selection_round1.json`) scored **7 of 11** gates: PG2, PG4 and PG10
failed. On the compilation the candidate produced **10 wrong same-team links, 2 same-team
merges and 2 cut false merges** where V5.1 produced none, and it added a participant on
`upload_85833c4c32` **and on the validation clip**.

"Purity" is three independent gates, so attributing that to purity would have been a guess.
`scripts/player_identity_production_attribution.py` switched each off in turn
(`production_attribution.json`):

- **the gallery gate was the sole cause of every regression.** With it off, the arm came out
  byte-identical to V5.1 on all three labelled clips.
- **the naming and exclusion gates had no measured effect on any metric** — and together they
  are what contains F-V6-1.

So `purity_gates_gallery` was changed to ship **false**, and round 2 was scored once. PG2 and
PG4 moved to PASS; PG1 held.

This is one disclosed round, driven by an attribution experiment on a mechanism. **No declared
threshold was moved, and no gate was edited.** `may_write_gallery` remains implemented and
switchable: the rule is sound in principle, and the measurement says this purity signal is not
yet good enough to drive it.

---

## 6. What this benchmark cannot show

- **Accuracy against people.** Every label is model-made. Two jersey reads recorded in the V6
  phase contradict the labels themselves.
- **Independent evidence for the jersey path.** The validation clip needs no OCR (0 reads on
  every arm), so the jersey mechanism's correctness still rests on two development clips.
- **Whether the purity signal generalises.** 44 within-track identity changes, all on two
  clips; four other clips have none.
- **The final test.** Not run, because no arm is admissible and the human ground truth does not
  exist.
