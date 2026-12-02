# Docker image audit

For release engineers and whoever builds the image on a Docker-enabled machine. Audit date:
2026-11-11.

## 1. Status

| Item | Status |
| --- | --- |
| Docker on this machine | **not available**: no `docker`, Podman, nerdctl, buildah or WSL; Docker Desktop not installed |
| Real image built | **NO: PENDING_DOCKER** |
| Image ID / digest | none (no image exists) |
| Build context validated | **YES**: 422 files, 1,468 excluded, 0 symlinks, ACCEPTED |
| Simulated image audited | **YES, CLEAN**: the app layer plus a config derived from the Dockerfile; `"simulated": true` |
| Clean-environment run of the packaged tree | **YES**: 25 of 25 views render, inference reported unavailable, guard active |
| CI | **CI_NOT_RUN**: nothing was pushed; the workflow was validated locally only |
| SBOM | generated (CycloneDX 1.5) from the lock; not from a built image |

No software was installed to get around the missing Docker.

## 2. The build context, recomputed from the filesystem

The context was resolved again from the disk with Docker's `.dockerignore` rules. The old manifest
was not trusted.

| Part | Files |
| --- | ---: |
| Python source: exactly the import closure of the entry points | 358 |
| Configuration: `config/*.json` and `*.yaml` minus the denied records (48), and `streamlit_app/config/dashboard_config.yaml` | 49 |
| Streamlit CSS, `.streamlit/config.toml`, schemas | 6 |
| Notices: LICENSE, NOTICE, `docs/legal/DATASET_ATTRIBUTION.md`, the three COURTSIDE files (licence, README, integration audit), the BST licence text | 7 |
| `requirements/runtime.lock.txt`, `packaging/PACKAGING_MANIFEST.json` | 2 |
| **Total** | **422** (manifest lists 421 + itself) |

**Changes since the previous round (689 files):**

1. **Source by closure, not wildcard.** `.dockerignore` no longer re-includes `src/**/*.py`,
   `streamlit_app/**/*.py` and the like. Its generated block lists the 358 closure files one per
   line, and `scripts/validate_docker_context.py` fails if a packaged `.py` is outside the closure
   or a closure file is missing. **275 previously packaged files were unreachable** from the
   dashboard. Among them:
   - research, annotation and retired modules;
   - the COURTSIDE orchestrator, which runs models;
   - the old technical dashboard.
2. **A runtime file was missing.** `scripts/resolve_player_identity.py` is loaded by file path by
   `doubles_slot_service.py` and `identity_review_service.py`. The previous image would have failed
   in those views. It is now an entry point.
3. **Dynamic loads are reviewed.** All 8 file-path imports and subprocess calls in the closure are
   recorded with a decision in the allowlist (`runtime_source.dynamic_load_sites`). A new one fails
   the validator until it is reviewed.
   - `scripts/analyse_video.py` (the perception subprocess) is **not packaged**. It would run
     unapproved models, and the eligibility gate refuses every upload before it starts.
4. **Research code is kept out, twice over.** The previous round's research exclusions were
   re-checked against the actual paths:
   - the four doubles research modules;
   - `court_side_validation.py`;
   - `config/*research*.json`.

   All are excluded by `.dockerignore` and by the deny list. In addition, any file matching
   `runtime_source.research_only_patterns` fails the build.
5. **The runtime model guard is in the image** (`packaging/runtime_guard/sitecustomize.py` and
   `src/asset_governance/model_guard.py`), with the registry.
6. **The registry is packaged; the flag baseline is not.** `config/runtime_model_registry.json` is
   in the image. The production-flag baseline is a release-gate record and lives at
   `packaging/production_flags_baseline.json`, outside the image. It was first written to
   `config/`, where it named the four-player adapter's config file: that tripped the adapter's
   isolation scan (test 14) in the first full run of this round.
7. **Personal data is out.** The first context of this round packaged all of `docs/legal/*.md`,
   including the contributor IP register (5 e-mail addresses) and the ownership decision register
   (1). No packaged code reads them. The include is narrowed to `docs/legal/DATASET_ATTRIBUTION.md`
   (the notice the CC BY sources require), and both registers are now `private_records`: the
   context validator and the image auditor fail if either reaches an image (test 17).

**Still excluded by default deny:**

- videos, images, archives and raw datasets;
- annotation exports and the quarantine;
- every checkpoint and feature cache;
- the five private records: three rights records (`config/footage_rights_declaration.json`,
  `stroke_video_rights_registry.json`, `video_dedup_registry.json`) and the two `docs/legal`
  registers that name people;
- the consent and IP-assignment templates (records for the owner, not notices);
- uploads, outputs and local databases;
- tests, caches, logs, `.env` files, keys and `.git`.

## 3. The Dockerfile

