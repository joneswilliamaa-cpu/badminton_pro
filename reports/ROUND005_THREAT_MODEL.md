# Round 005: threat model

For the project owner, the engineers who maintain security, and an independent penetration
tester. Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, B3.

Built from the code and deployment files as they stand at HEAD
`d516b481483891e650677688f77f74cbfb2548a5` plus this round's uncommitted changes. Nothing here
was observed in a running container: Docker is unavailable (PENDING_DOCKER).

## 1. System and assets

| Asset | Where it lives (code default; container path in brackets) | Why it matters |
| --- | --- | --- |
| Uploaded match videos | `outputs/uploads/<sha256>.<ext>` (`/app/outputs/uploads`) | footage of identifiable people; possibly minors |
| Analyses (per-frame tracks, contacts, strokes, rallies) | `outputs/analysis/<session>.json` / `.jsonl` | derived personal data |
| Player display names | `outputs/player_names.json`: **one file for every tenant** | names typed by users |
| Scoreboard readings and calibration | `outputs/scoreboard/<analysis id>/` | match data |
| Ownership registry | `BADMINTON_OWNERSHIP_REGISTRY` (`/data/access/ownership.json`) | decides who sees what |
| Access audit log | `BADMINTON_ACCESS_AUDIT_LOG` (`/data/access/audit.jsonl`) | evidence; opaque ids only |
| Role file | `BADMINTON_ACCESS_ROLES_FILE` (Docker secret) | e-mail to role and tenant |
| Proxy shared secret, client secret, cookie secret, TLS key | Docker secrets / env file outside the repository | full impersonation if leaked |
| Model weights | not in the image (none PACKAGE_APPROVED) | licence exposure |

## 2. Trust boundaries

```
 Internet ──TLS──► [B1] nginx (443) ──auth_request──► oauth2-proxy ──► identity provider
                         │ overwrites X-Auth-Request-Email, blanks other identity headers,
                         │ adds the shared secret
                         ▼  [B2] internal network (no route to the internet)
                      app (Streamlit, 8502, not published)
                         │ [B3] service boundary: guard wraps every storage function
                         ▼
                      storage (volumes)            [B4] analysis subprocess (same container)
                      local model server (Ollama, out of process, not in compose) [B5]
```

| # | Boundary | Control | Evidence |
| --- | --- | --- | --- |
| B1 | browser to nginx | TLS 1.2/1.3, HSTS, rate limits (sign-in 5/min, general 20/s), CSP with `frame-ancestors 'none'`, 2 GB body limit | static review (`nginx.conf.template`) |
| B2 | nginx to app | app reachable only on `internal: true` network; app requires the shared secret; identity headers set only by nginx | `test_secure_deployment`, `test_service_boundary` 15, `test_security_round005` 11 |
| B3 | app code to storage | the boundary hook installs the guard in every enforced process; deny by default without a principal | `test_service_boundary` 01 to 17 |
| B4 | app to analysis subprocess | the subprocess runs with the server's rights; it reads only the stored video it is given | ownership checked before `start_analysis` (`test_service_boundary` 11) |
| B5 | app to model server | HTTP to 127.0.0.1:11434; answers are validated, and a rejected answer falls back to the deterministic text | Coach benchmark; the server is not in the compose deployment |

## 3. Authentication flow (route A)

1. The browser requests `/`. nginx sends `auth_request` to `/oauth2/auth`, and the request is
   refused if there is no valid proxy cookie.
2. The browser is redirected to `/oauth2/start`. The provider runs the authorization-code flow
   with state and nonce.
3. oauth2-proxy then:
   - verifies the ID token: signature by JWKS, issuer, audience and expiry;
   - requires a verified e-mail;
   - sets the Secure, HttpOnly, SameSite=Lax cookie.
4. nginx forwards the request to the app:
   - it sets `X-Auth-Request-Email` from the auth response;
   - it blanks the other identity headers;
   - it adds the shared-secret header.
