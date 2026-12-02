# Round 006: optimization results

For the project owner and the engineers who maintain the pipeline. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, F3.

**No optimization was applied this round.** Nothing was found that is both safe and
behaviour-preserving without an owner decision.

| Candidate | Expected effect | Why not applied |
| --- | --- | --- |
| Lower the shuttle detector's input resolution or tile count | the largest saving: shuttle detection is 71% of the time | changes detection output, so accuracy could drop. **The brief forbids it without approval**, and thresholds and configuration may not change |
| Run the shuttle detector every N-th frame and interpolate | large saving | changes outputs (missed fast shuttles); needs a measured accuracy trade-off on eligible real footage, which does not exist |
| Batch several videos on one GPU | none measured: concurrency gave no throughput | — |
| TensorRT / ONNX export of the detectors | possibly 2 to 3× faster | converts model weights: a weights change, not permitted |
| CUDA graphs / torch.compile for RF-DETR | uncertain | output-consistency proof needs a reference set; also edits pipeline code that the stroke fingerprint covers (`src/unified_pipeline.py`), which would disable the experimental models, as P04 showed |
| A job queue with one analysis per GPU | no speed-up; protects memory and fairness | new code (R23 / R25); a resource-policy decision |

## What a safe optimization round would need

1. A frozen reference set (synthetic and, once cleared, real footage) with recorded outputs.
2. Owner approval of an accuracy tolerance per detector.
3. A plan for the stroke-pipeline fingerprint: any edit to fingerprinted code invalidates the
   experimental models' records.
