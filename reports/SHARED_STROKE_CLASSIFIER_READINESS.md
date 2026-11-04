# Shared stroke classifier (singles + doubles): readiness

**Date:** 2026-10-12.

**Status:**

- **interface `DEFINED`** (`shared_stroke_classifier_io/1`, `src/stroke_doubles/shared_interface.py`);
- **classifier `NOT_READY`**;
- **training `BLOCKED`**;
- **production `BLOCKED`**.

**The only implementation is `NullStrokeClassifier`.** It returns `NO_VERIFIED_MODEL`, with no class and no score, for every valid input. Nothing was trained, and no prediction is produced or simulated.

**Evidence legend:**

- **V**: verified in this repository (code / tests);
- **D**: documented elsewhere in the project;
- **A**: a design proposal, not built;
- **Q**: unresolved.

## 1. The input (`shared_stroke_classifier_input/1`)

**Built by:** `build_input(event, frames, video, half_window_frames, pipeline=None)`, from one `doubles_stroke_event/3` record and that run's frame records. Every part comes from an existing component (V).

| field | content | source |
|---|---|---|
| `contact_window` | `first`, `last` (inclusive), `hit_frame`, `hit_timestamp_ms`, `clipped` | `player_evidence.window`: hit ± `half_window_frames` (**declared by the caller, no default**), clipped to the camera shot's contiguous run |
| `candidate_hitter` | `track_id` (or null), `status` (`candidate` / `unknown_hitter`), `score` + `score_type: UNCALIBRATED_RULE_SCORE` | the event (`doubles_attribution`) |
| `players` (≤ 4) | per player: `track_id`; COCO-17 `keypoints` with their `keypoint_frames`; `visibility` per window frame (`OBSERVED` / `PREDICTED` / `MISSING`); `court_xy` per frame; `flags` | `pipeline.player_sequence` (that track id only, never another) + `player_evidence.window` |
| `players_over_capacity` | more than four plausible tracks in the window | `player_evidence.window` |
| `shuttle` | one point per window frame: `status` (OBSERVED / INTERPOLATED / PREDICTED / MISSING / REJECTED_*), x, y, confidence, `evidence` (true only when OBSERVED) | `shuttle_trajectory` via `production_layers.Context` |
| `court` | `available`, `status` | the per-shot court plan |
| `match_format` | SINGLES / DOUBLES / UNKNOWN_FORMAT | the video context |
| `versions` | io, player_evidence, trajectory | — |

**Validation:** `validate_input` refuses:

- a window that does not contain the hit frame;
- more than four players;
- non-unique or non-integer track ids;
- a visibility mask of the wrong length or vocabulary;
- keypoints without frames;
- a SINGLES input with more than two players;
- a candidate hitter who is not among the players;
- shuttle points that do not cover the window.

## 2. The output (`shared_stroke_classifier_output/1`)

| field | rule (enforced by `validate_output`; `make_output` refuses an invalid record) |
|---|---|
| `stroke_class` | nullable. A string only when `event_status = PREDICTED_UNVALIDATED`; otherwise null |
| `stroke_confidence` | nullable, in [0, 1]; null whenever `stroke_class` is null; typed `uncalibrated` |
| `taxonomy`, `model_id`, `model_version` | required for a prediction |
| `hitter_id` | `track:<id>` or `unknown`. **Never** a dataset letter (A–D), near / far or a person |
| `hitter_confidence` | nullable, in [0, 1]; null when `hitter_id` is `unknown` |
| `event_status` | `NO_VERIFIED_MODEL` · `INSUFFICIENT_INPUT` · `UNSUPPORTED_FORMAT` · `ABSTAINED` · `PREDICTED_UNVALIDATED` · `ERROR`. There is no "validated" status |
| `validated` | always `false` |
| `schema`, `schema_version`, `reasons` | — |

**JSON round-trip:** `to_json` (sorted keys; NaN refused) and `from_json` (validates on load).

