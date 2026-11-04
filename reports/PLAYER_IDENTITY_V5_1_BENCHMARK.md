# Player identity V5.1 - benchmark

**Benchmark.** `v5_1-benchmark/1` (`scripts/player_identity_v5_1_benchmark.py --stage select`).
Record: `outputs/player_identity_benchmark/v5_1_selection.json`.

**Labels and roles.**

- Every label is model-made.
- The development clips were used to calibrate:
  - `upload_85833c4c32`;
  - `heldout_compilation_560`, the F-V5-1 clip. It was consumed by V3, V4 and V5, so no V5.1
    number on it is held-out evidence.
- The validation clip (`heldout_ashith_1000`) and the regression clips were not used to fit
  anything.
- **The final test (`v4_test_compilation_900`) was not run** (no identity output of it exists).
- **No number here is an independent held-out result.**

**Protocol.**

- Declared in `V5_1_PROTOCOL.json` before any V5.1 arm ran.
- Three development bug fixes followed, found by synthetic tests. They are recorded as protocol
  amendments, and the calibration and this run were repeated on the fixed code.

## 1. Arms (brief section 29)

| arm | adds | parameters (development rule) |
|---|---|---|
| A | V5 (frozen) | - |
| B | identity inertia | switch_margin 0.0641 |
| C | + switch cost | switch_cost 0.05 |
| D | + temporal confirmation | declared: 30-frame windows, >= 2 windows, 0.75 support |
| E | + same-kit protection | appearance_dominance_limit 0.3546; kit = the 0.80 guard |
| F | + adaptive body crops | declared: min_visibility 0.80 |
| G | + ReID | **NOT_RUN**: no approved person-ReID model |

**The shipped `mode: v5_1` configuration is arm E** (adaptive crops off).

## 2. Development / validation gates and the selection (pre-declared)

| gate | B | C | D | E | F |
|---|---|---|---|---|---|
| DG1 F-V5-1 fixed (0 wrong links, 0 cross-cut false merges, both dev clips) | FAIL | FAIL | FAIL | **PASS** | **PASS** |
| DG2 no cross-team merge | PASS | PASS | PASS | PASS | PASS |
| DG3 no regression vs V4 (IDF1 -0.02, participants, same-team merges) | FAIL | FAIL | FAIL | PASS | PASS |
| DG4 validation (re-id >= V4, 0 cut merges, 0 wrong) | PASS | PASS | PASS | PASS | PASS |
| DG5 regression clips clean | PASS | PASS | PASS | PASS | PASS |
| DG6 cut recovery retained (unconfirmed share < V4 on new footage) | PASS | PASS | PASS | **FAIL** | **FAIL** |

**SELECTION: no admissible arm. V5.1 is not frozen.**

- The arms that keep cut recovery (B-D) do not fix F-V5-1.
- The arms that fix F-V5-1 (E-F) lose cut recovery on same-kit compilation footage: worse than
  V4 there.

## 3. Every clip - legacy / V4 / V5 / V5.1 (shipped, arm E) (brief section 39)

### 3.1 Identity metrics

| clip (role) | arm | IDF1 | IDP | IDR | coverage | switches | frag. | false merges | false splits |
|---|---|---|---|---|---|---|---|---|---|
| upload_85833c4c32 (dev) | legacy | 0.312 | 0.491 | 0.228 | 0.465 | 11 | 9 | 6 | 4 |
| | V4 | 0.357 | 0.542 | 0.266 | 0.491 | 9 | 7 | 4 | 3 |
| | V5 | 0.407 | 0.612 | 0.305 | 0.500 | 8 | 6 | 4 | 3 |
| | **V5.1** | **0.409** | **0.618** | 0.305 | 0.494 | 8 | 6 | 4 | 3 |
| heldout_compilation_560 (dev, F-V5-1) | legacy | 0.118 | 0.517 | 0.066 | 0.128 | 5 | 5 | 1 | 3 |
| | V4 | 0.118 | 0.517 | 0.066 | 0.128 | 5 | 5 | 1 | 3 |
| | V5 | 0.550 | 0.763 | 0.430 | 0.563 | 14 | 4 | 4 | 4 |
| | **V5.1** | **0.121** | **1.000** | 0.064 | **0.064** | **0** | 0 | **0** | 0 |
| heldout_ashith_1000 (validation) | legacy / V4 | 0.810 | 1.000 | 0.680 | 0.680 | 0 | 0 | 0 | 0 |
| | V5 | 0.997 | 1.000 | 0.993 | 0.993 | 0 | 0 | 0 | 0 |
| | **V5.1** | **0.997** | 1.000 | 0.993 | 0.993 | 0 | 0 | 0 | 0 |
| video5_s0 (regression, singles) | legacy / V4 | 0.805 | 0.857 | 0.760 | 0.887 | 2 | 1 | 0 | 1 |
| | V5 / **V5.1** | 0.862 | 0.917 | 0.813 | 0.886 | 1 | 1 | 0 | 1 |
| upload_acde4ff912 (regression, doubles) | all | 1.000 | 1.000 | 1.000 | 1.000 | 0 | 0 | 0 | 0 |
| upload_0e46ae10d1 (regression, singles) | all | 0.995 | 1.000 | 0.990 | 0.990 | 0 | 0 | 0 | 0 |

### 3.2 Merges, count and cut recovery

