# Round 006: container security audit

For the project owner and whoever operates the deployment. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, H2 and H3.

**Status: PENDING_DOCKER.** This is a static review of the files after this round's
owner-approved patches. No container ran.

| Control | Static finding after round 006 | Runtime check needed |
| --- | --- | --- |
| Non-root execution | `USER coach` (uid 10001) | `id` inside the container |
| Read-only root filesystem | `read_only: true` kept | `touch /app/x` fails |
| Writable volumes | **fixed (P08):** `appdata` at `/app/outputs`, `access` at `/data/access`, tmpfs `/tmp`; `/data/uploads` unused | write to each; nothing else writable |
| Health checks | Dockerfile `HEALTHCHECK` (Streamlit health); nginx `/healthz` | status `healthy` |
| Resource limits | **required (P05b):** compose refuses to start without values; values are the owner's (decision 15a) | `docker inspect` shows them |
| Graceful shutdown | `stop_grace_period` 60 s by default; running analyses are still lost on stop (R23) | stop during an analysis |
| Logs and secret handling | secrets via Docker secrets and an env file outside the repository; failure details go to the server log, not the page | search logs and `docker history` for secrets |
| Network exposure | app on the internal network only; nginx alone publishes 443 | `docker compose ps` |
| Capabilities | `cap_drop: [ALL]`, `no-new-privileges` | `docker inspect` |
| Dependencies | runtime lock upgraded (P10b); 43 pillow advisories remain (see `ROUND006_DEPENDENCY_SCAN.json`) | in-image scan |
| Restricted data | the image ships no footage, weights, datasets or tests (build-context audit); volumes start empty | image audit |

## H3: release configuration

| Area | State |
| --- | --- |
| Authentication | PENDING_CONFIGURATION |
| Authorization | least-privilege ADMIN applied (P11) |
| Tenant isolation | enforced at the service boundary |
| Upload isolation | per-upload staging |
| Storage persistence | P08 (application-level test only) |
| Resource limits | required, values pending |
| Backup integration | procedure tested on a synthetic volume (`ROUND006_BACKUP_RESTORE_TEST.md`), policy pending |
| Dependency security | partial (P10b) |
| Monitoring | none beyond health checks and logs |
| Logging | stdout plus the audit log |
| Health checks | configured |

**Not deployed anywhere, and not exposed publicly.**
