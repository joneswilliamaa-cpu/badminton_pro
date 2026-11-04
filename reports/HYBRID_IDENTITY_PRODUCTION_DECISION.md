# Hybrid identity: production decision

**Decision: NOT_READY_FOR_PRODUCTION. No rollout is proposed.**

Production stays on the legacy identity:

- `config/player_identity.yaml`: `mode: legacy`;
- `config/hybrid_identity.yaml`: `enabled: false`, `rollout: off`, and `instance: production` by default (the file does not set the key).

Nothing in this work switched, or can switch, production. The readiness guard refuses a production rollout while any gate is not PASS. A production instance set to `hybrid` runs as shadow.

## Why

| gate group | state | what is missing | who must act |
|---|---|---|---|
| real users (R07) | BLOCKED: **0 participants** | consent text approved; footage-use confirmation; participants; sign-off | project owner |
| human ground truth (R11, R12) | BLOCKED: **0 reviewers with identity scopes, 0 sessions** | 2 annotators + 1 adjudicator registered; labelling, adjudication, freezing | project owner, then the reviewers |
| final benchmark (R13) | BLOCKED: **no independent final test** (the declared one shares source f274affa with development) | new source-independent doubles footage with rights and players' consent, labelled by humans | project owner |
| calibration (R19) | BLOCKED: 13 of the ≥ 298 anchors needed | about 5.5 h of new doubles footage, ≥ 30 teammate pairs | project owner |
| automatic identity (R01) | FAIL (AUTO precision 0.7632 on the development clip) | — | engineering, after human GT shows whether the failure is real |
| coverage (R20) | FAIL (automatic coverage 9–62 % of policy v2 on 4 of 5 clean clips) | calibrated evidence (R19) | — |
| assisted coverage (R21) | FAIL on one clip (acde: the crossing at the clip end) | an engineering fix, then a real trial | engineering, owner |
| performance (R14, R15) | PASS against a PROPOSED policy | the owner's approval of the policy | project owner |
| providers | none approved; none measured on human labels | human GT on independent footage, then an approval in the registry | project owner |

The rest pass: 15 of 23. Those passes rest on development footage, model-made labels, synthetic tests and simulated users. They show the mechanism works; they do not show that it is right for real people on new footage.

## What this work delivered

- **A non-production trial instance**, verified end to end on port 8502. It has a separate store namespace, refusals at load, at store resolution and at service construction, and no hook into analyses.
- **Isolation and rollback, executed and observed, not only tested:**
  - a full session left 357 protected production files unchanged;
  - legacy output was byte-identical;
  - restarting 8502 without the trial variable restores production behaviour.
- **A frozen, sha256-pinned 19-item trial**, with consent, randomisation, server-side timing, append-only hash-chained records, change and withdrawal records, and an analysis that refuses non-human truth.
- **The human ground-truth path, ready to use:** the protocol, the exact administrative steps, the trial-clip GT task list (154 segments, dry run), and the derivation of item truth from frozen adjudicated GT.
- **A lineage manifest and final-split audit.** The split leak is now documented from the data.
- **A footage plan, declared before collection:** sample sizes, independence unit, diversity and acceptance, with the pre-registered rules unchanged.
- **A provider audit.** All stay disabled.
- **Three isolation defects found and closed, each pinned by a test:**
  - the store-root environment override;
  - the subprocess hook;
  - the re-render reset of the response-time clock.

## Rollout proposal

**None.** A proposal is written only when every mandatory gate passes on independently verified evidence and the owner explicitly approves. Neither condition holds.

## Owner's next actions, in order

1. **Consent and footage.**
   - Approve the trial consent text (`config/hybrid_identity_trial_consent_v1.md`; remove its DRAFT paragraph).
   - Decide whether the trial footage may be shown. Set `trial.footage_use_confirmed_by`, or record why not.
2. **Register the identity GT team** in `config/reviewer_registry.json`: 2 annotators, 1 adjudicator and an admin, four different roles for the same sessions (`HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md` §6).
3. **Run the trial** with real participants and sign it off. That record goes to `outputs/hybrid_identity/real_user_trials.json` (R07).
4. **Collect new doubles footage** under the plan in `HYBRID_IDENTITY_DOUBLES_CALIBRATION.md`, with rights and players' consent recorded before use. Split it by source, before anyone looks, into calibration and final test.
5. **Approve or amend the PROPOSED performance policy** (R14, R15).
6. **Re-run the readiness gates** (`python scripts/hybrid_identity.py readiness`). Only if all 23 pass, decide on a rollout proposal.

## State left running

Port 8502 runs the coach dashboard on the **trial** configuration (`HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml`).

- **On the identity screen:** the screen is the study screen, which refuses to start a session for anyone but test principals until step 1 is done.
- **On every other section:** the dashboard behaves exactly as before.

**Rollback:** restart `run_coach_dashboard.py` without the variable (`HYBRID_IDENTITY_OPERATIONS_AND_ROLLBACK.md` §3).

## Reports

| report | content |
|---|---|
| `HYBRID_IDENTITY_REAL_USER_TRIAL.md` | trial design, isolation, the 8502 verification, metrics, blockers |
| `HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md` | GT system state, protocol, admin actions |
| `HYBRID_IDENTITY_FINAL_SPLIT_AUDIT.md` | lineage and the final-split leak |
| `HYBRID_IDENTITY_DOUBLES_CALIBRATION.md` | calibration state and collection plan |
| `HYBRID_IDENTITY_PROVIDER_EVALUATION.md` | ReID and jersey provider audit |
| `HYBRID_IDENTITY_REGRESSION_AND_PERFORMANCE.md` | tests, regression, isolation, performance |
| `HYBRID_IDENTITY_RELEASE_GATES.md` | all 23 gates with their dimensions |
| `HYBRID_IDENTITY_OPERATIONS_AND_ROLLBACK.md` | instances, commands, rollback, monitoring |
| `HYBRID_IDENTITY_PREPARATION_STATUS.md` | second round: completed actions, owner decisions, unavailable resources, blocked work |
| `HYBRID_IDENTITY_OWNER_ACTION_CHECKLIST.md` | the owner's decisions, each with where it is recorded and how it is checked |
| `HYBRID_IDENTITY_GT_REVIEW_PROTOCOL.md` | instructions for the annotators, adjudicator and GT admin |
| `HYBRID_IDENTITY_DATA_COLLECTION_CHECKLIST.md` | collecting consented, independent doubles footage |
