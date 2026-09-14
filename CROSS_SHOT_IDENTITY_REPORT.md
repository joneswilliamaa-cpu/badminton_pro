# CROSS-SHOT STABLE PLAYER IDENTITY — V1

**Decision.**

```
CROSS_SHOT_STABLE_IDENTITY : DO_NOT_SHIP   (policy state NOT_MEASURED)
GLOBAL_PLAYER_ID           : ALWAYS NULL
REID / APPEARANCE          : EXPERIMENTAL  (unchanged, not promoted)
POSE_IDENTITY              : DISABLED      (unchanged)
SAME-SHOT stable_player_id : CONDITIONALLY_READY, unchanged and unaffected
```

The cross-shot machinery is built, wired, tested and shipped **disabled with every
threshold null**. That is not caution deferring a decision; it is the decision, and the
evidence for it is in §3 and §4.

**One production fix ships regardless of that decision.** A 54,000-frame soak found that
the *existing* same-shot identity layer retained a track profile forever once its track
had been given a stable id — 2,344 profiles and +10.4 MB of drift over half an hour of
video. The previous task's "memory is bounded" claim rested on 630 frames and was wrong.
Fixed and pinned by test: **§5.9**.

**The one-sentence reason.** The cross-shot dataset built for this task contains **zero
confirmed `SAME_PLAYER` episodes** and comes from **one video**, so there is no positive
class to calibrate a threshold against and no way to make validation and frozen test
video-disjoint — two independent, unfixable-by-effort failures of the promotion rule.

---

## 1. What was measured, what was not, what is ready, what stays off

| | |
|---|---|
| **MEASURED** | the cross-shot candidate population of the corpus (89 pairs, 1 video); court-plane distance distributions under human labels (42 episodes); the teammate/team separation structure; candidate-group ambiguity margins; whether the naive endpoint comparison is computable at all; A/B regression against the shipped config; cross-shot cost per frame; memory boundedness; failure isolation |
| **NOT MEASURED** | `max_gap_frames`, `court_distance_threshold_m`, `ambiguity_margin`; SAME_PLAYER precision/recall/F1 across a cut; false-merge rate of an *enabled* policy; replay/graphic rejection on real labelled replays; IDF1 / ID precision / ID recall / ID switches / fragmentation / HOTA / MOTA; behaviour on any video other than `video1` |
| **PRODUCTION-READY** | nothing new. One real **fix** ships: identity memory was not bounded on long video (§5.9) |
| **CONDITIONALLY READY** | same-shot `stable_player_id` — its policy is unchanged; its memory behaviour is fixed |
| **REMAINS DISABLED** | cross-shot identity; `global_player_id`; appearance/ReID; pose as identity evidence |

---

## 2. Audit of what already existed (STEP 1)

No logic was duplicated. The findings that shaped the design:

| question | answer found in the code |
|---|---|
| how track termination is recorded | `analysis["lifecycle_records"]` — `end_frame`, `end_bbox`, `last_court_position`, `court_valid_at_end`, `last_detection_source`, `shot_id_at_end` |
| how new confirmed tracks are detected | the tracker's own event log, `event == "track_confirmed"`. Deliberately not inferred from lifecycle membership — two independent sources must agree |
| how shot boundaries are represented | `ShotBoundaryDetector.feed()` → `(is_cut, distance)`, plus `cuts` and `dissolves` frame lists. **Exactly two kinds**, from a Bhattacharyya histogram distance |
| how dissolve/wipe is represented | a *run* of frames above a lower threshold, not a single spike; recorded in `dissolves` |
| how court validity is represented | `CourtFrame.valid` per frame; `court_valid_at_start` / `court_valid_at_end` on a lifecycle record |
| how court-plane coordinates are stored | `court_position_m` per player per frame; `Track.court_xy` on the live track |
| how `stable_player_id` is assigned | `StableIdentityManager._assign` — Hungarian over pairs clearing `min_match_score`, with rejection and an ambiguity margin |
| how candidate pairs are generated | `_eligible_candidates` — recently-ended identities only, gap in `[1, 75]`, same shot unless `across_shot_boundary.enabled` |
| where identity enters the frame loop | `UnifiedPerceptionPipeline._identity_for`, after the tracker, behind `_guard`, never feeding back |

**Three audit findings changed the design:**

**A1 — the brief asks to distinguish seven boundary kinds; the detector produces two.**
Replay, graphic, close-up, crowd and unrelated-scene are properties of *what the new shot
contains*, and nothing in this pipeline classifies scene content. So the production
vocabulary and the annotation vocabulary are kept separate: `DETECTED_BOUNDARY_TYPES` has
three values (`CONTINUOUS_SHOT`, `HARD_CUT`, `DISSOLVE_OR_WIPE`), production always reports
`scene = UNKNOWN_SCENE`, and the five content classes exist only as `ANNOTATED_SCENE_TYPES`
that a human fills in. *A reason code that cannot be produced by the running system is a
lie in a schema.*

