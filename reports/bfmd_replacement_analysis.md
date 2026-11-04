# Can any existing source replace BFMD?

**Answer: no. Not one, and not all of them together.**

The best candidate covers **6 of 9 classes** and carries **no annotated contact frame**. Three
classes — every serve class — have **no source at all** in any rights-viable corpus held by
this project.

This analysis was run before recommending any new collection, as required.

> **Update 2026-09-24 — the best candidate's provenance is now traced, and it shrank.**
> The drill corpus is Mendeley DOI `10.17632/3sp4xntp34.1` (CC BY 4.0), but its depositors
> sourced part of it from YouTube, and container metadata puts that part at **763 of 872
> clips (87.4%)**. Its usable candidate pool therefore falls from **866 clips to 103**, which
> are `NEEDS_HUMAN_RIGHTS_REVIEW` and **not** in the production pool.
> Every `smash` (16/16) and every `drop` (10/10) is in that first-party 103 — the rights
> problem removes most of the volume but none of the coverage of the two scarcest classes.
> See `reports/drill_corpus_provenance_assessment.md`.

---

## The four bars

A replacement for BFMD must clear all four. They are independent; failing any one is
disqualifying.

1. **Media** — video present locally, or lawfully obtainable
2. **Labels** — the 9 production stroke classes
3. **Window** — a contact-centred 31-frame window can actually be cut
4. **Rights** — commercial ML training *and* deployment permitted

## Every candidate, scored

| source | media | 9-class labels | 31-frame window | rights | verdict |
|---|---|---|---|---|---|
| Frame-level drill corpus (872 clips) | **yes** | partial — 6/9 | **no** | **unknown** | best candidate, still blocked |
| ShuttleSet22 (52,356 strokes) | **no** | yes — 8/9 readings | no | **MIT, commercial OK** | cannot replace |
| S2 Doubles (1,907 strokes) | no | partial | no | none declared | no |
| Roboflow pose-keypoints (4,785) | single frames | partial — 3/9 | **no** | CC BY 4.0 (export only) | no |
| Roboflow detection ×3 | frames | **none** | no | CC BY 4.0 | not stroke data |
| `rfdetr_data/` (98,788 img) | frames | **none** | no | Roboflow-derived | not stroke data |
| `dataset_clean/` (14,751 img) | frames | **none** | no | Roboflow-derived | not stroke data |
| `badminton_dataset/extracted/bfmd/` | 11,317 frames | inherits BFMD | no — non-contiguous | **inherits BFMD block** | no |

Note the shape of the failure: the only source with a **commercially usable licence**
(ShuttleSet22, MIT) has **no media**, and the only sources with **media** have rights that
are blocked or unknown. No pairing of them fixes the other's defect, because annotations
from one corpus do not describe footage from another.

---

## 1. Frame-level drill corpus — the best candidate, and why it still fails

"A Video-Based Frame-Level Dataset of Badminton Players", `PUBLISHED_RESEARCH_DATASET`,
held at `C:\Users\Welcome\Downloads\A Video-Based Frame-Level Dataset of Badminton Pla\…`.
**872 clips on disk**, 848 registered in `ATTRIBUTION_FOOTAGE_REGISTRY.json`.

This is drill footage, not broadcast — so it is **free of the BWF/YouTube problem entirely**.
That alone makes it the only serious candidate.

### Coverage against the frozen taxonomy

| class | clips | from |
|---|---|---|
| net_shot | 261 | `Forehand_net_shot` 97 + `Backhand_net_shot` 164 |
| drive | 260 | `Forehand_drive` 148 + `Backhand_drive` 112 |
| lift | 201 | `Forehand_lift` 184 + `Backhand_lift` 17 |
| clear | 118 | `Forehand_clear` 113 + `Backhand_clear` 5 |
| smash | 16 | `Forehand_Smash` 16 |
| drop | 10 | `Forehand_drop` 9 + `Backhand_drop` 1 |
| **high_serve** | **0** | — |
| **flick_serve** | **0** | — |
| **low_serve** | **0** | — |

866 clips over 6 classes. A 13th folder, `Defence` (6 clips), is **not** one of the nine and
is not folded into a neighbour.

### Six blockers

