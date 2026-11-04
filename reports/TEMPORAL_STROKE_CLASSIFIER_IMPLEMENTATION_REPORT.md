# Temporal Stroke Classifier — implementation report

**Status: `NOT_PRODUCTION_READY` — 7 of 16 gates pass.**

The architecture, dataset contract, modality ablation, rule validation and abstention are built
and tested (**35 tests, 0 failed**). Two things block the rest, and both are missing inputs
rather than defects: **0 approved annotations exist**, so the classifier cannot be trained; and
without a trained model every accuracy figure is `NOT_MEASURABLE`.

---

## 0. Audit and baseline, recorded before implementation

As required, nothing was written until this was established.

**A temporal stroke classifier already existed.** `src/stroke/model.py` provides MLP, GRU and
TCN backbones with a `FeatureNormaliser`, `AttentionPool` and `FocalLoss`, and
`build_model(arch, n_classes, window, n_features, …)` already parameterises both the class count
and the feature count. `src/stroke/feature_builder.py` already produces **104 features over a
31-frame window (pre 15 / post 15)** with `*_present` masks and the docstring *"MISSING EVIDENCE
IS MASKED, NOT IMPUTED"*. So §11's architecture and §23's masking were largely already solved,
and **no new architecture was written**.

**Baseline test results (`scripts/run_tests.py test_stroke`):** 12 modules, **434 passed, 2
failed** — `test_stroke_inference` (a `pre_frames=30` vs `15` checkpoint mismatch) and
`test_stroke_model_training` (a stale manifest). Both pre-existing and in the documented
25-failure repository baseline.

## 1. Existing components reused

| component | reused how |
|---|---|
| `src/stroke/model.py` | unchanged — MLP/GRU/TCN, normaliser, attention pool, focal loss |
| `src/stroke/feature_builder.py` | unchanged — 104 features, 31-frame window, presence masks |
| `src/stroke_decision/` | unchanged — rule engine, **demoted from decider to validator** |
| perception, tracking, pose, court, contact detector | unchanged, not re-instantiated |
| `config/stroke_taxonomy.dataset.json` | the single source of the nine classes |

## 2. New components

| module | role |
|---|---|
| `src/stroke_temporal/labels.py` | frozen 9-class space; **no source mapping exists** |
| `src/stroke_temporal/modalities.py` | grouping, NaN masking, 7 ablation arms + degeneracy detection |
| `src/stroke_temporal/dataset.py` | §14 contract, match-disjoint split, measured player independence |
| `src/stroke_temporal/classifier.py` | 9-class wrapper; `UNTRAINED` is a state, not an error |
| `src/stroke_temporal/validation.py` | model-primary fusion, rule validation, abstention |

## 3–4. Files created / modified

13 files created (5 modules, 1 config, 2 scripts, 1 test module, 1 doc, 2 generated reports,
1 gate report). **Files modified: none.**

## 5. Deliberately untouched

`streamlit_app/services/stroke_annotation_service.py` (the 7-class contract — a test asserts
`NOT_A_SHOT` is still present and `stroke_temporal` is absent) · `src/stroke/model.py` and
`feature_builder.py` (reused unchanged) · `src/stroke/labels.py` (deliberately per-source with
`assert_no_unification()`) · `outputs/stroke_models/BFMD_*.pt` (12-class licence-blocked,
**refused by name**) · `outputs/analysis/` (no perception record written).

## 6. Model architecture

TCN, 128 hidden, dropout 0.3, **302,730 parameters**, 9 logits, 31 × 104 input. Built by the
existing `build_model`. Small on purpose: the dataset it must learn from does not exist, and a
larger model would overfit whatever arrives first.

Review states are **not** logits — a 9-logit head plus an abstention policy is not a 13-class
model.

## 7–10. Dataset status, approved samples, distribution, split

| | |
|---|---|
| rows read from the annotation workflow | **0** |
| eligible samples | **0** |
| classes with zero samples | **9 of 9** |
| match-disjoint split | **IMPOSSIBLE** — needs ≥3 matches, 0 present |
| player-independent split | **false** (no players to partition) |

