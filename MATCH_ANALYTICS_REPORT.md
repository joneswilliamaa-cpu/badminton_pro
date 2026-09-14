# MATCH_ANALYTICS

```
MATCH_ANALYTICS   : READY_FOR_MEASUREMENT
PRODUCTION        : DO_NOT_SHIP_ENABLED
PROMOTION_POLICY  : REFUSED_NOT_LOCKED
MATCH_ANALYTICS_ACCURACY : NOT_MEASURED
```

The top of the stack: a downstream, read-only observer that aggregates match-level
*structure* and refuses to turn any unvalidated upstream signal into a match *fact*.

---

## 1. Test counts before and after

`before: 1761` · `new: 130` ·
`after: 1891` · `failures: 0` ·
modules: 32 → 33

No existing test was modified or weakened.

## 2. Exact number of new tests

**130**, all in `src/tests/test_match_analytics.py`.

## 3. Disabled-mode byte identity

| clip | content | A ≡ B | production fields changed | player id sequences changed | detector outputs changed |
|---|---|---|---|---|---|
| `video2_edwin` | 720p60 badminton | True | 0 | 0 | 0 |
| `video1_kff` | 1080p broadcast badminton | True | 0 | 0 | 0 |
| `video4_allindia` | 720p multi-player badminton | True | 0 | 0 | 0 |
| `video21_amateur` | NEGATIVE CONTROL - football, not badminton | True | 0 | 0 | 0 |

- Failed clips: `[]`
- **Verdict: PASS**

Player ids and detector outputs are compared **separately** from the byte diff. This layer
sits downstream of tracking and detection, so the strongest single statement it can make is
that every `local_track_id`, every shuttle box, every racket box and every court record in
arm C is exactly what arm B produced.

## 4. Observe-mode field diff

Permitted additive key: `system.match_analytics`. Extra keys
observed across the clips: see the table above — every clip reports
`C_extra_keys_permitted`. The match record itself is published in the **manifest**, not in
the frame records, because a whole video's aggregate injected into one frame would attribute
the match to that frame.

## 5. Upstream layers enabled

**`[]` — zero.**

Every arm runs the shipped production configuration for everything except the one block
under test. Rally segmentation and player performance analytics are DISABLED there, so
ARM C legitimately produces a record whose rally, movement, contact, attribution and shot
sections are all `UNAVAILABLE`. **That emptiness is the finding, not a defect.**

A separate, clearly-labelled `--evidence-complete` diagnostic enables rally and player
analytics on one clip to exercise the aggregation paths the ARM cannot reach. It changes no
shipped configuration and is excluded from every verdict:
`True`.

## 6. Determinism

| check | result |
|---|---|
| disabled node | identical |
| frame nodes, 60 frames | identical |
| match record, no upstream | identical |
| match record with rally candidates | identical |
| match record with movement | identical |
| court-invalid record | identical |
| non-badminton declaration | identical |
| analysis id over four ranges | identical |
| finalize called twice | identical |
| stats block | identical |
| rally ordering ties | identical |
| cross-video query | identical |

Compared with `json.dumps` **without** `sort_keys`, so key order is part of the check.
`generated_at` is null by invariant. `analysis_id` is a SHA-1 of
`video_id | policy_version | first_frame | last_frame` — no counter, no memory address, no
wall clock, no dict order. Ties resolve to a declared status, never to container ordering.

**Verdict: PASS**

## 7. Negative control

| | |
|---|---|
| clip | `video21_amateur` |
| content | NEGATIVE CONTROL - football, not badminton |
| domain declared | `football` |
| domain statuses observed | `['NON_BADMINTON']` |
| frames observed | 240 |
| court valid fraction | 0.0125 |
| shuttle detection fraction | 0.0875 |
| player visibility fraction | 0.9917 |
| **badminton metrics carrying a value** | `[]` |
| forbidden keys | `[]` |
| validated match claims | 0 |
| **verdict** | **PASS** |

The perception stack still fires on this clip — the shuttle, racket and court detectors all
produce false positives. **The layer stays safe not by disbelieving them but by never turning
any detection into a match fact in the first place.** Generic observation statistics are
permitted and are reported; every badminton-specific metric is withheld.

## 8. Measured metrics

| metric | section |
|---|---|
| frames observed, frames offered, duration, fps status | `observation_summary` |
| frame gaps, maximum gap, timestamp status, frames refused | `observation_summary` |
| player track count, observed tracks, fragmented tracks | `player_track_summary` |
| track gap / visibility / coverage distributions | `player_track_summary` |
| valid court frame fraction, valid homography fraction | `court_observation_summary` |
| player visibility, shuttle detection, court valid fractions | `match_observability` |
| rally candidate count, duration and gap distributions, status distribution | `rally_summary` **(only when the rally layer is enabled)** |
| pixel distance and speed summaries | `player_movement_summary` **(only when player analytics is enabled)** |

## 9. Unavailable metrics

Under the shipped configuration:

| metric | status | cause |
|---|---|---|
| rally candidate count, durations, gaps | `UNAVAILABLE` | rally segmentation disabled |
| movement summaries | `UNAVAILABLE` | player performance analytics disabled |
| observed contact candidates | `UNAVAILABLE` | contact layer disabled |
| validated contact count | `UNAVAILABLE` | contact promotion REFUSED |
| attributed / ambiguous / unavailable events | `UNAVAILABLE` | attribution not validated |
| measured feature events, validated shot events | `UNAVAILABLE` | shot classification disabled |
| score, winner, tactics | `UNAVAILABLE` | no validated rally outcome exists |
| performance comparison across clips | `NOT_COMPARABLE` | identity is local to one video |

