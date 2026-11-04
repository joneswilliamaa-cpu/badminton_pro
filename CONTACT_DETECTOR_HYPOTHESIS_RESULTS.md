# Contact-Detector Hypothesis Results

Phase 27 · `audit_id: CONTACT_DETECTOR_TEMPORAL/1` · **READ-ONLY**

Eight hypotheses, evaluated separately against existing records and read-only
diagnostics. No production code, configuration, matcher or detector was changed.

---

## Verdict summary

| verdict | count |
|---|---|
| `REJECTED` | 5 |
| `UNRESOLVED` | 1 |
| `UNAVAILABLE` | 1 |
| `CONFIRMED_PARTIAL` | 1 |

| # | hypothesis | verdict | confidence | production change needed |
|---|---|---|---|---|
| H1 | Cooldown or suppression suppresses the second contact | **REJECTED** | HIGH | no |
| H2 | Nearby candidates are merged into one event | **REJECTED** | HIGH | no |
| H3 | Temporal smoothing turns two peaks into one broad response | **REJECTED** | MEDIUM | no |
| H4 | Peak-frame selection collapses multiple contacts to one peak | **REJECTED** | HIGH | no |
| H5 | Insufficient temporal resolution to distinguish the strokes | **REJECTED** | HIGH | no |
| H6 | Opposing-player contacts merge because attribution is unavailable | **UNRESOLVED** | MEDIUM | no |
| H7 | A measurable shuttle direction/velocity change could separate the strokes | **UNAVAILABLE** | LOW | no |
| H8 | Event segmentation boundaries and emission lag | **CONFIRMED_PARTIAL** | HIGH | yes |

> No hypothesis verdict is drawn from correlation alone. Each REJECTED verdict rests on a structural impossibility (an event too short to span both contacts, a gap parameter that forces closure, a sampling rate far finer than the separation) rather than on an absent association.

---

## Root cause

**The phase premise was that the detector emits one project event for multiple consecutive strokes. The measurements do not support it. The detector emits a SHORT event for ONE stroke and emits nothing for the other; the orphaned annotation is then captured by the +-15 frame matching window.**

| measure | value |
|---|---|
| mean event duration frames | **3.18** |
| mean annotation separation frames | **14.2** |
| events whose duration spans the separation | **5 of 700** |
| orphan signature nearest le 3 and farthest ge 8 | **568 of 700 (81.1%)** |
| merge signature | **34 of 700 (4.9%)** |
| mean nearest abs delta | **2.29** |
| mean farthest abs delta | **12.42** |
| groups with no free neighbouring event | **545 of 662 (Phase 26)** |

Collision share by matching-delta band:

| \|Δ\| band | collision-involved |
|---|---|
| 0-3 | 363 of 3425 (11%) |
| 4-9 | 56 of 263 (21%) |
| 10-15 | 386 of 470 (82%), rising to 92% at |delta| 15 |

> The collision is a MATCHING-WINDOW artefact layered on DETECTOR RECALL, not an event-merging defect. The window's outer band does almost no legitimate work: of 470 matches at |delta| 10-15, only 84 are collision-free.

### Which stroke is missed

> **DIAGNOSTIC observation only. It must NOT become a detector rule - keying event boundaries on the stroke label would be exactly the label-dependent selection the phase forbids.**

| source label | missed |
|---|---|
| `smash` | 265 of 348 (76%) |
| `clear` | 20 of 26 (77%) |
| `serve` | 42 of 55 (76%) |
| `drop` | 40 of 70 (57%) |
| `drive` | 103 of 184 (56%) |
| `lift` | 24 of 43 (56%) |
| `push` | 31 of 71 (44%) |
| `press` | 18 of 56 (32%) |
| `net_shot` | 32 of 107 (30%) |
| `block` | 72 of 322 (22%) |
| `net_kill` | 1 of 14 (7%) |

The detector misses fast overhead strokes and detects soft near-net ones. For the block+smash pair the smash is the missed one 206 times against 43 the other way.

**Mechanism: NOT ESTABLISHED. Displacement at the missed contact is indistinguishable from the detected one, so the obvious fast-motion explanation is refuted. No confirmed mechanism is claimed.**

---

## Hypotheses in detail

### H1 — Cooldown or suppression suppresses the second contact

**Verdict: `REJECTED`** · confidence HIGH · production change required: no

**Evidence inspected:** contact_detection runtime config; contact_event_segmentation runtime config; closure reason codes; dedup window

**Evidence available:**

- no cooldown or minimum-event-separation parameter exists in either layer
- dedup.window_frames = 5
- segmentation max_gap_frames = 3

**Supporting:**

- There is no cooldown parameter to suppress anything.
- The dedup window (5 frames) is far shorter than the median 14-frame separation between the colliding annotations, so it cannot span both.
- Duplicate prevention keys on already-emitted peak frames, which differ here.

**Contradicting / caveats:**

- Nothing observed supports suppression as the cause.


### H2 — Nearby candidates are merged into one event

**Verdict: `REJECTED`** · confidence HIGH · production change required: no

**Evidence inspected:** event duration vs annotation separation (700 pairs); segmentation grouping parameters; delta asymmetry

**Evidence available:**

- mean event duration 3.18 frames (max 14)
- mean annotation separation 14.2 frames
- events whose duration spans the separation: 5 of 700
- merge signature (both deltas moderate and similar): 34 of 700 (4.9%)

**Supporting:**

- If two contacts had been merged the event would SPAN both. It does not, in 695 of 700 cases.
- max_gap_frames = 3 closes an event on any gap above 3 frames, so two observations 14 frames apart cannot stay in one event.

**Contradicting / caveats:**

- 34 of 700 groups do show a merge-like signature and are not explained by the orphan account; they are reported as a residual, not waved away.


