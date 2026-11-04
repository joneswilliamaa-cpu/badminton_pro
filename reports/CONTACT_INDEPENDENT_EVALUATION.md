# Contact detection: independent evaluation

**For:** the project owner, and whoever runs the independent evaluation.

**Date:** 2026-10-11.

**Status: the independent evaluation was NOT RUN. It is `BLOCKED`.**

- **What exists:** a harness that runs every arm, one factor at a time, with a frozen protocol.
- **What it was run on:** development data.
- **What those numbers are:** every figure below is labelled `DEVELOPMENT_DIAGNOSTIC`. They are not independent, not rights-cleared, scored against single-annotator research labels, and **cannot satisfy a release gate.**

## 1. Why the independent run cannot happen

`python -X utf8 scripts/contact_evaluation_harness.py final` → exit 2, `BLOCKED`:

- `EVALUATION_DATASET_NOT_READY`. The dataset check reports:
  - `NO_FROZEN_EVALUATION_MANIFEST`;
  - six unmet prerequisites: footage, people, dataset, exclusion, separation, authorisation.
- `NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET`.

**The acceptance criteria are not authorised.** Plan v1 records them as:

> "PROPOSED. No project-level contact-accuracy acceptance criteria exist; every prior decision lock in this repository records contact accuracy as NOT_MEASURED."

**What that means:**

- No `config/contact_acceptance_criteria_authorisation.json` exists, so release gate `acceptance_criteria_authorised` fails.
- The brief's gates (precision lower bound ≥ 0.80, recall lower bound ≥ 0.70, ≤ 2 false contacts per minute) **match the proposed text**. They have not been adopted by you.
- They were **not applied as authorised criteria** here.

**The final mode is wired only up to its gate.** Two gaps must be closed when a frozen dataset exists:

- the scoring of a frozen manifest;
- the plan's timing criteria (median and p90 absolute frame error). The harness reports **mean** absolute error in frames and ms, not the median or p90.

## 2. The harness (`contact_evaluation_harness/1`)

**Files:**

- `src/contact_events/evaluation_harness.py`
- `scripts/contact_evaluation_harness.py` (`freeze` / `dev` / `final`)

**The protocol, frozen before any run:** `outputs/contact_stroke/evaluation_harness/protocol.json`, `protocol_sha256 5b0865b7e509237a…`, frozen 2026-10-11 04:05.

- A second `freeze` refuses any change.
- `dev` refuses to run if the protocol or plan v1 changed.
- Plan v1 is `outputs/contact_stroke/next_eval/contact_evaluation_plan.v1.json`:
  - file sha256 `0c6b109884936621…`, unchanged;
  - the harness records `ba5e81edc80d996e…`, the sha256 of the plan's parsed JSON. Same file, different serialisation.

| arm | court | evidence | what it isolates |
|---|---|---|---|
| A legacy | first valid-flagged homography (production) | served events | the baseline |
| B court | per-shot validated court (`court_shot_plan/1`) | served events per run | the court policy alone |
| C trajectory | legacy | a served event survives only with an OBSERVED shuttle within ±2 frames | trajectory evidence alone |
| D temporal | legacy | `contact_event_detector/1` CONFIRMED events, trajectory evidence off | temporal rules alone |
| E | per-shot | B + C | |
| F | per-shot | B + D | |
| G full | aligned per-shot court (`court_alignment/1`) | detector with trajectory evidence | everything |
| H attribution | — | `doubles_attribution` on G's events | reported apart |

**Metrics:**

- precision, recall, F1;
- false and missed contacts per scored minute;
- timing mean absolute error in frames and in ms, from each unit's PTS timeline;
- duplicate rate;
- abstention rate (detector arms);
- recall by stratum: discipline, camera cut within the window, shuttle coverage, plausible player count, source group.

**Matching:** one-to-one, greedy by smallest time difference, ±166.7 ms, inside each unit's scored interval.

**Intervals:** a whole-cluster bootstrap by match or source group (10,000 resamples, seed 20261010). Paired arm-vs-A differences resample the same clusters.

**Development units** (all read in earlier rounds; **never the consumed final test**):

| discipline | units | groups | reference contacts | scored minutes | source |
|---|---|---|---|---|---|
| singles | 374 rally windows | 4 videos | 3,149 | 50.5 | the served detector's 4 held-out BFMD singles videos (Phase 5E live perception), scored inside one labelled rally, 60+ frames after the window start. **Registered `DETECTOR_TRAINING` at video level, so diagnostic only.** 16 windows skipped: no reference contact |
| doubles | 21 rallies | 7 matches | 156 | 2.45 | the 21 BFMD doubles rallies registered `DEVELOPMENT`, each re-checked against the data-usage registry before reading |

