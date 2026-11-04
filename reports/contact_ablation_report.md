# Contact detection — ablation report

Which evidence the contact detector's recall actually depends on, and what the rest of the
feature set buys instead.

Reproduce with:

```
.venv313/Scripts/python.exe scripts/run_contact_ablation.py
.venv313/Scripts/python.exe scripts/eval_rule_baseline.py
```

Artefacts: `outputs/contact_eval/contact_ablation.json`,
`outputs/contact_eval/contact_offline_h15_tcn_<arm>_events.json`,
`outputs/contact_eval/rule_baseline_recheck.json`.

---

## 1. Headline

**Recall is almost entirely in the shuttle trajectory. A 20-feature shuttle-only model reaches
0.9386 event recall on the unseen video — higher than the 96-feature model's 0.9309. The other
76 features buy precision (0.897 → 0.948) and timing (0.611 → 0.542 frames), not recall.**

That is the direct answer to "do not assume the problem is model capacity". The quantity that
collapsed from 0.93 to 0.11 in the old detector is recoverable from 17 shuttle features plus 3
context features. The old design's failure was not a missing feature and not a small model; it
was two structural gates, identified in §5.

---

## 2. What was held fixed

| | |
|---|---|
| windows | identical cached tensors, built once |
| split | identical, by video |
| architecture | `tcn` in every arm — the winner of the architecture comparison |
| schedule | identical epochs, learning rate, weight decay, patience, and no seed change |
| masking | applied **after standardisation**, so a removed channel equals its training mean |
| why masking and not re-extraction | the arms must differ only in what the model can see. Rebuilding the dataset per arm would let an indexing difference masquerade as a feature effect |
| why the mean and not zero | on a signed feature a raw zero is a real, informative value. Zeroing after standardisation is the neutral value; zeroing before it is a leak |
| threshold | **recalibrated on validation for every arm, independently.** An arm that sees less is entitled to a different operating point, and reusing the full model's threshold would penalise the weaker arms rather than measure them |

### Feature groups

| group | features | what it is |
|---|---|---|
| `shuttle` | 17 | shuttle position, velocity, acceleration, presence flags |
| `player` | 24 | both players' court position, velocity, signed net distance, box geometry |
| `pose` | 46 | wrist / elbow / shoulder / feet / torso / head keypoints in court space |
| `interaction` | 6 | shuttle-to-player relative geometry |
| `context` | 3 | court validity and evidence-presence flags |
| `racket` | **0** | does not exist. BFMD carries zero racket annotation files |

---

## 3. Results

Event level, tolerance 5 frames, each arm at its own validation-calibrated threshold.

| arm | features | thr | val F1 | test F1 | **unseen recall** | unseen precision | unseen F1 | timing MAE |
|---|---|---|---|---|---|---|---|---|
| `A_shuttle_only` | 20 | 0.80 | 0.8919 | 0.8860 | **0.9386** | 0.8972 | 0.9174 | 0.611 f |
| `B_shuttle_interaction` | 26 | 0.80 | 0.8882 | 0.8778 | **0.9424** | 0.9009 | 0.9212 | 0.638 f |
| `C_player_shuttle` | 50 | 0.75 | 0.9097 | 0.9123 | **0.9424** | 0.9310 | 0.9366 | 0.604 f |
| `E_full` | 96 | 0.80 | 0.9100 | 0.8978 | 0.9309 | **0.9476** | **0.9392** | **0.542 f** |

### Each rung against the one before it, on the unseen video

| rung | Δ recall | Δ precision | Δ F1 | Δ timing |
|---|---|---|---|---|
| A → B (+ interaction, 6 features) | +0.0038 | +0.0037 | +0.0038 | +0.027 f (worse) |
| B → C (+ player, 24 features) | +0.0000 | **+0.0301** | +0.0155 | −0.034 f |
| C → E (+ pose, 46 features) | **−0.0115** | **+0.0167** | +0.0025 | **−0.062 f** |

Three things are worth stating plainly:

1. **Adding pose *reduces* recall** by 0.0115 while raising precision by 0.0167. The full model
   is not uniformly better; it trades recall for precision and timing. The selection rule
   (best F1 subject to recall ≥ 0.80) accepted that trade, and it is the right trade for the
   downstream consumer, which needs the contact frame to be accurate. But it should not be
   described as "more features are better".
2. **The interaction group is not worth its place.** +0.0038 F1 and *worse* timing. It is
   retained only because removing it would change the feature schema every trained checkpoint
   was fitted on, which is a larger change than the 6 features justify.
3. **The player group is where precision comes from** — +0.0301 on its own, the largest single
   jump in the table. Knowing where both players are lets the model reject shuttle direction
   changes that happen nowhere near anybody.

### Per-stroke recall, shuttle-only against full

Unseen video.

| stroke | A_shuttle_only | E_full |
|---|---|---|
| net_kill | **0.625** | **0.875** |
| serve | 0.835 | 0.835 |
| press | 0.875 | 0.938 |
| drive | 0.905 | 0.857 |
| smash | 0.928 | 0.922 |
| push | 0.961 | 0.941 |
| clear | 0.948 | 0.931 |
| block | 0.952 | 0.952 |
| net_shot | 0.955 | 0.950 |
| lift | 0.962 | 0.954 |
| drop | 0.974 | 0.965 |
| flick_serve | 1.000 (n=3) | 1.000 (n=3) |

**`net_kill` is the one class where pose clearly matters: 0.625 → 0.875.** That is the expected
place for it — at a net kill both players are at the net, a metre apart, and the shuttle's
direction change is small and fast. Shuttle evidence alone cannot separate "the shuttle changed
direction near the net" from "somebody at the net hit it". With only 8 net_kills in the window
this is 5 matched against 7, so it is a weak measurement; it is reported because it is the only
place in the table where the pose group earns its 46 features, and because it is consistent with
`press` (0.875 → 0.938), the other close-quarters class.

Everywhere else, shuttle-only is equal or slightly better.

---

## 4. `D_pose_player_shuttle` and `E_full` are the same arm

Asserted in the artefact, not assumed:
`ABLATION_ARMS["D_pose_player_shuttle"] == ABLATION_ARMS["E_full"]` is `True`.

Phase 16's ladder ends D then E, which differ only if a feature group is left to add at E. The
only group that would have distinguished them is **racket**, and this build has no racket
features at all. So D was not trained twice and presented as a second result that happens to
agree with the first; it is recorded as an identity.

This is a consequence of a corpus fact, not a design shortcut: `outputs/contact/contact_label_validation.json`
records `racket.files: 0` and `racket_annotation_available: false` for
`badminton_dataset/unified/annotations/racket`. No racket feature can be supervised here.

---

## 5. The association ablation

Same detector, same events, same frames; only the layer that decides *who* hit changes.
Side accuracy on matched contacts.

| association rule | val | test | **unseen** |
|---|---|---|---|
| geometric nearest wrist in image pixels, abstaining on a small margin | 0.7209 | 0.7372 | 0.6877 |
| + strict alternation, two hypotheses per rally | — | 0.7937 | 0.8201 |
| **+ calibrated emission, gap-dependent Viterbi** | **0.8334** | **0.8498** | **0.8531** |

Run the middle and bottom rows with `--decoder alternating` and `--decoder viterbi`; run the top
row with `--no-alternation`.

The step that matters is the last one, and it is not a modelling flourish: strict alternation
loses 0.033 on the unseen video **because the detector emits insertions**. At a 4.2% false
positive rate, one spurious event inverts the assigned side of every contact after it in the
rally. The measured `P(same side | frame gap)` table lets the decoder absorb an insertion
instead. `reports/contact_evaluation_report.md` §5 carries the table and the two physical
readings of its U shape.

### Feature arms also carry their own side accuracy

