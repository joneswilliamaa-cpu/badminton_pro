# Round 005: owner decision register

For the project owner. Date: 2026-11-18. Task BADMINTON-PRODUCTION-READINESS-005, A1 and A2.

**Status: no decision has been made by anyone this round.** Every row below is recorded as
`PENDING` with the evidence you need to decide. This register:
- does not choose any option;
- activates no prepared patch;
- creates no approval, consent, licence or clearance.

The source is `reports/ROUND004_OWNER_DECISION_REGISTER.md`. Its IDs (1a to 1e, 2 to 17) and
wording are kept. New rows:
- **1f**: the overview warning. Round 004 listed it only in its action list.
- **18 to 23**: found this round.

Prepared patches are in `reports/round005_owner_patches/`, listed in
`ROUND005_OWNER_PATCH_CATALOG.md` and validated in `ROUND005_OWNER_PATCH_VALIDATION.json`.

Status values used here:
- `PENDING`: no decision yet.
- `PENDING (applied at round 004's direction)`: the change is live, and keeping or rejecting it
  is your decision.
- `PENDING_CONFIGURATION`, `PENDING_DOCKER`, `BLOCKED_EXTERNAL_DEPENDENCY`: as in the brief.

## 1. Summary

| ID | Decision | Current behaviour | Options | Technical impact | Owner action | Patch | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1a | N1: hitter section in the PDF/Markdown event report | the section is in the report (round 004) | keep / reject | reject removes the section; tests pin it | review the section | reject: P09 | PENDING (applied at round 004's direction) |
| 1b | N2: suspected-swap warning on Players | shown (round 004) | keep / reject | reject removes it; `test_identity_warnings` 13 pins it | review | reject: P09 | PENDING (applied) |
| 1c | N3: refused rename says so | shown (round 004) | keep / reject | reject restores the misleading "could not be written to disk" | review | reject: P09 | PENDING (applied) |
| 1d | N4: experimental label on distance and speed | player cards labelled; **Overview metric tiles and Coach Movement/Speed cards are not** (measured this round) | label all tiles / leave as is | tile text changes; no test breaks | choose | P01 | PENDING |
| 1e | N5: video signature check on the single-user upload path | not enforced (production path enforces) | enforce / leave | 2 tests encode the current behaviour and need updating | choose | P02 | PENDING |
| 1f | Overview suspected-swap banner | shown (round 004) | keep / reject / reword | as 1b | review | reject: P09 | PENDING (applied) |
| 2 | Blank legacy `player_id` for UNCERTAIN / HITTER_UNKNOWN | the decoder's guess is kept; new figures ignore it | blank / keep | older surfaces move uncertain contacts to "Unattributed"; 4 tests assert the legacy value | choose | P03 | PENDING |
| 3 | Player label wording ("Player 1" vs `PLAYER_01`; D1 to D4) | D1 to D4 kept; `PLAYER_01` means a court half | keep / rename | renaming collides with the half naming used by the Coach resolver | choose wording | none (wording) | PENDING |
| 4 | Access checks inside `pipeline_service.py` | enforced at the service boundary (round 004), not in the file | boundary only / also in the file | in-file checks survive a refactor that bypasses the package; your file has uncommitted work | choose; commit your changes first | not prepared (§3.4) | PENDING |
| 5 | `src/unified_pipeline.py` per-run stopwatch and failure counter (O7, O19) | timing and failure counts accumulate on reused instances | fix and re-freeze / leave | the file's current bytes are recorded in 82 snapshot records (`outputs/contact_stroke/dashboard_wiring/protected_*.json`) and treated as hash-pinned | approve and re-freeze | P04 | PENDING |
| 6 | Coach O20 behaviour (coverage vs position breakdown) | PARTIAL sentence shown (round 004) | keep / reword | wording only | review | none | PENDING (applied) |
| 7 | Identity provider, route and role mapping | none configured | route A (proxy) or B (in-app OIDC); provider; role-file owner | blocks every multi-user use | choose and configure | none (configuration) | PENDING_CONFIGURATION |
| 8 | Docker build environment | no Docker on this machine | provide a build machine | blocks build, scan, container tests | provide | none | PENDING_DOCKER |
| 9 | Legal review | not done | engage counsel | blocks consent wording, retention, commercial use | engage | none | BLOCKED_EXTERNAL_DEPENDENCY |
| 10 | Rights reviewer | none exists | name one | blocks any footage clearance | name and grant | none | BLOCKED_EXTERNAL_DEPENDENCY |
| 11 | Participant consent | 0 declarations | collect via the protocol | blocks first-party footage | collect | none | BLOCKED_EXTERNAL_DEPENDENCY |
| 12 | Two independent annotators | none | name two | blocks labelled data | name and grant | none | BLOCKED_EXTERNAL_DEPENDENCY |
| 13 | Dataset approver | none | name one | blocks dataset approval | name | none | BLOCKED_EXTERNAL_DEPENDENCY |
| 14 | Model and dataset approvals | 0 of 15 models; no dataset approval record | approve per model / per dataset with evidence | release gate `models`, `datasets`, `runtime_packaging` | decide per item | none | PENDING |
| 15a | Production resource limits | none in compose | set values (measurements in `ROUND005_RESOURCE_LIMIT_PROPOSAL.md`) | compose refuses to start until set (with P05) | choose values | P05 | PENDING |
| 15b | Backup and recovery policy | none documented | RPO / RTO / retention options in `ROUND005_BACKUP_AND_RECOVERY_PLAN.md` | release gate `backup_recovery` | choose; run a restore test | none | PENDING |
| 16 | `match_report_service.py` per-player counts by hitter state | match report counts per decoder side | add the split / leave | report JSON gains two keys | choose | P06 | PENDING |
| 17 | Research apps in a multi-user deployment | not in the image's command | keep out / give them a tenant model | isolation of annotation data | choose | none | PENDING |
| 18 | Serialise name-store writes inside `player_display_service.py` (new) | serialised by the guard in enforced processes only (fixed this round); the single-user path still races | add the lock in the file / leave | none known | choose | P07 | PENDING |
| 19 | Writable data volume for the production container (new, HIGH) | compose `read_only: true` and no volume at `/app/outputs`: as configured, uploads and analyses cannot be stored | add the volume / redesign storage paths | needs a Docker build to confirm | choose | P08 | PENDING (PENDING_DOCKER to verify) |
| 20 | ADMIN permission set (new) | ADMIN = OWNER (the policy line removes `manage_users` and adds it back) | ADMIN without user management / keep equal | changes who may manage users | choose | none (policy) | PENDING |
| 21 | Runtime dependency security upgrades (new) | certifi 2026.7.22, pillow 12.2.0, urllib3 2.7.0: 60 distinct advisories with fixes | upgrade / accept risk | pillow 13 is a major version; needs install and full regression | choose | P10 | PENDING |
| 22 | Developer toggle available to every role (R10) | every role | gate by role / accept | minor UI change | choose | none | PENDING |
| 23 | Content-addressed uploads shared across tenants (R11) | identical bytes share one stored file | per-tenant storage / accept | storage layout change | choose | none | PENDING |

## 2. What each decision means

For each decision, the facts that bear on it:
- **current**: what the code does now;
- **change**: what accepting the change would do;
- **accept**: the impact of accepting;
- **reject/delay**: the risk of rejecting or delaying;
- **files**, **tests**, **reversible**, **re-freeze**.

### 1a / 1b / 1c / 1f: round 004's edits to your files

- **Current:** live in `event_report_service.py` (N1), `views/players.py` (N2, N3) and
  `views/overview.py` (warning).
- **Change if rejected:** P09 restores each file's exact pre-round-004 bytes.
- **Accept:** coach-facing reports and pages state hitter certainty and suspected swaps.
- **Reject/delay:** rejecting restores surfaces that present the decoder's guess as the hitter,
  and hides suspected swaps.
- **Files:** the three above.
- **Tests:** `test_identity_warnings` 13 fails if P09 is applied. The report test in
  `test_contact_attribution` could not be observed on the scratch copy (§3.9 of the catalog).
- **Reversible:** yes. **Re-freeze:** no.

### 1d: N4

- **Current, measured:**
  - Overview tiles show "Movement Distance 151.27 m", "Average Speed 1.65 m/s" and
    "Maximum Measured Speed 4.00 m/s" without the label.
  - The Performance page has no label at all.
  - The player cards are labelled.
- **Change:** P01 adds the label under every distance and speed tile.
- **Accept:** consistent labelling.
- **Reject/delay:** tiles keep reading as established physical measures.
- **Files:** `components/metric_card.py` (not your file).
- **Tests:** no failures.
- **Not covered by P01:** the Coach insight cards. Their text comes from pinned templates.
- **Reversible:** yes. **Re-freeze:** no.

### 1e: N5

- **Current:** the single-user upload stores a renamed non-video and refuses it only at decode
  time.
- **Change:** P02 refuses it before storing it.
- **Accept:** two tests must be updated, because they encode the current behaviour:
  - `test_upload_single_user` 12;
  - `test_streamlit_dashboard` 76, which streams non-video bytes.
- **Reject/delay:** a local-only gap (R7, LOW).
- **Files:** `pipeline_service.py` (yours).
- **Reversible:** yes. **Re-freeze:** no.

### 2: legacy `player_id`

- **Current:** `player_id` keeps the decoder's guess. Every new surface reads `hitter_player_id`.
- **Change:** P03 blanks `player_id` where the hitter is UNCERTAIN or HITTER_UNKNOWN. The guess
  remains in `decoder_player_id`.
- **Accept:** older surfaces (match report, CSV) count those contacts as "Unattributed".
- **Reject/delay:** older surfaces keep a guess that looks like attribution.
- **Files:** `hitter_evidence_service.py`.
- **Tests:** 4 tests assert the legacy value and need review:
  - `test_contact_attribution` 02 and 04;
  - `test_hitter_pipeline_integration` 02 and 10.
- **Reversible:** yes. **Re-freeze:** no. The pinned contact service is untouched.

### 3: label wording

- **Current:** "Player 1" and "Player 2" for singles display; D1 to D4 doubles slots;
  `PLAYER_01` and `PLAYER_02` are court halves (far and near).
- **Options:** keep as is, or adopt `PLAYER_01` to `_04` for doubles slots.
- **Impact:** renaming makes `PLAYER_01` ambiguous between a half and a person. The Coach
  resolver and the per-half presentation rely on the current meaning
  (`PLAYER_IDENTITY_NAMING.md`).
- **Patch:** none prepared; it depends on your wording.

### 4: in-file access checks in `pipeline_service.py`

- **Current:** every enforced process wraps the file's storage functions at import (round 004,
  `test_service_boundary`).
