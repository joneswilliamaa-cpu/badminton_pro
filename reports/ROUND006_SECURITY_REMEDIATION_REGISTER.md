# Round 006: security remediation register

For the project owner, the engineers who maintain security, and an external tester. Date:
2026-11-20. Continues `ROUND005_SECURITY_REMEDIATION_REGISTER.json` (R1 to R23).

These are internal findings. No external finding exists yet: no independent test has been
performed.

## 1. Changed this round

| # | Finding | Severity | Round-006 state | Evidence |
| --- | --- | --- | --- | --- |
| R7 | Single-user upload path did not check the video signature | LOW | **FIXED** (P02, owner-approved) | `test_upload_single_user` 12 (updated to the approved behaviour), `test_streamlit_dashboard` 76 |
| R8 | No CPU / memory limits | MEDIUM | **PARTIAL**: required by compose (P05b); values pending (decision 15a) | `test_storage_round006` / compose parse |
| R9 | No backup | MEDIUM | **PARTIAL**: procedure tested on synthetic data; policy pending (15b) | `ROUND006_BACKUP_RESTORE_TEST.md` |
| R15 | Lost update on the shared name file | MEDIUM | **FIXED** in the owner file too (P07); the guard lock stays | `test_security_round005` 02, 03 |
| R17 | No writable data volume in the container | HIGH | **FIXED in the deployment files** (P08); runtime proof PENDING_DOCKER | `test_storage_round006` 01 to 04 |
| R18 | ADMIN = OWNER | LOW to MEDIUM | **FIXED** (P11, owner-approved) | `test_authorization_round006` 01 to 03 |
| (deps) | 60 advisories in certifi, pillow, urllib3 | — | **PARTIAL** (P10b): certifi and urllib3 fully fixed; pillow 12.3.0 leaves 43 advisories, because pillow 13 conflicts with Streamlit 1.62's `pillow<13` | `ROUND006_DEPENDENCY_SCAN.json` |

## 2. New this round

| # | Finding | Severity | State |
| --- | --- | --- | --- |
| R24 | A record with no owner is visible to OWNER and ADMIN of every tenant | LOW to MEDIUM (legacy data only; new records are always claimed) | PENDING_OWNER_ACTION (proposal C2-2); pinned by `test_authorization_round006` 12 |
| R25 | No per-tenant storage quota | MEDIUM (availability) | OPEN: proposal in `ROUND006_RESOURCE_POLICY_PROPOSAL.md` |
| R26 | `use_ai_coach` is granted and checked nowhere; `delete_own_upload` has no action | LOW | PENDING_OWNER_ACTION (C2-4, C2-5) |
| R27 | pillow 13 is blocked by the pinned Streamlit 1.62.0 | — | PENDING_OWNER_ACTION: a Streamlit 1.67 + pillow 13 upgrade is a separate decision |

## 3. Still open from earlier rounds

| # | Finding | State |
| --- | --- | --- |
| R5 | no real identity provider | PENDING_CONFIGURATION |
| R6 | no container built | PENDING_DOCKER |
| R10 | developer toggle for every role | PENDING_OWNER_ACTION (22) |
| R11 | shared content-addressed uploads | PENDING_OWNER_ACTION (23) |
| R13 | research apps have no tenant model | PENDING_OWNER_ACTION (17) |
| R14 | Coach re-queries the model server per answer | OPEN |
| R19 | scoreboard same-analysis race | OPEN |
| R20 | Coach model not deployed (by design while unapproved) | INFO |
| R21 | orphan partial analysis records | OPEN |
| R22 | uncoded storage error on upload | OPEN |
| R23 | analyses lost on restart; no queue | OPEN |

## 4. External findings

None received. Template: `ROUND005_SECURITY_REMEDIATION_REGISTER.json` →
`external_finding_template`.
