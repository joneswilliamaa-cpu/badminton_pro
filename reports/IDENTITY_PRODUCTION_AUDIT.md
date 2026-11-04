# PERSISTENT PLAYER IDENTITY — PRODUCTION AUDIT

**Audit date:** 2026-10-08 · **READ-ONLY**
**Production mode verified:** `config/player_identity.yaml` → `player_identity.mode: legacy` — **UNCHANGED BY THIS AUDIT**

---

## 1. Direct answers

| Question | Answer | Evidence |
|---|---|---|
| What does production use? | **`legacy`** = BASELINE v1 | `config/player_identity.yaml` `mode: legacy`; `src/identity/player_identity.py:209` `DEFAULTS["mode"] = MODE_LEGACY`; `identity_version` property `:1048` maps `MODE_LEGACY → "v1"` |
| Is V6 reachable in production? | **NO** | `mode: legacy`; V6 requires `mode: v6`, opt-in only |
| Is V6-P / TrackPurity reachable? | **NO** | `MODE_V6P = "v6_production"` `:123`; comment: *"This is the production CANDIDATE. Opt-in only; production stays legacy."* The `v6_production:` config section *"is read only by mode v6_production"* |
| Is cross-cut ReID enabled? | **NO** | `v5.cross_cut_reid.enabled: false`, `provider: none` |
| Is jersey OCR enabled? | **NO** | `ocr: false`; `v6.jersey.enabled: false`, `provider: none`; `v6.reid.enabled: false` |
| Is a trained person-ReID approved? | **NO** | `reid: false` — *"ImageNet AUC 0.57-0.59 on dev teammates"*; `config/reid_models.json` |
| Is `mode: production` reachable? | **NO** | refused unless `outputs/player_identity_benchmark/PRODUCTION_READINESS.json` says `PRODUCTION_READY` with **every** gate PASS. It currently says **`NOT_READY_FOR_PRODUCTION`** |
| Is track identity ever overwritten downstream? | **NO** | raw per-track records are **preserved** as `track_players`; the `.jsonl` keeps `local_track_id` untouched |
| **Is persistent identity production-ready?** | **NO — the repository's own gate says so** | `final_status: "NOT_READY_FOR_PRODUCTION"` |

---

## 2. The readiness gate — the repository's own verdict

`outputs/player_identity_benchmark/PRODUCTION_READINESS.json`, evaluated 2026-10-08T06:57:01:

```
final_status:  "NOT_READY_FOR_PRODUCTION"
rule:          "PRODUCTION_READY only if all 33 mandatory gates are PASS;
                BLOCKED and NOT_EVALUATED are not PASS; nothing is relaxed to reach it"
status_counts: PASS 23 · FAIL 4 · BLOCKED 5 · NOT_EVALUATED 1
labels:        "MODEL_MADE"
selection:     status "NO_ADMISSIBLE_ARM", selected null
production_mode: "legacy"
hashes.ground_truth: null
```

### The 10 gates that do not pass

| Gate | Status | Why |
|---|---|---|
| 07 camera_cut_recovery_improves_materially | **FAIL** | pre-declared gate PG10: `v4_dev_compilation_120` unconfirmed **0.9276 vs V5.1 0.9688**, needed ≤ −0.05. Coverage half passed widely (0.2981 vs 0.0644, Δ 0.2337 vs 0.10 required) |
| 08 coverage_improves_materially_over_V5_1 | **FAIL** | same PG10 second condition, **misses by 0.009** |
| 11 false_splits_acceptable | **FAIL** | `heldout_compilation_560`: candidate **1** vs V5.1 **0** |
| 12 fragmentation_acceptable | **FAIL** | `heldout_compilation_560`: fragmentation **1** vs V5.1 **0** (tracklet sub-gate PASSED; 0 splits made — purity splitting ships off) |
| 21 two_human_reviewers | **BLOCKED** | **1 active reviewer, 0 with identity scope**. And worse than staffing — see F-ANN-1 below |
| 22 frozen_human_ground_truth | **BLOCKED** | `FROZEN_HUMAN_PLAYER_IDENTITY.json` **`exists: false`**, `sha256: null`, `labels_in_use: "MODEL_MADE"` |
| 24 model_approval_obtained | **BLOCKED** | both providers `LICENCE_VERIFIED_NOT_APPROVED`, `approved_by: null`, `approved_for_identity: false` |
| 25 annotation_system_blind_and_reliable | **BLOCKED** | **F-ANN-1** (below) |
| 32 final_test_passes | **BLOCKED** | `preregistration_exists: false`, `final_results_exist: false`, `NO_ADMISSIBLE_ARM`. Final clip `v4_test_compilation_900` **NOT read** (good — it is uncontaminated) |
| 33 no_tuning_after_final_test | **NOT_EVALUATED** | depends on gate 32 |

