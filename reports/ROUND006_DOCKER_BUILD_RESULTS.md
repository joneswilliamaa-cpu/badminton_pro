# Round 006: Docker build results

For the project owner and whoever builds the production image. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, H2.

## 1. Status: PENDING_DOCKER

**No image was built, inspected or run.** Nothing in this round reports or implies a build. There
are no image digest, build log, container test or reproducibility comparison.

## 2. What changed in the build inputs this round (owner-approved)

| Input | Change | Patch / decision |
| --- | --- | --- |
| `Dockerfile` | creates `/app/outputs` owned by `coach`; declares it a volume | P08 / 19 |
| `deploy/secure/docker-compose.yml` | `appdata` volume at `/app/outputs`; staging on that volume; **required** `APP_CPU_LIMIT` and `APP_MEMORY_LIMIT` (no values chosen); `stop_grace_period` default 60 s | P08 / 19, P05b / 15a |
| `requirements/runtime.lock.txt` | certifi 2026.10.18, urllib3 2.8.0, pillow 12.3.0 | P10b / 21 (`ROUND006_DEPENDENCY_UPGRADE_PLAN.md`) |
| Build context | regenerated after the last code change (`.dockerignore` + `PACKAGING_MANIFEST.json`) | — |

Statically verified: the compose file parses as YAML. In the app service:
- `read_only: true`, `tmpfs: /tmp`;
- the volumes are `uploads:/data/uploads`, `access:/data/access` and `appdata:/app/outputs`;
- limits are set as required variables;
- no published port; the service is on the internal `backend` network only.

(`test_storage_round006` 01 and 02; `test_secure_deployment`.)

## 3. Procedure (unchanged steps from round 005, plus the new checks)

1. `python -X utf8 scripts/validate_docker_context.py` must print `build context: ACCEPTED`.
2. Build with the base image pinned by digest:
   `DOCKER_BUILDKIT=1 docker build --pull --no-cache -t badminton-ai-coach:<tag> .`.
   Record:
   - the image digest;
   - the base digest;
   - the build arguments, without secrets;
   - the log.
3. Build a second time and compare image config and layers. Explain any difference other than
   timestamps.
4. Inspect: `scripts/audit_docker_image.py` on `docker save` output; `pip check` and a
   vulnerability scan inside the image.
5. **New (P08):** start with compose. Then:
   - upload a generated synthetic clip and analyse it;
   - `docker compose restart app`;
   - confirm the upload, analysis, names and ownership are still there and still per tenant;
   - confirm `touch /app/x` fails while `/app/outputs` is writable;
   - confirm the container cannot write anywhere else.
6. **New (P05b):** confirm `docker compose up` refuses to start without `APP_CPU_LIMIT` /
   `APP_MEMORY_LIMIT`, and that `docker inspect` shows the limits once they are set.
7. **New (R17 follow-up):** confirm that Streamlit and libraries do not fail on the read-only
   home directory. If they do, set `HOME`, `MPLCONFIGDIR` and `XDG_CACHE_HOME` to `/tmp`.
8. Record `reports/DOCKER_IMAGE_VALIDATION.json` (`deployment_mode: commercial_production`,
   `image_digest`), `reports/CONTAINER_SECURITY_VALIDATION.json` and
   `reports/DOCKER_PIP_CHECK.json`. The release gate reads them.