**Labels:** BFMD's own hit annotations, from a single annotator. They are research-only (BFMD is `LICENSE_BLOCKED` for production) and were never independently reviewed.

**Command:** `python -X utf8 scripts/contact_evaluation_harness.py dev` → exit 0, 395 units, about 14 minutes on CPU, 2.1 s per unit for all seven arms.

**Outputs:** `dev_results.json` (sha256 `ae4696c5…`) and `dev_units.json` (`f106c690…`), with groups as sha256 prefixes and no names or paths.

## 3. Development results (`DEVELOPMENT_DIAGNOSTIC`)

**All units:** 11 clusters, 3,305 reference contacts, 52.9 scored minutes.

| arm | precision [95 % CI] | recall [95 % CI] | false / min [CI] | missed / min | duplicates | timing MAE (ms) | abstained |
|---|---|---|---|---|---|---|---|
| A legacy | 0.761 [0.662, 0.876] | 0.586 [0.500, 0.702] | 11.49 [6.09, 16.08] | 25.86 | 0.010 | 36.7 | — |
| B court | 0.877 [0.816, 0.928] | **0.872** [0.768, 0.933] | 7.67 [4.31, 11.27] | 7.97 | 0.002 | 28.8 | — |
| C trajectory | 0.764 [0.665, 0.877] | 0.555 [0.470, 0.652] | 10.73 [5.57, 14.89] | 27.77 | 0.008 | 36.0 | — |
| D temporal | 0.764 [0.666, 0.878] | 0.581 [0.492, 0.695] | 11.20 [5.94, 15.54] | 26.18 | 0.010 | 36.4 | 0.012 |
| E court + trajectory | 0.882 [0.818, 0.933] | 0.828 [0.739, 0.895] | 6.91 [3.69, 10.62] | 10.73 | 0.002 | 27.7 | — |
| F court + temporal | 0.880 [0.818, 0.931] | 0.865 [0.755, 0.925] | 7.39 [4.01, 11.01] | 8.44 | 0.002 | 28.5 | 0.012 |
| G full | **0.913** [0.871, 0.940] | 0.807 [0.698, 0.887] | **4.82** [3.17, 6.90] | 12.03 | 0.001 | 26.4 | 0.090 |

**Singles:** 4 clusters. **With 4 clusters, a bootstrap interval is not trustworthy;** read these as point estimates.

| arm | precision [CI] | recall [CI] | false / min [CI] | timing MAE |
|---|---|---|---|---|
| A legacy | 0.758 [0.652, 0.860] | 0.584 [0.498, 0.691] | 11.61 [6.89, 16.53] | 35.9 ms |
| B court | 0.879 [0.818, 0.928] | 0.879 [0.797, 0.935] | 7.57 [4.24, 11.24] | 27.8 ms |
| G full | 0.916 [0.884, 0.943] | 0.817 [0.720, 0.902] | 4.69 [3.13, 6.41] | 25.6 ms (0.77 frames) |

**Doubles:** 7 clusters.

| arm | precision [CI] | recall [CI] | false / min [CI] | timing MAE |
|---|---|---|---|---|
| A legacy | 0.815 [0.706, 0.898] | 0.622 [0.404, 0.813] | 8.98 [5.58, 12.91] | 51.9 ms |
| B court | 0.827 [0.735, 0.906] | **0.737** [0.626, 0.835] | 9.80 [5.35, 15.39] | 52.2 ms |
| E court + trajectory | 0.829 [0.742, 0.911] | 0.654 [0.555, 0.735] | 8.57 | 51.0 ms |
| F court + temporal | 0.832 [0.748, 0.904] | 0.667 [0.542, 0.777] | 8.57 | 47.1 ms |
| G full | 0.841 [0.764, 0.912] | 0.609 [0.514, 0.691] | 7.35 [3.95, 11.29] | 47.7 ms |

**Paired differences against A** (same clusters resampled):

