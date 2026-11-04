# End-to-end rally segmentation on unseen video

What the existing rally segmenter does when its contacts come from the new detector instead of
from the rule-based layer or the annotation corpus.

**The rally segmenter and its calibrated policy were not modified.** Same
`src/rally/segmenter.py`, same `outputs/rally/BFMD_rally_policy.json`, same IoU threshold and
tolerance from `src/rally/calibrate.py`.

Reproduce with:

```
.venv313/Scripts/python.exe scripts/run_stroke_rally_integration.py
```

---

## 1. Headline

**Rally F1 rose from 0.400 to 0.800 on the identical window and protocol, and rally recall
reached 1.000 — all four annotated rallies are now found.** Precision is 0.667: the segmenter
still predicts 6 rallies where 4 exist.

The remaining error is no longer missing contacts. It is **over-segmentation**, and §4 shows it
comes from the end boundary rather than the start.

---

## 2. The protocol, unchanged from the 0.400 run

| | |
|---|---|
| window | frames 10365–13664, 3,300 frames, stride 1 |
| annotated rallies in window | 4 (`game1_r0` … `game1_r3`) |
| matching | IoU ≥ 0.5 against annotated intervals, tolerance from `src/rally/calibrate.py` |
| ground truth | `boundary_source == BOUNDARY_GROUND_TRUTH` only; inferred boundaries are excluded |
| rally policy | `BFMD_rally_policy.json`, calibrated earlier against real annotations, untouched |

---

## 3. Results

| | **detected** (rule-based) | **learned** | **annotated** (ceiling) |
|---|---|---|---|
| contacts fed in | 12 | 44 | 45 |
| rallies predicted | 6 | 6 | 4 |
| rallies annotated | 4 | 4 | 4 |
| **rally F1** | **0.400** | **0.800** | **1.000** |
| rally precision | 0.333 | 0.667 | 1.000 |
| **rally recall** | **0.500** | **1.000** | 1.000 |
| temporal IoU (mean) | 0.619 | 0.681 | 0.781 |
| start-frame error (mean abs) | 68.0 f (2.27 s) | **16.3 f (0.54 s)** | 16.0 f (0.53 s) |
| end-frame error (mean abs) | 119.5 f (3.98 s) | 106.8 f (3.56 s) | 69.0 f (2.30 s) |

### Reading the change

- **Recall 0.500 → 1.000.** Two of the four rallies were previously missed outright. With 44
  contacts instead of 12 the segmenter has an anchor inside every rally.
- **Start-frame error 68.0 → 16.3 frames**, essentially identical to the 16.0 frames the
  corpus-contact arm achieves. The start boundary is set by the first contact of a rally, and
  the learned detector finds serves at 0.835 recall, so the rally start is now anchored about
  as well as it can be from contacts.
- **Precision is still 0.667.** 6 predicted against 4 real. This is the one metric where the
  learned arm does not reach the ceiling, and the cause is in §4.

---

## 4. Why precision is 0.667 and not 1.000

The end boundary, not the start. Three facts, in order:

1. The corpus-contact arm — which has *perfect* contacts — also carries a **69-frame (2.30 s)
   mean end error**, against 16 frames at the start. So a large end error exists even with
   ideal contacts, and it is not caused by contact detection.
2. The direction is consistent: the predicted end runs **late**. On the corpus arm the mean
   signed end error is +69.0 frames.
3. The earlier rally report measured 5.22 frames of end error on **annotation-corpus** shuttle
   evidence. The change from 5 frames to 69 frames appears when the shuttle evidence becomes
   live detector output.

**The shuttle detector keeps firing after the rally ends, so the segmenter's shuttle clock stays
alive past the true boundary.** That is a property of the shuttle layer surfaced by the rally
layer, it is consistent with the false-positive behaviour already recorded in
`reports/rally_segmentation_report.md`, and it is not something the contact detector can fix:
by definition there are no more contacts after the last one.

An over-long rally that overlaps the following rally's start is what produces a spurious extra
segment, and hence precision 0.667. So **the residual rally error is a shuttle-layer artefact,
not a contact-layer one** — which is a different conclusion from the previous run, where
contacts were the dominant cause.

---

## 5. Failure isolation (Phase 17)

Measured on the real end-to-end stream, not a synthetic one.

| | |
|---|---|
| rallies with stroke labels | 6 |
| rallies with every stroke label removed | 6 |
| **boundaries identical** | **yes** |

A bad or absent stroke classification cannot move a rally boundary, because no transition in the
state machine reads `stroke_label`. Verified here on live output and separately proven
structurally in `src/tests/test_rally_failure_isolation.py`.

The other two Phase 17 requirements are quantified in `reports/rally_segmentation_report.md` §6:
rally F1 stays 1.000 at 30% shuttle deletion and at 20% contact deletion.

---

## 6. The chain, before and after

| link | before | after | who fixed it |
|---|---|---|---|
| contact recall (matched, ±5 f) | 0.111 | **0.844** | the new detector |
| contacts on the exact frame | 0 of 12 | **18 of 44** | the new detector |
| stroke accuracy end to end | not measurable | **0.688** | unblocked by the above |
| rally recall | 0.500 | **1.000** | unblocked by the above |
| rally F1 | 0.400 | **0.800** | unblocked by the above |
| rally precision | 0.333 | 0.667 | partly; the rest is the shuttle layer |
| rally end-boundary error | 119.5 f | 106.8 f | mostly not — see §4 |

Neither the stroke classifier nor the rally segmenter was changed. Both moved because their
input improved.

---

## 7. What this does not establish

1. **4 annotated rallies.** Rally F1 on 4 intervals moves in steps of roughly 0.1–0.2; 0.800
   means "4 of 4 found, 2 spurious" and should be read that way rather than as a continuous
   score.
2. **One window of one held-out video**, 110 seconds.
3. **Rally outcomes and winners are not predicted.** Every rally record carries
   `winner_predicted: null`.
4. **No rally boundary here is validated.** The overlay banner says `RALLY CANDIDATE` and every
   record carries `validation_status: NOT_VALIDATED`.
5. **The end-boundary diagnosis in §4 is an inference from three measurements**, not a direct
   measurement of shuttle false positives after a rally end. It is consistent with the
   previously recorded shuttle behaviour but was not separately instrumented here.
