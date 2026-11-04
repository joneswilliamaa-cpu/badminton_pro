# PHASE 2 — temporal stroke annotation progress

**Status: `PHASE_2_BLOCKED`** — specifically `PHASE_2_BLOCKED_BY_RIGHTS`.

**0 videos are `RIGHTS_CLEARED`**, so per Step 3 this phase stopped before the queue opened. No
annotation was performed, no label was assigned, no frame was decoded, no model was trained.

**Tests: 218 passed, 0 failed.**

---

## A correction to the brief's premise

The brief's header records `PHASE_2 = READY_FOR_TEMPORAL_ANNOTATION`. That is **not** the current
state, and the brief's own Step 3 is what establishes it:

> *"If zero videos are actually RIGHTS_CLEARED: STOP and report: PHASE_2_BLOCKED_BY_RIGHTS"*

The eligibility check was run without override and returned **0 eligible**. The header also gives
the test baseline as 212; it was **215** at the start of this phase, because 3 tests were added
when the registry gate was closed in the previous one.

## 1. Videos eligible

**0.**

| video_id | sha256 (16) | final_rights_status | duration | fps | resolution | eligible |
|---|---|---|---|---|---|---|
| `video_1_kff_singapore` | `c3b748e38dc38936…` | **`LICENSE_BLOCKED`** | 1313.3 s | 30.0014 | 1920×1080 | **No** |
| `video_2_yonex_us_open` | `ca977719a32e772c…` | **`LICENSE_BLOCKED`** | 1299.9 s | 30.0004 | 1920×1080 | **No** |
| `video_3_ashith_amrutha` | `ace52375cd244908…` | `NEEDS_HUMAN_RIGHTS_REVIEW` | 1330.7 s | 30.0 | 1280×720 | **No** |
| `video_4_akshan_shetty` | `f274affa4d4f35b1…` | `NEEDS_HUMAN_RIGHTS_REVIEW` | 1292.2 s | 30.0 | 1280×720 | **No** |
| `video_5_videoplayback` | `5232bc4eab7a7d09…` | `NEEDS_HUMAN_RIGHTS_REVIEW` | 2832.7 s | 30.0 | 1920×1080 | **No** |

**Rights declaration reference:** `config/footage_rights_declaration.json` —
`declarations: []`, `declaration_state: EMPTY`. Three operator use-authorizations are recorded
under `operator_use_authorizations`; they grant none of the five gate criteria.

**Match / session metadata:** candidate rows carry `match_id` but **no `session_id`** — recorded
as `UNAVAILABLE`, never invented. Every video is 30 fps, which satisfies the production
requirement; none is blocked on a technical property. The block is entirely rights.

## 2. Annotation counts

| | |
|---|---|
| videos annotated | **0** |
| total candidates in queue | **0 admitted** of 75,799 rows |
| approved events | **0** |
| rejected events | **0** |
| review-required events | **0** |
| duplicate count | **0** |
| rights-gate rejections | **75,799** |

Every count is `0` because *no annotation was opened* — not because annotation ran and found
nothing.

### Rights-gate rejection reasons

| reason | rows |
|---|---|
| `video_sha256` not in the rights registry | **75,799** |
| `temporal_window_not_constructible` | 59,048 |
| `no video_sha256` | 59,048 |
| `license_status=REVIEW_REQUIRED` | 57,141 |
| `license_status=LICENSE_BLOCKED` | 16,751 |
| `no contact_frame` | 4,785 |
| `license_status=LICENSE_UNKNOWN` | 1,907 |

A row can fail several ways, so these overlap. The universal one is the first: all 75,799 rows
carry digests absent from the rights registry — they are BFMD-derived and are not any of the five
audited videos.

## 3. Per-class counts

| class | candidate | approved | rejected | review_required |
|---|---|---|---|---|
| Smash | 0 | 0 | 0 | 0 |
| Drop | 0 | 0 | 0 | 0 |
| Clear | 0 | 0 | 0 | 0 |
| Drive | 0 | 0 | 0 | 0 |
| Lift | 0 | 0 | 0 | 0 |
| Net Shot | 0 | 0 | 0 | 0 |
| **High Serve** | **0** | **0** | 0 | 0 |
| **Flick Serve** | **0** | **0** | 0 | 0 |
| **Low Serve** | **0** | **0** | 0 | 0 |

**No class coverage is claimed.** 0 of 9 classes have an approved annotation.

## 4. Two defects found and fixed in the annotation path

Step 3 stopped the annotation itself, but Steps 9 and 10 could be verified against the code. Both
turned out to be unenforced, and both are now fixed.

### 4a. The 31-frame window arithmetic was never checked

Step 9 requires `span == 31`, `contact − start == 15`, `end − contact == 15`, `start >= 0`,
`end < total_frame_count`. **None of the five was enforced.** The queue only checked a
`window_frames` field and a `temporal_window_constructible` flag.

Demonstrated: a candidate with `contact_frame=100, window_start=80, window_end=120` — **41 frames
with contact at index 20** — was admitted, annotated, and the resulting record claimed
`window_frames: 31`.

That last part is the serious half. `window_frames` was **stamped with the constant** rather than
measured, so the record asserted a window length it did not have. A provenance record that states
a false measurement is worse than one that omits it.

**Fixed.** `window_problems()` checks all five relations; the queue refuses on any of them, and
`record_annotation()` re-checks and raises — so a candidate that bypasses the queue cannot become
a record either. `window_frames` is now **measured** as `end - start + 1`.

