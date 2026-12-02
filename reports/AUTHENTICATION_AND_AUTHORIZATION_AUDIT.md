# Authentication and authorisation

For the project owner and engineers. Date: 2026-11-13. Phases A4 and A5.

## 1. Outcome

| Status | Value | Why |
| --- | --- | --- |
| AUTHENTICATION_IMPLEMENTED | PARTIAL | the integration boundary exists, fails closed and is tested; no real identity provider has been connected, so sign-in has never been exercised end to end |
| AUTHENTICATION_PROVIDER_CONFIGURED | PENDING_CONFIGURATION | `AUTH_PROVIDER_CONFIGURATION_REQUIRED`: needs your provider's client id and secret, a proxy secret and a role mapping. None was invented |
| AUTHORIZATION_IMPLEMENTED | PARTIAL | enforced server-side in front of the storage functions when the app starts through `secure_app.py`; not inside `pipeline_service.py` itself, and the older dashboard has no gate |

**Is authentication genuinely enforced?** Through `secure_app.py`: yes. With no configuration
the page shows only a "closed" message, and nothing of the dashboard is imported or rendered.
Through `run_coach_dashboard.py` or `run_dashboard.py`: no. Those are single-user local
launchers bound to 127.0.0.1 and must stay that way.

## 2. What existed before

Nothing. No sign-in, no session rules, no roles, no ownership on any stored analysis. Two
study pages (`hybrid_identity`, `hybrid_trial`) ask for a participant code; that is a study
enrolment check, not authentication.

## 3. Design: the application never checks a password

Password storage, password reset, login throttling and cookie handling are done by a
maintained identity provider and proxy, not by code written here.

| Mode (`BADMINTON_AUTH_MODE`) | Who signs the user in | What the application trusts |
| --- | --- | --- |
| `proxy` (recommended) | an authenticating reverse proxy (oauth2-proxy with any OIDC provider) | the user header the proxy forwards, **only** together with a shared secret header the proxy adds. A request that reaches the app directly cannot claim an identity |
| `oidc` | Streamlit's own `st.login` | `st.user`, when signed in and the e-mail is verified. Needs the `authlib` package, which is not installed and not in the image |
| `local` | nobody | one local operator. Refused in a production deployment and refused unless the server address is loopback |
| unset or anything else | | Denied |

After identity is established, the user must be listed in a role mapping file
(`BADMINTON_ACCESS_ROLES_FILE`) with a role and a tenant. A user not listed has no access.

**Fail-closed cases, each tested** (`tests/test_access_control.py` 01-07, 23):

| Case | Result |
| --- | --- |
| mode unset, empty, `none`, `disabled` | `AUTH_PROVIDER_CONFIGURATION_REQUIRED` |
| proxy mode, no secret or a short one (under 32 characters) | `PROXY_SECRET_MISSING` |
| identity header without the secret, or with a wrong one | `PROXY_SECRET_MISMATCH` |
| secret correct, no identity header | `NO_IDENTITY_HEADER` |
| no role mapping file | `ROLE_MAPPING_MISSING` |
| user not listed, unknown role, empty tenant | `USER_NOT_AUTHORISED` |
| oidc mode, `st.login` unavailable | `OIDC_NOT_AVAILABLE` |
| oidc, not signed in / e-mail not verified | `NOT_SIGNED_IN` / `USER_NOT_AUTHORISED` |
| local mode in a production deployment, or off loopback | `LOCAL_MODE_REFUSED` |

The secret comparison is constant-time. The page shows a generic message and a reason code;
the detail goes to the audit log only.

## 4. Requirements of the brief

| Requirement | State | Where |
| --- | --- | --- |
| Secure sign-in | delegated to the identity provider | `deploy/secure/` |
| Secure sign-out | delegated: oauth2-proxy's `/oauth2/sign_out` | not exercised |
| Session expiration | application: 8 h absolute, 30 min idle, both configurable; an expired session's state is cleared. Proxy cookie: 8 h | `identity.check_session`, tests 08; `docker-compose.yml` |
| Session rotation | delegated: the proxy refreshes its cookie every 30 min. A browser session that changes user starts empty | test 09 |
| Secure cookie settings | `Secure`, `HttpOnly`, `SameSite=lax` on the proxy cookie | `tests/test_secure_deployment.py` 11 |
| Password hashing | not applicable: no local passwords | |
| Login rate limiting | proxy: 5 requests per minute per address on `/oauth2/` | `nginx.conf.template`; not load-tested |
| Account lockout or throttling | the identity provider's responsibility | **owner: confirm your provider enforces it** |
| Password reset | the identity provider's | |
| Secure token handling | tokens stay in the proxy; the application never sees one | |
| CSRF | Streamlit's XSRF protection is forced on in the container command; the proxy cookie is `SameSite=lax` | `tests/test_secure_deployment.py` 01 |
| Authorisation on every protected resource | see section 5 and its gaps | |
| Audit logging without secrets | `outputs/access/audit.jsonl`: opaque user id, role, action, outcome. No e-mail, token, secret or file name | test 21 |
| Safe unauthenticated responses | one generic page; a refused read looks the same as a missing record | tests 12, 23 |