5. The app (`identity.resolve`) then:
   - compares the secret in constant time;
   - looks the e-mail up in the role file (unlisted users are refused);
   - builds a Principal from an opaque user id, the tenant and role from the file, and the mode.
6. Per browser session, `check_session` applies the absolute and idle limits and clears the
   session state when the user changes.

## 4. Authorization model

- **Roles** (`policy.py`): OWNER and ADMIN have every permission. ADMIN equals OWNER today
  (decision 20). COACH can upload, run, view, export, use the Coach and edit metadata. ANALYST
  has the same without editing metadata. VIEWER can view and use the Coach.
- **Objects:** analyses belong to the uploader's user and tenant (`ownership.claim`).
  - Reads need `can_view`: the owner, or the same tenant with `view_tenant_analyses`.
  - Unassigned records need `view_unassigned_records`.
  - Writes need ownership or a tenant OWNER or ADMIN.
- **Deny by default:** no principal, an invalid principal (empty tenant, unknown role) or an
  unknown permission all mean denied.

## 5. Threats (STRIDE) and current controls

| # | Threat | Surface | Control | Residual / status |
| --- | --- | --- | --- | --- |
| T1 | Spoofed identity via forged headers | B2 | shared secret plus nginx header rewrite | tested; real proxy NOT_VALIDATED (PENDING_DOCKER) |
| T2 | Stolen or replayed session cookie | B1 | Secure/HttpOnly/SameSite cookie, 8 h lifetime, idle limit | provider and proxy side NOT_VALIDATED |
| T3 | Session fixation / user switch in one browser | app | `check_session` clears state on user change | tested (`test_security_round005` 01) |
| T4 | Cross-tenant read (IDOR) of analyses, frames, names, scoreboards, reports, exports | B3 | guard + ownership, all storage functions | tested (`test_service_boundary` 06 to 11) |
| T5 | Cross-tenant video fetch by predictable stored path | B3 | managed storage never adoptable; import folder only | fixed round 004 (R2), retested (`test_security_round005` 12) |
| T6 | Tampering with another tenant's records through the shared name file (lost update) | B3 | writes serialised in the guard | **found and fixed this round** (R15); root fix is owner patch P07 |
| T7 | Stored / reflected XSS via names, file names, labels | UI | output encoding at every `unsafe_allow_html` sink; static sink audit | 0 executable injections in 182 renders; CSP still allows inline scripts (R12, accepted) |
| T8 | Path traversal in upload names | uploads | `safe_filename`; content-digest storage; staging root check | tested |
| T9 | File-type spoofing | uploads | container-signature check on the guarded path; decode check after | tested (`test_security_round005` 09); not on the single-user path (decision 1e) |
| T10 | Resource exhaustion: oversize uploads, long videos, many analyses | uploads, B4 | 2 GB limit at nginx, Streamlit and staging; 3600 s analysis timeout | no CPU/memory limits (decision 15); no per-user concurrency limit (proposal only) |
| T11 | Information disclosure in error messages | UI | enforced mode shows code and reference; detail goes to the server log | **found and fixed this round** (R16) |
| T12 | Secret leakage in logs or reports | logs | audit holds opaque ids; configuration report redacts by name | tested (`test_security_round005` 04, 05) |
| T13 | Unsafe archive extraction | code | no runtime code extracts archives | tested statically (`test_security_round005` 08) |
| T14 | Repudiation | audit | every allow and deny is logged with an opaque user id | log integrity is not protected (append-only file) |
| T15 | Prompt injection through stored text into the Coach | B5 | answers built from deterministic facts; model text validated; refusal on failure | 0 unsupported numbers in 110 answers; real-model path not exercised on screen |
| T16 | Persistence failure (no writable data volume) | deployment | — | **found this round** (R17, HIGH, static); patch P08 prepared |
| T17 | Supply chain | image | locked runtime dependencies; pinned base image; deny-by-default build context | no in-image vulnerability scan (PENDING_DOCKER) |

## 6. Out of scope for the application

These belong to the identity provider and the hosting platform:
- password policy and multi-factor authentication;
- account lockout;
- network firewalling beyond compose;
- host hardening.
