# Synthetic-demo practice mode

**Version:** 1 (2026-10-21).

**Result: practice mode works, and it is scoped to the one synthetic demo video.**

- Real videos are still refused by the project's rights gate, and no frame of them is decoded.
- No rights record, real store, protected file or flag changed.
- No model was loaded and nothing was trained.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

## 1. The demo asset and its existing authorisation (verified before any edit)

| | |
|---|---|
| asset | `%TEMP%\four_player_annotation_demo\synthetic_demo.mp4`, built 2026-10-16 20:50 by `four_player_annotation/demo.py`, outside the repository |
| sha256 | `da70380a4e18cd61e764a215544485e27dc4db5ee840bb77d39264f87e0890e1` (88,434 bytes; ref `vid_da70380a4e18`) |
| authorisation | the demo world's own synthetic records, written by `demo.build()` through the project's governance code: one rights declaration, one `RIGHTS_CLEARED` decision for `annotation` + `storage`, and one owner-list entry. **All three name this sha256 only** |
| demo gate on the demo video | annotation **PASS**; training **FAIL** (five reasons, including `USES_NOT_CLEARED_BY_REVIEW:training`) |
| real gate on the demo video | **BLOCKED** (7 reasons) |
| demo gate on each of the 9 real videos | refused, both before (`FAIL`, from the records) and after (`BLOCKED`, `DEMO_GATE_CLEARS_ONLY_THE_SYNTHETIC_DEMO_ASSET`) |
| real gate on the 9 real videos | 8 `BLOCKED`, 1 `FAIL`: **identical before and after** |

No new authorisation record was created. The check only read the existing world: every file's modification time was unchanged by it.

## 2. What changed (all inside `four_player_annotation/`)

| file | change |
|---|---|
| `demo.py` | `gate_for()` now returns `DemoGate`: the project's gate over the demo records, **scoped to the demo asset's sha256**. Other bytes are refused before any record is read |
| `app.py` | mode names "Project data (rights-gated)" / "Synthetic demo — practice only"; a `SYNTHETIC DEMO — PRACTICE ONLY` banner in the sidebar and at the top of the page; **demo mode offers the demo video only** (no "Other file..."); a refused real video shows how to switch to practice (no override); practice events, AI example candidates and practice exports are labelled as such |
| `export.py` | a synthetic store's export folder is `practice_export_<time>_<hash>`; the manifest gains `purpose` (`SYNTHETIC_DEMO_PRACTICE_ONLY_NOT_ANNOTATION_OR_TRAINING_DATA` or `HUMAN_ANNOTATION_RECORDS`) |
| `tests/test_four_player_annotation.py` | tests 20 and 21; tests 17 and 18 use the new mode name |
| `tests/mutation_check.py` | 8 mutants for the new safeguards (56 in all) |
| `README.md` | practice-mode section; test table and mutant count brought up to date |
| `reports/DEMO_PRACTICE_MODE_REPORT.md` | this report |

**Already in place and unchanged:**
- the seven draft labels, with no label pre-selected;
- both confirmations required;
- a different, assigned reviewer;
- the audit history;
- the separate `SYNTHETIC` store;
- save and reload.

## 3. How to use it

```powershell
.venv313\Scripts\streamlit.exe run four_player_annotation/app.py --server.port 8535
```

1. Open http://127.0.0.1:8535 and choose **Synthetic demo — practice only** under *Data*.
2. Type `ann1` and press **Check rights for this video**.
3. Step frames and create events. Choose a hitter (A–D) and a label, tick both confirmations, and press **Save and submit for review**.
4. Switch the id to `adj1` and approve the event in the **Review** tab.
5. Practice records stay in `%TEMP%\four_player_annotation_demo\store.sqlite`. Delete that folder to start over.

## 4. Tests

| command | result |
|---|---|
| `python -X utf8 four_player_annotation/tests/test_four_player_annotation.py` | **21 passed, 0 failed, 0 skipped** (16.9 s) |
| `python -X utf8 four_player_annotation/tests/mutation_check.py` | **56 of 56 mutants detected**; the unmodified copy passed 21 of 21; nothing left behind (git status, the app's data folder, the anchor folder and temp folders all unchanged) |
| live launch on port 8535 (redirected config and demo folder) | health `200`, page `200`, bound to 127.0.0.1; server stopped, port freed; your practice world untouched |

How the brief's ten required proofs are covered:

| # | required proof | test |
|---|---|---|
| 1 | the authorised demo opens and can be navigated | 20, 17 |
| 2 | demo annotations are created, saved, reloaded and exported as practice-only | 20 (UI, fresh session reload), 4 |
| 3 | all seven labels work; missing labels are rejected | 21, 18, 20 |
| 4 | demo records cannot be mistaken for real training data | 20, 21, 4, 13 |
| 5 | a blocked real video stays blocked and is never decoded | 20 (decoder calls counted: 0), 17 |
| 6 | unknown or missing rights status fails closed | 21 (`UNKNOWN`, `PENDING`, missing verdict, missing gate), 11 |
| 7 | the demo cannot authorise another video | 21 (even a video its own records clear), 20 (no "Other file...") |
| 8 | reviewer permissions and human confirmation stay enforced | 20, 9, 18 |
| 9 | demo data never reaches the real audit journal or production store | 20 (real store not created; rights records and anchor folder unchanged; throwaway journal empty), 15 |
| 10 | protected hashes and production flags are unchanged | 15, plus the before/after captures below |

**Mutants proving the new tests bite:**
- the demo gate's scope removed;
- the repository check's anchor-journal half removed;
- "Other file..." offered in practice mode;
- the banner text changed;
- the main banner removed;
- the practice hint removed;
- practice export naming removed;
- the practice purpose removed.

**Writing to the repository with a safeguard removed was tested**, by two mutants: one disables the repository check and one disables its anchor-journal half. Both were detected, and the runner's leftover checks found nothing written.

**Not run:**
- **The full regression.** Only `.py` and `.md` files inside `four_player_annotation/` changed. No regression module imports the app (test 15 checks this), and the repository-wide scans read only data formats, none of which changed. This follows the round-11 procedure.
- **A manual click-through in a browser.** The Streamlit test harness drove the UI.

## 5. Before and after

| check | before (09:07) | after |
|---|---|---|
| protected files (`dashboard_wiring_protection.py compare demo_practice_before demo_practice_after`) | 59 | **59 compared, 0 changed**; live fingerprint identical; HEAD `bb4363a` |
| flags | 7 rollout flags `false`, `LEGACY_ALL_OFF`, stroke classification `enabled: false` | identical (13 baseline sections compared, 0 differ) |
| release / training | `INTEGRATED_DISABLED` / `TRAINING_BLOCKED` (0 of 8) | identical |
| git status | 591 entries | no new entry (the app folder was already untracked) |
| audit-anchor folder | absent | absent |

## 6. Rollback

Copy back the six pre-edit files from `outputs/stroke_classification/rollback/demo_practice_sixclass_audit_20261021/before/`. Each was rebuilt by reversing this round's edits, and its sha256 equals the round-11 rollback record's. Then delete this report.

The demo world needs no change. Deleting `%TEMP%\four_player_annotation_demo` simply resets practice.
