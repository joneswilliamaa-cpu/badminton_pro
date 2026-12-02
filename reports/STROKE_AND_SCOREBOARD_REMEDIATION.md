# Stroke and scoreboard gaps (O6, O13, O14, O16)

For engineers and the project owner. Date: 2026-11-13. Phase B7.

**This phase is an investigation.** No stroke or scoreboard code was changed, no model was
retrained, and no checkpoint, hash or threshold was touched.

## 1. Outcome

| Item | Finding | Fixed this round |
| --- | --- | --- |
| O6 online stroke checkpoint | cause identified: a temporal-window mismatch | no: needs retraining or an owner decision |
| O13 mid-rally contacts labelled as serves | confirmed as model behaviour on synthetic input | no: needs retraining and real labels |
| O14 coach coverage | routing gaps fixed | partly: `AI_COACH_REMEDIATION.md` |
| O16 manual scoreboard set-up | reviewed; behaviour is as designed | no: locating the scoreboard automatically is a feature gap |

## 2. O6: the online checkpoint

**What fails.** `src/tests/test_stroke_inference.py::test_the_online_checkpoint_is_causal_safe`
is one of the four baseline failures. Loading `outputs/stroke_models/BFMD_online_tcn.pt`
raises:

> was fitted with pre_frames=30 but this build uses 15. The temporal window is part of the
> feature domain.

**Cause.** The online checkpoint was trained on windows of 30 frames before the contact. The
feature builder in this build produces 15. The loader compares the two and refuses, correctly:
feeding a 15-frame window to a model fitted on 30 would silently produce wrong labels.

**What "online" means here.** The served model is the offline one: its window includes frames
after the contact, so it cannot classify a stroke as it happens. The online checkpoint uses
only past frames. It is the only causal stroke model in the repository, and it does not load.

**What can and cannot be done.**

| Option | Possible now? |
| --- | --- |
| Feed the online checkpoint a 30-frame window | no: the feature builder (`src/stroke/feature_builder.py`) is hash-pinned, and the window length is part of its contract |
| Retrain the online model at 15 frames | no: retraining is out of scope, and the training data is licence-blocked |
| Serve the offline model as if it were causal | **refused by the loader**, and must stay refused (`test_serving_an_offline_model_causally_is_refused` passes) |
| Leave it unloadable and state so | yes: this is the current state |

There is no schema or integration defect to fix around it: the loader's refusal is the
correct behaviour, and the failing test is failing for a true reason. It stays a baseline
failure. Live (as-it-happens) stroke classification is **NOT_IMPLEMENTED**.

## 3. O13: serves versus mid-rally contacts

**Evidence.** On the synthetic rallies of the contact benchmark, the stroke model labels many
mid-rally contacts with a serve class (`stroke_label_distribution` in the contact benchmark
record, last round).

**Why this is not a code defect.** The stroke classifier has no rally-position input: it sees
pose, shuttle and court features in a window around the contact. Whether a contact is the
first of a rally is known to the rally segmenter, not to the classifier. On generated input,
whose figures and shuttle paths are unlike its training data, its class choices are not
informative about real play.

**A possible guard, not implemented.** A serve is the first contact of a rally by definition.
The dashboard could refuse a serve label on any contact that is not first in its canonical
rally, and show "unknown" instead. That would be a rule layered on the model, changing what
the product displays, in the hash-pinned service. It also depends on rally boundaries whose
accuracy is unmeasured, and the first contact of a rally is exactly the one the detector
misses most (28 of 30 rallies last round). It is recorded as a proposal.

**Validation.** No eligible stroke labels exist: real-world stroke accuracy, including serve
versus rally, is NOT_EVALUATED_NO_ELIGIBLE_DATA. The annotation guideline now defines a serve
contact and a rally start so that this can be measured (`docs/data_collection/`).

## 4. O16 and the scoreboard

This section restates what last round's scoreboard evaluation established
(`SCOREBOARD_OCR_EVALUATION.md`) and adds this round's one change, the rally source. The
scoreboard code was not re-audited line by line this round, and none of it was changed. The
edge-crop fix from last round (D2) is intact: its 3 tests and the 15 existing scoreboard tests
are in the regression.

| Check | Finding |
| --- | --- |
| Manual set-up | the user draws the score rows and types the row labels on the AI Lab page. There is no automatic scoreboard locator. A wrong calibration gives UNCERTAIN or UNREADABLE readings, not wrong scores (D2) |
| Player or team association | the user assigns each scoreboard row a label. Nothing links a row to a tracked player automatically, and nothing should without evidence |
| Score history | readings are stored per analysis with their state; only READ samples settle a point |
| Set (game) transitions | derived from the score sequence; verified on synthetic boards last round, including a board shown for 10 frames at game end |
| Missing scoreboard | pages show their empty state; no score is invented |
| Rally winner | taken from a score change aligned to a rally, never from the rally itself, and only when the score was READ. With no scoreboard the winner is "not measured". The canonical rally record's `winner_player_id` is always empty |
| Rally source for alignment | Points, Film Room and Reports now align scores to the canonical rally set, so the three agree with the other pages |

**Gap (O16).** Finding the scoreboard in the frame automatically is not implemented, so every
new camera layout needs manual set-up. That is a feature, not a defect, and needs real
broadcast-style frames with a scoreboard that the project is permitted to use.

**Coach scope.** The coach does not answer scoreboard questions; it refuses and points to the
Points page. Adding that would need a scoreboard fact builder (`AI_COACH_REMEDIATION.md`).

## 5. What would move these

| Item | Needs |
| --- | --- |
| A causal stroke model | eligible labelled strokes, then training at the build's window length |
| Serve versus rally accuracy | eligible labelled contacts and rally starts |
| A serve-position guard | an owner decision, and an edit to the pinned service |
| Scoreboard locator | eligible frames with scoreboards |
