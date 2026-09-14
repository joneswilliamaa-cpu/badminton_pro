# Identity Continuity — Ground Truth Construction and Classifier Validation

**Scope.** Data validation and ground-truth creation only. No ReID model was added, no
detector or tracker was modified, no thresholds were changed, nothing was retrained, and
no track ID was rewritten. The classifier was run exactly as it ships and only its
outputs were read.

**Headline.** A 56-episode manually verified dataset now exists, and against it the
shipped classifier scores **SAME_PLAYER F1 = 0.0** and **DIFFERENT_PLAYER F1 = 0.839**.
It found **zero of the 13 real continuations**. The cause is measured, structural, and
has nothing to do with appearance: the temporal prior is tuned to a window that a
fragmentation episode can never fall inside.

---

## 1. Why the previous 7-event validation was invalid

The earlier round reused seven events from the detection-recovery audit. That audit
asked **"did recovery introduce this ID switch?"**. This work asks **"are old track A and
new track B the same physical player?"**. They are different questions, and the old
labels do not transfer.

| Defect | Detail | Consequence |
|---|---|---|
| Wrong question | Two events were labelled false because they appeared in *both* the baseline and the recovery run | That only proves recovery did not *introduce* them. It never established the two tracks were different people. |
| Non-existent tracks | Tracks **10** and **17** were named as the "new track" | Verified absent from the lifecycle records. They were TENTATIVE tracks that died without ever confirming, so they never held an identity to continue. |
| Heuristic flags treated as truth | The seven came from the old creation-time ID-switch heuristic | A heuristic flag is a hypothesis. It is not a label until a human has looked at it. |
| Sample size | 7 events, of which 4 were unusable | Cannot calibrate five thresholds, and cannot settle a ReID decision. |

The reported "precision 0.0, recall 0.0" from that round is therefore withdrawn as a
performance estimate. It is superseded by section 9, which happens to also report
SAME_PLAYER precision 0.0 — but now on 36 scored episodes with a measured mechanism
behind it, which is a completely different kind of statement.

---

## 2. Definition of SAME_PLAYER vs DIFFERENT_PLAYER

Each episode asks exactly one primary question, and nothing replaces it:

> **Are the old track and the new track the same physical player?**

- **SAME_PLAYER** — the human who held the old track ID is the human now holding the new
  track ID. The track fragmented; one person, two IDs.
- **DIFFERENT_PLAYER** — the new track is on a different human (a teammate, an opponent,
  an official, a spectator, or a player on a background court).
- **UNCERTAIN** — the evidence does not settle it. This is a valid production label and
  the workflow never forces a verdict.

**A track that itself drifted has no answer.** Four episodes involve an old track whose
box migrated between two different people during its life (e.g. `episode_050` /
`episode_051`, where track 8 was born on the dark foreground player at 115 px box height
and died on a small yellow back-court figure at 60 px). "The same physical player" is
not well defined for such a track, and those episodes are UNCERTAIN by construction, not
by indecision.

---

## 3. Candidate mining strategy

`player_tracking/continuity_groundtruth.py :: mine_candidates` enumerates every ordered
pair of player lifecycle records and keeps only valid episodes.

A pair is a **candidate episode** iff:

1. both tracks are **CONFIRMED** (checked against the tracker's own `track_confirmed`
   event log, not inferred),
2. both appear in the lifecycle records,
3. `0 < gap ≤ 60` frames (`identity_continuity.max_continuation_gap_frames`),
4. `old.shot_id_at_end == new.shot_id_at_start`,
5. no hard cut and no dissolve frame lies in `[old_end, new_start]`,
6. the frame range is self-consistent (`gap == new_start − old_end`, non-negative, ordered).

Tracks that **overlap in time are excluded** — two tracks alive simultaneously cannot be
one person resuming.

**Corpus: 46,050 frames, 11 segments, 5 videos, 3 of them never used in any previous
report.**

