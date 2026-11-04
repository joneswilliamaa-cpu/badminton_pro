# Contact Detector Instrumentation

Phase 29 · **READ-ONLY VIEW. No instrumentation mode was added and nothing was re-run.**

---

## 1. Why no code was added

> Phases 27 and 28 reported that sub-threshold observations are not exposed and that H2/H8 could only be settled by instrumenting the detector. That was wrong. The stored records already carry per-observation score, evidence, evidence_provenance, evidence_raw, reasons and member_status_counts. No new instrumentation mode was needed and none was added.

The detector already publishes what H2 and H8 needed. Adding an instrumentation mode would have meant re-running 25 GB of footage to obtain values that were already on disk.

---

## 2. Field availability

| field | state | source |
|---|---|---|
| `per_frame_detector_score` | **AVAILABLE** | experimental_analytics.contact_candidate.score |
| `detector_threshold` | **AVAILABLE** | runtime config contact_detection.proximity.threshold = 0.08 |
| `sub_threshold_candidate_observations` | **AVAILABLE_BY_ABSENCE** | An observation below threshold is not emitted, so it appears as the ABSENCE of a record. Measured directly: 0 of 300 missed annotations have ANY observation within +-15 frames. |
| `shuttle_evidence` | **AVAILABLE** | shuttle.bbox plus evidence_raw.gap_over_racket_diagonal |
| `player_evidence` | **LAYER_DISABLED** | evidence_provenance.association_support = LAYER_DISABLED on 100% of observations |
| `racket_evidence` | **AVAILABLE** | rackets[].bbox plus evidence_raw.racket_diagonal_px |
| `court_evidence` | **AVAILABLE** | court.valid |
| `pose_evidence` | **NOT_PERMITTED** | evidence_provenance.pose_support = NOT_PERMITTED on 100% of observations, by the pose quality policy |
| `smoothing_output` | **UNAVAILABLE** | no smoothing stage exists in this detector |
| `local_maxima_and_candidate_peaks` | **PARTIAL** | contact_event_segmentation peak_frame; per-frame maxima are not published |
| `cooldown_suppression_state` | **NOT_APPLICABLE** | no cooldown or suppression parameter exists |
| `event_rejection_reason` | **AVAILABLE** | contact_candidate.reasons |
| `event_promotion_reason` | **AVAILABLE** | contact_candidate.reasons and member_status_counts |
| `event_emission_frame` | **AVAILABLE** | contact_candidate.emitted_on_frame_index |
| `peak_frame` | **AVAILABLE** | shot_event_service peak_frame |
| `temporal_context_availability` | **AVAILABLE** | evidence.temporal_support and evidence_provenance.temporal_support |
| `downstream_rejection_reason` | **AVAILABLE** | contact_status CANDIDATE / AMBIGUOUS / REJECTED |

Nothing was fabricated. Where a value cannot be exposed it is marked `UNAVAILABLE`, `NOT_APPLICABLE`, `LAYER_DISABLED` or `NOT_PERMITTED` rather than estimated.

Two inputs are switched off in production on 100% of observations: `pose_support` (`NOT_PERMITTED`, by the pose quality policy) and `association_support` (`LAYER_DISABLED`). The detector decides on proximity and trajectory alone.

---

## 3. Properties

| property | state |
|---|---|
| read only | True |
| deterministic | True |
| bounded storage | sampled, never whole-corpus materialised |
| isolated per session | True |
| reproducible across two runs | True |
| free of source label input | True |

Production behaviour changed: **none**. Records re-run: **0**.

Tests proving the view does not alter production results are in `src/tests/test_detector_instrumentation.py`.
