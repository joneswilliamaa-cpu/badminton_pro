# Stroke + Rally Integration Report

Phase 16 deliverable. The full chain, on a video neither component was trained or validated
against.

```
existing detections → existing tracking → existing pose → existing shuttle trajectory
→ existing contact detection → NEW stroke classifier → NEW rally segmenter
```

Artefacts: `outputs/integration/YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF_integration.json`,
plus the annotated videos (see §7).

---

> ## SUPERSEDED IN PART — read this first
>
> This report diagnosed contact detection as the bottleneck of the chain. **That diagnosis was
> acted on and the bottleneck is fixed.** A learned contact detector was added as a third arm of
> the same script, over the identical perception records, feeding the identical stroke checkpoint
> and rally policy:
>
> | | this report (rule-based contacts) | current (learned contacts) |
> |---|---|---|
> | contacts found | 12 of 45 | **44 of 45** |
> | matched recall (±5 frames) | 0.111 | **0.844** |
> | contacts on the exact annotated frame | 0 | **18** |
> | stroke accuracy end to end | not measurable | **0.688** |
> | rally recall | 0.500 | **1.000** |
> | rally F1 | **0.400** | **0.800** |
>
> Everything below remains accurate **as a description of the rule-based contact arm**, which is
> still run and still reported under the name `detected`. The §1 headline and the §5 failure list
> are the parts that no longer describe the chain's current state.
>
> Current results: `reports/end_to_end_stroke_report.md`,
> `reports/end_to_end_rally_report.md`, `reports/final_event_pipeline_report.md`.
> Why the old layer failed and why its calibrated configuration does not rescue it:
> `reports/contact_ablation_report.md` §6.

---

## 1. Headline, stated the way it should be quoted

**End to end from raw video, rally F1 = 0.400 and 7 of 12 detected contacts were classified.
The bottleneck is contact detection, which found 12 of the 45 contacts in the window — 27%
recall. Given the correct contacts, the same two new components scored rally F1 = 1.000 and
stroke accuracy 0.767 on the identical window.**

The two new components work. The chain does not yet, and the reason is upstream of them.

*(As of the learned-contact arm above, the chain now scores rally F1 = 0.800 end to end. The
sentence is kept verbatim because it was true of the run it describes.)*

---

## 2. What was run

| | |
|---|---|
| video | `YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF` |
| held out? | **yes** — the BFMD entry in `unified/splits/unseen_video_test.txt`; absent from train, val and test |
| window | 345.5 s + 110 s, stride 1 → frames **10365–13664**, 3,300 frames |
| window chosen by | the **annotated** rally intervals, so whole rallies are contained. Not by inspecting output |
| annotated rallies in window | 4 (`game1_r0` … `game1_r3`) |
| annotated contacts in window | 45 |
| perception | real `UnifiedPerceptionPipeline` over the real 1.08 GB match file |
| perception throughput | 3,300 frames in 1,031.6 s = **3.2 fps** on an RTX 3060 |
| perception components modified | **none** |

### The contact layers had to be enabled, and that required experimental mode

In the shipped production config `contact_detection` and `contact_event_segmentation` are
`enabled: false`, and `mode: production` is refused outright. So a detected contact is only
obtainable under `pipeline_mode: experimental_full_stack` with all three switches set. Every
contact-layer value was copied verbatim from `EXPERIMENTAL_FULL_STACK_CONFIG.yaml`; nothing
was tuned for this run.

This is worth stating plainly: **there is no production configuration of this repository in
which the chain above can run.** Enabling it is a research action.

---

## 3. Two arms, because pooling them would hide which link failed

Same video, same window, same perception records, same stroke checkpoint, same rally policy.
The only difference is where the contacts came from.

| | **detected** (true end to end) | **annotated** (components in isolation) |
|---|---|---|
| contacts | **12** | 45 |
| stroke CLASSIFIED | 7 | 30 |
| stroke UNKNOWN (below 0.5) | 3 | 12 |
| stroke NO_HITTER_ASSOCIATION | 2 | 3 |
| stroke graded against ground truth | 0 | 30 |
| **stroke accuracy on graded** | not measurable | **0.767** |
| rallies predicted | 6 | 4 |
| rallies annotated | 4 | 4 |
| **rally F1** | **0.400** | **1.000** |
| rally precision / recall | 0.333 / 0.500 | 1.000 / 1.000 |
| temporal IoU | 0.619 | 0.781 |
| start-frame error (mean abs) | 68.0 f (2.27 s) | 16.0 f (0.53 s) |
| end-frame error (mean abs) | 119.5 f (3.98 s) | 69.0 f (2.30 s) |