| case | admitted |
|---|---|
| valid 31 frames, contact centred | **yes** — the gate opens |
| 41 frames | no — *"window spans 41 frames, not 31"* |
| 21 frames | no — *"window spans 21 frames, not 31"* |
| contact off centre by 1 | no — *"contact_frame − window_start = 14, not 15"* |
| negative start | no — *"frames would have to be invented"* |
| end past the frame count | no — *"at or past the video's 10000 frames"* |

### 4b. `session_id` and `rights_reference` were absent from every record

Step 10 requires both. Neither existed. `license_status_at_annotation` was carried, but that is
the candidate row's field — not a reference to the rights verdict that admitted it, so the
provenance chain **video → sha256 → rights declaration → annotation** had no link at the
annotation step.

**Fixed.** Records now carry:

- `session_id` — the candidate's value, or `UNAVAILABLE`. Not invented, not dropped.
- `rights_reference` — `{registry, declaration, video_sha256, final_rights_status_at_annotation}`,
  **resolved from the registry at annotation time** rather than copied from the row. A row
  claiming `APPROVED` while the registry says `LICENSE_BLOCKED` produces a record saying
  `LICENSE_BLOCKED`; an unknown digest produces `UNAVAILABLE`.

`schema_version` is `stroke_annotation/2`, since the record shape changed.

One incidental bug fixed while doing this: `os.path.relpath` **raises** across Windows drive
letters, so a registry under `%TEMP%` on `C:` with the repo on `E:` crashed annotation outright.
A provenance field must not be the thing that fails.

## 5. Annotation QC results

| check | result |
|---|---|
| schema validation | **PASS** — 18 required fields present on a recorded annotation |
| rights validation | **PASS** — driven both ways; unknown digest, blocked digest and missing registry all refuse; a cleared digest admits |
| temporal-window validation | **PASS** — all five Step 9 relations, 6 cases |
| duplicate validation | **PASS** — `event_key` / `sample_id` / `record_digest` intact |
| label validation | **PASS** — 9 accepted, 11 forbidden labels refused |
| provenance validation | **PASS** — `session_id` and `rights_reference` now present |

These ran against synthetic candidates in a sandbox, because there is no real cleared footage.
That is stated rather than implied: **QC verifies the machinery, not a dataset.**

## 6. Test results

| suite | result | Δ |
|---|---|---|
| `tests/test_footage_rights_gate.py` | **93 passed, 0 failed** | — |
| `tests/test_roboflow_annotation_batch.py` | **24 passed, 0 failed** | — |
| `tests/test_manual_annotation.py` | **26 passed, 0 failed** | **+3** |
| `tests/test_production_dataset.py` | **20 passed, 0 failed** | — |
| `tests/test_temporal_stroke_classifier.py` | **35 passed, 0 failed** | — |
| `tests/test_serve_annotation_gate.py` | **20 passed, 0 failed** | — |
| **total** | **218 passed, 0 failed** | from 215 |

**No test was weakened.** The three additions are:

- `test_24` — the window arithmetic, all five relations, refused at intake **and** at record
  time, plus the accepting path
- `test_25` — Step 10's field list; `session_id == UNAVAILABLE`; `rights_reference` resolved from
  the registry rather than copied
- `test_26` — a cross-drive registry path must not crash a provenance field

## 7. Constraints observed

| instruction | state |
|---|---|
| do not redesign the annotation system | reused; no second app |
| do not create a Roboflow temporal project | none created — `stroke_project_created: false` |
| do not use contact-frame-only annotation | window is 31 frames, enforced both ways |
| **do not modify the rights gate** | **not modified.** Window validation was added *alongside* it; no rights check was loosened, and the gate is strictly tighter than before |
| do not modify the frozen taxonomy | `production_9_class_v1`, 9 classes, unchanged |
| do not train | not started |
| no `AMBIGUOUS` production class | not added — it remains reserved in the evidence vocabulary. `AMBIGUOUS` and `REVIEW_REQUIRED` both map to `UNCERTAIN`, documented in the guide |
| do not artificially balance | nothing annotated, so nothing balanced |
| no manual manifest construction | none built |

## 8. Phase completion condition

| | criterion | state |
|---|---|---|
| ☐ | all rights-cleared videos processed or marked exhausted | **0 cleared — nothing to process** |
| — | every accepted sample has a valid 31-frame window | 0 samples; validation built and tested |
| — | every accepted sample has one of nine labels | 0 samples; enforcement built and tested |
| — | serve samples subtype-resolved | 0 serves |
| — | human approval recorded | 0 approvals |
| ☑ | rights provenance preserved | `rights_reference` added this phase |
| ☑ | duplicate detection passes | `event_key` / `sample_id` / `record_digest` |
| ☑ | annotation QC passes | §5 |
| — | export succeeds | nothing to export |
| ☑ | tests pass | 218 / 0 |

**Phase 2 is not complete**, and the reason is a single unmet input.

## 9. What unblocks this

One video with all five values satisfied. For `video_3_ashith_amrutha` — the closest, since
nothing establishes it as third-party:

1. recording owner — **not established**
2. commercial ML training permission — `UNKNOWN`
3. commercial deployment permission — `UNKNOWN`
4. third-party annotation / derived-clip permission — `UNKNOWN`
5. written participant consent — **`NO`**

Participant consent remains **`NO`** and was not changed. It is the one value that cannot be
resolved by choosing a different file: likeness rights are not conveyed by a copyright licence,
so consent is required for footage the project records itself exactly as much as for footage it
obtains.

The moment one video is `RIGHTS_CLEARED`, the queue admits it, the app opens on a validated
31-frame window, and this becomes `PHASE_2_READY_FOR_TEMPORAL_ANNOTATION`. Nothing downstream is
waiting on code.

**Next phase remains PHASE 4 — generate approved production manifest.** Not started; it has no
approved annotations to consume.
