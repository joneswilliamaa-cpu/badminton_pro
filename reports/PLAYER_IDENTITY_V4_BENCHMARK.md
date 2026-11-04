# Player identity V4 - benchmark

Benchmark `v4-benchmark/1` (`scripts/player_identity_v4_benchmark.py`). V4 was frozen in
`V4_PREREGISTRATION.json` after the development / regression selection and before any consumed
or new clip was scored by it.

**Label status.**

- Every label below is model-made.
- The development labels (v1.1) carry a documented self-review.
- The two consumed clips were V3's validation and test clips, so their outcome had been studied.
- **No result in this file is an independent held-out result.** The new final test is untouched
  and waits for human ground truth.

Arms:

- A = legacy (production)
- V3 = v3_rejected
- V4 = the shipped candidate configuration, which equals ablation arm F (see section 4)

## 1. Primary comparison: legacy vs V4

| clip | role | format | IDF1 A / V4 | IDP A / V4 | IDR A / V4 | coverage A / V4 |
|---|---|---|---|---|---|---|
| upload_85833c4c32 | development | doubles (compilation) | 0.312 / **0.357** | 0.491 / 0.542 | 0.228 / 0.266 | 0.465 / 0.491 |
| video5_s0 | regression | singles | 0.805 / 0.805 | 0.857 / 0.857 | 0.760 / 0.760 | 0.887 / 0.887 |
| upload_acde4ff912 | regression | doubles (junior) | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| upload_0e46ae10d1 | regression | singles (Tokyo) | 0.995 / 0.995 | 1.000 / 1.000 | 0.990 / 0.990 | 0.990 / 0.990 |
| heldout_compilation_560 | consumed validation | doubles (compilation) | 0.118 / 0.118 | 0.517 / 0.517 | 0.066 / 0.066 | 0.128 / 0.128 |
| heldout_ashith_1000 | consumed test | doubles | 0.810 / 0.810 | 1.000 / 1.000 | 0.680 / 0.680 | 0.680 / 0.680 |

| clip | switches A / V4 | fragmentation A / V4 | false merges A / V4 | false splits A / V4 | cross-team A / V4 | same-team A / V4 |
|---|---|---|---|---|---|---|
| development | 11 / **9** | 9 / **7** | 6 / **4** | 4 / **3** | 0 / 0 | 6 / **4** |
| video5 | 2 / 2 | 1 / 1 | 0 / 0 | 1 / 1 | 0 / 0 | 0 / 0 |
| junior | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Tokyo | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| consumed validation | 5 / 5 | 5 / 5 | 1 / 1 | 3 / 3 | 0 / 0 | 1 / 1 |
| consumed test | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

**Reading.**

- V4 improves the development clip, the one clip it was developed on.
- Everywhere else V4 equals legacy, number for number. On the consumed clips no crossing reached
  TRACKER_CONFLICT, so V4's assignment is legacy's plus uncertainty intervals.
- There is no evidence yet that V4 is more accurate than legacy on footage it was not developed
  on.

## 2. V3 for reference (rejected)

| clip | IDF1 legacy / V3 / V4 | coverage legacy / V3 / V4 |
|---|---|---|
| Tokyo singles | 0.995 / **0.214** / 0.995 | 0.990 / **0.120** / 0.990 |
| consumed test | 0.810 / **0.264** / 0.810 | 0.680 / **0.193** / 0.680 |
| development | 0.312 / 0.167 / 0.357 | 0.465 / 0.151 / 0.491 |
| junior | 1.000 / 0.987 / 1.000 | 1.000 / 0.975 / 1.000 |

V4 does not repeat the V3 failure figures (brief section 27).

## 3. V4-specific measures

**Tracker continuity.** A tracker-consistent interval is a run (>= 15 observations) of one raw
track with one labelled person.

| clip | intervals | preserved A / V3 / V4 | tracklets unnecessarily split A / V3 / V4 |
|---|---|---|---|
| development | 30 | 15 / 1 / 15 | 1 / 5 / 2 |
| video5 | 7 | 6 / 6 / 6 | 0 / 0 / 0 |
| junior | 5 | 5 / 4 / 5 | 0 / 1 / 0 |
| Tokyo | 2 | 0 / 0 / 0 | 2 / 1 / 2 |
| consumed validation | 65 | 7 / 4 / 7 | 3 / 3 / 3 |
| consumed test | 14 | 8 / 2 / 8 | 3 / 3 / 3 |