| segment | video | fps | frames | cuts | player tracks | episodes |
|---|---|---|---|---|---|---|
| video1_s180 | Singapore Open (doubles) | 30 | 3600 | 21 | 46 | 7 |
| video1_s420 | Singapore Open | 30 | 3600 | 14 | 20 | 8 |
| video1_s600 | Singapore Open | 30 | 3600 | 21 | 39 | 4 |
| video2_s300 | Edwin Joy / Kerala | 60 | 7200 | 0 | 22 | 12 |
| video2_s540 | Edwin Joy / Kerala | 60 | 7200 | 0 | 22 | 3 |
| video2_s700 | Edwin Joy / Kerala | 60 | 7200 | 0 | 27 | 12 |
| **video3_s200** | **US Open (singles) — new to this dataset** | 30 | 3600 | 8 | 10 | **0** |
| **video3_s700** | **US Open (singles) — new to this dataset** | 30 | 3600 | 6 | 6 | **0** |
| **video4_s40** | **All India Ranking — new to this dataset** | 30 | 3600 | 0 | 21 | 14 |
| **video4_s165** | **All India Ranking — new to this dataset** | 30 | 2100 | 2 | 12 | 4 |
| **video5_s0** | **Lin Dan highlights — new to this dataset** | 30 | 750 | 2 | 5 | **0** |

**"Unseen" means unseen by the tracker and by every previous report — not unseen by the
court model.** The production court checkpoint was trained on four of these five sources
(Edwin Joy, US Open, Ashith, Lin Dan); **only video1 (Singapore Open) is unseen by the
court model.** That matters because `court_score` and the court-aware association term
depend on the homography, so the court-derived evidence in this dataset is largely
in-domain. It does not affect the SAME_PLAYER findings below — those turn on the temporal
component, and the strongest court-valid segments (video2 at ~99.7%) are also where the
classifier scores worst — but no claim of court-model generalisation should be read into
this corpus.

**64 candidate episodes** mined. Rejections: 2,485 `GAP_OUTSIDE_WINDOW`,
47 `DIFFERENT_SHOT`.

**video3 produced zero episodes across 7,200 frames.** That is a real result, not a
failure: US Open singles has two players on a clean broadcast feed, and the tracker
simply did not fragment. Identity continuity is a doubles-and-clutter problem in this
corpus. `video5` likewise produced none in 750 frames.

---

## 4. TENTATIVE-track exclusion

This is the defect that produced the bogus tracks 10 and 17, so it was verified against
two independent authorities rather than trusted.

| quantity | count |
|---|---|
| tracks **created** | 466 |
| tracks that reached **CONFIRMED** | 350 |
| **tentative-only, never confirmed → discarded** | **116** |
| player lifecycle records | 230 |
| lifecycle records that were never confirmed | **0** |

The analyzer only observes tracks in CONFIRMED/LOST, and `Track.mark_missed` sends a
TENTATIVE track straight to REMOVED — so a tentative-only track *cannot* enter the
lifecycle records. Cross-checking against the tracker's `track_confirmed` event log
confirms the invariant holds exactly: **zero disagreements across all 11 segments.**
116 tracks were created and discarded without ever becoming eligible.

`tests/test_continuity_ground_truth.py :: test_tentative_tracks_are_excluded` pins this
in both directions (unconfirmed old track and unconfirmed new track).

---

## 5. Sampling distribution

Stratified round-robin over rarest cells first (`sample_balanced`, seed 20260821), so
scarce difficulty is spent before abundant easiness. **56 of 64 sampled.** Actual
distribution — not a claimed balance:

| axis | distribution |
|---|---|
| temporal gap | 31+ = **30**, 16–30 = 12, 6–15 = 8, 0–5 = 6 |
| prediction distance | far = **25**, medium = 18, close = 9, very close = 4 |
| court distance | far = 21, unavailable = 18, mid = 12, near = 5 |
| motion similarity | low = 21, unavailable = 20, high = 8, medium = 7 |
| scale change | large = 24, small = 19, medium = 13 |
| player proximity | near = **38**, overlapping = 12, isolated = 6 |

