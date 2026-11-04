# Contact-Event Detector — Temporal Audit

Phase 27 · `audit_id: CONTACT_DETECTOR_TEMPORAL/1` · **READ-ONLY. No production code or
configuration was modified.**

---

## 1. The premise, corrected

The phase brief asks why the detector "emits one project event for multiple consecutive
physical strokes". **The measurements do not support that premise.**

> The detector does **not** merge two strokes into one event. It emits a **short event for
> one stroke** (mean duration **3.18 frames**) and emits **nothing** for the other. The
> orphaned annotation is then captured by the **±15-frame matching window**, which is
> roughly **five times** the mean event duration.

| test | result |
|---|---|
| mean event duration | **3.18 frames** (max 14) |
| mean annotation separation | **14.2 frames** |
| events whose duration spans the separation | **5 of 700** |
| orphan signature (nearest \|Δ\| ≤3 **and** farthest ≥8) | **568 of 700 (81.1%)** |
| merge signature (both Δ moderate and similar) | **34 of 700 (4.9%)** |
| mean nearest \|Δ\| / mean farthest \|Δ\| | **2.29 / 12.42** |

If two contacts had been merged, the event would span both. It does not, in 695 of 700
cases. The collision is a **matching-window artefact layered on detector recall**.

---

## 2. Source files and entry points

| layer | file | key symbols |
|---|---|---|
| Frame-level candidate detection | `src/components/contact_detection.py` (1,698 lines) | `WindowObservation`, `_score`, confounder guard, `R_CONFOUNDER_GEOMETRY` |
| Temporal event segmentation | `src/components/contact_event_segmentation.py` (985 lines) | `SegmentationPolicy`, `_close_and_emit`, `_emitted_peak_frames`, lifecycle states |
| Event surface | `streamlit_app/services/shot_event_service.py` (544 lines) | `shot_events()`, `CONTACT_CANDIDATE`/`AMBIGUOUS`/`REJECTED` |
| Pipeline wiring | `src/unified_pipeline.py` | `_shot_features_for` (line 889), attach at line 841 |
| Config assembly | `src/experimental_full_stack.py` | `build_production_config(base)` (line 663) |

Entry: `scripts/analyse_video.py` loads `config/unified_pipeline.yaml`, then calls
`build_production_config(cfg, …)`. **The base YAML alone is not the live configuration.**

---

## 3. Effective runtime configuration

Read from `build_production_config` applied to the base YAML — the configuration
`analyse_video.py` actually builds.

### `contact_detection` (policy `contact_detection/1`, enabled, action `observe`)

```
temporal:    pre_frames 3 · post_frames 3 · max_gap_frames 2
             reset_gap_frames 30 · proximity_window_frames 1
trajectory:  direction_change_threshold 35.0 deg · speed_change_threshold 0.45
proximity:   threshold 0.08
dedup:       window_frames 5 · max_group_frames 64
confounder_guard: enabled · containment_min 0.6 · max_relative_motion_norm 0.35
ablation:    use_proximity / use_direction_change / use_speed_change all true
association_evidence: false
```

### `contact_event_segmentation` (policy `contact_event_segmentation/1`, enabled, `observe`)

```
grouping: max_gap_frames 3 · max_gap_seconds null · max_event_duration_frames 20
          separate_on_racket_change true
support:  min_support_count 2
state:    reset_gap_frames 30 · max_retained_observations 64 · max_active_events 1
```

### `contact_event_attribution` (enabled)

```
min_interval_overlap_frames 1 · primary_join_frame EVENT_PEAK_FRAME
require_attribution_at_primary_join_frame true · on_conflicting_span AMBIGUOUS
allow_peak_gap_fill false · no_evidence_status UNAVAILABLE
```

Matching window (downstream, `bfmd_dataset_service.CONTACT_WINDOW_FRAMES`): **15 frames**.
Observed frame rate: **30 fps** (measured from record timestamps, not assumed).

`max_gap_seconds` is **null**, so grouping is frames-only and the inherited FPS dependence
is declared rather than hidden — the module says so itself.

---

## 4. Event lifecycle and frame semantics