### Reading the detected arm

12 contacts against 45 annotated is **27% contact recall**. The rally segmenter is
contact-anchored, so with three-quarters of the anchors missing it over-segments: 6 predicted
rallies against 4 real ones, precision 0.333. Two of the four annotated rallies were matched
at IoU ≥ 0.5; two were missed.

Stroke accuracy on this arm is **not measurable and is reported as null, not as zero.** None
of the 12 detected contact frames coincides exactly with an annotated contact frame, so there
is no label to compare against. A frame-tolerant join would have manufactured a number, and
`stroke_accuracy_note` says so on the record.

### Reading the annotated arm

Rally F1 1.000 with 4/4 matched. Stroke accuracy 0.767 on 30 graded contacts — consistent
with the 0.838 whole-video accuracy in `reports/stroke_evaluation_report.md`, and lower
because this arm ran on **live perception pose and shuttle** rather than on the annotation
corpus. That gap, 0.838 → 0.767, is the cost of real detector output versus curated
annotation, measured rather than assumed.

### Why boundary error is larger here than in the rally report

The rally report measures 6.31/5.22 frames on annotation-corpus evidence. This arm measures
16.0/69.0 on live perception evidence over the same kind of material. The end error changes
**sign**: with annotated shuttle the predicted end runs slightly *early* (−3.8 f), with live
shuttle it runs *late* (+69 f). The pipeline's shuttle detector keeps firing after the rally
ends, so the shuttle clock stays alive past the true boundary. That is consistent with the
known false-positive behaviour recorded in the existing rally report (a football clip
produced 21 shuttle detections in 240 frames).

**So live shuttle detection costs roughly two seconds of end-boundary accuracy.** That is a
finding about the shuttle layer, surfaced by the rally layer, and it was not visible before.

---

## 4. Failure isolation on the real stream (Phase 17)

Run on the end-to-end detected-contact stream, not a synthetic one:

| | |
|---|---|
| rallies with stroke labels | 6 |
| rallies with every stroke label removed | 6 |
| **boundaries identical** | **yes** |

A bad or absent stroke classification cannot move a rally boundary, because no transition in
the state machine reads `stroke_label`. Measured here on real output, and separately proven
structurally in `src/tests/test_rally_failure_isolation.py`.

The other two Phase 17 requirements are quantified in
`reports/rally_segmentation_report.md` §6: at 30% shuttle deletion rally F1 is still 1.000,
and at 20% contact deletion it is still 1.000.

---

## 5. Where the chain actually breaks

In dependency order, with the measurement that establishes each:

1. **Contact detection recall — 12 of 45, 27%.** This is the dominant failure. Everything
   downstream is anchored on contacts, and three-quarters of them are absent.
2. **Contact timing.** No detected contact frame coincides with an annotated one, so stroke
   accuracy on that arm cannot even be measured. The stroke model tolerates ±2 frames for
   under 0.02 macro-F1 (`stroke_evaluation_report.md` §5), so the requirement is not severe —
   but it is not being met.
3. **Shuttle false positives after a rally ends** — worth about 2 s of end-boundary error.
4. **Hitter association — 2 of 12 and 3 of 45 contacts unresolved** (~10%, consistent with
   the corpus-wide 10.0% loss). The side must be inferred geometrically at inference because
   the contact layer publishes no side; the training corpus supplies it as an annotation.
5. **Throughput — 3.2 fps.** Not real-time, and the offline stroke model additionally needs
   15 frames of future evidence (0.5 s of latency).

Neither new component appears in this list.

### Status of this list after the learned contact detector

