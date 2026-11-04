# Four-player stroke classification: evaluation

**Date:** 2026-10-12 (evening).

**Result: `NOT_EVALUATED`.** The evaluation gate is `BLOCKED` and fails closed.

- **No metric was computed** on real singles or doubles footage.
- **No label, dataset permission, threshold or result was created** to make one possible.

## 1. Was four-player stroke classification evaluated on authorised, labelled doubles matches?

**No.** All three of these are missing:

1. **An authorised, labelled doubles dataset.** None exists in the project:
   - 0 rights-cleared, consented videos;
   - no hitter-identity labels (protocol v3 not adopted);
   - no stroke labels in a classifier taxonomy.

   Every public doubles source is broadcast footage (`FOUR_PLAYER_STROKE_MODEL_AUDIT.md`).
2. **A model to evaluate.** No eligible four-player stroke classifier exists.
3. **Acceptance thresholds set by the owner.** All 24 are null, and there is no approval reference.

## 2. The gate, as run

```
.venv313/Scripts/python.exe -X utf8 scripts/doubles_stroke_offline_evaluation.py --check --write
→ exit 3, status BLOCKED → outputs/stroke_classification/doubles/evaluation_status.json
```

| scope | blockers |
|---|---|
| both formats | `NO_FROZEN_EVALUATION_MANIFEST`; `READINESS_UNMET:` footage, people, dataset, exclusion, separation, authorization; `ACCEPTANCE_VALUES_NOT_SET_BY_OWNER`; `NO_DOUBLES_STROKE_EVALUATION_MANIFEST` |
| singles | + `NO_VERIFIED_SINGLES_CLASSIFIER:NO_CLASSIFIER_BACKEND_CONFIGURED`, `NO_STROKE_LABELS_IN_A_CLASSIFIER_TAXONOMY` |
| doubles | + `NO_HITTER_IDENTITY_LABELS`, `NO_VALIDATED_FOUR_PLAYER_STROKE_CLASSIFIER`, `NO_STROKE_LABELS_IN_A_CLASSIFIER_TAXONOMY` |

**Also reported:**

- `acceptance_criteria_state: PROPOSED`, with 25 owner values missing (24 thresholds + the approval reference);
- the manifest template is refused as a dataset;
- `pipeline_enabled_in_production: false`.

## 3. What the harness will report, when it may run

**`scripts/doubles_stroke_offline_evaluation.run()`** uses `src/stroke_doubles/metrics.py`. **Singles and doubles are reported separately,** matched by the project's one-to-one matcher at an explicit tolerance.

| required metric | key |
|---|---|
| hit-event precision / recall | `hit_detection.precision`, `.recall` |
| duplicate and missed event rates | `hit_detection.duplicate_rate`, `.missed_rate` |
| event timing error | `timing.abs_median_frames` |
| hitter attribution across all four players | `hitter_attribution.accuracy_unknown_counted_wrong` and `accuracy_on_attributed`, always with `known_hitter_coverage` |
| stroke accuracy given the right hitter | `stroke_given_hitter.accuracy` |
| end-to-end correctly attributed strokes | `end_to_end.rate` |
| unknown / abstention | `abstention.unknown_hitter_rate`, `.no_stroke_class_rate` |
| stroke macro-F1, per-class P / R / F1, confusion | `classification.*` (abstention is a column) |
| minimum per-class recall | `classification.min_per_class_recall` (criteria) |

**Breakdowns,** each with a minimum support (`stratified`):

- by condition: occlusion, crossing, missing pose, shuttle gap, front / rear court, track-id change, invalid geometry, overlapping events;
- by hitter track (player);
- by side;
- by stroke class;
- by **match**;
- by **camera**.

**Baseline:** the **nearest-wrist** attribution rule on the same hits. For hit timing, the frozen production contact detector.

**Reproducibility:** every run carries a `versions` block:

- pipeline, event schema, metrics, manifest and evaluator versions;
- the attribution config fingerprint;
- the pipeline config sha256;
- git HEAD.

**Verdict:** `acceptance.check_report` gives `PASS`, `FAIL` or `INCOMPLETE`:

- `INCOMPLETE` when the criteria are not `VALID` or any required metric is missing;
- **a `PASS` would justify `VALIDATED_DISABLED` at most.**

## 4. The dataset the gate requires

**`config/doubles_stroke_evaluation_manifest.json`** (`doubles_stroke_evaluation_manifest/1`; the template is beside it). Each session declares:

- a pseudonymous id;
- the content sha256;
- SINGLES / DOUBLES;
- partition by **match group**;
- an optional camera id;
- rights-decision and declaration hashes, and a consent reference;
- provenance;
- player slots P1–P4 (four for doubles);
- three distinct annotators and their label-file hashes;
- events with blind hitter boxes, stroke labels in the classifier's taxonomy, conditions and uncertainty;
- exclusions.

**The rights gate then checks each session against the footage rights review log.** A manifest cannot clear itself.

**Exactly what is missing:**

| item | needed |
|---|---|
| footage | first-party singles **and** four-player doubles; consent from every participant; a rights declaration; a `RIGHTS_CLEARED` decision permitting `evaluation` (and `training` for training data) |
| people | two blind annotators and an adjudicator, registered with scopes |
| annotations | hit frames (two passes, adjudicated); **hitter boxes** (protocol v3); stroke labels; conditions |
| held-out | match-disjoint; containing both singles and doubles; frozen before labelling is seen |
| criteria | the owner's 24 threshold values and approval reference in `config/doubles_stroke_acceptance_criteria.json` |
| model | a verified checkpoint behind a backend (singles: BST, still blocked; doubles: none exists) |

## 5. Performance (cost only; no accuracy meaning)

**Doubles layer:** `outputs/stroke_classification/doubles/benchmark.json`, synthetic four-player rallies, CPU, under tracemalloc.

| path | measurement |
|---|---|
| batch: shared evidence | 0.09–0.11 ms per stored frame |
| batch: per hit (window + attribution + event) | 8.3–8.4 ms median |
| batch: heap peak | 2.0 MB (900 frames) → 8.0 MB (9,000 frames); grows with the video, like the contact page's own evidence |
| live buffers: push | 0.14 ms per frame (four players) |
| live buffers: one 30-frame sequence | 0.12 ms |
| live buffers: heap peak | **1.6 MB at 900 and at 9,000 frames (bounded)** |
| GPU, VRAM, model-load time | none: there is no doubles model |

**Singles BST** (if ever enabled): `BST_STROKE_CLASSIFIER_INTEGRATION.md` §8. That is 0.2–0.5 ms per event on GPU at batch 16, and 3–6 ms per event on CPU at batch 1, with peak CUDA allocation ≤ 121 MB.

**Failure recovery:**

- a load failure gives `model_unavailable` (test 4);
- a raising backend or attribution gives a per-event status and reason, never an exception into the caller;
- a disabled layer reads no frame (test 2).

## 6. Reproduce

```
.venv313/Scripts/python.exe -X utf8 scripts/doubles_stroke_offline_evaluation.py --check
.venv313/Scripts/python.exe -X utf8 scripts/doubles_stroke_benchmark.py
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_stroke_classification.py      # metrics on synthetic events: tests 25, 26, 34
```
