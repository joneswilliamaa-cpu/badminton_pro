# PHASE 2 — Roboflow production annotation workflow

**Status: `PHASE_2_BLOCKED`**

Two independent stop conditions are met, and a third on project confirmation:

1. **`rights-cleared video count is zero`** — 0 of 5 candidates satisfy the production gate
2. **`project does not support temporal/action annotation`** — Roboflow has no such project type
3. **`ROBOFLOW_PROJECT_NOT_CONFIRMED`** — no production stroke project exists in the workspace

Nothing was uploaded. No project was created, forked or modified. No annotation was performed. No
training was started. No frame was decoded from any candidate. 0 Roboflow credits were spent.

The second finding is the new one, and it matters more than the first: **it would block Phase 2
even if every video were cleared tomorrow.** Better discovered now than after clearing rights.

---

## 1. Roboflow connection status

**`AUTHORIZED_AND_CONNECTED`.** The connector blocker recorded in the previous Phase 2 report is
resolved. Read access confirmed by listing projects.

Only one call was made against the account — `projects_list`, read-only. `media_analyze` and
`agent_chat` each cost workspace credits and neither was called.

## 2. Workspace and projects

**Workspace:** `joness-workspace-eyaow` — 11 projects.

| type | count |
|---|---|
| object-detection | 6 |
| classification | 2 |
| instance-segmentation | 1 |
| keypoint-detection | 1 |

Badminton projects present:

| project | type | classes |
|---|---|---|
| Badminton Detection | object-detection | person, Shuttle, racket |
| badminton | object-detection | shuttle, racket, person |
| Court | keypoint-detection | court |
| shuttlecockDataset | object-detection | `0`, shuttle, person, racket |
| Lin Dan vs Viktor 1 | object-detection | shuttlecock, scoreboard, racket, court, player |

**All five are the perception layer** — person, racket, shuttle and court detection. **None is a
stroke-classification project, and none contains any of the nine production stroke classes.**

**`ROBOFLOW_PROJECT_NOT_CONFIRMED`.** No project was created: the brief directs to stop and report
rather than upload to an arbitrary project, and creating one would be premature while §3 below
stands.

## 3. Project type — the requirement cannot be met on this platform

Step 2 requires video / action-recognition annotation with temporal segments, and forbids ordinary
image classification, object detection or segmentation as the **primary** stroke annotation
mechanism.

**Roboflow offers no temporal annotation primitive.** Established from three of the connector's
own schemas, not from documentation or assumption:

| evidence | what it shows |
|---|---|
| `projects_create` → `project_type` **enum** | the complete creatable set is `object-detection`, `single-label-classification`, `multi-label-classification`, `instance-segmentation`, `semantic-segmentation`. Every one is frame-level. It is an enum, so it is exhaustive |
| `annotations_save` → **required** `image_id` | *"ID of the image to annotate."* An annotation attaches to exactly one image. No frame-range, start/end-frame, timespan or clip parameter exists |
| `image_upload` → description | *"Images only."* Job assignment is `annotation_jobs_images_add(image_ids=[...])`. The ingestion and assignment path is image-keyed end to end |
| `media_upload` → description | video uploads land in the Asset Library *"for analysis with media_analyze"*, a credit-costing vision-model call. That is automated inference, not human temporal annotation — and using it for labels would breach Step 9 |

Step 2 allowed that Roboflow might name temporal annotation differently. The enum was checked for
any alias; **there is none.** No option was rejected for its name alone, and no unsupported
feature was invented, assumed or simulated.

**This is not a configuration, permissions or workspace problem.** No Roboflow project can be
configured to hold a 31-frame window as its annotated unit, because the platform has no such unit.

Full evidence: [roboflow_platform_capability_audit.json](reports/roboflow_platform_capability_audit.json).

### A contradiction in the existing config, surfaced rather than reconciled

`config/roboflow_annotation_project.json` declares `project_type: "single-label classification"` —
which this brief forbids as the primary mechanism.

The earlier config was not wrong about Roboflow. It had already selected the nearest frame-level
approximation available, because a temporal type does not exist. **The contradiction is between
the brief and the platform, not between the brief and the config.** The config was left
unmodified: editing it to say "action recognition" would misrepresent what Roboflow can do.

### Options that do exist — for the operator to choose, not for me to adopt

| option | preserves the 31-frame window | verdict |
|---|---|---|
| classification on the **contact frame only** | **No** | **Rejected.** The brief forbids single-frame labelling, and the objection is substantive: smash and clear are near-identical at contact. This is how `lift` came to score 1.000 on a high serve |
| classification where each image is a **31-frame filmstrip / grid montage** | visually yes, structurally no | **Possible, a departure.** The annotator would see all 31 frames, so the human decision would be genuinely temporal — but Roboflow would hold one image with one label, and frame order would be a montage convention rather than data. Provenance would survive: the filename is already the `sample_id`, with a JSON sidecar |
| keep temporal annotation in the **local Streamlit app that already exists** | **Yes** | **Possible, a departure.** `streamlit_app/manual_stroke_annotation_app.py` already shows a 31-frame window with frame-by-frame scrubbing and 9-class assignment — exactly the required unit. It conflicts with the earlier instruction that annotation must happen in Roboflow, so it is a decision to take explicitly rather than by drift |

