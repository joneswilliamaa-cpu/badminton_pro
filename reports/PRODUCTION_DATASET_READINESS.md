# Production dataset readiness

**Status: `DATA_BLOCKED`** — now **determined**, no longer merely unknown.

> ## Serve collection attempt, 2026-09-24 — refused at the rights gate
>
> 0 videos ingested, 0 candidates, 0 annotated, no training. `RIGHTS_GATE_BLOCKED`:
> `config/footage_rights_declaration.json` is EMPTY — 23 candidates surveyed, **0 declared**. No
> declaration was written on the user's behalf.
>
> **The "only two classes are missing" premise is false.** smash 1,354 / drop 905 / clear 606 /
> drive 868 / lift 2,098 / net_shot 2,875 / flick_serve 85 are **exactly the BFMD counts**, every
> row `LICENSE_BLOCKED`, and `annotation_status: APPROVED` appears on **0 of 75,799** rows.
> **All nine classes have zero approved samples.** `high_serve` and `low_serve` are only
> distinctive in having no *source* at all.
>
> **Feasibility:** 2.12 h of video on hand, ~0.54 h plausibly first-party → **~65–135 serve
> events vs a 1,000 minimum (~3–13%)**. Short by an order of magnitude regardless of rights.
>
> Eight gates: **7 `NOT_MEASURED`** (an `all()` over an empty set would have reported PASS) and
> `nine_class_coverage_gate` **FAIL**. `player_independent_split_supported = false`.
> Detail: `reports/serve_collection_report.md` / `.json`.

Taxonomy `production_9_class_v1` (9 classes, frozen). Manifest:
`data/production/manifest/production_manifest.jsonl`, 75,799 rows, **0 training-eligible**.

> ## Rights determination (2026-09-23)
>
> BFMD is **`LICENSE_BLOCKED`** for this project's intended production use. Its own terms are
> **`RESTRICTED_TO_RESEARCH`**, verified verbatim from the official dataset page: *"The
> dataset is provided solely for non-commercial academic research and must not be
> redistributed"* and *"The authors do not own the rights to the videos used in this dataset.
> All video content belongs to BWF TV."*
>
> A separate and larger question is **`NEEDS_HUMAN_RIGHTS_REVIEW`**: BFMD distributes no
> video, yet 14.94 GB of BWF TV broadcast video is held locally, obtained by downloading from
> YouTube with `yt-dlp`. BFMD's research permission cannot authorise that, because BFMD is not
> a party to it.
>
> Full evidence, the ten questions and the inferences deliberately avoided:
> `reports/bfmd_rights_assessment.md` / `.json`.
>
> **This determination does not lift `DATA_BLOCKED`. It confirms it.** The state has moved
> from "rights unknown" to "rights determined and negative". Only a grant from the copyright
> holders — BWF for the footage, the BFMD authors for the annotation layer, **both** — could
> change it.
>
> **Replacement analysis:** no existing source can replace BFMD
> (`reports/bfmd_replacement_analysis.md`). The best candidate covers 6 of 9 classes with 866
> clips, has unknown rights and no annotated contact frame. **No rights-viable corpus in this
> project contains a single serve of any kind.**

Every number below was measured from the repository by
`scripts/build_production_stroke_dataset.py` and `scripts/audit_production_stroke_dataset.py`.
None is carried over from an earlier report.

---

## 1. What data do we already have?

Four stroke-bearing sources, and a large amount of detection/keypoint data that is not
stroke data at all.

| source | stroke records | videos | matches | media | licence |
|---|---|---|---|---|---|
| BFMD | 16,751 | 19 | 19 | **yes** | `LICENSE_BLOCKED` |
| ShuttleSet22 | 52,356 | 0 | 58 | no | `REVIEW_REQUIRED` |
| S2 Doubles | 1,907 | 0 | 3 | no | `LICENSE_UNKNOWN` |
| Roboflow pose-keypoints | 4,785 | 0 | 0 | no (single frames) | `REVIEW_REQUIRED` |

Not stroke data, and not counted above: `rfdetr_data/` (98,788 images, person/racket/
shuttle detection), `dataset_clean/` (14,751 images), three Roboflow detection exports.
These support the perception layer, which is already built and is not being rebuilt.

`data/stroke_production/` was empty apart from one split file — the directory name did not
describe its contents.

## 2. How many samples do we have?

**75,799** manifest rows. Of these, **16,751** have media and a constructible 31-frame
window; **8,791** have media *and* a canonical stroke label.

## 3. How many are production eligible?

**0.** `training_eligible` is a conjunction of six independent clauses. The rows fail
different clauses, which is why the count is zero rather than merely small:

