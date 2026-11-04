# Persistent player identity: benchmark

**Selection: `NO_ADMISSIBLE_ARM`.** Every arm fails gate G3 ("same-kit false merges must be
zero on the frozen safety set"). Four same-team merges on `upload_85833c4c32` are inherited
from the within-shot stage that every mode since V4 shares; nothing in this work removes them
(`PLAYER_IDENTITY_FAILURE_ANALYSIS.md` §1).

**What the benchmark does show:**

- The persistent manager without answers (E) equals V6-P exactly.
- With a person's answers (F, simulated), coverage and IDF1 rise on every clip that had
  uncertainty, and the answers caused **no** new false merge, cross-team merge, cut false merge,
  wrong teammate link, or previously-correct-turned-wrong observation.

The earlier V6-P benchmark this file replaces is archived as
`PLAYER_IDENTITY_V6P_BENCHMARK.md`.

Script: `scripts/persistent_identity_benchmark.py` →
`outputs/player_identity_benchmark/persistent_selection.json`. All gates are declared in the
script's docstring before any run. **All labels are MODEL-MADE.** The final test
`v4_test_compilation_900` was never read.

## 1. Arms, data, simulated user

| arm | what |
|---|---|
| A | legacy (production) |
| B | V5.1 |
| C | V6 as shipped (no model) |
| D | V6 + track purity (V6-P, no model) |
| **E** | **new persistent identity manager, automatic only** |
| **F1 / F2 / F4 / F8** | **E + 1 / 2 / 4 / 8 user answers per clip (SIMULATED)** |
| G | E + ReID: **no approved model**, so run evaluation-only with the registered candidate; cannot be admitted |
| H | E + jersey OCR: same, evaluation-only candidate |

**Data**: the frozen clips of every identity phase.

| role | clips |
|---|---|
| development | `upload_85833c4c32`, `heldout_compilation_560` |
| validation | `heldout_ashith_1000` |
| regression | `video5_s0`, `upload_acde4ff912`, `upload_0e46ae10d1` |
| label-free | two segments |

Dataset and ground-truth sha256 values are in `PERSISTENT_READINESS.json`.

**The simulated user** answers the review queue the way the frozen labels say, one answer at a
time, re-resolving after each (as a person sees the queue change):

- the labelled person of most of the segment's labelled observations;
- **skipped** when the segment's labels hold two people, or when the matching player's
  reference frames hold two people (a careful person would not trust that option);
- skipped when unlabelled;
- otherwise "not a player" or "new player" as the labels say.

**It measures the mechanism (how much each answer buys and whether it does damage), not human
accuracy.**

## 2. Per clip (brief section 25)

Columns: IDF1, ID precision, ID recall, coverage, switches, fragmentation, false merges
(same-team / cross-team), false splits, cut re-identification, cut false merges, wrong teammate
links, participants, background false players, answers used.

**`upload_85833c4c32`** (development, doubles, 11 cuts)

| arm | IDF1 | P | R | cov | sw | frag | FM (team/x) | FS | cut re-id | cut FM | wrong links | players | bg | answers |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A legacy | 0.312 | 0.491 | 0.228 | 0.465 | 11 | 9 | 6 (6/0) | 4 | 0/10 | 0 | – | 8 | 0 | – |
| B V5.1 | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | – |
| C V6 | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | – |
| D V6-P | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | – |
| **E** | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | – |
| F1 | 0.466 | 0.657 | 0.361 | 0.550 | 8 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | 1 |
| F2 | 0.513 | 0.685 | 0.410 | 0.599 | 9 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | 2 |
| F4 | 0.582 | 0.721 | 0.488 | 0.677 | 9 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | 4 |
| **F8** | **0.696** | **0.771** | **0.634** | **0.822** | 10 | 6 | 4 (4/0) | 3 | **8/10** | 0 | 0 | 7 | 0 | 8 |
| G | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | – |
| H | 0.409 | 0.618 | 0.305 | 0.494 | 8 | 6 | 4 (4/0) | 3 | 2/10 | 0 | 0 | 7 | 0 | – |

**`heldout_compilation_560`** (development, doubles, 19 cuts: the F-V5-1 / F-V6-1 clip)

| arm | IDF1 | P | R | cov | sw | frag | FM | FS | cut re-id | cut FM | wrong links | players | answers |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A legacy | 0.118 | 0.517 | 0.066 | 0.128 | 5 | 5 | 1 (1/0) | 3 | 0/68 | 0 | – | 8 | – |
| B / C / D / **E** | 0.121 | 1.000 | 0.064 | 0.064 | 0 | 0 | 0 | 0 | 0/68 | 0 | 0 | 4 | – |
| F1 | 0.231 | 1.000 | 0.131 | 0.131 | 0 | 0 | 0 | 0 | 2/68 | 0 | 0 | 4 | 1 |
| F2 | 0.321 | 1.000 | 0.191 | 0.191 | 0 | 0 | 0 | 0 | 4/68 | 0 | 0 | 4 | 2 |
| F4 | 0.413 | 1.000 | 0.260 | 0.260 | 0 | 0 | 0 | 0 | 7/68 | 0 | 0 | 4 | 4 |
| **F8** | **0.532** | **1.000** | 0.362 | 0.362 | 0 | 0 | **0** | 0 | **15/68** | **0** | **0** | 4 | 8 |
| G | 0.121 | 1.000 | 0.064 | 0.064 | 0 | 0 | 0 | 0 | 0/68 | 0 | 0 | 4 | – |
| H (jersey, unapproved) | 0.454 | 0.989 | 0.295 | 0.298 | 2 | 1 | 0 | 1 | 14/68 | 0 | 0 | 4 | – |

For reference, V6 with jersey reached 0.571 with 2 wrong teammate links
(`PLAYER_IDENTITY_V6_BENCHMARK.md`). **Eight answers beat the unapproved jersey model at
precision 1.000.**

**`heldout_ashith_1000`** (validation, doubles, 4 cuts): legacy 0.810. B–E, G, H: 0.997,
precision 1.000, 6/6 re-identified. **F2 0.999, F4 / F8 1.000** with 2–3 answers. 0 merges
everywhere.

**Regression clips**

| clip | legacy | B–E, G, H | F |
|---|---|---|---|
| `video5_s0` (singles, 4 cuts) | 0.805 | 0.862 (3 participants for 2 players) | F1 0.926; **F2–F8 1.000**, 6/6 re-identified, **participants 3 → 2** |
| `upload_acde4ff912` (doubles, no cuts) | 1.000 | 1.000 | 1.000; nothing to ask (0 answers) |
| `upload_0e46ae10d1` (singles) | 0.995 | 0.995 | 0.995 (answers given; nothing left to fix) |

**Label-free segments** (unconfirmed share; no answers simulated, since there are no labels to
simulate from):

| segment | A | B | D / E / G | H |
|---|---|---|---|---|
| dev compilation 120 | 0.930 | 0.969 | 0.969 | 0.928 |
| val Ashith 140 | 0.851 | 0.818 | 0.824 | 0.678 |

## 3. Scenarios, uncertainty, coverage at precision (brief section 23)

Over labelled player observations. "Uncertainty precision" is the share of observations left
uncertain whose forced best guess would have been wrong. "Uncertainty recall" is the share of
would-be-wrong guesses that were flagged uncertain.

| clip | arm | post-cut P / cov | occlusion P / cov | same-kit P / cov | user-confirmed n (P) | automatic-only P / cov | unc. P / R | cov @ P 0.99 |
|---|---|---|---|---|---|---|---|---|
| upload_85833 | E | 0.618 / 0.494 | 0.517 / 0.459 | 0.618 / 0.494 | 0 | 0.618 / 0.494 | 0.640 / 0.752 | 0.018 |
| upload_85833 | F8 | 0.771 / 0.822 | 0.739 / 0.848 | 0.771 / 0.822 | 4,485 (1.000) | 0.525 / 0.691 | 0.569 / 0.609 | 0.168 |
| compilation | E | – / 0.000 | 1.000 / 0.032 | 1.000 / 0.064 | 0 | 1.000 / 0.064 | 0.255 / 1.000 | 0.064 |
| compilation | F8 | 1.000 / 0.319 | 1.000 / 0.343 | 1.000 / 0.362 | 5,415 (1.000) | 1.000 / 0.003 | 0.208 / 1.000 | 0.362 |
| ashith | E | 1.000 / 0.999 | 1.000 / 0.969 | 1.000 / 0.993 | 0 | 1.000 / 0.993 | 0.011 / 1.000 | 0.993 |
| ashith | F8 | 1.000 / 0.999 | 1.000 / 0.999 | 1.000 / 0.999 | 1,898 (1.000) | 1.000 / 0.999 | 0.001 / 1.000 | 0.999 |
| video5 | E | 0.905 / 0.871 | 1.000 / 1.000 | – | 0 | 0.917 / 0.886 | 0.322 / 0.609 | 0.821 |
| video5 | F8 | 1.000 / 0.999 | 1.000 / 1.000 | – | 354 (1.000) | 1.000 / 0.999 | 0.003 / 1.000 | 0.999 |

**Doubles and singles are reported separately** (G5).

- Doubles: `upload_85833c4c32`, the compilation, Ashith, `upload_acde4ff912`.
- Singles: `video5_s0`, `upload_0e46ae10d1`.

**Reading the automatic-only drop on `upload_85833c4c32` under F8 (0.618 → 0.525).** It is
composition, not damage. The eight answers newly assigned **3,464 observations, every one
correct**:

- 2,617 directly confirmed;
- **732 automatic associations the anchors unlocked**;
- 115 propagated by teammate exclusion.

The correct reference segments move from "automatic" to "user reference", which lowers the
automatic group's average.

## 4. User-confirmation recovery (brief section 23)

The share of E's unresolved labelled observations an answer budget resolves correctly, and the
previously-correct observations it turned wrong:

| clip | F1 | F2 | F4 | F8 | made wrong (any budget) |
|---|---|---|---|---|---|
| `upload_85833c4c32` | 8.0 % | 15.1 % | 26.3 % | **47.3 %** (3,464 / 7,331 obs.) | **0** |
| compilation | 7.1 % | 13.6 % | 20.9 % | **31.9 %** (4,474 / 14,039) | **0** |
| Ashith | 0 % | 53.0 % | 89.4 % (3 answers) | 89.4 % | **0** |
| `video5_s0` | 60.5 % | **99.6 %** | 99.6 % | 99.6 % | **0** |

Skips on `upload_85833c4c32` (15 offered, 8 answered): 4× REFERENCE_HOLDS_TWO_PEOPLE, 1×
LABELS_HOLD_TWO_PEOPLE, 2× NO_LABEL. The automatic stage made 7 "players" for 4 people, and
some of their reference segments are impure.

## 5. Gates (pre-declared; G7, G8, G11, G12 from their own artefacts)

| gate | E | F1–F8 | G | H |
|---|---|---|---|---|
| G1 no regression on regression clips | PASS | PASS | PASS | PASS |
| G2 no cross-team false merges | PASS | PASS | PASS | PASS |
| **G3 same-kit false merges zero** | **FAIL** (4, `upload_85833c4c32`) | **FAIL** (same 4) | **FAIL** | **FAIL** |
| G4 cut recovery improves safely | PASS | PASS | PASS | PASS |
| G5 doubles evaluated, not regressed | PASS | PASS | PASS | PASS |
| G6 false merges ≤ production | PASS | PASS | PASS | PASS |
| G9 no unapproved model | PASS | PASS | **FAIL** | **FAIL** |
| G10 provenance complete | PASS | PASS | PASS | PASS |

G7 (latency), G8 (VRAM), G11 (end-to-end user confirmation) and G12 (regression tests and
reproduction) are in `PERSISTENT_READINESS.json` and `PLAYER_IDENTITY_PERFORMANCE.md`.

## 6. What this cannot show

- **Human accuracy.** The user is simulated from model-made labels, and the labels themselves
  are known to be wrong in places (`PLAYER_IDENTITY_V6_JERSEY.md` §5).
- **The label-free segments under answers.** There is nothing to simulate from.
- **The final test.** No arm is admissible, and no human ground truth exists.
