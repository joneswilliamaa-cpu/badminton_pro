# PHASE 5E - QC

Generated 2026-09-30T17:43:56.662927+00:00. One QC standard for every class: `phase5b_serve_seed.qc_one` + the 5C refinements, thresholds {'SHUTTLESET_LOW': 30, 'BFMD_GENERIC': 10, 'VB_SHORT': 10, 'FLICK_CONTROL': 20, 'XHIGH_MATCH_FRAMES': 30, 'PRE': 15, 'POST': 15, 'WINDOW': 31, 'SPAN_MARGIN': 40, 'ANNOT_SEARCH': 15, 'CONTACT_TOL': 3, 'EST_MIN_AGREE': 0.75, 'EST_MIN_COVER': 0.6, 'ONSET_NEXT': 4, 'ONSET_MIN_SEEN': 3, 'ONSET_REACH_H': 0.6, 'ONSET_MOVE_H': 0.15, 'ONSET_MOVE_MIN_PX': 6.0, 'HIST_CUT_CORR': 0.5, 'TS_TOL': 0.5, 'MIN_PLAYER_FRAMES': 16, 'MAX_PLAYER_JUMP': 0.1, 'MIN_POST_SHUTTLE': 5}.

## Gates (identical for every class and source)

- source video exists, decodes, sha256 recorded
- annotated contact kept EXACTLY and corroborated by the measured shuttle departure from the hitter within +-3 frames, else CONTACT_UNCERTAIN (the Low Serves passed this; 5D's old-path audit never applied it to BFMD)
- exact 31-frame window inside the video; every frame has a perception record
- decode check: no corrupt frame, seek frame-exact, no timestamp discontinuity
- camera cut: pipeline shot ids AND histogram correlation < 0.5, either rejects
- contact-local court inside the window, FAR_END_AT_TOP, convex non-degenerate quad
- unchanged WindowBuilder; shape [31,104], contact index 15, temporal order
- no NaN/inf; mask contract (absent evidence is exactly zero; kinematics traceable)
- hitter present >= 16/31 frames and at the contact; no side flip; step <= 0.10
- shuttle in >= 5 of the 15 post-contact frames
- duplicates: canonical video + side + contact within +-15 frames

## Outcomes by class (BFMD rebuild)

| Class | Outcomes | Rejection reasons |
|---|---|---|
| Smash | {'PASS': 426, 'REJECTED': 841} | {'CONTACT_UNCERTAIN': 774, 'PLAYER_SELECTION_UNCERTAIN': 57, 'MISSING_SHUTTLE': 7, 'MISSING_COURT': 2, 'CAMERA_CUT': 1} |
| Drop | {'REJECTED': 653, 'PASS': 213} | {'CONTACT_UNCERTAIN': 642, 'PLAYER_SELECTION_UNCERTAIN': 8, 'CAMERA_CUT': 1, 'MISSING_COURT': 2} |
| Clear | {'REJECTED': 335, 'PASS': 249} | {'CONTACT_UNCERTAIN': 298, 'MISSING_SHUTTLE': 29, 'PLAYER_SELECTION_UNCERTAIN': 6, 'CAMERA_CUT': 1, 'MISSING_COURT': 1} |
| Drive | {'REJECTED': 530, 'PASS': 256} | {'CONTACT_UNCERTAIN': 507, 'MISSING_SHUTTLE': 6, 'PLAYER_SELECTION_UNCERTAIN': 8, 'MISSING_COURT': 9} |
| Lift | {'REJECTED': 1209, 'PASS': 756} | {'CONTACT_UNCERTAIN': 1148, 'PLAYER_SELECTION_UNCERTAIN': 43, 'MISSING_SHUTTLE': 6, 'CAMERA_CUT': 2, 'MISSING_COURT': 10} |
| Net Shot | {'REJECTED': 1746, 'PASS': 942} | {'CONTACT_UNCERTAIN': 1678, 'MISSING_SHUTTLE': 7, 'PLAYER_SELECTION_UNCERTAIN': 39, 'CAMERA_CUT': 14, 'MISSING_COURT': 8} |
| Flick Serve | {'PASS': 28, 'REJECTED': 30} | {'CONTACT_UNCERTAIN': 23, 'CAMERA_CUT': 3, 'PLAYER_SELECTION_UNCERTAIN': 4} |

All production reasons: {'CONTACT_UNCERTAIN': 5070, 'PLAYER_SELECTION_UNCERTAIN': 165, 'MISSING_SHUTTLE': 55, 'CAMERA_CUT': 22, 'MISSING_COURT': 32}. Contact status: {'VALIDATED_BY_EVIDENCE': 3123, 'UNCORROBORATED': 5070, 'null': 21}. Controls: {'REJECTED': 418, 'CONTROL_PASS': 131} / {'CONTACT_UNCERTAIN': 381, 'PLAYER_SELECTION_UNCERTAIN': 10, 'CAMERA_CUT': 20, 'MISSING_COURT': 6, 'MISSING_SHUTTLE': 1}.

## Old (5D) vs unified (5E) outcome per event

| class | 5D | 5E | events |
|---|---|
| clear/PASS/PASS | 249 |
| clear/PASS/REJECTED | 319 |
| clear/REJECTED/REJECTED | 16 |
| drive/PASS/PASS | 249 |
| drive/PASS/REJECTED | 487 |
| drive/REJECTED/PASS | 7 |
| drive/REJECTED/REJECTED | 43 |
| drop/PASS/PASS | 210 |
| drop/PASS/REJECTED | 631 |
| drop/REJECTED/PASS | 3 |
| drop/REJECTED/REJECTED | 22 |
| flick_serve/PASS/PASS | 28 |
| flick_serve/PASS/REJECTED | 20 |
| flick_serve/REJECTED/REJECTED | 10 |
| lift/PASS/PASS | 724 |
| lift/PASS/REJECTED | 1098 |
| lift/REJECTED/PASS | 32 |
| lift/REJECTED/REJECTED | 111 |
| net_shot/PASS/PASS | 914 |
| net_shot/PASS/REJECTED | 1503 |
| net_shot/REJECTED/PASS | 28 |
| net_shot/REJECTED/REJECTED | 243 |
| smash/PASS/PASS | 405 |
| smash/PASS/REJECTED | 742 |
| smash/REJECTED/PASS | 21 |
| smash/REJECTED/REJECTED | 99 |

## Rally/event equivalence (FAIL; full detail in PHASE_5E_RALLY_EVENT_EQUIVALENCE.md)

| Event | Test | Status | Equivalent | Same QC | Tensors | Identical tensor | Max abs diff | Features differing | QC (reference -> merged) |
|---|---|---|---|---|---|---|---|---|---|
| evt_275bc680f2825a404c17cdb1 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_303689b3bdc72a8290b0be59 | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_69fdb36dafc5722e1c9f87dd | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_c0f83df6cbabe3e42efb35bc | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_c6723c136933085c1e276a0c | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_0bb70c807a5ebaccc4e73ae2 | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_59420d2f15c08d32bd25ae36 | FIRST_EVENT | COMPARED | True | True | both | True | 0.0 | 0 | BFMD_SERVE_REVIEW_REQUIRED -> BFMD_SERVE_REVIEW_REQUIRED |
| evt_0edd47ee428f2f4462c0b42f | FIRST_EVENT | COMPARED | True | True | both | True | 0.0 | 0 | BFMD_SERVE_REVIEW_REQUIRED -> BFMD_SERVE_REVIEW_REQUIRED |
| evt_fdbf457a640f4e9ad4479f42 | FIRST_EVENT | COMPARED | True | True | both | True | 0.0 | 0 | BFMD_SERVE_REVIEW_REQUIRED -> BFMD_SERVE_REVIEW_REQUIRED |
| evt_626fde33fd45068dbfa8eec9 | FIRST_EVENT | COMPARED | True | True | both | True | 0.0 | 0 | BFMD_SERVE_REVIEW_REQUIRED -> BFMD_SERVE_REVIEW_REQUIRED |
| evt_354d2141d70f9df2e40d7df3 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_c50db01268dbd1100c92a5a8 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_38f123da2b81fdf5b815f44e | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_bae577822fb15fdd0e38c9ae | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_385e7d1392535ea5ccf6d516 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_ebfc9e67f9f2d51fc29b3d6a | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_dc64d66700b7345a31bee27a | FIRST_EVENT | COMPARED | True | True | both | True | 0.0 | 0 | CONTROL_PASS -> CONTROL_PASS |
| evt_160e2e8156f6e3efa805c697 | FIRST_EVENT | COMPARED | True | True | both | True | 0.0 | 0 | CONTROL_PASS -> CONTROL_PASS |
| evt_aacd260d6a23db99c500f9f1 | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_0502e8785846e72b3dbd95ef | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_7f6bba0d162b4bea2550262c | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_a71862fdf04eccb209c3fd5a | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_b2d100bb18d1da5e61e2909e | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_f0a67d1746d5f3a352f3527d | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_22a0966f60f9eff6f92c9300 | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_a27f1283e4b471cb1d23a94c | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_39369a7bebfdd21fe681e203 | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_bc112b9757aca6a0be6bfefe | FIRST_EVENT | NOT_IN_5E_UNIVERSE | None | None | None | None | None | None | - |
| evt_66931aef7393727b9abc3900 | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| evt_87d7f8b4d55ca049666e6234 | FIRST_EVENT | COMPARED | True | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_d69633b640_11116 | MID_RALLY | COMPARED | False | True | both | False | 0.16777515411376953 | 85 | PASS -> PASS |
| bfmd_d69633b640_24144 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_d69633b640_40970 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_c011980d3f_10390 | MID_RALLY | COMPARED | False | True | both | False | 0.6083450317382812 | 86 | PASS -> PASS |
| bfmd_c011980d3f_11132 | MID_RALLY | COMPARED | False | True | both | False | 0.08137798309326172 | 86 | PASS -> PASS |
| bfmd_c011980d3f_15301 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_41d655eaea_16712 | MID_RALLY | COMPARED | False | True | both | False | 2.499664783477783 | 86 | PASS -> PASS |
| bfmd_54dd6d604f_27166 | MID_RALLY | COMPARED | True | True | both | True | 0.0 | 0 | PASS -> PASS |
| bfmd_54dd6d604f_9468 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_c9855cc67e_11974 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_c9855cc67e_25242 | MID_RALLY | COMPARED | False | True | both | False | 71.90729522705078 | 86 | PASS -> PASS |
| bfmd_032a26ec7e_14402 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_6ed92ee1e6_18365 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_cbebe0fbfd_11305 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_cbebe0fbfd_14716 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_aca8b01f37_33267 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |
| bfmd_aca8b01f37_37409 | MID_RALLY | COMPARED | False | True | neither | False | None | None | REJECTED -> REJECTED |

## Reproducibility, duplicates, freshness

| Check | Result |
|---|---|
| feature hashes | {'generated_at': '2026-09-30T17:41:52.937598+00:00', 'low_serve': {'recomputed': 313, 'identical': 313}, 'high_serve_seed': {'recomputed': 3, 'identical': 3}, 'bfmd_rebuild_sample': {'recomputed': 80, 'identical': 80}} |
| duplicates remaining | none |
| provenance gaps | none |
| freshness | every report is newer than every feature artifact |
