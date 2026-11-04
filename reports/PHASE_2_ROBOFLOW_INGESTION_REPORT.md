# PHASE 2 — Roboflow ingestion

**Status: `PHASE_2_BLOCKED`**

**`NO_RIGHTS_CLEARED_PRODUCTION_FOOTAGE_AVAILABLE`**

No video was uploaded to Roboflow. No annotation was performed. No training was started. No
frame was decoded from any candidate. In `config/footage_rights_declaration.json`,
`declarations` is still `[]` and `declaration_state` is still `EMPTY`; the rights answers
received on 2026-09-26 are recorded there under `human_responses`, and every one of them keeps
the gate shut.

---

## Counts

| | |
|---|---|
| rights-cleared videos | **0** |
| blocked videos | **2** (`LICENSE_BLOCKED`) |
| unresolved videos | **3** (`NEEDS_HUMAN_RIGHTS_REVIEW`) |
| videos admitted to Roboflow | **0** |
| videos rejected | **5** (from 6 paths — one was a rename) |
| rights questions answered by a human | **4** on 2026-09-26 |
| declarations written from those answers | **0** — two `UNKNOWN`, one refusal |

## Why Phase 2 is blocked

Step 2 of this task requires human-provided answers to thirteen rights questions per source.
**Four were answered on 2026-09-26, and none of them grants a permission** — two are *"Not
sure"* and one is *"no"* (see the update below). Step 3 permits updating the declaration *only*
after receiving a grant, and Step 4 forbids clearing a video with any required field missing. So
the gate holds and nothing proceeded.

I did not infer permission from possession, filename, folder, player name, tournament name,
YouTube availability, decodability, uploader identity or public availability.

## Candidate inventory — all five rejected

| video | duration | fps | resolution | codec | sha256 (32) | rights_status |
|---|---|---|---|---|---|---|
| V1 KFF Singapore | 1313.3 s | 30.0014 | 1920×1080 | avc1 | `c3b748e38dc38936826b72f159feb1db` | **`LICENSE_BLOCKED`** |
| V2 YONEX US Open | 1299.9 s | 30.0004 | 1920×1080 | avc1 | `ca977719a32e772c614db60437a626de` | **`LICENSE_BLOCKED`** |
| V3 Ashith & Amrutha | 1330.7 s | 30.0 | 1280×720 | avc1 | `ace52375cd244908bf58dbaf0d7ab82a` | `NEEDS_HUMAN_RIGHTS_REVIEW` |
| V4 Akshan Shetty | 1292.2 s | 30.0 | 1280×720 | avc1 | `f274affa4d4f35b1f88e3d781189aefc` | `NEEDS_HUMAN_RIGHTS_REVIEW` |
| **V5 videoplayback (1)** | **2832.7 s** | **30.0** | 1920×1080 | **av01** | `5232bc4eab7a7d093261f24cb90501147` | `NEEDS_HUMAN_RIGHTS_REVIEW` |

V1/V2 status was not touched. The condition for revisiting them — documentary evidence of
rights — does not exist.

## Step 1: a fifth candidate appeared, and was inspected technically

`videoplayback (1).mp4` (652.69 MB, added 2026-09-24) is new since the four-video audit. It is
the longest candidate yet at **47.2 minutes**, exactly 30.0 fps, 1080p — technically the best
fit for the production window of any file inspected.

Its container says it is not a camera original:

- **AV1 video, and no audio stream at all**
- fragmented MP4, **472 `moof` fragments**, with a **`sidx` segment index**
- the only identifying strings present are **`Google`** and **`dash`**
- no device, no GPS, no creation date, no title, no artist
- **`camera_original_indicators: 0`**

A video-only AV1 track in a DASH-indexed container is what a streaming platform serves and what
a stream downloader saves before muxing audio back in. That is container evidence, not a
filename inference — but it identifies neither a source nor an owner, so the record is a
**review** question, not a determination. It is **not** cleared, and it was **not** uploaded.

## Rights evidence references

