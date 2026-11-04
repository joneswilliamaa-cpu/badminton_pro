# Contact inference hardening: design

**For:** engineers and the project owner.

**Headline finding:** the brief assumed the TrackNet-vs-RF-DETR training mismatch was the main problem. On the same frames it explains about 5 points of recall. **Production's court selection explains about 30**: the first valid-flagged homography, unvalidated, is flipped or degenerate on a large share of windows (`CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md`). A per-shot validated court policy is built and isolated, and it is the first experiment in the plan.

**Scope:** engineering and trial integration only.

- **Production is unchanged**, and nothing is enabled, promoted or trained.
- **No contact-performance improvement is claimed.** None can be, without the pre-registered evaluation on new data (`CONTACT_NEXT_EVALUATION_READINESS.md`: NOT_READY).

## 1. Existing safeguards: verified by execution (Phase 1)

| safeguard | how it was verified | result |
|---|---|---|
| PyAV presentation-timestamp mapping | `frame_table` on `0025.mp4` | frame 441 = 17.779 s (vs 17.838 s by `index / 24.722`) |
| timestamp-gap refusal | `time_to_index` at the middle of a gap | refused |
| frame-seek verifier | `verify_opencv_seek(0025.mp4, [440])` | lands on 442; reported, not hidden |
| append-only, hash-chained registry | `data_usage.verify_chain()` | 0 problems (4 entries at the start of the round) |
| plan hash and acceptance | `eval_plan.load()` + `check_acceptance` | plan intact; acceptance equals the bar; no policy change recorded |
| consumed evaluation read once | `final_runs.jsonl` | one start line, one finish line |
| diagnostics and provenance | existing suites | 20/20 and 29/29 pass |
| dashboard runtime path | `CONTACT_RUNTIME_EVIDENCE_AUDIT.md`, re-read | unchanged: the dashboard serves the TCN on live RF-DETR shuttle and ViTPose pose, with timestamps `frame / fps` |

**Nothing was duplicated.** This round extends `timebase.py`, `candidates.py`, `data_usage.py` and `eval_plan.py`, and does not replace them.

## 2. What was built

