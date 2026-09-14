# CONTACT_GROUND_TRUTH_EVALUATION_REPORT

Ground-Truth Contact Evaluation for Multi-Frame Shuttle–Racket Contact Candidate Detection
and Temporal Contact Event Segmentation. STEPS 1–13.

The question this workflow was built to answer:

> **When the system emits a shuttle–racket contact event, is it actually a real contact?**

**This report does not answer that question.** It builds, verifies and audits the system that
can answer it, and it reports honestly that the answer is not yet available, because there
are zero ground-truth contact labels and zero registered human reviewers.

---

## 1. The central finding

The most consequential result of this workflow is a defect in the evaluation corpus, not in
the model.

> **The 66 blind annotation packets are not 66 independent samples. They are 45 physical
> contact incidents. Fifteen of those incidents appear in the corpus twice — once as a
> model-positive packet and once as a model-negative packet.**

| Quantity | Value |
|---|---|
| Packets | 66 |
| Distinct physical event groups | **45** |
| Over-count if packets are treated as independent | **21 (+46.7%)** |
| Mixed-stratum groups (same incident as both model hit and model miss) | **15** |
| Packet pairs sharing 24 of 26 frames (Jaccard 0.9231) | 8 |
| Ambiguous groups (grouping could not decide) | 0 |
| Severity | **HIGH** |

**Root cause.** `scripts/make_contact_packets.py::thin()` applies its minimum-spacing rule
(`min_spacing=12`) **within each sampling stratum separately and never across strata**.
Model-positive candidates are thinned against other model-positives, model-negatives against
other model-negatives, and nothing stops a positive and a negative from landing **1 frame
apart on the same clip**. Fifteen times, that happened.

**Why it matters.** A duplicate merely inflates a count. A mixed-stratum group
*contradicts itself*: scored per packet, one human decision about one real-world incident
would be counted as both a hit and a miss. Any per-packet statistic on this corpus
over-counts by up to 46.7%, and a per-packet confidence interval is materially too narrow.

**Consequence adopted throughout.** Every count in this workflow is reported at **event
level**, and only the event level may be quoted. Annotation must target the **45 event
groups**, not the 66 packets.

Detail: `CONTACT_LEAKAGE_AUDIT.md`.

---

## 2. What was built

| Artefact | Purpose |
|---|---|
| `src/eval/contact_ground_truth.py` | Label vocabulary, blind reviewer views, leak detection, annotation sessions with round isolation, immutability digests, agreement statistics, adjudication, event grouping, duplicate audit, clip-disjoint splitting |
| `src/eval/contact_event_metrics.py` | Event-level matching, P/R/F1 with null-not-zero semantics, clip-level bootstrap CIs, timing and boundary accuracy, merge/split/duplicate accounting |
| `scripts/contact_gt_workflow.py` | The STEP 1–10 driver |
| `src/tests/test_contact_ground_truth.py` | 47 tests over the whole workflow |

Nine machine-readable artefacts at repo root (`CONTACT_PACKET_MANIFEST.json`,
`CONTACT_EVENT_GROUPS.json`, `CONTACT_SPLIT_MANIFEST.json`,
`CONTACT_INTER_REVIEWER_AGREEMENT.json`, `CONTACT_ADJUDICATION.json`,
`CONTACT_EVALUATION_SELECTION.json`, `CONTACT_EVALUATION_DECISION_LOCK.json`,
`CONTACT_FROZEN_METRICS.json`, `CONTACT_GROUND_TRUTH_FINAL.json`) plus the access log at
`outputs/contact_ground_truth/frozen_evaluation_access_log.json`.

Six companion audits: `CONTACT_PACKET_AUDIT.md`, `CONTACT_LEAKAGE_AUDIT.md`,
`CONTACT_SPLIT_AUDIT.md`, `CONTACT_INTER_REVIEWER_AGREEMENT.md`,
`CONTACT_ADJUDICATION_REPORT.md`, `CONTACT_FROZEN_EVALUATION.md`,
`CONTACT_ERROR_ANALYSIS.md`.

---

## 3. Step-by-step results

