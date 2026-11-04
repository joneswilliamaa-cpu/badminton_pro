# PHASE 5F - Per-event equivalence

Generated 2026-10-01T05:12:42.462234+00:00.

> **RALLY_EVENT_EQUIVALENCE: FAIL** (samples: PASS)

Rule (fixed before any comparison was scored; sha256 `bd0319b8a759b5d8b942eb918eddeee6b1cd97937b9dc5a342519082e271f34b`): an event passes iff qc_one gives the same outcome on both caches (status, reason, contact estimate, contact frame, window, court frame, cut, presence, track quality), the [31,104] tensors are byte-identical wherever built, and player detections, player selection, pose, shuttle and court are byte-identical on all 31 window frames. For E1 and E2 the WHOLE record list must also be byte-identical (same span, same start).

Verdict rule: RALLY_EVENT_EQUIVALENCE PASS iff every E1, E2 and E3 event passes AND the final corpus holds 0 windows taken from rally-level output of an event that does not open its rally. Any missing comparison => INCOMPLETE (treated as FAIL for readiness). Tolerance: 0.

| Comparison | What | Events | Compared | Equivalent | Same QC | Tensors built | Tensors identical | Max tensor diff | Mean tensor diff | Groups differing (events) |
|---|---|---|---|---|---|---|---|---|---|---|
| E1 | the 17 Phase 5E MID_RALLY events: Phase 5F per-event cache vs the Phase 5E per-event reference run (phase5b_serve_seed.perceive, a different process on an earlier day) | 17 | 17 | 17 | 17 | 6 | 6 | 0.0 | 0.0 | none |
| E2 | the pre-registered 24 rebuilt events (outputs/phase5f/equivalence_sample.json): the rebuild cache vs an independent re-run in a FRESH process in REVERSE order (different preceding events) | 24 | 24 | 24 | 24 | 13 | 13 | 0.0 | 0.0 | none |
| E3 | the pre-registered 24 rally-start events not checked in Phase 5E: per-event run vs the Phase 5E rally-level (merged) span - the justification for reusing rally-level output for events that open their rally | 24 | 24 | 24 | 24 | 5 | 5 | 0.0 | 0.0 | none |
| E4 | for the E2 events: Phase 5E rally-level output vs the per-event output. REPORTED, NOT GATED: this is the warm-up dependence a stateful tracker has by nature; per-event mode removes it from the corpus by never using rally-level output for these events. | 24 | 24 | 1 | 23 | 13 | 0 | 59.81797790527344 | 0.018904 | {'pose.x_rel': 13, 'pose.y_rel': 13, 'pose.visibility': 13, 'player': 13, 'joint': 13, 'interaction': 13, 'opponent': 13} |

## Per event