The set is deliberately hard: 30 of 56 episodes have gaps beyond 30 frames, 50 of 56
have another player within two box-widths, and 12 involve overlapping boxes.

**The target of "10–15 likely SAME_PLAYER" was not met by the source data** — only 13
true continuations exist in the sample, at the bottom of that band, and 33 episodes are
DIFFERENT_PLAYER. The corpus contains what it contains; nothing was fabricated to
balance the table.

---

## 6. Manual review methodology

**Blind packets.** `make_continuity_review_packets.py` renders per episode:
`sheet.jpg` (30 frames before the old track dies, the death frame, mid-gap, the birth
frame, +30 after), `crops.jpg` (old track's last box and new track's first box blown up
side by side at equal height), `context.jpg` (10-panel wide strip including in-gap
frames at +2 and +5), and `packet.json`.

Overlays: old track amber, new track cyan, other tracked people grey, the tracker's
Kalman forward prediction as a dashed white box, plus track IDs, detection provenance
(`high`/`reco`/`pred` with confidence), court validity and shot-cut markers.

**Blindness is enforced, not promised.** `assert_blind()` rejects a packet containing any
of `fragmentation_score`, `classification`, `confidence`, `score_margin`, `components`,
any `*_score`, `threshold`, `prediction`, `strata`, or `geometry`, and
`test_review_packet_contains_no_classifier_result` pins it. The dashed prediction box is
*tracker state*, which STEP 4 requires; the classifier's verdict was never shown.

**Two passes.** Pass 1 from `sheet.jpg` + `crops.jpg`. Pass 2, independently, from
`context.jpg`. Disagreement resolves to UNCERTAIN — never to whatever the classifier
said, which is the one resolution that would manufacture agreement with the system under
test.

Pass 2 was run on **18 episodes**: all 14 pass-1 SAME_PLAYER claims plus 4 UNCERTAINs.
The other 5 UNCERTAINs were left single-pass deliberately: under the resolution rule a
pass-1 UNCERTAIN freezes at UNCERTAIN whether pass 2 agrees or disagrees, so a second
look cannot change the label. This is recorded as `passes_run: 1` rather than presented
as a full double review.

**Pass 2 changed three verdicts, which is why it exists:**

- `episode_017` **SAME → DIFFERENT.** The zoomed pass-1 sheet made old track 3 look like
  a head-only box on a yellow player. The wide context shows it at 0.90 confidence on a
  **red far-side** player, while new track 7 is a **yellow near-side** player.
- `episode_006` **UNCERTAIN → DIFFERENT.** Context revealed a broadcast close-up: the old
  track fills the frame, the new track is a tiny background figure.
- `episode_022` **UNCERTAIN → DIFFERENT.** The far-side red pair both moved left
  (302→204, 370→260); track 14 was the *right* red, so its continuation is the man at
  260, not track 18 at 204.

---

## 7. Ground-truth composition

`outputs/identity_ground_truth/labels/ground_truth_identity_continuity.json` — frozen
before any classifier output was joined.

| label | count | share |
|---|---|---|
| DIFFERENT_PLAYER | **33** | 58.9% |
| SAME_PLAYER | **13** | 23.2% |
| UNCERTAIN | **10** | 17.9% |
| **total** | **56** | |

Double-reviewed 18; pass disagreements 3.

Evidence recorded per episode includes jersey names read directly off the video where
legible (`JOY E` on both ends of `episode_020`), unique kit colour (`episode_040`'s blue
shirt is the only blue in the scene), and trajectory reasoning where two teammates in
identical kit had to be separated by tracking the pair jointly.

---

## 8. UNCERTAIN cases

Ten episodes, by cause:

