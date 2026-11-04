# Player identity: production architecture

The design the production candidate implements. Every claim about the current stack is
sourced in `PLAYER_IDENTITY_PRODUCTION_AUDIT.md`; every threshold below is declared here,
with its evidence, **before** the benchmark runs.

- **Version name:** `v6_production` (`player_identity.mode`). `legacy`, `candidate` (V4),
  `v3_rejected`, `v5`, `v5_1` and `v6` are untouched and must reproduce byte-identically.
- **Production mode stays `legacy`.** This document does not migrate anything.

---

## 1. Design principle, made operational

```
CORRECTNESS  >  SAFETY  >  COVERAGE
```

A false merge credits one player's strokes and movement to another; a false split only
fragments them. So the system is allowed to *lose* coverage to avoid a merge, and is never
allowed to gain coverage by guessing.

The principle is enforced by one mechanism, used everywhere: **a unit the system cannot vouch
for keeps its identity but loses its privileges.** It is still tracked, still attributed, still
counted — but it may not teach the system anything. Concretely it may not write a gallery
sample, may not give a player a name, and may not anchor another chain's decision.

This is the difference between lowering confidence (safe) and deleting data (metric gaming,
forbidden by section 40).

### Allowed identity states

`CONFIRMED_PLAYER`, `IDENTITY_UNCERTAIN`, `IDENTITY_CONFLICT`, `RECOVERY_PENDING`,
`NEW_TRACK_CANDIDATE`, `OFF_COURT_PERSON` — already the `CANONICAL_STATES` vocabulary in
`src/identity/player_identity.py`, reached through `Resolution.canonical_state`. There is no
code path from "best guess" to `CONFIRMED_PLAYER`: promotion requires global assignment,
temporal consistency, a score above threshold, a margin over the runner-up, no unresolved
conflict, and — new in this version — a sufficiently pure segment.

---

## 2. The identity contract

Four ids, strictly separated. Three already exist; the fourth is already computed and is now
published.

| id | definition | representation |
|---|---|---|
| `detection_id` | one detector observation | not materialised; no id survives its frame |
| `track_id` | one ByteTrack trajectory | `int`, from `players[].local_track_id` |
| `track_segment_id` | an identity-consistent segment of a tracker track | `"T{track_id}.{seg}"` — the existing `Tracklet.id` |
| `player_id` | a persistent semantic player within one video | `"P1"`, `"P2"`, … |

**Rules.** `track_id` is never used as `player_id`. One `track_map` row per segment, never per
track. The segments of one track are contiguous, non-overlapping and ordered — an invariant
`Resolution.entry`'s bisect depends on, and which the purity pass must preserve.

**Change in this version:** `track_segment_id` becomes the fifth key of the downstream
contract (`Resolution.event_identity`). Additive only — the existing four keys keep their
names and meanings, because the contract's own docstring records that consumers depend on the
shape.

---

## 3. Track purity: a first-class component

### 3.1 Why it scores rather than splits

The audit measured 44 labelled identity changes inside raw tracks on the two development
clips, 39 of them between same-kit teammates. It also measured what a change-point detector
can do about them:

- The signals `build_tracklets` splits on today are at or below chance for this failure
  (`jump_h` AUC 0.449). Structural, not tunable: a tracker swaps people when they are close
  together and slow, which is when the foot point does not jump.
- The signals that *do* separate it are local appearance comparisons (`low_cos` AUC 0.910 /
  0.959, `app_cos` 0.860 / 0.935).
- But the base rate defeats splitting: 30 positives against ~8,700 scorable negatives. Taking
  the **best** window form measured (§3.5, a 45-frame window) rather than the weakest, the
  best precision anywhere in the sweep is 0.385 — 8 spurious cuts to catch 5 of 30 changes —
  and reaching recall 0.73 costs 158 spurious cuts on a clip with 25 raw tracks. That is the
  fragmentation section 8 of the brief forbids.
- And recall can never be complete: one of the two swaps on the chain that caused F-V6-1 has
  **no appearance evidence at all** in either window.

So splitting is available but **off by default**, and purity earns its place by scoring and by
withholding privileges — which costs no fragmentation and is unaffected by the base rate.

### 3.2 `TrackPurityAnalyzer`

`src/identity/track_purity.py`. Interface exactly as section 5 of the brief specifies:

| call | returns |
|---|---|
| `analyze(track)` | the purity report for one raw track |
| `detect_change_points(track)` | candidate boundaries with their evidence |
| `segment(track)` | the pieces, when splitting is enabled |
| `confidence(segment)` | purity score ∈ [0, 1] |
| `evidence(segment)` | the per-channel evidence behind that score |

Report per unit: `track_id`, `track_segment_id`, `start_frame`, `end_frame`, `purity_score`,
`purity_state`, `evidence`.

### 3.3 States

| state | meaning |
|---|---|
| `TRACK_PURE` | enough channels measured, no corroborated interior discontinuity |
| `TRACK_SUSPECT` | a corroborated discontinuity below the suspect threshold, not strong enough to call impure |
| `TRACK_IMPURE` | a strong, corroborated, temporally persistent discontinuity |
| `TRACK_SEGMENTED` | this unit is one piece of a track the analyzer actually cut |
| `TRACK_UNCERTAIN` | purity could not be measured (too few measured channels or samples) |

`TRACK_UNCERTAIN` is not a rounding of `TRACK_PURE`. Treating unmeasurable purity as purity is
exactly what produced F-V6-1, where the first swap was invisible to every appearance channel.

### 3.4 Change-point evidence

Multi-signal, per section 7, comparing a window of real observations before a boundary against
the same number after:

shirt appearance · shorts · shins · shoes · pose proportions · box-height ratio · facing ·
occlusion coverage · image foot jump · court jump · frame gap

Rules, all from the audit:

- **A channel with no sample does not vote.** Missing evidence is never evidence of a change.
- **Corroboration is required**: at least `min_votes` channels must agree, and at least
  `min_measured_channels` must be measured at all; below that the verdict is
  `TRACK_UNCERTAIN`, not `TRACK_PURE`.
- **Temporal persistence is required** (section 7): the condition must hold across
  `persistence` adjacent boundaries. One noisy frame never splits or condemns a track.
- The kinematic signals are recorded but carry **no** vote weight for this decision — they are
  at or below chance for it. They are kept in the evidence record because they are decisive for
  the *teleport* failure, which `build_tracklets` already handles.

### 3.5 Declared thresholds, and where each number comes from

The window form was measured before the thresholds were set, because the two are not
independent. An 8-**observation** window holds a median of ~1 appearance sample per side —
appearance is embedded every 0.2 s — so its channel mean is essentially one crop and the
comparison is noisy. A 45-**frame** window holds a median of 4. Trading a little AUC for much
less variance improves what actually matters:

| at threshold 0.80, 2 votes | 8-observation window | 45-frame window |
|---|---|---|
| compilation: splits / found / spurious | 339 / 21 of 30 / 318 | **70 / 14 of 30 / 56** |
| compilation: precision | 0.062 | **0.200** |
| `upload_85833c4c32`: precision | 0.072 | **0.174** |

| parameter | value | justification |
|---|---|---|
| `window_frames` | 45 | a window is a time span, not an observation count: 4 appearance samples per side against ~1, and 3× the precision at the same threshold |
| `min_samples_per_side` | 2 | one crop per side is a single-crop comparison masquerading as a mean |
| `stride` | 3 | a real discontinuity fires a run of adjacent boundaries, so every boundary need not be tested |
| `suspect_similarity` | 0.80 | the best-**recall** operating point whose marking cost is acceptable (2 votes: 70 marked spans on the compilation, 14 of 30 changes) |
| `impure_similarity` | 0.70 | the best-**precision** point on **both** development clips (0.385 and 0.294 at 2 votes) |
| `min_votes` | 2 | corroboration across channels; 1 vote roughly triples the spurious count at every threshold |
| `min_measured_channels` | 2 | below this, purity is `TRACK_UNCERTAIN` |
| `persistence` | 2 | section 7: never act on a single boundary |
| `split` | **false** | even at the best precision measured (0.385) splitting makes 8 spurious cuts to catch 5 of 30. Available as an ablation arm, not a default |

The two tiers differ in **action**, not only in severity: both withhold privileges, and only an
`IMPURE` run may ever cut a track — and only when `split` is turned on.

These are declared, not fitted. Note also that the analyzer is **stricter** than the sweep
that produced these numbers: it tests every third boundary and requires two adjacent firing
candidates, so it marks less than the table above. The analyzer's own precision and recall are
measured in `PLAYER_IDENTITY_TRACK_PURITY.md`; the sweep is the design basis, not the result.

### 3.6 The privilege matrix — the actual safety mechanism

