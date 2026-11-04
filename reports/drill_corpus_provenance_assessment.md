# Drill corpus provenance assessment

**Provenance: `VERIFIED`** — the source was found, and then corroborated by physical evidence
extracted from the files before the publication was located.

**Corpus status: `LICENSE_BLOCKED`** for production.
**A 103-clip subset: `NEEDS_HUMAN_RIGHTS_REVIEW`.**
**Production eligible: no. Not added to the production pool.**

> This records what the evidence says. It is not a legal opinion. The final call on any
> copyright or likeness question belongs to a qualified human reviewer.

---

## A. Dataset identity

| field | value |
|---|---|
| title | **A Video-Based Frame-Level Dataset of Badminton Player Movements for Motion Analysis** |
| authors | Suraiya Khandakar, Nashid Nawaz Jisan, Md. Kazi Musfiqur Rahman, Sadaf M Anis |
| institution | **Daffodil International University**, Dhaka, Bangladesh |
| publisher | Mendeley Data (Elsevier) |
| published | **2026-06-22**, version 1 (only version) |
| **DOI** | **`10.17632/3sp4xntp34.1`** |
| official URL | https://data.mendeley.com/datasets/3sp4xntp34/1 |
| declared licence | **CC BY 4.0** |
| declared count | **884** recordings |
| local count | **872** — a 12-file discrepancy, **`UNRESOLVED`** |
| related paper | **none cited** — a standalone deposit, not a paper's supplementary material |

The 12-file gap is not explained by anything in the local copy: 872 on disk and 872 inside
the shipped `Dataset.zip`. It may be non-video files counted in the published total, or an
incomplete download. It is reported, not reconciled by assumption.

## How identity was established — not from the title

The directory name is truncated (`…Dataset of Badminton Pla`), which gave a candidate. The
title alone was **not** treated as proof. Four independent correspondences confirm it:

| local evidence, extracted first | external record |
|---|---|
| GPS `+23.7259+090.4145` embedded in 109 files → **Dhaka, Bangladesh** | authors at **Daffodil International University, Dhaka** |
| `Dataset.zip` entries timestamped **2026-06-19 → 06-20** | **published 2026-06-22** |
| three container-metadata groups: screen-capture, Adobe re-encode, iPhone original | record describes **two** routes: own smartphone/camera recordings **plus YouTube downloads** |
| iPhone clips dated **2026-05-18**, one evening, 3 sessions | published a month later |

The GPS match is the strongest link: it was read out of the MP4 containers **before** the
Mendeley record was found, so it is not circular.

## B. What the delivered package contains — nothing

A recursive walk plus a full listing of `Dataset.zip`:

- **872 `.mp4` files and one `Dataset.zip`.** The zip holds 872 entries, of which **zero are
  non-video**. Empty archive comment.
- **No** README, LICENSE, CSV, JSON, HTML, notebook, citation file or metadata of any kind.

So no licence, URL, DOI or author was obtainable from the package as delivered. Everything
above came from container metadata or the external record.

The repository side was no better: `ATTRIBUTION_FOOTAGE_REGISTRY.json` holds 848 entries
labelled `source_type: PUBLISHED_RESEARCH_DATASET` with **no licence field, no URL and no
DOI**, and `badminton_content_status: DECLARED_UNVERIFIED`. That label was an unverified
declaration made inside this project — it is true, but it was not evidence when written.

## C. Three provenance groups, from container metadata

| group | files | share | resolution | fps | identifying metadata |
|---|---|---|---|---|---|
| **A** screen capture | **529** | 60.7% | **all** 1920×1080 | 21.8–22.6, variable | `nam=EVCapture4.2.2`, `too=Lavf57.25.100`, `cmt=EV www.ieway.cn` |
| **B** Adobe re-encode | **233** | 26.7% | 1080p ×188, 480p ×28, 720p ×17 | 24, 25, 29.97, 30, 50, 60 | Media Encoder 2023.0 ×157, Photoshop 23.2 ×67, Premiere Pro ×9; **233 distinct `OriginalDocumentID`s**; `+08:00` |
| **C** iPhone original | **109** | 12.5% | 2160×3840, 1080×1920 | 23.8–28 | **iPhone 13 Pro Max** back camera 5.7mm f/1.5, iOS 26.4.2, **GPS Dhaka**, 2026-05-18 |
| D unattributed | 1 | 0.1% | 1920×1080 | 22.5 | none |

**Group A** — EVCapture is a video/screen capture product (`www.ieway.cn`). Uniform 1080p
output at a sub-standard, variable ~22 fps is the signature of recording video played back on
a screen, not of a camera.

**Group B** — broadcast frame rates (25, 29.97, 50, 60) and downloaded-video renditions (480p,
720p) across **233 distinct source documents** indicate material aggregated from many
different pre-existing videos and re-encoded, not filmed in a session.

**Group C** — intact Apple maker-note, intact GPS at two points ~20 m apart (one venue), three
coherent sessions on one evening, portrait phone framing. This is what an original recording
looks like and what a re-encode or screen capture does not.

### Two needles investigated and discarded

- **`BWF` matched 25 files.** Every context is binary noise inside compressed H.264. About
  436 MB was scanned, so the expected chance count for any 3 specific bytes is ~26; 25 were
  observed. **Not evidence of broadcast footage.**
- **`Pixel` matched 233 files.** It matches the XMP key `videoPixelAspectRatio`, not a Google
  Pixel device — the identical count to `Adobe` (233) gives it away.

Both are recorded here so they are not rediscovered later and mistaken for findings.

## D. Licence evidence

**CC BY 4.0**, declared by the depositors on the Mendeley record (fetched 2026-09-24).

