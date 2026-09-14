# Match analytics — provenance and semantics audit

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**.

65 published cells audited, of which 35
carry a number. **13** of
those numbers come from an upstream layer that is **not validated**.

## Every metric: what it is, and what it is not

| metric | unit | numerator | denominator | upstream layer | upstream validated | status |
|---|---|---|---|---|---|---|
| `observation_summary.frames_observed` | frames | frames accepted | n/a | `unified_pipeline` | True | MEASURED |
| `observation_summary.frames_offered` | frames | frames offered | n/a | `unified_pipeline` | True | MEASURED |
| `observation_summary.duration_seconds` | seconds | t_last - t_first | n/a | `unified_pipeline` | True | MEASURED |
| `observation_summary.source_frame_rate` | frames_per_second | n/a | n/a | `unified_pipeline` | True | MEASURED |
| `observation_summary.frame_gaps` | count | gap events | n/a | `unified_pipeline` | True | MEASURED |
| `observation_summary.maximum_frame_gap` | frames | max(frame_index delta - 1) | n/a | `unified_pipeline` | True | MEASURED |
| `observation_summary.timestamp_regressions` | count | regression events | n/a | `unified_pipeline` | True | MEASURED |
| `observation_summary.frames_refused` | count | refusals per cause | n/a | `unified_pipeline` | True | MEASURED |
| `rally_summary.rally_candidate_count` | count | distinct candidate ids | n/a | `rally_segmentation` | False | MEASURED |
| `rally_summary.rally_duration_distribution` | seconds | t_last - t_first per candidate | candidate count | `rally_segmentation` | False | MEASURED |
| `rally_summary.rally_gap_distribution` | seconds | t_start(n+1) - t_end(n) | candidate count - 1 | `rally_segmentation` | False | MISSING |
| `rally_summary.rally_observation_coverage` | fraction | frames with an open candidate | frames accepted | `rally_segmentation` | False | MEASURED |
| `rally_summary.rally_status_distribution` | count | frames per upstream status | n/a | `rally_segmentation` | False | MEASURED |
| `rally_summary.rally_candidates_evicted` | count | evictions | n/a | `rally_segmentation` | False | MEASURED |
| `rally_summary.duplicate_rally_ids` | count | refused reuse events | n/a | `rally_segmentation` | False | MEASURED |
| `rally_summary.overlapping_rally_candidates` | count | overlap events | n/a | `rally_segmentation` | False | MEASURED |
| `player_track_summary.player_track_count` | count | distinct track ids | n/a | `player_tracking` | True | MEASURED |
| `player_track_summary.observed_track_count` | count | tracks with frames > 0 | n/a | `player_tracking` | True | MEASURED |
| `player_track_summary.fragmented_track_count` | count | tracks with gaps | n/a | `player_tracking` | True | MEASURED |
| `player_track_summary.track_gap_statistics` | frames | max gap per track | observed tracks | `player_tracking` | True | MEASURED |
| `player_track_summary.track_visibility_distribution` | fraction | frames observed for the track | track span in frames | `player_tracking` | True | MEASURED |
| `player_track_summary.track_frame_coverage` | frames | frames per track | observed tracks | `player_tracking` | True | MEASURED |
| `player_track_summary.tracks_evicted` | count | evictions | n/a | `player_tracking` | True | MEASURED |
| `player_track_summary.duplicate_track_ids_refused` | count | refusal events | n/a | `player_tracking` | True | MEASURED |
| `court_observation_summary.valid_court_frame_fraction` | fraction | court-valid frames | frames accepted | `court_geometry` | True | MEASURED |
| `court_observation_summary.valid_court_frames` | frames | court-valid frames | n/a | `court_geometry` | True | MEASURED |
| `court_observation_summary.valid_homography_fraction` | fraction | frames with a homography | frames accepted | `court_geometry` | True | MEASURED |
| `player_movement_summary.measured_player_count` | count | player records | n/a | `player_performance_analytics` | False | MEASURED |
| `player_movement_summary.pixel_distance_summary` | pixels | sum of euclidean pixel steps | players | `player_performance_analytics` | False | MEASURED |
| `player_movement_summary.pixel_speed_summary` | pixels_per_second | sum of pixel steps / elapsed seconds, per player | players | `player_performance_analytics` | False | MEASURED |
| `player_movement_summary.court_distance_summary` | meters | sum of euclidean metre steps | players | `player_performance_analytics` | False | MEASURED |
| `player_movement_summary.court_speed_summary` | meters_per_second | sum of metre steps / elapsed seconds, per player | players | `player_performance_analytics` | False | MEASURED |
| `match_observability.player_visibility_fraction` | fraction | frames with >= 1 player | frames accepted | `unified_pipeline` | True | MEASURED |
| `match_observability.shuttle_detection_fraction` | fraction | frames with a shuttle box | frames accepted | `shuttle_detection` | True | MEASURED |
| `match_observability.court_valid_fraction` | fraction | court-valid frames | frames accepted | `court_geometry` | True | MEASURED |
| `match_observability.rally_candidate_coverage` | fraction | frames with an open candidate | frames accepted | `rally_segmentation` | False | MEASURED |