| piece | file | role |
|---|---|---|
| exact-timestamp frame source | `src/contact_events/trial_reader.py` | `PtsFrameReader` (the same interface as `VideoReader`), `interval_to_indices`, `use_pts_reader` (a scoped swap of the pipeline's reader name) |
| trial inference with warm-up | `src/contact_events/trial_inference.py` | warm-up / scored / context frames in one chronological pass; tracker state; only scored-interval events become results; pts timestamps on every candidate |
| warm-up adequacy and decoder equivalence | `scripts/contact_trial_warmup_sweep.py` | measured on development rallies (`CONTACT_TRACKER_WARMUP_EVALUATION.md`) |
| compatibility analysis | `scripts/contact_model_compatibility.py`, `contact_evidence_decomposition.py`, `contact_court_policy_diagnostics.py` | TrackNet vs RF-DETR; 8-arm court × shuttle × pose decomposition; court-policy diagnostics; score distributions (`CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md`) |
| court-selection policy (experimental) | `src/contact_events/court_policy.py` | per-shot, validated, median court; declines rather than guesses; used by the trial path only |
| feature contract v2 | `src/contact_events/feature_contract_v2.py` | 96 v1 features unchanged, plus an optional racket/wrist branch, evidence-density features and explicit masks (109 features) |
| training-data gate and builder | `src/contact_events/training_data.py`, `scripts/contact_training_data.py` | gate: BLOCKED for every source; builder: dry run only |
| calibration and abstention | `src/contact_events/calibration.py` | Platt fit, reliability, declared abstention rule; refuses training and final-test units |
| trial display | `trial_apps/contact_trial_app.py`, `scripts/contact_trial_run.py` | `CONTACT_TRIAL_DASHBOARD_DESIGN.md` |
| readiness check | `scripts/contact_evaluation_readiness.py` | NOT_READY |

## 3. Candidate model improvements: controlled experiments, designed but not run (Phase 5)

**The gate comes first.** `python scripts/contact_training_data.py gate` reports **BLOCKED for every source**:

- BFMD singles: labels single-annotator; research-only, with no owner training authorization.
- BFMD doubles: the same, and 6 of its videos contain consumed final-test intervals.
- High Serve marks: the same, and 31 of their videos contain consumed final-test intervals.
- External validation and the contact GT corpus: no live perception, and no settled labels.

So **no model was trained, and no winner is chosen.** The brief says to finish the data workflow and report the blocker, and that is done. The builder has been dry-run on the 21 development rallies, which are not consumed:

- 1,577 windows: 156 contacts, 1,143 hard negatives, 256 medium negatives, and 22 negatives at bounces or net hits;
- 109 features each, with 0 windows dropped;
- no tensors written.

**When the gate opens, these are the experiments.** Every one shares the frozen protocol:

- selection on CALIBRATION only;
- one FINAL_TEST read for every arm plus the served baseline;
- an improvement claimed only if the paired match-cluster interval of the difference excludes 0 **and** the bar is met.

| # | experiment | arms | what it tests | controls |
|---|---|---|---|---|
| **E0** | **court selection (first)** | production first-valid court vs `court_policy.shot_consensus` | the dominant measured failure: on held-out windows the court alone moves recall 0.59 → 0.89 with the annotated court and → 0.88 with the policy (`CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md`), which is diagnostic and in-sample for the policy's design | detector, threshold, evidence and warm-up identical; whole-video and per-shot runs both reported; declines counted |
| E1 | **train on inference evidence** (after E0) | (a) served model; (b) the same architecture trained on **live RF-DETR + ViTPose** windows from `training_data.build_windows`; (c) trained on TrackNet then fine-tuned on live | whether matching the training evidence to the served evidence closes the measured gap | same splits, seeds, sampling policy and threshold rule; contacts within 60 frames of a cold start excluded, or perceived with warm-up |
| E2 | **robust temporal features** | v1 features vs v1 plus `evidence.*` density features (frames since shuttle, detections in window) | whether telling the model how much evidence exists reduces mistiming and low scores at sparse evidence | ablation by masking, not slicing (one parameter count) |
| E3 | **racket/wrist branch** | contract v2 with `racket_branch=False` vs `True` | whether racket geometry helps once it is learned from live detections | the branch is masked off in arm A; racket presence alone never decides (shuttle-association lesson: a racket-head false positive scores a perfect 1.0) |
| E4 | **calibrated abstention** | uncalibrated threshold 0.80 vs Platt-calibrated score with an abstention threshold chosen for a target precision **on CALIBRATION** | whether abstention raises precision at an acceptable coverage | `calibration.platt_fit` refuses training and final-test units |
| E5 | **hard cases** | sampling with vs without event negatives (bounce, net hit) and mistiming negatives (±6..15) | whether the "near a true contact" false contacts (most of them) fall | the same positives in both arms |

**The warm-up policy** (`CONTACT_TRACKER_WARMUP_EVALUATION.md`) is a precondition for every experiment: windows must be perceived with tracking warmed up, or the comparison inherits the cold-start confound.

## 4. Data provenance this round

| data | usage | registered |
|---|---|---|
| BFMD doubles development sample (21 rallies) | diagnostics, the builder dry run, the warm-up sweep, the trial display | DEVELOPMENT (earlier round, plus sweep spans this round) |
| BFMD singles held-out windows (its validation, test and unseen videos) | compatibility analysis | DETECTOR_TRAINING (video level); diagnostic only |
| FineBadminton `0025.mp4`: one interval clear of every registered unit | trial display (timestamp gaps; no labels) | DEVELOPMENT, before perception |
| consumed FINAL_TEST units | **none read** | — |

## 5. Production isolation

- **Unchanged by construction:** `config/unified_pipeline.yaml`, `contact_stroke_service.py`, `src/contact/*`, `src/components/video_reader.py`, the checkpoints, the dashboard. Every file is new or is one of this project's own experimental files.
- **Unreachable from production:** the trial modules and `trial_apps/` (test 19).
- **Restored after every use:** the pipeline's reader name (tests 5 and 19).
- **Re-verified at the end of the round:** `contact_stroke_baseline.py verify` and the identity configuration (see the final report).
