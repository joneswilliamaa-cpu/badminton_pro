# Round 005: multi-user reliability

For the project owner and whoever operates a shared deployment. Date: 2026-11-18. Task
BADMINTON-PRODUCTION-READINESS-005, E4.

**Status: PARTIAL.** Measured in-process and on a scratch copy of the code, with synthetic data
only. No container, no real network and no real sign-in were involved (PENDING_DOCKER,
PENDING_CONFIGURATION).

## 1. Results

| Scenario | How tested | Result |
| --- | --- | --- |
| Concurrent uploads (1, 2, 4, 8, 16; identical and different content; failures among them) | `tests/test_upload_round004.py`, `test_upload_single_user.py`, `test_upload_isolation.py` (final regression) | isolated; no corruption; identical bytes stored once |
| Process killed mid-upload | `test_upload_round004` 07 | no partial file becomes a stored file; swept when stale |
| Concurrent analyses | perf baseline: two analyses at once on one RTX 3060 | both complete, but with **no throughput gain**: the GPU time-slices unevenly (185 s and 349 s). Memory roughly doubles (GPU 4.8 GB, RAM 5.0 GB) |
| Multiple tenants at once | `test_service_boundary` 06 to 16; `test_security_round005` 03 (alice and bob renaming at the same moment) | no cross-tenant read or write; no lost update (after this round's fix) |
| Shared record under concurrent writes | `test_security_round005` 02 and 03 | **defect found and fixed**: before the fix, 2 simultaneous renames lost a name in 20 of 20 trials (R15). Now 0 losses over 10 trials of 8 writers, in enforced processes |
| Multiple dashboard sessions | per-session state is Streamlit's; `check_session` clears a session whose user changes (`test_security_round005` 01) | **NOT_VALIDATED** with simultaneous real browser sessions (no deployment) |
| Analysis interrupted (process killed after 150 frames) | reliability probe on the copy | no complete record is written, and the dashboard does not list it. **A 1.9 MB partial `.jsonl` is left behind with nothing to clean it up** (R21) |
| Half-written analysis record | reliability probe | skipped by every listing; loading it returns nothing; no exception |
| Storage that cannot be written (upload) | reliability probe | the upload fails, but with a bare `FileNotFoundError`, not a coded `PipelineError`. The user sees a generic error: the image disables Streamlit's error details, so no traceback is shown (R22) |
| Application or worker restart | reliability probe (new process) | **every running analysis is forgotten**. Runs are tracked in process memory; there is no queue or job record. After a restart the subprocess may still finish and write its record (Windows), or is killed with the container (Linux), and the user must re-run (R23) |
| Database unavailable | not applicable | there is no database: all state is files on two volumes (`ROUND005_BACKUP_AND_RECOVERY_PLAN.md` §1) |
| Queue recovery | not applicable | no queue exists |

## 2. New findings (added to `ROUND005_SECURITY_REMEDIATION_REGISTER.json`)

| # | Finding | Severity | State |
| --- | --- | --- | --- |
| R21 | An interrupted analysis leaves an orphan partial `.jsonl` (about 0.4 MB per second of video processed) that no sweep removes | LOW (disk) | OPEN: proposed as a cleanup of `.jsonl` files without a `.json` older than the timeout |
| R22 | Unwritable upload storage surfaces as an uncoded exception | LOW | OPEN: proposed as `PipelineError("STORAGE_UNAVAILABLE")` in `pipeline_service` (your file, so a decision) |
| R23 | Analyses in progress are lost on restart; no job queue | MEDIUM (operations) | OPEN: part of the queue proposal in `ROUND005_RESOURCE_LIMIT_PROPOSAL.md` |

## 3. What a deployed test must add (on a Docker machine)

- Several signed-in browsers from two tenants at once, uploading and analysing.
- Restart the app container mid-analysis and check: the user is told, nothing half-written is
  listed, and the data volumes are intact.
- Fill the data volume and check the upload refusal.
- Run with the resource limits chosen under decision 15a.
