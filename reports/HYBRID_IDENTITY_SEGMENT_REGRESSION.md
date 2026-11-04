# Hybrid identity: segment fix regression (before / after)

**Every label is MODEL-MADE.** The "user" in arms E / Eu is simulated from those labels. Nothing
here is human-validated, and nothing here generalizes beyond these clips.

- **What the clips are:**
  - `upload_85833c4c32` is the **development** clip the two failures came from;
  - the other five informed the design too (`HYBRID_IDENTITY_SEGMENT_FIX.md` §14), so they are
    development evidence for v3, not held-out evidence.
- **The final test clip** `v4_test_compilation_900` was not read.

Status after the fix: **NOT_READY_FOR_PRODUCTION** (13 of 18 gates). The layer is still off, and
production identity is still legacy.

## 0. Bottom line

1. **Both known failures are handled; neither is separated.**
   - No identity covers both people any more. Both cases go from STILL_MERGED to **UNRESOLVED**:
     the frames on each side of the swap are distinct identity segments, but are left for the
     user to confirm.
   - Same-team false merges on the dev clip: **2 → 0**.
2. **The automatic stage on the dev clip makes no wrong-person decision any more.**
   - All 1,385 automatic observations are the correct person.
   - Identity precision is 0.502 → 0.763. The remainder is that person **split** across two
     identities (P7 / P8), which the metric charges as imprecision.
3. **The cost is large where teammates cross often and nothing was wrong:**

   | clip | automatic IDF1 | with 3 simulated answers |
   |---|---|---|
   | validation | 0.954 → **0.157** | 0.981 → 0.201 |
   | `upload_acde4ff912` | 1.000 → 0.705 | |
   | `upload_0e46ae10d1` | 0.995 → 0.759 | |

   The evidence the stack measures cannot tell those crossings from the dev clip's swap
   (`HYBRID_IDENTITY_SAME_TEAM_FAILURE_ANALYSIS.md` §5).
4. **No new false merge, wrong confirmed identity or gallery poisoning** on any clip, in any arm.
5. **Gates:**
   - H2 and H4 go from FAIL to **PASS**; H1 still FAILS (the split above).
   - Readiness goes from 11 to **13 / 18**.
6. **Legacy, V5.1, V6-P and the persistent arm are identical before and after.** Fix off equals
   policy v2 decision for decision on all 8 clips.

## 1. Provenance

| record | measured | code fingerprint | config digest |
|---|---|---|---|
| before: `outputs/hybrid_identity/hybrid_benchmark_before_segment_fix.json` | 2026-10-09 03:38 | `5da86230620ae30e…` (resolver `hybrid_resolver/1`) | `99f0d143407772cc…` |
| after: `outputs/hybrid_identity/hybrid_benchmark.json` | 2026-10-09 (final run) | `ed655152fc633eae…` (resolver `hybrid_resolver/2`) | `04e2861d804dbeb3…` |
| paired variants: `outputs/hybrid_identity/segment_regression.json` | 2026-10-09 09:03 | `ed655152fc633eae…` | before `880e1f5a…`, jump_only `944865f7…`, all_crossings `f573a297…`, after `ace8fc60…` |
| performance: `outputs/hybrid_identity/hybrid_performance.json` (before: `…_before_segment_fix.json`) | 2026-10-09, alone on the host | `ed655152…` | — |
| tests: `outputs/hybrid_identity/test_results.json` (before: `…_before_segment_fix.json`) | 2026-10-09 | `ed655152…` | — |

**Hashes:**
- Full code fingerprint: `ed655152fc633eae5d40e86754c59f6c97fd00d313118f3a183c8ef8720f27d9`.
- Shipped `config/hybrid_identity.yaml`: sha256 `62929f03d291e802…`; loaded digest
  `d7019ad979fb9e8e…` (`enabled: false`).
- `config/player_identity.yaml` (production, `mode: legacy`, not modified): sha256
  `6109858ecd2bd18d…`.

**Commands** (repository root, `.venv313`):

