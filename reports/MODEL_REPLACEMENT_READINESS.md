# Model replacement readiness

For the project owner and whoever would build the replacements. Audit date: 2026-11-11. This is a
specification. **Nothing was trained, and no external weights were downloaded.**

**Moving the training videos into quarantine does not make the existing weights commercially
usable.** The contact detector, the stroke classifier and the court model were fitted on restricted
broadcast material. They stay COMMERCIAL_USE_BLOCKED whether or not that footage is still on disk.

Status of each replaceable role (`config/runtime_model_registry.json`):

| Role | Current status | Replacement needed? |
| --- | --- | --- |
| contact detector | REPLACEMENT_REQUIRED | yes |
| stroke classifier | REPLACEMENT_REQUIRED | yes |
| court keypoints | REPLACEMENT_REQUIRED | yes, or calibration without a learned model |
| person, racket and shuttle detectors | PENDING_EVIDENCE | only if their licence or frame-source review fails |
| pose | PENDING_EVIDENCE | only if the upstream data review fails |
| person re-identification | BLOCKED (no model) | not needed for release (identity runs without it) |

## 1. Rules for every replacement

1. **The interface does not change silently.** A replacement keeps all of the following, or an
   approved, versioned contract change goes through every consumer:
   - class IDs and label order;
   - confidence semantics;
   - box format;
   - keypoint order;
   - track-identity format;
   - pose coordinate conventions;
   - the contact-event schema;
   - the stroke taxonomy;
   - the court geometry convention.
2. **The training data is cleared before training starts.** Acceptable sources are first-party
   recordings with participant consent, or a written licence that covers commercial model training
   and distribution. The asset registry must show the data as `FIRST_PARTY_RECORDING` or
   `LICENSED_DATASET`. The policy refuses anything else.
3. **The model comes with records.** The training run's config, logs, data manifest (with the
   SHA-256 of every input) and evaluation report sit beside the checkpoint, together with a model
   card. The card states the intended use, training data and its licence, metrics with confidence
   intervals on an independent split, known failure modes and the SHA-256.
4. **Evaluation uses an independent split.** It must be grouped by video or venue (the leakage
   traps of earlier rounds apply). It must be frozen before the first read, and it must be
   rights-cleared.
5. **Packaging.** The new checkpoint is registered by SHA-256. It becomes PACKAGE_APPROVED only
   with both approval records (`reports/RUNTIME_MODEL_PACKAGING_DECISIONS.md` §4). It is shipped in
   the image or on a hash-checked mount, and the dependency lock gains the inference group
   (`requirements/inference.lock.txt`).

## 2. Contact detector

| Item | Specification |
| --- | --- |
| Role | Racket-shuttle contact events from stored perception |
| Input contract | 31-frame offline window, 96 features per frame, schema `contact_temporal_features/1` (half window 15) |
| Output contract | Contact events with frame, score, event-level threshold, NMS window and associated player (nearest wrist in image pixels, declared margin), as `src/contact/detect.py` `ContactDetector.describe()` lists them |
| Consumers | `contact_stroke_service.py` (hash-pinned; unchanged), `contact_identity_service.py`, the Contact & Stroke view, rally story, hitter and landing layers |
| Data | First-party singles and doubles rallies, several venues and camera heights, both court ends; serves and every stroke family |
| Annotation | Contact frame per hit, blind double annotation through the existing annotation tooling, adjudicated; the inter-annotator frame tolerance stated |
| Rights | Participant consent per person filmed (`config/first_party_recording_consent.json`); venue permission |
| Metrics | Event precision and recall at the declared frame tolerance, with lower confidence bounds; false contacts per minute |
| Target | The release bar already recorded: precision lower bound ≥ 0.80, recall lower bound ≥ 0.70, ≤ 2 false contacts per minute. The current served model measured P 0.73 / R 0.56 on project data. |
| Hardware | CPU or GPU; a 31 × 96 window costs milliseconds |
| Acceptance tests | `tests/test_contact_*` suites unchanged and passing; the frozen evaluation protocol; the new checkpoint loads through `ContactDetector.load` without a code change |
| Packaging | Registry entry with SHA-256 and both approvals; `approved_checkpoints`; inference lock |

## 3. Stroke classifier

