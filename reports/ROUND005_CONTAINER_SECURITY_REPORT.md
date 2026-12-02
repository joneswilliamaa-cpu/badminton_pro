# Round 005: container security report

For the project owner and whoever operates the deployment. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, D3 and D4.

**Status: PENDING_DOCKER.** This is a static review of `Dockerfile` and
`deploy/secure/docker-compose.yml`. No image was built or run. No setting was changed to make a
check pass. The two deployment fixes found are prepared patches awaiting decisions.

## 1. Static findings

| Control | Finding | State |
| --- | --- | --- |
| Non-root execution | `USER coach` (uid 10001, `nologin` shell) | configured |
| Read-only root filesystem | `read_only: true` in compose; `tmpfs /tmp` | configured, **but** see "Writable directories" |
| Writable directories | `/data/uploads` and `/data/access` are volumes. The app writes uploads, analyses, names and scoreboards under `/app/outputs`, which is neither writable nor a volume | **defect R17 (HIGH)**: patch P08, decision 19 |
| Capabilities | `cap_drop: [ALL]`, `no-new-privileges` | configured |
| Resource limits | none | **missing**: patch P05, decision 15a. Values proposed from measurements in `ROUND005_RESOURCE_LIMIT_PROPOSAL.md` |
| Health check | Dockerfile `HEALTHCHECK` every 30 s on `/_stcore/health`; nginx `/healthz` | configured |
| Graceful shutdown | default signal handling; running analyses are lost on stop | P05 adds `stop_grace_period` (default 60 s); in-flight analyses still need re-running (`ROUND005_MULTIUSER_RELIABILITY.md`) |
| Network exposure | app `expose: 8502` on `backend` (`internal: true`); only nginx publishes 443 | configured |
| Bind address | the app listens on `0.0.0.0:8502` **inside** the internal network: required so nginx can reach it; the network is the boundary, and nothing is published | reviewed, intended |
| Secret injection | Docker secrets (`proxy_shared_secret`, `access_roles`), an env file outside the repository for oauth2-proxy, certificates mounted read-only | configured; secrets never in the image (the build context excludes `secrets/`) |
| Logging | Streamlit stdout; access decisions in `/data/access/audit.jsonl` (opaque ids); failure detail goes to the server log, not the page (fixed this round) | configured |
| Persistent storage and backup | named volumes; no backup | decision 15b (`ROUND005_BACKUP_AND_RECOVERY_PLAN.md`) |
| Dependency vulnerabilities | lock-file scan: 60 distinct advisories in certifi, pillow, urllib3 | decision 21 (patch P10); in-image scan PENDING_DOCKER |
| Image provenance | base pinned by tag only; the OCI label records the base name | pin the base by digest at build time (build report §3) |
| Model weights | none in the image; runtime model guard refuses inference and the local model port while no model is PACKAGE_APPROVED | configured |

## 2. Build-context content (verified without an image)

`ROUND005_IMAGE_CONTENT_AUDIT.json` records the context validator's result and a scan of the
packaging manifest for:
- footage, BFMD or research data, checkpoints and model weights;
- credentials and development caches;
- temporary uploads and test fixtures.

This covers what can be **sent** to a build. It cannot prove what a built image contains: that
needs the image (§3).

## 3. On a Docker machine (to record in `reports/CONTAINER_SECURITY_VALIDATION.json`)

The release gate requires each of these as `PASS`, for the `commercial_production` image:

| Check | How |
| --- | --- |
| `non_root` | `docker run --rm --entrypoint id <image>` shows uid 10001 |
| `read_only_root_filesystem` | compose up; `touch /app/x` fails |
| `capabilities_dropped` | `docker inspect` shows CapDrop ALL, NoNewPrivileges |
| `no_published_app_port` | `docker compose ps` shows only nginx on 443 |
| `health_check` | the health status becomes `healthy` |
| `secrets_not_in_image` | `scripts/audit_docker_image.py` on `docker save` output finds no secret pattern; `docker history --no-trunc` shows no secret in a layer |
| `no_restricted_media_in_image` | the image audit finds no video, archive, checkpoint or dataset file |
