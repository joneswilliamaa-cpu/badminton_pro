# Stroke dataset compatibility audit

Audit only. No model trained, no checkpoint modified, no mapping approved, no reviewer
registry or annotation policy touched — including the registration you authorised in the
previous task, which this brief explicitly forbids me from applying.

---

## 1. Executive summary

**Can external data reduce the 918-event BFMD review workload? `NO`.**

Of the four datasets named, **two do not exist on disk** and the two that do are **one
corpus stored twice** plus BFMD itself.

The one corpus that carries serve-subtype labels — ShuttleSet22, with 3,054 short-serve
and 1,029 long-serve annotations — has **zero video and zero extracted frames**. Its
labels are real; they simply cannot produce the 31-frame window this classifier consumes.
Its mappings are also unapproved, and cross-lingual.

**BFMD human annotation remains necessary, in full.**

## 2. Dataset inventory

| Dataset | On disk | Local path | Annotations | Matches | Videos | Frames | Labels |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **BFMD** | **yes** | `dataset/BFMD_data` | 11,301 | 12 | **12** | **11,317** | 12 |
| **ShuttleSet22** | **yes** | `data/shuttleset22` | 52,356 | **58** | 0 | 0 | 19 |
| **ShuttleSet** | see below | `badminton_dataset/raw/shuttleset` | — | — | 0 | 0 | — |
| **BadmintonDB** | **no** | — | — | — | — | — | — |
| **Fine-Badminton** | **no** | — | — | — | — | — | — |

**ShuttleSet is not a separate dataset here.** `badminton_dataset/raw/shuttleset/`
contains exactly one child, `shuttleset22/`, and its 142 CSV files are **byte-identical**
to `data/shuttleset22` (verified by content hash). The project manifest names ShuttleSet
and ShuttleSet22 as two discovered datasets; on disk they are one corpus stored twice.

**BadmintonDB** — searched `badminton_dataset/raw/badmintondb`, `dataset/badmintondb`,
`data/badmintondb`: absent. Source `github.com/kwban/badminton-db`. A prior inspection in
this repository records 9 matches / 811 rallies / 9,671 strokes **from its own paper and
README**, with annotation files never retrieved.

**Fine-Badminton** — **zero references anywhere in this repository**: no directory, no
manifest entry, no README mention, no config, no code. It was never acquired or declared.

## 3. Dataset structure

| Property | BFMD | ShuttleSet22 | BadmintonDB | Fine-Badminton |
| --- | --- | --- | --- | --- |
| Videos | **AVAILABLE** (12) | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE |
| Extracted frames | **AVAILABLE** (11,317) | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE |
| Frame IDs | **AVAILABLE** | **AVAILABLE** (52,356/52,356) | UNKNOWN | UNKNOWN |
| Timestamps | derived from frame/fps | **AVAILABLE** (52,356/52,356) | UNKNOWN | UNKNOWN |
| Match IDs | **AVAILABLE** (12) | **AVAILABLE** (58) | UNKNOWN | UNKNOWN |
| Rally IDs | **AVAILABLE** | **AVAILABLE** | UNKNOWN | UNKNOWN |
| Player IDs | **AVAILABLE** | **AVAILABLE** | UNKNOWN | UNKNOWN |
| Shuttle position | NOT_AVAILABLE in labels | **AVAILABLE** (`hit_x/y`, `landing_x/y`) | UNKNOWN | UNKNOWN |
| Pose/keypoints | separate `pose/` dir | NOT_AVAILABLE | UNKNOWN | UNKNOWN |
| Court info | `court/` + `court_perframe/` | `homography.csv` | UNKNOWN | UNKNOWN |
| Format | Label Studio JSON → per-hit JSON | CSV | UNKNOWN | UNKNOWN |

