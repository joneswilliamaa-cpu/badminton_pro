# Roboflow import plan — 9-class temporal stroke annotation

## 1. What is being annotated, and what is not

Roboflow is used here for **one** job: assigning a stroke class to a contact event that
the existing perception pipeline has already located.

| layer | task type | who does it | in this plan |
|---|---|---|---|
| player / racket / shuttle / court | object detection | existing RF-DETR models | **no** |
| pose keypoints | keypoint estimation | existing ViTPose | **no** |
| contact location (which frame) | existing contact detector + BFMD annotations | already done | **no** |
| **stroke class of a located contact** | **single-label classification** | **human** | **yes** |

The nine classes are the entire label set:

```
smash  drop  clear  drive  lift  net_shot  high_serve  flick_serve  low_serve
```

Plus three review states that are **not** stroke classes and must never be exported as
one: `uncertain`, `not_a_stroke`, `insufficient_evidence`.

**Do not create bounding boxes for stroke classes.** A stroke is an event in time, not a
region in a frame. If a stroke class appears as a detection class in a Roboflow project,
that project is misconfigured for this task.

## 2. Project type

Create a **Classification** project (single-label), not Object Detection and not Keypoint.

Roboflow has no native 31-frame video-clip classification type. The workaround below keeps
the temporal sample intact while still presenting something Roboflow can hold.

## 3. Sample format

Each production sample is a 31-frame window at 30 fps: 15 before contact, the contact
frame, 15 after. Two representations are supported, and the manifest is authoritative for
both:

**(a) Contact-sheet image (recommended for review throughput)**
A single JPEG containing the 31 frames tiled 8 × 4 (last cell blank), the contact frame
outlined. One file per sample. A reviewer sees the whole stroke at once, which is what a
stroke class actually depends on.

**(b) Short clip (recommended for disputed samples)**
A 31-frame MP4 at 30 fps — roughly 1.03 s. Roboflow will split an uploaded video into
frames, so clips are used only where the contact sheet was marked `uncertain`.

Neither representation is the source of truth. `data/production/manifest/production_manifest.jsonl`
is, and it references the original video by SHA256 plus a frame range. **No video is
copied into the annotation project.**

## 4. Metadata format

Roboflow preserves the filename, so the filename carries the identity:

```
<sample_id>.jpg          e.g. st_9a1c4f0e2b77d5a3c81b6e40.jpg
```

`sample_id` is `SHA256(event_key | source_dataset | event_ref)[:24]`, where `event_key`
is `SHA256(video_sha256 | match_id | player_id | contact_frame | taxonomy_version)`.
It is deterministic: re-exporting the same stroke yields the same filename, so a
re-import cannot silently create a second copy of one event.

Richer metadata rides alongside as a sidecar upload:

```json
{"sample_id": "st_...", "video_sha256": "...", "match_id": "...",
 "player_id": "...", "contact_frame": 16201, "fps": 30.0,
 "window_start": 16186, "window_end": 16216,
 "source_dataset": "BFMD", "source_label": "serve",
 "taxonomy_version": "production_9_class_v1"}
```

`source_label` is included **for audit only**. It must not be shown to the reviewer before
they decide — a visible prior label turns independent annotation into confirmation of the
existing one, and for the 833 undifferentiated serves the existing label is precisely what
is in question.

## 5. Annotation workflow

1. Export a batch from the manifest, filtered to `annotation_status == PENDING`.
2. Render the contact sheet for each sample from the source video.
3. Upload to the Roboflow Classification project, one batch per match, so a reviewer's
   session does not span matches.
4. The reviewer assigns exactly one of the nine classes, or one of the three review states.
5. A reviewer may not skip. `insufficient_evidence` is the honest skip and is recorded.

**Serve subtypes.** `high_serve`, `low_serve` and `flick_serve` are the classes this
project exists to obtain. The distinguishing evidence is shuttle trajectory height over
the first ~10 frames after contact, which the 31-frame window contains. A reviewer who
cannot see the trajectory must answer `insufficient_evidence`, never guess a subtype.

## 6. Review workflow

- Every sample needs **one** annotation to reach `REVIEWED`.
- A sample reaches `APPROVED` only when a second reviewer agrees, or when a single
  reviewer with `APPROVING_AUTHORITY` scope confirms it.
- Disagreement sends the sample to the clip representation and then to adjudication.
- `uncertain` and `insufficient_evidence` **stay** in those states. They are never
  resolved by majority vote against a reviewer who declined.
- Inter-reviewer agreement is computed per class and reported before any training run.
  A class whose agreement is not established has not been annotated, only labelled.

Only `APPROVED` may set `training_eligible`, and only in conjunction with the licence,
provenance, mapping and window clauses.

## 7. Export workflow

1. Export from Roboflow as a Classification dataset (folder-per-class).
2. Map each exported filename back to `sample_id` — the filename **is** the id.
3. Write the reviewer decision into the manifest as `annotation_status` plus
   `stroke_label`, with reviewer id and timestamp.
4. Re-run `scripts/audit_production_stroke_dataset.py`; the split files regenerate from
   the manifest.
5. **Never** let the Roboflow export become the dataset. It is a decision feed; the
   manifest remains the dataset.

## 8. How 31-frame clips map back to sample ids

```
production_manifest.jsonl
  sample_id ─────────────────────┐
  video_sha256 + contact_frame   │  identity survives the round trip because the
        │                        │  filename carries sample_id and nothing else
        ▼                        │
  render 31 frames ──► <sample_id>.jpg ──► Roboflow ──► export/<class>/<sample_id>.jpg
        ▲                                                         │
        └──────────── write class back onto that sample_id ◄───────┘
```

Because `sample_id` is derived from the video digest and the contact frame, a sample
re-rendered from a re-downloaded video with different bytes gets a **different** id. That
is intended: it surfaces the substitution instead of silently mixing two video versions.

## 9. Preconditions that are not met yet

This plan is executable only once the following hold. None is a Roboflow configuration
issue:

- **Licence.** BFMD is `LICENSE_BLOCKED` for production use, and uploading its frames to a
  third-party annotation service is a redistribution the dataset terms forbid. This must
  be resolved before any BFMD frame is uploaded anywhere.
- **Reviewer scope.** The one registered reviewer holds `serve_subtype_annotation` scope
  only. Annotating the six non-serve classes needs a reviewer with that scope.
- **Class coverage.** `high_serve` and `low_serve` have zero samples with usable media, so
  no batch can be exported for them from the current corpus.