- `config/stroke_video_rights_registry.json` — canonical findings registry, 5 records
- `reports/STROKE_VIDEO_RIGHTS_RESOLUTION_REPORT.md` — Phase 1 resolution
- `reports/four_video_technical_audit.json` — measured properties, now 5 videos
- `SESSION_REGISTRY.json` — the operator's own entries for V1/V2 as *"BWF TV broadcast"*
- `config/footage_rights_declaration.json` — **untouched**, 0 declarations, `EMPTY`

The findings/declaration separation is maintained: the registry records what the evidence
**says**; the declaration records what a human **grants**. Nothing was merged from one into the
other.

## Annotation workflow that is ready and idle

The workflow exists and was **not** duplicated. It is configured and waiting on input.

| | |
|---|---|
| project type | single-label classification |
| workspace / project id | `NOT_CONFIGURED` (no credential exists) |
| config | `config/roboflow_annotation_project.json` |
| preparer | `scripts/prepare_roboflow_annotation_batch.py` |
| classes | exactly 9 |
| review states | `UNCERTAIN`, `NOT_A_STROKE`, `INSUFFICIENT_EVIDENCE` |
| temporal window | 31 frames — 15 before + contact + 15 after |

### Nine-class taxonomy (frozen)

`smash` · `drop` · `clear` · `drive` · `lift` · `net_shot` · `high_serve` · `flick_serve` ·
`low_serve`

Excluded and refused by name: Block, Net Kill, Push, Kill, Press, Generic Serve, Unlabeled,
and the reference dataset's `Service`, `BackHand`, `ForeHand`, `ReadyPosition`,
`playing-Forhand`.

### Serve handling

A reviewer must choose exactly one of **High Serve / Flick Serve / Low Serve**. No automatic
conversion exists — `Serve → any subtype` is refused in code, and a test greps for each
prohibited mapping.

## Test results

| suite | result |
|---|---|
| `tests/test_roboflow_annotation_batch.py` | **24 passed, 0 failed** |
| `tests/test_manual_annotation.py` | **20 passed, 0 failed** |
| `tests/test_production_dataset.py` | **20 passed, 0 failed** |
| `tests/test_temporal_stroke_classifier.py` | **35 passed, 0 failed** |
| `tests/test_serve_annotation_gate.py` | **20 passed, 0 failed** |
| `tests/test_footage_rights_gate.py` | **41 passed, 0 failed** (new) |

**A correction to an earlier version of this table.** It reported the Roboflow suite at 24/0,
but that figure predated appending `video_5` to the audit. `test_17` asserted
`len(per_video) == 4` as a literal, so the fifth video failed it — for a reason with nothing to
do with the rights gate. The count now tracks the audit, with a `>= 4` floor so it cannot pass
by the audit shrinking instead; an empty audit would make *"every video is refused"* vacuously
true, which is the same trap that produced the tri-state `NOT_MEASURED` elsewhere in this
project. 24/0 above is a re-measured figure, not the stale one.

## Update, 2026-09-26 — answers received, and three files named for use

The rights questions were answered, and three files were named for use. Neither changed the
outcome, and the reasons are worth recording precisely.

### The three named files resolve to two already-blocked broadcasts

Resolved on **bytes**, not names — `python scripts/resolve_stroke_video_rights.py --resolve <path>`:

| named file | digest matches | rights_status |
|---|---|---|
| `videoplayback (1).mp4` | `video_5_videoplayback` | `NEEDS_HUMAN_RIGHTS_REVIEW` |
| `KFF Singapore … BWF TV … - Trim.mp4` | `video_1_kff_singapore` | **`LICENSE_BLOCKED`** |
| `video - Trim.mp4` | `video_2_yonex_us_open` | **`LICENSE_BLOCKED`** |

**`video - Trim.mp4` is not a new video.** It is 324,123,910 bytes with sha256
`ca977719a32e772c614db60437a626de…` — byte-identical to the YONEX US Open BWF TV recording
already determined `LICENSE_BLOCKED`. The YONEX-named original is no longer on disk, so the
file was renamed; the bytes, the container's embedded `BWF TV` tag and the `SESSION_REGISTRY`
digest entry are all unchanged.

The declaration schema already said *"a re-encode is a different video."* The converse now has
a test: **a rename is the same video.** `OBSERVED_FILENAMES` records both names against the one
digest, and a `--resolve` on the renamed path prints `RENAMED: yes` beside the unchanged
determination.

