# PLAYER_PERFORMANCE_ANALYTICS

```
PLAYER_PERFORMANCE_ANALYTICS : READY_FOR_MEASUREMENT
PRODUCTION                   : DO_NOT_SHIP_ENABLED
PROMOTION                    : NOT_PROMOTED
METRIC_CORRECTNESS           : NOT_MEASURED
```

A downstream, read-only analytics layer that aggregates per-player evidence from finished
frame records. It ships **disabled**, and `mode: production` is refused outright.

---

# 1. MEASURED PERFORMANCE OBSERVATIONS

These are true statements about what the pipeline observed.

| what is measured | coordinate space | gated on |
|---|---|---|
| frames observed, span, visibility fraction, gaps, fragments | none | — |
| cumulative distance, mean / median / p95 / peak speed | image pixels | a real detection on both ends of the step |
| cumulative distance and speeds in metres | court metres | a validated homography **and** a declared badminton domain |
| occupied cells, coverage fraction, mean position, variance, time by region | court metres | as above |
| pose availability, keypoint availability, pose continuity | none | the pose layer being enabled |
| detected / recovered / predicted fractions, fragmentation | none | — |

Two properties of these numbers matter more than the numbers:

**They describe the tracker's boxes, not the athlete.** `cumulative_pixel_distance` is the
summed movement of a ground-contact point derived from a bounding box. When the box is
jittery, the distance is inflated; when the track fragments, it is split.

**Predicted frames contribute nothing.** A Kalman prediction is the tracker's estimate of
where a player would be, not somewhere anyone was seen, so displacement is accumulated only
between real detections within a single camera shot. Segments spanning a long gap or a
camera cut are excluded and **counted**.

**The peak speeds are the least trustworthy numbers here, and are flagged in the record
itself.** `peak_*_speed` is a single-sample maximum: one box jump between two frames sets
it. On two seconds of real 720p broadcast footage this layer measured a peak court speed of
**46.3 m/s** — about 167 km/h, and roughly 3.7× the fastest speed any human has been
recorded running. That is a true statement about the tracker's boxes and a false one about
anybody's movement. The sample is kept, because discarding it would mean inventing a
plausibility threshold fitted to this dataset, and it is counted in
`court_speed_samples_above_human_sprint_record` so the artifact travels beside the number it
corrupts. Prefer the median and the distribution over the peak.

---

# 2. VALIDATED BADMINTON PERFORMANCE

**Empty. Nothing in this section is available, and no field in this layer supplies it.**

| claim | state | why |
|---|---|---|
| shots, hits, contacts | UNAVAILABLE | contact detection ships disabled and is unvalidated |
| who hit the shuttle | UNAVAILABLE | attribution is `NOT_VALIDATED`; `confirmed_player_contact_count` can never carry a number |
| rallies won, points, winners | NOT PRODUCED | rally segmentation is `DO_NOT_SHIP_ENABLED` and emits no winner |
| smash / clear / drop counts | NOT PRODUCED | shot classification's only active label is `SHOT_CANDIDATE` |
| skill, ranking, tactical superiority | NOT PRODUCED | no validated evaluation policy defines any of these |
| fatigue, balance, technique quality | UNAVAILABLE | not derivable from pose availability; published as an explicit refusal |

**Movement is not skill.** Covering more pixels is not playing better badminton. The
comparison engine reports `PLAYER_A_HIGHER`, never `PLAYER_A_BETTER`, and its `ranking`
field is null by invariant.

---

# 3. Disabled compatibility (ARM A / B / C)

Arms: **A** block absent · **B** block present, `enabled: false` · **C** enabled,
experimental, observe.

| clip | content | A ≡ B | production fields changed | player id sequences changed | analytics players |
|---|---|---|---|---|---|
| `video2_edwin` | 720p60 badminton | True | 0 | 0 | 5 |
| `video1_kff` | 1080p broadcast badminton | True | 0 | 0 | 8 |
| `video4_allindia` | 720p multi-player badminton | True | 0 | 0 | 6 |
| `video21_amateur` | NEGATIVE CONTROL - football, not badminton | True | 0 | 0 | 8 |

- Upstream layers enabled to make this work: `[]`
- Permitted additive key: `system.player_performance_analytics`
- Failed clips: `[]`
- **Verdict: PASS**

`C_player_id_sequences_changed` is checked separately from the byte comparison on purpose.
This layer is downstream of tracking, so the strongest single statement it can make is that
every `local_track_id` in arm C is exactly the one arm B produced.

---

# 4. Determinism

