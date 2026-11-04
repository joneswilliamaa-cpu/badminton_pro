# Four-player data inventory: what is actually on disk

**Report version:** 1 (2026-10-12, round 6).

**Result: no data from either source is on this machine.**

- **Drone_BD_ControlArea:** 0 videos, 0 per-frame CSVs, 0 control-area maps, 0 weight files.
- **Badminton hit detection:** 0 videos, 0 hit-label files, 0 pose / box / shuttle files, 0 feature or probability files.

**The only local material** is the two repository clones made for the earlier audit. They hold code, documents, four lists of sample names and four weight files. They sit in session scratch storage, outside the project and outside the approved dataset locations, and may not persist.

**Nothing was fetched, extracted, loaded or executed** to produce this inventory.

**Machine-readable form:** `outputs/stroke_classification/four_player/inventory.json` (every file, with sha256). Its content hash is `daf0c856e77308976240750f1b2a1ef2f0f58f7c534934728e6c86499f961db0`.

**Evidence legend:**

- **V**: verified here, from files on this machine;
- **D**: the authors' documentation, not checked against data;
- **A**: an assumption;
- **R**: a recommendation.

## 1. Where was searched (V)

| location | files walked | files matching either source's layout |
|---|---|---|
| project dataset folder `dataset/` | 27,331 | **0** |
| project dataset folder `badminton_dataset/` | 13,861 | **0** |
| external-dataset folder (outside the repository) | 219 | **0** |
| audit clone of Drone_BD_ControlArea (session scratch) | 20 | 20 (the repository's own files) |
| audit clone of Badminton hit detection (session scratch) | 33 | 33 (the repository's own files) |

**A second, name-only search** found nothing either. It looked for the sources' folder and file names (`datacsv`, `Study_Videos`, `All_videos`, `map_4players`, `maptarget`, `BD<n>/Rally-<n>`, `player_hit`, `am_doubles`, `am_singles`, `mm_weights`, `domain_rnn.ipynb` and similar) in:

- the whole project tree;
- the user's Downloads, Desktop and Documents folders (5 levels deep);
- the top three levels of the drive.

**How a file is attributed.** A file counts as a source's data only when its path has that source's own structure (for example `BD<n>/Rally-<n>/`, `datacsv/`, `player_hit/`). A folder with a common name such as `videos/` is never enough. An early draft of the rule matched any `videos/` folder and wrongly claimed 51 videos belonging to other datasets; that was caught on the real folders, fixed, and is now a test.

**The recorded data-access decisions were followed:**

- the project's earlier serve-dataset audit (`SERVE_DATASET_AUDIT.md`) records Badminton hit detection as `DO_NOT_USE`, and the serve-source registry records its rights status as `NO_DATA_RELEASED`;
- the round-5 audits recorded that nothing from either source should be fetched before the owner decides;
- no owner decision has been recorded since, and the footage-rights review log does not exist yet (0 decisions).

So nothing was fetched.

## 2. Drone_BD_ControlArea: item by item

**Repository:** [Ning-D/Drone_BD_ControlArea](https://github.com/Ning-D/Drone_BD_ControlArea), commit `14a6a74969f54adb57e013faa4fb24298794e985` (2023-12-11). All 20 tracked files match Git's object ids for that commit (V).

| requested item | on disk? | detail |
|---|---|---|
| video files | **no** | 0 files. D: on Google Drive (`Study_Videos`, `All_videos`) |
| rally CSVs and annotations | **no** | 0 files. D: on Google Drive (`datacsv`) |
| player boxes p1–p4 | **no** | 0 rows |
| shuttle coordinates | **no** | 0 rows. Frame convention known from code only: `frame` is 0-based per rally clip (V, `plot.py`) |
| control-area grids | **no** | 0 files. The loaders that read 56 × 112 grids are present; the code that builds the grids is not in the repository (V) |
| model weights | **no** | 0 files. D: a Google Drive link |
| architecture / configuration | **yes (code only)** | `model.py`, `main.py`, `configuration.py`, `visualize.py`, `plot.py`, five loaders |
| dataset version | commit above | no release tag, no version file |
| usage terms | **none** | no LICENSE file; the README grants nothing (V) |

**Files held (the audit clone), all complete and readable (V):**

| file | type | bytes | sha256 | what it is |
|---|---|---|---|---|
| `All.csv` | CSV | 301,504 | `269d7c697fbad3a5a3a830b0a0bdba8f54185a1b300531f71edd80afa47e7daf` | 13,454 sample **names**; original repository file |
| `Train_samples.csv` | CSV | 224,832 | `79c7d715ba0e1f77c7ac528b872009fe493eba0da56dc4f5abcebe2919f081b3` | 10,133 sample names |
| `Test_samples_control.csv` | CSV | 53,143 | `2151220ba2545658d9b6712c61c581abcade205d327d2b4b3bb7df1b4e5cfde6` | 2,439 sample names |
| `Test_samples_nocontrol.csv` | CSV | 12,001 | `bdfc924f913ebeb73ebc1f6a9513d4f49c3ebee383a51b7543b5debd0c43c454` | 378 sample names |
| 13 code files (10 `.py`, 3 `.pyc`) | code | 92,214 in total | in `inventory.json` | loaders, model, training and plotting code; not executed |
| `README.md`, 2 GIFs | documents | 21,960,082 in total | in `inventory.json` | documentation |

**The four lists hold names only**, such as `<session>_Rally-<n>_<k>.csv`. They contain no box, no shuttle point and no label.

## 3. Badminton hit detection: item by item

**Repository:** [kwyoke/Badminton-hit-detection](https://github.com/kwyoke/Badminton-hit-detection), commit `7dad97e2da86332158319451ec5c2ab1a1f4a289` (2022-12-09). All 33 tracked files match Git's object ids for that commit (V).

| requested item | on disk? | detail |
|---|---|---|
| videos | **no** | 0 files. D: `pro.zip`, `am_singles.zip`, `am_doubles.zip` on Google Drive |
| annotation files (hit labels, boxes, pose, shuttle) | **no** | 0 files |
| hit / no-hit prediction inputs (feature CSVs) | **no** | 0 files. D: a Google Drive folder |
| prediction outputs (probability arrays) | **no** | 0 files. D: a Google Drive folder |
| checkpoints | **yes, 4 files** | table below; hashed, **never loaded** |
| model definition | **yes (code only)** | `domain_rnn.ipynb` (GRU), `ResNet_baseline.ipynb` |
| dependencies | known from code | TensorFlow / Keras, mmpose, mmdet, TrackNetV2; none is installed in the project's three environments (V) |
| frame offset | known from code | prediction index *i* ↔ video frame *i* + 13 (V, `process_pred_probs.ipynb`) |
| timing tolerance | known from code | a hit window is "a hit in the last 6 of 14 frames", so the predicted frame is uncertain by up to 6 frames (V, `domain_rnn.ipynb`) |
| near / far convention | known from code | per-frame `player_hit`: 0 none, 1 near **side**, 2 far **side** (V) |
| preprocessing code | **yes (code only)** | `annotation_pipeline/` notebooks; not executed |

**Checkpoints held (model artefacts; V):**

| file | bytes | sha256 | readable | complete? |
|---|---|---|---|---|
| `mm_weights/shuttlepose/150.data-00000-of-00001` | 185,715 | `51b8c28dc4dc53a436877b911b8d343be742cc0000cfb963d3d0187fc51dfdc6` | yes | not checked: never loaded |
| `mm_weights/shuttlepose/150.index` | 2,450 | `d6b5311eeda461618396728276728212130a54a988bca7b883c5abcbc4b32666` | yes | not checked: never loaded |
| `mm_weights/shuttlepose/checkpoint` | 63 | `209669ac4e04a9f8b82ff8b50eeda054b7a9773955caf50b93c24299fab29dca` | yes | not checked: never loaded |
| `resnet_data/resnet_nov_15epoch_indv_clearnohit.pt` | 94,373,441 | `24d65b0dfb38561dc71739e282cc3e1ddd56a8f42e3aaf70e76ed5908b83fa08` | yes | not checked: a pickle, never loaded |

**Other files held:** 16 code files (14 notebooks, 2 labelling tools; 5,159,379 bytes), 12 documents (README, a PDF, 10 images; 12,020,317 bytes) and 1 `.gitignore`. Per-file hashes are in `inventory.json`.

**The authors publish no checksums.** The hashes identify what is on disk; they verify nothing about authenticity.

## 4. Correction to an earlier report (V)

**One hash recorded in round 5 was wrong.** `BADMINTON_HIT_DETECTION_AUDIT.md` and `DOUBLES_STROKE_CLASSIFICATION.md` listed `mm_weights/shuttlepose/checkpoint` as 65 bytes, sha256 `789cf338…`.

- **Cause:** Git on Windows had converted that text file's line endings when checking it out.
- **Correct value:** 63 bytes, sha256 `209669ac…` (table above).
- **Fix:** both clones were checked out again with conversion off, and every tracked file was compared with Git's object ids (0 mismatches in 53 files). A dated correction was appended to both reports; the originals are in the round-6 rollback folder.
- **Not affected:** the three binary weight files. Their hashes are unchanged.

## 5. Verified counts (V)

| | Drone_BD | hit detection |
|---|---|---|
| matches / sessions with data | 0 | 0 |
| videos | 0 | 0 |
| rallies | 0 | 0 |
| annotated frames | 0 | 0 |
| player annotations | 0 | 0 |
| shuttle annotations | 0 | 0 |
| hit events | 0 | 0 |
| individual hitter identities | 0 | 0 |
| stroke-class labels | 0 | 0 |
| missing / invalid / duplicate / ambiguous annotations | nothing to check | nothing to check |

**Numbers that are documentation, not local data (D):** the Drone_BD sample lists name 13,454 samples in 3,496 rallies and 86 sessions. No row behind those names is held.

## 6. Exactly what is missing

| source | missing | expected layout (from the repository's code) |
|---|---|---|
| Drone_BD | rally videos | `<session>/<Rally-n>/<k>.mp4` under `Study_Videos/` or `All_videos/` |
| Drone_BD | per-frame CSVs | `datacsv/<session>/<Rally-n>/<k>.csv` |
| Drone_BD | processed grid maps | `data_all/map*/<sample>.csv`, `data_all/maptarget/<sample>.csv` |
| Drone_BD | pretrained weights | the file linked from the README |
| hit detection | rally videos | `<set>/<match>/rally_video/<rally>.mp4` |
| hit detection | hit labels | `<set>/<match>/player_hit/<rally>.mp4_player_hit.csv` |
| hit detection | pose and boxes | `<set>_gtpose/<match>/<rally>_gtpose.csv` |
| hit detection | shuttle tracks | `<set>/<match>/ball_trajectory/<rally>_ball.csv` |

**Both pipelines stop here.** No substitute release was used and no local dataset was invented.

## 7. Reproducing this inventory

```
.venv313/Scripts/python.exe -X utf8 scripts/four_player_training_readiness.py --write
```

- `--extra-root LABEL=DIR` adds a folder such as an audit clone. Only the label is written, never the folder's path.
- The inventory is deterministic: the same files give the same `content_sha256` (tested).
- No absolute path, player name or annotation row is written.

**Environment (V):** Python 3.13.14, NumPy 2.4.4, PyTorch 2.13.0+cu126 (installed, not used), opencv-python-headless 4.10.0.84, Windows.
