# Four-player stroke research inference: pose, racket and shuttle

**Version:** 1 (2026-10-22). **Status:** `RESEARCH_DISABLED` (`config/four_player_stroke_research.json`, `enabled: false`). **Validated:** no.

This report describes **implemented inference, not validated accuracy.** The component runs and its behaviour is tested on synthetic data. How often its answers are right is **unknown**: no eligible ground truth exists to measure it (section 9).

- No restricted video was opened, decoded or read. No label file was read.
- No model was trained or loaded. No training dataset was exported.
- No rights, consent, approval, permission, taxonomy or checkpoint record changed. No protected file changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged (section 11).

## 1. Summary

| question | answer |
|---|---|
| What was built? | A research component that takes perception records plus existing contact events, and returns three separate predictions per contact: **contact**, **hitter** and **stroke**. Each can be `UNKNOWN` or `ABSTAIN`. |
| What does it reuse? | `DoublesStrokePipeline` (court plan per camera shot, timeline, observed shuttle trajectory, hit anchors) and `doubles_attribution`, both unchanged. No detector was added and no model was retrained. |
| What does the baseline predict? | A label from the **draft** seven-label taxonomy, only when exactly one label fits and nothing else is left open. Otherwise it abstains with the reason. |
| Is any output a probability? | No. The stroke `support` is the fraction of satisfied rule conditions (`calibrated: false`, `is_probability: false`). |
| Is accuracy measured? | No. Every metric is `NOT_EVALUATED` (section 9). |
| Is production affected? | No. Nothing outside the component's own test imports it. The flag is off, and turning it on changes no route. |

## 2. What the existing pipeline actually provides

The figures in the last column come from **earlier project rounds** (named in brackets). They were not re-measured here: every real video the project holds is rights-blocked, so this round ran nothing on records derived from real footage.

| evidence | source in the records | what the component can measure | what it cannot | known quality (earlier rounds) |
|---|---|---|---|---|
| pose | `players[].pose.keypoints`: ViTPose COCO-17, pixel coordinates, per-keypoint confidence | wrist height relative to the shoulders, elbow angle, arm elevation, trunk lean, wrist speed (all in hitter box heights) | which hand holds the racket: left/right labels are not trusted, so features are side-agnostic | AP 0.645, PCK@0.10 0.855 on the frozen test; wrists weakest; about 13% of poses mirrored [pose accuracy validation] |
| player tracking | `local_track_id`, `bbox`, `provenance` (`detected` or `predicted`), `foot_image_xy` | the hitter's own rows, box height (the scale unit), feet movement, track breaks | who the person is: ids are tracker numbers. A `predicted` box has no measured pose | identity across cuts and crossings is not solved [persistent identity rounds] |
| court | per-camera-shot court plan (`court_policy`), unit court | feet half (FAR/NEAR), depth from the net, lateral position | anything without a validated court for that shot (`UNAVAILABLE`); the net is the unit-court midline, not measured | 22 of 43 dev doubles camera shots had no reliable court [doubles contact round] |
| racket | `rackets[]`: `{bbox, confidence}`, no NMS, no track id | a per-frame link to the hitter's visible wrist (`LINKED` / `AMBIGUOUS` / `MISSING`), racket position relative to the wrist, speed, acceleration | **orientation** (an axis-aligned box has none); which racket a player owns. The production racket-association layer is disabled, so its field is absent | association precision 0.733, recall 0.579 on a broader revalidation [racket association] |
| shuttle | `shuttle` (RF-DETR) through `shuttle_trajectory`: `OBSERVED` points only | approach and departure image speed, turn at the contact, rejected outliers, fragment breaks | 3D speed or height: image speed mixes height and depth (perspective). The airborne shuttle is never projected onto the court | recall about 0.68, and 65% of misses are no detector response at all [shuttle recall ceiling] |
| contact | existing contact events (served detector), never re-detected | the anchor frame and time, checked against the shuttle's observed turn | a validated contact | P 0.73, R 0.56 on unseen doubles, 14.8 false contacts per minute [contact/stroke increment] |
| hitter | `doubles_attribution`, unchanged | `TRACK` or `UNKNOWN` with reasons, up to four players per window | accuracy: no doubles label names the hitting person | coverage about 7% (10 of 139 dev doubles contacts) [doubles contact round] |
| rally | `experimental_analytics.rally` (rally segmentation) | serve context: TRUE / FALSE / UNKNOWN | a validated rally start | all rally boundaries `NOT_VALIDATED` [rally segmentation] |
| time | record `timestamp_seconds` through the analysis timeline | intervals in seconds; frames divided by fps only as a labelled fallback | — | variable-frame-rate traps documented [contact evidence diagnostics] |