I implemented none of these. Each departs from an instruction in force, and which instruction
yields is the operator's call.

## 4. Nine-class taxonomy verification

**Cannot be verified in Roboflow — no project exists to verify.** Not skipped: there is nothing to
inspect.

Verified locally instead. `config/stroke_taxonomy.dataset.json`, `taxonomy_version
production_9_class_v1`, **unmodified**:

`smash` · `drop` · `clear` · `drive` · `lift` · `net_shot` · `high_serve` · `flick_serve` ·
`low_serve`

Display map is 1:1 and frozen: Smash, Drop, Clear, Drive, Lift, Net Shot, High Serve, Flick Serve,
Low Serve.

Refused by name, in code, with a test grepping for each: **Block, Net Kill, Push, Kill, Press,
generic Serve, Unlabeled, Unknown**, plus the reference dataset's `Service`, `BackHand`,
`ForeHand`, `ReadyPosition`, `playing-Forhand`. No mapping exists for `Serve → any subtype`,
`Push → Drive`, `Block → Net Shot` or `Kill → Smash`.

Review states `UNCERTAIN` / `NOT_A_STROKE` / `INSUFFICIENT_EVIDENCE` carry `label = null`, are
excluded from training, and are not a tenth class.

## 5–8. Videos considered, digests, rights status

Every path resolved by **sha256 of its actual bytes**, via
`python scripts/resolve_stroke_video_rights.py --resolve "<path>"`.

