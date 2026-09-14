# TEMPORAL CONTACT EVENT SEGMENTATION — IMPLEMENTATION AND EVALUATION

## 1. Production decision

```
TEMPORAL_CONTACT_EVENT_SEGMENTATION:
    READY_FOR_MEASUREMENT
    DO_NOT_SHIP_ENABLED
```

All **16** acceptance criteria that can be checked without contact labels pass. **Every**
accuracy criterion is `NOT_MEASURED`. The layer stays disabled.

> Safe, bounded and deterministic is a different claim from correct.

## 2. Current production config

```yaml
contact_event_segmentation:
  enabled: false
  mode: experimental
  policy_version: contact_event_segmentation/1
  action: observe                    # the only implemented action
  grouping:
    max_gap_frames: null             # MEASURED_STRUCTURAL, shipped null
    max_gap_seconds: null            # MEASURED_STRUCTURAL, optional, not supplied
    max_event_duration_frames: null  # MEASURED_STRUCTURAL, shipped null
    separate_on_racket_change: true  # threshold-free structural separator
  support:
    min_support_count: null          # NOT_CALIBRATED, shipped null
  state:
    reset_gap_frames: 30
    max_retained_observations: 64
    max_active_events: 1
```

`enabled: true` with any required value null is a hard `ConfigError`. So is enabling it while
`contact_detection` is disabled. The derived values live in
`CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json`, where a production run cannot reach them.

## 3. What the layer does

Consumes the **frame-level** contact observations the upstream layer already computes and
converts a run of them into one temporally bounded event, publishing `start_frame`,
`peak_frame`, `end_frame`, their timestamps, duration in frames and seconds, support count,
per-status evidence counts, and the full source-frame provenance.

### 3.1 Why it is a separate layer and not a change upstream

`MULTI_FRAME_CONTACT_CANDIDATE_DETECTION` already de-duplicates its own windows. That grouping
has a **known, documented defect** — failure mode 4 of
`MULTI_FRAME_CONTACT_IMPLEMENTATION_REPORT.md`:

> "Adjacent incidents inside one dedup window merge, and the group's best-ranked status hides
> the others."

Its group status is `max` over a status **rank**, so a `REJECTED` observation — the racket-head
confounder verdict, the most important negative signal this pipeline has — sits inside a
`CANDIDATE` group and survives only in a count nobody has to read. That layer is **frozen
production behaviour and is not modified here**. This layer consumes the frame-level stream
instead and aggregates by a rule in which contradiction **cannot** be hidden:

```
positive + rejected  ->  CONTACT_EVENT_AMBIGUOUS,  never CANDIDATE
```

and `validate()` **refuses** a `CONTACT_EVENT_CANDIDATE` containing a rejection, so a future
caller writing a record directly cannot reintroduce it.

### 3.2 The one change to the upstream component, and why it is not a redesign

The per-window decision existed only inside `_evaluate_and_group`, fed straight into the
upstream grouper. A read-only `WindowObservation` exposure was added
(`ContactDetector.last_observation`), cleared at the top of every `observe()` so it can never be
read stale.

- No upstream published field changed. No upstream behaviour, threshold, grouping or vocabulary
  changed. `test_the_upstream_contact_policy_is_untouched` pins that.
- The alternative — segmenting the upstream **published** record — would be grouping
  already-grouped output, and it is precisely that grouper whose aggregation hides a rejection.
  `test_the_pipeline_reads_the_exposed_observation_not_the_published_record` pins the choice.
- All 135 pre-existing contact-layer tests still pass unchanged.

## 4. What it explicitly does not prove

| Claim | State |
|---|---|
| These events are real shuttle–racket contacts | **NOT_MEASURED** |
| Contact precision / recall / F1 | **NOT_MEASURED** |
| Hit timing accuracy | **NOT_MEASURED** |
| Player attribution accuracy | **NOT_MEASURED** |
| Event boundary accuracy against a real incident's extent | **NOT_MEASURED** |

The upstream boundary is `CONTACT_CLASSIFICATION = NOT_MEASURED`. **Segmenting unlabelled
candidates into temporally tidier groups produces tidier unlabelled groups and creates no
evidence about correctness.** Opening a frozen split does not change that — the split has no
labels either.

Enforced, not merely stated:

