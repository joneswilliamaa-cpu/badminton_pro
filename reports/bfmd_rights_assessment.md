# BFMD rights assessment

**Final status for our intended use: `LICENSE_BLOCKED`**
**The dataset's own terms: `RESTRICTED_TO_RESEARCH`**
**Separate open question: `NEEDS_HUMAN_RIGHTS_REVIEW`** — the 14.9 GB of BWF broadcast video
held locally.

> This is a documentation exercise recording what the available evidence says. It is not a
> legal opinion. The final go/no-go on any copyright question belongs to a qualified human
> reviewer.

**This assessment does not lift the `DATA_BLOCKED` state — it determines it.** The state was
"unknown"; it is now "determined and negative". Only a rights grant from the copyright
holders could lift it, and no such grant exists in this repository.

---

## Evidence base

Every conclusion below cites one of these. Nothing is carried over from an earlier internal
summary without re-verification.

| id | what | where | verification |
|---|---|---|---|
| **E1** | BFMD package README | `dataset/BFMD_data/README.md` | read from disk; sha256 `fa7b351e…` matches the package download record |
| **E2** | Official dataset page | `https://ning-d.github.io/BFMD-Dataset/` | **fetched live 2026-09-23** |
| **E3** | BFMD GitHub repository | `https://github.com/Ning-D/BFMD` | **fetched live 2026-09-23** |
| **E4** | Absence of licence text | `dataset/BFMD_data/**` | filesystem search for `*licen*`, `*copyright*`, `*terms*` → **zero matches** |
| **E5** | Video acquisition mechanism | `download_youtube.py`, `Badminton_video_list.csv` | 19/19 rows carry a `youtube.com` URL; `channel` = `BWF TV` on all 19 |
| **E6** | Local video holdings | `videos/`, `videos_doubles/` | 19 real files, `islink()` false on all, 14.94 GB, 30 fps 1280×720; `yt-dlp.exe` present in `.venv313/Scripts/` |
| **E7** | Stale provenance record | `BFMD_DATASET_MANIFEST.json` | manifest written 12:58 UTC says `videos_acquired: false`; video mtimes are 20:26, ~7.5 h later |
| **E8** | Citation request | `dataset/BFMD_data/README.md` | Ding, Fujii & Tamaki, CVPR 2026 Workshops, pp. 9909–9918 |

### The three sentences that decide this

From **E2**, the official dataset page, verbatim:

> "The dataset is provided solely for non-commercial academic research and must not be
> redistributed."

> "The authors do not own the rights to the videos used in this dataset. All video content
> belongs to BWF TV."

> "This dataset is intended for academic research purposes only."

From **E1**, the package README, verbatim:

> "Video copyright belongs to [BWF TV](https://www.youtube.com/c/bwftv); do not redistribute."

An earlier internal record (`BFMD_DATASET_MANIFEST.json`) asserted the non-commercial term
and attributed it to the dataset page. That attribution is now **confirmed against the live
page** rather than trusted.

---

## The ten questions

### 1. BFMD's authoritative licence terms — `ESTABLISHED`

Non-commercial academic research only; redistribution prohibited (**E2**).

The authoritative terms live on the dataset page, **not** in the repository. The phrase
"provided **solely** for non-commercial academic research" is an active exclusion of
commercial use, not silence about it.

### 2. README and licence files — `ESTABLISHED`

**No licence file exists anywhere** — not in the package (**E4**), not in the repository
(**E3**, which also shows no GitHub licence label). The package README's only rights
statement concerns the video (**E1**).

The annotation layer is therefore **unlicensed**. Absence of a licence is not a permissive
default: with no grant, the default position under copyright is that no rights are granted.

### 3. Rights status of the underlying BWF TV video — `ESTABLISHED`

Owned by BWF TV. Neither BFMD nor this project holds any grant.

The BFMD authors **explicitly disclaim ownership** (**E2**): "The authors do not own the
rights to the videos used in this dataset." They therefore cannot grant video rights
downstream, whatever their own terms permit.

### 4. Do the annotation layer and the video have separate rights? — `ESTABLISHED`

Yes — two layers, different holders, and **both** block production use:

| layer | holder | licence | effect |
|---|---|---|---|
| annotations | Ding, Fujii & Tamaki / institutions | **none declared** | use is unlicensed, not permitted |
| video | **BWF TV** | **none to us** | third-party copyright; redistribution expressly forbidden |

A dataset is usable only where *every* layer permits. Here neither does, so the layers do
not offset one another.

### 5. Is commercial AI/ML training permitted? — `ESTABLISHED`

**No.** "solely for non-commercial academic research" (**E2**) excludes it by its own words.
This is a clear prohibition, not an ambiguity — which is why it is reported as blocked
rather than escalated as unclear.

### 6. Are derived 31-frame clips permitted? — `ESTABLISHED`

**No** for production. A 31-frame window cut from the broadcast is a reproduction of BWF
content. The right to make one does not follow from holding the annotations, because the
annotation authors hold no video rights to pass on (finding 3).

