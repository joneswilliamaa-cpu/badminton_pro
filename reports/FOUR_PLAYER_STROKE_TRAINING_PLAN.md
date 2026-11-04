# Four-player stroke classification: training plan

**Date:** 2026-10-12.

**Status: a plan only.**

- **Training is NOT authorised and was NOT started.**
- Every gate below is closed today.

**Why training at all:** `FOUR_PLAYER_STROKE_MODEL_AUDIT.md` found no eligible model. Background and the options considered: `DOUBLES_STROKE_TRAINING_FEASIBILITY.md`. This document is the concrete plan.

## 1. Eligibility, before any expensive step

**Each item is a recorded fact, not an intention.** All are missing today.

| # | eligibility check | evidence that satisfies it |
|---|---|---|
| E1 | every training, validation and test video is first-party and consented | a `RIGHTS_CLEARED` decision in `config/footage_rights_review_ledger.jsonl` permitting `training` (and `evaluation` for held-out), for the exact bytes and declaration |
| E2 | no broadcast footage | the per-video data gate PASSes. BWF, Olympic, ShuttleSet, BadmintonDB, FineBadminton(-20K), S² and VideoBadminton sources stay excluded (`LICENSE_BLOCKED` or `RIGHTS_REVIEW_REQUIRED`) |
| E3 | people | two blind annotators and a separate adjudicator, registered and granted (`stroke_permission_ledger`) |
| E4 | label contract | the nine-class annotation contract and the hitter-box protocol (v3), approved |
| E5 | minimums | the data-minimums policy approved; per-class counts met per partition **and** per court position |
| E6 | held-out freeze | acceptance criteria (`config/doubles_stroke_acceptance_criteria.json`, all owner values set) frozen **before** held-out labels exist |
| E7 | training authorised | the owner's record, through the existing training gate (`src/stroke_temporal/training_gate.py`) |

## 2. Labels: four separate fields, each with its own uncertainty

**Schema:** one adjudicated record per hit (`doubles_stroke_evaluation_manifest/1` for evaluation; the same fields for training). The field set follows the S² Doubles design (hit frame, hitter among A–D, stroke). The labelling follows the project's blind protocol.

| field | values | uncertainty, recorded separately |
|---|---|---|
| hit timestamp | the adjudicated contact frame + timestamp (two blind passes, ±5 frames) | `contact_status` / exclusions |
| hitting player | `PERSON_BOX` drawn blind + a session-level `player_slot` P1–P4 | `UNSURE` / `NOT_VISIBLE` |
| stroke class | the nine-class production taxonomy (`config/stroke_taxonomy.production.json`) | `UNSURE` / `NOT_A_STROKE` |
| conditions | occlusion, crossing, missing_pose, shuttle_gap, front_court, rear_court, track_id_change, invalid_geometry, overlapping_events | — |

**An event with `UNSURE` in any field** is kept, and counted. It is excluded only from that field's training target, never silently relabelled.

## 3. Mapping dataset players to runtime tracks (validated, not assumed)

1. **Per event:** the hitter box is matched to the tracker's boxes at that frame by the existing rule (`evaluation_manifest.hitter_track_from_box`):
   - IoU ≥ 0.5 with exactly one track → that track;
   - two tracks → `AMBIGUOUS`, and the event is excluded and counted;
   - none → a miss.
2. **Per session, the mapping is checked for consistency:** within one camera run, a `player_slot` must map to one track id, and a track id to one slot.
   - A conflict is a tracker identity switch, or a labelling error. It is reported, and the affected events are excluded until resolved.
   - The buffers (`FourPlayerBuffers`) never merge two ids, so a switch shows as two tracks.
3. **The mapping rate is reported per session** (matched / ambiguous / no track). A session below an owner-set minimum is not used.

## 4. Splits

| rule | implementation |
|---|---|
| by **match**, never by frame or clip | the manifest's `group`; a group in two partitions is refused |
| stable under additions | partition = a stable hash of the group, **not** the legacy ordered-modulo rule (which reshuffles when sessions are added, `STROKE_DATA_AND_TRAINING_READINESS.md` §C.2) |
| held-out contains four-player doubles | refused otherwise (`HELDOUT_HAS_NO_DOUBLES_SESSION`); singles held-out too |
| no adjacent-frame leakage | windows are cut per event inside one match. No event's window spans two partitions, because partitions are whole matches |

## 5. Model and inputs

**Input:** the attributed hitter's own sequence from `player_sequence` / `FourPlayerBuffers`:

- ViTPose COCO-17 joints, with confidence and a visibility mask, plus bones;
- the observed shuttle trajectory with its observed / missing mask (never interpolated as evidence);
- the hitter's court position when the shot has a validated court;
- about ±0.5 s around the contact.

**Output:** nine-class scores, uncalibrated.

**Abstention:**

- `unknown_stroke` below an owner-set score threshold, chosen on DEV and frozen;
- `invalid_geometry` / `insufficient_input` from the existing checks.

**Size:** BST-scale (~1.9 M parameters). **The backend plugs in behind `DoublesStrokePipeline`** like `BSTSinglesBackend`. **Training runs** through the existing temporal-classifier path, which already sits behind the training gate.

## 6. Class imbalance

1. **Report** the per-class count per partition and court position first. The owner minimums (E5) gate the start.
2. **Then decide, before training**, and record in the training config: class-balanced sampling, **or** inverse-frequency loss weights. Never both by accident.
3. **Evaluate** with macro-F1, the minimum per-class recall and the confusion matrix, so a majority class cannot carry the score.

## 7. A reproducible training configuration

**One versioned file per run, hashed into the checkpoint's provenance:**

```
training_config/1
  data:      evaluation/training manifest sha256, partition rule + version, class counts
  rights:    the rights-decision entry hashes of every video used
  code:      git commit, src/stroke_doubles + training module versions, attribution config fingerprint
  model:     architecture, input spec (joints, bones, shuttle, position, window), n_class, taxonomy version
  training:  optimiser, learning rate + schedule, batch size, epochs, early-stopping rule (DEV only),
             class-imbalance choice, augmentation (none that alters left/right without a mapping)
  seeds:     python, numpy, torch; torch deterministic algorithms on; cuDNN benchmark off
  hardware:  GPU model, driver, CUDA, torch version
```

**The checkpoint is saved as a weights-only `state_dict`** (it loads with `weights_only=True`), with its sha256 and size.

**The provenance record** links:

- the config;
- the dataset manifest;
- the rights decisions;
- the evaluation results.

## 8. Evaluation and release

**One held-out evaluation** with `scripts/doubles_stroke_offline_evaluation.py`, singles and doubles separately, against:

- the nearest-wrist attribution baseline;
- the majority class.

The verdict comes from `src/stroke_doubles/acceptance.check_report`:

- PASS needs every required metric present and every owner threshold met;
- missing metrics give `INCOMPLETE` (fail closed).

**A PASS gives `VALIDATED_DISABLED` at most.** Enabling is a separate owner approval.

## 9. What exists today

**Built:**

- the inference integration and its backend slot;
- the per-player sequences and buffers;
- the manifest schema, rights gate, acceptance structure and metrics;
- the evaluation harness.

**Missing:** everything in §1.

**No data, label, rights decision, threshold or approval was created for this plan.**
