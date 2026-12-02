# Release readiness report

For the project owner, the release engineer and the legal reviewer. Date: 2026-11-11. Commit
`d516b481` plus uncommitted changes (nothing was committed or pushed).

```
AUDIT_COMPLETE              YES
IMPLEMENTATION_COMPLETE     YES
TESTS_PASS                  YES  (VALID_PASS: 92/92 modules, 3,632 passed, 4 baseline failures, 0 new)
REAL_IMAGE_VERIFIED         NO
PENDING_DOCKER              YES
COMMERCIAL_RELEASE_BLOCKED  YES
ROLLBACK_VERIFIED           YES  (drill on a scratch copy; reports/RELEASE_READINESS_ROLLBACK.md §3)
CI                          CI_NOT_RUN
```

## A. Executive summary

**The application can be packaged without any model, and today it must be.**

- **Seven core model roles run by default.** None is PACKAGE_APPROVED:
  - three are REPLACEMENT_REQUIRED, because they were trained on broadcast footage;
  - four are PENDING_EVIDENCE, waiting on licence and frame-source checks.
- **The image therefore contains no model and no inference package.** In
  `commercial_production` mode the dashboard starts, renders every view and says that inference is
  unavailable.
- **The packaging decisions are enforced.** A runtime model guard refuses every unapproved weight
  file by SHA-256, the model caches and the local Ollama port. Nothing falls back to another
  model.

**Commercial release stays BLOCKED.** The reasons are legal and evidential, not technical:

- the project's commercial clearance is NOT_CLEARED;
- 0 of 7 core roles are approved;
- several owner and legal decisions are open (section F).

**Model count:** the brief's "seven models" matches the default-on roles: 7 roles, 6 project
checkpoints plus one upstream model (ViTPose-B). Eight further conditional roles exist (narration,
AI coach, jersey reading, OCR, ReID, three stroke slots), each recorded and decided; none is
approved either. This is reported, not forced to seven
(`reports/RUNTIME_MODEL_INVENTORY.md`).

**Docker:** Docker is not available on this machine.

- No image was built; **PENDING_DOCKER**.
- Everything short of the build was verified:
  - the build context;
  - a simulated image audit with all seven required counts at 0;
  - a clean-environment run of the exact packaged tree.

## B. The seven core models

| Model | Role | Provenance | Licence | Packaging status | Commercial status |
| --- | --- | --- | --- | --- | --- |
| `rt.person-detector` | player detection (RF-DETR Medium) | trained by this project on Roboflow `badminton-crsqf` v1; frame sources unknown | base weights Apache-2.0 (verified); dataset labelled CC BY 4.0, current licence **not confirmed** | **PENDING_EVIDENCE** | pending review; not permitted |
| `rt.racket-detector` | racket detection (RF-DETR Medium) | as above | as above | **PENDING_EVIDENCE** | pending review; not permitted |
| `rt.shuttle-detector` | shuttle detection (RF-DETR Medium, tiled) | trained on `shuttle-4sodm` v2 and `badminton-crsqf` v1; frame sources unknown | as above, for both sets | **PENDING_EVIDENCE** | pending review; not permitted |
| `rt.court-keypoints` | 24 court keypoints and homography (ResNet-18) | trained on `shuttle-a3n01` v1: four clips, one a BWF TV broadcast | CC BY label does not cover third-party broadcast frames; ImageNet initialisation (research terms) | **REPLACEMENT_REQUIRED** | COMMERCIAL_USE_BLOCKED |
| `rt.pose-vitpose-b` | 2-D pose, 17 COCO keypoints | upstream pretrained, pinned revision and SHA-256 | weights Apache-2.0 (verified); upstream training-data terms not reviewed | **PENDING_EVIDENCE** | pending review; not permitted |
| `rt.contact-detector` | contact (hit) events (TCN) | trained on BFMD: 19 BWF TV videos | none declared; "do not redistribute" | **REPLACEMENT_REQUIRED** | COMMERCIAL_USE_BLOCKED |
| `rt.stroke-classifier` | stroke type (TCN, 12 classes) | trained on BFMD | as above | **REPLACEMENT_REQUIRED** | COMMERCIAL_USE_BLOCKED |

The person, racket and shuttle detectors are left **unresolved**, as the brief requires, until
their Roboflow licences and frame origins are verified. Each of the four CC BY datasets was checked
on its own (`reports/RUNTIME_MODEL_PACKAGING_DECISIONS.md` §2.8):

- three are not confirmed on the live pages;
- one (the pose keypoint set) is verified, but it is used only for evaluation.

Records:

- `config/runtime_model_registry.json`: 15 models, with every field the brief lists;
- `reports/RUNTIME_MODEL_PACKAGING_DECISIONS.md`;
- `reports/MODEL_REPLACEMENT_READINESS.md`.

## C. Docker evidence

