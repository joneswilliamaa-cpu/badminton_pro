# PLAYER–RACKET–SHUTTLE ASSOCIATION

**Production decision: `DO_NOT_SHIP_ENABLED`.**
State: `IMPLEMENTED` · `VALIDATED_PARTIALLY` · `SHIPPED_DISABLED`.

Two predeclared acceptance criteria fail on the frozen test, and a manual adjudication
found a failure mode that no threshold can fix. The component is complete, additive, and
off.

Every claim below is tagged **MEASURED**, **MANUALLY_AUDITED**, **INFERRED** or
**NOT_MEASURED**. Nothing is called production-ready, reliable, accurate or robust.

---

## 1. What the component answers

> Given a detected shuttle and the currently eligible players that already have an
> `ASSOCIATED` racket, is there evidence that the shuttle is associated with **one** of
> those player–racket pairs on **this** frame?

It does **not** answer who hit the shuttle, whether the strings touched it, the stroke, or
the hand. The output is an association hypothesis for one frame, scoped to local track ids.
`associated_racket_id` indexes that frame's `rackets` array and is meaningless elsewhere.

Statuses: `ASSOCIATED` · `REJECTED` · `AMBIGUOUS` · `NONE` · `NOT_EVALUATED`.
All five are reachable from real inputs (`test_every_status_is_reachable`).

---

## 2. Enabled/disabled state

| | |
|---|---|
| `player_racket_shuttle_association.enabled` | **false** |
| thresholds in the shipped config | **null** (uncalibrated) |
| calibrated operating point | recorded in `PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json`, **not** copied into the shipped config |
| enabling with any null threshold | hard `ConfigError` |
| enabling without `racket_association.enabled` | hard `ConfigError` |

The locked numbers were deliberately **not** written into `config/unified_pipeline.yaml`.
Enabling this component is not a one-line change, because the measurement does not support
enabling it.

---

## 3. Test counts

| | |
|---|---|
| before (STEP 0 baseline) | **502 passed, 0 failed** |
| after | **570 passed, 0 failed** |
| added | **+68**, all in `src/tests/test_shuttle_association.py` |
| existing tests modified | **none** |

**MEASURED.** Baseline frozen in `outputs/shuttle_association/baseline/baseline.json` before
any component code existed.

---

## 4. STEP 0 — frozen baseline

Checkpoint SHA-256 (**MEASURED**, unchanged throughout):

| model | sha256 |
|---|---|
| person | `3da646f94f979b8d10a4881f8c55fec6b0030c0ebce530cf6c9ddf43433740b4` |
| racket | `94ce5838f36a5d5a5cef4e7332ff3f10eadec97671ca9616776b8a088bb52811` |
| shuttle | `f26ba4eb87d5a1f44728396a0f324e3c351c8f7f06b58b0287ed7ce5484f92f2` |
| court | `13b1db3f245423f20001b1f2ab55e4ac26fc3a8e8979c91ddee19203e3718309` |

`SCHEMA_VERSION` stays `"1.0"`. Shuttle threshold 0.55, racket 0.45, person floor 0.10,
pose gate on, identity on, cross-shot off — all unchanged.

Regression fixture: **300 frames** across four windows, with per-frame content hashes.
Every required situation is present (no gaps): normal badminton, multi-player,
multi-racket, invalid court, predicted tracks, recovered tracks, negative control,
frames with no shuttle.

---

## 5. STEP 1 — what the evidence actually looks like

**MEASURED** on a fresh 30 s capture of all seven sources: **6,491 frames**, racket
association enabled at its locked operating point so this layer could be measured against
the input it will actually consume. (That is a *measurement* configuration; the shipped
file still says `enabled: false`.)

### Availability

| quantity | value |
|---|---|
| frames with a shuttle | 2,384 (36.7%) |
| frames without | 4,107 |
| player records: detected / recovered / predicted | 13,670 / 2,004 / **3,314** |
| racket association: ASSOCIATED / AMBIGUOUS / REJECTED / NONE / NOT_EVALUATED | 4,791 / 2,362 / 1,087 / 7,434 / **3,314** |
| **scoreable pairs** (shuttle + an ASSOCIATED pair on the same frame) | **2,091** |
| of those, shuttle centre **inside** the racket box | **100 (4.8%)** |

