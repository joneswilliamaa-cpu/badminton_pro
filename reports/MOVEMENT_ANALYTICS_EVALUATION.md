# Movement and court analytics evaluation

For engineers and the project owner. Date: 2026-11-12.

**Result labels:**

- movement analytics: **SYNTHETIC_ONLY**;
- real movement accuracy: **NOT_EVALUATED_NO_ELIGIBLE_DATA**.

## 1. What was measured

The dashboard's per-player movement figures come from `src/doubles_slots/run.py:resolve`. It
assigns canonical slots and runs the project's `PlayerPerformanceAnalytics`, with kinematic
validation on, over the stored frame records.

**Inputs:** generated records whose player paths are known exactly. They were written to a
temporary folder, never `outputs/analysis`, and compared with what `resolve` reports.

**Paths:** smooth, speed-limited motion up to 4 m/s, 20 s per scenario.

Record: `evaluation/results/history/movement_analytics-20261112T042151Z-d6b501.json`. The
dashboard check additionally confirmed that a full synthetic analysis renders the same distances
on its pages (`DASHBOARD_VALIDATION_REPORT.md`).

## 2. Results

| Scenario | Player | True distance (m) | Reported (m) | Relative error | Mean speed true → reported (m/s) | Peak speed true → reported (m/s) | Samples > 12.42 m/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| exact positions | near | 28.92 | 28.92 | 0.0% | 1.45 → 1.43 | 3.18 → 3.18 | 0 |
| exact positions | far | 36.22 | 36.22 | 0.0% | 1.81 → 1.75 | 3.59 → 3.58 | 0 |
| 10% frames missing | near / far | 37.85 / 40.04 | 37.84 / 40.04 | 0.0% | — | 4.00 → 3.99 / 4.00 → 4.00 | 0 |
| 25 fps source | near / far | 35.21 / 40.27 | 35.21 / 40.27 | 0.0% | 1.76 → 1.72 / 2.02 → 1.95 | — | 0 |
| doubles, exact | 4 players | 29.27–34.56 | identical | 0.0% | within 0.04 | within 0.01 | 0 |
| **5 cm position jitter** | near | 43.09 | 67.12 | **+56%** | 2.16 → 2.37 | 4.00 → 6.00 | 0 |
| **5 cm position jitter** | far | 25.82 | 62.29 | **+141%** | 1.29 → 2.20 | 2.67 → 5.65 | 0 |
| **15 cm position jitter** | near | 42.88 | 134.01 | **+212%** | 2.15 → 5.40 | 4.00 → 11.79 | 71 |
| **15 cm position jitter** | far | 30.61 | 123.27 | **+303%** | 1.53 → 4.84 | 3.20 → 11.74 | 80 |
| invalid court on every frame | — | — | no player record, no distance | invariant met | — | — | — |

**Units, frame rate and missing frames are handled correctly.**

- Distances are exact on clean positions.
- The resolver detects 25 fps from timestamps.
- Gaps are not bridged into false steps.

Reported mean speed is slightly below the true mean (about 2–3%) while distance is exact. The
cause was not investigated in this round: it is probably a difference in which samples the speed
statistic averages over.

**Correctness invariant: met.** An invalid court produces no physical distance or speed.

## 3. Finding: position noise is integrated into distance

There is no smoothing of court coordinates.

- **Effect:** any frame-to-frame jitter of the foot point or homography is added to the distance
  travelled.
- **Magnitude:** 5 cm of jitter inflates distance by 56–141%; 15 cm, by 212–303%. Speeds rise
  accordingly.
- **Plausibility counting:** the analytics counts speed samples above the human sprint record
  (12.42 m/s) but does not remove them. That is deliberate: "count, never filter".
- **Is that jitter real?** Earlier real-footage analyses reported peak speeds of 46 m/s, which is
  consistent with jitter at least this large.

Reported distances on real footage are therefore very likely **overstated**, by an unknown factor
until a real reference exists.

**Fix:** a smoother, or a minimum-displacement rule, whose parameters are fitted and validated
against independent real reference paths. Fitting it on synthetic noise would manufacture
agreement, so no change was made.

## 4. Not evaluated

| Item | What is needed |
| --- | --- |
| Distance, speed and zone accuracy on real players | an independent positional reference: motion capture, or measured court marks with a timed path |
| Recovery position, front/mid/back coverage on real play | the same reference |
| Doubles movement on real play | the same reference, plus correct slots, which partner swaps break (`PLAYER_TRACKING_EVALUATION.md`) |
