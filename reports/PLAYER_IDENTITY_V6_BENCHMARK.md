# Player Identity V6: benchmark and ablation

**Selection: NO_ADMISSIBLE_ARM.** No V6 arm passes all pre-declared development and validation
gates, so V6 is not frozen and the final test was not run.

- The jersey arms (C/D/E) deliver the first material camera-cut recovery since V5 without V5's
  damage: on the F-V5-1 clip, IDF1 goes from 0.121 to 0.571 at precision 0.947.
- They fail DG1/DG3 on **2 wrong teammate links**, caused by one impure chain (§4).
- The embedding arm (B) changes nothing.

Script: `scripts/player_identity_v6_benchmark.py --stage select` →
`outputs/player_identity_benchmark/v6_selection.json`. Round 1 is kept as
`v6_selection_round1.json`. **All labels are model-made**; the final test
`v4_test_compilation_900` was never read (no identity output of it exists).

## 1. Roles and arms

| role | clips |
|---|---|
| DEVELOPMENT | `upload_85833c4c32`, `heldout_compilation_560` (the F-V5-1 clip) |
| VALIDATION | `heldout_ashith_1000` |
| REGRESSION | `video5_s0`, `upload_acde4ff912`, `upload_0e46ae10d1` |
| LABEL-FREE | `v4_dev_compilation_120` (development), `v4_val_ashith_140` (validation) |
| FINAL TEST | `v4_test_compilation_900`: untouched |

| arm | configuration |
|---|---|
| A | V5.1 as shipped (the baseline; = V6 with both sources off) |
| B | A + identity embedding (`person_detector_dinov2_backbone`, benchmark-only) |
| C | A + jersey text (`qwen3_vl_8b_ollama`, benchmark-only) |
| D | A + embedding + jersey |
| E | D + adaptive body crops |

Legacy, V4 and V5 run on the same loaded clips. B–E use `v6.evaluation_only`: their providers
are LICENCE_VERIFIED_NOT_APPROVED, so **none of them could be frozen even if admissible**
(DG7).

## 2. Gates (pre-declared in the script before any run)

| gate | B | C | D | E |
|---|---|---|---|---|
| DG1: F-V5-1 not reintroduced (0 WRONG same-team cut links and 0 cut false merges, both dev clips) | PASS | **FAIL** (2 WRONG, 1 cut false merge) | **FAIL** | **FAIL** |
| DG2: 0 cross-team merges / WRONG links, every labelled clip | PASS | PASS | PASS | PASS |
| DG3: no regression vs V5.1 (IDF1 ≥ −0.02, participants ≤, same-team merges ≤) | PASS | **FAIL** (team merges 1 vs 0) | **FAIL** | **FAIL** |
| DG4: validation (re-ids ≥ V5.1, 0 cut false merges, 0 WRONG) | PASS | PASS | PASS | PASS |
| DG5: regression clips clean | PASS | PASS | PASS | PASS |
| DG6: material cut recovery (F-V5-1 coverage ≥ V5.1 + 0.10 **and** new-dev unconfirmed ≤ V5.1 − 0.05) | **FAIL** | PASS | PASS | PASS |
| admissible | no | no | no | no |

This is the same dilemma as V5.1 (`PLAYER_IDENTITY_V5_1_FAILURE_ANALYSIS.md`): one gets zero
teammate swaps **or** material cut recovery, not both. V6 moves the trade-off a long way, from
V5's 8 WRONG links at 0.56 coverage to 2 WRONG links at 0.43 coverage, but it does not remove it.

## 3. Final comparison (brief section 49): Legacy / V4 / V5 / V5.1 / V6

V6 below is arm **D** (both sources, the reference candidate). B equals V5.1 everywhere; C and E
are within 0.015 of D (§1 of the selection file).

**heldout_compilation_560** (development, F-V5-1 clip, 19 cuts, doubles, same-kit teams)

| | IDF1 | precision | recall | coverage | switches | frag. | false merges | false splits | same-kit IDF1 | same-kit cov. | teammate swaps | cross-team | cut recovery (re-id) | cut false merges | players | background |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Legacy | 0.118 | 0.517 | 0.066 | 0.128 | 5 | 5 | 1 | 3 | 0.118 | 0.128 | – | 0 | 0/68 | 0 | 8 | 0 |
| V4 | 0.118 | 0.517 | 0.066 | 0.128 | 5 | 5 | 1 | 3 | 0.118 | 0.128 | – | 0 | 0/68 | 0 | 8 | 0 |
| V5 | 0.550 | 0.763 | 0.430 | 0.563 | 14 | 4 | 4 | 4 | 0.550 | 0.563 | **8** | 0 | 22/68 | **11** | 4 | 0 |
| V5.1 | 0.121 | 1.000 | 0.064 | 0.064 | 0 | 0 | 0 | 0 | 0.121 | 0.064 | 0 | 0 | 0/68 | 0 | 4 | 0 |
| **V6 (D)** | **0.571** | **0.947** | 0.409 | 0.432 | 6 | 2 | 1 | 2 | **0.571** | 0.432 | **2** | 0 | **21/68** | 1 | 4 | 0 |

**upload_85833c4c32** (development, 11 cuts, doubles)

