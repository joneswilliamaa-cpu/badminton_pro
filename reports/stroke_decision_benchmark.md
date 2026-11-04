# Stroke decision benchmark

**Status: `ACCURACY_NOT_MEASURABLE_NO_GROUND_TRUTH`**

## Why there are no accuracy numbers

> no APPROVED annotation with a canonical label exists. The Roboflow manual annotation queue admitted 0 of 16,751 windowed candidates because every one is licence-blocked, so nothing has been annotated yet.

Accuracy, macro F1, per-class precision and recall, and a confusion matrix all require labelled samples. **0 approved annotations exist.** Those five figures are reported as `NOT_MEASURABLE` and no value is invented for them.

Sources checked: `data\production\annotations\stroke_annotations.jsonl`, `data\production\manifest\annotated_production_manifest.jsonl`

## What was measured

Latency, abstention rate, ambiguous rate and record validity. These need no labels. They are MECHANISM measurements on a deterministic suite of configured class shapes, not accuracy on real badminton.

| arm | decisions | abstention | ambiguous | insufficient | p50 latency | invalid |
|---|---|---|---|---|---|---|
| `rule_only` | 260 | 15.4% | 7.7% | 0.0% | 0.230 ms | 0 |
| `laya_only` | 260 | 15.4% | 7.7% | 0.0% | 0.352 ms | 0 |
| `rule_plus_laya` | 260 | 15.4% | 7.7% | 0.0% | 0.353 ms | 0 |

| metric | value |
|---|---|
| accuracy | **`NOT_MEASURABLE`** |
| macro F1 | **`NOT_MEASURABLE`** |
| per-class precision | **`NOT_MEASURABLE`** |
| per-class recall | **`NOT_MEASURABLE`** |
| confusion matrix | **`NOT_MEASURABLE`** |

## The arm comparison could not be made

**Status: `NOT_COMPARABLE`**

> All three arms produced identical state distributions. That is not evidence that Laya adds nothing: the stand-in transport returns the class each shape was built for, so the fusion layer never sees a disagreement and the rule verdict passes through unchanged. A real comparison needs a real Laya AND ground truth to score against; neither exists.

## The two Laya arms carry no information about Laya

> The laya_only and rule_plus_laya arms use a stand-in transport that returns the class each shape was built for. That exercises the fusion logic and measures its latency. It is NOT a measurement of Laya, which is absent from this repository - so the two Laya arms carry no information about how a real Laya would perform.

## Per-stage latency (rule-only)

| stage | mean ms |
|---|---|
| `feature_extraction_ms` | 0.018 |
| `fusion_ms` | 0.001 |
| `laya_ms` | 0.011 |
| `rule_engine_ms` | 0.043 |
| `total_decision_ms` | 0.073 |

## Failure cases

| case | decision state | label | feature quality |
|---|---|---|---|
| `missing_shuttle` | `UNCERTAIN` | — | 0.38 |
| `missing_racket` | `CONFIDENT` | smash | 0.62 |
| `missing_contact_height` | `CONFIDENT` | smash | 0.62 |
| `between_drop_and_net_shot` | `AMBIGUOUS` | — | 0.69 |

## The mechanism suite is not a test set

> these shapes were written from the configured thresholds. Scoring the engine on them would measure whether the code matches its own config, which is what the unit tests already do.