The legacy / V4 splits inside consistent intervals come from:

- shot-change cuts (Tokyo's camera cut at f226);
- legacy purity splits.

V4 adds one on development (a 3-member crossing).

**Crossings and reassociation (V4).**

| clip | crossings | PRESERVED | PRESERVED_UNCERTAIN | REASSOCIATED | CONFLICT | labelled swaps fixed | false reassociations |
|---|---|---|---|---|---|---|---|
| development | 42 | 11 | 29 | 2 (SWAP) | 0 | 2 / 5 | 0 / 40 continues |
| video5 | 3 | 2 | 1 | 0 | 0 | - | 0 / 3 |
| junior | 3 | 2 | 1 | 0 | 0 | - | 0 / 1 |
| Tokyo | 4 | 2 | 2 | 0 | 0 | - | 0 / 4 |
| consumed validation | 81 | 16 | 65 | 0 | 0 | 0 / 4 | 0 / 80 |
| consumed test | 78 | 23 | 55 | 0 | 0 | - | 0 / 34 |

Every unfixed labelled swap was NO_MEASURABLE_EVIDENCE (FAILURE_ANALYSIS F-V4-1).

**Identity conflicts and uncertainties** (frame-level share of labelled player observations):

| clip | uncertain A / V3 / V4 | conflict A / V3 / V4 | conflict tracklets A / V3 / V4 |
|---|---|---|---|
| development | 0.397 / 0.731 / 0.492 | 0.138 / 0.118 / 0.138 | 2 / 12 / 2 |
| video5 | 0 / 0 / 0.080 | 0 / 0 / 0 | 0 / 0 / 0 |
| junior | 0 / 0.025 / 0.025 | 0 / 0 / 0 | 0 / 0 / 0 |
| Tokyo | 0 / 0.069 / 0.264 | 0 / 0 / 0 | 0 / 0 / 0 |
| consumed validation | 0.872 / 0.914 / 0.895 | 0 / 0 / 0 | 0 / 0 / 0 |
| consumed test | 0.320 / 0.793 / 0.561 | 0 / 0.014 / 0 | 1 / 3 / 1 |

**Same-kit teammates.** Per team; each team wears one kit.

| clip | team | IDF1 A / V4 | coverage A / V4 | merges A / V4 | switches A / V4 |
|---|---|---|---|---|---|
| development | SHETTY | 0.303 / **0.392** | 0.395 / 0.385 | 3 / **1** | 4 / **2** |
| development | NAVY | 0.322 / 0.319 | 0.553 / 0.623 | 3 / 3 | 7 / 7 |
| consumed validation | NAVY | 0.113 / 0.113 | 0.114 / 0.114 | 0 / 0 | 2 / 2 |
| consumed validation | LIGHTBLUE | 0.122 / 0.122 | 0.144 / 0.144 | 1 / 1 | 3 / 3 |
| consumed test | YELLOW | 0.810 / 0.810 | 0.680 / 0.680 | 0 / 0 | 0 / 0 |
| junior | NAVY, RED | 1.0 / 1.0 | 1.0 / 1.0 | 0 / 0 | 0 / 0 |

The far BLACK pair of the consumed test is labelled at team level only.

**Cross-team merges.** 0 on every clip, all arms.

**Player count.**

| clip | expected | A | V4 | status |
|---|---|---|---|---|
| development | 4 | 8 | 8 | PLAYER_IDENTITY_ANOMALY |
| video5 | 2 | 3 | 3 | PLAYER_IDENTITY_ANOMALY |
| junior | 4 | 4 | 4 | PLAYER_COUNT_CONSISTENT |
| Tokyo | 2 | 2 | 2 | PLAYER_COUNT_CONSISTENT |
| consumed validation | 4 | 8 | 8 | PLAYER_IDENTITY_ANOMALY |
| consumed test | 4 | 4 | 4 | PLAYER_COUNT_UNCERTAIN (no format inferred; 4 participants is right for the doubles final) |

**Background false players.** 0 non-player observations with a participant id and 0 false
player identities on every clip.

## 4. Ablation (brief section 29)

| arm | dev IDF1 | dev merges | video5 IDF1 / participants | Tokyo IDF1 / participants | consumed test IDF1 | consumed val IDF1 |
|---|---|---|---|---|---|---|
| A legacy | 0.312 | 6 | 0.805 / 3 | 0.995 / 2 | 0.810 | 0.118 |
| B tracker continuity only | 0.325 | 7 (4 cross-team) | 0.577 / 6 | 0.754 / 4 | 0.513 | 0.115 |
| C + court | 0.284 | 6 (4 cross-team) | 0.577 / 6 | 0.754 / 4 | 0.554 | 0.126 |
| D + pose | 0.284 | 6 (4 cross-team) | 0.577 / 6 | 0.754 / 4 | 0.554 | 0.126 |
| E + appearance | 0.332 | 6 | 0.805 / 3 | 0.995 / 2 | 0.810 | 0.118 |
| **F + lower body** | **0.357** | **4** | 0.805 / 3 | 0.995 / 2 | 0.810 | 0.118 |
| G + temporal history | 0.357 | 4 | 0.805 / 3 | 0.995 / 2 | 0.810 | 0.118 |
| H + learned ReID | not run: no approved person-ReID model exists | | | | | |

**How to read the ablation.**

- B-D remove appearance from the whole layer, association included. Without a shirt channel,
  singles fragment (6 and 4 participants) and the development clip gets cross-team merges.
- Pose adds nothing over court geometry (C = D on every clip).

**Selection.** The rule was pre-declared in the script before the ablation ran, and applied to
development + regression only. It chose the simplest admissible arm within 0.01 of the best
development IDF1: **F**. G is identical on every metric.

- The shipped configuration reproduces F exactly (resolution documents equal on all four
  selection clips): `temporal_reassociation: false`.
- The consumed columns were computed after the freeze and played no part in the choice.

## 5. Performance

See PLAYER_IDENTITY_V4_PERFORMANCE.md.

## 6. New footage

The new footage: development 120-300 s and final test 900-1080 s of the compilation, and
validation 140-320 s of the Ashith & Amrutha final. None of these segments had been processed
by the identity system. The source videos are the same as two earlier clips, so the players and
venues are not independent of the consumed clips.

- No human label exists, so no accuracy number exists.
- The final test clip has perception records only. The identity layer has not run on it and
  must not before `FROZEN_V4_HUMAN.json` exists. The benchmark refuses it.
- Label-free diagnostics for the development and validation segments are in
  `v4_results_newfootage.json` (section 7).

## 7. New footage: label-free diagnostics

Denominator: real in-court observations of the raw tracks; it is the same for every arm.

| clip | arm | participant-id coverage | not certain | conflict | participants | V4 crossings |
|---|---|---|---|---|---|---|
| v4_dev_compilation_120 (16,626 obs, 12 cuts) | legacy | 0.070 | 0.930 | 0 | 6 (anomaly) | - |
| | V3 | 0.041 | 0.950 | 0 | 6 | - |
| | V4 | 0.103 | 0.919 | 0 | 6 (anomaly) | 15 preserved, 67 preserved uncertain |
| v4_val_ashith_140 (13,933 obs, 13 cuts) | legacy | 0.149 | 0.834 | 0.011 | 5 (uncertain) | - |
| | V3 | 0.134 | 0.854 | 0.000 | 5 | - |
| | V4 | 0.149 | 0.869 | 0.011 | 5 (uncertain) | 15 preserved, 34 preserved uncertain |

**Under both legacy and V4, 85-93% of in-court player observations on the new footage carry no
confirmed participant identity.** These are diagnostics, not accuracy: no label exists.

The cause is measured, not inferred. The largest share of unassigned observations is
`IDENTITY_UNCERTAIN: AMBIGUOUS_MARGIN`:

- 9,807 of 15,466 on the development clip;
- 4,653 of 11,857 on validation.

After each of the 12-13 camera cuts per clip, the returning tracklet fits two same-kit teammates
about equally, so it is left unassigned rather than guessed. Next come
`RESEMBLES_PROVISIONAL_IDENTITY` and `BELOW_THRESHOLD_NEAR_MISS`.

V4 changes crossings within a shot. It does not touch re-association across cuts, so it cannot
move this. See FAILURE_ANALYSIS F-V4-6.

The final test segment has the same structure: it is from the same compilation. Expect the same
from both modes when it is labelled.

