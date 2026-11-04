# Contact tracker warm-up: evaluation

**For:** engineers working on perception and contact inference.

**Result:**

- **No single warm-up length is adequate.**
- **On broadcast doubles, the scored interval nearly always begins shortly after a camera cut.** Warm-up is therefore bounded by the cut, not by the requested duration.
- **What survives a cut and changes contact scores is mainly the court.** The court selection takes the first valid-court frame, which with a long warm-up can come from the replay shot before the cut. Tracker state is a minor factor.
- **Adequacy has to be checked per run**, by convergence or by keeping evidence within one camera shot. It cannot be assumed from a length.

**Data:** 5 DEVELOPMENT rallies (BFMD doubles, the registered development sample). Their full perceived spans, warm-up included, overlap no consumed unit, and were registered before perception.

**Run:** `python scripts/contact_trial_warmup_sweep.py` → `outputs/contact_stroke/trial/warmup_sweep.json`. Nothing here is a performance figure.

## 1. The implementation (isolated)

- **`trial_inference.run_trial(video, start_s, end_s, warmup_s, …)`** runs the **unchanged** pipeline over warm-up frames, then the scored interval, then trailing context, in one chronological pass with one tracker. Frames are exact (`PtsFrameReader`).
- **Roles are recorded on every record:** `WARMUP`, `SCORED` or `CONTEXT`. Events in warm-up or context are **never results**; they are listed as `excluded_outside_scored_interval`.
- **Warm-up is measured in time.** A timestamp gap inside it does not count as a shortfall. Only the video's start can truncate it (`PARTIAL`).
- **`tracker_state` at the first scored frame:** COLD, PARTIAL, REINITIALISED_BY_CUT (a cut fell fewer than the requested warm-up frames before scoring) or WARM. It also records the cuts in the warm-up, the frames since the last cut, and the confirmed players.
- **The duration is configurable.** No production default changed.
- **Tests:** cold, warm, cut-in-warm-up, short clip and out-of-range (`tests/test_contact_inference_hardening.py` 6–10).

## 2. The sweep

**Each rally** was perceived with warm-ups of 0, 0.5, 1, 2 and 4 s, and compared frame by frame with an **8 s reference** on the scored frames. The comparison covers:

- evidence: people, people with a visible wrist, confirmed players, shuttle presence;
- contact scores within ±5 frames of each human contact;
- the production event set.

| rally | contacts | cut before scoring (frames) | 0 s | 0.5 s | 1 s | 2 s | 4 s |
|---|---|---|---|---|---|---|---|
| dvd_bed74904_79955 | 6 | 29 | 94 % identical, events = ref | 99 %, = | 99 %, = | 100 %, = | 100 %, = |
| dvd_69a410de_62669 | 3 | 61 | 81 %, = | 81 %, = | **100 %**, = | 100 %, = | 100 %, = |
| dvd_62276bce_17804 | 15 | 56 | 88 %, ≠ | 88 %, ≠ | **100 %**, = | 100 %, = | 100 %, = |
| dvd_62276bce_61804 | 2 | **3** | 95 %, ≠ | 81 %, ≠ | 95 %, ≠ | 99 %, ≠ | 100 %, = |
| dvd_119e769e_14034 | 4 | **4** | 79 %, ≠ | 82 %, ≠ | 82 %, ≠ | 82 %, ≠ | 100 %, **≠ (score Δ 0.99)** |

("x % identical" is the share of scored frames whose evidence equals the reference; "=" or "≠" is whether the production event set equals the reference.)

**What the sweep shows:**

1. **Every rally starts 3–61 frames after a camera cut.** Broadcast doubles cuts from a replay or close-up to the main camera just before the serve. A warm-up that reaches back past the cut processes **another view**.
2. **Where the cut is ≥ 29 frames before scoring, 0.5–1 s of warm-up converges** to the reference: identical evidence and identical events.
3. **Where the cut is 3–4 frames before scoring, the result depends on how far back perception started, even beyond the cut.** On dvd_119e769e_14034, the 4 s run reproduces the reference **evidence** exactly (100 %), yet a contact score differs by 0.99 and the events differ.

## 3. The state that survives a cut: the court

**Traced on dvd_119e769e_14034**, using the production court path, `court_frame_for`, which takes the first record flagged court-valid:

| warm-up | court taken from | court quad (image px) | production events in the scored interval |
|---|---|---|---|
| 4 s | frame 14030, **the scored camera shot** | (381,326) (906,325) (1069,677) (217,679): a plausible court | 4 (all CONFIRMED) |
| 8 s | frame 13796, **the shot before the cut** (a replay or close-up) | (674,453) (670,444) (825,768) (651,407): **degenerate** | **1** |

**What happened:**

- The longer warm-up reached a valid-flagged frame in the previous camera shot.
- Production's court path used that frame's homography for every frame.
- The contact detector's court-referenced features were wrong throughout the rally.

The tracker is a secondary source of carry-over at most: evidence was identical while scores were not.

**This is not only a trial issue.** In production the dashboard applies `court_frame_for` to the **whole stored analysis**, so one early replay frame can set the court for an entire video. `CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md` measures the effect, and an isolated court-selection policy that keeps the court inside the scored camera shot.

## 4. Decoder equivalence

**Production OpenCV reader vs trial PyAV reader**, identical frames, 2 s warm-up, constant-rate BFMD footage:

| rally | frames | same first index | shuttle presence agreement | player-count agreement | shuttle x median difference |
|---|---|---|---|---|---|
| dvd_bed74904_79955 | 268 | yes | 0.9925 | **1.0** | 0.0 px |
| dvd_62276bce_61804 | 202 | yes | 0.995 | **0.871** | 0.06 px |

**The two decoders index identically and agree on the shuttle**, but on one rally a decoder change altered the player count on 13 % of frames. Trial results therefore compare **within one decoder**, and the trial path records its reader (`pts_frame_reader/1`) on every result.

## 5. What is adequate, and what is not established

**Established on these 5 development rallies:**

- warm-up of ≥ 1 s converges **when no camera cut falls inside it**;
- a cut inside the warm-up voids the warm-up beyond it;
- a court from another shot can change contacts even when the tracking evidence converged.

**Not established:**

- a universal length;
- singles or non-broadcast footage, which has fewer cuts;
- any effect on accuracy, which needs the pre-registered evaluation.

**Recommendations** (trial path only; production unchanged):

- **check adequacy per run:** re-run with a longer warm-up and require identical scored evidence and court;
- **limit both the warm-up and the court to the camera shot being scored**: `court_policy.shot_consensus` does this for the court;
- **report `tracker_state`** with every trial result. The trial display does.