- Statuses are `CONTACT_EVENT_CANDIDATE` / `CONTACT_EVENT_AMBIGUOUS` /
  `CONTACT_EVENT_REJECTED`. `CONFIRMED_CONTACT`, `TRUE_CONTACT`, `HIT_CONFIRMED`,
  `SHOT_CONFIRMED` appear in the codebase **only** in a `FORBIDDEN_TERMS` tuple a test asserts
  against.
- `validate()` rejects `confirmed_contact`, `true_contact`, `hit_confirmed`, `shot_confirmed`,
  `confirmed`, `hit`, `contact`, `is_contact`, `is_hit`, `shot`, `probability`, `confidence`,
  `contact_probability`, `calibrated_probability` **as keys**.
- Every emitted event must carry
  `SEGMENTATION_ONLY_NO_CONTACT_GROUND_TRUTH_EXISTS_SO_THIS_IS_NOT_A_CONFIRMED_CONTACT`, and
  `provenance.contact_classification` must be `NOT_MEASURED`. The schema fails the record
  otherwise.
- No calibrated probability is produced anywhere. `peak_score` is the upstream score, passed
  through unchanged and never renamed.

## 5. Input / output contract

### 5.1 Input — `contact_detection.WindowObservation`

`frame_index` (the **event** frame), `timestamp`, `status`, `computed_on_frame_index`, `score`,
`gap_over_racket_diagonal`, `direction_change_deg`, `temporal_support`, `containment`,
`relative_motion_over_window_norm`, `racket_bbox`, `racket_detection_index`,
`racket_scope_frame_index`, `event_state`, `reasons`.

Reruns **nothing**: no detector, no pose, no association, no shuttle validity, no window feature
extraction. Never sees a pixel — `test_the_layer_reruns_no_upstream_component` asserts the module
imports no such symbol and `segment()` takes no image, shuttle, racket, player or pose argument.

### 5.2 Output — `system.contact_event`, present only when enabled

```
enabled  mode  action  policy_version  status  lifecycle
event_id  event_key
start_frame  peak_frame  end_frame
start_timestamp_s  peak_timestamp_s  end_timestamp_s
duration_frames  duration_seconds  support_count
emitted_on_frame_index  latency_frames  upstream_latency_frames  total_latency_frames
evidence:    candidate_count  high_evidence_count  ambiguous_count  rejected_count
             peak_gap_over_racket_diagonal  peak_score  peak_temporal_support
             max_observation_gap_frames  max_observation_gap_seconds
provenance:  source_observation_frames  source_observation_statuses
             upstream_policy_version  segmentation_policy_version  contact_classification
reasons: [...]
```

Home and convention audited from the existing pipeline: `system` is where `shuttle_temporal`,
`shuttle_validity`, `player_racket_shuttle_association` and `contact_candidate` all live, because
the record's top-level key set is frozen by an existing test. Disabled ⇒ **key absent entirely**,
matching all four.

## 6. State machine

```
NO_ACTIVE_EVENT ──open──▶ OPEN ──next observation──▶ ACCUMULATING
       ▲                                                   │
       │                                        close condition
       │                                                   ▼
       └────────── EMITTED / EXPIRED / DISCARDED_ON_RESET / FLUSHED_AT_END_OF_VIDEO
```

| Transition | Condition |
|---|---|
| open | an observation with an event status arrives and no event is active |
| continue | frame gap ≤ `max_gap_frames`, physical gap ≤ `max_gap_seconds` (when set), candidate racket boxes overlap |
| close | any continuation condition violated, `max_event_duration_frames` reached, `max_retained_observations` reached |
| expire | no observation for more than `max_gap_frames` **in the observation clock** |
| discard | shot boundary, sequence fault — the event is **never** emitted |
| flush | still open at end of video → reported in the run manifest |

A `NONE`-status observation (upstream evaluated a window and found no candidate) neither opens
nor closes an event. A frame with **no** observation means the upstream window was incomplete and
likewise closes nothing on its own — only the measured **gap between two observations** does.

## 7. Grouping semantics, and the two-clock bug this exposed

Three separators, each threshold-free or structural:

| Separator | Rule | Why |
|---|---|---|
| frame gap | `> max_gap_frames` | two observations whose upstream windows cannot overlap share no evidence |
| physical gap | `> max_gap_seconds` when set | the frame form means different durations at 30 vs 60 fps |
| racket change | `IoU(prev_racket, next_racket) == 0` | different rackets ⇒ different incidents. **IoU > 0 vs = 0**, so nothing to calibrate |

### The bug the tests caught

Observations about frame `e` arrive on frame `e + upstream_latency`. The first implementation
compared the **emitting** frame index against the **observation** frame index — two different
clocks — so every event expired `upstream_latency` frames **early**, closing incidents the very
next delivery would have continued. Found by `test_4_a_short_gap_does_not_break_an_event` and
`test_27_the_same_physical_event_at_30_and_60_fps`. Expiry is now evaluated in the observation
clock, and the offset is **learned from the observations** rather than assumed, so it needs no
shared configuration.

## 8. Peak selection rule

**Closest measured approach** — smallest `gap_over_racket_diagonal` — among the **strongest status
class present**. Tie-breaks, in order, each named in the reasons:

1. smallest measured approach
2. highest upstream score
3. highest temporal support
4. earliest frame index (a total order, so never arbitrary)

Audited against the brief's question: **yes, the same principle applies.** The upstream layer
recorded, as its failure mode 3, that ranking a group by score misplaces event timing because
trajectory change is smeared across the window while the closest approach is not. This layer
**preserves** that peak evidence and could not recompute it if it wanted to — it never sees a
pixel. The candidate pool is the strongest class present so a candidate event's timing rests on a
positive observation, never on an ambiguous or rejected frame
(`test_24c_the_peak_comes_from_the_strongest_class_present`).

## 9. Status aggregation rule

| Observations | Event status |
|---|---|
| all `REJECTED` | `CONTACT_EVENT_REJECTED` |
| any positive **and** any `REJECTED` | `CONTACT_EVENT_AMBIGUOUS` — contradiction |
| any positive, no `REJECTED` | `CONTACT_EVENT_CANDIDATE` |
| only `AMBIGUOUS` | `CONTACT_EVENT_AMBIGUOUS` |
| positive, uncontradicted, support < `min_support_count` | `CONTACT_EVENT_AMBIGUOUS` — demoted |

Contradiction-aware, **not** best-rank. Two consequences, both deliberate:

- A rejection **demotes** rather than being outvoted, and stays in both `evidence.rejected_count`
  and `provenance.source_observation_statuses`.
- Insufficient support **demotes, never deletes**. Dropping a thin event would make the event
  rate unmeasurable and hide exactly the weak evidence a reviewer needs to see.

## 10. Event ID semantics

```
event_id = "ce_" + sha1(video_id | policy_version | peak_frame)[:16]
```

Deterministic; independent of counters, object identity, wall clock and random seeds. Scoped to
**one video and one policy version** — no identity is claimed across videos, and two different
policies that happened to pick the same peak are not the same event. The prefix is deliberately
**not** the upstream `ct_`: those ids partition the **same** observations differently, and a
shared prefix would invite joining two groupings as if they agreed. The schema rejects a
`ct_`-prefixed id. All state is discarded on shot boundary, sequence fault, long gap and between
videos.

## 11. Configuration validation

Rejected with `ConfigError`: `bool` as numeric, `NaN`, `±Infinity`, negative gaps and durations,
fractional frame counts, out-of-range values, unknown keys at every nesting level, invalid `mode`
/ `action` / `policy_version`, `max_active_events > 1`, `enabled` or `mode: production` with any
required value null, **`enabled` while `contact_detection` is disabled**, and
`max_event_duration_frames <= max_gap_frames` (an event that cannot outlast its own continuation
window would segment nothing while appearing configured).

Every parameter publishes an evidence class, and the component's table and the resolver's table
are asserted to agree.

| Parameter | Value | Class | Derivation |
|---|---|---|---|
| `max_gap_frames` | 6 | `MEASURED_STRUCTURAL` | upstream `pre 3 + post 3` |
| `max_event_duration_frames` | 13 | `MEASURED_STRUCTURAL` | `pre 3 + 1 + post 3 + gap 6` |
| `min_support_count` | 2 | **`NOT_CALIBRATED`** | structural minimum for a *temporal* event |
| `max_gap_seconds` | `null` | `MEASURED_STRUCTURAL` | not supplied — see §19 |
| `separate_on_racket_change` | `true` | `MEASURED_STRUCTURAL` | threshold-free, `IoU > 0` |

