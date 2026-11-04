# Tier 1 re-freeze preparation and regression access remediation

**Date:** 2026-10-25. **Status:** Tier 1 is PREPARED, NOT APPLIED. The live freeze is unchanged: manifest `a1533a3a…e1e6`, `verify_freeze() == []`. The re-freeze waits for your explicit review of the diff and manifest in section 4.

## 1. What you need to know first

1. **A guarded full regression this round read two real videos.** The first run under my restricted-video guard (`tier1prep19_RUN_20261025T143409`) opened two WhatsApp videos stored in the user's Desktop folder. Neither has a rights record.
   - **Route:** the stored baseline analyses in `outputs/analysis` name those files. Tests that run the flagged contact route on the analyses make the frozen timeline (PyAV, container timestamps) and the frame-geometry check (OpenCV, first frame) open the named video.
   - **Why the guard missed it:** it covered only the repository and the external-dataset folder.
   - **Evidence, gathered without opening the files:** NTFS last-access times of 14:34:28 and 14:37:19. The run started at 14:34:09, and last-access updates are enabled on this system.
   - **Containment:** I widened the guard mid-run, so every module that started afterwards refused all video outside the temp folder.
   - **This was not new:** every earlier full regression did the same, unguarded.
   - **Earlier this round too, probably.** Before the guarded run I ran `tests/test_contact_production_pipeline.py` unguarded several times (about 13:23–14:28). Its test 15 runs the flagged route on one of the Desktop analyses, which on that code opens the video. The last-access times argue against a read then, but they cannot prove it did not happen, so I count it as read.
   - **Breaks the brief:** this is a breach of "Do not read restricted video bytes". It happened while I was confirming access safety, before that safety had been demonstrated.
2. **Earlier regressions read far more restricted video than reported.** Every full regression before this round:
   - read container timestamps or decoded first frames of three baseline videos (the two Desktop files and upload `a7fda09d…`), in five test modules;
   - **hashed about 64 source videos** named by the phase 5B serve seed (`tests/test_phase5b_serve_seed.py::test_provenance`): FineBadminton, Fine-Badminton, VideoBadminton, ShuttleSet broadcasts and BFMD (LICENSE_BLOCKED);
   - **decoded frames** of a dataset video through the High Serve marking app (`tests/test_phase5c_serve_scale.py::t_app`);
   - hashed all **seven** stored uploads, not the two reported last round (§2.1).
3. **Every route is now closed, and the runner enforces it.** Each route has a synthetic or records-only replacement. `scripts/contact_stroke_tests.py run` now runs every module under the guard in deny mode, even when started directly, and **fails the run on any access attempt**. The final guarded full regression: **VALID_PASS** (`tier1prep19_RUN_20261025T230524`): 72 of 72 modules, 3,235 tests passed, 4 failed. All four failures are pre-existing, with 0 new; 113 processes guarded and **0 access attempts**. Two earlier runs this round are kept as evidence, never as the record: the first is the incident run, and the second had two guard tests that failed inside the guarded runner (fixed).
4. **The Tier 1 package is ready for your review** (§4). It changes one frozen file (the evaluator), its test 8 and one new configuration record. In a scratch copy of the repository, with the package applied and frozen, it makes app test 15 pass with its condition unchanged.

## 2. Phase A: restricted-video access in the regression

### 2.1 The routes, and what replaced each

