# ShuttleSet SERVE / DEFENCE Extraction Report

2026-09-15 · **Nothing was merged. Nothing was approved.**

```
SERVE_DEFENCE_DATA_APPROVED = false
STROKE_CLASSIFIER_TRAINING_APPROVED = false
INTEGRATION_BLOCKED = true
```

---

## 1. Source

Official repository: **`github.com/wywyWang/CoachAI-Projects`**. No mirror used.

| dataset | version | matches | set files | missing | paper |
|---|---|---|---|---|---|
| **ShuttleSet** | KDD 2023 | 44 | 104 | **0** | [arXiv 2306.04948](https://arxiv.org/abs/2306.04948) |
| **ShuttleSet22** | IJCAI-23 CoachAI Challenge | 58 | 140 | **0** | [arXiv 2306.15664](https://arxiv.org/abs/2306.15664) |

Annotations only — **no video was downloaded**. ShuttleSet ships YouTube URLs, not media.

> **Licence: `NOT_DECLARED_IN_THE_FETCHED_FILES`.** No SPDX licence accompanies the
> annotation CSVs at the fetched paths, and the repository's terms were **not** inspected
> as part of this retrieval. No licence claim is made. Redistribution or integration
> requires checking upstream first.

---

## 2. The source terminology is Chinese

The task brief names labels in English — `long service`, `defensive return drive`. **The
data does not contain those strings.** ShuttleSet's `type` column is Traditional Chinese;
the English names are the README's translation glosses.

Both are carried on every row: `source_label` verbatim, `source_label_english_gloss`
alongside. Neither replaces the other.

| brief's English name | actual source label |
|---|---|
| `short service` | `發短球` |
| `long service` | `發長球` |
| `defensive return lob` | `防守回挑` |
| `defensive return drive` | `防守回抽` |
| `push` | `推球` |
| `return net` | `擋小球` |
| `passive drop` | `過度切球` |

**Known discrepancy, recorded not normalised:** the README spells the passive drop
`過渡切球`; the data contains `過度切球`. The data spelling is used.

19 distinct labels exist across both datasets, 88,840 strokes total. Full inventory in
`SHUTTLESET_LABEL_INVENTORY.json`.

---

## 3. Extraction

25,732 rows matched the seven labels of interest. After removing exact duplicates:

| bucket | rows | source labels |
|---|---|---|
| **SERVE** | **6,081** | `發短球` 4,781 · `發長球` 1,300 |
| **DEFENCE** | **1,678** | `防守回挑` 871 · `防守回抽` 807 |
| **RELATED (needs review)** | **15,851** | `擋小球` 8,607 · `推球` 5,085 · `過度切球` 2,159 |
| **total retained** | **23,610** | |

Every row preserves: source dataset and version, original sample id, match, rally, set,
player (A/B), stroke ordinal, verbatim source label, gloss, frame number, timestamp, video
reference, hit/landing/player/opponent locations and areas, aroundhead, backhand, scores,
flaw, source file path, source URL, proposed project label, and review status.

**No source label was overwritten.** `approved_project_label` is `null` on all 23,610 rows.

---

## 4. The duplicate trap — and why it nearly went unnoticed

**Eight match folders appear in BOTH ShuttleSet and ShuttleSet22 with identical
per-stroke content.** Within the seven extracted labels alone this is **2,122 duplicate
strokes**.

My first content key found **zero** duplicates. The reason:

> ShuttleSet writes `ball_round` as `1.0` and `frame_num` as `10478.0`; ShuttleSet22
> writes `1` and `18300`. The values are identical; the *strings* are not.

Hashing the raw strings makes two copies of the same stroke look distinct — and a split
keyed on `dataset:match` would then place one copy in TRAIN and the other in TEST. **The
dataset prefix would have created the leakage it was meant to prevent.** Numerics are
canonicalised before hashing.

The eight shared matches are listed in `SERVE_DEFENCE_LEAKAGE_REPORT.json`.

---

## 5. Data quality

| check | result |
|---|---|
| exact duplicates removed | **2,122** |
| rows rejected | **0** |
| invalid temporal ranges | 0 |
| inconsistent player or rally IDs | 0 |
| corrupted files | 0 |
| **missing video reference** | **12,849 rows flagged** |

**ShuttleSet22's `match.csv` has no `url` column at all** — it carries `db` where
ShuttleSet carries `url`. So none of its 58 matches has a video reference.

My first pass treated that as disqualifying and rejected **14,971 rows (58%)**. That was
wrong: the brief asks to *report* missing references, and says not to discard silently.
Missing video is now a **flagged warning on a retained row**, not a rejection. Discarding
would have thrown away the larger of the two datasets over a column it never had.

---

## 6. Leakage — the finding that blocks integration

### 5 of the 9 players in the existing corpus also appear in ShuttleSet

| existing corpus | ShuttleSet spelling |
|---|---|
| Chou Tien Chen | CHOU Tien Chen |
| **Anders Antonsen** | Anders ANTONSEN |
| **Shi Yu Qi** | SHI Yuqi |
| Kunlavut Vitidsarn | Kunlavut VITIDSARN |
| Li Shi Feng | LI Shi Feng |

This matters more than it first appears. The existing corpus **already** fails player
isolation — 6 of 9 players span partitions — and **Shi Yu Qi and Anders Antonsen are the
two who cannot be isolated at any cost** (they appear in 10 of 12 matches). Both are in
ShuttleSet.

Merging would add thousands of strokes from players already on both sides of the
train/test boundary. Player overlap is reported **separately from match overlap** because
technique is stable across matches and tournaments: match-level isolation does not close
this channel.

**Match-name overlap with the existing corpus is 0**, but the two corpora use different
identifier conventions, so an empty intersection is weak evidence. The player overlap is
the reliable signal.

### Train/test contamination

`NOT_APPLICABLE` — no ShuttleSet sample has been placed in any partition. Nothing was
written into `TRAINING_DATASET.jsonl`.

---

## 7. Proposed mapping — every row requires approval

| original label | gloss | proposed | status | strokes |
|---|---|---|---|---|
| `發短球` | short service | `SERVE` | **Requires approval** | 4,781 |
| `發長球` | long service | `SERVE` | **Requires approval** | 1,300 |
| `防守回抽` | defensive return drive | `DEFENCE` | **Requires approval** | 807 |
| `防守回挑` | defensive return lob | `DEFENCE` | **Requires approval** | 871 |
| `推球` | push | `NEEDS_REVIEW` | **Requires approval** | 5,085 |
| `擋小球` | return net | `NEEDS_REVIEW` | **Requires approval** | 8,607 |
| `過度切球` | passive drop | `NEEDS_REVIEW` | **Requires approval** | 2,159 |

**`BLOCK`, `LIFT`, `PUSH`, `PASSIVE DROP` and `RETURN NET` were NOT merged into
`DEFENCE`.** They remain separate source labels in a review queue.

Two substantive warnings for the reviewer:

- **The defensive labels have two plausible targets each.** `防守回抽` is a *drive* by
  stroke shape and *defence* by situation; `防守回挑` is a *lift* by shape and *defence*
  by situation. The project taxonomy contains both axes, so these cannot be assigned
  without first deciding **which axis `DEFENCE` names**. `DEFENCE` is currently
  `NOT_ESTABLISHED` — it has no definition for them to satisfy.
- **`SERVE` has no home.** It is `INACTIVE` in the project taxonomy and absent from the
  seven pending stroke definitions. Admitting 6,081 serve samples requires a **formal
  taxonomy expansion**, which is a separate decision from approving a mapping.

---

## 8. Approval status

| gate | state |
|---|---|
| registered domain reviewers | **0** |
| approved mappings | **0 of 7** |
| approved samples | **0 of 23,610** |
| `DEFENCE` | `NOT_ESTABLISHED` |
| `SERVE` | taxonomy not expanded |
| split policy | unapproved; existing corpus already fails player isolation |
| **integration into `TRAINING_DATASET.jsonl`** | **BLOCKED** |

No reviewer was registered, no approval fabricated, no label invented, no sample merged,
no production logic touched.

---

## 9. Files created

`SHUTTLESET_SOURCE_METADATA.json` · `SHUTTLESET_LABEL_INVENTORY.json` ·
`SERVE_CANDIDATES.jsonl` (6,081) · `DEFENCE_CANDIDATES.jsonl` (1,678) ·
`RELATED_DEFENCE_REVIEW.jsonl` (15,851) · `SHUTTLESET_LABEL_MAPPING_PROPOSED.json` ·
`SERVE_DEFENCE_DATA_QUALITY_REPORT.json` · `SERVE_DEFENCE_LEAKAGE_REPORT.json` ·
`SERVE_DEFENCE_EXTRACTION_REPORT.md` · `SERVE_DEFENCE_REVIEW_QUEUE.jsonl` (23,610)

---

```
SERVE_DEFENCE_DATA_APPROVED = false
STROKE_CLASSIFIER_TRAINING_APPROVED = false
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
INTEGRATION_BLOCKED = true
```
