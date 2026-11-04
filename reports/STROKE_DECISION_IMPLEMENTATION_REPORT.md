# Stroke Decision Engine — implementation report

**Status: `NOT_PRODUCTION_READY` — 13 gates PASS, 0 FAIL, 2 NOT_MEASURED.**

Training-free, deterministic-first, 9-class. Two mandatory gates are open and both are
external blockers rather than defects: **Laya does not exist in this repository**, and **no
ground truth exists to benchmark against**.

---

## 1. Files created

| path | role |
|---|---|
| `src/stroke_decision/__init__.py` | version constants |
| `src/stroke_decision/schema.py` | decision record, states, taxonomy enforcement |
| `src/stroke_decision/features.py` | **adapter** over the existing extractor |
| `src/stroke_decision/rules.py` | deterministic per-class evidence engine |
| `src/stroke_decision/laya.py` | structured decision adapter + every failure path |
| `src/stroke_decision/fusion.py` | agreement / disagreement / abstention |
| `src/stroke_decision/validator.py` | last gate before downstream reads a record |
| `config/stroke_decision_rules.json` | every threshold, with units |
| `scripts/validate_stroke_decision.py` | the readiness gates |
| `scripts/benchmark_stroke_decision.py` | offline benchmark, 3 arms |
| `tests/test_stroke_decision_features.py` | 12 tests |
| `tests/test_stroke_decision_rules.py` | 15 tests |
| `tests/test_stroke_decision_laya.py` | 20 tests |
| `tests/test_stroke_decision_fusion.py` | 18 tests |
| `tests/test_stroke_decision_integration.py` | 14 tests |
| `docs/STROKE_DECISION_ENGINE.md` | architecture, features, rules, limitations |
| `reports/stroke_decision_benchmark.{md,json}` | generated |
| `reports/stroke_decision_validation.json` | generated |

## 2. Files modified

**None.** Every artefact above is new. No existing module, config, dataset, schema or test was
edited.

## 3. Existing files deliberately untouched

| file | why |
|---|---|
| `streamlit_app/services/stroke_annotation_service.py` | the **7-class** contract (`OTHER`/`UNCLEAR`/`NOT_A_SHOT`). A test asserts it still contains `NOT_A_SHOT` and no `stroke_decision` reference, and that no engine module imports it. |
| `src/components/shot_features.py` | **reused**, not duplicated. `features.py` is an adapter over its output; its own suite still passes 54/54. |
| `src/contact/detect.py`, `src/unified_pipeline.py` | reused as-is; no detector is reloaded and no video is re-decoded. |
| `src/schemas/perception_schema.py` | the decision schema is **additive** and sits under an event key without changing any existing field. |
| dashboard / coach modules | untouched. |
| `outputs/analysis/` | **no perception record was written.** The engine consumes existing records. |

## 4. Architecture

```
existing perception → existing contact detector → 31-frame window
  → shot_features.extract()        [existing]
  → features.py     adapter: flat (value, unit, state) triples
  → rules.py        per-class evidence scores, deterministic
  → laya.py         structured second opinion (absent → NOT_CONFIGURED)
  → fusion.py       agree / disagree / abstain
  → validator.py    refuse contradictions
  → 9-class label OR review state
```

Four existing components reused, not duplicated. The only new extraction code renames and
projects what already exists.

## 5. Feature list

Thirteen flat quantities, each `(value, unit, state)`: `contact_height_m`,
`contact_confidence`, `shuttle_speed_post_mps`, `shuttle_speed_pre_mps`,
`shuttle_vertical_velocity_mps`, `shuttle_trajectory_angle_deg`, `shuttle_acceleration_mps2`,
`racket_speed_mps`, `net_distance_m`, `player_zone_normalised`, `landing_zone_normalised`,
`temporal_coverage_ratio`, `serve_context`.

**A missing measurement is never 0.0.** Seven side-dependent features are **refused by name**
(`racket_hand`, `handedness`, `stroke_side`, per-arm velocities and wrist trajectories) because
`shot_features.py` tags them `NOT_RELIABLE_LEFT_RIGHT`. Forehand/backhand therefore contributes
no evidence.

## 6. Rule engine

Score = **satisfied weight ÷ evaluable weight**. An unusable feature makes its condition
`UNEVALUATED`, never failed — otherwise a class needing two features would outscore one needing
four, and the engine would drift toward the sparsest class. Below 0.5 coverage a class is
**gated** rather than scored.

**Serve gating is symmetric, and that came out of a real finding.** Before the second direction
existed, `lift` scored **1.000** on a high serve — they are kinematically near-identical (low
contact, steep upward trajectory, ascending shuttle, rear landing) — tying it and forcing
`AMBIGUOUS`. The separator is that a serve opens a rally. So when serve context is established
the six rally classes are gated, exactly as the serve classes are gated when it is not.