| check | result |
|---|---|
| disabled node | identical |
| frame nodes, 60 frames | identical |
| finalized records | identical |
| records with pose | identical |
| records across a camera cut | identical |
| records with gaps and churn | identical |
| court-invalid records | identical |
| non-badminton declaration | identical |
| comparison | identical |
| stats block | identical |
| finalize called twice | identical |
| record ordering under shuffled ids | identical |

Compared with `json.dumps` **without** `sort_keys`, so key order is part of the check.
`generated_at` is null by invariant — a wall clock would make two identical runs differ.
Records are ordered by `analytics_player_id`, which is independent of insertion order, dict
iteration and object identity. Exact ties are reported as `TIE` with no epsilon: a tolerance
would be an invented threshold.

**Verdict: PASS**

---

# 5. Performance

| | 720p | 1080p |
|---|---|---|
| observe | 0.01064 ms/frame | 0.01054 ms/frame |
| disabled path | 0.00136 ms/frame | 0.00131 ms/frame |
| overhead | 0.00928 ms/frame | 0.00923 ms/frame |
| finalize | 0.06691 ms/player | 0.06787 ms/player |
| throughput | 93955.6 fps | 94876.0 fps |
| VRAM delta | 0 MB | 0 MB |

Observe and finalize are timed on **separate clocks**. Dividing one total by the other count
would charge a whole video's per-frame work to a handful of players — a mistake made once in
this project already, which overstated a per-event cost by roughly 45×.

The two resolutions differ only in coordinate magnitude. The layer consumes boxes and court
coordinates, never pixels, so it is resolution-independent by construction and the near-equal
rows are the expected result rather than a suspicious one.

**No end-to-end FPS claim is made in either direction.** The overhead is far inside
frame-to-frame detector variance.

---

# 6. VRAM

**0 MB.** The layer loads no model, allocates no tensor and never
touches CUDA. A test asserts the module source contains no `torch`, no `cuda` and no
checkpoint reference.

---

# 7. Memory soak

54000 frames. Workload: one long-lived track for the whole run, a fresh short-lived track every 5 frames (rapid churn), a 40-frame disappearance every 900 frames followed by reappearance, predicted-only intervals, and empty frames every 300.

| metric | value |
|---|---|
| player observations | 63750 |
| tracked players / capacity | 64 / 64 |
| bounded | True |
| evicted players | 10616 |
| retained per-frame history | 0 |
| RSS drift | 1.801 MB |
| RSS peak | 25.867 MB |
| analytics failures | 0 |

| frames | drift MB | tracked | evicted |
|---|---|---|---|
| 54000 | 0.555 | 64 | 10616 |
| 108000 | 0.027 | 64 | 21295 |
| 216000 | 0.008 | 64 | 42654 |

Memory scaling bounded: **True** — drift does not grow with
run length, which is what separates a working set from a leak.

The main run's drift (1.801 MB) is larger than the scaling run's at the
same 54000 frames (NOT_RUN MB) because the
main run additionally calls `finalize()` and schema-validates every record, and it runs
first, so it absorbs allocator warm-up. The two are reported separately rather than averaged:
the scaling series is the one that answers "does this leak", and it answers no.

Per-player state is O(1) in video length by construction: running sums, a fixed occupancy
grid and fixed-width histograms. **There is no per-frame history to bound**, which is why
quantiles are quantised and say so.

**Verdict: PASS**

---

# 8. Failure injection

28 probes, 16 configuration escapes. Verdict:
**PASS** · unsafe: `[]` · all config attempts
refused: **True**

Full detail in `PLAYER_PERFORMANCE_ANALYTICS_FAILURE_ANALYSIS.md`.

---

# 9. Non-badminton negative control

| | |
|---|---|
| clip | `video21_amateur` |
| content | NEGATIVE CONTROL - football, not badminton |
| domain declared | `NON_BADMINTON` |
| frame nodes | 240 |
| player records | 8 |
| court valid frames | 3 (0.0125) |
| **badminton metrics carrying a value** | `[]` |
| players with measured pixel movement | 8 |
| forbidden keys | `[]` |
| validated claims | 0 |
| **verdict** | **PASS** |

## The declaration is load-bearing, measured rather than asserted

The same 240 frames, re-run under each declaration with no detector re-run, so the only
variable is the declaration:

| declaration | player-level court measurements published |
|---|---|
| `NON_BADMINTON` (shipped for this clip) | **0** |
| `BADMINTON` (counterfactual) | **8** |

- counterfactual example: `track_4` `movement.cumulative_court_distance_m` = `0.0`
- counterfactual example: `track_4` `court_coverage.occupied_cells` = `2`
- counterfactual example: `track_4` `court_coverage.coverage_fraction` = `0.0278`
- counterfactual example: `track_4` `court_coverage.mean_court_position` = `{'x': 2.8019, 'y': 13.6981}`

