# Performance optimisation

For engineers and the project owner. Date: 2026-11-13. Phases C2 and C4.

## 1. Outcome

| Question | Answer |
| --- | --- |
| How much did shuttle detection improve? | **It did not.** No change was applied. The best safe candidate saves 5% of the stage at twice the GPU memory, which is not worth taking |
| Did optimisation reduce detection quality? | Nothing was changed, so no. The candidates that would save real time change what the network sees, and their effect on recall cannot be measured: there are no eligible labelled shuttle frames |
| Status: SHUTTLE_PERFORMANCE_PROFILED | **YES** |
| Status: PIPELINE_OPTIMIZATION_COMPLETE | **NO** |

Production defaults, the checkpoint, its hash, the tile layout, the input resolution and the
threshold are all unchanged.

## 2. Candidates that keep the weights and the input identical

`evaluation/performance/shuttle_profile.py`, 110 timed frames each, GPU synchronised around
every call. "Agreement" compares each candidate's detections with the configured path's on
the same frames. Record: `evaluation/results/shuttle_profile.json`. Checkpoint SHA-256 is
recorded there.

| Configuration | Stage fps | Latency per frame (mean / p95) | Peak GPU memory | Shuttle recall | Quality impact |
| --- | --- | --- | --- | --- | --- |
| **Configured** (FP16, 9 tiles, 1 frame per call) | 4.94 | 202.6 / 207.0 ms | 1,076 MB | NOT_EVALUATED | reference |
| Tiles of 2 frames per call | 5.20 | 192.3 / 193.4 ms (**-5.1%**) | 1,998 MB | NOT_EVALUATED | same detections on all 110 frames; largest score difference 0.001, largest box difference 0.25 px |
| Library's traced mode (`compile=True`) | 5.12 | 195.2 / 198.4 ms (-3.7%) | **7,404 MB** | NOT_EVALUATED | same detections; score difference up to 0.002 |
| cuDNN autotuner on | 4.88 | 204.9 / 208.8 ms (+1.1%) | 1,286 MB | NOT_EVALUATED | identical |
| FP32, for reference | 1.58 | 633.7 / 636.0 ms | 1,960 MB | NOT_EVALUATED | same detections; score difference up to 0.003 |

Reading it:

- FP16 is already on and is worth 3.1 times. That gain was taken in an earlier round.
- Batching two frames saves 10 ms a frame (about 3.5% of the whole pipeline frame) and doubles
  the stage's GPU memory. The configuration file records the same conclusion from an earlier
  measurement. Not adopted.
- The traced mode saves 7 ms and uses 7.4 GB, which would not leave room for the other models
  on a 12 GB card under load. Not adopted.
- "Same detections" means the same boxes and near-identical scores on generated frames. It
  shows these candidates do not change the model's output. It is not a recall measurement.

The other items the brief lists were checked and are not where the time is:

| Item | Finding |
| --- | --- |
| Frame resizing, pre-processing overhead | 1.0 ms a frame for the shared resize; 14 ms inside the library's pre- and post-processing for 9 tiles |
| Tensor transfers, CPU/GPU synchronisation | included in that 14 ms; the forward pass is 189 ms |
| Memory allocation | steady after warm-up; no growth over 10 runs |
| Duplicate model calls | none: one call per frame, 9 tiles |
| Post-processing, cross-tile suppression | 0.04 ms |
| Detection threshold | applied after inference; changing it costs and saves nothing on the GPU |

## 3. Candidates that would save real time, and why they were not run

Each of these changes what the network sees, so each can change recall. With no eligible
shuttle ground truth, the quality column would be empty, and a speed number without it would
be exactly the "faster but possibly broken" claim the brief rules out. They were not
benchmarked as optimisations.

| Candidate | Plausible gain | What it risks | What it needs |
| --- | --- | --- | --- |
| Run only the tiles near the last known shuttle position | large: most frames would need 1 to 4 tiles instead of 9 | a shuttle that re-enters elsewhere, or after a miss, is not looked for | labelled shuttle frames, including fast exchanges and re-acquisitions |
| Lower the per-tile input resolution (1024 to 768 or 640) | roughly proportional to pixel count: up to about 2.5 times | the shuttle is a few pixels wide; this is the change most likely to cost recall | the same, plus small-object recall by shuttle size |
| Fewer, larger tiles | up to about 2 times | the checkpoint was trained on this tiling; full-frame inference on it has never been measured | the same |
| Process every second frame and interpolate | 2 times | contact timing depends on the frames around the hit; interpolated positions are not measurements | contact-timing ground truth |
| A smaller model, or distillation | large | a new model: training data rights, validation, approval | eligible training and evaluation data; not in scope |
| TensorRT or another inference engine | often 1.5 to 2 times on this class of model | numerical differences; a build and deployment dependency | the engine is not installed; an output-agreement test like the one above, then recall on real labels |

The first row is the most promising: it keeps the model, the resolution and the tiling, and
only chooses which tiles to run. It also has the clearest failure mode, which is why it needs
labels before anyone trusts it.

## 4. Throughput, before and after this round

| | Before | After |
| --- | --- | --- |
| End-to-end, warm | 3.32 to 3.39 fps | 3.37 to 3.42 fps |
| Shuttle stage | 204 ms | 205 ms |
| Peak GPU memory | 2,116 MB | 2,116 MB |

No change, as expected: nothing was changed.

## 5. Provisional targets

Not owner targets. Each is a reference point derived from the measured bottleneck, recorded as
`TARGET_PENDING_OWNER_APPROVAL`.

| Target | Value | Basis |
| --- | --- | --- |
| Shuttle stage | at most 100 ms a frame | half of today; what tile selection would need to deliver to matter |
| End to end | at least 6 fps (about 5 minutes per minute of video) | follows from the row above with everything else unchanged |
| Shuttle recall after any optimisation | no lower than the configured path on the same labelled set, within the set's confidence interval | "no silent reduction in model quality" |
| GPU memory with all models loaded | at most 6 GB | leaves half of a 12 GB card free |
| Memory growth over repeated analyses | none | measured: none |
| CPU use per analysis | to be set | 15 busy cores per analysis is a finding to investigate first |

Whether 9 minutes per minute of video is acceptable is a product decision. If analyses run
overnight or in a queue, it may be.

## 6. Reproducing

```
python evaluation/performance/shuttle_profile.py --frames 120
python -X utf8 tests/test_full_validation_pipeline.py --benchmark --wh 1280x720 \
    --seconds 4 --repeats 10 --out evaluation/results/memory_stability_raw.json
```

Run them on an idle machine. Both use generated video only.
