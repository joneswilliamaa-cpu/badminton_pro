# Contact Recall — Hypothesis Results (ENG-002)

Phase 28 · `audit_id: CONTACT_RECALL/1` · **READ-ONLY**

Twelve hypotheses, each with a stated prediction, tested independently against existing records and bounded offline diagnostics.

---

## Headline

> The recall gap is NOT one problem. 3,614 annotations have no event within +-15 frames, and a further 3,310 have an event that exists but is graded AMBIGUOUS (2,355) or not-a-candidate (955). The second group is not a detector-recall failure at all - the event was produced and deliberately not promoted.

| population | count |
|---|---|
| `NO_EVENT` | 3,614 |
| `NOT_CANDIDATE` | 955 |
| `AMBIGUOUS` | 2,355 |
| `MATCHED` | 4,158 |
| `NO_COVERAGE` | 219 |

## Verdicts

| verdict | count |
|---|---|
| `REJECTED` | 7 |
| `UNRESOLVED` | 3 |
| `UNAVAILABLE` | 1 |
| `SUPPORTED` | 1 |

| # | hypothesis | verdict | production change needed |
|---|---|---|---|
| H1 | Frame sampling misses short contacts | **REJECTED** | no |
| H2 | Detector confidence threshold is too strict | **UNAVAILABLE** | yes |
| H3 | Cooldown or suppression hides consecutive contacts | **REJECTED** | no |
| H4 | Smoothing removes short peaks | **REJECTED** | no |
| H5 | Segmentation boundaries suppress valid events | **REJECTED** | no |
| H6 | Event emission is too late or too early | **REJECTED** | no |
| H7 | Player-track attribution prevents event creation | **REJECTED** | no |
| H8 | Shuttle evidence is absent or unreliable | **UNRESOLVED** | no |
| H9 | Court validity or geometry gates reject valid contacts | **REJECTED** | no |
| H10 | Event creation fails from missing temporal context | **UNRESOLVED** | no |
| H11 | An event is produced but a downstream stage discards it | **SUPPORTED** | no |
| H12 | The missed annotation is not observable from available evidence | **UNRESOLVED** | no |

> No verdict is drawn from correlation alone. H8 shows a real association between weaker shuttle evidence and missed contacts and is recorded as UNRESOLVED for exactly that reason: an association is not a mechanism.

---

## Each hypothesis

### H1 — Frame sampling misses short contacts

**Verdict: `REJECTED`**

**Prediction tested:** If sampling were the limit, the shuttle would be unobserved around the missed annotation far more often than around a matched one.

**Evidence:**

- shuttle observed within +-3 frames: 92.0% of no-event annotations against 100.0% of matched
- median shuttle observations within +-3 frames: 5 against 7
- fps = 30 measured from record timestamps

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate. The shuttle IS observed around almost every missed annotation.

### H2 — Detector confidence threshold is too strict

**Verdict: `UNAVAILABLE`**

**Prediction tested:** If the threshold were the limit, sub-threshold observations would exist at the missed annotation and be visible in the records.

**Evidence:**

- proximity threshold 0.08, direction 35 deg, speed 0.45 are configured and enabled
- the per-frame contact_candidate node publishes one record per dedup GROUP, not per frame, so sub-threshold observations are not exposed
- no per-frame score series is published

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate. The records cannot show a sub-threshold observation, so this cannot be confirmed or refuted without instrumenting the detector.

### H3 — Cooldown or suppression hides consecutive contacts

**Verdict: `REJECTED`**

**Prediction tested:** If a cooldown suppressed contacts, missed annotations would cluster just after a detected event, and a suppression parameter would exist.

**Evidence:**

- no cooldown or minimum-event-separation parameter exists in either layer's runtime configuration
- segmentation closes on a gap above 3 frames; it does not suppress
- dedup window is 5 frames
- median distance from a no-event annotation to the NEAREST event of any status: 27 frames, against 1 for matched - the missed contacts are far from events, not adjacent to them

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate.

### H4 — Smoothing removes short peaks

**Verdict: `REJECTED`**

**Prediction tested:** A smoothing stage would exist in the configuration and would broaden responses.

**Evidence:**

- no smoothing filter or window exists in either layer
- peak selection is a max over member observations, not a filtered response

**Sample size and limitations:** Argued from code and configuration; no per-frame score series is published to inspect a response curve.

### H5 — Segmentation boundaries suppress valid events

**Verdict: `REJECTED`**

**Prediction tested:** If boundaries suppressed events, the missed contact would sit inside another event's span.

**Evidence:**

- mean event duration 3.18 frames (Phase 27)
- median distance to the nearest event is 27 frames - far outside any 3-frame span
- no event within +-30 frames for 38.0% of no-event annotations

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate.

### H6 — Event emission is too late or too early

**Verdict: `REJECTED`**

**Prediction tested:** An emission-timing error would displace events, not remove them; the annotation would still have a nearby event at a consistent offset.

**Evidence:**

- emission trails the peak by +5 to +10 frames, mode +7 (Phase 22)
- matching uses the PEAK frame, not the emitting frame, so the lag does not displace a match
- 38.0% of no-event annotations have no event within +-30 frames at all

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate.

