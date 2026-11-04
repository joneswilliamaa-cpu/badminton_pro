# Contact detection — evaluation report

Event-level contact detection, measured on the same protocol the 27% baseline was measured on,
plus the per-stroke breakdown Phase 12 asks for and the player association validation Phase 11
asks for.

Reproduce with:

```
.venv313/Scripts/python.exe -m src.contact.fit_association
.venv313/Scripts/python.exe scripts/eval_contact_events.py --mode offline --half 15
```

Artefacts: `outputs/contact_eval/contact_offline_h15_tcn_E_full_events.json`,
`outputs/contact/side_emission_report.json`.

---

## 1. Headline

**Event recall on the held-out unseen video rose from 0.27 to 0.931, at precision 0.948 and
F1 0.939, with a mean timing error of 0.54 frames (18 ms) and 100% of matched contacts within
5 frames.** The per-stroke recall skew that made the old detector unusable — smash 0.24, clear
0.23, serve 0.24 — is gone; the worst stroke on the unseen video is now serve at 0.835.

The detector uses **no racket features at all**, which is why it does not inherit the racket
dependency that the previous design's decisive gate rested on.

---

## 2. The protocol, stated before the numbers

| | |
|---|---|
| level | **EVENT**, after temporal NMS. Directly comparable to the 27% baseline |
| matching | one-to-one, greedy by smallest distance, each side claimed at most once |
| tolerance | **5 frames** (167 ms at 30 fps) |
| why 5 frames | the stroke classifier is the consumer. Its own jitter study (`reports/stroke_evaluation_report.md` §5) measures under 0.02 macro-F1 lost at ±2 frames and 0.08 at ±6. 5 frames is the band inside which a contact is still useful downstream, which is what a tolerance should mean |
| threshold | **0.80**, calibrated on validation only, by the declared rule "best F1 among thresholds with event recall ≥ 0.80" |
| threshold ever tuned on test or unseen? | **no.** One pass each, at the validation-calibrated value |
| unit of independence | video. Per-video spread is reported next to every pooled number |
| candidate bound | a frame is scored when a shuttle detection exists within 3 frames of it. Costs are reported per run as `frames_not_scored` |

---

## 3. Results

| | val (2 videos) | test (1 video) | **unseen video (1)** |
|---|---|---|---|
| annotated contacts | 1,998 | 680 | **1,302** |
| predicted events | 1,947 | 670 | **1,279** |
| precision | 0.9219 | 0.9045 | **0.9476** |
| **recall** | **0.8984** | **0.8912** | **0.9309** |
| F1 | 0.9100 | 0.8978 | **0.9392** |
| timing MAE | 0.697 f (23.2 ms) | 0.680 f (22.7 ms) | **0.542 f (18.1 ms)** |
| within ±1 frame | 0.884 | 0.875 | **0.921** |
| within ±2 | 0.953 | 0.947 | 0.970 |
| within ±3 | 0.979 | 0.977 | 0.986 |
| within ±5 | 1.000 | 1.000 | 1.000 |
| recall per video (mean / min / max) | 0.895 / 0.844 / 0.946 | — | — |

The unseen video scores **higher** than validation and test. That is not a tuning artefact —
the threshold came from validation and the unseen video was read once — it is a property of the
footage: this match has the cleanest wide-shot camera work of the twelve, and the validation
pair includes the worst. The per-video validation spread (0.844 to 0.946, std 0.051) is the
honest width of the estimate, and the unseen result sits inside it.

### Against the baseline

| | old rule-based layer | this detector |
|---|---|---|
| unseen-window recall | 12 of 45 = **0.27** | **0.931** on the whole video |
| contacts landing on the exact annotated frame | **0 of 12** | 921 of 1,302 within ±1 frame |
| racket detections required | yes, decisive | **no** |
| learned component | none | 167,810-parameter TCN |

§7 re-measures the old layer under the repository's own **calibrated** configuration, because
the 27% was produced with uncalibrated values and the two effects have to be separated before
the comparison means anything.

---

## 4. Per-stroke recall — the question Phase 12 calls extremely important

Unseen video, in ascending order of recall.

| stroke | annotated | matched | recall | old detector |
|---|---|---|---|---|
| **serve** | 97 | 81 | **0.835** | 0.24 |
| drive | 105 | 90 | 0.857 | — |
| net_kill | 8 | 7 | 0.875 | — |
| smash | 167 | 154 | 0.922 | 0.24 |
| clear | 58 | 54 | 0.931 | 0.23 |
| press | 16 | 15 | 0.938 | — |
| push | 51 | 48 | 0.941 | — |
| net_shot | 337 | 320 | 0.950 | — |
| block | 84 | 80 | 0.952 | — |
| lift | 262 | 250 | 0.954 | — |
| drop | 114 | 110 | 0.965 | — |
| flick_serve | 3 | 3 | 1.000 | — |