| # | where | what it read | replacement |
|---|---|---|---|
| A1 | `tests/test_stroke_readiness_gates.py` test 05 and `tests/test_stroke_annotation_governance.py` test 10, through `scripts/stroke_data_readiness.py inventory()` | sha256 of **all 7** files in `outputs/uploads`. Two have a rights record (one LICENSE_BLOCKED, one NEEDS_HUMAN_RIGHTS_REVIEW); five have none | Records before bytes: an upload is hashed only when exactly one record names it and its rights are cleared. Today 0 files are opened: 2 are `RECORDED_NOT_READ`, 5 are `NOT_READ_NO_SINGLE_RECORD`. New test 05b covers cleared, blocked, unknown, odd-name, swapped-bytes and ambiguous cases on synthetic uploads. |
| A2 | `tests/test_contact_production_pipeline.py` test 03 | container timestamps of FineBadminton video 0025 | Synthetic VFR clip with timestamp gaps (in temp), same assertions on gap detection and presentation times |
| A3 | `tests/test_doubles_contact_intelligence.py`, `tests/test_dashboard_flagged_integration.py`, `tests/test_production_readiness.py`, `tests/test_contact_production_pipeline.py`, `tests/test_stroke_classification_hardening.py` | timestamps (PyAV) and first frames (OpenCV) of the three baseline videos, two of them outside the repository | `tests/stored_analysis_media.py` (below) |
| A4 | `tests/test_phase5b_serve_seed.py` | `test_provenance` hashed every serve-seed source video (64); `test_gates_both_ways` wrote its synthetic clip inside `outputs/` | Provenance is checked records-only: each record's sha256 is well-formed and consistent per video, and equals the project's recorded fingerprint wherever one exists (43 of 64 today). An audit hook proves no source video is opened. The builder's hashing is checked on a synthetic clip. The cut clip is written to temp. |
| A5 | `tests/test_phase5c_serve_scale.py` `t_app` | frames of a dataset video, through the marking app on the real queue | The app runs on a synthetic queue and clip in temp, with the same checks: renders; offers stepping, mark and reject; never offers approve; steps exactly one frame. |

**`tests/stored_analysis_media.py`** gives each stored baseline analysis a *synthetic* stand-in clip in temp:

- one frame per recorded frame;
- container timestamps equal to the analysis's own recorded timestamps;
- frame size 720x1280. That is the size decoded from the upload when its test was written. For the two Desktop analyses it is the smallest standard size their recorded detections are consistent with, which test 09 checks.

Every other path-like media reference points at nothing. The dashboard view re-reads analyses by session id, so the helper patches that loader in the test process.

What this preserves:

- all production digests (contact, stroke, rally, events) of the three analyses;
- the end-to-end check that the timeline uses container timestamps and verifies every frame (pipeline test 15).

**What is no longer verified.** The real files' bytes are not compared with any record:

- the upload's true size is not re-decoded;
- 21 of the 64 serve-seed videos have no independent recorded fingerprint, so their sha256 is checked only for form and consistency.

Neither can be verified without reading the files.

### 2.2 The guard and the runner

- **`scripts/regression_guard/sitecustomize.py`** loads into every Python process the runner starts. In deny mode it refuses, before any byte is read:
  - `open`, `io.open` and `os.open`;
  - `cv2.VideoCapture` and its `open`;
  - `av.open` and `av.container.open`;
  - a subprocess, `os.system`, spawn or exec that names the file.

  It refuses these for a video under the repository or the external-dataset folder, **or anywhere outside the temp folder**. The log records only the area, the extension and a hash of the path.
- **Two guard defects found and fixed this round:**
  - Its first version subclassed `cv2.VideoCapture`. Python subclasses of OpenCV types crash the process (0xC0000005) when their instances are freed. The patch is now applied in place.
  - It covered only two roots (§1).
- **The runner guards itself.** `scripts/contact_stroke_tests.py run`:
  - turns the guard on (deny) when started without it;
  - writes a `restricted_video_guard` summary into `test_results.json`;
  - exits non-zero on any attempt.
- **Two new modules are in the runner's list.** `tests/test_restricted_video_guard.py` (8 tests) and `tests/test_evaluation_registration.py`. Neither ran in full regressions before.

### 2.3 Audit method and its limit

