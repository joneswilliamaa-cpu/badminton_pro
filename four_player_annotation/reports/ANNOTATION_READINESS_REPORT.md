# Annotation readiness and pilot preparation

**Version:** 1 (2026-10-16). **Phase:** annotation readiness and pilot preparation only. **App:** `four_player_annotation/`.

**Verdict: the app is ready for a pilot. The footage, people and approvals are not.**

**Four confirmed defects were fixed inside the app.** One of them broke the human-confirmation guarantee.

- **Every real video is refused for annotation** by the project's own rights gate: 9 of 9.
- **No record can be training-eligible.**
- **Nothing was trained, loaded or enabled.** No protected file changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are exactly as before.

## 1. Regression (completed before any other step)

| | |
|---|---|
| run id | `annotation11_RUN_20261015T222720` (22:27:20 to 23:50:27, launched once, not interrupted, exit 0) |
| verdict | **`VALID_PASS`**: 66 of 66 modules, 0 incomplete |
| tests | **3,060 passed, 4 failed** |
| new failures | **0** |
| pre-existing failures (unchanged since round 9) | `test_bfmd_contact_recall.test_24`, `test_rally_segmentation.test_48`, `test_stroke_inference.test_the_online_checkpoint_is_causal_safe`, `test_stroke_model_training.test_11` |
| record check | `VALID_PASS`; the deliberately broken control record is rejected (`INVALID_INCOMPLETE`), so the check is not vacuous |
| release gate on the record | `regression_tests` PASS, release state `INTEGRATED_DISABLED` |
| recorded in | `outputs/contact_stroke/regression_history/annotation11_RUN_20261015T222720/` (`run_meta.json`, `record_check.json`, `runner.log`, 68 module logs); `INDEX.json` and `CURRENT_RUN` updated; `test_results.json` sha256 `a1c3fbb8…` |

The regression ran on the round-11 code. Everything changed after it is `.py` or `.md` inside `four_player_annotation/`: `app.py`, `settings.py`, `taxonomy.py`, `rights.py`, the test file, `tests/mutation_check.py` and `README.md`.

- No regression module imports the app; test 15 checks this.
- Every code scan in the 66 modules walks only `src`, `streamlit_app`, `scripts`, `player_tracking`, `tests`, `config` or `outputs` subfolders.
- The two whole-repository scans (rally labels) read only `.json`, `.jsonl`, `.csv`, `.txt` and `.yaml` files, and none of those changed.

The regression was therefore not re-run.

## 2. Post-implementation audit

| check | evidence | result |
|---|---|---|
| protected files | `dashboard_wiring_protection.py compare round11_before round11_after` | **59 compared, 0 changed**; live pipeline fingerprint identical; both manifests `OK`; HEAD `bb4363a` unchanged |
| production flags | `stroke_readiness_baseline.py` before vs `after_four_player_annotation_app_20261015` | identical: all 7 rollout flags `false`, `LEGACY_ALL_OFF`, stroke classification `enabled: false` (12 sections compared, all equal) |
| release state | `release_gates.evaluate()` | `INTEGRATED_DISABLED` |
| training readiness | `four_player_training_readiness.py --check` | exit 3, `TRAINING_BLOCKED`, **0 of 8 gates**, `training_started: false` |
| git status | `git_status_round11_before.txt` vs `_after.txt` | the only difference is `?? four_player_annotation/` |
| audit journal | `audit_anchor.verify` over the 8 governance logs | `OK`; the journal file is absent, as before round 11; all 8 logs `ABSENT`; `%LOCALAPPDATA%\badminton_pro` holds only `external_datasets` |
| temporary files | `%TEMP%\fpa_*`, demo folder, app `data/` and `exports/` | 0 left after cleanup (two mutant leftovers removed); the app folders hold only their `.gitignore` |
| rights state | the app's gate on every real video it would offer | 12 files = **9 distinct videos: 8 `BLOCKED`, 1 `FAIL` (a `LICENSE_BLOCKED` BWF recording)**, for annotation and for training alike |

**Re-checked after the fixes in section 4:**

