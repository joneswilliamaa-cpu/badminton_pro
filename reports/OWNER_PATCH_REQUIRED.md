# Owner patches required

## 0. Status on 2026-11-15 (BADMINTON-PRODUCTION-READINESS-003)

**Do not run the `git apply` commands below: the three patches have been dealt with.** They
are kept unchanged in `reports/owner_patches/` as a record. The rest of this document is the
2026-11-13 text, left as it was written.

| Patch | Outcome | Detail |
| --- | --- | --- |
| `01_players_title_escape.patch` | **applied**, by exact string replacement | `FINAL_XSS_REMEDIATION.md` section 3 |
| `02_app_sidebar_filename_escape.patch` | **applied**, by exact string replacement | same |
| `03_pipeline_service_isolated_upload.patch` | **not applied: replaced** by a call to the shared upload lifecycle in the same place | `UPLOAD_ISOLATION_FINAL.md` section 2 |

`git apply` itself was tried for 01 and 02 and undone, because it converted both files from LF
to CRLF line endings (every line changed). Both were restored from byte-exact backups and
edited by string replacement, so the only differences from your versions are the patch lines.

The review entries mentioned above were updated: `html_sink_review.json` no longer lists the
`players.py` sinks, and `tests/test_output_safety.py` passes.

**To undo any of the three:** copy the file back from
`outputs/stroke_classification/rollback/production_readiness_003_20261115/before/`
(`PRODUCTION_READINESS_003_ROLLBACK.md`).

### Section 2 items, where they stand now

| Item | State |
| --- | --- |
| 2.1 Enforce access checks inside `pipeline_service.py` | **still open.** The guard now also covers the name store, the scoreboard store and every download, but all of it is installed by `secure_app.py`. A process started another way has no checks |
| 2.2 Other readers of stored analyses | name store and scoreboard store: **now guarded** (from the guard, without editing your files). Report downloads: **now gated**. Slot documents and derived caches: still indirect |
| 2.3 `contact_stroke_service.py` (hitter evidence) | **no longer needed:** the layer runs after the pinned service, in `views/contact_stroke.result_for`. No re-freeze required |
| 2.3 `src/unified_pipeline.py` stopwatch and failure counter | still open; needs a re-freeze |
| 2.4 `src/doubles_slots/assign.py` (certainty) | **no longer needed in the assigner:** the layer replays the stored assignment. What remains is showing it on your pages (below) |

### New proposals from this round (described, not patched)

| # | File (yours) | Change | Why |
| --- | --- | --- | --- |
| N1 | `streamlit_app/services/event_report_service.py`, `build` | copy `hitter_state` into each event row, and build the per-player table from `hitter_player_id` | the PDF and Markdown report still attribute every contact to the decoder's answer (`HITTER_ATTRIBUTION_PIPELINE_INTEGRATION.md` section 5) |
| N2 | `streamlit_app/services/doubles_slot_service.py`, `slot_rows`; `views/players.py` | add `identity_state` from `doubles_identity_evidence_service.evaluate`; show "identity uncertain from frame N" on the affected cards | the Players page shows all four doubles players with unchanged confidence (`DOUBLES_IDENTITY_PIPELINE_INTEGRATION.md` section 5) |
| N3 | `views/players.py`, the rename form | show "Your role cannot rename players" when the store returns `refused` | a refused rename currently reads "could not be written to disk" |
| N4 | `views/overview.py`, `views/players.py`, `match_report_service.py`, `performance_summary_service.py` | show the experimental label beside distance and speed (`movement_reliability.LABEL`) | those surfaces show a distance with no warning (`MOVEMENT_METRICS_FINAL_STATUS.md` section 4) |
| N5 | `streamlit_app/services/pipeline_service.py`, `store_upload_stream` | pass `content_check=True` | the single-user path does not enforce the container-signature check; an existing test would need a video header in its payload (`UPLOAD_ISOLATION_FINAL.md` section 4) |

### The file with your changes that was edited again

`scripts/contact_stroke_tests.py`: nine more test modules appended to the runner's list (12
added lines, 1 changed line: the closing bracket moved). Nothing of yours was altered. With
last round's eleven, the list now ends with twenty modules from these two rounds. To keep the
file untouched instead, restore it from the backup and run the new modules with pytest.

For the project owner. Date: 2026-11-13.

Five files that need a change hold your uncommitted work, or are hash-pinned. This round did
not edit them (one exception, stated in section 4). Each needed change is written out below.
Three are ready-made patch files in `reports/owner_patches/`, each checked with
`git apply --check` against your current working tree, and each leaving your own changes in
place.

**To apply the three patch files:**

```
git apply reports/owner_patches/01_players_title_escape.patch
git apply reports/owner_patches/02_app_sidebar_filename_escape.patch
git apply reports/owner_patches/03_pipeline_service_isolated_upload.patch
python -X utf8 -m pytest tests/test_output_safety.py tests/test_upload_isolation.py -q
```

After applying 01 and 02, `tests/test_output_safety.py::test_15` will fail and name the
review entries that are now stale. Delete the `players.py` entries and the `status` entry
under `navigation.py` from `evaluation/security/html_sink_review.json`; that is the test
doing its job.

## 1. Ready patches

### 1.1 `streamlit_app/dashboard/views/players.py`, `render` (line 163)

