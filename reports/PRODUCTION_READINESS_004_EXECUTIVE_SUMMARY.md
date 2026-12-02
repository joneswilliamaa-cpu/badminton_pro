# Production readiness round 004: executive summary

For the project owner and anyone deciding on a release. Date: 2026-11-18.
Full report: `BADMINTON_PRODUCTION_READINESS_004_FINAL.md`.

## Verdict

**Not ready for production. Commercial release remains blocked.** The code that this round
could build is built and tested. What remains needs people, credentials, legal approvals and a
Docker machine, none of which engineering can supply.

The release gate reports **RELEASE_BLOCKED**: 2 of its 8 checks pass (tenant enforcement,
security tests).

## What changed this round

- **Access control no longer depends on how the app is started.** In production or multi-user
  mode, every route to the data is checked, including scripts and the other apps. Two flaws were
  found and fixed:
  - one company's administrator could fetch another company's stored video by its file path;
  - malformed sign-in identities were accepted.
- **Shots are no longer credited to the wrong player by default.** Reports, player pages, rally
  lists, the AI Coach and data exports count a shot for a player only when the evidence confirms
  or strongly infers it. Uncertain shots are shown and counted as "not attributed".
- **Possible player mix-ups in doubles are flagged, never silently "fixed".** Five pages show a
  warning wherever two players may have been swapped. Nothing is changed until a person confirms.
- **AI Coach.** It now gives every player's court position, which closes the long-standing O20
  finding. A benchmark of 110 synthetic answers gave:
  - 0 numbers without a source;
  - 0 false claims that missing data exists;
  - the same rally count as the analysis.
- **A release gate** now refuses release until every condition is met.

## Test evidence

- **Full regression:** VALID_PASS. 124 of 124 modules ran: 4,067 tests passed and 4 failed. The
  4 are the long-standing known failures; none is new.
- **Earlier runs:** two full runs failed first on problems this round introduced. Both were
  fixed without weakening any test, and both failures are recorded.
- **Security probes:** hostile names rendered on all 25 pages 182 times, with 0 injections.
- **Concurrent uploads:** 1 to 16 simultaneous uploads, including a process killed mid-upload,
  stayed isolated.
- **Data limits:** all results are on synthetic data. Accuracy on real matches is **not
  evaluated**, because no eligible real footage exists.

## What only the owner can unblock

1. **Sign-in:** choose and configure an identity provider (status PENDING_CONFIGURATION). Then a
   person must test real sign-in.
2. **Docker:** build and scan the image on a machine with Docker (status PENDING_DOCKER).
3. **Model approvals:** owner and legal approval for each of the 15 models. None is approved.
4. **Dataset licences:**

   | Category | Files |
   | --- | --- |
   | Need legal review | 131,753 |
   | Research-only | 14,663 |
   | Restricted broadcast | 11,435 |
   | Unknown provenance | 3,125 |

5. **People and paperwork:** participant consent (none recorded), a rights reviewer, a dataset
   approver, two annotators, and a lawyer's review of the data pack.
6. **Changes to your own files:** review the three edits made to them at the brief's direction,
   and decide the open items in `ROUND004_OWNER_DECISION_REGISTER.md`.

No approval, consent, licence or clearance was created on your behalf. Nothing was committed or
pushed. Git HEAD is unchanged at `d516b481483891e650677688f77f74cbfb2548a5`.