### H3 — Temporal smoothing turns two peaks into one broad response

**Verdict: `REJECTED`** · confidence MEDIUM · production change required: no

**Evidence inspected:** contact_detection scoring path; segmentation peak selection; runtime config for any smoothing window

**Evidence available:**

- no smoothing filter or smoothing window exists in either layer's configuration
- peak selection is a max over member observations, not a filtered response

**Evidence UNAVAILABLE:**

- no per-frame score series is published in the records, so a response curve cannot be inspected directly

**Supporting:**

- There is no smoothing stage to blur two peaks together.
- Event durations of 1-4 frames are inconsistent with a broadened response.

**Contradicting / caveats:**

- The absence of a published score series means this is argued from the code and configuration rather than from an observed curve.


### H4 — Peak-frame selection collapses multiple contacts to one peak

**Verdict: `REJECTED`** · confidence HIGH · production change required: no

**Evidence inspected:** segmentation peak selection; event duration distribution; delta asymmetry

**Evidence available:**

- one peak per event by construction
- event duration 1-14 frames, mean 3.18
- nearest annotation |delta| mean 2.29 vs farthest 12.42

**Supporting:**

- Peak selection operates over an interval averaging 3.18 frames. It cannot span two contacts 14 frames apart.
- The peak sits on ONE annotation (median |delta| 2), not between the two.

**Contradicting / caveats:**

- Nothing observed supports peak collapse as the cause.


### H5 — Insufficient temporal resolution to distinguish the strokes

**Verdict: `REJECTED`** · confidence HIGH · production change required: no

**Evidence inspected:** observed fps; annotation separation; shuttle displacement at detected vs missed contacts (73 sampled groups, 144 rows)

**Evidence available:**

- fps = 30 (measured from record timestamps)
- annotation separation median 14 frames = 0.47 s at 30 fps
- shuttle displacement median 17.86 px at detected vs 16.90 px at missed

**Supporting:**

- 0.47 s between contacts is amply resolvable at 30 fps; the sampling rate is not the limit.
- Displacement at the missed contact is indistinguishable from the detected one, so a fast-motion sampling artefact is not supported.

**Contradicting / caveats:**

- This refutes a fast-motion explanation that looked plausible before it was measured.


### H6 — Opposing-player contacts merge because attribution is unavailable

**Verdict: `UNRESOLVED`** · confidence MEDIUM · production change required: no

**Evidence inspected:** separate_on_racket_change parameter; event attribution fields; player_alignment() mapping state

**Evidence available:**

- separate_on_racket_change = True is already enabled in the runtime config
- the colliding annotations are by opposing players in 661 of 662 groups
- only 120 of 662 events carry a track_id; 0 carry a player identity
- player_alignment() mapping_state = UNAVAILABLE

**Evidence UNAVAILABLE:**

- no project-track to BFMD-player mapping exists, so player separation cannot be evaluated end to end

**Supporting:**

- The mechanism to separate on racket identity EXISTS and is enabled, yet the collisions persist - so either racket identity was unavailable on those observations, or the two contacts never shared an event to be separated.

**Contradicting / caveats:**

- Because H2 is rejected, there was mostly no single event containing both contacts for this rule to split. Player separation therefore cannot be the cause of a merge that did not happen.


### H7 — A measurable shuttle direction/velocity change could separate the strokes

**Verdict: `UNAVAILABLE`** · confidence LOW · production change required: no

**Evidence inspected:** record-level shuttle fields; contact_candidate node per frame; trajectory thresholds in the runtime config

**Evidence available:**

- direction_change_threshold = 35.0 deg and speed_change_threshold = 0.45 are configured and enabled

**Evidence UNAVAILABLE:**

- the per-frame records publish no trajectory-change series; the contact_candidate node reads NONE at 143 of 144 sampled annotation frames because the upstream layer publishes one record per dedup GROUP rather than per frame
- shuttle.valid was false on every sampled frame, so validity could not be used

**Supporting:**

- The thresholds exist and are enabled, so the signal is used internally.

**Contradicting / caveats:**

- No per-frame evidence is exposed to confirm or refute whether a direction change was measurable at the missed contact. Reported UNAVAILABLE rather than guessed.


### H8 — Event segmentation boundaries and emission lag

**Verdict: `CONFIRMED_PARTIAL`** · confidence HIGH · production change required: yes

**Evidence inspected:** segmentation closure causes; emission-to-peak offset from Phase 22; event duration; matching window

**Evidence available:**

- events are emitted only on close (frame gap, duration cap, observation cap)
- emission trails the peak by +5 to +10 frames, mode +7 (Phase 22, 70 of 70 records)
- event duration mean 3.18 frames
- matching window +-15 frames - roughly five times the mean event duration

**Supporting:**

- The emission lag is real and measured, and it is why a feature block attaches to a later frame than the contact.
- The window being ~5x the event duration is what lets a second annotation reach an event that does not belong to it.

**Contradicting / caveats:**

- The lag does not itself merge two contacts; it is the WINDOW, not the boundaries, that produces the collision.


---

## Effective runtime configuration inspected

```
contact_detection.proximity.threshold            0.08
contact_detection.temporal.proximity_window      1
contact_detection.dedup.window_frames            5
contact_detection.confounder_guard.max_rel_motion 0.35
segmentation.grouping.max_gap_frames             3
segmentation.grouping.max_event_duration_frames  20
segmentation.grouping.separate_on_racket_change  True
segmentation.state.max_active_events             1
matching_window_frames                           15
observed_fps                                     30
```

src/experimental_full_stack.build_production_config(base) applied to config/unified_pipeline.yaml - the configuration analyse_video.py actually builds, NOT the base YAML alone