```
python scripts/hybrid_identity_segment_regression.py   # the two cases, 4 paired variants, every affected segment
python scripts/hybrid_identity_benchmark.py            # the development benchmark (arms A-E, gates H1-H12)
python scripts/hybrid_identity_performance.py          # fresh-process timing, run alone
python scripts/hybrid_identity_tests.py                # hybrid tests + 20 existing modules vs the baseline
python scripts/hybrid_identity.py readiness            # R01-R18
```

## 2. The two known failures

Dev clip, hybrid arm D (automatic only). The labels are those of each identity segment's
observations.

**Case 1: P2 on `T12.0`.** Before: STILL_MERGED. After: **UNRESOLVED**.

| identity segment | frames | before | after | labels |
|---|---|---|---|---|
| `T12.0/I0` | 66–706 (before) / 66–160 (after) | AUTO P2 | NEEDS_CONFIRMATION (UNVERIFIED_CROSSING_IN_TRACKER_SEGMENT) | before NAVEEN 118 + BEARD 440 / after NAVEEN 92 |
| `T12.0/I1` TRANSITION | 161–248 | — | UNKNOWN | NAVEEN 26 + BEARD 43 (the swap, 187–205) |
| `T12.0/I2` BETWEEN | 249–323 | — | NEEDS_CONFIRMATION | BEARD 71 |
| `T12.0/I3` TRANSITION | 324–390 | — | UNKNOWN | BEARD 67 (a crossing without a swap) |
| `T12.0/I4` AFTER | 391–706 | — | NEEDS_CONFIRMATION | BEARD 259 |

**Case 2: P8 on `T35.2`.** Before: STILL_MERGED. After: **UNRESOLVED**.

| identity segment | frames | before | after | labels |
|---|---|---|---|---|
| `T35.2/I0` | 3129–3229 | AUTO P8 | NEEDS_CONFIRMATION (IDENTITY_CARRIED_ACROSS_TRACK_JUMP, carried from T35.0 past T35.1) | NAVEEN 83 |
| `T35.0/I0..I2` | 2790–3124 | AUTO P8 (WHOLE) | NEEDS / UNKNOWN / NEEDS (unverified crossings E34, E35 with track 34) | BEARD 313: **a false split, the cost** |

- **The boundary sits on the change.** Case 1's real change (NAVEEN to frame 186, BEARD from
  frame 206) lies inside the TRANSITION `T12.0/I1`, and each part around it is one person.
- **Case 2 alone (`jump_only`):** T35.2 is withheld, while T35.0 stays automatic and correct.
- **What shipped v3 adds for case 2:** v3 also cuts T35.0 at two same-half crossings that
  turned out benign. That is the general cost below.

## 3. The development benchmark, per clip

Columns: IDF1 / IDP / IDR, coverage, false merges (same-team / cross-team), false splits,
identity switches, fragmentation, and resolver seconds (latency of the arm, in-process).

### Arm D — automatic only

| clip (role) | | IDF1 | IDP | IDR | coverage | false merges | false splits | id switches | frag. | resolver s |
|---|---|---|---|---|---|---|---|---|---|---|
| `upload_85833c4c32` (dev) | before | 0.1823 | 0.5024 | 0.1113 | 0.2216 | 2 (2 / 0) | 2 | 3 | 3 | 2.32 |
| | **after** | 0.1771 | **0.7632** | 0.1001 | 0.1312 | **0** | 1 | 1 | 1 | 2.31 |
| `heldout_compilation_560` (dev) | before | 0.0636 | 1.0000 | 0.0329 | 0.0329 | 0 | 0 | 0 | 0 | 4.34 |
| | **after** | 0.0315 | 1.0000 | 0.0160 | 0.0160 | 0 | 0 | 0 | 0 | 4.41 |
| `heldout_ashith_1000` (validation) | before | 0.9543 | 1.0000 | 0.9127 | 0.9127 | 0 | 0 | 0 | 0 | 2.79 |
| | **after** | **0.1567** | 1.0000 | 0.0850 | **0.0850** | 0 | 0 | 0 | 0 | 2.83 |
| `video5_s0` (regression) | before | 0.8966 | 1.0000 | 0.8126 | 0.8126 | 0 | 0 | 0 | 0 | 0.10 |
| | **after** | 0.8966 | 1.0000 | 0.8126 | 0.8126 | 0 | 0 | 0 | 0 | 0.11 |
| `upload_acde4ff912` (regression) | before | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0 | 0 | 0 | 0.20 |
| | **after** | 0.7047 | 1.0000 | 0.5441 | 0.5441 | 0 | 0 | 0 | 0 | 0.20 |
| `upload_0e46ae10d1` (regression) | before | 0.9949 | 1.0000 | 0.9899 | 0.9899 | 0 | 0 | 0 | 0 | 0.12 |
| | **after** | 0.7589 | 1.0000 | 0.6115 | 0.6115 | 0 | 0 | 0 | 0 | 0.12 |

