# Round 005: backup and recovery plan

For the project owner, who chooses the policy (decision 15b), and the operator who runs it.
Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, E3.

**No policy is selected and no restore was run against real data.** Frequency, retention, RPO
and RTO are listed as options for you to choose. The release gate's `backup_recovery` condition
stays PENDING_OWNER_ACTION until both of these exist:
- `config/backup_policy.json`, written by you;
- a restore test recorded in `reports/BACKUP_RESTORE_TEST.json`.

## 1. What has to be backed up

**The brief names MongoDB and GridFS. This project uses neither.** No code imports `pymongo` or
`gridfs`. Every record is a file. Paths below are the container paths, with patch P08 (decision
19) applied; without P08, `/app/outputs` is not persistent at all.

| Data | Where | Changes | Sensitivity | Notes |
| --- | --- | --- | --- | --- |
| Uploaded videos | `/app/outputs/uploads/` (P08 `appdata` volume) | per upload | **high** (identifiable people) | largest; content-addressed, so each file is written once |
| Analysis outputs | `/app/outputs/analysis/` | per analysis | high (derived personal data) | about 0.4 MB per second of video |
| Player-name mappings | `/app/outputs/player_names.json` | per rename | personal | one file, rewritten whole |
| Scoreboard records | `/app/outputs/scoreboard/<analysis>/` | per edit | low | |
| Ownership registry and access audit | `/data/access/` (`access` volume) | per action | high (decides access); audit is evidence | back up together with the data it governs |
| Upload staging | `/data/uploads/staging` (or `/app/outputs/uploads/staging` with P08) | transient | — | **exclude**; never restore |
| Configuration | the repository (`config/`, `deploy/`) and the secrets outside it | per release | secrets: critical | the repository is version-controlled; secrets go to the secret manager's own backup, **never into a data backup** |
| Model registry, dataset and rights metadata | `config/runtime_model_registry.json`, `config/dataset_provenance.json`, `config/*consent*`, `config/*rights*`, ledgers | per decision | legal evidence | version control **plus** an immutable copy, because these are the audit trail |

## 2. Options (choose one per line)

| Item | Options |
| --- | --- |
| Frequency | (a) nightly full copy of both volumes; (b) nightly incremental + weekly full; (c) continuous snapshot of the volume's storage, if the platform offers it |
| Retention | (a) 7 daily + 4 weekly; (b) 30 daily + 12 monthly; (c) as legal advice requires (legal pack question 4). **Retention of personal video must not exceed the consented retention**, so backups must honour deletion (§4) |
| RPO (data you accept to lose) | 24 h with (a); a few hours with (b); minutes with (c) |
| RTO (time to restore) | depends on volume size: measure in the restore test (§5) |
| Encryption | at rest, with keys held outside the backup storage (required for personal data); in transit, TLS |
| Access control | backup storage readable only by a named operator role; separate credentials from production; deletion protection (object lock or similar) |
| Off-site | a second location or provider region; choose a jurisdiction the lawyer approves (legal pack question 5) |

## 3. Integrity

- **At each backup:** store the SHA-256 list of every file. Uploads are already named by their
  digest, so a mismatch is detectable.
- **Monthly:** verify the copy against that list.
- **The ownership registry and audit log:** back up at the same instant as the data they
  describe, so that a restored analysis is never left without its owner.

## 4. Deletion and withdrawal

When a participant withdraws, or a tenant deletes a video, the copies in backups must be:
- deleted;
- or made unrecoverable;
- or expire within the retention window the lawyer accepts.

Record which option applies. This is a legal question, not an engineering default.

## 5. Restore test (required before release; never on production data)

1. Restore the latest backup into an **isolated** staging deployment, not production.
2. Verify the file digests against the backup's list.
3. Sign in as a test user from each of two tenants. Check that:
   - each sees exactly its own analyses;
   - names and scoreboards are present;
   - an analysis opens.
4. Time it. That is the measured RTO.
5. Record the result in `reports/BACKUP_RESTORE_TEST.json`:
   - `result`;
   - `restore_verified`;
   - `measured_rto_seconds`;
   - `performed_by`;
   - `performed_on`;
   - `backup_id`.

## 6. Disaster recovery outline

| Event | Recovery |
| --- | --- |
| Host lost | new host, the pinned images, secrets from the secret manager, volumes from the last backup, restore test steps 2 and 3 |
| Volume corrupted | stop the stack; restore that volume from the last verified backup; re-run integrity checks |
| Secret leaked | rotate at the provider and in the secret manager; invalidate sessions (rotate the cookie secret and the proxy secret); review the audit log |
| Bad release | roll back to the previous image digest; data volumes are untouched by image changes |

**Analyses in progress are lost on any restart.** There is no persistent queue
(`ROUND005_MULTIUSER_RELIABILITY.md`), so users re-run them.
