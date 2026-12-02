# Movement distance and speed inflation (O4)

For engineers and the project owner. Date: 2026-11-13. Phase B4. Evidence label:
**SYNTHETIC_ONLY**: generated paths with known truth. No real reference path exists.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Is movement distance and speed still inflated? | **In the product, yes.** The published analytics still sum raw frame-to-frame steps |
| How accurate is the smoother on controlled paths? | The best candidate (a Kalman smoother) measures moving paths within 1.4% at 5 cm of noise and 3.2% at 15 cm, where the raw sum is 57% and 267% too long. It keeps peak speed. But it still reports 3.2 m for a player standing still for 10 s |
| Was a smoother adopted? | **No.** Four acceptance criteria were fixed before scoring. No candidate met all four, so none was wired in |
| Status: MOVEMENT_METRICS_REMEDIATED | **PARTIAL** |

## 2. Where the inflation comes from

`src/components/player_performance.py` accumulates court distance as the sum of steps between
consecutive court positions. The inspection found the surrounding safeguards already in
place, and one gap:

| Item | State |
| --- | --- |
| Pixel-to-court transform | through the validated homography (D1 last round) |
| Player point | the foot point of the box |
| Invalid court | no distance is produced (verified last round) |
| Tracker-predicted (Kalman coast) frames | excluded from distance; counted separately |
| Long gaps | a step across more than 15 frames is excluded and counted |
| Camera cuts | start a new reference |
| Implausible steps | excluded by the kinematic validity layer in the published records |
| Timestamps | from the video reader; speed uses the real interval |
| **Position noise** | **not handled: every frame's noise is added to the path length** |

Noise only ever adds length. A stationary player accumulates metres, and the far player, whose
court position is noisier, accumulates more.

## 3. What was built

`src/components/movement_smoothing.py`: measurement-aware estimation that keeps the rules
above explicit and adds candidate estimators.

**Sample sources are separate.** `OBSERVED`, `PREDICTED`, `INTERPOLATED`, `INVALID`. Only
observed samples are measurements. The others never contribute distance or speed.

**Segments.** The path is split at a non-observed sample, a non-finite value, a timestamp that
does not increase, and a time gap over 0.5 s. Nothing is integrated across a split; the
skipped time and counts are returned.

**Safeguards, each tested** (`tests/test_movement_smoothing.py`):

| Safeguard | Test |
| --- | --- |
| No physical distance with invalid court calibration: `None`, never 0 | 06 |
| No speed from invalid timestamps | 05 |
| Long gaps are not integrated | 04 |
| Repeated predicted states are not travel | 03 |
| Predicted, interpolated and invalid samples never count | 02 |
| Missing values are missing, not zero or the origin | 06, 07 |
| The source of every sample is tracked; an estimate is marked as an estimate | 09 |
| Irregular frame intervals use the real timestamps | 10 |

**Candidate estimators:** raw sum, moving median, local polynomial fit (Savitzky-Golay on real
timestamps), constant-velocity Kalman smoother (forward-backward), a hold radius (deadband),
and the Kalman smoother followed by a small hold radius.

## 4. Benchmark

`evaluation/movement/smoothing_benchmark.py`. Record:
`evaluation/results/movement_smoothing.json`.

**Paths:** straight, lateral, forward lunge and return, backward recovery, rapid direction
changes, stationary, temporary occlusion (tracker-predicted samples), missing frames,
irregular frame intervals. Peak speed about 5 m/s, acceleration about 8 m/s², 30 fps.

**Noise:** independent Gaussian position error of 0, 5 and 15 cm per axis.

**Protocol.** Parameters were chosen on 10 tuning seeds. Every number below comes from 30
held-out seeds the tuning never saw.

**Acceptance criteria, written before any held-out result existed:**

| | Criterion |
| --- | --- |
| a | moving paths, at every noise level: mean absolute relative distance error at most 10% |
| b | with no noise: no moving path shortened by more than 5% |
| c | rapid direction change: reported peak speed at least 80% of the true peak |
| d | stationary player at 15 cm noise: at most 0.5 m reported per 10 s |

### Round 1

| Method (tuned parameters) | Moving-path error at 0 / 5 / 15 cm | Worst shortening of a clean path | Peak speed ratio on direction change (min-max over noise) | Standing still, 15 cm, per 10 s | a | b | c | d |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Raw sum (the product today) | 0% / **57%** / **267%** | 0% | 1.00-4.62 | **80.3 m** | no | yes | yes | no |
| Median, 9 frames | 0.6% / 4.7% / 18.6% | -2.0% | 1.00-2.79 | 11.1 m | no | yes | yes | no |
| Local polynomial, 21 frames | 0.5% / 1.6% / 7.5% | -0.9% | 1.01-1.18 | 6.7 m | yes | yes | yes | no |
| **Kalman smoother** | 1.0% / **1.4%** / **3.2%** | -0.7% | 1.00-1.04 | 3.2 m | yes | yes | yes | **no** |
| Hold radius 0.4 m | 15.2% / 12.6% / 3.3% | -21.7% | 1.00-3.58 | 0.8 m | no | no | yes | no |