`NOT_EVALUATED` equals the predicted-player count exactly — the racket layer never
evaluates a Kalman box, confirmed on 3,314 records.

### Geometry, normalised by player-bbox height

| distance | p05 | p25 | median | p75 | p95 |
|---|---|---|---|---|---|
| shuttle→racket **box** gap | 0.010 | 0.478 | **0.841** | 1.316 | 2.414 |
| shuttle→racket **centre** | 0.136 | 0.586 | 0.940 | 1.408 | 2.556 |
| shuttle→player box gap | 0.000 | 0.226 | 0.664 | 1.122 | 2.180 |

**The single most important measurement in this report:** the shuttle is typically **0.84
player-heights** — about **3.3 racket diagonals** — from the nearest associated racket. A
shuttle at a racket is a rare event, not the normal case. That is why the labelled sample
had to be stratified, and why the positive class is small.

### Two facts that shaped the design

- **Shuttle confidence spans only 0.551–0.689** across the whole corpus. The brief asks for
  a breakdown by "shuttle confidence bands"; that axis has almost **no dynamic range**, so
  the bands are thirds of a narrow strip and are reported as such rather than presented as
  if they separated anything. **MEASURED.**
- Court geometry is unusable on most broadcast frames, so **source pixels are the only
  common coordinate system**. The hard assertion (finite, positive extent, intersects the
  frame, overshoot ≤ 25% of a frame dimension) **passes for every observed box**.
  Kalman-**predicted** player boxes are counted separately and excluded from that
  assertion, because they legitimately leave the frame: on `night_portrait`, **154 of 390**
  predicted boxes are **wholly outside** the image (one at x = [−121, −10] on a 720-wide
  frame). That is one more reason a prediction is never eligible here. **MEASURED.**

---

## 6. Dataset

**Episode = one shuttle detection on one frame**, with every eligible player–racket pair on
that frame as a lettered candidate. One shuttle, one answer.

| | |
|---|---|
| population episodes | **1,466** |
| sampled and labelled | **111** |
| development / validation / frozen test / held-out-small | 24 / 47 / 34 / 6 |

### Label distribution

| label | n |
|---|---|
| `ASSOCIATED` (a candidate letter) | **34** |
| `NO_ASSOCIATION` | 72 |
| `NOT_A_SHUTTLE` | 4 |
| `AMBIGUOUS` | **1** |
| flagged `borderline` by the reviewer | 5 |

Per split — frozen test: **16 positive / 18 negative**; validation: 11 / 36;
development: 5 / 18 + 1 ambiguous.

### The sample is stratified, and that has consequences

Quotas per shuttle→racket distance band were declared before any label existed
(30/25/20/15/10% for bands 0–0.10, 0.10–0.25, 0.25–0.50, 0.50–1.00, 1.00+). A uniform
sample would have been almost entirely trivial negatives.

**Raw pooled counts over this corpus are therefore NOT population rates.** Population
figures are the re-weighted stratified estimate using the known band shares
(0.093 / 0.070 / 0.189 / 0.315 / 0.333). Nothing was selected by a model score or a label.

### Labelling protocol

**One reviewer, two passes.** No inter-annotator agreement exists and none is claimed.

- The reviewer saw only rendered sheets: the full frame with the shuttle and every
  candidate pair lettered, plus a zoom on the shuttle. `assert_blind` forbids scores,
  thresholds, normalised distances, candidate ranks, the sampled band, and any model
  decision — checked at any nesting depth, and run over every shipped packet by a test.
- Second pass over a subset of sheets **declared by sheet number before the re-review**:
  30 episodes (27%). **Self-consistency 29/30 = 0.967.**
- The single disagreement (`sa_062`) is `NO_ASSOCIATION` vs `NOT_A_SHUTTLE` — **both demand
  refusal**, so no association metric moves. Recorded, not reconciled.
- **The two passes are weakly independent at best.** The same reviewer re-read the same
  rendered sheets, with the first pass's conclusions still available to them. 0.967 is
  therefore an **upper bound** on this reviewer's consistency and says nothing at all about
  whether a second person would agree. It is reported because it is the only reproducibility
  number this setup can produce, not because it is a strong one. **MEASURED, weak.**