## 3. What was built

| file | role |
|---|---|
| `src/stroke_doubles/research_features.py` | one feature record per hit: about 40 typed signals, a hitter track-continuity check, the per-frame racket link, and the model-ready tensor |
| `src/stroke_doubles/research_rules.py` | the interpretable baseline: contact check, hitter prediction, stroke rules, uncertainty |
| `src/stroke_doubles/research_inference.py` | the orchestrator behind the flag: input audit, serve context, evaluation interface |
| `config/four_player_stroke_research.json` | the flag (`enabled: false`), the label list and every threshold |
| `tests/test_four_player_stroke_research.py` | 18 synthetic tests |

**Flow for one video:**
1. If the flag is off, return `DISABLED` without reading the input.
2. Validate the video context (fps, size, match format; an unestablished format fails closed).
3. Audit frame indices and timestamps.
4. Build the contact page's own context: court plan, timeline, observed trajectory. No video path is passed, so no video is opened.
5. Take hit anchors from the existing contact events, de-duplicated within the project's event tolerance.
6. For each hit: attribute the hitter (`doubles_attribution`), extract features, then predict the contact, the hitter and the stroke separately.

## 4. Signals

Every signal carries a state.

| state | meaning |
|---|---|
| `MEASURED` | computed from observed inputs |
| `MISSING` | looked for and absent (no detection, an invisible keypoint, no hitter) |
| `AMBIGUOUS` | present but not singular (two rackets in reach, an implausible speed) |
| `UNAVAILABLE` | this pipeline cannot measure it (racket orientation; court position without a validated court) |

A signal that is not `MEASURED` has `value: null` and a reason. A missing racket or shuttle never becomes a zero, a default or an interpolation.

| group | signals |
|---|---|
| pose | frame offset, visible keypoints, striking wrist height, highest wrist height, elbow angle, arm elevation, trunk lean, peak wrist speed and its timing, striking wrist vertical velocity |
| court and feet | half, depth from net, lateral x, feet speed before contact |
| racket | link at contact, head offset from the wrist, raw detector confidence (`calibrated: false`), linked / ambiguous / missing frame counts, peak speed, speed at contact, peak acceleration, orientation (`UNAVAILABLE`) |
| shuttle | status at contact, observed frames before and after, approach and departure speed (px/s and box heights/s), direction change, departure image direction (reported, not used), largest turn near contact, rejected outliers, fragment break |
| contact | source status, time, time disagreement with the event, racket-to-shuttle distance (same frame, observed shuttle only), wrist-to-shuttle reach |

**The striking wrist** is the visible wrist nearest the observed shuttle at the attribution's evidence frame. Without an observed shuttle there, it is "not identified", never assumed.

**The racket link** requires all of the following, or the frame is `MISSING` or `AMBIGUOUS` with the reason:
- a visible hitter wrist;
- a racket centre within 0.6 hitter box heights of it;
- no other player's visible wrist nearer to that racket;
- a 0.15 box-height margin over any second racket in reach.

Overlapping boxes count as one racket, because the detector has no NMS.

