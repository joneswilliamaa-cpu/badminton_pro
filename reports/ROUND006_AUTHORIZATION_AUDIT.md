# Round 006: authorization audit

For the project owner and the engineers who maintain access control. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, workstream C.

**Status: PARTIAL.** The least-privilege change approved by the owner is applied and tested.
Enforcement is server-side and independent of the UI. It is not validated with a real identity
provider (PENDING_CONFIGURATION).

## 1. What changed

| Change | Approval | File | Evidence |
| --- | --- | --- | --- |
| ADMIN no longer has `manage_users`; OWNER alone may assign owners to unowned records | owner decision 20, 2026-11-20 (session question; `OWNER_APPROVALS.json`) | `streamlit_app/security/policy.py` (patch P11, one line) | `tests/test_authorization_round006.py` 01 to 03; these fail under the old policy (checked in memory) |

## 2. Enforcement model (verified)

- **Server-side, at the service boundary.** Every storage function is wrapped by the guard in
  every enforced process: list, load, frames, upload, adopt, start, stop, cleanup, the name store
  and the scoreboard store. Every `download_button` is gated. Pages are not trusted: the tests
  call the services directly.
- **The principal comes only from the identity layer.** A role or tenant in a header or claim is
  ignored or refused (test 09). Invalid principals get nothing (test 09):
  - unknown role;
  - empty tenant;
  - empty user;
  - a foreign object.
- **Tenant ownership** is checked on every read and write (tests 04 and 05).
- **Denied actions are audited**, with opaque ids only (test 11).

## 3. Tests (`tests/test_authorization_round006.py`, 12 tests; final regression in §5)

| Test | Checks |
| --- | --- |
| 01 | every role × every permission equals the approved matrix |
| 02 | ADMIN lacks exactly `manage_users` |
| 03 | only OWNER assigns an owner to an unowned record; ADMIN, COACH, ANALYST and VIEWER are refused |
| 04 | no role of tenant B reads, lists, gets frames of, or renames tenant A's analysis |
| 05 | within a tenant, reading follows the matrix |
| 06 | renaming needs `edit_match_metadata` |
| 07 | uploading follows the matrix |
| 08 | exports follow the matrix (download gate; the audit log records ALLOWED/DENIED per role) |
| 09 | header/claim escalation, an unmapped account, a missing proxy secret and invalid principals are refused |
| 10 | a revoked user (removed from the role file) is refused; an expired session is refused |
| 11 | denied administrative actions are audited without e-mail addresses |
| 12 | pins today's behaviour for unassigned records (R24) so a change is deliberate |

Existing access suites still apply: `test_access_control` (25), `test_authorization_final` (14),
`test_service_boundary` (17), `test_security_round005` (13).

## 4. Findings

| # | Finding | Severity | State |
| --- | --- | --- | --- |
| R18 | ADMIN had the OWNER permission set | LOW to MEDIUM | **FIXED** (P11, owner-approved) |
| R24 | A record with no owner is visible to OWNER and ADMIN of every tenant | LOW to MEDIUM (legacy data only; every new record is claimed at creation) | PENDING_OWNER_ACTION (proposal C2-2) |
| — | `use_ai_coach` is granted to every role and checked nowhere; `delete_own_upload` has no action | LOW | PENDING_OWNER_ACTION (proposals C2-4, C2-5) |
| — | PLAYER role absent | — | proposal C2-3 |

## 5. Results

`ROUND006_AUTHORIZATION_TESTS.json` records the module results from the final regression run.
