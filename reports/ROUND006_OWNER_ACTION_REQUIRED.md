# Round 006: what only you can do

For the project owner. Date: 2026-11-20. In order of what unblocks the most.

## To deploy at all

1. **Decision 7.** Choose the sign-in route (proxy recommended by the design) and a provider.
   Write the role file. Put user-management duties on an OWNER account: ADMIN no longer has
   them.
2. **Decision 8.** Provide a machine with Docker. Then follow `ROUND006_DOCKER_BUILD_RESULTS.md`
   §3, including the new storage and limits checks.
3. **Decision 15a values.** Set `APP_CPU_LIMIT` and `APP_MEMORY_LIMIT` (see
   `ROUND006_RESOURCE_POLICY_PROPOSAL.md`), and write `config/production_resource_limits.json`.
4. **Decision 15b.** Choose RPO, RTO and retention. Run a real backup and a restore test and
   record them (`ROUND006_BACKUP_POLICY_PROPOSAL.md` §3).
5. **Real sign-in.** After 1 and 2, a person does the seven sign-in checks and records
   `reports/REAL_SIGN_IN_VALIDATION.json`.

## To finish the security picture

6. **Independent tester.** Engage one with `ROUND006_EXTERNAL_SECURITY_TEST_PACKAGE.md`.
7. **Decision 27.** Plan Streamlit 1.67 + pillow 13, which removes the remaining 43 pillow
   advisories.
8. **Decisions 24, 25, 26.** Unowned-record visibility, a storage quota, the unchecked
   permissions.

## For commercial release (outside engineering)

9. **Decisions 9 to 14.** A lawyer, a rights reviewer, participant consent, two annotators, a
   dataset approver, and model and dataset approvals. Contact, stroke and court models need
   rights or replacement.

## Smaller choices

10. **Decisions 3, 4, 6, 17, 22, 23, 28, 29.** Wording, in-file checks, O20 wording, research
    apps, developer toggle, per-tenant storage, lock alignment, the PLAYER role.

**Not to do:** paste secrets into a conversation.
