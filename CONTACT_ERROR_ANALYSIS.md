# CONTACT_ERROR_ANALYSIS

STEP 12 of the Ground-Truth Contact Evaluation workflow.

---

## 1. What kind of error analysis is possible here

An error analysis normally partitions **false positives** and **false negatives** by cause.
That requires knowing which predictions are wrong. **There are zero ground-truth contact
labels, so no prediction in this repository is known to be right or wrong.**

| Analysis | State |
|---|---|
| False-positive taxonomy by cause | **NOT_MEASURED** |
| False-negative taxonomy by cause | **NOT_MEASURED** |
| Per-clip precision / recall | **NOT_MEASURED** |
| Timing error distribution | **NOT_MEASURED** |
| Boundary error distribution | **NOT_MEASURED** |
| Behavioural pathologies visible without labels | **MEASURED** — section 3 |
| Structural defects in the evaluation corpus | **MEASURED** — section 2 |

Sections 2 and 3 are real, measured findings. They describe **behaviour**, not correctness.
None of them is a substitute for precision or recall, and none is used as one.

---

## 2. Defect found in the evaluation corpus (MEASURED, HIGH severity)

The largest finding of this workflow is not about the model. It is about the dataset built
to evaluate it.

**66 packets are 45 physical contact incidents. 15 incidents appear twice — once as a model
hit and once as a model miss.**

Root cause: `scripts/make_contact_packets.py::thin()` applies `min_spacing=12` **within each
sampling stratum separately, never across strata**, so a model-positive and a model-negative
can land 1 frame apart on the same clip. Eight packet pairs share 24 of their 26 frames
(frame Jaccard 0.9231) with centres 1 frame apart.

Consequences:

- Any per-packet statistic over-counts by up to **46.7%**.
- A per-packet confidence interval is materially too narrow.
- A mixed-stratum group is **self-contradictory** when scored per packet: one physical
  incident counts as both a hit and a miss.

Full detail: `CONTACT_LEAKAGE_AUDIT.md`. This must be fixed before the corpus is extended,
and annotation must target the **45 event groups**, not the 66 packets.

---

## 3. Behavioural pathologies visible without labels (MEASURED)

Measured on 7 clips, 6491 frames, 3.106 minutes, from
`outputs/contact_detection/evaluation/step11_population.json` and
`outputs/contact_event_segmentation/evaluation/population.json`.

### 3.1 Event rate varies by ~19× across clips, with no plausible physical cause

Segmentation layer, events per minute:

| Clip | Frames | Events | Events/min | Status distribution |
|---|---|---|---|---|
| `video5_lindan` | 772 | 16 | **37.3** | AMBIGUOUS 13, CANDIDATE 3, REJECTED 1 |
| `video4_allindia` | 900 | 17 | **34.0** | AMBIGUOUS 6, CANDIDATE 10, REJECTED 1 |
| `video2_edwin` | 1800 | 17 | **34.0** | AMBIGUOUS 13, CANDIDATE 3, REJECTED 1 |
| `video1_kff` | 900 | 12 | **24.0** | AMBIGUOUS 6, CANDIDATE 6 |
| `night_portrait` | 319 | 1 | **5.6** | AMBIGUOUS 1 |
| `video3_usopen` | 900 | 1 | **2.0** | AMBIGUOUS 1 |
| `video21_amateur` | 900 | 0 | **0.0** | — (negative control, not badminton) |
| **Total** | **6491** | **65** | **20.9** | CANDIDATE 22, AMBIGUOUS 40, REJECTED 3 |

Real badminton rallies do not vary from 2 to 37 strikes per minute across clips of
comparable footage. The rate tracks **shuttle detection availability**, not play intensity:
`video3_usopen` has 147 shuttle detections in 900 frames and emits 1 event;
`video5_lindan` has 652 in 772 frames and emits 16. The layer is substantially reporting
detector availability.

`video21_amateur` — the negative control, not badminton — correctly emits **0 events**. That
is the one clip where behaviour can be called correct without labels, and it is a weak
signal: the detector finds almost no shuttle there (133 detections, all windows `NONE`), so
zero events may follow from zero input rather than from correct rejection.

### 3.2 AMBIGUOUS dominates the output: 40 of 65 events (61.5%)

| Event status | Count | Share |
|---|---|---|
| `CONTACT_EVENT_AMBIGUOUS` | 40 | **61.5%** |
| `CONTACT_EVENT_CANDIDATE` | 22 | 33.8% |
| `CONTACT_EVENT_REJECTED` | 3 | 4.6% |

The proposed acceptance criterion caps `predicted_ambiguous_share` at 0.40. The measured
share is **0.615**, which **fails** that criterion — and it fails it on a *behavioural*
measurement that needs no labels. On the three clips sampled for the disabled-mode A/B
(`video1_kff` 1 event, `video2_edwin` 3 events, `video21_amateur` 0), **4 of 4 emitted
events were AMBIGUOUS**.

