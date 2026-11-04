# Player identity: data-flow audit (track_id to "Player N")

Audit only. No implementation was changed before this report was written.
Reproduction analysis: `outputs/analysis/upload_85833c4c32.json` / `.jsonl`
(the dashboard run whose cards showed "Player 1 ~1.4 s, Player 2 ~1.4 s, Player 10 ~3.5 s,
Player 11 ~2.1 s, Player 16 ~5.0 s"). Video `outputs/uploads/f274affa4d4f35b1f88e3d781189aefc.mp4`,
1280x720, 30 fps, first 120 s (3,600 frames) analysed.

## 1. The screenshot, reproduced exactly

The dashboard's "Player N" is the N-th raw tracker id in numeric order
(`player_display_service._ordinals`). Matching the analysis's 24 per-track records:

| Card | Track | Observed | Frames |
|---|---|---|---|
| Player 1 | T1 | 1.40 s | 2-44 |
| Player 2 | T2 | 1.37 s | 2-43 |
| Player 10 | T17 | 3.47 s | 719-823 |
| Player 11 | T20 | 2.07 s | 816-878 |
| Player 16 | T27 | 5.00 s | 2548-2698 |

So the five numbers in the screenshot are five raw tracks, and the dashboard showed
**24 "players" for a doubles match** (the analysis `players` list has 24 records, one per
`local_track_id`).

## 2. The eight questions

| # | Question | Exact location |
|---|---|---|
| 1 | Where player detections are generated | `src/components/detectors.py::PersonComponent.detect_chunk` (RF-DETR person model via `rfdetr_backend`), called from `src/unified_pipeline.py::UnifiedPerceptionPipeline.run` (stage `person_inference`, ~line 483). |
| 2 | Where ByteTrack creates `track_id` | `player_tracking/tracker.py::ByteTrackCourt._new_track` (line 173; `self._next_id`), driven by `ByteTrackCourt.update`. Wrapped unchanged by `src/components/player_tracker.py::PlayerTrackerComponent.update`. Kalman state: `player_tracking/kalman.py`. |
| 3 | Where `track_id` becomes "Player N" | (a) `src/unified_pipeline.py::_player_record` publishes `local_track_id`; (b) `src/components/player_performance.py::analytics_player_id` keys analytics as `"<video>:track_<n>"`; (c) `scripts/analyse_video.py::main` writes those per-track records as the analysis `players` list; (d) `streamlit_app/services/player_performance_service.py::all_bundles` makes one card bundle per record; (e) `streamlit_app/services/player_display_service.py::_ordinals` / `resolve` turns the N-th track into "Player N"; (f) `streamlit_app/dashboard/state.py::context` publishes `labels`/`tracks` keyed by track for every coach-dashboard view. The pipeline overlay also labels boxes `P#<local_track_id>` (`src/components/renderer.py::draw`, line 36). |
| 4 | Where player movement is calculated | `src/components/player_performance.py::PlayerPerformanceAnalytics.observe` -> `_PlayerAccumulator._observe_pixel` / `_observe_court` (per `local_track_id`); dashboard re-derivation in `streamlit_app/services/player_performance_service.py::movement_timeline` (filters frame records by `local_track_id`). |
| 5 | Where stroke ownership is assigned | Pipeline: `src/components/player_racket_attribution.py::ContactEventAttributor` publishes `player_track_id` per contact event (experimental namespace); read by `streamlit_app/services/shot_event_service.py` (line 313, `_track_key` line 391) and `stroke_service.py` (line 594). Coach "Contact & Stroke": `src/contact/association.py::associate_sides` sets `player_index` = the POSITION of the chosen pose row in that frame's list (each row built by `src/contact/detect.py::perception_to_evidence` carries the `local_track_id`), then `streamlit_app/services/contact_stroke_service.py::_contact_rows` -> `_player_ref(side, track)` maps far side -> `PLAYER_01`, near side -> `PLAYER_02`. *(Corrected after implementation: this audit first read `player_index` as the track id itself.)* |
| 6 | Where rally hitter identity is assigned | Pipeline `src/components/rally_segmentation.py` refuses a hitter by design (`hitter` is a forbidden term). Dashboard rallies: `contact_stroke_service._rally_block` / `_sequence` / `_rally_rows_*` carry the contact's positional `PLAYER_01/02`; `streamlit_app/services/rally_service.py` (line 256) matches rally players by raw track id. |
| 7 | Where dashboard player cards are created | Coach dashboard: `streamlit_app/dashboard/views/players.py` (reads `ctx["bundles"]`) + `streamlit_app/dashboard/components/player_card.py`; technical dashboard: `streamlit_app/pages/03_👥_Players.py` (`PPS.all_bundles`). Both inherit one card per track from (3d). |
| 8 | Where player analytics aggregate data | `src/components/player_performance.py::PlayerPerformanceAnalytics.finalize` (one record per track) and `src/components/match_analytics.py` (track summaries, `_TrackSummary` keyed by `local_track_id`); dashboard aggregations in `player_performance_service.chart_series`, `stroke_service`, `contact_stroke_service.player_performance`, `report_service`. |

## 3. What already exists (and must be reused, not duplicated)

| Capability | Existing implementation | State |
|---|---|---|
| Foot point (bbox bottom-centre) | `unified_pipeline._player_record` -> `foot_image_xy` | published every frame |
| Court coordinate of the foot point | `unified_pipeline._court_position` -> `court_frame.image_to_court(((x1+x2)/2, y2))` | published when the court validates |
| Per-frame homography | record `court.homography_image_to_court` | published (so pose ankles can be projected without a second calibration) |
| Player/official filter | `player_tracking/player_filter.py::PlayerFilter`, `is_player` (True/False/None) | on |
| Kalman motion state | `player_tracking/kalman.py` inside the tracker | on (not exported per frame) |
| Online stable identity | `src/identity/manager.py::StableIdentityManager` (court-gated, same-shot) | on; writes `players[].identity.stable_player_id` |
| Cross-shot identity | `src/identity/cross_shot.py` | built, DO_NOT_SHIP, disabled |
| Appearance descriptor | `src/identity/appearance.py` (HSV torso histogram), `src/components/player_appearance_embedding.py` | not a learned ReID; off for decisions |
| Jersey OCR | `src/components/jersey_number_detector.py` | exists; badminton kit is mostly unnumbered |
| Pose | ViTPose keypoints + `pose.quality` per player | on |
| Doubles/singles vocabulary | `streamlit_app/services/match_format_service.py` | dashboard-only, side-based |

## 4. Root cause: three independent faults

**Fault 1: the dashboard presents raw tracker ids as players.** Every consumer from
`analytics_player_id` to the card label keys on `local_track_id`. The online identity layer's
`stable_player_id` is written into `players[].identity` and read by **nothing** downstream
(no analytics, no dashboard service, no stroke or rally consumer).

**Fault 2: the existing identity layer stitches almost nothing on this footage.** On the
reproduction run it produced 22 `stable_player_id`s for 24 tracks: two stitches (T12+T17,
T21+T25). It is same-shot, court-gated and abstains whenever the court is invalid at either
end, and it has no candidate filtering, so short officials/background tracks each get an id.

**Fault 3 (more dangerous): some raw tracks are impure.** The clip is a highlights
compilation with cross-dissolves between rallies of different teams (visually confirmed at
~f800 and ~f1450: ghosted players fading into differently-kitted players). The shot-boundary
detector flagged **no** dissolve inside shot 0 (frames 0-2542; boundaries only at
2543/2609/2639/2671/2737), so ByteTrack carried tracks straight across:

| Track | Span | People it follows (torso colour, near/far) |
|---|---|---|
| T8 | 55-2572 | pink near player -> light-blue near player -> navy near player |
| T10 | 58-1953 | pink near -> light-blue near -> navy near |
| T16 | 115-1893 | dark far player -> pink far player |

A track that silently changes person is a **false merge below the identity layer**. Stitching
cannot repair it, and a layer that trusts tracklets would report, e.g., one "player" who ran
2,518 frames as three different people. The persistent identity layer must therefore be able
to **split** an impure tracklet (identity drift protection), not only join tracklets.

Other observations on the reproduction run:
- people per frame: 4 in 2,605 frames, 3 in 710, 5 in 114, 6 in 5 (doubles, plus officials /
  a spectator walking in front of the camera, T20 at f816-878);
- `is_player` is `None` (court unknown) for whole tracks T5, T6, T27-T30 (the 2543-2737
  close-up/graphic shots) - these must not become players by default;
- court valid on 3,172 / 3,600 frames;
- tracks T22/T23 and T32/T33 are born on the same frame (scene changes), so "born together"
  cannot be read as "duplicate box".

## 5. Consequences for the implementation

1. A tracklet-level persistent identity layer between tracking and analytics, reusing the
   foot point, homography, pose, `is_player`, Kalman-derived motion and the existing
   appearance descriptor - no second calibration, tracker, Kalman filter or ReID stack.
2. Tracklet purity checks (motion/court teleport, appearance change point) that split
   impure tracks into segments before any stitching; identity mapping is therefore
   `(track_id, start_frame, end_frame) -> player_id`, which the brief's track-mapping schema
   already allows.
3. Participant counts are a constraint per **concurrent time**, not per video: in a
   compilation the same video legitimately contains more than four people.
4. All downstream consumers listed in section 2 must read `player_id` from the resolution,
   never aggregate by `local_track_id`; the side-based `PLAYER_01/02` reference in
   `contact_stroke_service._player_ref` must become the persistent id (side stays a feature).
5. The perception run is expensive (2,654 s for this 120 s clip), so the layer must also run
   as a post-pass over stored frame records; that is also what lets the benchmark and ablation
   run without re-running detection.
