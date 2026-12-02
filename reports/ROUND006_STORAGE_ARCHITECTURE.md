# Round 006: storage architecture

For the project owner and whoever operates the deployment. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, A1 and A2.

**Status: PARTIAL.**
- **Fix applied:** patch P08 (owner decision 19, approved 2026-11-20).
- **Container proof missing:** the fix is validated statically and at the application level,
  but not in a running container (PENDING_DOCKER).

## 1. No database

The brief names MongoDB and GridFS. **This project uses neither.** No runtime code imports
`pymongo` or `gridfs`, and every record is a file. Persistence therefore means volumes.

## 2. Every write location of the runtime code

Inventory of the packaged import closure (`packaging/PACKAGING_MANIFEST.json`, 441 files).

| Category | Path in the container | Written by | Volume (after P08) |
| --- | --- | --- | --- |
| Temporary processing | `/tmp` | libraries, temporary files | `tmpfs` (memory, cleared on restart) |
| Upload staging (per upload, per user folder, random id) | `/app/outputs/uploads/staging/user_<opaque id>/upload_<random>/` (`BADMINTON_UPLOAD_STAGING_DIR`) | `upload_staging` | **appdata** |
| Uploaded source videos (content-addressed) | `/app/outputs/uploads/<sha256[:32]>.<ext>` | `pipeline_service` / `upload_staging.finalise` (atomic rename on the same volume) | **appdata** |
| Analysis outputs | `/app/outputs/analysis/<session>.json` and `.jsonl` | `scripts/analyse_video.py` | **appdata** |
| Annotated videos (optional) | `/app/outputs/annotated/` | `pipeline_service` | **appdata** |
| Player-name mappings | `/app/outputs/player_names.json` | `player_display_service` (atomic replace; serialised by the guard and by P07) | **appdata** |
| Scoreboard records | `/app/outputs/scoreboard/<analysis>/` | `src/scoreboard/store` | **appdata** |
| Identity, doubles-slot and review caches | `/app/outputs/{player_identity, doubles_slots, identity_review, hybrid_identity, ...}` | identity services | **appdata** |
| Reports and exports | not stored: generated on demand and downloaded | report services | — |
| Ownership registry | `/data/access/ownership.json` (`BADMINTON_OWNERSHIP_REGISTRY`) | `ownership` (file lock + atomic replace) | **access** |
| Access audit log | `/data/access/audit.jsonl` (`BADMINTON_ACCESS_AUDIT_LOG`) | `guard.audit` (append) | **access** |
| Application configuration | `/app/config`, `/app/.streamlit` | — (read-only) | image |
| Secrets | `/run/secrets/*` | Docker secrets | read-only |
| Model cache | none: no model is packaged; the runtime model guard refuses inference | — | — |

`/data/uploads` (the old staging volume) is no longer used by the app after P08. It is kept so
that removing it is a separate, reviewable change.

## 3. What P08 changed

| File | Change |
| --- | --- |
| `deploy/secure/docker-compose.yml` | adds the `appdata` named volume at `/app/outputs`; moves `BADMINTON_UPLOAD_STAGING_DIR` to `/app/outputs/uploads/staging`, the same filesystem as the stored uploads, so the final rename is atomic |
| `Dockerfile` | creates `/app/outputs`, owned by the runtime user `coach` (uid 10001); declares it a `VOLUME` |

**Unchanged:**
- `read_only: true` (the application code and system directories stay read-only);
- `cap_drop: [ALL]`;
- `no-new-privileges`;
- non-root user;
- `/tmp` as tmpfs.

## 4. Security properties (A2) and where each comes from

| Requirement | State | Evidence |
| --- | --- | --- |
| Non-root | `USER coach` | `test_storage_round006` 02 |
| Least-privilege filesystem | only `/app/outputs`, `/data/*` and `/tmp` writable | `test_storage_round006` 01 |
| Per-tenant data isolation | enforced on read and write by ownership checks. Storage itself is shared and content-addressed (R11, decision 23) | `test_storage_round006` 04, `test_service_boundary` |
| Per-upload temporary directories; no shared staging files | random upload id per upload, per-user folder | `test_upload_round004`, `test_upload_single_user` |
| Atomic writes | uploads by rename on one volume (P08); names, ownership and scoreboard results by replace | P08; stores |
| Safe interrupted upload / cleanup | partial files never become stored files; stale staging swept | `test_upload_round004` 07, `test_storage_round006` 06 |
| Safe restart | records persist across a process restart, per tenant | `test_storage_round006` 04 (application level); in a container: PENDING_DOCKER |
| Storage-exhaustion handling | `UPLOAD_NO_SPACE` before and after receiving; write failure gives `UPLOAD_INTERRUPTED`, cleaned up | `test_storage_round006` 05, 06 |
| Storage quota | **no per-tenant quota exists** (R25) | proposal: a quota check before `store_upload` |
| Upload-size validation | 2 GB at nginx, Streamlit and staging | config + tests |
| Path traversal; no user-controlled absolute paths; nothing outside the root | `safe_filename`, staging root checks, opaque owner ids; server paths only from the import folder in production | `test_storage_round006` 07, `test_service_boundary` 07 |
| No restricted data through volumes | the image ships no `outputs/` content; volumes start empty; nothing under `dataset/`, `runs/` or model folders is mounted | `ROUND006_CONTAINER_SECURITY_AUDIT.md` |

## 5. Remaining gaps

- **R21:** an interrupted analysis leaves an orphan `.jsonl`.
- **R23:** analyses in progress are lost on restart; there is no queue.
- **R25:** no per-tenant quota.
- **Container proof:** a real restart test needs Docker.
