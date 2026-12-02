# Stroke classification evaluation

For engineers and the project owner. Date: 2026-11-12. Result label:
**NOT_EVALUATED_NO_ELIGIBLE_DATA** for accuracy.

The model stays **REPLACEMENT_REQUIRED** and commercially blocked (BFMD provenance). Its
checkpoint was not changed.

## 1. Why there is no accuracy figure

Every labelled stroke corpus in the repository is either broadcast-derived or research-only:

- BFMD, ShuttleSet, FineBadminton and FineBadminton-20K are RESTRICTED_BROADCAST;
- VideoBadminton is RESEARCH_ONLY.

The first-party set is empty: 0 consented recordings and 0 approved labels. None was opened.

Per-class precision, recall, F1, support, the confusion matrix, macro and weighted F1, balanced
accuracy and calibration are therefore all **not measured**. The metric code exists and is tested
(`evaluation/metrics/classification_metrics.py`).

## 2. What was verified on the served model

Sources:

- `evaluation/results/history/stroke_classification-20261112T040058Z-e003f0.json`;
- `ModelBundle().load()`, the loader the dashboard uses.

| Property | Verified value |
| --- | --- |
| Checkpoint | `outputs/stroke_models/BFMD_offline_tcn.pt`; SHA-256 matches the registry |
| Taxonomy (12 source classes) | block, clear, drive, drop, flick_serve, lift, net_kill, net_shot, press, push, serve, smash; no unified label is emitted |
| Window | offline, 31 frames, receptive field 29; **not causal-safe** (reads ~15 frames after the contact) |
| Online (causal) checkpoint | **refused at load**: fitted with `pre_frames=30`, this build uses 15. This is the cause of the pre-existing failure `test_stroke_inference::test_the_online_checkpoint_is_causal_safe` |
| Confidence | uncalibrated; a 0.5 dashboard threshold marks lower scores UNKNOWN_LOW_CONFIDENCE |
| Duplicate suppression | inherited from the contact events (NMS 6 frames); one stroke per contact |
| Singles hitter attribution | the court half of the contact (PLAYER_01 / PLAYER_02 are halves, not people) |
| Doubles hitter attribution | **not supported**: a half, never which partner |
| Player-specific classification | **not supported** |
| Four-player stroke classification | not functional; its slot is untrained |

## 3. Behaviour on generated rallies (SYNTHETIC_ONLY)

On the 87 contact events of the contact benchmark, the stroke model returned:

| Label | Count |
| --- | --- |
| UNKNOWN_LOW_CONFIDENCE | 55 |
| flick_serve | 23 |
| drop | 6 |
| block | 3 |

**Mid-rally contacts are labelled `flick_serve`** (confidence up to 0.77). Generated pose is far
from the training domain, so this says nothing about real accuracy. It does show that no rule stops
a serve label in the middle of a rally.

## 4. Online versus offline

**Production uses offline inference only.** That is acceptable for post-match analysis, which is
how the dashboard uses it: the result is computed at display time from stored records. It is
unusable for live feedback.

**Making causal inference available** needs either a compatible online checkpoint (`pre_frames=15`)
or a build that accepts 30. Either is a retraining or configuration decision for the owner.
Nothing was trained.

## 5. Data requirement

At least 50 two-annotator labels per class, under the approved taxonomy, on cleared first-party
footage. Players need consent records, and the split must be by match.
