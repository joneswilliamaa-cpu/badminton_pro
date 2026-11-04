# Contact Recall — Root Cause Results (ENG-002)

Phase 29 · **READ-ONLY. No detector, matcher, configuration or production output was
changed. Nothing was re-run.**

---

## 1. The answer

> **At a missed contact the shuttle is detected and a racket is detected — but the shuttle
> never comes within the proximity criterion of any detected racket.**
>
> Median minimum shuttle-to-racket gap at a missed contact: **0.4969 racket diagonals**.
> At a matched contact: **0.0** — the boxes touch or overlap.
> Only **17.2%** of missed contacts meet the 0.08 threshold, against **90.4%** of matched.

The contact is never *observable* to the detector's proximity test. It is not scored and
rejected; it is never scored at all.

```
ENG_002_ROOT_CAUSE = IDENTIFIED
ENG_002_REMEDIATION = UNRESOLVED
```

---

## 2. A correction to Phases 27 and 28

Phases 27 and 28 concluded that sub-threshold observations are "not exposed" and that H2
and H8 could only be settled by instrumenting the detector and re-running.

**That was wrong.** The stored records already carry, per emitted observation: `score`,
`evidence` (proximity, direction change, speed change, temporal support), an
`evidence_provenance` state for each input, `evidence_raw` (gap, containment, speeds,
relative motion), `reasons`, `member_status_counts` and `member_frames`.

No instrumentation mode was needed and none was added. The "instrumentation" in this phase
is a **read-only view over records that already existed**, which is why ENG-002 could be
settled without touching production at all.

---

## 3. H2 — detector threshold · REJECTED

**Prediction:** if the threshold were the limit, missed contacts would have plausible
sub-threshold candidates just below it.

| measure | no event | matched |
|---|---|---|
| **observations within ±15 frames** | **0 of 300 (0.0%)** | 299 of 300 (99.7%) |
| observations within ±3 frames | 0 (0.0%) | 244 (81.3%) |
| nearest observation, median distance | **23 frames** | **1 frame** |
| score of the nearest observation (min/med/max) | 0.410 / **0.742** / 1.0 | 0.526 / **0.740** / 1.0 |

**There are no sub-threshold candidates, because there are no candidates at all.** Not one
missed contact in 300 has any detector observation — of any score — within ±15 frames.

Where an observation exists it is a median 23 frames away, belongs to a neighbouring
stroke, and its score is **indistinguishable** from a matched observation (0.742 vs 0.740).
There is no population of weak-but-nearly-passing detections.

### Threshold sweep — hypothetical, not applied

| threshold | missed recovered | matched retained |
|---|---|---|
| **0.08 (production)** | 43 / 250 | 226 / 250 |
| 0.3 | 89 | 232 |
| 1.0 | 139 | 235 |
| 2.0 | 171 | 245 |

**Lowering the threshold is not the fix.** At 2.0 — twenty-five times looser — only 68% of
missed contacts would be recovered, and a criterion that permissive is no longer a
proximity test.

---

## 4. H8 — shuttle evidence · SUPPORTED, with a correction

**Prediction:** weaker shuttle evidence at missed contacts would show as fewer or absent
shuttle observations.

| measure | no event | matched |
|---|---|---|
| shuttle detected within ±3 frames | 92% (Phase 28) | 100% |
| shuttle **and** racket both present | **89.6%** | 100% |
| min gap, p25 / median / p75 | 0.130 / **0.497** / 1.964 | 0.0 / **0.0** / 0.0 |
| meets the 0.08 threshold | **17.2%** | **90.4%** |

**The correction: the shuttle is not missing — it is detected.** What fails is its measured
position *relative to a detected racket*.

### Is it an annotation-frame offset? No.

Widening the scan around the annotation frame:

| scan window | median min gap | meets threshold |
|---|---|---|
| ±3 frames | 0.4969 | 17.2% |
| ±8 frames | 0.3637 | 22.0% |
| **±15 frames** | **0.2393** | **32.0%** |

Even searching a full ±15 frames, the median gap stays at **3× the threshold** and 68% of
missed contacts still never come close to a racket. **The contact is not merely mistimed in
the annotation — the geometry is absent throughout the neighbourhood.**

### What is *not* determined

Whether the **hitting racket is undetected** (so the gap is measured to the wrong racket),
the **shuttle is mislocalised** at contact, or both. Distinguishing them requires visual
review, and no registered reviewer exists to perform it. **No mechanism beyond the measured
geometry is claimed.**

---

## 5. Two evidence inputs are switched off

On **100%** of observations, in *both* groups:

- `pose_support` = `NOT_PERMITTED` — by the pose quality policy
- `association_support` = `LAYER_DISABLED`

They affect both groups equally and so do not explain the difference. But it is worth
recording that the detector is deciding on **proximity and trajectory alone**, with two of
its seven declared evidence inputs unavailable.

The most frequent reason on both groups is `GROUPED_FRAMES_DISAGREED_ON_STATUS` (84 of 189
missed, 143 of 300 matched) — the documented dedup defect, present in both.

---

## 6. Population, categorised

| category | count |
|---|---|
| Downstream events created then graded AMBIGUOUS / not-a-candidate | **3,310** |
| Proximity criterion never satisfied | **~82.8% of the missed sample** |
| Sub-threshold candidates | **0** |
| Suppressed by cooldown or smoothing | **0** (no such mechanism exists) |
| Rejected by temporal context | 0 — `temporal_support` is `PRESENT` on 100% of observations in both groups |
| No observation of any kind within ±30 frames | 37% |
| Genuinely unobserved contacts | **NOT DISTINGUISHED** — requires visual review |

---

## 7. Why remediation is still unresolved

The cause is measured. The fix is not a threshold change — it requires **better racket or
shuttle localisation at the moment of contact**, which is a production detector change
needing its own design, approval and validation. Nothing in this phase authorises it, and
no strategy evaluated here recovers the contacts without manufacturing events.

```
ENG_002_DETECTOR_RECALL = UNRESOLVED   (root cause identified; remediation not authorised)
```