| arm | singles Δ recall [CI] | singles Δ precision [CI] | doubles Δ recall [CI] | doubles Δ precision [CI] |
|---|---|---|---|---|
| B court | **+0.295** [0.199, 0.400] | **+0.120** [0.059, 0.185] | **+0.115** [0.018, 0.232] | +0.012 [−0.032, 0.085] |
| C trajectory | −0.028 [−0.044, −0.009] | +0.003 [−0.001, 0.008] | −0.083 [−0.148, −0.036] | +0.000 [−0.028, 0.025] |
| D temporal | −0.003 [−0.005, −0.001] | +0.003 [0.000, 0.005] | −0.045 [−0.071, −0.021] | +0.003 [−0.012, 0.022] |
| G full | +0.233 [0.127, 0.368] | +0.157 [0.081, 0.248] | −0.013 [−0.134, 0.116] | +0.026 [−0.014, 0.093] |

**H, doubles attribution on G's events:**

- **Coverage:** 113 events. **10 attributed to a track (8.8 %);** 103 explicit UNKNOWN.
- **Reasons** (one event can carry several):
  - overlap or occlusion at the contact: 68;
  - no player within reach: 32;
  - side conflict: 29;
  - ambiguous nearest players: 10;
  - motion conflict: 4.
- **Accuracy is `NOT_MEASURABLE`:** the BFMD doubles labels carry no hitter identity.

**Strata** (truth-side recall, G):

| stratum | singles | doubles |
|---|---|---|
| shuttle coverage HIGH (≥ 0.5 near the contact) | 0.860 | 0.826 |
| shuttle coverage LOW | 0.577 | 0.343 |
| camera cut within the window | none in singles | 0 / 4 |

**Per source group, recall under G:**

- singles: 0.72–0.94;
- doubles: 0.41–0.72.

## 4. What the development data suggests (hypotheses, not findings)

1. **The per-shot court is the only component that raises recall.** It does so in both disciplines, and its paired intervals exclude 0. It removes the legacy path's flipped or degenerate first court, measured on 23.7 % of held-out singles windows in an earlier round (`CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md`).
2. **Trajectory and temporal evidence, alone, cost recall and add no measurable precision.** Their value appears only together, in G: the lowest false-contact rate and the highest precision.
3. **In doubles, G loses recall to B (0.61 vs 0.74).** 45 % of doubles reference contacts have low shuttle coverage nearby, against 15 % in singles, and the evidence rules refuse to confirm those. **This is the abstention working as designed, at a recall cost.**
4. **No arm reaches ≤ 2 false contacts per minute in either discipline.** The best is G singles, at 4.69. Per-group false rates under G range from 0 to 16 per minute. **This is known defect D4 (CRITICAL).** The evidence rules cannot close it; the served model's false-positive rate has to come down (`CONTACT_GROUND_TRUTH_AND_DATA_GOVERNANCE.md` §6).

**Against the proposed criteria, on development data only:**

- **Singles G:**
  - would pass precision (lower bound 0.884) and recall (lower bound 0.720);
  - fails the false-contact rate;
  - with 4 clusters, both lower bounds are unreliable.
- **Doubles:** every arm fails the recall lower bound (best: B, 0.626) and the false-contact rate.

## 5. A decision only you can make: what "per minute" means

**The facts:**

- **How dense the scored time is:** inside rally intervals there are about **62–64 reference contacts per scored minute** in both disciplines.
- **What the 2-per-minute bound therefore requires:** at that density, ≤ 2 false contacts per minute means a precision of roughly **0.96**. The precision bound of 0.80 would allow about 15 per minute.
- **How plan v1 reads it:** pooled false contacts over **scored** minutes, and the scored intervals are rallies.

**The question:** should between-rally time (warm-up, replays, breaks) count toward "minutes"?

**The constraints on answering it:**

- **Only you can make this decision.** It must be recorded before the independent run, with the authorisation of the criteria.
- **It is now made after seeing development numbers.** The held-out set is untouched, so the independent run is still unbiased, but the record should say so.
- **Nothing was changed here.**

## 6. What would make the independent run possible

**The steps:**

1. **Footage:** consented, rights-cleared, never-used footage.
2. **Annotation:** two registered annotators and an adjudicator, using the workflow in `CONTACT_GROUND_TRUTH_AND_DATA_GOVERNANCE.md`.
3. **Freeze:** a frozen manifest, at which point `contact_evaluation_dataset_check.py` reports `READY_FOR_INDEPENDENT_EVALUATION`.
4. **Authorise** the criteria, including the reading in §5.
5. **Authorise** consuming the held-out set, once.
6. **Implement** the final scoring and the median and p90 timing metrics (§1).

**The run itself:** run `final` once, and report all eight arms.

**The required dataset size is not 60 contacts.** It is driven by the number of independent sessions (§7 of the governance report).