**A2 — `Track.court_xy` is sticky.** `tracker.py` keeps the last solved position when the
homography stops validating, so on a court-invalid frame `court_xy` is a *stale value*
rather than `None`. Feeding that into a cross-shot profile would pad it with a repeated
old position and make its median look confident about something nobody measured — the
exact "never guess court coordinates" failure. The fix is a second, stricter history
(`court_valid_positions`) that takes an observation only when the court validated on that
frame. `court_position_history` is untouched, so the measured same-shot path is unaffected.
Pinned by `test_a_sticky_stale_court_position_never_enters_the_cross_shot_profile`.

**A3 — `across_shot_boundary` already existed** as an in-line gate on the same-shot path.
It is not deleted and not repurposed; it is now mutually exclusive with `cross_shot` by
`ConfigError`, because two policies owning the same decision means one assignment can be
made by either, under different thresholds.

---

## 3. The dataset (STEP 15/16) — and why it settles the question

### 3.1 Mining

`player_tracking/cross_shot_groundtruth.py` extends the same-shot miner rather than
replacing it. It keeps every same-shot exclusion byte-for-byte (both tracks confirmed, no
temporal overlap, self-consistent frame range) and **inverts exactly the three that
defined the same-shot population**: `DIFFERENT_SHOT`, `HARD_CUT_BETWEEN`,
`DISSOLVE_BETWEEN`. The two datasets are therefore disjoint by construction and their
union is the set of confirmed ordered track pairs.

The mining window is declared in `MINING_RULE` **before any label existed**, and is
deliberately wider than anything shippable so it cannot truncate the distribution it
exists to measure:

- old track ends ≤ 45 frames before the first boundary (1.5× the tracker's 30-frame
  survival window)
- new track starts ≤ 120 frames after the last boundary (4×)
- total gap ≤ 300 frames (10 s — longer than any transition in this corpus)

### 3.2 What the corpus contains

| segment | cuts | dissolves | cross-shot candidates |
|---|---|---|---|
| video1_s180 | 21 | 7 | **43** |
| video1_s420 | 14 | 4 | **5** |
| video1_s600 | 21 | 6 | **41** |
| video2_s300 / s540 / s700 | **0** | 0 | 0 |
| video3_s200 / s700 | 8 / 6 | 1 / 1 | 0 |
| video4_s40 / s165 | 0 / 2 | 0 | 0 |
| video5_s0 | 2 | 0 | 0 |

**89 candidates, all from `video1`.** `video2` contains no camera cuts at all across three
2-minute segments. `video3`/`video4`/`video5` have cuts but produce no cut-adjacent
confirmed track pairs inside any plausible window — at wider windows their pairs appear at
gaps of 267–1618 frames (9–54 seconds), which is a different passage of play, not identity
continuity.

56 were sampled with the same seeded stratified sampler the same-shot corpus used
(`sample_balanced`, seed `20260824`, 8 strata axes, never by model score). 42 were labelled.

### 3.3 The labels

| label | n |
|---|---|
| **SAME_PLAYER** | **0** |
| DIFFERENT_PLAYER | 25 |
| UNCERTAIN | 17 |

**Why there are no positives, and why more labelling would not produce any.** Every
cross-shot pair in this footage is one of exactly two things:

- **cross-team or cross-role** — India (fluorescent yellow) against Chinese Taipei
  (white/mint), or a player against an official in black, a courtside staff member in a
  black Li-Ning shirt, or a person in a navy dress in the background. Kit settles it:
  `DIFFERENT_PLAYER`.
- **same-team** — two players in *identical* kit, separated by several seconds of
  close-up, whose shirt backs are not legible in the wide shot. Undecidable: `UNCERTAIN`.

There is no third group. `xs_040` was decidable because both backs happened to be legible
(`SHETTY INDIA` against `YANG P H CHINESE TAIPEI`); `xs_042` and `xs_043`, the *same cut*
with the other two candidates, were not.

### 3.4 Two honest defects in this labelling pass

**The pass was not blind.** The packets are blind — `assert_blind()` passes on all of them
and substring-matches the serialised packet at any depth — but the reviewer had seen the
mined candidate table, which carries `profile_court_distance_m`. Mitigation, applied to
every row and recorded per row: the verdict rests **only** on evidence independent of
court position (kit, role, build), and any same-kit pair is `UNCERTAIN` rather than
resolved on position. **Consequence: these labels may describe what the corpus contains,
and must not be used to select a court-distance threshold.** Since no threshold was
selected, the contamination changes no number in this report — but it would have if the
outcome had gone the other way, and it is the first thing to fix.

**There was no second pass.** One reviewer cannot be independent of themselves.
`passes_agreed` is null on every row rather than recorded as agreement that never happened.

**42 of 56 labelled.** The other 14 involve at least one track that was never identified.
They are listed by id in `outputs/cross_shot/labels/pass1.json` rather than dropped.

