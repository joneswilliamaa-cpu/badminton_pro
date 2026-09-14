# STABLE / GLOBAL PLAYER IDENTITY — REPORT

## Decisions

| component | decision |
|---|---|
| **stable_player_id** | **CONDITIONALLY_READY** — shipped enabled, with the coverage limits in §7 stated |
| **global_player_id** | **DO_NOT_SHIP** — always null; the evidence to evaluate it does not exist |
| appearance / ReID | **EXPERIMENTAL** — informative in isolation, does not improve the decision, not promoted |
| pose evidence in identity | **DO_NOT_SHIP** — side-agnostic only by construction, and unused by the selected model |
| cross-shot identity | **NOT_MEASURED** — zero cross-shot episodes exist in the corpus |
| MOT metrics (IDF1/MOTA/HOTA) | **NOT_MEASURED** — no frame-level ground truth exists |

Artefacts: `identity_model.json` · `outputs/identity/{audit, calibration_development,
appearance_experiment, frozen_test, frozen_test_firstpass, enablement_ab}.json` ·
[IDENTITY_DATA_COLLECTION_SPEC.md](IDENTITY_DATA_COLLECTION_SPEC.md)

---

## 1. Current baseline

Measured from the stored artefacts the 56-episode ground truth was labelled against —
11 segments, 46,050 frames, 19.6 minutes, 5 videos.

| tracker health | |
|---|---|
| tracks created / confirmed / never confirmed | 466 / 350 / **116** |
| tracks lost / recovered / removed | 1757 / 1438 / 313 |
| predicted-only tracks (never a real detection) | **0** |
| new tracks per minute | **23.8** |
| shot boundaries (of which dissolves) | 74 (19) |
| court-invalid frames | **26.4%** |
| candidate continuation pairs | 64 |
| classified as fragmentation / true ID switch / ambiguous | **1** / 0 / 12 |

| conditions | |
|---|---|
| player box height px (p5 / p50 / p95) | 131.6 / 267.1 / 949.9 |
| simultaneous players (mode) | 3 (16,989 frames), 4 (15,167) |
| observation provenance | 100,439 detected · 24,742 recovered · 14,611 predicted |

**The shipped continuity classifier against the frozen labels:**

| | precision | recall | F1 |
|---|---|---|---|
| SAME_PLAYER | 0.0 | **0.0** | **0.0** |
| DIFFERENT_PLAYER | 0.591 | 0.963 | 0.732 |

**0 of 13 real continuations detected.** 1 false merge, 9 false splits, 19.6% ambiguous.

---

## 2. Root-cause findings

### 2.1 The temporal model was anchored to the wrong window

`temporal_score = exp(-(gap - 1) / (tracker.max_lost_frames / 2))`, τ = 15.

| | SAME_PLAYER | DIFFERENT_PLAYER |
|---|---|---|
| median gap (frames) | **44** | 28 |
| share beyond the 30-frame tracker window | **85%** | 39% |
| median temporal score | **0.057** | 0.165 |

The prior scored real continuations **three times lower** than different-player pairs. The
cause is structural, not a bad constant: **a continuation episode can only exist because
the gap exceeded what the tracker could bridge** — otherwise the tracker would have
re-associated and no new id would have been born. Tying the identity prior to the track
survival window guarantees it is dead for every episode the analysis exists to find.

### 2.2 `gap` is not a usable positive signal at all

AUC of each signal for SAME vs DIFFERENT on the 56 episodes:

| signal | AUC | evaluable |
|---|---|---|
| **court_distance_m** | **0.928** | 54% of episodes |
| prediction_distance_px | 0.758 | 100% |
| prediction_distance_h | 0.720 | 100% |
| bbox_height_ratio | 0.705 | 100% |
| n_players_at_birth | 0.634 | 100% |
| motion_cosine | 0.448 | 50% |
| nearest_other_player_h | 0.397 | 100% |
| **gap_frames** | **0.244** | 100% |

`gap` at 0.244 is *anti*-predictive in the assumed direction. **This does not license the
opposite rule.** It is a property of the CANDIDATE GENERATOR: short-gap candidates are
dominated by clutter tracks being born near an ending one, while a genuine fragmentation
is definitionally long. Fitting a monotone increasing function of gap would learn the
sampling bias and invert on any corpus with a different candidate policy — so the
replacement makes temporal a **feasibility window with a flat interior**, not a decay in
either direction.

