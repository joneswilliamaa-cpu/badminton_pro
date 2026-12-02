# Round 004: tenant isolation at the service boundary

For the project owner and the engineers who review access control. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, workstream B. Follows
`AUTHORIZATION_AND_TENANT_ISOLATION_FINAL.md` (round 003).

## 1. Outcome

| Question | Answer |
| --- | --- |
| Status | **PARTIAL** (engineering complete for the application's storage functions; not validated with a real identity provider) |
| Was enforcement still tied to `secure_app.py`? | Not any more. Importing **any** service, or the scoreboard store, now settles the access mode for the whole process |
| Can development mode become production mode silently? | No. It is selected only when nothing indicates a multi-user or production deployment, and it cannot be selected in production |
| Was a protected or owner file edited for this? | No. The hook is in two package `__init__.py` files that were empty or docstring-only and held no owner changes |
| New finding fixed | A tenant OWNER or ADMIN could adopt another tenant's stored upload by its server path and so gain that tenant's video (cross-tenant IDOR). Fixed in the guard |

## 2. How enforcement now works

`streamlit_app/security/boundary.py` decides once per process:

| Mode | When | Effect |
| --- | --- | --- |
| ENFORCED | `BADMINTON_DEPLOYMENT_MODE` names a production deployment; or `BADMINTON_AUTH_MODE` is `proxy` or `oidc`; or `BADMINTON_ENFORCE_ACCESS` is true; or any of these holds an unrecognised value | the ownership guard wraps every storage function before the first call. No principal means: reads return "not found", writes raise `AccessDenied` |
| DEVELOPMENT | none of the above (the single local operator, as before) | nothing wrapped |

`BADMINTON_ENFORCE_ACCESS=0` in a production deployment is ignored and recorded as refused. A
setting that cannot be read resolves to ENFORCED.

The hook runs from `streamlit_app/services/__init__.py` and `src/scoreboard/__init__.py`.
Every entry point therefore passes through it:
- `secure_app.py`;
- the dashboard started directly;
- the legacy multi-page app;
- COURTSIDE;
- a script that imports a service.

The production image already sets `BADMINTON_DEPLOYMENT_MODE=commercial_production`
(`Dockerfile`, pinned by `tests/test_secure_deployment.py`).

## 3. Guard changes this round (`streamlit_app/security/guard.py`)

| Change | Why |
| --- | --- |
| A principal must name a user, a tenant and a role from the policy, or it is treated as absent | an empty tenant or an invented role used to reach the checks as a principal; now every check denies (`tests/test_service_boundary.py` 14) |
| `adopt_local_path` refuses any path inside the managed storage (`outputs/`), after resolving links | the IDOR above: stored uploads are named by their content digest, so their paths are predictable |
| In production, `adopt_local_path` accepts only paths inside `BADMINTON_SERVER_IMPORT_DIR`; with no folder named, nothing is adoptable | deny by default for a server-side capability |

## 4. Required tests (B3)

All call the real `pipeline_service`, name store and scoreboard store, through the backend,
with temporary storage (`tests/test_service_boundary.py`, 17 tests).

| Scenario | Test | Result |
| --- | --- | --- |
| User A reads user B's analysis (list, stored, load, frames) | 06 | denied |
| User A downloads user B's video (adopt by server path) | 07 | denied |
| User A changes user B's player name | 08 | denied, nothing written |
| User A reads or writes user B's scoreboard | 09 | denied |
| User A obtains user B's report or export | 10 | the loader refuses B's analysis, so no report or export can be built; no principal: download gate refuses |
| Background job ownership (see, stop, start on another tenant's video) | 11 | denied; the owner's job untouched |
| Missing identity | 12 | denied |
| Expired session | 13 | the principal is removed from the session; the backend then denies |
| Invalid tenant context (empty tenant, unknown role, empty user, foreign object) | 14 | treated as no principal |
| Tenant switching by request headers | 15 | ignored: the tenant comes only from the role mapping |
| Direct invocation of `pipeline_service.py` in production (fresh process) | 04 | every read empty, every write refused |
| Importing only the scoreboard store in a multi-user process (fresh process) | 05 | guarded |
| Same-tenant authorised operations | 16 | still work (owner, tenant OWNER, tenant VIEWER) |
| Development mode | 03 | explicit, nothing attached |
| No live store used | 17 | temporary paths only |

Existing access suites rerun after the change: `test_access_control`, `test_authorization_final`,
`test_upload_isolation`, `test_upload_single_user`, `test_secure_deployment`, `test_auth_provider`,
`test_final_xss`, `test_output_safety`. 128 passed, 0 failed. The live audit log stayed at 62 lines.

## 5. What is not verified (why PARTIAL)

| Gap | Risk | Owner action |
| --- | --- | --- |
| No real signed-in browser and no real provider | the identity layer is tested with resolved principals, not a provider's tokens | configure a provider; run the real sign-in checklist (`ROUND004_AUTHENTICATION_AUDIT.md`) |
| Research apps (`identity_gt_app`, `four_player_annotation`, `courtside_viz`) read their own files, not the analysis store | they are development tools and are not in the production image's command; if deployed they have no tenant model | keep them out of any multi-user deployment, or decide to give them one |
| Stored uploads are content-addressed across tenants | a tenant uploading the exact bytes another tenant already stored learns nothing new but shares the stored file; analyses stay separate | LOW; accept or move to per-tenant storage |
| The developer toggle is available to every role | it shows tracker ids for analyses the user can already see | LOW; gate by role if wanted |

Item 2.1 of `OWNER_PATCH_REQUIRED.md` (checks inside `pipeline_service.py`) is met by the
service-boundary hook without editing that file. The owner may still prefer the checks in
the file itself: decision register, item 4.
