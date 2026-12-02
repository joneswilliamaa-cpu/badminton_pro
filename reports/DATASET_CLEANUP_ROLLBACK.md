# Dataset cleanup: rollback

For the project owner and whoever operates the repository. Date: 2026-11-10. Nothing was
committed. Git history and Git LFS are untouched: the repository has no LFS objects and no
tracked video. **No original file was deleted or moved.** The quarantine holds verified
copies, and the originals stay where they were until the owner approves a removal plan.

## 1. What this round changed

**Modified.** Exact copies of the originals are in
`outputs/stroke_classification/rollback/dataset_cleanup_20261110/before/`, with SHA-256 values
in `SHA256_BEFORE.txt` there.

| File | Change |
| --- | --- |
| `scripts/validate_licensing.py` | `--no-pdf` flag, for CI without the PDF stack |
| `scripts/contact_stroke_tests.py` | `tests/test_asset_governance.py` added to the regression list |

**Fixed after the first full regression** (2026-11-11). Research-only doubles modules and their
config were excluded from the image in `.dockerignore` and the allowlist, and the manifest was
regenerated. These files were themselves created this round, so step 2 removes them. The
versions from before the fix are in
`outputs/stroke_classification/rollback/dataset_cleanup_20261110/before_research_exclusion/`
(`dockerignore`, `config/docker_packaging_allowlist.json`, `packaging/PACKAGING_MANIFEST.json`,
with `SHA256.txt`). They are kept only as a record: restoring them would put research code back
in the image.

**Created.** Delete these to roll back.

```
.dockerignore
Dockerfile
.github/workflows/asset-governance.yml
config/asset_collections.json
config/dataset_provenance.json
config/restricted_asset_hashes.json
config/model_training_dependencies.json
config/docker_packaging_allowlist.json
config/quarantine_manifest_digest.json
datasets/MANIFEST.json
packaging/PACKAGING_MANIFEST.json
requirements/runtime.lock.txt
src/asset_governance/            (common, index, classify, registry, quarantine,
                                  docker_context, image_audit)
scripts/scan_dataset_provenance.py
scripts/quarantine_assets.py
scripts/verify_quarantine.py
scripts/check_asset_dependencies.py
scripts/validate_docker_context.py
scripts/audit_docker_image.py
scripts/build_dataset_manifest.py
scripts/release_gate.py
tests/test_asset_governance.py
reports/DATASET_INVENTORY.md
reports/FOOTAGE_CLASSIFICATION_REPORT.md
reports/MODEL_DATA_PROVENANCE.md
reports/QUARANTINE_HASH_VERIFICATION.json
reports/DATASET_CLEANUP_REPORT.md
reports/DATASET_CLEANUP_ROLLBACK.md
outputs/provenance/              (index, per-collection hash lists, logs; local only)
outputs/packaging/               (simulated image audit; local only)
```

**Outside the repository:**

```
E:\badmitnton_quarantine\        (verified copies, manifests, audit log)
```

## 2. Undo the whole round

From the repository root, in Git Bash:

```
RB=outputs/stroke_classification/rollback/dataset_cleanup_20261110
cp -p "$RB/before/scripts/validate_licensing.py"   scripts/validate_licensing.py
cp -p "$RB/before/scripts/contact_stroke_tests.py" scripts/contact_stroke_tests.py
sed 's#\*\./#*#' $RB/SHA256_BEFORE.txt | sha256sum -c -      # .gitignore line: unchanged, OK
rm -rf .dockerignore Dockerfile .github/workflows/asset-governance.yml \
       config/asset_collections.json config/dataset_provenance.json \
       config/restricted_asset_hashes.json config/model_training_dependencies.json \
       config/docker_packaging_allowlist.json config/quarantine_manifest_digest.json \
       datasets packaging requirements src/asset_governance \
       scripts/scan_dataset_provenance.py scripts/quarantine_assets.py \
       scripts/verify_quarantine.py scripts/check_asset_dependencies.py \
       scripts/validate_docker_context.py scripts/audit_docker_image.py \
       scripts/build_dataset_manifest.py scripts/release_gate.py \
       tests/test_asset_governance.py reports/DATASET_INVENTORY.md \
       reports/FOOTAGE_CLASSIFICATION_REPORT.md reports/MODEL_DATA_PROVENANCE.md \
       reports/QUARANTINE_HASH_VERIFICATION.json reports/DATASET_CLEANUP_REPORT.md \
       outputs/provenance outputs/packaging
```

Before deleting `.github/`, check whether it holds other workflows. This round created only
`asset-governance.yml`.

## 3. Undo the quarantine (delete the copies)

Do this **before** step 2, while `src/asset_governance` still exists:

```
python scripts/verify_quarantine.py                 # must say VERIFIED: every original intact
python scripts/quarantine_assets.py discard-copies  # deletes E:\badmitnton_quarantine\<bucket>
```

`discard-copies` refuses to run if any original is missing or changed, or if any original was
removed. It never deletes an original. The audit log `quarantine_audit.log` is kept.

## 4. If originals were later removed with the owner's approval

To put them back:

```
python scripts/quarantine_assets.py restore                  # all
python scripts/quarantine_assets.py restore --asset-id <id>  # one
python scripts/verify_quarantine.py
```

`restore` copies each file back to its recorded original path, keeping its timestamp, and
re-hashes it. It never overwrites a different file.

## 5. Removal of originals (not done; needs the owner)

```
python scripts/quarantine_assets.py prepare-removal   # writes E:\badmitnton_quarantine\removal_plan.json
python scripts/quarantine_assets.py execute-removal \
       --plan E:\badmitnton_quarantine\removal_plan.json --approval <owner_approval.json>
```

The approval JSON must contain `plan_sha256` (copied from the plan), `approved_by`,
`approved_on` and `statement`. Before deleting each original, execution re-verifies that the
copy and the original still hash identically.

Read the plan's `code_references` first. Code in `src/stroke`, `badminton_dataset/scripts` and
other places reads these paths, and research scripts that need the footage will fail once it
is gone. They then have to point at the quarantine root, or the removal has to wait.

## 6. Verified during this round

**File rollback, drilled on a scratch copy** (2026-11-11):

1. The backups match `SHA256_BEFORE.txt`: 3 of 3 OK.
2. Before restoring, the two modified scripts fail the check, as expected, and `.gitignore` passes.
3. After the `cp -p` commands in section 2, all three files match their pre-change SHA-256.

The working tree itself was not rolled back.

**Quarantine rollback** was exercised on synthetic data by `tests/test_asset_governance.py`:

- test_07: removal refused without, or with a wrong, approval; restore back to identical bytes;
  undo allowed afterwards;
- test_06: a tampered copy is caught;
- test_08: a missing original is caught.

On the real quarantine only the read-only commands were run: `verify` and `plan`.
`discard-copies` and `restore` were not run on real data, because they are destructive or
unnecessary while every original is in place.
