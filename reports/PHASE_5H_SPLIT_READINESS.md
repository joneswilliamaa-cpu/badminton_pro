# PHASE 5H - Split readiness

> **NOT_READY_FOR_SPLIT** - no split was created and nothing was trained.

| Gate (section 25) | Passes |
|---|---|
| all_9_classes_meaningful_coverage | False |
| contact_validated | True |
| every_event_31x104 | True |
| same_pipeline_fingerprint | True |
| provenance_complete | True |
| qc_passed | True |
| duplicates_resolved | True |
| video_leakage_0 | True |
| match_leakage_0 | True |
| cramers_v_below_0_5_frozen_gate | False |
| unseen_video_strategy_exists | False |
| rights_permit_production | False |
| phase5f_complete | False |
| no_unresolved_integrity_incident | False |

## Class coverage (CRITICALLY_LOW = below the project's 30-window / 3-match floor; LOW = above it but < 9 matches, too few for 3 matches per partition)

| Class | Total | Matches | Flag | Missing source cells | Unseen video |
|---|---|---|---|---|---|
| Smash | 17 | 7 | CRITICALLY_LOW | source_b, source_c | NO_UNSEEN_VIDEO_EVALUATION |
| Drop | 7 | 5 | CRITICALLY_LOW | source_b, source_c | NO_UNSEEN_VIDEO_EVALUATION |
| Clear | 2 | 1 | CRITICALLY_LOW | source_b, source_c | NO_UNSEEN_VIDEO_EVALUATION |
| Drive | 9 | 5 | CRITICALLY_LOW | source_b, source_c | {'events': 1, 'videos': 1, 'matches': 1} |
| Lift | 19 | 10 | CRITICALLY_LOW | source_b, source_c | {'events': 2, 'videos': 1, 'matches': 1} |
| Net Shot | 38 | 11 | ADEQUATE | source_b, source_c | {'events': 2, 'videos': 1, 'matches': 1} |
| High Serve | 3 | 3 | CRITICALLY_LOW | source_b, source_c | NO_UNSEEN_VIDEO_EVALUATION |
| Flick Serve | 28 | 5 | CRITICALLY_LOW | source_b, source_c | {'events': 3, 'videos': 1, 'matches': 1} |
| Low Serve | 313 | 30 | ADEQUATE | source_b, source_c | NO_UNSEEN_VIDEO_EVALUATION |

Next action: STOP. (1) let the Phase 5F GPU work finish (rebuild 3554/7739, then the ShuttleSet acquisition) and re-run this audit; (2) owner decision on the open incident(s): outputs/phase5f/INCIDENT_phase5e_fingerprint_overwrite.json; (3) human annotation for the serve classes: High Serve contacts (high_serve_contact_app.py, 249 queued) and BFMD serve-subtype review for Low Serve (serve_review_app.py, 918 queued); Flick Serve has no admissible second source; (4) held-out video for the classes with NO_UNSEEN_VIDEO_EVALUATION (needs new source video; nothing may be moved into the unseen set); (5) a project rights decision - every source is LICENSE_BLOCKED
