# Hybrid identity: the two same-team false merges (failure analysis)

**Scope.** Development clip `upload_85833c4c32` only. Every label is MODEL-MADE; nothing here
is human-validated, and nothing here is a claim about other footage.

**Source.**
- `outputs/hybrid_identity/segment_regression.json`, from
  `python scripts/hybrid_identity_segment_regression.py`.
- Its `before` run is policy v2 decision for decision (`HYBRID_IDENTITY_SEGMENT_FIX.md` §7). Its
  dev-clip metrics equal the stored pre-fix benchmark
  (`outputs/hybrid_identity/hybrid_benchmark_before_segment_fix.json`, code fingerprint
  `5da86230620ae30e`).

The fix: `HYBRID_IDENTITY_SEGMENT_FIX.md`. The before / after evidence:
`HYBRID_IDENTITY_SEGMENT_REGRESSION.md`.

## 1. The two merges

The scorer's same-team merges under hybrid arm D (automatic only), policy v2:

| player | identity segment | frames | labels | base decision | category | segment / chain purity | hybrid rule |
|---|---|---|---|---|---|---|---|
| **P2** | `T12.0/I0` (WHOLE) | 66–706 | NAVEEN 118 + BEARD 440 | FOUNDING_FIRST_APPEARANCE | HIGH | TRACK_PURE / TRACK_PURE | R5 STRONG_EVIDENCE → AUTO |
| **P8** | `T35.2/I0` (WHOLE) | 3129–3229 | NAVEEN 83; P8 elsewhere is BEARD (641 in all) | NEW_PLAYER_NO_EXISTING_MATCH (stitched in chain C9.P19) | HIGH | TRACK_PURE / TRACK_PURE | R5 STRONG_EVIDENCE → AUTO |

NAVEEN and BEARD are teammates in the same kit. These are two **different** failures.

## 2. Case 1 — teammates swap inside one tracker segment (`T12.0`)

### What happened (labels)

- Track 12 follows NAVEEN to frame **186**.
- Frames 187–205 are unlabelled.
- From frame **206** to the end of the segment it follows BEARD.
- The partner track 16 does the opposite. The tracker never split either track, so the person
  change sits inside one tracker segment.

### What V4 said at each crossing with track 16

| group | crossing frames | V4 interval on T12.0 | evidence frames (12 / 16) | channels V4 measured | V4 verdict / why |
|---|---|---|---|---|---|
| E2 | 161–167 | 161–212 | 11 / 11 | pose only (0.32) | TRACKER_CONSISTENT / **NO_MEASURABLE_EVIDENCE** |
| E3 | 179–192 | 179–237 | **0** / 8 | pose only (−0.28) | TRACKER_CONSISTENT / **NO_MEASURABLE_EVIDENCE** |
| E4 | 201–203 | 201–248 | 45 / 45 | **none** | TRACKER_CONSISTENT / **NO_MEASURABLE_EVIDENCE** |
| E6 | 324–345 | 324–390 | 45 / 45 | pose only (−0.47) | TRACKER_CONSISTENT / **NO_MEASURABLE_EVIDENCE** |
| E8 | 625–676 | 625–721 | — | court side; appearance, pose, lower body | TRACKER_CONSISTENT / COURT_SIDE_CONSISTENT, EVIDENCE_AGREES |

- **V4 never counts pose alone**, and it had no appearance or lower-body evidence at E2, E3, E4
  or E6. So it kept the tracker's identity **without verifying it**. It records that as an
  IDENTITY_UNCERTAIN interval on a row that stays CONFIRMED_PLAYER.
- The swap (186–206) lies inside E2–E4.
- E8 was verified, by court side and agreeing evidence.

### Why V6-P's purity analyzer called the segment pure

Around the labelled change (frames 156–236) it examined 24 boundaries. **All 24 were
measurable**, with all four voting channels:

| | value |
|---|---|
| lowest channel agreement in the window | 0.867 |
| SUSPECT threshold (agreement at or below) | 0.80 |
| votes needed | 2 |
| most votes at any boundary | **1** |
| boundaries that fired | **none** |

At the boundary nearest the change (frame 207):

| voting channel | agreement | samples per side |
|---|---|---|
| appearance (shirt) | 0.942 | 4 / 7 |
| shorts | 0.917 | 4 / 7 |
| shins | 0.881 | 4 / 7 |
| shoes | 0.925 | 4 / 7 |