| Step | Result | Evidence |
|---|---|---|
| 1. Packet audit | 66 packets, 66 unique ids, 0 duplicate ids, 0 exact-duplicate digests, 6 clips, 0 labels present, **0 reviewer-visible leaks**, 66 sanitised views written, originals unmodified | MEASURED |
| 2. Blind protocol | Round isolation, self-second-opinion refusal, reopen refusal, copy-not-reference handout — implemented and tested | MEASURED (mechanism), NOT_MEASURED (never used by a human) |
| 3. Stratum asymmetry probe | No reviewer-visible property separates the strata (`frame_count`, `centre_shuttle_detected`, `shuttle_states_present`, `context_frames_each_side` all `separates=false`) | MEASURED |
| 4. Inter-reviewer agreement | `MULTI_REVIEWER_AGREEMENT = NOT_MEASURED`, 0 reviewers, 0 annotations | NOT_MEASURED |
| 5. Adjudication | `ADJUDICATION = NOT_APPLICABLE`, 0 queued, originals immutable | NOT_APPLICABLE |
| 6. Leakage audit | 66 packets → **45 event groups**, sizes {1:30, 2:10, 3:4, 4:1}, 0 ambiguous, **15 mixed-stratum**, 0 exact duplicates, 42 overlap pairs (16 with Jaccard ≥ 0.5), 99 pixel near-duplicates (corroborating only) | MEASURED |
| 7. Split | dev 4 clips / 34 packets / 25 events; frozen 2 clips / 32 packets / 20 events; `clip_disjoint=true`, 0 event leakage, 0 clip leakage, `FROZEN_TEST_FEASIBILITY = INSUFFICIENT` | MEASURED |
| 8. Selection | Search space of **6** declared before running; `SELECTION = NOT_PERFORMED`; frozen test not consulted | NOT_PERFORMED |
| 9. Frozen evaluation | **`REFUSED_NOT_OPENED`**, access count **0**, 3 named refusal reasons logged | REFUSED |
| 10. Finalise | `PRODUCTION_DECISION = DO_NOT_SHIP_ENABLED`, 4 blockers | MEASURED |
| 11. Production safety | Association baseline 300/300 frames **IDENTICAL**, 0 changed; all 4 detector checkpoints unmoved; disabled byte-identity **PASS** for both layers | MEASURED |
| 12. Error analysis | Corpus defect + 4 behavioural pathologies measured; FP/FN taxonomy NOT_MEASURED | Mixed — see `CONTACT_ERROR_ANALYSIS.md` |
| 13. Reports | This document and 7 companions | — |

---

## 4. Why every accuracy field is NOT_MEASURED

Two independent blockers, either of which alone is sufficient.

**No labels.** The corpus contains 0 ground-truth contact labels. Precision against an empty
ground truth would compute `tp=0, fp=N`, giving `0/N = 0.0` — a claim that **every**
prediction was wrong, when in fact **no** prediction was checked. `M.prf` refuses to emit it:
undefined metrics return `None` with an explicit reason string
(`test_26b`, `test_26c`, `test_30`).

The code preserves a distinction that matters: **recall of 0.0 is legitimate** when real
false negatives exist, because that is a measured failure to retrieve real events. Precision
of 0.0 with no predictions checked is not a measurement, it is a fabrication.

**No reviewers.** `outputs/contact_ground_truth/reviewer_registry.json` is `{"reviewers": {}}`
by design. Registering an id asserts that a real independent human annotator is available;
none is. `G.validate_annotation` rejects any annotation from an unregistered reviewer
(`test_5`), so the label store is **structurally closed to this automated agent** — closed by
a failing validation gate, not by a promise.

Rejected alternatives, each explicitly:

- The agent labels the packets. An automated process is not an independent human annotator.
  This repository already set that precedent: `small_shuttle_visibility_labels.py` discloses
  that the agent "is NOT an independent human annotator".
- Simulate two reviewers. Forbidden by the brief, and the resulting kappa would measure the
  perturbation function rather than human agreement.
- Infer contact accuracy from candidate coverage or event counts. Event counts are not
  accuracy, and this is stated in the layers' own artefacts.
- Substitute visual inspection of the review sheets for measurement.

---

## 5. Design decisions and the alternatives rejected