### 2.3 The taxonomy could not express the right answer

5 of the 13 true continuations were labelled `PLAYER_REENTERED_FRAME` and 4
`DETECTION_LOSS`. Those describe *why a track ended*, not *whether it is the same person*,
but they were mutually exclusive with `TRACK_FRAGMENTATION`. The new layer separates the
two axes: an outcome (`MATCH_EXISTING_STABLE_ID`, `NEW_STABLE_ID`, `AMBIGUOUS`,
`NO_CANDIDATE`, `UNMATCHED_*`) and a provenance (`identity_source`).

---

## 3. Identity architecture

```
Person detection → ByteTrack → track lifecycle
                                    │
                                    ▼
                    ┌───────── IDENTITY LAYER ─────────┐
                    │  TrackIdentityProfile (rolling)   │
                    │  candidate generation (bounded)   │
                    │  IdentityEvidence (nullable)      │
                    │  one-to-one assignment + reject   │
                    │  state machine                    │
                    └───────────────────────────────────┘
                                    │
                    stable_player_id · global_player_id (null)
```

**The separation is structural and verified.** The A/B regression compares every field of
every record with identity on and off: **track ids are byte-identical on all four clips**.
The identity layer reads the tracker's output and never writes back into it.

**Three ids, never aliased.** `stable_player_id` is `"{video_id}_player_NN"` — a test
asserts it is never a bare track number and never equals `str(track_id)`.

**Five outcomes and seven states**, all explicit: `NEW_STABLE_ID`,
`MATCH_EXISTING_STABLE_ID`, `AMBIGUOUS`, `UNMATCHED_OLD_IDENTITY`, `UNMATCHED_NEW_TRACK`,
`NO_CANDIDATE`; states `NEW → ACTIVE → LOST → CANDIDATE_FOR_CONTINUATION → MATCHED /
AMBIGUOUS → CLOSED`.

**Assignment is Hungarian with rejection.** Only pairs clearing the score threshold enter
the cost matrix; a weak best candidate is never in it, so it produces a NEW identity rather
than a forced match. `test_one_to_one_assignment_prevents_a_duplicate_identity_7` pins that
two new tracks cannot both claim one old identity.

**Evidence is independently nullable and never zero-filled.** The combiner divides by the
weight of the components that EXIST. A missing court score widens the uncertainty; it does
not drag the score down. Enforced at the scorer, the combiner and the schema.

---

## 4. Temporal model, before and after

| | before | after |
|---|---|---|
| form | `exp(-(gap-1)/15)` | piecewise feasibility window, flat interior |
| anchored to | `tracker.max_lost_frames` | **measured continuation gaps** |
| window | implicit, ~30 frames | `[1, 75]` frames |
| interior | exponential decay | flat: 0.0588 below 30 frames, **0.4667** at/above |
| derivation | asserted | development split base rates; longest real continuation 59 frames × 1.25 margin |

`short_gap_prior` 0.0588 and `long_gap_prior` 0.4667 are the *measured base rates of
SAME among candidates* in each band (1 of 17 below 30 frames; 7 of 15 above). The window
is 2.5× the tracker's survival window because that is where real continuations are.

---

## 5. Appearance / ReID experiment

Two backends, both aggregated over up to 8 reliable observations per side (never a single
crop), torso band, quality-weighted mean. Predicted observations excluded.

**In isolation, appearance separates well — and the free descriptor wins:**

| backend | ROC-AUC (dev) | 95% CI by episode | PR-AUC | SAME median | DIFF median |
|---|---|---|---|---|---|
| **HSV torso histogram** (free) | **0.948** | [0.849, 1.000] | 0.855 | — | — |
| ResNet-50 ImageNet (2048-d, GPU) | 0.885 | [0.745, 0.985] | 0.750 | 0.866 | 0.776 |