## Numeric metrics sourced from unvalidated upstream layers

`['rally_summary.rally_candidate_count', 'rally_summary.rally_duration_distribution', 'rally_summary.rally_observation_coverage', 'rally_summary.rally_status_distribution', 'rally_summary.rally_candidates_evicted', 'rally_summary.duplicate_rally_ids', 'rally_summary.overlapping_rally_candidates', 'player_movement_summary.measured_player_count', 'player_movement_summary.pixel_distance_summary', 'player_movement_summary.pixel_speed_summary', 'player_movement_summary.court_distance_summary', 'player_movement_summary.court_speed_summary', 'match_observability.rally_candidate_coverage']`

These are **measured** — the arithmetic is real — and **not validated** — nobody has checked
that the thing being counted corresponds to what its name suggests.

## Misinterpretation risk, per metric

- **`observation_summary.frames_observed`** — video length. It is not - refused frames are excluded and reported separately in frames_refused.
- **`observation_summary.frames_offered`** — frames analysed. The difference from frames_observed is the refusal count, reported separately in frames_refused.
- **`observation_summary.duration_seconds`** — match duration. It is the span of the ANALYSED SEGMENT, which for these runs is an 8-second window, not a match.
- **`observation_summary.source_frame_rate`** — the rate this layer sampled at. It is the SOURCE rate; a strided run analyses fewer frames at the same source rate.
- **`observation_summary.frame_gaps`** — dropped frames. A gap can also be a strided run or a refused frame.
- **`observation_summary.maximum_frame_gap`** — the longest occlusion.
- **`observation_summary.timestamp_regressions`** — a decode error count. It counts refusals made by this layer.
- **`observation_summary.frames_refused`** — pipeline errors. Most are ordinary contract violations the layer declines rather than absorbs.
- **`rally_summary.rally_candidate_count`** — number of rallies played. Rally boundary accuracy is NOT_MEASURED and a temporally coherent segment is not a rally.
- **`rally_summary.rally_duration_distribution`** — rally length statistics. These are measured candidate intervals.
- **`rally_summary.rally_gap_distribution`** — time between rallies, i.e. rest time. Neither boundary is validated.
- **`rally_summary.rally_observation_coverage`** — share of the match spent in play.
- **`rally_summary.rally_status_distribution`** — a rally-outcome distribution. These are the upstream layer's own lifecycle statuses, carried through unchanged.
- **`rally_summary.rally_candidates_evicted`** — rejected rallies. It is a memory bound, not a judgement.
- **`rally_summary.duplicate_rally_ids`** — an upstream error rate. It counts this layer refusing; a non-zero value means the upstream id contract was violated.
- **`rally_summary.overlapping_rally_candidates`** — simultaneous rallies. One timeline cannot have two; a non-zero value means timestamps disagree with ordering.
- **`player_track_summary.player_track_count`** — number of players. A player may fragment into several tracks and a track may cover two people; neither is measured.
- **`player_track_summary.observed_track_count`** — players on court.
- **`player_track_summary.fragmented_track_count`** — a tracking quality score. It is a count, and it describes the tracker, not the players.
- **`player_track_summary.track_gap_statistics`** — occlusion duration. A gap can be a lost track, an occlusion or a filter rejection, and these are not separated.
- **`player_track_summary.track_visibility_distribution`** — share of the match a player was visible. The denominator is the track's own span, not the video.
- **`player_track_summary.track_frame_coverage`** — time on court per player.
- **`player_track_summary.tracks_evicted`** — filtered-out people. It is a memory bound, and a non-zero value means the summary no longer covers the whole video.
- **`player_track_summary.duplicate_track_ids_refused`** — an identity-switch count. It is a within-frame contract violation.
- **`court_observation_summary.valid_court_frame_fraction`** — court detection accuracy, or evidence that the sport is badminton. It was measured as a domain discriminator and FAILED.
- **`court_observation_summary.valid_court_frames`** — frames with correct court geometry. Validity is the model's own criterion, not metric correctness.
- **`court_observation_summary.valid_homography_fraction`** — a duplicate of court validity. It is measured separately precisely so a divergence between the two would be visible.
- **`player_movement_summary.measured_player_count`** — players in the match. It counts analytics records, one per local track, and one person may hold several.
- **`player_movement_summary.pixel_distance_summary`** — distance run. It is pixel displacement of a bounding-box anchor: not metres, not validated, and inflated by box jitter.
- **`player_movement_summary.pixel_speed_summary`** — how fast players moved. It is a bounding-box anchor's image-space rate, inflated by jitter and unrelated to metres.
- **`player_movement_summary.court_distance_summary`** — validated physical distance covered. The homography's metric correctness has never been checked against surveyed points.
- **`player_movement_summary.court_speed_summary`** — validated athlete speed. Peak court speeds in this pipeline have been measured at about 3.7x the fastest human ever recorded, which is tracker artifact, not athletics.
- **`match_observability.player_visibility_fraction`** — a quality score. Observability is not quality and is never combined into one.
- **`match_observability.shuttle_detection_fraction`** — shuttle detection accuracy. Recall plateaus near 0.68 and false positives fire on non-badminton footage.
- **`match_observability.court_valid_fraction`** — evidence of badminton. It was measured as a domain discriminator and FAILED: football 1 percent, real broadcast badminton 2 percent.
- **`match_observability.rally_candidate_coverage`** — share of the match spent in play.

