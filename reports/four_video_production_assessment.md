# Four-video production assessment

**Final status: `DATA_BLOCKED`**
**Videos production-eligible: 0 of 4. Samples added to production: 0.**

Nothing was integrated. The manifest, splits, taxonomy, reviewer registry, BFMD policy,
checkpoints and every source file are untouched. No Roboflow preparation was performed and no
footage was uploaded. No training was started. No rights declaration was written on the user's
behalf.

> This records what the available evidence says. It is not a legal opinion.

---

## Final table

| VIDEO | DURATION | FPS | RESOLUTION | RIGHTS | CONTACTS | 31-FRAME WINDOWS | PRODUCTION STATUS |
|---|---|---|---|---|---|---|---|
| 1 KFF Singapore (BWF TV) | 1313.3 s | 30.0014 | 1920×1080 | **BWF broadcast, no grant** | 7 candidates / 810 frames | **0** (not cut) | `LICENSE_BLOCKED` |
| 2 YONEX US Open (BWF TV) | 1299.9 s | 30.0004 | 1920×1080 | **BWF broadcast, no grant** | **0** / 240 frames | **0** | `LICENSE_BLOCKED` |
| 3 Ashith & Amrutha | 1330.7 s | 30.0000 | 1280×720 | **unknown** | see §E | **0** (not cut) | `NEEDS_HUMAN_RIGHTS_REVIEW` |
| 4 Akshan Shetty | 1292.2 s | 30.0000 | 1280×720 | **unknown** | see §E | **0** (not cut) | `NEEDS_HUMAN_RIGHTS_REVIEW` |

31-frame windows read 0 for every video by **policy, not by failure**: window cutting is
performed only for rights-cleared footage. Cutting clips from blocked broadcast material is
precisely what the rights gate exists to prevent, and cutting them from review-required
footage would prejudge the review.

---

## A. Technical information

Full detail in `reports/four_video_technical_audit.md`. All four exist, all decode, all are
~30 fps 8-bit `yuv420p` H.264 with audio, all 21–22 minutes long.

| # | size | codec | profile/level | bitrate | container | frame-rate mode |
|---|---|---|---|---|---|---|
| 1 | 328.77 MB | `avc1` | Main 4.0 | 2.00 Mbps | `PROGRESSIVE_MP4` | `VARIABLE_OR_MULTI_ENTRY` |
| 2 | 324.12 MB | `avc1` | Main 4.0 | 1.99 Mbps | `PROGRESSIVE_MP4` | `VARIABLE_OR_MULTI_ENTRY` |
| 3 | 188.87 MB | `avc1` | High 3.1 | 1.14 Mbps | **`FRAGMENTED_MP4`** (267 `moof` + `mfra`) | `NOT_DETERMINABLE_FROM_MOOV_FRAGMENTED` |
| 4 | 271.39 MB | `avc1` | High 3.1 | 1.68 Mbps | **`FRAGMENTED_MP4`** (216 `moof` + `mfra`) | `NOT_DETERMINABLE_FROM_MOOV_FRAGMENTED` |

`ffprobe` is not installed here, so codec, chroma format, audio and frame-rate mode came from
parsing the container directly. For videos 3 and 4 the `moov` sample tables are empty *by
design* — a fragmented MP4 keeps timing in its fragments — so frame-rate constancy is reported
as not determinable rather than guessed or called constant.

## B. Provenance evidence

Filenames were ignored. Everything below is a container tag or a project record.

| # | device/camera evidence | GPS | muxer | embedded attribution |
|---|---|---|---|---|
| 1 | **none** | no | — | **`BWF TV`** + full broadcast title |
| 2 | **none** | no | — | **`BWF TV`** + full broadcast title |
| 3 | **none** | no | `Lavf59.27.100` | none (empty `mdirappl`) |
| 4 | **none** | no | `Lavf59.27.100` | none (empty `mdirappl`) |

**Camera-original indicators: 0 on all four.** No device make/model, no Apple maker note, no
GPS, no creation timestamp. For contrast, the drill-corpus audit found `iPhone 13 Pro Max` plus
GPS coordinates embedded in genuine camera originals. None of that appears here.

### Videos 1 and 2 — two independent decisive findings

