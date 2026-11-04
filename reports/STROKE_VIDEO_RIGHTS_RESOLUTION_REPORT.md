# Stroke video rights resolution — PHASE 1

**0 of 4 videos reached `RIGHTS_CLEARED`.** 2 are `LICENSE_BLOCKED`, 2 are `NEEDS_HUMAN_RIGHTS_REVIEW`.

> This report records what the evidence **says**. It grants nothing. A permission grant lives only in `config/footage_rights_declaration.json`, which only a human may write and which this process did not touch.

## Resolution

| video | duration | fps | resolution | rights_status | may annotate |
|---|---|---|---|---|---|
| video_1_kff_singapore | 1313.272 s | 30.0014 | 1920x1080 | **`LICENSE_BLOCKED`** | **no** |
| video_2_yonex_us_open | 1299.883 s | 30.0004 | 1920x1080 | **`LICENSE_BLOCKED`** | **no** |
| video_3_ashith_amrutha | 1330.667 s | 30.0 | 1280x720 | **`NEEDS_HUMAN_RIGHTS_REVIEW`** | **no** |
| video_4_akshan_shetty | 1292.233 s | 30.0 | 1280x720 | **`NEEDS_HUMAN_RIGHTS_REVIEW`** | **no** |
| video_5_videoplayback | 2832.667 s | 30.0 | 1920x1080 | **`NEEDS_HUMAN_RIGHTS_REVIEW`** | **no** |

## Why no record carries a reviewer signature

> 0 reviewers hold rights scope. Every record therefore carries reviewer=null and review_date=null rather than a signature from somebody without the authority.

The one ACTIVE reviewer is a `BADMINTON_DOMAIN_REVIEWER` scoped to `serve_subtype_annotation`. Deciding whether footage may be used commercially is not within that scope, and the agent that generated this registry is not a reviewer. So `reviewer` and `review_date` are null on every record rather than carrying a signature from somebody without the authority to give one.

## Per-video records

### video_1_kff_singapore — `LICENSE_BLOCKED`

| field | value |
|---|---|
| title | KFF Singapore Badminton Open 2026 | Rankireddy/Shetty (IND) [4] vs Lee/Yang (TPE) | R16 |
| source | BWF TV broadcast |
| uploader / channel | BWF TV |
| sha256 | `c3b748e38dc38936826b72f159feb1db` |
| duration / fps / resolution | 1313.272 s / 30.0014 / 1920x1080 |
| container shape | PROGRESSIVE_MP4 |
| camera-original indicators | **0** |
| usage permission | `NOT_ESTABLISHED` |
| commercial / production permission | `NOT_ESTABLISHED` |
| annotation permission | `NOT_ESTABLISHED` |
| derivative / model-training permission | `NOT_ESTABLISHED` |
| redistribution | `PROHIBITED` |
| reviewer / review date | null / null |

**Uploader evidence.** the MP4 container carries the string 'BWF TV' and the full broadcast episode title. This is a tag the muxer wrote, not an inference from the filename.

**Acquisition source.** obtained as a broadcast recording and trimmed locally: the container carries the Windows build string '10.0.26200.0' and the filename carries a '- Trim' suffix

**Ownership evidence.** BWF / its broadcast rights holders. The project's own SESSION_REGISTRY.json records this digest as 'BWF TV broadcast, Singapore Open 2026 R16', declared_by OPERATOR.

**Resolution.** third-party broadcast footage with no grant of any kind to this project. Two independent findings agree: embedded container attribution, and the operator's own registry entry.

**What would change this verdict.** a written licence or permission from BWF, or its rights agent, covering commercial ML training and deployment on the broadcast

**The project's own session record.** `s_kff_singapore` → source *BWF TV broadcast, Singapore Open 2026 R16*, declared_by **OPERATOR**. That is the operator's own characterisation, not the agent's reading.

**Evidence.** `reports/four_video_technical_audit.json`, `reports/four_video_production_assessment.md`, `SESSION_REGISTRY.json`

---

### video_2_yonex_us_open — `LICENSE_BLOCKED`

