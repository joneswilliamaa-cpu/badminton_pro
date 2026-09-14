# PLAYER–RACKET ASSOCIATION

## 1. Production decision

```
PLAYER_RACKET_ASSOCIATION : CONDITIONALLY_READY   (shipped DISABLED)
POSE AS ASSOCIATION EVIDENCE : MEASURED, NOT PROMOTED
TEMPORAL CONSISTENCY         : MEASURED, NOT PROMOTED
GLOBAL_PLAYER_ID             : unchanged, ALWAYS NULL
CROSS-SHOT IDENTITY          : unchanged, DO_NOT_SHIP
```

The layer is built, integrated, measured and locked, and it ships **`enabled: false`** with
its validation-selected operating point recorded in the config so enabling it is a
one-line change on numbers nobody invented.

**Why not PROMOTE.** The frozen test is clean — 9/9 correct associations, **0 false
associations**, 5/5 correct rejections — but it is **14 episodes**. The Wilson interval on
that is **[0.70, 1.00]**, and the interval is the honest headline, not the point estimate.
Two of the seven source clips carry no labels at all. The mechanism is measured to be
**safe**; it is not yet measured to be **broadly correct**.

**Why not DO_NOT_SHIP.** Nothing measured argues against it. Every labelled false-positive
racket, every non-badminton frame, every off-frame predicted box and every equidistant
pair resolved to a refusal rather than a wrong player, on both the frozen test and a
negative-control clip.

---

## 2. Interface audit (STEP 1)

Run on the real pipeline across **7 source videos, 2,400 frames, 2,773 racket detections,
6,194 player records** — `scripts/audit_racket_interfaces.py`.

| question | answer |
|---|---|
| racket bbox space | **source video pixels.** `scale_to_source()` is applied at the component boundary |
| player bbox space | **source video pixels**, same convention |
| pose keypoint space | **source video pixels** — `pose_estimator` states "input boxes and output keypoints are both SOURCE VIDEO PIXELS" |
| do the three agree? | **yes, verified**: 0 racket boxes out of frame bounds, 0 non-finite, across 2,773 detections |
| frame index / timestamp | **0 index gaps, 0 non-monotonic timestamps** in all 7 clips |
| has NMS been applied? | **No.** `RacketComponent` sorts by score and truncates to `max_detections`; there is no IoU suppression (the shuttle path has one, racket does not) |
| can detections duplicate? | **Yes, rarely.** 3 pairs at IoU ≥ 0.5 in 2,773 detections, **max pair IoU 0.92** |
| multiple rackets per frame? | **Yes, routinely.** Up to 4. **1,976 of 2,773 detections are on multi-racket frames** |
| is racket confidence calibrated? | **No.** It is raw detector confidence. Per-clip medians range 0.48–0.72, and the detector's own validation shows matched 0.719 vs unmatched 0.579 — heavily overlapping. It is never used as a probability here |
| detection ordering | confidence-descending on **300/300 frames of every clip**, so `racket_detection_id` (the array index) is stable and meaningful |

**Three findings shaped the design:**

**A1 — court geometry is usually unavailable.** `video1_kff` is court-valid on 6/300
frames, `video3_usopen` on 0/300, `night_portrait` on 18/300. Association therefore
normalises by **player bbox height**, not court coordinates, and works identically on
court-invalid frames.

**A2 — racket box scale varies 45×.** Median box area is 48,734 px² in `video3_usopen`
against 1,089 px² in `video4_allindia`. The detector's own report already says it
"localises poorly" (AP75 0.153). Only the box **centre** is used, never its extent.

**A3 — the schema's provenance vocabulary is lowercase.** The brief names these
`REAL_DETECTION / RECOVERED_DETECTION / PREDICTED`; the record has always published
`detected / recovered / predicted`. The first version of the eligibility check matched the
conceptual spelling and **silently made every predicted player eligible**. Caught by a
schema round-trip, fixed, and pinned by
`test_the_provenance_vocabulary_matches_what_the_schema_publishes`.

---

## 3. The association contract (STEP 2)

Additive, under `players[].racket_association`. `SCHEMA_VERSION` stays `1.0`; the key is
**absent** unless the layer is enabled.