### Arm E — 3 simulated answers (the shipped budget)

| clip | | IDF1 | IDP | coverage | false merges | questions | the user's own coverage | resolver s |
|---|---|---|---|---|---|---|---|---|
| dev `upload_85833c4c32` | before | 0.1823 | 0.5024 | 0.2216 | 2 | 3 | 0.000 | 1.45 |
| | **after** | 0.1771 | 0.7632 | 0.1312 | **0** | 3 | 0.000 | 1.71 |
| `heldout_compilation_560` | before | 0.1852 | 1.0000 | 0.1020 | 0 | 3 | 0.299 | 6.06 |
| | **after** | 0.0418 | 1.0000 | 0.0213 | 0 | 3 | 0.075 | 2.40 |
| `heldout_ashith_1000` | before | 0.9810 | 1.0000 | 0.9627 | 0 | 2 | 0.988 | 3.09 |
| | **after** | **0.2006** | 1.0000 | 0.1115 | 0 | 3 | **0.136** | 0.77 |
| `video5_s0` | before / after | 0.8966 | 1.0000 | 0.8126 | 0 | 1 | 0.999 | 0.01 |
| `upload_acde4ff912` | before | 1.0000 | 1.0000 | 1.0000 | 0 | 1 | 1.000 | 0.01 |
| | **after** | 0.7047 | 1.0000 | 0.5441 | 0 | 1 | 1.000 | 0.01 |
| `upload_0e46ae10d1` | before | 0.9949 | 1.0000 | 0.9899 | 0 | 1 | 0.990 | 0.01 |
| | **after** | 0.9447 | 1.0000 | 0.8953 | 0 | 3 | 0.802 | 0.01 |

### Arm Eu — unbounded simulated answers

| clip | | IDF1 | IDP | coverage | false merges | questions | the user's own coverage |
|---|---|---|---|---|---|---|---|
| dev | before | 0.3793 | 0.7021 | 0.3702 | 2 | 10 | 0.533 |
| | **after** | 0.3675 | **0.8819** | 0.2632 | **0** | 13 | 0.474 |
| `heldout_compilation_560` | before → after | 0.4145 → 0.2825 | 1.0 → 1.0 | 0.2614 → 0.1645 | 0 → 0 | 20 → 20 | 0.760 → 0.479 |
| `heldout_ashith_1000` | before → after | 0.9810 → 0.6298 | 1.0 → 1.0 | 0.9627 → 0.4596 | 0 → 0 | 2 → 12 | 0.988 → 0.813 |
| `video5_s0` | before → after | 0.8966 → 0.8966 | 1.0 → 1.0 | 0.8126 → 0.8126 | 0 → 0 | 1 → 1 | 0.999 → 0.999 |
| `upload_acde4ff912` | before → after | 1.0000 → 0.7047 | 1.0 → 1.0 | 1.0000 → 0.5441 | 0 → 0 | 1 → 1 | 1.000 → 1.000 |
| `upload_0e46ae10d1` | before → after | 0.9949 → 0.9447 | 1.0 → 1.0 | 0.9899 → 0.8953 | 0 → 0 | 1 → 3 | 0.990 → 0.802 |