- **Change:** call the guard inside each function as well.
- **Why not prepared:**
  - The file holds your uncommitted work.
  - It defines `load_analysis` twice (O11).
  - In-file checks would duplicate the boundary's checks.

  The patch is best written against your committed version.
- **Reject/delay:** low while the boundary hook exists.

### 5: `unified_pipeline.py` timing

- **Current:** stage timing and failure counts accumulate across `run()` calls (O7, O19).
- **Change:** P04 resets both at the start of each run.
- **Accept:** correct telemetry. The pinned bytes change: the current bytes are recorded in 82
  snapshot records under `outputs/contact_stroke/dashboard_wiring/protected_*.json`, and no test
  found compares them, but earlier rounds treat the file as hash-pinned. A documented re-freeze
  decision is therefore required.
- **Tests:** `test_unified_pipeline` passes 13 of 13 with the patch.
- **Reversible:** yes. **Re-freeze:** yes.

### 6: O20

- **Current:** the Coach says the position breakdown is unavailable while coverage was measured
  (PARTIAL).
- **Decision:** wording only.

### 7: identity provider and role mapping

- See `ROUND005_IDENTITY_PROVIDER_COMPARISON.md` and `ROUND005_AUTH_CONFIGURATION_GUIDE.md`.
- Parts: (a) route; (b) provider; (c) who maintains the role file and assigns tenants.
- Tenants come only from the role file.

