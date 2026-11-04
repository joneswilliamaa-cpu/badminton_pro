# Shuttle and contact evidence diagnostics

**For:** engineers working on contact detection, and the project owner.

**What this is:**

- **Read-only diagnostics** on **development** data.
- **No precision or recall claim** about any changed detector. No detector was changed.
- **The consumed final test was not read.** The harness refuses any unit registered as CONSUMED_FINAL_TEST and recorded `consumed_final_test_units_read: 0`.
- **Every label is single-annotator and every frame is research-only footage.**

**Reproduce with:**

```
python scripts/contact_evidence_diagnostics.py registry   # data-usage registry (append-only, chained)
python scripts/contact_evidence_diagnostics.py plan-dev   # new doubles development sample (write-once)
python scripts/contact_evidence_diagnostics.py perceive   # live perception for it
python scripts/contact_evidence_diagnostics.py run        # per-contact rows, typed false contacts, per-clip summaries
python scripts/contact_evidence_diagnostics.py warmup     # controlled cold-start experiment
```

**Outputs** (`outputs/contact_stroke/diagnostics/`):

- `contact_rows.jsonl` and `.csv`: one row per human contact;
- `false_contacts.jsonl`;
- `clip_summaries.json`;
- `summary.json`;
- `warmup/warmup_comparison.json`.

**Code:** `src/contact_events/diagnostics.py` (attribution rules), `data_usage.py`.

## 1. Data

| set | what | contacts diagnosed | usage recorded |
|---|---|---|---|
| NEW_DEV_DOUBLES | 21 BFMD doubles rallies, 3 per match, seeded, disjoint from every registered unit (35 overlapping candidates skipped); registered as DEVELOPMENT **before** perception | 156 | DEVELOPMENT |
| DEV_DOUBLES | the 5 DEV rallies of the earlier evaluation plan | 32 | DEVELOPMENT |
| DEV_HIGH_SERVE | its 7 DEV High Serve events | 7 | DEVELOPMENT |
| SINGLES_SPANS | 1,009 BFMD singles windows perceived in Phase 5E (15 skipped: no court fit) | 10,736 | DETECTOR_TRAINING: the served detector's own training videos. Its labels fitted it, but on **annotation** evidence, not this live perception |

**Excluded:** the 30 doubles rallies and 181 High Serve windows of the consumed FINAL_TEST.

## 2. How a missed contact is attributed (declared before the run, `diagnostics.py`)

| attribution | rule |
|---|---|
| DETECTED | a production event (peak ≥ 0.80) within 5 frames at 30 fps (4 at 25 fps) |
| TIMING_DISAGREEMENT | an event 6–15 frames away. Sub-typed POSSIBLE_CLOCK_ERROR if the label's clock is unverified or the video is VFR, else DETECTOR_TIMING_OR_LABEL_CONVENTION |
| SHUTTLE_DETECTOR_MISS | no frame near the contact was scored, because no shuttle was detected within reach. This is a perception failure; the contact model never ran there |
| SHUTTLE_EVIDENCE_GAP | the shuttle was seen around the contact but not at it, and nothing nearby was scored |
| CONTACT_MODEL_LOW_SCORE | frames near the contact **were** scored and the peak stayed below 0.80. This is a contact-model failure given the evidence |

**Unmatched detections inside exhaustive intervals** are typed by what they landed on: at a labelled bounce or net hit, near a true contact (6–15 frames), or unexplained. They are also flagged for contradictory evidence:

- no shuttle at the detection;
- the shuttle inside a racket box with no wrist nearby;
- the wrist far from the shuttle;
- a camera cut;
- five or more people in frame.

**These flags describe evidence only. They never change a status.**

## 3. Results [MEASURED, development data]

### Where misses come from