| cause | n | example |
|---|---|---|
| old track has no stable identity (drifted between two people) | 4 | `episode_050/051` — track 8 born on the 115 px foreground player, died on a 60 px back-court figure |
| two identically-kitted teammates both plausible | 3 | `episode_038` — 87 frames since the last real detection, two yellow teammates |
| old track's box drifted into crowd/background, identity unrecoverable | 2 | `episode_019` — track 7's final 60 frames cross boards, plants and spectators |
| camera whip, motion blur | 1 | `episode_024` — death box is pure floor blur |

Three of these are pass-1/pass-2 disagreements (`006`, `017`, `022`) preserved as
UNCERTAIN by the resolution rule even though pass 2 reached a confident verdict. That is
conservative on purpose: an episode two independent looks disagree on is not solid ground
truth.

UNCERTAIN episodes are **excluded from precision and recall** and reported separately.

---

## 9. Classifier evaluation

Predictions were produced during mining and held quarantined in
`candidates/analysis/` until the labels were frozen. Per-pair mapping:
`TRACK_FRAGMENTATION → SAME_PLAYER`, `AMBIGUOUS → AMBIGUOUS`, any other class →
`DIFFERENT_PLAYER`, and **a pair the classifier never nominated → DIFFERENT_PLAYER**
(operationally, those identities stay separate).

| metric | value |
|---|---|
| scored | **36** |
| excluded — ground truth UNCERTAIN | 10 |
| excluded — classifier AMBIGUOUS | 10 |
| accuracy | **0.722** (95% CI 0.560 – 0.842) |
| **SAME_PLAYER** precision / recall / F1 | **0.0 / 0.0 / 0.0**  (tp 0, fp 1, fn 9) |
| **DIFFERENT_PLAYER** precision / recall / F1 | **0.743 / 0.963 / 0.839** (tp 26, fp 9, fn 1) |
| ambiguous rate | 0.179 (10 excluded; 11 AMBIGUOUS overall, one of which falls on an already-excluded UNCERTAIN row) |
| ground-truth uncertain rate | 0.179 |

Over all 56 episodes the classifier answered **DIFFERENT_PLAYER 44 times, AMBIGUOUS 11
times, and SAME_PLAYER once.**

---

## 10. Confusion matrix

Rows = frozen manual label, columns = classifier prediction.

| | SAME_PLAYER | DIFFERENT_PLAYER | AMBIGUOUS |
|---|---|---|---|
| **SAME_PLAYER** (13) | **0** | 9 | 4 |
| **DIFFERENT_PLAYER** (33) | 1 | 26 | 6 |
| **UNCERTAIN** (10) | 0 | 9 | 1 |

**The top-left cell is zero.** Across 13 manually confirmed continuations the classifier
produced not a single `TRACK_FRAGMENTATION`. Its one SAME_PLAYER call, `episode_018`
(gap 4, score 0.796), is a false merge between a yellow player and his **red opponent
across the net**.

---

## 11. Per-stratum results

| stratum | n | accuracy | DIFFERENT F1 | uncertain | ambiguous |
|---|---|---|---|---|---|
| gap 0–5 | 4 | 0.750 | 0.857 | 1 | 1 |
| gap 6–15 | 4 | 1.000 | 1.000 | 3 | 1 |
| gap 16–30 | 9 | 0.889 | 0.941 | 0 | 3 |
| **gap 31+** | **19** | **0.579** | 0.733 | 6 | 5 |
| proximity isolated | 5 | 0.800 | 0.889 | 0 | 1 |
| proximity near | 25 | 0.680 | 0.810 | 7 | 6 |
| proximity overlapping | 6 | 0.833 | 0.909 | 3 | 3 |
| court valid both ends | 24 | 0.583 | 0.737 | 8 | 6 |
| court invalid | 12 | 1.000 | 1.000 | 2 | 4 |
| prediction distance very close | 2 | 0.000 | 0.000 | 0 | 2 |
| prediction distance close | 5 | 0.600 | 0.750 | 1 | 3 |
| prediction distance medium | 10 | 0.600 | 0.750 | 4 | 4 |
| prediction distance far | 19 | 0.895 | 0.944 | 5 | 1 |