**The hitter's track** is checked for a possible switch:
- two rows with the same id in one frame;
- a box jump of more than half its height between frames.

Evidence is never joined across a break. A break within 2 frames of the contact makes the hitter `UNCERTAIN`.

## 5. What the baseline predicts

### Contact

The contact is the existing event's frame and time, never moved, added or removed. The observed shuttle checks it:

| trajectory support | condition |
|---|---|
| `SUPPORTED` | observed points on both sides turn at least 45° |
| `CONTRADICTED` | observed points on both sides, no such turn |
| `UNCERTAIN` | too few observed points to tell |

A served (unverified) contact is always `uncertain: true`. `validated` is always false.

### Hitter

`doubles_attribution`'s answer:
- `CANDIDATE`: a track was attributed and the track is continuous at the contact;
- `UNCERTAIN`: a track was attributed, but its track breaks near the contact;
- `UNKNOWN`: no track was attributed, with the rule's reasons.

### Stroke

Each signal becomes a band. The bands below are declared, untuned and unvalidated.

| band | values | thresholds |
|---|---|---|
| contact height | OVERHEAD / MID / UNDERHAND | striking wrist ≥ 0.10 box heights above the shoulders / between / ≤ 0.25 below |
| depth | FRONT / MID / REAR | ≤ 0.33 / between / ≥ 0.66 of the half |
| shuttle speed | SLOW / MEDIUM / FAST | ≤ 6 / between / ≥ 15 box heights per second (image speed) |
| swing | GENTLE / VIGOROUS | peak wrist speed below / at least 4 box heights per second |
| racket head | ABOVE / LEVEL / BELOW | head at least 0.05 box heights above / within / below the wrist (`LINKED` frames only) |
| feet | STATIONARY / MOVING | mean feet speed before the contact at most / above 0.5 box heights per second |

Each label is a list of conditions on those bands:

| label | required | constraint (if measurable) | support only |
|---|---|---|---|
| smash | OVERHEAD, FAST | depth MID or REAR | VIGOROUS swing, racket head ABOVE |
| clear | OVERHEAD, MEDIUM or FAST | depth MID or REAR | racket head ABOVE |
| drop | OVERHEAD, SLOW or MEDIUM | depth MID or REAR | racket head ABOVE |
| drive | MID height, MEDIUM or FAST | — | VIGOROUS swing |
| net_shot | MID or UNDERHAND, depth FRONT, SLOW | — | GENTLE swing |
| lift | UNDERHAND, MEDIUM or FAST | depth FRONT or MID | racket head BELOW |
| serve | serve context TRUE, MID or UNDERHAND | depth FRONT or MID | STATIONARY feet |

**How a label is decided:**

| verdict | when |
|---|---|
| EXCLUDED | an evaluable required or constraint condition fails |
| UNDECIDED | not excluded, but a required condition cannot be evaluated |
| CANDIDATE | every required condition holds |

| outcome | result |
|---|---|
| one candidate and nothing undecided | `CLASSIFIED` |
| a candidate plus any other candidate or undecided label | `ABSTAIN: AMBIGUOUS`, listing them |
| no candidate, something undecided | `ABSTAIN: INSUFFICIENT_EVIDENCE`, naming the missing signals |
| everything excluded | `ABSTAIN: NO_RULE_MATCHED` (the stroke may be outside the draft taxonomy) |

The stroke abstains before any rule runs on:
- `HITTER_UNKNOWN`;
- `HITTER_TRACK_DISCONTINUOUS_AT_CONTACT`;
- `FRAME_INDEX_ERROR_IN_WINDOW`;
- `NO_EVIDENCE_WINDOW`;
- `CONTACT_CONTRADICTED_BY_TRAJECTORY` (configurable).

**Serve gating is symmetric:**

| serve context | effect |
|---|---|
| TRUE | only `serve` is scored |
| FALSE | `serve` is excluded |
| UNKNOWN | `serve` is never asserted and never silently excluded, so a mid or underhand candidate abstains as ambiguous with `serve` |

