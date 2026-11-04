# Player identity V4 - failure analysis

## Sources and label caveats

- Every number comes from `v4_selection.json` (development + regression) and
  `v4_results_consumed.json` (the two V3 held-out clips, scored once after the V4 freeze).
- **All of these labels are model-made.**
- The two consumed clips are not a held-out result: V3 was validated and tested on them, and
  their outcome was studied.
- No human-labelled clip exists yet, so **no number in this file is a production-grade accuracy
  claim**.

## 1. What V4 fixed (the V3 collapse)

| clip | legacy | V3 (rejected) | V4 |
|---|---|---|---|
| Tokyo singles (upload_0e46ae10d1) IDF1 | 0.995 | **0.214** | 0.995 |
| consumed test (heldout_ashith_1000) IDF1 | 0.810 | **0.264** | 0.810 |
| consumed test coverage | 0.680 | **0.193** | 0.680 |
| consumed test tracker-consistent intervals preserved | 8 / 14 | 2 / 14 | 8 / 14 |
| dev tracker-consistent intervals preserved | 15 / 30 | 1 / 30 | 15 / 30 |

- The V3 mechanism was audit failure F1: every crossing was a split, and an unverifiable
  crossing became a new provisional identity.
- In V4 a crossing is cut only on a `TRACKER_CONFLICT`. On the consumed clips none occurred:
  81 + 78 crossings were all PRESERVED or PRESERVED_UNCERTAIN.
- That is why V4 equals legacy there, number for number. V4 does not repeat any of the three
  V3 failure figures.

## 2. What V4 did not fix

### F-V4-1: swaps with no measurable appearance evidence are never reassociated (dominant)

| clip | labelled tracker swaps | reassociated | preserved uncertain | why not reassociated |
|---|---|---|---|---|
| development | 5 | 2 (E5 Δ -0.242, E39 Δ -0.313; both 3 channels) | 3 | all 3 `NO_MEASURABLE_EVIDENCE` |
| consumed validation | 4 (2 swaps, 2 switches) | 0 | 4 | all 4 `NO_MEASURABLE_EVIDENCE` |
| consumed test | 0 | 0 | - | - |

- Missing evidence is not a corner case. Among labelled continues, 41 / 80 (validation), 20 / 34
  (test) and 15 / 40 (development) also had no shirt, lower-body or ReID channel on all four
  sides of the crossing.
- The crops are sampled sparsely and removed when boxes overlap, which is exactly what happens
  at a crossing.
- **The limit is evidence coverage at crossings, not the thresholds.** No threshold value can
  turn an undefined Δ into a decision.
- Pose alone is not a substitute. On validation swap E60 pose said +0.56, which is CONTINUE and
  wrong; on E38 it said -0.21. Requiring a real appearance channel (`require_appearance_channel`)
  is what kept these from becoming confident errors.
- **Consequence:** these swaps stay false merges (the preserved tracker identity is wrong after
  the swap). V4 marks the crossing IDENTITY_UNCERTAIN, but only for `context_frames` (1.5 s)
  after it. After that the wrong identity is CONFIRMED again.

### F-V4-2: same-kit teammates with one disagreeing channel

- Teammates in identical shirts leave lower body as the only channel that can disagree.
- One channel is never independent evidence (`min_contradicting_channels: 2`), so such a swap
  is preserved uncertain, never reassociated (test_v07).
- Development same-kit results:

| team | legacy IDF1 | V4 IDF1 | legacy merges | V4 merges |
|---|---|---|---|---|
| SHETTY team | 0.303 | 0.392 | 3 | 1 |
| NAVY team | 0.322 | **0.319** | 3 | 3 |

- One same-kit team improved; the other regressed slightly. Same-kit teammate disambiguation
  remains unresolved, as the brief said it was.

### F-V4-3: uncertainty inflation

V4 records an `IDENTITY_UNCERTAIN` interval on every preserved crossing it could not verify.
Frame-level share of labelled player observations not certain:

| clip | legacy | V4 |
|---|---|---|
| Tokyo singles | 0.000 | 0.264 |
| video5 singles | 0.000 | 0.080 |
| junior doubles | 0.000 | 0.025 |
| development | 0.397 | 0.492 |
| consumed test | 0.320 | 0.561 |

- Tokyo is 300 frames with a camera cut at ~f226. Two of its four crossings had windows too
  short to hold a crop (9 frames), so 109 of ~600 player frames are flagged.
- The flags are honest: nothing could be measured there. But a consumer that reads
  `canonical_state` sees far more uncertainty under V4, at no gain in IDF1 on those clips.

### F-V4-4: player-count errors V4 inherits from legacy

| clip | expected | legacy | V4 |
|---|---|---|---|
| development (highlights compilation) | 4 | 8 | 8 |
| consumed validation (compilation) | 4 | 8 | 8 |
| video5 (singles) | 2 | 3 | 3 |

- These come from identity fragmentation across edit cuts and from re-entries. V4 does not touch
  that path.
