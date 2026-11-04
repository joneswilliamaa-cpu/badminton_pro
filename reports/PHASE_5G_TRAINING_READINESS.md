# PHASE 5G - Training readiness

> **FINAL_STATUS: NOT_READY_FOR_TRAINING**

| Gate | Passes |
|---|---|
| all_9_classes_present | True |
| every_event_31x104 | True |
| contact_validated | True |
| common_pipeline_fingerprint | True |
| provenance_complete | True |
| qc_passes | True |
| duplicates_resolved | True |
| video_leakage_0 | True |
| match_leakage_0 | True |
| source_leakage_gate_passes | False |
| class_coverage_acceptable | False |
| unseen_video_strategy_defined | False |
| rights_permit_training | False |
| phase5f_complete | False |

## Class minimums (CRITICALLY_LOW = below the project's 30-window / 3-match floor; LOW = above it but < 9 matches, too few for 3 matches per train/val/test partition)

| Class | Count | Matches | Flag | Unseen-video |
|---|---|---|---|---|
| Smash | 17 | 7 | CRITICALLY_LOW | NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS |
| Drop | 7 | 5 | CRITICALLY_LOW | NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS |
| Clear | 2 | 1 | CRITICALLY_LOW | NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS |
| Drive | 9 | 5 | CRITICALLY_LOW | {'events': 1, 'videos': 1, 'matches': 1} |
| Lift | 19 | 10 | CRITICALLY_LOW | {'events': 2, 'videos': 1, 'matches': 1} |
| Net Shot | 38 | 11 | ADEQUATE | {'events': 2, 'videos': 1, 'matches': 1} |
| High Serve | 3 | 3 | CRITICALLY_LOW | NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS |
| Flick Serve | 28 | 5 | CRITICALLY_LOW | {'events': 3, 'videos': 1, 'matches': 1} |
| Low Serve | 313 | 30 | ADEQUATE | NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS |

Imbalance: {'min': 2, 'median': 17, 'max': 313, 'ratio_max_over_min': 156.5, 'weakest': 'clear'}

No split was designed or written; no model was trained.