1. **The container itself carries `BWF TV`** plus the full broadcast episode title
   (`KFF Singapore Badminton Open 2026 | Rankireddy/Shetty (IND) [4] vs Lee/Yang (TPE) | R16`
   and `YONEX US Open 2026 | Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5] | F`). This is
   attribution written by the muxer, not an inference from the filename — the prohibition on
   filename inference does not apply to it.
2. **This project's own registry already says so.** `SESSION_REGISTRY.json` records
   `s_kff_singapore` → *"BWF TV broadcast, Singapore Open 2026 R16"* and `s_usopen` →
   *"BWF TV broadcast, US Open 2026 final"*, both `declared_by: OPERATOR`, with digests and
   byte counts matching these exact files (`c3b748e3…1db` / 328,772,960 and `ca977719…6de` /
   324,123,910). **The user has already characterised both as BWF broadcast footage.**

Both also contain `10.0.26200.0` (a Windows 11 build) and carry a `- Trim` suffix, indicating
local trimming from a longer source.

### Videos 3 and 4 — no rights record exists anywhere

A repository-wide search for their digests, and for `AKSHAN` and `RAJAMUNDRY`, returned **only
the technical audit this assessment just wrote**. No licence, no source URL, no DOI, no rights
basis, no declaration.

**An important distinction for video 3.** `SESSION_REGISTRY.json` has an `s_allindia` entry —
but it references a **different file**: `… - Trim.mp4`, digest `09675ecf…`, **59,933,869
bytes**. The file audited here is the **188,866,760-byte full version**. Different bytes are a
different video for rights purposes, so the registered trim's record does not cover it.

**Video 4 is entirely new** — absent from `SESSION_REGISTRY.json` and
`ATTRIBUTION_FOOTAGE_REGISTRY.json`, added to the Desktop on 2026-09-24.

Both were muxed by the **identical FFmpeg version** (`Lavf59.27.100`) into the identical
fragmented container at the identical profile, level and resolution — the same acquisition
process. Fragmented MP4 with an `mfra` index is the shape of streaming delivery (DASH/HLS) and
of tools that download it; a camera writes one progressive `moov`.

A third Desktop file, `EDWIN JOY _ KERALA STATE SENIOR RANKING BADMINTON 2026.mp4`, shares the
`PLAYER NAME _ TOURNAMENT` pattern. **That pattern is recorded as context only and is not used
as evidence of ownership** — a player's name in a filename says nothing about who owns the
recording.

## C. Rights status

| # | verdict | reason |
|---|---|---|
| 1 | **`LICENSE_BLOCKED`** | Third-party BWF broadcast footage, no grant. Same rights holder and same position as the BFMD determination of 2026-09-23. |
| 2 | **`LICENSE_BLOCKED`** | As video 1. |
| 3 | **`NEEDS_HUMAN_RIGHTS_REVIEW`** | No rights evidence exists, and no camera origin is evidenced. Cannot be cleared without a human declaration; cannot be called blocked either, since nothing establishes it is third-party. |
| 4 | **`NEEDS_HUMAN_RIGHTS_REVIEW`** | As video 3, and entirely unregistered in this project. |

Per-permission, for all four: commercial ML training, derived 31-frame clips, Roboflow upload
and model deployment are **not permitted** for videos 1–2 and **UNKNOWN** for videos 3–4. None
is permitted for any of the four.

### Exactly what confirmation is required for videos 3 and 4

I did **not** write these into `config/footage_rights_declaration.json` — it remains EMPTY with
0 declarations. Only you can answer:

1. **Who recorded it?** If you did, on what device, and with whose permission to film at the
   venue?
2. **If obtained from someone else — from whom, and under what terms?** A URL, a licence, an
   email, a written permission.
3. **Do you hold rights for commercial ML training and for deploying a commercial model?**
4. **May derived 31-frame clips be created and uploaded to a third-party annotation service?**
5. **Have the identifiable players consented in writing to commercial use of their likeness?**
   Copyright permission does not convey this.

Note the likely answer to (1): **event footage is normally owned by the tournament organiser,
the federation, or a contracted videographer — not by the player named in the filename.**

## D. Technical suitability

All four are technically suitable for perception work, and **technical quality is not a rights
basis**. Videos 1 and 2 are the highest-resolution and highest-bitrate of the four and are the
two most clearly blocked.