| field | value |
|---|---|
| title | YONEX US Open 2026 | Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5] | F |
| source | BWF TV broadcast |
| uploader / channel | BWF TV |
| sha256 | `ca977719a32e772c614db60437a626de` |
| duration / fps / resolution | 1299.883 s / 30.0004 / 1920x1080 |
| container shape | PROGRESSIVE_MP4 |
| camera-original indicators | **0** |
| usage permission | `NOT_ESTABLISHED` |
| commercial / production permission | `NOT_ESTABLISHED` |
| annotation permission | `NOT_ESTABLISHED` |
| derivative / model-training permission | `NOT_ESTABLISHED` |
| redistribution | `PROHIBITED` |
| reviewer / review date | null / null |

**Uploader evidence.** the container carries 'BWF TV' and the full broadcast episode title

**Acquisition source.** broadcast recording, trimmed locally; same container markers as video 1

**Ownership evidence.** BWF / its broadcast rights holders. SESSION_REGISTRY.json records this digest as 'BWF TV broadcast, US Open 2026 final', declared_by OPERATOR.

**Resolution.** identical evidence pattern to video 1.

**What would change this verdict.** as video 1

**The project's own session record.** `s_usopen` → source *BWF TV broadcast, US Open 2026 final*, declared_by **OPERATOR**. That is the operator's own characterisation, not the agent's reading.

**Evidence.** `reports/four_video_technical_audit.json`, `reports/four_video_production_assessment.md`, `SESSION_REGISTRY.json`

---

### video_3_ashith_amrutha — `NEEDS_HUMAN_RIGHTS_REVIEW`

| field | value |
|---|---|
| title | s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT |
| source | UNDETERMINED |
| uploader / channel | **none found** |
| sha256 | `ace52375cd244908bf58dbaf0d7ab82a` |
| duration / fps / resolution | 1330.667 s / 30.0 / 1280x720 |
| container shape | FRAGMENTED_MP4 |
| camera-original indicators | **0** |
| usage permission | `NOT_ESTABLISHED` |
| commercial / production permission | `NOT_ESTABLISHED` |
| annotation permission | `NOT_ESTABLISHED` |
| derivative / model-training permission | `NOT_ESTABLISHED` |
| redistribution | `NOT_ESTABLISHED` |
| reviewer / review date | null / null |

**Uploader evidence.** NONE. The container carries no title, no artist and no channel - only an empty 'mdirappl' metadata handler.

**Acquisition source.** UNKNOWN. The container is a FRAGMENTED MP4 with 267 moof fragments and an mfra index, muxed by Lavf59.27.100 (FFmpeg). That is the shape of streaming delivery re-muxed, not of a camera original - but it does not identify the source.

**Ownership evidence.** NONE FOUND. A repository-wide search for this file's digest returned only the technical audit. Note that SESSION_REGISTRY.json's s_allindia entry references a DIFFERENT file - a 59.9 MB '- Trim.mp4', digest 09675ecf... - not this 188.9 MB full version, so that record does not cover it.

**Resolution.** no rights evidence exists in either direction. It cannot be cleared without a human declaration, and it cannot be called blocked either, because nothing establishes that it is third-party.

**What would change this verdict.** an answer to: who recorded it, from whom was it obtained and under what terms, is commercial ML training and deployment permitted, may derived 31-frame clips be uploaded to a third-party annotation service, and have the identifiable players consented in writing

**Evidence.** `reports/four_video_technical_audit.json`, `reports/four_video_production_assessment.md`

---

### video_4_akshan_shetty — `NEEDS_HUMAN_RIGHTS_REVIEW`