**`StrokeClassifier` Protocol:** `model_id`, `model_version`, `classify(input) → output`.

**`NullStrokeClassifier`:**

- returns `INSUFFICIENT_INPUT` for an invalid input;
- returns `UNSUPPORTED_FORMAT` for UNKNOWN_FORMAT (fail closed);
- otherwise returns `NO_VERIFIED_MODEL`, with the reason `NO_VERIFIED_{SINGLES|DOUBLES}_STROKE_MODEL`;
- passes the input's candidate hitter through as `track:<id>`, with **no** confidence: the rule score is not a probability.

**Relation to `doubles_stroke_event/3`:** the event contract is unchanged. A future backend that implements the Protocol would be wrapped by the doubles pipeline's existing `classify_stroke`, whose statuses (`classified`, `unknown_stroke`, …) remain the event's vocabulary.

## 3. Architecture candidate (A, documented only, not built)

1. **Temporal pose encoder per player** (shared weights). COCO-17 coordinates normalised to the player's box, plus the visibility mask as an input channel, so a missing frame is never a zero pose.
2. **Optional video encoder.** Crops around each player and the shuttle; off unless video rights allow it.
3. **Shuttle and court tokens.** OBSERVED points only as evidence, interpolated points flagged. Court positions only where the shot's court is validated.
4. **Player-conditioned fusion.** Each player token attends to the shuttle and to the other players. The candidate hitter is marked, never assumed.
5. **Separate heads:**
   - a **hitter head** over the ≤ 4 track tokens + `unknown`;
   - a **stroke head** over a declared taxonomy + abstain.
6. **Abstention on both heads**, with owner-set thresholds chosen on calibration data that is never the test set.
7. **Singles = the same model with two tokens** and a mask. Singles and doubles metrics are reported separately (`metrics.py`).

## 4. Why it is not ready, and what resolves each blocker

| # | blocker | evidence that resolves it |
|---|---|---|
| 1 | no labelled doubles events with hitter **and** stroke under this project's protocol (S² has them, but no video and no licence; BFMD doubles has neither label) | first-party, consented, rights-cleared doubles footage labelled under the two-pass blind protocol: a hitter box + a stroke per event (`FOUR_PLAYER_STROKE_TRAINING_PLAN.md`) |
| 2 | no verified checkpoint for any candidate (BST singles-only and unverified; TemPose / BSDPose: no weights; kwyoke: hit / side only, no licence) | a checkpoint with a recorded hash, licence and provenance, trained on eligible data |
| 3 | no owner taxonomy for doubles strokes (S² 15, BFMD 12, FineBadminton 11, production 9) | an owner-approved label policy; labels stay verbatim until then |
| 4 | no acceptance criteria: `config/doubles_stroke_acceptance_criteria.json` is PROPOSED, all values null | the owner's values |
| 5 | hit events are unvalidated (contact detector: precision 0.73 / recall 0.56 on unseen doubles, earlier finding); attribution coverage is low | validated hit and hitter evaluation on independent matches |
| 6 | no independent-match evaluation set | a frozen, split-by-match and by player-group set, with rights and consent references |

## 5. Readiness checklist

| item | state |
|---|---|
| input / output schema, validators, round-trip | **done** (V: tests 10, 11, 14) |
| per-player independence (no other track's pose taken in) | **done**: reuses `player_sequence` (V: test 09; doubles test 06) |
| missing pose / occlusion / predicted boxes represented, not hidden | **done** (V: test 09) |
| singles / doubles / unknown format handling | **done**: UNKNOWN fails closed (V: test 10) |
| a model | **none** |
| training data | **none eligible** |
| evaluation | **NOT_EVALUATED** |
| production wiring | **none**: nothing outside `src/stroke_doubles` and this test imports the module (V: test 16) |

## 6. Tests

See `FOUR_PLAYER_EVENT_ADAPTER_IMPLEMENTATION.md` §6–§8.
