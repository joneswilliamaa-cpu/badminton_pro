# Round 005: identity provider options

For the project owner, who chooses the sign-in route, and whoever will configure it.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, C1.

**Status: PENDING_CONFIGURATION.** No provider is configured. This document does not choose one;
that is register decision 7.

## 1. What the code supports

The supported routes are read from `streamlit_app/security/identity.py` (modes chosen by
`BADMINTON_AUTH_MODE`), `deploy/secure/` and `scripts/check_auth_configuration.py`. No other
provider integration exists.

| Route | `BADMINTON_AUTH_MODE` | Who verifies the user | Status in code |
| --- | --- | --- | --- |
| **A. Authenticating reverse proxy** (nginx + oauth2-proxy + any OIDC provider) | `proxy` | oauth2-proxy verifies the provider's ID token; the app accepts identity headers only with the proxy's shared secret (constant-time compare, at least 32 characters) | complete; this is what `Dockerfile` and `deploy/secure/docker-compose.yml` are built for |
| **B. OIDC inside the app** (`st.login`, authlib) | `oidc` | authlib performs the code flow; the app re-checks issuer, audience, expiry, verified e-mail, role mapping and an optional role claim (`identity._check_claims`) | code complete; **cannot run here**: `authlib` is not installed and not in `requirements/runtime.lock.txt` |
| C. Local operator | `local` | nobody: one person on a loopback address | refused in a production deployment and on non-loopback addresses; not a sign-in route |

Any OIDC-compliant provider works behind route A: Microsoft Entra ID, Google, Keycloak, Okta,
Auth0 and so on. Which provider to use is a separate choice from which route.

## 2. Comparison

| Property | A. Reverse proxy | B. OIDC in the app |
| --- | --- | --- |
| Security model | Two layers. The app is reachable only on an internal network (`internal: true`, no published port); nginx overwrites and blanks identity headers. Even a direct request to the app needs the shared secret | One layer: the app process handles the code flow. Streamlit must be exposed (behind TLS) to receive the redirect |
| Token validation | oauth2-proxy: signature against the provider's keys (JWKS), issuer, audience (`OAUTH2_PROXY_OIDC_AUDIENCE_CLAIMS=aud`), expiry; unverified e-mail refused | authlib checks the signature; the app also checks issuer, audience and expiry |
| State and nonce | oauth2-proxy (CSRF cookie and state; nonce for OIDC) | authlib (state, nonce) |
| Role mapping | the app's role file (`BADMINTON_ACCESS_ROLES_FILE`); a user not listed cannot sign in | same file; plus an optional role claim (`BADMINTON_OIDC_ROLE_CLAIM`) that must agree and can never raise a role |
| Tenant identity | from the role file (`"tenant"` per user); **no tenant claim is read from tokens**; request headers cannot change it (tested) | same |
| Session lifecycle | proxy cookie: 8 h lifetime, refreshed every 30 min; app: absolute and idle limits per browser session (`BADMINTON_SESSION_MAX_SECONDS`, `BADMINTON_SESSION_IDLE_SECONDS`; defaults 8 h and 30 min) | Streamlit's identity cookie; the same app-side limits |
| Logout | `/oauth2/sign_out` clears the proxy cookie; `?rd=<provider end-session URL>` also ends the provider session | `st.logout` |
| Secrets | the proxy shared secret, the client secret and the cookie secret, as Docker secrets and an env file outside the repository | client secret and cookie secret in `.streamlit/secrets.toml` outside the repository |
| Operational complexity | three containers (nginx, oauth2-proxy, app), TLS certificates, one redirect URL at the provider | one process, but it must be reachable from browsers and needs `authlib` added to the locked runtime dependencies (a dependency change needing review) |
| Deployment requirements | Docker (PENDING_DOCKER), a public host name, TLS certificate | a TLS-terminating host for Streamlit, `authlib` in the image |
| Fit with the existing application | the image's default; the release gate's tenant check expects it | supported in code, untested end to end |
| Tested here | app-side checks with stand-in headers and claims (`test_auth_provider`, `test_service_boundary`, `test_secure_deployment`, `test_security_round005`) | app-side claim checks with hand-built claims only |

## 3. Facts that bear on the choice, without choosing

- Route A is the only route for which deployment files exist. It isolates the app from the
  internet even if the app had a sign-in defect.
- Route B adds a dependency (`authlib`) that is not in the runtime lock. Adding it is a change to
  the dependency manifest, which this round does not make.
- Neither route reads a tenant from the token. Tenants are assigned in the role file by whoever
  maintains it. Tenant-per-provider-group would need new code.
- ADMIN and OWNER currently have identical permissions (`policy.GRANTS`), because the ADMIN line
  removes `manage_users` and then adds it back. Before assigning roles, decide whether ADMIN
  should manage users (register decision 20).

## 4. What the owner decides

Register decision 7 has three parts:
1. the route (A or B);
2. the provider;
3. who maintains the role file.

Then follow `ROUND005_AUTH_CONFIGURATION_GUIDE.md`.