**Yes, one stroke type is systematically worse, and it is the serve.** It is the worst class on
all three partitions — 0.610 on validation, 0.726 on test, 0.835 on unseen — which makes it a
property of the class and not of one video. The mechanism is visible in the feature design: a
serve has **no pre-contact shuttle trajectory**, because the shuttle is stationary in the
server's hand until the instant of contact. Roughly half the evidence the model relies on for
every other stroke is structurally absent, and the model recovers the serve from the
post-contact departure alone.

`flick_serve` reaching 1.000 on three examples is not evidence of anything; the class has 85
instances corpus-wide and the sample here cannot support a rate.

`drive` at 0.857 is the second-worst and has a different cause: a drive is a flat exchange with
the smallest direction change of any stroke, so it is the class whose trajectory signature is
closest to no contact at all.

### Contrast with the old skew

The old detector's failures were concentrated in exactly the strokes a coach cares most about —
it missed 76% of smashes, 77% of clears and 76% of serves — because those are struck furthest
from the body, where a racket-proximity gate is least reliable. That skew is gone: the spread
across classes is now 0.835 to 0.965, and the two weakest classes are weak for reasons that are
explained by the evidence available rather than by the detector's geometry.

---

## 5. Player association (Phase 11)

Validated through the court **side**, because the pose rows carry no player identity while
every contact annotation carries a side. The corpus makes side the only checkable target:
`player_id` alternates sides across games, so a `player_id` match would be measuring end
changes rather than association.

### What was measured, in the order things were ruled out

Every number on TRAIN videos, at annotated contact frames.

| rule | side accuracy |
|---|---|
| nearest player box centre | forbidden by Phase 11 — and 0.60 anyway |
| nearest **feet** | 0.51 – 0.60, i.e. chance |
| shuttle court side | 0.51 |
| shuttle image y vs feet midpoint | 0.51 |
| shuttle departure direction alone | 0.63 |
| shuttle approach direction alone | 0.56 |
| nearest **wrist**, court coordinates | 0.6297 |
| nearest wrist, **image pixels**, contact frame | 0.7450 |
| nearest wrist, image pixels, ±2 frame window | 0.7490 |
| + elbow as well as wrist | 0.7474 → no gain, dropped |
| + normalised by player box height | 0.7825 |
| calibrated logistic over all cues | 0.8300 per contact (leave-one-video-out) |
| **+ alternation, decoded by Viterbi** | **0.8925 side accuracy (leave-one-video-out)** |

**Court coordinates are wrong for the shuttle, and this is not a bug to fix back.** The
homography maps the ground plane; the shuttle at contact is airborne. Measured over the 1,255
annotated contacts on the unseen video, shuttle `court_y` has median −0.201, p10 −1.284 and
minimum −7.591, and **98.88% of contacts project into the `top` half regardless of who hit**.
The first implementation scored 0.6297 for exactly this reason. Distances are therefore measured
in image pixels, and the reason is recorded in `src/contact/association.py` so it survives.

### Alternation, and why a Viterbi rather than two hypotheses

Consecutive contacts inside a rally are on opposite sides **2,751 times out of 2,756 (0.9982)**
in the annotations and 6,205 of 6,237 (0.9949) among this detector's own predictions. The
shuttle must cross the net between strikes, so this is a property of singles play, not a fitted
parameter.

Strict alternation reduces a rally to two hypotheses and was the first implementation. It
reached 0.820 on the unseen video against the 0.894 measured at annotated frames, and the gap
has a single cause: **the detector emits insertions.** At 4.2% false positives, roughly a third
of eight-contact rallies contain one, and under strict alternation one insertion inverts the
assigned side of every contact after it.

So `P(same side | frame gap)` was measured between consecutive **predictions** on train — 6,855
pairs, false positives included — and it is U-shaped:

| frame gap | 0–10 | 10–12 | 12–15 | 15–20 | 20–25 | 25–30 | 30–40 | 40–55 | 55+ |
|---|---|---|---|---|---|---|---|---|---|
| P(same side) | 0.438 | 0.185 | 0.088 | 0.067 | 0.036 | **0.025** | 0.036 | 0.048 | 0.157 |
| pairs | 32 | 162 | 580 | 966 | 1,400 | 1,538 | 1,442 | 646 | 89 |

Both arms have a physical reading: a **short** gap cannot be a real exchange, so one of the pair
is spurious and they belong to the same strike; a **long** gap means a contact in between was
missed, so the observed pair can legitimately share a side. The minimum at 25–30 frames is the
genuine alternation regime. A two-state Viterbi over this table absorbs an insertion instead of
inverting the remainder of the rally.

