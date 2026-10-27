# Temporal Stroke Classifier

**Status: `NOT_PRODUCTION_READY`.** The architecture, dataset contract, modality ablation and
rule validation are implemented and tested. **Training is blocked: 0 approved annotations
exist**, so no 9-class checkpoint can be produced and no accuracy figure can be measured.

**Versions:** `temporal_stroke_classifier/1` · `production_9_class_v1` ·
`temporal_rule_fusion/1` · `temporal_stroke_classifier_v1` (config).

---

## Architecture

```
VIDEO → existing perception (unchanged)
        player · racket · shuttle · pose · court · tracking
      → existing contact detector          ← the temporal anchor
      → 31-frame window (15 + contact + 15)
      → src/stroke/feature_builder.py      104 features, *_present masks   [EXISTING]
      → src/stroke_temporal/modalities.py  modality grouping + masking     [NEW]
      → src/stroke_temporal/classifier.py  9-class TCN over src/stroke/model.py
      → src/stroke_decision/rules.py       RULE VALIDATION                 [EXISTING]
      → src/stroke_temporal/validation.py  fusion + abstention             [NEW]
      → 9-class label OR review state
      → Laya/LLM — OPTIONAL, coaching and reasoning only
```

**The classifier is primary.** The deterministic rule engine validates its output; it does not
compete for the decision. Laya is never consulted in this path and no module here imports it —
a test walks the AST to prove it.

### What was reused rather than rebuilt

| component | source | reused how |
|---|---|---|
| MLP / GRU / TCN backbones, `FeatureNormaliser`, `AttentionPool` | `src/stroke/model.py` | unchanged; `build_model(arch, n_classes, window, n_features, …)` already parameterises class and feature count, so 9 classes needed **no new architecture** |
| 104 features over a 31-frame window, with `*_present` masks | `src/stroke/feature_builder.py` | unchanged |
| `FocalLoss` for class imbalance | `src/stroke/model.py` | unchanged |
| perception, tracking, pose, court, contact detection | existing pipeline | unchanged, not re-instantiated |
| rule/physics evidence engine | `src/stroke_decision/` | unchanged, demoted to validator |

## Modalities

| modality | columns | contents |
|---|---|---|
| `pose` | 51 | 17 COCO keypoints × (x_rel, y_rel, visibility) — **body-relative**, not raw pixels |
| `joint_kinematics` | 16 | wrist / elbow / shoulder court positions, wrist speed and acceleration |
| `shuttle` | 11 | court x/y, vx/vy/speed, ax/ay/accel, direction sin/cos, presence |
| `player` | 12 | court x/y, bbox, vx/vy/speed, ax/ay/accel, presence |
| `court` | 14 | shuttle↔player interaction, signed net distances, opponent, court validity |
| **`racket`** | **0** | **absent — see below** |
| total | **104** | every column belongs to exactly one modality; a test asserts it |

### The racket modality is empty

`feature_builder.RACKET_STATUS` records `racket_features_present: false`:

> *BFMD publishes no racket annotation family; the unified racket directory is empty. Detector
> output would be an unvalidated pseudo-label at training time and a real measurement at
> inference time, which is a train/inference distribution mismatch.*

Wrist speed and acceleration stand in for the racket head. **This has a direct consequence for
the ablation** (below). If training moves to Roboflow-annotated own footage where racket
detection runs at both training and inference time, the mismatch argument no longer applies and
the modality can be populated — that is a decision for whoever owns that corpus.

## Temporal window

31 frames: 15 before contact, the contact frame, 15 after. The contact detector is the anchor;
the classifier never infers contact for itself. An incomplete window returns
`INSUFFICIENT_EVIDENCE` and **is never padded** — checked in `dataset.check_sample` and again in
`classifier.predict`.

## Missing data

**A missing measurement never becomes 0.0.** Masking a modality sets its values to `NaN` and
its presence flags to `0.0`. Zero is a legitimate normalised court coordinate and a legitimate
speed, so zero-filling would present absence as a measurement.