Label provenance is also recorded per row, because the two mechanisms have different
weight: **23 `DIRECT_PACKET_REVIEW`** (the reviewer opened that episode's sheet) and
**19 `TRACK_IDENTIFICATION`** (both tracks had already been identified from other
episodes' sheets, so the verdict follows without re-opening this one). The second is
legitimate but is not an independent review, and pooling them silently would overstate the
reviewing done.

---

## 4. What court-plane evidence actually does across a cut

Four measured findings. These are the substance of the answer to *"how far can validated
court-plane evidence take us across shot boundaries?"*

### 4.1 It separates **teams**, not **teammates**

| grouping | n | min | p25 | median | p75 | max |
|---|---|---|---|---|---|---|
| **same team** (or same non-player role) | 15 | 0.058 | 1.825 | **3.375 m** | 4.258 | 10.014 |
| **different team or role** | 27 | 0.721 | 3.065 | **4.807 m** | 8.078 | 10.796 |

A badminton court is 13.4 m long and the two sides occupy opposite halves, so cross-team
pairs are geometrically far apart almost by definition. Teammates share a half. **This is a
fact about the sport, not about the estimator**, and it caps what court-plane evidence can
ever decide on its own in doubles: it can rule a candidate *out*, and it cannot rule one
*in* against their partner.

The two distributions overlap across almost their whole range — the same-team p75 (4.26 m)
sits above the different-team median (4.81 m only just clears it), and both span 0–10 m.
By ground-truth label:

| label | n | min | median | max |
|---|---|---|---|---|
| DIFFERENT_PLAYER | 25 | **0.721 m** | 4.807 m | 10.796 m |
| UNCERTAIN | 17 | 0.058 m | 3.375 m | 10.355 m |

*(An earlier version of this table read 2.509 m against 4.112 m, from grouping on the full
identification string rather than on team. That put the two Chinese Taipei players in
different buckets whenever one of them had a legible shirt back, and flattered the
separation. The corrected grouping compares team, and the gap is smaller than it looked.)*

**A confirmed DIFFERENT_PLAYER pair sits 0.72 m apart on the court plane.** Any threshold
loose enough to admit a genuine continuation — a player who moved at all during several
seconds of close-up — is already loose enough to merge that pair. Court distance alone
does not have a safe operating point across a cut on this evidence, and the threshold that
was never calibrated would not have had an obviously good value to take.

### 4.2 Ambiguity rejection is the load-bearing mechanism, not the distance threshold

Of 12 candidate groups (one new track with several eligible old identities), **4 have their
top two candidates within 0.5 m**:

| group | closest | runner-up | separation | the tied pair | both candidates' labels |
|---|---|---|---|---|---|
| video1_s180 newT18 | 1.825 m | 1.848 m | **0.023 m** | T1 / T2 — the two TPE players | UNCERTAIN / UNCERTAIN |
| video1_s600 newT73 | 3.442 m | 3.465 m | **0.023 m** | T67 / T70 — the two TPE players | UNCERTAIN / UNCERTAIN |
| video1_s600 newT75 | 3.206 m | 3.290 m | 0.083 m | T67 / T70 | DIFFERENT / DIFFERENT |
| video1_s600 newT76 | 3.043 m | 3.134 m | 0.091 m | T67 / T70 | DIFFERENT / DIFFERENT |

In **every** case the tied pair is the two players on the same side of the net. Any
distance threshold that admits one admits the other. **Only the ambiguity margin prevents a
false merge here**, which is why `assign()` checks ambiguity per new track and *before* the
solver's opinion is used: a globally optimal assignment is still wrong if the evidence for
that particular player does not separate two candidates.

The bottom two rows are the sharper case. There, *both* near-tied candidates are confirmed
`DIFFERENT_PLAYER` — the new track is a courtside staff member and an India player
respectively, and the two closest old identities are the two Chinese Taipei players. A
policy that resolved the tie either way would produce a false merge; refusing is the only
correct answer, and refusing is not something a distance threshold can do on its own.

### 4.3 The naive endpoint comparison is not merely worse — it is uncomputable

| | episodes with a distance |
|---|---|
| robust profile (median over court-valid observations) | **42 / 42** |
| naive last-frame ↔ first-frame | **0 / 42** |

A cross-shot episode exists *because* the camera changed, so the old track almost always
dies inside a close-up where the homography does not solve — `court_valid_at_end` is false
and the endpoint distance is undefined. STEP 6's "do not compare only last old frame ↔
first new frame" is usually an accuracy argument; here it is the difference between having
a number and having none.

### 4.4 Not one labelled gap showed match play

| intervening scene | n |
|---|---|
| CLOSE_UP | 40 |
| GRAPHIC | 2 |
| **MATCH_PLAY** | **0** |

Every cross-shot gap in this corpus is exactly the footage STEP 5 says identity must not be
carried through without explicit evidence. The rejection rule for replays and graphics
therefore has **never been exercised against a labelled replay** — it is implemented and
unit-tested on synthetic input, and untested on real data.

---

## 5. The implementation (STEP 2–14, 25)

### 5.1 Separate policies, and cross-shot cannot come alive by accident

```yaml
identity:
  same_shot:
    enabled: true
  cross_shot:
    enabled: false
    max_gap_frames: null                # NOT_MEASURED
    court_distance_threshold_m: null    # NOT_MEASURED
    ambiguity_margin: null              # NOT_MEASURED
    min_observations: 3                 # structural, not calibrated
    require_valid_court: true           # structural
    allow_dissolve: false               # structural
    player_format: auto
```

`CrossShotPolicy` has three states:

| state | meaning | behaviour |
|---|---|---|
| `DISABLED` | `enabled: false` — **shipped** | never evaluated |
| `NOT_MEASURED` | enabled, ≥1 threshold null | **every pair rejected** with `CROSS_SHOT_POLICY_NOT_MEASURED` |
| `CONFIGURED` | enabled and fully specified | operates |

`NOT_MEASURED` exists so that "someone turned it on before the validation existed" is a
loud per-decision refusal rather than a silent default. **There is no fallback threshold
anywhere in the class.** Four `ConfigError`s back this up:

- `cross_shot.enabled: true` with any of the three thresholds null
- `cross_shot.enabled` and `across_shot_boundary.enabled` both true
- `cross_shot.enabled` without `same_shot.enabled`
- `player_format` outside `singles | doubles | auto`

### 5.2 Where it runs in the frame loop

Cross-shot is an **additional candidate path**, not a second identity system. Inside
`_assign` it runs **after** the same-shot Hungarian solver has decided but **before** any
new id is minted, so it can neither compete for an identity the same-shot path just took
nor rewrite an id that was already handed out. It sees only births the same-shot path left
unresolved, and it resolves them in **one global one-to-one assignment** — never a
per-track greedy loop.

```
track 3 ends
      ↓  (boundary in the gap)
stable_player_001 → CROSS_SHOT_CANDIDATE
      ↓  track 11 confirms, ≥3 reliable court-valid observations
court-plane profile comparison, all candidates × all new tracks
      ↓
MATCHED → track 11 carries stable_player_001, source CROSS_SHOT_COURT_MATCH
AMBIGUOUS → stable_player_id null, source CROSS_SHOT_REJECTED
otherwise → NEW_IDENTITY
```

### 5.3 Profiles (STEP 6/10), bounded

`CourtProfile` carries `n_observations`, `median_xy`, `recent_xy` and `spread_m`.
`profile_distance` compares the **old track's recent** position against the **new track's
median** — the asymmetry is deliberate: the old track's median may cover a whole rally's
movement, while the new track's first frames are the noisiest it will ever be. It returns
`None`, never a large number, when either side lacks valid geometry.

Per-profile memory is bounded by construction: `court_valid_positions` and
`court_valid_frames` are rolling lists capped at `profile_history` (16), and
`max_retained_identities` (32) caps the identity pool. When cross-shot is enabled the
retention window widens to `max(same_shot_window, cross_shot_window)` — otherwise the path
would look for candidates that had already been retired — but the count cap is unchanged.

The *number* of profiles was a separate matter and was not bounded until this task fixed
it; see §5.9, which is the more important half of the memory story.

### 5.4 Player count is a constraint, never a signal (STEP 9)

`player_format` caps how many cross-shot matches one assignment may produce — 2 for
singles, 4 for doubles, uncapped under the shipped `auto`. It can only ever **reject** an
assignment implying more players than the format allows; it never selects between
candidates and never substitutes for evidence.

Court quadrant is deliberately not used at all. Players cross and change ends constantly,
so "the far-court identity must go to the far-court track" is wrong on any rally with a
rear-court exchange. `auto` is shipped because a broadcast frame legitimately contains
officials, courtside staff and background-court players, and inferring the format from the
track count is exactly the guess this refuses to make.

### 5.5 Schema (STEP 14) — additive

`identity_status` gains `CROSS_SHOT_CANDIDATE`; `identity_source` gains
`CROSS_SHOT_COURT_MATCH` and `CROSS_SHOT_REJECTED`. Every previously legal value stays
legal and `SCHEMA_VERSION` stays `1.0`. `CROSS_SHOT_COURT_MATCH` names the *evidence*, so a
consumer can treat court-only cross-shot matches differently from same-shot multi-evidence
ones by reading one field.

`identity_score` is **not** a probability and is not named as one: it is
`1 / (1 + d/threshold)`, a monotone rescaling of a measured distance, exactly 0.5 at the
threshold. The schema still rejects the field name `identity_confidence`.

`global_player_id` remains null everywhere, guarded three ways as before (hard
`ConfigError`, policy returns `None`, schema raises on a non-null value).

### 5.6 One existing test broke, and it was fixed by making the invariant true

`test_the_evidence_vocabulary_is_side_agnostic_and_fixed` pins
`perception_schema.IDENTITY_STATES/SOURCES` to equal `evidence.py`'s. Adding the cross-shot
values to the schema alone broke it. **The assertion was not weakened.** `evidence.py` is
now the single source of truth for the published vocabulary and `cross_shot.py` imports the
strings from it, so three modules cannot drift apart. That is a better invariant than the
one that existed before.

### 5.7 Every declared rejection code is reachable

STEP: *do not create reason codes that cannot actually occur.*
`test_every_declared_rejection_code_is_reachable` constructs an input that produces each
of the eleven single-pair codes and asserts the declared set minus the four
assignment-stage codes is empty. The four exceptions —
`AMBIGUOUS_RUNNER_UP_WITHIN_MARGIN`, `ASSIGNMENT_EXCEEDS_PLAYER_COUNT`,
`NO_ELIGIBLE_CANDIDATE`, `COURT_GEOMETRY_UNKNOWN` — arise from the assignment stage or
from a configuration the config layer forbids, and have their own tests.

One code needed a decision rather than a test: `TRACK_NOT_CONFIRMED` **cannot fire from
the production path**, because the manager only offers confirmed births. It is kept as a
defence-in-depth guard at the class boundary — `CrossShotPolicy` is also called directly
by offline evaluation, where the caller chooses what to pass — and it is now covered by a
direct test so it is exercised code rather than an unreachable string.

### 5.8 The A/B caught a real defect: absence reported as rejection

The first A/B run showed three records on `edwin_720p` carrying
`identity_source: CROSS_SHOT_REJECTED`. That clip contains **no camera cuts at all**, so
the cross-shot path had considered nothing and refused nothing — but the integration
turned "no eligible candidate" into a published refusal.

That is the same failure the pose quality gate exists to prevent: **absence and rejection
must be distinguishable.** A consumer reading `CROSS_SHOT_REJECTED` would reasonably infer
a cross-shot candidate had been examined and found wanting, and would draw conclusions
about the footage from a string that meant nothing of the kind.

Fixed by publishing the number of candidates actually evaluated alongside the reason, and
setting `CROSS_SHOT_REJECTED` only when that count is non-zero. Two regression tests pin
both halves — `test_absence_of_a_candidate_is_not_reported_as_a_rejection` and
`test_a_real_cross_shot_refusal_is_reported_as_one`. No unit test had caught it; the A/B
on real footage did.

### 5.9 The soak caught a second, larger defect: identity memory was **not** bounded

STEP 22 asks for long-video memory growth. Driving the manager for **54,000 frames**
(30 minutes at 30 fps) with tracks churning across cuts —
`scripts/benchmark_cross_shot_memory.py`, CPU only, no detectors — measured:

| cross-shot enabled, 54,000 frames | before | after |
|---|---|---|
| track profiles retained | **2,344** | **8** |
| `by_track` entries | 2,400 | 4 |
| identity-layer allocation, second half of the run | **+10,413,472 B** | **+10,896 B** |
| identity cost | 0.70 ms/frame | 0.20 ms/frame |

The speed-up is a side effect, not a separate win: the per-frame work includes iterating
the retained structures, so a dict that had grown to 2,344 entries was being walked every
frame. It is quoted because it shows the leak had a running cost as well as a footprint,
not as evidence that the cross-shot path is cheap. (For the same reason, the
cross-shot-off soak's 0.44 ms/frame is *not* comparable to the cross-shot-on 0.20 ms — in
the synthetic soak the two configurations end up retaining different numbers of
identities, and pool size dominates. The A/B in §6 is the honest cost comparison, because
there both configurations see identical frames.)

**The cause is in the shipped same-shot code, not in the new cross-shot path.** `_retire`
dropped a track profile only when the track was absent from `by_track` — but a track that
was ever given a stable id stays in `by_track` for as long as its identity lives. On
footage where a few identities absorb thousands of successive tracks, nothing was ever
dropped. Cross-shot made it visible rather than causing it: with cross-shot on, four
identities absorbed 2,400 track births and not one profile was released.

**The previous task's "memory is bounded" claim was measured over 630 frames and was
wrong.** 180 frames cannot distinguish a bounded structure from one that grows slowly;
that is the whole reason this soak exists, and it is the second time in this project that
a short-clip measurement has produced a confident claim that a longer run refuted.

Two fixes:

1. **Dead-track bookkeeping.** A track absent from the live set is dropped from both
   `profiles` and `by_track` once it falls outside the continuation window — past that
   point no candidate generator can reach it. The live identity keeps its evidence
   regardless, because `ident.profile` holds the object by reference.
2. **Bounded diagnostic logs.** `events` and `cross_shot_events` grew with the number of
   track births. They are now `deque`s capped at `event_log_capacity` (512), with the
   **true totals kept in counters** so `stats()` still reports how many events actually
   happened rather than how many are still in the buffer — a capped list whose length is
   published as a total is exactly the quietly-wrong number this codebase keeps finding.

Pinned by `test_dead_track_bookkeeping_is_bounded_over_a_long_run`, which drives 3,000
frames of churn and asserts every structure stays capped **and** that the true totals
survive the capping.

---

## 6. Regression, performance and failure isolation

`scripts/cross_shot_ab.py`, four production clips, four configurations on **identical
frames**:

| | |
|---|---|
| **A** | shipped — same-shot identity on, `cross_shot` off |
| **A0** | the `same_shot` and `cross_shot` blocks removed entirely — what a config written before this task looked like |
| **B** | `cross_shot` on with declared **stub** thresholds (gap 90, distance 2.0 m, margin 0.05) |
| **D** | as B, with the cross-shot path raising |

B's thresholds exist to make the path execute and to measure its cost. **They are not an
operating point** and cannot reach production: writing them into the config is the
`ConfigError` in §5.1.

### 6.1 The regression that matters (STEP 2)

| clip | frames | A ≡ A0 **including identity** | track ids unchanged | A ≡ B ignoring identity |
|---|---|---|---|---|
| `edwin_720p` | 180 | **identical** | yes | identical |
| `kff_1080p` | 150 | **identical** | yes | identical |
| `video21_1080p` | 150 | **identical** | yes | identical |
| `night_portrait` | 150 | **identical** | yes | identical |

630 frames. Adding the `same_shot`/`cross_shot` blocks in their shipped state changes
**nothing at all** — not the identity field, not a track id, not a byte. Turning
cross-shot on changes nothing outside the `identity` object.

### 6.2 What the enabled policy did on live footage

| clip | pairs considered | accepted | rejections | `identity_source` change vs A |
|---|---|---|---|---|
| `edwin_720p` | 0 | 0 | — | **none** |
| `kff_1080p` | 8 | **0** | `BOUNDARY_TYPE_NOT_PERMITTED` ×8 | 2 of 8 `NEW_IDENTITY` → `CROSS_SHOT_REJECTED` |
| `video21_1080p` | 2 | **0** | `OLD_PROFILE_TOO_FEW_OBSERVATIONS` ×2 | 1 of 5 → `CROSS_SHOT_REJECTED` |
| `night_portrait` | 0 | 0 | — | **none** |

Zero accepted, **zero false merges, zero duplicate stable ids in any frame, zero global
ids emitted**. The two clips with no cross-shot candidates report no change at all —
which is the §5.8 fix working: absence no longer masquerades as refusal.

### 6.3 Cost (STEP 22)

| clip | resolution | identity ms/frame A | B | total ms/frame A | B |
|---|---|---|---|---|---|
| `edwin_720p` | 720p60 | 0.077 | 0.107 | 309.7 | 342.4 |
| `kff_1080p` | 1080p | 0.116 | 0.079 | 405.5 | 334.1 |
| `video21_1080p` | 1080p | 0.053 | 0.057 | 316.2 | 317.1 |
| `night_portrait` | 720×1280 | 0.043 | 0.052 | 305.1 | 322.5 |

**The A-vs-B differences go both ways and are run-to-run noise, not a cross-shot effect.**
`kff_1080p` is *faster* with the policy on and `edwin_720p` slower, by margins larger than
the entire identity stage costs. What the table does support: the identity layer runs at
**0.04–0.12 ms/frame against a ~320 ms frame**, i.e. **~0.03% of frame time**, and
enabling cross-shot does not move that out of the noise.

- **FPS**: ~3.1 frames/s end-to-end, set entirely by the four detectors and pose. The
  identity layer is not a factor.
- **VRAM**: the identity layer allocates **nothing** on the GPU — it is Python plus a
  scipy assignment. In-process peak-VRAM figures are deliberately **not quoted**; they
  fluctuate with no relation to configuration, the same uninterpretable-in-process trap
  documented for the pose benchmark.
- **CPU process RSS**: **NOT_MEASURED** as an attributable number. This process also holds
  the interpreter, torch and four models; attributing RSS drift to the identity layer
  would repeat exactly the error above. What *is* measured is the layer's own allocation,
  by `tracemalloc`, in §5.9.

### 6.4 Memory

| clip | max profiles held | max identities retained |
|---|---|---|
| `edwin_720p` | 3 | 3 |
| `kff_1080p` | 7 | 8 |
| `video21_1080p` | 4 | 5 |
| `night_portrait` | 6 | 6 |

Flat, and a function of players on court rather than of frame count. **These clips are far
too short to establish that** — see §5.9, where a 54,000-frame soak found the opposite and
produced the fix that makes this table meaningful.

### 6.5 Failure isolation (STEP 23)

| clip | injected failure fired | frames produced vs B | players/frame identical | identity failures recorded |
|---|---|---|---|---|
| `edwin_720p` | 176× | **0 lost** | yes | 176 |
| `kff_1080p` | 144× | **0 lost** | yes | 144 |
| `video21_1080p` | 118× | **0 lost** | yes | 118 |
| `night_portrait` | 50× | **0 lost** | yes | 50 |

The failure is injected on the **class**, and `injected_failure_actually_fired` is asserted
non-zero — `run()` constructs the manager itself, so an instance patch applied beforehand
is silently discarded and the check would pass for the wrong reason. Every frame survives,
every player survives, and the identity field degrades to an explicit null.

### 6.6 Test suite

**469 tests pass, 0 fail** — **417 pre-existing plus 52 new**, exactly additive. No
existing test was modified and no existing assertion weakened; the one existing test this
work broke was fixed by making its invariant true again (§5.6).

| file | tests |
|---|---|
| `src/tests/test_cross_shot_identity.py` (new) | 52 |
| `src/tests/test_identity.py` | 32 |
| `src/tests/test_pose_quality_gate.py` | 51 |
| everything else, unchanged | 334 |

---

## 7. MOT metrics (STEP 19)

```
IDF1              NOT_MEASURED
ID Precision      NOT_MEASURED
ID Recall         NOT_MEASURED
ID switches       NOT_MEASURED
Fragmentation     NOT_MEASURED
HOTA              NOT_MEASURED
MOTA              NOT_MEASURED
```

These are **frame-level** identity metrics and require frame-level ground truth — a
persistent player id on every box on every frame — which does not exist for this project.
They cannot be derived from continuation episodes: an episode says two tracks are the same
person, not who is in every box. STEP 19 explicitly forbids estimating them from the
100–200 identity episodes, and they are not estimated. The annotation format that would
make them computable is specified in `IDENTITY_DATA_COLLECTION_SPEC.md` §"Dataset B".

---

## 8. Unseen-video validation (STEP 20)

Two exercises, because the first is a null result on its own.

### 8.1 The mined corpus, `video4` (All India Senior Ranking) — never used in development

| | |
|---|---|
| shot boundaries detected | 2 (`video4_s165`), 0 (`video4_s40`) |
| cross-shot candidate pairs generated | **0** |
| matched / rejected / ambiguous | 0 / 0 / 0 |
| false merges / false splits | 0 / 0 |

**Reported as the null result it is.** Zero candidate pairs means the path never executed,
which shows it is inert on footage that does not present the situation and says nothing
about its accuracy when footage does.

### 8.2 Live pipeline, cross-shot forcibly enabled, on unseen clips

The A/B (§6) runs the full pipeline with the policy **enabled** on four clips, two of
which contain real camera cuts and are outside the cross-shot corpus entirely —
`video21_1080p` (amateur 1080p) and `night_portrait` (the difficult unseen night clip).
This is the closest thing to a genuine unseen-video exercise available.

| clip | cuts present | cross-shot pairs considered | accepted | rejection reason |
|---|---|---|---|---|
| `edwin_720p` | none | 0 | 0 | — |
| `kff_1080p` | yes | **8** | **0** | `BOUNDARY_TYPE_NOT_PERMITTED` ×8 (all dissolves) |
| `video21_1080p` | yes | **2** | **0** | `OLD_PROFILE_TOO_FEW_OBSERVATIONS` ×2 |
| `night_portrait` | yes | 0 | 0 | — |

**10 cross-shot pairs were considered on live footage and none was accepted.** Every
refusal is attributable and neither is a distance rejection:

- **kff_1080p** — all eight transitions in the gaps were **dissolves**, and
  `allow_dissolve: false` refuses them before any geometry is computed. The gaps were 27
  and 78 frames, well inside the stub window, so the only thing standing between these
  pairs and a match was the boundary-type gate.
- **video21_1080p** — the old identity's profile had **fewer than 3 court-valid
  observations**. That clip is almost entirely court-invalid, so the profile requirement
  bites before the distance does.

**Every cross-shot match was manually audited: there were none.** The requirement is
vacuously satisfied and carries no evidential weight, and it is recorded that way rather
than as a clean sheet.

What this *does* establish, and it is not nothing: on real footage with real cuts, the
enabled policy produced **zero false merges** and the refusals came from the structural
gates that were specified in advance rather than from an accidental path.

---

## 9. Limitations

1. **Single video.** Every cross-shot candidate comes from `video1`. Nothing here
   generalises, and nothing here has been shown to generalise.
2. **No positive class.** 0 `SAME_PLAYER` in 42 labelled episodes. Not a sampling
   accident — the footage cannot produce a human-confirmable positive (§3.3).
3. **The labelling pass was not blind** and had no second reviewer (§3.4).
4. **14 of 56 sampled episodes are unlabelled.**
5. **Replay/graphic rejection is untested on real data** — 0 of 42 gaps were match play,
   and none were labelled `REPLAY` (§4.4). The rule is unit-tested on synthetic input only.
6. **Doubles is the hard case and the only case measured.** Court-plane evidence cannot
   separate teammates (§4.1). Singles was never exercised because no singles video in the
   corpus produced a cross-shot pair.
7. **`player_format` is implemented as a structural constraint and never exercised** —
   `auto` is shipped, and singles/doubles cardinality has no measured effect.
8. **The A/B's B configuration uses uncalibrated stub thresholds.** They measure cost and
   prove the path executes. They are not an operating point and must never be copied into
   production; the `ConfigError` in §5.1 is what makes that mistake loud.
9. **MOT metrics do not exist** (§7).
10. **The memory soak is synthetic.** It drives the manager directly with generated
    tracks, so it measures the retention structures faithfully and says nothing about
    real detector behaviour over 30 minutes. It also accepts many cross-shot matches
    because recycled tracks reappear at the same court positions by construction — that
    match rate is an artefact of the generator and carries no accuracy information.
11. **No claim of constant player identity for uploaded video.** See §11.

---

## 10. Promotion rule (declared before evaluation)

| criterion | required | measured | pass |
|---|---|---|---|
| C1 sufficient cross-shot ground truth | ≥ 100 episodes with a non-empty SAME_PLAYER class | 42 labelled, **0 SAME_PLAYER** | ❌ |
| C2 validation / frozen test video-disjoint | ≥ 3 videos with ≥ 5 episodes each | **1 video** has any at all | ❌ |
| C3 SAME_PLAYER recall beats creating a new id | measurable improvement | unmeasurable — baseline and model score identically with no positives | ❌ |
| C4 false-merge rate below ceiling | ≤ 0.05 | 0, but only because the policy refuses everything; carries no information | ❌ |
| C5 ambiguity rejection works | near-ties resolve to AMBIGUOUS | verified by test; 4 of 12 real groups are near-tied, so it is load-bearing | ✅ |
| C6 no systematic camera-cut failure | no reproducible failure mode | NOT_MEASURED without positives | — |
| C7 unseen video consistent | consistent behaviour | 0 candidate pairs on `video4` (path never ran); on live unseen clips 10 pairs considered, 0 accepted, every refusal attributable | — |
| C8 all tests pass | suite green, no assertion weakened | see §6 | ✅ |
| C9 no same-shot regression | byte-identical with cross_shot off | verified field-for-field | ✅ |
| C10 performance in budget | no measurable cost when disabled | see §6 | ✅ |

**C1, C2, C3 and C4 fail. The rule requires all of them. `cross_shot.enabled` stays false.**

---

## 11. The production claim, stated exactly

The system **does not** provide a constant player identity for every uploaded video, and
this work does not move it closer to that claim on measured evidence.

What it does provide, unchanged from the previous task:

- **`track_id`** — the tracker's local id. Short-lived; dies at fragmentation and at cuts.
- **`stable_player_id`** — persistent *within one shot* of one video, when the gap is
  1–75 frames, the court validates at both ends, positions agree on the ground plane,
  there are ≥3 reliable observations and no runner-up within the margin. Otherwise null.
  **It does not survive a camera cut**, and after this task that is a measured refusal
  rather than an unexamined default.
- **`global_player_id`** — always null.

What was added: the machinery to carry an identity across a validated cut, shipped inert,
with the measurement that says why it is inert and a dataset spec (§ `CROSS_SHOT_IDENTITY_DATASET_SPEC.md`)
that says what footage would settle it.

---

## 12. What would change this decision

1. **Singles footage.** The single highest-yield change, and it costs only source
   selection: two players, opposite kit, opposite ends — every cross-shot pair decidable.
2. **Doubles where teammates are visually distinguishable**, or where shirt backs are
   legible in the wide shot.
3. **≥ 10 videos, each with ≥ 5 cross-shot episodes**, so a video-disjoint three-way split
   exists.
4. **≥ 50 confirmed `SAME_PLAYER` episodes**, so a threshold has something to separate.
5. **A blind pass-1 reviewer** who has not seen the candidate table, and an independent
   pass 2.

Full protocol in `CROSS_SHOT_IDENTITY_DATASET_SPEC.md`.

---

## Artefacts

| file | what it is |
|---|---|
| `CROSS_SHOT_IDENTITY_MODEL.json` | the locked NOT_MEASURED policy record and the promotion criteria |
| `CROSS_SHOT_IDENTITY_DATASET_SPEC.md` | what to collect, and the footage requirement that failed here |
| `src/identity/cross_shot.py` | the policy, profiles, boundary semantics, one-to-one assignment |
| `player_tracking/cross_shot_groundtruth.py` | the miner, blind packet contract, evaluation |
| `scripts/mine_cross_shot_candidates.py` | candidate mining + split feasibility |
| `scripts/make_cross_shot_packets.py` | blind review packets |
| `scripts/write_cross_shot_labels.py` | the labels, with per-row provenance and the contamination record |
| `scripts/analyse_cross_shot.py` | the §4 measurements |
| `scripts/cross_shot_ab.py` | A/B regression, performance, failure isolation |
| `scripts/benchmark_cross_shot_memory.py` | the 54,000-frame memory soak |
| `src/tests/test_cross_shot_identity.py` | 52 tests |
| `outputs/cross_shot/` | candidates, packets, labels, analysis, A/B |