- **Answers buy back less than before.**
  - An answer about one piece of a split segment stays on that piece. That is deliberate: a
    swap may have happened at the boundary.
  - So the user confirms pieces one by one. On the validation clip, 12 answers give back 0.81 of
    the user's own coverage (2 answers gave 0.99 before).
- **The cost of answering, in every arm and on every clip:**
  - 0 observations made wrong by an answer;
  - 0 wrong identities after confirmation;
  - 0 poisoned gallery entries.
- **Unchanged arms.** Arms A (legacy), B (V5.1), C (V6-P) and the persistent arm are
  **identical before and after** on every metric.

## 4. Attribution: four paired variants (`segment_regression.json`)

IDF1 / IDP / coverage / false merges, arm D, identical data:

| clip | before (v2) | jump rule only | every unverified crossing (first design) | **shipped v3** |
|---|---|---|---|---|
| dev `upload_85833c4c32` | 0.1823 / 0.5024 / 0.2216 / **2** | 0.1834 / 0.5208 / 0.2137 / 1 | 0.1793 / 0.8552 / 0.1171 / 0 | 0.1771 / 0.7632 / 0.1312 / **0** |
| `heldout_compilation_560` | 0.0636 / 1.0 / 0.0329 / 0 | 0.0636 / 1.0 / 0.0329 / 0 | 0.0315 / 1.0 / 0.0160 / 0 | 0.0315 / 1.0 / 0.0160 / 0 |
| `heldout_ashith_1000` | 0.9543 / 1.0 / 0.9127 / 0 | 0.9543 / 1.0 / 0.9127 / 0 | 0.1567 / 1.0 / 0.0850 / 0 | 0.1567 / 1.0 / 0.0850 / 0 |
| `video5_s0` | 0.8966 / 1.0 / 0.8126 / 0 | same | 0.4632 / 1.0 / 0.3014 / 0 | 0.8966 / 1.0 / 0.8126 / 0 |
| `upload_acde4ff912` | 1.0 / 1.0 / 1.0 / 0 | same | 0.7047 / 1.0 / 0.5441 / 0 | 0.7047 / 1.0 / 0.5441 / 0 |
| `upload_0e46ae10d1` | 0.9949 / 1.0 / 0.9899 / 0 | same | 0.0000 / — / 0.0000 / 0 | 0.7589 / 1.0 / 0.6115 / 0 |

- **The jump rule alone** removes case 2 at no measured cost: it fires on exactly 1 segment
  across all 8 clips.
- **The unverified-crossing rule** removes case 1. Its cost is everywhere teammates cross. The
  same-half condition recovers `video5_s0` fully and `0e46` partly, but not the validation clip,
  where the crossings are same-half teammates.

## 5. Question units that held two people

**Mixed units** are identity segments the system could name or ask about (every part except a
transition) whose labels are not ≥ 90 % one person.

| clip | before | after |
|---|---|---|
| dev | 2 (the AUTO merge `T12.0`; UNKNOWN `T10.4`: SHETTY 308 + PARTNER_BLUEKIT 230) | **0** |
| `heldout_compilation_560` | 5 (3 UNKNOWN, 2 NEEDS) | 4 (1 UNKNOWN, 3 NEEDS) |
| the other four | 0 | 0 |

- **Why it matters:** a mixed unit is where one honest "Yes, this is me" would confirm two
  people and write a mixed HIGH-trust gallery entry.
- **What remains:** four on the compilation, all at changes neither rule can see:
  - `T4.4/I0` has no recorded crossing at all;
  - `T33.2/I0`'s only crossing was **verified** by V4, so its change is elsewhere;
  - in `T14.1/I6` and `T36.1/I2` the person change lies **outside** V4's crossing windows, so
    the piece between two boundaries still holds both people (SHETTY / PARTNER_LB).

## 6. Every affected segment

Every identity segment that a v3 boundary or jump carry produced is listed in
`segment_regression.json` → `clips.<clip>.affected_segments`. Each entry carries:
- its frames and its decision before and after;
- its boundary evidence: V4 per-pair verdicts, channels, evidence frames and court sides;
- the jump carry details;
- its labelled people.

