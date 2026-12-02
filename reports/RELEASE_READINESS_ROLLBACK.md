# Release readiness rollback

For whoever needs to undo the release-readiness round of 2026-11-11 (seven-model runtime audit,
model packaging governance, Docker release readiness). Nothing was committed or pushed, so
`git` alone cannot restore the untracked files. This record can.

**Baseline:**

- HEAD `d516b481483891e650677688f77f74cbfb2548a5`;
- `git status` before the round: `outputs/stroke_classification/rollback/release_readiness_20261111/git_status_before.txt`
  (67 entries).

**Backups:** byte-exact copies of every file the round modified are under
`outputs/stroke_classification/rollback/release_readiness_20261111/before/`, at their repository
paths. Their original hashes are in `SHA256_BEFORE.txt` one level up.

**This round touched no source data:**

- no video, image, archive, dataset, label, quarantine copy, checkpoint or model weight;
- no rights, consent or approval record;
- no production flag file;
- no hash-pinned file.

`scripts/check_release_readiness.py production-flags` confirms the flag files are byte-identical
to HEAD.

## 1. Restore everything

```
sh outputs/stroke_classification/rollback/release_readiness_20261111/restore.sh .
```

**What the script does:**

1. Copies each backup back and checks the original SHA-256.
2. Deletes each created file, but only if the file still has the hash recorded below.
3. Stops at the first mismatch. A file edited after this record is never deleted.

**Note:** modified files listed before the mismatch have already been restored at that point. Fix
the mismatch, then run the script again; it is idempotent.

**Run records:** set `REMOVE_RUN_RECORDS=1` to also delete this round's run records (they are
evidence, so they are kept by default):

- `outputs/contact_stroke/regression_history/readiness_RUN_20261111T205704`
- `outputs/contact_stroke/regression_history/readiness2_RUN_20261111T225145`

## 2. Every changed file

17 modified and 22 created.

**To restore one file by hand:**

- modified: `cp -p <backup location> <path>`, then check `sha256sum <path>` against the original;
- created: `rm <path>`.