No development percentile was promoted into a production truth claim. Nothing was tuned on any
evaluation split — there is nothing to tune against.

## 12. Disabled-mode compatibility

Three arms per clip, real pipeline, real checkpoints, upstream contact layer enabled in all three.

| clip | frames | A ≡ B byte-identical | extra `system` keys in C | existing fields changed |
|---|---|---|---|---|
| video1_kff 1080p | 120 | **true** | `['contact_event']` | **0** |
| video2_edwin 720p60 | 240 | **true** | `['contact_event']` | **0** |
| video21_amateur (control) | 120 | **true** | `['contact_event']` | **0** |

Also verified: key absent from every record when disabled; `contact_event_segmentation` absent
from the manifest when disabled and present when enabled; record count = unique frame indices,
monotonic, **0 duplicates** in all three arms; no NaN/Infinity; no candidate event containing a
rejection.

**Existing regression fixture:** `freeze_association_baseline --verify` → **300/300 frames
IDENTICAL**, pinned config unmoved, checkpoints unmoved.

## 13. Determinism

Identical input twice, on all **7** clips. Compared: event count, event ids, `(start, peak, end)`
boundaries, statuses, provenance, ordering, and full record bytes.

| clip | events | identical |
|---|---|---|
| video1_kff | 12 | true |
| video2_edwin | 17 | true |
| video3_usopen | 1 | true |
| video4_allindia | 17 | true |
| video5_lindan | 17 | true |
| video21_amateur | 0 | true |
| night_portrait | 1 | true |

**VERDICT: PASS.**

## 14. Synthetic tests

**103 new tests**, all additive, covering the full required matrix:

| # | Case | # | Case |
|---|---|---|---|
| 1 | empty input | 16 | invalid status |
| 2 | single candidate (demoted, not deleted) | 17 | event ID determinism |
| 3 | consecutive candidates | 18 | video/shot boundary reset |
| 4 | candidate with short gap | 19 | event expiration + duration cap |
| 5 | gap beyond continuation | 20 | bounded buffer + observation cap |
| 6 | ambiguous-only | 21 | disabled output |
| 7 | rejected-only | 22 | internal exception fails open |
| 8 | candidate + ambiguous | 23 | no stale event output |
| 9 | candidate + rejected (**status hiding**) | 24 | peak-frame ties (3 variants) |
| 10 | two adjacent incidents (racket change) | 25 | overlapping event windows |
| 11 | duplicate input frame | 26 | long no-event interval |
| 12 | non-monotonic frame order | 27–29 | 30 fps vs 60 fps |
| 13 | non-monotonic timestamp | 30 | frame/timestamp contract |
| 14–15 | NaN / Infinity timestamp | + | 30 schema-contract tests |

## 15. Real pipeline results

All 7 clips, 6,491 frames, 6,365 frame-level observations consumed.

| clip | resolution | frames | observations | events | events/min | status distribution |
|---|---|---|---|---|---|---|
| video2_edwin | 1280×720 | 1800 | 1794 | 17 | 34.00 | 13 AMB / 3 CAND / 1 REJ |
| video1_kff | 1920×1080 | 900 | 852 | 12 | 24.00 | 6 AMB / 6 CAND |
| video4_allindia | 1280×720 | 900 | 894 | 17 | 34.00 | 6 AMB / 10 CAND / 1 REJ |
| video3_usopen | 1920×1080 | 900 | 888 | 1 | 2.00 | 1 AMB |
| video5_lindan | 1280×720 | 772 | 754 | 17 | 37.31 | 13 AMB / 3 CAND / 1 REJ |
| video21_amateur | 1920×1080 | 900 | 870 | **0** | 0.00 | — |
| night_portrait | 720×1280 | 319 | 313 | 1 | 5.64 | 1 AMB |

**Totals:** 65 events, **20.93/min**, 22 `CANDIDATE`, 40 `AMBIGUOUS`, 3 `REJECTED`.
**0** duplicate event ids, **0** frames in two events, **0** candidate events containing a
rejection. Clips producing zero events: `video21_amateur` (the non-badminton control).