| clip | identity segments affected (in tracker segments) | from crossings / jump carry | automatic observations withheld | of which one-person / mixed segments |
|---|---|---|---|---|
| dev `upload_85833c4c32` | 72 (29) | 71 / 1 | 1,004 | 8 / 1 |
| `heldout_compilation_560` | 152 (57) | 152 / 0 | 254 | 3 / 0 |
| `heldout_ashith_1000` | 68 (15) | 68 / 0 | **8,611** | 39 / 0 |
| `video5_s0` | 0 | 0 / 0 | 0 | — |
| `upload_acde4ff912` | 4 (2) | 4 / 0 | 579 | 3 / 0 |
| `upload_0e46ae10d1` | 5 (2) | 5 / 0 | 224 | 3 / 0 |
| `v4_dev_compilation_120` (unlabelled) | 156 (56) | 156 / 0 | 237 | — |
| `v4_val_ashith_140` (unlabelled) | 76 (27) | 76 / 0 | 2,049 | — |

- **Most affected segments were never automatic.** Uncertain rows get boundaries too (§5).
- **What was withheld was mostly correct.** Of the withheld automatic segments with labels, 56
  were one person (correct before) and 1 was mixed (the case-1 merge).

## 7. Gates and readiness

Benchmark gates are unchanged in definition. Before → after:

| gate | before | after | why it still fails |
|---|---|---|---|
| H1 AUTO precision ≥ 0.95 on every labelled clip | FAIL (dev 0.5024) | **FAIL** (dev 0.7632) | BEARD split across two automatic identities (P7 / P8). Every automatic observation is the right person, but identity precision charges the smaller half (328 observations) |
| H2 withholds ≥ 80 % of the persistent arm's wrong observations | FAIL (0.3558) | **PASS** (0.8352) | |
| H3 no AUTO below policy | PASS | PASS | |
| H4 same-team false merges 0 | FAIL (2) | **PASS** (0) | |
| H5–H12 | PASS | PASS | |

**Readiness** (`HYBRID_READINESS.json`, `HYBRID_IDENTITY_READINESS.md`): NOT_READY_FOR_PRODUCTION.

| | gates passing | failing |
|---|---|---|
| before | 11 / 18 | R01, R02, R04, R07, R11, R12, R13 |
| after | **13 / 18** | R01 (H1), R07 (no real user), R11 / R12 (no blind human ground truth), R13 (no final benchmark) |

No gate was edited, relaxed or skipped. The pre-fix readiness record is kept as
`outputs/hybrid_identity/HYBRID_READINESS_before_segment_fix.json`.

## 8. Experiments, latency, tests

- **Correction experiment:** a wrong first answer, then "this isn't me", then the right answer.
  - It still ends **identical to the clean run**.
  - Under v3 the simulated user (SHETTY) is shown no option of themselves. The right answer is
    "None of these is me", which exposed a service defect, now fixed (test 49).
  - The harness learned to build the clean run for that answer.
- **Cross-video and shadow:** cross-video is unchanged (the one profile carry still has no
  confirmed features), and shadow records reproduce.
- **Latency:** hybrid resolution per clip is unchanged within noise (§3, and the four variants
  in `segment_regression.json`).
- **End to end, fresh processes, alone on the host:**

  | session | hybrid adds | FPS drop | one answer | peak RSS | policy |
  |---|---|---|---|---|---|
  | `upload_85833c4c32` (120 s) | 9.43 → 9.62 s | 0.353 → 0.360 % | 2.30 → 2.30 s | 222 MB | LONG: within (≤ 1 %) |
  | `upload_acde4ff912` (10 s) | 1.34 → 1.32 s | 1.00 → 0.99 % | — | 167 MB | SHORT: within (≤ 10 s) |
  | `upload_0e46ae10d1` (10 s) | 0.98 → 0.97 s | 0.69 → 0.68 % | 0.12 → 0.12 s | 164 MB | SHORT: within |

  No torch, no CUDA, no VRAM.