| field | value |
|---|---|
| title | AKSHAN SHETTY_ YONEX SUNRISE ALL INDIA RANKING RAJAMUNDRY 2025 |
| source | UNDETERMINED |
| uploader / channel | **none found** |
| sha256 | `f274affa4d4f35b1f88e3d781189aefc` |
| duration / fps / resolution | 1292.233 s / 30.0 / 1280x720 |
| container shape | FRAGMENTED_MP4 |
| camera-original indicators | **0** |
| usage permission | `NOT_ESTABLISHED` |
| commercial / production permission | `NOT_ESTABLISHED` |
| annotation permission | `NOT_ESTABLISHED` |
| derivative / model-training permission | `NOT_ESTABLISHED` |
| redistribution | `NOT_ESTABLISHED` |
| reviewer / review date | null / null |

**Uploader evidence.** NONE. Empty 'mdirappl' handler, no title, artist or channel.

**Acquisition source.** UNKNOWN. Fragmented MP4, 216 moof fragments, mfra index, Lavf59.27.100 - byte-for-byte the same acquisition signature as video 3, at the identical profile, level and resolution.

**Ownership evidence.** NONE FOUND. Searches for the digest, 'AKSHAN' and 'RAJAMUNDRY' returned only the technical audit. Absent from SESSION_REGISTRY.json and ATTRIBUTION_FOOTAGE_REGISTRY.json entirely; added to the Desktop on 2026-09-24.

**Resolution.** as video 3, and entirely unregistered in this project. The named player is not presumed to own the recording: event footage is normally the organiser's or a contracted videographer's.

**What would change this verdict.** as video 3

**Evidence.** `reports/four_video_technical_audit.json`, `reports/four_video_production_assessment.md`

---

### video_5_videoplayback — `NEEDS_HUMAN_RIGHTS_REVIEW`

| field | value |
|---|---|
| title | videoplayback (1).mp4 — no embedded title |
| source | UNDETERMINED |
| uploader / channel | **none found** |
| sha256 | `5232bc4eab7a7d093261f24cb9050114` |
| duration / fps / resolution | 2832.667 s / 30.0 / 1920x1080 |
| container shape | FRAGMENTED_MP4 |
| camera-original indicators | **0** |
| usage permission | `NOT_ESTABLISHED` |
| commercial / production permission | `NOT_ESTABLISHED` |
| annotation permission | `NOT_ESTABLISHED` |
| derivative / model-training permission | `NOT_ESTABLISHED` |
| redistribution | `NOT_ESTABLISHED` |
| reviewer / review date | null / null |

**Uploader evidence.** NONE. No title, artist, channel, device or date tag of any kind. The only identifying strings in the container are 'Google' and 'dash'.

**Acquisition source.** UNKNOWN as a matter of record. The container is a video-only AV1 track (NO audio stream) in a fragmented MP4 with 472 moof fragments and a `sidx` segment index, carrying the strings 'Google' and 'dash'. That combination is an adaptive-streaming (DASH) segment - what a streaming platform serves, and what a stream downloader saves before muxing audio back in. It is not what a camera writes.

**Ownership evidence.** NONE FOUND. Appeared 2026-09-24. No entry in SESSION_REGISTRY.json, ATTRIBUTION_FOOTAGE_REGISTRY.json or config/footage_rights_declaration.json, and no licence, URL or DOI anywhere in the repository.

**Resolution.** no rights evidence exists. The container evidence points away from a camera original, but it does not identify a source or an owner, so this is a review question rather than a determination. It is NOT cleared.

**What would change this verdict.** the same answers as video 3, plus: what is this file, where did it come from, and is any licence or permission attached to it

**Evidence.** `reports/four_video_technical_audit.json`, `reports/four_video_production_assessment.md`

---

## Inferences explicitly refused

None of the following was treated as evidence of permission:

- the filename
- the folder the file sits in
- possession of the file
- the player named in the title
- the tournament named in the title
- availability on YouTube
- the ability to decode the file

## Consequence for PHASE 2

Phase 2 admits only `RIGHTS_CLEARED` videos. **0 qualify**, so the annotation pipeline receives nothing and every later phase stays blocked. No video was uploaded anywhere and no frame was decoded from any of the four.

## Files

- `config/stroke_video_rights_registry.json` — the canonical registry (findings)
- `config/footage_rights_declaration.json` — **untouched**, 0 declarations, state `EMPTY` (permission; human-only)