| corroboration (recorded, **never voted**) | value |
|---|---|
| pose distance | 0.116 |
| height log ratio | 0.059 |
| facing change | no |
| foot jump | 0.011 box heights |

- **The analyzer did what it is designed to do.** Its four voting channels describe the kit,
  and teammates share the kit. A same-kit swap is invisible to it by construction.
- **The swap was smooth in position** (foot jump 0.011 box heights). No kinematic signal
  existed either.

### Why the hybrid layer made it automatic (policy v2)

- **Policy v2 had one source of "possible person change": an adverse V6-P verdict.** It ignored
  V4's per-crossing "kept without verification" record.
- **The row itself looked strong:** CONFIRMED, HIGH, pure/pure, and a founding segment. Tracker
  continuity defines a founding segment, so it is exempt from the evidence minimum.
- **So R5 made all 641 frames AUTO P2:** NAVEEN's frames before the swap, BEARD's after it.

## 3. Case 2 — a player carried across a kinematic jump (`T35.2`)

### What happened (labels and tracker)

| segment | frames | observations | labels | tracker state |
|---|---|---|---|---|
| T35.0 | 2790–3124 | 317 | BEARD 313 (to frame 3120) | CONFIRMED P8; founded P8 (NEW_PLAYER, chain C9.P19) |
| T35.1 | 3125–3128 | 4 | — | IDENTITY_UNCERTAIN; starts at a **kinematic jump** (3125); implausible speed on all 4 observations |
| T35.2 | 3129–3229 | 99 | NAVEEN (from 3145; 3121–3144 unlabelled) | CONFIRMED P8; starts at a **second kinematic jump** (3129) |

### How P8 reached T35.2

- **The within-shot stage stitched T35.2 into chain C9.P19 (score 0.883).** The evidence:

  | component | value |
  |---|---|
  | appearance | 1.000 |
  | lower body | 0.889 |
  | pose | 0.613 |
  | tracklet continuity | **0.0** |
  | gap | 0.167 s |

- **That is a same-kit appearance match across a jump.**
- **T35.2's own cross-cut decision is NEW_PLAYER_NO_EXISTING_MATCH.** It has no match of its
  own; it inherits P8 from the chain.

### Why purity missed it

- **V6-P judges chain C9.P19 (T35.0 + T35.2) as one unit.** It examined 27 boundaries around the
  change, all measurable.
- **Nothing fired:**

  | | value |
  |---|---|
  | lowest agreement | 0.861 |
  | most votes | 1 (shins 0.716; shorts 0.838 stayed above 0.80) |

- **The facing change at the person change is recorded but not voted.**

### Why the hybrid made it automatic

- **The row was CONFIRMED, HIGH and pure/pure.**
- **Policy v2 had no notion of an identity carried across a jump the tracker itself had split
  on.**

## 4. Root causes

1. **Possible person changes came only from V6-P (case 1).** V6-P is blind to same-kit swaps by
   design. V4 had already said, per crossing, "kept without verification", but the hybrid read
   only V4's row-level state, CONFIRMED.
2. **No rule for jump carries (case 2).** A segment that begins at a tracker jump and holds an
   earlier segment's player, with no decisive match of its own, was treated like any confirmed
   segment.

Neither is a threshold problem. No identity threshold was, or needs to be, changed.

## 5. Can any measured evidence tell case 1 from a crossing without a swap?

**No.** The table covers every unverified crossing pair on a CONFIRMED row of the six labelled
clips: an IDENTITY_UNCERTAIN interval whose own pair V4 left unverified. The source is
`segment_regression.json` → `clips.*.crossing_anatomy`. Each pair is classified by:

- **court relation:** each track's side at the crossing, using the identity layer's side rule
  (median of at least 3 court positions, at least 1 m from the net; else V4's 45-frame context
  window);
- **label change:** the top labelled person in the 60 frames before the interval against the
  60 frames after it.

Pairs are counted per track and partner, so a crossing between two confirmed tracks appears once
from each side.

| clip | same half, **person changes** | same half, same person | opposite halves, same person | side unknown, same person | unlabelled (any relation) |
|---|---|---|---|---|---|
| `upload_85833c4c32` (dev) | **8** | 10 | 0 | 0 | 7 |
| `heldout_compilation_560` | 0 | 4 | 0 | 0 | 0 |
| `heldout_ashith_1000` (validation) | 0 | **29** | 38 | 6 | 38 |
| `video5_s0` | 0 | 0 | 2 | 0 | 0 |
| `upload_acde4ff912` | 0 | 0 | 0 | 0 | 2 |
| `upload_0e46ae10d1` | 0 | 0 | 4 | 1 | 0 |

