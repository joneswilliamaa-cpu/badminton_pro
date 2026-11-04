# Four-player doubles stroke classification: deep audit and decision report

**Version:** 1 (2026-10-21). **Type:** read-only audit and decision report.

Nothing was trained, fine-tuned or loaded. No external checkpoint was fetched, and no blocked video had a frame decoded. No rights, taxonomy, permission or flag record changed. `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged (section 12).

**Evidence labels used throughout:**

- **[V]** verified on the local files during this audit;
- **[H]** a figure from an earlier project report, cited by file and not re-measured;
- **[P]** stated by the BST paper (arXiv 2502.21085 v4).

## 0. Answer in brief

1. **Do not start with BST pretrained weights.** They cannot be verified (Google Drive folders, no checksum, no terms) and were trained on BWF broadcasts this project treats as `LICENSE_BLOCKED`. BST is also structurally a **two-player, singles** model [P]. Adapting it means retraining the input stem and replacing the output head, so the pretrained value would be small even if it were permitted.
2. **The optimal path is a two-stage pipeline:**
   - **stage 1 (exists):** contact detection, then hitter attribution;
   - **stage 2 (to build):** a **hitter-centric pose + shuttle + court-position sequence classifier** (TCN or BST-sized transformer), trained from scratch on the project's own ViTPose / RF-DETR / homography features, through the existing governed training path.

   This extends `DOUBLES_STROKE_TRAINING_FEASIBILITY.md` (option A via option C). Nothing found here contradicts it.
3. **The bottleneck is not the classifier.** It is the missing supervision:
   - zero rights-cleared doubles video;
   - zero contact frames on it;
   - zero hitter labels linked to tracked people;
   - no approved taxonomy.

   The existing stage 1 also limits any end-to-end result: on doubles, contact recall is 0.56 and hitter-attribution coverage is about 0.07 [H].
4. **The taxonomy is unresolved and must be decided first.** The requested target is "six classes", but the requested list has **seven** labels. The data also shows that the seven fit doubles poorly:
   - **push/rush** is 11.7% of S² doubles shots and is not among the seven;
   - **clear** is 1.0% of S² shots and 0 of 926 labelled BFMD doubles shots.

## 1. Safety and state (before any inspection)

| check | result |
|---|---|
| other sessions | two peer sessions had the same brief. Both agreed in writing to make no writes while this audit ran |
| git | HEAD `bb4363a`; 591 status entries; this round adds `reports/FOUR_PLAYER_SIXCLASS_STROKE_AUDIT.md` and the records in section 12 |
| protected files | 59, unchanged (`dashboard_wiring_protection.py`; captures `demo_practice_before/after`, `sixclass_audit_after`) |
| regression | current record `annotation11_RUN_20261015T222720`: `VALID_PASS`, 66/66 modules, 3,060 passed, 4 pre-existing failures |
| flags | 7 rollout flags `false`, `LEGACY_ALL_OFF`, stroke classification `enabled: false` |
| release / training | `INTEGRATED_DISABLED` (`release_gates.evaluate`); `TRAINING_BLOCKED`, 0 of 8 gates (`four_player_training_readiness.py --check`, exit 3) |
| rights records | 0 rights declarations; 0 consent declarations; no rights-review log; no permission ledger; 1 registered reviewer with no permission; annotation contract, acceptance criteria and training requirements all `PROPOSED_NOT_APPROVED` [V] |
| audit chain | `audit_anchor.verify`: `OK`; the anchor journal is absent, as it was before the earlier incident [V] |

## 2. Verified inventory of local assets [V]

**Method:**

- Every video under the repository and `%LOCALAPPDATA%\badminton_pro\external_datasets` was hashed (sha256).
- Each file's container header was read (PyAV `av.open`: stream table only, **no frame decoded**).

**Totals:**

- **2,026 video files, 69.7 GB, 2,022 distinct byte identities.**
- **4 byte-identical copies:** 2 VideoBadminton clips stored twice, and 2 uploads also held in `validation_external/raw`, one of them licence-blocked.
- **1 unreadable file:** `outputs/stroke_multimodal/export`, 1.18 MB, `InvalidDataError`; not footage.

The per-file list (path, sha256, size, resolution, fps, duration) is in `outputs/stroke_classification/audits/sixclass_20261021/video_inventory.jsonl`.

| local folder | files | GB | hours | resolution / fps (most common) | what it is |
|---|---|---|---|---|---|
| `badminton_dataset/raw/videobadminton` | 1,872 | 0.39 | 0.69 | 1280×720 / 30 | VideoBadminton clips; **only two classes are local**: Short Serve 881, Long Serve 991 |
| `data/raw/broadcast` | 50 | 26.33 | 57.28 | 1280×720 / 25 or 30 | **41 ShuttleSet + 9 BadmintonDB singles matches**, fetched from BWF TV with yt-dlp; per-file provenance records: 49 `LICENSE_BLOCKED`, 1 `NEEDS_HUMAN_RIGHTS_REVIEW` |
| `badminton_dataset/raw/finebadminton` | 29 | 19.88 | 31.30 | 1280×720 / 30 | FineBadminton-20K (29 of 70 videos local), singles |
| `badminton_dataset/raw/fine_badminton_zenodo` | 10 | 6.47 | 10.72 | 1280×720 / 25 | Fine-Badminton (Zenodo), singles |
| `dataset/BFMD_data/videos` | 12 | 8.70 | 14.49 | 1280×720 / 30 | BFMD singles |
| `dataset/BFMD_data/videos_doubles` | 7 | 4.41 | 7.62 | 1280×720 / 30 | **BFMD men's doubles: the only local doubles footage with labels** |
| `outputs/uploads` | 7 | 0.71 | 1.01 | mixed | operator uploads |
| `validation_external/raw` | 6 | 1.58 | 2.13 | mixed | external validation candidates |
| others (`outputs/*`, `runs`, `benchmark`) | 33 | 1.24 | 0.36 | mixed | derived or annotated renders and tests: not source footage |

The rights registry covers only 5 of these files (2 `LICENSE_BLOCKED`, 3 `NEEDS_HUMAN_RIGHTS_REVIEW`). The content-hash index covers 53. **None is `RIGHTS_CLEARED`.**

### Annotation, hit-event and pose layers [V unless marked]

| source | labels | hitter | stroke | timing field | pose / tracks |
|---|---|---|---|---|---|
| **S²** (`external_datasets/S2DoublesDataset`, commit `c9168210`; a second clone at `badminton_dataset/raw/s2_doubles` has the same commit and byte-identical label files) | **1,907 shots, 207 rallies, 3 matches** (662 / 687 / 558) | `player` ∈ A–D on **all** 1,907 (A 485, B 473, C 477, D 472) | `ball_type` on all 1,907 (15 values, below) | `time` (hh:mm:ss) and `start_frame` / `end_frame` = **shot start and end, not contact** (README) | all four players' feet and the hit / return points (pixel), shuttle tracks; **no video, no pose** |
| **BFMD doubles** (7 matches) | **5,450 `hit`**, 634 rallies | **none** | **926 `shotType` choices, all in ONE match (D05)**, each on the exact frame of one of its 943 hits; the other 6 matches have none | point events (frame) | no box, pose, shuttle or court layer for doubles |
| **BFMD singles** (12 matches) | 11,749 stroke labels, 12 classes | (side) | yes | point events | BFMD's own pose / box / shuttle / court layers; the project's perception run exists for all 12 (`outputs/bfmd_analysis`) |
| FineBadminton-20K | 70 annotation files | court half [H] | hit type + subtype list; spans, not contacts [H] | span (median 26 frames) [H] | none local |
| Fine-Badminton (Zenodo) | 10 CSVs `start, end, label, location` | **no player column** | yes (60 labels [H]) | span | none |
| ShuttleSet / ShuttleSet22 labels | 142 ShuttleSet22 CSVs (`data/shuttleset22`) | top / bottom player | yes | `frame_num` = hit | 41 ShuttleSet broadcast videos are now local in `data/raw/broadcast` (blocked); which ShuttleSet22 label files they match was not re-checked |
| project analyses (`outputs/analysis`, 13) | AI outputs only: 6,659 frame records, 76 AI contact candidates | none | none | AI contact peaks | ViTPose COCO-17, tracks, shuttle, court. **5 analyses have ≥ 4 person rows in most frames (doubles candidates):** 362/810, 230/300, 2,629/3,600, 289/300, 289/300 |
| Drone_BD, kwyoke hit detection | **0 local files** [H, round 6] | — | — | — | — |

**Correction to an earlier claim.** `doubles-dataset-audit` (2026-10-12) recorded "BFMD doubles: hitter 0, stroke 0". The stroke count is wrong: one doubles match (D05) carries 926 stroke choices. The hitter count is right: there is no hitter field.

### S² labels in detail [V]

**Field meanings** (S² README):

- `server` is a **shot type code** (1 serve, 2 return, 3 dead ball), not a player;
- `player` is the hitter A–D;
- `backhand` is 0 forehand / 1 backhand.

The first shot of every rally (207) is labelled `發短球` 173 or `發長球` 34. Its `server` code is 1 in 198 rallies and **3 (dead ball) in 9**: an inconsistency to resolve before using `server`.

| `ball_type` | project gloss (`s2_dataset.GLOSS`, descriptive only) | M1 | M2 | M3 | total | share |
|---|---|---|---|---|---|---|
| 網前小球 | net_shot | 94 | 153 | 143 | 390 | 20.5% |
| 平球 | drive | 117 | 119 | 127 | 363 | 19.0% |
| 挑球 | lift | 75 | 114 | 72 | 261 | 13.7% |
| 殺球 | smash | 81 | 92 | 71 | 244 | 12.8% |
| 推撲球 | push_or_rush | 84 | 93 | 46 | 223 | 11.7% |
| 發短球 | short_serve | 58 | 54 | 61 | 173 | 9.1% |
| 切球 | drop | 12 | 44 | 18 | 74 | 3.9% |
| 防守回抽 | defensive_drive | 38 | 0 | 0 | 38 | 2.0% |
| 發長球 | long_serve | 11 | 15 | 8 | 34 | 1.8% |
| 放小球 | net_drop | 27 | 0 | 0 | 27 | 1.4% |
| 擋小球 | block | 22 | 0 | 0 | 22 | 1.2% |
| 小平球 | small_drive | 19 | 0 | 0 | 19 | 1.0% |
| 長球 | clear | 4 | 3 | 12 | 19 | 1.0% |
| 防守回挑 | defensive_lift | 12 | 0 | 0 | 12 | 0.6% |
| 後場抽平球 | rear_court_drive | 8 | 0 | 0 | 8 | 0.4% |

**Label-granularity shift between matches.** Match 1 uses 15 labels; matches 2 and 3 use only 9. The six finer labels (126 shots) appear only in match 1. Matches 2 and 3 therefore folded them into coarser classes, under a protocol that is not documented. Per-class counts are not comparable across matches until that is resolved. No mapping onto any project taxonomy is approved.

**Quality:**

- no missing hitter, label, time or frame value;
- no negative or inverted frame;
- within each match, no duplicate (set, rally, round) and no out-of-order shot start.

My first whole-dataset tally reported 775 duplicates and 28 ordering faults. That was my own aggregation bug: I keyed rallies without the match. The per-match figures above are correct.

### BFMD singles: stroke labels per match [V]

| | net_shot | lift | smash | drop | block | drive | serve | clear | push | press | net_kill | flick_serve | total |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S01–S12 total | 3,079 | 2,124 | 1,403 | 925 | 919 | 881 | 866 | 607 | 576 | 182 | 102 | 85 | **11,749** |
| smallest match | 150 | 105 | 72 | 30 | 41 | 38 | 45 | 12 | 22 | 5 | 2 | 1 | 624 |
| largest match | 513 | 262 | 167 | 162 | 103 | 119 | 102 | 198 | 71 | 32 | 21 | 19 | 1,376 |

BFMD doubles D05 stroke choices [V]: lift 203, serve 198, push 131, smash 130, net shot 89, drive 81, drop 55, block 22, net kill 14, press down 3. **There is no clear.**

## 3. Data and rights readiness matrix

| source | video local | doubles | hitter A–D | stroke | contact frame | licence / rights | usable for training here |
|---|---|---|---|---|---|---|---|
| S² | **no** (BWF YouTube, not held) | yes | **yes** (not linked to tracks) | yes (15 raw labels) | **no** (shot start) | **no licence file** [V]; footage BWF | **no** |
| BFMD doubles | yes (7) | yes | **no** | 1 match only | yes (hits) | `LICENSE_BLOCKED`: research only, no redistribution; video © BWF [H, verbatim in `bfmd_rights_assessment.md`] | **no** |
| BFMD singles | yes (12) | no | side | yes | yes | `LICENSE_BLOCKED` [H] | **no** |
| ShuttleSet / ShuttleSet22 | 41 videos local | no | top / bottom | yes | yes | videos `LICENSE_BLOCKED` [V, provenance records]; ShuttleSet22 annotations MIT, which grants nothing in the footage [H] | **no** |
| BadmintonDB | 9 videos local | no | — | yes | interval start | `LICENSE_BLOCKED` [V]; its forehand / backhand axis is blocked by project policy [H] | **no** |
| FineBadminton-20K | 29 of 70 | no | half | yes (partly machine-generated) | **no** (spans) | `LICENSE_BLOCKED` [H] | **no** |
| Fine-Badminton (Zenodo) | 10 | no | **no** | yes | no (spans) | CC BY-NC conflict, no redistribution [H] | **no** |
| VideoBadminton (local part) | 1,872 clips | not recorded | — | serves only (2 classes) | clip = hit-to-hit [H] | no dataset licence [H] | **no** |
| project uploads | 7 | 5 analyses look doubles | — | — | AI candidates only | 0 cleared; no consent [V] | **no (no labels, no rights)** |
| BST / TemPose / other weights | — | — | — | — | — | see section 5 | **no** |

**Consent is the binding constraint** (`participant-consent-blocker`): no licence, CC0 included, conveys the depicted players' personality rights [H]. **Only first-party doubles recordings with signed participant consent can clear this matrix.** The annotation app is ready for that footage (`four_player_annotation/`).

## 4. Exact missing supervision for four-player stroke classification

Each item is required **on the same rights-cleared footage**:

| # | supervision | exists today | nearest partial evidence |
|---|---|---|---|
| 1 | doubles video with a rights declaration, participant consent and a `RIGHTS_CLEARED` decision for `annotation` + `training` | **0** | none |
| 2 | **contact frame** per hit (two blind passes, ±5 frames, adjudicated) | **0** | BFMD doubles hit frames (blocked); S² shot start frames (not contacts) |
| 3 | **hitter identity linked to a tracked person** at the contact (an annotator-drawn box, blind to tracker ids; protocol v3) | **0** | S² letters A–D, never linked to tracks; "near / far" side sources are halves, not players [H] |
| 4 | **stroke label in an owner-approved taxonomy** | **0** (no approved taxonomy) | S² (15 raw labels), BFMD D05 (10 values); all mappings unapproved |
| 5 | the hitter's **pose, shuttle and court position** on that footage | producible by the existing pipeline once footage is cleared | 5 unlabelled doubles analyses |
| 6 | **second-annotator agreement** and adjudication | **0** | the app supports one pass plus review; a two-blind-pass tool does not exist |
| 7 | **match and player grouping** metadata for the splits | **0** | — |

**Minimum volume.** The project's proposed minimums are 500 train / 60 dev / 150 held-out per class, at least 10 sessions, and should hold per court position for doubles [H, `DOUBLES_STROKE_TRAINING_FEASIBILITY.md` §2]. For six or seven classes that is about **4,000–5,000 adjudicated doubles hits**. S²'s 1,907 shots over three matches show how unbalanced doubles is: drop is 3.9% and clear 1.0%. Rare classes will need targeted drill footage.

## 5. BST audit (Va6lue/BST-Badminton-Stroke-type-Transformer)

**Inspected without executing code.** I used the GitHub API (repository, commits, compare, tree), the raw README at HEAD, and the arXiv paper v4. The CVF page returned HTTP 403.

| item | finding |
|---|---|
| repository state | HEAD `c93acfa` (2026-10-15). **The only change since the vendored `fb9b310` is one README badge line** [V, compare API: 1 file, +1/−1]. The vendored `src/stroke_bst/` code therefore equals upstream. Code licence MIT (GitHub API `license: MIT`) [V] |
| architecture | pose and shuttle TCN encoders → Transformer encoder (2 layers) → cross-attention of pose / position on the shuttle trajectory → MLP head; plus PPF (pose-position fusion), CG (clean gate) and AP (aim player) [P]. Vendored model `BST_CG_AP`, 1.87 M parameters [P / H] |
| people per frame | **two: top and bottom player; "classify player stroke-types in singles"** [P]. Doubles is not addressed. The AP module weights the two players (α for the top player) [P] |
| input tensors | per player: COCO-17 joints + bones, normalised to the player's bounding box (top-left origin, diagonal scale) [V, README; H, adapter tests]; shuttle 2D trajectory (TrackNetV3 in the paper); court position from four manually marked court corners [P] |
| sequence | seq_len 30 (fixed-width, ±0.5 s around the hit), 100 (hit-to-hit clipping clamped to ±1.5 s), 72 (BadmintonDB) [P / H] |
| classes and outputs | ShuttleSet merged 25 (unknown first), ShuttleSet 35, BadmintonDB 18; softmax over classes [H, adapter test 01; P] |
| checkpoints | README links three **Google Drive folders** (ShuttleSet, BadmintonDB, TenniSet). **No file in the repository tree** (285 entries, no `.pt` / `.pth` / `.ckpt` / `.bin` / `.safetensors` / `.h5`), no release, **no checksum, no stated terms** [V]. Not fetched |
| training data rights | ShuttleSet and BadmintonDB are BWF broadcasts: `LICENSE_BLOCKED` here. ShuttleSet licence is not declared [H]. **The MIT code licence says nothing about the weights or the footage behind them** |
| dependencies | torch only; already present. The adapter (`src/stroke_bst`) is integrated and disabled; 36/36 tests pass this round [V] |
| reported metrics [P] | ShuttleSet 25-class, split **by match 30 / 5 / 5**: BST-CG-AP **acc 0.8322, macro-F1 0.8097** (hit-to-hit clipping); fixed-width: macro-F1 0.7983 vs **ST-GCN 0.7352** and TemPose-TF 0.7943. **With 25% of the training data:** BST 0.6196 vs TemPose-TF 0.5904. BadmintonDB 18-class (split **8:1:1 per class, i.e. by stroke, so the same match appears in train and test**): best macro-F1 0.5799. TenniSet 6-class: ~0.99 |
| unverified | a few appendix figures (35-class tables, 2D vs 3D) came from a model summary of the HTML page, not a direct read; they are not used for any conclusion |

**What adapting BST would require:**

- **retraining:** yes. The classes differ, so a new output head is unavoidable, and the source domain differs: MMPose / RTMPose and TrackNetV3 [P], against the project's ViTPose and RF-DETR shuttle;
- **output head:** replaced (25 / 35 / 18 → 6 or 7);
- **feature contract:** changed. Four players instead of two: either select hitter + one opponent (and validate that choice), or remove the two-player stream and the AP module;
- **pretrained value:** small. Pose stem, shuttle stem and AP are all affected, and the weights cannot be used anyway.

**Verdict: `ARCHITECTURE_REFERENCE_ONLY`, unchanged.** It is usable as an MIT architecture trained from scratch on project data (the vendored code). It is not usable as pretrained initialisation.

### RichardPinter/badminton_shot_type (re-checked) [V]

- HEAD is still `e8341d7`, the commit round 10 audited; the GitHub licence field is still `null`.
- **Round-10 findings stand:**
  - `BST_8` is line-for-line the vendored `BST_CG_AP`, and no `.pt` exists in the tree;
  - its LSTM weights (`15Matches_LSTM.h5`) exist but carry no licence → `BLOCKED_PERMISSION`;
  - one player, 13 keypoints, no shuttle, no court;
  - its six classes fold serves and plain drops into "net".
- **The project's round-9 adapter** (served BFMD TCN, single-hitter view) stays disabled. Its two standing gates still refuse every event: checkpoint licence `UNRESOLVED`, and opponent masking unvalidated (16/16 tests this round) [V].

## 6. Candidate approaches compared

**Existing pipeline, for reference** [H]:

- RF-DETR players, ByteTrack and the identity layer;
- ViTPose COCO-17 (AP 0.645, PCK@0.10 0.855; wrists weakest);
- shuttle detector (recall plateau about 0.68);
- per-shot court homography;
- contact detector (doubles final test: P 0.73, R 0.56, serve R 0.43, 14.8 false contacts per minute);
- doubles attribution (coverage about 0.07 on development doubles).

| | 1. BST pretrained + six-class fine-tune | 2. lightweight pose TCN / ST-GCN (hitter-centric) | 3. two-stage: event detection → stroke classification | 4. RGB features |
|---|---|---|---|---|
| fits project inputs | partly: two-player, MMPose-trained | **yes:** ViTPose sequence of the attributed hitter + shuttle + court position | yes, it **is** the deployment structure; 1 or 2 is its stage 2 | needs frames |
| doubles | no (two people) | **yes** (one hitter; nothing to mask) | yes, if attribution works | yes |
| weights / rights | **blocked:** unverifiable, broadcast-trained | trained here on cleared data only | same | adds image-level exposure (frames of people) |
| data needed | same labels as 2, plus a head re-init | about 500 / class train (proposed minimum) | stage-1 labels (contacts, hitter) as well as strokes | more |
| evidence of value | paper: +6 macro-F1 over ST-GCN on ShuttleSet singles with 30 training matches; on 25% data, +3 over TemPose. Neither transfers across pose model, shuttle detector and format without evaluation | ST-GCN joints-only scored 0.735 macro-F1 in BST's ShuttleSet table [P]. Adding the shuttle trajectory and position is what lifted TemPose-TF / BST to about 0.80, so **include both** | end-to-end recall ≤ contact recall (0.56) × attribution coverage (~0.07 today) × stroke accuracy | none measured |
| cost | BST-size 1.9 M parameters | 0.3–2 M parameters; trains in minutes on the RTX 3060 | stage 1 exists | heavier; new dependency risk |
| verdict | **not now** (rights + structure) | **build first** | **required**; evaluate stage 2 on ground-truth contacts and hitter first, then end to end | **only if** the confusion matrix of 2 shows pose + shuttle cannot separate pairs (e.g. smash vs drop, drive vs push) |

**Do not retrain detectors end to end.** The cached per-frame records already hold what the classifier needs. Improving **attribution** is the highest-leverage engineering change for doubles, followed by serve contact recall.

## 7. Taxonomy: the exact owner decision (no taxonomy is approved; nothing was changed)

| item | state |
|---|---|
| authoritative project taxonomy | `config/stroke_taxonomy.production.json`, `stroke-9-class-v1`: smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve. Status `DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT`; a protected file, **not touched**. Its annotation contract is `PROPOSED_NOT_APPROVED` |
| app draft | `four_player_doubles_draft` `draft-1`: **seven** labels: smash, clear, drop, drive, net_shot, lift, serve. `DRAFT_NOT_APPROVED` |
| requested target | "six classes", with the seven labels above |
| doubles evidence | push / rush 11.7% (S²) and push 14% of BFMD D05 choices: **outside the seven**. Clear 1.0% (S²) and 0% (BFMD D05). Block and net kill exist in both sources. One undifferentiated serve vs the nine-class high / flick / low split |

**The owner must decide, in an approval record** (the readiness pipeline looks for `config/doubles_stroke_taxonomy.json`, checked by `training_readiness.taxonomy_problems`):

1. **The label list.** Options, none chosen here:
   - **(a)** the seven as listed;
   - **(b)** six by removing `serve` from the stroke classifier and recording serves as a rally-structure event (the first contact of a rally);
   - **(c)** six by a merge the owner names explicitly;
   - **(d)** add `push` (or `push_rush`) because of its doubles frequency.

   **Not done here:** silently dropping `serve`, merging `lift` with `lob`, or merging any classes.
2. **What happens to strokes outside the list** (push, block, net kill, press): `UNKNOWN` status, an `other` class, or new classes.
3. **How the doubles taxonomy relates to the nine-class taxonomy:** a separate taxonomy, or a projection. If serve stays one class, the high / flick / low distinction is lost for doubles labels made now.
4. **Per-class definitions**, written in the annotation contract, with examples.
5. **Whether S² or BFMD D05 labels may ever be mapped** (both are unlicensed or blocked and differently grained). This decision has value only if their footage rights change.

## 8. Class distribution, timestamps and player identity

| source | class balance | timestamp quality | player identity |
|---|---|---|---|
| S² | top four labels = 66% of shots; drop 3.9%, clear 1.0% | clean format; frames monotonic per rally; **start_frame is a shot start, not a contact** | A–D per shot, consistent in proportion (24.7–25.4% each); letters are match-local and **not linked to video tracks**; players repeat across matches |
| BFMD doubles | D05 only; lift and serve dominate; no clear | point events on hits; 0 inverted ranges | **none** |
| BFMD singles | net_shot 26%, flick_serve 0.7% | point events | side only |
| project AI outputs | — | frame index / fps; checked against container time by the app | tracker ids, not identities; id switches flagged by the app's window warnings |

## 9. Proposed training, validation and test strategy (when data exists)

1. **The unit is the match group.** A group (match + its four players' pseudonymous ids) never spans two partitions. Use a stable hash of the group, not ordered-modulo assignment [H].
2. **Player overlap forces grouping:**
   - S² matches 1 and 2 share 5 player-name tokens [V], so they must travel together;
   - 4 S² name tokens appear in 2 of the 7 BFMD doubles file names [V], so any combined use needs cross-dataset player grouping;
   - matches 1–3 and 2–3 share 1 token each, which is ambiguous (a common surname?) and needs a human check.
3. **Leakage checks:**
   - duplicate bytes (sha256);
   - same-broadcast twins under different encodes (the rally-timing alignment test [H]);
   - ShuttleSet / ShuttleSet22 duplicate matches [H].
4. **The held-out set** contains doubles sessions from players and venues absent from training, and is scored once, after acceptance criteria are frozen [H].
5. **Report separately** for singles and doubles:
   - stroke accuracy and macro-F1 **given the right contact and hitter**;
   - hitter accuracy and coverage;
   - end-to-end rate;
   - per-class P / R / F1 and confusion;
   - abstention;
   - strata: court position (front / rear), side, crossing, occlusion, camera cut, shuttle detections near contact.

## 10. Expected failure modes and the tests they need

| failure mode | evidence | test |
|---|---|---|
| hitter confused between partners (same kit, crossing) | attribution coverage ~0.07; same-kit swaps in identity V5 [H] | hitter accuracy stratified by crossing; mutation test that a swapped hitter changes the record |
| no contact found (missed serve, shuttle unseen) | contact recall 0.04 with 0–3 shuttle detections near contact [H] | stage-2 evaluation on ground-truth contacts plus end to end; per-stratum recall |
| serve vs net shot vs push confusion | short serve and net shot are both low, near-net strokes | confusion-matrix review; serve as a rally-structure rule |
| smash vs drop (deception), drive vs push | disagreement across sources (FB "drive" agrees with ShuttleSet ~40% [H]) | pairwise confusion; the RGB decision gate (section 6) |
| rare classes (clear, drop in doubles) | 1.0% / 3.9% in S² | per-class minimums; abstention; class-balanced metrics |
| wrist keypoints weak, far-player left / right unreliable | pose audit [H] | stratify by keypoint confidence; joints-only vs joints + bones ablation |
| tracker id switch at the contact | app window warnings | track-continuity checks on labelled events |
| label-protocol drift | S² match 1 vs 2 / 3 granularity [V] | inter-annotator agreement per class, per session |
| split leakage | shared players [V] | the group-in-one-partition test; sha / twin duplicate tests |
| a pretrained or domain shift | MMPose vs ViTPose, TrackNetV3 vs RF-DETR | evaluation on project features only |

## 11. Staged plan, acceptance criteria and rollback

Each stage adds new files and stays behind disabled flags. Rollback is deletion, and nothing is integrated without the owner's approval.

| stage | work | acceptance (owner-set values where noted) | rollback |
|---|---|---|---|
| 0 | owner decisions (section 13) | approval records exist; the readiness check reads them | n/a |
| 1 | pilot: 100–200 doubles events in `four_player_annotation/` on cleared footage (`PILOT_ANNOTATION_CHECKLIST.md`) | audit chain intact; agreement and return rates within the owner's threshold | delete the store and exports |
| 2 | full annotation: contacts, drawn hitter boxes, strokes, two blind passes + adjudication; dataset manifest; frozen split; held-out freeze | per-class and per-position minimums met; leakage tests pass; acceptance criteria frozen first | delete the manifest and labels (append-only logs keep history) |
| 3 | baselines + model 2 (hitter-centric pose + shuttle + position TCN), trained from scratch via `training_gate` | dev macro-F1 and per-class recall ≥ owner floors; abstention ≤ owner ceiling; beats majority and nearest-wrist baselines | delete the checkpoint and run folder |
| 4 | only if 3 misses: BST architecture trained from scratch on the same features; pretrained BST only if weights gain a checksum, written terms **and** a rights decision | same criteria, on the same dev set | same |
| 5 | only if confusions demand it: RGB crop features | measured gain on the named confusion pair | same |
| 6 | a single held-out evaluation for both formats; model card; release record | frozen criteria met; owner approval recorded | flag stays off; delete the release record |

## 12. What this round ran, created and changed

**Commands (all read-only except the records listed below).**

Scratch scripts are in this session's scratchpad. Data reads were limited to hashing and container headers, with no frame decode.

- `git rev-parse HEAD`, `git status --porcelain [--untracked-files=all]` (before and after the suites: **0 differences**)
- `scripts/dashboard_wiring_protection.py capture demo_practice_before | demo_practice_after | sixclass_audit_after`, and `compare`
- `scripts/stroke_readiness_baseline.py before_demo_practice_20261021 | after_demo_practice_20261021 | after_sixclass_audit_20261021`
- `scripts/four_player_training_readiness.py --check` (exit 3, `TRAINING_BLOCKED`); `release_gates.evaluate()` (`INTEGRATED_DISABLED`)
- `audit_anchor.verify` via the baseline (`OK`)
- **GitHub (read only):**
  - `git ls-remote` for both repositories;
  - `api.github.com/repos/…` (repository, commits, compare `fb9b310…c93acfa`, tree, releases);
  - the raw README at `c93acfa`;
  - arXiv 2502.21085 (abs and HTML v4), read through a web-fetch agent.
- **Inventory and profiling scripts:**
  - `enumerate_assets.py`, `hash_and_probe.py` (2,026 files), `summarise_videos.py`;
  - `s2_profile.py`, `broadcast_and_bfmd.py`, `bfmd_counts.py`, `bfmd_doubles_choices.py`;
  - `misc_sources.py`, `leakage_and_matrix.py`, `s2_bfmd_overlap.py`.
  - None prints player names or annotator identities. The BFMD exports contain annotator names and emails, and they were not read out.
- **Focused existing suites:**
  - `tests/test_four_player_stroke_adapter.py` 16/16;
  - `tests/test_bst_stroke_classifier.py` 36/36;
  - `tests/test_doubles_stroke_classification.py` 35/35;
  - `tests/test_four_player_event_adapter.py` 17/17;
  - `tests/test_four_player_training_readiness.py` 15/15;
  - `tests/test_s2_doubles_dataset.py` 12/12;
  - `tests/test_doubles_dataset_inspection.py` 7/7;
  - `tests/test_stroke_production_readiness.py` 12/12;
  - `tests/test_production_readiness.py` 8/8.

  **Total 158 passed, 0 failed, 0 skipped.** The BST and adapter suites build untrained networks with synthetic weights on synthetic inputs. No checkpoint is loaded.
- **Not run:** the full regression. This round writes only reports and records outside every scanned folder. Rounds 9 and 10 confirmed that no suite scans `reports/`. Also not run: any model inference and any training.

**Created by this audit:**

- `reports/FOUR_PLAYER_SIXCLASS_STROKE_AUDIT.md`;
- `outputs/stroke_classification/audits/sixclass_20261021/`: `video_inventory.jsonl` (no file names), `video_groups.json`, `README.md`, and `scripts/` (the 11 read-only scripts);
- the state captures named above;
- `outputs/stroke_classification/rollback/demo_practice_sixclass_audit_20261021/SNAPSHOT.json`.

**Rewritten by a standard procedure:** `outputs/contact_stroke/production_verify.json`, by the capture tool on every run.

**Protected files and flags, before vs after:** 59 compared, 0 changed. Flags identical: 7 rollout flags `false`, `LEGACY_ALL_OFF`, stroke classification `enabled: false`. `INTEGRATED_DISABLED` and `TRAINING_BLOCKED` unchanged.

**Rollback:** delete the created files listed in the rollback record. No existing file was edited by the audit.

## 13. Decisions that require the authorised owner

1. **The doubles taxonomy:**
   - the label list (seven vs six, which six);
   - out-of-list strokes;
   - serve handling;
   - its relation to `stroke-9-class-v1`;
   - definitions and the approval record (section 7).
2. **Footage:**
   - commission first-party doubles recordings with signed participant consent;
   - record a rights declaration and a `RIGHTS_CLEARED` decision naming `annotation` and `training`.
3. **People:** register and grant two annotators (pass 1 and pass 2), a separate adjudicator, a rights reviewer and a contract approver.
4. **The annotation contract for doubles** (or approval of the nine-class contract for this use), and **protocol v3** (drawn hitter boxes).
5. **The labelling policy:** one pass plus review (the app today) vs two blind passes plus adjudication. Also whether labels made with AI suggestions visible may ever be training data.
6. **Acceptance criteria:** the per-class recall floor, abstention ceiling and an attribution threshold, then the held-out freeze.
7. **Pretrained weights:** whether broadcast-derived weights (BST) may ever be used, even if checksums appear. The project's present determination is `LICENSE_BLOCKED` for the underlying footage.
8. **Existing research datasets:** whether S² (no licence) or BFMD (research only) may be used for any non-production analysis. Production use is blocked either way.
9. **The served route's doubles behaviour** (round 9 finding, still open): it classifies doubles contacts using the rear partner's pose.
