# Phase 5C - serve corpus scale-up

Generated 2026-09-29T08:11:06.041015+00:00. No model trained; no train/val/test manifest written; `src/` unchanged; the Phase 5B checks and thresholds were reused unchanged.

> **SERVE_SCALE_BLOCKED.** Low Serve 313 of 1120 accepted. High Serve: 0 confirmed contacts, 0 accepted, 249 awaiting a reviewer. Blocked on: human_contact_frames_stored.

## Final serve counts (brief section 30)

| Class | Feature-ready | How it is counted |
|---|---|---|
| High Serve | 3 | 3 from Phase 5B (cross-annotated, ShuttleSet video) + 0 accepted in 5C from human contacts |
| Low Serve | 313 | 313 accepted from the 1,120 ShuttleSet candidates; this INCLUDES the 9 Phase 5B seed Low Serves, which are the same events and are counted once |
| Flick Serve | 58 | the 58 feature-ready BFMD flick windows; the 5B perception-built flick controls are those same BFMD events and are not added |

Not counted: label-only candidates, contact-uncertain events, camera cuts, invalid or upside-down courts, ambiguous players, insufficient pre-contact, feature failures, duplicates.

## De-duplication

- events: one serve = one canonical video (sha256; a FineBadminton-20K video that is a frame-identical ShuttleSet broadcast takes the ShuttleSet sha) + server side + contact within +-15 frames. The Phase 5B High Serve samples are registered first, so a human-annotated copy of one of them is a DUPLICATE_EVENT.
- videos: 73 distinct files hashed; identical-sha groups: none; known same-broadcast pairs: 9. Identical frame count + fps + resolution is only a signal; every such pair that is not a known twin was frame-hash compared:

| Video pair | Verdict | Frame-hash distances |
|---|---|---|
| finebadminton/videos/0001.mp4/finebadminton/videos/0055.mp4 | DIFFERENT_VIDEO_SAME_GEOMETRY | [17, 10, 12, 19, 4] |
| finebadminton/videos/0005.mp4/finebadminton/videos/0062.mp4 | DIFFERENT_VIDEO_SAME_GEOMETRY | [10, 25, 13, 10, 11] |
| finebadminton/videos/0033.mp4/ShuttleSet/yt_TXT-qlniM90/source.mp4 | KNOWN_SAME_BROADCAST | - |
| finebadminton/videos/0034.mp4/ShuttleSet/yt_YP8YlZkrQq8/source.mp4 | KNOWN_SAME_BROADCAST | - |
| finebadminton/videos/0036.mp4/ShuttleSet/yt_y6QbtrTV-K0/source.mp4 | KNOWN_SAME_BROADCAST | - |
| finebadminton/videos/0038.mp4/ShuttleSet/yt_8u_UHCnYSkk/source.mp4 | KNOWN_SAME_BROADCAST | - |
| finebadminton/videos/0039.mp4/ShuttleSet/yt_FZPrpoGdyHI/source.mp4 | KNOWN_SAME_BROADCAST | - |
| finebadminton/videos/0052.mp4/ShuttleSet/yt_D27aAZvuRTw/source.mp4 | DIFFERENT_VIDEO_SAME_GEOMETRY | [14, 30, 29, 19, 36] |

New duplicate videos found: none.

## Status (brief section 31)

```
PHASE_5C_STATUS
LOW_SERVE_CANDIDATES: 1120
LOW_SERVE_VALID: 313
LOW_SERVE_REJECTED: 807
HIGH_SERVE_CANDIDATES: 249
HIGH_SERVE_ANNOTATED: 0
HIGH_SERVE_CONTACT_CONFIRMED: 0
HIGH_SERVE_VALID: 0
HIGH_SERVE_CONTACT_UNCERTAIN: 0
HIGH_SERVE_REJECTED_BY_REVIEWER: 0
HIGH_SERVE_PENDING_HUMAN_ANNOTATION: 249
FLICK_SERVE_EXISTING: 58
CAMERA_CUT_REJECTED: 46
INSUFFICIENT_PRECONTACT: 0
INSUFFICIENT_POSTCONTACT: 0
MISSING_SHUTTLE: 6
MISSING_PLAYER: 5
MISSING_COURT: 0
UPSIDE_DOWN_COURT: 0
COURT_GEOMETRY_INVALID: 0
PLAYER_SELECTION_UNCERTAIN: 8
CONTACT_UNCERTAIN: 742
INVALID_WINDOW: 0
FEATURE_FAILURE: 0
DUPLICATE_EVENTS: 0
FINAL_HIGH_SERVE_FEATURE_READY: 3
FINAL_LOW_SERVE_FEATURE_READY: 313
FINAL_FLICK_SERVE_FEATURE_READY: 58
FEATURE_SHAPE: [31,104]
TRAINING: NOT_PERFORMED
FINAL_STATUS: SERVE_SCALE_BLOCKED
```

## Success criteria (brief section 33)

| Criterion | Met |
|---|---|
| all_1120_low_processed | True |
| low_fully_reported | True |
| high_workflow_exists | True |
| all_249_high_reviewable | True |
| human_contact_frames_stored | False |
| no_detector_prediction_as_ground_truth | True |
| accepted_high_31x104 | True |
| accepted_low_31x104 | True |
| camera_cuts_rejected | True |
| contact_local_court | True |
| upside_down_courts_rejected | True |
| ambiguous_players_rejected | True |
| no_padding | True |
| duplicate_events_prevented | True |
| provenance_preserved | True |
| no_training | True |
| no_final_manifests | True |

The 9-class dataset is **not** declared training-ready here; Phase 5D does that audit.
