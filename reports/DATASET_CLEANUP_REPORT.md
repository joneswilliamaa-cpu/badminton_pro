# Dataset cleanup, restricted-footage quarantine and secure packaging

For the project owner and whoever reviews data rights and release packaging. Date: 2026-11-11.
Repository `E:\badmitnton`, HEAD `d516b48` plus uncommitted work. Nothing was committed or
pushed.

**This work does not clear the project commercially.** It establishes three things:

1. where every media file came from, as far as the records show;
2. that the restricted footage has verified copies outside the repository;
3. that no restricted or unknown file can enter a production image without failing the build.

The model and licensing blockers in section 12 are unchanged.

## Status at a glance

| Category | What it covers |
| --- | --- |
| **TECHNICALLY VERIFIED** | 169,290 files hashed and classified (102.54 GB); disk vs registry: 0 missing, 0 changed, 0 unregistered; 14,316 quarantine copies re-hashed identical to their originals; 14 datasets intact, with image and annotation links whole; the build context accepted (689 files, no media, no research-only code); the simulated app layer clean; 19 + 17 tests pass |
| **QUARANTINED** | 11,435 RESTRICTED_BROADCAST files (76.13 GB: 117 videos, 11,317 frames, 1 archive) and 2,881 UNKNOWN_PROVENANCE media files (2.22 GB), **copied and verified** in `E:\badmitnton_quarantine`. **Originals not removed** (owner approval required) |
| **PRESERVED** | the 4 Roboflow CC BY 4.0 exports, their 2 modified copies and 6 training exports (the court-corner set alongside); BFMD annotations; every checkpoint, analysis result and training manifest. Nothing was deleted, moved or edited |
| **NEEDS_LEGAL_REVIEW** | 131,753 files: 3 Roboflow sets (licence not confirmed online) and their derived exports, the detector checkpoints, one personal-channel re-upload. The content behind every Roboflow set, the pose set included |
| **COMMERCIAL_USE_BLOCKED** | the served contact detector, stroke classifier and court model; about 80 experimental stroke models; 14,663 RESEARCH_ONLY files (VideoBadminton, feature caches) |
| **OWNER_APPROVAL_REQUIRED** | removing the originals (a plan whose digest the owner must quote); a packaging decision for each of 7 runtime models; untracking 2 BFMD-derived `.npz` files already in git history |

## 1. Dataset inventory

`reports/DATASET_INVENTORY.md` and `config/dataset_provenance.json`, built by
`scripts/scan_dataset_provenance.py`.

**Scope and identification:**

- **Scanned:** the working tree and the external dataset folder.
- **Governed files:** every video, image, archive, checkpoint and feature cache, identified by
  extension **and** leading bytes, so renamed files are caught.
- **Totals:** 169,290 files, 102.54 GB, SHA-256 each.

**What a scan of this kind could have found, and didn't:**

- no symlinks or junctions;
- no Git LFS objects;
- no git-tracked media;
- no Docker context before this round.

**By status:**

| Status | Files | Size |
| --- | ---: | ---: |
| RESTRICTED_BROADCAST | 11,435 | 76.13 GB |
| RESEARCH_ONLY | 14,663 | 4.85 GB |
| LICENSED_DATASET | 8,314 | 460.07 MB |
| UNKNOWN_PROVENANCE | 3,125 | 2.26 GB |
| NEEDS_LEGAL_REVIEW | 131,753 | 18.84 GB |

**No asset is FIRST_PARTY_RECORDING or SYNTHETIC_DEMO.** No record establishes either, and the
phone recordings in the uploads have no consent record. **No asset has a usage permission**:
none is recorded anywhere, and none was created.

## 2. Restricted footage inventory

`reports/FOOTAGE_CLASSIFICATION_REPORT.md`, section 3.1, lists every video with its SHA-256.

**The ≈15 GB BWF collection the due diligence named (B-05)** is the 19 BFMD videos:
13.11 GB of video in a 14.94 GB folder, the rest being annotations. Every one is BWF TV by the
dataset's own list, and every hash matches the earlier record.

**The full restricted set is five times larger:**

