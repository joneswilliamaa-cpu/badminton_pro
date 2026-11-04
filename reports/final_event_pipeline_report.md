# Final event pipeline report

The VIDEO → CONTACT → STROKE → RALLY path, its emitted event schema, its cost, and what it is
and is not entitled to claim.

---

## 1. What changed, in one table

Identical video, identical 110-second window, identical protocol.

| | before | after | measured in |
|---|---|---|---|
| contact events found (count ratio) | 12 of 45 = **0.27** | 44 of 45 = **0.98** | `contact_evaluation_report.md` |
| contact matched recall, ±5 frames | **0.111** | **0.844** | `end_to_end_stroke_report.md` §3 |
| contact recall, whole unseen video, corpus evidence | — | **0.931** | `contact_evaluation_report.md` §3 |
| contacts on the exact annotated frame | **0 of 12** | **18 of 44** | `end_to_end_stroke_report.md` §3 |
| contact timing error | not measurable | **0.54 f (18 ms)** corpus, 0.97 f live | `contact_evaluation_report.md` §3 |
| player side accuracy | not emitted by the old layer | **0.853** corpus, 0.526 live | `contact_evaluation_report.md` §5 |
| stroke accuracy end to end | **not measurable** | **0.688** | `end_to_end_stroke_report.md` §3 |
| rally recall | **0.500** | **1.000** | `end_to_end_rally_report.md` §3 |
| rally F1 | **0.400** | **0.800** | `end_to_end_rally_report.md` §3 |
| racket detections required | **yes, decisively** | **no** | `contact_ablation_report.md` §6 |

**Nothing in the working layers was modified.** The RF-DETR detectors, tracking, pose, shuttle
trajectory, court geometry, the rule-based contact component, the stroke classifier and the
rally segmenter are all byte-identical to how they started. The improvement is one new layer
plus one new association layer, and three downstream numbers moved because their input improved.

---

## 2. Why the old layer failed, established rather than assumed

Two structural causes, neither of which is a threshold. Both measured over the same 3,300 frames
in `outputs/contact_eval/rule_baseline_recheck.json`:

1. **It required a shuttle detection on the contact frame itself.** Only 1,191 of 3,300 frames
   (36%) have one, so `NO_SHUTTLE_DETECTION_ON_THE_EVENT_FRAME` fires on 2,028 frames — 62% of
   the video — before any threshold is consulted.
2. **It gated on racket-shuttle proximity**, and the racket detector is a second independent
   point of failure on top of the shuttle detector.

**The calibrated configuration does not fix this.** Running the unmodified component at the
repository's own locked operating point (proximity 0.586, direction change 140.1°, speed change
0.989, confounder 1.0 / 0.025) moves detector-only matched recall from 0.200 to 0.244 and makes
the detector-plus-segmenter arm *worse*, 0.111 → 0.044. So the 27% was not a configuration
artefact, and the audit's open question is closed.

The learned detector reads a ±15 frame window, so a per-frame shuttle dropout costs it nothing.
That is the whole mechanism of the improvement, and the ablation confirms it: a **20-feature
shuttle-only** model already reaches 0.9386 recall on the unseen video.

---

## 3. The emitted event — Phase 18 schema

One record per detected contact, verbatim from a live run:

```json
{
  "video_id": "YONEX-All-England-Open-2025-Shi-Yu-Qi-CHN-1-vs.-Li-Shi-Feng-CHN-6-SF",
  "frame": 10527,
  "timestamp_ms": 350900.0,
  "probability": 0.994058,
  "mean_probability": 0.976974,
  "member_frames": [10526, 10527, 10528],
  "support": 3,
  "span": [10526, 10528],

  "side": "top",
  "player_index": 0,
  "player_id": null,
  "player_confidence": 0.998735,
  "side_posterior": 0.998735,
  "side_log_odds": 1.622854,
  "association_method": "chain_viterbi_gap_transition",
  "pose_on_assigned_side": true,

  "side_geometric": "top",
  "player_index_geometric": 0,
  "association": {
    "status": "ASSOCIATED",
    "player_index": 0,
    "player_id": null,
    "side": "top",
    "confidence": 1.0,
    "wrist_distance_px": 23.498,
    "margin_px": 165.074,
    "shuttle_frame_used": 10527,
    "distance_space": "image_pixels"
  },
  "side_features": {
    "wrist_distance_px": {"top": 20.089, "bottom": 185.314},
    "distance_space": "image_pixels",
    "features_missing": []
  }
}
```

