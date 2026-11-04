# S² Doubles Dataset: audit

**Date:** 2026-10-12.

| | |
|---|---|
| source | <https://github.com/HuangYuHsien/S2DoublesDataset> |
| pinned commit | `c9168210e13f4869cbc8ebf47f9bc671b056cbab` (2023-04-17) |
| status | **inspection and non-distributable local preparation only.** Training, evaluation, redistribution and production use are **blocked** |

## 1. Where the data is, and what was done to obtain it

**Two local copies exist, with identical content** (`diff -r` shows no difference):

| copy | origin | used by |
|---|---|---|
| `%LOCALAPPDATA%/badminton_pro/external_datasets/S2DoublesDataset`, a git clone **pinned to `c9168210`** | made for this audit (one public `git clone` + `checkout`), outside the working copy | the new adapter, whose `verify_source` requires a clean clone at the pinned commit outside the repository |
| `badminton_dataset/raw/s2_doubles/S2DoublesDataset`, plain files, untracked and **not** git-ignored | **earlier project work** (2026-09-17), **not this audit** | existing code (`src/eval/rally_corpus.py`, the Phase 4 / production-dataset inventory scripts) |

**The earlier work already recorded S²** as `LICENSE_UNKNOWN`, annotation-only (`MISSING_SOURCE_VIDEO`), with 0 constructible windows (`reports/production_dataset_inventory.md`, `PHASE_4_DATASET_FUSION_REPORT.md`). **This audit agrees.**

**Correction:** an earlier draft of this report said the data stays outside the repository. That holds only for the copy this audit made; the second copy predates it.

**The adapter refuses the in-repository copy** (`SOURCE_INSIDE_THE_REPOSITORY`; test 11).

**Nothing else was fetched. No video was downloaded.**

**The repository receives from this work only:**

- aggregate statistics without player names (`outputs/stroke_classification/s2_doubles/inspection.json`, checked: 0 name matches);
- code;
- tests;
- these reports.

## 2. What the repository actually contains (verified at the pinned commit)

