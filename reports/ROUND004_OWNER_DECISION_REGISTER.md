# Round 004: owner decision register

For the project owner. Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-004, workstream H.

Nothing in this register is an approval. A "provisional default" is what the code does today
because it is safe and reversible; it is not your decision. No signature, consent, approval,
licence or clearance was created.

| # | Decision | Required evidence | Impact | Status |
| --- | --- | --- | --- | --- |
| 1a | N1: hitter states in the PDF / Markdown report (`event_report_service.py`) | your review of the added section | the report no longer presents the decoder's per-side counts as hitters | **applied this round** at the brief's direction (C2); reversible from the backup. Your review pending |
| 1b | N2: suspected-swap warnings on the Players page (`views/players.py`) | your review | doubt is visible where players are named | **applied** at the brief's direction (D2); one call added |
| 1c | N3: a refused rename says so (`views/players.py`) | your review | a role without permission sees "Your role cannot rename players" instead of "could not be written to disk" | **applied** with N2 (same file, one branch) |
| 1d | N4: experimental label on distance and speed on Overview, Players and two reports | your review of the wording | removes unlabelled distance figures | **PENDING_OWNER_ACTION**: not applied (not directed by this brief) |
| 1e | N5: `content_check=True` on the single-user upload path | decide whether development uploads must carry a video signature | stricter local uploads; one existing test's payload would need a video header | **PENDING_OWNER_ACTION**. Provisional default: enforced in every production or multi-user process (the guard's path), not in local development |
| 2 | Blank legacy `player_id` for UNCERTAIN / HITTER_UNKNOWN contacts | your choice, and a list of consumers you still use | older surfaces would stop showing the decoder's guess | **PENDING_OWNER_ACTION**. Provisional default: unchanged; every record states its meaning and every new figure ignores it |
| 3 | Player label wording ("Player 1" vs `PLAYER_01`; D1 to D4 vs `PLAYER_01` to `_04`) | your choice | consistency of every page | **PENDING_OWNER_ACTION** (`PLAYER_IDENTITY_NAMING.md`) |
| 4 | Tenant enforcement inside `pipeline_service.py` (item 2.1) | your preference | met at the service boundary this round without editing your file; checks in the file itself would also survive a refactor that bypasses the package | **PARTIAL**: boundary enforcement in place; in-file checks remain your option |
| 5 | `src/unified_pipeline.py` stopwatch and failure counter (re-freeze) | a documented re-freeze of the pinned file | performance telemetry only | **PENDING_OWNER_ACTION**; the file was not edited |
| 6 | Coach O20 final behaviour | your review of the PARTIAL sentence | the Coach states coverage and position breakdown separately | **applied** (`ROUND004_O20_RESOLUTION.md`); wording open to you |
| 7 | Identity provider and role mapping | provider details, credentials (kept out of the repository), a role file | multi-user sign-in | **PENDING_CONFIGURATION** |
| 8 | Docker environment | a build machine with Docker | image build, scan, validation | **PENDING_DOCKER** |
| 9 | Legal review | a lawyer's review of `FIRST_PARTY_DATA_LEGAL_REVIEW_PACK.md` | consent wording, retention, minors, withdrawal | **PENDING_OWNER_ACTION** |
| 10 | Rights reviewer | a named person with the rights-review scope | any footage clearance | **PENDING_OWNER_ACTION** (none exists) |
| 11 | Participant consent | signed consent, recorded by the person who ran the session | first-party footage use | **PENDING_OWNER_ACTION** (0 declarations) |
| 12 | Two independent annotators | two named people | the two-annotator workflow can run | **PENDING_OWNER_ACTION** |
| 13 | Dataset approver | a named person | any dataset can be approved | **PENDING_OWNER_ACTION** |
| 14 | Model and dataset provenance approvals | owner + legal approval per model, bound to its checkpoint hash; per-dataset licence evidence | release gate `models` and `datasets` | **PENDING_OWNER_ACTION**: 0 of 15 models approved; datasets: 131,753 files need legal review, 14,663 research-only (plus restricted and unknown-provenance assets) |
| 15 | Resource limits and volume backups in the deployment | host size; backup target | stability and recovery | **PENDING_OWNER_ACTION** (`ROUND004_DEPLOYMENT_SECURITY_AUDIT.md`) |
| 16 | `match_report_service.py` per-player counts by hitter state | your review | the match report would match the event report | **PENDING_OWNER_ACTION** (your file; not directed) |
| 17 | Research apps in a multi-user deployment | keep them out, or give them a tenant model | isolation of annotation data | **PENDING_OWNER_ACTION**; provisional default: they are not in the image's command |