### The limitation that matters most about these labels

The label criterion ("the shuttle is *at* that racket") and the model's evidence
(shuttle-to-racket distance) are **not independent**. The reviewer saw only pixels, but both
human and model reason about the same visible relationship. **This evaluation measures
whether the policy reproduces a careful frame-level human judgement. It does not measure
recovery of physical contact, which nothing in this corpus establishes.** **INFERRED**, and
recorded with the dataset rather than discovered later.

---

## 7. Split and leakage audit

Split unit is the **source video**. Declared before any label existed.

| split | clips |
|---|---|
| development | `video2_edwin` |
| validation | `video1_kff`, `video4_allindia` |
| frozen test | `video5_lindan`, `video3_usopen` |
| held-out small | `video21_amateur` (**not badminton**), `night_portrait` |

Episode identity for the audit is a tuple of **rounded published box coordinates** —
shuttle, every candidate racket, every candidate player. Filenames and frame indices are
never trusted as the grouping key, because filename-derived grouping and a clip-parser bug
have both produced false no-leakage results in this repository before.

| check | result |
|---|---|
| exact duplicate groups in the population | 6 |
| **cross-split duplicate groups** | **0** |
| near-duplicate pairs among sampled episodes | 7 |
| minimum frame gap between sampled episodes of one clip | 15 (enforced) |

`min_frame_gap` reads 14 overall only because the two held-out-small clips contribute 3
episodes each and **all** of them are taken — the separation rule is not applied there.
Stated explicitly rather than left to be inferred. A test plants a cross-split duplicate and
confirms the audit catches it.

---

## 8. Calibration — validation only

640 configurations — 160 geometry settings (gate × metric × two taus × player-shuttle
weight) × 4 ambiguity margins — each swept over every midpoint threshold cut, **only** on
validation.

- **Midpoint cuts**: candidate thresholds are midpoints between adjacent observed scores,
  never observed values, so a held-out point cannot select the threshold that classifies
  itself.
- **Hard constraint**: zero false associations on validation.
- The decision rule lives in **one** module-level function, `decide()`, called by both
  production and the sweep. A sweep that reimplements the rule can select a threshold for a
  policy production does not run.
- `PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json` is written **before** the frozen-test rows are
  bound. The ordering is enforced in code and pinned by a test that compares source
  positions, not by discipline.

Selected: **`A_geometry_only`**

```
association_threshold           0.812599
ambiguity_margin                0.2
max_shuttle_gap_player_heights  0.10
racket_metric                   box
tau_racket_player_heights       0.35
tau_player_player_heights       0.5
player_shuttle_weight           0.3
use_pose_evidence               false
use_temporal_evidence           false
allow_recovered_players         true
```

Validation result: **11/11 correct, 0 false, 36/36 correct rejections, precision 1.00,
recall 1.00.** The selection fits validation perfectly — which is exactly why the frozen
test matters.

---

## 9. Frozen test — one pass

**MEASURED.** n = 34 across 2 clips (16 positive / 18 negative).

| metric | value |
|---|---|
| correct associations | **8** |
| **FALSE associations** | **0** |
| misses | **8** |
| correct rejections | **18** |
| precision | **1.00** — Wilson [0.676, 1.00], clip-bootstrap **[1.00, 1.00]** |
| recall | **0.50** — Wilson [0.28, 0.72], clip-bootstrap **[0.467, 1.00]** |
| F1 | 0.667 |
| association coverage | 0.235 |
| false-association rate | 0.000 |
| false-rejection rate | 0.500 |
| not-evaluated rate | 0.000 |
| statuses emitted | `ASSOCIATED` 8, `NONE` 26 |

**The interval is the result, not the point estimate.** Intervals are computed over
**clips**, not episodes, because episodes from one clip share camera, venue, kit and
players. With two clips per split those intervals are very wide, and that is the honest
answer at this size.

### Per clip

| clip | correct | false | miss | correct rejection |
|---|---|---|---|---|
| `video5_lindan` | 7 | 0 | 8 | 9 |
| `video3_usopen` | 1 | 0 | 0 | 9 |

### Per distance band — this is where recall goes

