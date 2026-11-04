# Hybrid persistent player identity: failure analysis

> **Policy v2.** Section 1's two same-team merges are analysed in depth, and handled, in
> `HYBRID_IDENTITY_SAME_TEAM_FAILURE_ANALYSIS.md` and `HYBRID_IDENTITY_SEGMENT_FIX.md` (policy
> v3). Its prediction that no rule could withhold them without withholding correct decisions
> was borne out: `HYBRID_IDENTITY_SEGMENT_REGRESSION.md` measures that cost.

Measured on MODEL-MADE labels with a SIMULATED user (`HYBRID_IDENTITY_BENCHMARK.md`). The
sections are:

1. what fails and why;
2. what is still weak;
3. the defects found and fixed during development, disclosed because each one changed a
   result;
4. the one policy revision made after seeing results.

## 1. Why gates H1 / H2 / H4 fail: same-kit swaps the purity analyzer calls pure

Every failing gate is on `upload_85833c4c32`, the development clip. The automatic stage makes 7
AUTO decisions there; 2 are wrong by the labels.

| identity segment | base decision | category | segment / chain purity | labels |
|---|---|---|---|---|
| `T12.0/I0` | FOUNDING_FIRST_APPEARANCE | HIGH | **TRACK_PURE** / TRACK_PURE | BEARD 440 + NAVEEN 118 (same team, same kit) |
| `T35.2/I0` | NEW_PLAYER_NO_EXISTING_MATCH | HIGH | TRACK_PURE / TRACK_PURE | NAVEEN 83, in a chain the tracker started on BEARD |

- **Both are a same-kit teammate swap inside one tracker id.** V6-P's purity analyzer measured
  them and called them PURE: shirt, shorts, shins and shoes look alike.
- **Nothing the hybrid layer can see separates them from correct decisions.** The validation
  clip's `T1.0` and `T2.0` (2,754 correct observations) have the same decision, category,
  purity and evidence count.
- **No rule could withhold them without withholding those.** Founding segments are exempt from
  the evidence minimum because tracker continuity defines them; removing the exemption would cost
  the validation clip most of its coverage, and still not tell the two cases apart.
- **This is the same within-track impurity** that blocked the persistent manager (G3) and V6-P.
  The hybrid layer halves it (4 → 2 same-team merges) but cannot remove it.
- **What would:**
  1. a person marking the change inside the segment. The identity-segment machinery is ready for
     it, but no question asks it today;
  2. a better within-shot tracker;
  3. an approved person re-identification model.

