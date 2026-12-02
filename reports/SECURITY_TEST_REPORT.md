# Security test report

For engineers and the project owner. Date: 2026-11-13. Phases A8, E1 and E2.

**Passing tests are not a security audit.** These tests show that specific controls behave as
designed in the configurations tested. Section 4 lists what was not tested, and it is long.

## 1. Result

| Suite | Tests | Result |
| --- | --- | --- |
| `tests/test_output_safety.py` | 16 | pass |
| `tests/test_chat_html_escaping.py` (last round) | 2 | pass |
| `tests/test_upload_isolation.py` | 17 | pass |
| `tests/test_access_control.py` | 25 | pass |
| `tests/test_secure_deployment.py` | 14 | pass |
| `tests/test_data_readiness.py` (consent and withdrawal gates) | 20 | pass |
| Related existing suites run with them: release readiness, asset governance, licensing, evaluation framework, video eligibility routes, Streamlit entry | 96 | pass |

All of these are also in the full regression (`FULL_REGRESSION_REPORT.md`).

## 2. Coverage against the brief's list

| Required test | Covered by | Note |
| --- | --- | --- |
| Stored XSS | `test_output_safety` 08, 09, 12 | a hostile stored display name through every shared component |
| Reflected XSS | `test_output_safety` 13; `test_chat_html_escaping` | the coach question |
| HTML attribute injection | `test_output_safety` 02, 07-11 | both quote styles; no event-handler attribute survives |
| URL scheme validation | `test_output_safety` 03 | `javascript:`, `data:`, `vbscript:`, `file:`, `//host`, with embedded whitespace |
| Authentication | `test_access_control` 01-07, 23, 25 | every fail-closed case; the allowed path |
| Session expiration | `test_access_control` 08, 09 | idle and absolute limits; state cleared |
| CSRF | `test_secure_deployment` 01, 11 | configuration only: XSRF forced on, `SameSite` cookie. **No CSRF attack was attempted** |
| Authorisation | `test_access_control` 10, 14, 15 | unknown role, no principal, vertical escalation |
| Tenant isolation | `test_access_control` 11-13, 16-18 | list, load, frames, uploads, runs |
| Upload isolation | `test_upload_isolation` 09-16 | 2, 4 and 8 simultaneous users |
| Path traversal | `test_upload_isolation` 02; `test_access_control` 19 | file names and owner ids |
| File type validation | `test_upload_isolation` 03; `test_access_control` 19 | by extension and by content signature |
| Download authorisation | indirect | exports are built from an analysis loaded through the guard; no download was driven by a test |
| API rate limiting | `test_secure_deployment` 10 | configuration only: the proxy's limits exist. There is no application API. **Not load-tested** |
| Database access control | `test_access_control` 20, 22 | the ownership registry; there is no database |
| Secret leakage | `test_access_control` 21; `test_secure_deployment` 06 | the audit log and the deployment files |
| Debug mode | `test_secure_deployment` 01 | development mode off, error details off |
| Network exposure configuration | `test_secure_deployment` 03, 04, 13 | static |

## 3. Adversarial cases (phase E2)