Under the counterfactual the layer would publish a **badminton court position for a
footballer**, computed from the 3 frames out of 240 where the court model
happened to fit. Note the mean y coordinate in the example above against a court that is
13.4 m long — the homography is not merely imprecise there, it is placing people off the
court entirely. That is what the gate is for.

**What this proves and what it does not.** It proves the declaration is load-bearing. It does
**not** prove the layer detected football. It cannot. The domain was declared in
configuration by a human who knew which file was which.

That limitation is inherited and measured. The rally work established that court validity
fails as a domain discriminator: the football control validated on 1% of frames and
`video1_kff` — real 1080p broadcast badminton — on 2%. A signal that ranks real badminton
barely above football cannot decide this question, so this layer refuses to try and there is
no `assume_badminton` flag to switch on.

---

# 10. Identity limitations

`analytics_player_id` is `<video_id>:track_<n>` — the clip is **in the key**, so two videos
cannot collide in one map, and there is no merge API to misuse.

- `global_player_id` is null in every record, by invariant, in the layer and in the schema.
- `GLOBAL_PLAYER_ANALYTICS = NOT_AVAILABLE`.
- A record from another video raises `AnalyticsScopeError` rather than being absorbed.
- A cross-clip comparison **raises** rather than returning `NOT_COMPARABLE` — answering it
  with a tidy verdict would imply the question was well formed.
- A track observed in more than one camera shot is **flagged and counted**, and the
  displacement segment spanning the cut is excluded from the distance total.

**The unquantified risk.** Track fragmentation means one person may appear as several
analytics ids, and an id switch means one id may cover two people. Neither is measured for
this use, and both would corrupt a per-player total silently. This is the single largest
reason the layer is not shippable as player analytics.

---

# 11. Provenance

Every record answers: which track, which clip, which frame interval, which coordinate space,
whether the court was valid, whether the metric was measured or experimental, and which
upstream components contributed. `validated_sources_consumed` is empty and the schema
refuses a non-empty one — provenance must never imply a validated contact or shot.

---

# 12. Known limitations

1. **Metric correctness is unmeasured.** Nothing has been compared to a true value.
2. **Court metres inherit the homography's error**, which is unquantified against surveyed
   points. A validated homography means the court model's own criterion passed, not that the
   metres are right.
3. **Peak speeds are artifact-dominated.** Measured on real footage: 46.3 m/s peak court
   speed, ≈3.7× the fastest human ever recorded. Counted, not filtered.
4. **Quantiles are quantised** to the histogram bin width, and carry it.
5. **Identity is local-track only**, with fragmentation and id-switch risk unquantified.
6. **The domain cannot be inferred**, only declared.
7. **Movement intensity is unavailable** — its thresholds ship null and all-or-nothing.
8. **Under heavy track churn the analytics set is truncated** to the player cap. Reported in
   `evicted_players`, never silent.

---

# 13. Promotion blockers

1. **metric correctness established against ground truth** — MISSING. no annotated distance, speed or court position exists in this repository. Nothing has been compared to a true value.
2. **identity correctness for the intended scope** — MISSING. analytics are keyed to local track ids. Track fragmentation and id switches are known and unquantified for this use, so a per-player total may be split across ids or pooled across people.
3. **court-coordinate correctness** — MISSING. the homography is validated per frame by the court model's own criterion, which is not the same as being metrically correct. No measured court position has been checked against a surveyed point.
4. **player comparison validity** — MISSING. no validated evaluation policy defines what a comparison means. The engine reports HIGHER/TIE/NOT_COMPARABLE and refuses to rank.
5. **appropriate evaluation corpus** — MISSING. would need per-frame annotated player positions on real match footage. None exists.
6. **clip-disjoint evaluation** — MISSING. not attempted; there is no corpus to split.
7. **predeclared promotion policy** — MISSING. no thresholds have been declared, deliberately. Inventing one to make promotion reachable is the failure mode this refuses.
8. **frozen evaluation** — MISSING. not attempted. No frozen access budget has been opened or spent.

---

# 14. Tests

`existing: 1588` · `new: 173` · `total: 1761` ·
`failures: 0` · modules: 32

No existing test was modified or weakened.

---

# 15. Recommended next step

Annotate player ground-contact positions on real match footage, at a sampled frame rate,
with two independent reviewers, and measure court-coordinate error against surveyed court
points. Until that exists, every number this layer emits is a statement about the tracker,
not about a player — and the layer is built so that reading it any other way requires
ignoring a field that says so.
