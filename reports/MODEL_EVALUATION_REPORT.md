# Model evaluation report

For engineers, the project owner and the legal reviewer. Date: 2026-11-12.

Technical evaluation is independent of commercial status:

- no model was approved, changed, retrained or re-downloaded;
- the seven core decisions are unchanged: person, racket, shuttle and pose PENDING_EVIDENCE;
  court, contact and stroke REPLACEMENT_REQUIRED;
- all six repository checkpoints matched their registry SHA-256 on disk;
- ViTPose's weights were digest-checked before and after its run (unchanged).

## 1. What data each model could be measured on

| Model | Eligible real data | Measured |
| --- | --- | --- |
| rt.person-detector | licensed pose set: annotated persons only | recall (precision not measurable) |
| rt.racket-detector | none | NOT_EVALUATED_NO_ELIGIBLE_DATA |
| rt.shuttle-detector | none | NOT_EVALUATED_NO_ELIGIBLE_DATA |
| rt.pose-vitpose-b | licensed pose set, leak-free test split | full keypoint accuracy |
| rt.court-keypoints | none (rendered courts only) | SYNTHETIC_ONLY (`COURT_GEOMETRY_EVALUATION.md`) |
| rt.contact-detector | none (generated rallies only) | SYNTHETIC_ONLY (`SHUTTLE_TRAJECTORY_EVALUATION.md`) |
| rt.stroke-classifier | none | NOT_EVALUATED_NO_ELIGIBLE_DATA (`STROKE_CLASSIFICATION_EVALUATION.md`) |

**The licensed pose set** is `roboflow:badminton-pose-estimation-keypoints` v1:

- provenance LICENSED_DATASET, CC BY 4.0, verified 2026-11-10;
- frame content rights NEEDS_REVIEW;
- used for evaluation only.

The numbers say how the models behave on these frames. They are not commercial evidence.

## 2. Pose estimation (ViTPose-B): measured on real, eligible data

**Setup:**

- Test split: 706 annotated persons, 577 images. 12 images that are pixel duplicates of training
  images are excluded.
- Production `PoseEstimator`, unmodified: FP16, batch 4, pinned revision.
- Ground-truth boxes (controlled arm).

The figures reproduce the earlier measurement exactly (AP 0.6446).

**Evidence:**

- `outputs/pose_accuracy/eval_fullval_20261112.json`;
- the `pose_estimation` record in `evaluation/results/history/`.

| Metric | Value |
| --- | --- |
| COCO keypoint AP / AP50 / AP75 | **0.6446** / 0.7786 / 0.6823 |
| AP medium / large persons | 0.2065 / 0.6767 |
| PCK@0.05 / @0.10 / @0.20 (normalised by max box side) | 0.7174 / **0.8547** / 0.9272 |
| Median keypoint error | 5.98 px (0.027 of box size) |
| Poses produced | 705 of 706 (1 degenerate box skipped) |
| Left/right swap rate over evaluable pairs | 0.145 |
| Persons better scored against mirrored labels | 95 of 705 (13.5%); side-agnostic PCK@0.10 would be 0.921 |

**Per joint (badminton-critical), PCK@0.10 / median px / p90 px:**

| Joint | Left | Right |
| --- | --- | --- |
| shoulder | 0.853 / 6.4 / 27.7 | 0.861 / 6.3 / 28.3 |
| elbow | 0.784 / 5.3 / 50.4 | 0.804 / 5.4 / 46.5 |
| **wrist** | **0.736** / 9.0 / **71.2** | **0.783** / 8.3 / **64.1** |
| hip | 0.836 / 10.4 / 29.4 | 0.833 / 10.5 / 28.6 |
| knee | 0.838 / 5.0 / 42.6 | 0.840 / 5.0 / 43.4 |
| ankle | 0.817 / 6.4 / 53.0 | 0.813 / 6.3 / 57.4 |

**Wrists are the weakest joints,** and they are the ones the contact and stroke models depend on
most.

