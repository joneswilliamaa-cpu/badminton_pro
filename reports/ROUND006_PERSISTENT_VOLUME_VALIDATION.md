# Round 006: persistent volume validation

For the project owner and whoever operates the deployment. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, A3 and A4.

**Status: PARTIAL.**
- Patch P08 (owner-approved) is applied.
- Validated statically and at the application level, with synthetic data only.
- **The container persistence tests require Docker, which is not available
  (PENDING_DOCKER).** No container test is reported.

## 1. A3 tests: what was run and what was not

| Brief test | Done here | Result | Evidence |
| --- | --- | --- | --- |
| Upload video | through the real guarded `pipeline_service` into a temporary "volume" | stored | `test_storage_round006` 04 |
| Start analysis | not in a container; analysis runs were measured from a scratch copy | — | `ROUND006_PERFORMANCE_REVALIDATION.md` |
| Restart container | **application-level stand-in**: records written by one process are read by a new process from the same volume folder | persisted | `test_storage_round006` 04 |
| Confirm authorised data persistence | tenant A reads its analysis, names and stored video after the "restart" | yes | 04; backup drill |
| Confirm unauthorised access denial | tenant B cannot open, list or read names of tenant A after the "restart", and the reverse | denied | 04 |
| Interrupt processing / restart worker | interrupted upload: no partial file is stored, and it is swept. Interrupted analysis: an orphan `.jsonl` stays (R21) | partial | `test_upload_round004` 07; round-005 reliability probe |
| Temporary files cleaned safely | failing write and full disk leave no temp file | yes | `test_storage_round006` 05, 06 |
| Completed outputs remain accessible | yes, after restart and after a restore | yes | 04; `ROUND006_BACKUP_RESTORE_TEST.md` |
| Fill a test volume to its quota | **free space simulated** (the injected free-space check), not a real volume | `UPLOAD_NO_SPACE`, nothing left | 05 |
| Graceful storage exhaustion | a write failing mid-upload gives `UPLOAD_INTERRUPTED`, cleaned up | yes | 06 |
| No leaks between tenants | yes in every step above | yes | 04 |
| **Real container restart, read-only root, writable volume only** | **not run** | PENDING_DOCKER | build procedure §3 step 5 |

## 2. A4 acceptance

| Criterion | State |
| --- | --- |
| Root filesystem remains read-only | configured (`read_only: true` kept); runtime check PENDING_DOCKER |
| Only approved paths writable | configured: `/app/outputs` (appdata), `/data/access`, `/data/uploads` (unused), tmpfs `/tmp` (`test_storage_round006` 01); runtime check PENDING_DOCKER |
| Uploads and analysis outputs persist across restart | application level: yes; container: PENDING_DOCKER |
| Tenant isolation enforced | yes |
| No unauthorised filesystem access | no user-controlled absolute path; no name or id escapes the root (`test_storage_round006` 07; `test_service_boundary` 07) |
| Storage exhaustion gives a safe error | uploads: yes. Analyses: a failing write ends the run with PIPELINE_FAILED and leaves an orphan `.jsonl` (R21) |

The release gate's new `persistent_storage` condition reports PENDING_DOCKER: configured, not
yet proven in a container.