| Event | Comparison | Equivalent | Same QC | Whole span identical | Tensors | Max diff | Mean diff | Components differing (window frames) |
|---|---|---|---|---|---|---|---|---|
| bfmd_d69633b640_11116 | E1 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_d69633b640_24144 | E1 | True | True | True | neither | None | None | none |
| bfmd_d69633b640_40970 | E1 | True | True | True | neither | None | None | none |
| bfmd_c011980d3f_10390 | E1 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_c011980d3f_11132 | E1 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_c011980d3f_15301 | E1 | True | True | True | neither | None | None | none |
| bfmd_41d655eaea_16712 | E1 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_54dd6d604f_27166 | E1 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_54dd6d604f_9468 | E1 | True | True | True | neither | None | None | none |
| bfmd_c9855cc67e_11974 | E1 | True | True | True | neither | None | None | none |
| bfmd_c9855cc67e_25242 | E1 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_032a26ec7e_14402 | E1 | True | True | True | neither | None | None | none |
| bfmd_6ed92ee1e6_18365 | E1 | True | True | True | neither | None | None | none |
| bfmd_cbebe0fbfd_11305 | E1 | True | True | True | neither | None | None | none |
| bfmd_cbebe0fbfd_14716 | E1 | True | True | True | neither | None | None | none |
| bfmd_aca8b01f37_33267 | E1 | True | True | True | neither | None | None | none |
| bfmd_aca8b01f37_37409 | E1 | True | True | True | neither | None | None | none |
| bfmd_d33b247614_37123 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_d33b247614_37123 | E4 | False | True | - | both | 0.6971046924591064 | 0.005979886844175175 | player_detections 31, player_selection 30, pose 31, tracker_bookkeeping 31 |
| bfmd_d33b247614_91179 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_d33b247614_91179 | E4 | False | True | - | both | 0.8941192626953125 | 0.006218732023702948 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_d69633b640_34894 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_d69633b640_34894 | E4 | False | True | - | both | 0.25402259826660156 | 0.001218852930804462 | player_detections 29, player_selection 24, pose 31, tracker_bookkeeping 31 |
| bfmd_d69633b640_91107 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_d69633b640_91107 | E4 | False | True | - | both | 0.6402816772460938 | 0.0017143111393533338 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_72c7fa420b_103858 | E2 | True | True | True | neither | None | None | none |
| bfmd_72c7fa420b_103858 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_72c7fa420b_40266 | E2 | True | True | True | neither | None | None | none |
| bfmd_72c7fa420b_40266 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 28, pose 31, tracker_bookkeeping 31 |
| bfmd_c011980d3f_31499 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_c011980d3f_31499 | E4 | False | True | - | both | 0.16929244995117188 | 0.001526562331767063 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_c011980d3f_83813 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_c011980d3f_83813 | E4 | False | True | - | both | 0.2621917724609375 | 0.0024908463930377214 | player_detections 31, player_selection 26, pose 31, tracker_bookkeeping 31 |
| bfmd_41d655eaea_25283 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_41d655eaea_25283 | E4 | False | True | - | both | 2.7076072692871094 | 0.010860707169593942 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_41d655eaea_62310 | E2 | True | True | True | neither | None | None | none |
| bfmd_41d655eaea_62310 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 29, pose 31, tracker_bookkeeping 31 |
| bfmd_54dd6d604f_30810 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_54dd6d604f_30810 | E4 | False | True | - | both | 0.26476848125457764 | 0.0025703356713127337 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_54dd6d604f_97540 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_54dd6d604f_97540 | E4 | False | True | - | both | 0.180755615234375 | 0.0010986210668295455 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_c9855cc67e_29076 | E2 | True | True | True | neither | None | None | none |
| bfmd_c9855cc67e_29076 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_c9855cc67e_66707 | E2 | True | True | True | neither | None | None | none |
| bfmd_c9855cc67e_66707 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_032a26ec7e_41356 | E2 | True | True | True | neither | None | None | none |
| bfmd_032a26ec7e_41356 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_032a26ec7e_99534 | E2 | True | True | True | neither | None | None | none |
| bfmd_032a26ec7e_99534 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_6ed92ee1e6_37170 | E2 | True | True | True | neither | None | None | none |
| bfmd_6ed92ee1e6_37170 | E4 | True | True | - | neither | None | None | none |
| bfmd_6ed92ee1e6_87111 | E2 | True | True | True | neither | None | None | none |
| bfmd_6ed92ee1e6_87111 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_cbebe0fbfd_106361 | E2 | True | True | True | neither | None | None | none |
| bfmd_cbebe0fbfd_106361 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_cbebe0fbfd_38114 | E2 | True | True | True | neither | None | None | none |
| bfmd_cbebe0fbfd_38114 | E4 | False | True | - | neither | None | None | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_aca8b01f37_36946 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_aca8b01f37_36946 | E4 | False | True | - | both | 0.675933837890625 | 0.002439294019211361 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_aca8b01f37_77140 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_aca8b01f37_77140 | E4 | False | True | - | both | 0.5267834663391113 | 0.001743113034648622 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_fab58c70f9_113759 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_fab58c70f9_113759 | E4 | False | False | - | both | 59.81797790527344 | 0.20535910419108566 | player_detections 31, player_selection 30, pose 31, tracker_bookkeeping 31 |
| bfmd_fab58c70f9_37626 | E2 | True | True | True | both | 0.0 | 0.0 | none |
| bfmd_fab58c70f9_37626 | E4 | False | True | - | both | 0.39586639404296875 | 0.002533146325442778 | player_detections 31, player_selection 31, pose 31, tracker_bookkeeping 31 |
| bfmd_d33b247614_40742 | E3 | True | True | - | neither | None | None | none |
| bfmd_d33b247614_92838 | E3 | True | True | - | neither | None | None | none |
| bfmd_d69633b640_36137 | E3 | True | True | - | both | 0.0 | 0.0 | none |
| bfmd_d69633b640_88242 | E3 | True | True | - | neither | None | None | none |
| bfmd_72c7fa420b_100591 | E3 | True | True | - | neither | None | None | none |
| bfmd_72c7fa420b_38058 | E3 | True | True | - | neither | None | None | none |
| bfmd_c011980d3f_36934 | E3 | True | True | - | both | 0.0 | 0.0 | none |
| bfmd_c011980d3f_89019 | E3 | True | True | - | both | 0.0 | 0.0 | none |
| bfmd_41d655eaea_28629 | E3 | True | True | - | neither | None | None | none |
| bfmd_41d655eaea_68335 | E3 | True | True | - | neither | None | None | none |
| bfmd_54dd6d604f_39676 | E3 | True | True | - | neither | None | None | none |
| bfmd_54dd6d604f_97470 | E3 | True | True | - | both | 0.0 | 0.0 | none |
| bfmd_c9855cc67e_26271 | E3 | True | True | - | neither | None | None | none |
| bfmd_c9855cc67e_73097 | E3 | True | True | - | neither | None | None | none |
| bfmd_032a26ec7e_100989 | E3 | True | True | - | neither | None | None | none |
| bfmd_032a26ec7e_40571 | E3 | True | True | - | both | 0.0 | 0.0 | none |
| bfmd_6ed92ee1e6_36458 | E3 | True | True | - | neither | None | None | none |
| bfmd_6ed92ee1e6_82383 | E3 | True | True | - | neither | None | None | none |
| bfmd_cbebe0fbfd_106145 | E3 | True | True | - | neither | None | None | none |
| bfmd_cbebe0fbfd_37862 | E3 | True | True | - | neither | None | None | none |
| bfmd_aca8b01f37_27653 | E3 | True | True | - | neither | None | None | none |
| bfmd_aca8b01f37_84715 | E3 | True | True | - | neither | None | None | none |
| bfmd_fab58c70f9_110345 | E3 | True | True | - | neither | None | None | none |
| bfmd_fab58c70f9_39377 | E3 | True | True | - | neither | None | None | none |

E4 is reported, not gated: rally-level and per-event processing of a mid-rally event differ because the tracker is stateful. Per-event mode removes that dependence from the corpus by never using rally-level output for such an event. A model served on CONTINUOUS video would see the rally-level state, not the per-event one - E4 measures that train/serve difference and it must be carried into the Phase 6 inference design.