| band | outcome |
|---|---|
| 0.00–0.10 | 8 correct |
| 0.10–0.25 | 6 **miss**, 2 correct rejection |
| 0.25–0.50 | 2 **miss**, 6 correct rejection |
| 0.50–1.00 | 6 correct rejection |
| 1.00+ | 4 correct rejection |

**All 8 misses have reason `NO_PAIR_WITHIN_DISTANCE_GATE`.** Validation's positives happened
to sit almost entirely inside 0.10 player-heights, so the sweep chose a 0.10 gate; the
frozen clip's positives sit at 0.10–0.50 and are never even scored. This is a
**generalisation failure of the selected gate**, not a scoring failure — and it is visible
only because the two splits are different videos.

### Borderline episodes

| reviewer flag | outcome |
|---|---|
| not borderline | 8 correct, 7 miss, 16 correct rejection |
| borderline | 1 miss, 2 correct rejection |

The five borderline episodes do not carry the result either way.

### Held-out small clips

n = 6: **0 false associations**, 4 correct rejections, 2 misses. All three `video21_amateur`
episodes (not badminton — a football-coaching screen recording) are correctly refused.

---

## 10. A third held-out split says something the frozen test does not

**Development was never used for threshold selection** (selection was validation-only), so
it is a legitimate third held-out set.

| n | correct | **FALSE** | miss | correct rejection |
|---|---|---|---|---|
| 23 | 1 | **5** | 4 | 13 |

Five false associations on a split the frozen test's precision of 1.00 gives no warning
about. They were inspected frame by frame.

---

## 11. Failure cases inspected manually — **MANUALLY_AUDITED**

### The failure mode that decides this report: **shuttle false positive on a racket**

All five development false associations are one incident: `sa_034`–`sa_038`,
`video2_edwin`, five near-consecutive frames, all naming track 7, **all with score exactly
1.0**.

Score 1.0 means the shuttle-to-racket gap was **zero** — the shuttle box was *inside* the
racket box:

| frame | racket box | shuttle box |
|---|---|---|
| 18362 | [908, 270, 928, 307] | [915.8, 271.0, 926.8, 286.2] |
| 18392 | [909, 260, 929, 299] | [914.6, 261.0, 927.9, 282.7] |
| 18430 | [904, 267, 919, 309] | [906.0, 268.0, 917.8, 286.0] |

A pixel-level zoom settles what is there: **a player holding a lime-yellow racket frame
beside his head.** The racket detector's box correctly covers the racket head and hand. The
**shuttle** detector's box covers the upper half of that same racket head. There is no
shuttlecock in the region at all.

**Mechanism.** The shuttle detector runs at measured precision 0.728, so roughly one
emitted shuttle in four is not a shuttle. A racket head is small, bright and
shuttle-coloured in this footage, so it is a natural place for such a false positive to
land — and when it does, the shuttle-to-racket gap is zero and this layer's evidence term
**saturates at its maximum**. *The strongest possible score is produced by the strongest
possible confound.*

**No threshold fixes this.** The score is already 1.0; a true contact produces the same
value. Fixing it needs evidence this layer does not have — an independently corroborated
shuttle detection, or racket/shuttle disambiguation at the detector. Neither is in scope,
and neither should be invented from five episodes.

**A labelling error, recorded rather than repaired.** Pass 1 called these five
`NO_ASSOCIATION`; the adjudication says the correct class is `NOT_A_SHUTTLE`. The reviewer
misread a cluttered region where the racket-box label text overlapped the shuttle label.
**No label in `pass1.json` was edited** — changing ground truth after seeing model output is
the contamination this protocol exists to prevent. **The correction changes no metric**: both
classes are negatives, the correct behaviour under either is to refuse, and the five false
associations stand exactly as counted.

The frozen test contains **no instance** of this failure mode, so its precision of 1.00
does not bound it. Full record: `outputs/shuttle_association/adjudication/`.

### The eight frozen-test misses

All are `NO_PAIR_WITHIN_DISTANCE_GATE` at 0.10–0.50 player-heights — the gate, not the
score. Widening the gate would recover them, and would also admit more of the racket
false-positive class above. That trade was not made after seeing the frozen test, and it
must not be.

---

## 12. Ambiguity performance — **NOT_MEASURED**