- **Static audit:** all 72 runner modules scanned for decoders, file hashing, record-provided media paths, headless app runs, baseline-analysis loads and dataset folders. 30 modules were reviewed by hand. The hashing hits outside A1–A5 hash code, configuration, records, a synthetic checkpoint or the served model checkpoint, never a video.
- **Dynamic census:** the 24 listed modules re-run under the widened guard (42 refusals, all route A3), plus the full run (routes A4 and A5).
- **Limit:** a dynamic census is a lower bound. A test that stops at its first refusal hides later routes. A4's file hashing was found only by the static audit. The final guarded run is the evidence, not the census.

### 2.4 Also fixed: a regression from the previous round

`tests/test_evaluation_registration.py` test 16 named the doubles package in its list of forbidden modules. That made the file a "doubles-layer user" in the BST and doubles isolation scans, and failed both: BST test 32 and doubles test 22. No full regression had run since.

It now asserts a **positive allow-list**: the registrar loads exactly its own eight project modules. That is strictly stronger, and it checks itself for vacuity. No entry was added to any allow-list of those scans.

## 3. Phase B, non-frozen part (applied)

| change | detail |
|---|---|
| Draft taxonomy moved | `four_player_annotation/config/taxonomy.draft.json` → `config/doubles_stroke_taxonomy.draft.json`. Bytes unchanged (sha256 `cc8bb896…`); still `DRAFT_NOT_APPROVED`. |
| Consumers updated | the app config's `draft_path`; the research config's `taxonomy_source`; the research test's protected list and label check; the app mutation check's copy; the app's taxonomy docstring and README. Dated relocation notes added to three reports that cite the old path. |
| Folder discovery | The three isolation scans (court-side attribution test 10, validation test 10, research test 15) take their folders from `tests/repo_layout.py`: every non-hidden top-level folder except a documented list of data, output and document folders. Today that is 14 folders. A coverage check requires the original five and at least one more. |
| App test 15 | 6 of its 7 references removed. It still fails, now on exactly one: the frozen evaluator line that Tier 1 removes. |

Scan mutants (in a scratch copy): a reference planted in any of the five formerly named folders, in the app folder or in a brand-new top-level folder is caught by all three scans. Excluding `src` from discovery and hard-coding the five folders are both refused by the coverage check.

## 4. Phase B, frozen part: the Tier 1 package (for your review)

Package: `outputs/court_side_attribution/tier1_refreeze_proposal/`. It contains:

- the two patches;
- the three post-images;
- `proposed_freeze_manifest.json`;
- `PROPOSAL.json`, with every before and after hash;
- `APPLY_AND_ROLLBACK.md`.

**Evaluator diff** (`src/stroke_doubles/court_side_validation.py`, `100cb282…` → `ae5cf037…`):

- `status()` no longer opens the annotation app's `schema.py`;
- the "no blind hitter-box tool" blocker now follows `config/court_side_ground_truth_tooling.json`: schema `court_side_ground_truth_tooling/1`, `blind_hitter_box.state` set to `IMPLEMENTED_NOT_VALIDATED`, and `collects_ground_truth_today: false`;
- the blocker name is unchanged;
- `status()` gains a `tooling` key.

Difference from the original Tier 1 proposal: that proposal deleted the check outright. This brief asked for "a stable, independently maintained status source". The record also **fails closed**: if it is absent, malformed, on another schema or `PLANNED`, the blocker shows. The old check failed open: deleting the app folder removed the blocker.

**Test 8 diff** (`tests/test_court_side_validation.py`):

- the four other blockers are still required;
- the tool blocker must be absent today;
- five bad tooling records must each bring it back;
- an audit hook proves `status()` opens only the validation folder, `config/`, the development evidence and the frozen files.

**Dependency analysis:**

- The blocker is informational. It appears only in `status()`. `eligibility()`, which gates `evaluate()`, never read it, so **this change cannot make the evaluation runnable**.
- Callers of `status()` are the court-side CLI's `status` command, which rewrites `status.json` (procedure step 7), and test 8. Nothing else.
- The hitter suite uses `gt_problems`, `CONDITIONS` and `verify_freeze`, all unchanged.
- Registrations bind the protocol hash, which is unchanged, and none exists anyway.
- The tooling record is deliberately not frozen.