Serve context is derived from rally candidates (`NOT_VALIDATED`):
- **TRUE:** the first contact of a rally candidate, within 2 s of an observed start that is not a run start.
- **FALSE:** a trajectory-supported contact of the same rally candidate came at most 3 s earlier.
- **UNKNOWN:** everything else.

**Uncertainty** is reported as a list of sources, never as a number. Examples:
- `THRESHOLDS_DECLARED_NOT_FITTED`;
- `SHUTTLE_IMAGE_SPEED_PERSPECTIVE_CONFOUNDED`;
- `RACKET_LINK_NOT_VALIDATED`;
- `RALLY_SEGMENTATION_NOT_VALIDATED`;
- `NET_POSITION_IS_THE_COURT_MIDLINE`;
- `CONTACT_UNCERTAIN:<support>`.

**Every event also carries:**
- the supporting signals of each prediction;
- every signal that was not measured, with its reason;
- the feature and rule configuration fingerprints;
- the versions of every reused layer.

## 6. Cases that remain ambiguous

These are limits of the evidence, not bugs.

| case | why | baseline result |
|---|---|---|
| smash vs clear | both are overhead and can look FAST in image space; height and depth are mixed by perspective | `AMBIGUOUS` |
| clear vs drop at medium image speed | the speed bands overlap on purpose | `AMBIGUOUS` |
| any mid or underhand stroke without serve context | it could be a serve | `AMBIGUOUS` with `serve` |
| net shot without a validated court | depth is required and unavailable | `INSUFFICIENT_EVIDENCE` |
| front-court overhead fast (a net kill?), rear-court underhand, push, block | not in the draft taxonomy, or excluded by a constraint | `NO_RULE_MATCHED` |
| hidden striking wrist, partner overlap at contact, cold tracker | the attribution refuses | `HITTER_UNKNOWN` |
| track switch near the contact | identity at the contact is not singular | `HITTER_TRACK_DISCONTINUOUS_AT_CONTACT` |
| shuttle unseen after the contact | no departure speed | `INSUFFICIENT_EVIDENCE` |
| duplicate frame index or a backwards timestamp in the window | the evidence cannot be placed in time | `FRAME_INDEX_ERROR_IN_WINDOW` |

## 7. Semantics verified before building

| item | verified fact | how the component respects it |
|---|---|---|
| coordinates | boxes, keypoints, rackets and shuttle are source-video pixels; the court is a unit rectangle (y = 0 far baseline, 1 near baseline) | lengths divided by the hitter's median box height; court used only through a validated shot court; the shuttle and racket are never projected onto the court |
| timestamps | presentation times from the analysis timeline (record timestamps here, since no video is passed) | intervals in seconds; frames over fps only as a labelled fallback (`SOME_INTERVALS_FROM_FRAMES_OVER_FPS`) |
| frame indices | 0-based presentation order; runs split at cuts and gaps | windows clipped to the contact's run; duplicates, negatives, non-integers and backwards timestamps reported, never repaired |
| track ids | local tracker numbers, not persons; `predicted` boxes carry no measured pose | ids carried unchanged (`LOCAL_TRACKER_ID_NOT_A_PERSON`); another id never joined in; predicted rows yield no keypoints |
| missing detections | no racket, no shuttle, an invisible keypoint | `MISSING` with the reason; value `null` |
| confidence | racket and shuttle scores are raw detector outputs; the attribution score is an uncalibrated rule score | reported as `raw_detector_score` with `calibrated: false`; never thresholded by default; never called a probability |

## 8. Model-ready interface