| set | contacts | detected | contact model scored low | mistimed (6–15 frames) | shuttle evidence gap | shuttle detector miss |
|---|---|---|---|---|---|---|
| NEW_DEV_DOUBLES | 156 | 97 (0.62) | 39 (0.25) | 18 (0.12) | 1 | 1 |
| DEV_DOUBLES | 32 | 19 (0.59) | 5 | 8 | 0 | 0 |
| DEV_HIGH_SERVE | 7 | 1 | 2 | 2 (both +9) | 1 | 1 |
| SINGLES_SPANS | 10,736 | 7,223 (0.67) | 2,687 (0.25) | 789 (0.07) | 23 | 14 |

**Separating detector failure from annotation uncertainty:**

- **Perception failures are rare.** "No shuttle at all near the contact" is 2 of 156 doubles contacts and 37 of 10,736 singles.
- **Most misses are the contact model**: frames were scored, and the peak stayed low (median peak 0.45 in doubles, **0.06** in singles).
- **Mistimed detections (12 % of doubles, 7 % of singles) are the ambiguous class.** In singles they are spread symmetrically from −15 to +15 frames, which looks like detector timing scatter. Every label here is on a verified clock: BFMD is constant-rate, and the 7 DEV High Serve events passed the clock check. So clock error is **not** the explanation here. Annotation convention cannot be excluded with one annotator.

### What the footage offered at each contact

**Recall by shuttle detections within ±0.27 s of the contact:**

| detections nearby | NEW_DEV_DOUBLES | SINGLES_SPANS |
|---|---|---|
| 0 | 0 / 3 | 0 / 43 |
| 1–3 | 7 / 18 (0.39) | 68 / 212 (0.32) |
| 4–8 | 24 / 49 (0.49) | 818 / 1,362 (0.60) |
| ≥ 9 | 66 / 86 (**0.77**) | 6,337 / 9,119 (0.69) |

**Recall by shuttle pattern** (SINGLES_SPANS):

| pattern | recall |
|---|---|
| present at contact | 0.69 (6,930 / 10,077) |
| gap around contact | 0.49 (222 / 454) |
| late only | 0.37 (66 / 179) |
| absent | 0 / 14 |

When the shuttle is first seen only **after** the contact, it is usually 3–6 frames after (late-only first-detection offsets: 3 → 53, 4 → 41, 5 → 33, 6 → 17). That is the shuttle hidden by the racket or blurred at contact.

**Other conditions** (SINGLES_SPANS; NEW_DEV_DOUBLES where large enough):

| condition | recall |
|---|---|
| camera cut inside the ±15-frame window | **0.26** (99 / 386) vs 0.69 without; doubles 1 / 4 |
| people in frame = 2 | 0.70 (6,908 / 9,941) |
| people in frame = 3 / 4 / 5 | 0.46 / 0.39 / 0.43: the extra people disturb the detector's two player slots |
| no player with a visible wrist | **0.19** (24 / 127) |
| camera view never fitted a court | 0.29 (17 / 58) |
| racket–shuttle geometry consistent / inconsistent / unavailable | 0.71 / 0.66 / 0.57: racket **availability** tracks recall, racket **consistency** does not (the model reads no racket feature) |

**Serves:**

- SINGLES_SPANS: serve recall 0.50 (411 / 814) vs rally shots 0.69 (6,812 / 9,922).
- NEW_DEV_DOUBLES: 0.48 (10 / 21) vs 0.64 (87 / 135).
- **Part of the serve gap is the cold-start confound in §4.**

### Detections that matched nothing (exhaustive intervals)

| set | false contacts | near a true contact (6–15 frames) | at a bounce | at a net hit | unexplained |
|---|---|---|---|---|---|
| NEW_DEV_DOUBLES | 22 in 147 s | 11 | 6 | 0 | 5 |
| DEV_DOUBLES | 8 in 23 s | 6 | 0 | 1 | 1 |
| SINGLES_SPANS | 1,462 in 9,961 s | **1,100** | 110 | 14 | 238 |