## 5. Authorisation

Roles and permissions (`streamlit_app/security/policy.py`). An unknown or misspelt role has no
permissions.

| Permission | OWNER | ADMIN | COACH | ANALYST | VIEWER |
| --- | --- | --- | --- | --- | --- |
| Upload a video | yes | yes | yes | yes | |
| Run an analysis | yes | yes | yes | yes | |
| View own analyses | yes | yes | yes | yes | yes |
| View the tenant's analyses | yes | yes | yes | yes | yes |
| Delete own upload | yes | yes | yes | yes | |
| Export reports | yes | yes | yes | yes | |
| Use the AI coach | yes | yes | yes | yes | yes |
| Edit match metadata (names) | yes | yes | yes | | |
| Manage users, assign ownership | yes | yes | | | |
| View administrative records, clean up uploads | yes | yes | | | |
| View records that have no owner | yes | yes | | | |
| Analyse a file by its path on the server | yes | yes | | | |

"Analyse a path already on this machine" lets the user name any file the server can read. In a
shared deployment that is a file-read primitive, so it is restricted to OWNER and ADMIN.

**Where it is enforced.** `streamlit_app/security/guard.py` wraps these functions of
`pipeline_service`, so every page that calls them is checked on the server, whatever the page
shows or hides:

`stored_analyses`, `list_analyses`, `load_analysis`, `frame_records`, `store_upload_stream`,
`store_upload`, `adopt_local_path`, `start_analysis`, `running_for`, `stop_analysis`,
`cleanup_uploads`, and `AnalysisRun._finish` (which records the finished analysis for whoever
started it).

**Tested** (`tests/test_access_control.py`):

| Property | Test |
| --- | --- |
| No principal: every read is empty and every write is refused | 14 |
| Vertical escalation refused (viewer uploads or runs; coach reads a server path or cleans up) | 15 |
| Horizontal: another tenant cannot list, load or read frames | 11 |
| A foreign record and a missing record look the same | 12 |
| Role within a tenant; unassigned records | 13 |
| Only the uploader may analyse an upload; another tenant cannot see or stop the run | 16 |
| A finished analysis belongs to whoever started it | 17 |
| The real `pipeline_service` exposes every function the guard wraps | 24 |
| The allowed path: a local operator on loopback reaches the unchanged dashboard | 25 |

## 6. Gaps: what is not enforced

| Gap | Risk | What it needs |
| --- | --- | --- |
| Enforcement depends on starting through `secure_app.py` | a process started another way has no checks | move the checks into `pipeline_service.py` (owner patch 2.1) |
| "Edit match metadata" and "Export reports" permissions are defined but not checked at their own functions | a VIEWER who can load an analysis can also rename its players and download its report | the name store and report services hold owner changes; add `guard.require` there |
| The scoreboard store and the display-name store are keyed by session id and read directly | covered only indirectly, because the page first loads the analysis through the guard | add ownership checks to those stores |
| The older dashboard (`streamlit_app/app.py`, port 8501) | no gate at all | keep it local-only; it is not in the container |
| Annotation and evaluation apps (ports 8530-8538) | no gate | local-only |
| No real provider, proxy or browser was used | sign-in, sign-out, cookie behaviour and header forwarding are untested end to end | configure and test (section 7) |
| Streamlit's static and media endpoints | Streamlit serves media it has registered under unguessable ids; that is obscurity, not authorisation | acceptable behind the proxy; do not expose the app directly |
| Module-level caches | a cached contact/stroke result is keyed by session id; it is reached only after the analysis loads through the guard | re-check if a cache is ever keyed by something a user supplies |

## 7. What the owner must supply (`AUTH_PROVIDER_CONFIGURATION_REQUIRED`)

1. An OIDC identity provider and a client registration for this application.
2. `secrets/oauth2_proxy.env`, `secrets/proxy_shared_secret` (32+ random characters),
   `secrets/access_roles.json`, TLS certificates.
3. Confirmation that the provider enforces lockout or throttling, and its password policy.
4. A decision on session length (defaults: 8 h, 30 min idle).
5. A first end-to-end test: sign in, sign out, expired session, a request sent directly to
   the app's port, a forged identity header.

No production user, role file or secret was created in this round. The role file in
`deploy/secure/` is an example with reserved `.example` addresses and is marked as such.
