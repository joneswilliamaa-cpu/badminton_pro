# ATTRIBUTION FOOTAGE REGISTRY

`attribution_footage_registry/1` · **848 videos** · append-only, digest-chained · chain intact: **True** · head `e5f183c045791add`

## Source

- `source_id`: `video_based_frame_level_badminton_dataset`
- `source_type`: PUBLISHED_RESEARCH_DATASET
- root: `C:\Users\Welcome\Downloads\A Video-Based Frame-Level Dataset of Badminton Pla`

This corpus is referenced by **no** artefact, script, config or log in this repository. It has never been decoded by the pipeline, never contributed to a threshold, and never appeared in a split.

## Registered before inspection

Everything observed before the registry was written:

- a recursive directory listing: file names, byte sizes, modification times
- the eleven shot-type folder names (Backhand_clear, Forehand_lift, Defence, ...)
- container metadata (width, height, fps, frame count) for FIVE files, read to design the registry schema
- a repository-wide search confirming no artefact, script, config or log references this dataset

Everything deliberately **not** done first:

- no detector, tracker, pose or attribution model was run on any frame
- no threshold was inspected or chosen against this footage
- no candidate was selected manually
- no attribution prediction was produced or looked at

**PRE_REGISTRATION_VIOLATION: 0**. Prior use is detected, not asserted: registration searches every repository artefact for each file's basename and hash, and a hit makes the row a violation and refuses it as frozen evidence.

## Why the chain

Each entry carries the digest of the entry before it. Rewriting any earlier row breaks every later link, and `verify_chain` reports which. An update is an **append** — `amend()` writes a new row and refuses to touch `registered_before_inspection`, `registration_timestamp`, `sha256` or the violation flag, because those four fields record *when* and *what* was first seen and a later edit to them is precisely the retroactive claim this registry exists to refuse.

## Composition

| resolution | videos |
|---|---|
| 1920x1080 | 718 |
| 1080x1920 | 43 |
| 2160x3840 | 42 |
| 854x480 | 28 |
| 1280x720 | 17 |

| shot folder | videos |
|---|---|
| backhand | 299 |
| defence | 6 |
| forehand | 543 |

Total duration **35.1 min** over 848 clips (median 2.5 s).

## The unit that actually matters

**50 recording sessions**, not 848 clips. clips cut from one recording share court, camera and lighting - every nuisance variable a held-out set exists to vary. The split unit is the session, never the file.

Largest session holds 593 clips (0.6993 of the corpus).

## Existing pipeline clips

The seven clips already in use are **not** in this registry and are **not** reclassified by it. They are selection-contaminated for the attribution lineage and remain so. They appear in the audit only as comparands.