| Item | Result |
| --- | --- |
| Docker, Podman, WSL, syft, trivy | not installed; nothing was installed |
| Real image | **not built: PENDING_DOCKER** |
| Build context (`scripts/validate_docker_context.py`) | **ACCEPTED**: 422 files, 1,468 excluded, 0 symlinks |
| Python in the image | exactly the import closure of 5 entry points: 358 files, 0 outside, 0 missing, 8 reviewed dynamic load sites, 0 research files |
| Previously packaged but unreachable | 275 files removed from the image (research, annotation, retired code, the COURTSIDE orchestrator) |
| Personal data | the two `docs/legal` registers (6 e-mail addresses) were in the first context of this round; now excluded and listed as private records |
| Simulated image audit (`scripts/audit_docker_image.py --simulate-from-context`) | **CLEAN (SIMULATED)**; all seven required counts 0; config: user `coach` (uid 10001), port 8502, health check, `commercial_production`, guard on `PYTHONPATH` |
| Clean-environment run of the packaged tree | 346 of 352 modules import (the 6 torch model modules fail, as designed); 25 of 25 views render with 0 exceptions; About shows "inference unavailable"; the guard refused 2 Ollama connections |
| SBOM | CycloneDX 1.5 from the lock: 46 libraries plus the base image by digest |

Required counts (simulated, from the context):

```
restricted_media_files          0
restricted_media_hashes         0
unknown_provenance_media_files  0
unapproved_checkpoints          0
research_only_code_files        0
private_rights_records          0
credentials                     0
```

The simulation does not cover the base image and the installed packages. Only a real build does,
so REAL_IMAGE_VERIFIED is **NO**. The commands to run on a Docker-enabled machine are in
`reports/DOCKER_IMAGE_AUDIT.md` §6. CI runs the same sequence, but it has never run
(**CI_NOT_RUN**).

## D. Dependency evidence

| Item | Result |
| --- | --- |
| Image lock | `requirements/runtime.lock.txt`: **46 pinned packages** (was a 176-line full freeze with pytest, mlflow, wandb, yt-dlp …) |
| Inference, training, development | separate locks of 95, 98 and 176 packages; none installed in the image |
| Clean install | new CPython 3.13.14 venv: exactly the 46 pins (plus Windows-only colorama); `pip check` OK |
| Enforcement | `scripts/check_release_readiness.py dependency-lock`: PASS; fails on unpinned lines, inference packages without an approved model, development tools, missing import-time dependencies or a different Python patch release |
| Licences | 16 BSD, 18 MIT, 10 Apache-2.0, 1 PSF, 1 MPL-2.0 (certifi) |
| Open item | **FFmpeg** native libraries bundled in `av` and `opencv-python-headless`: LGPL or GPL obligations not reviewed (NEEDS_LEGAL_REVIEW) |

Details: `reports/PRODUCTION_DEPENDENCY_AUDIT.md`.

## E. Test evidence

**Full regression, final run:** `readiness2_RUN_20261111T225145` (the current run).

| Item | Result |
| --- | --- |
| Verdict (`scripts/contact_regression_record_check.py`) | **VALID_PASS**; release state INTEGRATED_DISABLED (unchanged) |
| Modules | 92 of 92 executed, 0 incomplete, not interrupted (exit 0) |
| Tests | **3,632 passed, 4 failed** |
| New failures against the baseline | **0** |
| Restricted-video guard | 143 processes guarded, 0 access attempts refused |
| Record | `outputs/contact_stroke/regression_history/readiness2_RUN_20261111T225145/` (`run_meta.json`, `runner.log`, `modules/`, `test_results.json`, `record_check.json`); the live `test_results.json` is byte-identical to the run copy |

The baseline was 91 modules with 3,611 passed and 4 failed. The extra module is
`tests/test_release_readiness.py` (21 tests). The baseline failures, which existed before this
round and are unchanged, are:

- `src/tests/test_bfmd_contact_recall.py::test_24_the_project_corpus_remains_isolated`
- `src/tests/test_rally_segmentation.py::test_48_no_PROJECT_rally_ground_truth_exists_in_this_repository`
- `src/tests/test_stroke_inference.py::test_the_online_checkpoint_is_causal_safe`
- `src/tests/test_stroke_model_training.py::test_11_a_stale_manifest_would_block_training`

**Earlier full run of this round:** `readiness_RUN_20261111T205704` was **VALID_FAIL**: 92 of 92
modules, 3,631 passed, 5 failed.

- **The new failure:** `tests/test_four_player_stroke_adapter.py::test_14_importing_and_running_enables_nothing`.
- **Cause:** an isolation scan found the adapter's name in a flag-baseline JSON this round had put in
  `config/`. It was not a behaviour change.
- **Fix:** the file moved to `packaging/`. Test 21 now mirrors every isolation scan's pattern,
  folders and file types, so the trip is caught before a full run.
- **Records:** that run is kept and marked superseded in `INDEX.json`. Its failing `test_results.json`
  was not left as the release state.