1. **Rights — `LICENSE_BLOCKED` for the corpus, resolved 2026-09-24.** ~~No licence file on
   disk, no source URL, no DOI.~~ **Superseded: the provenance was traced.** The corpus is
   Mendeley Data DOI **`10.17632/3sp4xntp34.1`**, "A Video-Based Frame-Level Dataset of
   Badminton Player Movements for Motion Analysis", Khandakar / Jisan / Rahman / Anis,
   Daffodil International University, Dhaka, licensed **CC BY 4.0**.
   That licence is permissive — and it does not help for most of the corpus, because the
   depositors state part of the footage was **"identified on YouTube"**, and container
   metadata shows that part is **763 of 872 clips (87.4%)**: 529 screen-captured with
   EVCapture at 1080p/~22 fps, 233 re-encoded through Adobe tools at broadcast frame rates
   across 233 distinct source documents, 1 unattributed. **A depositor's CC BY 4.0 cannot
   convey rights in third-party footage they do not own.**
   Only **109 clips (103 production-mappable)** show first-party capture — iPhone 13 Pro Max,
   GPS in Dhaka matching the authors' university, one evening in three sessions. Those are
   **`NEEDS_HUMAN_RIGHTS_REVIEW`**, not approved: group membership is inferred from metadata
   rather than stated by the depositors, and CC BY conveys no likeness rights for the
   identifiable players filmed. Full evidence:
   `reports/drill_corpus_provenance_assessment.md` / `.json`.
2. **No contact frame.** Clips are whole-stroke segments with no annotated contact. A
   contact-centred window cannot be cut from the label alone — the contact must be detected
   by the (unvalidated) contact layer, or assumed to be the clip centre. **An assumed
   contact is not ground truth.**
3. **Inconsistent frame rate.** fps ranges across 21.8, 21.9, 22.0, 22.1, 22.2, 22.3, 22.4,
   25.0, 30.0 and 50.0. "31 frames" is therefore **not a constant duration** — 1.03 s at
   30 fps, 1.41 s at 22 fps, 0.62 s at 50 fps. BFMD's window convention assumes 30 fps
   throughout. Mixing them silently changes what the model sees.
4. **34 clips are shorter than 31 frames** and cannot form a window at any offset —
   including 18 of 148 `Forehand_drive` and 10 of 184 `Forehand_lift`.
5. **Grip × stroke granularity.** Labels are `Forehand_*` / `Backhand_*`. Collapsing them to
   the production class is an aggregation the source authority did not make, and it is
   already recorded as `approval_status: NOT_APPROVED` in `SHOT_DATASET_AUDIT.md`. The
   proposal is recorded in `data/production/metadata/replacement_candidate_scan.json`;
   **it is not applied.**
6. **Severe session concentration.** `SHOT_DATASET_AUDIT.md` resolves the 848 registered
   clips to **50 sessions** by background hashing, with no supplied label definitions. The
   relevant split unit is the session, not the clip, so the effective sample size for
   generalisation is far below 866.

### A corpus defect worth carrying forward

24 of the 872 clips carry filenames with a space before the extension —
`"forehand_drop (1). mp4"`. A naive `endswith(".mp4")` drops them, which is why the registry
holds 848 rather than 872, and why **15 of the 16 `Forehand_Smash` clips are unregistered**.
Read through the registry alone, smash looks almost absent from this corpus.

This was already documented in `SHOT_DATASET_AUDIT.md`; this analysis reproduced it
independently, and the scan in `scripts`-adjacent tooling now normalises the extension test.
No file was renamed and no clip was registered.

---

## 2. ShuttleSet22 — the right licence, no media

The **only** source in this project with a licence that permits commercial use: MIT,
Copyright (c) 2022 Wei-Yao Wang, verified at the repository root (HTTP 200), recorded in
`reports/dataset_audit/shuttleset22_license_review.md`. Commercial use, redistribution and
local model development are all permitted.

It cannot replace BFMD for one reason and one reason only: **it ships no video**, and
`frame_num` without footage cannot produce a 31-frame window.

And the footage it would need is the same footage that blocks BFMD. Its `match.csv` lists
BWF tournament broadcasts — "YONEX THAILAND OPEN 2021", "HSBC BWF WORLD TOUR FINALS 2020"
and 56 more. Sourcing video for ShuttleSet22 means acquiring BWF broadcast material, which
lands in exactly the position described in `reports/bfmd_rights_assessment.md`.

