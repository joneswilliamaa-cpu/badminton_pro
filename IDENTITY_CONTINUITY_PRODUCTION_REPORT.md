# Track Fragmentation and Identity Continuity — Production Report

Every figure was measured by a script in this repository. The analysis layer is CPU-only,
reuses the tracker's existing Kalman state, and **never rewrites a track id**.

> **Headline: the classifier is built, calibrated and instrumented — and it does not yet
> work well enough to trust.** Against the manually verified Video 2 events it scored
> **precision 0.0, recall 0.0**, and visual review of its single Video 2 fragmentation
> call shows it connected two *different* players. That is the finding. This report does
> not claim a working fragmentation measurement, and it does not use these numbers to
> argue for or against ReID.

---

## 1. Problem definition

The previous ID-switch audit had to separate fragmentation from identity confusion by
hand, seven events at a time. That does not scale. This component was to make the
distinction automatic.

## 2. Fragmentation vs ID switch

| | fragmentation | true ID switch |
|---|---|---|
| what happens | player X's track dies; X gets a **new** id | player X is assigned player Y's **existing** id |
| ids involved | one player, two ids | two players, tangled ids |
| downstream cost | statistics **split** | statistics **wrong** |
| signature | a track ends, another begins | a **live** id jumps position |

The signature difference is what makes the two mechanically separable, and it is encoded
directly: `_true_id_switches()` only ever fires on a *teleport* — a live track moving more
than 2.5 of its own heights in one frame onto another track's last position. A track
ending and another starting can never produce that, so **fragmentation cannot be
miscounted as a switch by construction**, pinned by
`test_fragmentation_is_never_counted_as_an_id_switch`.

## 3. Track lifecycle architecture

`IdentityContinuityAnalyzer.observe()` runs per frame and copies a handful of scalars per
live track — provenance counts, court position, velocity, shot id, and the Kalman
`(mean, cov)` at death. Everything expensive runs once in `analyse()`. Measured cost:
**0.027–0.041 ms/frame**.

## 4. Candidate continuation algorithm