| # | court validity | players | pose | racket | **shuttle** | camera |
|---|---|---|---|---|---|---|
| 1 | 377/810 (46.5%) | 808/810, 13 tracks | 808 fr, 2,741 people | 789 fr, 1,590 boxes | **339/810 (41.9%)** | broadcast, cuts and replays |
| 2 | 240/240 (100%) | 238/240, 2 tracks | 238 fr, 476 people | 238 fr, 397 boxes | **0/240 (0.0%)** | broadcast |
| 3 | **1800/1800 (100%)** | 1798/1800, 12 tracks | 1798 fr, 4,871 people | 1330 fr, 1,891 boxes | **1392/1800 (77.3%)** | fixed camera, single viewpoint |
| 4 | 1730/1800 (96.1%) | 1798/1800, 13 tracks | 1798 fr, 6,905 people | **1786 fr (99.2%)**, 4,381 boxes | **1710/1800 (95.0%)** | fixed camera, single viewpoint |

Videos 3 and 4 were run for this audit (1,800 frames each, sampled from t=600 s). Videos 1 and
2 use pre-existing runs.

**Video 2 produced zero shuttle detections across 240 frames**, and therefore zero contact
events. The contact detector depends on shuttle evidence, so a video the shuttle detector
cannot see yields no contacts regardless of how good it looks. Video 1's court validity of
46.5% is consistent with broadcast cutting between cameras.

### The rights-clean path is also the technically better path

Ranked by shuttle visibility — the binding input for contact detection:

| rank | video | shuttle visible | contacts in the window | rights |
|---|---|---|---|---|
| 1 | **4 Akshan Shetty** | **95.0%** | **11 HIGH_EVIDENCE / 60 s** | `NEEDS_HUMAN_RIGHTS_REVIEW` |
| 2 | **3 Ashith & Amrutha** | **77.3%** | 5 HIGH_EVIDENCE / 60 s | `NEEDS_HUMAN_RIGHTS_REVIEW` |
| 3 | 1 KFF Singapore | 41.9% | 7 candidates / 27 s | **`LICENSE_BLOCKED`** |
| 4 | 2 YONEX US Open | **0.0%** | **0** / 8 s | **`LICENSE_BLOCKED`** |

**The two rights-blocked broadcast videos are the two worst perception inputs; the two
fixed-camera videos are the two best.** Broadcast production — cuts, zooms, replays, graphics —
degrades court homography and shuttle tracking; a static club or tournament camera does not.
So the footage that would need rights clearance is also the footage worth clearing.

## E. Contact candidates

| # | frames processed | of total | contact candidates | contact events | status |
|---|---|---|---|---|---|
| 1 | 810 | 39,400 (2.1%) | CANDIDATE 9, AMBIGUOUS 4, REJECTED 3, HIGH_EVIDENCE 1 | **7** `CONTACT_EVENT_CANDIDATE` | `NOT_VALIDATED` |
| 2 | 240 | 39,000 (0.6%) | — | **0** | `NOT_VALIDATED` |
| 3 | 1,800 | 39,920 (4.5%) | HIGH_EVIDENCE 5, CANDIDATE 6, AMBIGUOUS 1, REJECTED 1 | **5** `CONTACT_EVENT_AMBIGUOUS` | `NOT_VALIDATED` |
| 4 | 1,800 | 38,767 (4.6%) | **HIGH_EVIDENCE 11**, CANDIDATE 1 | **11** `CONTACT_EVENT_CANDIDATE` | `NOT_VALIDATED` |

Every figure is for the **sampled window only** and is not a whole-video count. The
contact layer's own status is `NOT_VALIDATED` in this project, so these are candidates, not
measurements.

At the measured pipeline throughput of **2.4–2.5 fps**, a full pass over one of these videos
would take roughly **4.4 hours**, and all four roughly **18 hours**.

## F. Valid 31-frame windows

**0 for all four videos.** By policy, not by failure: windows are cut only from rights-cleared
footage. No window was cut, no clip was written, and no frame was extracted from any of the
four.

Where a window *would* be constructible is separately favourable — all four are 30 fps, so
31 frames is the correct 1.033 s, and all are long enough that interior contacts have ample
margin. That does not advance them past the rights gate.

## G. Estimated stroke coverage

