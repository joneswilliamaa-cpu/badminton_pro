# System Status Audit — what is implemented, and what is production-level

Audit date 2026-08-22. Every figure below was re-derived from the repository and the
output artefacts in this session, not quoted from memory. Where a component has never
been measured, it is marked NOT MEASURED rather than assumed working.

Codebase: 52 top-level scripts, 17 modules in `player_tracking/`, 6 test files,
**71 tests passing, 0 failing**, 6 prior reports plus this audit.

---

## 1. The single most important finding: there are TWO disjoint pipelines

This is an integration gap, not a bug, and it is the largest thing standing between the
current state and a production system.

| | `pipeline.py` | `player_tracking/perception_pipeline.py` |
|---|---|---|
| driver | `pipeline.py`, `infer_video.py`, `render_all.py` | `track_players.py` |
| person detection | yes | yes |
| **racket detection** | **yes** | no |
| **shuttle detection** (tiled) | **yes** | no |
| court geometry | `calibrate.py` — 4 manual clicks | **learned 24-point court model** |
| **player tracking / stable IDs** | **no** | **yes** |
| detection recovery | no | yes |
| player filtering | no | yes |
| shot-boundary handling | no | yes |
| identity continuity | no | yes (analysis only) |

Verified: `pipeline.py` contains **zero** references to `player_tracking`, and no file in
the repository imports both the racket/shuttle detectors and the tracking package.

**Consequence: there is no single execution path that produces tracked player identities
together with shuttle and racket detections.** Any downstream badminton analytic that
needs "which player hit this shuttle" cannot currently be built, because the component
that knows *which player* and the component that knows *the shuttle* are in different
programs with different court sources.

---

## 2. Component inventory

Legend — **Wired**: reachable from a production driver. **Validated**: has a measured
number against data the component did not train on, or manual verification.

### Detection

| component | artefact | wired | validated | status |
|---|---|---|---|---|
| Person detector (RF-DETR Medium 768) | `runs/person_medium_768` 2.0 GB | both pipelines | yes — 70.0% exact 4-player count on court-valid frames | **READY WITH LIMITATIONS** |
| Racket detector (RF-DETR Medium 1152) | `runs/racket_medium_1152` 2.6 GB | `pipeline.py` only | **NOT MEASURED** in any report | **UNVALIDATED** |
| Shuttle detector (RF-DETR Medium 1024, 9-tile) | `runs/shuttle_medium_1024` 2.5 GB | `pipeline.py` only | partial — 72% of false positives measured outside court, mitigated by `court_mask.py` | **UNVALIDATED** |

The person detector is the only one of the three with a headline accuracy figure. Racket
and shuttle have no precision/recall number anywhere in the repository.

### Court

| component | artefact | wired | validated | status |
|---|---|---|---|---|
| Full-court 24-point model (ResNet-18 + FPN) | `outputs/court_full/production_all_clips/model/best.pt` | `player_tracking` only | partly — see below | **READY WITH LIMITATIONS** |
| Manual 4-point calibration | `calibrate.py` → `calibration.json` | `pipeline.py` only | by construction | **READY** |

Training: `val_median_px 1.628`, best epoch 20, trained on **all four** of Ashith,
US Open, Lin Dan and Edwin Joy.

**Court validity measured this session over 46,050 frames:**

| video | frames | court valid | in court training set |
|---|---:|---:|---|
| video1 Singapore Open | 10,800 | **32.3%** | **no** |
| video2 Edwin Joy | 21,600 | 99.7% | yes |
| video3 US Open | 7,200 | 40.2% | yes |
| video4 Ashith | 5,700 | 95.0% | yes |
| video5 Lin Dan | 750 | 76.1% | yes |
| **all** | **46,050** | **73.6%** | |
| in-domain only | 35,250 | 86.3% | yes |

**The 73.6% headline is mostly in-domain.** The one video the court model has never seen
validates on **32.3%** of frames. Some of that is legitimate — cut-heavy broadcast with
close-ups where no court is visible — but the two effects are confounded and have not
been separated. **No claim of court-model generalisation is supported by this corpus.**