| Item | Specification |
| --- | --- |
| Role | Stroke type per contact |
| Input contract | 31-frame window, 104 features per frame, schema `stroke_temporal_features/1` |
| Output contract | The served model emits 12 BFMD source labels (block, clear, drive, drop, flick_serve, lift, net_kill, net_shot, press, push, serve, smash) through `stroke_display_taxonomy`, with UNKNOWN below the 0.5 threshold. The replacement slot is the untrained nine-class classifier (`src/stroke_temporal/inference.py`, result `stroke_inference_result/1`), whose taxonomy is fixed by `config/stroke_taxonomy.production.json` `stroke-9-class-v1`: smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve. Changing from 12 to 9 classes is a contract change and goes through the display taxonomy, not around it. |
| Consumers | `contact_stroke_service.py`, the Strokes, Contact & Stroke and Stroke Analyst views, PDF reports |
| Data | As for §2, with each of the nine classes deliberately recorded; high, flick and low serves exist in no cleared source today (`reports/HIGH_SERVE_DATA_REQUIREMENT.md`) |
| Annotation | One label per contact from the nine-class definitions; blind double annotation; the off-taxonomy labels that must never be mapped in (listed in the taxonomy file) stay out |
| Rights | As §2 |
| Metrics | Per-class precision and recall, macro-F1, abstention rate and confusion matrix, on an independent grouped split |
| Target | At least the served model's 0.688 end-to-end accuracy on live perception, with no class below an owner-set floor (proposed criteria: `config/stroke_acceptance_criteria.proposed.json`) |
| Hardware | CPU or GPU |
| Acceptance tests | `tests/test_temporal_stroke_classifier.py`, `tests/test_stroke_classification_hardening.py` and `tests/test_stroke_readiness_gates.py` pass; the verified load accepts the checkpoint's declared feature contract and class order |
| Packaging | As §2 |

## 4. Court keypoint model

| Item | Specification |
| --- | --- |
| Role | 24 court-line keypoints and the image-to-court homography, with a per-frame validity signal |
| Input contract | BGR frame resized to 640 |
| Output contract | 24 points in `court_dataset_full.COURT_KEYPOINT_ORDER` (full-court template 6.10 × 13.40 m), each with a confidence; the homography is fitted with `court_fit_residual`, which marks the court valid or invalid per frame. Coordinates are court metres with the existing axis convention. |
| Consumers | `player_tracking/court_mapper.py`, `unified_pipeline` court coordinates, stroke court frames, doubles slots, court maps |
| Data | Frames from first-party or licensed footage across many venues and camera positions. Venue variety matters more than frame count: the current model saw 2,362 frames from only four clips. |
| Annotation | The 24 points per frame, with out-of-frame points marked rather than clamped; leave-one-venue-out folds |
| Rights | Venue and footage rights; frames with identifiable people are covered by the same consent |
| Metrics | Keypoint error in pixels; homography residual in cm on correct courts; the rate of invalid-court detection on wrong or partial views |
| Target | Median residual within the current 4–6 cm on correct courts, with wrong courts flagged invalid at least as reliably as today |
| Alternative | A calibration path that needs no learned court model (earlier court work); it removes this role from the packaging problem altogether |
| Acceptance tests | Court suites pass; `CourtMapper` loads the checkpoint (`nkp` = 24) without a code change |
| Packaging | As §2 |

## 5. Detectors (only if the review fails)

| Item | Specification |
| --- | --- |
| Roles | Person, racket and shuttle detection, one class each |
| Output contract | Boxes `xyxy` in frame pixels, a score in [0, 1] with RF-DETR's sigmoid semantics, and the current query counts and score floors (person 30 / 0.50, racket 20 / 0.45, shuttle 10 / 0.35). The shuttle model's tiling scheme (640 / 256 / 64) stays, or the recall and precision targets are re-measured with the new scheme. |
| Consumers | The tracker, identity post-pass, racket association, shuttle trajectory, contact features |
| Data and annotation | First-party frames annotated in the current class definitions, with racket frames only where every racket is labelled (as `build_racket.py` requires) |
| Recipes | `train_person.py`, `train_racket.py`, `train_shuttle.py` (RF-DETR Medium; base weights Apache-2.0) |
| Target | No regression against the current measured baselines, such as shuttle precision 0.728 and recall about 0.68, on an independent first-party test set |
| Packaging | As §2 |

## 6. Pose (only if the upstream review fails)

- **Contract:** 17 COCO keypoints in COCO order, `x` and `y` in frame pixels, a score per keypoint,
  and the quality gate's status and reasons.
- **Measured baseline:** AP 0.645 on project ground truth; wrists are the weakest joints.
- **Candidate:** a pose model with reviewed, commercially usable training data, fine-tuned on
  first-party annotations if needed.

## 7. Hardware constraints today

- The full perception pipeline measured 0.078× real time on the development GPU (production
  audit).
- The application-only image runs on CPU and needs no GPU.
- A replacement must not raise the GPU memory or time budget without the owner's agreement.