Per video: video1 accuracy **1.000** (n=11), video4 **0.778** (n=9), video2 **0.500**
(n=16).

**Read these with the base rate in mind.** SAME_PLAYER F1 is `None` in most strata
because no stratum contains a true positive to compute it from. The strata where accuracy
looks perfect — `court invalid`, `gap 6–15`, video1 — are the strata containing **only
DIFFERENT_PLAYER episodes**, where "predict DIFFERENT" is trivially right. Accuracy is
high exactly where the task is easy, and collapses to 0.579 in the `gap 31+` bucket where
11 of the 13 real continuations live.

The requested "far-court similar-scale" stratum matched **0 of 56** episodes under its
definition (new box height < 110 px **and** small scale change), so it cannot be reported.

---

## 12. Error analysis

10 errors among the 36 scored episodes.

| cause | n | direction |
|---|---|---|
| **LONG_GAP** | **6** | missed continuation |
| PREDICTION_DISTANCE_FAILURE | 2 | missed continuation |
| PLAYER_CROSSING | 1 | false merge |
| SIMILAR_SCALE_PLAYERS | 1 | missed continuation |

**9 of 10 are missed continuations; only 1 is a false merge.** The classifier is not
confusing people — it is failing to connect them.

**Resolvable by geometry: 8. Needing appearance: 2.**

### The mechanism, measured

Every one of the 13 true continuations scores near zero on the temporal component:

| | value |
|---|---|
| median gap of a **true** continuation | **44 frames** |
| true continuations with gap > `max_lost_frames` (30) | **11 of 13** |
| max `temporal_score` across all 13 | **0.202** |
| median `temporal_score` across all 13 | **0.057** |

The temporal score is `exp(−(gap−1)/τ)` with `τ = max_lost_frames / 2 = 15`. At the
observed median gap of 44 frames that is `exp(−43/15) = 0.0569` — exactly the measured
median.

**This is structural, not a tuning miss.** A fragmentation episode can only *exist* when
the gap exceeded what the tracker could bridge — if the gap were shorter, the tracker
would have re-associated the track and no new ID would have been born at all. Tying the
temporal prior to the tracker's own bridging window therefore guarantees it is near zero
for **every episode the analysis exists to detect**. The component that should carry the
most weight is dead on arrival.

A second, independent defect: **5 of the 13 true continuations were classified
`PLAYER_REENTERED_FRAME`** and 4 more `DETECTION_LOSS`. Those describe *why the track
ended*; they are not answers to *whether it is the same person*. A player who walks out
of frame at the left edge and walks back in **is** the same player, but the taxonomy
treats re-entry as mutually exclusive with fragmentation, so the correct answer is
structurally unreachable.

---

## 13. Threshold calibration results

`distributions/fragmentation_score_distribution.json`. Nothing was changed — this
measures whether the shipped thresholds *could* work.

| quantity | value |
|---|---|
| SAME_PLAYER score range | 0.091 – 0.555 |
| DIFFERENT_PLAYER score range | up to **0.796** |
| separating gap | **−0.705** (the classes overlap heavily) |
| AUC (Mann-Whitney) | **0.725** |
| shipped `fragmentation_min_score` | 0.65 |
| best in-sample threshold | **0.276** (F1 0.615) |
| **leave-one-out accuracy** | **0.630** (95% CI 0.486 – 0.755) |

**The shipped threshold of 0.65 is above the maximum score any true continuation
achieved (0.555).** It cannot fire. That is the arithmetic behind the zero in the
confusion matrix.

Moving the cut is not a fix either. AUC 0.725 says the score ranks better than chance but
the classes overlap: the best achievable in-sample F1 is 0.615, and under leave-one-out —
with midpoint candidate cuts, so a threshold can never land on the held-out point — it
generalises to only **0.630 accuracy**, *worse* than the 0.722 the shipped configuration
already achieves by answering DIFFERENT almost every time.