- protected files: `compare round11_before annotation_readiness_after` → 59 compared, 0 changed;
- baseline `after_annotation_readiness_20261016` → all 12 sections identical to before round 11;
- release state `INTEGRATED_DISABLED`;
- `TRAINING_BLOCKED`, training not started;
- git status: still only `?? four_player_annotation/`.

All 9 videos are refused for the same 7 reasons:

- `NO_RIGHTS_DECLARATION`;
- `NO_RIGHTS_REVIEW_DECISION`;
- `STORAGE_NEEDS_A_VALID_RIGHTS_DECLARATION`;
- `NO_SESSION_ID_FOR_CONSENT`;
- `NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR`;
- `ANNOTATION_CONTRACT_NOT_APPROVED`;
- `NEAR_DUPLICATE_CHECK_NOT_RECORDED`.

## 3. Focused tests (physically isolated)

Every world is built in a temporary folder outside the repository, with the anchor journal redirected. The mutation runner gives each test process its own temporary folder.

| command | result |
|---|---|
| `python -X utf8 four_player_annotation/tests/test_four_player_annotation.py` | **19 passed, 0 failed** |
| `python -X utf8 -m pytest -q -p no:cacheprovider four_player_annotation/tests/test_four_player_annotation.py` | **19 passed in 13.43 s** |
| `python -X utf8 four_player_annotation/tests/mutation_check.py` | **48 of 48 detected** (42 original + 3 UI + 3 BOM); the unmodified copy passed 19 of 19; nothing left behind: git status, the app's data folder, the anchor folder and the temp folders are all unchanged |

**Run before the fixes, for the record:**

- pytest: 17 passed in 12.45 s;
- shipped mutation runner: 42 of 42 detected, nothing left behind.

**After the D1–D3 fixes:** 45 of 45.

## 4. Launch, open, capabilities, and defects fixed

**Live launch, in a real browser (Playwright), on the final code.** Port 8535; the config and the demo world were in a temporary folder.

**Only a synthetic video can be permitted today.** "Permitted test video" therefore means the synthetic demo video. It is cleared by its own temporary rights records, through the project's real gate code.