CC BY 4.0 is genuinely permissive: it allows commercial use, ML training, adaptations and
redistribution, requiring only attribution. It imposes no field-of-use restriction — so for
this corpus the constraint is **not the licence**. It is ownership.

## E. Underlying video rights — the decisive finding

The depositors' own description states the videos came from two routes, the second verbatim:

> "Publicly available badminton match and training videos were identified on YouTube"

The container metadata shows that route is the **large majority**: **763 of 872 clips (87.4%)**
are screen-captured, re-encoded at broadcast frame rates, or unattributed.

**A CC BY 4.0 licence applied by a depositor cannot convey rights in third-party copyrighted
footage the depositor does not own.**

This is the same structural defect as BFMD, with one difference that makes it *more*
hazardous, not less: BFMD states plainly that it does not own the video. This record attaches
a permissive licence and **never identifies any of the material as third-party**. A
downstream user reading only "CC BY 4.0" would conclude commercial use is permitted.

The Mendeley record contains **no** statement of copyright ownership of the source videos,
**no** consent from the YouTube creators, **no** ethics approval, and **no** clarification of
how CC BY 4.0 applies to the YouTube-sourced material.

### Rights by layer

| layer | holder | licence | status |
|---|---|---|---|
| dataset compilation | the four depositors | CC BY 4.0 | `ESTABLISHED` |
| "annotation" layer | the four depositors | CC BY 4.0 — the label *is* the directory name | `ESTABLISHED` |
| video, groups A+B+D (763) | unknown third-party YouTube uploaders / broadcasters | **none to us** | **`LICENSE_BLOCKED`** |
| video, group C (109) | plausibly the depositors | CC BY 4.0, if theirs | **`NEEDS_HUMAN_RIGHTS_REVIEW`** |

Group C is not marked approved, for two reasons that have nothing to do with CC BY:

1. **Group membership is my inference** from container metadata, not a statement by the
   depositors. The inference is strong; it is still an inference.
2. **CC BY 4.0 does not convey personality or likeness rights.** The clips show identifiable
   players and the record carries no consent or ethics statement.

## F. Commercial ML training status

| permission | group C (103 clips) | groups A+B+D (763 clips) |
|---|---|---|
| academic research | permitted | **not established** |
| commercial research | permitted | **not permitted** |
| **commercial ML training** | **permitted**¹ | **not permitted** |
| model deployment | permitted¹ | **not permitted** |
| derived clips | permitted¹ | **not permitted** |
| redistribution of derived clips | permitted with attribution¹ | **not permitted** |
| upload to a third-party annotation service | permitted with attribution¹ | **not permitted** |
| use in a commercial AI product | permitted by CC BY¹, subject to likeness rights | **not permitted** |

¹ every entry conditional on confirming first-party status **and** resolving likeness rights.

## G. Roboflow suitability

**No, for the corpus.** Uploading the 763 YouTube-derived clips to a third-party service is
redistribution of third-party footage.

**Yes in principle for the 103 first-party clips** — CC BY 4.0 permits it with attribution —
once their status is confirmed. Note the contrast with BFMD, which forbids redistribution
outright: here the obstacle is ownership of a subset, not a blanket prohibition.

## H. Production eligibility

**Not eligible. Not added to the production pool.**

No sample was marked `TRAINING_ELIGIBLE`. Even if rights cleared tomorrow, the corpus still
fails production gates that have nothing to do with licensing:

- **no annotated contact frame** — a contact-centred 31-frame window cannot be cut from the
  label alone
- **frame rate varies 21.8 → 60 fps**, so "31 frames" is not a constant duration
- **34 clips are shorter than 31 frames**
- **grip × stroke granularity** — the Forehand/Backhand collapse is recorded `NOT_APPROVED`
- **no label definitions supplied**
- **24 of 872 clips unregistered** owing to a filename defect (space before the extension)

## I. What the replacement value actually is now

| | before this assessment | after |
|---|---|---|
| candidate clips | 866 | **103** |
| classes covered | 6 | 6 |
| rights | `UNKNOWN` | 103 under review, **763 blocked** |

| class | total | first-party | first-party share |
|---|---|---|---|
| **smash** | 16 | **16** | **100.0%** |
| **drop** | 10 | **10** | **100.0%** |
| clear | 118 | 18 | 15.3% |
| lift | 201 | 27 | 13.4% |
| net_shot | 261 | 17 | 6.5% |
| drive | 260 | 15 | 5.8% |
| high_serve | 0 | 0 | — |
| flick_serve | 0 | 0 | — |
| low_serve | 0 | 0 | — |

The one piece of good news in this report: **every smash and every drop comes from the
first-party group.** The two scarcest production classes sit entirely in the cleanest
material, while the bulk classes are 85–94% YouTube-derived. So the rights problem destroys
most of the *volume* but none of the *coverage* of the two rarest classes.

## J. Remaining 9-class gaps

Unchanged, and now firmly established: **the three serve classes have no source in this
corpus at all.** `high_serve`, `flick_serve` and `low_serve` remain at zero across every
rights-viable corpus the project holds. Filming serves is still the one genuine collection
requirement.

## What this assessment changed

Nothing in any dataset. No clip was relabelled, deleted, renamed or registered. The taxonomy,
reviewer registry, BFMD policy and checkpoints are untouched, the drill corpus was not added
to production, and no training was started. The corpus was read, never written.

## Recommended next step

One question to the depositors settles the whole thing: **which of the 884 recordings are your
own footage, and which came from YouTube?** They know; the metadata only lets us infer it. A
reply naming the first-party subset would convert 103 clips from "under review" to usable
(likeness rights aside) and retire the other 763 definitively.

Their contact route is the Mendeley record for DOI `10.17632/3sp4xntp34.1`.