### F-ANN-1 — the blind-review defect (answers audit §9 directly)

Gate 25 evidence, verbatim:

> blindness: **NOT SATISFIED (F-ANN-1)**: the store is **last-write-wins across reviewers**
> and the app shows **everyone's labels as "Your labels so far"**. `annotation.py` /
> `common.py` are the frozen contract, so this cannot be fixed inside this phase

Gate 21 adds:

> **worse_than_staffing**: F-ANN-1: the annotation store keeps the **latest record per event
> ACROSS reviewers** and shows everyone's labels as "Your labels so far", so **a second
> reviewer would not be independent**.

Against the audit's §9 requirements:

| Requirement | Status |
|---|---|
| Reviewer A cannot see Reviewer B | **FAIL** — shows everyone's labels as "Your labels so far" |
| Reviewer B cannot see Reviewer A | **FAIL** — same |
| Neither sees model predictions | partially — `src/components/player_identity_appearance` etc. are not surfaced, but not verified for this app |
| Immutable submissions | **FAIL** — last-write-wins |
| Independent sessions | **FAIL** |
| Adjudication / final freeze | **ABSENT** — no frozen file |
| SHA256 ground-truth hash | **ABSENT** — `hashes.ground_truth: null` |
| No last-write-wins | **FAIL — last-write-wins is present** |

The annotation reliability tests pass (9 passed, 0 failed) and the contract files are
sha256-pinned (`annotation.py` `33b00580…`, `common.py` `d345e998…`), so the *mechanism* is
stable. It is the *protocol* that is not blind.

**Verdict for audit §9: `GROUND_TRUTH_NOT_READY`.** Identity is **not validated**. All
reported identity numbers are scored against **`MODEL_MADE`** labels.

---

## 3. Measured identity numbers — and what they are scored against

These come from `PRODUCTION_READINESS.json`, comparing the **V6-P candidate** to the
**V5.1 baseline**. **Neither is production.** Production is `legacy` = v1, for which the
readiness record publishes **no per-clip IDF1 at all**.

### Per-clip IDF1 (candidate vs V5.1), gates 15 & 16

| Clip | Format | IDF1 candidate | IDF1 V5.1 | Participants |
|---|---|---|---|---|
| `video5_s0` | singles | **0.8618** | 0.8618 | 3 / 3 |
| `upload_0e46ae10d1` | singles | **0.9949** | 0.9949 | 2 / 2 |
| `upload_85833c4c32` | doubles (DEV) | **0.4089** | 0.4089 | 7 / 7 |
| `heldout_compilation_560` | doubles | **0.4541** | 0.1210 | 4 / 4 |
| `heldout_ashith_1000` | doubles | **0.9967** | 0.9967 | 4 / 4 |
| `upload_acde4ff912` | doubles | **1.0000** | 1.0000 | 4 / 4 |

**Doubles IDF1 spans 0.4089 → 1.0000.** On the development doubles clip it is **0.41**, and
on a held-out compilation **0.45**. That is the honest headline for doubles identity.

### Precision / recall (gates 09, 10)

