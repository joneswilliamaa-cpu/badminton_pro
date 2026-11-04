# Four-player dataset eligibility

**Report version:** 1 (2026-10-12, round 6).

**Result: no source is eligible for any task today.**

- **The two requested sources** are `MISSING_DATA` for perception and for hit timing. They are `INELIGIBLE` for stroke training, because neither has a stroke-class field or an individual-hitter field at all.
- **Of the other doubles sources already on disk, none is eligible either.** One (S²) has the right labels but cannot be used.

**Machine-readable form:** `outputs/stroke_classification/four_player/eligibility.json`.

**Evidence legend:**

- **V**: verified here;
- **D**: the authors' documentation;
- **A**: an assumption;
- **R**: a recommendation.

## 1. Statuses, and how one is decided

| status | meaning |
|---|---|
| `MISSING_DATA` | a required kind of file is not on disk |
| `INELIGIBLE` | the files exist but the task is not supported, or a recorded rule of the project refuses the use |
| `ELIGIBLE_FOR_PERCEPTION` / `_HIT_TIMING` / `_STROKE_TRAINING` | the files exist, the task is supported **and** the project's use gate allows it |

**A source is judged per task.** It can be eligible for one and not for another.

**Two checks are kept apart in the evidence:**

- whether the data is technically sufficient;
- whether the project's rights and use rules allow the use.

## 2. The two requested sources (V)

| source | perception | hit timing | stroke training |
|---|---|---|---|
| **Drone_BD_ControlArea** | `MISSING_DATA` | `MISSING_DATA` | `INELIGIBLE` |
| **Badminton hit detection** | `MISSING_DATA` | `MISSING_DATA` | `INELIGIBLE` |

### Drone_BD_ControlArea

| task | status | reason | evidence |
|---|---|---|---|
| perception | `MISSING_DATA` | required files absent | videos 0, per-frame CSVs 0 |
| hit timing | `MISSING_DATA` | required files absent | videos 0, per-frame CSVs 0 |
| stroke training | `INELIGIBLE` | the source's schema has no such labels | no stroke-class field; no individual-hitter field; p1–p4 are column slots; control-area maps are spatial targets |

**If the files were present, the use gate would still refuse** evaluation and training: no licence declared, participant consent undocumented, dataset not fully released.

### Badminton hit detection

| task | status | reason | evidence |
|---|---|---|---|
| perception | `MISSING_DATA` | required files absent | videos 0, pose / box files 0 |
| hit timing | `MISSING_DATA` | required files absent | videos 0, hit-label files 0 |
| stroke training | `INELIGIBLE` | the source's schema has no such labels | no stroke-class field; no individual-hitter field; near / far is a side; hit labels are contact timing only |

**If the files were present, the use gate would still refuse:** no licence declared, checkpoint unverified (no published checksum), TensorFlow not installed, training data includes broadcast footage.

**A note on an earlier record (V).** The serve-source registry says this repository releases no data. Its README does link dataset archives on Google Drive. Whether those links still work was not checked, because nothing is to be fetched.

## 3. What each field means, and does not mean

| field | it is | it is **not** | enforced by |
|---|---|---|---|
| `hit_near` / `hit_far` | the hitting **side** | an individual player. In doubles the authors write every rally twice (players 1+3 and 2+4) with the same labels (V) | a `SIDE` hitter is refused as a training label (`HITTER_IS_A_SIDE_NOT_A_PERSON`) |
| `p1`–`p4` | annotation **column slots** | stable player identities. No identity, team or side column exists (V) | a `SLOT` hitter is refused (`HITTER_IS_A_SLOT_NOT_AN_IDENTITY`); the adapter never fills a track id |
| a hit label | evidence of contact **timing** | a stroke class | a candidate with no stroke label is refused (`STROKE_LABEL_MISSING`) |
| a control-area map | a **spatial** target | a stroke class | never read as a label; the inventory counts 0 stroke labels by construction |
| a hit **prediction** | a model output with up to 6 frames of timing uncertainty | ground truth, or a hit within the project's 5-frame tolerance | refused (`HIT_IS_NOT_A_HUMAN_OBSERVATION`, `HIT_TIMING_UNCERTAINTY_EXCEEDS_PROJECT_TOLERANCE`) |
| a clip-local frame number | a frame inside one rally clip | a match-level frame, unless a verified offset exists | refused (`CLIP_LOCAL_FRAME_WITHOUT_VERIFIED_OFFSET`) |