**H2** (withhold ≥ 80 % of the base's wrong observations) fails for the same reason. The
withheld share is 36 % of 1,990 on the development clip; on `video5_s0` it is 100 % of 108.

## 2. What is still weak

| # | weakness | evidence |
|---|---|---|
| W1 | **3 questions per video can be too few when the user has no confident segment.** "Which player are you?" cannot offer someone the automatic stage never identified | `upload_85833c4c32`: user not found with 3; found with 10 (coverage 0.53, 0 errors) |
| W2 | **Coverage cost of caution.** Uncertain stays uncertain: | 0.49 → 0.22 and 0.06 → 0.03 (development), 0.99 → 0.91 (validation) before any question |
| W3 | **Colour cross-video proposals were not useful.** | The one proposal made was the wrong person (similarity 0.97). It cost a question and the user was not found within budget. The true match scored 0.25 elsewhere. Kits change between rallies and teams share colours |
| W4 | **Correction dependencies are explicit only.** | 7 of 8 decisions a correction changed moved through the base resolver's global re-assignment, not an explicit reference. The final state still equals the run without the mistake |
| W5 | **JERSEY_VISIBLE / jersey evidence is unavailable** | no approved jersey reader. NOT_VALIDATED when the unapproved one is enabled |
| W6 | **LOW-trust gallery entries are rare.** Verified purity is required, and most segments are TRACK_UNCERTAIN (unmeasured) | 3 admitted in all benchmark runs |
| W7 | **Each user's view is separate.** Two users claiming the same segment in one video are not reconciled | by design (each answers about themselves); not measured |
| W8 | **Answers about part of a tracker segment stay local** | propagation only through whole segments |
| W9 | **No real user and no human ground truth** | arm F NOT_MEASURED; every number is model-made labels |

## 3. Defects found and fixed (each has a test that fails without its fix)

| # | defect | how found | fix | test |
|---|---|---|---|---|
| D1 | **The shipped config did not load.** YAML reads an unquoted `rollout: off` as the boolean false. The hook failed safe (logged, skipped), but nothing could turn it on | test 22 / 26 | quoted; validation names the cause | 26 |
| D2 | **A redundant question.** After the user confirmed their post-cut segment, the system asked about the teammate's simultaneous segment | the service smoke run | occupancy: a segment overlapping the user's own segment in time is not the user | 07 |
| D3 | **A corrected "Which player?" could never be asked again.** Same question id, already answered | writing the correction experiment | question ids carry a correction round | (benchmark correction; 11, 12) |
| D4 | **Same-kit appearance read MISSING, not AMBIGUOUS,** when the base declared a same-kit conflict without storing a value | test 08 | the declared conflict is AMBIGUOUS | 08 |
| D5 | **Representative-frame roles could be attached to the wrong frame** (the persistent manager's merge rule) | earlier, in the GT task | the hybrid screen shows no role names; the GT manifest keeps one rule per frame | — |
| D6 | **The user-not-among-options dead end.** The development-clip user had no confident segment; "Which player?" twice "not sure", then nothing more | benchmark, development clip | "None of these is me", then "Is this you?" about uncertain segments of players not ruled out | 35 |
| D7 | **"Which player?" re-asked forever** after "not sure" then "none of these" (17 times in the unbounded run) | benchmark log | an attempt whose options were all answered is never offered again | 36 |
| D8 | **The lower-body channel was missing from the evidence vector,** so decisive matches counted 4 components instead of 5 | the validation diagnosis | `lower_body_similarity` component; the threshold is unchanged | 27, 33 |
| D9 | **The correction experiment crashed** when no option showed the user clearly | benchmark | picks a user some option shows clearly, or reports NOT_APPLICABLE | (benchmark) |
| D10 | **Two patch scripts merged `\`-continued lines** (the known Bash-heredoc trap) | scan for long internal space runs | restored with Edit; patch scripts are written as files | — |

## 4. The one policy revision (disclosed)

**Policy v1** sent every confirmed segment whose own or chain purity was SUSPECT or IMPURE to
NEEDS_CONFIRMATION.

- On the VALIDATION clip this withheld 4,600 correct observations (`T12.5`, `T13.5`, `T30.0`).
- Their purity was SUSPECT, the weaker verdict. Their own cross-cut match was decisive:
  - margin 0.63, against an ambiguity margin of 0.10;
  - five measured components;
  - score 0.98.
- V6-P assigns them, correctly.

**Policy v2**, set after seeing that:

- a SUSPECT verdict, never IMPURE, is outweighed when the segment's own cross-cut match is
  decisive (margin ≥ 0.5 and at least 5 measured stage components);
- then no identity split, and the category is judged without the purity cap.

It changed no decision on either development clip. On validation, D coverage went 0.36 → 0.91.

**This is a revision made after seeing development and validation results.** No untouched
labelled clip remains to test it: the final-test clip is reserved for frozen human ground
truth. The revision and its thresholds are in `config/hybrid_identity.yaml` with this
disclosure, and `suspect_override.enabled: false` restores v1.

## 5. What held, everywhere

Over every clip, both question budgets, the correction experiment and the cross-video runs:

- **0** cross-team merges;
- **0** camera-cut false merges or WRONG teammate links;
- **0** observations an answer made wrong;
- **0** wrong identities after a confirmation;
- **0** poisoned gallery entries;
- **0** automatic cross-video links on colour;
- **0** decisions below the policy;
- legacy byte-identical when off;
- shadow records reproducible.
