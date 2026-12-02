# Performance benchmark report

For engineers and the project owner. Date: 2026-11-12. Result label: **SYNTHETIC_ONLY** (generated
video). The compute cost is real; the content is not, so detection-dependent costs differ from
real matches.

## 1. Hardware, verified before the runs

| Item | Value |
| --- | --- |
| GPU | NVIDIA GeForce RTX 3060, 12 GB (driver 610.88), CUDA 12.6, torch 2.13.0 |
| CPU | 13th Gen Intel Core i7-13700K, 24 logical CPUs |
| RAM | 63.7 GB |
| OS | Windows 11 Pro; Python 3.13.14 (`.venv313`) |

The previously reported hardware matches.

## 2. Method

**Isolation and what counts as a run:**

- One fresh process per configuration (`evaluation/runners/run_pipeline_benchmark.py`), on an
  otherwise idle machine.
- Inside a process, run 0 is the cold run (first inference after the models load) and runs 1–2
  are warm.
- Production configuration, exactly as `analyse_video.py` builds it.

**Measurement:**

- Per-stage figures are differences of the pipeline's cumulative totals between consecutive runs.
  The pipeline's own `stage_timing` accumulates across runs on one instance (defect O7), and the
  cumulative values are kept in each record for audit.
- Resources were sampled every 0.5 s: process CPU and RSS via psutil, GPU via nvidia-smi.

**Discarded results:** an earlier matrix was discarded, and is listed in
`evaluation/results/superseded.json`. Two of its configurations overlapped CPU-heavy test runs, and
its warm stage figures were cumulative.

**Records:** `evaluation/results/history/pipeline_performance-20261112T050009Z-48b095` …
`-052518Z-5d754d` (6 configurations).

## 3. Results

| Configuration | Frames | Model load (s) | Cold fps | Warm fps | Real-time factor | Processing per minute of video | Warm ms / frame | Peak VRAM (allocated) | Component failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 720p, 4 s | 120 | 7.5 | 3.34 | **3.37** | 0.112 | 8.9 min | 297 | 2,116 MB | 0 |
| 720p, 20 s | 600 | 7.9 | 3.31 | **3.34** | 0.111 | 9.0 min | 299 | 2,116 MB | 0 |
| 1080p, 4 s | 120 | 7.4 | 3.34 | **3.39** | 0.113 | 8.9 min | 295 | 2,116 MB | 0 |
| 1080p, 20 s | 600 | 7.7 | 3.32 | **3.32** | 0.111 | 9.0 min | 301 | 2,116 MB | 0 |
| 720p, 4 s, doubles scene | 120 | 7.5 | 3.58 | 3.65 | 0.122 | 8.2 min | 274 | 2,116 MB | 0 |
| 720p, 4 s, annotated output | 120 | 7.4 | 3.32 | 3.37 | 0.112 | 8.9 min | 297 | 2,116 MB | 0 |

**Doubles row:** the rendered doubles figures were detected only at confidence 0.11–0.53, below
the tracker's 0.7 new-track threshold, so no player track was confirmed. That run therefore did no
pose work and is faster for that reason only. It is not a doubles measurement.

**Percentiles:** p50, p95 and p99 per-frame latency are not reported. Each configuration has two
warm runs, and the framework refuses percentiles below 5, 20 and 100 samples. The pipeline's
per-chunk samples are in the records.

### 3.1 Where the time goes (warm, ms per frame, 720p 20 s)

| Stage | ms / frame | Share of 298 ms |
| --- | --- | --- |
| **Shuttle detection (RF-DETR, tiled)** | **203.8** | **68%** |
| Racket detection | 31.3 | 11% |
| Assemble + validate the record | 22.7 | 8% |
| Pose (ViTPose, ~1.9 players) | 21.2 | 7% |
| Court keypoints | 14.4 | 5% |
| Person detection | 13.6 | 5% |
| Everything else (tracker, analytics, contact layers, identity) | < 3 | < 1% |

**Costs outside the main loop:**

| Item | Cost |
| --- | --- |
| Video decoding alone | 1.3 ms/frame (720p), 2.8–3.0 ms/frame (1080p) |
| Writing the records file | 0.2 ms/frame |
| Annotated rendering | 3.7 ms/frame (the throughput change is within run-to-run noise) |
| Contact + stroke TCN + rally block at display time | ≈1 ms/frame (7.0 s for 7,027 frames; rally benchmark) |

### 3.2 Resources (720p 20 s / 1080p 20 s)

| Resource | Value |
| --- | --- |
| GPU utilisation | mean 81%, peak 100% |
| GPU memory, whole device | ~3.0 GB |
| Allocated peak | 2,116.4 MB, identical in every run, length and resolution: the allocation pattern is fixed, not a recorded constant |
| Process CPU | mean ~1,500% (~15 of 24 logical CPUs busy) |
| Resident memory | peak 2.6 GB |

## 4. Bottlenecks and what they mean

**1. The shuttle detector is two thirds of the cost.** Throughput is resolution-independent
because every model runs on a fixed 640×640 input (shuttle: 256 px tiles). Faster turnaround
therefore needs a cheaper shuttle stage: fewer tiles, a smaller model, or a lower frame stride for
the shuttle only. Each option needs re-validation of shuttle recall on eligible data.

**2. About 9 minutes of processing per minute of video.**

- A 10-minute match takes about 1.5 hours; a full match (~45 min) about 6.75 hours.
- Whether that is acceptable is a product decision: `acceptance_thresholds.yaml` marks the
  real-time factor TARGET_PENDING_OWNER_APPROVAL.
- The dashboard's runtime estimate (3.1 fps) matches this measurement.

**3. Memory is not the constraint.** 2.1 GB allocated on a 12 GB card.

## 5. Reliability measured alongside

| Check | Result |
| --- | --- |
| Cold to warm | difference under 2% (model load ~7.5 s once per process) |
| Repeated processing | three runs per process, identical frame counts, records and allocated peak |
| Multiple sequential analyses | the warm runs are sequential analyses on one pipeline instance |
| Recovery after an inference failure | `tests/test_full_validation_pipeline.py` test 07 |

## 6. Not run

| Item | Note |
| --- | --- |
| Long-video soak (≥ 10 min) | ~1.5 h per run |
| Different frame-sampling rates (`stride` > 1) | production uses stride 1 |
| Database write time | the project stores files; there is no database |
| CPU-only throughput | the silent CPU fallback is reported in `SECURITY_AND_RELIABILITY_REPORT.md` |