| Property | Value |
| --- | --- |
| Base | `python:3.13.14-slim-bookworm@sha256:67a1e1f215ccda113cfc024e8639049257e88f273898f595b61476d128d387e8` (patch release and digest pinned) |
| Stages | `deps` (venv, `pip install --no-deps -r requirements/runtime.lock.txt`, `pip check`) → `verify` (staged tree must equal the manifest) → `runtime` |
| Copied into the runtime | `/opt/venv` and the verified `/app` tree only; no `COPY .` into the runtime stage |
| User | `coach`, uid 10001, non-root |
| Port | 8502 |
| Health check | `GET http://127.0.0.1:8502/_stcore/health` every 30 s |
| Mode | `BADMINTON_DEPLOYMENT_MODE=commercial_production`; `PYTHONPATH=/app/packaging/runtime_guard`; `HF_HUB_OFFLINE=1`; `TRANSFORMERS_OFFLINE=1`; `TORCH_FORCE_WEIGHTS_ONLY_LOAD=1` |
| Volumes | `/data/uploads`. The previous `/models` volume was removed: no model may be mounted. |
| Labels | OCI title, revision (`VCS_REF` build argument), base name, description |
| Build secrets | none |
| Models | none. The image installs no model-inference package. |

## 4. Image audit

`scripts/audit_docker_image.py` applies the layers of a `docker save` archive in order, honouring
whiteouts. It then audits the final filesystem and the image configuration.

**Result of the simulation:** one app layer of the 422 context files, plus a configuration parsed
from the Dockerfile's final stage.

```
restricted_media_files          = 0
restricted_media_hashes         = 0
unknown_provenance_media_files  = 0
unapproved_checkpoints          = 0
research_only_code_files        = 0
private_rights_records          = 0
credentials                     = 0
config: user coach, port 8502/tcp, health check present, mode commercial_production, guard on PYTHONPATH
image audit: CLEAN (SIMULATED)
```

**What the simulation does not cover:** the base image layers and the installed Python
environment. Inside those layers it cannot check for stray media, credentials or package-bundled
archives. Only a real build covers them, so `REAL_IMAGE_VERIFIED` stays **NO**.

**The auditor's failure modes:** `tests/test_release_readiness.py` test 17 checks each one on
synthetic images (each makes the image fail):

- research code under `/app`;
- a private rights record, and each of the two `docs/legal` registers;
- a private key;
- an unknown-provenance image;
- a root user;
- a missing health check;
- a missing production mode;
- a secret in the image environment;
- a missing image configuration.

The previous round's test 15 still covers videos, restricted hashes, checkpoints, unlisted files,
a missing manifest and whiteouts.

## 5. Running the packaged tree without Docker

This test stands in for "the application starts without unauthorised models".

**Setup:**

- the 421 manifest files copied to a scratch folder (`--verify-staged`: MATCHES);
- a clean venv with only the runtime lock installed (no torch);
- `BADMINTON_DEPLOYMENT_MODE=commercial_production`, with the guard on `PYTHONPATH`.

**Result:**

- The guard reported "inference unavailable: 0 of 7 core model roles are permitted in
  commercial_production".
- 346 of 352 modules imported. The 6 that did not are the torch model modules, which are lazy in
  every service.
- **All 25 dashboard views rendered with 0 exceptions.** The About page shows the
  inference-unavailable warning.
- The guard refused 2 attempts: the AI coach probing the local Ollama port. The coach then
  reported its model as absent.

**In the development tree with torch installed:** the served contact and stroke loaders report
`MODEL_PACKAGING_REFUSED` under the guard, and still load in development mode (test 11).

## 6. Commands for a Docker-enabled machine

From a checkout of the exact commit, in POSIX shell:

```
python scripts/validate_docker_context.py --write-dockerignore           # no change expected
python scripts/validate_docker_context.py --write-manifest --public-log  # must say ACCEPTED
docker build --pull --build-arg VCS_REF=$(git rev-parse HEAD) -t badminton-ai-coach:$(git rev-parse --short HEAD) . 2>&1 | tee build.log
docker image inspect badminton-ai-coach:$(git rev-parse --short HEAD) --format '{{.Id}} {{json .RepoDigests}}'
docker save badminton-ai-coach:$(git rev-parse --short HEAD) -o image.tar
python scripts/audit_docker_image.py --image-tar image.tar --report image_audit.json    # must say CLEAN
docker run -d --name coach -p 8502:8502 badminton-ai-coach:$(git rev-parse --short HEAD)
docker inspect -f '{{.State.Health.Status}} {{.Config.User}}' coach        # healthy coach
docker logs coach 2>&1 | grep "inference unavailable"
docker exec coach id -u                                                    # 10001
docker rm -f coach
python scripts/release_gate.py --out release_artifact.json --image-audit image_audit.json
```

The CI workflow (`.github/workflows/asset-governance.yml`, job `image`) runs the same sequence. It
adds a refusal check: a dummy `.pt` file is mounted and opening it in the running container must
fail.

**If any required count is nonzero, the image fails.** Do not add exclusions to make it pass. Find
how the file reached the image.