```json
{
  "status": "ASSOCIATED",
  "racket_detection_id": 0,
  "association_score": 0.9124,
  "evidence": {
    "bbox_geometry": {"gap_px": 20.0, "gap_player_heights": 0.083,
                      "containment_in_player": 0.0, "player_height_px": 240.0,
                      "score": 0.9124},
    "pose_geometry": null,
    "temporal_consistency": null
  },
  "reason": "ACCEPTED",
  "provenance": "BBOX_GEOMETRY"
}
```

### Every status, and when it occurs

| status | meaning | reachable via |
|---|---|---|
| `ASSOCIATED` | one racket accepted for this player | score ≥ threshold, unambiguous, won the assignment |
| `NONE` | evaluated, no racket associated | no racket in frame; no racket within the distance gate; every racket box invalid |
| `AMBIGUOUS` | evidence did not separate the candidates | runner-up within `ambiguity_margin` — **both** tied players are told |
| `REJECTED` | a racket was considered and failed | score below threshold, or the racket went to a better candidate |
| `NOT_EVALUATED` | the layer did not run for this player | disabled; policy `NOT_MEASURED`; player is `predicted`; track unconfirmed; player box invalid |

All five are produced by constructed inputs in
`test_every_status_and_every_reason_is_reachable`; there is no aspirational code.

### Rules the schema enforces

1. `ASSOCIATED` must carry **both** a racket id and a score.
2. A score may appear on another status **only alongside a racket id** — a `REJECTED`
   record legitimately reports the score it achieved ("0.72 against a 0.86 bar"). An
   **orphan score** is refused. `AMBIGUOUS` carries no score, because the status means no
   single score decided.
3. `racket_detection_id` must index **this frame's** `rackets` array — it is a
   within-frame index, not a persistent id, and out-of-range is a schema error.
4. The score is **never** called a confidence or a probability. Nothing is calibrated.
5. The original racket detection is never mutated; `rackets[]` is untouched.

**Rule 2 was wrong on the first pass** and the integration run caught it: it banned scores
on every non-`ASSOCIATED` status, which rejected the associator's own coherent `REJECTED`
records at frame 65 of the first pipeline run. The fix tightened the property that
actually matters (no number without a referent) instead of loosening the check.

---

## 4. The baseline (STEP 3) and what it deliberately does not use

Racket-centric inside, player-centric outside: the decision is per racket (a racket has
one owner), the published record is per player, and a single one-to-one assignment
reconciles them.

**`geometry_score`** — two bounded, interpretable terms:

- **proximity** `exp(-gap / tau)`, where `gap` is the distance from the racket **centre**
  to the nearest point of the player box, measured in **player heights**. Exactly 1.0 when
  the centre is inside the box. Normalising by height is what makes near-court and
  far-court comparable without court geometry (§A1), and it is pinned by a test that
  scores the same configuration at two scales.
- **containment** — fraction of the racket box inside the player box. Selected weight
  turned out to be **0.0**: a racket at full arm extension is not contained at all, so the
  term costs recall without buying precision.

**`pose_score`** — side-agnostic minimum distance from the racket centre to the **set** of
upper-limb keypoints, gated on `pose_status ∈ {HIGH, MEDIUM}`. It never names a side,
never infers a racket hand, never uses a trajectory; swapping every left/right pair leaves
the value bit-identical, pinned by `test_pose_is_side_agnostic`.

> **A note the brief's framing deserves.** `pose_quality.capabilities()` permits, at HIGH:
> `player_position, player_movement, court_coverage, lower_body_geometry,
> footwork_envelope, fine_footwork, torso_posture`. There is **no permitted upper-limb
> feature at any level** — `wrist_trajectory` is in `ALWAYS_RESTRICTED` at PCK@0.10 0.736
> with a 64–71 px p90 error. A racket is held at the end of an arm, so the most
> informative pose signal is precisely the one the gate says this model cannot support.
> The term here is therefore not licensed by the gate's feature list; it is a candidate
> whose value is an empirical question, and §6 answers it.

**`temporal_score`** — decaying support from *this track's own* recent accepted
associations. It can only reinforce a geometric candidate that already exists; it never
creates one. Returns `None`, never zero, when there is no history — "not seen holding a
racket" and "recently seen holding one" are different facts.

**Combination** is a weighted mean over the components that **exist**, so a missing pose
widens uncertainty rather than counting against a player.

---

## 5. Dataset, split and leakage audit (STEP 7/8)

### 5.1 What was built

