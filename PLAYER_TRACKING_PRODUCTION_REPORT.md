# Player Detection + Multi-Object Tracking — Production Report

Every figure in this report was measured by a script in this repository and read from
its JSON output. Nothing is estimated. Where a number required a human to look at
frames, it is marked **(manual)**; where it is an automatic proxy rather than a
confirmed count, it is marked **(heuristic)**.

> **Headline:** on 60 s of unseen doubles footage the tracker holds **exactly 4 IDs for
> 4 players in every continuous shot**, with **0 confirmed in-play ID switches**. The
> measured limit is not association — it is the person detector, which supplies all four
> players in only 70% of frames while the tracker delivers 90.1%.

---

## 1. Architecture

```
VIDEO -> FRAME READER -> PERSON RF-DETR (768) -> DETECTION FILTER (adapter)
      -> BYTETRACK + COURT-AWARE ASSOCIATION -> TRACK MANAGEMENT (4 states)
      -> PLAYER FILTER (court geometry + temporal evidence)
      -> COURT ASSOCIATION (homography, validity-gated) -> PERCEPTION JSON
```

| module | file | responsibility |
|---|---|---|
| detector adapter | `player_tracking/person_detector.py` | RF-DETR → `Detection` dataclass |
| motion model | `player_tracking/kalman.py` | constant-velocity Kalman on `[cx,cy,a,h]` |
| association | `player_tracking/association.py` | IoU + court cost, Hungarian |
| tracker | `player_tracking/tracker.py` | two-stage cascade, 4-state machine |
| player filter | `player_tracking/player_filter.py` | player vs official, hysteresis |
| court mapping | `player_tracking/court_mapper.py` | homography + per-frame validity gate |
| orchestration | `player_tracking/perception_pipeline.py` | batching, per-stage timing |
| metrics | `player_tracking/tracking_metrics.py` | event-derived quality |
| bottleneck eval | `player_tracking/evaluate_detection.py` | detector vs tracker attribution |
| entry point | `track_players.py` | CLI, rendering, report generation |
| config | `configs/tracking.yaml` | every threshold, none hard-coded |

The repository is flat, so the component lives in one cohesive package rather than eight
sparse top-level directories. Existing utilities were inspected first: `court_mask.py`
is a person-box-derived *region* filter for shuttle false positives, not a homography,
so it was not reused here.

## 2. Detector integration

**The person detector was NOT retrained** — the brief gates that on proving detection is
the bottleneck, and Section 15 shows the proof arrived only at the end of evaluation.

- Checkpoint: `runs/person_medium_768/checkpoint_best_total.pth` (RF-DETR Medium, 1 class)
- Inference resolution 768; frames fed at 640×640 INTER_AREA RGB, matching `pipeline.py`
  exactly, because the checkpoint was trained on stretched 640 frames
- FP16 via `optimize_for_inference`

The adapter is the contract: the tracker imports no `rfdetr` symbol and never sees a
`Detections` object. That is what allows the 22 unit tests to run with synthetic boxes
and no GPU.

Detection threshold is **0.10**, far below the 0.50 used in `pipeline.py`. That is
deliberate: ByteTrack's second stage needs low-confidence boxes to recover occluded
players. Track *creation* is separately gated at 0.70.

## 3. Tracker configuration

All values live in `configs/tracking.yaml`, annotated TUNED or DEFAULT with the reason.

| parameter | value | rationale |
|---|---|---|
| `high_confidence_threshold` | 0.60 | ByteTrack default; crowd boxes cluster 0.3–0.5, players >0.7 |
| `low_confidence_threshold` | 0.10 | feeds stage 2 recovery only |
| `new_track_confidence_threshold` | **0.70** | TUNED — creation gated *harder* than association, so a marginal box extends an existing player instead of inventing one |
| `match_iou_threshold` | 0.20 | TUNED — loosened from 0.30 because the court term disambiguates |
| `low_match_iou_threshold` | 0.15 | stage 2 is recovery; looser gate |
| `max_lost_frames` | 30 | 1.0 s at 30 fps; net occlusions are far shorter |
| `min_confirmed_frames` | 3 | DEFAULT |
| `court_association.weight` | 0.5 | equal say to IoU and ground distance |
| `court_association.max_distance_m` | 2.0 | same player one frame apart moves <0.5 m |