```
NO_ACTIVE_EVENT → OPEN → ACCUMULATING → CLOSED → {EMITTED | EXPIRED |
                                                  DISCARDED_ON_RESET |
                                                  FLUSHED_AT_END_OF_VIDEO}
```

An event is **emitted only on close**. Closure causes, each named so "it ended" and "we
stopped looking" stay distinguishable:

| cause | trigger |
|---|---|
| `CLOSED_BECAUSE_THE_FRAME_GAP_EXCEEDED_THE_CONTINUATION_WINDOW` | observation gap > `max_gap_frames` (3) |
| `CLOSED_BECAUSE_THE_PHYSICAL_GAP_EXCEEDED…` | `max_gap_seconds` — **unset, never fires** |
| `CLOSED_BECAUSE_THE_CANDIDATE_RACKET_CHANGED_IDENTITY` | racket boxes of successive observations do not overlap |
| `CLOSED_BECAUSE_THE_EVENT_REACHED_THE_MAXIMUM_DURATION` | 20 frames |
| `CLOSED_BECAUSE_THE_EVENT_REACHED_THE_OBSERVATION_CAP` | 64 retained observations |

**Frame semantics:** `start_frame` / `peak_frame` / `end_frame` / `duration_frames` are all
published per event. The peak is a max over member observations, keyed on
`gap_over_racket_diagonal`. Because emission happens at close, the **emitting** frame trails
the **peak** frame — measured in Phase 22 at **+5 to +10 frames, mode +7**, in 70 of 70
event-carrying records.

**Duplicate prevention:** `_emitted_peak_frames` refuses a second event on an
already-emitted peak frame. **Bounded state:** `max_active_events = 1`, justified in the
source as "there is at most one shuttle per frame, so at most one incident can be
accumulating".

**Status aggregation:** positive + rejected evidence → `AMBIGUOUS`, never `CANDIDATE`. This
layer exists precisely because the upstream dedup grouping hides contradictory evidence
behind a `max`-over-rank status — recorded as failure mode 4 of
`MULTI_FRAME_CONTACT_IMPLEMENTATION_REPORT.md`.

---

## 5. Traced example, observations → emitted event

From `VICTOR-China-Open-2025-Chou-Tien-Chen-TPE-6-vs.-Shi-Yu-Qi-CHN-3-SF`:

```
event_id        ce_b575ee3f91770f45
contact_status  CONTACT_EVENT_CANDIDATE
start_frame     11953   peak_frame 11953   end_frame 11955
duration_frames 3       support_count 3
contact_evidence  candidate_count 1 · high_evidence_count 2 · ambiguous_count 0
                  rejected_count 0 · max_observation_gap_frames 1
                  peak_score 0.9743 · peak_temporal_support 1.0
                  peak_gap_over_racket_diagonal 0.0527
```

Three consecutive frame observations (gap 1 ≤ `max_gap_frames` 3) accumulate into one
event; the 4th frame's gap exceeds 3, closing it; peak = the observation with the smallest
`gap_over_racket_diagonal` (0.0527, inside the 0.08 threshold); status `CANDIDATE` because
there were no rejected members. **Total span: 3 frames.**

The neighbouring event `ce_1c2b603024e41069` (start 11984, peak 11988, end 11991, duration
8) is graded `CONTACT_EVENT_AMBIGUOUS` — `candidate_count 3`, `rejected_count 3`, so
contradictory evidence forces AMBIGUOUS rather than CANDIDATE.

---

## 6. Layer-by-layer: why two annotations land on one event

1. **Frame level.** A contact observation needs `gap_over_racket_diagonal ≤ 0.08` within
   `proximity_window_frames = 1`, plus available trajectory with either a ≥35° direction
   change or a ≥0.45 speed-change score. Missing post-contact observations resolve to
   `AMBIGUOUS`, never to a contact.
2. **Dedup.** The upstream layer groups within 5 frames and publishes one record per group,
   with a known documented defect: adjacent incidents inside one window merge and the
   group's best-ranked status hides the others. **5 frames cannot span the 14-frame median
   separation seen here**, so this is not the collision mechanism.