Court items still open from the court report: line-consistency scoring (Task 8), temporal
stability and jitter (Tasks 10–11), unseen-video evaluation (Task 12), production
fallback wiring (Task 14).

### Tracking

| component | module | wired | validated | status |
|---|---|---|---|---|
| ByteTrack + court-aware association | `tracker.py` | yes | yes — 4 IDs held for 4 players across shot segments; exact-count 70.0% → 90.1% | **READY WITH LIMITATIONS** |
| Kalman filter (SORT parameterisation) | `kalman.py` | yes | yes — unit tested | **READY** |
| Hungarian association + gating | `association.py` | yes | yes — unit tested | **READY** |
| Player filter (EMA + hysteresis) | `player_filter.py` | yes | yes — **0** officials promoted over 1800 frames | **READY** |
| Shot-boundary detector (hard cut + dissolve) | `shot_boundary.py` | yes | yes — dissolves verified by eye against wipe cards | **READY WITH LIMITATIONS** |
| Detection recovery gate (7 gates) | `detection_recovery.py` | yes | yes — 85.4% → 87.2% and 62.1% → 66.4% evidenced availability | **READY WITH LIMITATIONS** |
| Detection provenance labelling | `schemas.py` | yes | yes — exposed that 17.3% of rows were predictions | **READY** |
| ID-switch heuristic (corrected) | `tracker.py::_check_id_switch` | yes | yes — all 7 flags manually inspected, **0 genuine switches** | **READY WITH LIMITATIONS** |

### Analysis layers

| component | module | wired | validated | status |
|---|---|---|---|---|
| Identity continuity classifier | `identity_continuity.py` | analysis driver only | **yes, and it fails** — SAME_PLAYER F1 **0.0** | **NOT PRODUCTION READY** |
| Identity continuity ground truth | `continuity_groundtruth.py` | evaluation tooling | yes — 56 episodes, frozen | **READY** (as a dataset) |
| Detection miss attribution | `miss_analysis.py` | analysis driver | yes — 83% of misses structurally unrecoverable | **READY** |
| Detection evaluation | `evaluate_detection.py` | analysis driver | yes | **READY** |
| Tracking metrics | `tracking_metrics.py` | analysis driver | **partial — see §4** | **INCOMPLETE** |

---

## 3. What is genuinely production-level

These have a measured number on data they did not train on, and a documented limitation:

1. **Person detection + ByteTrack with court association.** Holds 4 IDs for 4 players
   within a continuous shot; lifts exact-player-count from 70.0% to 90.1%.
2. **Detection recovery.** +1.8 pp and +4.3 pp *detector-evidenced* availability on two
   clips, at 0.034 ms/frame, with 0 recoveries onto a never-player track.
3. **Detection provenance.** Every row is labelled `high_confidence` /
   `recovered_low_confidence` / `predicted`. This is what exposed that the original 90.1%
   was really 85.4%. It is the single most valuable correctness feature in the system.
4. **Player filtering.** Zero false promotions of officials or spectators across 1800
   frames.
5. **Court homography with self-validation.** Fit residual gates the homography; real
   labels measure 4–6 cm, wrong courts measure metres. `B_wrong_quadrilateral = 0` — the
   failure mode that killed two earlier court models does not occur.
6. **The identity-continuity ground-truth dataset.** 56 manually verified episodes,
   frozen, blind-annotated, two-pass, with enforcement tests.
7. **Test suite.** 71 tests, no GPU, no video, no network.

**Measured performance (RTX 3060, 12 GB):** 61.5–68.9 ms/frame end to end,
**14.5–22.1 FPS**, peak VRAM 1.52–1.85 GB of 12.3 GB (12–15%). Court inference dominates
at 31.8 ms/frame; the tracker itself is 0.25–0.38 ms and recovery 0.034 ms.

---

## 4. What is NOT production-level

Ranked by how much it blocks real use.

**1. No integrated pipeline (§1).** Tracked identities and shuttle/racket never coexist.
This blocks every rally-level analytic.

