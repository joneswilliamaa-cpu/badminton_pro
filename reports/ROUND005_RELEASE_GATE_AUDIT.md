# Round 005: release gate audit

For the project owner and anyone deciding on a release. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, workstream I.

**Result: RELEASE_BLOCKED. 2 of 15 conditions pass. COMMERCIAL_RELEASE_BLOCKED.** Machine-readable
results: `ROUND005_RELEASE_GATE_RESULTS.json`, produced by `scripts/production_release_gate.py`
after the final regression.

## 1. What changed in the gate this round

The gate (created in round 004) now evaluates the brief's 15 conditions, each on its own record:

| # | Brief condition | Gate condition | New this round |
| --- | --- | --- | --- |
| 1 | Authentication configuration | `authentication` (configuration only) | split |
| 2 | Real authentication validation | `real_authentication` | **new** |
| 3 | Backend tenant isolation | `tenant_enforcement` | — |
| 4 | Security test status | `security_tests` (reads the latest round's record by round number) | updated |
| 5 | External penetration test | `external_penetration_test` | **new** |
| 6 | Docker image build | `deployment` (now requires `deployment_mode: commercial_production` and an image digest) | strengthened |
| 7 | Container security | `container_security` | **new** |
| 8 | Dependency scan | `dependencies` (now also requires an in-image vulnerability scan) | strengthened |
| 9 | Production resource limits | `resource_limits` | **new** |
| 10 | Backup and recovery readiness | `backup_recovery` | **new** |
| 11 | Model approvals | `models` | — |
| 12 | Dataset approvals | `datasets` | — |
| 13 | Rights and consent approvals | `rights_and_consent` | — |
| 14 | Real-footage evaluation eligibility | `real_footage_evaluation` | **new** |
| 15 | Runtime packaging eligibility | `runtime_packaging` | **new** |

Properties:
- **Deny by default.** Overall PASS needs all 15. A missing record is PENDING or FAIL, never
  PASS. An exception fails closed. All three are pinned by `tests/test_production_release_gate.py`
  01, 03 and 04.
- **Read only.** The gate reads records and writes none (test 06). It creates no approval,
  consent or flag.
- **Development or mock evidence never counts.** Each case is a test:

  | Evidence | Never satisfies | Test |
  | --- | --- | --- |
  | a development build | `deployment` | 09 |
  | a mock, stand-in, simulated or test provider, or a sign-in against a non-production deployment | `real_authentication` | 08 |
  | automated tests | `external_penetration_test` | 10 |
  | a synthetic video | `real_footage_evaluation` (only records clearing a real video count) | 11 |
  | presence in the registry | `runtime_packaging` (needs PACKAGE_APPROVED) | 11 |
  | presence on disk | `datasets` (needs the provenance status and an approval record) | — |
  | a dependency record without an in-image vulnerability scan | `dependencies` | 12 |

- **The release flag is untouched.** The contact release stays INTEGRATED_DISABLED.

**One change made a condition less strict.** `authentication` now means "configured". Before
this round it also required a real sign-in, which is now the separate condition
`real_authentication`. Both are required for release, so the gate as a whole is not weaker.
Recorded here so the change is visible.

## 2. Results (final run)

| Condition | Status | Why |
| --- | --- | --- |
| authentication | PENDING_CONFIGURATION | 5 items missing: sign-in mode, proxy shared secret, role mapping file, oauth2-proxy provider settings, TLS certificate |
| real_authentication | PENDING_CONFIGURATION | no `reports/REAL_SIGN_IN_VALIDATION.json`; a person must perform the seven checks |
| tenant_enforcement | **PASS** | production mode enforces at the service boundary; the image runs the gated entry in production mode; both hooks present |
| security_tests | **PASS** | `reports/ROUND005_SECURITY_TEST_RESULTS.json`: 0 failures (automated tests, not a penetration test) |
| external_penetration_test | PENDING_EXTERNAL_SECURITY_REVIEW | no independent result |
| deployment | PENDING_DOCKER | no image built |
| container_security | PENDING_DOCKER | no image run |
| dependencies | PENDING_DOCKER | no in-image check; the lock-file scan meanwhile found 60 advisories (decision 21) |
| resource_limits | PENDING_OWNER_ACTION | none in compose; no owner-approved values |
| backup_recovery | PENDING_OWNER_ACTION | no owner-approved policy; no restore test |
| models | PENDING_OWNER_ACTION | 15 of 15 without owner + legal approval |
| datasets | PENDING_OWNER_ACTION | 131,753 need legal review; 14,663 research-only; 11,435 restricted broadcast; 3,125 unknown provenance; 8,314 licensed without an approval record |
| rights_and_consent | PENDING_OWNER_ACTION | 0 consent declarations |
| real_footage_evaluation | PENDING_OWNER_ACTION | 0 videos cleared for evaluation |
| runtime_packaging | PENDING_OWNER_ACTION | 7 of 7 core models not PACKAGE_APPROVED |

## 3. Records that would move each condition (written by people, never by the gate)

| Condition | Record |
| --- | --- |
| authentication | provider configuration, until `scripts/check_auth_configuration.py` reports CONFIGURED_UNVERIFIED |
| real_authentication | `reports/REAL_SIGN_IN_VALIDATION.json` (provider, provider_kind, performed_by, performed_on, evidence_ref, deployment_mode, the seven checks) |
| external_penetration_test | `reports/EXTERNAL_PENTEST_RESULT.json` (tester_organisation, independent, performed_on, scope_ref, report_ref, signed_off_by, open_findings, retest_complete) |
| deployment / container_security / dependencies | `reports/DOCKER_IMAGE_VALIDATION.json`, `reports/CONTAINER_SECURITY_VALIDATION.json`, `reports/DOCKER_PIP_CHECK.json` |
| resource_limits | P05 applied + `config/production_resource_limits.json` |
| backup_recovery | `config/backup_policy.json` + `reports/BACKUP_RESTORE_TEST.json` |
| models / runtime_packaging | approvals in `config/runtime_model_registry.json`, bound to each checkpoint hash |
| datasets | approval records per collection; no blocking status left |
| rights_and_consent / real_footage_evaluation | consent and rights declarations, a reviewer decision, the candidate entry (`ROUND005_REAL_FOOTAGE_GATE.md`) |