| clip (role) | arm | same-team merges | cross-team merges | participants (expected) | background false players | cut re-id | cut false merges |
|---|---|---|---|---|---|---|---|
| upload_85833c4c32 (dev) | legacy | 6 | 0 | 8 (4) | 0 | 0/10 | 0 |
| | V4 | 4 | 0 | 8 | 0 | 2/10 | 0 |
| | V5 | 4 | 0 | 7 | 0 | 2/10 | 0 |
| | **V5.1** | 4 | 0 | 7 | 0 | 2/10 | 0 |
| heldout_compilation_560 (dev, F-V5-1) | legacy | 1 | 0 | 8 (4) | 0 | 0/68 | 0 |
| | V4 | 1 | 0 | 8 | 0 | 0/68 | 0 |
| | V5 | 4 | 0 | 4 | 0 | 22/68 | 11 |
| | **V5.1** | **0** | 0 | **4** | 0 | **0/68** | **0** |
| heldout_ashith_1000 (validation) | legacy / V4 | 0 | 0 | 4 (4) | 0 | 3/6 | 0 |
| | V5 | 0 | 0 | 4 | 0 | 6/6 | 0 |
| | **V5.1** | 0 | 0 | 4 | 0 | **6/6** | 0 |
| video5_s0 (regression, singles) | legacy / V4 | 0 | 0 | 3 (2) | 0 | 3/6 | 0 |
| | V5 / **V5.1** | 0 | 0 | 3 | 0 | 4/6 | 0 |
| upload_acde4ff912 (regression, doubles) | all | 0 | 0 | 4 (4) | 0 | no cuts | - |
| upload_0e46ae10d1 (regression, singles) | all | 0 | 0 | 2 (2) | 0 | 2/2 | 0 |

**Same-kit (per-team) metrics.** See PLAYER_IDENTITY_V5_1_SAME_KIT.md.

**Frozen continuity episodes.** Identical for V4, V5 and V5.1:

- dev split: SAME recall 0.50, precision 1.0, 0 false merges;
- test split: SAME recall 0.40, precision 1.0, 0 false merges.

## 4. All arms on the F-V5-1 clip (heldout_compilation_560)

| arm | IDF1 | coverage | cross-cut links right / WRONG / unverifiable | cut false merges | same-team merges | switches | re-identified |
|---|---|---|---|---|---|---|---|
| V5 | 0.550 | 0.563 | 27 / **8** / 3 | 11 | 4 | 14 | 22/68 |
| B | 0.552 | 0.556 | 27 / **7** / 3 | 11 | 4 | 12 | 22/68 |
| C | 0.697 | 0.722 | 37 / **5** / 7 | 12 | 4 | 18 | 29/68 |
| D | 0.585 | 0.581 | 30 / **6** / 3 | 6 | 4 | 14 | 22/68 |
| E | 0.121 | 0.064 | 0 / **0** / 0 | 0 | 0 | 0 | 0/68 |
| F | 0.121 | 0.064 | 0 / **0** / 0 | 0 | 0 | 0 | 0/68 |

**Inertia and the switch cost raise the total correct links.**

- C has the highest IDF1 of any arm: the tracker's continuity is right more often than not.
- It also keeps teammate swaps (5 WRONG), because the tracker hands teammates over at 38% of this
  clip's cuts.

**Only the same-kit rule removes the swaps.** At its development-calibrated limit it removes
every same-kit link on this clip, the right ones with the wrong ones.

## 5. New footage (label-free)

| clip | arm | unconfirmed share | confirmed coverage after the first cut | participants |
|---|---|---|---|---|
| v4_dev_compilation_120 | legacy | 93.0% | 0.030 | 6 |
| | V4 | 91.9% | 0.052 | 6 |
| | V5 | 83.8% | 0.136 | 4 |
| | B / C / D | 83.8% / 81.9% / 84.1% | 0.136 / 0.156 / 0.133 | 4 |
| | **V5.1 (E)** / F | **96.9%** / 96.9% | 0.000 | 4 |
| v4_val_ashith_140 | legacy | 85.1% | 0.102 | 5 |
| | V4 | 88.6% | 0.087 | 5 |
| | V5 | 57.4% | 0.423 | 5 |
| | B / C / D | 57.4% / 56.8% / 63.8% | 0.423 / 0.429 / 0.354 | 5 |
| | **V5.1 (E)** / F | **81.8%** / 83.9% | 0.160 | 5 |

V5.1 decisions on the new development segment (arm E, chains):

| decision | chains |
|---|---|
| SAME_KIT_CONFLICT_UNRESOLVED | 22 |
| CROSS_CUT_AMBIGUOUS | 12 |
| TEMPORAL_CONFIRMATION_FAILED | 9 |
| V4_UNCERTAIN_NOT_FOUNDED | 4 |
| IDENTITY_SWITCH_REJECTED | 1 |
| ASSIGNMENT_AGAINST_OWN_EVIDENCE | 1 |
| CROSS_CUT_CONFIRMED | 0 |

## 6. F-V5-1 before / after

| | V5 | V5.1 (shipped) |
|---|---|---|
| wrong same-kit cross-cut links (development clips) | 8 | **0** |
| cross-cut false merges (compilation) | 11 | **0** |
| same-team merges (compilation) | 4 | **0** |
| right cross-cut links (compilation) | 27 | 0 |
| returning players re-identified (compilation) | 22/68 | 0/68 |
| teammate swaps rejected | - | 22 chains SAME_KIT_CONFLICT_UNRESOLVED on the new development segment |

**F-V5-1 is gone on the development data. On the same-kit compilations, so is cut recovery.**

- The evidence available cannot tell these teammates apart.
- V5.1 now says so (IDENTITY_UNCERTAIN) instead of guessing.
- On clips with distinguishable kits or clean broadcasts (validation, video5, Tokyo), V5.1 keeps
  every V5 gain.
