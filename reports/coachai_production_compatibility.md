# CoachAI Badminton Challenge — production compatibility audit

Audit only. Nothing trained. Reviewer registry, BFMD annotations, annotation policy,
production checkpoint and approved mappings all untouched.

---

# RESULT: `ACCESS_REQUIRED`

The licence permits the intended use. The annotations are strong and directly relevant.
**The media does not exist locally and cannot be obtained offline**, so not one sample
meets the usability bar today.

This is not a permanent `NOT_USABLE`: acquire the source video and the corpus becomes a
serious candidate — but it would then still be `USABLE_WITH_APPROVAL`, because the serve
mappings remain unapproved and frame alignment would have to be re-established.

---

## 1. What is actually here — and an identity finding

**The CoachAI challenge data is already in this repository, under another name.**

`PUBLIC_STROKE_DATASET_MANIFEST.json` records ShuttleSet22's source as
`github.com/wywyWang/CoachAI-Projects/tree/main/**CoachAI-Challenge-IJCAI2023**/ShuttleSet22`,
fetched at revision `45517f7d4cb9`. What this project calls "ShuttleSet22" **is** the
CoachAI Badminton Challenge (IJCAI-2023) stroke corpus.

| | |
| --- | --- |
| Local path | `data/shuttleset22` (5.7 MB, 142 CSVs) |
| Paper | arXiv:2306.15664, IT4PSS @ IJCAI-23 |
| Publisher | Advanced Database System Laboratory, NYCU |

**Track 1 itself was never fetched.** Track 1 is the video-annotation task and would be
the component carrying match video and hit-frame labels. No Track 1 file, video or
hit-frame artefact exists anywhere in this repository. I have no network access, so I
could not retrieve it, inspect its contents, or verify its licence separately.

## 2–5. Files, video, annotations, HitFrame

| Item | Finding |
| --- | --- |
| Files | `match.csv` (58 rows), `homography.csv`, `set/` with 58 match folders |
| **Video** | **0 files.** No video, no extracted frames, anywhere |
| Annotations | **52,356 stroke rows**, 4,944 rallies, 19 distinct labels |
| **HitFrame** | **`frame_num` on 52,356 / 52,356 rows — 100 %** |

`frame_num` is the closest equivalent to our contact frame: it identifies *which* frame of
the source video the stroke occurs on. It is complete. There is simply no pixel data at
that index.

## 6. FPS and resolution — **neither is recorded**

`match.csv` carries `id, video, tournament, round, year, month, day, set, duration,
winner, loser, downcourt, db`. **No fps field. No resolution field.**

FPS is only approximately derivable: `time` is truncated to whole seconds, so `frame_num /
time` yields a **range of 30.0–31.0**, not a value. That is enough to say "about 30 fps"
and not enough to align a frame index.

## 7–8. Match and rally IDs

| | |
| --- | --- |
| Match IDs | **AVAILABLE** — 58 match folders, plus `match.csv` id and video name |
| Rally IDs | **AVAILABLE** — `rally` column, 4,944 distinct rally keys |
| Video IDs | **NAMES ONLY** — the `video` column names a match video that is not included |

## 9–12. Stroke and serve counts

| Label | Gloss | Count |
| --- | --- | --- |
| 發短球 | short service | **3,054** |
| 發長球 | long service | **1,029** |
| **Total serves** | | **4,083** |
| Flick-serve equivalent | | **0 — no such label exists** |

Other strokes: 放小球 9,262 · 挑球 8,831 · 擋小球 5,628 · 長球 5,000 · 殺球 4,032 ·
切球 3,942 · 推球 2,797 · 點扣 2,371 · 過度切球 1,087 · 未知球種 1,078 · 勾球 877 ·
平球 794 · 後場抽平球 783 · 撲球 660 · 防守回挑 612 · 防守回抽 493 · 小平球 26.

Serves appear in **all 58 matches**.

## 13. Temporal window — **not constructible**

Required: 31 frames (15 before contact, contact, 15 after).

**Constructible now: NO.** `frame_num` says which frame; there is no video to read it from.

**If video were acquired: PROBABLE, BUT UNVERIFIED.** One risk deserves naming rather than
discovering later: `frame_num` indexes *the authors' own copy* of each video. A
differently encoded, differently trimmed or differently sourced download will not share
that indexing, and the corpus records **no fps, no duration-to-frame anchor and no
checksum** to verify alignment against. Alignment would have to be re-established per
match, and a silent off-by-N would poison every window built from it.

## 14. Feature compatibility against our pipeline

