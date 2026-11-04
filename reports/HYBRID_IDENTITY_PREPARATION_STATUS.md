# Hybrid identity: preparation status (2026-10-09, second round)

**For:** the project owner.

**What this round covers:** only work that needs neither your approval nor resources that do not exist.

**Where things stand:**

- **Production:** the legacy identity is unchanged.
- **The hybrid layer:** disabled, with `rollout: off` and the crossing resolver off.
- **Readiness:** NOT_READY_FOR_PRODUCTION, 15 PASS / 5 BLOCKED / 3 FAIL. No gate moved.
- **Real participants, reviewer registrations, footage rights, annotations and independent validation:** none exist, and none is claimed.

## 1. Completed actions (verified, with evidence)

| # | action | evidence |
|---|---|---|
| 0 | checkpoint verified before any change: configs byte-identical to the Stage A baseline; production `mode: legacy`; hybrid off; 8502 still the trial instance; 0 real participants; readiness 15/5/3; peer session idle | `stageA_baseline.json` comparison; `scripts/hybrid_trial.py status` |
| 1 | **owner-action checklist**, computed from records: 9 items; O1–O3, O6 and O7 OPEN; O4 and O5 WAITING; O8 not requested; O9 not available | `HYBRID_IDENTITY_OWNER_ACTION_CHECKLIST.md`, `scripts/hybrid_owner_checklist.py` → `outputs/hybrid_identity_trial/owner_checklist.json`; new EMPTY record `config/hybrid_identity_owner_decisions.json` (no decision written) |
| 2 | **four-person reviewer workflow:** registry check (read-only), owner template (placeholders only), sandbox rehearsal **28/28 PASS** (separation, authorization, blindness, permissions, full workflow) | `scripts/hybrid_gt_team.py`; `gt_team_check.json`, `reviewer_registry_entries.TEMPLATE.json`, `gt_workflow_rehearsal.json` |
| 2a | **separation gap closed:** an admin-scope holder could be assigned as annotator or adjudicator, and a reviewer could take an admin token; both are now refused | `src/identity_gt/service.py`; `test_identity_gt.py::test_43` (43/43) |
| 3 | **154-segment queue** built once and pinned (sha256 `f2f71821…`); validated in a sandbox: 5/5 videos, 154/154 segments, 154/154 frames, 18/19 trial items covered (i18 not); **not** frozen in the real store | `scripts/hybrid_trial_gt_manifest.py`; `outputs/hybrid_identity_trial/gt_queue/` (`queue.csv`, `validation.json`) |
| 3a | **blind-review protocol and adjudication workflow**, for the reviewers and the admin | `HYBRID_IDENTITY_GT_REVIEW_PROTOCOL.md` |
| 4 | **trial dashboard and isolation re-verified:** isolation selftest PASS (369 protected files unchanged, legacy identical, RB1–RB5); the live screen on 8502 shows the study caption with items and code matching disk; test accounts appear only as excluded counts (6) | `isolation_check.json` (15:52:35); `trial_analysis.json` (`excluded_counts_only`) |
| 5 | **reproducible analysis pipeline:** accuracy against human GT only; response times; question burden; corrections; abstentions; unresolved cases; agreement; hashed inputs and result (two runs, same `result_sha256`) | `scripts/hybrid_trial_analyze.py`; test 74 (exact arithmetic on a synthetic export, test accounts excluded) |
| 6 | **collection checklist and intake gate:** independence by sha256, the rights and consent gates, whole-source split before analysis, progress to ≥ 30 pairs and about 5.5 h; status `NOT_STARTED`; lineage audit current | `HYBRID_IDENTITY_DATA_COLLECTION_CHECKLIST.md`; `scripts/hybrid_collection_intake.py` (test 75); `COLLECTION_MANIFEST.template.json` |
| 7 | **provider evaluation gate:** evaluation is permitted only with an owner-approved licence and independently labelled data; all 3 providers refused on both counts; **no evaluation run** | `scripts/hybrid_provider_eval_gate.py` → `provider_eval_gate.json` |
| 8 | **performance policy preserved:** `config/hybrid_identity.yaml` byte-identical; the policy is still PROPOSED | hash comparison |
| 9 | **gates re-run** for consistency (no new valid evidence exists): statuses identical, R18 now records 75/75 hybrid tests; suites show 0 new failures (20 hybrid-adjacent modules, 15 annotation modules) | `HYBRID_READINESS.json` (sha256 `b71f0aab…`), `test_results.json` (both) |
| 10 | production legacy, hybrid disabled, rollback available; **nothing committed or deployed** | git HEAD `bb4363a`; production configs unchanged |
| — | **report correction:** the trial report had the rights counts wrong. It said 13 and 4; the registry gives 16 items NEEDS_HUMAN_RIGHTS_REVIEW and 3 with no record | `HYBRID_IDENTITY_REAL_USER_TRIAL.md` §2 |

## 2. Owner decisions (not taken for you)

| | decision | recorded in |
|---|---|---|
| O1 | approve (or edit, then approve) the trial consent text | `config/hybrid_identity_owner_decisions.json` |
| O2 | confirm or decline showing the trial footage, which needs rights and players' consent for 5 sources; or rebuild the trial from consented footage | `config/hybrid_identity.trial.yaml` (`trial.footage_use_confirmed_by`), rights and consent registries |
| O3 | register four different people: 2 annotators, 1 adjudicator and 1 admin | `config/reviewer_registry.json` |
| O5 | recruit participants and sign off the trial | `outputs/hybrid_identity/real_user_trials.json` |
| O6 | record and declare new doubles footage | registries, plus `collection_manifest.json` |
| O7 | approve or amend the performance policy | `config/hybrid_identity_owner_decisions.json` |
| O8 | (optional) approve an identification provider | its registry |

## 3. Unavailable resources

- **People:**
  - real trial participants: 0;
  - registered identity reviewers: 0 of 4 (the registry has 1 person, with no identity scope).
- **Footage:**
  - consented, source-independent doubles footage: 0 h of about 5.5 h; 0 of 30 teammate pairs;
  - 0 rights declarations and 0 first-party consent sessions on record.
- **Ground truth:** no human identity labels exist on any clip. Every existing label is model-made.
- **An independent final test:** none exists. The declared one shares its source with development.

## 4. Blocked work (and what unblocks it)

| work | blocked on |
|---|---|
| freezing the GT queue and labelling it (O4, R11, R12) | O2 (footage shown to reviewers) and O3 (the team) |
| trial-item accuracy, and a signed-off trial (R07) | O1, O2, O5; accuracy also needs frozen GT |
| calibration and enabling the crossing resolver (R19) | O6, then the anchor count under the unchanged pre-registered rule |
| final benchmark (R13) | O6 (final-test sources) plus the GT process on them |
| provider evaluation | O8 and independent human-labelled data |
| R14/R15 resting on an approved policy | O7 |
| rollout proposal (O9) | all 23 gates passing on valid evidence |

**Still FAIL, independent of people:**

- **R01:** automatic precision 0.7632 on the development clip.
- **R20:** automatic coverage is 9–62 % of policy v2 on 4 of 5 clean clips.
- **R21:** the end-of-clip crossing in acde.

These need engineering judged on independent footage, not new code tuned on the development clips.