| | then | now |
|---|---|---|
| 1. contact recall | 0.111 matched | **0.844** — no longer the dominant failure |
| 2. contact timing | 0 exact-frame hits | **18 of 44**; mean error 0.97 frames |
| 3. shuttle false positives after a rally end | ~2 s | **still present, now the dominant rally error** (~3.5 s, and present even with perfect contacts) |
| 4. hitter association | no side emitted | **side emitted and measured**: 0.853 on corpus evidence, 0.526 on live perception pose (n=38) |
| 5. throughput | 3.2 fps | **unchanged** — perception is 99.7% of the cost; the three event layers run at 857 video fps |

Items 3 and 5 are unchanged and both sit in working components this task did not modify. Item 4
is new evidence rather than a fix: the association layer exists now, and its live-perception
weakness traces to pose quality (29.3% of live pose rows carry no usable wrist).

---

## 6. What the components contributed

| | evidence |
|---|---|
| stroke classifier works on unseen video | 0.767 accuracy on 30 graded live-perception contacts; 0.838 accuracy / 0.782 macro-F1 on the whole unseen video from corpus evidence |
| stroke classifier declines rather than guessing | 12 of 45 returned UNKNOWN at threshold 0.5 |
| rally segmenter works given contacts | 4/4 rallies, F1 1.000, IoU 0.781 |
| rally segmenter tolerates missing evidence | boundaries unchanged with all stroke labels removed; F1 1.000 at 30% shuttle loss |
| no unified label was emitted | every stroke record carries `source_dataset: BFMD`, `classification_mode: source_specific`, `unified_label: null` |
| no winner was inferred | every rally record carries `winner_predicted: null` |
| nothing claims validation | every record carries `validation_status: NOT_VALIDATED` |

---

## 7. The annotated videos

**Two** were rendered, because one alone would mislead:

| file | what it shows |
|---|---|
| `..._endtoend_detected_contacts.mp4` | **the true end-to-end result.** Mostly `NO RALLY`, because contact recall is 27%. Honest, and not a demonstration of the new components. |
| `..._gtcontacts_components_only.mp4` | contacts supplied from the corpus, so the stroke classifier and rally segmenter are visible working. **Not** end-to-end. |

Both are 1280×720, 30 fps, 3,300 frames. Overlay contents, all required by Phase 16: court,
player box, player id, racket, shuttle, contact event, stroke label, stroke confidence, rally
id, rally timer, rally state.

### Honesty built into the overlay

* a declined stroke is drawn as `UNKNOWN (status)`, never as its best guess
* confidence is printed with `uncal` beside it, because it is an uncalibrated softmax maximum
* the banner reads `RALLY CANDIDATE`, since no rally boundary in this system is validated
* the frame strip carries `NOT_VALIDATED`
* the renderer computes nothing — every value drawn comes from the records already measured

### A limitation visible in the render

The court quad is the **static annotated** wide-shot geometry, drawn on every frame. On
broadcast close-ups and replays it is meaningless, and a viewer sees a trapezoid over a face.
It is correct on the wide shots that matter and no attempt was made to hide it. Using the
pipeline's own per-frame court would have introduced a court-source shift versus training,
which is the mismatch that broke the previous stroke arm.

---

## 8. Honest limitations of this test

1. **One window, one video, 110 seconds, 4 rallies.** Four rallies cannot support a
   confident rally F1 either way. The 0.400 and the 1.000 are both small-sample.
2. **Not the whole match.** 3,300 of 159,600 frames. At 3.2 fps the full match is ~14 hours.
3. **Experimental mode was required** to obtain any detected contact. There is no production
   path.
4. **Stroke accuracy on the detected arm is unmeasured**, not zero.
5. **Singles, one broadcast style, 1280×720, 30 fps.** The 7 BFMD doubles videos carry no
   stroke labels in the unified corpus.
6. **No negative control.** The chain was not run on non-badminton footage. The contact
   anchor should make it produce nothing, but that is untested here.

---

## 9. Exact next step

**Fix contact detection recall.** It is the sole reason the chain underperforms, it is
measurable against 11,301 annotated contact frames on 12 videos, and both downstream
components are already validated against ground-truth contacts, so any recall improvement
converts directly into end-to-end gain.

The contact layer is explicitly outside this task's scope — the brief lists it as working and
instructs that it not be modified. This report is the evidence that it is now the binding
constraint.