| video | sha256 (16) | op. auth | documentary status | final status | training | deploy | consent | 3rd-party upload | **uploaded** |
|---|---|---|---|---|---|---|---|---|---|
| `video_1_kff_singapore` | `c3b748e38dc38936…` | YES | **`LICENSE_BLOCKED`** | **`LICENSE_BLOCKED`** | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_2_yonex_us_open` | `ca977719a32e772c…` | — | **`LICENSE_BLOCKED`** | **`LICENSE_BLOCKED`** | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_3_ashith_amrutha` | `ace52375cd244908…` | YES | `NEEDS_HUMAN_RIGHTS_REVIEW` | `NEEDS_HUMAN_RIGHTS_REVIEW` | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_4_akshan_shetty` | `f274affa4d4f35b1…` | — | `NEEDS_HUMAN_RIGHTS_REVIEW` | `NEEDS_HUMAN_RIGHTS_REVIEW` | ✗ | ✗ | ✗ | ✗ | **No** |
| `video_5_videoplayback` | `5232bc4eab7a7d09…` | YES | `NEEDS_HUMAN_RIGHTS_REVIEW` | `NEEDS_HUMAN_RIGHTS_REVIEW` | ✗ | ✗ | ✗ | ✗ | **No** |

**`RIGHTS_CLEARED`: 0. Videos uploaded: 0. Videos rejected: 5. Upload asset IDs: none.**

**0 of 5 gate criteria satisfied by any video.** The gate was not weakened, bypassed or modified.

The three operator-authorized files carry `operator_use_authorized: true` beside — never merged
into — their findings. `authorization_changed_the_status: false` on all five. `build()` raises
rather than writing the registry if that invariant is ever broken; mutation-tested two ways, both
caught.

**The 0 is a real refusal, not a checker stuck on false.** Injecting a complete hypothetical
declaration for V3 takes it to **5/5 eligible** while the others stay at 0, and withholding any
single criterion drops it back. Run in memory; `config/footage_rights_declaration.json` is never
written by the test, and a final assertion confirms `declarations` is still `[]`.

## 9–11. Upload provenance

Not applicable — nothing was uploaded. The provenance chain the workflow will record when a video
clears:

```
original video → sha256 → rights declaration → Roboflow asset → annotations → production manifest
```

## 12. Annotation status

| | |
|---|---|
| temporal candidates queued | **0** |
| manually approved | **0** |
| rejected | **0** |
| uncertain | **0** |

`0` here means *no annotation was opened*, not *annotation ran and found nothing*. The distinction
is why these are reported as counts against a queue of 0 rather than as rates.

## 13. Serve subtype coverage

| class | approved samples |
|---|---|
| High Serve | **0** |
| Flick Serve | **0** |
| Low Serve | **0** |

All three remain at 0, unchanged. No rights-viable source in this project contains them, which is
the finding recorded in earlier phases and not altered here.

## 14. Documentation produced

The parts of this phase that are **not** blocked were completed in full:

- **[STROKE_ANNOTATION_GUIDE.md](docs/STROKE_ANNOTATION_GUIDE.md)** — the human annotator guide
  (Steps 6–10, 13). Per-class discriminators; the nine temporal cues; the errors that actually
  occur; the 31-frame specification with contact fixed at index 15 and no padding; the three
  review states; manual-only policy; the 10-point QC checklist; duplicate rules via
  `event_key` vs `sample_id`; the export schema.
  - The orientation thresholds are taken from `config/stroke_decision_rules.json` and are labelled
    `NOT_CALIBRATED`, as that file records. Annotators are told to label what they see and flag a
    disagreement, rather than to satisfy a band.
  - **Lift vs High Serve** is given its own treatment, because the measured 1.000 collision makes
    it the one pair a guide cannot leave implicit. The separator documented is rally context.
- **[roboflow_platform_capability_audit.json](reports/roboflow_platform_capability_audit.json)** —
  the §3 evidence, with each schema quoted.

## 15. Steps deliberately not performed

| step | why |
|---|---|
| 5 — upload a cleared video | 0 videos cleared |
| 11 — `production_manifest.jsonl` | explicitly Phase 4; not created |
| 12 — training | not started. `src/stroke/model.py` untouched, no new classifier, no synthetic labels, no BFMD, no blocked checkpoint, no 12→9 conversion, no model selection |
| 14 — local ingestion | nothing exported to ingest |

## 16. Test results

| suite | result |
|---|---|
| `tests/test_footage_rights_gate.py` | **93 passed, 0 failed** |
| `tests/test_roboflow_annotation_batch.py` | **24 passed, 0 failed** |
| `tests/test_manual_annotation.py` | **20 passed, 0 failed** |
| `tests/test_production_dataset.py` | **20 passed, 0 failed** |
| `tests/test_temporal_stroke_classifier.py` | **35 passed, 0 failed** |
| `tests/test_serve_annotation_gate.py` | **20 passed, 0 failed** |
| **total** | **212 passed, 0 failed** |

Matches the 212 / 0 baseline exactly. **No test was weakened, modified or deleted in this phase.**

## 17. Success condition

| | criterion | state |
|---|---|---|
| ☑ | Roboflow connection verified | `AUTHORIZED_AND_CONNECTED` |
| ☐ | correct production project verified | **`ROBOFLOW_PROJECT_NOT_CONFIRMED`** — none exists |
| ☐ | temporal / action workflow verified | **platform has no temporal annotation type** |
| ☑ | exactly 9 production classes configured | locally, `production_9_class_v1`, unmodified |
| ☐ | ≥1 rights-cleared video uploaded | **0 cleared, 0 uploaded** |
| ☑ | sha256 provenance preserved | every candidate resolved on bytes |
| — | upload provenance recorded | nothing uploaded |
| ☑ | manual annotation workflow ready | guide written; local 31-frame app exists and is idle |
| ☑ | 31-frame temporal specification documented | §4 of the guide |
| ☑ | serve subtype rules documented | §3 of the guide |
| ☑ | no blocked video uploaded | 0 uploads of any kind |
| ☑ | no model training started | confirmed |
| ☑ | tests pass | 212 / 0 |

**Phase 2 is not complete.** Three criteria fail, and none can be satisfied by further work on my
side.

## 18. Remaining blockers

1. **0 rights-cleared videos.** Binding. `video_3_ashith_amrutha` is closest — nothing establishes
   it as third-party, and the hypothetical shows it reaching 5/5 the moment a complete declaration
   exists. It needs five answers: who owns the recording, whether commercial training is permitted,
   whether commercial deployment is permitted, whether derived clips may go to a third-party
   annotation service, and whether the identifiable players consented in writing.
2. **Participant consent is answered "no"** (2026-09-26). Not a property of any file — likeness
   rights are not conveyed by a copyright licence, so consent is required for footage the project
   records itself exactly as much as for footage it obtains.
3. **Roboflow cannot host temporal annotation.** Needs an operator decision between the three
   options in §3. This blocker is independent of rights and would survive clearing every video.
4. **No production Roboflow project exists**, and creating one is premature until §3 is decided —
   the project type chosen depends on which option is taken.
5. **No reviewer holds rights authority.** The one ACTIVE reviewer is a
   `BADMINTON_DOMAIN_REVIEWER` scoped to `serve_subtype_annotation`; that is not rights authority,
   so every registry record carries `reviewer: null`.

## 19. What nothing here touched

`config/footage_rights_declaration.json` — `declarations` still `[]`, `declaration_state` still
`EMPTY` · V1/V2 `LICENSE_BLOCKED` findings · the frozen taxonomy · `src/stroke/model.py` and
`feature_builder.py` · `streamlit_app/services/stroke_annotation_service.py` (the 7-class
contract) · `outputs/stroke_models/BFMD_*.pt` · `outputs/analysis/` · the Roboflow workspace.
