# Round 004: remediation register

For the project owner and the engineers who track security findings. Date: 2026-11-18.

| # | Finding | Severity | State | Evidence |
| --- | --- | --- | --- | --- |
| R1 | Access checks applied only when the app started through `secure_app.py`; any other entry point (direct dashboard, legacy app, COURTSIDE, scripts) read every tenant's data | **CRITICAL** in a multi-user deployment | **FIXED**: the service-boundary hook enforces in every production or multi-user process | `tests/test_service_boundary.py` 01 to 05, 12 |
| R2 | A tenant OWNER or ADMIN could adopt another tenant's stored upload by its predictable server path and gain that tenant's video (IDOR) | **HIGH** | **FIXED**: managed storage never adoptable; in production only the configured import folder | `test_service_boundary` 07 |
| R3 | A principal with an empty tenant, an unknown role or no user id was honoured by the checks | MEDIUM | **FIXED**: treated as absent | `test_service_boundary` 14 |
| R4 | A refused rename was reported as a disk-write failure | LOW (misleading) | **FIXED** (N3) | `views/players.py` |
| R5 | No real identity provider: authentication never exercised end to end | HIGH for release | **BLOCKED_EXTERNAL_DEPENDENCY** (PENDING_CONFIGURATION) | `ROUND004_AUTHENTICATION_AUDIT.md` |
| R6 | No container built, scanned or run | HIGH for release | **PENDING_DOCKER** | `ROUND004_DOCKER_BUILD_REPORT.md` |
| R7 | Single-user development upload path does not enforce the container signature | LOW (development only; the production path does) | **PENDING_OWNER_ACTION** (N5) | `UPLOAD_ISOLATION_FINAL.md` §4 |
| R8 | No CPU / memory limits in the compose file | MEDIUM | **PENDING_OWNER_ACTION** | `ROUND004_DEPLOYMENT_SECURITY_AUDIT.md` |
| R9 | No documented backup of the two data volumes | MEDIUM | **PENDING_OWNER_ACTION** | same |
| R10 | Developer toggle available to every role | LOW | **PENDING_OWNER_ACTION** (accept or gate by role) | §5 of the audit |
| R11 | Content-addressed upload storage shared across tenants (identical bytes share one stored file) | LOW | **ACCEPTED pending owner** | `ROUND004_TENANT_ISOLATION_AUDIT.md` §5 |
| R12 | CSP allows `unsafe-inline` / `unsafe-eval` (Streamlit requirement) | LOW | **ACCEPTED** (output encoding is the control; framing denied) | `ROUND004_DEPLOYMENT_SECURITY_AUDIT.md` |
| R13 | Research apps have no tenant model | MEDIUM if deployed | **PENDING_OWNER_ACTION** (keep out of multi-user deployments) | tenant audit §5 |
| R14 | Every Coach answer re-queries the local model server, and on this machine connections to `::1` stall before falling back to 127.0.0.1 | LOW (latency; no data exposure) | **OPEN**: found by this round's benchmark; not changed (out of scope) | `ROUND004_COACH_CONTRACT_AUDIT.md` |

No CRITICAL or HIGH finding remains open, apart from those blocked by external dependencies
(R5, R6).