- `temporal_tensor` lays each hit's window out as a fixed grid of T × C values: T = 31 frames at 30 fps, C = 60 channels (`TEMPORAL_INPUT_SPEC`).
- The channels are: relative time, hitter presence and scale, 17 keypoints (x, y, confidence) relative to the hitter's box, racket position, shuttle position and feet on the court.
- Missing values are `null` (NaN in `as_arrays`) with a 0/1 mask. They are never zero-filled.
- The grid is off by default (`include_tensor: false`).
- `ResearchTemporalModel` is the TCN-or-equivalent slot. It holds no weights and contains no fitting code. `predict` returns `MODEL_NOT_AVAILABLE` and `training_status` returns `TRAINING_BLOCKED`.

Training would need labels that meet all of the following, and none exists:
- footage that passes the rights gate for training;
- participant consent;
- blind two-pass adjudicated labels;
- no AI or reference suggestions shown while labelling;
- an owner-approved taxonomy;
- labels independent of this baseline.

## 9. Evaluation: why performance is not measurable

`research_inference.evaluate` keeps three quantities apart:
- **contact accuracy:** matching within the project's 5-frame tolerance at 30 fps, through `metrics.event_metrics`;
- **four-player hitter attribution:** by tracker id resolved from a drawn person box, never by dataset letter;
- **stroke classification:** per class, through `classification_metrics`.

Each is `NOT_EVALUATED` with reasons unless **all** of the following hold:
- the ground truth uses schema `four_player_stroke_ground_truth/1` and is for the same video;
- it was labelled blind in two passes and adjudicated;
- it is declared independent of this baseline;
- a caller-supplied rights check passes for the video's sha256 (no check supplied means `RIGHTS_NOT_VERIFIED`);
- each item has origin `MANUAL`, is adjudicated (`CONFIRMED_AGREEMENT` or `RESOLVED`), and was labelled with no suggestions visible;
- no item names a reference dataset or a suggested label (BFMD, ShuttleSet, S², FineBadminton, `REFERENCE_SUGGESTED`, `AI_PROPOSED` and so on);
- for strokes only, the taxonomy is owner-approved. The draft is not.

**Today every metric is `NOT_EVALUATED: NO_ELIGIBLE_GROUND_TRUTH`.** Every real video is rights-blocked. No adjudicated four-player labels exist. The taxonomy is a draft. The project's contact `FINAL_TEST` is already consumed. Test 13 shows on synthetic data that the plumbing would compute the metrics. That is not a performance result.

## 10. Tests and checks

Every test below is synthetic or structural. None measures stroke recognition.

| check | result |
|---|---|
| `tests/test_four_player_stroke_research.py` | **18 passed, 0 failed** |
| related modules, run on their own before the regression | `test_doubles_stroke_classification` 35/35, `test_bst_stroke_classifier` 36/36, `test_four_player_stroke_adapter` 16/16, `test_four_player_event_adapter` 17/17, `test_four_player_training_readiness` 15/15 |
| mutation check (in memory, 51 mutants over the three modules) | **51 killed, 0 survived**. The first pass killed 45 of 50; the 5 survivors exposed test gaps, which new assertions closed |
| full regression `research13_RUN_20261022T140237` (`scripts/contact_stroke_tests.py run`) | 67 of 67 modules, **3,079 passed, 4 failed**. The 4 are the same pre-existing baseline failures as the previous record; 0 new failures |
| record check | `VALID_PASS`; release gate on this record `INTEGRATED_DISABLED`; `CURRENT_RUN` moved from `rights12_RUN_20261021T202041` |

**What the 18 tests cover:**