**Focused runs after the fixes:**

| Suite | Result |
| --- | --- |
| `tests/test_release_readiness.py` + `tests/test_asset_governance.py` | 40 / 40 |
| `tests/test_licensing.py` | 17 / 17 |
| Isolation suites (adapter, four-player research, doubles, BST, court-side attribution, court-side validation) | 18, 18, 40, 36, 10, 10 passed; 0 failed |
| `scripts/check_release_readiness.py` model-registry (with disk hashes), dependency-lock, production-flags, legal-approvals | PASS each |
| `scripts/release_gate.py` development mode | 11 / 11 PASS, labelled DEVELOPMENT_VALIDATION_NOT_A_RELEASE |
| `scripts/release_gate.py --release` | **FAIL**, as it should be: docker_context and legal_approvals ("project commercial clearance is NOT_CLEARED"; "0 of 7 core model roles are permitted") |

**Checks that the tests are not vacuous:**

- **Test 17:** with the `docs/legal` registers removed from `private_records`, an image containing
  one counts `private_rights_records` 0 instead of 1, so the test fails as intended.
- **Test 11** (the packaging refusal) runs in the clean, torch-free venv instead of skipping. It
  passes there and still requires an explicit error.
- **Test 21** asserts that it checked more files than this round created and that the old
  `config/` baseline is gone.

No assertion was weakened, no test was skipped and no test discovery was reduced.

## F. Blockers by category

| Category | Blocker | Owner of the decision |
| --- | --- | --- |
| Technical | Docker image never built or scanned; Linux install of the lock unverified | release engineer, on a Docker-enabled machine |
| Technical | The perception subprocess (`scripts/analyse_video.py`) is not packaged; video analysis needs approved models first | follows the model decisions |
| Dataset provenance | Frame sources of `badminton-crsqf` and `shuttle-4sodm` unknown | project owner (ask the uploaders) |
| Dataset provenance | `shuttle-a3n01` frames include BWF TV broadcast | none possible: replace the court model |
| Model licensing | Live licence of the three detector datasets not confirmed | legal reviewer |
| Model licensing | Contact and stroke models trained on BFMD (BWF TV, "do not redistribute") | replace, or a written licence from BWF and the BFMD authors |
| Model licensing | ViTPose upstream training-data terms not reviewed | legal reviewer |
| Model licensing | Jersey VLM installed as the Thinking variant; the licence record covers Instruct. EasyOCR weights licence NEEDS_REVIEW | project owner |
| Model licensing | FFmpeg bundled in two wheels: LGPL or GPL obligations | legal reviewer |
| Code ownership | Project commercial clearance NOT_CLEARED; contributor and ownership registers incomplete (`docs/legal/`) | project owner and legal reviewer |
| First-party consent | No consented first-party footage exists to retrain on; 0 consent records | project owner |
| Owner approval | No model has the two approval records PACKAGE_APPROVED needs | project owner and legal reviewer |
| Owner approval | The Stroke Classification and Stroke Analyst views label themselves research-only but are in the navigation (`app.py` carries uncommitted user changes, so it was not edited) | project owner |
| Docker/CI infrastructure | No Docker, no CI run, no registry, no image scanner on this machine | release engineer |

## G. Exact next actions

1. **Docker-enabled machine** (release engineer): run `reports/DOCKER_IMAGE_AUDIT.md` §6 on a
   checkout of the exact commit. Keep `build.log`, the image ID and digest, `image_audit.json` and
   the release artifact. All seven counts must be 0.
2. **CI** (release engineer): push a branch, after the owner agrees to commit. Then run the
   `asset-governance` workflow and attach its artifacts. Until then, CI_NOT_RUN.
3. **Detector datasets** (owner, then legal reviewer):
   - record the live licence page of `badminton-crsqf` v1 and `shuttle-4sodm` v2;
   - ask both uploaders for their frame sources.
   - If both checks pass, a legal reviewer may approve the three detectors. Otherwise they move to
     REPLACEMENT_REQUIRED.
4. **Pose** (legal reviewer): review the ViTPose upstream data terms. The owner decides whether
   the weights ship in the image or on a hash-checked mount.
5. **Replacements** (owner): commission first-party, consented recordings and annotation for the
   contact, stroke and court models, to the specification in
   `reports/MODEL_REPLACEMENT_READINESS.md`. For the court role, consider the calibration path.
6. **Licences** (legal reviewer):
   - FFmpeg in `av` and OpenCV;
   - the project licence model and commercial clearance;
   - the contributor IP register.
7. **Navigation** (owner): decide whether the two research-only views stay in the coach dashboard.
8. **Approve a model** (only with evidence): follow `reports/RUNTIME_MODEL_PACKAGING_DECISIONS.md`
   §4. `scripts/check_release_readiness.py model-registry` and the release gate reject a partial
   approval.
9. **Rollback**, if this round is not wanted: `reports/RELEASE_READINESS_ROLLBACK.md`.
