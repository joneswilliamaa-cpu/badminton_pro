# External stroke models: audit of two repositories

**Report version:** 1 (2026-10-14, round 10).

**Result: neither repository gives the project a stroke model it can use. Three models were found, and none may be run.**

| | model | where | outcome |
|---|---|---|---|
| A | single-frame image classifier (a CNN) | `deepaktalwardt/badminton-pose-analysis` | **`INCOMPATIBLE`** |
| B | BST transformer | `RichardPinter/badminton_shot_type` | **`ARCHITECTURE_REFERENCE_ONLY`** |
| C | pose-only LSTM | `RichardPinter/badminton_shot_type` | **`BLOCKED_PERMISSION`** |

- **The first repository contains no LSTM and no transformer.** Its classifier looks at one grey image of one player. It has no temporal window and takes no pose.
- **The BST transformer in the second repository is the same network this project already holds.** Its model class matches the project's own vendored copy of BST line for line. The repository contains no BST weights, although its README says it does.
- **The LSTM is the only model whose weights are actually in a repository.** Nothing licenses them, and they were trained on broadcast matches.

**No external weight file was fetched, opened or run. Nothing was installed. No accuracy was measured.**

**How to read the labels:** CONFIRMED (read in the repository's files at the commit named below), CLAIMED (stated in a README or report, not reproduced), NOT VERIFIED (could not be established from the files).

## 1. What was inspected, and how

| | repository 1 | repository 2 |
|---|---|---|
| address | `github.com/deepaktalwardt/badminton-pose-analysis` | `github.com/RichardPinter/badminton_shot_type` |
| commit read | `64626a07d225dadbd27a728688de9227fd53f662` (2021-12-28) | `e8341d71cd5a27c747094af27c4e9512ab2dbc25` (2025-10-08) |
| history | 21 commits; 4 branches | 16 commits; 2 branches |
| files in the tree | 79 | 51 |
| licence file | **none, in any branch** | **none at the top level**; one inside `models/bst/` |
| licence reported by GitHub | none | none |

**Method.** Each repository was cloned without file contents, into a scratch folder outside this project. Source, README, config, notebook and report files were then read one by one. Weight files were left unfetched; their sizes and git blob ids come from the tree listing.

**One document was read only in part:** repository 1's six-page PDF report. No PDF reader is installed, so its text was pulled from the file's compressed streams. The abstract, method and results text is legible; figures and tables are not.

## 2. Candidate A: single-frame image classifier (repository 1)

**Outcome: `INCOMPATIBLE`.**

| # | question | finding | status |
|---|---|---|---|
| 1 | architecture, input | a Keras convolutional network; input `(1, 128, 128, 1)`: one grey image, resized, divided by 255 (`classifier/shot_inference.py`, lines 10–18). The notebook defines one network (cell 5) and prints the summary of a different saved one (cell 10, 3,714,788 parameters). Which of the two the committed file holds | CONFIRMED input; file contents NOT VERIFIED |
| 2 | temporal window | none. One frame per decision | CONFIRMED |
| 3 | pose | not an input. A separate stage estimates pose with OpenPose and compares skeletons to two professionals; it does not classify | CONFIRMED |
| 4 | players | one player, cropped from the frame by a person detector | CONFIRMED |
| 5 | shuttle, court | not used by the classifier | CONFIRMED |
| 6 | missing data | no handling; without a crop there is no input | CONFIRMED |
| 7 | classes | `smash`, `drop`, `defense`, `backhand` (`classifier/inference.py`, line 13). "Drop" means a net-drop return. "Defense" and "backhand" are not stroke types in this project's taxonomy | CONFIRMED |
| 8 | checkpoint | `saved_model/shot_classifier`, 43,527,728 bytes, git blob `234b1f62a4158f871cc545320c3c03cd26c43c53`. In the repository. Not fetched; no sha256 computed. No licence covers it | CONFIRMED present; permission absent |
| 9 | data, split, metrics | 1,162 frames (360 / 483 / 186 / 133) cut from YouTube broadcasts of named professionals. A random 80 / 20 split of frames; the same 20% serves for early stopping, for choosing the checkpoint, and as the "test". Three different figures: README "over 93%" (line 25), notebook 0.910, PDF report 84% | figures CLAIMED; none verified |
| 10 | environment | Python 3.5; a Keras interface that current Keras has removed (`predict_classes`, `set_image_dim_ordering`); TensorFlow and Keras are not installed here | CONFIRMED |

**Why it is incompatible, in one line each:**

- **It needs pixels.** The four-player pipeline hands a classifier tracked poses, a shuttle trajectory and a court, not image crops.
- **It has no time.** A stroke is classified here from a window around a contact; this model sees one frame.
- **Its classes are not the project's.** Two of four are not stroke types, and mapping is prohibited by the production taxonomy in any case.

**The README's "over 93%" is the last training accuracy in the notebook (0.9354), not a test result.** The notebook's own hold-out figure is 0.910, on frames drawn at random from the same videos as the training frames.

## 3. Candidate B: BST transformer (repository 2)

**Outcome: `ARCHITECTURE_REFERENCE_ONLY`.**

### 3.1 It is the network the project already has

`models/bst/models/bst.py` (3,130 lines) holds 21 experimental classes, `BST` to `BST_8_2`. Its first line reads "Writen by Jing-Yuan Chang", the author of the original BST repository. The pipeline uses `BST_8` (`pipeline/run_bst_on_triplet.py`, lines 13 and 105).

**`BST_8` was compared line by line with `BST_CG_AP` in this project's `src/stroke_bst/model.py`**, which was vendored from the original repository in an earlier round. After removing comments and whitespace, the only differences are:

- line wrapping;
- the helper that gives three position embeddings their starting values (training-time only);
- one equivalent way of splitting a tensor into its three streams.

**Layer names, shapes, order and arithmetic are the same.** `BST_8` is an earlier name for the published `BST_CG_AP`. The repository adds no architecture the project lacks.

### 3.2 The ten questions

| # | question | finding | status |
|---|---|---|---|
| 1 | architecture, input | four tensors (`bst.py`, lines 2873–2878): pose `(b, t, n, in_dim)`, shuttle `(b, t, 2)`, positions `(b, t, n, 2)`, clip length `(b)`. As run: `t` = 100, `n` = 2, `in_dim` = 72 (17 joints + 19 bones, × 2). More than two people raises an error (line 2808) | CONFIRMED |
| 2 | window, sampling | 100 frames. Training pads short clips with zeros and passes the true length so padding is ignored (`dataset.py`, line 55). The inference script instead repeats the last frame and declares all 100 frames real (`run_bst_on_triplet.py`, lines 25–34 and 92) | CONFIRMED; effect not measured |
| 3 | pose format | COCO-17 from MMPose. Each joint is taken relative to the player's box corner and divided by the box diagonal; a zero stays zero (`preprocessing/prepare_train.py`, lines 122–152). 19 bone vectors are appended (`dataset.py`, lines 40–52) | CONFIRMED |
| 4 | players | **a fixed two-player layout**, far player first (`prepare_train.py`, lines 260–262). This repository replaced the original in-court test with "select the 2 largest people by bounding box area" (lines 167–208) | CONFIRMED |
| 5 | shuttle, court | both required. Shuttle from TrackNetV3, divided by the frame size. Positions are the feet through a court homography. With no homography the script substitutes an identity matrix as a "dummy court" (`process_single_video.py`, lines 133 and 267) | CONFIRMED |
| 6 | missing data | a frame without two chosen players becomes zeros for both (`prepare_train.py`, lines 273–276). No presence flag | CONFIRMED |
| 7 | classes | two variants. 35: 17 stroke types for each court side, plus `none` (`dataset.py`, lines 10–37). 6: `net`, `smash`, `lob`, `clear`, `drive`, `drop`, "for bottom court" (`run_bst_on_triplet.py`, line 20) | CONFIRMED |
| 8 | checkpoint | **none in the repository.** See 3.3 | CONFIRMED absent |
| 9 | data, split, metrics | ShuttleSet (`prepare_train.py`, line 812; README credits). `models/bst/README.md`, lines 103–105: accuracy 60.1%, top-2 77.5%, macro-F1 0.48, for 35 classes. No log, split definition or evaluation output is in the repository | figures CLAIMED |
| 10 | environment | PyTorch is installed here. The model file imports `positional_encodings` and `torchinfo`, and the preprocessing needs MMPose, MMCV, MMDetection and TrackNet weights: none is installed. One loader opens weights with full unpickling (`run_bst_on_triplet.py`, line 114) | CONFIRMED |

### 3.3 Weights and licence

- **The top README says "All weights are included in the repository"** (line 62) and names `bst_8_JnB_bone_bottom_frontier_6class.pt`.
- **The tree contains no `.pt` file.** `.gitignore` excludes `*.pt`, and no commit on either branch ever added one.
- **`models/bst/README.md` points to a Google Drive folder** and still carries template text ("Replace `YOUR_BST_WEIGHT_ID`…"). The folder was not opened. No checksum or terms are stated.
- **The licence text does not carry the original author's notice.** `models/bst/LICENSE` is MIT with "Copyright (c) 2024 Badminton Stroke Classifier Contributors". The code files say they were written by Jing-Yuan Chang and modified from TemPose. The original BST repository's licence, as vendored here, is MIT, "Copyright (c) 2025 Jing-Yuan Chang".
- **Any weights would have been fitted on ShuttleSet**, which describes BWF broadcasts. This project treats that footage as licence-blocked.

### 3.4 Why "reference only"

1. **Nothing to reuse that the project lacks.** The network is already vendored from its original source, with the original licence.
2. **No weights exist here to assess.**
3. **Two players are built into the input.** A doubles frame can only be fed by choosing two of four people. This repository's own rule, the two largest boxes, would usually pick the near pair.
4. **Use of any weights would be blocked on permission.**

## 4. Candidate C: pose-only LSTM (repository 2)

**Outcome: `BLOCKED_PERMISSION`.**

| # | question | finding | status |
|---|---|---|---|
| 1 | architecture, input | Keras: zero-masking, two LSTM layers of 256, a 6-way softmax (`models/lstm/shot_classifier.py`, lines 117–124). Input `(N, T, 26)`: 13 keypoints × (x, y) per frame | CONFIRMED in code; the committed file's own shape NOT VERIFIED |
| 2 | window, sampling | README: 41 frames. Code pads each batch to its longest shot (lines 140–173). The conversion script keeps the centre 41 of 100 (`convert_bst_to_lstm.py`, lines 187–209). The live script uses every frame of the clip | CONFIRMED; inconsistent between paths |
| 3 | pose format | COCO-17 without eyes and ears, same order (`convert_bst_to_lstm.py`, line 55). Coordinates are multiplied by 15 and cut to whole numbers (`match_loader.py`, lines 245–252) | CONFIRMED |
| 4 | players | **one player.** Live: the player slot with the most frames (`run_video_classifier.py`, lines 148–160). Evaluation conversion: always the first of the two BST players, for every label (`convert_bst_to_lstm.py`, lines 316–317) | CONFIRMED |
| 5 | shuttle, court | neither is an input | CONFIRMED |
| 6 | missing data | a missing keypoint is 0.0; a frame with no keypoints is dropped, so time gaps close up (`run_video_classifier.py`, lines 192–210). Only an all-zero frame is masked | CONFIRMED |
| 7 | classes | `clear`, `drive`, `drop`, `lob`, `net`, `smash` (`app.py`, line 49) | CONFIRMED |
| 8 | checkpoint | **in the repository:** `weights/15Matches_LSTM.h5` and `.keras`, the same 1,596,912 bytes (git blob `1e5d882dbe76da840e5924556e36df3fb2e5c345`), and a `.zip` (blob `a3d9d7d88ffc78c8455d04a8c4e4317a4c462325`). Not fetched; no sha256 computed | CONFIRMED present |
| 9 | data, split, metrics | "Trained on 15 professional badminton matches"; dataset credited as ShuttleSet (`models/lstm/README.md`, lines 112 and 184). Training keeps the checkpoint with the lowest **training** loss, with no validation data (`shot_classifier.py`, lines 127–132). An evaluation script exists; no result is recorded. The README's performance table says "Good" | no metric exists to verify |
| 10 | environment | needs TensorFlow and Keras (absent), Ultralytics (absent), and pins scikit-learn 1.4.2 "to match the trained model" (1.9.0 here). The loader carries a workaround for a Keras 2 to Keras 3 mismatch (`shot_classifier.py`, lines 76–84) | CONFIRMED |

### 4.1 Permission

- **No licence covers the LSTM code or weights.** The top README says only "See individual component licenses" (line 308). The one licence file sits inside `models/bst/`. The LSTM's README says "Part of the BST-Badminton-Stroke-type-Transformer project" (line 186). GitHub reports no licence.
- **The training footage is professional broadcast matches.** No statement of rights to it is given.
- **Being able to fetch the file is not permission to run it.**

### 4.2 Three defects that would matter even with permission

**All CONFIRMED by reading the code. Their effect on accuracy is not measured.**

1. **Training and prediction scale the input differently.** Training divides the whole array by its largest value (`shot_classifier.py`, line 112). Prediction does not (lines 181–188).
2. **The input's units depend on the path.** The live script feeds pixel coordinates (`badmintonplayeranalysis_main.py`, line 108). The evaluation conversion feeds box-relative values between 0 and 1. After "× 15, cut to a whole number" these are different ranges. Which one the committed weights were trained on is NOT VERIFIED.
3. **The player is not chosen by who hit.** Live, it is whoever has more frames. In the evaluation conversion it is always the far player, including for strokes labelled as the near player's.

## 5. Class names against the project's taxonomy

**The project's production taxonomy has nine classes** and prohibits mapping any outside label into them (`config/stroke_taxonomy.production.json`).

| project class | A (4 classes) | B and C (6 classes) | B (35 classes) |
|---|---|---|---|
| smash | `smash` | `smash` (includes wrist smash) | `smash`, `wrist smash`, per side |
| drop | `drop` = net-drop return | `drop` = passive drop, drive variant, cross-court net shot | `drop`, `passive drop`, per side |
| clear | — | `clear` | `clear`, per side |
| drive | — | `drive` (includes push, rush, defensive drive) | several, per side |
| lift | — | `lob` | `lob`, `defensive return lob`, per side |
| net shot | — | `net` (includes plain drop, short service, long service) | `net shot`, `return net`, `cross-court net shot`, per side |
| high serve, flick serve, low serve | — | none; serves fall inside `net` | `short service`, `long service`, per side |

**The six-class grouping is read from `models/lstm/convert_bst_to_lstm.py`, lines 96–116.** That script cites a mapping file that is not in the repository, and its list of 19 base types does not match the 17 in `dataset.py`. Whether the BST 6-class weights used the same grouping is NOT VERIFIED.

**Shared names do not mean shared classes.** No mapping is proposed.

## 6. What this audit does not establish

- The contents of any weight file: none was opened.
- Any accuracy: none was measured, and none of the published figures comes with a reproducible split.
- The terms of the Google Drive folder: it was not opened.
- The PDF report's figures and tables.