### 7. Are model training and deployment permitted? — `ESTABLISHED` (commercial) / `NEEDS_HUMAN_RIGHTS_REVIEW` (research)

Production deployment is commercial use and is excluded (**E2**).

Whether even *non-commercial research* training is permitted is a **separate open question**:
the dataset page grants research use, but the package it points to contains no licence
instrument at all (**E3**, **E4**). A permission stated on a project webpage and a licence
attached to the artefact are not the same thing. That gap is for a human reviewer.

### 8. Is redistribution of derived samples permitted? — `ESTABLISHED`

**No. Expressly prohibited** — "must not be redistributed" (**E2**), "do not redistribute"
(**E1**).

**This forecloses the Roboflow workflow** in `reports/roboflow_import_plan.md`. Uploading
BFMD-derived frames to a third-party annotation service is redistribution. That plan's §9
already listed this as a precondition; it is now a determination.

### 9. Attribution requirements — `ESTABLISHED`

Citation of the CVPR 2026 Workshop paper is **requested** (**E8**); BWF TV must be named as
video copyright holder (**E1**, **E2**).

The citation is a request, not a licence condition — there is no licence to impose
conditions. **Attribution does not cure the absence of a grant.**

### 10. Restrictions specifically preventing production/commercial use — `ESTABLISHED`

Four, each independently sufficient:

1. **"non-commercial"** — excludes commercial training and deployment (**E2**)
2. **"academic research"** — scopes permitted use away from production (**E2**)
3. **"must not be redistributed"** — blocks derived-sample sharing and third-party
   annotation upload (**E1**, **E2**)
4. **third-party BWF copyright with no grant** — unaffected by anything BFMD does or says
   (**E1**, **E2**)

---

## A separate and larger exposure: the video we hold locally

**Status: `NEEDS_HUMAN_RIGHTS_REVIEW`**

BFMD **never distributed any video**. It distributes ~1.8 GB of annotation JSON, a YouTube
URL list, and a yt-dlp downloader script (**E5**); the README describes the package's video
entries as symlinks.

The 19 files in this repository are **real local copies totalling 14.94 GB** (**E6**), not
symlinks, and `yt-dlp` is installed in the project venv. All 19 source URLs point to the
**BWF TV** YouTube channel (**E5**).

So the governing terms for the footage on this disk are **not primarily BFMD's**. They are
BWF's copyright in the broadcast and **YouTube's Terms of Service**, which restrict
downloading. BFMD's research permission cannot authorise that download, because BFMD is not
a party to it.

This exposure exists **independently of whether the project ever trains a model**, and a
human reviewer should assess it on its own terms.

**What is deliberately not concluded here:** whether any exception, fair-dealing/fair-use
provision, or text-and-data-mining carve-out applies in any jurisdiction. That is exactly
what requires qualified review, and guessing it either way would be the wrong output from
this assessment.

### A provenance record that must no longer be relied on

`BFMD_DATASET_MANIFEST.json` states `videos_acquired: false` with the note "No video was
downloaded." The manifest was written at 12:58 UTC on 2026-09-11; the video files carry
mtimes of 20:26 the same day (**E7**).

The record was **accurate when written and is now stale** — it is not a false claim. But any
audit reading it today would conclude no video is held, and 14.9 GB is held. The file was
not edited as part of this assessment; this note is the correction.

---

## Inferences deliberately avoided

The brief prohibited five shortcuts. Each was avoided, and none was load-bearing anyway:

| prohibited inference | how it was avoided |
|---|---|
| GitHub repository licensing alone | Not relied on — the repository has **no** licence (**E3**). Even a permissive one would not reach the video. |
| Annotation licensing alone | Not relied on — the annotation layer is **unlicensed** (**E3**, **E4**). |
| Dataset availability | A working Google Drive link and a functioning downloader are **not a grant** (**E5**). |
| Roboflow licensing | Not relied on — no BFMD content derives from Roboflow. |
| A paper saying the dataset is public | The CVPR paper is treated as a **citation target only** (**E8**), never as permission. |

---

## What would change this determination

Both of the following are required. **Either alone is insufficient**, because the two layers
have different rights holders:

1. A written licence or permission from **BWF** (or its rights agent) covering commercial ML
   training on the broadcast footage.
2. A written licence from the **BFMD authors** covering the annotation layer for commercial
   use.

## What this assessment changed

Nothing in the data. Source video, annotations, the checkpoint, the 9-class taxonomy and the
reviewer registry are all untouched. No video was deleted — deleting the evidence of an open
rights question is not this assessment's call, and the files are referenced by 16,751
manifest rows.

## Scope note: the perception layer is *not* affected

The detection and pose corpora were checked for BFMD derivation. `rfdetr_data/` (98,788
images) and `dataset_clean/` (14,751) carry Roboflow `.rf.<hash>` export signatures from
numbered source videos, **not** BFMD match names — they are not BFMD derivatives, so the
person/racket/shuttle detectors are not affected by this determination.

The one BFMD derivative in the repository is `badminton_dataset/extracted/bfmd/` — 11,317
frames across 19 match directories — which **inherits the restriction in full**.
