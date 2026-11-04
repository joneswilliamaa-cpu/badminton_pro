# Doubles stroke-classification datasets: S², BFMD, FineBadminton-20K compared

**Date:** 2026-10-12.

**The question:** can any of these support a **four-player** doubles stroke classifier on this project's perception pipeline? That needs:

- per-event hitter identity among four players;
- a stroke label on the same event;
- the video;
- the rights to use it.

**Answer: none can today.**

| dataset | recommendation |
|---|---|
| S² | **unsuitable for the current objective** (the only one with the right labels, but no video and no licence) |
| BFMD | **supplementary perception data only** (doubles hit timing), research-scope, rights-blocked for production |
| FineBadminton-20K | **unsuitable for the current objective** (singles only) |

**Training and production stay `BLOCKED`.**

## 1. What was inspected, and how

| dataset | inspected | how |
|---|---|---|
| **S²** | pinned clone `c9168210` outside the repository (identical to an earlier untracked copy at `badminton_dataset/raw/s2_doubles`) | `scripts/s2_doubles_inspect.py` (adapter `src/stroke_doubles/s2_dataset.py`); every annotation file parsed |
| **BFMD** | the authors' annotation package at `dataset/BFMD_data` (12 singles + 7 doubles; the drive file ids and hashes are in its `_toplevel_download_record.json`) and the 19 local videos. Also the public code repository [Ning-D/BFMD](https://github.com/Ning-D/BFMD) @ `c7c7e8e4c815085dda42746f16e07f1172503312`: 11 files, captioning code only, no annotations, no LICENSE. And the [dataset page](https://ning-d.github.io/BFMD-Dataset/) (fetched 2026-10-12) | `scripts/doubles_dataset_inspect.py` (module `src/stroke_doubles/doubles_datasets.py`): every doubles timeline parsed, video container metadata read (no frame decoded) |
| **FineBadminton-20K** | `badminton_dataset/raw/finebadminton`: the 70 annotation files (byte-identical to [iLearn-Lab/Finebadminton-20K](https://huggingface.co/datasets/iLearn-Lab/Finebadminton-20K) @ `72cae601`, earlier project audit) and the 29 of 70 videos held locally | the same script; every rally roster and hit parsed; container metadata of the 29 videos |

**Nothing was downloaded for this comparison.** No frame was decoded. No player name, video path or annotation row was written: the outputs were checked, with 0 name matches.

## 2. Verified counts, documentation claims and unavailable measurements

**Legend:**

- **V**: verified here, from the files;
- **D**: the dataset's documentation, not re-counted;
- **U**: unavailable from what is held.

| | S² | BFMD (doubles part) | FineBadminton-20K |
|---|---|---|---|
| matches / videos | **V** 3 matches (2 men's, 1 mixed doubles); 0 videos | **V** 7 men's doubles + 12 singles; **V** 19 videos on disk, real files (not symlinks), 1280 × 720 at 30 fps | **V** 70 annotation files, **all singles**; **V** 29 videos local (30 fps, matching the annotations); **D** 70 videos, 43.4 GB |
| doubles matches | **V** 3 | **V** 7 | **V** 0 (every rally roster has ≤ 2 people; 2 distinct players per video) |
| rallies | **V** 207 | **V** 634 | **V** 2,066 |
| hit events | **V** 1,907 shots | **V** 5,450 `hit` moments (+ `bounce`, `net_hit`) | **V** 20,757 |
| **hitter identity among four (A–D)** | **V 1,907** (A 485 / B 473 / C 477 / D 472) | **V 0**: no hitter field in the doubles timelines | **V 0**: singles; `hitter` is a court half (top 10,379 / bottom 10,377) |
| stroke labels | **V** 1,907 (15 S² types) | **V 0** on doubles (generic `hit` only); **V** 11,301 on the 12 singles (12 types) | **V** 20,730 with a hit type (11 types); 27 empty |
| **hitter AND stroke on the same event, four players** | **V 1,907 / 1,907** | **V 0** | **V 0** |
| unknown / missing labels | **V** 0 empty hitters or strokes; 9 empty + 5 invalid `return_height` | (no labels to be missing) | **V** 301 hits without a player; 1 player not on the roster; 18 rallies without a roster; 27 without a hit type |
| four-player visibility | **U**: no video. Per-shot feet of all four players are labelled (1,907 / 1,907) | **U** until the perception pipeline runs on the 7 videos; no box / pose layer for doubles | n/a (singles) |
| pose | **U**: no video | **V** none for doubles (pose layer covers the 12 singles only) | **U** (no pose annotations) |
| shuttle track | **V** TrackNet per rally (median ~55 % of rally frames detected) | **V** none for doubles (shuttle layer covers singles only) | **U** (no shuttle annotations) |
| timestamp defects | **V** 0 (time vs frame < 1 s; ordered; inside rally spans) | **V** 211 hits outside any `Rally` interval; 26 inside `replay` intervals; 0 ranges invalid; 0 beyond the video end | **V** 0 end-before-start, 0 outside its rally, 0 out of order; 1 hit without integer frames |
| duplicate events | **V** 0 | **V** 0 identical frames; 4 hits within 5 frames of the previous | **V** 0 (same frame + player) |
| player-overlap groups (leakage) | **V** 2 groups: {M1, M2} share players, {M3} | **V** 9 teams, 7 matches → 2 groups (5 + 2) | **V** 70 players, 7 groups, the largest spanning 45 videos |
| cross-dataset overlap | **V** 4 of S²'s 10 player surnames also appear in BFMD doubles file names (at least two pairs in both) | (same) | — |

**Documentation claims not borne out by the local package:**

- **The BFMD page says** "19 full matches … four BWF World Tour Super-level events in 2025", and that bounding boxes cover "both singles and doubles".
- **The local package's own README** dates the doubles matches to 2023–2024. It says doubles carry only generic hit / bounce / net-hit timelines: "No other annotation categories yet".
- **No doubles box, pose or shuttle file exists locally.** A newer release may differ; it was not fetched.

## 3. Licences, video rights and production eligibility (recorded separately)

| | annotations | video | production eligibility |
|---|---|---|---|
| **S²** | **none declared** (no LICENSE file; the README is not a grant) | BWF YouTube broadcasts; **not in the repository**; rights review required | **blocked** |
| **BFMD** | **no licence file** in the package or on GitHub. The dataset page: *"provided solely for non-commercial academic research and must not be redistributed"* | the page: *"The authors do not own the rights to the videos … All video content belongs to BWF TV"*. 19 videos sit locally; how they were acquired is a separate exposure (earlier project assessment) | **`LICENSE_BLOCKED`** (`reports/bfmd_rights_assessment.md`) |
| **FineBadminton-20K** | `apache-2.0` in the Hugging Face **card metadata only**; no LICENSE / NOTICE file in the dataset repository | BWF broadcasts with no rights grant (`reports/FINEBADMINTON20K_LICENSE_PROVENANCE.md`) | **`LICENSE_BLOCKED`** |

**Public availability is not rights clearance.** No rights-review decision exists for any of these videos.

## 4. Fit with the event contract and classifier inputs

**The project's reference schema is `doubles_stroke_evaluation_manifest/1`.** Each doubles event there needs:

- a **blind hitter box** (`PERSON_BOX`);
- a stroke label in the classifier's taxonomy;
- rights and consent references for the session;
- two annotators and an adjudicator.

**The runtime event** (`doubles_stroke_event/3`) carries a tracker `track_id`, never a dataset identity.

| | conversion needed | blocked by |
|---|---|---|
| S² → manifest | hitter letter → runtime track via `s2_dataset.map_slots_to_tracks` (feet ↔ tracker foot point, uniqueness and per-rally consistency), then a box; strokes kept verbatim (15 S² types; **no mapping** into the nine production classes, and 33–36 % have no verbatim BST counterpart) | no video; no rights; S²'s labelling protocol is not the project's two-pass blind protocol |
| BFMD doubles → manifest | hit frames → candidate events | **no hitter, no stroke** to convert. The hits could only score hit-event **timing** in doubles |
| FineBadminton → manifest | — | singles only; `hitter` is a half; labels are spans (not contacts, earlier audit) |
| any → BST input | per-frame poses and positions from the video; two players | BST is two-player; no verified checkpoint (`S2_DOUBLES_TRAINING_READINESS.md` §2) |

**No incompatible label was mapped silently.** Every source label is kept verbatim.

## 5. Splits

| | defensible split? |
|---|---|
| S² | match + shared-player groups → **TRAIN {M1, M2} / HELDOUT {M3}**; no player-disjoint DEV |
| BFMD doubles | 2 team groups (5 and 2 matches) → TRAIN / HELDOUT only; no DEV. And there are **no labels to split** for strokes or hitters |
| FineBadminton | 7 player groups dominated by one of 45 videos: a split by match is not player-disjoint, and grouping leaves very unequal partitions. Singles anyway |
| combined S² + BFMD | the same pairs appear in both, so grouping must cross datasets |

## 6. Recommendation per dataset

| dataset | recommendation | why | what would change it |
|---|---|---|---|
| **S²** | **unsuitable for the current objective** (keep as the label-design reference) | the only source where a four-player hitter and a stroke coexist per event (1,907), but no video and no licence; 3 matches | an annotation licence; lawful video; a rights decision per video; far more matches |
| **BFMD** | **supplementary perception data only** (doubles **hit-timing** reference for the contact detector), research-scope | 5,450 doubles hits with video, but no hitter and no stroke; `LICENSE_BLOCKED` for production; non-commercial, no-redistribution terms | a licence from the authors **and** a BWF rights basis; hitter and stroke labels on the doubles hits |
| **FineBadminton-20K** | **unsuitable for the current objective** | singles only (V: 70 / 70); BWF video `LICENSE_BLOCKED` | none for doubles. Its singles strokes could only ever be supplementary, and are rights-blocked too |

**The four-player stroke classifier still needs first-party, consented, rights-cleared doubles footage**, labelled under the project's protocol: `FOUR_PLAYER_STROKE_TRAINING_PLAN.md`.

## 7. Commands and outcomes

```
.venv313/Scripts/python.exe -X utf8 scripts/doubles_dataset_inspect.py --write   # exit 0
.venv313/Scripts/python.exe -X utf8 scripts/s2_doubles_inspect.py --write         # exit 0
.venv313/Scripts/python.exe -X utf8 tests/test_doubles_dataset_inspection.py      # 7 / 7
.venv313/Scripts/python.exe -X utf8 tests/test_s2_doubles_dataset.py              # 12 / 12
```

**Outputs** (aggregate, pseudonymous):

- `outputs/stroke_classification/doubles_datasets/inspection.json`;
- `outputs/stroke_classification/s2_doubles/inspection.json`.