The §14 contract is a conjunction — rights `VERIFIED`, annotation `APPROVED` with a real
reviewer, a canonical label, a complete contact-centred 31-frame window, matching taxonomy
version, a non-blocked source, feature quality ≥ 0.5. Each clause reports separately.

## 11–14. Training, validation, per-class metrics, confusion matrix

**Training: `BLOCKED_NO_APPROVED_ANNOTATIONS`.** All five training gates BLOCKED; no checkpoint
written. **There is no `--force`** — a model trained on ineligible data cannot afterwards be
distinguished from one trained properly.

Validation metrics, per-class precision/recall and the confusion matrix: **`NOT_MEASURABLE`**.
No value is invented for any of them.

## 15. Ablation results

| arm | active columns | params | p50 ms | degenerate | identical to |
|---|---|---|---|---|---|
| A pose only | 51 | 302,730 | ~1.6 | no | — |
| **B pose + racket** | 51 | 302,730 | ~1.6 | **yes** | A_pose_only |
| C pose + shuttle | 62 | 302,730 | ~1.6 | no | — |
| **D pose + racket + shuttle** | 62 | 302,730 | ~1.5 | **yes** | C_pose_shuttle |
| E + court | 76 | 302,730 | ~1.5 | no | — |
| F all modalities | 104 | 302,730 | ~1.5 | no | — |
| G all + rule validation | 104 | 302,730 | ~1.5 | no | — |

**2 of 7 arms are degenerate**, because the racket modality contributes **0 columns**:

> `feature_builder.RACKET_STATUS` records `racket_features_present: false` — BFMD publishes no
> racket annotation family, and training on detector output while serving detector output would
> be a train/inference distribution mismatch. Wrist speed and acceleration stand in.

So **"does racket help?" is not answerable by this ablation.** Finding that out before
annotation starts is the reason for running it early.

Accuracy per arm: `NOT_MEASURABLE`. Method is `MASK_NOT_SLICE` — arms mask excluded columns
rather than narrowing the input, so every arm shares a parameter count. That keeps one
architecture and checkpoint format, but an excluded modality is present-and-masked rather than
absent, and a model could in principle learn from the mask pattern. Disclosed rather than left
for a reader to infer from seven identical parameter counts.

## 16. Rule-validation results

Implemented and tested. The classifier is primary; the rule engine validates.

| model | rules | result |
|---|---|---|
| `X` | `X` | CONFIDENT `X`, `CONSISTENT`, confidence 0.6·model + 0.4·rule |
| `X` | `Y`, supports `X` ≥ 0.3 | AMBIGUOUS, `PARTIAL_SUPPORT` |
| `X` | `Y`, supports `X` < 0.3 | AMBIGUOUS, `CONTRADICTED` |
| `X` | insufficient | CONFIDENT `X`, `NOT_ASSESSED` |
| none / untrained | any | INSUFFICIENT_EVIDENCE |

**Serve gating works in both directions**, inherited from the rule engine so there is only one
serve policy: a model naming a serve without serve context is AMBIGUOUS, and a model naming a
rally class on a rally-opening below-waist contact is equally AMBIGUOUS. The second direction
exists because **`lift` was measured scoring 1.000 on a high serve** — the brief's §20 finding,
addressed structurally rather than statistically.

**A confident model cannot override the rules.** Tested at model confidence 0.99 and 1.00
against a contradicting rule verdict: both abstain.

## 17. Latency

~1.5 ms per event (random-weight stand-in; latency is a property of architecture and active
column count, so it is valid — nothing else in that run is). Against a perception pipeline at
**2.4–2.5 fps**, the classifier is not the bottleneck.

## 18. VRAM

**Not measured.** CUDA was unavailable in the ablation process, so no peak was recorded rather
than a figure being estimated. Budget 12,000 MB; the perception pass's previously measured peak
was 2,116 MB and dominates.

## 19–20. Failure cases and abstention rate

Abstention paths built and tested: untrained model · incomplete window · wrong window shape ·
model confidence below 0.55 · feature quality below 0.5 · upstream features `UNAVAILABLE` · no
feature record · serve-context contradiction (both directions) · model/rule disagreement.