At the tensor boundary `NaN` is replaced with 0 because the normaliser cannot consume it — but
the presence flag already tells the model the channel is off, so the model is informed rather
than misled. That substitution happens in exactly one place, `classifier._forward`.

## Dataset contract

A sample is eligible only when **all** of these hold:

| clause | requirement |
|---|---|
| rights | `rights_status == VERIFIED` |
| annotation | `annotation_status == APPROVED` with a non-null `reviewer_id` |
| label | one of the frozen nine |
| window | exactly 31 frames, contact centred at index 15 |
| taxonomy | `taxonomy_version == production_9_class_v1` |
| source | not BFMD, not BWF, not any blocked source |
| quality | `feature_quality >= 0.5` |

Required fields: `sample_id`, `video_id`, `video_sha256`, `match_id`, `player_id`,
`contact_frame`, `window_start`, `window_end`, `fps`, `label`, `annotation_status`,
`rights_status`, `taxonomy_version`.

Each clause is reported separately, so "0 eligible" traces to a specific failure.

## Annotation process

Human annotation happens in **Roboflow** (see `config/roboflow_annotation_project.json`). The
annotator picks exactly one of the nine, or one of the review states. **No automatic conversion
exists** — not `Serve → High Serve`, not `Push → Drive`, not `Block → Net Shot`, not
`Kill → Smash`. A test greps `labels.py` for each of those patterns.

## Splitting

**Match-disjoint.** Splitting individual frames would put neighbouring frames of one stroke on
both sides; two strokes from one match share camera, lighting and players.

Leakage is checked on `match_id`, `video_id`, `video_sha256` and `sample_id`. The
`video_sha256` check matters independently: two matches recorded in one file would leak the
video even under a match-disjoint split.

**Player independence is measured, never assumed.** Each match is an edge between its players;
if the resulting graph has fewer than three connected components, no player-disjoint three-way
split exists and the report says so. A match split over one component shares players, and any
metric from it measures generalisation to new *matches*, not new *players*.

A split needs ≥3 matches. With fewer, it is reported `IMPOSSIBLE` rather than produced with an
empty side — every leakage check passes trivially on an empty side.

## Model

TCN, 128 hidden, dropout 0.3, **302,730 parameters**, 9 logits.

Chosen because dilated temporal convolution covers 31 frames in a few layers, trains in minutes
on an RTX 3060, has no recurrent state to get wrong at inference, and **already exists in the
repository**. Deliberately small: the dataset it must learn from does not exist yet, and a
larger model would overfit whatever arrives first.

The review states are **not** logits. A 9-logit head plus an abstention policy is not a
13-class model.

## Training

**Blocked.** `scripts/train_temporal_stroke_classifier.py` reports five gates, all currently
BLOCKED, and writes no checkpoint. **There is no `--force`** — a model trained on ineligible
data cannot afterwards be distinguished from one trained properly.

Planned: Adam, lr 1e-3, batch 32, ≤60 epochs, early stopping patience 8, focal loss (γ=1),
seed 17, deterministic.

### Augmentation

Allowed: temporal shift (≤2 frames, never moving contact out of the window), controlled frame
dropout (≤10%, via presence flags — what a real detection miss looks like), small feature noise.

**Forbidden, with reasons:** horizontal flip (the court is signed about the net and service
courts are side-specific; flipping without remapping every court feature *and* the
service-court context teaches a mirrored court), temporal reversal (a reversed smash looks like
a lift), large spatial crop, trajectory smoothing (post-contact acceleration is signal).

Status: `DEFINED_NOT_APPLIED` — nothing to augment.

## Rule validation and fusion

| model | rules | result |
|---|---|---|
| label `X` | label `X` | **CONFIDENT `X`**, `physical_consistency: CONSISTENT`, confidence 0.6·model + 0.4·rule |
| label `X` | label `Y`, supports `X` ≥ 0.3 | **AMBIGUOUS**, `PARTIAL_SUPPORT` |
| label `X` | label `Y`, supports `X` < 0.3 | **AMBIGUOUS**, `CONTRADICTED` |
| label `X` | insufficient | CONFIDENT `X`, `NOT_ASSESSED` (or abstain if `require_rule_support`) |
| no label / untrained | any | **INSUFFICIENT_EVIDENCE** |

