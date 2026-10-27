# Stroke Decision Engine

**Training-free.** Nothing in `src/stroke_decision/` trains a model, loads a checkpoint, or
imports a deep-learning framework — a test walks the AST of every module to prove it. The
engine decides from measured geometry and kinematics against configured thresholds, with an
optional structured second opinion.

**Versions:** `stroke_decision_v1` (schema) · `stroke_rules_v1` (rules) ·
`production_9_class_v1` (taxonomy) · `stroke_decision_rules_v1` (config).

---

## Architecture

```
VIDEO
  ↓  existing perception pipeline (src/unified_pipeline.py) — NOT reimplemented
player · racket · shuttle · pose · court · tracking
  ↓  existing contact detector (src/contact/detect.py) — NOT reimplemented
contact event  +  31-frame window
  ↓  existing extractor (src/components/shot_features.py) — NOT reimplemented
grouped, unit-carrying, validity-tagged features
  ↓  src/stroke_decision/features.py        ADAPTER, not a second extractor
flat named quantities with (value, unit, state)
  ↓  src/stroke_decision/rules.py           deterministic per-class evidence scores
  ↓  src/stroke_decision/laya.py            structured second opinion — currently ABSENT
  ↓  src/stroke_decision/fusion.py          agreement / disagreement / abstention
  ↓  src/stroke_decision/validator.py       last gate before anything downstream reads it
9-class label  OR  a review state
```

Four existing components are **reused, not duplicated**: the perception pipeline, the contact
detector, the shot-feature extractor, and the evidence-state vocabulary. The only new
extraction code is an adapter that renames and projects what already exists.

## Inputs

| input | source | required |
|---|---|---|
| shot-feature record | `src/components/shot_features.py` → `extract(event, fps)` | yes |
| contact event | contact detector; needs `contact_frame`, `window_start/end`, `probability` | yes |
| rally context | rally layer; `{"is_rally_opening": bool}` | only for serve classes |
| fps | video metadata | optional |

## Features

Thirteen flat quantities, each a `(value, unit, state)` triple.

| feature | unit | used by |
|---|---|---|
| `contact_height_m` | metres | smash, drop, clear, drive, lift, net_shot, serve gating |
| `contact_confidence` | ratio | the gate on every class |
| `shuttle_speed_post_mps` | m/s | smash, drop, drive, net_shot, serves |
| `shuttle_speed_pre_mps` | m/s | recorded, not yet in a rule |
| `shuttle_vertical_velocity_mps` | m/s, signed | lift |
| `shuttle_trajectory_angle_deg` | degrees, negative = down | every trajectory rule |
| `shuttle_acceleration_mps2` | m/s² | recorded, not yet in a rule |
| `racket_speed_mps` | m/s | smash, drop, clear, flick_serve |
| `net_distance_m` | metres | drive, net_shot |
| `player_zone_normalised` | 0 = net, 1 = baseline | recorded |
| `landing_zone_normalised` | 0 = net, 1 = opponent baseline | clear, lift, net_shot, serves |
| `temporal_coverage_ratio` | ratio | recorded |
| `serve_context` | boolean | gates all nine |

**A missing measurement is never 0.0.** Zero is a legitimate speed and a legitimate angle, so
absence and measured-zero must be distinguishable; every non-`MEASURED` feature carries
`value=None`.

### Side-agnostic by construction

`left_arm_velocity`, `right_arm_velocity`, `left_wrist_trajectory`,
`right_wrist_trajectory`, `racket_hand`, `handedness` and `stroke_side` are **refused by
name**. `shot_features.py` tags them `NOT_RELIABLE_LEFT_RIGHT`, and the project measured ~13%
mirrored sides in its pose corpus. **Consequence: forehand/backhand contributes no evidence.**
That is a real limitation, not an omission.

## Rules

A class score is **satisfied weight ÷ evaluable weight**. A condition whose feature is
unusable is `UNEVALUATED` — not failed.

That distinction is load-bearing. If missing conditions counted as failures, a class needing
two features would outscore a class needing four, and the engine would drift toward the
sparsest class rather than the right one. Instead a class scored on part of its evidence
reports the score that part supports, plus its coverage; below `min_feature_quality` (0.5) it
is **gated** rather than scored.

Every threshold lives in `config/stroke_decision_rules.json` with a documented unit. **None
has been validated against labelled badminton** — `calibration_status` is `NOT_CALIBRATED`.

### Serve gating is symmetric

- Serve context not established → the three serve classes are **gated**.
- Serve context established → the six rally classes are **gated**.

The second direction is badminton, not bookkeeping. A high serve is kinematically almost
identical to a lift — low contact, steep upward trajectory, ascending shuttle, rear landing —
and before this gate existed `lift` scored **1.000** on a high serve, tying it and forcing
`AMBIGUOUS`. The separator is not the swing; it is that a serve opens a rally.

## Laya integration

**Laya is not present in this repository.** A repository-wide search found the string only
inside the words *displayable* and *playable*: no module, no installed package, no endpoint,
no credential, no configuration. The adapter is written against a declared contract and
reports `NOT_CONFIGURED`.

Laya receives **structured evidence JSON only** — never a video, a frame or a pixel. Its reply
is validated against the frozen nine:

