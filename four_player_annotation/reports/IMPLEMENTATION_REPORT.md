# Four-player stroke annotation app: implementation report

**Report version:** 1 (2026-10-15). **Round label:** `round11`. **Location:** `four_player_annotation/`.

**Result.** A standalone annotation app was built and tested. It is ready for people to use **once the project's own records clear a video**. Today they clear none.

- **Every real video is refused for annotation.** The project's existing rights gate refuses them all: there is no rights decision, consent declaration, permission grant or approved annotation contract. The app reuses that gate unchanged and adds no way around it.
- **Every export is training-ineligible, and a training-ready export is refused.** No owner-approved doubles taxonomy and no approved doubles labelling policy exist.
- **No model was trained, loaded or run. No checkpoint was opened, no existing file was edited, and no flag was changed.** `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged (section 6).
- **Two incidents happened during testing, and both were remediated (section 8).** A test run wrote a synthetic world inside the repository. The first time, its synthetic governance logs were recorded in the user's real audit-anchor journal. The cause is fixed and guarded by tests.

## 1. What was inspected

The full Phase 0 audit is in `reports/PHASE0_AUDIT.md`. In summary:

- **Repository state:**
  - regression record `fourplayer9_RUN_20261013T065351` (`VALID_PASS`);
  - 59 protected files, unchanged since round 10;
  - all switches off.
- **The rights gate and people:**
  - `src/stroke_temporal/data_readiness.py`;
  - `rights_review.py`;
  - `governance.py`;
  - `annotation_contract.py`;
  - `audit_anchor.py`;
  - the reviewer registry and the permission ledger.
- **How candidates are built:** `scripts/stroke_data_readiness.py`.
- **Taxonomy:**
  - the doubles readiness check (`src/stroke_doubles/training_readiness.taxonomy_problems`);
  - the absent `config/doubles_stroke_taxonomy.json`;
  - the nine-class (singles) taxonomy and its unapproved contract.
- **Inputs:**
  - the 13 analyses in `outputs/analysis/` (`.json` summary + `.jsonl` per-frame records: players, pose, shuttle, camera shot, AI contact events);
  - the uploads folder;
  - the timebase module `src/contact_events/timebase.py`.
- **Traps that decided the design:**
  - Streamlit page inheritance under `streamlit_app/`;
  - the repository-wide rally-label scan;
  - the FFmpeg decode lock;
  - audit anchoring (found the hard way; section 8).

## 2. New files and their purpose

Everything is inside `four_player_annotation/`. **No existing file was edited.** Records created elsewhere are the usual before/after state captures, listed in section 6.

| file | purpose |
|---|---|
| `__init__.py` | version string `four_player_annotation_app/1` |
| `schema.py` | the event record `four_player_stroke_annotation/1`: vocabulary, stable ids, validation (no I/O) |
| `settings.py` | loads `config/app_config.json` (or `$FOUR_PLAYER_ANNOTATION_CONFIG`) |
| `taxonomy.py` | the draft taxonomy, or an owner-approved one that passes the project's own check |
| `rights.py` | the project's rights gate and permission checks, wrapped; fails closed |
| `video.py` | frame-exact decoding through the project's timebase; refuses unless the gate passed for these bytes |
| `ai_outputs.py` | reads AI outputs read-only; validates and never repairs; alignment and track-switch warnings |
| `overlays.py` | boxes, track ids, pose, shuttle, contact marker (drawn on a copy) |
| `store.py` | SQLite store; revision-checked writes; append-only, hash-chained audit table; real and synthetic never mixed |
| `annotation.py` | every action and its rules; re-checks the gate and the person on every write |
| `export.py` | JSONL + CSV + manifest, atomic, reproducible; per-record training eligibility |
| `demo.py` | the synthetic demo world (generated video, AI outputs, temporary governance world), outside the repository only |
| `app.py` | the Streamlit UI (one hidden navigation page; no inherited pages) |
| `config/app_config.json` | port, paths, cache size, duplicate tolerance |
| `config/taxonomy.draft.json` | the draft taxonomy, `DRAFT_NOT_APPROVED` |
| `data/.gitignore`, `exports/.gitignore` | keep footage-derived records out of git |
| `tests/__init__.py`, `tests/test_four_player_annotation.py` | 17 tests (19 after the readiness round) |
| `tests/mutation_check.py` | the mutation check: one safeguard removed per run, in a temporary copy (42 mutants in round 11, 48 after the readiness round) |
| `README.md` | usage, schemas, gates, limitations |
| `reports/PHASE0_AUDIT.md`, `reports/IMPLEMENTATION_REPORT.md` | the audit and this report |

## 3. Launch and test commands

From the repository root:

```powershell
.venv313\Scripts\streamlit.exe run four_player_annotation/app.py --server.port 8535
.venv313\Scripts\python.exe -X utf8 four_player_annotation/tests/test_four_player_annotation.py
```

## 4. Test results

| check | result |
|---|---|
| app tests (`tests/test_four_player_annotation.py`, script runner) | **17 passed, 0 failed, 0 skipped** |
| the same file under pytest | **17 passed in 12.45 s** |
| mutation check (`tests/mutation_check.py`): 42 safeguards, each removed in turn | **42 of 42 detected** by at least one failing test; the unmodified copy passed 17 of 17; nothing left behind in the repository or the anchor folder |
| live launch on port 8535 | health endpoint `200 ok`; page `200` (11,141 bytes); bound to 127.0.0.1 only; no real store created; server stopped and port freed |
| full project regression (`scripts/contact_stroke_tests.py run`) | **`VALID_PASS`**, run `annotation11_RUN_20261015T222720` (22:27 to 23:50, launched once, not interrupted): 66 of 66 modules, **3,060 passed, 4 failed (the 4 pre-existing), 0 new failures**; release gate `regression_tests` PASS |

**What the 17 tests cover:** the table in README section 6.

**Every test world is synthetic, generated in a temporary folder outside the repository:**

- a drawn video;
- AI outputs in the project's own format;
- a temporary governance world written through the project's own code.

The project's real records are read only, to show they refuse.

**The mutation check found four gaps on its first complete run.** Each was closed with a new test before the final run:

- a reviewer reviewing their own annotation after being reassigned as adjudicator;
- approving an event that was flagged rather than submitted;
- reopening an event rejected on review;
- the store accepting a stale revision.

**Two fixes were made to the app itself during testing:**

- The store now closes its database connection when it refuses to open, for example when a synthetic store is opened as real. Before, the file stayed locked.
- The demo builder now refuses any folder the project's audit anchoring considers inside the repository (section 8).

**Not run, and why:**

- **Annotation of real footage:** impossible today; every real video is refused by the rights gate. Only the refusal was tested, against the real records.
- **A manual browser walkthrough:** not done. The Streamlit test harness drove the UI (test 17) and the live server answered, but no person clicked through the page.
- **Any model, checkpoint or training test:** out of scope. The app contains no model code, and test 15 checks that none is imported.

## 5. Protected files and flags

| check | before (21:49) | after (23:51) |
|---|---|---|
| protected files (`dashboard_wiring_protection.py`) | 59 captured | **59 compared, 0 changed**; live pipeline fingerprint identical; manifests `OK`; HEAD `bb4363a` unchanged |
| rollout flags | all 7 `false`, `LEGACY_ALL_OFF` | identical |
| stroke classification | `enabled: false` | identical |
| release state | `INTEGRATED_DISABLED` | `INTEGRATED_DISABLED` |
| training readiness | `TRAINING_BLOCKED`, 0 of 8 gates | `TRAINING_BLOCKED`, 0 of 8 gates |
| contract, criteria, requirements, held-out freeze, governance | unapproved / blocked | identical |
| audit anchors | `OK` | `OK` (journal absent, as before; see section 8) |
| git status | 590 entries | the only new entry is `?? four_player_annotation/` |

Records:

- `outputs/contact_stroke/dashboard_wiring/protected_round11_{before,after}.json` and `protected_compare_round11_before_round11_after.json`;
- `outputs/stroke_classification/baselines/{before,after}_four_player_annotation_app_20261015.json`.

**This report records round 11 as built.** The follow-up readiness round found four further defects and fixed them inside the app; see `reports/ANNOTATION_READINESS_REPORT.md`.

## 6. Remaining rights and taxonomy blockers

**For any real video to open** (each is a record only its owner can create):

1. A rights declaration for the video's bytes (`config/footage_rights_declaration.json`).
2. A participant consent declaration for its session (`config/first_party_recording_consent.json`).
3. A `RIGHTS_CLEARED` rights-review decision naming `annotation`, by a person holding `DATASET_RIGHTS_REVIEW` (the log `config/footage_rights_review_ledger.jsonl` does not exist).
4. Permission grants: two annotators (`STROKE_ANNOTATE_PASS_1`, `_PASS_2`) and a separate adjudicator (`STROKE_ADJUDICATE`). The permission ledger does not exist, and the one registered reviewer holds nothing.
5. An approved annotation contract. `nine_class_annotation_contract/1` is `PROPOSED_NOT_APPROVED`.
6. An owner candidate list naming the session, the assigned people, the match group and a near-duplicate check.

**For any record to become training-eligible**, all of the above plus:

7. Rights and consent that include `training`.
8. An owner-approved doubles taxonomy at `config/doubles_stroke_taxonomy.json`.
9. An approved doubles labelling policy. None exists; the app hard-codes its absence, and lifting it needs an owner decision and a code change.
10. Labels made blind (with AI suggestions hidden) and verified by review.

## 7. Known limitations

These are summarised from README section 7.

- **No authentication.** A typed reviewer id is a claim, checked against the ledger.
- **One annotation pass plus review,** not the project's two blind passes plus adjudication.
- **The singles annotation contract is reused** as the contract requirement, because no doubles contract exists.
- **The owner-taxonomy check is minimal:** it checks shape, not who approved it.
- **The native video player cannot report its position.** Marking is done on decoded frames.
- **A real export becomes project rally ground truth** for the repository-wide scans, and will move those suite counts.

## 8. Incidents during testing (remediated)

### Incident 1 (22:09:39): synthetic records reached the real anchor journal

**What happened.** A mutation check ran the app's tests from a temporary **copy** of the app, pointed at the real repository. One test asks the demo builder to build inside the repository and expects a refusal. The builder's "inside the repository?" check used the copy's own root, a temporary folder, so it did not refuse. A synthetic world was built at `four_player_annotation/data/synthetic_world`.

The project anchors every governance log written inside the working copy. So the world's three synthetic logs were recorded in a **newly created** real anchor journal: `%LOCALAPPDATA%\badminton_pro\audit_anchors\abe9f738b300.anchors.jsonl`, 8 entries, all synthetic. That folder and file did not exist before (the before-state record at 21:49 shows no anchor journal in use).

**Remediation.** Both the folder and the world were moved out, into the session scratchpad (`incident_20261015_2209/`). The checks after the move:

- the anchor folder no longer exists;
- `%LOCALAPPDATA%\badminton_pro` again holds only `external_datasets`;
- `four_player_annotation/data/` again holds only `.gitignore`.

**Root-cause fix.**

- `demo._inside_repository` now also applies the project's own definition (`src.stroke_temporal.audit_anchor.inside_repository`).
- The test module points `BADMINTON_AUDIT_ANCHOR_DIR` at a throwaway folder before importing anything.
- Test 15 checks the guard under both roots.

### Incident 2 (22:16:21): a mutant built a world inside the repository again

**What happened.** The rerun mutation check includes a mutant that **removes** that guard. With the guard gone, the same test built the world inside the repository again. This time the new safety net worked: the anchors went to the throwaway folder, and the real anchor folder stayed absent.

**Remediation.** The world was moved to `incident_20261015_2216/`.

**Fix.**

- The test now targets a path whose parent is a **file** (`data/.gitignore/synthetic_world`), so even with the guard removed nothing can be created.
- The mutation runner now stops if a run leaves anything in the repository (`git status` before and after, plus the git-ignored data folder) or in the real anchor folder.

## 9. Rollback

No existing file was edited, so nothing needs restoring. To roll back:

1. Stop the app's server.
2. Delete `four_player_annotation/`.
3. Delete `%TEMP%\four_player_annotation_demo` if present.
4. Optionally delete the state-capture records listed in `outputs/stroke_classification/rollback/four_player_annotation_app_20261015/SNAPSHOT.json`. That file lists every created file with its sha256.


## Note (2026-10-25): the draft taxonomy moved

`config/taxonomy.draft.json` (in this app) is now the shared project file `config/doubles_stroke_taxonomy.draft.json` (in the repository's `config/`). Its bytes are unchanged (sha256 `cc8bb896db03bffa…`) and it is still `DRAFT_NOT_APPROVED`.