### Result

| | val | test | **unseen** |
|---|---|---|---|
| geometric cue alone (abstaining) | 0.7209 | 0.7372 | 0.6877 |
| **+ alternation, Viterbi** | **0.8334** | **0.8498** | **0.8531** |
| contacts scored | 1,795 | 606 | 1,212 |

All three rows are measured on **annotation-corpus** pose and shuttle. On **live perception**
evidence over a 110-second window of the same unseen video it falls to **0.526 on 38 matched
contacts** (±0.16 at 95%), and the cause is pose quality rather than the association rule: 1,692
of 5,765 live pose rows in that window (29.3%) carry no usable wrist keypoint, against 0 of 7,916
corpus rows. The emission abstains on those contacts — the feature lands on its training mean —
so the chain assigns them from their neighbours alone. See
`reports/end_to_end_stroke_report.md` §4 and `reports/final_event_pipeline_report.md` §5.

### Why 0.85 and not 0.99, stated rather than hidden

If the per-contact errors were independent, pooling eight of them at 0.83 would put the phase
decision above 0.96. Measured phase accuracy is 0.893, and **it stops improving past a chain
length of about four** — chains of 6 score 0.957, chains of 12 or more score 0.902. The errors
are correlated inside a rally: the same two players, in the same part of the court, with the
same pose quality, for the whole exchange.

Two of the eight train videos carry per-contact evidence of only 0.717 and 0.764 and account for
most of the loss (side accuracy 0.755 and 0.839 against 0.93+ for the best three). This was
checked for a geometry bug and **is not one**: accuracy is flat across games and across the
video, and the court quads are sane. It is reported as a property of the evidence.

Chain boundaries are also not the limit. Within-rally contact gaps reach at most 4.867 s and
across-rally gaps start at 10.367 s — the distributions do not overlap, so the 6.0 s threshold
recovers the annotated rallies exactly. Substituting the annotated `rally_id` for the gap rule
changes side accuracy by **+0.004**.

### What the association does not claim

- `player_confidence` is a Viterbi posterior under a measured transition, **not** a calibrated
  probability. Every record carries `confidence_calibrated: false`.
- A pose row is never renamed a person. `player_id` is populated only when the caller supplies
  a mapping.
- The emission is fitted at **annotated** contact frames and applied at **predicted** ones. The
  cost of that shift is not assumed: it is the 0.893 → 0.853 difference above, and it is
  reported.

---

## 6. Accounting — what was not scored, and why

From the unseen-video run:

| | |
|---|---|
| candidate frames | bounded by "a shuttle detection within 3 frames" |
| justification for the bound | 99.86% of annotated contacts have a shuttle detection somewhere in their ±15 window and 96.18% have one on the contact frame itself |
| frames not scored | published per run as `frames_not_scored`, broken down by cause (`no_evidence`, `window_before_zero`) |
| contacts with no usable side evidence | counted, not silently dropped: `feature_missing_rate` is published per feature |

Nothing was discarded for being difficult. The label validation
(`reports/contact_label_validation.md`) accounts for all 11,301 contacts, reports 98.41%
trainable, and records the 1.59% that are not together with the reason.

---

## 7. The rule-based baseline, re-measured under the calibrated configuration

See `reports/contact_detection_failure_audit.md` for why this was necessary and
`outputs/contact_eval/rule_baseline_recheck.json` for the artefact. Summary in
`reports/contact_ablation_report.md` §5.

The short version: the published 27% was produced with the contact thresholds hardcoded in
`scripts/run_stroke_rally_integration.py`, which are **not** the repository's calibrated values
— proximity 0.08 against a locked 0.586, direction change 35.0 against 140.1, confounder
relative-motion 0.35 against 0.025. Both configurations are re-run through the unmodified
component on one shared cached perception run, so a difference between arms is a difference in
the contact layer and nothing else.

---

## 8. Limitations

1. **The offline model needs 15 frames of future evidence** — 0.50 s of latency. A causal model
   is trained and measured (`reports/contact_model_comparison.md` §4) and costs 0.10 frame-level
   F1, almost all of it precision.
2. **Serve recall is the weakest class** at 0.835 on unseen, 0.610 on validation, for a
   structural reason: a serve has no pre-contact trajectory.
3. **Side accuracy is 0.853, not 0.99**, and the residual is correlated within rallies. §5
   states the measurement that establishes this and the two videos that carry it.
4. **Evaluated on 12 BFMD videos, one of them unseen.** One held-out video is one sample; the
   per-video spread on validation is the best available indication of the width.
5. **`serve` and `flick_serve` are the corpus's labels.** No `high_serve` / `low_serve`
   distinction exists in BFMD, so none is emitted.