**2. Identity continuity classifier is broken.** Measured this session against the new
frozen dataset: **SAME_PLAYER precision 0.0, recall 0.0, F1 0.0** — it detected **0 of 13**
real continuations and made 1 false merge. Accuracy 0.722 (CI 0.560–0.842) is achieved by
answering DIFFERENT for 44 of 56 episodes. Root cause is structural and measured: the
temporal score is `exp(−(gap−1)/15)` while the median true continuation has a 44-frame
gap, giving 0.057; the shipped threshold 0.65 sits above the highest score any true
continuation reached (0.555), so it cannot fire. Re-thresholding does not fix it
(AUC 0.725, best leave-one-out accuracy 0.630 — worse than shipped).

**3. No MOT metrics. Verified, not assumed:** `outputs/player_tracking/evaluation/ground_truth_template.json`
contains 120 frames and **0 of them have `ground_truth_players` filled in**. MOTA, IDF1
and HOTA are therefore **not computable today**, and no such number appears in any report.
The tracking quality claims rest on event-log statistics and manual inspection.

**4. Court generalisation unproven.** 32.3% validity on the only court-unseen video, and
the model was trained on 4 of the 5 corpus videos.

**5. Racket and shuttle detectors are unvalidated.** No precision, recall, or mAP figure
exists for either.

**6. Singles never tested for tracking.** `expected_players.singles = 2` is configured but
every tracking evaluation ran on doubles. The only singles footage in the corpus
(US Open, Lin Dan) produced **zero** continuity episodes, so the tracker's singles
behaviour is genuinely unmeasured rather than merely untested.

**7. `track_players.py` does not emit the continuity field.** Verified: the analyzer runs
inside the pipeline, but only `analyze_identity_continuity.py` calls `attach_continuity`.
The production driver never writes `identity_continuity` into the perception record. Given
item 2, that is currently a mercy, not a loss.

**8. Identity is not carried across shot cuts.** By design — recovery refuses to cross a
boundary — but on cut-heavy broadcast (video1: 56 cuts across 10,800 frames) it means IDs
restart frequently.

**9. Evidence base is narrow.** Two clips for the tracking and recovery reports; five for
the new continuity dataset. No venue outside these five.

---

## 5. Honest one-line status per subsystem

| subsystem | status |
|---|---|
| Person detection | READY WITH LIMITATIONS (30% under-detection on court-valid frames) |
| Racket detection | UNVALIDATED |
| Shuttle detection | UNVALIDATED |
| Court model | READY WITH LIMITATIONS (generalisation unproven, 32.3% on unseen video) |
| Manual court calibration | READY |
| Multi-object tracking | READY WITH LIMITATIONS (no MOT metrics; doubles only) |
| Detection recovery | READY WITH LIMITATIONS |
| Player filtering | READY |
| Shot-boundary detection | READY WITH LIMITATIONS |
| Detection provenance | READY |
| ID-switch heuristic | READY WITH LIMITATIONS (heuristic, reported as POSSIBLE) |
| Identity continuity classifier | **NOT PRODUCTION READY** |
| Identity continuity ground truth | READY |
| Integrated person+racket+shuttle+tracking pipeline | **DOES NOT EXIST** |

---

## 6. Recommended order of work

1. **Fix the temporal component and event taxonomy of the continuity classifier**, then
   re-measure against the frozen 56-episode set. It is the only broken component with a
   diagnosed root cause and a ready-made test harness.
2. **Fill the 120-frame MOT ground-truth template** so MOTA / IDF1 / HOTA / ID-switch
   counts become computable. Until then tracking quality is described, not measured.
3. **Merge the two pipelines** — one pass, one court source, person + racket + shuttle +
   tracking. This is what unlocks rally-level analytics.
4. **Measure racket and shuttle detection** on held-out frames.
5. **Evaluate the court model on genuinely unseen video** and separate "no court visible"
   from "court model failed" in the validity rate.
6. **Test tracking on singles.**

Note the dependency: steps 1 and 2 are prerequisites for trusting anything built on
player identity, and step 3 is a prerequisite for the analytics this system exists to
produce.