From §3's artefacts: A 0.8421, B 0.8321, C 0.8492, E 0.8531 on unseen. The association is
almost independent of which features the *detector* saw, which is the expected result — the
association layer reads pose and shuttle directly and does not consume the detector's features.
The small spread tracks the arms' timing accuracy, because a contact localised to the wrong
frame is associated on the wrong frame's pose.

---

## 6. The rule-based layer, ablated by its own configuration

This is the ablation that answers the audit's question. Same unmodified component, same shared
perception records, only the configuration changes. Full detail in
`outputs/contact_eval/rule_baseline_recheck.json`.

| arm | events | count ratio | matched recall | precision | F1 | exact-frame hits |
|---|---|---|---|---|---|---|
| rule, **uncalibrated**, detector only | 20 | 0.444 | 0.200 | 0.450 | 0.277 | 1 |
| rule, **uncalibrated**, + segmenter | 12 | **0.267** | 0.111 | 0.417 | 0.175 | 0 |
| rule, **CALIBRATED**, detector only | 21 | 0.467 | 0.244 | 0.524 | 0.333 | 0 |
| rule, **CALIBRATED**, + segmenter | 9 | 0.200 | 0.044 | 0.222 | 0.074 | 0 |
| **learned**, same records | 47 | 1.044 | **0.867** | 0.830 | 0.848 | **18** |

The `0.267` reproduces the published 27% exactly, which is what makes the rest of the row
trustworthy.

**The calibrated configuration does not fix it.** Detector-only matched recall rises 0.200 →
0.244; with the segmenter attached it *falls* to 0.044. So the 27% is not a configuration
artefact, and the comparison against the learned detector is a comparison of detectors.

### Why, gate by gate

Gate counts over the 3,300-frame window:

| gate | uncalibrated | calibrated |
|---|---|---|
| `NO_SHUTTLE_DETECTION_ON_THE_EVENT_FRAME` | **2,033** | **2,028** |
| `SHUTTLE_NOT_NEAR_ANY_RACKET_IN_THE_WINDOW` | 1,004 | 857 |
| `NEAR_A_RACKET_BUT_THE_TRAJECTORY_DID_NOT_CHANGE` | 28 | **191** |
| `NO_RACKET_DETECTION_IN_THE_EVENT_WINDOW` | 48 | 47 |

Two structural causes, neither of which is a threshold:

1. **The policy requires a shuttle on the event frame itself.** Only 1,191 of 3,300 frames
   (36%) have one. That single requirement removes about 62% of frames before any threshold is
   consulted. The learned detector reads a ±15 frame window, so a per-frame shuttle dropout
   costs it nothing — which is why it scores 1,740 frames and still finds 0.867 of the contacts.
2. **The calibrated configuration trades one gate for another.** Loosening proximity from 0.08
   to 0.586 lets 147 more windows past that gate, and the stricter trajectory thresholds
   (140.1° and 0.989 against 35.0° and 0.45) then reject 163 more. The net movement in recall
   is small because the binding constraint was never the proximity threshold.

The segmenter's `min_support_count: 2` then demotes single-frame candidates to `AMBIGUOUS`,
which is why the calibrated arm loses more at that stage: its window statuses are 31 `CANDIDATE`
and 38 `AMBIGUOUS`, against 40 and 18 for the uncalibrated arm.

---

## 7. What this ablation does not establish

- **It does not license dropping the pose group.** Pose buys 0.0167 precision, 0.062 frames of
  timing, and 0.25 recall on `net_kill`. The timing matters most: the stroke classifier is the
  consumer and it degrades with contact jitter.
- **`net_kill`, `press` and `flick_serve` conclusions rest on 8, 16 and 3 instances.** They are
  reported with their counts and should not be quoted without them.
- **One held-out video.** Every unseen number in §3 is a single video. The per-video spread on
  validation (recall 0.844 to 0.946) is the best available width.
- **The arms share a random seed and a schedule.** Differences of ±0.004 F1 between adjacent
  rungs are inside run-to-run variation and are described as such rather than ranked.
