# Contact timestamp integration: the trial path and its tests

**For:** engineers working on perception and contact inference.

**What exists:** an isolated trial path that runs the **unchanged** perception pipeline on exact frames stamped with their presentation time. Production timestamps are not touched: the dashboard and the pipeline still use `index / fps`, and changing that needs authorization.

**Code:**

- `src/contact_events/trial_reader.py`: `interval_to_indices`, `PtsFrameReader`, `use_pts_reader`;
- `src/contact_events/trial_inference.py`: `plan_frames`, `run_trial`.

**Tests:** `tests/test_contact_inference_hardening.py` 1–10, on synthetic videos (libx264 with B-frames) in which every frame encodes its own index, so a test can read from the pixels which frame it got.

## 1. How the integration is isolated

- **The production pipeline reads frames through one name,** `src.unified_pipeline.VideoReader`.
- **`use_pts_reader(path, first, last)` swaps that name** for a `PtsFrameReader` factory, for the duration of one `with` block in one process, and restores it on exit, **even on error** (test 5).
- **The factory refuses any other video path,** so the swap cannot leak to another file.
- **No production file is edited.** Production entry points never import the trial modules: an import walk from the dashboard, `analyse_video.py`, `run_coach_dashboard.py` and `run_unified_pipeline.py` reaches neither `src.contact_events` nor `trial_apps` (test 19).

## 2. The rules, and the test that holds each one

| requirement | rule | test |
|---|---|---|
| authoritative timestamps | each frame's time is its presentation timestamp, looked up in the PyAV frame table; never `index / fps` | 3, 8 |
| exact interval | `interval_to_indices(start, end)` returns exactly the frames whose time lies in [start, end]; the realised times are reported beside the requested ones | 1, 8 |
| refuse gaps | a boundary inside a timestamp gap raises; `gap_policy="inside"` snaps inward and records a note | 2 |
| out-of-range requests | an interval outside the video, reversed, or with an unknown policy raises | 2, 10 |
| verified seeks | the reader seeks to a keyframe and decodes until the target pts. **Every decoded pts must be in the table, and the first decoded frame must be the requested one**, else it backs off and retries. Indices come from the table, never counted | 3 |
| verified frames | a frame the decoder failed to produce between two it did produce is recorded as missing; strict mode (the default) raises | 4 |
| constant rate | exact frames 37..95, image index = assigned index | 3 |
| variable rate | the same, across two 200 ms gaps; `index / fps` would be 0.3+ s off there | 3, 8 |
| event types kept apart | contact, flight onset and rally end remain distinct `TimedEvent` kinds; matching across kinds or timebases is refused | `tests/test_contact_evidence_diagnostics.py` 9 |
| end to end | the pipeline, through the swapped name, receives frames whose **pixels** match their index on every record (`decoded_index == frame_index`), and each candidate carries `timestamp_s_pts` beside the production-convention value | 8 |

## 3. On real footage

**Smoke run** on a BFMD doubles development rally, with the real pipeline and the served detector:

- the realised interval equals the requested one (747.333–749.333 s);
- 106 frames were decoded and verified;
- 0 timestamps were missing from the table, and 0 frames were skipped;
- the production reader was restored afterwards.

**Cross-decoder check** (production OpenCV reader vs the trial PyAV reader, identical frames on constant-rate BFMD video): recorded in `outputs/contact_stroke/trial/warmup_sweep.json` (`decoder_equivalence`) and reported in `CONTACT_TRACKER_WARMUP_EVALUATION.md`.

**Probing the variable-rate FineBadminton video `0025.mp4`** (verified this round):

- frame 441's true time is 17.779 s, against 17.838 s by `index / 24.722`;
- a time inside the gap before it is refused;
- OpenCV's seek to frame 440 still lands on 442.

## 4. What is not done

**Production timestamps are unchanged.** The dashboard computes `frame / fps`, and so does the pipeline's `VideoReader`. Wiring the frame table into them changes production output and is left for an authorized change.

**The trial reader decodes with PyAV.** Production decodes with OpenCV's FFmpeg build. Both use FFmpeg; the pixel-level effect on detections is measured, not assumed (§3).

## 5. Commands

```
python tests/test_contact_inference_hardening.py      # 19 tests (1-10: timestamps and warm-up)
python tests/test_contact_evidence_diagnostics.py     # 20 tests (the timebase itself)
python scripts/video_timestamp_validation.py          # real-video probes and seek checks
```
