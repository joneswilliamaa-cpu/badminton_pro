# Production readiness round 005: executive summary

For the project owner and anyone deciding on a release. Date: 2026-11-18. Full report:
`BADMINTON_PRODUCTION_READINESS_005_FINAL.md`.

## Verdict

**Not ready for production. Commercial release remains blocked.**
- The release gate now checks 15 conditions and passes 2: tenant isolation and the automated
  security tests.
- The other 13 wait on things engineering cannot supply:
  - a sign-in provider;
  - a machine with Docker;
  - an independent security tester;
  - model and dataset approvals;
  - participant consent;
  - legal review;
  - your decisions.

Nothing was committed, pushed or released. Git HEAD is unchanged at
`d516b481483891e650677688f77f74cbfb2548a5`.

## What this round found

| Finding | Severity | Done |
| --- | --- | --- |
| Two people renaming players at the same moment could erase each other's names, even across different clubs (lost in 20 of 20 trials) | MEDIUM | **fixed** for every shared deployment; a fix inside your file is prepared |
| A failed analysis showed internal error details and server paths to the user | LOW | **fixed** for shared deployments |
| As configured, the production container cannot save uploads or analyses: it has no writable data folder | HIGH | fix prepared (P08); needs your decision and a Docker build to confirm |
| Three software libraries the product ships have 60 published security advisories | — | upgrade prepared (P10); needs your decision and a full test run |
| The ADMIN role can do everything OWNER can, including managing users | LOW to MEDIUM | your decision |

## Measured

- **Speed:** an analysis runs at about one ninth of real time on the RTX 3060: a 20-second clip
  takes 3 minutes.
- **Bottleneck:** shuttle detection uses three quarters of that time.
- **Concurrency:** two analyses at once are no faster in total.
- **Timeout:** the current time limit stops videos longer than about 6.5 minutes.

## Test evidence

| Check | Result |
| --- | --- |
| Full regression | 125 of 125 modules ran: 4,086 tests passed and 4 failed. The 4 are the long-standing known failures; none is new |
| Tests run separately (46 modules) | identical to last round |
| Security tests | 178 passed, 0 failed |
| Hostile names on all 25 pages | 0 injections |
| AI Coach, 110 answers | 0 unsupported numbers. The real language model's own wording never reached the screen, so that path remains unvalidated |
| Rollback | drilled on a copy and verified; a tampered file correctly stopped it |
| Data used | synthetic only. Accuracy on real matches is not evaluated, because no real video is cleared |

## What only you can do

| Priority | Action |
| --- | --- |
| First | choose and configure sign-in (decision 7) |
| First | provide a Docker machine (8) |
| First | approve the data-volume fix (19) |
| First | set resource limits (15a) and a backup policy (15b) |
| First | decide the library upgrades (21) |
| Then | the 7 prepared patches for your files and behaviour choices (decisions 1a to 1f, 2, 5, 16, 18). With the 3 above (P05, P08, P10), all 10 patches are tested on a copy and apply only with your confirmation |
| People | a lawyer, a rights reviewer, a dataset approver, two annotators, participant consent, and an independent penetration tester |

29 decisions are pending in `ROUND005_OWNER_DECISION_REGISTER.md`. The one-page version is
`ROUND005_OWNER_DECISION_SUMMARY.md`. None was made for you, and no approval, consent or licence
was created.
