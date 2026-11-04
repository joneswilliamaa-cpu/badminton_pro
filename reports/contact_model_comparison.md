# Contact detector — model comparison

What was compared, on what evidence, and which comparisons are not fair to make.

All numbers below are **frame level** on the BFMD validation partition, produced by
`src/contact/train.py` and stored in
`outputs/contact_models/contact_<mode>_h<half>_E_full_training_report.json`.
Frame-level numbers are **not comparable** to the 27% baseline or to anything in
`reports/contact_evaluation_report.md`; those are event level, after temporal NMS. The two are
kept apart deliberately, because a frame-level recall counts every frame of a contact's
duration and an event-level recall counts contacts.

Reproduce with:

```
.venv313/Scripts/python.exe -m src.contact.dataset --mode offline --half 15
.venv313/Scripts/python.exe -m src.contact.train   --mode offline --half 15 --epochs 40
.venv313/Scripts/python.exe scripts/show_contact_training.py
```

---

## 1. The protocol, stated before the numbers

| | |
|---|---|
| corpus | BFMD, 12 videos, 11,301 annotated contacts |
| split unit | **video**. Contacts inside one video share players, camera and court annotation, so a contact-level split would put near-duplicates on both sides |
| leakage check | `video_leakage: {videos: 12, overlaps: [], clean: true}` — asserted per run, not assumed |
| test partition read during selection | **no** (`test_partition_read: false`) |
| selection metric | best F1 among thresholds with **recall ≥ 0.80**, declared before training |
| why that metric | the task is a recall problem. Ranking on unconstrained F1 would have selected a high-precision, low-recall model, which is the failure being fixed |
| positives | 7,316 of 74,286 train windows, 9.85% — the natural rate, not resampled |
| negatives | every candidate frame in the window, including the frames immediately adjacent to a contact. No easy-negative sampling |
| racket features | **none, in any model.** BFMD carries 0 racket annotation files, so no racket feature can be supervised on this corpus |

The rule baseline in these tables is a **single-feature** stand-in fitted on the same windows,
not the repository's rule-based component. The real component is re-measured under its own
calibrated configuration in `reports/contact_evaluation_report.md` §7.

---

## 2. Architecture comparison — offline, 31-frame window (h15)

The primary configuration.

| architecture | val F1 | val recall | val precision | val AP | threshold | parameters |
|---|---|---|---|---|---|---|
| **tcn** | **0.6967** | 0.8061 | 0.6134 | **0.8158** | 0.70 | 167,810 |
| gru | 0.6732 | 0.8071 | 0.5774 | 0.7943 | 0.60 | 288,674 |
| mlp | 0.6590 | 0.8041 | 0.5583 | 0.7792 | 0.30 | 590,209 |
| rule (1 feature) | 0.2265 | 0.5521 | 0.1425 | 0.1488 | 0.10 | 1 |

The TCN wins on F1 and AP **with the fewest parameters** — 167,810 against the MLP's 590,209.
That ordering is the argument against a capacity explanation: the smallest model is the best
one, and the largest is the worst of the three learned models. The problem was never capacity;
it was that the previous detector had no learned component at all.

---

## 3. Window length

Same architecture, same split, only the window changes.

| window | frames | val F1 | val recall | val precision | val AP |
|---|---|---|---|---|---|
| h10 | 21 | 0.6788 | 0.8027 | 0.5881 | 0.8144 |
| **h15** | **31** | **0.6967** | 0.8061 | 0.6134 | 0.8158 |
| h20 | 41 | 0.6991 | 0.8087 | 0.6157 | 0.8124 |

h20 is ahead of h15 by 0.0024 F1 and behind it by 0.0034 AP. **That is noise, not a result.**
h15 is kept as primary because it is the cheaper of the two indistinguishable options and
because a 41-frame offline window implies 0.67 s of lookahead against 0.50 s. The real finding
is the h10 → h15 step: +0.018 F1, so the model is using evidence between 10 and 15 frames from
the contact, and it stops gaining after that.

---

## 4. Causality costs about 0.10 F1, and the rule baseline collapses entirely

`online` sees only frames up to and including the anchor. `offline` sees both sides.

| mode | window | val F1 | val recall | val precision | val AP |
|---|---|---|---|---|---|
| offline h15 | 31 (±15) | 0.6967 | 0.8061 | 0.6134 | 0.8158 |
| online h15 | 31 (−30…0) | 0.5930 | 0.8152 | 0.4660 | 0.7363 |

Recall is essentially unchanged (0.8061 → 0.8152 — both are pinned near the 0.80 floor the
selection rule imposes); **precision is what causality costs**, 0.6134 → 0.4660. A contact is
a direction reversal, and half the evidence for a reversal is what happens afterwards. Without
it the model fires on approaches that never reverse.

The single-feature rule baseline scores **F1 = 0.0000** in the causal setting against 0.2265
offline. It is built on a trajectory change, and a trajectory change is not observable before
the trajectory changes. This is reported because it is the clearest available statement of why
the existing rule-based design cannot be made causal by retuning.

**The offline model is what is served and what every other report measures.** The causal model
is trained, measured and kept for a live path; it is not the primary result, and no number in
this project's other reports comes from it.

---

## 5. What each model is allowed to see

| | tcn | gru | mlp | rule |
|---|---|---|---|---|
| temporal structure | dilated causal/acausal convolutions | recurrence | flattened window | single feature |
| features per frame | 96 | 96 | 96 | 1 |
| racket features | 0 | 0 | 0 | 0 |
| player ordering | by court side, top first — symmetric in the two players | same | same | n/a |

The player ordering matters and was a decision, not a detail. Ordering players by **court side**
rather than by "who hit" keeps the feature vector well defined for a detector whose entire job
is to decide whether anyone hit. A hitter-anchored ordering would require knowing the answer in
order to build the input.

---

## 6. Selection audit

| question | answer |
|---|---|
| was the threshold chosen on test or unseen? | no. Frame-level thresholds are chosen on validation; the event-level threshold is recalibrated on validation by `scripts/eval_contact_events.py` |
| was the architecture chosen on test? | no. `test_partition_read: false` in every training report |
| was the window chosen on test? | no — on validation, and §3 records that the choice was within noise |
| is the reported unseen number a single evaluation? | yes, one pass at the validation-calibrated threshold |
| environment | Python 3.13.14, torch 2.13.0+cu126, RTX 3060, Windows 11 |
| training cost | tcn 63 s, gru 47 s, mlp 31 s for the full schedule on h15 |

---

## 7. What this comparison does not establish

- **Nothing about the repository's rule-based component.** The `rule` row is a one-feature
  baseline on the same windows. The real component is a multi-gate policy that needs racket
  detections, and it is measured separately and under its own locked configuration.
- **Nothing about precision at the served operating point.** These are frame-level numbers at
  frame-level thresholds. After temporal NMS the event-level precision on the unseen video is
  0.948, far above the 0.613 frame-level figure, because a contact spans several frames and
  collapsing them removes most of the apparent false positives.
- **Nothing about who hit.** Player association is a separate layer with its own validation;
  see `reports/contact_evaluation_report.md` §5.