Distributions (frames): duration p50 **1–3**, p100 **12–13**; support p50 **1–3**, p100 **5**;
event peak spacing p50 **24–109**; peak offset from start p50 **0–1**, p100 **10**; publication
latency p50 **10–11**, p100 **20**.

### Two findings worth stating plainly

1. **Segmentation emits 65 events where the upstream layer emits 57** on the same corpus. It
   splits where the upstream grouper merged — racket change, duration cap, and the corrected gap
   semantics. More events is not "worse"; it is a different, explicit partition.
2. **`AMBIGUOUS` rises from 36.8% upstream to 61.5% here.** That is the anti-status-hiding rule
   doing visible work: contradiction demotes, and single-observation events demote for support.
   The honest reading is that the upstream `CANDIDATE` rate was **flattered** by best-rank
   aggregation.

`MEASURED`: event generation rate. `NOT_MEASURED`: contact precision, contact recall, hit timing
accuracy, player attribution accuracy. **Event count is not accuracy.**

## 16. Frozen evaluation

Locked **before** access: the decision lock was written by `--lock`, and `--frozen` refuses to run
at all if the lock is absent or does not assert it preceded access. **Access count: 1**, recorded
in `outputs/contact_event_segmentation/frozen_evaluation_access_log.json` with the policy version
and the exact locked config. A second run is refused unless a reopen flag is passed, which is
recorded as a reopen.

| clip | frames | observations | events | events/min | deterministic | structural |
|---|---|---|---|---|---|---|
| video5_lindan | 772 | 754 | 16 + 1 flushed | 37.31 | true | **PASS** |
| video21_amateur | 900 | 870 | 0 | 0.00 | true | **PASS** |
| night_portrait | 319 | 313 | 1 | 5.64 | true | **PASS** |

Structural checks, all true on every clip: no duplicate event ids; no frame in two events; no
candidate event hides a rejection; boundaries ordered; peak is a source frame; support matches
provenance; counts match provenance; every event declares no ground truth; state bounded;
deterministic.

**VERDICT: STRUCTURAL_PASS.** Contact precision / recall: **NOT_MEASURED** — the frozen split has
no labels either, and opening it cannot create any.

## 17. Performance

Fresh subprocess per arm, CUDA sync on, 2 repeats, medians. Upstream contact layer enabled in both
arms.

| | 720p (600 frames) | 1080p (300 frames) |
|---|---|---|
| baseline ms/frame | 325.95 | 345.12 |
| observe ms/frame | 326.32 | 347.18 |
| baseline FPS | 3.05 | 2.87 |
| observe FPS | 3.05 | 2.84 |
| **segmentation stage ms/frame** | **0.0159** | **0.0159** |
| contact stage ms/frame | 0.0960 | 0.0838 |
| peak VRAM | 2116.4 MB both arms | 2116.4 MB both arms |
| **VRAM delta** | **0.0 MB** | **0.0 MB** |
| RSS delta | −1.1 MB | +1.2 MB |

End-to-end delta: +0.38 ms at 720p, +2.06 ms at 1080p — with RSS deltas of opposite sign. **No
end-to-end speed claim is made in either direction**: GPU run-to-run variance is three orders of
magnitude larger than this CPU-only layer. The attributable cost is the stage timing:
**0.0159 ms/frame**, about **0.005%** of the ~326–347 ms/frame pipeline. No pass threshold was
invented; the number was measured and is reported.

## 18. Memory / soak

54,000 frames of synthetic observations — normal, ambiguous and rejected events, no-event periods,
long gaps, resets, corrupted input, two-racket succession, lone observations.

| | |
|---|---|
| cost | **0.011 ms/frame** |
| RSS drift | **+0.203 MB** |
| max retained observations | **5 / 64** — bounded |
| max active events | **1 / 1** — bounded |
| events emitted | 2,160 |
| duplicate published peaks | **0** |
| statuses exercised | all four (`NONE`, `CANDIDATE`, `AMBIGUOUS`, `REJECTED`) |
| refusals | 270 invalid status, 270 non-finite timestamp, 3 duplicate frame index |
| growth by event count | observations held 1.0 → 1.0; RSS 28.126 → 28.275 MB |

**VERDICT: PASS.** Retained state does **not** grow with event count.

## 19. Failure modes found

Nine adversarial probes, all passing. `outputs/contact_event_segmentation/evaluation/failure_analysis.json`.