One episode = **one racket detection**, with its candidate player set (every player within
a deliberately generous **3.0 player-heights** — 6× any shippable gate, so the labels can
show where the real boundary is).

- **2,773 racket detections mined** across 7 clips
- **84 frozen** by an equal per-clip quota (12 each), stratified over 8 axes
- **31 labelled**

| label | n |
|---|---|
| SAME_PLAYER_ASSOCIATION | 22 |
| NO_VALID_PLAYER | 8 |
| AMBIGUOUS | 1 |

### 5.2 Blinding

Packets show raw frames, the racket in amber, candidate players as **letters** (never
track ids, never in score order), non-candidate tracked people in grey, and a zoom.
`assert_blind()` substring-matches the serialised packet at any depth and **passes on all
84**. `gap_player_heights` is banned even though it is a measurement — the whole baseline
is a threshold on it.

The guard fired twice on its own first run, on the bare words `association` (which appears
in the packet's own question and in `SAME_PLAYER_ASSOCIATION`) and `candidates` (which
`candidate_letters` needs). The fix bans the **model-output senses** of each word, not the
word.

This pass **was blind** — the reviewer opened rendered packets directly and never saw the
candidate table. There was still only **one** reviewer, so `review_pass_2` is null
throughout rather than recorded as agreement that never happened.

### 5.3 The split (declared before any label existed)

| split | clips | labelled |
|---|---|---|
| development | video2_edwin, video4_allindia, video5_lindan | **6** |
| validation *(thresholds selected here and nowhere else)* | video1_kff | **8** |
| frozen_test | video3_usopen, night_portrait | **14** scored (+1 GT-ambiguous excluded) |
| negative control | video21_amateur | **2** |

**Leakage controls:** the unit is the whole source video, so no frame is divided across
splits and no rally straddles a boundary; each capture is a single contiguous window per
source, so two splits cannot contain overlapping frames of the same video.

### 5.4 Two real corpus defects found

**D1 — `video21_amateur` is not badminton.** "21_ Video.mp4" is a **screen recording of an
"AI Football Coach" web dashboard playing football**, with the Windows taskbar, browser
chrome and a "Stop sharing" overlay in frame. There is no court and no racket. All **36**
of its racket detections are necessarily false positives. It was removed from the
validation split and retained as a **negative control**.

*Beyond this task:* earlier benchmark work in this project uses this clip as badminton and
describes it as "almost entirely court-invalid". The court is not invalid because the
footage is hard — **there is no court in the video.**

**D2 — the rarity-first sampler over-drew a degenerate cell.** Zero-candidate detections
are 0.7% of the population (20 of 2,773) but the stratified sampler drew **14 of 84**
(17%), because it takes rare cells first. They are analytically determined — with no
candidate there is nothing to choose — so they were excluded from the packets, counted
separately, and the sample re-drawn.

### 5.5 Labelling coverage, stated plainly

**31 of 84 frozen episodes were labelled**, and the shortfall is annotation capacity, not
selection: the reviewed set is a **prefix of each clip's episode-id order**, which was
fixed by sorting on `(clip, frame_index, racket_detection_id)` before any packet was
opened. **`video4_allindia` and `video5_lindan` received no labels at all**, so the
development split is effectively `video2_edwin` alone. This is the single largest
limitation of the measurement.

---

## 6. Ablation (STEP 10) — pose does not help

Selected on **validation only**, with the hard constraint **zero false associations**:

| ablation | correct | false assoc | refused | selected acceptance threshold |
|---|---|---|---|---|
| **A geometry only** | **7 / 8** | **0** | 1 | 0.8625 |
| B geometry + pose | 7 / 8 | 0 | 1 | 0.7371 |
| C geometry + temporal | 7 / 8 | 0 | 1 | 0.8625 |
| D all evidence | 7 / 8 | 0 | 1 | 0.7371 |

Adding pose **moves the score scale** (the selected threshold shifts 0.8625 → 0.7371) and
**changes not one decision**. Temporal likewise. Neither is promoted: promotion requires
measured benefit, and there is none to measure.

> **This ablation was invalid on its first run and was rerun.** The miner stored only
> `pose_status` and `has_keypoints`, so the evaluation harness reconstructed candidates
> with `keypoints: None` — and `pose_score` returns `None` without keypoints. Ablations B
> and D were **byte-identical to A by construction**, and they tied. Reporting "pose adds
> nothing" from that would have been a claim about an experiment that never fed pose in.
> The miner now stores the 17 keypoints, 133 candidates carry them, and the rerun is what
> is tabulated above — the threshold shift is the proof that the term now fires.