**An instruction to use a file is not a grant of rights in it.** Two of the three are BWF
broadcasts, and rights in a BWF broadcast are not the operator's to grant — so no answer could
clear them. That is not the gate overriding a human; it is the human not being the rights holder.

### Ardor is withdrawn — on content, not rights

The previous version of this report named the Ardor "club recording" as the most promising route
to clearance. **The operator states it is not badminton footage.** That recommendation is
withdrawn. `SESSION_REGISTRY.json` calling it a *"club recording"* is a provenance statement, not
a statement of what the footage shows — a distinction this report failed to make.

### Consent is answered "no", and that is now the binding blocker

| question | answer | recorded as |
|---|---|---|
| commercial ML training **and** deployment permitted | *"Not sure"* | `UNKNOWN` |
| clips may go to Roboflow | *"Not sure"* | `UNKNOWN` |
| players consented in writing | **"no"** | `false` |

Recorded in `config/footage_rights_declaration.json` under `human_responses`. **`declarations`
is still `[]` and `declaration_state` is still `EMPTY`** — `gate_rule` needs training,
deployment and consent all true, so no entry could be written that the gate would accept, and a
partial entry that then failed the gate would be worse than an honest absence.

The consent answer is structurally different from every other blocker. The others are properties
of a particular file, so they can be escaped by finding a different file. **This one cannot.**
Identifiable people hold likeness rights that no copyright licence conveys, so consent is
required for footage the project records itself exactly as much as for footage it obtains —
`config/serve_collection_protocol.json` already requires written consent for commercial use.
Recording a clean session does not remove the requirement; it is the point at which the
requirement is cheapest to satisfy.

## Remaining blockers

1. **No human rights declaration exists.** Answers were received on 2026-09-26 but two are
   `UNKNOWN` and one is a refusal, so **0 declarations** could be written. Until one source has
   ML training, commercial deployment, derivative clips and third-party upload all explicitly
   permitted **and** participant consent obtained, no video can be cleared.
2. **No reviewer holds rights authority.** The one ACTIVE reviewer is a
   `BADMINTON_DOMAIN_REVIEWER` scoped to `serve_subtype_annotation`. Step 4's
   *"reviewer/authority requirements satisfied"* cannot be met by anyone currently registered.
3. **No Roboflow credential or project id.** Even a cleared video could not be uploaded today —
   and the Roboflow connector is additionally unauthorised in this session, so the upload path
   is closed at two independent points.
4. **All five candidates show `camera_original_indicators: 0`.** Not one carries the device,
   GPS or maker-note evidence a first-party recording leaves behind.
5. **Participant consent is answered "no"** (2026-09-26). Unlike 1–4 this does not depend on
   which file is chosen.

## The route most likely to actually unblock this

Five distinct files have now been inspected — six paths, since one was a rename — and **none
looks like footage the project recorded**. The one candidate the operator described as
first-party turns out not to show badminton. So there is no file-selection answer left to find:
chasing rights across more downloads cannot succeed, because the constraint is no longer which
file, it is that no permission and no consent exist for any of them.

**Record footage under `config/serve_collection_protocol.json`** — a session the operator owns
outright, with written participant consent captured at the time. That is the only route that
answers all three open questions at once, and the only one that produces `high_serve`,
`flick_serve` and `low_serve`, which no rights-viable source in this project contains at all.

Requirements already specified in that protocol: **30 fps** (not 60), ≥1280×720, fixed tripod,
the shuttle's flight visible for ≥15 frames after contact, both service courts, ≥8 players,
≥4 sessions, ≥2 camera positions, and written consent for commercial use.

### What a single answer would change

Nothing in the pipeline is waiting on code. The classifier, the 31-frame window, the dataset
contract, the ablation, the rule validator and the annotation workflow are built and tested
(99 tests green). Phase 2 opens the moment **one** video has: a rights basis from the list,
commercial training and deployment permitted, third-party upload permitted, and written
participant consent. Until then the gate holds, and it holds in the direction that cannot
produce a false claim of readiness.