The raw row reproduces the defect: +57% at 5 cm and +267% at 15 cm, and a peak speed up to
4.6 times the truth.

**No method met all four.** The Kalman smoother met a, b and c and failed d.

### Round 2 (declared after round 1; scored on seeds round 1 never used)

One further candidate was added because round 1 pointed at it: the Kalman smoother followed
by a small hold radius. Since it was designed after seeing round 1, it was tuned with an
objective that includes the standing case and scored only on 30 fresh seeds. The four criteria
were not changed.

| Method | Moving-path error at 0 / 5 / 15 cm | Worst shortening of a clean path | Peak speed ratio | Standing still | a | b | c | d |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Kalman smoother + hold radius 0.08 m | 2.4% / 2.3% / 2.6% | **-6.1%** | 0.97-0.98 | **0.20 m** | yes | **no** | yes | yes |
| Kalman smoother (round 1 parameters, same fresh seeds) | 1.0% / 1.4% / 3.5% | -0.8% | 1.00-1.04 | 3.3 m | yes | yes | yes | no |
| Raw sum (same fresh seeds) | 0% / 57% / 266% | 0% | 1.00-4.70 | 80.4 m | no | yes | yes | no |

**Still no method meets all four.** The combined estimator fixes the standing case and then
shortens a clean path by 6.1%, against a 5% limit. The two near-misses fail in opposite
directions. I stopped here: a third round would be tuning the method to the benchmark.

**Per-path detail** (Kalman smoother, held-out, relative distance error):

| Path | Raw at 5 cm | Kalman at 5 cm | Raw at 15 cm | Kalman at 15 cm |
| --- | --- | --- | --- | --- |
| Straight | +44% | +2.3% | +227% | +3.6% |
| Lateral | +33% | +0.3% | +190% | +0.8% |
| Forward lunge | +116% | +4.2% | +448% | +10.6% |
| Backward recovery | +66% | +1.7% | +296% | +4.0% |
| Rapid direction change | +45% | -0.7% | +232% | +0.3% |
| Occlusion | +58% | -0.1% | +282% | +1.2% |
| Missing frames | +41% | +0.6% | +204% | +2.1% |
| Irregular intervals | +52% | +0.5% | +257% | +1.5% |

Position error of the Kalman estimate: about 2.6 cm RMS at 5 cm of noise and 7 cm at 15 cm.

**Motion preservation.** Rapid, physically plausible direction changes keep their peak speed
(ratio 1.00-1.04) and their length. An instantaneous reversal, which no player can make, is
shortened by about 11%: a constant-velocity model cannot follow infinite acceleration. That
limit is pinned in test 12 rather than hidden.

## 5. Why nothing was switched on

1. No candidate met the criteria that were set in advance.
2. The remaining choice is a trade-off the owner should make: the Kalman smoother leaves a
   standing player with about 0.3 m per second of noise-walk at 15 cm; the hold variant removes
   that and under-reports real movement by a few percent.
3. The noise model is synthetic: independent and Gaussian. Real position noise is correlated
   from frame to frame and larger for the far player. A smoother tuned on white noise may do
   worse on real noise, and the parameters here should not be assumed to transfer.
4. Changing the published distance changes numbers on five pages and in many pinned tests. It
   should be done once, on evidence, not twice.

`player_performance.py` was not edited; test 15 asserts that.

## 6. What the dashboard should say meanwhile

Distance and speed are estimates known to be inflated by position noise, by an amount that
has not been measured on real footage. The capability registry of the AI coach now carries
that limit (`ai_coach/capabilities.py`), and a distance comparison between two players is
stated as a measured difference, not a ranking. Marking the cards themselves "experimental"
needs a change in the display services, which hold owner changes: open.

## 7. To finish this

1. Real reference paths: a player walking known distances on court lines, and standing still,
   in first-party footage. Even one session would give the real noise level and its
   correlation. NOT_EVALUATED_NO_ELIGIBLE_DATA until then.
2. An owner decision on the standing-versus-moving trade-off, or a criterion change made
   before looking at new results.
3. Then wire the chosen estimator behind the analytics policy, re-run the benchmark and the
   dashboard value checks, and update the pinned tests in one change.
