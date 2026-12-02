# Round 004: deployment security audit

For the project owner and whoever operates the deployment. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, G2. Static review of `Dockerfile` and `deploy/secure/`;
no container was run (PENDING_DOCKER). No deployment setting was changed this round.

| Area | Finding | Status |
| --- | --- | --- |
| Network binding | the app listens on `0.0.0.0:8502` **inside** a network marked `internal: true` with no published port; only nginx publishes 443. Binding the app to 127.0.0.1 in its container would make it unreachable by the proxy. The boundary is the network | acceptable as designed |
| Local development binding | `.streamlit/config.toml` binds 127.0.0.1 | acceptable |
| TLS termination | nginx, TLS 1.2 and 1.3, session tickets off, HSTS one year | configured; certificates are yours to supply (PENDING_CONFIGURATION) |
| Reverse-proxy trust | identity headers overwritten or blanked by nginx; shared-secret proof required by the app; the backend network has no route to the internet | acceptable |
| Authentication | `ROUND004_AUTHENTICATION_AUDIT.md` | PENDING_CONFIGURATION |
| Authorization and tenant isolation | enforced at the service boundary in every production or multi-user process (`ROUND004_TENANT_ISOLATION_AUDIT.md`) | PARTIAL (no real provider) |
| Rate limits | nginx: sign-in 5 requests/min per address, general 20/s with burst 60 | configured |
| Upload limits | nginx `client_max_body_size 2048m`; Streamlit `maxUploadSize 2048`; the staging service enforces the same maximum and refuses oversize streams | consistent |
| Resource limits | **none set** in compose (no CPU or memory limits) | finding: LOW to MEDIUM. Add `deploy.resources.limits` once a host size is chosen |
| Persistent data | two named volumes (uploads, access); the app filesystem is read-only otherwise | acceptable |
| Backup and recovery | no backup procedure for the two volumes is documented | finding: MEDIUM, owner action |
| Logging and audit | access decisions logged to `audit.jsonl` with opaque ids (no e-mail, token or secret, tested); nginx access log on | acceptable |
| Graceful shutdown | Streamlit and nginx default signal handling; analysis runs in progress are lost on stop | finding: LOW; document for operators |
| Content Security Policy | `script-src 'unsafe-inline' 'unsafe-eval'` (Streamlit requires them); `frame-ancestors 'none'` | accepted limitation; output encoding is the XSS control |
| Security headers | nosniff, DENY framing, no-referrer, permissions policy | configured |
| Public exposure | none by this round; nothing was started | n/a |

Findings that need you are listed in `ROUND004_OWNER_ACTION_REQUIRED.md`. None of them was
changed to make a check pass.