A layer whose majority output is "I cannot tell" is not obviously wrong — ambiguity is a
legitimate answer, and preserving it is better than a forced guess. But it is a poor basis
for any downstream consumer, and it means that even a good precision figure on the
CANDIDATE subset would describe a minority of the output.

### 3.3 `video4_allindia`: likely persistent static false positive

From `outputs/contact_detection/measurement/step4_distributions.json`, frame-to-frame
shuttle displacement on this clip:

| Percentile | p25 | p50 | p75 | p90 | p95 | p100 |
|---|---|---|---|---|---|---|
| px / frame | 0.0 | **0.035** | 0.287 | 77.3 | 528.9 | 1187.6 |

Detection rate **0.7089** (638 detections in 900 frames). A shuttle detected on 71% of frames
that moves **less than 0.3 px between frames on more than 75% of those frames** is not a
shuttle in flight. It is a static object being detected as one, with a genuine shuttle
appearing only in the top decile.

That clip emits **35 CANDIDATE windows** — more than any other clip, including clips with
better shuttle tracking — and **10 CANDIDATE events**, the highest candidate count in the
corpus. The most confident-looking clip in the corpus is the one with the strongest evidence
of a stationary false detection.

**This is a hypothesis supported by motion statistics, not a measured false-positive rate.**
It is the single highest-value target for the first real annotation round.

### 3.4 `video3_usopen`: p90 shuttle displacement 1278 px

The opposite pathology. Detection rate **0.1633** (147 detections in 900 frames), and
displacement percentiles p25 0.28, p50 1.21, p75 12.1, **p90 1277.98**, p100 1318.5 px.

At 1920×1080, a 90th-percentile frame-to-frame displacement of 1278 px means the tracked
"shuttle" jumps two thirds of the frame width between consecutive frames. Track identity is
not being maintained. The clip emits 1 event from 900 frames, and that single event is
AMBIGUOUS.

### 3.5 Event durations are short and support is thin

Median event duration is **1 frame** on 4 of 6 event-emitting clips (2 frames on
`video1_kff`, 3 on `video4_allindia`), with median support count 1–3 observations. Most
"events" rest on a single frame-level observation. `min_support_count = 2` is configured, so
single-support events are surviving as AMBIGUOUS rather than being promoted — consistent
with 3.2.

---

## 4. Failure probes: the segmentation layer's own defect hunt (MEASURED, PASS)

`outputs/contact_event_segmentation/evaluation/failure_analysis.json`, verdict **PASS**
across 9 probes. These test for *mechanism* defects, not accuracy:

| Probe | Hunting for | Result |
|---|---|---|
| A: over-merging (temporal) | two incidents becoming one event | 2 events, expected 2 — PASS |
| A: over-merging (two rackets) | two players' strikes merging | 2 events, expected 2 — PASS |
| B: over-splitting | one incident becoming several | 1 event, expected 1 — PASS |
| C: peak displacement | peak shifted off the strongest evidence | peak 101, expected 101 — PASS |
| D: status hiding | rejected evidence vanishing behind a candidate | status AMBIGUOUS, rejection named in provenance — PASS |
| E: stale state | an old event influencing a later incident | 2 events, 0 duplicate source frames — PASS |

Probe D is the one that matters most historically: the upstream defect being guarded against
was a candidate status **hiding** a contradicting rejection. The layer now surfaces
`CONTACT_EVENT_AMBIGUOUS` and names the rejection in provenance, which is why AMBIGUOUS
dominates in 3.2. The high ambiguous share is the *cost of honesty* about contradictory
evidence, and it is preferable to the defect it replaced.

Integrity across the corpus: **0 duplicate event ids, 0 duplicate source frames, 0 candidate
events containing a rejection**, all runs deterministic on replay, all latency within the
declared bound.

---

## 5. What would move each NOT_MEASURED field

| Field | Requirement |
|---|---|
| False-positive taxonomy | Label the 45 event groups. Every emitted event on a labelled group with `NO_CONTACT` truth is a false positive; partition by clip and by the pathologies in section 3. |
| False-negative taxonomy | Same labels. Partition misses by whether the shuttle was detected at all — a miss with no shuttle detection is an upstream failure, not a contact-logic failure. |
| Timing error | Requires matched pairs, which requires labels. `M.timing_accuracy` is implemented and verified on fixtures. |
| Boundary error | Requires reviewer-annotated event **extents**, not just centres. `M.boundary_accuracy` returns NOT_MEASURED without them (`test_26e`). |
| `video4_allindia` static-FP hypothesis | Annotate that clip's 10 event groups first. It is the cheapest high-information test available. |

---

## 6. Honest summary

The measured findings are:

1. The evaluation corpus double-counts by 46.7% and contains 15 self-contradictory
   incidents. **Corpus defect, HIGH severity, root cause identified.**
2. Event rate varies ~19× across clips and tracks shuttle-detection availability rather
   than play. **Behavioural, suspicious, unexplained by physics.**
3. 61.5% of events are AMBIGUOUS, failing the proposed 0.40 cap on a label-free
   measurement. **Behavioural, and a genuine failed criterion.**