**Grouping key = same clip + centre frames within 13 frames, transitively closed.** The
13-frame span is **read from the layer under evaluation**
(`CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json → max_event_duration_frames = 13`), so the
grouping cannot disagree with the thing it audits. Rejected: SHA-256 or filename or clip id
alone (the brief forbids it, and byte-identity misses packets 1 frame apart); pixel
similarity as primary (a static court makes everything in a clip look similar — demoted to
CORROBORATING ONLY, and it reports 99 pairs where grouping finds 45 events, which is exactly
why it cannot decide).

**Fail closed on ambiguity.** A transitive chain spanning more than 2× the bound raises
`GroundTruthError` rather than guessing. Unparseable clip names or frame indices also raise.
Result on this corpus: 0 ambiguous groups.

**Split at clip level, unstratified.** Each capture clip is a distinct source video, so
clip disjointness is source disjointness. Rejected: event-level split (same court, lighting
and players on both sides — leakage with extra steps); stratifying (requires moving items
across the boundary, which breaks clip disjointness; the brief forbids it — class balance is
**reported**, never enforced); manufacturing extra clips (forbidden). The cost is accepted
and reported: with 6 clips the frozen test can hold at most 2, below the proposed 3-clip
minimum.

**Greedy-by-distance one-to-one temporal matching.** Rejected: event-order matching, which
lets an early prediction claim a distant truth and strand the nearby one, inventing a false
positive *and* a false negative from one correct detection (`test_22` is that exact case);
Hungarian assignment, optimal but nondeterministic on ties without a documented tie-break.

**The bootstrap resamples clips only**, returning `None` with fewer than 2 clips, and every
interval carries a caveat naming the cluster count. Resampling events, packets or frames
treats correlated items from one rally as independent and produces an interval several times
too narrow.

**`UNCERTAIN` ground truth is excluded from P/R and reported separately.** A reviewer who
could not tell has not said the prediction is wrong.

**Duplicate, merged and split events are accounted separately from P/R.** In a plain
confusion matrix a merge looks like `TP+FN` and a split like `TP+FP`, which misattributes a
segmentation error to detection.

**Synthetic fixtures test the instrument, never the model.** Stated in the test module
docstring; no fixture touches the real label store; no fixture result appears in any metric
field.

**Acceptance criteria are marked PROPOSED and are not used to promote anything.** An audit
found no project-level contact-accuracy criteria in this repository, and every prior decision
lock records contact accuracy as NOT_MEASURED. They are written down so a future evaluation
has a bar, including the hard rule that promotion requires the **interval** to clear the bar,
not the point estimate.

---

## 6. Behaviour measured without labels

From `CONTACT_ERROR_ANALYSIS.md`. These describe behaviour, not correctness, and none is used
as a proxy for accuracy.

1. **Event rate varies ~19× across clips** (2.0 to 37.3 events/min) and tracks shuttle
   detection availability rather than play intensity. Real rallies do not vary that way.
2. **61.5% of events are AMBIGUOUS** (40 of 65; CANDIDATE 22, REJECTED 3). This already
   **fails** the proposed 0.40 cap on ambiguous share — on a label-free measurement.
3. **`video4_allindia` shows a probable static false positive**: shuttle detected on 70.9% of
   frames with median frame-to-frame displacement of **0.035 px** and p75 of 0.287 px, yet it
   produces the corpus's highest candidate count (35 candidate windows, 10 candidate events).
   Hypothesis, not a measured false-positive rate — and the cheapest high-information target
   for the first annotation round.
4. **`video3_usopen` shows track identity loss**: detection rate 0.163 with p90 displacement
   of **1278 px** at 1920×1080.
5. **Mechanism probes pass**: no over-merging, over-splitting, peak displacement, status
   hiding or stale state; 0 duplicate event ids, 0 duplicate source frames, deterministic on
   replay, latency within bound.

Finding 2 deserves a note in the layer's favour: the high ambiguous share is the *cost of
honesty* about contradictory evidence. It replaced an upstream defect in which a candidate
status **hid** a contradicting rejection. Surfacing `CONTACT_EVENT_AMBIGUOUS` is worse for the
headline number and better for the system.

---

## 7. Production safety re-verified (STEP 11)

