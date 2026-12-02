# Round 006: backup policy proposal

For the project owner (decision 15b) and the operator who will run backups. Date: 2026-11-20.
Task BADMINTON-PRODUCTION-READINESS-006, E1 and E2.

**Status: PENDING_OWNER_ACTION.**
- No retention period, RPO or RTO was chosen. They are options for you.
- The procedure itself was tested on synthetic data (`ROUND006_BACKUP_RESTORE_TEST.md`).

## 1. What exists (E1; no database)

| Item | Storage | Volume |
| --- | --- | --- |
| MongoDB records, GridFS files | **do not exist**: no code uses MongoDB or GridFS | — |
| Uploaded videos | files, content-addressed | appdata (P08) |
| Analysis records | `.json` + `.jsonl` files per analysis | appdata |
| Reports | not stored (generated on download) | — |
| Player-name mappings | one JSON file | appdata |
| Scoreboard | one folder per analysis | appdata |
| User records, roles and tenants | the role file (a Docker secret) | secret store |
| Tenant configuration | the role file | secret store |
| Ownership registry, audit log | JSON / JSONL files | access |
| Model registry, dataset metadata, rights and consent metadata | `config/*.json`, ledgers | the repository (version control) |

## 2. Proposal (options; choose one per line)

| Item | Options |
| --- | --- |
| What | the `appdata` and `access` volumes together, plus the role file from the secret store |
| Excluded | `/app/outputs/uploads/staging` (transient; never restored) |
| Frequency | (a) nightly full; (b) nightly incremental + weekly full; (c) storage-level snapshots |
| Retention | (a) 7 daily + 4 weekly; (b) 30 daily + 12 monthly; (c) as legal advice requires. **Must not keep personal video longer than consent allows** |
| Encryption | at rest, with keys outside the backup store; TLS in transit |
| Destination and off-site | a second location or region in a jurisdiction the lawyer accepts |
| Access controls | a named operator role; credentials separate from production; deletion protection |
| Integrity | a SHA-256 list with every backup; verify after writing; re-verify monthly |
| Monitoring | alert on a missed or failed backup, and on a verification mismatch |
| Restore testing | quarterly restore into an isolated environment, using the drill's steps |
| RPO | about 24 h with (a); hours with (b); minutes with (c) |
| RTO | measure it in the restore test. The drill restored 11 files in 0.01 s; real RTO scales with volume size |
| Disaster recovery | `ROUND005_BACKUP_AND_RECOVERY_PLAN.md` §6 |

## 3. To close the gate condition

1. Choose the options. Write `config/backup_policy.json` with `rpo`, `rto`, `retention`,
   `approved_by` and `approved_on`.
2. Run the real backup.
3. Restore it into an isolated environment.
4. Record `reports/BACKUP_RESTORE_TEST.json` (`result`, `restore_verified`,
   `measured_rto_seconds`, `performed_by`, `performed_on`, `backup_id`).
