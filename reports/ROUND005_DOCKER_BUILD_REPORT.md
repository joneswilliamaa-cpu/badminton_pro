# Round 005: Docker build report

For the project owner and whoever builds the production image. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, D2 and D5.

## 1. Status: PENDING_DOCKER

| Item | Result |
| --- | --- |
| Image built | **no**: there is no container runtime on this machine (`ROUND005_DOCKER_ENVIRONMENT_AUDIT.md`) |
| Image digest, base image digest, build logs, smoke tests | none exist |
| Reproducibility (two builds compared) | not possible |
| Simulated build | **none**: no build result is reported or implied anywhere in this round |

## 2. What was verified without Docker

| Check | Result | Evidence |
| --- | --- | --- |
| Approved build context (deny by default, allowlisted runtime closure only) | **ACCEPTED** by `scripts/validate_docker_context.py`, run after this round's last code change | `ROUND005_IMAGE_CONTENT_AUDIT.json` |
| `.dockerignore` | regenerated from the import closure (`--write-dockerignore`) | same |
| Packaging manifest | regenerated (`--write-manifest`); every packaged file hashed | `packaging/PACKAGING_MANIFEST.json` |
| Runtime dependency manifest | `requirements/runtime.lock.txt`: 46 exact pins, **3 with published advisories** | `ROUND005_DEPENDENCY_SCAN.json` |
| Dockerfile structure | multi-stage (dependencies, verify, runtime); verify stage re-runs the context validator inside the build; runtime runs as uid 10001 (`coach`) | static review |
| Base image | `python:3.13.14-slim-bookworm` (label `org.opencontainers.image.base.name`) | Dockerfile. **Pin it by digest at build time**, because a tag can move |
| Writable storage in the compose deployment | **defect found**: the app writes under `/app/outputs`, which is read-only in compose and is not a volume (R17, HIGH, static) | patch P08 (decision 19) |

## 3. Procedure for a machine with Docker

Every step records evidence; none may be skipped and reported as passed.

1. **Context:**
   - `python -X utf8 scripts/validate_docker_context.py` must print `build context: ACCEPTED`.
   - Then `--write-manifest`, after backing up the manifest, which embeds a timestamp.
2. **Decisions first:**
   - apply or reject P08 (data volume), P05 (limits) and P10 (dependency upgrades) by decision;
   - rerun the full regression after any of them.
3. **Build:**
   - Pin the base by digest: `--build-arg` or edit `FROM python:3.13.14-slim-bookworm@sha256:<digest>`.
   - Build with `DOCKER_BUILDKIT=1 docker build --pull --no-cache -t badminton-ai-coach:<tag> .`.
   - Record:
     - the image digest (`docker image inspect --format '{{.Id}}'`);
     - the base image digest;
     - the build arguments, **without secrets**;
     - the full build log.
4. **Reproducibility:**
   - Build a second time from the same commit and lock with `--no-cache`, and compare the image
     config (`docker image inspect`) and the layer list.
   - Expected differences: layer timestamps and the manifest's `generated_at`. Python bytecode
     is not written (`PYTHONDONTWRITEBYTECODE=1`).
   - Any other difference must be explained.
5. **Inspect** (`ROUND005_CONTAINER_SECURITY_REPORT.md` §3):
   - `python scripts/audit_docker_image.py` on a `docker save` tar;
   - `pip check` and an image vulnerability scan inside the image.
6. **Smoke test:**
   - Start with compose on an internal network.
   - Check `/healthz` and `/_stcore/health`.
   - Sign in with a test account.
   - Upload a generated synthetic clip, analyse it, and restart the stack; the data must still be
     there (this verifies P08).
   - Stop and check that shutdown is graceful.
7. **Record:** the owner or operator writes:
   - `reports/DOCKER_IMAGE_VALIDATION.json`: `result`, `deployment_mode: commercial_production`,
     `image_digest: sha256:...`;
   - `reports/CONTAINER_SECURITY_VALIDATION.json`: the seven checks the release gate names;
   - `reports/DOCKER_PIP_CHECK.json`: `result`, `vulnerability_scan`.

   The release gate reads these files, and a development build is refused.

Do not expose the deployment publicly while testing.