| # | area | what is checked |
|---|---|---|
| 1 | disabled by default | the shipped flag is off; a disabled run reads nothing; 12 bad configs fail closed; an invalid video or an unestablished match format is refused |
| 2 | feature extraction | a clean four-player hit: every signal value checked against the synthetic geometry; a far-court hitter too |
| 3 | baseline outputs | drop classified; smash/clear ambiguous; net shot ambiguous with serve; a front-court overhead matches no rule |
| 4 | missing detections | no racket (decision unchanged, one fewer evaluable condition); no shuttle; shuttle before contact only; every-other-frame detections (gaps never counted); Kalman-predicted boxes; no pose |
| 5 | occlusion | hidden wrists, hidden shoulders, hidden elbow, partner overlap at contact |
| 6 | frame-index errors | duplicated index in and out of the window; non-integer and negative indices; backwards timestamp; contact frame absent; a camera cut clipping the window; a non-integer anchor |
| 7 | player-ID switches | box jump at the contact (hitter `UNCERTAIN`, stroke abstains); jump far from it (evidence limited); a new tracker id after the contact (never joined); duplicated id at the contact |
| 8 | implausible trajectories | over-bound image speed (`AMBIGUOUS`, unused); a low-confidence outlier (rejected); confident teleports before and after the contact (no velocity spans a fragment break) |
| 9 | uncertain contact | no turn (`CONTRADICTED`), configurable gate, one-sided shuttle, served contact, two anchors within tolerance |
| 10 | never evidence | racket beyond reach, nearer another player, two in reach, duplicated boxes, malformed rows, interpolated shuttle at the contact, a confidence floor |
| 11 | provenance | record timestamps used rather than index / fps; event time kept; tracker ids carried unchanged; pseudonymous ids; versions; no names in output |
| 12 | serve context | TRUE / FALSE / UNKNOWN cases, both directions, configurable delay |
| 13 | ground truth | `NOT_EVALUATED` without eligible ground truth; rights check required; reference, AI-proposed, unadjudicated, suggestion-visible and non-manual items refused; wrong video refused; the interface computing on a synthetic eligible document |
| 14 | nothing read or written | audit hook: no video file, no dataset, upload or output folder opened, no write, no network; a video path in the records is never followed; protected hashes, flags and release states unchanged; importing loads no torch, streamlit, cv2 or av |
| 15 | isolation | nothing outside the component and its test references it; no training, network or model-saving code; no weights; labels equal the draft taxonomy |
| 16 | model-ready interface | tensor shape and mask; masked values never zero-filled; the model slot refuses and has no fitting method |
| 17 | rule table | 12 band cases, serve gating, support fraction, configurable thresholds, tie handling, gate order |
| 18 | determinism | same input, same output; no state between videos; strict JSON |

**A bug found during the regression run and fixed before it was tested:** a loaded config passed back in as `config=` was refused, because its derived `config_problems` key read as an unknown setting. The fix (14:05:42) predates the runner reaching the research module (about 14:06:44), so the recorded run tested the final code. Test 1 and one mutant cover it.

## 11. Release states and protected records

| check | before | after |
|---|---|---|
| `release_gates.evaluate()` | `INTEGRATED_DISABLED` | `INTEGRATED_DISABLED` |
| `rollout.state()` | `LEGACY_ALL_OFF`, no violations | `LEGACY_ALL_OFF`, no violations |
| `scripts/four_player_training_readiness.py --check` | exit 3, `TRAINING_BLOCKED` | exit 3, `TRAINING_BLOCKED` |
| 27 rights / consent / approval / taxonomy / checkpoint / flag records (sha256) | captured | **identical** |
| protected files (`dashboard_wiring_protection.py compare`) | captured | `protected_changed: []`, live fingerprint identical |
| full rights-gate results for the 10 videos the app would offer | every real video `BLOCKED` | **byte-identical** |
| `config/four_player_stroke_research.json` | did not exist | `enabled: false` |

**Nothing was trained, loaded or exported:**
- No checkpoint was opened.
- No model framework was imported by the component.
- No training dataset was written.
- No production route or dashboard imports the component.

## 12. Files and rollback

**New files:**