- **All 8 person changes are same-half pairs**, all on the development clip:
  - T12.0 / T16.0 at E2–E4 (case 1, seen from both tracks);
  - **T8.4 at E16–E17** (SHETTY to PARTNER_BLUEKIT, frames 1074–1159). This is a third swap,
    which **V6-P had already caught**. Its channels differ there, and policy v2 split T8.4 at
    1072–1093, so it was never a merge.
- **Opposite-half pairs can be excluded on physical grounds.** A box handed across the net would
  move several metres on court. The tracker splits on that (KINEMATIC_JUMP / TELEPORT), so such
  a swap cannot hide inside one tracker segment.
- **Same-half pairs without a swap are common** (29 on the validation clip alone). V4 measured
  nothing it counts, and V6-P's channels agree, for case 1 and for these alike.
- **Pose is a near-chance identity signal** in this project's own measurements. That is why
  neither V4 nor V6-P votes on it.

**Conclusion:**

- **The stack measures nothing that separates case 1 from a same-half crossing without a swap.**
- **The only safe handling is to stop asserting an identity across such a crossing.** The fix
  does that: an ambiguous boundary stays unresolved.
- **Its cost is large wherever teammates cross often** (`HYBRID_IDENTITY_SEGMENT_REGRESSION.md`).

The person-change column comes from model-made labels in 60-frame windows. It locates swaps
well enough to classify crossings. It is not ground truth.

## 6. Defects found while fixing this (and fixed)

1. **Statements were bound to an id, not to frames.**
   - In v2 a WHOLE segment and the BEFORE part of a split segment were both `/I0`.
   - So whenever a segment's cut changed (a policy change, or a resolver version), a stored
     "this is me" silently moved to a different frame span.
   - Statements now apply only to the id **and** the frame span recorded in their hashed
     evidence snapshot. Others are reported as not applied, never re-targeted (test 44).
2. **Nobody automatic meant nobody was asked.**
   - When no player was automatic, "Which player are you?" had no options. The flow then treated
     "no options" like "not sure twice" and asked nothing.
   - The fix produces more such clips, so the question now falls through to "Is this you?"
     (`questions.ask_when_no_player_is_automatic`).
3. **Question units could hold two people.**
   - An identity segment the system can ask about may contain two people. A real user shown four
     frames of one of them can answer "Yes, this is me" and so confirm the other person's frames
     too, making a HIGH-trust gallery entry that mixes both.
   - On the dev clip, v2's `T10.4/I0` (UNKNOWN, offered to a user not yet identified) holds
     SHETTY 308 + PARTNER_BLUEKIT 230. It is the partner side of the T8.4 swap, at the same
     unverified crossings E16/E17.
   - v2's `T16.0/I0` holds 61 BEARD observations among NAVEEN's.
   - The fix applies its boundaries to uncertain rows as well
     (`segment_boundaries.confirmed_rows_only: false`). There they cost no automatic identity.
     The regression counts the remaining mixed units ("mixed units").

## 7. Not fixed: unresolved classes

- **Case 1 itself is UNRESOLVED, not separated.**
  - The merge is gone: no identity covers both people.
  - The identity segments on each side of the swap are distinct, and each holds one person by
    the labels.
  - But neither side is named, and the evidence does not support naming it. A user answer can
    name it.
- **Case 2 is UNRESOLVED.** T35.2 is withheld (NEEDS_CONFIRMATION), not re-identified as
  NAVEEN.
- **A jump carry backed by a decisive same-kit appearance match is still automatic.**
  - The jump rule defers to a decisive cross-cut match of the segment's own (margin ≥ the
    ambiguity margin).
  - Two same-kit teammates can produce such a match. This is the V5.1 same-kit limit, and it is
    not fixed here (test 42 documents it).
- **Person changes outside V4's unverified crossings.** No boundary appears for a change V4 never
  grouped into a crossing, verified wrongly, or that falls outside the crossing window. After the
  fix, four such question units remain on `heldout_compilation_560` and none on the dev clip
  (`HYBRID_IDENTITY_SEGMENT_REGRESSION.md` §5).
