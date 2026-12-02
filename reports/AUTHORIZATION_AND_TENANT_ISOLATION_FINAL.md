# Authorization and tenant isolation

For engineers and the project owner. Date: 2026-11-15. Task BADMINTON-PRODUCTION-READINESS-003,
phase A4. Follows `TENANT_ISOLATION_REPORT.md` and the gaps in
`AUTHENTICATION_AND_AUTHORIZATION_AUDIT.md` section 6.

## 1. Outcome

| Status | Value | Why |
| --- | --- | --- |
| AUTHORIZATION_VERIFIED | **PARTIAL** | every listed operation is now checked on the server and tested, **when the app is started through `secure_app.py`**. Two things keep it from YES: enforcement still depends on that entry point, and no test used a real signed-in browser |
| TENANT_ISOLATION_VERIFIED | **PARTIAL** | verified for analyses, videos, runs, player names, scoreboard records and downloads through the functions the pages call. Not verified: the paths in section 5 |

Three gaps from the previous round are closed: renaming players, scoreboard records, and
report downloads were covered only indirectly. They are now checked directly.

## 2. Operations

| Operation | Enforced by | Rule | Test (`test_authorization_final` unless noted) |
| --- | --- | --- | --- |
| Video upload | guard on `store_upload_stream`, `store_upload` | `upload_video` permission | 10; `test_access_control` 15, 16 |
| Video retrieval, running and stopping an analysis | guard on `start_analysis`, `running_for`, `stop_analysis` | owner or same tenant | 10; `test_access_control` 16 |
| Analysis retrieval (list, load, frames) | guard on `stored_analyses`, `list_analyses`, `load_analysis`, `frame_records` | owner or same tenant; a foreign id returns what a missing id returns | 10; `test_access_control` 11, 12 |
| Player name changes | **new:** guard on `player_display_service.assign_name` (and so `clear_name`) | `edit_match_metadata` **and** the analysis is visible to the caller | 01, 02, 03, 04 |
| Reading stored names | **new:** guard on `assigned_names` | the analysis is visible | 02, 04 |
| Scoreboard records, read | **new:** guard on `load`, `load_calibration`, `labelled_frames`, `templates_for` | the analysis is visible | 05 |
| Scoreboard records, write | **new:** guard on `save_calibration`, `add_labelled_frame`, `run`, `build_templates` | `edit_match_metadata` and visible | 06 |
| Match metadata | the two rows above are the only stored match metadata | | |
| Report downloads and every other export | **new:** Streamlit's `download_button` is replaced while the guard is installed | `export_report` permission. Without it the data is never handed to Streamlit's media store | 07, 08, 09 |
| AI Coach history | not stored: it lives in the browser session and is cleared when the user changes or the session expires | | 11, 12 |
| Using a file path on the server | guard on `adopt_local_path` | OWNER and ADMIN | 10; `test_access_control` 15 |
| Removing uploads | guard on `cleanup_uploads` | administrative permission | 10 |
| User administration | **NOT_APPLICABLE:** the app has no function that adds a user or changes a role. Accounts live in a file the deployment mounts read-only | 14 |

Roles are unchanged: OWNER, ADMIN, COACH, ANALYST, VIEWER
(`streamlit_app/security/policy.py`). The existing model was sufficient.

### Why downloads are gated at `download_button`

Streamlit registers a download's bytes with the server when the button is drawn. Hiding the
button in the browser would not be a check. Downloads are built in five pages, two of them
yours. Replacing the method covers all of them, including pages added later, without editing
any page. A role without the permission sees "Your role cannot download exports." and the
bytes never leave the function.

Checked on the real dashboard (test 09): on the Reports, Contact & Stroke and Shots pages a
VIEWER is offered 0 downloads; a COACH is offered all of them.

### A refused rename

The name store returns `saved: False`, which your Players page already shows as "The name
could not be written to disk, so it was not saved." The wording is slightly wrong for a
permission refusal; changing it needs an edit to `views/players.py`.

## 3. Required tests

| Requirement | Result | Test |
| --- | --- | --- |
| User A cannot retrieve User B's video | pass | 10; `test_access_control` 16 |
| User A cannot retrieve User B's analysis | pass | 10; `test_access_control` 11, 12 |
| User A cannot modify User B's analysis | pass | 02 (names), 06 (scoreboard) |
| User A cannot download User B's report | pass, by construction and by gate: a foreign analysis cannot be loaded, so its report cannot be built; and exports need the permission | 07, 09, 10 |
| User A cannot read User B's Coach conversation | pass: conversations are per browser session, never written to disk, and cleared on a change of user | 12 |
| Viewer cannot perform admin operations | pass | 10; `test_access_control` 15 |
| Expired sessions cannot retrieve protected resources | pass | 11; `test_auth_provider` 04 |
| Unauthenticated requests are rejected | pass | 04, 05, 06, 07, 10; `test_access_control` 14, 23 |

`tests/test_authorization_final.py`, 14 tests, passing, on the **real** name store, the real
scoreboard store, the real `pipeline_service` and Streamlit's real `download_button`, with
storage redirected to temporary folders. Principals are test fixtures.

**"Direct API and URL access":** this application has no HTTP API and no per-analysis URL. The
loaded analysis lives in the server-side session. "Direct access" therefore means calling the
service function with another tenant's id, which is what the tests do.

Every refusal is written to the audit log with an opaque user id and no name, address, tenant
name or secret (test 13). Tests write to a temporary log; `outputs/access/audit.jsonl` still
has the 62 lines it had before this round.

## 4. Historical records

Unchanged from the previous round: an analysis with no ownership record is visible to OWNER
and ADMIN only. Ownership was not guessed. The same now applies to its names and scoreboard
records.

## 5. Not verified

| Path | Why | Risk |
| --- | --- | --- |
| A process not started through `secure_app.py` | the checks are installed by that entry. `run_coach_dashboard.py`, `run_dashboard.py` and scripts have none, by design for one local operator | **the main gap.** Closing it means calling the guard inside `pipeline_service.py`, the name store and the scoreboard store themselves (`OWNER_PATCH_REQUIRED.md` 2.1) |
| Two real accounts in two real browsers | no identity provider | must be done before go-live |
| Slot documents and other derived caches under `outputs/` | read by services that hold your changes, keyed by session id, reached only after the analysis loads through the guard | medium: indirect only |
| Streamlit's media endpoint | serves registered files under random ids; obscurity, not authorization | acceptable behind the proxy only |
| The older dashboard (8501) and the annotation apps (8530 to 8538) | no gate | keep them local-only; they are not in the container |
| Module-level caches | keyed by session id, reached after the guarded load | re-check if a cache is ever keyed by user input |

## 6. Files

| File | Change |
| --- | --- |
| `streamlit_app/security/guard.py` | `_install_stores`, `_install_download_gate` and their removal on `uninstall` |
| `tests/test_authorization_final.py` | new |

No service file of yours was edited for this phase: the name store, the report services and
the pages are wrapped from the guard.
