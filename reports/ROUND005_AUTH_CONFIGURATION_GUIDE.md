# Round 005: sign-in configuration guide

For whoever configures sign-in for a shared deployment of the coach dashboard.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, C2.

**Never put a secret in the repository, a report, a screenshot, a test fixture or a chat
message.** Every secret below lives in a file outside the repository (`deploy/secure/secrets/`,
which is not committed) or in the platform's secret store. `scripts/check_auth_configuration.py`
reports each secret only as "present (N characters)" or "absent".

Only settings the code actually reads are listed (`identity.py`, `boundary.py`, `guard.py`,
`upload_staging.py`, `deploy/secure/*`).

## 1. Application settings (both routes)

| Variable | Meaning | Secret? | Default / note |
| --- | --- | --- | --- |
| `BADMINTON_DEPLOYMENT_MODE` | `commercial_production`, `production` or `multi_user` turns on deny-by-default access checks at the service boundary and refuses `local` mode | no | the image sets `commercial_production`; an unknown value resolves to enforced |
| `BADMINTON_AUTH_MODE` | `proxy` (route A) or `oidc` (route B) | no | unset gives the closed page |
| `BADMINTON_ACCESS_ROLES_FILE` | JSON file mapping each allowed e-mail to `{"role", "tenant"}`; roles OWNER, ADMIN, COACH, ANALYST, VIEWER (`deploy/secure/access_roles.example.json`) | treat as confidential (it lists people) | an account not listed cannot sign in |
| `BADMINTON_SESSION_MAX_SECONDS` | absolute session limit per browser session | no | 28800 (8 h) |
| `BADMINTON_SESSION_IDLE_SECONDS` | idle limit per browser session | no | 1800 (30 min) |
| `BADMINTON_ENFORCE_ACCESS` | force enforcement on outside production; `0` is refused in production | no | — |
| `BADMINTON_SERVER_IMPORT_DIR` | the only folder from which a server-side file may be adopted in production | no | unset: nothing adoptable |
| `BADMINTON_OWNERSHIP_REGISTRY` | who owns which analysis | no | compose: `/data/access/ownership.json` |
| `BADMINTON_ACCESS_AUDIT_LOG` | access decisions (opaque user ids only; no e-mail, token or secret, tested) | no | compose: `/data/access/audit.jsonl` |
| `BADMINTON_UPLOAD_STAGING_DIR` | upload staging folder | no | see patch P08 (it must be on the same volume as the stored uploads) |

## 2. Route A: reverse proxy (`BADMINTON_AUTH_MODE=proxy`)

| Setting | Where | Meaning | Secret? |
| --- | --- | --- | --- |
| `BADMINTON_AUTH_PROXY_SECRET_FILE` (or `BADMINTON_AUTH_PROXY_SECRET`) | app | the shared secret nginx adds to every request; at least 32 characters | **yes**: Docker secret `proxy_shared_secret` |
| `OAUTH2_PROXY_PROVIDER` | `secrets/oauth2_proxy.env` | `oidc` | no |
| `OAUTH2_PROXY_OIDC_ISSUER_URL` | same | the issuer exactly as in the provider's discovery document. The discovery URL is `<issuer>/.well-known/openid-configuration`, and the JWKS endpoint is read from it | no |
| `OAUTH2_PROXY_CLIENT_ID` | same | this application's client id (also the token audience) | no |
| `OAUTH2_PROXY_CLIENT_SECRET` | same | the client secret the provider issued | **yes** |
| `OAUTH2_PROXY_COOKIE_SECRET` | same | 32 random bytes, base64 | **yes** |
| `OAUTH2_PROXY_REDIRECT_URL` | same | `https://<public host>/oauth2/callback`, registered at the provider as the only redirect URI | no |
| `OAUTH2_PROXY_OIDC_AUDIENCE_CLAIMS` | same | `aud`: the token must be for this client | no |
| `OAUTH2_PROXY_WHITELIST_DOMAINS` | same | the public host only (post-sign-in redirects) | no |
| `ALLOWED_EMAIL_DOMAIN` | compose | e-mail domain allowed to sign in (oauth2-proxy) | no |
| `SERVER_NAME`, `certs/fullchain.pem`, `certs/privkey.pem` | compose / nginx | public host and TLS certificate | private key: **yes** |
| `APP_TAG`, `OAUTH2_PROXY_TAG`, `NGINX_TAG` | compose | exact image tags pinned with digests | no |

Cookie flags are set in compose: Secure, HttpOnly, SameSite=Lax, 8 h expiry, 30 min refresh.
Trusted-proxy configuration: nginx overwrites `X-Auth-Request-Email` from the auth check and
blanks `X-Auth-Request-User`, `X-Forwarded-Email` and `X-Forwarded-User`. The app ignores any
tenant or role header.

## 3. Route B: OIDC in the app (`BADMINTON_AUTH_MODE=oidc`)

| Setting | Where | Meaning | Secret? |
| --- | --- | --- | --- |
| `[auth] server_metadata_url` | `.streamlit/secrets.toml` (outside the repository) | the provider's discovery URL | no |
| `[auth] client_id` | same | client id | no |
| `[auth] client_secret` | same | client secret | **yes** |
| `[auth] cookie_secret` | same | Streamlit's identity cookie signing secret | **yes** |
| `[auth] redirect_uri` | same | `https://<host>/oauth2callback`, registered at the provider | no |
| `BADMINTON_OIDC_ISSUER` | app env | the exact `iss` the app accepts | no |
| `BADMINTON_OIDC_AUDIENCE` | app env | the exact `aud` (client id) the app accepts | no |
| `BADMINTON_OIDC_ROLE_CLAIM` | app env | optional claim that must carry the same role as the role file | no |

Route B also needs `authlib` added to the runtime dependencies. That is a manifest change and
needs the owner's approval.

**Tenant claim:** not supported by either route. The tenant comes from the role file.

## 4. Checking the configuration (never prints a secret)

```
python -X utf8 scripts/check_auth_configuration.py --oauth2-proxy-env deploy/secure/secrets/oauth2_proxy.env --certs deploy/secure/certs
python -X utf8 scripts/check_auth_configuration.py ... --probe    # fetches the issuer's public discovery document
```

The check reports one of:
- PENDING_CONFIGURATION, while anything is missing. It reports 5 missing items today: sign-in
  mode, proxy shared secret, role mapping file, oauth2-proxy provider settings, TLS certificate.
- CONFIGURED_UNVERIFIED, once everything is present.
- INVALID.

It cannot verify a sign-in. Real sign-in is a person's job: see
`ROUND005_AUTHENTICATION_VALIDATION.md` §4.

## 5. Order of work

1. Choose the route and provider (decision 7).
2. Register the client with the provider, with one exact redirect URI.
3. Write `secrets/oauth2_proxy.env`, the proxy secret and the role file. **Do not paste any of
   them into a conversation with an assistant.**
4. Run the check until it reports CONFIGURED_UNVERIFIED.
5. Build and start the deployment (needs Docker).
6. A person performs the seven real sign-in checks and records them in
   `reports/REAL_SIGN_IN_VALIDATION.json`. The fields the release gate reads are in
   `scripts/production_release_gate.py`, `real_authentication`. Record no token and no secret in it.