**Three-stage cascade.** Stage 1 matches high-confidence detections to confirmed/lost
tracks. Stage 2 matches low-confidence leftovers to still-unmatched tracks — **recovery
only, never creation**. Stage 3 matches remaining high-confidence detections to
tentative tracks. New IDs come solely from unmatched high-confidence detections. This
asymmetry is the difference between recovering a player and inventing a phantom, and it
is enforced by `test_low_confidence_never_creates_a_track`.

## 4. Player filtering strategy

A per-frame "is the foot inside the court?" test fails exactly when it matters: a
jumping player's box-bottom projects past the baseline, a player occluded at the net has
a box truncated at the waist, a lunging player has a foot outside the sideline. All
three would be demoted mid-rally, and a demoted track that re-promotes is an ID switch
waiting to happen.

Instead each track carries `player_score ∈ [0,1]`, an EMA (α=0.10, ≈10-frame constant)
of the in-court test, with **hysteresis**: promote at 0.60, demote at 0.30. Court margin
is 1.5 m to absorb lunges and jumps. When the court is invalid the score is **held, not
decayed** — absence of evidence is not negative evidence
(`test_invalid_court_holds_score_rather_than_decaying_it`).

**Result: 14 non-player tracks** — umpire, service judge, coaches, courtside staff —
and **not one was ever promoted** across 1800 frames. No player was demoted mid-rally.

## 5. Court-aware association

The fused cost, per candidate pair:

```
base  = 1 - IoU
court = min(1, court_distance_m / max_distance_m)
cost  = (1-w)*base + w*court     when the homography validates
      = base                      otherwise
```

Pairs are gated to infinity only when they fail **both** the IoU floor and the court
ceiling. Gating on the conjunction is what lets a track survive a detector miss that
moves the box beyond `match_iou_threshold`: if the ground position still agrees, the
pair stays alive.

**Why this matters for badminton specifically.** Two players crossing at the net produce
heavily overlapping boxes, so IoU is nearly symmetric between the two possible
assignments — a coin flip, and a likely switch. On the ground plane they are metres
apart, because one is far-court and one is near. Court position breaks the tie.

The homography comes from the **24-point full-court model**, not the 4-corner one,
because it is over-determined against an 8-DOF homography and therefore carries its own
validity signal: fit residual 3–4 cm on correct courts, metres on wrong ones. That
residual is what gates court usage **per frame** (`max_fit_residual_m: 0.50`). When the
broadcast cuts to a replay angle, court association silently switches off and the
tracker falls back to IoU + motion.

## 6. Occlusion handling

A track that stops matching enters **LOST**, not REMOVED. The Kalman filter keeps
predicting; height velocity is zeroed while unobserved so a stationary player's box does
not drift. On reappearance within `max_lost_frames` the original ID is restored and a
`track_recovered` event is logged with the gap length.

Measured: **107 lost events, 68 recoveries** in 60 s.
Unit-tested by `test_occluded_player_survives_as_lost_then_recovers` (10-frame full
occlusion) and `test_full_overlap_does_not_spawn_a_third_id` (8 frames of near-identical
boxes → still exactly 2 IDs created).

## 7. Detector miss recovery

The measured effect, on court-valid frames where the expected count is known to be 4:

| stage | frames with all 4 | mean |
|---|---:|---:|
| raw detector | **70.0%** (553/790) | 3.53 |
| after tracking | **90.1%** (712/790) | 3.79 |

The tracker closes about two-thirds of the detector's shortfall. `frames_over_detected`
is **0**, so the detector is not emitting high-confidence false players — it is missing
real ones.

## 8. Camera motion handling

No separate global-motion estimator was added, because the court model already solves
this more directly: **the homography is recomputed every frame**, so court coordinates
are inherently pan- and zoom-compensated. A player standing still while the camera pans
moves in image pixels but not in court metres, so the court association term is stable
across exactly the motion that would destabilise an image-space tracker.

The Kalman filter stays in image space rather than court space on purpose: a court-space
filter would go blind precisely when the homography is rejected, which is when tracking
is hardest.

## 9. Evaluation methodology