- `PLAYER_IDENTITY_ANOMALY` is raised on the doubles clips; nothing is merged to hide it.

### F-V4-5: temporal reassociation never fired

On development, regression and both consumed clips, no crossing had a short-window Δ in the
investigation band that the 300-frame window then confirmed:

- every band case was either strong at once,
- or unmeasurable,
- or not confirmed (2 dev continues, 2 validation continues: correctly not reassociated).

The pre-declared simplest-arm rule therefore shipped it OFF (F = G on every metric). It is
implemented and tested (test_v08), not evidenced on real footage.

### F-V4-6: on the new footage, identity is lost at camera cuts, not at crossings (largest effect)

Label-free, on 16,626 / 13,933 in-court observations (BENCHMARK section 7):

- Legacy and V4 both leave 85-93% of player observations without a confirmed participant id.
- The main reason is `AMBIGUOUS_MARGIN` (9,807 dev / 4,653 val observations). After each of
  the 12-13 cuts per 180 s, a returning tracklet fits two same-kit teammates about equally and is
  left unassigned.
- This is the cross-shot re-identification problem (same-kit teammates are not separable by
  colour here: shirt AUC 0.56).
- V4 by design does not touch it: it changes crossings within a shot.
- On broadcast highlights footage this, not the crossing rule, decides coverage. A
  production-ready identity layer needs a cut-robust appearance signal, such as an approved
  person-ReID model, before any crossing improvement matters there.

## 3. Speed peaks (brief section 21)

**Root cause of the near-limit peaks.**

- The impossible samples (> 12.42 m/s) were per-frame homography flips (88%), already INVALID.
- The near-limit VALID peaks (11.5-12.4 m/s) were court-fit jitter:
  - 37-46% of VALID steps are fit-dominated (the court fit moved more than the player's foot);
  - the high single steps are isolated one-frame spikes.
- One track had a single-step p95 of 8.75 m/s and a two-step sustained maximum of 3.76 m/s.

**What changed.** Validated records compute mean / median / p95 / peak on the two-step
sustained series of player-dominated VALID steps. Published peaks are now 3.4-10.8 m/s.

**Not declared valid.**

- A sustained 10.8 m/s (Player 1, development clip) is still well above typical badminton
  court movement.
- Two consecutive player-dominated steps can still both be wrong (detector foot-point jitter is
  not fit jitter).
- The peaks are measured, below the human sprint record, and unvalidated against any
  ground-truth speed.

## 4. Defects found and fixed in this phase

| defect | effect | fix | protection |
|---|---|---|---|
| sustained peak next to single-step quantiles | p95 8.75 > peak 3.76: record invariant raised, the published analyses could not be re-resolved | all four speed statistics on one series | test_v27 |
| AI Coach identity answer said "identity scope is LOCAL_TRACK" | false for every resolved analysis (records say PERSISTENT_PLAYER) | text corrected, live re-check | v4_live_verification.json |
| benchmark ingest manager defaulted to legacy | legacy forces lower_body off, so the V3 / V4 forks silently had no lower-body channel | `INGEST_CFG` names its mode | v3_rejected reproduces every stored V3 resolution |
| a second `candidate` key in DEFAULTS | replaced the tracklet-classification section | V4 section named `v4` | merge_config refuses unknown keys |
| the V3 calibration script still said `MODE_CANDIDATE` | a re-run would calibrate V4 labelled as V3 | `MODE_V3` + documented amendment | test_h23 |
| verification script looked for `shot_features` at the record top level | its "0 withheld" was vacuous | reads `experimental_analytics.shot_features` (2 withheld, 0 leaks; the crash frame 21413 is one) | verification record |
| `video_analysis_service._movement` crashed on records without `frame_index` (TypeError) | a regression from the identity hardening phase (it routed movement through the kinematic validator, which needs a clock); `test_video_analysis_workflow` test_15 had failed since then | a missing frame index falls back to the record's position; a stream with no timestamps gets measured position-to-position distance flagged `NOT_APPLIED_NO_TIMESTAMPS` (never claimed as validated) | the existing test_15, unchanged (34/34) |
| validation clip crashed at 713.8 s (154 s of 180) | an incomplete benchmark clip | shot features withheld when the EMITTING frame's court is invalid (no frozen contract changed); reprocessed 5,400 / 5,400 frames, first 4,613 identical to the first run | `heldout_compilation_560_full.verification.json` VERIFIED |

## 5. What would move V4 (not done: it needs data first)

1. **Evidence coverage at crossings** (F-V4-1):
   - denser crop sampling around encounter groups;
   - partial-occlusion crops (lower body when the torso is covered).
   This changes the video pass, needs a new freeze, and must be evaluated on the new human
   ground truth, not on the clips analysed here.
2. **A validated person-ReID model** (brief section 16): the one channel that is not
   kit-limited. None is approved.
3. **Human labels** on the new footage (dev / val / test packets are prepared). Every gate about
   accuracy waits on them.