| Collection | Videos | Size | Basis |
| --- | ---: | ---: | --- |
| `data/raw/broadcast` (ShuttleSet and BadmintonDB downloads) | 50 | 25.93 GB | yt-dlp channel "BWF TV"; hash matches the download checksum |
| `badminton_dataset/raw/finebadminton` (FineBadminton-20K) | 29 | 19.88 GB | dataset statement: "officially released by the Badminton World Federation (BWF) on YouTube" |
| `dataset/BFMD_data/videos*` (BFMD) | 19 | 13.11 GB | `Badminton_video_list.csv` channel "BWF TV" |
| `badminton_dataset/raw/fine_badminton_zenodo` (Fine-Badminton) | 10 + zip | 6.47 GB + 6.46 GB | inventory record: BWF broadcast |
| `validation_external/raw` | 5 | 1.57 GB | hash-keyed records: BWF TV container tags, BFMD doubles, a TV stream |
| `outputs/uploads` | 4 | 425 MB | hash-keyed records: BWF TV tag, Olympic broadcast, TV stream, broadcast scoreboard |
| `badminton_dataset/extracted/bfmd` | 11,317 frames | 2.28 GB | extraction report: all from BFMD videos |

**Two cases took judgement:**

- **The personal-channel BadmintonDB re-upload** (`yt_MkBe-khRTNs`) is NEEDS_LEGAL_REVIEW, not
  restricted: an uploader's name establishes neither ownership nor a block.
- **Rendered overlays, diagnostics and frame crops in `outputs/`** are UNKNOWN_PROVENANCE: 35
  videos and 2,148 images. Several are plainly derived from broadcast clips, but no per-file
  record says which.

## 3. Quarantine manifest

`E:\badmitnton_quarantine\` sits outside the repository, so it is outside every Docker build
context. `quarantine_assets.py` refuses a quarantine root inside the repository.

```
E:\badmitnton_quarantine
  restricted_broadcast\manifest.json    11,435 files, 76,129,401,851 bytes, all verified
  restricted_broadcast\files\repo\<original relative path>
  unknown_provenance\manifest.json       2,881 files,  2,215,415,169 bytes, all verified
  unknown_provenance\files\repo\<original relative path>
  quarantine_audit.log                   one JSON line per action (COPY_STARTED, COPIED x 14,316, COPY_FINISHED, VERIFIED)
