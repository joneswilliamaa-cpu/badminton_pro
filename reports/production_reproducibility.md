# Reproducibility

Written for whoever has to explain why two runs of the same video agree — or do not.

---

## 1. What was tested

The event layer (`contact_stroke_service.analyse`) was run **twice** on the same stored
analysis, `upload_5f3b8c2ce1` (810 frames, 9 contacts, 4 rallies), in the same process,
through the same loaded checkpoints the dashboard uses.

Seven fields were compared element by element, not just in aggregate:

| Field | Identical across runs |
| --- | --- |
| Contact count | **Yes** |
| Contact timestamps (all 9 clocks) | **Yes** |
| Stroke labels (all 9) | **Yes** |
| Stroke confidences (all 9) | **Yes** |
| Contact confidences (all 9) | **Yes** |
| Rally boundaries (ref, start, end) | **Yes** |
| Player/half references | **Yes** |

**Verdict: the event layer is deterministic.** Counts, timestamps, labels and confidences
are bit-identical between runs.

Why that is expected rather than lucky: both models run under `torch.no_grad()` in `eval()`
mode with no dropout active, no sampling, and no data-dependent ordering; the rally
segmenter is deterministic rule code; and the checkpoints' normalisation statistics are
fixed buffers loaded from the file.

## 2. What was NOT tested, and why it matters

**Perception was not re-run.** The 12 stored analyses were produced by the real pipeline,
but re-running perception costs roughly 2 minutes of wall clock per 10 seconds of footage
(§ benchmark), so a two-run comparison of the full stack on one clip is ~11 minutes of GPU
time per repeat and was out of scope for this pass.

This matters because **determinism of the event layer does not imply determinism of the
system.** The untested stages are exactly the ones most likely to vary:

- **GPU non-determinism** in the four detectors (cuDNN algorithm selection is not pinned
  anywhere in the config; `torch.use_deterministic_algorithms` is not set).
- **Tracker state**, which depends on detection order and confidence ties.
- **Pose batching** (`batch_size: 4`) — batch composition can change per-item results in
  some implementations.

So the honest claim is narrower than "the system is reproducible":

> Given identical stored perception, the event layer, rally segmentation and every
> dashboard surface produce identical results. Whether perception itself is reproducible on
> this hardware is **NOT ESTABLISHED**.

## 3. A second, weaker form of evidence

Two pairs of stored analyses are duplicates of the same source video processed twice:

| Pair | Contacts | Strokes | Rallies | Agreement |
| --- | --- | --- | --- | --- |
| `upload_84103b506e` / `upload_0e46ae10d1` | 7 / 7 | identical labels and confidences | 1 / 1 | **identical** |
| `upload_acde4ff912` / `upload_af9cbeec82` | 8 / 8 | identical labels and confidences | 2 / 2 | **identical** |

Both pairs agree exactly, including confidences to six decimal places. That is
*consistent* with reproducible perception, but it is not proof: these were observed as
already-stored artefacts and this audit cannot confirm they came from two independent
perception runs rather than one run recorded twice.

## 4. Recommendation

To close this properly, one clip needs to be run end to end twice and the per-frame
detections compared. Until that is done, do not state reproducibility as a system property
— state it as a property of the event layer, which is what was measured.
