# ShuttleSet Dataset Audit

Read from the files, not from the README. Every number below came from parsing the 106
downloaded CSVs; where the README disagrees with the data, the data is reported and the
disagreement is named.

**Source:** https://github.com/wywyWang/CoachAI-Projects/tree/main/ShuttleSet
**Retrieved:** 2026-09-09, via `scripts/fetch_shuttleset.py`
**Vendored into this repository:** no — see §8.

---

## 1. Files

```
match.csv        44 rows   13 columns
homography.csv   44 rows   11 columns
set{1,2,3}.csv  104 files  30 columns   (one schema across all 104 — no variation)
```

`match.csv` columns:
`id, video, tournament, round, year, month, day, set, duration, winner, loser, downcourt, url`

Set-file columns (30):
```
rally, ball_round, time, frame_num, roundscore_A, roundscore_B, player, server, type,
aroundhead, backhand, hit_height, hit_area, hit_x, hit_y, landing_height, landing_area,
landing_x, landing_y, lose_reason, win_reason, getpoint_player, flaw,
player_location_area, player_location_x, player_location_y, opponent_location_area,
opponent_location_x, opponent_location_y, db
```

**The README does not list eight of these**: `server`, `hit_height`, `hit_area`, `hit_x`,
`hit_y`, `win_reason`, `flaw`, `db`. This is the first reason the brief's "inspect the
actual files" instruction matters.

**The CSVs carry a UTF-8 BOM.** Read without `utf-8-sig`, the first column name becomes
`﻿id` and every lookup of `id` silently misses. `test_44` pins this.

## 2. Volume

```
matches       44
sets         104
rallies    3,683
strokes   36,484
```

The README claims **3,685 rallies and 36,492 strokes**. The files hold 2 fewer rallies and
8 fewer strokes. Small, but the published figures are not reproducible from the published
files, so the audit uses the files.

## 3. Label vocabulary

The `type` column holds **Chinese** labels — 19 distinct values, 36,484 rows, no empty
values.

```
6,290  放小球        net shot
5,331  挑球          lob
3,620  擋小球        return net
2,925  推球          push
2,922  長球          clear
2,586  殺球          smash
2,144  切球          drop
2,051  發短球        short service
1,648  點扣          wrist smash
1,407  未知球種      unknown shot type      ← not in the README's table
1,371  勾球          cross-court net shot
1,356  過度切球      passive drop           ← README spells it 過渡切球
  700  平球          drive
  512  撲球          rush
  473  後場抽平球    back-court drive
  406  防守回抽      defensive return drive
  373  發長球        long service
  301  防守回挑      defensive return lob
   68  小平球        driven flight
```

**Two discrepancies with the README's translation table, both consequential:**

1. **`未知球種` ("unknown shot type") — 1,407 strokes, 3.9% of the corpus — is not in the
   table at all.** It is the annotators explicitly declining to name the stroke. Mapping
   it to any target would convert a refusal into a label. It is EXCLUDED.
2. **`過度切球` (data) vs `過渡切球` (README)** — one character differs, 度 vs 渡. A
   mapping keyed on the README's string would match **zero** of the 1,356 rows and lose
   the passive-drop class in silence.

## 4. Frame numbering

```
parseable        36,484 of 36,484
unparseable           0
minimum           1,874
maximum         157,518
equal to zero         0
negative              0
```

**Frame numbers are video-absolute, not rally-relative.** No set file begins at 0 or 1 —
the smallest first-frame across the 104 files is 10,418 — so the data cannot tell us
whether the source indexing is 0- or 1-based. That question stays open, and it matters:
an off-by-one convention mismatch is a one-frame alignment error on every stroke.

`frame_num` is the **hitting frame**: the README defines it as `sec × fps` of the shot's
hitting time, and the per-row `time` column agrees. So it is the same kind of instant as
this project's contact event, which is what makes alignment conceivable at all.

