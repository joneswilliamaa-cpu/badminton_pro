# Shuttle Validity / Confounder Gate — Implementation Report

## 1. Production decision

### **DO_NOT_SHIP_ENABLED.**

The component is implemented, integrated, tested and shipped **DISABLED**, with all three
calibrated thresholds **null** in the production configuration and `action: observe`.

It costs **0.028 ms/frame**, **0 MB of VRAM**, and a disabled run is **field-for-field
identical** to the pre-change pipeline over a 300-frame regression fixture.

The reason it is not promoted is not an implementation shortcoming. It is this:

| what was asked | what was measured |
|---|---|
| does evidence separate REAL_SHUTTLE from RACKET_CONFOUNDER? | **Partly, on one incident.** Relative motion reaches AUC 0.814 (n 14 vs 5) but with **0.964 range overlap**, and it is *available* for only 5 of 8 confounders and *correct* for 4 of 8. |
| does acting on it improve the downstream association problem? | **Not demonstrably.** It prevents 3 of the 5 known false associations and **destroys 2 correct ones** — on the same clip it was tuned on. |
| does it hold on frozen, leakage-controlled data? | **Unknown, and unknowable from this corpus.** The frozen test contains **zero** RACKET_CONFOUNDER labels. On it the gate emitted **zero rejections** and pushed **2 of 12 real shuttles** into AMBIGUOUS. |

Predeclared acceptance criteria: **1 of 8 passed, 3 failed, 4 evaluated elsewhere.**

**The shuttle–racket confounder problem is NOT solved.** What has been produced is a
correct, cheap, fail-closed mechanism, a measured description of why the obvious signals do
not work, and two signals affirmatively disproved rather than left as open options.

---

## 2. Dataset validity

Full detail: `SHUTTLE_CONFOUNDER_DATASET_SPEC.md`, generated from
`outputs/shuttle_validity/evaluation/step2_dataset.json`.

| quantity | value |
|---|---|
| population episodes (every shuttle detection in the corpus) | **2,384** |
| sampled episodes (blind review packets built) | 120 |
| **labelled episodes** | **35** |
| unlabelled sampled episodes | 85 |
| REAL_SHUTTLE / RACKET_CONFOUNDER / OTHER_CONFOUNDER / UNCERTAIN | 23 / **8** / 3 / 1 |

Label counts by split — **this table decides the report**:

| split | clips | REAL | RACKET_CONF | OTHER_CONF | UNCERTAIN |
|---|---|---|---|---|---|
| development | `video2_edwin` | 11 | **8** | 0 | 1 |
| validation | `video1_kff`, `video4_allindia` | **0** | **0** | **0** | **0** |
| frozen test | `video5_lindan`, `video3_usopen` | 12 | **0** | 3 | 0 |
| held-out small | `video21_amateur`, `night_portrait` | 0 | 0 | 0 | 0 |

Three consequences, all load-bearing:

1. **The validation split carries 40 sampled but ZERO labelled episodes.** Threshold
   selection had to happen on **development alone**. The brief asks for
   development/validation selection; this is weaker than that, and it is reported as a
   weakness rather than resolved by relabelling development as validation.
2. **The frozen test contains zero RACKET_CONFOUNDER labels**, so the benefit cannot be
   bounded on held-out data. Known *before* the lock was written, and recorded in it.
3. **Only one frozen-test clip carries labels at all** (`video5_lindan`; `video3_usopen`
   contributed none), so no clip-level bootstrap interval is computable.

**Sufficiency verdict: `NOT_MEASURED`** for any promotion claim about confounder rejection.
No statistical confidence is manufactured for the class.

### Why 85 episodes were left unlabelled

By the time the corpus was reached, the per-signal AUCs in
`outputs/shuttle_validity/evaluation/signal_discrimination.json` had already been read.
Anyone labelling after that is a **contaminated reviewer**, and adding labels having seen
model output is precisely the contamination the blind protocol exists to prevent. Labelling
them would have produced a larger corpus and a worse experiment.

---

## 3. Leakage audit

**Episode identity is a tuple of rounded published box coordinates** — shuttle box plus
every racket box on the frame. Filenames and frame indices are deliberately not trusted as
the grouping key: filename-derived grouping and a clip-parser bug have each produced a
false no-leakage result in this repository before, and the pose work separately found 24
cross-split pixel-duplicate pairs that were invisible to **both** SHA-256 and clip grouping.

| check | result |
|---|---|
| byte-identical duplicates (source file size + existence) | no two clips share a source file |
| filename variation | clip ids come from the capture manifest, not parsed from filenames — no parser to fail |
| pixel-near duplicates | minimum frame separation of 10 enforced within a clip |
| overlapping source footage | one contiguous window per distinct source file |
| exact duplicate groups in the population | 134 |
| **cross-split duplicate groups** | **0** |

Split unit is the **source video**, declared before any label existed. Adjacent frames of
one rally are near-duplicates; a frame-level split would measure memorisation of a rally.

---

## 4. Failure mechanism

**MEASURED**, and the audit closes it as a mechanism rather than a hypothesis:

