# Round 006: role-permission matrix

For the project owner and whoever maintains the role file. Date: 2026-11-20. Task
BADMINTON-PRODUCTION-READINESS-006, C1 and C2.

**Status: PASS for the approved policy (decision 20); the role set and some permissions remain
owner proposals.**
- The matrix below is the code (`streamlit_app/security/policy.py`, after patch P11, approved by
  the owner on 2026-11-20).
- `tests/test_authorization_round006.py` 01 pins it, so a change is a deliberate policy change.

## 1. Roles that exist

OWNER, ADMIN, COACH, ANALYST, VIEWER.
- **PLAYER does not exist.** Adding it needs a definition of "a player's own data", meaning a
  link from a signed-in account to a player in an analysis, which the platform does not have.
  It is a proposal (§4), not implemented.
- Roles and tenants are assigned only in the role file (`BADMINTON_ACCESS_ROLES_FILE`). Nothing
  in a request, a header or a token claim can raise a role or change a tenant.

## 2. Permissions in the code (approved policy)

| Permission | OWNER | ADMIN | COACH | ANALYST | VIEWER | Enforced where |
| --- | --- | --- | --- | --- | --- | --- |
| upload_video | ✓ | ✓ | ✓ | ✓ | — | guard `store_upload*` |
| run_analysis | ✓ | ✓ | ✓ | ✓ | — | guard `start_analysis` |
| view_own_analyses | ✓ | ✓ | ✓ | ✓ | ✓ | `ownership.can_view` |
| view_tenant_analyses | ✓ | ✓ | ✓ | ✓ | ✓ | `ownership.can_view` |
| delete_own_upload | ✓ | ✓ | ✓ | ✓ | — | **not enforced: no delete action exists** |
| export_report | ✓ | ✓ | ✓ | ✓ | — | download gate (every `download_button`) |
| use_ai_coach | ✓ | ✓ | ✓ | ✓ | ✓ | **not checked: every role has it** |
| edit_match_metadata (player names, scoreboard) | ✓ | ✓ | ✓ | — | — | guard `_may_edit` (name store, scoreboard writes) |
| manage_users | ✓ | **— (P11)** | — | — | — | `ownership.assign` (assigning an owner to an unowned record) |
| view_administrative_records | ✓ | ✓ | — | — | — | guard (other users' runs, `cleanup_uploads`) |
| view_unassigned_records | ✓ | ✓ | — | — | — | `ownership.can_view` for records with no owner (finding R24) |
| analyse_server_side_path | ✓ | ✓ | — | — | — | guard `adopt_local_path` (import folder only in production) |

## 3. The brief's permission list against the application

| Brief permission | In the application |
| --- | --- |
| Manage users / invite users / remove users / change roles | **not in the app**: done by editing the role file outside it. `manage_users` covers only assigning owners to unowned records |
| Manage tenants | not in the app: tenants are named in the role file |
| Upload videos / start analyses / view analyses | as §2 |
| View reports / export data | viewing = the analysis view permissions; exporting = `export_report` |
| Manage player names / manage scoreboard | `edit_match_metadata` |
| Manage settings | not in the app (configuration files and environment) |
| Manage models / manage datasets | not in the app (registries in `config/`, owner and legal approvals) |
| Manage audit logs | not in the app; the log is append-only for the app, and ADMIN/OWNER cannot edit it through the app |

## 4. Proposals (not approved; for decision)

| # | Proposal | Why |
| --- | --- | --- |
| C2-1 | ADMIN: operational administration without owner powers | **approved and applied** (decision 20, P11) |
| C2-2 | Restrict `view_unassigned_records` to the OWNER of one designated operator tenant | today an unowned (legacy) record is visible to OWNER and ADMIN of **every** tenant (R24) |
| C2-3 | A PLAYER role that sees only the analyses and figures of the player linked to the account | needs an account-to-player link that does not exist |
| C2-4 | Check `use_ai_coach` in the Coach page, or remove the permission | it is granted to everyone and checked nowhere |
| C2-5 | Remove `delete_own_upload` until a delete action exists, or implement deletion with an ownership check (also needed for consent withdrawal) | a permission with no action is misleading |
