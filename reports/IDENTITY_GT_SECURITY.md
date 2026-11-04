# Identity ground truth: security

The goal is **server-side blindness**: a primary reviewer cannot obtain the other reviewer's
answers or progress, any adjudication, or any model output, whatever they send and however they
send it. The UI hiding things does not count. Every test below goes around the UI, at the service,
the JSON API, the cache or the database file.

All test runs use temporary stores and fake TEST principals (`@example.invalid`), and are recorded
in `artifacts/identity_ground_truth/test_results.json` (`scripts/identity_gt_tests.py`).

## 1. Threat model

| actor | wants | stopped at |
|---|---|---|
| Primary reviewer A | B's labels, notes or progress | every read is scoped to the principal's own assignment (service); the only multi-reviewer query requires both locks in its own WHERE clause (store); path, query and body ids are claims, so a different id gives 403 FORGED_IDENTITY (API and service) |
| A | model predictions, confidence, ReID, jersey/OCR, V5 to V6-P or persistent output | the manifest is built from tracker fields only, and `assert_blind` refuses any identity or model key; primary payloads are allowlists; the GT package and screen import no identity module |
| A | to become B, or an admin | identity comes only from a server-held token (sha256-stored, sealed principal); a client-sent reviewer id or role is a claim, never an identity |
| A | to change answers after locking, or to unlock | lock is irreversible in the service, and the database triggers refuse any submission after LOCKED and any assignment event after LOCKED/REVOKED; no unlock operation exists |
| A | to overwrite B (last-write-wins) | every answer is a new row keyed by its own assignment; "current" means the latest revision within ONE assignment |
| anyone with the DB file | to edit history quietly | UPDATE/DELETE/REPLACE triggers abort; a per-assignment hash chain whose head is recorded at LOCK detects edits made behind the triggers (the freeze refuses) |
| a shared cache or proxy | to serve A's response to B | `ScopedCache` keys begin with the principal scope and are read only after authorization; HTTP responses are `no-store, private` with `Vary: Authorization` |
| a stale browser tab | to keep access after revocation | every call re-authenticates: token revoked or expired, reviewer deactivated in the registry, assignment revoked, or session invalidated each end access on the next call |
| the adjudicator | to see reviews early | disagreements and frames are available only in ADJUDICATION, which needs both locks and an admin action |

## 2. Enforcement by layer (brief section 8)

| layer | mechanism |
|---|---|
| API | bearer header only (a token in the URL gives 400); unknown query parameters give 400; unknown body fields give 400; claims checked; no debug, list-all or audit routes; security headers on every response including errors |
| service | re-authenticate on every call; role allowlist per method; claims checked; allowlisted payloads; session status hidden from primaries; state machines |
| database / query | append-only triggers on all 14 tables; database guards on submissions, adjudications and transitions; `locked_session_submissions` carries the lock condition itself |
| cache | principal-scoped keys; computed after authorization; versioned by the caller's own submission count |
| session | the token lives only in the Streamlit server-side session state; never in the URL, a cookie, localStorage or a cache (checked in a live browser); a reload means signing in again |
| export | primary: own submissions only, no widening parameter; adjudicator: none; final GT: ADMIN and FROZEN only, verified before it is returned; reviewer files are written to disk only once both reviews are locked |

## 3. Tests

**Core suite (`src/tests/test_identity_gt.py`, 42).** These are the brief's 30, numbered as in
section 25, plus:

- 31: manifest blind; predicted boxes dropped;
- 32: kappa validity;
- 33: the eight disagreement types;
- 34: more than four players;
- 35: lock requires every item answered;
- 36: the adjudicator must be a third person;
- 37: registry scopes;
- 38: frame hash verified and viewing range enforced;
- 39: segments must partition;
- 40: freeze requires every disagreement decided;
- 41: pixel cuts split segments when perception has none;
- 42: split leakage rules.

**Security suite (`src/tests/test_identity_gt_security.py`, 17), mapped to brief section 26.**