ShuttleSet22's annotation schema is notably rich — `rally, ball_round, time, frame_num,
player, server, type, aroundhead, backhand, hit_height, hit_area, hit_x/y,
landing_height/area/x/y, lose_reason, win_reason`. **Its weakness is media, not
metadata.**

## 4. Original taxonomies, verbatim

Extracted without renaming.

**BFMD (12):** `net_shot` 2875, `lift` 2098, `smash` 1354, `block` 919, `drop` 905,
`drive` 868, `serve` 833, `clear` 606, `push` 510, `press` 155, `net_kill` 93,
`flick_serve` 85.

**ShuttleSet22 (19):** 放小球 9262, 挑球 8831, 擋小球 5628, 長球 5000, 殺球 4032,
切球 3942, **發短球 3054**, 推球 2797, 點扣 2371, 過度切球 1087, 未知球種 1078,
**發長球 1029**, 勾球 877, 平球 794, 後場抽平球 783, 撲球 660, 防守回挑 612,
防守回抽 493, 小平球 26.

## 5. 9-class coverage (direct / candidate / ambiguous)

| Production class | BFMD | ShuttleSet22 | BadmintonDB | Fine-Badminton |
| --- | --- | --- | --- | --- |
| Smash | **1354** / 0 / 0 | 0 / 4032 / 0 | — | — |
| Drop | **905** / 0 / 0 | 0 / 3942 / 0 | — | — |
| Clear | **606** / 0 / 0 | 0 / 5000 / 0 | — | — |
| Drive | **868** / 0 / 0 | 0 / 794 / 0 | — | — |
| Lift | **2098** / 0 / 0 | 0 / 8831 / 0 | — | — |
| Net Shot | **2875** / 0 / 0 | 0 / 9262 / 0 | — | — |
| High Serve | 0 / 0 / **833** | 0 / **1029** / 0 | — | — |
| Flick Serve | **85** / 0 / 833 | 0 / 0 / 0 | — | — |
| Low Serve | 0 / 0 / **833** | 0 / **3054** / 0 | — | — |

BFMD supplies 7 of 9 classes directly. The two it cannot supply are exactly the two the
production gate is blocked on.

## 6. Serve coverage

| | BFMD | ShuttleSet22 |
| --- | --- | --- |
| **High Serve** | 0. Original label `serve` (833) is undifferentiated | 1,029 as 發長球 ("long serve"). Media: **none**. Mapping confidence: **CANDIDATE** |
| **Flick Serve** | **85** as `flick_serve`. Media: **complete**. Confidence: DIRECT | **0** — no flick-serve label exists in this corpus |
| **Low Serve** | 0. Same undifferentiated `serve` | 3,054 as 發短球 ("short serve"). Media: **none**. Confidence: **CANDIDATE** |

The two corpora are almost exactly complementary and **neither is sufficient alone**:
BFMD has the media and the flick serve but no high/low distinction; ShuttleSet22 has the
high/low distinction but no media and no flick serve.

`serve → High Serve` and `serve → Low Serve` are marked **AMBIGUOUS** and are not applied.

## 7–8. Media and temporal compatibility

Production requires a contiguous 31-frame window: 15 before contact, contact, 15 after.

| Dataset | Classification | Why |
| --- | --- | --- |
| **BFMD** | **TEMPORALLY_COMPATIBLE** | 12/12 videos present; all 918 serve events verified inside their video with 15 frames of headroom each side |
| **ShuttleSet22** | **NOT_COMPATIBLE** | frame numbers and timestamps are present for all 52,356 strokes, but there is **no video and no frame** to read. Annotations would support windows if media were acquired |
| **BadmintonDB** | **UNKNOWN** | not on disk; referenced as YouTube links |
| **Fine-Badminton** | **UNKNOWN** | not present, not referenced |

## 9. Feature compatibility

| Feature | BFMD | ShuttleSet22 |
| --- | --- | --- |
| Player boxes | DERIVABLE_FROM_MEDIA (+ `player_bbox/`) | NOT_AVAILABLE |
| Player identity | DIRECTLY_AVAILABLE | DIRECTLY_AVAILABLE |
| Shuttle position | DERIVABLE_FROM_MEDIA (+ `shuttle/`) | DIRECTLY_AVAILABLE (`hit_x/y`) |
| Court geometry | DIRECTLY_AVAILABLE | DIRECTLY_AVAILABLE (`homography.csv`) |
| Pose/keypoints | DIRECTLY_AVAILABLE (`pose/`) | NOT_AVAILABLE |
| Temporal motion | DERIVABLE_FROM_MEDIA | NOT_AVAILABLE |
| Contact frame | DIRECTLY_AVAILABLE | DIRECTLY_AVAILABLE (`frame_num`) |

ShuttleSet22's coordinates are **its own** court-space annotations, not this pipeline's
104-feature domain. Using them would require a second, unvalidated feature path — not a
substitution.

## 10. Licence and provenance

| Dataset | Licence | Commercial | Training | Redistribution | Attribution | Status |
| --- | --- | --- | --- | --- | --- | --- |
| BFMD | **no licence file** | UNKNOWN | UNKNOWN | **NOT_APPROVED** (BWF broadcast) | unknown | **RESTRICTED** |
| ShuttleSet22 | **no licence file present** | UNKNOWN | UNKNOWN | UNKNOWN | likely citation | **UNKNOWN** |
| BadmintonDB | not retrieved | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | **UNKNOWN** |
| Fine-Badminton | n/a | — | — | — | — | **NOT_PRESENT** |

No licence file was found in any corpus directory. ShuttleSet22's upstream is an academic
repository (CoachAI-Projects, KDD 2023) whose terms were **not verified offline** — I am
not claiming them either way. For **Fine-Badminton** the brief asked me to verify the
licence from the authoritative source; I cannot, because the dataset is not present and I
have no network access. Status: **UNKNOWN**, not "permissive".

## 11. Match-level split compatibility

| Dataset | Verdict | Evidence |
| --- | --- | --- |
| BFMD | **MATCH_SPLIT_SUPPORTED** | 12 stable match ids; existing 8/2/2 split verified with 0 overlap |
| ShuttleSet22 | **MATCH_SPLIT_SUPPORTED** | 58 match directories + `match.csv` with 58 rows |
| BadmintonDB | **UNKNOWN** | not on disk |
| Fine-Badminton | **UNKNOWN** | not present |

## 12. Overlap

| Pair | Verdict |
| --- | --- |
| `data/shuttleset22` ↔ `badminton_dataset/raw/shuttleset/shuttleset22` | **CONFIRMED_OVERLAP** — byte-identical, 142 CSVs each |
| ShuttleSet ↔ ShuttleSet22 | **CONFIRMED_OVERLAP** — one corpus, two paths |
| BFMD ↔ ShuttleSet22 | **NO_OVERLAP_FOUND** — different tournaments, naming and schema; no shared match name |
| Anything ↔ BadmintonDB / Fine-Badminton | **UNKNOWN** — absent |

Treating ShuttleSet and ShuttleSet22 as independent would double-count 52,356 strokes.

## 13. Candidate mappings

`reports/stroke_dataset_mapping_candidates.json` — **32 candidates, 0 approved.**

- **7 DIRECT** (BFMD, same label strings already used by the production display taxonomy)
- **8 CANDIDATE** (all ShuttleSet22, all cross-lingual, all requiring approval)
- **1 AMBIGUOUS** (`serve` → High/Low/Flick)
- **1 UNMAPPED** (Flick Serve has no ShuttleSet22 equivalent)
- **15 NOT_APPLICABLE**

One caveat on the DIRECT rows: they are direct because the strings match and the current
checkpoint was trained on them — **the definitions were never formally compared** against
a production definition document, because none exists.

## 14. Manual annotation reduction

| | Events |
| --- | --- |
| Current manual workload | **918** |
| Directly usable from external data | **0** |
| Requires human mapping (ShuttleSet22 serve labels) | 4,083 |
| Requires human review (BFMD) | 918 |
| **Remaining manual workload** | **918** |

**Reduction achievable today: 0 events.**

The only available reduction is internal, not external: setting
`existing_bfmd_flick_serve_policy` to `ACCEPT_AS_SOURCE_GROUND_TRUTH` removes the 85
existing flick_serve events, leaving **833**. That is a policy decision about BFMD's own
annotations and owes nothing to any external dataset.

## 15. Training data options

| Option | Status | Notes |
| --- | --- | --- |
| BFMD alone, 7 classes | **REQUIRES_ANNOTATION** | media and labels complete for 7 of 9; High/Low Serve absent |
| BFMD + human serve review | **REQUIRES_ANNOTATION** | the only path to all 9 classes with today's assets |
| BFMD + ShuttleSet22 labels | **NOT_SUITABLE** | ShuttleSet22 has no media; its labels cannot produce feature windows |
| BFMD + ShuttleSet22 **if video acquired** | **REQUIRES_MAPPING** | would need media acquisition, licence determination, and 8 approved cross-lingual mappings |
| BadmintonDB | **NOT_SUITABLE** | not on disk; labels are forehand/backhand-split, an axis this project marks BLOCKED |
| Fine-Badminton | **UNKNOWN** | not present, not referenced, licence unverifiable offline |

## 16. Remaining blockers

1. `high_serve` / `low_serve` have **0 usable examples** anywhere.
2. ShuttleSet22 has the labels but **no media** — the single decisive fact.
3. **0 approved mappings**; reviewer registry EMPTY.
4. BFMD licence unresolved; ShuttleSet22 licence unverified.
5. BadmintonDB and Fine-Badminton absent.

## 17. Required human approvals

- Register a qualified `BADMINTON_DOMAIN_REVIEWER`.
- Decide `existing_bfmd_flick_serve_policy` (918 → 833).
- If ShuttleSet22 is ever to be used: approve 8 cross-lingual mappings **and** acquire
  media **and** establish licence.

## 18. Recommended next engineering step

**None. The next step is not engineering.**

Every engineering path was audited and none reduces the work. The next step is a
registered reviewer working the BFMD queue — the corpus with complete media, stable match
ids, a verified leakage-free split and 7 of 9 classes already covered.

The most valuable *engineering* action would be acquiring ShuttleSet22's source video,
since that corpus already has 4,083 serve-subtype labels with frame numbers. But that is a
media-acquisition and licensing project, and it would still need 8 approved cross-lingual
mappings before a single example could be used.

---

## Final decision gate

> **Can we reduce the 918 BFMD human-review workload using verified external data?**
>
> # NO

**Evidence:** Fine-Badminton and BadmintonDB are not present. ShuttleSet and ShuttleSet22
are one corpus stored twice, and it has **0 videos and 0 frames** — so none of its 4,083
serve-subtype labels can produce the 31-frame window the classifier requires. Its mappings
are unapproved and cross-lingual. No external corpus supplies a single compatible,
licensed, provenance-safe serve example.

**BFMD human annotation remains necessary**: 918 events, or 833 if the flick-serve policy
is changed.