**But it does not improve the decision.** The fair test is not bolting appearance onto a
model selected without it — the first attempt did exactly that and produced ΔF1 −0.40 and
+17 false merges, which measured *incompatible score scales*, not identity information.
Re-run properly: the similarity is calibrated to a decision score by a development-fitted
logistic, five appearance-bearing weight profiles are added, and **the entire selection
sweep is re-run under the same rule and the same folds**:

| | winning profile | SAME F1 | false merges | no-decision |
|---|---|---|---|---|
| without appearance available | COURT_GATED | 0.875 | 1 | 0.50 |
| with appearance available | **COURT_GATED** | 0.875 | 1 | 0.50 |
| Δ | — | **+0.0** | **0** | **+0.0** |

**Verdict: DO_NOT_PROMOTE.** Appearance carries real information and cannot win a place
under the same rules the free evidence had to satisfy. It ships as `mode: disabled`, with
`experimental` available to gather live evidence without letting it decide.

**Strata reported:** short vs long gap, large vs small boxes, court available vs not.
**Near/far side and similar-uniform strata are NOT_MEASURED** — the corpus has no
per-player uniform annotation, and the near/far labels derived from the court model failed
a perspective sanity check during the pose task. Guessing them would have been worse than
declaring them.

---

## 6. Pose contribution

**DO_NOT_SHIP, and structurally constrained rather than merely unused.**

The pose evaluation established that ~13% of players are whole-person left/right mirrored
and that pose confidence does not expose it. So the identity layer accepts exactly one
pose number — a **side-agnostic similarity** — and there is nowhere to put a sided feature.
`test_side_restricted_pose_features_cannot_enter_identity_scoring_15` greps both identity
modules for `left_wrist`, `right_wrist`, `racket_hand`, `forehand`, `backhand`,
`handedness`, `dominant_hand` and fails if any appears.

The selected model gives pose weight 0, so no pose feature is computed in production at
all. Pose evidence is **NOT_MEASURED** as an identity signal: no experiment was run,
because the corpus has no pose annotation on the episode tracks.

---

## 7. Stable ID evaluation

### Split, and its limitation

**A three-way split is arithmetically impossible.** Only two of five videos contain a
single SAME_PLAYER episode:

| video | SAME | DIFFERENT | UNCERTAIN |
|---|---|---|---|
| video1 (KFF doubles) | **0** | 15 | 1 |
| video2 (Edwin) | 8 | 9 | 6 |
| video4 (All India, **unseen by the tracker**) | 5 | 9 | 3 |
| video3, video5 | — zero episodes: clean two-player feeds do not fragment — | | |

Split declared before fitting: **DEVELOPMENT = video1 + video2**, **FROZEN TEST = video4**,
chosen because it is the only episode-producing video the tracker had never seen. Model
selection is leave-one-segment-out over the six development segments.

### Selected model

`COURT_GATED` — court-plane distance alone, `court_tau_m 3.0`, threshold 0.40, ambiguity
margin 0.05. It won on F1 and on the "fewest non-zero weights" tie-break. **1,050 of 13,824
configurations were feasible**; no configuration using temporal, spatial, motion or
appearance evidence beat it.

> `position_tau_h` and `scale_tau_log` appear in the locked file but carry weight 0 under
> the selected profile. They were not meaningfully selected and should not be read as
> tuned values.

### Results

| | development (LOSO) | **frozen test (video4)** |
|---|---|---|
| SAME_PLAYER precision / recall / F1 | 0.875 / 0.875 / 0.875 | 0.833 / **1.000** / 0.909 |
| DIFFERENT_PLAYER precision / recall / F1 | 0.958 / 0.958 / 0.958 | 1.000 / 0.889 / 0.941 |
| balanced accuracy | 0.917 | **0.944** |
| confusion (tp / fp / fn / tn) | 7 / 1 / 1 / 23 | 5 / 1 / 0 / 8 |
| false merge rate | 0.042 | 0.111 |
| false split rate | 0.125 | **0.000** |
| no-decision rate | **0.500** | **0.000** |

**SAME_PLAYER recall 0.00 → 1.00** against the shipped baseline, on a held-out video.

### The intervals, and why the bootstrap is not the one to read

The episode bootstrap gives SAME recall [1.000, 1.000] — because with 5 positives and 5
hits every resample reproduces 5/5. That looks like certainty and is nothing of the kind.
**The Wilson interval on 5/5 is [0.566, 1.000]**, and that is the number a reader should
use. DIFFERENT recall 8/9 → [0.565, 0.980].

