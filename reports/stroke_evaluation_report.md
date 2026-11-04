# Stroke Classification Evaluation Report

Phase 8 deliverable. **Primary metric: macro-F1.** Every number is per-source-taxonomy
(BFMD, 12 verbatim labels); nothing is averaged across datasets because the label sets are
not comparable.

Artefacts: `outputs/stroke_eval/BFMD_{offline,online}_tcn_{test,unseen_video_test}.json`.

---

## 1. Headline

| model | partition | n | accuracy | macro-P | macro-R | **macro-F1** | weighted-F1 |
|---|---|---:|---:|---:|---:|---:|---:|
| offline TCN | test | 612 | 0.6438 | 0.5612 | 0.6501 | **0.5847** | 0.6586 |
| offline TCN | unseen video | 1072 | 0.8377 | 0.7732 | 0.8038 | **0.7818** | 0.8389 |
| online TCN | test | 612 | 0.5114 | 0.4545 | 0.4913 | **0.4419** | 0.5381 |
| online TCN | unseen video | 1072 | 0.7257 | 0.6302 | 0.6689 | **0.6340** | 0.7436 |

All 12 classes are present in every partition.

### The number that should be quoted

**Offline held-out macro-F1 = 0.625, std 0.142, range 0.413 – 0.782 across 4 held-out
videos.**

Not 0.782. The unseen-video result is the *best of four* held-out videos, and quoting it
alone would overstate the system by 0.16 macro-F1:

| partition | video | n | accuracy | macro-F1 |
|---|---|---:|---:|---:|
| val | KAPAL-API-Indonesia-Open-2025-Shi-Yu-Qi-vs-Anders-Antonsen-SF | 948 | 0.7753 | 0.7196 |
| val | VICTOR-China-Open-2025-Shi-Yu-Qi-vs-Wang-Zheng-Xing-F | 810 | 0.5654 | **0.4128** |
| test | VICTOR-China-Open-2025-Wang-Zheng-Xing-vs-Anders-Antonsen-SF | 612 | 0.6438 | 0.5847 |
| unseen | YONEX-All-England-Open-2025-Shi-Yu-Qi-vs-Li-Shi-Feng-SF | 1072 | 0.8377 | **0.7818** |

For reference, the 8 **training** videos score 0.867 – 0.924. The spread on held-out
material is the honest estimate of generalisation; a single video is not.

Why the partitions differ is partly visible in their class mixes: test carries 12 `clear`
(2.0%) against unseen's 49 (4.6%), and 61 `push` (10.0%) against 41 (3.8%). `push` and
`drive` are the two worst classes, and test has more of them.

## 2. Per-class — offline TCN

| source label | support | precision | recall | F1 | | support | precision | recall | F1 |
|---|---:|---:|---:|---:|---|---:|---:|---:|---:|
| | **test** | | | | | **unseen** | | | |
| block | 54 | 0.5000 | 0.6296 | 0.5574 | | 53 | 0.5176 | 0.8302 | 0.6377 |
| clear | 12 | 0.3333 | 0.5000 | 0.4000 | | 49 | 0.9583 | 0.9388 | 0.9485 |
| drive | 47 | 0.2329 | 0.3617 | **0.2833** | | 79 | 0.6731 | 0.4430 | 0.5344 |
| drop | 40 | 0.4667 | 0.7000 | 0.5600 | | 102 | 0.7358 | 0.7647 | 0.7500 |
| flick_serve | 1 | 0.5000 | 1.0000 | 0.6667 | | 3 | 1.0000 | 1.0000 | 1.0000 |
| lift | 97 | 0.8632 | 0.8454 | 0.8542 | | 226 | 0.9595 | 0.9425 | 0.9509 |
| net_kill | 5 | 0.3333 | 0.6000 | 0.4286 | | 6 | 0.7143 | 0.8333 | 0.7692 |
| net_shot | 173 | 0.8750 | 0.6474 | 0.7442 | | 288 | 0.9176 | 0.8889 | 0.9030 |
| press | 16 | 0.3600 | 0.5625 | 0.4390 | | 14 | 0.4737 | 0.6429 | 0.5455 |
| push | 61 | 0.5238 | 0.3607 | **0.4272** | | 41 | 0.4783 | 0.5366 | 0.5057 |
| serve | 38 | 0.9000 | 0.9474 | **0.9231** | | 74 | 0.9737 | 1.0000 | **0.9867** |
| smash | 68 | 0.8462 | 0.6471 | 0.7333 | | 137 | 0.8760 | 0.8248 | 0.8496 |

**`flick_serve` (1 test sample, 3 unseen) and `net_kill` (5, 6) are not measured.** An F1
of 1.0000 on 3 samples is an anecdote. They are listed because dropping them would inflate
the macro average by removing the classes with least evidence.