```
real racket
     v
racket detector detects the racket correctly
     v
shuttle detector fires on the racket head        (detector precision 0.728)
     v
shuttle box sits INSIDE the racket box           containment 1.0 on 8/8 confounders
     v
geometric distance is exactly zero               0.0 px on 8/8 confounders
     v
association evidence term saturates at 1.0       5 false associations, all scoring 1.0
```

Population frequency of the *geometry*: **169 of 2,384 (7.1%)** shuttle detections have
their centre inside a racket box; **135 (5.66%)** are almost wholly inside one.

**Why no threshold can fix this, now with the counter-example named.** `sv_046` is a REAL
shuttle at containment 1.0 and distance 0.0 px — geometrically identical to all eight
confounders. Six further real shuttles (`sv_064`, `sv_101`, `sv_107`, `sv_109`, `sv_112`,
`sv_115`) sit at containment ≥ 0.96. The brief's instruction not to attempt a
threshold-only fix is correct and is now demonstrated, not assumed.

---

## 5. Signals tested

| signal | mechanism | outcome |
|---|---|---|
| detector confidence | the detector's own score | **rejected** — non-discriminative |
| geometry / racket overlap (containment, IoU, distance) | scopes the question | **retained as scope only** — provably cannot decide |
| Δ shuttle position (global displacement) | previously refuted quantity, re-measured for contrast | **rejected** |
| Δ racket position | — | **REJECTED AS SPURIOUS** despite AUC 1.0 |
| **Δ(shuttle − racket), relative motion** | the shuttle against the *same* racket | **retained, and insufficient** |
| crop appearance (8 statistics on real pixels) | shuttle vs racket-head appearance | **rejected** — does not transfer |
| a trained appearance classifier | — | **not built**, on the brief's own condition |

---

## 6. Signal discrimination results

### 6a. Relative motion — STEP 4

`outputs/shuttle_validity/evaluation/step4_relative_motion.json`. REAL_SHUTTLE vs
RACKET_CONFOUNDER, direction as stated:

| signal | AUC | n (pos vs neg) | range overlap |
|---|---:|---|---:|
| `shuttle_motion_px` (global Δshuttle) | 0.786 | 14 vs 5 | 0.481 |
| `racket_motion_px` (Δracket) | **1.000** | 14 vs 5 | **0.000** |
| `shuttle_racket_relative_motion_px` (**Δ(shuttle−racket)**) | **0.814** | 14 vs 5 | 0.484 |
| `relative_motion_normalised` | 0.814 | 14 vs 5 | 0.889 |
| `attached_to_racket_score` | 0.814 | 5 vs 14 | **0.964** |

**This is explicitly a different quantity from the previously rejected filter.** That
experiment measured the shuttle against *its own past* and found TRUE and FALSE positive
displacement distributions indistinguishable (p50 10.81 vs 10.87 px/frame). This measures
the shuttle against *a racket*. The distinction is real and it was worth testing — and the
answer is still not good enough:

- **Range overlap on the policy's actual score is 0.964.** The classes almost entirely
  overlap; the AUC comes from the middle of the distributions, not from a separable boundary.
- **No confidence interval is reportable.** All 8 confounders come from one clip, so a
  clip-level bootstrap has nothing to resample. Stated rather than substituted with an
  episode-level interval that would describe how many near-duplicates were drawn.
- **The AUC is partly circular.** The reviewer saw the preceding frames, so motion was
  available as a human cue, and motion is the feature under test. A high value here is not
  an unbiased estimate. (A low one would have been trustworthy — which is why the *low*
  results in this report carry more weight than the high one.)

**Availability is the harder limit:**

| label | n | relative motion available |
|---|---:|---:|
| REAL_SHUTTLE | 23 | 14 |
| RACKET_CONFOUNDER | 8 | **5** |
| OTHER_CONFOUNDER | 3 | 1 |

Racket detections are not tracked, so frame-to-frame correspondence is by IoU and refuses to
guess when a racket moves further than its own width. **3 of 8 confounders therefore have no
resolving evidence at all** — the ceiling on rejection is 5/8 before any threshold is chosen.

### 6b. The counter-examples that decide it