| purity state | counted in analytics | may write a gallery | may NAME a player (jersey) | may ANCHOR a same-kit exclusion |
|---|---|---|---|---|
| `TRACK_PURE` | yes | yes | yes | yes |
| `TRACK_SEGMENTED` | yes | yes | yes | yes |
| `TRACK_SUSPECT` | yes, with certainty lowered over the suspect span | **no** | **no** | **no** |
| `TRACK_IMPURE` | yes, as `IDENTITY_UNCERTAIN` | **no** | **no** | **no** |
| `TRACK_UNCERTAIN` | yes | yes | **no** | **no** |

**The asymmetry on the last row is deliberate, and it was corrected after measurement.** The
first draft of this matrix gave `TRACK_UNCERTAIN` the same consequences as `TRACK_IMPURE` for
all three privileges. The first purity benchmark showed what that costs: on `video5_s0` **every
one of 505 boundaries is unmeasurable** (too few appearance samples per window) and all 9
tracks come back `TRACK_UNCERTAIN`, yet that clip's identity currently scores IDF1 0.862.
Starving its gallery would be a regression caused by *missing* evidence — the same mistake as
scoring an absent OCR read as a mismatch, which section 17 forbids.

The rule that replaces it:

- To **grant** a high-stakes privilege that propagates and cannot be undone — giving a player
  a name, or handing an identity over by elimination — purity must be **positively
  established**. Absence of evidence is not enough. This is the F-V6-1 lesson: that chain was
  never shown to be pure, it was merely never shown to be impure.
- To **remove** an already-guarded, incremental privilege — a gallery write, which must first
  pass V5's confidence, class and contamination checks and V5.1's exclusion, post-cut and
  closer-to-teammate refusals — **adverse evidence is required**.

**This is the F-V6-1 fix, at both the cause and the cascade.** Chain C15.P63's interior carries
a corroborated discontinuity at frame 20770 (`app_cos` 0.573, `shorts_cos` 0.688), so the chain
is `TRACK_SUSPECT`; a suspect chain may not name a player, so the correct-but-partial jersey
read cannot bind to the whole chain; and a suspect chain may not anchor an exclusion, so the
teammate chain is not handed the remaining identity by elimination. The outcome is uncertainty
on that chain, which is the correct answer under §1.

No coverage is deleted and no label is touched. The chain keeps whatever identity the
appearance and temporal evidence support on its own.

### 3.7 Segment safety

Per section 6, evidence from one segment must never reach another. The barrier is the purity
gate above plus the existing `_gallery_obs` exclusion of interval frames. A chain's jersey
keyframes are additionally **stratified over its span** and a name is accepted only if the
reads that produced it do not come from one part of a chain whose other parts disagree —
F-V6-1's proximate mechanism.

---

## 4. Stage contracts

Every stage: input, output, error behaviour, uncertainty state, provenance, metrics.

### 4.1 Person detection → ByteTrack → raw track

| | |
|---|---|
| input | frames |
| output | `players[]` per frame with `local_track_id`, `bbox`, `confidence`, `provenance`, `pose`, `court_position` |
| error | a frame with no detection is a frame with no players; never interpolated into existence |
| uncertainty | `provenance` distinguishes `detected` / `recovered` from coasted; `Obs.real` carries it |
| provenance | RF-DETR Medium `runs/person_medium_768/checkpoint_best_total.pth`; ByteTrack in the unified pipeline |
| metrics | detections/frame, tracks, track lengths |

Unchanged. This version reads finished frame records and never touches the tracker.

### 4.2 Track quality

| | |
|---|---|
| input | `self.tracks[track_id] -> [Obs]` |
| output | `Tracklet.features`: duration, valid/court observations, in-court fraction, mean detection confidence, `is_player` votes, foot-from-pose fraction, pose availability and quality, implausible-speed fraction, court-position spread, track stability |
| error | a feature that cannot be computed is `None`, never 0 |
| uncertainty | `in_court_fraction is None` when the court never validated |
| provenance | per-feature, from `Obs` fields that are themselves provenance-tagged |
| metrics | the feature distribution per class |

Exists (`classify`). Unchanged.

### 4.3 Track purity / segmentation — **new**