## Language rule

| use | never |
|---|---|
| measured candidate intervals | confirmed rallies |
| rally candidate count | number of rallies played |
| pixel displacement of a tracker anchor | distance run |
| court-coordinate displacement through a validated homography | validated physical distance |

## Forbidden semantic upgrades

Each was attempted against a forged record and refused by the schema:

- **MEASURED -> VALIDATED** — REFUSED. no cell may carry status VALIDATED; the vocabulary has no such value at all
- **UNAVAILABLE -> ZERO** — REFUSED. a non-MEASURED cell may not carry a number; metric() raises and the schema re-checks
- **AMBIGUOUS -> CERTAIN** — REFUSED. AMBIGUOUS carries no value, so nothing can be read as resolved
- **TRACK -> PERSON IDENTITY** — REFUSED. identity_status is LOCAL_TRACK_ONLY and global_player_identity is UNAVAILABLE
- **RALLY CANDIDATE -> CONFIRMED RALLY** — REFUSED. the field is rally_candidate_count; there is no rally_count, and the note says so
- **CONTACT CANDIDATE -> CONFIRMED CONTACT** — REFUSED. observed_contact_candidates and validated_contact_count are separate cells, both UNAVAILABLE
- **SHOT CANDIDATE -> SHOT TRUTH** — REFUSED. measured_feature_events and validated_shot_events are separate cells, both UNAVAILABLE

All refused: **True**

## The invariant

A numeric value may coexist **only** with `MEASURED`. Violations found in a fully-populated
record: **0**. Enforced at
construction in `metric()` and again in `validate_match_analytics_record`.