| Our requirement | CoachAI provides |
| --- | --- |
| Contact frame | **AVAILABLE** (`frame_num`) |
| 15 before / 15 after | **NOT_AVAILABLE** — needs video |
| Player | PARTIAL — player name per stroke, no bounding box |
| Shuttle | PARTIAL — `hit_x/y`, `landing_x/y` in the authors' court space, not our shuttle track |
| Court | **AVAILABLE** — `homography.csv`: homography matrix + four court corners per video |
| Pose / features | **NOT_AVAILABLE** |

The 104-feature window cannot be built from these annotations. It needs pose and per-frame
tracking, both of which require the video. The coordinates that *are* present are the
authors' own court-space measurements — using them would mean a second, unvalidated
feature path, not a substitution into ours.

## 15. Match-level split support

**SUPPORTED.** 58 stable match identifiers, all 58 containing serves.

## 16. Overlap with BFMD — `NO_OVERLAP_FOUND`

Token similarity surfaced 10 candidate pairs. **I inspected every one and rejected all
ten.** The shared tokens are player surnames (Antonsen, Vitidsarn) and tournament-series
names (Malaysia, Petronas, Open) across **different years with different opponents** —
e.g. BFMD's *Malaysia Open 2025 Naraoka vs Antonsen* against ShuttleSet22's *Malaysia Open
2022 Axelsen vs Momota*. Year ranges are disjoint: BFMD 2023–2025, ShuttleSet22 2021–2022.

One related risk worth recording: **the same players appear in both corpora.** Match-level
splitting protects against match leakage, not player leakage. That question does not exist
today but would arise the moment the two corpora were combined.

## 17–20. Licence, commercial use, redistribution, attribution, provenance

Established by a prior review in this repository (2026-09-16) with direct evidence, not
inference:

| | |
| --- | --- |
| Licence | **MIT**, Copyright (c) 2022 Wei-Yao Wang |
| Evidence | `/LICENSE` at repository root, HTTP 200, unmodified MIT template |
| **Commercial use** | **PERMITTED** |
| **Redistribution** | **PERMITTED**, notice retained |
| **Attribution** | **REQUIRED** — MIT notice; README additionally requests citation of ShuttleSet22 (Wang, Du, Peng) and ShuttleSet (Wang, Huang, Ik, Peng) |
| Provenance | repository + revision `45517f7d4cb9` + paper + publisher, all recorded |

**Two uncertainties recorded rather than resolved:**

1. The MIT licence sits at the repository root and names "the Software". Whether the
   authors intend it to cover the **data** as distinct from the code is not separately
   stated anywhere fetched; no dataset-specific licence file exists.
2. GitHub's own detected-licence field could not be read as a second source (API returned
   HTTP 403 at review time).

**Track 1's licence is UNKNOWN** — not fetched, not verifiable offline. It must not be
assumed to inherit MIT.

## Usability test — 3 of 6 criteria fail

| Criterion | Result |
| --- | --- |
| Media exists | **FAIL** |
| Annotation exists | PASS |
| Temporal window constructible | **FAIL** |
| Taxonomy mapping approved | **FAIL** |
| Provenance available | PASS |
| Licence permits intended use | PASS |

**Usable samples: 0.**

## Candidate mappings — both UNAPPROVED

| Source | Romanised | Gloss | Count | Candidate target | Status |
| --- | --- | --- | --- | --- | --- |
| 發短球 | fa duan qiu | short service | 3,054 | **candidate** Low Serve | **UNAPPROVED** |
| 發長球 | fa chang qiu | long service | 1,029 | **candidate** High Serve | **UNAPPROVED** |

Recorded as candidates only. *Short* is not stated to mean *low*, and *long* is not stated
to mean *high* — these are plausible equivalences from different coaching vocabularies, and
that is a badminton-domain judgement, not a translation. Both remain UNAPPROVED pending
explicit domain approval.

## Workload effect

| | |
| --- | --- |
| BFMD serve events | **918** (833 generic + 85 flick) |
| CoachAI usable samples | **0** |
| **Reduction** | **0 events** |
| **Remaining manual workload** | **918** |

## What would change this

1. **Acquire the source video** for some or all 58 matches — the single decisive step.
2. **Re-establish frame alignment** per match against the authors' indexing, with a
   verification method, since none ships with the corpus.
3. **Obtain domain approval** for 發短球 → Low Serve and 發長球 → High Serve.
4. **Fetch and licence-check Track 1 separately** if its video/hit-frame component is
   wanted; its terms are not established.

Even completed, this yields **no flick-serve evidence** — that class exists only in BFMD.

---

## Final result

# `ACCESS_REQUIRED`

Licence permits it. Annotations are complete, well-structured and cover both serve
subtypes across 58 matches with full frame indexing. The blocker is **media access**, and
after that, **mapping approval**. Today it removes **0** events from the 918-event BFMD
review queue.