**A contradiction is never resolved.** A model confidence is an uncalibrated softmax; a rule
score is satisfied-over-evaluable weight against thresholds recorded `NOT_CALIBRATED`. Choosing
between two uncalibrated numbers would be arbitrary.

### Serve gating

Inherited from the rule engine rather than reimplemented, so there is only one serve policy.
It gates **both** directions:

- model says a serve class but serve context is not established → **AMBIGUOUS**
- model says a rally class but the contact opens a rally below the waist proxy → **AMBIGUOUS**

The second direction exists because `lift` was measured scoring **1.000** on a high serve —
they are kinematically near-identical, and the separator is that a serve opens a rally.

## Abstention

Returns a review state rather than a class when: the model is untrained, the window is
incomplete, model confidence is below 0.55, feature quality is below 0.5, serve context
contradicts the model, or model and rules disagree.

## Inference output

See §17 of the implementation report for a full example. Top-level keys: `event_id`, `stroke`
(`label`, `confidence`, `state`), `model` (`version`, `state`, `scores`, `modalities_used`),
`evidence` (`contact_confidence`, `feature_quality`, `rule_scores`,
`temporal_window_complete`, `explanation`), `validation` (`rule_agreement`, `abstained`,
`physical_consistency`), `latency_ms`, `versions`.

No field is named `probability`; a test walks the record to enforce that.

## Explainability

Every decision carries the rule conditions that **fired**, **failed** and were
**unevaluable**, plus evidence coverage. These are evaluated conditions over measured
features, not generated text — so an explanation cannot contradict the measurements.

## Latency

Per-arm inference, random-weight stand-in (latency is a property of architecture and active
columns, so it is valid; nothing else in that run is):

| arm | active columns | p50 ms |
|---|---|---|
| A pose only | 51 | ~1.6 |
| C pose + shuttle | 62 | ~1.6 |
| E + court | 76 | ~1.5 |
| F all modalities | 104 | ~1.5 |

~1.5 ms per event against a perception pipeline at 2.4–2.5 fps. The classifier is not the
bottleneck. VRAM was not measured in-process (CUDA unavailable there); the perception pass's
measured peak was 2.1 GB of 12 GB and dominates.

## Ablation

**2 of the 7 arms are degenerate.** `B_pose_racket` is identical to `A_pose_only` and
`D_pose_racket_shuttle` to `C_pose_shuttle`, because the racket modality contributes 0 columns.
**"Does racket help?" is not answerable by this ablation** — worth knowing before annotation
begins rather than after.

Method is `MASK_NOT_SLICE`: an arm masks excluded columns rather than narrowing the input, so
every arm has the same parameter count. That keeps one architecture and one checkpoint format
across arms, but an excluded modality is present-and-masked rather than absent, and a model
could in principle learn from the mask pattern. Slicing would need one architecture per arm.

## Limitations

1. **No trained checkpoint exists**; every accuracy figure is `NOT_MEASURABLE`.
2. **The racket modality is empty**, so 2 ablation arms are degenerate.
3. **No threshold is calibrated** — neither the model's (untrained) nor the rules'.
4. **The contact layer is `NOT_VALIDATED`**, so every decision inherits an unvalidated anchor.
5. **Abstention will be high on real footage** — shuttle visibility measured 0–42% on broadcast
   material, and the shuttle and court modalities depend on it.
6. **Player-independent splitting will likely be impossible** on the first corpus; the split
   reports it rather than claiming otherwise.
7. **`MASK_NOT_SLICE`** means ablation arms share parameters (above).

## Laya's role

**Optional, and after everything above.** Permitted later for explanation, coaching, tactical
reasoning and summarisation. It may receive the predicted stroke, confidences, rule evidence
and court context. It **may not** override the validated classifier without a separately
validated fusion policy, and stroke classification completes normally with Laya absent — which
is the current state, since Laya is not present in this repository at all.