| refusal clause | rows |
|---|---|
| `annotation_status=PENDING` | 75,799 |
| `provenance_status=UNVERIFIED` | 59,048 |
| `temporal_window_not_constructible` | 59,048 |
| `license_status=REVIEW_REQUIRED` | 57,141 |
| `mapping_status=CANDIDATE_ONLY` | 37,700 |
| no canonical `stroke_label` | 29,308 |
| `mapping_status=UNMAPPED` | 23,769 |
| `license_status=LICENSE_BLOCKED` | 16,751 |
| `mapping_status=NOT_IN_TAXONOMY` | 4,079 |
| `license_status=LICENSE_UNKNOWN` | 1,907 |
| `mapping_status=REVIEW_REQUIRED` | 1,460 |
| `existing_bfmd_flick_serve_policy=REVIEW_REQUIRED` | 85 |

## 4. How many samples exist for each of the 9 classes?

| class | any source | with 31-frame window | DIRECT mapping + window | human approved | eligible |
|---|---|---|---|---|---|
| smash | 6,005 | 1,354 | 1,354 | 0 | 0 |
| drop | 4,847 | 905 | 905 | 0 | 0 |
| clear | 5,606 | 606 | 606 | 0 | 0 |
| drive | 1,662 | 868 | 868 | 0 | 0 |
| lift | 11,507 | 2,098 | 2,098 | 0 | 0 |
| net_shot | 12,696 | 2,875 | 2,875 | 0 | 0 |
| **high_serve** | 1,029 | **0** | **0** | 0 | 0 |
| flick_serve | 85 | 85 | 85 | 0 | 0 |
| **low_serve** | 3,054 | **0** | **0** | 0 | 0 |

The "any source" column counts candidate readings across every corpus including
unapproved cross-language glosses. It is not a supply of training data; it is the upper
bound if every open question resolved favourably.

## 5. Which classes are sufficiently represented?

Six have a usable quantity of media-backed samples: `net_shot` (2,875), `lift` (2,098),
`smash` (1,354), `drop` (905), `drive` (868), `clear` (606) — all across 12 matches and 9
players. Whether that is *sufficient* depends on a per-class target this project has never
set; that target is **`PROJECT_POLICY_REQUIRED`** and is not invented here.

Imbalance among media-backed classes is **33.8 : 1** (`net_shot` 2,875 vs `flick_serve` 85).

## 6. Which classes are genuinely missing or underrepresented?

- **`high_serve` — 0 samples with media.** 1,029 exist in ShuttleSet22 as 發長球, a corpus
  that ships no video.
- **`low_serve` — 0 samples with media.** 3,054 exist as 發短球, same corpus, same problem.
- **`flick_serve` — 85, all from BFMD.** Present but the smallest class by a wide margin,
  and additionally gated by `existing_bfmd_flick_serve_policy=REVIEW_REQUIRED`.

The 833 BFMD `serve` events are the natural source for the two missing classes — but the
corpus records *that* a serve happened, not how it was flighted. The subtype is not
recoverable from the annotation and must be decided by a human watching the trajectory.

## 7. Which sources are licence blocked?

- **BFMD — `LICENSE_BLOCKED`, determined 2026-09-23.** Verified verbatim against the live
  dataset page and repository, not inferred: non-commercial academic research only, must not
  be redistributed, video copyright BWF TV's, and **no licence file exists anywhere** — not in
  the package, not on GitHub, which shows no licence label. The annotation layer is therefore
  *unlicensed* rather than permissively licensed. **This is the single most consequential
  finding: BFMD is the only source with usable media, so the entire media-bearing corpus —
  all 16,751 windowed samples — is unusable for production.**
  Two further consequences: the Roboflow workflow in `reports/roboflow_import_plan.md` is
  foreclosed, because uploading BFMD-derived frames to a third-party service is
  redistribution; and `badminton_dataset/extracted/bfmd/` (11,317 frames) inherits the
  restriction in full. The perception layer is **not** affected — `rfdetr_data/` and
  `dataset_clean/` were checked and are Roboflow-derived, not BFMD-derived.
- **S2 Doubles — `LICENSE_UNKNOWN`.** No licence file, no licence statement. Absence of a
  licence is not permission.
- **ShuttleSet22 — `REVIEW_REQUIRED`.** MIT covers the *annotation* layer only (verified,
  Wei-Yao Wang 2022). No rights in the underlying broadcast footage are established, and
  the corpus ships none anyway.
- **Roboflow pose-keypoints — `REVIEW_REQUIRED`.** CC BY 4.0 is the uploader's declaration
  about the export. The export documents no provenance for the underlying frames, so
  rights in the imagery are not established. A platform licence is not a licence to the
  footage.

## 8. Which sources are provenance blocked?

**59,048 rows** are `provenance_status=UNVERIFIED` — every row without both a video SHA256
and a contact frame. That is all of ShuttleSet22, S2 and the Roboflow corpus.