### 8: Docker

- Docker, WSL and Podman are absent on this machine.
- `ROUND005_DOCKER_BUILD_REPORT.md` gives the procedure for a machine that has Docker.

### 9 to 13: people

- Legal counsel, a rights reviewer, consent from participants, two annotators and a dataset
  approver.
- None can be created by engineering. Workflows are in the G-workstream reports.

### 14: approvals

- The model and dataset matrices list the evidence missing per item:
  - `ROUND005_MODEL_APPROVAL_MATRIX.csv`;
  - `ROUND005_DATASET_APPROVAL_MATRIX.csv`;
  - `ROUND005_LICENSING_EVIDENCE_GAPS.md`.

### 15a / 15b: limits and backups

- Measured inputs are in `ROUND005_PERFORMANCE_BASELINE.md`.
- Options are in `ROUND005_RESOURCE_LIMIT_PROPOSAL.md` and
  `ROUND005_BACKUP_AND_RECOVERY_PLAN.md`.
- P05 makes the limits required values without choosing them.

### 16: match report

- **Change:** P06 adds the same hitter block the event report has, and labels the decoder table.
- **Tests:** no failures on the copy.
- **Reversible:** yes.

### 17: research apps

- They are not in the image. Keep them out of any shared deployment unless they get a tenant
  model.

### 18: name-store root fix

- P07 adds a lock inside your `player_display_service.py`.
- The guard's lock already covers every enforced process.
- **Tests:** no failures.
- **Reversible:** yes.

### 19: container data volume (HIGH, static)

- **Current:**
  - The app writes to `/app/outputs`.
  - Compose makes `/app` read-only.
  - Only `/data/uploads` and `/data/access` are volumes.
  - Staging is on `/data/uploads`.
- **Change:** P08 mounts an `appdata` volume at `/app/outputs`, creates the directory for the
  runtime user, and keeps staging on the same volume so the final rename is atomic.
- **Verification:** needs Docker.
- **Backups:** must include the new volume.

### 20: ADMIN

- **Current:** `policy.GRANTS[ADMIN]` evaluates to every permission, including `manage_users`.
- **Decision:** whether ADMIN should manage users. No change was made.

### 21: dependency upgrades

- **Change:** P10 raises three pins in `requirements/runtime.lock.txt`.
- **Validation:** not validated beyond packaging tests. Pillow 13 needs an install and a full
  regression.
- **Other locks:** `development.lock.txt` and `inference.lock.txt` pin the same versions and
  should move together.

### 22 / 23

- Remediation register items R10 and R11, kept for completeness.

## 3. Decisions recorded this round

| ID | Recorded decision | By | Date | Evidence |
| --- | --- | --- | --- | --- |
| — | none | — | — | — |

Record each decision here, or in a dated note referenced with `--decision-ref`, when you make
it. Use approved, rejected or deferred.
