# Evaluation framework

The benchmark framework of the full functional validation (BADMINTON-FULL-VALIDATION-001,
2026-11-12). It measures what the platform does, on data it is allowed to use, and records every
result so it can be reproduced.

## What may be evaluated

The eligibility decisions are in `datasets/evaluation_manifest.json`:

- **Synthetic data generated here** is usable. Every result on it is `SYNTHETIC_ONLY`, never
  real-match performance.
- **`roboflow:badminton-pose-estimation-keypoints` v1** is usable for evaluation only. It is
  LICENSED_DATASET (CC BY 4.0, verified), but its frame content rights are NEEDS_REVIEW.
- **Nothing else.** Broadcast, research-only, legal-review and unknown-provenance collections are
  not opened. No first-party footage exists.

The owner's analysis policy (`config/video_analysis_policy.json`, UNRESTRICTED) lets the product
analyse any video. It is not an evaluation permission and is not relied on.

## Layout

| Path | What it holds |
| --- | --- |
| `core.py` | benchmark records: ids, git commit, model SHA-256, config hash, environment, append-only history, result-label rules |
| `metrics/` | detection (pycocotools AP), tracking (CLEAR-MOT, IDF1, HOTA), classification, temporal events and segments, geometry, performance percentiles and resource sampling |
| `synthetic/` | generators with exact ground truth: court scenes, player/detector streams, a complete analysis, rendered match video |
| `benchmarks/` | one module per component; `run(cfg)` returns records |
| `runners/` | `run_model_benchmarks.py` (component benchmarks), `run_pipeline_benchmark.py` (performance, one process per configuration; `--integration` for the end-to-end checks) |
| `reports/benchmark_summary.py` | rebuilds `results/*_benchmarks.json` and `results/evaluation_manifest.json` from the history |
| `config/` | `benchmark_config.yaml` (every setting, hashed into each record), `acceptance_thresholds.yaml` (Phase Q criteria) |
| `schemas/benchmark_result.schema.json` | the record schema (checked on every write) |
| `results/history/` | one JSON file per benchmark run; never overwritten |
| `results/superseded.json` | records that must not be used, and why |

### Why the video benchmarks live in `tests/`

Video-reading checks are in `tests/test_full_validation_pipeline.py`. The video eligibility gate
lets only tests and the synthetic demo name a generated video
(`tests/test_video_eligibility_routes.py` test 09), so nothing in this package names it. A test in
`tests/test_evaluation_framework.py` enforces that.

## Reproduce

```
python -X utf8 -m pytest -q tests/test_evaluation_framework.py          # metric known-answer tests
python -X utf8 evaluation/runners/run_model_benchmarks.py --all
python -X utf8 evaluation/runners/run_pipeline_benchmark.py --integration
python -X utf8 evaluation/runners/run_pipeline_benchmark.py              # ~35 min, GPU
python -X utf8 evaluation/reports/benchmark_summary.py
```

Run with the `.venv313` interpreter.

**Pose benchmark:** it first needs `scripts/eval_pose_accuracy.py --split test --end-to-end
--tag fullval_20261112` (the person-detector arm).

**Rules for reliable numbers:**

- Run GPU benchmarks on an otherwise idle machine. The performance runner starts a fresh process
  per configuration.
- A result can be PASS only when it was measured on eligible real data and met an
  owner-approved target. `core.decide` refuses anything else.