| | |
| --- | --- |
| Your uncommitted changes | yes (file is modified in the working tree) |
| Problem | the player's display name and descriptor go into an `<h1>` unencoded. A display name is typed by a user and stored, so markup in it runs in every later viewer's browser (O10) |
| Change | wrap both in `SAFE.text(...)`, add one import. 5 lines |
| Patch | `01_players_title_escape.patch` |
| Why not applied | the file holds your changes |
| Risk of the patch | none to behaviour: a name with no markup renders the same |

### 1.2 `streamlit_app/dashboard/app.py`, `_sidebar_status` (lines 139-142)

| | |
| --- | --- |
| Your uncommitted changes | yes |
| Problem | the loaded video's file name goes into a single-quoted `title` attribute and into the element text unencoded. A file name containing `'` breaks out of the attribute |
| Change | `SAFE.attr(...)` for the attribute, `SAFE.text(...)` for the text, one import. 5 lines |
| Patch | `02_app_sidebar_filename_escape.patch` |
| Why not applied | the file holds your changes |

### 1.3 `streamlit_app/services/pipeline_service.py`, `store_upload_stream` (line 174)

| | |
| --- | --- |
| Your uncommitted changes | yes |
| Problem | every upload in the process is staged to `.incoming_<pid><ext>`. Streamlit serves all sessions from one process, so simultaneous uploads write into the same file (O9). Measured: with 2, 4 and 8 simultaneous uploads, 0 arrived intact (`evaluation/results/upload_collision.json`) |
| Change | add a random token to the staging file name. 7 lines |
| Patch | `03_pipeline_service_isolated_upload.patch` |
| Why not applied | the file holds your changes |
| What already protects you | the multi-user entry (`streamlit_app/dashboard/secure_app.py`) replaces this function with the isolated staging lifecycle, so a deployment started through it is not affected. The patch makes the single-user path (`run_coach_dashboard.py`) safe as well |

## 2. Changes described, not patched

### 2.1 Enforce access checks inside `pipeline_service.py`

| | |
| --- | --- |
| Now | ownership checks are installed in front of `stored_analyses`, `list_analyses`, `load_analysis`, `frame_records`, the upload functions, `start_analysis`, `running_for`, `stop_analysis` and `cleanup_uploads` by `streamlit_app/security/guard.py`, when the app starts through `secure_app.py` |
| Gap | a process that imports `pipeline_service` without going through `secure_app.py` (the single-user launcher, a script) has no checks. That is intended for a single local operator, but it means enforcement depends on the entry point |
| Proposed | once your changes to `pipeline_service.py` are committed, call `guard.require(...)` and `ownership.can_view(...)` inside those functions and delete the wrapper. `tests/test_access_control.py` then needs no change except `test_24` |
| Also | `load_analysis` is defined twice in that file (O11); the second definition wins. Remove the first when you edit it |

### 2.2 Other readers of stored analyses

These read `outputs/analysis` or a stored result without going through the functions the
guard wraps. In a multi-user deployment each needs an ownership check before it is exposed:

| Reader | Used by |
| --- | --- |
| `streamlit_app/services/match_report_service.py`, `event_report_service.py` (yours, modified) | report downloads, built from an analysis already loaded through the guard: indirectly covered |
| the scoreboard store (`src/scoreboard`), keyed by session id | Points, Film Room, Reports |
| the display-name store (`player_display_service.py`, yours, modified) | every page |
| `streamlit_app/app.py` and `pages/` (the older dashboard, port 8501) | it has no gate at all: keep it local-only |

### 2.3 Hash-pinned files

| File | Needed change | Why it cannot be made here |
| --- | --- | --- |
| `streamlit_app/services/contact_stroke_service.py` | call `src/contact/side_evidence.attribute` and publish `hitter_state` (O1) | fingerprint-pinned; changing it fails the frozen manifest |
| `src/contact/association.py` | none required: the new module reads its outputs | pinned in `outputs/contact_stroke/production_baseline.json` |
| `src/unified_pipeline.py` | reset the stopwatch and failure counter per run (O7, O19) | hash-pinned |

### 2.4 `src/doubles_slots/assign.py` (yours, modified)

Wire `src/doubles_slots/certainty.SlotCertainty` beside the assigner and carry
`identity_state` into the slot view, so the Players page can show "identity uncertain" (O2).
The layer needs no change to the assigner's logic; it reads its return value.

## 3. What was verified about your files

`git diff` for every tracked file that was modified before this round was compared with the
copy taken at the start (`outputs/stroke_classification/rollback/production_hardening_20261112/`):
they are byte-identical, except `scripts/contact_stroke_tests.py` (section 4). The check is in
`reports/PRODUCTION_HARDENING_ROLLBACK.md`.

## 4. The one file with your changes that was edited

`scripts/contact_stroke_tests.py` (the regression runner's module list). Eleven new test
modules were appended to the list so the full regression runs them. The diff against the
backup is 16 added lines and 1 changed line (the closing bracket of the list moved); nothing
of yours was altered. The same was done last round. If you would rather keep that file
untouched, restore it from the backup and run the new modules separately:

```
python -X utf8 -m pytest tests/test_output_safety.py tests/test_upload_isolation.py \
  tests/test_access_control.py tests/test_secure_deployment.py tests/test_canonical_rallies.py \
  tests/test_side_evidence.py tests/test_doubles_slot_certainty.py \
  tests/test_movement_smoothing.py tests/test_player_naming.py \
  tests/test_coach_capabilities.py tests/test_data_readiness.py -q
```
