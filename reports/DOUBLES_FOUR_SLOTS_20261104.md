# Doubles: four player cards instead of five (2026-11-04)

Video: `upload_7c6a4df767` (AKSHAN SHETTY, Yonex Sunrise All India Ranking, Rajamundry 2025), 1,170 frames at 30 fps, a doubles match. Its stored analysis has five player cards (P1, P2, P3, P4, P7).

## 1. Why five players appeared

This was not a detector or tracker false positive. The fifth card came from the persistent identity layer (`src/components/player_identity`, mode legacy v1) splitting tracks.

- **Frames 816–840: a passer-by.** Someone walks in front of the camera. Their box is about 346k px², against 30–90k px² for any player, and their court position is y = 13.3–14.8 m, behind the near baseline. They hide the court keypoints, so **the court fit is invalid for frames 804–831**. They also partly hide the two near players.
- **The identity layer splits both near players.** It sees their partly hidden crops as an appearance change and makes a purity split:
  - **track 8** at frame 804 (`APPEARANCE_CHANGE`). The second piece starts as a new participant, **P7**.
  - **track 10** at frame 801. Its continuation becomes a non-participant, **P6**, so P3's last 12 s are lost.
- **The identity layer reported the problem but did not merge.** It flagged `PLAYER_IDENTITY_ANOMALY`: 5 participants for a doubles match of 4.
- **The cards show the identity layer's participants**, so the page drew five.

## 2. Tracking IDs involved

| Raw ByteTrack id | Identity layer (stored) | Four slots (now) |
|---|---|---|
| 8 | P1 (58–803) **and** P7 (804–1169) | Near 1, frames 57–1169 (tracker 1 before frame 57) |
| 10 | P3 (80–800), then non-participant P6 (801–1169) | Near 2, frames 78–1169 (trackers 2 and 6 before) |
| 12, 17, 21 | P2 = 12 + 21; 17 = non-participant P5 | Far 1: 12 → 17 → 21, each handover a velocity re-ID |
| 16 | P4 | Far 2, one tracker throughout |
| 20 | non-participant P8 | the passer-by; rejected on every frame (in-court frames THIRD_IN_HALF, the rest OUT_OF_COURT or COURT_INVALID) |
| 5 | none | an off-court person; rejected (COURT_INVALID 42, OUT_OF_COURT 22) |

## 3. False positive or duplicate?

**A duplicate.** P7 is P1, the same tracker id after a split; the two never appear on the same frame. P6 is P3 in the same way, and P5 is P2. The passer-by (track 20) is a real detection of a person who is not a player. The identity layer correctly left them out of the cards.

## 4. What was built and what changed

New:
- **`src/doubles_slots/`: COURTSIDE's doubles tracker, adapted.** It runs on the stored frame records (the RF-DETR detections and ByteTrack ids the pipeline wrote). It runs no model and replaces nothing.
  - **`assign.py`** produces four canonical slots: near/near2 and far/far2.
    - At most two players per half, and one id per slot.
    - Tracker-id persistence; velocity-predicted re-ID with a gap-scaled radius.
    - Exact optimal assignment of re-ID and cold fill.
    - Sticky court halves (five frames to flip).
    - Every rejected detection is kept, with a reason: NO_TRACK_ID, DUPLICATE_TRACK, NOT_A_PLAYER, COURT_INVALID, NO_COURT_POSITION, OUT_OF_COURT (court plus 0.7 m), THIRD_IN_HALF, NO_FREE_SLOT.
  - **Three justified changes from COURTSIDE:**
    1. **Slot holders outrank newcomers.** COURTSIDE keeps the two largest boxes per half, which let the passer-by take a slot.
    2. **Frames with an invalid court** do not count toward the re-ID gap. A slot holder keeps its slot on them (HELD_BLIND, no position), and nobody new is admitted.
    3. **Teleports are split by tracker id.** A jump of more than 1.5 m that keeps the same id is per-frame homography jitter (`position_jumps`). Only a jump across ids counts against identity.
  - **`roles.py`:** front/back and attack/defence formation per side from geometry, with COURTSIDE's hysteresis (0.5 m and 0.4 m).
  - **`validate.py`:** all-four coverage, per-slot recall, cross-id teleports, handovers, identity status (CONTINUOUS / RECOVERED / UNCERTAIN) and a tracking-confidence display level (HIGH / MEDIUM / LOW). This level comes from measured components and is not a validated probability.
  - **`run.py`:** per-slot movement, speed, coverage and duration, computed by the project's own `PlayerPerformanceAnalytics` with kinematic validation, the same path the persistent-player records use. A tracker-id change inside a slot is an IDENTITY_TRANSITION, never distance. The result is cached in `outputs/doubles_slots/<id>.json`, keyed by the records' sha256 and the layer's code digest.
- **`streamlit_app/services/doubles_slot_service.py`:** the four-slot view of a doubles analysis, built in memory.
  - `players` holds the four slot records, keyed D1–D4. These deliberately are not P-numbers, so they never collide with the identity layer's P-ids or with names typed for them.
  - `player_identity` is the slots' resolution; `doubles_slots` holds the diagnostics.
  - The identity layer's result is kept untouched as `persistent_players`, `player_identity_persistent` and `player_identity_summary_persistent`.
  - A view that cannot be built is reported (`doubles_slots_error`), never silent.
- **`tests/test_doubles_slots.py`:** 19 tests, added to `scripts/contact_stroke_tests.py`.