| reply | outcome |
|---|---|
| one of the nine | `OK`, decision accepted |
| `UNCERTAIN` / `INSUFFICIENT_EVIDENCE` | `OK`, abstention recorded, no class |
| a bare `serve` | **`INVALID_CLASS`** — rejected, **never mapped to a subtype** |
| `block` / `push` / `press` / `net_kill` / grip names | `INVALID_CLASS` |
| not JSON, wrong type, no `decision` | `MALFORMED` / `NO_DECISION` |
| slower than the timeout | `TIMEOUT` |
| transport raised | `UNAVAILABLE` |

`KeyboardInterrupt` and `SystemExit` propagate — an operator stopping the run is not a Laya
failure. Everything else becomes `UNAVAILABLE`, because §10 requires that the video pipeline
never die because Laya misbehaved.

## Fusion

| rule | Laya | result |
|---|---|---|
| CONFIDENT `X` | `X` | **CONFIDENT `X`**, agreement true, confidence averaged |
| CONFIDENT `X` | `Y` | **AMBIGUOUS**, no label |
| CONFIDENT `X` | unavailable / invalid / abstained | **CONFIDENT `X`**, rule verdict stands |
| UNCERTAIN / AMBIGUOUS | any class | **unchanged** — Laya alone is not sufficient |
| INSUFFICIENT_EVIDENCE | any class | **INSUFFICIENT_EVIDENCE** — and Laya is not even called |

**Laya can never rescue insufficient evidence.** The missing input is a measurement, and a
language model cannot supply one. That is the whole safety argument for this design: Laya only
agrees or disagrees about evidence that already exists.

Disagreement is **not** resolved. Choosing between two uncalibrated numbers would be arbitrary
dressed as a method.

## Evidence states

Reused verbatim from `shot_features.py` so a decision and a feature record describe validity
in the same words: `MEASURED`, `MISSING`, `UNAVAILABLE`, `AMBIGUOUS`, `NOT_VALIDATED`.

`contact_confidence` is `NOT_VALIDATED` — the contact layer is unvalidated in this project, so
its confidence is used as a gate without being treated as calibrated.

## Confidence semantics

| term | meaning |
|---|---|
| `evidence_score` / `rule_evidence_score` | satisfied ÷ evaluable weight, from configured thresholds |
| `decision_confidence` | the fused score; **not** a probability |
| `feature_quality` | fraction of features that were `MEASURED` |
| `contact_confidence` | the contact layer's own number, uncalibrated |

No field is named `probability`, and the validator fails any record that introduces one.

## Human review

Returns a review state rather than a forced class when: the 31-frame window is incomplete,
contact confidence is below threshold, no class reached `min_feature_quality`, the top score is
below `min_evidence_score`, two classes are within `min_margin_over_runner_up`, or rule and
Laya disagree.

`NOT_A_STROKE` is **reserved for a human**. The engine never asserts it, because rejecting the
premise of a contact event is a judgement the unvalidated contact layer cannot make about
itself.

## Configuration

`config/stroke_decision_rules.json` — contact height, racket speed, shuttle speed, trajectory
angle, vertical velocity, net distance, landing zone, court zone, serve context, per-class
evidence weights, and the decision thresholds. Every threshold carries a unit from a declared
unit table, and a test enforces that.

## Latency

Measured per stage on every decision. On the mechanism suite, rule-only: **~0.08 ms total**
(feature extraction 0.02, rules 0.04, fusion 0.001). Laya adds its own round trip, bounded by
`timeout_seconds` (default 8 s) and enforced on a worker thread so a hung transport cannot hold
the pipeline. Synchronous and async-queue modes are both declared; synchronous is implemented.

The engine adds a fraction of a millisecond to a pipeline that runs at **2.4–2.5 fps**, so it
is not the bottleneck and does not change the existing performance profile.

## Benchmark methodology

`scripts/benchmark_stroke_decision.py` compares rule-only, Laya-only and fusion.

**Accuracy, macro F1, per-class precision and recall, and the confusion matrix are
`NOT_MEASURABLE`** — the project holds **0** approved stroke annotations. Latency, abstention
rate, ambiguous rate and record validity need no labels and are measured, explicitly labelled
as *mechanism* measurements on configured class shapes rather than accuracy on real badminton.

The arm comparison currently reports `NOT_COMPARABLE`: all three arms produce identical state
distributions because the stand-in transport returns the class each shape was built for, so
fusion never sees a disagreement. That is not evidence that Laya adds nothing.

## Limitations

1. **No threshold is validated.** `NOT_CALIBRATED`. Every number is a starting value from the
   geometry of the sport.
2. **Laya is absent**, so only its failure paths are exercised in production.
3. **No accuracy figure exists**, and none can until annotations do.
4. **Forehand/backhand is unavailable** — the side features are known-unreliable.
5. **`landing_zone_normalised` is frequently unmeasured.** Estimating a landing point from a
   partial trajectory would be a model, not a measurement, so clear/drop/serve-destination
   rules often go unevaluated.
6. **A smash can be named without contact height.** The shuttle kinematics alone satisfy 80% of
   the smash weight, so `missing_contact_height` still yields CONFIDENT smash. Defensible —
   30 m/s descending at −35° is a smash — but it is a case where a class is named on partial
   evidence.
7. **The contact layer is `NOT_VALIDATED`**, so every decision inherits an unvalidated premise.
8. **`AMBIGUOUS` and `UNCERTAIN` will be common on real footage**, because shuttle visibility
   on broadcast material measured 0–42% and the trajectory features depend on it.