**No stroke label and no A / B / C / D identity was derived from any of these.**

## 4. The other doubles sources on disk (V, re-read live for this report)

**Why they are listed:** to answer whether *any* verified local data could support supervised four-player stroke training.

| source | matches | videos held | hit events | individual hitter labels | stroke labels | perception | hit timing | stroke training |
|---|---|---|---|---|---|---|---|---|
| **S² Doubles** | 3 | 0 | 1,907 | 1,907 | 1,907 (15 types) | `MISSING_DATA` | `MISSING_DATA` | `INELIGIBLE` |
| **BFMD (doubles part)** | 7 | 7 | 5,450 | 0 | 0 | `INELIGIBLE` | `INELIGIBLE` | `INELIGIBLE` |
| **FineBadminton-20K** | 0 doubles (70 files, all singles) | 29 | 20,757 | 0 for four players | n/a for doubles | `INELIGIBLE` | `INELIGIBLE` | `INELIGIBLE` |

### S² Doubles: the right labels, but unusable

**It is the only local source where a hitter (A–D) and a stroke type sit on the same event.** It is `INELIGIBLE` for stroke training on four independent grounds:

1. **No video.** Contact-centred windows, poses and court-relative positions cannot be built, and the letters A–D cannot be mapped to runtime tracks.
2. **The frame is a shot's start, not a validated contact frame.** It comes from the dataset's `start_frame` column, which is paired with an `end_frame`: a shot interval, not a contact.
3. **Only 2 independent player groups** (two of the three matches share players). A train / validation / test split by match needs 3.
4. **The project's use gate refuses training:** no licence at the pinned commit; the source video is broadcast footage needing rights review; no rights decision exists.

### BFMD doubles: hit timing only, and rights-blocked

- **Perception `INELIGIBLE`:** the doubles matches have no player-box or pose layer (0 player annotations).
- **Hit timing `INELIGIBLE`:** technically sufficient (5,450 hit moments, 7 local videos), but the project's recorded rights determination is `LICENSE_BLOCKED`.
- **Stroke training `INELIGIBLE`:** 0 stroke labels and 0 hitter labels.
- **Known annotation defects:** 211 hits outside any rally interval; 26 inside a replay interval; 0 duplicate frames.

### FineBadminton-20K: singles only

All 70 annotation files are singles, so it is out of scope for the four-player objective.

## 5. What would change each status (R)

| source | to become eligible for … | what is needed |
|---|---|---|
| Drone_BD | perception | the videos and per-frame CSVs held locally with recorded checksums; written terms from the authors; consent documentation; each rally clip's frame offset |
| Drone_BD | stroke training | not possible: the source has no stroke or hitter labels |
| hit detection | hit timing | the videos and `player_hit` labels held locally; written terms; a rights basis for the broadcast-derived set |
| hit detection | stroke training | not possible: the source has no stroke or hitter labels |
| S² | stroke training | a licence; lawful video with a rights decision per video; validated contact frames; verified letter-to-track mapping; more independent matches |
| BFMD doubles | hit timing | a change to the recorded rights determination, by the owner on documentary evidence |

## 6. Limitations

- **The use gate's reason list for these two sources is fixed text** written in round 5 (for example "data not held locally"). It is true today. If data arrives, the owner must revisit the gate; the inventory, not the gate, reports what is on disk.
- **A match by layout is not proof of provenance.** Neither author publishes checksums.
- **Player overlap** cannot be assessed for Drone_BD or the hit-detection sets from anything held: no identity metadata is on disk.