### H7 — Player-track attribution prevents event creation

**Verdict: `REJECTED`**

**Prediction tested:** If attribution blocked event creation, events would be absent where players or tracks are missing.

**Evidence:**

- players detected at the annotation frame: 100.0% of no-event annotations against 100.0% of matched
- rackets detected: 84.0% against 88.9%
- attribution runs AFTER segmentation and cannot prevent an event from being created

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate.

### H8 — Shuttle evidence is absent or unreliable

**Verdict: `UNRESOLVED`**

**Prediction tested:** Weaker shuttle evidence at missed contacts would show as fewer observations.

**Evidence:**

- shuttle present AT the annotation frame: 52.0% against 77.8% for matched
- within +-3 frames: 92.0% against 100.0%
- shuttle.valid was false on every sampled frame, so validity could not be used as evidence either way

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate. A real but modest gap (52% vs 78% at the exact frame) that is consistent with weaker evidence contributing, and far too small to account for a 32% corpus-wide no-event rate on its own. Correlation only - no causal claim is made.

### H9 — Court validity or geometry gates reject valid contacts

**Verdict: `REJECTED`**

**Prediction tested:** A court/geometry gate would show as invalid court at missed contacts.

**Evidence:**

- court valid at the annotation frame: 90.0% of no-event annotations against 100.0% of matched
- contact detection does not consume court validity; court gating applies to court GEOMETRY FEATURES, not to event creation

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate. The homography probe returned 0% for BOTH groups, which means the probe read a field the stored record does not carry - it is reported UNAVAILABLE rather than as a finding.

### H10 — Event creation fails from missing temporal context

**Verdict: `UNRESOLVED`**

**Prediction tested:** Missing temporal context would show as missed contacts concentrated at rally edges, where pre/post frames are unavailable.

**Evidence:**

- pre_frames 3 and post_frames 3 are required for full support; missing POST observations resolve to AMBIGUOUS, never to a contact
- 2,355 annotations DO match an AMBIGUOUS event, which is the signature of exactly this condition
- rally-edge concentration was not measured in this phase

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate. The AMBIGUOUS population is consistent with this hypothesis but was not tested against frame position within the rally.

### H11 — An event is produced but a downstream stage discards it

**Verdict: `SUPPORTED`**

**Prediction tested:** If downstream stages discarded events, annotations would have a nearby event whose STATUS is not CANDIDATE.

**Evidence:**

- 2,355 annotations match an event graded CONTACT_EVENT_AMBIGUOUS
- 955 annotations have a nearby event whose status is not CANDIDATE
- together 3,310 annotations DO have an event that the bridge refuses to accept - more than the 3,614 with no event at all
- these are not detector-recall failures: the event exists and is deliberately not promoted

**Sample size and limitations:** Whole-corpus counts from the production bridge, not a sample. This is a definitional finding rather than a causal one: the events are graded, not discarded, and the grading is intentional.

### H12 — The missed annotation is not observable from available evidence

**Verdict: `UNRESOLVED`**

**Prediction tested:** If the contact were unobservable, the evidence at the annotation frame would be systematically absent.

**Evidence:**

- shuttle observed within +-3 frames for 92% of no-event annotations
- players detected for 100%, rackets for 84%
- court valid for 90%
- no video frames were inspected visually in this phase

**Sample size and limitations:** bounded diagnostic sample: 50 no-event annotations against 18 matched. Corpus population: 3,614 no-event of 11,301 annotations. Sample rows were selected deterministically by stride across matches, not at random, so proportions are indicative and not a random-sample estimate. The evidence is largely PRESENT, which argues against unobservability - but confirming that a contact truly occurred needs visual review, which no registered reviewer exists to perform.

---

## ENG-002 status

```
ENG_002_DETECTOR_RECALL = UNRESOLVED
```

No hypothesis is SUPPORTED as the cause of the 3,614 missing events. The two that could still explain it (H2 detector threshold, H8 shuttle evidence) cannot be settled from published records: the detector exposes no per-frame score or sub-threshold observation. Settling it requires instrumenting the detector, which is a production change this phase forbids.

## No-event rate by source label

| source label | no event | total | rate |
|---|---|---|---|
| `flick_serve` | 48 | 85 | 56.5% |
| `clear` | 321 | 606 | 53.0% |
| `lift` | 856 | 2098 | 40.8% |
| `drop` | 339 | 905 | 37.5% |
| `smash` | 480 | 1354 | 35.5% |
| `serve` | 286 | 833 | 34.3% |
| `drive` | 265 | 868 | 30.5% |
| `push` | 149 | 510 | 29.2% |
| `net_kill` | 23 | 93 | 24.7% |
| `press` | 34 | 155 | 21.9% |
| `net_shot` | 617 | 2875 | 21.5% |
| `block` | 196 | 919 | 21.3% |

> These are MARGINAL rates over all annotations. Phase 27's "smash missed 76%" was a CONDITIONAL rate inside collision pairs. Both are correct and they answer different questions; conflating them overstates the smash problem twofold.

> This observation must never become a detector rule. Keying event creation on a stroke label is label-dependent selection.
