# Player tracking and identity evaluation

For engineers and the project owner. Date: 2026-11-12. Result label: **SYNTHETIC_ONLY**.

Real singles and doubles tracking accuracy is **NOT_EVALUATED_NO_ELIGIBLE_DATA**. No cleared
footage with identity ground truth exists.

## 1. What was measured, and how

Generated detector output (`evaluation/synthetic/players.py`) was stepped frame by frame through
the production chain:

1. `PlayerTrackerComponent`: ByteTrack, detection recovery and the player filter.
2. Player records built as the pipeline builds them.
3. The canonical slot layer every dashboard page uses: `src/doubles_slots`, with singles
   S1 (near) / S2 (far) and doubles D1–D4. The brief's P1/P2 correspond to S1/S2.

**How the scenes are generated:**

- People move on the court in metres and are projected through a known camera.
- A detection disappears when a closer person covers more than 60% of its box, or when it leaves
  the frame. Occlusion and crossing therefore happen in image space, as a detector would see them.
- Detector noise: 2 px box jitter, 2% random misses, 5% low-confidence boxes.
- Court calibration is supplied exactly, so the court model is not in this loop.

**Metrics** (the implementations in `evaluation/metrics/tracking_metrics.py` are pinned by
known-answer tests):

- CLEAR-MOT (MOTA, ID switches, fragmentation);
- IDF1;
- HOTA.

**Four layers, scored separately:**

- detector output;
- raw tracker identities (observed records only: Kalman predictions are counted separately and
  never as detections);
- canonical slots;
- team (court half).

Records: `evaluation/results/history/player_tracking-20261112T0356*` (12 scenarios, 240 frames
each at 30 fps; seeds are stable CRC32s of the scenario name).

## 2. Results

| Scenario | Detector recall | Raw MOTA | Raw IDF1 | Raw HOTA | ID switches | Slot IDF1 | Slot HOTA | Players in >1 slot | Duplicate-slot frames | Non-player slotted (frames) | Team accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| singles_clean | 0.985 | 0.977 | 0.988 | 0.921 | 0 | 0.996 | 0.934 | 0 | 0 | 0 | 1.000 |
| singles_crossing (image overlap at the net) | 0.985 | 0.970 | 0.819 | 0.801 | 1 | 0.911 | 0.794 | 1 | 0 | 0 | 0.991 |
| singles_occlusion (25 frames) | 0.925 | 0.900 | 0.947 | 0.848 | 0 | 0.956 | 0.866 | 0 | 0 | 0 | 1.000 |
| singles_leave_reenter (60 frames) | 0.988 | 0.933 | 0.966 | 0.877 | 0 | 0.955 | 0.861 | 0 | 0 | 0 | 1.000 |
| singles_spectators (umpire + 2 spectators) | 0.985 | **0.500** | 0.796 | 0.759 | 0 | 0.996 | 0.935 | 0 | 0 | 0 | 1.000 |
| singles_camera_shake | 0.973 | 0.965 | 0.982 | 0.907 | 0 | 0.994 | 0.922 | 0 | 0 | 0 | 1.000 |
| doubles_clean | 0.993 | 0.981 | 0.991 | 0.926 | 0 | 0.994 | 0.932 | 0 | 0 | 0 | 1.000 |
| doubles_crossing (partners swap sides) | 0.978 | 0.964 | 0.981 | 0.910 | 0 | 0.991 | 0.928 | 1 | 0 | 0 | 1.000 |
| doubles_overlap (partners aligned in depth, 40 frames) | 0.983 | 0.968 | **0.750** | 0.774 | **2** | **0.741** | 0.732 | **2** | 0 | 0 | 1.000 |
| doubles_occlusion | 0.948 | 0.940 | 0.969 | 0.888 | 0 | 0.974 | 0.899 | 0 | 0 | 0 | 1.000 |
| doubles_spectators | 0.988 | **0.733** | 0.880 | 0.826 | 0 | 0.995 | 0.932 | 0 | 0 | 0 | 1.000 |
| doubles_passerby (box ~4× a player) | 0.984 | **0.703** | 0.867 | 0.817 | 0 | 0.979 | 0.907 | 0 | 0 | 0 | 1.000 |

The fragmentation counts (6–26 per scenario) are mostly the 2% random detector misses. On a missed
frame the tracker coasts on a Kalman prediction, and the observed-only view correctly does not
count that as a detection.

## 3. Findings

**1. Doubles partners swap slots after a depth occlusion.**

- When the near pair stood one behind the other for 40 frames, the tracker made 2 ID switches.
- Each near player then held D1 and D2 for roughly half the clip (102/90 and 124/120 frames), and
  slot IDF1 fell to 0.741.
- Nothing in the chain can tell same-team partners apart after a full occlusion: appearance
  re-identification is BLOCKED (no approved model).
- Earlier identity rounds (V5.1, V6) reached the same conclusion on real footage.

**2. The tracker's player filter keeps a seated umpire as a player.**

- `configs/tracking.yaml` `player_filter.court_margin_m: 1.5` admits a person 1.2 m outside the
  sideline as `is_player=true`.
- At raw-tracker level that is 229 false-positive player boxes (MOTA 0.50) in singles.
- The slot layer's 0.7 m margin rejects the umpire (238 OUT_OF_COURT rejections), so every
  dashboard player count is right.
- But consumers that read `is_player` directly see a third singles "player": pose runs on it, and
  in-pipeline analytics and contact attribution consider it.
- Changing a margin is a threshold decision that needs real evidence, so it is reported, not
  changed.

**3. Spectators and a passer-by never receive a slot.** Across all scenarios:

- 0 frames with a non-player in a slot;
- 0 frames with a duplicated slot, which meets the correctness invariant;
- team (court-half) accuracy 1.0, except 0.991 in `singles_crossing`, where the near player held
  the far slot for 4 frames during image overlap at the net.

**4. Leaving and re-entering the frame (60 frames) did not change identity** (0 switches).

## 4. What is not evaluated

| Item | Why |
| --- | --- |
| Real-footage IDF1, HOTA, MOTA for singles and doubles | no cleared footage with identity ground truth |
| Re-identification across camera cuts | person re-ID is BLOCKED |
| The detector's own failures on real players | covered only by person recall on the licensed pose set (`MODEL_EVALUATION_REPORT.md`) |

**Data requirement:** 20 singles and 20 doubles rallies of cleared footage with per-frame identity
boxes. The schema is `evaluation/datasets/ground_truth_schema.json`.
