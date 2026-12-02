# Identity provider integration

For the project owner and engineers. Date: 2026-11-15. Task
BADMINTON-PRODUCTION-READINESS-003, phases A3 and A5. Follows
`AUTHENTICATION_AND_AUTHORIZATION_AUDIT.md` and `SECURE_DEPLOYMENT_ARCHITECTURE.md`.

## 1. Outcome

| Status | Value | Why |
| --- | --- | --- |
| AUTH_PROVIDER_INTEGRATION_COMPLETE | **PARTIAL** | the application side is complete and tested with stand-in provider answers. It has never met a real provider |
| AUTH_PROVIDER_CONFIGURED | **PENDING_CONFIGURATION** | no provider details exist in this project. `scripts/check_auth_configuration.py` reports `AUTH_PROVIDER_CONFIGURATION_REQUIRED` and lists 5 missing items |
| AUTHENTICATION_VERIFIED | **NOT_EVALUATED** | no real sign-in was performed. None was simulated as real |
| Container validation | **PENDING_DOCKER** | Docker is not installed on this machine and was not installed |

**No provider, account, credential or secret was invented.** Everything in section 5 marked
"stand-in" used a hand-built provider answer, and is supplementary evidence only.

## 2. What the integration is

The application never checks a password or parses a token itself. It uses a maintained
component for that and then makes its own independent checks.

| Mode (`BADMINTON_AUTH_MODE`) | Who verifies the sign-in | What the application checks afterwards |
| --- | --- | --- |
| `proxy` (the deployment in `deploy/secure/`) | **oauth2-proxy** verifies the ID token's signature, issuer, audience and expiry against your provider's keys | the request carries the proxy's shared secret (at least 32 characters, constant-time compare); a forwarded user is present; that user is in the role mapping |
| `oidc` | **Streamlit's `st.login`** (authlib) verifies the token | **new:** issuer equals `BADMINTON_OIDC_ISSUER`, audience contains `BADMINTON_OIDC_AUDIENCE`, the token has not expired, the e-mail is verified, the user is in the role mapping, and (optional) the provider's role claim agrees with the mapping |
| `local` | nobody: one local operator | refused in a production deployment and on any non-loopback address |
| unset or anything else | | closed page: `AUTH_PROVIDER_CONFIGURATION_REQUIRED` |

`oidc` mode cannot run here: `authlib` is not installed and is not in
`requirements/runtime.lock.txt`. `proxy` mode is the supported route.

### Added this round

| Change | File |
| --- | --- |
| Issuer, audience and expiry are re-checked on the claims Streamlit returns. In a production deployment both expected values **must** be configured, or the page stays closed | `streamlit_app/security/identity.py` |
| Optional role claim (`BADMINTON_OIDC_ROLE_CLAIM`): must be present and must name the same role as the mapping file. Neither source can raise a role alone | same |
| The gated entry asks the provider for `iss`, `aud`, `exp` and the role claim; has a message for each new refusal; signs out of the provider when a token or session has expired | `streamlit_app/dashboard/secure_app.py` |
| A configuration check that never prints a secret | `scripts/check_auth_configuration.py` |
| A provider settings template with placeholders only | `deploy/secure/oauth2_proxy.env.example` |

New refusal codes: `TOKEN_ISSUER_MISMATCH`, `TOKEN_AUDIENCE_MISMATCH`, `TOKEN_EXPIRED`,
`TOKEN_INVALID`, `ROLE_CLAIM_MISSING`, `ROLE_CLAIM_MISMATCH`.

## 3. What you must supply

| Item | Where it goes | Notes |
| --- | --- | --- |
| Issuer (tenant) URL | `secrets/oauth2_proxy.env`: `OAUTH2_PROXY_OIDC_ISSUER_URL` | exactly as in the provider's discovery document |
| Client id | `OAUTH2_PROXY_CLIENT_ID` | register a confidential web client, authorization-code flow |
| Client secret | `OAUTH2_PROXY_CLIENT_SECRET` | secrets file only. Never in the repository, an image layer or a log |
| Redirect URI | `OAUTH2_PROXY_REDIRECT_URL` = `https://<host>/oauth2/callback` | the only allowed callback; register exactly this with the provider |
| Cookie secret | `OAUTH2_PROXY_COOKIE_SECRET` | 32 random bytes, base64 |
| Role and tenant mapping | `secrets/access_roles.json` | who may sign in, with which of OWNER, ADMIN, COACH, ANALYST, VIEWER, and which tenant. An account not listed is refused |
| Proxy shared secret | `secrets/proxy_shared_secret` | 32 or more random characters; read by nginx and the application |
| TLS certificate and key | `certs/fullchain.pem`, `certs/privkey.pem` | the proxy listens on 443 only |
| Sign-out | `/oauth2/sign_out`, optionally with the provider's end-session URL | |

