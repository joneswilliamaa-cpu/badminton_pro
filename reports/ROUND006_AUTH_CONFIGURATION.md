# Round 006: authentication configuration

For whoever configures sign-in. Date: 2026-11-20. Task BADMINTON-PRODUCTION-READINESS-006, B1.

**No provider is chosen; that is the owner's decision 7.** Only settings the code reads are
listed. The full per-route tables are in `ROUND005_AUTH_CONFIGURATION_GUIDE.md`. This page maps
the brief's field list onto the actual names.

Never put a secret in the repository, a report, a log or a chat.
`scripts/check_auth_configuration.py` reports each secret only as present or absent, with its
length.

| Brief field | Route A (proxy, the deployed route) | Route B (in-app OIDC) | Secret? |
| --- | --- | --- | --- |
| OIDC issuer | `OAUTH2_PROXY_OIDC_ISSUER_URL` | `BADMINTON_OIDC_ISSUER` + `[auth] server_metadata_url` | no |
| Client ID | `OAUTH2_PROXY_CLIENT_ID` | `[auth] client_id` | no |
| Client secret | `OAUTH2_PROXY_CLIENT_SECRET` (env file outside the repository) | `[auth] client_secret` | **yes** |
| Audience | `OAUTH2_PROXY_OIDC_AUDIENCE_CLAIMS=aud` (the client id) | `BADMINTON_OIDC_AUDIENCE` | no |
| Redirect URI | `OAUTH2_PROXY_REDIRECT_URL` (`https://<host>/oauth2/callback`) | `[auth] redirect_uri` | no |
| Role claim | not used: the role comes from the role file | `BADMINTON_OIDC_ROLE_CLAIM` (optional; must agree with the role file; never raises a role) | no |
| Tenant claim | **not supported**: the tenant comes from the role file | **not supported** | — |
| Session signing secret | `OAUTH2_PROXY_COOKIE_SECRET` | `[auth] cookie_secret` | **yes** |
| Trusted proxy | `BADMINTON_AUTH_PROXY_SECRET_FILE` (shared secret, at least 32 characters, Docker secret); nginx overwrites `X-Auth-Request-Email` | — | **yes** |
| Role mapping | `BADMINTON_ACCESS_ROLES_FILE` (Docker secret `access_roles`) | same | confidential |
| Session limits | `BADMINTON_SESSION_MAX_SECONDS`, `BADMINTON_SESSION_IDLE_SECONDS` | same | no |
| Mode | `BADMINTON_AUTH_MODE=proxy` | `BADMINTON_AUTH_MODE=oidc` | no |

The configuration check today reports PENDING_CONFIGURATION, with 5 items missing:
- sign-in mode;
- proxy shared secret;
- role mapping file;
- oauth2-proxy provider settings;
- TLS certificate.

Round 006 changed one thing relevant to role mapping: ADMIN no longer manages users (P11), so
give user-management duties to an OWNER account.