| file | count | content |
|---|---|---|
| `Match.csv` | 1 file, 3 rows | match id, a name built from player names, tournament, event (2 × men's doubles, 1 × mixed), round, date, sets (2 each), duration, **the four players' names** (`win_A`, `win_B`, `lose_C`, `lose_D`), the down-court team in set 1, a **video → court-image homography**, the four court corners in video pixels |
| `Match NNN/RallySeg.csv` | 3 | per rally: score key (`set_AB_CD`), **the names of the players on the up / down court**, start / end frame, a video-problem flag |
| `Match NNN/label/setK.csv` | 6 (2 sets × 3) | per shot (31 columns): `rally`, `ball_round`, `time` (hh:mm:ss), `start_frame`, `end_frame`, running score, **hitter `player` A / B / C / D**, `server` (1 serve / 2 return / 3 dead ball), `ball_type` (stroke, Chinese), `backhand`, `hit_height`, hit point and landing point (video px), **all four players' feet (video px)**, loss / score reason, fault player, scoring team, `flaw`, and an undocumented `db` column (always 0) |
| `Match NNN/tracknet/*.csv` | 207 (= rallies) | TrackNet shuttle `(x, y)` by frame **offset from the rally start**; frames with no detection are absent |
| `doubles_court.png` | 1 | the court image the homography maps into (corners (27,100)–(339,784): 312 × 684 px, ratio 0.456 = the doubles court 6.10 × 13.40 m) |
| **video** | **0** | the README: "The videos could be fetched from BWF YouTube channel. The FPS of video should be 30 FPS." **Not in the repository; not fetched** |

## 3. Validation results

**Command:** `scripts/s2_doubles_inspect.py`.

| | M1 (men's) | M2 (men's) | M3 (mixed) | total |
|---|---|---|---|---|
| rallies (RallySeg = labels) | 69 | 69 | 69 | **207** |
| labelled shots | 662 | 687 | 558 | **1,907** |
| hitter A / B / C / D | 160 / 171 / 147 / 184 | 159 / 189 / 181 / 158 | 166 / 113 / 149 / 130 | **485 / 473 / 477 / 472** |
| timestamp problems | 0 | 0 | 0 | **0** |
| rallies without a dead-ball (rally-end) row | **2** | 0 | 0 | 2 |
| invalid codes | — | **`return_height = 0` × 5** (documented values: 1 or 2) | — | 5 |
| empty `return_height` | **9** | 0 | 0 | 9 |
| rally-outcome fields filled on rally-end rows only | yes, except **`score_team` missing on many M1 rally-end rows** | yes | yes | — |
| rallies flagged "video has problems" | 0 | **1** | 0 | 1 |
| up/down-court team resolved | 69 / 69 | 69 / 69 | 69 / 69 | all |
| hitter side by team vs the hitter's labelled feet | 0 / 662 disagree | 0 / 687 | 0 / 558 | **0 / 1,907** |
| TrackNet files / rallies | 69 / 69 | 69 / 69 | 69 / 69 | — |
| median share of rally frames with a shuttle detection | 0.573 | 0.571 | 0.541 | — |

**Timestamp checks:**

- `time` is the floor of `start_frame / 30` (max difference 0.97 s);
- no `end_frame < start_frame`;
- shot order is monotonic within every rally;
- every shot lies inside its rally's RallySeg span;
- TrackNet offsets lie inside the span.

**Stroke labels** (`ball_type`, verbatim, with a gloss):

| label | gloss | shots |
|---|---|---|
| 網前小球 | net_shot (S² term) | 390 |
| 平球 | drive | 363 |
| 挑球 | lift | 261 |
| 殺球 | smash | 244 |
| 推撲球 | push_or_rush (merged in S²) | 223 |
| 發短球 | short_serve | 173 |
| 切球 | drop | 74 |
| 防守回抽 | defensive_drive | 38 |
| 發長球 | long_serve | 34 |
| 放小球 | net_drop | 27 |
| 擋小球 | block | 22 |
| 小平球 | small_drive | 19 |
| 長球 | clear | 19 |
| 防守回挑 | defensive_lift | 12 |
| 後場抽平球 | rear_court_drive | 8 |

**`server = 3` rows are real strokes:** each is the rally-ending shot, carrying the loss / score reason. They are kept as strokes with `rally_end: true`.

**Shared players:** M1 and M2 share players. Their pseudonymous keys match; the names are never output.

## 4. The adapter (`src/stroke_doubles/s2_dataset.py`, `s2_doubles_adapter/1`)

| function | does |
|---|---|
| `verify_source(path)` | refuses a clone that is not the pinned commit, is modified, or is **inside the repository** |
| `load(path)` | reads everything; **names are used only in memory** (to resolve which team is on which half, and to detect shared players) and replaced by `s2_mNNN`, teams AB / CD, players A–D, `pl_<hash>` keys |
| `validate(ds)` | everything in §3; reports, never repairs |
| `to_events(ds)` | one `s2_doubles_event/1` per shot (below) |
| `player_groups`, `split_by_match` | match-level partitions (§5) |
| `map_slots_to_tracks(events, records)` | attaches a runtime `track_id` **only when verified** (§4.1) |
| `bst_label_compatibility(labels)` | exact-label presence in BST's label spaces |
| `require_use(use)` | the use gate (§6) |

**`s2_doubles_event/1`:**

- `match_ref`, `set`, `rally_key`, `rally_index`, `ball_round`;
- `frame_index` (S²'s *shot start* frame: **not a validated contact frame**), `end_frame`, `timestamp_s` (frame / declared 30 fps);
- `dataset_player` A–D, `team`, `side` FAR / NEAR (from the rally's up-court team), `player_key`;
- **`track_id: null`, `track_mapping_status: UNMAPPED_NO_VIDEO`**;
- `stroke_source_label` (verbatim), `stroke_gloss`, **`stroke_production_label: null`**, **`production_mapping: NOT_MAPPED`**;
- `shot_kind`, `rally_end`, `backhand`, `hit_height`;
- all four players' feet in video px **and in court metres** (via S²'s homography);
- the hit point;
- uncertainty flags (the source's flaw flag, the rally's video-problem flag).

### 4.1 Dataset identities stay separate from runtime tracks

**A–D are the dataset's players.** A tracker id is attached by `map_slots_to_tracks` only when both hold:

1. **At the shot frame,** one runtime track's foot point lies within 0.5 box heights of the labelled hitter's feet, and every other track is at least 0.15 box heights farther. The margin is the hitter-attribution rule's declared value.
2. **Within the rally,** each dataset player maps to one track, and each track to one player. Otherwise the result is `CONFLICT_IN_RALLY`.

**The outcomes:** `VERIFIED`, `AMBIGUOUS`, `NO_TRACK_NEAR_LABELLED_FEET`, `CONFLICT_IN_RALLY`, `NO_RUNTIME_RECORD`.

**This cannot run on S² today.** It needs runtime frame records on the source videos, which are not available and must not be fetched (§6).

### 4.2 Why S² cannot become a `doubles_stroke_evaluation_manifest/1` dataset as it stands

**The project's evaluation manifest requires** for a doubles event:

- a **hitter box drawn blind** (`PERSON_BOX`);
- per-session **rights and consent references** that resolve in the footage rights review log;
- two blind annotators and an adjudicator.

**S² provides none of these:**

- its hitter is a dataset letter, not a box;
- it has no rights record;
- its labelling protocol is S²-Labeling, not the project's two-pass protocol.

**The adapter keeps S² in its own event schema** rather than forging the manifest's fields.

## 5. Splits: by match, and by player

**There is no API below the match.** `split_by_match` takes an explicit match → partition assignment, and refuses:

- an unassigned match;
- **two matches sharing a player placed in different partitions** (style leakage; the frames themselves never cross).

**For S²:** M1 and M2 share players, so the only leakage-safe split is `{M1, M2}` vs `{M3}`:

- TRAIN / HELDOUT = 1,349 / 558 shots;
- **no player-disjoint DEV partition is possible.**

## 6. Licence, source-video rights and permitted use (recorded separately)

| item | finding | evidence |
|---|---|---|
| licence of the annotations / repository | **NONE DECLARED** | no LICENSE file at `c9168210`; the README's "shared with the community to facilitate further research" is a statement of intent, not a licence grant |
| source video | BWF YouTube channel broadcasts | the README |
| source-video rights | **RIGHTS_REVIEW_REQUIRED**. BWF broadcast footage is `LICENSE_BLOCKED` for production in this project | `reports/bfmd_rights_assessment.md`; the project's rights registry |
| rights review decisions for any S² video | **none** | the footage rights review log |
| player names | present in the source; **removed in memory**; never written by the project | test 01 |
| attribution (when cited) | "S² Doubles Dataset, HuangYuHsien/S2DoublesDataset (GitHub), commit c9168210; doubles labelling method based on S²-Labeling" | `s2_dataset.SOURCE` |

**Uses** (`require_use`):

- **allowed:** `inspect` and `local_prepare`. Prepared files are written only beside the clone, outside the repository, with a `NOT_FOR_DISTRIBUTION.txt`.
- **blocked:** `train`, `evaluate` and `distribute`, with the reasons `LICENCE_NOT_DECLARED_AT_PINNED_COMMIT`, `SOURCE_VIDEO_IS_BWF_BROADCAST_RIGHTS_REVIEW_REQUIRED` and `NO_RIGHTS_CLEARED_DECISION_FOR_ANY_S2_VIDEO`.
- **`production`** is also blocked, and additionally needs a separate owner approval.

**Nothing in the adapter can clear these.**

## 7. Commands

```
git clone https://github.com/HuangYuHsien/S2DoublesDataset.git "%LOCALAPPDATA%/badminton_pro/external_datasets/S2DoublesDataset"
git -C "%LOCALAPPDATA%/badminton_pro/external_datasets/S2DoublesDataset" checkout c9168210e13f4869cbc8ebf47f9bc671b056cbab
.venv313/Scripts/python.exe -X utf8 scripts/s2_doubles_inspect.py --write        # aggregate report, no names
.venv313/Scripts/python.exe -X utf8 scripts/s2_doubles_inspect.py --prepare      # events beside the clone only
.venv313/Scripts/python.exe -X utf8 tests/test_s2_doubles_dataset.py
```

## 8. Test results

**`tests/test_s2_doubles_dataset.py`: 12 / 12** (run 2026-10-12, `.venv313`):

| test | covers |
|---|---|
| 01 | parsing; names never leave the module |
| 02 | labels verbatim, never mapped; BST compatibility |
| 03 | timestamp alignment defects counted |
| 04 | missing / invalid labels reported, not repaired |
| 05 | side from the court team, cross-checked against positions; unresolved teams |
| 06 | splits by match; shared players kept together; no API below the match |
| 07 | track ids only when verified (verified / ambiguous / no track / conflict / no record) |
| 08 | the use gate |
| 09 | source verification; the script exits 2 on an unpinned source |
| 10 | TrackNet alignment |
| 11 | no runtime module reads S²; default source outside the repository; the in-repo copy refused |
| 12 | the real pinned clone: 3 / 207 / 1,907; hitters 485 / 473 / 477 / 472; 0 timestamp problems; 0 side mismatches; groups {M1, M2}, {M3}; 15 classes |

**`scripts/s2_doubles_inspect.py --write`:** exit 0; source verified at `c9168210`; 1,907 events, all with a side, all `UNMAPPED_NO_VIDEO`.

**The full regression including this suite:** `DOUBLES_DATASET_READINESS.md` §6.

