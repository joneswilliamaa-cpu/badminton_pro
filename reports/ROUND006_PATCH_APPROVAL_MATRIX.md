# Round 006: patch approval matrix

For the project owner. Date: 2026-11-20. Task BADMINTON-PRODUCTION-READINESS-006, §4.

Approvals were given by the owner in this session, in answer to explicit questions; the verbatim
answers are in `outputs/stroke_classification/rollback/production_readiness_006_20261119/OWNER_APPROVALS.json`. Before each application the target hashes were
verified (`owner_patch.py check`), every target was backed up byte-exact, and the patch was
applied by the hash-guarded tool with the decision recorded.

| Patch | Decision | Title | Files | Approval | State |
| --- | --- | --- | --- | --- | --- |
| P01 | 1d | N4: experimental label on every distance and speed metric tile | `streamlit_app/dashboard/components/metric_card.py` | approved 2026-11-20 | APPLIED |
| P02 | 1e | N5: enforce the video container signature on the single-user upload path | `streamlit_app/services/pipeline_service.py` | approved 2026-11-20 | APPLIED |
| P03 | 2 | Blank the legacy player_id for UNCERTAIN and HITTER_UNKNOWN contacts | `streamlit_app/services/hitter_evidence_service.py` | approved 2026-11-20 | APPLIED |
| P04 | 5 | Per-run stopwatch and failure counter in src/unified_pipeline.py (O7, O19) | `src/unified_pipeline.py` | approved, then withdrawn by the owner the same day | APPLIED THEN REVERTED (owner withdrew it after the fingerprint finding) |
| P05 | 15 | Resource limits for the app container as required, owner-set values | `deploy/secure/docker-compose.yml` | approved (applied as P05b) | NOT APPLIED: superseded by P05b (its hash guard refused it after P08, by design) |
| P05b | 15 | Resource limits for the app container as required, owner-set values | `deploy/secure/docker-compose.yml` | approved (as P05) | APPLIED |
| P06 | 16 | Match report: per-player counts by hitter state beside the decoder table | `streamlit_app/services/match_report_service.py` | approved 2026-11-20 | APPLIED |
| P07 | 18 | Serialise display-name writes inside player_display_service (root fix) | `streamlit_app/services/player_display_service.py` | approved 2026-11-20 | APPLIED |
| P08 | 19 | Give the production container a writable, persistent data volume | `deploy/secure/docker-compose.yml`, `Dockerfile` | approved 2026-11-20 | APPLIED |
| P09 | 1a/1b/1c | Reject the round-004 edits to your three files (restore their pre-round-004 bytes) | `streamlit_app/services/event_report_service.py`, `streamlit_app/dashboard/views/players.py`, `streamlit_app/dashboard/views/overview.py` | approved 2026-11-20 (clarified after a contradictory answer) | APPLIED |
| P10 | 21 | Upgrade three runtime pins with published security fixes (certifi, pillow, urllib3) | `requirements/runtime.lock.txt` | approved conditionally; condition failed | NOT APPLIED: failed its compatibility condition (streamlit 1.62.0 requires pillow<13) |
| P10b | 21 | Runtime security pins within Streamlit 1.62's constraints: certifi 2026.10.18, urllib3 2.8.0, pillow 12.3.0 | `requirements/runtime.lock.txt` | approved 2026-11-20 after the P10 finding | APPLIED |
| P11 | 20 | ADMIN without manage_users (least privilege) | `streamlit_app/security/policy.py` | approved 2026-11-20 (decision 20: ADMIN without user management) | APPLIED |

Diffs: `ROUND006_PATCH_DIFF_CATALOG.md`. Application log with before/after hashes: `ROUND006_PATCH_APPLICATION_LOG.json`.
