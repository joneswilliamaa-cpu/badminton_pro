# Round 004: security audit

For the project owner and the engineers who review security. Date: 2026-11-18.
Task BADMINTON-PRODUCTION-READINESS-004, workstream A. Machine-readable results:
`ROUND004_SECURITY_TEST_RESULTS.json`. Findings and their state: `ROUND004_REMEDIATION_REGISTER.md`.

**Passing these tests does not make the system secure.** They show that the specific attacks
below fail against the code as it stands, on this machine, without a real identity provider or
a built container.

## 1. Scope

- All 25 pages of the coach dashboard, rendered through the real entry script.
- Every backend function that lists, loads, stores, starts, stops, renames, scores or exports.
- Both upload paths: single-user (`pipeline_service`) and multi-user (the guard).
- The deployment files (`Dockerfile`, `deploy/secure/`); a static review only.

## 2. Stored and reflected HTML injection (A1, A2)

| Check | Result |
| --- | --- |
| Hostile stored values, 7 payload classes as player display names, on all 25 pages (182 renders): script tag, double-quote and single-quote attribute breaks, `javascript:` URL, anchor with a `javascript:` href, Unicode controls (right-to-left override, zero-width, emoji), a 900-character string; plus an empty name | **0** payloads reached an executable HTML context; 0 page exceptions (`evaluation/results/hostile_value_probe.json`) |
| How "executable" is judged | a payload carrying `<` counts anywhere raw in an HTML sink; a quote-only payload counts only inside an open attribute; a `javascript:` payload counts only in `href` / `src` / `action`. Raw payloads in plain Markdown, captions and info boxes are shown as text (recorded separately) |
| Static sink audit (every `unsafe_allow_html` sink; a new unencoded sink fails the test) | pass (`tests/test_output_safety.py`, `tests/test_final_xss.py`: 29 tests) |
| Round 003's fixes (players title and descriptor, sidebar file name, compact player card, stat row) | still encoded; covered by the same tests and the probe |
| New rendering paths this round (identity warnings, hitter tables, rally lines) | plain text elements only; no new HTML sink |

A first probe run used a cruder rule (any raw occurrence in an HTML element) and flagged the
single-quote payload on 8 pages. Every occurrence was inspected: all were in element text, where a
quote cannot open anything. The rule was corrected and the probe rerun. The flagged pages were not
changed to make the result pass.

## 3. Upload isolation (A3)

| Requirement | Evidence |
| --- | --- |
| Unique upload ids, per-request folders, per-user folders | `test_upload_single_user` 05; `test_upload_round004` 02, 03, 08 |
| Atomic placement, identical content races | `Upload._place` (round 003); 16 identical uploads: 0 failures (`test_upload_round004` 03) |
| 1, 2, 4, 8, 16 simultaneous uploads | 1 and 16: `test_upload_round004` 01 to 04; 2, 4, 8: `test_upload_single_user` 02, 03; `test_upload_isolation` |
| Identical names / identical contents / different contents | `test_upload_round004` 02, 03, 04 |
| Duplicate requests | `test_upload_round004` 05 |
| Interrupted, cancelled, failed | `test_upload_single_user` 06, 11; 16-way with failures: `test_upload_round004` 06 |
| Process killed mid-upload | `test_upload_round004` 07: no partial file ever becomes a stored file; another user's upload unaffected; the dead upload is kept while its heartbeat is recent and swept when stale |
| Size, extension, MIME / content | size and extension on both paths; the container-signature check is enforced on the guarded (production) path; on the single-user development path it is not (owner decision N5) |
| Cross-user access to temporary or completed uploads | temporary: separate per-user folders with random ids; completed: ownership-checked (`test_service_boundary` 06, 07) |

## 4. Authorization and tenant isolation (B)

See `ROUND004_TENANT_ISOLATION_AUDIT.md`. Enforcement no longer depends on the entry point.

Fixed this round:
- a cross-tenant IDOR through `adopt_local_path` (HIGH);
- invalid principals honoured by the checks (MEDIUM).

## 5. Session handling, debug exposure

| Check | Result |
| --- | --- |
| Session limits and user change | `check_session` clears state on user change; absolute and idle limits; expiry removes the principal (`test_service_boundary` 13) |
| Debug / development endpoints in production | no HTTP endpoints exist besides Streamlit's own and `/healthz` (nginx). The developer toggle in the shell is available to every role; it shows tracker ids for analyses the user may already see (LOW, registered) |
| Research apps | separate Streamlit apps; not in the production image's command (registered) |

## 6. Not covered

- **Real authentication:** PENDING_CONFIGURATION.
- **Container:** PENDING_DOCKER.
- **Dependency vulnerability scan:** PENDING_DOCKER. It has to run inside the built image.
- **Penetration test by an independent party:** none performed.