**None estimated per candidate, deliberately.**

Section 6 invites an estimated class "if obvious". I have not provided one for any candidate.
Doing so would mean reading a stroke type off the footage myself — the judgement the annotation
workflow reserves for a human reviewer — and a per-candidate guess in this report would be
quoted back later as though it were evidence. The pipeline's own `shot_analysis` stage reports
`class_UNAVAILABLE` or `class_CANDIDATE` and nothing was promoted.

`annotation_required: true` for every candidate in all four videos.

## H. Required human annotation

**None is possible yet.** Annotation cannot begin on blocked footage, and beginning it on
review-required footage would prejudge the review.

If videos 3 and 4 were both cleared, their combined 43.7 minutes of play would first need a
full perception pass — roughly **9 hours** at the measured throughput — before any candidate
existed to annotate.

## I. Production eligibility

**0 of 4 eligible.** Nothing entered the production pool.

| gate | state |
|---|---|
| rights gate | **FAIL** — 0 of 4 cleared; `footage_rights_declaration.json` is EMPTY |
| provenance gate | **FAIL** — 0 of 4 have a rights basis |
| nine-class coverage | **FAIL** — 0 of 9 classes gained a sample |
| duplicate gate | no events written, so nothing to duplicate |
| temporal-window gate | no window cut |
| split-leakage gate | no split written |

`match_independent_split_supported: true` — four distinct matches at four distinct events, so a
match-disjoint partition exists in principle.
`player_independent_split_supported: **false**` — not claimed. With zero approved samples there
is no player graph to partition, and videos 1, 3 and 4 may share Indian-circuit players, which
would have to be measured rather than assumed.

## J. Exact reason per blocked / review-required video

- **Video 1 — `LICENSE_BLOCKED`.** BWF broadcast footage. Two independent decisive findings:
  `BWF TV` plus the broadcast title embedded in the container, and the project's own
  `SESSION_REGISTRY` entry describing it as a BWF TV broadcast with a matching digest. No grant
  exists.
- **Video 2 — `LICENSE_BLOCKED`.** Identical evidence pattern to video 1.
- **Video 3 — `NEEDS_HUMAN_RIGHTS_REVIEW`.** No rights record exists for this file's digest
  anywhere in the project; the registered `s_allindia` entry covers a different, 59.9 MB trim.
  No camera-origin evidence; fragmented streaming container remuxed by FFmpeg. Not blocked,
  because nothing establishes it is third-party — but not clearable without your declaration.
- **Video 4 — `NEEDS_HUMAN_RIGHTS_REVIEW`.** No record of any kind in the project; added
  2026-09-24. Same container signature as video 3. Same confirmation required.

## QC tests after the audit

| suite | result |
|---|---|
| `tests/test_production_dataset.py` | **20 passed, 0 failed** |
| `tests/test_serve_collection.py` | **20 passed, 0 failed** |
| `tests/test_hierarchical_stroke.py` | **20 passed, 0 failed** |
| `tests/test_serve_annotation_gate.py` | **20 passed, 0 failed** |

## Final decision

| video | verdict |
|---|---|
| 1 KFF Singapore | **`LICENSE_BLOCKED`** |
| 2 YONEX US Open | **`LICENSE_BLOCKED`** |
| 3 Ashith & Amrutha | **`NEEDS_HUMAN_RIGHTS_REVIEW`** |
| 4 Akshan Shetty | **`NEEDS_HUMAN_RIGHTS_REVIEW`** |

1. **Which videos can be used for production?** None. Zero of four.
2. **Which require a human rights declaration?** Videos 3 and 4.
3. **Which must never enter the production dataset?** Videos 1 and 2 — BWF broadcast footage.
4. **How many usable temporal samples are available?** **0.**
5. **Which of the nine classes are represented?** None.
6. **Which classes remain missing?** All nine.
7. **How much additional annotation is required?** None is possible yet; and if videos 3 and 4
   cleared, a ~9-hour perception pass would be needed before any candidate existed.

**Status: `DATA_BLOCKED`.**

The objective was a legally defensible, provenance-traceable dataset rather than a maximal one.
On that measure the audit succeeded: two videos were identified as broadcast footage on
embedded evidence, two were identified as having no rights record at all, and none was admitted
on the strength of looking good to the detector.