| Case | Result | Test |
| --- | --- | --- |
| Malicious display names | rendered as text | `test_output_safety` 08, 12; `test_player_naming` 07 |
| Malicious file names | reduced to a label; never part of a path | `test_upload_isolation` 02 |
| Malicious Markdown | link, image and tag characters escaped by `md` | `test_output_safety` 05 |
| HTML and SVG injection | neutralised | `test_output_safety` 01, 06; an SVG renamed `.mp4` is refused as content |
| Path traversal | refused | `test_upload_isolation` 02 |
| Oversized files | refused on the declared size and mid-stream | `test_upload_isolation` 04 |
| Invalid video files | refused by content signature | `test_upload_isolation` 03 |
| Concurrent uploads | intact | `test_upload_isolation` 09-11, 15 |
| Expired sessions | denied, state cleared | `test_access_control` 08 |
| Unauthorised analysis access | returns what a missing record returns | `test_access_control` 11, 12 |
| Cross-user downloads | indirect only | see section 2 |
| Duplicate requests | a second analysis of the same video is refused (existing behaviour); a repeated upload gives two upload records and one file | `test_upload_isolation` 12 |
| Interrupted processing | a failed upload leaves nothing; an unfinished analysis shows no rally count | `test_upload_isolation` 06; `test_canonical_rallies` 06 |
| Invalid database references | an unknown session id returns nothing | `test_access_control` 12 |
| Missing model files, hash mismatch | refused by the runtime model guard | existing `tests/test_release_readiness.py` |
| Missing consent | NOT_READY | `test_data_readiness` 02, 03 |
| Withdrawn consent | NOT_READY for every use | `test_data_readiness` 04 |

## 4. Not tested

| Area | Why | Consequence |
| --- | --- | --- |
| A real browser | no browser automation was run this round | the injection tests check the HTML string, not what a browser does with it |
| A real identity provider and proxy | none configured; Docker unavailable | sign-in, sign-out, cookies and header forwarding are untested end to end |
| A built container image | Docker unavailable | the deployment is checked statically only |
| CSRF attacks, session fixation, clickjacking | not attempted | rely on Streamlit's XSRF protection, the proxy cookie and `X-Frame-Options`, as configured |
| Denial of service, rate limits under load | not attempted | the proxy limits are starting values |
| Static analysis | `bandit` is not installed and was not installed for this round | not run |
| Dependency vulnerabilities | `pip-audit` and `safety` are not installed | **not run.** The runtime lock file was not scanned |
| The older dashboard (port 8501) and the annotation apps (8530-8538) | no gate exists | must stay local-only |
| Sinks in the two owner-held files | not edited | **2 exploitable injection points remain** until the owner applies the patches |
| Markdown without raw HTML, Plotly hover text, CSV exports | reviewed, not changed | residual, low |
| The model server (Ollama) and prompt injection through stored names | not assessed | the coach's validator limits what a model can add; a stored name reaching a prompt was not tested |
| Penetration testing by a third party | not done | recommended before any external exposure |

## 5. Vulnerabilities

| # | Vulnerability | Severity | State |
| --- | --- | --- | --- |
| 1 | HTML injection through shared dashboard components (stored display names, stored fields) | P1 in a multi-user deployment | **fixed** in every editable file |
| 2 | HTML injection: the coach's live question | P1 | **fixed** (found this round) |
| 3 | HTML injection: player page title (`players.py`) | P1 | **open**, patch ready |
| 4 | HTML injection: sidebar file name (`app.py`) | P1 | **open**, patch ready |
| 5 | Simultaneous uploads overwrite each other | P0 (data integrity) | **fixed** through the multi-user entry; single-user path open, patch ready |
| 6 | No authentication | P0 for any shared deployment | boundary built, fail-closed; **provider not configured** |
| 7 | No ownership on stored analyses | P0 for any shared deployment | registry and server-side checks built; **gaps listed** in `TENANT_ISOLATION_REPORT.md` |
| 8 | Any user could analyse any file path on the server | P1 | **fixed** through the guard: OWNER and ADMIN only |
| 9 | Container served the app with no gate | P0 | **fixed** in configuration; not built or run |
| 10 | CSV formula injection in exports | P3 | open |
| 11 | Remote image or link through a stored name in plain Markdown | P3 | open |

## 6. Before any shared or external deployment

1. Apply the two injection patches and the upload patch (`OWNER_PATCH_REQUIRED.md`).
2. Configure a real identity provider, build the image, and run the checklist in
   `SECURE_DEPLOYMENT_ARCHITECTURE.md` section 6.
3. Run a dependency vulnerability scan and a static analysis.
4. Test with two real accounts in two browsers.
5. Close the authorisation gaps in the name, scoreboard and report stores.
6. Get an independent security review.
