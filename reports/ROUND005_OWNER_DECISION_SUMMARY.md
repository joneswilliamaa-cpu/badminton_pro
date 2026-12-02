# Round 005: your decisions, in one page

For the project owner. Date: 2026-11-18. The full register is
`ROUND005_OWNER_DECISION_REGISTER.md`; the patches are in `ROUND005_OWNER_PATCH_CATALOG.md`.

**Nothing was decided for you.** 29 rows are pending:
- the 21 rows of the round-004 register, with IDs kept; row 15 is now split into 15a (limits)
  and 15b (backups);
- the overview warning (1f), now tracked separately;
- 6 new rows (18 to 23).

10 decisions have a ready, validated patch that stays unapplied until you decide.

## Decide first: these unblock a deployment

| ID | Decision | Ready to act? |
| --- | --- | --- |
| 7 | Sign-in route, provider and role-file owner | yes: comparison and configuration guide written |
| 8 | A machine with Docker | yes: build procedure written |
| 19 | Writable data volume for the container (**HIGH**: as configured the container cannot store uploads or analyses) | patch P08 |
| 15a | Resource limits (values) | patch P05 makes them required; measurements in `ROUND005_PERFORMANCE_BASELINE.md` |
| 15b | Backup policy (RPO, RTO, retention) and a restore test | options in `ROUND005_BACKUP_AND_RECOVERY_PLAN.md` |
| 21 | Security upgrades of certifi, pillow and urllib3 (60 published advisories) | patch P10; needs an install and full regression |

## Then: your files and behaviour choices

| ID | Decision | Patch | Effect on tests if accepted |
| --- | --- | --- | --- |
| 1a, 1b, 1c, 1f | Keep or reject round 004's edits to your report, Players and Overview | reject: P09 | rejecting fails `test_identity_warnings` 13 (it pins the warning) |
| 1d | Experimental label on every distance and speed tile | P01 | none |
| 1e | Video signature check on local uploads | P02 | 2 tests need updating |
| 2 | Blank the legacy `player_id` for uncertain hitters | P03 | 4 tests need review |
| 5 | Fix pipeline timing (pinned file; re-freeze) | P04 | none; re-freeze needed |
| 16 | Match report counts by hitter state | P06 | none |
| 18 | Name-store lock inside your file | P07 | none |
| 3, 4, 6, 17, 20, 22, 23 | Wording, in-file checks, O20 wording, research apps, ADMIN permissions, developer toggle, shared upload storage | none | — |

## Needs people outside engineering

| ID | Who |
| --- | --- |
| 9 | a lawyer, to review `ROUND005_LEGAL_REVIEW_PACK.md` |
| 10 | a rights reviewer |
| 11 | participants' signed consent, collected per `ROUND005_CONSENT_WORKFLOW_SPEC.md` |
| 12 | two independent annotators |
| 13 | a dataset approver |
| 14 | model and dataset approvals with evidence (0 of 15 models approved) |
| — | an independent penetration tester (`ROUND005_PENETRATION_TEST_PLAN.md`) |

## How to record a decision

Write it in §3 of the register: approved, rejected or deferred, with your name and date. For a
patch:

```
python -X utf8 scripts/owner_patch.py check  reports/round005_owner_patches/<P>.json
python -X utf8 scripts/owner_patch.py apply  reports/round005_owner_patches/<P>.json --confirm --decision-ref "<your note>"
```
