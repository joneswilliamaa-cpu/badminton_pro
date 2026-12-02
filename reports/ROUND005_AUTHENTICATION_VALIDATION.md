# Round 005: authentication validation

For the project owner and whoever configures and tests sign-in. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, C3 and C4.

## 1. Status

| Item | Status |
| --- | --- |
| Provider configuration | **PENDING_CONFIGURATION**: `scripts/check_auth_configuration.py` lists 5 missing items (sign-in mode, proxy shared secret, role mapping file, oauth2-proxy provider settings, TLS certificate) |
| Real sign-in | **NOT_VALIDATED_WITH_REAL_IDENTITY_PROVIDER**: no provider exists. **No real sign-in took place, and none is reported.** No provider was simulated and labelled as real |
| Release gate | `authentication` PENDING_CONFIGURATION; `real_authentication` PENDING_CONFIGURATION (no `reports/REAL_SIGN_IN_VALIDATION.json`) |
| Secrets | none read, printed, stored or requested |

## 2. C3 requirements: what is verified and how

"Stand-in" means the app-side code was exercised with resolved principals, stand-in proxy
headers or hand-built claims. This is real code, but not a real provider.

| Requirement | Verified by | Evidence (final regression `readiness005_RUN_20261118T173756`) |
| --- | --- | --- |
| Signature validation | oauth2-proxy (route A) or authlib (route B) against the provider's JWKS | **NOT_VALIDATED**: provider-side; needs a real provider |
| Issuer validation | oauth2-proxy; app re-check `identity._check_claims` | stand-in: `test_auth_provider` (TOKEN_ISSUER_MISMATCH) |
| Audience validation | `OAUTH2_PROXY_OIDC_AUDIENCE_CLAIMS=aud`; app re-check | stand-in: `test_auth_provider` (TOKEN_AUDIENCE_MISMATCH) |
| Expiry validation | oauth2-proxy / authlib; app re-check | stand-in: `test_auth_provider` (TOKEN_EXPIRED) |
| State validation | oauth2-proxy CSRF cookie and state / authlib | **NOT_VALIDATED** (provider flow) |
| Nonce validation | oauth2-proxy / authlib for OIDC | **NOT_VALIDATED** (provider flow) |
| Redirect URI validation | one exact redirect registered at the provider; `OAUTH2_PROXY_WHITELIST_DOMAINS` | configuration review only |
| Session expiration | `identity.check_session` absolute and idle limits | stand-in: `test_service_boundary` 13 |
| Session fixation / user change | `check_session` clears the state on user change | stand-in: `test_security_round005` 01 |
| Secure cookie settings | compose: Secure, HttpOnly, SameSite=Lax, 8 h, refresh 30 min | configuration review (`test_secure_deployment`) |
| Logout | `/oauth2/sign_out` (+ `rd=` provider end-session); `st.logout` | **NOT_VALIDATED** (needs a running deployment) |
| Role mapping | role file; an unmapped user is refused; the role claim can never raise a role | stand-in: `test_auth_provider`, `test_authorization_final` 14 |
| Tenant mapping | tenant from the role file only; headers cannot change it | stand-in: `test_service_boundary` 15 |
| Missing claim rejection | ROLE_CLAIM_MISSING, TOKEN_INVALID | stand-in: `test_auth_provider` |
| Malformed identity rejection | `guard._valid`: empty tenant, unknown role, empty user | stand-in: `test_service_boundary` 14, `test_security_round005` 12 |
| Untrusted proxy-header rejection | shared secret (constant time, at least 32 chars); nginx blanks identity headers | stand-in: `test_security_round005` 11, `test_service_boundary` 15; nginx: configuration review |
| Fail-closed behaviour | unset or unknown mode is closed; every service denies without a principal in production | stand-in: `test_service_boundary` 01 to 05 |

Results of the modules above in the final run:

| Module | Passed / failed |
| --- | --- |
| `test_auth_provider` | 16 / 0 |
| `test_service_boundary` | 17 / 0 |
| `test_secure_deployment` | 14 / 0 |
| `test_authorization_final` | 14 / 0 |
| `test_security_round005` | 13 / 0 |

Machine-readable: `ROUND005_AUTH_TEST_RESULTS.json`, labelled STAND_IN_AND_CONFIGURATION_REVIEW.

## 3. C4: real sign-in test

Not performed: no provider is configured.

## 4. Real sign-in checklist (for a person, once a provider is configured)

Run against the deployment started in its intended production mode
(`BADMINTON_DEPLOYMENT_MODE=commercial_production`), through nginx. Record the result in
`reports/REAL_SIGN_IN_VALIDATION.json`:
- provider, `provider_kind` (for example `oidc`), `performed_by`, `performed_on`, `evidence_ref`;
- `deployment_mode`;
- `checks`, with each of the seven below set to `PASS` or `FAIL`.

Keep only redacted evidence. **No token, cookie or secret goes into the record, a screenshot or
a ticket.**

1. `interactive_sign_in`: a real interactive sign-in through the provider succeeds.
2. `principal_matches_account`: the signed-in user shown is the account used; the audit log
   shows an opaque id, not the e-mail.
3. `role_from_mapping`: the role and tenant shown match the role file.
4. `sign_out_closes_dashboard`: after `/oauth2/sign_out`, the dashboard is closed.
5. `idle_session_ends`: after the idle limit, the session ends.
6. `unmapped_account_refused`: a valid provider account absent from the role file is refused.
7. `tenants_cannot_see_each_other`: two tenants' accounts cannot see each other's analyses,
   names, reports or downloads.

The gate refuses a record whose `provider_kind` is mock, stand-in, stub, test, simulated, fake,
local or empty. It also refuses any record not made against `commercial_production`.
