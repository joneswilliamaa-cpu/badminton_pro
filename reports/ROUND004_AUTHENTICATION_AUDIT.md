# Round 004: authentication audit

For the project owner and whoever configures the identity provider. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, workstream F. Follows
`REAL_AUTH_PROVIDER_INTEGRATION.md` (round 003).

## 1. Status

| Status | Value |
| --- | --- |
| Provider configuration | **PENDING_CONFIGURATION**: `scripts/check_auth_configuration.py` lists 5 missing items (sign-in mode, proxy shared secret, role mapping file, oauth2-proxy provider settings, TLS certificate) |
| Real sign-in | **NOT_VALIDATED_WITH_REAL_IDENTITY_PROVIDER**: no provider exists in this project; none was simulated as real |
| Provider chosen by this round | none (choosing one is your decision) |
| Secrets read, printed or written | none |

## 2. What exists (F1)

| Route | Verifier | Supported |
| --- | --- | --- |
| reverse proxy (`deploy/secure/`: nginx + oauth2-proxy + app on a private network) | oauth2-proxy verifies the provider's ID token; the app checks the proxy's shared secret and the role mapping | yes: the deployment the image is built for |
| OIDC in the app (`st.login`, authlib) | authlib; the app re-checks issuer, audience, expiry, verified e-mail, role mapping, optional role claim | code complete; cannot run here (`authlib` not installed, not in the runtime lock) |
| local | none: one operator | refused in a production deployment and on non-loopback addresses |

## 3. Requirements (F2), where each is met

| Requirement | Met by | Verified here |
| --- | --- | --- |
| Validate issuer, audience, signature, expiry | oauth2-proxy (proxy route); authlib + `identity._check_claims` (oidc route) | app-side checks: `tests/test_auth_provider.py` with stand-in tokens; signature: provider-side only, NOT_VALIDATED |
| Nonce / state | oauth2-proxy and authlib implement the authorization-code flow with state (and nonce for OIDC) | not exercised without a provider |
| Redirect URI | one exact redirect URL registered with the provider (`oauth2_proxy.env.example`); `OAUTH2_PROXY_WHITELIST_DOMAINS` limited to the public host | configuration review only |
| Session lifecycle | absolute and idle limits per browser session (`identity.check_session`; defaults in the module, overridable by `BADMINTON_SESSION_MAX_SECONDS` / `_IDLE_SECONDS`); proxy cookie expires after 8 h, refreshes every 30 min | `tests/test_service_boundary.py` 13, `test_auth_provider` |
| Logout | `/oauth2/sign_out` clears the proxy cookie (optionally the provider session via `rd=`); `st.logout` on expiry in oidc mode | NOT_VALIDATED without a provider |
| Role mapping | a read-only role file; a user not in it is refused; the role claim (optional) must agree, it cannot raise a role | `test_auth_provider`, `test_authorization_final` 14 |
| Reject invalid or missing claims | `TOKEN_ISSUER_MISMATCH`, `TOKEN_AUDIENCE_MISMATCH`, `TOKEN_EXPIRED`, `TOKEN_INVALID`, `ROLE_CLAIM_MISSING`, `ROLE_CLAIM_MISMATCH` | `test_auth_provider` |
| Reject untrusted proxy headers | nginx overwrites `X-Auth-Request-Email` from the auth check and blanks `X-Auth-Request-User`, `X-Forwarded-Email`, `X-Forwarded-User`; the app also requires the shared secret (constant-time compare, at least 32 characters) | `test_secure_deployment`; tenant headers ignored: `test_service_boundary` 15 |
| Prevent session fixation | the proxy issues its session cookie only after a completed sign-in; the app clears all session state when the user of a browser session changes (`check_session`) | app side tested; proxy side NOT_VALIDATED |
| Secure cookies | `OAUTH2_PROXY_COOKIE_SECURE=true`, `HTTPONLY=true`, `SAMESITE=lax`; HSTS in nginx | configuration review |
| Fail closed | unset or unknown mode: closed page; production without issuer/audience: closed; **new this round:** every service refuses without a principal in a production or multi-user process (`ROUND004_TENANT_ISOLATION_AUDIT.md`) | `test_service_boundary` 01 to 05 |

## 4. Real provider validation (F3)

Not performed: there is no provider. When you have configured one, the seven checks below
must be done by a person through the running deployment. A stand-in cannot satisfy them.

1. Sign in interactively.
2. Confirm the principal shown matches the account.
3. Confirm the role from the mapping.
4. Sign out; confirm the dashboard closes.
5. Wait past the idle limit; confirm the session ends.
6. Sign in with an unmapped account; confirm refusal.
7. With two tenants' accounts, confirm neither sees the other's analyses.

## 5. Evidence

`reports/ROUND004_AUTH_TEST_RESULTS.json`: the authentication-related test modules from the
final regression run, plus the configuration check output. Every result there is labelled
STAND_IN or CONFIGURATION_REVIEW; none is labelled real.