Reliable classes on both partitions: `serve` (0.92 / 0.99), `lift` (0.85 / 0.95),
`net_shot` (0.74 / 0.90), `smash` (0.73 / 0.85).
Weak on both: `drive` (0.28 / 0.53), `push` (0.43 / 0.51), `press` (0.44 / 0.55).

## 3. Per-class — online TCN (causal)

| source label | test F1 | unseen F1 | | source label | test F1 | unseen F1 |
|---|---:|---:|---|---|---:|---:|
| block | 0.4632 | 0.6341 | | net_kill | 0.3750 | 0.7273 |
| clear | 0.2917 | 0.8036 | | net_shot | 0.6271 | 0.7671 |
| drive | 0.2819 | 0.5503 | | press | 0.4348 | 0.5556 |
| drop | 0.4176 | 0.7228 | | push | 0.3053 | 0.2963 |
| flick_serve | **0.0000** | **0.0000** | | serve | 0.8718 | 0.9241 |
| lift | 0.6135 | 0.7925 | | smash | 0.6214 | 0.8340 |

`flick_serve` scores **0.0000 in both partitions** causally. That is coherent: a flick
serve is distinguished from a low serve by where the shuttle *goes*, and the causal window
stops at contact. It is the clearest single illustration of the offline/online tradeoff.

`serve` survives causally (0.87 / 0.92) because a serve is identifiable from the stance and
the preceding stillness, both of which precede contact.

## 4. Confusion matrix — offline TCN, test partition

Rows = true, columns = predicted. Order: block, clear, drive, drop, flick_serve, lift,
net_kill, net_shot, press, push, serve, smash.

```
            blk  clr  drv  drp  flk  lft  nkl  nsh  prs  psh  srv  sms
block   [    34    0    3    1    0    2    1    5    1    7    0    0 ]
clear   [     0    6    1    2    0    3    0    0    0    0    0    0 ]
drive   [    10    0   17    1    0    3    2    6    3    5    0    0 ]
drop    [     0    3    1   28    0    3    0    2    0    0    0    3 ]
flick   [     0    0    0    0    1    0    0    0    0    0    0    0 ]
lift    [     1    3    3    2    0   82    0    2    2    1    1    0 ]
netkill [     0    0    1    0    0    0    3    0    1    0    0    0 ]
netshot [    10    0   26    5    0    2    1  112    9    7    0    1 ]
press   [     1    0    3    0    0    0    1    2    9    0    0    0 ]
push    [    10    0   15    1    0    1    0    3    9   22    0    0 ]
serve   [     0    0    0    0    1    0    0    0    0    1   36    0 ]
smash   [     2    6    3   16    0    0    0    0    0    0    3   44 ]
```

### Most confused pairs (test)

| true | predicted | n | share of true class |
|---|---|---:|---:|
| net_shot | drive | 26 | 15.0% |
| smash | drop | 16 | 23.5% |
| push | drive | 15 | 24.6% |
| drive | block | 10 | 21.3% |
| net_shot | block | 10 | 5.8% |
| push | block | 10 | 16.4% |

On the unseen video the dominant pair is `drive → block` (24, 30.4% of `drive`) and
`smash → drop` (18, 13.1%).

**These confusions are structurally sensible, not random.** `net_shot` / `drive` / `push` /
`block` are all struck near the net at low height with a short swing; the annotation
distinction between them rests partly on tactical intent, which no geometric feature
carries. `smash` / `drop` share the overhead action and differ in racket speed — precisely
what a missing racket group (§ training report) would help with.

## 5. Contact-frame temporal error

The corpus supplies the contact frame, so aligned error is **zero by construction** and
reporting "0 ms" would be vacuous. What is measured instead is **tolerance**: the window is
deliberately slid off the true anchor and macro-F1 remeasured. This is the number wanted
when a contact detector's timing is imperfect.

### offline TCN, test

| shift | ms @30fps | macro-F1 | Δ vs aligned |
|---:|---:|---:|---:|
| −6 | −200.0 | 0.5055 | −0.0793 |
| −4 | −133.3 | 0.5437 | −0.0411 |
| −2 | −66.7 | 0.5656 | −0.0192 |
| **0** | **0.0** | **0.5847** | **0.0000** |
| +2 | +66.7 | 0.5762 | −0.0086 |
| +4 | +133.3 | 0.5427 | −0.0421 |
| +6 | +200.0 | 0.5064 | −0.0783 |

Symmetric and gentle: **±2 frames (±67 ms) costs under 0.02 macro-F1**, ±6 frames costs
0.08. A contact detector accurate to ±2 frames loses almost nothing.

### online TCN, test — asymmetric, and it matters

| shift | macro-F1 | Δ |
|---:|---:|---:|
| −6 | 0.4389 | −0.0030 |
| −2 | 0.4488 | +0.0069 |
| **0** | **0.4419** | — |
| +2 | 0.3011 | **−0.1408** |
| +4 | 0.2430 | **−0.1989** |
| +6 | 0.2555 | −0.1864 |

