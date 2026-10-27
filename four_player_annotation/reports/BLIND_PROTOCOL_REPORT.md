# Blind two-pass annotation protocol (draft-only)

**Version:** 1 (2026-10-21). **Scope:** annotation consistency, preserved uncertainty and disagreement, and evidence for a future six-versus-seven decision.

- No taxonomy was approved, no footage cleared, nothing trained or loaded, no flag changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.
- **The real-data workflow has not been validated:** no real video is cleared, so everything was exercised on the synthetic demo only.

## 1. Can blind two-pass work be added without touching protected or authoritative records? Yes, with one stated limit.

| question | finding |
|---|---|
| can the permission system tell the two annotators apart? | **yes:** the ledger already has `STROKE_ANNOTATE_PASS_1` and `STROKE_ANNOTATE_PASS_2`, and the project's own gate requires distinct pass-1 and pass-2 annotators plus a separate adjudicator for every video [V, `data_readiness.validate_candidate`] |
| who coordinates? | the video's **assigned adjudicator**. The project's governance has no separate coordinator permission; adding one would change `src/stroke_temporal/governance.py` (a shared module), so the existing role is reused and a new permission is only **proposed** (§5) |
| can blind access be enforced? | **in the application's service layer, yes.** Every read and write goes through `blind.py`, which decides per call from the ledger-verified identity and the assignment. The UI has no hide/show switch: it can show only what the service returns |
| what it cannot do | **it is not authentication.** The app has no login, so a typed id is a claim (the existing trust model of the whole app). Someone who types another annotator's id, or opens the SQLite file, can read a pass. This is reported as a residual blocker, with a design that removes it (§5) |
| does it change any protected or authoritative record? | **no.** It writes only to the app's own store (a new `review_records` table) and its append-only, hash-chained audit table |
| does it need a migration? | **no.** No store exists on disk (real or practice) [V]. The new table is created with `CREATE … IF NOT EXISTS`, and schema v2 event records are unchanged |

## 2. What changed (all inside `four_player_annotation/`, plus two report updates)

| file | change |
|---|---|
| `blind.py` (new) | samples, passes, adjudications, evaluation exclusions, agreement summary, history redaction; every action re-checks the rights gate and the person |
| `store.py` | `review_records` table (kind, key, revision, record) with revision-checked insert / update and an audit entry per write |
| `annotation.py` | a sampled event's contact, hitter and stroke cannot be set or submitted in the single-pass workflow |
| `app.py` | the **Blind two-pass** tab (pass view, adjudicator view, agreement summary); the History tab redacts blind records and gains a whole-store view |
| `tests/test_four_player_annotation.py` | tests 27–32 |
| `tests/mutation_check.py` | 26 new mutants (105 in all); one existing mutant made specific, because its string now occurs twice |
| `README.md` | the protocol, roles, rules, the blindness limit, tests |
| `reports/FOUR_PLAYER_OWNER_DECISIONS.md` (v1.2) | "Review-phase recommendations — PROPOSED — NOT APPROVED" |
| `reports/FOUR_PLAYER_TAXONOMY_REVIEW_DRAFT.md` (v2) | observed / recommended / unresolved / approved; recommendations; two-pass policy and adjudication; agreement rows (NOT MEASURED); owner questions and approval steps |

**Unchanged:**
- `rights.py`, `demo.py`, `schema.py`, `export.py`, `guidance.py`, `summary.py`;
- the draft taxonomy;
- the production taxonomy;
- every rights, consent, permission and approval record.

## 3. Protocol properties and their evidence

| # | property | enforced by | test |
|---|---|---|---|
| 1 | an authorised coordinator fixes a permitted sample through the existing rights gate | `create_sample` (assigned adjudicator; gate PASS) | 27 |
| 2 | both passes label the same sample | items fixed at creation, frames only | 27 |
| 3 | pass B cannot see pass A's labels, uncertainty, notes or the review outcome before submitting (or after, in this app) | `my_pass` returns own records only; `compare` / `summary` are adjudicator-only; the History tab redacts | 28, 31 |
| 4 | each pass records annotator, event (item), guidance version, timestamps and its own history | pass record + audit entries per key | 28 |
| 5 | nobody silently modifies another's pass; a submitted pass is final | `save_pass` ownership + SUBMITTED checks; store revision check | 28, 32 |
| 6 | the adjudicator compares only after both passes are submitted | `compare`, `adjudicate` | 28, 29, 31, 32 |
| 7 | adjudication keeps both originals, the decision, the rationale and its history | adjudication record copies both passes; re-adjudication audited | 29 |
| 8 | no majority vote or automatic agreement approves anything or turns an uncertain label into ground truth | `CONFIRMED_AGREEMENT` needs an explicit adjudicator action with a rationale; evaluation exclusions; `resolved_automatically: 0` | 29, 30 |
| — | agreement kept apart from correctness; denominators; NOT MEASURED; practice scope | `blind_summary` | 30, 31 |