**177 frames carry more than one stroke** within a single set file:

```
2 strokes on one frame   151
3 strokes                 22
4 strokes                  2
5 strokes                  2
```

So `frame_num` is **not a unique key**, even inside one set. Any alignment that assumes
one stroke per frame is wrong on at least 177 occasions in the source alone.

## 5. Player identity

`player` takes exactly two values: **`A` (18,283) and `B` (18,201)**.

Per the README, A is the player who **won the match**. This is a role assigned after the
fact, not an identity — it is not a track id, not a name, and not stable across matches.
Aligning it to this project's `track_N` requires deciding which tracked player is A in a
given video, which is a separate problem from stroke classification.

## 6. Missing values

Empty strings, per column (of 36,484 rows):

```
aroundhead              33,148   (90.9%)
flaw                    35,041
lose_reason             32,975
win_reason              32,975
getpoint_player         32,974
backhand                22,785   (62.5%)
landing_height           6,318
hit_y                    4,749
hit_x                    4,749
hit_area                 4,703
landing_y                1,187
landing_x                1,187
landing_area             1,186
opponent_location_*      1,173
player_location_*        1,170
hit_height                  42
```

`lose_reason`, `win_reason` and `getpoint_player` are populated only on the last stroke of
a rally, so their high counts are structural rather than defects. `aroundhead` and
`backhand` missing on 91% and 62% of strokes are not.

**ShuttleSet uses empty strings for missing, never zeros.** Serves carry an empty `hit_x`
because there is no preceding stroke to have landed. `test_45` pins that a missing
coordinate is not written as `0`.

`db` is `0` on all 36,484 rows — a dead column.

## 7. Source video

**`match.csv` has a `url` column of YouTube links. No video file is shipped, and no
column names a local file or path.**

- 43 of 44 urls are YouTube links.
- **Match id 12** (`NG_Ka_Long_Angus_SHI_Yu_Qi_Thailand_Masters_2...`) has an **empty
  url** — no source reference at all.
- **0 of the 44 matches** correspond to any video analysed in this project. Checked
  against all 63 local video files and all 10 stored analyses.

`homography.csv` provides a court homography per match, which would let ShuttleSet's
`hit_x/hit_y` and `landing_x/landing_y` be converted between camera and court space — but
that is coordinate transformation, not feature extraction, and it does not substitute for
running the pipeline on the video.

## 8. Why the dataset is not vendored

36,484 stroke rows across 106 CSVs that no code path in this repository can currently
consume. The retrieval lives in `scripts/fetch_shuttleset.py` so the audit is
reproducible, and the only artefact committed is the decision document,
`SHUTTLESET_LABEL_MAPPING.json`.

One retrieval detail worth recording: **three of the 44 match folder names contain literal
spaces** (`Anders_ANTONSEN_Jonatan_CHRISTIE Indonesia_Masters_2020_QuarterFinals`,
`Anthony_Sinisuka_GINTING_Viktor_AXELSEN _Indonesia_Masters_2020_SemiFinals`,
`Viktor_AXELSEN _SHI_Yu_Qi_All_England_Open_2020_QuarterFinals`). An unencoded fetch
raises `URL can't contain control characters` and **silently loses 7 of the 104 set
files** — a 6.7% data loss that looks like nothing. The script percent-encodes every path
segment and `test_02` asserts it.

## 9. What this audit establishes

```
ANNOTATIONS_AVAILABLE                    yes — 36,484 human-labelled strokes
FEATURE_EXTRACTION_SOURCE_UNAVAILABLE    yes — 0 of 44 matches have a local video
ALIGNMENT_TOLERANCE_NOT_CONFIGURED       yes — no approved frame tolerance exists
MAPPING_NOT_APPROVED                     yes — the mapping is a proposal
```

ShuttleSet is a real, large, human-annotated corpus. It is also, for this project today, a
set of labels attached to frames of videos we do not have — and a label with no feature
vector is not a training row.
