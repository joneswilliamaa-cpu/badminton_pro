# Player identity V5.1 - F-V5-1 failure audit

**Written before any V5.1 code change (brief section 3).**

**What was traced.** The frozen V5 resolver (mode `v5`, files unchanged) was replayed on the
clip where F-V5-1 was found, `heldout_compilation_560`, by
`scripts/player_identity_v5_1_failure_trace.py`.

- A subclass records each joint assignment as it happens, before the batch writes to any gallery:
  - every candidate pair, all score components and infeasibility reasons;
  - the joint solution and per-pair margins;
  - per-30-frame-window evidence;
  - every gallery write.
- The replay equals the stored V5 benchmark resolution exactly
  (`replay_equals_stored_v5_resolution: true`).
- Records:
  - `outputs/player_identity_benchmark/v5_1_failure_trace_heldout_compilation_560.json`;
  - `outputs/player_identity_benchmark/v5_1_failure_trace_upload_85833c4c32.json`;
  - `outputs/player_identity_benchmark/v5_1_evidence_audit.json`;
  - `outputs/player_identity_benchmark/v5_1_cut_continuity.json`.

**Label status.**

- The labels are model-made. Their header says so: a visual review of crop sheets by
  claude-opus-5-5, "NOT a human reviewer".
- One contested range (scene 10) was re-checked against the label protocol's own cues, on the
  crops listed in section 2.2. The label held: T1 shows "VISHWANATHAN" printed on the shirt at
  f19450 and f19520, and T13 shows NAVEEN's blue knee supports.
- That check is a diagnosis. It is not ground truth.

**Players.** The clip is one doubles match in two kits:

| kit | players |
|---|---|
| NAVY | VISHWANATHAN, NAVEEN |
| LIGHTBLUE | SHETTY, PARTNER_LB |

V5 founded one persistent player per person in the first scene:

| V5 player | founded by |
|---|---|
| V1 | VISHWANATHAN |
| V2 | NAVEEN |
| V3 | PARTNER_LB |
| V4 | SHETTY |

In this report a decision is WRONG when it joins a chain to a player founded by someone else.

## 1. Timeline

There are 19 camera cuts, all `HARD_CUT_PIXELS`, with confidence 0.69-0.95 (NOT_VALIDATED).

V5 made 38 cross-cut confirmations:

| verdict | count |
|---|---|
| right | 27 |
| WRONG | 8 |
| unverifiable | 3 |

The 8 wrong ones are four swapped pairs, each in one scene:

| # | cut frame | scene | team | chains (labelled person) | V5 assignment | how decided | joint margin |
|---|---|---|---|---|---|---|---|
| 1 | 17808 | 5 | LIGHTBLUE | C5.P23 (PARTNER_LB), C5.P24 (SHETTY) | P23 -> V4 (SHETTY), P24 -> V3 (PARTNER_LB) | first pass, confirmed | 0.202 |
| 2 | 19111 | 10 | NAVY | C10.P42 (VISHWANATHAN), C10.P44 (NAVEEN) | P42 -> V2, P44 -> V1 | first pass, confirmed | 0.158 |
| 3 | 20590 | 15 | NAVY | C15.P62 (VISHWANATHAN), C15.P63 (NAVEEN 179 + VISHWANATHAN 175 obs) | P62 -> V2, P63 -> V1 | **temporal recovery** (first pass was right but ambiguous, margin 0.034) | 0.561 / 0.600 |
| 4 | 21178 | 17 | NAVY | C17.P71 (NAVEEN), C17.P73 (VISHWANATHAN) | P71 -> V1, P73 -> V2 | first pass, confirmed | 0.166 |

## 2. The four failures, with matrices

All scores are V5 component scores at the moment of the assignment.

| abbreviation | meaning |
|---|---|
| app | shirt |
| low | lower body (shorts, shins, shoes) |
| gal | gallery centroid |
| court | court half |
| hist | recency |
| raw | unmapped cosine similarity |

### 2.1 Pair 1 - scene 5 (LIGHTBLUE): the true pair was infeasible, and one-to-one forced the swap

**Before the cut.**

- V3 (PARTNER_LB) and V4 (SHETTY) were each confirmed on scenes 0 and 4.
- V4's gallery held only 2 samples.
- The tracker swapped the two persons at this cut: raw track T4 carried SHETTY in scene 4 and
  PARTNER_LB in scene 5; T6 carried the reverse.

**Candidate matrix:**