3. **Segmentation.** `max_gap_frames = 3` forces closure on any gap above 3 frames. Two
   observations 14 frames apart **cannot** stay in one event. Observed durations confirm
   it: mean 3.18, max 14, against a mean separation of 14.2.
4. **Emission.** The event closes and emits, with the emitting frame ~7 frames after the
   peak.
5. **Matching (the actual cause).** Each BFMD annotation independently takes its nearest
   project event within **±15 frames**. Where only one of two consecutive contacts produced
   an event, the orphaned annotation reaches across — up to 15 frames — and selects the
   *other* stroke's event. Both annotations now point at one event carrying one feature
   vector.

**The window is doing the damage, and the evidence is in the delta distribution:**

| \|Δ\| band | matches | collision-involved | share |
|---|---|---|---|
| 0–3 | 3,425 | 363 | **11%** |
| 4–9 | 263 | 56 | 21% |
| 10–15 | 470 | 386 | **82%** |

Monotonic by frame: 13, 9, 11, 14, 20, 4, 26, 21, 23, 45, **70, 81, 83, 82, 83, 92 %**. Of
470 matches in the outer band, only **84 are collision-free** — the band does almost no
legitimate work.

---

## 7. Which contact is missed

**Diagnostic observation only.** It must **not** become a detector rule: keying event
boundaries on a stroke label is exactly the label-dependent selection the phase forbids.

| source label | detected | missed | missed rate |
|---|---|---|---|
| `clear` | 6 | 20 | **77%** |
| `smash` | 83 | 265 | **76%** |
| `serve` | 13 | 42 | **76%** |
| `drop` | 30 | 40 | 57% |
| `drive` | 81 | 103 | 56% |
| `lift` | 19 | 24 | 56% |
| `push` | 40 | 31 | 44% |
| `press` | 38 | 18 | 32% |
| `net_shot` | 75 | 32 | 30% |
| `block` | 250 | 72 | **22%** |
| `net_kill` | 13 | 1 | **7%** |

For the `block + smash` pair the **smash** is the missed one **206** times against **43**
the other way. The detector misses fast overhead strokes and catches soft near-net ones.

**The mechanism is NOT established.** The obvious explanation — fast shuttle motion
outrunning the proximity test — is **refuted**: shuttle displacement at the missed contact
(median 16.90 px) is indistinguishable from the detected one (17.86 px) across 73 sampled
groups. No causal mechanism is claimed.

---

## 8. Known limitations of this audit

- **Per-frame contact evidence is not inspectable.** The `contact_candidate` node reads
  `NONE` at **143 of 144** sampled annotation frames, because the upstream layer publishes
  one record per dedup *group*, not per frame. This probe therefore **cannot** settle
  whether a frame-level observation existed at a missed contact; that is reported
  `UNAVAILABLE`, not inferred.
- **`shuttle.valid` was false on every sampled frame**, so shuttle validity could not be
  used as evidence.
- **No trajectory-change series is published**, so H7 cannot be confirmed or refuted from
  records.
- **No player identity exists on events** — only a local `track_id` (120 of 662), and
  `player_alignment()` reports `mapping_state = UNAVAILABLE`.
- **34 of 700 groups show a merge-like signature** not explained by the orphan account.
  They are reported as a residual rather than dismissed.
- The 12 court-validity-failed rallies were **not** rerun.

---

## 9. Conclusions and the evidence for each

| conclusion | evidence |
|---|---|
| The detector does not merge consecutive strokes | duration 3.18 vs separation 14.2; 5 of 700 span both; `max_gap_frames = 3` forces closure |
| One annotation is genuine, the other an orphan | nearest \|Δ\| 2.29 vs farthest 12.42; orphan signature 81.1% |
| The matching window enables the collision | 82% of \|Δ\| 10–15 matches are collision-involved, 92% at 15; only 84 of 470 clean |
| No second event exists for the orphan | 545 of 662 groups have no free neighbouring event (Phase 26) |
| Detector recall is the underlying gap | 8,476 events against 11,301 annotations; miss rate 76% on smash, 7% on net_kill |
| Sampling rate is not the limit | 30 fps; 14 frames = 0.47 s; displacement equal at missed and detected |
