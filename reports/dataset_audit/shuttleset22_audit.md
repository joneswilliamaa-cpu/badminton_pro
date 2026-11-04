# ShuttleSet22 — dataset audit

Fetched and audited 2026-09-16 from `https://github.com/wywyWang/CoachAI-Projects` at `45517f7d4cb9`.
Licence MIT. Local path `data\shuttleset22`.

**`DATA_QUALITY_GATE = PASS`** — structure and integrity only. Label approval,
leakage and split approval are separate gates and are not asserted here.

## Integrity

```
set files          140   (140 readable, 0 corrupt)
total bytes        5,622,414
match.csv sha256   95260cc5ee102e0ef72ddb54114f1363...
column schemas     1   (a single schema across every set file)
```

Per-file SHA-256 for all 140 set files is in `shuttleset22_audit.json`.

## Counts

```
matches            58
set files          140
rallies            4,944
strokes            52,356
stroke classes     19
player slots       2  (A/B)
named people       35
```

### These counts are larger than the paper's, and that is expected

The ShuttleSet22 README describes a benchmark of 30,172 train + 1,400
validation + 2,040 test strokes (33,612) over 3,992 rallies. This audit measures
**52,356 strokes over 4,944 rallies**
because the `set/` tree is the full corpus — ShuttleSet22 extends ShuttleSet and
the directory carries both the original and the 2022 matches. The published
split files were not found at the paths tried (`train.csv`, `val.csv`,
`test.csv` under the dataset directory all return HTTP 404), so **the official
benchmark partition is not reproduced here**. A split built in Phase 1 will be
this project's own and must be labelled as such, never as the paper's.

## Stroke classes

| label | published gloss | count | share |
|---|---|---:|---:|
| `放小球` | net shot | 9,262 | 17.69% |
| `挑球` | lob | 8,831 | 16.87% |
| `擋小球` | return net | 5,628 | 10.75% |
| `長球` | clear | 5,000 | 9.55% |
| `殺球` | smash | 4,032 | 7.70% |
| `切球` | drop | 3,942 | 7.53% |
| `發短球` | short service | 3,054 | 5.83% |
| `推球` | push | 2,797 | 5.34% |
| `點扣` | wrist smash | 2,371 | 4.53% |
| `過度切球` | **not in the published table** | 1,087 | 2.08% |
| `未知球種` | **not in the published table** | 1,078 | 2.06% |
| `發長球` | long service | 1,029 | 1.97% |
| `勾球` | cross-court net shot | 877 | 1.68% |
| `平球` | drive | 794 | 1.52% |
| `後場抽平球` | back-court drive | 783 | 1.50% |
| `撲球` | rush | 660 | 1.26% |
| `防守回挑` | defensive return lob | 612 | 1.17% |
| `防守回抽` | defensive return drive | 493 | 0.94% |
| `小平球` | driven flight | 26 | 0.05% |

Imbalance ratio largest:smallest = **356.23:1**. Largest class share 17.69%. Classes under 1%: `小平球`, `防守回抽`.

### Two label findings that a mapping keyed on the README would get wrong

**1. `過度切球` (1,087 strokes) is not in the published table.** The README lists
`過渡切球` glossed *passive drop* — 渡 (U+6E21, *to cross over*) where the data
writes 度 (U+5EA6, *degree*). One character apart, and `過渡切球` appears **zero**
times in the files. Any mapping written from the README silently drops all 1,087
rows. The likely reading is that the data carries a typo for *passive drop*, but
that is a domain judgement and the label is left exactly as published.

**2. `未知球種` (1,078 strokes) means *unknown shot type*.** It is an explicit
absence marker, not a 19th stroke class. Counting it as a class would train a
classifier to predict "unknown" as an outcome. It must be excluded from the
label space, and excluding it is a data decision, not a silent filter — so it is
recorded here and in the manifest as `LABEL_NOT_IN_PUBLISHED_TABLE`.

18 documented types − 1 never observed (`過渡切球`) + `過度切球` + `未知球種` = **19 observed**. The arithmetic reconciles.

## Pose, shuttle and court columns

```
pose keypoints      ABSENT
court positions     player_location_x, player_location_y, opponent_location_x, opponent_location_y, player_location_area
shuttle columns     hit_x, hit_y, landing_x, landing_y, hit_height, landing_height, hit_area, landing_area
url column          False
```

The position columns are annotated court coordinates and areas, **not joint
coordinates**. This is the fact behind the three unavailable pose features in
the compatibility report.

## Missing values

| column | missing | of | note |
|---|---:|---:|---|
| `flaw` | 51,271 | 52,356 | exception marker; absent is the normal case |
| `aroundhead` | 47,788 | 52,356 | annotated only where applicable |
| `getpoint_player` | 47,516 | 52,356 | recorded once per rally, not per stroke |
| `lose_reason` | 47,516 | 52,356 | recorded once per rally |
| `win_reason` | 47,516 | 52,356 | recorded once per rally |
| `backhand` | 33,340 | 52,356 | annotated only where applicable |
| `hit_x` | 5,764 | 52,356 | **material** — the striker contact coordinate |
| `hit_y` | 5,764 | 52,356 | **material** — the striker contact coordinate |
| `hit_area` | 5,760 | 52,356 | see audit json |
| `landing_x` | 882 | 52,356 | see audit json |

Unparseable frame numbers: **0**. 
Exact duplicate rows (canonicalised key): **0**.

`hit_x`/`hit_y` missing on 5,764 strokes (11.0%) matters: those are the
coordinates every reconstructible feature depends on, so those strokes cannot
yield a 19-feature vector even in the reduced form.

## Player identity and split feasibility

```
named people                  35 (publisher claims 35 — reconciles)
match-graph components        2 (sizes [32, 26])
match-disjoint split          POSSIBLE
player-disjoint 2-way split   POSSIBLE
player-disjoint 3-way split   IMPOSSIBLE
```

Player identity **is** recoverable: `match.csv` carries `winner` and `loser` as
full names, and the README states slot A is the match winner — so the per-stroke
A/B slot resolves to a person through the match. A split on the slot column
alone isolates nobody and must never be called player-disjoint.

The 58 matches form **2 connected components** under shared players (32 and 26
matches). So a two-way player-disjoint split is achievable, and a three-way one
is not without breaking a component. That is a materially better position than
the BFMD corpus, which is a single component.

## What was not done

No model was trained. No label was mapped, approved or corrected. No row was
repaired, dropped or coerced. The audit reports what the files contain.
