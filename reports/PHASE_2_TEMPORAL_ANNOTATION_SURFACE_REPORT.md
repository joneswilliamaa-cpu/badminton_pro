# PHASE 2 — local temporal annotation surface

**Status: `PHASE_2_BLOCKED_BY_RIGHTS`**

The annotation system is prepared, the surface decision is implemented, and **a real gap in the
rights gate was found and closed**. Nothing was annotated: **0 videos are `RIGHTS_CLEARED`**.

**Tests: 215 passed, 0 failed** (baseline 212 — +3 additive, and 2 stale-premise assertions
updated, both explained in §9).

---

## 1. Roboflow temporal capability audit

**Roboflow has no temporal / action-recognition annotation primitive.** Established from the
connector's own schemas:

| evidence | finding |
|---|---|
| `projects_create` → `project_type` **enum** | `object-detection`, `single-label-classification`, `multi-label-classification`, `instance-segmentation`, `semantic-segmentation`. All frame-level. An enum, so exhaustive |
| `annotations_save` | **requires `image_id`** — *"ID of the image to annotate."* No frame-range, start/end, timespan or clip parameter |
| `image_upload` | *"Images only."* Jobs populated via `annotation_jobs_images_add(image_ids=[...])` |
| `media_upload` | video lands in the Asset Library *"for analysis with media_analyze"* — automated inference, not human annotation |

Full detail: [roboflow_platform_capability_audit.json](reports/roboflow_platform_capability_audit.json).

## 2. Why Roboflow is not the temporal source of truth

A 31-frame stroke window cannot be the object an annotation attaches to, because on Roboflow an
annotation attaches to one image. That is a platform fact, not a configuration or permissions
problem — no Roboflow project can be configured around it.

**Nothing was misrepresented.** `config/roboflow_annotation_project.json` still records
`project_type: "single-label classification"` — what Roboflow actually offers. No temporal or
action-recognition project was created, and `project.stroke_project_created` is `false`.

A test now pins this against the platform's **real** enum: if `project_type` were ever changed to
an invented temporal type, `test_01` fails. Mutation-tested — setting it to `action-recognition`
was caught.

## 3. Local Streamlit app selected — audited, not assumed

**Authoritative surface:** `streamlit_app/manual_stroke_annotation_app.py`
**Service:** `streamlit_app/services/manual_stroke_annotation_service.py`

No second annotation system was created. The app existed from earlier work and was reused.

| capability | state | evidence |
|---|---|---|
| source video loading | **present** | `cv2.VideoCapture(video_path)`, read-only |
| frame seeking | **present** | `cap.set(CAP_PROP_POS_FRAMES, window_start)` |
| temporal window display | **present** | slider across all 31 frames, plus an "All 31 frames" grid |
| temporal playback | **present** | Play / Pause / Replay at 0.5× / 1× / 2× |
| contact frame marked | **present** | centre frame flagged `**CONTACT FRAME**`, others captioned `±n from contact` |
| 31-frame validation | **present** | `WINDOW_FRAMES = 31`, `PRE/POST = 15/15`; an incomplete decode is refused |
| **no padding** | **present** | *"decoded %d of %d frames; the window is incomplete and was NOT padded"* |
| nine-class selection | **present** | exactly 9, no pre-selected button |
| review states | **present** | `UNCERTAIN`, `NOT_A_STROKE`, `INSUFFICIENT_EVIDENCE` |
| approval workflow | **present** | registered reviewer required; append-only with revisions |
| provenance | **present** | `record_digest` over the sorted record; audit log |
| export | **present** | `export_production()`, re-checks four conditions independently |
| duplicate detection | **present** | `event_key` (physical stroke, non-unique) vs `sample_id` (row) |
| rights gate | **was incomplete — now fixed**, see §6 | |

### Gaps found and reported rather than papered over

- **`session_id` does not exist** in candidate rows (`match_id` does). The app now displays
  `session unavailable` rather than omitting the field, so absence reads as *"this corpus records
  none"* instead of *"there is no session"*.
- **`match_id` was available but not displayed.** Added — Step 5 requires it.
- **Pose / court overlays are not drawn.** A perception record may exist for a video but is not
  indexed per frame in this build, and the app says exactly that:
  `AVAILABLE_BUT_NOT_INDEXED_PER_FRAME`. It does not draw nothing and let the reviewer infer the
  detector found nothing. This remains a limitation, not a fix.

## 4. Nine-class taxonomy

`production_9_class_v1`, **unmodified**:

`smash` · `drop` · `clear` · `drive` · `lift` · `net_shot` · `high_serve` · `flick_serve` ·
`low_serve`

Display 1:1: Smash, Drop, Clear, Drive, Lift, Net Shot, High Serve, Flick Serve, Low Serve.

