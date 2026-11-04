# Shuttle trajectory reconstruction: implementation

**For:** engineers and the project owner.

**Date:** 2026-10-10.

**Status:** built behind the flag `shuttle_trajectory`, which is **off by default**. It is reachable through the ready-to-wire entry point `src/contact_events/flagged_analysis.py`. That entry point is **not wired into the dashboard** (`COURT_AWARE_CONTACT_IMPLEMENTATION.md` §1.1).

- **Additive:** the trajectory never changes a production output and is never fed to the served contact model.
- **Not trained:** no shuttle detector was trained or changed.

**Module:** `src/contact_events/shuttle_trajectory.py` (`shuttle_trajectory/1`).

## 1. Implemented behaviour

**Input.** The `shuttle` field of the stored per-frame records. This is the detection production published: RF-DETR, the best single box, after the validity gate. It is the evidence the served contact model consumes. No TrackNet track or annotation layer is read anywhere. Provenance on every result is `LIVE_RF_DETR_SHUTTLE_FROM_STORED_RECORDS`.

**Output.** One point per frame, with:

- frame;
- record timestamp;
- camera shot, segment and fragment;
- status;
- position, box and confidence (for detections only);
- velocity and turning angle (from observed neighbours only);
- flags.

| status | meaning | evidence? |
|---|---|---|
| `OBSERVED` | a detection | **yes**, the only one |
| `INTERPOLATED` | a straight-line position in a gap of ≤ 2 missing frames between two observations of the same fragment | **no**: `evidence: False`, flag `NOT_EVIDENCE`. Never returned by `observed_near`, never marked observed in a feature window, never used by attribution |
| `MISSING` | nothing detected, nothing interpolated | no; the position is `None` |
| `REJECTED_INVALID_BOX` | malformed, non-finite or non-positive box | no |
| `REJECTED_IMPLAUSIBLE_JUMP` | a detection under 0.60 confidence, too far from the fragment it would extend | no, unless the next detection confirms it, in which case it becomes `OBSERVED` and starts a new fragment (`JUMP_CONFIRMED_BY_NEXT`) |
| `OUT_OF_RANGE` | the query frame is not in the records | returned as a typed answer, never raised and never guessed |

**Segments: where no trajectory may link.** A new segment, and a full state reset, starts at any of:

- a camera cut (`shot_id` change, or `is_boundary`);
- a missing frame index (`FRAME_GAP`);
- a timestamp gap: dt > 1.5 × the median dt (`TIMESTAMP_GAP`);
- a duplicate or non-increasing timestamp.

No interpolation, fragment or velocity crosses a segment boundary. Duplicate frame indices are dropped and counted.

**Fragments.** Inside a segment, a detection extends the current fragment when two things hold:

- its displacement per frame is ≤ 498.63 px;
- the gap is ≤ 30 frames.

Otherwise a new fragment starts, and the break is recorded:

- `JUMP_HIGH_CONFIDENCE`;
- `RESET_LONG_GAP`;
- `JUMP_CONFIRMED_BY_NEXT`.

**Nothing is smoothed.** Positions are the box centres, exactly. A hit's abrupt reversal stays in one fragment, and its turning angle is reported (`direction_change_deg`).

**Thresholds are reused, not invented.** Each is the documented value of the pipeline's own `shuttle_temporal_filter` in `config/unified_pipeline.yaml`:

| parameter | value | source |
|---|---|---|
| `max_interp_missing_frames` | 2 | `max_gap_frames`: p75 of the measured detection gap |
| `max_px_per_frame` | 498.63 | p99 of true-positive displacement on validation |
| `reset_gap_frames` | 30 | the same |
| `reject_below_confidence` | 0.60 | the same |
| `timestamp_gap_factor` | 1.5 | declared here: one dropped frame doubles dt |

Test 20 pins the four reused values equal to the YAML. The filter itself stays disabled in the pipeline and untouched.

**Diagnostics.** These are `diagnostics()`, and in production `summary()`:

- **detection coverage around each candidate contact:** observed and interpolated counts in ±8 frames of the same segment, the nearest observed offset, fragments in the window, and the largest turning angle;
- **fragmentation:** count and observed lengths;
- **missing intervals:** count, median and maximum length, and the longest five;
- **speed consistency:** median, p90 and maximum px/frame;
- **breaks by reason;**
- **segment starts by reason:** cuts, frame gaps, timestamp gaps;
- **status counts:** observed versus interpolated versus missing.

**Through the entry point.** With `shuttle_trajectory: true` the result gains `shuttle_trajectory`: the summary, no per-point arrays. With `contact_diagnostics: true`, `contact_diagnostics.trajectory_points` adds every point compactly. The trajectory is also the shuttle evidence for player attribution and for the temporal-contact feature windows.

## 2. Verified integration correctness

| test | what it proves |
|---|---|
| 05 | short gaps are interpolated; a 6-frame gap stays `MISSING`; a 40-frame gap starts a new fragment (`RESET_LONG_GAP`); coverage around a contact counts observed and interpolated separately |
| 06 | interpolated points carry `evidence: False` and are excluded from `observed_near`; the feature window marks them not observed; the window validates |
| 07 | a V-shaped reversal stays one fragment with a turning angle above 170°; every position equals the box centre; a low-confidence teleport is rejected, and a high-confidence one starts a fragment |
| 08 | timestamp gap, duplicate timestamp, duplicate frame index, missing frame index and out-of-range queries are all typed |
| 09 | a cut splits the segment; a 1-frame gap at the cut is not interpolated; nothing links across it |
| 17 | with the flag on (through `flagged_analysis`), the production keys are byte-identical to the baseline |

## 3. Diagnostic observations (development data, read before)

Over the 21 DEVELOPMENT doubles rallies:

- **Segments:** 43, 22 of them starting at a camera cut.
- **Breaks:** 12 (6 high-confidence jumps, 6 long-gap resets).
- **Fragments:** 39.
- **Observed share:** on average about 0.42 of frames carry an RF-DETR detection.

That share matches the live-detection gap measured earlier (`CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md`: RF-DETR has a shuttle on 0.69 of held-out singles frames, TrackNet 0.83). Broadcast doubles windows here include replays and close-ups.

## 4. Fresh predictive evaluation results

**None.** No shuttle ground truth was used, and the trajectory's accuracy is not measured.

## 5. Untested hypotheses

- **That trajectory features would help a contact model.** Nothing has been trained, and the gate is blocked.
- **That 498.63 px/frame suits other resolutions.** It was measured at the BFMD broadcast resolution, and it is a pixel rule.