Edited (originals in `outputs/stroke_classification/rollback/doubles_slots_20261104/before/`, with SHA256SUMS):
- **`streamlit_app/services/pipeline_service.py`:** `load_analysis` and `list_analyses` pass doubles analyses through the view, so the picker says 4 players.
- **`streamlit_app/services/player_identity_service.py`:** `resolution_for_session` uses the same view, so frame annotation matches the cards. The player-key pattern now accepts `D<n>`.
- **`streamlit_app/services/player_display_service.py`:** D-keys sort numerically, and a slot's default label is its court position ("Near 1" … "Far 2"). That label is a position, not a person.
- **`streamlit_app/dashboard/views/players.py`:** a doubles notice above the cards, a per-slot table (side, usual role, front share, tracking confidence, data coverage, identity status, the frame where it became uncertain, tracker ids, re-IDs, cold fills, position jumps) and the slot line on the player detail screen. An expander lists every rejected detection by tracker id and reason, plus the identity layer's own eight identities.

Unchanged: models, thresholds, datasets, taxonomy, every stored analysis (`outputs/analysis/*.json` mtimes verified), the identity layer, `player_performance.py`, the production flags (rollout LEGACY_ALL_OFF, release INTEGRATED_DISABLED) and TRAINING_BLOCKED.

## 5. Are exactly four players tracked now?

Yes, on every doubles analysis on disk:

| Analysis | Cards before | Slots now | All four positioned (frames with a valid court) | Slot identity / confidence |
|---|---|---|---|---|
| upload_7c6a4df767 (this bug) | 5 | 4 | 92.4% | Near 1 UNCERTAIN/MEDIUM, Near 2 UNCERTAIN/LOW, Far 1 RECOVERED/HIGH, Far 2 CONTINUOUS/HIGH |
| upload_85833c4c32 | 8 | 4 | 76.0% | all four UNCERTAIN/LOW |
| upload_acde4ff912 | 4 | 4 | 98.2% | all CONTINUOUS/HIGH |
| upload_d2b85d71d6 | 4 | 4 | 90.3% | all CONTINUOUS/HIGH |

On `upload_7c6a4df767`:
- **Never more than four.** No frame has more than four slot players or more than two in one half. Frame annotation and the cards agree.
- **Accounting:** 4,663 detections; 4,471 assigned to a slot; 192 rejected (COURT_INVALID 96, OUT_OF_COURT 60, THIRD_IN_HALF 36). All 192 are listed on the page.
- **Statistics are consistent with the identity layer:**
  - Far 2 (track 16 alone) reproduces P4 exactly: 96.07 m.
  - Near 1 is P1 and P7 merged: 107.7 m against 73.5 + 33.7 m. The track-8 split no longer halves a player.
- **What remains uncertain, and is flagged:** Near 1 and Near 2 changed tracker id without a position match at frames 57–78 (the start of the video). The frames before that point may belong to another player; that is 3.7% and 5.5% of each slot's time.

Limits:
- **A slot is not a person.** It is a court position held by one tracked player. Across a long gap or a camera cut a different player can take it, and the page then says UNCERTAIN.
- **Not validated against ground truth.** No doubles identity ground truth exists, so slot identity accuracy is not measured.
- **Inherited speed and distance limits.** These come from the existing analytics, unchanged. Near 1's 10.8 m/s peak is the same value the identity layer's P1 had.
- **The user's 8502 dashboard still runs the old code** and will show five cards until the owner restarts it.

## 6. Tests and regression

- **`tests/test_doubles_slots.py`: 19 passed, 0 failed.** Cases:
  1. four players give four slots, two per half;
  2. five detections give at most four assignments;
  3. a bigger newcomer does not displace a slot holder (the passer-by case);
  4. occlusion recovered by velocity re-ID;
  5. a ByteTrack id switch keeps the slot;
  6. duplicate identities refused;
  7. out-of-court and non-player detections rejected with a reason;
  8. blind frames hold the slots and admit nobody;
  9. a one-frame cross-net projection does not flip the half;
  10. front/back role changes with hysteresis and no flicker;
  11. movement and speed per slot without id-switch inflation (1 m/s walker measured as 1.0 m/s);
  12. an identity jump never becomes distance;
  13. rejected detections contribute to nobody and are counted;
  14. the view gives four cards and keeps the identity layer as diagnostics;
  15. a slot never shares a number with a persistent player;
  16. singles and failed views are never silent;
  17. the cache is reused only for the same records and the same code;
  18. **the stored five-card video now has exactly four players**: tracks 8 and 10 each in one slot through frames 801–804, the passer-by in none, Far 2 equal to P4, at most four per frame, the stored file untouched;
  19. nothing writes a stored analysis or names a production switch.
- **Affected suites** (coach dashboard, display names, identity layer, central resolution, match format, reference resolution, production dashboard, eligibility routes, Streamlit dashboard): **409 passed, 1 failed.**
  - The failure is `src/tests/test_coach_dashboard.py::test_16_the_player_detail_screen_renders`. It fails identically with the four original files restored, so it predates this change.
  - That test renders a singles analysis from September (`upload_fbc41c248c`), where the slot view does not apply.
- **Players page rendered with AppTest on the real doubles analysis:**
  - no exception;
  - exactly four cards (D1–D4) and no P5 or P7 card;
  - the slot, rejected-detection and identity-layer tables;
  - the detail screen draws its four charts.
- **Full guarded regression `doubleslots_RUN_20261104T045613`: VALID_PASS, now the current record.**
  - 88 of 88 modules ran: 3,566 passed, 4 failed, 0 new failures. The 4 failures are the pre-existing baseline: bfmd_contact_recall 24, rally_segmentation 48, stroke_inference causal-safe, stroke_model_training 11.
  - The restricted-video guard covered 136 processes with 0 access attempts.
  - It supersedes `unrestricted_RUN_20261103T221116`.