| chain (person) | vs V3 PARTNER_LB | vs V4 SHETTY |
|---|---|---|
| C5.P23 (PARTNER_LB) | **0.894**: app 1.00 (raw 0.957), low 0.75, pose 0.83, gal 0.88 | 0.661: app 0.63 (raw 0.822), low 0.66, pose 0.19, gal 0.69 |
| C5.P24 (SHETTY) | 0.785: app 0.91 (raw 0.918), low 0.65, pose 0.51 | **INFEASIBLE**: APPEARANCE_CONTRADICTS, raw shirt 0.7948 < 0.80 |

(Both chains are infeasible against the NAVY players: raw 0.50-0.52.)

**Assignment.**

- The "not an existing player" column is worth 0.35 per chain.
- {P23 -> V3, P24 -> new} totals 1.244.
- {P23 -> V4, P24 -> V3} totals **1.446** and wins.
- Its joint margin is 0.202.

**Why the wrong teammate won.**

- SHETTY's own player was made infeasible by the cross-TEAM appearance guard (0.80). For a
  teammate it is at the boundary: the opponents are at about 0.51.
- With V4 gone, P24's only feasible player was V3. Once P24 took V3, the one-to-one constraint
  pushed P23 onto V4.
- **P23's own evidence preferred V3 by 0.233 on every component and in all 3 windows.**
- The 0.20 joint margin is not evidence between the teammates. It is the gain of filling two
  slots over filling one slot plus a dummy "new player" worth 0.35.

| | |
|---|---|
| **Correct assignment** | P23 -> V3, P24 -> V4 |
| **Missing evidence** | SHETTY vs his own 2-sample gallery fell to 0.795; with the early return, no lower-body score was computed for P24 vs V4 |
| **Available but unused** | P23's individual preference (+0.233, consistent over 3 windows) |
| **Gallery** | P24 was written into V3 (PARTNER_LB) at confidence 0.785 > 0.70: SHETTY crops in PARTNER_LB's gallery. P23 (0.661 < 0.70) was not written |

### 2.2 Pair 2 - scene 10 (NAVY): the colour evidence was confidently wrong

**Before the cut.**

- V1 (VISHWANATHAN) had 6 gallery chains and V2 (NAVEEN) had 4, all pure.
- Raw track T1 was VISHWANATHAN in scene 8 and stayed so in scene 10. T13 was NAVEEN and stayed
  so. **The tracker carried both persons correctly across the cut; V5 does not use that.**

**Candidate matrix:**

| chain (person) | vs V1 VISHWANATHAN | vs V2 NAVEEN |
|---|---|---|
| C10.P42 (VISHWANATHAN) | 0.944: app 1.00 (raw 0.987), low 0.95 (raw 0.934), pose 0.77, gal 0.93 | **0.963**: app 1.00 (raw 0.975), low 1.00 (raw 0.956), pose 0.75, gal 1.00 |
| C10.P44 (NAVEEN) | **0.950**: app 1.00 (raw 0.989), low 0.98 (raw 0.945), pose 0.69, gal 1.00 | 0.811: app 0.94 (raw 0.931), low 0.71 (raw 0.847), pose 0.55, gal 0.76 |

Court half (NEAR) and history (0.949) are identical for both players.

**Assignment.** {P42 -> V2, P44 -> V1} totals 1.913, against 1.756 for the right pairing. The
joint margin is 0.158, above the 0.13 bar.

**Why the wrong teammate won.**

- **P44's own appearance-type evidence pointed at VISHWANATHAN's player:**
  - margin 0.139 overall and 0.167 on shirt + lower body alone;
  - all 5 evidence windows agreed.
- P42's own preference was only +0.019. The joint margin lent it P44's decisiveness.

**Label check.** The label protocol's cues were checked on crops of the actual frames:

- T1 at f19450 and f19520 shows "VISHWANATHAN" printed on the shirt;
- T13 shows NAVEEN's blue knee supports.

The labels are right; the colour histograms are wrong. The knee support is a small region, and
averaging shorts + shins + shoes into one lower-body score dilutes it.

