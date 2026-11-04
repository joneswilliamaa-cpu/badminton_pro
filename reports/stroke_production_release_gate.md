# Stroke production release gate

Generated 2026-09-22T06:56:17 by `scripts/run_stroke_release_gate.py`.


## Result: **FAIL**


| Requirement | Evidence | Status |
| --- | --- | --- |
| 9-class taxonomy declared | config/stroke_taxonomy.production.json, 9 classes | **PASS** |
| Dataset audit | reports/stroke_dataset_audit.json, 4 sources | **PASS** |
| Serve subtype labels | high_serve=absent, flick_serve=trainable, low_serve=absent | **FAIL** |
| Split integrity | ESTABLISHED, unit=MATCH, 12 matches | **PASS** |
| Class coverage | zero test instances for: high_serve, low_serve | **FAIL** |
| Checkpoint compatibility | scripts/validate_stroke_checkpoint.py exit=1 | **FAIL** |
| SHA256 of production candidate | artifacts/stroke_9class_candidate/ no candidate checkpoint exists | **NOT_ESTABLISHED** |
| Test evaluation | NOT_ESTABLISHED | **NOT_ESTABLISHED** |
| Unseen-match evaluation | NOT_ESTABLISHED | **NOT_ESTABLISHED** |
| Runtime integration | runtime loads outputs\stroke_models\BFMD_offline_tcn.pt; manifest-driven loading=False | **NOT_ESTABLISHED** |
| Regression tests | 15 passed, 0 failed | **PASS** |
| License/provenance | reports/production_data_provenance.md: BFMD carries no licence file and its weight shippability is unresolved | **FAIL** |

## The hard stop

Section 4 of the brief requires `high_serve`, `flick_serve` and `low_serve` to exist as independent ground-truth labels. Measured across every corpus in this repository:

| Subtype | Independent label exists | Instances | Held by | Trainable |
| --- | --- | --- | --- | --- |
| `high_serve` | **no** | 0 | none | **no** |
| `flick_serve` | yes | 170 | BFMD | yes |
| `low_serve` | **no** | 0 | none | **no** |

**PRODUCTION_GATE_STATUS = FAIL**

**reason = `serve_subtypes_not_present_in_ground_truth`**

Training was NOT attempted. Every requirement downstream of training is reported NOT_ESTABLISHED rather than skipped.


## Why NOT_ESTABLISHED is not PASS

Four requirements have no evidence because no model was trained: the candidate SHA256, the test evaluation, the unseen-match evaluation and manifest-driven runtime loading. Each is reported NOT_ESTABLISHED. The gate treats NOT_ESTABLISHED as blocking, so the overall result is FAIL rather than CONDITIONAL_PASS: a conditional pass would imply the remaining evidence is non-blocking, and evidence of model accuracy is not optional for a model release.

