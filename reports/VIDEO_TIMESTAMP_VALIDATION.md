# Video timestamp validation

**For:** engineers working on perception, contacts and annotation tools, and the project owner.

**Result:**

- **The convention:** one explicit timestamp convention now exists (`video_timebase/1`, `src/contact_events/timebase.py`). It is tested on synthetic video and measured on every real video behind the contact data.
- **Where it matters:** five FineBadminton High Serve videos are not constant-rate. On them, OpenCV's seeks and production's `frame / fps` timestamps are wrong, by up to 4 frames and 0.70 s respectively.
- **What changed:** nothing in production.

## 1. The convention (`video_timebase/1`)

| term | definition |
|---|---|
| frame index | 0-based position in **presentation order**: the order a full sequential decode yields. OpenCV `cap.read()` from frame 0 and PyAV decode agree on it; measured below |
| frame time | the frame's **presentation timestamp** (`pts × stream.time_base`), in seconds from the first presented frame |
| index → time | look up the frame table (`FrameTable.index_to_time`). `index / fps` is right **only** for a video classed CFR |
| time → index | nearest table entry; **refused** if no frame lies within half an interval (a timestamp gap) |
| the image of frame N | `exact_frame`: keyframe seek, then decode until pts equals the table's pts, backing off if the seek landed late. OpenCV `CAP_PROP_POS_FRAMES` is trusted only where `verify_opencv_seek` passed |
| across decoders | never assumed equal; matched by image similarity (`cross_decoder_offset`) |
| event kinds | RACKET_SHUTTLE_CONTACT, SHUTTLE_FLIGHT_ONSET, RALLY_START, RALLY_END, SHUTTLE_BOUNCE, NET_HIT. `require_same_kind` refuses to match across kinds or timebases. A flight onset cannot carry the source HUMAN |

**Timing classes** (`timing_stats`), measured against the **average-rate grid**, which is exactly the grid `index / fps` assumes:

| class | meaning |
|---|---|
| CFR | every interval equals the modal interval within one time-base tick |
| CFR_WITH_TIMESTAMP_JITTER | irregular intervals, but no frame strays half a frame from the grid |
| VFR_OR_GAPS | real gaps, drops or rate changes |

## 2. Reproducible tests (synthetic video, `tests/test_contact_evidence_diagnostics.py` 1–9)

**The test videos:** libx264 with B-frames, so decode order differs from presentation order. Every frame encodes its own index in 10 bars. One file is constant-rate (25 fps); the other is variable-rate (25 fps with three 200 ms gaps).

**The tests:**

- `probe` classifies both, including a jitter-only and a single-gap timestamp list.
- The frame table reproduces the written timestamps to under 1 µs.
- `exact_frame` returns the frame carrying the requested index, for 17 indices on each file, including the frames after each gap.
- OpenCV sequential decode yields indices 0..119 in order on both files.
- `verify_opencv_seek` agrees with the pixels.
- `index / fps` is exact on the constant-rate file and 0.48 s off by the end of the variable-rate one.
- `time_to_index` round-trips and refuses a time inside a gap.
- PyAV's exact frame and OpenCV's sequential frame correspond at offset 0.
- Events of different kinds or timebases are refused.

**Observed on the synthetic variable-rate file:**

- OpenCV reports **22.73 fps** (the average, not the 25 fps the frames carry).
- Its `POS_FRAMES` seeks to frames 31, 47, 91 and 110 land on 32, 46, 90 and 111.
- On the constant-rate file, every seek is exact.

This reproduces the field problem under control.

## 3. The real videos (`python scripts/video_timestamp_validation.py` → `outputs/contact_stroke/timestamp_validation.json`)

| source | videos | CFR | CFR + jitter | VFR or gaps | OpenCV seeks checked | inexact |
|---|---|---|---|---|---|---|
| BFMD singles (detector training) | 12 | 12 | 0 | 0 | 36 | **0** |
| BFMD doubles | 7 | 6 | 1 (max 0.9 ms off grid) | 0 | 21 | **0** |
| FineBadminton / Fine-Badminton (High Serve) | 34 | 29 | 0 | **5** | 102 | **14** |
| stored dashboard uploads | 7 | 4 | 1 | 2 | 13 | 0 |

### The five VFR High Serve videos

All five are 25 fps streams with 172–422 timestamp gaps of about 0.2 s. OpenCV reports the average rate, 24.72–24.74 fps.

| video | gaps | how far `index / opencv_fps` strays | seeks after the first 3 gaps (index → frame it lands on) |
|---|---|---|---|
| 0012 | 255 | up to 0.367 s (9.1 frames) | 385→387, 724→726, 1111→1114 |
| 0017 | 422 | up to **0.703 s (17.4 frames)** | 256→256, 669→671, 1035→1037 |
| 0022 | 221 | up to 0.309 s (7.7 frames) | 347→348, 698→700, 956→957 |
| 0025 | 172 | up to 0.351 s (8.7 frames) | 440→442, 728→731, 1020→1024 |
| 0028 | 224 | up to 0.385 s (9.5 frames) | 281→283, 671→673, 1041→1044 |

**PyAV's exact frame matches OpenCV's sequential frame at offset 0** on every checked index. Sequential decoding agrees across decoders; only the **seek** is wrong.

### The stored uploads

- **Two uploads** (`3df0dca4…`, `c3b748e3…`) have one irregular interval each, so `frame / fps` there is up to about 1 frame (0.03 s) off.
- **One upload** has jitter only.
- **Uploads are analysed by reading from frame 0** (`start_sec = 0`), so their frame indices are sequential and correct; only their seconds carry the error.

## 4. What this means for the existing labels and outputs (nothing re-scored)

1. **High Serve marks on the 5 VFR videos (50 events) were placed with the annotation app's OpenCV seek**, so their frame numbers are OpenCV-seek numbers, not presentation order.
   - The earlier per-event clock check compared the app's seek with the pipeline's seek-then-read. It found 22 events where the two disagree, spread across **all five** videos (0025: 13, 0012: 5, 0022: 2, 0017: 1, 0028: 1). Earlier reports said "two videos"; they have been corrected.
   - On the other 28, both make the **same** seek error. Mark and perception agree with each other, but neither is the presentation-order frame, and their seconds are off.
   - This is consistent with, and sharper than, the consumed evaluation's exclusion of the 22.
2. **Production's dashboard timestamps (`frame / fps`) assume a constant rate.**
   - **Bounded** on the stored uploads: at most about 1 frame.
   - **Large** on a VFR upload with gaps: up to 0.7 s in this sample.
   - Frame indices stay right whenever the pipeline reads from frame 0. A span read (`start_sec > 0`) seeks with OpenCV and inherits the seek error.
3. **BFMD footage**, singles and doubles, is constant-rate (one doubles match with sub-millisecond jitter), and its seeks are exact. The BFMD contact clock is sound.
4. **Contact, flight onset and rally end stay distinct.** The schema refuses a human-sourced flight onset and refuses matching across kinds. Flight onset remains an estimate, never contact truth.

## 5. Recommendations (not implemented; each changes behaviour and needs authorization)

- **Any annotation tool:** decode by pts (`exact_frame`) and store the pts with every label, as protocol v2 requires.
- **The perception pipeline:**
  - record each record's presentation timestamp;
  - for spans, seek by pts, or decode sequentially from a keyframe, instead of `CAP_PROP_POS_FRAMES`.
- **The dashboard:** convert frames to times through the frame table. This is a production change and is not made here.
- **Before evaluating on any clip:** probe it. VFR_OR_GAPS clips need pts-indexed decoding on both the tool and the perception side; the next evaluation plan requires this.