| | |
|---|---|
| input | one raw track's `[Obs]` (needs `app` / `low` / `pose_vec`, so it runs after the video pass) |
| output | purity report per unit: state, score ∈ [0,1], change points with per-channel evidence; optionally new segment boundaries |
| error | fewer than `min_measured_channels` measured → `TRACK_UNCERTAIN`; an exception in the analyzer degrades the whole pass to `TRACK_UNCERTAIN` and never fails the pipeline |
| uncertainty | `TRACK_SUSPECT` / `TRACK_UNCERTAIN` are first-class and gate privileges |
| provenance | every change point records which channels voted, which were missing, the window bounds and the thresholds in force |
| metrics | purity precision / recall against labelled within-track changes, splits made, spurious splits, missed changes, fragmentation, per-state counts, latency |

Runs between `build_tracklets()` and `stitch()`, for `mode: v6_production` only.

### 4.4 Track segments

Unchanged representation (`Tracklet`), plus `t.purity`. The contiguity and ordering invariant
is preserved whether or not splitting is enabled.

### 4.5 Player candidate filtering

| | |
|---|---|
| output | `TRACK_CANDIDATE` / `PLAYER_CANDIDATE` / `CONFIRMED_PLAYER` / `OFF_COURT_PERSON` / `UNCERTAIN` |
| error | no court evidence and no `is_player` vote → `UNCERTAIN`, never a player |
| uncertainty | its own class |
| metrics | class counts, background tracklets |

Exists. Section 9 and 10 are already honoured: the expected player count is a **checked and
reported constraint** (`PLAYER_IDENTITY_ANOMALY`, `PLAYER_COUNT_UNCERTAIN`), never enforced by
deleting or force-merging an identity, and neither 2 nor 4 is hard-coded.

### 4.6 Identity evidence extraction

| | |
|---|---|
| input | a chain, a persistent player's gallery |
| output | per component: `value`, `state` ∈ {`MEASURED`, `MISSING`, `UNAVAILABLE`}, and its provenance |
| components | temporal history · court context · motion · pose · body appearance · lower body · ReID · jersey name · jersey number |
| error | an estimator that does not exist → `UNAVAILABLE`; a channel with no sample → `MISSING`. **Never 0** |
| uncertainty | the weighted score renormalises over MEASURED components only, so a missing channel neither helps nor harms |
| provenance | component, channel sample counts, gallery sample ages, model id for ReID / OCR |
| metrics | per-component availability and measured rates |

Exists (`_score`). **New:** the purity gate from §3.6, and jersey keyframe stratification.

### 4.7 Global identity assignment

One-to-one over (track segments grouped into chains) × (persistent players), solved jointly —
`scipy.optimize.linear_sum_assignment` on a `n × (k + n)` matrix whose last `n` columns are
per-chain "not an existing player" reservations priced at `new_player_max_score`. No greedy
per-chain assignment anywhere. Exists; documented optimizer; unchanged.

### 4.8 Multi-frame confirmation

`confirm_frame` (doubling windows) plus V5.1's consecutive-window vote. A chain confirmed late
carries a `RECOVERY_PENDING` interval over the frames before its confirmation, so certainty is
lowered exactly where confirmation was missing. Exists; unchanged.

### 4.9 Identity gallery

Per player: shirt, shorts, shins, shoes, ReID samples, pose median, court half, last-seen time,
plus the jersey name. Writes are already restricted to a confirmed, confident, uncontaminated
chain, with no write from an exclusion, none from the frames right after a cut, and none from a
chain closer to a teammate than to itself.

**New:** no write from a `TRACK_SUSPECT`, `TRACK_IMPURE` or `TRACK_UNCERTAIN` unit (§3.6), and
a `gallery_version` counter in the provenance of every write so a drift can be attributed to
the write that caused it (sections 23, 24, 28).

### 4.10 Persistent player id → ownership → analytics → dashboard → coach

Unchanged in logic. Contract additions only:

- `Resolution.event_identity` gains `track_segment_id`.
- Stroke and rally ownership rows carry the five contract fields rather than an owner key
  alone; an uncertain or non-participant event remains **excluded and counted**, never
  attributed to a fallback.
- The debug overlay prints `P2 | T17 | S17.1 | 0.61 | UNCERTAIN` and the purity state.
- The AI Coach keeps receiving labels and prose only — `player_id` is on `FORBIDDEN_KEYS` and
  the block is asserted by an existing test. Identity uncertainty is already reported, and the
  "NOT validated against human-verified ground truth" sentence stays.

---

## 5. OCR policy