## 7. Laya integration

**Laya is absent from this repository.** A repository-wide search found the string only inside
*displayable* and *playable*. No module, no installed package, no endpoint, no credential, no
configuration. Reported as a blocker rather than invented: `call()` with no transport returns
`NOT_CONFIGURED` and never guesses a request shape.

Laya receives structured evidence JSON only — never a frame. Its reply is validated against the
frozen nine. A bare `serve` is **rejected, not mapped** to a subtype; so are `block`, `push`,
`press`, `net_kill` and grip names.

## 8. Fusion logic

| rule | Laya | result |
|---|---|---|
| CONFIDENT `X` | `X` | CONFIDENT `X`, agreement true |
| CONFIDENT `X` | `Y` | **AMBIGUOUS**, no label, no tie-break |
| CONFIDENT `X` | unavailable / invalid / abstained | CONFIDENT `X`, rule stands |
| UNCERTAIN / AMBIGUOUS | any class | unchanged — Laya alone insufficient |
| INSUFFICIENT_EVIDENCE | any class | INSUFFICIENT_EVIDENCE; Laya not called |

**Laya can never rescue insufficient evidence** — the missing input is a measurement. That is
the safety argument for the whole design.

## 9. Fallback behaviour

Every Laya failure mode is implemented and tested: not configured, disabled, transport raised,
timeout (enforced on a worker thread), malformed, no decision, invalid class, generic serve,
abstention. In all of them the rule verdict stands and the pipeline continues.

`KeyboardInterrupt` and `SystemExit` propagate deliberately — an operator stopping the run is
not a Laya failure. Everything else, including exceptions outside the `Exception` hierarchy,
becomes `UNAVAILABLE`. **That last case was a real defect a test caught**: a bare
`BaseException` from a transport originally escaped `call()` and would have crashed the video
pipeline.

## 10. Taxonomy validation

Exactly nine, read from `config/stroke_taxonomy.dataset.json` — never written down in engine
code. The schema refuses: a forbidden label in any spelling, a label on a review state, a
`CONFIDENT` state with no label, a non-canonical class in `rule_scores`, an unknown evidence
state, and any field named `probability`. 6 of 6 forbidden labels refused at the gate.

## 11. Test results

| suite | result |
|---|---|
| `test_stroke_decision_features.py` | **12 passed, 0 failed** |
| `test_stroke_decision_rules.py` | **15 passed, 0 failed** |
| `test_stroke_decision_laya.py` | **20 passed, 0 failed** |
| `test_stroke_decision_fusion.py` | **18 passed, 0 failed** |
| `test_stroke_decision_integration.py` | **14 passed, 0 failed** |
| **new total** | **79 passed, 0 failed** |

Regression, unchanged: `test_shot_features` 54 · `test_manual_annotation` 20 ·
`test_roboflow_annotation_batch` 24 · `test_production_dataset` 20 · `test_serve_collection` 20
· `test_hierarchical_stroke` 20 · `test_serve_annotation_gate` 20 ·
`test_production_stroke_model` 15.

`test_stroke_inference.py` is 22 passed / 1 failed — **identical to the pre-existing baseline**
(a `pre_frames=30` vs `15` checkpoint mismatch), unrelated to this work. No existing assertion
was weakened and no test was deleted.

## 12. Benchmark results

**`ACCURACY_NOT_MEASURABLE_NO_GROUND_TRUTH`.**

| metric | value |
|---|---|
| approved annotations available | **0** |
| accuracy / macro F1 / per-class P / per-class R / confusion matrix | **`NOT_MEASURABLE`** |

Measured instead, on a mechanism suite (260 decisions per arm), labelled as mechanism not
accuracy:

| arm | abstention | ambiguous | insufficient | p50 latency | invalid records |
|---|---|---|---|---|---|
| rule_only | 15.4% | 7.7% | 0.0% | 0.230 ms | 0 |
| laya_only | 15.4% | 7.7% | 0.0% | 0.352 ms | 0 |
| rule_plus_laya | 15.4% | 7.7% | 0.0% | 0.353 ms | 0 |

**Arm comparison: `NOT_COMPARABLE`.** All three are identical because the stand-in transport
returns the class each shape was built for, so fusion never sees a disagreement. That is *not*
evidence that Laya adds nothing.

Failure cases: `missing_shuttle` → UNCERTAIN · `missing_racket` → CONFIDENT smash ·
`missing_contact_height` → CONFIDENT smash · `between_drop_and_net_shot` → AMBIGUOUS.

## 13. Latency