Refused by name in `FORBIDDEN_LABELS`, with tests: `serve`, `generic_serve`, `Serve`, `block`,
`push`, `press`, `net_kill`, `long_serve`, `short_serve`, `forehand`, `backhand`, `defence`. No
automatic mapping exists for `Serve → subtype`, `Push → Drive`, `Block → Net Shot`,
`Kill → Smash`.

### Two review-state names in the brief were not added

The brief lists `AMBIGUOUS` and `REVIEW_REQUIRED`. Both mean *"a stroke happened, I cannot
confidently name it"* — which is `UNCERTAIN`. They map onto it, and the guide documents the
mapping.

`REVIEW_REQUIRED` would be a pure synonym, and two buttons for one decision split it across two
labels. **`AMBIGUOUS` is worse than a synonym:** it is already a reserved value in this project's
*evidence* vocabulary (`MEASURED` / `MISSING` / `UNAVAILABLE` / `AMBIGUOUS` / `NOT_VALIDATED` in
`src/components/shot_features.py`), where it describes a **measurement** that was weighed and did
not settle. Reusing the token would give it two meanings in one pipeline. Surfaced rather than
silently adopted or silently ignored.

## 5. 31-frame specification

```
frame -15 … frame -1 │ frame 0 = CONTACT │ frame +1 … frame +15      = 31 frames
```

- contact at index 15, centred — not near the centre
- **never padded.** An incomplete decode returns the frames it got plus a reason, and the
  candidate is refused
- contact must lie inside the actually decoded source sequence; a window straying outside the
  video's frame count is rejected before decode

**Canonical representation is a reference to the source video and a frame range** — not a
filmstrip, not a montage, not a contact frame. Recorded in
`config/roboflow_annotation_project.json → canonical_annotation_representation`. The app's
"All 31 frames" grid is a visualisation aid and is not a data format.

Fields carried: `video_id`, `sha256`, `session_id`, `match_id`, `player_id`, `start_frame`,
`contact_frame`, `end_frame`, `fps`, `label`, `annotator`, `annotation_timestamp`,
`annotation_status`, `rights_reference`.

## 6. Rights-gate behaviour — a real gap, found and closed

**The gap.** The queue checked `license_status == "APPROVED"` — **a field written into the
candidate row**. It never consulted `config/stroke_video_rights_registry.json`. A row asserting
`license_status: APPROVED` would have been admitted regardless of `final_rights_status`.

**It was latent, not live.** Of 75,799 manifest rows, 0 carry `APPROVED`
(16,751 `LICENSE_BLOCKED`, 57,141 `REVIEW_REQUIRED`, 1,907 `LICENSE_UNKNOWN`), so nothing was
ever wrongly admitted. But a candidate builder writing that value, or one hand-edit, would have
opened it. The queue for the authoritative surface has to enforce the authoritative gate.

**The fix.** `load_candidates()` now resolves each row's `video_sha256` against the registry and
requires `final_rights_status == RIGHTS_CLEARED`. Both checks apply — the row field **and** the
registry. `export_production()` re-checks independently, so an approval cannot survive a
withdrawn clearance.

It **strictly tightens** the gate: nothing previously admitted becomes admitted.

| case | result |
|---|---|
| row claims `APPROVED`, registry says `LICENSE_BLOCKED` | **refused** — `final_rights_status=LICENSE_BLOCKED` |
| digest in no registry | **refused** — *"video_sha256 not in the rights registry"*. Absence is not clearance |
| registry file missing entirely | **refused** — fails closed |
| registry says `RIGHTS_CLEARED` | **admitted** — proves the gate can open |
| clearance withdrawn after approval | **not exported** |

The 19 distinct digests in the manifest are **not** any of the 5 audited videos — they are
BFMD-derived and sit outside the rights registry entirely, so all 75,799 rows now refuse on
*"not in the rights registry"* as well as on `license_status`.

**Live queue: 0 admitted of 75,799**, with recorded reasons. `test_23` asserts the queue is empty
*and that the reason is rights* — an empty queue with no reason is the vacuous case.

## 7. V3 rights blocker

`video_3_ashith_amrutha` — `ace52375cd244908…` — remains **`NEEDS_HUMAN_RIGHTS_REVIEW`**. The
gate was not modified to clear it. Five values are still required, and none was invented:

| # | required | current |
|---|---|---|
| 1 | recording owner | **not established** |
| 2 | commercial ML training permission | `UNKNOWN` |
| 3 | commercial deployment permission | `UNKNOWN` |
| 4 | third-party annotation / derived-clip permission | `UNKNOWN` |
| 5 | written participant consent | **`NO`** |

Participant consent stays **`NO`**. It was not changed, and no evidence was fabricated.