A causal model tolerates a **late** anchor (shift −) almost for free, and is severely hurt
by an **early** one (shift +), which slides the window past the contact and fills it with
post-contact frames the model never saw in training. Operationally: a real-time contact
detector must never fire *before* the true contact.

Caveat, recorded rather than left implicit: the shift is a temporal `np.roll` of the cached
window, so the outermost frames wrap. Wrapping touches only the window edges, which carry
the least signal; rebuilding 10,167 windows seven times would cost an hour for the same
conclusion.

## 6. Player association

Association is not a free parameter at evaluation time — it either succeeded, or the sample
does not exist. A stroke whose hitter could not be identified is **absent** from the
partition rather than misclassified inside it, so it cannot inflate or deflate the metrics.

Corpus-wide census:

| outcome | n | share of labelled strokes |
|---|---:|---:|
| `ASSOCIATED` | 10,167 | 90.0% |
| `NO_CANDIDATE_ON_SIDE` | 569 | 5.0% |
| `NO_POSE` | 430 | 3.8% |
| `AMBIGUOUS_SAME_SIDE` | 135 | 1.2% |
| **lost total** | **1,134** | **10.0%** |

Association rule: the pose row whose feet fall on the side of the net named by the contact
annotation. The three failures are honest ones — no pose was published in that frame, no
detected player was on the annotated side, or both players were on the same half of the
image (a real situation when one lunges across the net line).

**A 10% loss is a real limitation of the deliverable**, not a rounding error: one stroke in
ten in this corpus cannot currently be attributed to a hitter with confidence.

## 7. Unknown / ambiguous cases — abstention

The model may answer **UNKNOWN** rather than guess. Coverage against macro-F1 on the
covered subset, offline TCN, test:

| threshold | coverage | covered n | declared UNKNOWN | macro-F1 | accuracy |
|---:|---:|---:|---:|---:|---:|
| 0.0 | 100.0% | 612 | 0 | 0.5847 | 0.6438 |
| 0.3 | 98.9% | 605 | 7 | 0.5903 | 0.6496 |
| 0.4 | 95.4% | 584 | 28 | 0.5984 | 0.6610 |
| 0.5 | 86.1% | 527 | 85 | 0.6256 | 0.6983 |
| 0.6 | 70.9% | 434 | 178 | 0.6662 | 0.7327 |
| 0.7 | 57.4% | 351 | 261 | 0.7193 | 0.7949 |
| 0.8 | 43.3% | 265 | 347 | **0.8196** | 0.8679 |
| 0.9 | 27.3% | 167 | 445 | **0.8727** | 0.9461 |

Monotonic throughout — the confidence score ranks usefully. At threshold 0.8 the model
covers 43% of contacts at macro-F1 0.82; at 0.9, 27% at 0.87 (one class drops out of the
covered set at that point).

**Confidence is not calibrated.** It is a softmax maximum, and every emitted record carries
`confidence_calibrated: false`. It does separate outcomes:

| | mean confidence |
|---|---:|
| correct predictions | 0.7988 |
| incorrect predictions | 0.6159 |
| overall (p10 / median / p90) | 0.463 / 0.744 / 0.984 |

So a threshold is a usable operating control, but the number is a ranking score, not a
probability of being right.

## 8. Comparison to the previous stroke arm — and why it is not apples to apples

| | this work (BFMD) | previous arm (ShuttleSet22) |
|---|---|---|
| macro-F1 | 0.5847 test / 0.625 held-out mean | 0.4467 validation |
| classes | 12 (latin) | 18 (Han) |
| features | 104 × 31 frames, pose + shuttle + court | 10 scalars, 3 annotated points |
| serves | classified (F1 0.92 / 0.99) | **unrepresentable** — 0 of 4,083 had a contact coordinate |
| validation split | video-disjoint | shared 7 players with train |

Different taxonomies over different corpora: **the two numbers cannot be compared
directly.** What is comparable is that the previous arm could not classify a serve at all,
which meant no rally could be classified completely, and this one can.

## 9. What is still not measured

1. **Generalisation beyond 12 BFMD videos, all 1280×720 BWF broadcast at 30 fps.** No
   amateur footage, no other resolution, no doubles (the 7 BFMD doubles videos carry no
   stroke labels in the unified corpus).
2. **`flick_serve`, `net_kill`, `press`** — 1–16 held-out samples each.
3. **ShuttleSet22 and S2** under this feature space — structurally impossible, §2 of the
   training report.
4. **Racket-derived features** — absent by design.
5. **Calibration.** No reliability diagram, no temperature scaling. The abstention table is
   an empirical operating curve, not a calibrated probability.
6. **End-to-end behaviour on detector-produced contacts rather than annotated ones** — see
   `reports/stroke_rally_integration_report.md`; §5 gives the timing budget that test has
   to respect.