Pairs are proposed only when: the old track ended before the new began, the gap is within
`max_continuation_gap_frames: 60` (twice the tracker's lost-track lifetime), and **both
ends are in the same shot**. Shot continuity is a hard gate, not a score.

## 5. Fragmentation scoring

Five interpretable components, each in [0,1], each reported:

| component | shape | weight |
|---|---|---:|
| temporal | `exp(-(gap-1)/15)` | 1.0 |
| position | `exp(-(pred_err/height)/1.0)` — the **tracker's own** forward prediction | 2.0 |
| motion | court-velocity direction agreement | 0.5 |
| scale | `exp(-|log(height ratio)|/0.35)` | 1.0 |
| court | `exp(-court_dist/2.0)`, **only when valid at both ends** | 1.0 |

Position carries double weight because it and temporal are the only two always available;
court and motion vanish whenever the homography is rejected.

## 6. Threshold calibration

Not guessed. Measured over 14 candidate pairs across both clips:

```
scores   0.796 | 0.555 0.470 0.382 0.359 0.346 0.343 0.317 0.316 0.302 0.220 0.213 0.201 0.120
pred px     20 |  102   156 | 344  490  497  505  517  571  581  583  612 1054 1154
```

`fragmentation_min_score: 0.65` sits inside the widest gap in the score distribution
(0.555→0.796). `different_player_max_score: 0.50` sits below it; between them the verdict
is AMBIGUOUS. `min_score_margin: 0.10` sits between the two observed competing-candidate
margins (0.019 and 0.435).

## 7-8. Ambiguity, exit/re-entry, loss attribution

Ambiguity is resolved per **new** track: best vs runner-up, and a margin under 0.10 yields
AMBIGUOUS rather than a forced answer. Exit/re-entry requires both ends near a frame edge
plus a gap ≥20 frames, and takes precedence over fragmentation. Termination is attributed
from the existing provenance tail — measured on Video 2: `NO_DETECTOR_EVIDENCE` 8,
`EDGE_OF_FRAME` 3, `UNKNOWN` 3.

## 9. Manual validation — the classifier failed

Run on `original_recovery`, the configuration the manual audit used, because track
numbering differs under `fixed_recovery`.

| old | new | manual | automatic | score | agrees |
|---:|---:|---|---|---:|---|
| 2 | 5 | NOT_A_CONTINUATION | NOT_A_CONTINUATION | 0.451 | yes |
| 3 | 9 | NOT_A_CONTINUATION | **TRACK_FRAGMENTATION** | 0.796 | **no** |
| 8 | 10 | TRACK_FRAGMENTATION | NOT_A_CONTINUATION | — | **no** |
| 8 | 12 | NOT_A_CONTINUATION | NOT_A_CONTINUATION | 0.346 | yes |
| 16 | 17 | TRACK_FRAGMENTATION | NOT_A_CONTINUATION | — | **no** |
| 16 | 18 | NOT_A_CONTINUATION | AMBIGUOUS | 0.507 | ambiguous |
| 19 | 20 | TRACK_FRAGMENTATION | AMBIGUOUS | 0.555 | ambiguous |

**correct 2, incorrect 3, ambiguous 2. Fragmentation precision 0.0, recall 0.0.**

Two separate causes, and they matter differently:

**(a) The ground truth partly answers a different question.** The earlier audit asked
*"is this a recovery-introduced ID switch?"* and labelled events 1 and 2
`FALSE_HEURISTIC_FLAG` because they appeared in **both** pipelines. That establishes they
were not recovery-introduced; it never established they were not continuations. So for
those two rows the manual label is not a valid answer to *"is this the same player?"*

**(b) Tracks 10 and 17 never existed as confirmed tracks.** Verified: they are absent from
the lifecycle records entirely. They were TENTATIVE tracks that died without confirming —
the old heuristic flagged at track *creation*, which is the defect the previous task
fixed. The manual verdicts "track 8 → track 10 is fragmentation" therefore describe an
episode whose "new track" was a transient, not a lasting identity. The classifier is
correct to have no opinion about them, but that means **the comparison cannot score them
either way**, and reporting 0.0/0.0 as a straight verdict on the classifier would be
misleading.

## 10. Automatic classification, and why it is also not trusted

| classification | Video 1 | Video 2 |
|---|---:|---:|
| CAMERA_CUT_RESET | 13 | 0 |
| CONTINUOUS_IDENTITY | 5 | 6 |
| GRAPHIC_WIPE_TRANSITION | 2 | 0 |
| PLAYER_REENTERED_FRAME | 2 | 0 |
| DETECTION_LOSS | 0 | 2 |
| AMBIGUOUS | 1 | 2 |
| **TRACK_FRAGMENTATION** | **0** | **1** |
| **TRUE_ID_SWITCH** | **0** | **0** |

Video 1's structure is reassuring: 13 cut resets and 2 wipe transitions on a clip with 11
measured shot boundaries, and **zero** fragmentation claimed. The shot gating works.

Video 2's single fragmentation call was reviewed frame by frame
(`visualizations/fragmentation/cont_002_t3_to_t8.jpg`) and **is wrong**: old track 3 sits
on a yellow-shirted player while new track 8 is on a red-shirted far-court player. Two
different people, connected by a 19.74 px prediction error and a 0.796 score.

The failure mode is now understood: **when two players occupy the far court at similar
scale, image-space prediction plus court distance cannot separate them.** Both are
metrically close; nothing in the current evidence set encodes *which* player.

## 11-12. Metrics

### Video 1 — KFF Singapore doubles, 1800 frames, 11 shot boundaries

| metric | baseline | original recovery | fixed recovery |
|---|---:|---:|---:|
| player tracks | 27 | 28 | 28 |
| candidate pairs | 7 | 6 | 6 |
| fragmentation events | 0 | 0 | 0 |
| ambiguous | 2 | 1 | 1 |
| true ID switches | 0 | 0 | 0 |
| camera cut resets | 13 | 13 | 13 |
| re-entries | 2 | 2 | 2 |
| fragmentation rate /min | 0.000 | 0.000 | 0.000 |

### Video 2 — EDWIN JOY doubles, 3600 frames, 0 shot boundaries

| metric | baseline | original recovery | fixed recovery |
|---|---:|---:|---:|
| player tracks | 15 | 17 | **14** |
| candidate pairs | 7 | 11 | 8 |
| fragmentation events | 2 | 1 | 1 |
| ambiguous | 1 | 3 | 2 |
| true ID switches | 0 | 0 | 0 |
| fragmentation rate /min | 2.000 | 1.000 | 1.000 |
| median fragmentation score | 0.732 | 0.796 | 0.796 |

The fixed recovery configuration produces the fewest tracks (14) and the fewest candidate
pairs — consistent with the staleness fix having removed real fragmentation — but given
section 10, the fragmentation counts themselves are not yet reliable enough to quote as
evidence.

## 13. Performance

| | Video 1 | Video 2 |
|---|---:|---:|
| **identity continuity** | **0.027 ms/frame** | **0.041 ms/frame** |
| total pipeline | 60.07 ms/frame | 49.06 ms/frame |
| FPS | 16.65 | 20.38 |
| peak VRAM | 1658 MB | 1851 MB |

**Under 0.05 ms/frame — below 0.1% of the frame budget.** CPU only: no second detector,
no VLM, no appearance embeddings, no GPU work in the analysis layer.

## 14. Known limitations

1. **The classifier is not validated.** Precision and recall against the manual set are
   0.0, and its only Video 2 fragmentation call is visually wrong.
2. **The manual ground truth is not fit for this question** for 2 of 7 events, and 2 more
   reference tracks that never confirmed. A new ground-truth pass is needed, labelled
   against *"is this the same physical player?"*
3. **Same-scale, same-region players are not separable** by the current evidence set.
   This is the core gap.
4. **No fragmentation was observed on Video 1 at all**, so the fragmentation path is
   effectively calibrated on a handful of Video 2 pairs — 14 candidate pairs total is a
   thin basis for five thresholds.
5. **AMBIGUOUS is doing real work** (2–3 events per clip). That is honest behaviour, but
   it means the layer defers rather than answers on a meaningful fraction of events.

## 15. Is ReID necessary?

**Cannot be determined from this work, and I will not claim otherwise.**

The brief conditions a ReID recommendation on measured evidence that detector recovery
plus the tracker cannot maintain identity continuity. That evidence does not exist yet,
because the instrument built to produce it is itself unvalidated. What *is* measured:

- **0 true ID switches** on both clips, across all three configurations — the failure ReID
  would primarily address is not occurring.
- Fragmentation counts are low (0 on Video 1; 1–2 on Video 2) but **untrustworthy**.
- The one concrete failure identified — two far-court players at similar scale being
  connected — is precisely the case an appearance model would resolve. That is a *reason
  to suspect* ReID may help, not evidence that it is needed.

Verdict: **MAY BE NEEDED**, pending a validated fragmentation measurement. Adopting ReID
now would be adding a model to fix a problem whose size is unknown.

---

```
IDENTITY CONTINUITY
-------------------
Video 1 tracks:                 28 player tracks (fixed recovery), 1800 frames
Video 2 tracks:                 14 player tracks (fixed recovery), 3600 frames

TRACK FRAGMENTATION
-------------------
Video 1 fragmentation events:   0 automatic
Video 2 fragmentation events:   1 automatic - REVIEWED BY EYE AND FOUND INCORRECT
                                (old track 3 on a yellow-shirted player, new track 8 on a
                                 red-shirted far-court player: two different people)

Fragmentation rate:             Video 1  0.000 /min, 0.000 /1000 frames
                                Video 2  1.000 /min, 0.278 /1000 frames
                                Both figures are unreliable - see EVIDENCE

IDENTITY SWITCHES
-----------------
Confirmed true ID switches:     0 on both clips, all three configurations
Automatic heuristic flags:      0 (corrected ID-switch heuristic)
False heuristic flags:          4 of the 7 original Video 2 flags, established in the
                                previous audit and re-confirmed here: tracks 10 and 17
                                never existed as confirmed tracks

EVENT CLASSIFICATION
--------------------
Manual validation events:       7
Correct:                        2
Incorrect:                      3
Ambiguous:                      2

Fragmentation precision:        0.0
Fragmentation recall:           0.0

PERFORMANCE
-----------
Continuity analysis:            0.027 ms/frame (video 1)   0.041 ms/frame (video 2)
Total pipeline:                 60.07 ms/frame (video 1)   49.06 ms/frame (video 2)
FPS:                            16.65 (video 1 1080p)      20.38 (video 2 720p)
Peak VRAM:                      1850.9 MB of 12288 MB (analysis layer uses none - CPU only)

REID DECISION
-------------
MAY BE NEEDED

Reason:
0 true ID switches were measured on both clips across all three configurations, so the
failure ReID chiefly addresses is not occurring. Fragmentation counts are low but
UNVALIDATED - precision and recall against the manual set are both 0.0, and the single
Video 2 fragmentation call was visually confirmed wrong. The one concrete failure found
is two far-court players at similar scale being connected by position and court distance
alone, which is the case an appearance model would resolve. That is grounds to suspect
ReID may help, not measured evidence that it is required. Adopting it now would be adding
a model to fix a problem of unknown size.

PRODUCTION STATUS
-----------------
NEEDS IMPROVEMENT

EVIDENCE
--------
The analysis layer is complete, calibrated from measured distributions rather than
guesses, costs 0.027-0.041 ms/frame on CPU, adds an additive perception field without
rewriting any track id, and passes 17 new tests (55 total, all green). Its structural
behaviour is sound: Video 1 produced 13 camera-cut resets and 2 wipe transitions against
11 measured shot boundaries and claimed zero fragmentation, and TRUE_ID_SWITCH is
mechanically unable to fire on a fragmentation pattern. But the classification itself is
not yet correct: against the 7 manually verified Video 2 events it scored 2 correct, 3
incorrect, 2 ambiguous, precision 0.0 and recall 0.0, and frame-by-frame review of its
only Video 2 fragmentation call showed it connected two different players. Part of that
disagreement is a defect in the ground truth - two events were labelled for a different
question, and two reference tracks that never confirmed - so the 0.0 figures understate
the classifier as much as they indict it. Either way, fragmentation is not yet measurable
to production standard.

NEXT STEP
---------
Build a proper identity-continuity ground-truth set: sample 40-60 track-end/track-start
episodes across both clips, label each by eye against the single question "is this the
same physical player?", and re-measure precision and recall. Every conclusion in this
report is limited by the absence of that set - 14 candidate pairs and 7 mislabelled
events cannot calibrate five thresholds or settle the ReID question, and no further
scoring work is worth doing until the measurement can be trusted.
```