| step | observed |
|---|---|
| launch | health `200 ok`; the page renders, bound to 127.0.0.1 only; 0 console errors (only theme-colour warnings from the project's `.streamlit/config.toml`) |
| rights gate | "Rights gate: PASS for annotation"; `ann1` may annotate and may not review; `adj1` may review and may not annotate |
| matching AI outputs | auto-selected; "AI outputs: ALIGNED (MATCH_BY_SHA256). frames line up"; frame image with overlays shown |
| frame stepping | +1 then +5 → "Frame 6 of 95 · time 0.200 s (container timestamps)" |
| manual event | "Create event at frame 6" → DRAFT, origin MANUAL, hitter UNRESOLVED, stroke UNRESOLVED, label box empty |
| A–D + label + confirm | hitter C, LABELLED, label `drop` chosen from 7 draft labels, both confirmations, "Save and submit for review" → PENDING |
| review | as `adj1`: the queue shows "frame 6 · PENDING · hitter C · drop" → APPROVE → VERIFIED |
| export | one record, `training_eligible: 0`; a training-ready request is refused (`TRAINING_READY_EXPORT_REFUSED`, 5 reasons) |
| history | "Audit history chain: intact"; the store shows CREATE_MANUAL → EDIT → SUBMIT → REVIEW_APPROVE → EXPORT; the export re-reads with `problems: []` |
| no model | the server process's 225 loaded DLLs include no torch, CUDA, ONNX or TensorFlow library, only the FFmpeg decoder (3) |
| no real data | the redirected real store was never created; nothing was left in the repository (the browser tool's 28 files were moved out) |

**The browser check found a fourth defect (D4),** which the earlier health-only launch check could not see. That check never ran the page script.

**AI outputs.** The app's reader accepted all 13 real analyses in `outputs/analysis/`: 6,659 frame records, 76 AI contact candidates, 0 problems, no model library imported. Counts were read without opening any video. **In the app, real AI outputs can be shown only beside a cleared video, and none is cleared.**

### Capability checklist

| capability | status | evidence |
|---|---|---|
| frame stepping (±1, ±N, frame box, neighbour strip) | yes | test 17, test 18, live check |
| manual event creation | yes | tests 3, 17, live check |
| A/B/C/D hitter selection (+ UNKNOWN, UNRESOLVED) | yes; never inferred | tests 8, 9, 18 |
| stroke labels | yes, from the **draft** taxonomy | tests 12, 18 |
| uncertainty: frame interval, UNKNOWN vs UNRESOLVED, visibility, quality | yes | tests 2, 8 |
| human verification: two confirmations + a different reviewer | yes, **after the D1 fix** | tests 9, 18 |
| save / reload / resume | yes; revision-checked, hash-chained audit | tests 4, 10 |
| validated export (JSONL + CSV + manifest, re-read and checked) | yes; every record training-ineligible | tests 5, 13 |

### Defects confirmed and fixed (inside `four_player_annotation/` only)

| # | defect | confirmed by | fix |
|---|---|---|---|
| D1 | **The confirmation applied to the wrong values.** "Submit" sat outside the edit form. With hitter **B** on screen (unsaved), a person ticked both confirmations, and the record was submitted as hitter **A** (status PENDING, confirmed by ann1). | Streamlit test run on the old code | Confirmations moved into the form; one button, "Save and submit for review", saves exactly what is shown and then submits it. Confirmations never carry over to a new revision. |
| D2 | **A stroke label was saved that nobody chose.** The label box pre-selected the first label. Choosing `LABELLED` without touching the box saved `smash`. | same run | No label is pre-selected; `LABELLED` without a chosen label is refused (`LABELLED_WITHOUT_LABEL`). |
| D3 | **Every frame step re-read the whole video file.** `st.video` inside a collapsed expander still runs, and Streamlit reads the whole file each time: 4 steps caused 4 full reads (88,434 of 88,434 bytes each). | Streamlit source + the same run | The native player is behind a switch, off by default: 0 reads per step. |
| D4 | **A JSON file saved by Windows tools stopped the app.** PowerShell 5.1 and Notepad write a byte-order mark: the app config then crashed the page (`JSONDecodeError: Unexpected UTF-8 BOM`), and an owner candidate list read as `UNREADABLE`. | the browser check | The hand-edited files (app config, taxonomy files, owner list) are read as `utf-8-sig` in `settings.py`, `taxonomy.py` and `rights.py`. The gate's verdict and candidate are identical with or without the mark. |

Tests 18 and 19 pin all four defects, and six new mutants check that those tests do.

## 5. Pilot and owner decisions

- **`reports/PILOT_ANNOTATION_CHECKLIST.md`:** preconditions with the record that proves each; setup; per-event and review procedure; per-session checks; what to report (counts only); stop conditions. **The pilot cannot start:** no video is cleared.
- **`reports/OWNER_DECISIONS_REQUIRED.md`:** 17 decisions in three groups:
  - A, before any real annotation: rights, consent, rights decision, people, contract, owner list, slot convention;
  - B, before training data: taxonomy, labelling policy, training rights, AI-visibility policy, acceptance criteria, requirements;
  - C, quality and records: pilot criteria, revocation, agreement, export custody.

  **Taxonomy finding:** the app's draft has one `serve` label, but the project's nine-class taxonomy splits serves into three. Serve labels made under the draft cannot be mapped later without re-annotation.

## 6. Remaining blockers

1. **No cleared footage:**
   - 0 rights declarations;
   - 0 consent declarations;
   - no rights-review log;
   - no `DATASET_RIGHTS_REVIEW` holder.
2. **No people:** 1 registered reviewer with no permissions; no permission ledger.
3. **No approved annotation contract** (`nine_class_annotation_contract/1` is `PROPOSED_NOT_APPROVED`, and is a singles contract).
4. **For training, additionally:**
   - no doubles taxonomy;
   - no doubles labelling policy;
   - acceptance criteria and requirements `PROPOSED_NOT_APPROVED`, with two owner values unset;
   - no held-out freeze.

## 7. Not done, and why

- **No real video was opened or annotated.** Every one is refused; opening one would bypass the gate.
- **Frame-step speed on real footage was not measured,** for the same reason.
- **No second blind pass or agreement tool exists** (owner decision C3).
- **The regression was not re-run after the UI fixes,** for the reason given in section 1.
