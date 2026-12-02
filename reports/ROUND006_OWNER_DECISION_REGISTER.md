# Round 006: owner decision register

For the project owner. Date: 2026-11-20. Task BADMINTON-PRODUCTION-READINESS-006, §4.

This register continues `ROUND005_OWNER_DECISION_REGISTER.md`. Its 29 rows keep their IDs, and
round 006 adds rows 24 to 29.
- The decisions recorded this round came from the owner's own answers to explicit questions in
  this session. The verbatim answers are in
  `outputs/stroke_classification/rollback/production_readiness_006_20261119/OWNER_APPROVALS.json`.
- Nothing else was decided for the owner.

## 1. By category

| Category | IDs |
| --- | --- |
| Deployment-critical | 7, 8, 15a, 15b, 19 |
| Security-critical | 1e, 18, 20, 21, 24, 25, 26, 27 |
| User-interface behaviour | 1a, 1b, 1c, 1d, 1f, 3, 6, 22 |
| Analytics behaviour | 2, 16 |
| Performance and resource policy | 5, 15a, 23, 25 |
| Legal and licensing | 9, 14 |
| External-party requirements | 9, 10, 11, 12, 13 |
| Engineering housekeeping | 4, 17, 28, 29 |

## 2. Status

| ID | Decision | Owner decision (2026-11-20) | Patch | State |
| --- | --- | --- | --- | --- |
| 1a | N1: hitter section in the event report | **rejected** | P09 | applied: section removed |
| 1b | N2: swap warning on Players | **rejected** | P09 | applied: warning removed from Players |
| 1c | N3: refused-rename message | **rejected** | P09 | applied: the old "could not be written to disk" message is back (R4 reopened) |
| 1d | N4: experimental label on distance and speed tiles | **approved** | P01 | applied |
| 1e | N5: video signature on local uploads | **approved** | P02 | applied; 2 tests updated to the new behaviour |
| 1f | overview swap banner | **rejected** | P09 | applied: banner removed |
| 2 | blank legacy `player_id` for uncertain hitters | **approved** | P03 | applied; 4 test assertions updated; `legacy_player_id` follow-up fix |
| 3 | player label wording | pending | — | PENDING_OWNER_ACTION |
| 4 | access checks inside `pipeline_service.py` | pending | — | PENDING_OWNER_ACTION |
| 5 | pipeline timing counters (pinned file) | approved, then **withdrawn** by the owner after the fingerprint finding | P04 | applied, then reverted byte-exact; **rejected for now** |
| 6 | O20 wording | pending | — | PENDING_OWNER_ACTION |
| 7 | identity provider, route, role-file owner | pending | — | PENDING_CONFIGURATION |
| 8 | Docker build machine | pending | — | PENDING_DOCKER |
| 9 | legal review | pending | — | BLOCKED_EXTERNAL_DEPENDENCY |
| 10 | rights reviewer | pending | — | BLOCKED_EXTERNAL_DEPENDENCY |
| 11 | participant consent | pending | — | BLOCKED_EXTERNAL_DEPENDENCY |
| 12 | two annotators | pending | — | BLOCKED_EXTERNAL_DEPENDENCY |
| 13 | dataset approver | pending | — | BLOCKED_EXTERNAL_DEPENDENCY |
| 14 | model and dataset approvals | pending | — | PENDING_OWNER_ACTION |
| 15a | resource limits mandatory | **approved** (no values chosen) | P05b | applied; **values pending** |
| 15b | backup policy (RPO / RTO / retention) | pending | — | PENDING_OWNER_ACTION (procedure tested on synthetic data) |
| 16 | match report hitter split | **approved** | P06 | applied |
| 17 | research apps in shared deployments | pending | — | PENDING_OWNER_ACTION |
| 18 | rename lock in `player_display_service.py` | **approved** | P07 | applied |
| 19 | container data volume | **approved** | P08 | applied (runtime proof PENDING_DOCKER) |
| 20 | ADMIN permissions | **approved: ADMIN without manage_users** | P11 | applied |
| 21 | dependency security upgrades | **approved as P10b** after P10 failed compatibility | P10b | applied (43 pillow advisories remain) |
| 22 | developer toggle for every role | pending | — | PENDING_OWNER_ACTION |
| 23 | per-tenant upload storage | pending | — | PENDING_OWNER_ACTION |
| 24 | **new**: unowned records visible to OWNER/ADMIN of every tenant (R24) | pending | proposal C2-2 | PENDING_OWNER_ACTION |
| 25 | **new**: per-tenant storage quota (R25) | pending | proposal | PENDING_OWNER_ACTION |
| 26 | **new**: `use_ai_coach` unchecked, `delete_own_upload` without an action | pending | C2-4, C2-5 | PENDING_OWNER_ACTION |
| 27 | **new**: Streamlit 1.67 + pillow 13 upgrade (removes 43 advisories) | pending | — | PENDING_OWNER_ACTION |
| 28 | **new**: move the development and inference locks to the shipped versions | pending | — | PENDING_OWNER_ACTION |
| 29 | **new**: a PLAYER role | pending | C2-3 | PENDING_OWNER_ACTION |

## 3. Consequences of what was decided

| Decision | Visible consequence |
| --- | --- |
| P09 (1a, 1b, 1c, 1f rejected) | The PDF/Markdown event report no longer has the "Hitter attribution" section. Players and Overview no longer show suspected-swap warnings; Rallies and Identity diagnostics still do. A refused rename again says "could not be written to disk" (R4 reopened) |
| P03 (2) | Older surfaces (event report, match report, CSV) count uncertain and unknown hitters as "Unattributed". The decoder's guess is kept in `decoder_player_id` and in the canonical record's `legacy_player_id` |
| P01 (1d) | Every distance and speed tile carries "Experimental estimate" |
| P02 (1e) | A non-video renamed `.mp4` is refused before it is stored, locally too |
| P06 (16) | The match report JSON has the hitter split. The event report does not (1a rejected), so **the two reports differ** on purpose |
| P11 (20) | Only OWNER can assign an owner to an unowned record |
| P05b, P08 (15a, 19) | Compose refuses to start until `APP_CPU_LIMIT` and `APP_MEMORY_LIMIT` are set; the app's data persist on the `appdata` volume |
| P10b (21) | The image installs certifi 2026.10.18, urllib3 2.8.0, pillow 12.3.0 |
| P04 withdrawn (5) | Nothing changes. Benchmarks keep correcting the timing with per-run deltas |