| file | lines | sha256 (first 12) |
|---|---|---|
| `src/stroke_doubles/research_features.py` | 995 | `050793a00b78` |
| `src/stroke_doubles/research_rules.py` | 394 | `696e1ac70226` |
| `src/stroke_doubles/research_inference.py` | 436 | `54b8ebc592b0` |
| `config/four_player_stroke_research.json` | — | `05466ea2c14e` |
| `tests/test_four_player_stroke_research.py` | 1,088 | `f4252426a88c` |
| `reports/FOUR_PLAYER_STROKE_RESEARCH_INFERENCE.md` | — | in `SNAPSHOT.json` |

**Edited files.** Each edit is one list entry; all three files are untracked by git.

| file | change | before → after (sha256, first 12) |
|---|---|---|
| `scripts/contact_stroke_tests.py` | the new test appended to `NEW` | `85404341ce55` → `46ee9edf28c5` |
| `tests/test_doubles_stroke_classification.py` | allow-listed in test 22 | `2f9ac2d0b7b1` → `eaaa3e1bdb56` |
| `tests/test_bst_stroke_classifier.py` | allow-listed in test 32 | `43e9773006de` → `cfa921f74be3` |

**Standard procedures also wrote:**
- `outputs/contact_stroke/production_verify.json` (the capture tool);
- `outputs/contact_stroke/test_results.json`;
- the run folder, `INDEX.json` and `CURRENT_RUN` under `outputs/contact_stroke/regression_history/`;
- the before/after baselines in `outputs/stroke_classification/baselines/`.

**Rollback** (`outputs/stroke_classification/rollback/stroke_research_20261022/`):
1. Copy the byte-exact backups in `before/` over the three edited files. Hashes are in `SNAPSHOT.json`, and the diff is in `diff_edited_files.patch`.
2. Delete the six new files.
3. Write `rights12_RUN_20261021T202041` into `regression_history/CURRENT_RUN`. The research run folder can stay as history.

No record, flag or protected file needs restoring, because none changed.

## 13. Remaining blockers

1. **No eligible ground truth:** no rights-cleared doubles footage, no adjudicated four-player contact, hitter or stroke labels. Every metric stays `NOT_EVALUATED`.
2. **Draft taxonomy:** seven labels, `DRAFT_NOT_APPROVED`. Push/rush, block and net kill have no label.
3. **Thresholds unvalidated:** every band boundary is declared and untuned. Image-space shuttle speed is perspective-confounded, so smash and clear stay ambiguous.
4. **Upstream limits:**
   - hitter attribution covers about 7% of dev doubles contacts;
   - shuttle recall is about 0.68;
   - the racket link is unvalidated (association precision 0.73 elsewhere);
   - racket orientation is unmeasurable from boxes;
   - about half the dev doubles camera shots have no validated court.
5. **Serve context** rests on rally candidates that are `NOT_VALIDATED` and on a contact detector with recall 0.56. A missed earlier contact can make a later one look like the first.
6. **No model:** the temporal interface has no weights. Training is blocked until eligible labels exist (section 8).

## Corrections (2026-10-22, upstream evidence audit)

See `reports/UPSTREAM_EVIDENCE_AUDIT.md`.

1. **"Coverage about 7% (10 of 139)" is stale.**
   - The figure reproduces exactly from its artifact, but it predates `doubles_attribution`'s wrist-motion rule (added 2026-10-11).
   - Its denominator includes 24 false contacts.
   - By match it ranges from 0 to 0.14.
2. **"Association precision 0.733, recall 0.579" belongs to `src/components/racket_association.py`, not to this component's wrist link,** which remains unmeasured. The stored recall omitted one wrong-player answer from its positives; corrected, it is 11/20 = 0.55.
3. **"22 of 43 camera shots had no reliable court" counts shots, not contacts.** Those court-less shots hold 8% of frames and 2% of label-free contact anchors.
4. **The component treated `recovered` player rows as missing.** They are the tracker's low-confidence match of a real detection, about 5% of measured rows. `research_features.MEASURED_PROVENANCE` now accepts them; `predicted` rows stay unmeasured.