`config/footage_rights_declaration.json`: `declarations` is `[]`, `declaration_state` is `EMPTY`.
The operator's three use-authorizations are recorded under `operator_use_authorizations` and
grant none of the five — `build()` raises if an authorization ever changes a rights verdict.

V3 is closest to clearable: nothing establishes it as third-party, and a complete declaration
takes it to 5/5 eligible. That is verified by an accepting-path test on a hypothetical held in
memory; the real file is never written.

## 8. Roboflow supplementary role

**Connector stays connected. Not removed.**

| | |
|---|---|
| may be used for | player, racket, shuttle, court detection; frame-level supplementary annotation |
| may never be | the authoritative source of the 31-frame production stroke labels |
| subject to the rights gate | **yes** — supplementary frame-level use needs `final_rights_status == RIGHTS_CLEARED` for the source video, exactly as temporal annotation does |
| stroke project created | **no** |
| workspace | `joness-workspace-eyaow` — 11 projects, 5 badminton, all perception (person/shuttle/racket/court). None holds a stroke class |
| writes this session | **none.** `projects_list` read-only; 0 projects created or modified, 0 uploads, 0 credits spent |

## 9. Tests

| suite | result | Δ |
|---|---|---|
| `tests/test_footage_rights_gate.py` | **93 passed, 0 failed** | — |
| `tests/test_roboflow_annotation_batch.py` | **24 passed, 0 failed** | 1 assertion updated |
| `tests/test_manual_annotation.py` | **23 passed, 0 failed** | **+3**, 1 fixture updated |
| `tests/test_production_dataset.py` | **20 passed, 0 failed** | — |
| `tests/test_temporal_stroke_classifier.py` | **35 passed, 0 failed** | — |
| `tests/test_serve_annotation_gate.py` | **20 passed, 0 failed** | — |
| **total** | **215 passed, 0 failed** | baseline 212 |

### The three new tests

- `test_21` — the queue consults the **registry**, not a row field. Drives all five cases in §6.
- `test_22` — export re-checks the registry independently; a withdrawn clearance un-exports an
  already-approved annotation.
- `test_23` — the live queue is empty **and** the reason is rights.

### The two changed assertions, and why neither is a weakening

**`test_manual_annotation` Sandbox fixture.** After the §6 fix, 9 tests failed because their
fixtures use a synthetic digest `"a"*64`, which the registry correctly does not clear. The
**fixture** was fixed, not the check: `Sandbox` now supplies a temp registry clearing that one
fabricated digest, making each test's rights context explicit. Loosening the gate to accept
unknown digests would have been the wrong repair. `test_12` and `test_20` still drive refusal and
admission within themselves, so the gate remains checked both ways.

**`test_roboflow_annotation_batch::test_01`.** It asserted `annotation_happens_in == "ROBOFLOW"` —
which encoded a **decision**, and the operator reversed that decision. It now asserts the new
invariants and is **stronger**: no stroke project created, Roboflow supplementary, connector still
connected, and `project_type` must be one Roboflow actually offers.

> A note on that last check. It first grepped the config prose for phrases like
> `"action-recognition project"` — and failed, because the config legitimately contains the
> *negated* form (*"no temporal or action-recognition project was created"*). A substring scan
> matches a denial as readily as a claim. This is the same self-reference trap that made `laya`
> match `playable` and `BWF` match H.264 noise earlier in this project. Replaced with a check
> against Roboflow's real `project_type` enum, which is what would actually catch an invented
> temporal type. Mutation-tested: setting `project_type` to `action-recognition` is caught.

## 10. Current production status

| | |
|---|---|
| rights-cleared videos | **0** |
| annotation queue | **0 admitted** of 75,799 rows |
| temporal candidates annotated | **0** |
| approved / rejected / uncertain | **0 / 0 / 0** |
| serve subtype coverage | High Serve **0** · Flick Serve **0** · Low Serve **0** |
| production manifest | **not built** — Phase 4 |
| model training | **not started** |

`0` means *no annotation was opened*, not *annotation ran and found nothing*.

### Not done, deliberately

Annotation (Steps 5–8 runtime) — 0 cleared videos · export (Step 9) — nothing approved ·
production dataset builder (Step 10) — nothing to build from · training — `src/stroke/model.py`
untouched, no new classifier, no synthetic labels, no BFMD, no blocked checkpoint, no 12→9
conversion.

### The single thing that unblocks this

One video with all five values in §7 satisfied. The moment one is `RIGHTS_CLEARED`, the queue
admits it, the app opens on a 31-frame window, and status becomes
`PHASE_2_READY_FOR_TEMPORAL_ANNOTATION`. Everything downstream of that is built and tested.

Participant consent is the value that cannot be resolved by choosing a different file — likeness
rights are not conveyed by a copyright licence, so consent is required for footage the project
records itself exactly as much as for footage it obtains.
