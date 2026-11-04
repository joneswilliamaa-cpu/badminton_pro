# End-to-end stroke classification on unseen video

What the existing stroke classifier does when its contacts come from the new detector instead
of from the rule-based layer or the annotation corpus.

**The stroke classifier was not modified.** Same checkpoint
(`outputs/stroke_models/BFMD_offline_tcn.pt`), same confidence threshold (0.5), same
`classify_perception_run` call, same 12 BFMD labels.

Reproduce with:

```
.venv313/Scripts/python.exe scripts/run_stroke_rally_integration.py
```

Artefacts: `outputs/integration/YONEX-...-SF_integration.json`,
`outputs/integration/threearm_final.log`.

---

## 1. Headline

**End-to-end stroke accuracy became measurable.** On the rule-based arm it was not: none of
the 12 detected contacts landed on an annotated contact frame, so there was no label to compare
against and the report correctly published `null`. With the learned detector, 18 of 44 contacts
land on the exact annotated frame and 16 are gradeable, giving **0.688 accuracy end to end**
against **0.767** when contacts are supplied from the corpus.

The gap between 0.688 and 0.767 is the cost of detected rather than annotated contacts, and it
is 0.079 — smaller than the 0.071 gap between the corpus-contact arm here (0.767) and the
whole-video corpus-evidence figure (0.838) reported in `reports/stroke_evaluation_report.md`.

---

## 2. The run

| | |
|---|---|
| video | `YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF` |
| held out? | **yes** — present in `unified/splits/unseen_video_test.txt`, absent from train, val and test |
| window | 345.5 s + 110 s, stride 1 → frames **10365–13664**, 3,300 frames |
| window chosen by | the **annotated** rally intervals, so whole rallies are contained. Unchanged from the earlier run |
| annotated contacts in window | 45 |
| perception | one shared cached run; all three arms consume the identical records |
| perception components modified | **none** |
| stroke checkpoint | `BFMD_offline_tcn.pt`, 303,117 parameters, 31-frame window |
| confidence threshold | 0.5, unchanged |

---

## 3. Three arms

The arms differ **only** in where the contacts came from.

| | **detected** (rule-based) | **learned** | **annotated** (ceiling) |
|---|---|---|---|
| contacts fed in | 12 | **44** | 45 |
| contact count ratio | 0.267 | 0.978 | — |
| contact matched recall (±5 f) | 0.111 | **0.844** | — |
| contact precision | 0.417 | 0.864 | — |
| **contacts on the exact annotated frame** | **0** | **18** | 45 |
| stroke CLASSIFIED | 7 | **35** | 30 |
| stroke UNKNOWN (below 0.5) | 3 | 5 | 12 |
| stroke NO_HITTER_ASSOCIATION | 2 | 4 | 3 |
| stroke gradeable against ground truth | **0** | **16** | 30 |
| **stroke accuracy on graded** | **not measurable** | **0.6875** | **0.7667** |

### Why the rule-based arm's accuracy is null and not zero

Not one of its 12 contact frames coincided with an annotated contact frame, so there is nothing
to compare. Publishing 0.0 would have asserted that the classifier got them wrong; publishing
`null` states that the question could not be asked. A frame-tolerant join would have
manufactured a number, and the earlier report declined to do that. That decision is preserved
here.

### Why only 16 of 44 learned contacts are gradeable

Grading requires an **exact** frame match, because the annotation supplies a label for one
frame. 18 of the 44 predicted contacts hit the exact frame; 16 of those 18 also carried a
stroke label (the other 2 returned `NO_HITTER_ASSOCIATION` or fell below the confidence
threshold). Under the ±5 frame tolerance the contact layer is measured with, 38 of 44 are
correct — but the grading join is deliberately stricter than the detection metric, and the two
numbers are not interchangeable.

This is why the gradeable count rose from 0 to 16 rather than to 38: **the join is exact and
the detector's mean timing error is 0.97 frames on live perception.** Tightening the timing
further would increase the gradeable count without changing the detector's recall.

### UNKNOWN is a refusal, not a failure

The classifier returned UNKNOWN for 5 of 44 learned contacts (11%) and 12 of 45 annotated ones
(27%). It declines below 0.5 rather than emitting its best guess. The *lower* UNKNOWN rate on
the learned arm is not evidence the learned contacts are better inputs — the two sets of frames
are different, and a contact the detector missed cannot contribute an UNKNOWN.

---

## 4. Live perception versus the annotation corpus

Three measurements of the same classifier on the same video, differing in evidence:

| evidence | contacts | accuracy |
|---|---|---|
| annotation corpus pose + shuttle, whole video | annotated | **0.838** (`stroke_evaluation_report.md`) |
| live perception pose + shuttle, 110 s window | annotated | **0.767** |
| live perception pose + shuttle, 110 s window | **learned** | **0.688** |

Two separable costs, each measured rather than assumed:

- **0.838 → 0.767 is the cost of live detector output** versus curated annotation, on
  identical contacts. Live pose is materially worse: 1,692 of 5,765 live pose rows in this
  window (29.3%) carry no usable wrist keypoint, against 0 of 7,916 corpus rows.
- **0.767 → 0.688 is the cost of detected rather than annotated contacts**, on identical
  evidence. It is measured on 16 contacts, so its width is large: at n=16 a 0.688 estimate has
  a 95% interval of roughly ±0.23. It should not be quoted as a precise figure.

---

## 5. Labels are the classifier's own, unchanged

The 12 labels emitted are exactly those the trained checkpoint was fitted on:

`block`, `clear`, `drive`, `drop`, `flick_serve`, `lift`, `net_kill`, `net_shot`, `press`,
`push`, `serve`, `smash`.

`high_serve` and `low_serve` **do not exist in BFMD** — the corpus carries a generic `serve`
(833 instances) and `flick_serve` (85). No label was renamed, merged or invented to match an
external taxonomy, and every stroke record carries `source_dataset: BFMD`,
`classification_mode: source_specific` and `unified_label: null`.

---

## 6. What this does not establish

1. **16 gradeable contacts is a small sample.** The end-to-end 0.688 is the weakest-supported
   number in this report and is stated with its count everywhere it appears.
2. **One window of one held-out video.** 110 seconds, 4 rallies.
3. **The stroke classifier's own accuracy is not re-established here.** That is
   `reports/stroke_evaluation_report.md`; this report measures only what changes when the
   contact source changes.
4. **Confidence is an uncalibrated softmax maximum.** Every record says so, and the overlay
   prints `uncal` beside it.
5. **Nothing here is validated.** Every record carries `validation_status: NOT_VALIDATED`.
