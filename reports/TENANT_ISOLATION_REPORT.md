# Tenant isolation and stored-data ownership

For the project owner and engineers. Date: 2026-11-13. Phases A5 and A6.

## 1. Outcome

| Question | Answer |
| --- | --- |
| Can one user access another user's data? | Through the functions the pages use, started through `secure_app.py`: **no**, tested. Through the paths listed in section 5: not verified |
| Are database and download permissions enforced? | There is no database. Analyses are files. Listing, loading and frame reads are enforced. Report downloads and the name and scoreboard stores are covered only indirectly |
| Status: TENANT_ISOLATION_VERIFIED | **PARTIAL** |

## 2. What storage actually is

No MongoDB, GridFS or SQL database is used; `pymongo` is not installed.

| Data | Where | Identifier |
| --- | --- | --- |
| Uploaded videos | `outputs/uploads/<digest><ext>` | first 32 hex of the content SHA-256 |
| Analyses | `outputs/analysis/<session>.json` and `.jsonl` | session id |
| Annotated videos | `outputs/annotated/` | video id and analysis id |
| Display names, slot documents, scoreboard readings | per-service JSON files keyed by session or video id | |

None of these files has an owner field, and this round did not add one or rewrite any of them.

## 3. The ownership registry

`streamlit_app/security/ownership.py`: one file (`outputs/access/ownership.json`) beside the
data, mapping `analysis:<id>`, `upload:<id>` and `video:<id>` to a list of grants
`{tenant, owner, how, when}`.

| Property | How |
| --- | --- |
| Atomic updates | written to a temporary file, flushed, then renamed |
| Concurrent updates | a lock file taken with an exclusive create, which holds across processes; standard library only. Eight threads making 80 claims lose none (test 22) |
| An id is not a credential | knowing a session id grants nothing; every read checks the registry |
| Same content, two tenants | each gets a grant on the video; neither sees the other's analyses (test 18) |
| Connection and credential handling | not applicable: no database, no credentials |

**Rules.** A resource is visible to its owner, and to others in the same tenant who hold the
tenant-view permission. An OWNER of one tenant is not an owner of another (test 13).

## 4. Historical records

Every analysis stored before this registry existed has no owner. **Ownership was not
guessed.**

- An unowned record is invisible to everyone except roles holding "view records that have no
  owner" (OWNER, ADMIN).
- An authorised person assigns it: `ownership.assign(actor, kind, id, tenant, owner)`, which
  requires the "manage users" permission and records who assigned it (test 20).
- `ownership.unassigned(kind, ids)` lists what is still unowned, for a migration report.

**Migration report.** No migration was run. Before a shared deployment, the owner must supply
a mapping from each stored session id to a tenant and owner, or accept that existing analyses
stay visible only to OWNER and ADMIN. The stored analyses themselves need no change, so there
is nothing to back up or roll back beyond the registry file.

## 5. What was tested, and what was not

Tested (`tests/test_access_control.py`, 25 tests, passing):

| Required property | Test |
| --- | --- |
| User A cannot access User B's video (cannot analyse it, see or stop its run) | 16 |
| User A cannot access User B's analysis (list, load, frame records) | 11, 12 |
| User A cannot access administrative functions | 15 |
| An expired session cannot continue (its state is cleared and it is denied) | 08 |
| A session that changes user keeps nothing of the previous user | 09 |
| No principal, no access | 14 |
| Direct retrieval by id | 11, 12: `load_analysis("<other tenant's id>")` returns exactly what a missing id returns |

Not verified:

| Path | Why | Risk |
| --- | --- | --- |
| "User A cannot download User B's exports" | exports are generated in the page from an analysis already loaded through the guard, so a foreign analysis never reaches the export code. There is no separate export endpoint to attack, and no test drives a download | low, indirect |
| "User A cannot modify User B's match" | the display-name store is written by a service that holds owner changes; it is reached only after the analysis loads. No direct check | medium: add a check in the store |
| Direct URL access | Streamlit has no per-analysis URLs; the loaded analysis lives in the session. Its media endpoint serves registered files under random ids | low behind the proxy |
| API access | there is no API | not applicable |
| The scoreboard store, slot documents and other per-session caches | read directly by services, keyed by session id | medium: indirect only |
| Processes not started through `secure_app.py` | no checks | by design for local use; see `AUTHENTICATION_AND_AUTHORIZATION_AUDIT.md` section 6 |
| Two real browsers, two real accounts | no identity provider was configured | must be done before go-live |

The tests use a stand-in for `pipeline_service` over temporary folders, plus one test against
the real module (24) and one that renders the real dashboard through the gate (25). They show
the wrappers enforce ownership. They do not show that every code path in the product goes
through the wrappers; section 5's "not verified" rows are the known ones that do not.

## 6. Session isolation

Streamlit keeps `st.session_state` per browser session, and the principal is stored there, so
one session cannot read another's principal or loaded analysis. That is necessary and not
sufficient: isolation comes from the ownership check on every read, not from separate
sessions.