| | IDF1 | P | R | cov | sw | frag | FM | FS | swaps | x-team | re-id | players |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Legacy | 0.312 | 0.491 | 0.228 | 0.465 | 11 | 9 | 6 | 4 | – | 0 | 0/10 | 8 |
| V4 | 0.357 | 0.542 | 0.266 | 0.491 | 9 | 7 | 4 | 3 | – | 0 | 2/10 | 8 |
| V5 | 0.407 | 0.612 | 0.305 | 0.500 | 8 | 6 | 4 | 3 | 0 | 0 | 2/10 | 7 |
| V5.1 | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 | 3 | 0 | 0 | 2/10 | 7 |
| V6 (D) | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 | 3 | 0 | 0 | 2/10 | 7 |

125 OCR reads here changed nothing: the founding names were not readable (§4 of the failure
analysis).

**heldout_ashith_1000** (validation, 4 cuts, doubles): V5, V5.1 and every V6 arm are
identical. IDF1 0.997, precision 1.0, 6/6 re-identified, 0 merges, 4 players, **0 OCR reads**
(no same-kit conflict to resolve). Legacy and V4: IDF1 0.810, 3/6.

**Regression clips**: every V6 arm equals V5.1 exactly, with 0 OCR reads.

| clip | IDF1 | P | R | cov | re-id | players |
|---|---|---|---|---|---|---|
| `video5_s0` (singles) | 0.862 | 0.917 | 0.813 | 0.886 | 4/6 | 3 |
| `upload_acde4ff912` (doubles, no cuts) | 1.000 | 1.000 | 1.000 | 1.000 | – | 4 |
| `upload_0e46ae10d1` (singles) | 0.995 | 1.000 | 0.990 | 0.990 | 2/2 | 2 |

Legacy and V4 on `video5_s0`: 0.805.

**Label-free** (share of in-court observations not confirmed; lower is better):

| segment | Legacy | V4 | V5 | V5.1 | B | C | D | E |
|---|---|---|---|---|---|---|---|---|
| `v4_dev_compilation_120` (dev) | 0.930 | 0.919 | 0.838 | 0.969 | 0.969 | 0.878 | 0.881 | **0.866** |
| `v4_val_ashith_140` (val) | 0.851 | 0.886 | 0.574 | 0.818 | 0.818 | **0.665** | 0.769 | 0.790 |

Participants were 4 on the dev segment and 5 on the validation segment (as with V5.1).

### Confirmed / uncertain / conflict / unassigned (brief section 48)

Frame states of the labelled observations on the compilation:

| | CONFIRMED | UNCERTAIN | RECOVERY_PENDING | CONFLICT |
|---|---|---|---|---|
| V5 | 2,758 | 9,498 | 2,749 | 0 |
| V5.1 | 802 | 14,203 | 0 | 0 |
| V6 (D) | 1,780 | 10,792 | 2,433 | 0 |

V6 does not convert uncertainty into confidence wholesale. Most of the clip stays uncertain,
because only one team's founding name was ever readable.

## 4. Why DG1 fails

One impure chain: a tracker swap inside a shot (`PLAYER_IDENTITY_V6_FAILURE_ANALYSIS.md`,
F-V6-1).

- Track 33 is NAVEEN for frames 20373–20768 and VISHWANATHAN for 20770–20945 (the model-made
  labels record the swap).
- V4 does not split it, so chain C15.P63 contains both men.
- Its back-facing keyframes come from the VISHWANATHAN half, and the jersey consensus reads
  "YSWANATHAN" (support 2). The crop at frame 20858 visibly reads "VISWANATHAN", so the read
  is right.
- V6 applies the name to the whole chain. V5.1's exclusion rule then gives the teammate chain
  C15.P62 the other identity.
- Result: 2 WRONG same-team links against the chain-majority labels, plus 1 same-team merge.
- Cross-team: 0, as everywhere.

## 5. Development amendments (disclosed)

1. **Name matcher**, after the jersey benchmark (`PLAYER_IDENTITY_V6_JERSEY.md` §6). Block
   ≥ 4 letters; country and sponsor words are not names.
2. **`jersey.founding_max_reads: 12`**, after round 1.
   - In round 1 every jersey arm equalled V5.1 on the compilation (0/68): with 4 reads, the
     founding chains' names stayed AMBIGUOUS, so no name could ever bind (bootstrap deadlock).
   - A founding chain names the player for every later decision. It now reads up to 3× the
     ordinary budget.
   - On the development clip 8, 12 and 16 reads give the same outcome. The value is set by
     the principle, not fitted.
   - Round 1 is kept (`v6_selection_round1.json`, `v6_benchmark_select_round1.log`).

Both changes were made on development evidence. The pre-declared gates were not changed.
No further rule was added after round 2: the remaining failure (an impure chain) is a V4
tracking problem, and tuning the jersey rules on the same two clips until DG1 passes would
fit the gate, not the problem.

## 6. What this benchmark cannot show

- **Accuracy against people.** Every label is model-made. Two jersey reads (the
  `PARTNER_BLUEKIT` scene and track 33's second half) show the labels themselves are imperfect.
- **Independent evidence for the jersey path.** The validation clip never needed OCR (0 reads).
  Only the label-free validation segment exercised it (unconfirmed 0.818 → 0.665 for arm C),
  and that measures confidence, not correctness.
- **The final test**: not run, because no arm is admissible (and the human ground truth does
  not exist).
