# Four-player stroke classification: model and data audit

**Date:** 2026-10-12 (evening).

**Verdict: no eligible model. No eligible dataset.**

This audit extends:

- `DOUBLES_STROKE_CLASSIFICATION.md` §2 (round 1);
- `DOUBLES_STROKE_CLASSIFICATION.md` §15.2 (round 2).

**What was inspected, and how:**

- **GitHub repositories:** metadata-only clones (`git clone --filter=blob:none --no-checkout`, then `git ls-tree` and `git show HEAD:<file>`). Source text, READMEs, configs and label CSVs were read. **No weight blob was downloaded.**
- **Hugging Face:** the public API (`/api/models`, `/api/datasets`) and small text files (`config.json`).
- **Zenodo:** the record page.
- **Nothing was loaded or executed.** No footage was sent anywhere.

## 1. Four capabilities, kept apart

| capability | meaning |
|---|---|
| **H**: hit-event detection | *when* the shuttle was struck |
| **S**: stroke classification | *what* stroke it was |
| **I**: hitter identification | *who* (which of the visible players) struck it |
| **D4**: four-player stroke classification | S and I for any of four players in doubles |

**Four tracked player ids** (this project's RF-DETR + ByteTrack) give none of H, S or I by themselves.

## 2. The ten requested sources

| # | source | pinned | H | S | I | D4 | weights | licence: code / weights / data | rights status here |
|---|---|---|---|---|---|---|---|---|---|
| 1 | [S² Doubles Dataset](https://github.com/HuangYuHsien/S2DoublesDataset) | `c9168210e13f4869cbc8ebf47f9bc671b056cbab` (2023-04-17) | labels | **labels** (15 types) | **labels: hitter A/B/C/D** | dataset only | none (not a model) | **no licence file** / — / labels unlicensed | `RIGHTS_REVIEW_REQUIRED`: video is "fetched from BWF YouTube channel" |
| 2 | [BST](https://github.com/Va6lue/BST-Badminton-Stroke-type-Transformer) | `fb9b310bf4c8a8e3d89c75e61bc06a7ac3de62df` (unchanged since the morning) | no | yes (25 / 35 / 18 classes, hitter side) | side only | **no**: two slots | Google Drive folders, **no checksum** | MIT / **none stated** / ShuttleSet `NOT_DECLARED`, BadmintonDB `LICENSE_BLOCKED` | `LICENSE_BLOCKED` / review required |
| 3 | [3DShuttleTracking](https://github.com/BrindaS42/3DShuttleTracking) | `af05d3b2032cc06712105f1c8014f5eec19aae17` (2026-04-30) | segmentation | yes ("5D fusion", BST-CG, 2D + 3D) | near / far | **no**: two players | Google Drive, **no checksum** | **no root licence** (TrackNet's licence copy only) / none / ShuttleSet | review required; **its pipeline calls the Roboflow and Hugging Face APIs**, so footage would go to external services |
| 4 | [VideoMAE badminton](https://huggingface.co/yexter/videomae-base-Badminton_strokes-finetuned-stroke-classification) | `30c47925960db54542fec535fe80960cb1230067` (2025-01-16) | no | yes: 11 labels (`Silence`, clear, defense, drop, flatdrive, lift, netkeep, nettap, push, serve, smash); whole 16-frame clip, 224² | **no** | **no** | `model.safetensors`, 86.2 M parameters (not fetched) | — / **CC BY-NC 4.0** / "an unknown dataset" | not usable: **non-commercial**, unknown training data |
| 5 | [Badminton-hit-detection](https://github.com/kwyoke/Badminton-hit-detection) | `7dad97e2da86332158319451ec5c2ab1a1f4a289` (unchanged) | **yes**: no-hit / near-hit / far-hit | no | side only | no | TensorFlow checkpoint in the repository (hashes in round 1 §3) | **none** / none / professional broadcast + amateur sets (no licence) | not usable |
| 6 | [TemPose](https://github.com/MagnusPetersenIbh/TemPose-BadmintonActionRecognition) | `b9ddec535864d950827f97ae3a86eaba42e6af65` (unchanged) | no | yes (13 classes, incl. non-strokes) | top / bottom | **no**: `forward` hard-wires two position streams | **none published** | MIT / — / 2012 Olympics broadcasts | not usable |
| 7 | [FineBadminton-20K](https://huggingface.co/datasets/iLearn-Lab/Finebadminton-20K) | `72cae601e08c83ee8ec7e19f8fd7850e9158af7d` (2026-04-02) | spans | labels (hit type + subtypes) | labels (player per stroke) | **singles** | dataset only | card metadata `apache-2.0`, **no LICENSE file** in the dataset repository | `LICENSE_BLOCKED` (BWF broadcast video; earlier project audit) |
| 8 | [Fine-Badminton](https://zenodo.org/records/20292976) | Zenodo record 20292976, v1.0 (2026-05-19) | temporal localisation | labels (29 categories) | **no** player identity | **singles** | dataset only | record states CC BY 4.0 **and** "solely for non-commercial academic research"; YouTube broadcast video, "copyright remains with respective content owners" | `RIGHTS_REVIEW_REQUIRED`: the terms contradict each other; broadcast |
| 9 | [BaddieVision](https://github.com/MaxLinCode/BaddieVision) | `7bc6d1cdbb05e90e613b1e9b665540ec579dbe58` (2026-09-10) | rally / in-play | yes (pose + shuttle features) | singles roles | **no** ("singles player pipeline") | **not committed** | MIT / none / private dataset | nothing to integrate |
| 10 | [Intelligent Badminton Insights](https://github.com/nj301365/Intelligent-Badminton-Insights) | `6209be79274870f0a9bece7869be7e3773dacfc1` (2026-05-17, one commit) | no | notebooks (3D-CNN, MobileNetV2, dense NN) | no | **no** (title: "in Singles Badminton") | Google Drive links, no checksum | **none** / none / re-hosts ShuttleSet and VideoBadminton on Drive | not usable |

**Also audited earlier today** (§2 of the round-1 and round-2 reports):

- BSDPose: single-person; no weights; AGPL Ultralytics.
- badminton_double_analysis (Baek & Yun, `8ac12fb`): **per-player hit detection in doubles (H + I)**, but no stroke type and no licence.
- JVC (Hugging Face `564159a0…`): 9-way strokes; no licence; FineBadminton-20K.
- badminton_shot_type (`e8341d7`): no root licence; its BST weight is absent from the repository.
- shinbkb (`de39838`): no weights.
- TemPose-TF-ASF, and a football spotting paper.

## 3. Ranking

| rank | candidate | why it ranks there | what would make it usable |
|---|---|---|---|
| 1 | **S² Doubles Dataset** (as a *label design* reference, not data to train on) | the only source with **hitter identity among four players (A–D), stroke type, hit frames, all four players' positions and rally segments**: 1,907 shots in 6 sets (hitters 472–485 each). It shows that the labels the project needs can be collected | none for training here: its video is BWF broadcast, and it has no licence. Its **schema** informs `doubles_stroke_evaluation_manifest/1` |
| 2 | Baek & Yun doubles analysis | H + I for four players with ViTPose (the project's pose model) | a licence from the authors, plus evaluation on the project's own labelled doubles footage. Still no stroke type |
| 3 | BST | the strongest pose stroke classifier; adapter already built (`src/stroke_bst`, singles only) | weights with a checksum and written terms; a rights decision on their training data; and still singles only |
| 4 | VideoMAE, JVC | stroke classifiers (S) | VideoMAE is non-commercial; JVC has no licence and broadcast training data. Neither attributes a hitter |
| 5 | everything else | singles, no weights, no licence, or not a classifier | — |

## 4. Recommendation

**Do not integrate any candidate.** None provides D4 with a checkpoint whose integrity and terms can be verified, trained on data this project may use.

**The path forward is in-house training** (`FOUR_PLAYER_STROKE_TRAINING_PLAN.md`):

- use first-party, consented, rights-cleared footage;
- label it with S²-style per-shot fields (hit frame, hitter among four players, stroke), through the project's blind two-pass protocol;
- train a hitter-centric classifier on the project's own ViTPose sequences, in the production nine-class taxonomy.

## 5. Blockers

| blocker | owner of the decision |
|---|---|
| no four-player stroke checkpoint with verifiable integrity and written terms exists | external authors / owner |
| every public doubles source (S², Baek & Yun's evaluation, BWF / Olympic broadcasts) is broadcast footage, `RIGHTS_REVIEW_REQUIRED` or `LICENSE_BLOCKED` here | owner (rights) |
| no first-party labelled doubles data | owner |
| training is not authorised | owner |