**Proposed manifest:** sha256 `12faa4c9…905a`, built by `freeze` in a scratch copy. Compared with the live manifest it differs only in the evaluator's hash and `frozen_at`. The protocol (`99f48ec3…`), the criteria (`055a9e89…`), both rule fingerprints, the development evidence and the other 14 file hashes are identical. A live freeze writes a new `frozen_at`; the procedure compares every other key.

**Scratch validation** (package applied in a copy; the live tree untouched):

| check | result |
|---|---|
| `verify_freeze()` | `[]` |
| court-side validation, attribution, research | 10/10, 10/10, 18/18 |
| app suite | **test 15 passes**. 42 and 46 fail only because the copy has no dataset folders. |
| hitter suite | 20/20 |
| BST, doubles, registration, upstream audit (with test 16 fixed) | pass |
| `status()` | four blockers: ground truth, rights, people, criteria approval |

**Rollback:** `APPLY_AND_ROLLBACK.md`. Restore the evaluator (`100cb282…`), the test (`70ef1805…`), the manifest (`a1533a3a…`, sidecar `b209cbe8…`) and `status.json` (`078dde82…`), and delete the tooling record. It is valid only before any final read.

## 5. Validation (live tree, Tier 1 not applied)

| check | result |
|---|---|
| focused suites | see below the table |
| app suite | 50 passed, 1 failed (test 15, one reference) |
| mutation: hitter / test 15 / registration / guard OpenCV patch / runner integration | 68/68, 5/5, 49/49, 6/6, 3/3 killed |
| app default mutation check | **not run**: it requires a passing unmutated copy, which only exists after the re-freeze (procedure step 8) |
| guarded full regression | **VALID_PASS** (`tier1prep19_RUN_20261025T230524`): 72 of 72 modules, 3,235 tests passed, 4 failed. All four failures are pre-existing, with 0 new; 113 processes guarded and **0 access attempts**. Two earlier runs this round are kept as evidence, never as the record: the first is the incident run, and the second had two guard tests that failed inside the guarded runner (fixed). |
| release states | INTEGRATED_DISABLED, LEGACY_ALL_OFF, TRAINING_BLOCKED (stored decision) |
| governance and rights records | identical except the taxonomy's location (same sha256) and the owner-decisions report, which received the relocation note |
| frozen files | 15/15 identical; `verify_freeze() == []` |
| protected files | 59 compared, 0 changed; live fingerprint identical; manifests verify |

Focused suites: all pass, with 0 refusals under the guard:

  - stroke-readiness 17, annotation governance 28, production pipeline 15;
  - guard 8, registration 17;
  - court-side attribution 10, validation 10, research 18;
  - BST 36, doubles 35, upstream audit 11;
  - the five stored-analysis modules (21, 12, 8, 15, 14);
  - phase 5B 580 checks, phase 5C 410 checks.


## 6. Confirmations

- **Restricted video was read this round:** two Desktop videos in the first guarded run, and probably one of them in earlier unguarded runs of the pipeline suite (§1). Everything after the guard was widened ran in deny mode: the census (every refusal happened before access), the module re-runs and the final regression. I know of no other restricted video opened, hashed or decoded this round.
- No evaluation was run. C1–C5 and D1–D4 are unchanged.
- No registration, ledger, approval, permission, consent, rights, reviewer or partition record was created.
- No model was trained or loaded, and no flag or route changed.
- The live freeze was not touched. The freeze command ran only in a scratch copy.

## 7. Errata

`reports/EVALUATION_REGISTRATION_AND_FREEZE_REVIEW.md` (an erratum has been appended) understated the reads in three ways:

- `inventory()` hashed **seven** uploads, not "the two rights-blocked broadcast videos";
- the full regressions also read the three baseline videos (A3), hashed the serve-seed sources (A4) and decoded dataset frames (A5);
- the "no real video was read or fingerprinted" statements in earlier reports were wrong for every round that ran a full regression.