| | |
|---|---|
| ground-truth `AMBIGUOUS` episodes in the whole corpus | **1** (in development) |
| `AMBIGUOUS` decisions emitted on the frozen test | **0** |
| AMBIGUOUS precision / recall | **not estimable** |
| forced-association rate (a tie resolved by numeric order) | **0** — the policy never ties-breaks, by construction |

Ambiguity handling is verified by **unit test** — symmetric candidates, exactly equal
scores, order-independence, single-candidate-has-no-runner-up, and the rule that two
indistinguishable candidates *below* the bar are a rejection rather than an ambiguity — and
**not** by held-out data. This is predeclared acceptance criterion 11, and it **fails**.

---

## 13. Rejection performance

| | |
|---|---|
| correct rejections (frozen) | 18 / 18 = **1.00** |
| correct rejections (held-out small) | 4 / 4 |
| `REJECTED` statuses emitted on the frozen test | 0 — every refusal was `NONE` (outside the gate) |

A `REJECTED` record deliberately carries the score it achieved against a **named** pair —
that number is the evidence *for* the refusal. What the schema forbids is an **orphan
score**: a number with no pair it refers to.

---

## 14. Ablations — **MEASURED, and this time the inputs were really there**

| ablation | validation | frozen test | pose fed | temporal fed |
|---|---|---|---|---|
| A geometry only | 11 correct, 0 false | **8 correct, 0 false, 8 miss** | – | – |
| B + temporal | 11, 0 | 8, 0, 8 | – | 2 / 34 |
| C + pose | 11, 0 | 8, 0, 8 | **8 / 34** | – |
| D + both | 11, 0 | 8, 0, 8 | 8 / 34 | 1 / 34 |

**All four tie exactly.** Selected thresholds differ (A 0.8126, B 0.7782, C 0.6672,
D 0.6495), so the terms genuinely move the score *scale* — and change **not one decision**.
Neither pose nor temporal is promoted. Promotion requires measured benefit, not
availability.

Two guards make this a real experiment rather than the racket layer's earlier
non-experiment:

- **Episodes are replayed as sequences, not isolated frames.** Each is evaluated by feeding
  the associator the real published records for the 8 preceding frames. With one isolated
  frame the temporal support map is always empty, so the temporal ablations would be
  byte-identical to geometry-only *by construction* — exactly how the racket layer's first
  ablation "tied".
- **An ablation may only select a configuration that actually fed it its input**, and
  `assert_inputs_present` raises on the selected config otherwise. Whether the input exists
  is itself config-dependent: temporal support reaches 3 of 47 validation episodes at a
  tight gate and 28 at a wide one. The first version of this harness *aborted the whole
  sweep* on the first configuration that happened to have none, which would have reported
  "no temporal evidence exists" from one arbitrary corner of the grid.
- The miner stores **the keypoints themselves**, not just `pose_status`, so the pose
  ablation has something to read.

---

## 15. Population estimate — **INFERRED**

Stratified over the known band weights: **estimated population accuracy 0.884**, covering
100% of the population weight.

| band | weight | labelled n | accuracy in band |
|---|---|---|---|
| 0.00–0.10 | 0.093 | 15 | 0.600 |
| 0.10–0.25 | 0.070 | 14 | **0.286** |
| 0.25–0.50 | 0.189 | 13 | 0.846 |
| 0.50–1.00 | 0.315 | 10 | 1.000 |
| 1.00+ | 0.333 | 6 | 1.000 |

The headline 0.884 is carried almost entirely by the two far bands, where the answer is
always "no association" and the policy always refuses. **Where the decision is actually
hard — 0.10 to 0.25 heights — accuracy is 0.286.** A single pooled accuracy figure for this
component would be close to meaningless, which is why it is not the headline anywhere.

---

## 16. Performance and VRAM

**MEASURED.**

| | |
|---|---|
| soak: 54,000 frames, CPU only | **0.0551 ms/frame** |
| temporal support entries, maximum over the soak | **1** (bound is players on court) |
| traced-memory drift over the second half | **+308 bytes** |
| GPU allocation by this layer | **none** — it is arithmetic on already-published boxes |

