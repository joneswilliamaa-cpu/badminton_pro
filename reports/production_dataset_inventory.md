# Production dataset inventory

Every figure below was counted from the repository, not read from a directory name or a previous report.

## Sources

| source | files | images | videos | stroke records | matches | labels | media | licence | can contribute |
|---|---|---|---|---|---|---|---|---|---|
| BFMD | 142 | 0 | 19 | 16751 | 19 | 12 | yes | `LICENSE_BLOCKED` | **no** |
| ShuttleSet22 | 142 | 0 | 0 | 52356 | 58 | 19 | **no** | `REVIEW_REQUIRED` | **no** |
| S2 | 219 | 1 | 0 | 1907 | 3 | 15 | **no** | `LICENSE_UNKNOWN` | **no** |
| RoboflowPoseKeypoints | 4162 | 4157 | 0 | 4785 | 0 | 7 | **no** | `REVIEW_REQUIRED` | **no** |

## Why each source cannot currently contribute

### BFMD

- **path**: `dataset/BFMD_data`
- **declared licence**: NO_SPDX_LICENCE_DECLARED
- **licence status**: `LICENSE_BLOCKED`
- **licence evidence**: The dataset page states the data is provided solely for non-commercial academic research and must not be redistributed; video copyright belongs to BWF TV. The GitHub repository carries no licence file. Recorded in BFMD_DATASET_MANIFEST.json.
- **commercial training permitted**: no
- **media available**: yes
- **temporal information**: contact frame + 30 fps video
- **rows with a constructible 31-frame window**: 16751 (of which **8791 carry a canonical stroke label** and 7960 carry none)
- **blocking**: `license_status=LICENSE_BLOCKED`

- **source labels** (12): `block`, `clear`, `drive`, `drop`, `flick_serve`, `lift`, `net_kill`, `net_shot`, `press`, `push`, `serve`, `smash`

### ShuttleSet22

- **path**: `data/shuttleset22`
- **declared licence**: MIT (annotations)
- **licence status**: `REVIEW_REQUIRED`
- **licence evidence**: MIT, Copyright (c) 2022 Wei-Yao Wang, verified at the repository root. That covers the ANNOTATION layer only. The corpus ships no video, and no rights in the underlying broadcast footage are established anywhere.
- **commercial training permitted**: **not established**
- **media available**: no
- **temporal information**: frame numbers present but no video
- **rows with a constructible 31-frame window**: 0 (of which **0 carry a canonical stroke label** and 0 carry none)
- **blocking**: `no constructible 31-frame window`, `license_status=REVIEW_REQUIRED`

- **source labels** (19): `切球`, `勾球`, `小平球`, `平球`, `後場抽平球`, `挑球`, `推球`, `撲球`, `擋小球`, `放小球`, `未知球種`, `殺球`, `發短球`, `發長球`, `過度切球`, `長球`, `防守回抽`, `防守回挑`, `點扣`

### S2

- **path**: `badminton_dataset/raw/s2_doubles`
- **declared licence**: NONE_DECLARED
- **licence status**: `LICENSE_UNKNOWN`
- **licence evidence**: No licence file and no licence statement in the README. Absence of a licence is not permission.
- **commercial training permitted**: **not established**
- **media available**: no
- **temporal information**: frame numbers present but no video
- **rows with a constructible 31-frame window**: 0 (of which **0 carry a canonical stroke label** and 0 carry none)
- **blocking**: `no constructible 31-frame window`, `license_status=LICENSE_UNKNOWN`

- **source labels** (15): `切球`, `小平球`, `平球`, `後場抽平球`, `挑球`, `推撲球`, `擋小球`, `放小球`, `殺球`, `發短球`, `發長球`, `網前小球`, `長球`, `防守回抽`, `防守回挑`

### RoboflowPoseKeypoints

- **path**: `dataset/Badminton-Pose-Estimation-Keypoints.v1-badminton-pose.coco`
- **declared licence**: CC BY 4.0
- **licence status**: `REVIEW_REQUIRED`
- **licence evidence**: README.dataset.txt declares CC BY 4.0. That is the uploader's declaration about the export. The export documents no provenance for the underlying frames, so rights in the imagery itself are not established.
- **commercial training permitted**: **not established**
- **media available**: no
- **temporal information**: no temporal information
- **rows with a constructible 31-frame window**: 0 (of which **0 carry a canonical stroke label** and 0 carry none)
- **blocking**: `no constructible 31-frame window`, `license_status=REVIEW_REQUIRED`

- **source labels** (7): `BackHand`, `ForeHand`, `Lift`, `NetShot`, `ReadyPosition`, `Service`, `Smash`

