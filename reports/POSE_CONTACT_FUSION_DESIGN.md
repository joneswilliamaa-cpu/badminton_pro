# Pose and contact fusion: four-player evidence and the temporal contact contract

**For:** engineers and the project owner.

**Date:** 2026-10-10.

**Status:**

- **Built:** the player evidence windows (Phase 4) and the temporal-contact **contract, feature pipeline and outcome layer** (Phase 5).
- **No model trained, no weights written.** The training-data gate is BLOCKED for every source.
- **Behind the flags** `temporal_contact` and `doubles_attribution`, both off. They are reachable through `src/contact_events/flagged_analysis.py`, which is **not wired into the dashboard**.

**Pose:** ViTPose-base (`usyd-community/vitpose-base-simple`). The pose comes from the stored perception records, and pose estimation was not re-run, retrained or replaced.

## 1. Implemented behaviour

### 1.1 Four-player evidence windows (`src/contact_events/player_evidence.py`, `player_evidence_window/1`)

**What each candidate contact gets:** a window of ±15 frames, the served model's offline half-window, clipped to the contact's contiguous run so it never spans a cut or a gap. The clip is reported. Each plausible player in the window gets the following, per frame:

| field | source | when absent |
|---|---|---|
| `track_id` | the tracker's `local_track_id`: a tracker number, **not a person and not a team** | the row is skipped |
| detection confidence, provenance (`detected` / `predicted` by the Kalman filter), box | the tracker | `None` |
| lifecycle: age, frames since a real detection, frames since seen, confirmed | the tracker | `None` |
| identity source / status / score | the legacy identity layer, **read only**. Its name-bearing `stable_player_id` is never copied | `None` |
| shoulders, elbows, wrists (`x`, `y`, `confidence`) | ViTPose-base keypoints 5–10 | `None` **with mask False** when the keypoint confidence is < 0.3 (the project's visibility convention). No coordinate is ever fabricated |
| court position | the camera shot's **validated** court (court plan) | `None`, `court_status: NO_VALID_COURT_FOR_SHOT` |

**Who is plausible:** any track the pipeline marks `is_player`, or that stands inside the validated court (the same margins `discipline` uses).

**Capacity:** up to **4** players, ranked by presence. A fifth is excluded as `OVER_CAPACITY`, and the window says `capacity_exceeded`. Officials are excluded as `NOT_PLAUSIBLE`.

**Crossings:** boxes that overlap in any frame mark both players `OVERLAP` and `IDENTITY_SWAP_RISK`. The window never merges, splits or re-assigns tracks; identity stays legacy. A track that ends where another begins stays two tracks.

**Tracker warm-up** (`tracker_state`) is measured from the history inside the same run before the detector window opens:

| state | meaning |
|---|---|
| `WARM` | at least 1.0 s of history |
| `REINITIALISED_BY_CUT` | the run began at a camera cut |
| `PARTIAL` | truncated by the video start |
| `COLD` | the run began mid-video or after a gap |

1.0 s is the convergence measured on development rallies. `history_s` is always reported, because one fixed duration is not assumed to suit every clip.

### 1.2 The temporal contact contract (`src/contact_events/temporal_contact.py`, `contact_temporal_contract/1`)

**The existing contracts are unchanged.**

- The served model's 96 features (`contact_temporal_features/1`) and the v2 additions (`contact_features/2`, 109) are referenced, not edited.
- The new contract is versioned and marked experimental.

**Per frame of a 31-frame window, 18 features with 6 masks:**

- **trajectory:** observed, interpolated, speed, turning angle, fragment break;
- **players:** number plausible, nearest and runner-up wrist-to-shuttle reach (in box heights), best continuity;
- **court:** available for this shot;
- **timing:** dt, and whether a cut or gap starts here;
- **run position:** frames from the run's start and to its end;
- **tracker:** state, one-hot over four states.

The masks are `in_run`, `shuttle_observed`, `kinematics`, `reach`, `court` and `timing`.

**Missing values are `None` with the mask False.** An interpolated shuttle point has `shuttle_observed` False. `validate()` rejects:

- the wrong width or length;
- non-finite values;
- non-boolean masks;
- any value outside the run;
- an unobserved shuttle marked observed.

**Outcomes per candidate.** Each sits beside the served events and never replaces them:

| outcome | when |
|---|---|
| `CONTACT_CANDIDATE` | the served model emitted it, and the window evidence suffices |
| `CONTACT_UNCERTAIN` | the served model emitted it, but an abstention reason applies: no court fit, a cut in the window, a truncated window, sparse shuttle, or no pose |
| `NO_CONTACT_BELOW_THRESHOLD` | a sub-threshold peak kept for audit |

**Two independence properties:**

- Candidates come from the detector's scores **independently of the event threshold** (the candidate layer, `candidates.py`).
- **Timing and attribution are separate outputs:** this layer, and `doubles_attribution`.

**Model state:** `MODEL_ABSENT_TRAINING_GATE_BLOCKED`.

**`train()` refuses in both cases:**

- gate blocked → `GateBlocked`;
- gate open → still `GateBlocked`, because no owner authorisation to train or save weights exists in this round.

No code path writes a model file.

**Confidence** is the served model's uncalibrated sigmoid, labelled `probability_calibrated: False`. Calibration needs authorised calibration data (`calibration.platt_fit` refuses training and consumed units). None exists.

**Stroke gate** (Phase 7, `production_layers.stroke_gate_layer`):

- **Verdicts per stroke row, rows never altered:**
  - `STROKE_BLOCKED` where the contact is `CONTACT_UNCERTAIN` or below threshold;
  - `STROKE_UNVERIFIED` everywhere else, because contact quality is not validated.
- **Taxonomy:** the nine-class taxonomy is checked unchanged on every call:
  - Smash, Drop, Clear, Drive, Lift, Net Shot, High Serve, Flick Serve, Low Serve.
  - `lift→clear` and `net_shot→net_kill` remain prohibited mappings.
- **Not trained, not enabled.** Under the per-shot court, no contact, and so no stroke, is produced in a shot without a court.

## 2. Verified integration correctness

| test | what it proves |
|---|---|
| 10 | four simultaneous tracks plus an official → 4 plausible, the official excluded; a fifth player → `capacity_exceeded`; no valid court → every court position `None` |
| 11 | overlapping boxes → `IDENTITY_SWAP_RISK`, and attribution UNKNOWN; an id switch stays two tracks |
| 12 | low-confidence wrists → `None` with mask False; no pose → every mask False; the reach mask is off everywhere, and attribution is UNKNOWN (`NO_WRIST_AT_SHUTTLE_FRAMES`) |
| 06, 12 | feature windows validate; interpolated frames are never observed |
| 15 | warm-up and context contacts are excluded from scored outputs; COLD / PARTIAL / REINITIALISED_BY_CUT / WARM are labelled correctly |
| 16 | no stroke from a court-less shot; stroke-gate verdicts; the stroke rows are untouched; nine classes unchanged; `train()` refuses |
| 17 | with the flags on, production keys are identical; the candidate layer reproduces the served events on all 3 uploads |

## 3. Diagnostic observations (dry run; development data, read before)

**21 DEVELOPMENT doubles rallies, per-shot court:**

- **237 feature windows built, 0 schema errors.**
- **Outcomes:** 133 `CONTACT_CANDIDATE`, 9 `CONTACT_UNCERTAIN`, 95 `NO_CONTACT_BELOW_THRESHOLD`.
- **Plausible players at attributed contacts:** 4 in 137 of 139 windows, 3 in the other 2. Four-player doubles is the normal case, not an edge case.
- **Tracker states:** 130 WARM, 5 REINITIALISED_BY_CUT, 4 COLD. The cached spans start mid-video.
- **Stroke gate:** 133 UNVERIFIED, 9 BLOCKED.
- **Display-time cost** (dry run of 15:43, nothing else on the GPU): 1.70 ms per stored frame with the defaults, 3.43 ms with every additive layer on, roughly twice. RSS grew from 926 MB to 948 MB over the dry run.

## 4. Fresh predictive evaluation results

**None.** `PREDICTIVE_EVALUATION_BLOCKED`.

## 5. Untested hypotheses

**Whether pose, wrist or trajectory features improve contact detection or timing is not claimed.** The ablation in `CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md` found pose worth about 0 points with the served model, and a new model needs authorised training data.

**The planned experiments (E1–E5 in `CONTACT_INFERENCE_HARDENING_DESIGN.md`) would use this contract** once the gate opens.