### The coverage limitation, stated plainly

`COURT_GATED` can only decide when the homography validated at **both** ends.

| | no-decision rate |
|---|---|
| development | **50%** (16 of 32 episodes, all DIFFERENT) |
| frozen test | **0%** |

**Every frozen-test episode happens to have valid court geometry, so the frozen test does
not exercise the model's main weakness.** Its headline recall is measured on the
favourable half of the problem. On footage like video1 — where 16 of 24 different-player
episodes have no valid court at one end — the model abstains, and abstention resolves to a
new identity. That is a deliberate false-split-over-false-merge trade, and it is the single
biggest caveat on the CONDITIONALLY_READY label.

### Promotion criteria, declared before the frozen test

| criterion | required | measured | |
|---|---|---|---|
| P1 SAME recall | ≥ 0.40 | **1.000** | PASS |
| P2 false merges | ≤ 1 | **1** | PASS |
| P3 DIFFERENT recall | ≥ 0.80 | **0.889** | PASS |
| P4 replication (dev **and** test) | both > 0 | 0.875 / 1.000 | PASS |
| P5 no new ID switches, track ids unchanged | required | verified on 4 clips | PASS |
| P6 recall CI excludes 0 | required | [0.566, 1.000] | PASS |

---

## 8. Global ID evaluation

**DO_NOT_SHIP. `global_player_id` is null in every record.**

Not caution — an arithmetic fact. The candidate generator that produced the 56-episode
corpus required both tracks to share a shot id, so the corpus contains **zero cross-shot
episodes**. STEP 12's requirement G1 (*cross-shot evaluation exists*) fails outright, and
G2 (*appearance demonstrates measurable value*) fails on §5.

| requirement | status |
|---|---|
| G1 cross-shot evaluation exists | **FAIL** — 0 episodes |
| G2 appearance demonstrates value | **FAIL** — Δ0.0 after fair re-selection |
| G3 false merge rate acceptable cross-shot | **NOT_MEASURED** |
| G4 enough independent videos | **FAIL** — 2 videos contain positives |

Three independent guards, so this cannot drift:

1. `identity.global_identity.enabled: true` is a **hard ConfigError**;
2. `GlobalIdentityPolicy.assign()` always returns `(None, reason)`;
3. `validate()` **raises** on a non-null `global_player_id`, at the top level and inside
   the identity block.

Each record carries `global_player_id_withheld_because: "GLOBAL_IDENTITY_DISABLED"`, so a
consumer sees a reason rather than an unexplained null.

---

## 9. MOT metrics status

**NOT_MEASURED — every one of them.**

| metric | status |
|---|---|
| IDF1, ID Precision, ID Recall, MOTA, HOTA, ID switches, fragmentation | **NOT_MEASURED** |