**An MIT licence on annotations does not create rights in the footage those annotations
describe.** This is the single most important thing to understand about ShuttleSet22: its
permissive licence is real and it does not help.

## 3. S2 Doubles

1,907 strokes, 3 matches, no video, **no licence declared at all**, doubles only. Fails
media, rights and — being doubles — the singles framing of the current production pipeline.

## 4. Roboflow corpora

The pose-keypoints export carries stroke-adjacent labels (`Smash`, `Lift`, `NetShot`,
`Service`) across 4,785 annotations, and declares CC BY 4.0. It fails on structure rather
than rights: **single frames**, no contact frame, no temporal extent, so no 31-frame window
exists in principle. The three detection exports carry no stroke labels.

`rfdetr_data/` and `dataset_clean/` are Roboflow-derived detection/keypoint data —
useful to the perception layer, not stroke data. Verified as **not** BFMD-derived
(filenames carry `.rf.<hash>` export signatures from numbered source videos, not BFMD match
names), so the existing person/racket/shuttle detectors are unaffected by the BFMD
determination.

## 5. BFMD derivatives

`badminton_dataset/extracted/bfmd/` — 11,317 frames across 19 match directories — **inherits
the BFMD restriction in full**. It also could not produce windows regardless: the frames were
sampled one-per-contact, not contiguously.

---

## The gap that no licence outcome closes

| class | best rights-viable source | clips |
|---|---|---|
| net_shot, drive, lift, clear | drill corpus (rights unknown) | 261, 260, 201, 118 |
| smash, drop | drill corpus (rights unknown) | 16, 10 |
| **high_serve** | **none** | **0** |
| **flick_serve** | **none** | **0** |
| **low_serve** | **none** | **0** |

**No rights-viable corpus in this project contains a single serve of any kind.** The only
serve labels held anywhere are:

- BFMD `serve` (833, undifferentiated) and `flick_serve` (85) — **rights blocked**
- ShuttleSet22 發長球 (1,029) / 發短球 (3,054) — **no media**, and unapproved glosses

So even a favourable BFMD licence outcome would leave the serve *subtypes* to human
annotation, and an unfavourable one leaves serves with **no source at all**.

## Conclusions

1. **No existing source can replace BFMD.** The best candidate reaches 6 of 9 classes, and
   after provenance tracing its rights-viable pool is **103 clips, not 866** — still with no
   contact annotation, and still `NEEDS_HUMAN_RIGHTS_REVIEW` rather than approved.
2. **The binding constraint is not quantity.** Six classes have workable volumes. Rights,
   contact annotation and frame-rate consistency are what fail.
3. **Serve classes cannot be recovered from existing data under any licence outcome.** This
   is the one genuine collection gap, and it is now established rather than assumed.
4. **Do not begin collection yet.** Two decisions come first, and both are cheap relative to
   filming: (a) supply the drill corpus's source/licence so its rights status can be
   determined, and (b) obtain a rights determination on BFMD from a qualified reviewer. Item
   (a) alone could convert 866 clips from unknown to usable.

## Recommended order of operations

| # | action | cost | unblocks | state |
|---|---|---|---|---|
| ~~1~~ | ~~Supply the drill corpus's download URL / DOI~~ | — | — | **DONE 2026-09-24** — DOI `10.17632/3sp4xntp34.1`, CC BY 4.0, 763 of 872 clips YouTube-derived |
| 1′ | Ask the depositors which of the 884 recordings are their own footage | one email | converts 103 clips from under-review to usable; retires 763 definitively | open |
| 2 | Human rights review of BFMD + the locally held BWF video | external | 16,751 windowed samples, or confirms their loss | open |
| 3 | Resolve likeness/consent for the 103 first-party drill clips | reviewer | CC BY conveys no personality rights | open |
| 4 | Decide the grip-collapse question (`Forehand_*` + `Backhand_*` → one class) | one reviewer decision | makes the drill corpus's labels usable | open |
| 5 | Resolve contact frames for the drill corpus (detector vs. human) | engineering | the 31-frame window | open |
| 6 | **Only then**: collect rights-cleared serve footage | filming | `high_serve`, `low_serve`, `flick_serve` | open |

Step 1 is now answered, and it reduced the candidate pool rather than expanding it. Nothing in
step 6 should start before 1′ and 2 report — but note that **serve collection is the one item
no answer can remove**, since no rights-viable corpus here contains a serve of any kind.