---

## 7. Threshold selection (STEP 11)

- Selected on **validation (`video1_kff`, 8 episodes) only**. The frozen test was scored
  **once**, after the config was locked.
- Candidate thresholds are **midpoints between adjacent observed scores**, never observed
  scores. With `score >= threshold`, a threshold placed on an observed value classifies
  that point as accepted, letting a held-out point select the threshold that classifies
  itself.
- Hard constraint: **zero false associations on validation.** At n=8 a non-zero count
  cannot be estimated as a *rate*, so the only defensible constraint is that none occur.
- Tie-breaks, in order: fewer wrong accepts, larger threshold, larger margin, smaller gate
  — every one favouring refusal.

**Locked:** `acceptance_threshold 0.86255`, `ambiguity_margin 0.20`,
`max_gap_player_heights 0.25`, `tau 0.6`, `containment_weight 0.0`, pose off, temporal off.

---

## 8. Frozen test results (STEP 9)

**14 scored episodes** across 2 held-out videos (9 positive, 5 negative); 1 ground-truth
AMBIGUOUS excluded.

| metric | value |
|---|---|
| correct associations | **9 / 9** |
| **false associations** | **0** |
| misses | 0 |
| correct rejections | **5 / 5** |
| association precision | **1.00** — Wilson CI **[0.70, 1.00]** |
| association recall | **1.00** — Wilson CI **[0.70, 1.00]** |
| F1 | 1.00 |
| unassigned rate | 0.357 |
| ambiguity rate | 0 (the policy's AMBIGUOUS status never fired on the test) |

**Per clip** — `night_portrait` 5 correct + 3 correct rejections; `video3_usopen` 4
correct + 2 correct rejections.

**Per candidate count** — 1 candidate: 4 correct + 2 rejections · 2 candidates: 5 correct
+ 1 rejection · 3 candidates: 2 correct rejections.

**Development** (`video2_edwin`, 6): 5 correct, 0 false, 0 misses.
**Negative control** (football screen recording, 2): **0 false associations**.

### What these numbers do and do not support

- The **0 false associations** result is the one that matters and it holds across every
  set, including footage containing no rackets at all.
- **The interval, not the point estimate, is the result.** [0.70, 1.00] at n=9 positives.
- `video3_usopen` is **singles**, so most of its episodes have one candidate, where any
  policy that accepts anything is right. The multi-candidate discrimination is carried by
  `night_portrait` and validation.
- **The policy's own AMBIGUOUS status was never exercised on the frozen test.** Its
  behaviour is verified only by unit test and by one ground-truth ambiguous episode.

---

## 9. False associations and ambiguity

**Zero false associations occurred anywhere.** The traps that were present and survived:

- **ra_005** — a racket held by an **untracked** person at the frame edge, with a
  *detected* candidate only **0.62 player-heights** away whose own racket is elsewhere.
  The 0.25-height gate refuses it.
- **ra_003** — the only candidate is a **predicted** track whose box has drifted **entirely
  off-frame** (x −678…−566). Predicted records are never eligible.
- **ra_055 / ra_056** — rackets lying in a kit bag, held by nobody, with a **person-detector
  false positive on the bag itself** as a candidate.
- **ra_025 / ra_029** — the football screen recording.

**Ambiguity**: one ground-truth AMBIGUOUS episode (`ra_009`, a detection as likely on a
bamboo pole as on a racket). Excluded from precision/recall and reported, never forced
into a class.

---

## 10. Failure-safe behaviour (STEP 12)

Every case below returns an explicit status and **never raises**, verified by test:

racket with zero players · racket with one impossible player · multiple equally plausible
players · duplicate racket boxes · false-positive racket · court-invalid frame · missing
pose · LOW pose · predicted-only player · unconfirmed track · track disappears · shot
boundary · empty frame · NaN/Inf coordinates · degenerate boxes · zero-height player box.

At pipeline level the layer sits behind `_guard`: a raise degrades the `racket_association`
field to an explicit null and **no frame and no player is lost**.

---

## 11. Long-run memory (STEP 13)

**54,000 frames** (30 min at 30 fps), 4 players and 4 rackets per frame, track ids
recycled every 60 frames, a shot boundary every 300:

| | |
|---|---|
| throughput | **0.466 ms/frame** |
| max temporal support held | **4** (= players on court) |
| final support held | 4 |
| association-module allocation, **second half** | **+864 bytes** |

Bounded by construction: support survives only while its track is live **and** inside the
expiry window, both checked every frame, and cleared entirely at every shot boundary.

---

## 12. Performance (STEP 15)

`night_portrait`, 300 frames, 720×1280, CUDA-synchronised:

| | disabled | enabled |
|---|---|---|
| association ms/frame | — | **mean 0.024, p50 0.011, p95 0.071, max 0.290** |
| end-to-end ms/frame | 307.83 | 308.31 |
| peak VRAM (MB) | 2116.4 | 2114.8 |

The layer is **~0.008% of frame time** and allocates **nothing** on the GPU — it is pure
Python plus one scipy assignment. The VRAM figures move in the wrong direction between
configurations (2116.4 disabled vs 2114.8 enabled vs 2317.4 with the block absent), which
is the same uninterpretable in-process allocator behaviour documented for the pose
benchmark; they are quoted only to show the layer adds no allocation.

---

## 13. Regression (STEP 14)

| check | result |
|---|---|
| disabled vs the config block removed entirely | **BYTE-IDENTICAL** across 300 frames |
| track ids, disabled vs enabled | **unchanged** |
| every field except the additive key, disabled vs enabled | **identical** |
| detector checkpoints, tracker, shuttle, identity policy | untouched |

**Full suite: 502 passed, 0 failed** — 469 pre-existing plus 33 new, exactly additive. No
existing test was modified and no existing assertion weakened. The one schema rule that
changed (§3, rule 2) was *tightened to the property that matters* after the integration
run proved the original wording rejected coherent records; its test was rewritten to
assert both halves rather than relaxed.

---

## 14. What is production-ready, restricted, and not claimed

**Production-ready:** nothing new is enabled. The interface audit, the additive schema and
the failure-safe behaviour are.

**Conditionally ready:** the association layer itself — measured safe, locked, shipped off.

**Remains restricted:** pose as association evidence (measured, no benefit) · temporal
consistency (measured, no benefit) · left/right identity, wrists, racket hand,
forehand/backhand (never used; asserted absent from the module source by test) ·
`global_player_id` (always null) · cross-shot identity (unchanged).

**The system explicitly does NOT claim:**

- who **owns** a racket globally — the association is scoped to one frame and to a
  **local** track id, and expires with it;
- **which hand** holds the racket;
- **who hit the shuttle**, or any stroke property;
- that `racket_detection_id` means anything outside its own frame;
- that `association_score` is a probability;
- that a racket detection corresponds to a real racket — the detector's own measured
  precision is 0.810 and this layer inherits every false positive it produces.

---

## 15. What would justify PROMOTE

1. **≥ 150 labelled episodes** with ≥ 4 source videos represented in the labels, not 5
   clips with 2 unlabelled.
2. **A frozen test above ~60 episodes**, so the Wilson interval is worth quoting.
3. **A second independent reviewer** on ≥ 30% and on 100% of AMBIGUOUS.
4. **Multi-candidate doubles episodes in the test set** — the current test leans on a
   singles clip where most episodes have one candidate.
5. **Episodes where the policy's AMBIGUOUS status actually fires**, so ambiguity handling
   is measured and not merely unit-tested.
6. Replacing `video21_amateur` with real amateur badminton footage.

---

## 16. Artefacts

| file | what it is |
|---|---|
| `PLAYER_RACKET_ASSOCIATION_MODEL.json` | the locked config, selection rule, ablation and frozen-test result |
| `src/components/racket_association.py` | the policy, score components, one-to-one assignment |
| `scripts/audit_racket_interfaces.py` | STEP 1 audit + the capture the dataset is mined from |
| `scripts/mine_racket_association.py` | candidate mining, blind packets, `assert_blind` |
| `scripts/write_racket_labels.py` | the labels, with coverage and the corpus defect recorded |
| `scripts/eval_racket_association.py` | ablation, validation-only threshold sweep, frozen test |
| `src/tests/test_racket_association.py` | 33 tests |
| `outputs/racket_association/` | capture, audit, candidates, packets, labels, evaluation, soak, A/B |