4. `video4_allindia` shows a shuttle detected on 71% of frames moving 0.035 px, and produces
   the corpus's highest candidate count. **Strong static-false-positive hypothesis.**
5. Mechanism probes pass: no over-merging, over-splitting, peak displacement, status hiding,
   or stale state. Determinism and integrity hold.

Not one of those is contact precision, recall, F1 or timing accuracy. Those four remain
**NOT_MEASURED**, and finding 3 is the only one that already fails a proposed acceptance
criterion.


---

# ADDENDUM — findings from CONTACT_EVENT_PROMOTION_POLICY_COMPLETION

Added by the promotion-policy completion, lock and one-time frozen-evaluation workflow. The
sections above are unchanged and still hold; this addendum records what the promotion gate found
that the ground-truth workflow did not.

## A1. The frozen test measures the operating point on its own fitting data (MEASURED, CRITICAL)

```
frozen test clips                        : ['video1_kff', 'video2_edwin']
clips used to SELECT the operating point : ['video1_kff', 'video2_edwin']
contaminated frozen clips                : ['video1_kff', 'video2_edwin']
```

`CONTACT_DETECTION_MODEL.json` records `selection_split = "development (clip-disjoint)"` with
`split.development = ["video2_edwin", "video1_kff"]`, and **all nine** calibrated parameters carry
`"split": "development"`:

```
pre_frames/post_frames  max_gap_frames  proximity.threshold
trajectory.direction_change_threshold   trajectory.speed_change_threshold
confounder_guard.containment_min        confounder_guard.max_relative_motion_norm
dedup.window_frames                     dedup.max_group_frames
```

The segmentation layer inherits it transitively: `max_gap_frames = 6 = pre 3 + post 3`, and
`max_event_duration_frames = 13 = pre 3 + 1 + post 3 + max_gap 6`.

`CONTACT_SPLIT_MANIFEST.json` then designates those two clips as the frozen test.

**Severity: this alone would invalidate the frozen evaluation, with or without labels.** Opening it
would measure the operating point on its own fitting data. Precision and recall from it would be
optimistically biased and would not be held-out numbers.

The split is clip-disjoint. Disjointness was satisfied and was not sufficient: it only says the
frozen clips are absent from the other half of *this* split, never that they were unused in
choosing the thing being measured. The prior `CONTACT_SPLIT_AUDIT.md` verified disjointness
correctly and did not check selection history; that gap is now closed by
`_split_provenance` in `src/eval/contact_promotion_policy.py`.

## A2. Two split definitions exist and disagree on every packet (MEASURED, HIGH)

```
outputs/contact_detection/keys/packet_key.json
  development : video1_kff, video2_edwin
  validation  : video3_usopen, video4_allindia
  frozen_test : night_portrait, video5_lindan

CONTACT_SPLIT_MANIFEST.json
  development : night_portrait, video3_usopen, video4_allindia, video5_lindan
  frozen_test : video1_kff, video2_edwin

packets where the two definitions disagree : 66 of 66
```

The two are essentially inverted. Two split definitions for one corpus are two different held-out
sets, and exactly one may be pinned by a lock. Notably the *earlier* definition — the one written
by the layer that actually did the fitting — is the correct one: it correctly placed its own
development clips outside the frozen test.

## A3. Only two clips are eligible for a frozen test (MEASURED)

```
eligibility rule : a clip may serve in the frozen test only if it was used neither to select nor
                   to validate any calibrated parameter of the layers under evaluation
eligible clips   : ['night_portrait', 'video5_lindan']
```

`night_portrait` contributes a single packet. The corpus therefore **cannot currently support a
valid frozen test at all**, independent of labelling. More footage is required; the bar should not
be lowered to fit six clips.

## A4. The timing dimension is blocked by a missing annotation protocol (MEASURED)

`timing_accuracy` needs two numbers and has neither:

1. the **matching tolerance** separating a true positive from a false positive. It must dominate
   the annotation's own temporal precision, and no annotation protocol declares that precision. A
   tolerance tighter than the annotation would measure the annotation, not the model.
2. the **acceptance bar** on the error, which is a product statement.

Frame-level agreement is not an acceptable substitute: a layer can agree with the ground truth on
most frames while placing every event boundary wrongly.

## A5. Error attribution remains NOT_MEASURED

Nothing in this addendum changes the table in section 1. False positives, false negatives and
temporal failures are still unclassifiable, because classification requires knowing a prediction is
wrong, which requires a label, and there are zero labels.

The two unverified mechanism hypotheses recorded in
`VALIDATED_CONTACT_ERROR_TAXONOMY.json` — a static false shuttle on `video4_allindia`
(70.9% detection rate, median frame-to-frame displacement 0.035 px) and track identity loss on
`video3_usopen` (p90 displacement 1278 px at 1920×1080) — are unchanged and remain counted in no
tally.

Note for planning: both clips sit in the *validation* half of the upstream split, so they are
eligible for development and validation use but not for a frozen test. Annotating them first
still gives the highest information per label.