The 16,751 BFMD rows are `VERIFIED`: all 19 videos were hashed
(`data/production/metadata/video_registry.json`), all are 30 fps, 1280×720.

## 9. Which labels require human review?

**39,160 rows** carry a mapping that a human must decide:

- **1,460 `REVIEW_REQUIRED`** — 833 BFMD `serve` + 627 Roboflow `Service`. Undifferentiated
  serves with no recoverable subtype.
- **37,700 `CANDIDATE_ONLY`** — every cross-language gloss (殺球→smash, 發長球→high_serve,
  發短球→low_serve and the rest) plus the Roboflow single-frame stroke labels. These are
  translation readings, not decisions. **None may be auto-converted**, and in particular
  *long serve ≠ high serve* and *short serve ≠ low serve* until a reviewer with badminton
  domain scope says so.

Additionally **4,079 `NOT_IN_TAXONOMY`** rows (`block` 919, `push` 510, `press` 155,
`net_kill` 93, plus Roboflow grips/stances) are excluded from production and **preserved,
not deleted**. They are real classes, not mislabels.

## 10. How many temporal 31-frame samples can be generated?

**16,751**, all from BFMD, all verified against real frame counts:

- 11,301 from 12 singles matches — every one has a labelled stroke type
- 5,450 from 7 doubles matches — contacts are annotated but the timeline carries
  `hit`/`bounce`/`replay` only, **no stroke type at all**

Of the 16,751, **8,791** carry a canonical stroke label today.

Windows cannot be built from the 11,317 already-extracted frames: those were sampled
one-per-contact, not contiguously, so no 31-frame run exists among them. Windows must be
decoded from the source video, which is present.

## 11. How many approved temporal samples exist?

**0.** Every row is `PENDING`. The review queue at
`data/stroke_review/serve_subtypes/` holds 918 serve events, all in `pending/`;
`approved/`, `rejected/` and `uncertain/` are empty.

## 12. Are there duplicate events?

- **Duplicate `sample_id`: 0.**
- **Duplicate fully-determined events: 0** across the 11,301 rows that carry video digest +
  player + contact frame.
- **Source-scoped duplicates: 37 groups, 75 rows**, all in ShuttleSet22. **6 carry
  conflicting labels** — in every one of the six, a real stroke type collides with
  未知球種 ("unknown stroke type") at the same frame, e.g. `推球` vs `未知球種`.
- **Overlapping 31-frame windows for the same player: 6,024.** These are *not* removed. In
  badminton consecutive contacts are genuinely close together, so an overlap is normally
  two real strokes sharing context frames. Match-independent splitting already keeps them
  on the same side of every split boundary.

## 13. Is match-independent splitting possible?

**Yes.** 12 BFMD singles matches split 8 / 2 / 2 → train 5,966, val 1,159, test 1,666.
Video leakage 0, match leakage 0, event leakage 0.

## 14. Is player-independent splitting possible?

**No. `player_independent_split_supported = false`.**

This is measured, not assumed. Treating each match as an edge between its two players, the
9 players of the 12 singles matches form **one single connected component** — Shi Yu Qi
appears in 7 matches, Anders Antonsen in 5. A three-way player-disjoint split needs at
least three components. No such split exists in this footage.

Consequence, stated plainly: **5 players appear on both sides of the split**, so any metric
computed on these splits measures generalisation to new *matches*, not to new *players*.
The split files record this rather than hiding it.

## 15. What exactly must still be annotated?

1. **918 serve events → serve subtype** (833 `serve` + 85 `flick_serve` re-confirmation).
   This is the only path to `high_serve` and `low_serve` from media the project holds.
   Queue is built and staged; 0 of 918 decided.
2. **8,706 non-serve BFMD strokes → confirmation.** They carry DIRECT mappings, but a
   DIRECT mapping is a statement about spelling, not a human decision that the sample is
   correct. `annotation_status` is `PENDING` for all of them.
3. **5,450 doubles contacts → stroke type from scratch.** Media exists, contacts are
   located, no stroke label exists.
4. **37,700 `CANDIDATE_ONLY` glosses → domain decision** — only worth doing if the
   corresponding corpora ever gain media and rights.

**Reviewer capacity is the binding constraint.** One reviewer is registered
(`joneswilliam1011@gmail.com`, ACTIVE) with scope `serve_subtype_annotation` **only**.
Items 2, 3 and 4 have **no** reviewer with the required scope.

## 16. What exactly must still be collected?

**Serves, and — pending two cheap decisions — possibly nothing else.** Now answered against
the replacement analysis rather than left conditional.

BFMD is blocked, so the question becomes what the *other* sources can supply. Measured
answer (`reports/bfmd_replacement_analysis.md`):