No ground-truth track IDs exist for this footage, so **MOTA / IDF1 / HOTA are not
reported**. Computing them from the tracker's own output would measure it against
itself. Instead:

- **(measured)** counts from the perception JSON and event log
- **(heuristic)** possible ID switches — a track dies and a new ID appears in the same
  place within 45 frames; flagged, never counted as confirmed
- **(manual)** every flagged switch inspected frame by frame

`evaluation/ground_truth_template.json` contains 120 sampled frames pre-filled with
predictions, so the standard metrics become computable as soon as identities are
annotated.

**Unseen-video verification.** Court model: 0 frames of this clip in train or validation
(its 7 frames fell below the 50-frame floor and were excluded by `all_clips_split()`).
Person detector: training clips are numeric IDs, no BWF broadcast filenames.

## 10. Tracking results

Test clip: **KFF Singapore Open 2026, Rankireddy/Shetty vs Lee/Yang R16**, 1920×1080,
30 fps, 60 s from t=180 s, 1800 frames, doubles.

| metric | value |
|---|---|
| frames processed | 1800 |
| court valid | 43.9% (790/1800) |
| court fit residual when valid | 3–4 cm |
| mean players/frame (court-valid) | 3.79 / 4 |
| frames with exactly 4 players (court-valid) | **90.1%** |
| player tracks | 26 |
| non-player tracks | 14 |
| lost / recovered | 107 / 68 |

**ID stability within continuous shots** — the fair test, since a hard cut is a
discontinuity no tracker bridges without re-ID:

| segment | frames | distinct IDs | persistent ≥80% | mean players |
|---|---:|---:|---:|---:|
| 0 | 327 | **4** | **4** | 3.95 |
| 1 | 96 | **4** | **4** | 3.92 |
| 2 | 296 | **4** | **4** | 3.98 |

Four players, four IDs, every segment. Zero ID inflation.

## 11. ID switches

| | count | basis |
|---|---:|---|
| flagged by heuristic | 2 | automatic |
| **confirmed during play** | **0** | manual |

| frame | verdict (manual) |
|---|---|
| 5789 | Not a switch — court REJECTED (fit 303 cm), cutaway close-up |
| 6706 | Not a switch — court REJECTED (fit 339–445 cm), side-on angle mid graphic wipe |

Both flags sit on shot boundaries where the camera changes entirely. Snapshots in
`outputs/player_tracking/visualizations/id_switches/`.

## 12. Failure cases

1. **Court invalid 56% of frames.** Cutaways, close-ups, replays, graphic transitions.
   The gate rejects them correctly (2.5–5.4 m residual vs 3–4 cm on rally shots), but
   court-aware association is unavailable there.
2. **Fragmentation across cuts.** 7 cuts in 60 s; 35% of track births within 12 frames
   of a detected cut. 26 player tracks for 4 players is almost entirely this.
3. **Detector misses 30% of court-valid frames** (Section 7) — the dominant limit.
4. **Singles not tested on real footage.** Doubles only; singles is covered by unit
   tests, which is not the same thing.

## 13. RTX 3060 benchmark

`NVIDIA GeForce RTX 3060`, FP16, 1800 frames at 1920×1080, chunk size 8. Measured
in-line with CUDA synchronisation before each clock read.

| stage | ms/frame | total s |
|---|---:|---:|
| court inference | 31.698 | 57.06 |
| person detector inference | 14.321 | 25.78 |
| court preprocess | 10.124 | 18.22 |
| frame read | 2.766 | 4.98 |
| person preprocess | 1.227 | 2.21 |
| **tracker update** | **0.384** | 0.69 |
| JSON serialization | 0.128 | 0.23 |
| player filter | 0.006 | 0.01 |
| sum of stages | 60.654 | |
| wall clock per frame | 68.909 | |

| | |
|---|---|
| total wall | 124.0 s for 60 s of video |
| **FPS end-to-end** | **14.51** |
| **peak VRAM** | **1524.2 MB** of 12 GB (12.4%) |

**The tracker itself costs 0.384 ms/frame — 0.6% of the budget.** 76% goes to the two
neural stages, and the court model is more than twice the cost of the person detector.
The obvious lever is `court.every_n_frames`, left at 1 because per-frame homography is
what makes court coordinates pan-invariant.

## 14. Production readiness