**By badminton action** (dataset posture labels; the brief's other actions are not labelled):

Source: `pose_estimation-20261112T052652Z-17253e`.

| Dataset label | Brief's action | Persons | AP | PCK@0.10 | Wrist PCK@0.10 | Median px | L/R swap rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Smash | smash | 21 (low support) | 0.840 | 0.941 | 0.952 | 6.5 | 0.034 |
| NetShot | net shot | 145 | **0.574** | 0.828 | **0.660** | 6.6 | **0.195** |
| Service | serve | 48 (low support) | 0.927 | 0.976 | 0.990 | 6.9 | 0.023 |
| ReadyPosition | defensive / ready stance | 260 | 0.690 | 0.874 | 0.794 | 5.5 | 0.166 |
| Lift | (not listed) | 135 | 0.737 | 0.866 | 0.711 | 5.5 | 0.156 |
| BackHand | (not listed) | 57 | 0.660 | 0.881 | 0.851 | 4.7 | 0.091 |
| ForeHand | (not listed) | 40 (low support) | **0.302** | **0.563** | **0.550** | 13.4 | 0.070 |

- **Net shots** (lunging reach at the net) have the weakest wrists among the well-supported
  classes, and the highest left/right swap rate.
- **ForeHand** is markedly worse than every other class. It has only 40 persons, so this needs
  confirmation on more data before it is called a model weakness.
- **Throughput:** 13.4 ms per person on the GPU (FP16, batch 4).

**Not measurable here:**

- temporal jitter and stability during fast movement (still images);
- lunge, jump, clear, drop and recovery (not labelled).

## 3. Person detection: recall on real, eligible data

The production person detector ran with the production threshold
(`detector_overrides.person_min_confidence`).

| Metric | Value |
| --- | --- |
| Annotated persons matched at IoU ≥ 0.5 | **645 of 706 (recall 0.914)** |
| Missed annotated persons | 61 |
| Mean IoU of matched boxes | 0.795 |
| Detections | 1,084 in 577 images; 439 match no annotation |
| Precision, mAP, duplicates | **not measurable**: the set does not box every person in a frame, so an unmatched detection may be a real, unannotated person |
| Pose AP on detector boxes vs ground-truth boxes, same 645 persons | 0.6622 vs 0.6594: the detector's box quality costs pose nothing |

**Not evaluated:**

- two-player and four-player frames, overlap, occlusion, small/distant players, camera movement:
  this is a single-pose still set;
- train/evaluation overlap with the detector's own training set (`badminton-crsqf`), which is not
  cleared for evaluation use and was therefore not opened. Recall could be optimistic if the same
  frames appear in both.

**A loader warning seen on every load:** "checkpoint lacks args.num_queries / args.group_detr;
falling back to flat slice … with group_detr=13". It is not confirmed as a defect: matched-box IoU
of 0.795 and recall of 0.914 are inconsistent with scrambled queries. It is recorded as O17.

## 4. Racket and shuttle detectors

No eligible labelled data exists. The records list every candidate collection and its status:
`racket_detection-*`, `shuttle_detection-*`.

Earlier figures were measured on data now NEEDS_LEGAL_REVIEW (shuttle recall ~0.68; racket
association recall 0.55) and are not reused.

Both detectors run in every end-to-end and performance test. Their compute cost is in
`PERFORMANCE_BENCHMARK_REPORT.md`.

## 5. The eight conditional roles

| Role | Status this round |
| --- | --- |
| AI coach (Ollama qwen2.5:1.5b, digest verified by the coach: 65ec0654…) | evaluated on a synthetic analysis (`AI_COACH_EVALUATION.md`) |
| Narration (Qwen2.5-1.5B) | not loaded by the production configuration (`enable_llm=False`); not evaluated |
| Jersey VLM, EasyOCR | identity gates off; not evaluated |
| Person ReID | BLOCKED: no model |
| ShuttleSet22 tabular | refuses this pipeline's features; not evaluated |
| Nine-class and doubles stroke | untrained; their loaders abstain |