| section | rule | implementation |
|---|---|---|
| 18 | demand-driven | run only when a same-kit conflict exists, the cheaper evidence has not resolved it, **and** a read could still change the assignment. A chain already confidently resolved is never read |
| 19 | keyframe quality | visibility, height, sharpness, pose orientation (BACK first), occlusion; stratified over the chain's span |
| 19 | budget | target 3–4 reads per unresolved segment; the founding budget is a declared ablation arm, measured rather than assumed |
| 20 | early stop | stop on agreement once `min_reads` is reached; stop on **persistent disagreement** and emit `OCR_CONFLICT` rather than spending the remaining budget |
| 21 | cache | keyed by video id, frame, `track_segment_id`, crop hash **and** model hash |
| 17 | evidence semantics | `MEASURED` / `NOT_VISIBLE` / `NOT_DETECTED` / `LOW_QUALITY` / `AMBIGUOUS` / `UNAVAILABLE`. An OCR failure is never evidence against a player |

The conflict stop is the one change with a measured saving behind it: F-V6-2 records a founding
chain still `AMBIGUOUS` after 12 and even 16 reads, at 3–19 s each.

---

## 6. Fast path / slow path

| path | stages | cost |
|---|---|---|
| **fast** | ingest, court, motion, temporal history, pose, appearance and lower-body channels, purity, assignment, confirmation, gallery | ~2.2 ms/frame identity on the development clip |
| **slow** | ReID embedding, jersey OCR | 1.4–12 s per embedding batch; 3–19 s per OCR read |

Only unresolved identity cases enter the slow path. The expensive crop work happens in the one
sequential video decode the pipeline already performs; OCR is lazy inside the resolver.
Reported separately per section 32: purity, ReID, OCR, assignment, gallery and total identity
latency, plus CPU, RAM, GPU and VRAM.

**Budget (unchanged from V5.1):** identity ≤ 2 × V4 ms/frame **and** end-to-end FPS
degradation ≤ 1%. The candidate configuration is scored against this, not a providers-off
configuration that contains none of the new evidence.

---

## 7. Failure safety

| failure | behaviour |
|---|---|
| ReID provider missing, unapproved or raising | component `UNAVAILABLE`, weight 0, pipeline continues |
| OCR server down or raising | `UNAVAILABLE`, never a mismatch, pipeline continues |
| court unavailable | `court` is `None`; court components `MISSING` |
| pose unavailable | pose components `MISSING` |
| purity analyzer raising | every unit `TRACK_UNCERTAIN`; privileges withheld; pipeline continues |
| all identity evidence unavailable | `IDENTITY_UNCERTAIN` |

Nothing in the identity layer may raise out of `finalize()`. Provider construction already goes
through factories that return a disabled implementation carrying a `reason`.

---

## 8. Observability

Every identity decision is traceable to: `video_id`, frame, `track_id`, `track_segment_id`,
`player_id`, state, confidence, every evidence component with its availability, the assignment
cost and joint margin, the switch decision, the OCR result if one was used, the ReID result if
one was used, the gallery version, and a timestamp. Most of this already exists per chain and
per tracklet; this version adds the purity record, the segment id and the gallery version.

Debug overlays are read-only and must never alter inference.

---

## 9. Determinism, versioning, rollback

- **Determinism.** Same input, model, configuration and seed → identical identity output. Proven
  by re-running every earlier mode and arm and comparing stored results field by field.
- **Versioning.** `v6_production` is a new mode. `legacy`, `candidate`, `v3_rejected`, `v5`,
  `v5_1` and `v6` are not edited; any shared file that moves carries a documented amendment
  with old hash, new hash, what changed, why, and reproduction evidence.
- **Rollback.** `player_identity.mode: legacy` is one configuration line. No downstream data
  depends exclusively on this version: raw `track_id` remains on every record and in the
  overlay, and the aggregate records keep `track_ids`. A resolution is a separate document
  from the analysis, so reverting the mode and re-resolving restores the previous behaviour
  without touching perception.

---

## 10. What this architecture does not claim

- It does not claim ReID separates same-kit teammates. No local model does (best AUC 0.686),
  none is approved, and none was downloaded.
- It does not claim the purity analyzer finds every impure track. On the measured evidence it
  cannot: one of the two swaps on the F-V6-1 chain is invisible to appearance. It claims only
  that an unverifiable unit is treated as unverifiable.
- It does not claim accuracy against people. Every label is model-made, and two jersey reads
  show the labels themselves are imperfect. Human-verified ground truth does not exist.