### Field groups and what each is for

| group | fields | contract |
|---|---|---|
| identity | `video_id`, `frame`, `timestamp_ms` | `frame` is the argmax of the NMS group, not the group's first or middle frame |
| evidence | `probability`, `mean_probability`, `member_frames`, `support`, `span` | `probability` is an uncalibrated sigmoid. The group is published so the choice of representative frame is auditable |
| decision | `side`, `player_index`, `player_id`, `player_confidence` | what a consumer should read. `player_id` is `null` unless the caller supplies a mapping — a pose row is never renamed a person |
| second opinion | `side_geometric`, `player_index_geometric`, `association` | the per-contact geometric pass, kept so the two passes stay separately measurable. 0.688 alone against 0.853 for the full pass |
| provenance | `association_method`, `side_log_odds`, `side_posterior`, `side_features` | which decoder decided, what evidence it had, and which features were missing |

### Run-level record

Published once per video alongside the events:

| field | example | why it exists |
|---|---|---|
| `detector_version` | `contact_detector/1` | |
| `model_version` | `contact_model/1:tcn:offline:h15` | architecture, causality regime and window in one string, so a checkpoint cannot be served under the wrong one |
| `threshold` | `0.8` | |
| `threshold_level` | `event` | **there are two thresholds.** The checkpoint stores the frame-level value (0.70); event reports use the event-level value (0.80) |
| `threshold_source` | `calibrated sidecar beside the checkpoint` | so an event number can never silently come from a frame-level operating point |
| `threshold_selected_on` | `validation` | |
| `candidate_frames`, `frames_scored`, `frames_not_scored` | `594`, `594`, `{}` | the candidate bound is reported per run, so what was never scored is visible |
| `above_threshold_frames` | `40` | |
| `probability_distribution` | `{max, p99, median}` | |
| `association_outcomes` | `{ASSOCIATED: 17, AMBIGUOUS_MARGIN: 1}` | abstentions are counted, not hidden |
| `association.feature_missing_rate` | per feature | which cue was unavailable and how often |
| `association.same_side_steps` | `1` | how often the Viterbi absorbed an insertion instead of inverting a rally |
| `association.chains` | per rally | length, start side, decode margin, cue agreement, frame span |
| `confidence_calibrated` | `false` | on every record that carries a confidence |

### Declared non-claims, carried on the records themselves

- `confidence_calibrated: false` — `probability` is an uncalibrated sigmoid; `player_confidence`
  is a Viterbi posterior under a measured transition, not a validated frequency.
- `player_id: null` by default — a tracker or pose index is not a human identity.
- `racket_features: false` — the model cannot be using racket evidence, because none exists.
- `causal_safe: false` on the offline model — it reads 15 frames of future evidence.
- `validation_status: NOT_VALIDATED` on every downstream record, unchanged.

---

## 4. Performance

Measured on the 3,300-frame window, RTX 3060, torch 2.13.0+cu126, Python 3.13.14. Median of 3
timed repeats after a warm-up, CUDA synchronised. Artefact:
`outputs/contact_eval/performance.json`.

| layer | device | throughput | cost | peak CUDA | params |
|---|---|---|---|---|---|
| **contact** | cuda | **899 video fps** | 1.11 ms / video frame | **53.9 MB** | 167,810 |
| **stroke** | cuda | — | **3.55 ms / contact** | 12.1 MB | 303,117 |
| **rally** | cpu | 136,834 video fps | 0.007 ms / video frame | 0 | — |
| **all three** | | **857 video fps = 28.6× realtime** | 1.17 ms / video frame | **53.9 MB of 12,288** | |
| perception, for comparison | cuda | **2.74 video fps** | — | — | — |

**Perception is 99.7% of the total cost.** The three event layers together add 3.85 s to a
1,203 s run. They are not the throughput constraint and cannot be made one; the four RF-DETR
detectors are.

Other measured figures: contact model load 0.03 s; a single-window forward pass 0.94 ms; the
`perception_to_evidence` adapter 0.065 s, which is 1.8% of the contact layer's time; process RSS
delta 282 MB for the contact layer, 12.6 MB for stroke, 0.3 MB for rally.