## 4. Tests and checks

| check | result |
|---|---|
| `python -X utf8 four_player_annotation/tests/test_four_player_annotation.py` | **32 passed, 0 failed, 0 skipped** (26 before; tests 27-32 added) |
| `python -X utf8 -m pytest -q -p no:cacheprovider four_player_annotation/tests/test_four_player_annotation.py` | **32 passed in 25.31 s** |
| `python -X utf8 four_player_annotation/tests/mutation_check.py` | **105 of 105 mutants detected** (26 new: pass view, content stripping, single-pass comparison, final passes, ownership, confirmation, submit rules, adjudicator independence, confirmed disagreement, rationale, both-passes rule, labelled-event entry, coordinator check, summary and comparison access, assignment, double permission, NOT MEASURED, definition-unclear exclusion, practice scope, history redaction in module and UI, single-pass lock on edit and submit, adjudicator view, store revision); the unmodified copy passed 32 of 32; nothing left behind |
| live launch, port 8535, redirected config and demo folder | health 200, bound to 127.0.0.1; no real store created; stopped, port freed |
| documentation checks (paths cited exist or are marked absent; required wording present) | owner decisions v1.2: "Review-phase recommendations - PROPOSED - NOT APPROVED" present, excluded label still UNRESOLVED, no approver created; taxonomy review v2: approved records "none", clear NOT MEASURED, serve alternatives open |
| record hashes (27: rights, consent, permission, approval logs, taxonomies, checkpoints, flag configs, owner documents) | **only `reports/FOUR_PLAYER_OWNER_DECISIONS.md` changed (intended)**; every rights, consent, permission and approval record unchanged |
| protected files (`compare blind_protocol_before blind_protocol_after`) | **59 compared, 0 changed**; live fingerprint identical; HEAD unchanged |
| baseline | 13 sections identical; `LEGACY_ALL_OFF`, 0 rollout flags on, stroke classification `enabled: false`; audit anchors OK, anchor folder absent |
| release / training | `INTEGRATED_DISABLED`; `TRAINING_BLOCKED`, `training_started: false` |
| rights gates | demo and real verdicts identical; demo world unchanged |
| git status (all files) | new: `four_player_annotation/blind.py` and this report; edited files were already untracked |
| full regression | **not run**: every change is inside `four_player_annotation/` or a Markdown report; no regression module imports the app (test 15); no shared module (`src/`, `scripts/`, `config/`) was changed |

## 5. Proposed design for authenticated blindness (not implemented; owner decision)

1. **Authentication.** Bind the session to a reviewer-registry identity through the operating system or a single sign-on, and remove the typed id.
2. **Separate storage per pass.** Keep each pass in its own store file, readable only by that annotator's operating-system account (or encrypted with a per-annotator key). Adjudication runs under the adjudicator's credentials and reads both files only after both submissions.
3. **A coordinator permission.** If the owner wants a coordinator who is not the adjudicator, add a permission such as `STROKE_REVIEW_COORDINATE` to the governance ledger. This changes `src/stroke_temporal/governance.py`, which needs owner approval and a regression run.
4. **External anchoring.** Anchor the blind store's audit chain outside the working copy, as the project already does for its governance logs (`audit_anchor.py`).

## 6. Rollback

Copy the eight byte-exact backups in `outputs/stroke_classification/rollback/blind_protocol_20261021/before/` over their files. Each sha256 is recorded in that folder's `SNAPSHOT.json`. Then delete `four_player_annotation/blind.py` and this report.

A store created after this change keeps an empty or used `review_records` table, which older code ignores.
