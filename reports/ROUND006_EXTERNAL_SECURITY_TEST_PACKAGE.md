# Round 006: external security test package

For an independent, qualified penetration tester and the owner who engages them.
Date: 2026-11-20. Task BADMINTON-PRODUCTION-READINESS-006, workstream I.

**Status: PENDING_EXTERNAL_SECURITY_REVIEW.** No independent test has been performed. The
project's own automated tests (§9) are not a penetration test.

This package updates round 005's for this round's changes. The base documents:
- `ROUND005_THREAT_MODEL.md`: architecture, trust boundaries, authentication flow, STRIDE threats;
- `ROUND005_PENETRATION_TEST_PLAN.md`: interfaces, environment, accounts, scope, report format.

| Item | Where | Round-006 change |
| --- | --- | --- |
| Threat model | `ROUND005_THREAT_MODEL.md` | T6 (shared name file) now also fixed in the owner file (P07); T16 (no writable volume) fixed by P08 |
| Application architecture | `ROUND005_THREAT_MODEL.md` §1 to 2 | data volumes: `appdata` at `/app/outputs`, `access` at `/data/access` |
| Attack-surface inventory | `ROUND005_PENETRATION_TEST_PLAN.md` §2 | unchanged |
| Authentication flow | `ROUND005_THREAT_MODEL.md` §3; `ROUND006_AUTHENTICATION_AUDIT.md` | unchanged; no provider yet |
| Authorization matrix | `ROUND006_ROLE_PERMISSION_MATRIX.md` | **ADMIN no longer manages users (P11)** |
| Tenant boundaries | `ROUND005_THREAT_MODEL.md` §4 | finding R24: unowned records are visible to OWNER and ADMIN of every tenant |
| Upload and download design | `ROUND006_STORAGE_ARCHITECTURE.md` | staging on the data volume; local uploads now signature-checked (P02) |
| Storage design | `ROUND006_STORAGE_ARCHITECTURE.md` | new |
| API inventory | `ROUND005_PENETRATION_TEST_PLAN.md` §2 | unchanged: no REST API; Streamlit, oauth2-proxy and health endpoints |
| Vulnerability history | `ROUND006_SECURITY_REMEDIATION_REGISTER.md` | R1 to R25 |
| Test accounts | `ROUND005_PENETRATION_TEST_PLAN.md` §4 | add one ADMIN-only test: ADMIN must not be able to assign owners |
| Safe scope / out of scope | `ROUND005_PENETRATION_TEST_PLAN.md` §5 | unchanged; synthetic videos only; no restricted footage |
| Expected findings format | `ROUND005_PENETRATION_TEST_PLAN.md` §7 | unchanged |

## Additional cases for round 006

1. ADMIN cannot reach any owner-only operation: assigning owners to unowned records.
2. A legacy (unowned) record: confirm R24, then retest once the owner decides C2-2.
3. Storage: once deployed, upload, analyse, restart and verify persistence and isolation; then
   fill the volume and check the refusal.
4. Dependency versions in the built image match the lock (P10b). Report the remaining pillow
   advisories that apply.

## When the external report arrives

Enter every finding in `ROUND006_SECURITY_REMEDIATION_REGISTER.md` §3, with:
- the severity and its vector;
- the affected code;
- the fix;
- the verification;
- the independent retest.

Keep PENDING_EXTERNAL_SECURITY_REVIEW until the tester's signed-off result is recorded in
`reports/EXTERNAL_PENTEST_RESULT.json`.