**Conclusion: this score cannot be rescued by re-thresholding.** The temporal component
must be redefined before any threshold search is meaningful. The previous calibration
(0.65 chosen from the widest gap among 14 *unlabelled* pairs) picked a real gap in the
score distribution that turned out not to be the class boundary — which is exactly the
failure mode unlabelled calibration is prone to.

---

## 14. ReID decision — from measured evidence only

### **MAY BE NEEDED**

Not "justified for testing", and not "not needed".

**Measured:** 36 scored episodes, accuracy 0.722, SAME_PLAYER F1 0.0, 10 errors, of which
**8 are resolvable by geometry and 2 are appearance-limited**.

The decision gate turns on whether the majority of validated errors are cases that
position, motion, scale, court geometry and temporal continuity **cannot** separate. They
are not. The dominant failure is `LONG_GAP` (6 of 10) — a temporal prior misdefined
against the tracker's own recovery window — and it is fixable with arithmetic, not with
an appearance model. Two errors (`PLAYER_CROSSING`, `SIMILAR_SCALE_PLAYERS`) are genuinely
appearance-limited, but 2 of 10 is not a majority and does not justify the weight.

Adding ReID now would also be untestable: with SAME_PLAYER recall pinned at 0.0 by a
threshold that cannot fire, there is no measurable headroom for an appearance feature to
demonstrate. **Fix the temporal model first, re-measure against this frozen dataset, and
the ReID question will answer itself** — the dataset is now in place to answer it, which
it was not before.

Note also the honest ceiling on any such claim: 13 true continuations is a small
positive class, and the 95% CI on accuracy alone spans 0.560–0.842.

---

## 15. Tests

`tests/test_continuity_ground_truth.py` — **16 tests, no GPU, no video, no weights.**

Required behaviours, all covered: TENTATIVE excluded (both directions) · confirmed
included · hard cuts excluded · same-shot validation · blind packet carries no classifier
result (and the guard fires when one is injected) · UNCERTAIN excluded from
precision/recall · SAME_PLAYER evaluation · DIFFERENT_PLAYER evaluation · duplicates
prevented (mining, duplicated lifecycle rows, and sampling) · frame ranges valid.

Plus: `confirmed_track_ids` reads the event log, overlapping tracks are not episodes,
classifier AMBIGUOUS is excluded and reported, pass disagreement resolves to UNCERTAIN,
LOO is not in-sample, Wilson intervals widen at small n.

| suite | result |
|---|---|
| test_tracking | 7 passed |
| test_occlusion | 4 passed |
| test_court_mapping | 11 passed |
| test_id_switch_regression | 16 passed |
| test_identity_continuity | 17 passed |
| **test_continuity_ground_truth** | **16 passed** |
| **total** | **71 passed, 0 failed** |

One test caught a real defect in my own sweep: drawing candidate thresholds from observed
scores let a cut land exactly on the held-out point (`0.24 >= 0.24`), manufacturing an LOO
error. Fixed with midpoint cuts.

---

## 16. Outputs

```
outputs/identity_ground_truth/
  candidates/all_candidate_pairs.json      64 episodes, 11 segments, exclusion audit
  candidates/sampled_candidates.json       56 sampled, stratum histogram
  candidates/segments/                     per-segment episodes + slim frame index
  candidates/analysis/                     QUARANTINED classifier output
  review_packets/episode_001..056/         packet.json, sheet.jpg, crops.jpg, context.jpg
  labels/episodes_frozen.json              canonical episode list
  labels/pass1.json, pass2.json            the two review passes
  labels/ground_truth_identity_continuity.json   FROZEN
  evaluation/classifier_vs_ground_truth.json, confusion_matrix.json,
             per_stratum_metrics.json, error_analysis.json, reid_decision.json
  distributions/temporal_gap_distribution.json, prediction_distance_distribution.json,
                fragmentation_score_distribution.json
```

