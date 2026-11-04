# Hybrid persistent player identity: benchmark

> **Policy v2 numbers.** This report describes the benchmark before the same-team merge fix.
> The run it describes is kept as `outputs/hybrid_identity/hybrid_benchmark_before_segment_fix.json`.
> Policy v3 (the current code) is measured in `HYBRID_IDENTITY_SEGMENT_REGRESSION.md`, and
> `outputs/hybrid_identity/hybrid_benchmark.json` now holds the v3 run.

Source: `scripts/hybrid_identity_benchmark.py` → `outputs/hybrid_identity/hybrid_benchmark.json`
(measured 2026-10-09 03:38; hybrid config digest `99f0d143…`, code fingerprint `5da86230…`).

**Every label is MODEL-MADE.** No blind human ground truth exists
(`IDENTITY_GT_READINESS.md`: GROUND_TRUTH_NOT_READY). The "user" in arm E is SIMULATED from
those labels: E measures the mechanism (how many questions, what each one buys, what can go
wrong), never human accuracy, and it is not user validation. The final-test clip
`v4_test_compilation_900` was not read.

## 1. Arms (brief section 34)

| arm | what |
|---|---|
| A | legacy (production) |
| B | V5.1 |
| C | V6-P |
| (E′) | the persistent manager, no answers, which equals C: the base the hybrid layer wraps |
| **D** | hybrid, automatic only (no question answered) |
| **E** | hybrid + simulated user at the shipped budget (`max_per_video` 3) |
| **Eu** | hybrid + simulated user, no budget (until the system has nothing left to ask, cap 20) |
| **F** | hybrid + REAL user: **NOT MEASURED**, because no real user has answered anything |

**The simulated user** is the labelled player with the most labelled observations on each clip.
They answer the system's own questions from the labels:

- **Which player are you?** The option whose frames are ≥ 90 % them. If every option is ≥ 90 %
  someone else, "None of these is me"; otherwise "Not sure".
- **Is this you?** ≥ 90 % them → yes; ≥ 90 % someone else → not me; mixed or unlabelled → not
  sure.

## 2. Results per clip

Columns: IDF1 · ID precision · ID recall · coverage · false merges (same-team / cross-team) ·
false splits · ID switches · fragmentation · players · re-identified after cuts.

**`upload_85833c4c32`**: DEVELOPMENT, doubles, 120 s, 11 cuts. User SHETTY.

| arm | IDF1 | IDP | IDR | cov | FM (team/x) | FS | sw | frag | players | re-id |
|---|---|---|---|---|---|---|---|---|---|---|
| A legacy | 0.312 | 0.491 | 0.228 | 0.465 | 6 (6/0) | 4 | 11 | 9 | 8 | 0/10 |
| B V5.1 | 0.409 | 0.618 | 0.305 | 0.494 | 4 (4/0) | 3 | 8 | 6 | 7 | 2/10 |
| C V6-P | 0.409 | 0.618 | 0.305 | 0.494 | 4 (4/0) | 3 | 8 | 6 | 7 | 2/10 |
| **D hybrid auto** | 0.182 | 0.502 | 0.111 | 0.222 | **2 (2/0)** | 2 | **3** | **3** | 7 | 2/4 |
| **E (3 questions)** | 0.182 | 0.502 | 0.111 | 0.222 | 2 (2/0) | 2 | 3 | 3 | 7 | 2/4 |
| **Eu (10 questions)** | 0.379 | **0.702** | 0.260 | 0.370 | 2 (2/0) | 2 | 3 | 3 | 7 | 2/7 |

**`heldout_compilation_560`**: DEVELOPMENT, doubles, 180 s, 19 cuts. User NAVEEN.

| arm | IDF1 | IDP | IDR | cov | FM | FS | sw | players | re-id |
|---|---|---|---|---|---|---|---|---|---|
| A legacy | 0.118 | 0.517 | 0.066 | 0.128 | 1 (1/0) | 3 | 5 | 8 | 0/68 |
| C V6-P | 0.121 | 1.000 | 0.064 | 0.064 | 0 | 0 | 0 | 4 | 0/68 |
| **D** | 0.064 | 1.000 | 0.033 | 0.033 | 0 | 0 | 0 | 4 | 0/34 |
| **E (3 questions)** | **0.185** | 1.000 | 0.102 | 0.102 | 0 | 0 | 0 | 4 | 2/34 |
| **Eu (20 questions)** | **0.415** | 1.000 | 0.261 | 0.261 | 0 | 0 | 0 | 4 | 13/49 |

**`heldout_ashith_1000`**: VALIDATION, mixed doubles, 180 s, 4 cuts. User PONNAPPA.

| arm | IDF1 | IDP | IDR | cov | FM | players | re-id |
|---|---|---|---|---|---|---|---|
| A legacy | 0.810 | 1.000 | 0.680 | 0.680 | 0 | 4 | 3/6 |
| C V6-P | 0.997 | 1.000 | 0.993 | 0.993 | 0 | 4 | 6/6 |
| **D** | 0.954 | 1.000 | 0.913 | 0.913 | 0 | 4 | 6/6 |
| **E (2 questions)** | **0.981** | 1.000 | 0.963 | 0.963 | 0 | 4 | 6/6 |

**Regression clips.**

| clip | A legacy IDF1 | C V6-P IDF1 / IDP | **D** IDF1 / IDP | E | questions |
|---|---|---|---|---|---|
| `video5_s0` (singles, 25 s) | 0.805 | 0.862 / 0.917 | **0.897 / 1.000** (0 switches, 0 splits, was 1/1) | = D | 1 |
| `upload_acde4ff912` (doubles, 10 s) | 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | = D | 1 |
| `upload_0e46ae10d1` (singles, 10 s) | 0.995 | 0.995 / 1.000 | 0.995 / 1.000 | = D | 1 |