Per stage, rule-only: feature extraction 0.018 ms, rules 0.043 ms, fusion 0.001 ms, **total
~0.08 ms**. Against a perception pipeline running at **2.4–2.5 fps**, the engine is not the
bottleneck and does not change the existing performance profile. Laya is bounded by
`timeout_seconds` (8 s default) on a worker thread.

## 14. Known limitations

1. **No threshold is validated** — `calibration_status: NOT_CALIBRATED`.
2. **Laya is absent**; only its failure paths run in production.
3. **No accuracy figure exists** and none can until annotations do.
4. **Forehand/backhand unavailable** — side features are known-unreliable.
5. **`landing_zone_normalised` is often unmeasured**; estimating it would be a model, not a
   measurement, so destination rules frequently go unevaluated.
6. **A smash can be named without contact height** — kinematics alone satisfy 80% of its
   weight. Defensible, but a class named on partial evidence.
7. **The contact layer is `NOT_VALIDATED`**, so every decision inherits an unvalidated premise.
8. **Abstention will be high on real footage** — shuttle visibility measured 0–42% on
   broadcast material, and the trajectory features depend on it.

## 15. Production-readiness status

**`NOT_PRODUCTION_READY`.** 13 PASS · 0 FAIL · 2 NOT_MEASURED.

| gate | verdict |
|---|---|
| taxonomy is exactly nine | PASS |
| taxonomy enforcement refuses forbidden labels | PASS |
| rule engine deterministic | PASS |
| 31-frame window enforced | PASS |
| serve subtype enforcement | PASS |
| Laya failure fallback | PASS |
| ambiguous events abstain | PASS |
| decision schema validated | PASS |
| configuration versioned | PASS |
| no secrets logged | PASS |
| latency measured | PASS |
| confidence not claimed as probability | PASS |
| existing 7-class contract unchanged | PASS |
| **Laya integration validated** | **NOT_MEASURED** — Laya absent |
| **offline benchmark completed** | **NOT_MEASURED** — 0 ground-truth samples |

`NOT_MEASURED` is not a pass. Both open gates need something this repository does not contain.

## 16. Exact commands

```bash
python scripts/validate_stroke_decision.py        # the readiness gates
python scripts/benchmark_stroke_decision.py       # 3-arm offline benchmark

python tests/test_stroke_decision_features.py
python tests/test_stroke_decision_rules.py
python tests/test_stroke_decision_laya.py
python tests/test_stroke_decision_fusion.py
python tests/test_stroke_decision_integration.py
```

## 17. Example output

```json
{
  "schema_version": "stroke_decision_v1",
  "event_id": "ev_test_1",
  "contact_frame": 500,
  "stroke": {
    "label": "smash",
    "label_display": "Smash",
    "decision_state": "CONFIDENT",
    "decision_confidence": 1.0
  },
  "evidence": {
    "contact_confidence": 0.9,
    "temporal_window_complete": true,
    "feature_quality": 0.846154,
    "rule_scores": {"smash": 1.0, "clear": 0.4, "drop": 0.25, "drive": 0.0,
                    "lift": 0.0, "net_shot": 0.2, "high_serve": 0.0,
                    "flick_serve": 0.0, "low_serve": 0.0},
    "rule_label": "smash",
    "rule_evidence_score": 1.0,
    "laya_decision": null,
    "laya_confidence": null,
    "laya_status": "NOT_CONFIGURED",
    "agreement": null,
    "confidence_semantics": "rule_evidence_score and decision_confidence are EVIDENCE SCORES from configured thresholds. calibration_status is NOT_CALIBRATED, so neither is a probability."
  },
  "reasons": ["LAYA_NOT_CONFIGURED_RULE_VERDICT_STANDS"],
  "latency_ms": {"feature_extraction_ms": 0.018, "rule_engine_ms": 0.043,
                 "laya_ms": 0.011, "fusion_ms": 0.001, "total_decision_ms": 0.073},
  "versions": {
    "decision_schema_version": "stroke_decision_v1",
    "taxonomy_version": "production_9_class_v1",
    "rule_engine_version": "stroke_rules_v1",
    "config_version": "stroke_decision_rules_v1",
    "calibration_status": "NOT_CALIBRATED",
    "laya_status": "NOT_CONFIGURED"
  }
}
```

## Blockers to escalate

1. **Supply Laya**, or confirm it should be dropped. Needed: an endpoint or local model path, a
   model name and a version string. Until then the engine runs rule-only, which is a supported
   configuration — not a degraded one.
2. **Supply ground truth.** No accuracy claim is possible without approved annotations, and the
   annotation queue is itself blocked on the footage rights determination.

Neither blocker prevents the engine from running. Both prevent calling it production-ready.