| Check | Result |
|---|---|
| Association baseline, 300 frames re-run | **VERDICT: IDENTICAL**, 0 changed, 0 added, 0 removed, no pinned values moved |
| Detector checkpoints | All 4 unmoved — person `3da646f9…`, racket `94ce5838…`, shuttle `f26ba4eb…`, court `13b1db3f…` |
| Contact detection disabled byte-identity | **PASS** — absent vs disabled byte-identical on 3 clips, 0 existing production fields changed, `contact_candidate` absent when disabled |
| Segmentation disabled byte-identity | **PASS** — same, `contact_event` absent when disabled |
| Production config | Untouched, asserted by `test_30b_production_configuration_is_untouched` |
| Test suite | **22 modules, 853 passed, 0 failed** (before this task: 21 modules, 806 passed, 0 failed; +47 new tests, 0 regressions) |

No threshold was tuned. No disabled layer was enabled. No production field changed.

---

## 8. Promotion blockers

1. ZERO ground-truth labels
2. Inter-reviewer agreement NOT_MEASURED
3. `FROZEN_TEST_FEASIBILITY = INSUFFICIENT`
4. The frozen evaluation has never been opened

A fifth, from behavioural measurement: the ambiguous share of 0.615 already fails the
proposed 0.40 cap.

---

## 9. Recommended next step

1. **Register ≥2 real independent human reviewers** in
   `outputs/contact_ground_truth/reviewer_registry.json`.
2. **Annotate the 45 event groups**, not the 66 packets — one decision per physical incident,
   independently, in separate rounds, from
   `outputs/contact_ground_truth/reviewer_packets/`. Prioritise `video4_allindia`
   (10 groups) to test the static-false-positive hypothesis.
3. **Fix `thin()`** in `scripts/make_contact_packets.py` to enforce minimum spacing across
   strata before extending the corpus.
4. **Collect more clips.** Six clips cannot support a frozen test of 3+, and two clips supply
   a single packet each.
5. Re-run `--agreement --adjudicate --split --select`, write the decision lock, **then** open
   `--frozen` exactly once.
6. Keep the contact layers disabled until the interval — not the point estimate — clears the
   bar.

Explicitly out of scope for this task and not started: Player/Racket Attribution and Shot
Classification.

---

## 10. Production state

Statuses for the two existing layers are carried over from their own decision locks
(`CONTACT_DETECTION_MODEL.json`, `CONTACT_EVENT_SEGMENTATION_DECISION_LOCK.json`), which both
record `promotion_decision = READY_FOR_MEASUREMENT` entailing `DO_NOT_SHIP_ENABLED`. Neither
is upgraded by this workflow. One qualification is added below the block.

```
CONTACT_CANDIDATE_DETECTION:        READY_FOR_MEASUREMENT / DO_NOT_SHIP_ENABLED
TEMPORAL_CONTACT_EVENT_SEGMENTATION: READY_FOR_MEASUREMENT / DO_NOT_SHIP_ENABLED
GROUND_TRUTH_DATASET:               66 packets = 45 physical events, 0 labels, 6 clips
INTER_REVIEWER_AGREEMENT:           NOT_MEASURED (0 independent reviewers)
LEAKAGE_STATUS:                     AUDITED_GROUPED_AND_CLIP_DISJOINT (0 leaks, 15 mixed-stratum groups disclosed)
FROZEN_EVALUATION:                  REFUSED_NOT_OPENED (access count 0)
CONTACT_PRECISION:                  NOT_MEASURED
CONTACT_RECALL:                     NOT_MEASURED
CONTACT_F1:                         NOT_MEASURED
TIMING_ACCURACY:                    NOT_MEASURED
PRODUCTION_DECISION:                DO_NOT_SHIP_ENABLED
```

### Qualification on `READY_FOR_MEASUREMENT`

`CONTACT_DETECTION_MODEL.json` justifies `READY_FOR_MEASUREMENT` partly on the grounds that
"the blind review corpus needed to measure accuracy exists". That premise is now **weaker
than it was recorded to be**: the corpus exists, but it is 45 physical events rather than 66
independent samples, and 15 of those events are present as both a model hit and a model miss.
The status is not downgraded here, because the corpus is still usable once annotation targets
event groups instead of packets. It is qualified so that nobody reads
`READY_FOR_MEASUREMENT` as "the dataset is sound as generated". It is not — see section 1.