Already fixed in `deploy/secure/docker-compose.yml`: cookie `Secure`, `HttpOnly`,
`SameSite=lax`, 8-hour expiry with 30-minute refresh. Application session: 8 hours absolute,
30 minutes idle (`BADMINTON_SESSION_MAX_SECONDS`, `BADMINTON_SESSION_IDLE_SECONDS`).

The repository holds no secrets folder, and a test fails if one appears. The template writes
the two secret settings as comments, not assignments, because an existing deployment test
(correctly) refuses any `..._SECRET=value` line in a deployment file.

## 4. How to verify with a real provider

```
# 1. is it configured? (prints present/absent, never a value)
python scripts/check_auth_configuration.py --probe

# 2. on a machine with Docker, in deploy/secure/
docker build -t badminton-ai-coach:<tag> ../..
APP_TAG=<tag> OAUTH2_PROXY_TAG=<pinned tag@digest> NGINX_TAG=<pinned tag@digest> \
  SERVER_NAME=<host> ALLOWED_EMAIL_DOMAIN=<domain> docker compose up -d

# 3. then, by hand, in two browsers with two accounts: the checklist in
#    SECURE_DEPLOYMENT_ARCHITECTURE.md section 6
```

`--probe` fetches the configured issuer's public discovery document and checks that the issuer
it names is the configured one. With no issuer configured it reports
`SKIPPED_NO_ISSUER_CONFIGURED`. An unreachable provider is reported as `PROVIDER_UNREACHABLE`,
never as a pass. The check always reports `real_sign_in_tested: false`: only a person signing
in can change that.

Result on this machine today (`evaluation/results/auth_configuration_check.json`):
`PENDING_CONFIGURATION`; missing: sign-in mode, proxy shared secret, role mapping file,
oauth2-proxy provider settings, TLS certificate; probe skipped.

## 5. The ten required checks

`tests/test_auth_provider.py`, 16 tests, passing. **All stand-in.**

| # | Check | With a real provider | Stand-in test |
| --- | --- | --- | --- |
| 1 | Valid sign-in | NOT_EVALUATED | 01 |
| 2 | Invalid sign-in | NOT_EVALUATED | 02 |
| 3 | Sign-out | NOT_EVALUATED | 03: the session keeps no principal, and the next user inherits nothing |
| 4 | Expired session | NOT_EVALUATED | 04: idle and absolute limits; state cleared |
| 5 | Invalid token | NOT_EVALUATED | 05. Signature verification is the provider library's job and was not exercised |
| 6 | Wrong issuer | NOT_EVALUATED | 06, including a look-alike host and `http` for `https` |
| 7 | Wrong audience | NOT_EVALUATED | 07 |
| 8 | Missing role claim | NOT_EVALUATED | 08, and a provider claim cannot raise a role |
| 9 | Revoked or expired credentials | NOT_EVALUATED | 09: expired token; a rotated proxy secret stops requests carrying the old one. Revocation at the provider was not exercised |
| 10 | CSRF | NOT_EVALUATED | 10: Streamlit XSRF protection on, `SameSite` cookie, and an identity header without the proxy secret is never believed. No forged request was sent to a running server |

Also: production refuses `oidc` without an expected issuer and audience (11); the gated entry
asks for every claim it checks (12); an unconfigured deployment is reported as pending (13);
the shipped examples are never mistaken for a configuration (14); the check never prints a
secret and never claims a real sign-in (15); no secret or real account is in the repository
files (16).

## 6. Deployment configuration (A5)

Checked statically (`tests/test_secure_deployment.py`, 14 tests, passing). Nothing was built or
run.

| Item | State |
| --- | --- |
| Entry point | the image starts `secure_app.py` (the gate), never `app.py` |
| Host binding | the app listens on `0.0.0.0:8502` **inside** a network with `internal: true` and has no published port. This is deliberate: binding to 127.0.0.1 inside a container would make it unreachable by the proxy. The boundary is the network, not the bind address |
| External port | 443 on the proxy only |
| TLS | terminated by nginx; certificate supplied by you |
| Trusted proxy | nginx removes client-supplied identity headers and adds the shared secret; the app refuses a request without it |
| Cookies | `Secure`, `HttpOnly`, `SameSite=lax` |
| Debug | error details off, development mode off, XSRF on, CORS protection on |
| Container hardening | read-only root, all capabilities dropped, `no-new-privileges` |
| Secrets | mounted from files outside the repository; none in the image or environment literals |
| Health endpoint | Streamlit's `/_stcore/health`, reachable only inside the backend network |
| Other services | the model server (Ollama) and the annotation apps are not part of this deployment |
| Image tags | must be pinned by you (the compose file refuses to start without them) |

## 7. Not done

- No real provider, proxy, browser, cookie or TLS handshake was exercised.
- No image was built.
- Login throttling, account lockout and password policy belong to the provider and were not
  assessed.
- `oidc` mode is implemented and unreachable until `authlib` is added to the runtime lock,
  which is a dependency decision for you.