168 review images across 56 episode directories.

---

```
GROUND TRUTH
------------
Total candidate episodes:      64 mined, 56 sampled and labelled
Confirmed SAME_PLAYER:         13
Confirmed DIFFERENT_PLAYER:    33
UNCERTAIN:                     10
TENTATIVE tracks excluded:     116 created-but-never-confirmed tracks;
                               0 unconfirmed tracks reached the dataset
                               (lifecycle records vs tracker event log agree exactly)

CLASSIFIER VALIDATION
---------------------
SAME_PLAYER precision:         0.0    (tp 0, fp 1)
SAME_PLAYER recall:            0.0    (fn 9)
SAME_PLAYER F1:                0.0

DIFFERENT_PLAYER precision:    0.743
DIFFERENT_PLAYER recall:       0.963
DIFFERENT_PLAYER F1:           0.839

Accuracy 0.722 (95% CI 0.560-0.842) over 36 scored episodes.

AMBIGUITY
---------
Classifier ambiguous:          11 of 56 predictions (19.6%); 10 excluded from
                               precision/recall, the 11th falling on a row already
                               excluded as ground-truth UNCERTAIN
Ground-truth uncertain:        10 of 56  (17.9%)

ERROR ANALYSIS
--------------
Top error causes:              LONG_GAP 6, PREDICTION_DISTANCE_FAILURE 2,
                               PLAYER_CROSSING 1, SIMILAR_SCALE_PLAYERS 1
                               9 of 10 are MISSED continuations, 1 is a false merge.
                               8 resolvable by geometry, 2 appearance-limited.

REID DECISION
-------------
MAY BE NEEDED

Reason:
Only 2 of 10 validated errors are appearance-limited. The dominant failure is
LONG_GAP (6 of 10): the temporal score is exp(-(gap-1)/15) while the median true
continuation has a gap of 44 frames, giving 0.057, and 11 of 13 true continuations
have gaps beyond the tracker's 30-frame recovery window. A fragmentation episode
can only exist when the gap exceeded what the tracker could bridge, so a temporal
prior tied to that window is near zero for every episode the analysis must detect.
That is arithmetic, not appearance. ReID is also untestable at present: SAME_PLAYER
recall is pinned at 0.0 by a threshold (0.65) set above the highest score any true
continuation reached (0.555), leaving no headroom for an appearance feature to show.

PRODUCTION STATUS
-----------------
NEEDS IMPROVEMENT

EVIDENCE
--------
Against 56 manually verified episodes from 46,050 frames across 5 videos (3 unseen),
the classifier detected 0 of 13 real continuations and made 1 false merge. Its
DIFFERENT_PLAYER F1 of 0.839 is achieved almost entirely by answering DIFFERENT: it
predicted DIFFERENT for 44 of 56 episodes. The shipped fragmentation threshold of
0.65 exceeds the maximum score any true continuation attained (0.555), so it cannot
fire. Re-thresholding does not fix it: the classes overlap (AUC 0.725) and the best
leave-one-out accuracy from a re-fitted cut is 0.630, worse than the 0.722 the
shipped configuration already achieves. Separately, 5 of the 13 true continuations
were routed to PLAYER_REENTERED_FRAME and 4 to DETECTION_LOSS - classes that
describe why a track ended, not whether it is the same person, making the correct
answer structurally unreachable for them.

NEXT STEP
---------
Redefine the temporal continuity component and the event taxonomy against this
frozen dataset: decouple the temporal decay constant from tracker.max_lost_frames
and fit it to the measured 25-59 frame gap distribution of true continuations, and
make PLAYER_REENTERED_FRAME and DETECTION_LOSS orthogonal to the same-player
verdict rather than mutually exclusive with it. Re-measure on the same 56 episodes
before touching any other component.
```