| clip | resolution | frames | stage ms/frame | end-to-end disabled → enabled | peak allocated VRAM |
|---|---|---|---|---|---|
| `edwin_720p` | 1280×720 | 600 | **0.0287** | 319.4 → 330.7 (+11.3) | 2116.4 → 2116.1 MB |
| `kff_1080p` | 1920×1080 | 300 | **0.0210** | 339.1 → 330.2 (**−8.8**) | 2319.5 → 2114.3 MB |

**Read the end-to-end deltas as noise, not as measurement.** One is +11.3 ms/frame and the
other is **−8.8** — the enabled run came out *faster* at 1080p. A component that costs
0.02–0.03 ms cannot move a 330 ms frame either way; both deltas are run-to-run variance on
a single un-repeated pair, and the VRAM "delta" of −205 MB at 1080p is allocator state, not
a saving. The **stage timings are the real figures**, and they agree with the CPU soak
(0.055 ms/frame under a harsher synthetic load).

Note also that an "enabled" run must also enable the racket layer, so any end-to-end delta
covers **both** layers; the per-stage timings separate them (racket association costs
0.095 / 0.055 ms/frame at 720p / 1080p). All timings are per-frame amortised — no per-chunk
number is printed beside a per-frame one. Raw output:
`outputs/shuttle_association/evaluation/benchmark.json`.

The soak matters because the identity layer once claimed bounded memory from a 630-frame
run and was wrong by 10.4 MB over 54,000 frames.

**A real leak was found and fixed while building this.** `_expire` originally ran only on
the code path that scored candidates, so a video whose shuttle appears once and never again
returned early on every subsequent frame and never pruned support for long-dead tracks. Age
was still checked when support was *read*, so no stale evidence could ever be used — but the
map itself grew, which is precisely the bounded-memory claim this layer has to make. Every
return path now routes through `_finish`, making the guarantee structural rather than
dependent on which branch was taken.

---

## 17. Failure isolation — **MEASURED**

An injected exception yields:

```
status  NOT_EVALUATED
reason  SHUTTLE_ASSOCIATION_COMPONENT_FAILED
names a pair          no
failure recorded      {"player_racket_shuttle_association": 1}
first error           "RuntimeError: injected failure"
```

The frame continues. No player is dropped, no shuttle is dropped, tracker state, racket
association and pose are untouched, and nothing is swallowed silently. A separate test
throws 216 malformed input combinations (`None`, `{}`, `{"bbox": "x"}`, …) at the component
and it never raises.

---

## 18. Schema and integration — additive only

The record lives at **`system.player_racket_shuttle_association`**, present **only** when
the layer is enabled. `SCHEMA_VERSION` stays `"1.0"`; the record's top-level key set is
unchanged (frozen by an existing test), and `shuttle_temporal` already sets that precedent.

Enforced at the serialisation boundary, not only where the decision is made:

1. **No stale carry-forward** — a frame with `shuttle: null` may not name a pair.
2. **The named player must be real, observed, and upstream-`ASSOCIATED`** — the track must
   exist on the frame, must not be a Kalman prediction, must itself carry
   `racket_association.status == "ASSOCIATED"`, and its racket id must match. This layer
   cannot reassign rackets.
3. **No orphan score.**
4. **`AMBIGUOUS` must keep the reason it was ambiguous** — runner-up and margin non-null.
5. **`NONE` must not pretend** — no ids, no score, no evidence values.
6. Fields named `confidence`, `probability`, `hit` or `contact` are rejected outright. The
   score is uncalibrated and this layer makes no contact claim.

Pipeline order: players → racket association → shuttle detection → **this layer** → schema.
It feeds nothing back. `global_player_id` stays null; cross-shot identity stays
`NOT_MEASURED`.

---

## 19. Regression and disabled-mode behaviour

**MEASURED** on 600 frames of `edwin_720p`.

| check | result |
|---|---|
| existing tests | **502 → 570, 0 failed**, none modified |
| disabled vs. **block absent from the config entirely** | **byte-identical** |
| differing `system` keys between those two runs | **none** |
| tracker ids when enabled | unchanged |
| player counts when enabled | unchanged |
| shuttle presence when enabled | unchanged |
| top-level record keys when enabled | unchanged |
| new keys introduced when enabled | exactly one: `system.player_racket_shuttle_association` |

