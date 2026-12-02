# Round 005: security revalidation

For the project owner, the engineers who maintain security, and an independent tester.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, workstream B.

## 1. Status

**PARTIAL; external review PENDING_EXTERNAL_SECURITY_REVIEW.**
- These are the project's own automated tests and reviews. **They are not an independent
  penetration test**, and none was performed.
- Environment: the development machine (Windows 11, Python 3.13.14). No container, no real
  identity provider, synthetic data only.

| Item | Result |
| --- | --- |
| Security test modules in the final regression (`readiness005_RUN_20261118T173756`) | 12 modules, **178 passed, 0 failed** (`ROUND005_SECURITY_TEST_RESULTS.json`) |
| Hostile-value probe, rerun after this round's last UI change | 25 pages, 182 renders, **0 executable injections, 0 page exceptions** (measured 2026-11-18T21:14) |
| Round-004 fixes still present | yes: the HIGH cross-tenant stored-video IDOR and the MEDIUM malformed-identity issue (§2) |
| New defects found this round | 2 security (R15 MEDIUM, R16 LOW, both fixed), 1 deployment (R17 HIGH, patch prepared), 1 authorization design (R18), 1 dependency (60 advisories, decision 21), 4 LOW/operational (R19, R21 to R23) |

## 2. The round-004 fixes, revalidated

| Fix | Present in code | Covered by | Final run |
| --- | --- | --- | --- |
| R2 (HIGH) cross-company stored-video adoption | `guard.server_path_refusal`: managed storage never adoptable; production adopts only from `BADMINTON_SERVER_IMPORT_DIR` | `test_service_boundary` 07, `test_security_round005` 12 | pass |
| R3 (MEDIUM) malformed identities | `guard._valid`: user, tenant and a policy role required | `test_service_boundary` 14, `test_security_round005` 12 | pass |
| R1 (CRITICAL multi-user) enforcement independent of the entry point | the boundary hook in `services/__init__.py` and `src/scoreboard/__init__.py` | `test_service_boundary` 01 to 05, 12; release gate `tenant_enforcement` PASS | pass |

## 3. Attack-surface re-audit (B1)

| Surface | Finding this round |
| --- | --- |
| 25 dashboard pages | 0 injections (probe); every `unsafe_allow_html` sink still audited (`test_output_safety`, `test_final_xss`) |
| Authentication and sessions | unchanged; user change clears state (new test). Real provider NOT_VALIDATED |
| Authorization and roles | **ADMIN has the same permissions as OWNER** (R18, decision 20) |
| Tenant isolation | unchanged and passing |
| Video upload | spoofed type and oversize streams refused on the production path (new tests); single-user path decision 1e |
| Video, analysis, report storage | file-based (no database); **the container has no writable volume for them** (R17) |
| Player-name storage | **lost update across tenants**: fixed in the guard (R15); root fix P07 |
| Scoreboard storage | per-analysis file; same-analysis race only (R19, LOW) |
| Downloads and exports | role-gated (`export_report`); cross-tenant exports refused (`test_service_boundary` 10) |
| Background processing | ownership checked before start and stop; runs lost on restart (R23) |
| AI Coach inputs and outputs | grounded (0 unsupported numbers in 110 answers); no model text reached the screen |
| File paths and temporary directories | `safe_filename`; staging root check; content-digest names |
| Logs | audit holds opaque ids only (new test); the configuration report never prints a secret (new test) |
| Error messages | **a failed analysis showed stack traces and server paths** (R16): fixed for enforced processes; the image also disables Streamlit error details |
| HTTP endpoints | `/healthz`, `/oauth2/*`, Streamlit `/`, `/_stcore/*`, `/media/*` only (`ROUND005_PENETRATION_TEST_PLAN.md` §2) |
| Reverse-proxy trust | forged identity headers without the shared secret refused (new test); nginx rewrite: configuration review |
| Docker deployment configuration | static review; `ROUND005_CONTAINER_SECURITY_REPORT.md` |
| Dependencies | 3 runtime packages with 60 published advisories (`ROUND005_DEPENDENCY_SCAN.json`) |

## 4. B2 test plan: coverage

| Required test | Where | Final run |
| --- | --- | --- |
| Stored and reflected XSS; HTML and attribute injection | hostile-value probe; `test_final_xss`, `test_output_safety` | 0 injections; 29 passed |
| Path traversal | `test_streamlit_dashboard` 18 (outside runner; guard artefact, passes unguarded), `test_upload_single_user`, `upload_staging` root check | pass |
| IDOR, cross-tenant downloads and analysis access | `test_service_boundary` 06, 07, 10; `test_authorization_final` | pass |
| Malformed identities, invalid role claims | `test_service_boundary` 14; `test_auth_provider` (ROLE_CLAIM_*) | pass |
| Session fixation | `test_security_round005` 01 | pass |
| Expired sessions | `test_service_boundary` 13 | pass |
| Unauthorised calls (service functions) | `test_service_boundary` 04, 12 | pass |
| Upload races, interrupted uploads | `test_upload_round004` 01 to 08; `test_upload_single_user` | pass |
| File-type spoofing | `test_security_round005` 09 | pass |
| Oversized uploads | `test_security_round005` 10; `test_upload_round004` | pass |
| Unsafe archive extraction | `test_security_round005` 08 (no runtime code extracts an archive) | pass |
| Secret leakage in logs | `test_security_round005` 04, 05 | pass |
| Unsafe error messages | `test_security_round005` 06, 07 | pass |
| Insecure proxy headers | `test_security_round005` 11; `test_service_boundary` 15 | pass |
| Unauthorised background-job access | `test_service_boundary` 11 | pass |
| Concurrent access to shared records | `test_security_round005` 02, 03 (fail without the fix, pass with it) | pass |

All fixtures were generated or synthetic. No restricted or unknown-origin footage was opened:
the guard recorded 0 refused attempts in the final regression.

## 5. Code changed this round for security

| File | Change |
| --- | --- |
| `streamlit_app/security/guard.py` | guarded display-name writes are serialised (R15) |
| `streamlit_app/dashboard/views/shots.py` | in an enforced process, a failed analysis shows its code, a plain sentence and a reference; the detail and log tail go to the server log (R16) |
| `tests/test_security_round005.py` | 13 new tests |

## 6. Independent test preparation (B3)

- Package: `ROUND005_THREAT_MODEL.md` and `ROUND005_PENETRATION_TEST_PLAN.md`.
- Findings register and the template for external findings:
  `ROUND005_SECURITY_REMEDIATION_REGISTER.json`.
- An external test needs: a tester (owner action), a staging deployment (Docker), and a real
  provider tenant (decision 7).
