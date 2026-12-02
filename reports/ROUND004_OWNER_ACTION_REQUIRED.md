# Round 004: what only you can do

For the project owner. Date: 2026-11-18. In order of what unblocks the most.

## Blocking a multi-user deployment

1. **Choose and configure an identity provider.** Put its issuer, client and secrets in your own
   `secrets/oauth2_proxy.env`, never in the repository. Write the role file. Then run
   `python scripts/check_auth_configuration.py` until nothing is missing.
2. **Do the seven real sign-in checks** in `ROUND004_AUTHENTICATION_AUDIT.md` §4, in person,
   through the running deployment.
3. **Build the image on a machine with Docker** and record the two validation files that
   `ROUND004_DOCKER_BUILD_REPORT.md` §3 names. The release gate reads them.
4. **Set resource limits and a backup** for the two data volumes
   (`ROUND004_DEPLOYMENT_SECURITY_AUDIT.md`).

## Blocking commercial release (engineering cannot do these)

5. Model approvals: owner and legal approval for each of the 15 runtime models, bound to its
   checkpoint hash (`config/runtime_model_registry.json` rule).
6. Dataset licence evidence and approval, dataset by dataset.
7. A rights reviewer, a dataset approver, two independent annotators, and a lawyer's review of
   the first-party data pack.
8. Participant consent for any first-party footage, recorded by the person who ran the session.

## Decisions on your files (each is reversible from this round's backups)

9. Review the three edits made at the brief's direction:
   - N1, the report section, in `event_report_service.py`;
   - N2 and N3 in `views/players.py`;
   - the warning call in `views/overview.py`.
10. Decide N4 and N5, blanking legacy `player_id` (register item 2), the label wording (item 3),
    the `match_report_service.py` split (item 16), and in-file checks in `pipeline_service.py`
    (item 4).
11. If you want the pipeline stopwatch fixed, re-freeze `src/unified_pipeline.py` (item 5).

## What to tell this project next round

- Which provider you chose. Do not paste secrets into a conversation.
- Whether Docker is available, and where.
- Your answers to items 2, 3 and 4 of the register.