**Most "false contacts" are the other half of a mistimed detection:** a real contact detected 6–15 frames off, scored once as a miss and once as a false contact. Only about 16 % of the singles false contacts (238 of 1,462) and 5 of 22 in doubles are unexplained.

### Per-clip summaries (`clip_summaries.json`)

- **Per-rally recall varies enormously.** NEW_DEV_DOUBLES rallies range from 0 to 1 (three rallies at 0, six at 1). The dominant failure per rally is the contact model scoring low in 7 rallies, mistiming in 7, and a shuttle-detector miss in 1.
- **DEV High Serves:** 1 of 7 detected.

## 4. Cold-start warm-up: a controlled experiment, and a confound in the consumed evaluation

**Observation.** Singles contacts close to the start of a perceived span are found less often:

| frames from span start | recall (all) | rally shots | serves |
|---|---|---|---|
| 15–29 | 0.38 (n 97) | 0.51 | 0.27 |
| 30–59 | 0.52 (n 1,208) | 0.53 | 0.52 |
| 60–119 | 0.69 (n 1,996) | 0.69 | — |
| ≥ 120 | 0.70 (n 7,435) | 0.70 | — |

**Rally shots show the same drop as serves at equal distance.** So this is not a serve property.

**Experiment** (`warmup`). Three DEVELOPMENT rallies, each perceived twice: starting 30 frames before the rally, and starting 150 frames before it. The comparison uses **identical frames**.

| rally | frames after the cold start | shuttle detections, cold vs warm | player detections, cold vs warm |
|---|---|---|---|
| dvd_6f7d7b55_22420 | 0–29 | 1 vs 1 | 100 vs 102 |
| dvd_6f7d7b55_48265 | 0–29 | 0 vs 0 | **109 vs 120** |
| dvd_6f7d7b55_57209 | 0–29 | 0 vs 0 | **83 vs 120** |
| | 30–59 | 11 vs 11 | **97 vs 120** |
| (all three) | ≥ 60 | identical | identical |

**Shuttle detection does not warm up**: it is per-frame, and identical. **Player tracking does**: players are confirmed late after a cold start, so pose and player features are missing from the detector's window.

**The confound this exposes in the consumed evaluation.** The numbers are not changed and not re-scored; this is a caveat on them.

- **Where the consumed evaluation's serves sat:**
  - each High Serve was perceived from a cold start **40–50 frames** before the contact;
  - each doubles rally from a cold start **30 frames** before its first hit (the serve).
- **Why that matters:** both sit inside the warm-up zone.
- **What the consumed figures therefore understate:**
  - the reported High Serve recall (0.077);
  - the doubles serve recall (0.43).
- **By how much is unknown for serves.** Production processes whole videos from frame 0, so it cold-starts only at the beginning of a video. Whether a **camera cut** causes a similar re-acquisition is not isolated here. Contacts with a cut in the window are found 26 % of the time, which is consistent with it.
- **The next evaluation plan** keeps the half-window edge exclusion. Its protocol should perceive with at least 60 frames of warm-up before any scoring region.

## 5. What this does and does not establish

**It establishes, on development data:**

- the contact model's misses are mostly low scores on evidence that exists, not missing shuttles;
- recall is strongly governed by shuttle-detection density near the contact, by camera cuts, by extra people in frame, by missing wrists, and by player-tracking warm-up;
- mistimed detections produce most of the false contacts.

**It does not establish:**

- any improvement: nothing was changed;
- whether mistiming is detector error or annotation convention: one annotator;
- anything about production on non-broadcast footage.

**Directions** for a future, separately evaluated change. None is implemented, and none may be claimed without the pre-registered evaluation:

- give the window builder at least 60 frames of tracking warm-up before scoring;
- report per-event evidence (shuttle density, cut, people count) to the coach as uncertainty;
- train on the live evidence distribution rather than TrackNet annotations;
- handle more than two people per frame explicitly.