**Label-free clips (shadow):** `v4_dev_compilation_120`, `v4_val_ashith_140`.

- Assigned by both production and hybrid: 523 and 2,006 observations, **0 disagreements after
  mapping**.
- Hybrid coverage 0.030 / 0.275 against production 0.068 / 0.148.
- Shadow records reproduce (identical content hash).

## 3. The user's own identity (the product metric)

| clip | questions (E) | answers | user found? | user coverage | wrong identity after confirmation | previously correct now wrong |
|---|---|---|---|---|---|---|
| `upload_85833c4c32` | 3 | not sure, none of these, not me | **no** | 0.00 | — | 0 |
| — unbounded | 10 | + 5 yes, 2 not me | yes | 0.53 | **0** | 0 |
| `heldout_compilation_560` | 3 | Player A, yes, yes | yes | 0.30 | **0** | 0 |
| — unbounded | 20 | + 8 yes, 4 not sure, 5 not me | yes | 0.76 | **0** | 0 |
| `heldout_ashith_1000` | 2 | Player B, yes | yes | **0.99** | **0** | 0 |
| `video5_s0` | 1 | Player B | yes | **1.00** | **0** | 0 |
| `upload_acde4ff912` | 1 | Player A | yes | **1.00** | **0** | 0 |
| `upload_0e46ae10d1` | 1 | Player A | yes | **0.99** | **0** | 0 |

- **Questions per video:** median 1.5. Per minute: 0.7 (180 s match) to 6 (10 s clips).
- **Answers never broke an identity:** 0 observations correct in D and wrong in E or Eu, on every
  clip.

## 4. Experiments

**Cross-video** (the same labelled people in two spans of one compilation):

| user | from → to | profile | outcome |
|---|---|---|---|
| SHETTY | 85833 → 560 | none (the user was never found in video 1 within budget) | — |
| SHETTY | 560 → 85833 | 2 anchors | NO_MATCH (colour similarity 0.84 < 0.90): asked "Which player?" as usual |
| NAVEEN | 85833 → 560 | 1 anchor | NO_MATCH (0.25): the TRUE player looked nothing alike in colour; found by "Which player?" |
| NAVEEN | 560 → 85833 | 3 anchors | **PROPOSED the WRONG player** (similarity 0.97, margin 0.62). The user said "not me" and nothing was linked, but the question was spent and the user was not found within budget (without the profile they were) |

**0 automatic cross-video links** (none is allowed on colour alone). On this footage, colour
proposals were not useful: kits change between rallies and teams share colours.

**Correction** (`upload_85833c4c32`, run through the real service and store):

- The simulated user (BEARD) first picked the wrong player, then said "this isn't me", then
  picked the right one.
- The **final decisions equal those of a run that never made the mistake**.
- 1 anchor and 1 gallery entry were invalidated; 8 decisions changed, 94 did not.
- Only 1 of the 8 changes is linked to the corrected statement EXPLICITLY. The other 7 changed
  through the base resolver's global re-assignment (implicit dependency), and all 7 returned to
  the clean run's values.

**Gallery poisoning:** 0 of the LOW-trust entries the policy admitted are labelled as anyone
other than the user (2 admitted on ashith, 1 on 0e46, 0 elsewhere).

## 5. Gates (declared in the script before it ran)

| gate | D | E | why |
|---|---|---|---|
| H1 AUTO precision ≥ 0.95 every clip | **FAIL** | **FAIL** | `upload_85833c4c32`: 0.502 |
| H2 D withholds ≥ 80 % of the base's wrong observations | **FAIL** | — | `upload_85833c4c32`: 36 % of 1,990 (`video5_s0`: 100 % of 108) |
| H3 no AUTO below the policy | PASS | PASS | |
| H4 same-team false merges 0 | **FAIL** | **FAIL** | `upload_85833c4c32`: 2 (down from 4 in V6-P and 6 in legacy) |
| H5 cross-team merges 0 | PASS | PASS | |
| H6 camera cuts: 0 cut false merges, 0 WRONG teammate links | PASS | PASS | |
| H7 coverage never bought with merges | — | PASS | |
| H8 an answer never breaks identity | — | PASS | 0 on every clip and budget |
| H9 0 wrong identity after confirmation | — | PASS | |
| H10 0 poisoned gallery entries | PASS | PASS | |
| H11 0 cross-video links on colour alone | PASS | PASS | |
| H12 shadow reproduces | PASS | PASS | |

**The three failures are one cause:** the two same-team merges the automatic stage still makes on
the development clip. `HYBRID_IDENTITY_FAILURE_ANALYSIS.md` §1 explains it.

## 6. What the numbers say

- **Safety first, as designed.** Against V6-P, the automatic stage:
  - halves the same-team merges on the development clip (4 → 2) and its switches (8 → 3);
  - removes the singles clip's switch and split (`video5_s0` precision 0.92 → 1.00);
  - never adds a false merge anywhere.
  
  It pays in coverage where the base is uncertain: 0.49 → 0.22 and 0.06 → 0.03 on the
  development clips, and 0.99 → 0.91 on validation.
- **Questions buy back what was withheld, without mistakes.** On clean footage, 1–2 answers give
  the user's own identity 0.99–1.00 coverage. On the hard compilation, 3 answers triple coverage
  at precision 1.00, and 20 answers reach 0.26, against 0.06 for V6-P.
- **The budget of 3 is too small for the hardest clip.** The user had no confident automatic
  segment there, so 3 questions could not find them; 10 did.
- **Nothing here is evidence about humans.** Every row is model-made labels plus a simulated
  user.
