# Phase 0 audit: what the annotation app was built against

**Report version:** 1 (2026-10-15). Read-only inspection, done before any file of the app was written.

**Result: the protected-file boundary and the rights gate were both identified, so implementation went ahead.** The app lives in its own top-level folder, `four_player_annotation/`, and changes no existing file.

## 1. Repository state at the start

| check | result |
|---|---|
| regression running | no |
| current regression record | `fourplayer9_RUN_20261013T065351` (66 of 66 modules, 3,060 passed, 4 pre-existing failures); live record hash unchanged |
| git | HEAD `bb4363a`; 590 entries in `git status`, unchanged since round 10 |
| protected files | 59, compared with the round-10 capture: 0 changed (`protected_round11_before.json`) |
| release / rollout / training | `INTEGRATED_DISABLED` / `LEGACY_ALL_OFF` / `TRAINING_BLOCKED` (0 of 8 gates) |
| switches | four-player adapter, doubles classification, BST, nine-class stroke path: all `enabled: false` |
| project instructions | none (no `CLAUDE.md`); conventions taken from the code and earlier rounds |

**Protected-file list and capture tool:** `scripts/dashboard_wiring_protection.py` (59 files: the served classifier and its feature code, the checkpoint, the contact service, frozen manifests and evaluation records). **Rollback convention:** `outputs/stroke_classification/rollback/<round>/SNAPSHOT.json`. **State records:** `scripts/stroke_readiness_baseline.py`. **Regression command:** `python -X utf8 scripts/contact_stroke_tests.py run`.

## 2. The rights gate (reused, not rebuilt)

| piece | file | role |
|---|---|---|
| per-video gate | `src/stroke_temporal/data_readiness.py` → `validate_candidate(candidate, load_context())` | decides PASS / BLOCKED / FAIL for a set of intended uses (`annotation`, `training`, …) |
| rights decisions | `src/stroke_temporal/rights_review.py`, log `config/footage_rights_review_ledger.jsonl` | a `RIGHTS_CLEARED` decision for these exact bytes, naming the permitted uses |
| declarations | `config/footage_rights_declaration.json`, `config/first_party_recording_consent.json` | rights basis and participant consent |
| documentary findings | `config/stroke_video_rights_registry.json` | `LICENSE_BLOCKED` follows the bytes and is never lifted by a review |
| people | `config/reviewer_registry.json` (identity) + `config/stroke_permission_ledger.jsonl` (the only source of permissions), via `src/stroke_temporal/governance.py` | `STROKE_ANNOTATE_PASS_1`, `STROKE_ANNOTATE_PASS_2`, `STROKE_ADJUDICATE` |
| annotation contract | `config/stroke_annotation_contract.proposed.json` + approvals log | the gate requires an approved contract for annotation |

**Today, with the real records:** 0 rights declarations, no rights-review log, no permission ledger, an unapproved contract, one registered reviewer with no permission. **Every real video is refused for annotation.**

**How candidates are built elsewhere** (`scripts/stroke_data_readiness.py`): from the project's own records, with every field the records cannot know (session, reviewers, near-duplicate check) left empty so it blocks. An owner-supplied candidate list (`--manifest`) is the only other source. The app follows the same rule.

## 3. Taxonomy

- No owner-approved doubles taxonomy exists. The project's readiness pipeline looks for one at `config/doubles_stroke_taxonomy.json` and checks it with `src/stroke_doubles/training_readiness.taxonomy_problems`; the file is absent.
- The nine-class production taxonomy exists but its contract is `PROPOSED_NOT_APPROVED`, and it is a singles taxonomy.
- **The app therefore runs on a draft taxonomy marked `DRAFT_NOT_APPROVED`, and refuses training-ready export.**

## 4. Inputs actually found

**Videos:** operator uploads (`outputs/uploads/`) and the files named by each analysis summary. Identity = sha256 of the file's bytes, the key every rights record uses.

**AI outputs:** `outputs/analysis/<session>.json` (summary: `session_id`, `video` path, `frames`, `jsonl`) plus `<session>.jsonl`, one record per frame:

| field | form |
|---|---|
| `frame_index` | int, 0-based, contiguous |
| `timestamp_seconds` | frame index / fps (not container timestamps) |
| `players[]` | `local_track_id` (int), `bbox` [x1, y1, x2, y2] px, `confidence`, `provenance` (`detected` / `recovered` / `predicted`), `pose` {`status`, `keypoints`: 17 × {`x`, `y`, `confidence`}} in COCO order, `foot_image_xy`, `court_half` |
| `shuttle` | `{bbox, confidence, provenance}` or null |
| `court` | `{valid, homography_image_to_court}` |
| `shot` | the CAMERA shot (`shot_id`, `is_boundary`); not a stroke |
| `experimental_analytics.contact_event` | AI contact events: `event_id`, `event_key`, `peak_frame`, `start_frame`, `end_frame`, `status`, `reasons` (which say it is not a confirmed contact). Emitted on a later frame than the peak |
| `video_id` | contains player names: never displayed or stored by the app |

Observed: 13 analyses; up to 5 player rows per frame; 0–26 AI contact events per analysis.

**Video timing:** `src/contact_events/timebase.py` gives the container's presentation timestamps (`frame_table`) and a frame-exact decoder (`exact_frame`); OpenCV seeking is known to land on wrong frames for some files. The app reuses these.

## 5. UI and libraries

- Streamlit 1.62, OpenCV 4.10 (headless: decoding works, windows do not), PyAV 18, Pillow, SQLite 3.53: all present in `.venv313`. Nothing new is installed.
- Existing annotation apps use ports 8530, 8531, 8533 and 8534. **This app uses 8535.**

## 6. Traps that decided the design

| trap | consequence for the app |
|---|---|
| any Streamlit entry script under `streamlit_app/` inherits `streamlit_app/pages/` (the coach dashboard, which can run the stroke classifier) | the app lives outside `streamlit_app/`, in its own top-level folder with no `pages/` beside it, and also declares a single hidden navigation page |
| several tests walk the whole repository and count every `.json`/`.jsonl`/`.csv`/`.txt`/`.yaml` file holding a `"rally_id"` key as project rally ground truth | no file shipped with the app holds that key in those formats; records live in SQLite; tests write only to temporary folders; real exports are written only when a person asks (and are then correctly detected as human labels) |
| a long-running FFmpeg decoder can abort on frame threading | one process-wide decoder lock |
| the nine-class annotation records must attest that no model output was shown | every event records whether AI suggestions were visible; a blind mode hides them |

## 7. Proposed location and why

**`four_player_annotation/` at the repository root.**

- Not under `streamlit_app/` (the page-inheritance trap).
- Not scanned by the isolation tests, which walk `src`, `streamlit_app`, `scripts`, `player_tracking`, `tests` and `config`.
- Holds the code, its own config, its tests, its reports, and (git-ignored) data and export folders.
- Imports the project's rights, governance, taxonomy-check and timebase modules read-only; no existing file is edited.