```

**Each manifest entry records:**

- `asset_id` and the original relative and absolute paths;
- size;
- the original modification and change times;
- the SHA-256 before the copy and after it;
- the rights status and collection;
- `verified` and `original_removed: false`.

**For CI:** `config/quarantine_manifest_digest.json` is a copy without file names (asset IDs,
hashes, sizes and status only).

**What goes in:** RESTRICTED_BROADCAST and UNKNOWN_PROVENANCE media, meaning videos, images and
zip archives. The 57 unknown `.jsonl.gz` perception caches are records, not footage; they stay
in place, still barred from packaging.

## 4. Hash verification report

`reports/QUARANTINE_HASH_VERIFICATION.json`, from `scripts/verify_quarantine.py`. Copying and
verifying are separate passes, so the second check is independent of the first.

| Bucket | Files | Bytes | Copies re-hashed equal | Originals present and identical | Errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| restricted_broadcast | 11,435 | 76.13 GB | 11,435 | 11,435 | 0 |
| unknown_provenance | 2,881 | 2.22 GB | 2,881 | 2,881 | 0 |

**Checks in each pass:**

- **At copy time:** each file was hashed before and after copying. A changed original is refused,
  and an existing file at the quarantine path is never overwritten.
- **On verification:** every copy and every original was re-hashed (about 157 GB read), and
  counts and byte totals were checked against the manifests.

`verify_quarantine.py --records-only` checks the committed digest against the registry for CI:
CONSISTENT.

**Removing the originals has not been done.** `quarantine_assets.py prepare-removal` writes a plan
with its SHA-256. `execute-removal` refuses to run without an approval JSON quoting that digest,
`approved_by`, `approved_on` and a statement, and it re-verifies both copies before deleting each
original.

**Paths that removal would break.** These were found by literal search, so this is a lower bound;
paths built with `os.path.join` are not detected:

| Location | Code that names it |
| --- | --- |
| `outputs/uploads` | the upload path checks, `stroke_data_readiness`, external-validation cleanup, 2 tests |
| `validation_external/raw` | 3 external-validation scripts |
| `data/raw/broadcast` | `phase5c_report`, `report_phase4` |
| FineBadminton / Fine-Badminton | `phase5c_qc`, `doubles_datasets`, external-validation leakage |
| BFMD videos | `finebadminton20k_analysis`, external-validation leakage |

The BFMD research pipeline reaches the videos through `badminton_dataset/raw/bfmd/SOURCE.json`,
so the search does not see it.

**`outputs/uploads` is the dashboard's analysis input.** Removing an upload leaves its stored
analysis intact, but the video can no longer be re-analysed or replayed.

## 5. Preserved dataset report

`datasets/MANIFEST.json`, from `scripts/build_dataset_manifest.py`. `--verify` reports
**INTACT (14 entries)**.

**What each entry records:**

- identity and attribution, copied from `config/dataset_attributions.json` (which was not edited):
  name, version, creator, source URL, the licence with its CC BY 4.0 URL, the modifications made,
  and the attribution text;
- the SHA-256 of the original Roboflow README and metadata files, with the licence line quoted;
- per split: the annotation file's SHA-256, image and annotation counts, and an aggregate image
  hash;
- the image–annotation relationship: every annotated image exists, and every image is annotated.

| Layer | Datasets |
| --- | --- |
| original_source | badminton.v1i, Shuttle.v2i, shuttle.v1i, Badminton-Pose-Estimation-Keypoints.v1; BFMD annotations (RESEARCH_ONLY) |
| project_modified | `dataset_clean/badminton.v1i`, `dataset_clean/Badminton-Pose…`, `dataset_clean/court_corner` (UNKNOWN_PROVENANCE: no source record) |
| training_ready_export | `rfdetr_data/person_only`, `person_racket`, `racket_clean`, `shuttle_merged`, `shuttle_tiled`, `shuttle_targeted` |
| derived | extracted frames and feature caches, tracked per file in the registry |

**Relationships are whole everywhere:** 0 annotated images missing and 0 unannotated images, in
every split of all 13 COCO datasets.

**No dataset is marked cleared.** Each entry carries the source's third-party content status:
NEEDS_REVIEW, or BLOCKED for shuttle.v1i.

## 6. Model provenance report

See `reports/MODEL_DATA_PROVENANCE.md`.

**Blocked for commercial use:** the three served models trained on restricted data, namely the
contact detector and stroke classifier (BFMD) and the court model (shuttle.v1i broadcast frames).
Their checkpoints are preserved and their records name the dependency.

**Needs legal review:** the three detectors.

Replacement training plans are proposed in that report's section 4. Nothing was retrained.

## 7. Docker packaging allowlist

The deny-by-default policy is three files:

- `.dockerignore`: exclude everything, re-include the runtime source patterns, then re-exclude
  tests, caches, private records and every media, archive and weight extension;
- `config/docker_packaging_allowlist.json`: `include`, `deny`, `required_files`, and empty
  `approved_assets` and `approved_checkpoints`;
- `Dockerfile`: three stages, described below.

**The Dockerfile stages:**

1. `deps` installs `requirements/runtime.lock.txt`. That is a full `pip freeze`, not yet
   minimised.
2. `verify` stages the context and fails unless it equals the packaging manifest byte for byte.
3. `runtime` copies only the verified tree, runs as a non-root user, and declares `/data/uploads`
   and `/models` volumes.

**`scripts/validate_docker_context.py`** resolves the context with Docker's own `.dockerignore`
rules. It then checks every file against:

- the allowlist;
- file kind, by extension and leading bytes;
- the restricted hash list (29,161 hashes);
- symlinks and junctions;
- Git LFS pointers and filters;
- credential patterns;
- private local paths in packaged records;
- a NOTICE that matches the licensing records.

It fails closed, and writes `packaging/PACKAGING_MANIFEST.json` only when the context is accepted.

**Result on the real repository: ACCEPTED.** 689 files are included, all source code, CSS and
configuration, with no media, archive or checkpoint. 1,955 entries are excluded.

**Three rights records kept out of the image** because they name private local video files:
`footage_rights_declaration.json`, `stroke_video_rights_registry.json` and
`video_dedup_registry.json`. The eligibility gate reads its records through `_load`, which treats
a missing file as no declarations. The image therefore refuses every video, exactly as the
repository does today. **The gate code is unchanged.**

**Research-only code kept out of the image** (found by the full regression, section 13). The first
manifest packaged four doubles research modules (`src/stroke_doubles/research_*.py`), the frozen
validation protocol `court_side_validation.py`, and the research config. Nothing on the product
route imports them, and their isolation tests forbid any production reference to them. They are
now excluded in `.dockerignore` and the allowlist deny list (`config/*research*.json` is a general
rule: no research config ships). Governance test 16b discovers them on disk and fails if any one
reaches the context or the manifest. Six files dropped out: 695 → 689.

## 8. Docker image audit

`scripts/audit_docker_image.py` reads a `docker save` archive and applies its layers, whiteouts
included. It then checks:

- no video anywhere in the image;
- no restricted SHA-256 anywhere;
- no unapproved checkpoint;
- nothing under `/app` except what the manifest lists;
- the manifest is present.

**Docker is not installed on this machine, so no image was built here.** That acceptance
criterion ("built image passes restricted-media scanning") is **not met locally**. It runs in CI
(section 9).

**What was run instead:**

- **A simulated app layer.** `--simulate-from-context` packs exactly the 689 context files under
  `/app` and audits them. Result: **CLEAN**, with 0 videos, 0 restricted hashes and 0 checkpoints.
  The report says `"simulated": true`.
- **The auditor's failure modes,** on synthetic images (test 15): a video in a base layer, a
  restricted hash outside `/app`, an unlisted file under `/app`, a missing manifest, a stray
  checkpoint, and a whiteout-deleted video.

## 9. CI integration report

The workflow is `.github/workflows/asset-governance.yml`. **It has not run yet**, because nothing
is pushed.

| Job | When | What it does |
| --- | --- | --- |
| governance | every push and pull request | `scripts/release_gate.py`: provenance records, tracked-media scan, quarantine records, model dependencies, the Docker context (writes the manifest), attribution (`validate_licensing.py --no-pdf`); then the governance and licensing tests |
| image | after governance | validate, `docker build`, `docker save`, audit the image, assemble the artifact |
| release | `v*` tags | the release gate in `--release` mode: **fails while any runtime model has no packaging decision** |

**What gets uploaded and what gets printed:**

- **The artifact** (`ci/release_artifact.json`) holds the build ID, commit SHA, packaging manifest
  hash, the included file and model hashes, restricted-asset counts, quarantine counts and every
  step's exit code. It contains no restricted file name.
- **The console** shows step names and exit codes only.

**Run locally, with Python standing in for CI:**

| Mode | Result | Why |
| --- | --- | --- |
| normal | **PASS** (7/7 steps, image step simulated) | — |
| `--release` | **FAIL** | 7 runtime models lack a packaging decision |

**Simulated CI conditions** (no quarantine directory, no local hash lists): the records-only
checks still pass, so CI can run on a checkout alone.

**What fails the build** (each covered by tests 10–17):

- **Media:** a restricted or unknown file in the context; a tracked video, image, archive or
  checkpoint; an LFS pointer.
- **Models:** an unapproved checkpoint; a model trained on restricted data that is not
  COMMERCIAL_USE_BLOCKED.
- **Context and manifest:** a file outside the allowlist; a missing manifest.

**Reported but not failed:** the two git-tracked `.npz` feature windows (owner decision, section
12).

## 10. Test results

**New tests:**

- `tests/test_asset_governance.py`: **19 passed**. It covers the 15 listed areas plus Docker
  `.dockerignore` semantics, the committed records, and tracked-file scanning, each with positive
  and negative cases.
- All fixtures are synthetic, and no real footage is opened.

**The tests are not vacuous:**

- the symlink test makes a real link (a junction on Windows, a symlink on Linux) and fails if it
  cannot;
- test 15 fails if a restricted video renamed `.py` can reach a manifest or an image.

**Two real defects the tests caught and that were fixed:**

- a copy re-run trusted a stale `verified` flag;
- a junction into a re-included source folder was only a warning.

**A third defect, caught by the full regression rather than the new tests:** the packaging
manifest listed research-only modules (section 7). It is now covered by governance test 16b.

**Existing tests:**

- `tests/test_licensing.py`: 17 passed.
- COURTSIDE isolation test 13: passed. The new code never names the package's import name.
- **The full guarded regression is in section 13.**

## 11. Rollback instructions

`reports/DATASET_CLEANUP_ROLLBACK.md`. **No original was deleted**, so rollback means removing the
new files and, optionally, discarding the copies.

- **Backups:** the two modified scripts are in
  `outputs/stroke_classification/rollback/dataset_cleanup_20261110/before/`, with SHA-256 values
  in `SHA256_BEFORE.txt`. The pre-fix `.dockerignore`, allowlist and manifest (before the
  research exclusion) are in `before_research_exclusion/` beside it, with `SHA256.txt`.
- **File rollback drilled on a scratch copy:** after the documented `cp -p` restore, all 3 files
  match their pre-change SHA-256.
- **Verified on synthetic data:** removal refused without the right approval; restore back to
  identical bytes; undo allowed afterwards (tests 06–08).
- **On the real quarantine:** only the read-only `verify` and `plan` were run. `restore` and
  `discard-copies` were not, since every original is in place.

## 12. Remaining legal and licensing blockers

**Not changed by this work:**

1. **Served models blocked for commercial use.** The contact detector and stroke classifier are
   BFMD-trained; the court model is trained on shuttle.v1i broadcast frames. They need a licence,
   retraining on cleared data, or withdrawal.
2. **Detectors.** Both Roboflow licences behind them are unconfirmed, and so is the footage behind
   their frames.
3. **No first-party or consented footage exists.** No asset is FIRST_PARTY_RECORDING, and the
   eligibility gate clears no video.
4. **Code ownership.** It is OWNER_APPROVED but not legally verified, and no copyright holder is
   named (`docs/legal/OWNERSHIP_DECISION_REGISTER.md`).
5. **The licence model** is undecided; LICENSE is a draft.

**Needs the owner:**

6. **Remove the originals.** This frees about 78 GB from the working tree. Read the code
   references in section 4 first.
7. **Make a packaging decision for each of the 7 runtime models** (`reports/MODEL_DATA_PROVENANCE.md`
   section 3). Until then, release builds fail by design.
8. **Untrack `reports/bfmd_serve_windows.npz` and `reports/serve_integration_windows.npz`**, which
   are BFMD-derived and committed in `d516b48`. That takes a new commit. They are already pushed,
   so they stay in history unless a separate history-remediation plan is approved. **No history
   was rewritten.**
9. **Minimise `requirements/runtime.lock.txt`.** It is a full environment freeze that still lists
   development packages.

**Needs Docker:**

10. **Build and audit a real image.** Docker is unavailable on this machine, so this happens in CI
    or on a machine with Docker.

## 13. Existing regression results

The full guarded regression ran three times. Records are in
`outputs/contact_stroke/regression_history/`.

| Run | Verdict | Modules | Passed | Failed | What happened |
| --- | --- | ---: | ---: | ---: | --- |
| `cleanup_RUN_20261111T001059` | **VALID_FAIL** | 91/91 | 3,608 | 6 | the 4 known failures, plus 2 project isolation tests: four-player research test 15 and court-side test 10 |
| `cleanup2_RUN_20261111T020432` | **INVALID** | 56/91 | n/a | n/a | interrupted when the launching session ended; never counted |
| `cleanup3_RUN_20261111T095418` | **VALID_PASS** | 91/91 | 3,611 | 4 | 0 new failures; now CURRENT_RUN |

**Why the first run failed.** The packaging manifest listed research-only doubles modules, and
both isolation tests treat that as a production reference. It was a real defect: research code
would have shipped in the image. The fix is described in section 7. It did not weaken a test or
add an exception.

**After the failed run.** Its `test_results.json` made the release state read
IMPLEMENTATION_INCOMPLETE. The CURRENT_RUN copy was restored to the live path, after checking its
SHA-256, and the state went back to INTEGRATED_DISABLED. The failed record is kept in its run
folder.

**The passing run (09:54 to 11:41, 2026-11-11):**

- The four known baseline failures, unchanged:
  - `test_bfmd_contact_recall` 24;
  - `test_rally_segmentation` 48;
  - `test_stroke_inference`, the online-checkpoint causal test;
  - `test_stroke_model_training` 11.
- Every other module passes, including:
  - `tests/test_asset_governance.py` (19);
  - `tests/test_licensing.py` (17);
  - both isolation modules.
- Record checker: VALID_PASS. The release gate on this record gives `regression_tests` PASS and
  release INTEGRATED_DISABLED; rollout stays LEGACY_ALL_OFF.
- Restricted-video guard: 141 processes guarded, 0 access attempts.
- `test_results.json` SHA-256: `b330d61afc90fee15b51f8497d0fa52ed933c80e60ecdec10d8fb12bf00de58d`.
