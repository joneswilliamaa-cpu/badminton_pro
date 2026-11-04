# Drone_BD_ControlArea: audit for four-player doubles perception

**Date:** 2026-10-12.

**Status: `NOT_ELIGIBLE`.** The dataset can be used neither for evaluation nor for training. Only a **schema-only** adapter was built, tested on synthetic rows.

**Why:**

- no licence;
- no local data;
- participant consent undocumented;
- the dataset is not fully released.

**Source:** [Ning-D/Drone_BD_ControlArea](https://github.com/Ning-D/Drone_BD_ControlArea) @ `14a6a74969f54adb57e013faa4fb24298794e985` (2023-12-11).

**Paper:** Ding et al., *Estimation of control area in badminton doubles with pose information from top and back view drone videos*, Multimedia Tools and Applications (2023), doi `10.1007/s11042-023-16362-1`.

**Evidence legend:**

- **V**: verified from the repository files at that commit;
- **D**: the authors' documentation (README / paper), not checked against data;
- **L**: observed on this machine;
- **A**: an assumption made here;
- **Q**: unresolved.

## 1. What was inspected, and how

| item | how |
|---|---|
| repository | a metadata clone **without checkout**, in the session scratchpad (outside the project). The 20 tracked files (22.6 MB, of which 21.9 MB are two GIFs) were read with `git show`, never executed: `README.md`, `plot.py`, `configuration.py`, `BagDataset/All.py`, and the four sample lists (`All.csv`, `Train_samples.csv`, `Test_samples_control.csv`, `Test_samples_nocontrol.csv`) |
| not run | `main.py`, `model.py`, `visualize.py` and the loaders. They import torch and need processed data that is not in the repository |
| data | **nothing fetched.** The videos, per-frame CSVs, processed maps and pretrained weights are on Google Drive. No size is published |
| local search (L) | the project's dataset folders and the external-dataset folder were searched: **no Drone_BD video, CSV or map exists on this machine** |

## 2. Phase A answers

| question | answer | evidence |
|---|---|---|
| four player boxes per frame? | **documented, not verifiable.** README: "CSV files with bounding box coordinates for 4 players and the shuttlecock". `plot.py` reads `p1`..`p4` on every row, but **skips a box when any corner is NaN**, so a frame can carry fewer than four. The per-frame count cannot be measured without the CSVs | D, V |
| coordinate convention | **pixels in the video frame.** `plot.py` draws a rectangle from (`p{k}x_output0`, `p{k}y_output0`) to (`p{k}x_output2`, `p{k}y_output2`): top-left and bottom-right corners. That is the same `[x1, y1, x2, y2]` convention as the project's `bbox`. Why the suffixes are `output0` and `output2` (two of four corners?) is not documented | V; Q for the naming |
| resolution | **unknown.** No video is held; the README names the drone (DJI Air 2S), not the recording mode | Q |
| frame rate | 30 fps for both views | D |
| frame indexing | **0-based, per rally clip.** `plot.py` counts frames from 0 in each rally's video file (`<session>/<rally>/1.mp4`) and draws the row whose `frame` equals the counter. It is not the full match's frame number. The offset of each clip inside its source recording is not published | V; Q for the offset |
| player order | **column slots `p1`..`p4`** with a fixed colour per column in `plot.py`. Nothing says a slot is the same person across frames, rallies or sessions, or which team or half a slot belongs to | V (slots); Q (meaning) |
| stable IDs | **none.** No identity, team or side column appears in any code path read. ID switches cannot be measured against this data | V |
| shuttle | **hit / drop samples only.** README: "We have only labeled the shuttle position for hit/drop samples … for drop cases, the shuttle position has been labeled only when it drops in the opponent's court" | D |
| samples | 13,454 sample names (`<session>_Rally-<n>_<k>.csv`), 3,496 rallies, 86 sessions. The lists hold: train 10,133; test-control 2,439; test-no-control 378 (12,950 together; 504 names are in `All.csv` but in no list) | V |
| poses | **not provided.** The README's table marks "Poses (2 players)" as absent for both views. The paper uses pose, but the poses are not released | D |
| back view | boxes and shuttle exist for the **top view only** | D |
| court / control-area labels | **cannot be mapped to this project's court.** The loaders read 56 × 112 grid maps (`../CA/data_all/map*`, `maptarget`) from processed data that is not in the repository. The code that builds those grids (pixel → grid, orientation, origin, cell size) is also absent. This project's court is in metres, origin at a corner (`COURT_WIDTH_M` × `COURT_LENGTH_M`); no verified transform links the two | V (grid shape); Q (geometry) |
| local data vs documentation | **not checkable**: no local data. The README says the dataset "will be fully released soon" (last commit 2023-12-11) | D, L |

**Nothing was inferred from boxes or control-area labels.** No stroke class, no hitter and no identity.

## 3. Splits and leakage (V, from the sample lists)

| | rallies | sessions | rallies that also have TRAINING samples |
|---|---|---|---|
| train | 2,953 | 86 | — |
| test-control | 1,467 | 86 | **1,344 (92 %)** |
| test-no-control | 378 | 85 | 0 |

**The authors' split is by sample, not by match:**

- every session appears in training and in both test lists;
- most test-control rallies contribute other samples to training.

**Any evaluation that reused this split would leak.** A defensible split would group by session at least. Players cannot be grouped, because the data carries no player identities, so **player overlap across sessions is unknown**.

## 4. Licence, video rights and consent

| | finding |
|---|---|
| code / annotations licence | **none declared**: no LICENSE file; the README grants nothing (V) |
| paper | a journal article; its terms do not license the dataset (D) |
| video | drone footage of identifiable players, hosted on Google Drive; no terms (D) |
| participant consent | **undocumented** (Q). The uploader is not the participant: publication is not consent (the project's earlier consent finding) |
| production eligibility | **blocked** |

**Public availability is not rights clearance.** No rights-review decision exists for this footage. None is requested by this work.

## 5. The schema-only adapter

**Module:** `src/stroke_doubles/external_sources.py` (`external_sources/1`).

### What it does

| function | behaviour |
|---|---|
| `parse_drone_bd_rows(rows, width, height, fps=None, frame_offset=0)` | per-frame rows → frames with up to four **dataset slots** `P1`..`P4` (`track_id` is always null; provenance `annotated`) |
| frame index | `frame` + the **declared** `frame_offset` → `frame_index`; the original is kept as `source_frame` |
| timestamps | `timestamp_seconds = frame_index / fps`, only when `fps` is given; never assumed |
| shuttle | kept in pixels, with `shuttle_labelled` false on unlabelled frames |
| rejected and counted (never clipped or repaired) | a missing or non-finite corner (`BOX_MISSING`); `x2 ≤ x1` or `y2 ≤ y1` (`BOX_NOT_POSITIVE`); outside the declared frame (`BOX_OUTSIDE_FRAME`); an invalid frame (`FRAME_INVALID`); a repeated frame (`DUPLICATE_FRAME`) |
| `box_metrics(gt_frames, records_by_frame, iou_thresh=0.5, include_predicted=False)` | one-to-one IoU matching → precision, recall, mean IoU, four-player count accuracy. A tracker's `predicted` boxes are excluded unless asked for, and counted apart. **ID switches: `NOT_MEASURED`** (no ground-truth identities) |
| `require_use('drone_bd', use)` | `schema` and `synthetic_test` pass. `fetch`, `evaluate`, `load_checkpoint`, `train` and `production` raise `UsageBlocked`, with these reasons: `NO_LICENCE_DECLARED`, `DATA_NOT_HELD_LOCALLY`, `PARTICIPANT_CONSENT_UNDOCUMENTED`, `DATASET_NOT_FULLY_RELEASED` |

### What it deliberately does not do

- turn a slot into a track, a team or a side;
- map control-area grids to court metres;
- read the back view;
- estimate a clip's frame offset;
- fetch anything.

### What a real read-only adapter would need

1. a licence or written terms from the authors;
2. consent documentation, or an owner decision that it is not required for the intended use;
3. a local copy, with checksums recorded at intake;
4. per video: the resolution and the rally clip's offset in its source recording;
5. the grid-generation code, or a stated pixel → grid transform;
6. a rights-review decision permitting the specific use.

## 6. Phase F evaluation

**`NOT_EVALUATED`.** No eligible labelled local data exists, so none of these was measured:

- box precision / recall / IoU;
- four-player count;
- ID switches (also impossible: no identities);
- court error (impossible: no court ground truth, and the grid transform is unknown).

The metric functions exist and are tested on synthetic frames only (`tests/test_four_player_event_adapter.py`, tests 01, 02, 03, 04, 12, 13).

## 7. Tests, regression, protected files

See `FOUR_PLAYER_EVENT_ADAPTER_IMPLEMENTATION.md` §6–§8. The tests are synthetic only.

## 8. Limitations and next steps

**Limitations:**

- every Drone_BD statement about the data itself is documentation (D), not observation;
- the sample-list statistics (§3) are the only measured facts about the data.

**Next steps (owner):**

1. Decide whether to ask the authors for terms, and for the frame-offset and grid-generation details.
2. Do not fetch the data before that decision is recorded.