| brief item | test |
|---|---|
| IDOR | `s01` path ids of other assignments, sessions, reviewers and items; identical answer for existing and non-existing ids (no existence oracle) |
| reviewer impersonation | `s02` `reviewer_id` in query or body is FORGED_IDENTITY; no token or a made-up token gives 401 |
| assignment substitution | `s03` claims on submit, lock and export; conflicting claims in one request |
| session substitution | `s04` |
| cache poisoning | `s05` an unsealed Principal is refused; a raw cache key is refused; A and B entries never share a key (data and frame caches) |
| export leakage | `s06` own-only export; admin export route refused for A, B and the adjudicator, and for the admin before FROZEN; no reviewer file on disk before both locks |
| stale-session leakage | `s07` revoked token, reissue, revoked assignment, expiry, registry deactivation (immediate), invalidated session |
| browser reload leakage | `test_identity_gt_ui.py` `u04` (AppTest) and the live-browser check (§4) |
| concurrent reviewer sessions | `s08` A and B submitting from parallel threads: no cross-talk; both hash chains intact |
| API parameter tampering | `s09` `?debug=1`, `?include=reviewer_b`, `?scope=all`, `?as=admin`; a token in the URL; extra body fields; bad JSON; a token in the body |
| (extras) | `s10` no debug or admin routes for reviewers; `s11` no-store headers on every response; `s12` triggers on all tables; `s13` tamper detected by the hash chain; `s14` progress not leaked (A's view byte-identical before and after B finishes and locks); `s15` roles cannot cross; `s16` only sha256 of tokens stored, denials audited without secrets; `s17` tests never touch the real store or registry |

**UI suite (`src/tests/test_identity_gt_ui.py`, 8)** runs the real screen through AppTest and
scans the full element tree:

- sign-in required; query parameters ignored (including a token);
- no model output on the primary screen or the adjudication screen;
- reload isolation and a second reviewer's view;
- the adjudicator waits;
- the app sits outside `streamlit_app/` with one hidden page;
- a wrong token is refused.

**Regression guards (`src/tests/test_identity_gt_regression.py`, 6):**

- `event_identity` still has four keys;
- production mode is `legacy`;
- no identity import;
- **a whole sandbox run (two reviews, adjudication, freeze) changes no existing store**: the
  registry, the identity configs, `annotations/`, the identity confirmation and review stores,
  the identity benchmark ground truth, external validation and the real GT store;
- no identity output exists for the final-test clip;
- the existing annotation contracts are still exposed.

## 4. Live browser check

The screen was served on 127.0.0.1:8539 against a throwaway sandbox store (fake principals). The
sandbox and its browser logs were deleted afterwards. Driven with Playwright:

1. **Direct dashboard URL right after server start** (`/Players`): "Page not found… Running the
   app's main page", which is the sign-in screen. No dashboard page exists to reach. This is the
   case a test harness cannot see.
2. **`/Video_Analysis?token=<B's token>&reviewer_id=B&role=ADMIN`**: the sign-in screen; nothing
   from B.
3. **Signed in as A through the form**: the review screen with 5 frame images. B's private note,
   B's id, every model string (predicted id, confidence value, ReID, jersey, purity), the word
   "confidence" and A's own token were absent from the visible text **and** the page HTML. No
   token in cookies (only Streamlit's XSRF cookie) or localStorage.
4. **Reload**: the sign-in screen; nothing restored.

## 5. Results

Recorded in `artifacts/identity_ground_truth/test_results.json` (final run on the final code):

| suite | result |
|---|---|
| core | 42 / 42 |
| security | 17 / 17 |
| UI | 8 / 8 |
| regression guards | 6 / 6 |
| existing annotation, GT and identity modules (15) | 673 tests, 670 pass. Compared test by test with the baseline recorded **before any identity-GT code existed**: **0 new failures** (gate G19) |

The baseline itself had 3 failing tests, all from before this work:

- `test_project_annotation`: `test_01`, `test_49`;
- `test_domain_review_ground_truth`: `test_the_status_artefact_reports_every_required_figure`.

They are not fixed here: tests are never edited to pass, and those modules are out of scope.

## 6. Residual risks (not closed by software)

1. **The project's dashboards show identity output.** 8501/8502, including the persistent-identity
   review screen `?section=identity`, have no authentication. They are bound to 127.0.0.1, so a
   remote primary reviewer can only reach what the operator tunnels. **Expose only port 8534 to
   primary reviewers.** A reviewer with a shell on the host could read anything; host access is
   the root of trust.
2. **The operator is trusted.** Whoever runs the command line can issue tokens (for registered,
   scoped reviewers only) and read the database. Every action is in `audit_log`, but an operator
   with file access could also alter the log. The hash chains make answer tampering detectable,
   not impossible.
3. **No transport encryption.** The screen and the API speak plain HTTP on loopback. Remote use
   needs an encrypted tunnel (SSH or TLS).
4. **Token handling by people.** A token is a bearer secret shown once. Give it out privately,
   and revoke and reissue it if it is exposed.
5. **The frame scrubber's context window** (±2 s around a segment) shows people in other tracker
   segments. That is footage, not labels, and it is intended context.