| Path | Change | Original SHA-256 | Backup location | New SHA-256 | Reason |
| --- | --- | --- | --- | --- | --- |
| `.dockerignore` | modified | `243bfa59580e3fa36daa0cce642308700787ada270431786a8e57a6b4b75b779` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/.dockerignore` | `e49da321b6261dc3c43311ab17bea01f837836af315ae3f72e556fbfafd35579` | source re-includes replaced by the generated import-closure block (358 files); docs/legal narrowed to DATASET_ATTRIBUTION.md |
| `.github/workflows/asset-governance.yml` | modified | `0dd1131ba23a03226fd6e2b8683f3c3d9d566c600aeedd0a7e5472694319489e` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/.github/workflows/asset-governance.yml` | `12878a9a9961cd9d82ac822fd02c53638975e6ee07d0d97f36170263f7701d92` | release-readiness tests, SBOM upload, image build log, container smoke, CI_NOT_RUN header |
| `Dockerfile` | modified | `0f953ea50a8eac0a2ae150a6bcd0dae0d6e3d6db0f0108ba6467b8d6d4378bf7` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/Dockerfile` | `4320775653c9b0c2e6eadeb8321ea996b0ddb4247bb4bc53be67b8c6ff5a1dc5` | base pinned to python 3.13.14 by digest; --no-deps install of the minimal lock + pip check; runtime guard on PYTHONPATH; commercial_production mode; offline HF; health check; /models volume removed; OCI labels |
| `config/docker_packaging_allowlist.json` | modified | `027b04b9f2e96cc9e3321252e709e3fcc9e90108b4e9293f0a5118fa0695dff0` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/config/docker_packaging_allowlist.json` | `7914c32f65900582e0908574adf01f17cdfe254a9dd4609f1920cfee86d237b4` | runtime_source (entry points, dynamic load sites, research patterns); private_records (3 rights records + 2 docs/legal registers); runtime guard and resolver included |
| `packaging/PACKAGING_MANIFEST.json` | modified | `fe9e27bf9e6d298f663f6e1bd567506a003a114f995e6d87cf02e1a3076e8e4f` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/packaging/PACKAGING_MANIFEST.json` | `bc5e12eff2ed918c5471922633e711cf241ce9dd16cd74f4c63d759ade479db9` | regenerated from the validated 422-file context |
| `requirements/runtime.lock.txt` | modified | `816947e00cabb495a16c90b2c762f6f8a9ac3fc5cbf9c3380e440a50359c7914` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/requirements/runtime.lock.txt` | `88b5a3ba8f6cab0c3e6270b2f579a9d9d40b05c41277f3cccdc0a3468dfd5f3d` | replaced by the 46-package application lock (the old full freeze is development.lock.txt) |
| `scripts/audit_docker_image.py` | modified | `1f7677a91310f4dd1c3529dc3b992bb50e77fd5be82cce0767535f5aeef06ed2` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/scripts/audit_docker_image.py` | `ae93fea59d14430c608bbfd745a1eb8631e8adefa66ef6e2ca6e938e7d7f2610` | Dockerfile-derived image config in the simulator; required counts and config printed |
| `scripts/contact_stroke_tests.py` | modified | `f295f7df9cb6c15290d61698ca86b367f313c06c7893eb1cee7e5c8046069e96` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/scripts/contact_stroke_tests.py` | `0da72b59f9510f44c3b4c5773b0363891daa8a5d113f180d5ecf50e4601c80a0` | tests/test_release_readiness.py added to the regression runner (file also holds earlier uncommitted user changes, kept) |
| `scripts/release_gate.py` | modified | `71353519cd9affeafec54bf8a1e047630362c6cfdfbf5627c6ade224a21da2ba` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/scripts/release_gate.py` | `c37a5174452f975a36a5810dcb3aa6529c64d965da4cd299707ad25367d13626` | model_registry, dependency_lock, production_flags, legal_approvals and sbom steps; validation_kind |
| `scripts/validate_docker_context.py` | modified | `ee3d109da0514aa000a9796e1d78364191a0c18007d48a01973217761717d795` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/scripts/validate_docker_context.py` | `a42891a8aa20ca797bb4fe6e3d4c8a934d6d9b2348279fedb8e7f05b5537c4af` | --registry and --write-dockerignore; closure and core-model summaries |
| `src/asset_governance/docker_context.py` | modified | `327d6d4aa8f6069abc6308e9aacc40c2cb8ba220c952237b0f5f81826f69b17f` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/src/asset_governance/docker_context.py` | `3bf6ea148f8cc4bace79860559bb5b7a4723c8b855ffacf709a8e6eeb5e85e05` | source-closure check; runtime model registry check; private records rejected |
| `src/asset_governance/image_audit.py` | modified | `5b7499e6bb922d68c41a343b12baa9763699f811a49ddb7e26f90018efcfe25d` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/src/asset_governance/image_audit.py` | `3eea700e8f1ebe246c803dd0863776bf45379bf1b71f4724a49f60791fed932e` | seven required counts; image configuration checks |
| `streamlit_app/dashboard/views/about.py` | modified | `8721dff5db633b7973ba263d6f93f5a094bd1d0ce810a0b9ca217eb5c5be848a` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/streamlit_app/dashboard/views/about.py` | `108e9f276df2327cd18b24836030c4b3de2317b3b32cfc68d9a698744a3926b4` | 'Runtime models' expander (policy availability and the core decisions) |
| `tests/test_asset_governance.py` | modified | `ff2b7defb79f1be8d7753e63d04e259dca3db528319eae80bf6d9fb9d0282a09` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/tests/test_asset_governance.py` | `fa44aa61221ea45c2f035a971c18b9d1b9e7c0c044404a897e98b80a41ab0c5f` | fixture and tests 11-16b adapted to the closure-based context (assertions not weakened) |
| `outputs/contact_stroke/regression_history/INDEX.json` | modified | `8a40536589d712771006bc208428a4bc8a62f282651d150d5b1d0403b4b93ba9` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/outputs/contact_stroke/regression_history/INDEX.json` | `61f76dd556db8322729875cc8f2a8a3a73c167b19cd885cf247e52334598085e` | two run records appended (readiness, readiness2) |
| `outputs/contact_stroke/test_results.json` | modified | `b330d61afc90fee15b51f8497d0fa52ed933c80e60ecdec10d8fb12bf00de58d` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/outputs/contact_stroke/test_results.json` | `9fe4c709d2ae7b8bdd8815dfade0df49e2031449d608340751cf28bbc83d9129` | written by the final full regression run |
| `outputs/contact_stroke/regression_history/CURRENT_RUN` | modified | `6cee2df221bc065e3cecc389afce67452e2434219efa495e6cf213c66f931fdf` | `outputs/stroke_classification/rollback/release_readiness_20261111/before/outputs/contact_stroke/regression_history/CURRENT_RUN` | `c53e0cee392b5335676e216f8f5d96ab1929e5786cc48c213e49a118ba5e78a5` | points at the final run when it is VALID_PASS |
| `config/runtime_model_registry.json` | created | none (new file) | none | `ba5ad94b4ef2d1ccbbf00dfb44803fcb062732459bc484bd26b55944b8d5270f` | runtime model registry (15 models) |
| `packaging/production_flags_baseline.json` | created | none (new file) | none | `cd0a81befc9ecae43e8f2d19d5b0fff036fbe3521e9adf52aabab99df9b926d5` | production-flag hash baseline (release-gate record, not packaged) |
| `packaging/runtime_guard/sitecustomize.py` | created | none (new file) | none | `2844d60d0c11da4ac9031d3ee7d32deb4811d2853b8acc8ed95f516a879cb667` | installs the runtime model guard |
| `src/asset_governance/model_policy.py` | created | none (new file) | none | `22eb5c6f0bc2aa1610cb8b20f63facdb4c9d26cb90567d2950c7383cf6298116` | ModelPackagingPolicy |
| `src/asset_governance/model_guard.py` | created | none (new file) | none | `54da987616d26dca787a88af311bcb197ade5db965a2828e46b78a7d5f0b46ca` | runtime model guard |
| `src/asset_governance/source_closure.py` | created | none (new file) | none | `29ab4ed669084dcd1772d7602252342fdf2917e5bd4c53dc956e24b4b4900127` | import-closure resolver |
| `scripts/check_release_readiness.py` | created | none (new file) | none | `251a63245cf0e4e1167bfdce15ca47e2b7d80530d3c7638f79f4bffdd74b54ae` | registry, lock, flags, approvals and SBOM checks |
| `tests/test_release_readiness.py` | created | none (new file) | none | `1a11d9b4294a476f677b8e507ed6c0659de396501af816b851437e6a629c6a6e` | 21 tests |
| `requirements/runtime.in` | created | none (new file) | none | `d47a9a09bc76b11c6d31caf3ec13cd2f7b1ebd9c2853d7d187cfebc2cf45f59b` | runtime roots |
| `requirements/inference.in` | created | none (new file) | none | `b0e5d072e8ed1ff1b86c76d72855f78d60db0532d032cd1fa2ed7380deed842a` | inference roots |
| `requirements/inference.lock.txt` | created | none (new file) | none | `e775b956685a0a77fa373b107f6d0f70a8141bc00e1679dd72a4273b952bcb4c` | inference lock (95) |
| `requirements/training.in` | created | none (new file) | none | `729f56c3853dfb386cabfb4afa772564c563485ab5f328fc69af326e29c4a65f` | training roots |
| `requirements/training.lock.txt` | created | none (new file) | none | `9fa61ad010b59ba4f900bcc5cc48f6a30bea837234f5f90a51b035403e007c38` | training lock (98) |
| `requirements/development.in` | created | none (new file) | none | `3954831133835a2bf4ad3f4ebec55529cf213c021e46a406bdc8e7067b2f3aad` | development roots |
| `requirements/development.lock.txt` | created | none (new file) | none | `8d949ea2ff7468fa571f0914e84816f4ffe36133b29922e389a8b1ce686cd3f6` | the previous full freeze, byte-preserved under a corrected header |
| `reports/RUNTIME_MODEL_INVENTORY.md` | created | none (new file) | none | `62d3bc26dda1b92b9e02fc8e748ac8ac2601f909f8608eeae768629100fb6db5` | report |
| `reports/RUNTIME_MODEL_PACKAGING_DECISIONS.md` | created | none (new file) | none | `4558c14e2a4fbd66668d669a4e6250248f8b45de2f563cb2ee35044d8366a2ae` | report |
| `reports/MODEL_REPLACEMENT_READINESS.md` | created | none (new file) | none | `7b9ff36eff5203325f9e2d01876b26bccc34355be01a4c4739e95a5672786143` | report |
| `reports/PRODUCTION_DEPENDENCY_AUDIT.md` | created | none (new file) | none | `43db404d550498afd60347de53c59317dce9e41df1f1cfef9af056e66371ab04` | report |
| `reports/DOCKER_IMAGE_AUDIT.md` | created | none (new file) | none | `0b8859b613cfa89868516559aaf10dd50aaee1d22d89ab4f7591a8325c871ca5` | report |
| `reports/RELEASE_READINESS_REPORT.md` | created | none (new file) | none | `5039537632a1df24426f0bcae13dd5ced944bf869bb9ae7d5418ad769055e6f3` | report |
| `reports/RELEASE_READINESS_ROLLBACK.md` | created | none (new file) | none | (this file) | this record; remove by hand |

**Notes:**

- `scripts/contact_stroke_tests.py` held uncommitted user changes before this round. Its backup
  keeps them, so restoring it returns the user's version, not HEAD's.
- `config/production_flags_baseline.json` existed only during this round. It was moved to
  `packaging/production_flags_baseline.json` (listed above), so it needs no restore.
- `outputs/contact_stroke/test_results.json` was overwritten by the first full run of this round.
  It was restored from the previous current run before the final run, and its original is the
  backup above.

## 3. Rollback drill

**ROLLBACK_VERIFIED.** On a scratch copy of the 38 affected files (current state), `restore.sh` ran with exit 0: 17 of 17 modified files restored and verified against their original SHA-256, 21 of 21 created files removed. A second copy with one created file edited afterwards stopped with HASH MISMATCH and deleted nothing: yes. Output: `rollback: restored 17 files, removed 21 created files`.