These are **frame-level** identity metrics and cannot be derived from continuation
episodes: an episode says two tracks are the same person, not who is in every box on every
frame. No such ground truth exists in this project. The annotation template and a 14,400-
frame scope are specified in
[IDENTITY_DATA_COLLECTION_SPEC.md](IDENTITY_DATA_COLLECTION_SPEC.md#dataset-b--mot-frame-level-ground-truth).

**No claim in this report rests on a MOT metric.**

---

## 10. False merge / false split analysis

A false MERGE credits one player's movement to another and corrupts every downstream
statistic. A false SPLIT costs continuity and is visible. The system is built to prefer the
second, and the numbers show it doing so:

| | development | frozen test |
|---|---|---|
| false merges | 1 of 24 (4.2%) | 1 of 9 (11.1%) |
| false splits | 1 of 8 (12.5%) | 0 of 5 (0%) |
| refusals on DIFFERENT (safe) | 16 | 0 |

Every refusal path resolves the same way — **NEW identity**: no candidate, score below
threshold, margin below the ambiguity bound, court unavailable, shot boundary crossed,
profile too thin. Six routes, one direction.

The single frozen-test false merge is a DIFFERENT_PLAYER pair whose court positions are
close enough to clear the threshold. With one evidence component and a 0.111 rate on nine
episodes, the honest reading is that the false-merge rate is **bounded above by roughly
30%** at this sample size, not that it is 11%.

---

## 11. Ambiguity analysis

`AMBIGUOUS` fires when the best and runner-up candidates are within 0.05 and the best
clears the threshold. It **cannot arise in the offline episode evaluation**, which scores
one candidate pair at a time — so its rate on the frozen corpus is **NOT_MEASURED** rather
than 0. It is exercised in the live pipeline and pinned by
`test_an_ambiguous_candidate_remains_unresolved_6`, where two old identities equidistant
from one new track produce `AMBIGUOUS` and the new track gets its own id.

---

## 12. Shot-boundary behaviour

Four transition kinds are distinguished: continuous shot, hard cut, dissolve/graphic wipe,
and a long disappearance (gap beyond the identity window).

**A bug found and fixed here.** The gate originally consulted `is_shot_boundary` on the
assignment frame — but a track needs several reliable observations before it is eligible,
so by then the cut is already in the past and an identity walked straight through a
dissolve. `transition_in_gap(from, to)` now asks about the **gap**, using a bounded
deque of recent boundaries. `test_replay_and_graphic_frames_do_not_silently_inherit_identity_9`
caught it and now pins it.

Default `across_shot_boundary.enabled: false`. With it enabled the gate still refuses
without appearance evidence, refuses across a dissolve, refuses beyond `max_gap_seconds`,
and refuses below `minimum_match_score` — four independent conditions, checked before any
score is consulted.

---

## 13. Unseen-video validation

video4 is the frozen test **and** one of the videos the tracker had never seen when the
corpus was built. The unseen-video result is therefore the headline result: SAME recall
1.000, DIFFERENT recall 0.889, balanced accuracy 0.944.

The A/B additionally runs the live layer on four production clips including the night
portrait clip, which is outside every training domain in the project. No crash, no track-id
change, no duplicate identity, no global id.

---

## 14. Performance

Four clips, CUDA synchronised, per-frame amortised.

| clip | total ms/frame (identity off → on) | **identity stage** | p95 | profiles held |
|---|---|---|---|---|
| edwin_720p | 310.05 → 312.18 | **0.0711** | 0.102 | 3 |
| kff_1080p | 336.23 → 337.38 | **0.0747** | 0.117 | 8 |
| video21_1080p | 318.14 → 316.72 | **0.0487** | 0.076 | 5 |
| night_portrait | 297.37 → 298.11 | **0.0353** | 0.075 | 7 |

**0.035–0.075 ms per frame — about 0.02% of frame time.** The end-to-end deltas change sign
across clips, so they are noise; the stage timer is the figure.

**VRAM: no GPU allocation, by construction.** The layer is pure Python and NumPy over a
handful of scalars. The in-process peak-VRAM figures from this A/B fluctuate 2111–2528 MB
with no relation to configuration and are **not interpretable as a delta** — the same trap
the pose benchmark documented, and the reason that benchmark uses one fresh process per
configuration.

**Memory is bounded, and measured.** Profiles held tracked 3 → 3, 4 → 8, 3 → 5, 2 → 7 —
tracking players on court, not video length. `test_identity_memory_is_bounded_over_a_long_stream_14`
drives 50 sequential short-lived tracks through the manager and asserts ≤ 8 identities and
≤ 16 profiles survive, with every profile's rolling history capped at 16.

### Live continuation rate — an honest caveat

Across all four A/B clips (630 frames) the outcomes were `NO_CANDIDATE` 14,
`NEW_STABLE_ID` 8, `UNMATCHED_OLD_IDENTITY` 13, and **`MATCH_EXISTING_STABLE_ID` 0**.

That is not a broken layer: the audit measured **64 candidate pairs in 46,050 frames**, so
630 frames should produce roughly **one**. These clips were chosen for perception
benchmarking, not for fragmentation, and they are far too short to exercise continuation.
The decision quality is measured on the 56-episode corpus; the A/B measures regression
safety and cost. **The live continuation rate on long footage is NOT_MEASURED.**

---

## 15. Test results

**346 pass, 0 fail** — 314 existing plus **32 new** in `src/tests/test_identity.py`.
**No existing test was modified.**

All fifteen required tests, plus seventeen more. Two failed on first run and both were real
bugs, not test bugs:

- **identity walked through a dissolve** — the transition was consulted on the wrong frame
  (§12);
- **the failure-injection never fired** — `run()` constructs the manager itself, so an
  instance patch applied beforehand was silently discarded. The same flaw was present in
  the A/B harness and would have made the isolation check pass for the wrong reason; both
  now patch the class, and the A/B asserts
  `injected_failure_actually_fired` so a silent no-op cannot recur.

---

## 16. Production configuration

```yaml
identity:
  enabled: true
  model_file: identity_model.json
  profile_history: 16
  max_retained_identities: 32
  reliability:
    allow_recovered: true        # a real low-confidence detection
    allow_tentative: false
    min_box_height_px: 40.0
    min_reliable_observations: 3
  across_shot_boundary:
    enabled: false               # replays, crowd shots, graphics
    require_appearance: true
  appearance:
    mode: disabled               # measured, not promoted
    backend: hsv_histogram
  global_identity:
    enabled: false               # `true` is a hard ConfigError
```

Locked model: `COURT_GATED`, `court_tau_m 3.0`, threshold 0.40, margin 0.05, temporal
window [1, 75], priors 0.0588 / 0.4667. Decision lock: development `[video1, video2]`,
frozen test `video4`, `frozen_test_used_for_selection: false`.

**Unchanged by this task:** person detector · ByteTrack · detection recovery · detection
provenance · player filter · shot-boundary detection · court model · racket detector ·
shuttle detector · **shuttle threshold 0.55** · pose · pose quality gate · JSONL streaming
· `SCHEMA_VERSION "1.0"`. Verified field-by-field on 630 frames.

---

## 17–20. What is ready, and what is not

### READY
Nothing is claimed as unconditionally READY.

### CONDITIONALLY_READY — `stable_player_id`
The decision rule is validated on a held-out video and every safety invariant holds under
adversarial testing. Conditional on three things a consumer must know: it **abstains
without valid court geometry at both ends** (50% of development episodes); its frozen-test
result rests on **5 positives**, Wilson [0.566, 1.000]; and the **live continuation rate on
long footage is unmeasured**.

### EXPERIMENTAL — appearance / ReID
ROC-AUC 0.948 (HSV) in isolation, no improvement to the decision. Available as
`mode: experimental` to gather live evidence. The free descriptor beat the deep one.

### NOT_PRODUCTION_READY
`global_player_id` · cross-shot identity · cross-video identity · all MOT metrics · the
`AMBIGUOUS` rate on real corpora · pose as an identity signal.

---

## The question, answered directly

> **For a newly uploaded badminton video, when can the system guarantee a consistent
> player identity, when can it only provide a stable session ID, and when must
> global_player_id remain null?**

**It never *guarantees* a consistent identity.** No measurement in this project supports a
guarantee, and the system is built so that it cannot accidentally imply one.

**It provides a stable session id — `stable_player_id` — when all of these hold:**
- the two tracks are in the **same shot** (no cut, wipe or dissolve between them);
- the gap is within **1–75 frames** (up to 2.5 s at 30 fps);
- the court homography **validated at both ends**, and the two court positions are close
  enough on the ground plane (score ≥ 0.40 at τ = 3 m);
- the new track has at least **3 reliable observations** — real detections, confirmed,
  box ≥ 40 px tall;
- **no runner-up candidate** is within 0.05 of the best.

Where any of those fails, the player gets a **new** `stable_player_id`. That is a false
split, and it is the failure this system prefers.

**`global_player_id` must remain null — always, today.** Across shot boundaries, across
videos, and in every other case. Not because the code cannot carry an id across a cut, but
because **zero cross-shot episodes have ever been labelled**, so any such id would be a
claim with no evidence behind it. Lifting it needs the cross-shot corpus specified in
[IDENTITY_DATA_COLLECTION_SPEC.md](IDENTITY_DATA_COLLECTION_SPEC.md): ≥ 10 independent
videos with ≥ 5 cross-shot episodes each, plus appearance evidence that earns its place
under the same selection rule the geometry had to satisfy.

Production correctness is more important than always returning an id.