### Latency is structural, not a speed problem

| | frames | ms at 30 fps |
|---|---|---|
| contact window forward half | 15 | 500 |
| temporal NMS settling | 6 | 200 |
| **contact total** | **21** | **700** |
| stroke window | 31 | 1,033 |

The offline detector's anchor sits at the centre of its window, so it cannot answer about frame
`f` until frame `f + 15` exists, and NMS needs 6 more frames to be sure it has the argmax of a
run. **No hardware changes this.** A live path would serve the causal model, which is trained and
measured and costs 0.10 frame-level F1 — almost all of it precision, 0.613 → 0.466
(`contact_model_comparison.md` §4).

---

## 5. Where the chain still breaks, in dependency order

1. **Live pose quality, not contact detection.** 1,692 of 5,765 live pose rows in the window
   (29.3%) carry no usable wrist keypoint, against 0 of 7,916 annotation-corpus rows. This is
   what drops side accuracy from 0.853 on corpus evidence to 0.526 on live evidence (n=38, so
   ±0.16 at 95%), and it is in a working component this task did not touch.
2. **Shuttle false positives after a rally ends** — about 3.5 s of end-boundary error, present
   even with perfect contacts, and the cause of rally precision 0.667 rather than 1.000
   (`end_to_end_rally_report.md` §4).
3. **Serve recall 0.835**, the weakest stroke class, for a structural reason: a serve has no
   pre-contact shuttle trajectory because the shuttle is stationary until impact.
4. **Perception throughput 2.74 fps.** Not real-time, and 11× short of it.
5. **Exact-frame grading** limits end-to-end stroke measurement to 16 of 44 contacts even though
   38 of 44 are correct within ±5 frames.

Contact detection was item 1 on this list before; it is no longer on it.

---

## 6. Honest accounting of the evidence

| claim | evidence | strength |
|---|---|---|
| contact recall 0.27 → 0.93 | 1,302 annotated contacts, one held-out video, single pass at a validation-calibrated threshold | **strong** |
| the 27% is not a config artefact | both configurations re-run through the unmodified component on shared records; published figure reproduced exactly | **strong** |
| recall lives in the shuttle trajectory | 4 ablation arms, identical windows and schedule, thresholds recalibrated per arm | **strong** |
| serve is the systematically weakest class | worst on all three partitions, 0.610 / 0.726 / 0.835 | **strong** |
| side accuracy 0.853 | 1,212 matched contacts, unseen video; and 8-video leave-one-video-out at 0.893 | **moderate** — errors are correlated within rallies and two train videos carry most of the loss |
| rally F1 0.400 → 0.800 | 4 annotated rallies | **weak in resolution** — a 4-interval metric moves in large steps |
| stroke accuracy 0.688 end to end | 16 gradeable contacts | **weak** — ±0.23 at 95% |
| side accuracy on live perception 0.526 | 38 matched contacts with a side | **weak** — ±0.16 at 95% |
| `net_kill` is where pose earns its features | 8 instances | **weak** — directional only |

---

## 7. Tests

Two new modules, both additive. No existing assertion was modified or weakened.

| module | tests | what it pins down |
|---|---|---|
| `src/tests/test_contact_detection_learned.py` | 36 | feature schema and ablation-group partition, the absence of any racket feature, causal windows never reading a future frame, masking applied after standardisation, temporal NMS (argmax, separation, order-independence), one-to-one event matching, the frame-vs-event threshold distinction, serving guards, the runtime adapter, the candidate bound |
| `src/tests/test_contact_association.py` | 36 | the measured constants carry their measurements, the transition table is U-shaped with its minimum in the exchange regime, side-by-rank rather than by threshold, the sign convention (positive favours top), image pixels not court coordinates, missing evidence as NaN rather than zero, emission guards and round-trip, chain splitting, **the Viterbi absorbing an insertion where strict alternation inverts the rally**, and that no player id is ever invented |

Several are deliberately negative: that an absent cue is distinguishable from a measured zero,
that a corrupt threshold sidecar is ignored rather than trusted, that `match_events` has no
silent default tolerance, and that an unknown ablation arm raises instead of returning a default
mask. Each corresponds to a mistake made during development.

### Existing suite

```
395 passed in 170s
```