| Clip | Precision | Recall |
|---|---|---|
| `upload_85833c4c32` | **0.6183** | **0.3054** |
| `heldout_compilation_560` | 0.9886 | 0.2947 (V5.1 0.0644) |
| `heldout_ashith_1000` | 1.0000 | 0.9934 |
| `video5_s0` | 0.9172 | 0.8126 |
| `upload_acde4ff912` | 1.0000 | 1.0000 |
| `upload_0e46ae10d1` | 1.0000 | 0.9899 |

On the dev doubles clip, **recall is 0.31 and precision 0.62** — i.e. two thirds of
observations are not attributed to the right persistent player, and nearly 40 % of the
attributions that *are* made are wrong.

### False merges — the asymmetry is respected

| Gate | Result |
|---|---|
| 05 cross-team false merges | **0 on every labelled clip**, and 0 cross-team WRONG links |
| 06 same-team false merges | `upload_85833c4c32`: **4** (= V5.1's 4, so "within limit" because *"no approved limit exists, so the baseline is the limit"*); 0 on all five other clips |
| 04 F-V5-1 (same-kit teammate swaps across cuts) | **0 wrong same-team cross-cut links, 0 cut false merges** on every clip |
| 14 background false players | **0** on every clip |
| 11 false splits | 3 / 1 / 0 / 1 / 0 / 0 (FAIL on compilation: 1 vs 0) |

**The false-merge-over-false-split trade is implemented correctly.** Cross-team merges are
zero everywhere. Four same-team merges persist on the development doubles clip and are
accepted only because no approved limit exists. The config states the principle explicitly:
`gallery.drift_action: refuse` — *"a join the kit contradicts is not made"*; `swap.unverifiable:
uncertain` — and notes that on held-out clips *"this policy is the main coverage loss"*,
which is the correct direction to lose.

### TrackPurity (gate 02) — measured, and measured to be weak

| Clip | recall | precision |
|---|---|---|
| `heldout_compilation_560` | 0.5000 | **0.2632** |
| `upload_85833c4c32` | 0.3571 | **0.1923** |
| `heldout_ashith_1000` | null | **0.0000** |
| `video5_s0` / `upload_acde4ff912` / `upload_0e46ae10d1` | null | null |

States: `TRACK_PURE` / `TRACK_SUSPECT` / `TRACK_IMPURE` / `TRACK_SEGMENTED` /
`TRACK_UNCERTAIN`. Voting channels: appearance, shorts, shins, shoes.

The design response to this weakness is explicitly recorded in `config/player_identity.yaml`
and is the right one:

> Measured: splitting cannot be afforded here. At the best precision observed (**0.385**) it
> makes **8 spurious cuts to catch 5 of 30 real changes**, and reaching recall 0.73 costs
> **158 spurious cuts** on a clip with 25 tracks. So purity **SCORES and withholds
> privileges** instead of cutting.

Hence `purity.split: false`, and 0 splits are made.

### Which purity gate does what — measured, not assumed

`outputs/player_identity_benchmark/production_attribution.json`, all three labelled clips:

| Gate | Measured effect | Shipped |
|---|---|---|
| `purity_gates_gallery` | **the ONLY source of every round-1 regression** | **OFF** |
| `purity_gates_naming` | no measured effect on any metric | **ON** |
| `purity_gates_exclusion` | no measured effect on any metric | **ON** |

`P0_no_gallery` came out **byte-identical to V5.1**; `P0_no_naming` and `P0_no_exclusion`
came out **byte-identical to `P0_all_gates`**. Naming + exclusion are what contains F-V6-1.

### F-V6-1 containment (gate 03) — PASS

| | V6-P candidate | V6-D (for comparison) |
|---|---|---|
| chain | `C15.P63` | `C15.P63` |
| purity state | `TRACK_SUSPECT` (score 0.822) | `null` |
| decision | `TEMPORAL_CONFIRMATION_FAILED` | `CROSS_CUT_CONFIRMED` |
| player_id | P52 | **P1** |
| canonical state | — | **CONFIRMED_PLAYER** |
| may_name_player | **false** | — |
| may_anchor_exclusion | **false** | — |
| confirmed to a player | **no** | **yes** |

So the impure chain that contained **two people** was confirmed to a player under V6, and is
**not** confirmed under V6-P. *"containment_not_cure: the chain is not split; splitting is not
affordable."*

### Identity cost (gates 17-20) — all PASS

| Clip | V4 ms | candidate ms | ratio | FPS drop | peak RSS | torch imported |
|---|---|---|---|---|---|---|
| `upload_0e46ae10d1` | 3.847 | 4.236 | 1.101 | 0.08 % | 127.0 MB | **false** |
| `upload_85833c4c32` | 2.301 | 2.766 | 1.202 | 0.067 % | 179.7 MB | **false** |
| `upload_acde4ff912` | 3.117 | 4.719 | 1.514 | 0.361 % | 130.0 MB | **false** |

Identity is **0.06–0.09 ms/frame** in the pipeline manifest — negligible against a 310 ms
frame. OCR reads 0, OCR seconds 0.0 (both sources off).

Recorded for contrast: **V6 spent 234.1 s of OCR on `upload_85833c4c32` = 92.4 % of its
identity pass, for 0 resolutions.** The embedding arm is measured at 1.70–6.05× V4, FPS drop
up to 3.4 %, ~1 GB RSS — *"and it scores worse, so it is not the candidate."*

### Determinism (gate 30) — PASS

119 comparisons across every earlier mode and arm, `all_identical: true`, `differences: []`,
comparing `track_id, segment_id, start_frame, end_frame, player_id, canonical_state, method,
reason`.

---

## 4. The ID vocabulary — verified separate

Gate 01 PASS, with the published five-field contract:

```
Resolution.event_contract:
    track_id, track_segment_id, player_id, player_identity_confidence, identity_state
    (+ purity when present)
event_identity keeps its frozen four keys
```

Independently confirmed by me:

| Id | Where it lives | Mutated downstream? |
|---|---|---|
| `detection_id` | frame-local; `racket_detection_id` indexes **this frame's** `rackets` array and *"is meaningless anywhere else"* | no |
| `local_track_id` | the only player id in the `.jsonl`; duplicate within a frame is a schema error | **no — never rewritten** |
| `track_segment_id` | one `track_map` row per **SEGMENT** `(track_id, start_frame, end_frame)` | no |
| `player_id` | only in `result["players"]` / `result["player_identity"]`, produced by the post-pass | no |
| `global_player_id` | **always `null`**; `S.validate` hard-fails a non-null value | n/a |
| `analytics_player_id` | clip-scoped; a cross-video record raises `AnalyticsScopeError`, deliberately **not** `_guard`-ed | no |

The post-pass **copies** rather than overwrites: `src/components/player_identity.py` imports
`copy`, writes persistent participants to `players`, and keeps the previous per-track records
*"untouched for debugging"* as `track_players`.

**No case was found of `track_id` being used as a `player_id`.**

### One real coupling risk

The identity post-pass **does not rewrite the `.jsonl`**. So:

- `outputs/analysis/<session>.jsonl` → per-frame `local_track_id` (raw tracker)
- `outputs/analysis/<session>.json` → `players[]` keyed by persistent `player_id`

Any consumer reading the `.jsonl` directly sees tracker ids; any consumer reading the result
doc sees persistent ids. `streamlit_app/services/contact_stroke_service.py` reads the
**`.jsonl`** and therefore works in **court-half / track space**, which is why
`dashboard/views/performance.py` must say *"Per-half totals… covers everyone who played on
that half."* The two id spaces are reconciled by convention, not by a shared key. Classified
**P2**.

---

## 5. `legacy` — what production actually runs

`src/identity/player_identity.py:630`:

```python
if out["mode"] == MODE_LEGACY:
    for k, v in LEGACY_FORCED.items():
        ...
```

`legacy` **forces** the v1 parameter set regardless of what the later sections say, and the
config states it was *"verified identical track_map on the dev clip"* to BASELINE v1. So the
v4 / v5 / v5_1 / v6 / v6_production blocks in `config/player_identity.yaml` are **inert in
production** — they are configuration for opt-in modes.

Active v1 evidence channels in production:

| Channel | On? | Weight | Note |
|---|---|---|---|
| court geometry | yes | 1.0 | the decisive channel |
| motion | yes | 1.0 | |
| pose | yes | 0.5 | scaled by pose quality per pair; **pre-declared prior — the dev corpus has no pose** |
| appearance | yes | 1.0 | **HSV torso histogram, NOT a learned ReID**; decides only RE-IDENTIFICATION, vetoes geometric joins |
| lower body | yes | 0.0 | *measured only* — dev grid {0,.25,.5,1} showed no effect |
| history | yes | 0.5 | |
| temporal | gate only | 0.0 | *"gap length is anti-predictive (AUC 0.244)"* |
| tracklet continuity | measured only | 0.0 | *"tracker continuity across a cut is not identity"* |
| OCR | **no** | 0.0 | badminton kit mostly unnumbered |
| ReID | **no** | — | no approved model |

Decision thresholds: `min_identity_confidence 0.55`, `ambiguity_margin 0.20`,
`conflict_floor 0.15`, `long_gap_seconds 3.0` (+0.10 confidence),
`cross_scene_requires_appearance: true`, `min_cross_scene_appearance 0.80`.
Stitching: `max_gap_seconds 10.0`, `max_reid_gap_seconds 60.0` (*"never indefinite"*),
`max_speed_mps 8.0`, `position_slack_m 1.5`.

### How configuration D was selected — and the limitation that follows

> Association/decision values: configuration D selected on the **DEVELOPMENT videos only**
> (video1 + video2 of the frozen identity corpus) by a rule fixed before the search: **zero
> false merges** on the dev DIFFERENT_PLAYER episodes, then maximum SAME_PLAYER recall
> (**4/8 at 0 false merges**; 45 anchor identities over six 2-minute segments vs 219 for
> motion+court).

So the production operating point was chosen on **two videos**, achieving **4 of 8
SAME_PLAYER recall** at zero false merges. That is a defensible rule and a very small corpus.

### Appearance v2/v3 history — negative results retained

- v1 embedded the full-width torso band. On the held-out dashboard reproduction (green
  court) pink / light-blue / navy kits scored **0.84–0.87 against each other**, no impure
  track was split, and stitching **merged different players**: **IDF1 0.335, 4 false
  merges** — retained in `benchmark_results_v1_FAILED.json`.
- v2 crops the shoulder-hip rectangle from pose (else box core). Thresholds from the dev
  corpus with that crop: within-track null p1 = 0.59 → split below 0.60; dev SAME ≥ 0.84
  (one outlier) → cross-scene re-identification ≥ 0.80.
- V3 hardening **FAILED its final test**: IDF1 **0.264 vs 0.810**, Tokyo singles **0.214 vs
  0.995**. Kept only as `v3_rejected` for reproduction.

Keeping a failed arm's numbers in the repository is good practice and is noted as such.

### Gallery contamination / drift — implemented

| Control | Setting | Implemented |
|---|---|---|
| drift action | `refuse` — *"a join the kit contradicts is not made (v1: made and flagged)"* | yes |
| trusted min confidence | 0.70 | yes |
| contamination margin | 0.02 | yes |
| V5.1 `update_only_confirmed` | true — never from pending/uncertain/conflict | yes (inert in legacy) |
| V5.1 `no_update_from_exclusion` | true | yes (inert) |
| V5.1 `post_cut_update_delay` | 15 frames never enter a gallery | yes (inert) |
| purity gating of gallery writes | **measured harmful, shipped OFF** | yes |

### Track purity in legacy

`purity.*` is read in v1: `detect_scene_cuts_in_pixels: true`,
`appearance_split_similarity 0.60`, `occlusion_iou 0.50`, `kinematic_split: true`
(`kinematic_jump_box_heights 0.9`, `max_gap_frames 2`). Dev measurement:
GT-continuous max 0.75 box heights / 2 frames; hijack 1.01–1.05 — so the 0.9 threshold sits
in the measured gap. The full `TrackPurityAnalyzer` (5 states, 4 voting channels) is **V6-P
only**.

### New-player behaviour

- `candidate.min_duration_seconds 0.5`, `min_valid_observations 10`
- `confirm_duration_seconds 2.0`, `confirm_valid_observations 45`
- `match_mode: auto` (declared metadata wins); `singles = 2`, `doubles = 4`, `auto = unconstrained`
- In V5.1 (inert in legacy) `unmatched_policy: PENDING_IF_RESEMBLES_KNOWN` — roster full and
  resembles a known player → pending, **not a new player**

**Production (legacy) does not have the V5.1 roster protection**, so on a long broadcast a
legacy run can accumulate provisional identities. Observed: `upload_85833c4c32` yields **7
participants on a doubles clip** (true answer 4). Classified **P1**.

---

## 6. Answers to the audit's specific identity questions

| Question | Answer |
|---|---|
| Identity score components | court, motion, pose(×quality), appearance(HSV), history. Weights above |
| Uncertainty exposed? | **Yes** — `identity_state`, `player_identity_confidence`, `IDENTITY_UNCERTAIN` interval, `identity_certainty` added to published records; AI Coach gate 29 PASS: states `CONFIRMED_PERSISTENT_PLAYER` / `PERSISTENT_PLAYER_IDENTITY_PARTLY_UNCERTAIN (+ % uncertain)` / `RAW_TRACK_ONLY`, with suffix *"the identity itself is NOT validated against human-verified ground truth"*, and **never receives a `player_id`** (`coach_context.FORBIDDEN_KEYS`, enforced by a serialised scan) |
| Same-team protection | V5.1 `same_kit` block (`kit_similarity 0.80`, `appearance_dominance_limit 0.3546`, `exclusion: true`, `guard_competitor: true`) — **inert in legacy**. Legacy relies on `cross_scene_requires_appearance` + `min_cross_scene_appearance 0.80`, which the config says *"cannot separate these shirts"* |
| False merge protection | strong — 0 cross-team merges everywhere; `drift_action: refuse` |
| False split behaviour | accepted as the safer error. Legacy: NO DECISION → **new identity** |
| Camera-cut recovery | **not in legacy.** Cross-shot identity is `enabled: false` with all three thresholds `null`. `across_shot_boundary.enabled: false` — *"Replays, crowd shots, graphics and close-ups all arrive as shot boundaries"* |
| Gallery contamination | guarded (above) |
| Identity drift | `profile_history 16`, `max_retained_identities 32`, `temporal_decay 0.0`; memory bounded after a measured 54,000-frame soak |
| Cross-match persistence | **NONE and structurally refused.** `global_player_id` always null; `merge_across_videos()` raises `IdentityClaimRefused(CROSS_VIDEO_MERGE_REFUSED)`; `identity_scope` rejects `CROSS_VIDEO_RECORD`; `pose_feature_service` declares `"identity_scope": "WITHIN_ONE_VIDEO"` |
| Singles | IDF1 0.8618 / 0.9949 |
| Doubles | IDF1 **0.4089 – 1.0000**; `upload_85833c4c32` P 0.6183 / R 0.3054, 7 participants for 4 players |
| Recommendation to relax thresholds for recall? | **NO.** Explicitly not recommended. The false-merge-first discipline is the strongest thing about this layer and recall must come from better evidence (approved ReID / legible jersey), not looser gates |

---

## 7. Classification

| Component | Class | Rationale |
|---|---|---|
| ID vocabulary separation | **A** | gate 01 PASS, 42 tests, verified independently |
| `legacy` (v1) — singles | **B** | IDF1 0.86–0.99 on two clips; selected on 2 dev videos; no human GT |
| `legacy` (v1) — doubles | **C** | IDF1 0.41–0.45 on dev + held-out compilation; 7 participants for 4 players |
| Within-video stable identity | **B** | court-gated, F1 0.875 vs 0.0 for the alternative |
| Cross-shot / cross-cut identity | **H** | NOT_MEASURED, zero positives in the corpus |
| Cross-video identity | **G / refused** | structurally refused — correct |
| V4 (`candidate`) | **C** | benchmarked, opt-in |
| V5 / V5.1 | **C** | benchmarked, opt-in |
| V6 | **D** | both evidence sources off; OCR cost 92.4 % for 0 resolutions |
| V6-P + TrackPurity | **C** | 23/33 gates PASS, 10 not passing, `NO_ADMISSIBLE_ARM` |
| V3 (`v3_rejected`) | **E** | failed; retained for reproduction |
| Appearance-identity component cluster | **G** | dead — test-only |
| Human validation infrastructure | **F** | F-ANN-1: last-write-wins, labels visible across reviewers |
| **Overall persistent identity** | **NOT PRODUCTION READY** | the repository's own gate: `NOT_READY_FOR_PRODUCTION` |

---

## 8. Identity blockers

| # | Blocker | Rank |
|---|---|---|
| I-1 | **No human ground truth.** `FROZEN_HUMAN_PLAYER_IDENTITY.json` does not exist; `ground_truth_hash: null`; every number scored against `MODEL_MADE` labels | **P0** |
| I-2 | **Blind review is not blind (F-ANN-1).** Last-write-wins across reviewers; everyone's labels shown as "Your labels so far"; a second reviewer would not be independent. Frozen contract, cannot be fixed in-phase | **P0** |
| I-3 | **1 active reviewer, 0 with identity scope** | **P0** |
| I-4 | `config/player_identity.yaml` and the entire `src/identity/` tree are **untracked in git** — no rollback point for the production identity configuration | **P0** |
| I-5 | **Doubles identity is weak**: IDF1 0.41 (dev) / 0.45 (held-out), recall 0.31, precision 0.62, 7 participants for 4 players | **P1** |
| I-6 | **4 same-team false merges persist** on the dev doubles clip, accepted only because *"no approved limit exists"* | **P1** |
| I-7 | **No camera-cut recovery in production.** A broadcast fragments into many identities; cross-shot thresholds are `null` because the corpus has **zero** SAME_PLAYER episodes | **P1** |
| I-8 | **TrackPurity precision 0.19–0.26, recall 0.36–0.50**, and splitting is measured unaffordable (158 spurious cuts for recall 0.73) | **P1** |
| I-9 | Production operating point selected on **2 development videos**, 4/8 SAME_PLAYER recall | **P1** |
| I-10 | `.jsonl` (track ids) and result doc (player ids) are **two id spaces reconciled by convention**; the served stroke/contact service reads the `.jsonl` and works in court-half space | **P2** |
| I-11 | Final test clip `v4_test_compilation_900` **never read** — correct, but means no held-out identity number exists at all | **P2** |
| I-12 | Legacy lacks V5.1 roster protection (`PENDING_IF_RESEMBLES_KNOWN`), so provisional identities can accumulate on long footage | **P2** |

---

## 9. What the identity layer gets right

- **`track_id` is never a `player_id`.** A player is a set of tracklet **segments**. This is
  the correct abstraction and it is enforced by tests and a published contract.
- **False merge is treated as worse than false split**, consistently, in every gate and
  every default. Zero cross-team merges on every labelled clip.
- **Every threshold names the split it was selected on**, and dev-only selections say so.
- **Failed arms are retained with their numbers** (V3's IDF1 0.264, appearance v1's 4 false
  merges) rather than deleted.
- **`mode: production` is machine-refused** unless the readiness record passes every gate —
  the gate cannot be talked around.
- **Which gate caused which effect was measured**, not assumed, with byte-identical
  comparison arms.
- **Cross-video identity is refused by raising**, not merely absent.
- **The AI Coach cannot receive a `player_id`** and must state identity certainty plus the
  fact that identity is not human-validated.
- **Memory boundedness was measured and the first claim was retracted** — a 630-frame claim
  did not hold at 54,000 frames, and the fix is recorded with before/after numbers.

---

*End of identity audit.*