The A/B compares against a configuration in which the block **does not exist**, not merely
`enabled: false`. Those are different claims, and only the first means a consumer written
before this component existed sees exactly what it saw before.

Behaviour on that run, at the locked operating point: 600 frames, 154 with a shuttle,
**66 `ASSOCIATED`** and 534 `NONE`. Refusal reasons: 446 no shuttle, 64 no pair within the
gate, 24 no eligible pair. Ineligibility: **157 predicted player records** and **1,139
non-`ASSOCIATED` rackets** excluded.

That is 43% coverage of shuttle-bearing frames on `edwin` — and `edwin` is the split where
five of the seven associations in the labelled sample were the racket-false-positive failure
of §11. A high coverage number on this clip is not reassurance; it is the same mechanism at
scale.

---

## 20. Acceptance criteria, declared in the lock before the frozen test opened

| # | criterion | result |
|---|---|---|
| 1 | zero false associations on the frozen test | **PASS** (0) |
| 2 | precision ≥ 0.90 | **PASS** (1.00) |
| 3 | recall ≥ 0.70 | **FAIL — 0.50** |
| 4 | clip-level precision lower bound ≥ 0.75 | **PASS** (1.00, but only 2 clips) |
| 5 | negative controls: zero false associations | **PASS** |
| 6 | predicted players never eligible | **PASS** |
| 7 | no regression in the 502 existing tests | **PASS** (502 → 570, +68) |
| 8 | bounded memory over a long soak | **PASS** |
| 9 | disabled output byte-identical | **PASS** (see §19) |
| 10 | failure isolation verified | **PASS** |
| 11 | ambiguity evaluated on real held-out data | **FAIL — 1 GT ambiguous episode, 0 emitted** |
| 12 | clip-level uncertainty reported | **PASS** |

**Two criteria fail, so the rule declared in the lock applies: `DO_NOT_SHIP_ENABLED`.**
No criterion was relaxed after seeing the result. Independently, the adjudicated
racket-false-positive failure mode would argue against enabling even if criteria 3 and 11
had passed.

---

## 21. What this component DOES prove

- On 34 held-out episodes across two unseen videos it made **8 correct associations and
  zero false ones**, and correctly refused all 18 negatives. **MEASURED.**
- It refuses when it should on footage that is **not badminton at all**, on a **portrait
  night clip**, on shuttles in the crowd, on the floor, and on a shuttle held in a server's
  non-racket hand. **MEASURED.**
- A Kalman-predicted player can **never** be named — enforced in the component, in the
  config resolver (there is no key for it), and at the schema boundary. **MEASURED.**
- Upstream refusals are never laundered into downstream claims: `REJECTED` and `AMBIGUOUS`
  rackets are not eligible. **MEASURED.**
- It costs **0.055 ms/frame**, allocates no GPU memory, and holds bounded state over 54,000
  frames. **MEASURED.**
- A component failure degrades exactly one field. **MEASURED.**
- Neither pose nor temporal evidence improves it, in an experiment where both inputs were
  **verified present**. **MEASURED.**

## 22. What this component DOES NOT prove

- **It does not recover half the true associations.** Recall 0.50 with the selected gate;
  every miss is a candidate never scored. **MEASURED.**
- **It is not safe against shuttle false positives that land on rackets.** That case scores
  1.0 — the maximum — and no threshold separates it. Five occurrences on a held-out split,
  zero on the frozen test. **MANUALLY_AUDITED.**
- **Its ambiguity policy is unmeasured.** One ground-truth ambiguous episode exists in the
  entire corpus. **NOT_MEASURED.**
- **It does not claim physical contact, a hit, or a stroke** — and nothing in this corpus
  could establish one, since the labels are frame-level positional judgements.
- **It is not better validated than its input.** Eligibility requires
  `racket_association == ASSOCIATED`, and §23 shows that layer is weaker than previously
  reported.
- **Population rates outside the near bands rest on few labels.** The 0.10–0.25 band, where
  the decision is hardest, has 14 labelled episodes and 0.286 accuracy. **MEASURED, thin.**
- Two clips per split means clip-level intervals are very wide. **MEASURED.**
- Seven source videos is all the footage this project has. There is no held-out venue.
  **NOT_MEASURED.**