**None of these is a zero.** "The layer did not run" and "the count was zero" are different
facts, and the schema refuses a numeric value under any non-`MEASURED` status.

## 10. Validation status of every upstream dependency

See `MATCH_ANALYTICS_PROVENANCE.json` for the full table. Summary: five production-enabled
and validated (court, tracking, pose behind a gate, racket, shuttle at 0.55); thirteen
disabled or unvalidated, including `validated_contact_promotion: REFUSED` and
`cross_shot_identity: DO_NOT_SHIP`.

## 11. Performance

| | 720p | 1080p |
|---|---|---|
| observe | 0.00493 ms/frame | 0.00488 ms/frame |
| disabled path | 0.00148 ms/frame | 0.00148 ms/frame |
| overhead | 0.00345 ms/frame | 0.0034 ms/frame |
| **finalization** | 0.08844 ms/match | 0.0926 ms/match |
| throughput | 202937.3 fps | 204723.4 fps |

Observe and finalization are timed on **separate clocks**; finalization is repeated
200 times and is **never** derived by
dividing total wall time by a match count.

**No end-to-end FPS claim is made in either direction** — the overhead is far inside
frame-to-frame detector variance.

## 12. VRAM

**0 MB.** The layer loads no model, allocates no tensor and never
touches CUDA. A test asserts the module source contains no `torch`, no `cuda`, no `numpy`
and no checkpoint reference.

## 13. 54,000-frame soak

54000 frames. Workload: one long-lived track for the whole run, a fresh short-lived track every 7 frames, empty frames every 300, predicted-only intervals, and a rally candidate open for 250 of every 400 frames.

| metric | value |
|---|---|
| retained player records / capacity | 64 / 64 |
| retained rally references / capacity | 128 / 128 |
| retained rally durations (dropped) | 142 (0) |
| evicted tracks / rallies | 7746 / 7 |
| per-frame history retained | 0 |
| duplicate rally ids | 0 |
| RSS drift / peak | 0.141 MB / 28.062 MB |
| finalization | 0.00023 s |
| analytics failures | 0 |

| frames | drift MB | tracks | rally candidates |
|---|---|---|---|
| 54000 | 0.082 | 64 | 128 |
| 108000 | 0.016 | 64 | 128 |
| 216000 | 0.016 | 64 | 128 |

Memory scaling bounded: **True** — drift does not grow with
run length, which is what separates a working set from a leak. Per-track and per-rally state
is fixed-width (`__slots__`); there is no sample list to grow.

**Verdict: PASS**

## 14. Failure injection

30 probes, 21 configuration escapes. Verdict:
**PASS** · unsafe: `[]` · all config attempts
refused: **True**. Detail in
`MATCH_ANALYTICS_FAILURE_ANALYSIS.md`.

## 15. Known limitations

1. **Match-level accuracy is unmeasured**, and nothing here could measure it: there is no
   annotated match structure to compare against.
2. **Every interesting aggregate is conditional on a disabled layer.** Under the shipped
   configuration the rally, movement, contact, attribution and shot sections are all
   `UNAVAILABLE`. The layer is honest about that and it is still the dominant limitation.
3. **Aggregation launders uncertainty.** A rally candidate count reads like a rally count
   even when it is labelled otherwise. Mitigated structurally; not eliminated.
4. **Track fragmentation is counted, not resolved.** One person may appear as several
   tracks and one track may cover two people. Both would corrupt a track count silently,
   and neither is measured.
5. **The domain cannot be inferred**, only declared — and a wrong declaration silently
   unlocks badminton metrics on non-badminton footage. The gate is only as good as the
   operator.
6. **Under heavy churn both maps truncate.** Reported in `evicted_tracks` /
   `evicted_rallies`, never silent.
7. **The video digest is an identity digest, not a content hash.** It detects a swapped
   file; it does not certify bytes.

## 16. Production decision

```
MATCH_ANALYTICS   : READY_FOR_MEASUREMENT
PRODUCTION        : DO_NOT_SHIP_ENABLED
PROMOTION_POLICY  : REFUSED_NOT_LOCKED
```

`REFUSED_NOT_LOCKED` rather than `NOT_PROMOTED`: promotion **cannot legally begin**. It
requires validated rally segmentation, validated identity and attribution, independent
match-level ground truth, a clip-disjoint split, predeclared acceptance criteria, a locked
promotion policy and a single-look frozen evaluation. None of those exists, so no promotion
workflow could run and none failed. Reporting `NOT_PROMOTED` would imply an evaluation
happened and came out short.

## 17. Exact next required workflow

**Validate the layer immediately below first — rally segmentation — because every
match-level aggregate that is currently `UNAVAILABLE` is blocked on it.** Concretely, in
order:

1. Annotate rally intervals on real match footage with two independent reviewers, and have
   an authority declare the boundary matching tolerance *before* evaluation.
2. Build a clip- and session-disjoint split. Only 2 of 7 clips are currently uncontaminated
   once parameter provenance is resolved transitively, so this needs new footage.
3. Lock a promotion policy with predeclared acceptance criteria, then run a single-look
   frozen evaluation of rally segmentation.
4. Only then is a match-level evaluation meaningful, and only then can this layer's
   promotion workflow legally begin.

Nothing in this layer is blocked on more engineering. It is blocked on annotation and on an
authority willing to declare thresholds.