| | |
|---|---|
| **Correct assignment** | P42 -> V1, P44 -> V2 (the tracker's continuity) |
| **Missing evidence** | none of the measured channels separates these teammates in this shot. The real cues (printed name, knee supports) are not measured |
| **Gallery** | both written at confidence 0.95-0.96. **NAVEEN crops went into V1's gallery and VISHWANATHAN crops into V2's.** V5's contamination check compares shirt similarity only, which saturates for a same-kit teammate, so it could not fire |

### 2.3 Pair 4 - scene 17 (NAVY): consequences of pair 2's contamination

**Before the cut.**

- V1's gallery held the scene-10 NAVEEN chain (586 obs); V2's held the scene-10 VISHWANATHAN chain
  (410 obs).
- Gallery similarity is the mean of the top-3 sample similarities, so one foreign sample can
  dominate.

**Candidate matrix:**

| chain (person) | vs V1 | vs V2 |
|---|---|---|
| C17.P71 (NAVEEN, raw T36: tracker-continued from NAVEEN's C15.P66 on V2) | **0.929**: app 1.00 (raw 0.990), low 1.00 (raw 0.965), gal 1.00, hist 0.75 | 0.848: app 1.00 (raw 0.955), low 0.75 (raw 0.862), gal 0.76, hist 0.94 |
| C17.P73 (VISHWANATHAN, new raw track T41) | 0.850: low 0.95, gal 0.86, pose 0.36 | **0.935**: low 1.00, gal 1.00, pose 0.54 |

**Assignment.** The swap totals 1.864 against 1.698 (joint margin 0.166). It is consistent:
P71 favoured V1 in 8/8 windows, and P73 favoured V2 in 7/7.

**Why the wrong teammate won.** Each chain matched its teammate's contaminating sample better.
The tracker's continuity (T36 -> V2) was right and unused. Both chains were written into the wrong
galleries again (confidence 0.93), deepening the contamination.

### 2.4 Pair 3 - scene 15 (NAVY): an impure chain plus recovery on contaminated galleries

**First pass (right, correctly left uncertain).**

| chain | vs V1 | vs V2 |
|---|---|---|
| C15.P62 | 0.8885 | 0.8892 |
| C15.P63 | 0.940 | 0.975 |

- The Hungarian put P62 -> V1 and P63 -> V2 (right), with a joint margin of 0.034 < 0.13: both
  CROSS_CUT_AMBIGUOUS.
- A third chain, C15.P66 (NAVEEN, T36, from f20778), was confirmed to V2 (right).

**C15.P63 is impure in the labels.**

- Raw T33 is NAVEEN from 20373 to 20768 and VISHWANATHAN from 20770 to 20945: a within-shot
  tracker swap that V4 kept.
- The per-window evidence shows it: 5 windows favour V2, then the last favours V1 (0.96 vs 0.81).
- This is the inherited within-shot error F-V5-5, not a cross-cut decision.

**Temporal recovery (wrong).**

- The recovery ran after scene 17, against the final, contaminated galleries.
- P63 vs V2 was now INFEASIBLE: PLAYER_ON_SCREEN_ELSEWHERE, because C15.P66 already held V2 for
  the overlapping frames.
- P63 therefore got V1 (0.950). Its "margin" of 0.600 is again measured against the 0.35 dummy
  column.
- P62 took V2 (0.911 vs 0.897 for V1: an individual difference of 0.014). The joint margin was
  0.561.

**Why it went wrong.**

- Recovery treated "the only feasible player" as decisive.
- The occupancy that removed V2 came from a chain that sits inside the same impure scene.
- The galleries recovery used were already contaminated by pairs 2 and 4.

## 3. What the evidence can and cannot do (development data, model-made labels)

The evidence audit covers every first-pass chain whose person had a founding player: 84 chains
on the two development clips. Each signal is scored against the founder truth:

| signal | right / available | note |
|---|---|---|
| V5 joint decision, when confirmed | 23 / 29 | the 6 wrong are pairs 1, 2, 4 |
| V5 joint decision, all | 53 / 71 | |
| chain's own best, all components | 49 / 74 | |
| chain's own best, appearance-type only | 53 / 74 | |
| tracker id continuity across the cut | 16 / 29 (55%) | over all 6 labelled clips: 52 SAME / 20 swapped, **all 20 swaps between teammates, all on the compilation**; 19/19 SAME elsewhere |
| nearest last court position | 30 / 59 (51%) | chance |
| court half | identical for teammates | cannot separate teammates in doubles |
| history (recency) | identical for teammates | both last seen at the same cut |

**Same-kit decisions, ranked by the chain's own appearance-type margin (teammate vs teammate).**

- The largest margin on a WRONG decision is **0.167** (C10.P44, all windows wrong).
- Every decision above it is right: 8, at 0.169-0.373.
- Below it, right and wrong mix at every level: 0.125, 0.123, 0.118, 0.086 ... wrong; 0.164,
  0.152, 0.143 ... right.

**What this means for the fix.**

- No signal V5 measures separates same-kit teammates reliably across a cut on this footage.
- The colour channels are reliable only when the gap is very large.
- Pose and history, which V5 lets break near-ties, are no better than chance here.
- The tracker's continuity is right more often than not (55% here, 100% on the other clips), but
  it swaps teammates at 38% of the compilation's cuts.
- **The honest output for most same-kit cross-cut decisions on this clip is UNCERTAIN, not a
  confirmed identity.**

## 4. Root causes

| id | root cause | pairs |
|---|---|---|
| RC1 | **The joint margin is not identity evidence.** It is measured against the dummy "new player" column (0.35) and against teammates' evidence, so a chain can be confirmed to a player its own evidence ranks second (P23, by -0.233), or on a near-tie borrowed from its teammate (P42 +0.019, P62 +0.014) | 1, 2, 3 |
| RC2 | **The cross-team appearance guard removes the true teammate.** At 0.80 it separates kits (opponents about 0.51); a same-kit player at 0.795 is not an opponent. The one-to-one constraint then pushes the other teammate onto the wrong slot | 1 |
| RC3 | **Same-kit colour evidence is used as if it were decisive.** Shirt, shorts and gallery saturate for teammates. Lower body can be confidently inverted (P44: 0.167 margin, 5/5 windows wrong). Pose and history then decide near-ties | 2, 4 |
| RC4 | **Gallery contamination is undetectable for teammates.** The CLOSER_TO_ANOTHER_PLAYER check uses shirt similarity only. One wrong same-kit commit put each teammate's crops in the other's gallery, and the top-3 gallery similarity let them dominate later decisions | 4, 3 |
| RC5 | **Temporal recovery re-decides on contaminated, final galleries,** treats "only feasible player" as decisive, and inherits impure within-shot chains | 3 |
| RC6 | **The tracker's own cross-cut continuity is ignored entirely.** It would have been right on pairs 2 and 4; it was wrong on pair 1 | 2, 4 |

## 5. Proposed fix (to be built and tested in V5.1; nothing tuned on the final test)

1. **Same-kit conflict state.**
   - Two persistent players are SAME_KIT when the cross-team guard cannot separate them: their
     shirt galleries would pass `min_cross_cut_appearance` against each other. That threshold is
     inherited, not new.
   - A cross-cut decision between same-kit players is in SAME_KIT_CONFLICT.
   - In that state only appearance-type channels may create the margin. Pose, history, court and
     the dummy column cannot.
   - The guard does not remove a same-kit teammate from the competition (RC2).
2. **Teammate margin on the chain's OWN evidence.**
   - A same-kit decision is confirmed only if the chain's own appearance-type margin over the
     teammate is at least `same_kit_margin`, calibrated on development data with the V5 rule
     (largest wrong margin + 0.05; it would be about 0.217 on V5's evidence), or
   - if the chain is the other teammate of a simultaneous chain that was itself confirmed that
     way (exclusion).
   - Otherwise IDENTITY_UNCERTAIN with both players as possible identities (RC1, RC3).
3. **No confirmation against the chain's own preference.** An assigned player that the chain's
   own evidence ranks below another feasible player by more than the decision margin is rejected
   (RC1).
4. **Multi-window confirmation.** A confirmation needs its own evidence to favour the assigned
   player in most 30-frame windows that carry evidence. That catches impure chains such as
   C15.P63 (RC5).
5. **Identity inertia.** A chain whose raw track id continues across the cut has a
   current identity: the player that track carried.
   - Switching away from it needs a larger margin (`identity_switch_margin`) or pays
     `identity_switch_cost` in the joint assignment.
   - A rejected switch is IDENTITY_CONFLICT, not a silent retention: the tracker is only 55%
     right for teammates here (RC6).
6. **Gallery protection.**
   - No gallery write from a decision that was not confirmed on the chain's own evidence (an
     exclusion-confirmed chain is not written).
   - The first `post_cut_update_delay` frames after a cut are left out of the gallery sample
     (RC4).
7. **Recovery under the same rules.**
   - The same-kit rule, the window rule and inertia against the first-pass provisional assignment
     all apply.
   - "Only feasible player" is never decisive by itself (RC5).
8. **Better crops before thresholds** (brief section 19).
   - Body-part availability states: upper body, lower body, shoes, pose, ReID.
   - `best_visible_body_crop()` quality selection.
   - Evaluated as its own arm, F.

**Expected cost.** On this clip most same-kit cross-cut decisions will become UNCERTAIN instead of
confirmed. Coverage of *confirmed* identity will fall from V5's level. That is the brief's
principle: correct uncertainty is better than an incorrect identity.

Whether the cost is acceptable is measured on development and validation footage, never on the
final test. The final test stays untouched.