**READY WITH LIMITATIONS.**

Holds up:
- 4 players → 4 IDs in every continuous shot, 0 confirmed in-play switches (manual)
- 90.1% exact player count on court-valid frames, up from the detector's 70.0%
- No official ever promoted to a player track across 1800 frames
- Court coordinates never fabricated — null when the homography fails, enforced by test
- 14.5 FPS and 1.5 GB VRAM, comfortable for a 60 s offline upload (124 s per clip)
- 22 unit tests passing, no GPU required

Blocks unqualified sign-off:
- Detection is the measured bottleneck: 30% of court-valid frames under-detect
- Identity is not carried across shot cuts, so a full broadcast fragments into many
  track IDs even though each shot is internally correct
- Court available only 43.9% of the time on cut-heavy broadcast footage
- Singles untested on real video; one clip, one venue is a thin evidence base

## 15. Exact next pipeline component

**A player-count-aware detection recovery pass**, not a tracker change and not a ReID
model.

The evidence points here unambiguously: the tracker costs 0.384 ms/frame and already
recovers two-thirds of the detector's misses, while the detector fails to supply all
four players in 30% of court-valid frames with **zero** high-confidence false positives.
Association is not the limit; recall is.

Concretely: when the court is valid and fewer than the expected number of players are
detected, re-run the person detector at a lower threshold on court-region crops only,
and admit the extra boxes through the existing stage-2 path. This exploits the fact that
the expected count is *known* from the match format — information the detector currently
does not use. It is cheap (crops, only on deficient frames), it targets the measured
failure directly, and it needs no retraining.

ReID remains explicitly **not** justified: 0 confirmed in-play ID switches means there is
no ambiguity for an appearance model to resolve. It would become relevant only for
carrying identity *across shot cuts*, which is a separate problem requiring shot-boundary
detection first.

---

```
PLAYER DETECTOR
---------------
Checkpoint: runs/person_medium_768/checkpoint_best_total.pth (RF-DETR Medium, not retrained)
Resolution: 768 inference / 640x640 input frames

TRACKER
-------
Algorithm: ByteTrack-style 3-stage cascade + Kalman (constant velocity, image space)
Association signals: IoU, Kalman motion prediction, court-coordinate distance, detection confidence
Court-aware tracking: yes - per-frame homography, gated on fit residual <= 0.50 m; ReID not used

VIDEO TEST
----------
Duration: 60 s (t=180-240 s), unseen KFF Singapore Open 2026 doubles, 1920x1080 @ 30 fps
Frames: 1800 processed
Average players: 3.79 / 4 on court-valid frames (2.91 over all frames)
Confirmed tracks: 26 player tracks, 14 non-player; exactly 4 IDs per continuous shot

TRACKING QUALITY
----------------
ID switches: 0 confirmed in play (manual); 2 flagged by heuristic, both at shot boundaries
Track fragmentations: 107 lost episodes; 26 player tracks across 7 shot cuts
Lost/recovered: 107 lost / 68 recovered

PERFORMANCE
-----------
Total latency: 68.9 ms/frame wall (tracker itself 0.384 ms; court 31.7 ms; detector 14.3 ms)
FPS: 14.51 end-to-end
Peak VRAM: 1524.2 MB of 12288 MB

PRODUCTION STATUS
-----------------
READY WITH LIMITATIONS

REASON
------
Within every continuous shot the tracker held exactly 4 IDs for 4 players (segments of
327, 96 and 296 frames), with 0 confirmed in-play ID switches on manual review of both
heuristic flags, and no official ever promoted across 1800 frames. It lifted exact
player count from the detector's 70.0% to 90.1% on court-valid frames. Limitations are
measured, not suspected: the detector under-detects in 30% of court-valid frames, the
court validates on only 43.9% of this cut-heavy broadcast, identity is not carried
across the 7 shot cuts, and singles was never tested on real footage.

NEXT STEP
---------
Player-count-aware detection recovery: when the court is valid and fewer than the
expected number of players are detected, re-run the person detector at a lower threshold
on court-region crops and admit the results through the existing low-confidence
association stage. Targets the one measured bottleneck (recall, 30% of frames) without
retraining, and without a ReID model that 0 confirmed switches does not justify.
```
