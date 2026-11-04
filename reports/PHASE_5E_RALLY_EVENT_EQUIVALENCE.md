# PHASE 5E - Rally-level vs event-level processing equivalence

Generated 2026-09-29T13:56:28.519345+00:00 by `scripts/phase5e_unified_rebuild.py equivalence`.

> **FAIL.**

## What is compared

The Low Serve reference ran perception once per event over [contact-55, contact+55]. The rebuild runs each rally once, as a merged span that keeps at least that context around every contact. Two tests:

- **FIRST_EVENT** - the Phase 5B BFMD events that are inside the 5E universe, against their Phase 5B per-event caches. Their merged span starts on the same frame as the reference span, so this tests a longer span END only.
- **MID_RALLY** - fixed before any mid-rally result: in every equivalence span holding >= 2 events, the event whose contact is nearest the span's middle, never the span's first event (the first event's reference span starts where the merged span does, so it cannot test a longer warm-up). Each is compared against a fresh per-event run by Phase 5B's own `perceive()`. The merged span starts EARLIER than the reference span here, so this tests the longer tracker/court warm-up that most rebuilt events have.

Per frame: player_detections, player_selection, pose, shuttle, court (the evidence the feature builder reads) and, reported separately, tracker_bookkeeping, shot_boundary (not read by the builder). Then `qc_one` on each cache: contact estimate, window, QC outcome, the [31,104] tensor byte-for-byte, and the evidence mask (presence columns + zero pattern).

Tolerance: **0** (byte-for-byte). The project defines no numerical tolerance for perception outputs.

Verdict rule: fixed before any mid-rally result: PASS iff every compared event has the same QC outcome (status, reason, contact estimate, window, court frame, cut), a byte-identical tensor wherever one was built, and byte-identical player detections, player selection, pose, shuttle and court on all 31 window frames. Tolerance 0.

## Summary

| Test | Events | Compared | Not in 5E universe | Equivalent | Same QC | Measured identical (window) | Tensors built | Tensors identical |
|---|---|---|---|---|---|---|---|---|
| FIRST_EVENT | 30 | 19 | 11 | 19 | 19 | 19 | 6 | 6 |
| MID_RALLY | 17 | 17 | 0 | 1 | 17 | 1 | 6 | 1 |

## Per event

| Event | Test | Result | Warm-up frames (ref / merged) | Components differing (window/overlap frames) | QC (reference) | Same QC | Tensors | Identical tensor |
|---|---|---|---|---|---|---|---|---|
| evt_275bc680f2825a404c17cdb1 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_303689b3bdc72a8290b0be59 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/1, pose 0/6 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_69fdb36dafc5722e1c9f87dd | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_c0f83df6cbabe3e42efb35bc | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/4, pose 0/6 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_c6723c136933085c1e276a0c | FIRST_EVENT | EQUIVALENT | 55 / 55 | none | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_0bb70c807a5ebaccc4e73ae2 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/6, pose 0/7 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_59420d2f15c08d32bd25ae36 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/6, pose 0/7 | BFMD_SERVE_REVIEW_REQUIRED | True | both | True |
| evt_0edd47ee428f2f4462c0b42f | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/7, pose 0/7 | BFMD_SERVE_REVIEW_REQUIRED | True | both | True |
| evt_fdbf457a640f4e9ad4479f42 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/6, pose 0/6 | BFMD_SERVE_REVIEW_REQUIRED | True | both | True |
| evt_626fde33fd45068dbfa8eec9 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/4, pose 0/7 | BFMD_SERVE_REVIEW_REQUIRED | True | both | True |
| evt_354d2141d70f9df2e40d7df3 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_c50db01268dbd1100c92a5a8 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_38f123da2b81fdf5b815f44e | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/3 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_bae577822fb15fdd0e38c9ae | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/6, player_selection 0/5, pose 0/3 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_385e7d1392535ea5ccf6d516 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_ebfc9e67f9f2d51fc29b3d6a | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_dc64d66700b7345a31bee27a | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/7, pose 0/7 | CONTROL_PASS | True | both | True |
| evt_160e2e8156f6e3efa805c697 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/6, pose 0/7 | CONTROL_PASS | True | both | True |
| evt_aacd260d6a23db99c500f9f1 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/5, pose 0/7 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_0502e8785846e72b3dbd95ef | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/5, pose 0/6 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_7f6bba0d162b4bea2550262c | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, pose 0/7 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_a71862fdf04eccb209c3fd5a | FIRST_EVENT | EQUIVALENT | 55 / 55 | none | REJECTED CAMERA_CUT | True | neither | - |
| evt_b2d100bb18d1da5e61e2909e | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_f0a67d1746d5f3a352f3527d | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_22a0966f60f9eff6f92c9300 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_a27f1283e4b471cb1d23a94c | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_39369a7bebfdd21fe681e203 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/7, pose 0/7 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_bc112b9757aca6a0be6bfefe | FIRST_EVENT | NOT_IN_5E_UNIVERSE | - | - | - | - | - | - |
| evt_66931aef7393727b9abc3900 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, player_selection 0/7, pose 0/7 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| evt_87d7f8b4d55ca049666e6234 | FIRST_EVENT | EQUIVALENT | 55 / 55 | player_detections 0/7, pose 0/7 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_d69633b640_11116 | MID_RALLY | DIFFERENT | 55 / 80 | player_detections 26/87, player_selection 4/52, pose 30/84, tracker_bookkeeping 31/111 | PASS | True | both | False |
| bfmd_d69633b640_24144 | MID_RALLY | DIFFERENT | 55 / 130 | player_detections 31/101, player_selection 30/85, pose 31/106, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_d69633b640_40970 | MID_RALLY | DIFFERENT | 55 / 181 | player_detections 31/108, player_selection 31/92, pose 31/106, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_c011980d3f_10390 | MID_RALLY | DIFFERENT | 55 / 121 | player_detections 31/111, player_selection 31/97, pose 31/107, tracker_bookkeeping 31/111 | PASS | True | both | False |
| bfmd_c011980d3f_11132 | MID_RALLY | DIFFERENT | 55 / 256 | player_detections 31/103, player_selection 31/96, pose 31/105, tracker_bookkeeping 31/111 | PASS | True | both | False |
| bfmd_c011980d3f_15301 | MID_RALLY | DIFFERENT | 55 / 440 | player_detections 31/111, player_selection 31/104, pose 31/111, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_41d655eaea_16712 | MID_RALLY | DIFFERENT | 55 / 204 | player_detections 31/106, player_selection 31/95, pose 31/109, tracker_bookkeeping 31/111 | PASS | True | both | False |
| bfmd_54dd6d604f_27166 | MID_RALLY | EQUIVALENT | 55 / 84 | player_detections 0/43, player_selection 0/6, pose 0/27, court 0/3, tracker_bookkeeping 0/36 | PASS | True | both | True |
| bfmd_54dd6d604f_9468 | MID_RALLY | DIFFERENT | 55 / 254 | player_detections 31/111, player_selection 31/101, pose 31/105, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_c9855cc67e_11974 | MID_RALLY | DIFFERENT | 55 / 74 | player_detections 30/93, player_selection 29/83, pose 31/103, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_c9855cc67e_25242 | MID_RALLY | DIFFERENT | 55 / 319 | player_detections 31/111, player_selection 29/106, pose 31/110, tracker_bookkeeping 31/111 | PASS | True | both | False |
| bfmd_032a26ec7e_14402 | MID_RALLY | DIFFERENT | 55 / 76 | player_detections 29/105, player_selection 29/97, pose 30/91, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_6ed92ee1e6_18365 | MID_RALLY | DIFFERENT | 55 / 359 | player_detections 31/111, player_selection 31/111, pose 31/111, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_cbebe0fbfd_11305 | MID_RALLY | DIFFERENT | 55 / 157 | player_detections 31/111, player_selection 31/103, pose 31/110, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_cbebe0fbfd_14716 | MID_RALLY | DIFFERENT | 55 / 90 | player_detections 14/71, player_selection 12/58, pose 31/111, court 0/2, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_aca8b01f37_33267 | MID_RALLY | DIFFERENT | 55 / 160 | player_detections 31/110, player_selection 31/106, pose 31/111, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |
| bfmd_aca8b01f37_37409 | MID_RALLY | DIFFERENT | 55 / 636 | player_detections 31/110, player_selection 30/107, pose 31/111, tracker_bookkeeping 31/111 | REJECTED CONTACT_UNCERTAIN | True | neither | - |

Frames compared per event: the 31-frame window and the whole overlap of the two spans. Rows NOT_IN_5E_UNIVERSE are Phase 5B BFMD annotations that were never among the 10,167 cached BFMD windows, so they have no 5E event.

## Size of the differences (description only - the verdict is byte-for-byte)

| Event | Test | Warm-up (merged) | Frames with a different player count | Box max |d| px (median / max) | Keypoint max |d| px (median / max) | Tensor max |d| | Features differing |
|---|---|---|---|---|---|---|---|
| evt_303689b3bdc72a8290b0be59 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_c0f83df6cbabe3e42efb35bc | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_c6723c136933085c1e276a0c | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_0bb70c807a5ebaccc4e73ae2 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_59420d2f15c08d32bd25ae36 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 0 |
| evt_0edd47ee428f2f4462c0b42f | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 0 |
| evt_fdbf457a640f4e9ad4479f42 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 0 |
| evt_626fde33fd45068dbfa8eec9 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 0 |
| evt_38f123da2b81fdf5b815f44e | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_bae577822fb15fdd0e38c9ae | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_dc64d66700b7345a31bee27a | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 0 |
| evt_160e2e8156f6e3efa805c697 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 0 |
| evt_aacd260d6a23db99c500f9f1 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_0502e8785846e72b3dbd95ef | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_7f6bba0d162b4bea2550262c | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_a71862fdf04eccb209c3fd5a | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_39369a7bebfdd21fe681e203 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_66931aef7393727b9abc3900 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| evt_87d7f8b4d55ca049666e6234 | FIRST_EVENT | 55 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | - | - |
| bfmd_d69633b640_11116 | MID_RALLY | 80 | 0 | 0.0 / 0.03 | 0.014 / 0.095 | 0.16777515411376953 | 85 |
| bfmd_d69633b640_24144 | MID_RALLY | 130 | 0 | 0.02 / 0.11 | 0.022 / 10.382 | - | - |
| bfmd_d69633b640_40970 | MID_RALLY | 181 | 0 | 0.03 / 0.27 | 0.061 / 22.643 | - | - |
| bfmd_c011980d3f_10390 | MID_RALLY | 121 | 0 | 0.05 / 0.32 | 0.036 / 0.539 | 0.6083450317382812 | 86 |
| bfmd_c011980d3f_11132 | MID_RALLY | 256 | 0 | 0.09 / 0.43 | 0.028 / 0.283 | 0.08137798309326172 | 86 |
| bfmd_c011980d3f_15301 | MID_RALLY | 440 | 0 | 0.07 / 0.2 | 0.061 / 0.515 | - | - |
| bfmd_41d655eaea_16712 | MID_RALLY | 204 | 0 | 0.08 / 0.53 | 0.073 / 0.714 | 2.499664783477783 | 86 |
| bfmd_54dd6d604f_27166 | MID_RALLY | 84 | 0 | 0.0 / 0.0 | 0.0 / 0.0 | 0.0 | 0 |
| bfmd_54dd6d604f_9468 | MID_RALLY | 254 | 0 | 0.04 / 0.48 | 0.036 / 0.222 | - | - |
| bfmd_c9855cc67e_11974 | MID_RALLY | 74 | 0 | 0.01 / 0.1 | 0.014 / 1.551 | - | - |
| bfmd_c9855cc67e_25242 | MID_RALLY | 319 | 0 | 0.02 / 0.08 | 0.041 / 35.06 | 71.90729522705078 | 86 |
| bfmd_032a26ec7e_14402 | MID_RALLY | 76 | 0 | 0.01 / 0.03 | 0.02 / 23.059 | - | - |
| bfmd_6ed92ee1e6_18365 | MID_RALLY | 359 | 0 | 0.08 / 0.54 | 0.032 / 0.272 | - | - |
| bfmd_cbebe0fbfd_11305 | MID_RALLY | 157 | 0 | 0.08 / 0.58 | 0.067 / 0.68 | - | - |
| bfmd_cbebe0fbfd_14716 | MID_RALLY | 90 | 0 | 0.0 / 0.01 | 0.014 / 0.27 | - | - |
| bfmd_aca8b01f37_33267 | MID_RALLY | 160 | 0 | 0.09 / 1.74 | 0.041 / 0.301 | - | - |
| bfmd_aca8b01f37_37409 | MID_RALLY | 636 | 0 | 0.1 / 1.03 | 0.071 / 0.815 | - | - |

FIRST_EVENT differences outside the window all lie in the last 7 frames of the reference span (an end-of-run effect); the window ends 40 frames before the span end, so no window is touched.

## Which events have the reference context

An event whose merged span OPENS at contact-55 has exactly the per-event reference context (the FIRST_EVENT case). Every other event has a longer warm-up (the MID_RALLY case).

| Class | Events | With the reference context | Share | Median warm-up (frames) |
|---|---|---|---|---|
| Clear | 584 | 17 | 2.9% | 317.0 |
| Drive | 786 | 36 | 4.6% | 197.0 |
| Drop | 866 | 26 | 3.0% | 241.5 |
| Flick Serve | 58 | 58 | 100.0% | 55.0 |
| generic_serve_control | 549 | 546 | 99.5% | 55 |
| Lift | 1965 | 79 | 4.0% | 210 |
| Net Shot | 2688 | 227 | 8.4% | 180.0 |
| Smash | 1267 | 35 | 2.8% | 226 |

## Interpretation

- Processing is deterministic across runs: 19/19 FIRST_EVENT comparisons (Phase 5B caches from an earlier run vs today's merged spans) are byte-identical inside the window.
- A longer warm-up is NOT equivalent: 16/17 MID_RALLY events differ. The same people are detected, but tracker-smoothed boxes move by fractions of a pixel, which shifts pose crops; keypoints occasionally jump and kinematic features follow. QC outcomes agreed (17/17), tensors did not (1/6 identical).

- The difference is aligned with class: serves open their rally, so 99.5-100.0% of serve events have the reference context, against 2.8-8.4% of the non-serve classes. In the merged-span corpus, serve and non-serve windows would therefore come from different effective generation states - the axis Phase 5D's confound ran along.

- **Consequence: final readiness stops here.** The remedy that would pass this test by construction is per-event perception ([contact-55, contact+55], the reference path proven deterministic above) for every event that does not open its span. The class-matched leakage gate is unaffected: both of its sides (BFMD generic serves, ShuttleSet Low Serves) have the reference context.