| Probe | Hunting | Result |
|---|---|---|
| A1 | two independent incidents becoming one event | separated at gap > 6 |
| A2 | two players striking inside the continuation window merging | separated by racket identity |
| B | one incident becoming several events | interior `AMBIGUOUS` + 2-frame gap ⇒ one event |
| C | peak shifted away from the strongest physical evidence | peak = closest approach |
| D | **rejected evidence hidden by a candidate** | demoted to `AMBIGUOUS`, count and provenance preserved |
| E | an old event influencing a later incident | 2 events, 0 shared frames |
| F | state surviving a video/shot boundary | discarded, never emitted |
| G | **FPS dependence** | **CONFIRMED PRESENT and DECLARED** |
| G2 | whether the physical bound removes it | yes — 30 fps and 60 fps agree |

### Bugs found and fixed during development

1. **The two-clock expiry bug** (§7) — every event expired `upstream_latency` frames early.
   Caught by the short-gap and FPS tests, not by inspection.
2. **A `NONE` record with no reason** failed its own schema check; `NONE` records now carry the
   reason they published nothing, which is an explanation and not an assertion.

## 20. Known limitations

1. **FPS dependence is inherited and real.** `max_gap_frames` derives from the upstream window,
   which is in **frames** and was selected on a corpus mixing 30 and 60 fps. The same physical
   spacing is inside the window at 30 fps and outside it at 60 fps —
   `test_27_the_same_physical_event_at_30_and_60_fps` **asserts** this rather than hiding it.
   Mitigation exists (`grouping.max_gap_seconds`) and is measured to work; it ships `null` because
   supplying a seconds value derived from a frame-based window would inherit the ambiguity rather
   than resolve it. Every gap is published in **both** frames and seconds.
2. **Two groupings of the same observations are published side by side** when both layers are
   enabled: `contact_candidate` (the upstream grouper) and `contact_event` (this layer). They will
   disagree — that is the point — but a consumer reading both must not treat them as agreeing.
   Consolidating them requires changing frozen upstream behaviour and is deliberately out of
   scope. The `ce_` / `ct_` prefix split and the schema's id check are the guard.
3. **`min_support_count` is `NOT_CALIBRATED`.** Nothing establishes how much support a real
   contact produces. The failure direction is conservative (demote, never delete).
4. **Boundary accuracy is unknown.** Boundaries are reproducible and structurally checked; whether
   they match a real incident's extent is unmeasured.
5. **Latency stacks.** Total publication delay is the upstream latency (3 frames) plus this
   layer's expiry wait — measured p50 **10–11**, p100 **20** frames. Bounded, published per event,
   and not free.
6. **Two clips produce almost nothing**, for reasons inherited from the detector:
   `video21_amateur` (0 events; shuttle detection rate 0.148) and `night_portrait` (1 event;
   detection rate 0.044).
7. **Event count is not accuracy** and must never be reported as if it were.

## 21. Evidence table