- **Tests:**
  - **Hybrid: 50 / 50.** Tests 1–37 are unchanged; 38–50 are new.
  - **20 existing identity and dashboard modules:** 773 / 776, with **0 new failures** against
    the pre-change baseline. The 3 failures are the baseline's own: coach_dashboard test_16,
    dashboard_pillars test_44, interactive_dashboard test_28.
  - **Total:** 823 passed, 3 failed.

## 9. Synthetic regression fixtures (`src/tests/test_hybrid_identity.py`)

Each world runs with the fix **off**, where it must reproduce the merge, and **on**, where it
must not.

| test | world | off | on |
|---|---|---|---|
| 38 | same-kit teammates swap at a crossing V4 cannot measure | **merge reproduced** (one AUTO identity covers both people) | split; transition UNKNOWN; each part one person, NEEDS; evidence and resolver version recorded |
| 39 | same-kit swap, lower body only (V4: contradiction not strong) | V6-P already splits | both boundary sources recorded on one transition |
| 40 | same-kit crossing **without** a swap, unmeasurable / measured | AUTO / AUTO | **unresolved, never forced** / unchanged (verified: no boundary) |
| 41 | cross-team crossing; different-kit swap V4 re-associates | — | identical to off; no merge; no unverified boundary |
| 42 | a track jumps 2 m onto a same-kit teammate | **merge reproduced** | NEEDS (carry from T1.0 recorded); the jump the base re-associated is untouched; TELEPORT past a blip is flagged; a decisive own match is deferred to; the user's own anchor wins |
| 43 | a "me" on one part | — | stays on that part; no anchor to the base; no automatic gallery entry from any part or non-automatic segment |
| 44 | a statement made under v2, read under v3 | applies | **not re-targeted**; listed as not applied; the service asks about the re-cut segment again |
| 45 | configuration | — | the switch restores v2 behaviour; typos refused |
| 46 | two crossings in one tracker segment | — | BEFORE / TRANSITION / BETWEEN / TRANSITION / AFTER, positional ids, an exact partition |
| 47 | legacy | — | byte-identical with the fix on and off; production section is legacy |
| 48 | pair on opposite halves / same half / near the net / unmeasured / own pair verified | — | not split / split / split / split / not split; every crossing considered is recorded |
| 49 | "None of these is me" after a correction | — | not a conflict; choosing the corrected player again is refused |
| 50 | uncertain and off-court rows | — | uncertain rows split, never an identity; off-court rows never split |

## 10. What this does not show

1. **Human accuracy.** The labels are model-made, and the simulated user answers from them.
2. **Generalization.** One development clip produced both failures. Every clip here informed
   the design.
3. **That case 1 can be resolved automatically.** It cannot with the evidence the stack
   measures. The fix stops asserting it.
4. **Changes outside V4's unverified crossings.** Neither rule sees a swap that V4 never grouped
   into a crossing, verified wrongly, or that falls outside the crossing window. The four
   remaining mixed units on `heldout_compilation_560` are of these kinds (§5).

## 11. The choice this leaves

| configuration | dev same-team merges | validation automatic IDF1 | when to prefer it |
|---|---|---|---|
| **shipped v3** (`segment_boundaries` as in §10 of the fix report) | **0** | 0.157 | when no identity may be asserted across an unverified crossing. This is the brief's rule ("ambiguous boundaries remain unresolved"), and the only setting that handles both known failures |
| jump rule only (`unverified_crossings: false`) | 1 (case 1 remains) | 0.954 | when automatic coverage on clean footage matters more than the case-1 class |
| v2 (`segment_boundaries.enabled: false`, `ask_when_no_player_is_automatic: false`) | 2 | 0.954 | rollback of the fix only |

**What would remove the cost rather than trade it.** Each is out of scope here, and none exists
yet:
- evidence that tells same-kit teammates apart at a crossing (an approved person
  re-identification model, or jersey numbers);
- "Are these all you?" over the pieces of one split segment, so a user confirms them in one
  answer and checks the boundary at the same time;
- blind human ground truth to measure either.
