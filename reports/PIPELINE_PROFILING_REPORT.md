# Pipeline profiling

For engineers and the project owner. Date: 2026-11-13. Phases C1 and C3.

**What was profiled:** the production configuration (the one `scripts/analyse_video.py`
builds), on a generated 720p singles video of 120 frames, on the machine below. Timing is
real. The video content is synthetic, so detection counts, and the per-player cost that
depends on them, differ from real footage.

| Item | Value |
| --- | --- |
| GPU | NVIDIA RTX 3060, 12 GB |
| CPU | Intel i7-13700K |
| RAM | 64 GB |
| Software | Python 3.13.14, torch 2.13.0+cu126, FP16 inference |
| Records | `evaluation/results/memory_stability_raw.json` (10 runs in one process), `evaluation/results/shuttle_profile.json` |

The machine was otherwise idle for both measurements.

## 1. End to end

| Measure | Value |
| --- | --- |
| Throughput, warm (9 runs) | 3.37 to 3.42 frames per second |
| Throughput, first run in a new process | 3.34 fps |
| Time per frame, warm | 293 ms |
| Real-time factor at 30 fps | about 0.11: **roughly 9 minutes of processing per minute of video** |
| Model loading, once per process | 7.6 s (pipeline construction 8.8 s) |

Unchanged from the last round (3.32 to 3.39 fps). Nothing in this round made the pipeline
faster.

## 2. Per stage

Mean milliseconds per frame over the 9 warm runs. The pipeline's own stopwatch accumulates
across runs on a reused instance (defect O7, in a hash-pinned file), so each figure is the
difference between consecutive runs' totals. Some stages are nested inside others, so the
column does not sum exactly to the end-to-end figure.

| Stage | Mean ms/frame | Range over runs | Share of the 293 ms frame |
| --- | --- | --- | --- |
| **Shuttle detection** | **204.8** | 203.4 to 205.3 | **69.8%** |
| Racket detection | 31.6 | 31.4 to 31.7 | 10.8% |
| Record assembly and validation | 17.4 | 16.5 to 18.1 | 5.9% |
| Pose | 16.0 | 15.2 to 16.7 | 5.5% |
| Court keypoints | 14.5 | 14.3 to 14.6 | 4.9% |
| Person detection | 13.6 | 13.4 to 13.8 | 4.6% |
| Court pre-processing | 9.0 | 8.7 to 9.2 | 3.1% |
| Detector pre-processing (frame resize) | 1.0 | | 0.3% |
| Shot-boundary check | 0.8 | | 0.3% |
| Tracking | 0.4 | | 0.1% |
| Pose quality gate | 0.25 | | under 0.1% |
| Contact detection (pipeline layer) | 0.11 | | under 0.1% |
| Identity, analytics, attribution, segmentation layers | under 0.05 each | | under 0.1% |

Outside the per-frame loop:

| Item | Value | Note |
| --- | --- | --- |
| Video decoding | 1.4 ms/frame | measured by decoding the file alone |
| Record serialisation | 0.21 ms/frame | JSON lines to a file. There is no database |
| Rendering the annotated video | not measured this round | measured last round with annotation on (`PERFORMANCE_BENCHMARK_REPORT.md`) |
| Contact and stroke classification (display time) | not measured this round | runs in the dashboard, once per analysis, then cached |

**The shuttle detector is 70% of the frame.** The next largest stage is a seventh of it.

### Distribution

The pipeline's stopwatch records totals, not per-frame samples, so p95 and p99 are not
available per stage from it. For the shuttle stage they were measured directly, per frame,
with the GPU synchronised around each call (110 frames after warm-up):

| Shuttle stage | Mean | Median | p95 | p99 | Min | Max |
| --- | --- | --- | --- | --- | --- | --- |
| ms per frame | 202.6 | 203.7 | 207.0 | 209.6 | 196.9 | 210.1 |

The stage is steady: p99 is 3% above the mean. Per-frame distributions for the other stages
were not collected.

### Inside the shuttle stage

One call processes the 9 tiles of one frame.

| Part | ms per frame | Share |
| --- | --- | --- |
| Network forward pass (9 tiles) | 189.0 | **93%** |
| The library's pre- and post-processing | 14.1 | 7% |
| Unpacking and cross-tile suppression | 0.04 | 0% |
| Cutting the tiles | 0.006 | 0% |

The stage is bound by the network's own computation, not by data handling, tensor transfers
or Python overhead. Each 256-pixel tile is run at the checkpoint's 1024-pixel input
resolution, nine times per frame.

## 3. Resources

Sampled during the 10-run session:

| Measure | Value |
| --- | --- |
| GPU utilisation | mean 82%, peak 100% |
| Peak GPU memory allocated by the process | 2,116 MB |
| GPU memory in use on the device (includes a resident language model) | about 3,000 MB |
| Process memory (RSS) | mean 2,278 MB, peak 2,527 MB |
| **CPU** | **mean about 1,470% of one core (about 15 cores busy), peak 1,650%** |

The CPU figure is a finding. The per-frame work is on the GPU, yet about fifteen cores are
busy throughout. The stage timings do not explain it (the CPU-side stages total under 30 ms a
frame), which points at library thread pools spinning while they wait. It was not
investigated further in this round. It matters for a multi-user server: two analyses at once
would contend for the same cores.

## 4. Memory and reliability over repeated analyses

Ten analyses of the same video in one process, with the models staying loaded. Measured after
each run returned:

| Run | fps | Process memory (MB) | GPU allocated (MB) | GPU reserved (MB) | Threads | OS handles | Open files | Child processes | Component failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 (cold) | 3.34 | 2,298 | 858.5 | 2,401.2 | 157 | 733 | 24 | 0 | 0 |
| 2 | 3.42 | 2,323 | 858.5 | 2,401.2 | 156 | 725 | 24 | 0 | 0 |
| 5 | 3.37 | 2,305 | 858.5 | 2,401.2 | 152 | 723 | 24 | 0 | 0 |
| 10 | 3.38 | 2,326 | 858.5 | 2,401.2 | 152 | 722 | 24 | 0 | 0 |

(All ten rows are in the record.)

| Check | Result |
| --- | --- |
| GPU memory growth | none: allocated and reserved are identical after every run |
| Process memory growth | none: it moves between 2,298 and 2,326 MB with no trend |
| Stale handles | none: handles 719 to 733, open files constant at 24 |
| Orphaned subprocesses | none |
| Incomplete outputs | none: 120 records per run |
| Duplicate records | not applicable: records are written to a file per run; there is no database |
| Throughput drift | none: 3.37 to 3.42 fps |

`torch.cuda.empty_cache()` is not called anywhere in this measurement; the figures are what
the process holds on its own.

**MEMORY_STABILITY_VERIFIED: YES**, for this case: one process, one short video, ten
repetitions. Not covered: long videos (the record buffer and the tracker's history over tens
of thousands of frames), many different videos, and several analyses at the same time.

## 5. What the profile says

1. The only stage worth optimising for throughput is shuttle detection.
2. Inside it, the only thing worth optimising is the forward pass.
3. Everything else combined is 30% of the frame: removing all of it would give 1.4 times the
   speed.
4. Real time (30 fps) would need the frame to drop from 293 ms to 33 ms. That is not reachable
   by tuning.

`PERFORMANCE_OPTIMIZATION_REPORT.md` covers what was tried.