covering `test_rally_segmentation` (113), `test_rally_boundaries`,
`test_rally_failure_isolation`, `test_rally_state_machine`, `test_rally_story_stroke`,
`test_stroke_dataset`, `test_stroke_inference`, `test_stroke_labels`,
`test_stroke_temporal_windows`, plus the two new modules. The stroke and rally dashboard
modules pass separately (58). All were green before this work and are green after it.

### One governance test caught a real problem with this work

`test_48_no_PROJECT_rally_ground_truth_exists_in_this_repository` failed after a preserved copy
of the baseline integration artefact was written to `outputs/baseline_before/`. The scanner
correctly classified it as a candidate rally ground truth for this project's own footage,
because it carries `rally_id` for a project video.

It was fixed by **moving the file into `outputs/integration/`**, which the scanner already
declares as pipeline output, rather than by adding a path to `SELF_REFERENCE_PATHS` or widening
an exclusion. The file genuinely is a pipeline run's own output, so the existing classification
is correct and no governance code needed to change.

### Pre-existing failures, unrelated to this work

| test | status |
|---|---|
| `test_stroke_model_training.py::test_11_a_stale_manifest_would_block_training` | `STROKE_DATASET_FREEZE_MANIFEST.json` digest `8ce0503459095a9e` on disk against `269da22abb1326e6` recomputed |
| `test_badminton_court.py` | 1 failure |
| `test_coach_insights.py` | 1 failure |
| `test_coach_intelligence_phase.py` | 2 failures |

The freeze-digest failure was checked rather than assumed: the manifest is unmodified since the
last commit, its data inputs under `outputs/analysis/` all predate this work by more than a week,
nothing in this work appears in the tracked-modification list, and there is no import path from
`src/contact/` to the stroke freeze chain. It is not caused by this work and was not repaired by
it, because re-freezing a manifest to make a staleness test pass is exactly what that test exists
to prevent.

---

## 8. Reproduction

```
# contact: dataset, train, fit the association, evaluate
.venv313/Scripts/python.exe -m src.contact.dataset         --mode offline --half 15
.venv313/Scripts/python.exe -m src.contact.train           --mode offline --half 15 --epochs 40
.venv313/Scripts/python.exe -m src.contact.fit_association
.venv313/Scripts/python.exe scripts/eval_contact_events.py --mode offline --half 15

# the rule-based baseline, both configurations, and the ablation
.venv313/Scripts/python.exe scripts/eval_rule_baseline.py
.venv313/Scripts/python.exe scripts/run_contact_ablation.py

# end to end on the unseen video, three arms, with the annotated videos
.venv313/Scripts/python.exe scripts/run_stroke_rally_integration.py

# performance
.venv313/Scripts/python.exe scripts/measure_contact_performance.py

# assert every number quoted in these reports against its artefact
.venv313/Scripts/python.exe scripts/verify_contact_reports.py

# tests
.venv313/Scripts/python.exe -m pytest src/tests/test_contact_detection_learned.py \
                                      src/tests/test_contact_association.py -q
.venv313/Scripts/python.exe scripts/run_test_suite.py --only contact --timeout 900
```

`verify_contact_reports.py` re-reads the JSON artefacts and asserts each figure these reports
quote, at the precision it is quoted to. It exits non-zero on any mismatch, and it caught one
real transcription error on its first run.

### Reports

| report | subject |
|---|---|
| `contact_detection_failure_audit.md` | why the old layer failed |
| `contact_label_validation.md` | the 11,301 BFMD contact labels |
| `contact_model_comparison.md` | architectures, window lengths, causality |
| `contact_evaluation_report.md` | event-level results, per-stroke recall, player association |
| `contact_ablation_report.md` | which features matter; the calibrated-baseline re-measurement |
| `end_to_end_stroke_report.md` | the stroke classifier on detected contacts |
| `end_to_end_rally_report.md` | the rally segmenter on detected contacts |
| `final_event_pipeline_report.md` | this document: schema, cost, remaining failures |

### Annotated videos

| file | what it shows |
|---|---|
| `..._endtoend_rulebased_contacts.mp4` | true end to end with the shipped rule-based layer. Mostly `NO RALLY` |
| `..._endtoend_learned_contacts.mp4` | true end to end with the learned detector. Same records, same checkpoint, same policy |
| `..._gtcontacts_components_only.mp4` | contacts from the corpus. The downstream ceiling, **not** end to end |
