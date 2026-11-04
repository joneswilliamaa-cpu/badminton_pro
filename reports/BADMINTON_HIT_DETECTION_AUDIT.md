# Badminton hit detection (kwyoke): audit as a hit-event source

**Date:** 2026-10-12.

**Status: `NOT_ELIGIBLE` to run, evaluate or ship.** It is usable only as a documented **schema** for hit-event predictions. The adapter (`src/stroke_doubles/hit_event_adapter.py`) is tested on synthetic rows.

**Why not eligible:**

- no licence;
- a TensorFlow checkpoint with no published checksum;
- TensorFlow is not installed;
- training data built on broadcast footage;
- no eligible local data to evaluate on.

**Source:** [kwyoke/Badminton-hit-detection](https://github.com/kwyoke/Badminton-hit-detection) @ `7dad97e2da86332158319451ec5c2ab1a1f4a289` (2022-12-09).

**Evidence legend:**

- **V**: verified from the code at that commit (notebook code extracted as text; **no cell executed**);
- **D**: the README / report, not checked against data;
- **L**: observed on this machine;
- **A**: assumption;
- **Q**: unresolved.

## 1. What was inspected, and how

| item | how |
|---|---|
| repository | full clone (107 MB, including the weight files and `oral.pdf`) into the session scratchpad, **outside the project**. No file entered the repository |
| README | read in full |
| notebooks | `domain_rnn.ipynb`, `annotation_pipeline/organise_input_features.ipynb`, `hit_detection/process_pred_probs.ipynb`, `hit_detection/rule_baseline.ipynb`, `annotation_pipeline/player/{pose_bbox_detection,get_filtered_pose}.ipynb` and `annotation_pipeline/shuttle/tracknetv2.ipynb` were parsed as JSON. Their code cells were written to text and grepped; **none executed** |
| label tools | `datasets/label_toolV2.py`, `datasets/label_tool_bboxid.py`: read, not run |
| checkpoints | hashed with sha256; **not loaded** (§5) |
| datasets | pro, am_singles and am_doubles are on Google Drive; **not fetched**. None exists on this machine (L) |

## 2. The model (V unless marked)

| | |
|---|---|
| task | per-window classification, `class_vocab = ['nohit', 'hit_near', 'hit_far']` |
| window | `MAX_SEQ_LENGTH = 14` frames |
| training label | a window is a hit if a hit lies in its **last `NUM_RELAX = 6` frames** (`PRED_MID = False`). When both appear, `hit_near` wins (`1 if 1 in row else 2 if 2 in row else 0`) |
| training stride | `WIN_OVERLAP = 0.75` |
| features | `possible_feats = ['playerpos', 'pose', 'shuttle', 'shuttlepose', 'courtshuttlepose']`, dims 8 / 68 / 2 / 70 / 78. The code marks `shuttlepose` "the best": shuttle (x, y) + COCO-17 (x, y) for the near and the far player = 70 |
| network | Dense(32, relu) → GRU(32, sequences) → GRU(32) → Dropout(0.4) → Dense(3, softmax), in TensorFlow / Keras |
| pose source | mmpose top-down HRNet-W48 (COCO 384 × 288) on mmdet Faster R-CNN R50 boxes |
| shuttle source | TrackNetV2 (Keras) |
| missing data | a missing shuttle is encoded as **(0, 0)**, a real image corner, not as "missing". A missing player is an all-zero box with `vis = 0` |
| shuttle scaling | divided by the frame's width and height |
| training data | D: "only trained with professional broadcast singles videos"; the professional set is built on the TrackNetV2 dataset |
| known failure | D: "Mixing up of near and far player hits when camera angle is too wide" |

## 3. Classes: near / far is a court half, not a person (V)

**`player_hit` is a per-frame label:** 0, 1 or 2, aligned with `class_vocab` (1 = `hit_near`, 2 = `hit_far`). `rally_bound` marks serve (1) and rally end (2).

**Feature organisation names the two inputs `near` and `far`** (`combine_domain_into_x(…, id1, id2)`: `id1` → `near_*`, `id2` → `far_*`).

**For doubles, each rally is written TWICE:**

- `pair1` with ids 1 and 3;
- `pair2` with ids 2 and 4;
- **both with the same label file.**

So the doubles label never says which of the two same-side players hit. The model's output is the hitting side only.

**The bounding-box id tool** assigns ids `[1, 2]` for professional and amateur singles and `[1, 2, 3, 4]` for amateur doubles. Which id is near or far is fixed by annotation convention; it is not stored as a side.

**Conclusion: `hit_near` / `hit_far` is hit-event evidence plus a half.** It is never a hitter identity. The adapter maps it to a half **hint** and never to A / B / C / D (§6).

## 4. Postprocessing (V, `process_pred_probs.ipynb`)

| constant | value | meaning |
|---|---|---|
| `OFFSET` | 13 | "domain predictions lose the first 13 frames": prediction index *i* ↔ video frame *i* + 13 |
| `CONF_THRESH` | 0.95 | `naive` mode: a frame is a hit when its top probability exceeds this |
| `WINDOW_LEN` | 6 | `max` mode (the default): dynamic-programming hit placement over per-frame probabilities |
| min separation | `int(fps / 2)` | hits closer than half a second are merged |
| `FPS` | 30 | assumed, not read from the video |
| `IOU_THRESH`, `FRAME_RANGE`, `SHUTTLE_THRESH` | 0.05, 3, 25 | evaluation tolerance, merge range, rule-baseline threshold |

**Rule baseline:** a second-derivative threshold on the shuttle x / y track (`rule_baseline.ipynb`).

**Timing limitation (A, from the label rule):** a hit window means "a hit somewhere in the last 6 frames". The source's own frame placement is therefore uncertain by up to about 6 frames (200 ms at 30 fps). That is wider than this project's event tolerance (5 frames at 30 fps, `TOLERANCE_MS`). Its timing would have to be measured before it is trusted.

## 5. Checkpoints, provenance, dependencies, licence

| file | size | sha256 | status |
|---|---|---|---|
| `mm_weights/shuttlepose/150.data-00000-of-00001` | 185,715 B | `51b8c28dc4dc53a436877b911b8d343be742cc0000cfb963d3d0187fc51dfdc6` | TF checkpoint; **not loaded** |
| `mm_weights/shuttlepose/150.index` | 2,450 B | `d6b5311eeda461618396728276728212130a54a988bca7b883c5abcbc4b32666` | **not loaded** |
| `mm_weights/shuttlepose/checkpoint` | 65 B | `789cf338004cbb3719248ad4cba41861281fe38e162261f37b941eb303181342` | **not loaded** |
| `resnet_data/resnet_nov_15epoch_indv_clearnohit.pt` | 94,373,441 B | `24d65b0dfb38561dc71739e282cc3e1ddd56a8f42e3aaf70e76ed5908b83fa08` | a zip container (torch pickle): **never loaded**. A pickle can execute code when loaded |

**What was checked:**

- **checksums:** the authors publish none. The hashes above only identify what was cloned; they verify nothing;
- **licence:** **none** (no LICENSE file; the README grants nothing);
- **dependencies:** `google.colab`, `tensorflow` / `keras`, `mmpose`, `mmdet`, `mmcv`, TrackNet3, `imutils`, `moviepy`, `scikit-learn`, `scipy`, OpenCV, pandas. **TensorFlow, Keras and mmpose are installed in none of the three project environments** (L: checked in `.venv313`, `.venv-bench`, `.venv-gui`). Installing them was not attempted, and installing into `.venv313` is forbidden;
- **video rights:** the professional set derives from broadcast matches (D); the amateur sets' consent is undocumented (Q).

## 6. Input / output formats and the adapter mapping

**The source's output** is one label per frame (0 / 1 / 2) after postprocessing, or per-window softmax probabilities (`.npy`, 3 columns).

**The adapter's input:** `{frame, label ∈ class_vocab, score?}` rows. `frame` is in the source clip's numbering, after `OFFSET`. The caller declares `frame_offset` (clip start in the project video), and it is never estimated.

| source field | project field | rule |
|---|---|---|
| `frame` | `frame_index` | `frame + frame_offset`; a frame absent from the records is skipped (`FRAME_NOT_IN_RECORDS`) |
| `label = nohit` | — | counted, not an event |
| `label = hit_near` | contact anchor `side = bottom` (NEAR) | **hint only**: in a shot with a validated court, the other half's players become ineligible (`doubles_attribution` `OTHER_HALF`). It never selects a track |
| `label = hit_far` | `side = top` (FAR) | as above |
| `score` | `source_prediction.score` | kept beside the event as `SOURCE_SOFTMAX_UNCALIBRATED`; **never** the event's confidence |
| anything else | — | rejected and counted (`rejected_fields`) |

**The near = bottom assumption (A)** holds for the behind-the-baseline broadcast-style camera the model was trained on. It does not hold for a top-view drone (Drone_BD), where "near" has no meaning.

## 7. Phase F evaluation

**`NOT_EVALUATED`.** None of these was measured:

- hit-event precision / recall / F1;
- timing error;
- duplicates and misses;
- near / far accuracy.

**Why:**

- no eligible labelled local data;
- the model cannot be run (TF absent, checkpoint unverified, no licence).

**Not measurable even then:**

- A / B / C / D hitter accuracy: the source has no individual hitter labels in doubles;
- stroke accuracy: the source has no stroke labels.

`external_sources.hit_event_metrics` exists, uses the project's one-to-one matcher at `TOLERANCE_MS`, and is tested on synthetic frames only.

## 8. Tests, regression, protected files

See `FOUR_PLAYER_EVENT_ADAPTER_IMPLEMENTATION.md` §6–§8.

## 9. Limitations and next steps

**Limitations:**

- every performance claim in the README (mAP, generalisation to doubles) is documentation, unverified here;
- the model's near / far is reported by its authors to confuse sides under wide camera angles.

**Next steps (owner):**

1. Decide whether a TensorFlow environment separate from `.venv313` is acceptable.
2. Ask the authors for a licence and checkpoint checksums.
3. Only then consider measuring this source on project-owned, consented doubles footage with human hit labels.

## Correction (2026-10-12, later the same day)

**The row for `mm_weights/shuttlepose/checkpoint` in §5 is wrong.** It records 65 bytes and sha256 `789cf338…`. Those are the values of the file as Git checked it out on Windows, with line endings converted. They are not the repository's bytes.

**The repository's file** at commit `7dad97e2da86332158319451ec5c2ab1a1f4a289` is **63 bytes**, sha256 `209669ac4e04a9f8b82ff8b50eeda054b7a9773955caf50b93c24299fab29dca`.

**How it was found and checked:** the clone was checked out again with line-ending conversion off, and all 33 tracked files were compared with Git's own object ids (0 mismatches). The other three weight files are binary; their hashes in §5 are unchanged and correct. The file was never loaded, before or after.

**Current values for every file:** `outputs/stroke_classification/four_player/inventory.json` and `FOUR_PLAYER_DATA_INVENTORY.md`.