- **Six classes have a candidate, but it is far smaller than it first looked.** The drill
  corpus is now traced: Mendeley Data DOI **`10.17632/3sp4xntp34.1`**, "A Video-Based
  Frame-Level Dataset of Badminton Player Movements for Motion Analysis" (Khandakar, Jisan,
  Rahman, Anis — Daffodil International University, Dhaka), **CC BY 4.0**, 884 declared
  recordings / 872 held.
  It is **not** free of the YouTube problem after all. The depositors state part of the
  footage was *"identified on YouTube"*, and container metadata puts that part at **763 of
  872 clips (87.4%)** — 529 screen-captured with EVCapture at 1080p/~22 fps, 233 re-encoded
  through Adobe tools at broadcast frame rates across 233 distinct source documents. A
  depositor's CC BY 4.0 **cannot convey rights in third-party footage they do not own**, so
  those 763 are `LICENSE_BLOCKED`.
  **109 clips (103 production-mappable)** show first-party capture — iPhone 13 Pro Max, GPS in
  Dhaka matching the authors' institution, one evening in three sessions. Status
  **`NEEDS_HUMAN_RIGHTS_REVIEW`**, **not** in the production pool: group membership is
  inferred from metadata rather than stated by the depositors, and CC BY conveys no likeness
  rights for the identifiable players filmed.
  Per-class first-party counts: smash **16/16**, drop **10/10**, clear 18/118, lift 27/201,
  net_shot 17/261, drive 15/260. Every smash and drop is first-party — the rights problem
  removes most of the volume but none of the coverage of the two scarcest classes. Evidence:
  `reports/drill_corpus_provenance_assessment.md` / `.json`.
- **Three classes have no source at all.** `high_serve`, `flick_serve` and `low_serve` have
  **zero** rights-viable samples. The only serve labels held anywhere are BFMD's (blocked)
  and ShuttleSet22's 發長球/發短球 (no media, unapproved glosses). **This is the one genuine
  collection gap, and no licence outcome closes it.**
- **ShuttleSet22's MIT licence does not help.** It is the only commercially usable licence in
  the project, and it covers annotations describing BWF broadcast matches the project cannot
  lawfully obtain. An MIT licence on annotations creates no rights in the footage they
  describe.

So collection is required for **serves only** — and that requirement is now firm, because the
drill corpus's licence question has been answered and did not produce a serve. Collection
should still wait on the BFMD human rights review and on one question to the drill corpus
depositors (*which of the 884 recordings are your own footage?*), since both change how much
non-serve filming is needed. Neither can remove the serve requirement.

No new-sample count is proposed. The project has never set a per-class target, so any figure
would be invented. Target: **`PROJECT_POLICY_REQUIRED`**.

## 17. Is the dataset ready for training?

**No — `DATA_BLOCKED`.** Four mandatory gates are unresolved, and they are independent:

| gate | state | blocking |
|---|---|---|
| Licence — BFMD | **`LICENSE_BLOCKED` (determined)** | non-commercial research only; the only media-bearing source |
| Licence — drill corpus (763 clips) | **`LICENSE_BLOCKED`** | YouTube-derived; the depositors' CC BY 4.0 cannot cover third-party footage |
| Licence — drill corpus (103 clips) | **`NEEDS_HUMAN_RIGHTS_REVIEW`** | first-party by metadata inference; CC BY conveys no likeness rights |
| Locally held BWF video | **`NEEDS_HUMAN_RIGHTS_REVIEW`** | 14.94 GB downloaded from YouTube; BFMD is not a party to it |
| Human annotation | 0 of 75,799 approved | nothing has been reviewed |
| Class coverage | 3 of 9 classes have no rights-viable source | `high_serve`, `flick_serve`, `low_serve` |
| Reviewer scope | 1 reviewer, serve subtypes only | 6 classes have no qualified reviewer |

Clearing the licence alone would not make this trainable; clearing annotation alone would
not either. Serve classes would still be empty.

**Training must not start.** Both rights questions are now answered, and both answers are
negative:

- **BFMD** — `LICENSE_BLOCKED`, non-commercial research only.
- **Drill corpus** — traced to Mendeley DOI `10.17632/3sp4xntp34.1`; 87.4% YouTube-derived and
  blocked, 103 clips under review.

Remaining actions, in order: (1) ask the drill corpus depositors which of the 884 recordings
are their own footage — one email, converts 103 clips from under-review to usable and retires
763 definitively; (2) qualified human rights review of BFMD and of the locally held BWF
footage; (3) resolve likeness/consent for the 103; (4) only then collect serve footage.

**The serve gap survives every one of these.** No rights-viable corpus the project holds
contains a serve of any kind, so `high_serve`, `flick_serve` and `low_serve` require new
footage regardless of how items 1–3 resolve. That is the one collection requirement that is
now certain rather than contingent.