| Property | State | Source |
|---|---|---|
| Event generation rate | **MEASURED** | `evaluation/population.json` — 65 events, 20.93/min |
| Determinism (ids, boundaries, statuses, provenance, ordering) | **MEASURED** | `evaluation/determinism.json` — PASS, 7/7 clips |
| Disabled-arm byte identity (A ≡ B) | **MEASURED** | `evaluation/disabled_byte_identity.json` — PASS |
| Observe mode changes no existing field | **MEASURED** | 0 changed fields, only `contact_event` added |
| No skipped / duplicate frames | **MEASURED** | integrity blocks, all three arms |
| No stale event carry-forward | **MEASURED** | 0 duplicate source frames, population + frozen |
| Bounded memory | **MEASURED** | `evaluation/soak.json` — 5/64, 1/1, +0.203 MB / 54k frames |
| Growth by event count | **MEASURED** | flat: 1.0 → 1.0 observations held |
| Reset clears state | **MEASURED** | probe F; event discarded, never emitted |
| Rejected evidence never hidden | **MEASURED** | 0 candidate events with a rejection, everywhere |
| Config rejects invalid values | **MEASURED** | 103 tests incl. bool/NaN/Inf/negative/enum/version |
| Internal failure fails open | **MEASURED** | `test_22`; one field degraded, nothing else touched |
| No regression to existing pipeline | **MEASURED** | 300/300 frames IDENTICAL |
| Checkpoints unmodified | **MEASURED** | all four SHA-256 identical before/after |
| 720p / 1080p performance | **MEASURED** | 0.0159 ms/frame stage, 0.0 MB VRAM |
| Frozen structural correctness | **MEASURED** | `STRUCTURAL_PASS`, access count 1 |
| Peak selection rule correctness *as a rule* | **MANUALLY_AUDITED** | inherited from upstream failure mode 3; documented, tested, deterministic |
| Grouping semantics match physical incidents | **MANUALLY_AUDITED** | probes A/B; no labels to verify against |
| FPS dependence | **MEASURED — present** | probe G; mitigation measured to work |
| Contact precision | **NOT_MEASURED** | no shuttle-contact ground truth exists |
| Contact recall | **NOT_MEASURED** | no enumeration of true contacts exists |
| Contact F1 | **NOT_MEASURED** | requires both |
| Hit timing accuracy | **NOT_MEASURED** | no labelled contact instant |
| Player attribution accuracy | **NOT_MEASURED** | this layer attributes nothing; both association layers disabled |
| Event boundary accuracy | **NOT_MEASURED** | reproducible, but unverified against reality |
| Enabling in production | **REJECTED** | promotion rule forbids enabling on unmeasured accuracy |

## 22. Non-negotiables — verified

| Requirement | State |
|---|---|
| Shuttle threshold | **0.55**, unchanged |
| Racket threshold | **0.45**, unchanged |
| Detector checkpoints | all four SHA-256 identical to the previous task's baseline |
| Shuttle temporal filter / validity gate / both association layers / contact detection | all still `enabled: false` |
| `pipeline.py` | **not modified** — the unified pipeline provided a clean additive integration point, so no justification is required |
| Existing tests | 703 → 703, none modified or weakened |
| Existing production output fields | none replaced, renamed or removed |
| No confirmed-contact claim | statuses, reason codes and schema key bans all enforce it |
| Frozen access | locked before access, count = 1, recorded |

## 23. Artefacts

| Path | Contents |
|---|---|
| `TEMPORAL_CONTACT_EVENT_SEGMENTATION_REPORT.md` | this document |
| `CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json` | policy, derivations, semantics, criteria, decision |
| `src/components/contact_event_segmentation.py` | the component |
| `src/tests/test_contact_event_segmentation.py` | 103 additive tests |
| `scripts/eval_contact_event_segmentation.py` | `--lock --soak --determinism --population --failure --ab --frozen --finalise` |
| `scripts/benchmark_contact_event_segmentation.py` | 720p / 1080p, fresh processes |
| `benchmark/contact_event_segmentation_benchmark.json` | performance |
| `outputs/contact_event_segmentation/evaluation/*.json` | soak, determinism, population, failure analysis, byte identity, frozen |
| `outputs/contact_event_segmentation/frozen_evaluation_access_log.json` | access count 1 |
| `outputs/contact_event_segmentation/checkpoints_after.json` | checkpoint hashes after |

## 24. Recommended next step

**Blind multi-reviewer contact annotation and clip-disjoint accuracy evaluation, before any
downstream use.**

The 66-packet blind corpus from the upstream task
(`outputs/contact_detection/review_packets/`, `CONTACT_CANDIDATE_DATASET_SPEC.md`) already exists
with **0 labels**. Label it with two independent reviewers, adjudicate, extend to ≥ 60 `CONTACT`
and ≥ 60 `NO_CONTACT` across ≥ 4 clip-disjoint clips with no clip contributing more than half the
positives — then measure contact precision, recall, F1, event timing error and false event rate
per minute with **clip-level** confidence intervals, never bootstrapped over neighbouring frames.

**Do not** use contact events for player attribution, shot classification or rally analytics
before that. Each of those would inherit an unmeasured error rate and add its own, and the
inherited rate would become invisible. Both association layers are disabled, so player attribution
is not merely unmeasured — it is unavailable.

**Do not** enable this layer, the contact layer, or any of the four other disabled components to
make this one look better. In particular the shuttle validity gate remains `DO_NOT_SHIP_ENABLED`
on its own evidence, and enabling it would change this layer's input without measurement on either
side.