| episode | truth | attachment score | what it means |
|---|---|---:|---|
| `sv_054` | RACKET_CONFOUNDER | **0.0145** | a racket that looks perfectly independent — 186 px of relative motion |
| `sv_115` | REAL_SHUTTLE | **0.9674** | a real shuttle that looks perfectly attached (at the server's hand) |
| `sv_112` | REAL_SHUTTLE | 0.0088 | correct, but by a 381 px relative motion that is really a detector jump |

`sv_054` and `sv_115` fail in **opposite directions inside the data the threshold was
selected on**. That is the finding, and no amount of threshold tuning addresses it: a shuttle
held in a hand *is* attached to the racket, and a racket-head false positive during a swing
*is* moving relative to its own box.

### 6c. `racket_motion_px` — a perfect separator, rejected

AUC **1.000**, range overlap **0.000**. It is rejected, and this is the most important
judgement in the report:

- It measures **the racket's** motion, not anything about the shuttle. The rule it implies is
  *"reject a shuttle detection whenever the racket beside it is stationary."*
- All 8 confounders are one incident of a racket **held still beside a player's head**. The
  separation is a property of that incident, not of the class.
- The separating boundary is **1.585 px** at a 640 px working resolution — sub-pixel, below
  the detector's own box jitter. The nearest real shuttle sits **0.21 px** away.
- **Population cost if adopted: 507 of 1,444 (35.1%)** motion-bearing shuttle detections
  would be rejected. Nothing in this corpus says any of them are false positives.

A feature with AUC 1.0 was found and discarded on mechanism and population cost. Had it been
adopted on its score, this report would have claimed a solved problem and shipped a filter
that deletes a third of all shuttle detections near stationary rackets.

### 6d. Appearance — STEP 5

`outputs/shuttle_validity/evaluation/step5_appearance.json`. Eight interpretable statistics
computed on **34 real crops** decoded from the source videos (shuttle box expanded by 60% of
its diagonal). Measurement first, no model:

| statistic | best-direction AUC | range overlap |
|---|---:|---:|
| `value_std` | 0.788 | 0.147 |
| `gradient_mag_p90` | 0.783 | 0.331 |
| `pale_pixel_fraction` | 0.696 | 0.412 |
| `mean_value` | 0.685 | — |
| `centre_minus_annulus_value` | 0.630 | 0.504 |
| `mean_saturation` | 0.576 | 0.420 |
| `edge_orientation_coherence` | **0.505** | 0.341 |

`edge_orientation_coherence` and `centre_minus_annulus_value` were the two designed
specifically for this problem — a racket head is a bright *rim* with a strong dominant edge
direction and a hole in the middle; a shuttle is a pale radially symmetric blob. They are the
**weakest** statistics measured. At a median 7.6 px object there is very little structure to
read.

**Verdict: `APPEARANCE_NOT_DISCRIMINATIVE`. No classifier was trained**, per the brief's
condition that one must not be introduced unless baseline evidence shows appearance carries
discriminative information.

#### The transform transfer audit — why appearance is disqualified rather than merely weak

Selected on development only, the best statistic is **`mean_value` — mean crop brightness —
with development AUC 0.239**, i.e. pointing the *opposite* way to the stated hypothesis
(*darker* crops are called racket-like). Its development-fitted range is [0.275, 0.691]. A
**label-free** audit of where off-clip crops fall relative to that range:

| split | crops sampled | outside the development-fitted range |
|---|---:|---:|
| validation | 60 | 21.7% |
| frozen test | 60 | 20.0% |
| held-out small | 44 | **36.4%** |

**Verdict: `TRANSFORM_DOES_NOT_TRANSFER`.** The statistic measures the venue's lighting, not
the object. Normalising it would saturate and the threshold would decide by clip.

This audit used **no labels from any split** and was run **before** the frozen test was
opened, which is what made it usable as an admissibility criterion rather than a
post-hoc excuse.

---

## 7. Ablation results

`outputs/shuttle_validity/evaluation/step6_ablation.json`. Every arm runs the **production**
decision function `ShuttleValidityPolicy.decide_verbose` with terms switched off — nothing
reimplements the rule. Each arm's own thresholds are swept on **development only** under a
hard constraint of **zero falsely rejected REAL_SHUTTLE**.

| arm | evidence | confounders rejected | real shuttles kept | false rejections | ambiguous rate | admissible |
|---|---|---:|---:|---:|---:|---|
| A | confidence only | **refused** — no configuration rejects a confounder without losing a real shuttle | | | | no |
| B | geometry only | **0 / 8** | 9 / 11 | 0 | 0.50 | yes |
| C | relative motion only | 4 / 8 | 7 / 11 | 0 | 0.35 | yes |
| D | appearance only | 6 / 8 | 11 / 11 | 0 | 0.00 | **no** |
| **E** | **geometry + relative motion** | **4 / 8** | **10 / 11** | **0** | **0.20** | **yes → SELECTED** |
| F | geometry + appearance | **6 / 8** | 11 / 11 | 0 | 0.00 | **no** |
| G | relative motion + appearance | 6 / 8 | 11 / 11 | 0 | 0.00 | **no** |
| H | all evidence | **refused** — same reason as A | | | | no |

**Arm A confirms the confidence measurement behaves as predicted.** AUC 0.655 with 85% range
overlap, and corpus-wide dynamic range of only 0.551–0.689: there is no floor that removes a
confounder without removing real shuttles.

**Arm B is the structural result.** Geometry alone rejects **0 of 8** — by construction, not
by bad luck. Real shuttles and confounders have identical containment, so geometry can only
ever *scope* the question.

### The best-scoring arms are excluded, deliberately

Arms D, F and G reach **6/8 confounders rejected with 11/11 real shuttles kept** — the best
numbers in the ablation — and are excluded because they use appearance, which failed the
transfer audit. The admissibility rule was applied **before** performance was consulted,
which is the only ordering that stops an artefact from being promoted. Ranking by score and
sanity-checking afterwards is how a lighting statistic becomes a shipped feature.

### Proof that no arm was starved

Both requirements the brief names are enforced in code:

- `decide_verbose` returns which terms were **enabled** and which actually **consumed a
  value**, so *off*, *on-but-starved* and *on-and-used* are three distinguishable states.
- An arm is **refused, not scored**, if the term it is named after was never populated.
- Pinned by `test_terms_reached_distinguishes_off_starved_and_used`,
  `test_each_enabled_term_can_change_the_verdict` and
  `test_gate_stats_expose_starved_terms`.

**Two real bugs were caught by this instrumentation and are disclosed here:**

1. **Term ordering starved two arms.** Appearance was evaluated *before* relative motion and
   could reject outright, so arms G and H never consumed motion at all and reported as
   STARVED. Motion is the primary hypothesis, so it now runs first and appearance is a
   fallback for the no-motion branch. Regression-pinned by
   `test_appearance_does_not_short_circuit_relative_motion`.
2. **The appearance feature choice leaked the frozen test.** The first implementation picked
   the best appearance statistic by AUC over *all* crops — development *and* frozen test —
   and normalised over all of them. Arm F then reported **8/8 confounders rejected and 11/11
   real shuttles kept**: a perfect score that was contamination, not a result. Statistic
   choice, orientation and normalisation range are now fitted on **development crops only**,
   with frozen crops passed through that fitted transform and clipped, as deployment would
   have to. Arm F's honest number is 6/8.

Neither bug is cosmetic. The first would have reported a component as untestable; the second
would have promoted a lighting artefact on a fabricated perfect score.

---

## 8. Validation selection

`SHUTTLE_VALIDITY_DECISION_LOCK.json`, written **before** the frozen test was read.

| parameter | value | derivation |
|---|---:|---|
| arm | `E_geometry_plus_motion` | admissibility first, then development performance |
| `overlap_threshold` | **0.999** | swept; the smallest action surface among ties |
| `attached_threshold` | **0.9697** | midpoint between adjacent observed development scores |
| `ambiguity_margin` | **0.01** | swept |
| `use_confidence` / `use_appearance` | false / false | measured non-discriminative |
| `no_evidence_status` | `AMBIGUOUS` | never `VALID_SHUTTLE` — a ConfigError forbids it |

**Selection split: development (`video2_edwin`) ONLY.** The frozen test was never read for
selection; `select` does not open it and `frozen` refuses to run until the lock exists and is
complete.

**Hard constraint: zero falsely rejected REAL_SHUTTLE.** The same constraint both association
layers were calibrated under, for the same reason: this gate can only *remove* detections,
the detector already emits at most one shuttle per frame at recall 0.6087, and a real shuttle
deleted here is unrecoverable downstream. Without the constraint the sweep preferred 5
confounder rejections at the cost of 1 real shuttle over 4 rejections at no cost — exactly the
trade the brief forbids. The unconstrained optimum is recorded alongside so the constraint's
cost is visible.

Development result: **4/8 confounders rejected, 0 real shuttles falsely rejected, rejection
precision 1.0**, 1 real shuttle and 3 confounders left AMBIGUOUS. 4/8 is the **ceiling** under
the constraint: 3 confounders have no motion evidence and `sv_054` scores 0.0145.

**A weakness stated plainly.** Only *one* development real shuttle (`sv_061`, 0.5876) is in
scope with motion evidence, so the conservative tie-break — take the highest threshold among
equals — is doing most of the work in placing the boundary. The lock says so.

### Predeclared acceptance criteria

| # | criterion | why |
|---|---|---|
| 1 | frozen REAL_SHUTTLE recall ≥ 0.95 | the gate only removes; loss here is unrecoverable |
| 2 | zero falsely rejected REAL_SHUTTLE on frozen | a non-zero count is not estimable as a rate at this n |
| 3 | frozen RACKET_CONFOUNDER rejection ≥ 0.50 with a clip-level interval | the benefit must be shown off the selection data |
| 4 | ≥ 2 frozen clips contribute RACKET_CONFOUNDER labels | one clip cannot separate method from incident |
| 5 | association false associations strictly decrease **and** correct associations do not decrease | a gate that trades recall for its own metric must not ship |
| 6 | PLAYER_RACKET_ASSOCIATION unchanged | it consumes no shuttle; any change means the gate reached where it must not |
| 7 | AMBIGUOUS rate reported, never silently consumed as VALID | |
| 8 | disabled pipeline output field-for-field identical | |

---

## 9. Frozen-test results

**ONE pass.** `outputs/shuttle_validity/evaluation/step9_frozen_test.json`. No second pass
was needed and none was run.

| quantity | value |
|---|---|
| episodes | **15** |
| **clips carrying labels** | **1** (`video5_lindan`; `video3_usopen` contributed 0) |
| labels | REAL_SHUTTLE 12, OTHER_CONFOUNDER 3, **RACKET_CONFOUNDER 0** |
| **REAL_SHUTTLE recall** | **0.8333** (10/12) — Wilson 95% **[0.552, 0.953]** |
| clip-bootstrap interval | **not computable** — one clip |
| falsely rejected REAL_SHUTTLE | **0** |
| real shuttles left AMBIGUOUS | **2** (`sv_101`, `sv_115`) |
| **rejections emitted** | **0** |
| **confounder rejection rate** | **NOT_MEASURED** — zero labelled confounders |
| kept precision | 0.7692 (10 real of 13 kept) |
| AMBIGUOUS rate | 0.1333 |
| OTHER_CONFOUNDER outcomes | 3 accepted as VALID_SHUTTLE, 0 rejected |
| starved terms | none — geometry reached 13/15, relative motion 4/15 |

### Acceptance criteria evaluated

| # | result | observed |
|---|---|---|
| 1 | **FAIL** | recall 0.8333 vs bar 0.95 |
| 2 | PASS | 0 falsely rejected |
| 3 | **FAIL** | not measurable — 0 confounder labels |
| 4 | **FAIL** | 0 clips contribute confounder labels |
| 5 | **FAIL** (§13) | 2 correct associations destroyed |
| 6 | PASS (§17) | structurally unreachable, pinned by test |
| 7 | PASS | reported; AMBIGUOUS never collapsed |
| 8 | PASS (§17) | 300/300 frames identical |

**1 of 8 passed → `DO_NOT_PROMOTE`.**

### The single number that matters most

On held-out data the gate **removed nothing** and **cost 2 of 12 real shuttles** (16.7%),
because under `action: gate` an AMBIGUOUS verdict is withheld. On the frozen test the
candidate is **strictly worse than doing nothing**.

### 9a. False acceptance analysis

**0 false acceptances of RACKET_CONFOUNDER — because there are none to accept.** This is an
absence of data, not a clean result, and criterion 3 fails on it.

The 3 `OTHER_CONFOUNDER` episodes were all accepted as `VALID_SHUTTLE` with reason
`NO_MEANINGFUL_RACKET_OVERLAP` or `NO_RACKET_IN_FRAME_SO_NO_CONFOUNDER_EVIDENCE`. They are
instructive: `sv_111`, `sv_113` and `sv_114` are the **same static white scene mark at an
identical image position** ([535, 20, 543, 29]) across 143 frames of `video5_lindan`. The gate
has no evidence about non-racket confounders by construction, and its `VALID_SHUTTLE` reason
codes say exactly that rather than implying a positive verdict. `sv_111` even scores 0.9666 on
attachment — a fixed scene element trivially "moves with" everything.

### 9b. False rejection analysis

Zero hard false rejections; **two AMBIGUOUS**, both real shuttles, both withheld under
`action: gate`:

| episode | frame | attachment | outcome | inspected |
|---|---:|---:|---|---|
| `sv_101` | 1 | — (no motion evidence) | AMBIGUOUS, `OVERLAPS_A_RACKET_AND_EVIDENCE_DOES_NOT_RESOLVE_IT` | `outputs/shuttle_validity/contact_sheets/sv_101.jpg` |
| `sv_115` | 645 | **0.9674** | AMBIGUOUS, same reason | `outputs/shuttle_validity/contact_sheets/sv_115.jpg` |

**`sv_115` is the near-miss that should worry a reader most.** Its attachment score of 0.9674
sits **0.0023** below the rejection boundary (`0.9697 − 0.01 = 0.9597` lower band; rejection
at `≥ 0.9797`). Shift the threshold by a quarter of a percent and a real shuttle is destroyed
outright. The locked operating point is that close to the class it must not touch.

**A disclosed observation from visual inspection, with no label changed.** Reviewing the
generated contact sheets, `sv_115` appears to be a shuttle **held in the server's hand** — the
reviewer's own note says "at the server's hand, absent at t-4". A held shuttle genuinely *is*
attached to the player and racket, so the attachment score is physically right and the
label is also right; the two are simply not in conflict the way the policy assumes.
`sv_101`'s box sits over white signage lettering on the barrier, which raises a question
about that label. **No label in `outputs/shuttle_validity/labels/pass1.json` was edited by
this task.** I read model output before viewing
these crops, so I am a contaminated reviewer and my reading is recorded as an observation and
a limitation, not as ground truth.

### 9c. Deliverables

- **Contact sheets** (labelled, deterministic, 8× nearest-neighbour): 15 in
  `outputs/shuttle_validity/contact_sheets/`.
- **Blind review packets**: 15 in `outputs/shuttle_validity/blind_review_packets/`, each
  carrying the crop, the question and the four allowed labels, with
  `model_score_shown: false`, `threshold_shown: false`, `predicted_class_shown: false`,
  `racket_boxes_shown: false`.

---

## 10. Per-clip results

The frozen test has one labelled clip, so "per clip" is the whole split. Gate behaviour
across **all seven clips** of the 2,384-episode population, which is where per-clip variation
is actually visible:

| clip | split | VALID | AMBIGUOUS | REJECTED |
|---|---|---:|---:|---:|
| `video2_edwin` | development | 532 | 14 | **50** |
| `video5_lindan` | frozen test | 632 | 13 | 7 |
| `video4_allindia` | validation | 626 | 8 | 4 |
| `video3_usopen` | frozen test | 146 | 1 | 0 |
| `video1_kff` | validation | 202 | 2 | 0 |
| `video21_amateur` | held-out (not badminton) | 133 | 0 | 0 |
| `night_portrait` | held-out | 14 | 0 | 0 |

**50 of 61 rejections in the whole corpus come from the one clip the thresholds were selected
on.** On the two 1080p broadcast clips (`video1_kff`, `video3_usopen`) the gate fires **zero**
times. This is the concentration the frozen test could not measure, visible without labels.

Population totals: **61 rejected (2.56%)**, **38 ambiguous (1.59%)**, 2,285 untouched.
Action surface — detections that overlap a racket *and* carry motion evidence — is **112 of
2,384 (4.70%)**.

---

## 11. False acceptance analysis (end-to-end)

See §9a for the frozen test. The consequential analysis is on the **motivating incident**,
joined by `(clip, frame_index)` into the association corpus so the gate reads what production
would publish rather than a reconstruction:

| episode | frame | association GT | gate verdict | score | prevented? |
|---|---:|---|---|---:|---|
| `sa_034` | 18362 | NO_ASSOCIATION | REJECTED_RACKET_CONFOUNDER | 0.9843 | **yes** |
| `sa_035` | 18377 | NO_ASSOCIATION | REJECTED_RACKET_CONFOUNDER | 0.9916 | **yes** |
| `sa_036` | 18392 | NO_ASSOCIATION | REJECTED_RACKET_CONFOUNDER | 1.0000 | **yes** |
| `sa_037` | 18408 | NO_ASSOCIATION | VALID_SHUTTLE (`NO_MEANINGFUL_RACKET_OVERLAP`) | — | no |
| `sa_038` | 18430 | NO_ASSOCIATION | VALID_SHUTTLE (`MOVES_INDEPENDENTLY`) | 0.0145 | no |

**3 of 5 prevented.** `sa_038` is frame 18430 — the exact frame the association report
printed, racket box [904, 267, 919, 309] against shuttle [906, 268, 917.8, 286] — and the gate
calls it independent at 0.0145. **The mechanism fails on 2 of the 5 frames of the single
incident it was tuned on.**

These five are labelled `NO_ASSOCIATION` in pass 1; the association report's adjudication
records the correct class as `NOT_A_SHUTTLE` and that **no label was edited**. A filter on
`label == NOT_A_SHUTTLE` therefore misses the incident entirely — which an earlier version of
this harness did, reporting `0/4 caught` and understating the gate's only demonstrated
benefit. Both classes are negatives, so withholding is a prevented false association either
way.

The 4 episodes actually labelled `NOT_A_SHUTTLE` (`sa_023` on `video1_kff`, `sa_027`–`sa_029`
on the non-badminton clip) are **all accepted**, every one with
`NO_MEANINGFUL_RACKET_OVERLAP`. They are not racket confounders, and the gate correctly has
no evidence about them.

---

## 12. False rejection analysis (end-to-end)

Two correct associations destroyed — `sa_096` and `sa_108`, both via **AMBIGUOUS**, both true
positives. `sa_108` is the association episode at frame 645 of `video5_lindan`, i.e. the same
`sv_115` near-miss from §9b.

---

## 13. End-to-end impact

`outputs/shuttle_validity/evaluation/step13_population_and_downstream.json`. **BASELINE**
(detector → association) vs **CANDIDATE** (detector → gate → association) over all 111
labelled association episodes; 111 of 111 joined, 0 unjoined.

### PLAYER_RACKET_SHUTTLE_ASSOCIATION

| quantity | value |
|---|---:|
| detections withheld by the gate | 6 |
| **false associations prevented** (the motivating incident) | **3 of 5** |
| **correct associations destroyed** | **2** |
| AMBIGUOUS verdicts | 3, of which **2 are true positives** |

Net **3 prevented for 2 destroyed** — roughly 1.5 : 1 in the right direction, **on the clip
the operating point was selected on**, and 0 : 0 on the frozen test. For contrast, the
shuttle-threshold promotion that was accepted traded 489 false positives for 86 true
positives (5.7 : 1).

**This fails acceptance criterion 5**, which requires correct associations not to decrease.

### PLAYER_RACKET_ASSOCIATION

**Unchanged — structurally, not empirically.** That layer's `associate()` signature takes
players and rackets and **no shuttle**, so no verdict this gate produces can reach it. Pinned
by `test_racket_association_cannot_be_reached_by_this_layer`, which asserts on the signature
and the source text rather than on narration, and by
`test_gate_runs_before_both_association_layers`, which asserts call-site ordering.

Both association layers remain `enabled: false` with null thresholds. This work changed
neither.

---

## 14. Performance cost

`outputs/shuttle_validity/evaluation/step10_pipeline_ab.json`. Real pipeline, 1,200 frames of
`video2_edwin`, three arms:

| arm | frames | fps end-to-end | gate cost | peak VRAM |
|---|---:|---:|---:|---:|
| disabled | 1200 | 3.036 | — | 2116.4 MB |
| enabled, `observe` | 1200 | 3.045 | **0.0285 ms/frame** | 2115.0 MB |
| enabled, `gate` | 1200 | 3.030 | **0.0284 ms/frame** | 2115.0 MB |

Synthetic CPU soak, 54,000 frames: mean **0.0136 ms/frame**, p50 0.0186, p95 0.0208, p99
**0.0271 ms**, max 0.2303 ms — 0.735 seconds of gate time for 54,000 frames in total. Against
an end-to-end cost of roughly 329 ms/frame the layer is not measurable.

---

## 15. VRAM cost

**Zero.** 2115.0 MB enabled vs 2116.4 MB disabled — the 1.4 MB difference is allocator noise
and is in the *disabled* arm's disfavour. The component is CPU-only: no model, no tensor, no
GPU call.

---

## 16. Memory soak results

`outputs/shuttle_validity/evaluation/step10_soak_synthetic.json`. 54,000 frames at the locked
operating point:

| check | result |
|---|---|
| RSS drift | **+2.695 MB** over 54,000 frames → **BOUNDED** |
| history capacity / max held | 4 / **4** — never exceeded |
| non-finite records | **0** |
| duplicate frames | **0** |
| skipped frames | **0** |
| monotonic frame indices | yes |
| stale evidence after a shot cut | cleared — pinned by `test_shot_boundary_clears_the_racket_correspondence` |
| statuses exercised | VALID 21,602 · REJECTED 18,460 · AMBIGUOUS 3,137 · NOT_EVALUATED 10,801 |
| starved terms | none |

**A soak bug found and disclosed.** The first version cycled the synthetic scenario every
frame, so relative motion was always computed between mismatched geometries and
`REJECTED_RACKET_CONFOUNDER` fired **zero times in 54,000 frames**. That looked like a clean
run and was really a soak that never touched the branch with consequences — the one that
withholds a detection. The phase now holds for 7 frames and the rejection path is exercised
18,460 times.

The identity layer once claimed bounded memory from a 630-frame run and was wrong by 10.4 MB
over 54,000. That is why this is measured and not argued from the presence of a `deque`.

---

## 17. Regression results

### Disabled path — field-for-field identical

`scripts/freeze_association_baseline.py --verify` against the 300-frame fixture frozen
**before this component existed**, across four deliberately chosen situations (normal
broadcast multi-player/multi-racket with cuts; court-valid pose-rich doubles; a
non-badminton negative control; portrait night video with predicted and recovered tracks):

| check | result |
|---|---|
| frames compared | **300** |
| **frames changed** | **0** |
| frames added / removed | 0 / 0 |
| pinned config values moved | **none** |
| checkpoints moved | **none** |
| **verdict** | **IDENTICAL** |

Recorded in `outputs/shuttle_association/baseline/verify.json` (`identical: true`).

### Enabled-observe path — also identical

The 1,200-frame A/B shows `enabled_observe` differs from `disabled` in **nothing at all**: 0
differing non-shuttle fields, 0 shuttle differences, 0 withheld. `enabled_gate` withholds 56
shuttles (44 REJECTED + 12 AMBIGUOUS) and differs in **no other field** — court, players,
tracking, pose, identity, rackets, shot, timestamps and every diagnostic match exactly.

### Checkpoints

**MEASURED before and after; unchanged.** No detector was retrained, refitted or replaced.

| model | SHA-256 | bytes |
|---|---|---|
| person | `3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4` | 131,611,795 |
| racket | `94ce5838f36a5d5a5cef4e7332ff3f10eadec97671ca9616776b8a088bb52811` | 135,866,643 |
| shuttle | `f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2` | 134,093,907 |
| court | `13b1db3f245423f20001b1f2ab55e4ac26fc3a8e8979c91ddee19203e3718309` | — |

All match `outputs/shuttle_validity/checkpoints_before.json` exactly. Shuttle threshold
remains **0.55**, racket **0.45**, person floor **0.10**, `SCHEMA_VERSION` remains `"1.0"`.

### Tests

| | before | after |
|---|---:|---:|
| modules | 18 | 19 |
| tests passing | 499 | **568** |
| tests failing | 0 | **0** |

**No existing test was modified.** All 69 new tests are in the new file
`src/tests/test_shuttle_validity.py`.

### Configuration fail-closed matrix

Every one of these raises `ConfigError` at **config load**, before a model is touched:

| condition | raises |
|---|---|
| `enabled: true` with any of the three thresholds null | yes |
| NaN, `+inf`, `-inf` | yes |
| a bool used as a numeric threshold (`True` would otherwise pass as 1.0) | yes |
| out-of-range value | yes |
| unsupported `policy_version` | yes |
| unknown / typo'd key | yes |
| `no_evidence_status: VALID_SHUTTLE` | yes |
| `action: gate` while `mode: experimental` | yes |
| enabled with **no** resolving evidence term | yes |
| `use_appearance: true` with a null `appearance_threshold` | yes |

There is no fallback to an experimental threshold anywhere. Additionally, a **raise inside
the gate returns the detection untouched** — a component that cannot decide must not be able
to delete anything.

---

## 18. What remains UNKNOWN

1. **The population rate of racket-head false positives.** Nowhere measured. The 5.66%
   `inside_0.95+` band is a *geometry* population, not a confounder rate.
2. **Whether the gate rejects confounders on any clip it was not tuned on.** The frozen test
   contains none. 50 of 61 population rejections come from the selection clip; two 1080p
   broadcast clips produce zero.
3. **Whether the labels are reliable.** One reviewer, inter-annotator agreement NOT MEASURED,
   and the motion cue the reviewer used is the feature under test. My own inspection of
   `sv_101` raises a question about one frozen-test label; no label was changed.
4. **What the class looks like during a fast swing.** Six of eight confounders are a
   stationary racket beside a head. The mid-swing case is effectively unmeasured — and it is
   the case where relative motion is most likely to fail, as `sv_054` shows.
5. **Whether a real appearance model would work.** Only 8 cheap statistics on 34 crops at a
   median 7.6 px object were tested. A trained embedding was not attempted because the
   baseline evidence did not license it — that is a decision not to spend, not a measurement
   that no appearance model could work.
6. **AMBIGUOUS precision and recall.** Not estimable: 1 ground-truth UNCERTAIN episode in the
   entire corpus. Ambiguity handling is verified by unit test, not by held-out data.
7. **Whether `keep_best_only` interacts with this gate.** The pipeline emits at most one
   shuttle per frame, which already costs ~7 pp of recall. Whether gating the single
   surviving candidate is better or worse than gating a multi-candidate list is unmeasured.
8. **Non-racket confounders.** The static scene mark in `sv_111`/`sv_113`/`sv_114` is a real,
   repeatable false positive across 143 frames that this component cannot address at all.

---

## 19. Exact production recommendation

### Ship as-is: DISABLED, observe-only, thresholds null.

```yaml
shuttle_validity:
  enabled: false
  mode: experimental
  action: observe
  overlap_threshold: null          # NOT CALIBRATED
  attached_threshold: null         # NOT CALIBRATED
  ambiguity_margin: null           # NOT CALIBRATED
  use_relative_motion: true
  use_appearance: false
  no_evidence_status: AMBIGUOUS
  history_frames: 4
```

The selected values live **only** in `SHUTTLE_VALIDITY_DECISION_LOCK.json`, where a
production run cannot reach them; pinned by
`test_locked_thresholds_are_not_in_the_production_config`. Enabling requires two deliberate
edits (`enabled: true` **and** `mode: production` for `action: gate`) and supplying three
numbers that are currently null — any of which alone raises `ConfigError`.

### Do not do these

- **Do not enable it.** On held-out data it removes nothing and costs 16.7% of real shuttle
  throughput.
- **Do not adopt `racket_motion_px`** despite AUC 1.0. It would delete 35.1% of
  motion-bearing shuttle detections.
- **Do not adopt appearance** on arm F's 6/8. The statistic is venue brightness and its scale
  does not transfer.
- **Do not tune the thresholds further.** The limit is 3 of 8 confounders having no evidence
  and `sv_054` scoring 0.0145 — neither is a threshold problem.
- **Do not widen the association distance gate** to recover the 8 known association misses.
  It would admit more of exactly this confounder class, and this report does not provide a
  defence against it.

### The one thing that would change this answer

**Labelled RACKET_CONFOUNDER episodes from at least three more clips, labelled blind by a
reviewer who has not seen these results**, with priority on the mid-swing case. The
mechanism, the harness, the configuration validation, the schema, the ablation instrumentation
and the frozen-test protocol are all built and tested; the corpus is what is missing. Roughly
30–50 confounder labels spread across ≥ 4 clips would make criteria 3 and 4 answerable.

Cheaper and better-evidenced alternatives to pursue first: the `keep_best_only` recall
finding (~7 pp available, already measured), and racket/shuttle disambiguation **at the
detector** — a single detector that cannot emit a shuttle box on a racket head solves this
upstream of every consumer, rather than filtering afterwards.

### Dependencies

**Do NOT re-run PLAYER_RACKET_ASSOCIATION or PLAYER_RACKET_SHUTTLE_ASSOCIATION validation on
the strength of this work.** The gate is disabled, so neither layer's inputs change, and both
remain exactly as their own reports left them:

- PLAYER_RACKET_ASSOCIATION: `NEEDS_IMPROVEMENT` after broader revalidation (precision 0.7333,
  4 false associations on 32 held-out episodes).
- PLAYER_RACKET_SHUTTLE_ASSOCIATION: frozen precision 1.00 / recall 0.50, with all 8 misses
  outside the 0.10 player-height gate, and 5 development false associations that are this
  confounder — of which this gate would prevent 3 and cost 2 correct associations.

**Do not proceed to MULTI-FRAME HIT / CONTACT CANDIDATE DETECTION.** Both dependencies still
lack sufficient measured evidence, and the confounder that motivated this task remains
unsolved.
