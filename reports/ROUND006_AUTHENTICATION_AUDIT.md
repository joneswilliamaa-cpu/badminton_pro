# Round 006: authentication audit

For the project owner and whoever configures sign-in. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, workstream B.

**Status: PENDING_CONFIGURATION. Real provider: NOT_VALIDATED_WITH_REAL_IDENTITY_PROVIDER.**
- No identity provider is configured, and the owner has not chosen one (decision 7, still
  pending).
- **No real sign-in took place this round and none is reported.** No mock was called a sign-in.
- No credential was read, written or requested.

## 1. Supported implementations (unchanged)

The supported routes are those of `streamlit_app/security/identity.py`:
- **proxy:** nginx + oauth2-proxy + any OIDC provider. This is the deployment the image is built
  for.
- **oidc:** in-app `st.login`. This route needs `authlib`, which is not in the runtime lock.
- **local:** refused in production.

The comparison and settings are unchanged since round 005:
- `ROUND005_IDENTITY_PROVIDER_COMPARISON.md`;
- `ROUND006_AUTH_CONFIGURATION.md`.

## 2. B2 requirements

"Stand-in" means app-side code exercised with stand-in headers or hand-built claims. It is not
a real provider.

| Requirement | Mechanism | Evidence |
| --- | --- | --- |
| Issuer / audience / expiry | oauth2-proxy (route A); app re-check `_check_claims` | stand-in: `test_auth_provider` |
| Signature verification | the provider's JWKS, checked by oauth2-proxy or authlib | NOT_VALIDATED (needs a provider) |
| Nonce / state | oauth2-proxy / authlib code flow | NOT_VALIDATED |
| Redirect URI | one exact URI at the provider; whitelist domain | configuration review |
| Session expiry | absolute 8 h and idle 30 min per browser session | stand-in: `test_service_boundary` 13, `test_authorization_round006` 10 |
| Logout | `/oauth2/sign_out` (+ provider end-session) | NOT_VALIDATED |
| Session rotation | the proxy issues its cookie only after a completed sign-in; the app clears all state when the user of a browser session changes | app side: `test_security_round005` 01; proxy side NOT_VALIDATED |
| Secure cookies | Secure, HttpOnly, SameSite=Lax (compose) | configuration review |
| CSRF protection | Streamlit `server.enableXsrfProtection=true` and `enableCORS=true` (Dockerfile CMD); oauth2-proxy CSRF cookie on the sign-in flow; SameSite=Lax | configuration review |
| Malformed / missing identity | refused | stand-in: `test_service_boundary` 12, 14; `test_authorization_round006` 09 |
| Revoked user (removed from the role file) | refused at the next request | stand-in: `test_authorization_round006` 10 |
| Untrusted proxy headers | shared secret required; nginx rewrites identity headers | stand-in: `test_security_round005` 11; nginx: configuration review |
| Fail closed | unset or unknown mode is closed; services deny without a principal in production | stand-in: `test_service_boundary` 01 to 05 |

## 3. B3: real provider validation

Not performed: no provider is configured. The checklist and the record the release gate
requires are in `ROUND005_AUTHENTICATION_VALIDATION.md` §4. A person fills
`reports/REAL_SIGN_IN_VALIDATION.json` after the seven checks.
`ROUND006_REAL_SIGNIN_TEST_RESULTS.json` records that no real sign-in exists.