---

## 23. Player–racket association, validated more broadly — **this corrects an earlier claim**

The brief's first task. The **already-locked** racket configuration was re-tested on footage
the original 31-episode corpus never contained: frame index ≥ 300 of the 30 s capture, all
seven sources. **Nothing was re-tuned.**

| | original frozen test | **broader re-validation** |
|---|---|---|
| scoreable episodes | 14 | **32** (10 UNCERTAIN excluded) |
| correct | 9 | 11 |
| **false associations** | **0** | **4** |
| misses | 0 | 8 |
| correct rejections | 5 | 9 |
| precision | 1.00 | **0.733** |
| recall | 1.00 | **0.579** |

**The claim that does not survive:** *"0 false associations anywhere, including on
non-badminton footage."* That rested on 14 frozen episodes and 2 negative-control episodes.
On 32 held-out episodes from the same seven sources the same configuration makes **4 false
associations, two of them on the non-badminton clip**. The earlier result was not wrong
about its sample — it was too small to support the general claim drawn from it.

The four failures, inspected:

| episode | clip | what happened |
|---|---|---|
| `rv_015` | `video21_amateur` | racket false positive on empty football-pitch dirt, associated to track 15 |
| `rv_016` | `video21_amateur` | racket false positive beside a running footballer, associated to track 15 |
| `rv_024` | `video2_edwin` | genuine wrong-player assignment — named track 5; the racket is at track 9's hand |
| `rv_030` | `video3_usopen` | a racket lying in an **open kit bag** associated to track 10 |

The kit-bag case matters: the earlier report listed it as a trap the policy resolved to a
refusal. On the wider sample it resolves one of four such episodes to an association.

**Structural checks over all 6,491 frames** (no labels needed, and a far better test of the
one-to-one claim than 31 episodes):

| check | result |
|---|---|
| one racket assigned to two players | **0** |
| one player assigned two rackets | **0** |
| racket-id flips between consecutive frames with an unchanged racket count | 440 / 3,859 = **11.4%** |

The one-to-one constraint **holds**. The flip rate is an **instability upper bound**, not an
error count: detections are confidence-sorted, so a genuine re-ordering of two similar
rackets produces the same signal. Per clip it ranges 2.5% (`video3_usopen`) to 14.7%
(`video1_kff`).

**Revised standing: `NEEDS_IMPROVEMENT`.** `PLAYER_RACKET_ASSOCIATION_MODEL.json` keeps its
original `decision` and frozen-test blocks — they remain true of the 14 episodes they
describe — and gains a `broader_revalidation_2026_08_26` block carrying the new numbers and
`decision_after_broader_revalidation: NEEDS_IMPROVEMENT`. **No production behaviour changed;
that layer was and remains `enabled: false`.**

---

## 24. Stop conditions

None of the brief's stop conditions was hit: ground truth was constructible, the split is
video-disjoint, labels are mostly certain (10 UNCERTAIN of 42 in the racket re-validation,
0 of 111 in the shuttle corpus), shuttle false positives do not dominate the episodes, and
calibration had discriminative signal. The frozen test was opened once, after the lock.
No ReID, no new deep model, no retraining, no ByteTrack change, no identity-policy change,
and no hit detection.

## 25. Artefacts

```
PLAYER_RACKET_SHUTTLE_DECISION_LOCK.json           the lock, written before the frozen test
src/components/shuttle_association.py              the component
src/tests/test_shuttle_association.py              68 tests
scripts/freeze_association_baseline.py             STEP 0
scripts/capture_association_corpus.py              the 6,491-frame corpus
scripts/audit_shuttle_evidence.py                  STEP 1
scripts/mine_shuttle_association.py                episodes, blind packets, split, leakage
scripts/write_shuttle_labels.py                    labels, two passes, agreement
scripts/eval_shuttle_association.py                calibration, lock, frozen test, ablations
scripts/benchmark_shuttle_association.py           cost, VRAM, A/B, soak, isolation
scripts/revalidate_racket_association.py           §23
outputs/shuttle_association/{baseline,capture,audit,candidates,labels,
                             review_sheets,evaluation,adjudication}/
outputs/racket_association/revalidation/
```