Abstention **rate**: `NOT_MEASURABLE` — a rate computed on random weights would measure the
random head.

## 21. Laya status

**`ABSENT_AND_NOT_REQUIRED`.** Laya is not present in the repository, and no module in
`src/stroke_temporal` imports it — a test walks the AST of all five modules. Stroke inference
completes without it. Laya's permitted role is later and optional: explanation, coaching,
tactical reasoning, summarisation. It may not override the validated classifier.

## 22. Production-readiness gates — 7 of 16

| gate | state |
|---|---|
| rights-cleared training data exists | **NO** |
| approved manual annotations exist | **NO** |
| all nine classes represented | **NO** (0 of 9) |
| match-disjoint split exists | **NO** (0 matches) |
| no temporal leakage | **NOT_MEASURED** (no samples) |
| temporal classifier trained | **NO** |
| validation completed | **NO** |
| unseen-video test completed | **NO** |
| rule validation completed | **YES** |
| latency measured | **YES** |
| GPU memory measured | **NO** |
| failure/abstention behaviour verified | **YES** |
| schema validated | **YES** |
| regression suite passes | **YES** |
| Laya remains optional | **YES** |
| documentation complete | **YES** |

## Tests

`tests/test_temporal_stroke_classifier.py` — **35 passed, 0 failed**, covering all nine classes,
serve gating in both directions, temporal window validation, missing shuttle / racket / pose,
incomplete windows, modality masking, output schema, rule validation, model/rule disagreement,
abstention, invalid taxonomy labels, Laya absence, deterministic inference and backward
compatibility.

One test caught a real issue in my own fixture: every sample shared a `video_sha256`, so a
match-disjoint split still leaked the *video*. The leakage check was right — two matches
recorded in one file would genuinely leak — so the fixture was fixed, not the check.

No existing test was weakened or deleted. `src/stroke` regression: **434 passed, 2 failed**,
identical to the recorded baseline.

## Commands

```bash
python scripts/train_temporal_stroke_classifier.py          # gate check; no --force exists
python scripts/ablate_temporal_stroke_classifier.py         # 7 arms, degeneracy, latency
python tests/test_temporal_stroke_classifier.py
```

## Example output

```json
{
  "event_id": "ev1",
  "stroke": {"label": "smash", "label_display": "Smash",
             "confidence": 0.86, "state": "CONFIDENT"},
  "model": {"version": "temporal_stroke_classifier/1", "state": "TRAINED",
            "arch": "tcn", "label": "smash", "model_score": 0.9,
            "modalities_used": ["pose", "joint_kinematics", "shuttle", "player", "court"]},
  "evidence": {"contact_confidence": 0.9, "feature_quality": 0.846,
               "temporal_window_complete": true, "rule_label": "smash",
               "rule_evidence_score": 1.0, "serve_context": false,
               "explanation": {"label": "smash",
                 "evidence_for": ["contact_overhead", "racket_speed_fast",
                                  "shuttle_speed_high", "trajectory_steep_down"],
                 "evidence_coverage": 1.0}},
  "validation": {"rule_agreement": true, "abstained": false,
                 "physical_consistency": "CONSISTENT",
                 "reasons": ["MODEL_AND_RULES_AGREE"]},
  "versions": {"taxonomy_version": "production_9_class_v1",
               "fusion_policy_version": "temporal_rule_fusion/1",
               "calibration_status": "NOT_CALIBRATED"}
}
```

## Blockers to escalate

1. **Approved annotations.** Blocked upstream on the footage rights determination — the
   Roboflow queue admitted 0 of 16,751 windowed candidates because all are licence-blocked.
2. **Decide the racket modality.** Its exclusion argument is specific to BFMD as the training
   source. If training moves to Roboflow-annotated own footage with racket detection at both
   train and inference time, the mismatch argument lapses and 2 ablation arms stop being
   degenerate. That is a decision for whoever owns the new corpus.

Neither blocker prevents the engine running; both prevent calling it production-ready.
